import React from 'react';
import { EmptyState } from '../ui';

export interface EquityPoint {
  label: string;
  value: number;
}

export const EquityCurveChart: React.FC<{
  points: EquityPoint[];
  valuePrefix?: string;
  height?: number;
}> = ({ points, valuePrefix = '$', height = 220 }) => {
  if (points.length === 0) {
    return (
      <EmptyState
        compact
        title="Belum ada titik kurva ekuitas"
        description="Grafik akan tampil otomatis setelah terdapat riwayat deal tertutup."
      />
    );
  }

  const width = 640;
  const padX = 48;
  const padY = 20;
  const plotW = width - padX * 1.4;
  const plotH = height - padY * 2;

  const vals = points.map((p) => p.value);
  const rawMin = Math.min(...vals);
  const rawMax = Math.max(...vals);
  // BUG-024: Auto-scale Y-axis around actual equity range (e.g. $10,000 backtest balance) instead of squashing to 0
  const crossesZero = rawMin <= 0 && rawMax >= 0;
  const rawSpan = Math.max(1, rawMax - rawMin);
  const padVal = rawSpan * 0.08;
  const minVal = crossesZero ? Math.min(0, rawMin - padVal) : rawMin - padVal;
  const maxVal = crossesZero ? Math.max(0, rawMax + padVal) : rawMax + padVal;
  const span = Math.max(1, maxVal - minVal);

  const toX = (idx: number) =>
    points.length === 1 ? padX + plotW / 2 : padX + (idx / (points.length - 1)) * plotW;
  const toY = (v: number) => padY + plotH - ((v - minVal) / span) * plotH;

  const firstVal = vals[0];
  const lastVal = vals[vals.length - 1];
  const isPos = crossesZero ? lastVal >= 0 : lastVal >= firstVal;
  const strokeColor = isPos ? '#16C784' : '#F0525A';
  const gradId = isPos ? 'dbsEqPos' : 'dbsEqNeg';

  const lineCoords = points.map((p, i) => `${toX(i).toFixed(1)},${toY(p.value).toFixed(1)}`);
  const linePath = `M ${lineCoords.join(' L ')}`;
  const areaPath = `${linePath} L ${toX(points.length - 1).toFixed(1)},${toY(minVal).toFixed(1)} L ${toX(0).toFixed(1)},${toY(minVal).toFixed(1)} Z`;
  const baselineVal = crossesZero ? 0 : firstVal;
  const zeroY = toY(baselineVal);

  const yTicks = [maxVal, (maxVal + minVal) / 2, minVal];

  return (
    <div className="w-full overflow-x-auto">
      <svg
        viewBox={`0 0 ${width} ${height}`}
        className="w-full h-auto min-w-[320px] select-none"
        role="img"
        aria-label="Equity Curve Chart"
      >
        <defs>
          <linearGradient id={gradId} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={strokeColor} stopOpacity="0.32" />
            <stop offset="100%" stopColor={strokeColor} stopOpacity="0.01" />
          </linearGradient>
        </defs>

        {yTicks.map((tick, idx) => {
          const y = toY(tick);
          return (
            <g key={idx}>
              <line
                x1={padX}
                y1={y}
                x2={padX + plotW}
                y2={y}
                stroke="rgba(148,176,212,0.1)"
                strokeDasharray="3 3"
              />
              <text
                x={padX - 6}
                y={y + 3}
                textAnchor="end"
                fill="#64768E"
                fontSize="10"
                fontFamily="JetBrains Mono, monospace"
              >
                {tick < 0 ? '-' : ''}
                {valuePrefix}
                {Math.abs(tick).toFixed(0)}
              </text>
            </g>
          );
        })}

        {/* Zero baseline */}
        <line
          x1={padX}
          y1={zeroY}
          x2={padX + plotW}
          y2={zeroY}
          stroke="rgba(216,178,104,0.35)"
          strokeWidth="1"
        />

        {points.length > 1 && <path d={areaPath} fill={`url(#${gradId})`} />}
        {points.length > 1 ? (
          <path d={linePath} fill="none" stroke={strokeColor} strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
        ) : (
          <circle cx={toX(0)} cy={toY(vals[0])} r="4.5" fill={strokeColor} />
        )}

        {/* Highlight final data point */}
        <circle
          cx={toX(points.length - 1)}
          cy={toY(lastVal)}
          r="3.5"
          fill={strokeColor}
          stroke="#050911"
          strokeWidth="1.5"
        />

        {/* Start & End Labels */}
        <text
          x={padX}
          y={height - 4}
          fill="#64768E"
          fontSize="9.5"
          fontFamily="JetBrains Mono, monospace"
        >
          {points[0].label}
        </text>
        <text
          x={padX + plotW}
          y={height - 4}
          textAnchor="end"
          fill="#92A4BC"
          fontSize="9.5"
          fontFamily="JetBrains Mono, monospace"
        >
          {points[points.length - 1].label}
        </text>
      </svg>
    </div>
  );
};

