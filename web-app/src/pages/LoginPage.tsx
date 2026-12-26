import React, { useState } from 'react';
import { ShieldCheck, Lock } from 'lucide-react';
import { dbsApi, getApiBaseUrl, saveTokens, setApiBaseUrl } from '../api/client';
import type { UserProfile } from '../types/api';

interface LoginPageProps {
  onAuthenticated: (user: UserProfile) => void;
}

export const LoginPage: React.FC<LoginPageProps> = ({ onAuthenticated }) => {
  const [isRegister, setIsRegister] = useState(false);
  const [serverUrl, setServerUrl] = useState(getApiBaseUrl());
  const [fullName, setFullName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setInfo(null);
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
        setInfo('Registrasi berhasil. Silakan masuk dengan email & password Anda.');
        setIsRegister(false);
      } else {
        const tokens = await dbsApi.login(email, password);
        saveTokens(tokens);
        const me = await dbsApi.me();
        onAuthenticated(me);
      }
    } catch (err) {
      setError((err as Error).message || 'Autentikasi gagal');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-[#070D17] px-4 py-10">
      <div className="w-full max-w-md dbs-card-gold p-6 sm:p-8 space-y-6">
        <div className="flex flex-col items-center text-center gap-3">
          {/* Original Preserved DBS TRADE Logo */}
          <div className="h-20 w-20 rounded-2xl border border-[#D6AE63]/40 bg-[#102039] p-2">
            <img
              src="/brand/dbs-trade-logo.png"
              alt="DBS TRADE Official Logo"
              className="h-full w-full object-contain"
            />
          </div>
          <div>
            <h1 className="font-display text-2xl font-extrabold tracking-wider text-[#F0F4F8]">
              DBS TRADE
            </h1>
            <p className="text-xs font-semibold text-[#D6AE63]">
              Institutional Trading Control Center PRO v2.0
            </p>
            <p className="mt-1 text-[11px] text-[#8998AC]">
              XAUUSD • Buy Limit / Sell Limit Only • Fail-Closed Risk Guard
            </p>
          </div>
        </div>

        {error && (
          <div className="rounded-xl border border-[#EA5B62]/45 bg-[#EA5B62]/10 px-3.5 py-2.5 text-xs text-[#EA5B62]">
            {error}
          </div>
        )}
        {info && (
          <div className="rounded-xl border border-[#16C784]/45 bg-[#16C784]/10 px-3.5 py-2.5 text-xs text-[#16C784]">
            {info}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-3.5">
          <div>
            <label className="block text-xs text-[#8998AC] mb-1">Backend HTTPS API URL</label>
            <input
              type="url"
              required
              value={serverUrl}
              onChange={(e) => setServerUrl(e.target.value)}
              className="w-full rounded-xl border border-[rgba(145,170,200,0.2)] bg-[#070D17] px-3.5 py-2.5 text-xs text-[#F0F4F8] focus:border-[#19C7C8] focus:outline-none"
            />
          </div>

          {isRegister && (
            <div>
              <label className="block text-xs text-[#8998AC] mb-1">Nama Lengkap</label>
              <input
                type="text"
                required
                minLength={2}
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                placeholder="DBS Trade User"
                className="w-full rounded-xl border border-[rgba(145,170,200,0.2)] bg-[#070D17] px-3.5 py-2.5 text-sm text-[#F0F4F8] focus:border-[#19C7C8] focus:outline-none"
              />
            </div>
          )}

          <div>
            <label className="block text-xs text-[#8998AC] mb-1">Email</label>
            <input
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="trader@domain.com"
              className="w-full rounded-xl border border-[rgba(145,170,200,0.2)] bg-[#070D17] px-3.5 py-2.5 text-sm text-[#F0F4F8] focus:border-[#19C7C8] focus:outline-none"
            />
          </div>

          <div>
            <label className="block text-xs text-[#8998AC] mb-1">Password (minimal 8 karakter)</label>
            <input
              type="password"
              required
              minLength={8}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full rounded-xl border border-[rgba(145,170,200,0.2)] bg-[#070D17] px-3.5 py-2.5 text-sm text-[#F0F4F8] focus:border-[#19C7C8] focus:outline-none"
            />
          </div>

          <button
            type="submit"
            disabled={busy}
            className="w-full rounded-xl bg-gradient-to-r from-[#19C7C8] to-[#D6AE63] py-2.5 text-sm font-extrabold text-[#070D17] hover:opacity-95 disabled:opacity-50 transition"
          >
            {busy ? 'Memverifikasi...' : isRegister ? 'Daftar Akun DBS TRADE' : 'Masuk ke Control Center'}
          </button>
        </form>

        <div className="flex items-center justify-between pt-2 border-t border-[rgba(145,170,200,0.12)] text-xs">
          <button
            type="button"
            onClick={() => {
              setIsRegister((v) => !v);
              setError(null);
            }}
            className="text-[#19C7C8] hover:underline font-medium"
          >
            {isRegister ? 'Sudah punya akun? Masuk' : 'Belum punya akun? Daftar Baru'}
          </button>
          <span className="inline-flex items-center gap-1 text-[11px] text-[#8998AC]">
            <Lock className="h-3 w-3 text-[#D6AE63]" /> HTTPS + JWT Rotation
          </span>
        </div>

        <div className="flex items-center justify-center gap-2 text-[11px] text-[#8998AC]">
          <ShieldCheck className="h-3.5 w-3.5 text-[#16C784]" />
          <span>API keys & broker credentials never stored in browser storage.</span>
        </div>
      </div>
    </div>
  );
};
