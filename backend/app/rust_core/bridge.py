"""Safe ctypes FFI bridge to `libdbs_core_rs` (DBS TRADE v2.2.0 Native Rust Core).

Design guarantees:
1. Automatic graceful fallback to identical Pure-Python engine if native binary is absent
   or `DBS_DISABLE_RUST_CORE=1` is set (zero crashes on any platform/architecture).
2. Strict ABI version verification (`dbs_core_abi_version() == 1`).
3. Zero memory leaks: every heap-allocated `CBacktestHandle` is freed in `finally:`.
4. Exact mathematical parity with Python SMC/ICT/FVG/CISD & Backtest engines.
"""

from __future__ import annotations

import atexit
import ctypes
import hashlib
import math
import os
import shutil
import sys
import tempfile
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from app.market_data.validator import Candle
    from app.strategies.backtest.engine import BacktestBrokerSpec, BacktestResult
    from app.strategies.builder.engine import CandidateSetup
    from app.strategies.modes import ModeConfig
    from app.strategies.smc.structure import StructureState

EXPECTED_ABI_VERSION = 1

# Bitmask maps (must match rust-core/dbs_core_rs/src/types.rs)
_SESSION_BITS = {
    "ASIA": 1 << 0,
    "LONDON": 1 << 1,
    "NEW_YORK": 1 << 2,
    "LONDON_NY_OVERLAP": 1 << 3,
}
_SESSION_ORDER = (
    ("ASIA", 1 << 0),
    ("LONDON", 1 << 1),
    ("NEW_YORK", 1 << 2),
    ("LONDON_NY_OVERLAP", 1 << 3),
)
_MODULE_BITS = {
    "MARKET_STRUCTURE": 1 << 0,
    "LIQUIDITY_SWEEP": 1 << 1,
    "CISD": 1 << 2,
    "FVG": 1 << 3,
    "ORDER_BLOCK": 1 << 4,
    "PREMIUM_DISCOUNT": 1 << 5,
    "MTF_ALIGNMENT": 1 << 6,
    "DISPLACEMENT": 1 << 7,
}
_TREND_DECODE = {0: "NEUTRAL", 1: "BULLISH", 2: "BEARISH"}
_DIR_DECODE = {0: None, 1: "BUY", 2: "SELL"}
_ZONE_DECODE = {0: None, 1: "DISCOUNT", 2: "PREMIUM", 3: "EQUILIBRIUM"}
_EXIT_DECODE = {1: "SL_HIT", 2: "TP_HIT", 3: "MAX_HOLDING_EXIT"}

# Rejection bits
_REJ_INSUFFICIENT_CANDLES = 1 << 0
_REJ_SPREAD_EXCEEDS_LIMIT = 1 << 1
_REJ_OUTSIDE_ALLOWED_SESSION = 1 << 2
_REJ_ZERO_VOLATILITY_ATR = 1 << 3
_REJ_NO_DIRECTIONAL_CONFLUENCE = 1 << 4
_REJ_OPTIONAL_EMA_FAILED = 1 << 5
_REJ_OPTIONAL_RSI_OVERBOUGHT = 1 << 6
_REJ_OPTIONAL_RSI_OVERSOLD = 1 << 7
_REJ_OPTIONAL_ADX_TOO_WEAK = 1 << 8
_REJ_CONFLUENCE_BELOW_THRESHOLD = 1 << 9
_REJ_SCORE_BELOW_THRESHOLD = 1 << 10
_REJ_RR_BELOW_MINIMUM = 1 << 11


class CSwingPoint(ctypes.Structure):
    _fields_ = [
        ("index", ctypes.c_uint32),
        ("price", ctypes.c_double),
        ("is_high", ctypes.c_uint8),
        ("confirmed_at", ctypes.c_uint32),
    ]


class CStructureOut(ctypes.Structure):
    _fields_ = [
        ("trend", ctypes.c_int32),
        ("bos_direction", ctypes.c_int32),
        ("choch_direction", ctypes.c_int32),
        ("mss_direction", ctypes.c_int32),
        ("has_last_sh", ctypes.c_uint8),
        ("last_sh", CSwingPoint),
        ("has_last_sl", ctypes.c_uint8),
        ("last_sl", CSwingPoint),
        ("swings_count", ctypes.c_uint32),
    ]


