package com.dbstrade.app.feature

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.dbstrade.app.core.network.*
import com.dbstrade.app.data.repository.DbsTradeRepository
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

data class AppUiState(
    val isAuthenticated: Boolean = false,
    val isLoading: Boolean = false,
    val isOfflineOrStale: Boolean = false,
    val lastSyncedMs: Long = 0L,
    val wsConnected: Boolean = false,
    val errorBanner: String? = null,
    val infoBanner: String? = null,
    val apiBaseUrl: String = "",
    val dashboard: DashboardDto = DashboardDto(),
    val selectedChartTimeframe: String = "M15",
    val chartData: MarketCandlesResponseDto = MarketCandlesResponseDto(),
    val aiProviders: List<AiProviderDto> = emptyList(),
    val aiCredentials: List<AiCredentialDto> = emptyList(),
    val aiModels: List<AiModelDto> = emptyList(),
    val aiActiveConfig: AiActiveConfigDto = AiActiveConfigDto(),
    val aiUsage: AiUsageDto = AiUsageDto(),
    val aiCost: AiCostDto = AiCostDto(),
    val history: List<DealHistoryDto> = emptyList(),
    val tradeCycles: List<TradeCycleDto> = emptyList(),
    val notifications: List<NotificationItemDto> = emptyList()
)

class MainViewModel(application: Application) : AndroidViewModel(application) {
    private val repo = DbsTradeRepository(application)

    private val _state = MutableStateFlow(
        AppUiState(
            isAuthenticated = repo.tokenStore.isLoggedIn(),
            apiBaseUrl = repo.tokenStore.apiBaseUrl
        )
    )
    val state: StateFlow<AppUiState> = _state.asStateFlow()

    init {
        viewModelScope.launch {
            repo.wsClient.connected.collect { conn ->
                _state.update { it.copy(wsConnected = conn) }
            }
        }
        viewModelScope.launch {
            repo.wsClient.events.collect {
                refreshAll()
            }
        }
        if (repo.tokenStore.isLoggedIn()) {
            repo.wsClient.connect()
            refreshAll()
        }
    }

    fun updateServerUrl(url: String) {
        repo.tokenStore.apiBaseUrl = url.trim()
        _state.update { it.copy(apiBaseUrl = repo.tokenStore.apiBaseUrl, infoBanner = "Server URL diperbarui") }
    }

    fun clearBanners() {
        _state.update { it.copy(errorBanner = null, infoBanner = null) }
    }

    fun login(email: String, password: String) {
        viewModelScope.launch {
            _state.update { it.copy(isLoading = true, errorBanner = null) }
            repo.login(email, password)
                .onSuccess {
                    _state.update { it.copy(isAuthenticated = true, isLoading = false, infoBanner = "Login berhasil") }
                    refreshAll()
                }
                .onFailure { err ->
                    _state.update { it.copy(isLoading = false, errorBanner = err.message ?: "Login gagal") }
                }
        }
    }

    fun register(email: String, password: String, fullName: String) {
        viewModelScope.launch {
            _state.update { it.copy(isLoading = true, errorBanner = null) }
            repo.register(email, password, fullName)
                .onSuccess {
                    _state.update { it.copy(isLoading = false, infoBanner = "Registrasi berhasil. Silakan login.") }
                }
                .onFailure { err ->
                    _state.update { it.copy(isLoading = false, errorBanner = err.message ?: "Registrasi gagal") }
                }
        }
    }

    fun logout() {
        viewModelScope.launch {
            repo.logout()
            _state.update { AppUiState(isAuthenticated = false, apiBaseUrl = repo.tokenStore.apiBaseUrl) }
        }
    }

    fun selectChartTimeframe(tf: String) {
        _state.update { it.copy(selectedChartTimeframe = tf) }
        refreshChart()
    }

    fun refreshChart() {
        viewModelScope.launch {
            val tf = _state.value.selectedChartTimeframe
            val sym = _state.value.dashboard.activeSymbol
            repo.getMarketCandles(sym, tf).onSuccess { chart ->
                _state.update { it.copy(chartData = chart) }
            }
        }
    }

