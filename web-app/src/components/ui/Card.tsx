import React from 'react';

export interface SurfaceCardProps {
  children: React.ReactNode;
  variant?: 'default' | 'gold' | 'inset';
  className?: string;
  padding?: 'none' | 'sm' | 'md' | 'lg';
}

const PAD: Record<'none' | 'sm' | 'md' | 'lg', string> = {
  none: '',
  sm: 'p-3',
  md: 'p-4',
  lg: 'p-5',
};

export const SurfaceCard: React.FC<SurfaceCardProps> = ({
  children,
  variant = 'default',
  className = '',
  padding = 'md',
}) => {
  const base =
    variant === 'gold'
      ? 'dbs-surface-gold'
      : variant === 'inset'
        ? 'dbs-surface-inset'
        : 'dbs-surface';
  return <div className={`${base} ${PAD[padding]} ${className}`}>{children}</div>;
};

export interface HeroBannerProps {
  icon?: React.ReactNode;
  title: string;
  subtitle?: string;
  badge?: React.ReactNode;
  actions?: React.ReactNode;
  className?: string;
}

export const HeroBanner: React.FC<HeroBannerProps> = ({
  icon,
  title,
  subtitle,
  badge,
  actions,
  className = '',
}) => (
  <div
    className={`dbs-surface-gold px-4 py-3.5 sm:px-5 sm:py-4 flex flex-wrap items-center justify-between gap-3 ${className}`}
  >
    <div className="min-w-0 flex items-start gap-3">
      {icon && (
        <div className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-[#D8B268]/35 bg-[#0A111E] text-[#D8B268]">
          {icon}
        </div>
      )}
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="font-display text-base sm:text-lg font-extrabold tracking-tight text-[#EEF3F9]">
            {title}
          </h1>
          {badge}
        </div>
        {subtitle && (
          <p className="mt-0.5 text-xs text-[#92A4BC] leading-relaxed">{subtitle}</p>
        )}
      </div>
    </div>
    {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
  </div>
);

export interface SectionHeaderProps {
  icon?: React.ReactNode;
  title: string;
  subtitle?: string;
  right?: React.ReactNode;
  className?: string;
}

export const SectionHeader: React.FC<SectionHeaderProps> = ({
  icon,
  title,
  subtitle,
  right,
  className = '',
}) => (
  <div className={`flex flex-wrap items-center justify-between gap-2 ${className}`}>
    <div className="min-w-0">
      <h2 className="font-display text-sm font-bold text-[#EEF3F9] flex items-center gap-2">
        {icon && <span className="text-[#D8B268] shrink-0">{icon}</span>}
        <span className="truncate">{title}</span>
      </h2>
      {subtitle && <p className="text-[11px] text-[#92A4BC] mt-0.5">{subtitle}</p>}
    </div>
    {right && <div className="flex items-center gap-2 shrink-0">{right}</div>}
  </div>
);

export interface MetricTileProps {
  label: string;
  value: string;
  sublabel?: string;
  icon?: React.ReactNode;
  tone?: 'default' | 'gold' | 'positive' | 'negative' | 'warning' | 'teal';
  compact?: boolean;
  className?: string;
}

const VALUE_TONES: Record<NonNullable<MetricTileProps['tone']>, string> = {
  default: 'text-[#EEF3F9]',
  gold: 'text-[#F0C985]',
  positive: 'text-[#16C784]',
  negative: 'text-[#F0525A]',
  warning: 'text-[#F0B949]',
  teal: 'text-[#1ED3D4]',
};

export const MetricTile: React.FC<MetricTileProps> = ({
  label,
  value,
  sublabel,
  icon,
  tone = 'default',
  compact = false,
  className = '',
}) => (
  <div
    className={`dbs-surface ${
      compact ? 'px-3 py-2.5' : 'px-3.5 py-3'
    } flex items-center gap-3 min-w-0 ${className}`}
  >
    {icon && (
      <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-[rgba(148,176,212,0.14)] bg-[#070D18] text-[#D8B268]">
        {icon}
      </div>
    )}
    <div className="min-w-0 flex-1">
      <p className="text-[11px] font-medium text-[#92A4BC] truncate">{label}</p>
      <p
        className={`font-mono-num ${
          compact ? 'text-sm sm:text-base' : 'text-base sm:text-lg'
        } font-bold tracking-tight mt-0.5 truncate ${VALUE_TONES[tone]}`}
      >
        {value}
      </p>
      {sublabel && <p className="text-[10px] text-[#64768E] truncate mt-0.5">{sublabel}</p>}
    </div>
  </div>
);
