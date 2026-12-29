"""Modular SMC/ICT/CISD/FVG Strategy Builder & Multi-Timeframe Scanner (Non-Repainting)."""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from app.market_data.validator import Candle, filter_closed_candles
from app.rust_core.bridge import rust_core
from app.strategies.cisd.delivery import detect_cisd
from app.strategies.fvg.imbalance import detect_latest_fvg
from app.strategies.ict.liquidity import (
    compute_dealing_range,
    detect_liquidity_sweep,
    detect_order_block,
)
from app.strategies.modes import ModeConfig
from app.strategies.smc.indicators import (
    compute_adx,
    compute_atr,
    compute_ema,
    compute_rsi,
    get_active_sessions,
    is_in_allowed_session,
)
from app.strategies.smc.structure import analyze_market_structure


@dataclass
class CandidateSetup:
    setup_id: str
    symbol: str
    mode: str
    valid: bool
    direction: str | None  # BUY | SELL | None
    order_type: str | None  # BUY_LIMIT | SELL_LIMIT | None
    entry_price: float | None
    stop_loss_price: float | None
    take_profit_price: float | None
    risk_reward: float | None
    confluence_score: float
    modules_triggered: list[str]
    rejection_reasons: list[str]
    structure_fingerprint: str
    candle_time_utc: Any
    expires_at: Any
    htf_bias: str
    atr: float
    spread_points: float
    active_sessions: list[str]
    diagnostics: dict[str, Any] = field(default_factory=dict)

    def to_ai_setup_dict(self, recent_bars: list[Candle]) -> dict[str, Any]:
        return {
            "setup_id": self.setup_id,
            "symbol": self.symbol,
            "mode": self.mode,
            "direction": self.direction,
            "order_type": self.order_type,
            "entry_price": self.entry_price,
            "stop_loss_price": self.stop_loss_price,
            "take_profit_price": self.take_profit_price,
            "risk_reward": self.risk_reward,
            "confluence_score": self.confluence_score,
            "structure_fingerprint": self.structure_fingerprint,
            "modules_triggered": self.modules_triggered,
            "htf_bias": self.htf_bias,
            "spread_points": self.spread_points,
            "atr": round(self.atr, 5),
            "session": self.active_sessions,
            "recent_bars": [
                {
                    "t": c.time_utc.isoformat(),
                    "o": round(c.open, 5),
                    "h": round(c.high, 5),
                    "l": round(c.low, 5),
                    "c": round(c.close, 5),
                }
                for c in recent_bars[-8:]
            ],
        }


