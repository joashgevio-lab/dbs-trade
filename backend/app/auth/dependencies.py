"""FastAPI authentication and ownership verification dependencies."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.rate_limit import rate_limiter
from app.core.security import decode_access_token
from app.database.session import get_db
from app.models.entities import BrokerAccount, SessionRecord, User

bearer_scheme = HTTPBearer(auto_error=False)


@dataclass
class AuthContext:
    user: User
    session_id: str


async def get_auth_context(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> AuthContext:
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials required",
        )
    try:
        payload = decode_access_token(credentials.credentials)
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token",
        ) from exc

    user_id = payload.get("sub")
    session_id = payload.get("sid")
    if not user_id or not session_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Malformed token claims",
        )

    sess_res = await db.execute(
        select(SessionRecord).where(
            SessionRecord.id == session_id,
            SessionRecord.user_id == user_id,
        )
    )
    session_rec = sess_res.scalar_one_or_none()
    now = datetime.now(UTC)
    if session_rec is None or session_rec.revoked_at is not None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session revoked or invalid",
        )
    sess_exp = (
        session_rec.expires_at.replace(tzinfo=UTC)
        if session_rec.expires_at.tzinfo is None
        else session_rec.expires_at.astimezone(UTC)
    )
    if sess_exp <= now:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired",
        )

    user_res = await db.execute(select(User).where(User.id == user_id))
    user = user_res.scalar_one_or_none()
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found or inactive",
        )
    return AuthContext(user=user, session_id=session_id)


async def get_current_user(ctx: AuthContext = Depends(get_auth_context)) -> User:
    return ctx.user


async def get_owned_account(
    db: AsyncSession,
    *,
    user_id: str,
    account_id: str | None = None,
) -> BrokerAccount:
    """Resolve a BrokerAccount strictly owned by the authenticated user."""
    query = select(BrokerAccount).where(BrokerAccount.user_id == user_id)
    if account_id:
        query = query.where(BrokerAccount.id == account_id)
    else:
        query = query.order_by(BrokerAccount.created_at.asc())
    res = await db.execute(query)
    account = res.scalars().first()
    if account is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Broker account not found or access denied",
        )
    return account


def enforce_auth_rate_limit(request: Request) -> None:
    settings = get_settings()
    client_ip = request.client.host if request.client else "unknown"
    allowed, _ = rate_limiter.allow(
        f"auth:{client_ip}:{request.url.path}",
        limit=settings.rate_limit_auth_per_minute,
        window_seconds=60,
    )
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many authentication attempts. Please wait and retry.",
        )
