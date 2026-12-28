import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  Calculator,
  CheckCircle2,
  ShieldAlert,
  ShieldCheck,
  ShieldOff,
  Sliders,
} from 'lucide-react';
import { dbsApi } from '../api/client';
import type { EffectiveRiskConfig, RiskOperatingMode } from '../types/api';

interface RiskLotProps {
  onGlobalRefresh: () => void;
  onNotify: (msg: string, isError?: boolean) => void;
}

const MODE_CARDS: Array<{
  mode: RiskOperatingMode;
  title: string;
  desc: string;
  behavior: string;
  banner: string;
  accentBorder: string;
  accentBg: string;
  accentText: string;
}> = [
  {
    mode: 'PROTECTED',
    title: 'PROTECTED',
    desc: 'Konfigurasi perlindungan risiko sesuai batas yang ditetapkan.',
    behavior: 'Semua batas risiko aktif penuh.',
    banner: 'PROTECTED MODE ACTIVE',
    accentBorder: 'border-[#16C784]',
    accentBg: 'bg-[#16C784]/12',
    accentText: 'text-[#16C784]',
  },
  {
    mode: 'BALANCED',
    title: 'BALANCED',
    desc: 'Preset risiko moderat yang dapat disesuaikan.',
    behavior: 'Risk 2%, Daily 5%, DD 10%, RR 2.0 (dapat diedit).',
    banner: 'BALANCED MODE ACTIVE',
    accentBorder: 'border-[#3B82F6]',
    accentBg: 'bg-[#3B82F6]/12',
    accentText: 'text-[#60A5FA]',
  },
  {
    mode: 'AGGRESSIVE',
    title: 'AGGRESSIVE',
    desc: 'Batas risiko lebih longgar untuk pengguna berpengalaman.',
    behavior: 'Batas longgar & kebijakan opsional bisa dimatikan selektif.',
    banner: 'AGGRESSIVE MODE ACTIVE — ELEVATED RISK',
    accentBorder: 'border-[#E8B85C]',
    accentBg: 'bg-[#E8B85C]/12',
    accentText: 'text-[#E8B85C]',
  },
  {
    mode: 'CUSTOM',
    title: 'CUSTOM',
    desc: 'Atur parameter risiko secara manual.',
    behavior: 'Kontrol nilai & saklar aktif/nonaktif per parameter.',
    banner: 'CUSTOM MODE ACTIVE',
    accentBorder: 'border-[#94A3B8]',
    accentBg: 'bg-[#94A3B8]/12',
    accentText: 'text-[#CBD5E1]',
  },
  {
    mode: 'OFF',
    title: 'RISK MANAGEMENT OFF',
    desc: 'Nonaktifkan seluruh batas risiko konfigurasi pada Risk Management Center.',
    behavior: 'Batas risiko strategi MATI; validasi teknis MT5 & Lock tetap aktif.',
    banner: 'RISK MANAGEMENT DISABLED',
    accentBorder: 'border-[#EA5B62]',
    accentBg: 'bg-[#EA5B62]/15',
    accentText: 'text-[#EA5B62]',
  },
];

const PARAM_EXPLANATIONS: Record<string, string> = {
  max_risk_per_trade_pct: 'Batas persentase risiko maksimal per transaksi.',
  max_daily_loss_pct: 'Batas kerugian harian sebelum entry baru diblokir.',
  max_weekly_loss_pct: 'Batas kerugian mingguan sebelum entry baru diblokir.',
  max_drawdown_pct: 'Batas drawdown ekuitas maksimum akun.',
  min_risk_reward: 'Rasio minimum imbal hasil dibanding risiko (R:R).',
  max_consecutive_losses: 'Batas jumlah loss beruntun sebelum proteksi berhenti.',
  max_spread_points: 'Batas spread broker maksimal saat eksekusi.',
  max_slippage_points: 'Toleransi slippage maksimal pada eksekusi market.',
  max_margin_usage_pct: 'Persentase penggunaan margin maksimum dari ekuitas.',
  min_margin_level_pct: 'Level margin minimum yang harus terjaga.',
  max_holding_minutes: 'Durasi maksimal penahanan posisi trading.',
};

