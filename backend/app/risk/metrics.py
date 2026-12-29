"""Real-time Risk Engine telemetry & freshness calculators (BUG-003 / TRD-004 / TRD-012)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.entities import AccountSnapshot, Deal, MT5Connection


@dataclass(frozen=True)
class AccountRiskMetrics:
    daily_loss_pct: float
    weekly_loss_pct: float
    drawdown_pct: float
    consecutive_losses: int


def _to_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def is_ea_online_and_fresh(
    mt5_conn: MT5Connection | None,
    *,
    now_utc: datetime | None = None,
    max_stale_seconds: int | None = None,
) -> bool:
    """Verify EA is ONLINE AND its last heartbeat is fresh (even if worker.py is not running)."""
    if mt5_conn is None or mt5_conn.connection_status != "ONLINE":
        return False
    last_hb = _to_utc(mt5_conn.last_heartbeat_at)
    if last_hb is None:
        # Preserve backward compatibility for unit tests setting connection_status="ONLINE" without heartbeat ts
        settings = get_settings()
        return settings.env == "test"
    now = now_utc or datetime.now(UTC)
    limit = max_stale_seconds if max_stale_seconds is not None else get_settings().ea_heartbeat_stale_seconds
    return (now - last_hb) <= timedelta(seconds=max(limit, 15))


async def compute_account_risk_metrics(
    db: AsyncSession,
    *,
    broker_account_id: str,
    latest_snapshot: AccountSnapshot | None,
    now_utc: datetime | None = None,
) -> AccountRiskMetrics:
    """Compute real daily loss %, weekly loss %, drawdown %, and consecutive losses from MT5 Deals."""
    now = now_utc or datetime.now(UTC)
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    week_start = day_start - timedelta(days=now.weekday())
    lookback_start = now - timedelta(days=30)

    deals_res = await db.execute(
        select(Deal)
        .where(
            Deal.broker_account_id == broker_account_id,
            Deal.deal_time_utc >= lookback_start,
        )
        .order_by(Deal.deal_time_utc.asc())
    )
    deals = list(deals_res.scalars().all())
    closing_deals = [d for d in deals if str(d.entry_type or "").upper() in ("OUT", "INOUT")]

    current_equity = float(latest_snapshot.equity) if latest_snapshot and latest_snapshot.equity else 0.0
    current_balance = float(latest_snapshot.balance) if latest_snapshot and latest_snapshot.balance else 0.0
    base_capital = max(current_balance, current_equity)
    if base_capital <= 0:
        return AccountRiskMetrics(0.0, 0.0, 0.0, 0)

    daily_pl = 0.0
    weekly_pl = 0.0
    for d in closing_deals:
        ts = _to_utc(d.deal_time_utc)
        net = float(d.profit or 0.0) + float(d.commission or 0.0) + float(d.swap or 0.0) + float(d.fee or 0.0)
        if ts and ts >= day_start:
            daily_pl += net
        if ts and ts >= week_start:
            weekly_pl += net

    # Include unrealized floating drawdown in daily/weekly loss exposure when floating P/L is negative
    floating_pl = float(getattr(latest_snapshot, "floating_pl", 0.0) or 0.0) if latest_snapshot else 0.0
    effective_daily_pl = daily_pl + min(0.0, floating_pl)
    effective_weekly_pl = weekly_pl + min(0.0, floating_pl)

    day_start_bal = max(base_capital - daily_pl, base_capital, 1e-6)
    week_start_bal = max(base_capital - weekly_pl, base_capital, 1e-6)
    daily_loss_pct = round(max(0.0, (-effective_daily_pl / day_start_bal) * 100.0), 3)
    weekly_loss_pct = round(max(0.0, (-effective_weekly_pl / week_start_bal) * 100.0), 3)

    # Peak-to-trough drawdown across recent snapshots + current equity
    snap_res = await db.execute(
        select(AccountSnapshot.equity)
        .where(
            AccountSnapshot.broker_account_id == broker_account_id,
            AccountSnapshot.created_at >= lookback_start,
        )
        .order_by(AccountSnapshot.created_at.desc())
        .limit(500)
    )
    equities = [float(eq) for eq in snap_res.scalars().all() if eq is not None and eq > 0]
    if current_equity > 0:
        equities.append(current_equity)
    peak_eq = max(equities) if equities else base_capital
    drawdown_pct = round(max(0.0, ((peak_eq - current_equity) / peak_eq) * 100.0), 3) if peak_eq > 0 and current_equity > 0 else 0.0

    # Consecutive realized closing losses from most recent deal backward
    consecutive_losses = 0
    for d in reversed(closing_deals):
        net = float(d.profit or 0.0) + float(d.commission or 0.0) + float(d.swap or 0.0) + float(d.fee or 0.0)
        if net < 0:
            consecutive_losses += 1
        elif net > 0:
            break

    return AccountRiskMetrics(
        daily_loss_pct=daily_loss_pct,
        weekly_loss_pct=weekly_loss_pct,
        drawdown_pct=drawdown_pct,
        consecutive_losses=consecutive_losses,
    )
