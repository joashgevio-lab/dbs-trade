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
      <div className="flex items-center justify-between text-xs text-[#8998AC] tabular-nums">
        <span>
          Stage {Math.min(completedSteps, totalSteps)} / {totalSteps}
        </span>
        <span className={hasError ? 'text-[#EA5B62]' : 'text-[#D6AE63]'}>{ratio}%</span>
      </div>
      <div className="h-1.5 w-full overflow-hidden rounded-full bg-[#102039] border border-[rgba(145,170,200,0.14)]">
        <div
          className={`h-full rounded-full transition-all duration-300 ${
            hasError
              ? 'bg-[#EA5B62]'
              : 'bg-gradient-to-r from-[#19C7C8] via-[#D6AE63] to-[#16C784]'
          }`}
          style={{ width: `${ratio}%` }}
        />
      </div>
    </div>
  );
};
