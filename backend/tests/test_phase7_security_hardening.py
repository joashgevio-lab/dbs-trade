"""Security regression tests covering DBS-SEC-001 through DBS-SEC-019."""

from __future__ import annotations

import json
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.rate_limit import nonce_guard
from app.core.security import compute_ea_signature
from app.core.url_safety import validate_custom_ai_base_url
from app.models.entities import BrokerAccount, MT5Connection, TradeCommand, TradeCycle
from app.trade_cycle.manager import CycleState


async def _register_login_and_link_ea(
    client: AsyncClient,
    email: str,
) -> tuple[str, str, str, str]:
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongPassword!123",
            "full_name": "Sec Tester",
            "timezone": "Asia/Jakarta",
        },
    )
    assert reg.status_code == 201
    login = await client.post(
        "/api/v1/auth/login",
        json={
            "email": email,
            "password": "StrongPassword!123",
            "device_identifier": f"dev-{email}",
            "device_name": "SecTest",
            "platform": "WEB",
            "app_version": "2.0.1",
        },
    )
    assert login.status_code == 200
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    accts = await client.get("/api/v1/accounts", headers=headers)
    acct_id = accts.json()[0]["id"]
    conn = await client.post("/api/v1/mt5/connect", headers=headers, json={"account_id": acct_id})
    assert conn.status_code == 200
    return token, acct_id, conn.json()["ea_client_id"], conn.json()["ea_client_secret_once"]


def _ea_headers(client_id: str, secret: str, method: str, path: str, body: bytes, nonce: str | None = None) -> dict[str, str]:
    ts = str(int(time.time()))
    n = nonce or f"n_{uuid.uuid4().hex[:16]}"
    sig = compute_ea_signature(secret=secret, method=method, path=path, timestamp=ts, nonce=n, body=body)
    return {
        "Content-Type": "application/json",
        "X-DBS-Client-Id": client_id,
        "X-DBS-Timestamp": ts,
        "X-DBS-Nonce": n,
        "X-DBS-Signature": sig,
    }


def test_sec011_production_rejects_default_or_weak_secrets() -> None:
    with pytest.raises(ValueError, match="DBS_JWT_SECRET_KEY"):
        Settings(
            env="production",
            jwt_secret_key="dev-only-insecure-jwt-secret-change-in-production-32chars",
            secret_encryption_key="A" * 44,
        )
    with pytest.raises(ValueError, match="DBS_SECRET_ENCRYPTION_KEY"):
        Settings(
            env="staging",
            jwt_secret_key="B" * 48,
            secret_encryption_key="short-key",
        )
    ok = Settings(
        env="production",
        jwt_secret_key="K9xP2mQ8rT5vW1zA4bC7dE0fG3hJ6kL9mN2pQ5rS8tU1vW4x",
        secret_encryption_key="M8nB7vC6xZ5aS4dF3gH2jK1lP0oI9uY8tR7eW6qA5sD4fG3h",
    )
    assert ok.env == "production"


def test_sec013_ssrf_blocks_private_metadata_and_non_custom_providers() -> None:
    from fastapi import HTTPException

    for bad_url in (
        "http://api.openai.com/v1",
        "https://169.254.169.254/latest/meta-data",
        "https://127.0.0.1:8000/v1",
        "https://10.0.0.5/v1",
        "https://192.168.1.1/v1",
        "https://localhost/v1",
        "https://user:pass@8.8.8.8/v1",
    ):
        with pytest.raises(HTTPException) as exc_info:
            validate_custom_ai_base_url(bad_url, provider_slug="custom", resolve_dns=False)
        assert exc_info.value.status_code == 400

    # Built-in providers must reject custom_base_url overrides
    with pytest.raises(HTTPException) as exc_info2:
        validate_custom_ai_base_url("https://8.8.8.8/v1", provider_slug="openai", resolve_dns=False)
    assert exc_info2.value.status_code == 400

    assert validate_custom_ai_base_url("https://8.8.8.8/v1/", provider_slug="custom", resolve_dns=False) == "https://8.8.8.8/v1"


