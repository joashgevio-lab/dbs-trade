package com.dbstrade.app.core.network

import com.dbstrade.app.core.security.SecureTokenStore
import com.jakewharton.retrofit2.converter.kotlinx.serialization.asConverterFactory
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import okhttp3.Authenticator
import okhttp3.Interceptor
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import okhttp3.Route
import retrofit2.Retrofit
import java.util.concurrent.TimeUnit

object NetworkClient {

    private val refreshLock = Any()

    private val json = Json {
        ignoreUnknownKeys = true
        encodeDefaults = true
        isLenient = true
    }

    private fun responseCount(response: Response): Int {
        var count = 1
        var prior = response.priorResponse
        while (prior != null) {
            count++
            prior = prior.priorResponse
        }
        return count
    }

    /**
     * Thread-safe OkHttp Authenticator that automatically exchanges the stored refresh_token
     * for a fresh rotated access_token + refresh_token pair upon HTTP 401, eliminating
     * 15-minute session expiration interruptions.
     */
    private class TokenRefreshAuthenticator(
        private val tokenStore: SecureTokenStore
    ) : Authenticator {
        private val bareClient = OkHttpClient.Builder()
            .connectTimeout(15, TimeUnit.SECONDS)
            .readTimeout(15, TimeUnit.SECONDS)
            .build()

        override fun authenticate(route: Route?, response: Response): Request? {
            val reqPath = response.request.url.encodedPath
            if (reqPath.endsWith("/auth/login") || reqPath.endsWith("/auth/refresh") || reqPath.endsWith("/auth/register")) {
                return null
            }
            if (responseCount(response) >= 2) {
                return null
            }

            synchronized(refreshLock) {
                val failedAuthHeader = response.request.header("Authorization")
                val latestAccess = tokenStore.accessToken
                // If another concurrent request already rotated the token, retry immediately with the new token
                if (!latestAccess.isNullOrBlank() && "Bearer $latestAccess" != failedAuthHeader) {
                    return response.request.newBuilder()
                        .header("Authorization", "Bearer $latestAccess")
                        .build()
                }

                val currentRefresh = tokenStore.refreshToken ?: return null
                val bodyJson = json.encodeToString(RefreshPayload(currentRefresh))
                val refreshUrl = tokenStore.apiBaseUrl.trimEnd('/') + "/auth/refresh"
                val refreshReq = Request.Builder()
                    .url(refreshUrl)
                    .post(bodyJson.toRequestBody("application/json".toMediaType()))
                    .build()

                return try {
                    bareClient.newCall(refreshReq).execute().use { refreshResp ->
                        if (refreshResp.isSuccessful) {
                            val rawBody = refreshResp.body?.string() ?: return null
                            val newTokens = json.decodeFromString<TokenDto>(rawBody)
                            tokenStore.accessToken = newTokens.accessToken
                            tokenStore.refreshToken = newTokens.refreshToken
                            response.request.newBuilder()
                                .header("Authorization", "Bearer ${newTokens.accessToken}")
                                .build()
                        } else {
                            if (refreshResp.code == 401) {
                                tokenStore.clearSession()
                            }
                            null
                        }
                    }
                } catch (_: Exception) {
                    null
                }
            }
        }
    }

    fun buildOkHttp(tokenStore: SecureTokenStore): OkHttpClient {
        val authInterceptor = Interceptor { chain ->
            val reqBuilder = chain.request().newBuilder()
            val token = tokenStore.accessToken
            if (!token.isNullOrBlank()) {
                reqBuilder.header("Authorization", "Bearer $token")
            }
            chain.proceed(reqBuilder.build())
        }
        return OkHttpClient.Builder()
            .addInterceptor(authInterceptor)
            .authenticator(TokenRefreshAuthenticator(tokenStore))
            .connectTimeout(15, TimeUnit.SECONDS)
            .readTimeout(20, TimeUnit.SECONDS)
            .writeTimeout(20, TimeUnit.SECONDS)
            .build()
    }

    fun buildApi(tokenStore: SecureTokenStore): DbsTradeApi {
        val contentType = "application/json".toMediaType()
        return Retrofit.Builder()
            .baseUrl(tokenStore.apiBaseUrl)
            .client(buildOkHttp(tokenStore))
            .addConverterFactory(json.asConverterFactory(contentType))
            .build()
            .create(DbsTradeApi::class.java)
    }
}
