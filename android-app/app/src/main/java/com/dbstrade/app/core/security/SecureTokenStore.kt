package com.dbstrade.app.core.security

import android.content.Context
import android.content.SharedPreferences
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import com.dbstrade.app.BuildConfig

/**
 * Android Keystore-backed encrypted token & server endpoint store.
 * SECURITY (DBS-SEC-016):
 * - Never falls back to plaintext SharedPreferences on disk.
 * - If Android Keystore is unavailable, degrades safely to volatile in-memory session storage.
 * - Never stores AI API keys or MT5 broker passwords on-device.
 */
class SecureTokenStore(context: Context) {

    private val encryptedPrefs: SharedPreferences? = try {
        val masterKey = MasterKey.Builder(context)
            .setKeyScheme(MasterKey.KeyScheme.AES256_GCM)
            .build()
        EncryptedSharedPreferences.create(
            context,
            "dbs_trade_keystore_prefs",
            masterKey,
            EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
            EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM
        )
    } catch (_: Exception) {
        null
    }

    // Volatile in-memory fallback (never written to plaintext disk)
    @Volatile
    private var memAccessToken: String? = null

    @Volatile
    private var memRefreshToken: String? = null

    @Volatile
    private var memApiBaseUrl: String = BuildConfig.DEFAULT_API_BASE_URL

    @Volatile
    private var memUserEmail: String? = null

    val isHardwareEncryptedStorageActive: Boolean
        get() = encryptedPrefs != null

    var accessToken: String?
        get() = encryptedPrefs?.getString(KEY_ACCESS_TOKEN, null) ?: memAccessToken
        set(value) {
            memAccessToken = value
            encryptedPrefs?.edit()?.putString(KEY_ACCESS_TOKEN, value)?.apply()
        }

    var refreshToken: String?
        get() = encryptedPrefs?.getString(KEY_REFRESH_TOKEN, null) ?: memRefreshToken
        set(value) {
            memRefreshToken = value
            encryptedPrefs?.edit()?.putString(KEY_REFRESH_TOKEN, value)?.apply()
        }

    var apiBaseUrl: String
        get() = encryptedPrefs?.getString(KEY_API_BASE_URL, BuildConfig.DEFAULT_API_BASE_URL)
            ?: memApiBaseUrl
        set(value) {
            val normalized = if (value.endsWith("/")) value else "$value/"
            memApiBaseUrl = normalized
            encryptedPrefs?.edit()?.putString(KEY_API_BASE_URL, normalized)?.apply()
        }

    var userEmail: String?
        get() = encryptedPrefs?.getString(KEY_USER_EMAIL, null) ?: memUserEmail
        set(value) {
            memUserEmail = value
            encryptedPrefs?.edit()?.putString(KEY_USER_EMAIL, value)?.apply()
        }

    fun isLoggedIn(): Boolean = !accessToken.isNullOrBlank() && !refreshToken.isNullOrBlank()

    fun clearSession() {
        memAccessToken = null
        memRefreshToken = null
        encryptedPrefs?.edit()
            ?.remove(KEY_ACCESS_TOKEN)
            ?.remove(KEY_REFRESH_TOKEN)
            ?.apply()
    }

    companion object {
        private const val KEY_ACCESS_TOKEN = "access_token"
        private const val KEY_REFRESH_TOKEN = "refresh_token"
        private const val KEY_API_BASE_URL = "api_base_url"
        private const val KEY_USER_EMAIL = "user_email"
    }
}
