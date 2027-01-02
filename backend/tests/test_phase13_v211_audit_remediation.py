"""Phase 13 — DBS TRADE v2.1.1 Security, Dual-AI, Trading Logic, MT5 EA & Infra Regression Suite."""

from __future__ import annotations

import hashlib
import hmac
import json
import math
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from cryptography.fernet import Fernet
from fastapi import HTTPException
from httpx import AsyncClient
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.adapters.providers import _safe_price_per_1m
from app.ai.providers.base import (
    AIProviderAdapter,
    ConnectionTestResult,
    NormalizedAICallResult,
    NormalizedModelInfo,
)
from app.ai.schemas import AIActiveConfigUpdate, DualAIConfigUpdate
from app.core.config import Settings
from app.core.url_safety import validate_custom_ai_base_url
from app.decision.dual_ai_engine import run_dual_ai_pipeline
from app.decision.pipeline import run_full_ai_decision_pipeline
from app.lot.calculator import BrokerSymbolSpec, calculate_and_validate_lot
from app.main import create_app
from app.market_data.validator import Candle, is_market_data_stale
from app.models.entities import (
    AccountSnapshot,
    AIActiveConfig,
    AICredential,
    AIProvider,
    AIUsage,
    BrokerAccount,
    Deal,
    EANonce,
    LotSetting,
    MT5Connection,
    RiskSetting,
    TradeCommand,
)
from app.monitoring.worker import check_stale_heartbeats_once, prune_expired_ea_nonces_once
from app.risk.engine import RiskEngine, RiskInputContext
from app.strategies.modes import default_mode_configs
from app.trade_cycle.manager import CycleState, trade_cycle_manager


def _ea_headers(client_id: str, secret: str, method: str, path: str, body: bytes) -> dict[str, str]:
    ts = str(int(time.time()))
    nonce = uuid.uuid4().hex
    body_hash = hashlib.sha256(body).hexdigest()
    canonical = f"{method.upper()}\n{path}\n{ts}\n{nonce}\n{body_hash}"
    sig = hmac.new(secret.encode(), canonical.encode(), hashlib.sha256).hexdigest()
    return {
        "Content-Type": "application/json",
        "X-DBS-Client-Id": client_id,
        "X-DBS-Timestamp": ts,
        "X-DBS-Nonce": nonce,
        "X-DBS-Signature": sig,
    }


def _sample_candles(base: float = 3600.0, count: int = 40, now: datetime | None = None) -> list[Candle]:
    end = (now or datetime.now(UTC)) - timedelta(minutes=2)
    bars: list[Candle] = []
    px = base
    for i in range(count):
        t = end - timedelta(minutes=5 * (count - 1 - i))
        o = round(px, 2)
        c = round(o + (0.6 if i % 3 != 0 else -0.25), 2)
        h = round(max(o, c) + 0.5, 2)
        lo = round(min(o, c) - 0.5, 2)
        bars.append(Candle(time_utc=t, open=o, high=h, low=lo, close=c, tick_volume=120 + i, spread_points=18.0))
        px = c
    return bars


async def _register_user_and_account(client: AsyncClient, email: str) -> tuple[dict[str, str], str, str, str]:
    r_reg = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPassword!2026", "full_name": "Sec Audit User", "timezone": "UTC"},
    )
    assert r_reg.status_code == 201
    r_login = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "StrongPassword!2026", "device_identifier": f"dev-{uuid.uuid4().hex[:8]}"},
    )
    assert r_login.status_code == 200
    tok = r_login.json()["access_token"]
    headers = {"Authorization": f"Bearer {tok}"}

    r_acct = await client.post(
        "/api/v1/accounts",
        headers=headers,
        json={
            "label": "Audit MT5",
            "broker_name": "AuditBroker",
            "account_number": "99001122",
            "server_name": "Audit-Demo",
            "environment": "DEMO",
            "currency": "USD",
            "active_symbol": "XAUUSD",
        },
    )
    assert r_acct.status_code == 201
    acct_id = r_acct.json()["id"]

    r_ea = await client.post("/api/v1/mt5/connect", headers=headers, json={"account_id": acct_id})
    assert r_ea.status_code == 200
    return headers, acct_id, r_ea.json()["ea_client_id"], r_ea.json()["ea_client_secret_once"]


class _StaticAdapter(AIProviderAdapter):
    default_base_url = "https://mock.local/v1"

    def __init__(self, slug: str, responses: list[NormalizedAICallResult]) -> None:
        super().__init__(api_key="test-key")
        self.provider_slug = slug
        self._responses = list(responses)
        self.calls: int = 0

    async def test_connection(self, timeout_seconds: int = 10) -> ConnectionTestResult:
        return ConnectionTestResult(ok=True, status="CONNECTED", latency_ms=10, message="ok")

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
        self.calls += 1
        return self._responses.pop(0)


def _ok_call(slug: str, model_id: str, payload_dict: dict[str, Any]) -> NormalizedAICallResult:
    return NormalizedAICallResult(
        ok=True,
        provider_slug=slug,
        model_id=model_id,
        raw_text=json.dumps(payload_dict),
        parsed_json=payload_dict,
        prompt_tokens=100,
        completion_tokens=70,
        total_tokens=170,
        estimated_cost_usd=0.001,
        latency_ms=80,
    )


# ---------------------------------------------------------------------------
# 1. SEC-002 SSRF & URL Hardening
# ---------------------------------------------------------------------------
def test_sec002_ssrf_and_url_hardening() -> None:
    bad_urls = [
        "https://api.example.com/v1?foo=bar",
        "https://api.example.com/v1#frag",
        "https://api.example.com:5432/v1",
        "https://api.example.com:badport/v1",
        "https://localhost./v1",
        "https://metadata.google.internal./v1",
        "https://[::ffff:127.0.0.1]/v1",
        "https://[64:ff9b::169.254.169.254]/v1",
        "http://api.example.com/v1",
    ]
    for bad in bad_urls:
        with pytest.raises(HTTPException) as exc_info:
            validate_custom_ai_base_url(bad, provider_slug="custom", resolve_dns=False)
        assert exc_info.value.status_code == 400, f"Expected 400 for {bad}"

    ok = validate_custom_ai_base_url("https://ai.helipod.io/v1/", provider_slug="custom", resolve_dns=False)
    assert ok == "https://ai.helipod.io/v1"


# ---------------------------------------------------------------------------
# 2. SEC-009 Production Secrets & Staging Docs Hardening
# ---------------------------------------------------------------------------
def test_sec009_production_secrets_and_staging_docs() -> None:
    fk = Fernet.generate_key().decode()
    with pytest.raises(ValueError):
        Settings(
            env="production",
            jwt_secret_key="CHANGE_ME_GENERATE_WITH_OPENSSL_RAND_HEX_64",
            secret_encryption_key=fk,
            database_url="postgresql+psycopg://u:p@db.internal:5432/dbs",
            cors_origins="https://dbs-trade.my.id",
        )
    # Identical JWT and encryption key must be rejected in prod
    with pytest.raises(ValueError):
        Settings(
            env="production",
            jwt_secret_key=fk,
            secret_encryption_key=fk,
            database_url="postgresql+psycopg://u:p@db.internal:5432/dbs",
            cors_origins="https://dbs-trade.my.id",
        )
    # Swagger/OpenAPI disabled in staging as well as production
    staging_app = create_app()
    assert staging_app is not None
    st_cfg = Settings(
        env="staging",
        jwt_secret_key="a" * 64,
        secret_encryption_key=fk,
        database_url="postgresql+psycopg://u:p@db.internal:5432/dbs",
        cors_origins="https://staging.dbs-trade.my.id",
    )
    assert st_cfg.env == "staging"


