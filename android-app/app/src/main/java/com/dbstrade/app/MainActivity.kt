package com.dbstrade.app

import android.annotation.SuppressLint
import android.content.Intent
import android.graphics.Color
import android.os.Bundle
import android.view.View
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.activity.ComponentActivity
import androidx.activity.OnBackPressedCallback
import androidx.webkit.WebViewCompat
import androidx.webkit.WebViewFeature
import com.dbstrade.app.core.security.SecureTokenStore
import com.dbstrade.app.hybrid.DbsNativeBridge
import com.dbstrade.app.hybrid.DbsWebAssetInterceptor
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel

/**
 * DBS TRADE V2.0 PRO — Institutional Hybrid Android Host.
 * Serves the verified V2.0 Responsive Web Control Center locally from APK assets
 * over virtual HTTPS (appassets.dbs.local) with native OkHttp transport and
 * Android Keystore EncryptedSharedPreferences session storage.
 */
class MainActivity : ComponentActivity() {

    private lateinit var webView: WebView
    private val activityScope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        val deepNavy = Color.parseColor("#070D17")
        @Suppress("DEPRECATION")
        window.statusBarColor = deepNavy
        @Suppress("DEPRECATION")
        window.navigationBarColor = deepNavy
        window.decorView.setBackgroundColor(deepNavy)

        val tokenStore = SecureTokenStore(applicationContext)

        webView = WebView(this).apply {
            setBackgroundColor(deepNavy)
            setLayerType(View.LAYER_TYPE_HARDWARE, null)
            overScrollMode = View.OVER_SCROLL_NEVER

            settings.apply {
                javaScriptEnabled = true
                domStorageEnabled = true
                databaseEnabled = true
                useWideViewPort = true
                loadWithOverviewMode = true
                setSupportZoom(false)
                builtInZoomControls = false
                displayZoomControls = false
                allowFileAccess = false
                allowContentAccess = false
                mixedContentMode = WebSettings.MIXED_CONTENT_NEVER_ALLOW
                mediaPlaybackRequiresUserGesture = false
                cacheMode = WebSettings.LOAD_DEFAULT
            }

            // DBS-SEC-005: Bind native bridge strictly to https://appassets.dbs.local via WebMessageListener
            if (WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER)) {
                WebViewCompat.addWebMessageListener(
                    this,
                    "dbsNative",
                    setOf("https://${DbsWebAssetInterceptor.VIRTUAL_HOST}"),
                    DbsNativeBridge(applicationContext, this, tokenStore, activityScope)
                )
            }

            webChromeClient = WebChromeClient()
            webViewClient = object : WebViewClient() {
                override fun shouldInterceptRequest(
                    view: WebView?,
                    request: WebResourceRequest?
                ): WebResourceResponse? {
                    val uri = request?.url ?: return null
                    return DbsWebAssetInterceptor.intercept(applicationContext, uri)
                }

                override fun shouldOverrideUrlLoading(
                    view: WebView?,
                    request: WebResourceRequest?
                ): Boolean {
                    val uri = request?.url ?: return false
                    if (uri.host.equals(DbsWebAssetInterceptor.VIRTUAL_HOST, ignoreCase = true)) {
                        return false
                    }
                    if (uri.scheme == "https" || uri.scheme == "http") {
                        runCatching {
                            startActivity(Intent(Intent.ACTION_VIEW, uri))
                        }
                        return true
                    }
                    return true
                }
            }
        }

        setContentView(webView)

        onBackPressedDispatcher.addCallback(
            this,
            object : OnBackPressedCallback(true) {
                override fun handleOnBackPressed() {
                    if (webView.canGoBack()) {
                        webView.goBack()
                    } else {
                        isEnabled = false
                        onBackPressedDispatcher.onBackPressed()
                    }
                }
            }
        )

        if (savedInstanceState != null) {
            webView.restoreState(savedInstanceState)
        } else {
            webView.loadUrl(DbsWebAssetInterceptor.START_URL)
        }
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        if (::webView.isInitialized) {
            webView.saveState(outState)
        }
    }

    override fun onDestroy() {
        activityScope.cancel()
        if (::webView.isInitialized) {
            if (WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER)) {
                WebViewCompat.removeWebMessageListener(webView, "dbsNative")
            }
            webView.destroy()
        }
        super.onDestroy()
    }
}
