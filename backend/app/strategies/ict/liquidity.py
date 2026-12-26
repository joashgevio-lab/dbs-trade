"""ICT Liquidity Pools (EQH/EQL, BSL/SSL), Liquidity Sweep, Order Block, and Premium/Discount."""

from __future__ import annotations

from dataclasses import dataclass

from app.market_data.validator import Candle
from app.strategies.smc.structure import SwingPoint


@dataclass(frozen=True)
class LiquiditySweep:
    direction: str  # BUY (swept SSL below low) | SELL (swept BSL above high)
    swept_level: float
    sweep_candle_index: int
    equal_pool: bool


@dataclass(frozen=True)
class OrderBlock:
    direction: str  # BUY (bullish OB) | SELL (bearish OB)
    index: int
    zone_low: float
    zone_high: float


@dataclass(frozen=True)
class DealingRange:
    range_low: float
    range_high: float
    equilibrium: float
    current_zone: str  # DISCOUNT | PREMIUM | EQUILIBRIUM


def detect_liquidity_sweep(
    candles: list[Candle],
    swings: list[SwingPoint],
    *,
    tolerance_atr_ratio: float = 0.15,
    atr: float = 1.0,
    lookback_bars: int = 5,
) -> LiquiditySweep | None:
    """Detect a closed-candle sweep of confirmed swing low (SSL -> bullish) or swing high (BSL -> bearish)."""
    if len(candles) < 5 or not swings:
        return None
    tol = max(atr * tolerance_atr_ratio, 1e-6)
    highs = [s for s in swings if s.kind == "HIGH"]
    lows = [s for s in swings if s.kind == "LOW"]

    recent_start = max(0, len(candles) - lookback_bars)
    for idx in range(len(candles) - 1, recent_start - 1, -1):
        c = candles[idx]
        # Check SSL sweep (wick below confirmed swing low, close back above it)
        prior_lows = [s for s in lows if s.confirmed_at_index < idx]
        if prior_lows:
            ref_low = prior_lows[-1]
            eq_low = any(abs(s.price - ref_low.price) <= tol for s in prior_lows[:-1])
            if c.low < ref_low.price and c.close > ref_low.price:
                return LiquiditySweep(
                    direction="BUY",
                    swept_level=ref_low.price,
                    sweep_candle_index=idx,
                    equal_pool=eq_low,
                )
        # Check BSL sweep (wick above confirmed swing high, close back below it)
        prior_highs = [s for s in highs if s.confirmed_at_index < idx]
        if prior_highs:
            ref_high = prior_highs[-1]
            eq_high = any(abs(s.price - ref_high.price) <= tol for s in prior_highs[:-1])
            if c.high > ref_high.price and c.close < ref_high.price:
                return LiquiditySweep(
                    direction="SELL",
                    swept_level=ref_high.price,
                    sweep_candle_index=idx,
                    equal_pool=eq_high,
                )
    return None


def detect_order_block(
    candles: list[Candle],
    *,
    direction: str,
    atr: float,
    displacement_mult: float = 1.1,
    lookback: int = 12,
) -> OrderBlock | None:
    """Find the last opposing candle immediately preceding a strong displacement candle."""
    if len(candles) < 4 or atr <= 0:
        return None
    start = max(1, len(candles) - lookback)
    for i in range(len(candles) - 1, start, -1):
        c = candles[i]
        body = abs(c.close - c.open)
        if direction == "BUY" and c.close > c.open and body >= atr * displacement_mult:
            # Find last bearish candle before displacement
            for j in range(i - 1, max(0, i - 5) - 1, -1):
                prev = candles[j]
                if prev.close < prev.open:
                    return OrderBlock(direction="BUY", index=j, zone_low=prev.low, zone_high=prev.open)
        elif direction == "SELL" and c.close < c.open and body >= atr * displacement_mult:
            for j in range(i - 1, max(0, i - 5) - 1, -1):
                prev = candles[j]
                if prev.close > prev.open:
                    return OrderBlock(direction="SELL", index=j, zone_low=prev.open, zone_high=prev.high)
    return None


def compute_dealing_range(candles: list[Candle], lookback: int = 30) -> DealingRange | None:
    if len(candles) < 5:
        return None
    window = candles[-lookback:] if len(candles) >= lookback else candles
    r_high = max(c.high for c in window)
    r_low = min(c.low for c in window)
    if r_high <= r_low:
        return None
    eq = (r_high + r_low) / 2.0
    last_close = candles[-1].close
    if last_close < eq:
        zone = "DISCOUNT"
    elif last_close > eq:
        zone = "PREMIUM"
    else:
        zone = "EQUILIBRIUM"
    return DealingRange(range_low=r_low, range_high=r_high, equilibrium=eq, current_zone=zone)
