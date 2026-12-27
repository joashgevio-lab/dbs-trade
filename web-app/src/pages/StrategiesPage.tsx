import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  Copy,
  Layers,
  Pencil,
  Plus,
  Power,
  ShieldCheck,
  Trash2,
  X,
} from 'lucide-react';
import { dbsApi } from '../api/client';
import type { StrategyRecord } from '../types/api';

interface StrategiesPageProps {
  activeSymbol?: string;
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

export const StrategiesPage: React.FC<StrategiesPageProps> = ({
  activeSymbol = 'XAUUSD',
  onNotify,
}) => {
  const [strategies, setStrategies] = useState<StrategyRecord[]>([]);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [name, setName] = useState('DBS SMC Institutional XAUUSD');
  const [desc, setDesc] = useState('Non-repainting closed-candle SMC/ICT/CISD/FVG pending-limit strategy');
  const [instrument, setInstrument] = useState(activeSymbol || 'XAUUSD');
  const [selectedModules, setSelectedModules] = useState<string[]>(DEFAULT_MODULES);
  const [scoreThreshold, setScoreThreshold] = useState('70');
  const [busy, setBusy] = useState(false);
  const [actionId, setActionId] = useState<string | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<StrategyRecord | null>(null);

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

  useEffect(() => {
    if (!editingId && activeSymbol) {
      setInstrument(activeSymbol);
    }
  }, [activeSymbol, editingId]);

  const toggleMod = (m: string) => {
    setSelectedModules((prev) => (prev.includes(m) ? prev.filter((x) => x !== m) : [...prev, m]));
  };

  const resetForm = () => {
    setEditingId(null);
    setName('DBS SMC Institutional XAUUSD');
    setDesc('Non-repainting closed-candle SMC/ICT/CISD/FVG pending-limit strategy');
    setInstrument(activeSymbol || 'XAUUSD');
    setSelectedModules(DEFAULT_MODULES);
    setScoreThreshold('70');
  };

  const startEdit = (s: StrategyRecord) => {
    setEditingId(s.id);
    setName(s.name);
    setDesc(s.description || '');
    setInstrument(s.instrument || activeSymbol || 'XAUUSD');
    const mods = Array.isArray(s.modules_config?.active_modules)
      ? (s.modules_config?.active_modules as string[])
      : DEFAULT_MODULES;
    setSelectedModules(mods.length > 0 ? mods : DEFAULT_MODULES);
    setScoreThreshold(String(s.thresholds?.score_threshold ?? 70));
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (selectedModules.length === 0) {
      onNotify('Pilih minimal 1 modul SMC / ICT aktif.', true);
      return;
    }
    setBusy(true);
    try {
      const payload = {
        name: name.trim(),
        description: desc.trim(),
        instrument: instrument.trim().toUpperCase() || 'XAUUSD',
        modules_config: { active_modules: selectedModules, non_repainting: true },
        thresholds: { score_threshold: Number(scoreThreshold) || 70, confluence_threshold: 3 },
      };
      if (editingId) {
        const res = await dbsApi.updateStrategy(editingId, payload);
        onNotify(
          `Strategi berhasil diperbarui ke versi v${String(res.version_number ?? '')} (riwayat transaksi historis tetap terjaga).`
        );
        resetForm();
      } else {
        await dbsApi.createStrategy(payload);
        onNotify('Strategi baru berhasil dibuat & diberi version hash untuk reproduktibilitas backtest.');
      }
      await load();
    } catch (err) {
      onNotify((err as Error).message, true);
    } finally {
      setBusy(false);
    }
  };

  const handleDuplicate = async (s: StrategyRecord) => {
    if (actionId) return;
    setActionId(s.id);
    try {
      const res = await dbsApi.duplicateStrategy(s.id);
      onNotify(`Strategi diduplikasi sebagai "${String(res.name)}" (v1).`);
      await load();
    } catch (err) {
      onNotify((err as Error).message, true);
    } finally {
      setActionId(null);
    }
  };

  const handleToggleActive = async (s: StrategyRecord) => {
    if (actionId) return;
    setActionId(s.id);
    try {
      if (s.is_active) {
        await dbsApi.disableStrategy(s.id);
        onNotify(`Strategi "${s.name}" dinonaktifkan (DISABLED).`);
      } else {
        await dbsApi.enableStrategy(s.id);
        onNotify(`Strategi "${s.name}" diaktifkan (ENABLED).`);
      }
      await load();
    } catch (err) {
      onNotify((err as Error).message, true);
    } finally {
      setActionId(null);
    }
  };

  const handleConfirmDelete = async () => {
    if (!deleteTarget || actionId) return;
    setActionId(deleteTarget.id);
    try {
      await dbsApi.deleteStrategy(deleteTarget.id);
      if (editingId === deleteTarget.id) resetForm();
      onNotify(`Strategi "${deleteTarget.name}" berhasil dihapus (riwayat trading & audit tetap tersimpan).`);
      setDeleteTarget(null);
      await load();
    } catch (err) {
      onNotify((err as Error).message, true);
    } finally {
      setActionId(null);
    }
  };

  const fmtDate = (iso?: string) => (iso ? iso.slice(0, 16).replace('T', ' ') : '—');

  return (
    <div className="space-y-4">
      <div className="dbs-card-gold p-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-lg font-extrabold text-[#F0F4F8] flex items-center gap-2">
            <Layers className="h-5 w-5 text-[#19C7C8]" /> Strategy Builder — SMC / ICT / CISD / FVG
          </h1>
          <p className="text-xs text-[#8998AC]">
            Kelola penuh strategi (Buat, Edit dengan versioning, Duplikasi, Aktif/Nonaktif, dan Hapus aman dengan proteksi siklus aktif).
          </p>
        </div>
        <span className="inline-flex items-center gap-1.5 rounded-lg border border-[#16C784]/40 bg-[#16C784]/15 px-3 py-1 text-xs font-bold text-[#16C784]">
          <ShieldCheck className="h-3.5 w-3.5" /> ZERO LOOKAHEAD ENFORCED
        </span>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <form onSubmit={handleSubmit} className="lg:col-span-5 dbs-card p-5 space-y-4">
          <div className="flex items-center justify-between gap-2">
            <h2 className="font-display text-sm font-bold text-[#D6AE63] flex items-center gap-2">
              {editingId ? <Pencil className="h-4 w-4" /> : <Plus className="h-4 w-4" />}
              {editingId ? 'Edit Strategi Tersimpan (Buat Versi Baru)' : 'Buat Versi Strategi Baru'}
            </h2>
            {editingId && (
              <button
                type="button"
                onClick={resetForm}
                className="inline-flex items-center gap-1 rounded-lg border border-[rgba(145,170,200,0.2)] px-2 py-1 text-[11px] text-[#8998AC] hover:text-[#F0F4F8]"
              >
                <X className="h-3 w-3" /> Batal Edit
              </button>
            )}
          </div>

          <div className="space-y-3 text-xs">
            <div>
              <label className="block text-[#8998AC] mb-1">Nama Strategi</label>
              <input
                value={name}
                onChange={(e) => setName(e.target.value)}
                required
                minLength={2}
                maxLength={120}
                className="w-full rounded-xl border border-[rgba(145,170,200,0.2)] bg-[#070D17] px-3 py-2 text-[#F0F4F8]"
              />
            </div>
            <div>
              <label className="block text-[#8998AC] mb-1">Simbol Broker Eksak</label>
              <input
                value={instrument}
                onChange={(e) => setInstrument(e.target.value)}
                required
                maxLength={32}
                placeholder="XAUUSD / XAUUSD.vx"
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
                min={10}
                max={200}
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
            {busy
              ? 'Menyimpan...'
              : editingId
                ? 'Simpan Perubahan (Versi Baru)'
                : 'Simpan Strategi & Buat 3 Profil Mode'}
          </button>
        </form>

        <div className="lg:col-span-7 dbs-card p-5 space-y-3">
          <h2 className="font-display text-sm font-bold text-[#F0F4F8]">
            Daftar Strategi Tersimpan ({strategies.length})
          </h2>
          {strategies.length === 0 ? (
            <p className="text-xs text-[#8998AC] py-8 text-center">
              Belum ada strategi tersimpan. Buat strategi pertama di panel kiri untuk menjalankan backtesting &amp; versioning.
            </p>
          ) : (
            <div className="space-y-3">
              {strategies.map((s) => {
                const isBusyCard = actionId === s.id;
                return (
                  <div
                    key={s.id}
                    className={`rounded-xl border p-4 space-y-3 transition ${
                      editingId === s.id
                        ? 'border-[#D6AE63]/60 bg-[#0F1B2E]'
                        : 'border-[rgba(145,170,200,0.14)] bg-[#0B1422]'
                    }`}
                  >
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="space-y-1 min-w-0">
                        <div className="flex items-center gap-2 flex-wrap">
                          <span className="font-display text-sm font-bold text-[#F0F4F8]">{s.name}</span>
                          <span className="rounded bg-[#19C7C8]/15 px-2 py-0.5 text-[10px] font-bold text-[#19C7C8]">
                            {s.instrument}
                          </span>
                          <span className="rounded bg-[#D6AE63]/15 px-2 py-0.5 text-[10px] font-bold text-[#D6AE63]">
                            v{s.version_number ?? 1}
                          </span>
                          {s.in_active_cycle && (
                            <span className="rounded bg-[#E8B85C]/20 border border-[#E8B85C]/50 px-2 py-0.5 text-[10px] font-bold text-[#E8B85C]">
                              IN ACTIVE CYCLE
                            </span>
                          )}
                        </div>
                        <p className="text-xs text-[#8998AC]">{s.description || '—'}</p>
                        <p className="text-[11px] text-[#8998AC] tabular-nums">
                          Dibuat: {fmtDate(s.created_at)} • Diperbarui: {fmtDate(s.updated_at)}
                        </p>
                      </div>

                      <span
                        className={`rounded-full px-3 py-1 text-[11px] font-bold shrink-0 ${
                          s.is_active
                            ? 'bg-[#16C784]/15 text-[#16C784] border border-[#16C784]/40'
                            : 'bg-[#8998AC]/15 text-[#8998AC] border border-[#8998AC]/30'
                        }`}
                      >
                        {s.is_active ? 'ENABLED' : 'DISABLED'}
                      </span>
                    </div>

                    <div className="flex flex-wrap items-center justify-end gap-2 border-t border-[rgba(145,170,200,0.1)] pt-2.5 text-[11px]">
                      <button
                        type="button"
                        disabled={isBusyCard}
                        onClick={() => startEdit(s)}
                        className="inline-flex items-center gap-1 rounded-lg border border-[#19C7C8]/35 bg-[#102039] px-2.5 py-1.5 font-semibold text-[#19C7C8] hover:bg-[#19C7C8]/15 disabled:opacity-50"
                      >
                        <Pencil className="h-3.5 w-3.5" /> Edit
                      </button>
                      <button
                        type="button"
                        disabled={isBusyCard}
                        onClick={() => void handleDuplicate(s)}
                        className="inline-flex items-center gap-1 rounded-lg border border-[#D6AE63]/35 bg-[#0F1B2E] px-2.5 py-1.5 font-semibold text-[#D6AE63] hover:bg-[#D6AE63]/15 disabled:opacity-50"
                      >
                        <Copy className="h-3.5 w-3.5" /> Duplicate
                      </button>
                      <button
                        type="button"
                        disabled={isBusyCard}
                        onClick={() => void handleToggleActive(s)}
                        className="inline-flex items-center gap-1 rounded-lg border border-[rgba(145,170,200,0.25)] bg-[#070D17] px-2.5 py-1.5 font-semibold text-[#F0F4F8] hover:border-[#16C784]/50 disabled:opacity-50"
                      >
                        <Power className="h-3.5 w-3.5" /> {s.is_active ? 'Disable' : 'Enable'}
                      </button>
                      <button
                        type="button"
                        disabled={isBusyCard}
                        onClick={() => setDeleteTarget(s)}
                        className="inline-flex items-center gap-1 rounded-lg border border-[#EA5B62]/45 bg-[#EA5B62]/10 px-2.5 py-1.5 font-semibold text-[#EA5B62] hover:bg-[#EA5B62]/20 disabled:opacity-50"
                      >
                        <Trash2 className="h-3.5 w-3.5" /> Delete
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>

      {/* Delete Confirmation Modal (Exact Section 5 Spec) */}
      {deleteTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4">
          <div className="w-full max-w-md rounded-2xl border border-[#EA5B62]/50 bg-[#0B1422] p-5 space-y-4 shadow-2xl">
            <div className="flex items-start gap-3">
              <div className="rounded-xl bg-[#EA5B62]/15 p-2.5 text-[#EA5B62]">
                <AlertTriangle className="h-5 w-5" />
              </div>
              <div className="space-y-1">
                <h3 className="font-display text-base font-extrabold text-[#F0F4F8]">Hapus Strategi?</h3>
                <p className="text-xs text-[#B7C4D6]">
                  Apakah Anda yakin ingin menghapus strategi ini? Tindakan ini tidak dapat dibatalkan.
                </p>
                <p className="text-[11px] font-semibold text-[#D6AE63] pt-1">
                  Target: {deleteTarget.name} ({deleteTarget.instrument} • v{deleteTarget.version_number ?? 1})
                </p>
                {deleteTarget.in_active_cycle && (
                  <p className="text-[11px] font-bold text-[#EA5B62] pt-1">
                    STRATEGY CURRENTLY IN USE — Strategi sedang dipakai siklus aktif dan tidak akan dihapus paksa.
                  </p>
                )}
              </div>
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                disabled={Boolean(actionId)}
                onClick={() => setDeleteTarget(null)}
                className="rounded-xl border border-[rgba(145,170,200,0.25)] bg-[#070D17] px-4 py-2 text-xs font-bold text-[#F0F4F8]"
              >
                Batal
              </button>
              <button
                type="button"
                disabled={Boolean(actionId)}
                onClick={() => void handleConfirmDelete()}
                className="rounded-xl bg-[#EA5B62] px-4 py-2 text-xs font-extrabold text-white hover:bg-[#EA5B62]/90 disabled:opacity-50"
              >
                {actionId ? 'Menghapus...' : 'Hapus Strategi'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
