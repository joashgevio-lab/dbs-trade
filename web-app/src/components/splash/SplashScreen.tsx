import React, { useEffect, useState, useCallback, useRef } from 'react';
import { RefreshCw } from 'lucide-react';
import { dbsApi, getAccessToken, getApiBaseUrl, setApiBaseUrl } from '../../api/client';
import type { DashboardData, SystemHealth, UserProfile } from '../../types/api';
import { Button, FieldLabel, TextInput } from '../ui';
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
  { id: 'config', label: 'Inisialisasi konfigurasi aplikasi', status: 'pending' },
  { id: 'backend', label: 'Pemeriksaan koneksi Backend API', status: 'pending' },
  { id: 'auth', label: 'Verifikasi sesi autentikasi', status: 'pending' },
  { id: 'mt5', label: 'Pemeriksaan koneksi MT5 & EA', status: 'pending' },
  { id: 'ai', label: 'Inisialisasi modul AI Center', status: 'pending' },
  { id: 'ready', label: 'Menyiapkan trading workspace', status: 'pending' },
];

export const SplashScreen: React.FC<SplashScreenProps> = ({ warmStart = false, onReady }) => {
  const [steps, setSteps] = useState<InitStepItem[]>(INITIAL_STEPS);
  const [currentMessage, setCurrentMessage] = useState('Menginisialisasi DBS TRADE...');
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [serverInput, setServerInput] = useState(getApiBaseUrl());
  const [exiting, setExiting] = useState(false);

  const mountedRef = useRef(true);
  const timersRef = useRef<number[]>([]);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      timersRef.current.forEach((id) => window.clearTimeout(id));
      timersRef.current = [];
    };
  }, []);

  const patchStep = useCallback(
    (id: string, status: InitStepItem['status'], detail?: string) => {
      if (!mountedRef.current) return;
      setSteps((prev) => prev.map((s) => (s.id === id ? { ...s, status, detail } : s)));
    },
    []
  );

  const runBootSequence = useCallback(async () => {
    setErrorMsg(null);
    setSteps(INITIAL_STEPS.map((s) => ({ ...s, status: 'pending', detail: undefined })));

    // Stage 1: Brand Reveal & Configuration
    setCurrentMessage('Memuat konfigurasi aplikasi...');
    patchStep('config', 'running');
    const baseUrl = getApiBaseUrl();
    let hostLabel = baseUrl;
    try {
      hostLabel = new URL(baseUrl).host;
    } catch {
      // keep raw
    }
    patchStep('config', 'done', hostLabel);

    // Stage 2: Real Backend Health Check
    setCurrentMessage('Memeriksa koneksi Backend API...');
    patchStep('backend', 'running');
    const t0 = performance.now();
    let health: SystemHealth;
    try {
      health = await dbsApi.health();
      if (!mountedRef.current) return;
      const ms = Math.round(performance.now() - t0);
      if (health.status !== 'healthy') {
        patchStep('backend', 'warn', `${health.status} (${ms} ms)`);
      } else {
        patchStep('backend', 'done', `v${health.version} • ${ms} ms`);
      }
    } catch (err) {
      if (!mountedRef.current) return;
      const msg = (err as Error).message || 'Backend tidak dapat dijangkau';
      patchStep('backend', 'error', 'Offline');
      setCurrentMessage('Backend tidak tersedia');
      setErrorMsg(`Tidak dapat terhubung ke backend (${baseUrl}): ${msg}`);
      return;
    }

    // Stage 3: Authentication Check
    setCurrentMessage('Memverifikasi autentikasi...');
    patchStep('auth', 'running');
    let user: UserProfile | null = null;
    if (getAccessToken()) {
      try {
        user = await dbsApi.me();
        if (!mountedRef.current) return;
        patchStep('auth', 'done', user.role);
      } catch {
        if (!mountedRef.current) return;
        patchStep('auth', 'warn', 'Perlu login');
      }
    } else {
      patchStep('auth', 'done', 'Tamu');
    }

    // Stage 4 & 5: MT5 Connection & AI Module Initialization (never blocks entry if MT5/AI offline!)
    let dashboard: DashboardData | null = null;
    if (user) {
      setCurrentMessage('Memeriksa terminal MT5 & EA...');
      patchStep('mt5', 'running');
      try {
        dashboard = await dbsApi.dashboard();
        if (!mountedRef.current) return;
        const mt5State = dashboard.vps_ea_status || 'DISCONNECTED';
        if (mt5State === 'ONLINE') {
          patchStep('mt5', 'done', `${dashboard.active_symbol} ONLINE`);
        } else {
          patchStep('mt5', 'warn', mt5State);
        }
      } catch {
        if (!mountedRef.current) return;
        patchStep('mt5', 'warn', 'Tertunda');
      }

      setCurrentMessage('Menyiapkan modul AI Center...');
      patchStep('ai', 'running');
      if (dashboard) {
        if (dashboard.ai?.enabled === false) {
          patchStep('ai', 'warn', 'AI PAUSED');
        } else if (dashboard.ai?.model) {
          patchStep('ai', 'done', dashboard.ai.operating_mode || 'READY');
        } else {
          patchStep('ai', 'warn', 'Belum dikonfigurasi');
        }
      } else {
        patchStep('ai', 'warn', 'Menunggu sinkronisasi');
      }
    } else {
      patchStep('mt5', 'done', 'Menunggu login');
      patchStep('ai', 'done', 'Menunggu login');
    }

    // Stage 6: Ready
    setCurrentMessage('Siap masuk ke DBS TRADE...');
    patchStep('ready', 'done', 'Siap');

    const minDisplayMs = warmStart ? 220 : 650;
    const t1 = window.setTimeout(() => {
      if (!mountedRef.current) return;
      setExiting(true);
      const t2 = window.setTimeout(() => {
        if (!mountedRef.current) return;
        onReady({ health, user, dashboard });
      }, 280);
      timersRef.current.push(t2);
    }, minDisplayMs);
    timersRef.current.push(t1);
  }, [onReady, patchStep, warmStart]);

  useEffect(() => {
    void runBootSequence();
  }, [runBootSequence]);

  const completed = steps.filter((s) => s.status === 'done' || s.status === 'warn').length;

  return (
    <SplashTransition exiting={exiting}>
      {/* Restrained Obsidian & Champagne Gold Atmospheric Backdrop */}
      <div aria-hidden="true" className="pointer-events-none absolute inset-0 overflow-hidden">
        <div className="absolute top-1/3 left-1/2 -translate-x-1/2 -translate-y-1/2 h-[340px] w-[520px] rounded-full bg-[#D8B268]/[0.05] blur-3xl" />
        <div className="absolute bottom-1/4 left-1/2 -translate-x-1/2 h-[280px] w-[420px] rounded-full bg-[#1ED3D4]/[0.035] blur-3xl" />
        <svg
          className="absolute bottom-6 left-1/2 -translate-x-1/2 w-[92%] max-w-3xl h-20 opacity-30"
          viewBox="0 0 600 80"
          fill="none"
        >
          <path
            d="M0 58 Q60 44 115 52 T230 36 T350 42 T475 20 T600 28"
            stroke="#D8B268"
            strokeWidth="1.5"
            className="animate-dbs-wave"
          />
          <path
            d="M0 64 Q80 54 150 58 T300 44 T450 32 T600 18"
            stroke="#1ED3D4"
            strokeWidth="1"
            opacity="0.55"
            className="animate-dbs-wave"
          />
        </svg>
      </div>

      <div className="relative z-10 flex w-full max-w-md flex-col items-center gap-5">
        <SplashLogo compact={warmStart} />

        <div className="text-center space-y-1.5">
          <div className="inline-flex items-center gap-2">
            <h1 className="font-display text-2xl sm:text-3xl font-extrabold tracking-[0.14em] text-[#EEF3F9]">
              DBS TRADE
            </h1>
          </div>
          <p className="text-xs sm:text-sm font-semibold tracking-wide text-[#F0C985]">
            Institutional Trading Control Center PRO
          </p>
          <div className="flex items-center justify-center gap-2">
            <span className="rounded-full border border-[#D8B268]/40 bg-[#D8B268]/12 px-2.5 py-0.5 font-mono-num text-[10px] font-bold text-[#F0C985]">
              v2.2.0
            </span>
            <span className="text-[10px] uppercase tracking-[0.2em] text-[#92A4BC]">
              Control • Monitor • Execute • Analyze
            </span>
          </div>
        </div>

        <SplashProgress completedSteps={completed} totalSteps={steps.length} hasError={Boolean(errorMsg)} />
        <InitializationStatus steps={steps} currentMessage={currentMessage} />

        {errorMsg && (
          <div className="w-full max-w-sm rounded-xl border border-[#F0525A]/50 bg-[#F0525A]/10 p-4 space-y-3">
            <p className="text-xs text-[#F0525A] leading-relaxed">{errorMsg}</p>
            <div>
              <FieldLabel htmlFor="splash-server-url">Backend HTTPS API URL</FieldLabel>
              <TextInput
                id="splash-server-url"
                type="url"
                mono
                value={serverInput}
                onChange={(e) => setServerInput(e.target.value)}
              />
            </div>
            <div className="flex gap-2">
              <Button
                variant="gold"
                size="sm"
                fullWidth
                icon={<RefreshCw className="h-3.5 w-3.5" />}
                onClick={() => {
                  try {
                    setApiBaseUrl(serverInput);
                    void runBootSequence();
                  } catch (e) {
                    setErrorMsg((e as Error).message);
                  }
                }}
              >
                Coba Hubungkan Ulang
              </Button>
            </div>
          </div>
        )}
      </div>
    </SplashTransition>
  );
};
