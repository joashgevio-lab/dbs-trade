import React from 'react';
import { CheckCircle2, AlertTriangle, Loader2 } from 'lucide-react';

export interface InitStepItem {
  id: string;
  label: string;
  status: 'pending' | 'running' | 'done' | 'warn' | 'error';
  detail?: string;
}

interface InitializationStatusProps {
  steps: InitStepItem[];
  currentMessage: string;
}

export const InitializationStatus: React.FC<InitializationStatusProps> = ({
  steps,
  currentMessage,
}) => {
  return (
    <div className="w-full max-w-sm space-y-3">
      <p className="text-center text-xs font-semibold tracking-wide text-[#F0C985]">
        {currentMessage}
      </p>
      <div className="rounded-xl border border-[rgba(148,176,212,0.14)] bg-[#0A111E]/95 p-3.5 space-y-2 shadow-xl">
        {steps.map((step) => (
          <div key={step.id} className="flex items-center justify-between text-xs gap-2">
            <div className="flex items-center gap-2.5 min-w-0">
              {step.status === 'done' && <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-[#16C784]" />}
              {step.status === 'warn' && <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-[#F0B949]" />}
              {step.status === 'error' && <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-[#F0525A]" />}
              {step.status === 'running' && (
                <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin text-[#F0C985]" />
              )}
              {step.status === 'pending' && (
                <span className="h-2 w-2 ml-0.5 mr-1 rounded-full bg-[#64768E]/45 shrink-0" />
              )}
              <span
                className={`truncate ${
                  step.status === 'pending'
                    ? 'text-[#64768E]'
                    : step.status === 'error'
                      ? 'text-[#F0525A] font-medium'
                      : 'text-[#EEF3F9]'
                }`}
              >
                {step.label}
              </span>
            </div>
            {step.detail && (
              <span className="text-[10.5px] text-[#92A4BC] shrink-0 font-mono-num">
                {step.detail}
              </span>
            )}
          </div>
        ))}
      </div>
    </div>
  );
};
