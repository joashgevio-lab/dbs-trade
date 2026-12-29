"""Phase 11 Verification Tests: DBS TRADE v2.1.0 — Dual-AI Institutional Trading Intelligence.

Covers:
1. Pure deterministic Consensus Engine truth table (BUY, SELL, CONFLICT, REJECT, WAIT, NO_TRADE, HOLD_ERROR, EXPIRED, low confidence).
2. Strict Blind-First Isolation proof (AI 2 Stage 1 sees exact same market snapshot and ZERO AI 1 output) + Short-Circuit savings.
3. Price Drift Guard (`check_price_drift`) + stale signal cancellation.
4. All 3 Dual-AI Execution Modes (`ANALYSIS_ONLY`, `MANUAL_APPROVAL` with Approve/Reject/Drift-Reject, `AUTOMATIC` -> Risk Engine + MT5 Queue).
5. Independent 2-Provider BYOK Configuration + Strict IDOR Ownership Rejection + Zero Secret Exposure.
6. Real Verified MT5 Deal P/L & Win Rate Scorecard Accuracy (`GET /ai/dual-mode/status` & `GET /ai/dual-mode/history`).
"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.providers.base import (
    AIProviderAdapter,
    ConnectionTestResult,
    NormalizedAICallResult,
    NormalizedModelInfo,
)
from app.ai.schemas import (
    DualAI1DirectionEnum,
    DualAI1Proposal,
    DualAI2BlindRead,
    DualAI2CritiqueVerdict,
)
from app.decision.dual_ai_engine import (
    check_price_drift,
    evaluate_dual_ai_consensus,
    run_dual_ai_pipeline,
)
from app.market_data.validator import Candle
from app.models.entities import (
    AccountSnapshot,
    BrokerAccount,
    Deal,
    LotSetting,
    MT5Connection,
    RiskSetting,
    TradeCommand,
)
from app.strategies.modes import default_mode_configs


class RecordingMockAdapter(AIProviderAdapter):
    """Deterministic mock AI adapter recording every system prompt and user payload."""

    provider_slug = "mock"
    default_base_url = "https://mock.local/v1"

    def __init__(self, slug: str, responses: list[NormalizedAICallResult | Exception], delay_sec: float = 0.0) -> None:
        super().__init__(api_key="test-key")
        self.provider_slug = slug
        self._responses = list(responses)
        self.delay_sec = delay_sec
        self.calls: list[dict[str, Any]] = []

    async def test_connection(self, timeout_seconds: int = 10) -> ConnectionTestResult:
        return ConnectionTestResult(ok=True, status="CONNECTED", latency_ms=10, message="OK")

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
        self.calls.append(
            {
                "model_id": model_id,
                "system_prompt": system_prompt,
                "user_payload_json": user_payload_json,
            }
        )
        if self.delay_sec > 0:
            await asyncio.sleep(self.delay_sec)
        item = self._responses.pop(0) if self._responses else NormalizedAICallResult(
            ok=False, provider_slug=self.provider_slug, model_id=model_id, error_code="EMPTY_MOCK"
        )
        if isinstance(item, Exception):
            raise item
        return item


def _sample_candles(base: float = 3600.0, count: int = 40, now: datetime | None = None) -> list[Candle]:
    t0 = (now or datetime.now(UTC)) - timedelta(minutes=5 * count)
    bars: list[Candle] = []
    price = base
    for i in range(count):
        o = round(price, 2)
        c = round(price + (0.45 if i % 3 != 0 else -0.2), 2)
        h = round(max(o, c) + 0.6, 2)
        low_px = round(min(o, c) - 0.5, 2)
        bars.append(
            Candle(
                time_utc=t0 + timedelta(minutes=5 * (i + 1)),
                open=o,
                high=h,
                low=low_px,
                close=c,
                tick_volume=120 + i * 5,
                spread_points=20.0,
                is_closed=True,
            )
        )
        price = c
    return bars


def _ok_result(slug: str, model: str, payload: dict[str, Any], tokens: int = 350) -> NormalizedAICallResult:
    return NormalizedAICallResult(
        ok=True,
        provider_slug=slug,
        model_id=model,
        parsed_json=payload,
        prompt_tokens=int(tokens * 0.7),
        completion_tokens=int(tokens * 0.3),
        total_tokens=tokens,
        estimated_cost_usd=0.0012,
        latency_ms=420,
    )


def _ai1_buy_json(symbol: str = "XAUUSD", order_type: str = "BUY_NOW", entry: float = 3610.0, sl: float = 3604.0, tp1: float = 3622.0, conf: float = 82.0) -> dict[str, Any]:
    return {
        "symbol": symbol,
        "timeframe": "M5",
        "direction": "BUY",
        "order_type": order_type,
        "entry_price": entry,
        "entry_zone_low": entry - 0.5,
        "entry_zone_high": entry + 0.5,
        "stop_loss": sl,
        "take_profit_1": tp1,
        "take_profit_2": tp1 + 6.0,
        "take_profit_3": tp1 + 12.0,
        "risk_reward": round(abs(tp1 - entry) / abs(entry - sl), 2),
        "confidence": conf,
        "market_bias": "BULLISH",
        "market_condition": "TRENDING",
        "analysis": {
            "smc": "AI1_SECRET_MARKER_BOS_BULLISH",
            "ict": "Discount FVG mitigated",
            "cisd": "Bullish CISD confirmed",
            "fvg": "Unmitigated M5 FVG below",
            "volatility": "Normal ATR expansion",
            "multi_timeframe": "H1+M15+M5 aligned bullish",
            "invalidation": f"M5 close below {sl}",
        },
        "technical_reason": "AI1_UNIQUE_RATIONALE_TOKEN_991: Clean M5 BOS + OB retest",
        "invalidation": f"Break below {sl}",
        "signal_ttl_seconds": 300,
    }


def _ai2_blind_json(symbol: str = "XAUUSD", bias: str = "BULLISH", tradable: bool = True, conf: float = 80.0) -> dict[str, Any]:
    return {
        "symbol": symbol,
        "timeframe": "M5",
        "independent_bias": bias,
        "tradable": tradable,
        "confidence": conf,
        "structure_summary": f"Independent read: {bias} structure with clean swing alignment.",
        "key_levels": ["3604.0 OB", "3622.0 Liquidity High"],
        "trap_or_reversal_risk": "Low sweep trap risk unless 3604 breaks.",
        "recommended_stance": "LOOK_FOR_BUY" if bias == "BULLISH" else ("LOOK_FOR_SELL" if bias == "BEARISH" else "WAIT"),
    }


def _ai2_critique_json(verdict: str = "APPROVE", agreed: bool = True, valid_levels: bool = True, conf: float = 79.0) -> dict[str, Any]:
    return {
        "verdict": verdict,
        "direction_agreed": agreed,
        "confidence": conf,
        "entry_sl_tp_valid": valid_levels,
        "critique": f"Adversarial validation result: {verdict}.",
        "differences": ["AI 2 expects minor pullback before expansion"],
        "risk_flags": [],
    }


def test_consensus_engine_pure_truth_table() -> None:
    """Verify every branch of deterministic fail-closed evaluate_dual_ai_consensus."""
    now = datetime.now(UTC)
    valid_future = now + timedelta(minutes=5)

    ai1_buy = DualAI1Proposal.model_validate(_ai1_buy_json())
    ai1_sell = DualAI1Proposal.model_validate(
        {
            **_ai1_buy_json(order_type="SELL_NOW", entry=3610.0, sl=3616.0, tp1=3598.0),
            "direction": "SELL",
            "take_profit_2": 3592.0,
            "take_profit_3": 3586.0,
            "market_bias": "BEARISH",
        }
    )
    ai1_no_trade = DualAI1Proposal(
        symbol="XAUUSD",
        direction=DualAI1DirectionEnum.NO_TRADE,
        order_type="NONE",
        confidence=40.0,
        technical_reason="Choppy range",
    )
    blind_bull = DualAI2BlindRead.model_validate(_ai2_blind_json(bias="BULLISH"))
    blind_bear = DualAI2BlindRead.model_validate(_ai2_blind_json(bias="BEARISH"))
    blind_danger = DualAI2BlindRead.model_validate(_ai2_blind_json(bias="DANGEROUS", tradable=False))
    crit_approve = DualAI2CritiqueVerdict.model_validate(_ai2_critique_json("APPROVE", True, True, 78.0))
    crit_reject = DualAI2CritiqueVerdict.model_validate(_ai2_critique_json("REJECT", True, False, 75.0))
    crit_wait = DualAI2CritiqueVerdict.model_validate(_ai2_critique_json("WAIT", True, True, 70.0))
    crit_conflict = DualAI2CritiqueVerdict.model_validate(_ai2_critique_json("CONFLICT", False, False, 80.0))
    crit_low_conf = DualAI2CritiqueVerdict.model_validate(_ai2_critique_json("APPROVE", True, True, 52.0))

    # 1. BUY + APPROVE -> CONSENSUS_BUY
    res = evaluate_dual_ai_consensus(
        symbol="XAUUSD", ai1_status="OK", ai1=ai1_buy, ai2_status="OK",
        ai2_blind=blind_bull, ai2_critique=crit_approve, min_confidence=65.0,
        signal_valid_until=valid_future, now_utc=now,
    )
    assert res.status == "CONSENSUS_BUY" and res.direction == "BUY"

    # 2. SELL + APPROVE -> CONSENSUS_SELL
    res = evaluate_dual_ai_consensus(
        symbol="XAUUSD", ai1_status="OK", ai1=ai1_sell, ai2_status="OK",
        ai2_blind=blind_bear, ai2_critique=crit_approve, min_confidence=65.0,
        signal_valid_until=valid_future, now_utc=now,
    )
    assert res.status == "CONSENSUS_SELL" and res.direction == "SELL"

    # 3. Opposite direction (Blind BEARISH vs AI1 BUY) -> CONFLICT
    res = evaluate_dual_ai_consensus(
        symbol="XAUUSD", ai1_status="OK", ai1=ai1_buy, ai2_status="SHORT_CIRCUITED",
        ai2_blind=blind_bear, ai2_critique=None, min_confidence=65.0,
        signal_valid_until=valid_future, now_utc=now,
    )
    assert res.status == "CONFLICT" and res.direction == "NONE"

    # 4. AI 2 Blind DANGEROUS -> REJECTED
    res = evaluate_dual_ai_consensus(
        symbol="XAUUSD", ai1_status="OK", ai1=ai1_buy, ai2_status="SHORT_CIRCUITED",
        ai2_blind=blind_danger, ai2_critique=None, min_confidence=65.0,
        signal_valid_until=valid_future, now_utc=now,
    )
    assert res.status == "REJECTED" and res.direction == "NONE"

    # 5. Stage 2 REJECT / WAIT / CONFLICT
    assert evaluate_dual_ai_consensus(
        symbol="XAUUSD", ai1_status="OK", ai1=ai1_buy, ai2_status="OK",
        ai2_blind=blind_bull, ai2_critique=crit_reject, min_confidence=65.0,
        signal_valid_until=valid_future, now_utc=now,
    ).status == "REJECTED"
    assert evaluate_dual_ai_consensus(
        symbol="XAUUSD", ai1_status="OK", ai1=ai1_buy, ai2_status="OK",
        ai2_blind=blind_bull, ai2_critique=crit_wait, min_confidence=65.0,
        signal_valid_until=valid_future, now_utc=now,
    ).status == "WAIT"
    assert evaluate_dual_ai_consensus(
        symbol="XAUUSD", ai1_status="OK", ai1=ai1_buy, ai2_status="OK",
        ai2_blind=blind_bull, ai2_critique=crit_conflict, min_confidence=65.0,
        signal_valid_until=valid_future, now_utc=now,
    ).status == "CONFLICT"

    # 6. AI 2 low confidence MUST NOT average away -> WAIT (NO TRADE)
    assert evaluate_dual_ai_consensus(
        symbol="XAUUSD", ai1_status="OK", ai1=ai1_buy, ai2_status="OK",
        ai2_blind=blind_bull, ai2_critique=crit_low_conf, min_confidence=65.0,
        signal_valid_until=valid_future, now_utc=now,
    ).status == "WAIT"

    # 7. AI 1 NO_TRADE -> NO_TRADE
    assert evaluate_dual_ai_consensus(
        symbol="XAUUSD", ai1_status="OK", ai1=ai1_no_trade, ai2_status="SHORT_CIRCUITED",
        ai2_blind=blind_bull, ai2_critique=None, min_confidence=65.0,
        signal_valid_until=valid_future, now_utc=now,
    ).status == "NO_TRADE"

    # 8. Fail-closed on timeout / error on either AI -> HOLD_ERROR (NEVER approval!)
    assert evaluate_dual_ai_consensus(
        symbol="XAUUSD", ai1_status="TIMEOUT", ai1=None, ai2_status="OK",
        ai2_blind=blind_bull, ai2_critique=None, min_confidence=65.0,
        signal_valid_until=valid_future, now_utc=now,
    ).status == "HOLD_ERROR"
    assert evaluate_dual_ai_consensus(
        symbol="XAUUSD", ai1_status="OK", ai1=ai1_buy, ai2_status="TIMEOUT",
        ai2_blind=None, ai2_critique=None, min_confidence=65.0,
        signal_valid_until=valid_future, now_utc=now,
    ).status == "HOLD_ERROR"

    # 9. Expired signal -> EXPIRED
    assert evaluate_dual_ai_consensus(
        symbol="XAUUSD", ai1_status="OK", ai1=ai1_buy, ai2_status="OK",
        ai2_blind=blind_bull, ai2_critique=crit_approve, min_confidence=65.0,
        signal_valid_until=now - timedelta(seconds=1), now_utc=now,
    ).status == "EXPIRED"


def test_price_drift_guard() -> None:
    drifted, pts, _ = check_price_drift(
        direction="BUY", order_type="BUY_NOW", reference_entry=3610.0,
        snapshot_bid=3609.8, snapshot_ask=3610.0, live_bid=3612.2, live_ask=3612.4,
        stop_loss=3604.0, take_profit_1=3622.0, max_drift_points=150.0, point_size=0.01,
    )
    assert drifted is True
    assert pts == pytest.approx(240.0, abs=0.5)

    ok_drifted, ok_pts, _ = check_price_drift(
        direction="BUY", order_type="BUY_NOW", reference_entry=3610.0,
        snapshot_bid=3609.8, snapshot_ask=3610.0, live_bid=3610.1, live_ask=3610.3,
        stop_loss=3604.0, take_profit_1=3622.0, max_drift_points=150.0, point_size=0.01,
    )
    assert ok_drifted is False
    assert ok_pts == pytest.approx(30.0, abs=0.5)


async def _register_and_setup_account(client: AsyncClient, email: str) -> tuple[dict[str, str], str]:
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPassword!210", "full_name": "DualAI Trader", "timezone": "UTC"},
    )
    assert reg.status_code == 201, reg.text
    tok = (
        await client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "StrongPassword!210", "device_identifier": f"dev-{email}", "platform": "WEB"},
        )
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {tok}"}
    acct_id = (await client.get("/api/v1/accounts", headers=headers)).json()[0]["id"]
    return headers, acct_id


async def _prepare_online_account(db: AsyncSession, account_id: str, *, exec_mode: str = "ANALYSIS_ONLY") -> tuple[BrokerAccount, MT5Connection, AccountSnapshot, RiskSetting, LotSetting]:
    acct = await db.get(BrokerAccount, account_id)
    assert acct is not None
    acct.ai_enabled = True
    acct.ai_operating_mode = "DUAL_AI"
    acct.dual_ai_execution_mode = exec_mode
    acct.market_execution_enabled = True
    acct.auto_trading_enabled = True
    acct.dual_ai_min_confidence = 65.0
    acct.dual_ai_max_price_drift_points = 150.0
    acct.dual_ai_auto_reanalysis = False
    acct.symbol_specs_json = {
        "symbol": "XAUUSD",
        "digits": 2,
        "point": 0.01,
        "tick_size": 0.01,
        "tick_value": 1.0,
        "contract_size": 100.0,
        "volume_min": 0.01,
        "volume_max": 50.0,
        "volume_step": 0.01,
        "stops_level_points": 10,
        "freeze_level_points": 0,
    }

    mt5 = (await db.execute(select(MT5Connection).where(MT5Connection.broker_account_id == acct.id))).scalar_one_or_none()
    if mt5 is None:
        mt5 = MT5Connection(
            broker_account_id=acct.id,
            ea_client_id=f"ea_{acct.id[:12]}",
            ea_secret_encrypted="enc",
            ea_secret_prefix="pref",
            ea_version="2.0.4",
            connection_status="ONLINE",
            mt5_trade_allowed=True,
            reconciliation_status="OK",
            last_heartbeat_at=datetime.now(UTC),
        )
        db.add(mt5)
    else:
        mt5.connection_status = "ONLINE"
        mt5.reconciliation_status = "OK"

    snap = AccountSnapshot(
        broker_account_id=acct.id,
        balance=10000.0,
        equity=10000.0,
        margin=0.0,
        free_margin=10000.0,
        margin_level=10000.0,
        floating_pl=0.0,
        open_positions_count=0,
        pending_orders_count=0,
        current_spread_points=20.0,
        current_bid=3609.80,
        current_ask=3610.00,
    )
    db.add(snap)

    risk = (await db.execute(select(RiskSetting).where(RiskSetting.broker_account_id == acct.id))).scalar_one()
    risk.configured_by_user = True
    risk.risk_mode = "BALANCED"
    risk.require_stop_loss = True
    risk.min_risk_reward = 1.5
    risk.max_risk_per_trade_pct = 2.0
    risk.max_daily_loss_pct = 5.0
    risk.max_weekly_loss_pct = 10.0
    risk.max_drawdown_pct = 15.0
    risk.max_consecutive_losses = 5
    risk.max_spread_points = 50.0
    risk.max_margin_usage_pct = 50.0
    risk.min_margin_level_pct = 200.0
    risk.allow_overnight = True
    risk.allow_weekend = True

    lot = (await db.execute(select(LotSetting).where(LotSetting.broker_account_id == acct.id))).scalar_one()
    lot.configured_by_user = True
    lot.lot_mode = "MANUAL"
    lot.manual_lot_size = 0.05

    await db.commit()
    await db.refresh(acct)
    return acct, mt5, snap, risk, lot


@pytest.mark.asyncio
async def test_dual_ai_blind_isolation_short_circuit_and_execution_modes(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    headers, acct_id = await _register_and_setup_account(client, "dualai_modes@dbstrade.com")
    acct, mt5, snap, risk, lot = await _prepare_online_account(db_session, acct_id, exec_mode="ANALYSIS_ONLY")
    now = datetime.now(UTC)
    bars = _sample_candles(3600.0, 40, now=now)
    candles = {"H4": bars, "H1": bars, "M30": bars, "M15": bars, "M5": bars, "M1": bars}
    mode_cfg = default_mode_configs()["INTRADAY"]

    # 1. BLIND ISOLATION PROOF + ANALYSIS_ONLY (no MT5 TradeCommand created!)
    ad1 = RecordingMockAdapter("deepseek", [_ok_result("deepseek", "deepseek-v4.1-flash", _ai1_buy_json())])
    ad2 = RecordingMockAdapter(
        "gemini",
        [
            _ok_result("gemini", "gemini-2.5-pro", _ai2_blind_json(bias="BULLISH")),
            _ok_result("gemini", "gemini-2.5-pro", _ai2_critique_json("APPROVE", True, True, 81.0)),
        ],
    )
    out = await run_dual_ai_pipeline(
        db_session, account=acct, mt5_conn=mt5, latest_snapshot=snap, risk_setting=risk, lot_setting=lot,
        mode_config=mode_cfg, candles_by_tf=candles, adapter1_override=ad1, adapter2_override=ad2, now_utc=now,
    )
    await db_session.commit()

    assert out.status == "CONSENSUS_BUY"
    assert out.command is None
    assert out.run is not None
    assert out.run.execution_status == "ANALYSIS_ONLY"
    assert out.run.ai2_stage2_called is True
    # STRICT BLIND ISOLATION + ANTI-PROMPT-INJECTION PROOF (AI-006 + SEC-016):
    assert len(ad1.calls) == 1
    assert len(ad2.calls) == 2
    p1_dict = json.loads(ad1.calls[0]["user_payload_json"])
    p2_blind_dict = json.loads(ad2.calls[0]["user_payload_json"])
    assert "scanner_hint" not in p2_blind_dict  # AI-006: AI 2 blind receives raw market data without scanner anchoring
    p1_without_hint = {k: v for k, v in p1_dict.items() if k != "scanner_hint"}
    assert p2_blind_dict == p1_without_hint
    assert "AI1_SECRET_MARKER_BOS_BULLISH" not in ad2.calls[0]["user_payload_json"]
    assert "AI1_UNIQUE_RATIONALE_TOKEN_991" not in ad2.calls[0]["user_payload_json"]
    # SEC-016: Stage 2 receives strictly structured numeric proposal (free-text rationale stripped against prompt injection!)
    p2_stage2 = json.loads(ad2.calls[1]["user_payload_json"])
    assert p2_stage2["ai1_proposed_signal"]["direction"] == "BUY"
    assert p2_stage2["ai1_proposed_signal"]["entry_price"] == 3610.0
    assert "AI1_UNIQUE_RATIONALE_TOKEN_991" not in ad2.calls[1]["user_payload_json"]

    # 2. SHORT-CIRCUIT PROOF: AI 2 Blind reads BEARISH against AI 1 BUY -> CONFLICT, Stage 2 SKIPPED!
    ad1_sc = RecordingMockAdapter("deepseek", [_ok_result("deepseek", "deepseek-v4.1-flash", _ai1_buy_json())])
    ad2_sc = RecordingMockAdapter("gemini", [_ok_result("gemini", "gemini-2.5-pro", _ai2_blind_json(bias="BEARISH"))])
    out_sc = await run_dual_ai_pipeline(
        db_session, account=acct, mt5_conn=mt5, latest_snapshot=snap, risk_setting=risk, lot_setting=lot,
        mode_config=mode_cfg, candles_by_tf=candles, adapter1_override=ad1_sc, adapter2_override=ad2_sc, now_utc=now,
    )
    await db_session.commit()
    assert out_sc.status == "CONFLICT"
    assert out_sc.run is not None and out_sc.run.ai2_stage2_called is False
    assert len(ad2_sc.calls) == 1  # Stage 2 never called!

    # 3. MANUAL_APPROVAL MODE -> AWAITING_USER -> Visible on Dashboard -> User Approves -> MT5 Command Queued!
    acct.dual_ai_execution_mode = "MANUAL_APPROVAL"
    await db_session.commit()

    ad1_man = RecordingMockAdapter("deepseek", [_ok_result("deepseek", "deepseek-v4.1-flash", _ai1_buy_json())])
    ad2_man = RecordingMockAdapter(
        "gemini",
        [
            _ok_result("gemini", "gemini-2.5-pro", _ai2_blind_json(bias="BULLISH")),
            _ok_result("gemini", "gemini-2.5-pro", _ai2_critique_json("APPROVE", True, True, 85.0)),
        ],
    )
    out_man = await run_dual_ai_pipeline(
        db_session, account=acct, mt5_conn=mt5, latest_snapshot=snap, risk_setting=risk, lot_setting=lot,
        mode_config=mode_cfg, candles_by_tf=candles, adapter1_override=ad1_man, adapter2_override=ad2_man, now_utc=now,
    )
    await db_session.commit()
    assert out_man.status == "AWAITING_USER_APPROVAL"
    assert out_man.run is not None
    run_id = out_man.run.id

    dash = (await client.get("/api/v1/dashboard", headers=headers)).json()
    assert dash["dual_ai"]["enabled"] is True
    assert dash["dual_ai"]["pending_approval_run_id"] == run_id

    # Approve via REST API -> queues MT5 TradeCommand cleanly!
    appr = await client.post(f"/api/v1/ai/dual-mode/runs/{run_id}/approve", headers=headers)
    assert appr.status_code == 200, appr.text
    appr_body = appr.json()
    assert appr_body["status"] == "QUEUED_MT5"
    assert appr_body["command_id"] is not None

    # Record verified MT5 closed Deal linked to this trade_cycle_id and verify Scorecard + History!
    await db_session.refresh(out_man.run)
    assert out_man.run.trade_cycle_id is not None
    db_session.add(
        Deal(
            trade_cycle_id=out_man.run.trade_cycle_id,
            broker_account_id=acct.id,
            broker_deal_ticket=99887766,
            symbol="XAUUSD",
            entry_type="OUT",
            direction="BUY",
            volume=0.05,
            price=3618.50,
            commission=-1.50,
            swap=0.0,
            profit=42.50,
            fee=0.0,
            deal_time_utc=datetime.now(UTC),
        )
    )
    await db_session.commit()

    st = (await client.get("/api/v1/ai/dual-mode/status", headers=headers)).json()
    assert st["scorecard"]["total_runs"] == 3
    assert st["scorecard"]["consensus_approved"] == 2
    assert st["scorecard"]["conflict_count"] == 1
    assert st["scorecard"]["verified_closed_trades"] == 1
    assert st["scorecard"]["verified_win_rate_pct"] == 100.0
    assert st["scorecard"]["verified_net_pnl_usd"] == 41.0

    hist = (await client.get("/api/v1/ai/dual-mode/history?limit=10", headers=headers)).json()
    assert len(hist) == 3
    approved_item = next(h for h in hist if h["id"] == run_id)
    assert approved_item["metrics"]["realized_pnl_usd"] == 41.0


@pytest.mark.asyncio
async def test_dual_ai_price_drift_rejects_manual_approval_and_idor_blocked(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    headers1, acct1_id = await _register_and_setup_account(client, "dual_owner@dbstrade.com")
    headers2, _acct2_id = await _register_and_setup_account(client, "dual_attacker@dbstrade.com")

    # Save 2 DIFFERENT provider BYOK keys for User 1 (DeepSeek + Gemini)
    c1 = await client.post(
        "/api/v1/ai/credentials",
        headers=headers1,
        json={"provider_slug": "deepseek", "label": "AI1 DeepSeek", "api_key": "sk-deepseek-secret-11111111"},
    )
    c2 = await client.post(
        "/api/v1/ai/credentials",
        headers=headers1,
        json={"provider_slug": "gemini", "label": "AI2 Gemini", "api_key": "AIzaSy-gemini-secret-22222222"},
    )
    assert c1.status_code == 201 and c2.status_code == 201
    cid1, cid2 = c1.json()["id"], c2.json()["id"]

    # Configure Dual-AI with 2 different providers & verify zero secret leak
    cfg_res = await client.put(
        "/api/v1/ai/dual-mode/config",
        headers=headers1,
        json={
            "ai_enabled": True,
            "activate_dual_ai_mode": True,
            "execution_mode": "MANUAL_APPROVAL",
            "market_execution_enabled": True,
            "scanner_prefilter": False,
            "auto_reanalysis": True,
            "timeout_sec": 45,
            "max_retries": 1,
            "signal_ttl_sec": 300,
            "min_confidence": 65.0,
            "max_price_drift_points": 100.0,
            "ai1_credential_id": cid1,
            "ai1_model_id": "deepseek-chat",
            "ai2_credential_id": cid2,
            "ai2_model_id": "gemini-2.5-pro",
        },
    )
    assert cfg_res.status_code == 200, cfg_res.text
    cfg_body = cfg_res.json()
    assert cfg_body["config"]["same_model_warning"] is False
    assert cfg_body["config"]["ai1"]["provider_slug"] == "deepseek"
    assert cfg_body["config"]["ai2"]["provider_slug"] == "gemini"
    assert "sk-deepseek-secret-11111111" not in cfg_res.text
    assert "AIzaSy-gemini-secret-22222222" not in cfg_res.text

    # IDOR Security Check: User 2 MUST NOT bind User 1's credentials!
    idor_cfg = await client.put(
        "/api/v1/ai/dual-mode/config",
        headers=headers2,
        json={
            "ai_enabled": True,
            "activate_dual_ai_mode": True,
            "execution_mode": "ANALYSIS_ONLY",
            "ai1_credential_id": cid1,
            "ai1_model_id": "deepseek-chat",
        },
    )
    assert idor_cfg.status_code == 404

    # Prepare account + create pending manual approval run, then drift live MT5 quote by +350 pts!
    acct, mt5, snap, risk, lot = await _prepare_online_account(db_session, acct1_id, exec_mode="MANUAL_APPROVAL")
    acct.dual_ai_max_price_drift_points = 100.0
    await db_session.commit()

    now = datetime.now(UTC)
    bars = _sample_candles(3600.0, 40, now=now)
    candles = {"H4": bars, "H1": bars, "M30": bars, "M15": bars, "M5": bars, "M1": bars}
    ad1 = RecordingMockAdapter("deepseek", [_ok_result("deepseek", "deepseek-chat", _ai1_buy_json())])
    ad2 = RecordingMockAdapter(
        "gemini",
        [
            _ok_result("gemini", "gemini-2.5-pro", _ai2_blind_json(bias="BULLISH")),
            _ok_result("gemini", "gemini-2.5-pro", _ai2_critique_json("APPROVE", True, True, 80.0)),
        ],
    )
    out = await run_dual_ai_pipeline(
        db_session, account=acct, mt5_conn=mt5, latest_snapshot=snap, risk_setting=risk, lot_setting=lot,
        mode_config=default_mode_configs()["INTRADAY"], candles_by_tf=candles,
        adapter1_override=ad1, adapter2_override=ad2, now_utc=now,
    )
    await db_session.commit()
    assert out.run is not None
    run_id = out.run.id

    # IDOR Check: User 2 MUST NOT approve or reject User 1's run!
    assert (await client.post(f"/api/v1/ai/dual-mode/runs/{run_id}/approve", headers=headers2)).status_code == 404
    assert (await client.post(f"/api/v1/ai/dual-mode/runs/{run_id}/reject", headers=headers2)).status_code == 404

    # Insert newer snapshot with +3.50 (+350 pts) price drift before user clicks Approve!
    db_session.add(
        AccountSnapshot(
            broker_account_id=acct.id,
            balance=10000.0,
            equity=10000.0,
            margin=0.0,
            free_margin=10000.0,
            margin_level=10000.0,
            floating_pl=0.0,
            open_positions_count=0,
            pending_orders_count=0,
            current_spread_points=20.0,
            current_bid=3613.30,
            current_ask=3613.50,
            created_at=datetime.now(UTC) + timedelta(seconds=5),
        )
    )
    await db_session.commit()

    drift_appr = await client.post(f"/api/v1/ai/dual-mode/runs/{run_id}/approve", headers=headers1)
    assert drift_appr.status_code == 200, drift_appr.text
    drift_body = drift_appr.json()
    assert drift_body["status"] == "PRICE_DRIFT_CANCELLED"
    assert drift_body["command_id"] is None
    assert drift_body["reanalysis_recommended"] is True
    # Confirm ZERO MT5 command queued for drifted run
    cmds = (await db_session.execute(select(TradeCommand).where(TradeCommand.setup_id == out.correlation_id))).scalars().all()
    assert len(cmds) == 0


@pytest.mark.asyncio
async def test_dual_ai_automatic_mode_dispatches_and_timeout_fails_closed(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    _, acct_id = await _register_and_setup_account(client, "dual_auto@dbstrade.com")
    acct, mt5, snap, risk, lot = await _prepare_online_account(db_session, acct_id, exec_mode="AUTOMATIC")
    now = datetime.now(UTC)
    bars = _sample_candles(3600.0, 40, now=now)
    candles = {"H4": bars, "H1": bars, "M30": bars, "M15": bars, "M5": bars, "M1": bars}
    mode_cfg = default_mode_configs()["INTRADAY"]

    # 1. Timeout on AI 2 MUST fail closed to HOLD_ERROR and NEVER queue an order!
    ad1_ok = RecordingMockAdapter("deepseek", [_ok_result("deepseek", "deepseek-v4.1-flash", _ai1_buy_json())])
    ad2_timeout = RecordingMockAdapter("gemini", [TimeoutError("simulated timeout"), TimeoutError("retry timeout")])
    acct.dual_ai_max_retries = 1
    out_to = await run_dual_ai_pipeline(
        db_session, account=acct, mt5_conn=mt5, latest_snapshot=snap, risk_setting=risk, lot_setting=lot,
        mode_config=mode_cfg, candles_by_tf=candles, adapter1_override=ad1_ok, adapter2_override=ad2_timeout, now_utc=now,
    )
    await db_session.commit()
    assert out_to.status == "HOLD_ERROR"
    assert out_to.command is None
    assert out_to.run is not None and out_to.run.ai2_status == "TIMEOUT"

    # 2. Full Consensus in AUTOMATIC mode -> Risk Engine + Single Cycle Lock -> TradeCommand queued!
    ad1_auto = RecordingMockAdapter("deepseek", [_ok_result("deepseek", "deepseek-v4.1-flash", _ai1_buy_json())])
    ad2_auto = RecordingMockAdapter(
        "gemini",
        [
            _ok_result("gemini", "gemini-2.5-pro", _ai2_blind_json(bias="BULLISH")),
            _ok_result("gemini", "gemini-2.5-pro", _ai2_critique_json("APPROVE", True, True, 88.0)),
        ],
    )
    out_auto = await run_dual_ai_pipeline(
        db_session, account=acct, mt5_conn=mt5, latest_snapshot=snap, risk_setting=risk, lot_setting=lot,
        mode_config=mode_cfg, candles_by_tf=candles, adapter1_override=ad1_auto, adapter2_override=ad2_auto, now_utc=now,
    )
    await db_session.commit()
    assert out_auto.status == "COMMAND_CREATED"
    assert out_auto.command is not None
    assert out_auto.command.order_type == "BUY_NOW"
    assert out_auto.run is not None
    assert out_auto.run.execution_status == "QUEUED_MT5"
    assert out_auto.run.approval_status == "AUTO_DISPATCHED"
    assert out_auto.run.trade_command_id == out_auto.command.command_id
