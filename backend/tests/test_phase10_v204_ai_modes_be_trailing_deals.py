"""Phase 10 Verification Tests: DBS TRADE v2.0.4
- AI Master Switch (ai_enabled ON/OFF without deleting BYOK API key)
- 3-Mode AI Operating Selector (STANDARD / FULL_AI / HYBRID Opsi A)
- Auto Break-Even (50% toward TP) & Trailing Stop API + Heartbeat Sync
- Auto-Sync Closed MT5 Deals in reconcile-snapshot (idempotent deduplication)
- Mark All Notifications Read + MQL5 v2.0.4 static safety audit
"""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from httpx import AsyncClient

from app.core.security import compute_ea_signature
from app.decision.pipeline import run_full_ai_decision_pipeline
from app.market_data.validator import Candle
from app.models.entities import BrokerAccount, LotSetting, MT5Connection, RiskSetting
from app.strategies.modes import default_mode_configs
from sqlalchemy import select


def _ea_headers(client_id: str, secret: str, method: str, path: str, body: str, nonce: str) -> dict[str, str]:
    ts = str(int(time.time()))
    sig = compute_ea_signature(
        secret=secret,
        method=method,
        path=path,
        timestamp=ts,
        nonce=nonce,
        body=body.encode("utf-8"),
    )
    return {
        "Content-Type": "application/json",
        "X-DBS-Client-Id": client_id,
        "X-DBS-Timestamp": ts,
        "X-DBS-Nonce": nonce,
        "X-DBS-Signature": sig,
    }


