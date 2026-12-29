import React from 'react';
import {
  CheckCircle2,
  GitCompareArrows,
  RefreshCw,
  ShieldAlert,
  Trash2,
  XCircle,
} from 'lucide-react';
import type { DualAIRunRecord, DualAIScorecard } from '../../types/api';
import { DEFAULT_USD_IDR_RATE, formatUsdAsIdr } from '../../utils/aiCurrency';
import {
  Button,
  EmptyState,
  MetricTile,
  SectionHeader,
  StatusPill,
  SurfaceCard,
} from '../ui';

interface DualAiComparisonTabProps {
  scorecard: DualAIScorecard | null;
  runs: DualAIRunRecord[];
  usdToIdrRate?: number;
  busy: boolean;
  onRefresh: () => void;
  onClearHistory: () => void;
  onApproveRun: (runId: string) => void;
  onRejectRun: (runId: string) => void;
}

const consensusTone = (status: string): 'positive' | 'negative' | 'warning' | 'teal' | 'gold' | 'neutral' => {
  if (status === 'CONSENSUS_BUY') return 'positive';
  if (status === 'CONSENSUS_SELL') return 'negative';
  if (status === 'CONFLICT' || status === 'REJECTED' || status === 'HOLD_ERROR') return 'warning';
  if (status === 'WAIT') return 'teal';
  return 'neutral';
};

