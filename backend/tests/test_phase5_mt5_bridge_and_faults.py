"""Phase 5 & Fault Injection Tests: HMAC/Replay, EA Lifecycle, Partial Fill, Restart Reconciliation, Static EA Audit."""

from __future__ import annotations

import json
import time
import uuid
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.mt5_bridge import clear_processed_event_keys
from app.core.security import compute_ea_signature
from app.models.entities import BrokerAccount, TradeCycle
from app.trade_cycle.manager import CycleState, trade_cycle_manager


def _signed_headers(client_id: str, secret: str, method: str, path: str, body: bytes, nonce: str | None = None, ts: int | None = None) -> dict[str, str]:
    t_str = str(ts if ts is not None else int(time.time()))
    n_str = nonce or f"nonce-{uuid.uuid4().hex}"
    sig = compute_ea_signature(
        secret=secret,
        method=method,
        path=path,
        timestamp=t_str,
        nonce=n_str,
        body=body,
    )
    return {
        "Content-Type": "application/json",
        "X-DBS-Client-Id": client_id,
        "X-DBS-Timestamp": t_str,
        "X-DBS-Nonce": n_str,
        "X-DBS-Signature": sig,
    }


async def _setup_user_account_and_ea(client: AsyncClient) -> tuple[dict[str, str], str, str, str]:
    await client.post(
        "/api/v1/auth/register",
        json={"email": "eauser@dbstrade.com", "password": "StrongPassword!123", "full_name": "EA Tester"},
    )
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "eauser@dbstrade.com", "password": "StrongPassword!123"},
    )
    user_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    acct_resp = await client.post(
        "/api/v1/accounts",
        headers=user_headers,
        json={
            "label": "XAU Demo VPS",
            "broker_name": "MockMT5",
            "account_number": "777001",
            "server_name": "MockMT5-Demo",
            "environment": "DEMO",
            "active_symbol": "XAUUSD",
        },
    )
    account_id = acct_resp.json()["id"]
    conn_resp = await client.post("/api/v1/mt5/connect", headers=user_headers, json={"account_id": account_id})
    ea_client_id = conn_resp.json()["ea_client_id"]
    ea_secret = conn_resp.json()["ea_client_secret_once"]
    return user_headers, account_id, ea_client_id, ea_secret


@pytest.mark.asyncio
async def test_ea_hmac_auth_replay_and_timestamp_protection(client: AsyncClient):
    clear_processed_event_keys()
    _uh, _acct_id, ea_id, ea_secret = await _setup_user_account_and_ea(client)
    path = "/api/v1/mt5/ea/heartbeat"
    body = json.dumps(
        {
            "vps_hostname": "VPS-01",
            "terminal_connected": True,
            "balance": 10000.0,
            "equity": 10000.0,
            "free_margin": 10000.0,
        }
    ).encode()

    # 1. Valid signed request succeeds
    fixed_nonce = "unique-nonce-001"
    h1 = _signed_headers(ea_id, ea_secret, "POST", path, body, nonce=fixed_nonce)
    r1 = await client.post(path, content=body, headers=h1)
    assert r1.status_code == 200

    # 2. Replaying same nonce MUST be rejected (409)
    r_replay = await client.post(path, content=body, headers=h1)
    assert r_replay.status_code == 409

    # 3. Stale timestamp (>30s drift) MUST be rejected (401)
    h_stale = _signed_headers(ea_id, ea_secret, "POST", path, body, ts=int(time.time()) - 120)
    r_stale = await client.post(path, content=body, headers=h_stale)
    assert r_stale.status_code == 401

    # 4. Tampered signature MUST be rejected (401)
    h_bad = _signed_headers(ea_id, "wrong-secret", "POST", path, body)
    r_bad = await client.post(path, content=body, headers=h_bad)
    assert r_bad.status_code == 401


