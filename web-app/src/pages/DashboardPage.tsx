import React, { useEffect, useMemo, useState } from 'react';
import {
  Activity,
  AlertOctagon,
  AlertTriangle,
  ArrowDownRight,
  ArrowUpRight,
  BarChart3,
  BrainCircuit,
  Calendar,
  CheckCircle2,
  Lock,
  PauseCircle,
  PlayCircle,
  ShieldCheck,
  Sparkles,
  Target,
  TrendingDown,
  TrendingUp,
  Unlock,
  Wallet,
} from 'lucide-react';
import { dbsApi } from '../api/client';
import type {
  AICostStats,
  AIUsageStats,
  DashboardData,
  DealRecord,
  MarketCandlesResponse,
  NavRoute,
  TradeCycleRecord,
} from '../types/api';
import { LightweightXauChart } from '../components/chart/LightweightXauChart';
import {
  AlertBanner,
  Button,
  ConfirmModal,
  EmptyState,
  MetricTile,
  PageSkeleton,
  SectionHeader,
  SegmentedTabs,
  StatusPill,
  SurfaceCard,
} from '../components/ui';

interface DashboardPageProps {
  dashboard: DashboardData | null;
  chartData: MarketCandlesResponse | null;
  aiUsage: AIUsageStats | null;
  aiCost: AICostStats | null;
  selectedTimeframe: string;
  onSelectTimeframe: (tf: string) => void;
  onRefreshChart: () => void;
  wsConnected: boolean;
  onNavigate: (route: NavRoute) => void;
  onStartAuto: () => void;
  onStopAuto: () => void;
  onGlobalRefresh: () => void;
  onNotify: (msg: string, isError?: boolean) => void;
  actionBusy: boolean;
}

