"""Phase 9 Tests — DBS TRADE v2.0.3 Advanced Strategy Management & Five-Mode Risk Control (+ Full OFF Mode)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select

import app.database.session as db_mod
from app.lot.calculator import BrokerSymbolSpec
from app.models.entities import BrokerAccount, DetectedSetup, StrategyVersion, TradeCycle
from app.risk.engine import RiskInputContext, RiskOperatingMode, risk_engine
from app.trade_cycle.manager import CycleState, trade_cycle_manager


async def _register_and_login(client: AsyncClient, tag: str) -> tuple[dict[str, str], str]:
    email = f"v203_{tag}_{uuid.uuid4().hex[:6]}@example.com"
    pwd = "StrongPassword123!"
    r_reg = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": pwd, "full_name": f"Tester {tag}", "timezone": "UTC"},
    )
    assert r_reg.status_code == 201
    r_login = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": pwd, "device_identifier": f"dev-{tag}", "platform": "WEB"},
    )
    assert r_login.status_code == 200
    headers = {"Authorization": f"Bearer {r_login.json()['access_token']}"}
    r_acct = await client.post(
        "/api/v1/accounts",
        headers=headers,
        json={
            "label": f"Demo {tag}",
            "broker_name": "Exness",
            "account_number": f"99{uuid.uuid4().hex[:6]}",
            "server_name": "Exness-MT5Trial",
            "environment": "DEMO",
            "currency": "USD",
            "active_symbol": "XAUUSD.vx",
        },
    )
    assert r_acct.status_code == 201
    return headers, r_acct.json()["id"]


@pytest.mark.asyncio
async def test_strategy_full_crud_ownership_active_protection_and_soft_delete(client: AsyncClient) -> None:
    headers_a, acct_a = await _register_and_login(client, "ownerA")
    headers_b, _acct_b = await _register_and_login(client, "otherB")

    # 1. Create strategy
    r_create = await client.post(
        "/api/v1/strategies",
        headers=headers_a,
        json={
            "name": "Institutional XAU SMC",
            "description": "Closed-candle SMC + CISD",
            "instrument": "XAUUSD.vx",
            "modules_config": {"active_modules": ["MARKET_STRUCTURE", "CISD", "FVG"], "non_repainting": True},
            "thresholds": {"score_threshold": 75.0, "confluence_threshold": 3},
        },
    )
    assert r_create.status_code == 201
    strat_id = r_create.json()["id"]

    # 2. List strategies -> rich card metadata
    r_list = await client.get("/api/v1/strategies", headers=headers_a)
    assert r_list.status_code == 200
    items = r_list.json()
    assert len(items) == 1
    assert items[0]["name"] == "Institutional XAU SMC"
    assert items[0]["instrument"] == "XAUUSD.vx"
    assert items[0]["version_number"] == 1
    assert items[0]["is_active"] is True

    # 3. Edit strategy -> creates version 2 without rewriting version 1
    r_edit = await client.put(
        f"/api/v1/strategies/{strat_id}",
        headers=headers_a,
        json={
            "name": "Institutional XAU SMC Pro",
            "description": "Updated with Liquidity Sweep",
            "instrument": "XAUUSD.vx",
            "modules_config": {"active_modules": ["MARKET_STRUCTURE", "LIQUIDITY_SWEEP", "CISD", "FVG"]},
            "thresholds": {"score_threshold": 80.0, "confluence_threshold": 3},
        },
    )
    assert r_edit.status_code == 200
    assert r_edit.json()["version_number"] == 2
    assert r_edit.json()["name"] == "Institutional XAU SMC Pro"

    # 4. Duplicate strategy -> independent ID & unique suggested name
    r_dup = await client.post(f"/api/v1/strategies/{strat_id}/duplicate", headers=headers_a, json={})
    assert r_dup.status_code == 201
    dup_id = r_dup.json()["id"]
    assert dup_id != strat_id
    assert r_dup.json()["name"] == "Institutional XAU SMC Pro (Copy)"
    assert r_dup.json()["version_number"] == 1

    # 5. Disable & Enable strategy
    r_dis = await client.post(f"/api/v1/strategies/{dup_id}/disable", headers=headers_a)
    assert r_dis.status_code == 200
    assert r_dis.json()["is_active"] is False
    assert r_dis.json()["status"] == "DISABLED"

    r_en = await client.post(f"/api/v1/strategies/{dup_id}/enable", headers=headers_a)
    assert r_en.status_code == 200
    assert r_en.json()["is_active"] is True

    # 6. Ownership / Authorization: User B CANNOT edit, duplicate, disable, or delete User A's strategy!
    assert (await client.delete(f"/api/v1/strategies/{strat_id}", headers=headers_b)).status_code == 404
    assert (await client.post(f"/api/v1/strategies/{strat_id}/duplicate", headers=headers_b, json={})).status_code == 404
    assert (await client.post(f"/api/v1/strategies/{strat_id}/disable", headers=headers_b)).status_code == 404

    # 7. Active Strategy Protection: Attach strategy to an active TradeCycle -> delete MUST be blocked (409)!
    async with db_mod.AsyncSessionLocal() as db:
        acct = await db.get(BrokerAccount, acct_a)
        assert acct is not None
        cyc = await trade_cycle_manager.acquire_lock(
            db,
            broker_account=acct,
            setup_id=f"setup_{uuid.uuid4().hex[:10]}",
            symbol="XAUUSD.vx",
            direction="BUY",
            strategy_id=strat_id,
            risk_mode_locked="PROTECTED",
        )
        assert cyc is not None
        # Also create a historical DetectedSetup referencing v1 to verify historical preservation
        ver_v1 = (
            await db.execute(
                select(StrategyVersion).where(
                    StrategyVersion.strategy_id == strat_id,
                    StrategyVersion.version_number == 1,
                )
            )
        ).scalar_one()
        db.add(
            DetectedSetup(
                setup_id=f"hist_{uuid.uuid4().hex[:10]}",
                broker_account_id=acct_a,
                strategy_version_id=ver_v1.id,
                mode="INTRADAY",
                symbol="XAUUSD.vx",
                direction="BUY",
                order_type="BUY_LIMIT",
                entry_price=2648.0,
                stop_loss_price=2644.0,
                take_profit_price=2658.0,
                risk_reward=2.5,
                confluence_score=80.0,
                structure_fingerprint=uuid.uuid4().hex,
                candle_time_utc=datetime.now(UTC),
                expires_at=datetime.now(UTC) + timedelta(hours=1),
            )
        )
        await db.commit()
        cyc_id = cyc.id

    r_blocked = await client.delete(f"/api/v1/strategies/{strat_id}", headers=headers_a)
    assert r_blocked.status_code == 409
    assert "STRATEGY CURRENTLY IN USE" in r_blocked.json()["detail"]

    # Release cycle -> now soft-delete succeeds cleanly!
    async with db_mod.AsyncSessionLocal() as db:
        cyc_row = await db.get(TradeCycle, cyc_id)
        assert cyc_row is not None
        await trade_cycle_manager.transition(db, cyc_row, CycleState.REJECTED, reason="TEST_RELEASE")
        await db.commit()

    r_del = await client.delete(f"/api/v1/strategies/{strat_id}", headers=headers_a)
    assert r_del.status_code == 200
    assert r_del.json()["is_deleted"] is True
    assert r_del.json()["historical_records_preserved"] is True

    # Double delete returns 409; list excludes soft-deleted strategy; duplicate still present!
    assert (await client.delete(f"/api/v1/strategies/{strat_id}", headers=headers_a)).status_code == 409
    r_after = await client.get("/api/v1/strategies", headers=headers_a)
    assert len(r_after.json()) == 1
    assert r_after.json()[0]["id"] == dup_id

    # Verify historical StrategyVersion & DetectedSetup are 100% preserved!
    async with db_mod.AsyncSessionLocal() as db:
        vers = (await db.execute(select(StrategyVersion).where(StrategyVersion.strategy_id == strat_id))).scalars().all()
        assert len(vers) == 2
        setups = (await db.execute(select(DetectedSetup).where(DetectedSetup.broker_account_id == acct_a))).scalars().all()
        assert len(setups) == 1


@pytest.mark.asyncio
async def test_five_risk_modes_persistence_confirmations_queuing_and_audit(client: AsyncClient) -> None:
    headers, acct_id = await _register_and_login(client, "risk5")
    headers_other, _acct_other = await _register_and_login(client, "riskOther")

    # 1. Default mode MUST be PROTECTED (never auto-OFF!)
    r_init = await client.get(f"/api/v1/risk/settings?account_id={acct_id}", headers=headers)
    assert r_init.status_code == 200
    assert r_init.json()["risk_mode"] == "PROTECTED"
    assert r_init.json()["effective_config"]["is_risk_off"] is False

    # 2. Modes catalog returns all 5 modes
    r_modes = await client.get(f"/api/v1/risk/modes?account_id={acct_id}", headers=headers)
    assert r_modes.status_code == 200
    assert [m["mode"] for m in r_modes.json()["modes"]] == ["PROTECTED", "BALANCED", "AGGRESSIVE", "CUSTOM", "OFF"]

    # 3. BALANCED mode with preset applies suggested moderate values
    r_bal = await client.post(
        "/api/v1/risk/mode",
        headers=headers,
        json={"account_id": acct_id, "risk_mode": "BALANCED", "apply_preset": True},
    )
    assert r_bal.status_code == 200
    assert r_bal.json()["risk_mode"] == "BALANCED"
    assert r_bal.json()["max_risk_per_trade_pct"] == 2.0
    assert r_bal.json()["max_daily_loss_pct"] == 5.0
    assert r_bal.json()["max_drawdown_pct"] == 10.0

    # 4. AGGRESSIVE mode BLOCKED without acknowledgment, succeeds WITH acknowledgment
    r_agg_fail = await client.post(
        "/api/v1/risk/mode",
        headers=headers,
        json={"account_id": acct_id, "risk_mode": "AGGRESSIVE", "acknowledge_aggressive": False},
    )
    assert r_agg_fail.status_code == 400

    r_agg_ok = await client.post(
        "/api/v1/risk/mode",
        headers=headers,
        json={
            "account_id": acct_id,
            "risk_mode": "AGGRESSIVE",
            "acknowledge_aggressive": True,
            "parameter_states": {"max_spread_points": False, "max_daily_loss_pct": True},
        },
    )
    assert r_agg_ok.status_code == 200
    assert r_agg_ok.json()["risk_mode"] == "AGGRESSIVE"
    assert "max_spread_points" in r_agg_ok.json()["effective_config"]["disabled_policies"]

    # 5. CUSTOM mode with individual toggle
    r_cust = await client.post(
        "/api/v1/risk/mode",
        headers=headers,
        json={
            "account_id": acct_id,
            "risk_mode": "CUSTOM",
            "parameter_states": {"min_risk_reward": False, "max_daily_loss_pct": True},
        },
    )
    assert r_cust.status_code == 200
    assert r_cust.json()["risk_mode"] == "CUSTOM"
    assert "min_risk_reward" in r_cust.json()["effective_config"]["disabled_policies"]

    # 6. RISK MANAGEMENT OFF BLOCKED without acknowledgment, succeeds WITH acknowledgment
    r_off_fail = await client.post(
        "/api/v1/risk/mode",
        headers=headers,
        json={"account_id": acct_id, "risk_mode": "OFF", "acknowledge_off": False},
    )
    assert r_off_fail.status_code == 400

    # Unauthorized user CANNOT change another user's risk mode!
    r_unauth = await client.post(
        "/api/v1/risk/mode",
        headers=headers_other,
        json={"account_id": acct_id, "risk_mode": "OFF", "acknowledge_off": True},
    )
    assert r_unauth.status_code in (403, 404)

    r_off_ok = await client.post(
        "/api/v1/risk/mode",
        headers=headers,
        json={"account_id": acct_id, "risk_mode": "OFF", "acknowledge_off": True},
    )
    assert r_off_ok.status_code == 200
    assert r_off_ok.json()["risk_mode"] == "OFF"
    assert r_off_ok.json()["effective_config"]["is_risk_off"] is True
    assert r_off_ok.json()["effective_config"]["display_notice"] == "RISK MANAGEMENT CHECKS DISABLED BY USER"
    assert len(r_off_ok.json()["effective_config"]["enabled_policies"]) == 0
    assert len(r_off_ok.json()["effective_config"]["disabled_policies"]) == 13

    # Verify Dashboard & Effective endpoint persist OFF warning across requests!
    r_dash = await client.get(f"/api/v1/dashboard?account_id={acct_id}", headers=headers)
    assert r_dash.status_code == 200
    assert r_dash.json()["risk_status"]["is_risk_off"] is True
    assert r_dash.json()["risk_status"]["status_banner"] == "RISK MANAGEMENT DISABLED"

    # 7. Mode change during active trade cycle queues pending_risk_mode safely & applies on cycle boundary!
    async with db_mod.AsyncSessionLocal() as db:
        acct = await db.get(BrokerAccount, acct_id)
        assert acct is not None
        cyc = await trade_cycle_manager.acquire_lock(
            db,
            broker_account=acct,
            setup_id=f"rm_cyc_{uuid.uuid4().hex[:8]}",
            symbol="XAUUSD.vx",
            direction="BUY",
            risk_mode_locked="OFF",
        )
        assert cyc is not None
        await db.commit()
        cyc_id = cyc.id

    r_queued = await client.post(
        "/api/v1/risk/mode",
        headers=headers,
        json={"account_id": acct_id, "risk_mode": "PROTECTED"},
    )
    assert r_queued.status_code == 200
    assert r_queued.json()["applied_immediately"] is False
    assert r_queued.json()["risk_mode"] == "OFF"
    assert r_queued.json()["pending_risk_mode"] == "PROTECTED"

    # Transition cycle to terminal state -> queued PROTECTED mode applies automatically!
    async with db_mod.AsyncSessionLocal() as db:
        cyc_row = await db.get(TradeCycle, cyc_id)
        assert cyc_row is not None
        await trade_cycle_manager.transition(db, cyc_row, CycleState.REJECTED, reason="CYCLE_FINISHED")
        await db.commit()

    r_post = await client.get(f"/api/v1/risk/effective?account_id={acct_id}", headers=headers)
    assert r_post.status_code == 200
    assert r_post.json()["risk_mode"] == "PROTECTED"
    assert r_post.json()["is_risk_off"] is False

    # 8. Risk audit history contains mode changes without secrets
    r_audit = await client.get(f"/api/v1/risk/audit?account_id={acct_id}", headers=headers)
    assert r_audit.status_code == 200
    events = {item["event_type"] for item in r_audit.json()}
    assert "RISK_AGGRESSIVE_ACTIVATED" in events
    assert "RISK_OFF_ACTIVATED" in events
    assert "RISK_MODE_CHANGE_QUEUED" in events


def test_risk_engine_off_mode_disables_configurable_policies_but_enforces_mandatory_technical_checks() -> None:
    spec = BrokerSymbolSpec(
        symbol="XAUUSD.vx",
        digits=2,
        point=0.01,
        tick_size=0.01,
        tick_value=1.0,
        contract_size=100.0,
        volume_min=0.01,
        volume_max=50.0,
        volume_step=0.01,
        leverage=500,
        stops_level_points=20,
    )
    saturday_utc = datetime(2026, 12, 26, 12, 0, tzinfo=UTC)  # Saturday

    def _base_ctx(**overrides) -> RiskInputContext:
        kwargs = dict(
            environment="DEMO",
            auto_trading_enabled=True,
            live_trading_enabled=False,
            live_risk_confirmed=False,
            emergency_stop_active=False,
            ea_online=True,
            reconciliation_ok=True,
            order_type="BUY_LIMIT",
            direction="BUY",
            entry_price=2648.0,
            stop_loss=2644.0,
            take_profit=2652.5,  # R:R = 1.125 (below min_risk_reward 2.0)
            current_bid=2650.0,
            current_ask=2650.5,
            current_spread_points=120.0,  # exceeds max_spread_points 35.0
            latest_candle_utc=saturday_utc - timedelta(minutes=2),
            market_data_max_age_seconds=1800,
            balance=1000.0,
            equity=1000.0,
            margin_used=0.0,
            free_margin=1000.0,
            open_positions_count=0,
            pending_orders_count=0,
            daily_loss_pct=9.0,  # exceeds 3.0%
            weekly_loss_pct=15.0,  # exceeds 6.0%
            drawdown_pct=20.0,  # exceeds 10.0%
            consecutive_losses=6,  # exceeds 3
            broker_spec=spec,
            risk_configured_by_user=True,
            require_stop_loss=True,
            min_risk_reward=2.0,
            max_risk_per_trade_pct=1.0,  # 0.05 lot * $400/lot = $20 = 2.0% (>1%)
            max_daily_loss_pct=3.0,
            max_weekly_loss_pct=6.0,
            max_drawdown_pct=10.0,
            max_consecutive_losses=3,
            max_spread_points=35.0,
            max_margin_usage_pct=1.0,  # exceeds 1%
            min_margin_level_pct=9000.0,  # below 9000%
            allow_overnight=False,
            allow_weekend=False,
            lot_configured_by_user=True,
            lot_mode="MANUAL",
            manual_lot_size=0.05,
            auto_lot_basis="EQUITY",
            auto_risk_percent=None,
            risk_mode=RiskOperatingMode.PROTECTED.value,
            off_acknowledged=False,
            now_utc=saturday_utc,
        )
        kwargs.update(overrides)
        return RiskInputContext(**kwargs)

    # 1. In PROTECTED mode -> ALL configurable violations block the trade!
    dec_prot = risk_engine.evaluate(_base_ctx(risk_mode="PROTECTED"))
    assert dec_prot.approved is False
    assert any("SPREAD_EXCEEDS_MAX" in r for r in dec_prot.rejection_reasons)
    assert any("WEEKEND_TRADING_BLOCKED" in r for r in dec_prot.rejection_reasons)
    assert any("RR_BELOW_MINIMUM" in r for r in dec_prot.rejection_reasons)
    assert any("DAILY_LOSS_LIMIT_REACHED" in r for r in dec_prot.rejection_reasons)
    assert any("RISK_PER_TRADE_EXCEEDS_MAX" in r for r in dec_prot.rejection_reasons)

    # 2. In OFF mode (with off_acknowledged=True) -> configurable limits are disabled & trade is permitted!
    dec_off = risk_engine.evaluate(_base_ctx(risk_mode="OFF", off_acknowledged=True))
    assert dec_off.approved is True
    assert dec_off.risk_mode == "OFF"
    assert dec_off.audit_label == "RISK_MODE_OFF"
    assert dec_off.display_notice == "RISK MANAGEMENT CHECKS DISABLED BY USER"
    assert "max_spread_points" in dec_off.disabled_policies
    assert "max_daily_loss_pct" in dec_off.disabled_policies
    assert "min_risk_reward" in dec_off.disabled_policies
    assert "SPREAD_WITHIN_LIMIT" not in dec_off.checks_passed
    assert "DAILY_LOSS_OK" not in dec_off.checks_passed
    assert "SINGLE_ACTIVE_TRADE_CYCLE_VERIFIED" in dec_off.mandatory_checks

    # 3. MANDATORY TECHNICAL & BROKER VALIDATIONS STILL BLOCK EVEN IN OFF MODE!
    assert risk_engine.evaluate(_base_ctx(risk_mode="OFF", off_acknowledged=True, emergency_stop_active=True)).approved is False
    assert risk_engine.evaluate(_base_ctx(risk_mode="OFF", off_acknowledged=True, ea_online=False)).approved is False
    assert risk_engine.evaluate(_base_ctx(risk_mode="OFF", off_acknowledged=True, reconciliation_ok=False)).approved is False
    assert risk_engine.evaluate(_base_ctx(risk_mode="OFF", off_acknowledged=True, open_positions_count=1)).approved is False
    assert risk_engine.evaluate(_base_ctx(risk_mode="OFF", off_acknowledged=True, manual_lot_size=0.015)).approved is False  # bad step!
    assert risk_engine.evaluate(_base_ctx(risk_mode="OFF", off_acknowledged=True, free_margin=1.0)).approved is False  # insufficient broker margin!
    assert risk_engine.evaluate(_base_ctx(risk_mode="OFF", off_acknowledged=True, stop_loss=2647.95)).approved is False  # stops_level violation!
    assert (
        risk_engine.evaluate(
            _base_ctx(risk_mode="OFF", off_acknowledged=True, latest_candle_utc=saturday_utc - timedelta(hours=3))
        ).approved
        is False
    )  # stale market data!
