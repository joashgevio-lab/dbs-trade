import React, { useCallback, useEffect, useRef, useState } from 'react';
import { clearTokens, dbsApi, DbsWebSocketManager } from './api/client';
import type {
  AICostStats,
  AIUsageStats,
  DashboardData,
  MarketCandlesResponse,
  NavRoute,
  NotificationItem,
  UserProfile,
} from './types/api';
import { SplashScreen, type SplashBootResult } from './components/splash/SplashScreen';
import { AppShell } from './components/layout/AppShell';
import { LoginPage } from './pages/LoginPage';
import { DashboardPage } from './pages/DashboardPage';
import { TradingModePage } from './pages/TradingModePage';
import { StrategiesPage } from './pages/StrategiesPage';
import { AiCenterPage } from './pages/AiCenterPage';
import { TradeHistoryPage, TradingPage } from './pages/TradingAndHistoryPages';
import { LotManagementPage, RiskManagementPage } from './pages/RiskAndLotPages';
import { BacktestingPage, VpsMonitorPage } from './pages/BacktestingAndMonitorPages';
import {
  NotificationsPage,
  ReportsPage,
  SettingsPage,
} from './pages/ReportsNotificationsSettingsPages';

const WARM_BOOT_KEY = 'dbs_trade_warm_boot';

