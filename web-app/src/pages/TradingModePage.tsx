import React, { useEffect, useState } from 'react';
import { AlertTriangle, CheckCircle2, ShieldCheck, SlidersHorizontal } from 'lucide-react';
import { dbsApi } from '../api/client';
import {
  AlertBanner,
  Button,
  HeroBanner,
  PageSkeleton,
  StatusPill,
  SurfaceCard,
} from '../components/ui';

interface TradingModePageProps {
  marketExecutionActive?: boolean;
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

export const TradingModePage: React.FC<TradingModePageProps> = ({
  marketExecutionActive = false,
  onGlobalRefresh,
  onNotify,
}) => {
  const [data, setData] = useState<Record<string, unknown> | null>(null);
  const [loading, setLoading] = useState(true);
  const [busyMode, setBusyMode] = useState<string | null>(null);

  const load = async () => {
    try {
      setData(await dbsApi.tradingMode());
    } catch (err) {
      onNotify((err as Error).message, true);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  if (loading && !data) {
    return <PageSkeleton cards={3} />;
  }

  const activeMode = String(data?.active_mode ?? 'INTRADAY');
  const pendingNext = data?.pending_next_mode ? String(data.pending_next_mode) : null;
  const activeCycleRunning = Boolean(data?.active_cycle_running);

  const handleSelect = async (mode: string) => {
    if (busyMode) return;
    setBusyMode(mode);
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
      setBusyMode(null);
    }
  };

  const executionLabel = marketExecutionActive
    ? 'Direct Market (BUY/SELL NOW)'
    : 'Pending Limit (Max 1 Cycle)';

  return (
    <div className="space-y-4">
      <HeroBanner
        icon={<SlidersHorizontal className="h-5 w-5" />}
        title="Trading Mode Manager"
        subtitle="Setiap mode (Scalping, Intraday, Swing) memiliki profil timeframe, holding, dan spread yang terisolasi."
        actions={
          <div className="flex flex-wrap gap-2">
            <StatusPill
              tone={marketExecutionActive ? 'gold' : 'positive'}
              icon={<ShieldCheck className="h-3 w-3" />}
            >
              {marketExecutionActive
                ? 'EKSEKUSI: DIRECT MARKET (OPT-IN)'
                : 'EKSEKUSI: BUY LIMIT & SELL LIMIT'}
            </StatusPill>
            <StatusPill tone="teal">Single Active Cycle Lock</StatusPill>
          </div>
        }
      />

      {activeCycleRunning && (
        <AlertBanner
          tone="warning"
          icon={<AlertTriangle className="h-4 w-4" />}
          title={`Siklus Trading Sedang Aktif (${String(data?.active_cycle_state)})`}
        >
          Perubahan mode TIDAK mengubah lot, SL, TP, atau membatalkan order berjalan. Mode baru disimpan sebagai{' '}
          <strong className="text-[#EEF3F9]">Pending Next Mode</strong> dan diterapkan otomatis setelah penutupan diverifikasi MT5.
        </AlertBanner>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {(['SCALPING', 'INTRADAY', 'SWING'] as const).map((mode) => {
          const isCurrent = activeMode === mode;
          const isQueued = pendingNext === mode;
          const meta = MODE_META[mode];
          return (
            <SurfaceCard
              key={mode}
              variant={isCurrent ? 'gold' : 'default'}
              padding="lg"
              className="flex flex-col justify-between gap-4"
            >
              <div className="space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <h2 className="font-display text-base font-extrabold text-[#EEF3F9]">{mode}</h2>
                  {isCurrent && (
                    <StatusPill tone="positive" icon={<CheckCircle2 className="h-3 w-3" />}>
                      AKTIF
                    </StatusPill>
                  )}
                  {!isCurrent && isQueued && <StatusPill tone="warning">NEXT CYCLE</StatusPill>}
                </div>

                <p className="text-xs text-[#92A4BC] leading-relaxed">{meta.desc}</p>

                <div className="rounded-xl border border-[rgba(148,176,212,0.12)] bg-[#070D18] p-3 space-y-2 text-xs font-mono-num">
                  <div className="flex justify-between gap-2">
                    <span className="text-[#64768E]">Timeframes</span>
                    <span className="text-[#1ED3D4] font-medium text-right">{meta.tfs}</span>
                  </div>
                  <div className="flex justify-between gap-2">
                    <span className="text-[#64768E]">Holding</span>
                    <span className="text-[#EEF3F9] text-right">{meta.hold}</span>
                  </div>
                  <div className="flex justify-between gap-2">
                    <span className="text-[#64768E]">Spread Policy</span>
                    <span className="text-[#F0C985] font-semibold">{meta.spread}</span>
                  </div>
                  <div className="flex justify-between gap-2">
                    <span className="text-[#64768E]">Execution</span>
                    <span className="text-[#16C784] font-semibold text-right">{executionLabel}</span>
                  </div>
                </div>
              </div>

              <Button
                variant={isCurrent ? 'secondary' : 'gold'}
                size="md"
                fullWidth
                loading={busyMode === mode}
                disabled={Boolean(busyMode) || isCurrent}
                onClick={() => void handleSelect(mode)}
              >
                {isCurrent ? 'Mode Sedang Aktif' : `Aktifkan Mode ${mode}`}
              </Button>
            </SurfaceCard>
          );
        })}
      </div>
    </div>
  );
};
