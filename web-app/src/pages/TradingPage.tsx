import React, { useEffect, useState } from 'react';
import {
  AlertOctagon,
  CandlestickChart,
  PauseCircle,
  PlayCircle,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import { dbsApi } from '../api/client';
import type { DashboardData, MarketCandlesResponse } from '../types/api';
import { LightweightXauChart } from '../components/chart/LightweightXauChart';
import {
  AlertBanner,
  Button,
  ConfirmModal,
  EmptyState,
  HeroBanner,
  SectionHeader,
  StatusPill,
  SurfaceCard,
} from '../components/ui';

export interface TradingPageProps {
  dashboard: DashboardData | null;
  chartData: MarketCandlesResponse | null;
  selectedTimeframe: string;
  onSelectTimeframe: (tf: string) => void;
  onRefreshChart: () => void;
  wsConnected: boolean;
  onGlobalRefresh: () => void;
  onNotify: (msg: string, isError?: boolean) => void;
}

export const TradingPage: React.FC<TradingPageProps> = ({
  dashboard,
  chartData,
  selectedTimeframe,
  onSelectTimeframe,
  onRefreshChart,
  wsConnected,
  onGlobalRefresh,
  onNotify,
}) => {
  const [orders, setOrders] = useState<Array<Record<string, unknown>>>([]);
  const [positions, setPositions] = useState<Array<Record<string, unknown>>>([]);
  const [signals, setSignals] = useState<Array<Record<string, unknown>>>([]);
  const [loadingLists, setLoadingLists] = useState(true);
  const [busy, setBusy] = useState(false);

  // Explicit Emergency Stop Confirmation State Machine (requested -> pending -> confirmed/failed)
  const [emgModal, setEmgModal] = useState(false);
  const [emgCancelPending, setEmgCancelPending] = useState(true);
  const [emgClosePositions, setEmgClosePositions] = useState(false);
  const [emgStatus, setEmgStatus] = useState<'idle' | 'pending' | 'confirmed' | 'failed'>('idle');

  const load = async () => {
    try {
      const [o, p, s] = await Promise.all([dbsApi.orders(), dbsApi.positions(), dbsApi.signals()]);
      setOrders(o);
      setPositions(p);
      setSignals(s);
    } catch (err) {
      onNotify((err as Error).message, true);
    } finally {
      setLoadingLists(false);
    }
  };

  useEffect(() => {
    if (!dashboard?.has_account) {
      setLoadingLists(false);
      return;
    }
    void load();
  }, [dashboard?.has_account, dashboard?.trade_cycle?.state]);

  const handleToggle = async (start: boolean) => {
    if (busy) return;
    setBusy(true);
    try {
      if (start) await dbsApi.startTrading();
      else await dbsApi.stopTrading();
      onNotify(
        start
          ? 'Auto Trading diaktifkan (terkonfirmasi backend).'
          : 'Entry baru dihentikan. SL/TP broker tetap melindungi posisi terbuka.'
      );
      onGlobalRefresh();
    } catch (err) {
      onNotify((err as Error).message, true);
    } finally {
      setBusy(false);
    }
  };

  const handleEmergencySubmit = async () => {
    if (emgStatus === 'pending') return;
    setEmgStatus('pending');
    try {
      const res = await dbsApi.emergencyStop({
        cancel_pending_orders: emgCancelPending,
        confirm_close_open_positions: emgClosePositions,
        reason: 'Operator triggered Emergency Stop from DBS TRADE PRO Workstation',
      });
      setEmgStatus('confirmed');
      setEmgModal(false);
      const queued = Array.isArray(res.queued_commands) ? res.queued_commands.length : 0;
      onNotify(
        queued > 0
          ? `Emergency Stop aktif (${queued} perintah MT5 diantrekan). Penutupan final menunggu konfirmasi MT5.`
          : 'Emergency Stop aktif: entry baru diblokir (tidak ada perintah close/cancel yang diantrekan di DB).'
      );
      onGlobalRefresh();
      await load();
    } catch (err) {
      setEmgStatus('failed');
      onNotify((err as Error).message, true);
    }
  };

  const isMarketActive = Boolean(dashboard?.full_ai_mode?.market_execution_active);
  const prot = dashboard?.position_protection;
  // BUG-026: Separate active orders/positions from historical rows for accurate header counts
  const activeOrdersList = orders.filter((o) =>
    ['PENDING', 'PLACED', 'ACTIVE'].includes(String(o.status).toUpperCase())
  );
  const openPositionsList = positions.filter((p) =>
    ['OPEN', 'PARTIAL', 'CLOSING'].includes(String(p.status).toUpperCase())
  );
  const displayedOrders = activeOrdersList.length > 0 ? activeOrdersList : orders;
  const displayedPositions = openPositionsList.length > 0 ? openPositionsList : positions;

  return (
    <div className="space-y-4">
      <HeroBanner
        icon={<CandlestickChart className="h-5 w-5" />}
        title="Trading Execution Workstation"
        subtitle={
          isMarketActive
            ? 'Direct Market Order (BUY_NOW / SELL_NOW) • Single Active Cycle Lock aktif.'
            : 'Pending Limit Order (BUY_LIMIT / SELL_LIMIT) • Single Active Cycle Lock aktif.'
        }
        badge={
          <div className="flex flex-wrap gap-1.5">
            <StatusPill tone={dashboard?.auto_trading_enabled ? 'positive' : 'neutral'} dot pulse={Boolean(dashboard?.auto_trading_enabled)}>
              {dashboard?.auto_trading_enabled ? 'AUTO RUNNING' : 'STANDBY'}
            </StatusPill>
            {prot?.auto_breakeven_enabled && (
              <StatusPill tone="positive">BEP {prot.breakeven_trigger_pct}% TP</StatusPill>
            )}
            {prot?.trailing_stop_enabled && (
              <StatusPill tone="gold">Trailing {prot.trailing_distance_points} pts</StatusPill>
            )}
          </div>
        }
        actions={
          <>
            <Button
              variant="gold"
              size="sm"
              loading={busy}
              disabled={Boolean(dashboard?.auto_trading_enabled)}
              icon={<PlayCircle className="h-4 w-4" />}
              onClick={() => void handleToggle(true)}
            >
              START AUTO
            </Button>
            <Button
              variant="secondary"
              size="sm"
              disabled={busy || !dashboard?.auto_trading_enabled}
              icon={<PauseCircle className="h-4 w-4 text-[#F0B949]" />}
              onClick={() => void handleToggle(false)}
            >
              STOP ENTRY
            </Button>
            <Button
              variant="danger"
              size="sm"
              icon={<AlertOctagon className="h-4 w-4" />}
              onClick={() => {
                setEmgStatus('idle');
                setEmgModal(true);
              }}
            >
              EMERGENCY STOP
            </Button>
          </>
        }
      />

      {emgStatus !== 'idle' && (
        <AlertBanner tone="danger" icon={<AlertOctagon className="h-4 w-4" />} title={`Emergency Stop: ${emgStatus.toUpperCase()}`}>
          Entry baru diblokir. Status penutupan posisi tetap mengikuti verifikasi broker MT5.
        </AlertBanner>
      )}

      {/* Live Execution Chart */}
      <LightweightXauChart
        chartData={chartData}
        activeSymbol={dashboard?.active_symbol}
        selectedTimeframe={selectedTimeframe}
        onSelectTimeframe={onSelectTimeframe}
        onRefresh={onRefreshChart}
        eaOnline={dashboard?.vps_ea_status === 'ONLINE'}
        wsConnected={wsConnected}
        lastHeartbeatUtc={dashboard?.last_heartbeat_utc}
      />

      {/* Pending Orders & MT5 Positions */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <SurfaceCard padding="md" className="space-y-3">
          <SectionHeader
            title={`Pending Limit Orders (${activeOrdersList.length} aktif / ${orders.length} total)`}
            right={<StatusPill tone="gold">Broker Synced</StatusPill>}
          />
          {loadingLists ? (
            <div className="h-28 rounded-xl bg-[#070D18]/70 animate-pulse" />
          ) : displayedOrders.length === 0 ? (
            <EmptyState compact title="Tidak ada pending order aktif" />
          ) : (
            <>
              <div className="hidden sm:block overflow-x-auto">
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
                    {displayedOrders.slice(0, 10).map((o) => (
                      <tr key={String(o.id)} className="hover:bg-[#142238]/50">
                        <td className="py-2 pr-3 font-semibold text-[#EEF3F9]">#{String(o.broker_ticket)}</td>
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
              <div className="sm:hidden space-y-2 font-mono-num text-xs">
                {displayedOrders.slice(0, 10).map((o) => (
                  <div key={String(o.id)} className="dbs-surface-inset p-3 space-y-1">
                    <div className="flex justify-between">
                      <span className="font-bold text-[#EEF3F9]">#{String(o.broker_ticket)}</span>
                      <StatusPill tone="gold">{String(o.order_type)}</StatusPill>
                    </div>
                    <p className="text-[11px] text-[#92A4BC]">
                      Vol {String(o.volume)} • Entry {String(o.price_open)} • SL{' '}
                      <span className="text-[#F0525A]">{String(o.sl)}</span> • TP{' '}
                      <span className="text-[#16C784]">{String(o.tp)}</span>
                    </p>
                  </div>
                ))}
              </div>
            </>
          )}
        </SurfaceCard>

        <SurfaceCard padding="md" className="space-y-3">
          <SectionHeader
            title={`MT5 Positions (${openPositionsList.length} aktif / ${positions.length} total)`}
            right={<StatusPill tone="teal">MT5 Truth</StatusPill>}
          />
          {loadingLists ? (
            <div className="h-28 rounded-xl bg-[#070D18]/70 animate-pulse" />
          ) : displayedPositions.length === 0 ? (
            <EmptyState compact title="Tidak ada posisi tercatat" />
          ) : (
            <>
              <div className="hidden sm:block overflow-x-auto">
                <table className="w-full text-left text-xs font-mono-num">
                  <thead className="text-[11px] text-[#64768E] border-b border-[rgba(148,176,212,0.12)]">
                    <tr>
                      <th className="py-2 pr-3">Ticket</th>
                      <th className="py-2 pr-3">Dir</th>
                      <th className="py-2 pr-3">Vol</th>
                      <th className="py-2 pr-3">Entry</th>
                      <th className="py-2 pr-3">P/L</th>
                      <th className="py-2">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[rgba(148,176,212,0.08)]">
                    {displayedPositions.slice(0, 10).map((p) => {
                      const pl = Number(p.floating_profit || p.realized_profit || 0);
                      return (
                        <tr key={String(p.id)} className="hover:bg-[#142238]/50">
                          <td className="py-2 pr-3 font-semibold text-[#EEF3F9]">
                            #{String(p.broker_position_ticket)}
                          </td>
                          <td className="py-2 pr-3">
                            <StatusPill tone={String(p.direction) === 'BUY' ? 'positive' : 'negative'}>
                              {String(p.direction)}
                            </StatusPill>
                          </td>
                          <td className="py-2 pr-3">{String(p.volume_current)}</td>
                          <td className="py-2 pr-3">{String(p.price_open)}</td>
                          <td
                            className={`py-2 pr-3 font-bold ${
                              pl >= 0 ? 'text-[#16C784]' : 'text-[#F0525A]'
                            }`}
                          >
                            {pl >= 0 ? '+' : '-'}${Math.abs(pl).toFixed(2)}
                          </td>
                          <td className="py-2">
                            <StatusPill tone={['OPEN', 'PARTIAL'].includes(String(p.status)) ? 'teal' : 'neutral'}>
                              {String(p.status)}
                            </StatusPill>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
              <div className="sm:hidden space-y-2 font-mono-num text-xs">
                {displayedPositions.slice(0, 10).map((p) => {
                  const pl = Number(p.floating_profit || p.realized_profit || 0);
                  return (
                    <div key={String(p.id)} className="dbs-surface-inset p-3 space-y-1">
                      <div className="flex justify-between items-center">
                        <span className="font-bold text-[#EEF3F9]">#{String(p.broker_position_ticket)}</span>
                        <span className={`font-bold ${pl >= 0 ? 'text-[#16C784]' : 'text-[#F0525A]'}`}>
                          {pl >= 0 ? '+' : '-'}${Math.abs(pl).toFixed(2)}
                        </span>
                      </div>
                      <p className="text-[11px] text-[#92A4BC]">
                        {String(p.direction)} • {String(p.volume_current)} lot @ {String(p.price_open)} • {String(p.status)}
                      </p>
                    </div>
                  );
                })}
              </div>
            </>
          )}
        </SurfaceCard>
      </div>

      {/* Detected Setup Evaluations Audit */}
      <SurfaceCard padding="md" className="space-y-3">
        <SectionHeader
          icon={<Sparkles className="h-4 w-4" />}
          title={`Recent Setup Evaluations (${signals.length})`}
          right={
            <StatusPill tone="positive" icon={<ShieldCheck className="h-3 w-3" />}>
              Single Active Cycle Protected
            </StatusPill>
          }
        />
        {signals.length === 0 ? (
          <EmptyState compact title="Belum ada sinyal kandidat terdeteksi" />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs font-mono-num">
              <thead className="text-[11px] text-[#64768E] border-b border-[rgba(148,176,212,0.12)]">
                <tr>
                  <th className="py-2 pr-3">Setup ID</th>
                  <th className="py-2 pr-3">Mode</th>
                  <th className="py-2 pr-3">Order</th>
                  <th className="py-2 pr-3">Score / R:R</th>
                  <th className="py-2">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[rgba(148,176,212,0.08)]">
                {signals.slice(0, 10).map((s) => (
                  <tr key={String(s.setup_id)} className="hover:bg-[#142238]/50">
                    <td className="py-2 pr-3 text-[11px] text-[#EEF3F9]">{String(s.setup_id)}</td>
                    <td className="py-2 pr-3 text-[#92A4BC]">{String(s.mode)}</td>
                    <td className="py-2 pr-3 text-[#1ED3D4] font-bold">{String(s.order_type)}</td>
                    <td className="py-2 pr-3">
                      {String(s.confluence_score)} / {String(s.risk_reward)}R
                    </td>
                    <td className="py-2">
                      <StatusPill tone="neutral">{String(s.status)}</StatusPill>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </SurfaceCard>

      {/* Explicit Emergency Stop Confirmation Modal */}
      <ConfirmModal
        open={emgModal}
        onClose={() => setEmgModal(false)}
        title="Konfirmasi Emergency Stop"
        icon={<AlertOctagon className="h-5 w-5" />}
        tone="danger"
        confirmLabel="EKSEKUSI EMERGENCY STOP"
        loading={emgStatus === 'pending'}
        onConfirm={handleEmergencySubmit}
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
          <span>Saya konfirmasi eksplisit untuk menutup posisi terbuka di MT5 (`CLOSE_POSITION`)</span>
        </label>
      </ConfirmModal>
    </div>
  );
};
