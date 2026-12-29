import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  createChart,
  ColorType,
  CrosshairMode,
  LineStyle,
  type IChartApi,
  type IPriceLine,
  type ISeriesApi,
  type MouseEventParams,
  type UTCTimestamp,
} from 'lightweight-charts';
import {
  Activity,
  AlertCircle,
  Layers,
  Maximize2,
  Minimize2,
  RefreshCw,
  Scan,
} from 'lucide-react';
import type { MarketCandlesResponse } from '../../types/api';
import { StatusPill } from '../ui';

const TIMEFRAMES = ['M1', 'M5', 'M15', 'M30', 'H1', 'H4', 'D1'] as const;

interface FormattedBar {
  time: UTCTimestamp;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
}

interface HoverLegend {
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  ema20: number | null;
  ema50: number | null;
}

interface LightweightXauChartProps {
  chartData: MarketCandlesResponse | null;
  activeSymbol?: string;
  selectedTimeframe: string;
  onSelectTimeframe: (tf: string) => void;
  onRefresh: () => void;
  eaOnline: boolean;
  wsConnected: boolean;
  lastHeartbeatUtc?: string | null;
}

function calcEma(values: number[], period: number): number[] {
  if (!values.length) return [];
  const k = 2 / (period + 1);
  const out = [values[0]];
  for (let i = 1; i < values.length; i++) {
    out.push(values[i] * k + out[i - 1] * (1 - k));
  }
  return out;
}

