import React, { useEffect, useState } from 'react';
import { Calculator, CheckCircle2, ShieldAlert } from 'lucide-react';
import { dbsApi } from '../api/client';
import type { RiskLotProps } from './RiskManagementPage';
import {
  Button,
  FieldLabel,
  HeroBanner,
  PageSkeleton,
  SectionHeader,
  SegmentedTabs,
  StatusPill,
  SurfaceCard,
  TextInput,
} from '../components/ui';

export interface LotManagementPageProps extends RiskLotProps {
  liveBid?: number | null;
}

export const LotManagementPage: React.FC<LotManagementPageProps> = ({
  liveBid,
  onGlobalRefresh,
  onNotify,
}) => {
  const [loading, setLoading] = useState(true);
  const [lotMode, setLotMode] = useState<'MANUAL' | 'AUTO'>('MANUAL');
  const [manualLot, setManualLot] = useState('0.01');
  const [autoBasis, setAutoBasis] = useState<'EQUITY' | 'BALANCE'>('EQUITY');
  const [autoRiskPct, setAutoRiskPct] = useState('1.0');
  const [previewEntry, setPreviewEntry] = useState(() =>
    liveBid && liveBid > 0 ? liveBid.toFixed(2) : ''
  );
  const [previewSl, setPreviewSl] = useState(() =>
    liveBid && liveBid > 0 ? (liveBid - 5).toFixed(2) : ''
  );
  const [previewResult, setPreviewResult] = useState<Record<string, unknown> | null>(null);
  const [busy, setBusy] = useState(false);
  const [calculating, setCalculating] = useState(false);

  // Hydrate default preview entry/SL from live MT5 bid once available (never stale 2650!)
  useEffect(() => {
    if (!previewEntry && liveBid && liveBid > 0) {
      setPreviewEntry(liveBid.toFixed(2));
      setPreviewSl((liveBid - 5).toFixed(2));
    }
  }, [liveBid, previewEntry]);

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
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadLot();
  }, []);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (busy) return;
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
      const eNum = Number(previewEntry);
      const sNum = Number(previewSl);
      await loadLot(eNum > 0 ? eNum : undefined, sNum > 0 ? sNum : undefined);
    } catch (err) {
      onNotify((err as Error).message, true);
    } finally {
      setBusy(false);
    }
  };

  const handlePreview = async () => {
    const eNum = Number(previewEntry);
    const sNum = Number(previewSl);
    if (!Number.isFinite(eNum) || !Number.isFinite(sNum) || eNum <= 0 || sNum <= 0 || eNum === sNum) {
      onNotify('Masukkan harga Entry dan Stop Loss yang valid & berbeda untuk simulasi.', true);
      return;
    }
    setCalculating(true);
    try {
      await loadLot(eNum, sNum);
    } finally {
      setCalculating(false);
    }
  };

  if (loading) {
    return <PageSkeleton cards={2} />;
  }

  return (
    <div className="space-y-4">
      <HeroBanner
        icon={<Calculator className="h-5 w-5" />}
        title="Lot Management & Broker-Spec Calculator"
        subtitle="Manual Lot tidak pernah diubah oleh AI atau dibulatkan diam-diam. Auto Lot memakai tick size/value & contract size aktual dari MT5."
        actions={
          <StatusPill tone="gold">
            Mode: {lotMode} {lotMode === 'MANUAL' ? `(${manualLot} lot)` : `(${autoRiskPct}% ${autoBasis})`}
          </StatusPill>
        }
      />

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <SurfaceCard padding="lg" className="lg:col-span-6">
          <form onSubmit={handleSave} className="space-y-4">
            <SectionHeader title="Konfigurasi Ukuran Lot" />

            <SegmentedTabs
              fullWidth
              activeId={lotMode}
              onChange={setLotMode}
              items={[
                { id: 'MANUAL', label: 'MANUAL LOT' },
                { id: 'AUTO', label: 'AUTO LOT (BY RISK %)' },
              ]}
            />

            {lotMode === 'MANUAL' ? (
              <div className="space-y-3">
                <div>
                  <FieldLabel>Preset Cepat (lot)</FieldLabel>
                  <div className="grid grid-cols-4 gap-2">
                    {['0.01', '0.02', '0.05', '0.10'].map((preset) => (
                      <button
                        key={preset}
                        type="button"
                        onClick={() => setManualLot(preset)}
                        className={`rounded-xl py-2 font-mono-num text-xs font-bold border transition cursor-pointer ${
                          manualLot === preset
                            ? 'border-[#D8B268] bg-[#D8B268]/18 text-[#F0C985]'
                            : 'border-[rgba(148,176,212,0.16)] bg-[#070D18] text-[#92A4BC] hover:text-[#EEF3F9]'
                        }`}
                      >
                        {preset}
                      </button>
                    ))}
                  </div>
                </div>
                <div>
                  <FieldLabel>Custom Manual Lot</FieldLabel>
                  <TextInput
                    type="number"
                    mono
                    step="0.01"
                    min="0.01"
                    required
                    value={manualLot}
                    onChange={(e) => setManualLot(e.target.value)}
                  />
                </div>
              </div>
            ) : (
              <div className="space-y-3">
                <div>
                  <FieldLabel>Basis Perhitungan Auto Lot</FieldLabel>
                  <SegmentedTabs
                    fullWidth
                    size="sm"
                    activeId={autoBasis}
                    onChange={setAutoBasis}
                    items={[
                      { id: 'EQUITY', label: 'EQUITY' },
                      { id: 'BALANCE', label: 'BALANCE' },
                    ]}
                  />
                </div>
                <div>
                  <FieldLabel hint="Divalidasi terhadap broker lot step">
                    Risk Percentage per Trade (%)
                  </FieldLabel>
                  <TextInput
                    type="number"
                    mono
                    step="0.1"
                    min="0.1"
                    required
                    value={autoRiskPct}
                    onChange={(e) => setAutoRiskPct(e.target.value)}
                  />
                </div>
              </div>
            )}

            <Button type="submit" variant="gold" size="md" fullWidth loading={busy}>
              {busy ? 'Memvalidasi...' : 'Konfirmasi & Simpan Lot Settings'}
            </Button>
          </form>
        </SurfaceCard>

        <SurfaceCard padding="lg" className="lg:col-span-6 space-y-4">
          <SectionHeader
            title="Simulasi Kalkulasi Risiko & Margin"
            subtitle="Menggunakan spesifikasi simbol MT5 aktual (volume_min, volume_max, volume_step, leverage)."
          />

          <div className="grid grid-cols-2 gap-3">
            <div>
              <FieldLabel hint={liveBid ? `Live Bid: ${liveBid.toFixed(2)}` : undefined}>
                Contoh Entry Price
              </FieldLabel>
              <TextInput
                type="number"
                mono
                step="0.01"
                placeholder="Masukkan harga entry"
                value={previewEntry}
                onChange={(e) => setPreviewEntry(e.target.value)}
              />
            </div>
            <div>
              <FieldLabel>Contoh Stop Loss</FieldLabel>
              <TextInput
                type="number"
                mono
                step="0.01"
                placeholder="Masukkan harga SL"
                value={previewSl}
                onChange={(e) => setPreviewSl(e.target.value)}
              />
            </div>
          </div>

          <Button
            variant="secondary"
            size="sm"
            loading={calculating}
            onClick={() => void handlePreview()}
          >
            Hitung Estimasi dari Backend
          </Button>

          {previewResult ? (
            <div className="rounded-xl border border-[rgba(148,176,212,0.16)] bg-[#070D18] p-4 space-y-2 text-xs font-mono-num">
              <div className="flex justify-between items-center pb-1.5 border-b border-[rgba(148,176,212,0.1)]">
                <span className="text-[#92A4BC]">Status Validasi Broker</span>
                <StatusPill
                  tone={previewResult.valid ? 'positive' : 'negative'}
                  icon={
                    previewResult.valid ? (
                      <CheckCircle2 className="h-3 w-3" />
                    ) : (
                      <ShieldAlert className="h-3 w-3" />
                    )
                  }
                >
                  {previewResult.valid ? 'VALID' : 'REJECTED'}
                </StatusPill>
              </div>
              <div className="flex justify-between">
                <span className="text-[#92A4BC]">Calculated Lot</span>
                <span className="font-bold text-[#EEF3F9]">
                  {String(previewResult.calculated_lot ?? '—')}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-[#92A4BC]">Estimated Risk ($)</span>
                <span className="text-[#F0C985] font-semibold">
                  {previewResult.estimated_risk_amount != null
                    ? `$${String(previewResult.estimated_risk_amount)}`
                    : '—'}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-[#92A4BC]">Estimated Risk (%)</span>
                <span className="text-[#F0C985] font-semibold">
                  {previewResult.estimated_risk_percent != null
                    ? `${String(previewResult.estimated_risk_percent)}%`
                    : '—'}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-[#92A4BC]">Estimated Margin</span>
                <span className="text-[#EEF3F9]">
                  {previewResult.estimated_margin != null
                    ? `$${String(previewResult.estimated_margin)}`
                    : '—'}
                </span>
              </div>
              {Array.isArray(previewResult.rejection_reasons) &&
                previewResult.rejection_reasons.length > 0 && (
                  <p className="text-[#F0525A] pt-1.5 border-t border-[rgba(148,176,212,0.1)] font-sans">
                    Alasan: {(previewResult.rejection_reasons as string[]).join('; ')}
                  </p>
                )}
            </div>
          ) : (
            <p className="text-xs text-[#64768E] rounded-xl border border-dashed border-[rgba(148,176,212,0.16)] bg-[#070D18]/70 p-4">
              Tekan <strong>Hitung Estimasi dari Backend</strong> untuk memverifikasi lot &amp; margin terhadap spesifikasi simbol MT5 aktual.
            </p>
          )}
        </SurfaceCard>
      </div>
    </div>
  );
};
