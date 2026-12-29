import React from 'react';

interface SplashLogoProps {
  compact?: boolean;
}

/**
 * Preserves the original DBS TRADE logo asset bit-for-bit without altering artwork,
 * colors, typography, or aspect ratio.
 */
export const SplashLogo: React.FC<SplashLogoProps> = ({ compact = false }) => {
  return (
    <div
      className={`relative overflow-hidden rounded-2xl border border-[#D8B268]/45 bg-[#0F192B]/90 shadow-[0_20px_50px_rgba(2,6,14,0.7)] animate-dbs-logo ${
        compact ? 'h-20 w-20 p-2' : 'h-24 w-24 sm:h-28 sm:w-28 p-2.5'
      }`}
    >
      <img
        src="/brand/dbs-trade-logo.png"
        alt="DBS TRADE Official Logo"
        className="h-full w-full object-contain select-none"
        draggable={false}
      />
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 animate-dbs-sweep bg-gradient-to-r from-transparent via-[#F0C985]/35 to-transparent"
      />
    </div>
  );
};
