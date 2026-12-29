package com.dbstrade.app.hybrid

import android.content.ContentValues
import android.content.Context
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.provider.MediaStore
import android.webkit.JavascriptInterface
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.widget.Toast
import com.dbstrade.app.BuildConfig
import com.dbstrade.app.core.security.SecureTokenStore
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import okhttp3.MediaType.Companion.toMediaTypeOrNull
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONObject
import java.io.ByteArrayInputStream
import java.io.File
import java.util.concurrent.TimeUnit

object DbsWebAssetInterceptor {
    const val VIRTUAL_HOST = "appassets.dbs.local"
    const val ALLOWED_ORIGIN_PREFIX = "https://$VIRTUAL_HOST/"
    const val START_URL = "https://$VIRTUAL_HOST/index.html"

    fun intercept(context: Context, uri: Uri): WebResourceResponse? {
        if (!uri.host.equals(VIRTUAL_HOST, ignoreCase = true)) {
            return null
        }
        val rawPath = (uri.path ?: "").trimStart('/')
        val cleanPath = if (rawPath.isBlank()) "index.html" else rawPath

        if (cleanPath.contains("..") || cleanPath.contains("\\")) {
            return WebResourceResponse(
                "text/plain",
                "UTF-8",
                403,
                "Forbidden",
                mapOf("X-Content-Type-Options" to "nosniff"),
                ByteArrayInputStream("Forbidden".toByteArray())
            )
        }

        val assetPath = "web/$cleanPath"
        return try {
            val stream = context.assets.open(assetPath)
            val mime = guessMimeType(cleanPath)
            val encoding = if (mime.startsWith("text/") || mime.contains("javascript") || mime.contains("json") || mime.contains("svg")) {
                "UTF-8"
            } else {
                null
            }
            WebResourceResponse(
                mime,
                encoding,
                200,
                "OK",
                mapOf(
                    "Cache-Control" to "no-store, no-cache, must-revalidate",
                    "Pragma" to "no-cache",
                    "X-Content-Type-Options" to "nosniff"
                ),
                stream
            )
        } catch (_: Exception) {
            if (!cleanPath.contains(".")) {
                try {
                    return WebResourceResponse(
                        "text/html",
                        "UTF-8",
                        200,
                        "OK",
                        mapOf(
                            "Cache-Control" to "no-store, no-cache, must-revalidate",
                            "Pragma" to "no-cache"
                        ),
                        context.assets.open("web/index.html")
                    )
                } catch (_: Exception) {
                }
            }
            WebResourceResponse(
                "text/plain",
                "UTF-8",
                404,
                "Not Found",
                mapOf("X-Content-Type-Options" to "nosniff"),
                ByteArrayInputStream("Not Found".toByteArray())
            )
        }
    }

    private fun guessMimeType(path: String): String = when {
        path.endsWith(".html", ignoreCase = true) -> "text/html"
        path.endsWith(".js", ignoreCase = true) || path.endsWith(".mjs", ignoreCase = true) -> "application/javascript"
        path.endsWith(".css", ignoreCase = true) -> "text/css"
        path.endsWith(".png", ignoreCase = true) -> "image/png"
        path.endsWith(".jpg", ignoreCase = true) || path.endsWith(".jpeg", ignoreCase = true) -> "image/jpeg"
        path.endsWith(".svg", ignoreCase = true) -> "image/svg+xml"
        path.endsWith(".json", ignoreCase = true) -> "application/json"
        path.endsWith(".ico", ignoreCase = true) -> "image/x-icon"
        path.endsWith(".woff2", ignoreCase = true) -> "font/woff2"
        path.endsWith(".woff", ignoreCase = true) -> "font/woff"
        else -> "application/octet-stream"
    }
}

/**
 * Hardened native Android bridge for DBS TRADE V2.0 PRO Hybrid APK (DBS-SEC-005).
 * - Origin-checked strictly against https://appassets.dbs.local/
 * - Raw JWT & Refresh tokens NEVER exposed to JavaScript; Authorization headers & rotation happen natively in Kotlin.
 * - Backend host strictly pinned to verified HTTPS allowlist (no arbitrary open proxy).
 * - Never stores AI provider API keys or MT5 broker credentials on-device.
 */
