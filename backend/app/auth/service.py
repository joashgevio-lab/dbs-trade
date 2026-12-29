"""Authentication service with Argon2id (non-blocking), atomic Refresh Rotation + Reuse Detection."""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from functools import lru_cache

from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record_audit
from app.auth.schemas import LoginRequest, RegisterRequest, TokenResponse
from app.core.config import get_settings
from app.core.rate_limit import rate_limiter
from app.core.security import (
    create_access_token,
    generate_secure_token,
    hash_password,
    sha256_hex,
    verify_password,
)
from app.models.entities import (
    AIActiveConfig,
    BrokerAccount,
    Device,
    LotSetting,
    RiskSetting,
    SessionRecord,
    User,
)
from app.monitoring.ws_hub import ws_hub


@lru_cache(maxsize=1)
def _get_dummy_argon2_hash() -> str:
    """Static Argon2id hash used to equalize login latency when email does not exist (SEC-017)."""
    return hash_password("dbs-trade-constant-time-dummy-password-9f8e7d6c")


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


async def register_user(
    db: AsyncSession,
    payload: RegisterRequest,
    ip_address: str | None = None,
) -> User:
    normalized_email = payload.email.strip().lower()
    cleaned_name = payload.full_name.strip()
    if len(cleaned_name) < 2:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Full name must contain at least 2 non-whitespace characters",
        )

    existing = await db.execute(select(User).where(User.email == normalized_email))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email is already registered",
        )

    pw_hash = await asyncio.to_thread(hash_password, payload.password)
    user = User(
        email=normalized_email,
        password_hash=pw_hash,
        full_name=cleaned_name,
        role="USER",
        timezone=payload.timezone.strip() or "UTC",
        is_active=True,
        is_verified=False,
    )
    try:
        async with db.begin_nested():
            db.add(user)
            await db.flush()
    except IntegrityError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email is already registered",
        ) from exc

    # Initialize safe default AIActiveConfig (no provider/model selected, fallback OFF)
    db.add(AIActiveConfig(user_id=user.id, fallback_enabled=False, hard_stop_on_budget=True))

    # Initialize a default DEMO broker account profile (safe defaults: Auto OFF, Live OFF, Risk/Lot unconfigured)
    default_acct = BrokerAccount(
        user_id=user.id,
        label="XAUUSD Demo Default",
        broker_name="Unlinked MT5 Demo",
        account_number="PENDING-MT5-LINK",
        server_name="MT5-Demo",
        environment="DEMO",
        currency="USD",
        active_symbol="XAUUSD",
        active_mode="INTRADAY",
        auto_trading_enabled=False,
        live_trading_enabled=False,
        emergency_stop_active=False,
    )
    db.add(default_acct)
    await db.flush()
    db.add(
        RiskSetting(
            broker_account_id=default_acct.id,
            configured_by_user=False,
            max_open_positions=1,
            max_pending_orders=1,
        )
    )
    db.add(
        LotSetting(
            broker_account_id=default_acct.id,
            lot_mode="MANUAL",
            manual_lot_size=None,
            configured_by_user=False,
        )
    )

    await record_audit(
        db,
        event_type="AUTH_REGISTER",
        resource_type="user",
        actor_type="USER",
        user_id=user.id,
        resource_id=user.id,
        details={"email": normalized_email},
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(user)
    return user


async def login_user(
    db: AsyncSession,
    payload: LoginRequest,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> TokenResponse:
    normalized_email = payload.email.strip().lower()
    # Dual-layer auth protection: per-email rate limit in addition to per-IP (DBS-SEC-019)
    allowed_email, _ = rate_limiter.allow(
        f"login_email:{normalized_email}",
        limit=10,
        window_seconds=900,
    )
    if not allowed_email:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many login attempts for this account. Please wait 15 minutes and retry.",
        )

    result = await db.execute(select(User).where(User.email == normalized_email))
    user = result.scalar_one_or_none()
    if user is None:
        # Equalize Argon2id latency to prevent timing-based email enumeration (SEC-017)
        await asyncio.to_thread(verify_password, payload.password, _get_dummy_argon2_hash())
        password_ok = False
    else:
        password_ok = await asyncio.to_thread(verify_password, payload.password, user.password_hash)

    if user is None or not password_ok:
        await record_audit(
            db,
            event_type="AUTH_LOGIN_FAILED",
            resource_type="session",
            actor_type="USER",
            severity="WARNING",
            details={"email": normalized_email},
            ip_address=ip_address,
            commit=True,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is deactivated",
        )

    device_id: str | None = None
    if payload.device_identifier:
        now = datetime.now(UTC)
        dev_res = await db.execute(
            select(Device).where(
                Device.user_id == user.id,
                Device.device_identifier == payload.device_identifier,
            )
        )
        device = dev_res.scalar_one_or_none()
        if device is None:
            try:
                async with db.begin_nested():
                    device = Device(
                        user_id=user.id,
                        device_identifier=payload.device_identifier,
                        device_name=payload.device_name or "Android Device",
                        platform=payload.platform,
                        app_version=payload.app_version,
                        last_seen_at=now,
                    )
                    db.add(device)
                    await db.flush()
            except IntegrityError:
                dev_res2 = await db.execute(
                    select(Device).where(
                        Device.user_id == user.id,
                        Device.device_identifier == payload.device_identifier,
                    )
                )
                device = dev_res2.scalar_one()
                device.last_seen_at = now
        else:
            device.last_seen_at = now
            device.app_version = payload.app_version
            if payload.device_name:
                device.device_name = payload.device_name
        device_id = device.id

    settings = get_settings()
    raw_refresh = generate_secure_token(48)
    family_id = str(uuid.uuid4())
    session_rec = SessionRecord(
        user_id=user.id,
        device_id=device_id,
        refresh_token_hash=sha256_hex(raw_refresh),
        token_family_id=family_id,
        expires_at=datetime.now(UTC) + timedelta(days=settings.refresh_token_expire_days),
        ip_address=ip_address,
        user_agent=user_agent[:255] if user_agent else None,
    )
    db.add(session_rec)
    await db.flush()

    access_token, expires_at = create_access_token(
        user_id=user.id,
        role=user.role,
        session_id=session_rec.id,
        settings=settings,
    )

    await record_audit(
        db,
        event_type="AUTH_LOGIN_SUCCESS",
        resource_type="session",
        actor_type="USER",
        user_id=user.id,
        resource_id=session_rec.id,
        details={"device_id": device_id},
        ip_address=ip_address,
    )
    await db.commit()

    return TokenResponse(
        access_token=access_token,
        refresh_token=raw_refresh,
        expires_at_utc=expires_at,
        user_id=user.id,
        role=user.role,
    )


async def _revoke_family_on_reuse(
    db: AsyncSession,
    *,
    session_rec: SessionRecord,
    now: datetime,
    ip_address: str | None,
) -> None:
    fam_res = await db.execute(
        select(SessionRecord.id).where(
            SessionRecord.token_family_id == session_rec.token_family_id,
            SessionRecord.revoked_at.is_(None),
        )
    )
    family_sids = list(fam_res.scalars().all())
    await db.execute(
        update(SessionRecord)
        .where(
            SessionRecord.token_family_id == session_rec.token_family_id,
            SessionRecord.revoked_at.is_(None),
        )
        .values(revoked_at=now, revoked_reason="TOKEN_REUSE_DETECTED")
    )
    await record_audit(
        db,
        event_type="AUTH_REFRESH_REUSE_DETECTED",
        resource_type="session",
        actor_type="SYSTEM",
        user_id=session_rec.user_id,
        resource_id=session_rec.token_family_id,
        severity="CRITICAL",
        details={"reused_session_id": session_rec.id},
        ip_address=ip_address,
        commit=True,
    )
    await ws_hub.disconnect_sessions(session_rec.user_id, family_sids + [session_rec.id])


async def rotate_refresh_token(
    db: AsyncSession,
    raw_refresh_token: str,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> TokenResponse:
    token_hash = sha256_hex(raw_refresh_token)
    res = await db.execute(
        select(SessionRecord).where(SessionRecord.refresh_token_hash == token_hash)
    )
    session_rec = res.scalar_one_or_none()
    if session_rec is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token",
        )

    now = datetime.now(UTC)
    if session_rec.revoked_at is not None:
        await _revoke_family_on_reuse(db, session_rec=session_rec, now=now, ip_address=ip_address)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token reuse detected. Session family revoked.",
        )

    if _ensure_utc(session_rec.expires_at) <= now:
        session_rec.revoked_at = now
        session_rec.revoked_reason = "EXPIRED"
        await db.commit()
        await ws_hub.disconnect_session(session_rec.user_id, session_rec.id)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token expired",
        )

    user_res = await db.execute(select(User).where(User.id == session_rec.user_id))
    user = user_res.scalar_one_or_none()
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not active",
        )

    # Atomically claim & revoke the active refresh session to defeat concurrent rotation race (SEC-012)
    claim_res = await db.execute(
        update(SessionRecord)
        .where(
            SessionRecord.id == session_rec.id,
            SessionRecord.revoked_at.is_(None),
        )
        .values(revoked_at=now, revoked_reason="ROTATED")
    )
    if int(getattr(claim_res, "rowcount", 0) or 0) == 0:
        await _revoke_family_on_reuse(db, session_rec=session_rec, now=now, ip_address=ip_address)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token reuse detected. Session family revoked.",
        )

    settings = get_settings()
    next_raw_refresh = generate_secure_token(48)
    next_session = SessionRecord(
        user_id=user.id,
        device_id=session_rec.device_id,
        refresh_token_hash=sha256_hex(next_raw_refresh),
        token_family_id=session_rec.token_family_id,
        expires_at=now + timedelta(days=settings.refresh_token_expire_days),
        ip_address=ip_address,
        user_agent=user_agent[:255] if user_agent else session_rec.user_agent,
    )
    db.add(next_session)
    await db.flush()

    access_token, expires_at = create_access_token(
        user_id=user.id,
        role=user.role,
        session_id=next_session.id,
        settings=settings,
    )

    await record_audit(
        db,
        event_type="AUTH_TOKEN_ROTATED",
        resource_type="session",
        actor_type="USER",
        user_id=user.id,
        resource_id=next_session.id,
        details={"previous_session_id": session_rec.id},
        ip_address=ip_address,
    )
    await db.commit()

    return TokenResponse(
        access_token=access_token,
        refresh_token=next_raw_refresh,
        expires_at_utc=expires_at,
        user_id=user.id,
        role=user.role,
    )


