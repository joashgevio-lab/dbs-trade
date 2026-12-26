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
      <p className="text-center text-xs font-medium tracking-wide text-[#19C7C8]">
        {currentMessage}
      </p>
      <div className="rounded-xl border border-[rgba(145,170,200,0.14)] bg-[#0B1422]/85 p-3 space-y-1.5">
        {steps.map((step) => (
          <div key={step.id} className="flex items-center justify-between text-xs gap-2">
            <div className="flex items-center gap-2 min-w-0">
              {step.status === 'done' && <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-[#16C784]" />}
              {step.status === 'warn' && <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-[#E8B85C]" />}
              {step.status === 'error' && <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-[#EA5B62]" />}
              {step.status === 'running' && <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin text-[#19C7C8]" />}
              {step.status === 'pending' && (
                <span className="h-2 w-2 ml-0.5 mr-1 rounded-full bg-[#8998AC]/40 shrink-0" />
              )}
              <span
                className={`truncate ${
                  step.status === 'pending'
                    ? 'text-[#8998AC]/70'
                    : step.status === 'error'
                      ? 'text-[#EA5B62]'
                      : 'text-[#F0F4F8]'
                }`}
              >
                {step.label}
              </span>
            </div>
            {step.detail && (
              <span className="text-[11px] text-[#8998AC] shrink-0 tabular-nums">{step.detail}</span>
            )}
          </div>
        ))}
      </div>
    </div>
  );
};
