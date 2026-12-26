package com.dbstrade.app.core.network

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
data class LoginPayload(
    val email: String,
    val password: String,
    @SerialName("device_identifier") val deviceIdentifier: String,
    @SerialName("device_name") val deviceName: String,
    val platform: String = "ANDROID",
    @SerialName("app_version") val appVersion: String = "1.0.0"
)

@Serializable
data class RegisterPayload(
    val email: String,
    val password: String,
    @SerialName("full_name") val fullName: String,
    val timezone: String = "UTC"
)

@Serializable
data class RefreshPayload(
    @SerialName("refresh_token") val refreshToken: String
)

@Serializable
data class TokenDto(
    @SerialName("access_token") val accessToken: String,
    @SerialName("refresh_token") val refreshToken: String,
    @SerialName("token_type") val tokenType: String = "bearer",
    @SerialName("user_id") val userId: String = "",
    val role: String = "USER"
)

@Serializable
data class AccountMetricsDto(
    val balance: Double? = null,
    val equity: Double? = null,
    @SerialName("free_margin") val freeMargin: Double? = null,
    @SerialName("floating_pl") val floatingPl: Double? = null,
    @SerialName("current_spread_points") val currentSpreadPoints: Double? = null
)

@Serializable
data class TradeCycleSummaryDto(
    val state: String = "IDLE",
    @SerialName("is_locked") val isLocked: Boolean = false,
    @SerialName("setup_id") val setupId: String? = null,
    @SerialName("locked_mode") val lockedMode: String? = null,
    @SerialName("error_message") val errorMessage: String? = null
)

@Serializable
data class ActivePendingDto(
    val ticket: Long = 0,
    @SerialName("order_type") val orderType: String = "",
    val volume: Double = 0.0,
    val entry: Double = 0.0,
    val sl: Double = 0.0,
    val tp: Double = 0.0
)

@Serializable
data class ActivePositionDto(
    val ticket: Long = 0,
    val direction: String = "",
    val volume: Double = 0.0,
    val entry: Double = 0.0,
    val sl: Double = 0.0,
    val tp: Double = 0.0,
    @SerialName("floating_pl") val floatingPl: Double = 0.0
)

@Serializable
data class AiDashboardDto(
    val provider: String? = null,
    val model: String? = null,
    @SerialName("monthly_budget_usd") val monthlyBudgetUsd: Double = 10.0
)

@Serializable
data class RiskDashboardDto(
    val configured: Boolean = false,
    @SerialName("single_active_cycle_enforced") val singleActiveCycleEnforced: Boolean = true,
    @SerialName("market_order_disabled") val marketOrderDisabled: Boolean = true
)

@Serializable
data class AlertDto(
    val id: String = "",
    val severity: String = "INFO",
    val title: String = "",
    val message: String = "",
    @SerialName("created_at") val createdAt: String = ""
)

@Serializable
data class DashboardDto(
    @SerialName("app_name") val appName: String = "DBS TRADE",
    @SerialName("has_account") val hasAccount: Boolean = false,
    @SerialName("account_id") val accountId: String? = null,
    val environment: String = "DEMO",
    @SerialName("active_symbol") val activeSymbol: String = "XAUUSD",
    @SerialName("active_mode") val activeMode: String = "INTRADAY",
    @SerialName("pending_next_mode") val pendingNextMode: String? = null,
    @SerialName("auto_trading_enabled") val autoTradingEnabled: Boolean = false,
    @SerialName("live_trading_enabled") val liveTradingEnabled: Boolean = false,
    @SerialName("emergency_stop_active") val emergencyStopActive: Boolean = false,
    @SerialName("vps_ea_status") val vpsEaStatus: String = "DISCONNECTED",
    @SerialName("mt5_reconciliation_status") val mt5ReconciliationStatus: String = "UNKNOWN",
    @SerialName("last_heartbeat_utc") val lastHeartbeatUtc: String? = null,
    @SerialName("account_metrics") val accountMetrics: AccountMetricsDto = AccountMetricsDto(),
    @SerialName("trade_cycle") val tradeCycle: TradeCycleSummaryDto = TradeCycleSummaryDto(),
    @SerialName("active_pending_order") val activePendingOrder: ActivePendingDto? = null,
    @SerialName("active_position") val activePosition: ActivePositionDto? = null,
    val ai: AiDashboardDto = AiDashboardDto(),
    @SerialName("risk_status") val riskStatus: RiskDashboardDto = RiskDashboardDto(),
    val alerts: List<AlertDto> = emptyList(),
    val message: String? = null
)

@Serializable
data class AiProviderDto(
    val id: String,
    val slug: String,
    @SerialName("display_name") val displayName: String,
    @SerialName("supports_dynamic_catalog") val supportsDynamicCatalog: Boolean = true,
    @SerialName("supports_structured_output") val supportsStructuredOutput: Boolean = true
)

