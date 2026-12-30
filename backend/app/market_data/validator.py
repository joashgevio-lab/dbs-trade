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


_TIMEFRAME_SECONDS: dict[str, int] = {
    "M1": 60,
    "M5": 300,
    "M15": 900,
    "M30": 1800,
    "H1": 3600,
    "H4": 14400,
    "D1": 86400,
}


def detect_broker_future_offset_seconds(
    candle_times_with_tf: list[tuple[str, datetime]],
    *,
    now_utc: datetime | None = None,
    max_future_skew_seconds: int = 120,
) -> int:
    """Detect positive MT5 broker server timezone offset (e.g. UTC+2 / UTC+3) sent by legacy EAs.

    Returns a snapped offset in seconds (15-min increments in [900s, 14h]) when the newest
    closed candle appears ahead of real UTC within typical broker timezone range; returns 0
    for valid UTC candles or non-timezone anomalies so normal timestamps are never mutated.
    """
    if not candle_times_with_tf:
        return 0
    now = now_utc or datetime.now(UTC)
    max_ts: datetime | None = None
    max_tf_sec = 300
    for tf, raw_ts in candle_times_with_tf:
        ts = raw_ts if raw_ts.tzinfo else raw_ts.replace(tzinfo=UTC)
        if max_ts is None or ts > max_ts:
            max_ts = ts
            max_tf_sec = _TIMEFRAME_SECONDS.get(tf.upper(), 300)
    if max_ts is None:
        return 0
    ahead_sec = (max_ts - now).total_seconds()
    if ahead_sec <= max_future_skew_seconds or ahead_sec > 15 * 3600:
        return 0
    close_ahead_sec = ahead_sec + min(max_tf_sec, 3600)
    snapped = int(round(close_ahead_sec / 900.0)) * 900
    if snapped < 900 or snapped > 14 * 3600:
        return 0
    if (max_ts - timedelta(seconds=snapped)) > now + timedelta(seconds=max_future_skew_seconds):
        snapped += 900
    if snapped > 14 * 3600:
        return 0
    return snapped
