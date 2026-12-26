import React, { useEffect, useState, useCallback } from 'react';
import { RefreshCw } from 'lucide-react';
import { dbsApi, getAccessToken, getApiBaseUrl, setApiBaseUrl } from '../../api/client';
import type { DashboardData, SystemHealth, UserProfile } from '../../types/api';
import { SplashLogo } from './SplashLogo';
import { SplashProgress } from './SplashProgress';
import { InitializationStatus, type InitStepItem } from './InitializationStatus';
import { SplashTransition } from './SplashTransition';

export interface SplashBootResult {
  health: SystemHealth;
  user: UserProfile | null;
  dashboard: DashboardData | null;
}

interface SplashScreenProps {
  warmStart?: boolean;
  onReady: (result: SplashBootResult) => void;
}

const INITIAL_STEPS: InitStepItem[] = [
  { id: 'config', label: 'Loading configuration', status: 'pending' },
  { id: 'backend', label: 'Checking backend connection', status: 'pending' },
  { id: 'auth', label: 'Checking authentication', status: 'pending' },
  { id: 'sync', label: 'Synchronizing application services', status: 'pending' },
  { id: 'mt5', label: 'Checking MT5 connection', status: 'pending' },
  { id: 'ready', label: 'Preparing dashboard', status: 'pending' },
];

