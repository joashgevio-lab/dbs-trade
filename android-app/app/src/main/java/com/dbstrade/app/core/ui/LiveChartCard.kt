package com.dbstrade.app.core.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.dbstrade.app.core.network.MarketCandlesResponseDto
import com.dbstrade.app.core.ui.theme.*
import kotlin.math.max
import kotlin.math.min

@Composable
fun LiveChartCard(
    chartData: MarketCandlesResponseDto,
    selectedTimeframe: String,
    onSelectTimeframe: (String) -> Unit,
    onRefreshChart: () -> Unit
) {
    val timeframes = listOf("M5", "M15", "H1", "H4")

    DbsCard(title = "Live Candlestick Chart — ${chartData.symbol} ($selectedTimeframe)") {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically
        ) {
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                timeframes.forEach { tf ->
                    FilterChip(
                        selected = selectedTimeframe == tf,
                        onClick = { onSelectTimeframe(tf) },
                        label = { Text(tf, style = MaterialTheme.typography.labelSmall) }
                    )
                }
            }
            TextButton(onClick = onRefreshChart) {
                Text("Reload", color = DbsCyanPrimary, style = MaterialTheme.typography.labelSmall)
            }
        }

        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween
        ) {
            Text(
                text = "Bid: ${chartData.currentBid?.let { "%.2f".format(it) } ?: "—"}",
                color = DbsCyanPrimary,
                fontWeight = FontWeight.Bold,
                style = MaterialTheme.typography.bodySmall
            )
            Text(
                text = "Ask: ${chartData.currentAsk?.let { "%.2f".format(it) } ?: "—"}",
                color = DbsTextPrimary,
                fontWeight = FontWeight.SemiBold,
                style = MaterialTheme.typography.bodySmall
            )
            Text(
                text = "Spread: ${chartData.currentSpreadPoints?.let { "%.1f pts".format(it) } ?: "—"}",
                color = DbsAmberWarn,
                style = MaterialTheme.typography.bodySmall
            )
        }

        val candles = chartData.candles
        if (candles.isEmpty()) {
            Box(
                modifier = Modifier
                    .fillMaxWidth()
                    .height(210.dp)
                    .background(DbsNavyDeep, RoundedCornerShape(10.dp)),
                contentAlignment = Alignment.Center
            ) {
                Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text(
                        text = "Menunggu data candle $selectedTimeframe dari MT5 EA...",
                        color = DbsTextSecondary,
                        style = MaterialTheme.typography.bodyMedium
                    )
                    Text(
                        text = "Compile & pasang DBS_TRADE.mq5 v1.1 di MT5 agar chart candlestick tampil otomatis.",
                        color = DbsTextSecondary.copy(alpha = 0.8f),
                        style = MaterialTheme.typography.labelSmall
                    )
                }
            }
        } else {
            val allLows = mutableListOf<Double>()
            val allHighs = mutableListOf<Double>()
            candles.forEach {
                allLows.add(it.low)
                allHighs.add(it.high)
            }
            chartData.currentBid?.let {
                allLows.add(it)
                allHighs.add(it)
            }
            chartData.activeLevels?.let { lvl ->
                if (lvl.entry > 0) { allLows.add(lvl.entry); allHighs.add(lvl.entry) }
                if (lvl.sl > 0) { allLows.add(lvl.sl); allHighs.add(lvl.sl) }
                if (lvl.tp > 0) { allLows.add(lvl.tp); allHighs.add(lvl.tp) }
            }

            val rawMin = allLows.minOrNull() ?: 0.0
            val rawMax = allHighs.maxOrNull() ?: 1.0
            val pad = max((rawMax - rawMin) * 0.08, 0.5)
            val minPrice = rawMin - pad
            val maxPrice = rawMax + pad
            val priceRange = max(maxPrice - minPrice, 0.01)

            Box(
                modifier = Modifier
                    .fillMaxWidth()
                    .height(250.dp)
                    .background(DbsNavyDeep, RoundedCornerShape(10.dp))
                    .padding(10.dp)
            ) {
                Canvas(modifier = Modifier.fillMaxSize().padding(end = 56.dp)) {
                    val w = size.width
                    val h = size.height
                    fun priceToY(p: Double): Float = ((maxPrice - p) / priceRange * h).toFloat().coerceIn(0f, h)

                    // Subtle horizontal grid lines
                    val gridColor = DbsNavyBorder.copy(alpha = 0.45f)
                    for (g in 0..4) {
                        val y = h * (g / 4f)
                        drawLine(color = gridColor, start = Offset(0f, y), end = Offset(w, y), strokeWidth = 1f)
                    }

                    // Draw candlesticks
                    val n = candles.size
                    val step = w / max(n, 1)
                    val bodyW = max(3f, step * 0.62f)
                    candles.forEachIndexed { idx, c ->
                        val cx = idx * step + step / 2f
                        val isBull = c.close >= c.open
                        val color = if (isBull) DbsEmeraldAccent else DbsRedDanger
                        val yHigh = priceToY(c.high)
                        val yLow = priceToY(c.low)
                        val yOpen = priceToY(c.open)
                        val yClose = priceToY(c.close)

                        // Wick
                        drawLine(color = color, start = Offset(cx, yHigh), end = Offset(cx, yLow), strokeWidth = 2f)
                        // Body
                        val top = min(yOpen, yClose)
                        val bottom = max(yOpen, yClose)
                        val rectH = max(2f, bottom - top)
                        drawRect(
                            color = color,
                            topLeft = Offset(cx - bodyW / 2f, top),
                            size = Size(bodyW, rectH)
                        )
                    }

                    val dash = PathEffect.dashPathEffect(floatArrayOf(10f, 6f), 0f)

                    // Overlay Active Entry / SL / TP levels if present
                    chartData.activeLevels?.let { lvl ->
                        if (lvl.entry > 0) {
                            val y = priceToY(lvl.entry)
                            drawLine(color = DbsCyanPrimary, start = Offset(0f, y), end = Offset(w, y), strokeWidth = 2.5f, pathEffect = dash)
                        }
                        if (lvl.sl > 0) {
                            val y = priceToY(lvl.sl)
                            drawLine(color = DbsRedDanger, start = Offset(0f, y), end = Offset(w, y), strokeWidth = 2f, pathEffect = dash)
                        }
                        if (lvl.tp > 0) {
                            val y = priceToY(lvl.tp)
                            drawLine(color = DbsEmeraldAccent, start = Offset(0f, y), end = Offset(w, y), strokeWidth = 2f, pathEffect = dash)
                        }
                    }

                    // Overlay Live Bid Quote Line
                    chartData.currentBid?.let { bid ->
                        val y = priceToY(bid)
                        drawLine(color = Color(0xFF38BDF8), start = Offset(0f, y), end = Offset(w, y), strokeWidth = 2f)
                    }
                }

                // Right price axis labels (High / Mid / Low)
                Column(
                    modifier = Modifier.align(Alignment.CenterEnd).fillMaxHeight(),
                    verticalArrangement = Arrangement.SpaceBetween,
                    horizontalAlignment = Alignment.End
                ) {
                    Text("%.2f".format(maxPrice), color = DbsTextSecondary, style = MaterialTheme.typography.labelSmall)
                    Text("%.2f".format((maxPrice + minPrice) / 2.0), color = DbsCyanPrimary, style = MaterialTheme.typography.labelSmall)
                    Text("%.2f".format(minPrice), color = DbsTextSecondary, style = MaterialTheme.typography.labelSmall)
                }
            }

            chartData.activeLevels?.let { lvl ->
                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                    Text("${lvl.label} Entry: %.2f".format(lvl.entry), color = DbsCyanPrimary, style = MaterialTheme.typography.labelSmall)
                    Text("SL: %.2f".format(lvl.sl), color = DbsRedDanger, style = MaterialTheme.typography.labelSmall)
                    Text("TP: %.2f".format(lvl.tp), color = DbsEmeraldAccent, style = MaterialTheme.typography.labelSmall)
                }
            }
        }
    }
}