@pytest.mark.asyncio
async def test_full_ea_lifecycle_partial_fill_dedup_and_reconciliation(
    client: AsyncClient, db_session: AsyncSession
):
    clear_processed_event_keys()
    user_headers, account_id, ea_id, ea_secret = await _setup_user_account_and_ea(client)

    # Sync broker symbol specs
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
            "leverage": 100,
            "stops_level_points": 20,
        }
    ).encode()
    r_spec = await client.post(spec_path, content=spec_body, headers=_signed_headers(ea_id, ea_secret, "POST", spec_path, spec_body))
    assert r_spec.status_code == 200

    # Create an APPROVED cycle & BUY_LIMIT command directly via manager (with auto_trading enabled)
    acct = await db_session.get(BrokerAccount, account_id)
    assert acct is not None
    acct.auto_trading_enabled = True
    cycle = await trade_cycle_manager.acquire_lock(
        db_session, broker_account=acct, setup_id="stp_live_ea_01", symbol="XAUUSD", direction="BUY"
    )
    assert cycle is not None
    await trade_cycle_manager.transition(db_session, cycle, CycleState.AI_PENDING)
    await trade_cycle_manager.transition(db_session, cycle, CycleState.APPROVED)
    cmd = await trade_cycle_manager.create_idempotent_pending_limit_command(
        db_session,
        cycle=cycle,
        order_type="BUY_LIMIT",
        volume=0.05,
        entry_price=2640.0,
        stop_loss=2635.0,
        take_profit=2655.0,
        expiry_minutes=60,
    )
    await db_session.commit()

    # EA polls commands
    poll_path = "/api/v1/mt5/ea/commands"
    r_poll = await client.get(poll_path, headers=_signed_headers(ea_id, ea_secret, "GET", poll_path, b""))
    assert r_poll.status_code == 200
    cmds = r_poll.json()
    assert len(cmds) == 1
    assert cmds[0]["order_type"] == "BUY_LIMIT"

    # EA acks placed pending order -> ORDER_PENDING
    ack_path = f"/api/v1/mt5/ea/commands/{cmd.command_id}/ack"
    ack_body = json.dumps({"status": "EXECUTED", "retcode": 10009, "message": "Placed", "broker_order_ticket": 900101}).encode()
    r_ack = await client.post(ack_path, content=ack_body, headers=_signed_headers(ea_id, ea_secret, "POST", ack_path, ack_body))
    assert r_ack.status_code == 200
    assert r_ack.json()["cycle_state"] == "ORDER_PENDING"

    # Partial fill event -> POSITION_ACTIVE (and duplicate event deduplicated)
    evt_path = "/api/v1/mt5/ea/events"
    fill_body = json.dumps(
        {
            "event_idempotency_key": "evt_partial_900101",
            "event_type": "ORDER_PARTIAL",
            "symbol": "XAUUSD",
            "direction": "BUY",
            "broker_order_ticket": 900101,
            "broker_position_ticket": 900101,
            "volume": 0.03,
            "price": 2640.0,
            "sl": 2635.0,
            "tp": 2655.0,
            "remaining_open_positions": 1,
            "remaining_pending_orders": 1,
        }
    ).encode()
    r_ev1 = await client.post(evt_path, content=fill_body, headers=_signed_headers(ea_id, ea_secret, "POST", evt_path, fill_body))
    assert r_ev1.json()["cycle_state"] == "POSITION_ACTIVE"

    r_ev_dup = await client.post(evt_path, content=fill_body, headers=_signed_headers(ea_id, ea_secret, "POST", evt_path, fill_body))
    assert r_ev_dup.json()["status"] == "deduplicated"

    # Remaining pending cancelled while position STILL open -> Lock MUST remain ACTIVE!
    cancel_body = json.dumps(
        {
            "event_idempotency_key": "evt_cancel_rem_900101",
            "event_type": "ORDER_CANCELLED",
            "symbol": "XAUUSD",
            "broker_order_ticket": 900101,
            "remaining_open_positions": 1,
            "remaining_pending_orders": 0,
        }
    ).encode()
    r_can = await client.post(evt_path, content=cancel_body, headers=_signed_headers(ea_id, ea_secret, "POST", evt_path, cancel_body))
    assert r_can.json()["cycle_state"] == "POSITION_ACTIVE"

    # Fault injection: MT5 terminal disconnects during reconciliation -> ERROR_LOCKED (fail-closed!)
    rec_path = "/api/v1/mt5/ea/reconcile-snapshot"
    disc_body = json.dumps({"terminal_connected": False, "pending_orders": [], "open_positions": []}).encode()
    r_disc = await client.post(rec_path, content=disc_body, headers=_signed_headers(ea_id, ea_secret, "POST", rec_path, disc_body))
    assert r_disc.json()["cycle_state"] == "ERROR_LOCKED"

    # Reconnect reconciliation shows 0 pending and 0 open positions -> stays ERROR_LOCKED until operator clears
    clean_body = json.dumps({"terminal_connected": True, "pending_orders": [], "open_positions": []}).encode()
    r_clean = await client.post(rec_path, content=clean_body, headers=_signed_headers(ea_id, ea_secret, "POST", rec_path, clean_body))
    assert r_clean.json()["reconciliation_status"] == "OK"
    assert r_clean.json()["cycle_state"] == "ERROR_LOCKED"

    # Operator resolves ERROR_LOCKED now that reconciliation is OK -> released to CLOSED (IDLE)
    r_res = await client.post(f"/api/v1/trade-cycles/{cycle.id}/resolve-error-lock", headers=user_headers)
    assert r_res.status_code == 200
    assert r_res.json()["is_active_lock"] is False

    # Fault injection: Unmanaged position on MT5 while DB is IDLE -> creates fail-closed ERROR_LOCKED!
    unmanaged_body = json.dumps(
        {
            "terminal_connected": True,
            "pending_orders": [],
            "open_positions": [{"ticket": 888999, "symbol": "XAUUSD", "direction": "BUY", "volume": 0.1}],
        }
    ).encode()
    r_unm = await client.post(rec_path, content=unmanaged_body, headers=_signed_headers(ea_id, ea_secret, "POST", rec_path, unmanaged_body))
    assert r_unm.json()["reconciliation_status"] == "MISMATCH"
    assert r_unm.json()["cycle_state"] == "ERROR_LOCKED"

    # Verify DB has active ERROR_LOCKED cycle
    cyc_res = await db_session.execute(
        select(TradeCycle).where(TradeCycle.broker_account_id == account_id, TradeCycle.is_active_lock.is_(True))
    )
    assert cyc_res.scalar_one().state == "ERROR_LOCKED"


