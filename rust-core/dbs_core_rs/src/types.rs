//! Shared data types & exact banker's rounding (matches Python `round()` bit-for-bit).

#[derive(Clone, Copy, Debug)]
pub struct Candle {
    pub ts_sec: i64,
    pub open: f64,
    pub high: f64,
    pub low: f64,
    pub close: f64,
    pub spread: f64,
}

#[derive(Clone, Copy, Debug)]
pub struct SwingPoint {
    pub index: usize,
    pub price: f64,
    pub is_high: bool,
    pub confirmed_at: usize,
}

// Trend codes
pub const TREND_NEUTRAL: i32 = 0;
pub const TREND_BULLISH: i32 = 1;
pub const TREND_BEARISH: i32 = 2;

// Direction codes
pub const DIR_NONE: i32 = 0;
pub const DIR_BUY: i32 = 1;
pub const DIR_SELL: i32 = 2;

// Dealing zone codes
pub const ZONE_NONE: i32 = 0;
pub const ZONE_DISCOUNT: i32 = 1;
pub const ZONE_PREMIUM: i32 = 2;
pub const ZONE_EQUILIBRIUM: i32 = 3;

// Session bitmask (matches SESSION_WINDOWS_UTC)
pub const SESS_ASIA: u32 = 1 << 0;
pub const SESS_LONDON: u32 = 1 << 1;
pub const SESS_NEW_YORK: u32 = 1 << 2;
pub const SESS_OVERLAP: u32 = 1 << 3;

// Module bitmask
pub const MOD_MARKET_STRUCTURE: u32 = 1 << 0;
pub const MOD_LIQUIDITY_SWEEP: u32 = 1 << 1;
pub const MOD_CISD: u32 = 1 << 2;
pub const MOD_FVG: u32 = 1 << 3;
pub const MOD_ORDER_BLOCK: u32 = 1 << 4;
pub const MOD_PREMIUM_DISCOUNT: u32 = 1 << 5;
pub const MOD_MTF_ALIGNMENT: u32 = 1 << 6;
pub const MOD_DISPLACEMENT: u32 = 1 << 7;

// Rejection reason bitmask
pub const REJ_INSUFFICIENT_CANDLES: u32 = 1 << 0;
pub const REJ_SPREAD_EXCEEDS_LIMIT: u32 = 1 << 1;
pub const REJ_OUTSIDE_ALLOWED_SESSION: u32 = 1 << 2;
pub const REJ_ZERO_VOLATILITY_ATR: u32 = 1 << 3;
pub const REJ_NO_DIRECTIONAL_CONFLUENCE: u32 = 1 << 4;
pub const REJ_OPTIONAL_EMA_FAILED: u32 = 1 << 5;
pub const REJ_OPTIONAL_RSI_OVERBOUGHT: u32 = 1 << 6;
pub const REJ_OPTIONAL_RSI_OVERSOLD: u32 = 1 << 7;
pub const REJ_OPTIONAL_ADX_TOO_WEAK: u32 = 1 << 8;
pub const REJ_CONFLUENCE_BELOW_THRESHOLD: u32 = 1 << 9;
pub const REJ_SCORE_BELOW_THRESHOLD: u32 = 1 << 10;
pub const REJ_RR_BELOW_MINIMUM: u32 = 1 << 11;

// Exit reason codes for backtest
pub const EXIT_SL_HIT: i32 = 1;
pub const EXIT_TP_HIT: i32 = 2;
pub const EXIT_MAX_HOLDING: i32 = 3;

/// Round half-to-even (matches Python `round(x, ndigits)`).
#[inline]
pub fn round_py(val: f64, ndigits: i32) -> f64 {
    let factor = 10_f64.powi(ndigits);
    (val * factor).round_ties_even() / factor
}