export const DailyPnlBarChart: React.FC<{
  rows: Array<{ date: string; trades: number; net_profit: number }>;
  height?: number;
}> = ({ rows, height = 210 }) => {
  if (rows.length === 0) {
    return (
      <EmptyState
        compact
        title="Belum ada breakdown harian"
        description="Bar chart P/L harian tampil otomatis saat ada deal tertutup."
      />
    );
  }

  const width = 640;
  const padX = 48;
  const padY = 20;
  const plotW = width - padX * 1.4;
  const plotH = height - padY * 2;

  const maxAbs = Math.max(1, ...rows.map((r) => Math.abs(r.net_profit)));
  const zeroY = padY + plotH / 2;
  const barSlot = plotW / rows.length;
  const barW = Math.max(6, Math.min(28, barSlot * 0.62));

  return (
    <div className="w-full overflow-x-auto">
      <svg
        viewBox={`0 0 ${width} ${height}`}
        className="w-full h-auto min-w-[320px] select-none"
        role="img"
        aria-label="Daily Net P/L Chart"
      >
        <line
          x1={padX}
          y1={zeroY}
          x2={padX + plotW}
          y2={zeroY}
          stroke="rgba(148,176,212,0.28)"
          strokeWidth="1"
        />
        <text
          x={padX - 6}
          y={padY + 6}
          textAnchor="end"
          fill="#16C784"
          fontSize="9.5"
          fontFamily="JetBrains Mono, monospace"
        >
          +${maxAbs.toFixed(0)}
        </text>
        <text
          x={padX - 6}
          y={zeroY + 3}
          textAnchor="end"
          fill="#64768E"
          fontSize="9.5"
          fontFamily="JetBrains Mono, monospace"
        >
          $0
        </text>
        <text
          x={padX - 6}
          y={height - padY}
          textAnchor="end"
          fill="#F0525A"
          fontSize="9.5"
          fontFamily="JetBrains Mono, monospace"
        >
          -${maxAbs.toFixed(0)}
        </text>

        {rows.map((r, i) => {
          const x = padX + i * barSlot + (barSlot - barW) / 2;
          const h = Math.max(3, (Math.abs(r.net_profit) / maxAbs) * (plotH / 2 - 4));
          const isPos = r.net_profit >= 0;
          const y = isPos ? zeroY - h : zeroY;
          return (
            <g key={r.date}>
              <title>{`${r.date}: ${isPos ? '+' : ''}$${r.net_profit.toFixed(2)} (${r.trades} trades)`}</title>
              <rect
                x={x}
                y={y}
                width={barW}
                height={h}
                rx="3"
                fill={isPos ? '#16C784' : '#F0525A'}
                fillOpacity="0.88"
              />
              {(rows.length <= 10 || i === 0 || i === rows.length - 1 || i % Math.ceil(rows.length / 6) === 0) && (
                <text
                  x={x + barW / 2}
                  y={height - 4}
                  textAnchor="middle"
                  fill="#64768E"
                  fontSize="9"
                  fontFamily="JetBrains Mono, monospace"
                >
                  {r.date.slice(5)}
                </text>
              )}
            </g>
          );
        })}
      </svg>
    </div>
  );
};

export const WinLossDonut: React.FC<{
  wins: number;
  losses: number;
  total: number;
}> = ({ wins, losses, total }) => {
  const size = 148;
  const stroke = 16;
  const radius = (size - stroke) / 2;
  const circ = 2 * Math.PI * radius;
  const winRatio = total > 0 ? wins / total : 0;
  const winDash = circ * winRatio;

  return (
    <div className="flex flex-wrap items-center justify-center gap-6 py-2">
      <div className="relative flex items-center justify-center">
        <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} className="-rotate-90">
          <circle
            cx={size / 2}
            cy={size / 2}
            r={radius}
            fill="none"
            stroke={total > 0 ? '#F0525A' : 'rgba(148,176,212,0.16)'}
            strokeWidth={stroke}
            strokeOpacity={total > 0 ? 0.85 : 1}
          />
          {total > 0 && (
            <circle
              cx={size / 2}
              cy={size / 2}
              r={radius}
              fill="none"
              stroke="#16C784"
              strokeWidth={stroke}
              strokeDasharray={`${winDash} ${circ}`}
              strokeLinecap="butt"
            />
          )}
        </svg>
        <div className="absolute inset-0 flex flex-col items-center justify-center text-center font-mono-num">
          <span className="text-lg font-extrabold text-[#EEF3F9]">{total}</span>
          <span className="text-[10px] text-[#92A4BC]">Trades</span>
        </div>
      </div>

      <div className="space-y-2.5 text-xs font-mono-num min-w-[140px]">
        <div className="flex items-center justify-between gap-4">
          <span className="flex items-center gap-2 text-[#EEF3F9]">
            <span className="h-2.5 w-2.5 rounded-full bg-[#16C784]" />
            Win
          </span>
          <span className="font-bold text-[#16C784]">
            {wins} ({total > 0 ? ((wins / total) * 100).toFixed(1) : '0.0'}%)
          </span>
        </div>
        <div className="flex items-center justify-between gap-4">
          <span className="flex items-center gap-2 text-[#EEF3F9]">
            <span className="h-2.5 w-2.5 rounded-full bg-[#F0525A]" />
            Loss
          </span>
          <span className="font-bold text-[#F0525A]">
            {losses} ({total > 0 ? ((losses / total) * 100).toFixed(1) : '0.0'}%)
          </span>
        </div>
      </div>
    </div>
  );
};
