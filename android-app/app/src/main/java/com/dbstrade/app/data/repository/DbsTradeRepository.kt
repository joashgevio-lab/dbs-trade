package com.dbstrade.app.data.repository

import android.content.Context
import android.os.Build
import com.dbstrade.app.core.network.*
import com.dbstrade.app.core.security.SecureTokenStore
import com.dbstrade.app.core.storage.LocalCacheStore
import com.dbstrade.app.core.websocket.DbsWebSocketClient

data class DashboardLoadResult(
    val dashboard: DashboardDto?,
    val isOfflineOrStale: Boolean,
    val lastSyncedMs: Long,
    val errorMessage: String? = null
)

class DbsTradeRepository(context: Context) {
    val tokenStore = SecureTokenStore(context)
    val cacheStore = LocalCacheStore(context)
    val wsClient = DbsWebSocketClient(tokenStore)

    private fun api(): DbsTradeApi = NetworkClient.buildApi(tokenStore)

    suspend fun login(email: String, password: String): Result<TokenDto> = runCatching {
        val resp = api().login(
            LoginPayload(
                email = email.trim(),
                password = password,
                deviceIdentifier = "${Build.MANUFACTURER}-${Build.MODEL}-${Build.ID}",
                deviceName = "${Build.MANUFACTURER} ${Build.MODEL}"
            )
        )
        tokenStore.accessToken = resp.accessToken
        tokenStore.refreshToken = resp.refreshToken
        tokenStore.userEmail = email.trim()
        wsClient.connect()
        resp
    }

    suspend fun register(email: String, password: String, fullName: String): Result<GenericStatusDto> = runCatching {
        api().register(RegisterPayload(email = email.trim(), password = password, fullName = fullName.trim()))
    }

    suspend fun logout() {
        runCatching { api().logout() }
        wsClient.disconnect()
        tokenStore.clearSession()
        cacheStore.clear()
    }

    suspend fun fetchDashboard(): DashboardLoadResult {
        return try {
            val fresh = api().getDashboard()
            cacheStore.saveDashboard(fresh)
            DashboardLoadResult(
                dashboard = fresh,
                isOfflineOrStale = false,
                lastSyncedMs = System.currentTimeMillis()
            )
        } catch (e: Exception) {
            val (cached, syncedMs) = cacheStore.loadCachedDashboard()
            DashboardLoadResult(
                dashboard = cached,
                isOfflineOrStale = true,
                lastSyncedMs = syncedMs,
                errorMessage = e.message ?: "Tidak dapat terhubung ke server DBS TRADE"
            )
        }
    }

    suspend fun getAiProviders() = runCatching { api().getAiProviders() }
    suspend fun getAiCredentials() = runCatching { api().getAiCredentials() }
    suspend fun saveAiCredential(providerSlug: String, label: String, apiKey: String, customUrl: String?) = runCatching {
        api().createAiCredential(AiCredentialCreatePayload(providerSlug, label, apiKey, customUrl))
    }
    suspend fun testAiConnection(credentialId: String) = runCatching {
        api().testAiConnection(AiTestConnectionPayload(credentialId))
    }
    suspend fun getAiModels(providerSlug: String? = null) = runCatching {
        api().getAiModels(providerSlug)
    }
    suspend fun refreshAiModels(providerSlug: String, credentialId: String? = null) = runCatching {
        api().refreshAiModels(AiModelsRefreshPayload(providerSlug, credentialId))
    }
    suspend fun getAiActiveConfig() = runCatching { api().getAiActiveConfig() }
    suspend fun updateAiActiveConfig(payload: AiActiveConfigUpdatePayload) = runCatching {
        api().updateAiActiveConfig(payload)
    }
    suspend fun getMarketCandles(symbol: String?, timeframe: String) = runCatching {
        api().getMarketCandles(symbol = symbol, timeframe = timeframe, limit = 60)
    }
    suspend fun getAiUsage() = runCatching { api().getAiUsage() }
    suspend fun getAiCost() = runCatching { api().getAiCost() }

    suspend fun updateTradingMode(mode: String) = runCatching {
        api().updateTradingMode(TradingModeUpdatePayload(mode = mode, activateMode = true))
    }

    suspend fun startTrading() = runCatching { api().startTrading() }
    suspend fun stopTrading() = runCatching { api().stopTrading() }
    suspend fun emergencyStop(cancelPending: Boolean, closePositions: Boolean, reason: String) = runCatching {
        api().emergencyStop(EmergencyStopPayload(cancelPending, closePositions, reason))
    }

    suspend fun saveRiskSettings(payload: RiskSettingsPayload) = runCatching { api().updateRiskSettings(payload) }
    suspend fun saveLotSettings(payload: LotSettingsPayload) = runCatching { api().updateLotSettings(payload) }

    suspend fun getHistory() = runCatching { api().getHistory() }
    suspend fun getTradeCycles() = runCatching { api().getTradeCycles() }
    suspend fun resolveErrorLock(cycleId: String) = runCatching { api().resolveErrorLock(cycleId) }
    suspend fun getNotifications() = runCatching { api().getNotifications() }
    suspend fun markNotificationRead(id: String) = runCatching { api().markNotificationRead(id) }
}