    fun refreshAll() {
        viewModelScope.launch {
            _state.update { it.copy(isLoading = true) }
            val tokenBefore = repo.tokenStore.accessToken
            val dashRes = repo.fetchDashboard()

            // If OkHttp auto-refreshed the access token during fetchDashboard, reconnect WebSocket with fresh token!
            if (repo.tokenStore.isLoggedIn() && repo.tokenStore.accessToken != tokenBefore) {
                repo.wsClient.connect()
            } else if (!repo.tokenStore.isLoggedIn()) {
                // Refresh token was also invalid/revoked -> gracefully return to login
                _state.update { it.copy(isAuthenticated = false, isLoading = false, errorBanner = "Sesi berakhir. Silakan masuk kembali.") }
                return@launch
            }

            val providers = repo.getAiProviders().getOrDefault(_state.value.aiProviders)
            val creds = repo.getAiCredentials().getOrDefault(_state.value.aiCredentials)
            val models = repo.getAiModels().getOrDefault(_state.value.aiModels)
            val activeAiCfg = repo.getAiActiveConfig().getOrDefault(_state.value.aiActiveConfig)
            val usage = repo.getAiUsage().getOrDefault(_state.value.aiUsage)
            val cost = repo.getAiCost().getOrDefault(_state.value.aiCost)
            val hist = repo.getHistory().getOrDefault(_state.value.history)
            val cycles = repo.getTradeCycles().getOrDefault(_state.value.tradeCycles)
            val notifs = repo.getNotifications().getOrDefault(_state.value.notifications)
            val activeSym = (dashRes.dashboard ?: _state.value.dashboard).activeSymbol
            val chart = repo.getMarketCandles(activeSym, _state.value.selectedChartTimeframe).getOrDefault(_state.value.chartData)

            _state.update {
                it.copy(
                    isLoading = false,
                    dashboard = dashRes.dashboard ?: it.dashboard,
                    chartData = chart,
                    isOfflineOrStale = dashRes.isOfflineOrStale,
                    lastSyncedMs = dashRes.lastSyncedMs,
                    errorBanner = if (dashRes.isOfflineOrStale) dashRes.errorMessage else null,
                    aiProviders = providers,
                    aiCredentials = creds,
                    aiModels = models,
                    aiActiveConfig = activeAiCfg,
                    aiUsage = usage,
                    aiCost = cost,
                    history = hist,
                    tradeCycles = cycles,
                    notifications = notifs
                )
            }
        }
    }

    fun selectTradingMode(mode: String) {
        viewModelScope.launch {
            repo.updateTradingMode(mode)
                .onSuccess {
                    _state.update { it.copy(infoBanner = "Mode $mode tersimpan (berlaku segera jika IDLE, atau cycle berikutnya jika terkunci).") }
                    refreshAll()
                }
                .onFailure { e -> _state.update { it.copy(errorBanner = e.message) } }
        }
    }

    fun startAutoTrading() {
        viewModelScope.launch {
            repo.startTrading()
                .onSuccess { _state.update { it.copy(infoBanner = "Auto Trading diaktifkan") }; refreshAll() }
                .onFailure { e -> _state.update { it.copy(errorBanner = e.message ?: "Gagal Start Auto Trading") } }
        }
    }

    fun stopAutoTrading() {
        viewModelScope.launch {
            repo.stopTrading()
                .onSuccess { _state.update { it.copy(infoBanner = "Entry baru dihentikan. SL/TP broker tetap aktif.") }; refreshAll() }
                .onFailure { e -> _state.update { it.copy(errorBanner = e.message) } }
        }
    }

    fun triggerEmergencyStop(cancelPending: Boolean, closePositions: Boolean, reason: String) {
        viewModelScope.launch {
            repo.emergencyStop(cancelPending, closePositions, reason)
                .onSuccess { _state.update { it.copy(infoBanner = "Emergency Stop dikirim. Menunggu konfirmasi MT5.") }; refreshAll() }
                .onFailure { e -> _state.update { it.copy(errorBanner = e.message) } }
        }
    }

