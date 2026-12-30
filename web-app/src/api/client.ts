import type {
  AIActiveConfig,
  AICostStats,
  AICredentialItem,
  AIModelItem,
  AIProviderItem,
  AIUsageStats,
  DashboardData,
  DealRecord,
  DualAIActionResult,
  DualAIAnalyzeResult,
  DualAIConfigPayload,
  DualAIModeStatus,
  DualAIRunRecord,
  FullAIAnalysisRecord,
  FullAIAnalyzeResult,
  FullAICustomPlaybook,
  FullAIModeConfigPayload,
  FullAIModeStatus,
  FullAIPromptPreviewResponse,
  MarketCandlesResponse,
  MT5StatusResponse,
  NotificationItem,
  PendingEvaluationRecord,
  PositionProtectionConfig,
  ReportsAnalyticsResponse,
  StrategyRecord,
  SystemHealth,
  TokenResponse,
  TradeCycleRecord,
  UserProfile,
} from '../types/api';

const DEFAULT_API_BASE =
  (import.meta.env.VITE_API_BASE_URL as string | undefined) ||
  'https://dbs-trade-backend-production.up.railway.app/api/v1';

const SESSION_ACCESS_KEY = 'dbs_trade_access_token';
const SESSION_REFRESH_KEY = 'dbs_trade_refresh_token';
const SERVER_URL_KEY = 'dbs_trade_server_url';
const DEVICE_ID_KEY = 'dbs_trade_device_id';

function getOrCreateDeviceId(isAndroid: boolean): string {
  try {
    const existing = localStorage.getItem(DEVICE_ID_KEY);
    if (existing && existing.length >= 12) return existing;
    const rand =
      typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
        ? crypto.randomUUID()
        : `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`;
    const id = `${isAndroid ? 'android' : 'web'}-${rand}`.slice(0, 64);
    localStorage.setItem(DEVICE_ID_KEY, id);
    return id;
  } catch {
    return `${isAndroid ? 'android' : 'web'}-${Date.now().toString(36)}`;
  }
}

interface NativeAndroidBridge {
  isNativeAndroid: () => boolean;
  hasSession: () => boolean;
  apiRequest: (reqId: string, path: string, method: string, body: string) => void;
  clearTokens: () => void;
  getApiBaseUrl: () => string | null;
  setApiBaseUrl: (url: string) => boolean;
  saveFile?: (filename: string, mimeType: string, content: string) => boolean;
}

declare global {
  interface Window {
    DbsNativeBridge?: NativeAndroidBridge;
    __dbsNativeHttpCallback?: (reqId: string, status: number, body: string, errorMsg: string) => void;
  }
}

function getNativeBridge(): NativeAndroidBridge | undefined {
  return typeof window !== 'undefined' ? window.DbsNativeBridge : undefined;
}

type PendingNativeReq = {
  resolve: (res: { status: number; body: string }) => void;
  reject: (err: ApiError) => void;
  timer: number;
};

const pendingNativeReqs = new Map<string, PendingNativeReq>();
let nativeReqSeq = 0;

