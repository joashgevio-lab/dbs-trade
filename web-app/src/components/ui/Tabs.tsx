import React from 'react';

export interface TabItem<T extends string> {
  id: T;
  label: string;
  icon?: React.ReactNode;
  badge?: string | number;
  statusDot?: 'positive' | 'negative' | 'warning' | 'gold' | 'teal';
}

interface SegmentedTabsProps<T extends string> {
  items: Array<TabItem<T>>;
  activeId: T;
  onChange: (id: T) => void;
  size?: 'sm' | 'md';
  fullWidth?: boolean;
  className?: string;
}

const DOT_COLORS: Record<NonNullable<TabItem<string>['statusDot']>, string> = {
  positive: 'bg-[#16C784]',
  negative: 'bg-[#F0525A]',
  warning: 'bg-[#F0B949]',
  gold: 'bg-[#D8B268]',
  teal: 'bg-[#1ED3D4]',
};

export function SegmentedTabs<T extends string>({
  items,
  activeId,
  onChange,
  size = 'md',
  fullWidth = false,
  className = '',
}: SegmentedTabsProps<T>) {
  return (
    <div
      role="tablist"
      className={`inline-flex flex-wrap items-center gap-1 rounded-xl border border-[rgba(148,176,212,0.14)] bg-[#070D18] p-1 ${
        fullWidth ? 'w-full' : ''
      } ${className}`}
    >
      {items.map((item) => {
        const active = item.id === activeId;
        return (
          <button
            key={item.id}
            role="tab"
            type="button"
            aria-selected={active}
            onClick={() => onChange(item.id)}
            className={`inline-flex items-center justify-center gap-1.5 rounded-lg font-semibold transition cursor-pointer ${
              fullWidth ? 'flex-1' : ''
            } ${size === 'sm' ? 'px-3 py-1.5 text-[11px]' : 'px-3.5 py-2 text-xs'} ${
              active
                ? 'bg-gradient-to-r from-[#D8B268]/25 via-[#1A2B45] to-[#142238] text-[#F0C985] border border-[#D8B268]/45 shadow-sm'
                : 'text-[#92A4BC] border border-transparent hover:text-[#EEF3F9] hover:bg-[#0F192B]'
            }`}
          >
            {item.statusDot && (
              <span className={`h-1.5 w-1.5 rounded-full shrink-0 ${DOT_COLORS[item.statusDot]}`} />
            )}
            {item.icon && <span className="shrink-0">{item.icon}</span>}
            <span className="whitespace-nowrap">{item.label}</span>
            {item.badge != null && (
              <span
                className={`ml-0.5 rounded-full px-1.5 py-0.2 text-[10px] font-mono-num font-bold ${
                  active
                    ? 'bg-[#D8B268]/25 text-[#F0C985]'
                    : 'bg-[#142238] text-[#92A4BC]'
                }`}
              >
                {item.badge}
              </span>
            )}
          </button>
        );
      })}
    </div>
  );
}
