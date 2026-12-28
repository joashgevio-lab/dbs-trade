import React, { useEffect, useState } from 'react';
import {
  Activity,
  BrainCircuit,
  CheckCircle2,
  Clock,
  KeyRound,
  Play,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Trash2,
} from 'lucide-react';
import { dbsApi } from '../api/client';
import type {
  AIActiveConfig,
  AICostStats,
  AICredentialItem,
  AIModelItem,
  AIOperatingMode,
  AIProviderItem,
  AIUsageStats,
  FullAIAnalysisRecord,
  FullAIModeStatus,
  PendingEvaluationRecord,
} from '../types/api';

interface AiCenterPageProps {
  onGlobalRefresh: () => void;
  onNotify: (msg: string, isError?: boolean) => void;
}

export const AiCenterPage: React.FC<AiCenterPageProps> = ({ onGlobalRefresh, onNotify }) => {
  const [providers, setProviders] = useState<AIProviderItem[]>([]);
  const [creds, setCreds] = useState<AICredentialItem[]>([]);
  const [models, setModels] = useState<AIModelItem[]>([]);
  const [activeCfg, setActiveCfg] = useState<AIActiveConfig | null>(null);
  const [usage, setUsage] = useState<AIUsageStats | null>(null);
  const [cost, setCost] = useState<AICostStats | null>(null);

  const [selectedProvider, setSelectedProvider] = useState('openai');
  const [label, setLabel] = useState('BYOK Key Utama');
  const [apiKey, setApiKey] = useState('');
  const [customBaseUrl, setCustomBaseUrl] = useState('');
  const [manualModel, setManualModel] = useState('');
  const [monthlyBudget, setMonthlyBudget] = useState('10');
  const [dailyLimit, setDailyLimit] = useState('100');
  const [busy, setBusy] = useState(false);

  // v2.0.4 AI Master Switch, 3-Mode Selector (STANDARD / FULL_AI / HYBRID) & Full AI state
  const [initialLoaded, setInitialLoaded] = useState(false);
  const [fullAiStatus, setFullAiStatus] = useState<FullAIModeStatus | null>(null);
  const [fullAiHistory, setFullAiHistory] = useState<FullAIAnalysisRecord[]>([]);
  const [pendingEvals, setPendingEvals] = useState<PendingEvaluationRecord[]>([]);
  const [aiEnabled, setAiEnabled] = useState(true);
  const [aiMode, setAiMode] = useState<AIOperatingMode>('STANDARD');
  const [marketExecEnabled, setMarketExecEnabled] = useState(false);
  const [liveMktConfirm, setLiveMktConfirm] = useState(false);
  const [liveMktPhrase, setLiveMktPhrase] = useState('');
  const [maxMods, setMaxMods] = useState('3');
  const [cooldownSec, setCooldownSec] = useState('120');
  const [maxSlippage, setMaxSlippage] = useState('25');
  const [minConfidence, setMinConfidence] = useState('65');
  const [analyzing, setAnalyzing] = useState(false);

  const loadAll = async () => {
    try {
      const [p, c, m, cfg, u, cs, fai, hist, pevals] = await Promise.all([
        dbsApi.aiProviders(),
        dbsApi.aiCredentials(),
        dbsApi.aiModels(),
        dbsApi.aiActiveConfig(),
        dbsApi.aiUsage(),
        dbsApi.aiCost(),
        dbsApi.fullAiStatus().catch(() => null),
        dbsApi.fullAiHistory(15).catch(() => [] as FullAIAnalysisRecord[]),
        dbsApi.pendingEvaluations(15).catch(() => [] as PendingEvaluationRecord[]),
      ]);
      setProviders(p);
      setCreds(c);
      setModels(m);
      setActiveCfg(cfg);
      setUsage(u);
      setCost(cs);
      setFullAiStatus(fai);
      setFullAiHistory(hist);
      setPendingEvals(pevals);
      if (fai) {
        const resolvedMode: AIOperatingMode =
          fai.config.ai_operating_mode || (fai.config.full_ai_mode_enabled ? 'FULL_AI' : 'STANDARD');
        setAiEnabled(fai.config.ai_enabled ?? true);
        setAiMode(resolvedMode);
        setMarketExecEnabled(fai.config.market_execution_enabled);
        setMaxMods(String(fai.config.max_pending_modifications));
        setCooldownSec(String(fai.config.pending_reanalysis_cooldown_sec));
        setMaxSlippage(String(fai.config.max_market_slippage_points));
        setMinConfidence(String(fai.config.min_confidence ?? 65));
      }
      if (cfg.provider_slug) setSelectedProvider(cfg.provider_slug);
      if (cfg.model_id) setManualModel(cfg.model_id);
      setMonthlyBudget(String(cfg.monthly_budget_usd));
      setDailyLimit(String(cfg.daily_request_limit));
      setInitialLoaded(true);
    } catch (err) {
      setInitialLoaded(true);
      onNotify((err as Error).message, true);
    }
  };

  const handleSaveFullAiConfig = async (overrides?: {
    ai_enabled?: boolean;
    ai_operating_mode?: AIOperatingMode;
  }) => {
    setBusy(true);
    try {
      const nextEnabled = overrides?.ai_enabled ?? aiEnabled;
      const nextMode = overrides?.ai_operating_mode ?? aiMode;
      const nextFullOn = nextMode === 'FULL_AI' || nextMode === 'HYBRID';
      const parsedMinConf = Number(minConfidence);
      const safeMinConf = Number.isFinite(parsedMinConf) ? Math.max(0, Math.min(100, parsedMinConf)) : 65;
      await dbsApi.updateFullAiConfig({
        ai_enabled: nextEnabled,
        ai_operating_mode: nextMode,
        full_ai_mode_enabled: nextFullOn,
        market_execution_enabled: marketExecEnabled,
        confirm_live_market_execution: liveMktConfirm,
        confirmation_phrase: liveMktPhrase,
        max_pending_modifications: Math.max(0, Math.min(10, Number(maxMods) || 0)),
        pending_reanalysis_cooldown_sec: Math.max(30, Math.min(3600, Number(cooldownSec) || 120)),
        max_market_slippage_points: Math.max(1, Math.min(1000, Number(maxSlippage) || 25)),
        min_confidence: safeMinConf,
      });
      setAiEnabled(nextEnabled);
      setAiMode(nextMode);
      setLiveMktPhrase('');
      const modeDesc =
        !nextEnabled
          ? 'AI Center DINONAKTIFKAN (PAUSED — 0 token, API key tetap tersimpan).'
          : nextMode === 'HYBRID'
            ? `Mode FULL AI + STANDARD (Hybrid Opsi A) aktif — Min Conf ${safeMinConf}%, Market Exec ${marketExecEnabled ? 'ON' : 'OFF'}.`
            : nextMode === 'FULL_AI'
              ? `FULL AI MODE aktif — Min Conf ${safeMinConf}%, Market Exec ${marketExecEnabled ? 'ON' : 'OFF'}.`
              : 'Mode STANDARD (Scanner + AI Konfirmasi) aktif.';
      onNotify(modeDesc);
      await loadAll();
      onGlobalRefresh();
    } catch (err) {
      onNotify((err as Error).message, true);
    } finally {
      setBusy(false);
    }
  };

  const handleRunFullAiNow = async () => {
    setAnalyzing(true);
    try {
      const res = await dbsApi.runFullAiAnalyze();
      const labelTxt = res.decision || res.action || res.status;
      onNotify(`[${res.mode}] ${labelTxt} — ${res.reason}`);
      await loadAll();
      onGlobalRefresh();
    } catch (err) {
      onNotify((err as Error).message, true);
    } finally {
      setAnalyzing(false);
    }
  };

  useEffect(() => {
    void loadAll();
  }, []);

  const handleSaveKey = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      await dbsApi.createAiCredential({
        provider_slug: selectedProvider,
        label,
        api_key: apiKey,
        custom_base_url: selectedProvider === 'custom' ? customBaseUrl : null,
      });
      setApiKey('');
      onNotify('BYOK API key terenkripsi & tersimpan di backend (tidak pernah disimpan di browser).');
      await loadAll();
    } catch (err) {
      onNotify((err as Error).message, true);
    } finally {
      setBusy(false);
    }
  };

  const handleTest = async (credId: string) => {
    setBusy(true);
    try {
      const res = await dbsApi.testAiConnection(credId);
      onNotify(
        res.ok
          ? `Koneksi OK (${res.latency_ms} ms): ${res.message}`
          : `Test gagal (${res.status}): ${res.message}`,
        !res.ok
      );
      await loadAll();
    } catch (err) {
      onNotify((err as Error).message, true);
    } finally {
      setBusy(false);
    }
  };

  const handleRefreshCatalog = async (providerSlug: string, credId: string) => {
    setBusy(true);
    try {
      const res = await dbsApi.refreshAiModels(providerSlug, credId);
      setSelectedProvider(providerSlug);
      onNotify(`Katalog ${providerSlug.toUpperCase()} diperbarui: ${res.models_synced} model (${res.source_type}).`);
      await loadAll();
    } catch (err) {
      onNotify((err as Error).message, true);
    } finally {
      setBusy(false);
    }
  };

  const handleActivate = async (providerSlug: string, modelId: string) => {
    const matchingCred = creds.find((c) => c.provider_slug === providerSlug) || creds[0];
    if (!matchingCred) {
      onNotify('Tambahkan kredensial BYOK terlebih dahulu.', true);
      return;
    }
    setBusy(true);
    try {
      await dbsApi.updateAiActiveConfig({
        provider_slug: providerSlug,
        credential_id: matchingCred.id,
        model_id: modelId,
        monthly_budget_usd: Number(monthlyBudget) || 10,
        daily_request_limit: Number(dailyLimit) || 100,
        hard_stop_on_budget: true,
        fallback_enabled: false,
      });
      onNotify(`AI Aktif: ${providerSlug.toUpperCase()} / ${modelId}`);
      await loadAll();
      onGlobalRefresh();
    } catch (err) {
      onNotify((err as Error).message, true);
    } finally {
      setBusy(false);
    }
  };

  const providerModels = models.filter((m) => m.provider_slug === selectedProvider);

  if (!initialLoaded) {
    return (
      <div className="dbs-card p-8 text-center text-xs text-[#8998AC]">
        Memuat konfigurasi AI Center v2.0.4...
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="dbs-card-gold p-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-lg font-extrabold text-[#F0F4F8] flex items-center gap-2">
            <BrainCircuit className="h-5 w-5 text-[#19C7C8]" /> AI Center (v2.0.4 — Master Control &amp; BYOK)
          </h1>
          <p className="text-xs text-[#8998AC]">
            Kontrol penuh: Toggle AI Aktif ON/OFF, Mode Standard, Full AI Mode, atau Hybrid (Full AI + Standard Opsi A).
          </p>
        </div>
        <div className="text-xs tabular-nums flex items-center gap-2 flex-wrap">
          <button
            type="button"
            disabled={busy}
            onClick={() => void handleSaveFullAiConfig({ ai_enabled: !aiEnabled })}
            className={`rounded-lg border px-3 py-1 font-extrabold transition ${
              aiEnabled
                ? 'border-[#16C784]/60 bg-[#16C784]/20 text-[#16C784]'
                : 'border-[#EA5B62]/60 bg-[#EA5B62]/20 text-[#EA5B62]'
            }`}
          >
            {aiEnabled ? 'AI AKTIF: ON' : 'AI AKTIF: OFF (PAUSED)'}
          </button>
          <span
            className={`rounded-lg border px-2.5 py-1 font-bold ${
              !aiEnabled
                ? 'border-[#EA5B62]/45 bg-[#EA5B62]/10 text-[#EA5B62]'
                : aiMode === 'HYBRID'
                  ? 'border-[#19C7C8]/50 bg-[#19C7C8]/15 text-[#19C7C8]'
                  : aiMode === 'FULL_AI'
                    ? 'border-[#16C784]/50 bg-[#16C784]/15 text-[#16C784]'
                    : 'border-[rgba(145,170,200,0.25)] bg-[#0B1422] text-[#8998AC]'
            }`}
          >
            {aiMode === 'HYBRID'
              ? 'MODE: FULL AI + STANDARD'
              : aiMode === 'FULL_AI'
                ? 'MODE: FULL AI'
                : 'MODE: STANDARD'}
          </span>
          <span className="rounded-lg border border-[#D6AE63]/45 bg-[#D6AE63]/15 px-3 py-1 font-bold text-[#D6AE63]">
            Aktif: {activeCfg?.provider_slug?.toUpperCase() || 'BELUM DIPILIH'} / {activeCfg?.model_id || '—'}
          </span>
        </div>
      </div>

      {/* v2.0.4 AI Mode Control, Breakdown & Monitor */}
      {fullAiStatus && (
        <div className="space-y-4">
          <div className="dbs-card p-4 space-y-4 border-[#19C7C8]/30">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="font-display text-sm font-extrabold text-[#19C7C8] flex items-center gap-2">
                  <Sparkles className="h-4 w-4 text-[#D6AE63]" /> AI EXECUTION &amp; ANALYSIS CONTROL (v2.0.4 — {fullAiStatus.symbol})
                </h2>
                <p className="text-[11px] text-[#8998AC]">
                  Pilih toggle AI Aktif, Mode Standard / Full AI / Hybrid (Full AI + Standard Opsi A), dan Direct Market Execution (BUY_NOW / SELL_NOW).
                </p>
              </div>
              <button
                type="button"
                disabled={analyzing || busy || !aiEnabled}
                onClick={handleRunFullAiNow}
                className="inline-flex items-center gap-1.5 rounded-xl bg-[#D6AE63] px-3.5 py-2 text-xs font-extrabold text-[#070D17] hover:bg-[#D6AE63]/90 disabled:opacity-50"
              >
                <Play className="h-3.5 w-3.5" />
                {!aiEnabled
                  ? 'AI Sedang OFF'
                  : analyzing
                    ? 'Menganalisis...'
                    : 'Jalankan Analisis AI Sekarang'}
              </button>
            </div>

            {/* Safety Status Bar */}
            <div className="flex flex-wrap gap-2 text-[11px] tabular-nums">
              <span
                className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 font-semibold ${
                  fullAiStatus.safety_status.risk_engine_active
                    ? 'border-[#16C784]/40 bg-[#16C784]/10 text-[#16C784]'
                    : 'border-[#EA5B62]/40 bg-[#EA5B62]/10 text-[#EA5B62]'
                }`}
              >
                <ShieldCheck className="h-3.5 w-3.5" />
                Risk Engine: {fullAiStatus.safety_status.risk_engine_active ? 'AKTIF' : 'BELUM DIKONFIRMASI'}
              </span>
              <span className="inline-flex items-center gap-1 rounded-lg border border-[rgba(145,170,200,0.2)] bg-[#0B1422] px-2.5 py-1 font-semibold text-[#F0F4F8]">
                <Activity className="h-3.5 w-3.5 text-[#19C7C8]" />
                Cycle Lock: {fullAiStatus.safety_status.single_active_cycle_lock}
              </span>
              <span
                className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 font-semibold ${
                  fullAiStatus.safety_status.reconciliation_status === 'OK'
                    ? 'border-[#16C784]/40 bg-[#16C784]/10 text-[#16C784]'
                    : 'border-[#E8B85C]/40 bg-[#E8B85C]/10 text-[#E8B85C]'
                }`}
              >
                MT5 EA: {fullAiStatus.safety_status.mt5_ea_status} / Reconcile: {fullAiStatus.safety_status.reconciliation_status}
              </span>
              <span
                className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 font-semibold ${
                  fullAiStatus.safety_status.market_execution_allowed_now
                    ? 'border-[#E8B85C]/50 bg-[#E8B85C]/15 text-[#E8B85C]'
                    : 'border-[rgba(145,170,200,0.2)] bg-[#0B1422] text-[#8998AC]'
                }`}
              >
                Market Exec (BUY_NOW/SELL_NOW): {fullAiStatus.safety_status.market_execution_allowed_now ? 'OPT-IN ON' : 'OFF (Limit Only)'}
              </span>
            </div>

            {/* Config Controls (v2.0.4: Master AI Toggle + 3 Modes + Market Execution + Params) */}
            <div className="grid grid-cols-1 md:grid-cols-12 gap-3 rounded-xl border border-[rgba(145,170,200,0.14)] bg-[#0B1422] p-3.5 text-xs">
              <div className="md:col-span-12 grid grid-cols-1 sm:grid-cols-4 gap-2 pb-2 border-b border-[rgba(145,170,200,0.12)]">
                <button
                  type="button"
                  onClick={() => setAiEnabled((v) => !v)}
                  className={`rounded-xl border p-2.5 text-left transition ${
                    aiEnabled
                      ? 'border-[#16C784] bg-[#16C784]/15 text-[#16C784]'
                      : 'border-[#EA5B62] bg-[#EA5B62]/15 text-[#EA5B62]'
                  }`}
                >
                  <div className="font-extrabold text-xs">{aiEnabled ? '● AI Aktif: ON' : '○ AI Aktif: OFF'}</div>
                  <div className="text-[10px] text-[#B7C4D6] mt-0.5">
                    {aiEnabled ? 'AI aktif menganalisa sesuai mode' : 'Pause AI (0 token, API key aman)'}
                  </div>
                </button>
                {(
                  [
                    {
                      id: 'STANDARD' as AIOperatingMode,
                      title: 'Standard Mode',
                      desc: 'Scanner dulu → AI konfirmasi (Limit)',
                    },
                    {
                      id: 'FULL_AI' as AIOperatingMode,
                      title: 'Full AI Mode',
                      desc: 'AI analisa MTF penuh → BUY/SELL NOW',
                    },
                    {
                      id: 'HYBRID' as AIOperatingMode,
                      title: 'Full AI + Standard',
                      desc: 'Opsi A: Scanner filter → Full AI eksekusi',
                    },
                  ] as const
                ).map((m) => (
                  <button
                    key={m.id}
                    type="button"
                    onClick={() => {
                      setAiMode(m.id);
                    }}
                    className={`rounded-xl border p-2.5 text-left transition ${
                      aiMode === m.id
                        ? 'border-[#D6AE63] bg-[#D6AE63]/18 text-[#D6AE63]'
                        : 'border-[rgba(145,170,200,0.16)] bg-[#070D17] text-[#8998AC] hover:border-[#19C7C8]/40'
                    }`}
                  >
                    <div className="font-extrabold text-xs">{m.title}</div>
                    <div className="text-[10px] text-[#B7C4D6] mt-0.5">{m.desc}</div>
                  </button>
                ))}
              </div>

              <div className="md:col-span-4 space-y-2">
                <label className="flex items-center gap-2 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={marketExecEnabled}
                    onChange={(e) => setMarketExecEnabled(e.target.checked)}
                    className="h-4 w-4 accent-[#E8B85C]"
                  />
                  <span className="font-semibold text-[#E8B85C]">
                    Direct Market Execution (BUY_NOW / SELL_NOW)
                  </span>
                </label>
                <p className="text-[10px] text-[#8998AC]">
                  Saat aktif, Full AI / Hybrid langsung open BUY_NOW atau SELL_NOW (tanpa pending limit &amp; tanpa cancel).
                </p>
                {marketExecEnabled && fullAiStatus.environment === 'LIVE' && (
                  <div className="space-y-1.5 rounded-lg border border-[#EA5B62]/45 bg-[#EA5B62]/10 p-2.5">
                    <label className="flex items-center gap-1.5 text-[11px] text-[#F0F4F8]">
                      <input
                        type="checkbox"
                        checked={liveMktConfirm}
                        onChange={(e) => setLiveMktConfirm(e.target.checked)}
                        className="accent-[#EA5B62]"
                      />
                      Saya memahami risiko Market Execution pada akun LIVE
                    </label>
                    <input
                      value={liveMktPhrase}
                      onChange={(e) => setLiveMktPhrase(e.target.value)}
                      placeholder="Ketik: ENABLE LIVE MARKET EXECUTION"
                      className="w-full rounded-lg border border-[#EA5B62]/40 bg-[#070D17] px-2.5 py-1.5 text-[11px] text-[#F0F4F8]"
                    />
                  </div>
                )}
              </div>

              <div className="md:col-span-2">
                <label className="block text-[11px] text-[#D6AE63] font-semibold mb-1">
                  Min Confidence (%)
                </label>
                <input
                  type="number"
                  min={0}
                  max={100}
                  value={minConfidence}
                  onChange={(e) => setMinConfidence(e.target.value)}
                  placeholder="0 = tanpa batas"
                  className="w-full rounded-lg border border-[#D6AE63]/40 bg-[#070D17] px-2.5 py-1.5 text-[#F0F4F8] tabular-nums"
                />
                <p className="mt-1 text-[10px] text-[#8998AC]">0 = langsung open sinyal AI</p>
              </div>
              <div className="md:col-span-2">
                <label className="block text-[11px] text-[#8998AC] mb-1">Max Modify Pending</label>
                <input
                  type="number"
                  min={0}
                  max={10}
                  value={maxMods}
                  onChange={(e) => setMaxMods(e.target.value)}
                  className="w-full rounded-lg border border-[rgba(145,170,200,0.2)] bg-[#070D17] px-2.5 py-1.5 text-[#F0F4F8] tabular-nums"
                />
              </div>
              <div className="md:col-span-2">
                <label className="block text-[11px] text-[#8998AC] mb-1">Cooldown Re-Eval (dtk)</label>
                <input
                  type="number"
                  min={30}
                  max={3600}
                  value={cooldownSec}
                  onChange={(e) => setCooldownSec(e.target.value)}
                  className="w-full rounded-lg border border-[rgba(145,170,200,0.2)] bg-[#070D17] px-2.5 py-1.5 text-[#F0F4F8] tabular-nums"
                />
              </div>
              <div className="md:col-span-2">
                <label className="block text-[11px] text-[#8998AC] mb-1">Max Slippage (pts)</label>
                <input
                  type="number"
                  min={1}
                  max={1000}
                  value={maxSlippage}
                  onChange={(e) => setMaxSlippage(e.target.value)}
                  className="w-full rounded-lg border border-[rgba(145,170,200,0.2)] bg-[#070D17] px-2.5 py-1.5 text-[#F0F4F8] tabular-nums"
                />
              </div>
              <div className="md:col-span-12 flex flex-wrap items-center justify-between gap-2 pt-1 border-t border-[rgba(145,170,200,0.1)]">
                <p className="text-[11px] text-[#8998AC]">
                  Single Cycle Lock aktif: jika sudah ada posisi terbuka di MT5, AI otomatis menunggu posisi close sebelum analisa &amp; entry berikutnya (0 token saat posisi berjalan).
                </p>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void handleSaveFullAiConfig()}
                  className="rounded-xl bg-[#19C7C8] px-5 py-2 text-xs font-extrabold text-[#070D17] hover:bg-[#19C7C8]/90 disabled:opacity-50"
                >
                  Simpan Mode AI
                </button>
              </div>
            </div>

            {/* Latest AI Analysis Breakdown + Active Pending Re-Analysis Monitor */}
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
              <div className="lg:col-span-7 rounded-xl border border-[rgba(145,170,200,0.14)] bg-[#0B1422] p-3.5 space-y-2.5 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-bold text-[#F0F4F8]">AI Market Analysis Breakdown Terbaru</span>
                  {fullAiStatus.latest_analysis && (
                    <span className="rounded-md bg-[#19C7C8]/15 border border-[#19C7C8]/40 px-2 py-0.5 text-[11px] font-bold text-[#19C7C8]">
                      {fullAiStatus.latest_analysis.decision} • {fullAiStatus.latest_analysis.confidence.toFixed(0)}%
                    </span>
                  )}
                </div>

                {!fullAiStatus.latest_analysis ? (
                  <p className="text-[#8998AC] py-4 text-center">
                    Belum ada hasil FULL AI ANALYSIS. Tekan <strong>Jalankan Analisis AI Sekarang</strong> setelah candle MT5 tersinkron.
                  </p>
                ) : (
                  <>
                    <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 tabular-nums">
                      <div className="rounded-lg bg-[#070D17] p-2">
                        <p className="text-[10px] text-[#8998AC]">Bias / Kondisi</p>
                        <p className="font-bold text-[#F0F4F8]">
                          {fullAiStatus.latest_analysis.market_bias} / {fullAiStatus.latest_analysis.market_condition}
                        </p>
                      </div>
                      <div className="rounded-lg bg-[#070D17] p-2">
                        <p className="text-[10px] text-[#8998AC]">Entry / TF</p>
                        <p className="font-bold text-[#D6AE63]">
                          {fullAiStatus.latest_analysis.entry_price ?? '—'} ({fullAiStatus.latest_analysis.timeframe})
                        </p>
                      </div>
                      <div className="rounded-lg bg-[#070D17] p-2">
                        <p className="text-[10px] text-[#8998AC]">SL / TP</p>
                        <p className="font-bold text-[#F0F4F8]">
                          {fullAiStatus.latest_analysis.stop_loss ?? '—'} / {fullAiStatus.latest_analysis.take_profit ?? '—'}
                        </p>
                      </div>
                      <div className="rounded-lg bg-[#070D17] p-2">
                        <p className="text-[10px] text-[#8998AC]">R:R / Risk</p>
                        <p className="font-bold text-[#16C784]">
                          {fullAiStatus.latest_analysis.risk_reward ? `${fullAiStatus.latest_analysis.risk_reward}R` : '—'} • {fullAiStatus.latest_analysis.risk_status || '—'}
                        </p>
                      </div>
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5 text-[11px] text-[#B7C4D6]">
                      <div><strong className="text-[#19C7C8]">SMC:</strong> {fullAiStatus.latest_analysis.analysis?.smc || '—'}</div>
                      <div><strong className="text-[#19C7C8]">ICT:</strong> {fullAiStatus.latest_analysis.analysis?.ict || '—'}</div>
                      <div><strong className="text-[#19C7C8]">CISD:</strong> {fullAiStatus.latest_analysis.analysis?.cisd || '—'}</div>
                      <div><strong className="text-[#19C7C8]">MTF:</strong> {fullAiStatus.latest_analysis.analysis?.mtf_alignment || '—'}</div>
                      <div><strong className="text-[#D6AE63]">Volatilitas:</strong> {fullAiStatus.latest_analysis.analysis?.volatility || '—'}</div>
                      <div><strong className="text-[#EA5B62]">Invalidasi:</strong> {fullAiStatus.latest_analysis.analysis?.invalidation || '—'}</div>
                    </div>
                    <p className="text-[11px] text-[#F0F4F8] border-t border-[rgba(145,170,200,0.1)] pt-2">
                      <strong>Alasan AI:</strong> {fullAiStatus.latest_analysis.reason}
                    </p>
                  </>
                )}
              </div>

              <div className="lg:col-span-5 rounded-xl border border-[rgba(145,170,200,0.14)] bg-[#0B1422] p-3.5 space-y-2.5 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-bold text-[#D6AE63] flex items-center gap-1.5">
                    <Clock className="h-3.5 w-3.5" /> Pending Order Auto Re-Analysis Monitor
                  </span>
                  {fullAiStatus.active_pending_order && (
                    <span className="rounded bg-[#D6AE63]/20 px-2 py-0.5 text-[10px] font-bold text-[#D6AE63]">
                      #{fullAiStatus.active_pending_order.broker_ticket}
                    </span>
                  )}
                </div>

                {!fullAiStatus.active_pending_order ? (
                  <p className="text-[#8998AC] py-4 text-center">
                    Tidak ada pending order aktif saat ini. Saat pending order aktif, AI akan mengevaluasi ulang secara berkala pada candle tertutup M5/M15.
                  </p>
                ) : (
                  <div className="space-y-1.5 tabular-nums text-[11px]">
                    <div className="flex justify-between">
                      <span className="text-[#8998AC]">Order &amp; Lot</span>
                      <span className="font-bold text-[#F0F4F8]">
                        {fullAiStatus.active_pending_order.order_type} • {fullAiStatus.active_pending_order.volume} lot
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-[#8998AC]">Entry / SL / TP</span>
                      <span className="font-semibold text-[#19C7C8]">
                        {fullAiStatus.active_pending_order.entry_price} / {fullAiStatus.active_pending_order.stop_loss} / {fullAiStatus.active_pending_order.take_profit}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-[#8998AC]">Modifikasi</span>
                      <span className="text-[#F0F4F8]">
                        {fullAiStatus.active_pending_order.modification_count} / {fullAiStatus.active_pending_order.max_modifications}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-[#8998AC]">Thesis / Aksi Terakhir</span>
                      <span className="font-bold text-[#E8B85C]">
                        {fullAiStatus.active_pending_order.thesis_status} • {fullAiStatus.active_pending_order.last_ai_action || '—'}
                      </span>
                    </div>
                  </div>
                )}

                {pendingEvals.length > 0 && (
                  <div className="border-t border-[rgba(145,170,200,0.1)] pt-2 space-y-1.5 max-h-36 overflow-y-auto">
                    <p className="text-[10px] font-bold uppercase tracking-wider text-[#8998AC]">
                      Riwayat Re-Evaluasi Pending ({pendingEvals.length})
                    </p>
                    {pendingEvals.slice(0, 6).map((ev) => (
                      <div key={ev.id} className="rounded-lg bg-[#070D17] px-2.5 py-1.5 text-[11px]">
                        <div className="flex justify-between font-semibold">
                          <span className="text-[#D6AE63]">{ev.ai_action} ({ev.thesis_status})</span>
                          <span className={ev.risk_approved ? 'text-[#16C784]' : 'text-[#EA5B62]'}>
                            {ev.execution_status}
                          </span>
                        </div>
                        <p className="text-[#8998AC] truncate">{ev.reason}</p>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>

            {/* Recent Full AI Decision History */}
            {fullAiHistory.length > 0 && (
              <div className="rounded-xl border border-[rgba(145,170,200,0.14)] bg-[#0B1422] p-3">
                <p className="text-[11px] font-bold text-[#F0F4F8] mb-2">
                  Riwayat Keputusan FULL AI ANALYSIS ({fullAiHistory.length})
                </p>
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-[11px] tabular-nums">
                    <thead className="text-[#8998AC] border-b border-[rgba(145,170,200,0.12)]">
                      <tr>
                        <th className="py-1.5 pr-3">Waktu (UTC)</th>
                        <th className="py-1.5 pr-3">Keputusan</th>
                        <th className="py-1.5 pr-3">Bias</th>
                        <th className="py-1.5 pr-3">Conf</th>
                        <th className="py-1.5 pr-3">Entry / SL / TP</th>
                        <th className="py-1.5 pr-3">Risk</th>
                        <th className="py-1.5">Alasan</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[rgba(145,170,200,0.08)]">
                      {fullAiHistory.slice(0, 8).map((h) => (
                        <tr key={h.id}>
                          <td className="py-1.5 pr-3 text-[#8998AC] whitespace-nowrap">{h.created_at.slice(0, 19).replace('T', ' ')}</td>
                          <td className="py-1.5 pr-3 font-bold text-[#19C7C8] whitespace-nowrap">{h.decision}</td>
                          <td className="py-1.5 pr-3 text-[#F0F4F8]">{h.market_bias || '—'}</td>
                          <td className="py-1.5 pr-3 text-[#D6AE63]">{h.confidence.toFixed(0)}%</td>
                          <td className="py-1.5 pr-3 text-[#F0F4F8] whitespace-nowrap">
                            {h.entry_price ?? '—'} / {h.stop_loss ?? '—'} / {h.take_profit ?? '—'}
                          </td>
                          <td className="py-1.5 pr-3 text-[#16C784] whitespace-nowrap">{h.risk_status || '—'}</td>
                          <td className="py-1.5 text-[#8998AC] max-w-[260px] truncate">{h.reason}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Token Usage & Cost KPI Row */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 tabular-nums">
        <div className="dbs-card p-3.5">
          <p className="text-[11px] text-[#8998AC]">Requests (30d)</p>
          <p className="font-display text-lg font-extrabold text-[#F0F4F8]">{usage?.total_requests ?? 0}</p>
          <p className="text-[11px] text-[#16C784]">Cache hits: {usage?.cache_hits ?? 0}</p>
        </div>
        <div className="dbs-card p-3.5">
          <p className="text-[11px] text-[#8998AC]">Total Tokens</p>
          <p className="font-display text-lg font-extrabold text-[#19C7C8]">
            {(usage?.total_tokens ?? 0).toLocaleString()}
          </p>
          <p className="text-[11px] text-[#8998AC]">Avg Latency: {usage?.avg_latency_ms ?? 0} ms</p>
        </div>
        <div className="dbs-card p-3.5">
          <p className="text-[11px] text-[#8998AC]">Estimasi Biaya Bulan Ini</p>
          <p className="font-display text-lg font-extrabold text-[#D6AE63]">
            ${(cost?.monthly_estimated_cost_usd ?? 0).toFixed(4)}
          </p>
          <p className="text-[11px] text-[#8998AC]">Budget: ${(cost?.monthly_budget_usd ?? 10).toFixed(2)}</p>
        </div>
        <div className="dbs-card p-3.5">
          <p className="text-[11px] text-[#8998AC]">Budget Hard-Stop</p>
          <p
            className={`font-display text-lg font-extrabold ${
              cost?.hard_stop_triggered ? 'text-[#EA5B62]' : 'text-[#16C784]'
            }`}
          >
            {cost?.hard_stop_triggered ? 'TRIGGERED (WAIT)' : 'ARMED & SAFE'}
          </p>
          <p className="text-[11px] text-[#8998AC]">Errors: {usage?.error_count ?? 0}</p>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* Left: Add BYOK Credential + Stored Credentials */}
        <div className="lg:col-span-5 space-y-4">
          <form onSubmit={handleSaveKey} className="dbs-card p-4 space-y-3">
            <h2 className="font-display text-sm font-bold text-[#D6AE63] flex items-center gap-2">
              <KeyRound className="h-4 w-4" /> Tambah Kredensial BYOK (Encrypted at Rest)
            </h2>
            <div className="flex flex-wrap gap-1.5">
              {(providers.length > 0
                ? providers
                : [
                    { slug: 'openai', display_name: 'OpenAI' },
                    { slug: 'gemini', display_name: 'Google Gemini' },
                    { slug: 'anthropic', display_name: 'Anthropic Claude' },
                    { slug: 'deepseek', display_name: 'DeepSeek' },
                    { slug: 'openrouter', display_name: 'OpenRouter' },
                    { slug: 'custom', display_name: 'Custom' },
                  ]
              ).map((p) => (
                <button
                  key={p.slug}
                  type="button"
                  onClick={() => setSelectedProvider(p.slug)}
                  className={`rounded-lg px-2.5 py-1 text-[11px] font-semibold border transition ${
                    selectedProvider === p.slug
                      ? 'border-[#D6AE63] bg-[#D6AE63]/20 text-[#D6AE63]'
                      : 'border-[rgba(145,170,200,0.16)] bg-[#0B1422] text-[#8998AC]'
                  }`}
                >
                  {p.display_name}
                </button>
              ))}
            </div>
            <input
              value={label}
              onChange={(e) => setLabel(e.target.value)}
              placeholder="Label Kredensial"
              required
              className="w-full rounded-xl border border-[rgba(145,170,200,0.2)] bg-[#070D17] px-3 py-2 text-xs text-[#F0F4F8]"
            />
            <input
              type="password"
              value={apiKey}
              onChange={(e) => setApiKey(e.target.value)}
              placeholder="API Key BYOK (tidak pernah ditampilkan lagi)"
              required
              minLength={8}
              className="w-full rounded-xl border border-[rgba(145,170,200,0.2)] bg-[#070D17] px-3 py-2 text-xs text-[#F0F4F8]"
            />
            {selectedProvider === 'custom' && (
              <input
                type="url"
                value={customBaseUrl}
                onChange={(e) => setCustomBaseUrl(e.target.value)}
                placeholder="https://your-openai-compatible-host/v1"
                required
                className="w-full rounded-xl border border-[rgba(145,170,200,0.2)] bg-[#070D17] px-3 py-2 text-xs text-[#F0F4F8]"
              />
            )}
            <button
              type="submit"
              disabled={busy || apiKey.length < 8}
              className="w-full rounded-xl bg-[#19C7C8] py-2 text-xs font-extrabold text-[#070D17] hover:bg-[#19C7C8]/90 disabled:opacity-50"
            >
              Simpan BYOK API Key
            </button>
          </form>

          <div className="dbs-card p-4 space-y-3">
            <h2 className="font-display text-sm font-bold text-[#F0F4F8]">Kredensial Tersimpan (Masked)</h2>
            {creds.length === 0 ? (
              <p className="text-xs text-[#8998AC]">Belum ada API key tersimpan.</p>
            ) : (
              <div className="space-y-2.5">
                {creds.map((c) => (
                  <div
                    key={c.id}
                    className="rounded-xl border border-[rgba(145,170,200,0.14)] bg-[#0B1422] p-3 space-y-2 text-xs"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div>
                        <p className="font-bold text-[#F0F4F8]">
                          {c.provider_name} — {c.label}
                        </p>
                        <p className="text-[11px] text-[#8998AC] tabular-nums">
                          {c.key_masked_display} • {c.last_test_status || 'UNTESTED'}
                          {c.last_test_latency_ms ? ` (${c.last_test_latency_ms} ms)` : ''}
                        </p>
                      </div>
                      <button
                        type="button"
                        onClick={async () => {
                          await dbsApi.deleteAiCredential(c.id);
                          await loadAll();
                        }}
                        className="text-[#8998AC] hover:text-[#EA5B62]"
                        title="Hapus kredensial"
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </div>
                    <div className="flex gap-2">
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => handleTest(c.id)}
                        className="flex-1 rounded-lg border border-[#19C7C8]/40 bg-[#102039] py-1.5 text-[11px] font-semibold text-[#19C7C8] hover:bg-[#19C7C8]/15"
                      >
                        Test Connection
                      </button>
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => handleRefreshCatalog(c.provider_slug, c.id)}
                        className="flex-1 inline-flex items-center justify-center gap-1 rounded-lg bg-[#D6AE63]/20 border border-[#D6AE63]/45 py-1.5 text-[11px] font-semibold text-[#D6AE63] hover:bg-[#D6AE63]/30"
                      >
                        <RefreshCw className="h-3 w-3" /> Refresh Models
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>

        {/* Right: Dynamic Model Catalog & Budget Limits */}
        <div className="lg:col-span-7 dbs-card p-4 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="font-display text-sm font-bold text-[#F0F4F8]">
              Katalog Model & Budget Control ({selectedProvider.toUpperCase()})
            </h2>
            <span className="inline-flex items-center gap-1 text-[11px] text-[#E8B85C]">
              <ShieldAlert className="h-3.5 w-3.5" /> AI Failure / Budget Stop → WAIT / NO TRADE
            </span>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5 text-xs">
            <div>
              <label className="block text-[#8998AC] mb-1">Monthly Budget ($)</label>
              <input
                type="number"
                step="0.5"
                value={monthlyBudget}
                onChange={(e) => setMonthlyBudget(e.target.value)}
                className="w-full rounded-xl border border-[rgba(145,170,200,0.2)] bg-[#070D17] px-3 py-2 text-[#F0F4F8] tabular-nums"
              />
            </div>
            <div>
              <label className="block text-[#8998AC] mb-1">Daily Request Limit</label>
              <input
                type="number"
                value={dailyLimit}
                onChange={(e) => setDailyLimit(e.target.value)}
                className="w-full rounded-xl border border-[rgba(145,170,200,0.2)] bg-[#070D17] px-3 py-2 text-[#F0F4F8] tabular-nums"
              />
            </div>
            <div>
              <label className="block text-[#8998AC] mb-1">Manual Model ID</label>
              <div className="flex gap-1.5">
                <input
                  value={manualModel}
                  onChange={(e) => setManualModel(e.target.value)}
                  placeholder="gpt-4o-mini / gemini-2.5-flash"
                  className="w-full rounded-xl border border-[rgba(145,170,200,0.2)] bg-[#070D17] px-3 py-2 text-[#F0F4F8]"
                />
                <button
                  type="button"
                  disabled={busy || !manualModel.trim()}
                  onClick={() => handleActivate(selectedProvider, manualModel.trim())}
                  className="shrink-0 rounded-xl bg-[#D6AE63] px-3 py-2 font-bold text-[#070D17] hover:bg-[#D6AE63]/90 disabled:opacity-50"
                >
                  Set
                </button>
              </div>
            </div>
          </div>

          <div className="max-h-[380px] overflow-y-auto rounded-xl border border-[rgba(145,170,200,0.14)] bg-[#0B1422] divide-y divide-[rgba(145,170,200,0.1)]">
            {providerModels.length === 0 ? (
              <p className="p-6 text-center text-xs text-[#8998AC]">
                Belum ada daftar model di cache untuk {selectedProvider.toUpperCase()}. Tekan{' '}
                <strong>Refresh Models</strong> pada kredensial di samping.
              </p>
            ) : (
              providerModels.slice(0, 40).map((m) => {
                const isSelected =
                  activeCfg?.model_id === m.model_id && activeCfg?.provider_slug === m.provider_slug;
                return (
                  <div key={m.id} className="flex items-center justify-between gap-3 px-3.5 py-2.5 text-xs">
                    <div className="min-w-0">
                      <p className="font-semibold text-[#F0F4F8] truncate">{m.model_id}</p>
                      <p className="text-[11px] text-[#8998AC] tabular-nums">
                        Source: {m.source_type}
                        {m.context_window ? ` • Context: ${(m.context_window / 1000).toFixed(0)}k` : ''}
                        {m.input_price_per_1m != null ? ` • $${m.input_price_per_1m.toFixed(2)}/1M in` : ''}
                      </p>
                    </div>
                    <button
                      type="button"
                      disabled={busy || isSelected}
                      onClick={() => handleActivate(m.provider_slug, m.model_id)}
                      className={`shrink-0 inline-flex items-center gap-1 rounded-lg px-3 py-1.5 text-[11px] font-bold transition ${
                        isSelected
                          ? 'bg-[#16C784]/20 text-[#16C784] border border-[#16C784]/40'
                          : 'bg-[#102039] text-[#19C7C8] border border-[#19C7C8]/35 hover:bg-[#19C7C8]/15'
                      }`}
                    >
                      {isSelected ? (
                        <>
                          <CheckCircle2 className="h-3 w-3" /> AKTIF
                        </>
                      ) : (
                        'Pilih Model'
                      )}
                    </button>
                  </div>
                );
              })
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