class CModeParams(ctypes.Structure):
    _fields_ = [
        ("active_modules_mask", ctypes.c_uint32),
        ("allowed_sessions_mask", ctypes.c_uint32),
        ("score_threshold", ctypes.c_double),
        ("confluence_threshold", ctypes.c_uint32),
        ("min_risk_reward", ctypes.c_double),
        ("atr_period", ctypes.c_uint32),
        ("atr_multiplier", ctypes.c_double),
        ("max_spread_points", ctypes.c_double),
        ("max_holding_minutes", ctypes.c_int64),
        ("pending_order_expiry_minutes", ctypes.c_int64),
        ("use_ema_filter", ctypes.c_uint8),
        ("use_rsi_filter", ctypes.c_uint8),
        ("use_adx_filter", ctypes.c_uint8),
        ("_pad", ctypes.c_uint8),
        ("ema_period", ctypes.c_uint32),
        ("rsi_period", ctypes.c_uint32),
        ("adx_period", ctypes.c_uint32),
        ("min_adx", ctypes.c_double),
        ("w_market_structure", ctypes.c_double),
        ("w_liquidity_sweep", ctypes.c_double),
        ("w_cisd", ctypes.c_double),
        ("w_fvg", ctypes.c_double),
        ("w_order_block", ctypes.c_double),
        ("w_premium_discount", ctypes.c_double),
        ("w_mtf_alignment", ctypes.c_double),
        ("w_displacement", ctypes.c_double),
    ]


class CStrategyEval(ctypes.Structure):
    _fields_ = [
        ("valid", ctypes.c_uint8),
        ("direction", ctypes.c_int32),
        ("htf_bias", ctypes.c_int32),
        ("entry_trend", ctypes.c_int32),
        ("bos_dir", ctypes.c_int32),
        ("choch_dir", ctypes.c_int32),
        ("mss_dir", ctypes.c_int32),
        ("sweep_dir", ctypes.c_int32),
        ("cisd_dir", ctypes.c_int32),
        ("fvg_dir", ctypes.c_int32),
        ("dealing_zone", ctypes.c_int32),
        ("modules_triggered_mask", ctypes.c_uint32),
        ("rejection_mask", ctypes.c_uint32),
        ("active_sessions_mask", ctypes.c_uint32),
        ("triggered_count", ctypes.c_uint32),
        ("entry_price", ctypes.c_double),
        ("stop_loss_price", ctypes.c_double),
        ("take_profit_price", ctypes.c_double),
        ("risk_reward", ctypes.c_double),
        ("confluence_score", ctypes.c_double),
        ("atr", ctypes.c_double),
        ("spread_points", ctypes.c_double),
        ("has_prices", ctypes.c_uint8),
    ]


class CBrokerSpec(ctypes.Structure):
    _fields_ = [
        ("point", ctypes.c_double),
        ("tick_size", ctypes.c_double),
        ("tick_value", ctypes.c_double),
        ("commission_per_lot_roundtrip", ctypes.c_double),
        ("swap_per_night_per_lot", ctypes.c_double),
        ("slippage_points", ctypes.c_double),
        ("execution_delay_bars", ctypes.c_uint32),
    ]


class CBacktestTrade(ctypes.Structure):
    _fields_ = [
        ("entry_bar_index", ctypes.c_uint32),
        ("exit_bar_index", ctypes.c_uint32),
        ("direction", ctypes.c_int32),
        ("exit_reason", ctypes.c_int32),
        ("entry_ts_sec", ctypes.c_int64),
        ("exit_ts_sec", ctypes.c_int64),
        ("entry_price", ctypes.c_double),
        ("exit_price", ctypes.c_double),
        ("stop_loss", ctypes.c_double),
        ("take_profit", ctypes.c_double),
        ("gross_pnl", ctypes.c_double),
        ("commission", ctypes.c_double),
        ("swap", ctypes.c_double),
        ("net_pnl", ctypes.c_double),
        ("r_multiple", ctypes.c_double),
    ]


class CEquityPoint(ctypes.Structure):
    _fields_ = [
        ("ts_sec", ctypes.c_int64),
        ("balance", ctypes.c_double),
    ]


class CBacktestSummary(ctypes.Structure):
    _fields_ = [
        ("initial_balance", ctypes.c_double),
        ("final_balance", ctypes.c_double),
        ("net_profit", ctypes.c_double),
        ("total_trades", ctypes.c_uint32),
        ("wins", ctypes.c_uint32),
        ("losses", ctypes.c_uint32),
        ("win_rate_pct", ctypes.c_double),
        ("profit_factor", ctypes.c_double),
        ("expectancy", ctypes.c_double),
        ("average_r", ctypes.c_double),
        ("max_drawdown_pct", ctypes.c_double),
        ("pending_expired_count", ctypes.c_uint32),
    ]