async def _bootstrap_v204_user(client: AsyncClient) -> tuple[dict[str, str], str, str, str]:
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": "v204@dbstrade.com", "password": "StrongPassword!204", "full_name": "V204 Trader", "timezone": "UTC"},
    )
    assert reg.status_code == 201, reg.text
    tok = (
        await client.post(
            "/api/v1/auth/login",
            json={
                "email": "v204@dbstrade.com",
                "password": "StrongPassword!204",
                "device_identifier": "test-v204",
                "platform": "WEB",
            },
        )
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {tok}"}

    accts = (await client.get("/api/v1/accounts", headers=headers)).json()
    assert len(accts) >= 1
    account_id = accts[0]["id"]

    conn = (
        await client.post(
            "/api/v1/mt5/connect",
            headers=headers,
            json={"account_id": account_id},
        )
    ).json()
    return headers, account_id, conn["ea_client_id"], conn["ea_client_secret_once"]


@pytest.mark.asyncio
async def test_v204_ai_master_toggle_modes_protection_and_reconcile_deals(client: AsyncClient) -> None:
    headers, account_id, ea_id, ea_secret = await _bootstrap_v204_user(client)

    # 1. Switch AI Mode to HYBRID (Opsi A) + AI Aktif OFF -> manual analyze must return AI_PAUSED (0 tokens)
    r_cfg_off = await client.put(
        "/api/v1/ai/full-mode/config",
        headers=headers,
        json={
            "ai_enabled": False,
            "ai_operating_mode": "HYBRID",
            "full_ai_mode_enabled": True,
            "market_execution_enabled": True,
            "max_pending_modifications": 3,
            "pending_reanalysis_cooldown_sec": 120,
            "max_market_slippage_points": 300,
            "min_confidence": 0,
        },
    )
    assert r_cfg_off.status_code == 200
    body_off = r_cfg_off.json()
    assert body_off["ai_enabled"] is False
    assert body_off["ai_operating_mode"] == "HYBRID"
    assert body_off["full_ai_mode_enabled"] is True
    assert body_off["max_market_slippage_points"] == 300.0

    r_analyze_paused = await client.post("/api/v1/ai/full-mode/analyze", headers=headers)
    assert r_analyze_paused.status_code == 200
    assert r_analyze_paused.json()["status"] == "AI_PAUSED"
    assert r_analyze_paused.json()["ai_called"] is False

    # Re-enable AI Aktif ON
    r_cfg_on = await client.put(
        "/api/v1/ai/full-mode/config",
        headers=headers,
        json={
            "ai_enabled": True,
            "ai_operating_mode": "FULL_AI",
            "full_ai_mode_enabled": True,
            "market_execution_enabled": True,
            "max_pending_modifications": 3,
            "pending_reanalysis_cooldown_sec": 120,
            "max_market_slippage_points": 200,
            "min_confidence": 0,
        },
    )
    assert r_cfg_on.status_code == 200
    assert r_cfg_on.json()["ai_enabled"] is True
    assert r_cfg_on.json()["ai_operating_mode"] == "FULL_AI"

    # 2. Configure Auto Break-Even (50% toward TP) & Trailing Stop -> must sync via EA Heartbeat!
    r_prot = await client.put(
        "/api/v1/trading/protection",
        headers=headers,
        json={
            "auto_breakeven_enabled": True,
            "breakeven_trigger_pct": 50.0,
            "breakeven_offset_points": 8.0,
            "trailing_stop_enabled": True,
            "trailing_distance_points": 220.0,
            "trailing_step_points": 40.0,
        },
    )
    assert r_prot.status_code == 200
    assert r_prot.json()["auto_breakeven_enabled"] is True
    assert r_prot.json()["breakeven_trigger_pct"] == 50.0
    assert r_prot.json()["trailing_stop_enabled"] is True

    hb_path = "/api/v1/mt5/ea/heartbeat"
    hb_body = json.dumps(
        {
            "vps_hostname": "VPS-V204",
            "ea_version": "2.0.4",
            "terminal_connected": True,
            "mt5_trade_allowed": True,
            "ea_loaded": True,
            "balance": 1025.50,
            "equity": 1025.50,
            "free_margin": 1025.50,
            "current_spread_points": 28.0,
            "current_bid": 3600.0,
            "current_ask": 3600.28,
        }
    )
    r_hb = await client.post(hb_path, content=hb_body, headers=_ea_headers(ea_id, ea_secret, "POST", hb_path, hb_body, "n-v204-hb-1"))
    assert r_hb.status_code == 200
    hb_json = r_hb.json()
    assert hb_json["auto_breakeven_enabled"] is True
    assert hb_json["breakeven_trigger_pct"] == 50.0
    assert hb_json["breakeven_offset_points"] == 8.0
    assert hb_json["trailing_stop_enabled"] is True
    assert hb_json["trailing_distance_points"] == 220.0
    assert hb_json["trailing_step_points"] == 40.0

    # 3. Auto-Sync Closed MT5 Deals in reconcile-snapshot (idempotent on duplicate resend!)
    rec_path = "/api/v1/mt5/ea/reconcile-snapshot"
    rec_body = json.dumps(
        {
            "terminal_connected": True,
            "pending_orders": [],
            "open_positions": [],
            "recent_deals": [
                {
                    "deal_ticket": 990001,
                    "order_ticket": 880001,
                    "position_ticket": 770001,
                    "symbol": "XAUUSD.vx",
                    "entry_type": "OUT",
                    "direction": "BUY",
                    "volume": 0.01,
                    "price": 3610.50,
                    "commission": 0.0,
                    "swap": 0.0,
                    "profit": 14.20,
                    "fee": 0.0,
                    "deal_time_utc": datetime.now(UTC).isoformat(),
                    "comment": "TP hit",
                },
                {
                    "deal_ticket": 990002,
                    "order_ticket": 880002,
                    "position_ticket": 770002,
                    "symbol": "XAUUSD.vx",
                    "entry_type": "OUT",
                    "direction": "SELL",
                    "volume": 0.01,
                    "price": 3598.10,
                    "commission": 0.0,
                    "swap": 0.0,
                    "profit": -5.10,
                    "fee": 0.0,
                    "deal_time_utc": datetime.now(UTC).isoformat(),
                    "comment": "SL hit",
                },
            ],
        }
    )
    r_rec1 = await client.post(rec_path, content=rec_body, headers=_ea_headers(ea_id, ea_secret, "POST", rec_path, rec_body, "n-v204-rec-1"))
    assert r_rec1.status_code == 200
    assert r_rec1.json()["deals_synced"] == 2

    # Second identical sync must deduplicate (0 new deals added)
    r_rec2 = await client.post(rec_path, content=rec_body, headers=_ea_headers(ea_id, ea_secret, "POST", rec_path, rec_body, "n-v204-rec-2"))
    assert r_rec2.status_code == 200
    assert r_rec2.json()["deals_synced"] == 0

    r_hist = await client.get("/api/v1/history", headers=headers)
    assert r_hist.status_code == 200
    assert len(r_hist.json()) == 2

    r_rep = await client.get("/api/v1/reports/analytics?days=30", headers=headers)
    assert r_rep.status_code == 200
    assert r_rep.json()["total_trades"] == 2
    assert r_rep.json()["net_profit"] == pytest.approx(9.10, abs=0.01)

    # 4. Dashboard exposes v2.0.4 AI mode + position_protection cleanly
    r_dash = await client.get("/api/v1/dashboard", headers=headers)
    assert r_dash.status_code == 200
    dash = r_dash.json()
    assert dash["ai"]["enabled"] is True
    assert dash["ai"]["operating_mode"] == "FULL_AI"
    assert dash["position_protection"]["auto_breakeven_enabled"] is True
    assert dash["position_protection"]["trailing_stop_enabled"] is True

    # 5. Mark all notifications read endpoint
    r_read_all = await client.post("/api/v1/notifications/read-all", headers=headers)
    assert r_read_all.status_code == 200
    assert r_read_all.json()["status"] == "ok"


@pytest.mark.asyncio
async def test_v204_hybrid_prefilter_saves_tokens_on_flat_market(db_session) -> None:
    """Mode HYBRID (Opsi A) skips AI completely (0 tokens) when flat candles produce no initial SMC/ICT structure."""
    acct = BrokerAccount(
        user_id="00000000-0000-0000-0000-000000000204",
        broker_name="Demo",
        server_name="Demo-Srv",
        account_number="204999",
        environment="DEMO",
        active_symbol="XAUUSD.vx",
        active_mode="SCALPING",
        auto_trading_enabled=True,
        ai_enabled=True,
        ai_operating_mode="HYBRID",
        full_ai_mode_enabled=True,
        market_execution_enabled=True,
        full_ai_min_confidence=0.0,
    )
    now = datetime.now(UTC).replace(second=0, microsecond=0)
    flat_bars = [
        Candle(
            time_utc=now - timedelta(minutes=5 * (30 - i)),
            open=3600.0,
            high=3600.05,
            low=3599.95,
            close=3600.0,
            tick_volume=100,
            spread_points=25.0,
            is_closed=True,
        )
        for i in range(30)
    ]
    out = await run_full_ai_decision_pipeline(
        db_session,
        account=acct,
        mt5_conn=None,
        latest_snapshot=None,
        risk_setting=None,
        lot_setting=None,
        mode_config=default_mode_configs()["SCALPING"],
        candles_by_tf={"M5": flat_bars, "M15": flat_bars, "H1": flat_bars},
        require_scanner_prefilter=True,
    )
    assert out.status == "HYBRID_SCANNER_FILTERED"
    assert out.ai_called is False


def test_mql5_ea_v204_static_audit() -> None:
    """Verify v2.0.4 MQL5 EA includes Auto BE, Trailing Stop, Deal Sync, POST command poll & safety invariants."""
    repo_root = Path(__file__).resolve().parents[2]
    ea_dir = repo_root / "mt5-ea"
    combined = "\n".join(p.read_text(encoding="utf-8") for p in ea_dir.rglob("*.mq*"))

    assert 'DBS_EA_VERSION                 "2.0.4"' in combined
    assert '#property version   "2.04"' in combined
    assert "ManageOpenPositionsProtection(" in combined
    assert "auto_breakeven_enabled" in combined
    assert "trailing_stop_enabled" in combined
    assert "recent_deals" in combined
    assert "/mt5/ea/commands/poll" in combined
    assert "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855" in combined
    assert "OPENAI_API_KEY" not in combined
