import React, { useEffect, useMemo, useState } from 'react';
import {
  AlertOctagon,
  CandlestickChart,
  Download,
  History,
  PauseCircle,
  PlayCircle,
  Search,
  ShieldCheck,
} from 'lucide-react';
import { dbsApi, downloadTextFile } from '../api/client';
import type { DashboardData, DealRecord, MarketCandlesResponse } from '../types/api';
import { LightweightXauChart } from '../components/chart/LightweightXauChart';

interface TradingPageProps {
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
    }
  };

  useEffect(() => {
    void load();
  }, [dashboard?.trade_cycle.state]);

  const handleToggle = async (start: boolean) => {
    setBusy(true);
    try {
      if (start) await dbsApi.startTrading();
      else await dbsApi.stopTrading();
      onNotify(start ? 'Auto Trading diaktifkan (terkonfirmasi backend).' : 'Entry baru dihentikan. SL/TP broker tetap aktif.');
      onGlobalRefresh();
    } catch (err) {
      onNotify((err as Error).message, true);
    } finally {
      setBusy(false);
    }
  };

  const handleEmergencySubmit = async () => {
    setEmgStatus('pending');
    try {
      await dbsApi.emergencyStop({
        cancel_pending_orders: emgCancelPending,
        confirm_close_open_positions: emgClosePositions,
        reason: 'Operator triggered Emergency Stop from DBS TRADE PRO Web',
      });
      setEmgStatus('confirmed');
      setEmgModal(false);
      onNotify('Emergency Stop dikirim ke backend & antrean EA. Penutupan final menunggu konfirmasi MT5.');
      onGlobalRefresh();
      await load();
    } catch (err) {
      setEmgStatus('failed');
      onNotify((err as Error).message, true);
    }
  };

  return (
    <div className="space-y-4">
      <div className="dbs-card-gold p-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-lg font-extrabold text-[#F0F4F8] flex items-center gap-2">
            <CandlestickChart className="h-5 w-5 text-[#19C7C8]" /> Trading Execution Control
          </h1>
          <p className="text-xs text-[#8998AC]">
            {dashboard?.full_ai_mode?.market_execution_active
              ? 'Mode Eksekusi: Direct Market Order (BUY_NOW / SELL_NOW) • Single Active Cycle Lock aktif.'
              : 'Mode Eksekusi: Pending Limit (BUY_LIMIT / SELL_LIMIT) • Single Active Cycle Lock aktif.'}
            {dashboard?.position_protection?.auto_breakeven_enabled
              ? ` • Auto BEP: ON (${dashboard.position_protection.breakeven_trigger_pct}% TP)`
              : ''}
            {dashboard?.position_protection?.trailing_stop_enabled
              ? ` • Trailing: ON (${dashboard.position_protection.trailing_distance_points} pts)`
              : ''}
          </p>
        </div>
        <div className="flex items-center gap-2 flex-wrap">
          <button
            type="button"
            disabled={busy || Boolean(dashboard?.auto_trading_enabled)}
            onClick={() => handleToggle(true)}
            className="inline-flex items-center gap-1.5 rounded-xl bg-[#16C784] px-3.5 py-2 text-xs font-extrabold text-[#070D17] hover:bg-[#16C784]/90 disabled:opacity-45"
          >
            <PlayCircle className="h-4 w-4" /> START AUTO
          </button>
          <button
            type="button"
            disabled={busy || !dashboard?.auto_trading_enabled}
            onClick={() => handleToggle(false)}
            className="inline-flex items-center gap-1.5 rounded-xl border border-[#E8B85C]/50 bg-[#E8B85C]/15 px-3.5 py-2 text-xs font-bold text-[#E8B85C] disabled:opacity-45"
          >
            <PauseCircle className="h-4 w-4" /> STOP ENTRY
          </button>
          <button
            type="button"
            onClick={() => {
              setEmgStatus('idle');
              setEmgModal(true);
            }}
            className="inline-flex items-center gap-1.5 rounded-xl bg-[#EA5B62] px-3.5 py-2 text-xs font-extrabold text-white hover:bg-[#EA5B62]/90"
          >
            <AlertOctagon className="h-4 w-4" /> EMERGENCY STOP
          </button>
        </div>
      </div>

      {emgStatus !== 'idle' && (
        <div className="rounded-xl border border-[#EA5B62]/45 bg-[#EA5B62]/10 px-4 py-2.5 text-xs text-[#F0F4F8] flex items-center justify-between">
          <span>
            Status Emergency Stop:{' '}
            <strong className="uppercase text-[#EA5B62]">{emgStatus}</strong> — entry baru diblokir, status penutupan posisi tetap mengikuti verifikasi broker MT5.
          </span>
        </div>
      )}

      <LightweightXauChart
        chartData={chartData}
        selectedTimeframe={selectedTimeframe}
        onSelectTimeframe={onSelectTimeframe}
        onRefresh={onRefreshChart}
        eaOnline={dashboard?.vps_ea_status === 'ONLINE'}
        wsConnected={wsConnected}
        lastHeartbeatUtc={dashboard?.last_heartbeat_utc}
      />

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="dbs-card p-4 space-y-3">
          <h2 className="font-display text-sm font-bold text-[#D6AE63]">
            Pending Limit Orders ({orders.length})
          </h2>
          {orders.length === 0 ? (
            <p className="text-xs text-[#8998AC] py-4">Tidak ada pending order aktif.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs tabular-nums">
                <thead className="text-[#8998AC] border-b border-[rgba(145,170,200,0.14)]">
                  <tr>
                    <th className="py-2 pr-3">Ticket</th>
                    <th className="py-2 pr-3">Type</th>
                    <th className="py-2 pr-3">Vol</th>
                    <th className="py-2 pr-3">Entry / SL / TP</th>
                    <th className="py-2">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[rgba(145,170,200,0.08)]">
                  {orders.slice(0, 10).map((o) => (
                    <tr key={String(o.id)}>
                      <td className="py-2 pr-3 font-semibold">#{String(o.broker_ticket)}</td>
                      <td className="py-2 pr-3 text-[#19C7C8] font-bold">{String(o.order_type)}</td>
                      <td className="py-2 pr-3">{String(o.volume)}</td>
                      <td className="py-2 pr-3">
                        {String(o.price_open)} / <span className="text-[#EA5B62]">{String(o.sl)}</span> /{' '}
                        <span className="text-[#16C784]">{String(o.tp)}</span>
                      </td>
                      <td className="py-2">{String(o.status)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="dbs-card p-4 space-y-3">
          <h2 className="font-display text-sm font-bold text-[#19C7C8]">
            MT5 Positions ({positions.length})
          </h2>
          {positions.length === 0 ? (
            <p className="text-xs text-[#8998AC] py-4">Tidak ada posisi terbuka atau historis posisi tercatat.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs tabular-nums">
                <thead className="text-[#8998AC] border-b border-[rgba(145,170,200,0.14)]">
                  <tr>
                    <th className="py-2 pr-3">Ticket</th>
                    <th className="py-2 pr-3">Dir</th>
                    <th className="py-2 pr-3">Vol</th>
                    <th className="py-2 pr-3">Entry</th>
                    <th className="py-2 pr-3">P/L</th>
                    <th className="py-2">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[rgba(145,170,200,0.08)]">
                  {positions.slice(0, 10).map((p) => (
                    <tr key={String(p.id)}>
                      <td className="py-2 pr-3 font-semibold">#{String(p.broker_position_ticket)}</td>
                      <td className="py-2 pr-3 font-bold text-[#D6AE63]">{String(p.direction)}</td>
                      <td className="py-2 pr-3">{String(p.volume_current)}</td>
                      <td className="py-2 pr-3">{String(p.price_open)}</td>
                      <td
                        className={`py-2 pr-3 font-bold ${
                          Number(p.floating_profit || p.realized_profit || 0) >= 0
                            ? 'text-[#16C784]'
                            : 'text-[#EA5B62]'
                        }`}
                      >
                        ${Number(p.floating_profit || p.realized_profit || 0).toFixed(2)}
                      </td>
                      <td className="py-2">{String(p.status)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>

      {/* Detected Signals Audit */}
      <div className="dbs-card p-4 space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="font-display text-sm font-bold text-[#F0F4F8]">
            Recent Setup Evaluations ({signals.length})
          </h2>
          <span className="inline-flex items-center gap-1 text-[11px] text-[#16C784]">
            <ShieldCheck className="h-3.5 w-3.5" /> Single Active Cycle Protected
          </span>
        </div>
        {signals.length === 0 ? (
          <p className="text-xs text-[#8998AC]">Belum ada sinyal kandidat terdeteksi.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs tabular-nums">
              <thead className="text-[#8998AC] border-b border-[rgba(145,170,200,0.14)]">
                <tr>
                  <th className="py-2 pr-3">Setup ID</th>
                  <th className="py-2 pr-3">Mode</th>
                  <th className="py-2 pr-3">Order</th>
                  <th className="py-2 pr-3">Score / R:R</th>
                  <th className="py-2">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[rgba(145,170,200,0.08)]">
                {signals.slice(0, 10).map((s) => (
                  <tr key={String(s.setup_id)}>
                    <td className="py-2 pr-3 font-mono text-[11px]">{String(s.setup_id)}</td>
                    <td className="py-2 pr-3">{String(s.mode)}</td>
                    <td className="py-2 pr-3 text-[#19C7C8] font-bold">{String(s.order_type)}</td>
                    <td className="py-2 pr-3">
                      {String(s.confluence_score)} / {String(s.risk_reward)}R
                    </td>
                    <td className="py-2">{String(s.status)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Explicit Emergency Stop Confirmation Modal */}
      {emgModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4">
          <div className="w-full max-w-md rounded-2xl border border-[#EA5B62]/60 bg-[#0B1422] p-6 space-y-4 shadow-2xl">
            <h3 className="font-display text-base font-extrabold text-[#EA5B62] flex items-center gap-2">
              <AlertOctagon className="h-5 w-5" /> Konfirmasi Emergency Stop
            </h3>
            <p className="text-xs text-[#8998AC] leading-relaxed">
              Seluruh entry baru akan segera diblokir di backend. Posisi hanya dianggap tertutup setelah MT5 mengonfirmasi melalui rekonsiliasi.
            </p>
            <label className="flex items-center gap-2.5 text-xs text-[#F0F4F8]">
              <input
                type="checkbox"
                checked={emgCancelPending}
                onChange={(e) => setEmgCancelPending(e.target.checked)}
              />
              Batalkan Pending Limit Order aktif (kirim perintah `CANCEL_PENDING`)
            </label>
            <label className="flex items-center gap-2.5 text-xs text-[#EA5B62] font-semibold">
              <input
                type="checkbox"
                checked={emgClosePositions}
                onChange={(e) => setEmgClosePositions(e.target.checked)}
              />
              Saya konfirmasi eksplisit untuk menutup posisi terbuka di MT5 (`CLOSE_POSITION`)
            </label>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setEmgModal(false)}
                className="rounded-xl border border-[rgba(145,170,200,0.2)] px-4 py-2 text-xs text-[#8998AC]"
              >
                Batal
              </button>
              <button
                type="button"
                disabled={emgStatus === 'pending'}
                onClick={handleEmergencySubmit}
                className="rounded-xl bg-[#EA5B62] px-4 py-2 text-xs font-extrabold text-white"
              >
                {emgStatus === 'pending' ? 'Mengirim...' : 'EKSEKUSI EMERGENCY STOP'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

function sanitizeCsvCell(v: string | number): string {
  const s = String(v);
  const safe = /^[=+\-@]/.test(s) ? `'${s}` : s;
  return `"${safe.replace(/"/g, '""')}"`;
}

export const TradeHistoryPage: React.FC<{ onNotify: (m: string, err?: boolean) => void }> = ({
  onNotify,
}) => {
  const [deals, setDeals] = useState<DealRecord[]>([]);
  const [query, setQuery] = useState('');
  const [dirFilter, setDirFilter] = useState<'ALL' | 'BUY' | 'SELL'>('ALL');
  const [page, setPage] = useState(1);
  const pageSize = 15;

  useEffect(() => {
    dbsApi.history().then(setDeals).catch((e) => onNotify((e as Error).message, true));
  }, [onNotify]);

  const filtered = useMemo(() => {
    return deals.filter((d) => {
      if (dirFilter !== 'ALL' && d.direction !== dirFilter) return false;
      if (query.trim()) {
        const q = query.trim().toLowerCase();
        return (
          String(d.broker_deal_ticket).includes(q) ||
          d.symbol.toLowerCase().includes(q) ||
          d.direction.toLowerCase().includes(q)
        );
      }
      return true;
    });
  }, [deals, query, dirFilter]);

  const totalPages = Math.max(1, Math.ceil(filtered.length / pageSize));
  const slice = filtered.slice((page - 1) * pageSize, page * pageSize);

  const exportCsv = () => {
    const header = ['Ticket', 'Symbol', 'EntryType', 'Direction', 'Volume', 'Price', 'Commission', 'Swap', 'Profit', 'TimeUTC'];
    const lines = [
      header.join(','),
      ...filtered.map((d) =>
        [
          d.broker_deal_ticket,
          d.symbol,
          d.entry_type,
          d.direction,
          d.volume,
          d.price,
          d.commission,
          d.swap,
          d.profit,
          d.deal_time_utc,
        ]
          .map(sanitizeCsvCell)
          .join(',')
      ),
    ];
    downloadTextFile(
      `dbs-trade-history-${new Date().toISOString().slice(0, 10)}.csv`,
      'text/csv',
      lines.join('\n')
    );
    onNotify('CSV riwayat transaksi berhasil diekspor.');
  };

  return (
    <div className="space-y-4">
      <div className="dbs-card-gold p-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-lg font-extrabold text-[#F0F4F8] flex items-center gap-2">
            <History className="h-5 w-5 text-[#D6AE63]" /> Trade History (Verified MT5 Deals)
          </h1>
          <p className="text-xs text-[#8998AC]">Seluruh riwayat eksekusi riil yang dilaporkan MT5 EA.</p>
        </div>
        <button
          type="button"
          disabled={filtered.length === 0}
          onClick={exportCsv}
          className="inline-flex items-center gap-1.5 rounded-xl border border-[#D6AE63]/50 bg-[#D6AE63]/15 px-3.5 py-2 text-xs font-bold text-[#D6AE63] disabled:opacity-40"
        >
          <Download className="h-3.5 w-3.5" /> Export CSV
        </button>
      </div>

      <div className="dbs-card p-4 space-y-3">
        <div className="flex flex-wrap items-center gap-2.5">
          <div className="relative flex-1 min-w-[200px]">
            <Search className="h-4 w-4 text-[#8998AC] absolute left-3 top-2.5" />
            <input
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
                setPage(1);
              }}
              placeholder="Cari ticket / simbol..."
              className="w-full rounded-xl border border-[rgba(145,170,200,0.2)] bg-[#070D17] pl-9 pr-3 py-2 text-xs text-[#F0F4F8]"
            />
          </div>
          {(['ALL', 'BUY', 'SELL'] as const).map((d) => (
            <button
              key={d}
              type="button"
              onClick={() => {
                setDirFilter(d);
                setPage(1);
              }}
              className={`rounded-lg px-3 py-2 text-xs font-bold border ${
                dirFilter === d
                  ? 'border-[#19C7C8] bg-[#19C7C8]/15 text-[#19C7C8]'
                  : 'border-[rgba(145,170,200,0.16)] bg-[#0B1422] text-[#8998AC]'
              }`}
            >
              {d}
            </button>
          ))}
        </div>

        {slice.length === 0 ? (
          <p className="py-10 text-center text-xs text-[#8998AC]">
            Belum ada riwayat deal tertutup dari MT5.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs tabular-nums">
              <thead className="text-[#8998AC] border-b border-[rgba(145,170,200,0.14)]">
                <tr>
                  <th className="py-2.5 pr-3">Ticket</th>
                  <th className="py-2.5 pr-3">Symbol</th>
                  <th className="py-2.5 pr-3">Dir / Type</th>
                  <th className="py-2.5 pr-3">Volume</th>
                  <th className="py-2.5 pr-3">Price</th>
                  <th className="py-2.5 pr-3">Comm / Swap</th>
                  <th className="py-2.5 pr-3">Profit</th>
                  <th className="py-2.5">Time (UTC)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[rgba(145,170,200,0.08)]">
                {slice.map((d) => (
                  <tr key={d.broker_deal_ticket} className="hover:bg-[#192D46]/40">
                    <td className="py-2.5 pr-3 font-semibold">#{d.broker_deal_ticket}</td>
                    <td className="py-2.5 pr-3">{d.symbol}</td>
                    <td className="py-2.5 pr-3 font-bold text-[#19C7C8]">
                      {d.direction} ({d.entry_type})
                    </td>
                    <td className="py-2.5 pr-3">{d.volume.toFixed(2)}</td>
                    <td className="py-2.5 pr-3">{d.price.toFixed(2)}</td>
                    <td className="py-2.5 pr-3 text-[#8998AC]">
                      {d.commission.toFixed(2)} / {d.swap.toFixed(2)}
                    </td>
                    <td
                      className={`py-2.5 pr-3 font-bold ${
                        d.profit >= 0 ? 'text-[#16C784]' : 'text-[#EA5B62]'
                      }`}
                    >
                      {d.profit >= 0 ? '+' : ''}${d.profit.toFixed(2)}
                    </td>
                    <td className="py-2.5 text-[#8998AC]">{d.deal_time_utc.replace('T', ' ').slice(0, 19)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <div className="flex items-center justify-between pt-2 text-xs text-[#8998AC]">
          <span>
            Showing {slice.length} of {filtered.length} deals
          </span>
          <div className="flex gap-2">
            <button
              type="button"
              disabled={page <= 1}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              className="rounded-lg border border-[rgba(145,170,200,0.16)] px-3 py-1 disabled:opacity-40"
            >
              Prev
            </button>
            <span className="py-1 tabular-nums">
              {page} / {totalPages}
            </span>
            <button
              type="button"
              disabled={page >= totalPages}
              onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
              className="rounded-lg border border-[rgba(145,170,200,0.16)] px-3 py-1 disabled:opacity-40"
            >
              Next
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