    fun saveAiCredential(providerSlug: String, label: String, apiKey: String, customUrl: String?) {
        viewModelScope.launch {
            repo.saveAiCredential(providerSlug, label, apiKey, customUrl)
                .onSuccess { _state.update { it.copy(infoBanner = "BYOK API Key tersimpan terenkripsi di Backend.") }; refreshAll() }
                .onFailure { e -> _state.update { it.copy(errorBanner = e.message) } }
        }
    }

    fun testAiConnection(credentialId: String) {
        viewModelScope.launch {
            _state.update { it.copy(isLoading = true, errorBanner = null, infoBanner = null) }
            repo.testAiConnection(credentialId)
                .onSuccess { res ->
                    if (res.ok) {
                        _state.update { it.copy(isLoading = false, infoBanner = "Koneksi ${res.providerSlug.uppercase()} OK (${res.latencyMs} ms)") }
                    } else {
                        _state.update { it.copy(isLoading = false, errorBanner = "Test gagal (${res.status}): ${res.message}") }
                    }
                    refreshAll()
                }
                .onFailure { e -> _state.update { it.copy(isLoading = false, errorBanner = e.message ?: "Gagal test koneksi AI") } }
        }
    }

    fun refreshAiModels(providerSlug: String, credentialId: String?) {
        viewModelScope.launch {
            _state.update { it.copy(isLoading = true, errorBanner = null, infoBanner = null) }
            repo.refreshAiModels(providerSlug, credentialId)
                .onSuccess { res ->
                    _state.update {
                        it.copy(
                            isLoading = false,
                            infoBanner = "Katalog ${res.providerSlug.uppercase()} diperbarui: ${res.modelsSynced} model (${res.sourceType})"
                        )
                    }
                    refreshAll()
                }
                .onFailure { e -> _state.update { it.copy(isLoading = false, errorBanner = e.message ?: "Gagal refresh katalog model") } }
        }
    }

    fun activateAiModel(
        providerSlug: String,
        credentialId: String?,
        modelId: String,
        monthlyBudgetUsd: Double,
        dailyRequestLimit: Int
    ) {
        viewModelScope.launch {
            _state.update { it.copy(isLoading = true, errorBanner = null) }
            repo.updateAiActiveConfig(
                AiActiveConfigUpdatePayload(
                    providerSlug = providerSlug,
                    credentialId = credentialId,
                    modelId = modelId,
                    monthlyBudgetUsd = monthlyBudgetUsd,
                    dailyRequestLimit = dailyRequestLimit,
                    hardStopOnBudget = true
                )
            ).onSuccess {
                _state.update { it.copy(isLoading = false, infoBanner = "AI Aktif: ${providerSlug.uppercase()} / $modelId") }
                refreshAll()
            }.onFailure { e ->
                _state.update { it.copy(isLoading = false, errorBanner = e.message ?: "Gagal mengaktifkan model AI") }
            }
        }
    }

    fun saveRiskSettings(payload: RiskSettingsPayload) {
        viewModelScope.launch {
            repo.saveRiskSettings(payload)
                .onSuccess { _state.update { it.copy(infoBanner = "Konfigurasi Risk Engine tersimpan & dikonfirmasi.") }; refreshAll() }
                .onFailure { e -> _state.update { it.copy(errorBanner = e.message) } }
        }
    }

    fun saveLotSettings(payload: LotSettingsPayload) {
        viewModelScope.launch {
            repo.saveLotSettings(payload)
                .onSuccess { _state.update { it.copy(infoBanner = "Pengaturan Lot tersimpan & dikonfirmasi.") }; refreshAll() }
                .onFailure { e -> _state.update { it.copy(errorBanner = e.message) } }
        }
    }

    fun resolveErrorLock(cycleId: String) {
        viewModelScope.launch {
            repo.resolveErrorLock(cycleId)
                .onSuccess { _state.update { it.copy(infoBanner = "ERROR_LOCKED diselesaikan setelah rekonsiliasi MT5 OK.") }; refreshAll() }
                .onFailure { e -> _state.update { it.copy(errorBanner = e.message) } }
        }
    }

    fun markNotificationRead(id: String) {
        viewModelScope.launch {
            repo.markNotificationRead(id)
            refreshAll()
        }
    }
}
