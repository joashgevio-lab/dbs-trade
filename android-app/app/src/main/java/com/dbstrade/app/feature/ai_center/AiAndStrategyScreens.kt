package com.dbstrade.app.feature.ai_center

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import com.dbstrade.app.core.ui.*
import com.dbstrade.app.core.ui.theme.*
import com.dbstrade.app.feature.AppUiState

@Composable
fun AiCenterScreen(
    uiState: AppUiState,
    onSaveCredential: (String, String, String, String?) -> Unit,
    onTestConnection: (String) -> Unit,
    onRefreshModels: (String, String?) -> Unit,
    onActivateModel: (String, String?, String, Double, Int) -> Unit
) {
    var selectedProvider by remember { mutableStateOf(uiState.aiActiveConfig.providerSlug ?: "openai") }
    var label by remember { mutableStateOf("BYOK Key Utama") }
    var apiKey by remember { mutableStateOf("") }
    var customBaseUrl by remember { mutableStateOf("") }
    var customModelId by remember { mutableStateOf(uiState.aiActiveConfig.modelId ?: "") }
    var monthlyBudget by remember(uiState.aiActiveConfig.monthlyBudgetUsd) {
        mutableStateOf(uiState.aiActiveConfig.monthlyBudgetUsd.toString())
    }
    var dailyLimit by remember(uiState.aiActiveConfig.dailyRequestLimit) {
        mutableStateOf(uiState.aiActiveConfig.dailyRequestLimit.toString())
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)
    ) {
        if (uiState.infoBanner != null) {
            DbsCard(borderColor = DbsEmeraldAccent) {
                Text(uiState.infoBanner, color = DbsEmeraldAccent, style = MaterialTheme.typography.bodySmall)
            }
        }
        if (uiState.errorBanner != null) {
            DbsCard(borderColor = DbsRedDanger) {
                Text(uiState.errorBanner, color = DbsRedDanger, style = MaterialTheme.typography.bodySmall)
            }
        }

        DbsCard(title = "AI Token Optimizer & Cost Control") {
            MetricRow(
                "Provider / Model Aktif",
                "${uiState.aiActiveConfig.providerSlug?.uppercase() ?: "Belum dipilih"} / ${uiState.aiActiveConfig.modelId ?: "—"}",
                if (uiState.aiActiveConfig.modelId != null) DbsEmeraldAccent else DbsAmberWarn
            )
            MetricRow("Total Request (30d)", "${uiState.aiUsage.totalRequests} (Cache hit: ${uiState.aiUsage.cacheHits})")
            MetricRow("Total Token", "${uiState.aiUsage.totalTokens}")
            MetricRow("Estimasi Biaya Harian", "$%.5f".format(uiState.aiCost.dailyEstimatedCostUsd))
            MetricRow("Estimasi Biaya Bulanan", "$%.4f / $%.2f".format(uiState.aiCost.monthlyEstimatedCostUsd, uiState.aiCost.monthlyBudgetUsd))
            MetricRow(
                "Hard Stop Budget",
                if (uiState.aiCost.hardStopTriggered) "TERPICU (WAIT)" else "AMAN",
                if (uiState.aiCost.hardStopTriggered) DbsRedDanger else DbsEmeraldAccent
            )
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
                OutlinedTextField(
                    value = monthlyBudget,
                    onValueChange = { monthlyBudget = it },
                    label = { Text("Budget/Bln ($)") },
                    singleLine = true,
                    modifier = Modifier.weight(1f)
                )
                OutlinedTextField(
                    value = dailyLimit,
                    onValueChange = { dailyLimit = it },
                    label = { Text("Maks Req/Hari") },
                    singleLine = true,
                    modifier = Modifier.weight(1f)
                )
            }
        }

        DbsCard(title = "1. Tambah Kredensial BYOK (Terenkripsi di Backend)") {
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
                enabled = apiKey.length >= 8 && !uiState.isLoading,
                modifier = Modifier.fillMaxWidth()
            ) { Text("Simpan BYOK API Key") }
        }

        DbsCard(title = "2. Kredensial Tersimpan — Test & Refresh Model Catalog") {
            if (uiState.aiCredentials.isEmpty()) {
                Text("Belum ada kredensial BYOK tersimpan.", color = DbsTextSecondary)
            } else {
                uiState.aiCredentials.forEach { c ->
                    Column(verticalArrangement = Arrangement.spacedBy(6.dp), modifier = Modifier.fillMaxWidth()) {
                        MetricRow(
                            "${c.providerName} (${c.label})",
                            "${c.keyMaskedDisplay} • ${c.lastTestStatus ?: "UNTESTED"}",
                            if (c.isValid) DbsEmeraldAccent else DbsAmberWarn
                        )
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
                            OutlinedButton(
                                onClick = { onTestConnection(c.id) },
                                enabled = !uiState.isLoading,
                                modifier = Modifier.weight(1f)
                            ) { Text("Test Connection") }
                            Button(
                                onClick = {
                                    selectedProvider = c.providerSlug
                                    onRefreshModels(c.providerSlug, c.id)
                                },
                                enabled = !uiState.isLoading,
                                modifier = Modifier.weight(1f)
                            ) { Text("Refresh Models") }
                        }
                        HorizontalDivider(color = DbsNavyBorder)
                    }
                }
            }
        }

        DbsCard(title = "3. Pilih Model Aktif (Katalog Dinamis)") {
            val matchingCred = uiState.aiCredentials.firstOrNull { it.providerSlug == selectedProvider }
                ?: uiState.aiCredentials.firstOrNull()
            val providerModels = uiState.aiModels.filter { it.providerSlug == selectedProvider }

            // Allow manual model ID entry as well (useful for Custom OpenAI-compatible or newly released models)
            OutlinedTextField(
                value = customModelId,
                onValueChange = { customModelId = it },
                label = { Text("Model ID manual untuk ${selectedProvider.uppercase()}") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth()
            )
            Button(
                onClick = {
                    onActivateModel(
                        selectedProvider,
                        matchingCred?.id,
                        customModelId.trim(),
                        monthlyBudget.toDoubleOrNull() ?: 10.0,
                        dailyLimit.toIntOrNull() ?: 100
                    )
                },
                enabled = customModelId.isNotBlank() && matchingCred != null && !uiState.isLoading,
                modifier = Modifier.fillMaxWidth()
            ) { Text("Aktifkan Model Ini (${selectedProvider.uppercase()})") }

            Spacer(Modifier.height(4.dp))
            if (providerModels.isEmpty()) {
                Text(
                    "Belum ada daftar model di cache untuk ${selectedProvider.uppercase()}. Tekan tombol 'Refresh Models' di atas setelah menambahkan API Key.",
                    color = DbsTextSecondary,
                    style = MaterialTheme.typography.bodySmall
                )
            } else {
                Text(
                    "Menampilkan ${providerModels.take(20).size} dari ${providerModels.size} model (${providerModels.first().sourceType}):",
                    color = DbsCyanPrimary,
                    style = MaterialTheme.typography.labelSmall
                )
                providerModels.take(20).forEach { m ->
                    val isSelected = uiState.aiActiveConfig.modelId == m.modelId && uiState.aiActiveConfig.providerSlug == m.providerSlug
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Column(modifier = Modifier.weight(1f)) {
                            Text(m.modelId, color = if (isSelected) DbsEmeraldAccent else DbsTextPrimary, fontWeight = FontWeight.SemiBold, style = MaterialTheme.typography.bodySmall)
                            val ctxText = m.contextWindow?.let { "ctx: ${it / 1000}k" } ?: m.sourceType
                            Text(ctxText, color = DbsTextSecondary, style = MaterialTheme.typography.labelSmall)
                        }
                        TextButton(
                            onClick = {
                                customModelId = m.modelId
                                onActivateModel(
                                    m.providerSlug,
                                    matchingCred?.id,
                                    m.modelId,
                                    monthlyBudget.toDoubleOrNull() ?: 10.0,
                                    dailyLimit.toIntOrNull() ?: 100
                                )
                            },
                            enabled = !isSelected && matchingCred != null && !uiState.isLoading
                        ) {
                            Text(if (isSelected) "AKTIF" else "Pilih", color = if (isSelected) DbsEmeraldAccent else DbsCyanPrimary)
                        }
                    }
                    HorizontalDivider(color = DbsNavyBorder.copy(alpha = 0.5f))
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
                    verticalAlignment = Alignment.CenterVertically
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
