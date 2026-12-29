import React from 'react';

interface SplashProgressProps {
  completedSteps: number;
  totalSteps: number;
  hasError?: boolean;
}

/** Reflects actual completed initialization stages — never fabricated percentages. */
export const SplashProgress: React.FC<SplashProgressProps> = ({
  completedSteps,
  totalSteps,
  hasError = false,
}) => {
  const ratio = totalSteps > 0 ? Math.min(100, Math.round((completedSteps / totalSteps) * 100)) : 0;

  return (
    <div className="w-full max-w-sm space-y-2">
      <div className="flex items-center justify-between text-xs text-[#92A4BC] font-mono-num">
        <span>
          Tahap {Math.min(completedSteps, totalSteps)} / {totalSteps}
        </span>
        <span className={`font-bold ${hasError ? 'text-[#F0525A]' : 'text-[#F0C985]'}`}>{ratio}%</span>
      </div>
      <div className="h-2 w-full overflow-hidden rounded-full bg-[#0A111E] border border-[rgba(148,176,212,0.16)]">
        <div
          className={`h-full rounded-full transition-[width] duration-300 ${
            hasError
              ? 'bg-[#F0525A]'
              : 'bg-gradient-to-r from-[#D8B268] via-[#F0C985] to-[#16C784]'
          }`}
          style={{ width: `${ratio}%` }}
        />
      </div>
    </div>
  );
};
