export type NavRoute =
  | 'dashboard'
  | 'trading-mode'
  | 'strategies'
  | 'ai-center'
  | 'trading'
  | 'history'
  | 'risk'
  | 'lot'
  | 'backtesting'
  | 'vps-monitor'
  | 'reports'
  | 'notifications'
  | 'settings';

export interface UserProfile {
  id: string;
  email: string;
  full_name: string;
  role: string;
  timezone: string;
  is_active: boolean;
  is_verified: boolean;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_at_utc: string;
  user_id: string;
  role: string;
}

export interface SystemHealth {
  app_name: string;
  version: string;
  environment: string;
  status: 'healthy' | 'degraded' | string;
  timestamp_utc: string;
  components: {
    database: string;
    websocket_connections: number;
    single_active_trade_cycle_enforced: boolean;
    market_order_enabled: boolean;
  };
}

export interface DashboardData {
  app_name: string;
  has_account: boolean;
  account_id?: string | null;
  environment: 'DEMO' | 'LIVE' | string;
  active_symbol: string;
  active_mode: 'SCALPING' | 'INTRADAY' | 'SWING' | string;
  pending_next_mode?: string | null;
  auto_trading_enabled: boolean;
  live_trading_enabled: boolean;
  emergency_stop_active: boolean;
  vps_ea_status: 'ONLINE' | 'DEGRADED' | 'OFFLINE' | 'DISCONNECTED' | string;
  mt5_reconciliation_status: 'OK' | 'MISMATCH' | 'UNKNOWN' | string;
  last_heartbeat_utc?: string | null;
  account_metrics: {
    balance: number | null;
    equity: number | null;
    free_margin: number | null;
    used_margin?: number | null;
    margin_level?: number | null;
    floating_pl: number | null;
    current_spread_points: number | null;
    current_bid?: number | null;
    current_ask?: number | null;
  };
  trade_cycle: {
    state: string;
    is_locked: boolean;
    setup_id?: string | null;
    locked_mode?: string | null;
    error_message?: string | null;
  };
  active_pending_order?: {
    ticket: number;
    order_type: string;
    volume: number;
    entry: number;
    sl: number;
    tp: number;
  } | null;
  active_position?: {
    ticket: number;
    direction: string;
    volume: number;
    entry: number;
    sl: number;
    tp: number;
    floating_pl: number;
  } | null;
  ai: {
    provider: string | null;
    model: string | null;
    monthly_budget_usd: number;
  };
  risk_status: {
    configured: boolean;
    single_active_cycle_enforced: boolean;
    market_order_disabled: boolean;
  };
  risk_guard?: {
    max_daily_loss_pct: number | null;
    max_drawdown_pct: number | null;
    max_open_positions: number;
    max_spread_points: number | null;
    lot_mode: string;
    configured_lot: number | null;
    auto_risk_percent: number | null;
    trading_session: string;
  };
  performance_30d?: {
    total_trades: number;
    winning_trades: number;
    losing_trades: number;
    win_rate_pct: number;
    net_profit: number;
    profit_factor: number;
    max_drawdown_pct: number;
    equity_sparkline: number[];
  };
  alerts: Array<{
    id: string;
    severity: string;
    title: string;
    message: string;
    created_at: string;
  }>;
  message?: string;
}

export interface MarketCandle {
  time_utc: string;
  open: number;
  high: number;
  low: number;
  close: number;
  tick_volume: number;
}

export interface MarketCandlesResponse {
  symbol: string;
  timeframe: string;
  current_bid: number | null;
  current_ask: number | null;
  current_spread_points: number | null;
  active_levels: {
    kind: string;
    label: string;
    entry: number;
    sl: number;
    tp: number;
  } | null;
  candles: MarketCandle[];
}

export interface AIProviderItem {
  id: string;
  slug: string;
  display_name: string;
  base_url_default: string;
  supports_dynamic_catalog: boolean;
  supports_structured_output: boolean;
  docs_url?: string | null;
}

export interface AICredentialItem {
  id: string;
  provider_slug: string;
  provider_name: string;
  label: string;
  key_masked_display: string;
  custom_base_url?: string | null;
  is_valid: boolean;
  last_tested_at?: string | null;
  last_test_status?: string | null;
  last_test_latency_ms?: number | null;
}

export interface AIModelItem {
  id: string;
  provider_slug: string;
  model_id: string;
  display_name: string;
  source_type: string;
  context_window?: number | null;
  max_output_tokens?: number | null;
  input_price_per_1m?: number | null;
  output_price_per_1m?: number | null;
  supports_structured_output: boolean;
  last_synced_at: string;
}

export interface AIActiveConfig {
  provider_slug: string | null;
  credential_id: string | null;
  model_id: string | null;
  fallback_enabled: boolean;
  max_input_tokens: number;
  max_output_tokens: number;
  timeout_seconds: number;
  daily_request_limit: number;
  daily_token_limit: number;
  monthly_budget_usd: number;
  hard_stop_on_budget: boolean;
  cache_ttl_seconds: number;
}

export interface AIUsageStats {
  window_days: number;
  total_requests: number;
  provider_calls: number;
  cache_hits: number;
  cache_savings_ratio: number;
  error_count: number;
  total_tokens: number;
  avg_latency_ms: number;
}

export interface AICostStats {
  daily_estimated_cost_usd: number;
  monthly_estimated_cost_usd: number;
  monthly_budget_usd: number;
  remaining_budget_usd: number;
  hard_stop_triggered: boolean;
  cost_is_estimated: boolean;
}

export interface DealRecord {
  broker_deal_ticket: number;
  symbol: string;
  entry_type: string;
  direction: string;
  volume: number;
  price: number;
  commission: number;
  swap: number;
  profit: number;
  deal_time_utc: string;
}

export interface TradeCycleRecord {
  id: string;
  setup_id: string;
  trading_mode_locked: string;
  symbol: string;
  direction: string | null;
  state: string;
  is_active_lock: boolean;
  broker_verified_closed: boolean;
  broker_order_ticket: number | null;
  broker_position_ticket: number | null;
  lock_reason: string | null;
  error_message: string | null;
  locked_at: string;
  released_at: string | null;
}

export interface NotificationItem {
  id: string;
  broker_account_id?: string | null;
  category: string;
  severity: 'INFO' | 'WARNING' | 'ERROR' | 'CRITICAL' | string;
  title: string;
  message: string;
  is_read: boolean;
  created_at: string;
}

export interface MT5StatusResponse {
  account_id: string;
  connected: boolean;
  connection_status: string;
  reconciliation_status: string;
  mt5_trade_allowed: boolean;
  ea_client_id: string | null;
  ea_version: string | null;
  last_heartbeat_utc: string | null;
  last_reconciliation_utc: string | null;
  symbol_specs: Record<string, number | string> | null;
  vps: {
    hostname: string;
    cpu_percent: number | null;
    memory_percent: number | null;
    ping_ms: number | null;
    terminal_connected: boolean;
  } | null;
}

export interface ReportsAnalyticsResponse {
  window_days: number;
  total_trades: number;
  winning_trades: number;
  losing_trades: number;
  win_rate_pct: number;
  gross_profit: number;
  gross_loss: number;
  net_profit: number;
  profit_factor: number;
  max_drawdown_pct: number;
  average_win: number;
  average_loss: number;
  equity_curve: Array<{ time_utc: string; cumulative_pl: number }>;
  daily_breakdown: Array<{ date: string; trades: number; net_profit: number }>;
}
