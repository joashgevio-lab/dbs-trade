"""Phase 3 Automated Tests: SMC/ICT/CISD/FVG Modules, Non-Repainting, Mode Isolation, Backtest Engine."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.market_data.validator import Candle, filter_closed_candles
from app.strategies.backtest.engine import BacktestBrokerSpec, run_backtest
from app.strategies.builder.engine import evaluate_strategy_setup
from app.strategies.cisd.delivery import detect_cisd
from app.strategies.fvg.imbalance import detect_latest_fvg
from app.strategies.ict.liquidity import compute_dealing_range, detect_liquidity_sweep
from app.strategies.modes import default_mode_configs
from app.strategies.smc.indicators import compute_atr
from app.strategies.smc.structure import analyze_market_structure, detect_confirmed_swings


def _make_bullish_smc_series() -> list[Candle]:
    """Build deterministic closed XAUUSD candles exhibiting swing low, sweep, CISD, and bullish FVG."""
    base = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)  # London/NY overlap
    # Prices form a clear swing low around bar 8 (2640.0), rally, pull back, sweep below 2640.0 at bar 18,
    # then displace strongly upward creating CISD + bullish FVG.
    ohlc = [
        (2648.0, 2650.0, 2647.0, 2649.0),
        (2649.0, 2651.0, 2648.0, 2650.0),
        (2650.0, 2652.0, 2648.5, 2649.0),
        (2649.0, 2650.0, 2646.0, 2647.0),
        (2647.0, 2648.0, 2644.0, 2645.0),
        (2645.0, 2646.0, 2642.0, 2643.0),
        (2643.0, 2644.0, 2641.0, 2642.0),
        (2642.0, 2643.0, 2640.5, 2641.5),
        (2641.5, 2642.5, 2640.0, 2641.8),  # Swing low = 2640.0 (confirmed at bar 10)
        (2641.8, 2644.0, 2641.0, 2643.5),
        (2643.5, 2646.0, 2643.0, 2645.5),
        (2645.5, 2649.0, 2645.0, 2648.5),
        (2648.5, 2651.0, 2647.5, 2650.0),  # Swing high = 2651.0
        (2650.0, 2650.5, 2647.0, 2647.5),
        (2647.5, 2648.0, 2644.5, 2645.0),
        (2645.0, 2646.0, 2642.5, 2643.0),
        (2643.0, 2643.5, 2641.0, 2641.5),
        (2641.5, 2642.0, 2640.2, 2640.6),
        (2640.6, 2641.5, 2638.8, 2640.4),  # SSL sweep below 2640.0 & closes above 2640.0 (bar 18)
        (2640.4, 2646.0, 2640.2, 2645.8),  # Strong bullish displacement (bar 19, middle of FVG)
        (2645.8, 2650.8, 2644.2, 2650.5),  # Bullish FVG: bar18.high (2641.5) < bar20.low (2644.2) + CISD above 2650.0!
    ]
    return [
        Candle(
            time_utc=base + timedelta(minutes=15 * idx),
            open=o,
            high=h,
            low=lo,
            close=c,
            tick_volume=1000,
            spread_points=15.0,
            is_closed=True,
        )
        for idx, (o, h, lo, c) in enumerate(ohlc)
    ]


def test_unclosed_candle_excluded_by_default():
    candles = _make_bullish_smc_series()
    unclosed = Candle(
        time_utc=candles[-1].time_utc + timedelta(minutes=15),
        open=2648.5,
        high=2660.0,
        low=2648.0,
        close=2659.0,
        is_closed=False,
    )
    filtered = filter_closed_candles(candles + [unclosed], allow_intrabar_risky=False)
    assert len(filtered) == len(candles)
    assert all(c.is_closed for c in filtered)


def test_swings_non_repainting_zero_lookahead():
    candles = _make_bullish_smc_series()
    # Confirmed swings at prefix length 14 must remain identical when future bars are appended
    swings_prefix = detect_confirmed_swings(candles[:14], left=2, right=2)
    swings_full = detect_confirmed_swings(candles, left=2, right=2)
    for sp in swings_prefix:
        assert sp in swings_full
        assert sp.confirmed_at_index < 14


def test_smc_ict_cisd_fvg_modules_and_limit_only_setup():
    candles = _make_bullish_smc_series()
    atr = compute_atr(candles)
    struct = analyze_market_structure(candles)
    sweep = detect_liquidity_sweep(candles, struct.swings, atr=atr)
    cisd = detect_cisd(candles)
    fvg = detect_latest_fvg(candles, atr=atr)
    dr = compute_dealing_range(candles)

    assert sweep is not None and sweep.direction == "BUY"
    assert cisd is not None and cisd.direction == "BUY"
    assert fvg is not None and fvg.direction == "BUY"
    assert dr is not None

    mode_cfg = default_mode_configs()["INTRADAY"]
    mode_cfg.score_threshold = 50.0
    setup = evaluate_strategy_setup(
        symbol="XAUUSD",
        mode_config=mode_cfg,
        entry_candles_raw=candles,
        current_spread_points=15.0,
    )
    assert setup.valid is True
    assert setup.direction == "BUY"
    assert setup.order_type == "BUY_LIMIT"
    assert setup.entry_price is not None and setup.entry_price < candles[-1].close
    assert setup.stop_loss_price is not None and setup.stop_loss_price < setup.entry_price
    assert setup.take_profit_price is not None and setup.take_profit_price > setup.entry_price
    assert "LIQUIDITY_SWEEP" in setup.modules_triggered
    assert "CISD" in setup.modules_triggered
    assert "FVG" in setup.modules_triggered


def test_three_trading_modes_are_strictly_independent():
    modes = default_mode_configs()
    assert set(modes.keys()) == {"SCALPING", "INTRADAY", "SWING"}
    assert modes["SCALPING"].entry_timeframe != modes["SWING"].entry_timeframe
    assert modes["SCALPING"].max_spread_points < modes["INTRADAY"].max_spread_points < modes["SWING"].max_spread_points
    assert modes["SCALPING"].allow_overnight is False
    assert modes["INTRADAY"].allow_overnight is False
    assert modes["SWING"].allow_overnight is False  # Safe default until user enables

    # Mutating one mode must never affect another
    modes["SCALPING"].score_threshold = 99.0
    assert modes["INTRADAY"].score_threshold != 99.0


def test_backtest_engine_non_repainting_and_pending_fill():
    candles = _make_bullish_smc_series()
    last_t = candles[-1].time_utc
    # Add retracement bar that fills BUY_LIMIT around 2642.85, then rallies to hit TP!
    follow_up = [
        Candle(last_t + timedelta(minutes=15), 2648.5, 2649.0, 2642.0, 2645.0, 900, 15.0, True),
        Candle(last_t + timedelta(minutes=30), 2645.0, 2652.0, 2644.5, 2651.5, 900, 15.0, True),
        Candle(last_t + timedelta(minutes=45), 2651.5, 2662.0, 2651.0, 2660.0, 900, 15.0, True),
        Candle(last_t + timedelta(minutes=60), 2660.0, 2665.0, 2659.0, 2664.0, 900, 15.0, True),
    ]
    mode_cfg = default_mode_configs()["INTRADAY"]
    mode_cfg.score_threshold = 50.0
    res = run_backtest(
        candles_raw=candles + follow_up,
        mode_config=mode_cfg,
        broker_spec=BacktestBrokerSpec(symbol="XAUUSD"),
        initial_balance=10_000.0,
        lot_size=0.10,
    )
    assert res.total_trades >= 1
    assert res.trades[0].order_type == "BUY_LIMIT"
    assert res.trades[0].exit_reason == "TP_HIT"
    assert res.final_balance > res.initial_balance
    assert len(res.assumptions_and_limitations) >= 3
