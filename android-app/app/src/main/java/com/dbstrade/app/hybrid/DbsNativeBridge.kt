package com.dbstrade.app.hybrid

import android.content.ContentValues
import android.content.Context
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.provider.MediaStore
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.widget.Toast
import androidx.webkit.JavaScriptReplyProxy
import androidx.webkit.WebMessageCompat
import androidx.webkit.WebViewCompat
import com.dbstrade.app.BuildConfig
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
 * Origin-restricted WebMessageListener bridge for DBS TRADE Hybrid APK (DBS-SEC-005).
 * - Bound strictly to https://appassets.dbs.local via WebViewCompat.addWebMessageListener.
 * - Never exposes raw access/refresh tokens back to JavaScript; injects Bearer token natively.
 * - Enforces HTTPS and BuildConfig.ALLOWED_API_HOSTS allowlist for all outbound HTTP requests.
 */
class DbsNativeBridge(
    private val context: Context,
    private val webView: WebView,
    private val tokenStore: SecureTokenStore,
    private val scope: CoroutineScope
) : WebViewCompat.WebMessageListener {
    private val httpClient = OkHttpClient.Builder()
        .connectTimeout(20, TimeUnit.SECONDS)
        .readTimeout(35, TimeUnit.SECONDS)
        .writeTimeout(20, TimeUnit.SECONDS)
        .retryOnConnectionFailure(true)
        .build()

    private val allowedHosts: Set<String> = BuildConfig.ALLOWED_API_HOSTS
        .split(",")
        .map { it.trim().lowercase() }
        .filter { it.isNotBlank() }
        .toSet()

    private fun isAllowedBackendUrl(rawUrl: String): Boolean {
        val parsed = runCatching { Uri.parse(rawUrl) }.getOrNull() ?: return false
        val scheme = parsed.scheme?.lowercase() ?: return false
        val host = parsed.host?.lowercase() ?: return false
        if (BuildConfig.DEBUG && scheme == "http" && (host == "localhost" || host == "127.0.0.1" || host == "10.0.2.2")) {
            return true
        }
        return scheme == "https" && host in allowedHosts
    }

    override fun onPostMessage(
        view: WebView,
        message: WebMessageCompat,
        sourceOrigin: Uri,
        isMainFrame: Boolean,
        replyProxy: JavaScriptReplyProxy
    ) {
        if (!isMainFrame || sourceOrigin.scheme != "https" || !sourceOrigin.host.equals(DbsWebAssetInterceptor.VIRTUAL_HOST, ignoreCase = true)) {
            return
        }
        val data = message.data ?: return
        val json = runCatching { JSONObject(data) }.getOrNull() ?: return
        when (json.optString("type")) {
            "saveTokens" -> {
                val access = json.optString("accessToken", "")
                val refresh = json.optString("refreshToken", "")
                if (access.isNotBlank()) tokenStore.accessToken = access
                if (refresh.isNotBlank()) tokenStore.refreshToken = refresh
            }
            "clearTokens" -> tokenStore.clearSession()
            "setApiBaseUrl" -> {
                val url = json.optString("url", "")
                if (isAllowedBackendUrl(url)) {
                    tokenStore.apiBaseUrl = url
                }
            }
            "saveFile" -> {
                saveFile(
                    json.optString("filename", "dbs-trade-export.csv"),
                    json.optString("mimeType", "text/plain"),
                    json.optString("content", "")
                )
            }
            "httpRequest" -> {
                val reqId = json.optString("reqId", "")
                val url = json.optString("url", "")
                val method = json.optString("method", "GET")
                val headersObj = json.optJSONObject("headers")
                val body = json.optString("body", "")
                executeNativeHttp(reqId, url, method, headersObj, body, replyProxy)
            }
        }
    }

    private fun saveFile(filename: String, mimeType: String, content: String): Boolean {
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

    private fun executeNativeHttp(
        reqId: String,
        url: String,
        method: String,
        headersObj: JSONObject?,
        body: String,
        replyProxy: JavaScriptReplyProxy
    ) {
        scope.launch(Dispatchers.IO) {
            if (!isAllowedBackendUrl(url)) {
                deliverResponse(replyProxy, reqId, 0, "", "Blocked disallowed backend host or non-HTTPS URL.")
                return@launch
            }

            try {
                val upperMethod = method.uppercase()
                val reqBuilder = Request.Builder().url(url)

                if (headersObj != null) {
                    val keys = headersObj.keys()
                    while (keys.hasNext()) {
                        val k = keys.next()
                        if (k.equals("Authorization", ignoreCase = true)) continue
                        val v = headersObj.optString(k, "")
                        if (k.isNotBlank() && v.isNotBlank()) {
                            reqBuilder.header(k, v)
                        }
                    }
                }
                // Inject Authorization Bearer token natively from Keystore-backed store
                val tok = tokenStore.accessToken
                if (!tok.isNullOrBlank()) {
                    reqBuilder.header("Authorization", "Bearer $tok")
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
                    deliverResponse(replyProxy, reqId, resp.code, respText, "")
                }
            } catch (e: Exception) {
                deliverResponse(replyProxy, reqId, 0, "", e.message ?: "Network error contacting backend")
            }
        }
    }

    private fun deliverResponse(
        replyProxy: JavaScriptReplyProxy,
        reqId: String,
        status: Int,
        body: String,
        errorMsg: String
    ) {
        val payload = JSONObject().apply {
            put("type", "httpResponse")
            put("reqId", reqId)
            put("status", status)
            put("body", body)
            put("error", errorMsg)
        }.toString()
        webView.post {
            runCatching { replyProxy.postMessage(payload) }
        }
    }

    private fun showToast(msg: String) {
        webView.post {
            Toast.makeText(context, msg, Toast.LENGTH_SHORT).show()
        }
    }
}
