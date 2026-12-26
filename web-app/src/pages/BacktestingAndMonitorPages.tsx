import React, { useEffect, useState } from 'react';
import { FlaskConical, KeyRound, Lock, RefreshCw, Server, AlertTriangle } from 'lucide-react';
import { dbsApi } from '../api/client';
import type { MT5StatusResponse, TradeCycleRecord } from '../types/api';

export const BacktestingPage: React.FC<{ onNotify: (m: string, err?: boolean) => void }> = ({
  onNotify,
}) => {
  const [strategies, setStrategies] = useState<Array<Record<string, unknown>>>([]);
  const [selectedStrat, setSelectedStrat] = useState('');
  const [mode, setMode] = useState<'SCALPING' | 'INTRADAY' | 'SWING'>('INTRADAY');
  const [timeframe, setTimeframe] = useState('M15');
  const [initialBalance, setInitialBalance] = useState('10000');
  const [lotSize, setLotSize] = useState('0.10');
  const [result, setResult] = useState<Record<string, unknown> | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    dbsApi
      .strategies()
      .then((list) => {
        setStrategies(list);
        if (list.length > 0) setSelectedStrat(String(list[0].id));
      })
      .catch((e) => onNotify((e as Error).message, true));
  }, [onNotify]);

  const handleRunUsingMt5History = async () => {
    if (!selectedStrat) {
      onNotify('Buat minimal 1 strategi di menu Strategies terlebih dahulu.', true);
      return;
    }
    setBusy(true);
    try {
      const md = await dbsApi.candles('XAUUSD', timeframe, 200);
      if (md.candles.length < 25) {
        onNotify(
          `Data historis ${timeframe} di database baru ${md.candles.length} candle (butuh minimal 25 candle closed dari MT5 EA).`,
          true
        );
        return;
      }
      const res = await dbsApi.runBacktest(selectedStrat, {
        mode,
        initial_balance: Number(initialBalance) || 10000,
        lot_size: Number(lotSize) || 0.1,
        candles: md.candles.map((c) => ({
          time_utc: c.time_utc,
          open: c.open,
          high: c.high,
          low: c.low,
          close: c.close,
          tick_volume: c.tick_volume,
          spread_points: md.current_spread_points ?? 20,
          is_closed: true,
        })),
      });
      setResult(res);
      onNotify('Simulasi backtest selesai dijalankan menggunakan data candle historis MT5 aktual.');
    } catch (err) {
      onNotify((err as Error).message, true);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="dbs-card-gold p-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-lg font-extrabold text-[#F0F4F8] flex items-center gap-2">
            <FlaskConical className="h-5 w-5 text-[#19C7C8]" /> Backtesting Center (Walk-Forward Zero Lookahead)
          </h1>
          <p className="text-xs text-[#8998AC]">
            Seluruh hasil di halaman ini adalah SIMULASI dan dipisahkan penuh dari performa trading riil MT5.
          </p>
        </div>
        <span className="rounded-lg border border-[#E8B85C]/45 bg-[#E8B85C]/15 px-3 py-1 text-xs font-bold text-[#E8B85C]">
          SIMULATED ENVIRONMENT ONLY
        </span>
      </div>

      <div className="dbs-card p-5 space-y-4 text-xs">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
          <div>
            <label className="block text-[#8998AC] mb-1">Strategi</label>
            <select
              value={selectedStrat}
              onChange={(e) => setSelectedStrat(e.target.value)}
              className="w-full rounded-xl border border-[rgba(145,170,200,0.2)] bg-[#070D17] px-3 py-2 text-[#F0F4F8]"
            >
              {strategies.length === 0 && <option value="">Belum ada strategi</option>}
              {strategies.map((s) => (
                <option key={String(s.id)} value={String(s.id)}>
                  {String(s.name)}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-[#8998AC] mb-1">Mode</label>
            <select
              value={mode}
              onChange={(e) => setMode(e.target.value as 'SCALPING' | 'INTRADAY' | 'SWING')}
              className="w-full rounded-xl border border-[rgba(145,170,200,0.2)] bg-[#070D17] px-3 py-2 text-[#F0F4F8]"
            >
              <option value="SCALPING">SCALPING</option>
              <option value="INTRADAY">INTRADAY</option>
              <option value="SWING">SWING</option>
            </select>
          </div>
          <div>
            <label className="block text-[#8998AC] mb-1">Timeframe Historis</label>
            <select
              value={timeframe}
              onChange={(e) => setTimeframe(e.target.value)}
              className="w-full rounded-xl border border-[rgba(145,170,200,0.2)] bg-[#070D17] px-3 py-2 text-[#F0F4F8]"
            >
              {['M5', 'M15', 'H1', 'H4'].map((t) => (
                <option key={t} value={t}>
                  {t}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-[#8998AC] mb-1">Starting Balance ($)</label>
            <input
              type="number"
              value={initialBalance}
              onChange={(e) => setInitialBalance(e.target.value)}
              className="w-full rounded-xl border border-[rgba(145,170,200,0.2)] bg-[#070D17] px-3 py-2 text-[#F0F4F8] tabular-nums"
            />
          </div>
          <div>
            <label className="block text-[#8998AC] mb-1">Fixed Lot</label>
            <input
              type="number"
              step="0.01"
              value={lotSize}
              onChange={(e) => setLotSize(e.target.value)}
              className="w-full rounded-xl border border-[rgba(145,170,200,0.2)] bg-[#070D17] px-3 py-2 text-[#F0F4F8] tabular-nums"
            />
          </div>
        </div>

        <button
          type="button"
          disabled={busy}
          onClick={handleRunUsingMt5History}
          className="rounded-xl bg-[#19C7C8] px-5 py-2.5 font-extrabold text-[#070D17] hover:bg-[#19C7C8]/90 disabled:opacity-50"
        >
          {busy ? 'Menjalankan Simulasi...' : 'Jalankan Backtest (Data Historis MT5 Tersimpan)'}
        </button>
      </div>

      {result && (
        <div className="dbs-card p-5 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="font-display text-sm font-bold text-[#D6AE63]">
              Hasil Simulasi Backtest — {String(result.mode)} ({String(result.symbol)})
            </h2>
            <span className="text-[11px] text-[#E8B85C] font-semibold">SIMULATED RESULT</span>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 tabular-nums text-xs">
            {[
              ['Net Profit', `$${Number(result.net_profit ?? 0).toFixed(2)}`],
              ['Total Trades', String(result.total_trades ?? 0)],
              ['Win Rate', `${Number(result.win_rate_pct ?? 0).toFixed(2)}%`],
              ['Profit Factor', String(result.profit_factor ?? 0)],
              ['Max Drawdown', `${Number(result.max_drawdown_pct ?? 0).toFixed(2)}%`],
              ['Expectancy', `$${Number(result.expectancy ?? 0).toFixed(2)}`],
              ['Average R', `${String(result.average_r ?? 0)}R`],
              ['Pending Expired', String(result.pending_expired_count ?? 0)],
            ].map(([k, v]) => (
              <div key={k} className="rounded-xl border border-[rgba(145,170,200,0.12)] bg-[#0B1422] p-3">
                <p className="text-[#8998AC]">{k}</p>
                <p className="font-display text-base font-extrabold text-[#F0F4F8] mt-0.5">{v}</p>
              </div>
            ))}
          </div>
          {Array.isArray(result.assumptions_and_limitations) && (
            <ul className="list-disc pl-5 text-xs text-[#8998AC] space-y-1">
              {(result.assumptions_and_limitations as string[]).map((a) => (
                <li key={a}>{a}</li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
};

export const VpsMonitorPage: React.FC<{
  onGlobalRefresh: () => void;
  onNotify: (m: string, err?: boolean) => void;
}> = ({ onGlobalRefresh, onNotify }) => {
  const [status, setStatus] = useState<MT5StatusResponse | null>(null);
  const [cycles, setCycles] = useState<TradeCycleRecord[]>([]);
  const [newCreds, setNewCreds] = useState<{ ea_client_id: string; ea_client_secret_once: string } | null>(null);
  const [busy, setBusy] = useState(false);

  const load = async () => {
    try {
      const [s, c] = await Promise.all([dbsApi.mt5Status(), dbsApi.tradeCycles()]);
      setStatus(s);
      setCycles(c);
    } catch (err) {
      onNotify((err as Error).message, true);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const handleRotateEaCreds = async () => {
    setBusy(true);
    try {
      const res = await dbsApi.mt5Connect();
      setNewCreds({
        ea_client_id: res.ea_client_id,
        ea_client_secret_once: res.ea_client_secret_once,
      });
      onNotify('Kredensial EA baru dibuat. Salin ke DBS_TRADE.mq5 sekarang (hanya tampil 1 kali).');
      await load();
    } catch (err) {
      onNotify((err as Error).message, true);
    } finally {
      setBusy(false);
    }
  };

  const handleResolveErrorLock = async (cycleId: string) => {
    setBusy(true);
    try {
      await dbsApi.resolveErrorLock(cycleId);
      onNotify('ERROR_LOCKED diselesaikan setelah rekonsiliasi MT5 terverifikasi OK.');
      onGlobalRefresh();
      await load();
    } catch (err) {
      onNotify((err as Error).message, true);
    } finally {
      setBusy(false);
    }
  };

  const errorCycles = cycles.filter((c) => c.state === 'ERROR_LOCKED');

  return (
    <div className="space-y-4">
      <div className="dbs-card-gold p-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-lg font-extrabold text-[#F0F4F8] flex items-center gap-2">
            <Server className="h-5 w-5 text-[#19C7C8]" /> VPS / MT5 / EA Monitor
          </h1>
          <p className="text-xs text-[#8998AC]">
            Pemantauan heartbeat real-time, spesifikasi simbol broker MT5, dan status rekonsiliasi fail-closed.
          </p>
        </div>
        <div className="flex gap-2">
          <button
            type="button"
            onClick={load}
            className="inline-flex items-center gap-1.5 rounded-xl border border-[rgba(145,170,200,0.2)] bg-[#0B1422] px-3 py-2 text-xs text-[#19C7C8]"
          >
            <RefreshCw className="h-3.5 w-3.5" /> Refresh
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={handleRotateEaCreds}
            className="inline-flex items-center gap-1.5 rounded-xl bg-[#D6AE63] px-3.5 py-2 text-xs font-extrabold text-[#070D17]"
          >
            <KeyRound className="h-3.5 w-3.5" /> Generate / Rotate EA Secret
          </button>
        </div>
      </div>

      {newCreds && (
        <div className="rounded-xl border border-[#D6AE63] bg-[#D6AE63]/12 p-4 space-y-2 text-xs">
          <p className="font-bold text-[#D6AE63]">Kredensial EA Baru (Tampil Sekali Saja — Tempel ke Input DBS_TRADE.mq5):</p>
          <p className="font-mono text-[#F0F4F8] break-all">InpClientId: {newCreds.ea_client_id}</p>
          <p className="font-mono text-[#19C7C8] break-all">InpClientSecret: {newCreds.ea_client_secret_once}</p>
        </div>
      )}

      {errorCycles.map((cyc) => (
        <div
          key={cyc.id}
          className="rounded-xl border border-[#EA5B62]/60 bg-[#EA5B62]/12 p-4 flex flex-wrap items-center justify-between gap-3 text-xs"
        >
          <div className="flex items-start gap-2.5">
            <AlertTriangle className="h-5 w-5 text-[#EA5B62] shrink-0" />
            <div>
              <p className="font-bold text-[#EA5B62]">FAIL-CLOSED ERROR_LOCKED — {cyc.setup_id}</p>
              <p className="text-[#F0F4F8] mt-0.5">{cyc.error_message || 'Status broker tidak pasti.'}</p>
            </div>
          </div>
          <button
            type="button"
            disabled={busy}
            onClick={() => handleResolveErrorLock(cyc.id)}
            className="rounded-xl bg-[#EA5B62] px-4 py-2 font-bold text-white"
          >
            Resolve ERROR_LOCKED
          </button>
        </div>
      ))}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 text-xs tabular-nums">
        <div className="dbs-card p-5 space-y-2.5">
          <h2 className="font-display text-sm font-bold text-[#19C7C8]">Status Koneksi MT5 & VPS</h2>
          {[
            ['Connection Status', status?.connection_status || 'DISCONNECTED'],
            ['Reconciliation Status', status?.reconciliation_status || 'UNKNOWN'],
            ['MT5 Trade Allowed', status?.mt5_trade_allowed ? 'YES' : 'NO'],
            ['EA Client ID', status?.ea_client_id || '—'],
            ['EA Version', status?.ea_version || '—'],
            ['VPS Hostname', status?.vps?.hostname || '—'],
            ['VPS Ping', status?.vps?.ping_ms != null ? `${status.vps.ping_ms.toFixed(1)} ms` : '—'],
            ['Last Heartbeat (UTC)', status?.last_heartbeat_utc || 'Belum ada'],
            ['Last Reconciliation (UTC)', status?.last_reconciliation_utc || 'Belum ada'],
          ].map(([k, v]) => (
            <div key={k} className="flex justify-between py-1.5 border-b border-[rgba(145,170,200,0.08)]">
              <span className="text-[#8998AC]">{k}</span>
              <span className="font-semibold text-[#F0F4F8]">{v}</span>
            </div>
          ))}
        </div>

        <div className="dbs-card p-5 space-y-2.5">
          <h2 className="font-display text-sm font-bold text-[#D6AE63]">
            Spesifikasi Simbol Aktual dari Broker MT5
          </h2>
          {!status?.symbol_specs ? (
            <p className="text-[#8998AC] py-6">
              Spesifikasi simbol broker belum diterima dari MT5 EA. Pasang DBS_TRADE.mq5 agar spesifikasi aktual tersinkronisasi.
            </p>
          ) : (
            Object.entries(status.symbol_specs).map(([k, v]) => (
              <div key={k} className="flex justify-between py-1.5 border-b border-[rgba(145,170,200,0.08)]">
                <span className="text-[#8998AC]">{k}</span>
                <span className="font-semibold text-[#F0F4F8]">{String(v)}</span>
              </div>
            ))
          )}
        </div>
      </div>

      {/* Trade Cycles Audit Table */}
      <div className="dbs-card p-5 space-y-3">
        <h2 className="font-display text-sm font-bold text-[#F0F4F8] flex items-center gap-2">
          <Lock className="h-4 w-4 text-[#D6AE63]" /> Trade Cycle & Lock History ({cycles.length})
        </h2>
        {cycles.length === 0 ? (
          <p className="text-xs text-[#8998AC]">Belum ada siklus trading tercatat.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs tabular-nums">
              <thead className="text-[#8998AC] border-b border-[rgba(145,170,200,0.14)]">
                <tr>
                  <th className="py-2 pr-3">Setup ID</th>
                  <th className="py-2 pr-3">Mode</th>
                  <th className="py-2 pr-3">State</th>
                  <th className="py-2 pr-3">Lock</th>
                  <th className="py-2 pr-3">MT5 Verified</th>
                  <th className="py-2">Locked At (UTC)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[rgba(145,170,200,0.08)]">
                {cycles.slice(0, 15).map((c) => (
                  <tr key={c.id}>
                    <td className="py-2 pr-3 font-mono text-[11px]">{c.setup_id}</td>
                    <td className="py-2 pr-3">{c.trading_mode_locked}</td>
                    <td className="py-2 pr-3 font-bold text-[#19C7C8]">{c.state}</td>
                    <td className="py-2 pr-3">{c.is_active_lock ? 'LOCKED' : 'RELEASED'}</td>
                    <td className="py-2 pr-3">{c.broker_verified_closed ? 'YES' : 'NO'}</td>
                    <td className="py-2 text-[#8998AC]">{c.locked_at.replace('T', ' ').slice(0, 19)}</td>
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
