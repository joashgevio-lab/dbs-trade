package com.dbstrade.app.feature.risk

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.dbstrade.app.core.network.LotSettingsPayload
import com.dbstrade.app.core.network.RiskSettingsPayload
import com.dbstrade.app.core.ui.*
import com.dbstrade.app.core.ui.theme.*
import com.dbstrade.app.feature.AppUiState

@Composable
fun RiskManagementScreen(onSaveRisk: (RiskSettingsPayload) -> Unit) {
    var maxRiskTrade by remember { mutableStateOf("1.0") }
    var maxDailyLoss by remember { mutableStateOf("3.0") }
    var maxWeeklyLoss by remember { mutableStateOf("6.0") }
    var maxDrawdown by remember { mutableStateOf("10.0") }
    var minRr by remember { mutableStateOf("2.0") }
    var maxSpread by remember { mutableStateOf("30.0") }
    var allowOvernight by remember { mutableStateOf(false) }

    Column(
        modifier = Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)
    ) {
        DbsCard(title = "Risk Engine (Otoritas Terakhir Terpisah dari AI)") {
            StatusPill("SINGLE ACTIVE CYCLE: ON (PERMANEN)", DbsEmeraldAccent)
            OutlinedTextField(value = maxRiskTrade, onValueChange = { maxRiskTrade = it }, label = { Text("Max Risk per Trade (%)") }, modifier = Modifier.fillMaxWidth())
            OutlinedTextField(value = maxDailyLoss, onValueChange = { maxDailyLoss = it }, label = { Text("Max Daily Loss (%)") }, modifier = Modifier.fillMaxWidth())
            OutlinedTextField(value = maxWeeklyLoss, onValueChange = { maxWeeklyLoss = it }, label = { Text("Max Weekly Loss (%)") }, modifier = Modifier.fillMaxWidth())
            OutlinedTextField(value = maxDrawdown, onValueChange = { maxDrawdown = it }, label = { Text("Max Drawdown (%)") }, modifier = Modifier.fillMaxWidth())
            OutlinedTextField(value = minRr, onValueChange = { minRr = it }, label = { Text("Minimum Risk/Reward") }, modifier = Modifier.fillMaxWidth())
            OutlinedTextField(value = maxSpread, onValueChange = { maxSpread = it }, label = { Text("Max Spread (points)") }, modifier = Modifier.fillMaxWidth())
            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                Text("Izinkan Overnight Holding")
                Switch(checked = allowOvernight, onCheckedChange = { allowOvernight = it })
            }
            Button(
                onClick = {
                    onSaveRisk(
                        RiskSettingsPayload(
                            minRiskReward = minRr.toDoubleOrNull() ?: 2.0,
                            maxRiskPerTradePct = maxRiskTrade.toDoubleOrNull() ?: 1.0,
                            maxDailyLossPct = maxDailyLoss.toDoubleOrNull() ?: 3.0,
                            maxWeeklyLossPct = maxWeeklyLoss.toDoubleOrNull() ?: 6.0,
                            maxDrawdownPct = maxDrawdown.toDoubleOrNull() ?: 10.0,
                            maxSpreadPoints = maxSpread.toDoubleOrNull() ?: 30.0,
                            allowOvernight = allowOvernight,
                            confirmRiskParameters = true
                        )
                    )
                },
                modifier = Modifier.fillMaxWidth()
            ) { Text("Konfirmasi & Simpan Risk Settings") }
        }
    }
}

@Composable
fun LotManagementScreen(onSaveLot: (LotSettingsPayload) -> Unit) {
    var lotMode by remember { mutableStateOf("MANUAL") }
    var manualLot by remember { mutableStateOf("0.01") }
    var autoBasis by remember { mutableStateOf("EQUITY") }
    var autoRiskPct by remember { mutableStateOf("1.0") }

    Column(
        modifier = Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)
    ) {
        DbsCard(title = "Manajemen Lot (Manual & Auto Broker-Spec)") {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                FilterChip(selected = lotMode == "MANUAL", onClick = { lotMode = "MANUAL" }, label = { Text("MANUAL LOT") })
                FilterChip(selected = lotMode == "AUTO", onClick = { lotMode = "AUTO" }, label = { Text("AUTO LOT") })
            }
            if (lotMode == "MANUAL") {
                Text("Preset cepat (AI tidak pernah dapat mengubah manual lot):", color = DbsTextSecondary, style = MaterialTheme.typography.bodySmall)
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    listOf("0.01", "0.02", "0.05", "0.10").forEach { preset ->
                        AssistChip(onClick = { manualLot = preset }, label = { Text(preset) })
                    }
                }
                OutlinedTextField(value = manualLot, onValueChange = { manualLot = it }, label = { Text("Custom Manual Lot") }, modifier = Modifier.fillMaxWidth())
            } else {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    FilterChip(selected = autoBasis == "EQUITY", onClick = { autoBasis = "EQUITY" }, label = { Text("EQUITY") })
                    FilterChip(selected = autoBasis == "BALANCE", onClick = { autoBasis = "BALANCE" }, label = { Text("BALANCE") })
                }
                OutlinedTextField(value = autoRiskPct, onValueChange = { autoRiskPct = it }, label = { Text("Risk Percentage (%)") }, modifier = Modifier.fillMaxWidth())
            }
            Button(
                onClick = {
                    onSaveLot(
                        LotSettingsPayload(
                            lotMode = lotMode,
                            manualLotSize = if (lotMode == "MANUAL") manualLot.toDoubleOrNull() else null,
                            autoLotBasis = autoBasis,
                            autoRiskPercent = if (lotMode == "AUTO") autoRiskPct.toDoubleOrNull() else null,
                            confirmLotParameters = true
                        )
                    )
                },
                modifier = Modifier.fillMaxWidth()
            ) { Text("Konfirmasi & Simpan Lot Settings") }
        }
    }
}

