package com.dbstrade.app.core.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

// Official DBS TRADE Color Palette derived from DBS_TRADE_App_Icon_Reference.png
val DbsNavyDeep = Color(0xFF0B1528)
val DbsNavySurface = Color(0xFF12203A)
val DbsNavyCard = Color(0xFF182B4C)
val DbsNavyBorder = Color(0xFF263E66)
val DbsCyanPrimary = Color(0xFF00D4E8)
val DbsEmeraldAccent = Color(0xFF10E58A)
val DbsAmberWarn = Color(0xFFF59E0B)
val DbsRedDanger = Color(0xFFEF4444)
val DbsTextPrimary = Color(0xFFF8FAFC)
val DbsTextSecondary = Color(0xFF94A3B8)

private val DbsDarkColorScheme = darkColorScheme(
    primary = DbsCyanPrimary,
    onPrimary = DbsNavyDeep,
    secondary = DbsEmeraldAccent,
    onSecondary = DbsNavyDeep,
    tertiary = DbsAmberWarn,
    background = DbsNavyDeep,
    onBackground = DbsTextPrimary,
    surface = DbsNavySurface,
    onSurface = DbsTextPrimary,
    surfaceVariant = DbsNavyCard,
    onSurfaceVariant = DbsTextSecondary,
    outline = DbsNavyBorder,
    error = DbsRedDanger,
    onError = Color.White,
)

@Composable
fun DbsTradeTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = DbsDarkColorScheme,
        content = content
    )
}