def _encode_mode_params(mode_config: ModeConfig) -> CModeParams:
    active_mask = 0
    for m in mode_config.active_modules:
        active_mask |= _MODULE_BITS.get(m, 0)
    sess_mask = 0
    for s in mode_config.allowed_sessions or []:
        sess_mask |= _SESSION_BITS.get(s, 0)
    opt = mode_config.optional_filters or {}
    w = mode_config.module_weights or {}
    return CModeParams(
        active_modules_mask=active_mask,
        allowed_sessions_mask=sess_mask,
        score_threshold=float(mode_config.score_threshold),
        confluence_threshold=int(mode_config.confluence_threshold),
        min_risk_reward=float(mode_config.min_risk_reward),
        atr_period=int(mode_config.atr_period),
        atr_multiplier=float(mode_config.atr_multiplier),
        max_spread_points=float(mode_config.max_spread_points),
        max_holding_minutes=int(mode_config.max_holding_minutes),
        pending_order_expiry_minutes=int(mode_config.pending_order_expiry_minutes),
        use_ema_filter=1 if opt.get("use_ema_filter") else 0,
        use_rsi_filter=1 if opt.get("use_rsi_filter") else 0,
        use_adx_filter=1 if opt.get("use_adx_filter") else 0,
        _pad=0,
        ema_period=int(opt.get("ema_period", 50)),
        rsi_period=int(opt.get("rsi_period", 14)),
        adx_period=int(opt.get("adx_period", 14)),
        min_adx=float(opt.get("min_adx", 18.0)),
        w_market_structure=float(w.get("MARKET_STRUCTURE", 10.0)),
        w_liquidity_sweep=float(w.get("LIQUIDITY_SWEEP", 10.0)),
        w_cisd=float(w.get("CISD", 10.0)),
        w_fvg=float(w.get("FVG", 10.0)),
        w_order_block=float(w.get("ORDER_BLOCK", 10.0)),
        w_premium_discount=float(w.get("PREMIUM_DISCOUNT", 10.0)),
        w_mtf_alignment=float(w.get("MTF_ALIGNMENT", 10.0)),
        w_displacement=float(w.get("DISPLACEMENT", 10.0)),
    )


def _decode_sessions(mask: int) -> list[str]:
    return [name for name, bit in _SESSION_ORDER if (mask & bit) != 0]


def _decode_modules_sorted(mask: int) -> list[str]:
    return sorted(name for name, bit in _MODULE_BITS.items() if (mask & bit) != 0)


def _decode_rejections(
    rej_mask: int,
    *,
    spread: float,
    mode_config: ModeConfig,
    active_sessions: list[str],
    triggered_count: int,
    score: float,
    rr: float | None,
) -> list[str]:
    reasons: list[str] = []
    if rej_mask & _REJ_INSUFFICIENT_CANDLES:
        reasons.append("INSUFFICIENT_CLOSED_CANDLES")
    if rej_mask & _REJ_SPREAD_EXCEEDS_LIMIT:
        reasons.append(f"SPREAD_EXCEEDS_LIMIT ({spread:.1f} > {mode_config.max_spread_points:.1f})")
    if rej_mask & _REJ_OUTSIDE_ALLOWED_SESSION:
        reasons.append(f"OUTSIDE_ALLOWED_SESSION (active={active_sessions})")
    if rej_mask & _REJ_ZERO_VOLATILITY_ATR:
        reasons.append("ZERO_VOLATILITY_ATR")
    if rej_mask & _REJ_NO_DIRECTIONAL_CONFLUENCE:
        reasons.append("NO_DIRECTIONAL_CONFLUENCE")
    if rej_mask & _REJ_OPTIONAL_EMA_FAILED:
        reasons.append("OPTIONAL_EMA_FILTER_FAILED")
    if rej_mask & _REJ_OPTIONAL_RSI_OVERBOUGHT:
        reasons.append("OPTIONAL_RSI_OVERBOUGHT")
    if rej_mask & _REJ_OPTIONAL_RSI_OVERSOLD:
        reasons.append("OPTIONAL_RSI_OVERSOLD")
    if rej_mask & _REJ_OPTIONAL_ADX_TOO_WEAK:
        reasons.append("OPTIONAL_ADX_TOO_WEAK")
    if rej_mask & _REJ_CONFLUENCE_BELOW_THRESHOLD:
        reasons.append(f"CONFLUENCE_BELOW_THRESHOLD ({triggered_count} < {mode_config.confluence_threshold})")
    if rej_mask & _REJ_SCORE_BELOW_THRESHOLD:
        reasons.append(f"SCORE_BELOW_THRESHOLD ({score:.1f} < {mode_config.score_threshold:.1f})")
    if rej_mask & _REJ_RR_BELOW_MINIMUM:
        reasons.append(f"RR_BELOW_MINIMUM ({rr} < {mode_config.min_risk_reward})")
    return reasons


