import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  Check,
  Copy,
  Cpu,
  KeyRound,
  Lock,
  PowerOff,
  RefreshCw,
  Server,
} from 'lucide-react';
import { dbsApi } from '../api/client';
import type { MT5StatusResponse, TradeCycleRecord } from '../types/api';
import {
  Button,
  ConfirmModal,
  EmptyState,
  HeroBanner,
  MetricTile,
  PageSkeleton,
  SectionHeader,
  StatusPill,
  SurfaceCard,
} from '../components/ui';

export const VpsMonitorPage: React.FC<{
  onGlobalRefresh: () => void;
  onNotify: (m: string, err?: boolean) => void;
}> = ({ onGlobalRefresh, onNotify }) => {
  const [loading, setLoading] = useState(true);
  const [status, setStatus] = useState<MT5StatusResponse | null>(null);
  const [cycles, setCycles] = useState<TradeCycleRecord[]>([]);
  const [newCreds, setNewCreds] = useState<{
    ea_client_id: string;
    ea_client_secret_once: string;
  } | null>(null);
  const [copiedField, setCopiedField] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [confirmRotate, setConfirmRotate] = useState(false);
  const [confirmDisconnect, setConfirmDisconnect] = useState(false);

  const load = async () => {
    try {
      const [s, c] = await Promise.all([dbsApi.mt5Status(), dbsApi.tradeCycles()]);
      setStatus(s);
      setCycles(c);
    } catch (err) {
      onNotify((err as Error).message, true);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const handleCopy = async (key: string, val: string) => {
    try {
      await navigator.clipboard.writeText(val);
      setCopiedField(key);
      window.setTimeout(() => setCopiedField((cur) => (cur === key ? null : cur)), 2000);
      onNotify(`${key} disalin ke clipboard.`);
    } catch {
      onNotify('Gagal menyalin otomatis. Silakan blok dan salin secara manual.', true);
    }
  };

  const handleRotateEaCreds = async () => {
    if (busy) return;
    setBusy(true);
    try {
      const res = await dbsApi.mt5Connect();
      setNewCreds({
        ea_client_id: res.ea_client_id,
        ea_client_secret_once: res.ea_client_secret_once,
      });
      setConfirmRotate(false);
      onNotify('Kredensial EA baru dibuat. Salin ke input DBS_TRADE.mq5 sekarang (hanya tampil 1 kali).');
      await load();
      onGlobalRefresh();
    } catch (err) {
      onNotify((err as Error).message, true);
    } finally {
      setBusy(false);
    }
  };

  const handleDisconnectMt5 = async () => {
    if (busy) return;
    setBusy(true);
    try {
      await dbsApi.mt5Disconnect();
      setConfirmDisconnect(false);
      onNotify('Koneksi MT5 EA diputuskan di backend.');
      await load();
      onGlobalRefresh();
    } catch (err) {
      onNotify((err as Error).message, true);
    } finally {
      setBusy(false);
    }
  };

  const handleResolveErrorLock = async (cycleId: string) => {
    if (busy) return;
    setBusy(true);
    try {
      await dbsApi.resolveErrorLock(cycleId);
      onNotify('ERROR_LOCKED berhasil diselesaikan setelah rekonsiliasi MT5 terverifikasi OK.');
      onGlobalRefresh();
      await load();
    } catch (err) {
      onNotify((err as Error).message, true);
    } finally {
      setBusy(false);
    }
  };

  if (loading && !status) {
    return <PageSkeleton cards={4} />;
  }

  const errorCycles = cycles.filter((c) => c.state === 'ERROR_LOCKED');
  const isOnline = status?.connection_status === 'ONLINE';

  return (
    <div className="space-y-4">
      <HeroBanner
        icon={<Server className="h-5 w-5" />}
        title="VPS / MT5 / EA Monitor"
        subtitle="Pemantauan heartbeat real-time, spesifikasi simbol broker MT5, rotasi HMAC secret EA, dan status rekonsiliasi fail-closed."
        actions={
          <>
            <Button
              variant="secondary"
              size="sm"
              icon={<RefreshCw className="h-3.5 w-3.5" />}
              onClick={() => void load()}
            >
              Refresh
            </Button>
            <Button
              variant="gold"
              size="sm"
              disabled={busy}
              icon={<KeyRound className="h-3.5 w-3.5" />}
              onClick={() => setConfirmRotate(true)}
            >
              Rotate EA Secret
            </Button>
            {isOnline && (
              <Button
                variant="danger"
                size="sm"
                disabled={busy}
                icon={<PowerOff className="h-3.5 w-3.5" />}
                onClick={() => setConfirmDisconnect(true)}
              >
                Disconnect
              </Button>
            )}
          </>
        }
      />

      {/* Top 3 Health Tiles */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <MetricTile
          icon={<Cpu className="h-4 w-4 text-[#1ED3D4]" />}
          label="MT5 Terminal & EA"
          value={status?.connection_status || 'DISCONNECTED'}
          tone={isOnline ? 'positive' : 'negative'}
          sublabel={`EA Build: ${status?.ea_version || '—'} • Trade Allowed: ${status?.mt5_trade_allowed ? 'YES' : 'NO'}`}
        />
        <MetricTile
          icon={<Server className="h-4 w-4 text-[#D8B268]" />}
          label="VPS Server"
          value={status?.vps?.hostname || '—'}
          tone={isOnline ? 'gold' : 'default'}
          sublabel={
            status?.vps?.ping_ms != null ? `Latency: ${status.vps.ping_ms.toFixed(1)} ms` : 'Menunggu heartbeat'
          }
        />
        <MetricTile
          icon={<Lock className="h-4 w-4 text-[#16C784]" />}
          label="Reconciliation"
          value={status?.reconciliation_status || 'UNKNOWN'}
          tone={status?.reconciliation_status === 'OK' ? 'positive' : 'warning'}
          sublabel={
            status?.last_reconciliation_utc
              ? `Sync: ${status.last_reconciliation_utc.replace('T', ' ').slice(11, 19)} UTC`
              : 'Belum ada rekonsiliasi'
          }
        />
      </div>

      {/* One-time Rotated EA Credentials Box with 1-Click Copy */}
      {newCreds && (
        <SurfaceCard variant="gold" padding="md" className="space-y-3 text-xs">
          <div className="flex items-center justify-between gap-2">
            <p className="font-display font-bold text-[#F0C985]">
              Kredensial EA Baru (Tampil 1 Kali Saja — Tempel ke Input DBS_TRADE.mq5)
            </p>
            <Button variant="ghost" size="xs" onClick={() => setNewCreds(null)}>
              Tutup
            </Button>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5 font-mono-num">
            <div className="dbs-surface-inset p-2.5 flex items-center justify-between gap-2">
              <div className="min-w-0">
                <span className="text-[10px] text-[#64768E] block">InpClientId</span>
                <span className="text-[#EEF3F9] break-all">{newCreds.ea_client_id}</span>
              </div>
              <Button
                variant="secondary"
                size="xs"
                icon={copiedField === 'InpClientId' ? <Check className="h-3 w-3 text-[#16C784]" /> : <Copy className="h-3 w-3" />}
                onClick={() => void handleCopy('InpClientId', newCreds.ea_client_id)}
              >
                Copy
              </Button>
            </div>
            <div className="dbs-surface-inset p-2.5 flex items-center justify-between gap-2">
              <div className="min-w-0">
                <span className="text-[10px] text-[#64768E] block">InpClientSecret</span>
                <span className="text-[#1ED3D4] break-all">{newCreds.ea_client_secret_once}</span>
              </div>
              <Button
                variant="secondary"
                size="xs"
                icon={copiedField === 'InpClientSecret' ? <Check className="h-3 w-3 text-[#16C784]" /> : <Copy className="h-3 w-3" />}
                onClick={() => void handleCopy('InpClientSecret', newCreds.ea_client_secret_once)}
              >
                Copy
              </Button>
            </div>
          </div>
        </SurfaceCard>
      )}

      {/* Fail-Closed ERROR_LOCKED Recovery Cards */}
      {errorCycles.map((cyc) => (
        <div
          key={cyc.id}
          className="rounded-xl border border-[#F0525A]/70 bg-[#F0525A]/12 p-4 flex flex-wrap items-center justify-between gap-3 text-xs"
        >
          <div className="flex items-start gap-2.5">
            <AlertTriangle className="h-5 w-5 text-[#F0525A] shrink-0 mt-0.5" />
            <div>
              <p className="font-display font-extrabold text-[#F0525A]">
                FAIL-CLOSED ERROR_LOCKED — {cyc.setup_id}
              </p>
              <p className="text-[#EEF3F9] mt-0.5">{cyc.error_message || 'Status broker tidak pasti.'}</p>
            </div>
          </div>
          <Button
            variant="danger"
            size="sm"
            loading={busy}
            onClick={() => void handleResolveErrorLock(cyc.id)}
          >
            Resolve ERROR_LOCKED
          </Button>
        </div>
      ))}

      {/* Telemetry Details & Broker Specs */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 text-xs font-mono-num">
        <SurfaceCard padding="lg" className="space-y-2">
          <SectionHeader title="Detail Koneksi MT5 & VPS" />
          {[
            ['Connection Status', status?.connection_status || 'DISCONNECTED'],
            ['Reconciliation Status', status?.reconciliation_status || 'UNKNOWN'],
            ['MT5 Trade Allowed', status?.mt5_trade_allowed ? 'YES' : 'NO'],
            ['EA Client ID', status?.ea_client_id || '—'],
            ['EA Version', status?.ea_version || '—'],
            ['VPS Hostname', status?.vps?.hostname || '—'],
            ['VPS Ping', status?.vps?.ping_ms != null ? `${status.vps.ping_ms.toFixed(1)} ms` : '—'],
            ['Last Heartbeat (UTC)', status?.last_heartbeat_utc?.replace('T', ' ').slice(0, 19) || 'Belum ada'],
            [
              'Last Reconciliation (UTC)',
              status?.last_reconciliation_utc?.replace('T', ' ').slice(0, 19) || 'Belum ada',
            ],
          ].map(([k, v]) => (
            <div key={k} className="flex justify-between gap-2 py-1.5 border-b border-[rgba(148,176,212,0.08)]">
              <span className="text-[#92A4BC] font-sans">{k}</span>
              <span className="font-semibold text-[#EEF3F9] text-right truncate">{v}</span>
            </div>
          ))}
        </SurfaceCard>

        <SurfaceCard padding="lg" className="space-y-2">
          <SectionHeader title="Spesifikasi Simbol Aktual dari Broker MT5" />
          {!status?.symbol_specs ? (
            <EmptyState
              compact
              title="Spesifikasi simbol broker belum diterima"
              description="Pasang DBS_TRADE.mq5 di MT5 VPS agar spesifikasi simbol aktual tersinkronisasi."
            />
          ) : (
            Object.entries(status.symbol_specs).map(([k, v]) => (
              <div key={k} className="flex justify-between gap-2 py-1.5 border-b border-[rgba(148,176,212,0.08)]">
                <span className="text-[#92A4BC]">{k}</span>
                <span className="font-semibold text-[#F0C985]">{String(v)}</span>
              </div>
            ))
          )}
        </SurfaceCard>
      </div>

      {/* Trade Cycle & Lock History */}
      <SurfaceCard padding="lg" className="space-y-3">
        <SectionHeader
          icon={<Lock className="h-4 w-4" />}
          title={`Trade Cycle & Lock History (${cycles.length})`}
        />
        {cycles.length === 0 ? (
          <EmptyState compact title="Belum ada siklus trading tercatat" />
        ) : (
          <>
            <div className="hidden md:block overflow-x-auto">
              <table className="w-full text-left text-xs font-mono-num">
                <thead className="text-[11px] text-[#64768E] border-b border-[rgba(148,176,212,0.12)]">
                  <tr>
                    <th className="py-2 pr-3">Setup ID</th>
                    <th className="py-2 pr-3">Mode</th>
                    <th className="py-2 pr-3">State</th>
                    <th className="py-2 pr-3">Lock</th>
                    <th className="py-2 pr-3">MT5 Verified</th>
                    <th className="py-2">Locked At (UTC)</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[rgba(148,176,212,0.08)]">
                  {cycles.slice(0, 20).map((c) => (
                    <tr key={c.id} className="hover:bg-[#142238]/50">
                      <td className="py-2 pr-3 text-[#EEF3F9]">{c.setup_id}</td>
                      <td className="py-2 pr-3 text-[#92A4BC]">{c.trading_mode_locked}</td>
                      <td className="py-2 pr-3">
                        <StatusPill
                          tone={
                            c.state === 'CLOSED'
                              ? 'positive'
                              : c.state === 'ERROR_LOCKED' || c.state === 'REJECTED'
                                ? 'negative'
                                : 'teal'
                          }
                        >
                          {c.state}
                        </StatusPill>
                      </td>
                      <td className="py-2 pr-3">{c.is_active_lock ? 'LOCKED' : 'RELEASED'}</td>
                      <td className="py-2 pr-3">{c.broker_verified_closed ? 'YES' : 'NO'}</td>
                      <td className="py-2 text-[#92A4BC]">{c.locked_at.replace('T', ' ').slice(0, 19)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="md:hidden space-y-2 text-xs font-mono-num">
              {cycles.slice(0, 15).map((c) => (
                <div key={c.id} className="dbs-surface-inset p-3 space-y-1">
                  <div className="flex justify-between items-center gap-2">
                    <span className="truncate font-semibold text-[#EEF3F9]">{c.setup_id}</span>
                    <StatusPill tone={c.state === 'ERROR_LOCKED' ? 'negative' : 'teal'}>
                      {c.state}
                    </StatusPill>
                  </div>
                  <p className="text-[11px] text-[#92A4BC]">
                    {c.trading_mode_locked} • {c.is_active_lock ? 'LOCKED' : 'RELEASED'} •{' '}
                    {c.locked_at.replace('T', ' ').slice(5, 16)}
                  </p>
                </div>
              ))}
            </div>
          </>
        )}
      </SurfaceCard>

      {/* Confirm Rotate EA Secret Modal */}
      <ConfirmModal
        open={confirmRotate}
        onClose={() => setConfirmRotate(false)}
        title="Generate / Rotate EA Secret?"
        icon={<KeyRound className="h-5 w-5" />}
        tone="warning"
        confirmLabel="Buat Secret Baru"
        loading={busy}
        onConfirm={handleRotateEaCreds}
      >
        <p>
          Membuat EA Client ID &amp; HMAC Secret baru akan <strong>memutuskan EA yang memakai secret lama</strong> sampai Anda memperbarui input <code>InpClientId</code> &amp; <code>InpClientSecret</code> di MT5 VPS.
        </p>
      </ConfirmModal>

      {/* Confirm Disconnect MT5 Modal */}
      <ConfirmModal
        open={confirmDisconnect}
        onClose={() => setConfirmDisconnect(false)}
        title="Putuskan Koneksi MT5 EA?"
        icon={<PowerOff className="h-5 w-5" />}
        tone="danger"
        confirmLabel="Putuskan MT5"
        loading={busy}
        onConfirm={handleDisconnectMt5}
      >
        <p>
          Kredensial EA aktif akan dinonaktifkan di backend sehingga EA di VPS tidak dapat melakukan polling command baru sampai Anda menghubungkan ulang.
        </p>
      </ConfirmModal>
    </div>
  );
};
