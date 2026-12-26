"""Background monitoring worker for DBS TRADE (heartbeat staleness & reconciliation alerts).

NOTE: This worker NEVER releases a TradeCycle lock on timeout. If an EA heartbeat goes stale
while a cycle is active, it marks connection OFFLINE and raises alerts (fail-closed).
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.audit.service import create_notification, record_audit
from app.core.config import get_settings
from app.core.logging import get_logger
from app.database.session import AsyncSessionLocal
from app.models.entities import BrokerAccount, MT5Connection, TradeCycle

logger = get_logger("dbs_trade.worker")


async def check_stale_heartbeats_once() -> int:
    settings = get_settings()
    cutoff = datetime.now(UTC) - timedelta(seconds=settings.ea_heartbeat_stale_seconds)
    marked_offline = 0
    async with AsyncSessionLocal() as db:
        res = await db.execute(
            select(MT5Connection).where(MT5Connection.connection_status == "ONLINE")
        )
        connections = res.scalars().all()
        for conn in connections:
            hb = conn.last_heartbeat_at
            if hb is not None and hb.tzinfo is None:
                hb = hb.replace(tzinfo=UTC)
            if hb is None or hb < cutoff:
                conn.connection_status = "OFFLINE"
                marked_offline += 1
                acct = await db.get(BrokerAccount, conn.broker_account_id)
                if acct:
                    # Check if there is an active cycle: fail-closed warning, NEVER release lock
                    cyc_res = await db.execute(
                        select(TradeCycle).where(
                            TradeCycle.broker_account_id == acct.id,
                            TradeCycle.is_active_lock.is_(True),
                        )
                    )
                    active_cyc = cyc_res.scalar_one_or_none()
                    await create_notification(
                        db,
                        user_id=acct.user_id,
                        broker_account_id=acct.id,
                        category="EA_OFFLINE",
                        severity="CRITICAL" if active_cyc else "WARNING",
                        title="MT5 EA Heartbeat Stale / Offline",
                        message=(
                            "Koneksi EA terputus. Entry baru diblokir (fail-closed). "
                            "SL/TP broker pada posisi terbuka tetap aktif."
                        ),
                        metadata={"active_cycle_id": active_cyc.id if active_cyc else None},
                    )
                    await record_audit(
                        db,
                        event_type="EA_HEARTBEAT_STALE",
                        resource_type="mt5_connection",
                        actor_type="SYSTEM",
                        user_id=acct.user_id,
                        broker_account_id=acct.id,
                        resource_id=conn.id,
                        severity="WARNING",
                        details={"active_cycle_locked": active_cyc is not None},
                    )
        if marked_offline:
            await db.commit()
    return marked_offline


async def run_forever(interval_seconds: int = 15) -> None:
    logger.info("DBS TRADE background monitoring worker started.")
    while True:
        try:
            await check_stale_heartbeats_once()
        except Exception as exc:
            logger.error("Worker cycle error: %s", exc)
        await asyncio.sleep(interval_seconds)


if __name__ == "__main__":
    asyncio.run(run_forever())
