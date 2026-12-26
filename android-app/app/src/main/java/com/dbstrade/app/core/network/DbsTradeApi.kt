package com.dbstrade.app.core.network

import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.POST
import retrofit2.http.PUT
import retrofit2.http.Path
import retrofit2.http.Query

interface DbsTradeApi {
    @POST("auth/login")
    suspend fun login(@Body payload: LoginPayload): TokenDto

    @POST("auth/register")
    suspend fun register(@Body payload: RegisterPayload): GenericStatusDto

    @POST("auth/refresh")
    suspend fun refresh(@Body payload: RefreshPayload): TokenDto

    @POST("auth/logout")
    suspend fun logout(@Body payload: Map<String, String> = emptyMap()): GenericStatusDto

    @GET("dashboard")
    suspend fun getDashboard(): DashboardDto

    @GET("ai/providers")
    suspend fun getAiProviders(): List<AiProviderDto>

    @GET("ai/credentials")
    suspend fun getAiCredentials(): List<AiCredentialDto>

    @POST("ai/credentials")
    suspend fun createAiCredential(@Body payload: AiCredentialCreatePayload): AiCredentialDto

    @POST("ai/test-connection")
    suspend fun testAiConnection(@Body payload: AiTestConnectionPayload): AiTestConnectionDto

    @GET("ai/models")
    suspend fun getAiModels(@Query("provider_slug") providerSlug: String? = null): List<AiModelDto>

    @POST("ai/models/refresh")
    suspend fun refreshAiModels(@Body payload: AiModelsRefreshPayload): AiModelsRefreshDto

    @GET("ai/active-config")
    suspend fun getAiActiveConfig(): AiActiveConfigDto

    @PUT("ai/active-config")
    suspend fun updateAiActiveConfig(@Body payload: AiActiveConfigUpdatePayload): AiActiveConfigDto

    @GET("market-data/candles")
    suspend fun getMarketCandles(
        @Query("symbol") symbol: String? = null,
        @Query("timeframe") timeframe: String = "M15",
        @Query("limit") limit: Int = 60
    ): MarketCandlesResponseDto

    @GET("ai/usage")
    suspend fun getAiUsage(): AiUsageDto

    @GET("ai/cost")
    suspend fun getAiCost(): AiCostDto

    @PUT("trading/mode")
    suspend fun updateTradingMode(@Body payload: TradingModeUpdatePayload): Map<String, kotlinx.serialization.json.JsonElement>

    @POST("trading/start")
    suspend fun startTrading(@Body payload: Map<String, String> = emptyMap()): Map<String, kotlinx.serialization.json.JsonElement>

    @POST("trading/stop")
    suspend fun stopTrading(@Body payload: Map<String, String> = emptyMap()): Map<String, kotlinx.serialization.json.JsonElement>

    @POST("trading/emergency-stop")
    suspend fun emergencyStop(@Body payload: EmergencyStopPayload): Map<String, kotlinx.serialization.json.JsonElement>

    @PUT("risk/settings")
    suspend fun updateRiskSettings(@Body payload: RiskSettingsPayload): Map<String, kotlinx.serialization.json.JsonElement>

    @PUT("lot/settings")
    suspend fun updateLotSettings(@Body payload: LotSettingsPayload): Map<String, kotlinx.serialization.json.JsonElement>

    @GET("history")
    suspend fun getHistory(): List<DealHistoryDto>

    @GET("trade-cycles")
    suspend fun getTradeCycles(): List<TradeCycleDto>

    @POST("trade-cycles/{cycleId}/resolve-error-lock")
    suspend fun resolveErrorLock(@Path("cycleId") cycleId: String): Map<String, kotlinx.serialization.json.JsonElement>

    @GET("notifications")
    suspend fun getNotifications(): List<NotificationItemDto>

    @POST("notifications/{id}/read")
    suspend fun markNotificationRead(@Path("id") id: String): GenericStatusDto
}
