package com.dbstrade.app.core.storage

import android.content.Context
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import com.dbstrade.app.core.network.DashboardDto

/**
 * Local non-authoritative cache so the Dashboard remains informative when offline.
 * Explicitly records last sync timestamp so UI displays STALE / OFFLINE warnings.
 * Broker MT5 + Backend PostgreSQL remain the sole authoritative source of truth.
 */
class LocalCacheStore(context: Context) {

    private val prefs = context.getSharedPreferences("dbs_trade_non_auth_cache", Context.MODE_PRIVATE)
    private val json = Json { ignoreUnknownKeys = true; encodeDefaults = true }

    fun saveDashboard(dto: DashboardDto) {
        prefs.edit()
            .putString(KEY_DASHBOARD_JSON, json.encodeToString(dto))
            .putLong(KEY_DASHBOARD_SYNCED_MS, System.currentTimeMillis())
            .apply()
    }

    fun loadCachedDashboard(): Pair<DashboardDto?, Long> {
        val raw = prefs.getString(KEY_DASHBOARD_JSON, null) ?: return null to 0L
        val ts = prefs.getLong(KEY_DASHBOARD_SYNCED_MS, 0L)
        return try {
            json.decodeFromString<DashboardDto>(raw) to ts
        } catch (_: Exception) {
            null to 0L
        }
    }

    fun clear() {
        prefs.edit().clear().apply()
    }

    companion object {
        private const val KEY_DASHBOARD_JSON = "cached_dashboard_json"
        private const val KEY_DASHBOARD_SYNCED_MS = "cached_dashboard_synced_ms"
    }
}
