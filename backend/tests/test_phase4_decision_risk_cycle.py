"""Phase 4 Automated Tests: Decision Pipeline, Risk Engine, Manual/Auto Lot, Single Active Trade Cycle Lock."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.optimizer.service import ai_optimizer
from app.ai.providers.base import (
    AIProviderAdapter,
    ConnectionTestResult,
    NormalizedAICallResult,
    NormalizedModelInfo,
)
from app.decision.pipeline import run_decision_pipeline
from app.lot.calculator import BrokerSymbolSpec, calculate_and_validate_lot
from app.models.entities import (
    AccountSnapshot,
    AIActiveConfig,
    BrokerAccount,
    LotSetting,
    MT5Connection,
    RiskSetting,
    User,
)
from app.strategies.modes import default_mode_configs
from app.trade_cycle.manager import CycleState, trade_cycle_manager
from tests.test_phase3_strategy_backtest import _make_bullish_smc_series

XAUUSD_BROKER_SPEC = {
    "symbol": "XAUUSD",
    "digits": 2,
    "point": 0.01,
    "tick_size": 0.01,
    "tick_value": 1.0,
    "contract_size": 100.0,
    "volume_min": 0.01,
    "volume_max": 50.0,
    "volume_step": 0.01,
    "leverage": 100,
    "stops_level_points": 20,
    "currency_conversion_rate": 1.0,
}


class CountingApproveAIAdapter(AIProviderAdapter):
    provider_slug = "openai"
    default_base_url = "https://mock.local/v1"

    def __init__(self, decision: str = "APPROVE", direction: str = "BUY") -> None:
        super().__init__(api_key="sk-test-counting-adapter-123456")
        self.decision = decision
        self.direction = direction
        self.calls = 0

    async def test_connection(self, timeout_seconds: int = 10) -> ConnectionTestResult:
        return ConnectionTestResult(True, "CONNECTED", 10, "ok")

    async def fetch_models(self, timeout_seconds: int = 15) -> tuple[list[NormalizedModelInfo], str]:
        return [], "DOCUMENTED_STATIC"

    async def evaluate_setup(
        self,
        *,
        model_id: str,
        system_prompt: str,
        user_payload_json: str,
        max_output_tokens: int = 350,
        timeout_seconds: int = 15,
    ) -> NormalizedAICallResult:
        import json

        self.calls += 1
        req = json.loads(user_payload_json)
        setup_id = req["setup_id"]
        if self.decision != "APPROVE":
            return NormalizedAICallResult(
                ok=True,
                provider_slug="openai",
                model_id=model_id,
                parsed_json={
                    "setup_id": setup_id,
                    "decision": self.decision,
                    "direction": "NONE",
                    "setup_valid": False,
                    "confidence_score": 30,
                    "entry_assessment": {"order_type": "NONE", "entry_price": None, "reason": "No edge"},
                    "stop_loss": {"price": None, "reason": ""},
                    "take_profit": {"price": None, "reason": ""},
                    "risk_reward": None,
                    "invalidation": [],
                    "warnings": [],
                    "reasoning_summary": "Declined",
                },
            )
        return NormalizedAICallResult(
            ok=True,
            provider_slug="openai",
            model_id=model_id,
            prompt_tokens=150,
            completion_tokens=90,
            total_tokens=240,
            parsed_json={
                "setup_id": setup_id,
                "decision": "APPROVE",
                "direction": self.direction,
                "setup_valid": True,
                "confidence_score": 82,
                "entry_assessment": {
                    "order_type": "BUY_LIMIT" if self.direction == "BUY" else "SELL_LIMIT",
                    "entry_price": req["entry"],
                    "reason": "Discount FVG retracement",
                },
                "stop_loss": {"price": req["sl"], "reason": "Below swept swing low"},
                "take_profit": {"price": req["tp"], "reason": "External BSL"},
                "risk_reward": req["rr"],
                "invalidation": ["Close below SL"],
                "warnings": [],
                "reasoning_summary": "Aligned bullish SMC/ICT/CISD/FVG setup.",
            },
        )


def test_manual_lot_rejects_invalid_step_without_silent_rounding():
    spec = BrokerSymbolSpec.from_dict(XAUUSD_BROKER_SPEC)
    # 0.015 violates volume_step 0.01 -> MUST BE REJECTED, NEVER silently rounded!
    res = calculate_and_validate_lot(
        lot_mode="MANUAL",
        manual_lot_size=0.015,
        auto_lot_basis="EQUITY",
        auto_risk_percent=None,
        balance=10_000.0,
        equity=10_000.0,
        free_margin=9_000.0,
        entry_price=2650.0,
        stop_loss=2645.0,
        broker_spec=spec,
    )
    assert res.valid is False
    assert res.calculated_lot is None
    assert any("MANUAL_LOT_INVALID_STEP" in r for r in res.rejection_reasons)

    # Valid manual lot 0.05 passes unchanged
    ok = calculate_and_validate_lot(
        lot_mode="MANUAL",
        manual_lot_size=0.05,
        auto_lot_basis="EQUITY",
        auto_risk_percent=None,
        balance=10_000.0,
        equity=10_000.0,
        free_margin=9_000.0,
        entry_price=2650.0,
        stop_loss=2645.0,
        broker_spec=spec,
    )
    assert ok.valid is True
    assert ok.calculated_lot == 0.05


def test_auto_lot_uses_actual_broker_symbol_specs():
    spec = BrokerSymbolSpec.from_dict(XAUUSD_BROKER_SPEC)
    # Equity = 10,000, risk = 1% = $100. Entry 2650, SL 2645 => $5 price dist = 500 ticks * $1 = $500 per 1.0 lot.
    # Exact lot = 100 / 500 = 0.20 lot.
    res = calculate_and_validate_lot(
        lot_mode="AUTO",
        manual_lot_size=None,
        auto_lot_basis="EQUITY",
        auto_risk_percent=1.0,
        balance=10_000.0,
        equity=10_000.0,
        free_margin=9_000.0,
        entry_price=2650.0,
        stop_loss=2645.0,
        broker_spec=spec,
    )
    assert res.valid is True
    assert res.calculated_lot == 0.20
    assert res.estimated_risk_amount == 100.0

    # Missing broker spec -> MUST FAIL
    missing = calculate_and_validate_lot(
        lot_mode="AUTO",
        manual_lot_size=None,
        auto_lot_basis="EQUITY",
        auto_risk_percent=1.0,
        balance=10_000.0,
        equity=10_000.0,
        free_margin=9_000.0,
        entry_price=2650.0,
        stop_loss=2645.0,
        broker_spec=None,
    )
    assert missing.valid is False
    assert "BROKER_SYMBOL_SPEC_MISSING" in missing.rejection_reasons


@pytest.mark.asyncio
async def test_single_active_trade_cycle_lock_blocks_ai_and_second_setup(db_session: AsyncSession):
    ai_optimizer.clear_cache()
    user = User(email="cycle@dbstrade.com", password_hash="hash", full_name="Cycle Tester")
    db_session.add(user)
    await db_session.flush()

    acct = BrokerAccount(
        user_id=user.id,
        label="XAU Demo",
        broker_name="DemoBroker",
        account_number="50001",
        server_name="Demo-01",
        environment="DEMO",
        active_symbol="XAUUSD",
        active_mode="INTRADAY",
        auto_trading_enabled=True,
        symbol_specs_json=XAUUSD_BROKER_SPEC,
    )
    db_session.add(acct)
    await db_session.flush()

    mt5 = MT5Connection(
        broker_account_id=acct.id,
        ea_client_id="ea_client_1",
        ea_secret_encrypted="enc",
        ea_secret_prefix="abc",
        connection_status="ONLINE",
        mt5_trade_allowed=True,
        reconciliation_status="OK",
        last_heartbeat_at=datetime.now(UTC),
    )
    db_session.add(mt5)
    db_session.add(AIActiveConfig(user_id=user.id, model_id="mock-model", cache_ttl_seconds=0))
    risk = RiskSetting(
        broker_account_id=acct.id,
        configured_by_user=True,
        require_stop_loss=True,
        min_risk_reward=1.5,
        max_risk_per_trade_pct=2.0,
        max_daily_loss_pct=5.0,
        max_weekly_loss_pct=10.0,
        max_drawdown_pct=15.0,
        max_consecutive_losses=3,
        max_spread_points=35.0,
        max_margin_usage_pct=50.0,
        min_margin_level_pct=200.0,
    )
    lot = LotSetting(
        broker_account_id=acct.id,
        lot_mode="MANUAL",
        manual_lot_size=0.05,
        configured_by_user=True,
    )
    candles = _make_bullish_smc_series()
    snap = AccountSnapshot(
        broker_account_id=acct.id,
        balance=10_000.0,
        equity=10_000.0,
        margin=0.0,
        free_margin=10_000.0,
        current_spread_points=15.0,
        current_bid=candles[-1].close,
        current_ask=candles[-1].close + 0.15,
    )
    db_session.add_all([risk, lot, snap])
    await db_session.commit()

    mode_cfg = default_mode_configs()["INTRADAY"]
    mode_cfg.score_threshold = 50.0
    adapter = CountingApproveAIAdapter("APPROVE", "BUY")

    # 1. First valid setup -> AI called once -> APPROVED -> BUY_LIMIT command created with exact manual lot 0.05
    outcome1 = await run_decision_pipeline(
        db_session,
        account=acct,
        mt5_conn=mt5,
        latest_snapshot=snap,
        risk_setting=risk,
        lot_setting=lot,
        mode_config=mode_cfg,
        entry_candles=candles,
        adapter_override=adapter,
        now_utc=candles[-1].time_utc + timedelta(seconds=30),
    )
    await db_session.commit()
    assert outcome1.status == "COMMAND_CREATED"
    assert outcome1.ai_called is True
    assert adapter.calls == 1
    assert outcome1.command is not None
    assert outcome1.command.order_type == "BUY_LIMIT"
    assert outcome1.command.volume == 0.05  # Exact user manual lot, untouched!
    assert outcome1.cycle is not None and outcome1.cycle.is_active_lock is True

    # Idempotency check: creating command again for same cycle returns SAME command
    same_cmd = await trade_cycle_manager.create_idempotent_pending_limit_command(
        db_session,
        cycle=outcome1.cycle,
        order_type="BUY_LIMIT",
        volume=0.05,
        entry_price=outcome1.command.entry_price or 2642.0,
        stop_loss=outcome1.command.stop_loss or 2635.0,
        take_profit=outcome1.command.take_profit or 2660.0,
        expiry_minutes=60,
    )
    assert same_cmd.command_id == outcome1.command.command_id

    # 2. While cycle is ORDER_PENDING, second pipeline run MUST be BLOCKED and AI MUST NOT BE CALLED!
    await trade_cycle_manager.transition(db_session, outcome1.cycle, CycleState.ORDER_PENDING, reason="EA_PLACED")
    await db_session.commit()

    outcome2 = await run_decision_pipeline(
        db_session,
        account=acct,
        mt5_conn=mt5,
        latest_snapshot=snap,
        risk_setting=risk,
        lot_setting=lot,
        mode_config=mode_cfg,
        entry_candles=candles,
        adapter_override=adapter,
        now_utc=candles[-1].time_utc + timedelta(seconds=45),
    )
    assert outcome2.status == "BLOCKED_LOCK"
    assert outcome2.ai_called is False
    assert adapter.calls == 1  # Still 1! AI was NEVER called while locked!

    # 3. Mode change queued during active cycle does NOT change locked cycle mode until MT5-verified close!
    acct.pending_next_mode = "SWING"
    await db_session.commit()
    assert outcome1.cycle.trading_mode_locked == "INTRADAY"
    assert acct.active_mode == "INTRADAY"

    # Attempting to close without broker_verified_closed=True MUST RAISE ValueError!
    await trade_cycle_manager.transition(db_session, outcome1.cycle, CycleState.POSITION_ACTIVE, reason="FILLED")
    with pytest.raises(ValueError, match="MT5 broker verification"):
        await trade_cycle_manager.transition(
            db_session, outcome1.cycle, CycleState.CLOSED, broker_verified_closed=False
        )

    # Verified close from MT5 releases lock AND applies queued SWING mode for the NEXT cycle!
    await trade_cycle_manager.transition(
        db_session, outcome1.cycle, CycleState.CLOSED, reason="MT5_VERIFIED_TP_HIT", broker_verified_closed=True
    )
    await db_session.commit()
    await db_session.refresh(acct)
    assert outcome1.cycle.is_active_lock is False
    assert acct.active_mode == "SWING"
    assert acct.pending_next_mode is None
