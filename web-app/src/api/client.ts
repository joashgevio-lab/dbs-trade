import type {
  AIActiveConfig,
  AICostStats,
  AICredentialItem,
  AIModelItem,
  AIProviderItem,
  AIUsageStats,
  DashboardData,
  DealRecord,
  MarketCandlesResponse,
  MT5StatusResponse,
  NotificationItem,
  ReportsAnalyticsResponse,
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

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export function getApiBaseUrl(): string {
  const saved = sessionStorage.getItem(SERVER_URL_KEY) || localStorage.getItem(SERVER_URL_KEY);
  return (saved || DEFAULT_API_BASE).replace(/\/+$/, '');
}

export function setApiBaseUrl(url: string): void {
  const clean = url.trim().replace(/\/+$/, '');
  localStorage.setItem(SERVER_URL_KEY, clean);
  sessionStorage.setItem(SERVER_URL_KEY, clean);
}

export function getAccessToken(): string | null {
  return sessionStorage.getItem(SESSION_ACCESS_KEY);
}

export function getRefreshToken(): string | null {
  return sessionStorage.getItem(SESSION_REFRESH_KEY);
}

export function saveTokens(tokens: TokenResponse): void {
  sessionStorage.setItem(SESSION_ACCESS_KEY, tokens.access_token);
  sessionStorage.setItem(SESSION_REFRESH_KEY, tokens.refresh_token);
}

export function clearTokens(): void {
  sessionStorage.removeItem(SESSION_ACCESS_KEY);
  sessionStorage.removeItem(SESSION_REFRESH_KEY);
}

let refreshPromise: Promise<boolean> | null = null;

async function refreshSessionTokens(): Promise<boolean> {
  if (refreshPromise) return refreshPromise;
  const rt = getRefreshToken();
  if (!rt) return false;

  refreshPromise = (async () => {
    try {
      const resp = await fetch(`${getApiBaseUrl()}/auth/refresh`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ refresh_token: rt }),
      });
      if (!resp.ok) {
        if (resp.status === 401) clearTokens();
        return false;
      }
      const data = (await resp.json()) as TokenResponse;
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
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);

  const buildHeaders = (): HeadersInit => {
    const headers: Record<string, string> = {
      'Content-Type': 'application/json',
      ...(fetchInit.headers as Record<string, string> | undefined),
    };
    if (!skipAuth) {
      const token = getAccessToken();
      if (token) headers.Authorization = `Bearer ${token}`;
    }
    return headers;
  };

  try {
    let resp = await fetch(`${getApiBaseUrl()}${path}`, {
      ...fetchInit,
      headers: buildHeaders(),
      signal: controller.signal,
    });

    if (resp.status === 401 && !skipAuth && !path.startsWith('/auth/')) {
      const refreshed = await refreshSessionTokens();
      if (refreshed) {
        resp = await fetch(`${getApiBaseUrl()}${path}`, {
          ...fetchInit,
          headers: buildHeaders(),
          signal: controller.signal,
        });
      }
    }

    if (!resp.ok) {
      let msg = `HTTP ${resp.status}`;
      try {
        const errBody = await resp.json();
        msg = errBody?.detail || errBody?.error?.message || msg;
      } catch {
        // non-JSON response
      }
      throw new ApiError(resp.status, String(msg));
    }

    return (await resp.json()) as T;
  } catch (err) {
    if (err instanceof ApiError) throw err;
    if ((err as Error).name === 'AbortError') {
      throw new ApiError(408, 'Request timed out contacting DBS TRADE backend');
    }
    throw new ApiError(0, (err as Error).message || 'Network unavailable');
  } finally {
    window.clearTimeout(timer);
  }
}

export const dbsApi = {
  health: () => request<SystemHealth>('/system/health', { skipAuth: true, timeoutMs: 10000 }),

  login: (email: string, password: string) =>
    request<TokenResponse>('/auth/login', {
      method: 'POST',
      skipAuth: true,
      body: JSON.stringify({
        email: email.trim(),
        password,
        device_identifier: `web-${navigator.userAgent.slice(0, 48)}`,
        device_name: 'DBS TRADE Web PRO',
        platform: 'WEB',
        app_version: '2.0.0',
      }),
    }),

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

  me: () => request<UserProfile>('/users/me'),
  updateMe: (payload: { full_name?: string; timezone?: string }) =>
    request<UserProfile>('/users/me', { method: 'PATCH', body: JSON.stringify(payload) }),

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

  strategies: () => request<Array<Record<string, unknown>>>('/strategies'),
  createStrategy: (payload: Record<string, unknown>) =>
    request<Record<string, unknown>>('/strategies', { method: 'POST', body: JSON.stringify(payload) }),
  updateStrategy: (id: string, payload: Record<string, unknown>) =>
    request<Record<string, unknown>>(`/strategies/${id}`, { method: 'PUT', body: JSON.stringify(payload) }),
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
    request<{ provider_slug: string; source_type: string; models_synced: number }>('/ai/models/refresh', {
      method: 'POST',
      body: JSON.stringify({ provider_slug: providerSlug, credential_id: credentialId }),
    }),
  aiActiveConfig: () => request<AIActiveConfig>('/ai/active-config'),
  updateAiActiveConfig: (payload: Partial<AIActiveConfig>) =>
    request<AIActiveConfig>('/ai/active-config', { method: 'PUT', body: JSON.stringify(payload) }),
  aiUsage: () => request<AIUsageStats>('/ai/usage'),
  aiCost: () => request<AICostStats>('/ai/cost'),

  riskSettings: () => request<Record<string, unknown>>('/risk/settings'),
  updateRiskSettings: (payload: Record<string, unknown>) =>
    request<Record<string, unknown>>('/risk/settings', { method: 'PUT', body: JSON.stringify(payload) }),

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
  history: () => request<DealRecord[]>('/history'),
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

  reportsAnalytics: (days = 30) => request<ReportsAnalyticsResponse>(`/reports/analytics?days=${days}`),
  notifications: () => request<NotificationItem[]>('/notifications'),
  markNotificationRead: (id: string) =>
    request<{ status: string }>(`/notifications/${id}/read`, { method: 'POST' }),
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

    const wsBase = getApiBaseUrl()
      .replace(/^https:\/\//, 'wss://')
      .replace(/^http:\/\//, 'ws://');

    const socket = new WebSocket(`${wsBase}/ws?token=${encodeURIComponent(token)}`);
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
