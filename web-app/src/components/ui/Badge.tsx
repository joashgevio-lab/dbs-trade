import React from 'react';

export type PillTone = 'positive' | 'negative' | 'warning' | 'gold' | 'teal' | 'neutral';

const TONE_MAP: Record<PillTone, { box: string; dot: string }> = {
  positive: {
    box: 'border-[#16C784]/40 bg-[#16C784]/12 text-[#16C784]',
    dot: 'bg-[#16C784]',
  },
  negative: {
    box: 'border-[#F0525A]/45 bg-[#F0525A]/12 text-[#F0525A]',
    dot: 'bg-[#F0525A]',
  },
  warning: {
    box: 'border-[#F0B949]/45 bg-[#F0B949]/12 text-[#F0B949]',
    dot: 'bg-[#F0B949]',
  },
  gold: {
    box: 'border-[#D8B268]/45 bg-[#D8B268]/14 text-[#F0C985]',
    dot: 'bg-[#D8B268]',
  },
  teal: {
    box: 'border-[#1ED3D4]/40 bg-[#1E3D34]/55 text-[#1ED3D4]',
    dot: 'bg-[#1ED3D4]',
  },
  neutral: {
    box: 'border-[rgba(148,176,212,0.2)] bg-[#0A111E] text-[#92A4BC]',
    dot: 'bg-[#64768E]',
  },
};

export interface StatusPillProps {
  tone?: PillTone;
  dot?: boolean;
  pulse?: boolean;
  icon?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
}

export const StatusPill: React.FC<StatusPillProps> = ({
  tone = 'neutral',
  dot = false,
  pulse = false,
  icon,
  children,
  className = '',
}) => {
  const styles = TONE_MAP[tone];
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold tracking-wide whitespace-nowrap ${styles.box} ${className}`}
    >
      {dot && (
        <span
          className={`h-1.5 w-1.5 rounded-full shrink-0 ${styles.dot} ${
            pulse ? 'animate-live-dot' : ''
          }`}
        />
      )}
      {icon}
      {children}
    </span>
  );
};

export const SeverityBadge: React.FC<{ severity: string }> = ({ severity }) => {
  const s = severity.toUpperCase();
  const tone: PillTone =
    s === 'CRITICAL' || s === 'ERROR'
      ? 'negative'
      : s === 'WARNING' || s === 'WARN'
        ? 'warning'
        : s === 'SUCCESS' || s === 'OK'
          ? 'positive'
          : 'teal';
  return <StatusPill tone={tone}>{s}</StatusPill>;
};