if (typeof window !== 'undefined') {
  window.__dbsNativeHttpCallback = (reqId: string, status: number, body: string, errorMsg: string) => {
    const pending = pendingNativeReqs.get(reqId);
    if (!pending) return;
    pendingNativeReqs.delete(reqId);
    window.clearTimeout(pending.timer);
    if (errorMsg) {
      pending.reject(new ApiError(status || 0, errorMsg));
    } else {
      pending.resolve({ status, body });
    }
  };
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

function validateServerUrl(raw: string): string {
  const clean = raw.trim().replace(/\/+$/, '');
  let parsed: URL;
  try {
    parsed = new URL(clean);
  } catch {
    throw new Error('URL backend tidak valid.');
  }
  if (parsed.username || parsed.password) {
    throw new Error('URL backend tidak boleh mengandung kredensial.');
  }
  const isHttps = parsed.protocol === 'https:';
  const isLocalDev =
    import.meta.env.DEV &&
    parsed.protocol === 'http:' &&
    (parsed.hostname === 'localhost' || parsed.hostname === '127.0.0.1');
  if (!isHttps && !isLocalDev) {
    throw new Error('URL backend wajib menggunakan HTTPS (DBS-SEC-016).');
  }
  return clean;
}

export function getApiBaseUrl(): string {
  const bridge = getNativeBridge();
  const nativeUrl = bridge?.getApiBaseUrl();
  const normalizedNative =
    nativeUrl && !nativeUrl.includes('api.dbstrade.local') ? nativeUrl : null;
  const saved =
    normalizedNative || sessionStorage.getItem(SERVER_URL_KEY) || localStorage.getItem(SERVER_URL_KEY);
  if (saved) {
    try {
      return validateServerUrl(saved);
    } catch {
      // SEC-011: Reject tampered/non-HTTPS URL persisted in storage and fall back safely
      sessionStorage.removeItem(SERVER_URL_KEY);
      localStorage.removeItem(SERVER_URL_KEY);
    }
  }
  return DEFAULT_API_BASE.replace(/\/+$/, '');
}

export function setApiBaseUrl(url: string): boolean {
  const clean = validateServerUrl(url);
  const previous = getApiBaseUrl();
  const bridge = getNativeBridge();
  if (bridge?.isNativeAndroid?.()) {
    const ok = bridge.setApiBaseUrl(clean);
    if (!ok) {
      throw new Error('Host backend tidak termasuk dalam daftar host terpercaya APK.');
    }
  }
  localStorage.setItem(SERVER_URL_KEY, clean);
  sessionStorage.setItem(SERVER_URL_KEY, clean);
  const changed = previous !== clean;
  if (changed) {
    // SEC-011: Never reuse tokens across different backend origins
    clearTokens();
  }
  return changed;
}

export function getAccessToken(): string | null {
  const bridge = getNativeBridge();
  if (bridge?.isNativeAndroid?.()) {
    // DBS-SEC-005: Raw JWT tokens never leave Android Keystore/Kotlin; return sentinel for UI session checks
    return bridge.hasSession() ? '__NATIVE_MANAGED_SESSION__' : null;
  }
  return sessionStorage.getItem(SESSION_ACCESS_KEY);
}

export function getRefreshToken(): string | null {
  const bridge = getNativeBridge();
  if (bridge?.isNativeAndroid?.()) {
    return null;
  }
  return sessionStorage.getItem(SESSION_REFRESH_KEY);
}

export function saveTokens(tokens: TokenResponse): void {
  const bridge = getNativeBridge();
  if (bridge?.isNativeAndroid?.()) {
    // Handled natively in Kotlin SecureTokenStore during /auth/login and /auth/refresh
    return;
  }
  sessionStorage.setItem(SESSION_ACCESS_KEY, tokens.access_token);
  sessionStorage.setItem(SESSION_REFRESH_KEY, tokens.refresh_token);
}

export function clearTokens(): void {
  sessionStorage.removeItem(SESSION_ACCESS_KEY);
  sessionStorage.removeItem(SESSION_REFRESH_KEY);
  getNativeBridge()?.clearTokens();
}

export function downloadTextFile(filename: string, mimeType: string, content: string): void {
  const bridge = getNativeBridge();
  if (bridge?.saveFile) {
    bridge.saveFile(filename, mimeType, content);
    return;
  }
  const blob = new Blob([content], { type: `${mimeType};charset=utf-8;` });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

async function rawHttpCall(
  path: string,
  method: string,
  headers: Record<string, string>,
  body: string | undefined,
  timeoutMs: number
): Promise<{ status: number; body: string }> {
  const bridge = getNativeBridge();
  if (bridge?.isNativeAndroid?.()) {
    const reqId = `nat_${++nativeReqSeq}_${Date.now()}`;
    return new Promise((resolve, reject) => {
      const timer = window.setTimeout(() => {
        pendingNativeReqs.delete(reqId);
        reject(new ApiError(408, 'Request timed out contacting DBS TRADE backend'));
      }, timeoutMs);
      pendingNativeReqs.set(reqId, { resolve, reject, timer });
      try {
        bridge.apiRequest(reqId, path, method, body ?? '');
      } catch (e) {
        pendingNativeReqs.delete(reqId);
        window.clearTimeout(timer);
        reject(new ApiError(0, (e as Error).message || 'Native HTTP bridge error'));
      }
    });
  }

  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);
  try {
    const resp = await fetch(`${getApiBaseUrl()}${path}`, {
      method,
      headers,
      body,
      signal: controller.signal,
    });
    const text = await resp.text();
    return { status: resp.status, body: text };
  } catch (err) {
    if ((err as Error).name === 'AbortError') {
      throw new ApiError(408, 'Request timed out contacting DBS TRADE backend');
    }
    throw new ApiError(0, (err as Error).message || 'Network unavailable');
  } finally {
    window.clearTimeout(timer);
  }
}

let refreshPromise: Promise<boolean> | null = null;

async function refreshSessionTokens(): Promise<boolean> {
  if (getNativeBridge()?.isNativeAndroid?.()) {
    // Native bridge performs single-flight refresh automatically in Kotlin
    return false;
  }
  if (refreshPromise) return refreshPromise;
  const rt = getRefreshToken();
  if (!rt) return false;

  refreshPromise = (async () => {
    try {
      const res = await rawHttpCall(
        '/auth/refresh',
        'POST',
        { 'Content-Type': 'application/json' },
        JSON.stringify({ refresh_token: rt }),
        12000
      );
      if (res.status < 200 || res.status >= 300) {
        if (res.status === 401) clearTokens();
        return false;
      }
      const data = JSON.parse(res.body) as TokenResponse;
      saveTokens(data);
      return true;
    } catch {
      return false;
    } finally {
      refreshPromise = null;
    }
  })();

  return refreshPromise;
}

async function request<T>(
  path: string,
  options: RequestInit & { timeoutMs?: number; skipAuth?: boolean } = {}
): Promise<T> {
  const { timeoutMs = 15000, skipAuth = false, ...fetchInit } = options;
  const method = (fetchInit.method || 'GET').toUpperCase();
  const bodyStr = typeof fetchInit.body === 'string' ? fetchInit.body : undefined;

  const buildHeaders = (): Record<string, string> => {
    const headers: Record<string, string> = {
      'Content-Type': 'application/json',
      ...(fetchInit.headers as Record<string, string> | undefined),
    };
    if (!skipAuth && !getNativeBridge()?.isNativeAndroid?.()) {
      const token = getAccessToken();
      if (token) headers.Authorization = `Bearer ${token}`;
    }
    return headers;
  };

  let res = await rawHttpCall(path, method, buildHeaders(), bodyStr, timeoutMs);

  const isUnauthAuthEndpoint =
    path === '/auth/login' || path === '/auth/register' || path === '/auth/refresh';
  // BUG-006: Allow silent token refresh on /auth/ws-ticket and /auth/logout too
  if (res.status === 401 && !skipAuth && !isUnauthAuthEndpoint && !getNativeBridge()?.isNativeAndroid?.()) {
    const refreshed = await refreshSessionTokens();
    if (refreshed) {
      res = await rawHttpCall(path, method, buildHeaders(), bodyStr, timeoutMs);
    }
  }

  if (res.status < 200 || res.status >= 300) {
    let msg = `HTTP ${res.status}`;
    try {
      const errBody = JSON.parse(res.body);
      msg = errBody?.detail || errBody?.error?.message || msg;
    } catch {
      // non-JSON response
    }
    throw new ApiError(res.status, String(msg));
  }

  return JSON.parse(res.body) as T;
}

export const dbsApi = {
  health: () => request<SystemHealth>('/system/health', { skipAuth: true, timeoutMs: 10000 }),

  login: (email: string, password: string) => {
    const isAndroid = Boolean(getNativeBridge()?.isNativeAndroid?.());
    return request<TokenResponse>('/auth/login', {
      method: 'POST',
      skipAuth: true,
      body: JSON.stringify({
        email: email.trim(),
        password,
        device_identifier: getOrCreateDeviceId(isAndroid),
        device_name: isAndroid ? 'DBS TRADE Android PRO' : 'DBS TRADE Web PRO',
        platform: isAndroid ? 'ANDROID' : 'WEB',
        app_version: '2.2.4',
      }),
    });
  },

  register: (email: string, password: string, fullName: string, timezone: string) =>
    request<UserProfile>('/auth/register', {
      method: 'POST',
      skipAuth: true,
      body: JSON.stringify({ email: email.trim(), password, full_name: fullName.trim(), timezone }),
    }),

  logout: () =>
    request<{ status: string }>('/auth/logout', {
      method: 'POST',
      body: JSON.stringify({ refresh_token: getRefreshToken() }),
    }),

  wsTicket: () =>
    request<{ ticket: string; expires_in_seconds: number }>('/auth/ws-ticket', {
      method: 'POST',
      body: '{}',
    }),

  me: () => request<UserProfile>('/users/me'),
  updateMe: (payload: { full_name?: string; timezone?: string }) =>
    request<UserProfile>('/users/me', { method: 'PATCH', body: JSON.stringify(payload) }),

  accounts: () => request<Array<Record<string, unknown>>>('/accounts'),
  createAccount: (payload: {
    label: string;
    broker_name: string;
    account_number: string;
    server_name: string;
    environment?: 'DEMO' | 'LIVE';
    currency?: string;
    active_symbol?: string;
  }) => request<Record<string, unknown>>('/accounts', { method: 'POST', body: JSON.stringify(payload) }),
  activateLiveAccount: (
    accountId: string,
    payload: { confirm_live_risk_acknowledgement: boolean; confirmation_phrase: string }
  ) =>
    request<Record<string, unknown>>(`/accounts/${encodeURIComponent(accountId)}/activate-live`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  dashboard: () => request<DashboardData>('/dashboard'),

  candles: (symbol: string, timeframe: string, limit = 100) =>
    request<MarketCandlesResponse>(
      `/market-data/candles?symbol=${encodeURIComponent(symbol)}&timeframe=${encodeURIComponent(timeframe)}&limit=${limit}`
    ),

  tradingMode: () => request<Record<string, unknown>>('/trading/mode'),
  updateTradingMode: (payload: Record<string, unknown>) =>
    request<Record<string, unknown>>('/trading/mode', { method: 'PUT', body: JSON.stringify(payload) }),

  startTrading: () => request<Record<string, unknown>>('/trading/start', { method: 'POST', body: '{}' }),
  stopTrading: () => request<Record<string, unknown>>('/trading/stop', { method: 'POST', body: '{}' }),
  emergencyStop: (payload: {
    cancel_pending_orders: boolean;
    confirm_close_open_positions: boolean;
    reason: string;
  }) => request<Record<string, unknown>>('/trading/emergency-stop', { method: 'POST', body: JSON.stringify(payload) }),

  strategies: () => request<StrategyRecord[]>('/strategies'),
  createStrategy: (payload: Record<string, unknown>) =>
    request<Record<string, unknown>>('/strategies', { method: 'POST', body: JSON.stringify(payload) }),
  updateStrategy: (id: string, payload: Record<string, unknown>) =>
    request<Record<string, unknown>>(`/strategies/${id}`, { method: 'PUT', body: JSON.stringify(payload) }),
  duplicateStrategy: (id: string, name?: string) =>
    request<Record<string, unknown>>(`/strategies/${id}/duplicate`, {
      method: 'POST',
      body: JSON.stringify(name ? { name } : {}),
    }),
  enableStrategy: (id: string) =>
    request<Record<string, unknown>>(`/strategies/${id}/enable`, { method: 'POST', body: '{}' }),
  disableStrategy: (id: string) =>
    request<Record<string, unknown>>(`/strategies/${id}/disable`, { method: 'POST', body: '{}' }),
  deleteStrategy: (id: string) =>
    request<Record<string, unknown>>(`/strategies/${id}`, { method: 'DELETE' }),
  runBacktest: (strategyId: string, payload: Record<string, unknown>) =>
    request<Record<string, unknown>>(`/strategies/${strategyId}/backtest`, {
      method: 'POST',
      body: JSON.stringify(payload),
      timeoutMs: 30000,
    }),

  aiProviders: () => request<AIProviderItem[]>('/ai/providers'),
  aiCredentials: () => request<AICredentialItem[]>('/ai/credentials'),
  createAiCredential: (payload: {
    provider_slug: string;
    label: string;
    api_key: string;
    custom_base_url?: string | null;
  }) => request<AICredentialItem>('/ai/credentials', { method: 'POST', body: JSON.stringify(payload) }),
  deleteAiCredential: (id: string) => request<{ status: string }>(`/ai/credentials/${id}`, { method: 'DELETE' }),
  testAiConnection: (credentialId: string) =>
    request<{ ok: boolean; status: string; latency_ms: number; message: string }>('/ai/test-connection', {
      method: 'POST',
      body: JSON.stringify({ credential_id: credentialId }),
    }),
  aiModels: (providerSlug?: string) =>
    request<AIModelItem[]>(providerSlug ? `/ai/models?provider_slug=${encodeURIComponent(providerSlug)}` : '/ai/models'),
  refreshAiModels: (providerSlug: string, credentialId?: string | null) =>
    request<{
      provider_slug: string;
      source_type: string;
      models_synced: number;
      models?: Array<{ model_id: string; display_name: string }>;
    }>('/ai/models/refresh', {
      method: 'POST',
      body: JSON.stringify({ provider_slug: providerSlug, credential_id: credentialId }),
    }),
  aiActiveConfig: () => request<AIActiveConfig>('/ai/active-config'),
  updateAiActiveConfig: (payload: Partial<AIActiveConfig>) =>
    request<AIActiveConfig>('/ai/active-config', { method: 'PUT', body: JSON.stringify(payload) }),
  aiUsage: () => request<AIUsageStats>('/ai/usage'),
  aiCost: () => request<AICostStats>('/ai/cost'),
  fullAiStatus: () => request<FullAIModeStatus>('/ai/full-mode/status'),
  fullAiPromptPreview: (draft?: FullAICustomPlaybook) =>
    draft
      ? request<FullAIPromptPreviewResponse>('/ai/full-mode/prompt-preview', {
          method: 'POST',
          body: JSON.stringify(draft),
        })
      : request<FullAIPromptPreviewResponse>('/ai/full-mode/prompt-preview'),
  updateFullAiConfig: (payload: FullAIModeConfigPayload) =>
    request<Record<string, unknown>>('/ai/full-mode/config', {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  runFullAiAnalyze: () =>
    request<FullAIAnalyzeResult>('/ai/full-mode/analyze', {
      method: 'POST',
      body: '{}',
      timeoutMs: 90000,
    }),
  fullAiHistory: (limit = 20) => request<FullAIAnalysisRecord[]>(`/ai/full-mode/history?limit=${limit}`),
  clearFullAiHistory: (scope: 'all' | 'analyses' | 'pending_evaluations' = 'all') =>
    request<{ status: string; deleted_analyses: number; deleted_pending_evaluations: number }>(
      `/ai/full-mode/history?scope=${scope}`,
      { method: 'DELETE' }
    ),
  pendingEvaluations: (limit = 20) =>
    request<PendingEvaluationRecord[]>(`/ai/full-mode/pending-evaluations?limit=${limit}`),

  // v2.1.0 Dual-AI Institutional Intelligence API
  dualAiStatus: () => request<DualAIModeStatus>('/ai/dual-mode/status'),
  updateDualAiConfig: (payload: DualAIConfigPayload) =>
    request<DualAIModeStatus>('/ai/dual-mode/config', {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  runDualAiAnalyze: () =>
    request<DualAIAnalyzeResult>('/ai/dual-mode/analyze', {
      method: 'POST',
      body: '{}',
      timeoutMs: 95000,
    }),
  dualAiHistory: (limit = 25) => request<DualAIRunRecord[]>(`/ai/dual-mode/history?limit=${limit}`),
  clearDualAiHistory: () =>
    request<{ status: string; deleted_runs: number }>('/ai/dual-mode/history', { method: 'DELETE' }),
  approveDualAiRun: (runId: string) =>
    request<DualAIActionResult>(`/ai/dual-mode/runs/${encodeURIComponent(runId)}/approve`, {
      method: 'POST',
      body: '{}',
      timeoutMs: 30000,
    }),
  rejectDualAiRun: (runId: string) =>
    request<DualAIActionResult>(`/ai/dual-mode/runs/${encodeURIComponent(runId)}/reject`, {
      method: 'POST',
      body: '{}',
    }),

  riskSettings: () => request<Record<string, unknown>>('/risk/settings'),
  updateRiskSettings: (payload: Record<string, unknown>) =>
    request<Record<string, unknown>>('/risk/settings', { method: 'PUT', body: JSON.stringify(payload) }),
  riskModes: () => request<Record<string, unknown>>('/risk/modes'),
  selectRiskMode: (payload: {
    risk_mode: string;
    apply_preset?: boolean;
    acknowledge_aggressive?: boolean;
    acknowledge_off?: boolean;
    parameter_states?: Record<string, boolean>;
  }) => request<Record<string, unknown>>('/risk/mode', { method: 'POST', body: JSON.stringify(payload) }),
  riskEffective: () => request<Record<string, unknown>>('/risk/effective'),
  riskAudit: () => request<Array<Record<string, unknown>>>('/risk/audit'),

  lotSettings: (previewEntry?: number, previewSl?: number) => {
    const qs =
      previewEntry && previewSl ? `?preview_entry=${previewEntry}&preview_sl=${previewSl}` : '';
    return request<Record<string, unknown>>(`/lot/settings${qs}`);
  },
  updateLotSettings: (payload: Record<string, unknown>) =>
    request<Record<string, unknown>>('/lot/settings', { method: 'PUT', body: JSON.stringify(payload) }),

  signals: () => request<Array<Record<string, unknown>>>('/signals'),
  orders: () => request<Array<Record<string, unknown>>>('/orders'),
  positions: () => request<Array<Record<string, unknown>>>('/positions'),
  history: (includeBeforeReset = false) =>
    request<DealRecord[]>(includeBeforeReset ? '/history?include_before_reset=true' : '/history'),
  tradeCycles: () => request<TradeCycleRecord[]>('/trade-cycles'),
  resolveErrorLock: (cycleId: string) =>
    request<Record<string, unknown>>(`/trade-cycles/${cycleId}/resolve-error-lock`, { method: 'POST' }),

  mt5Status: () => request<MT5StatusResponse>('/mt5/status'),
  mt5Connect: () =>
    request<{ account_id: string; ea_client_id: string; ea_client_secret_once: string; warning: string }>(
      '/mt5/connect',
      { method: 'POST', body: '{}' }
    ),
  mt5Disconnect: () => request<Record<string, unknown>>('/mt5/disconnect', { method: 'POST', body: '{}' }),

  reportsAnalytics: async (days = 30, includeBeforeReset = false): Promise<ReportsAnalyticsResponse> => {
    try {
      const qs = includeBeforeReset ? `&include_before_reset=true` : '';
      return await request<ReportsAnalyticsResponse>(`/reports/analytics?days=${days}${qs}`);
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) {
        // Backward-compatible fallback for v1.1.0 backend: compute real stats strictly from MT5 closed deals
        const deals = await request<DealRecord[]>('/history');
        const cutoffMs = Date.now() - days * 86_400_000;
        const closed = deals
          .filter(
            (d) =>
              (d.entry_type === 'OUT' || d.entry_type === 'INOUT') &&
              new Date(d.deal_time_utc).getTime() >= cutoffMs
          )
          .sort((a, b) => new Date(a.deal_time_utc).getTime() - new Date(b.deal_time_utc).getTime());

        let grossProfit = 0;
        let grossLoss = 0;
        let wins = 0;
        let losses = 0;
        let cum = 0;
        let peak = 0;
        let maxDd = 0;
        const equityCurve: Array<{ time_utc: string; cumulative_pl: number }> = [];
        const daily = new Map<string, { date: string; trades: number; net_profit: number }>();

        for (const d of closed) {
          const pnl = Number((d.profit + d.commission + d.swap + (d.fee ?? 0)).toFixed(2));
          if (pnl > 0) {
            wins += 1;
            grossProfit += pnl;
          } else if (pnl < 0) {
            losses += 1;
            grossLoss += Math.abs(pnl);
          }
          cum = Number((cum + pnl).toFixed(2));
          if (cum > peak) peak = cum;
          if (peak > 0 && cum < peak) {
            maxDd = Math.max(maxDd, ((peak - cum) / peak) * 100);
          }
          equityCurve.push({ time_utc: d.deal_time_utc, cumulative_pl: cum });
          const dayKey = d.deal_time_utc.slice(0, 10);
          const entry = daily.get(dayKey) || { date: dayKey, trades: 0, net_profit: 0 };
          entry.trades += 1;
          entry.net_profit = Number((entry.net_profit + pnl).toFixed(2));
          daily.set(dayKey, entry);
        }

        const total = closed.length;
        const net = Number((grossProfit - grossLoss).toFixed(2));
        return {
          window_days: days,
          total_trades: total,
          winning_trades: wins,
          losing_trades: losses,
          win_rate_pct: total > 0 ? Number(((wins / total) * 100).toFixed(2)) : 0,
          gross_profit: Number(grossProfit.toFixed(2)),
          gross_loss: Number(grossLoss.toFixed(2)),
          net_profit: net,
          profit_factor:
            grossLoss > 0
              ? Number((grossProfit / grossLoss).toFixed(2))
              : grossProfit > 0
                ? 999.99
                : 0,
          max_drawdown_pct: Number(maxDd.toFixed(2)),
          average_win: wins > 0 ? Number((grossProfit / wins).toFixed(2)) : 0,
          average_loss: losses > 0 ? Number((-grossLoss / losses).toFixed(2)) : 0,
          equity_curve: equityCurve,
          daily_breakdown: Array.from(daily.values()).sort((a, b) => a.date.localeCompare(b.date)),
        };
      }
      throw err;
    }
  },
  notifications: () => request<NotificationItem[]>('/notifications'),
  markNotificationRead: (id: string) =>
    request<{ status: string }>(`/notifications/${id}/read`, { method: 'POST' }),
  markAllNotificationsRead: () =>
    request<{ status: string; marked_read: number }>('/notifications/read-all', { method: 'POST' }),
  deleteNotification: (id: string) =>
    request<{ status: string }>(`/notifications/${id}`, { method: 'DELETE' }),
  clearAllNotifications: () =>
    request<{ status: string; deleted: number }>('/notifications', { method: 'DELETE' }),
  resetReportsAnalytics: () =>
    request<{ status: string; account_id: string; analytics_reset_at: string }>('/reports/analytics/reset', {
      method: 'POST',
      body: '{}',
    }),
  restoreReportsAnalytics: () =>
    request<{ status: string; account_id: string; analytics_reset_at: null }>('/reports/analytics/restore', {
      method: 'POST',
      body: '{}',
    }),
  positionProtection: () => request<PositionProtectionConfig>('/trading/protection'),
  updatePositionProtection: (payload: PositionProtectionConfig) =>
    request<PositionProtectionConfig>('/trading/protection', {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  auditLogs: () => request<Array<Record<string, unknown>>>('/audit-logs'),
  devices: () => request<Array<Record<string, unknown>>>('/devices'),
  revokeDevice: (id: string) => request<{ status: string }>(`/devices/${id}`, { method: 'DELETE' }),
};

export class DbsWebSocketManager {
  private ws: WebSocket | null = null;
  private retryAttempt = 0;
  private retryTimer: number | null = null;
  private intentionallyClosed = false;
  private onStatus: (connected: boolean) => void;
  private onEvent: (evt: { event: string; payload: unknown }) => void;

  constructor(
    onStatus: (connected: boolean) => void,
    onEvent: (evt: { event: string; payload: unknown }) => void
  ) {
    this.onStatus = onStatus;
    this.onEvent = onEvent;
  }

  connect(): void {
    const token = getAccessToken();
    if (!token) {
      this.onStatus(false);
      return;
    }
    this.intentionallyClosed = false;
    this.cleanupSocket();

    // DBS-SEC-014: Use short-lived single-use WS ticket so JWT never appears in WebSocket URL query strings
    void dbsApi
      .wsTicket()
      .then(({ ticket }) => {
        if (this.intentionallyClosed) return;
        const wsBase = getApiBaseUrl()
          .replace(/^https:\/\//, 'wss://')
          .replace(/^http:\/\//, 'ws://');

        const socket = new WebSocket(`${wsBase}/ws?ticket=${encodeURIComponent(ticket)}`);
        this.ws = socket;

        socket.onopen = () => {
          this.retryAttempt = 0;
          this.onStatus(true);
        };

        socket.onmessage = (msg) => {
          try {
            const parsed = JSON.parse(msg.data);
            if (parsed && typeof parsed.event === 'string') {
              this.onEvent(parsed);
            }
          } catch {
            // ignore ping/pong text
          }
        };

        socket.onclose = () => {
          this.onStatus(false);
          if (!this.intentionallyClosed) this.scheduleReconnect();
        };

        socket.onerror = () => {
          this.onStatus(false);
        };
      })
      .catch(() => {
        this.onStatus(false);
        if (!this.intentionallyClosed) this.scheduleReconnect();
      });
  }

  private scheduleReconnect(): void {
    if (this.retryTimer) window.clearTimeout(this.retryTimer);
    const delayMs = Math.min(30000, 1500 * Math.pow(2, this.retryAttempt));
    this.retryAttempt = Math.min(this.retryAttempt + 1, 6);
    this.retryTimer = window.setTimeout(() => this.connect(), delayMs);
  }

  private cleanupSocket(): void {
    if (this.ws) {
      this.ws.onclose = null;
      this.ws.onerror = null;
      this.ws.onmessage = null;
      this.ws.close();
      this.ws = null;
    }
  }

  disconnect(): void {
    this.intentionallyClosed = true;
    if (this.retryTimer) window.clearTimeout(this.retryTimer);
    this.cleanupSocket();
    this.onStatus(false);
  }
}