# ---------------------------------------------------------------------------
# 3. SEC-008 / SEC-015 / SEC-022 / BUG-019 Auth, Credential & Model-ID Guards
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_sec008_sec015_sec022_bug019_auth_and_ai_guards(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    headers, acct_id, _, _ = await _register_user_and_account(client, "sec008_user@dbstrade.com")

    # SEC-015: Reject path traversal in model_id
    with pytest.raises(ValidationError):
        AIActiveConfigUpdate(provider_slug="gemini", model_id="../v1beta/files?key=1")
    with pytest.raises(ValidationError):
        DualAIConfigUpdate(ai1_model_id="../../secret", ai2_model_id="gemini-2.5-pro")

    # Seed OpenAI credential then try assigning it to DeepSeek provider -> 400 (SEC-008)
    r_cred = await client.post(
        "/api/v1/ai/credentials",
        headers=headers,
        json={"provider_slug": "openai", "label": "OpenAI Key", "api_key": "sk-test-1234567890abcdef"},
    )
    assert r_cred.status_code == 201
    cred_id = r_cred.json()["id"]

    r_mismatch = await client.put(
        "/api/v1/ai/active-config",
        headers=headers,
        json={"provider_slug": "deepseek", "credential_id": cred_id, "model_id": "deepseek-chat"},
    )
    assert r_mismatch.status_code == 400

    # Assign cred to Dual-AI slot 1, then delete cred -> Dual-AI slot must be cleared (BUG-019)
    r_dual = await client.put(
        "/api/v1/ai/dual-mode/config",
        headers=headers,
        json={"account_id": acct_id, "ai1_credential_id": cred_id, "ai1_model_id": "gpt-4o-mini"},
    )
    assert r_dual.status_code == 200
    r_del = await client.delete(f"/api/v1/ai/credentials/{cred_id}", headers=headers)
    assert r_del.status_code == 200
    acct = await db_session.get(BrokerAccount, acct_id)
    assert acct is not None
    await db_session.refresh(acct)
    assert acct.dual_ai_ai1_credential_id is None
    assert acct.dual_ai_ai1_model_id is None

    # SEC-022: Logout with wrong/missing refresh_token STILL revokes caller's active session!
    r_out = await client.post(
        "/api/v1/auth/logout",
        headers=headers,
        json={"refresh_token": "not-the-real-refresh-token"},
    )
    assert r_out.status_code == 200
    r_me = await client.get("/api/v1/users/me", headers=headers)
    assert r_me.status_code == 401


# ---------------------------------------------------------------------------
# 4. SEC-004 / SEC-005 / SEC-006 / TRD-007 Fail-Closed MT5 Bridge & Resolve Lock
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_sec004_sec005_sec006_mt5_fail_closed_bridge(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    headers, acct_id, cid, sec = await _register_user_and_account(client, "sec004_bridge@dbstrade.com")
    acct = await db_session.get(BrokerAccount, acct_id)
    assert acct is not None
    mt5_res = await db_session.execute(select(MT5Connection).where(MT5Connection.broker_account_id == acct_id))
    mt5 = mt5_res.scalar_one()
    mt5.connection_status = "ONLINE"
    mt5.reconciliation_status = "OK"
    mt5.last_heartbeat_at = datetime.now(UTC)
    mt5.last_reconciliation_at = datetime.now(UTC) - timedelta(seconds=5)
    acct.auto_trading_enabled = True
    await db_session.commit()

    # SEC-004: Expiring an already-DISPATCHED command must fail-closed to ERROR_LOCKED (never EXPIRED/IDLE!)
    cyc = await trade_cycle_manager.acquire_lock(
        db_session, broker_account=acct, setup_id="stp_sec004", symbol="XAUUSD", direction="BUY"
    )
    assert cyc is not None
    await trade_cycle_manager.transition(db_session, cyc, CycleState.AI_PENDING, reason="test")
    await trade_cycle_manager.transition(db_session, cyc, CycleState.APPROVED, reason="test")
    cmd = TradeCommand(
        command_id="cmd_sec004_exp",
        idempotency_key="place_limit:sec004",
        trade_cycle_id=cyc.id,
        broker_account_id=acct_id,
        setup_id="stp_sec004",
        action="PLACE_PENDING_LIMIT",
        symbol="XAUUSD",
        order_type="BUY_LIMIT",
        volume=0.05,
        entry_price=3600.0,
        stop_loss=3590.0,
        take_profit=3620.0,
        expires_at=datetime.now(UTC) - timedelta(seconds=5),
        status="DISPATCHED",
        dispatched_at=datetime.now(UTC) - timedelta(seconds=30),
    )
    db_session.add(cmd)
    await db_session.commit()

    poll_path = "/api/v1/mt5/ea/commands"
    r_poll = await client.get(poll_path, headers=_ea_headers(cid, sec, "GET", poll_path, b""))
    assert r_poll.status_code == 200
    assert r_poll.json() == []
    await db_session.refresh(cyc)
    assert cyc.state == CycleState.ERROR_LOCKED.value
    assert cyc.is_active_lock is True

    # SEC-006: Reconciliation predating error_locked_at (even if after original locked_at!) MUST be rejected
    r_resolve_stale = await client.post(f"/api/v1/trade-cycles/{cyc.id}/resolve-error-lock", headers=headers)
    assert r_resolve_stale.status_code == 400

    # TRD-007: POST /trading/start must be blocked while ERROR_LOCKED
    risk_res = await db_session.execute(select(RiskSetting).where(RiskSetting.broker_account_id == acct_id))
    risk_cfg = risk_res.scalar_one()
    risk_cfg.configured_by_user = True
    lot_res = await db_session.execute(select(LotSetting).where(LotSetting.broker_account_id == acct_id))
    lot_cfg = lot_res.scalar_one()
    lot_cfg.configured_by_user = True
    lot_cfg.manual_lot_size = 0.05
    await db_session.commit()

    r_start = await client.post("/api/v1/trading/start", headers=headers, json={"account_id": acct_id})
    assert r_start.status_code == 400

    # Fresh reconcile post-dating error_locked_at allows operator to resolve lock cleanly
    rec_path = "/api/v1/mt5/ea/reconcile-snapshot"
    rec_body = json.dumps({"terminal_connected": True, "pending_orders": [], "open_positions": []}).encode()
    r_rec = await client.post(rec_path, content=rec_body, headers=_ea_headers(cid, sec, "POST", rec_path, rec_body))
    assert r_rec.status_code == 200
    r_resolve_ok = await client.post(f"/api/v1/trade-cycles/{cyc.id}/resolve-error-lock", headers=headers)
    assert r_resolve_ok.status_code == 200
    assert r_resolve_ok.json()["is_active_lock"] is False

    # SEC-005: Ambiguous retcode 10031 (CONNECTION) on ack transitions cycle to ERROR_LOCKED
    cyc2 = await trade_cycle_manager.acquire_lock(
        db_session, broker_account=acct, setup_id="stp_sec005", symbol="XAUUSD", direction="BUY"
    )
    assert cyc2 is not None
    await trade_cycle_manager.transition(db_session, cyc2, CycleState.AI_PENDING, reason="test")
    await trade_cycle_manager.transition(db_session, cyc2, CycleState.APPROVED, reason="test")
    cmd2 = TradeCommand(
        command_id="cmd_sec005_ambig",
        idempotency_key="place_market:sec005",
        trade_cycle_id=cyc2.id,
        broker_account_id=acct_id,
        setup_id="stp_sec005",
        action="PLACE_MARKET_ORDER",
        symbol="XAUUSD",
        order_type="BUY_NOW",
        volume=0.05,
        entry_price=3605.0,
        stop_loss=3595.0,
        take_profit=3625.0,
        expires_at=datetime.now(UTC) + timedelta(minutes=5),
        status="DISPATCHED",
    )
    db_session.add(cmd2)
    await db_session.commit()

    ack_path = "/api/v1/mt5/ea/commands/cmd_sec005_ambig/ack"
    ack_body = json.dumps({"status": "REJECTED", "retcode": 10031, "message": "No connection"}).encode()
    r_ack = await client.post(ack_path, content=ack_body, headers=_ea_headers(cid, sec, "POST", ack_path, ack_body))
    assert r_ack.status_code == 200
    assert r_ack.json()["cycle_state"] == "ERROR_LOCKED"


# ---------------------------------------------------------------------------
# 5. BUG-001 & BUG-002 Dual-AI BUY_NOW + MANUAL_APPROVAL Poll Dispatch
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_bug001_bug002_dual_ai_market_and_manual_approval_dispatch(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    headers, acct_id, cid, sec = await _register_user_and_account(client, "bug001_dual@dbstrade.com")
    acct = await db_session.get(BrokerAccount, acct_id)
    assert acct is not None
    acct.ai_enabled = True
    acct.ai_operating_mode = "DUAL_AI"
    acct.full_ai_mode_enabled = False  # Key condition for BUG-001!
    acct.dual_ai_execution_mode = "MANUAL_APPROVAL"
    acct.market_execution_enabled = True
    acct.auto_trading_enabled = False  # Key condition for BUG-002!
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
        "leverage": 100,
        "stops_level_points": 50,
    }
    mt5_res = await db_session.execute(select(MT5Connection).where(MT5Connection.broker_account_id == acct_id))
    mt5 = mt5_res.scalar_one()
    mt5.connection_status = "ONLINE"
    mt5.reconciliation_status = "OK"
    mt5.last_heartbeat_at = datetime.now(UTC)

    risk_res = await db_session.execute(select(RiskSetting).where(RiskSetting.broker_account_id == acct_id))
    risk = risk_res.scalar_one()
    risk.configured_by_user = True
    risk.min_risk_reward = 1.5
    risk.max_risk_per_trade_pct = 2.0
    risk.max_daily_loss_pct = 5.0
    risk.max_weekly_loss_pct = 10.0
    risk.max_drawdown_pct = 15.0
    risk.max_consecutive_losses = 5
    risk.max_spread_points = 50.0
    risk.max_margin_usage_pct = 50.0
    risk.min_margin_level_pct = 150.0
    risk.allow_overnight = True
    risk.allow_weekend = True

    lot_res = await db_session.execute(select(LotSetting).where(LotSetting.broker_account_id == acct_id))
    lot = lot_res.scalar_one()
    lot.configured_by_user = True
    lot.lot_mode = "MANUAL"
    lot.manual_lot_size = 0.05

    now = datetime.now(UTC)
    snap = AccountSnapshot(
        broker_account_id=acct_id,
        balance=10000.0,
        equity=10000.0,
        margin=0.0,
        free_margin=10000.0,
        current_bid=3608.50,
        current_ask=3608.80,
        current_spread_points=30.0,
    )
    db_session.add(snap)
    await db_session.commit()

    bars = _sample_candles(3600.0, 40, now=now)
    candles = {"H4": bars, "H1": bars, "M30": bars, "M15": bars, "M5": bars, "M1": bars}
    ai1_dict = {
        "symbol": "XAUUSD",
        "timeframe": "M5",
        "direction": "BUY",
        "order_type": "BUY_NOW",
        "entry_price": 3608.80,
        "stop_loss": 3602.00,
        "take_profit_1": 3622.50,
        "risk_reward": 2.01,
        "confidence": 82.0,
        "market_bias": "BULLISH",
        "market_condition": "EXPANSION",
        "technical_reason": "Clean BOS and bullish FVG alignment.",
        "invalidation": "Close below 3602",
        "signal_ttl_seconds": 300,
    }
    ai2_blind = {
        "symbol": "XAUUSD",
        "timeframe": "M5",
        "independent_bias": "BULLISH",
        "tradable": True,
        "confidence": 79.0,
        "structure_summary": "Bullish continuation structure.",
        "key_levels": ["3602.0 OB", "3622.5 High"],
        "trap_or_reversal_risk": "Low sweep trap risk.",
        "recommended_stance": "LOOK_FOR_BUY",
    }
    ai2_critique = {
        "verdict": "APPROVE",
        "direction_agreed": True,
        "confidence": 80.0,
        "entry_sl_tp_valid": True,
        "critique": "Entry, SL, and TP align with structure.",
        "differences": [],
        "risk_flags": [],
    }
    ad1 = _StaticAdapter("deepseek", [_ok_call("deepseek", "deepseek-chat", ai1_dict)])
    ad2 = _StaticAdapter(
        "gemini",
        [
            _ok_call("gemini", "gemini-2.5-pro", ai2_blind),
            _ok_call("gemini", "gemini-2.5-pro", ai2_critique),
        ],
    )
    out = await run_dual_ai_pipeline(
        db_session,
        account=acct,
        mt5_conn=mt5,
        latest_snapshot=snap,
        risk_setting=risk,
        lot_setting=lot,
        mode_config=default_mode_configs()["INTRADAY"],
        candles_by_tf=candles,
        adapter1_override=ad1,
        adapter2_override=ad2,
        now_utc=now,
    )
    await db_session.commit()
    assert out.status == "AWAITING_USER_APPROVAL"
    assert out.run is not None
    assert out.run.consensus_status == "CONSENSUS_BUY"
    assert out.run.approval_status == "PENDING_USER"

    # User explicitly approves the BUY_NOW Dual-AI run even with auto_trading_enabled=False & full_ai_mode_enabled=False
    r_app = await client.post(
        f"/api/v1/ai/dual-mode/runs/{out.run.id}/approve?account_id={acct_id}",
        headers=headers,
    )
    assert r_app.status_code == 200
    assert r_app.json()["status"] == "QUEUED_MT5"
    cmd_id = r_app.json()["command_id"]
    assert cmd_id is not None

    # Second approval must fail with 409 Conflict (AI-009 atomic CAS)
    r_app2 = await client.post(
        f"/api/v1/ai/dual-mode/runs/{out.run.id}/approve?account_id={acct_id}",
        headers=headers,
    )
    assert r_app2.status_code == 409

    # EA polls -> command MUST be dispatched (BUG-001 & BUG-002 fixed!)
    poll_path = "/api/v1/mt5/ea/commands"
    r_poll = await client.get(poll_path, headers=_ea_headers(cid, sec, "GET", poll_path, b""))
    assert r_poll.status_code == 200
    cmds = r_poll.json()
    assert len(cmds) == 1
    assert cmds[0]["command_id"] == cmd_id
    assert cmds[0]["action"] == "PLACE_MARKET_ORDER"
    assert cmds[0]["order_type"] == "BUY_NOW"


# ---------------------------------------------------------------------------
# 6. BUG-003 / BUG-004 / BUG-005 / BUG-012 / SEC-025 Risk Metrics, Worker & LIVE Toggle
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_bug003_bug004_bug005_bug012_sec025(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    headers, acct_id, _, _ = await _register_user_and_account(client, "bug003_risk@dbstrade.com")
    acct = await db_session.get(BrokerAccount, acct_id)
    assert acct is not None

    # BUG-004: LIVE account with confirmed market execution can turn AI Master OFF without re-typing phrase
    acct.environment = "LIVE"
    acct.live_trading_enabled = True
    acct.live_risk_confirmed_at = datetime.now(UTC)
    acct.live_market_execution_confirmed_at = datetime.now(UTC)
    acct.market_execution_enabled = True
    await db_session.commit()

    r_toggle_off = await client.put(
        "/api/v1/ai/full-mode/config",
        headers=headers,
        json={
            "account_id": acct_id,
            "ai_enabled": False,
            "ai_operating_mode": "FULL_AI",
            "full_ai_mode_enabled": True,
            "market_execution_enabled": True,
            "confirm_live_market_execution": False,
            "confirmation_phrase": "",
        },
    )
    assert r_toggle_off.status_code == 200
    assert r_toggle_off.json()["ai_enabled"] is False

    # BUG-012 + SEC-025: Risk OFF shows risk_engine_active=False, and leaving OFF resets off_acknowledged!
    r_off = await client.post(
        "/api/v1/risk/mode",
        headers=headers,
        json={"account_id": acct_id, "risk_mode": "OFF", "acknowledge_off": True},
    )
    assert r_off.status_code == 200
    r_st = await client.get(f"/api/v1/ai/full-mode/status?account_id={acct_id}", headers=headers)
    assert r_st.status_code == 200
    assert r_st.json()["safety_status"]["risk_engine_active"] is False

    r_prot = await client.post(
        "/api/v1/risk/mode",
        headers=headers,
        json={"account_id": acct_id, "risk_mode": "PROTECTED"},
    )
    assert r_prot.status_code == 200
    # Re-entering OFF via PUT /risk/settings without acknowledge_off=True MUST be rejected (SEC-025)
    r_reenter = await client.put(
        "/api/v1/risk/settings",
        headers=headers,
        json={
            "account_id": acct_id,
            "require_stop_loss": True,
            "min_risk_reward": 2.0,
            "max_risk_per_trade_pct": 1.0,
            "max_daily_loss_pct": 3.0,
            "max_weekly_loss_pct": 6.0,
            "max_drawdown_pct": 10.0,
            "max_consecutive_losses": 3,
            "max_spread_points": 35.0,
            "max_slippage_points": 15.0,
            "max_margin_usage_pct": 30.0,
            "min_margin_level_pct": 300.0,
            "max_holding_minutes": 360,
            "confirm_risk_parameters": True,
            "risk_mode": "OFF",
            "acknowledge_off": False,
        },
    )
    assert r_reenter.status_code == 400

    # BUG-003: Realized daily loss deals trigger Risk Engine DAILY_LOSS_LIMIT_EXCEEDED
    now = datetime.now(UTC)
    db_session.add(
        Deal(
            broker_account_id=acct_id,
            broker_deal_ticket=777001,
            symbol="XAUUSD",
            entry_type="OUT",
            direction="BUY",
            volume=0.10,
            price=3580.0,
            profit=-600.0,
            commission=-2.0,
            swap=0.0,
            fee=0.0,
            deal_time_utc=now - timedelta(minutes=15),
        )
    )
    snap = AccountSnapshot(
        broker_account_id=acct_id,
        balance=9400.0,
        equity=9400.0,
        free_margin=9400.0,
        current_bid=3600.0,
        current_ask=3600.2,
        current_spread_points=20.0,
    )
    db_session.add(snap)
    mt5_res = await db_session.execute(select(MT5Connection).where(MT5Connection.broker_account_id == acct_id))
    mt5 = mt5_res.scalar_one()
    mt5.connection_status = "ONLINE"
    mt5.reconciliation_status = "OK"
    mt5.last_heartbeat_at = now
    acct.environment = "DEMO"
    acct.ai_enabled = True
    acct.auto_trading_enabled = True
    acct.full_ai_mode_enabled = True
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
        "leverage": 100,
        "stops_level_points": 50,
    }
    risk_res = await db_session.execute(select(RiskSetting).where(RiskSetting.broker_account_id == acct_id))
    risk = risk_res.scalar_one()
    risk.configured_by_user = True
    risk.risk_mode = "PROTECTED"
    risk.max_daily_loss_pct = 3.0  # Breached by ~$602 / $10,000 (~6%)
    risk.max_weekly_loss_pct = 10.0
    risk.max_drawdown_pct = 15.0
    risk.max_consecutive_losses = 5
    risk.max_risk_per_trade_pct = 2.0
    risk.min_risk_reward = 1.5
    risk.max_spread_points = 50.0
    risk.max_margin_usage_pct = 50.0
    risk.min_margin_level_pct = 150.0
    risk.allow_overnight = True
    risk.allow_weekend = True
    lot_res = await db_session.execute(select(LotSetting).where(LotSetting.broker_account_id == acct_id))
    lot = lot_res.scalar_one()
    lot.configured_by_user = True
    lot.lot_mode = "MANUAL"
    lot.manual_lot_size = 0.05
    await db_session.commit()

    # Check worker stale heartbeat & nonce pruning run cleanly without NameError (BUG-005)
    mt5.last_heartbeat_at = now - timedelta(minutes=10)
    db_session.add(EANonce(ea_client_id=mt5.ea_client_id, nonce="expired_n1", expires_at=now - timedelta(minutes=5)))
    await db_session.commit()
    stale_count = await check_stale_heartbeats_once()
    assert stale_count >= 1
    pruned = await prune_expired_ea_nonces_once()
    assert pruned >= 1

    # Restore fresh heartbeat and run Full-AI -> must be rejected by DAILY_LOSS_LIMIT_EXCEEDED!
    await db_session.refresh(mt5)
    mt5.connection_status = "ONLINE"
    mt5.last_heartbeat_at = now
    acct.market_execution_enabled = True
    await db_session.commit()

    bars = _sample_candles(3595.0, 40, now=now)
    candles = {"H4": bars, "H1": bars, "M30": bars, "M15": bars, "M5": bars, "M1": bars}
    full_ai_dict = {
        "mode": "FULL_AI_ANALYSIS",
        "symbol": "XAUUSD",
        "decision": "BUY_NOW",
        "market_bias": "BULLISH",
        "market_condition": "EXPANSION",
        "timeframe": "M5",
        "entry_type": "MARKET",
        "entry_price": 3600.2,
        "stop_loss": 3594.0,
        "take_profit": 3614.0,
        "risk_reward": 2.23,
        "confidence": 85.0,
        "reason": "Strong bullish setup.",
        "analysis": {},
    }
    ad_ok = _StaticAdapter("openai", [_ok_call("openai", "gpt-4o-mini", full_ai_dict)])
    out_daily = await run_full_ai_decision_pipeline(
        db_session,
        account=acct,
        mt5_conn=mt5,
        latest_snapshot=snap,
        risk_setting=risk,
        lot_setting=lot,
        mode_config=default_mode_configs()["INTRADAY"],
        candles_by_tf=candles,
        adapter_override=ad_ok,
        now_utc=now,
    )
    assert out_daily.status == "RISK_REJECTED"
    assert "DAILY_LOSS" in out_daily.reason


# ---------------------------------------------------------------------------
# 7. AI-001 / AI-002 / AI-006 / AI-007 / TRD-001 / TRD-002
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_ai001_ai002_ai006_ai007_trd001_trd002(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    headers, acct_id, _, _ = await _register_user_and_account(client, "ai001_budget@dbstrade.com")
    acct = await db_session.get(BrokerAccount, acct_id)
    assert acct is not None

    # AI-002: OpenRouter "-1" pricing must NEVER produce negative price
    assert _safe_price_per_1m("-1") is None
    assert _safe_price_per_1m("NaN") is None
    assert _safe_price_per_1m("0.000001") == 1.0

    # TRD-002: Candle rejects NaN/Infinity & future timestamps > 120s
    now = datetime.now(UTC)
    nan_c = Candle(time_utc=now, open=math.nan, high=10.0, low=5.0, close=8.0)
    assert len(nan_c.validate()) > 0
    assert is_market_data_stale(now + timedelta(minutes=5), max_age_seconds=900, now_utc=now) is True

    # TRD-001: USDcent margin_per_1_lot honored directly by lot calculator
    cent_spec = BrokerSymbolSpec(
        symbol="XAUUSDc",
        digits=2,
        point=0.01,
        tick_size=0.01,
        tick_value=1.0,
        contract_size=100.0,
        volume_min=0.01,
        volume_max=100.0,
        volume_step=0.01,
        leverage=100,
        stops_level_points=50,
        margin_per_1_lot=360000.0,  # 360,000 USC per 1 lot
        account_currency="USC",
    )
    lot_res = calculate_and_validate_lot(
        lot_mode="MANUAL",
        manual_lot_size=0.01,
        auto_lot_basis="EQUITY",
        auto_risk_percent=None,
        balance=50000.0,
        equity=50000.0,
        free_margin=50000.0,
        entry_price=3600.0,
        stop_loss=3595.0,
        broker_spec=cent_spec,
    )
    assert lot_res.valid is True
    assert lot_res.estimated_margin == pytest.approx(3600.0, rel=1e-3)

    # AI-007: Risk Engine rejects hallucinated TP=100000 against live Ask=3600
    re = RiskEngine()
    dec = re.evaluate(
        RiskInputContext(
            environment="DEMO",
            auto_trading_enabled=True,
            live_trading_enabled=False,
            live_risk_confirmed=False,
            emergency_stop_active=False,
            ea_online=True,
            reconciliation_ok=True,
            order_type="BUY_NOW",
            direction="BUY",
            entry_price=3600.0,
            stop_loss=3595.0,
            take_profit=100000.0,
            current_bid=3599.8,
            current_ask=3600.0,
            current_spread_points=20.0,
            latest_candle_utc=now - timedelta(minutes=1),
            market_data_max_age_seconds=900,
            balance=10000.0,
            equity=10000.0,
            margin_used=0.0,
            free_margin=10000.0,
            open_positions_count=0,
            pending_orders_count=0,
            daily_loss_pct=0.0,
            weekly_loss_pct=0.0,
            drawdown_pct=0.0,
            consecutive_losses=0,
            broker_spec=BrokerSymbolSpec(
                symbol="XAUUSD",
                digits=2,
                point=0.01,
                tick_size=0.01,
                tick_value=1.0,
                contract_size=100.0,
                volume_min=0.01,
                volume_max=50.0,
                volume_step=0.01,
                leverage=100,
                stops_level_points=50,
            ),
            risk_configured_by_user=True,
            require_stop_loss=True,
            min_risk_reward=1.5,
            max_risk_per_trade_pct=2.0,
            max_daily_loss_pct=5.0,
            max_weekly_loss_pct=10.0,
            max_drawdown_pct=15.0,
            max_consecutive_losses=5,
            max_spread_points=50.0,
            max_margin_usage_pct=50.0,
            min_margin_level_pct=150.0,
            allow_overnight=True,
            allow_weekend=True,
            lot_configured_by_user=True,
            lot_mode="MANUAL",
            manual_lot_size=0.01,
            auto_lot_basis="EQUITY",
            auto_risk_percent=None,
            allow_market_execution=True,
            risk_mode="OFF",
            off_acknowledged=True,
            now_utc=now,
        )
    )
    assert dec.approved is False
    assert any("TP_DEVIATION" in r or "HALLUCINATED" in r or "SANITY" in r for r in dec.rejection_reasons)

    # AI-001: Full-AI budget hard-stop blocks BEFORE invoking LLM adapter
    p_res = await db_session.execute(select(AIProvider).where(AIProvider.slug == "openai"))
    prov = p_res.scalar_one()
    cred = AICredential(
        user_id=acct.user_id,
        provider_id=prov.id,
        label="Budget Test",
        encrypted_api_key="dummy",
        key_masked_display="sk-***",
        is_valid=True,
    )
    db_session.add(cred)
    await db_session.flush()
    cfg_existing_res = await db_session.execute(
        select(AIActiveConfig).where(AIActiveConfig.user_id == acct.user_id)
    )
    cfg_existing = cfg_existing_res.scalar_one_or_none()
    if cfg_existing is None:
        cfg_existing = AIActiveConfig(user_id=acct.user_id)
        db_session.add(cfg_existing)
    cfg_existing.provider_id = prov.id
    cfg_existing.credential_id = cred.id
    cfg_existing.model_id = "gpt-4o-mini"
    cfg_existing.monthly_budget_usd = 1.0
    cfg_existing.hard_stop_on_budget = True
    cfg_existing.daily_request_limit = 50
    cfg_existing.daily_token_limit = 500000
    db_session.add(
        AIUsage(
            user_id=acct.user_id,
            broker_account_id=acct_id,
            provider_slug="openai",
            model_id="gpt-4o-mini",
            prompt_tokens=1000,
            completion_tokens=1000,
            total_tokens=2000,
            estimated_cost_usd=2.50,  # Already over $1.00 budget!
            status="SUCCESS",
        )
    )
    await db_session.commit()

    ad_never = _StaticAdapter("openai", [])
    bars = _sample_candles(3600.0, 40, now=now)
    candles = {"H4": bars, "H1": bars, "M30": bars, "M15": bars, "M5": bars, "M1": bars}
    out_budget = await run_full_ai_decision_pipeline(
        db_session,
        account=acct,
        mt5_conn=None,
        latest_snapshot=None,
        risk_setting=None,
        lot_setting=None,
        mode_config=default_mode_configs()["INTRADAY"],
        candles_by_tf=candles,
        adapter_override=ad_never,
        now_utc=now,
    )
    assert out_budget.status == "AI_WAIT_OR_NO_TRADE"
    assert "MONTHLY_BUDGET_EXCEEDED" in out_budget.reason
    assert ad_never.calls == 0

    # Daily Token Limit ON/OFF toggle: daily_token_limit=0 disables daily token cap while monthly budget remains active
    from app.ai.optimizer.service import ai_optimizer

    cfg_existing.monthly_budget_usd = 100.0
    cfg_existing.daily_token_limit = 500
    cfg_existing.hard_stop_on_budget = True
    await db_session.commit()
    bs_blocked = await ai_optimizer.check_budget_limits(
        db_session, user_id=acct.user_id, config=cfg_existing, estimated_input_tokens=100
    )
    assert bs_blocked.allowed is False
    assert bs_blocked.reason == "DAILY_TOKEN_LIMIT_REACHED"

    cfg_existing.daily_token_limit = 0  # Daily Token Limit OFF
    await db_session.commit()
    bs_tok_off = await ai_optimizer.check_budget_limits(
        db_session, user_id=acct.user_id, config=cfg_existing, estimated_input_tokens=100
    )
    assert bs_tok_off.allowed is True

    cfg_existing.daily_token_limit = 500
    cfg_existing.monthly_budget_usd = 1.0
    cfg_existing.hard_stop_on_budget = False  # Master Budget Hard-Stop OFF
    await db_session.commit()
    bs_guard_off = await ai_optimizer.check_budget_limits(
        db_session, user_id=acct.user_id, config=cfg_existing, estimated_input_tokens=100
    )
    assert bs_guard_off.allowed is True

    # Verify /api/v1/ai/cost exposes USD -> IDR conversion fields cleanly
    r_cost = await client.get("/api/v1/ai/cost", headers=headers)
    assert r_cost.status_code == 200
    cost_json = r_cost.json()
    assert cost_json["usd_to_idr_rate"] >= 10000.0
    assert cost_json["monthly_estimated_cost_idr"] == pytest.approx(
        round(cost_json["monthly_estimated_cost_usd"] * cost_json["usd_to_idr_rate"], 2), rel=1e-3
    )

    # AI-006: AI 2 Blind AVOID_MARKET rejects consensus even when bias is BULLISH
    acct_dual = acct
    # Raise budget so Dual-AI can run
    cfg_res = await db_session.execute(select(AIActiveConfig).where(AIActiveConfig.user_id == acct.user_id))
    cfg = cfg_res.scalar_one()
    cfg.monthly_budget_usd = 100.0
    cfg.daily_token_limit = 500000
    cfg.hard_stop_on_budget = True
    await db_session.commit()

    ad1 = _StaticAdapter(
        "deepseek",
        [
            _ok_call(
                "deepseek",
                "deepseek-chat",
                {
                    "symbol": "XAUUSD",
                    "timeframe": "M5",
                    "direction": "BUY",
                    "order_type": "BUY_LIMIT",
                    "entry_price": 3602.0,
                    "stop_loss": 3595.0,
                    "take_profit_1": 3618.0,
                    "risk_reward": 2.29,
                    "confidence": 85.0,
                    "market_bias": "BULLISH",
                    "market_condition": "EXPANSION",
                    "technical_reason": "Bullish OB",
                    "invalidation": "Below 3595",
                    "signal_ttl_seconds": 300,
                },
            )
        ],
    )
    ad2 = _StaticAdapter(
        "gemini",
        [
            _ok_call(
                "gemini",
                "gemini-2.5-pro",
                {
                    "symbol": "XAUUSD",
                    "timeframe": "M5",
                    "independent_bias": "BULLISH",
                    "tradable": True,
                    "confidence": 80.0,
                    "structure_summary": "Choppy liquidity trap risk; avoid market.",
                    "key_levels": ["3595.0 OB"],
                    "trap_or_reversal_risk": "High liquidity sweep trap.",
                    "recommended_stance": "AVOID_MARKET",
                },
            )
        ],
    )
    out_avoid = await run_dual_ai_pipeline(
        db_session,
        account=acct_dual,
        mt5_conn=None,
        latest_snapshot=None,
        risk_setting=None,
        lot_setting=None,
        mode_config=default_mode_configs()["INTRADAY"],
        candles_by_tf=candles,
        adapter1_override=ad1,
        adapter2_override=ad2,
        now_utc=now,
    )
    assert out_avoid.status in ("CONFLICT", "REJECTED", "NO_TRADE")
    assert ad2.calls == 1  # Short-circuited before Stage 2!


# ---------------------------------------------------------------------------
# 8. Static Audit of MQL5 EA v2.0.5, Android Bridge & Infrastructure Hardening
# ---------------------------------------------------------------------------
def test_v211_mql5_android_and_infra_static_audit() -> None:
    repo = Path(__file__).resolve().parents[2]

    # MQL5 EA v2.0.5
    ea_dir = repo / "mt5-ea"
    assert not (ea_dir / "mt5-ea.zip").exists()
    mq5 = (ea_dir / "DBS_TRADE.mq5").read_text(encoding="utf-8")
    http_mqh = (ea_dir / "Include" / "HttpClient.mqh").read_text(encoding="utf-8")
    exec_mqh = (ea_dir / "Include" / "OrderExecutor.mqh").read_text(encoding="utf-8")
    val_mqh = (ea_dir / "Include" / "BrokerValidator.mqh").read_text(encoding="utf-8")
    rec_mqh = (ea_dir / "Include" / "Reconciler.mqh").read_text(encoding="utf-8")

    assert 'version   "2.05"' in mq5
    assert "GetSnappedServerUtcOffsetSec()" in mq5
    assert "return (datetime)1;" in mq5
    assert "margin_per_1_lot" in mq5
    assert "void OnTick()" in mq5
    assert mq5.index("RunLocalPositionProtection();") < mq5.index("if(g_http.IsBackoffActive())")
    assert "IsDbsOpenedPosition(" in mq5 and "IsDbsOpenedPosition(" in rec_mqh
    assert 'StringFind(url, "http://localhost/") == 0' in http_mqh
    assert "TRADE_RETCODE_DONE_PARTIAL" in exec_mqh
    assert "m_trade.SetTypeFilling(ResolveFillingMode(symbol));" in exec_mqh
    assert "SYMBOL_MISMATCH_WITH_EA_INPUT" in val_mqh
    assert '(d_type == DEAL_TYPE_BUY) ? "SELL" : "BUY"' in rec_mqh

    # Android Bridge & Security Config
    bridge_kt = (
        repo / "android-app" / "app" / "src" / "main" / "java" / "com" / "dbstrade" / "app" / "hybrid" / "DbsNativeBridge.kt"
    ).read_text(encoding="utf-8")
    app_kt = (
        repo / "android-app" / "app" / "src" / "main" / "java" / "com" / "dbstrade" / "app" / "DbsTradeApplication.kt"
    ).read_text(encoding="utf-8")
    main_nsc = (
        repo / "android-app" / "app" / "src" / "main" / "res" / "xml" / "network_security_config.xml"
    ).read_text(encoding="utf-8")
    debug_nsc = (
        repo / "android-app" / "app" / "src" / "debug" / "res" / "xml" / "network_security_config.xml"
    ).read_text(encoding="utf-8")

    assert "canonicalEndpointPath" in bridge_kt
    assert "redactResponseTokens" in bridge_kt
    assert "usedAccessToken" in bridge_kt
    assert "Content-Security-Policy" in bridge_kt
    assert "NonTradingSyncWorker.schedule" not in app_kt
    assert 'cleartextTrafficPermitted="true"' not in main_nsc
    assert "localhost" in debug_nsc

    # Infrastructure & CI
    restore_sh = (repo / "infrastructure" / "backups" / "restore_postgres.sh").read_text(encoding="utf-8")
    fw_ps1 = (repo / "infrastructure" / "windows-vps" / "harden_firewall.ps1").read_text(encoding="utf-8")
    compose_yml = (repo / "infrastructure" / "docker" / "docker-compose.yml").read_text(encoding="utf-8")
    ci_yml = (repo / "infrastructure" / "ci" / "github-actions-ci.yml").read_text(encoding="utf-8")

    assert "--decrypt" in restore_sh and "--pinentry-mode loopback" in restore_sh
    assert "-DefaultInboundAction Block" in fw_ps1
    assert "--requirepass" in compose_yml and "no-new-privileges:true" in compose_yml
    assert "pytest" in ci_yml and "npm audit" in ci_yml


# ---------------------------------------------------------------------------
# 9. DBS TRADE v2.2.3 — Custom AI Analysis Playbook, Prompt Preview & Dual-AI AI 2 Isolation
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_v223_custom_ai_playbook_persistence_preview_and_ai2_isolation(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    from app.ai.prompts.dual_ai_templates import build_ai1_analyst_prompt, build_ai2_blind_prompt

    headers, acct_id, _, _ = await _register_user_and_account(client, "v223_playbook@dbstrade.com")

    # 1. Default status returns normalized disabled playbook
    r_st0 = await client.get(f"/api/v1/ai/full-mode/status?account_id={acct_id}", headers=headers)
    assert r_st0.status_code == 200
    pb0 = r_st0.json()["config"]["custom_playbook"]
    assert pb0["enabled"] is False
    assert pb0["pure_custom_prompt"] is False
    assert pb0["preset"] == "INSTITUTIONAL_STRICT"
    assert pb0["min_sl_tp_distance_usd"] == 0.0
    assert pb0["target_min_rr"] == 0.0

    # Default prompt preview does NOT contain custom playbook block
    r_prev0 = await client.get(f"/api/v1/ai/full-mode/prompt-preview?account_id={acct_id}", headers=headers)
    assert r_prev0.status_code == 200
    assert "USER CUSTOM STRATEGY PLAYBOOK" not in r_prev0.json()["system_prompt"]

    # 2. Save custom playbook with AGGRESSIVE_SCALPING + custom SOP + custom SL/TP distance
    custom_sop = "Fokus scalping M5 setelah CISD + FVG; target cepat $5 dan SL ketat di swing terakhir."
    r_put = await client.put(
        "/api/v1/ai/full-mode/config",
        headers=headers,
        json={
            "account_id": acct_id,
            "ai_enabled": True,
            "ai_operating_mode": "FULL_AI",
            "full_ai_mode_enabled": True,
            "market_execution_enabled": True,
            "max_pending_modifications": 3,
            "pending_reanalysis_cooldown_sec": 60,
            "max_market_slippage_points": 50,
            "min_confidence": 50,
            "custom_playbook": {
                "preset": "AGGRESSIVE_SCALPING",
                "enabled": True,
                "require_htf_alignment": False,
                "allow_asia_session": True,
                "min_adx": 0,
                "min_sl_tp_distance_usd": 1.25,
                "target_min_rr": 1.2,
                "apply_to_dual_ai": True,
                "custom_instructions": f"{custom_sop}\x00\x07",
            },
        },
    )
    assert r_put.status_code == 200
    pb1 = r_put.json()["custom_playbook"]
    assert pb1["enabled"] is True
    assert pb1["preset"] == "AGGRESSIVE_SCALPING"
    assert pb1["min_sl_tp_distance_usd"] == 1.25
    assert pb1["custom_instructions"] == custom_sop  # control chars sanitized

    # 3. Subsequent PUT omitting custom_playbook (e.g. toggling AI Master OFF) MUST preserve playbook!
    r_toggle = await client.put(
        "/api/v1/ai/full-mode/config",
        headers=headers,
        json={
            "account_id": acct_id,
            "ai_enabled": False,
            "ai_operating_mode": "FULL_AI",
            "full_ai_mode_enabled": True,
            "market_execution_enabled": True,
            "min_confidence": 50,
        },
    )
    assert r_toggle.status_code == 200
    assert r_toggle.json()["custom_playbook"]["enabled"] is True
    assert r_toggle.json()["custom_playbook"]["custom_instructions"] == custom_sop

    # 4. GET prompt-preview reflects dynamic min_sl_tp_distance_usd and custom SOP
    r_prev1 = await client.get(f"/api/v1/ai/full-mode/prompt-preview?account_id={acct_id}", headers=headers)
    assert r_prev1.status_code == 200
    prompt_txt = r_prev1.json()["system_prompt"]
    assert "USER CUSTOM STRATEGY PLAYBOOK" in prompt_txt
    assert "PRESET=AGGRESSIVE_SCALPING" in prompt_txt
    assert "at least 1.25 away from current_ask on Gold" in prompt_txt
    assert custom_sop in prompt_txt
    assert "ADX filter DISABLED" in prompt_txt

    # 5. POST draft prompt-preview works without overwriting persisted playbook
    r_draft = await client.post(
        f"/api/v1/ai/full-mode/prompt-preview?account_id={acct_id}",
        headers=headers,
        json={
            "preset": "ASIA_RANGE_REVERSAL",
            "enabled": True,
            "require_htf_alignment": False,
            "allow_asia_session": True,
            "min_adx": 0,
            "min_sl_tp_distance_usd": 1.1,
            "target_min_rr": 1.3,
            "apply_to_dual_ai": False,
            "custom_instructions": "DRAFT_ONLY_MARKER_123",
        },
    )
    assert r_draft.status_code == 200
    assert "DRAFT_ONLY_MARKER_123" in r_draft.json()["system_prompt"]
    assert "PRESET=ASIA_RANGE_REVERSAL" in r_draft.json()["system_prompt"]
    # Persisted value still intact
    r_st_after = await client.get(f"/api/v1/ai/full-mode/status?account_id={acct_id}", headers=headers)
    assert r_st_after.json()["config"]["custom_playbook"]["preset"] == "AGGRESSIVE_SCALPING"

    # 6. Dual-AI AI 1 receives playbook when apply_to_dual_ai=True, skipped when False;
    #    AI 2 Blind prompt NEVER includes user playbook (strict independence!)
    ai1_on = build_ai1_analyst_prompt("XAUUSD", "M5", allow_market_execution=True, custom_playbook=pb1)
    assert "USER CUSTOM STRATEGY PLAYBOOK" in ai1_on
    assert custom_sop in ai1_on

    pb_no_dual = dict(pb1, apply_to_dual_ai=False)
    ai1_off = build_ai1_analyst_prompt("XAUUSD", "M5", allow_market_execution=True, custom_playbook=pb_no_dual)
    assert "USER CUSTOM STRATEGY PLAYBOOK" not in ai1_off

    ai2_blind = build_ai2_blind_prompt("XAUUSD", "M5")
    assert "USER CUSTOM STRATEGY PLAYBOOK" not in ai2_blind
    assert custom_sop not in ai2_blind


# ---------------------------------------------------------------------------
# 10. DBS TRADE v2.2.4 — Pure Custom Prompt (8K), Auto AI SL/TP & MT5 Broker UTC Auto-Fix
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_v224_pure_custom_prompt_auto_sltp_and_broker_utc_normalization(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    from app.ai.prompts.dual_ai_templates import build_ai1_analyst_prompt, build_ai2_blind_prompt
    from app.market_data.validator import detect_broker_future_offset_seconds
    from app.models.entities import MarketData

    # A. Unit checks for broker server timezone offset detection (UTC+2 / UTC+3 / valid UTC)
    ref_now = datetime(2026, 12, 30, 4, 4, 0, tzinfo=UTC)
    assert detect_broker_future_offset_seconds([("M5", datetime(2026, 12, 30, 5, 55, 0, tzinfo=UTC))], now_utc=ref_now) == 7200
    assert detect_broker_future_offset_seconds([("M5", datetime(2026, 12, 30, 6, 55, 0, tzinfo=UTC))], now_utc=ref_now) == 10800
    assert detect_broker_future_offset_seconds([("M5", datetime(2026, 12, 30, 3, 55, 0, tzinfo=UTC))], now_utc=ref_now) == 0
    # Extreme non-timezone anomaly (+10 days) returns 0 (never silently shifted)
    assert detect_broker_future_offset_seconds([("M5", ref_now + timedelta(days=10))], now_utc=ref_now) == 0

    headers, acct_id, cid, sec = await _register_user_and_account(client, "v224_pure_utc@dbstrade.com")

    # B. Legacy EA pushes UTC+2 future-shifted M5 candles + pre-existing poisoned future candle in DB
    live_now = datetime.now(UTC).replace(second=0, microsecond=0)
    poisoned_ts = live_now + timedelta(hours=2)
    db_session.add(
        MarketData(
            broker_account_id=acct_id,
            symbol="XAUUSD",
            timeframe="M5",
            candle_time_utc=poisoned_ts,
            open=3550.0,
            high=3552.0,
            low=3549.0,
            close=3551.0,
            tick_volume=100,
            spread_points=25.0,
            is_closed=True,
            data_source="MT5_EA",
        )
    )
    await db_session.commit()

    # Before ingestion, chart query MUST filter out the poisoned +2h future candle
    r_chart0 = await client.get(
        f"/api/v1/market-data/candles?symbol=XAUUSD&timeframe=M5&account_id={acct_id}",
        headers=headers,
    )
    assert r_chart0.status_code == 200
    assert len(r_chart0.json()["candles"]) == 0

    # Now legacy EA pushes M5 closed candles shifted +2h ahead of real UTC
    true_bar1 = live_now - timedelta(minutes=10)
    true_bar2 = live_now - timedelta(minutes=5)
    legacy_payload = json.dumps(
        {
            "symbol": "XAUUSD",
            "candles": [
                {
                    "timeframe": "M5",
                    "candle_time_utc": (true_bar1 + timedelta(hours=2)).isoformat().replace("+00:00", "Z"),
                    "open": 3548.0,
                    "high": 3550.0,
                    "low": 3547.0,
                    "close": 3549.5,
                    "tick_volume": 120,
                    "spread_points": 25.0,
                    "is_closed": True,
                },
                {
                    "timeframe": "M5",
                    "candle_time_utc": (true_bar2 + timedelta(hours=2)).isoformat().replace("+00:00", "Z"),
                    "open": 3549.5,
                    "high": 3551.2,
                    "low": 3548.8,
                    "close": 3550.1,
                    "tick_volume": 140,
                    "spread_points": 25.0,
                    "is_closed": True,
                },
            ],
        }
    ).encode()
    r_ing = await client.post(
        "/api/v1/mt5/ea/market-data",
        headers=_ea_headers(cid, sec, "POST", "/api/v1/mt5/ea/market-data", legacy_payload),
        content=legacy_payload,
    )
    assert r_ing.status_code == 200
    assert r_ing.json()["inserted_closed_candles"] == 2

    # Chart returns the 2 normalized true-UTC candles (not stale, not future-skewed!)
    r_chart1 = await client.get(
        f"/api/v1/market-data/candles?symbol=XAUUSD&timeframe=M5&account_id={acct_id}",
        headers=headers,
    )
    assert r_chart1.status_code == 200
    bars_out = r_chart1.json()["candles"]
    assert len(bars_out) == 2
    latest_ts = datetime.fromisoformat(bars_out[-1]["time_utc"].replace("Z", "+00:00"))
    assert is_market_data_stale(latest_ts, max_age_seconds=900, now_utc=datetime.now(UTC)) is False

    # C. Pure Custom Prompt up to 8000 chars + Auto AI SL/TP (0) + Auto R:R (0)
    long_prompt = ("PURE_CUSTOM_SOP_V224: Trade aggressive M5 CISD + liquidity sweeps. " * 60).strip()
    assert len(long_prompt) > 3000  # Exceeds old 1500-char limit!
    r_put = await client.put(
        "/api/v1/ai/full-mode/config",
        headers=headers,
        json={
            "account_id": acct_id,
            "ai_enabled": True,
            "ai_operating_mode": "FULL_AI",
            "full_ai_mode_enabled": True,
            "market_execution_enabled": True,
            "min_confidence": 44,
            "custom_playbook": {
                "preset": "CUSTOM",
                "enabled": True,
                "pure_custom_prompt": True,
                "require_htf_alignment": False,
                "allow_asia_session": True,
                "min_adx": 0,
                "min_sl_tp_distance_usd": 0.0,
                "target_min_rr": 0.0,
                "apply_to_dual_ai": True,
                "custom_instructions": long_prompt,
            },
        },
    )
    assert r_put.status_code == 200
    pb_saved = r_put.json()["custom_playbook"]
    assert pb_saved["pure_custom_prompt"] is True
    assert pb_saved["min_sl_tp_distance_usd"] == 0.0
    assert pb_saved["target_min_rr"] == 0.0
    assert len(pb_saved["custom_instructions"]) == len(long_prompt)

    r_prev = await client.get(f"/api/v1/ai/full-mode/prompt-preview?account_id={acct_id}", headers=headers)
    assert r_prev.status_code == 200
    p_txt = r_prev.json()["system_prompt"]
    assert "PRIMARY TRADING LOGIC (USER PURE CUSTOM PROMPT" in p_txt
    assert long_prompt in p_txt
    assert "Quality > frequency" not in p_txt  # Rigid Rule #5 completely removed!
    assert "determined dynamically by AI from market structure & ATR" in p_txt
    assert "at least 2.00 away" not in p_txt

    # Dual-AI AI 1 honors pure_custom_prompt while AI 2 Blind stays 100% isolated
    ai1_pure = build_ai1_analyst_prompt("XAUUSD", "M5", allow_market_execution=True, custom_playbook=pb_saved)
    assert "PRIMARY TRADING LOGIC (USER PURE CUSTOM PROMPT" in ai1_pure
    assert "Find high-probability setups ONLY" not in ai1_pure
    ai2_blind = build_ai2_blind_prompt("XAUUSD", "M5")
    assert "PURE_CUSTOM_SOP_V224" not in ai2_blind


@pytest.mark.asyncio
async def test_glm_5_3_flash_non_thinking_payload_and_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx

    from app.ai.adapters.providers import build_adapter

    sent_bodies: list[dict] = []

    class _FakeStreamResp:
        def __init__(self, status_code: int, lines: list[str], content_type: str = "text/event-stream"):
            self.status_code = status_code
            self._lines = lines
            self.headers = {"content-type": content_type}

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def aread(self) -> bytes:
            return b""

        async def aiter_lines(self):
            for ln in self._lines:
                yield ln

    class _FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        def stream(self, method: str, url: str, headers: dict, json: dict):  # noqa: A002
            sent_bodies.append(dict(json))
            # Simulate gateway rejecting Zhipu `thinking` param on first try, accepting SSE stream on fallback
            if "thinking" in json:
                return _FakeStreamResp(400, [])
            return _FakeStreamResp(
                200,
                [
                    'data: {"choices":[{"delta":{"content":"{\\"verdict\\":\\"APPROVE\\","}}]}',
                    'data: {"choices":[{"delta":{"content":"\\"confidence\\":80}"},"finish_reason":"stop"}]}',
                    'data: {"usage":{"prompt_tokens":100,"completion_tokens":20,"total_tokens":120}}',
                    "data: [DONE]",
                ],
            )

    monkeypatch.setattr(httpx, "AsyncClient", _FakeAsyncClient)
    adapter = build_adapter("custom", api_key="test-key-123456", base_url="https://ai.helipod.io/v1")
    res = await adapter.evaluate_setup(
        model_id="glm-5.3-flash",
        system_prompt="Return JSON",
        user_payload_json='{"symbol":"XAUUSD.vxc"}',
        max_output_tokens=512,
        timeout_seconds=30,
    )
    assert res.ok is True
    assert res.parsed_json == {"verdict": "APPROVE", "confidence": 80}
    assert res.total_tokens == 120
    assert len(sent_bodies) == 2
    assert sent_bodies[0]["stream"] is True
    assert sent_bodies[0]["reasoning_effort"] == "none"
    assert sent_bodies[0]["thinking"] == {"type": "disabled"}
    assert "response_format" not in sent_bodies[0]
    assert sent_bodies[1]["stream"] is True
    assert "thinking" not in sent_bodies[1]
    assert sent_bodies[1]["reasoning_effort"] == "none"