export const App: React.FC = () => {
  const isWarmStart = sessionStorage.getItem(WARM_BOOT_KEY) === '1';
  const [booted, setBooted] = useState(false);
  const [user, setUser] = useState<UserProfile | null>(null);
  const [route, setRoute] = useState<NavRoute>('dashboard');

  const [dashboard, setDashboard] = useState<DashboardData | null>(null);
  const [selectedTf, setSelectedTf] = useState('M5');
  const [chartData, setChartData] = useState<MarketCandlesResponse | null>(null);
  const [aiUsage, setAiUsage] = useState<AIUsageStats | null>(null);
  const [aiCost, setAiCost] = useState<AICostStats | null>(null);
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);
  const [wsConnected, setWsConnected] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [actionBusy, setActionBusy] = useState(false);
  const [toast, setToast] = useState<{ msg: string; isError: boolean } | null>(null);

  const wsRef = useRef<DbsWebSocketManager | null>(null);
  const selectedTfRef = useRef(selectedTf);
  selectedTfRef.current = selectedTf;
  const chartReqSeqRef = useRef(0);

  const showToast = useCallback((msg: string, isError = false) => {
    setToast({ msg, isError });
    window.setTimeout(() => {
      setToast((curr) => (curr?.msg === msg ? null : curr));
    }, 4500);
  }, []);

  const refreshChart = useCallback(
    async (symbol?: string, tf?: string) => {
      const targetSymbol = symbol || dashboard?.active_symbol || 'XAUUSD';
      const targetTf = tf || selectedTfRef.current;
      const reqId = ++chartReqSeqRef.current;
      try {
        const res = await dbsApi.candles(targetSymbol, targetTf, 100);
        if (reqId === chartReqSeqRef.current && targetTf === selectedTfRef.current) {
          setChartData(res);
        }
      } catch {
        // Diagnostic state is rendered gracefully inside chart
      }
    },
    [dashboard?.active_symbol]
  );

  const refreshAll = useCallback(async () => {
    if (!user) return;
    setRefreshing(true);
    try {
      const [dash, usage, cost, notifs] = await Promise.all([
        dbsApi.dashboard(),
        dbsApi.aiUsage().catch(() => null),
        dbsApi.aiCost().catch(() => null),
        dbsApi.notifications().catch(() => []),
      ]);
      setDashboard(dash);
      if (usage) setAiUsage(usage);
      if (cost) setAiCost(cost);
      setNotifications(notifs);
      await refreshChart(dash.active_symbol, selectedTfRef.current);
    } catch (err) {
      showToast((err as Error).message, true);
    } finally {
      setRefreshing(false);
    }
  }, [user, refreshChart, showToast]);

  const refreshAllRef = useRef(refreshAll);
  refreshAllRef.current = refreshAll;

  const handleSplashReady = useCallback((res: SplashBootResult) => {
    sessionStorage.setItem(WARM_BOOT_KEY, '1');
    setUser(res.user);
    if (res.dashboard) setDashboard(res.dashboard);
    setBooted(true);
  }, []);

  // Manage WebSocket lifecycle when authenticated
  useEffect(() => {
    if (!user) {
      wsRef.current?.disconnect();
      wsRef.current = null;
      return;
    }
    void refreshAllRef.current();
    const mgr = new DbsWebSocketManager(
      (connected) => setWsConnected(connected),
      () => {
        void refreshAllRef.current();
      }
    );
    wsRef.current = mgr;
    mgr.connect();
    return () => {
      mgr.disconnect();
    };
  }, [user]);

  const handleSelectTimeframe = (tf: string) => {
    selectedTfRef.current = tf;
    setSelectedTf(tf);
    void refreshChart(dashboard?.active_symbol || 'XAUUSD', tf);
  };

  const handleStartAuto = async () => {
    setActionBusy(true);
    try {
      await dbsApi.startTrading();
      showToast('Auto Trading diaktifkan (terkonfirmasi backend).');
      await refreshAll();
    } catch (err) {
      showToast((err as Error).message, true);
    } finally {
      setActionBusy(false);
    }
  };

  const handleStopAuto = async () => {
    setActionBusy(true);
    try {
      await dbsApi.stopTrading();
      showToast('Entry baru dihentikan. SL/TP broker tetap melindungi posisi terbuka.');
      await refreshAll();
    } catch (err) {
      showToast((err as Error).message, true);
    } finally {
      setActionBusy(false);
    }
  };

  const handleLogout = async () => {
    try {
      await dbsApi.logout();
    } catch {
      // ignore
    }
    wsRef.current?.disconnect();
    clearTokens();
    setUser(null);
    setDashboard(null);
    setRoute('dashboard');
  };

  if (!booted) {
    return <SplashScreen warmStart={isWarmStart} onReady={handleSplashReady} />;
  }

  if (!user) {
    return (
      <LoginPage
        onAuthenticated={(u) => {
          setUser(u);
          setRoute('dashboard');
        }}
      />
    );
  }

  const unreadCount = notifications.filter((n) => !n.is_read).length;

  return (
    <>
      <AppShell
        currentRoute={route}
        onNavigate={setRoute}
        user={user}
        unreadNotifications={unreadCount}
        wsConnected={wsConnected}
        isRefreshing={refreshing}
        onRefresh={() => void refreshAll()}
        onLogout={() => void handleLogout()}
      >
        {dashboard?.risk_status?.is_risk_off && (
          <div className="mb-4 rounded-xl border-2 border-[#EA5B62] bg-[#EA5B62]/15 px-4 py-3 flex flex-wrap items-center justify-between gap-3">
            <div className="space-y-0.5 text-xs">
              <p className="font-display font-extrabold text-[#EA5B62] tracking-wide">
                RISK MANAGEMENT DISABLED — HIGH RISK — TRADE AT YOUR OWN RISK
              </p>
              <p className="text-[#F0F4F8]">
                RISK MANAGEMENT CHECKS DISABLED BY USER. Validasi teknis MT5, margin broker, &amp; Single Active Trade Cycle Lock tetap aktif.
              </p>
            </div>
            {route !== 'risk' && (
              <button
                type="button"
                onClick={() => setRoute('risk')}
                className="rounded-lg bg-[#EA5B62] px-3 py-1.5 text-[11px] font-extrabold text-white hover:bg-[#EA5B62]/90"
              >
                Kelola Risk Mode
              </button>
            )}
          </div>
        )}
        {route === 'dashboard' && (
          <DashboardPage
            dashboard={dashboard}
            chartData={chartData}
            aiUsage={aiUsage}
            aiCost={aiCost}
            selectedTimeframe={selectedTf}
            onSelectTimeframe={handleSelectTimeframe}
            onRefreshChart={() => void refreshChart()}
            wsConnected={wsConnected}
            onNavigate={setRoute}
            onStartAuto={() => void handleStartAuto()}
            onStopAuto={() => void handleStopAuto()}
            actionBusy={actionBusy}
          />
        )}
        {route === 'trading-mode' && (
          <TradingModePage onGlobalRefresh={() => void refreshAll()} onNotify={showToast} />
        )}
        {route === 'strategies' && (
          <StrategiesPage activeSymbol={dashboard?.active_symbol || 'XAUUSD'} onNotify={showToast} />
        )}
        {route === 'ai-center' && (
          <AiCenterPage onGlobalRefresh={() => void refreshAll()} onNotify={showToast} />
        )}
        {route === 'trading' && (
          <TradingPage
            dashboard={dashboard}
            chartData={chartData}
            selectedTimeframe={selectedTf}
            onSelectTimeframe={handleSelectTimeframe}
            onRefreshChart={() => void refreshChart()}
            wsConnected={wsConnected}
            onGlobalRefresh={() => void refreshAll()}
            onNotify={showToast}
          />
        )}
        {route === 'history' && <TradeHistoryPage onNotify={showToast} />}
        {route === 'risk' && (
          <RiskManagementPage onGlobalRefresh={() => void refreshAll()} onNotify={showToast} />
        )}
        {route === 'lot' && (
          <LotManagementPage onGlobalRefresh={() => void refreshAll()} onNotify={showToast} />
        )}
        {route === 'backtesting' && <BacktestingPage onNotify={showToast} />}
        {route === 'vps-monitor' && (
          <VpsMonitorPage onGlobalRefresh={() => void refreshAll()} onNotify={showToast} />
        )}
        {route === 'reports' && <ReportsPage onNotify={showToast} />}
        {route === 'notifications' && (
          <NotificationsPage notifications={notifications} onGlobalRefresh={() => void refreshAll()} />
        )}
        {route === 'settings' && (
          <SettingsPage user={user} onUserUpdated={setUser} onNotify={showToast} />
        )}
      </AppShell>

      {toast && (
        <div
          className={`fixed bottom-16 md:bottom-5 right-4 z-50 max-w-sm rounded-xl border px-4 py-3 text-xs font-semibold shadow-2xl ${
            toast.isError
              ? 'border-[#EA5B62]/60 bg-[#0B1422] text-[#EA5B62]'
              : 'border-[#16C784]/60 bg-[#0B1422] text-[#16C784]'
          }`}
        >
          {toast.msg}
        </div>
      )}
    </>
  );
};
