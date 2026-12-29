import React, { useEffect, useState } from 'react';
import { FlaskConical, Play } from 'lucide-react';
import { dbsApi } from '../api/client';
import { EquityCurveChart, WinLossDonut } from '../components/chart/AnalyticsCharts';
import {
  Button,
  FieldLabel,
  HeroBanner,
  MetricTile,
  PageSkeleton,
  SectionHeader,
  SelectInput,
  StatusPill,
  SurfaceCard,
  TextInput,
} from '../components/ui';

export const BacktestingPage: React.FC<{
  activeSymbol?: string;
  onNotify: (m: string, err?: boolean) => void;
}> = ({ activeSymbol = 'XAUUSD', onNotify }) => {
  const [loading, setLoading] = useState(true);
  const [strategies, setStrategies] = useState<Array<Record<string, unknown>>>([]);
  const [selectedStrat, setSelectedStrat] = useState('');
  const [symbol, setSymbol] = useState(activeSymbol || 'XAUUSD');
  const [mode, setMode] = useState<'SCALPING' | 'INTRADAY' | 'SWING'>('INTRADAY');
  const [timeframe, setTimeframe] = useState('M15');
  const [initialBalance, setInitialBalance] = useState('10000');
  const [lotSize, setLotSize] = useState('0.10');
  const [result, setResult] = useState<Record<string, unknown> | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (activeSymbol) setSymbol(activeSymbol);
  }, [activeSymbol]);

  useEffect(() => {
    dbsApi
      .strategies()
      .then((list) => {
        setStrategies(list);
        if (list.length > 0) setSelectedStrat(String(list[0].id));
      })
      .catch((e) => onNotify((e as Error).message, true))
      .finally(() => setLoading(false));
  }, [onNotify]);

  const handleRunUsingMt5History = async () => {
    if (busy) return;
    if (!selectedStrat) {
      onNotify('Buat minimal 1 strategi di menu Strategies terlebih dahulu.', true);
      return;
    }
    const targetSymbol = symbol.trim() || activeSymbol || 'XAUUSD';
    setBusy(true);
    try {
      const md = await dbsApi.candles(targetSymbol, timeframe, 200);
      if (md.candles.length < 25) {
        onNotify(
          `Data historis ${targetSymbol} (${timeframe}) di database baru ${md.candles.length} candle (butuh minimal 25 candle closed dari MT5 EA).`,
          true
        );
        return;
      }
      const res = await dbsApi.runBacktest(selectedStrat, {
        mode,
        initial_balance: Number(initialBalance) || 10000,
        lot_size: Number(lotSize) || 0.1,
        candles: md.candles.map((c) => ({
          time_utc: c.time_utc,
          open: c.open,
          high: c.high,
          low: c.low,
          close: c.close,
          tick_volume: c.tick_volume,
          spread_points: md.current_spread_points ?? 20,
          is_closed: true,
        })),
      });
      setResult(res);
      onNotify(`Simulasi backtest ${targetSymbol} (${timeframe}) selesai dijalankan dari candle historis MT5.`);
    } catch (err) {
      onNotify((err as Error).message, true);
    } finally {
      setBusy(false);
    }
  };

  if (loading) {
    return <PageSkeleton cards={4} />;
  }

  const eqCurve = Array.isArray(result?.equity_curve)
    ? (result.equity_curve as Array<Record<string, unknown>>).map((pt, i) => ({
        label: String(pt.time_utc || pt.date || `#${i + 1}`).slice(5, 16),
        value: Number(pt.equity ?? pt.cumulative_pl ?? pt.balance ?? 0),
      }))
    : [];

  // BUG-024: Backend returns `wins` & `losses` (not `winning_trades`)
  const totalTrades = Number(result?.total_trades ?? 0);
  const winTrades = Number(
    result?.wins ??
      result?.winning_trades ??
      Math.round((totalTrades * Number(result?.win_rate_pct ?? 0)) / 100)
  );
  const lossTrades = Number(result?.losses ?? Math.max(0, totalTrades - winTrades));

  return (
    <div className="space-y-4">
      <HeroBanner
        icon={<FlaskConical className="h-5 w-5" />}
        title="Backtesting Center (Walk-Forward Zero Lookahead)"
        subtitle="Seluruh hasil di halaman ini adalah SIMULASI berbasis candle tertutup MT5 dan terpisah penuh dari performa trading riil."
        actions={<StatusPill tone="warning">SIMULATED ENVIRONMENT ONLY</StatusPill>}
      />

      <SurfaceCard padding="lg" className="space-y-4">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-3">
          <div className="lg:col-span-2">
            <FieldLabel>Strategi</FieldLabel>
            <SelectInput value={selectedStrat} onChange={(e) => setSelectedStrat(e.target.value)}>
              {strategies.length === 0 && <option value="">Belum ada strategi</option>}
              {strategies.map((s) => (
                <option key={String(s.id)} value={String(s.id)}>
                  {String(s.name)}
                </option>
              ))}
            </SelectInput>
          </div>
          <div>
            <FieldLabel hint="Broker symbol">Simbol</FieldLabel>
            <TextInput
              mono
              value={symbol}
              onChange={(e) => setSymbol(e.target.value)}
              placeholder="XAUUSD.vx"
            />
          </div>
          <div>
            <FieldLabel>Mode</FieldLabel>
            <SelectInput
              value={mode}
              onChange={(e) => setMode(e.target.value as 'SCALPING' | 'INTRADAY' | 'SWING')}
            >
              <option value="SCALPING">SCALPING</option>
              <option value="INTRADAY">INTRADAY</option>
              <option value="SWING">SWING</option>
            </SelectInput>
          </div>
          <div>
            <FieldLabel>Timeframe</FieldLabel>
            <SelectInput value={timeframe} onChange={(e) => setTimeframe(e.target.value)}>
              {['M1', 'M5', 'M15', 'M30', 'H1', 'H4', 'D1'].map((t) => (
                <option key={t} value={t}>
                  {t}
                </option>
              ))}
            </SelectInput>
          </div>
          <div>
            <FieldLabel>Balance ($) / Lot</FieldLabel>
            <div className="grid grid-cols-2 gap-1.5">
              <TextInput
                type="number"
                mono
                value={initialBalance}
                onChange={(e) => setInitialBalance(e.target.value)}
                aria-label="Starting Balance"
              />
              <TextInput
                type="number"
                mono
                step="0.01"
                value={lotSize}
                onChange={(e) => setLotSize(e.target.value)}
                aria-label="Fixed Lot"
              />
            </div>
          </div>
        </div>

        <Button
          variant="gold"
          size="md"
          loading={busy}
          icon={<Play className="h-3.5 w-3.5" />}
          onClick={() => void handleRunUsingMt5History()}
        >
          {busy ? 'Menjalankan Simulasi...' : `Jalankan Backtest (${symbol || activeSymbol})`}
        </Button>
      </SurfaceCard>

      {result && (
        <div className="space-y-4">
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <MetricTile
              compact
              label="Simulated Net Profit"
              value={`${Number(result.net_profit ?? 0) >= 0 ? '+' : '-'}$${Math.abs(
                Number(result.net_profit ?? 0)
              ).toFixed(2)}`}
              tone={Number(result.net_profit ?? 0) >= 0 ? 'positive' : 'negative'}
            />
            <MetricTile compact label="Total Trades" value={String(totalTrades)} />
            <MetricTile
              compact
              label="Win Rate"
              value={`${Number(result.win_rate_pct ?? 0).toFixed(2)}%`}
              tone="teal"
            />
            <MetricTile
              compact
              label="Profit Factor"
              value={String(result.profit_factor ?? 0)}
              tone="gold"
            />
            <MetricTile
              compact
              label="Max Drawdown"
              value={`${Number(result.max_drawdown_pct ?? 0).toFixed(2)}%`}
              tone="negative"
            />
            <MetricTile
              compact
              label="Expectancy"
              value={`$${Number(result.expectancy ?? 0).toFixed(2)}`}
            />
            <MetricTile compact label="Average R" value={`${String(result.average_r ?? 0)}R`} tone="gold" />
            <MetricTile compact label="Pending Expired" value={String(result.pending_expired_count ?? 0)} />
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
            <SurfaceCard padding="lg" className="lg:col-span-8 space-y-3">
              <SectionHeader
                title={`Simulated Equity Curve — ${String(result.mode)} (${String(result.symbol)})`}
                right={<StatusPill tone="warning">SIMULATED</StatusPill>}
              />
              <EquityCurveChart points={eqCurve} />
            </SurfaceCard>
            <SurfaceCard padding="lg" className="lg:col-span-4 space-y-3">
              <SectionHeader title="Win / Loss Distribution" />
              <WinLossDonut wins={winTrades} losses={lossTrades} total={totalTrades} />
            </SurfaceCard>
          </div>

          {Array.isArray(result.assumptions_and_limitations) && (
            <SurfaceCard padding="md" className="space-y-2">
              <SectionHeader title="Asumsi & Batasan Simulasi" />
              <ul className="list-disc pl-5 text-xs text-[#92A4BC] space-y-1">
                {(result.assumptions_and_limitations as string[]).map((a) => (
                  <li key={a}>{a}</li>
                ))}
              </ul>
            </SurfaceCard>
          )}
        </div>
      )}
    </div>
  );
};