const fmtUsd = (v: number | null | undefined, showPlus = false) => {
  if (v == null) return '—';
  const sign = v < 0 ? '-' : showPlus && v > 0 ? '+' : '';
  return `${sign}$${Math.abs(v).toLocaleString('en-US', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
};

const fmtNum = (v: number | null | undefined, decimals = 2) =>
  v == null
    ? '—'
    : v.toLocaleString('en-US', {
        minimumFractionDigits: decimals,
        maximumFractionDigits: decimals,
      });

type OpsTab = 'positions' | 'pending' | 'history' | 'logs';

export const DashboardPage: React.FC<DashboardPageProps> = ({
  dashboard,
  chartData,
  aiUsage,
  aiCost,
  selectedTimeframe,
  onSelectTimeframe,
  onRefreshChart,
  wsConnected,
  onNavigate,
  onStartAuto,
  onStopAuto,
  onGlobalRefresh,
  onNotify,
  actionBusy,
}) => {
  const [opsTab, setOpsTab] = useState<OpsTab>('positions');
  const [positions, setPositions] = useState<Array<Record<string, unknown>>>([]);
  const [orders, setOrders] = useState<Array<Record<string, unknown>>>([]);
  const [deals, setDeals] = useState<DealRecord[]>([]);
  const [cycles, setCycles] = useState<TradeCycleRecord[]>([]);
  const [opsLoaded, setOpsLoaded] = useState(false);

  // Explicit Emergency Stop Confirmation Modal (same strict 2-step contract as TradingPage)
  const [emgModal, setEmgModal] = useState(false);
  const [emgCancelPending, setEmgCancelPending] = useState(true);
  const [emgClosePositions, setEmgClosePositions] = useState(false);
  const [emgBusy, setEmgBusy] = useState(false);

  useEffect(() => {
    let active = true;
    if (!dashboard || !dashboard.has_account) return;
    Promise.all([
      dbsApi.positions().catch(() => []),
      dbsApi.orders().catch(() => []),
      dbsApi.history().catch(() => [] as DealRecord[]),
      dbsApi.tradeCycles().catch(() => [] as TradeCycleRecord[]),
    ]).then(([pos, ord, hist, cyc]) => {
      if (!active) return;
      setPositions(pos);
      setOrders(ord);
      setDeals(hist);
      setCycles(cyc);
      setOpsLoaded(true);
    });
    return () => {
      active = false;
    };
  }, [
    dashboard?.has_account,
    dashboard?.trade_cycle?.state,
    dashboard?.performance_30d?.total_trades,
    dashboard?.last_heartbeat_utc,
  ]);

  const todayUtcDate = new Date().toISOString().slice(0, 10);
  const todayStats = useMemo(() => {
    const todays = deals.filter(
      (d) =>
        (d.entry_type === 'OUT' || d.entry_type === 'INOUT') &&
        d.deal_time_utc.slice(0, 10) === todayUtcDate
    );
    const net = todays.reduce((acc, d) => acc + d.profit + d.commission + d.swap + (d.fee ?? 0), 0);
    return { count: todays.length, net };
  }, [deals, todayUtcDate]);

  const openPositions = useMemo(
    () => positions.filter((p) => ['OPEN', 'PARTIAL', 'CLOSING'].includes(String(p.status).toUpperCase())),
    [positions]
  );
  const activeOrders = useMemo(
    () => orders.filter((o) => ['PENDING', 'PLACED', 'ACTIVE'].includes(String(o.status).toUpperCase())),
    [orders]
  );

  const handleEmergencyConfirm = async () => {
    if (emgBusy) return;
    setEmgBusy(true);
    try {
      const res = await dbsApi.emergencyStop({
        cancel_pending_orders: emgCancelPending,
        confirm_close_open_positions: emgClosePositions,
        reason: 'Operator triggered Emergency Stop from DBS TRADE PRO Dashboard',
      });
      setEmgModal(false);
      const queued = Array.isArray(res.queued_commands) ? res.queued_commands.length : 0;
      const closeWarning =
        (emgCancelPending || emgClosePositions) && queued === 0
          ? ' (Entry baru diblokir; tidak ada perintah close/cancel yang diantrekan karena tidak ada siklus/eksposur terbuka di DB).'
          : ` (${queued} perintah MT5 diantrekan; penutupan final menunggu konfirmasi MT5).`;
      onNotify(`Emergency Stop aktif di backend${closeWarning}`);
      onGlobalRefresh();
    } catch (err) {
      onNotify((err as Error).message, true);
    } finally {
      setEmgBusy(false);
    }
  };

  if (!dashboard) {
    return <PageSkeleton cards={6} />;
  }

  // BUG-009: Render clean onboarding state when user has not connected/created a broker account yet
  if (!dashboard.has_account) {
    return (
      <SurfaceCard padding="lg" className="space-y-4">
        <EmptyState
          title="Belum Ada Akun Broker MT5 Terhubung"
          description={
            dashboard.message ||
            'Tambahkan akun broker MT5 terlebih dahulu di halaman Settings atau VPS/MT5 Monitor untuk mulai memantau akun & menjalankan strategi.'
          }
          action={
            <div className="flex flex-wrap items-center justify-center gap-2">
              <Button variant="gold" size="sm" onClick={() => onNavigate('settings')}>
                Buat Akun Broker (Settings)
              </Button>
              <Button variant="secondary" size="sm" onClick={() => onNavigate('vps-monitor')}>
                Buka VPS / MT5 Monitor
              </Button>
            </div>
          }
        />
      </SurfaceCard>
    );
  }

  const m = dashboard.account_metrics;
  const eaOnline = dashboard.vps_ea_status === 'ONLINE';
  const perf = dashboard.performance_30d;
  const rg = dashboard.risk_guard;
  const fai = dashboard.full_ai_mode;
  const dual = dashboard.dual_ai;
  const aiOff = dashboard.ai.enabled === false;
  const prot = dashboard.position_protection;

  const aiModeText = aiOff
    ? 'AI PAUSED (OFF)'
    : dashboard.ai.operating_mode === 'DUAL_AI'
      ? `Dual-AI Consensus (${dual?.execution_mode || 'ANALYSIS_ONLY'})`
      : dashboard.ai.operating_mode === 'HYBRID'
        ? 'Full AI + Standard (Hybrid)'
        : fai?.enabled
          ? 'Full AI Mode'
          : 'Standard Mode';

  const isDualMode = dashboard.ai.operating_mode === 'DUAL_AI';
  const latestDecision =
    isDualMode && dual?.latest_consensus_status
      ? dual.latest_consensus_status
      : fai?.latest_decision || (aiOff ? 'PAUSED' : 'WAIT');
  const isBull =
    latestDecision.includes('BUY') ||
    (!isDualMode && String(fai?.latest_bias || '').toUpperCase() === 'BULLISH');
  const isBear =
    latestDecision.includes('SELL') ||
    (!isDualMode && String(fai?.latest_bias || '').toUpperCase() === 'BEARISH');
  const latestConfidence = isDualMode ? null : (fai?.latest_confidence ?? null);
  const aiModelSubtitle = isDualMode
    ? `${dual?.ai1_label || 'AI 1'} ⇄ ${dual?.ai2_label || 'AI 2'}`
    : `Bias: ${fai?.latest_bias || 'NEUTRAL'} • ${dashboard.ai.model || 'Model belum dipilih'}`;

  return (
    <div className="space-y-4">
      {/* Dual-AI Manual Approval Pending Banner */}
      {dual?.pending_approval_run_id && (
        <AlertBanner
          tone="warning"
          title={`Dual-AI ${dual.pending_approval_order_type || dual.pending_approval_direction} Menunggu Persetujuan Anda`}
          action={
            <Button variant="gold" size="xs" onClick={() => onNavigate('ai-center')}>
              Buka AI Center &amp; Approve
            </Button>
          }
        >
          AI 1 &amp; AI 2 mencapai konsensus {dual.pending_approval_direction} @{' '}
          {dual.pending_approval_entry ?? '—'}. Tinjau perbandingan analisis di AI Center sebelum masa berlaku sinyal berakhir.
        </AlertBanner>
      )}

      {/* Row 1: Hero Account Overview Strip (MT5 Broker Truth) */}
      <SurfaceCard variant="gold" padding="md">
        <div className="flex flex-col xl:flex-row xl:items-center justify-between gap-4">
          <div className="flex items-center gap-3 min-w-0">
            <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl border border-[#D8B268]/45 bg-[#070D18] text-[#F0C985]">
              <Wallet className="h-5 w-5" />
            </div>
            <div className="min-w-0">
              <div className="flex items-center gap-2 flex-wrap">
                <h1 className="font-display text-sm sm:text-base font-extrabold text-[#EEF3F9]">
                  Account Overview (MT5)
                </h1>
                <StatusPill tone={dashboard.environment === 'LIVE' ? 'negative' : 'teal'}>
                  {dashboard.environment}
                </StatusPill>
                <StatusPill tone="gold">{dashboard.active_symbol}</StatusPill>
              </div>
              <p className="text-[11px] text-[#92A4BC] mt-0.5 truncate">
                Mode: <strong className="text-[#EEF3F9]">{dashboard.active_mode}</strong>
                {dashboard.pending_next_mode ? ` → Next: ${dashboard.pending_next_mode}` : ''} •{' '}
                {fai?.market_execution_active ? 'Direct Market (BUY/SELL NOW)' : 'Pending Limit'}
              </p>
            </div>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 xl:gap-5 font-mono-num">
            <div>
              <p className="text-[10px] uppercase tracking-wider text-[#64768E]">Balance</p>
              <p className="text-sm sm:text-base font-bold text-[#EEF3F9]">{fmtUsd(m.balance)}</p>
            </div>
            <div>
              <p className="text-[10px] uppercase tracking-wider text-[#64768E]">Equity</p>
              <p className="text-sm sm:text-base font-bold text-[#EEF3F9]">{fmtUsd(m.equity)}</p>
            </div>
            <div>
              <p className="text-[10px] uppercase tracking-wider text-[#64768E]">Floating P/L</p>
              <p
                className={`text-sm sm:text-base font-bold ${
                  (m.floating_pl ?? 0) > 0
                    ? 'text-[#16C784]'
                    : (m.floating_pl ?? 0) < 0
                      ? 'text-[#F0525A]'
                      : 'text-[#EEF3F9]'
                }`}
              >
                {fmtUsd(m.floating_pl, true)}
              </p>
            </div>
            <div>
              <p className="text-[10px] uppercase tracking-wider text-[#64768E]">Free Margin</p>
              <p className="text-sm sm:text-base font-bold text-[#EEF3F9]">{fmtUsd(m.free_margin)}</p>
            </div>
            <div>
              <p className="text-[10px] uppercase tracking-wider text-[#64768E]">Used Margin</p>
              <p className="text-sm sm:text-base font-semibold text-[#92A4BC]">{fmtUsd(m.used_margin)}</p>
            </div>
            <div>
              <p className="text-[10px] uppercase tracking-wider text-[#64768E]">Margin Level</p>
              <p className="text-sm sm:text-base font-bold text-[#16C784]">
                {m.margin_level != null && m.margin_level > 0 ? `${fmtNum(m.margin_level, 1)}%` : '—'}
              </p>
            </div>
          </div>
        </div>
      </SurfaceCard>

      {/* Row 2: 6 Institutional Performance KPIs (100% Real MT5 Deals) */}
      <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-3">
        <MetricTile
          compact
          icon={<BarChart3 className="h-4 w-4 text-[#D8B268]" />}
          label="Total Trades (30d)"
          value={String(perf?.total_trades ?? 0)}
          sublabel={`${perf?.winning_trades ?? 0}W / ${perf?.losing_trades ?? 0}L`}
        />
        <MetricTile
          compact
          icon={<Target className="h-4 w-4 text-[#1ED3D4]" />}
          label="Win Rate"
          value={perf && perf.total_trades > 0 ? `${perf.win_rate_pct.toFixed(1)}%` : '—'}
          tone="teal"
          sublabel="Terverifikasi MT5"
        />
        <MetricTile
          compact
          icon={
            (perf?.net_profit ?? 0) >= 0 ? (
              <TrendingUp className="h-4 w-4 text-[#16C784]" />
            ) : (
              <TrendingDown className="h-4 w-4 text-[#F0525A]" />
            )
          }
          label="Net Profit (30d)"
          value={fmtUsd(perf?.net_profit ?? 0, true)}
          tone={(perf?.net_profit ?? 0) >= 0 ? 'positive' : 'negative'}
          sublabel="Termasuk comm/swap"
        />
        <MetricTile
          compact
          icon={<Sparkles className="h-4 w-4 text-[#F0C985]" />}
          label="Profit Factor"
          value={perf && perf.total_trades > 0 ? perf.profit_factor.toFixed(2) : '—'}
          tone="gold"
          sublabel="30 hari terakhir"
        />
        <MetricTile
          compact
          icon={<TrendingDown className="h-4 w-4 text-[#F0525A]" />}
          label="Max Drawdown"
          value={perf && perf.total_trades > 0 ? `${perf.max_drawdown_pct.toFixed(2)}%` : '0.00%'}
          tone={perf && perf.max_drawdown_pct > 0 ? 'negative' : 'default'}
          sublabel="Peak-to-trough"
        />
        <MetricTile
          compact
          icon={<Calendar className="h-4 w-4 text-[#D8B268]" />}
          label="Today P/L (UTC)"
          value={fmtUsd(todayStats.net, true)}
          tone={todayStats.net > 0 ? 'positive' : todayStats.net < 0 ? 'negative' : 'default'}
          sublabel={`${todayStats.count} deal hari ini`}
        />
      </div>

      {/* Fail-Closed ERROR_LOCKED or Critical Alert Strip */}
      {dashboard.trade_cycle.state === 'ERROR_LOCKED' && (
        <AlertBanner
          tone="danger"
          icon={<Lock className="h-4 w-4" />}
          title="SINGLE CYCLE LOCK: ERROR_LOCKED"
          action={
            <Button variant="danger" size="xs" onClick={() => onNavigate('vps-monitor')}>
              Buka di VPS Monitor
            </Button>
          }
        >
          {dashboard.trade_cycle.error_message ||
            'Siklus dikunci fail-closed hingga rekonsiliasi MT5 diverifikasi bersih oleh operator.'}
        </AlertBanner>
      )}

      {dashboard.alerts.length > 0 && dashboard.trade_cycle.state !== 'ERROR_LOCKED' && (
        <AlertBanner
          tone={
            dashboard.alerts[0].severity === 'CRITICAL' || dashboard.alerts[0].severity === 'ERROR'
              ? 'danger'
              : 'warning'
          }
          icon={<AlertTriangle className="h-4 w-4" />}
          title={`[${dashboard.alerts[0].severity}] ${dashboard.alerts[0].title}`}
          action={
            <Button variant="secondary" size="xs" onClick={() => onNavigate('notifications')}>
              Semua Alert ({dashboard.alerts.length})
            </Button>
          }
        >
          {dashboard.alerts[0].message}
        </AlertBanner>
      )}

      {/* Row 3: Dominant Live Chart (8 cols) + AI Trading Signal & Execution Control (4 cols) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-stretch">
        <div className="lg:col-span-8 flex flex-col">
          <LightweightXauChart
            chartData={chartData}
            activeSymbol={dashboard.active_symbol}
            selectedTimeframe={selectedTimeframe}
            onSelectTimeframe={onSelectTimeframe}
            onRefresh={onRefreshChart}
            eaOnline={eaOnline}
            wsConnected={wsConnected}
            lastHeartbeatUtc={dashboard.last_heartbeat_utc}
          />
        </div>

        {/* AI Trading Signal & EA Control Card */}
        <div className="lg:col-span-4 flex flex-col gap-4">
          <SurfaceCard padding="md" className="flex-1 flex flex-col justify-between gap-4">
            <div className="space-y-3.5">
              <SectionHeader
                icon={<BrainCircuit className="h-4 w-4" />}
                title="AI Trading Signal"
                right={
                  <StatusPill tone={aiOff ? 'negative' : 'teal'} dot pulse={!aiOff}>
                    {aiModeText}
                  </StatusPill>
                }
              />

              {/* Decision & Confidence Banner */}
              <div
                className={`rounded-xl border p-3.5 space-y-2.5 ${
                  aiOff
                    ? 'border-[#F0525A]/35 bg-[#F0525A]/8'
                    : isBull
                      ? 'border-[#16C784]/40 bg-[#16C784]/10'
                      : isBear
                        ? 'border-[#F0525A]/40 bg-[#F0525A]/10'
                        : 'border-[rgba(148,176,212,0.16)] bg-[#070D18]'
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span
                      className={`flex h-8 w-8 items-center justify-center rounded-lg ${
                        isBull
                          ? 'bg-[#16C784]/20 text-[#16C784]'
                          : isBear
                            ? 'bg-[#F0525A]/20 text-[#F0525A]'
                            : 'bg-[#142238] text-[#92A4BC]'
                      }`}
                    >
                      {isBull ? (
                        <ArrowUpRight className="h-5 w-5" />
                      ) : isBear ? (
                        <ArrowDownRight className="h-5 w-5" />
                      ) : (
                        <Activity className="h-4 w-4" />
                      )}
                    </span>
                    <div>
                      <p
                        className={`font-display text-base font-extrabold tracking-wide ${
                          isBull
                            ? 'text-[#16C784]'
                            : isBear
                              ? 'text-[#F0525A]'
                              : 'text-[#EEF3F9]'
                        }`}
                      >
                        {latestDecision}
                      </p>
                      <p className="text-[10px] text-[#92A4BC]">
                        {aiModelSubtitle}
                      </p>
                    </div>
                  </div>

                  <div className="text-right font-mono-num">
                    <p className="text-[10px] text-[#92A4BC]">Confidence</p>
                    <p className="text-sm font-bold text-[#F0C985]">
                      {latestConfidence != null ? `${latestConfidence.toFixed(0)}%` : '—'}
                    </p>
                  </div>
                </div>

                {latestConfidence != null && (
                  <div className="h-1.5 w-full overflow-hidden rounded-full bg-[#050911]">
                    <div
                      className={`h-full rounded-full ${
                        isBull ? 'bg-[#16C784]' : isBear ? 'bg-[#F0525A]' : 'bg-[#D8B268]'
                      }`}
                      style={{ width: `${Math.min(100, Math.max(0, latestConfidence))}%` }}
                    />
                  </div>
                )}
              </div>

              {/* Active Exposure Readout (Real MT5 Position or Pending Order) */}
              {dashboard.active_position ? (
                <div className="rounded-xl border border-[#1ED3D4]/35 bg-[#070D18] p-3 space-y-1.5 text-xs font-mono-num">
                  <div className="flex items-center justify-between">
                    <span className="font-bold text-[#1ED3D4]">
                      POS #{dashboard.active_position.ticket}
                    </span>
                    <StatusPill
                      tone={dashboard.active_position.direction === 'BUY' ? 'positive' : 'negative'}
                    >
                      {dashboard.active_position.direction} {dashboard.active_position.volume} lot
                    </StatusPill>
                  </div>
                  <div className="grid grid-cols-3 gap-2 pt-1 text-[11px]">
                    <div>
                      <span className="text-[#64768E] block text-[10px]">Entry</span>
                      <span className="text-[#EEF3F9] font-semibold">{dashboard.active_position.entry}</span>
                    </div>
                    <div>
                      <span className="text-[#64768E] block text-[10px]">Stop Loss</span>
                      <span className="text-[#F0525A] font-semibold">{dashboard.active_position.sl}</span>
                    </div>
                    <div>
                      <span className="text-[#64768E] block text-[10px]">Take Profit</span>
                      <span className="text-[#16C784] font-semibold">{dashboard.active_position.tp}</span>
                    </div>
                  </div>
                </div>
              ) : dashboard.active_pending_order ? (
                <div className="rounded-xl border border-[#D8B268]/35 bg-[#070D18] p-3 space-y-1.5 text-xs font-mono-num">
                  <div className="flex items-center justify-between">
                    <span className="font-bold text-[#F0C985]">
                      PENDING #{dashboard.active_pending_order.ticket}
                    </span>
                    <StatusPill tone="gold">
                      {dashboard.active_pending_order.order_type} {dashboard.active_pending_order.volume}
                    </StatusPill>
                  </div>
                  <div className="grid grid-cols-3 gap-2 pt-1 text-[11px]">
                    <div>
                      <span className="text-[#64768E] block text-[10px]">Entry</span>
                      <span className="text-[#EEF3F9] font-semibold">{dashboard.active_pending_order.entry}</span>
                    </div>
                    <div>
                      <span className="text-[#64768E] block text-[10px]">SL</span>
                      <span className="text-[#F0525A] font-semibold">{dashboard.active_pending_order.sl}</span>
                    </div>
                    <div>
                      <span className="text-[#64768E] block text-[10px]">TP</span>
                      <span className="text-[#16C784] font-semibold">{dashboard.active_pending_order.tp}</span>
                    </div>
                  </div>
                </div>
              ) : (
                <div className="rounded-xl border border-[rgba(148,176,212,0.12)] bg-[#070D18] p-3 text-xs space-y-1">
                  <p className="text-[10px] font-bold uppercase tracking-wider text-[#64768E]">
                    AI Rationale Terbaru
                  </p>
                  <p className="text-[#92A4BC] leading-relaxed line-clamp-3">
                    {fai?.latest_reason ||
                      'Belum ada sinyal aktif. Aktifkan EA Auto atau buka AI Center untuk menjalankan analisis.'}
                  </p>
                </div>
              )}

              {/* Active Protection Chips */}
              <div className="flex flex-wrap gap-1.5">
                <StatusPill tone={prot?.auto_breakeven_enabled ? 'positive' : 'neutral'}>
                  BEP: {prot?.auto_breakeven_enabled ? `ON (${prot.breakeven_trigger_pct}% TP)` : 'OFF'}
                </StatusPill>
                <StatusPill tone={prot?.trailing_stop_enabled ? 'gold' : 'neutral'}>
                  Trailing: {prot?.trailing_stop_enabled ? `ON (${prot.trailing_distance_points} pts)` : 'OFF'}
                </StatusPill>
              </div>
            </div>

            {/* Execution Action Controls */}
            <div className="space-y-2 pt-2 border-t border-[rgba(148,176,212,0.12)]">
              <Button
                variant="gold"
                size="md"
                fullWidth
                loading={actionBusy}
                disabled={dashboard.auto_trading_enabled}
                icon={<PlayCircle className="h-4 w-4" />}
                onClick={onStartAuto}
              >
                {dashboard.auto_trading_enabled ? 'AUTO TRADING RUNNING' : 'START AUTO'}
              </Button>
              <div className="grid grid-cols-2 gap-2">
                <Button
                  variant="secondary"
                  size="sm"
                  fullWidth
                  disabled={actionBusy || !dashboard.auto_trading_enabled}
                  icon={<PauseCircle className="h-3.5 w-3.5 text-[#F0B949]" />}
                  onClick={onStopAuto}
                >
                  STOP ENTRY
                </Button>
                <Button
                  variant="danger"
                  size="sm"
                  fullWidth
                  icon={<AlertOctagon className="h-3.5 w-3.5" />}
                  onClick={() => setEmgModal(true)}
                >
                  EMERGENCY
                </Button>
              </div>
            </div>
          </SurfaceCard>
        </div>
      </div>

      {/* Row 4: Bottom Tabbed Operations Panel (8 cols) + Market & System Status (4 cols) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <SurfaceCard padding="md" className="lg:col-span-8 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <SegmentedTabs
              size="sm"
              activeId={opsTab}
              onChange={setOpsTab}
              items={[
                { id: 'positions', label: 'Open Positions', badge: openPositions.length },
                { id: 'pending', label: 'Pending Orders', badge: activeOrders.length },
                { id: 'history', label: 'Trade History', badge: deals.length },
                { id: 'logs', label: 'Execution Logs', badge: cycles.length },
              ]}
            />
            <Button
              variant="ghost"
              size="xs"
              onClick={() =>
                onNavigate(opsTab === 'history' ? 'history' : opsTab === 'logs' ? 'vps-monitor' : 'trading')
              }
            >
              Lihat Lengkap →
            </Button>
          </div>

          {!opsLoaded ? (
            <div className="h-36 rounded-xl bg-[#070D18]/70 animate-pulse" />
          ) : opsTab === 'positions' ? (
            openPositions.length === 0 ? (
              <EmptyState
                compact
                title="Tidak ada posisi terbuka saat ini"
                description="Single Active Cycle Lock dalam kondisi siap menerima entry baru saat kondisi strategi & AI terpenuhi."
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs font-mono-num">
                  <thead className="text-[11px] text-[#64768E] border-b border-[rgba(148,176,212,0.12)]">
                    <tr>
                      <th className="py-2 pr-3">Ticket</th>
                      <th className="py-2 pr-3">Symbol</th>
                      <th className="py-2 pr-3">Type</th>
                      <th className="py-2 pr-3">Vol</th>
                      <th className="py-2 pr-3">Entry</th>
                      <th className="py-2 pr-3">SL / TP</th>
                      <th className="py-2">P/L</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[rgba(148,176,212,0.08)]">
                    {openPositions.slice(0, 8).map((p) => {
                      const pl = Number(p.floating_profit ?? p.realized_profit ?? 0);
                      return (
                        <tr key={String(p.id)} className="hover:bg-[#142238]/50">
                          <td className="py-2 pr-3 font-semibold text-[#EEF3F9]">
                            #{String(p.broker_position_ticket)}
                          </td>
                          <td className="py-2 pr-3">{String(p.symbol || dashboard.active_symbol)}</td>
                          <td className="py-2 pr-3">
                            <StatusPill tone={String(p.direction) === 'BUY' ? 'positive' : 'negative'}>
                              {String(p.direction)}
                            </StatusPill>
                          </td>
                          <td className="py-2 pr-3">{String(p.volume_current)}</td>
                          <td className="py-2 pr-3">{String(p.price_open)}</td>
                          <td className="py-2 pr-3">
                            <span className="text-[#F0525A]">{String(p.sl)}</span> /{' '}
                            <span className="text-[#16C784]">{String(p.tp)}</span>
                          </td>
                          <td
                            className={`py-2 font-bold ${
                              pl >= 0 ? 'text-[#16C784]' : 'text-[#F0525A]'
                            }`}
                          >
                            {fmtUsd(pl, true)}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )
          ) : opsTab === 'pending' ? (
            activeOrders.length === 0 ? (
              <EmptyState compact title="Tidak ada pending limit order aktif" />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs font-mono-num">
                  <thead className="text-[11px] text-[#64768E] border-b border-[rgba(148,176,212,0.12)]">
                    <tr>
                      <th className="py-2 pr-3">Ticket</th>
                      <th className="py-2 pr-3">Type</th>
                      <th className="py-2 pr-3">Vol</th>
                      <th className="py-2 pr-3">Entry / SL / TP</th>
                      <th className="py-2">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[rgba(148,176,212,0.08)]">
                    {activeOrders.slice(0, 8).map((o) => (
                      <tr key={String(o.id)} className="hover:bg-[#142238]/50">
                        <td className="py-2 pr-3 font-semibold">#{String(o.broker_ticket)}</td>
                        <td className="py-2 pr-3 text-[#1ED3D4] font-bold">{String(o.order_type)}</td>
                        <td className="py-2 pr-3">{String(o.volume)}</td>
                        <td className="py-2 pr-3">
                          {String(o.price_open)} / <span className="text-[#F0525A]">{String(o.sl)}</span> /{' '}
                          <span className="text-[#16C784]">{String(o.tp)}</span>
                        </td>
                        <td className="py-2">
                          <StatusPill tone="gold">{String(o.status)}</StatusPill>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )
          ) : opsTab === 'history' ? (
            deals.length === 0 ? (
              <EmptyState
                compact
                title="Belum ada deal tertutup dari MT5"
                description="Riwayat deal otomatis tersinkronisasi dari MT5 EA v2.0.5 setiap rekonsiliasi."
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs font-mono-num">
                  <thead className="text-[11px] text-[#64768E] border-b border-[rgba(148,176,212,0.12)]">
                    <tr>
                      <th className="py-2 pr-3">Ticket</th>
                      <th className="py-2 pr-3">Symbol</th>
                      <th className="py-2 pr-3">Dir</th>
                      <th className="py-2 pr-3">Vol</th>
                      <th className="py-2 pr-3">Price</th>
                      <th className="py-2 pr-3">Profit</th>
                      <th className="py-2">Time (UTC)</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[rgba(148,176,212,0.08)]">
                    {deals.slice(0, 8).map((d) => (
                      <tr key={d.broker_deal_ticket} className="hover:bg-[#142238]/50">
                        <td className="py-2 pr-3 font-semibold text-[#EEF3F9]">#{d.broker_deal_ticket}</td>
                        <td className="py-2 pr-3">{d.symbol}</td>
                        <td className="py-2 pr-3">
                          <StatusPill tone={d.direction === 'BUY' ? 'positive' : 'negative'}>
                            {d.direction}
                          </StatusPill>
                        </td>
                        <td className="py-2 pr-3">{d.volume.toFixed(2)}</td>
                        <td className="py-2 pr-3">{d.price.toFixed(2)}</td>
                        <td
                          className={`py-2 pr-3 font-bold ${
                            d.profit >= 0 ? 'text-[#16C784]' : 'text-[#F0525A]'
                          }`}
                        >
                          {fmtUsd(d.profit, true)}
                        </td>
                        <td className="py-2 text-[#92A4BC]">{d.deal_time_utc.replace('T', ' ').slice(0, 19)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )
          ) : cycles.length === 0 ? (
            <EmptyState compact title="Belum ada log siklus eksekusi" />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs font-mono-num">
                <thead className="text-[11px] text-[#64768E] border-b border-[rgba(148,176,212,0.12)]">
                  <tr>
                    <th className="py-2 pr-3">Setup ID</th>
                    <th className="py-2 pr-3">Mode</th>
                    <th className="py-2 pr-3">State</th>
                    <th className="py-2 pr-3">Lock</th>
                    <th className="py-2">Time (UTC)</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[rgba(148,176,212,0.08)]">
                  {cycles.slice(0, 8).map((c) => (
                    <tr key={c.id} className="hover:bg-[#142238]/50">
                      <td className="py-2 pr-3 text-[#EEF3F9] truncate max-w-[160px]">{c.setup_id}</td>
                      <td className="py-2 pr-3 text-[#92A4BC]">{c.trading_mode_locked}</td>
                      <td className="py-2 pr-3">
                        <StatusPill
                          tone={
                            c.state === 'CLOSED'
                              ? 'positive'
                              : c.state === 'ERROR_LOCKED' || c.state === 'REJECTED'
                                ? 'negative'
                                : 'teal'
                          }
                        >
                          {c.state}
                        </StatusPill>
                      </td>
                      <td className="py-2 pr-3">{c.is_active_lock ? 'LOCKED' : 'RELEASED'}</td>
                      <td className="py-2 text-[#92A4BC]">{c.locked_at.replace('T', ' ').slice(0, 19)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </SurfaceCard>

        {/* Market, Risk & System Telemetry Status Card */}
        <SurfaceCard padding="md" className="lg:col-span-4 space-y-3">
          <SectionHeader
            icon={<ShieldCheck className="h-4 w-4" />}
            title="Market & System Status"
            right={
              <StatusPill
                tone={
                  dashboard.trade_cycle.state === 'ERROR_LOCKED'
                    ? 'negative'
                    : dashboard.trade_cycle.is_locked
                      ? 'gold'
                      : 'positive'
                }
                icon={
                  dashboard.trade_cycle.is_locked ? (
                    <Lock className="h-3 w-3" />
                  ) : (
                    <Unlock className="h-3 w-3" />
                  )
                }
              >
                {dashboard.trade_cycle.state}
              </StatusPill>
            }
          />

          <div className="divide-y divide-[rgba(148,176,212,0.08)] text-xs font-mono-num">
            {[
              {
                label: 'Backend WebSocket',
                val: wsConnected ? 'Connected' : 'Reconnecting',
                cls: wsConnected ? 'text-[#16C784]' : 'text-[#F0B949]',
              },
              {
                label: 'MT5 Terminal & EA',
                val: eaOnline ? 'ONLINE' : dashboard.vps_ea_status,
                cls: eaOnline ? 'text-[#16C784]' : 'text-[#F0525A]',
              },
              {
                label: 'Rekonsiliasi MT5',
                val: dashboard.mt5_reconciliation_status,
                cls:
                  dashboard.mt5_reconciliation_status === 'OK'
                    ? 'text-[#16C784]'
                    : 'text-[#F0B949]',
              },
              {
                label: 'Heartbeat (UTC)',
                val: dashboard.last_heartbeat_utc
                  ? dashboard.last_heartbeat_utc.replace('T', ' ').slice(11, 19)
                  : 'Belum ada',
                cls: 'text-[#92A4BC]',
              },
              {
                label: 'Risk Guard Mode',
                val: dashboard.risk_status.is_risk_off
                  ? 'RISK OFF'
                  : dashboard.risk_status.risk_mode || 'CONFIGURED',
                cls: dashboard.risk_status.is_risk_off ? 'text-[#F0525A] font-bold' : 'text-[#16C784]',
              },
              {
                label: 'Lot Policy',
                val:
                  rg?.lot_mode === 'MANUAL'
                    ? `Manual (${rg.configured_lot ?? '—'})`
                    : rg?.lot_mode === 'AUTO'
                      ? `Auto (${rg.auto_risk_percent ?? '—'}%)`
                      : '—',
                cls: 'text-[#EEF3F9]',
              },
              {
                label: 'AI Usage (30d)',
                val: aiUsage
                  ? `${aiUsage.total_requests} req • $${(aiCost?.monthly_estimated_cost_usd ?? 0).toFixed(3)}`
                  : '0 req',
                cls: 'text-[#F0C985]',
              },
            ].map((row) => (
              <div key={row.label} className="flex items-center justify-between gap-2 py-2">
                <span className="flex items-center gap-1.5 text-[#92A4BC]">
                  <CheckCircle2 className="h-3 w-3 text-[#64768E] shrink-0" />
                  {row.label}
                </span>
                <span className={`font-semibold truncate ${row.cls}`}>{row.val}</span>
              </div>
            ))}
          </div>

          <div className="grid grid-cols-3 gap-2 pt-1">
            <Button variant="secondary" size="xs" fullWidth onClick={() => onNavigate('risk')}>
              Risk &amp; BEP
            </Button>
            <Button variant="secondary" size="xs" fullWidth onClick={() => onNavigate('ai-center')}>
              AI Center
            </Button>
            <Button variant="secondary" size="xs" fullWidth onClick={() => onNavigate('reports')}>
              Reports
            </Button>
          </div>
        </SurfaceCard>
      </div>

      {/* Explicit 2-Step Emergency Stop Confirmation Modal */}
      <ConfirmModal
        open={emgModal}
        onClose={() => setEmgModal(false)}
        title="Konfirmasi Emergency Stop"
        icon={<AlertOctagon className="h-5 w-5" />}
        tone="danger"
        confirmLabel="EKSEKUSI EMERGENCY STOP"
        loading={emgBusy}
        onConfirm={handleEmergencyConfirm}
      >
        <p>
          Seluruh entry baru akan segera diblokir di backend. Posisi hanya dianggap tertutup setelah MT5 mengonfirmasi melalui rekonsiliasi.
        </p>
        <label className="flex items-center gap-2.5 rounded-xl border border-[rgba(148,176,212,0.16)] bg-[#070D18] p-2.5 text-[#EEF3F9] cursor-pointer">
          <input
            type="checkbox"
            checked={emgCancelPending}
            onChange={(e) => setEmgCancelPending(e.target.checked)}
            className="accent-[#D8B268]"
          />
          <span>Batalkan Pending Limit Order aktif (`CANCEL_PENDING`)</span>
        </label>
        <label className="flex items-center gap-2.5 rounded-xl border border-[#F0525A]/45 bg-[#F0525A]/10 p-2.5 text-[#F0525A] font-semibold cursor-pointer">
          <input
            type="checkbox"
            checked={emgClosePositions}
            onChange={(e) => setEmgClosePositions(e.target.checked)}
            className="accent-[#F0525A]"
          />
          <span>Konfirmasi eksplisit: tutup seluruh posisi terbuka di MT5 (`CLOSE_POSITION`)</span>
        </label>
      </ConfirmModal>
    </div>
  );
};