export const LightweightXauChart: React.FC<LightweightXauChartProps> = ({
  chartData,
  activeSymbol,
  selectedTimeframe,
  onSelectTimeframe,
  onRefresh,
  eaOnline,
  wsConnected,
  lastHeartbeatUtc,
}) => {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const candleSeriesRef = useRef<ISeriesApi<'Candlestick'> | null>(null);
  const volSeriesRef = useRef<ISeriesApi<'Histogram'> | null>(null);
  const ema20SeriesRef = useRef<ISeriesApi<'Line'> | null>(null);
  const ema50SeriesRef = useRef<ISeriesApi<'Line'> | null>(null);
  const priceLinesRef = useRef<IPriceLine[]>([]);

  const lastDatasetKeyRef = useRef<string>('');
  const lastBarTimeRef = useRef<number>(0);
  const lastBarCountRef = useRef<number>(0);
  const emaSeededRef = useRef<boolean>(false);
  const barLookupRef = useRef<Map<number, HoverLegend>>(new Map());

  const [showEma, setShowEma] = useState(true);
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [hovered, setHovered] = useState<HoverLegend | null>(null);

  const displaySymbol = chartData?.symbol || activeSymbol || '—';

  const formattedBars = useMemo<FormattedBar[]>(() => {
    // BUG-026: Keep previous TF bars rendered smoothly while new TF candles are fetching
    // (prevent chart canvas teardown/flicker during TF switches)
    if (!chartData || !chartData.candles?.length) {
      return [];
    }
    const raw = chartData.candles;
    const parsed: FormattedBar[] = [];
    for (const c of raw) {
      const ts = Math.floor(new Date(c.time_utc).getTime() / 1000);
      if (
        !Number.isFinite(ts) ||
        ts <= 0 ||
        !Number.isFinite(c.open) ||
        !Number.isFinite(c.high) ||
        !Number.isFinite(c.low) ||
        !Number.isFinite(c.close)
      ) {
        continue;
      }
      parsed.push({
        time: ts as UTCTimestamp,
        open: c.open,
        high: c.high,
        low: c.low,
        close: c.close,
        volume: Number.isFinite(c.tick_volume) ? c.tick_volume : 0,
      });
    }
    parsed.sort((a, b) => a.time - b.time);
    const deduped: FormattedBar[] = [];
    for (const bar of parsed) {
      if (deduped.length === 0 || bar.time > deduped[deduped.length - 1].time) {
        deduped.push(bar);
      } else if (bar.time === deduped[deduped.length - 1].time) {
        deduped[deduped.length - 1] = bar;
      }
    }
    return deduped;
  }, [chartData, selectedTimeframe]);

  const hasCandles = formattedBars.length > 0;

  const { ema20Values, ema50Values, latestLegend } = useMemo(() => {
    if (!formattedBars.length) {
      return { ema20Values: [] as number[], ema50Values: [] as number[], latestLegend: null };
    }
    const closes = formattedBars.map((b) => b.close);
    const e20 = calcEma(closes, 20);
    const e50 = calcEma(closes, 50);
    const map = new Map<number, HoverLegend>();
    for (let i = 0; i < formattedBars.length; i++) {
      const b = formattedBars[i];
      map.set(Number(b.time), {
        open: b.open,
        high: b.high,
        low: b.low,
        close: b.close,
        volume: b.volume,
        ema20: e20[i] ?? null,
        ema50: e50[i] ?? null,
      });
    }
    barLookupRef.current = map;
    const lastIdx = formattedBars.length - 1;
    const lb = formattedBars[lastIdx];
    return {
      ema20Values: e20,
      ema50Values: e50,
      latestLegend: {
        open: lb.open,
        high: lb.high,
        low: lb.low,
        close: lb.close,
        volume: lb.volume,
        ema20: e20[lastIdx] ?? null,
        ema50: e50[lastIdx] ?? null,
      },
    };
  }, [formattedBars]);

  // Close fullscreen cleanly with Escape key
  useEffect(() => {
    if (!isFullscreen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setIsFullscreen(false);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [isFullscreen]);

  // 1. Chart Instance Lifecycle (created ONCE while hasCandles === true; zero recreate on ticks!)
  useEffect(() => {
    const el = containerRef.current;
    if (!el || !hasCandles) return;

    const chart = createChart(el, {
      layout: {
        background: { type: ColorType.Solid, color: '#070D18' },
        textColor: '#92A4BC',
        fontFamily: "'JetBrains Mono', 'Inter', ui-monospace, monospace",
        fontSize: 11,
      },
      grid: {
        vertLines: { color: 'rgba(148,176,212,0.06)' },
        horzLines: { color: 'rgba(148,176,212,0.06)' },
      },
      crosshair: {
        mode: CrosshairMode.Normal,
        vertLine: { color: 'rgba(30,211,212,0.45)', labelBackgroundColor: '#142238' },
        horzLine: { color: 'rgba(216,178,104,0.5)', labelBackgroundColor: '#142238' },
      },
      rightPriceScale: {
        borderColor: 'rgba(148,176,212,0.14)',
        scaleMargins: { top: 0.08, bottom: 0.24 },
      },
      timeScale: {
        borderColor: 'rgba(148,176,212,0.14)',
        timeVisible: true,
        secondsVisible: false,
        rightOffset: 6,
      },
      width: el.clientWidth || 320,
      height: el.clientHeight || 360,
    });

    const candleSeries = chart.addCandlestickSeries({
      upColor: '#16C784',
      downColor: '#F0525A',
      borderVisible: false,
      wickUpColor: '#16C784',
      wickDownColor: '#F0525A',
    });

    const volSeries = chart.addHistogramSeries({
      priceFormat: { type: 'volume' },
      priceScaleId: '',
    });
    volSeries.priceScale().applyOptions({ scaleMargins: { top: 0.8, bottom: 0 } });

    const ema20Series = chart.addLineSeries({
      color: '#D8B268',
      lineWidth: 1,
      priceLineVisible: false,
      lastValueVisible: false,
      crosshairMarkerVisible: false,
      visible: showEma,
    });

    const ema50Series = chart.addLineSeries({
      color: '#1ED3D4',
      lineWidth: 1,
      priceLineVisible: false,
      lastValueVisible: false,
      crosshairMarkerVisible: false,
      visible: showEma,
    });

    chartRef.current = chart;
    candleSeriesRef.current = candleSeries;
    volSeriesRef.current = volSeries;
    ema20SeriesRef.current = ema20Series;
    ema50SeriesRef.current = ema50Series;
    lastDatasetKeyRef.current = '';
    lastBarTimeRef.current = 0;
    lastBarCountRef.current = 0;
    emaSeededRef.current = false;

    const onCrosshairMove = (param: MouseEventParams) => {
      if (!param.time || typeof param.time !== 'number') {
        setHovered(null);
        return;
      }
      const info = barLookupRef.current.get(param.time);
      setHovered(info || null);
    };
    chart.subscribeCrosshairMove(onCrosshairMove);

    const observer = new ResizeObserver(() => {
      if (containerRef.current && chartRef.current) {
        const w = containerRef.current.clientWidth;
        const h = containerRef.current.clientHeight;
        if (w > 0 && h > 0) {
          chartRef.current.applyOptions({ width: w, height: h });
        }
      }
    });
    observer.observe(el);

    return () => {
      chart.unsubscribeCrosshairMove(onCrosshairMove);
      observer.disconnect();
      if (candleSeriesRef.current) {
        for (const pl of priceLinesRef.current) {
          try {
            candleSeriesRef.current.removePriceLine(pl);
          } catch {
            // ignore on teardown
          }
        }
      }
      priceLinesRef.current = [];
      chart.remove();
      chartRef.current = null;
      candleSeriesRef.current = null;
      volSeriesRef.current = null;
      ema20SeriesRef.current = null;
      ema50SeriesRef.current = null;
      lastDatasetKeyRef.current = '';
      lastBarTimeRef.current = 0;
      lastBarCountRef.current = 0;
      emaSeededRef.current = false;
    };
  }, [hasCandles]);

  // 2. Incremental Candle, Volume & EMA Data Sync (NO flicker, NO zoom reset, strictly >= lastBarTime!)
  useEffect(() => {
    const chart = chartRef.current;
    const candleSeries = candleSeriesRef.current;
    const volSeries = volSeriesRef.current;
    const ema20Series = ema20SeriesRef.current;
    const ema50Series = ema50SeriesRef.current;
    if (!chart || !candleSeries || !volSeries || !ema20Series || !ema50Series || !formattedBars.length) {
      return;
    }

    const applyFullData = (shouldFit: boolean) => {
      candleSeries.setData(
        formattedBars.map(({ time, open, high, low, close }) => ({ time, open, high, low, close }))
      );
      volSeries.setData(
        formattedBars.map((b) => ({
          time: b.time,
          value: b.volume,
          color: b.close >= b.open ? 'rgba(22,199,132,0.32)' : 'rgba(240,82,90,0.32)',
        }))
      );
      if (formattedBars.length >= 5) {
        ema20Series.setData(formattedBars.map((b, i) => ({ time: b.time, value: ema20Values[i] })));
        ema50Series.setData(formattedBars.map((b, i) => ({ time: b.time, value: ema50Values[i] })));
        emaSeededRef.current = true;
      } else {
        ema20Series.setData([]);
        ema50Series.setData([]);
        emaSeededRef.current = false;
      }
      if (shouldFit) {
        chart.timeScale().fitContent();
      }
    };

    const datasetKey = `${displaySymbol}:${selectedTimeframe.toUpperCase()}`;
    const latestBar = formattedBars[formattedBars.length - 1];
    const isSameStream =
      lastDatasetKeyRef.current === datasetKey &&
      lastBarCountRef.current > 0 &&
      lastBarTimeRef.current > 0;

    try {
      // Preserve user zoom/pan when updating the same symbol+timeframe stream.
      // Using setData() avoids lightweight-charts' strict update() "Cannot update oldest data" throws
      // while re-rendering smoothly on canvas without recreating the chart instance (zero flicker).
      const prevLogicalRange = isSameStream ? chart.timeScale().getVisibleLogicalRange() : null;
      applyFullData(!isSameStream);
      if (isSameStream && prevLogicalRange) {
        const addedBars = Math.max(0, formattedBars.length - lastBarCountRef.current);
        chart.timeScale().setVisibleLogicalRange({
          from: prevLogicalRange.from + addedBars,
          to: prevLogicalRange.to + addedBars,
        });
      }
    } catch {
      // Never crash the app UI from a transient chart library exception
    }

    lastDatasetKeyRef.current = datasetKey;
    lastBarTimeRef.current = Number(latestBar.time);
    lastBarCountRef.current = formattedBars.length;
  }, [formattedBars, ema20Values, ema50Values, displaySymbol, selectedTimeframe]);

  // 3. Instant EMA Visibility Toggle (zero chart recreate)
  useEffect(() => {
    ema20SeriesRef.current?.applyOptions({ visible: showEma });
    ema50SeriesRef.current?.applyOptions({ visible: showEma });
  }, [showEma]);

  // 4. Incremental Price Lines Sync (Bid / Ask / Entry / SL / TP — zero chart recreate!)
  useEffect(() => {
    const candleSeries = candleSeriesRef.current;
    if (!candleSeries || !hasCandles) return;

    for (const oldLine of priceLinesRef.current) {
      try {
        candleSeries.removePriceLine(oldLine);
      } catch {
        // ignore stale handle
      }
    }
    const nextLines: IPriceLine[] = [];

    if (chartData?.current_bid && Number.isFinite(chartData.current_bid)) {
      nextLines.push(
        candleSeries.createPriceLine({
          price: chartData.current_bid,
          color: '#1ED3D4',
          lineWidth: 1,
          lineStyle: LineStyle.Dashed,
          axisLabelVisible: true,
          title: 'BID',
        })
      );
    }
    if (chartData?.current_ask && Number.isFinite(chartData.current_ask)) {
      nextLines.push(
        candleSeries.createPriceLine({
          price: chartData.current_ask,
          color: '#D8B268',
          lineWidth: 1,
          lineStyle: LineStyle.Dotted,
          axisLabelVisible: true,
          title: 'ASK',
        })
      );
    }

    const lvl = chartData?.active_levels;
    if (lvl) {
      if (lvl.entry > 0) {
        nextLines.push(
          candleSeries.createPriceLine({
            price: lvl.entry,
            color: '#38BDF8',
            lineWidth: 2,
            lineStyle: LineStyle.Solid,
            axisLabelVisible: true,
            title: `${lvl.label} ENTRY`,
          })
        );
      }
      if (lvl.sl > 0) {
        nextLines.push(
          candleSeries.createPriceLine({
            price: lvl.sl,
            color: '#F0525A',
            lineWidth: 2,
            lineStyle: LineStyle.Dashed,
            axisLabelVisible: true,
            title: 'SL',
          })
        );
      }
      if (lvl.tp > 0) {
        nextLines.push(
          candleSeries.createPriceLine({
            price: lvl.tp,
            color: '#16C784',
            lineWidth: 2,
            lineStyle: LineStyle.Dashed,
            axisLabelVisible: true,
            title: 'TP',
          })
        );
      }
    }

    priceLinesRef.current = nextLines;
  }, [hasCandles, chartData?.current_bid, chartData?.current_ask, chartData?.active_levels]);

  const legend = hovered || latestLegend;
  const lastClose = formattedBars.length ? formattedBars[formattedBars.length - 1].close : null;
  const prevClose = formattedBars.length > 1 ? formattedBars[formattedBars.length - 2].close : null;
  const barDelta = lastClose != null && prevClose != null ? lastClose - prevClose : null;
  const barPct = barDelta != null && prevClose ? (barDelta / prevClose) * 100 : null;

  return (
    <div
      className={
        isFullscreen
          ? 'fixed inset-0 z-50 bg-[#050911] p-3 sm:p-5 flex flex-col gap-3'
          : 'dbs-surface p-3.5 sm:p-4 flex flex-col gap-3 flex-1'
      }
    >
      {/* Top Toolbar: Symbol + Live Badge + Timeframes + Tools */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2.5 flex-wrap">
          <div className="flex items-center gap-2">
            <Activity className="h-4 w-4 text-[#D8B268]" />
            <h2 className="font-display text-sm sm:text-[15px] font-extrabold text-[#EEF3F9]">
              {displaySymbol} <span className="text-[#92A4BC] font-semibold">({selectedTimeframe})</span>
            </h2>
          </div>

          <StatusPill
            tone={eaOnline && wsConnected ? 'positive' : eaOnline ? 'warning' : 'negative'}
            dot
            pulse={eaOnline && wsConnected}
          >
            {eaOnline && wsConnected ? 'Live' : eaOnline ? 'EA Online' : 'Waiting EA'}
          </StatusPill>

          {lastClose != null && (
            <span className="font-mono-num text-xs font-bold text-[#EEF3F9]">
              {lastClose.toFixed(2)}
              {barDelta != null && barPct != null && (
                <span className={`ml-1.5 ${barDelta >= 0 ? 'text-[#16C784]' : 'text-[#F0525A]'}`}>
                  {barDelta >= 0 ? '+' : ''}
                  {barDelta.toFixed(2)} ({barPct >= 0 ? '+' : ''}
                  {barPct.toFixed(2)}%)
                </span>
              )}
            </span>
          )}
        </div>

        <div className="flex items-center gap-1.5 flex-wrap">
          <button
            type="button"
            onClick={() => setShowEma((v) => !v)}
            className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-[11px] font-semibold transition cursor-pointer ${
              showEma
                ? 'border-[#D8B268]/50 bg-[#D8B268]/15 text-[#F0C985]'
                : 'border-[rgba(148,176,212,0.16)] bg-[#070D18] text-[#92A4BC]'
            }`}
          >
            <Layers className="h-3 w-3" />
            EMA 20/50
          </button>

          {hasCandles && (
            <button
              type="button"
              onClick={() => chartRef.current?.timeScale().fitContent()}
              title="Reset zoom / fit chart"
              className="inline-flex items-center gap-1 rounded-lg border border-[rgba(148,176,212,0.16)] bg-[#070D18] px-2 py-1 text-[11px] text-[#92A4BC] hover:text-[#EEF3F9] cursor-pointer"
            >
              <Scan className="h-3 w-3" />
              Fit
            </button>
          )}

          <button
            type="button"
            onClick={onRefresh}
            className="inline-flex items-center gap-1 rounded-lg border border-[rgba(148,176,212,0.16)] bg-[#070D18] px-2.5 py-1 text-[11px] text-[#92A4BC] hover:text-[#1ED3D4] transition cursor-pointer"
          >
            <RefreshCw className="h-3 w-3" />
            Sync
          </button>

          <button
            type="button"
            onClick={() => setIsFullscreen((f) => !f)}
            aria-label={isFullscreen ? 'Keluar layar penuh' : 'Perbesar chart'}
            title={isFullscreen ? 'Keluar layar penuh (ESC)' : 'Layar penuh'}
            className="inline-flex items-center justify-center h-7 w-7 rounded-lg border border-[rgba(148,176,212,0.16)] bg-[#070D18] text-[#92A4BC] hover:text-[#F0C985] transition cursor-pointer"
          >
            {isFullscreen ? <Minimize2 className="h-3.5 w-3.5" /> : <Maximize2 className="h-3.5 w-3.5" />}
          </button>
        </div>
      </div>

      {/* Timeframe Strip & Bar Telemetry */}
      <div className="flex items-center justify-between gap-2 flex-wrap">
        <div className="flex items-center gap-1 flex-wrap">
          {TIMEFRAMES.map((tf) => {
            const active = selectedTimeframe === tf;
            return (
              <button
                key={tf}
                type="button"
                onClick={() => onSelectTimeframe(tf)}
                className={`rounded-lg px-2.5 py-1 font-mono-num text-[11px] font-bold transition cursor-pointer ${
                  active
                    ? 'bg-gradient-to-r from-[#F0C985] to-[#D8B268] text-[#050911] shadow-sm'
                    : 'bg-[#070D18] text-[#92A4BC] border border-[rgba(148,176,212,0.14)] hover:text-[#EEF3F9] hover:border-[#D8B268]/40'
                }`}
              >
                {tf}
              </button>
            );
          })}
        </div>

        <div className="text-[10.5px] text-[#92A4BC] font-mono-num">
          {formattedBars.length > 0
            ? `${formattedBars.length} closed bars • Last: ${new Date(
                formattedBars[formattedBars.length - 1].time * 1000
              ).toLocaleTimeString('id-ID')}`
            : lastHeartbeatUtc
              ? `Heartbeat: ${new Date(lastHeartbeatUtc).toLocaleTimeString('id-ID')}`
              : 'Belum ada heartbeat EA'}
        </div>
      </div>

      {/* Chart Canvas OR Honest Diagnostic Empty State (Never fabricates candles!) */}
      {hasCandles ? (
        <div className="relative flex-1 flex flex-col gap-2 min-h-0">
          {/* OHLC + EMA Legend Strip */}
          {legend && (
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-lg border border-[rgba(148,176,212,0.1)] bg-[#070D18]/95 px-2.5 py-1 text-[10.5px] font-mono-num text-[#92A4BC]">
              <span>
                O <strong className="text-[#EEF3F9]">{legend.open.toFixed(2)}</strong>
              </span>
              <span>
                H <strong className="text-[#16C784]">{legend.high.toFixed(2)}</strong>
              </span>
              <span>
                L <strong className="text-[#F0525A]">{legend.low.toFixed(2)}</strong>
              </span>
              <span>
                C{' '}
                <strong className={legend.close >= legend.open ? 'text-[#16C784]' : 'text-[#F0525A]'}>
                  {legend.close.toFixed(2)}
                </strong>
              </span>
              <span>
                Vol <strong className="text-[#EEF3F9]">{legend.volume.toLocaleString()}</strong>
              </span>
              {showEma && legend.ema20 != null && (
                <span className="text-[#D8B268]">
                  EMA 20 <strong>{legend.ema20.toFixed(2)}</strong>
                </span>
              )}
              {showEma && legend.ema50 != null && (
                <span className="text-[#1ED3D4]">
                  EMA 50 <strong>{legend.ema50.toFixed(2)}</strong>
                </span>
              )}
            </div>
          )}

          <div
            ref={containerRef}
            className={`${
              isFullscreen ? 'flex-1 min-h-[380px]' : 'h-[320px] sm:h-[375px]'
            } w-full overflow-hidden rounded-xl border border-[rgba(148,176,212,0.14)] bg-[#070D18]`}
          />
        </div>
      ) : (
        <div className="flex h-[320px] sm:h-[375px] w-full flex-col items-center justify-center rounded-xl border border-dashed border-[rgba(148,176,212,0.2)] bg-[#070D18] px-6 text-center gap-3">
          <div className="flex h-12 w-12 items-center justify-center rounded-2xl border border-[#D8B268]/35 bg-[#0F192B]">
            <AlertCircle className="h-6 w-6 text-[#D8B268]" />
          </div>
          <div className="space-y-1 max-w-md">
            <h3 className="font-display text-sm font-bold text-[#EEF3F9]">
              {!eaOnline
                ? 'Menunggu MT5 Expert Advisor (DBS_TRADE.mq5)'
                : `Candle Historis ${displaySymbol} (${selectedTimeframe}) Belum Tersedia`}
            </h3>
            <p className="text-xs text-[#92A4BC] leading-relaxed">
              {!eaOnline
                ? 'Grafik tidak pernah menampilkan data harga palsu. Hubungkan DBS_TRADE.mq5 di MT5 Windows VPS untuk mengalirkan candle closed secara real-time.'
                : `EA tersambung, namun belum ada candle closed untuk timeframe ${selectedTimeframe}. EA menyinkronkan M1–D1 otomatis saat bar baru tertutup.`}
            </p>
          </div>
          <div className="flex flex-wrap items-center justify-center gap-2 text-[11px] font-mono-num">
            <StatusPill tone={wsConnected ? 'positive' : 'warning'}>
              WS: {wsConnected ? 'Connected' : 'Disconnected'}
            </StatusPill>
            <StatusPill tone="teal">
              Bid: {chartData?.current_bid ? chartData.current_bid.toFixed(2) : '—'}
            </StatusPill>
            <StatusPill tone="gold">
              Spread:{' '}
              {chartData?.current_spread_points != null
                ? `${chartData.current_spread_points.toFixed(1)} pts`
                : '—'}
            </StatusPill>
          </div>
        </div>
      )}
    </div>
  );
};
