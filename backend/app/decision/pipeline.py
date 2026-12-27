"""End-to-End 16-Step Trading Decision Pipeline (Strategy -> Lock -> AI -> Agreement -> Risk -> Limit Command)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.optimizer.service import ai_optimizer
from app.ai.providers.base import AIProviderAdapter
from app.ai.schemas import AIDecisionEnum, AIDecisionResponse
from app.lot.calculator import BrokerSymbolSpec
from app.market_data.validator import Candle
from app.models.entities import (
    AccountSnapshot,
    BrokerAccount,
    DetectedSetup,
    LotSetting,
    MT5Connection,
    RiskAssessment,
    RiskSetting,
    TradeCommand,
    TradeCycle,
)
from app.risk.engine import RiskDecision, RiskInputContext, risk_engine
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
    broker_spec = BrokerSymbolSpec.from_dict(account.symbol_specs_json)
    risk_ctx = RiskInputContext(
        environment=account.environment,
        auto_trading_enabled=account.auto_trading_enabled,
        live_trading_enabled=account.live_trading_enabled,
        live_risk_confirmed=account.live_risk_confirmed_at is not None,
        emergency_stop_active=account.emergency_stop_active,
        ea_online=bool(mt5_conn and mt5_conn.connection_status == "ONLINE"),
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
        max_spread_points=(
            min(risk_setting.max_spread_points, float(setup.diagnostics.get("effective_spread_limit", mode_config.max_spread_points)))
            if (risk_setting and risk_setting.max_spread_points is not None)
            else float(setup.diagnostics.get("effective_spread_limit", mode_config.max_spread_points))
        ),
        max_margin_usage_pct=risk_setting.max_margin_usage_pct if risk_setting else None,
        min_margin_level_pct=risk_setting.min_margin_level_pct if risk_setting else None,
        allow_overnight=risk_setting.allow_overnight if risk_setting else mode_config.allow_overnight,
        allow_weekend=risk_setting.allow_weekend if risk_setting else mode_config.allow_weekend,
        lot_configured_by_user=bool(lot_setting and lot_setting.configured_by_user),
        lot_mode=lot_setting.lot_mode if lot_setting else "MANUAL",
        manual_lot_size=lot_setting.manual_lot_size if lot_setting else None,
        auto_lot_basis=lot_setting.auto_lot_basis if lot_setting else "EQUITY",
        auto_risk_percent=lot_setting.auto_risk_percent if lot_setting else None,
        now_utc=now_utc or datetime.now(UTC),
    )

    risk_dec = risk_engine.evaluate(risk_ctx)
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
        )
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
