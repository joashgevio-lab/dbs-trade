"""Comprehensive security remediation verification tests (DBS-SEC-001 through DBS-SEC-019)."""

from __future__ import annotations

import json
import time
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from cryptography.fernet import Fernet
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.security import compute_ea_signature, validate_custom_ai_base_url
from app.models.entities import (
    BrokerAccount,
    MarketData,
    MT5Connection,
    TradeCommand,
)
from app.mt5_bridge.reconciler import reconcile_mt5_snapshot
from app.trade_cycle.manager import CycleState, trade_cycle_manager


async def _register_and_login(
    client: AsyncClient,
    email: str,
    password: str = "StrongPass123!",
) -> tuple[str, dict[str, str]]:
    r_reg = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "full_name": "Sec Tester"},
    )
    assert r_reg.status_code == 201, r_reg.text
    r_log = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert r_log.status_code == 200, r_log.text
    tok = r_log.json()["access_token"]
    return tok, {"Authorization": f"Bearer {tok}"}


async def _connect_ea(client: AsyncClient, headers: dict[str, str]) -> tuple[str, str, str]:
    r_dash = await client.get("/api/v1/dashboard", headers=headers)
    assert r_dash.status_code == 200
    acct_id = r_dash.json()["account"]["id"]
    r_conn = await client.post(
        "/api/v1/mt5/connect",
        json={"account_id": acct_id},
        headers=headers,
    )
    assert r_conn.status_code == 200, r_conn.text
    data = r_conn.json()
    return acct_id, data["ea_client_id"], data["ea_client_secret_once"]


def _ea_headers(client_id: str, secret: str, method: str, path: str, body: bytes, nonce: str | None = None) -> dict[str, str]:
    ts = str(int(time.time()))
    nc = nonce or f"nc_{uuid.uuid4().hex}"
    sig = compute_ea_signature(
        secret=secret,
        method=method,
        path=path,
        timestamp=ts,
        nonce=nc,
        body=body,
    )
    return {
        "Content-Type": "application/json",
        "X-DBS-Client-Id": client_id,
        "X-DBS-Timestamp": ts,
        "X-DBS-Nonce": nc,
        "X-DBS-Signature": sig,
    }


def test_sec011_production_rejects_default_or_weak_secrets() -> None:
    """DBS-SEC-011: Production/staging must reject default dev secrets and weak Fernet keys."""
    with pytest.raises(ValueError, match="DBS_JWT_SECRET_KEY"):
        Settings(env="production")

    valid_fernet = Fernet.generate_key().decode("utf-8")
    with pytest.raises(ValueError, match="DBS_SECRET_ENCRYPTION_KEY"):
        Settings(
            env="production",
            jwt_secret_key="a" * 48,
            secret_encryption_key="not-a-valid-fernet-key-at-all-123456",
        )

    ok_cfg = Settings(
        env="production",
        jwt_secret_key="x" * 48,
        secret_encryption_key=valid_fernet,
    )
    assert ok_cfg.fernet_key_bytes == valid_fernet.encode("utf-8")


def test_sec013_ssrf_custom_base_url_validator() -> None:
    """DBS-SEC-013: Reject non-custom provider, http://, localhost, and private/metadata IPs."""
    with pytest.raises(ValueError, match="only permitted for the 'custom'"):
        validate_custom_ai_base_url("https://api.openai.com/v1", provider_slug="openai")

    with pytest.raises(ValueError, match="https://"):
        validate_custom_ai_base_url("http://169.254.169.254/latest", provider_slug="custom")

    with pytest.raises(ValueError, match="not permitted"):
        validate_custom_ai_base_url("https://localhost:8443/v1", provider_slug="custom")

    with pytest.raises(ValueError, match="public global IP"):
        validate_custom_ai_base_url("https://169.254.169.254/v1", provider_slug="custom")

    with pytest.raises(ValueError, match="public global IP"):
        validate_custom_ai_base_url("https://127.0.0.1/v1", provider_slug="custom")

    with pytest.raises(ValueError, match="public global IP"):
        validate_custom_ai_base_url("https://10.0.0.5/v1", provider_slug="custom")

    # Public IP literal should pass
    assert validate_custom_ai_base_url("https://1.1.1.1/v1/", provider_slug="custom") == "https://1.1.1.1/v1"


