/**
 * AI Center USD -> IDR display conversion preference & formatter.
 * Strictly for UI cost/budget display inside AI Center — never affects trading or MT5 execution.
 */

export type AiFxMode = 'AUTO' | 'MANUAL';

const FX_MODE_KEY = 'dbs_ai_fx_mode';
const FX_MANUAL_RATE_KEY = 'dbs_ai_fx_manual_rate';
export const DEFAULT_USD_IDR_RATE = 16300;

export interface AiFxPreference {
  mode: AiFxMode;
  manualRate: number;
}

export function loadAiFxPreference(): AiFxPreference {
  try {
    const rawMode = localStorage.getItem(FX_MODE_KEY);
    const mode: AiFxMode = rawMode === 'MANUAL' ? 'MANUAL' : 'AUTO';
    const rawRate = Number(localStorage.getItem(FX_MANUAL_RATE_KEY));
    const manualRate =
      Number.isFinite(rawRate) && rawRate >= 1000 && rawRate <= 100000
        ? Math.round(rawRate)
        : DEFAULT_USD_IDR_RATE;
    return { mode, manualRate };
  } catch {
    return { mode: 'AUTO', manualRate: DEFAULT_USD_IDR_RATE };
  }
}

export function saveAiFxPreference(mode: AiFxMode, manualRate: number): AiFxPreference {
  const safeRate =
    Number.isFinite(manualRate) && manualRate >= 1000 && manualRate <= 100000
      ? Math.round(manualRate)
      : DEFAULT_USD_IDR_RATE;
  const safeMode: AiFxMode = mode === 'MANUAL' ? 'MANUAL' : 'AUTO';
  try {
    localStorage.setItem(FX_MODE_KEY, safeMode);
    localStorage.setItem(FX_MANUAL_RATE_KEY, String(safeRate));
  } catch {
    // ignore storage quota errors
  }
  return { mode: safeMode, manualRate: safeRate };
}

export function resolveEffectiveUsdToIdrRate(
  backendLiveRate?: number | null,
  backendSource?: string | null
): { rate: number; label: string; isManual: boolean } {
  const pref = loadAiFxPreference();
  if (pref.mode === 'MANUAL') {
    return {
      rate: pref.manualRate,
      label: `Manual • Rp ${formatIdrNumber(pref.manualRate)}/USD`,
      isManual: true,
    };
  }
  const liveValid =
    typeof backendLiveRate === 'number' &&
    Number.isFinite(backendLiveRate) &&
    backendLiveRate >= 1000 &&
    backendLiveRate <= 100000;
  const rate = liveValid ? backendLiveRate : DEFAULT_USD_IDR_RATE;
  const srcTag =
    liveValid && backendSource && !backendSource.includes('FALLBACK')
      ? 'Live FX'
      : 'Est. Kurs';
  return {
    rate,
    label: `${srcTag} • Rp ${formatIdrNumber(Math.round(rate))}/USD`,
    isManual: false,
  };
}

export function formatIdrNumber(val: number): string {
  return new Intl.NumberFormat('id-ID', {
    maximumFractionDigits: 0,
  }).format(Math.round(val));
}

/**
 * Format USD amount into clean Indonesian Rupiah matching Helipod.io style (`Rp 2.764`).
 * For tiny non-zero values (< Rp 10), shows 1 decimal (`Rp 1,5`) instead of rounding down to `Rp 0`.
 */
export function formatUsdAsIdr(usdAmount: number, usdToIdrRate: number): string {
  const safeUsd = Number.isFinite(usdAmount) ? Math.max(0, usdAmount) : 0;
  const safeRate = Number.isFinite(usdToIdrRate) && usdToIdrRate > 0 ? usdToIdrRate : DEFAULT_USD_IDR_RATE;
  const idr = safeUsd * safeRate;
  if (idr <= 0) return 'Rp 0';
  if (idr < 10) {
    return `Rp ${new Intl.NumberFormat('id-ID', {
      minimumFractionDigits: 1,
      maximumFractionDigits: 2,
    }).format(idr)}`;
  }
  return `Rp ${formatIdrNumber(idr)}`;
}
