package com.dbstrade.app.feature.dashboard

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.dbstrade.app.core.ui.*
import com.dbstrade.app.core.ui.theme.*
import com.dbstrade.app.feature.AppUiState

@Composable
fun DashboardScreen(
    uiState: AppUiState,
    onRefresh: () -> Unit,
    onSelectTimeframe: (String) -> Unit,
    onRefreshChart: () -> Unit
) {
    val d = uiState.dashboard
    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)
    ) {
        OfflineStaleBanner(uiState.isOfflineOrStale, uiState.lastSyncedMs, uiState.errorBanner)

        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
            StatusPill(
                label = if (d.autoTradingEnabled) "AUTO TRADING: ON" else "AUTO TRADING: OFF",
                color = if (d.autoTradingEnabled) DbsEmeraldAccent else DbsAmberWarn
            )
            StatusPill(
                label = "ENV: ${d.environment}",
                color = if (d.environment == "LIVE") DbsRedDanger else DbsCyanPrimary
            )
            StatusPill(
                label = if (uiState.wsConnected) "WS LIVE" else "WS OFFLINE",
                color = if (uiState.wsConnected) DbsEmeraldAccent else DbsTextSecondary
            )
        }

        LiveChartCard(
            chartData = uiState.chartData,
            selectedTimeframe = uiState.selectedChartTimeframe,
            onSelectTimeframe = onSelectTimeframe,
            onRefreshChart = onRefreshChart
        )

        DbsCard(title = "Status Sistem & Koneksi MT5 / VPS") {
            MetricRow("Instrumen Aktif", d.activeSymbol)
            MetricRow("Mode Trading Aktif", d.activeMode, DbsCyanPrimary)
            if (d.pendingNextMode != null) {
                MetricRow("Mode Siklus Berikutnya", d.pendingNextMode, DbsAmberWarn)
            }
            MetricRow(
                "Status VPS & EA",
                d.vpsEaStatus,
                if (d.vpsEaStatus == "ONLINE") DbsEmeraldAccent else DbsRedDanger
            )
            MetricRow("Rekonsiliasi MT5", d.mt5ReconciliationStatus)
            MetricRow("Heartbeat Terakhir (UTC)", d.lastHeartbeatUtc ?: "Belum ada")
        }

        DbsCard(title = "Single Active Trade Cycle Lock") {
            MetricRow(
                "Status Siklus",
                d.tradeCycle.state,
                when (d.tradeCycle.state) {
                    "IDLE" -> DbsEmeraldAccent
                    "ERROR_LOCKED" -> DbsRedDanger
                    else -> DbsAmberWarn
                }
            )
            MetricRow("Status Lock", if (d.tradeCycle.isLocked) "TERKUNCI (1 Cycle Aktif)" else "TERBUKA (IDLE)")
            if (d.tradeCycle.setupId != null) {
                MetricRow("Setup ID", d.tradeCycle.setupId)
            }
            if (d.tradeCycle.errorMessage != null) {
                Text(text = d.tradeCycle.errorMessage, color = DbsRedDanger, style = MaterialTheme.typography.bodySmall)
            }
        }

        DbsCard(title = "Metrik Akun MT5") {
            MetricRow("Balance", d.accountMetrics.balance?.let { "$%.2f".format(it) } ?: "—")
            MetricRow("Equity", d.accountMetrics.equity?.let { "$%.2f".format(it) } ?: "—")
            MetricRow("Free Margin", d.accountMetrics.freeMargin?.let { "$%.2f".format(it) } ?: "—")
            MetricRow("Current Spread", d.accountMetrics.currentSpreadPoints?.let { "%.1f pts".format(it) } ?: "—")
            MetricRow(
                "Floating P/L",
                d.accountMetrics.floatingPl?.let { "$%.2f".format(it) } ?: "—",
                if ((d.accountMetrics.floatingPl ?: 0.0) >= 0.0) DbsEmeraldAccent else DbsRedDanger
            )
        }

        if (d.activePendingOrder != null) {
            DbsCard(title = "Pending Limit Order Aktif (Ticket #${d.activePendingOrder.ticket})") {
                MetricRow("Tipe Order", d.activePendingOrder.orderType, DbsCyanPrimary)
                MetricRow("Lot", "${d.activePendingOrder.volume}")
                MetricRow("Entry", "${d.activePendingOrder.entry}")
                MetricRow("Stop Loss", "${d.activePendingOrder.sl}", DbsRedDanger)
                MetricRow("Take Profit", "${d.activePendingOrder.tp}", DbsEmeraldAccent)
            }
        }

        if (d.activePosition != null) {
            DbsCard(title = "Posisi Aktif MT5 (Ticket #${d.activePosition.ticket})") {
                MetricRow("Arah", d.activePosition.direction, DbsCyanPrimary)
                MetricRow("Lot", "${d.activePosition.volume}")
                MetricRow("Entry", "${d.activePosition.entry}")
                MetricRow("SL / TP", "${d.activePosition.sl} / ${d.activePosition.tp}")
                MetricRow(
                    "Floating P/L",
                    "$%.2f".format(d.activePosition.floatingPl),
                    if (d.activePosition.floatingPl >= 0.0) DbsEmeraldAccent else DbsRedDanger
                )
            }
        }

        DbsCard(title = "AI Center & Risk Guard") {
            MetricRow("AI Provider / Model", "${d.ai.provider ?: "Belum dipilih"} / ${d.ai.model ?: "—"}")
            MetricRow("AI Usage (30d)", "${uiState.aiUsage.totalRequests} req (${uiState.aiUsage.cacheHits} cache hit)")
            MetricRow("Estimasi Biaya Bulan Ini", "$%.4f / $%.2f".format(uiState.aiCost.monthlyEstimatedCostUsd, uiState.aiCost.monthlyBudgetUsd))
            MetricRow("Risk Settings", if (d.riskStatus.configured) "Dikonfirmasi" else "BELUM DIATUR", if (d.riskStatus.configured) DbsEmeraldAccent else DbsAmberWarn)
            MetricRow("Market Order", "NONAKTIF PERMANEN (Limit Only)", DbsEmeraldAccent)
        }

        if (d.alerts.isNotEmpty()) {
            DbsCard(title = "Peringatan & Error Penting", borderColor = DbsAmberWarn) {
                d.alerts.forEach { alert ->
                    Text("[${alert.severity}] ${alert.title}", color = DbsAmberWarn, style = MaterialTheme.typography.labelMedium)
                    Text(alert.message, color = DbsTextSecondary, style = MaterialTheme.typography.bodySmall)
                }
            }
        }

        OutlinedButton(onClick = onRefresh, modifier = Modifier.fillMaxWidth()) {
            Text(if (uiState.isLoading) "Menyinkronkan..." else "Segarkan Status dari Backend")
        }
    }
}
