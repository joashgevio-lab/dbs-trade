import React, { useCallback, useEffect, useState } from 'react';
import { BarChart3, Download, History, Printer, RotateCcw } from 'lucide-react';
import { dbsApi, downloadTextFile } from '../api/client';
import type { ReportsAnalyticsResponse } from '../types/api';
import {
  DailyPnlBarChart,
  EquityCurveChart,
  WinLossDonut,
} from '../components/chart/AnalyticsCharts';
import {
  AlertBanner,
  Button,
  ConfirmModal,
  EmptyState,
  HeroBanner,
  MetricTile,
  PageSkeleton,
  SectionHeader,
  SegmentedTabs,
  SurfaceCard,
} from '../components/ui';

type ChartView = 'equity' | 'daily' | 'distribution';

export const ReportsPage: React.FC<{
  onGlobalRefresh?: () => void;
  onNotify: (m: string, err?: boolean) => void;
}> = ({ onGlobalRefresh, onNotify }) => {
  const [days, setDays] = useState(30);
  const [includeBeforeReset, setIncludeBeforeReset] = useState(false);
  const [chartView, setChartView] = useState<ChartView>('equity');
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [confirmReset, setConfirmReset] = useState(false);
  const [report, setReport] = useState<ReportsAnalyticsResponse | null>(null);

  const loadReport = useCallback(
    async (overrideIncludeBeforeReset?: boolean) => {
      const effectiveInclude = overrideIncludeBeforeReset ?? includeBeforeReset;
      setLoading(true);
      try {
        const data = await dbsApi.reportsAnalytics(days, effectiveInclude);
        setReport(data);
      } catch (e) {
        onNotify((e as Error).message, true);
      } finally {
        setLoading(false);
      }
    },
    [days, includeBeforeReset, onNotify]
  );

  useEffect(() => {
    void loadReport();
  }, [loadReport]);

  const handleConfirmReset = async () => {
    if (busy) return;
    setBusy(true);
    try {
      await dbsApi.resetReportsAnalytics();
      setConfirmReset(false);
      setIncludeBeforeReset(false);
      onNotify('Reports & Analytics berhasil di-reset ke 0 (baseline baru aktif, anti-balik saat MT5 sync).');
      // BUG-023: Pass explicit false to avoid stale closure race
      await loadReport(false);
      onGlobalRefresh?.();
    } catch (e) {
      onNotify((e as Error).message, true);
    } finally {
      setBusy(false);
    }
  };

  const handleRestoreAll = async () => {
    if (busy) return;
    setBusy(true);
    try {
      await dbsApi.restoreReportsAnalytics();
      setIncludeBeforeReset(false);
      onNotify('Baseline reset dihapus — seluruh riwayat analitik MT5 dipulihkan.');
      await loadReport(false);
      onGlobalRefresh?.();
    } catch (e) {
      onNotify((e as Error).message, true);
    } finally {
      setBusy(false);
    }
  };

  const exportSummaryCsv = () => {
    if (!report) return;
    const rows = [
      ['Date', 'Trades', 'NetProfitUSD'].join(','),
      ...report.daily_breakdown.map((r) => `${r.date},${r.trades},${r.net_profit}`),
    ];
    downloadTextFile(`dbs-trade-report-${days}d.csv`, 'text/csv', rows.join('\n'));
    onNotify(`Laporan ${days} hari berhasil diekspor ke CSV.`);
  };

  if (loading && !report) {
    return <PageSkeleton cards={8} />;
  }

  const eqPoints = (report?.equity_curve ?? []).map((pt) => ({
    label: pt.time_utc.slice(5, 16).replace('T', ' '),
    value: pt.cumulative_pl,
  }));

  const resetTimestamp = report?.analytics_reset_at || null;

  return (
    <div className="space-y-4">
      <HeroBanner
        icon={<BarChart3 className="h-5 w-5" />}
        title="Reports & Institutional Analytics"
        subtitle="Analitik performa 100% riil dari deal tertutup MT5 (terpisah penuh dari simulasi backtesting)."
        actions={
          <div className="flex items-center gap-2 flex-wrap">
            <SegmentedTabs
              size="sm"
              activeId={String(days)}
              onChange={(v) => setDays(Number(v))}
              items={[
                { id: '7', label: '7D' },
                { id: '30', label: '30D' },
                { id: '90', label: '90D' },
                { id: '365', label: '365D' },
              ]}
            />
            <Button
              variant="danger"
              size="sm"
              disabled={busy}
              icon={<RotateCcw className="h-3.5 w-3.5" />}
              onClick={() => setConfirmReset(true)}
            >
              Reset Analytics
            </Button>
            <Button
              variant="gold"
              size="sm"
              disabled={!report || report.daily_breakdown.length === 0}
              icon={<Download className="h-3.5 w-3.5" />}
              onClick={exportSummaryCsv}
            >
              Export CSV
            </Button>
            {!window.DbsNativeBridge?.isNativeAndroid?.() && (
              <Button
                variant="secondary"
                size="sm"
                icon={<Printer className="h-3.5 w-3.5" />}
                onClick={() => window.print()}
              >
                Print / PDF
              </Button>
            )}
          </div>
        }
      />

      {resetTimestamp && (
        <AlertBanner
          tone="info"
          title={`Baseline Reset Aktif sejak ${resetTimestamp.replace('T', ' ').slice(0, 19)} UTC`}
          action={
            <div className="flex items-center gap-2 flex-wrap">
              <Button
                variant="secondary"
                size="xs"
                icon={<History className="h-3 w-3" />}
                onClick={() => setIncludeBeforeReset((v) => !v)}
              >
                {includeBeforeReset ? 'Kembali ke Sesudah Reset' : 'Intip Semua Riwayat'}
              </Button>
              <Button
                variant="gold"
                size="xs"
                loading={busy}
                onClick={() => void handleRestoreAll()}
              >
                Pulihkan Permanen
              </Button>
            </div>
          }
        >
          {includeBeforeReset
            ? 'Saat ini menampilkan seluruh deal termasuk data sebelum waktu reset.'
            : 'Hanya transaksi MT5 yang ditutup setelah waktu reset yang dihitung di Dashboard, Reports, dan Trade History.'}
        </AlertBanner>
      )}

      {/* 8 Institutional KPIs */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        <MetricTile compact label="Total Trades" value={String(report?.total_trades ?? 0)} />
        <MetricTile
          compact
          label="Win Rate"
          value={report && report.total_trades > 0 ? `${report.win_rate_pct.toFixed(2)}%` : '—'}
          tone="teal"
        />
        <MetricTile
          compact
          label="Net Profit"
          value={`${(report?.net_profit ?? 0) >= 0 ? '+' : '-'}$${Math.abs(
            report?.net_profit ?? 0
          ).toFixed(2)}`}
          tone={(report?.net_profit ?? 0) >= 0 ? 'positive' : 'negative'}
        />
        <MetricTile
          compact
          label="Profit Factor"
          value={report && report.total_trades > 0 ? report.profit_factor.toFixed(2) : '—'}
          tone="gold"
        />
        <MetricTile
          compact
          label="Gross Profit"
          value={`$${(report?.gross_profit ?? 0).toFixed(2)}`}
          tone="positive"
        />
        <MetricTile
          compact
          label="Gross Loss"
          value={`$${(report?.gross_loss ?? 0).toFixed(2)}`}
          tone="negative"
        />
        <MetricTile
          compact
          label="Avg Win / Loss"
          value={`$${(report?.average_win ?? 0).toFixed(2)} / $${(report?.average_loss ?? 0).toFixed(2)}`}
        />
        <MetricTile
          compact
          label="Max Drawdown"
          value={`${(report?.max_drawdown_pct ?? 0).toFixed(2)}%`}
          tone="negative"
        />
      </div>

      {/* Visual Analytics Deck: Equity Curve | Daily P/L | Win/Loss Distribution */}
      <SurfaceCard padding="lg" className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <SectionHeader
            title={`Visualisasi Performa (${days} Hari)`}
            subtitle="Grafik dihitung langsung dari riwayat eksekusi deal MT5."
          />
          <SegmentedTabs
            size="sm"
            activeId={chartView}
            onChange={setChartView}
            items={[
              { id: 'equity', label: 'Equity Curve' },
              { id: 'daily', label: 'Daily P/L' },
              { id: 'distribution', label: 'Win / Loss' },
            ]}
          />
        </div>

        {chartView === 'equity' && <EquityCurveChart points={eqPoints} />}
        {chartView === 'daily' && <DailyPnlBarChart rows={report?.daily_breakdown ?? []} />}
        {chartView === 'distribution' && (
          <WinLossDonut
            wins={report?.winning_trades ?? 0}
            losses={report?.losing_trades ?? 0}
            total={report?.total_trades ?? 0}
          />
        )}
      </SurfaceCard>

      {/* Daily Performance Breakdown Table */}
      <SurfaceCard padding="lg" className="space-y-3">
        <SectionHeader title="Daily Performance Breakdown" />
        {!report || report.daily_breakdown.length === 0 ? (
          <EmptyState
            compact
            title={`Belum ada deal tertutup dalam ${days} hari terakhir`}
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs font-mono-num">
              <thead className="text-[11px] text-[#64768E] border-b border-[rgba(148,176,212,0.12)]">
                <tr>
                  <th className="py-2 pr-4">Date (UTC)</th>
                  <th className="py-2 pr-4">Trades</th>
                  <th className="py-2">Net Profit</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[rgba(148,176,212,0.08)]">
                {report.daily_breakdown.map((row) => (
                  <tr key={row.date} className="hover:bg-[#142238]/50">
                    <td className="py-2 pr-4 text-[#EEF3F9]">{row.date}</td>
                    <td className="py-2 pr-4">{row.trades}</td>
                    <td
                      className={`py-2 font-bold ${
                        row.net_profit >= 0 ? 'text-[#16C784]' : 'text-[#F0525A]'
                      }`}
                    >
                      {row.net_profit >= 0 ? '+' : '-'}${Math.abs(row.net_profit).toFixed(2)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </SurfaceCard>

      <ConfirmModal
        open={confirmReset}
        onClose={() => setConfirmReset(false)}
        title="Reset Reports & Analytics ke 0?"
        icon={<RotateCcw className="h-5 w-5" />}
        tone="warning"
        confirmLabel="Reset Mulai Sekarang"
        loading={busy}
        onConfirm={handleConfirmReset}
      >
        <p>
          Sistem akan menetapkan <strong className="text-[#EEF3F9]">Baseline Reset baru mulai saat ini</strong>.
          Dashboard KPI, Equity Curve, Reports &amp; Analytics, serta tampilan default Trade History akan kembali ke{' '}
          <strong className="text-[#F0C985]">0 trades / $0.00</strong>.
        </p>
        <p>
          Aman terhadap MT5 Auto-Sync (deal lama tidak akan tertarik balik), dan Anda tetap dapat memulihkan riwayat
          penuh kapan saja.
        </p>
      </ConfirmModal>
    </div>
  );
};
