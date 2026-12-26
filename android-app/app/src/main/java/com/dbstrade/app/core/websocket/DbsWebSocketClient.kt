package com.dbstrade.app.core.websocket

import com.dbstrade.app.core.network.NetworkClient
import com.dbstrade.app.core.security.SecureTokenStore
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asSharedFlow
import kotlinx.coroutines.flow.asStateFlow
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener

class DbsWebSocketClient(private val tokenStore: SecureTokenStore) {

    private var socket: WebSocket? = null
    private val _connected = MutableStateFlow(false)
    val connected = _connected.asStateFlow()

    private val _events = MutableSharedFlow<String>(extraBufferCapacity = 64)
    val events = _events.asSharedFlow()

    fun connect() {
        val token = tokenStore.accessToken ?: return
        val wsUrl = tokenStore.apiBaseUrl
            .replace("https://", "wss://")
            .replace("http://", "ws://")
            .trimEnd('/') + "/ws?token=$token"

        val client = NetworkClient.buildOkHttp(tokenStore)
        val req = Request.Builder().url(wsUrl).build()
        socket?.close(1000, "Reconnecting")
        socket = client.newWebSocket(req, object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: Response) {
                _connected.value = true
            }

            override fun onMessage(webSocket: WebSocket, text: String) {
                _events.tryEmit(text)
            }

            override fun onClosed(webSocket: WebSocket, code: Int, reason: String) {
                _connected.value = false
            }

            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                _connected.value = false
            }
        })
    }

    fun disconnect() {
        socket?.close(1000, "User disconnect")
        socket = null
        _connected.value = false
    }
}
