import React, { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  Copy,
  Layers,
  Pencil,
  Plus,
  Power,
  Search,
  ShieldCheck,
  Trash2,
  X,
} from 'lucide-react';
import { dbsApi } from '../api/client';
import type { StrategyRecord } from '../types/api';
import {
  Button,
  ConfirmModal,
  EmptyState,
  FieldLabel,
  HeroBanner,
  PageSkeleton,
  SectionHeader,
  SegmentedTabs,
  StatusPill,
  SurfaceCard,
  TextAreaInput,
  TextInput,
} from '../components/ui';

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
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState<'ALL' | 'ENABLED' | 'DISABLED'>('ALL');

  const [editingId, setEditingId] = useState<string | null>(null);
  const [name, setName] = useState('DBS SMC Institutional XAUUSD');
  const [desc, setDesc] = useState('Non-repainting closed-candle SMC/ICT/CISD/FVG strategy');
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
    } finally {
      setLoading(false);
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

  const filteredStrategies = useMemo(() => {
    return strategies.filter((s) => {
      if (statusFilter === 'ENABLED' && !s.is_active) return false;
      if (statusFilter === 'DISABLED' && s.is_active) return false;
      if (search.trim()) {
        const q = search.trim().toLowerCase();
        return (
          s.name.toLowerCase().includes(q) ||
          (s.instrument || '').toLowerCase().includes(q) ||
          (s.description || '').toLowerCase().includes(q)
        );
      }
      return true;
    });
  }, [strategies, statusFilter, search]);

  const toggleMod = (m: string) => {
    setSelectedModules((prev) => (prev.includes(m) ? prev.filter((x) => x !== m) : [...prev, m]));
  };

  const resetForm = () => {
    setEditingId(null);
    setName('DBS SMC Institutional XAUUSD');
    setDesc('Non-repainting closed-candle SMC/ICT/CISD/FVG strategy');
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
    if (busy) return;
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
          `Strategi diperbarui ke versi v${String(res.version_number ?? '')} (riwayat transaksi historis tetap terjaga).`
        );
        resetForm();
      } else {
        await dbsApi.createStrategy(payload);
        onNotify('Strategi baru dibuat & diberi version hash untuk reproduktibilitas backtest.');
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

  if (loading && strategies.length === 0) {
    return <PageSkeleton cards={2} />;
  }

  return (
    <div className="space-y-4">
      <HeroBanner
        icon={<Layers className="h-5 w-5" />}
        title="Strategy Builder — SMC / ICT / CISD / FVG"
        subtitle="Buat, edit dengan versioning otomatis, duplikasi, aktif/nonaktifkan, dan hapus aman dengan proteksi siklus aktif."
        actions={
          <StatusPill tone="positive" icon={<ShieldCheck className="h-3.5 w-3.5" />}>
            ZERO LOOKAHEAD ENFORCED
          </StatusPill>
        }
      />

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* Left: Strategy Version Editor */}
        <SurfaceCard padding="lg" className="lg:col-span-5">
          <form onSubmit={handleSubmit} className="space-y-4">
            <SectionHeader
              icon={editingId ? <Pencil className="h-4 w-4" /> : <Plus className="h-4 w-4" />}
              title={editingId ? 'Edit Strategi (Buat Versi Baru)' : 'Buat Strategi Baru'}
              right={
                editingId && (
                  <Button variant="ghost" size="xs" icon={<X className="h-3 w-3" />} onClick={resetForm}>
                    Batal Edit
                  </Button>
                )
              }
            />

            <div className="space-y-3">
              <div>
                <FieldLabel>Nama Strategi</FieldLabel>
                <TextInput
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  required
                  minLength={2}
                  maxLength={120}
                />
              </div>
              <div>
                <FieldLabel hint="Sesuai simbol broker MT5">Simbol Broker Eksak</FieldLabel>
                <TextInput
                  mono
                  value={instrument}
                  onChange={(e) => setInstrument(e.target.value)}
                  required
                  maxLength={32}
                  placeholder="XAUUSD / XAUUSD.vx"
                />
              </div>
              <div>
                <FieldLabel>Deskripsi</FieldLabel>
                <TextAreaInput rows={2} value={desc} onChange={(e) => setDesc(e.target.value)} />
              </div>
              <div>
                <FieldLabel hint="10–200">Score Threshold</FieldLabel>
                <TextInput
                  type="number"
                  mono
                  min={10}
                  max={200}
                  value={scoreThreshold}
                  onChange={(e) => setScoreThreshold(e.target.value)}
                />
              </div>
              <div>
                <FieldLabel hint={`${selectedModules.length}/${DEFAULT_MODULES.length} aktif`}>
                  Modul SMC / ICT Aktif
                </FieldLabel>
                <div className="flex flex-wrap gap-1.5">
                  {DEFAULT_MODULES.map((m) => {
                    const on = selectedModules.includes(m);
                    return (
                      <button
                        key={m}
                        type="button"
                        onClick={() => toggleMod(m)}
                        className={`rounded-lg px-2.5 py-1 text-[11px] font-semibold border transition cursor-pointer ${
                          on
                            ? 'border-[#1ED3D4]/55 bg-[#1E3D34]/55 text-[#1ED3D4]'
                            : 'border-[rgba(148,176,212,0.16)] bg-[#070D18] text-[#92A4BC] hover:text-[#EEF3F9]'
                        }`}
                      >
                        {m}
                      </button>
                    );
                  })}
                </div>
              </div>
            </div>

            <Button type="submit" variant="gold" size="md" fullWidth loading={busy}>
              {busy
                ? 'Menyimpan...'
                : editingId
                  ? 'Simpan Perubahan (Versi Baru)'
                  : 'Simpan Strategi & Buat 3 Profil Mode'}
            </Button>
          </form>
        </SurfaceCard>

        {/* Right: Saved Strategies Catalog */}
        <SurfaceCard padding="lg" className="lg:col-span-7 space-y-3.5">
          <SectionHeader
            title={`Daftar Strategi Tersimpan (${filteredStrategies.length}/${strategies.length})`}
          />

          <div className="flex flex-wrap items-center gap-2.5">
            <div className="relative flex-1 min-w-[180px]">
              <Search className="h-4 w-4 text-[#64768E] absolute left-3 top-2.5 pointer-events-none" />
              <TextInput
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Cari nama atau simbol strategi..."
                className="pl-9"
              />
            </div>
            <SegmentedTabs
              size="sm"
              activeId={statusFilter}
              onChange={setStatusFilter}
              items={[
                { id: 'ALL', label: 'Semua' },
                { id: 'ENABLED', label: 'Aktif' },
                { id: 'DISABLED', label: 'Nonaktif' },
              ]}
            />
          </div>

          {filteredStrategies.length === 0 ? (
            <EmptyState
              compact
              title={
                strategies.length === 0
                  ? 'Belum ada strategi tersimpan'
                  : 'Tidak ada strategi cocok dengan filter'
              }
              description="Buat strategi pertama di panel kiri untuk menjalankan backtesting & versioning."
            />
          ) : (
            <div className="space-y-3">
              {filteredStrategies.map((s) => {
                const isBusyCard = actionId === s.id;
                return (
                  <div
                    key={s.id}
                    className={`rounded-xl border p-4 space-y-3 transition ${
                      editingId === s.id
                        ? 'border-[#D8B268]/65 bg-[#142238]/75'
                        : 'border-[rgba(148,176,212,0.14)] bg-[#070D18]'
                    }`}
                  >
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="space-y-1 min-w-0">
                        <div className="flex items-center gap-2 flex-wrap">
                          <span className="font-display text-sm font-bold text-[#EEF3F9]">{s.name}</span>
                          <StatusPill tone="teal">{s.instrument}</StatusPill>
                          <StatusPill tone="gold">v{s.version_number ?? 1}</StatusPill>
                          {s.in_active_cycle && <StatusPill tone="warning">IN ACTIVE CYCLE</StatusPill>}
                        </div>
                        <p className="text-xs text-[#92A4BC]">{s.description || '—'}</p>
                        <p className="text-[11px] text-[#64768E] font-mono-num">
                          Dibuat: {fmtDate(s.created_at)} • Diperbarui: {fmtDate(s.updated_at)}
                        </p>
                      </div>

                      <StatusPill tone={s.is_active ? 'positive' : 'neutral'} dot={s.is_active}>
                        {s.is_active ? 'ENABLED' : 'DISABLED'}
                      </StatusPill>
                    </div>

                    <div className="flex flex-wrap items-center justify-end gap-2 border-t border-[rgba(148,176,212,0.1)] pt-2.5">
                      <Button
                        variant="secondary"
                        size="xs"
                        disabled={isBusyCard}
                        icon={<Pencil className="h-3 w-3 text-[#1ED3D4]" />}
                        onClick={() => startEdit(s)}
                      >
                        Edit
                      </Button>
                      <Button
                        variant="secondary"
                        size="xs"
                        disabled={isBusyCard}
                        icon={<Copy className="h-3 w-3 text-[#D8B268]" />}
                        onClick={() => void handleDuplicate(s)}
                      >
                        Duplicate
                      </Button>
                      <Button
                        variant="secondary"
                        size="xs"
                        disabled={isBusyCard}
                        icon={<Power className="h-3 w-3" />}
                        onClick={() => void handleToggleActive(s)}
                      >
                        {s.is_active ? 'Disable' : 'Enable'}
                      </Button>
                      <Button
                        variant="danger"
                        size="xs"
                        disabled={isBusyCard}
                        icon={<Trash2 className="h-3 w-3" />}
                        onClick={() => setDeleteTarget(s)}
                      >
                        Delete
                      </Button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </SurfaceCard>
      </div>

      {/* Delete Confirmation Modal */}
      <ConfirmModal
        open={Boolean(deleteTarget)}
        onClose={() => setDeleteTarget(null)}
        title="Hapus Strategi?"
        icon={<AlertTriangle className="h-5 w-5" />}
        tone="danger"
        confirmLabel="Hapus Strategi"
        loading={Boolean(actionId)}
        onConfirm={handleConfirmDelete}
      >
        <p>
          Apakah Anda yakin ingin menghapus strategi{' '}
          <strong className="text-[#F0C985]">
            {deleteTarget?.name} ({deleteTarget?.instrument} • v{deleteTarget?.version_number ?? 1})
          </strong>
          ? Tindakan ini tidak dapat dibatalkan.
        </p>
        {deleteTarget?.in_active_cycle && (
          <p className="rounded-lg border border-[#F0525A]/50 bg-[#F0525A]/12 p-2.5 font-bold text-[#F0525A]">
            STRATEGY CURRENTLY IN USE — Strategi sedang dipakai siklus aktif dan tidak akan dihapus paksa.
          </p>
        )}
      </ConfirmModal>
    </div>
  );
};
