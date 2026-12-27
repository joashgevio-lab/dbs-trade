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
import com.dbstrade.app.core.security.SecureTokenStore
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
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
    const val START_URL = "https://$VIRTUAL_HOST/index.html"

    fun intercept(context: Context, uri: Uri): WebResourceResponse? {
        if (!uri.host.equals(VIRTUAL_HOST, ignoreCase = true)) {
            return null
        }
        val rawPath = (uri.path ?: "").trimStart('/')
        val cleanPath = if (rawPath.isBlank()) "index.html" else rawPath

        // Prevent path traversal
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
                    "Cache-Control" to "no-cache",
                    "X-Content-Type-Options" to "nosniff"
                ),
                stream
            )
        } catch (_: Exception) {
            // SPA fallback only for extension-less routes
            if (!cleanPath.contains(".")) {
                try {
                    return WebResourceResponse(
                        "text/html",
                        "UTF-8",
                        200,
                        "OK",
                        mapOf("Cache-Control" to "no-cache"),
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
 * Secure native Android bridge for DBS TRADE V2.0 PRO Hybrid APK.
 * - Executes HTTPS backend calls via OkHttp (avoids WebView CORS blocks while enforcing TLS).
 * - Persists JWT/Refresh tokens in Android Keystore-backed EncryptedSharedPreferences.
 * - Never stores AI provider API keys or MT5 broker credentials on-device.
 */
class DbsNativeBridge(
    private val context: Context,
    private val webView: WebView,
    private val tokenStore: SecureTokenStore,
    private val scope: CoroutineScope
) {
    private val httpClient = OkHttpClient.Builder()
        .connectTimeout(20, TimeUnit.SECONDS)
        .readTimeout(35, TimeUnit.SECONDS)
        .writeTimeout(20, TimeUnit.SECONDS)
        .retryOnConnectionFailure(true)
        .build()

    @JavascriptInterface
    fun isNativeAndroid(): Boolean = true

    @JavascriptInterface
    fun getAccessToken(): String? = tokenStore.accessToken

    @JavascriptInterface
    fun getRefreshToken(): String? = tokenStore.refreshToken

    @JavascriptInterface
    fun saveTokens(access: String, refresh: String) {
        tokenStore.accessToken = access
        tokenStore.refreshToken = refresh
    }

    @JavascriptInterface
    fun clearTokens() {
        tokenStore.clearSession()
    }

    @JavascriptInterface
    fun getApiBaseUrl(): String = tokenStore.apiBaseUrl

    @JavascriptInterface
    fun setApiBaseUrl(url: String) {
        tokenStore.apiBaseUrl = url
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
    fun httpRequest(
        reqId: String,
        url: String,
        method: String,
        headersJson: String,
        body: String
    ) {
        scope.launch(Dispatchers.IO) {
            val parsed = runCatching { Uri.parse(url) }.getOrNull()
            val scheme = parsed?.scheme?.lowercase() ?: ""
            val host = parsed?.host?.lowercase() ?: ""
            val allowedHttpLocal = scheme == "http" && (host == "localhost" || host == "127.0.0.1" || host == "10.0.2.2")
            if (scheme != "https" && !allowedHttpLocal) {
                deliverResponse(reqId, 0, "", "Only HTTPS backend URLs are permitted (or localhost for local testing).")
                return@launch
            }

            try {
                val upperMethod = method.uppercase()
                val reqBuilder = Request.Builder().url(url)

                val headersObj = runCatching { JSONObject(headersJson) }.getOrNull()
                if (headersObj != null) {
                    val keys = headersObj.keys()
                    while (keys.hasNext()) {
                        val k = keys.next()
                        val v = headersObj.optString(k, "")
                        if (k.isNotBlank() && v.isNotBlank()) {
                            reqBuilder.header(k, v)
                        }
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
                    val respText = resp.body?.string() ?: ""
                    deliverResponse(reqId, resp.code, respText, "")
                }
            } catch (e: Exception) {
                deliverResponse(reqId, 0, "", e.message ?: "Network error contacting backend")
            }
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
