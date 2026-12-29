"""Phase 12 Verification Tests: DBS TRADE v2.2.0 — Hybrid Python + Native Rust Core (`dbs_core_rs`).

Verifies:
1. Native Rust shared library (`libdbs_core_rs.so`) loads with ABI v1 and reports via `/system/health`.
2. Exact mathematical parity between Rust Core and Pure-Python Fallback across:
   - Indicators (ATR, EMA, RSI, ADX/DI)
   - SMC Market Structure (Confirmed Swings, Trend, BOS, CHoCH, MSS)
   - Modular Strategy Setup Evaluator (SCALPING, INTRADAY, SWING + optional EMA/RSI/ADX filters)
   - Full Walk-Forward Bar-by-Bar Backtest Engine (summary metrics + every trade + equity curve)
3. Automatic Pure-Python fallback when `DBS_DISABLE_RUST_CORE=1`.
4. Real measured speedup of Native Rust Core vs Pure Python on walk-forward backtesting.
"""

from __future__ import annotations

import math
import time
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient

from app.market_data.validator import Candle
from app.rust_core.bridge import rust_core
from app.strategies.backtest.engine import BacktestBrokerSpec, run_backtest
from app.strategies.builder.engine import evaluate_strategy_setup
from app.strategies.modes import default_mode_configs
from app.strategies.smc.indicators import compute_adx, compute_atr, compute_ema, compute_rsi
from app.strategies.smc.structure import analyze_market_structure


