import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  CheckCircle2,
  Download,
  History,
  RefreshCw,
  RotateCcw,
  Search,
  TrendingDown,
  TrendingUp,
} from 'lucide-react';
import { dbsApi, downloadTextFile } from '../api/client';
import type { DealRecord } from '../types/api';
import {
  AlertBanner,
  Button,
  ConfirmModal,
  EmptyState,
  HeroBanner,
  MetricTile,
  PageSkeleton,
  SegmentedTabs,
  StatusPill,
  SurfaceCard,
  TextInput,
} from '../components/ui';

function sanitizeCsvCell(v: string | number): string {
  const s = String(v);
  // SEC-031: Neutralize Excel/Sheets formula injection even with leading whitespace, tab, or CR
  const safe = /^[\s]*[=+\-@\t\r]/.test(s) ? `'${s}` : s;
  return `"${safe.replace(/"/g, '""')}"`;
}

export const TradeHistoryPage: React.FC<{
  analyticsResetAt?: string | null;
  onGlobalRefresh?: () => void;
  onNotify: (m: string, err?: boolean) => void;
}> = ({ analyticsResetAt = null, onGlobalRefresh, onNotify }) => {
  const [deals, setDeals] = useState<DealRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [includeBeforeReset, setIncludeBeforeReset] = useState(false);
  const [confirmReset, setConfirmReset] = useState(false);
  const [query, setQuery] = useState('');
  const [dirFilter, setDirFilter] = useState<'ALL' | 'BUY' | 'SELL'>('ALL');
  const [page, setPage] = useState(1);
  const pageSize = 15;

  const load = useCallback(
    async (overrideIncludeBeforeReset?: boolean) => {
      const effectiveInclude = overrideIncludeBeforeReset ?? includeBeforeReset;
      setLoading(true);
      try {
        setDeals(await dbsApi.history(effectiveInclude));
      } catch (e) {
        onNotify((e as Error).message, true);
      } finally {
        setLoading(false);
      }
    },
    [includeBeforeReset, onNotify]
  );

  useEffect(() => {
    void load();
  }, [load]);

  const handleConfirmReset = async () => {
    if (busy) return;
    setBusy(true);
    try {
      await dbsApi.resetReportsAnalytics();
      setConfirmReset(false);
      setIncludeBeforeReset(false);
      setPage(1);
      onNotify('Trade History & Analytics berhasil di-reset mulai sekarang.');
      // BUG-023: Pass explicit false to avoid stale closure when includeBeforeReset was true
      await load(false);
      onGlobalRefresh?.();
    } catch (e) {
      onNotify((e as Error).message, true);
    } finally {
      setBusy(false);
    }
  };

  const handleRestore = async () => {
    if (busy) return;
    setBusy(true);
    try {
      await dbsApi.restoreReportsAnalytics();
      setIncludeBeforeReset(false);
      setPage(1);
      onNotify('Seluruh riwayat transaksi MT5 dipulihkan.');
      await load(false);
      onGlobalRefresh?.();
    } catch (e) {
      onNotify((e as Error).message, true);
    } finally {
      setBusy(false);
    }
  };

  const filtered = useMemo(() => {
    return deals.filter((d) => {
      if (dirFilter !== 'ALL' && d.direction !== dirFilter) return false;
      if (query.trim()) {
        const q = query.trim().toLowerCase();
        return (
          String(d.broker_deal_ticket).includes(q) ||
          d.symbol.toLowerCase().includes(q) ||
          d.direction.toLowerCase().includes(q) ||
          d.deal_time_utc.toLowerCase().includes(q)
        );
      }
      return true;
    });
  }, [deals, query, dirFilter]);

  const summary = useMemo(() => {
    // BUG-022: Count Win/Loss & closed lot volume strictly on closing (OUT/INOUT) deals and include fee
    let wins = 0;
    let losses = 0;
    let net = 0;
    let vol = 0;
    for (const d of filtered) {
      const entryType = (d.entry_type || 'OUT').toUpperCase();
      const isClosing = entryType === 'OUT' || entryType === 'INOUT';
      const pnl = d.profit + d.commission + d.swap + (d.fee ?? 0);
      net += pnl;
      if (isClosing) {
        vol += d.volume;
        if (pnl > 0) wins += 1;
        else if (pnl < 0) losses += 1;
      }
    }
    return { wins, losses, net, vol };
  }, [filtered]);

  const totalPages = Math.max(1, Math.ceil(filtered.length / pageSize));
  const slice = filtered.slice((page - 1) * pageSize, page * pageSize);

  const exportCsv = () => {
    const header = [
      'Ticket',
      'Symbol',
      'EntryType',
      'Direction',
      'Volume',
      'Price',
      'Commission',
      'Swap',
      'Profit',
      'TimeUTC',
    ];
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

  if (loading && deals.length === 0) {
    return <PageSkeleton cards={4} />;
  }

  return (
    <div className="space-y-4">
      <HeroBanner
        icon={<History className="h-5 w-5" />}
        title="Trade History (Verified MT5 Deals)"
        subtitle="Seluruh riwayat eksekusi riil yang disinkronisasi dan dideduplikasi otomatis dari MT5 EA."
        badge={
          <StatusPill tone="positive" icon={<CheckCircle2 className="h-3 w-3" />}>
            Auto-Sync MT5
          </StatusPill>
        }
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="danger"
              size="sm"
              disabled={busy}
              icon={<RotateCcw className="h-3.5 w-3.5" />}
              onClick={() => setConfirmReset(true)}
            >
              Reset Riwayat
            </Button>
            <Button
              variant="secondary"
              size="sm"
              loading={loading}
              icon={<RefreshCw className="h-3.5 w-3.5" />}
              onClick={() => void load()}
            >
              Sync
            </Button>
            <Button
              variant="gold"
              size="sm"
              disabled={filtered.length === 0}
              icon={<Download className="h-3.5 w-3.5" />}
              onClick={exportCsv}
            >
              Export CSV
            </Button>
          </div>
        }
      />

      {analyticsResetAt && (
        <AlertBanner
          tone="info"
          title={`Filter Reset Aktif sejak ${analyticsResetAt.replace('T', ' ').slice(0, 19)} UTC`}
          action={
            <div className="flex items-center gap-2 flex-wrap">
              <Button
                variant="secondary"
                size="xs"
                onClick={() => {
                  setIncludeBeforeReset((v) => !v);
                  setPage(1);
                }}
              >
                {includeBeforeReset ? 'Sembunyikan Sebelum Reset' : 'Tampilkan Sebelum Reset'}
              </Button>
              <Button variant="gold" size="xs" loading={busy} onClick={() => void handleRestore()}>
                Pulihkan Semua
              </Button>
            </div>
          }
        >
          Deal lama sebelum reset tetap tersimpan aman di database tanpa bentrok dengan MT5 Auto-Sync.
        </AlertBanner>
      )}

      {/* Filtered Summary KPIs */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <MetricTile compact label="Total Deals" value={String(filtered.length)} sublabel="Hasil filter aktif" />
        <MetricTile
          compact
          label="Win / Loss"
          value={`${summary.wins}W / ${summary.losses}L`}
          tone="teal"
          sublabel={
            filtered.length > 0
              ? `Win rate ${((summary.wins / Math.max(1, summary.wins + summary.losses)) * 100).toFixed(1)}%`
              : '—'
          }
        />
        <MetricTile
          compact
          icon={
            summary.net >= 0 ? (
              <TrendingUp className="h-4 w-4 text-[#16C784]" />
            ) : (
              <TrendingDown className="h-4 w-4 text-[#F0525A]" />
            )
          }
          label="Net P/L (Filter)"
          value={`${summary.net >= 0 ? '+' : '-'}$${Math.abs(summary.net).toFixed(2)}`}
          tone={summary.net >= 0 ? 'positive' : 'negative'}
          sublabel="Termasuk comm & swap"
        />
        <MetricTile
          compact
          label="Total Volume"
          value={`${summary.vol.toFixed(2)} lot`}
          tone="gold"
          sublabel="Akumulasi lot terisi"
        />
      </div>

      {/* Filter Toolbar & Table / Mobile Cards */}
      <SurfaceCard padding="md" className="space-y-3.5">
        <div className="flex flex-wrap items-center justify-between gap-2.5">
          <div className="relative flex-1 min-w-[200px]">
            <Search className="h-4 w-4 text-[#64768E] absolute left-3 top-2.5 pointer-events-none" />
            <TextInput
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
                setPage(1);
              }}
              placeholder="Cari ticket, simbol, arah, atau tanggal (YYYY-MM-DD)..."
              className="pl-9"
            />
          </div>
          <SegmentedTabs
            size="sm"
            activeId={dirFilter}
            onChange={(d) => {
              setDirFilter(d);
              setPage(1);
            }}
            items={[
              { id: 'ALL', label: 'ALL' },
              { id: 'BUY', label: 'BUY' },
              { id: 'SELL', label: 'SELL' },
            ]}
          />
        </div>

        {slice.length === 0 ? (
          <EmptyState
            title="Belum ada riwayat deal sesuai filter"
            description="Pastikan MT5 EA v2.0.5 aktif di VPS agar deal tertutup otomatis tersinkronisasi."
          />
        ) : (
          <>
            {/* Desktop & Tablet Table */}
            <div className="hidden md:block overflow-x-auto">
              <table className="w-full text-left text-xs font-mono-num">
                <thead className="text-[11px] text-[#64768E] border-b border-[rgba(148,176,212,0.14)]">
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
                <tbody className="divide-y divide-[rgba(148,176,212,0.08)]">
                  {slice.map((d) => (
                    <tr key={d.broker_deal_ticket} className="hover:bg-[#142238]/55 transition">
                      <td className="py-2.5 pr-3 font-semibold text-[#EEF3F9]">#{d.broker_deal_ticket}</td>
                      <td className="py-2.5 pr-3">{d.symbol}</td>
                      <td className="py-2.5 pr-3">
                        <StatusPill tone={d.direction === 'BUY' ? 'positive' : 'negative'}>
                          {d.direction} ({d.entry_type})
                        </StatusPill>
                      </td>
                      <td className="py-2.5 pr-3">{d.volume.toFixed(2)}</td>
                      <td className="py-2.5 pr-3">{d.price.toFixed(2)}</td>
                      <td className="py-2.5 pr-3 text-[#92A4BC]">
                        {d.commission.toFixed(2)} / {d.swap.toFixed(2)}
                      </td>
                      <td
                        className={`py-2.5 pr-3 font-bold ${
                          d.profit >= 0 ? 'text-[#16C784]' : 'text-[#F0525A]'
                        }`}
                      >
                        {d.profit >= 0 ? '+' : '-'}${Math.abs(d.profit).toFixed(2)}
                      </td>
                      <td className="py-2.5 text-[#92A4BC]">{d.deal_time_utc.replace('T', ' ').slice(0, 19)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {/* Mobile Card List */}
            <div className="md:hidden space-y-2 font-mono-num text-xs">
              {slice.map((d) => (
                <div key={d.broker_deal_ticket} className="dbs-surface-inset p-3 space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="font-bold text-[#EEF3F9]">#{d.broker_deal_ticket}</span>
                      <StatusPill tone={d.direction === 'BUY' ? 'positive' : 'negative'}>
                        {d.direction}
                      </StatusPill>
                    </div>
                    <span
                      className={`font-bold text-sm ${
                        d.profit >= 0 ? 'text-[#16C784]' : 'text-[#F0525A]'
                      }`}
                    >
                      {d.profit >= 0 ? '+' : '-'}${Math.abs(d.profit).toFixed(2)}
                    </span>
                  </div>
                  <div className="flex items-center justify-between text-[11px] text-[#92A4BC]">
                    <span>
                      {d.symbol} • {d.volume.toFixed(2)} lot @ {d.price.toFixed(2)}
                    </span>
                    <span>{d.deal_time_utc.replace('T', ' ').slice(0, 16)}</span>
                  </div>
                </div>
              ))}
            </div>
          </>
        )}

        <div className="flex items-center justify-between pt-2 border-t border-[rgba(148,176,212,0.1)] text-xs text-[#92A4BC]">
          <span className="font-mono-num">
            Menampilkan {slice.length} dari {filtered.length} deal
          </span>
          <div className="flex items-center gap-2">
            <Button
              variant="secondary"
              size="xs"
              disabled={page <= 1}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
            >
              Prev
            </Button>
            <span className="font-mono-num text-[11px]">
              {page} / {totalPages}
            </span>
            <Button
              variant="secondary"
              size="xs"
              disabled={page >= totalPages}
              onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
            >
              Next
            </Button>
          </div>
        </div>
      </SurfaceCard>

      <ConfirmModal
        open={confirmReset}
        onClose={() => setConfirmReset(false)}
        title="Reset Tampilan Trade History & Analytics?"
        icon={<RotateCcw className="h-5 w-5" />}
        tone="warning"
        confirmLabel="Reset Mulai Sekarang"
        loading={busy}
        onConfirm={handleConfirmReset}
      >
        <p>
          Baseline baru akan ditetapkan mulai saat ini sehingga Trade History, Reports &amp; Analytics, dan KPI Dashboard
          dimulai bersih dari <strong className="text-[#F0C985]">0 deal / $0.00</strong>.
        </p>
        <p>
          Deal lama tidak akan kembali saat MT5 EA auto-sync, dan Anda selalu bisa klik{' '}
          <strong className="text-[#EEF3F9]">Pulihkan Semua</strong> kapan saja.
        </p>
      </ConfirmModal>
    </div>
  );
};