async def logout_session(
    db: AsyncSession,
    *,
    user_id: str,
    session_id: str,
    raw_refresh_token: str | None = None,
    ip_address: str | None = None,
) -> None:
    """Always revoke caller's active session AND any supplied refresh token session (SEC-022)."""
    now = datetime.now(UTC)
    revoked_ids: set[str] = set()

    # 1. Always revoke caller's active JWT session
    cur_res = await db.execute(
        select(SessionRecord).where(
            SessionRecord.id == session_id,
            SessionRecord.user_id == user_id,
        )
    )
    cur_sess = cur_res.scalar_one_or_none()
    if cur_sess is not None:
        if cur_sess.revoked_at is None:
            cur_sess.revoked_at = now
            cur_sess.revoked_reason = "LOGOUT"
        revoked_ids.add(cur_sess.id)

    # 2. Additionally revoke supplied refresh_token session if it refers to another row
    if raw_refresh_token:
        ref_res = await db.execute(
            select(SessionRecord).where(
                SessionRecord.refresh_token_hash == sha256_hex(raw_refresh_token),
                SessionRecord.user_id == user_id,
            )
        )
        ref_sess = ref_res.scalar_one_or_none()
        if ref_sess is not None:
            if ref_sess.revoked_at is None:
                ref_sess.revoked_at = now
                ref_sess.revoked_reason = "LOGOUT"
            revoked_ids.add(ref_sess.id)

    await record_audit(
        db,
        event_type="AUTH_LOGOUT",
        resource_type="session",
        actor_type="USER",
        user_id=user_id,
        resource_id=session_id,
        details={"revoked_sessions": sorted(revoked_ids)},
        ip_address=ip_address,
    )
    await db.commit()
    await ws_hub.disconnect_sessions(user_id, revoked_ids or {session_id})
