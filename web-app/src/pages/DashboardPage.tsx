import React from 'react';
import {
  Activity,
  BrainCircuit,
  FlaskConical,
  Lock,
  Unlock,
  PauseCircle,
  PlayCircle,
  Server,
  ShieldCheck,
  SlidersHorizontal,
  BarChart3,
  Cpu,
  AlertTriangle,
} from 'lucide-react';
import type {
  AICostStats,
  AIUsageStats,
  DashboardData,
  MarketCandlesResponse,
  NavRoute,
} from '../types/api';
import { LightweightXauChart } from '../components/chart/LightweightXauChart';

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
  actionBusy: boolean;
}

const fmtUsd = (v: number | null | undefined) =>
  v == null ? '—' : `${v < 0 ? '-' : ''}$${Math.abs(v).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

const fmtPrice = (v: number | null | undefined) =>
  v == null ? '—' : v.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });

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
  actionBusy,
}) => {
  if (!dashboard) {
    return (
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4 animate-pulse">
        {[1, 2, 3].map((k) => (
          <div key={k} className="dbs-card h-32 bg-[#102039]/60" />
        ))}
      </div>
    );
  }

  const m = dashboard.account_metrics;
  const candles = chartData?.candles ?? [];
  const lastClose = candles.length > 0 ? candles[candles.length - 1].close : m.current_bid ?? null;
  const prevClose = candles.length > 1 ? candles[candles.length - 2].close : null;
  const priceDelta = lastClose != null && prevClose != null ? lastClose - prevClose : null;
  const pctDelta = priceDelta != null && prevClose ? (priceDelta / prevClose) * 100 : null;
  const eaOnline = dashboard.vps_ea_status === 'ONLINE';
  const perf = dashboard.performance_30d;
  const rg = dashboard.risk_guard;

  return (
    <div className="space-y-4">
      {/* Row 1: Market Overview & Connection Status Strip */}
      <div className="dbs-card-gold px-4 py-3 flex flex-wrap items-center justify-between gap-4">
        {/* Instrument & Live Quote */}
        <div className="flex items-center gap-4 flex-wrap">
          <div className="flex items-center gap-2.5">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-[#D6AE63]/45 bg-[#D6AE63]/15 font-display text-xs font-extrabold text-[#D6AE63]">
              Au
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="font-display text-base font-extrabold text-[#F0F4F8]">
                  {dashboard.active_symbol}
                </span>
                <span className="text-[11px] text-[#8998AC]">Gold / US Dollar</span>
              </div>
              <div className="flex items-center gap-2 tabular-nums">
                <span className="font-display text-lg font-extrabold text-[#16C784]">
                  {fmtPrice(lastClose)}
                </span>
                {priceDelta != null && pctDelta != null && (
                  <span
                    className={`text-xs font-semibold ${
                      priceDelta >= 0 ? 'text-[#16C784]' : 'text-[#EA5B62]'
                    }`}
                  >
                    {priceDelta >= 0 ? '+' : ''}
                    {priceDelta.toFixed(2)} ({pctDelta >= 0 ? '+' : ''}
                    {pctDelta.toFixed(2)}%)
                  </span>
                )}
              </div>
            </div>
          </div>

          <div className="hidden sm:block h-8 w-px bg-[rgba(145,170,200,0.16)]" />

          <div className="flex items-center gap-5 text-xs tabular-nums">
            <div>
              <p className="text-[11px] text-[#8998AC]">Bid</p>
              <p className="font-semibold text-[#F0F4F8]">{fmtPrice(chartData?.current_bid ?? m.current_bid)}</p>
            </div>
            <div>
              <p className="text-[11px] text-[#8998AC]">Ask</p>
              <p className="font-semibold text-[#F0F4F8]">{fmtPrice(chartData?.current_ask ?? m.current_ask)}</p>
            </div>
            <div>
              <p className="text-[11px] text-[#8998AC]">Spread</p>
              <p className="font-semibold text-[#D6AE63]">
                {m.current_spread_points != null ? `${m.current_spread_points.toFixed(1)} pts` : '—'}
              </p>
            </div>
          </div>
        </div>

        {/* Environment + MT5 + VPS + EA Indicators */}
        <div className="flex items-center gap-2.5 flex-wrap">
          <span
            className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-bold tracking-wide ${
              dashboard.environment === 'LIVE'
                ? 'border-[#EA5B62]/55 bg-[#EA5B62]/15 text-[#EA5B62]'
                : 'border-[#19C7C8]/45 bg-[#19C7C8]/15 text-[#19C7C8]'
            }`}
          >
            ENV: {dashboard.environment}
          </span>

          <div className="flex items-center gap-2 rounded-xl border border-[rgba(145,170,200,0.16)] bg-[#0B1422] px-3 py-1.5 text-xs">
            <Cpu className="h-3.5 w-3.5 text-[#19C7C8]" />
            <div>
              <p className="text-[10px] text-[#8998AC] leading-none">MT5</p>
              <p className={`font-semibold ${eaOnline ? 'text-[#16C784]' : 'text-[#EA5B62]'}`}>
                {eaOnline ? 'Connected' : dashboard.vps_ea_status}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2 rounded-xl border border-[rgba(145,170,200,0.16)] bg-[#0B1422] px-3 py-1.5 text-xs">
            <Server className="h-3.5 w-3.5 text-[#19C7C8]" />
            <div>
              <p className="text-[10px] text-[#8998AC] leading-none">VPS</p>
              <p className={`font-semibold ${eaOnline ? 'text-[#16C784]' : 'text-[#E8B85C]'}`}>
                {eaOnline ? 'Online' : 'Offline'}
              </p>
            </div>
          </div>

          <button
            type="button"
            disabled={actionBusy}
            onClick={dashboard.auto_trading_enabled ? onStopAuto : onStartAuto}
            className={`flex items-center gap-2.5 rounded-xl border px-3 py-1.5 text-xs font-semibold transition ${
              dashboard.auto_trading_enabled
                ? 'border-[#16C784]/50 bg-[#16C784]/15 text-[#16C784]'
                : 'border-[rgba(145,170,200,0.2)] bg-[#0B1422] text-[#8998AC] hover:border-[#D6AE63]/50'
            }`}
          >
            <span>EA Auto: {dashboard.auto_trading_enabled ? 'RUNNING' : 'OFF'}</span>
            <span
              className={`inline-flex h-4 w-7 items-center rounded-full p-0.5 transition ${
                dashboard.auto_trading_enabled ? 'bg-[#16C784] justify-end' : 'bg-[#192D46] justify-start'
              }`}
            >
              <span className="h-3 w-3 rounded-full bg-white" />
            </span>
          </button>
        </div>
      </div>

      {/* Critical Alerts if present */}
      {dashboard.alerts.length > 0 && (
        <div className="rounded-xl border border-[#E8B85C]/45 bg-[#E8B85C]/10 px-4 py-2.5 flex items-center justify-between gap-3 flex-wrap">
          <div className="flex items-center gap-2.5 text-xs text-[#F0F4F8]">
            <AlertTriangle className="h-4 w-4 text-[#E8B85C] shrink-0" />
            <span>
              <strong className="text-[#E8B85C]">[{dashboard.alerts[0].severity}]</strong>{' '}
              {dashboard.alerts[0].title} — {dashboard.alerts[0].message}
            </span>
          </div>
          <button
            type="button"
            onClick={() => onNavigate('notifications')}
            className="text-xs font-semibold text-[#D6AE63] hover:underline"
          >
            Lihat Semua ({dashboard.alerts.length})
          </button>
        </div>
      )}

      {/* Row 2: Main Chart (Left) + Metrik Akun MT5 (Right) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-8">
          <LightweightXauChart
            chartData={chartData}
            selectedTimeframe={selectedTimeframe}
            onSelectTimeframe={onSelectTimeframe}
            onRefresh={onRefreshChart}
            eaOnline={eaOnline}
            wsConnected={wsConnected}
            lastHeartbeatUtc={dashboard.last_heartbeat_utc}
          />
        </div>

        <div className="lg:col-span-4 flex flex-col gap-4">
          <div className="dbs-card p-4 flex-1 flex flex-col justify-between">
            <div>
              <div className="flex items-center justify-between mb-3">
                <h2 className="font-display text-sm font-bold text-[#D6AE63] flex items-center gap-2">
                  <BarChart3 className="h-4 w-4" /> Metrik Akun MT5
                </h2>
                <span className="text-[10px] font-semibold uppercase tracking-wider text-[#8998AC]">
                  Broker Truth
                </span>
              </div>

              <div className="divide-y divide-[rgba(145,170,200,0.1)] text-[13px] tabular-nums">
                {[
                  { label: 'Balance', value: fmtUsd(m.balance), cls: 'text-[#F0F4F8] font-bold' },
                  { label: 'Equity', value: fmtUsd(m.equity), cls: 'text-[#F0F4F8] font-bold' },
                  { label: 'Free Margin', value: fmtUsd(m.free_margin), cls: 'text-[#F0F4F8]' },
                  { label: 'Used Margin', value: fmtUsd(m.used_margin), cls: 'text-[#8998AC]' },
                  {
                    label: 'Margin Level',
                    value: m.margin_level != null && m.margin_level > 0 ? `${m.margin_level.toFixed(1)}%` : '—',
                    cls: 'text-[#F0F4F8]',
                  },
                  {
                    label: 'Floating P/L',
                    value: fmtUsd(m.floating_pl),
                    cls:
                      (m.floating_pl ?? 0) >= 0
                        ? 'text-[#16C784] font-bold'
                        : 'text-[#EA5B62] font-bold',
                  },
                  {
                    label: 'Current Spread',
                    value: m.current_spread_points != null ? `${m.current_spread_points.toFixed(1)} pts` : '—',
                    cls: 'text-[#D6AE63] font-semibold',
                  },
                ].map((row) => (
                  <div key={row.label} className="flex items-center justify-between py-2.5">
                    <span className="text-[#8998AC]">{row.label}</span>
                    <span className={row.cls}>{row.value}</span>
                  </div>
                ))}
              </div>
            </div>

            {/* Active Pending Limit Order or Active Position Compact Banner */}
            {(dashboard.active_pending_order || dashboard.active_position) && (
              <div className="mt-3 rounded-xl border border-[#19C7C8]/35 bg-[#0B1422] p-3 text-xs space-y-1 tabular-nums">
                {dashboard.active_position ? (
                  <>
                    <div className="flex justify-between font-bold text-[#19C7C8]">
                      <span>POSITION #{dashboard.active_position.ticket}</span>
                      <span>{dashboard.active_position.direction} {dashboard.active_position.volume} lot</span>
                    </div>
                    <div className="flex justify-between text-[#8998AC]">
                      <span>Entry: {dashboard.active_position.entry}</span>
                      <span>SL: {dashboard.active_position.sl} • TP: {dashboard.active_position.tp}</span>
                    </div>
                  </>
                ) : dashboard.active_pending_order ? (
                  <>
                    <div className="flex justify-between font-bold text-[#D6AE63]">
                      <span>PENDING #{dashboard.active_pending_order.ticket}</span>
                      <span>{dashboard.active_pending_order.order_type} {dashboard.active_pending_order.volume} lot</span>
                    </div>
                    <div className="flex justify-between text-[#8998AC]">
                      <span>Entry: {dashboard.active_pending_order.entry}</span>
                      <span>SL: {dashboard.active_pending_order.sl} • TP: {dashboard.active_pending_order.tp}</span>
                    </div>
                    {dashboard.active_pending_order.thesis_status && (
                      <div className="flex justify-between text-[11px] text-[#19C7C8]">
                        <span>Thesis: {dashboard.active_pending_order.thesis_status}</span>
                        <span>
                          Mod: {dashboard.active_pending_order.modification_count ?? 0}
                          {dashboard.active_pending_order.last_ai_action
                            ? ` • ${dashboard.active_pending_order.last_ai_action}`
                            : ''}
                        </span>
                      </div>
                    )}
                  </>
                ) : null}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Row 3: 4 Institutional Status Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        {/* Card 1: Status Sistem & Koneksi */}
        <div className="dbs-card p-4 space-y-2.5">
          <div className="flex items-center gap-2 text-sm font-bold text-[#F0F4F8]">
            <Activity className="h-4 w-4 text-[#16C784]" />
            <span>Status Sistem & Koneksi</span>
          </div>
          <div className="space-y-2 text-xs tabular-nums">
            <div className="flex justify-between">
              <span className="text-[#8998AC]">Instrumen Aktif</span>
              <span className="font-bold text-[#F0F4F8]">{dashboard.active_symbol}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-[#8998AC]">Mode Trading</span>
              <span className="rounded bg-[#19C7C8]/15 px-1.5 py-0.5 font-bold text-[#19C7C8]">
                {dashboard.active_mode}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-[#8998AC]">Status VPS & EA</span>
              <span className={`font-bold ${eaOnline ? 'text-[#16C784]' : 'text-[#EA5B62]'}`}>
                {dashboard.vps_ea_status}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-[#8998AC]">Rekonsiliasi MT5</span>
              <span className="font-semibold text-[#F0F4F8]">{dashboard.mt5_reconciliation_status}</span>
            </div>
            <div className="flex justify-between gap-2">
              <span className="text-[#8998AC] shrink-0">Heartbeat (UTC)</span>
              <span className="truncate text-[#8998AC]">
                {dashboard.last_heartbeat_utc
                  ? dashboard.last_heartbeat_utc.replace('T', ' ').slice(0, 19)
                  : 'Belum ada'}
              </span>
            </div>
          </div>
        </div>

        {/* Card 2: Single Active Trade Cycle Lock */}
        <div className="dbs-card p-4 flex flex-col justify-between gap-2.5">
          <div className="space-y-2.5">
            <div className="flex items-center gap-2 text-sm font-bold text-[#F0F4F8]">
              <Lock className="h-4 w-4 text-[#D6AE63]" />
              <span>Single Active Trade Cycle Lock</span>
            </div>
            <div className="space-y-2 text-xs">
              <div className="flex justify-between">
                <span className="text-[#8998AC]">Status Siklus</span>
                <span
                  className={`font-bold ${
                    dashboard.trade_cycle.state === 'IDLE'
                      ? 'text-[#16C784]'
                      : dashboard.trade_cycle.state === 'ERROR_LOCKED'
                        ? 'text-[#EA5B62]'
                        : 'text-[#E8B85C]'
                  }`}
                >
                  {dashboard.trade_cycle.state}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-[#8998AC]">Status Lock</span>
                <span className="font-semibold text-[#F0F4F8]">
                  {dashboard.trade_cycle.is_locked ? 'TERKUNCI (1 ACTIVE)' : 'TERBUKA (IDLE)'}
                </span>
              </div>
            </div>
          </div>

          <div className="flex items-center justify-center py-2">
            <div
              className={`flex h-12 w-12 items-center justify-center rounded-full border-2 ${
                dashboard.trade_cycle.state === 'ERROR_LOCKED'
                  ? 'border-[#EA5B62] bg-[#EA5B62]/15 text-[#EA5B62]'
                  : dashboard.trade_cycle.is_locked
                    ? 'border-[#D6AE63] bg-[#D6AE63]/15 text-[#D6AE63]'
                    : 'border-[#19C7C8] bg-[#19C7C8]/15 text-[#19C7C8]'
              }`}
            >
              {dashboard.trade_cycle.is_locked ? <Lock className="h-5 w-5" /> : <Unlock className="h-5 w-5" />}
            </div>
          </div>
        </div>

        {/* Card 3: AI Center */}
        <div className="dbs-card p-4 space-y-2.5">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 text-sm font-bold text-[#F0F4F8]">
              <BrainCircuit className="h-4 w-4 text-[#19C7C8]" />
              <span>AI Center</span>
            </div>
            <span
              className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                dashboard.ai.enabled === false
                  ? 'bg-[#EA5B62]/15 text-[#EA5B62] border border-[#EA5B62]/45'
                  : dashboard.ai.model
                    ? 'bg-[#16C784]/15 text-[#16C784] border border-[#16C784]/40'
                    : 'bg-[#E8B85C]/15 text-[#E8B85C] border border-[#E8B85C]/40'
              }`}
            >
              {dashboard.ai.enabled === false
                ? 'PAUSED (OFF)'
                : dashboard.ai.model
                  ? 'Aktif'
                  : 'Belum Dipilih'}
            </span>
          </div>
          <div className="space-y-2 text-xs tabular-nums">
            <div className="flex justify-between gap-2">
              <span className="text-[#8998AC]">Provider / Model</span>
              <span className="truncate font-semibold text-[#F0F4F8]">
                {dashboard.ai.provider || '—'} / {dashboard.ai.model || '—'}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-[#8998AC]">AI Usage (30d)</span>
              <span className="text-[#F0F4F8]">
                {aiUsage ? `${aiUsage.total_requests} req (${aiUsage.cache_hits} cache)` : '0 req'}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-[#8998AC]">Estimasi Biaya Bln</span>
              <span className="text-[#D6AE63]">
                {aiCost
                  ? `$${aiCost.monthly_estimated_cost_usd.toFixed(4)} / $${aiCost.monthly_budget_usd.toFixed(2)}`
                  : `$0.0000 / $${dashboard.ai.monthly_budget_usd.toFixed(2)}`}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-[#8998AC]">Status Analisis</span>
              <span
                className={
                  dashboard.ai.enabled === false
                    ? 'text-[#EA5B62] font-bold'
                    : aiCost?.hard_stop_triggered && !dashboard.full_ai_mode?.enabled
                      ? 'text-[#EA5B62] font-bold'
                      : 'text-[#16C784]'
                }
              >
                {dashboard.ai.enabled === false
                  ? 'AI PAUSED (0 Token)'
                  : dashboard.ai.operating_mode === 'HYBRID'
                    ? `HYBRID (${dashboard.full_ai_mode?.latest_decision || 'SIAP'})`
                    : dashboard.full_ai_mode?.enabled
                      ? `FULL AI (${dashboard.full_ai_mode.latest_decision || 'SIAP'})`
                      : dashboard.ai.model
                        ? 'STANDARD (Konfirmasi)'
                        : 'WAIT / No Trade'}
              </span>
            </div>
          </div>
        </div>

        {/* Card 4: Risk Guard */}
        <div className="dbs-card p-4 space-y-2.5">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 text-sm font-bold text-[#F0F4F8]">
              <ShieldCheck className="h-4 w-4 text-[#D6AE63]" />
              <span>Risk Guard</span>
            </div>
            <span
              className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                dashboard.risk_status.is_risk_off
                  ? 'bg-[#EA5B62]/20 text-[#EA5B62] border border-[#EA5B62]/60'
                  : dashboard.risk_status.risk_mode === 'AGGRESSIVE'
                    ? 'bg-[#E8B85C]/20 text-[#E8B85C] border border-[#E8B85C]/50'
                    : dashboard.risk_status.configured
                      ? 'bg-[#16C784]/15 text-[#16C784] border border-[#16C784]/40'
                      : 'bg-[#E8B85C]/15 text-[#E8B85C] border border-[#E8B85C]/40'
              }`}
            >
              {dashboard.risk_status.is_risk_off
                ? 'RISK OFF'
                : dashboard.risk_status.risk_mode || (dashboard.risk_status.configured ? 'Dikonfirmasi' : 'Belum Diatur')}
            </span>
          </div>
          <div className="space-y-2 text-xs tabular-nums">
            <div className="flex justify-between">
              <span className="text-[#8998AC]">Daily Loss Limit</span>
              <span className="text-[#F0F4F8]">
                {rg?.max_daily_loss_pct != null ? `${rg.max_daily_loss_pct}%` : '—'}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-[#8998AC]">Max Drawdown</span>
              <span className="text-[#F0F4F8]">
                {rg?.max_drawdown_pct != null ? `${rg.max_drawdown_pct}%` : '—'}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-[#8998AC]">Max Open Positions</span>
              <span className="font-bold text-[#19C7C8]">1 (Single Cycle)</span>
            </div>
            <div className="flex justify-between">
              <span className="text-[#8998AC]">Lot Policy</span>
              <span className="text-[#F0F4F8]">
                {rg?.lot_mode === 'MANUAL'
                  ? `Manual (${rg.configured_lot ?? '—'})`
                  : rg?.lot_mode === 'AUTO'
                    ? `Auto (${rg.auto_risk_percent ?? '—'}%)`
                    : '—'}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-[#8998AC]">Max Spread</span>
              <span className="text-[#F0F4F8]">
                {rg?.max_spread_points != null ? `${rg.max_spread_points} pts` : '—'}
              </span>
            </div>
          </div>
        </div>
      </div>

      {/* Row 4: Trading Performance (30 Hari) — 100% Real Aggregated Deals */}
      <div className="dbs-card p-4">
        <div className="flex items-center justify-between mb-3">
          <h2 className="font-display text-sm font-bold text-[#F0F4F8] flex items-center gap-2">
            <BarChart3 className="h-4 w-4 text-[#D6AE63]" /> Performa Trading (30 Hari — Data Riil MT5)
          </h2>
          <span className="text-[11px] text-[#8998AC]">
            {perf && perf.total_trades > 0 ? 'Terverifikasi Deal MT5' : 'Belum ada deal tertutup 30 hari terakhir'}
          </span>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-3 tabular-nums">
          {[
            { label: 'Total Trade', value: String(perf?.total_trades ?? 0), cls: 'text-[#F0F4F8]' },
            { label: 'Win Trade', value: String(perf?.winning_trades ?? 0), cls: 'text-[#16C784]' },
            { label: 'Loss Trade', value: String(perf?.losing_trades ?? 0), cls: 'text-[#EA5B62]' },
            { label: 'Win Rate', value: perf && perf.total_trades > 0 ? `${perf.win_rate_pct.toFixed(2)}%` : '—', cls: 'text-[#19C7C8]' },
            {
              label: 'Net Profit',
              value: fmtUsd(perf?.net_profit ?? 0),
              cls: (perf?.net_profit ?? 0) >= 0 ? 'text-[#16C784]' : 'text-[#EA5B62]',
            },
            { label: 'Profit Factor', value: perf && perf.total_trades > 0 ? perf.profit_factor.toFixed(2) : '—', cls: 'text-[#D6AE63]' },
            {
              label: 'Max Drawdown',
              value: perf && perf.total_trades > 0 ? `-${perf.max_drawdown_pct.toFixed(2)}%` : '0.00%',
              cls: 'text-[#EA5B62]',
            },
          ].map((stat) => (
            <div
              key={stat.label}
              className="rounded-xl border border-[rgba(145,170,200,0.12)] bg-[#0B1422]/85 px-3 py-2.5"
            >
              <p className="text-[11px] text-[#8998AC]">{stat.label}</p>
              <p className={`font-display text-base sm:text-lg font-extrabold mt-0.5 ${stat.cls}`}>
                {stat.value}
              </p>
            </div>
          ))}
        </div>
      </div>

      {/* Row 5: Bottom Quick Action Controls (Limit Only — No Market Order Pathway) */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-3">
        <button
          type="button"
          disabled={actionBusy || dashboard.auto_trading_enabled}
          onClick={onStartAuto}
          className="dbs-btn-gold rounded-xl p-3.5 flex items-center gap-3 text-left disabled:opacity-50"
        >
          <PlayCircle className="h-7 w-7 text-[#D6AE63] shrink-0" />
          <div className="min-w-0">
            <p className="text-sm font-bold text-[#F0F4F8] truncate">Jalankan EA</p>
            <p className="text-[11px] text-[#8998AC] truncate">Aktifkan Auto Trade</p>
          </div>
        </button>

        <button
          type="button"
          disabled={actionBusy || !dashboard.auto_trading_enabled}
          onClick={onStopAuto}
          className="dbs-card p-3.5 flex items-center gap-3 text-left hover:border-[#EA5B62]/50 disabled:opacity-50"
        >
          <PauseCircle className="h-7 w-7 text-[#EA5B62] shrink-0" />
          <div className="min-w-0">
            <p className="text-sm font-bold text-[#F0F4F8] truncate">Hentikan EA</p>
            <p className="text-[11px] text-[#8998AC] truncate">Stop Entry Baru</p>
          </div>
        </button>

        <button
          type="button"
          onClick={() => onNavigate('risk')}
          className="dbs-card p-3.5 flex items-center gap-3 text-left hover:border-[#19C7C8]/50"
        >
          <SlidersHorizontal className="h-7 w-7 text-[#19C7C8] shrink-0" />
          <div className="min-w-0">
            <p className="text-sm font-bold text-[#F0F4F8] truncate">Pengaturan EA</p>
            <p className="text-[11px] text-[#8998AC] truncate">Parameter & Risk</p>
          </div>
        </button>

        <button
          type="button"
          onClick={() => onNavigate('backtesting')}
          className="dbs-card p-3.5 flex items-center gap-3 text-left hover:border-[#19C7C8]/50"
        >
          <FlaskConical className="h-7 w-7 text-[#19C7C8] shrink-0" />
          <div className="min-w-0">
            <p className="text-sm font-bold text-[#F0F4F8] truncate">Backtesting</p>
            <p className="text-[11px] text-[#8998AC] truncate">Uji Strategi</p>
          </div>
        </button>

        <button
          type="button"
          onClick={() => onNavigate('reports')}
          className="dbs-card p-3.5 flex items-center gap-3 text-left hover:border-[#D6AE63]/50 col-span-2 sm:col-span-1"
        >
          <BarChart3 className="h-7 w-7 text-[#D6AE63] shrink-0" />
          <div className="min-w-0">
            <p className="text-sm font-bold text-[#F0F4F8] truncate">Laporan</p>
            <p className="text-[11px] text-[#8998AC] truncate">Performa & Statistik</p>
          </div>
        </button>
      </div>
    </div>
  );
};
