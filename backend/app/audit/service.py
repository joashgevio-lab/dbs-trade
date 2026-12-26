"""Audit log and notification persistence helpers (with mandatory secret redaction)."""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger, redact_payload
from app.models.entities import AuditLog, Notification

logger = get_logger("dbs_trade.audit")


async def record_audit(
    db: AsyncSession,
    *,
    event_type: str,
    resource_type: str,
    actor_type: str = "SYSTEM",
    user_id: str | None = None,
    broker_account_id: str | None = None,
    resource_id: str | None = None,
    severity: str = "INFO",
    details: dict[str, Any] | None = None,
    ip_address: str | None = None,
    commit: bool = False,
) -> AuditLog:
    sanitized = redact_payload(details or {})
    entry = AuditLog(
        user_id=user_id,
        broker_account_id=broker_account_id,
        actor_type=actor_type,
        event_type=event_type,
        resource_type=resource_type,
        resource_id=resource_id,
        severity=severity,
        details_json=sanitized,
        ip_address=ip_address,
    )
    db.add(entry)
    if commit:
        await db.commit()
    logger.info(
        "audit:%s",
        event_type,
        extra={
            "structured_data": {
                "event_type": event_type,
                "resource_type": resource_type,
                "resource_id": resource_id,
                "severity": severity,
                "details": sanitized,
            }
        },
    )
    return entry


async def create_notification(
    db: AsyncSession,
    *,
    user_id: str,
    category: str,
    title: str,
    message: str,
    severity: str = "INFO",
    broker_account_id: str | None = None,
    metadata: dict[str, Any] | None = None,
    commit: bool = False,
) -> Notification:
    notif = Notification(
        user_id=user_id,
        broker_account_id=broker_account_id,
        category=category,
        severity=severity,
        title=title,
        message=message,
        metadata_json=redact_payload(metadata or {}),
    )
    db.add(notif)
    if commit:
        await db.commit()
    return notif
