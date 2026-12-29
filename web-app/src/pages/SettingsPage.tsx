import React, { useEffect, useState } from 'react';
import { Lock, PlusCircle, Server, Settings as SettingsIcon, ShieldAlert, ShieldCheck, Trash2, User } from 'lucide-react';
import { dbsApi, getApiBaseUrl, setApiBaseUrl } from '../api/client';
import type { DashboardData, UserProfile } from '../types/api';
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
  initialTab?: 'general' | 'security';
  onUserUpdated: (u: UserProfile) => void;
  onGlobalRefresh?: () => void;
  onServerUrlChanged?: () => void;
  onNotify: (m: string, err?: boolean) => void;
}> = ({ user, dashboard = null, initialTab = 'general', onUserUpdated, onGlobalRefresh, onServerUrlChanged, onNotify }) => {
  const [tab, setTab] = useState<'general' | 'security'>(initialTab);
  const [fullName, setFullName] = useState(user.full_name);
  const [timezone, setTimezone] = useState(user.timezone);
  const [serverUrl, setServerUrl] = useState(getApiBaseUrl());
  const [devices, setDevices] = useState<Array<Record<string, unknown>>>([]);
  const [auditLogs, setAuditLogs] = useState<Array<Record<string, unknown>>>([]);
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
    Promise.all([dbsApi.devices(), dbsApi.auditLogs()])
      .then(([d, a]) => {
        setDevices(d);
        setAuditLogs(a);
      })
      .catch(() => {});
  }, []);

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
                  DBS TRADE Institutional Control Center PRO v2.1.1
                </strong>
              </p>
              <p>
                Execution Policy:{' '}
                <strong className="text-[#16C784]">
                  Pending Limit / Opt-In Direct Market (BUY_NOW / SELL_NOW)
                </strong>
              </p>
              <p>
                Cycle Protection:{' '}
                <strong className="text-[#1ED3D4]">Single Active Trade Cycle Lock</strong>
              </p>
            </div>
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
