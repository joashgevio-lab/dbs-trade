import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  ClipboardList,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  ShieldOff,
  Sliders,
} from 'lucide-react';
import { dbsApi } from '../api/client';
import type { EffectiveRiskConfig, RiskOperatingMode } from '../types/api';
import {
  AlertBanner,
  Button,
  ConfirmModal,
  EmptyState,
  FieldLabel,
  HeroBanner,
  InstitutionalSwitch,
  PageSkeleton,
  SectionHeader,
  SegmentedTabs,
  StatusPill,
  SurfaceCard,
  TextInput,
} from '../components/ui';

export interface RiskLotProps {
  onGlobalRefresh: () => void;
  onNotify: (msg: string, isError?: boolean) => void;
}

type RiskTab = 'modes' | 'protection' | 'audit';

const MODE_CARDS: Array<{
  mode: RiskOperatingMode;
  title: string;
  desc: string;
  behavior: string;
  banner: string;
  tone: 'positive' | 'teal' | 'warning' | 'neutral' | 'negative';
  borderCls: string;
  bgCls: string;
}> = [
  {
    mode: 'PROTECTED',
    title: 'PROTECTED',
    desc: 'Perlindungan risiko ketat sesuai batas yang ditetapkan.',
    behavior: 'Semua batas risiko aktif penuh.',
    banner: 'PROTECTED MODE ACTIVE',
    tone: 'positive',
    borderCls: 'border-[#16C784]',
    bgCls: 'bg-[#16C784]/12',
  },
  {
    mode: 'BALANCED',
    title: 'BALANCED',
    desc: 'Preset risiko moderat yang dapat disesuaikan.',
    behavior: 'Risk 2%, Daily 5%, DD 10%, RR 2.0 (dapat diedit).',
    banner: 'BALANCED MODE ACTIVE',
    tone: 'teal',
    borderCls: 'border-[#1ED3D4]',
    bgCls: 'bg-[#1E3D34]/45',
  },
  {
    mode: 'AGGRESSIVE',
    title: 'AGGRESSIVE',
    desc: 'Batas risiko lebih longgar untuk pengguna berpengalaman.',
    behavior: 'Batas longgar & aturan opsional dapat dimatikan selektif.',
    banner: 'AGGRESSIVE MODE — ELEVATED RISK',
    tone: 'warning',
    borderCls: 'border-[#F0B949]',
    bgCls: 'bg-[#F0B949]/12',
  },
  {
    mode: 'CUSTOM',
    title: 'CUSTOM',
    desc: 'Atur setiap parameter risiko & saklar secara manual.',
    behavior: 'Kontrol nilai & ON/OFF per parameter.',
    banner: 'CUSTOM MODE ACTIVE',
    tone: 'neutral',
    borderCls: 'border-[#D8B268]',
    bgCls: 'bg-[#D8B268]/12',
  },
  {
    mode: 'OFF',
    title: 'RISK MANAGEMENT OFF',
    desc: 'Nonaktifkan seluruh batas risiko konfigurasi pada Risk Center.',
    behavior: 'Batas risiko strategi MATI; validasi teknis MT5 & Lock tetap aktif.',
    banner: 'RISK MANAGEMENT DISABLED',
    tone: 'negative',
    borderCls: 'border-[#F0525A]',
    bgCls: 'bg-[#F0525A]/14',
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
  const [activeTab, setActiveTab] = useState<RiskTab>('modes');
  const [loading, setLoading] = useState(true);
  const [riskMode, setRiskMode] = useState<RiskOperatingMode>('PROTECTED');
  const [pendingRiskMode, setPendingRiskMode] = useState<string | null>(null);
  const [activeCycleRunning, setActiveCycleRunning] = useState(false);
  const [effectiveCfg, setEffectiveCfg] = useState<EffectiveRiskConfig | null>(null);
  const [paramStates, setParamStates] = useState<Record<string, boolean>>({});
  const [auditLogs, setAuditLogs] = useState<Array<Record<string, unknown>>>([]);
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

  // Auto Break-Even & Trailing Stop (synced live to MT5 EA)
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
    if (d.effective_config) setEffectiveCfg(d.effective_config as EffectiveRiskConfig);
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
      emergency_close_positions_policy: String(
        d.emergency_close_positions_policy ?? 'MANUAL_CONFIRM'
      ),
    }));
  };

  const loadSettings = async () => {
    try {
      const [d, prot, audits] = await Promise.all([
        dbsApi.riskSettings(),
        dbsApi.positionProtection().catch(() => null),
        dbsApi.riskAudit().catch(() => [] as Array<Record<string, unknown>>),
      ]);
      hydrateFromBackend(d);
      setAuditLogs(audits);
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
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadSettings();
  }, []);

  const handleSaveProtection = async (overrides?: {
    auto_breakeven_enabled?: boolean;
    trailing_stop_enabled?: boolean;
  }) => {
    if (savingProt) return;
    setSavingProt(true);
    try {
      const nextBe = overrides?.auto_breakeven_enabled ?? autoBeEnabled;
      const nextTr = overrides?.trailing_stop_enabled ?? trailingEnabled;
      const parsedTrigger = Number(beTriggerPct);
      const parsedOffset = Number(beOffsetPts);
      const parsedTrailDist = Number(trailingDistPts);
      const parsedTrailStep = Number(trailingStepPts);
      const saved = await dbsApi.updatePositionProtection({
        auto_breakeven_enabled: nextBe,
        breakeven_trigger_pct: Number.isFinite(parsedTrigger) ? Math.max(10, Math.min(95, parsedTrigger)) : 50,
        // BUG-013: Preserve explicit 0 offset (do not coerce 0 -> 5 via ||)
        breakeven_offset_points: Number.isFinite(parsedOffset) ? Math.max(0, Math.min(200, parsedOffset)) : 5,
        trailing_stop_enabled: nextTr,
        trailing_distance_points: Number.isFinite(parsedTrailDist) ? Math.max(20, Math.min(5000, parsedTrailDist)) : 250,
        trailing_step_points: Number.isFinite(parsedTrailStep) ? Math.max(5, Math.min(1000, parsedTrailStep)) : 50,
      });
      setAutoBeEnabled(saved.auto_breakeven_enabled);
      setTrailingEnabled(saved.trailing_stop_enabled);
      onNotify(
        `Proteksi Posisi disimpan & disinkronkan ke MT5 EA (Auto BE: ${
          saved.auto_breakeven_enabled ? `ON @ ${saved.breakeven_trigger_pct}% TP` : 'OFF'
        }, Trailing: ${
          saved.trailing_stop_enabled ? `ON ${saved.trailing_distance_points} pts` : 'OFF'
        }).`
      );
      onGlobalRefresh();
    } catch (e) {
      onNotify((e as Error).message, true);
    } finally {
      setSavingProt(false);
    }
  };

  const applyModeSelection = async (
    target: RiskOperatingMode,
    opts?: { applyPreset?: boolean; ackAggressive?: boolean; ackOff?: boolean }
  ) => {
    if (busy) return;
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
      const audits = await dbsApi.riskAudit().catch(() => auditLogs);
      setAuditLogs(audits);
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
    if (busy) return;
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
      const audits = await dbsApi.riskAudit().catch(() => auditLogs);
      setAuditLogs(audits);
      onNotify(`Parameter Risk Engine (${riskMode}) tersimpan & dikonfirmasi di backend.`);
      onGlobalRefresh();
    } catch (err) {
      onNotify((err as Error).message, true);
    } finally {
      setBusy(false);
    }
  };

  if (loading) {
    return <PageSkeleton cards={5} />;
  }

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
      <HeroBanner
        icon={<ShieldCheck className="h-5 w-5" />}
        title="Risk Management Center"
        subtitle="Lima mode kontrol risiko backend + Auto Break-Even & Trailing Stop MT5 EA + Risk Audit Log."
        actions={
          <div className="flex flex-wrap gap-2">
            <StatusPill tone={activeCardMeta.tone} dot>
              {activeCardMeta.banner}
            </StatusPill>
            <StatusPill tone={autoBeEnabled ? 'positive' : 'neutral'}>
              Auto BE: {autoBeEnabled ? `${beTriggerPct}% TP` : 'OFF'}
            </StatusPill>
            <StatusPill tone={trailingEnabled ? 'gold' : 'neutral'}>
              Trailing: {trailingEnabled ? `${trailingDistPts} pts` : 'OFF'}
            </StatusPill>
          </div>
        }
      />

      {activeCycleRunning && pendingRiskMode && (
        <AlertBanner
          tone="warning"
          icon={<AlertTriangle className="h-4 w-4" />}
          title={`Perubahan Mode Terjadwal (${pendingRiskMode})`}
        >
          Siklus trading aktif tidak diubah diam-diam. Mode baru diterapkan otomatis saat siklus selesai diverifikasi MT5.
        </AlertBanner>
      )}

      {/* 3 Segmented Tabs */}
      <SegmentedTabs
        activeId={activeTab}
        onChange={setActiveTab}
        items={[
          {
            id: 'modes',
            label: 'Risk Mode & Limits',
            icon: <Sliders className="h-3.5 w-3.5" />,
            statusDot: isOff ? 'negative' : riskMode === 'AGGRESSIVE' ? 'warning' : 'positive',
          },
          {
            id: 'protection',
            label: 'Auto Protection (BE/Trailing)',
            icon: <ShieldCheck className="h-3.5 w-3.5" />,
            statusDot: autoBeEnabled || trailingEnabled ? 'positive' : undefined,
          },
          {
            id: 'audit',
            label: 'Risk Audit Log',
            icon: <ClipboardList className="h-3.5 w-3.5" />,
            badge: auditLogs.length,
          },
        ]}
      />

      {/* TAB 1: RISK MODE & LIMITS */}
      {activeTab === 'modes' && (
        <div className="space-y-4">
          <SurfaceCard padding="md" className="space-y-3.5">
            <SectionHeader
              icon={<Sliders className="h-4 w-4" />}
              title="Risk Operating Mode"
              subtitle="Mode aktif disinkronkan di Backend (Web + Android)."
            />

            <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-5 gap-3">
              {MODE_CARDS.map((card) => {
                const active = riskMode === card.mode;
                const queued = pendingRiskMode === card.mode;
                return (
                  <div
                    key={card.mode}
                    className={`rounded-xl border p-3.5 flex flex-col justify-between gap-3 transition ${
                      active
                        ? `${card.borderCls} ${card.bgCls}`
                        : 'border-[rgba(148,176,212,0.14)] bg-[#070D18] hover:border-[rgba(148,176,212,0.32)]'
                    }`}
                  >
                    <div className="space-y-1.5">
                      <div className="flex items-center justify-between gap-1.5">
                        <span className="font-display text-xs font-extrabold text-[#EEF3F9]">
                          {card.title}
                        </span>
                        {active && (
                          <StatusPill tone={card.tone} icon={<CheckCircle2 className="h-3 w-3" />}>
                            AKTIF
                          </StatusPill>
                        )}
                        {!active && queued && <StatusPill tone="warning">NEXT</StatusPill>}
                      </div>
                      <p className="text-[11px] text-[#EEF3F9]/90 leading-snug">{card.desc}</p>
                      <p className="text-[10px] text-[#92A4BC] leading-snug">{card.behavior}</p>
                    </div>

                    <Button
                      variant={
                        active
                          ? 'secondary'
                          : card.mode === 'OFF'
                            ? 'danger'
                            : card.mode === 'AGGRESSIVE'
                              ? 'gold'
                              : 'secondary'
                      }
                      size="xs"
                      fullWidth
                      disabled={busy || active}
                      onClick={() => handleCardSelect(card.mode)}
                    >
                      {active ? 'Mode Aktif' : card.mode === 'OFF' ? 'Matikan Risk' : `Pilih ${card.title}`}
                    </Button>
                  </div>
                );
              })}
            </div>

            {effectiveCfg && (
              <div className="rounded-xl border border-[rgba(148,176,212,0.14)] bg-[#070D18] p-3.5 text-[11px] grid grid-cols-1 md:grid-cols-3 gap-3">
                <div>
                  <p className="font-bold text-[#16C784] mb-1">
                    Kebijakan Aktif ({effectiveCfg.enabled_policies.length})
                  </p>
                  <p className="text-[#92A4BC] leading-relaxed">
                    {effectiveCfg.enabled_policies.length > 0
                      ? effectiveCfg.enabled_policies.join(', ')
                      : 'NONE — RISK MANAGEMENT CHECKS DISABLED BY USER'}
                  </p>
                </div>
                <div>
                  <p className="font-bold text-[#F0525A] mb-1">
                    Dinonaktifkan ({effectiveCfg.disabled_policies.length})
                  </p>
                  <p className="text-[#92A4BC] leading-relaxed">
                    {effectiveCfg.disabled_policies.length > 0
                      ? effectiveCfg.disabled_policies.join(', ')
                      : 'Tidak ada (semua batas aktif)'}
                  </p>
                </div>
                <div>
                  <p className="font-bold text-[#1ED3D4] mb-1">
                    Proteksi Teknis Wajib ({effectiveCfg.mandatory_protections.length})
                  </p>
                  <p className="text-[#92A4BC] leading-relaxed">
                    HMAC Auth, Simbol Eksak, Presisi &amp; Step Lot, Margin Broker, Stops Level, Data Freshness, Single Cycle Lock, Audit Log.
                  </p>
                </div>
              </div>
            )}
          </SurfaceCard>

          <SurfaceCard padding="lg">
            <form onSubmit={handleSave} className="space-y-4">
              {isOff && (
                <AlertBanner
                  tone="danger"
                  icon={<ShieldOff className="h-4 w-4" />}
                  title="RISK MANAGEMENT CHECKS DISABLED BY USER."
                >
                  Nilai parameter di bawah tidak ditegakkan selama mode OFF aktif. Pilih PROTECTED / BALANCED / CUSTOM untuk mengaktifkan kembali.
                </AlertBanner>
              )}

              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
                {fields.map(([key, label]) => {
                  const paramKey = String(key);
                  const isEnabled = isOff ? false : (paramStates[paramKey] ?? true);
                  return (
                    <div
                      key={key}
                      className={`rounded-xl border p-3 space-y-1.5 ${
                        isEnabled
                          ? 'border-[rgba(148,176,212,0.14)] bg-[#070D18]'
                          : 'border-[#F0525A]/30 bg-[#070D18]/65 opacity-75'
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <label className="text-xs font-semibold text-[#EEF3F9]">{label}</label>
                        {canToggleIndividual ? (
                          <button
                            type="button"
                            onClick={() => toggleParamState(paramKey)}
                            className={`rounded-md px-2 py-0.5 font-mono-num text-[10px] font-bold cursor-pointer ${
                              isEnabled
                                ? 'bg-[#16C784]/20 text-[#16C784]'
                                : 'bg-[#F0525A]/20 text-[#F0525A]'
                            }`}
                          >
                            {isEnabled ? 'ON' : 'OFF'}
                          </button>
                        ) : (
                          <span
                            className={`font-mono-num text-[10px] font-bold ${
                              isEnabled ? 'text-[#16C784]' : 'text-[#F0525A]'
                            }`}
                          >
                            {isEnabled ? 'ACTIVE' : 'DISABLED'}
                          </span>
                        )}
                      </div>
                      <TextInput
                        type="number"
                        mono
                        step="any"
                        required
                        disabled={isOff}
                        value={String(form[key])}
                        onChange={(e) => setForm((p) => ({ ...p, [key]: e.target.value }))}
                      />
                      <p className="text-[10px] text-[#64768E]">{PARAM_EXPLANATIONS[paramKey]}</p>
                    </div>
                  );
                })}
              </div>

              <div className="flex flex-wrap gap-5 pt-1 text-xs text-[#EEF3F9]">
                <label className="flex items-center gap-2 cursor-pointer">
                  <input
                    type="checkbox"
                    disabled={isOff}
                    checked={form.allow_overnight}
                    onChange={(e) => setForm((p) => ({ ...p, allow_overnight: e.target.checked }))}
                    className="accent-[#D8B268]"
                  />
                  Izinkan Overnight Holding
                </label>
                <label className="flex items-center gap-2 cursor-pointer">
                  <input
                    type="checkbox"
                    disabled={isOff}
                    checked={form.allow_weekend}
                    onChange={(e) => setForm((p) => ({ ...p, allow_weekend: e.target.checked }))}
                    className="accent-[#D8B268]"
                  />
                  Izinkan Weekend Trading
                </label>
              </div>

              <label className="flex items-center gap-2.5 rounded-xl border border-[#D8B268]/40 bg-[#D8B268]/10 p-3 text-xs text-[#EEF3F9] cursor-pointer">
                <input
                  type="checkbox"
                  checked={confirmRisk}
                  onChange={(e) => setConfirmRisk(e.target.checked)}
                  className="accent-[#D8B268]"
                />
                <span>
                  Saya telah memverifikasi seluruh batas risiko sesuai modal akun dan spesifikasi broker MT5.
                </span>
              </label>

              <Button type="submit" variant="gold" size="md" loading={busy} disabled={!confirmRisk}>
                {busy ? 'Menyimpan...' : `Konfirmasi & Simpan Risk Settings (${riskMode})`}
              </Button>
            </form>
          </SurfaceCard>
        </div>
      )}

      {/* TAB 2: AUTO BREAK-EVEN & TRAILING STOP (MT5 EA LIVE SYNC) */}
      {activeTab === 'protection' && (
        <SurfaceCard padding="lg" className="space-y-4">
          <SectionHeader
            icon={<ShieldCheck className="h-4 w-4" />}
            title="Auto Break-Even & Trailing Stop (Sinkronisasi MT5 EA)"
            subtitle="Menggeser SL otomatis ke titik Entry (BEP) saat profit mencapai % target menuju TP dan mengunci profit dengan Trailing Stop. Disinkronkan ke MT5 VPS setiap heartbeat (10 detik)."
          />

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {/* Auto Break-Even Card */}
            <div className="rounded-xl border border-[rgba(148,176,212,0.16)] bg-[#070D18] p-4 space-y-4">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <p className="font-display text-sm font-bold text-[#EEF3F9]">Auto Break-Even (BEP)</p>
                  <p className="text-[11px] text-[#92A4BC] mt-0.5">
                    Pindahkan SL ke Entry + Offset begitu profit mencapai target % menuju TP.
                  </p>
                </div>
                <InstitutionalSwitch
                  checked={autoBeEnabled}
                  loading={savingProt}
                  tone="positive"
                  onChange={(next) => void handleSaveProtection({ auto_breakeven_enabled: next })}
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <FieldLabel hint="10–95%">Trigger Profit (% ke TP)</FieldLabel>
                  <TextInput
                    type="number"
                    mono
                    min={10}
                    max={95}
                    value={beTriggerPct}
                    onChange={(e) => setBeTriggerPct(e.target.value)}
                  />
                </div>
                <div>
                  <FieldLabel hint="0–200 pts">Buffer Offset BEP (pts)</FieldLabel>
                  <TextInput
                    type="number"
                    mono
                    min={0}
                    max={200}
                    value={beOffsetPts}
                    onChange={(e) => setBeOffsetPts(e.target.value)}
                  />
                </div>
              </div>
            </div>

            {/* Trailing Stop Card */}
            <div className="rounded-xl border border-[rgba(148,176,212,0.16)] bg-[#070D18] p-4 space-y-4">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <p className="font-display text-sm font-bold text-[#EEF3F9]">Trailing Stop Otomatis</p>
                  <p className="text-[11px] text-[#92A4BC] mt-0.5">
                    Geser SL mengikuti pergerakan harga searah sambil menghormati Stops/Freeze Level broker.
                  </p>
                </div>
                <InstitutionalSwitch
                  checked={trailingEnabled}
                  loading={savingProt}
                  tone="gold"
                  onChange={(next) => void handleSaveProtection({ trailing_stop_enabled: next })}
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <FieldLabel hint="20–5000 pts">Jarak Trailing (pts)</FieldLabel>
                  <TextInput
                    type="number"
                    mono
                    min={20}
                    max={5000}
                    value={trailingDistPts}
                    onChange={(e) => setTrailingDistPts(e.target.value)}
                  />
                </div>
                <div>
                  <FieldLabel hint="5–1000 pts">Step Pergerakan (pts)</FieldLabel>
                  <TextInput
                    type="number"
                    mono
                    min={5}
                    max={1000}
                    value={trailingStepPts}
                    onChange={(e) => setTrailingStepPts(e.target.value)}
                  />
                </div>
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-[rgba(148,176,212,0.1)]">
            <p className="text-[11px] text-[#92A4BC]">
              Pastikan MT5 EA v2.0.5 aktif di VPS agar perubahan Auto BE &amp; Trailing Stop diterima via heartbeat.
            </p>
            <Button
              variant="gold"
              size="md"
              loading={savingProt}
              onClick={() => void handleSaveProtection()}
            >
              Simpan Parameter Auto BE &amp; Trailing
            </Button>
          </div>
        </SurfaceCard>
      )}

      {/* TAB 3: RISK AUDIT LOG (WIRED TO REAL GET /api/v1/risk/audit) */}
      {activeTab === 'audit' && (
        <SurfaceCard padding="lg" className="space-y-3.5">
          <SectionHeader
            icon={<ClipboardList className="h-4 w-4" />}
            title={`Risk Mode & Policy Audit Trail (${auditLogs.length})`}
            subtitle="Catatan persisten dari backend setiap perubahan mode atau parameter risiko."
            right={
              <Button
                variant="secondary"
                size="xs"
                icon={<RefreshCw className="h-3 w-3" />}
                onClick={() => void loadSettings()}
              >
                Refresh
              </Button>
            }
          />

          {auditLogs.length === 0 ? (
            <EmptyState compact title="Belum ada entri Risk Audit Log" />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs font-mono-num">
                <thead className="text-[11px] text-[#64768E] border-b border-[rgba(148,176,212,0.12)]">
                  <tr>
                    <th className="py-2 pr-3">Waktu (UTC)</th>
                    <th className="py-2 pr-3">Event</th>
                    <th className="py-2 pr-3">Severity</th>
                    <th className="py-2">Detail</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[rgba(148,176,212,0.08)]">
                  {auditLogs.slice(0, 30).map((row, idx) => (
                    <tr key={String(row.id ?? idx)} className="hover:bg-[#142238]/50">
                      <td className="py-2 pr-3 text-[#92A4BC] whitespace-nowrap">
                        {String(row.created_at || '').replace('T', ' ').slice(0, 19) || '—'}
                      </td>
                      <td className="py-2 pr-3 font-semibold text-[#1ED3D4]">
                        {String(row.event_type || 'RISK_CHANGE')}
                      </td>
                      <td className="py-2 pr-3">
                        <StatusPill
                          tone={
                            String(row.severity || '').toUpperCase() === 'CRITICAL'
                              ? 'negative'
                              : String(row.severity || '').toUpperCase() === 'WARNING'
                                ? 'warning'
                                : 'neutral'
                          }
                        >
                          {String(row.severity || 'INFO')}
                        </StatusPill>
                      </td>
                      <td className="py-2 text-[#92A4BC] font-sans max-w-[360px] truncate">
                        {typeof row.details === 'object' && row.details
                          ? JSON.stringify(row.details)
                          : String(row.message || row.details || '—')}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </SurfaceCard>
      )}

      {/* Aggressive Mode Confirmation Modal */}
      <ConfirmModal
        open={showAggressiveModal}
        onClose={() => setShowAggressiveModal(false)}
        title="Aktifkan Aggressive Mode?"
        icon={<ShieldAlert className="h-5 w-5" />}
        tone="warning"
        confirmLabel="Aktifkan Aggressive Mode"
        confirmDisabled={!aggressiveChecked}
        loading={busy}
        onConfirm={async () => {
          await applyModeSelection('AGGRESSIVE', { ackAggressive: true });
          setShowAggressiveModal(false);
        }}
      >
        <p>
          Mode ini melonggarkan sejumlah batas risiko trading. Potensi kerugian dapat meningkat secara signifikan dan dapat menyebabkan kehilangan sebagian besar atau seluruh modal trading.
        </p>
        <label className="flex items-start gap-2.5 rounded-xl border border-[#F0B949]/45 bg-[#F0B949]/10 p-3 text-[#EEF3F9] cursor-pointer">
          <input
            type="checkbox"
            checked={aggressiveChecked}
            onChange={(e) => setAggressiveChecked(e.target.checked)}
            className="mt-0.5 accent-[#F0B949]"
          />
          <span>
            Saya memahami risiko dan bertanggung jawab atas konfigurasi trading yang saya aktifkan.
          </span>
        </label>
      </ConfirmModal>

      {/* Risk Management OFF Confirmation Modal */}
      <ConfirmModal
        open={showOffModal}
        onClose={() => setShowOffModal(false)}
        title="Matikan Risk Management?"
        icon={<ShieldOff className="h-5 w-5" />}
        tone="danger"
        confirmLabel="Disable Risk Management"
        confirmDisabled={!offChecked}
        loading={busy}
        onConfirm={async () => {
          await applyModeSelection('OFF', { ackOff: true });
          setShowOffModal(false);
        }}
      >
        <p className="text-[#EEF3F9]">
          Anda akan menonaktifkan seluruh batas risiko trading yang dapat dikonfigurasi pada Risk Management Center.
        </p>
        <p>
          Order dapat berjalan tanpa batas risiko strategi yang biasa Anda tetapkan. Kerugian dapat meningkat secara signifikan dan Anda berisiko kehilangan sebagian besar atau seluruh modal trading.
        </p>
        <label className="flex items-start gap-2.5 rounded-xl border border-[#F0525A]/55 bg-[#F0525A]/12 p-3 text-[#EEF3F9] cursor-pointer">
          <input
            type="checkbox"
            checked={offChecked}
            onChange={(e) => setOffChecked(e.target.checked)}
            className="mt-0.5 accent-[#F0525A]"
          />
          <span>
            Saya memahami bahwa Risk Management OFF menonaktifkan batas risiko yang dapat dikonfigurasi dan saya bertanggung jawab atas keputusan ini.
          </span>
        </label>
      </ConfirmModal>
    </div>
  );
};
