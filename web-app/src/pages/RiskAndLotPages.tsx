import React, { useEffect, useState } from 'react';
import { Calculator, ShieldCheck } from 'lucide-react';
import { dbsApi } from '../api/client';

interface RiskLotProps {
  onGlobalRefresh: () => void;
  onNotify: (msg: string, isError?: boolean) => void;
}

export const RiskManagementPage: React.FC<RiskLotProps> = ({ onGlobalRefresh, onNotify }) => {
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

  useEffect(() => {
    dbsApi
      .riskSettings()
      .then((d) => {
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
      })
      .catch((e) => onNotify((e as Error).message, true));
  }, [onNotify]);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!confirmRisk) {
      onNotify('Centang konfirmasi risiko eksplisit terlebih dahulu sebelum menyimpan.', true);
      return;
    }
    setBusy(true);
    try {
      await dbsApi.updateRiskSettings({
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
      });
      onNotify('Parameter Risk Engine tersimpan & dikonfirmasi di backend.');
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

  return (
    <form onSubmit={handleSave} className="space-y-4">
      <div className="dbs-card-gold p-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-lg font-extrabold text-[#F0F4F8] flex items-center gap-2">
            <ShieldCheck className="h-5 w-5 text-[#D6AE63]" /> Risk Management Center
          </h1>
          <p className="text-xs text-[#8998AC]">
            Otoritas terakhir yang ditegakkan di Backend & MT5 EA. AI tidak dapat melonggarkan atau melewati aturan ini.
          </p>
        </div>
        <span className="rounded-lg border border-[#16C784]/45 bg-[#16C784]/15 px-3 py-1 text-xs font-bold text-[#16C784]">
          SL WAJIB • MAX 1 POSITION • MAX 1 PENDING
        </span>
      </div>

      <div className="dbs-card p-5 space-y-4">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3.5 text-xs">
          {fields.map(([key, label]) => (
            <div key={key}>
              <label className="block text-[#8998AC] mb-1">{label}</label>
              <input
                type="number"
                step="any"
                required
                value={String(form[key])}
                onChange={(e) => setForm((p) => ({ ...p, [key]: e.target.value }))}
                className="w-full rounded-xl border border-[rgba(145,170,200,0.2)] bg-[#070D17] px-3 py-2 text-[#F0F4F8] tabular-nums"
              />
            </div>
          ))}
        </div>

        <div className="flex flex-wrap gap-5 pt-2 text-xs text-[#F0F4F8]">
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={form.allow_overnight}
              onChange={(e) => setForm((p) => ({ ...p, allow_overnight: e.target.checked }))}
            />
            Izinkan Overnight Holding
          </label>
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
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
          {busy ? 'Menyimpan...' : 'Konfirmasi & Simpan Risk Settings'}
        </button>
      </div>
    </form>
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