@Composable
fun HistoryScreen(uiState: AppUiState) {
    Column(
        modifier = Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp)
    ) {
        if (uiState.history.isEmpty()) {
            DbsCard(title = "Riwayat Trading MT5") {
                Text("Belum ada riwayat deal yang tercatat dari MT5.", color = DbsTextSecondary)
            }
        } else {
            uiState.history.forEach { d ->
                DbsCard(title = "${d.symbol} • ${d.direction} (#${d.ticket})") {
                    MetricRow("Volume / Price", "${d.volume} @ ${d.price}")
                    MetricRow("Profit", "$%.2f".format(d.profit), if (d.profit >= 0) DbsEmeraldAccent else DbsRedDanger)
                    MetricRow("Waktu (UTC)", d.dealTimeUtc)
                }
            }
        }
    }
}

@Composable
fun VpsMonitorScreen(uiState: AppUiState, onResolveErrorLock: (String) -> Unit) {
    val d = uiState.dashboard
    Column(
        modifier = Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)
    ) {
        DbsCard(title = "VPS / MT5 / EA Monitor") {
            MetricRow("Status EA", d.vpsEaStatus, if (d.vpsEaStatus == "ONLINE") DbsEmeraldAccent else DbsRedDanger)
            MetricRow("Status Rekonsiliasi", d.mt5ReconciliationStatus)
            MetricRow("Last Heartbeat (UTC)", d.lastHeartbeatUtc ?: "—")
            MetricRow("Active Cycle State", d.tradeCycle.state)
        }
        val errorCycles = uiState.tradeCycles.filter { it.state == "ERROR_LOCKED" }
        errorCycles.forEach { cyc ->
            DbsCard(title = "ERROR_LOCKED: ${cyc.setupId}", borderColor = DbsRedDanger) {
                Text(cyc.errorMessage ?: "Status broker tidak pasti (fail-closed).", color = DbsRedDanger, style = MaterialTheme.typography.bodySmall)
                Button(onClick = { onResolveErrorLock(cyc.id) }, modifier = Modifier.fillMaxWidth()) {
                    Text("Selesaikan ERROR_LOCKED (Jika MT5 Rekonsiliasi OK)")
                }
            }
        }
    }
}

@Composable
fun ReportsScreen(uiState: AppUiState) {
    Column(
        modifier = Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)
    ) {
        DbsCard(title = "Laporan Operasional & Siklus Trading") {
            MetricRow("Total Trade Cycles", "${uiState.tradeCycles.size}")
            MetricRow("Total Deal Historis", "${uiState.history.size}")
            MetricRow("AI Requests / Cache Hits", "${uiState.aiUsage.totalRequests} / ${uiState.aiUsage.cacheHits}")
            MetricRow("AI Error Count", "${uiState.aiUsage.errorCount}")
            MetricRow("Estimasi Biaya AI (Bulan)", "$%.4f".format(uiState.aiCost.monthlyEstimatedCostUsd))
        }
    }
}

@Composable
fun NotificationsScreen(uiState: AppUiState, onMarkRead: (String) -> Unit) {
    Column(
        modifier = Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp)
    ) {
        if (uiState.notifications.isEmpty()) {
            DbsCard(title = "Notifikasi") { Text("Tidak ada notifikasi.", color = DbsTextSecondary) }
        } else {
            uiState.notifications.forEach { n ->
                DbsCard(
                    title = "[${n.severity}] ${n.title}",
                    borderColor = if (n.severity == "CRITICAL") DbsRedDanger else DbsNavyBorder
                ) {
                    Text(n.message, style = MaterialTheme.typography.bodySmall, color = DbsTextPrimary)
                    if (!n.isRead) {
                        TextButton(onClick = { onMarkRead(n.id) }) { Text("Tandai Dibaca") }
                    }
                }
            }
        }
    }
}

@Composable
fun SettingsScreen(
    uiState: AppUiState,
    onUpdateServerUrl: (String) -> Unit,
    onLogout: () -> Unit
) {
    var url by remember(uiState.apiBaseUrl) { mutableStateOf(uiState.apiBaseUrl) }
    Column(
        modifier = Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)
    ) {
        DbsCard(title = "Pengaturan DBS TRADE") {
            OutlinedTextField(value = url, onValueChange = { url = it }, label = { Text("Backend API URL") }, modifier = Modifier.fillMaxWidth())
            Button(onClick = { onUpdateServerUrl(url) }, modifier = Modifier.fillMaxWidth()) { Text("Simpan URL Backend") }
            MetricRow("Environment Akun", uiState.dashboard.environment)
            MetricRow("Live Trading", if (uiState.dashboard.liveTradingEnabled) "AKTIF" else "NONAKTIF (Default Aman)")
            OutlinedButton(onClick = onLogout, modifier = Modifier.fillMaxWidth()) {
                Text("Keluar (Logout)", color = DbsRedDanger)
            }
        }
    }
}
