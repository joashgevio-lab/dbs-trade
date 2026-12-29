import React, { useState } from 'react';
import { Bell, Check, Trash2 } from 'lucide-react';
import { dbsApi } from '../api/client';
import type { NotificationItem } from '../types/api';
import {
  Button,
  ConfirmModal,
  EmptyState,
  HeroBanner,
  SegmentedTabs,
  SeverityBadge,
} from '../components/ui';

export const NotificationsPage: React.FC<{
  notifications: NotificationItem[];
  onGlobalRefresh: () => void;
  onNotify?: (msg: string, isError?: boolean) => void;
}> = ({ notifications, onGlobalRefresh, onNotify }) => {
  const [filter, setFilter] = useState<'ALL' | 'UNREAD' | 'CRITICAL'>('ALL');
  const [busyId, setBusyId] = useState<string | null>(null);
  const [confirmClearAll, setConfirmClearAll] = useState(false);

  const unreadCount = notifications.filter((n) => !n.is_read).length;
  const criticalCount = notifications.filter(
    (n) => n.severity === 'CRITICAL' || n.severity === 'ERROR'
  ).length;

  const shown = notifications.filter((n) => {
    if (filter === 'UNREAD') return !n.is_read;
    if (filter === 'CRITICAL') return n.severity === 'CRITICAL' || n.severity === 'ERROR';
    return true;
  });

  const handleMarkAll = async () => {
    if (busyId) return;
    setBusyId('__all__');
    try {
      await dbsApi.markAllNotificationsRead();
      onNotify?.('Seluruh notifikasi ditandai sudah dibaca.');
      onGlobalRefresh();
    } catch (err) {
      onNotify?.((err as Error).message || 'Gagal menandai notifikasi.', true);
    } finally {
      setBusyId(null);
    }
  };

  const handleMarkOne = async (id: string) => {
    if (busyId) return;
    setBusyId(id);
    try {
      await dbsApi.markNotificationRead(id);
      onGlobalRefresh();
    } catch (err) {
      onNotify?.((err as Error).message || 'Gagal menandai notifikasi.', true);
    } finally {
      setBusyId(null);
    }
  };

  const handleDeleteOne = async (id: string) => {
    if (busyId) return;
    setBusyId(id);
    try {
      await dbsApi.deleteNotification(id);
      onNotify?.('Notifikasi berhasil dihapus.');
      onGlobalRefresh();
    } catch (err) {
      onNotify?.((err as Error).message || 'Gagal menghapus notifikasi.', true);
    } finally {
      setBusyId(null);
    }
  };

  const handleClearAll = async () => {
    if (busyId) return;
    setBusyId('__clear__');
    try {
      const res = await dbsApi.clearAllNotifications();
      setConfirmClearAll(false);
      onNotify?.(`${res.deleted} notifikasi berhasil dihapus.`);
      onGlobalRefresh();
    } catch (err) {
      onNotify?.((err as Error).message || 'Gagal menghapus semua notifikasi.', true);
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="space-y-4">
      <HeroBanner
        icon={<Bell className="h-5 w-5" />}
        title="Notifications & System Alerts"
        subtitle="Alert kritis MT5, VPS, AI Center, Risk Guard, dan Rekonsiliasi fail-closed."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {unreadCount > 0 && (
              <Button
                variant="success"
                size="sm"
                loading={busyId === '__all__'}
                disabled={Boolean(busyId)}
                icon={<Check className="h-3.5 w-3.5" />}
                onClick={() => void handleMarkAll()}
              >
                Tandai Semua Dibaca ({unreadCount})
              </Button>
            )}
            {notifications.length > 0 && (
              <Button
                variant="danger"
                size="sm"
                disabled={Boolean(busyId)}
                icon={<Trash2 className="h-3.5 w-3.5" />}
                onClick={() => setConfirmClearAll(true)}
              >
                Hapus Semua
              </Button>
            )}
            <SegmentedTabs
              size="sm"
              activeId={filter}
              onChange={setFilter}
              items={[
                { id: 'ALL', label: 'Semua', badge: notifications.length },
                { id: 'UNREAD', label: 'Belum Dibaca', badge: unreadCount },
                { id: 'CRITICAL', label: 'Kritis', badge: criticalCount },
              ]}
            />
          </div>
        }
      />

      <div className="space-y-2.5">
        {shown.length === 0 ? (
          <EmptyState
            title="Tidak ada notifikasi pada filter ini"
            description="Semua alert sistem, MT5, dan AI akan muncul secara real-time di sini."
          />
        ) : (
          shown.map((n) => (
            <div
              key={n.id}
              className={`rounded-xl border p-4 flex flex-wrap items-center justify-between gap-3 transition ${
                n.severity === 'CRITICAL' || n.severity === 'ERROR'
                  ? 'border-[#F0525A]/55 bg-[#F0525A]/10'
                  : n.severity === 'WARNING'
                    ? 'border-[#F0B949]/45 bg-[#F0B949]/10'
                    : 'dbs-surface'
              } ${n.is_read ? 'opacity-75' : ''}`}
            >
              <div className="space-y-1 min-w-0 flex-1">
                <div className="flex items-center gap-2 flex-wrap text-xs">
                  <SeverityBadge severity={n.severity} />
                  <span className="font-display font-bold text-[#EEF3F9]">{n.title}</span>
                  <span className="text-[11px] text-[#92A4BC] font-mono-num">
                    {n.created_at.replace('T', ' ').slice(0, 19)} UTC
                  </span>
                </div>
                <p className="text-xs text-[#92A4BC] leading-relaxed">{n.message}</p>
              </div>
              <div className="flex items-center gap-1.5">
                {!n.is_read && (
                  <Button
                    variant="secondary"
                    size="xs"
                    loading={busyId === n.id}
                    disabled={Boolean(busyId)}
                    icon={<Check className="h-3.5 w-3.5 text-[#1ED3D4]" />}
                    onClick={() => void handleMarkOne(n.id)}
                  >
                    Tandai Dibaca
                  </Button>
                )}
                <button
                  type="button"
                  disabled={Boolean(busyId)}
                  onClick={() => void handleDeleteOne(n.id)}
                  aria-label={`Hapus notifikasi ${n.title}`}
                  className="rounded-lg p-1.5 text-[#92A4BC] hover:bg-[#F0525A]/15 hover:text-[#F0525A] transition cursor-pointer disabled:opacity-40"
                >
                  <Trash2 className="h-4 w-4" />
                </button>
              </div>
            </div>
          ))
        )}
      </div>

      <ConfirmModal
        open={confirmClearAll}
        onClose={() => setConfirmClearAll(false)}
        title="Hapus Semua Notifikasi?"
        icon={<Trash2 className="h-5 w-5" />}
        tone="danger"
        confirmLabel="Hapus Semua"
        loading={busyId === '__clear__'}
        onConfirm={handleClearAll}
      >
        <p>
          Seluruh <strong className="text-[#EEF3F9]">{notifications.length} notifikasi</strong> pada akun ini akan
          dihapus permanen dari daftar.
        </p>
        <p>Audit log keamanan sistem dan status posisi/order MT5 tidak terpengaruh.</p>
      </ConfirmModal>
    </div>
  );
};
