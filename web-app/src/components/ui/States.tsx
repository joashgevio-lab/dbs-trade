import React from 'react';
import { AlertTriangle, Inbox, RefreshCw, ShieldAlert } from 'lucide-react';
import { Button } from './Button';

export const PageSkeleton: React.FC<{ cards?: number }> = ({ cards = 4 }) => (
  <div className="space-y-4 animate-pulse" aria-busy="true" aria-label="Memuat data">
    <div className="h-20 rounded-xl border border-[rgba(148,176,212,0.1)] bg-[#0F192B]/70" />
    <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
      {Array.from({ length: cards }).map((_, i) => (
        <div
          key={i}
          className="h-24 rounded-xl border border-[rgba(148,176,212,0.1)] bg-[#0F192B]/60"
        />
      ))}
    </div>
    <div className="h-64 rounded-xl border border-[rgba(148,176,212,0.1)] bg-[#0F192B]/50" />
  </div>
);

export const EmptyState: React.FC<{
  icon?: React.ReactNode;
  title: string;
  description?: string;
  action?: React.ReactNode;
  compact?: boolean;
}> = ({ icon, title, description, action, compact = false }) => (
  <div
    className={`flex flex-col items-center justify-center text-center rounded-xl border border-dashed border-[rgba(148,176,212,0.18)] bg-[#070D18]/75 ${
      compact ? 'px-4 py-6 gap-2' : 'px-6 py-10 gap-3'
    }`}
  >
    <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-[rgba(148,176,212,0.16)] bg-[#0F192B] text-[#92A4BC]">
      {icon || <Inbox className="h-5 w-5" />}
    </div>
    <div className="space-y-1 max-w-md">
      <p className="font-display text-xs sm:text-sm font-bold text-[#EEF3F9]">{title}</p>
      {description && <p className="text-[11px] text-[#92A4BC] leading-relaxed">{description}</p>}
    </div>
    {action && <div className="pt-1">{action}</div>}
  </div>
);

export const ErrorState: React.FC<{
  title?: string;
  message: string;
  onRetry?: () => void;
}> = ({ title = 'Gagal Memuat Data', message, onRetry }) => (
  <div className="rounded-xl border border-[#F0525A]/45 bg-[#F0525A]/10 p-5 flex flex-wrap items-center justify-between gap-3">
    <div className="flex items-start gap-3">
      <AlertTriangle className="h-5 w-5 text-[#F0525A] shrink-0 mt-0.5" />
      <div className="space-y-0.5">
        <p className="font-display text-sm font-bold text-[#F0525A]">{title}</p>
        <p className="text-xs text-[#EEF3F9]/90">{message}</p>
      </div>
    </div>
    {onRetry && (
      <Button variant="secondary" size="sm" icon={<RefreshCw className="h-3.5 w-3.5" />} onClick={onRetry}>
        Coba Lagi
      </Button>
    )}
  </div>
);

export const AlertBanner: React.FC<{
  tone?: 'warning' | 'danger' | 'info' | 'positive';
  icon?: React.ReactNode;
  title?: string;
  children: React.ReactNode;
  action?: React.ReactNode;
  className?: string;
}> = ({ tone = 'warning', icon, title, children, action, className = '' }) => {
  const styles =
    tone === 'danger'
      ? 'border-[#F0525A]/60 bg-[#F0525A]/12 text-[#EEF3F9]'
      : tone === 'positive'
        ? 'border-[#16C784]/45 bg-[#16C784]/10 text-[#EEF3F9]'
        : tone === 'info'
          ? 'border-[#1ED3D4]/40 bg-[#1E3D34]/35 text-[#EEF3F9]'
          : 'border-[#F0B949]/50 bg-[#F0B949]/10 text-[#EEF3F9]';
  const titleColor =
    tone === 'danger'
      ? 'text-[#F0525A]'
      : tone === 'positive'
        ? 'text-[#16C784]'
        : tone === 'info'
          ? 'text-[#1ED3D4]'
          : 'text-[#F0B949]';

  return (
    <div
      className={`rounded-xl border px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2.5 text-xs ${styles} ${className}`}
    >
      <div className="flex items-start gap-2.5 min-w-0">
        {icon && <span className={`shrink-0 mt-0.5 ${titleColor}`}>{icon}</span>}
        <div className="min-w-0 leading-relaxed">
          {title && <strong className={`mr-1.5 font-bold ${titleColor}`}>{title}</strong>}
          <span>{children}</span>
        </div>
      </div>
      {action && <div className="shrink-0">{action}</div>}
    </div>
  );
};

interface ErrorBoundaryState {
  hasError: boolean;
  message: string;
}

export class AppErrorBoundary extends React.Component<
  { children: React.ReactNode },
  ErrorBoundaryState
> {
  constructor(props: { children: React.ReactNode }) {
    super(props);
    this.state = { hasError: false, message: '' };
  }

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return { hasError: true, message: error?.message || 'Unexpected render error' };
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="min-h-screen flex items-center justify-center bg-[#050911] p-6 text-[#EEF3F9]">
          <div className="w-full max-w-md dbs-surface-gold p-6 space-y-4 text-center">
            <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl border border-[#F0525A]/50 bg-[#F0525A]/15 text-[#F0525A]">
              <ShieldAlert className="h-6 w-6" />
            </div>
            <div className="space-y-1">
              <h1 className="font-display text-lg font-extrabold text-[#EEF3F9]">
                Terjadi Gangguan Tampilan UI
              </h1>
              <p className="text-xs text-[#92A4BC] leading-relaxed">
                Sesi trading dan proteksi risiko di backend &amp; MT5 EA tetap berjalan aman. Muat ulang layar untuk memulihkan tampilan.
              </p>
              <p className="font-mono-num text-[11px] text-[#F0525A] pt-1 break-words">
                {this.state.message}
              </p>
            </div>
            <div className="flex justify-center gap-2">
              <Button
                variant="secondary"
                size="sm"
                onClick={() => this.setState({ hasError: false, message: '' })}
              >
                Coba Pulihkan
              </Button>
              <Button variant="gold" size="sm" onClick={() => window.location.reload()}>
                Muat Ulang Aplikasi
              </Button>
            </div>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}
