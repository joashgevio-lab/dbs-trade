"""Technical indicators (ATR, EMA, RSI, ADX/DI) and trading session filters (non-repainting)."""

from __future__ import annotations

from datetime import UTC, datetime

from app.market_data.validator import Candle
from app.rust_core.bridge import rust_core


def compute_atr(candles: list[Candle], period: int = 14) -> float:
    if len(candles) < 2:
        return 0.0
    if rust_core.is_available:
        return rust_core.compute_atr(candles, period)
    trs: list[float] = []
    for i in range(1, len(candles)):
        c = candles[i]
        prev_close = candles[i - 1].close
        tr = max(c.high - c.low, abs(c.high - prev_close), abs(c.low - prev_close))
        trs.append(tr)
    window = trs[-period:] if len(trs) >= period else trs
    return sum(window) / len(window) if window else 0.0


def compute_ema(values: list[float], period: int) -> list[float]:
    if not values or period <= 0:
        return []
    if rust_core.is_available:
        return rust_core.compute_ema(values, period)
    k = 2.0 / (period + 1)
    result = [values[0]]
    for val in values[1:]:
        result.append(val * k + result[-1] * (1.0 - k))
    return result


def compute_rsi(closes: list[float], period: int = 14) -> float | None:
    if len(closes) < period + 1:
        return None
    if rust_core.is_available:
        return rust_core.compute_rsi(closes, period)
    gains: list[float] = []
    losses: list[float] = []
    for i in range(1, len(closes)):
        delta = closes[i] - closes[i - 1]
        gains.append(max(delta, 0.0))
        losses.append(max(-delta, 0.0))
    avg_gain = sum(gains[-period:]) / period
    avg_loss = sum(losses[-period:]) / period
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return round(100.0 - (100.0 / (1.0 + rs)), 2)


def compute_adx(candles: list[Candle], period: int = 14) -> tuple[float, float, float] | None:
    """Return (adx, plus_di, minus_di) on closed candles."""
    if len(candles) < period + 2:
        return None
    if rust_core.is_available:
        return rust_core.compute_adx(candles, period)
    plus_dm: list[float] = []
    minus_dm: list[float] = []
    tr_list: list[float] = []
    for i in range(1, len(candles)):
        up = candles[i].high - candles[i - 1].high
        down = candles[i - 1].low - candles[i].low
        plus_dm.append(up if (up > down and up > 0) else 0.0)
        minus_dm.append(down if (down > up and down > 0) else 0.0)
        tr = max(
            candles[i].high - candles[i].low,
            abs(candles[i].high - candles[i - 1].close),
            abs(candles[i].low - candles[i - 1].close),
        )
        tr_list.append(tr)
    tr_sum = sum(tr_list[-period:])
    if tr_sum <= 0:
        return 0.0, 0.0, 0.0
    plus_di = 100.0 * (sum(plus_dm[-period:]) / tr_sum)
    minus_di = 100.0 * (sum(minus_dm[-period:]) / tr_sum)
    dx = 100.0 * abs(plus_di - minus_di) / max(plus_di + minus_di, 1e-9)
    return round(dx, 2), round(plus_di, 2), round(minus_di, 2)


SESSION_WINDOWS_UTC: dict[str, tuple[int, int]] = {
    "ASIA": (0, 8),
    "LONDON": (7, 16),
    "NEW_YORK": (12, 21),
    "LONDON_NY_OVERLAP": (12, 16),
}


def get_active_sessions(ts_utc: datetime) -> list[str]:
    dt = ts_utc if ts_utc.tzinfo else ts_utc.replace(tzinfo=UTC)
    hour = dt.hour
    active: list[str] = []
    for name, (start_h, end_h) in SESSION_WINDOWS_UTC.items():
        if start_h <= hour < end_h:
            active.append(name)
    return active


def is_in_allowed_session(ts_utc: datetime, allowed_sessions: list[str] | None) -> bool:
    if not allowed_sessions:
        return True
    active = set(get_active_sessions(ts_utc))
    return bool(active.intersection(set(allowed_sessions)))
