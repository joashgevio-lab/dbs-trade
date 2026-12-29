import React from 'react';
import {
  AlertTriangle,
  BrainCircuit,
  CheckCircle2,
  Play,
  ShieldCheck,
  Sparkles,
  XCircle,
} from 'lucide-react';
import type {
  AICredentialItem,
  AIModelItem,
  DualAIExecutionMode,
  DualAIModeStatus,
} from '../../types/api';
import {
  AlertBanner,
  Button,
  EmptyState,
  FieldLabel,
  InstitutionalSwitch,
  SectionHeader,
  StatusPill,
  TextInput,
} from '../ui';

export interface DualAiFormState {
  executionMode: DualAIExecutionMode;
  marketExecEnabled: boolean;
  liveMktConfirm: boolean;
  liveMktPhrase: string;
  scannerPrefilter: boolean;
  autoReanalysis: boolean;
  timeoutSec: string;
  maxRetries: string;
  signalTtlSec: string;
  minConfidence: string;
  maxPriceDriftPoints: string;
  ai1CredentialId: string;
  ai1ModelId: string;
  ai2CredentialId: string;
  ai2ModelId: string;
}

interface DualAiControlPanelProps {
  dualStatus: DualAIModeStatus | null;
  creds: AICredentialItem[];
  models: AIModelItem[];
  form: DualAiFormState;
  onChange: (patch: Partial<DualAiFormState>) => void;
  onSave: () => void;
  onRunNow: () => void;
  onApproveRun: (runId: string) => void;
  onRejectRun: (runId: string) => void;
  onGoToProviders: () => void;
  aiEnabled: boolean;
  busy: boolean;
  analyzing: boolean;
}

const EXEC_MODES: Array<{
  id: DualAIExecutionMode;
  title: string;
  badge: string;
  desc: string;
}> = [
  {
    id: 'ANALYSIS_ONLY',
    title: 'Analysis Only',
    badge: 'Aman / Default',
    desc: 'AI 1 & AI 2 menganalisa dan membandingkan sinyal tanpa mengirim order ke MT5.',
  },
  {
    id: 'MANUAL_APPROVAL',
    title: 'Manual Approval',
    badge: 'Konfirmasi User',
    desc: 'Jika consensus tercapai, sinyal menunggu klik Approve Anda sebelum dikirim lewat Risk Engine.',
  },
  {
    id: 'AUTOMATIC',
    title: 'Automatic Execution',
    badge: 'Full Auto',
    desc: 'Consensus BUY/SELL otomatis melewati Risk Engine & Single Cycle Lock lalu antre ke MT5 EA.',
  },
];

const consensusTone = (status: string): 'positive' | 'negative' | 'warning' | 'teal' | 'gold' | 'neutral' => {
  if (status === 'CONSENSUS_BUY') return 'positive';
  if (status === 'CONSENSUS_SELL') return 'negative';
  if (status === 'CONFLICT' || status === 'REJECTED' || status === 'HOLD_ERROR') return 'warning';
  if (status === 'WAIT') return 'teal';
  return 'neutral';
};

