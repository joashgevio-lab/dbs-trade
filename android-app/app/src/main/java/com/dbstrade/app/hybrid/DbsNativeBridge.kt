package com.dbstrade.app.hybrid

import android.content.ContentValues
import android.content.Context
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.os.Looper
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
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayInputStream
import java.io.File
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean

object DbsWebAssetInterceptor {
    const val VIRTUAL_HOST = "appassets.dbs.local"
    const val ALLOWED_ORIGIN_PREFIX = "https://$VIRTUAL_HOST/"
    const val START_URL = "https://$VIRTUAL_HOST/index.html"
    private const val WEBVIEW_CSP =
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; " +
            "font-src 'self' https://fonts.gstatic.com data:; img-src 'self' data: https:; " +
            "connect-src 'self' https://dbs-trade-backend-production.up.railway.app wss://dbs-trade-backend-production.up.railway.app " +
            "https://api.dbs-trade.my.id wss://api.dbs-trade.my.id; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"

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
            val headers = mutableMapOf(
                "Cache-Control" to "no-store, no-cache, must-revalidate",
                "Pragma" to "no-cache",
                "X-Content-Type-Options" to "nosniff"
            )
            if (mime == "text/html") {
                headers["Content-Security-Policy"] = WEBVIEW_CSP
            }
            WebResourceResponse(
                mime,
                encoding,
                200,
                "OK",
                headers,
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
                            "Pragma" to "no-cache",
                            "X-Content-Type-Options" to "nosniff",
                            "Content-Security-Policy" to WEBVIEW_CSP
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

    private val allowedSaveExtensions = setOf(".csv", ".json", ".txt")
    private val allowedSaveMimes = setOf("text/csv", "application/json", "text/plain")
    private val maxSaveFileBytes = 10 * 1024 * 1024 // 10 MB

    private fun verifyOriginSync(): Boolean {
        if (Looper.myLooper() == Looper.getMainLooper()) {
            return (webView.url ?: "").startsWith(DbsWebAssetInterceptor.ALLOWED_ORIGIN_PREFIX)
        }
        val ok = AtomicBoolean(false)
        val latch = CountDownLatch(1)
        webView.post {
            ok.set((webView.url ?: "").startsWith(DbsWebAssetInterceptor.ALLOWED_ORIGIN_PREFIX))
            latch.countDown()
        }
        latch.await(1500, TimeUnit.MILLISECONDS)
        return ok.get()
    }

    private fun canonicalEndpointPath(rawPath: String): String {
        val parsed = runCatching { Uri.parse("https://placeholder$rawPath") }.getOrNull()
        val p = (parsed?.path ?: rawPath.substringBefore('?').substringBefore('#'))
            .replace(Regex("/{2,}"), "/")
            .trimEnd('/')
        return if (p.isEmpty()) "/" else p
    }

    private fun redactJsonTokens(value: Any?): Any? = when (value) {
        is JSONObject -> {
            val keys = value.keys()
            val keyList = mutableListOf<String>()
            while (keys.hasNext()) keyList.add(keys.next())
            for (k in keyList) {
                if (k.equals("access_token", ignoreCase = true) || k.equals("refresh_token", ignoreCase = true)) {
                    value.put(k, "__NATIVE_MANAGED__")
                } else {
                    redactJsonTokens(value.opt(k))
                }
            }
            value
        }
        is JSONArray -> {
            for (i in 0 until value.length()) {
                redactJsonTokens(value.opt(i))
            }
            value
        }
        else -> value
    }

    private fun redactResponseTokens(raw: String): String {
        val trimmed = raw.trim()
        if (trimmed.isEmpty()) return raw
        if (!trimmed.contains("access_token", ignoreCase = true) && !trimmed.contains("refresh_token", ignoreCase = true)) {
            return raw
        }
        return runCatching {
            when {
                trimmed.startsWith("{") -> redactJsonTokens(JSONObject(trimmed)).toString()
                trimmed.startsWith("[") -> redactJsonTokens(JSONArray(trimmed)).toString()
                else -> raw
            }
        }.getOrDefault(raw)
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
        // SEC-019: Require trusted WebView origin and clear session tokens when switching backend host
        if (!verifyOriginSync()) {
            return false
        }
        val clean = url.trim().trimEnd('/')
        if (!isAllowedBackendUrl(clean)) {
            return false
        }
        val previous = safeBaseUrl()
        tokenStore.apiBaseUrl = clean
        if (!previous.equals(clean, ignoreCase = true)) {
            tokenStore.clearSession()
        }
        return true
    }

    @JavascriptInterface
    fun saveFile(filename: String, mimeType: String, content: String): Boolean {
        // SEC-019: Enforce origin check, extension/MIME allowlist, and 10 MB size cap
        if (!verifyOriginSync()) {
            return false
        }
        val payloadBytes = content.toByteArray(Charsets.UTF_8)
        if (payloadBytes.size > maxSaveFileBytes) {
            showToast("File terlalu besar (maks. 10 MB).")
            return false
        }
        val rawSafe = filename.replace(Regex("[^A-Za-z0-9._-]"), "_").trimStart('.').ifBlank { "dbs-trade-export.csv" }
        val extValid = allowedSaveExtensions.any { rawSafe.lowercase().endsWith(it) }
        val safeName = if (extValid) rawSafe else "$rawSafe.txt"
        val cleanMime = mimeType.substringBefore(';').trim().lowercase()
        val safeMime = if (cleanMime in allowedSaveMimes) cleanMime else "text/plain"
        return try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                val values = ContentValues().apply {
                    put(MediaStore.Downloads.DISPLAY_NAME, safeName)
                    put(MediaStore.Downloads.MIME_TYPE, safeMime)
                    put(MediaStore.Downloads.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS + "/DBS_TRADE")
                }
                val resolver = context.contentResolver
                val uri = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values)
                if (uri != null) {
                    resolver.openOutputStream(uri)?.use { out ->
                        out.write(payloadBytes)
                    }
                    showToast("Tersimpan ke Download/DBS_TRADE/$safeName")
                    return true
                }
            }
            val dir = context.getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS) ?: context.filesDir
            val file = File(dir, safeName)
            file.writeBytes(payloadBytes)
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
                if (!cleanPath.startsWith("/") || cleanPath.contains("://") || cleanPath.contains("..") || cleanPath.contains("\\")) {
                    deliverResponse(reqId, 400, "", "Invalid API path")
                    return@launch
                }

                // SEC-007: Canonicalize path before matching auth routes; block direct /auth/refresh from JS
                val canonicalPath = canonicalEndpointPath(cleanPath)
                if (canonicalPath.equals("/auth/refresh", ignoreCase = true)) {
                    deliverResponse(reqId, 403, "", "Direct /auth/refresh is managed natively")
                    return@launch
                }
                val isLogin = canonicalPath.equals("/auth/login", ignoreCase = true)
                val isLogout = canonicalPath.equals("/auth/logout", ignoreCase = true)
                val isRegister = canonicalPath.equals("/auth/register", ignoreCase = true)
                val isHealth = canonicalPath.equals("/system/health", ignoreCase = true)

                val base = safeBaseUrl()
                val fullUrl = "$base$cleanPath"
                val upperMethod = method.uppercase()

                // Inject native refresh_token on logout
                val effectiveBody = if (isLogout) {
                    JSONObject().apply {
                        put("refresh_token", tokenStore.refreshToken ?: JSONObject.NULL)
                    }.toString()
                } else {
                    body
                }

                val skipAuth = isHealth || isLogin || isRegister
                val usedAccessToken = if (skipAuth) null else tokenStore.accessToken
                var (code, respText, errMsg) = executeSingleCall(fullUrl, upperMethod, effectiveBody, skipAuth)

                // BUG-006 + BUG-007: Single-flight deduplicated native JWT refresh on 401 (including /auth/ws-ticket & /auth/logout!)
                if (code == 401 && !skipAuth) {
                    val refreshed = tryNativeRefresh(base, usedAccessToken)
                    if (refreshed) {
                        val retryBody = if (isLogout) {
                            JSONObject().apply {
                                put("refresh_token", tokenStore.refreshToken ?: JSONObject.NULL)
                            }.toString()
                        } else {
                            effectiveBody
                        }
                        val retry = executeSingleCall(fullUrl, upperMethod, retryBody, skipAuth = false)
                        code = retry.first
                        respText = retry.second
                        errMsg = retry.third
                    }
                }

                // SEC-007: Intercept /auth/login tokens natively & recursively redact tokens from ALL responses
                if (isLogin && code in 200..299 && respText.isNotBlank()) {
                    runCatching {
                        val obj = JSONObject(respText)
                        val at = obj.optString("access_token", "")
                        val rt = obj.optString("refresh_token", "")
                        if (at.isNotBlank() && rt.isNotBlank()) {
                            tokenStore.accessToken = at
                            tokenStore.refreshToken = rt
                        }
                    }
                } else if (isLogout) {
                    tokenStore.clearSession()
                }

                val sanitizedResp = redactResponseTokens(respText)
                deliverResponse(reqId, code, sanitizedResp, errMsg)
            }
        }
    }

    private suspend fun tryNativeRefresh(base: String, usedAccessToken: String?): Boolean = refreshMutex.withLock {
        // BUG-007: If another concurrent coroutine already rotated tokens, reuse fresh accessToken without calling /auth/refresh again!
        val currentAt = tokenStore.accessToken
        if (!currentAt.isNullOrBlank() && currentAt != usedAccessToken) {
            return true
        }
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
