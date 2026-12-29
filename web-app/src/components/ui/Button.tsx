import React from 'react';
import { Loader2 } from 'lucide-react';

export type ButtonVariant = 'gold' | 'primary' | 'secondary' | 'ghost' | 'danger' | 'success';
export type ButtonSize = 'xs' | 'sm' | 'md' | 'lg';

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  loading?: boolean;
  icon?: React.ReactNode;
  fullWidth?: boolean;
}

const VARIANT_CLASSES: Record<ButtonVariant, string> = {
  gold: 'dbs-btn-gold text-[#050911]',
  primary:
    'bg-[#1ED3D4] text-[#050911] font-bold border border-[#1ED3D4]/80 hover:bg-[#3CE0E0] shadow-sm',
  secondary:
    'bg-[#142238] text-[#EEF3F9] font-semibold border border-[rgba(148,176,212,0.2)] hover:border-[#D8B268]/45 hover:bg-[#1A2B45]',
  ghost:
    'bg-transparent text-[#92A4BC] font-medium border border-transparent hover:bg-[#142238]/70 hover:text-[#EEF3F9]',
  danger:
    'bg-[#F0525A] text-white font-bold border border-[#F0525A]/80 hover:bg-[#E0434B] shadow-sm',
  success:
    'bg-[#16C784] text-[#050911] font-bold border border-[#16C784]/80 hover:bg-[#1FD690] shadow-sm',
};

const SIZE_CLASSES: Record<ButtonSize, string> = {
  xs: 'h-7 px-2.5 text-[11px] rounded-lg gap-1',
  sm: 'h-8.5 px-3 text-xs rounded-lg gap-1.5',
  md: 'h-10 px-4 text-xs rounded-xl gap-2',
  lg: 'h-11 px-5 text-sm rounded-xl gap-2',
};

export const Button: React.FC<ButtonProps> = ({
  variant = 'secondary',
  size = 'md',
  loading = false,
  icon,
  fullWidth = false,
  disabled,
  className = '',
  children,
  type = 'button',
  ...rest
}) => {
  return (
    <button
      type={type}
      disabled={disabled || loading}
      className={`inline-flex items-center justify-center whitespace-nowrap transition select-none cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed ${
        VARIANT_CLASSES[variant]
      } ${SIZE_CLASSES[size]} ${fullWidth ? 'w-full' : ''} ${className}`}
      {...rest}
    >
      {loading ? <Loader2 className="h-3.5 w-3.5 animate-spin shrink-0" /> : icon}
      {children}
    </button>
  );
};
