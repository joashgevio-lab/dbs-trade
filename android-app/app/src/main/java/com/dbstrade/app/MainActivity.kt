package com.dbstrade.app

import android.annotation.SuppressLint
import android.content.Intent
import android.graphics.Color
import android.os.Bundle
import android.view.View
import android.view.ViewGroup
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.FrameLayout
import androidx.activity.ComponentActivity
import androidx.activity.OnBackPressedCallback
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import com.dbstrade.app.core.security.SecureTokenStore
import com.dbstrade.app.hybrid.DbsNativeBridge
import com.dbstrade.app.hybrid.DbsWebAssetInterceptor
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel

/**
 * DBS TRADE V2.0.1 PRO — Hardened Institutional Hybrid Android Host.
 * - Serves verified V2.0 Responsive Web Control Center strictly from https://appassets.dbs.local/
 * - Native-only JWT custody in Android Keystore + allowlisted OkHttp transport (DBS-SEC-005 / DBS-SEC-016)
 * - Respects Android 15 edge-to-edge system bar insets so status bar never overlaps the header.
 */
class MainActivity : ComponentActivity() {

    private lateinit var webView: WebView
    private val activityScope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        val obsidianBg = Color.parseColor("#050911")
        @Suppress("DEPRECATION")
        window.statusBarColor = obsidianBg
        @Suppress("DEPRECATION")
        window.navigationBarColor = obsidianBg
        window.decorView.setBackgroundColor(obsidianBg)

        val tokenStore = SecureTokenStore(applicationContext)

        val rootContainer = FrameLayout(this).apply {
            setBackgroundColor(obsidianBg)
            layoutParams = ViewGroup.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.MATCH_PARENT
            )
        }

        // Apply safe-area padding for status bar, navigation bar, and display cutout (Android 15 tablet/phone fix)
        ViewCompat.setOnApplyWindowInsetsListener(rootContainer) { view, insets ->
            val bars = insets.getInsets(
                WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout()
            )
            view.setPadding(bars.left, bars.top, bars.right, bars.bottom)
            insets
        }

        webView = WebView(this).apply {
            setBackgroundColor(obsidianBg)
            setLayerType(View.LAYER_TYPE_HARDWARE, null)
            overScrollMode = View.OVER_SCROLL_NEVER
            layoutParams = FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT,
                FrameLayout.LayoutParams.MATCH_PARENT
            )

            settings.apply {
                javaScriptEnabled = true
                domStorageEnabled = true
                useWideViewPort = true
                loadWithOverviewMode = true
                setSupportZoom(false)
                builtInZoomControls = false
                displayZoomControls = false
                allowFileAccess = false
                allowContentAccess = false
                mixedContentMode = WebSettings.MIXED_CONTENT_NEVER_ALLOW
                mediaPlaybackRequiresUserGesture = false
                cacheMode = WebSettings.LOAD_NO_CACHE
            }
            // Clear stale WebView HTTP cache across APK upgrades (all web assets are bundled locally)
            clearCache(true)

            addJavascriptInterface(
                DbsNativeBridge(applicationContext, this, tokenStore, activityScope),
                "DbsNativeBridge"
            )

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
                    val uri = request?.url ?: return true
                    // Strictly lock WebView navigation to virtual local HTTPS origin only (DBS-SEC-005)
                    if (uri.scheme.equals("https", ignoreCase = true) &&
                        uri.host.equals(DbsWebAssetInterceptor.VIRTUAL_HOST, ignoreCase = true)
                    ) {
                        return false
                    }
                    if (uri.scheme.equals("https", ignoreCase = true)) {
                        runCatching {
                            startActivity(Intent(Intent.ACTION_VIEW, uri))
                        }
                    }
                    return true
                }
            }
        }

        rootContainer.addView(webView)
        setContentView(rootContainer)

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
            webView.removeJavascriptInterface("DbsNativeBridge")
            webView.destroy()
        }
        super.onDestroy()
    }
}
