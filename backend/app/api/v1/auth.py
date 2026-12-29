"""REST API router for Authentication, Users, and Devices."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record_audit
from app.auth.dependencies import (
    AuthContext,
    enforce_auth_rate_limit,
    get_auth_context,
    get_current_user,
)
from app.auth.schemas import (
    DeviceRegisterRequest,
    DeviceResponse,
    LoginRequest,
    LogoutRequest,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
    UpdateUserRequest,
    UserMeResponse,
)
from app.auth.service import login_user, logout_session, register_user, rotate_refresh_token
from app.core.rate_limit import ws_ticket_store
from app.database.session import get_db
from app.models.entities import Device, SessionRecord, User
from app.monitoring.ws_hub import ws_hub

router = APIRouter(tags=["Auth & Users"])


@router.post("/auth/register", response_model=UserMeResponse, status_code=status.HTTP_201_CREATED)
async def api_register(
    payload: RegisterRequest,
    request: Request,
    _: None = Depends(enforce_auth_rate_limit),
    db: AsyncSession = Depends(get_db),
) -> UserMeResponse:
    ip = request.client.host if request.client else None
    user = await register_user(db, payload, ip_address=ip)
    return UserMeResponse(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        timezone=user.timezone,
        is_active=user.is_active,
        is_verified=user.is_verified,
        created_at=user.created_at,
    )


@router.post("/auth/login", response_model=TokenResponse)
async def api_login(
    payload: LoginRequest,
    request: Request,
    _: None = Depends(enforce_auth_rate_limit),
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    ip = request.client.host if request.client else None
    ua = request.headers.get("user-agent")
    return await login_user(db, payload, ip_address=ip, user_agent=ua)


@router.post("/auth/refresh", response_model=TokenResponse)
async def api_refresh(
    payload: RefreshRequest,
    request: Request,
    _: None = Depends(enforce_auth_rate_limit),
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    ip = request.client.host if request.client else None
    ua = request.headers.get("user-agent")
    return await rotate_refresh_token(db, payload.refresh_token, ip_address=ip, user_agent=ua)


@router.post("/auth/logout")
async def api_logout(
    payload: LogoutRequest,
    request: Request,
    ctx: AuthContext = Depends(get_auth_context),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    ip = request.client.host if request.client else None
    await logout_session(
        db,
        user_id=ctx.user.id,
        session_id=ctx.session_id,
        raw_refresh_token=payload.refresh_token,
        ip_address=ip,
    )
    return {"status": "logged_out"}


@router.post("/auth/ws-ticket")
async def api_issue_ws_ticket(
    _: None = Depends(enforce_auth_rate_limit),
    ctx: AuthContext = Depends(get_auth_context),
) -> dict[str, object]:
    """Issue a short-lived single-use WebSocket ticket so JWTs never appear in URL query strings (DBS-SEC-014)."""
    ticket = ws_ticket_store.issue(user_id=ctx.user.id, session_id=ctx.session_id)
    return {"ticket": ticket, "expires_in_seconds": 30}


@router.get("/users/me", response_model=UserMeResponse)
async def api_users_me(current_user: User = Depends(get_current_user)) -> UserMeResponse:
    return UserMeResponse(
        id=current_user.id,
        email=current_user.email,
        full_name=current_user.full_name,
        role=current_user.role,
        timezone=current_user.timezone,
        is_active=current_user.is_active,
        is_verified=current_user.is_verified,
        created_at=current_user.created_at,
    )


@router.patch("/users/me", response_model=UserMeResponse)
async def api_update_me(
    payload: UpdateUserRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserMeResponse:
    changed: dict[str, str] = {}
    if payload.full_name is not None:
        cleaned_name = payload.full_name.strip()
        if len(cleaned_name) < 2:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Full name must contain at least 2 non-whitespace characters",
            )
        current_user.full_name = cleaned_name
        changed["full_name"] = cleaned_name
    if payload.timezone is not None:
        cleaned_tz = payload.timezone.strip()
        if cleaned_tz:
            current_user.timezone = cleaned_tz
            changed["timezone"] = cleaned_tz
    if changed:
        await record_audit(
            db,
            event_type="USER_PROFILE_UPDATED",
            resource_type="user",
            actor_type="USER",
            user_id=current_user.id,
            resource_id=current_user.id,
            details=changed,
            ip_address=request.client.host if request.client else None,
        )
    await db.commit()
    await db.refresh(current_user)
    return UserMeResponse(
        id=current_user.id,
        email=current_user.email,
        full_name=current_user.full_name,
        role=current_user.role,
        timezone=current_user.timezone,
        is_active=current_user.is_active,
        is_verified=current_user.is_verified,
        created_at=current_user.created_at,
    )


@router.get("/devices", response_model=list[DeviceResponse])
async def api_list_devices(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[DeviceResponse]:
    res = await db.execute(
        select(Device)
        .where(Device.user_id == current_user.id)
        .order_by(Device.last_seen_at.desc())
    )
    devices = res.scalars().all()
    return [
        DeviceResponse(
            id=d.id,
            device_identifier=d.device_identifier,
            device_name=d.device_name,
            platform=d.platform,
            app_version=d.app_version,
            last_seen_at=d.last_seen_at,
            is_trusted=d.is_trusted,
        )
        for d in devices
    ]


@router.post("/devices", response_model=DeviceResponse, status_code=status.HTTP_201_CREATED)
async def api_register_device(
    payload: DeviceRegisterRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DeviceResponse:
    now = datetime.now(UTC)
    res = await db.execute(
        select(Device).where(
            Device.user_id == current_user.id,
            Device.device_identifier == payload.device_identifier,
        )
    )
    device = res.scalar_one_or_none()
    if device is None:
        try:
            async with db.begin_nested():
                device = Device(
                    user_id=current_user.id,
                    device_identifier=payload.device_identifier,
                    device_name=payload.device_name,
                    platform=payload.platform,
                    app_version=payload.app_version,
                    push_token=payload.push_token,
                    last_seen_at=now,
                )
                db.add(device)
                await db.flush()
        except IntegrityError:
            res2 = await db.execute(
                select(Device).where(
                    Device.user_id == current_user.id,
                    Device.device_identifier == payload.device_identifier,
                )
            )
            device = res2.scalar_one()
            device.device_name = payload.device_name
            device.app_version = payload.app_version
            device.push_token = payload.push_token
            device.last_seen_at = now
    else:
        device.device_name = payload.device_name
        device.app_version = payload.app_version
        device.push_token = payload.push_token
        device.last_seen_at = now
    await db.commit()
    await db.refresh(device)
    return DeviceResponse(
        id=device.id,
        device_identifier=device.device_identifier,
        device_name=device.device_name,
        platform=device.platform,
        app_version=device.app_version,
        last_seen_at=device.last_seen_at,
        is_trusted=device.is_trusted,
    )


@router.delete("/devices/{device_id}")
async def api_revoke_device(
    device_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    res = await db.execute(
        select(Device).where(Device.id == device_id, Device.user_id == current_user.id)
    )
    device = res.scalar_one_or_none()
    if device is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found")
    revoked_sids_res = await db.execute(
        select(SessionRecord.id).where(
            SessionRecord.device_id == device_id,
            SessionRecord.revoked_at.is_(None),
        )
    )
    revoked_sids = list(revoked_sids_res.scalars().all())
    await db.execute(
        update(SessionRecord)
        .where(SessionRecord.device_id == device_id, SessionRecord.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC), revoked_reason="DEVICE_REVOKED")
    )
    await db.execute(delete(Device).where(Device.id == device_id))
    await record_audit(
        db,
        event_type="DEVICE_REVOKED",
        resource_type="device",
        actor_type="USER",
        user_id=current_user.id,
        resource_id=device_id,
    )
    await db.commit()
    await ws_hub.disconnect_sessions(current_user.id, revoked_sids)
    return {"status": "revoked"}
