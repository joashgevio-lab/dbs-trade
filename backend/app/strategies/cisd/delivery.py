"""CISD (Change in State of Delivery) algorithmic detector on closed candles."""

from __future__ import annotations

from dataclasses import dataclass

from app.market_data.validator import Candle


@dataclass(frozen=True)
class CISDSignal:
    direction: str  # BUY | SELL
    trigger_index: int
    delivery_level: float


def detect_cisd(candles: list[Candle], lookback: int = 8) -> CISDSignal | None:
    """Detect Change in State of Delivery (CISD).

    Bullish CISD: After a series of one or more down-close candles, a subsequent closed candle
    closes decisively above the opening price of the first down-close candle in that delivery leg.
    Bearish CISD: Symmetric inverse after a series of up-close candles.
    """
    if len(candles) < 4:
        return None

    last_idx = len(candles) - 1
    last = candles[last_idx]

    # Bullish CISD check
    if last.close > last.open:
        j = last_idx - 1
        found_bear = False
        first_bear_open: float | None = None
        steps = 0
        while j >= 0 and steps < lookback:
            c = candles[j]
            if c.close < c.open:
                found_bear = True
                first_bear_open = c.open
                j -= 1
                steps += 1
            else:
                if found_bear:
                    break
                j -= 1
                steps += 1
        if found_bear and first_bear_open is not None and last.close > first_bear_open:
            return CISDSignal(direction="BUY", trigger_index=last_idx, delivery_level=first_bear_open)

    # Bearish CISD check
    if last.close < last.open:
        j = last_idx - 1
        found_bull = False
        first_bull_open: float | None = None
        steps = 0
        while j >= 0 and steps < lookback:
            c = candles[j]
            if c.close > c.open:
                found_bull = True
                first_bull_open = c.open
                j -= 1
                steps += 1
            else:
                if found_bull:
                    break
                j -= 1
                steps += 1
        if found_bull and first_bull_open is not None and last.close < first_bull_open:
            return CISDSignal(direction="SELL", trigger_index=last_idx, delivery_level=first_bull_open)

    return None
