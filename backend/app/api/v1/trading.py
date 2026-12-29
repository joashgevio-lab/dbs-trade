"""REST API router for Dashboard, Accounts, Trading Controls, Risk, Lot, Orders, Positions, History & Trade Cycles."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import create_notification, record_audit
from app.auth.dependencies import get_current_user, get_owned_account
from app.database.session import get_db
from app.lot.calculator import BrokerSymbolSpec, calculate_and_validate_lot
from app.models.entities import (
    AccountSnapshot,
    AIActiveConfig,
    AIAnalysis,
    AIProvider,
    AuditLog,
    BrokerAccount,
    Deal,
    DetectedSetup,
    DualAIConsensusRun,
    LotSetting,
    MT5Connection,
    Notification,
    PendingOrder,
    Position,
    RiskSetting,
    TradeCommand,
    TradeCycle,
    User,
)
from app.risk.engine import (
    BALANCED_PRESET_VALUES,
    CONFIGURABLE_RISK_POLICIES,
    RISK_MODE_CATALOG,
    RiskOperatingMode,
    resolve_effective_risk_config,
)
from app.trade_cycle.manager import CycleState, trade_cycle_manager

router = APIRouter(tags=["Dashboard, Trading, Risk & Lot"])


class BrokerAccountCreate(BaseModel):
    label: str = Field(min_length=2, max_length=120)
    broker_name: str = Field(min_length=2, max_length=120)
    account_number: str = Field(min_length=2, max_length=64)
    server_name: str = Field(min_length=2, max_length=120)
    environment: str = Field(default="DEMO", pattern="^(DEMO|LIVE)$")
    currency: str = Field(default="USD", max_length=16)
    active_symbol: str = Field(default="XAUUSD", max_length=24, pattern=r"^[A-Za-z0-9._-]{2,24}$")


class LiveActivationRequest(BaseModel):
    confirm_live_risk_acknowledgement: bool = False
    confirmation_phrase: str = ""


class RiskSettingsUpdate(BaseModel):
    account_id: str | None = None
    require_stop_loss: bool = True
    min_risk_reward: float = Field(ge=0.2, le=20.0)
    max_risk_per_trade_pct: float = Field(gt=0.0, le=50.0)
    max_daily_loss_pct: float = Field(gt=0.0, le=80.0)
    max_weekly_loss_pct: float = Field(gt=0.0, le=90.0)
    max_drawdown_pct: float = Field(gt=0.0, le=90.0)
    max_consecutive_losses: int = Field(ge=1, le=50)
    max_spread_points: float = Field(gt=0.0, le=1000.0)
    max_slippage_points: float = Field(ge=0.0, le=500.0)
    max_margin_usage_pct: float = Field(gt=0.0, le=95.0)
    min_margin_level_pct: float = Field(ge=50.0, le=10000.0)
    max_holding_minutes: int = Field(ge=5, le=43200)
    allow_overnight: bool = False
    allow_weekend: bool = False
    news_filter_enabled: bool = False
    emergency_close_positions_policy: str = Field(
        default="MANUAL_CONFIRM", pattern="^(MANUAL_CONFIRM|AUTO_ON_EMERGENCY)$"
    )
    confirm_risk_parameters: bool = False
    # v2.0.3 additive five-mode & per-parameter controls
    risk_mode: str | None = Field(default=None, pattern="^(PROTECTED|BALANCED|AGGRESSIVE|CUSTOM|OFF)$")
    parameter_states: dict[str, bool] | None = None
    acknowledge_aggressive: bool = False
    acknowledge_off: bool = False


class RiskModeSelectRequest(BaseModel):
    account_id: str | None = None
    risk_mode: str = Field(pattern="^(PROTECTED|BALANCED|AGGRESSIVE|CUSTOM|OFF)$")
    apply_preset: bool = False
    acknowledge_aggressive: bool = False
    acknowledge_off: bool = False
    parameter_states: dict[str, bool] | None = None


class LotSettingsUpdate(BaseModel):
    account_id: str | None = None
    lot_mode: str = Field(pattern="^(MANUAL|AUTO)$")
    manual_lot_size: float | None = Field(default=None, gt=0.0, le=100.0)
    auto_lot_basis: str = Field(default="EQUITY", pattern="^(BALANCE|EQUITY)$")
    auto_risk_percent: float | None = Field(default=None, gt=0.0, le=10.0)
    confirm_lot_parameters: bool = False


class TradingToggleRequest(BaseModel):
    account_id: str | None = None


class EmergencyStopRequest(BaseModel):
    account_id: str | None = None
    cancel_pending_orders: bool = False
    confirm_close_open_positions: bool = False
    reason: str = Field(default="User triggered emergency stop", max_length=255)


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def _effective_deal_cutoff(
    *,
    window_cutoff: datetime | None,
    analytics_reset_at: datetime | None,
    include_before_reset: bool = False,
) -> datetime | None:
    win = _as_utc(window_cutoff)
    if include_before_reset or analytics_reset_at is None:
        return win
    reset_utc = _as_utc(analytics_reset_at)
    if win is None:
        return reset_utc
    if reset_utc is None:
        return win
    return max(win, reset_utc)


def _compute_deal_analytics(
    deals: list[Deal],
    reference_balance: float | None = None,
) -> dict[str, Any]:
    """Compute real realized performance metrics from MT5 closed deals (never fabricated)."""
    closed_deals = [d for d in deals if (d.entry_type or "").upper() in ("OUT", "INOUT")]
    closed_deals.sort(key=lambda d: d.deal_time_utc)

    total_trades = len(closed_deals)
    if total_trades == 0:
        return {
            "total_trades": 0,
            "winning_trades": 0,
            "losing_trades": 0,
            "win_rate_pct": 0.0,
            "gross_profit": 0.0,
            "gross_loss": 0.0,
            "net_profit": 0.0,
            "profit_factor": 0.0,
            "max_drawdown_pct": 0.0,
            "average_win": 0.0,
            "average_loss": 0.0,
            "equity_curve": [],
            "equity_sparkline": [],
            "daily_breakdown": [],
        }

    wins: list[float] = []
    losses: list[float] = []
    cumulative = 0.0
    base_equity = reference_balance if (reference_balance is not None and reference_balance > 0) else 0.0
    # Reconstruct starting equity before the window's net P/L if balance is available
    total_window_pl = sum((d.profit + d.commission + d.swap + d.fee) for d in closed_deals)
    start_equity = max(0.0, base_equity - total_window_pl) if base_equity > 0 else 0.0
    peak_equity = start_equity
    max_dd_pct = 0.0

    equity_curve: list[dict[str, Any]] = []
    equity_sparkline: list[float] = []
    daily_map: dict[str, dict[str, Any]] = {}

    for d in closed_deals:
        pnl = round(float(d.profit + d.commission + d.swap + d.fee), 2)
        if pnl > 0:
            wins.append(pnl)
        elif pnl < 0:
            losses.append(pnl)

        cumulative = round(cumulative + pnl, 2)
        equity_curve.append({"time_utc": d.deal_time_utc.isoformat(), "cumulative_pl": cumulative})
        equity_sparkline.append(cumulative)

        current_eq = start_equity + cumulative
        if current_eq > peak_equity:
            peak_equity = current_eq
        if peak_equity > 0 and current_eq < peak_equity:
            dd_pct = ((peak_equity - current_eq) / peak_equity) * 100.0
            if dd_pct > max_dd_pct:
                max_dd_pct = dd_pct

        day_key = d.deal_time_utc.date().isoformat()
        if day_key not in daily_map:
            daily_map[day_key] = {"date": day_key, "trades": 0, "net_profit": 0.0}
        daily_map[day_key]["trades"] += 1
        daily_map[day_key]["net_profit"] = round(daily_map[day_key]["net_profit"] + pnl, 2)

    gross_profit = round(sum(wins), 2)
    gross_loss = round(abs(sum(losses)), 2)
    net_profit = round(gross_profit - gross_loss, 2)
    win_rate_pct = round((len(wins) / total_trades) * 100.0, 2)
    profit_factor = round(gross_profit / gross_loss, 2) if gross_loss > 0 else (999.99 if gross_profit > 0 else 0.0)
    average_win = round(gross_profit / len(wins), 2) if wins else 0.0
    average_loss = round(-gross_loss / len(losses), 2) if losses else 0.0

    return {
        "total_trades": total_trades,
        "winning_trades": len(wins),
        "losing_trades": len(losses),
        "win_rate_pct": win_rate_pct,
        "gross_profit": gross_profit,
        "gross_loss": gross_loss,
        "net_profit": net_profit,
        "profit_factor": profit_factor,
        "max_drawdown_pct": round(max_dd_pct, 2),
        "average_win": average_win,
        "average_loss": average_loss,
        "equity_curve": equity_curve,
        "equity_sparkline": equity_sparkline[-30:],
        "daily_breakdown": [daily_map[k] for k in sorted(daily_map.keys())],
    }


@router.get("/accounts")
async def list_accounts(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    res = await db.execute(
        select(BrokerAccount)
        .where(BrokerAccount.user_id == current_user.id)
        .order_by(BrokerAccount.created_at.asc())
    )
    return [
        {
            "id": a.id,
            "label": a.label,
            "broker_name": a.broker_name,
            "account_number": a.account_number,
            "server_name": a.server_name,
            "environment": a.environment,
            "currency": a.currency,
            "active_symbol": a.active_symbol,
            "active_mode": a.active_mode,
            "pending_next_mode": a.pending_next_mode,
            "auto_trading_enabled": a.auto_trading_enabled,
            "live_trading_enabled": a.live_trading_enabled,
            "emergency_stop_active": a.emergency_stop_active,
        }
        for a in res.scalars().all()
    ]


@router.post("/accounts", status_code=status.HTTP_201_CREATED)
async def create_account(
    payload: BrokerAccountCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    # Safe defaults: auto_trading OFF, live_trading OFF, risk/lot unconfigured until user explicitly confirms
    acct = BrokerAccount(
        user_id=current_user.id,
        label=payload.label.strip(),
        broker_name=payload.broker_name.strip(),
        account_number=payload.account_number.strip(),
        server_name=payload.server_name.strip(),
        environment=payload.environment,
        currency=payload.currency.upper(),
        active_symbol=payload.active_symbol.upper(),
        active_mode="INTRADAY",
        auto_trading_enabled=False,
        live_trading_enabled=False,
        emergency_stop_active=False,
    )
    db.add(acct)
    await db.flush()
    db.add(RiskSetting(broker_account_id=acct.id, configured_by_user=False, max_open_positions=1, max_pending_orders=1))
    db.add(LotSetting(broker_account_id=acct.id, lot_mode="MANUAL", manual_lot_size=None, configured_by_user=False))
    await record_audit(
        db,
        event_type="BROKER_ACCOUNT_CREATED",
        resource_type="broker_account",
        actor_type="USER",
        user_id=current_user.id,
        broker_account_id=acct.id,
        resource_id=acct.id,
        details={"environment": acct.environment, "symbol": acct.active_symbol},
    )
    await db.commit()
    return {
        "id": acct.id,
        "label": acct.label,
        "environment": acct.environment,
        "active_symbol": acct.active_symbol,
        "active_mode": acct.active_mode,
        "auto_trading_enabled": False,
        "live_trading_enabled": False,
    }


@router.post("/accounts/{account_id}/activate-live")
async def activate_live_trading(
    account_id: str,
    payload: LiveActivationRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    acct = await get_owned_account(db, user_id=current_user.id, account_id=account_id)
    if not payload.confirm_live_risk_acknowledgement or payload.confirmation_phrase.strip().upper() != "ENABLE LIVE DBS TRADE":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Explicit risk confirmation and phrase 'ENABLE LIVE DBS TRADE' are required.",
        )
    acct.environment = "LIVE"
    acct.live_trading_enabled = True
    acct.live_risk_confirmed_at = datetime.now(UTC)
    await record_audit(
        db,
        event_type="LIVE_TRADING_ENABLED",
        resource_type="broker_account",
        actor_type="USER",
        user_id=current_user.id,
        broker_account_id=acct.id,
        resource_id=acct.id,
        severity="WARNING",
        details={"confirmed_at": acct.live_risk_confirmed_at.isoformat()},
    )
    await db.commit()
    return {"account_id": acct.id, "live_trading_enabled": True, "confirmed_at": acct.live_risk_confirmed_at.isoformat()}


@router.get("/dashboard")
async def get_dashboard(
    account_id: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    res = await db.execute(select(BrokerAccount).where(BrokerAccount.user_id == current_user.id))
    acct = None
    for candidate in res.scalars().all():
        if account_id is None or candidate.id == account_id:
            acct = candidate
            break

    ai_cfg_res = await db.execute(select(AIActiveConfig).where(AIActiveConfig.user_id == current_user.id))
    ai_cfg = ai_cfg_res.scalar_one_or_none()
    ai_is_connected = bool(ai_cfg and ai_cfg.credential_id and ai_cfg.provider_id and ai_cfg.model_id)
    ai_provider_name = None
    if ai_is_connected and ai_cfg and ai_cfg.provider_id:
        p = await db.get(AIProvider, ai_cfg.provider_id)
        ai_provider_name = p.display_name if p else None

    if acct is None:
        return {
            "app_name": "DBS TRADE",
            "has_account": False,
            "active_mode": "INTRADAY",
            "auto_trading_enabled": False,
            "ai_provider": ai_provider_name,
            "ai_model": ai_cfg.model_id if ai_is_connected and ai_cfg else None,
            "message": "Belum ada akun broker MT5 yang terhubung.",
        }

    mt5_res = await db.execute(select(MT5Connection).where(MT5Connection.broker_account_id == acct.id))
    mt5 = mt5_res.scalar_one_or_none()
    snap_res = await db.execute(
        select(AccountSnapshot)
        .where(AccountSnapshot.broker_account_id == acct.id)
        .order_by(AccountSnapshot.created_at.desc())
        .limit(1)
    )
    snap = snap_res.scalar_one_or_none()
    active_cycle = await trade_cycle_manager.get_active_cycle(db, acct.id)

    pend_res = await db.execute(
        select(PendingOrder)
        .where(PendingOrder.broker_account_id == acct.id, PendingOrder.status == "PLACED")
        .order_by(PendingOrder.created_at.desc())
        .limit(1)
    )
    active_pending = pend_res.scalar_one_or_none()

    pos_res = await db.execute(
        select(Position)
        .where(Position.broker_account_id == acct.id, Position.status.in_(["OPEN", "PARTIAL"]))
        .order_by(Position.created_at.desc())
        .limit(1)
    )
    active_pos = pos_res.scalar_one_or_none()

    risk_res = await db.execute(select(RiskSetting).where(RiskSetting.broker_account_id == acct.id))
    risk_cfg = risk_res.scalar_one_or_none()
    lot_res = await db.execute(select(LotSetting).where(LotSetting.broker_account_id == acct.id))
    lot_cfg = lot_res.scalar_one_or_none()

    cutoff_30d = _effective_deal_cutoff(
        window_cutoff=datetime.now(UTC) - timedelta(days=30),
        analytics_reset_at=getattr(acct, "analytics_reset_at", None),
        include_before_reset=False,
    )
    deals_30d_res = await db.execute(
        select(Deal)
        .where(Deal.broker_account_id == acct.id, Deal.deal_time_utc >= cutoff_30d)
        .order_by(Deal.deal_time_utc.asc())
    )
    deals_30d_filtered = [
        d for d in deals_30d_res.scalars().all()
        if cutoff_30d is None or (_as_utc(d.deal_time_utc) or cutoff_30d) >= cutoff_30d
    ]
    perf_30d_full = _compute_deal_analytics(
        deals_30d_filtered,
        reference_balance=snap.balance if snap else None,
    )

    notif_res = await db.execute(
        select(Notification)
        .where(
            Notification.user_id == current_user.id,
            Notification.is_read.is_(False),
            Notification.severity.in_(["WARNING", "ERROR", "CRITICAL"]),
        )
        .order_by(Notification.created_at.desc())
        .limit(5)
    )
    alerts = [
        {"id": n.id, "severity": n.severity, "title": n.title, "message": n.message, "created_at": n.created_at.isoformat()}
        for n in notif_res.scalars().all()
    ]

    latest_fai_res = await db.execute(
        select(AIAnalysis)
        .where(
            AIAnalysis.broker_account_id == acct.id,
            AIAnalysis.analysis_mode == "FULL_AI_ANALYSIS",
        )
        .order_by(AIAnalysis.created_at.desc())
        .limit(1)
    )
    latest_fai = latest_fai_res.scalar_one_or_none()
    latest_dual_res = await db.execute(
        select(DualAIConsensusRun)
        .where(DualAIConsensusRun.broker_account_id == acct.id)
        .order_by(DualAIConsensusRun.created_at.desc())
        .limit(1)
    )
    latest_dual = latest_dual_res.scalar_one_or_none()
    pending_dual_res = await db.execute(
        select(DualAIConsensusRun)
        .where(
            DualAIConsensusRun.broker_account_id == acct.id,
            DualAIConsensusRun.approval_status == "PENDING_USER",
            DualAIConsensusRun.consensus_status.in_(["CONSENSUS_BUY", "CONSENSUS_SELL"]),
        )
        .order_by(DualAIConsensusRun.created_at.desc())
        .limit(1)
    )
    pending_dual = pending_dual_res.scalar_one_or_none()
    if pending_dual and pending_dual.signal_valid_until is not None:
        vu = pending_dual.signal_valid_until if pending_dual.signal_valid_until.tzinfo else pending_dual.signal_valid_until.replace(tzinfo=UTC)
        if datetime.now(UTC) > vu:
            pending_dual = None
    market_exec_active = bool(
        (acct.full_ai_mode_enabled or str(getattr(acct, "ai_operating_mode", "")).upper() == "DUAL_AI")
        and acct.market_execution_enabled
        and (acct.environment.upper() != "LIVE" or acct.live_market_execution_confirmed_at is not None)
    )

    eff_risk = resolve_effective_risk_config(
        risk_mode=risk_cfg.risk_mode if risk_cfg else RiskOperatingMode.PROTECTED.value,
        values={
            "max_risk_per_trade_pct": risk_cfg.max_risk_per_trade_pct if risk_cfg else None,
            "max_daily_loss_pct": risk_cfg.max_daily_loss_pct if risk_cfg else None,
            "max_weekly_loss_pct": risk_cfg.max_weekly_loss_pct if risk_cfg else None,
            "max_drawdown_pct": risk_cfg.max_drawdown_pct if risk_cfg else None,
            "min_risk_reward": risk_cfg.min_risk_reward if risk_cfg else None,
            "max_consecutive_losses": risk_cfg.max_consecutive_losses if risk_cfg else None,
            "max_spread_points": risk_cfg.max_spread_points if risk_cfg else None,
            "max_slippage_points": risk_cfg.max_slippage_points if risk_cfg else None,
            "max_margin_usage_pct": risk_cfg.max_margin_usage_pct if risk_cfg else None,
            "min_margin_level_pct": risk_cfg.min_margin_level_pct if risk_cfg else None,
            "max_holding_minutes": risk_cfg.max_holding_minutes if risk_cfg else None,
            "allow_overnight": risk_cfg.allow_overnight if risk_cfg else False,
            "allow_weekend": risk_cfg.allow_weekend if risk_cfg else False,
        },
        parameter_states=risk_cfg.parameter_states_json if risk_cfg else {},
    )

    return {
        "app_name": "DBS TRADE",
        "has_account": True,
        "account_id": acct.id,
        "environment": acct.environment,
        "active_symbol": acct.active_symbol,
        "active_mode": acct.active_mode,
        "pending_next_mode": acct.pending_next_mode,
        "auto_trading_enabled": acct.auto_trading_enabled,
        "live_trading_enabled": acct.live_trading_enabled,
        "emergency_stop_active": acct.emergency_stop_active,
        "vps_ea_status": mt5.connection_status if mt5 else "DISCONNECTED",
        "mt5_reconciliation_status": mt5.reconciliation_status if mt5 else "UNKNOWN",
        "last_heartbeat_utc": mt5.last_heartbeat_at.isoformat() if mt5 and mt5.last_heartbeat_at else None,
        "account_metrics": {
            "balance": snap.balance if snap else None,
            "equity": snap.equity if snap else None,
            "free_margin": snap.free_margin if snap else None,
            "used_margin": snap.margin if snap else None,
            "margin_level": snap.margin_level if snap else None,
            "floating_pl": snap.floating_pl if snap else None,
            "current_spread_points": snap.current_spread_points if snap else None,
            "current_bid": snap.current_bid if snap else None,
            "current_ask": snap.current_ask if snap else None,
        },
        "trade_cycle": {
            "state": active_cycle.state if active_cycle else "IDLE",
            "is_locked": active_cycle is not None,
            "setup_id": active_cycle.setup_id if active_cycle else None,
            "locked_mode": active_cycle.trading_mode_locked if active_cycle else None,
            "risk_mode_locked": active_cycle.risk_mode_locked if active_cycle else None,
            "error_message": active_cycle.error_message if active_cycle else None,
        },
        "active_pending_order": (
            {
                "ticket": active_pending.broker_ticket,
                "order_type": active_pending.order_type,
                "volume": active_pending.volume,
                "entry": active_pending.price_open,
                "sl": active_pending.sl,
                "tp": active_pending.tp,
                "modification_count": active_pending.modification_count,
                "thesis_status": active_pending.thesis_status,
                "last_ai_action": active_pending.last_ai_action,
            }
            if active_pending
            else None
        ),
        "active_position": (
            {
                "ticket": active_pos.broker_position_ticket,
                "direction": active_pos.direction,
                "volume": active_pos.volume_current,
                "entry": active_pos.price_open,
                "sl": active_pos.sl,
                "tp": active_pos.tp,
                "floating_pl": active_pos.floating_profit,
            }
            if active_pos
            else None
        ),
        "ai": {
            "enabled": bool(getattr(acct, "ai_enabled", True)),
            "operating_mode": (
                "FULL_AI"
                if (getattr(acct, "ai_operating_mode", "STANDARD") == "STANDARD" and acct.full_ai_mode_enabled)
                else str(getattr(acct, "ai_operating_mode", "STANDARD")).upper()
            ),
            "provider": ai_provider_name,
            "model": ai_cfg.model_id if ai_is_connected and ai_cfg else None,
            "monthly_budget_usd": ai_cfg.monthly_budget_usd if ai_cfg else 10.0,
        },
        "position_protection": {
            "auto_breakeven_enabled": bool(getattr(acct, "auto_breakeven_enabled", False)),
            "breakeven_trigger_pct": float(getattr(acct, "breakeven_trigger_pct", 50.0)),
            "breakeven_offset_points": float(getattr(acct, "breakeven_offset_points", 5.0)),
            "trailing_stop_enabled": bool(getattr(acct, "trailing_stop_enabled", False)),
            "trailing_distance_points": float(getattr(acct, "trailing_distance_points", 250.0)),
            "trailing_step_points": float(getattr(acct, "trailing_step_points", 50.0)),
        },
        "full_ai_mode": {
            "ai_enabled": bool(getattr(acct, "ai_enabled", True)),
            "ai_operating_mode": (
                "FULL_AI"
                if (getattr(acct, "ai_operating_mode", "STANDARD") == "STANDARD" and acct.full_ai_mode_enabled)
                else str(getattr(acct, "ai_operating_mode", "STANDARD")).upper()
            ),
            "enabled": acct.full_ai_mode_enabled,
            "market_execution_enabled": acct.market_execution_enabled,
            "market_execution_active": market_exec_active,
            "max_pending_modifications": acct.max_pending_modifications,
            "pending_reanalysis_cooldown_sec": acct.pending_reanalysis_cooldown_sec,
            "latest_decision": latest_fai.decision if latest_fai else None,
            "latest_bias": latest_fai.market_bias if latest_fai else None,
            "latest_confidence": latest_fai.confidence_score if latest_fai else None,
            "latest_reason": latest_fai.reasoning_summary if latest_fai else None,
            "latest_at": latest_fai.created_at.isoformat() if latest_fai else None,
        },
        "dual_ai": {
            "enabled": str(getattr(acct, "ai_operating_mode", "STANDARD")).upper() == "DUAL_AI",
            "execution_mode": str(getattr(acct, "dual_ai_execution_mode", "ANALYSIS_ONLY")).upper(),
            "ai1_label": (
                f"{acct.dual_ai_ai1_provider_slug} / {acct.dual_ai_ai1_model_id}"
                if acct.dual_ai_ai1_model_id
                else (f"{ai_provider_name} / {ai_cfg.model_id}" if ai_is_connected and ai_cfg else None)
            ),
            "ai2_label": (
                f"{acct.dual_ai_ai2_provider_slug} / {acct.dual_ai_ai2_model_id}"
                if acct.dual_ai_ai2_model_id
                else (f"{ai_provider_name} / {ai_cfg.model_id}" if ai_is_connected and ai_cfg else None)
            ),
            "latest_consensus_status": latest_dual.consensus_status if latest_dual else None,
            "latest_run_at": latest_dual.created_at.isoformat() if latest_dual else None,
            "pending_approval_run_id": pending_dual.id if pending_dual else None,
            "pending_approval_direction": pending_dual.consensus_direction if pending_dual else None,
            "pending_approval_order_type": pending_dual.ai1_order_type if pending_dual else None,
            "pending_approval_entry": pending_dual.ai1_entry_price if pending_dual else None,
            "pending_approval_valid_until": (
                pending_dual.signal_valid_until.isoformat()
                if pending_dual and pending_dual.signal_valid_until
                else None
            ),
        },
        "risk_status": {
            "configured": bool(risk_cfg and (risk_cfg.configured_by_user or (risk_cfg.risk_mode == "OFF" and risk_cfg.off_acknowledged))),
            "single_active_cycle_enforced": True,
            "market_order_disabled": not market_exec_active,
            "risk_mode": eff_risk.risk_mode,
            "pending_risk_mode": risk_cfg.pending_risk_mode if risk_cfg else None,
            "is_risk_off": eff_risk.is_risk_off,
            "status_banner": eff_risk.status_banner,
            "display_notice": eff_risk.display_notice,
            "disabled_policies_count": len(eff_risk.disabled_policies),
        },
        "risk_guard": {
            "max_daily_loss_pct": risk_cfg.max_daily_loss_pct if risk_cfg else None,
            "max_drawdown_pct": risk_cfg.max_drawdown_pct if risk_cfg else None,
            "max_open_positions": 1,
            "max_spread_points": risk_cfg.max_spread_points if risk_cfg else None,
            "lot_mode": lot_cfg.lot_mode if lot_cfg else "MANUAL",
            "configured_lot": lot_cfg.manual_lot_size if lot_cfg else None,
            "auto_risk_percent": lot_cfg.auto_risk_percent if lot_cfg else None,
            "trading_session": (
                "24/5 (Overnight)" if (risk_cfg and risk_cfg.allow_overnight) else "London / NY"
            ),
        },
        "performance_30d": {
            "total_trades": perf_30d_full["total_trades"],
            "winning_trades": perf_30d_full["winning_trades"],
            "losing_trades": perf_30d_full["losing_trades"],
            "win_rate_pct": perf_30d_full["win_rate_pct"],
            "net_profit": perf_30d_full["net_profit"],
            "profit_factor": perf_30d_full["profit_factor"],
            "max_drawdown_pct": perf_30d_full["max_drawdown_pct"],
            "equity_sparkline": perf_30d_full["equity_sparkline"],
            "analytics_reset_at": (
                acct.analytics_reset_at.isoformat() if acct.analytics_reset_at is not None else None
            ),
        },
        "alerts": alerts,
    }


def _risk_values_dict(cfg: RiskSetting) -> dict[str, Any]:
    return {
        "max_risk_per_trade_pct": cfg.max_risk_per_trade_pct,
        "max_daily_loss_pct": cfg.max_daily_loss_pct,
        "max_weekly_loss_pct": cfg.max_weekly_loss_pct,
        "max_drawdown_pct": cfg.max_drawdown_pct,
        "min_risk_reward": cfg.min_risk_reward,
        "max_consecutive_losses": cfg.max_consecutive_losses,
        "max_spread_points": cfg.max_spread_points,
        "max_slippage_points": cfg.max_slippage_points,
        "max_margin_usage_pct": cfg.max_margin_usage_pct,
        "min_margin_level_pct": cfg.min_margin_level_pct,
        "max_holding_minutes": cfg.max_holding_minutes,
        "allow_overnight": cfg.allow_overnight,
        "allow_weekend": cfg.allow_weekend,
    }


def _sanitize_parameter_states(raw: dict[str, bool] | None) -> dict[str, bool]:
    if not raw:
        return {}
    return {k: bool(v) for k, v in raw.items() if k in CONFIGURABLE_RISK_POLICIES}


def _build_risk_settings_payload(
    acct: BrokerAccount, cfg: RiskSetting, active_cycle: TradeCycle | None
) -> dict[str, Any]:
    eff = resolve_effective_risk_config(
        risk_mode=cfg.risk_mode,
        values=_risk_values_dict(cfg),
        parameter_states=cfg.parameter_states_json,
    )
    return {
        "account_id": acct.id,
        "configured_by_user": cfg.configured_by_user,
        "require_stop_loss": cfg.require_stop_loss,
        "min_risk_reward": cfg.min_risk_reward,
        "max_risk_per_trade_pct": cfg.max_risk_per_trade_pct,
        "max_daily_loss_pct": cfg.max_daily_loss_pct,
        "max_weekly_loss_pct": cfg.max_weekly_loss_pct,
        "max_drawdown_pct": cfg.max_drawdown_pct,
        "max_consecutive_losses": cfg.max_consecutive_losses,
        "max_spread_points": cfg.max_spread_points,
        "max_slippage_points": cfg.max_slippage_points,
        "max_margin_usage_pct": cfg.max_margin_usage_pct,
        "min_margin_level_pct": cfg.min_margin_level_pct,
        "max_open_positions": 1,
        "max_pending_orders": 1,
        "max_holding_minutes": cfg.max_holding_minutes,
        "allow_overnight": cfg.allow_overnight,
        "allow_weekend": cfg.allow_weekend,
        "news_filter_enabled": cfg.news_filter_enabled,
        "emergency_close_positions_policy": cfg.emergency_close_positions_policy,
        # v2.0.3 Five-Mode Risk Control fields
        "risk_mode": cfg.risk_mode,
        "pending_risk_mode": cfg.pending_risk_mode,
        "parameter_states": eff.parameter_states,
        "aggressive_acknowledged": cfg.aggressive_acknowledged,
        "aggressive_acknowledged_at": (
            cfg.aggressive_acknowledged_at.isoformat() if cfg.aggressive_acknowledged_at else None
        ),
        "off_acknowledged": cfg.off_acknowledged,
        "off_acknowledged_at": cfg.off_acknowledged_at.isoformat() if cfg.off_acknowledged_at else None,
        "mode_updated_at": cfg.mode_updated_at.isoformat() if cfg.mode_updated_at else None,
        "active_cycle_running": active_cycle is not None,
        "active_cycle_state": active_cycle.state if active_cycle else "IDLE",
        "effective_config": eff.to_dict(),
        "modes": RISK_MODE_CATALOG,
    }


@router.get("/risk/settings")
async def get_risk_settings(
    account_id: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    acct = await get_owned_account(db, user_id=current_user.id, account_id=account_id)
    res = await db.execute(select(RiskSetting).where(RiskSetting.broker_account_id == acct.id))
    cfg = res.scalar_one_or_none()
    if cfg is None:
        cfg = RiskSetting(broker_account_id=acct.id, configured_by_user=False)
        db.add(cfg)
        await db.commit()
        await db.refresh(cfg)
    active_cycle = await trade_cycle_manager.get_active_cycle(db, acct.id)
    return _build_risk_settings_payload(acct, cfg, active_cycle)


@router.get("/risk/modes")
async def get_risk_modes(
    account_id: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    acct = await get_owned_account(db, user_id=current_user.id, account_id=account_id)
    res = await db.execute(select(RiskSetting).where(RiskSetting.broker_account_id == acct.id))
    cfg = res.scalar_one_or_none()
    active_cycle = await trade_cycle_manager.get_active_cycle(db, acct.id)
    return {
        "account_id": acct.id,
        "active_risk_mode": cfg.risk_mode if cfg else RiskOperatingMode.PROTECTED.value,
        "pending_risk_mode": cfg.pending_risk_mode if cfg else None,
        "active_cycle_running": active_cycle is not None,
        "modes": RISK_MODE_CATALOG,
    }


@router.get("/risk/effective")
async def get_effective_risk_configuration(
    account_id: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    acct = await get_owned_account(db, user_id=current_user.id, account_id=account_id)
    res = await db.execute(select(RiskSetting).where(RiskSetting.broker_account_id == acct.id))
    cfg = res.scalar_one_or_none()
    if cfg is None:
        eff = resolve_effective_risk_config(risk_mode=RiskOperatingMode.PROTECTED.value)
        return {"account_id": acct.id, "configured": False, **eff.to_dict()}
    eff = resolve_effective_risk_config(
        risk_mode=cfg.risk_mode,
        values=_risk_values_dict(cfg),
        parameter_states=cfg.parameter_states_json,
    )
    return {
        "account_id": acct.id,
        "configured": cfg.configured_by_user,
        "pending_risk_mode": cfg.pending_risk_mode,
        **eff.to_dict(),
    }


@router.get("/risk/audit")
async def get_risk_audit_history(
    account_id: str | None = Query(default=None),
    limit: int = Query(default=30, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    acct = await get_owned_account(db, user_id=current_user.id, account_id=account_id)
    risk_events = [
        "RISK_SETTINGS_UPDATED",
        "RISK_MODE_CHANGED",
        "RISK_MODE_CHANGE_QUEUED",
        "RISK_AGGRESSIVE_ACTIVATED",
        "RISK_OFF_ACTIVATED",
        "RISK_REENABLED",
        "RISK_MODE_OFF_EXECUTION",
    ]
    res = await db.execute(
        select(AuditLog)
        .where(
            AuditLog.broker_account_id == acct.id,
            AuditLog.event_type.in_(risk_events),
        )
        .order_by(AuditLog.created_at.desc())
        .limit(limit)
    )
    return [
        {
            "id": a.id,
            "event_type": a.event_type,
            "severity": a.severity,
            "actor_type": a.actor_type,
            "details": a.details_json,
            "created_at": a.created_at.isoformat(),
        }
        for a in res.scalars().all()
    ]


@router.post("/risk/mode")
async def select_risk_mode(
    payload: RiskModeSelectRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    acct = await get_owned_account(db, user_id=current_user.id, account_id=payload.account_id)
    res = await db.execute(select(RiskSetting).where(RiskSetting.broker_account_id == acct.id))
    cfg = res.scalar_one_or_none()
    if cfg is None:
        cfg = RiskSetting(broker_account_id=acct.id, configured_by_user=False)
        db.add(cfg)
        await db.flush()

    target_mode = payload.risk_mode.upper()
    now = datetime.now(UTC)

    # Mandatory acknowledgments for AGGRESSIVE & RISK MANAGEMENT OFF
    if target_mode == RiskOperatingMode.AGGRESSIVE.value and not payload.acknowledge_aggressive:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Aktivasi Aggressive Mode mewajibkan persetujuan konfirmasi risiko eksplisit.",
        )
    if target_mode == RiskOperatingMode.OFF.value and not payload.acknowledge_off:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Menonaktifkan Risk Management (OFF) mewajibkan konfirmasi tanggung jawab eksplisit.",
        )

    prev_mode = cfg.risk_mode
    active_cycle = await trade_cycle_manager.get_active_cycle(db, acct.id)

    if target_mode == RiskOperatingMode.AGGRESSIVE.value:
        cfg.aggressive_acknowledged = True
        cfg.aggressive_acknowledged_at = now
        cfg.off_acknowledged = False
    elif target_mode == RiskOperatingMode.OFF.value:
        cfg.off_acknowledged = True
        cfg.off_acknowledged_at = now
        cfg.off_activated_by_user_id = current_user.id
        cfg.configured_by_user = True
        cfg.aggressive_acknowledged = False
    else:
        # SEC-025: Reset prior high-risk acknowledgments when moving back to safer modes
        cfg.off_acknowledged = False
        cfg.aggressive_acknowledged = False

    applied_immediately = False
    if active_cycle is not None:
        # Section 15 + TRD-007: NEVER mutate submitted orders, active positions, or active parameter states mid-cycle!
        cfg.pending_risk_mode = target_mode
        event_name = "RISK_MODE_CHANGE_QUEUED"
    else:
        if payload.parameter_states is not None:
            cfg.parameter_states_json = _sanitize_parameter_states(payload.parameter_states)
        if target_mode == RiskOperatingMode.BALANCED.value and payload.apply_preset:
            for k, v in BALANCED_PRESET_VALUES.items():
                setattr(cfg, k, v)
            if cfg.max_spread_points is None:
                cfg.max_spread_points = 35.0
            if cfg.max_slippage_points is None:
                cfg.max_slippage_points = 20.0
            cfg.configured_by_user = True
        cfg.risk_mode = target_mode
        cfg.pending_risk_mode = None
        cfg.mode_updated_at = now
        applied_immediately = True
        if target_mode == RiskOperatingMode.OFF.value:
            event_name = "RISK_OFF_ACTIVATED"
        elif prev_mode == RiskOperatingMode.OFF.value and target_mode != RiskOperatingMode.OFF.value:
            event_name = "RISK_REENABLED"
        elif target_mode == RiskOperatingMode.AGGRESSIVE.value:
            event_name = "RISK_AGGRESSIVE_ACTIVATED"
        else:
            event_name = "RISK_MODE_CHANGED"

    await record_audit(
        db,
        event_type=event_name,
        resource_type="risk_settings",
        actor_type="USER",
        user_id=current_user.id,
        broker_account_id=acct.id,
        resource_id=cfg.id,
        severity="WARNING" if target_mode in ("AGGRESSIVE", "OFF") else "INFO",
        details={
            "previous_mode": prev_mode,
            "requested_mode": target_mode,
            "applied_immediately": applied_immediately,
            "active_cycle_locked": active_cycle is not None,
            "aggressive_acknowledged": cfg.aggressive_acknowledged,
            "off_acknowledged": cfg.off_acknowledged,
        },
    )
    await db.commit()
    await db.refresh(cfg)
    payload_out = _build_risk_settings_payload(acct, cfg, active_cycle)
    payload_out["applied_immediately"] = applied_immediately
    return payload_out


@router.put("/risk/settings")
async def update_risk_settings(
    payload: RiskSettingsUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    acct = await get_owned_account(db, user_id=current_user.id, account_id=payload.account_id)
    res = await db.execute(select(RiskSetting).where(RiskSetting.broker_account_id == acct.id))
    cfg = res.scalar_one_or_none()
    if cfg is None:
        cfg = RiskSetting(broker_account_id=acct.id)
        db.add(cfg)

    prev_snapshot = _risk_values_dict(cfg)
    prev_mode = cfg.risk_mode
    now = datetime.now(UTC)

    cfg.require_stop_loss = True  # Mandatory Stop Loss cannot be disabled
    cfg.min_risk_reward = payload.min_risk_reward
    cfg.max_risk_per_trade_pct = payload.max_risk_per_trade_pct
    cfg.max_daily_loss_pct = payload.max_daily_loss_pct
    cfg.max_weekly_loss_pct = payload.max_weekly_loss_pct
    cfg.max_drawdown_pct = payload.max_drawdown_pct
    cfg.max_consecutive_losses = payload.max_consecutive_losses
    cfg.max_spread_points = payload.max_spread_points
    cfg.max_slippage_points = payload.max_slippage_points
    cfg.max_margin_usage_pct = payload.max_margin_usage_pct
    cfg.min_margin_level_pct = payload.min_margin_level_pct
    cfg.max_open_positions = 1
    cfg.max_pending_orders = 1
    cfg.max_holding_minutes = payload.max_holding_minutes
    cfg.allow_overnight = payload.allow_overnight
    cfg.allow_weekend = payload.allow_weekend
    cfg.news_filter_enabled = payload.news_filter_enabled
    cfg.emergency_close_positions_policy = payload.emergency_close_positions_policy
    cfg.configured_by_user = payload.confirm_risk_parameters

    active_cycle = await trade_cycle_manager.get_active_cycle(db, acct.id)
    if payload.parameter_states is not None and active_cycle is None:
        cfg.parameter_states_json = _sanitize_parameter_states(payload.parameter_states)

    if payload.risk_mode is not None:
        req_mode = payload.risk_mode.upper()
        # SEC-025: Require fresh explicit acknowledgment when entering AGGRESSIVE or OFF from another mode
        entering_aggressive = req_mode == RiskOperatingMode.AGGRESSIVE.value and prev_mode != RiskOperatingMode.AGGRESSIVE.value
        entering_off = req_mode == RiskOperatingMode.OFF.value and prev_mode != RiskOperatingMode.OFF.value
        if req_mode == RiskOperatingMode.AGGRESSIVE.value and (
            (entering_aggressive and not payload.acknowledge_aggressive)
            or (not payload.acknowledge_aggressive and not cfg.aggressive_acknowledged)
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Aktivasi Aggressive Mode mewajibkan konfirmasi eksplisit.",
            )
        if req_mode == RiskOperatingMode.OFF.value and (
            (entering_off and not payload.acknowledge_off)
            or (not payload.acknowledge_off and not cfg.off_acknowledged)
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Menonaktifkan Risk Management (OFF) mewajibkan konfirmasi eksplisit.",
            )
        if req_mode == RiskOperatingMode.AGGRESSIVE.value:
            if payload.acknowledge_aggressive:
                cfg.aggressive_acknowledged = True
                cfg.aggressive_acknowledged_at = now
            cfg.off_acknowledged = False
        elif req_mode == RiskOperatingMode.OFF.value:
            if payload.acknowledge_off:
                cfg.off_acknowledged = True
                cfg.off_acknowledged_at = now
                cfg.off_activated_by_user_id = current_user.id
            cfg.aggressive_acknowledged = False
        else:
            cfg.off_acknowledged = False
            cfg.aggressive_acknowledged = False
        if active_cycle is not None and req_mode != cfg.risk_mode:
            cfg.pending_risk_mode = req_mode
        else:
            cfg.risk_mode = req_mode
            cfg.pending_risk_mode = None
            cfg.mode_updated_at = now

    await record_audit(
        db,
        event_type="RISK_SETTINGS_UPDATED",
        resource_type="risk_settings",
        actor_type="USER",
        user_id=current_user.id,
        broker_account_id=acct.id,
        details={
            "configured": cfg.configured_by_user,
            "previous_mode": prev_mode,
            "risk_mode": cfg.risk_mode,
            "pending_risk_mode": cfg.pending_risk_mode,
            "previous": prev_snapshot,
            "updated": _risk_values_dict(cfg),
        },
    )
    await db.commit()
    await db.refresh(cfg)
    out = _build_risk_settings_payload(acct, cfg, active_cycle)
    out["status"] = "saved"
    return out


@router.get("/lot/settings")
async def get_lot_settings(
    account_id: str | None = Query(default=None),
    preview_entry: float | None = Query(default=None),
    preview_sl: float | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    acct = await get_owned_account(db, user_id=current_user.id, account_id=account_id)
    res = await db.execute(select(LotSetting).where(LotSetting.broker_account_id == acct.id))
    cfg = res.scalar_one_or_none()
    if cfg is None:
        cfg = LotSetting(broker_account_id=acct.id, lot_mode="MANUAL", manual_lot_size=None, configured_by_user=False)
        db.add(cfg)
        await db.commit()
        await db.refresh(cfg)

    preview: dict[str, Any] | None = None
    if preview_entry and preview_sl:
        snap_res = await db.execute(
            select(AccountSnapshot)
            .where(AccountSnapshot.broker_account_id == acct.id)
            .order_by(AccountSnapshot.created_at.desc())
            .limit(1)
        )
        snap = snap_res.scalar_one_or_none()
        lot_eval = calculate_and_validate_lot(
            lot_mode=cfg.lot_mode,
            manual_lot_size=cfg.manual_lot_size,
            auto_lot_basis=cfg.auto_lot_basis,
            auto_risk_percent=cfg.auto_risk_percent,
            balance=snap.balance if snap else 0.0,
            equity=snap.equity if snap else 0.0,
            free_margin=snap.free_margin if snap else 0.0,
            entry_price=preview_entry,
            stop_loss=preview_sl,
            broker_spec=BrokerSymbolSpec.from_dict(acct.symbol_specs_json),
        )
        preview = lot_eval.__dict__

    return {
        "account_id": acct.id,
        "lot_mode": cfg.lot_mode,
        "manual_lot_size": cfg.manual_lot_size,
        "auto_lot_basis": cfg.auto_lot_basis,
        "auto_risk_percent": cfg.auto_risk_percent,
        "configured_by_user": cfg.configured_by_user,
        "manual_presets": [0.01, 0.02, 0.05, 0.10],
        "preview": preview,
    }


@router.put("/lot/settings")
async def update_lot_settings(
    payload: LotSettingsUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    acct = await get_owned_account(db, user_id=current_user.id, account_id=payload.account_id)
    if payload.lot_mode == "MANUAL":
        if payload.manual_lot_size is None:
            raise HTTPException(status_code=400, detail="manual_lot_size is required in MANUAL mode")
        # Validate against broker specs if synced — NEVER silently round!
        spec = BrokerSymbolSpec.from_dict(acct.symbol_specs_json)
        if spec is not None:
            check = calculate_and_validate_lot(
                lot_mode="MANUAL",
                manual_lot_size=payload.manual_lot_size,
                auto_lot_basis=payload.auto_lot_basis,
                auto_risk_percent=payload.auto_risk_percent,
                balance=100_000.0,
                equity=100_000.0,
                free_margin=100_000.0,
                entry_price=2650.0,
                stop_loss=2645.0,
                broker_spec=spec,
            )
            step_errs = [r for r in check.rejection_reasons if "MANUAL_LOT_" in r]
            if step_errs:
                raise HTTPException(status_code=400, detail="; ".join(step_errs))
    elif payload.lot_mode == "AUTO" and payload.auto_risk_percent is None:
        raise HTTPException(status_code=400, detail="auto_risk_percent is required in AUTO mode")

    res = await db.execute(select(LotSetting).where(LotSetting.broker_account_id == acct.id))
    cfg = res.scalar_one_or_none()
    if cfg is None:
        cfg = LotSetting(broker_account_id=acct.id)
        db.add(cfg)

    cfg.lot_mode = payload.lot_mode
    cfg.manual_lot_size = payload.manual_lot_size
    cfg.auto_lot_basis = payload.auto_lot_basis
    cfg.auto_risk_percent = payload.auto_risk_percent
    cfg.configured_by_user = payload.confirm_lot_parameters

    await record_audit(
        db,
        event_type="LOT_SETTINGS_UPDATED",
        resource_type="lot_settings",
        actor_type="USER",
        user_id=current_user.id,
        broker_account_id=acct.id,
        details={"lot_mode": cfg.lot_mode, "manual_lot_size": cfg.manual_lot_size, "auto_risk_percent": cfg.auto_risk_percent},
    )
    await db.commit()
    return {"account_id": acct.id, "lot_mode": cfg.lot_mode, "configured_by_user": cfg.configured_by_user}


class PositionProtectionUpdate(BaseModel):
    account_id: str | None = None
    auto_breakeven_enabled: bool = False
    breakeven_trigger_pct: float = Field(default=50.0, ge=10.0, le=95.0)
    breakeven_offset_points: float = Field(default=5.0, ge=0.0, le=200.0)
    trailing_stop_enabled: bool = False
    trailing_distance_points: float = Field(default=250.0, ge=20.0, le=5000.0)
    trailing_step_points: float = Field(default=50.0, ge=5.0, le=1000.0)


@router.get("/trading/protection")
async def get_position_protection(
    account_id: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    acct = await get_owned_account(db, user_id=current_user.id, account_id=account_id)
    return {
        "account_id": acct.id,
        "auto_breakeven_enabled": bool(getattr(acct, "auto_breakeven_enabled", False)),
        "breakeven_trigger_pct": float(getattr(acct, "breakeven_trigger_pct", 50.0)),
        "breakeven_offset_points": float(getattr(acct, "breakeven_offset_points", 5.0)),
        "trailing_stop_enabled": bool(getattr(acct, "trailing_stop_enabled", False)),
        "trailing_distance_points": float(getattr(acct, "trailing_distance_points", 250.0)),
        "trailing_step_points": float(getattr(acct, "trailing_step_points", 50.0)),
    }


@router.put("/trading/protection")
async def update_position_protection(
    payload: PositionProtectionUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    acct = await get_owned_account(db, user_id=current_user.id, account_id=payload.account_id)
    acct.auto_breakeven_enabled = payload.auto_breakeven_enabled
    acct.breakeven_trigger_pct = payload.breakeven_trigger_pct
    acct.breakeven_offset_points = payload.breakeven_offset_points
    acct.trailing_stop_enabled = payload.trailing_stop_enabled
    acct.trailing_distance_points = payload.trailing_distance_points
    acct.trailing_step_points = payload.trailing_step_points

    await record_audit(
        db,
        event_type="POSITION_PROTECTION_UPDATED",
        resource_type="broker_account",
        actor_type="USER",
        user_id=current_user.id,
        broker_account_id=acct.id,
        resource_id=acct.id,
        details={
            "auto_breakeven_enabled": acct.auto_breakeven_enabled,
            "breakeven_trigger_pct": acct.breakeven_trigger_pct,
            "breakeven_offset_points": acct.breakeven_offset_points,
            "trailing_stop_enabled": acct.trailing_stop_enabled,
            "trailing_distance_points": acct.trailing_distance_points,
            "trailing_step_points": acct.trailing_step_points,
        },
    )
    await db.commit()
    return {
        "account_id": acct.id,
        "auto_breakeven_enabled": acct.auto_breakeven_enabled,
        "breakeven_trigger_pct": acct.breakeven_trigger_pct,
        "breakeven_offset_points": acct.breakeven_offset_points,
        "trailing_stop_enabled": acct.trailing_stop_enabled,
        "trailing_distance_points": acct.trailing_distance_points,
        "trailing_step_points": acct.trailing_step_points,
    }


@router.get("/trading/status")
async def get_trading_status(
    account_id: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    acct = await get_owned_account(db, user_id=current_user.id, account_id=account_id)
    active_cycle = await trade_cycle_manager.get_active_cycle(db, acct.id)
    market_exec_active = bool(
        (acct.full_ai_mode_enabled or str(getattr(acct, "ai_operating_mode", "")).upper() == "DUAL_AI")
        and acct.market_execution_enabled
        and (acct.environment.upper() != "LIVE" or acct.live_market_execution_confirmed_at is not None)
    )
    allowed_types = ["BUY_LIMIT", "SELL_LIMIT"] + (["BUY_NOW", "SELL_NOW"] if market_exec_active else [])
    return {
        "account_id": acct.id,
        "environment": acct.environment,
        "active_symbol": acct.active_symbol,
        "active_mode": acct.active_mode,
        "pending_next_mode": acct.pending_next_mode,
        "ai_operating_mode": str(getattr(acct, "ai_operating_mode", "STANDARD")).upper(),
        "auto_trading_enabled": acct.auto_trading_enabled,
        "live_trading_enabled": acct.live_trading_enabled,
        "emergency_stop_active": acct.emergency_stop_active,
        "full_ai_mode_enabled": acct.full_ai_mode_enabled,
        "market_execution_enabled": acct.market_execution_enabled,
        "cycle_state": active_cycle.state if active_cycle else "IDLE",
        "cycle_locked": active_cycle is not None,
        "allowed_order_types": allowed_types,
        "market_orders_disabled": not market_exec_active,
    }


@router.post("/trading/start")
async def start_trading(
    payload: TradingToggleRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    acct = await get_owned_account(db, user_id=current_user.id, account_id=payload.account_id)
    risk_res = await db.execute(select(RiskSetting).where(RiskSetting.broker_account_id == acct.id))
    risk_cfg = risk_res.scalar_one_or_none()
    lot_res = await db.execute(select(LotSetting).where(LotSetting.broker_account_id == acct.id))
    lot_cfg = lot_res.scalar_one_or_none()

    risk_ready = bool(
        risk_cfg and (risk_cfg.configured_by_user or (risk_cfg.risk_mode == "OFF" and risk_cfg.off_acknowledged))
    )
    if not risk_ready:
        raise HTTPException(status_code=400, detail="Konfigurasi Risk Engine wajib diisi dan dikonfirmasi sebelum Start.")
    if not lot_cfg or not lot_cfg.configured_by_user:
        raise HTTPException(status_code=400, detail="Konfigurasi Manual/Auto Lot wajib diisi dan dikonfirmasi sebelum Start.")
    if acct.environment == "LIVE" and (not acct.live_trading_enabled or acct.live_risk_confirmed_at is None):
        raise HTTPException(status_code=400, detail="Live trading belum diaktifkan secara eksplisit.")

    active_cycle = await trade_cycle_manager.get_active_cycle(db, acct.id)
    if active_cycle is not None and active_cycle.state == CycleState.ERROR_LOCKED.value:
        raise HTTPException(
            status_code=400,
            detail="Siklus trading dalam status ERROR_LOCKED. Selesaikan rekonsiliasi MT5 & resolve lock terlebih dahulu sebelum Start.",
        )

    acct.emergency_stop_active = False
    acct.auto_trading_enabled = True
    await record_audit(
        db,
        event_type="AUTO_TRADING_STARTED",
        resource_type="broker_account",
        actor_type="USER",
        user_id=current_user.id,
        broker_account_id=acct.id,
    )
    await db.commit()
    return {"account_id": acct.id, "auto_trading_enabled": True}


@router.post("/trading/stop")
async def stop_trading(
    payload: TradingToggleRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    acct = await get_owned_account(db, user_id=current_user.id, account_id=payload.account_id)
    acct.auto_trading_enabled = False
    await record_audit(
        db,
        event_type="AUTO_TRADING_STOPPED",
        resource_type="broker_account",
        actor_type="USER",
        user_id=current_user.id,
        broker_account_id=acct.id,
    )
    await db.commit()
    return {
        "account_id": acct.id,
        "auto_trading_enabled": False,
        "note": "Entry baru dihentikan. SL/TP broker pada posisi terbuka tetap aktif.",
    }


@router.post("/trading/emergency-stop")
async def emergency_stop(
    payload: EmergencyStopRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    acct = await get_owned_account(db, user_id=current_user.id, account_id=payload.account_id)
    acct.auto_trading_enabled = False
    acct.emergency_stop_active = True

    # DBS-SEC-001 + v2.0.2: Immediately cancel all in-flight order entry/modification commands!
    inflight_res = await db.execute(
        select(TradeCommand).where(
            TradeCommand.broker_account_id == acct.id,
            TradeCommand.action.in_(["PLACE_PENDING_LIMIT", "PLACE_MARKET_ORDER", "MODIFY_PENDING"]),
            TradeCommand.status.in_(["CREATED", "DISPATCHED"]),
        )
    )
    cancelled_inflight_ids: list[str] = []
    cancelled_dispatched = False
    for inflight_cmd in inflight_res.scalars().all():
        if inflight_cmd.status == "DISPATCHED" or inflight_cmd.dispatched_at is not None:
            cancelled_dispatched = True
        inflight_cmd.status = "CANCELLED"
        inflight_cmd.ea_message = "CANCELLED_BY_EMERGENCY_STOP"
        cancelled_inflight_ids.append(inflight_cmd.command_id)

    active_cycle = await trade_cycle_manager.get_active_cycle(db, acct.id)
    if active_cycle is not None and isinstance(active_cycle.locked_params_json, dict) and "pending_replacement" in active_cycle.locked_params_json:
        cleaned_locked = dict(active_cycle.locked_params_json)
        cleaned_locked.pop("pending_replacement", None)
        active_cycle.locked_params_json = cleaned_locked

    # SEC-004: If an already-DISPATCHED entry command was cancelled during Emergency Stop, fail-closed until MT5 reconciles!
    if cancelled_dispatched and (active_cycle is None or active_cycle.state != CycleState.ERROR_LOCKED.value):
        active_cycle = await trade_cycle_manager.fail_closed_error_lock(
            db,
            broker_account=acct,
            reason="EMERGENCY_STOP_CANCELLED_DISPATCHED_COMMAND_AWAIT_RECONCILE",
            cycle=active_cycle,
        )

    queued_commands: list[str] = []

    if active_cycle is not None:
        if payload.cancel_pending_orders:
            has_db_pending = (
                await db.execute(
                    select(PendingOrder.id).where(
                        PendingOrder.broker_account_id == acct.id,
                        PendingOrder.status == "PLACED",
                    )
                )
            ).first() is not None
            if active_cycle.state == CycleState.ORDER_PENDING.value or has_db_pending:
                cmd = TradeCommand(
                    command_id=f"cmd_{uuid.uuid4().hex[:16]}",
                    idempotency_key=f"emg_cancel:{active_cycle.id}:{uuid.uuid4().hex[:8]}",
                    trade_cycle_id=active_cycle.id,
                    broker_account_id=acct.id,
                    setup_id=active_cycle.setup_id,
                    action="CANCEL_PENDING",
                    symbol=active_cycle.symbol,
                    expires_at=datetime.now(UTC) + timedelta(minutes=10),
                    status="CREATED",
                    comment="DBS EMERGENCY CANCEL",
                )
                db.add(cmd)
                queued_commands.append(cmd.command_id)

        if payload.confirm_close_open_positions:
            has_db_open_pos = (
                await db.execute(
                    select(Position.id).where(
                        Position.broker_account_id == acct.id,
                        Position.status.in_(["OPEN", "PARTIAL", "CLOSING"]),
                    )
                )
            ).first() is not None
            if active_cycle.state == CycleState.POSITION_ACTIVE.value:
                await trade_cycle_manager.transition(db, active_cycle, CycleState.CLOSING, reason="EMERGENCY_STOP_CLOSE_REQUESTED")
            if active_cycle.state in (CycleState.POSITION_ACTIVE.value, CycleState.CLOSING.value) or (
                active_cycle.state == CycleState.ERROR_LOCKED.value and has_db_open_pos
            ):
                cmd = TradeCommand(
                    command_id=f"cmd_{uuid.uuid4().hex[:16]}",
                    idempotency_key=f"emg_close:{active_cycle.id}:{uuid.uuid4().hex[:8]}",
                    trade_cycle_id=active_cycle.id,
                    broker_account_id=acct.id,
                    setup_id=active_cycle.setup_id,
                    action="CLOSE_POSITION",
                    symbol=active_cycle.symbol,
                    expires_at=datetime.now(UTC) + timedelta(minutes=10),
                    status="CREATED",
                    comment="DBS EMERGENCY CLOSE",
                )
                db.add(cmd)
                queued_commands.append(cmd.command_id)

    await create_notification(
        db,
        user_id=current_user.id,
        broker_account_id=acct.id,
        category="EMERGENCY_STOP",
        severity="CRITICAL",
        title="DBS TRADE Emergency Stop Diaktifkan",
        message=payload.reason,
        metadata={"queued_commands": queued_commands},
    )
    await record_audit(
        db,
        event_type="EMERGENCY_STOP_TRIGGERED",
        resource_type="broker_account",
        actor_type="USER",
        user_id=current_user.id,
        broker_account_id=acct.id,
        severity="CRITICAL",
        details={
            "cancel_pending_orders": payload.cancel_pending_orders,
            "confirm_close_open_positions": payload.confirm_close_open_positions,
            "queued_commands": queued_commands,
            "cancelled_inflight_commands": cancelled_inflight_ids,
        },
    )
    await db.commit()
    return {
        "account_id": acct.id,
        "emergency_stop_active": True,
        "auto_trading_enabled": False,
        "queued_commands": queued_commands,
        "cancelled_inflight_commands": cancelled_inflight_ids,
        "broker_confirmed_closed": False,
        "message": "Semua entry baru dihentikan. Posisi/pending hanya dinyatakan selesai setelah konfirmasi MT5.",
    }


@router.get("/signals")
async def list_signals(
    account_id: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    acct = await get_owned_account(db, user_id=current_user.id, account_id=account_id)
    res = await db.execute(
        select(DetectedSetup)
        .where(DetectedSetup.broker_account_id == acct.id)
        .order_by(DetectedSetup.created_at.desc())
        .limit(limit)
    )
    return [
        {
            "setup_id": s.setup_id,
            "mode": s.mode,
            "symbol": s.symbol,
            "direction": s.direction,
            "order_type": s.order_type,
            "entry_price": s.entry_price,
            "stop_loss_price": s.stop_loss_price,
            "take_profit_price": s.take_profit_price,
            "risk_reward": s.risk_reward,
            "confluence_score": s.confluence_score,
            "modules_triggered": s.modules_triggered_json,
            "rejection_reasons": s.rejection_reasons_json,
            "status": s.status,
            "created_at": s.created_at.isoformat(),
        }
        for s in res.scalars().all()
    ]


@router.get("/orders")
async def list_orders(
    account_id: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    acct = await get_owned_account(db, user_id=current_user.id, account_id=account_id)
    res = await db.execute(
        select(PendingOrder)
        .where(PendingOrder.broker_account_id == acct.id)
        .order_by(PendingOrder.created_at.desc())
        .limit(100)
    )
    return [
        {
            "id": o.id,
            "broker_ticket": o.broker_ticket,
            "symbol": o.symbol,
            "order_type": o.order_type,
            "volume": o.volume,
            "price_open": o.price_open,
            "sl": o.sl,
            "tp": o.tp,
            "status": o.status,
            "created_at": o.created_at.isoformat(),
        }
        for o in res.scalars().all()
    ]


@router.get("/positions")
async def list_positions(
    account_id: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    acct = await get_owned_account(db, user_id=current_user.id, account_id=account_id)
    res = await db.execute(
        select(Position)
        .where(Position.broker_account_id == acct.id)
        .order_by(Position.created_at.desc())
        .limit(100)
    )
    return [
        {
            "id": p.id,
            "broker_position_ticket": p.broker_position_ticket,
            "symbol": p.symbol,
            "direction": p.direction,
            "volume_initial": p.volume_initial,
            "volume_current": p.volume_current,
            "price_open": p.price_open,
            "sl": p.sl,
            "tp": p.tp,
            "floating_profit": p.floating_profit,
            "realized_profit": p.realized_profit,
            "status": p.status,
            "opened_at_utc": p.opened_at_utc.isoformat(),
            "closed_at_utc": p.closed_at_utc.isoformat() if p.closed_at_utc else None,
        }
        for p in res.scalars().all()
    ]


@router.get("/history")
async def list_history(
    account_id: str | None = Query(default=None),
    include_before_reset: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    acct = await get_owned_account(db, user_id=current_user.id, account_id=account_id)
    eff_cutoff = _effective_deal_cutoff(
        window_cutoff=None,
        analytics_reset_at=getattr(acct, "analytics_reset_at", None),
        include_before_reset=include_before_reset,
    )
    query = select(Deal).where(Deal.broker_account_id == acct.id)
    if eff_cutoff is not None:
        query = query.where(Deal.deal_time_utc >= eff_cutoff)
    res = await db.execute(query.order_by(Deal.deal_time_utc.desc()).limit(200))
    deals = [
        d for d in res.scalars().all()
        if eff_cutoff is None or (_as_utc(d.deal_time_utc) or eff_cutoff) >= eff_cutoff
    ]
    return [
        {
            "broker_deal_ticket": d.broker_deal_ticket,
            "symbol": d.symbol,
            "entry_type": d.entry_type,
            "direction": d.direction,
            "volume": d.volume,
            "price": d.price,
            "commission": d.commission,
            "swap": d.swap,
            "fee": d.fee,
            "profit": d.profit,
            "deal_time_utc": d.deal_time_utc.isoformat(),
        }
        for d in deals
    ]


@router.get("/trade-cycles")
async def list_trade_cycles(
    account_id: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    acct = await get_owned_account(db, user_id=current_user.id, account_id=account_id)
    res = await db.execute(
        select(TradeCycle)
        .where(TradeCycle.broker_account_id == acct.id)
        .order_by(TradeCycle.created_at.desc())
        .limit(100)
    )
    return [
        {
            "id": c.id,
            "setup_id": c.setup_id,
            "trading_mode_locked": c.trading_mode_locked,
            "symbol": c.symbol,
            "direction": c.direction,
            "state": c.state,
            "is_active_lock": c.is_active_lock,
            "broker_verified_closed": c.broker_verified_closed,
            "broker_order_ticket": c.broker_order_ticket,
            "broker_position_ticket": c.broker_position_ticket,
            "lock_reason": c.lock_reason,
            "error_message": c.error_message,
            "locked_at": c.locked_at.isoformat(),
            "released_at": c.released_at.isoformat() if c.released_at else None,
        }
        for c in res.scalars().all()
    ]


@router.get("/reports/analytics")
async def get_reports_analytics(
    days: int = Query(default=30, ge=1, le=365),
    include_before_reset: bool = Query(default=False),
    account_id: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    acct = await get_owned_account(db, user_id=current_user.id, account_id=account_id)
    eff_cutoff = _effective_deal_cutoff(
        window_cutoff=datetime.now(UTC) - timedelta(days=days),
        analytics_reset_at=getattr(acct, "analytics_reset_at", None),
        include_before_reset=include_before_reset,
    )
    deals_res = await db.execute(
        select(Deal)
        .where(Deal.broker_account_id == acct.id, Deal.deal_time_utc >= eff_cutoff)
        .order_by(Deal.deal_time_utc.asc())
    )
    filtered_deals = [
        d for d in deals_res.scalars().all()
        if eff_cutoff is None or (_as_utc(d.deal_time_utc) or eff_cutoff) >= eff_cutoff
    ]
    snap_res = await db.execute(
        select(AccountSnapshot)
        .where(AccountSnapshot.broker_account_id == acct.id)
        .order_by(AccountSnapshot.created_at.desc())
        .limit(1)
    )
    snap = snap_res.scalar_one_or_none()
    analytics = _compute_deal_analytics(
        filtered_deals,
        reference_balance=snap.balance if snap else None,
    )
    return {
        "window_days": days,
        "analytics_reset_at": (
            acct.analytics_reset_at.isoformat() if acct.analytics_reset_at is not None else None
        ),
        "include_before_reset": include_before_reset,
        "total_trades": analytics["total_trades"],
        "winning_trades": analytics["winning_trades"],
        "losing_trades": analytics["losing_trades"],
        "win_rate_pct": analytics["win_rate_pct"],
        "gross_profit": analytics["gross_profit"],
        "gross_loss": analytics["gross_loss"],
        "net_profit": analytics["net_profit"],
        "profit_factor": analytics["profit_factor"],
        "max_drawdown_pct": analytics["max_drawdown_pct"],
        "average_win": analytics["average_win"],
        "average_loss": analytics["average_loss"],
        "equity_curve": analytics["equity_curve"],
        "daily_breakdown": analytics["daily_breakdown"],
    }


@router.post("/reports/analytics/reset")
async def reset_reports_analytics(
    account_id: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Set a non-destructive Analytics & Trade History baseline cutoff so MT5 EA auto-sync never re-adds old deals."""
    acct = await get_owned_account(db, user_id=current_user.id, account_id=account_id)
    now = datetime.now(UTC)
    acct.analytics_reset_at = now
    await record_audit(
        db,
        event_type="ANALYTICS_BASELINE_RESET",
        resource_type="broker_account",
        actor_type="USER",
        user_id=current_user.id,
        broker_account_id=acct.id,
        resource_id=acct.id,
        details={"analytics_reset_at": now.isoformat()},
    )
    await db.commit()
    return {
        "status": "ok",
        "account_id": acct.id,
        "analytics_reset_at": now.isoformat(),
    }


@router.post("/reports/analytics/restore")
async def restore_reports_analytics(
    account_id: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Clear the analytics baseline cutoff so full historical MT5 deals are visible again."""
    acct = await get_owned_account(db, user_id=current_user.id, account_id=account_id)
    acct.analytics_reset_at = None
    await record_audit(
        db,
        event_type="ANALYTICS_BASELINE_RESTORED",
        resource_type="broker_account",
        actor_type="USER",
        user_id=current_user.id,
        broker_account_id=acct.id,
        resource_id=acct.id,
        details={"analytics_reset_at": None},
    )
    await db.commit()
    return {
        "status": "ok",
        "account_id": acct.id,
        "analytics_reset_at": None,
    }
