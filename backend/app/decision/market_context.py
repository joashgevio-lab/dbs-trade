"""Multi-Timeframe Market Context Builder for DBS TRADE v2.0.2 FULL AI ANALYSIS MODE.

Reuses existing closed-candle SMC, ICT, CISD, FVG, ATR, EMA, RSI, ADX, and Session modules.
NEVER fabricates candles or prices when a timeframe is unavailable.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from app.market_data.validator import Candle, filter_closed_candles
from app.strategies.cisd.delivery import detect_cisd
from app.strategies.fvg.imbalance import detect_latest_fvg
from app.strategies.ict.liquidity import (
    compute_dealing_range,
    detect_liquidity_sweep,
    detect_order_block,
)
from app.strategies.smc.indicators import (
    compute_adx,
    compute_atr,
    compute_ema,
    compute_rsi,
    get_active_sessions,
)
from app.strategies.smc.structure import analyze_market_structure

ANALYSIS_TIMEFRAMES = ("H4", "H1", "M30", "M15", "M5", "M1")


def _summarize_timeframe(tf_name: str, raw_candles: list[Candle]) -> dict[str, Any] | None:
    closed = filter_closed_candles(raw_candles, allow_intrabar_risky=False)
    if len(closed) < 10:
        return None

    last = closed[-1]
    closes = [c.close for c in closed]
    atr = compute_atr(closed, period=14)
    ema20_series = compute_ema(closes, period=20)
    ema50_series = compute_ema(closes, period=50)
    ema20 = ema20_series[-1] if ema20_series else None
    ema50 = ema50_series[-1] if ema50_series else None
    rsi = compute_rsi(closes, period=14)
    adx_tuple = compute_adx(closed, period=14)
    adx = adx_tuple[0] if adx_tuple is not None else None

    struct = analyze_market_structure(closed, left=2, right=2)
    sweep = detect_liquidity_sweep(closed, struct.swings, atr=atr)
    cisd = detect_cisd(closed)
    fvg = detect_latest_fvg(closed, atr=atr)
    dr = compute_dealing_range(closed)
    ob_bull = detect_order_block(closed, direction="BUY", atr=atr)
    ob_bear = detect_order_block(closed, direction="SELL", atr=atr)

    ranges = [max(0.0, c.high - c.low) for c in closed[-10:]]
    avg_range = sum(ranges) / len(ranges) if ranges else 0.0
    last_range = max(0.0, last.high - last.low)
    vol_regime = "NORMAL"
    if atr > 0:
        if last_range > atr * 2.2:
            vol_regime = "ABNORMAL_EXPANSION"
        elif last_range > atr * 1.35:
            vol_regime = "EXPANSION"
        elif avg_range < atr * 0.65:
            vol_regime = "COMPRESSION"

    return {
        "timeframe": tf_name,
        "closed_bars_count": len(closed),
        "latest_closed_utc": last.time_utc.isoformat(),
        "close": round(last.close, 5),
        "trend": struct.trend,
        "bos": struct.bos_direction,
        "choch": struct.choch_direction,
        "mss": struct.mss_direction,
        "swing_highs": [round(s.price, 5) for s in struct.swings if s.kind == "HIGH"][-3:],
        "swing_lows": [round(s.price, 5) for s in struct.swings if s.kind == "LOW"][-3:],
        "liquidity_sweep": (
            {
                "direction": sweep.direction,
                "level": round(sweep.swept_level, 5),
                "equal_pool": sweep.equal_pool,
            }
            if sweep
            else None
        ),
        "fvg": (
            {
                "direction": fvg.direction,
                "low": round(fvg.gap_low, 5),
                "high": round(fvg.gap_high, 5),
                "midpoint": round(fvg.midpoint, 5),
                "mitigated": fvg.mitigated,
            }
            if fvg
            else None
        ),
        "order_block_bull": (
            {"low": round(ob_bull.zone_low, 5), "high": round(ob_bull.zone_high, 5)} if ob_bull else None
        ),
        "order_block_bear": (
            {"low": round(ob_bear.zone_low, 5), "high": round(ob_bear.zone_high, 5)} if ob_bear else None
        ),
        "dealing_range": (
            {
                "zone": dr.current_zone,
                "equilibrium": round(dr.equilibrium, 5),
                "high": round(dr.range_high, 5),
                "low": round(dr.range_low, 5),
            }
            if dr
            else None
        ),
        "cisd": (
            {"direction": cisd.direction, "level": round(cisd.delivery_level, 5)} if cisd else None
        ),
        "volatility": {
            "atr": round(atr, 5),
            "last_candle_range": round(last_range, 5),
            "avg_range_10": round(avg_range, 5),
            "regime": vol_regime,
            "ema20": round(ema20, 5) if ema20 else None,
            "ema50": round(ema50, 5) if ema50 else None,
            "rsi14": round(rsi, 2) if rsi else None,
            "adx14": round(adx, 2) if adx else None,
        },
        "recent_bars": [
            {
                "t": c.time_utc.isoformat(),
                "o": round(c.open, 5),
                "h": round(c.high, 5),
                "l": round(c.low, 5),
                "c": round(c.close, 5),
            }
            for c in closed[-6:]
        ],
    }


def build_full_ai_market_context(
    *,
    symbol: str,
    candles_by_tf: dict[str, list[Candle]],
    current_bid: float | None,
    current_ask: float | None,
    current_spread_points: float | None,
    broker_specs: dict[str, Any] | None,
    risk_summary: dict[str, Any],
    existing_pending: dict[str, Any] | None = None,
    existing_position: dict[str, Any] | None = None,
    previous_thesis: dict[str, Any] | None = None,
    scanner_context: dict[str, Any] | None = None,
    trigger_reason: str = "SCHEDULED_M5_CLOSE",
) -> tuple[dict[str, Any], str]:
    """Build deterministic multi-timeframe context + SHA-256 fingerprint using ONLY real closed candles."""
    tf_summaries: dict[str, Any] = {}
    missing_tfs: list[str] = []
    latest_closed_ts = None

    for tf in ANALYSIS_TIMEFRAMES:
        bars = candles_by_tf.get(tf) or []
        summary = _summarize_timeframe(tf, bars)
        if summary is not None:
            tf_summaries[tf] = summary
            if tf == "M5" or latest_closed_ts is None:
                latest_closed_ts = summary["latest_closed_utc"]
        else:
            missing_tfs.append(tf)

    # Determine active trading sessions from latest M5/M15 closed candle
    ref_bars = filter_closed_candles(
        candles_by_tf.get("M5") or candles_by_tf.get("M15") or candles_by_tf.get("H1") or [],
        allow_intrabar_risky=False,
    )
    sessions = get_active_sessions(ref_bars[-1].time_utc) if ref_bars else []

    context: dict[str, Any] = {
        "symbol": symbol.upper(),
        "primary_timeframe": "M5" if "M5" in tf_summaries else (next(iter(tf_summaries.keys()), "M5")),
        "trigger_reason": trigger_reason,
        "quote": {
            "bid": current_bid,
            "ask": current_ask,
            "spread_points": current_spread_points,
        },
        "active_sessions": sessions,
        "latest_closed_utc": latest_closed_ts,
        "available_timeframes": list(tf_summaries.keys()),
        "missing_timeframes": missing_tfs,
        "timeframes": tf_summaries,
        "scanner_hint": scanner_context,
        "broker_constraints": broker_specs,
        "risk_constraints": risk_summary,
        "existing_pending_order": existing_pending,
        "existing_open_position": existing_position,
        "previous_thesis": previous_thesis,
    }
    serialized = json.dumps(context, separators=(",", ":"), sort_keys=True, default=str)
    fingerprint = hashlib.sha256(serialized.encode("utf-8")).hexdigest()
    return context, fingerprint
