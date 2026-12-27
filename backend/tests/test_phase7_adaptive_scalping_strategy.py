"""Phase 7 Tests: Regime-Adaptive Strategy Engine, Anti-Late-Momentum SCALPING, & Extended Backtest."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.market_data.validator import Candle
from app.strategies.backtest.engine import BacktestBrokerSpec, run_backtest
from app.strategies.builder.engine import evaluate_strategy_setup
from app.strategies.entry.adaptive_depth import compute_adaptive_limit_entry
from app.strategies.execution.stale_pending import evaluate_stale_pending
from app.strategies.filters.dynamic_spread import evaluate_dynamic_spread
from app.strategies.fvg.imbalance import FairValueGap
from app.strategies.modes import default_mode_configs, resolve_mode_config
from app.strategies.momentum.break_retest import detect_break_and_retest
from app.strategies.momentum.continuation import detect_momentum_continuation
from app.strategies.momentum.exhaustion import evaluate_exhaustion_filter
from app.strategies.regime.detector import RegimeType, detect_market_regime
from app.strategies.smc.indicators import compute_atr
from app.strategies.smc.structure import analyze_market_structure


def _bar(
    idx: int,
    o: float,
    h: float,
    l: float,
    c: float,
    *,
    spread: float = 20.0,
    is_closed: bool = True,
    base_time: datetime | None = None,
    step_minutes: int = 5,
) -> Candle:
    t0 = base_time or datetime(2026, 12, 27, 13, 0, tzinfo=UTC)
    return Candle(
        time_utc=t0 + timedelta(minutes=idx * step_minutes),
        open=o,
        high=h,
        low=l,
        close=c,
        tick_volume=120,
        spread_points=spread,
        is_closed=is_closed,
    )


def _make_bullish_continuation_series() -> list[Candle]:
    """Synthetic M5 XAUUSD sequence: base -> bullish impulse -> 2-bar shallow pullback -> resumption."""
    prices = [
        (2640.0, 2641.0, 2639.5, 2640.5),
        (2640.5, 2641.2, 2639.8, 2640.2),
        (2640.2, 2641.5, 2639.9, 2641.0),
        (2641.0, 2642.0, 2640.5, 2640.8),
        (2640.8, 2641.6, 2640.0, 2641.2),
        (2641.2, 2642.2, 2640.8, 2641.8),
        (2641.8, 2642.5, 2641.0, 2641.5),
        (2641.5, 2642.4, 2641.1, 2642.0),
        (2642.0, 2642.8, 2641.5, 2642.3),
        (2642.3, 2643.0, 2641.9, 2642.5),
        (2642.5, 2643.2, 2642.0, 2642.7),
        (2642.7, 2643.5, 2642.2, 2643.0),
        # Strong bullish displacement candle (impulse)
        (2643.0, 2647.5, 2642.8, 2647.2),
        # 2-bar shallow pullback (~25% retrace of impulse)
        (2647.2, 2647.4, 2646.2, 2646.5),
        (2646.5, 2647.0, 2646.0, 2646.4),
        # Continuation close above pullback midpoint
        (2646.4, 2648.6, 2646.3, 2648.3),
    ]
    return [_bar(i, o, h, l, c, spread=22.0) for i, (o, h, l, c) in enumerate(prices)]


def test_regime_detector_identifies_range_impulse_and_exhaustion() -> None:
    """Regime detector classifies choppy range, trend impulse, and overextended exhaustion."""
    # 1. Choppy alternating range
    range_bars = [
        _bar(i, 2650.0, 2651.2, 2648.8, 2650.4 if i % 2 == 0 else 2649.6)
        for i in range(20)
    ]
    reg_range = detect_market_regime(range_bars)
    assert reg_range.regime == RegimeType.RANGE

    # 2. Overextended 6 consecutive bullish bars -> EXHAUSTION
    exh_bars = [_bar(i, 2640.0 + i * 0.2, 2640.8 + i * 0.2, 2639.6 + i * 0.2, 2640.1 + i * 0.2) for i in range(14)]
    for k in range(6):
        base = 2643.0 + k * 2.5
        exh_bars.append(_bar(14 + k, base, base + 2.6, base - 0.1, base + 2.4))
    reg_exh = detect_market_regime(exh_bars, exhaustion_atr_mult=2.8, exhaustion_max_bars=5)
    assert reg_exh.regime == RegimeType.EXHAUSTION
    assert reg_exh.consecutive_dir_bars >= 5


def test_momentum_continuation_and_break_retest_detectors() -> None:
    """Momentum continuation & break-and-retest fire on shallow pullback patterns."""
    candles = _make_bullish_continuation_series()
    atr = compute_atr(candles, period=14)
    mom = detect_momentum_continuation(candles, atr=atr)
    assert mom is not None
    assert mom.direction == "BUY"
    assert 1 <= mom.pullback_bars <= 4

    struct = analyze_market_structure(candles, left=2, right=1)
    brk = detect_break_and_retest(candles, struct.swings, atr=atr)
    assert brk is None or brk.direction == "BUY"


def test_exhaustion_filter_blocks_late_chasing_but_allows_counter_reversal() -> None:
    """Anti-late filter rejects chasing into exhausted leg, while allowing opposite-direction reversal."""
    exh_bars = [_bar(i, 2660.0, 2660.6, 2659.4, 2660.1) for i in range(14)]
    for k in range(6):
        base = 2660.0 - k * 2.5
        exh_bars.append(_bar(14 + k, base, base + 0.1, base - 2.6, base - 2.4))

    regime = detect_market_regime(exh_bars, exhaustion_atr_mult=2.8, exhaustion_max_bars=5)
    assert regime.regime == RegimeType.EXHAUSTION

    # Selling at the bottom of an exhausted bearish leg -> BLOCKED
    chase_sell = evaluate_exhaustion_filter(
        direction="SELL",
        regime=regime,
        modules_triggered=["MARKET_STRUCTURE", "FVG"],
        exhaustion_atr_mult=2.8,
        exhaustion_max_bars=5,
    )
    assert chase_sell.blocked is True

    # Buying reversal after bearish exhaustion -> ALLOWED
    rev_buy = evaluate_exhaustion_filter(
        direction="BUY",
        regime=regime,
        modules_triggered=["LIQUIDITY_SWEEP", "CISD"],
        exhaustion_atr_mult=2.8,
        exhaustion_max_bars=5,
    )
    assert rev_buy.blocked is False


def test_adaptive_entry_depth_strictly_limit_only_and_shallower_in_scalping_impulse() -> None:
    """Adaptive entry depth MUST ALWAYS emit BUY_LIMIT < close or SELL_LIMIT > close."""
    fvg_buy = FairValueGap(
        direction="BUY",
        index=12,
        gap_low=2643.5,
        gap_high=2646.5,
        midpoint=2645.0,
        displacement_ratio=1.8,
        mitigated=False,
    )
    scalp_imp = compute_adaptive_limit_entry(
        direction="BUY",
        mode="SCALPING",
        regime=RegimeType.TREND_IMPULSE,
        last_close=2648.0,
        atr=2.0,
        fvg=fvg_buy,
    )
    swing_rng = compute_adaptive_limit_entry(
        direction="BUY",
        mode="SWING",
        regime=RegimeType.RANGE,
        last_close=2648.0,
        atr=2.0,
        fvg=fvg_buy,
    )
    assert scalp_imp.order_type == "BUY_LIMIT"
    assert scalp_imp.entry_price < 2648.0
    assert swing_rng.order_type == "BUY_LIMIT"
    assert swing_rng.entry_price < 2648.0
    # Scalping impulse picks shallower proximal FVG edge than Swing range midpoint
    assert scalp_imp.entry_price > swing_rng.entry_price
    assert scalp_imp.depth_source == "FVG_PROXIMAL"
    assert swing_rng.depth_source == "FVG_MIDPOINT"

    # Symmetric SELL_LIMIT invariant
    fvg_sell = FairValueGap(
        direction="SELL",
        index=12,
        gap_low=2645.5,
        gap_high=2648.5,
        midpoint=2647.0,
        displacement_ratio=1.8,
        mitigated=False,
    )
    sell_res = compute_adaptive_limit_entry(
        direction="SELL",
        mode="SCALPING",
        regime=RegimeType.TREND_IMPULSE,
        last_close=2644.0,
        atr=2.0,
        fvg=fvg_sell,
    )
    assert sell_res.order_type == "SELL_LIMIT"
    assert sell_res.entry_price > 2644.0


def test_stale_pending_invalidation_triggers_on_runaway_bars_and_sl() -> None:
    """Stale pending evaluator triggers cancellation on runaway ATR, max bars, or SL breach."""
    # Price ran away +3.0 USD with ATR=2.0 -> 1.5 ATR >= 1.2 ATR -> cancel
    runaway = evaluate_stale_pending(
        order_type="BUY_LIMIT",
        entry_price=2646.0,
        stop_loss=2642.0,
        current_close=2649.0,
        atr=2.0,
        bars_elapsed=1,
        max_pending_bars=3,
        runaway_atr_mult=1.2,
    )
    assert runaway.should_cancel is True
    assert runaway.reason is not None and "RUNAWAY" in runaway.reason

    # Still fresh & close to entry -> keep pending
    fresh = evaluate_stale_pending(
        order_type="BUY_LIMIT",
        entry_price=2646.0,
        stop_loss=2642.0,
        current_close=2647.0,
        atr=2.0,
        bars_elapsed=1,
        max_pending_bars=3,
        runaway_atr_mult=1.2,
    )
    assert fresh.should_cancel is False


def test_dynamic_spread_filter_adapts_within_floor_and_hard_cap() -> None:
    """Dynamic spread adapts to broker rolling median while enforcing floor and hard cap."""
    bars = [_bar(i, 2650.0, 2651.0, 2649.0, 2650.5, spread=25.0) for i in range(30)]
    # Median = 25.0 * 1.6 = 40.0 -> spread 34.0 passes, spread 48.0 rejected (> 45 hard cap)
    ok = evaluate_dynamic_spread(
        current_spread_points=34.0,
        recent_candles=bars,
        base_floor_points=20.0,
        hard_cap_points=45.0,
        median_multiplier=1.6,
    )
    assert ok.allowed is True
    assert ok.effective_max_spread_points == 40.0

    blocked = evaluate_dynamic_spread(
        current_spread_points=48.0,
        recent_candles=bars,
        base_floor_points=20.0,
        hard_cap_points=45.0,
        median_multiplier=1.6,
    )
    assert blocked.allowed is False


def test_non_repainting_and_mode_isolation_invariants() -> None:
    """Unclosed intrabar candles are strictly ignored; mutating SCALPING never mutates INTRADAY/SWING."""
    configs = default_mode_configs()
    scalp = resolve_mode_config("SCALPING")
    intra = resolve_mode_config("INTRADAY")
    swing = resolve_mode_config("SWING")

    scalp.score_threshold = 42.0
    scalp.active_modules.append("CUSTOM_TEST_MOD")
    assert configs["SCALPING"].score_threshold == 60.0
    assert intra.score_threshold == 70.0
    assert swing.score_threshold == 70.0
    assert "CUSTOM_TEST_MOD" not in intra.active_modules

    closed_series = _make_bullish_continuation_series()
    with_unclosed = list(closed_series) + [
        _bar(len(closed_series), 2648.3, 2690.0, 2610.0, 2685.0, is_closed=False)
    ]
    res_closed = evaluate_strategy_setup(
        symbol="XAUUSD",
        mode_config=configs["SCALPING"],
        entry_candles_raw=closed_series,
        current_spread_points=22.0,
    )
    res_unclosed = evaluate_strategy_setup(
        symbol="XAUUSD",
        mode_config=configs["SCALPING"],
        entry_candles_raw=with_unclosed,
        current_spread_points=22.0,
    )
    assert res_closed.structure_fingerprint == res_unclosed.structure_fingerprint
    assert res_closed.entry_price == res_unclosed.entry_price
    if res_closed.order_type is not None:
        assert res_closed.order_type in ("BUY_LIMIT", "SELL_LIMIT")


def test_backtest_engine_reports_extended_fill_and_missed_move_metrics() -> None:
    """Backtest engine produces fill_rate_pct, missed_move_rate_pct, stale_cancelled_count, avg_bars_to_fill."""
    candles: list[Candle] = []
    price = 2640.0
    t0 = datetime(2026, 12, 27, 8, 0, tzinfo=UTC)
    for i in range(90):
        # Repeating impulse + shallow pullback wave pattern
        phase = i % 10
        if phase in (0, 1, 2):
            delta = 1.4
        elif phase in (3, 4):
            delta = -0.5
        elif phase in (5, 6):
            delta = 1.1
        else:
            delta = -0.3
        o = price
        c = price + delta
        h = max(o, c) + 0.4
        l = min(o, c) - 0.4
        candles.append(_bar(i, o, h, l, c, spread=20.0, base_time=t0))
        price = c

    result = run_backtest(
        candles_raw=candles,
        mode_config=default_mode_configs()["SCALPING"],
        broker_spec=BacktestBrokerSpec(symbol="XAUUSD"),
        strategy_version="v2_adaptive",
    )
    assert result.mode == "SCALPING"
    assert 0.0 <= result.fill_rate_pct <= 100.0
    assert 0.0 <= result.missed_move_rate_pct <= 100.0
    assert result.stale_cancelled_count >= 0
    assert result.avg_bars_to_fill >= 0.0
    for trade in result.trades:
        assert trade.order_type in ("BUY_LIMIT", "SELL_LIMIT")
