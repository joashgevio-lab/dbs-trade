"""Phase 8 Tests — DBS TRADE v2.0.2 FULL AI ANALYSIS MODE, Pending Order Auto Re-Analysis,
Separated Market Execution Safety, DEMO Validation Scenarios, and MQL5 v2.0.2 Audit.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select

import app.database.session as db_mod
from app.ai.providers.base import (
    AIProviderAdapter,
    ConnectionTestResult,
    NormalizedAICallResult,
    NormalizedModelInfo,
)
from app.decision.pipeline import run_full_ai_decision_pipeline, run_pending_order_reanalysis
from app.market_data.validator import Candle
from app.models.entities import (
    AIActiveConfig,
    BrokerAccount,
    LotSetting,
    MT5Connection,
    PendingOrder,
    PendingOrderEvaluation,
    Position,
    RiskSetting,
)
from app.strategies.modes import default_mode_configs


class StubFullAIAdapter(AIProviderAdapter):
    """Deterministic stub AI adapter for testing FULL AI ANALYSIS MODE & Pending Re-Analysis."""

    provider_slug = "openai"
    default_base_url = "https://api.openai.com/v1"

    def __init__(self, response_payload: dict[str, Any] | str) -> None:
        super().__init__(api_key="stub", base_url="https://api.openai.com/v1")
        self._payload = response_payload

    async def test_connection(self, timeout_seconds: int = 10) -> ConnectionTestResult:
        return ConnectionTestResult(ok=True, status="OK", latency_ms=5, message="stub")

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
        if isinstance(self._payload, str):
            try:
                parsed = json.loads(self._payload)
                return NormalizedAICallResult(
                    ok=True,
                    provider_slug=self.provider_slug,
                    model_id=model_id,
                    raw_text=self._payload,
                    parsed_json=parsed,
                    prompt_tokens=400,
                    completion_tokens=160,
                    total_tokens=560,
                    latency_ms=85,
                )
            except json.JSONDecodeError:
                return NormalizedAICallResult(
                    ok=False,
                    provider_slug=self.provider_slug,
                    model_id=model_id,
                    raw_text=self._payload,
                    parsed_json=None,
                    error_code="INVALID_JSON",
                    error_message="Malformed JSON from stub",
                    latency_ms=45,
                )
        return NormalizedAICallResult(
            ok=True,
            provider_slug=self.provider_slug,
            model_id=model_id,
            raw_text=json.dumps(self._payload),
            parsed_json=self._payload,
            prompt_tokens=400,
            completion_tokens=160,
            total_tokens=560,
            latency_ms=85,
        )


def _signed_headers(client_id: str, secret: str, method: str, path: str, body: bytes) -> dict[str, str]:
    ts = str(int(time.time()))
    nonce = uuid.uuid4().hex
    body_hash = hashlib.sha256(body).hexdigest()
    canonical = f"{method.upper()}\n{path}\n{ts}\n{nonce}\n{body_hash}"
    sig = hmac.new(secret.encode("utf-8"), canonical.encode("utf-8"), hashlib.sha256).hexdigest()
    return {
        "Content-Type": "application/json",
        "X-DBS-Client-Id": client_id,
        "X-DBS-Timestamp": ts,
        "X-DBS-Nonce": nonce,
        "X-DBS-Signature": sig,
    }


def _make_closed_candles(count: int = 30, base_price: float = 2645.0, step_minutes: int = 5) -> list[Candle]:
    now = datetime.now(UTC).replace(second=0, microsecond=0)
    candles: list[Candle] = []
    price = base_price
    for i in range(count):
        t = now - timedelta(minutes=step_minutes * (count - i))
        o = price
        c = price + (0.45 if i % 3 != 0 else -0.20)
        h = max(o, c) + 0.35
        lo = min(o, c) - 0.30
        candles.append(
            Candle(
                time_utc=t,
                open=round(o, 2),
                high=round(h, 2),
                low=round(lo, 2),
                close=round(c, 2),
                tick_volume=450 + i * 5,
                spread_points=12.0,
                is_closed=True,
            )
        )
        price = c
    return candles


async def _bootstrap_demo_env(
    client: AsyncClient,
    *,
    environment: str = "DEMO",
    enable_full_ai: bool = True,
    enable_market_exec: bool = False,
) -> tuple[dict[str, str], str, str, str]:
    email = f"fullai_{uuid.uuid4().hex[:8]}@example.com"
    pwd = "StrongPassword123!"
    r_reg = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": pwd, "full_name": "Full AI Tester", "timezone": "UTC"},
    )
    assert r_reg.status_code == 201
    r_login = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": pwd, "device_identifier": "test-v202", "platform": "WEB"},
    )
    assert r_login.status_code == 200
    headers = {"Authorization": f"Bearer {r_login.json()['access_token']}"}

    r_acct = await client.post(
        "/api/v1/accounts",
        headers=headers,
        json={
            "label": f"XAU {environment} v2.0.2",
            "broker_name": "Exness",
            "account_number": f"88{uuid.uuid4().hex[:6]}",
            "server_name": "Exness-MT5Trial",
            "environment": environment,
            "currency": "USD",
            "active_symbol": "XAUUSD",
        },
    )
    assert r_acct.status_code == 201
    account_id = r_acct.json()["id"]

    # Configure Risk & Lot settings
    r_risk = await client.put(
        "/api/v1/risk/settings",
        headers=headers,
        json={
            "account_id": account_id,
            "require_stop_loss": True,
            "min_risk_reward": 2.0,
            "max_risk_per_trade_pct": 2.0,
            "max_daily_loss_pct": 5.0,
            "max_weekly_loss_pct": 10.0,
            "max_drawdown_pct": 15.0,
            "max_consecutive_losses": 4,
            "max_spread_points": 35.0,
            "max_slippage_points": 25.0,
            "max_margin_usage_pct": 50.0,
            "min_margin_level_pct": 200.0,
            "max_holding_minutes": 240,
            "allow_overnight": True,
            "allow_weekend": True,
            "news_filter_enabled": False,
            "emergency_close_positions_policy": "MANUAL_CONFIRM",
            "confirm_risk_parameters": True,
        },
    )
    assert r_risk.status_code == 200

    r_lot = await client.put(
        "/api/v1/lot/settings",
        headers=headers,
        json={
            "account_id": account_id,
            "lot_mode": "MANUAL",
            "manual_lot_size": 0.05,
            "auto_lot_basis": "EQUITY",
            "confirm_lot_parameters": True,
        },
    )
    assert r_lot.status_code == 200

    # Connect MT5 EA, sync symbol specs, heartbeat, and OK reconciliation
    r_ea = await client.post("/api/v1/mt5/connect", headers=headers, json={"account_id": account_id})
    assert r_ea.status_code == 200
    ea_id = r_ea.json()["ea_client_id"]
    ea_secret = r_ea.json()["ea_client_secret_once"]

    spec_path = "/api/v1/mt5/ea/symbol-specs"
    spec_body = json.dumps(
        {
            "symbol": "XAUUSD",
            "digits": 2,
            "point": 0.01,
            "tick_size": 0.01,
            "tick_value": 1.0,
            "contract_size": 100.0,
            "volume_min": 0.01,
            "volume_max": 50.0,
            "volume_step": 0.01,
            "leverage": 500,
            "stops_level_points": 20,
            "currency_conversion_rate": 1.0,
        }
    ).encode()
    r_spec = await client.post(spec_path, content=spec_body, headers=_signed_headers(ea_id, ea_secret, "POST", spec_path, spec_body))
    assert r_spec.status_code == 200

    hb_path = "/api/v1/mt5/ea/heartbeat"
    hb_body = json.dumps(
        {
            "vps_hostname": "VPS-DEMO-01",
            "ea_version": "2.0.2",
            "terminal_connected": True,
            "mt5_trade_allowed": True,
            "ea_loaded": True,
            "balance": 10000.0,
            "equity": 10000.0,
            "margin": 0.0,
            "free_margin": 10000.0,
            "margin_level": 0.0,
            "floating_pl": 0.0,
            "open_positions_count": 0,
            "pending_orders_count": 0,
            "current_spread_points": 12.0,
            "current_bid": 2650.00,
            "current_ask": 2650.12,
        }
    ).encode()
    r_hb = await client.post(hb_path, content=hb_body, headers=_signed_headers(ea_id, ea_secret, "POST", hb_path, hb_body))
    assert r_hb.status_code == 200

    rec_path = "/api/v1/mt5/ea/reconcile-snapshot"
    rec_body = json.dumps({"terminal_connected": True, "pending_orders": [], "open_positions": []}).encode()
    r_rec = await client.post(rec_path, content=rec_body, headers=_signed_headers(ea_id, ea_secret, "POST", rec_path, rec_body))
    assert r_rec.status_code == 200

    if environment == "DEMO":
        r_start = await client.post("/api/v1/trading/start", headers=headers, json={"account_id": account_id})
        assert r_start.status_code == 200

    # Ensure an AIActiveConfig row exists for the user
    async with db_mod.AsyncSessionLocal() as db:
        acct = await db.get(BrokerAccount, account_id)
        assert acct is not None
        cfg_res = await db.execute(select(AIActiveConfig).where(AIActiveConfig.user_id == acct.user_id))
        if cfg_res.scalar_one_or_none() is None:
            db.add(AIActiveConfig(user_id=acct.user_id, model_id="gpt-4o-mini", monthly_budget_usd=10.0))
        if enable_full_ai:
            acct.full_ai_mode_enabled = True
        if enable_market_exec and environment == "DEMO":
            acct.market_execution_enabled = True
        await db.commit()

    return headers, account_id, ea_id, ea_secret


def _full_ai_payload(
    decision: str,
    *,
    entry: float | None = 2648.00,
    sl: float | None = 2644.00,
    tp: float | None = 2658.00,
    rr: float | None = 2.5,
    confidence: float = 82.0,
) -> dict[str, Any]:
    now_iso = datetime.now(UTC).isoformat()
    valid_iso = (datetime.now(UTC) + timedelta(minutes=90)).isoformat()
    is_limit = decision in ("BUY_LIMIT", "SELL_LIMIT")
    is_market = decision in ("BUY_NOW", "SELL_NOW")
    bias = "BULLISH" if decision.startswith("BUY") else ("BEARISH" if decision.startswith("SELL") else "NEUTRAL")
    return {
        "mode": "FULL_AI_ANALYSIS",
        "symbol": "XAUUSD",
        "decision": decision,
        "confidence": confidence,
        "market_bias": bias,
        "market_condition": "TRENDING" if (is_limit or is_market) else "RANGING",
        "timeframe": "M5",
        "entry_type": "LIMIT" if is_limit else ("MARKET" if is_market else "NONE"),
        "entry_price": entry if (is_limit or is_market) else None,
        "stop_loss": sl if (is_limit or is_market) else None,
        "take_profit": tp if (is_limit or is_market) else None,
        "risk_reward": rr if (is_limit or is_market) else None,
        "analysis": {
            "market_structure": "HH/HL bullish structure" if bias == "BULLISH" else "LH/LL bearish structure",
            "liquidity": "Sell-side sweep complete",
            "smc": "Bullish BOS on M15 with discount OB" if bias == "BULLISH" else "Bearish BOS on M15",
            "ict": "Sell-side liquidity swept into discount FVG",
            "cisd": "Confirmed CISD close on M5",
            "multi_timeframe": "H1/M30/M15/M5 aligned",
            "volatility": "Normal ATR expansion",
            "invalidation": "Break beyond swing invalidation level",
        },
        "reason": f"Structured institutional {decision} confluence verified.",
        "risk_status": "PENDING_VALIDATION",
        "timestamp": now_iso,
        "valid_until": valid_iso,
    }


@pytest.mark.asyncio
async def test_full_ai_decisions_wait_no_trade_malformed_and_missing_data(client: AsyncClient) -> None:
    headers, account_id, _ea_id, _ea_secret = await _bootstrap_demo_env(client)
    mode_cfg = default_mode_configs()["INTRADAY"]

    # 1. Missing candles (<10 bars) -> NO_MARKET_DATA without calling AI
    async with db_mod.AsyncSessionLocal() as db:
        acct = await db.get(BrokerAccount, account_id)
        assert acct is not None
        mt5 = (await db.execute(select(MT5Connection).where(MT5Connection.broker_account_id == account_id))).scalar_one()
        risk = (await db.execute(select(RiskSetting).where(RiskSetting.broker_account_id == account_id))).scalar_one()
        lot = (await db.execute(select(LotSetting).where(LotSetting.broker_account_id == account_id))).scalar_one()
        snap = None
        out_missing = await run_full_ai_decision_pipeline(
            db,
            account=acct,
            mt5_conn=mt5,
            latest_snapshot=snap,
            risk_setting=risk,
            lot_setting=lot,
            mode_config=mode_cfg,
            candles_by_tf={"M5": _make_closed_candles(4)},
            adapter_override=StubFullAIAdapter(_full_ai_payload("BUY_LIMIT")),
        )
        assert out_missing.status == "NO_MARKET_DATA"
        assert out_missing.ai_called is False

    candles = {"H1": _make_closed_candles(30, 2635.0, 60), "M15": _make_closed_candles(30, 2642.0, 15), "M5": _make_closed_candles(30, 2645.0, 5)}

    # 2. WAIT & NO_TRADE & malformed JSON -> fail-closed, ZERO commands, ZERO locks!
    for label, payload in [
        ("WAIT", _full_ai_payload("WAIT")),
        ("NO_TRADE", _full_ai_payload("NO_TRADE")),
        ("MALFORMED", "{not valid json!!!"),
    ]:
        async with db_mod.AsyncSessionLocal() as db:
            acct = await db.get(BrokerAccount, account_id)
            assert acct is not None
            mt5 = (await db.execute(select(MT5Connection).where(MT5Connection.broker_account_id == account_id))).scalar_one()
            risk = (await db.execute(select(RiskSetting).where(RiskSetting.broker_account_id == account_id))).scalar_one()
            lot = (await db.execute(select(LotSetting).where(LotSetting.broker_account_id == account_id))).scalar_one()
            out = await run_full_ai_decision_pipeline(
                db,
                account=acct,
                mt5_conn=mt5,
                latest_snapshot=None,
                risk_setting=risk,
                lot_setting=lot,
                mode_config=mode_cfg,
                candles_by_tf=candles,
                adapter_override=StubFullAIAdapter(payload),
            )
            await db.commit()
            assert out.status == "AI_WAIT_OR_NO_TRADE", f"Unexpected status for {label}: {out.status}"
            assert out.command is None
            assert out.cycle is None

    # Verify history API exposes all 3 auditable Full AI analyses
    r_hist = await client.get(f"/api/v1/ai/full-mode/history?account_id={account_id}", headers=headers)
    assert r_hist.status_code == 200
    assert len(r_hist.json()) == 3


@pytest.mark.asyncio
async def test_market_execution_safety_default_off_live_gate_and_slippage(client: AsyncClient) -> None:
    # A. DEMO account with market_execution_enabled=False -> BUY_NOW MUST be rejected by Risk Engine!
    headers, account_id, _ea_id, _ea_secret = await _bootstrap_demo_env(client, environment="DEMO", enable_market_exec=False)
    mode_cfg = default_mode_configs()["INTRADAY"]
    candles = {"M15": _make_closed_candles(30, 2642.0, 15), "M5": _make_closed_candles(30, 2645.0, 5)}

    async with db_mod.AsyncSessionLocal() as db:
        acct = await db.get(BrokerAccount, account_id)
        assert acct is not None
        mt5 = (await db.execute(select(MT5Connection).where(MT5Connection.broker_account_id == account_id))).scalar_one()
        risk = (await db.execute(select(RiskSetting).where(RiskSetting.broker_account_id == account_id))).scalar_one()
        lot = (await db.execute(select(LotSetting).where(LotSetting.broker_account_id == account_id))).scalar_one()
        from app.models.entities import AccountSnapshot

        snap = (
            await db.execute(
                select(AccountSnapshot)
                .where(AccountSnapshot.broker_account_id == account_id)
                .order_by(AccountSnapshot.created_at.desc())
                .limit(1)
            )
        ).scalar_one()

        out_blocked = await run_full_ai_decision_pipeline(
            db,
            account=acct,
            mt5_conn=mt5,
            latest_snapshot=snap,
            risk_setting=risk,
            lot_setting=lot,
            mode_config=mode_cfg,
            candles_by_tf=candles,
            adapter_override=StubFullAIAdapter(_full_ai_payload("BUY_NOW", entry=2650.12, sl=2646.0, tp=2660.0, rr=2.4)),
        )
        await db.commit()
        assert out_blocked.status == "RISK_REJECTED"
        assert "MARKET_EXECUTION_DISABLED" in out_blocked.reason

        # Enable market execution on DEMO, test excessive slippage (> 25 pts = > 0.25 on 0.01 point)
        acct.market_execution_enabled = True
        acct.max_market_slippage_points = 25.0
        await db.commit()

        out_slip = await run_full_ai_decision_pipeline(
            db,
            account=acct,
            mt5_conn=mt5,
            latest_snapshot=snap,
            risk_setting=risk,
            lot_setting=lot,
            mode_config=mode_cfg,
            candles_by_tf=candles,
            adapter_override=StubFullAIAdapter(_full_ai_payload("BUY_NOW", entry=2649.00, sl=2645.0, tp=2660.0, rr=2.75)),
        )
        await db.commit()
        assert out_slip.status == "RISK_REJECTED"
        assert "MARKET_SLIPPAGE_EXCEEDS_MAX" in out_slip.reason

    # B. LIVE account MUST reject enabling market_execution_enabled without explicit confirmation phrase!
    live_headers, live_acct_id, _l_ea, _l_sec = await _bootstrap_demo_env(client, environment="LIVE", enable_market_exec=False)
    r_bad_live = await client.put(
        "/api/v1/ai/full-mode/config",
        headers=live_headers,
        json={
            "account_id": live_acct_id,
            "full_ai_mode_enabled": True,
            "market_execution_enabled": True,
            "confirm_live_market_execution": False,
            "confirmation_phrase": "wrong",
            "max_pending_modifications": 3,
            "pending_reanalysis_cooldown_sec": 120,
            "max_market_slippage_points": 25.0,
        },
    )
    assert r_bad_live.status_code == 400

    r_ok_live = await client.put(
        "/api/v1/ai/full-mode/config",
        headers=live_headers,
        json={
            "account_id": live_acct_id,
            "full_ai_mode_enabled": True,
            "market_execution_enabled": True,
            "confirm_live_market_execution": True,
            "confirmation_phrase": "ENABLE LIVE MARKET EXECUTION",
            "max_pending_modifications": 3,
            "pending_reanalysis_cooldown_sec": 120,
            "max_market_slippage_points": 25.0,
        },
    )
    assert r_ok_live.status_code == 200
    assert r_ok_live.json()["live_market_execution_confirmed"] is True


@pytest.mark.asyncio
async def test_demo_end_to_end_pending_reanalysis_keep_modify_replace_cancel_first_and_market(client: AsyncClient) -> None:
    """Section 22 Full DEMO Validation:
    1. BUY_LIMIT placement -> EA ack EXECUTED
    2. Re-analysis KEEP_PENDING + cooldown enforcement
    3. Re-analysis MODIFY_PENDING -> EA ack EXECUTED -> modification_count=1
    4. Max modification cap enforcement & reconciliation mismatch fail-closed
    5. Re-analysis REPLACE_PENDING -> strictly CANCEL-FIRST -> replacement queued ONLY AFTER broker cancel ack!
    6. Re-analysis EXECUTE_MARKET -> strictly CANCEL-FIRST -> BUY_NOW market command queued ONLY AFTER broker cancel ack -> POSITION_ACTIVE!
    """
    headers, account_id, ea_id, ea_secret = await _bootstrap_demo_env(client, environment="DEMO", enable_market_exec=True)
    mode_cfg = default_mode_configs()["INTRADAY"]
    candles = {"H1": _make_closed_candles(30, 2635.0, 60), "M15": _make_closed_candles(30, 2642.0, 15), "M5": _make_closed_candles(30, 2645.0, 5)}

    from app.models.entities import AccountSnapshot

    # Step 1: Full AI decides BUY_LIMIT (below Ask 2650.12)
    async with db_mod.AsyncSessionLocal() as db:
        acct = await db.get(BrokerAccount, account_id)
        assert acct is not None
        acct.max_pending_modifications = 1  # low cap to verify max-mod guard cleanly
        await db.commit()
        mt5 = (await db.execute(select(MT5Connection).where(MT5Connection.broker_account_id == account_id))).scalar_one()
        risk = (await db.execute(select(RiskSetting).where(RiskSetting.broker_account_id == account_id))).scalar_one()
        lot = (await db.execute(select(LotSetting).where(LotSetting.broker_account_id == account_id))).scalar_one()
        snap = (
            await db.execute(
                select(AccountSnapshot)
                .where(AccountSnapshot.broker_account_id == account_id)
                .order_by(AccountSnapshot.created_at.desc())
                .limit(1)
            )
        ).scalar_one()

        out_limit = await run_full_ai_decision_pipeline(
            db,
            account=acct,
            mt5_conn=mt5,
            latest_snapshot=snap,
            risk_setting=risk,
            lot_setting=lot,
            mode_config=mode_cfg,
            candles_by_tf=candles,
            adapter_override=StubFullAIAdapter(_full_ai_payload("BUY_LIMIT", entry=2648.00, sl=2644.00, tp=2658.00, rr=2.5)),
        )
        await db.commit()
        assert out_limit.status == "COMMAND_CREATED"
        assert out_limit.command is not None
        assert out_limit.command.action == "PLACE_PENDING_LIMIT"
        limit_cmd_id = out_limit.command.command_id

    # EA polls & acks BUY_LIMIT EXECUTED
    poll_path = "/api/v1/mt5/ea/commands"
    r_poll = await client.get(poll_path, headers=_signed_headers(ea_id, ea_secret, "GET", poll_path, b""))
    assert r_poll.status_code == 200
    assert len(r_poll.json()) == 1
    assert r_poll.json()[0]["action"] == "PLACE_PENDING_LIMIT"

    ack_path = f"/api/v1/mt5/ea/commands/{limit_cmd_id}/ack"
    ack_body = json.dumps({"status": "EXECUTED", "retcode": 10009, "message": "PLACED", "broker_order_ticket": 555001}).encode()
    r_ack = await client.post(ack_path, content=ack_body, headers=_signed_headers(ea_id, ea_secret, "POST", ack_path, ack_body))
    assert r_ack.status_code == 200
    assert r_ack.json()["cycle_state"] == "ORDER_PENDING"

    # Step 2: Re-analysis -> KEEP_PENDING
    keep_payload = {
        "action": "KEEP_PENDING",
        "confidence": 80.0,
        "thesis_status": "VALID",
        "market_bias": "BULLISH",
        "market_condition": "TRENDING",
        "reason": "Price still approaching discount FVG cleanly.",
        "invalidation_reason": "",
    }
    async with db_mod.AsyncSessionLocal() as db:
        acct = await db.get(BrokerAccount, account_id)
        assert acct is not None
        mt5 = (await db.execute(select(MT5Connection).where(MT5Connection.broker_account_id == account_id))).scalar_one()
        risk = (await db.execute(select(RiskSetting).where(RiskSetting.broker_account_id == account_id))).scalar_one()
        lot = (await db.execute(select(LotSetting).where(LotSetting.broker_account_id == account_id))).scalar_one()
        snap = (await db.execute(select(AccountSnapshot).where(AccountSnapshot.broker_account_id == account_id).order_by(AccountSnapshot.created_at.desc()).limit(1))).scalar_one()

        out_keep = await run_pending_order_reanalysis(
            db,
            account=acct,
            mt5_conn=mt5,
            latest_snapshot=snap,
            risk_setting=risk,
            lot_setting=lot,
            mode_config=mode_cfg,
            candles_by_tf=candles,
            adapter_override=StubFullAIAdapter(keep_payload),
        )
        await db.commit()
        assert out_keep.status == "ACTION_APPLIED"
        assert out_keep.command is None

        # Immediate second call without force -> COOLDOWN_ACTIVE
        out_cool = await run_pending_order_reanalysis(
            db,
            account=acct,
            mt5_conn=mt5,
            latest_snapshot=snap,
            risk_setting=risk,
            lot_setting=lot,
            mode_config=mode_cfg,
            candles_by_tf=candles,
            force=False,
            adapter_override=StubFullAIAdapter(keep_payload),
        )
        assert out_cool.status == "COOLDOWN_ACTIVE"
        assert out_cool.ai_called is False

        # Step 3: Reconciliation mismatch -> fail-closed RECONCILIATION_REQUIRED
        mt5.reconciliation_status = "MISMATCH"
        out_rec_fail = await run_pending_order_reanalysis(
            db,
            account=acct,
            mt5_conn=mt5,
            latest_snapshot=snap,
            risk_setting=risk,
            lot_setting=lot,
            mode_config=mode_cfg,
            candles_by_tf=candles,
            force=True,
            adapter_override=StubFullAIAdapter(keep_payload),
        )
        assert out_rec_fail.status == "RECONCILIATION_REQUIRED"
        mt5.reconciliation_status = "OK"

        # Step 4: Re-analysis -> MODIFY_PENDING (force=True)
        mod_payload = {
            "action": "MODIFY_PENDING",
            "confidence": 84.0,
            "thesis_status": "VALID",
            "market_bias": "BULLISH",
            "market_condition": "TRENDING",
            "proposed_order_type": "BUY_LIMIT",
            "proposed_entry_price": 2648.50,
            "proposed_stop_loss": 2644.50,
            "proposed_take_profit": 2658.50,
            "reason": "Refined entry to fresh M5 FVG midpoint.",
            "invalidation_reason": "",
        }
        out_mod = await run_pending_order_reanalysis(
            db,
            account=acct,
            mt5_conn=mt5,
            latest_snapshot=snap,
            risk_setting=risk,
            lot_setting=lot,
            mode_config=mode_cfg,
            candles_by_tf=candles,
            force=True,
            adapter_override=StubFullAIAdapter(mod_payload),
        )
        await db.commit()
        assert out_mod.status == "ACTION_APPLIED"
        assert out_mod.command is not None
        assert out_mod.command.action == "MODIFY_PENDING"
        mod_cmd_id = out_mod.command.command_id

    # EA acks MODIFY_PENDING EXECUTED
    ack_mod_path = f"/api/v1/mt5/ea/commands/{mod_cmd_id}/ack"
    ack_mod_body = json.dumps({"status": "EXECUTED", "retcode": 10009, "message": "MODIFIED", "broker_order_ticket": 555001}).encode()
    r_ack_mod = await client.post(ack_mod_path, content=ack_mod_body, headers=_signed_headers(ea_id, ea_secret, "POST", ack_mod_path, ack_mod_body))
    assert r_ack_mod.status_code == 200

    # Verify PendingOrder updated & modification_count == 1 -> next MODIFY_PENDING hits MAX_MODIFICATIONS_REACHED
    async with db_mod.AsyncSessionLocal() as db:
        po = (await db.execute(select(PendingOrder).where(PendingOrder.broker_ticket == 555001))).scalar_one()
        assert po.price_open == 2648.50
        assert po.modification_count == 1

        acct = await db.get(BrokerAccount, account_id)
        assert acct is not None
        mt5 = (await db.execute(select(MT5Connection).where(MT5Connection.broker_account_id == account_id))).scalar_one()
        risk = (await db.execute(select(RiskSetting).where(RiskSetting.broker_account_id == account_id))).scalar_one()
        lot = (await db.execute(select(LotSetting).where(LotSetting.broker_account_id == account_id))).scalar_one()
        snap = (await db.execute(select(AccountSnapshot).where(AccountSnapshot.broker_account_id == account_id).order_by(AccountSnapshot.created_at.desc()).limit(1))).scalar_one()

        out_cap = await run_pending_order_reanalysis(
            db,
            account=acct,
            mt5_conn=mt5,
            latest_snapshot=snap,
            risk_setting=risk,
            lot_setting=lot,
            mode_config=mode_cfg,
            candles_by_tf=candles,
            force=True,
            adapter_override=StubFullAIAdapter(mod_payload),
        )
        await db.commit()
        assert out_cap.status == "MAX_MODIFICATIONS_REACHED"
        assert out_cap.command is None

        # Raise cap and test REPLACE_PENDING -> STRICTLY CANCEL-FIRST!
        acct.max_pending_modifications = 3
        await db.commit()

        replace_payload = {
            "action": "REPLACE_PENDING",
            "confidence": 86.0,
            "thesis_status": "INVALIDATED",
            "market_bias": "BEARISH",
            "market_condition": "TRENDING",
            "proposed_order_type": "SELL_LIMIT",
            "proposed_entry_price": 2652.00,
            "proposed_stop_loss": 2656.00,
            "proposed_take_profit": 2642.00,
            "reason": "Bearish MSS invalidated buy limit; replace with premium SELL_LIMIT.",
            "invalidation_reason": "M5 bullish structure broken",
        }
        out_repl = await run_pending_order_reanalysis(
            db,
            account=acct,
            mt5_conn=mt5,
            latest_snapshot=snap,
            risk_setting=risk,
            lot_setting=lot,
            mode_config=mode_cfg,
            candles_by_tf=candles,
            force=True,
            adapter_override=StubFullAIAdapter(replace_payload),
        )
        await db.commit()
        assert out_repl.status == "ACTION_APPLIED"
        assert out_repl.command is not None
        assert out_repl.command.action == "CANCEL_PENDING"
        cancel_cmd_id = out_repl.command.command_id

    # Verify ONLY CANCEL_PENDING is dispatched (ZERO replacement order exists yet!)
    r_poll_cancel = await client.get(poll_path, headers=_signed_headers(ea_id, ea_secret, "GET", poll_path, b""))
    assert len(r_poll_cancel.json()) == 1
    assert r_poll_cancel.json()[0]["action"] == "CANCEL_PENDING"

    # Now EA confirms CANCEL_PENDING EXECUTED -> Backend MUST now queue SELL_LIMIT!
    ack_cancel_path = f"/api/v1/mt5/ea/commands/{cancel_cmd_id}/ack"
    ack_cancel_body = json.dumps({"status": "EXECUTED", "retcode": 10009, "message": "CANCELLED"}).encode()
    r_ack_cancel = await client.post(ack_cancel_path, content=ack_cancel_body, headers=_signed_headers(ea_id, ea_secret, "POST", ack_cancel_path, ack_cancel_body))
    assert r_ack_cancel.status_code == 200
    assert r_ack_cancel.json()["cycle_state"] == "APPROVED"

    r_poll_repl = await client.get(poll_path, headers=_signed_headers(ea_id, ea_secret, "GET", poll_path, b""))
    assert len(r_poll_repl.json()) == 1
    repl_cmd = r_poll_repl.json()[0]
    assert repl_cmd["action"] == "PLACE_PENDING_LIMIT"
    assert repl_cmd["order_type"] == "SELL_LIMIT"

    # EA places the replacement SELL_LIMIT (#555002)
    ack_repl_path = f"/api/v1/mt5/ea/commands/{repl_cmd['command_id']}/ack"
    ack_repl_body = json.dumps({"status": "EXECUTED", "retcode": 10009, "message": "PLACED", "broker_order_ticket": 555002}).encode()
    r_ack_repl = await client.post(ack_repl_path, content=ack_repl_body, headers=_signed_headers(ea_id, ea_secret, "POST", ack_repl_path, ack_repl_body))
    assert r_ack_repl.status_code == 200
    assert r_ack_repl.json()["cycle_state"] == "ORDER_PENDING"

    # Step 6: Re-analysis -> EXECUTE_MARKET (BUY_NOW) -> STRICTLY CANCEL-FIRST -> then PLACE_MARKET_ORDER!
    mkt_payload = {
        "action": "EXECUTE_MARKET",
        "confidence": 90.0,
        "thesis_status": "INVALIDATED",
        "market_bias": "BULLISH",
        "market_condition": "EXPANSION",
        "proposed_order_type": "BUY_NOW",
        "proposed_entry_price": 2650.12,
        "proposed_stop_loss": 2646.00,
        "proposed_take_profit": 2660.00,
        "reason": "Strong bullish displacement + CISD confirms immediate BUY_NOW.",
        "invalidation_reason": "Sell limit invalidated by bullish expansion",
    }
    async with db_mod.AsyncSessionLocal() as db:
        acct = await db.get(BrokerAccount, account_id)
        assert acct is not None
        mt5 = (await db.execute(select(MT5Connection).where(MT5Connection.broker_account_id == account_id))).scalar_one()
        risk = (await db.execute(select(RiskSetting).where(RiskSetting.broker_account_id == account_id))).scalar_one()
        lot = (await db.execute(select(LotSetting).where(LotSetting.broker_account_id == account_id))).scalar_one()
        snap = (await db.execute(select(AccountSnapshot).where(AccountSnapshot.broker_account_id == account_id).order_by(AccountSnapshot.created_at.desc()).limit(1))).scalar_one()

        out_mkt = await run_pending_order_reanalysis(
            db,
            account=acct,
            mt5_conn=mt5,
            latest_snapshot=snap,
            risk_setting=risk,
            lot_setting=lot,
            mode_config=mode_cfg,
            candles_by_tf=candles,
            force=True,
            adapter_override=StubFullAIAdapter(mkt_payload),
        )
        await db.commit()
        assert out_mkt.status == "ACTION_APPLIED"
        assert out_mkt.command is not None
        assert out_mkt.command.action == "CANCEL_PENDING"
        cancel2_id = out_mkt.command.command_id

    # EA confirms cancel of #555002 -> backend creates PLACE_MARKET_ORDER
    ack_c2_path = f"/api/v1/mt5/ea/commands/{cancel2_id}/ack"
    ack_c2_body = json.dumps({"status": "EXECUTED", "retcode": 10009, "message": "CANCELLED"}).encode()
    r_ack_c2 = await client.post(ack_c2_path, content=ack_c2_body, headers=_signed_headers(ea_id, ea_secret, "POST", ack_c2_path, ack_c2_body))
    assert r_ack_c2.status_code == 200

    r_poll_mkt = await client.get(poll_path, headers=_signed_headers(ea_id, ea_secret, "GET", poll_path, b""))
    assert len(r_poll_mkt.json()) == 1
    mkt_cmd = r_poll_mkt.json()[0]
    assert mkt_cmd["action"] == "PLACE_MARKET_ORDER"
    assert mkt_cmd["order_type"] == "BUY_NOW"

    # EA executes market order -> acks EXECUTED -> cycle transitions to POSITION_ACTIVE & Position row created!
    ack_mkt_path = f"/api/v1/mt5/ea/commands/{mkt_cmd['command_id']}/ack"
    ack_mkt_body = json.dumps(
        {"status": "EXECUTED", "retcode": 10009, "message": "MARKET_FILLED", "broker_order_ticket": 777001, "broker_position_ticket": 777001}
    ).encode()
    r_ack_mkt = await client.post(ack_mkt_path, content=ack_mkt_body, headers=_signed_headers(ea_id, ea_secret, "POST", ack_mkt_path, ack_mkt_body))
    assert r_ack_mkt.status_code == 200
    assert r_ack_mkt.json()["cycle_state"] == "POSITION_ACTIVE"

    # Verify Position persisted & PendingOrderEvaluation audit trail recorded & Dashboard/Status APIs work
    async with db_mod.AsyncSessionLocal() as db:
        pos = (await db.execute(select(Position).where(Position.broker_position_ticket == 777001))).scalar_one()
        assert pos.direction == "BUY"
        assert pos.status == "OPEN"
        evals = (await db.execute(select(PendingOrderEvaluation).where(PendingOrderEvaluation.broker_account_id == account_id))).scalars().all()
        assert len(evals) >= 5

    r_status = await client.get(f"/api/v1/ai/full-mode/status?account_id={account_id}", headers=headers)
    assert r_status.status_code == 200
    assert r_status.json()["config"]["full_ai_mode_enabled"] is True
    assert r_status.json()["safety_status"]["single_active_cycle_lock"] == "POSITION_ACTIVE"

    r_dash = await client.get(f"/api/v1/dashboard?account_id={account_id}", headers=headers)
    assert r_dash.status_code == 200
    assert r_dash.json()["full_ai_mode"]["enabled"] is True
    assert r_dash.json()["full_ai_mode"]["latest_decision"] == "BUY_LIMIT"


def test_mql5_ea_v202_static_audit() -> None:
    """Verify v2.0.2 MQL5 EA extensions maintain all safety invariants."""
    repo_root = Path(__file__).resolve().parents[2]
    ea_dir = repo_root / "mt5-ea"
    combined = "\n".join(p.read_text(encoding="utf-8") for p in ea_dir.rglob("*.mq*"))

    assert 'DBS_EA_VERSION                 "2.0.5"' in combined
    assert "InpAllowMarketExecution = false" in combined
    assert "ValidatePendingLimitCommand(" in combined
    assert "ValidateModifyPendingCommand(" in combined
    assert "ValidateMarketOrderCommand(" in combined
    assert "ModifyPendingOrder(" in combined
    assert "ExecuteMarketOrder(" in combined
    assert "ResolveFillingMode(" in combined
    assert "TRADE_ACTION_DEAL" in combined
    assert "MARKET_SLIPPAGE_TOLERANCE_EXCEEDED" in combined
    assert "OPENAI_API_KEY" not in combined
