import React from 'react';

interface SplashLogoProps {
  compact?: boolean;
}

/**
 * Preserves the original DBS TRADE logo asset bit-for-bit without altering artwork,
 * colors, typography, or aspect ratio. Applies the restrained metallic gold light
 * sweep solely to the premium container overlay.
 */
export const SplashLogo: React.FC<SplashLogoProps> = ({ compact = false }) => {
  return (
    <div
      className={`relative overflow-hidden rounded-2xl border border-[#D6AE63]/35 bg-[#102039]/80 shadow-[0_18px_48px_rgba(0,0,0,0.55)] animate-dbs-logo ${
        compact ? 'h-20 w-20 p-2' : 'h-28 w-28 sm:h-32 sm:w-32 p-2.5'
      }`}
    >
      <img
        src="/brand/dbs-trade-logo.png"
        alt="DBS TRADE Official Logo"
        className="h-full w-full object-contain select-none"
        draggable={false}
      />
      {/* Restrained Metallic Gold Light Sweep on container overlay */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 animate-dbs-sweep bg-gradient-to-r from-transparent via-[#D6AE63]/35 to-transparent"
      />
    </div>
  );
};
