import React, { useEffect, useState } from 'react';
import {
  BookOpenCheck,
  Check,
  Copy,
  Eye,
  RotateCcw,
  Save,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  X,
} from 'lucide-react';
import { dbsApi } from '../../api/client';
import type {
  AIOperatingMode,
  FullAICustomPlaybook,
  FullAIPlaybookPreset,
  FullAIPromptPreviewResponse,
} from '../../types/api';
import {
  Button,
  FieldLabel,
  InstitutionalSwitch,
  SectionHeader,
  StatusPill,
  SurfaceCard,
  TextInput,
} from '../ui';

export const DEFAULT_CUSTOM_PLAYBOOK: FullAICustomPlaybook = {
  preset: 'INSTITUTIONAL_STRICT',
  enabled: false,
  pure_custom_prompt: false,
  require_htf_alignment: true,
  allow_asia_session: false,
  min_adx: 15,
  min_sl_tp_distance_usd: 0,
  target_min_rr: 0,
  apply_to_dual_ai: true,
  custom_instructions: '',
};

const MAX_CUSTOM_INSTRUCTIONS = 8000;

interface PresetDef {
  id: FullAIPlaybookPreset;
  title: string;
  badge: string;
  desc: string;
  values: Partial<FullAICustomPlaybook>;
}

const PLAYBOOK_PRESETS: PresetDef[] = [
  {
    id: 'INSTITUTIONAL_STRICT',
    title: 'Institutional Strict',
    badge: 'A+ Ketat',
    desc: 'Hanya entry A+ searah H1/H4, sweep + BOS/CISD jelas, hindari chop sesi Asia.',
    values: {
      pure_custom_prompt: false,
      require_htf_alignment: true,
      allow_asia_session: false,
      min_adx: 18,
      min_sl_tp_distance_usd: 2.5,
      target_min_rr: 2.0,
    },
  },
  {
    id: 'BALANCED_SMC',
    title: 'Balanced SMC',
    badge: 'Seimbang',
    desc: 'Seimbang antara kualitas struktur M5/M15 (OB/FVG/CISD) dan peluang harian.',
    values: {
      pure_custom_prompt: false,
      require_htf_alignment: true,
      allow_asia_session: false,
      min_adx: 12,
      min_sl_tp_distance_usd: 0,
      target_min_rr: 1.5,
    },
  },
  {
    id: 'AGGRESSIVE_SCALPING',
    title: 'Aggressive Scalping',
    badge: 'Auto SL/TP',
    desc: 'Fokus momentum & CISD cepat M1/M5; boleh counter-trend & Asia, SL/TP Auto AI.',
    values: {
      pure_custom_prompt: false,
      require_htf_alignment: false,
      allow_asia_session: true,
      min_adx: 0,
      min_sl_tp_distance_usd: 0,
      target_min_rr: 0,
    },
  },
  {
    id: 'ASIA_RANGE_REVERSAL',
    title: 'Asia Range',
    badge: 'Sideways',
    desc: 'Khusus market datar / sesi Asia — sweep high/low range + CISD balik arah (ADX & SL/TP Auto).',
    values: {
      pure_custom_prompt: false,
      require_htf_alignment: false,
      allow_asia_session: true,
      min_adx: 0,
      min_sl_tp_distance_usd: 0,
      target_min_rr: 0,
    },
  },
  {
    id: 'CUSTOM',
    title: 'Custom SOP',
    badge: 'Pure Prompt',
    desc: 'Bebas penuh — 100% mengikuti teks Custom Prompt kamu (hingga 8.000 karakter) + SL/TP Auto AI.',
    values: {
      pure_custom_prompt: true,
      require_htf_alignment: false,
      allow_asia_session: true,
      min_adx: 0,
      min_sl_tp_distance_usd: 0,
      target_min_rr: 0,
    },
  },
];

interface CustomAiPlaybookCardProps {
  playbook: FullAICustomPlaybook;
  symbol: string;
  aiMode: AIOperatingMode;
  busy: boolean;
  onChange: (next: FullAICustomPlaybook) => void;
  onSave: (next: FullAICustomPlaybook) => void;
  onNotify: (msg: string, isError?: boolean) => void;
}