def evaluate_strategy_setup(
    *,
    symbol: str,
    mode_config: ModeConfig,
    entry_candles_raw: list[Candle],
    confirmation_candles_raw: list[Candle] | None = None,
    higher_tf_candles_raw: list[Candle] | None = None,
    current_spread_points: float | None = None,
    allow_intrabar_risky: bool = False,
) -> CandidateSetup:
    """Evaluate closed multi-timeframe candles using the configured Strategy Builder modules.

    Strictly non-repainting by default (`allow_intrabar_risky=False`).
    Generates ONLY pending limit orders (BUY_LIMIT / SELL_LIMIT), never market orders.
    """
    entry_candles = filter_closed_candles(entry_candles_raw, allow_intrabar_risky=allow_intrabar_risky)
    conf_candles = filter_closed_candles(confirmation_candles_raw or [], allow_intrabar_risky=allow_intrabar_risky)
    htf_candles = filter_closed_candles(higher_tf_candles_raw or [], allow_intrabar_risky=allow_intrabar_risky)

    if rust_core.is_available:
        return rust_core.evaluate_strategy_setup(
            symbol=symbol,
            mode_config=mode_config,
            entry_candles=entry_candles,
            conf_candles=conf_candles,
            htf_candles=htf_candles,
            current_spread_points=current_spread_points,
        )

    setup_id = f"stp_{uuid.uuid4().hex[:16]}"
    reasons: list[str] = []
    if len(entry_candles) < 15:
        return CandidateSetup(
            setup_id=setup_id,
            symbol=symbol,
            mode=mode_config.mode,
            valid=False,
            direction=None,
            order_type=None,
            entry_price=None,
            stop_loss_price=None,
            take_profit_price=None,
            risk_reward=None,
            confluence_score=0.0,
            modules_triggered=[],
            rejection_reasons=["INSUFFICIENT_CLOSED_CANDLES"],
            structure_fingerprint="none",
            candle_time_utc=entry_candles[-1].time_utc if entry_candles else None,
            expires_at=None,
            htf_bias="NEUTRAL",
            atr=0.0,
            spread_points=current_spread_points or 0.0,
            active_sessions=[],
        )

    last_bar = entry_candles[-1]
    spread = current_spread_points if current_spread_points is not None else last_bar.spread_points
    active_sessions = get_active_sessions(last_bar.time_utc)

    # Hard filters: spread & session
    if spread > mode_config.max_spread_points:
        reasons.append(f"SPREAD_EXCEEDS_LIMIT ({spread:.1f} > {mode_config.max_spread_points:.1f})")
    if not is_in_allowed_session(last_bar.time_utc, mode_config.allowed_sessions):
        reasons.append(f"OUTSIDE_ALLOWED_SESSION (active={active_sessions})")

    atr = compute_atr(entry_candles, period=mode_config.atr_period)
    if atr <= 0:
        reasons.append("ZERO_VOLATILITY_ATR")

    # Market structure across entry / confirmation / HTF
    entry_struct = analyze_market_structure(entry_candles, left=2, right=2)
    conf_struct = analyze_market_structure(conf_candles, left=2, right=2) if len(conf_candles) >= 10 else None
    htf_struct = analyze_market_structure(htf_candles, left=2, right=2) if len(htf_candles) >= 10 else None

    htf_bias = htf_struct.trend if htf_struct else (conf_struct.trend if conf_struct else entry_struct.trend)

    sweep = detect_liquidity_sweep(entry_candles, entry_struct.swings, atr=atr)
    cisd = detect_cisd(entry_candles)
    fvg = detect_latest_fvg(entry_candles, atr=atr)
    dr = compute_dealing_range(entry_candles)

    # Vote directional bias from enabled SMC/ICT/CISD/FVG modules
    buy_modules: list[str] = []
    sell_modules: list[str] = []
    active = set(mode_config.active_modules)
    weights = mode_config.module_weights

    if "MARKET_STRUCTURE" in active:
        if entry_struct.bos_direction == "BUY" or entry_struct.choch_direction == "BUY" or entry_struct.mss_direction == "BUY":
            buy_modules.append("MARKET_STRUCTURE")
        if entry_struct.bos_direction == "SELL" or entry_struct.choch_direction == "SELL" or entry_struct.mss_direction == "SELL":
            sell_modules.append("MARKET_STRUCTURE")

    if "LIQUIDITY_SWEEP" in active and sweep:
        if sweep.direction == "BUY":
            buy_modules.append("LIQUIDITY_SWEEP")
        elif sweep.direction == "SELL":
            sell_modules.append("LIQUIDITY_SWEEP")

    if "CISD" in active and cisd:
        if cisd.direction == "BUY":
            buy_modules.append("CISD")
        elif cisd.direction == "SELL":
            sell_modules.append("CISD")

    if "FVG" in active and fvg:
        if fvg.direction == "BUY":
            buy_modules.append("FVG")
            if "DISPLACEMENT" in active and fvg.displacement_ratio >= 1.0:
                buy_modules.append("DISPLACEMENT")
        elif fvg.direction == "SELL":
            sell_modules.append("FVG")
            if "DISPLACEMENT" in active and fvg.displacement_ratio >= 1.0:
                sell_modules.append("DISPLACEMENT")

    ob_buy = detect_order_block(entry_candles, direction="BUY", atr=atr) if "ORDER_BLOCK" in active else None
    ob_sell = detect_order_block(entry_candles, direction="SELL", atr=atr) if "ORDER_BLOCK" in active else None
    if ob_buy:
        buy_modules.append("ORDER_BLOCK")
    if ob_sell:
        sell_modules.append("ORDER_BLOCK")

    if "PREMIUM_DISCOUNT" in active and dr:
        if dr.current_zone == "DISCOUNT":
            buy_modules.append("PREMIUM_DISCOUNT")
        elif dr.current_zone == "PREMIUM":
            sell_modules.append("PREMIUM_DISCOUNT")

    if "MTF_ALIGNMENT" in active:
        if htf_bias == "BULLISH" and (conf_struct is None or conf_struct.trend in ("BULLISH", "NEUTRAL")):
            buy_modules.append("MTF_ALIGNMENT")
        elif htf_bias == "BEARISH" and (conf_struct is None or conf_struct.trend in ("BEARISH", "NEUTRAL")):
            sell_modules.append("MTF_ALIGNMENT")

    buy_score = sum(weights.get(m, 10.0) for m in set(buy_modules))
    sell_score = sum(weights.get(m, 10.0) for m in set(sell_modules))

    if buy_score == 0 and sell_score == 0:
        reasons.append("NO_DIRECTIONAL_CONFLUENCE")
        direction = None
        triggered: list[str] = []
        score = 0.0
    elif buy_score >= sell_score:
        direction = "BUY"
        triggered = sorted(set(buy_modules))
        score = buy_score
    else:
        direction = "SELL"
        triggered = sorted(set(sell_modules))
        score = sell_score

    # Optional indicator filters (EMA, RSI, ADX)
    opt = mode_config.optional_filters
    closes = [c.close for c in entry_candles]
    if direction and opt.get("use_ema_filter"):
        ema_period = int(opt.get("ema_period", 50))
        ema_vals = compute_ema(closes, ema_period)
        if ema_vals:
            if direction == "BUY" and last_bar.close < ema_vals[-1]:
                reasons.append("OPTIONAL_EMA_FILTER_FAILED")
            elif direction == "SELL" and last_bar.close > ema_vals[-1]:
                reasons.append("OPTIONAL_EMA_FILTER_FAILED")

    if direction and opt.get("use_rsi_filter"):
        rsi = compute_rsi(closes, int(opt.get("rsi_period", 14)))
        if rsi is not None:
            if direction == "BUY" and rsi > 72:
                reasons.append("OPTIONAL_RSI_OVERBOUGHT")
            elif direction == "SELL" and rsi < 28:
                reasons.append("OPTIONAL_RSI_OVERSOLD")

    if direction and opt.get("use_adx_filter"):
        adx_res = compute_adx(entry_candles, int(opt.get("adx_period", 14)))
        if adx_res is not None and adx_res[0] < float(opt.get("min_adx", 18.0)):
            reasons.append("OPTIONAL_ADX_TOO_WEAK")

    # Threshold checks
    if len(triggered) < mode_config.confluence_threshold:
        reasons.append(f"CONFLUENCE_BELOW_THRESHOLD ({len(triggered)} < {mode_config.confluence_threshold})")
    if score < mode_config.score_threshold:
        reasons.append(f"SCORE_BELOW_THRESHOLD ({score:.1f} < {mode_config.score_threshold:.1f})")

    # Compute Pending Limit Entry, Stop Loss, and Take Profit (ONLY BUY_LIMIT / SELL_LIMIT!)
    order_type: str | None = None
    entry_price: float | None = None
    sl_price: float | None = None
    tp_price: float | None = None
    rr: float | None = None

    if direction == "BUY" and atr > 0:
        order_type = "BUY_LIMIT"
        # Entry strictly BELOW current close (pending Buy Limit on retracement into FVG/OB)
        raw_entry = last_bar.close - (0.35 * atr)
        if fvg and fvg.direction == "BUY" and fvg.midpoint < last_bar.close:
            raw_entry = fvg.midpoint
        elif ob_buy and ob_buy.zone_high < last_bar.close:
            raw_entry = ob_buy.zone_high
        entry_price = round(min(raw_entry, last_bar.close - max(atr * 0.15, 0.05)), 5)

        swing_floor = entry_struct.last_swing_low.price if entry_struct.last_swing_low else (entry_price - atr)
        candidate_sl = min(swing_floor, entry_price - atr * 0.5) - (atr * mode_config.atr_multiplier * 0.4)
        sl_price = round(min(candidate_sl, entry_price - max(atr * 0.4, 0.1)), 5)
        risk_dist = entry_price - sl_price
        tp_price = round(entry_price + risk_dist * max(mode_config.min_risk_reward, 2.0), 5)
        rr = round((tp_price - entry_price) / risk_dist, 3) if risk_dist > 0 else None

    elif direction == "SELL" and atr > 0:
        order_type = "SELL_LIMIT"
        # Entry strictly ABOVE current close (pending Sell Limit on retracement into FVG/OB)
        raw_entry = last_bar.close + (0.35 * atr)
        if fvg and fvg.direction == "SELL" and fvg.midpoint > last_bar.close:
            raw_entry = fvg.midpoint
        elif ob_sell and ob_sell.zone_low > last_bar.close:
            raw_entry = ob_sell.zone_low
        entry_price = round(max(raw_entry, last_bar.close + max(atr * 0.15, 0.05)), 5)

        swing_ceil = entry_struct.last_swing_high.price if entry_struct.last_swing_high else (entry_price + atr)
        candidate_sl = max(swing_ceil, entry_price + atr * 0.5) + (atr * mode_config.atr_multiplier * 0.4)
        sl_price = round(max(candidate_sl, entry_price + max(atr * 0.4, 0.1)), 5)
        risk_dist = sl_price - entry_price
        tp_price = round(entry_price - risk_dist * max(mode_config.min_risk_reward, 2.0), 5)
        rr = round((entry_price - tp_price) / risk_dist, 3) if risk_dist > 0 else None

    if rr is None or rr < mode_config.min_risk_reward:
        reasons.append(f"RR_BELOW_MINIMUM ({rr} < {mode_config.min_risk_reward})")

    fp_raw = f"{symbol}|{mode_config.mode}|{last_bar.time_utc.isoformat()}|{direction}|{entry_price}|{sl_price}|{','.join(triggered)}"
    fingerprint = hashlib.sha256(fp_raw.encode("utf-8")).hexdigest()[:32]
    expires_at = last_bar.time_utc + timedelta(minutes=mode_config.setup_expiry_minutes)

    return CandidateSetup(
        setup_id=setup_id,
        symbol=symbol,
        mode=mode_config.mode,
        valid=len(reasons) == 0 and direction is not None and order_type in ("BUY_LIMIT", "SELL_LIMIT"),
        direction=direction,
        order_type=order_type,
        entry_price=entry_price,
        stop_loss_price=sl_price,
        take_profit_price=tp_price,
        risk_reward=rr,
        confluence_score=round(score, 2),
        modules_triggered=triggered,
        rejection_reasons=reasons,
        structure_fingerprint=fingerprint,
        candle_time_utc=last_bar.time_utc,
        expires_at=expires_at,
        htf_bias=htf_bias,
        atr=round(atr, 5),
        spread_points=spread,
        active_sessions=active_sessions,
        diagnostics={
            "entry_trend": entry_struct.trend,
            "bos": entry_struct.bos_direction,
            "choch": entry_struct.choch_direction,
            "mss": entry_struct.mss_direction,
            "sweep": sweep.direction if sweep else None,
            "cisd": cisd.direction if cisd else None,
            "fvg": fvg.direction if fvg else None,
            "dealing_zone": dr.current_zone if dr else None,
        },
    )
