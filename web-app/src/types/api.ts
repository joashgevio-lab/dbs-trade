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
    compute_engine?: string;
    rust_core_abi?: number | null;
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
    modification_count?: number;
    thesis_status?: string;
    last_ai_action?: string | null;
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
    enabled?: boolean;
    operating_mode?: 'STANDARD' | 'FULL_AI' | 'HYBRID' | 'DUAL_AI' | string;
    provider: string | null;
    model: string | null;
    monthly_budget_usd: number;
  };
  position_protection?: PositionProtectionConfig;
  full_ai_mode?: {
    ai_enabled?: boolean;
    ai_operating_mode?: 'STANDARD' | 'FULL_AI' | 'HYBRID' | 'DUAL_AI' | string;
    enabled: boolean;
    market_execution_enabled: boolean;
    market_execution_active: boolean;
    max_pending_modifications: number;
    pending_reanalysis_cooldown_sec: number;
    latest_decision: string | null;
    latest_bias: string | null;
    latest_confidence: number | null;
    latest_reason: string | null;
    latest_at: string | null;
  };
  dual_ai?: {
    enabled: boolean;
    execution_mode: DualAIExecutionMode | string;
    ai1_label: string | null;
    ai2_label: string | null;
    latest_consensus_status: string | null;
    latest_run_at: string | null;
    pending_approval_run_id: string | null;
    pending_approval_direction: string | null;
    pending_approval_order_type: string | null;
    pending_approval_entry: number | null;
    pending_approval_valid_until: string | null;
  };
  risk_status: {
    configured: boolean;
    single_active_cycle_enforced: boolean;
    market_order_disabled: boolean;
    risk_mode?: 'PROTECTED' | 'BALANCED' | 'AGGRESSIVE' | 'CUSTOM' | 'OFF' | string;
    pending_risk_mode?: string | null;
    is_risk_off?: boolean;
    status_banner?: string;
    display_notice?: string;
    disabled_policies_count?: number;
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
    analytics_reset_at?: string | null;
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
  usd_to_idr_rate?: number;
  usd_to_idr_source?: string;
  daily_estimated_cost_idr?: number;
  monthly_estimated_cost_idr?: number;
  monthly_budget_idr?: number;
  remaining_budget_idr?: number;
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
  fee?: number;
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
  analytics_reset_at?: string | null;
  include_before_reset?: boolean;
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

export interface FullAIAnalysisRecord {
  id: string;
  correlation_id: string | null;
  symbol: string;
  timeframe: string;
  decision: string;
  market_bias: string | null;
  market_condition: string | null;
  entry_type: string | null;
  confidence: number;
  entry_price: number | null;
  stop_loss: number | null;
  take_profit: number | null;
  risk_reward: number | null;
  risk_status: string | null;
  reason: string;
  valid_until?: string | null;
  analysis: {
    smc?: string;
    ict?: string;
    cisd?: string;
    mtf_alignment?: string;
    volatility?: string;
    invalidation?: string;
  };
  provider_slug: string;
  model_id: string;
  latency_ms: number;
  created_at: string;
}

export interface PendingEvaluationRecord {
  id: string;
  correlation_id: string;
  broker_ticket: number | null;
  symbol?: string;
  trigger_reason: string;
  ai_action: string;
  thesis_status: string;
  confidence: number;
  previous_entry: number | null;
  previous_sl?: number | null;
  previous_tp?: number | null;
  proposed_entry: number | null;
  proposed_sl: number | null;
  proposed_tp: number | null;
  reason: string;
  invalidation_reason: string;
  risk_approved: boolean;
  risk_rejection_reasons?: string[];
  execution_status: string;
  ai_provider_slug?: string | null;
  ai_model_id?: string | null;
  created_at: string;
}

export type AIOperatingMode = 'STANDARD' | 'FULL_AI' | 'HYBRID' | 'DUAL_AI';

export type DualAIExecutionMode = 'ANALYSIS_ONLY' | 'MANUAL_APPROVAL' | 'AUTOMATIC';

export interface DualAIRoleSlot {
  credential_id: string | null;
  credential_label: string | null;
  provider_slug: string | null;
  provider_name: string | null;
  model_id: string | null;
  using_default_fallback: boolean;
  configured: boolean;
}

export interface DualAIRunRecord {
  id: string;
  correlation_id: string;
  broker_account_id: string;
  trade_cycle_id: string | null;
  trade_command_id: string | null;
  symbol: string;
  timeframe: string;
  trigger_reason: string;
  execution_mode: DualAIExecutionMode | string;
  snapshot_hash: string;
  snapshot_bid: number | null;
  snapshot_ask: number | null;
  snapshot_spread_points: number | null;
  snapshot_timestamp_utc: string | null;
  ai1: {
    provider_slug: string;
    model_id: string;
    status: string;
    direction: string;
    order_type: string;
    entry_price: number | null;
    entry_zone_low: number | null;
    entry_zone_high: number | null;
    stop_loss: number | null;
    take_profit_1: number | null;
    take_profit_2: number | null;
    take_profit_3: number | null;
    risk_reward: number | null;
    confidence: number;
    reason: string;
    invalidation: string;
    analysis: Record<string, string | undefined>;
    latency_ms: number;
    prompt_tokens: number;
    completion_tokens: number;
    total_tokens: number;
    estimated_cost_usd: number;
    error_code: string | null;
  };
  ai2: {
    provider_slug: string;
    model_id: string;
    status: string;
    blind_bias: string | null;
    blind_tradable: boolean | null;
    blind_confidence: number | null;
    blind_summary: string;
    blind_trap_risk: string;
    verdict: string;
    direction_agreed: boolean;
    confidence: number;
    critique: string;
    differences: string[];
    stage2_called: boolean;
    latency_ms: number;
    prompt_tokens: number;
    completion_tokens: number;
    total_tokens: number;
    estimated_cost_usd: number;
    error_code: string | null;
  };
  consensus: {
    status: string;
    direction: string;
    reason: string;
    signal_valid_until: string | null;
    approval_status: string;
    approved_at: string | null;
    execution_status: string;
    execution_price: number | null;
    risk_status: string | null;
    risk_rejections: string[];
    reanalysis_of_run_id: string | null;
  };
  metrics: {
    total_latency_ms: number;
    total_tokens: number;
    total_estimated_cost_usd: number;
    realized_pnl_usd: number | null;
    closed_deals_count: number;
  };
  created_at: string;
}

export interface DualAIScorecard {
  total_runs: number;
  consensus_approved: number;
  rejected_count: number;
  conflict_count: number;
  wait_or_no_trade_count: number;
  error_or_timeout_count: number;
  price_drift_or_expired_count: number;
  executed_trades: number;
  verified_closed_trades: number;
  winning_trades: number;
  losing_trades: number;
  verified_win_rate_pct: number;
  verified_net_pnl_usd: number;
  ai1_avg_latency_ms: number;
  ai2_avg_latency_ms: number;
  ai1_total_tokens: number;
  ai2_total_tokens: number;
  total_tokens: number;
  total_estimated_cost_usd: number;
  agreement_rate_pct: number;
}

export interface DualAIModeStatus {
  account_id: string;
  environment: string;
  symbol: string;
  is_active_mode: boolean;
  config: {
    ai_enabled: boolean;
    ai_operating_mode: AIOperatingMode | string;
    execution_mode: DualAIExecutionMode | string;
    market_execution_enabled: boolean;
    live_market_execution_confirmed: boolean;
    scanner_prefilter: boolean;
    auto_reanalysis: boolean;
    timeout_sec: number;
    max_retries: number;
    signal_ttl_sec: number;
    min_confidence: number;
    max_price_drift_points: number;
    ai1: DualAIRoleSlot;
    ai2: DualAIRoleSlot;
    same_model_warning: boolean;
  };
  safety_status: {
    risk_engine_active: boolean;
    single_active_cycle_lock: string;
    is_cycle_locked: boolean;
    mt5_ea_status: string;
    reconciliation_status: string;
    emergency_stop_active: boolean;
    auto_trading_enabled: boolean;
  };
  latest_run: DualAIRunRecord | null;
  pending_approval_run: DualAIRunRecord | null;
  scorecard: DualAIScorecard;
}

export interface DualAIConfigPayload {
  account_id?: string | null;
  ai_enabled: boolean;
  activate_dual_ai_mode: boolean;
  execution_mode: DualAIExecutionMode;
  market_execution_enabled: boolean;
  confirm_live_market_execution?: boolean;
  confirmation_phrase?: string;
  scanner_prefilter: boolean;
  auto_reanalysis: boolean;
  timeout_sec: number;
  max_retries: number;
  signal_ttl_sec: number;
  min_confidence: number;
  max_price_drift_points: number;
  ai1_credential_id?: string | null;
  ai1_model_id?: string | null;
  ai2_credential_id?: string | null;
  ai2_model_id?: string | null;
}

export interface DualAIAnalyzeResult {
  mode: string;
  status: string;
  correlation_id: string;
  command_id: string | null;
  run: DualAIRunRecord | null;
  reason: string;
}

export interface DualAIActionResult {
  status: string;
  command_id?: string | null;
  drift_points?: number | null;
  reanalysis_recommended?: boolean;
  reason: string;
  run: DualAIRunRecord;
}

export interface PositionProtectionConfig {
  account_id?: string;
  auto_breakeven_enabled: boolean;
  breakeven_trigger_pct: number;
  breakeven_offset_points: number;
  trailing_stop_enabled: boolean;
  trailing_distance_points: number;
  trailing_step_points: number;
}

export type FullAIPlaybookPreset =
  | 'INSTITUTIONAL_STRICT'
  | 'BALANCED_SMC'
  | 'AGGRESSIVE_SCALPING'
  | 'ASIA_RANGE_REVERSAL'
  | 'CUSTOM';

export interface FullAICustomPlaybook {
  preset: FullAIPlaybookPreset;
  enabled: boolean;
  pure_custom_prompt: boolean;
  require_htf_alignment: boolean;
  allow_asia_session: boolean;
  min_adx: number;
  min_sl_tp_distance_usd: number;
  target_min_rr: number;
  apply_to_dual_ai: boolean;
  custom_instructions: string;
}

export interface FullAIPromptPreviewResponse {
  account_id: string;
  symbol: string;
  primary_tf: string;
  risk_mode: string;
  market_execution_enabled: boolean;
  min_confidence: number;
  custom_playbook: FullAICustomPlaybook;
  system_prompt: string;
}

export interface FullAIModeStatus {
  account_id: string;
  environment: string;
  symbol: string;
  config: {
    ai_enabled?: boolean;
    ai_operating_mode?: AIOperatingMode;
    full_ai_mode_enabled: boolean;
    market_execution_enabled: boolean;
    live_market_execution_confirmed: boolean;
    live_market_execution_confirmed_at: string | null;
    max_pending_modifications: number;
    pending_reanalysis_cooldown_sec: number;
    max_market_slippage_points: number;
    min_confidence?: number;
    custom_playbook?: FullAICustomPlaybook;
  };
  safety_status: {
    risk_engine_active: boolean;
    single_active_cycle_lock: string;
    is_cycle_locked: boolean;
    mt5_ea_status: string;
    reconciliation_status: string;
    emergency_stop_active: boolean;
    auto_trading_enabled: boolean;
    market_execution_allowed_now: boolean;
  };
  latest_analysis: FullAIAnalysisRecord | null;
  active_pending_order: {
    id: string;
    broker_ticket: number;
    symbol: string;
    order_type: string;
    volume: number;
    entry_price: number;
    stop_loss: number;
    take_profit: number;
    expiration_utc: string | null;
    modification_count: number;
    max_modifications: number;
    thesis_status: string;
    last_ai_action: string | null;
    last_reanalyzed_at: string | null;
  } | null;
  latest_pending_evaluation: PendingEvaluationRecord | null;
}

export interface FullAIModeConfigPayload {
  account_id?: string | null;
  ai_enabled?: boolean;
  ai_operating_mode?: AIOperatingMode;
  full_ai_mode_enabled: boolean;
  market_execution_enabled: boolean;
  confirm_live_market_execution?: boolean;
  confirmation_phrase?: string;
  max_pending_modifications: number;
  pending_reanalysis_cooldown_sec: number;
  max_market_slippage_points: number;
  min_confidence: number;
  custom_playbook?: FullAICustomPlaybook;
}

export interface FullAIAnalyzeResult {
  mode: string;
  status: string;
  correlation_id: string;
  ai_called: boolean;
  decision?: string | null;
  action?: string | null;
  market_bias?: string | null;
  thesis_status?: string | null;
  confidence?: number | null;
  command_id?: string | null;
  reason: string;
}

export interface StrategyRecord {
  id: string;
  name: string;
  description: string | null;
  instrument: string;
  is_active: boolean;
  status?: string;
  is_deleted?: boolean;
  current_version_id: string | null;
  version_number?: number;
  config_hash?: string | null;
  modules_config?: { active_modules?: string[]; non_repainting?: boolean; [key: string]: unknown };
  thresholds?: { score_threshold?: number; confluence_threshold?: number; [key: string]: unknown };
  in_active_cycle?: boolean;
  created_at: string;
  updated_at?: string;
  [key: string]: unknown;
}

export type RiskOperatingMode = 'PROTECTED' | 'BALANCED' | 'AGGRESSIVE' | 'CUSTOM' | 'OFF';

export interface RiskModeInfo {
  mode: RiskOperatingMode;
  title: string;
  banner: string;
  color: 'green' | 'blue' | 'amber' | 'neutral' | 'red';
  description: string;
  behavior: string;
  requires_confirmation: boolean;
  suggested_preset?: Record<string, unknown>;
}

export interface EffectiveRiskConfig {
  risk_mode: RiskOperatingMode;
  status_banner: string;
  is_risk_off: boolean;
  display_notice: string;
  enabled_policies: string[];
  relaxed_policies: string[];
  disabled_policies: string[];
  mandatory_protections: string[];
  effective_values: Record<string, unknown>;
  parameter_states: Record<string, boolean>;
}
