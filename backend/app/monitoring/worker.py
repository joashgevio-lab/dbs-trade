"""Background monitoring worker for DBS TRADE (heartbeat staleness, nonce pruning & alerts).

NOTE: This worker NEVER releases a TradeCycle lock on timeout. If an EA heartbeat goes stale
while a cycle is active, it marks connection OFFLINE and raises alerts (fail-closed).
"""

from __future__ import annotations

import asyncio
import signal
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select

import app.database.session as db_session_mod
from app.audit.service import create_notification, record_audit
from app.core.config import get_settings
from app.core.logging import get_logger
from app.core.rate_limit import close_redis_client
from app.models.entities import BrokerAccount, EANonce, MT5Connection, TradeCycle

logger = get_logger("dbs_trade.worker")


async def check_stale_heartbeats_once() -> int:
    """Detect stale EA heartbeats and mark connections OFFLINE with per-account error isolation."""
    settings = get_settings()
    cutoff = datetime.now(UTC) - timedelta(seconds=settings.ea_heartbeat_stale_seconds)
    marked_offline = 0

    async with db_session_mod.AsyncSessionLocal() as db:
        res = await db.execute(
            select(MT5Connection.id).where(MT5Connection.connection_status == "ONLINE")
        )
        conn_ids = list(res.scalars().all())

    for conn_id in conn_ids:
        try:
            async with db_session_mod.AsyncSessionLocal() as db:
                conn = await db.get(MT5Connection, conn_id)
                if conn is None or conn.connection_status != "ONLINE":
                    continue
                hb = conn.last_heartbeat_at
                if hb is not None and hb.tzinfo is None:
                    hb = hb.replace(tzinfo=UTC)
                if hb is not None and hb >= cutoff:
                    continue

                conn.connection_status = "OFFLINE"
                marked_offline += 1
                acct = await db.get(BrokerAccount, conn.broker_account_id)
                if acct:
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
                await db.commit()
        except Exception as exc:
            logger.error("Heartbeat staleness check failed for conn=%s: %s", conn_id, exc, exc_info=True)
    return marked_offline


async def prune_expired_ea_nonces_once() -> int:
    """Periodically prune expired EA anti-replay nonces off the request hot path (SEC-026)."""
    now = datetime.now(UTC)
    async with db_session_mod.AsyncSessionLocal() as db:
        res = await db.execute(delete(EANonce).where(EANonce.expires_at < now))
        await db.commit()
        return int(getattr(res, "rowcount", 0) or 0)


async def check_pending_order_reanalyses_once() -> int:
    """Background pending auto-reanalysis intentionally disabled: orders wait until close (0 tokens)."""
    return 0


async def run_forever(interval_seconds: int = 15) -> None:
    logger.info("DBS TRADE background monitoring worker started.")
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except NotImplementedError:
            pass

    cycle_num = 0
    try:
        while not stop_event.is_set():
            cycle_num += 1
            try:
                await asyncio.wait_for(check_stale_heartbeats_once(), timeout=30.0)
                if cycle_num % 20 == 0:
                    await asyncio.wait_for(prune_expired_ea_nonces_once(), timeout=15.0)
            except Exception as exc:
                logger.error("Worker cycle error: %s", exc, exc_info=True)
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=interval_seconds)
            except TimeoutError:
                pass
    finally:
        close_redis_client()
        await db_session_mod.engine.dispose()
        logger.info("DBS TRADE background monitoring worker stopped cleanly.")


if __name__ == "__main__":
    asyncio.run(run_forever())