@Serializable
data class AiCredentialCreatePayload(
    @SerialName("provider_slug") val providerSlug: String,
    val label: String,
    @SerialName("api_key") val apiKey: String,
    @SerialName("custom_base_url") val customBaseUrl: String? = null
)

@Serializable
data class AiCredentialDto(
    val id: String,
    @SerialName("provider_slug") val providerSlug: String,
    @SerialName("provider_name") val providerName: String,
    val label: String,
    @SerialName("key_masked_display") val keyMaskedDisplay: String,
    @SerialName("is_valid") val isValid: Boolean = false,
    @SerialName("last_test_status") val lastTestStatus: String? = null,
    @SerialName("last_test_latency_ms") val lastTestLatencyMs: Int? = null
)

@Serializable
data class AiUsageDto(
    @SerialName("total_requests") val totalRequests: Int = 0,
    @SerialName("provider_calls") val providerCalls: Int = 0,
    @SerialName("cache_hits") val cacheHits: Int = 0,
    @SerialName("error_count") val errorCount: Int = 0,
    @SerialName("total_tokens") val totalTokens: Int = 0,
    @SerialName("avg_latency_ms") val avgLatencyMs: Int = 0
)

@Serializable
data class AiCostDto(
    @SerialName("daily_estimated_cost_usd") val dailyEstimatedCostUsd: Double = 0.0,
    @SerialName("monthly_estimated_cost_usd") val monthlyEstimatedCostUsd: Double = 0.0,
    @SerialName("monthly_budget_usd") val monthlyBudgetUsd: Double = 10.0,
    @SerialName("remaining_budget_usd") val remainingBudgetUsd: Double = 10.0,
    @SerialName("hard_stop_triggered") val hardStopTriggered: Boolean = false
)

@Serializable
data class TradingModeUpdatePayload(
    val mode: String,
    @SerialName("activate_mode") val activateMode: Boolean = true
)

@Serializable
data class LotSettingsPayload(
    @SerialName("lot_mode") val lotMode: String,
    @SerialName("manual_lot_size") val manualLotSize: Double? = null,
    @SerialName("auto_lot_basis") val autoLotBasis: String = "EQUITY",
    @SerialName("auto_risk_percent") val autoRiskPercent: Double? = null,
    @SerialName("confirm_lot_parameters") val confirmLotParameters: Boolean = true
)

@Serializable
data class RiskSettingsPayload(
    @SerialName("require_stop_loss") val requireStopLoss: Boolean = true,
    @SerialName("min_risk_reward") val minRiskReward: Double = 2.0,
    @SerialName("max_risk_per_trade_pct") val maxRiskPerTradePct: Double = 1.0,
    @SerialName("max_daily_loss_pct") val maxDailyLossPct: Double = 3.0,
    @SerialName("max_weekly_loss_pct") val maxWeeklyLossPct: Double = 6.0,
    @SerialName("max_drawdown_pct") val maxDrawdownPct: Double = 10.0,
    @SerialName("max_consecutive_losses") val maxConsecutiveLosses: Int = 3,
    @SerialName("max_spread_points") val maxSpreadPoints: Double = 30.0,
    @SerialName("max_slippage_points") val maxSlippagePoints: Double = 15.0,
    @SerialName("max_margin_usage_pct") val maxMarginUsagePct: Double = 30.0,
    @SerialName("min_margin_level_pct") val minMarginLevelPct: Double = 300.0,
    @SerialName("max_holding_minutes") val maxHoldingMinutes: Int = 360,
    @SerialName("allow_overnight") val allowOvernight: Boolean = false,
    @SerialName("allow_weekend") val allowWeekend: Boolean = false,
    @SerialName("news_filter_enabled") val newsFilterEnabled: Boolean = false,
    @SerialName("emergency_close_positions_policy") val emergencyClosePositionsPolicy: String = "MANUAL_CONFIRM",
    @SerialName("confirm_risk_parameters") val confirmRiskParameters: Boolean = true
)

@Serializable
data class EmergencyStopPayload(
    @SerialName("cancel_pending_orders") val cancelPendingOrders: Boolean,
    @SerialName("confirm_close_open_positions") val confirmCloseOpenPositions: Boolean,
    val reason: String
)

@Serializable
data class NotificationItemDto(
    val id: String,
    val category: String,
    val severity: String,
    val title: String,
    val message: String,
    @SerialName("is_read") val isRead: Boolean = false,
    @SerialName("created_at") val createdAt: String = ""
)

@Serializable
data class DealHistoryDto(
    @SerialName("broker_deal_ticket") val ticket: Long = 0,
    val symbol: String = "XAUUSD",
    @SerialName("entry_type") val entryType: String = "",
    val direction: String = "",
    val volume: Double = 0.0,
    val price: Double = 0.0,
    val profit: Double = 0.0,
    @SerialName("deal_time_utc") val dealTimeUtc: String = ""
)