export const DualAiComparisonTab: React.FC<DualAiComparisonTabProps> = ({
  scorecard,
  runs,
  usdToIdrRate = DEFAULT_USD_IDR_RATE,
  busy,
  onRefresh,
  onClearHistory,
  onApproveRun,
  onRejectRun,
}) => {
  const sc = scorecard;

  return (
    <div className="space-y-4">
      {/* Verified Dual-AI Performance Scorecard (MT5 Truth — NEVER fabricated) */}
      <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-3">
        <MetricTile
          compact
          label="Total Dual-AI Runs"
          value={String(sc?.total_runs ?? 0)}
          sublabel={`Executed MT5: ${sc?.executed_trades ?? 0}`}
        />
        <MetricTile
          compact
          label="Consensus Approved"
          value={String(sc?.consensus_approved ?? 0)}
          tone="positive"
          sublabel={`Agreement: ${(sc?.agreement_rate_pct ?? 0).toFixed(1)}%`}
        />
        <MetricTile
          compact
          label="Rejected / Conflict"
          value={`${sc?.rejected_count ?? 0} / ${sc?.conflict_count ?? 0}`}
          tone="warning"
          sublabel={`Errors/Hold: ${sc?.error_or_timeout_count ?? 0}`}
        />
        <MetricTile
          compact
          label="MT5 Verified Win Rate"
          value={sc && sc.verified_closed_trades > 0 ? `${sc.verified_win_rate_pct.toFixed(1)}%` : '—'}
          tone={sc && sc.verified_win_rate_pct >= 50 ? 'positive' : 'teal'}
          sublabel={`Closed: ${sc?.verified_closed_trades ?? 0} (${sc?.winning_trades ?? 0}W/${sc?.losing_trades ?? 0}L)`}
        />
        <MetricTile
          compact
          label="Verified Net P/L"
          value={
            sc && sc.verified_closed_trades > 0
              ? `${sc.verified_net_pnl_usd >= 0 ? '+' : '-'}$${Math.abs(sc.verified_net_pnl_usd).toFixed(2)}`
              : '$0.00'
          }
          tone={(sc?.verified_net_pnl_usd ?? 0) >= 0 ? 'positive' : 'negative'}
          sublabel="Berdasarkan Deal MT5 Aktual"
        />
        <MetricTile
          compact
          label="Avg Latency & Cost (IDR)"
          value={`${sc?.ai1_avg_latency_ms ?? 0}/${sc?.ai2_avg_latency_ms ?? 0}ms`}
          tone="gold"
          sublabel={`${(sc?.total_tokens ?? 0).toLocaleString()} tok • ${formatUsdAsIdr(sc?.total_estimated_cost_usd ?? 0, usdToIdrRate)} ($${(sc?.total_estimated_cost_usd ?? 0).toFixed(4)})`}
        />
      </div>

      {/* Side-by-Side Comparison Feed */}
      <SurfaceCard padding="lg" className="space-y-4">
        <SectionHeader
          icon={<GitCompareArrows className="h-4 w-4" />}
          title={`Dual-AI Side-by-Side Comparison Dashboard (${runs.length})`}
          subtitle="Perbandingan lengkap AI 1 (Primary Market Analyst) vs AI 2 (Independent Blind Validator), snapshot harga, dan hasil P/L MT5 aktual."
          right={
            <div className="flex items-center gap-2">
              {runs.length > 0 && (
                <Button
                  variant="danger"
                  size="xs"
                  disabled={busy}
                  icon={<Trash2 className="h-3 w-3" />}
                  onClick={onClearHistory}
                >
                  Bersihkan Log Dual-AI
                </Button>
              )}
              <Button
                variant="secondary"
                size="xs"
                icon={<RefreshCw className="h-3 w-3" />}
                onClick={onRefresh}
              >
                Refresh
              </Button>
            </div>
          }
        />

        {runs.length === 0 ? (
          <EmptyState
            title="Belum ada rekaman Dual-AI Consensus"
            description="Aktifkan mode 'Dual-AI Consensus' pada tab AI Control & Mode lalu jalankan analisis untuk melihat perbandingan AI 1 vs AI 2 di sini."
          />
        ) : (
          <div className="space-y-3">
            {runs.map((run) => {
              const isExpired = Boolean(
                run.consensus.signal_valid_until &&
                  Date.now() > new Date(run.consensus.signal_valid_until).getTime()
              );
              const isPendingUser = run.consensus.approval_status === 'PENDING_USER' && !isExpired;
              const hasRealized = run.metrics.realized_pnl_usd != null;
              return (
                <div
                  key={run.id}
                  className="rounded-xl border border-[rgba(148,176,212,0.16)] bg-[#070D18] p-4 space-y-3"
                >
                  {/* Header Row */}
                  <div className="flex flex-wrap items-center justify-between gap-2 pb-2.5 border-b border-[rgba(148,176,212,0.1)]">
                    <div className="flex items-center gap-2 flex-wrap">
                      <StatusPill tone={consensusTone(run.consensus.status)}>
                        {run.consensus.status}
                      </StatusPill>
                      <StatusPill tone="neutral">{run.consensus.execution_status}</StatusPill>
                      <span className="font-mono-num text-[11px] font-bold text-[#EEF3F9]">
                        {run.symbol} ({run.timeframe})
                      </span>
                      <span className="font-mono-num text-[10px] text-[#64768E]">
                        ID: {run.correlation_id}
                      </span>
                    </div>

                    <div className="flex items-center gap-2 flex-wrap font-mono-num text-[11px]">
                      {hasRealized && (
                        <StatusPill tone={(run.metrics.realized_pnl_usd ?? 0) >= 0 ? 'positive' : 'negative'}>
                          MT5 P/L: {(run.metrics.realized_pnl_usd ?? 0) >= 0 ? '+' : '-'}$
                          {Math.abs(run.metrics.realized_pnl_usd ?? 0).toFixed(2)}
                        </StatusPill>
                      )}
                      <span className="text-[#92A4BC]">
                        {run.created_at.slice(0, 19).replace('T', ' ')} UTC
                      </span>
                    </div>
                  </div>

                  {/* Snapshot vs Execution Bar */}
                  <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] font-mono-num text-[#92A4BC]">
                    <span>
                      Snapshot Bid/Ask:{' '}
                      <strong className="text-[#EEF3F9]">
                        {run.snapshot_bid ?? '—'} / {run.snapshot_ask ?? '—'}
                      </strong>{' '}
                      (Spread {run.snapshot_spread_points ?? '—'} pts)
                    </span>
                    <span>
                      Exec Price:{' '}
                      <strong className="text-[#F0C985]">
                        {run.consensus.execution_price ?? '—'}
                      </strong>{' '}
                      • Mode: <strong className="text-[#EEF3F9]">{run.execution_mode}</strong>
                    </span>
                  </div>

                  {/* Side-by-Side AI 1 vs AI 2 */}
                  <div className="grid grid-cols-1 lg:grid-cols-2 gap-3 text-xs">
                    {/* Left: AI 1 Primary Market Analyst */}
                    <div className="rounded-xl border border-[#1ED3D4]/25 bg-[#0F192B] p-3.5 space-y-2">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-display text-xs font-extrabold text-[#1ED3D4]">
                          AI 1 • {run.ai1.provider_slug.toUpperCase()} / {run.ai1.model_id}
                        </span>
                        <StatusPill
                          tone={
                            run.ai1.direction === 'BUY'
                              ? 'positive'
                              : run.ai1.direction === 'SELL'
                                ? 'negative'
                                : 'neutral'
                          }
                        >
                          {run.ai1.direction} • {run.ai1.confidence.toFixed(0)}%
                        </StatusPill>
                      </div>

                      <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 font-mono-num text-[11px]">
                        <div>
                          <span className="text-[10px] text-[#64768E] block">Order</span>
                          <span className="font-semibold text-[#EEF3F9]">{run.ai1.order_type}</span>
                        </div>
                        <div>
                          <span className="text-[10px] text-[#64768E] block">Entry</span>
                          <span className="font-semibold text-[#F0C985]">{run.ai1.entry_price ?? '—'}</span>
                        </div>
                        <div>
                          <span className="text-[10px] text-[#64768E] block">SL</span>
                          <span className="font-semibold text-[#F0525A]">{run.ai1.stop_loss ?? '—'}</span>
                        </div>
                        <div>
                          <span className="text-[10px] text-[#64768E] block">TP1 / R:R</span>
                          <span className="font-semibold text-[#16C784]">
                            {run.ai1.take_profit_1 ?? '—'}
                            {run.ai1.risk_reward ? ` (${run.ai1.risk_reward.toFixed(1)}R)` : ''}
                          </span>
                        </div>
                      </div>

                      {(run.ai1.take_profit_2 || run.ai1.take_profit_3) && (
                        <p className="font-mono-num text-[10px] text-[#16C784]">
                          Multi-TP: TP2 {run.ai1.take_profit_2 ?? '—'} • TP3 {run.ai1.take_profit_3 ?? '—'}
                        </p>
                      )}

                      <p className="text-[11px] text-[#EEF3F9] leading-relaxed">
                        {run.ai1.reason || (run.ai1.error_code ? `Error: ${run.ai1.error_code}` : '—')}
                      </p>
                      {run.ai1.invalidation && (
                        <p className="text-[10px] text-[#F0525A]">
                          <strong>Invalidasi:</strong> {run.ai1.invalidation}
                        </p>
                      )}
                      <p className="font-mono-num text-[10px] text-[#64768E]">
                        Status: {run.ai1.status} • {run.ai1.latency_ms} ms • {run.ai1.total_tokens.toLocaleString()} tok
                      </p>
                    </div>

                    {/* Right: AI 2 Independent Blind + Critique Validator */}
                    <div className="rounded-xl border border-[#D8B268]/25 bg-[#0F192B] p-3.5 space-y-2">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-display text-xs font-extrabold text-[#F0C985]">
                          AI 2 • {run.ai2.provider_slug.toUpperCase()} / {run.ai2.model_id}
                        </span>
                        <StatusPill
                          tone={
                            run.ai2.verdict === 'APPROVE'
                              ? 'positive'
                              : run.ai2.verdict === 'WAIT'
                                ? 'teal'
                                : 'warning'
                          }
                        >
                          {run.ai2.verdict} • {run.ai2.confidence.toFixed(0)}%
                        </StatusPill>
                      </div>

                      <div className="grid grid-cols-3 gap-2 font-mono-num text-[11px]">
                        <div>
                          <span className="text-[10px] text-[#64768E] block">Blind Bias</span>
                          <span className="font-semibold text-[#EEF3F9]">{run.ai2.blind_bias || '—'}</span>
                        </div>
                        <div>
                          <span className="text-[10px] text-[#64768E] block">Tradable</span>
                          <span className="font-semibold text-[#EEF3F9]">
                            {run.ai2.blind_tradable == null ? '—' : run.ai2.blind_tradable ? 'YA' : 'TIDAK'}
                          </span>
                        </div>
                        <div>
                          <span className="text-[10px] text-[#64768E] block">Arah Sepakat</span>
                          <span
                            className={`font-semibold ${
                              run.ai2.direction_agreed ? 'text-[#16C784]' : 'text-[#F0B949]'
                            }`}
                          >
                            {run.ai2.direction_agreed ? 'YA' : 'TIDAK'}
                          </span>
                        </div>
                      </div>

                      {run.ai2.blind_summary && (
                        <p className="text-[11px] text-[#92A4BC] leading-relaxed">
                          <strong className="text-[#1ED3D4]">Blind Read:</strong> {run.ai2.blind_summary}
                        </p>
                      )}
                      {run.ai2.critique && (
                        <p className="text-[11px] text-[#EEF3F9] leading-relaxed">
                          <strong className="text-[#F0C985]">Kritik AI 2:</strong> {run.ai2.critique}
                        </p>
                      )}
                      {run.ai2.differences.length > 0 && (
                        <ul className="list-disc pl-4 space-y-0.5 text-[10px] text-[#F0B949]">
                          {run.ai2.differences.slice(0, 4).map((diff, idx) => (
                            <li key={idx}>{diff}</li>
                          ))}
                        </ul>
                      )}
                      <p className="font-mono-num text-[10px] text-[#64768E]">
                        Status: {run.ai2.status} ({run.ai2.stage2_called ? 'Blind+Critique' : 'Blind Only'}) •{' '}
                        {run.ai2.latency_ms} ms • {run.ai2.total_tokens.toLocaleString()} tok
                      </p>
                    </div>
                  </div>

                  {/* Consensus Footer & Optional Manual Approval Controls */}
                  <div className="flex flex-wrap items-center justify-between gap-2 pt-1 text-[11px]">
                    <p className="text-[#92A4BC]">
                      <strong className="text-[#EEF3F9]">Consensus:</strong> {run.consensus.reason}
                    </p>
                    {isPendingUser && (
                      <div className="flex items-center gap-2">
                        <Button
                          variant="danger"
                          size="xs"
                          disabled={busy}
                          icon={<XCircle className="h-3 w-3" />}
                          onClick={() => onRejectRun(run.id)}
                        >
                          Tolak
                        </Button>
                        <Button
                          variant="gold"
                          size="xs"
                          loading={busy}
                          icon={<CheckCircle2 className="h-3 w-3" />}
                          onClick={() => onApproveRun(run.id)}
                        >
                          Approve &amp; Eksekusi
                        </Button>
                      </div>
                    )}
                  </div>

                  {run.consensus.risk_rejections.length > 0 && (
                    <div className="flex items-center gap-1.5 text-[11px] text-[#F0525A]">
                      <ShieldAlert className="h-3.5 w-3.5 shrink-0" />
                      <span>Risk Engine: {run.consensus.risk_rejections.join('; ')}</span>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </SurfaceCard>
    </div>
  );
};
