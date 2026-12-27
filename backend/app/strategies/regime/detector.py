"""Deterministic Non-Repainting Market Regime Detector.

Classifies closed candles into TREND_IMPULSE, TREND_PULLBACK, RANGE, or EXHAUSTION
using Kaufman Efficiency Ratio, ATR expansion, consecutive directional closes,
and confirmation-timeframe EMA slope.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from app.market_data.validator import Candle
from app.strategies.smc.indicators import compute_atr, compute_ema


class RegimeType(StrEnum):
    TREND_IMPULSE = "TREND_IMPULSE"
    TREND_PULLBACK = "TREND_PULLBACK"
    RANGE = "RANGE"
    EXHAUSTION = "EXHAUSTION"


@dataclass(frozen=True)
class RegimeAssessment:
    regime: RegimeType
    efficiency_ratio: float
    atr_expansion: float
    consecutive_dir_bars: int
    consecutive_direction: str | None  # BUY | SELL | None
    leg_atr_distance: float
    conf_ema_slope_atr: float
    trend_direction: str | None  # BUY | SELL | None


def compute_kaufman_er(closes: list[float], period: int = 10) -> float:
    """Compute Kaufman Efficiency Ratio on closed prices (0.0 = choppy, 1.0 = pure trend)."""
    if len(closes) < period + 1 or period <= 0:
        return 0.0
    window = closes[-(period + 1) :]
    net_change = abs(window[-1] - window[0])
    volatility = sum(abs(window[i] - window[i - 1]) for i in range(1, len(window)))
    if volatility <= 1e-12:
        return 0.0
    return round(min(1.0, net_change / volatility), 4)


def count_consecutive_directional_bars(candles: list[Candle]) -> tuple[int, str | None]:
    """Count consecutive closed bullish or bearish bars ending at the most recent bar."""
    if not candles:
        return 0, None
    last = candles[-1]
    if last.close > last.open:
        direction = "BUY"
    elif last.close < last.open:
        direction = "SELL"
    else:
        return 0, None

    count = 0
    for c in reversed(candles):
        if direction == "BUY" and c.close > c.open:
            count += 1
        elif direction == "SELL" and c.close < c.open:
            count += 1
        else:
            break
    return count, direction


def compute_recent_leg_atr_distance(candles: list[Candle], atr: float, lookback: int = 10) -> float:
    """Measure the directional excursion of the latest leg in multiples of ATR."""
    if len(candles) < 3 or atr <= 0:
        return 0.0
    window = candles[-lookback:] if len(candles) >= lookback else candles
    last = window[-1]
    if last.close >= window[0].open:
        origin = min(c.low for c in window)
        return round(max(0.0, (last.close - origin) / atr), 3)
    origin = max(c.high for c in window)
    return round(max(0.0, (origin - last.close) / atr), 3)


def detect_market_regime(
    entry_candles: list[Candle],
    confirmation_candles: list[Candle] | None = None,
    *,
    atr: float | None = None,
    er_period: int = 10,
    impulse_er_min: float = 0.45,
    impulse_atr_exp_min: float = 1.05,
    exhaustion_atr_mult: float = 2.8,
    exhaustion_max_bars: int = 5,
) -> RegimeAssessment:
    """Classify the current market regime strictly from closed candles (zero I/O, non-repainting).

    Parameters:
        entry_candles: Closed candles on the mode's entry timeframe.
        confirmation_candles: Optional closed candles on the confirmation timeframe (e.g. M15 for SCALPING).
        atr: Precomputed ATR on entry_candles (computed internally if None).
        er_period: Lookback window for Kaufman Efficiency Ratio.
        impulse_er_min: Minimum ER to classify as TREND_IMPULSE.
        impulse_atr_exp_min: Minimum short/long ATR ratio for TREND_IMPULSE.
        exhaustion_atr_mult: Leg distance in ATR multiples above which regime is EXHAUSTION.
        exhaustion_max_bars: Consecutive directional bars at/above which regime is EXHAUSTION.

    Returns:
        RegimeAssessment detailing regime type and supporting quantitative metrics.
    """
    if len(entry_candles) < 6:
        return RegimeAssessment(
            regime=RegimeType.RANGE,
            efficiency_ratio=0.0,
            atr_expansion=1.0,
            consecutive_dir_bars=0,
            consecutive_direction=None,
            leg_atr_distance=0.0,
            conf_ema_slope_atr=0.0,
            trend_direction=None,
        )

    eff_atr = atr if (atr is not None and atr > 0) else compute_atr(entry_candles, period=14)
    atr_short = compute_atr(entry_candles, period=5)
    atr_long = compute_atr(entry_candles, period=20)
    atr_exp = round(atr_short / atr_long, 3) if atr_long > 1e-12 else 1.0

    closes = [c.close for c in entry_candles]
    er = compute_kaufman_er(closes, period=min(er_period, len(closes) - 1))
    consec_bars, consec_dir = count_consecutive_directional_bars(entry_candles)
    leg_atr = compute_recent_leg_atr_distance(entry_candles, eff_atr, lookback=10)

    # Confirmation-TF EMA20 slope normalized by confirmation ATR (or entry EMA20 if conf unavailable)
    conf_slope_atr = 0.0
    slope_src = confirmation_candles if (confirmation_candles and len(confirmation_candles) >= 8) else entry_candles
    slope_closes = [c.close for c in slope_src]
    ema_vals = compute_ema(slope_closes, period=20)
    slope_atr = compute_atr(slope_src, period=14)
    if len(ema_vals) >= 4 and slope_atr > 1e-12:
        conf_slope_atr = round((ema_vals[-1] - ema_vals[-4]) / slope_atr, 3)

    trend_dir: str | None = None
    if conf_slope_atr >= 0.12:
        trend_dir = "BUY"
    elif conf_slope_atr <= -0.12:
        trend_dir = "SELL"
    elif len(ema_vals) >= 2:
        if entry_candles[-1].close > ema_vals[-1] and closes[-1] > closes[max(0, len(closes) - 6)]:
            trend_dir = "BUY"
        elif entry_candles[-1].close < ema_vals[-1] and closes[-1] < closes[max(0, len(closes) - 6)]:
            trend_dir = "SELL"

    # Priority 1: Exhaustion (overextended leg or too many consecutive bars without pullback)
    if leg_atr >= exhaustion_atr_mult or consec_bars >= exhaustion_max_bars:
        return RegimeAssessment(
            regime=RegimeType.EXHAUSTION,
            efficiency_ratio=er,
            atr_expansion=atr_exp,
            consecutive_dir_bars=consec_bars,
            consecutive_direction=consec_dir,
            leg_atr_distance=leg_atr,
            conf_ema_slope_atr=conf_slope_atr,
            trend_direction=trend_dir or consec_dir,
        )

    # Priority 2: Strong Trend Impulse
    if er >= impulse_er_min and atr_exp >= impulse_atr_exp_min and trend_dir is not None:
        return RegimeAssessment(
            regime=RegimeType.TREND_IMPULSE,
            efficiency_ratio=er,
            atr_expansion=atr_exp,
            consecutive_dir_bars=consec_bars,
            consecutive_direction=consec_dir,
            leg_atr_distance=leg_atr,
            conf_ema_slope_atr=conf_slope_atr,
            trend_direction=trend_dir,
        )

    # Priority 3: Trend Pullback (directional bias present with moderate efficiency)
    if trend_dir is not None and (er >= 0.25 or abs(conf_slope_atr) >= 0.18):
        return RegimeAssessment(
            regime=RegimeType.TREND_PULLBACK,
            efficiency_ratio=er,
            atr_expansion=atr_exp,
            consecutive_dir_bars=consec_bars,
            consecutive_direction=consec_dir,
            leg_atr_distance=leg_atr,
            conf_ema_slope_atr=conf_slope_atr,
            trend_direction=trend_dir,
        )

    # Priority 4: Range / Consolidation
    return RegimeAssessment(
        regime=RegimeType.RANGE,
        efficiency_ratio=er,
        atr_expansion=atr_exp,
        consecutive_dir_bars=consec_bars,
        consecutive_direction=consec_dir,
        leg_atr_distance=leg_atr,
        conf_ema_slope_atr=conf_slope_atr,
        trend_direction=trend_dir,
    )