class DbsNativeBridge(
    private val context: Context,
    private val webView: WebView,
    private val tokenStore: SecureTokenStore,
    private val scope: CoroutineScope
) {
    private val refreshMutex = Mutex()
    private val httpClient = OkHttpClient.Builder()
        .connectTimeout(20, TimeUnit.SECONDS)
        .readTimeout(105, TimeUnit.SECONDS)
        .writeTimeout(25, TimeUnit.SECONDS)
        .followRedirects(false)
        .followSslRedirects(false)
        .retryOnConnectionFailure(true)
        .build()

    private val allowedProdHosts = setOf(
        "dbs-trade-backend-production.up.railway.app",
        "api.dbs-trade.my.id",
        "dbs-trade.my.id"
    )

    private fun isAllowedBackendUrl(urlStr: String): Boolean {
        val parsed = runCatching { Uri.parse(urlStr.trim()) }.getOrNull() ?: return false
        val scheme = parsed.scheme?.lowercase() ?: return false
        val host = parsed.host?.lowercase() ?: return false
        if (!parsed.userInfo.isNullOrEmpty()) return false
        if (scheme == "https" && host in allowedProdHosts) return true
        if (BuildConfig.DEBUG && scheme == "http" && host in setOf("localhost", "127.0.0.1", "10.0.2.2")) {
            return true
        }
        return false
    }

    private fun safeBaseUrl(): String {
        val current = tokenStore.apiBaseUrl.trim().trimEnd('/')
        return if (isAllowedBackendUrl(current)) {
            current
        } else {
            BuildConfig.DEFAULT_API_BASE_URL.trimEnd('/')
        }
    }

    private fun verifyOriginThen(block: () -> Unit) {
        webView.post {
            val currentUrl = webView.url ?: ""
            if (currentUrl.startsWith(DbsWebAssetInterceptor.ALLOWED_ORIGIN_PREFIX)) {
                block()
            }
        }
    }

    @JavascriptInterface
    fun isNativeAndroid(): Boolean = true

    @JavascriptInterface
    fun hasSession(): Boolean = tokenStore.isLoggedIn()

    @JavascriptInterface
    fun clearTokens() {
        verifyOriginThen { tokenStore.clearSession() }
    }

    @JavascriptInterface
    fun getApiBaseUrl(): String = safeBaseUrl()

    @JavascriptInterface
    fun setApiBaseUrl(url: String): Boolean {
        val clean = url.trim().trimEnd('/')
        if (!isAllowedBackendUrl(clean)) {
            return false
        }
        tokenStore.apiBaseUrl = clean
        return true
    }

    @JavascriptInterface
    fun saveFile(filename: String, mimeType: String, content: String): Boolean {
        val safeName = filename.replace(Regex("[^A-Za-z0-9._-]"), "_").ifBlank { "dbs-trade-export.csv" }
        return try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                val values = ContentValues().apply {
                    put(MediaStore.Downloads.DISPLAY_NAME, safeName)
                    put(MediaStore.Downloads.MIME_TYPE, mimeType)
                    put(MediaStore.Downloads.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS + "/DBS_TRADE")
                }
                val resolver = context.contentResolver
                val uri = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values)
                if (uri != null) {
                    resolver.openOutputStream(uri)?.use { out ->
                        out.write(content.toByteArray(Charsets.UTF_8))
                    }
                    showToast("Tersimpan ke Download/DBS_TRADE/$safeName")
                    return true
                }
            }
            val dir = context.getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS) ?: context.filesDir
            val file = File(dir, safeName)
            file.writeText(content, Charsets.UTF_8)
            showToast("Tersimpan: ${file.name}")
            true
        } catch (e: Exception) {
            showToast("Gagal menyimpan file: ${e.message ?: "error"}")
            false
        }
    }

    @JavascriptInterface
    fun apiRequest(reqId: String, path: String, method: String, body: String) {
        verifyOriginThen {
            scope.launch(Dispatchers.IO) {
                val cleanPath = path.trim()
                if (!cleanPath.startsWith("/") || cleanPath.contains("://") || cleanPath.contains("..")) {
                    deliverResponse(reqId, 400, "", "Invalid API path")
                    return@launch
                }

                val base = safeBaseUrl()
                val fullUrl = "$base$cleanPath"
                val upperMethod = method.uppercase()

                // Inject native refresh_token on logout
                val effectiveBody = if (cleanPath == "/auth/logout") {
                    JSONObject().apply {
                        put("refresh_token", tokenStore.refreshToken ?: JSONObject.NULL)
                    }.toString()
                } else {
                    body
                }

                val skipAuth = cleanPath == "/system/health" || cleanPath == "/auth/login" || cleanPath == "/auth/register"
                var (code, respText, errMsg) = executeSingleCall(fullUrl, upperMethod, effectiveBody, skipAuth)

                // Single-flight native JWT refresh on 401
                if (code == 401 && !skipAuth && !cleanPath.startsWith("/auth/")) {
                    val refreshed = tryNativeRefresh(base)
                    if (refreshed) {
                        val retry = executeSingleCall(fullUrl, upperMethod, effectiveBody, skipAuth = false)
                        code = retry.first
                        respText = retry.second
                        errMsg = retry.third
                    }
                }

                // Intercept /auth/login tokens natively so raw JWT/Refresh tokens NEVER reach JavaScript!
                if (cleanPath == "/auth/login" && code in 200..299 && respText.isNotBlank()) {
                    runCatching {
                        val obj = JSONObject(respText)
                        val at = obj.optString("access_token", "")
                        val rt = obj.optString("refresh_token", "")
                        if (at.isNotBlank() && rt.isNotBlank()) {
                            tokenStore.accessToken = at
                            tokenStore.refreshToken = rt
                            obj.put("access_token", "__NATIVE_MANAGED__")
                            obj.put("refresh_token", "__NATIVE_MANAGED__")
                            respText = obj.toString()
                        }
                    }
                } else if (cleanPath == "/auth/logout") {
                    tokenStore.clearSession()
                }

                deliverResponse(reqId, code, respText, errMsg)
            }
        }
    }

    private suspend fun tryNativeRefresh(base: String): Boolean = refreshMutex.withLock {
        val rt = tokenStore.refreshToken ?: return false
        val payload = JSONObject().put("refresh_token", rt).toString()
        val (code, text, err) = executeSingleCall("$base/auth/refresh", "POST", payload, skipAuth = true)
        if (err.isNotEmpty() || code !in 200..299) {
            if (code == 401) tokenStore.clearSession()
            return false
        }
        return runCatching {
            val obj = JSONObject(text)
            val at = obj.optString("access_token", "")
            val nextRt = obj.optString("refresh_token", "")
            if (at.isNotBlank() && nextRt.isNotBlank()) {
                tokenStore.accessToken = at
                tokenStore.refreshToken = nextRt
                true
            } else {
                false
            }
        }.getOrDefault(false)
    }

    private fun executeSingleCall(
        url: String,
        upperMethod: String,
        body: String,
        skipAuth: Boolean
    ): Triple<Int, String, String> {
        return try {
            val reqBuilder = Request.Builder()
                .url(url)
                .header("Content-Type", "application/json")

            if (!skipAuth) {
                val at = tokenStore.accessToken
                if (!at.isNullOrBlank()) {
                    reqBuilder.header("Authorization", "Bearer $at")
                }
            }

            when (upperMethod) {
                "GET", "HEAD" -> reqBuilder.method(upperMethod, null)
                "DELETE" -> {
                    if (body.isBlank()) {
                        reqBuilder.delete()
                    } else {
                        reqBuilder.delete(body.toRequestBody("application/json; charset=utf-8".toMediaTypeOrNull()))
                    }
                }
                else -> {
                    val payload = if (body.isBlank()) "{}" else body
                    reqBuilder.method(
                        upperMethod,
                        payload.toRequestBody("application/json; charset=utf-8".toMediaTypeOrNull())
                    )
                }
            }

            httpClient.newCall(reqBuilder.build()).execute().use { resp ->
                Triple(resp.code, resp.body?.string() ?: "", "")
            }
        } catch (e: Exception) {
            Triple(0, "", e.message ?: "Network error contacting backend")
        }
    }

    private fun deliverResponse(reqId: String, status: Int, body: String, errorMsg: String) {
        val js = "window.__dbsNativeHttpCallback && window.__dbsNativeHttpCallback(" +
            "${JSONObject.quote(reqId)}, $status, ${JSONObject.quote(body)}, ${JSONObject.quote(errorMsg)});"
        webView.post {
            webView.evaluateJavascript(js, null)
        }
    }

    private fun showToast(msg: String) {
        webView.post {
            Toast.makeText(context, msg, Toast.LENGTH_SHORT).show()
        }
    }
}
