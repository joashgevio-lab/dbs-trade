"""Background monitoring worker for DBS TRADE (heartbeat staleness & reconciliation alerts).

NOTE: This worker NEVER releases a TradeCycle lock on timeout. If an EA heartbeat goes stale
while a cycle is active, it marks connection OFFLINE and raises alerts (fail-closed).
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from app.audit.service import create_notification, record_audit
from app.core.config import get_settings
from app.core.logging import get_logger
from app.database.session import AsyncSessionLocal
from app.decision.pipeline import run_pending_order_reanalysis
from app.market_data.validator import Candle
from app.models.entities import (
    AccountSnapshot,
    BrokerAccount,
    LotSetting,
    MarketData,
    MT5Connection,
    PendingOrder,
    RiskSetting,
    TradeCycle,
)
from app.strategies.modes import default_mode_configs
from app.trade_cycle.manager import CycleState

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


async def check_pending_order_reanalyses_once() -> int:
    """v2.0.2: Re-evaluate active untouched pending orders on Full AI Mode accounts when near expiry or periodic interval elapsed."""
    now = datetime.now(UTC)
    reanalyzed = 0
    async with AsyncSessionLocal() as db:
        res = await db.execute(
            select(BrokerAccount).where(
                BrokerAccount.full_ai_mode_enabled.is_(True),
                BrokerAccount.emergency_stop_active.is_(False),
            )
        )
        accounts = res.scalars().all()
        for acct in accounts:
            cyc_res = await db.execute(
                select(TradeCycle).where(
                    TradeCycle.broker_account_id == acct.id,
                    TradeCycle.is_active_lock.is_(True),
                    TradeCycle.state == CycleState.ORDER_PENDING.value,
                )
            )
            cyc = cyc_res.scalar_one_or_none()
            if cyc is None:
                continue
            mt5_res = await db.execute(
                select(MT5Connection).where(MT5Connection.broker_account_id == acct.id)
            )
            mt5 = mt5_res.scalar_one_or_none()
            if mt5 is None or mt5.connection_status != "ONLINE" or mt5.reconciliation_status != "OK":
                continue

            po_res = await db.execute(
                select(PendingOrder)
                .where(PendingOrder.trade_cycle_id == cyc.id, PendingOrder.status == "PLACED")
                .order_by(PendingOrder.created_at.desc())
                .limit(1)
            )
            po = po_res.scalar_one_or_none()
            if po is None:
                continue

            near_expiry = False
            if po.expiration_utc is not None:
                exp = po.expiration_utc if po.expiration_utc.tzinfo else po.expiration_utc.replace(tzinfo=UTC)
                near_expiry = 0 < (exp - now).total_seconds() <= 300

            interval = max(300, acct.pending_reanalysis_cooldown_sec * 2)
            periodic_due = po.last_reanalyzed_at is None
            if po.last_reanalyzed_at is not None:
                last_ra = (
                    po.last_reanalyzed_at
                    if po.last_reanalyzed_at.tzinfo
                    else po.last_reanalyzed_at.replace(tzinfo=UTC)
                )
                periodic_due = (now - last_ra).total_seconds() >= interval

            if not (near_expiry or periodic_due):
                continue

            candles_by_tf: dict[str, list[Candle]] = {}
            for tf_name in ("H1", "M30", "M15", "M5", "M1"):
                c_res = await db.execute(
                    select(MarketData)
                    .where(
                        MarketData.broker_account_id == acct.id,
                        func.upper(MarketData.symbol) == acct.active_symbol.strip().upper(),
                        MarketData.timeframe == tf_name,
                        MarketData.is_closed.is_(True),
                    )
                    .order_by(MarketData.candle_time_utc.desc())
                    .limit(60)
                )
                rows = list(reversed(c_res.scalars().all()))
                candles_by_tf[tf_name] = [
                    Candle(
                        time_utc=r.candle_time_utc if r.candle_time_utc.tzinfo else r.candle_time_utc.replace(tzinfo=UTC),
                        open=r.open,
                        high=r.high,
                        low=r.low,
                        close=r.close,
                        tick_volume=int(r.tick_volume),
                        spread_points=float(r.spread_points or 0.0),
                        is_closed=True,
                    )
                    for r in rows
                ]
            if len(candles_by_tf["M5"]) < 10 and len(candles_by_tf["M15"]) < 10:
                continue

            snap_res = await db.execute(
                select(AccountSnapshot)
                .where(AccountSnapshot.broker_account_id == acct.id)
                .order_by(AccountSnapshot.created_at.desc())
                .limit(1)
            )
            risk_res = await db.execute(select(RiskSetting).where(RiskSetting.broker_account_id == acct.id))
            lot_res = await db.execute(select(LotSetting).where(LotSetting.broker_account_id == acct.id))
            mode_cfg = default_mode_configs().get(acct.active_mode, default_mode_configs()["INTRADAY"])

            outcome = await run_pending_order_reanalysis(
                db,
                account=acct,
                mt5_conn=mt5,
                latest_snapshot=snap_res.scalar_one_or_none(),
                risk_setting=risk_res.scalar_one_or_none(),
                lot_setting=lot_res.scalar_one_or_none(),
                mode_config=mode_cfg,
                candles_by_tf=candles_by_tf,
                trigger_reason="PENDING_NEAR_EXPIRY" if near_expiry else "WORKER_PERIODIC_REANALYSIS",
            )
            if outcome.ai_called:
                reanalyzed += 1
        if reanalyzed:
            await db.commit()
    return reanalyzed


async def run_forever(interval_seconds: int = 15) -> None:
    logger.info("DBS TRADE background monitoring worker started.")
    while True:
        try:
            await check_stale_heartbeats_once()
            await check_pending_order_reanalyses_once()
        except Exception as exc:
            logger.error("Worker cycle error: %s", exc)
        await asyncio.sleep(interval_seconds)


if __name__ == "__main__":
    asyncio.run(run_forever())