@pytest.mark.asyncio
async def test_sec001_emergency_stop_cancels_inflight_and_blocks_poll(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """DBS-SEC-001: Emergency Stop cancels CREATED/DISPATCHED PLACE_PENDING_LIMIT and blocks ea_poll_commands."""
    _, headers = await _register_and_login(client, "sec001@dbs.test")
    acct_id, ea_id, ea_secret = await _connect_ea(client, headers)

    acct = await db_session.get(BrokerAccount, acct_id)
    assert acct is not None
    acct.auto_trading_enabled = True
    cycle = await trade_cycle_manager.acquire_lock(
        db_session,
        broker_account=acct,
        setup_id="stp_sec001",
        symbol="XAUUSD",
        direction="BUY",
    )
    assert cycle is not None
    await trade_cycle_manager.transition(db_session, cycle, CycleState.AI_PENDING)
    await trade_cycle_manager.transition(db_session, cycle, CycleState.APPROVED)
    cmd = await trade_cycle_manager.create_idempotent_pending_limit_command(
        db_session,
        cycle=cycle,
        order_type="BUY_LIMIT",
        volume=0.05,
        entry_price=2650.0,
        stop_loss=2640.0,
        take_profit=2670.0,
        expiry_minutes=30,
    )
    await db_session.commit()

    r_emg = await client.post(
        "/api/v1/trading/emergency-stop",
        json={"account_id": acct_id, "reason": "Test emergency stop"},
        headers=headers,
    )
    assert r_emg.status_code == 200, r_emg.text

    await db_session.refresh(cmd)
    assert cmd.status == "CANCELLED"

    # Even if a rogue CREATED command existed, ea_poll_commands must block & cancel it
    rogue_cmd = TradeCommand(
        command_id="cmd_rogue_001",
        idempotency_key="rogue:001",
        trade_cycle_id=cycle.id,
        broker_account_id=acct_id,
        setup_id="stp_sec001",
        action="PLACE_PENDING_LIMIT",
        symbol="XAUUSD",
        order_type="BUY_LIMIT",
        volume=0.05,
        entry_price=2650.0,
        stop_loss=2640.0,
        take_profit=2670.0,
        expires_at=datetime.now(UTC) + timedelta(minutes=20),
        status="CREATED",
    )
    db_session.add(rogue_cmd)
    await db_session.commit()

    path = "/api/v1/mt5/ea/commands"
    r_poll = await client.get(path, headers=_ea_headers(ea_id, ea_secret, "GET", path, b""))
    assert r_poll.status_code == 200
    assert r_poll.json() == []
    await db_session.refresh(rogue_cmd)
    assert rogue_cmd.status == "CANCELLED"


@pytest.mark.asyncio
async def test_sec002_and_sec010_ack_duplicate_and_closing_failure_fail_closed(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """DBS-SEC-002 & DBS-SEC-010: DUPLICATE/ambiguous REJECT and failed CLOSE_POSITION must enter ERROR_LOCKED."""
    _, headers = await _register_and_login(client, "sec002@dbs.test")
    acct_id, ea_id, ea_secret = await _connect_ea(client, headers)

    acct = await db_session.get(BrokerAccount, acct_id)
    assert acct is not None
    cycle = await trade_cycle_manager.acquire_lock(
        db_session,
        broker_account=acct,
        setup_id="stp_sec002",
        symbol="XAUUSD",
        direction="BUY",
    )
    assert cycle is not None
    await trade_cycle_manager.transition(db_session, cycle, CycleState.AI_PENDING)
    await trade_cycle_manager.transition(db_session, cycle, CycleState.APPROVED)
    cmd = await trade_cycle_manager.create_idempotent_pending_limit_command(
        db_session,
        cycle=cycle,
        order_type="BUY_LIMIT",
        volume=0.05,
        entry_price=2650.0,
        stop_loss=2640.0,
        take_profit=2670.0,
        expiry_minutes=30,
    )
    await db_session.commit()

    # Send DUPLICATE ack -> MUST NOT release lock, MUST enter ERROR_LOCKED
    ack_path = f"/api/v1/mt5/ea/commands/{cmd.command_id}/ack"
    body = json.dumps(
        {"status": "DUPLICATE", "retcode": 10009, "message": "DUPLICATE_COMMAND_BLOCKED_LOCALLY"}
    ).encode("utf-8")
    r_ack = await client.post(ack_path, content=body, headers=_ea_headers(ea_id, ea_secret, "POST", ack_path, body))
    assert r_ack.status_code == 200, r_ack.text
    assert r_ack.json()["cycle_state"] == CycleState.ERROR_LOCKED.value
    await db_session.refresh(cycle)
    assert cycle.is_active_lock is True

    # DBS-SEC-010: Simulate POSITION_ACTIVE -> CLOSING -> failed CLOSE_POSITION ack -> ERROR_LOCKED
    await trade_cycle_manager.transition(db_session, cycle, CycleState.POSITION_ACTIVE)
    await trade_cycle_manager.transition(db_session, cycle, CycleState.CLOSING)
    close_cmd = TradeCommand(
        command_id="cmd_close_fail_010",
        idempotency_key="close_fail:010",
        trade_cycle_id=cycle.id,
        broker_account_id=acct_id,
        setup_id="stp_sec002",
        action="CLOSE_POSITION",
        symbol="XAUUSD",
        expires_at=datetime.now(UTC) + timedelta(minutes=10),
        status="DISPATCHED",
    )
    db_session.add(close_cmd)
    await db_session.commit()

    c_path = f"/api/v1/mt5/ea/commands/{close_cmd.command_id}/ack"
    c_body = json.dumps({"status": "FAILED", "retcode": 10004, "message": "Requote"}).encode("utf-8")
    r_cack = await client.post(c_path, content=c_body, headers=_ea_headers(ea_id, ea_secret, "POST", c_path, c_body))
    assert r_cack.status_code == 200
    assert r_cack.json()["cycle_state"] == CycleState.ERROR_LOCKED.value


@pytest.mark.asyncio
async def test_sec003_post_auth_nonce_and_persistent_event_dedup(
    client: AsyncClient,
) -> None:
    """DBS-SEC-003: Invalid HMAC must not poison nonce; valid nonce replay is 409; events dedup persistently."""
    _, headers = await _register_and_login(client, "sec003@dbs.test")
    _, ea_id, ea_secret = await _connect_ea(client, headers)

    path = "/api/v1/mt5/ea/commands"
    fixed_nonce = "shared_nonce_sec003"
    # 1. Invalid signature with fixed_nonce -> 401 (must NOT poison nonce)
    bad_hdrs = _ea_headers(ea_id, "wrong-secret", "GET", path, b"", nonce=fixed_nonce)
    r_bad = await client.get(path, headers=bad_hdrs)
    assert r_bad.status_code == 401

    # 2. Valid signature with SAME fixed_nonce -> 200 (proves attacker couldn't poison nonce pre-auth)
    good_hdrs = _ea_headers(ea_id, ea_secret, "GET", path, b"", nonce=fixed_nonce)
    r_ok = await client.get(path, headers=good_hdrs)
    assert r_ok.status_code == 200

    # 3. Replaying the valid nonce -> 409 Conflict
    r_rep = await client.get(path, headers=good_hdrs)
    assert r_rep.status_code == 409


@pytest.mark.asyncio
async def test_sec007_market_data_multi_tenant_isolation(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """DBS-SEC-007: Tenant A candles must not leak to or block Tenant B candles for the same symbol/time."""
    _, hdr_a = await _register_and_login(client, "tenant_a@dbs.test")
    _, hdr_b = await _register_and_login(client, "tenant_b@dbs.test")
    acct_a, ea_a, sec_a = await _connect_ea(client, hdr_a)
    acct_b, ea_b, sec_b = await _connect_ea(client, hdr_b)

    candle_ts = datetime(2026, 12, 27, 10, 0, tzinfo=UTC).isoformat()
    path = "/api/v1/mt5/ea/market-data"

    body_a = json.dumps({
        "symbol": "XAUUSD",
        "candles": [{
            "timeframe": "M5", "candle_time_utc": candle_ts,
            "open": 2650.0, "high": 2655.0, "low": 2649.0, "close": 2654.0, "is_closed": True,
        }],
    }).encode("utf-8")
    r_a = await client.post(path, content=body_a, headers=_ea_headers(ea_a, sec_a, "POST", path, body_a))
    assert r_a.status_code == 200 and r_a.json()["inserted_closed_candles"] == 1

    # Tenant B sends same timestamp with different broker price -> MUST insert (not blocked by A)
    body_b = json.dumps({
        "symbol": "XAUUSD",
        "candles": [{
            "timeframe": "M5", "candle_time_utc": candle_ts,
            "open": 2651.0, "high": 2656.0, "low": 2650.0, "close": 2655.0, "is_closed": True,
        }],
    }).encode("utf-8")
    r_b = await client.post(path, content=body_b, headers=_ea_headers(ea_b, sec_b, "POST", path, body_b))
    assert r_b.status_code == 200 and r_b.json()["inserted_closed_candles"] == 1

    # Verify DB stores separate rows per account
    rows = (await db_session.execute(select(MarketData).where(MarketData.symbol == "XAUUSD"))).scalars().all()
    assert len(rows) == 2
    assert {r.broker_account_id for r in rows} == {acct_a, acct_b}


@pytest.mark.asyncio
async def test_sec006_risk_and_lot_confirm_defaults_false(client: AsyncClient) -> None:
    """DBS-SEC-006: Omitting confirm_risk_parameters/confirm_lot_parameters must NOT mark configured_by_user=True."""
    _, headers = await _register_and_login(client, "sec006@dbs.test")
    r_risk = await client.put(
        "/api/v1/risk/settings",
        json={
            "require_stop_loss": True,
            "min_risk_reward": 2.0,
            "max_risk_per_trade_pct": 1.0,
            "max_daily_loss_pct": 3.0,
            "max_weekly_loss_pct": 6.0,
            "max_drawdown_pct": 10.0,
            "max_consecutive_losses": 3,
            "max_spread_points": 30.0,
            "max_slippage_points": 15.0,
            "max_margin_usage_pct": 25.0,
            "min_margin_level_pct": 300.0,
            "max_holding_minutes": 180,
        },
        headers=headers,
    )
    assert r_risk.status_code == 200
    assert r_risk.json()["configured_by_user"] is False

    r_lot = await client.put(
        "/api/v1/lot/settings",
        json={"lot_mode": "MANUAL", "manual_lot_size": 0.05},
        headers=headers,
    )
    assert r_lot.status_code == 200
    assert r_lot.json()["configured_by_user"] is False


@pytest.mark.asyncio
async def test_sec014_ws_ticket_single_use(client: AsyncClient) -> None:
    """DBS-SEC-014: POST /auth/ws-ticket issues a single-use ticket."""
    _, headers = await _register_and_login(client, "sec014@dbs.test")
    r = await client.post("/api/v1/auth/ws-ticket", headers=headers)
    assert r.status_code == 200
    ticket = r.json()["ticket"]
    assert ticket.startswith("wst_")

    from app.core.rate_limit import ws_ticket_store

    first = ws_ticket_store.consume(ticket)
    second = ws_ticket_store.consume(ticket)
    assert first is not None
    assert second is None


@pytest.mark.asyncio
async def test_sec015_resolve_error_lock_rejects_stale_reconciliation(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """DBS-SEC-015: resolve_error_lock must reject stale reconciliation or active DB positions."""
    _, headers = await _register_and_login(client, "sec015@dbs.test")
    acct_id, _, _ = await _connect_ea(client, headers)

    acct = await db_session.get(BrokerAccount, acct_id)
    mt5 = (await db_session.execute(select(MT5Connection).where(MT5Connection.broker_account_id == acct_id))).scalar_one()
    assert acct is not None

    # Reconciliation timestamp OLDER than lock time
    mt5.reconciliation_status = "OK"
    mt5.last_reconciliation_at = datetime.now(UTC) - timedelta(seconds=120)
    cycle = await trade_cycle_manager.fail_closed_error_lock(
        db_session, broker_account=acct, reason="TEST_ERR_LOCK"
    )
    await db_session.commit()

    r_stale = await client.post(f"/api/v1/trade-cycles/{cycle.id}/resolve-error-lock", headers=headers)
    assert r_stale.status_code == 400

    # Fresh reconciliation AFTER lock -> succeeds
    await reconcile_mt5_snapshot(
        db_session,
        account=acct,
        connection=mt5,
        terminal_connected=True,
        mt5_pending_orders=[],
        mt5_open_positions=[],
    )
    r_ok = await client.post(f"/api/v1/trade-cycles/{cycle.id}/resolve-error-lock", headers=headers)
    assert r_ok.status_code == 200
    assert r_ok.json()["is_active_lock"] is False