export const RiskManagementPage: React.FC<RiskLotProps> = ({ onGlobalRefresh, onNotify }) => {
  const [riskMode, setRiskMode] = useState<RiskOperatingMode>('PROTECTED');
  const [pendingRiskMode, setPendingRiskMode] = useState<string | null>(null);
  const [activeCycleRunning, setActiveCycleRunning] = useState(false);
  const [effectiveCfg, setEffectiveCfg] = useState<EffectiveRiskConfig | null>(null);
  const [paramStates, setParamStates] = useState<Record<string, boolean>>({});
  const [form, setForm] = useState({
    min_risk_reward: '2.0',
    max_risk_per_trade_pct: '1.0',
    max_daily_loss_pct: '3.0',
    max_weekly_loss_pct: '6.0',
    max_drawdown_pct: '10.0',
    max_consecutive_losses: '3',
    max_spread_points: '35.0',
    max_slippage_points: '15.0',
    max_margin_usage_pct: '30.0',
    min_margin_level_pct: '300.0',
    max_holding_minutes: '360',
    allow_overnight: false,
    allow_weekend: false,
    news_filter_enabled: false,
    emergency_close_positions_policy: 'MANUAL_CONFIRM',
  });
  const [confirmRisk, setConfirmRisk] = useState(false);
  const [busy, setBusy] = useState(false);

  // Modals for AGGRESSIVE & OFF
  const [showAggressiveModal, setShowAggressiveModal] = useState(false);
  const [aggressiveChecked, setAggressiveChecked] = useState(false);
  const [showOffModal, setShowOffModal] = useState(false);
  const [offChecked, setOffChecked] = useState(false);

  // v2.0.4: Auto Break-Even & Trailing Stop (synced live to MT5 EA v2.0.4)
  const [autoBeEnabled, setAutoBeEnabled] = useState(false);
  const [beTriggerPct, setBeTriggerPct] = useState('50');
  const [beOffsetPts, setBeOffsetPts] = useState('5');
  const [trailingEnabled, setTrailingEnabled] = useState(false);
  const [trailingDistPts, setTrailingDistPts] = useState('250');
  const [trailingStepPts, setTrailingStepPts] = useState('50');
  const [savingProt, setSavingProt] = useState(false);

  const hydrateFromBackend = (d: Record<string, unknown>) => {
    setRiskMode(((d.risk_mode as string) || 'PROTECTED') as RiskOperatingMode);
    setPendingRiskMode((d.pending_risk_mode as string | null) ?? null);
    setActiveCycleRunning(Boolean(d.active_cycle_running));
    if (d.effective_config) {
      setEffectiveCfg(d.effective_config as EffectiveRiskConfig);
    }
    if (d.parameter_states && typeof d.parameter_states === 'object') {
      setParamStates(d.parameter_states as Record<string, boolean>);
    }
    setForm((prev) => ({
      ...prev,
      min_risk_reward: String(d.min_risk_reward ?? prev.min_risk_reward),
      max_risk_per_trade_pct: String(d.max_risk_per_trade_pct ?? prev.max_risk_per_trade_pct),
      max_daily_loss_pct: String(d.max_daily_loss_pct ?? prev.max_daily_loss_pct),
      max_weekly_loss_pct: String(d.max_weekly_loss_pct ?? prev.max_weekly_loss_pct),
      max_drawdown_pct: String(d.max_drawdown_pct ?? prev.max_drawdown_pct),
      max_consecutive_losses: String(d.max_consecutive_losses ?? prev.max_consecutive_losses),
      max_spread_points: String(d.max_spread_points ?? prev.max_spread_points),
      max_slippage_points: String(d.max_slippage_points ?? prev.max_slippage_points),
      max_margin_usage_pct: String(d.max_margin_usage_pct ?? prev.max_margin_usage_pct),
      min_margin_level_pct: String(d.min_margin_level_pct ?? prev.min_margin_level_pct),
      max_holding_minutes: String(d.max_holding_minutes ?? prev.max_holding_minutes),
      allow_overnight: Boolean(d.allow_overnight),
      allow_weekend: Boolean(d.allow_weekend),
      news_filter_enabled: Boolean(d.news_filter_enabled),
      emergency_close_positions_policy: String(d.emergency_close_positions_policy ?? 'MANUAL_CONFIRM'),
    }));
  };

  const loadSettings = async () => {
    try {
      const [d, prot] = await Promise.all([
        dbsApi.riskSettings(),
        dbsApi.positionProtection().catch(() => null),
      ]);
      hydrateFromBackend(d);
      if (prot) {
        setAutoBeEnabled(prot.auto_breakeven_enabled);
        setBeTriggerPct(String(prot.breakeven_trigger_pct));
        setBeOffsetPts(String(prot.breakeven_offset_points));
        setTrailingEnabled(prot.trailing_stop_enabled);
        setTrailingDistPts(String(prot.trailing_distance_points));
        setTrailingStepPts(String(prot.trailing_step_points));
      }
    } catch (e) {
      onNotify((e as Error).message, true);
    }
  };

  const handleSaveProtection = async (overrides?: {
    auto_breakeven_enabled?: boolean;
    trailing_stop_enabled?: boolean;
  }) => {
    setSavingProt(true);
    try {
      const nextBe = overrides?.auto_breakeven_enabled ?? autoBeEnabled;
      const nextTr = overrides?.trailing_stop_enabled ?? trailingEnabled;
      const saved = await dbsApi.updatePositionProtection({
        auto_breakeven_enabled: nextBe,
        breakeven_trigger_pct: Math.max(10, Math.min(95, Number(beTriggerPct) || 50)),
        breakeven_offset_points: Math.max(0, Math.min(200, Number(beOffsetPts) || 5)),
        trailing_stop_enabled: nextTr,
        trailing_distance_points: Math.max(20, Math.min(5000, Number(trailingDistPts) || 250)),
        trailing_step_points: Math.max(5, Math.min(1000, Number(trailingStepPts) || 50)),
      });
      setAutoBeEnabled(saved.auto_breakeven_enabled);
      setTrailingEnabled(saved.trailing_stop_enabled);
      onNotify(
        `Proteksi Posisi disimpan & disinkronkan ke MT5 EA (Auto BE: ${saved.auto_breakeven_enabled ? `ON @ ${saved.breakeven_trigger_pct}% TP` : 'OFF'}, Trailing: ${saved.trailing_stop_enabled ? `ON ${saved.trailing_distance_points} pts` : 'OFF'}).`
      );
      onGlobalRefresh();
    } catch (e) {
      onNotify((e as Error).message, true);
    } finally {
      setSavingProt(false);
    }
  };

  useEffect(() => {
    void loadSettings();
  }, []);

  const applyModeSelection = async (
    target: RiskOperatingMode,
    opts?: { applyPreset?: boolean; ackAggressive?: boolean; ackOff?: boolean }
  ) => {
    setBusy(true);
    try {
      const res = await dbsApi.selectRiskMode({
        risk_mode: target,
        apply_preset: opts?.applyPreset ?? false,
        acknowledge_aggressive: opts?.ackAggressive ?? false,
        acknowledge_off: opts?.ackOff ?? false,
        parameter_states: paramStates,
      });
      hydrateFromBackend(res);
      onGlobalRefresh();
      if (res.applied_immediately === false) {
        onNotify(
          `Siklus aktif sedang berjalan. Risk Mode ${target} dijadwalkan aktif pada batas siklus berikutnya.`
        );
      } else if (target === 'OFF') {
        onNotify('RISK MANAGEMENT DISABLED — Seluruh batas risiko konfigurasi telah dimatikan.', true);
      } else {
        onNotify(`Risk Operating Mode aktif: ${target}.`);
      }
    } catch (err) {
      onNotify((err as Error).message, true);
    } finally {
      setBusy(false);
    }
  };

  const handleCardSelect = (target: RiskOperatingMode) => {
    if (busy) return;
    if (target === 'AGGRESSIVE') {
      setAggressiveChecked(false);
      setShowAggressiveModal(true);
      return;
    }
    if (target === 'OFF') {
      setOffChecked(false);
      setShowOffModal(true);
      return;
    }
    if (target === 'BALANCED') {
      void applyModeSelection('BALANCED', { applyPreset: true });
      return;
    }
    void applyModeSelection(target);
  };

  const toggleParamState = (key: string) => {
    setParamStates((prev) => ({ ...prev, [key]: !(prev[key] ?? true) }));
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!confirmRisk) {
      onNotify('Centang konfirmasi risiko eksplisit terlebih dahulu sebelum menyimpan.', true);
      return;
    }
    setBusy(true);
    try {
      const res = await dbsApi.updateRiskSettings({
        require_stop_loss: true,
        min_risk_reward: Number(form.min_risk_reward),
        max_risk_per_trade_pct: Number(form.max_risk_per_trade_pct),
        max_daily_loss_pct: Number(form.max_daily_loss_pct),
        max_weekly_loss_pct: Number(form.max_weekly_loss_pct),
        max_drawdown_pct: Number(form.max_drawdown_pct),
        max_consecutive_losses: Number(form.max_consecutive_losses),
        max_spread_points: Number(form.max_spread_points),
        max_slippage_points: Number(form.max_slippage_points),
        max_margin_usage_pct: Number(form.max_margin_usage_pct),
        min_margin_level_pct: Number(form.min_margin_level_pct),
        max_holding_minutes: Number(form.max_holding_minutes),
        allow_overnight: form.allow_overnight,
        allow_weekend: form.allow_weekend,
        news_filter_enabled: form.news_filter_enabled,
        emergency_close_positions_policy: form.emergency_close_positions_policy,
        confirm_risk_parameters: true,
        risk_mode: riskMode,
        parameter_states: paramStates,
        acknowledge_aggressive: riskMode === 'AGGRESSIVE',
        acknowledge_off: riskMode === 'OFF',
      });
      hydrateFromBackend(res);
      onNotify(`Parameter Risk Engine (${riskMode}) tersimpan & dikonfirmasi di backend.`);
      onGlobalRefresh();
    } catch (err) {
      onNotify((err as Error).message, true);
    } finally {
      setBusy(false);
    }
  };

  const fields: Array<[keyof typeof form, string]> = [
    ['max_risk_per_trade_pct', 'Max Risk per Trade (%)'],
    ['max_daily_loss_pct', 'Daily Maximum Loss (%)'],
    ['max_weekly_loss_pct', 'Weekly Maximum Loss (%)'],
    ['max_drawdown_pct', 'Maximum Drawdown (%)'],
    ['min_risk_reward', 'Minimum Risk / Reward'],
    ['max_consecutive_losses', 'Max Consecutive Losses'],
    ['max_spread_points', 'Maximum Spread (points)'],
    ['max_slippage_points', 'Maximum Slippage (points)'],
    ['max_margin_usage_pct', 'Max Margin Usage (%)'],
    ['min_margin_level_pct', 'Min Margin Level (%)'],
    ['max_holding_minutes', 'Max Holding Time (minutes)'],
  ];

  const isOff = riskMode === 'OFF';
  const canToggleIndividual = riskMode === 'CUSTOM' || riskMode === 'AGGRESSIVE';
  const activeCardMeta = MODE_CARDS.find((c) => c.mode === riskMode) || MODE_CARDS[0];

  return (
    <div className="space-y-4">
      <div className="dbs-card-gold p-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-lg font-extrabold text-[#F0F4F8] flex items-center gap-2">
            <ShieldCheck className="h-5 w-5 text-[#D6AE63]" /> Risk Management Center
          </h1>
          <p className="text-xs text-[#8998AC]">
            Lima mode kontrol risiko yang ditegakkan oleh Backend &amp; MT5 EA. Validasi teknis broker &amp; Single Active Trade Cycle Lock selalu aktif.
          </p>
        </div>
        <span
          className={`rounded-lg border px-3 py-1 text-xs font-extrabold ${activeCardMeta.accentBorder} ${activeCardMeta.accentBg} ${activeCardMeta.accentText}`}
        >
          {activeCardMeta.banner}
        </span>
      </div>

      {/* Persistent Active Cycle Queue Notice */}
      {activeCycleRunning && pendingRiskMode && (
        <div className="rounded-xl border border-[#E8B85C]/50 bg-[#E8B85C]/12 p-3.5 text-xs text-[#F0F4F8] flex items-start gap-2.5">
          <AlertTriangle className="h-4 w-4 text-[#E8B85C] shrink-0 mt-0.5" />
          <div>
            <strong className="text-[#E8B85C]">Perubahan Mode Terjadwal ({pendingRiskMode}):</strong> Siklus trading aktif tidak diubah diam-diam. Mode baru akan diterapkan otomatis saat siklus saat ini selesai diverifikasi MT5.
          </div>
        </div>
      )}

      {/* RISK OPERATING MODE — Five Selectable Cards (Exact Section 13 Spec) */}
      <div className="dbs-card p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="font-display text-sm font-extrabold text-[#F0F4F8] tracking-wide flex items-center gap-2">
            <Sliders className="h-4 w-4 text-[#19C7C8]" /> RISK OPERATING MODE
          </h2>
          <span className="text-[11px] text-[#8998AC]">
            Mode aktif disinkronkan di Backend (Web + Android)
          </span>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-5 gap-3">
          {MODE_CARDS.map((card) => {
            const active = riskMode === card.mode;
            const queued = pendingRiskMode === card.mode;
            return (
              <div
                key={card.mode}
                className={`rounded-xl border p-3.5 flex flex-col justify-between gap-3 transition ${
                  active
                    ? `${card.accentBorder} ${card.accentBg}`
                    : 'border-[rgba(145,170,200,0.16)] bg-[#0B1422] hover:border-[rgba(145,170,200,0.35)]'
                }`}
              >
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between gap-1.5">
                    <span className={`font-display text-xs font-extrabold ${card.accentText}`}>
                      {card.title}
                    </span>
                    {active && (
                      <span className={`inline-flex items-center gap-0.5 text-[10px] font-bold ${card.accentText}`}>
                        <CheckCircle2 className="h-3 w-3" /> AKTIF
                      </span>
                    )}
                    {!active && queued && (
                      <span className="text-[10px] font-bold text-[#E8B85C]">NEXT</span>
                    )}
                  </div>
                  <p className="text-[11px] text-[#F0F4F8] leading-snug">{card.desc}</p>
                  <p className="text-[10px] text-[#8998AC] leading-snug">{card.behavior}</p>
                </div>

                <button
                  type="button"
                  disabled={busy || active}
                  onClick={() => handleCardSelect(card.mode)}
                  className={`w-full rounded-lg py-1.5 text-[11px] font-bold border transition ${
                    active
                      ? 'border-transparent bg-[#070D17]/50 text-[#8998AC] cursor-default'
                      : `${card.accentBorder} ${card.accentBg} ${card.accentText} hover:opacity-90 disabled:opacity-50`
                  }`}
                >
                  {active ? 'Mode Aktif' : card.mode === 'OFF' ? 'Matikan Risk' : `Pilih ${card.title}`}
                </button>
              </div>
            );
          })}
        </div>

        {/* Effective Configuration Explainability Summary */}
        {effectiveCfg && (
          <div className="rounded-xl border border-[rgba(145,170,200,0.14)] bg-[#070D17] p-3 text-[11px] grid grid-cols-1 md:grid-cols-3 gap-3">
            <div>
              <p className="font-bold text-[#16C784] mb-1">
                Kebijakan Risiko Aktif ({effectiveCfg.enabled_policies.length})
              </p>
              <p className="text-[#8998AC]">
                {effectiveCfg.enabled_policies.length > 0
                  ? effectiveCfg.enabled_policies.join(', ')
                  : 'NONE — RISK MANAGEMENT CHECKS DISABLED BY USER'}
              </p>
            </div>
            <div>
              <p className="font-bold text-[#EA5B62] mb-1">
                Kebijakan Dinonaktifkan ({effectiveCfg.disabled_policies.length})
              </p>
              <p className="text-[#8998AC]">
                {effectiveCfg.disabled_policies.length > 0
                  ? effectiveCfg.disabled_policies.join(', ')
                  : 'Tidak ada (semua batas aktif)'}
              </p>
            </div>
            <div>
              <p className="font-bold text-[#19C7C8] mb-1">
                Proteksi Teknis Wajib Selalu Aktif ({effectiveCfg.mandatory_protections.length})
              </p>
              <p className="text-[#8998AC]">
                HMAC Auth, Simbol Eksak, Presisi &amp; Step Lot Broker, Margin Broker, Stops Level, Data Freshness, Single Active Trade Cycle Lock, Audit Log.
              </p>
            </div>
          </div>
        )}
      </div>

      {/* Risk Parameter Configuration Form */}
      <form onSubmit={handleSave} className="dbs-card p-5 space-y-4">
        {isOff && (
          <div className="rounded-xl border border-[#EA5B62]/60 bg-[#EA5B62]/12 p-3 text-xs text-[#F0F4F8] flex items-center gap-2.5">
            <ShieldOff className="h-4 w-4 text-[#EA5B62] shrink-0" />
            <span>
              <strong className="text-[#EA5B62]">RISK MANAGEMENT CHECKS DISABLED BY USER.</strong> Nilai parameter di bawah tidak ditegakkan selama mode OFF aktif. Pilih PROTECTED / BALANCED / CUSTOM untuk mengaktifkan kembali.
            </span>
          </div>
        )}

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3.5 text-xs">
          {fields.map(([key, label]) => {
            const paramKey = String(key);
            const isEnabled = isOff ? false : (paramStates[paramKey] ?? true);
            return (
              <div
                key={key}
                className={`rounded-xl border p-3 space-y-1.5 ${
                  isEnabled
                    ? 'border-[rgba(145,170,200,0.16)] bg-[#0B1422]'
                    : 'border-[#EA5B62]/30 bg-[#0B1422]/60 opacity-75'
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <label className="font-semibold text-[#F0F4F8]">{label}</label>
                  {canToggleIndividual ? (
                    <button
                      type="button"
                      onClick={() => toggleParamState(paramKey)}
                      className={`rounded px-2 py-0.5 text-[10px] font-bold ${
                        isEnabled
                          ? 'bg-[#16C784]/20 text-[#16C784]'
                          : 'bg-[#EA5B62]/20 text-[#EA5B62]'
                      }`}
                    >
                      {isEnabled ? 'ON' : 'OFF'}
                    </button>
                  ) : (
                    <span
                      className={`text-[10px] font-bold ${
                        isEnabled ? 'text-[#16C784]' : 'text-[#EA5B62]'
                      }`}
                    >
                      {isEnabled ? 'ACTIVE' : 'DISABLED'}
                    </span>
                  )}
                </div>
                <input
                  type="number"
                  step="any"
                  required
                  disabled={isOff}
                  value={String(form[key])}
                  onChange={(e) => setForm((p) => ({ ...p, [key]: e.target.value }))}
                  className="w-full rounded-lg border border-[rgba(145,170,200,0.2)] bg-[#070D17] px-3 py-1.5 text-[#F0F4F8] tabular-nums disabled:opacity-50"
                />
                <p className="text-[10px] text-[#8998AC]">{PARAM_EXPLANATIONS[paramKey]}</p>
              </div>
            );
          })}
        </div>

        <div className="flex flex-wrap gap-5 pt-2 text-xs text-[#F0F4F8]">
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              disabled={isOff}
              checked={form.allow_overnight}
              onChange={(e) => setForm((p) => ({ ...p, allow_overnight: e.target.checked }))}
            />
            Izinkan Overnight Holding
          </label>
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              disabled={isOff}
              checked={form.allow_weekend}
              onChange={(e) => setForm((p) => ({ ...p, allow_weekend: e.target.checked }))}
            />
            Izinkan Weekend Trading
          </label>
        </div>

        <label className="flex items-center gap-2.5 rounded-xl border border-[#D6AE63]/40 bg-[#D6AE63]/10 p-3 text-xs text-[#F0F4F8]">
          <input
            type="checkbox"
            checked={confirmRisk}
            onChange={(e) => setConfirmRisk(e.target.checked)}
          />
          Saya telah memverifikasi seluruh batas risiko sesuai modal akun dan spesifikasi broker MT5.
        </label>

        <button
          type="submit"
          disabled={busy || !confirmRisk}
          className="rounded-xl bg-[#D6AE63] px-5 py-2.5 text-xs font-extrabold text-[#070D17] hover:bg-[#D6AE63]/90 disabled:opacity-45"
        >
          {busy ? 'Menyimpan...' : `Konfirmasi & Simpan Risk Settings (${riskMode})`}
        </button>
      </form>

      {/* v2.0.4: Auto Break-Even (50% toward TP) & Trailing Stop Card (Independent ON/OFF Toggles) */}
      <div className="dbs-card p-5 space-y-4 border-[#19C7C8]/30">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="font-display text-sm font-extrabold text-[#19C7C8] flex items-center gap-2">
              <ShieldCheck className="h-4 w-4 text-[#16C784]" /> Auto Break-Even &amp; Trailing Stop (MT5 EA v2.0.4)
            </h2>
            <p className="text-[11px] text-[#8998AC]">
              Menggeser SL otomatis ke titik Entry (BEP) saat profit mencapai target % menuju TP, dan mengunci profit dengan Trailing Stop. Disinkronkan ke MT5 VPS setiap 10 detik.
            </p>
          </div>
          <div className="flex items-center gap-2 text-[11px] font-bold">
            <span
              className={`rounded-lg border px-2.5 py-1 ${
                autoBeEnabled
                  ? 'border-[#16C784]/50 bg-[#16C784]/15 text-[#16C784]'
                  : 'border-[rgba(145,170,200,0.2)] bg-[#0B1422] text-[#8998AC]'
              }`}
            >
              Auto BE: {autoBeEnabled ? `ON (${beTriggerPct}% TP)` : 'OFF'}
            </span>
            <span
              className={`rounded-lg border px-2.5 py-1 ${
                trailingEnabled
                  ? 'border-[#D6AE63]/50 bg-[#D6AE63]/15 text-[#D6AE63]'
                  : 'border-[rgba(145,170,200,0.2)] bg-[#0B1422] text-[#8998AC]'
              }`}
            >
              Trailing: {trailingEnabled ? `ON (${trailingDistPts} pts)` : 'OFF'}
            </span>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
          {/* Auto Break-Even Panel */}
          <div className="rounded-xl border border-[rgba(145,170,200,0.16)] bg-[#0B1422] p-4 space-y-3">
            <div className="flex items-center justify-between gap-2">
              <div>
                <p className="font-bold text-[#F0F4F8]">Auto Break-Even (BEP)</p>
                <p className="text-[11px] text-[#8998AC]">Geser SL ke Entry begitu profit mencapai % target TP</p>
              </div>
              <button
                type="button"
                disabled={savingProt}
                onClick={() => void handleSaveProtection({ auto_breakeven_enabled: !autoBeEnabled })}
                className={`rounded-lg px-3 py-1.5 text-xs font-extrabold border transition ${
                  autoBeEnabled
                    ? 'border-[#16C784] bg-[#16C784]/20 text-[#16C784]'
                    : 'border-[rgba(145,170,200,0.25)] bg-[#070D17] text-[#8998AC]'
                }`}
              >
                {autoBeEnabled ? 'ON' : 'OFF'}
              </button>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-[11px] text-[#8998AC] mb-1">Trigger Profit (% ke TP)</label>
                <input
                  type="number"
                  min={10}
                  max={95}
                  value={beTriggerPct}
                  onChange={(e) => setBeTriggerPct(e.target.value)}
                  className="w-full rounded-lg border border-[rgba(145,170,200,0.2)] bg-[#070D17] px-3 py-1.5 text-[#F0F4F8] tabular-nums"
                />
              </div>
              <div>
                <label className="block text-[11px] text-[#8998AC] mb-1">Buffer Offset BEP (pts)</label>
                <input
                  type="number"
                  min={0}
                  max={200}
                  value={beOffsetPts}
                  onChange={(e) => setBeOffsetPts(e.target.value)}
                  className="w-full rounded-lg border border-[rgba(145,170,200,0.2)] bg-[#070D17] px-3 py-1.5 text-[#F0F4F8] tabular-nums"
                />
              </div>
            </div>
          </div>

          {/* Trailing Stop Panel */}
          <div className="rounded-xl border border-[rgba(145,170,200,0.16)] bg-[#0B1422] p-4 space-y-3">
            <div className="flex items-center justify-between gap-2">
              <div>
                <p className="font-bold text-[#F0F4F8]">Trailing Stop Otomatis</p>
                <p className="text-[11px] text-[#8998AC]">Kunci profit bertahap saat harga terus bergerak searah</p>
              </div>
              <button
                type="button"
                disabled={savingProt}
                onClick={() => void handleSaveProtection({ trailing_stop_enabled: !trailingEnabled })}
                className={`rounded-lg px-3 py-1.5 text-xs font-extrabold border transition ${
                  trailingEnabled
                    ? 'border-[#D6AE63] bg-[#D6AE63]/20 text-[#D6AE63]'
                    : 'border-[rgba(145,170,200,0.25)] bg-[#070D17] text-[#8998AC]'
                }`}
              >
                {trailingEnabled ? 'ON' : 'OFF'}
              </button>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-[11px] text-[#8998AC] mb-1">Jarak Trailing (pts)</label>
                <input
                  type="number"
                  min={20}
                  max={5000}
                  value={trailingDistPts}
                  onChange={(e) => setTrailingDistPts(e.target.value)}
                  className="w-full rounded-lg border border-[rgba(145,170,200,0.2)] bg-[#070D17] px-3 py-1.5 text-[#F0F4F8] tabular-nums"
                />
              </div>
              <div>
                <label className="block text-[11px] text-[#8998AC] mb-1">Step Pergerakan (pts)</label>
                <input
                  type="number"
                  min={5}
                  max={1000}
                  value={trailingStepPts}
                  onChange={(e) => setTrailingStepPts(e.target.value)}
                  className="w-full rounded-lg border border-[rgba(145,170,200,0.2)] bg-[#070D17] px-3 py-1.5 text-[#F0F4F8] tabular-nums"
                />
              </div>
            </div>
          </div>
        </div>

        <button
          type="button"
          disabled={savingProt}
          onClick={() => void handleSaveProtection()}
          className="rounded-xl bg-[#19C7C8] px-5 py-2 text-xs font-extrabold text-[#070D17] hover:bg-[#19C7C8]/90 disabled:opacity-50"
        >
          {savingProt ? 'Menyimpan...' : 'Simpan Pengaturan Auto BE & Trailing Stop'}
        </button>
      </div>

      {/* Aggressive Mode Confirmation Modal (Exact Section 10.1 Spec) */}
      {showAggressiveModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4">
          <div className="w-full max-w-md rounded-2xl border border-[#E8B85C]/60 bg-[#0B1422] p-5 space-y-4 shadow-2xl">
            <div className="flex items-start gap-3">
              <div className="rounded-xl bg-[#E8B85C]/15 p-2.5 text-[#E8B85C]">
                <ShieldAlert className="h-5 w-5" />
              </div>
              <div className="space-y-1.5">
                <h3 className="font-display text-base font-extrabold text-[#E8B85C]">
                  Aktifkan Aggressive Mode?
                </h3>
                <p className="text-xs text-[#B7C4D6] leading-relaxed">
                  Mode ini melonggarkan sejumlah batas risiko trading. Potensi kerugian dapat meningkat secara signifikan dan dapat menyebabkan kehilangan sebagian besar atau seluruh modal trading.
                </p>
              </div>
            </div>
            <label className="flex items-start gap-2.5 rounded-xl border border-[#E8B85C]/40 bg-[#E8B85C]/10 p-3 text-xs text-[#F0F4F8] cursor-pointer">
              <input
                type="checkbox"
                checked={aggressiveChecked}
                onChange={(e) => setAggressiveChecked(e.target.checked)}
                className="mt-0.5 accent-[#E8B85C]"
              />
              <span>
                Saya memahami risiko dan bertanggung jawab atas konfigurasi trading yang saya aktifkan.
              </span>
            </label>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setShowAggressiveModal(false)}
                className="rounded-xl border border-[rgba(145,170,200,0.25)] bg-[#070D17] px-4 py-2 text-xs font-bold text-[#F0F4F8]"
              >
                Batal
              </button>
              <button
                type="button"
                disabled={!aggressiveChecked || busy}
                onClick={async () => {
                  await applyModeSelection('AGGRESSIVE', { ackAggressive: true });
                  setShowAggressiveModal(false);
                }}
                className="rounded-xl bg-[#E8B85C] px-4 py-2 text-xs font-extrabold text-[#070D17] hover:bg-[#E8B85C]/90 disabled:opacity-45"
              >
                Aktifkan Aggressive Mode
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Risk Management OFF Confirmation Modal (Exact Section 12.3 Spec) */}
      {showOffModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4">
          <div className="w-full max-w-md rounded-2xl border-2 border-[#EA5B62] bg-[#0B1422] p-5 space-y-4 shadow-2xl">
            <div className="flex items-start gap-3">
              <div className="rounded-xl bg-[#EA5B62]/20 p-2.5 text-[#EA5B62]">
                <ShieldOff className="h-5 w-5" />
              </div>
              <div className="space-y-1.5">
                <h3 className="font-display text-base font-extrabold text-[#EA5B62]">
                  Matikan Risk Management?
                </h3>
                <p className="text-xs text-[#F0F4F8] leading-relaxed">
                  Anda akan menonaktifkan seluruh batas risiko trading yang dapat dikonfigurasi pada Risk Management Center.
                </p>
                <p className="text-xs text-[#B7C4D6] leading-relaxed">
                  Order dapat berjalan tanpa batas risiko strategi yang biasa Anda tetapkan. Kerugian dapat meningkat secara signifikan dan Anda berisiko kehilangan sebagian besar atau seluruh modal trading. Pastikan Anda memahami konsekuensinya sebelum melanjutkan.
                </p>
              </div>
            </div>
            <label className="flex items-start gap-2.5 rounded-xl border border-[#EA5B62]/50 bg-[#EA5B62]/12 p-3 text-xs text-[#F0F4F8] cursor-pointer">
              <input
                type="checkbox"
                checked={offChecked}
                onChange={(e) => setOffChecked(e.target.checked)}
                className="mt-0.5 accent-[#EA5B62]"
              />
              <span>
                Saya memahami bahwa Risk Management OFF menonaktifkan batas risiko yang dapat dikonfigurasi dan saya bertanggung jawab atas keputusan ini.
              </span>
            </label>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setShowOffModal(false)}
                className="rounded-xl border border-[rgba(145,170,200,0.25)] bg-[#070D17] px-4 py-2 text-xs font-bold text-[#F0F4F8]"
              >
                Batal
              </button>
              <button
                type="button"
                disabled={!offChecked || busy}
                onClick={async () => {
                  await applyModeSelection('OFF', { ackOff: true });
                  setShowOffModal(false);
                }}
                className="rounded-xl bg-[#EA5B62] px-4 py-2 text-xs font-extrabold text-white hover:bg-[#EA5B62]/90 disabled:opacity-45"
              >
                Disable Risk Management
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

export const LotManagementPage: React.FC<RiskLotProps> = ({ onGlobalRefresh, onNotify }) => {
  const [lotMode, setLotMode] = useState<'MANUAL' | 'AUTO'>('MANUAL');
  const [manualLot, setManualLot] = useState('0.01');
  const [autoBasis, setAutoBasis] = useState<'EQUITY' | 'BALANCE'>('EQUITY');
  const [autoRiskPct, setAutoRiskPct] = useState('1.0');
  const [previewEntry, setPreviewEntry] = useState('2650');
  const [previewSl, setPreviewSl] = useState('2645');
  const [previewResult, setPreviewResult] = useState<Record<string, unknown> | null>(null);
  const [busy, setBusy] = useState(false);

  const loadLot = async (entry?: number, sl?: number) => {
    try {
      const d = await dbsApi.lotSettings(entry, sl);
      setLotMode((String(d.lot_mode || 'MANUAL') as 'MANUAL' | 'AUTO'));
      if (d.manual_lot_size != null) setManualLot(String(d.manual_lot_size));
      setAutoBasis((String(d.auto_lot_basis || 'EQUITY') as 'EQUITY' | 'BALANCE'));
      if (d.auto_risk_percent != null) setAutoRiskPct(String(d.auto_risk_percent));
      if (d.preview) setPreviewResult(d.preview as Record<string, unknown>);
    } catch (err) {
      onNotify((err as Error).message, true);
    }
  };

  useEffect(() => {
    void loadLot();
  }, []);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      await dbsApi.updateLotSettings({
        lot_mode: lotMode,
        manual_lot_size: lotMode === 'MANUAL' ? Number(manualLot) : null,
        auto_lot_basis: autoBasis,
        auto_risk_percent: lotMode === 'AUTO' ? Number(autoRiskPct) : null,
        confirm_lot_parameters: true,
      });
      onNotify('Pengaturan Lot tersimpan & divalidasi terhadap spesifikasi broker MT5.');
      onGlobalRefresh();
      await loadLot(Number(previewEntry), Number(previewSl));
    } catch (err) {
      onNotify((err as Error).message, true);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="dbs-card-gold p-4">
        <h1 className="font-display text-lg font-extrabold text-[#F0F4F8] flex items-center gap-2">
          <Calculator className="h-5 w-5 text-[#19C7C8]" /> Lot Management & Broker-Spec Calculator
        </h1>
        <p className="text-xs text-[#8998AC]">
          Manual Lot tidak pernah diubah oleh AI dan tidak pernah dibulatkan diam-diam. Auto Lot memakai tick size/value & contract size aktual dari MT5.
        </p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <form onSubmit={handleSave} className="lg:col-span-6 dbs-card p-5 space-y-4">
          <div className="flex gap-2">
            {(['MANUAL', 'AUTO'] as const).map((m) => (
              <button
                key={m}
                type="button"
                onClick={() => setLotMode(m)}
                className={`flex-1 rounded-xl py-2 text-xs font-bold border transition ${
                  lotMode === m
                    ? 'border-[#19C7C8] bg-[#19C7C8]/15 text-[#19C7C8]'
                    : 'border-[rgba(145,170,200,0.16)] bg-[#0B1422] text-[#8998AC]'
                }`}
              >
                {m} LOT
              </button>
            ))}
          </div>

          {lotMode === 'MANUAL' ? (
            <div className="space-y-3 text-xs">
              <div className="flex flex-wrap gap-2">
                {['0.01', '0.02', '0.05', '0.10'].map((preset) => (
                  <button
                    key={preset}
                    type="button"
                    onClick={() => setManualLot(preset)}
                    className={`rounded-lg px-3 py-1.5 font-bold border tabular-nums ${
                      manualLot === preset
                        ? 'border-[#D6AE63] bg-[#D6AE63]/20 text-[#D6AE63]'
                        : 'border-[rgba(145,170,200,0.16)] bg-[#0B1422] text-[#8998AC]'
                    }`}
                  >
                    {preset}
                  </button>
                ))}
              </div>
              <div>
                <label className="block text-[#8998AC] mb-1">Custom Manual Lot</label>
                <input
                  type="number"
                  step="0.01"
                  required
                  value={manualLot}
                  onChange={(e) => setManualLot(e.target.value)}
                  className="w-full rounded-xl border border-[rgba(145,170,200,0.2)] bg-[#070D17] px-3 py-2 text-[#F0F4F8] tabular-nums"
                />
              </div>
            </div>
          ) : (
            <div className="space-y-3 text-xs">
              <div className="flex gap-2">
                {(['EQUITY', 'BALANCE'] as const).map((b) => (
                  <button
                    key={b}
                    type="button"
                    onClick={() => setAutoBasis(b)}
                    className={`flex-1 rounded-lg py-1.5 font-bold border ${
                      autoBasis === b
                        ? 'border-[#D6AE63] bg-[#D6AE63]/20 text-[#D6AE63]'
                        : 'border-[rgba(145,170,200,0.16)] bg-[#0B1422] text-[#8998AC]'
                    }`}
                  >
                    {b}
                  </button>
                ))}
              </div>
              <div>
                <label className="block text-[#8998AC] mb-1">Risk Percentage per Trade (%)</label>
                <input
                  type="number"
                  step="0.1"
                  required
                  value={autoRiskPct}
                  onChange={(e) => setAutoRiskPct(e.target.value)}
                  className="w-full rounded-xl border border-[rgba(145,170,200,0.2)] bg-[#070D17] px-3 py-2 text-[#F0F4F8] tabular-nums"
                />
              </div>
            </div>
          )}

          <button
            type="submit"
            disabled={busy}
            className="w-full rounded-xl bg-[#19C7C8] py-2.5 text-xs font-extrabold text-[#070D17] hover:bg-[#19C7C8]/90 disabled:opacity-50"
          >
            {busy ? 'Memvalidasi...' : 'Konfirmasi & Simpan Lot Settings'}
          </button>
        </form>

        <div className="lg:col-span-6 dbs-card p-5 space-y-3 text-xs">
          <h2 className="font-display text-sm font-bold text-[#D6AE63]">
            Simulasi Kalkulasi Risiko & Margin (Broker Specs MT5)
          </h2>
          <div className="grid grid-cols-2 gap-2.5">
            <div>
              <label className="block text-[#8998AC] mb-1">Contoh Entry Price</label>
              <input
                type="number"
                step="0.01"
                value={previewEntry}
                onChange={(e) => setPreviewEntry(e.target.value)}
                className="w-full rounded-xl border border-[rgba(145,170,200,0.2)] bg-[#070D17] px-3 py-2 text-[#F0F4F8] tabular-nums"
              />
            </div>
            <div>
              <label className="block text-[#8998AC] mb-1">Contoh Stop Loss</label>
              <input
                type="number"
                step="0.01"
                value={previewSl}
                onChange={(e) => setPreviewSl(e.target.value)}
                className="w-full rounded-xl border border-[rgba(145,170,200,0.2)] bg-[#070D17] px-3 py-2 text-[#F0F4F8] tabular-nums"
              />
            </div>
          </div>
          <button
            type="button"
            onClick={() => loadLot(Number(previewEntry), Number(previewSl))}
            className="rounded-xl border border-[#19C7C8]/45 bg-[#0B1422] px-4 py-2 font-bold text-[#19C7C8]"
          >
            Hitung Estimasi dari Backend
          </button>

          {previewResult && (
            <div className="rounded-xl border border-[rgba(145,170,200,0.16)] bg-[#0B1422] p-3.5 space-y-1.5 tabular-nums">
              <div className="flex justify-between">
                <span className="text-[#8998AC]">Status Validasi</span>
                <span className={previewResult.valid ? 'text-[#16C784] font-bold' : 'text-[#EA5B62] font-bold'}>
                  {previewResult.valid ? 'VALID' : 'REJECTED'}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-[#8998AC]">Calculated Lot</span>
                <span className="font-bold text-[#F0F4F8]">{String(previewResult.calculated_lot ?? '—')}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-[#8998AC]">Estimated Risk ($)</span>
                <span className="text-[#E8B85C]">
                  {previewResult.estimated_risk_amount != null ? `$${String(previewResult.estimated_risk_amount)}` : '—'}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-[#8998AC]">Estimated Risk (%)</span>
                <span className="text-[#E8B85C]">
                  {previewResult.estimated_risk_percent != null ? `${String(previewResult.estimated_risk_percent)}%` : '—'}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-[#8998AC]">Estimated Margin</span>
                <span className="text-[#F0F4F8]">
                  {previewResult.estimated_margin != null ? `$${String(previewResult.estimated_margin)}` : '—'}
                </span>
              </div>
              {Array.isArray(previewResult.rejection_reasons) && previewResult.rejection_reasons.length > 0 && (
                <p className="text-[#EA5B62] pt-1">
                  Alasan: {(previewResult.rejection_reasons as string[]).join('; ')}
                </p>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
