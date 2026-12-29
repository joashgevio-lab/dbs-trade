import React from 'react';

interface SplashTransitionProps {
  exiting: boolean;
  children: React.ReactNode;
}

export const SplashTransition: React.FC<SplashTransitionProps> = ({ exiting, children }) => {
  return (
    <div
      className={`fixed inset-0 z-50 flex flex-col items-center justify-center bg-[#050911] px-5 py-6 overflow-y-auto transition-opacity duration-300 ${
        exiting ? 'opacity-0 pointer-events-none' : 'opacity-100 animate-dbs-fade'
      }`}
    >
      {children}
    </div>
  );
};
