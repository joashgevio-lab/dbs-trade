import React, { useEffect, useState } from 'react';
import { Layers, Plus, ShieldCheck } from 'lucide-react';
import { dbsApi } from '../api/client';

interface StrategiesPageProps {
  onNotify: (msg: string, isError?: boolean) => void;
}

const DEFAULT_MODULES = [
  'MARKET_STRUCTURE',
  'LIQUIDITY_SWEEP',
  'CISD',
  'FVG',
  'ORDER_BLOCK',
  'PREMIUM_DISCOUNT',
  'MTF_ALIGNMENT',
  'DISPLACEMENT',
];

export const StrategiesPage: React.FC<StrategiesPageProps> = ({ onNotify }) => {
  const [strategies, setStrategies] = useState<Array<Record<string, unknown>>>([]);
  const [name, setName] = useState('DBS SMC Institutional XAUUSD');
  const [desc, setDesc] = useState('Non-repainting closed-candle SMC/ICT/CISD/FVG pending-limit strategy');
  const [selectedModules, setSelectedModules] = useState<string[]>(DEFAULT_MODULES);
  const [scoreThreshold, setScoreThreshold] = useState('70');
  const [busy, setBusy] = useState(false);

  const load = async () => {
    try {
      setStrategies(await dbsApi.strategies());
    } catch (err) {
      onNotify((err as Error).message, true);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const toggleMod = (m: string) => {
    setSelectedModules((prev) => (prev.includes(m) ? prev.filter((x) => x !== m) : [...prev, m]));
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      await dbsApi.createStrategy({
        name,
        description: desc,
        instrument: 'XAUUSD',
        modules_config: { active_modules: selectedModules, non_repainting: true },
        thresholds: { score_threshold: Number(scoreThreshold) || 70, confluence_threshold: 3 },
      });
      onNotify('Strategi baru berhasil dibuat & diberi version hash untuk reproduktibilitas backtest.');
      await load();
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
            <Layers className="h-5 w-5 text-[#19C7C8]" /> Strategy Builder — SMC / ICT / CISD / FVG
          </h1>
          <p className="text-xs text-[#8998AC]">
            Versi strategi disimpan dengan hash deterministik. Semua modul hanya memakai candle closed (non-repainting).
          </p>
        </div>
        <span className="inline-flex items-center gap-1.5 rounded-lg border border-[#16C784]/40 bg-[#16C784]/15 px-3 py-1 text-xs font-bold text-[#16C784]">
          <ShieldCheck className="h-3.5 w-3.5" /> ZERO LOOKAHEAD ENFORCED
        </span>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <form onSubmit={handleCreate} className="lg:col-span-5 dbs-card p-5 space-y-4">
          <h2 className="font-display text-sm font-bold text-[#D6AE63] flex items-center gap-2">
            <Plus className="h-4 w-4" /> Buat Versi Strategi Baru
          </h2>
          <div className="space-y-3 text-xs">
            <div>
              <label className="block text-[#8998AC] mb-1">Nama Strategi</label>
              <input
                value={name}
                onChange={(e) => setName(e.target.value)}
                required
                className="w-full rounded-xl border border-[rgba(145,170,200,0.2)] bg-[#070D17] px-3 py-2 text-[#F0F4F8]"
              />
            </div>
            <div>
              <label className="block text-[#8998AC] mb-1">Deskripsi</label>
              <textarea
                rows={2}
                value={desc}
                onChange={(e) => setDesc(e.target.value)}
                className="w-full rounded-xl border border-[rgba(145,170,200,0.2)] bg-[#070D17] px-3 py-2 text-[#F0F4F8]"
              />
            </div>
            <div>
              <label className="block text-[#8998AC] mb-1">Score Threshold</label>
              <input
                type="number"
                value={scoreThreshold}
                onChange={(e) => setScoreThreshold(e.target.value)}
                className="w-full rounded-xl border border-[rgba(145,170,200,0.2)] bg-[#070D17] px-3 py-2 text-[#F0F4F8] tabular-nums"
              />
            </div>
            <div>
              <label className="block text-[#8998AC] mb-2">Modul SMC / ICT Aktif</label>
              <div className="flex flex-wrap gap-1.5">
                {DEFAULT_MODULES.map((m) => {
                  const on = selectedModules.includes(m);
                  return (
                    <button
                      key={m}
                      type="button"
                      onClick={() => toggleMod(m)}
                      className={`rounded-lg px-2.5 py-1 text-[11px] font-semibold border transition ${
                        on
                          ? 'border-[#19C7C8]/60 bg-[#19C7C8]/15 text-[#19C7C8]'
                          : 'border-[rgba(145,170,200,0.16)] bg-[#0B1422] text-[#8998AC]'
                      }`}
                    >
                      {m}
                    </button>
                  );
                })}
              </div>
            </div>
          </div>
          <button
            type="submit"
            disabled={busy}
            className="w-full rounded-xl bg-[#D6AE63] py-2.5 text-xs font-extrabold text-[#070D17] hover:bg-[#D6AE63]/90 disabled:opacity-50"
          >
            {busy ? 'Menyimpan...' : 'Simpan Strategi & Buat 3 Profil Mode'}
          </button>
        </form>

        <div className="lg:col-span-7 dbs-card p-5 space-y-3">
          <h2 className="font-display text-sm font-bold text-[#F0F4F8]">
            Daftar Strategi Tersimpan ({strategies.length})
          </h2>
          {strategies.length === 0 ? (
            <p className="text-xs text-[#8998AC] py-8 text-center">
              Belum ada strategi tersimpan. Buat strategi pertama di panel kiri untuk menjalankan backtesting & versioning.
            </p>
          ) : (
            <div className="space-y-3">
              {strategies.map((s) => (
                <div
                  key={String(s.id)}
                  className="rounded-xl border border-[rgba(145,170,200,0.14)] bg-[#0B1422] p-4 flex flex-wrap items-center justify-between gap-3"
                >
                  <div className="space-y-1">
                    <div className="flex items-center gap-2">
                      <span className="font-display text-sm font-bold text-[#F0F4F8]">{String(s.name)}</span>
                      <span className="rounded bg-[#19C7C8]/15 px-2 py-0.5 text-[10px] font-bold text-[#19C7C8]">
                        {String(s.instrument)}
                      </span>
                    </div>
                    <p className="text-xs text-[#8998AC]">{String(s.description || '—')}</p>
                    <p className="text-[11px] text-[#8998AC] tabular-nums">
                      Version ID: {String(s.current_version_id || 'v1').slice(0, 14)}
                    </p>
                  </div>
                  <span
                    className={`rounded-full px-3 py-1 text-[11px] font-bold ${
                      s.is_active
                        ? 'bg-[#16C784]/15 text-[#16C784] border border-[#16C784]/40'
                        : 'bg-[#8998AC]/15 text-[#8998AC]'
                    }`}
                  >
                    {s.is_active ? 'ENABLED' : 'DISABLED'}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
