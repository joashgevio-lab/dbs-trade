import React from 'react';
import { Loader2 } from 'lucide-react';

export interface InstitutionalSwitchProps {
  checked: boolean;
  onChange: (next: boolean) => void;
  disabled?: boolean;
  loading?: boolean;
  label?: string;
  activeLabel?: string;
  inactiveLabel?: string;
  tone?: 'positive' | 'gold' | 'teal';
}

export const InstitutionalSwitch: React.FC<InstitutionalSwitchProps> = ({
  checked,
  onChange,
  disabled = false,
  loading = false,
  label,
  activeLabel = 'ON',
  inactiveLabel = 'OFF',
  tone = 'positive',
}) => {
  const trackOn =
    tone === 'gold'
      ? 'bg-[#D8B268] border-[#F0C985]'
      : tone === 'teal'
        ? 'bg-[#1ED3D4] border-[#1ED3D4]'
        : 'bg-[#16C784] border-[#16C784]';

  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label || (checked ? activeLabel : inactiveLabel)}
      disabled={disabled || loading}
      onClick={() => onChange(!checked)}
      className="inline-flex items-center gap-2 cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed select-none"
    >
      <span
        className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-full border p-0.5 transition ${
          checked
            ? `${trackOn} justify-end`
            : 'bg-[#070D18] border-[rgba(148,176,212,0.28)] justify-start'
        }`}
      >
        <span className="flex h-4.5 w-4.5 items-center justify-center rounded-full bg-white shadow">
          {loading && <Loader2 className="h-3 w-3 animate-spin text-[#050911]" />}
        </span>
      </span>
      <span
        className={`font-mono-num text-[11px] font-bold tracking-wider ${
          checked
            ? tone === 'gold'
              ? 'text-[#F0C985]'
              : tone === 'teal'
                ? 'text-[#1ED3D4]'
                : 'text-[#16C784]'
            : 'text-[#92A4BC]'
        }`}
      >
        {loading ? '...' : checked ? activeLabel : inactiveLabel}
      </span>
    </button>
  );
};