def test_mql5_ea_static_safety_audit():
    """Verify DBS_TRADE.mq5 & Include/*.mqh contain ZERO market order calls and ZERO hardcoded secrets."""
    ea_root = Path(__file__).resolve().parents[2] / "mt5-ea"
    files = list(ea_root.rglob("*.mq5")) + list(ea_root.rglob("*.mqh"))
    assert len(files) >= 7
    combined = "\n".join(f.read_text(encoding="utf-8") for f in files)
    # Must NEVER invoke market order execution methods
    assert "m_trade.Buy(" not in combined
    assert "m_trade.Sell(" not in combined
    assert "ORDER_TYPE_BUY," not in combined
    assert "ORDER_TYPE_SELL," not in combined
    # Must contain pending limit methods
    assert "m_trade.BuyLimit(" in combined
    assert "m_trade.SellLimit(" in combined
    # Must NOT store AI API keys
    assert "OPENAI_API_KEY" not in combined
    assert "sk-proj-" not in combined


@pytest.mark.asyncio
async def test_market_data_ingestion_and_live_chart_candles_endpoint(client: AsyncClient):
    clear_processed_event_keys()
    user_headers, account_id, ea_id, ea_secret = await _setup_user_account_and_ea(client)

    # Push closed M15 candles from EA
    md_path = "/api/v1/mt5/ea/market-data"
    md_body = json.dumps(
        {
            "symbol": "XAUUSD",
            "candles": [
                {
                    "timeframe": "M15",
                    "candle_time_utc": "2026-12-26T10:00:00Z",
                    "open": 2640.0,
                    "high": 2645.0,
                    "low": 2639.0,
                    "close": 2644.0,
                    "tick_volume": 500,
                    "spread_points": 15.0,
                    "is_closed": True,
                },
                {
                    "timeframe": "M15",
                    "candle_time_utc": "2026-12-26T10:15:00Z",
                    "open": 2644.0,
                    "high": 2648.0,
                    "low": 2643.0,
                    "close": 2647.5,
                    "tick_volume": 620,
                    "spread_points": 16.0,
                    "is_closed": True,
                },
            ],
        }
    ).encode()
    r_md = await client.post(
        md_path, content=md_body, headers=_signed_headers(ea_id, ea_secret, "POST", md_path, md_body)
    )
    assert r_md.status_code == 200
    assert r_md.json()["inserted_closed_candles"] == 2

    # User fetches live chart candles for Android Candlestick Chart
    r_chart = await client.get(
        f"/api/v1/market-data/candles?symbol=XAUUSD&timeframe=M15&account_id={account_id}",
        headers=user_headers,
    )
    assert r_chart.status_code == 200
    data = r_chart.json()
    assert data["symbol"] == "XAUUSD"
    assert data["timeframe"] == "M15"
    assert len(data["candles"]) == 2
    assert data["candles"][-1]["close"] == 2647.5