export const SplashScreen: React.FC<SplashScreenProps> = ({ warmStart = false, onReady }) => {
  const [steps, setSteps] = useState<InitStepItem[]>(INITIAL_STEPS);
  const [currentMessage, setCurrentMessage] = useState('Initializing application...');
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [serverInput, setServerInput] = useState(getApiBaseUrl());
  const [exiting, setExiting] = useState(false);

  const patchStep = useCallback(
    (id: string, status: InitStepItem['status'], detail?: string) => {
      setSteps((prev) => prev.map((s) => (s.id === id ? { ...s, status, detail } : s)));
    },
    []
  );

  const runBootSequence = useCallback(async () => {
    setErrorMsg(null);
    setSteps(INITIAL_STEPS.map((s) => ({ ...s, status: 'pending', detail: undefined })));

    // Stage 1: Configuration
    setCurrentMessage('Loading configuration...');
    patchStep('config', 'running');
    const baseUrl = getApiBaseUrl();
    patchStep('config', 'done', new URL(baseUrl).host);

    // Stage 2: Real Backend Health Check
    setCurrentMessage('Checking backend connection...');
    patchStep('backend', 'running');
    let health: SystemHealth;
    try {
      health = await dbsApi.health();
      if (health.status !== 'healthy') {
        patchStep('backend', 'warn', health.status);
      } else {
        patchStep('backend', 'done', '200 OK');
      }
    } catch (err) {
      const msg = (err as Error).message || 'Backend unreachable';
      patchStep('backend', 'error', 'Offline');
      setCurrentMessage('Backend unavailable');
      setErrorMsg(`Tidak dapat terhubung ke backend (${baseUrl}): ${msg}`);
      return;
    }

    // Stage 3: Authentication check
    setCurrentMessage('Checking authentication...');
    patchStep('auth', 'running');
    let user: UserProfile | null = null;
    if (getAccessToken()) {
      try {
        user = await dbsApi.me();
        patchStep('auth', 'done', user.role);
      } catch {
        patchStep('auth', 'warn', 'Sign-in required');
      }
    } else {
      patchStep('auth', 'done', 'Guest');
    }

    // Stage 4 & 5: Synchronize services & Check MT5 (never block app if MT5 is offline!)
    let dashboard: DashboardData | null = null;
    if (user) {
      setCurrentMessage('Synchronizing application services...');
      patchStep('sync', 'running');
      try {
        dashboard = await dbsApi.dashboard();
        patchStep('sync', 'done', dashboard.active_symbol);
      } catch {
        patchStep('sync', 'warn', 'Partial');
      }

      setCurrentMessage('Checking MT5 connection...');
      patchStep('mt5', 'running');
      const mt5State = dashboard?.vps_ea_status || 'DISCONNECTED';
      if (mt5State === 'ONLINE') {
        patchStep('mt5', 'done', 'ONLINE');
      } else {
        // Explicitly allow dashboard access even when MT5 is disconnected
        patchStep('mt5', 'warn', mt5State);
      }
    } else {
      patchStep('sync', 'done', 'Deferred');
      patchStep('mt5', 'done', 'Pending auth');
    }

    // Stage 6: Prepare Dashboard / Login transition
    setCurrentMessage('Preparing dashboard...');
    patchStep('ready', 'done', 'Ready');

    const minDisplayMs = warmStart ? 260 : 750;
    window.setTimeout(() => {
      setExiting(true);
      window.setTimeout(() => {
        onReady({ health, user, dashboard });
      }, 300);
    }, minDisplayMs);
  }, [onReady, patchStep, warmStart]);

  useEffect(() => {
    void runBootSequence();
  }, [runBootSequence]);

  const completed = steps.filter((s) => s.status === 'done' || s.status === 'warn').length;

  return (
    <SplashTransition exiting={exiting}>
      {/* Subtle institutional ambient financial waveform & restrained candlestick details */}
      <div aria-hidden="true" className="pointer-events-none absolute inset-0 overflow-hidden">
        <div className="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 h-[420px] w-[420px] rounded-full bg-[#19C7C8]/[0.04] blur-3xl" />
        <div className="absolute top-1/3 left-1/2 -translate-x-1/2 h-[260px] w-[520px] rounded-full bg-[#D6AE63]/[0.04] blur-3xl" />
        <svg
          className="absolute bottom-8 left-1/2 -translate-x-1/2 w-[92%] max-w-3xl h-24 opacity-35"
          viewBox="0 0 600 80"
          fill="none"
        >
          <path
            d="M0 58 Q60 44 115 52 T230 36 T350 42 T475 20 T600 28"
            stroke="#19C7C8"
            strokeWidth="1.5"
            className="animate-dbs-wave"
          />
          <path
            d="M0 64 Q80 54 150 58 T300 44 T450 32 T600 18"
            stroke="#D6AE63"
            strokeWidth="1"
            opacity="0.55"
            className="animate-dbs-wave"
          />
          {/* Restrained institutional candlestick silhouettes */}
          {[90, 130, 170, 210, 250, 290, 330, 370, 410, 450, 490].map((x, idx) => {
            const up = idx % 3 !== 1;
            const h = 10 + ((idx * 7) % 18);
            const y = 52 - h - (idx % 4) * 4;
            return (
              <g key={x} opacity="0.35">
                <line x1={x} y1={y - 5} x2={x} y2={y + h + 5} stroke={up ? '#16C784' : '#EA5B62'} strokeWidth="1" />
                <rect x={x - 3} y={y} width="6" height={h} rx="1" fill={up ? '#16C784' : '#EA5B62'} />
              </g>
            );
          })}
        </svg>
      </div>

      <div className="relative z-10 flex w-full max-w-md flex-col items-center gap-6">
        <SplashLogo compact={warmStart} />

        <div className="text-center space-y-1.5">
          <h1 className="font-display text-2xl sm:text-3xl font-extrabold tracking-[0.14em] text-[#F0F4F8]">
            DBS TRADE
          </h1>
          <p className="text-xs sm:text-sm font-semibold tracking-wide text-[#D6AE63]">
            Institutional Trading Control Center PRO
          </p>
          <p className="text-[11px] uppercase tracking-[0.22em] text-[#8998AC]">
            Control • Monitor • Execute • Analyze
          </p>
        </div>

        <SplashProgress completedSteps={completed} totalSteps={steps.length} hasError={Boolean(errorMsg)} />
        <InitializationStatus steps={steps} currentMessage={currentMessage} />

        {errorMsg && (
          <div className="w-full max-w-sm rounded-xl border border-[#EA5B62]/45 bg-[#EA5B62]/10 p-3.5 space-y-3">
            <p className="text-xs text-[#EA5B62] leading-relaxed">{errorMsg}</p>
            <div className="space-y-2">
              <label className="block text-[11px] text-[#8998AC]">Backend API Base URL</label>
              <input
                type="url"
                value={serverInput}
                onChange={(e) => setServerInput(e.target.value)}
                className="w-full rounded-lg border border-[rgba(145,170,200,0.22)] bg-[#070D17] px-3 py-2 text-xs text-[#F0F4F8] focus:border-[#19C7C8] focus:outline-none"
              />
            </div>
            <button
              type="button"
              onClick={() => {
                setApiBaseUrl(serverInput);
                void runBootSequence();
              }}
              className="flex w-full items-center justify-center gap-2 rounded-lg bg-[#19C7C8] px-4 py-2 text-xs font-bold text-[#070D17] hover:bg-[#19C7C8]/90 transition"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Coba Hubungkan Ulang
            </button>
          </div>
        )}
      </div>
    </SplashTransition>
  );
};
