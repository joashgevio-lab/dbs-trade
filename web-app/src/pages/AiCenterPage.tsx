import React, { useEffect, useState } from 'react';
import {
  Activity,
  BrainCircuit,
  CheckCircle2,
  Clock,
  GitCompareArrows,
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
  DualAIExecutionMode,
  DualAIModeStatus,
  DualAIRunRecord,
  FullAIAnalysisRecord,
  FullAICustomPlaybook,
  FullAIModeStatus,
  PendingEvaluationRecord,
} from '../types/api';
import {
  CustomAiPlaybookCard,
  DEFAULT_CUSTOM_PLAYBOOK,
} from '../components/ai/CustomAiPlaybookCard';
import { DualAiComparisonTab } from '../components/ai/DualAiComparisonTab';
import { DualAiControlPanel, type DualAiFormState } from '../components/ai/DualAiControlPanel';
import { formatUsdAsIdr, resolveEffectiveUsdToIdrRate } from '../utils/aiCurrency';
import {
  Button,
  ConfirmModal,
  EmptyState,
  FieldLabel,
  HeroBanner,
  InstitutionalSwitch,
  MetricTile,
  PageSkeleton,
  SectionHeader,
  SegmentedTabs,
  StatusPill,
  SurfaceCard,
  TextInput,
} from '../components/ui';

interface AiCenterPageProps {
  onGlobalRefresh: () => void;
  onNotify: (msg: string, isError?: boolean) => void;
}

type AiTab = 'control' | 'providers' | 'history' | 'dual-comparison';

const AI_MODES: Array<{
  id: AIOperatingMode;
  title: string;
  tag?: string;
  desc: string;
}> = [
  {
    id: 'STANDARD',
    title: 'Standard AI',
    desc: 'Scanner SMC/ICT mendeteksi setup awal, lalu AI memvalidasi sebelum Pending Limit.',
  },
  {
    id: 'FULL_AI',
    title: 'Full AI Mode',
    desc: 'AI menganalisa MTF penuh (M1–H4) dan langsung mengeksekusi BUY/SELL NOW saat Market Exec ON.',
  },
  {
    id: 'HYBRID',
    title: 'Hybrid AI',
    tag: 'Recommended',
    desc: 'Opsi A: Scanner menyaring market datar (0 token), lalu Full AI menganalisa & mengeksekusi saat struktur valid.',
  },
  {
    id: 'DUAL_AI',
    title: 'Dual-AI Consensus',
    tag: '2-Brain PRO',
    desc: 'AI 1 mencari peluang & AI 2 memvalidasi secara blind independen. Order hanya diteruskan jika keduanya sepakat.',
  },
];

