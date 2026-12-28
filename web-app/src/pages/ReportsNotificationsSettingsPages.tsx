import React, { useEffect, useState } from 'react';
import { BarChart3, Bell, Check, Download, Printer, Settings as SettingsIcon, Trash2 } from 'lucide-react';
import { dbsApi, downloadTextFile, getApiBaseUrl, setApiBaseUrl } from '../api/client';
import type { NotificationItem, ReportsAnalyticsResponse, UserProfile } from '../types/api';

export const ReportsPage: React.FC<{ onNotify: (m: string, err?: boolean) => void }> = ({
  onNotify,
}) => {
  const [days, setDays] = useState(30);
  const [report, setReport] = useState<ReportsAnalyticsResponse | null>(null);

  useEffect(() => {
    dbsApi.reportsAnalytics(days).then(setReport).catch((e) => onNotify((e as Error).message, true));
  }, [days, onNotify]);

  const exportSummaryCsv = () => {
    if (!report) return;
    const rows = [
      ['Date', 'Trades', 'NetProfitUSD'].join(','),
      ...report.daily_breakdown.map((r) => `${r.date},${r.trades},${r.net_profit}`),
    ];
    downloadTextFile(`dbs-trade-report-${days}d.csv`, 'text/csv', rows.join('\n'));
    onNotify(`Laporan ${days} hari berhasil diekspor ke CSV.`);
  };

  return (
    <div className="space-y-4">
      <div className="dbs-card-gold p-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-lg font-extrabold text-[#F0F4F8] flex items-center gap-2">
            <BarChart3 className="h-5 w-5 text-[#D6AE63]" /> Reports & Institutional Analytics
          </h1>
          <p className="text-xs text-[#8998AC]">
            Analitik riil dari deal MT5 (terpisah penuh dari simulasi backtesting).
          </p>
        </div>
        <div className="flex items-center gap-2 flex-wrap">
          {[7, 30, 90, 365].map((d) => (
            <button
              key={d}
              type="button"
              onClick={() => setDays(d)}
              className={`rounded-lg px-3 py-1.5 text-xs font-bold border ${
                days === d
                  ? 'border-[#D6AE63] bg-[#D6AE63]/20 text-[#D6AE63]'
                  : 'border-[rgba(145,170,200,0.16)] bg-[#0B1422] text-[#8998AC]'
              }`}
            >
              {d}d
            </button>
          ))}
          <button
            type="button"
            onClick={exportSummaryCsv}
            className="inline-flex items-center gap-1 rounded-lg border border-[#19C7C8]/45 bg-[#19C7C8]/15 px-3 py-1.5 text-xs font-bold text-[#19C7C8]"
          >
            <Download className="h-3.5 w-3.5" /> CSV
          </button>
          <button
            type="button"
            onClick={() => window.print()}
            className="inline-flex items-center gap-1 rounded-lg border border-[rgba(145,170,200,0.2)] bg-[#0B1422] px-3 py-1.5 text-xs text-[#F0F4F8]"
          >
            <Printer className="h-3.5 w-3.5" /> Print / PDF
          </button>
        </div>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 tabular-nums text-xs">
        {[
          ['Total Trades', String(report?.total_trades ?? 0), 'text-[#F0F4F8]'],
          ['Win Rate', report && report.total_trades > 0 ? `${report.win_rate_pct.toFixed(2)}%` : '—', 'text-[#19C7C8]'],
          ['Net Profit', `$${(report?.net_profit ?? 0).toFixed(2)}`, (report?.net_profit ?? 0) >= 0 ? 'text-[#16C784]' : 'text-[#EA5B62]'],
          ['Profit Factor', report && report.total_trades > 0 ? report.profit_factor.toFixed(2) : '—', 'text-[#D6AE63]'],
          ['Gross Profit', `$${(report?.gross_profit ?? 0).toFixed(2)}`, 'text-[#16C784]'],
          ['Gross Loss', `$${(report?.gross_loss ?? 0).toFixed(2)}`, 'text-[#EA5B62]'],
          ['Avg Win / Loss', `$${(report?.average_win ?? 0).toFixed(2)} / $${(report?.average_loss ?? 0).toFixed(2)}`, 'text-[#F0F4F8]'],
          ['Max Drawdown', `${(report?.max_drawdown_pct ?? 0).toFixed(2)}%`, 'text-[#EA5B62]'],
        ].map(([k, v, cls]) => (
          <div key={k} className="dbs-card p-4">
            <p className="text-[#8998AC]">{k}</p>
            <p className={`font-display text-lg font-extrabold mt-1 ${cls}`}>{v}</p>
          </div>
        ))}
      </div>

      <div className="dbs-card p-5 space-y-3">
        <h2 className="font-display text-sm font-bold text-[#F0F4F8]">Daily Performance Breakdown</h2>
        {!report || report.daily_breakdown.length === 0 ? (
          <p className="text-xs text-[#8998AC] py-6 text-center">
            Belum ada deal tertutup dalam periode {days} hari terakhir.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs tabular-nums">
              <thead className="text-[#8998AC] border-b border-[rgba(145,170,200,0.14)]">
                <tr>
                  <th className="py-2 pr-4">Date (UTC)</th>
                  <th className="py-2 pr-4">Trades</th>
                  <th className="py-2">Net Profit</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[rgba(145,170,200,0.08)]">
                {report.daily_breakdown.map((row) => (
                  <tr key={row.date}>
                    <td className="py-2 pr-4">{row.date}</td>
                    <td className="py-2 pr-4">{row.trades}</td>
                    <td className={`py-2 font-bold ${row.net_profit >= 0 ? 'text-[#16C784]' : 'text-[#EA5B62]'}`}>
                      {row.net_profit >= 0 ? '+' : ''}${row.net_profit.toFixed(2)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
};

export const NotificationsPage: React.FC<{
  notifications: NotificationItem[];
  onGlobalRefresh: () => void;
}> = ({ notifications, onGlobalRefresh }) => {
  const [filter, setFilter] = useState<'ALL' | 'UNREAD' | 'CRITICAL'>('ALL');
  const shown = notifications.filter((n) => {
    if (filter === 'UNREAD') return !n.is_read;
    if (filter === 'CRITICAL') return n.severity === 'CRITICAL' || n.severity === 'ERROR';
    return true;
  });

  return (
    <div className="space-y-4">
      <div className="dbs-card-gold p-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-lg font-extrabold text-[#F0F4F8] flex items-center gap-2">
            <Bell className="h-5 w-5 text-[#D6AE63]" /> Notifications & System Alerts
          </h1>
          <p className="text-xs text-[#8998AC]">Alert kritis MT5, VPS, AI, Risk Guard, dan Rekonsiliasi.</p>
        </div>
        <div className="flex flex-wrap gap-2">
          {notifications.some((n) => !n.is_read) && (
            <button
              type="button"
              onClick={async () => {
                await dbsApi.markAllNotificationsRead();
                onGlobalRefresh();
              }}
              className="inline-flex items-center gap-1 rounded-lg border border-[#16C784]/45 bg-[#16C784]/15 px-3 py-1.5 text-xs font-bold text-[#16C784]"
            >
              <Check className="h-3.5 w-3.5" /> Tandai Semua Dibaca
            </button>
          )}
          {(['ALL', 'UNREAD', 'CRITICAL'] as const).map((f) => (
            <button
              key={f}
              type="button"
              onClick={() => setFilter(f)}
              className={`rounded-lg px-3 py-1.5 text-xs font-bold border ${
                filter === f
                  ? 'border-[#19C7C8] bg-[#19C7C8]/15 text-[#19C7C8]'
                  : 'border-[rgba(145,170,200,0.16)] bg-[#0B1422] text-[#8998AC]'
              }`}
            >
              {f}
            </button>
          ))}
        </div>
      </div>

      <div className="space-y-2.5">
        {shown.length === 0 ? (
          <div className="dbs-card p-8 text-center text-xs text-[#8998AC]">Tidak ada notifikasi pada filter ini.</div>
        ) : (
          shown.map((n) => (
            <div
              key={n.id}
              className={`rounded-xl border p-4 flex flex-wrap items-center justify-between gap-3 ${
                n.severity === 'CRITICAL' || n.severity === 'ERROR'
                  ? 'border-[#EA5B62]/55 bg-[#EA5B62]/10'
                  : n.severity === 'WARNING'
                    ? 'border-[#E8B85C]/45 bg-[#E8B85C]/10'
                    : 'dbs-card'
              }`}
            >
              <div className="space-y-1">
                <div className="flex items-center gap-2 text-xs">
                  <span className="font-bold text-[#D6AE63]">[{n.severity}]</span>
                  <span className="font-bold text-[#F0F4F8]">{n.title}</span>
                  <span className="text-[11px] text-[#8998AC] tabular-nums">
                    {n.created_at.replace('T', ' ').slice(0, 19)} UTC
                  </span>
                </div>
                <p className="text-xs text-[#8998AC]">{n.message}</p>
              </div>
              {!n.is_read && (
                <button
                  type="button"
                  onClick={async () => {
                    await dbsApi.markNotificationRead(n.id);
                    onGlobalRefresh();
                  }}
                  className="inline-flex items-center gap-1 rounded-lg border border-[#19C7C8]/40 px-3 py-1.5 text-xs font-semibold text-[#19C7C8]"
                >
                  <Check className="h-3.5 w-3.5" /> Tandai Dibaca
                </button>
              )}
            </div>
          ))
        )}
      </div>
    </div>
  );
};

export const SettingsPage: React.FC<{
  user: UserProfile;
  onUserUpdated: (u: UserProfile) => void;
  onNotify: (m: string, err?: boolean) => void;
}> = ({ user, onUserUpdated, onNotify }) => {
  const [fullName, setFullName] = useState(user.full_name);
  const [timezone, setTimezone] = useState(user.timezone);
  const [serverUrl, setServerUrl] = useState(getApiBaseUrl());
  const [devices, setDevices] = useState<Array<Record<string, unknown>>>([]);
  const [auditLogs, setAuditLogs] = useState<Array<Record<string, unknown>>>([]);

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
    try {
      const updated = await dbsApi.updateMe({ full_name: fullName, timezone });
      onUserUpdated(updated);
      onNotify('Profil pengguna diperbarui.');
    } catch (err) {
      onNotify((err as Error).message, true);
    }
  };

  return (
    <div className="space-y-4">
      <div className="dbs-card-gold p-4">
        <h1 className="font-display text-lg font-extrabold text-[#F0F4F8] flex items-center gap-2">
          <SettingsIcon className="h-5 w-5 text-[#D6AE63]" /> Settings, Security & System Info
        </h1>
        <p className="text-xs text-[#8998AC]">Profil akun, sesi perangkat, konfigurasi endpoint API, dan audit log keamanan.</p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 text-xs">
        <form onSubmit={handleSaveProfile} className="dbs-card p-5 space-y-3">
          <h2 className="font-display text-sm font-bold text-[#19C7C8]">Profil Pengguna</h2>
          <div>
            <label className="block text-[#8998AC] mb-1">Email</label>
            <input
              disabled
              value={user.email}
              className="w-full rounded-xl border border-[rgba(145,170,200,0.14)] bg-[#070D17]/60 px-3 py-2 text-[#8998AC]"
            />
          </div>
          <div>
            <label className="block text-[#8998AC] mb-1">Nama Lengkap</label>
            <input
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              className="w-full rounded-xl border border-[rgba(145,170,200,0.2)] bg-[#070D17] px-3 py-2 text-[#F0F4F8]"
            />
          </div>
          <div>
            <label className="block text-[#8998AC] mb-1">Timezone</label>
            <input
              value={timezone}
              onChange={(e) => setTimezone(e.target.value)}
              className="w-full rounded-xl border border-[rgba(145,170,200,0.2)] bg-[#070D17] px-3 py-2 text-[#F0F4F8]"
            />
          </div>
          <button type="submit" className="rounded-xl bg-[#19C7C8] px-4 py-2 font-extrabold text-[#070D17]">
            Simpan Profil
          </button>
        </form>

        <div className="dbs-card p-5 space-y-3">
          <h2 className="font-display text-sm font-bold text-[#D6AE63]">Backend API Endpoint</h2>
          <input
            type="url"
            value={serverUrl}
            onChange={(e) => setServerUrl(e.target.value)}
            className="w-full rounded-xl border border-[rgba(145,170,200,0.2)] bg-[#070D17] px-3 py-2 text-[#F0F4F8]"
          />
          <button
            type="button"
            onClick={() => {
              setApiBaseUrl(serverUrl);
              onNotify('Endpoint API diperbarui.');
            }}
            className="rounded-xl bg-[#D6AE63] px-4 py-2 font-extrabold text-[#070D17]"
          >
            Simpan API URL
          </button>
          <div className="pt-2 border-t border-[rgba(145,170,200,0.12)] space-y-1 text-[#8998AC]">
            <p>Product: <strong className="text-[#F0F4F8]">DBS TRADE Institutional Control Center PRO v2.0.4</strong></p>
            <p>Execution Policy: <strong className="text-[#16C784]">Pending Limit / Opt-In Direct Market (BUY_NOW / SELL_NOW)</strong></p>
            <p>Cycle Protection: <strong className="text-[#19C7C8]">Single Active Trade Cycle Lock (PostgreSQL)</strong></p>
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 text-xs">
        <div className="dbs-card p-5 space-y-2.5">
          <h2 className="font-display text-sm font-bold text-[#F0F4F8]">Active Devices ({devices.length})</h2>
          {devices.map((d) => (
            <div key={String(d.id)} className="flex items-center justify-between py-2 border-b border-[rgba(145,170,200,0.08)]">
              <div>
                <p className="font-semibold text-[#F0F4F8]">{String(d.device_name)} ({String(d.platform)})</p>
                <p className="text-[11px] text-[#8998AC]">Last seen: {String(d.last_seen_at).slice(0, 19)} UTC</p>
              </div>
              <button
                type="button"
                onClick={async () => {
                  await dbsApi.revokeDevice(String(d.id));
                  setDevices((prev) => prev.filter((x) => x.id !== d.id));
                  onNotify('Perangkat & sesi terkait dicabut.');
                }}
                className="text-[#8998AC] hover:text-[#EA5B62]"
              >
                <Trash2 className="h-4 w-4" />
              </button>
            </div>
          ))}
        </div>

        <div className="dbs-card p-5 space-y-2.5">
          <h2 className="font-display text-sm font-bold text-[#F0F4F8]">Recent Security & Trading Audit Logs</h2>
          <div className="max-h-60 overflow-y-auto space-y-1.5">
            {auditLogs.slice(0, 15).map((l) => (
              <div key={String(l.id)} className="rounded-lg bg-[#0B1422] px-3 py-2 flex justify-between gap-2">
                <span className="font-mono text-[11px] text-[#19C7C8]">{String(l.event_type)}</span>
                <span className="text-[11px] text-[#8998AC] tabular-nums">{String(l.created_at).slice(0, 19)}</span>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
};
