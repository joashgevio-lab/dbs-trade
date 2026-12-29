import React from 'react';

export const FieldLabel: React.FC<{
  htmlFor?: string;
  children: React.ReactNode;
  hint?: string;
  className?: string;
}> = ({ htmlFor, children, hint, className = '' }) => (
  <div className={`flex items-center justify-between gap-2 mb-1.5 ${className}`}>
    <label htmlFor={htmlFor} className="text-[11px] font-semibold text-[#92A4BC]">
      {children}
    </label>
    {hint && <span className="text-[10px] text-[#64768E]">{hint}</span>}
  </div>
);

const BASE_INPUT =
  'w-full rounded-xl border border-[rgba(148,176,212,0.18)] bg-[#070D18] px-3 py-2 text-xs text-[#EEF3F9] placeholder-[#64768E] transition focus:border-[#D8B268]/70 focus:outline-none disabled:opacity-45 disabled:cursor-not-allowed';

export interface TextInputProps extends React.InputHTMLAttributes<HTMLInputElement> {
  mono?: boolean;
}

export const TextInput: React.FC<TextInputProps> = ({
  mono = false,
  className = '',
  ...rest
}) => <input className={`${BASE_INPUT} ${mono ? 'font-mono-num' : ''} ${className}`} {...rest} />;

export const SelectInput: React.FC<React.SelectHTMLAttributes<HTMLSelectElement>> = ({
  className = '',
  children,
  ...rest
}) => (
  <select className={`${BASE_INPUT} cursor-pointer ${className}`} {...rest}>
    {children}
  </select>
);

export const TextAreaInput: React.FC<React.TextareaHTMLAttributes<HTMLTextAreaElement>> = ({
  className = '',
  ...rest
}) => <textarea className={`${BASE_INPUT} resize-y ${className}`} {...rest} />;
