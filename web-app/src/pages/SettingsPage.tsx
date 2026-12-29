import React, { useEffect, useState } from 'react';
import { Lock, Server, Settings as SettingsIcon, ShieldCheck, Trash2, User } from 'lucide-react';
import { dbsApi, getApiBaseUrl, setApiBaseUrl } from '../api/client';
import type { UserProfile } from '../types/api';
import {
  Button,
  ConfirmModal,
  EmptyState,
  FieldLabel,
  HeroBanner,
  SectionHeader,
  SegmentedTabs,
  StatusPill,
  SurfaceCard,
  TextInput,
} from '../components/ui';

export const SettingsPage: React.FC<{
  user: UserProfile;
  initialTab?: 'general' | 'security';
  onUserUpdated: (u: UserProfile) => void;
  onNotify: (m: string, err?: boolean) => void;
}> = ({ user, initialTab = 'general', onUserUpdated, onNotify }) => {
  const [tab, setTab] = useState<'general' | 'security'>(initialTab);
  const [fullName, setFullName] = useState(user.full_name);
  const [timezone, setTimezone] = useState(user.timezone);
  const [serverUrl, setServerUrl] = useState(getApiBaseUrl());
  const [devices, setDevices] = useState<Array<Record<string, unknown>>>([]);
  const [auditLogs, setAuditLogs] = useState<Array<Record<string, unknown>>>([]);
  const [savingProfile, setSavingProfile] = useState(false);
  const [revokeTarget, setRevokeTarget] = useState<Record<string, unknown> | null>(null);
  const [revoking, setRevoking] = useState(false);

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
      setApiBaseUrl(serverUrl);
      onNotify('Endpoint API HTTPS diperbarui.');
    } catch (err) {
      onNotify((err as Error).message || 'URL backend tidak valid.', true);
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
                  DBS TRADE Institutional Control Center PRO v2.1.0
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
