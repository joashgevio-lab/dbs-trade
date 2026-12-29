import React, { useCallback, useEffect, useRef, useState } from 'react';
import { ShieldAlert } from 'lucide-react';
import { ApiError, clearTokens, dbsApi, DbsWebSocketManager } from './api/client';
import type {
  AICostStats,
  AIUsageStats,
  DashboardData,
  MarketCandlesResponse,
  NavRoute,
  NotificationItem,
  UserProfile,
} from './types/api';
import { AppErrorBoundary } from './components/ui';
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

interface HistoryNavState {
  dbsRoute: NavRoute;
  navKey: string;
  settingsTab: 'general' | 'security';
}

export const App: React.FC = () => {
  const isWarmStart = sessionStorage.getItem(WARM_BOOT_KEY) === '1';
  const [booted, setBooted] = useState(false);
  const [user, setUser] = useState<UserProfile | null>(null);
  const [route, setRoute] = useState<NavRoute>('dashboard');
  const [activeNavKey, setActiveNavKey] = useState<string>('dashboard');
  const [settingsTab, setSettingsTab] = useState<'general' | 'security'>('general');

  const [dashboard, setDashboard] = useState<DashboardData | null>(null);
  const [lastSyncedAt, setLastSyncedAt] = useState<Date | null>(null);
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
  const toastTimerRef = useRef<number | null>(null);
  const lastWsRefreshRef = useRef<number>(0);

  const showToast = useCallback((msg: string, isError = false) => {
    setToast({ msg, isError });
    if (toastTimerRef.current) window.clearTimeout(toastTimerRef.current);
    toastTimerRef.current = window.setTimeout(() => {
      setToast((curr) => (curr?.msg === msg ? null : curr));
    }, 4500);
  }, []);

  // Synchronize SPA navigation with browser/Android WebView history stack (prevents Back closing app directly)
  const navigateTo = useCallback(
    (
      nextRoute: NavRoute,
      opts?: { settingsTab?: 'general' | 'security'; navKey?: string; replace?: boolean }
    ) => {
      const nextSettingsTab = opts?.settingsTab ?? (nextRoute === 'settings' ? 'general' : settingsTab);
      const nextKey =
        opts?.navKey ??
        (nextRoute === 'settings' && nextSettingsTab === 'security' ? 'security-devices' : nextRoute);

      setRoute(nextRoute);
      setActiveNavKey(nextKey);
      if (opts?.settingsTab) setSettingsTab(opts.settingsTab);

      if (typeof window !== 'undefined' && window.history) {
        const state: HistoryNavState = {
          dbsRoute: nextRoute,
          navKey: nextKey,
          settingsTab: nextSettingsTab,
        };
        try {
          if (opts?.replace) {
            window.history.replaceState(state, '', `#${nextKey}`);
          } else {
            window.history.pushState(state, '', `#${nextKey}`);
          }
        } catch {
          // Ignore restricted history APIs
        }
      }
    },
    [settingsTab]
  );

  useEffect(() => {
    if (!user) return;
    const initial: HistoryNavState = {
      dbsRoute: 'dashboard',
      navKey: 'dashboard',
      settingsTab: 'general',
    };
    try {
      window.history.replaceState(initial, '', '#dashboard');
    } catch {
      // ignore
    }

    const onPopState = (ev: PopStateEvent) => {
      const st = ev.state as HistoryNavState | null;
      if (st?.dbsRoute) {
        setRoute(st.dbsRoute);
        setActiveNavKey(st.navKey || st.dbsRoute);
        if (st.settingsTab) setSettingsTab(st.settingsTab);
      } else {
        setRoute('dashboard');
        setActiveNavKey('dashboard');
      }
    };
    window.addEventListener('popstate', onPopState);
    return () => window.removeEventListener('popstate', onPopState);
  }, [user]);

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
        // Diagnostic state is rendered honestly inside chart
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
      setLastSyncedAt(new Date());
      if (usage) setAiUsage(usage);
      if (cost) setAiCost(cost);
      setNotifications(notifs);
      await refreshChart(dash.active_symbol, selectedTfRef.current);
    } catch (err) {
      // BUG-029: On terminal 401 after refresh fails, cleanly log out to Login screen
      if (err instanceof ApiError && err.status === 401) {
        wsRef.current?.disconnect();
        clearTokens();
        setUser(null);
        setDashboard(null);
        showToast('Sesi login telah berakhir. Silakan login kembali.', true);
        return;
      }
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
    if (res.dashboard) {
      setDashboard(res.dashboard);
      setLastSyncedAt(new Date());
    }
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
      (evt) => {
        // BUG-025: Patch ea_heartbeat in-place instead of triggering a 9-request refreshAll() storm every 10s!
        if (evt.event === 'ea_heartbeat' && evt.payload && typeof evt.payload === 'object') {
          const p = evt.payload as Record<string, unknown>;
          setDashboard((prev) => {
            if (!prev || !prev.has_account) return prev;
            return {
              ...prev,
              vps_ea_status:
                typeof p.connection_status === 'string' ? p.connection_status : prev.vps_ea_status,
              last_heartbeat_utc: new Date().toISOString(),
              account_metrics: {
                ...prev.account_metrics,
                balance: typeof p.balance === 'number' ? p.balance : prev.account_metrics.balance,
                equity: typeof p.equity === 'number' ? p.equity : prev.account_metrics.equity,
                current_spread_points:
                  typeof p.spread_points === 'number'
                    ? p.spread_points
                    : prev.account_metrics.current_spread_points,
              },
            };
          });
          setLastSyncedAt(new Date());
          return;
        }
        const nowMs = Date.now();
        if (nowMs - lastWsRefreshRef.current >= 2000) {
          lastWsRefreshRef.current = nowMs;
          void refreshAllRef.current();
        }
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
    if (actionBusy) return;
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
    if (actionBusy) return;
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
    setActiveNavKey('dashboard');
    try {
      window.history.replaceState(null, '', '#login');
    } catch {
      // ignore
    }
  };

  if (!booted) {
    return (
      <AppErrorBoundary>
        <SplashScreen warmStart={isWarmStart} onReady={handleSplashReady} />
      </AppErrorBoundary>
    );
  }

  if (!user) {
    return (
      <AppErrorBoundary>
        <LoginPage
          onAuthenticated={(u) => {
            setUser(u);
            setRoute('dashboard');
            setActiveNavKey('dashboard');
          }}
        />
      </AppErrorBoundary>
    );
  }

  const unreadCount = notifications.filter((n) => !n.is_read).length;

  return (
    <AppErrorBoundary>
      <AppShell
        currentRoute={route}
        activeNavKey={activeNavKey}
        onNavigate={(nextRoute, opts) => navigateTo(nextRoute, opts)}
        user={user}
        dashboard={dashboard}
        lastBid={chartData?.current_bid}
        lastAsk={chartData?.current_ask}
        lastSyncedAt={lastSyncedAt}
        unreadNotifications={unreadCount}
        wsConnected={wsConnected}
        isRefreshing={refreshing}
        onRefresh={() => void refreshAll()}
        onLogout={() => void handleLogout()}
      >
        {/* Persistent Slim High-Contrast Risk Management OFF Safety Bar */}
        {dashboard?.risk_status?.is_risk_off && (
          <div
            role="alert"
            className="mb-3 rounded-xl border border-[#F0525A]/75 bg-gradient-to-r from-[#F0525A]/18 via-[#F0525A]/10 to-[#0A111E] px-3.5 py-2 flex flex-wrap items-center justify-between gap-2.5"
          >
            <div className="flex items-center gap-2 min-w-0 text-xs">
              <ShieldAlert className="h-4 w-4 text-[#F0525A] shrink-0" />
              <p className="truncate sm:whitespace-normal">
                <strong className="font-display font-extrabold text-[#F0525A] tracking-wide mr-1.5">
                  RISK MANAGEMENT OFF — HIGH RISK:
                </strong>
                <span className="text-[#EEF3F9]/90">
                  Batas risiko strategi dinonaktifkan pengguna. Validasi teknis MT5 &amp; Single Cycle Lock tetap aktif.
                </span>
              </p>
            </div>
            {route !== 'risk' && (
              <button
                type="button"
                onClick={() => navigateTo('risk')}
                className="shrink-0 rounded-lg bg-[#F0525A] px-3 py-1 text-[11px] font-extrabold text-white hover:bg-[#E0434B] transition cursor-pointer"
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
            onNavigate={(r) => navigateTo(r)}
            onStartAuto={() => void handleStartAuto()}
            onStopAuto={() => void handleStopAuto()}
            onGlobalRefresh={() => void refreshAll()}
            onNotify={showToast}
            actionBusy={actionBusy}
          />
        )}
        {route === 'trading-mode' && (
          <TradingModePage
            marketExecutionActive={Boolean(dashboard?.full_ai_mode?.market_execution_active)}
            onGlobalRefresh={() => void refreshAll()}
            onNotify={showToast}
          />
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
        {route === 'history' && (
          <TradeHistoryPage
            analyticsResetAt={dashboard?.performance_30d?.analytics_reset_at ?? null}
            onGlobalRefresh={() => void refreshAll()}
            onNotify={showToast}
          />
        )}
        {route === 'risk' && (
          <RiskManagementPage onGlobalRefresh={() => void refreshAll()} onNotify={showToast} />
        )}
        {route === 'lot' && (
          <LotManagementPage
            liveBid={chartData?.current_bid ?? dashboard?.account_metrics?.current_bid}
            onGlobalRefresh={() => void refreshAll()}
            onNotify={showToast}
          />
        )}
        {route === 'backtesting' && (
          <BacktestingPage activeSymbol={dashboard?.active_symbol || 'XAUUSD'} onNotify={showToast} />
        )}
        {route === 'vps-monitor' && (
          <VpsMonitorPage onGlobalRefresh={() => void refreshAll()} onNotify={showToast} />
        )}
        {route === 'reports' && (
          <ReportsPage onGlobalRefresh={() => void refreshAll()} onNotify={showToast} />
        )}
        {route === 'notifications' && (
          <NotificationsPage
            notifications={notifications}
            onGlobalRefresh={() => void refreshAll()}
            onNotify={showToast}
          />
        )}
        {route === 'settings' && (
          <SettingsPage
            key={settingsTab}
            user={user}
            dashboard={dashboard}
            initialTab={settingsTab}
            onUserUpdated={setUser}
            onGlobalRefresh={() => void refreshAll()}
            onServerUrlChanged={() => void handleLogout()}
            onNotify={showToast}
          />
        )}
      </AppShell>

      {toast && (
        <div
          role="status"
          aria-live="polite"
          className={`fixed bottom-16 md:bottom-5 right-4 z-50 max-w-sm rounded-xl border px-4 py-3 text-xs font-semibold shadow-2xl ${
            toast.isError
              ? 'border-[#F0525A]/65 bg-[#0A111E] text-[#F0525A]'
              : 'border-[#16C784]/60 bg-[#0A111E] text-[#16C784]'
          }`}
        >
          {toast.msg}
        </div>
      )}
    </AppErrorBoundary>
  );
};
