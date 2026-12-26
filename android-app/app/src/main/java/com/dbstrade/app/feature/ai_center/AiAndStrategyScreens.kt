package com.dbstrade.app.feature.ai_center

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import com.dbstrade.app.core.ui.*
import com.dbstrade.app.core.ui.theme.*
import com.dbstrade.app.feature.AppUiState

@Composable
fun AiCenterScreen(
    uiState: AppUiState,
    onSaveCredential: (String, String, String, String?) -> Unit
) {
    var selectedProvider by remember { mutableStateOf("openai") }
    var label by remember { mutableStateOf("BYOK Key Utama") }
    var apiKey by remember { mutableStateOf("") }
    var customBaseUrl by remember { mutableStateOf("") }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)
    ) {
        DbsCard(title = "AI Token Optimizer & Cost Control") {
            MetricRow("Provider / Model Aktif", "${uiState.dashboard.ai.provider ?: "Belum dipilih"} / ${uiState.dashboard.ai.model ?: "—"}")
            MetricRow("Total Request (30d)", "${uiState.aiUsage.totalRequests} (Cache hit: ${uiState.aiUsage.cacheHits})")
            MetricRow("Total Token", "${uiState.aiUsage.totalTokens}")
            MetricRow("Estimasi Biaya Harian", "$%.5f".format(uiState.aiCost.dailyEstimatedCostUsd))
            MetricRow("Estimasi Biaya Bulanan", "$%.4f / $%.2f".format(uiState.aiCost.monthlyEstimatedCostUsd, uiState.aiCost.monthlyBudgetUsd))
            MetricRow("Hard Stop Budget", if (uiState.aiCost.hardStopTriggered) "TERPICU (WAIT)" else "AMAN", if (uiState.aiCost.hardStopTriggered) DbsRedDanger else DbsEmeraldAccent)
            Text(
                "AI hanya dipanggil setelah scanner lokal menemukan setup valid dan lock IDLE. Kegagalan AI/budget habis selalu menghasilkan WAIT / NO TRADE.",
                color = DbsTextSecondary,
                style = MaterialTheme.typography.bodySmall
            )
        }

        DbsCard(title = "Tambah Kredensial BYOK (Terenkripsi di Backend)") {
            val providers = listOf("openai", "gemini", "anthropic", "deepseek", "openrouter", "custom")
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp), modifier = Modifier.fillMaxWidth()) {
                providers.take(3).forEach { slug ->
                    FilterChip(
                        selected = selectedProvider == slug,
                        onClick = { selectedProvider = slug },
                        label = { Text(slug.uppercase()) }
                    )
                }
            }
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp), modifier = Modifier.fillMaxWidth()) {
                providers.drop(3).forEach { slug ->
                    FilterChip(
                        selected = selectedProvider == slug,
                        onClick = { selectedProvider = slug },
                        label = { Text(slug.uppercase()) }
                    )
                }
            }
            OutlinedTextField(value = label, onValueChange = { label = it }, label = { Text("Label Kredensial") }, modifier = Modifier.fillMaxWidth())
            OutlinedTextField(
                value = apiKey,
                onValueChange = { apiKey = it },
                label = { Text("API Key BYOK (tidak ditampilkan ulang)") },
                visualTransformation = PasswordVisualTransformation(),
                modifier = Modifier.fillMaxWidth()
            )
            if (selectedProvider == "custom") {
                OutlinedTextField(value = customBaseUrl, onValueChange = { customBaseUrl = it }, label = { Text("Custom OpenAI-Compatible Base URL") }, modifier = Modifier.fillMaxWidth())
            }
            Button(
                onClick = {
                    onSaveCredential(selectedProvider, label, apiKey, customBaseUrl.ifBlank { null })
                    apiKey = ""
                },
                enabled = apiKey.length >= 8,
                modifier = Modifier.fillMaxWidth()
            ) { Text("Simpan BYOK API Key") }
        }

        DbsCard(title = "Kredensial Tersimpan (Masked)") {
            if (uiState.aiCredentials.isEmpty()) {
                Text("Belum ada kredensial BYOK tersimpan.", color = DbsTextSecondary)
            } else {
                uiState.aiCredentials.forEach { c ->
                    MetricRow("${c.providerName} (${c.label})", "${c.keyMaskedDisplay} • ${c.lastTestStatus ?: "UNTESTED"}")
                }
            }
        }
    }
}

@Composable
fun StrategiesScreen() {
    val modules = remember {
        mutableStateMapOf(
            "Market Structure (BOS/CHoCH/MSS)" to true,
            "Liquidity Sweep (BSL/SSL/EQH/EQL)" to true,
            "CISD (Change in State of Delivery)" to true,
            "Fair Value Gap (FVG) & Displacement" to true,
            "Order Block (OB)" to true,
            "Premium / Discount Dealing Range" to true,
            "Multi-Timeframe Alignment" to true,
            "Optional EMA / RSI / ADX Filter" to false
        )
    }
    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)
    ) {
        DbsCard(title = "Strategy Builder — SMC / ICT / CISD / FVG") {
            StatusPill("NON-REPAINTING (CLOSED CANDLES ONLY)", DbsEmeraldAccent)
            modules.forEach { (name, enabled) ->
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = androidx.compose.ui.Alignment.CenterVertically
                ) {
                    Text(name, style = MaterialTheme.typography.bodyMedium, modifier = Modifier.weight(1f))
                    Switch(checked = enabled, onCheckedChange = { modules[name] = it })
                }
            }
        }
    }
}

@Composable
fun BacktestingScreen(uiState: AppUiState) {
    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)
    ) {
        DbsCard(title = "Backtesting Multi-Mode (Zero Lookahead)") {
            MetricRow("Instrumen", uiState.dashboard.activeSymbol)
            MetricRow("Mode Tersedia", "SCALPING • INTRADAY • SWING")
            Text(
                "Simulasi memperhitungkan spread, komisi, swap, slippage, delay eksekusi, pending limit fill, expiry, dan Single Active Trade Cycle. Jalankan endpoint POST /api/v1/strategies/{id}/backtest dengan dataset candle historis untuk laporan metrik lengkap.",
                color = DbsTextSecondary,
                style = MaterialTheme.typography.bodySmall
            )
            Text(
                "Catatan: Performa historis tidak menjamin hasil masa depan. Wajib Demo Forward Test sebelum mengaktifkan Live Trading.",
                color = DbsAmberWarn,
                style = MaterialTheme.typography.bodySmall
            )
        }
    }
}