def _candle_ts_sec(dt: datetime) -> int:
    utc_dt = dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)
    return int(utc_dt.timestamp())


class RustCoreBridge:
    """Lazy-initialized wrapper around `libdbs_core_rs` with clean Pure-Python fallback."""

    def __init__(self) -> None:
        self._lib: ctypes.CDLL | None = None
        self._abi_version: int | None = None
        self._lib_path: str | None = None
        self._load_error: str | None = None
        self._load()

    def _candidate_paths(self) -> list[Path]:
        ext = ".dylib" if sys.platform == "darwin" else (".dll" if sys.platform == "win32" else ".so")
        prefix = "" if sys.platform == "win32" else "lib"
        lib_name = f"{prefix}dbs_core_rs{ext}"
        candidates: list[Path] = []
        env_override = os.environ.get("DBS_RUST_CORE_LIB", "").strip()
        if env_override:
            candidates.append(Path(env_override))
        here = Path(__file__).resolve().parent
        candidates.append(here / lib_name)
        repo_root = here.parent.parent.parent
        candidates.append(repo_root / "rust-core" / "dbs_core_rs" / "target" / "release" / lib_name)
        return candidates

    def _load(self) -> None:
        if os.environ.get("DBS_DISABLE_RUST_CORE", "").strip() == "1":
            self._load_error = "DISABLED_BY_ENV"
            return
        for path in self._candidate_paths():
            if not path.is_file():
                continue
            try:
                try:
                    lib = ctypes.CDLL(str(path))
                    loaded_from = str(path)
                except OSError:
                    # RST-001: Private 0o700 temp staging + atomic replace + atexit cleanup (no predictable /tmp hijack)
                    staged_dir = Path(tempfile.mkdtemp(prefix="dbs_core_"))
                    staged_dir.chmod(0o700)
                    tmp_target = staged_dir / f".{path.name}.{uuid.uuid4().hex[:8]}"
                    final_target = staged_dir / path.name
                    shutil.copy2(path, tmp_target)
                    tmp_target.chmod(0o700)
                    os.replace(tmp_target, final_target)
                    atexit.register(shutil.rmtree, str(staged_dir), True)
                    lib = ctypes.CDLL(str(final_target))
                    loaded_from = str(final_target)
                lib.dbs_core_abi_version.argtypes = []
                lib.dbs_core_abi_version.restype = ctypes.c_uint32
                abi = int(lib.dbs_core_abi_version())
                if abi != EXPECTED_ABI_VERSION:
                    self._load_error = f"ABI_MISMATCH:{abi}!={EXPECTED_ABI_VERSION}"
                    continue

                self._bind_signatures(lib)
                self._lib = lib
                self._abi_version = abi
                self._lib_path = loaded_from
                self._load_error = None
                return
            except Exception as exc:
                self._load_error = str(exc)[:200]
        if self._load_error is None:
            self._load_error = "BINARY_NOT_FOUND"

    @staticmethod
    def _bind_signatures(lib: ctypes.CDLL) -> None:
        dbl_p = ctypes.POINTER(ctypes.c_double)
        i64_p = ctypes.POINTER(ctypes.c_int64)

        lib.dbs_compute_atr.argtypes = [ctypes.c_size_t, dbl_p, dbl_p, dbl_p, ctypes.c_uint32]
        lib.dbs_compute_atr.restype = ctypes.c_double

        lib.dbs_compute_ema.argtypes = [ctypes.c_size_t, dbl_p, ctypes.c_uint32, dbl_p]
        lib.dbs_compute_ema.restype = ctypes.c_int32

        lib.dbs_compute_rsi.argtypes = [ctypes.c_size_t, dbl_p, ctypes.c_uint32]
        lib.dbs_compute_rsi.restype = ctypes.c_double

        lib.dbs_compute_adx.argtypes = [
            ctypes.c_size_t, dbl_p, dbl_p, dbl_p, ctypes.c_uint32, dbl_p, dbl_p, dbl_p
        ]
        lib.dbs_compute_adx.restype = ctypes.c_int32

        lib.dbs_analyze_structure.argtypes = [
            ctypes.c_size_t, dbl_p, dbl_p, dbl_p, ctypes.c_uint32, ctypes.c_uint32,
            ctypes.POINTER(CStructureOut), ctypes.POINTER(CSwingPoint), ctypes.c_size_t,
        ]
        lib.dbs_analyze_structure.restype = ctypes.c_int32

        lib.dbs_evaluate_strategy.argtypes = [
            ctypes.c_size_t, i64_p, dbl_p, dbl_p, dbl_p, dbl_p, dbl_p,
            ctypes.c_size_t, dbl_p, dbl_p, dbl_p,
            ctypes.c_size_t, dbl_p, dbl_p, dbl_p,
            ctypes.c_uint8, ctypes.c_double,
            ctypes.POINTER(CModeParams), ctypes.POINTER(CStrategyEval),
        ]
        lib.dbs_evaluate_strategy.restype = ctypes.c_int32

        lib.dbs_run_backtest.argtypes = [
            ctypes.c_size_t, i64_p, dbl_p, dbl_p, dbl_p, dbl_p, dbl_p,
            ctypes.POINTER(CModeParams), ctypes.POINTER(CBrokerSpec),
            ctypes.c_double, ctypes.c_double,
        ]
        lib.dbs_run_backtest.restype = ctypes.c_void_p

        lib.dbs_backtest_get_summary.argtypes = [ctypes.c_void_p, ctypes.POINTER(CBacktestSummary)]
        lib.dbs_backtest_get_summary.restype = ctypes.c_int32

        lib.dbs_backtest_trades_ptr.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_size_t)]
        lib.dbs_backtest_trades_ptr.restype = ctypes.POINTER(CBacktestTrade)

        lib.dbs_backtest_equity_ptr.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_size_t)]
        lib.dbs_backtest_equity_ptr.restype = ctypes.POINTER(CEquityPoint)

        lib.dbs_free_backtest.argtypes = [ctypes.c_void_p]
        lib.dbs_free_backtest.restype = None

    @property
    def is_available(self) -> bool:
        return self._lib is not None and os.environ.get("DBS_DISABLE_RUST_CORE", "").strip() != "1"

    @property
    def engine_label(self) -> str:
        return "rust_native" if self.is_available else "python_fallback"

    @property
    def abi_version(self) -> int | None:
        return self._abi_version if self.is_available else None

    @property
    def lib_path(self) -> str | None:
        return self._lib_path if self.is_available else None

    @property
    def load_error(self) -> str | None:
        return self._load_error

    def _require_lib(self) -> ctypes.CDLL:
        if self._lib is None:
            raise RuntimeError("Native Rust core library is not loaded")
        return self._lib

    def compute_atr(self, candles: list[Candle], period: int = 14) -> float:
        lib = self._require_lib()
        n = len(candles)
        if n < 2 or period <= 0:
            return 0.0
        arr_t = ctypes.c_double * n
        highs = arr_t(*(c.high for c in candles))
        lows = arr_t(*(c.low for c in candles))
        closes = arr_t(*(c.close for c in candles))
        return float(lib.dbs_compute_atr(n, highs, lows, closes, period))

    def compute_ema(self, values: list[float], period: int) -> list[float]:
        lib = self._require_lib()
        n = len(values)
        if n == 0 or period <= 0:
            return []
        arr_t = ctypes.c_double * n
        src = arr_t(*values)
        dst = arr_t()
        rc = lib.dbs_compute_ema(n, src, period, dst)
        if rc != 0:
            return []
        return list(dst)

    def compute_rsi(self, closes: list[float], period: int = 14) -> float | None:
        lib = self._require_lib()
        n = len(closes)
        if period <= 0 or n < period + 1:
            return None
        arr_t = ctypes.c_double * n
        src = arr_t(*closes)
        val = float(lib.dbs_compute_rsi(n, src, period))
        return None if math.isnan(val) else val

    def compute_adx(self, candles: list[Candle], period: int = 14) -> tuple[float, float, float] | None:
        lib = self._require_lib()
        n = len(candles)
        if period <= 0 or n < period + 2:
            return None
        arr_t = ctypes.c_double * n
        highs = arr_t(*(c.high for c in candles))
        lows = arr_t(*(c.low for c in candles))
        closes = arr_t(*(c.close for c in candles))
        adx = ctypes.c_double(0.0)
        pdi = ctypes.c_double(0.0)
        mdi = ctypes.c_double(0.0)
        ok = lib.dbs_compute_adx(
            n, highs, lows, closes, period, ctypes.byref(adx), ctypes.byref(pdi), ctypes.byref(mdi)
        )
        if not ok:
            return None
        return float(adx.value), float(pdi.value), float(mdi.value)

    def analyze_market_structure(
        self, candles: list[Candle], *, left: int = 2, right: int = 2
    ) -> StructureState:
        from app.strategies.smc.structure import StructureState, SwingPoint

        lib = self._require_lib()
        n = len(candles)
        max_swings = max(1, n * 2)
        swings_buf = (CSwingPoint * max_swings)()
        out_st = CStructureOut()

        if n > 0:
            arr_t = ctypes.c_double * n
            highs = arr_t(*(c.high for c in candles))
            lows = arr_t(*(c.low for c in candles))
            closes = arr_t(*(c.close for c in candles))
            rc = lib.dbs_analyze_structure(
                n, highs, lows, closes, left, right, ctypes.byref(out_st), swings_buf, max_swings
            )
        else:
            rc = lib.dbs_analyze_structure(
                0, None, None, None, left, right, ctypes.byref(out_st), swings_buf, max_swings
            )
        if rc != 0:
            raise RuntimeError(f"Rust dbs_analyze_structure failed with rc={rc}")

        safe_count = min(int(out_st.swings_count), max_swings)
        swings = [
            SwingPoint(
                index=int(swings_buf[i].index),
                price=float(swings_buf[i].price),
                kind="HIGH" if swings_buf[i].is_high else "LOW",
                confirmed_at_index=int(swings_buf[i].confirmed_at),
            )
            for i in range(safe_count)
        ]
        last_sh = (
            SwingPoint(
                index=int(out_st.last_sh.index),
                price=float(out_st.last_sh.price),
                kind="HIGH",
                confirmed_at_index=int(out_st.last_sh.confirmed_at),
            )
            if out_st.has_last_sh
            else None
        )
        last_sl = (
            SwingPoint(
                index=int(out_st.last_sl.index),
                price=float(out_st.last_sl.price),
                kind="LOW",
                confirmed_at_index=int(out_st.last_sl.confirmed_at),
            )
            if out_st.has_last_sl
            else None
        )
        return StructureState(
            trend=_TREND_DECODE.get(int(out_st.trend), "NEUTRAL"),
            last_swing_high=last_sh,
            last_swing_low=last_sl,
            bos_direction=_DIR_DECODE.get(int(out_st.bos_direction)),
            choch_direction=_DIR_DECODE.get(int(out_st.choch_direction)),
            mss_direction=_DIR_DECODE.get(int(out_st.mss_direction)),
            swings=swings,
        )

    def evaluate_strategy_setup(
        self,
        *,
        symbol: str,
        mode_config: ModeConfig,
        entry_candles: list[Candle],
        conf_candles: list[Candle],
        htf_candles: list[Candle],
        current_spread_points: float | None,
    ) -> CandidateSetup:
        from app.strategies.builder.engine import CandidateSetup

        lib = self._require_lib()
        setup_id = f"stp_{uuid.uuid4().hex[:16]}"
        n_e = len(entry_candles)
        if n_e < 15:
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

        e_i64 = ctypes.c_int64 * n_e
        e_dbl = ctypes.c_double * n_e
        e_ts = e_i64(*(_candle_ts_sec(c.time_utc) for c in entry_candles))
        e_o = e_dbl(*(c.open for c in entry_candles))
        e_h = e_dbl(*(c.high for c in entry_candles))
        e_l = e_dbl(*(c.low for c in entry_candles))
        e_c = e_dbl(*(c.close for c in entry_candles))
        e_sp = e_dbl(*(c.spread_points for c in entry_candles))

        n_c = len(conf_candles)
        c_h: Any = None
        c_l: Any = None
        c_c: Any = None
        if n_c > 0:
            c_dbl = ctypes.c_double * n_c
            c_h = c_dbl(*(c.high for c in conf_candles))
            c_l = c_dbl(*(c.low for c in conf_candles))
            c_c = c_dbl(*(c.close for c in conf_candles))

        n_h = len(htf_candles)
        h_h: Any = None
        h_l: Any = None
        h_c: Any = None
        if n_h > 0:
            h_dbl = ctypes.c_double * n_h
            h_h = h_dbl(*(c.high for c in htf_candles))
            h_l = h_dbl(*(c.low for c in htf_candles))
            h_c = h_dbl(*(c.close for c in htf_candles))

        params = _encode_mode_params(mode_config)
        out = CStrategyEval()
        rc = lib.dbs_evaluate_strategy(
            n_e, e_ts, e_o, e_h, e_l, e_c, e_sp,
            n_c, c_h, c_l, c_c,
            n_h, h_h, h_l, h_c,
            1 if current_spread_points is not None else 0,
            float(current_spread_points or 0.0),
            ctypes.byref(params),
            ctypes.byref(out),
        )
        if rc != 0:
            raise RuntimeError(f"Rust dbs_evaluate_strategy failed with rc={rc}")

        last_bar = entry_candles[-1]
        direction = _DIR_DECODE.get(int(out.direction))
        order_type = "BUY_LIMIT" if direction == "BUY" else ("SELL_LIMIT" if direction == "SELL" else None)
        entry_price = float(out.entry_price) if (out.has_prices and not math.isnan(out.entry_price)) else None
        sl_price = float(out.stop_loss_price) if (out.has_prices and not math.isnan(out.stop_loss_price)) else None
        tp_price = float(out.take_profit_price) if (out.has_prices and not math.isnan(out.take_profit_price)) else None
        rr = float(out.risk_reward) if (out.has_prices and not math.isnan(out.risk_reward)) else None
        if not out.has_prices:
            order_type = None

        active_sessions = _decode_sessions(int(out.active_sessions_mask))
        triggered = _decode_modules_sorted(int(out.modules_triggered_mask))
        reasons = _decode_rejections(
            int(out.rejection_mask),
            spread=float(out.spread_points),
            mode_config=mode_config,
            active_sessions=active_sessions,
            triggered_count=int(out.triggered_count),
            score=float(out.confluence_score),
            rr=rr,
        )

        fp_raw = f"{symbol}|{mode_config.mode}|{last_bar.time_utc.isoformat()}|{direction}|{entry_price}|{sl_price}|{','.join(triggered)}"
        fingerprint = hashlib.sha256(fp_raw.encode("utf-8")).hexdigest()[:32]
        expires_at = last_bar.time_utc + timedelta(minutes=mode_config.setup_expiry_minutes)

        return CandidateSetup(
            setup_id=setup_id,
            symbol=symbol,
            mode=mode_config.mode,
            valid=bool(out.valid),
            direction=direction,
            order_type=order_type,
            entry_price=entry_price,
            stop_loss_price=sl_price,
            take_profit_price=tp_price,
            risk_reward=rr,
            confluence_score=float(out.confluence_score),
            modules_triggered=triggered,
            rejection_reasons=reasons,
            structure_fingerprint=fingerprint,
            candle_time_utc=last_bar.time_utc,
            expires_at=expires_at,
            htf_bias=_TREND_DECODE.get(int(out.htf_bias), "NEUTRAL"),
            atr=float(out.atr),
            spread_points=float(out.spread_points),
            active_sessions=active_sessions,
            diagnostics={
                "entry_trend": _TREND_DECODE.get(int(out.entry_trend), "NEUTRAL"),
                "bos": _DIR_DECODE.get(int(out.bos_dir)),
                "choch": _DIR_DECODE.get(int(out.choch_dir)),
                "mss": _DIR_DECODE.get(int(out.mss_dir)),
                "sweep": _DIR_DECODE.get(int(out.sweep_dir)),
                "cisd": _DIR_DECODE.get(int(out.cisd_dir)),
                "fvg": _DIR_DECODE.get(int(out.fvg_dir)),
                "dealing_zone": _ZONE_DECODE.get(int(out.dealing_zone)),
                "compute_engine": "rust_native",
            },
        )

    def run_backtest(
        self,
        *,
        candles: list[Candle],
        mode_config: ModeConfig,
        broker_spec: BacktestBrokerSpec,
        initial_balance: float,
        lot_size: float,
        strategy_version: str,
        ai_replay_label: str,
    ) -> BacktestResult:
        from app.strategies.backtest.engine import BacktestResult, BacktestTrade

        lib = self._require_lib()
        n = len(candles)
        ts_arr: Any = None
        o_arr: Any = None
        h_arr: Any = None
        l_arr: Any = None
        c_arr: Any = None
        sp_arr: Any = None
        if n > 0:
            i64_t = ctypes.c_int64 * n
            dbl_t = ctypes.c_double * n
            ts_arr = i64_t(*(_candle_ts_sec(c.time_utc) for c in candles))
            o_arr = dbl_t(*(c.open for c in candles))
            h_arr = dbl_t(*(c.high for c in candles))
            l_arr = dbl_t(*(c.low for c in candles))
            c_arr = dbl_t(*(c.close for c in candles))
            sp_arr = dbl_t(*(c.spread_points for c in candles))

        c_params = _encode_mode_params(mode_config)
        c_spec = CBrokerSpec(
            point=float(broker_spec.point),
            tick_size=float(broker_spec.tick_size),
            tick_value=float(broker_spec.tick_value),
            commission_per_lot_roundtrip=float(broker_spec.commission_per_lot_roundtrip),
            swap_per_night_per_lot=float(broker_spec.swap_per_night_per_lot),
            slippage_points=float(broker_spec.slippage_points),
            execution_delay_bars=int(broker_spec.execution_delay_bars),
        )

        handle = lib.dbs_run_backtest(
            n, ts_arr, o_arr, h_arr, l_arr, c_arr, sp_arr,
            ctypes.byref(c_params), ctypes.byref(c_spec),
            float(initial_balance), float(lot_size),
        )
        if not handle:
            raise RuntimeError("Rust dbs_run_backtest returned null handle")

        try:
            summary = CBacktestSummary()
            rc_sum = lib.dbs_backtest_get_summary(handle, ctypes.byref(summary))
            if rc_sum != 0:
                raise RuntimeError(f"Rust dbs_backtest_get_summary failed with rc={rc_sum}")

            trades_len = ctypes.c_size_t(0)
            trades_ptr = lib.dbs_backtest_trades_ptr(handle, ctypes.byref(trades_len))
            trades: list[BacktestTrade] = []
            if trades_ptr and int(trades_len.value) > 0:
                for idx in range(int(trades_len.value)):
                    tr = trades_ptr[idx]
                    direction = "BUY" if tr.direction == 1 else "SELL"
                    order_type = "BUY_LIMIT" if direction == "BUY" else "SELL_LIMIT"
                    entry_dt = candles[int(tr.entry_bar_index)].time_utc
                    exit_dt = candles[int(tr.exit_bar_index)].time_utc
                    trades.append(
                        BacktestTrade(
                            setup_id=f"rst_{uuid.uuid4().hex[:14]}",
                            mode=mode_config.mode,
                            direction=direction,
                            order_type=order_type,
                            lot_size=lot_size,
                            entry_time=entry_dt.isoformat(),
                            exit_time=exit_dt.isoformat(),
                            entry_price=float(tr.entry_price),
                            exit_price=float(tr.exit_price),
                            stop_loss=float(tr.stop_loss),
                            take_profit=float(tr.take_profit),
                            gross_pnl=float(tr.gross_pnl),
                            commission=float(tr.commission),
                            swap=float(tr.swap),
                            net_pnl=float(tr.net_pnl),
                            r_multiple=float(tr.r_multiple),
                            exit_reason=_EXIT_DECODE.get(int(tr.exit_reason), "END_OF_DATA"),
                        )
                    )

            eq_len = ctypes.c_size_t(0)
            eq_ptr = lib.dbs_backtest_equity_ptr(handle, ctypes.byref(eq_len))
            equity_curve: list[dict[str, Any]] = []
            if eq_ptr and int(eq_len.value) > 0:
                for idx in range(int(eq_len.value)):
                    pt = eq_ptr[idx]
                    dt_iso = datetime.fromtimestamp(int(pt.ts_sec), tz=UTC).isoformat()
                    equity_curve.append({"time_utc": dt_iso, "balance": float(pt.balance)})
        finally:
            lib.dbs_free_backtest(handle)

        return BacktestResult(
            mode=mode_config.mode,
            symbol=broker_spec.symbol,
            strategy_version=strategy_version,
            initial_balance=float(summary.initial_balance),
            final_balance=float(summary.final_balance),
            net_profit=float(summary.net_profit),
            total_trades=int(summary.total_trades),
            wins=int(summary.wins),
            losses=int(summary.losses),
            win_rate_pct=float(summary.win_rate_pct),
            profit_factor=float(summary.profit_factor),
            expectancy=float(summary.expectancy),
            average_r=float(summary.average_r),
            max_drawdown_pct=float(summary.max_drawdown_pct),
            pending_expired_count=int(summary.pending_expired_count),
            trades=trades,
            equity_curve=equity_curve,
            assumptions_and_limitations=[
                "Evaluasi bar-by-bar menggunakan candle closed saja (tanpa lookahead bias).",
                "Jika SL dan TP tersentuh pada bar yang sama, simulasi mengasumsikan SL terkena terlebih dahulu (konservatif).",
                "Slippage, spread, komisi, dan swap dihitung dari parameter broker simulasi; eksekusi live dapat berbeda saat volatilitas berita.",
                "Hasil backtest historis tidak menjamin performa masa depan; wajib uji Demo forward test sebelum Live.",
            ],
            ai_replay_metadata={
                "mode": ai_replay_label,
                "compute_engine": "rust_native",
                "rust_core_abi": EXPECTED_ABI_VERSION,
                "disclaimer": "Controlled replay/local backtest is not identical to live real-time AI inference latency.",
                "evaluated_at_utc": datetime.now(UTC).isoformat(),
            },
        )


rust_core = RustCoreBridge()
