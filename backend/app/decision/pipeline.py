"""End-to-End 16-Step Trading Decision Pipeline (Strategy -> Lock -> AI -> Agreement -> Risk -> Limit Command)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.optimizer.service import ai_optimizer
from app.ai.providers.base import AIProviderAdapter
from app.ai.schemas import (
    AIDecisionEnum,
    AIDecisionResponse,
    FullAIDecisionEnum,
    FullAIDecisionResponse,
    PendingActionEnum,
    PendingReanalysisResponse,
)
from app.audit.service import record_audit
from app.core.rate_limit import ai_analysis_lock
from app.decision.market_context import build_full_ai_market_context
from app.lot.calculator import BrokerSymbolSpec
from app.market_data.validator import Candle, filter_closed_candles
from app.models.entities import (
    AccountSnapshot,
    BrokerAccount,
    DetectedSetup,
    LotSetting,
    MT5Connection,
    PendingOrder,
    PendingOrderEvaluation,
    Position,
    RiskAssessment,
    RiskSetting,
    Strategy,
    StrategyVersion,
    TradeCommand,
    TradeCycle,
)
from app.risk.engine import (
    RiskDecision,
    RiskInputContext,
    RiskOperatingMode,
    resolve_effective_risk_config,
    risk_engine,
)
from app.risk.metrics import compute_account_risk_metrics, is_ea_online_and_fresh
from app.strategies.builder.engine import CandidateSetup, evaluate_strategy_setup
from app.strategies.modes import ModeConfig
from app.trade_cycle.manager import CycleState, trade_cycle_manager


@dataclass
class PipelineOutcome:
    status: str  # BLOCKED_LOCK | NO_LOCAL_SETUP | AI_WAIT_OR_REJECT | AGREEMENT_FAILED | RISK_REJECTED | COMMAND_CREATED
    ai_called: bool
    setup: CandidateSetup | None = None
    ai_decision: AIDecisionResponse | None = None
    risk_decision: RiskDecision | None = None
    cycle: TradeCycle | None = None
    command: TradeCommand | None = None
    reason: str = ""


async def run_decision_pipeline(
    db: AsyncSession,
    *,
    account: BrokerAccount,
    mt5_conn: MT5Connection | None,
    latest_snapshot: AccountSnapshot | None,
    risk_setting: RiskSetting | None,
    lot_setting: LotSetting | None,
    mode_config: ModeConfig,
    entry_candles: list[Candle],
    confirmation_candles: list[Candle] | None = None,
    higher_tf_candles: list[Candle] | None = None,
    min_ai_confidence: float = 65.0,
    daily_loss_pct: float = 0.0,
    weekly_loss_pct: float = 0.0,
    drawdown_pct: float = 0.0,
    consecutive_losses: int = 0,
    adapter_override: AIProviderAdapter | None = None,
    now_utc: datetime | None = None,
) -> PipelineOutcome:
    """Execute the mandatory 16-step DBS TRADE decision flow."""
    if not getattr(account, "ai_enabled", True):
        return PipelineOutcome(
            status="AI_PAUSED",
            ai_called=False,
            reason="AI Center dinonaktifkan oleh pengguna (AI Aktif: OFF). 0 token terpakai.",
        )

    # Step 1: Check Single Active Trade Cycle Lock FIRST. If locked, NEVER scan or call AI.
    existing_lock = await trade_cycle_manager.get_active_cycle(db, account.id)
    if existing_lock is not None:
        return PipelineOutcome(
            status="BLOCKED_LOCK",
            ai_called=False,
            cycle=existing_lock,
            reason=f"Single Active Trade Cycle Lock active (state={existing_lock.state}, setup={existing_lock.setup_id})",
        )

    # Step 2: Run local SMC/ICT/CISD/FVG scanner for active trading mode
    spread = latest_snapshot.current_spread_points if latest_snapshot and latest_snapshot.current_spread_points is not None else 0.0
    setup = evaluate_strategy_setup(
        symbol=account.active_symbol,
        mode_config=mode_config,
        entry_candles_raw=entry_candles,
        confirmation_candles_raw=confirmation_candles,
        higher_tf_candles_raw=higher_tf_candles,
        current_spread_points=spread,
    )

    if not setup.valid or not setup.direction or not setup.order_type:
        # Step 3: No valid local setup -> DO NOT call AI!
        return PipelineOutcome(
            status="NO_LOCAL_SETUP",
            ai_called=False,
            setup=setup,
            reason="; ".join(setup.rejection_reasons) or "No valid local SMC/ICT setup",
        )

    # Persist detected candidate setup
    db.add(
        DetectedSetup(
            setup_id=setup.setup_id,
            broker_account_id=account.id,
            mode=setup.mode,
            symbol=setup.symbol,
            direction=setup.direction,
            order_type=setup.order_type,
            entry_price=setup.entry_price or 0.0,
            stop_loss_price=setup.stop_loss_price or 0.0,
            take_profit_price=setup.take_profit_price or 0.0,
            risk_reward=setup.risk_reward or 0.0,
            confluence_score=setup.confluence_score,
            structure_fingerprint=setup.structure_fingerprint,
            modules_triggered_json=setup.modules_triggered,
            rejection_reasons_json=setup.rejection_reasons,
            status="VALID",
            candle_time_utc=setup.candle_time_utc,
            expires_at=setup.expires_at,
        )
    )

    # Step 4-5: Acquire persistent TRADE_CYCLE_LOCK
    cycle = await trade_cycle_manager.acquire_lock(
        db,
        broker_account=account,
        setup_id=setup.setup_id,
        symbol=setup.symbol,
        direction=setup.direction,
        locked_params={
            "mode": mode_config.mode,
            "entry_price": setup.entry_price,
            "stop_loss": setup.stop_loss_price,
            "take_profit": setup.take_profit_price,
            "order_type": setup.order_type,
        },
    )
    if cycle is None:
        return PipelineOutcome(
            status="BLOCKED_LOCK",
            ai_called=False,
            setup=setup,
            reason="Concurrent lock acquisition blocked by persistent Single Active Trade Cycle Lock",
        )

    # Step 6-8: Transition -> AI_PENDING and invoke AI Token Optimizer
    await trade_cycle_manager.transition(db, cycle, CycleState.AI_PENDING, reason="AWAITING_AI_CONFIRMATION")
    ai_resp, _cache_hit = await ai_optimizer.evaluate_candidate_setup(
        db,
        user_id=account.user_id,
        broker_account_id=account.id,
        trade_cycle_id=cycle.id,
        setup_dict=setup.to_ai_setup_dict(entry_candles),
        adapter_override=adapter_override,
    )

    # Step 9-10: Check AI decision & SMC/ICT directional agreement
    if ai_resp.decision != AIDecisionEnum.APPROVE:
        await trade_cycle_manager.transition(
            db, cycle, CycleState.REJECTED, reason=f"AI_{ai_resp.decision.value}: {ai_resp.reasoning_summary[:180]}"
        )
        return PipelineOutcome(
            status="AI_WAIT_OR_REJECT",
            ai_called=True,
            setup=setup,
            ai_decision=ai_resp,
            cycle=cycle,
            reason=f"AI returned {ai_resp.decision.value}",
        )

    if (
        ai_resp.direction.value != setup.direction
        or ai_resp.entry_assessment.order_type.value != setup.order_type
        or ai_resp.confidence_score < min_ai_confidence
    ):
        await trade_cycle_manager.transition(
            db, cycle, CycleState.REJECTED, reason="AI_SMC_DISAGREEMENT_OR_LOW_CONFIDENCE"
        )
        return PipelineOutcome(
            status="AGREEMENT_FAILED",
            ai_called=True,
            setup=setup,
            ai_decision=ai_resp,
            cycle=cycle,
            reason="AI direction/order_type disagreed with SMC scanner or confidence below threshold",
        )

    # Step 11: Run Independent Risk Engine (Final Authority; Manual Lot strictly from LotSetting, NEVER from AI!)
    eval_now = now_utc or datetime.now(UTC)
    if daily_loss_pct == 0.0 and weekly_loss_pct == 0.0 and drawdown_pct == 0.0 and consecutive_losses == 0:
        rm = await compute_account_risk_metrics(
            db, broker_account_id=account.id, latest_snapshot=latest_snapshot, now_utc=eval_now
        )
        daily_loss_pct = rm.daily_loss_pct
        weekly_loss_pct = rm.weekly_loss_pct
        drawdown_pct = rm.drawdown_pct
        consecutive_losses = rm.consecutive_losses
    broker_spec = BrokerSymbolSpec.from_dict(account.symbol_specs_json)
    risk_ctx = RiskInputContext(
        environment=account.environment,
        auto_trading_enabled=account.auto_trading_enabled,
        live_trading_enabled=account.live_trading_enabled,
        live_risk_confirmed=account.live_risk_confirmed_at is not None,
        emergency_stop_active=account.emergency_stop_active,
        ea_online=is_ea_online_and_fresh(mt5_conn, now_utc=eval_now),
        reconciliation_ok=bool(mt5_conn and mt5_conn.reconciliation_status == "OK"),
        order_type=setup.order_type,
        direction=setup.direction,
        entry_price=setup.entry_price or 0.0,
        stop_loss=setup.stop_loss_price or 0.0,
        take_profit=setup.take_profit_price or 0.0,
        current_bid=latest_snapshot.current_bid if latest_snapshot else None,
        current_ask=latest_snapshot.current_ask if latest_snapshot else None,
        current_spread_points=spread,
        latest_candle_utc=setup.candle_time_utc,
        market_data_max_age_seconds=mode_config.setup_expiry_minutes * 60,
        balance=latest_snapshot.balance if latest_snapshot else 0.0,
        equity=latest_snapshot.equity if latest_snapshot else 0.0,
        margin_used=latest_snapshot.margin if latest_snapshot else 0.0,
        free_margin=latest_snapshot.free_margin if latest_snapshot else 0.0,
        open_positions_count=latest_snapshot.open_positions_count if latest_snapshot else 0,
        pending_orders_count=latest_snapshot.pending_orders_count if latest_snapshot else 0,
        daily_loss_pct=daily_loss_pct,
        weekly_loss_pct=weekly_loss_pct,
        drawdown_pct=drawdown_pct,
        consecutive_losses=consecutive_losses,
        broker_spec=broker_spec,
        risk_configured_by_user=bool(risk_setting and risk_setting.configured_by_user),
        require_stop_loss=risk_setting.require_stop_loss if risk_setting else True,
        min_risk_reward=risk_setting.min_risk_reward if risk_setting else mode_config.min_risk_reward,
        max_risk_per_trade_pct=risk_setting.max_risk_per_trade_pct if risk_setting else None,
        max_daily_loss_pct=risk_setting.max_daily_loss_pct if risk_setting else None,
        max_weekly_loss_pct=risk_setting.max_weekly_loss_pct if risk_setting else None,
        max_drawdown_pct=risk_setting.max_drawdown_pct if risk_setting else None,
        max_consecutive_losses=risk_setting.max_consecutive_losses if risk_setting else None,
        max_spread_points=risk_setting.max_spread_points if risk_setting else mode_config.max_spread_points,
        max_margin_usage_pct=risk_setting.max_margin_usage_pct if risk_setting else None,
        min_margin_level_pct=risk_setting.min_margin_level_pct if risk_setting else None,
        allow_overnight=risk_setting.allow_overnight if risk_setting else mode_config.allow_overnight,
        allow_weekend=risk_setting.allow_weekend if risk_setting else mode_config.allow_weekend,
        lot_configured_by_user=bool(lot_setting and lot_setting.configured_by_user),
        lot_mode=lot_setting.lot_mode if lot_setting else "MANUAL",
        manual_lot_size=lot_setting.manual_lot_size if lot_setting else None,
        auto_lot_basis=lot_setting.auto_lot_basis if lot_setting else "EQUITY",
        auto_risk_percent=lot_setting.auto_risk_percent if lot_setting else None,
        risk_mode=risk_setting.risk_mode if risk_setting else RiskOperatingMode.PROTECTED.value,
        parameter_states=dict(risk_setting.parameter_states_json or {}) if risk_setting else {},
        off_acknowledged=bool(risk_setting and risk_setting.off_acknowledged),
        now_utc=now_utc or datetime.now(UTC),
    )

    risk_dec = risk_engine.evaluate(risk_ctx)
    cycle.risk_mode_locked = risk_dec.risk_mode
    db.add(
        RiskAssessment(
            trade_cycle_id=cycle.id,
            setup_id=setup.setup_id,
            broker_account_id=account.id,
            approved=risk_dec.approved,
            lot_mode=risk_ctx.lot_mode,
            calculated_lot=risk_dec.lot_result.calculated_lot if risk_dec.lot_result else None,
            estimated_risk_amount=risk_dec.lot_result.estimated_risk_amount if risk_dec.lot_result else None,
            estimated_risk_percent=risk_dec.lot_result.estimated_risk_percent if risk_dec.lot_result else None,
            estimated_margin=risk_dec.lot_result.estimated_margin if risk_dec.lot_result else None,
            checks_passed_json=risk_dec.checks_passed,
            rejection_reasons_json=risk_dec.rejection_reasons,
            risk_mode=risk_dec.risk_mode,
            disabled_policies_json=risk_dec.disabled_policies,
            mandatory_checks_json=risk_dec.mandatory_checks,
            effective_config_json={
                "audit_label": risk_dec.audit_label,
                "display_notice": risk_dec.display_notice,
            },
        )
    )
    if risk_dec.risk_mode == RiskOperatingMode.OFF.value:
        await record_audit(
            db,
            event_type="RISK_MODE_OFF_EXECUTION",
            resource_type="trade_cycle",
            actor_type="SYSTEM",
            user_id=account.user_id,
            broker_account_id=account.id,
            resource_id=cycle.id,
            severity="WARNING",
            details={
                "marker": "RISK_MODE_OFF",
                "symbol": account.active_symbol,
                "setup_id": setup.setup_id,
                "risk_mode": "OFF",
                "permitted": risk_dec.approved,
                "disabled_policies": risk_dec.disabled_policies,
                "mandatory_checks": risk_dec.mandatory_checks,
                "rejections": risk_dec.rejection_reasons,
            },
        )

    if not risk_dec.approved or not risk_dec.lot_result or not risk_dec.lot_result.calculated_lot:
        await trade_cycle_manager.transition(
            db,
            cycle,
            CycleState.REJECTED,
            reason=f"RISK_REJECTED: {', '.join(risk_dec.rejection_reasons[:3])}",
        )
        return PipelineOutcome(
            status="RISK_REJECTED",
            ai_called=True,
            setup=setup,
            ai_decision=ai_resp,
            risk_decision=risk_dec,
            cycle=cycle,
            reason="; ".join(risk_dec.rejection_reasons),
        )

    # Step 12: Approved -> create idempotent BUY_LIMIT / SELL_LIMIT command for MT5 EA
    await trade_cycle_manager.transition(db, cycle, CycleState.APPROVED, reason="RISK_AND_AI_APPROVED")
    cmd = await trade_cycle_manager.create_idempotent_pending_limit_command(
        db,
        cycle=cycle,
        order_type=setup.order_type,
        volume=risk_dec.lot_result.calculated_lot,
        entry_price=setup.entry_price or 0.0,
        stop_loss=setup.stop_loss_price or 0.0,
        take_profit=setup.take_profit_price or 0.0,
        expiry_minutes=mode_config.pending_order_expiry_minutes,
    )
    return PipelineOutcome(
        status="COMMAND_CREATED",
        ai_called=True,
        setup=setup,
        ai_decision=ai_resp,
        risk_decision=risk_dec,
        cycle=cycle,
        command=cmd,
        reason="Pending limit command queued for MT5 EA verification and execution",
    )


@dataclass
class FullAIPipelineOutcome:
    status: str  # BLOCKED_LOCK | NO_MARKET_DATA | AI_WAIT_OR_NO_TRADE | LOW_CONFIDENCE | RISK_REJECTED | COMMAND_CREATED
    correlation_id: str
    ai_called: bool
    decision: FullAIDecisionResponse | None = None
    risk_decision: RiskDecision | None = None
    cycle: TradeCycle | None = None
    command: TradeCommand | None = None
    reason: str = ""


@dataclass
class PendingReanalysisOutcome:
    status: str  # NO_ACTIVE_PENDING | RECONCILIATION_REQUIRED | COOLDOWN_ACTIVE | ACTION_APPLIED | RISK_REJECTED | MAX_MODIFICATIONS_REACHED
    correlation_id: str
    ai_called: bool
    reanalysis: PendingReanalysisResponse | None = None
    command: TradeCommand | None = None
    evaluation: PendingOrderEvaluation | None = None
    reason: str = ""


def _build_risk_summary_dict(risk_setting: RiskSetting | None, lot_setting: LotSetting | None) -> dict[str, Any]:
    mode = risk_setting.risk_mode if risk_setting else RiskOperatingMode.PROTECTED.value
    eff = resolve_effective_risk_config(
        risk_mode=mode,
        values={
            "min_risk_reward": risk_setting.min_risk_reward if risk_setting else 2.0,
            "max_risk_per_trade_pct": risk_setting.max_risk_per_trade_pct if risk_setting else 0.5,
            "max_daily_loss_pct": risk_setting.max_daily_loss_pct if risk_setting else 2.0,
            "max_drawdown_pct": risk_setting.max_drawdown_pct if risk_setting else 5.0,
            "max_spread_points": risk_setting.max_spread_points if risk_setting else 35.0,
        },
        parameter_states=dict(risk_setting.parameter_states_json or {}) if risk_setting else {},
    )
    return {
        "configured": bool(
            risk_setting and (risk_setting.configured_by_user or (risk_setting.risk_mode == "OFF" and risk_setting.off_acknowledged))
        ),
        "risk_mode": eff.risk_mode,
        "is_risk_off": eff.is_risk_off,
        "status_banner": eff.status_banner,
        "display_notice": eff.display_notice,
        "enabled_policies": eff.enabled_policies,
        "disabled_policies": eff.disabled_policies,
        "min_risk_reward": risk_setting.min_risk_reward if risk_setting else 2.0,
        "max_risk_per_trade_pct": risk_setting.max_risk_per_trade_pct if risk_setting else 0.5,
        "max_daily_loss_pct": risk_setting.max_daily_loss_pct if risk_setting else 2.0,
        "max_drawdown_pct": risk_setting.max_drawdown_pct if risk_setting else 5.0,
        "max_spread_points": risk_setting.max_spread_points if risk_setting else 35.0,
        "lot_mode": lot_setting.lot_mode if lot_setting else "MANUAL",
    }


async def _load_active_strategy_context(
    db: AsyncSession, *, user_id: str, symbol: str
) -> tuple[str | None, dict[str, Any] | None]:
    res = await db.execute(
        select(Strategy)
        .where(
            Strategy.user_id == user_id,
            Strategy.is_deleted.is_(False),
            Strategy.is_active.is_(True),
        )
        .order_by(Strategy.updated_at.desc())
        .limit(5)
    )
    strategies = res.scalars().all()
    chosen = next((s for s in strategies if s.instrument.upper() == symbol.upper()), None) or (
        strategies[0] if strategies else None
    )
    if chosen is None:
        return None, None
    ver_res = await db.execute(
        select(StrategyVersion)
        .where(StrategyVersion.strategy_id == chosen.id)
        .order_by(StrategyVersion.version_number.desc())
        .limit(1)
    )
    ver = ver_res.scalar_one_or_none()
    return chosen.id, {
        "strategy_id": chosen.id,
        "name": chosen.name,
        "instrument": chosen.instrument,
        "version_number": ver.version_number if ver else 1,
        "modules": (ver.modules_config_json or {}).get("active_modules", []) if ver else [],
        "thresholds": ver.thresholds_json if ver else {},
    }


async def run_full_ai_decision_pipeline(
    db: AsyncSession,
    *,
    account: BrokerAccount,
    mt5_conn: MT5Connection | None,
    latest_snapshot: AccountSnapshot | None,
    risk_setting: RiskSetting | None,
    lot_setting: LotSetting | None,
    mode_config: ModeConfig,
    candles_by_tf: dict[str, list[Candle]],
    min_ai_confidence: float | None = None,
    daily_loss_pct: float = 0.0,
    weekly_loss_pct: float = 0.0,
    drawdown_pct: float = 0.0,
    consecutive_losses: int = 0,
    trigger_reason: str = "M5_CLOSED_CANDLE",
    require_scanner_prefilter: bool = False,
    adapter_override: AIProviderAdapter | None = None,
    now_utc: datetime | None = None,
) -> FullAIPipelineOutcome:
    """DBS TRADE v2.0.4 Autonomous FULL AI & HYBRID (Scanner Pre-Filter -> Full AI) pipeline.

    AI independently analyzes real multi-timeframe closed candles + SMC/ICT/CISD/FVG/ATR context
    and chooses BUY_LIMIT, SELL_LIMIT, BUY_NOW, SELL_NOW, WAIT, or NO_TRADE.
    Risk Engine & Single Active Trade Cycle Lock remain strict independent gatekeepers.
    """
    corr_id = f"fai_{uuid.uuid4().hex[:16]}"
    now = now_utc or datetime.now(UTC)

    if not getattr(account, "ai_enabled", True):
        return FullAIPipelineOutcome(
            status="AI_PAUSED",
            correlation_id=corr_id,
            ai_called=False,
            reason="AI Center dinonaktifkan oleh pengguna (AI Aktif: OFF). 0 token terpakai.",
        )

    # Prevent duplicate concurrent LLM calls for the same account (AI-009)
    lock_token = ai_analysis_lock.acquire(account.id)
    if lock_token is None:
        return FullAIPipelineOutcome(
            status="ANALYSIS_IN_PROGRESS",
            correlation_id=corr_id,
            ai_called=False,
            reason="Analisis AI untuk akun ini sedang berjalan. Menunggu selesai (0 token).",
        )
    try:
        return await _run_full_ai_decision_pipeline_locked(
            db,
            corr_id=corr_id,
            now=now,
            account=account,
            mt5_conn=mt5_conn,
            latest_snapshot=latest_snapshot,
            risk_setting=risk_setting,
            lot_setting=lot_setting,
            mode_config=mode_config,
            candles_by_tf=candles_by_tf,
            min_ai_confidence=min_ai_confidence,
            daily_loss_pct=daily_loss_pct,
            weekly_loss_pct=weekly_loss_pct,
            drawdown_pct=drawdown_pct,
            consecutive_losses=consecutive_losses,
            trigger_reason=trigger_reason,
            require_scanner_prefilter=require_scanner_prefilter,
            adapter_override=adapter_override,
            now_utc=now_utc,
        )
    finally:
        ai_analysis_lock.release(account.id, lock_token)


async def _run_full_ai_decision_pipeline_locked(
    db: AsyncSession,
    *,
    corr_id: str,
    now: datetime,
    account: BrokerAccount,
    mt5_conn: MT5Connection | None,
    latest_snapshot: AccountSnapshot | None,
    risk_setting: RiskSetting | None,
    lot_setting: LotSetting | None,
    mode_config: ModeConfig,
    candles_by_tf: dict[str, list[Candle]],
    min_ai_confidence: float | None = None,
    daily_loss_pct: float = 0.0,
    weekly_loss_pct: float = 0.0,
    drawdown_pct: float = 0.0,
    consecutive_losses: int = 0,
    trigger_reason: str = "M5_CLOSED_CANDLE",
    require_scanner_prefilter: bool = False,
    adapter_override: AIProviderAdapter | None = None,
    now_utc: datetime | None = None,
) -> FullAIPipelineOutcome:

    # 1. Single Active Trade Cycle Lock + Active Open Position check FIRST
    #    Guarantees AI NEVER analyzes or opens another trade until any open position is fully closed.
    existing_lock = await trade_cycle_manager.get_active_cycle(db, account.id)
    if existing_lock is not None:
        return FullAIPipelineOutcome(
            status="BLOCKED_LOCK",
            correlation_id=corr_id,
            ai_called=False,
            cycle=existing_lock,
            reason=f"Single Active Trade Cycle Lock active (state={existing_lock.state}, setup={existing_lock.setup_id})",
        )

    open_pos_res = await db.execute(
        select(Position)
        .where(
            Position.broker_account_id == account.id,
            Position.status.in_(["OPEN", "PARTIAL", "CLOSING"]),
        )
        .limit(1)
    )
    open_pos = open_pos_res.scalar_one_or_none()
    if open_pos is not None:
        return FullAIPipelineOutcome(
            status="BLOCKED_OPEN_POSITION",
            correlation_id=corr_id,
            ai_called=False,
            reason=f"Posisi terbuka aktif di MT5 (ticket={open_pos.broker_position_ticket}). Menunggu posisi close sebelum analisa ulang.",
        )

    effective_min_confidence = (
        float(min_ai_confidence)
        if min_ai_confidence is not None
        else float(getattr(account, "full_ai_min_confidence", 65.0))
    )

    # 2. Verify real closed candles exist (NEVER fabricate market data!)
    m5_closed = filter_closed_candles(candles_by_tf.get("M5") or [], allow_intrabar_risky=False)
    m15_closed = filter_closed_candles(candles_by_tf.get("M15") or [], allow_intrabar_risky=False)
    primary_bars = m5_closed if len(m5_closed) >= 10 else m15_closed
    if len(primary_bars) < 10:
        return FullAIPipelineOutcome(
            status="NO_MARKET_DATA",
            correlation_id=corr_id,
            ai_called=False,
            reason="Insufficient verified closed candles (need >=10 closed M5 or M15 bars from MT5).",
        )

    spread = (
        latest_snapshot.current_spread_points
        if latest_snapshot and latest_snapshot.current_spread_points is not None
        else primary_bars[-1].spread_points
    )

    # 3. Supplementary scanner hint (data only — AI decides independently!)
    scanner_setup = evaluate_strategy_setup(
        symbol=account.active_symbol,
        mode_config=mode_config,
        entry_candles_raw=primary_bars,
        confirmation_candles_raw=candles_by_tf.get("M15"),
        higher_tf_candles_raw=candles_by_tf.get("H1"),
        current_spread_points=spread,
    )
    if require_scanner_prefilter:
        has_initial_structure = bool(
            scanner_setup.valid
            or scanner_setup.confluence_score >= 30.0
            or len(scanner_setup.modules_triggered) >= 2
        )
        if not has_initial_structure:
            return FullAIPipelineOutcome(
                status="HYBRID_SCANNER_FILTERED",
                correlation_id=corr_id,
                ai_called=False,
                reason=(
                    f"Mode Hybrid (Opsi A): Scanner belum mendeteksi struktur/momentum awal "
                    f"(score={scanner_setup.confluence_score:.0f}, modul={len(scanner_setup.modules_triggered)}). "
                    "AI tidak dipanggil (hemat token)."
                ),
            )
    active_strategy_id, active_strategy_ctx = await _load_active_strategy_context(
        db, user_id=account.user_id, symbol=account.active_symbol
    )
    scanner_hint = {
        "valid": scanner_setup.valid,
        "direction": scanner_setup.direction,
        "confluence_score": scanner_setup.confluence_score,
        "modules_triggered": scanner_setup.modules_triggered,
        "active_strategy": active_strategy_ctx,
    }

    market_ctx, payload_hash = build_full_ai_market_context(
        symbol=account.active_symbol,
        candles_by_tf=candles_by_tf,
        current_bid=latest_snapshot.current_bid if latest_snapshot else None,
        current_ask=latest_snapshot.current_ask if latest_snapshot else None,
        current_spread_points=spread,
        broker_specs=account.symbol_specs_json,
        risk_summary=_build_risk_summary_dict(risk_setting, lot_setting),
        scanner_context=scanner_hint,
        trigger_reason=trigger_reason,
    )

    allow_mkt = bool(
        account.market_execution_enabled
        and (account.environment.upper() != "LIVE" or account.live_market_execution_confirmed_at is not None)
    )

    ai_resp, provider_slug, model_id, latency_ms = await ai_optimizer.evaluate_full_ai_analysis(
        db,
        user_id=account.user_id,
        broker_account_id=account.id,
        symbol=account.active_symbol,
        primary_tf=str(market_ctx.get("primary_timeframe", "M5")),
        market_context=market_ctx,
        payload_hash=payload_hash,
        correlation_id=corr_id,
        allow_market_execution=allow_mkt,
        min_confidence=effective_min_confidence,
        custom_playbook=getattr(account, "ai_custom_playbook_json", None),
        adapter_override=adapter_override,
    )

    # 4. Non-actionable decisions (WAIT / NO_TRADE) -> persist auditable analysis, zero trade!
    if ai_resp.decision in (FullAIDecisionEnum.WAIT, FullAIDecisionEnum.NO_TRADE):
        ai_resp.risk_status = "NOT_APPLICABLE"
        await ai_optimizer.persist_full_ai_analysis_record(
            db,
            broker_account_id=account.id,
            trade_cycle_id=None,
            setup_id=corr_id,
            correlation_id=corr_id,
            provider_slug=provider_slug,
            model_id=model_id,
            payload_hash=payload_hash,
            decision=ai_resp,
            risk_status="NOT_APPLICABLE",
            latency_ms=latency_ms,
        )
        await record_audit(
            db,
            event_type="FULL_AI_ANALYSIS_WAIT",
            resource_type="ai_analysis",
            actor_type="SYSTEM",
            user_id=account.user_id,
            broker_account_id=account.id,
            resource_id=corr_id,
            details={"decision": ai_resp.decision.value, "bias": ai_resp.market_bias.value, "reason": ai_resp.reason[:200]},
        )
        return FullAIPipelineOutcome(
            status="AI_WAIT_OR_NO_TRADE",
            correlation_id=corr_id,
            ai_called=True,
            decision=ai_resp,
            reason=ai_resp.reason or f"AI decided {ai_resp.decision.value}",
        )

    if effective_min_confidence > 0.0 and ai_resp.confidence < effective_min_confidence:
        ai_resp.risk_status = "REJECTED_LOW_CONFIDENCE"
        await ai_optimizer.persist_full_ai_analysis_record(
            db,
            broker_account_id=account.id,
            trade_cycle_id=None,
            setup_id=corr_id,
            correlation_id=corr_id,
            provider_slug=provider_slug,
            model_id=model_id,
            payload_hash=payload_hash,
            decision=ai_resp,
            risk_status="REJECTED_LOW_CONFIDENCE",
            latency_ms=latency_ms,
        )
        return FullAIPipelineOutcome(
            status="LOW_CONFIDENCE",
            correlation_id=corr_id,
            ai_called=True,
            decision=ai_resp,
            reason=f"AI confidence {ai_resp.confidence:.1f} below threshold {effective_min_confidence:.1f}",
        )

    # 5. Acquire persistent Single Active Trade Cycle Lock (NO silent Limit->Market mutation — AI-004)
    direction = "BUY" if ai_resp.decision in (FullAIDecisionEnum.BUY_LIMIT, FullAIDecisionEnum.BUY_NOW) else "SELL"
    order_type = ai_resp.decision.value
    # Recompute post-LLM clock & fetch freshest MT5 snapshot BEFORE Risk Engine evaluation (AI-003, AI-008)
    eval_now = now_utc or datetime.now(UTC)
    fresh_snap_res = await db.execute(
        select(AccountSnapshot)
        .where(AccountSnapshot.broker_account_id == account.id)
        .order_by(AccountSnapshot.created_at.desc())
        .limit(1)
    )
    db_fresh_snap = fresh_snap_res.scalar_one_or_none()
    if db_fresh_snap is not None and (
        latest_snapshot is None
        or (db_fresh_snap.id != latest_snapshot.id and db_fresh_snap.created_at >= latest_snapshot.created_at)
    ):
        latest_snapshot = db_fresh_snap
        if latest_snapshot.current_spread_points is not None:
            spread = latest_snapshot.current_spread_points

    if daily_loss_pct == 0.0 and weekly_loss_pct == 0.0 and drawdown_pct == 0.0 and consecutive_losses == 0:
        rm = await compute_account_risk_metrics(
            db, broker_account_id=account.id, latest_snapshot=latest_snapshot, now_utc=eval_now
        )
        daily_loss_pct = rm.daily_loss_pct
        weekly_loss_pct = rm.weekly_loss_pct
        drawdown_pct = rm.drawdown_pct
        consecutive_losses = rm.consecutive_losses
    entry_thesis = {
        "correlation_id": corr_id,
        "decision": ai_resp.decision.value,
        "market_bias": ai_resp.market_bias.value,
        "market_condition": ai_resp.market_condition.value,
        "analysis": ai_resp.analysis.model_dump(),
        "reason": ai_resp.reason,
        "invalidation": ai_resp.analysis.invalidation,
    }
    cycle = await trade_cycle_manager.acquire_lock(
        db,
        broker_account=account,
        setup_id=corr_id,
        symbol=account.active_symbol,
        direction=direction,
        strategy_id=active_strategy_id,
        risk_mode_locked=risk_setting.risk_mode if risk_setting else RiskOperatingMode.PROTECTED.value,
        locked_params={
            "mode": "FULL_AI_ANALYSIS",
            "entry_price": ai_resp.entry_price,
            "stop_loss": ai_resp.stop_loss,
            "take_profit": ai_resp.take_profit,
            "order_type": order_type,
            "entry_thesis": entry_thesis,
        },
    )
    if cycle is None:
        return FullAIPipelineOutcome(
            status="BLOCKED_LOCK",
            correlation_id=corr_id,
            ai_called=True,
            decision=ai_resp,
            reason="Concurrent lock acquisition blocked by persistent Single Active Trade Cycle Lock",
        )

    await trade_cycle_manager.transition(db, cycle, CycleState.AI_PENDING, reason="FULL_AI_DECISION_VALIDATING_RISK")

    # 6. Run Independent Risk Engine (Final Authority — AI can NEVER override!)
    broker_spec = BrokerSymbolSpec.from_dict(account.symbol_specs_json)
    risk_ctx = RiskInputContext(
        environment=account.environment,
        auto_trading_enabled=account.auto_trading_enabled,
        live_trading_enabled=account.live_trading_enabled,
        live_risk_confirmed=account.live_risk_confirmed_at is not None,
        emergency_stop_active=account.emergency_stop_active,
        ea_online=is_ea_online_and_fresh(mt5_conn, now_utc=eval_now),
        reconciliation_ok=bool(mt5_conn and mt5_conn.reconciliation_status == "OK"),
        order_type=order_type,
        direction=direction,
        entry_price=ai_resp.entry_price or 0.0,
        stop_loss=ai_resp.stop_loss or 0.0,
        take_profit=ai_resp.take_profit or 0.0,
        current_bid=latest_snapshot.current_bid if latest_snapshot else None,
        current_ask=latest_snapshot.current_ask if latest_snapshot else None,
        current_spread_points=spread,
        latest_candle_utc=primary_bars[-1].time_utc,
        market_data_max_age_seconds=mode_config.setup_expiry_minutes * 60,
        balance=latest_snapshot.balance if latest_snapshot else 0.0,
        equity=latest_snapshot.equity if latest_snapshot else 0.0,
        margin_used=latest_snapshot.margin if latest_snapshot else 0.0,
        free_margin=latest_snapshot.free_margin if latest_snapshot else 0.0,
        open_positions_count=latest_snapshot.open_positions_count if latest_snapshot else 0,
        pending_orders_count=latest_snapshot.pending_orders_count if latest_snapshot else 0,
        daily_loss_pct=daily_loss_pct,
        weekly_loss_pct=weekly_loss_pct,
        drawdown_pct=drawdown_pct,
        consecutive_losses=consecutive_losses,
        broker_spec=broker_spec,
        risk_configured_by_user=bool(risk_setting and risk_setting.configured_by_user),
        require_stop_loss=risk_setting.require_stop_loss if risk_setting else True,
        min_risk_reward=risk_setting.min_risk_reward if risk_setting else mode_config.min_risk_reward,
        max_risk_per_trade_pct=risk_setting.max_risk_per_trade_pct if risk_setting else None,
        max_daily_loss_pct=risk_setting.max_daily_loss_pct if risk_setting else None,
        max_weekly_loss_pct=risk_setting.max_weekly_loss_pct if risk_setting else None,
        max_drawdown_pct=risk_setting.max_drawdown_pct if risk_setting else None,
        max_consecutive_losses=risk_setting.max_consecutive_losses if risk_setting else None,
        max_spread_points=risk_setting.max_spread_points if risk_setting else mode_config.max_spread_points,
        max_margin_usage_pct=risk_setting.max_margin_usage_pct if risk_setting else None,
        min_margin_level_pct=risk_setting.min_margin_level_pct if risk_setting else None,
        allow_overnight=risk_setting.allow_overnight if risk_setting else mode_config.allow_overnight,
        allow_weekend=risk_setting.allow_weekend if risk_setting else mode_config.allow_weekend,
        lot_configured_by_user=bool(lot_setting and lot_setting.configured_by_user),
        lot_mode=lot_setting.lot_mode if lot_setting else "MANUAL",
        manual_lot_size=lot_setting.manual_lot_size if lot_setting else None,
        auto_lot_basis=lot_setting.auto_lot_basis if lot_setting else "EQUITY",
        auto_risk_percent=lot_setting.auto_risk_percent if lot_setting else None,
        allow_market_execution=account.market_execution_enabled,
        live_market_execution_confirmed=account.live_market_execution_confirmed_at is not None,
        max_market_slippage_points=account.max_market_slippage_points,
        risk_mode=risk_setting.risk_mode if risk_setting else RiskOperatingMode.PROTECTED.value,
        parameter_states=dict(risk_setting.parameter_states_json or {}) if risk_setting else {},
        off_acknowledged=bool(risk_setting and risk_setting.off_acknowledged),
        now_utc=eval_now,
    )

    risk_dec = risk_engine.evaluate(risk_ctx)
    cycle.risk_mode_locked = risk_dec.risk_mode
    db.add(
        RiskAssessment(
            trade_cycle_id=cycle.id,
            setup_id=corr_id,
            broker_account_id=account.id,
            approved=risk_dec.approved,
            lot_mode=risk_ctx.lot_mode,
            calculated_lot=risk_dec.lot_result.calculated_lot if risk_dec.lot_result else None,
            estimated_risk_amount=risk_dec.lot_result.estimated_risk_amount if risk_dec.lot_result else None,
            estimated_risk_percent=risk_dec.lot_result.estimated_risk_percent if risk_dec.lot_result else None,
            estimated_margin=risk_dec.lot_result.estimated_margin if risk_dec.lot_result else None,
            checks_passed_json=risk_dec.checks_passed,
            rejection_reasons_json=risk_dec.rejection_reasons,
            risk_mode=risk_dec.risk_mode,
            disabled_policies_json=risk_dec.disabled_policies,
            mandatory_checks_json=risk_dec.mandatory_checks,
            effective_config_json={
                "audit_label": risk_dec.audit_label,
                "display_notice": risk_dec.display_notice,
            },
        )
    )
    if risk_dec.risk_mode == RiskOperatingMode.OFF.value:
        await record_audit(
            db,
            event_type="RISK_MODE_OFF_EXECUTION",
            resource_type="trade_cycle",
            actor_type="SYSTEM",
            user_id=account.user_id,
            broker_account_id=account.id,
            resource_id=cycle.id,
            severity="WARNING",
            details={
                "marker": "RISK_MODE_OFF",
                "symbol": account.active_symbol,
                "correlation_id": corr_id,
                "order_type": order_type,
                "risk_mode": "OFF",
                "permitted": risk_dec.approved,
                "disabled_policies": risk_dec.disabled_policies,
                "mandatory_checks": risk_dec.mandatory_checks,
                "rejections": risk_dec.rejection_reasons,
            },
        )

    risk_passed = bool(risk_dec.approved and risk_dec.lot_result and risk_dec.lot_result.calculated_lot)
    risk_status_str = (
        ("RISK_MANAGEMENT_OFF" if risk_dec.risk_mode == RiskOperatingMode.OFF.value else "APPROVED")
        if risk_passed
        else "REJECTED"
    )
    ai_resp.risk_status = risk_status_str
    if not risk_passed and risk_dec.rejection_reasons:
        rej_summary = ", ".join(risk_dec.rejection_reasons[:3])
        ai_resp.reason = f"[RISK REJECTED: {rej_summary}] {ai_resp.reason}"[:1000]
    await ai_optimizer.persist_full_ai_analysis_record(
        db,
        broker_account_id=account.id,
        trade_cycle_id=cycle.id,
        setup_id=corr_id,
        correlation_id=corr_id,
        provider_slug=provider_slug,
        model_id=model_id,
        payload_hash=payload_hash,
        decision=ai_resp,
        risk_status=risk_status_str,
        latency_ms=latency_ms,
    )

    if not risk_passed or not risk_dec.lot_result or not risk_dec.lot_result.calculated_lot:
        await trade_cycle_manager.transition(
            db,
            cycle,
            CycleState.REJECTED,
            reason=f"FULL_AI_RISK_REJECTED: {', '.join(risk_dec.rejection_reasons[:3])}",
        )
        return FullAIPipelineOutcome(
            status="RISK_REJECTED",
            correlation_id=corr_id,
            ai_called=True,
            decision=ai_resp,
            risk_decision=risk_dec,
            cycle=cycle,
            reason="; ".join(risk_dec.rejection_reasons),
        )

    # 7. Approved -> dispatch through separated Limit vs Market command path
    await trade_cycle_manager.transition(db, cycle, CycleState.APPROVED, reason=f"FULL_AI_APPROVED:{order_type}")
    if order_type in ("BUY_LIMIT", "SELL_LIMIT"):
        cmd = await trade_cycle_manager.create_idempotent_pending_limit_command(
            db,
            cycle=cycle,
            order_type=order_type,
            volume=risk_dec.lot_result.calculated_lot,
            entry_price=ai_resp.entry_price or 0.0,
            stop_loss=ai_resp.stop_loss or 0.0,
            take_profit=ai_resp.take_profit or 0.0,
            expiry_minutes=mode_config.pending_order_expiry_minutes,
        )
    else:
        # Never mutate entry_price after Risk Engine approval (AI-003): keep validated ai_resp.entry_price
        cmd = await trade_cycle_manager.create_idempotent_market_command(
            db,
            cycle=cycle,
            order_type=order_type,
            volume=risk_dec.lot_result.calculated_lot,
            entry_price=ai_resp.entry_price or 0.0,
            stop_loss=ai_resp.stop_loss or 0.0,
            take_profit=ai_resp.take_profit or 0.0,
            deviation_points=int(account.max_market_slippage_points),
        )

    await record_audit(
        db,
        event_type="FULL_AI_COMMAND_QUEUED",
        resource_type="trade_command",
        actor_type="SYSTEM",
        user_id=account.user_id,
        broker_account_id=account.id,
        resource_id=cmd.command_id,
        details={
            "correlation_id": corr_id,
            "action": cmd.action,
            "order_type": order_type,
            "volume": cmd.volume,
            "entry": cmd.entry_price,
            "sl": cmd.stop_loss,
            "tp": cmd.take_profit,
        },
    )
    return FullAIPipelineOutcome(
        status="COMMAND_CREATED",
        correlation_id=corr_id,
        ai_called=True,
        decision=ai_resp,
        risk_decision=risk_dec,
        cycle=cycle,
        command=cmd,
        reason=f"{cmd.action} ({order_type}) queued for MT5 execution after independent Risk Engine approval",
    )


async def run_pending_order_reanalysis(
    db: AsyncSession,
    *,
    account: BrokerAccount,
    mt5_conn: MT5Connection | None,
    latest_snapshot: AccountSnapshot | None,
    risk_setting: RiskSetting | None,
    lot_setting: LotSetting | None,
    mode_config: ModeConfig,
    candles_by_tf: dict[str, list[Candle]],
    trigger_reason: str = "M5_CANDLE_CLOSED",
    force: bool = False,
    adapter_override: AIProviderAdapter | None = None,
    now_utc: datetime | None = None,
) -> PendingReanalysisOutcome:
    """Evaluate an untouched active pending order against latest market structure & broker truth.

    Safety invariants:
    - Requires active ORDER_PENDING cycle and broker reconciliation == OK (fail-closed otherwise).
    - Respects cooldown and max_pending_modifications.
    - NEVER places replacement or market order before old pending order is confirmed cancelled by MT5!
    """
    corr_id = f"pre_{uuid.uuid4().hex[:16]}"
    now = now_utc or datetime.now(UTC)

    if not getattr(account, "ai_enabled", True):
        return PendingReanalysisOutcome(
            status="AI_PAUSED",
            correlation_id=corr_id,
            ai_called=False,
            reason="AI Center sedang dinonaktifkan (AI Aktif: OFF). 0 token terpakai.",
        )

    cycle = await trade_cycle_manager.get_active_cycle(db, account.id)
    if cycle is None or cycle.state != CycleState.ORDER_PENDING.value:
        return PendingReanalysisOutcome(
            status="NO_ACTIVE_PENDING",
            correlation_id=corr_id,
            ai_called=False,
            reason="No active ORDER_PENDING trade cycle to re-analyze.",
        )

    po_res = await db.execute(
        select(PendingOrder)
        .where(PendingOrder.trade_cycle_id == cycle.id, PendingOrder.status == "PLACED")
        .order_by(PendingOrder.created_at.desc())
        .limit(1)
    )
    pending = po_res.scalar_one_or_none()
    if pending is None:
        return PendingReanalysisOutcome(
            status="NO_ACTIVE_PENDING",
            correlation_id=corr_id,
            ai_called=False,
            reason="No PLACED pending order row found for active cycle.",
        )

    # Broker reconciliation safety check BEFORE any order modification/cancel/replace
    if mt5_conn is None or mt5_conn.connection_status != "ONLINE" or mt5_conn.reconciliation_status != "OK":
        return PendingReanalysisOutcome(
            status="RECONCILIATION_REQUIRED",
            correlation_id=corr_id,
            ai_called=False,
            reason="Broker reconciliation is not OK or MT5 EA is offline; skipping pending order mutation (fail-closed).",
        )

    # Cooldown guard (bypassable only if forced manually or order is within 5 minutes of expiry)
    near_expiry = False
    if pending.expiration_utc is not None:
        exp = pending.expiration_utc if pending.expiration_utc.tzinfo else pending.expiration_utc.replace(tzinfo=UTC)
        near_expiry = (exp - now).total_seconds() <= 300
    if not force and not near_expiry and pending.last_reanalyzed_at is not None:
        last_ra = (
            pending.last_reanalyzed_at
            if pending.last_reanalyzed_at.tzinfo
            else pending.last_reanalyzed_at.replace(tzinfo=UTC)
        )
        if (now - last_ra).total_seconds() < account.pending_reanalysis_cooldown_sec:
            return PendingReanalysisOutcome(
                status="COOLDOWN_ACTIVE",
                correlation_id=corr_id,
                ai_called=False,
                reason="Pending re-analysis cooldown still active.",
            )

    # Check no other pending modification/cancel command is currently in-flight
    inflight_res = await db.execute(
        select(TradeCommand.id).where(
            TradeCommand.trade_cycle_id == cycle.id,
            TradeCommand.action.in_(["MODIFY_PENDING", "CANCEL_PENDING", "PLACE_MARKET_ORDER"]),
            TradeCommand.status.in_(["CREATED", "DISPATCHED"]),
        )
    )
    if inflight_res.first() is not None:
        return PendingReanalysisOutcome(
            status="COOLDOWN_ACTIVE",
            correlation_id=corr_id,
            ai_called=False,
            reason="An order mutation command is already in-flight awaiting MT5 confirmation.",
        )

    spread = (
        latest_snapshot.current_spread_points
        if latest_snapshot and latest_snapshot.current_spread_points is not None
        else 0.0
    )
    pending_ctx = {
        "ticket": pending.broker_ticket,
        "order_type": pending.order_type,
        "entry_price": pending.price_open,
        "stop_loss": pending.sl,
        "take_profit": pending.tp,
        "volume": pending.volume,
        "expiration_utc": pending.expiration_utc.isoformat() if pending.expiration_utc else None,
        "modification_count": pending.modification_count,
        "max_modifications": account.max_pending_modifications,
        "thesis_status": pending.thesis_status,
    }
    prev_thesis = pending.entry_thesis_json or (cycle.locked_params_json or {}).get("entry_thesis")

    market_ctx, _ = build_full_ai_market_context(
        symbol=account.active_symbol,
        candles_by_tf=candles_by_tf,
        current_bid=latest_snapshot.current_bid if latest_snapshot else None,
        current_ask=latest_snapshot.current_ask if latest_snapshot else None,
        current_spread_points=spread,
        broker_specs=account.symbol_specs_json,
        risk_summary=_build_risk_summary_dict(risk_setting, lot_setting),
        existing_pending=pending_ctx,
        previous_thesis=prev_thesis,
        trigger_reason=trigger_reason,
    )

    allow_mkt = bool(
        account.market_execution_enabled
        and (account.environment.upper() != "LIVE" or account.live_market_execution_confirmed_at is not None)
    )
    re_resp, prov_slug, model_id, _lat = await ai_optimizer.evaluate_pending_reanalysis(
        db,
        user_id=account.user_id,
        broker_account_id=account.id,
        symbol=account.active_symbol,
        market_context=market_ctx,
        correlation_id=corr_id,
        allow_market_execution=allow_mkt,
        adapter_override=adapter_override,
    )

    pending.last_reanalyzed_at = now
    pending.thesis_status = re_resp.thesis_status
    pending.last_ai_action = re_resp.action.value

    cmd: TradeCommand | None = None
    risk_approved = True
    risk_rejections: list[str] = []
    exec_status = "RECORDED"
    outcome_status = "ACTION_APPLIED"

    if re_resp.action in (PendingActionEnum.KEEP_PENDING, PendingActionEnum.WAIT):
        exec_status = "KEPT_UNCHANGED"
    elif re_resp.action in (PendingActionEnum.CANCEL_PENDING, PendingActionEnum.NO_TRADE):
        cmd = await trade_cycle_manager.create_idempotent_cancel_pending_command(
            db, cycle=cycle, reason_tag=re_resp.action.value
        )
        exec_status = "CANCEL_QUEUED"
    elif re_resp.action in (
        PendingActionEnum.MODIFY_PENDING,
        PendingActionEnum.REPLACE_PENDING,
        PendingActionEnum.EXECUTE_MARKET,
    ):
        # Enforce max modification cap on MODIFY_PENDING / REPLACE_PENDING
        if (
            re_resp.action in (PendingActionEnum.MODIFY_PENDING, PendingActionEnum.REPLACE_PENDING)
            and pending.modification_count >= account.max_pending_modifications
        ):
            risk_approved = False
            risk_rejections = [
                f"MAX_PENDING_MODIFICATIONS_REACHED ({pending.modification_count} >= {account.max_pending_modifications})"
            ]
            exec_status = "BLOCKED_MAX_MODIFICATIONS"
            outcome_status = "MAX_MODIFICATIONS_REACHED"
        else:
            # Independent Risk Engine re-validation BEFORE any modify/replace/market execution!
            m5_bars = filter_closed_candles(
                candles_by_tf.get("M5") or candles_by_tf.get("M15") or [],
                allow_intrabar_risky=False,
            )
            # Fail-closed (None) if candles are missing — NEVER fabricate current timestamp (AI-008)
            latest_bar_ts = m5_bars[-1].time_utc if m5_bars else None
            eval_now = now_utc or datetime.now(UTC)
            rm = await compute_account_risk_metrics(
                db, broker_account_id=account.id, latest_snapshot=latest_snapshot, now_utc=eval_now
            )
            prop_ot = re_resp.proposed_order_type
            prop_dir = "BUY" if prop_ot in ("BUY_LIMIT", "BUY_NOW") else "SELL"
            risk_ctx = RiskInputContext(
                environment=account.environment,
                auto_trading_enabled=account.auto_trading_enabled,
                live_trading_enabled=account.live_trading_enabled,
                live_risk_confirmed=account.live_risk_confirmed_at is not None,
                emergency_stop_active=account.emergency_stop_active,
                ea_online=is_ea_online_and_fresh(mt5_conn, now_utc=eval_now),
                reconciliation_ok=bool(mt5_conn and mt5_conn.reconciliation_status == "OK"),
                order_type=prop_ot,
                direction=prop_dir,
                entry_price=re_resp.proposed_entry_price or 0.0,
                stop_loss=re_resp.proposed_stop_loss or 0.0,
                take_profit=re_resp.proposed_take_profit or 0.0,
                current_bid=latest_snapshot.current_bid if latest_snapshot else None,
                current_ask=latest_snapshot.current_ask if latest_snapshot else None,
                current_spread_points=spread,
                latest_candle_utc=latest_bar_ts,
                market_data_max_age_seconds=mode_config.setup_expiry_minutes * 60,
                balance=latest_snapshot.balance if latest_snapshot else 0.0,
                equity=latest_snapshot.equity if latest_snapshot else 0.0,
                margin_used=latest_snapshot.margin if latest_snapshot else 0.0,
                free_margin=latest_snapshot.free_margin if latest_snapshot else 0.0,
                open_positions_count=latest_snapshot.open_positions_count if latest_snapshot else 0,
                pending_orders_count=latest_snapshot.pending_orders_count if latest_snapshot else 1,
                daily_loss_pct=rm.daily_loss_pct,
                weekly_loss_pct=rm.weekly_loss_pct,
                drawdown_pct=rm.drawdown_pct,
                consecutive_losses=rm.consecutive_losses,
                broker_spec=BrokerSymbolSpec.from_dict(account.symbol_specs_json),
                risk_configured_by_user=bool(risk_setting and risk_setting.configured_by_user),
                require_stop_loss=risk_setting.require_stop_loss if risk_setting else True,
                min_risk_reward=risk_setting.min_risk_reward if risk_setting else mode_config.min_risk_reward,
                max_risk_per_trade_pct=risk_setting.max_risk_per_trade_pct if risk_setting else None,
                max_daily_loss_pct=risk_setting.max_daily_loss_pct if risk_setting else None,
                max_weekly_loss_pct=risk_setting.max_weekly_loss_pct if risk_setting else None,
                max_drawdown_pct=risk_setting.max_drawdown_pct if risk_setting else None,
                max_consecutive_losses=risk_setting.max_consecutive_losses if risk_setting else None,
                max_spread_points=risk_setting.max_spread_points if risk_setting else mode_config.max_spread_points,
                max_margin_usage_pct=risk_setting.max_margin_usage_pct if risk_setting else None,
                min_margin_level_pct=risk_setting.min_margin_level_pct if risk_setting else None,
                allow_overnight=risk_setting.allow_overnight if risk_setting else mode_config.allow_overnight,
                allow_weekend=risk_setting.allow_weekend if risk_setting else mode_config.allow_weekend,
                lot_configured_by_user=bool(lot_setting and lot_setting.configured_by_user),
                lot_mode=lot_setting.lot_mode if lot_setting else "MANUAL",
                manual_lot_size=lot_setting.manual_lot_size if lot_setting else None,
                auto_lot_basis=lot_setting.auto_lot_basis if lot_setting else "EQUITY",
                auto_risk_percent=lot_setting.auto_risk_percent if lot_setting else None,
                allow_market_execution=account.market_execution_enabled,
                live_market_execution_confirmed=account.live_market_execution_confirmed_at is not None,
                max_market_slippage_points=account.max_market_slippage_points,
                is_pending_modification=True,
                risk_mode=cycle.risk_mode_locked or (risk_setting.risk_mode if risk_setting else RiskOperatingMode.PROTECTED.value),
                parameter_states=dict(risk_setting.parameter_states_json or {}) if risk_setting else {},
                off_acknowledged=bool(risk_setting and risk_setting.off_acknowledged),
                now_utc=now,
            )
            rdec = risk_engine.evaluate(risk_ctx)
            risk_approved = rdec.approved and bool(rdec.lot_result and rdec.lot_result.calculated_lot)
            risk_rejections = list(rdec.rejection_reasons)

            if not risk_approved or not rdec.lot_result or not rdec.lot_result.calculated_lot:
                exec_status = "RISK_REJECTED"
                outcome_status = "RISK_REJECTED"
            elif re_resp.action == PendingActionEnum.MODIFY_PENDING:
                cmd = await trade_cycle_manager.create_idempotent_modify_pending_command(
                    db,
                    cycle=cycle,
                    order_type=pending.order_type,
                    volume=pending.volume,
                    entry_price=re_resp.proposed_entry_price or pending.price_open,
                    stop_loss=re_resp.proposed_stop_loss or pending.sl,
                    take_profit=re_resp.proposed_take_profit or pending.tp,
                    modification_seq=pending.modification_count + 1,
                    expiry_minutes=mode_config.pending_order_expiry_minutes,
                )
                exec_status = "MODIFY_QUEUED"
            else:
                # REPLACE_PENDING or EXECUTE_MARKET:
                # CRITICAL SAFETY RULE: NEVER place new order while old pending is still active!
                # Queue CANCEL_PENDING FIRST and store validated replacement intent on cycle.locked_params_json.
                locked = dict(cycle.locked_params_json or {})
                locked["pending_replacement"] = {
                    "correlation_id": corr_id,
                    "action": "PLACE_MARKET_ORDER" if re_resp.action == PendingActionEnum.EXECUTE_MARKET else "PLACE_PENDING_LIMIT",
                    "order_type": prop_ot,
                    "direction": prop_dir,
                    "volume": rdec.lot_result.calculated_lot,
                    "entry_price": re_resp.proposed_entry_price,
                    "stop_loss": re_resp.proposed_stop_loss,
                    "take_profit": re_resp.proposed_take_profit,
                    "expiry_minutes": mode_config.pending_order_expiry_minutes,
                    "reason": re_resp.reason,
                }
                cycle.locked_params_json = locked
                cmd = await trade_cycle_manager.create_idempotent_cancel_pending_command(
                    db, cycle=cycle, reason_tag=re_resp.action.value
                )
                exec_status = f"CANCEL_FIRST_FOR_{re_resp.action.value}"

    eval_row = PendingOrderEvaluation(
        correlation_id=corr_id,
        broker_account_id=account.id,
        trade_cycle_id=cycle.id,
        pending_order_id=pending.id,
        broker_ticket=pending.broker_ticket,
        symbol=pending.symbol,
        trigger_reason=trigger_reason,
        ai_action=re_resp.action.value,
        thesis_status=re_resp.thesis_status,
        confidence=re_resp.confidence,
        previous_entry=pending.price_open,
        previous_sl=pending.sl,
        previous_tp=pending.tp,
        proposed_entry=re_resp.proposed_entry_price,
        proposed_sl=re_resp.proposed_stop_loss,
        proposed_tp=re_resp.proposed_take_profit,
        reason=re_resp.reason,
        invalidation_reason=re_resp.invalidation_reason,
        risk_approved=risk_approved,
        risk_rejection_reasons_json=risk_rejections,
        execution_status=exec_status,
        ai_provider_slug=prov_slug,
        ai_model_id=model_id,
        market_context_json={"trigger": trigger_reason, "quote": market_ctx.get("quote")},
    )
    db.add(eval_row)
    await record_audit(
        db,
        event_type="PENDING_ORDER_REANALYZED",
        resource_type="pending_order",
        actor_type="SYSTEM",
        user_id=account.user_id,
        broker_account_id=account.id,
        resource_id=pending.id,
        details={
            "correlation_id": corr_id,
            "ticket": pending.broker_ticket,
            "ai_action": re_resp.action.value,
            "thesis_status": re_resp.thesis_status,
            "risk_approved": risk_approved,
            "execution_status": exec_status,
        },
    )
    await db.flush()
    return PendingReanalysisOutcome(
        status=outcome_status,
        correlation_id=corr_id,
        ai_called=True,
        reanalysis=re_resp,
        command=cmd,
        evaluation=eval_row,
        reason=re_resp.reason or f"Pending re-analysis completed: {re_resp.action.value} ({exec_status})",
    )
