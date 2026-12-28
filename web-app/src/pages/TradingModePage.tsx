import React, { useEffect, useState } from 'react';
import { AlertTriangle, CheckCircle2, ShieldCheck, SlidersHorizontal } from 'lucide-react';
import { dbsApi } from '../api/client';

interface TradingModePageProps {
  onGlobalRefresh: () => void;
  onNotify: (msg: string, isError?: boolean) => void;
}

const MODE_META: Record<string, { tfs: string; hold: string; spread: string; desc: string }> = {
  SCALPING: {
    tfs: 'Entry M1/M5 • Conf M5/M15 • HTF M15/H1',
    hold: 'Menit – 45 menit (Overnight OFF)',
    spread: 'Maks <= 20 pts',
    desc: 'Fokus liquidity sweep cepat, micro structure, CISD, displacement, dan retracement FVG dengan filter spread ketat.',
  },
  INTRADAY: {
    tfs: 'Entry M5/M15 • Conf M15/H1 • HTF H1/H4',
    hold: 'Puluhan menit – 6 jam (Overnight OFF)',
    spread: 'Maks <= 30 pts',
    desc: 'Fokus SMC/ICT penuh, CISD, FVG, Order Block, liquidity sweep, dan premium/discount dealing range.',
  },
  SWING: {
    tfs: 'Entry H1/H4 • Conf H4/D1 • HTF D1/W1',
    hold: 'Beberapa jam – beberapa hari',
    spread: 'Maks <= 50 pts',
    desc: 'Struktur mayor higher-timeframe, likuiditas daily/weekly; overnight hanya bila diaktifkan secara eksplisit.',
  },
};

export const TradingModePage: React.FC<TradingModePageProps> = ({ onGlobalRefresh, onNotify }) => {
  const [data, setData] = useState<Record<string, unknown> | null>(null);
  const [busy, setBusy] = useState(false);

  const load = async () => {
    try {
      setData(await dbsApi.tradingMode());
    } catch (err) {
      onNotify((err as Error).message, true);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const activeMode = String(data?.active_mode ?? 'INTRADAY');
  const pendingNext = data?.pending_next_mode ? String(data.pending_next_mode) : null;
  const activeCycleRunning = Boolean(data?.active_cycle_running);

  const handleSelect = async (mode: string) => {
    setBusy(true);
    try {
      const res = await dbsApi.updateTradingMode({ mode, activate_mode: true });
      await load();
      onGlobalRefresh();
      onNotify(
        res.applied_immediately
          ? `Mode ${mode} aktif sekarang (terkonfirmasi backend).`
          : `Mode ${mode} dijadwalkan untuk siklus berikutnya karena siklus aktif sedang berjalan.`
      );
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
            <SlidersHorizontal className="h-5 w-5 text-[#D6AE63]" /> Trading Mode Manager
          </h1>
          <p className="text-xs text-[#8998AC] mt-0.5">
            Setiap mode (Scalping, Intraday, Swing) memiliki konfigurasi independen dan terisolasi.
          </p>
        </div>
        <div className="flex items-center gap-2 flex-wrap text-xs">
          <span className="inline-flex items-center gap-1.5 rounded-lg border border-[#16C784]/40 bg-[#16C784]/15 px-3 py-1 font-bold text-[#16C784]">
            <ShieldCheck className="h-3.5 w-3.5" /> DEFAULT: BUY LIMIT &amp; SELL LIMIT
          </span>
          <span className="inline-flex items-center gap-1.5 rounded-lg border border-[#19C7C8]/40 bg-[#19C7C8]/15 px-3 py-1 font-bold text-[#19C7C8]">
            v2.0.4 FULL AI / HYBRID (ATUR DI AI CENTER)
          </span>
        </div>
      </div>

      {activeCycleRunning && (
        <div className="rounded-xl border border-[#E8B85C]/50 bg-[#E8B85C]/12 p-4 flex items-start gap-3 text-xs text-[#F0F4F8]">
          <AlertTriangle className="h-5 w-5 text-[#E8B85C] shrink-0 mt-0.5" />
          <div>
            <p className="font-bold text-[#E8B85C]">Siklus Trading Sedang Aktif ({String(data?.active_cycle_state)})</p>
            <p className="text-[#8998AC] mt-0.5">
              Perubahan mode TIDAK mengubah lot, SL, TP, atau membatalkan pending order berjalan. Mode baru disimpan sebagai{' '}
              <strong className="text-[#F0F4F8]">Pending Next Mode</strong> dan diterapkan otomatis setelah penutupan diverifikasi MT5.
            </p>
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {(['SCALPING', 'INTRADAY', 'SWING'] as const).map((mode) => {
          const isCurrent = activeMode === mode;
          const isQueued = pendingNext === mode;
          const meta = MODE_META[mode];
          return (
            <div
              key={mode}
              className={`p-5 flex flex-col justify-between gap-4 ${
                isCurrent ? 'dbs-card-gold' : 'dbs-card'
              }`}
            >
              <div className="space-y-3">
                <div className="flex items-center justify-between">
                  <h2 className="font-display text-base font-extrabold text-[#F0F4F8]">{mode}</h2>
                  {isCurrent && (
                    <span className="inline-flex items-center gap-1 rounded-full bg-[#16C784]/20 border border-[#16C784]/50 px-2.5 py-0.5 text-[11px] font-bold text-[#16C784]">
                      <CheckCircle2 className="h-3 w-3" /> AKTIF
                    </span>
                  )}
                  {!isCurrent && isQueued && (
                    <span className="rounded-full bg-[#E8B85C]/20 border border-[#E8B85C]/50 px-2.5 py-0.5 text-[11px] font-bold text-[#E8B85C]">
                      NEXT CYCLE
                    </span>
                  )}
                </div>

                <p className="text-xs text-[#8998AC] leading-relaxed">{meta.desc}</p>

                <div className="rounded-xl border border-[rgba(145,170,200,0.12)] bg-[#0B1422] p-3 space-y-1.5 text-xs">
                  <div className="flex justify-between gap-2">
                    <span className="text-[#8998AC]">Timeframes</span>
                    <span className="text-[#19C7C8] font-medium text-right">{meta.tfs}</span>
                  </div>
                  <div className="flex justify-between gap-2">
                    <span className="text-[#8998AC]">Holding</span>
                    <span className="text-[#F0F4F8] text-right">{meta.hold}</span>
                  </div>
                  <div className="flex justify-between gap-2">
                    <span className="text-[#8998AC]">Spread Policy</span>
                    <span className="text-[#D6AE63] font-semibold">{meta.spread}</span>
                  </div>
                  <div className="flex justify-between gap-2">
                    <span className="text-[#8998AC]">Execution</span>
                    <span className="text-[#16C784] font-semibold">Limit Only (Max 1 Cycle)</span>
                  </div>
                </div>
              </div>

              <button
                type="button"
                disabled={busy || isCurrent}
                onClick={() => handleSelect(mode)}
                className={`w-full rounded-xl py-2.5 text-xs font-bold transition ${
                  isCurrent
                    ? 'bg-[#192D46] text-[#8998AC] cursor-default'
                    : 'bg-[#19C7C8] text-[#070D17] hover:bg-[#19C7C8]/90 disabled:opacity-50'
                }`}
              >
                {isCurrent ? 'Mode Sedang Aktif' : `Aktifkan Mode ${mode}`}
              </button>
            </div>
          );
        })}
      </div>
    </div>
  );
};
