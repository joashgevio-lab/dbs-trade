"""Live USD -> IDR exchange rate fetcher with 6-hour in-memory TTL cache and safe fallback.

Used strictly for displaying AI token cost & budget estimates in IDR (Rp) inside AI Center.
Never affects trading order execution, broker margin, or risk engine calculations.
"""

from __future__ import annotations

import asyncio
import math
import time
from dataclasses import dataclass

import httpx

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger("dbs_trade.ai.fx")

DEFAULT_USD_TO_IDR_RATE = 16300.0
_CACHE_TTL_SECONDS = 6 * 3600  # 6 hours
_MIN_SANE_RATE = 10000.0
_MAX_SANE_RATE = 30000.0

_FX_ENDPOINTS: tuple[tuple[str, str], ...] = (
    ("https://open.er-api.com/v6/latest/USD", "OPEN_ER_API"),
    ("https://api.frankfurter.app/latest?from=USD&to=IDR", "FRANKFURTER"),
)


@dataclass(frozen=True)
class FxRateSnapshot:
    rate: float
    source: str
    cached: bool


_cached_rate: float | None = None
_cached_source: str = "FALLBACK_DEFAULT"
_cached_expires_at: float = 0.0
_fetch_lock = asyncio.Lock()


def _extract_idr_rate(payload: object) -> float | None:
    if not isinstance(payload, dict):
        return None
    rates = payload.get("rates")
    if not isinstance(rates, dict):
        return None
    raw = rates.get("IDR")
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return None
    val = float(raw)
    if not math.isfinite(val) or not (_MIN_SANE_RATE <= val <= _MAX_SANE_RATE):
        return None
    return round(val, 2)


async def get_usd_to_idr_rate(*, force_refresh: bool = False) -> FxRateSnapshot:
    """Return live USD -> IDR exchange rate (6h cached), falling back cleanly on failure or test env."""
    global _cached_rate, _cached_source, _cached_expires_at

    settings = get_settings()
    if settings.env.lower() == "test":
        return FxRateSnapshot(rate=DEFAULT_USD_TO_IDR_RATE, source="TEST_FALLBACK", cached=True)

    now = time.monotonic()
    if not force_refresh and _cached_rate is not None and now < _cached_expires_at:
        return FxRateSnapshot(rate=_cached_rate, source=_cached_source, cached=True)

    async with _fetch_lock:
        now = time.monotonic()
        if not force_refresh and _cached_rate is not None and now < _cached_expires_at:
            return FxRateSnapshot(rate=_cached_rate, source=_cached_source, cached=True)

        async with httpx.AsyncClient(timeout=4.0, follow_redirects=False) as client:
            for url, src_name in _FX_ENDPOINTS:
                try:
                    resp = await client.get(url, headers={"Accept": "application/json"})
                    if resp.status_code != 200:
                        continue
                    rate = _extract_idr_rate(resp.json())
                    if rate is not None:
                        _cached_rate = rate
                        _cached_source = src_name
                        _cached_expires_at = time.monotonic() + _CACHE_TTL_SECONDS
                        return FxRateSnapshot(rate=rate, source=src_name, cached=False)
                except Exception as exc:
                    logger.debug("USD->IDR FX fetch failed (%s): %s", src_name, exc)

        # Preserve last known live rate if available, otherwise fallback default (short 15m retry)
        fallback_val = _cached_rate if _cached_rate is not None else DEFAULT_USD_TO_IDR_RATE
        fallback_src = f"{_cached_source}_STALE" if _cached_rate is not None else "FALLBACK_DEFAULT"
        _cached_expires_at = time.monotonic() + 900.0
        return FxRateSnapshot(rate=fallback_val, source=fallback_src, cached=True)