@Serializable
data class TradeCycleDto(
    val id: String,
    @SerialName("setup_id") val setupId: String,
    @SerialName("trading_mode_locked") val tradingModeLocked: String,
    val symbol: String,
    val direction: String? = null,
    val state: String,
    @SerialName("is_active_lock") val isActiveLock: Boolean,
    @SerialName("broker_verified_closed") val brokerVerifiedClosed: Boolean,
    @SerialName("error_message") val errorMessage: String? = null
)

@Serializable
data class GenericStatusDto(
    val status: String = "ok",
    val message: String? = null
)

@Serializable
data class AiTestConnectionPayload(
    @SerialName("credential_id") val credentialId: String
)

@Serializable
data class AiTestConnectionDto(
    @SerialName("credential_id") val credentialId: String,
    @SerialName("provider_slug") val providerSlug: String,
    val ok: Boolean,
    val status: String,
    @SerialName("latency_ms") val latencyMs: Int = 0,
    val message: String = ""
)

@Serializable
data class AiModelDto(
    val id: String,
    @SerialName("provider_slug") val providerSlug: String,
    @SerialName("model_id") val modelId: String,
    @SerialName("display_name") val displayName: String,
    @SerialName("source_type") val sourceType: String = "PROVIDER_API",
    @SerialName("context_window") val contextWindow: Int? = null,
    @SerialName("input_price_per_1m") val inputPricePer1m: Double? = null,
    @SerialName("output_price_per_1m") val outputPricePer1m: Double? = null,
    @SerialName("supports_structured_output") val supportsStructuredOutput: Boolean = false,
    @SerialName("last_synced_at") val lastSyncedAt: String = ""
)

@Serializable
data class AiModelsRefreshPayload(
    @SerialName("provider_slug") val providerSlug: String,
    @SerialName("credential_id") val credentialId: String? = null
)

@Serializable
data class AiModelsRefreshDto(
    @SerialName("provider_slug") val providerSlug: String,
    @SerialName("source_type") val sourceType: String = "",
    @SerialName("models_synced") val modelsSynced: Int = 0,
    @SerialName("last_synced_at") val lastSyncedAt: String = ""
)

@Serializable
data class AiActiveConfigUpdatePayload(
    @SerialName("provider_slug") val providerSlug: String?,
    @SerialName("credential_id") val credentialId: String?,
    @SerialName("model_id") val modelId: String?,
    @SerialName("fallback_enabled") val fallbackEnabled: Boolean = false,
    @SerialName("max_input_tokens") val maxInputTokens: Int = 2000,
    @SerialName("max_output_tokens") val maxOutputTokens: Int = 350,
    @SerialName("timeout_seconds") val timeoutSeconds: Int = 15,
    @SerialName("daily_request_limit") val dailyRequestLimit: Int = 100,
    @SerialName("daily_token_limit") val dailyTokenLimit: Int = 200000,
    @SerialName("monthly_budget_usd") val monthlyBudgetUsd: Double = 10.0,
    @SerialName("hard_stop_on_budget") val hardStopOnBudget: Boolean = true,
    @SerialName("cache_ttl_seconds") val cacheTtlSeconds: Int = 300
)

@Serializable
data class AiActiveConfigDto(
    @SerialName("provider_slug") val providerSlug: String? = null,
    @SerialName("credential_id") val credentialId: String? = null,
    @SerialName("model_id") val modelId: String? = null,
    @SerialName("fallback_enabled") val fallbackEnabled: Boolean = false,
    @SerialName("max_output_tokens") val maxOutputTokens: Int = 350,
    @SerialName("daily_request_limit") val dailyRequestLimit: Int = 100,
    @SerialName("monthly_budget_usd") val monthlyBudgetUsd: Double = 10.0,
    @SerialName("hard_stop_on_budget") val hardStopOnBudget: Boolean = true
)

@Serializable
data class MarketCandleDto(
    @SerialName("time_utc") val timeUtc: String,
    val open: Double,
    val high: Double,
    val low: Double,
    val close: Double,
    @SerialName("tick_volume") val tickVolume: Long = 0
)

@Serializable
data class ActiveChartLevelsDto(
    val kind: String = "",
    val label: String = "",
    val entry: Double = 0.0,
    val sl: Double = 0.0,
    val tp: Double = 0.0
)

@Serializable
data class MarketCandlesResponseDto(
    val symbol: String = "XAUUSD",
    val timeframe: String = "M15",
    @SerialName("current_bid") val currentBid: Double? = null,
    @SerialName("current_ask") val currentAsk: Double? = null,
    @SerialName("current_spread_points") val currentSpreadPoints: Double? = null,
    @SerialName("active_levels") val activeLevels: ActiveChartLevelsDto? = null,
    val candles: List<MarketCandleDto> = emptyList()
)
