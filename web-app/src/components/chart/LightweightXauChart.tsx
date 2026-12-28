import React, { useEffect, useRef, useState } from 'react';
import {
  createChart,
  ColorType,
  CrosshairMode,
  LineStyle,
  type IChartApi,
  type UTCTimestamp,
} from 'lightweight-charts';
import { Activity, AlertCircle, Layers, RefreshCw } from 'lucide-react';
import type { MarketCandlesResponse } from '../../types/api';

const TIMEFRAMES = ['M1', 'M5', 'M15', 'M30', 'H1', 'H4', 'D1'] as const;

interface LightweightXauChartProps {
  chartData: MarketCandlesResponse | null;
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
  selectedTimeframe,
  onSelectTimeframe,
  onRefresh,
  eaOnline,
  wsConnected,
  lastHeartbeatUtc,
}) => {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const [showEma, setShowEma] = useState(true);

  const candles =
    chartData && chartData.timeframe.toUpperCase() === selectedTimeframe.toUpperCase()
      ? chartData.candles
      : [];

  useEffect(() => {
    const el = containerRef.current;
    if (!el || candles.length === 0) return;

    const chart = createChart(el, {
      layout: {
        background: { type: ColorType.Solid, color: '#0B1422' },
        textColor: '#8998AC',
        fontFamily: 'Inter, sans-serif',
      },
      grid: {
        vertLines: { color: 'rgba(145,170,200,0.08)' },
        horzLines: { color: 'rgba(145,170,200,0.08)' },
      },
      crosshair: {
        mode: CrosshairMode.Normal,
        vertLine: { color: 'rgba(25,199,200,0.45)', labelBackgroundColor: '#192D46' },
        horzLine: { color: 'rgba(214,174,99,0.45)', labelBackgroundColor: '#192D46' },
      },
      rightPriceScale: {
        borderColor: 'rgba(145,170,200,0.14)',
      },
      timeScale: {
        borderColor: 'rgba(145,170,200,0.14)',
        timeVisible: true,
        secondsVisible: false,
      },
      width: el.clientWidth,
      height: el.clientHeight || 340,
    });
    chartRef.current = chart;

    const candleSeries = chart.addCandlestickSeries({
      upColor: '#16C784',
      downColor: '#EA5B62',
      borderVisible: false,
      wickUpColor: '#16C784',
      wickDownColor: '#EA5B62',
    });

    const formatted = candles
      .map((c) => ({
        time: Math.floor(new Date(c.time_utc).getTime() / 1000) as UTCTimestamp,
        open: c.open,
        high: c.high,
        low: c.low,
        close: c.close,
        volume: c.tick_volume,
      }))
      .sort((a, b) => a.time - b.time)
      .filter((item, idx, arr) => idx === 0 || item.time > arr[idx - 1].time);

    candleSeries.setData(
      formatted.map(({ time, open, high, low, close }) => ({ time, open, high, low, close }))
    );

    // Volume histogram at bottom 22%
    const volSeries = chart.addHistogramSeries({
      priceFormat: { type: 'volume' },
      priceScaleId: '',
    });
    volSeries.priceScale().applyOptions({ scaleMargins: { top: 0.78, bottom: 0 } });
    volSeries.setData(
      formatted.map((b) => ({
        time: b.time,
        value: b.volume,
        color: b.close >= b.open ? 'rgba(22,199,132,0.28)' : 'rgba(234,91,98,0.28)',
      }))
    );

    // Optional EMA 20 & EMA 50 technical overlay
    if (showEma && formatted.length >= 5) {
      const closes = formatted.map((b) => b.close);
      const ema20 = calcEma(closes, 20);
      const ema50 = calcEma(closes, 50);

      const s20 = chart.addLineSeries({
        color: '#D6AE63',
        lineWidth: 1,
        priceLineVisible: false,
        lastValueVisible: false,
      });
      s20.setData(formatted.map((b, i) => ({ time: b.time, value: ema20[i] })));

      const s50 = chart.addLineSeries({
        color: '#19C7C8',
        lineWidth: 1,
        priceLineVisible: false,
        lastValueVisible: false,
      });
      s50.setData(formatted.map((b, i) => ({ time: b.time, value: ema50[i] })));
    }

    // Live Bid / Ask price lines
    if (chartData?.current_bid) {
      candleSeries.createPriceLine({
        price: chartData.current_bid,
        color: '#19C7C8',
        lineWidth: 1,
        lineStyle: LineStyle.Solid,
        axisLabelVisible: true,
        title: 'BID',
      });
    }
    if (chartData?.current_ask) {
      candleSeries.createPriceLine({
        price: chartData.current_ask,
        color: '#D6AE63',
        lineWidth: 1,
        lineStyle: LineStyle.Dotted,
        axisLabelVisible: false,
        title: 'ASK',
      });
    }

    // Active Pending Limit / Position Entry, SL, TP overlays
    const lvl = chartData?.active_levels;
    if (lvl) {
      if (lvl.entry > 0) {
        candleSeries.createPriceLine({
          price: lvl.entry,
          color: '#19C7C8',
          lineWidth: 2,
          lineStyle: LineStyle.Dashed,
          axisLabelVisible: true,
          title: `${lvl.label} ENTRY`,
        });
      }
      if (lvl.sl > 0) {
        candleSeries.createPriceLine({
          price: lvl.sl,
          color: '#EA5B62',
          lineWidth: 2,
          lineStyle: LineStyle.Dashed,
          axisLabelVisible: true,
          title: 'SL',
        });
      }
      if (lvl.tp > 0) {
        candleSeries.createPriceLine({
          price: lvl.tp,
          color: '#16C784',
          lineWidth: 2,
          lineStyle: LineStyle.Dashed,
          axisLabelVisible: true,
          title: 'TP',
        });
      }
    }

    chart.timeScale().fitContent();

    const observer = new ResizeObserver(() => {
      if (containerRef.current && chartRef.current) {
        chartRef.current.applyOptions({
          width: containerRef.current.clientWidth,
          height: containerRef.current.clientHeight || 340,
        });
      }
    });
    observer.observe(el);

    return () => {
      observer.disconnect();
      chart.remove();
      chartRef.current = null;
    };
  }, [candles, chartData?.current_bid, chartData?.current_ask, chartData?.active_levels, showEma]);

  return (
    <div className="dbs-card p-3.5 sm:p-4 flex flex-col gap-3">
      {/* Chart Header & Timeframe Selector */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2.5 flex-wrap">
          <div className="flex items-center gap-2">
            <Activity className="h-4 w-4 text-[#19C7C8]" />
            <h2 className="font-display text-sm sm:text-[15px] font-bold text-[#F0F4F8]">
              Live Candlestick Chart — {chartData?.symbol || 'XAUUSD'} ({selectedTimeframe})
            </h2>
          </div>

          <span
            className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[11px] font-semibold border ${
              eaOnline && wsConnected
                ? 'border-[#16C784]/40 bg-[#16C784]/15 text-[#16C784]'
                : eaOnline
                  ? 'border-[#E8B85C]/40 bg-[#E8B85C]/15 text-[#E8B85C]'
                  : 'border-[#EA5B62]/40 bg-[#EA5B62]/15 text-[#EA5B62]'
            }`}
          >
            <span
              className={`h-1.5 w-1.5 rounded-full ${
                eaOnline && wsConnected ? 'bg-[#16C784]' : eaOnline ? 'bg-[#E8B85C]' : 'bg-[#EA5B62]'
              }`}
            />
            {eaOnline && wsConnected ? 'Live' : eaOnline ? 'EA Online (WS Idle)' : 'Waiting for EA'}
          </span>
        </div>

        <div className="flex items-center gap-1.5 flex-wrap">
          <button
            type="button"
            onClick={() => setShowEma((v) => !v)}
            className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-[11px] font-medium transition ${
              showEma
                ? 'border-[#D6AE63]/50 bg-[#D6AE63]/15 text-[#D6AE63]'
                : 'border-[rgba(145,170,200,0.16)] bg-[#0B1422] text-[#8998AC]'
            }`}
          >
            <Layers className="h-3 w-3" />
            EMA 20/50
          </button>
          <button
            type="button"
            onClick={onRefresh}
            className="inline-flex items-center gap-1 rounded-lg border border-[rgba(145,170,200,0.16)] bg-[#0B1422] px-2.5 py-1 text-[11px] text-[#8998AC] hover:text-[#19C7C8] transition"
          >
            <RefreshCw className="h-3 w-3" />
            Sync
          </button>
        </div>
      </div>

      {/* Timeframes Strip: M1, M5, M15, M30, H1, H4, D1 */}
      <div className="flex items-center justify-between gap-2 flex-wrap">
        <div className="flex items-center gap-1 flex-wrap">
          {TIMEFRAMES.map((tf) => {
            const active = selectedTimeframe === tf;
            return (
              <button
                key={tf}
                type="button"
                onClick={() => onSelectTimeframe(tf)}
                className={`rounded-lg px-2.5 py-1 text-xs font-semibold transition tabular-nums ${
                  active
                    ? 'bg-[#D6AE63] text-[#070D17] shadow-sm'
                    : 'bg-[#0B1422] text-[#8998AC] border border-[rgba(145,170,200,0.14)] hover:text-[#F0F4F8] hover:border-[#19C7C8]/40'
                }`}
              >
                {tf}
              </button>
            );
          })}
        </div>

        <div className="text-[11px] text-[#8998AC] tabular-nums">
          {candles.length > 0
            ? `${candles.length} closed bars • Last bar: ${new Date(candles[candles.length - 1].time_utc).toLocaleTimeString('id-ID')}`
            : lastHeartbeatUtc
              ? `Last EA heartbeat: ${new Date(lastHeartbeatUtc).toLocaleTimeString('id-ID')}`
              : 'No EA heartbeat received yet'}
        </div>
      </div>

      {/* Chart Canvas OR Professional Diagnostic State (Never fabricate candles!) */}
      {candles.length > 0 ? (
        <div
          ref={containerRef}
          className="h-[310px] sm:h-[360px] w-full overflow-hidden rounded-xl border border-[rgba(145,170,200,0.14)] bg-[#0B1422]"
        />
      ) : (
        <div className="flex h-[310px] sm:h-[360px] w-full flex-col items-center justify-center rounded-xl border border-dashed border-[rgba(145,170,200,0.22)] bg-[#0B1422]/90 px-6 text-center gap-3">
          <div className="flex h-12 w-12 items-center justify-center rounded-2xl border border-[#19C7C8]/30 bg-[#102039]">
            <AlertCircle className="h-6 w-6 text-[#19C7C8]" />
          </div>
          <div className="space-y-1 max-w-md">
            <h3 className="font-display text-sm font-bold text-[#F0F4F8]">
              {!eaOnline
                ? 'Waiting for MT5 Expert Advisor (DBS_TRADE.mq5)'
                : `Historical ${selectedTimeframe} Candles Unavailable Yet`}
            </h3>
            <p className="text-xs text-[#8998AC] leading-relaxed">
              {!eaOnline
                ? 'Grafik tidak pernah menampilkan data harga palsu. Hubungkan DBS_TRADE.mq5 v2.0.4 di MT5 Windows VPS untuk mengalirkan candle closed secara real-time.'
                : `EA tersambung, namun belum ada candle closed untuk timeframe ${selectedTimeframe}. EA v2.0.4 menyinkronkan M1, M5, M15, M30, H1, H4, dan D1 secara otomatis saat bar baru tertutup.`}
            </p>
          </div>
          <div className="flex flex-wrap items-center justify-center gap-2 text-[11px] tabular-nums">
            <span className="rounded-lg border border-[rgba(145,170,200,0.14)] bg-[#102039] px-3 py-1 text-[#8998AC]">
              WebSocket: <strong className={wsConnected ? 'text-[#16C784]' : 'text-[#E8B85C]'}>{wsConnected ? 'Connected' : 'Disconnected'}</strong>
            </span>
            <span className="rounded-lg border border-[rgba(145,170,200,0.14)] bg-[#102039] px-3 py-1 text-[#8998AC]">
              Live Bid: <strong className="text-[#19C7C8]">{chartData?.current_bid ? chartData.current_bid.toFixed(2) : '—'}</strong>
            </span>
            <span className="rounded-lg border border-[rgba(145,170,200,0.14)] bg-[#102039] px-3 py-1 text-[#8998AC]">
              Spread: <strong className="text-[#D6AE63]">{chartData?.current_spread_points != null ? `${chartData.current_spread_points.toFixed(1)} pts` : '—'}</strong>
            </span>
          </div>
        </div>
      )}
    </div>
  );
};
