import React from 'react';

interface SplashTransitionProps {
  exiting: boolean;
  children: React.ReactNode;
}

export const SplashTransition: React.FC<SplashTransitionProps> = ({ exiting, children }) => {
  return (
    <div
      className={`fixed inset-0 z-50 flex flex-col items-center justify-center bg-[#070D17] px-5 transition-opacity duration-350 ${
        exiting ? 'opacity-0 pointer-events-none' : 'opacity-100 animate-dbs-fade'
      }`}
    >
      {children}
    </div>
  );
};
