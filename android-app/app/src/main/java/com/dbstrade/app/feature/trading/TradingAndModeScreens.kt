package com.dbstrade.app.feature.trading

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.dbstrade.app.core.ui.*
import com.dbstrade.app.core.ui.theme.*
import com.dbstrade.app.feature.AppUiState

@Composable
fun TradingModeScreen(uiState: AppUiState, onSelectMode: (String) -> Unit) {
    val d = uiState.dashboard
    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)
    ) {
        if (d.tradeCycle.isLocked) {
            DbsCard(title = "PERINGATAN SIKLUS AKTIF", borderColor = DbsAmberWarn) {
                Text(
                    "Siklus trading sedang berjalan (${d.tradeCycle.state}). Perubahan mode TIDAK akan mengubah lot, SL, TP, atau membatalkan pending order aktif. Mode baru hanya diterapkan setelah siklus selesai dan diverifikasi MT5.",
                    color = DbsAmberWarn,
                    style = MaterialTheme.typography.bodySmall
                )
            }
        }

        val specs = listOf(
            Triple("SCALPING", "Entry: M1/M5 • Conf: M5/M15 • HTF: M15/H1", "Fokus sweep cepat, CISD, FVG, spread ketat (<=20 pts), tanpa overnight."),
            Triple("INTRADAY", "Entry: M5/M15 • Conf: M15/H1 • HTF: H1/H4", "Fokus SMC/ICT lengkap, OB, FVG, CISD, Premium/Discount, tanpa overnight."),
            Triple("SWING", "Entry: H1/H4 • Conf: H4/D1 • HTF: D1/W1", "Struktur mayor, likuiditas daily/weekly, overnight hanya bila diaktifkan user.")
        )

        specs.forEach { (mode, tfs, desc) ->
            val isActive = d.activeMode == mode
            val isPending = d.pendingNextMode == mode
            DbsCard(
                title = mode + if (isActive) " (AKTIF)" else if (isPending) " (CYCLE BERIKUTNYA)" else "",
                borderColor = if (isActive) DbsCyanPrimary else DbsNavyBorder
            ) {
                Text(tfs, color = DbsTextPrimary, style = MaterialTheme.typography.labelMedium)
                Text(desc, color = DbsTextSecondary, style = MaterialTheme.typography.bodySmall)
                Button(
                    onClick = { onSelectMode(mode) },
                    enabled = !isActive,
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Text(if (isActive) "Mode Aktif Saat Ini" else "Pilih Mode $mode")
                }
            }
        }
    }
}

@Composable
fun TradingControlScreen(
    uiState: AppUiState,
    onStart: () -> Unit,
    onStop: () -> Unit,
    onEmergencyStop: (Boolean, Boolean, String) -> Unit,
    onSelectTimeframe: (String) -> Unit,
    onRefreshChart: () -> Unit
) {
    val d = uiState.dashboard
    var showEmergencyDialog by remember { mutableStateOf(false) }
    var cancelPending by remember { mutableStateOf(true) }
    var closePositions by remember { mutableStateOf(false) }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)
    ) {
        LiveChartCard(
            chartData = uiState.chartData,
            selectedTimeframe = uiState.selectedChartTimeframe,
            onSelectTimeframe = onSelectTimeframe,
            onRefreshChart = onRefreshChart
        )
        DbsCard(title = "Kontrol Eksekusi DBS TRADE") {
            Text(
                "Aturan Permanen: Hanya Pending Limit (BUY_LIMIT / SELL_LIMIT). Tombol Market Order tidak disediakan untuk mencegah eksekusi liar.",
                color = DbsCyanPrimary,
                style = MaterialTheme.typography.bodySmall
            )
            MetricRow("Auto Trading", if (d.autoTradingEnabled) "AKTIF" else "NONAKTIF")
            MetricRow("Siklus Aktif", d.tradeCycle.state)
            MetricRow("Emergency Stop", if (d.emergencyStopActive) "AKTIF" else "TIDAK AKTIF")

            Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
                Button(
                    onClick = onStart,
                    enabled = !d.autoTradingEnabled,
                    modifier = Modifier.weight(1f)
                ) { Text("START AUTO") }

                OutlinedButton(
                    onClick = onStop,
                    enabled = d.autoTradingEnabled,
                    modifier = Modifier.weight(1f)
                ) { Text("STOP ENTRY") }
            }

            Button(
                onClick = { showEmergencyDialog = true },
                colors = ButtonDefaults.buttonColors(containerColor = DbsRedDanger),
                modifier = Modifier.fillMaxWidth()
            ) {
                Text("EMERGENCY STOP")
            }
        }

        DbsCard(title = "Ringkasan Siklus & Keputusan Risiko") {
            MetricRow("Setup ID", d.tradeCycle.setupId ?: "Tidak ada siklus aktif")
            MetricRow("Pending Limit", d.activePendingOrder?.let { "${it.orderType} @ ${it.entry} (${it.volume} lot)" } ?: "Tidak ada")
            MetricRow("Posisi Terbuka", d.activePosition?.let { "${it.direction} @ ${it.entry} (${it.volume} lot)" } ?: "Tidak ada")
        }
    }

    if (showEmergencyDialog) {
        AlertDialog(
            onDismissRequest = { showEmergencyDialog = false },
            title = { Text("Konfirmasi Emergency Stop") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("Semua entry baru akan langsung dihentikan. Status penutupan baru dianggap final setelah konfirmasi MT5.")
                    Row(verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
                        Checkbox(checked = cancelPending, onCheckedChange = { cancelPending = it })
                        Text("Batalkan Pending Order aktif")
                    }
                    Row(verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
                        Checkbox(checked = closePositions, onCheckedChange = { closePositions = it })
                        Text("Tutup posisi terbuka (memerlukan konfirmasi eksplisit)")
                    }
                }
            },
            confirmButton = {
                Button(
                    colors = ButtonDefaults.buttonColors(containerColor = DbsRedDanger),
                    onClick = {
                        showEmergencyDialog = false
                        onEmergencyStop(cancelPending, closePositions, "Emergency Stop dari Android DBS TRADE")
                    }
                ) { Text("EKSEKUSI EMERGENCY STOP") }
            },
            dismissButton = {
                TextButton(onClick = { showEmergencyDialog = false }) { Text("Batal") }
            }
        )
    }
}