export const DualAiControlPanel: React.FC<DualAiControlPanelProps> = ({
  dualStatus,
  creds,
  models,
  form,
  onChange,
  onSave,
  onRunNow,
  onApproveRun,
  onRejectRun,
  onGoToProviders,
  aiEnabled,
  busy,
  analyzing,
}) => {
  const credById = (id: string) => creds.find((c) => c.id === id);
  const modelsForCred = (credId: string) => {
    const c = credById(credId);
    if (!c) return [];
    return models.filter((m) => m.provider_slug === c.provider_slug);
  };

  const ai1Models = modelsForCred(form.ai1CredentialId);
  const ai2Models = modelsForCred(form.ai2CredentialId);

  const ai1Cred = credById(form.ai1CredentialId);
  const ai2Cred = credById(form.ai2CredentialId);
  const sameChoiceWarning =
    Boolean(
      form.ai1CredentialId &&
        form.ai2CredentialId &&
        ai1Cred?.provider_slug === ai2Cred?.provider_slug &&
        form.ai1ModelId.trim() &&
        form.ai1ModelId.trim() === form.ai2ModelId.trim()
    ) || Boolean(dualStatus?.config.same_model_warning && !form.ai2CredentialId);

  const pendingRun = dualStatus?.pending_approval_run || null;
  const latestRun = dualStatus?.latest_run || null;
  const isLive = dualStatus?.environment === 'LIVE';

  return (
    <div className="space-y-4">
      {/* Pending Manual User Approval Card */}
      {pendingRun && (
        <div className="rounded-2xl border-2 border-[#D8B268]/70 bg-gradient-to-br from-[#D8B268]/15 via-[#132035] to-[#070D18] p-4 space-y-3 shadow-lg">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Sparkles className="h-4 w-4 text-[#F0C985]" />
              <span className="font-display text-sm font-extrabold text-[#F0C985]">
                Menunggu Persetujuan Manual — {pendingRun.consensus.status} ({pendingRun.symbol})
              </span>
            </div>
            <StatusPill tone={consensusTone(pendingRun.consensus.status)}>
              {pendingRun.ai1.order_type} • AI1 {pendingRun.ai1.confidence.toFixed(0)}% / AI2{' '}
              {pendingRun.ai2.confidence.toFixed(0)}%
            </StatusPill>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-5 gap-2 text-xs font-mono-num">
            <div className="rounded-lg border border-[rgba(148,176,212,0.16)] bg-[#070D18] p-2.5">
              <p className="text-[10px] text-[#64768E]">Entry</p>
              <p className="font-bold text-[#F0C985]">{pendingRun.ai1.entry_price ?? '—'}</p>
            </div>
            <div className="rounded-lg border border-[rgba(148,176,212,0.16)] bg-[#070D18] p-2.5">
              <p className="text-[10px] text-[#64768E]">Stop Loss</p>
              <p className="font-bold text-[#F0525A]">{pendingRun.ai1.stop_loss ?? '—'}</p>
            </div>
            <div className="rounded-lg border border-[rgba(148,176,212,0.16)] bg-[#070D18] p-2.5">
              <p className="text-[10px] text-[#64768E]">TP1 / TP2 / TP3</p>
              <p className="font-bold text-[#16C784] truncate">
                {pendingRun.ai1.take_profit_1 ?? '—'}
                {pendingRun.ai1.take_profit_2 ? ` / ${pendingRun.ai1.take_profit_2}` : ''}
                {pendingRun.ai1.take_profit_3 ? ` / ${pendingRun.ai1.take_profit_3}` : ''}
              </p>
            </div>
            <div className="rounded-lg border border-[rgba(148,176,212,0.16)] bg-[#070D18] p-2.5">
              <p className="text-[10px] text-[#64768E]">Risk / Reward</p>
              <p className="font-bold text-[#1ED3D4]">
                {pendingRun.ai1.risk_reward ? `1 : ${pendingRun.ai1.risk_reward.toFixed(2)}` : '—'}
              </p>
            </div>
            <div className="rounded-lg border border-[rgba(148,176,212,0.16)] bg-[#070D18] p-2.5">
              <p className="text-[10px] text-[#64768E]">Berlaku Hingga (UTC)</p>
              <p className="font-semibold text-[#EEF3F9]">
                {pendingRun.consensus.signal_valid_until
                  ? pendingRun.consensus.signal_valid_until.slice(11, 19)
                  : '—'}
              </p>
            </div>
          </div>

          <p className="text-xs text-[#EEF3F9] leading-relaxed">
            <strong className="text-[#1ED3D4]">AI 2 Critique:</strong>{' '}
            {pendingRun.ai2.critique || pendingRun.consensus.reason}
          </p>

          <div className="flex flex-wrap items-center justify-end gap-2 pt-1">
            <Button
              variant="danger"
              size="sm"
              disabled={busy}
              icon={<XCircle className="h-3.5 w-3.5" />}
              onClick={() => onRejectRun(pendingRun.id)}
            >
              Tolak Sinyal
            </Button>
            <Button
              variant="gold"
              size="sm"
              loading={busy}
              icon={<CheckCircle2 className="h-3.5 w-3.5" />}
              onClick={() => onApproveRun(pendingRun.id)}
            >
              Approve &amp; Kirim ke MT5
            </Button>
          </div>
        </div>
      )}

      {/* Dual-AI Role Selectors: AI 1 Analyst + AI 2 Blind Validator */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
        {/* AI 1 Slot */}
        <div className="rounded-xl border border-[#1ED3D4]/30 bg-[#070D18] p-4 space-y-3">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <BrainCircuit className="h-4 w-4 text-[#1ED3D4]" />
              <div>
                <p className="font-display text-xs font-extrabold text-[#EEF3F9]">
                  AI 1 — Primary Market Analyst
                </p>
                <p className="text-[10px] text-[#92A4BC]">
                  Mencari setup SMC/ICT/CISD/FVG/EMA20-50 (M1–H4) + Entry/SL/TP1-3.
                </p>
              </div>
            </div>
            <StatusPill tone="teal">ANALYST</StatusPill>
          </div>

          <div className="space-y-2.5">
            <div>
              <FieldLabel>Provider &amp; Kredensial BYOK AI 1</FieldLabel>
              <select
                value={form.ai1CredentialId}
                onChange={(e) => {
                  const nextId = e.target.value;
                  const nextCred = credById(nextId);
                  const nextCatalog = nextCred
                    ? models.filter((m) => m.provider_slug === nextCred.provider_slug)
                    : [];
                  onChange({
                    ai1CredentialId: nextId,
                    ai1ModelId: nextCatalog[0]?.model_id || form.ai1ModelId,
                  });
                }}
                className="w-full rounded-xl border border-[rgba(148,176,212,0.18)] bg-[#0F192B] px-3 py-2 text-xs text-[#EEF3F9] focus:border-[#D8B268] focus:outline-none"
              >
                <option value="">Default Provider Aktif ({dualStatus?.config.ai1.provider_slug || 'auto'})</option>
                {creds.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.provider_name} — {c.label} ({c.key_masked_display})
                  </option>
                ))}
              </select>
            </div>

            <div>
              <FieldLabel hint="Pilih dari katalog atau ketik manual">Model ID AI 1</FieldLabel>
              {ai1Models.length > 0 && (
                <select
                  value={ai1Models.some((m) => m.model_id === form.ai1ModelId) ? form.ai1ModelId : ''}
                  onChange={(e) => {
                    if (e.target.value) onChange({ ai1ModelId: e.target.value });
                  }}
                  className="mb-1.5 w-full rounded-xl border border-[rgba(148,176,212,0.16)] bg-[#0F192B] px-3 py-2 text-xs font-mono-num text-[#EEF3F9] focus:border-[#D8B268] focus:outline-none"
                >
                  <option value="">— Pilih dari Katalog Model ({ai1Models.length}) —</option>
                  {ai1Models.slice(0, 60).map((m) => (
                    <option key={m.id} value={m.model_id}>
                      {m.model_id}
                    </option>
                  ))}
                </select>
              )}
              <TextInput
                mono
                value={form.ai1ModelId}
                onChange={(e) => onChange({ ai1ModelId: e.target.value })}
                placeholder="Contoh: deepseek-v4.1-flash / gpt-4.1"
              />
            </div>
          </div>
        </div>

        {/* AI 2 Slot */}
        <div className="rounded-xl border border-[#D8B268]/35 bg-[#070D18] p-4 space-y-3">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <ShieldCheck className="h-4 w-4 text-[#F0C985]" />
              <div>
                <p className="font-display text-xs font-extrabold text-[#EEF3F9]">
                  AI 2 — Independent Blind Validator
                </p>
                <p className="text-[10px] text-[#92A4BC]">
                  Membaca market secara blind lalu mengkritisi AI 1 (APPROVE / REJECT / WAIT / CONFLICT).
                </p>
              </div>
            </div>
            <StatusPill tone="gold">VALIDATOR</StatusPill>
          </div>

          <div className="space-y-2.5">
            <div>
              <FieldLabel>Provider &amp; Kredensial BYOK AI 2 (Disarankan Berbeda)</FieldLabel>
              <select
                value={form.ai2CredentialId}
                onChange={(e) => {
                  const nextId = e.target.value;
                  const nextCred = credById(nextId);
                  const nextCatalog = nextCred
                    ? models.filter((m) => m.provider_slug === nextCred.provider_slug)
                    : [];
                  onChange({
                    ai2CredentialId: nextId,
                    ai2ModelId: nextCatalog[0]?.model_id || '',
                  });
                }}
                className="w-full rounded-xl border border-[rgba(148,176,212,0.18)] bg-[#0F192B] px-3 py-2 text-xs text-[#EEF3F9] focus:border-[#D8B268] focus:outline-none"
              >
                <option value="">Default Provider Aktif ({dualStatus?.config.ai2.provider_slug || 'auto'})</option>
                {creds.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.provider_name} — {c.label} ({c.key_masked_display})
                  </option>
                ))}
              </select>
            </div>

            <div>
              <FieldLabel hint="Model berbeda memperkuat independensi">Model ID AI 2</FieldLabel>
              {ai2Models.length > 0 && (
                <select
                  value={ai2Models.some((m) => m.model_id === form.ai2ModelId) ? form.ai2ModelId : ''}
                  onChange={(e) => {
                    if (e.target.value) onChange({ ai2ModelId: e.target.value });
                  }}
                  className="mb-1.5 w-full rounded-xl border border-[rgba(148,176,212,0.16)] bg-[#0F192B] px-3 py-2 text-xs font-mono-num text-[#EEF3F9] focus:border-[#D8B268] focus:outline-none"
                >
                  <option value="">— Pilih dari Katalog Model ({ai2Models.length}) —</option>
                  {ai2Models.slice(0, 60).map((m) => (
                    <option key={m.id} value={m.model_id}>
                      {m.model_id}
                    </option>
                  ))}
                </select>
              )}
              <TextInput
                mono
                value={form.ai2ModelId}
                onChange={(e) => onChange({ ai2ModelId: e.target.value })}
                placeholder="Contoh: gemini-2.5-pro / claude-sonnet-4 / gpt-4o"
              />
            </div>
          </div>
        </div>
      </div>

      {sameChoiceWarning && (
        <AlertBanner
          tone="warning"
          title="Rekomendasi Independensi Model Dual-AI"
          action={
            <Button variant="secondary" size="xs" onClick={onGoToProviders}>
              Tambah Provider ke-2
            </Button>
          }
        >
          AI 1 dan AI 2 saat ini menggunakan provider/model yang sama. Untuk validasi lintas-otak terbaik,
          tambahkan API key provider ke-2 di tab <strong>Providers &amp; Models</strong> lalu pilih sebagai AI 2.
        </AlertBanner>
      )}

      {/* 3-Mode Execution Policy Selector */}
      <div className="rounded-xl border border-[rgba(148,176,212,0.14)] bg-[#070D18] p-4 space-y-4">
        <div className="space-y-2">
          <p className="text-xs font-bold text-[#F0C985]">Mode Eksekusi Dual-AI Consensus</p>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5">
            {EXEC_MODES.map((em) => {
              const active = form.executionMode === em.id;
              return (
                <button
                  key={em.id}
                  type="button"
                  onClick={() => onChange({ executionMode: em.id })}
                  className={`rounded-xl border p-3 text-left transition cursor-pointer space-y-1 ${
                    active
                      ? 'border-[#D8B268] bg-[#D8B268]/14 shadow-sm'
                      : 'border-[rgba(148,176,212,0.14)] bg-[#0F192B]/60 hover:border-[#D8B268]/40'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className={`text-xs font-extrabold ${active ? 'text-[#F0C985]' : 'text-[#EEF3F9]'}`}>
                      {em.title}
                    </span>
                    <StatusPill tone={em.id === 'AUTOMATIC' ? 'warning' : em.id === 'MANUAL_APPROVAL' ? 'gold' : 'teal'}>
                      {em.badge}
                    </StatusPill>
                  </div>
                  <p className="text-[11px] text-[#92A4BC] leading-relaxed">{em.desc}</p>
                </button>
              );
            })}
          </div>
        </div>

        {/* Execution Switches */}
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3 pt-2 border-t border-[rgba(148,176,212,0.1)]">
          <div className="flex items-center justify-between gap-2 rounded-xl border border-[rgba(148,176,212,0.12)] bg-[#0F192B]/60 p-3">
            <div>
              <p className="text-xs font-bold text-[#EEF3F9]">Direct Market (BUY/SELL NOW)</p>
              <p className="text-[10px] text-[#92A4BC]">Izinkan eksekusi market langsung selain Limit.</p>
            </div>
            <InstitutionalSwitch
              checked={form.marketExecEnabled}
              tone="gold"
              onChange={(v) => onChange({ marketExecEnabled: v })}
            />
          </div>

          <div className="flex items-center justify-between gap-2 rounded-xl border border-[rgba(148,176,212,0.12)] bg-[#0F192B]/60 p-3">
            <div>
              <p className="text-xs font-bold text-[#EEF3F9]">Scanner Pre-Filter</p>
              <p className="text-[10px] text-[#92A4BC]">Lewati market datar saat auto sync (0 token).</p>
            </div>
            <InstitutionalSwitch
              checked={form.scannerPrefilter}
              tone="teal"
              onChange={(v) => onChange({ scannerPrefilter: v })}
            />
          </div>

          <div className="flex items-center justify-between gap-2 rounded-xl border border-[rgba(148,176,212,0.12)] bg-[#0F192B]/60 p-3">
            <div>
              <p className="text-xs font-bold text-[#EEF3F9]">Auto Re-Analysis</p>
              <p className="text-[10px] text-[#92A4BC]">Analisa ulang otomatis jika harga drift / expired.</p>
            </div>
            <InstitutionalSwitch
              checked={form.autoReanalysis}
              tone="positive"
              onChange={(v) => onChange({ autoReanalysis: v })}
            />
          </div>
        </div>

        {form.marketExecEnabled && isLive && (
          <div className="space-y-2 rounded-xl border border-[#F0525A]/50 bg-[#F0525A]/10 p-3">
            <label className="flex items-start gap-2 text-[11px] text-[#EEF3F9] cursor-pointer">
              <input
                type="checkbox"
                checked={form.liveMktConfirm}
                onChange={(e) => onChange({ liveMktConfirm: e.target.checked })}
                className="mt-0.5 accent-[#F0525A]"
              />
              <span>Saya memahami risiko Direct Market Execution pada akun LIVE</span>
            </label>
            <TextInput
              value={form.liveMktPhrase}
              onChange={(e) => onChange({ liveMktPhrase: e.target.value })}
              placeholder="Ketik: ENABLE LIVE MARKET EXECUTION"
            />
          </div>
        )}

        {/* Numerical Thresholds */}
        <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
          <div>
            <FieldLabel hint="0–100%">Min Confidence</FieldLabel>
            <TextInput
              type="number"
              mono
              min={0}
              max={100}
              value={form.minConfidence}
              onChange={(e) => onChange({ minConfidence: e.target.value })}
            />
          </div>
          <div>
            <FieldLabel hint="10–120 dtk">Timeout AI</FieldLabel>
            <TextInput
              type="number"
              mono
              min={10}
              max={120}
              value={form.timeoutSec}
              onChange={(e) => onChange({ timeoutSec: e.target.value })}
            />
          </div>
          <div>
            <FieldLabel hint="0–3x">Max Retry</FieldLabel>
            <TextInput
              type="number"
              mono
              min={0}
              max={3}
              value={form.maxRetries}
              onChange={(e) => onChange({ maxRetries: e.target.value })}
            />
          </div>
          <div>
            <FieldLabel hint="60–1800 dtk">Signal TTL</FieldLabel>
            <TextInput
              type="number"
              mono
              min={60}
              max={1800}
              value={form.signalTtlSec}
              onChange={(e) => onChange({ signalTtlSec: e.target.value })}
            />
          </div>
          <div>
            <FieldLabel hint="10–2000 pts">Max Drift</FieldLabel>
            <TextInput
              type="number"
              mono
              min={10}
              max={2000}
              value={form.maxPriceDriftPoints}
              onChange={(e) => onChange({ maxPriceDriftPoints: e.target.value })}
            />
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 pt-3 border-t border-[rgba(148,176,212,0.1)]">
          <p className="text-[11px] text-[#92A4BC]">
            Fail-Closed: timeout / error / konflik arah / reject pada salah satu AI otomatis <strong>HOLD / NO TRADE</strong>.
          </p>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="secondary"
              size="sm"
              loading={analyzing}
              disabled={busy || !aiEnabled}
              icon={<Play className="h-3.5 w-3.5 text-[#F0C985]" />}
              onClick={onRunNow}
            >
              {analyzing ? 'Menjalankan 2 AI...' : 'Tes Dual-AI Sekarang'}
            </Button>
            <Button variant="gold" size="sm" loading={busy} onClick={onSave}>
              Simpan &amp; Aktifkan Dual-AI
            </Button>
          </div>
        </div>
      </div>

      {/* Latest Dual-AI Consensus Preview */}
      <div className="rounded-xl border border-[rgba(148,176,212,0.14)] bg-[#070D18] p-4 space-y-3">
        <SectionHeader
          title="Hasil Dual-AI Consensus Terbaru"
          right={
            latestRun ? (
              <div className="flex items-center gap-1.5 flex-wrap">
                <StatusPill tone={consensusTone(latestRun.consensus.status)}>
                  {latestRun.consensus.status}
                </StatusPill>
                <StatusPill tone="neutral">{latestRun.consensus.execution_status}</StatusPill>
              </div>
            ) : undefined
          }
        />

        {!latestRun ? (
          <EmptyState
            compact
            title="Belum ada riwayat analisis Dual-AI"
            description="Pilih AI 1 & AI 2 lalu klik 'Simpan & Aktifkan Dual-AI' atau 'Tes Dual-AI Sekarang'."
          />
        ) : (
          <div className="space-y-3">
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
              <div className="rounded-xl border border-[#1ED3D4]/25 bg-[#0F192B] p-3 space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-bold text-[#1ED3D4]">
                    AI 1: {latestRun.ai1.provider_slug.toUpperCase()} / {latestRun.ai1.model_id}
                  </span>
                  <StatusPill
                    tone={
                      latestRun.ai1.direction === 'BUY'
                        ? 'positive'
                        : latestRun.ai1.direction === 'SELL'
                          ? 'negative'
                          : 'neutral'
                    }
                  >
                    {latestRun.ai1.direction} ({latestRun.ai1.confidence.toFixed(0)}%)
                  </StatusPill>
                </div>
                <p className="font-mono-num text-[11px] text-[#EEF3F9]">
                  {latestRun.ai1.order_type} • Entry {latestRun.ai1.entry_price ?? '—'} • SL{' '}
                  <span className="text-[#F0525A]">{latestRun.ai1.stop_loss ?? '—'}</span> • TP1{' '}
                  <span className="text-[#16C784]">{latestRun.ai1.take_profit_1 ?? '—'}</span>
                </p>
                <p className="text-[11px] text-[#92A4BC] leading-relaxed">
                  {latestRun.ai1.reason || '—'}
                </p>
              </div>

              <div className="rounded-xl border border-[#D8B268]/25 bg-[#0F192B] p-3 space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-bold text-[#F0C985]">
                    AI 2: {latestRun.ai2.provider_slug.toUpperCase()} / {latestRun.ai2.model_id}
                  </span>
                  <StatusPill
                    tone={
                      latestRun.ai2.verdict === 'APPROVE'
                        ? 'positive'
                        : latestRun.ai2.verdict === 'WAIT'
                          ? 'teal'
                          : 'warning'
                    }
                  >
                    {latestRun.ai2.verdict} ({latestRun.ai2.confidence.toFixed(0)}%)
                  </StatusPill>
                </div>
                <p className="font-mono-num text-[11px] text-[#EEF3F9]">
                  Blind Bias: <strong>{latestRun.ai2.blind_bias || '—'}</strong> •{' '}
                  {latestRun.ai2.stage2_called ? 'Stage 2 Critique' : 'Short-Circuited'}
                </p>
                <p className="text-[11px] text-[#92A4BC] leading-relaxed">
                  {latestRun.ai2.critique || latestRun.ai2.blind_summary || '—'}
                </p>
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[rgba(148,176,212,0.12)] bg-[#0F192B]/60 px-3 py-2 text-[11px]">
              <p className="text-[#EEF3F9]">
                <strong className="text-[#F0C985]">Consensus Engine:</strong> {latestRun.consensus.reason}
              </p>
              <span className="font-mono-num text-[#92A4BC] whitespace-nowrap">
                {latestRun.metrics.total_latency_ms} ms • {latestRun.metrics.total_tokens.toLocaleString()} tok • $
                {latestRun.metrics.total_estimated_cost_usd.toFixed(4)}
              </span>
            </div>

            {latestRun.consensus.risk_rejections.length > 0 && (
              <div className="flex items-start gap-2 rounded-lg border border-[#F0525A]/40 bg-[#F0525A]/10 px-3 py-2 text-[11px] text-[#F0525A]">
                <AlertTriangle className="h-3.5 w-3.5 mt-0.5 shrink-0" />
                <span>Risk Engine Reject: {latestRun.consensus.risk_rejections.join('; ')}</span>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
};