export const AiCenterPage: React.FC<AiCenterPageProps> = ({ onGlobalRefresh, onNotify }) => {
  const [activeTab, setActiveTab] = useState<AiTab>('control');
  const [providers, setProviders] = useState<AIProviderItem[]>([]);
  const [creds, setCreds] = useState<AICredentialItem[]>([]);
  const [models, setModels] = useState<AIModelItem[]>([]);
  const [customModels, setCustomModels] = useState<AIModelItem[]>([]);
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
  const [dailyTokenLimitEnabled, setDailyTokenLimitEnabled] = useState(true);
  const [dailyTokenLimit, setDailyTokenLimit] = useState('1000000');
  const [hardStopOnBudget, setHardStopOnBudget] = useState(true);
  const [busy, setBusy] = useState(false);
  const [deleteCredTarget, setDeleteCredTarget] = useState<AICredentialItem | null>(null);
  const [clearHistoryTarget, setClearHistoryTarget] = useState<'full_ai' | 'dual_ai' | null>(null);

  // v2.0.4/v2.1.0 Master Switch, 4-Mode Selector, Full AI & Dual-AI Consensus state
  const [initialLoaded, setInitialLoaded] = useState(false);
  const [fullAiStatus, setFullAiStatus] = useState<FullAIModeStatus | null>(null);
  const [fullAiHistory, setFullAiHistory] = useState<FullAIAnalysisRecord[]>([]);
  const [pendingEvals, setPendingEvals] = useState<PendingEvaluationRecord[]>([]);
  const [dualStatus, setDualStatus] = useState<DualAIModeStatus | null>(null);
  const [dualHistory, setDualHistory] = useState<DualAIRunRecord[]>([]);
  const [dualForm, setDualForm] = useState<DualAiFormState>({
    executionMode: 'ANALYSIS_ONLY',
    marketExecEnabled: false,
    liveMktConfirm: false,
    liveMktPhrase: '',
    scannerPrefilter: false,
    autoReanalysis: true,
    timeoutSec: '45',
    maxRetries: '1',
    signalTtlSec: '300',
    minConfidence: '65',
    maxPriceDriftPoints: '150',
    ai1CredentialId: '',
    ai1ModelId: '',
    ai2CredentialId: '',
    ai2ModelId: '',
  });
  const [aiEnabled, setAiEnabled] = useState(true);
  const [aiMode, setAiMode] = useState<AIOperatingMode>('STANDARD');
  const [savedAiMode, setSavedAiMode] = useState<AIOperatingMode>('STANDARD');
  const [marketExecEnabled, setMarketExecEnabled] = useState(false);
  const [liveMktConfirm, setLiveMktConfirm] = useState(false);
  const [liveMktPhrase, setLiveMktPhrase] = useState('');
  const [maxMods, setMaxMods] = useState('3');
  const [cooldownSec, setCooldownSec] = useState('120');
  const [maxSlippage, setMaxSlippage] = useState('25');
  const [minConfidence, setMinConfidence] = useState('65');
  const [customPlaybook, setCustomPlaybook] = useState<FullAICustomPlaybook>(DEFAULT_CUSTOM_PLAYBOOK);
  const [analyzing, setAnalyzing] = useState(false);

  const loadAll = async () => {
    try {
      const [p, c, m, cfg, u, cs, fai, hist, pevals, dualSt, dualHist] = await Promise.all([
        dbsApi.aiProviders(),
        dbsApi.aiCredentials(),
        dbsApi.aiModels(),
        dbsApi.aiActiveConfig(),
        dbsApi.aiUsage(),
        dbsApi.aiCost(),
        dbsApi.fullAiStatus().catch(() => null),
        dbsApi.fullAiHistory(20).catch(() => [] as FullAIAnalysisRecord[]),
        dbsApi.pendingEvaluations(20).catch(() => [] as PendingEvaluationRecord[]),
        dbsApi.dualAiStatus().catch(() => null),
        dbsApi.dualAiHistory(25).catch(() => [] as DualAIRunRecord[]),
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
      setDualStatus(dualSt);
      setDualHistory(dualHist);
      if (fai) {
        const resolvedMode: AIOperatingMode =
          (fai.config.ai_operating_mode as AIOperatingMode | undefined) ||
          (fai.config.full_ai_mode_enabled ? 'FULL_AI' : 'STANDARD');
        setAiEnabled(fai.config.ai_enabled ?? true);
        setAiMode(resolvedMode);
        setSavedAiMode(resolvedMode);
        setMarketExecEnabled(fai.config.market_execution_enabled);
        setMaxMods(String(fai.config.max_pending_modifications));
        setCooldownSec(String(fai.config.pending_reanalysis_cooldown_sec));
        setMaxSlippage(String(fai.config.max_market_slippage_points));
        setMinConfidence(String(fai.config.min_confidence ?? 65));
        if (fai.config.custom_playbook) {
          setCustomPlaybook({
            ...DEFAULT_CUSTOM_PLAYBOOK,
            ...fai.config.custom_playbook,
          });
        }
      }
      if (dualSt) {
        const execMode = (
          ['ANALYSIS_ONLY', 'MANUAL_APPROVAL', 'AUTOMATIC'].includes(dualSt.config.execution_mode)
            ? dualSt.config.execution_mode
            : 'ANALYSIS_ONLY'
        ) as DualAIExecutionMode;
        setDualForm((prev) => ({
          ...prev,
          executionMode: execMode,
          marketExecEnabled: dualSt.config.market_execution_enabled,
          scannerPrefilter: dualSt.config.scanner_prefilter,
          autoReanalysis: dualSt.config.auto_reanalysis,
          timeoutSec: String(dualSt.config.timeout_sec),
          maxRetries: String(dualSt.config.max_retries),
          signalTtlSec: String(dualSt.config.signal_ttl_sec),
          minConfidence: String(dualSt.config.min_confidence),
          maxPriceDriftPoints: String(dualSt.config.max_price_drift_points),
          ai1CredentialId: dualSt.config.ai1.using_default_fallback ? '' : dualSt.config.ai1.credential_id || '',
          ai1ModelId: dualSt.config.ai1.model_id || '',
          ai2CredentialId: dualSt.config.ai2.using_default_fallback ? '' : dualSt.config.ai2.credential_id || '',
          ai2ModelId: dualSt.config.ai2.model_id || '',
        }));
      }
      if (cfg.provider_slug) setSelectedProvider(cfg.provider_slug);
      if (cfg.model_id) setManualModel(cfg.model_id);
      setMonthlyBudget(String(cfg.monthly_budget_usd));
      setDailyLimit(String(cfg.daily_request_limit));
      const tokLim = Number(cfg.daily_token_limit ?? 0);
      setDailyTokenLimitEnabled(tokLim > 0);
      if (tokLim > 0) setDailyTokenLimit(String(tokLim));
      setHardStopOnBudget(cfg.hard_stop_on_budget ?? true);
      setInitialLoaded(true);
    } catch (err) {
      setInitialLoaded(true);
      onNotify((err as Error).message, true);
    }
  };

  useEffect(() => {
    void loadAll();
  }, []);

  const handleSaveFullAiConfig = async (overrides?: {
    ai_enabled?: boolean;
    ai_operating_mode?: AIOperatingMode;
    custom_playbook?: FullAICustomPlaybook;
  }) => {
    if (busy) return;
    setBusy(true);
    try {
      const nextEnabled = overrides?.ai_enabled ?? aiEnabled;
      const nextMode = overrides?.ai_operating_mode ?? aiMode;
      const nextFullOn = nextMode === 'FULL_AI' || nextMode === 'HYBRID';
      const effectiveMktExec = nextMode === 'DUAL_AI' ? dualForm.marketExecEnabled : marketExecEnabled;
      const parsedMinConf = Number(minConfidence);
      const safeMinConf = Number.isFinite(parsedMinConf)
        ? Math.max(0, Math.min(100, parsedMinConf))
        : 65;
      await dbsApi.updateFullAiConfig({
        ai_enabled: nextEnabled,
        ai_operating_mode: nextMode,
        full_ai_mode_enabled: nextFullOn,
        market_execution_enabled: effectiveMktExec,
        confirm_live_market_execution: liveMktConfirm,
        confirmation_phrase: liveMktPhrase,
        max_pending_modifications: Math.max(0, Math.min(10, Number(maxMods) || 0)),
        pending_reanalysis_cooldown_sec: Math.max(30, Math.min(3600, Number(cooldownSec) || 120)),
        max_market_slippage_points: Math.max(1, Math.min(1000, Number(maxSlippage) || 25)),
        min_confidence: safeMinConf,
        ...(overrides?.custom_playbook ? { custom_playbook: overrides.custom_playbook } : {}),
      });
      setAiEnabled(nextEnabled);
      setAiMode(nextMode);
      setSavedAiMode(nextMode);
      setLiveMktPhrase('');
      if (overrides?.custom_playbook) {
        const pb = overrides.custom_playbook;
        setCustomPlaybook(pb);
        const slTpTxt = pb.min_sl_tp_distance_usd > 0 ? `$${pb.min_sl_tp_distance_usd.toFixed(2)}` : 'Auto AI';
        const rrTxt = pb.target_min_rr > 0 ? `${pb.target_min_rr.toFixed(1)}R` : 'Auto AI';
        const modeLbl = pb.pure_custom_prompt ? 'PURE CUSTOM PROMPT' : pb.preset.replace(/_/g, ' ');
        onNotify(
          pb.enabled
            ? `Custom AI Playbook disimpan (${modeLbl} • SL/TP: ${slTpTxt} • R:R: ${rrTxt}).`
            : 'Custom AI Playbook dinonaktifkan — AI kembali ke Prompt Institusional Default.'
        );
      } else {
        const modeDesc = !nextEnabled
          ? 'AI Center DINONAKTIFKAN (PAUSED — 0 token, API key tetap tersimpan).'
          : nextMode === 'DUAL_AI'
            ? 'Dual-AI Consensus aktif.'
            : nextMode === 'HYBRID'
              ? `Mode Hybrid AI (Opsi A) aktif — Min Conf ${safeMinConf}%, Market Exec ${marketExecEnabled ? 'ON' : 'OFF'}.`
              : nextMode === 'FULL_AI'
                ? `Full AI Mode aktif — Min Conf ${safeMinConf}%, Market Exec ${marketExecEnabled ? 'ON' : 'OFF'}.`
                : 'Mode Standard AI (Scanner + AI Konfirmasi) aktif.';
        onNotify(modeDesc);
      }
      await loadAll();
      onGlobalRefresh();
    } catch (err) {
      onNotify((err as Error).message, true);
    } finally {
      setBusy(false);
    }
  };

  const handleSaveDualAiConfig = async () => {
    if (busy) return;
    setBusy(true);
    try {
      // BUG-013: Preserve explicit 0 for minConfidence & maxRetries (avoid || fallback coercing 0!)
      const parsedMinConf = Number(dualForm.minConfidence);
      const safeMinConf = Number.isFinite(parsedMinConf)
        ? Math.max(0, Math.min(100, parsedMinConf))
        : 65;
      const parsedTimeout = Number(dualForm.timeoutSec);
      const safeTimeout = Number.isFinite(parsedTimeout) ? Math.max(10, Math.min(120, parsedTimeout)) : 45;
      const parsedRetries = Number(dualForm.maxRetries);
      const safeRetries = Number.isFinite(parsedRetries) ? Math.max(0, Math.min(3, parsedRetries)) : 1;
      const parsedTtl = Number(dualForm.signalTtlSec);
      const safeTtl = Number.isFinite(parsedTtl) ? Math.max(60, Math.min(1800, parsedTtl)) : 300;
      const parsedDrift = Number(dualForm.maxPriceDriftPoints);
      const safeDrift = Number.isFinite(parsedDrift) ? Math.max(10, Math.min(2000, parsedDrift)) : 150;

      await dbsApi.updateDualAiConfig({
        ai_enabled: aiEnabled,
        activate_dual_ai_mode: true,
        execution_mode: dualForm.executionMode,
        market_execution_enabled: dualForm.marketExecEnabled,
        confirm_live_market_execution: dualForm.liveMktConfirm,
        confirmation_phrase: dualForm.liveMktPhrase,
        scanner_prefilter: dualForm.scannerPrefilter,
        auto_reanalysis: dualForm.autoReanalysis,
        timeout_sec: safeTimeout,
        max_retries: safeRetries,
        signal_ttl_sec: safeTtl,
        min_confidence: safeMinConf,
        max_price_drift_points: safeDrift,
        ai1_credential_id: dualForm.ai1CredentialId || null,
        ai1_model_id: dualForm.ai1ModelId.trim() || null,
        ai2_credential_id: dualForm.ai2CredentialId || null,
        ai2_model_id: dualForm.ai2ModelId.trim() || null,
      });
      setAiMode('DUAL_AI');
      setSavedAiMode('DUAL_AI');
      setDualForm((prev) => ({ ...prev, liveMktPhrase: '' }));
      onNotify(
        `Dual-AI Consensus aktif — Mode Eksekusi: ${dualForm.executionMode}, Min Conf ${safeMinConf}%.`
      );
      await loadAll();
      onGlobalRefresh();
    } catch (err) {
      onNotify((err as Error).message, true);
    } finally {
      setBusy(false);
    }
  };

  const handleRunDualAiNow = async () => {
    if (analyzing || busy) return;
    setAnalyzing(true);
    try {
      const res = await dbsApi.runDualAiAnalyze();
      const verdict = res.run?.consensus.status || res.status;
      onNotify(`[DUAL-AI] ${verdict} — ${res.reason}`);
      await loadAll();
      onGlobalRefresh();
    } catch (err) {
      onNotify((err as Error).message, true);
    } finally {
      setAnalyzing(false);
    }
  };

  const handleApproveDualAiRun = async (runId: string) => {
    if (busy) return;
    setBusy(true);
    try {
      const res = await dbsApi.approveDualAiRun(runId);
      const isErr = res.status !== 'QUEUED_MT5';
      onNotify(`[DUAL-AI APPROVE] ${res.status} — ${res.reason}`, isErr);
      await loadAll();
      onGlobalRefresh();
    } catch (err) {
      onNotify((err as Error).message, true);
    } finally {
      setBusy(false);
    }
  };

  const handleRejectDualAiRun = async (runId: string) => {
    if (busy) return;
    setBusy(true);
    try {
      const res = await dbsApi.rejectDualAiRun(runId);
      onNotify(`[DUAL-AI] ${res.reason}`);
      await loadAll();
      onGlobalRefresh();
    } catch (err) {
      onNotify((err as Error).message, true);
    } finally {
      setBusy(false);
    }
  };

  const handleConfirmClearAiHistory = async () => {
    if (!clearHistoryTarget || busy) return;
    setBusy(true);
    try {
      if (clearHistoryTarget === 'full_ai') {
        const res = await dbsApi.clearFullAiHistory('all');
        onNotify(
          `Riwayat AI dibersihkan (${res.deleted_analyses} analisis + ${res.deleted_pending_evaluations} evaluasi pending).`
        );
      } else {
        const res = await dbsApi.clearDualAiHistory();
        onNotify(`Riwayat Dual-AI dibersihkan (${res.deleted_runs} rekaman konsensus).`);
      }
      setClearHistoryTarget(null);
      await loadAll();
      onGlobalRefresh();
    } catch (err) {
      onNotify((err as Error).message, true);
    } finally {
      setBusy(false);
    }
  };

  const handleRunFullAiNow = async () => {
    // BUG-021: Dispatch based on SAVED backend operating mode (not unsaved draft card click!)
    if (savedAiMode === 'DUAL_AI') {
      await handleRunDualAiNow();
      return;
    }
    if (analyzing || busy) return;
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

  const handleSaveKey = async (e: React.FormEvent) => {
    e.preventDefault();
    if (busy) return;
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

  const handleConfirmDeleteCred = async () => {
    if (!deleteCredTarget || busy) return;
    setBusy(true);
    try {
      await dbsApi.deleteAiCredential(deleteCredTarget.id);
      onNotify(`Kredensial "${deleteCredTarget.label}" berhasil dihapus.`);
      setDeleteCredTarget(null);
      await loadAll();
      onGlobalRefresh();
    } catch (err) {
      onNotify((err as Error).message, true);
    } finally {
      setBusy(false);
    }
  };

  const handleTest = async (credId: string) => {
    if (busy) return;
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
    if (busy) return;
    setBusy(true);
    try {
      const res = await dbsApi.refreshAiModels(providerSlug, credId);
      setSelectedProvider(providerSlug);
      // BUG-011: Merge ephemeral custom-provider models returned by backend refresh endpoint
      if (providerSlug === 'custom' && Array.isArray(res.models) && res.models.length > 0) {
        const nowIso = new Date().toISOString();
        setCustomModels(
          res.models.map((item) => ({
            id: `custom:${item.model_id}`,
            provider_slug: 'custom',
            model_id: item.model_id,
            display_name: item.display_name || item.model_id,
            source_type: res.source_type || 'LIVE_API',
            supports_structured_output: true,
            last_synced_at: nowIso,
          }))
        );
      }
      onNotify(`Katalog ${providerSlug.toUpperCase()} diperbarui: ${res.models_synced} model (${res.source_type}).`);
      await loadAll();
    } catch (err) {
      onNotify((err as Error).message, true);
    } finally {
      setBusy(false);
    }
  };

  const resolveDailyTokenLimitValue = (enabled: boolean, raw: string): number => {
    if (!enabled) return 0;
    const parsed = Number(raw);
    return Number.isFinite(parsed) && parsed > 0 ? Math.min(50_000_000, Math.max(5000, Math.round(parsed))) : 1_000_000;
  };

  const handleSaveBudget = async (overrides?: {
    daily_token_limit_enabled?: boolean;
    hard_stop_on_budget?: boolean;
  }) => {
    if (busy) return;
    setBusy(true);
    try {
      const nextTokEnabled = overrides?.daily_token_limit_enabled ?? dailyTokenLimitEnabled;
      const nextHardStop = overrides?.hard_stop_on_budget ?? hardStopOnBudget;
      const nextTokLimit = resolveDailyTokenLimitValue(nextTokEnabled, dailyTokenLimit);
      const parsedDailyReq = Number(dailyLimit);
      const safeDailyReq = Number.isFinite(parsedDailyReq) && parsedDailyReq >= 0 ? Math.min(100_000, Math.round(parsedDailyReq)) : 100;
      const parsedBudget = Number(monthlyBudget);
      const safeBudget = Number.isFinite(parsedBudget) && parsedBudget >= 0.1 ? Math.min(10_000, parsedBudget) : 10;

      await dbsApi.updateAiActiveConfig({
        provider_slug: activeCfg?.provider_slug ?? undefined,
        credential_id: activeCfg?.credential_id ?? undefined,
        model_id: activeCfg?.model_id ?? undefined,
        fallback_enabled: activeCfg?.fallback_enabled ?? false,
        monthly_budget_usd: safeBudget,
        daily_request_limit: safeDailyReq,
        daily_token_limit: nextTokLimit,
        hard_stop_on_budget: nextHardStop,
      });
      setDailyTokenLimitEnabled(nextTokEnabled);
      setHardStopOnBudget(nextHardStop);
      if (nextTokLimit > 0) setDailyTokenLimit(String(nextTokLimit));
      onNotify(
        !nextHardStop
          ? 'Budget Hard-Stop dimatikan (Unlimited).'
          : nextTokLimit === 0
            ? 'Daily Token Limit dimatikan (Unlimited). Pengaturan budget tersimpan.'
            : `Budget tersimpan: Daily Token Limit ${nextTokLimit.toLocaleString()} / hari.`
      );
      await loadAll();
      onGlobalRefresh();
    } catch (err) {
      onNotify((err as Error).message, true);
    } finally {
      setBusy(false);
    }
  };

  const handleActivate = async (providerSlug: string, modelId: string) => {
    // SEC-008: Strict provider match — NEVER fall back to another provider's API key (creds[0])!
    const matchingCred = creds.find((c) => c.provider_slug === providerSlug);
    if (!matchingCred) {
      onNotify(
        `Tambahkan kredensial BYOK untuk provider ${providerSlug.toUpperCase()} terlebih dahulu sebelum memilih model ini.`,
        true
      );
      return;
    }
    if (busy) return;
    setBusy(true);
    try {
      const parsedDailyReq = Number(dailyLimit);
      const safeDailyReq = Number.isFinite(parsedDailyReq) && parsedDailyReq >= 0 ? Math.min(100_000, Math.round(parsedDailyReq)) : 100;
      await dbsApi.updateAiActiveConfig({
        provider_slug: providerSlug,
        credential_id: matchingCred.id,
        model_id: modelId,
        monthly_budget_usd: Number(monthlyBudget) || 10,
        daily_request_limit: safeDailyReq,
        daily_token_limit: resolveDailyTokenLimitValue(dailyTokenLimitEnabled, dailyTokenLimit),
        hard_stop_on_budget: hardStopOnBudget,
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

  if (!initialLoaded) {
    return <PageSkeleton cards={4} />;
  }

  const providerModels =
    selectedProvider === 'custom' && customModels.length > 0
      ? customModels
      : models.filter((m) => m.provider_slug === selectedProvider);
  const providerList =
    providers.length > 0
      ? providers
      : [
          { slug: 'openai', display_name: 'OpenAI' },
          { slug: 'gemini', display_name: 'Google Gemini' },
          { slug: 'anthropic', display_name: 'Anthropic Claude' },
          { slug: 'deepseek', display_name: 'DeepSeek' },
          { slug: 'openrouter', display_name: 'OpenRouter' },
          { slug: 'custom', display_name: 'Custom OpenAI-Compatible' },
        ];

  const fxInfo = resolveEffectiveUsdToIdrRate(cost?.usd_to_idr_rate, cost?.usd_to_idr_source);
  const monthlyCostUsd = cost?.monthly_estimated_cost_usd ?? 0;
  const monthlyBudgetUsd = cost?.monthly_budget_usd ?? 10;

  return (
    <div className="space-y-4">
      {/* Persistent Top Hero with Master AI Switch ALWAYS Accessible */}
      <HeroBanner
        icon={<BrainCircuit className="h-5 w-5" />}
        title="AI Center — Master Control & BYOK"
        subtitle="Kontrol penuh AI Aktif ON/OFF (0 token saat OFF), 4-Mode AI (Standard, Full AI, Hybrid, Dual-AI Consensus), dan manajemen provider BYOK."
        badge={
          <StatusPill tone={!aiEnabled ? 'negative' : savedAiMode === 'DUAL_AI' ? 'gold' : savedAiMode === 'HYBRID' ? 'teal' : 'gold'}>
            {!aiEnabled
              ? 'PAUSED'
              : savedAiMode === 'DUAL_AI'
                ? 'DUAL-AI PRO'
                : savedAiMode === 'HYBRID'
                  ? 'HYBRID AI'
                  : savedAiMode === 'FULL_AI'
                    ? 'FULL AI'
                    : 'STANDARD'}
          </StatusPill>
        }
        actions={
          <div className="flex flex-wrap items-center gap-3">
            <div className="flex items-center gap-2 rounded-xl border border-[rgba(148,176,212,0.18)] bg-[#070D18] px-3 py-1.5">
              <span className="text-[11px] font-semibold text-[#92A4BC]">AI Master</span>
              <InstitutionalSwitch
                checked={aiEnabled}
                loading={busy}
                activeLabel="ON"
                inactiveLabel="OFF"
                onChange={(next) => void handleSaveFullAiConfig({ ai_enabled: next })}
              />
            </div>
            <Button
              variant="gold"
              size="sm"
              loading={analyzing}
              disabled={busy || !aiEnabled}
              icon={<Play className="h-3.5 w-3.5" />}
              onClick={() => void handleRunFullAiNow()}
            >
              {!aiEnabled ? 'AI Sedang OFF' : analyzing ? 'Menganalisis...' : 'Analisis Sekarang'}
            </Button>
          </div>
        }
      />

      {/* Segmented Navigation Bar with Live Status Indicators */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <SegmentedTabs
          activeId={activeTab}
          onChange={setActiveTab}
          items={[
            {
              id: 'control',
              label: 'AI Control & Mode',
              icon: <Sparkles className="h-3.5 w-3.5" />,
              statusDot: aiEnabled ? 'positive' : 'negative',
            },
            {
              id: 'providers',
              label: 'Providers & Models',
              icon: <KeyRound className="h-3.5 w-3.5" />,
              badge: creds.length,
              statusDot: activeCfg?.model_id ? 'gold' : 'warning',
            },
            {
              id: 'history',
              label: 'Decision History',
              icon: <Clock className="h-3.5 w-3.5" />,
              badge: fullAiHistory.length + pendingEvals.length,
            },
            {
              id: 'dual-comparison',
              label: 'Dual-AI Comparison',
              icon: <GitCompareArrows className="h-3.5 w-3.5" />,
              badge: dualHistory.length,
              statusDot: dualStatus?.pending_approval_run
                ? 'warning'
                : aiMode === 'DUAL_AI'
                  ? 'gold'
                  : undefined,
            },
          ]}
        />

        <div className="flex items-center gap-2 flex-wrap text-[11px] font-mono-num">
          {aiMode === 'DUAL_AI' && dualStatus ? (
            <>
              <StatusPill tone="teal">
                AI 1: {dualStatus.config.ai1.model_id || 'Belum Dipilih'}
              </StatusPill>
              <StatusPill tone="gold">
                AI 2: {dualStatus.config.ai2.model_id || 'Belum Dipilih'}
              </StatusPill>
            </>
          ) : (
            <StatusPill tone="gold">
              Model: {activeCfg?.provider_slug?.toUpperCase() || '—'} / {activeCfg?.model_id || 'Belum Dipilih'}
            </StatusPill>
          )}
        </div>
      </div>

      {/* TAB 1: AI CONTROL & MODE */}
      {activeTab === 'control' && (
        <div className="space-y-4">
          {/* Usage & Cost KPI Strip */}
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
            <MetricTile
              compact
              label="Requests (30d)"
              value={String(usage?.total_requests ?? 0)}
              sublabel={`Cache hits: ${usage?.cache_hits ?? 0}`}
            />
            <MetricTile
              compact
              label="Total Tokens"
              value={(usage?.total_tokens ?? 0).toLocaleString()}
              tone="teal"
              sublabel={`Avg latency: ${usage?.avg_latency_ms ?? 0} ms`}
            />
            <MetricTile
              compact
              label="Est. Biaya Bulan Ini (IDR)"
              value={formatUsdAsIdr(monthlyCostUsd, fxInfo.rate)}
              tone="gold"
              sublabel={`Budget: ${formatUsdAsIdr(monthlyBudgetUsd, fxInfo.rate)} • $${monthlyCostUsd.toFixed(4)} (${fxInfo.label})`}
            />
            <MetricTile
              compact
              label="Budget Hard-Stop"
              value={
                !hardStopOnBudget
                  ? 'OFF (UNLIMITED)'
                  : cost?.hard_stop_triggered
                    ? 'TRIGGERED'
                    : 'ARMED & SAFE'
              }
              tone={
                !hardStopOnBudget
                  ? 'gold'
                  : cost?.hard_stop_triggered
                    ? 'negative'
                    : 'positive'
              }
              sublabel={
                !hardStopOnBudget || !dailyTokenLimitEnabled
                  ? `Daily Token: OFF • Errors: ${usage?.error_count ?? 0}`
                  : `Daily Token: ${Number(dailyTokenLimit || 0).toLocaleString()} • Err: ${usage?.error_count ?? 0}`
              }
            />
          </div>

          {fullAiStatus && (
            <SurfaceCard padding="lg" className="space-y-4">
              <SectionHeader
                icon={<Sparkles className="h-4 w-4" />}
                title={`Mode Operasi & Parameter Eksekusi (${fullAiStatus.symbol})`}
                subtitle="Perubahan mode dan parameter disimpan langsung di backend dan berlaku segera."
                right={
                  <div className="flex flex-wrap gap-1.5">
                    <StatusPill
                      tone={fullAiStatus.safety_status.risk_engine_active ? 'positive' : 'negative'}
                      icon={<ShieldCheck className="h-3 w-3" />}
                    >
                      Risk: {fullAiStatus.safety_status.risk_engine_active ? 'AKTIF' : 'OFF/UNCONF'}
                    </StatusPill>
                    <StatusPill tone="teal" icon={<Activity className="h-3 w-3" />}>
                      Lock: {fullAiStatus.safety_status.single_active_cycle_lock}
                    </StatusPill>
                    <StatusPill
                      tone={fullAiStatus.safety_status.reconciliation_status === 'OK' ? 'positive' : 'warning'}
                    >
                      MT5: {fullAiStatus.safety_status.mt5_ea_status}
                    </StatusPill>
                  </div>
                }
              />

              {/* 4-Mode Selector Cards (Standard, Full AI, Hybrid, Dual-AI Consensus) */}
              <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-3">
                {AI_MODES.map((m) => {
                  const selected = aiMode === m.id;
                  return (
                    <button
                      key={m.id}
                      type="button"
                      onClick={() => setAiMode(m.id)}
                      className={`rounded-xl border p-3.5 text-left transition cursor-pointer space-y-1.5 ${
                        selected
                          ? 'border-[#D8B268] bg-gradient-to-br from-[#D8B268]/18 via-[#1A2B45] to-[#0F192B] shadow-md'
                          : 'border-[rgba(148,176,212,0.16)] bg-[#070D18] hover:border-[#D8B268]/40'
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span
                          className={`font-display text-sm font-extrabold ${
                            selected ? 'text-[#F0C985]' : 'text-[#EEF3F9]'
                          }`}
                        >
                          {m.title}
                        </span>
                        {m.tag && (
                          <StatusPill tone={m.id === 'DUAL_AI' ? 'gold' : 'teal'}>{m.tag}</StatusPill>
                        )}
                      </div>
                      <p className="text-[11px] text-[#92A4BC] leading-relaxed">{m.desc}</p>
                    </button>
                  );
                })}
              </div>

              {aiMode === 'DUAL_AI' ? (
                <DualAiControlPanel
                  dualStatus={dualStatus}
                  creds={creds}
                  models={models}
                  form={dualForm}
                  onChange={(patch) => setDualForm((prev) => ({ ...prev, ...patch }))}
                  onSave={() => void handleSaveDualAiConfig()}
                  onRunNow={() => void handleRunDualAiNow()}
                  onApproveRun={(runId) => void handleApproveDualAiRun(runId)}
                  onRejectRun={(runId) => void handleRejectDualAiRun(runId)}
                  onGoToProviders={() => setActiveTab('providers')}
                  aiEnabled={aiEnabled}
                  busy={busy}
                  analyzing={analyzing}
                />
              ) : (
                <>
              {/* Execution Settings Grid */}
              <div className="grid grid-cols-1 md:grid-cols-12 gap-4 rounded-xl border border-[rgba(148,176,212,0.14)] bg-[#070D18] p-4">
                <div className="md:col-span-5 space-y-2.5">
                  <div className="flex items-center justify-between gap-2">
                    <div>
                      <p className="text-xs font-bold text-[#F0C985]">
                        Direct Market Execution (BUY_NOW / SELL_NOW)
                      </p>
                      <p className="text-[11px] text-[#92A4BC] mt-0.5">
                        Saat aktif, Full AI / Hybrid langsung open market order tanpa pending limit &amp; tanpa cancel.
                      </p>
                    </div>
                    <InstitutionalSwitch
                      checked={marketExecEnabled}
                      tone="gold"
                      onChange={setMarketExecEnabled}
                    />
                  </div>

                  {marketExecEnabled && fullAiStatus.environment === 'LIVE' && !fullAiStatus.config.live_market_execution_confirmed && (
                    <div className="space-y-2 rounded-xl border border-[#F0525A]/50 bg-[#F0525A]/10 p-3">
                      <label className="flex items-start gap-2 text-[11px] text-[#EEF3F9] cursor-pointer">
                        <input
                          type="checkbox"
                          checked={liveMktConfirm}
                          onChange={(e) => setLiveMktConfirm(e.target.checked)}
                          className="mt-0.5 accent-[#F0525A]"
                        />
                        <span>Saya memahami risiko Direct Market Execution pada akun LIVE</span>
                      </label>
                      <TextInput
                        value={liveMktPhrase}
                        onChange={(e) => setLiveMktPhrase(e.target.value)}
                        placeholder="Ketik: ENABLE LIVE MARKET EXECUTION"
                      />
                    </div>
                  )}
                </div>

                <div className="md:col-span-7 grid grid-cols-2 sm:grid-cols-4 gap-3">
                  <div>
                    <FieldLabel hint="0–100%">Min Confidence</FieldLabel>
                    <TextInput
                      type="number"
                      mono
                      min={0}
                      max={100}
                      value={minConfidence}
                      onChange={(e) => setMinConfidence(e.target.value)}
                    />
                    <input
                      type="range"
                      min={0}
                      max={100}
                      value={Math.max(0, Math.min(100, Number(minConfidence) || 0))}
                      onChange={(e) => setMinConfidence(e.target.value)}
                      className="mt-1.5 w-full accent-[#D8B268] cursor-pointer"
                    />
                  </div>
                  <div>
                    <FieldLabel hint="1–1000">Max Slippage (pts)</FieldLabel>
                    <TextInput
                      type="number"
                      mono
                      min={1}
                      max={1000}
                      value={maxSlippage}
                      onChange={(e) => setMaxSlippage(e.target.value)}
                    />
                  </div>
                  <div>
                    <FieldLabel hint="30–3600">Cooldown (dtk)</FieldLabel>
                    <TextInput
                      type="number"
                      mono
                      min={30}
                      max={3600}
                      value={cooldownSec}
                      onChange={(e) => setCooldownSec(e.target.value)}
                    />
                  </div>
                  <div>
                    <FieldLabel hint="0–10">Max Modify</FieldLabel>
                    <TextInput
                      type="number"
                      mono
                      min={0}
                      max={10}
                      value={maxMods}
                      onChange={(e) => setMaxMods(e.target.value)}
                    />
                  </div>
                </div>

                <div className="md:col-span-12 flex flex-wrap items-center justify-between gap-2 pt-3 border-t border-[rgba(148,176,212,0.1)]">
                  <p className="text-[11px] text-[#92A4BC]">
                    Single Cycle Lock aktif: saat posisi terbuka di MT5, AI otomatis menunggu posisi close (0 token terpakai).
                  </p>
                  <Button variant="gold" size="sm" loading={busy} onClick={() => void handleSaveFullAiConfig()}>
                    Simpan Pengaturan Mode AI
                  </Button>
                </div>
              </div>

              {/* Latest AI Market Analysis Breakdown */}
              <div className="rounded-xl border border-[rgba(148,176,212,0.14)] bg-[#070D18] p-4 space-y-3">
                <SectionHeader
                  title="AI Market Analysis Breakdown Terbaru"
                  right={
                    fullAiStatus.latest_analysis && (
                      <StatusPill
                        tone={
                          fullAiStatus.latest_analysis.decision.includes('BUY')
                            ? 'positive'
                            : fullAiStatus.latest_analysis.decision.includes('SELL')
                              ? 'negative'
                              : 'teal'
                        }
                      >
                        {fullAiStatus.latest_analysis.decision} •{' '}
                        {fullAiStatus.latest_analysis.confidence.toFixed(0)}%
                      </StatusPill>
                    )
                  }
                />

                {!fullAiStatus.latest_analysis ? (
                  <EmptyState
                    compact
                    title="Belum ada hasil analisis AI"
                    description="Tekan 'Analisis Sekarang' di kanan atas setelah candle MT5 tersinkronisasi."
                  />
                ) : (
                  <>
                    <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 text-xs font-mono-num">
                      <div className="rounded-lg border border-[rgba(148,176,212,0.1)] bg-[#0F192B] p-2.5">
                        <p className="text-[10px] text-[#64768E]">Bias / Kondisi</p>
                        <p className="font-bold text-[#EEF3F9] mt-0.5">
                          {fullAiStatus.latest_analysis.market_bias} /{' '}
                          {fullAiStatus.latest_analysis.market_condition}
                        </p>
                      </div>
                      <div className="rounded-lg border border-[rgba(148,176,212,0.1)] bg-[#0F192B] p-2.5">
                        <p className="text-[10px] text-[#64768E]">Entry / TF</p>
                        <p className="font-bold text-[#F0C985] mt-0.5">
                          {fullAiStatus.latest_analysis.entry_price ?? '—'} (
                          {fullAiStatus.latest_analysis.timeframe})
                        </p>
                      </div>
                      <div className="rounded-lg border border-[rgba(148,176,212,0.1)] bg-[#0F192B] p-2.5">
                        <p className="text-[10px] text-[#64768E]">SL / TP</p>
                        <p className="font-bold text-[#EEF3F9] mt-0.5">
                          <span className="text-[#F0525A]">
                            {fullAiStatus.latest_analysis.stop_loss ?? '—'}
                          </span>{' '}
                          /{' '}
                          <span className="text-[#16C784]">
                            {fullAiStatus.latest_analysis.take_profit ?? '—'}
                          </span>
                        </p>
                      </div>
                      <div className="rounded-lg border border-[rgba(148,176,212,0.1)] bg-[#0F192B] p-2.5">
                        <p className="text-[10px] text-[#64768E]">R:R / Risk Status</p>
                        <p className="font-bold text-[#16C784] mt-0.5">
                          {fullAiStatus.latest_analysis.risk_reward
                            ? `${fullAiStatus.latest_analysis.risk_reward}R`
                            : '—'}{' '}
                          • {fullAiStatus.latest_analysis.risk_status || '—'}
                        </p>
                      </div>
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-[11px] text-[#92A4BC]">
                      <div>
                        <strong className="text-[#1ED3D4]">SMC:</strong>{' '}
                        {fullAiStatus.latest_analysis.analysis?.smc || '—'}
                      </div>
                      <div>
                        <strong className="text-[#1ED3D4]">ICT:</strong>{' '}
                        {fullAiStatus.latest_analysis.analysis?.ict || '—'}
                      </div>
                      <div>
                        <strong className="text-[#1ED3D4]">CISD:</strong>{' '}
                        {fullAiStatus.latest_analysis.analysis?.cisd || '—'}
                      </div>
                      <div>
                        <strong className="text-[#1ED3D4]">MTF:</strong>{' '}
                        {fullAiStatus.latest_analysis.analysis?.mtf_alignment || '—'}
                      </div>
                      <div>
                        <strong className="text-[#F0C985]">Volatilitas:</strong>{' '}
                        {fullAiStatus.latest_analysis.analysis?.volatility || '—'}
                      </div>
                      <div>
                        <strong className="text-[#F0525A]">Invalidasi:</strong>{' '}
                        {fullAiStatus.latest_analysis.analysis?.invalidation || '—'}
                      </div>
                    </div>

                    <p className="text-xs text-[#EEF3F9] border-t border-[rgba(148,176,212,0.1)] pt-2.5">
                      <strong className="text-[#F0C985]">Alasan AI:</strong>{' '}
                      {fullAiStatus.latest_analysis.reason}
                    </p>
                  </>
                )}
              </div>
                </>
              )}
            </SurfaceCard>
          )}

          {fullAiStatus && (
            <CustomAiPlaybookCard
              playbook={customPlaybook}
              symbol={fullAiStatus.symbol}
              aiMode={aiMode}
              busy={busy}
              onChange={setCustomPlaybook}
              onSave={(next) => void handleSaveFullAiConfig({ custom_playbook: next })}
              onNotify={onNotify}
            />
          )}
        </div>
      )}

      {/* TAB 2: PROVIDERS & MODELS (BYOK VAULT) */}
      {activeTab === 'providers' && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
          {/* Left: Add & Manage Encrypted BYOK Credentials */}
          <div className="lg:col-span-5 space-y-4">
            <SurfaceCard padding="lg">
              <form onSubmit={handleSaveKey} className="space-y-3.5">
                <SectionHeader
                  icon={<KeyRound className="h-4 w-4" />}
                  title="Tambah Kredensial BYOK"
                  subtitle="Terenkripsi Fernet di backend — tidak pernah disimpan di browser atau APK."
                />

                <div className="flex flex-wrap gap-1.5">
                  {providerList.map((p) => (
                    <button
                      key={p.slug}
                      type="button"
                      onClick={() => setSelectedProvider(p.slug)}
                      className={`rounded-lg px-2.5 py-1.5 text-[11px] font-semibold border transition cursor-pointer ${
                        selectedProvider === p.slug
                          ? 'border-[#D8B268] bg-[#D8B268]/18 text-[#F0C985]'
                          : 'border-[rgba(148,176,212,0.16)] bg-[#070D18] text-[#92A4BC] hover:text-[#EEF3F9]'
                      }`}
                    >
                      {p.display_name}
                    </button>
                  ))}
                </div>

                <div>
                  <FieldLabel>Label Kredensial</FieldLabel>
                  <TextInput
                    value={label}
                    onChange={(e) => setLabel(e.target.value)}
                    placeholder="BYOK Key Utama"
                    required
                  />
                </div>

                <div>
                  <FieldLabel hint="Tersimpan terenkripsi">API Key BYOK</FieldLabel>
                  <TextInput
                    type="password"
                    value={apiKey}
                    onChange={(e) => setApiKey(e.target.value)}
                    placeholder="Tempel API key Anda di sini (min. 8 karakter)"
                    required
                    minLength={8}
                  />
                </div>

                {selectedProvider === 'custom' && (
                  <div>
                    <FieldLabel>Custom OpenAI-Compatible Base URL (HTTPS)</FieldLabel>
                    <TextInput
                      type="url"
                      mono
                      value={customBaseUrl}
                      onChange={(e) => setCustomBaseUrl(e.target.value)}
                      placeholder="https://your-openai-compatible-host/v1"
                      required
                    />
                  </div>
                )}

                <Button
                  type="submit"
                  variant="gold"
                  size="md"
                  fullWidth
                  loading={busy}
                  disabled={apiKey.length < 8}
                >
                  Simpan BYOK API Key
                </Button>
              </form>
            </SurfaceCard>

            <SurfaceCard padding="lg" className="space-y-3">
              <SectionHeader title={`Kredensial Tersimpan (${creds.length})`} />
              {creds.length === 0 ? (
                <EmptyState compact title="Belum ada API key tersimpan" />
              ) : (
                <div className="space-y-2.5">
                  {creds.map((c) => (
                    <div
                      key={c.id}
                      className="rounded-xl border border-[rgba(148,176,212,0.14)] bg-[#070D18] p-3.5 space-y-2.5 text-xs"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <p className="font-bold text-[#EEF3F9] truncate">
                            {c.provider_name} — {c.label}
                          </p>
                          <p className="text-[11px] text-[#92A4BC] font-mono-num mt-0.5">
                            {c.key_masked_display} •{' '}
                            <span
                              className={
                                c.last_test_status === 'CONNECTED'
                                  ? 'text-[#16C784] font-semibold'
                                  : 'text-[#F0B949]'
                              }
                            >
                              {c.last_test_status || 'UNTESTED'}
                            </span>
                            {c.last_test_latency_ms ? ` (${c.last_test_latency_ms} ms)` : ''}
                          </p>
                        </div>
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => setDeleteCredTarget(c)}
                          aria-label={`Hapus kredensial ${c.label}`}
                          className="rounded-lg p-1.5 text-[#92A4BC] hover:bg-[#F0525A]/15 hover:text-[#F0525A] transition cursor-pointer disabled:opacity-40"
                        >
                          <Trash2 className="h-4 w-4" />
                        </button>
                      </div>
                      <div className="flex gap-2">
                        <Button
                          variant="secondary"
                          size="xs"
                          fullWidth
                          disabled={busy}
                          onClick={() => void handleTest(c.id)}
                        >
                          Test Connection
                        </Button>
                        <Button
                          variant="secondary"
                          size="xs"
                          fullWidth
                          disabled={busy}
                          icon={<RefreshCw className="h-3 w-3 text-[#D8B268]" />}
                          onClick={() => void handleRefreshCatalog(c.provider_slug, c.id)}
                        >
                          Refresh Models
                        </Button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </SurfaceCard>
          </div>

          {/* Right: Dynamic Model Catalog & Budget Limits */}
          <SurfaceCard padding="lg" className="lg:col-span-7 space-y-4">
            <SectionHeader
              title={`Katalog Model & Budget Control (${selectedProvider.toUpperCase()})`}
              right={
                <StatusPill tone="warning" icon={<ShieldAlert className="h-3 w-3" />}>
                  AI Failure → WAIT / NO TRADE
                </StatusPill>
              }
            />

            <div className="rounded-xl border border-[rgba(148,176,212,0.16)] bg-[#070D18] p-3.5 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <p className="text-xs font-bold text-[#EEF3F9]">Budget Guard &amp; Daily Token Limit</p>
                  <p className="text-[11px] text-[#92A4BC]">
                    Matikan Daily Token Limit atau Budget Hard-Stop jika tidak ingin analisis diblokir saat saldo provider masih tersedia.
                  </p>
                </div>
                <Button
                  variant="gold"
                  size="xs"
                  loading={busy}
                  onClick={() => void handleSaveBudget()}
                >
                  Simpan Budget
                </Button>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                <div className="flex items-center justify-between gap-3 rounded-lg border border-[rgba(148,176,212,0.14)] bg-[#0B1424] px-3 py-2">
                  <div className="min-w-0">
                    <p className="text-xs font-semibold text-[#EEF3F9]">Daily Token Limit</p>
                    <p className="text-[10.5px] text-[#92A4BC]">
                      {dailyTokenLimitEnabled
                        ? `Aktif (maks ${Number(dailyTokenLimit || 0).toLocaleString()} tok/hari)`
                        : 'Nonaktif (Unlimited token harian)'}
                    </p>
                  </div>
                  <InstitutionalSwitch
                    checked={dailyTokenLimitEnabled}
                    loading={busy}
                    activeLabel="ON"
                    inactiveLabel="OFF"
                    onChange={(next) => void handleSaveBudget({ daily_token_limit_enabled: next })}
                  />
                </div>

                <div className="flex items-center justify-between gap-3 rounded-lg border border-[rgba(148,176,212,0.14)] bg-[#0B1424] px-3 py-2">
                  <div className="min-w-0">
                    <p className="text-xs font-semibold text-[#EEF3F9]">Budget Hard-Stop</p>
                    <p className="text-[10.5px] text-[#92A4BC]">
                      {hardStopOnBudget
                        ? 'Aktif (blokir otomatis saat limit tercapai)'
                        : 'Nonaktif (semua limit budget OFF)'}
                    </p>
                  </div>
                  <InstitutionalSwitch
                    checked={hardStopOnBudget}
                    loading={busy}
                    activeLabel="ON"
                    inactiveLabel="OFF"
                    onChange={(next) => void handleSaveBudget({ hard_stop_on_budget: next })}
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div>
                  <FieldLabel>Daily Token Limit (tok/hari)</FieldLabel>
                  <TextInput
                    type="number"
                    mono
                    min={5000}
                    max={50000000}
                    step={50000}
                    disabled={!dailyTokenLimitEnabled || !hardStopOnBudget}
                    value={dailyTokenLimitEnabled ? dailyTokenLimit : ''}
                    placeholder="Unlimited (OFF)"
                    onChange={(e) => setDailyTokenLimit(e.target.value)}
                  />
                </div>
                <div>
                  <FieldLabel>Daily Request Limit (0 = OFF)</FieldLabel>
                  <TextInput
                    type="number"
                    mono
                    min={0}
                    max={100000}
                    disabled={!hardStopOnBudget}
                    value={dailyLimit}
                    onChange={(e) => setDailyLimit(e.target.value)}
                  />
                </div>
                <div>
                  <FieldLabel hint={`≈ ${formatUsdAsIdr(Number(monthlyBudget) || 0, fxInfo.rate)}`}>
                    Monthly Budget ($)
                  </FieldLabel>
                  <TextInput
                    type="number"
                    mono
                    step="0.5"
                    disabled={!hardStopOnBudget}
                    value={monthlyBudget}
                    onChange={(e) => setMonthlyBudget(e.target.value)}
                  />
                </div>
              </div>
            </div>

            <div>
              <FieldLabel>Manual Model ID</FieldLabel>
              <div className="flex gap-1.5">
                <TextInput
                  mono
                  value={manualModel}
                  onChange={(e) => setManualModel(e.target.value)}
                  placeholder="deepseek-v4.1-flash"
                />
                <Button
                  variant="gold"
                  size="sm"
                  disabled={busy || !manualModel.trim()}
                  onClick={() => void handleActivate(selectedProvider, manualModel.trim())}
                >
                  Set
                </Button>
              </div>
            </div>

            <div className="max-h-[420px] overflow-y-auto rounded-xl border border-[rgba(148,176,212,0.14)] bg-[#070D18] divide-y divide-[rgba(148,176,212,0.08)]">
              {providerModels.length === 0 ? (
                <div className="p-6">
                  <EmptyState
                    compact
                    title={`Belum ada katalog model untuk ${selectedProvider.toUpperCase()}`}
                    description="Tekan 'Refresh Models' pada kredensial di samping atau ketik Manual Model ID di atas."
                  />
                </div>
              ) : (
                providerModels.slice(0, 50).map((m) => {
                  const isSelected =
                    activeCfg?.model_id === m.model_id &&
                    activeCfg?.provider_slug === m.provider_slug;
                  return (
                    <div
                      key={m.id}
                      className="flex items-center justify-between gap-3 px-3.5 py-2.5 text-xs hover:bg-[#0F192B]/70"
                    >
                      <div className="min-w-0">
                        <p className="font-mono-num font-semibold text-[#EEF3F9] truncate">
                          {m.model_id}
                        </p>
                        <p className="text-[11px] text-[#92A4BC] font-mono-num">
                          Source: {m.source_type}
                          {m.context_window ? ` • ${(m.context_window / 1000).toFixed(0)}k ctx` : ''}
                          {m.input_price_per_1m != null
                            ? ` • $${m.input_price_per_1m.toFixed(2)}/1M`
                            : ''}
                        </p>
                      </div>
                      <Button
                        variant={isSelected ? 'success' : 'secondary'}
                        size="xs"
                        disabled={busy || isSelected}
                        icon={isSelected ? <CheckCircle2 className="h-3 w-3" /> : undefined}
                        onClick={() => void handleActivate(m.provider_slug, m.model_id)}
                      >
                        {isSelected ? 'AKTIF' : 'Pilih Model'}
                      </Button>
                    </div>
                  );
                })
              )}
            </div>
          </SurfaceCard>
        </div>
      )}

      {/* TAB 3: DECISION & PENDING EVALUATION HISTORY */}
      {activeTab === 'history' && (
        <div className="space-y-4">
          {/* Active Pending Order Re-Analysis Monitor */}
          {fullAiStatus && (
            <SurfaceCard padding="md" className="space-y-3">
              <SectionHeader
                icon={<Clock className="h-4 w-4" />}
                title="Pending Order Auto Re-Analysis Monitor"
                right={
                  fullAiStatus.active_pending_order ? (
                    <StatusPill tone="gold">
                      Ticket #{fullAiStatus.active_pending_order.broker_ticket}
                    </StatusPill>
                  ) : (
                    <StatusPill tone="neutral">Tidak ada pending order</StatusPill>
                  )
                }
              />

              {fullAiStatus.active_pending_order && (
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 rounded-xl border border-[#D8B268]/30 bg-[#070D18] p-3 text-xs font-mono-num">
                  <div>
                    <span className="text-[10px] text-[#64768E] block">Order &amp; Lot</span>
                    <span className="font-bold text-[#EEF3F9]">
                      {fullAiStatus.active_pending_order.order_type} •{' '}
                      {fullAiStatus.active_pending_order.volume}
                    </span>
                  </div>
                  <div>
                    <span className="text-[10px] text-[#64768E] block">Entry / SL / TP</span>
                    <span className="font-semibold text-[#1ED3D4]">
                      {fullAiStatus.active_pending_order.entry_price} /{' '}
                      {fullAiStatus.active_pending_order.stop_loss} /{' '}
                      {fullAiStatus.active_pending_order.take_profit}
                    </span>
                  </div>
                  <div>
                    <span className="text-[10px] text-[#64768E] block">Modifikasi</span>
                    <span className="text-[#EEF3F9]">
                      {fullAiStatus.active_pending_order.modification_count} /{' '}
                      {fullAiStatus.active_pending_order.max_modifications}
                    </span>
                  </div>
                  <div>
                    <span className="text-[10px] text-[#64768E] block">Thesis / Aksi</span>
                    <span className="font-bold text-[#F0B949]">
                      {fullAiStatus.active_pending_order.thesis_status} •{' '}
                      {fullAiStatus.active_pending_order.last_ai_action || '—'}
                    </span>
                  </div>
                </div>
              )}

              {pendingEvals.length > 0 && (
                <div className="space-y-1.5">
                  <p className="text-[11px] font-bold uppercase tracking-wider text-[#92A4BC]">
                    Riwayat Re-Evaluasi Pending ({pendingEvals.length})
                  </p>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                    {pendingEvals.slice(0, 8).map((ev) => (
                      <div
                        key={ev.id}
                        className="rounded-xl border border-[rgba(148,176,212,0.12)] bg-[#070D18] px-3 py-2 text-xs space-y-1"
                      >
                        <div className="flex justify-between items-center gap-2 font-mono-num">
                          <span className="font-bold text-[#F0C985]">
                            {ev.ai_action} ({ev.thesis_status})
                          </span>
                          <StatusPill tone={ev.risk_approved ? 'positive' : 'negative'}>
                            {ev.execution_status}
                          </StatusPill>
                        </div>
                        <p className="text-[11px] text-[#92A4BC] line-clamp-2">{ev.reason}</p>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </SurfaceCard>
          )}

          {/* Full AI Final Decision Log */}
          <SurfaceCard padding="md" className="space-y-3">
            <SectionHeader
              title={`Riwayat Keputusan FULL AI ANALYSIS (${fullAiHistory.length})`}
              right={
                <div className="flex items-center gap-2">
                  {(fullAiHistory.length > 0 || pendingEvals.length > 0) && (
                    <Button
                      variant="danger"
                      size="xs"
                      disabled={busy}
                      icon={<Trash2 className="h-3 w-3" />}
                      onClick={() => setClearHistoryTarget('full_ai')}
                    >
                      Bersihkan Riwayat AI
                    </Button>
                  )}
                  <Button
                    variant="secondary"
                    size="xs"
                    icon={<RefreshCw className="h-3 w-3" />}
                    onClick={() => void loadAll()}
                  >
                    Refresh
                  </Button>
                </div>
              }
            />

            {fullAiHistory.length === 0 ? (
              <EmptyState compact title="Belum ada riwayat keputusan AI" />
            ) : (
              <>
                <div className="hidden md:block overflow-x-auto">
                  <table className="w-full text-left text-xs font-mono-num">
                    <thead className="text-[11px] text-[#64768E] border-b border-[rgba(148,176,212,0.12)]">
                      <tr>
                        <th className="py-2 pr-3">Waktu (UTC)</th>
                        <th className="py-2 pr-3">Keputusan</th>
                        <th className="py-2 pr-3">Bias</th>
                        <th className="py-2 pr-3">Conf</th>
                        <th className="py-2 pr-3">Entry / SL / TP</th>
                        <th className="py-2 pr-3">Risk</th>
                        <th className="py-2">Alasan</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[rgba(148,176,212,0.08)]">
                      {fullAiHistory.map((h) => (
                        <tr key={h.id} className="hover:bg-[#142238]/50">
                          <td className="py-2 pr-3 text-[#92A4BC] whitespace-nowrap">
                            {h.created_at.slice(0, 19).replace('T', ' ')}
                          </td>
                          <td className="py-2 pr-3 whitespace-nowrap">
                            <StatusPill
                              tone={
                                h.decision.includes('BUY')
                                  ? 'positive'
                                  : h.decision.includes('SELL')
                                    ? 'negative'
                                    : 'neutral'
                              }
                            >
                              {h.decision}
                            </StatusPill>
                          </td>
                          <td className="py-2 pr-3 text-[#EEF3F9]">{h.market_bias || '—'}</td>
                          <td className="py-2 pr-3 text-[#F0C985] font-bold">
                            {h.confidence.toFixed(0)}%
                          </td>
                          <td className="py-2 pr-3 text-[#EEF3F9] whitespace-nowrap">
                            {h.entry_price ?? '—'} /{' '}
                            <span className="text-[#F0525A]">{h.stop_loss ?? '—'}</span> /{' '}
                            <span className="text-[#16C784]">{h.take_profit ?? '—'}</span>
                          </td>
                          <td className="py-2 pr-3 text-[#16C784] whitespace-nowrap">
                            {h.risk_status || '—'}
                          </td>
                          <td className="py-2 text-[#92A4BC] max-w-[280px] truncate">{h.reason}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                {/* Mobile Cards */}
                <div className="md:hidden space-y-2 text-xs font-mono-num">
                  {fullAiHistory.map((h) => (
                    <div key={h.id} className="dbs-surface-inset p-3 space-y-1.5">
                      <div className="flex items-center justify-between gap-2">
                        <StatusPill
                          tone={
                            h.decision.includes('BUY')
                              ? 'positive'
                              : h.decision.includes('SELL')
                                ? 'negative'
                                : 'neutral'
                          }
                        >
                          {h.decision} • {h.confidence.toFixed(0)}%
                        </StatusPill>
                        <span className="text-[10px] text-[#92A4BC]">
                          {h.created_at.slice(5, 16).replace('T', ' ')}
                        </span>
                      </div>
                      <p className="text-[11px] text-[#EEF3F9]">
                        Entry {h.entry_price ?? '—'} • SL {h.stop_loss ?? '—'} • TP{' '}
                        {h.take_profit ?? '—'}
                      </p>
                      <p className="text-[11px] text-[#92A4BC] font-sans line-clamp-2">{h.reason}</p>
                    </div>
                  ))}
                </div>
              </>
            )}
          </SurfaceCard>
        </div>
      )}

      {/* TAB 4: DUAL-AI COMPARISON DASHBOARD & VERIFIED SCORECARD */}
      {activeTab === 'dual-comparison' && (
        <DualAiComparisonTab
          scorecard={dualStatus?.scorecard ?? null}
          runs={dualHistory}
          usdToIdrRate={fxInfo.rate}
          busy={busy}
          onRefresh={() => void loadAll()}
          onClearHistory={() => setClearHistoryTarget('dual_ai')}
          onApproveRun={(runId) => void handleApproveDualAiRun(runId)}
          onRejectRun={(runId) => void handleRejectDualAiRun(runId)}
        />
      )}

      {/* Confirmation Modal for Clearing AI Decision / Dual-AI History */}
      <ConfirmModal
        open={Boolean(clearHistoryTarget)}
        onClose={() => setClearHistoryTarget(null)}
        title={
          clearHistoryTarget === 'dual_ai'
            ? 'Bersihkan Log Dual-AI Comparison?'
            : 'Bersihkan Riwayat Keputusan AI?'
        }
        icon={<Trash2 className="h-5 w-5" />}
        tone="danger"
        confirmLabel="Bersihkan Log"
        loading={busy}
        onConfirm={handleConfirmClearAiHistory}
      >
        <p>
          {clearHistoryTarget === 'dual_ai'
            ? `Seluruh ${dualHistory.length} rekaman perbandingan AI 1 vs AI 2 akan dihapus dari daftar riwayat Dual-AI.`
            : `Seluruh ${fullAiHistory.length} riwayat keputusan Full AI dan ${pendingEvals.length} log evaluasi pending akan dihapus dari daftar.`}
        </p>
        <p>
          API key BYOK, konfigurasi mode AI, posisi/order MT5 aktif, dan audit keamanan sistem tidak terpengaruh.
        </p>
      </ConfirmModal>

      {/* Confirmation Modal for Deleting BYOK Credential */}
      <ConfirmModal
        open={Boolean(deleteCredTarget)}
        onClose={() => setDeleteCredTarget(null)}
        title="Hapus Kredensial BYOK?"
        icon={<Trash2 className="h-5 w-5" />}
        tone="danger"
        confirmLabel="Hapus API Key"
        loading={busy}
        onConfirm={handleConfirmDeleteCred}
      >
        <p>
          Kredensial terenkripsi{' '}
          <strong className="text-[#EEF3F9]">
            {deleteCredTarget?.provider_name} — {deleteCredTarget?.label}
          </strong>{' '}
          akan dihapus permanen dari backend.
        </p>
        <p>
          Jika kredensial ini sedang aktif digunakan, AI Center akan otomatis berhenti menganalisa sampai Anda menyimpan API key baru.
        </p>
      </ConfirmModal>
    </div>
  );
};
