package com.dbstrade.app.core.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.dbstrade.app.core.ui.theme.*
import java.text.SimpleDateFormat
import java.util.*

@Composable
fun DbsCard(
    title: String? = null,
    modifier: Modifier = Modifier,
    borderColor: Color = DbsNavyBorder,
    content: @Composable ColumnScope.() -> Unit
) {
    Card(
        modifier = modifier.fillMaxWidth(),
        shape = RoundedCornerShape(14.dp),
        colors = CardDefaults.cardColors(containerColor = DbsNavyCard),
        border = BorderStroke(1.dp, borderColor)
    ) {
        Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            if (title != null) {
                Text(
                    text = title,
                    style = MaterialTheme.typography.titleSmall,
                    color = DbsCyanPrimary,
                    fontWeight = FontWeight.Bold
                )
            }
            content()
        }
    }
}

@Composable
fun StatusPill(label: String, color: Color) {
    Surface(
        shape = RoundedCornerShape(999.dp),
        color = color.copy(alpha = 0.16f),
        border = BorderStroke(1.dp, color.copy(alpha = 0.6f))
    ) {
        Text(
            text = label,
            color = color,
            style = MaterialTheme.typography.labelSmall,
            fontWeight = FontWeight.Bold,
            modifier = Modifier.padding(horizontal = 10.dp, vertical = 4.dp)
        )
    }
}

@Composable
fun MetricRow(label: String, value: String, valueColor: Color = DbsTextPrimary) {
    Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.SpaceBetween,
        verticalAlignment = Alignment.CenterVertically
    ) {
        Text(text = label, style = MaterialTheme.typography.bodyMedium, color = DbsTextSecondary)
        Text(text = value, style = MaterialTheme.typography.bodyMedium, color = valueColor, fontWeight = FontWeight.SemiBold)
    }
}

@Composable
fun OfflineStaleBanner(isOffline: Boolean, lastSyncedMs: Long, errorMessage: String?) {
    if (!isOffline) return
    val timeText = if (lastSyncedMs > 0L) {
        SimpleDateFormat("HH:mm:ss", Locale.getDefault()).format(Date(lastSyncedMs))
    } else "Belum pernah sinkron"
    Card(
        modifier = Modifier.fillMaxWidth(),
        colors = CardDefaults.cardColors(containerColor = DbsAmberWarn.copy(alpha = 0.16f)),
        border = BorderStroke(1.dp, DbsAmberWarn)
    ) {
        Column(modifier = Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Text(
                text = "OFFLINE / DATA STALE (Cache Lokal Non-Authoritative)",
                color = DbsAmberWarn,
                fontWeight = FontWeight.Bold,
                style = MaterialTheme.typography.labelMedium
            )
            Text(
                text = "Terakhir sinkron: $timeText. Status broker MT5 & Backend tetap sumber kebenaran utama. ${errorMessage ?: ""}",
                color = DbsTextPrimary,
                style = MaterialTheme.typography.bodySmall
            )
        }
    }
}
