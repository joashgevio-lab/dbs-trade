import React, { useEffect } from 'react';
import { X } from 'lucide-react';
import { Button } from './Button';

export interface ConfirmModalProps {
  open: boolean;
  onClose: () => void;
  title: string;
  icon?: React.ReactNode;
  tone?: 'default' | 'warning' | 'danger';
  children: React.ReactNode;
  confirmLabel?: string;
  cancelLabel?: string;
  onConfirm: () => void | Promise<void>;
  confirmDisabled?: boolean;
  loading?: boolean;
}

export const ConfirmModal: React.FC<ConfirmModalProps> = ({
  open,
  onClose,
  title,
  icon,
  tone = 'default',
  children,
  confirmLabel = 'Konfirmasi',
  cancelLabel = 'Batal',
  onConfirm,
  confirmDisabled = false,
  loading = false,
}) => {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !loading) onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, loading, onClose]);

  if (!open) return null;

  const borderCls =
    tone === 'danger'
      ? 'border-[#F0525A]/70'
      : tone === 'warning'
        ? 'border-[#F0B949]/60'
        : 'border-[#D8B268]/45';
  const titleCls =
    tone === 'danger'
      ? 'text-[#F0525A]'
      : tone === 'warning'
        ? 'text-[#F0B949]'
        : 'text-[#F0C985]';

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={title}
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4"
      onClick={() => {
        if (!loading) onClose();
      }}
    >
      <div
        className={`w-full max-w-md rounded-2xl border ${borderCls} bg-[#0A111E] p-5 space-y-4 shadow-2xl`}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-2.5">
            {icon && <span className={titleCls}>{icon}</span>}
            <h3 className={`font-display text-base font-extrabold ${titleCls}`}>{title}</h3>
          </div>
          <button
            type="button"
            disabled={loading}
            onClick={onClose}
            aria-label="Tutup dialog"
            className="rounded-lg p-1 text-[#92A4BC] hover:bg-[#142238] hover:text-[#EEF3F9] cursor-pointer"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="space-y-3 text-xs text-[#92A4BC] leading-relaxed">{children}</div>

        <div className="flex justify-end gap-2 pt-2 border-t border-[rgba(148,176,212,0.12)]">
          <Button variant="secondary" size="sm" disabled={loading} onClick={onClose}>
            {cancelLabel}
          </Button>
          <Button
            variant={tone === 'danger' ? 'danger' : tone === 'warning' ? 'gold' : 'primary'}
            size="sm"
            loading={loading}
            disabled={confirmDisabled}
            onClick={() => void onConfirm()}
          >
            {confirmLabel}
          </Button>
        </div>
      </div>
    </div>
  );
};
