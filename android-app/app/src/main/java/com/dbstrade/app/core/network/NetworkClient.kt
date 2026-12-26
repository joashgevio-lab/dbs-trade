package com.dbstrade.app.core.network

import com.dbstrade.app.core.security.SecureTokenStore
import com.jakewharton.retrofit2.converter.kotlinx.serialization.asConverterFactory
import kotlinx.serialization.json.Json
import okhttp3.Interceptor
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import retrofit2.Retrofit
import java.util.concurrent.TimeUnit

object NetworkClient {

    private val json = Json {
        ignoreUnknownKeys = true
        encodeDefaults = true
        isLenient = true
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