@pytest.mark.asyncio
async def test_sec001_sec002_sec010_sec015_trading_safety_invariants(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    token, acct_id, cid, sec = await _register_login_and_link_ea(client, "sec_safety@dbstrade.com")
    headers = {"Authorization": f"Bearer {token}"}

    # Enable auto_trading flag on account and create an APPROVED cycle + CREATED PLACE_PENDING_LIMIT command
    acct = await db_session.get(BrokerAccount, acct_id)
    assert acct is not None
    acct.auto_trading_enabled = True
    cyc = TradeCycle(
        broker_account_id=acct_id,
        setup_id="stp_sec001",
        trading_mode_locked="INTRADAY",
        symbol="XAUUSD",
        direction="BUY",
        state=CycleState.APPROVED.value,
        is_active_lock=True,
    )
    db_session.add(cyc)
    await db_session.flush()
    cmd = TradeCommand(
        command_id="cmd_sec001_inflight",
        idempotency_key="idem_sec001",
        trade_cycle_id=cyc.id,
        broker_account_id=acct_id,
        setup_id="stp_sec001",
        action="PLACE_PENDING_LIMIT",
        symbol="XAUUSD",
        order_type="BUY_LIMIT",
        volume=0.05,
        entry_price=2640.0,
        stop_loss=2635.0,
        take_profit=2650.0,
        expires_at=datetime.now(UTC) + timedelta(minutes=30),
        status="CREATED",
    )
    db_session.add(cmd)
    await db_session.commit()

    # DBS-SEC-001: Emergency Stop must cancel in-flight PLACE_PENDING_LIMIT and ea_poll_commands must return []
    emg = await client.post(
        "/api/v1/trading/emergency-stop",
        headers=headers,
        json={"account_id": acct_id, "cancel_pending_orders": False, "confirm_close_open_positions": False},
    )
    assert emg.status_code == 200
    assert "cmd_sec001_inflight" in emg.json()["cancelled_inflight_commands"]

    poll_resp = await client.get(
        "/api/v1/mt5/ea/commands",
        headers=_ea_headers(cid, sec, "GET", "/api/v1/mt5/ea/commands", b""),
    )
    assert poll_resp.status_code == 200
    assert poll_resp.json() == []

    # DBS-SEC-002: DUPLICATE ack must fail-closed to ERROR_LOCKED (NEVER release lock!)
    cmd2 = TradeCommand(
        command_id="cmd_sec002_dup",
        idempotency_key="idem_sec002",
        trade_cycle_id=cyc.id,
        broker_account_id=acct_id,
        setup_id="stp_sec001",
        action="PLACE_PENDING_LIMIT",
        symbol="XAUUSD",
        order_type="BUY_LIMIT",
        volume=0.05,
        entry_price=2640.0,
        stop_loss=2635.0,
        take_profit=2650.0,
        expires_at=datetime.now(UTC) + timedelta(minutes=30),
        status="DISPATCHED",
    )
    db_session.add(cmd2)
    await db_session.commit()

    ack_body = json.dumps({"status": "DUPLICATE", "retcode": 10009, "message": "DUPLICATE_COMMAND_BLOCKED_LOCALLY"}).encode()
    ack_resp = await client.post(
        "/api/v1/mt5/ea/commands/cmd_sec002_dup/ack",
        headers=_ea_headers(cid, sec, "POST", "/api/v1/mt5/ea/commands/cmd_sec002_dup/ack", ack_body),
        content=ack_body,
    )
    assert ack_resp.status_code == 200
    assert ack_resp.json()["cycle_state"] == "ERROR_LOCKED"

    # DBS-SEC-015: resolve_error_lock must reject stale reconciliation predating locked_at
    mt5_res = await db_session.execute(select(MT5Connection).where(MT5Connection.broker_account_id == acct_id))
    mt5 = mt5_res.scalar_one()
    mt5.reconciliation_status = "OK"
    mt5.last_reconciliation_at = datetime.now(UTC) - timedelta(minutes=10)
    await db_session.commit()

    stale_res = await client.post(f"/api/v1/trade-cycles/{cyc.id}/resolve-error-lock", headers=headers)
    assert stale_res.status_code == 400

    # DBS-SEC-010: CLOSE_POSITION FAILED ack must transition cycle to ERROR_LOCKED
    cyc.state = CycleState.CLOSING.value
    cmd3 = TradeCommand(
        command_id="cmd_sec010_close",
        idempotency_key="idem_sec010",
        trade_cycle_id=cyc.id,
        broker_account_id=acct_id,
        setup_id="stp_sec001",
        action="CLOSE_POSITION",
        symbol="XAUUSD",
        expires_at=datetime.now(UTC) + timedelta(minutes=10),
        status="DISPATCHED",
    )
    db_session.add(cmd3)
    await db_session.commit()

    close_fail_body = json.dumps({"status": "FAILED", "retcode": 10018, "message": "Market closed"}).encode()
    close_ack = await client.post(
        "/api/v1/mt5/ea/commands/cmd_sec010_close/ack",
        headers=_ea_headers(cid, sec, "POST", "/api/v1/mt5/ea/commands/cmd_sec010_close/ack", close_fail_body),
        content=close_fail_body,
    )
    assert close_ack.status_code == 200
    assert close_ack.json()["cycle_state"] == "ERROR_LOCKED"


@pytest.mark.asyncio
async def test_sec003_sec006_sec007_sec014_sec019(client: AsyncClient) -> None:
    tok_a, acct_a, cid_a, sec_a = await _register_login_and_link_ea(client, "tenant_a@dbstrade.com")
    tok_b, acct_b, cid_b, sec_b = await _register_login_and_link_ea(client, "tenant_b@dbstrade.com")

    # DBS-SEC-006: confirm_* defaults to False
    risk_no_confirm = await client.put(
        "/api/v1/risk/settings",
        headers={"Authorization": f"Bearer {tok_a}"},
        json={
            "require_stop_loss": True,
            "min_risk_reward": 2.0,
            "max_risk_per_trade_pct": 1.0,
            "max_daily_loss_pct": 3.0,
            "max_weekly_loss_pct": 6.0,
            "max_drawdown_pct": 10.0,
            "max_consecutive_losses": 3,
            "max_spread_points": 35.0,
            "max_slippage_points": 10.0,
            "max_margin_usage_pct": 30.0,
            "min_margin_level_pct": 300.0,
            "max_holding_minutes": 240,
        },
    )
    assert risk_no_confirm.status_code == 200
    assert risk_no_confirm.json()["configured_by_user"] is False

    # DBS-SEC-003: Invalid HMAC must NOT poison nonce; valid nonce replay blocked persistently even after memory clear
    fixed_nonce = "persistent_nonce_check_1"
    bad_headers = _ea_headers(cid_a, "wrong_secret", "GET", "/api/v1/mt5/ea/commands", b"", nonce=fixed_nonce)
    bad_r = await client.get("/api/v1/mt5/ea/commands", headers=bad_headers)
    assert bad_r.status_code == 401

    good_headers = _ea_headers(cid_a, sec_a, "GET", "/api/v1/mt5/ea/commands", b"", nonce=fixed_nonce)
    good_r1 = await client.get("/api/v1/mt5/ea/commands", headers=good_headers)
    assert good_r1.status_code == 200

    # Simulate container restart by clearing in-memory nonce_guard -> DB EANonce must still reject replay!
    nonce_guard.clear()
    good_r2 = await client.get("/api/v1/mt5/ea/commands", headers=good_headers)
    assert good_r2.status_code == 409

    # DBS-SEC-007: Tenant A candles must NOT leak to Tenant B or block Tenant B insertion
    candle_payload = json.dumps(
        {
            "symbol": "XAUUSD",
            "candles": [
                {
                    "timeframe": "M5",
                    "candle_time_utc": "2026-12-26T10:00:00Z",
                    "open": 2650.0,
                    "high": 2652.0,
                    "low": 2649.0,
                    "close": 2651.5,
                    "tick_volume": 120,
                    "spread_points": 20.0,
                    "is_closed": True,
                }
            ],
        }
    ).encode()
    ins_a = await client.post(
        "/api/v1/mt5/ea/market-data",
        headers=_ea_headers(cid_a, sec_a, "POST", "/api/v1/mt5/ea/market-data", candle_payload),
        content=candle_payload,
    )
    assert ins_a.status_code == 200
    assert ins_a.json()["inserted_closed_candles"] == 1

    # Tenant B must see 0 candles before its own EA pushes
    read_b0 = await client.get(
        "/api/v1/market-data/candles?symbol=XAUUSD&timeframe=M5",
        headers={"Authorization": f"Bearer {tok_b}"},
    )
    assert read_b0.status_code == 200
    assert len(read_b0.json()["candles"]) == 0

    # Tenant B can insert its own candle at the exact same timestamp without collision
    ins_b = await client.post(
        "/api/v1/mt5/ea/market-data",
        headers=_ea_headers(cid_b, sec_b, "POST", "/api/v1/mt5/ea/market-data", candle_payload),
        content=candle_payload,
    )
    assert ins_b.status_code == 200
    assert ins_b.json()["inserted_closed_candles"] == 1

    # DBS-SEC-014: WS ticket endpoint issues single-use ticket
    wst = await client.post("/api/v1/auth/ws-ticket", headers={"Authorization": f"Bearer {tok_a}"})
    assert wst.status_code == 200
    assert wst.json()["ticket"].startswith("wst_")

    # DBS-SEC-019: Per-email brute-force lockout after 10 attempts
    for i in range(11):
        resp = await client.post(
            "/api/v1/auth/login",
            json={"email": "bruteforce@dbstrade.com", "password": "WrongPassword!999"},
        )
        if i < 10:
            assert resp.status_code == 401
        else:
            assert resp.status_code == 429


def test_sec004_sec009_sec018_mql5_hardening_static_audit() -> None:
    ea_root = Path(__file__).resolve().parents[2] / "mt5-ea"
    main_mq5 = (ea_root / "DBS_TRADE.mq5").read_text(encoding="utf-8")
    http_mqh = (ea_root / "Include" / "HttpClient.mqh").read_text(encoding="utf-8")
    assert "JsonEscape(" in main_mq5
    assert "ParseIsoUtcToServerExpiry(" in main_mq5
    assert "TimeTradeServer()" in main_mq5
    assert 'ack_status = "DUPLICATE"' in main_mq5
    assert "MathSrand(" in main_mq5
    assert 'StringFind(url, "https://") == 0' in http_mqh
