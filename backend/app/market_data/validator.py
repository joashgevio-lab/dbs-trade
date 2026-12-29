"""Market data models and strict non-repainting / quality validator."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta


@dataclass(frozen=True)
class Candle:
    time_utc: datetime
    open: float
    high: float
    low: float
    close: float
    tick_volume: int = 0
    spread_points: float = 0.0
    is_closed: bool = True

    def validate(self) -> list[str]:
        errors: list[str] = []
        if not all(
            math.isfinite(v)
            for v in (self.open, self.high, self.low, self.close, self.spread_points)
        ):
            errors.append("OHLC and spread values must be finite numbers")
            return errors
        if self.open <= 0 or self.high <= 0 or self.low <= 0 or self.close <= 0:
            errors.append("OHLC prices must be positive")
        if self.high < max(self.open, self.close):
            errors.append("high < max(open, close)")
        if self.low > min(self.open, self.close):
            errors.append("low > min(open, close)")
        if self.high < self.low:
            errors.append("high < low")
        if self.spread_points < 0:
            errors.append("spread_points cannot be negative")
        return errors


def filter_closed_candles(
    candles: list[Candle],
    *,
    allow_intrabar_risky: bool = False,
) -> list[Candle]:
    """Return chronologically sorted, validated candles.

    By default, excludes any unclosed candle to prevent repainting and lookahead bias.
    """
    valid: list[Candle] = []
    for c in candles:
        if not allow_intrabar_risky and not c.is_closed:
            continue
        if c.validate():
            continue
        valid.append(c)
    valid.sort(key=lambda x: x.time_utc)
    return valid


def is_market_data_stale(
    latest_candle_utc: datetime | None,
    *,
    max_age_seconds: int = 120,
    now_utc: datetime | None = None,
    max_future_skew_seconds: int = 120,
) -> bool:
    if latest_candle_utc is None:
        return True
    now = now_utc or datetime.now(UTC)
    ts = latest_candle_utc if latest_candle_utc.tzinfo else latest_candle_utc.replace(tzinfo=UTC)
    delta = now - ts
    # Reject both stale candles and invalid future broker timestamps (TRD-002)
    if delta < timedelta(seconds=-max_future_skew_seconds):
        return True
    return delta > timedelta(seconds=max_age_seconds)
