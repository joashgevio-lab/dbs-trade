import React, { useEffect, useState } from 'react';
import { BrainCircuit, CheckCircle2, KeyRound, RefreshCw, Trash2, ShieldAlert } from 'lucide-react';
import { dbsApi } from '../api/client';
import type {
  AIActiveConfig,
  AICostStats,
  AICredentialItem,
  AIModelItem,
  AIProviderItem,
  AIUsageStats,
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

  const loadAll = async () => {
    try {
      const [p, c, m, cfg, u, cs] = await Promise.all([
        dbsApi.aiProviders(),
        dbsApi.aiCredentials(),
        dbsApi.aiModels(),
        dbsApi.aiActiveConfig(),
        dbsApi.aiUsage(),
        dbsApi.aiCost(),
      ]);
      setProviders(p);
      setCreds(c);
      setModels(m);
      setActiveCfg(cfg);
      setUsage(u);
      setCost(cs);
      if (cfg.provider_slug) setSelectedProvider(cfg.provider_slug);
      if (cfg.model_id) setManualModel(cfg.model_id);
      setMonthlyBudget(String(cfg.monthly_budget_usd));
      setDailyLimit(String(cfg.daily_request_limit));
    } catch (err) {
      onNotify((err as Error).message, true);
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

  return (
    <div className="space-y-4">
      <div className="dbs-card-gold p-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-lg font-extrabold text-[#F0F4F8] flex items-center gap-2">
            <BrainCircuit className="h-5 w-5 text-[#19C7C8]" /> AI Center (BYOK & Token Optimizer)
          </h1>
          <p className="text-xs text-[#8998AC]">
            Single active provider/model. AI hanya lapisan konfirmasi setelah setup lokal valid & lock IDLE — tidak pernah melewati Risk Engine.
          </p>
        </div>
        <div className="text-xs tabular-nums flex items-center gap-2">
          <span className="rounded-lg border border-[#D6AE63]/45 bg-[#D6AE63]/15 px-3 py-1 font-bold text-[#D6AE63]">
            Aktif: {activeCfg?.provider_slug?.toUpperCase() || 'BELUM DIPILIH'} / {activeCfg?.model_id || '—'}
          </span>
        </div>
      </div>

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