export const CustomAiPlaybookCard: React.FC<CustomAiPlaybookCardProps> = ({
  playbook,
  symbol,
  aiMode,
  busy,
  onChange,
  onSave,
  onNotify,
}) => {
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewData, setPreviewData] = useState<FullAIPromptPreviewResponse | null>(null);
  const [copied, setCopied] = useState(false);
  const [minSlTpInput, setMinSlTpInput] = useState(String(playbook.min_sl_tp_distance_usd));
  const [minAdxInput, setMinAdxInput] = useState(String(playbook.min_adx));
  const [targetRrInput, setTargetRrInput] = useState(String(playbook.target_min_rr));

  useEffect(() => {
    setMinSlTpInput(String(playbook.min_sl_tp_distance_usd));
    setMinAdxInput(String(playbook.min_adx));
    setTargetRrInput(String(playbook.target_min_rr));
  }, [playbook.min_sl_tp_distance_usd, playbook.min_adx, playbook.target_min_rr]);

  const clampNum = (val: string, min: number, max: number, fallback: number): number => {
    const trimmed = val.trim();
    if (!trimmed) return fallback;
    const parsed = Number(trimmed);
    if (!Number.isFinite(parsed)) return fallback;
    return Math.max(min, Math.min(max, parsed));
  };

  const handleSelectPreset = (p: PresetDef) => {
    onChange({
      ...playbook,
      ...p.values,
      preset: p.id,
      enabled: true,
    });
  };

  const handleOpenPreview = async () => {
    if (previewLoading) return;
    setPreviewLoading(true);
    try {
      const res = await dbsApi.fullAiPromptPreview(playbook);
      setPreviewData(res);
    } catch (err) {
      onNotify((err as Error).message, true);
    } finally {
      setPreviewLoading(false);
    }
  };

  const handleCopyPrompt = async () => {
    if (!previewData?.system_prompt) return;
    try {
      await navigator.clipboard.writeText(previewData.system_prompt);
      setCopied(true);
      onNotify('System prompt berhasil disalin ke clipboard.');
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      onNotify('Gagal menyalin prompt otomatis — silakan blok & salin manual.', true);
    }
  };

  const handleResetDefault = () => {
    onChange({ ...DEFAULT_CUSTOM_PLAYBOOK });
    onNotify('Draft Playbook dikembalikan ke Default Sistem. Klik Simpan Playbook AI untuk menerapkan.');
  };

  const isPureMode = Boolean(playbook.pure_custom_prompt);
  const remainingChars = MAX_CUSTOM_INSTRUCTIONS - playbook.custom_instructions.length;

  return (
    <>
      <SurfaceCard padding="lg" className="space-y-4">
        <SectionHeader
          icon={<BookOpenCheck className="h-4 w-4" />}
          title={`Custom AI Playbook & Preset (${symbol})`}
          subtitle="Ubah gaya analisis, mode Pure Custom Prompt (hingga 8.000 karakter), SL/TP Auto AI, dan preset strategi kapan saja."
          right={
            <div className="flex items-center gap-2.5 flex-wrap">
              <StatusPill tone={playbook.enabled ? 'gold' : 'neutral'}>
                {playbook.enabled
                  ? isPureMode
                    ? 'PURE CUSTOM PROMPT'
                    : `AKTIF • ${playbook.preset.replace(/_/g, ' ')}`
                  : 'DEFAULT SISTEM'}
              </StatusPill>
              <div className="flex items-center gap-2 rounded-full border border-[rgba(148,176,212,0.18)] bg-[#070D18] px-3 py-1">
                <span className="text-[11px] font-semibold text-[#CBD6E4]">Playbook</span>
                <InstitutionalSwitch
                  checked={playbook.enabled}
                  tone="gold"
                  onChange={(checked) => onChange({ ...playbook, enabled: checked })}
                />
              </div>
            </div>
          }
        />

        {!playbook.enabled && (
          <div className="rounded-xl border border-[rgba(148,176,212,0.16)] bg-[#070D18]/80 px-3.5 py-2.5 text-[11px] text-[#92A4BC] flex flex-wrap items-center justify-between gap-2">
            <span>
              Saat ini AI memakai <strong className="text-[#EEF3F9]">Prompt Institusional Default v2</strong> (SL/TP Auto AI). Aktifkan toggle atau klik salah satu preset di bawah untuk mengatur gaya analisis sendiri.
            </span>
          </div>
        )}

        {/* 1-Click Strategy Presets */}
        <div className="space-y-2">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-bold uppercase tracking-wider text-[#92A4BC] flex items-center gap-1.5">
              <SlidersHorizontal className="h-3.5 w-3.5 text-[#D8B268]" />
              Pilih Preset Cepat (1-Klik)
            </span>
            <span className="text-[10px] text-[#6E829E]">
              Klik preset otomatis mengaktifkan Playbook
            </span>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2.5">
            {PLAYBOOK_PRESETS.map((p) => {
              const selected = playbook.enabled && playbook.preset === p.id;
              return (
                <button
                  key={p.id}
                  type="button"
                  onClick={() => handleSelectPreset(p)}
                  className={`rounded-xl border p-3 text-left transition cursor-pointer space-y-1.5 ${
                    selected
                      ? 'border-[#D8B268] bg-gradient-to-br from-[#D8B268]/18 via-[#1A2B45] to-[#0F192B] shadow-md'
                      : 'border-[rgba(148,176,212,0.16)] bg-[#070D18] hover:border-[#D8B268]/45'
                  }`}
                >
                  <div className="flex items-center justify-between gap-1.5">
                    <span
                      className={`font-display text-xs font-extrabold ${
                        selected ? 'text-[#F0C985]' : 'text-[#EEF3F9]'
                      }`}
                    >
                      {p.title}
                    </span>
                    <span
                      className={`rounded-full px-1.5 py-0.5 text-[9px] font-bold uppercase tracking-wide ${
                        selected
                          ? 'bg-[#D8B268]/25 text-[#F0C985]'
                          : 'bg-[#121F33] text-[#92A4BC]'
                      }`}
                    >
                      {p.badge}
                    </span>
                  </div>
                  <p className="text-[10.5px] text-[#92A4BC] leading-relaxed">{p.desc}</p>
                </button>
              );
            })}
          </div>
        </div>

        {/* Structured Rule Knobs + Pure Custom Prompt */}
        <div
          className={`grid grid-cols-1 lg:grid-cols-12 gap-4 rounded-xl border border-[rgba(148,176,212,0.14)] bg-[#070D18] p-4 transition-opacity ${
            playbook.enabled ? 'opacity-100' : 'opacity-65'
          }`}
        >
          {/* Left: Boolean Rule Toggles */}
          <div className="lg:col-span-5 space-y-2.5">
            {/* Pure Custom Prompt Override Switch */}
            <div
              className={`flex items-center justify-between gap-3 rounded-lg border px-3 py-2.5 ${
                isPureMode
                  ? 'border-[#D8B268]/50 bg-[#D8B268]/10'
                  : 'border-[rgba(148,176,212,0.14)] bg-[#0B1424]'
              }`}
            >
              <div>
                <p className="text-xs font-bold text-[#F0C985] flex items-center gap-1.5">
                  <Sparkles className="h-3.5 w-3.5" />
                  Mode Pure Custom Prompt (Override Bawaan)
                </p>
                <p className="text-[10.5px] text-[#92A4BC] mt-0.5">
                  ON: Hapus aturan kaku bawaan (Quality &gt; frequency / HTF / ADX / Asia) agar AI 100% menuruti teks SOP di kanan.
                </p>
              </div>
              <InstitutionalSwitch
                checked={isPureMode}
                tone="gold"
                onChange={(checked) =>
                  onChange({
                    ...playbook,
                    enabled: true,
                    pure_custom_prompt: checked,
                    ...(checked ? { preset: 'CUSTOM' as FullAIPlaybookPreset } : {}),
                  })
                }
              />
            </div>

            <div
              className={`space-y-2.5 transition-opacity ${
                isPureMode ? 'opacity-50' : 'opacity-100'
              }`}
            >
              <div className="flex items-center justify-between gap-3 rounded-lg border border-[rgba(148,176,212,0.12)] bg-[#0B1424] px-3 py-2.5">
                <div>
                  <p className="text-xs font-semibold text-[#EEF3F9]">
                    Wajib Searah HTF (H1 / H4)
                    {isPureMode && (
                      <span className="ml-1.5 text-[10px] font-normal text-[#92A4BC]">(Diatur di Prompt)</span>
                    )}
                  </p>
                  <p className="text-[10.5px] text-[#92A4BC]">
                    ON: hanya searah tren besar. OFF: izinkan scalping / counter-trend M5–M15.
                  </p>
                </div>
                <InstitutionalSwitch
                  checked={playbook.require_htf_alignment}
                  tone="teal"
                  onChange={(checked) =>
                    onChange({
                      ...playbook,
                      enabled: true,
                      pure_custom_prompt: false,
                      require_htf_alignment: checked,
                    })
                  }
                />
              </div>

              <div className="flex items-center justify-between gap-3 rounded-lg border border-[rgba(148,176,212,0.12)] bg-[#0B1424] px-3 py-2.5">
                <div>
                  <p className="text-xs font-semibold text-[#EEF3F9]">
                    Izinkan Entry Sesi Asia
                    {isPureMode && (
                      <span className="ml-1.5 text-[10px] font-normal text-[#92A4BC]">(Diatur di Prompt)</span>
                    )}
                  </p>
                  <p className="text-[10.5px] text-[#92A4BC]">
                    ON: Asia, London &amp; NY diizinkan. OFF: utamakan killzone London &amp; NY.
                  </p>
                </div>
                <InstitutionalSwitch
                  checked={playbook.allow_asia_session}
                  tone="teal"
                  onChange={(checked) =>
                    onChange({
                      ...playbook,
                      enabled: true,
                      pure_custom_prompt: false,
                      allow_asia_session: checked,
                    })
                  }
                />
              </div>
            </div>

            <div className="flex items-center justify-between gap-3 rounded-lg border border-[rgba(148,176,212,0.12)] bg-[#0B1424] px-3 py-2.5">
              <div>
                <p className="text-xs font-semibold text-[#EEF3F9]">
                  Terapkan ke Dual-AI (AI 1 Analyst saja)
                  {aiMode === 'DUAL_AI' && (
                    <span className="ml-1.5 text-[10px] font-bold text-[#F0C985]">• Mode Aktif</span>
                  )}
                </p>
                <p className="text-[10.5px] text-[#92A4BC]">
                  AI 2 Blind Validator tetap 100% independen &amp; tidak terpengaruh SOP ini.
                </p>
              </div>
              <InstitutionalSwitch
                checked={playbook.apply_to_dual_ai}
                tone="gold"
                onChange={(checked) => onChange({ ...playbook, enabled: true, apply_to_dual_ai: checked })}
              />
            </div>
          </div>

          {/* Right: Numeric Thresholds + Full Custom SOP Textarea */}
          <div className="lg:col-span-7 space-y-3">
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div>
                <FieldLabel hint="0 = Auto AI">Min Jarak SL/TP ($)</FieldLabel>
                <TextInput
                  type="number"
                  mono
                  step="0.1"
                  min={0}
                  max={25}
                  value={minSlTpInput}
                  onChange={(e) => {
                    const raw = e.target.value;
                    setMinSlTpInput(raw);
                    if (raw.trim() !== '' && Number.isFinite(Number(raw))) {
                      const num = Number(raw);
                      if (num >= 0 && num <= 25) {
                        onChange({ ...playbook, enabled: true, min_sl_tp_distance_usd: num });
                      }
                    }
                  }}
                  onBlur={() => {
                    const safe = clampNum(minSlTpInput, 0, 25, 0);
                    setMinSlTpInput(String(safe));
                    if (safe !== playbook.min_sl_tp_distance_usd) {
                      onChange({ ...playbook, enabled: true, min_sl_tp_distance_usd: safe });
                    }
                  }}
                />
                <p className="mt-1 text-[10px] text-[#6E829E]">
                  {playbook.min_sl_tp_distance_usd <= 0
                    ? 'Auto — ditentukan AI (struktur & ATR)'
                    : `Minimal $${playbook.min_sl_tp_distance_usd.toFixed(2)} dari entry`}
                </p>
              </div>

              <div className={isPureMode ? 'opacity-50' : ''}>
                <FieldLabel hint="0 = OFF">Min ADX M5/M15</FieldLabel>
                <TextInput
                  type="number"
                  mono
                  step="1"
                  min={0}
                  max={60}
                  value={minAdxInput}
                  onChange={(e) => {
                    const raw = e.target.value;
                    setMinAdxInput(raw);
                    if (raw.trim() !== '' && Number.isFinite(Number(raw))) {
                      const num = Number(raw);
                      if (num >= 0 && num <= 60) {
                        onChange({ ...playbook, enabled: true, min_adx: num });
                      }
                    }
                  }}
                  onBlur={() => {
                    const safe = clampNum(minAdxInput, 0, 60, 0);
                    setMinAdxInput(String(safe));
                    if (safe !== playbook.min_adx) {
                      onChange({ ...playbook, enabled: true, min_adx: safe });
                    }
                  }}
                />
                <p className="mt-1 text-[10px] text-[#6E829E]">
                  {isPureMode
                    ? 'Diatur di Pure Prompt'
                    : playbook.min_adx <= 0
                      ? 'Filter ADX OFF (bebas)'
                      : `Wajib ADX ≥ ${playbook.min_adx}`}
                </p>
              </div>

              <div>
                <FieldLabel hint="0 = Auto AI">Target Min R:R</FieldLabel>
                <TextInput
                  type="number"
                  mono
                  step="0.1"
                  min={0}
                  max={10}
                  value={targetRrInput}
                  onChange={(e) => {
                    const raw = e.target.value;
                    setTargetRrInput(raw);
                    if (raw.trim() !== '' && Number.isFinite(Number(raw))) {
                      const num = Number(raw);
                      if (num >= 0 && num <= 10) {
                        onChange({ ...playbook, enabled: true, target_min_rr: num });
                      }
                    }
                  }}
                  onBlur={() => {
                    const safe = clampNum(targetRrInput, 0, 10, 0);
                    setTargetRrInput(String(safe));
                    if (safe !== playbook.target_min_rr) {
                      onChange({ ...playbook, enabled: true, target_min_rr: safe });
                    }
                  }}
                />
                <p className="mt-1 text-[10px] text-[#6E829E]">
                  {playbook.target_min_rr <= 0
                    ? 'Auto — ditentukan AI'
                    : `Target minimal ${playbook.target_min_rr.toFixed(1)}R`}
                </p>
              </div>
            </div>

            {/* Custom SOP / Pure Prompt Textarea (8,000 chars) */}
            <div className="space-y-1.5">
              <div className="flex items-center justify-between gap-2">
                <FieldLabel>
                  {isPureMode
                    ? 'Pure Custom System Prompt / Logika Analisis AI (Utuh s/d 8.000 Karakter)'
                    : 'Instruksi / SOP Trading Pribadi (Opsional)'}
                </FieldLabel>
                <span
                  className={`font-mono-num text-[10px] ${
                    remainingChars < 400 ? 'text-[#F0C985]' : 'text-[#6E829E]'
                  }`}
                >
                  {playbook.custom_instructions.length.toLocaleString()} / {MAX_CUSTOM_INSTRUCTIONS.toLocaleString()}
                </span>
              </div>
              <textarea
                rows={7}
                maxLength={MAX_CUSTOM_INSTRUCTIONS}
                value={playbook.custom_instructions}
                onChange={(e) =>
                  onChange({
                    ...playbook,
                    enabled: true,
                    custom_instructions: e.target.value.slice(0, MAX_CUSTOM_INSTRUCTIONS),
                  })
                }
                placeholder="Tempel seluruh logika / SOP analisis AI kamu di sini (hingga 8.000 karakter). Saat Mode Pure Custom Prompt ON, aturan gaya bawaan otomatis dinonaktifkan sehingga AI mengikuti instruksi ini secara utuh."
                className="w-full rounded-xl border border-[rgba(148,176,212,0.2)] bg-[#0B1424] px-3 py-2.5 text-xs text-[#EEF3F9] placeholder-[#6E829E] focus:border-[#D8B268] focus:outline-none resize-y leading-relaxed font-mono-num"
              />
            </div>
          </div>

          {/* Safety Footer + Action Buttons */}
          <div className="lg:col-span-12 flex flex-wrap items-center justify-between gap-3 pt-3 border-t border-[rgba(148,176,212,0.1)]">
            <div className="flex items-center gap-2 text-[11px] text-[#92A4BC]">
              <ShieldCheck className="h-3.5 w-3.5 text-[#34D399] shrink-0" />
              <span>
                Keamanan tetap terkunci: Playbook tidak dapat mem-bypass JSON schema, Risk Engine, atau Single Active Cycle Lock.
              </span>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <Button
                variant="secondary"
                size="sm"
                loading={previewLoading}
                icon={<Eye className="h-3.5 w-3.5" />}
                onClick={() => void handleOpenPreview()}
              >
                Lihat Prompt Asli
              </Button>
              <Button
                variant="secondary"
                size="sm"
                disabled={busy}
                icon={<RotateCcw className="h-3.5 w-3.5" />}
                onClick={handleResetDefault}
              >
                Reset Default
              </Button>
              <Button
                variant="gold"
                size="sm"
                loading={busy}
                icon={<Save className="h-3.5 w-3.5" />}
                onClick={() => onSave(playbook)}
              >
                Simpan Playbook AI
              </Button>
            </div>
          </div>
        </div>
      </SurfaceCard>

      {/* Live Rendered System Prompt Preview Modal */}
      {previewData && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 backdrop-blur-sm p-4"
          onClick={() => setPreviewData(null)}
        >
          <div
            className="w-full max-w-3xl max-h-[85vh] flex flex-col rounded-2xl border border-[#D8B268]/35 bg-[#0B1424] shadow-2xl overflow-hidden"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between gap-3 border-b border-[rgba(148,176,212,0.14)] px-5 py-3.5">
              <div>
                <h3 className="font-display text-sm font-extrabold text-[#F0C985]">
                  Live Rendered Full-AI System Prompt
                </h3>
                <p className="text-[11px] text-[#92A4BC] mt-0.5">
                  Teks instruksi persis yang akan dikirim ke LLM berdasarkan pengaturan &amp; draft Playbook kamu saat ini.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setPreviewData(null)}
                className="rounded-lg p-1.5 text-[#92A4BC] hover:bg-white/10 hover:text-white cursor-pointer"
                aria-label="Tutup preview"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="flex flex-wrap items-center gap-2 border-b border-[rgba(148,176,212,0.1)] bg-[#070D18] px-5 py-2.5 text-[11px] font-mono-num">
              <StatusPill tone="gold">{previewData.symbol} ({previewData.primary_tf})</StatusPill>
              <StatusPill tone="teal">Risk: {previewData.risk_mode}</StatusPill>
              <StatusPill tone={previewData.market_execution_enabled ? 'positive' : 'neutral'}>
                Market Exec: {previewData.market_execution_enabled ? 'ON' : 'OFF'}
              </StatusPill>
              <StatusPill tone="neutral">Min Conf: {previewData.min_confidence.toFixed(0)}%</StatusPill>
              <StatusPill tone={previewData.custom_playbook.enabled ? 'gold' : 'neutral'}>
                {previewData.custom_playbook.enabled
                  ? previewData.custom_playbook.pure_custom_prompt
                    ? 'PURE CUSTOM'
                    : previewData.custom_playbook.preset
                  : 'DEFAULT'}
              </StatusPill>
              <span className="ml-auto text-[10px] text-[#6E829E]">
                {previewData.system_prompt.length.toLocaleString()} karakter
              </span>
            </div>

            <div className="flex-1 overflow-y-auto p-5 bg-[#050A14]">
              <pre className="whitespace-pre-wrap break-words font-mono-num text-[11.5px] leading-relaxed text-[#D9E3F0]">
                {previewData.system_prompt}
              </pre>
            </div>

            <div className="flex items-center justify-end gap-2 border-t border-[rgba(148,176,212,0.14)] px-5 py-3 bg-[#0B1424]">
              <Button
                variant="secondary"
                size="sm"
                icon={copied ? <Check className="h-3.5 w-3.5 text-[#34D399]" /> : <Copy className="h-3.5 w-3.5" />}
                onClick={() => void handleCopyPrompt()}
              >
                {copied ? 'Disalin' : 'Salin Prompt'}
              </Button>
              <Button variant="gold" size="sm" onClick={() => setPreviewData(null)}>
                Tutup
              </Button>
            </div>
          </div>
        </div>
      )}
    </>
  );
};
