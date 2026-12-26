"""Tests for V2.0 additive backward-compatible endpoints: enriched dashboard, reports analytics, and strategy updates."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.entities import AccountSnapshot, Deal


async def _register_and_login(client: AsyncClient, email: str) -> tuple[str, str]:
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongPassword!123",
            "full_name": "V2 Trader",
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
            "device_name": "Web PRO",
            "platform": "WEB",
            "app_version": "2.0.0",
        },
    )
    assert login.status_code == 200
    token = login.json()["access_token"]
    accts = await client.get("/api/v1/accounts", headers={"Authorization": f"Bearer {token}"})
    assert accts.status_code == 200
    account_id = accts.json()[0]["id"]
    return token, account_id


@pytest.mark.asyncio
async def test_dashboard_and_reports_analytics_real_and_empty_states(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    token, account_id = await _register_and_login(client, "v2analytics@dbstrade.com")
    headers = {"Authorization": f"Bearer {token}"}

    # 1. With zero deals, dashboard & analytics MUST report strict zeros (no fabricated metrics)
    dash0 = await client.get("/api/v1/dashboard", headers=headers)
    assert dash0.status_code == 200
    d0 = dash0.json()
    assert d0["app_name"] == "DBS TRADE"
    assert d0["risk_status"]["single_active_cycle_enforced"] is True
    assert d0["risk_status"]["market_order_disabled"] is True
    assert d0["risk_guard"]["max_open_positions"] == 1
    assert d0["performance_30d"]["total_trades"] == 0
    assert d0["performance_30d"]["net_profit"] == 0.0
    assert d0["performance_30d"]["equity_sparkline"] == []

    rep0 = await client.get("/api/v1/reports/analytics?days=30", headers=headers)
    assert rep0.status_code == 200
    r0 = rep0.json()
    assert r0["window_days"] == 30
    assert r0["total_trades"] == 0
    assert r0["win_rate_pct"] == 0.0
    assert r0["equity_curve"] == []

    # 2. Insert real MT5 snapshot + 3 closed deals (2 wins, 1 loss) and 1 IN entry deal (must not double-count)
    anchor = datetime.now(UTC).replace(hour=12, minute=0, second=0, microsecond=0)
    db_session.add(
        AccountSnapshot(
            broker_account_id=account_id,
            balance=1150.0,
            equity=1150.0,
            margin=42.5,
            free_margin=1107.5,
            margin_level=2705.88,
            floating_pl=0.0,
            current_spread_points=24.0,
            current_bid=2650.25,
            current_ask=2650.49,
        )
    )
    db_session.add_all(
        [
            Deal(
                broker_account_id=account_id,
                broker_deal_ticket=9001,
                symbol="XAUUSD",
                entry_type="IN",
                direction="BUY",
                volume=0.05,
                price=2640.0,
                profit=0.0,
                deal_time_utc=anchor - timedelta(days=3),
            ),
            Deal(
                broker_account_id=account_id,
                broker_deal_ticket=9002,
                symbol="XAUUSD",
                entry_type="OUT",
                direction="SELL",
                volume=0.05,
                price=2650.0,
                profit=100.0,
                commission=-2.0,
                swap=0.0,
                deal_time_utc=anchor - timedelta(days=3, hours=-1),
            ),
            Deal(
                broker_account_id=account_id,
                broker_deal_ticket=9003,
                symbol="XAUUSD",
                entry_type="OUT",
                direction="BUY",
                volume=0.05,
                price=2648.0,
                profit=-48.0,
                commission=-2.0,
                swap=0.0,
                deal_time_utc=anchor - timedelta(days=2),
            ),
            Deal(
                broker_account_id=account_id,
                broker_deal_ticket=9004,
                symbol="XAUUSD",
                entry_type="OUT",
                direction="SELL",
                volume=0.05,
                price=2660.0,
                profit=102.0,
                commission=-2.0,
                swap=0.0,
                deal_time_utc=anchor - timedelta(days=1),
            ),
        ]
    )
    await db_session.commit()

    dash1 = await client.get("/api/v1/dashboard", headers=headers)
    assert dash1.status_code == 200
    d1 = dash1.json()
    assert d1["account_metrics"]["used_margin"] == 42.5
    assert d1["account_metrics"]["margin_level"] == 2705.88
    assert d1["account_metrics"]["current_bid"] == 2650.25
    assert d1["account_metrics"]["current_ask"] == 2650.49
    assert d1["performance_30d"]["total_trades"] == 3
    assert d1["performance_30d"]["winning_trades"] == 2
    assert d1["performance_30d"]["losing_trades"] == 1
    assert d1["performance_30d"]["net_profit"] == 148.0  # +98 -50 +100

    rep1 = await client.get("/api/v1/reports/analytics?days=30", headers=headers)
    assert rep1.status_code == 200
    r1 = rep1.json()
    assert r1["total_trades"] == 3
    assert r1["winning_trades"] == 2
    assert r1["losing_trades"] == 1
    assert r1["gross_profit"] == 198.0
    assert r1["gross_loss"] == 50.0
    assert r1["net_profit"] == 148.0
    assert r1["profit_factor"] == 3.96
    assert r1["max_drawdown_pct"] > 0.0
    assert len(r1["equity_curve"]) == 3
    assert len(r1["daily_breakdown"]) == 3


@pytest.mark.asyncio
async def test_strategy_update_creates_new_version(client: AsyncClient) -> None:
    token, _ = await _register_and_login(client, "v2strat@dbstrade.com")
    headers = {"Authorization": f"Bearer {token}"}

    created = await client.post(
        "/api/v1/strategies",
        headers=headers,
        json={"name": "SMC Gold V1", "description": "Initial", "instrument": "XAUUSD"},
    )
    assert created.status_code == 201
    strat_id = created.json()["id"]
    hash_v1 = created.json()["config_hash"]

    updated = await client.put(
        f"/api/v1/strategies/{strat_id}",
        headers=headers,
        json={
            "name": "SMC Gold V2 PRO",
            "description": "Tighter FVG threshold",
            "thresholds": {"score_threshold": 75.0, "confluence_threshold": 4},
            "notes": "Upgraded in V2",
        },
    )
    assert updated.status_code == 200
    body = updated.json()
    assert body["name"] == "SMC Gold V2 PRO"
    assert body["version_number"] == 2
    assert body["config_hash"] != hash_v1
