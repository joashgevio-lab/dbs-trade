"""System health, audit logs, notifications, and hardened WebSocket router."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

import jwt
from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect, status
from fastapi.responses import JSONResponse
from sqlalchemy import delete, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_user
from app.core.config import get_settings
from app.core.rate_limit import ws_ticket_store
from app.core.security import decode_access_token
from app.database.session import AsyncSessionLocal, get_db
from app.models.entities import AuditLog, Notification, SessionRecord, User
from app.monitoring.ws_hub import ws_hub
from app.rust_core.bridge import rust_core

logger = logging.getLogger(__name__)
router = APIRouter(tags=["System & Monitoring"])

_MAX_WS_MESSAGE_BYTES = 4096


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


@router.get("/system/health")
async def system_health(db: AsyncSession = Depends(get_db)) -> JSONResponse:
    settings = get_settings()
    db_ok = False
    try:
        await db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False

    payload: dict[str, Any] = {
        "app_name": settings.app_name,
        "version": settings.app_version,
        "environment": settings.env,
        "status": "healthy" if db_ok else "degraded",
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "components": {
            "database": "up" if db_ok else "down",
            "websocket_connections": ws_hub.active_connections_count,
            "single_active_trade_cycle_enforced": True,
            "market_order_enabled": False,
            "compute_engine": rust_core.engine_label,
            "rust_core_abi": rust_core.abi_version,
        },
    }
    return JSONResponse(
        content=payload,
        status_code=status.HTTP_200_OK if db_ok else status.HTTP_503_SERVICE_UNAVAILABLE,
    )


@router.get("/audit-logs")
async def list_audit_logs(
    event_type: str | None = Query(default=None),
    severity: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    query = select(AuditLog).where(AuditLog.user_id == current_user.id)
    if event_type:
        query = query.where(AuditLog.event_type == event_type)
    if severity:
        query = query.where(AuditLog.severity == severity)
    query = query.order_by(AuditLog.created_at.desc()).limit(limit)
    res = await db.execute(query)
    rows = res.scalars().all()
    return [
        {
            "id": r.id,
            "actor_type": r.actor_type,
            "event_type": r.event_type,
            "resource_type": r.resource_type,
            "resource_id": r.resource_id,
            "severity": r.severity,
            "details": r.details_json,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.get("/notifications")
async def list_notifications(
    unread_only: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    query = select(Notification).where(Notification.user_id == current_user.id)
    if unread_only:
        query = query.where(Notification.is_read.is_(False))
    query = query.order_by(Notification.created_at.desc()).limit(limit)
    res = await db.execute(query)
    rows = res.scalars().all()
    return [
        {
            "id": n.id,
            "broker_account_id": n.broker_account_id,
            "category": n.category,
            "severity": n.severity,
            "title": n.title,
            "message": n.message,
            "metadata": n.metadata_json,
            "is_read": n.is_read,
            "created_at": n.created_at.isoformat(),
        }
        for n in rows
    ]


@router.post("/notifications/read-all")
async def mark_all_notifications_read(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    now = datetime.now(UTC)
    res = await db.execute(
        update(Notification)
        .where(
            Notification.user_id == current_user.id,
            Notification.is_read.is_(False),
        )
        .values(is_read=True, read_at=now)
    )
    await db.commit()
    return {"status": "ok", "marked_read": int(getattr(res, "rowcount", 0) or 0)}


@router.post("/notifications/{notification_id}/read")
async def mark_notification_read(
    notification_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    res = await db.execute(
        select(Notification).where(
            Notification.id == notification_id,
            Notification.user_id == current_user.id,
        )
    )
    notif = res.scalar_one_or_none()
    if notif is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found")
    notif.is_read = True
    notif.read_at = datetime.now(UTC)
    await db.commit()
    return {"status": "read"}


@router.delete("/notifications/{notification_id}")
async def delete_notification(
    notification_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    res = await db.execute(
        select(Notification).where(
            Notification.id == notification_id,
            Notification.user_id == current_user.id,
        )
    )
    notif = res.scalar_one_or_none()
    if notif is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found")
    await db.delete(notif)
    await db.commit()
    return {"status": "deleted"}


@router.delete("/notifications")
async def clear_all_notifications(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    res = await db.execute(
        delete(Notification).where(Notification.user_id == current_user.id)
    )
    await db.commit()
    return {"status": "ok", "deleted": int(getattr(res, "rowcount", 0) or 0)}


@router.websocket("/ws")
async def websocket_endpoint(
    websocket: WebSocket,
    ticket: str = Query(default=""),
) -> None:
    """Authenticated WebSocket stream.

    Hardening (DBS-SEC-014 + SEC-001 + SEC-013):
    - Validates HTTP Origin header against DBS_ALLOWED_ORIGINS when present.
    - Rejects raw JWTs in URL query string (?token=...).
    - Accepts single-use ?ticket=... (from POST /auth/ws-ticket) OR Authorization: Bearer header.
    - Authenticates inside a short-lived DB session that closes BEFORE entering the WS loop
      (eliminates IDLE IN TRANSACTION SQLAlchemy connection pool exhaustion).
    - Verifies SessionRecord.revoked_at IS NULL, expires_at > now, and User.is_active IS True.
    - Guarantees ws_hub.disconnect() inside finally: and enforces inbound frame size limits.
    """
    settings = get_settings()

    # Validate Origin header if sent by browser (CORSMiddleware does not guard WebSockets)
    origin = (websocket.headers.get("origin") or "").strip().rstrip("/")
    if origin:
        allowed_origins = {o.rstrip("/") for o in settings.cors_origins_list}
        if "*" not in allowed_origins and origin not in allowed_origins:
            await websocket.close(code=4403)
            return

    # Reject legacy raw JWT query parameter to prevent token leakage in proxy/browser logs
    if websocket.query_params.get("token"):
        await websocket.close(code=4401)
        return

    user_id: str | None = None
    session_id: str | None = None

    if ticket:
        consumed = ws_ticket_store.consume(ticket.strip())
        if consumed is None:
            await websocket.close(code=4401)
            return
        user_id, session_id = consumed
    else:
        auth_header = websocket.headers.get("authorization", "")
        if not auth_header.lower().startswith("bearer "):
            await websocket.close(code=4401)
            return
        raw_token = auth_header[7:].strip()
        try:
            claims = decode_access_token(raw_token)
            user_id = claims["sub"]
            session_id = claims["sid"]
        except (jwt.PyJWTError, KeyError):
            await websocket.close(code=4401)
            return

    if not user_id or not session_id:
        await websocket.close(code=4401)
        return

    # Short-lived DB verification — connection is returned to pool BEFORE accepting WS stream (SEC-001)
    now = datetime.now(UTC)
    async with AsyncSessionLocal() as db:
        sess_res = await db.execute(
            select(SessionRecord).where(
                SessionRecord.id == session_id,
                SessionRecord.user_id == user_id,
            )
        )
        sess = sess_res.scalar_one_or_none()
        user_obj = await db.get(User, user_id)
        if (
            sess is None
            or sess.revoked_at is not None
            or _ensure_utc(sess.expires_at) <= now
            or user_obj is None
            or not user_obj.is_active
        ):
            await websocket.close(code=4401)
            return

    connected = await ws_hub.connect(user_id, websocket, session_id=session_id)
    if not connected:
        return

    try:
        await websocket.send_json(
            {
                "event": "system_health",
                "timestamp_utc": datetime.now(UTC).isoformat(),
                "account_id": None,
                "payload": {"status": "connected", "app": "DBS TRADE"},
            }
        )
        while True:
            msg = await websocket.receive_text()
            if len(msg.encode("utf-8")) > _MAX_WS_MESSAGE_BYTES:
                await websocket.close(code=1009)
                return
            if msg == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        pass
    except Exception:
        logger.debug("WebSocket connection closed abnormally for user=%s", user_id)
    finally:
        ws_hub.disconnect(user_id, websocket)
