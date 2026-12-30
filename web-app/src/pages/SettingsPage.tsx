import React, { useEffect, useState } from 'react';
import {
  Brain,
  CheckCircle2,
  Coins,
  Cpu,
  History,
  Lock,
  PlusCircle,
  Server,
  Settings as SettingsIcon,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Terminal,
  Trash2,
  User,
} from 'lucide-react';
import { dbsApi, getApiBaseUrl, setApiBaseUrl } from '../api/client';
import type { AICostStats, DashboardData, SystemHealth, UserProfile } from '../types/api';
import {
  formatIdrNumber,
  loadAiFxPreference,
  saveAiFxPreference,
  type AiFxMode,
} from '../utils/aiCurrency';
import {
  Button,
  ConfirmModal,
  EmptyState,
  FieldLabel,
  HeroBanner,
  SectionHeader,
  SegmentedTabs,
  SelectInput,
  StatusPill,
  SurfaceCard,
  TextInput,
} from '../components/ui';

export const SettingsPage: React.FC<{
  user: UserProfile;
  dashboard?: DashboardData | null;
  initialTab?: 'general' | 'security' | 'about';
  onUserUpdated: (u: UserProfile) => void;
  onGlobalRefresh?: () => void;
  onServerUrlChanged?: () => void;
  onNotify: (m: string, err?: boolean) => void;
}> = ({ user, dashboard = null, initialTab = 'general', onUserUpdated, onGlobalRefresh, onServerUrlChanged, onNotify }) => {
  const [tab, setTab] = useState<'general' | 'security' | 'about'>(initialTab);
  const [fullName, setFullName] = useState(user.full_name);
  const [timezone, setTimezone] = useState(user.timezone);
  const [serverUrl, setServerUrl] = useState(getApiBaseUrl());
  const [devices, setDevices] = useState<Array<Record<string, unknown>>>([]);
  const [auditLogs, setAuditLogs] = useState<Array<Record<string, unknown>>>([]);
  const [sysHealth, setSysHealth] = useState<SystemHealth | null>(null);
  const [aiCost, setAiCost] = useState<AICostStats | null>(null);
  const initFx = loadAiFxPreference();
  const [fxMode, setFxMode] = useState<AiFxMode>(initFx.mode);
  const [fxManualRate, setFxManualRate] = useState<string>(String(initFx.manualRate));
  const [savingProfile, setSavingProfile] = useState(false);
  const [revokeTarget, setRevokeTarget] = useState<Record<string, unknown> | null>(null);
  const [revoking, setRevoking] = useState(false);

  // BUG-010: Broker Account onboarding & LIVE activation controls
  const [acctLabel, setAcctLabel] = useState('MT5 Primary Account');
  const [brokerName, setBrokerName] = useState('');
  const [acctNumber, setAcctNumber] = useState('');
  const [serverName, setServerName] = useState('');
  const [acctEnv, setAcctEnv] = useState<'DEMO' | 'LIVE'>('DEMO');
  const [acctSymbol, setAcctSymbol] = useState('XAUUSD');
  const [creatingAcct, setCreatingAcct] = useState(false);
  const [liveAck, setLiveAck] = useState(false);
  const [livePhrase, setLivePhrase] = useState('');
  const [activatingLive, setActivatingLive] = useState(false);

  useEffect(() => {
    setTab(initialTab);
  }, [initialTab]);

  useEffect(() => {
    Promise.all([
      dbsApi.devices(),
      dbsApi.auditLogs(),
      dbsApi.health().catch(() => null),
      dbsApi.aiCost().catch(() => null),
    ])
      .then(([d, a, h, c]) => {
        setDevices(d);
        setAuditLogs(a);
        if (h) setSysHealth(h);
        if (c) setAiCost(c);
      })
      .catch(() => {});
  }, []);

  const handleSaveAiFx = (e: React.FormEvent) => {
    e.preventDefault();
    const parsed = Number(fxManualRate);
    if (fxMode === 'MANUAL' && (!Number.isFinite(parsed) || parsed < 1000 || parsed > 100000)) {
      onNotify('Kurs manual USD → IDR harus antara Rp 1.000 s/d Rp 100.000.', true);
      return;
    }
    const saved = saveAiFxPreference(fxMode, parsed);
    setFxMode(saved.mode);
    setFxManualRate(String(saved.manualRate));
    onNotify(
      saved.mode === 'AUTO'
        ? 'Kurs Biaya AI diset ke Otomatis Live (USD → IDR harian).'
        : `Kurs Biaya AI diset manual: Rp ${formatIdrNumber(saved.manualRate)} / USD.`
    );
  };

  const handleSaveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    if (savingProfile) return;
    setSavingProfile(true);
    try {
      const updated = await dbsApi.updateMe({ full_name: fullName, timezone });
      onUserUpdated(updated);
      onNotify('Profil pengguna berhasil diperbarui.');
    } catch (err) {
      onNotify((err as Error).message, true);
    } finally {
      setSavingProfile(false);
    }
  };

  const handleSaveServerUrl = () => {
    try {
      const changed = setApiBaseUrl(serverUrl);
      if (changed) {
        onNotify('Endpoint API HTTPS diubah. Sesi dibersihkan — silakan login kembali ke server baru.');
        onServerUrlChanged?.();
      } else {
        onNotify('Endpoint API HTTPS sudah sesuai.');
      }
    } catch (err) {
      onNotify((err as Error).message || 'URL backend tidak valid.', true);
    }
  };

  const handleCreateAccount = async (e: React.FormEvent) => {
    e.preventDefault();
    if (creatingAcct) return;
    setCreatingAcct(true);
    try {
      await dbsApi.createAccount({
        label: acctLabel.trim(),
        broker_name: brokerName.trim(),
        account_number: acctNumber.trim(),
        server_name: serverName.trim(),
        environment: acctEnv,
        active_symbol: acctSymbol.trim().toUpperCase() || 'XAUUSD',
      });
      onNotify('Akun broker MT5 berhasil ditambahkan. Buka VPS/MT5 Monitor untuk membuat kredensial EA.');
      setBrokerName('');
      setAcctNumber('');
      setServerName('');
      onGlobalRefresh?.();
    } catch (err) {
      onNotify((err as Error).message, true);
    } finally {
      setCreatingAcct(false);
    }
  };

  const handleActivateLive = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!dashboard?.account_id || activatingLive) return;
    setActivatingLive(true);
    try {
      await dbsApi.activateLiveAccount(dashboard.account_id, {
        confirm_live_risk_acknowledgement: liveAck,
        confirmation_phrase: livePhrase.trim(),
      });
      setLivePhrase('');
      setLiveAck(false);
      onNotify('LIVE Trading telah diaktifkan secara eksplisit di backend.');
      onGlobalRefresh?.();
    } catch (err) {
      onNotify((err as Error).message, true);
    } finally {
      setActivatingLive(false);
    }
  };

  const handleConfirmRevoke = async () => {
    if (!revokeTarget || revoking) return;
    setRevoking(true);
    try {
      await dbsApi.revokeDevice(String(revokeTarget.id));
      setDevices((prev) => prev.filter((x) => x.id !== revokeTarget.id));
      setRevokeTarget(null);
      onNotify('Perangkat & sesi autentikasi terkait berhasil dicabut.');
    } catch (err) {
      onNotify((err as Error).message, true);
    } finally {
      setRevoking(false);
    }
  };

  return (
    <div className="space-y-4">
      <HeroBanner
        icon={<SettingsIcon className="h-5 w-5" />}
        title="Settings, Security & System Info"
        subtitle="Kelola profil akun, endpoint HTTPS backend, sesi perangkat aktif, dan audit log keamanan."
        actions={
          <SegmentedTabs
            size="sm"
            activeId={tab}
            onChange={setTab}
            items={[
              { id: 'general', label: 'Profil & Aplikasi', icon: <User className="h-3.5 w-3.5" /> },
              {
                id: 'security',
                label: 'Security & Devices',
                icon: <Lock className="h-3.5 w-3.5" />,
                badge: devices.length,
              },
              {
                id: 'about',
                label: 'About Update v2.2.0',
                icon: <Sparkles className="h-3.5 w-3.5" />,
              },
            ]}
          />
        }
      />

      {tab === 'general' && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <SurfaceCard padding="lg">
            <form onSubmit={handleSaveProfile} className="space-y-3.5">
              <SectionHeader icon={<User className="h-4 w-4" />} title="Profil Pengguna" />
              <div>
                <FieldLabel>Email</FieldLabel>
                <TextInput disabled value={user.email} />
              </div>
              <div>
                <FieldLabel>Nama Lengkap</FieldLabel>
                <TextInput
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  required
                  minLength={2}
                />
              </div>
              <div>
                <FieldLabel>Timezone</FieldLabel>
                <TextInput value={timezone} onChange={(e) => setTimezone(e.target.value)} required />
              </div>
              <Button type="submit" variant="gold" size="sm" loading={savingProfile}>
                Simpan Profil
              </Button>
            </form>
          </SurfaceCard>

          <SurfaceCard padding="lg" className="space-y-4">
            <SectionHeader icon={<Server className="h-4 w-4" />} title="Backend API Endpoint" />
            <div className="space-y-2.5">
              <div>
                <FieldLabel hint="Wajib HTTPS">Backend API Base URL</FieldLabel>
                <TextInput
                  type="url"
                  mono
                  value={serverUrl}
                  onChange={(e) => setServerUrl(e.target.value)}
                />
              </div>
              <Button variant="secondary" size="sm" onClick={handleSaveServerUrl}>
                Simpan API URL
              </Button>
            </div>

            <div className="pt-3 border-t border-[rgba(148,176,212,0.12)] space-y-1.5 text-xs text-[#92A4BC]">
              <p>
                Product:{' '}
                <strong className="text-[#EEF3F9]">
                  DBS TRADE Institutional Control Center PRO v2.2.4
                </strong>
              </p>
              <p>
                Quant Engine:{' '}
                <strong className="text-[#F0C985]">
                  {sysHealth?.components?.compute_engine === 'rust_native'
                    ? `Native Rust Core (ABI v${sysHealth.components.rust_core_abi ?? 1})`
                    : 'Hybrid Python + Rust Ready'}
                </strong>
              </p>
              <p>
                Recommended MT5 EA:{' '}
                <strong className="text-[#16C784]">DBS_TRADE.mq5 v2.0.5 (Manual Close + Auto BE/Trailing)</strong>
              </p>
              <p>
                Cycle Protection:{' '}
                <strong className="text-[#1ED3D4]">Single Active Trade Cycle Lock (Fail-Closed)</strong>
              </p>
            </div>
          </SurfaceCard>

          {/* AI Cost Currency FX Settings (USD -> IDR for AI Center) */}
          <SurfaceCard padding="lg" className="lg:col-span-2 space-y-3.5">
            <SectionHeader
              icon={<Coins className="h-4 w-4 text-[#F0C985]" />}
              title="Kurs Konversi Biaya AI Center (USD → IDR)"
              subtitle="Khusus tampilan estimasi biaya token & budget di AI Center agar cocok dengan saldo Rupiah (tidak memengaruhi kalkulasi trading MT5)."
              right={
                <StatusPill tone={fxMode === 'AUTO' ? 'teal' : 'gold'}>
                  {fxMode === 'AUTO'
                    ? `AUTO LIVE • Rp ${formatIdrNumber(aiCost?.usd_to_idr_rate ?? 16300)}/USD`
                    : `MANUAL • Rp ${formatIdrNumber(Number(fxManualRate) || 16300)}/USD`}
                </StatusPill>
              }
            />
            <form onSubmit={handleSaveAiFx} className="grid grid-cols-1 sm:grid-cols-3 gap-3 items-end">
              <div>
                <FieldLabel>Mode Kurs AI Center</FieldLabel>
                <SelectInput
                  value={fxMode}
                  onChange={(e) => setFxMode(e.target.value as AiFxMode)}
                >
                  <option value="AUTO">Otomatis Live (Kurs Harian Server)</option>
                  <option value="MANUAL">Override Manual (Tetap)</option>
                </SelectInput>
              </div>
              <div>
                <FieldLabel
                  hint={
                    aiCost?.usd_to_idr_rate
                      ? `Live: Rp ${formatIdrNumber(aiCost.usd_to_idr_rate)}`
                      : 'Default 16.300'
                  }
                >
                  Kurs Manual (Rp / 1 USD)
                </FieldLabel>
                <TextInput
                  type="number"
                  mono
                  min={1000}
                  max={100000}
                  step={50}
                  disabled={fxMode === 'AUTO'}
                  value={fxManualRate}
                  onChange={(e) => setFxManualRate(e.target.value)}
                />
              </div>
              <div>
                <Button type="submit" variant="gold" size="sm" fullWidth>
                  Simpan Pengaturan Kurs
                </Button>
              </div>
            </form>
          </SurfaceCard>

          {/* BUG-010: Broker Account Onboarding & LIVE Activation */}
          <SurfaceCard padding="lg" className="lg:col-span-2 space-y-4">
            <SectionHeader
              icon={<PlusCircle className="h-4 w-4" />}
              title="Akun Broker MT5 & Aktivasi LIVE Trading"
              subtitle="Tambahkan akun MT5 baru atau aktifkan mode LIVE secara eksplisit dengan frasa konfirmasi risiko."
              right={
                dashboard?.has_account && (
                  <StatusPill tone={dashboard.live_trading_enabled ? 'negative' : 'teal'}>
                    {dashboard.environment} {dashboard.live_trading_enabled ? '• LIVE AKTIF' : '• SAFE DEMO'}
                  </StatusPill>
                )
              }
            />

            {!dashboard?.has_account ? (
              <form onSubmit={handleCreateAccount} className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
                <div>
                  <FieldLabel>Label Akun</FieldLabel>
                  <TextInput value={acctLabel} onChange={(e) => setAcctLabel(e.target.value)} required minLength={2} />
                </div>
                <div>
                  <FieldLabel>Nama Broker</FieldLabel>
                  <TextInput value={brokerName} onChange={(e) => setBrokerName(e.target.value)} placeholder="Contoh: Exness / Valetax" required minLength={2} />
                </div>
                <div>
                  <FieldLabel>Nomor Akun MT5</FieldLabel>
                  <TextInput mono value={acctNumber} onChange={(e) => setAcctNumber(e.target.value)} placeholder="12345678" required minLength={2} />
                </div>
                <div>
                  <FieldLabel>Nama Server MT5</FieldLabel>
                  <TextInput mono value={serverName} onChange={(e) => setServerName(e.target.value)} placeholder="Broker-Demo01" required minLength={2} />
                </div>
                <div>
                  <FieldLabel>Environment</FieldLabel>
                  <SelectInput value={acctEnv} onChange={(e) => setAcctEnv(e.target.value as 'DEMO' | 'LIVE')}>
                    <option value="DEMO">DEMO (Recommended)</option>
                    <option value="LIVE">LIVE</option>
                  </SelectInput>
                </div>
                <div>
                  <FieldLabel>Simbol Utama</FieldLabel>
                  <TextInput mono value={acctSymbol} onChange={(e) => setAcctSymbol(e.target.value)} placeholder="XAUUSD" required />
                </div>
                <div className="sm:col-span-2 lg:col-span-3">
                  <Button type="submit" variant="gold" size="sm" loading={creatingAcct}>
                    Simpan &amp; Buat Akun Broker MT5
                  </Button>
                </div>
              </form>
            ) : !dashboard.live_trading_enabled ? (
              <form onSubmit={handleActivateLive} className="space-y-3 rounded-xl border border-[#F0525A]/45 bg-[#F0525A]/8 p-3.5">
                <div className="flex items-center gap-2 text-xs font-bold text-[#F0525A]">
                  <ShieldAlert className="h-4 w-4 shrink-0" />
                  <span>Aktivasi Akun LIVE Trading (Memerlukan Konfirmasi Risiko Eksplisit)</span>
                </div>
                <label className="flex items-start gap-2 text-xs text-[#EEF3F9] cursor-pointer">
                  <input
                    type="checkbox"
                    checked={liveAck}
                    onChange={(e) => setLiveAck(e.target.checked)}
                    className="mt-0.5 accent-[#F0525A]"
                  />
                  <span>Saya memahami seluruh risiko trading pada akun LIVE menggunakan dana riil di MT5.</span>
                </label>
                <div className="flex flex-wrap gap-2 items-center">
                  <div className="flex-1 min-w-[220px]">
                    <TextInput
                      mono
                      value={livePhrase}
                      onChange={(e) => setLivePhrase(e.target.value)}
                      placeholder="Ketik persis: ENABLE LIVE DBS TRADE"
                    />
                  </div>
                  <Button
                    type="submit"
                    variant="danger"
                    size="sm"
                    loading={activatingLive}
                    disabled={!liveAck || livePhrase.trim().toUpperCase() !== 'ENABLE LIVE DBS TRADE'}
                  >
                    Aktifkan LIVE Trading
                  </Button>
                </div>
              </form>
            ) : (
              <p className="text-xs text-[#16C784]">
                Akun broker aktif ({dashboard.active_symbol}) telah terkonfirmasi untuk LIVE Trading.
              </p>
            )}
          </SurfaceCard>
        </div>
      )}

      {tab === 'security' && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <SurfaceCard padding="lg" className="space-y-3">
            <SectionHeader
              icon={<ShieldCheck className="h-4 w-4" />}
              title={`Active Devices (${devices.length})`}
              subtitle="Cabut akses perangkat yang sudah tidak digunakan."
            />
            {devices.length === 0 ? (
              <EmptyState compact title="Tidak ada perangkat terdaftar" />
            ) : (
              <div className="divide-y divide-[rgba(148,176,212,0.08)]">
                {devices.map((d) => (
                  <div
                    key={String(d.id)}
                    className="flex items-center justify-between gap-3 py-2.5 text-xs"
                  >
                    <div className="min-w-0">
                      <p className="font-semibold text-[#EEF3F9] truncate">
                        {String(d.device_name)}{' '}
                        <StatusPill tone="neutral" className="ml-1">
                          {String(d.platform)}
                        </StatusPill>
                      </p>
                      <p className="text-[11px] text-[#92A4BC] font-mono-num mt-0.5">
                        Last seen: {String(d.last_seen_at).replace('T', ' ').slice(0, 19)} UTC
                      </p>
                    </div>
                    <Button
                      variant="danger"
                      size="xs"
                      icon={<Trash2 className="h-3.5 w-3.5" />}
                      onClick={() => setRevokeTarget(d)}
                    >
                      Revoke
                    </Button>
                  </div>
                ))}
              </div>
            )}
          </SurfaceCard>

          <SurfaceCard padding="lg" className="space-y-3">
            <SectionHeader
              icon={<Lock className="h-4 w-4" />}
              title={`Security & Trading Audit Logs (${auditLogs.length})`}
            />
            {auditLogs.length === 0 ? (
              <EmptyState compact title="Belum ada audit log" />
            ) : (
              <div className="max-h-72 overflow-y-auto space-y-1.5 font-mono-num text-xs">
                {auditLogs.slice(0, 25).map((l) => (
                  <div
                    key={String(l.id)}
                    className="rounded-xl border border-[rgba(148,176,212,0.1)] bg-[#070D18] px-3 py-2 flex items-center justify-between gap-2"
                  >
                    <span className="text-[11px] text-[#1ED3D4] truncate">
                      {String(l.event_type)}
                    </span>
                    <span className="text-[10.5px] text-[#92A4BC] shrink-0">
                      {String(l.created_at).replace('T', ' ').slice(0, 19)}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </SurfaceCard>
        </div>
      )}

      {tab === 'about' && (
        <div className="space-y-4">
          {/* Runtime & Release Summary Card */}
          <SurfaceCard padding="lg" className="space-y-4">
            <SectionHeader
              icon={<Sparkles className="h-4 w-4 text-[#F0C985]" />}
              title="DBS TRADE v2.2.4 — Pure Custom Prompt (8K), Auto AI SL/TP & MT5 Timezone Fix"
              subtitle="Mendukung Mode Pure Custom Prompt hingga 8.000 karakter tanpa bentrok aturan bawaan, SL/TP & R:R Auto AI (0 = dinamis), normalisasi otomatis jam broker MT5 anti MARKET_DATA_STALE, kurs IDR live, dan Rust Native (36x)."
              right={
                <div className="flex flex-wrap items-center gap-2">
                  <StatusPill tone="gold">APP v2.2.4</StatusPill>
                  <StatusPill tone="teal">MT5 EA v2.0.5</StatusPill>
                  <StatusPill
                    tone={sysHealth?.components?.compute_engine === 'rust_native' ? 'positive' : 'neutral'}
                  >
                    {sysHealth?.components?.compute_engine === 'rust_native'
                      ? `RUST NATIVE • ABI v${sysHealth.components.rust_core_abi ?? 1}`
                      : 'PYTHON FALLBACK'}
                  </StatusPill>
                </div>
              }
            />

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
              <div className="rounded-xl border border-[rgba(148,176,212,0.12)] bg-[#070D18] p-3">
                <p className="text-[10.5px] uppercase tracking-wider text-[#64768E]">Backend Runtime</p>
                <p className="mt-1 font-mono-num font-bold text-[#EEF3F9]">
                  v{sysHealth?.version ?? '2.2.4'} ({sysHealth?.environment ?? 'production'})
                </p>
              </div>
              <div className="rounded-xl border border-[rgba(148,176,212,0.12)] bg-[#070D18] p-3">
                <p className="text-[10.5px] uppercase tracking-wider text-[#64768E]">Quant Compute</p>
                <p className="mt-1 font-mono-num font-bold text-[#F0C985]">
                  {sysHealth?.components?.compute_engine === 'rust_native' ? 'Rust Native (36x)' : 'Pure Python'}
                </p>
              </div>
              <div className="rounded-xl border border-[rgba(148,176,212,0.12)] bg-[#070D18] p-3">
                <p className="text-[10.5px] uppercase tracking-wider text-[#64768E]">MT5 EA &amp; Android</p>
                <p className="mt-1 font-mono-num font-bold text-[#16C784]">EA v2.0.5 • APK vCode 16</p>
              </div>
              <div className="rounded-xl border border-[rgba(148,176,212,0.12)] bg-[#070D18] p-3">
                <p className="text-[10.5px] uppercase tracking-wider text-[#64768E]">Database Schema</p>
                <p className="mt-1 font-mono-num font-bold text-[#1ED3D4]">Alembic 0009 (Pure Custom 8K)</p>
              </div>
            </div>
          </SurfaceCard>

          {/* Categorized What's New Grid */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <SurfaceCard padding="lg" className="space-y-2.5">
              <SectionHeader
                icon={<Cpu className="h-4 w-4 text-[#F0C985]" />}
                title="1. Hybrid Native Rust Quant Core (`dbs_core_rs` ABI v1)"
                subtitle="Akselerasi kalkulasi SMC/ICT/FVG/CISD & Backtest + Hardening P3 (RST-001/002/003)"
              />
              <ul className="space-y-1.5 text-xs text-[#B9C7DA]">
                <li className="flex gap-2">
                  <CheckCircle2 className="h-3.5 w-3.5 text-[#16C784] shrink-0 mt-0.5" />
                  <span>
                    <strong className="text-[#EEF3F9]">36x Lebih Cepat</strong> pada walk-forward backtest 600 bar (6.21 ms Rust vs 223.43 ms Python) dengan paritas matematis 100% identik dan zero-lookahead bias.
                  </span>
                </li>
                <li className="flex gap-2">
                  <CheckCircle2 className="h-3.5 w-3.5 text-[#16C784] shrink-0 mt-0.5" />
                  <span>
                    <strong className="text-[#EEF3F9]">FFI Memory &amp; Security Hardening</strong>: Staging library di direktori privat <code className="text-[#F0C985]">0o700</code> + atomic replace + cleanup otomatis, batas <code className="text-[#F0C985]">MAX_CANDLES</code>, penolakan <code className="text-[#F0C985]">NaN/Inf</code>, serta <code className="text-[#F0C985]">catch_unwind</code> di seluruh 11 entrypoint C ABI.
                  </span>
                </li>
                <li className="flex gap-2">
                  <CheckCircle2 className="h-3.5 w-3.5 text-[#16C784] shrink-0 mt-0.5" />
                  <span>
                    <strong className="text-[#EEF3F9]">2-Stage Docker Build</strong> (<code className="text-[#1ED3D4]">rust:1.88-slim-bookworm</code> → <code className="text-[#1ED3D4]">python:3.12.8-slim-bookworm</code>) dengan fallback Pure-Python otomatis jika binary native tidak tersedia.
                  </span>
                </li>
              </ul>
            </SurfaceCard>

            <SurfaceCard padding="lg" className="space-y-2.5">
              <SectionHeader
                icon={<ShieldCheck className="h-4 w-4 text-[#16C784]" />}
                title="2. Audit Keamanan Menyeluruh (P0 / P1 / P2)"
                subtitle="Penutupan celah DoS, SSRF, Auth, WebSocket & Supply Chain"
              />
              <ul className="space-y-1.5 text-xs text-[#B9C7DA]">
                <li className="flex gap-2">
                  <CheckCircle2 className="h-3.5 w-3.5 text-[#16C784] shrink-0 mt-0.5" />
                  <span>
                    <strong className="text-[#EEF3F9]">WebSocket Pool DoS Fixed</strong>: Sesi DB hanya dibuka singkat saat handshake tiket WS, validasi <code className="text-[#F0C985]">Origin</code> (4403), serta batas pool DB &amp; SQLite WAL.
                  </span>
                </li>
                <li className="flex gap-2">
                  <CheckCircle2 className="h-3.5 w-3.5 text-[#16C784] shrink-0 mt-0.5" />
                  <span>
                    <strong className="text-[#EEF3F9]">Redis Pooled &amp; SSRF Guard</strong>: Rate-limit atomic Lua script + backoff, validasi SSRF runtime pada Custom AI Base URL, penolakan path traversal <code className="text-[#F0C985]">model_id</code>, dan penonaktifan Swagger di produksi.
                  </span>
                </li>
                <li className="flex gap-2">
                  <CheckCircle2 className="h-3.5 w-3.5 text-[#16C784] shrink-0 mt-0.5" />
                  <span>
                    <strong className="text-[#EEF3F9]">Auth &amp; Session Hardening</strong>: Hashing Argon2 non-blocking, rotasi refresh token atomik, logout selalu mencabut sesi aktif + memutus WebSocket, dan kewajiban kunci JWT &amp; Fernet terpisah.
                  </span>
                </li>
              </ul>
            </SurfaceCard>

            <SurfaceCard padding="lg" className="space-y-2.5">
              <SectionHeader
                icon={<Brain className="h-4 w-4 text-[#1ED3D4]" />}
                title="3. Dual-AI Intelligence, Budget Guard &amp; Risk Engine Riil"
                subtitle="Konsensus anti-bias, perlindungan biaya token &amp; kalkulasi kerugian riil"
              />
              <ul className="space-y-1.5 text-xs text-[#B9C7DA]">
                <li className="flex gap-2">
                  <CheckCircle2 className="h-3.5 w-3.5 text-[#16C784] shrink-0 mt-0.5" />
                  <span>
                    <strong className="text-[#EEF3F9]">Strict Blind AI 2 &amp; Anti-Injection</strong>: AI 2 Blind tidak lagi menerima <code className="text-[#F0C985]">scanner_hint</code>, teks bebas AI 1 dibuang di Stage 2, dan stance <code className="text-[#F0C985]">AVOID_MARKET / WAIT</code> langsung menahan eksekusi.
                  </span>
                </li>
                <li className="flex gap-2">
                  <CheckCircle2 className="h-3.5 w-3.5 text-[#16C784] shrink-0 mt-0.5" />
                  <span>
                    <strong className="text-[#EEF3F9]">Budget Hard-Stop &amp; Dispatch Dual-AI</strong>: Pemblokiran biaya dilakukan sebelum memanggil LLM, harga negatif OpenRouter (<code className="text-[#F0C985]">-1</code>) ditolak, eksekusi <code className="text-[#16C784]">BUY_NOW / SELL_NOW</code> &amp; <code className="text-[#16C784]">MANUAL_APPROVAL</code> berjalan lancar meski Auto Trading OFF, plus proteksi CAS anti double-click Approve.
                  </span>
                </li>
                <li className="flex gap-2">
                  <CheckCircle2 className="h-3.5 w-3.5 text-[#16C784] shrink-0 mt-0.5" />
                  <span>
                    <strong className="text-[#EEF3F9]">Real Risk Metrics &amp; Anti-Halusinasi</strong>: Daily/Weekly loss %, drawdown %, dan consecutive losses kini dihitung langsung dari tabel <code className="text-[#1ED3D4]">Deal</code> &amp; <code className="text-[#1ED3D4]">AccountSnapshot</code> UTC, disertai batas kewajaran harga terhadap Bid/Ask live.
                  </span>
                </li>
              </ul>
            </SurfaceCard>

            <SurfaceCard padding="lg" className="space-y-2.5">
              <SectionHeader
                icon={<Terminal className="h-4 w-4 text-[#F0C985]" />}
                title="4. MT5 Bridge Fail-Closed &amp; MT5 EA v2.0.5"
                subtitle="Sinkronisasi manual close, perlindungan BE/Trailing &amp; akurasi akun cent"
              />
              <ul className="space-y-1.5 text-xs text-[#B9C7DA]">
                <li className="flex gap-2">
                  <CheckCircle2 className="h-3.5 w-3.5 text-[#16C784] shrink-0 mt-0.5" />
                  <span>
                    <strong className="text-[#EEF3F9]">Manual Close MT5 Auto-Sync</strong>: EA v2.0.5 mendeteksi posisi DBS yang ditutup manual oleh trader di MT5 (walau <code className="text-[#F0C985]">DEAL_MAGIC == 0</code>), langsung mengirim event <code className="text-[#16C784]">POSITION_CLOSED</code>, melepas lock siklus, dan mencatat deal di Trade History &amp; Reports.
                  </span>
                </li>
                <li className="flex gap-2">
                  <CheckCircle2 className="h-3.5 w-3.5 text-[#16C784] shrink-0 mt-0.5" />
                  <span>
                    <strong className="text-[#EEF3F9]">Auto BEP &amp; Trailing Lebih Andal</strong>: Berjalan di <code className="text-[#1ED3D4]">OnTick()</code> sebelum HTTP backoff dan menghormati <code className="text-[#1ED3D4]">SYMBOL_TRADE_FREEZE_LEVEL</code> broker.
                  </span>
                </li>
                <li className="flex gap-2">
                  <CheckCircle2 className="h-3.5 w-3.5 text-[#16C784] shrink-0 mt-0.5" />
                  <span>
                    <strong className="text-[#EEF3F9]">Akurasi Margin USDcent &amp; Fail-Closed Lock</strong>: Mengirim <code className="text-[#1ED3D4]">margin_per_1_lot</code> &amp; <code className="text-[#1ED3D4]">account_currency</code>, penanganan <code className="text-[#F0C985]">DONE_PARTIAL</code>, serta <code className="text-[#F0525A]">ERROR_LOCKED</code> otomatis saat perintah <code className="text-[#F0C985]">DISPATCHED</code> kedaluwarsa atau retcode broker ambigu (10031).
                  </span>
                </li>
              </ul>
            </SurfaceCard>

            <SurfaceCard padding="lg" className="lg:col-span-2 space-y-2.5">
              <SectionHeader
                icon={<History className="h-4 w-4 text-[#1ED3D4]" />}
                title="5. Web Dashboard PRO, Android Hybrid (vCode 12), Database &amp; CI"
                subtitle="Perbaikan UX menyeluruh, integritas analitik, keamanan WebView &amp; otomasi kualitas"
              />
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs text-[#B9C7DA]">
                <ul className="space-y-1.5">
                  <li className="flex gap-2">
                    <CheckCircle2 className="h-3.5 w-3.5 text-[#16C784] shrink-0 mt-0.5" />
                    <span>
                      <strong className="text-[#EEF3F9]">Web PRO UX</strong>: UUID perangkat unik persisten, proteksi nilai <code className="text-[#F0C985]">0</code> pada Min Confidence &amp; BE Offset, KPI khusus closing deals di Trade History &amp; Reports, penghapusan storm polling heartbeat, serta form pembuatan akun &amp; aktivasi LIVE di Settings.
                    </span>
                  </li>
                  <li className="flex gap-2">
                    <CheckCircle2 className="h-3.5 w-3.5 text-[#16C784] shrink-0 mt-0.5" />
                    <span>
                      <strong className="text-[#EEF3F9]">Android Hybrid Hardening</strong>: Validasi origin pada <code className="text-[#1ED3D4]">DbsNativeBridge</code>, blokir pemanggilan <code className="text-[#F0C985]">/auth/refresh</code> langsung dari JS, redaksi token rekursif, batas file export 10 MB, dan zero-cleartext pada build rilis.
                    </span>
                  </li>
                </ul>
                <ul className="space-y-1.5">
                  <li className="flex gap-2">
                    <CheckCircle2 className="h-3.5 w-3.5 text-[#16C784] shrink-0 mt-0.5" />
                    <span>
                      <strong className="text-[#EEF3F9]">Database &amp; Performa</strong>: Migrasi Alembic <code className="text-[#1ED3D4]">0008</code> dengan 9 composite index baru, eliminasi query N+1 di Strategies, serta perbaikan bug worker stale-heartbeat &amp; pembersihan nonce.
                    </span>
                  </li>
                  <li className="flex gap-2">
                    <CheckCircle2 className="h-3.5 w-3.5 text-[#16C784] shrink-0 mt-0.5" />
                    <span>
                      <strong className="text-[#EEF3F9]">Supply Chain &amp; CI Gate</strong>: Pembaruan dependensi aman (<code className="text-[#1ED3D4]">cryptography&gt;=50.0.1</code>, <code className="text-[#1ED3D4]">pyjwt&gt;=2.15.1</code>, <code className="text-[#1ED3D4]">starlette&gt;=1.11.2</code>), Redis ber-password + memory limit, dan GitHub Actions CI (<code className="text-[#F0C985]">cargo test</code>, <code className="text-[#F0C985]">ruff</code>, <code className="text-[#F0C985]">mypy</code>, <code className="text-[#F0C985]">pytest</code>, <code className="text-[#F0C985]">tsc/vite</code>).
                    </span>
                  </li>
                </ul>
              </div>
            </SurfaceCard>
          </div>

          {/* Version History Timeline */}
          <SurfaceCard padding="lg" className="space-y-3">
            <SectionHeader
              icon={<History className="h-4 w-4 text-[#F0C985]" />}
              title="Riwayat Rilis DBS TRADE"
              subtitle="Evolusi inkremental dengan kompatibilitas penuh antar versi."
            />
            <div className="divide-y divide-[rgba(148,176,212,0.08)] text-xs">
              {[
                {
                  ver: 'v2.2.0',
                  date: '2026-12-29',
                  tag: 'CURRENT',
                  desc: 'Hybrid Native Rust Quant Core (36x faster + P3 FFI hardening), full P0–P2 security & bug remediation, real Risk Engine UTC metrics, MT5 EA v2.0.5 (Manual Close Sync + Auto BE/Trailing + USDcent margin), Alembic 0008 indexes, Web/Android hardening & CI gate.',
                },
                {
                  ver: 'v2.1.0',
                  date: '2026-12-29',
                  tag: 'DUAL-AI',
                  desc: 'Dual-AI Institutional Trading Intelligence (AI 1 Primary Analyst + AI 2 Independent Blind & Adversarial Validator), 3 execution modes (ANALYSIS_ONLY / MANUAL_APPROVAL / AUTOMATIC), log deletion & report analytics reset.',
                },
                {
                  ver: 'v2.0.5',
                  date: '2026-12-28',
                  tag: 'UI/UX',
                  desc: 'Complete Institutional Premium Dark-Gold UI/UX Redesign across all 13 pages, SplashScreen PRO, and responsive Android Hybrid WebView.',
                },
                {
                  ver: 'v2.0.4',
                  date: '2026-12-28',
                  tag: 'AUTO-PROTECTION',
                  desc: 'Master AI ON/OFF toggle, 3-Mode AI (Standard, Full AI, Hybrid Option A), Auto Break-Even & Trailing Stop MT5 EA sync, and automatic trade history deal sync.',
                },
                {
                  ver: 'v2.0.3',
                  date: '2026-12-27',
                  tag: 'RISK & STRATEGY',
                  desc: 'Five-Mode Risk Control (PROTECTED, BALANCED, AGGRESSIVE, CUSTOM, OFF) & Complete Strategy Builder CRUD with active cycle protection.',
                },
                {
                  ver: 'v2.0.0 – v2.0.2',
                  date: '2026-12-27',
                  tag: 'FOUNDATION',
                  desc: 'FULL AI Analysis Mode, Opt-In Market Execution (BUY_NOW/SELL_NOW), 19 security controls (v2.0.1), and Institutional Control Center PRO (Web + Android Hybrid).',
                },
              ].map((item) => (
                <div key={item.ver} className="py-2.5 flex flex-col sm:flex-row sm:items-start gap-2 sm:gap-4">
                  <div className="flex items-center gap-2 sm:w-44 shrink-0">
                    <span className="font-mono-num font-bold text-[#F0C985]">{item.ver}</span>
                    <StatusPill tone={item.tag === 'CURRENT' ? 'gold' : 'neutral'}>{item.tag}</StatusPill>
                  </div>
                  <div className="flex-1 min-w-0">
                    <p className="text-[#CBD6E6] leading-relaxed">{item.desc}</p>
                    <p className="text-[10.5px] font-mono-num text-[#64768E] mt-0.5">{item.date}</p>
                  </div>
                </div>
              ))}
            </div>
          </SurfaceCard>
        </div>
      )}

      <ConfirmModal
        open={Boolean(revokeTarget)}
        onClose={() => setRevokeTarget(null)}
        title="Cabut Sesi Perangkat?"
        icon={<Trash2 className="h-5 w-5" />}
        tone="danger"
        confirmLabel="Cabut Perangkat"
        loading={revoking}
        onConfirm={handleConfirmRevoke}
      >
        <p>
          Perangkat <strong className="text-[#EEF3F9]">{String(revokeTarget?.device_name || '')}</strong> akan langsung logout dan refresh token-nya dibatalkan di backend.
        </p>
      </ConfirmModal>
    </div>
  );
};