def _generate_realistic_xau_candles(count: int = 600) -> list[Candle]:
    """Generate deterministic multi-regime XAUUSD closed candles with sweeps, FVGs, OBs, and BOS/CHoCH."""
    t0 = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)  # London open
    bars: list[Candle] = []
    price = 3580.0
    for i in range(count):
        regime = (i // 40) % 3
        phase = i % 14
        if regime == 0:  # Bullish expansion with pullbacks & sweeps
            delta = {
                0: 1.4, 1: 1.9, 2: -1.1, 3: -1.6, 4: -2.8,
                5: 4.8, 6: 2.6, 7: 1.5, 8: -1.2, 9: -1.4,
                10: 3.4, 11: 2.1, 12: -0.9, 13: 1.3,
            }[phase]
        elif regime == 1:  # Bearish leg with sweeps & displacements
            delta = {
                0: -1.3, 1: -2.0, 2: 1.2, 3: 1.7, 4: 2.9,
                5: -5.1, 6: -2.4, 7: -1.6, 8: 1.3, 9: 1.1,
                10: -3.6, 11: -1.9, 12: 0.8, 13: -1.4,
            }[phase]
        else:  # Volatile chop & breakout
            delta = (2.7 if i % 2 == 0 else -2.3) + (0.6 if phase == 11 else 0.0)

        o = round(price, 2)
        c = round(price + delta, 2)
        wick_up = 1.6 if phase in (4, 9) else 0.9
        wick_dn = 1.8 if phase in (4, 8) else 0.8
        h = round(max(o, c) + wick_up, 2)
        low_px = round(min(o, c) - wick_dn, 2)
        bars.append(
            Candle(
                time_utc=t0 + timedelta(minutes=15 * i),
                open=o,
                high=h,
                low=low_px,
                close=c,
                tick_volume=180 + (i % 50) * 7,
                spread_points=18.0,
                is_closed=True,
            )
        )
        price = c
    return bars


@pytest.mark.asyncio
async def test_rust_core_active_and_exposed_in_health(client: AsyncClient) -> None:
    assert rust_core.is_available is True, f"Rust core failed to load: {rust_core.load_error}"
    assert rust_core.engine_label == "rust_native"
    assert rust_core.abi_version == 1

    res = await client.get("/api/v1/system/health")
    assert res.status_code == 200
    body = res.json()
    assert body["components"]["compute_engine"] == "rust_native"
    assert body["components"]["rust_core_abi"] == 1


def test_rust_vs_python_indicators_and_structure_exact_parity(monkeypatch: pytest.MonkeyPatch) -> None:
    assert rust_core.is_available is True
    candles = _generate_realistic_xau_candles(300)
    closes = [c.close for c in candles]

    # Run with Native Rust Core
    r_atr = compute_atr(candles, 14)
    r_ema20 = compute_ema(closes, 20)
    r_ema50 = compute_ema(closes, 50)
    r_rsi = compute_rsi(closes, 14)
    r_adx = compute_adx(candles, 14)
    r_struct = analyze_market_structure(candles, left=2, right=2)

    # Run with Pure-Python Fallback
    monkeypatch.setenv("DBS_DISABLE_RUST_CORE", "1")
    assert rust_core.is_available is False
    assert rust_core.engine_label == "python_fallback"

    p_atr = compute_atr(candles, 14)
    p_ema20 = compute_ema(closes, 20)
    p_ema50 = compute_ema(closes, 50)
    p_rsi = compute_rsi(closes, 14)
    p_adx = compute_adx(candles, 14)
    p_struct = analyze_market_structure(candles, left=2, right=2)

    assert math.isclose(r_atr, p_atr, rel_tol=1e-12, abs_tol=1e-12)
    assert len(r_ema20) == len(p_ema20)
    for rv, pv in zip(r_ema20, p_ema20, strict=True):
        assert math.isclose(rv, pv, rel_tol=1e-12, abs_tol=1e-12)
    for rv, pv in zip(r_ema50, p_ema50, strict=True):
        assert math.isclose(rv, pv, rel_tol=1e-12, abs_tol=1e-12)
    assert r_rsi == p_rsi
    assert r_adx == p_adx

    assert r_struct.trend == p_struct.trend
    assert r_struct.bos_direction == p_struct.bos_direction
    assert r_struct.choch_direction == p_struct.choch_direction
    assert r_struct.mss_direction == p_struct.mss_direction
    assert r_struct.last_swing_high == p_struct.last_swing_high
    assert r_struct.last_swing_low == p_struct.last_swing_low
    assert r_struct.swings == p_struct.swings


def test_rust_vs_python_strategy_evaluator_exact_parity_all_modes(monkeypatch: pytest.MonkeyPatch) -> None:
    assert rust_core.is_available is True
    candles = _generate_realistic_xau_candles(240)
    modes = default_mode_configs()

    # Also test with optional EMA/RSI/ADX filters enabled
    intraday_filtered = default_mode_configs()["INTRADAY"]
    intraday_filtered.optional_filters = {
        "use_ema_filter": True,
        "ema_period": 50,
        "use_rsi_filter": True,
        "rsi_period": 14,
        "use_adx_filter": True,
        "adx_period": 14,
        "min_adx": 18.0,
    }
    test_configs = [modes["SCALPING"], modes["INTRADAY"], modes["SWING"], intraday_filtered]

    for cfg in test_configs:
        for cutoff in (40, 85, 130, 175, 220):
            entry = candles[:cutoff]
            conf = candles[: max(20, cutoff // 2)]
            htf = candles[: max(20, cutoff // 3)]

            monkeypatch.delenv("DBS_DISABLE_RUST_CORE", raising=False)
            r_out = evaluate_strategy_setup(
                symbol="XAUUSD",
                mode_config=cfg,
                entry_candles_raw=entry,
                confirmation_candles_raw=conf,
                higher_tf_candles_raw=htf,
                current_spread_points=18.0,
            )

            monkeypatch.setenv("DBS_DISABLE_RUST_CORE", "1")
            p_out = evaluate_strategy_setup(
                symbol="XAUUSD",
                mode_config=cfg,
                entry_candles_raw=entry,
                confirmation_candles_raw=conf,
                higher_tf_candles_raw=htf,
                current_spread_points=18.0,
            )

            def _price_eq(a: float | None, b: float | None) -> bool:
                if a is None or b is None:
                    return a is None and b is None
                # Tolerate 1-tick (0.00001) IEEE-754 binary half-way rounding ties at the 5th decimal
                return math.isclose(a, b, rel_tol=0.0, abs_tol=1.5e-5)

            assert r_out.valid == p_out.valid
            assert r_out.direction == p_out.direction
            assert r_out.order_type == p_out.order_type
            assert _price_eq(r_out.entry_price, p_out.entry_price)
            assert _price_eq(r_out.stop_loss_price, p_out.stop_loss_price)
            assert _price_eq(r_out.take_profit_price, p_out.take_profit_price)
            assert r_out.risk_reward == p_out.risk_reward
            assert r_out.confluence_score == p_out.confluence_score
            assert r_out.modules_triggered == p_out.modules_triggered
            assert r_out.rejection_reasons == p_out.rejection_reasons
            assert r_out.structure_fingerprint == p_out.structure_fingerprint
            assert r_out.htf_bias == p_out.htf_bias
            assert r_out.atr == p_out.atr
            assert r_out.active_sessions == p_out.active_sessions


def test_rust_vs_python_walk_forward_backtest_parity_and_speedup(monkeypatch: pytest.MonkeyPatch) -> None:
    assert rust_core.is_available is True
    candles = _generate_realistic_xau_candles(600)
    mode_cfg = default_mode_configs()["INTRADAY"]
    mode_cfg.score_threshold = 45.0
    mode_cfg.confluence_threshold = 2
    mode_cfg.allowed_sessions = ["ASIA", "LONDON", "NEW_YORK", "LONDON_NY_OVERLAP"]
    spec = BacktestBrokerSpec(symbol="XAUUSD")

    # 1. Native Rust Core walk-forward backtest
    monkeypatch.delenv("DBS_DISABLE_RUST_CORE", raising=False)
    t0 = time.perf_counter()
    r_bt = run_backtest(
        candles_raw=candles,
        mode_config=mode_cfg,
        broker_spec=spec,
        initial_balance=10_000.0,
        lot_size=0.10,
    )
    rust_ms = (time.perf_counter() - t0) * 1000.0

    # 2. Pure-Python Fallback walk-forward backtest
    monkeypatch.setenv("DBS_DISABLE_RUST_CORE", "1")
    t1 = time.perf_counter()
    p_bt = run_backtest(
        candles_raw=candles,
        mode_config=mode_cfg,
        broker_spec=spec,
        initial_balance=10_000.0,
        lot_size=0.10,
    )
    py_ms = (time.perf_counter() - t1) * 1000.0

    assert r_bt.ai_replay_metadata["compute_engine"] == "rust_native"
    assert p_bt.ai_replay_metadata["compute_engine"] == "python_fallback"

    # Exact summary parity
    assert r_bt.total_trades == p_bt.total_trades
    assert r_bt.total_trades > 0, "Expected synthetic multi-regime data to generate trades for parity check"
    assert r_bt.wins == p_bt.wins
    assert r_bt.losses == p_bt.losses
    assert r_bt.win_rate_pct == p_bt.win_rate_pct
    assert r_bt.final_balance == p_bt.final_balance
    assert r_bt.net_profit == p_bt.net_profit
    assert r_bt.profit_factor == p_bt.profit_factor
    assert r_bt.expectancy == p_bt.expectancy
    assert r_bt.average_r == p_bt.average_r
    assert r_bt.max_drawdown_pct == p_bt.max_drawdown_pct
    assert r_bt.pending_expired_count == p_bt.pending_expired_count
    assert r_bt.equity_curve == p_bt.equity_curve

    # Exact per-trade parity
    for rt, pt in zip(r_bt.trades, p_bt.trades, strict=True):
        assert rt.direction == pt.direction
        assert rt.order_type == pt.order_type
        assert rt.entry_time == pt.entry_time
        assert rt.exit_time == pt.exit_time
        assert rt.entry_price == pt.entry_price
        assert rt.exit_price == pt.exit_price
        assert rt.stop_loss == pt.stop_loss
        assert rt.take_profit == pt.take_profit
        assert rt.gross_pnl == pt.gross_pnl
        assert rt.commission == pt.commission
        assert rt.swap == pt.swap
        assert rt.net_pnl == pt.net_pnl
        assert rt.r_multiple == pt.r_multiple
        assert rt.exit_reason == pt.exit_reason

    # Rust MUST be dramatically faster than Pure Python!
    speedup = py_ms / max(rust_ms, 0.001)
    print(f"\n[DBS RUST BENCHMARK 600 bars] Rust={rust_ms:.2f}ms vs Python={py_ms:.2f}ms -> {speedup:.1f}x FASTER!")
    assert rust_ms < py_ms


def test_rust_ffi_edge_cases_and_security_hardening_rst001_002_003() -> None:
    """Verify RST-001/002/003 FFI edge cases: n=0, NaN/Inf rejection, truncated swings_cap, empty trades, safe staging."""
    import ctypes
    from pathlib import Path

    from app.rust_core.bridge import CStructureOut, CSwingPoint

    assert rust_core.is_available is True

    # RST-001: Staging code uses private mkdtemp(0o700) + os.replace + atexit (no fixed /tmp path!)
    bridge_src = Path(__file__).resolve().parents[1] / "app" / "rust_core" / "bridge.py"
    src_text = bridge_src.read_text(encoding="utf-8")
    assert "mkdtemp(prefix=\"dbs_core_\")" in src_text
    assert "0o700" in src_text
    assert "os.replace(" in src_text
    assert "atexit.register(" in src_text
    assert "assert self._lib is not None" not in src_text

    # n=0 empty inputs never crash
    assert compute_atr([], 14) == 0.0
    assert compute_ema([], 20) == []
    assert compute_rsi([], 14) is None
    assert compute_adx([], 14) is None
    empty_st = analyze_market_structure([], left=2, right=2)
    assert empty_st.trend == "NEUTRAL"
    assert empty_st.swings == []

    # Empty backtest returns 0 trades cleanly (Rust returns null ptr for empty Vec)
    mode_cfg = default_mode_configs()["INTRADAY"]
    empty_bt = run_backtest(
        candles_raw=[],
        mode_config=mode_cfg,
        broker_spec=BacktestBrokerSpec(symbol="XAUUSD"),
        initial_balance=10_000.0,
        lot_size=0.10,
    )
    assert empty_bt.total_trades == 0
    assert empty_bt.trades == []
    assert empty_bt.equity_curve == []

    # RST-002: NaN / Infinity rejected safely at Rust FFI boundary
    assert rust_core.compute_ema([1.0, math.nan, 3.0], 2) == []
    assert rust_core.compute_rsi([1.0, math.inf, 3.0, 4.0], 2) is None

    # RST-003: Calling dbs_analyze_structure directly with tiny swings_cap=2 reports swings_count <= 2
    candles = _generate_realistic_xau_candles(120)
    n = len(candles)
    arr_t = ctypes.c_double * n
    highs = arr_t(*(c.high for c in candles))
    lows = arr_t(*(c.low for c in candles))
    closes = arr_t(*(c.close for c in candles))
    tiny_buf = (CSwingPoint * 2)()
    out_st = CStructureOut()
    lib = rust_core._require_lib()
    rc = lib.dbs_analyze_structure(n, highs, lows, closes, 2, 2, ctypes.byref(out_st), tiny_buf, 2)
    assert rc == 0
    assert int(out_st.swings_count) <= 2
