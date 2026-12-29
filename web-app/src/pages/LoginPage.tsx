import React, { useState } from 'react';
import {
  CheckCircle2,
  Eye,
  EyeOff,
  Lock,
  Mail,
  Server,
  ShieldCheck,
  User,
  ChevronDown,
  ChevronUp,
} from 'lucide-react';
import { dbsApi, getApiBaseUrl, saveTokens, setApiBaseUrl } from '../api/client';
import type { UserProfile } from '../types/api';
import { Button, FieldLabel, SegmentedTabs, TextInput } from '../components/ui';

interface LoginPageProps {
  onAuthenticated: (user: UserProfile) => void;
}

export const LoginPage: React.FC<LoginPageProps> = ({ onAuthenticated }) => {
  const [authTab, setAuthTab] = useState<'login' | 'register'>('login');
  const [serverUrl, setServerUrl] = useState(getApiBaseUrl());
  const [showServerConfig, setShowServerConfig] = useState(false);
  const [serverCheckStatus, setServerCheckStatus] = useState<{ ok: boolean; text: string } | null>(null);
  const [testingServer, setTestingServer] = useState(false);

  const [fullName, setFullName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);

  const isRegister = authTab === 'register';

  const handleTestBackend = async () => {
    setTestingServer(true);
    setServerCheckStatus(null);
    setError(null);
    try {
      setApiBaseUrl(serverUrl);
      const t0 = performance.now();
      const h = await dbsApi.health();
      const ms = Math.round(performance.now() - t0);
      setServerCheckStatus({
        ok: h.status === 'healthy',
        text: `Terhubung — ${h.app_name} v${h.version} (${ms} ms)`,
      });
    } catch (err) {
      setServerCheckStatus({
        ok: false,
        text: (err as Error).message || 'Gagal menghubungi server backend.',
      });
    } finally {
      setTestingServer(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (busy) return;
    setError(null);
    setInfo(null);

    if (isRegister && password !== confirmPassword) {
      setError('Konfirmasi password tidak cocok.');
      return;
    }

    setBusy(true);
    try {
      setApiBaseUrl(serverUrl);
      if (isRegister) {
        await dbsApi.register(
          email,
          password,
          fullName,
          Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'
        );
        setInfo('Registrasi berhasil. Silakan masuk menggunakan email dan password Anda.');
        setConfirmPassword('');
        setAuthTab('login');
      } else {
        const tokens = await dbsApi.login(email, password);
        saveTokens(tokens);
        const me = await dbsApi.me();
        onAuthenticated(me);
      }
    } catch (err) {
      setError((err as Error).message || 'Autentikasi gagal. Periksa email, password, dan URL backend.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-[#050911] px-4 py-8 relative overflow-hidden">
      {/* Subtle Obsidian/Gold Atmospheric Glow */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute top-0 left-1/2 -translate-x-1/2 h-[320px] w-[580px] rounded-full bg-[#D8B268]/[0.05] blur-3xl"
      />

      <div className="relative z-10 w-full max-w-[440px] dbs-surface-gold p-6 sm:p-8 space-y-5 shadow-2xl">
        {/* Brand Identity — ORIGINAL DBS TRADE LOGO PRESERVED */}
        <div className="flex flex-col items-center text-center gap-3">
          <div className="h-20 w-20 rounded-2xl border border-[#D8B268]/45 bg-[#0F192B] p-2 shadow-lg">
            <img
              src="/brand/dbs-trade-logo.png"
              alt="DBS TRADE Official Logo"
              className="h-full w-full object-contain select-none"
              draggable={false}
            />
          </div>
          <div className="space-y-1">
            <div className="flex items-center justify-center gap-2">
              <h1 className="font-display text-2xl font-extrabold tracking-[0.12em] text-[#EEF3F9]">
                DBS TRADE
              </h1>
              <span className="rounded-full border border-[#D8B268]/45 bg-[#D8B268]/14 px-2 py-0.5 font-mono-num text-[10px] font-bold text-[#F0C985]">
                v2.2.0
              </span>
            </div>
            <p className="text-xs font-semibold text-[#F0C985]">
              Institutional Trading Control Center PRO
            </p>
            <p className="text-[11px] text-[#92A4BC]">
              MT5 EA Sync • Single Active Cycle Lock • BYOK AI Center
            </p>
          </div>
        </div>

        {/* Segmented Login / Register Switch */}
        <SegmentedTabs
          fullWidth
          activeId={authTab}
          onChange={(next) => {
            setAuthTab(next);
            setError(null);
            setInfo(null);
          }}
          items={[
            { id: 'login', label: 'Masuk (Login)' },
            { id: 'register', label: 'Daftar Akun Baru' },
          ]}
        />

        {error && (
          <div
            role="alert"
            className="rounded-xl border border-[#F0525A]/50 bg-[#F0525A]/12 px-3.5 py-2.5 text-xs text-[#F0525A]"
          >
            {error}
          </div>
        )}
        {info && (
          <div
            role="status"
            className="rounded-xl border border-[#16C784]/45 bg-[#16C784]/12 px-3.5 py-2.5 text-xs text-[#16C784]"
          >
            {info}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-3.5">
          {isRegister && (
            <div>
              <FieldLabel htmlFor="auth-fullname">Nama Lengkap</FieldLabel>
              <div className="relative">
                <User className="h-4 w-4 text-[#64768E] absolute left-3 top-2.5 pointer-events-none" />
                <TextInput
                  id="auth-fullname"
                  type="text"
                  required
                  minLength={2}
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  placeholder="Nama trader / operator"
                  className="pl-9 py-2.5 text-sm"
                />
              </div>
            </div>
          )}

          <div>
            <FieldLabel htmlFor="auth-email">Email</FieldLabel>
            <div className="relative">
              <Mail className="h-4 w-4 text-[#64768E] absolute left-3 top-2.5 pointer-events-none" />
              <TextInput
                id="auth-email"
                type="email"
                required
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="trader@domain.com"
                className="pl-9 py-2.5 text-sm"
              />
            </div>
          </div>

          <div>
            <FieldLabel htmlFor="auth-password" hint="Min. 8 karakter">
              Password
            </FieldLabel>
            <div className="relative">
              <Lock className="h-4 w-4 text-[#64768E] absolute left-3 top-2.5 pointer-events-none" />
              <TextInput
                id="auth-password"
                type={showPassword ? 'text' : 'password'}
                required
                minLength={8}
                autoComplete={isRegister ? 'new-password' : 'current-password'}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Masukkan password Anda"
                className="pl-9 pr-10 py-2.5 text-sm"
              />
              <button
                type="button"
                onClick={() => setShowPassword((v) => !v)}
                aria-label={showPassword ? 'Sembunyikan password' : 'Tampilkan password'}
                className="absolute right-2.5 top-2 p-1 text-[#92A4BC] hover:text-[#EEF3F9] cursor-pointer"
              >
                {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
              </button>
            </div>
          </div>

          {isRegister && (
            <div>
              <FieldLabel htmlFor="auth-confirm-password">Konfirmasi Password</FieldLabel>
              <div className="relative">
                <Lock className="h-4 w-4 text-[#64768E] absolute left-3 top-2.5 pointer-events-none" />
                <TextInput
                  id="auth-confirm-password"
                  type={showPassword ? 'text' : 'password'}
                  required
                  minLength={8}
                  autoComplete="new-password"
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  placeholder="Ulangi password Anda"
                  className="pl-9 py-2.5 text-sm"
                />
              </div>
            </div>
          )}

          <Button type="submit" variant="gold" size="lg" fullWidth loading={busy}>
            {busy
              ? 'Memverifikasi...'
              : isRegister
                ? 'Daftar Akun DBS TRADE'
                : 'Masuk ke Control Center'}
          </Button>
        </form>

        {/* Collapsible Backend HTTPS URL Configuration */}
        <div className="border-t border-[rgba(148,176,212,0.12)] pt-3 space-y-2.5">
          <button
            type="button"
            onClick={() => setShowServerConfig((v) => !v)}
            className="flex w-full items-center justify-between rounded-xl border border-[rgba(148,176,212,0.14)] bg-[#0A111E] px-3 py-2 text-xs text-[#92A4BC] hover:text-[#EEF3F9] hover:border-[#D8B268]/35 transition cursor-pointer"
          >
            <span className="flex items-center gap-2 font-medium">
              <Server className="h-3.5 w-3.5 text-[#D8B268]" />
              Konfigurasi Backend HTTPS URL
            </span>
            {showServerConfig ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
          </button>

          {showServerConfig && (
            <div className="rounded-xl border border-[rgba(148,176,212,0.14)] bg-[#070D18] p-3 space-y-2.5">
              <div>
                <FieldLabel htmlFor="login-server-url">Backend API Base URL (HTTPS)</FieldLabel>
                <TextInput
                  id="login-server-url"
                  type="url"
                  mono
                  required
                  value={serverUrl}
                  onChange={(e) => setServerUrl(e.target.value)}
                />
              </div>
              <Button
                variant="secondary"
                size="xs"
                fullWidth
                loading={testingServer}
                onClick={() => void handleTestBackend()}
              >
                Tes Koneksi Backend
              </Button>
              {serverCheckStatus && (
                <p
                  className={`flex items-center gap-1.5 text-[11px] font-medium ${
                    serverCheckStatus.ok ? 'text-[#16C784]' : 'text-[#F0525A]'
                  }`}
                >
                  {serverCheckStatus.ok && <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />}
                  <span>{serverCheckStatus.text}</span>
                </p>
              )}
            </div>
          )}

          <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-[#64768E]">
            <span className="inline-flex items-center gap-1">
              <Lock className="h-3 w-3 text-[#D8B268]" /> HTTPS + JWT Rotation
            </span>
            <span className="inline-flex items-center gap-1">
              <ShieldCheck className="h-3.5 w-3.5 text-[#16C784]" /> Zero Keys in Browser
            </span>
          </div>
        </div>
      </div>
    </div>
  );
};
