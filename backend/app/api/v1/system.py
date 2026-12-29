"""System health, audit logs, notifications, and WebSocket router."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import jwt
from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect, status
from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_user
from app.core.config import get_settings
from app.core.rate_limit import ws_ticket_store
from app.core.security import decode_access_token
from app.database.session import get_db
from app.models.entities import AuditLog, Notification, SessionRecord, User
from app.monitoring.ws_hub import ws_hub

router = APIRouter(tags=["System & Monitoring"])


@router.get("/system/health")
async def system_health(db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    settings = get_settings()
    db_ok = False
    try:
        await db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False

    return {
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
        },
    }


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
        select(Notification).where(
            Notification.user_id == current_user.id,
            Notification.is_read.is_(False),
        )
    )
    rows = res.scalars().all()
    for n in rows:
        n.is_read = True
        n.read_at = now
    await db.commit()
    return {"status": "ok", "marked_read": len(rows)}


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
    return {"status": "ok", "deleted": int(res.rowcount or 0)}


@router.websocket("/ws")
async def websocket_endpoint(
    websocket: WebSocket,
    ticket: str = Query(default=""),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Authenticated WebSocket stream.

    DBS-SEC-014 hardening:
    - Rejects raw JWTs in URL query string (?token=...).
    - Accepts single-use ?ticket=... (from POST /auth/ws-ticket) OR Authorization: Bearer header.
    - Verifies SessionRecord.revoked_at IS NULL and User.is_active IS True against DB.
    """
    user_id: str | None = None
    session_id: str | None = None

    # Reject legacy raw JWT query parameter to prevent token leakage in proxy/browser logs
    if websocket.query_params.get("token"):
        await websocket.close(code=4401)
        return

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

    # Verify session has not been revoked and user is active
    sess_res = await db.execute(
        select(SessionRecord).where(
            SessionRecord.id == session_id,
            SessionRecord.user_id == user_id,
        )
    )
    sess = sess_res.scalar_one_or_none()
    user_obj = await db.get(User, user_id)
    if sess is None or sess.revoked_at is not None or user_obj is None or not user_obj.is_active:
        await websocket.close(code=4401)
        return

    await ws_hub.connect(user_id, websocket)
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
            if msg == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        ws_hub.disconnect(user_id, websocket)
