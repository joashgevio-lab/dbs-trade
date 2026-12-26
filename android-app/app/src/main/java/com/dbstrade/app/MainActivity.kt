package com.dbstrade.app

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.dbstrade.app.core.ui.theme.*
import com.dbstrade.app.feature.MainViewModel
import com.dbstrade.app.feature.ai_center.AiCenterScreen
import com.dbstrade.app.feature.ai_center.BacktestingScreen
import com.dbstrade.app.feature.ai_center.StrategiesScreen
import com.dbstrade.app.feature.auth.LoginScreen
import com.dbstrade.app.feature.dashboard.DashboardScreen
import com.dbstrade.app.feature.risk.*
import com.dbstrade.app.feature.trading.TradingControlScreen
import com.dbstrade.app.feature.trading.TradingModeScreen
import kotlinx.coroutines.launch

enum class DbsDestination(val title: String, val icon: ImageVector) {
    DASHBOARD("Dashboard", Icons.Default.Dashboard),
    TRADING_MODE("Trading Mode", Icons.Default.Tune),
    STRATEGIES("Strategies", Icons.Default.AutoGraph),
    AI_CENTER("AI Center", Icons.Default.Psychology),
    TRADING("Trading", Icons.Default.CandlestickChart),
    HISTORY("History", Icons.Default.History),
    RISK("Risk Management", Icons.Default.Shield),
    LOT("Lot Management", Icons.Default.Calculate),
    BACKTESTING("Backtesting", Icons.Default.Science),
    VPS_MONITOR("VPS / MT5 Monitor", Icons.Default.Dns),
    REPORTS("Reports", Icons.Default.Assessment),
    NOTIFICATIONS("Notifications", Icons.Default.Notifications),
    SETTINGS("Settings", Icons.Default.Settings)
}

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            DbsTradeTheme {
                DbsTradeRootApp()
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun DbsTradeRootApp(vm: MainViewModel = viewModel()) {
    val uiState by vm.state.collectAsState()

    if (!uiState.isAuthenticated) {
        LoginScreen(
            uiState = uiState,
            onLogin = vm::login,
            onRegister = vm::register,
            onUpdateServerUrl = vm::updateServerUrl
        )
        return
    }

    var currentDest by remember { mutableStateOf(DbsDestination.DASHBOARD) }
    val drawerState = rememberDrawerState(DrawerValue.Closed)
    val scope = rememberCoroutineScope()

    ModalNavigationDrawer(
        drawerState = drawerState,
        drawerContent = {
            ModalDrawerSheet(drawerContainerColor = DbsNavySurface) {
                Column(modifier = Modifier.verticalScroll(rememberScrollState()).padding(12.dp)) {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(12.dp),
                        modifier = Modifier.padding(12.dp)
                    ) {
                        Image(
                            painter = painterResource(id = R.drawable.dbs_trade_splash_logo),
                            contentDescription = "DBS TRADE Logo",
                            modifier = Modifier.size(44.dp)
                        )
                        Column {
                            Text("DBS TRADE", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.ExtraBold, color = DbsTextPrimary)
                            Text("Control Center v1.1", style = MaterialTheme.typography.labelSmall, color = DbsCyanPrimary)
                        }
                    }
                    HorizontalDivider(color = DbsNavyBorder)
                    Spacer(Modifier.height(8.dp))
                    DbsDestination.entries.forEach { dest ->
                        NavigationDrawerItem(
                            icon = { Icon(dest.icon, contentDescription = dest.title) },
                            label = { Text(dest.title) },
                            selected = currentDest == dest,
                            onClick = {
                                currentDest = dest
                                scope.launch { drawerState.close() }
                            }
                        )
                    }
                }
            }
        }
    ) {
        Scaffold(
            containerColor = DbsNavyDeep,
            topBar = {
                TopAppBar(
                    colors = TopAppBarDefaults.topAppBarColors(containerColor = DbsNavySurface),
                    navigationIcon = {
                        IconButton(onClick = { scope.launch { drawerState.open() } }) {
                            Icon(Icons.Default.Menu, contentDescription = "Menu", tint = DbsTextPrimary)
                        }
                    },
                    title = {
                        Column {
                            Text("DBS TRADE", style = MaterialTheme.typography.labelSmall, color = DbsCyanPrimary, fontWeight = FontWeight.Bold)
                            Text(currentDest.title, style = MaterialTheme.typography.titleMedium, color = DbsTextPrimary)
                        }
                    },
                    actions = {
                        IconButton(onClick = vm::refreshAll) {
                            Icon(Icons.Default.Refresh, contentDescription = "Refresh", tint = DbsCyanPrimary)
                        }
                    }
                )
            }
        ) { innerPadding ->
            Box(modifier = Modifier.padding(innerPadding).fillMaxSize()) {
                when (currentDest) {
                    DbsDestination.DASHBOARD -> DashboardScreen(uiState, vm::refreshAll, vm::selectChartTimeframe, vm::refreshChart)
                    DbsDestination.TRADING_MODE -> TradingModeScreen(uiState, vm::selectTradingMode)
                    DbsDestination.STRATEGIES -> StrategiesScreen()
                    DbsDestination.AI_CENTER -> AiCenterScreen(
                        uiState = uiState,
                        onSaveCredential = vm::saveAiCredential,
                        onTestConnection = vm::testAiConnection,
                        onRefreshModels = vm::refreshAiModels,
                        onActivateModel = vm::activateAiModel
                    )
                    DbsDestination.TRADING -> TradingControlScreen(
                        uiState = uiState,
                        onStart = vm::startAutoTrading,
                        onStop = vm::stopAutoTrading,
                        onEmergencyStop = vm::triggerEmergencyStop,
                        onSelectTimeframe = vm::selectChartTimeframe,
                        onRefreshChart = vm::refreshChart
                    )
                    DbsDestination.HISTORY -> HistoryScreen(uiState)
                    DbsDestination.RISK -> RiskManagementScreen(vm::saveRiskSettings)
                    DbsDestination.LOT -> LotManagementScreen(vm::saveLotSettings)
                    DbsDestination.BACKTESTING -> BacktestingScreen(uiState)
                    DbsDestination.VPS_MONITOR -> VpsMonitorScreen(uiState, vm::resolveErrorLock)
                    DbsDestination.REPORTS -> ReportsScreen(uiState)
                    DbsDestination.NOTIFICATIONS -> NotificationsScreen(uiState, vm::markNotificationRead)
                    DbsDestination.SETTINGS -> SettingsScreen(uiState, vm::updateServerUrl, vm::logout)
                }
            }
        }
    }
}
