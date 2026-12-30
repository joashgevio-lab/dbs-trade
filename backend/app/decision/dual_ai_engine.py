"""DBS TRADE v2.1.0 — Dual-AI Institutional Trading Intelligence & Blind-First Consensus Engine.

Architecture:
1. Single Consistent Market Snapshot (M1-H4 closed candles + live Bid/Ask/Spread + SMC/ICT/CISD/FVG/EMA20-50).
2. Parallel Stage 1 (`asyncio.gather`):
   - AI 1 (Primary Market Analyst): searches for optimal setup (BUY/SELL/NO_TRADE, TP1/2/3, SL, R:R, TTL).
   - AI 2 Stage 1 (Independent Blind Validator): evaluates the EXACT SAME snapshot with ZERO exposure to AI 1.
3. Short-Circuit Guard: skips Stage 2 if AI 1 says NO_TRADE / low-confidence OR AI 2 blind detects DANGEROUS / opposite bias.
4. Stage 2 (Adversarial Cross-Critique): AI 2 critiques AI 1's proposal against its own blind reading -> APPROVE/REJECT/WAIT/CONFLICT.
5. Deterministic Consensus Engine (Pure Python, Fail-Closed):
   - AI 1 BUY + AI 2 APPROVE BUY (both >= min_confidence, valid geometry, non-expired) -> CONSENSUS_BUY
   - AI 1 SELL + AI 2 APPROVE SELL (both >= min_confidence, valid geometry, non-expired) -> CONSENSUS_SELL
   - Any timeout, error, schema failure, conflict, reject, wait, or low confidence -> NO TRADE / HOLD_ERROR.
6. Price Drift & Expiry Guard + Independent Risk Engine + Single Active Trade Cycle Lock -> MT5 Command Queue.
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.adapters.providers import build_adapter
from app.ai.optimizer.service import (
    ai_optimizer,
    estimate_token_count,
    estimate_usage_cost_usd,
)
from app.ai.prompts.dual_ai_templates import (
    DUAL_AI_PROMPT_VERSION,
    build_ai1_analyst_prompt,
    build_ai2_blind_prompt,
    build_ai2_critique_prompt,
)
from app.ai.providers.base import AIProviderAdapter, NormalizedAICallResult
from app.ai.schemas import (
    DualAI1DirectionEnum,
    DualAI1Proposal,
    DualAI2BlindBiasEnum,
    DualAI2BlindRead,
    DualAI2CritiqueVerdict,
    DualAI2VerdictEnum,
)
from app.audit.service import create_notification, record_audit
from app.core.rate_limit import ai_analysis_lock
from app.core.security import SecretCipher
from app.core.url_safety import async_validate_custom_ai_base_url
from app.decision.market_context import build_full_ai_market_context
from app.decision.pipeline import _build_risk_summary_dict, _load_active_strategy_context
from app.lot.calculator import BrokerSymbolSpec
from app.market_data.validator import Candle, filter_closed_candles
from app.models.entities import (
    AccountSnapshot,
    AIActiveConfig,
    AIAnalysis,
    AICredential,
    AIProvider,
    AIUsage,
    BrokerAccount,
    DualAIConsensusRun,
    LotSetting,
    MT5Connection,
    Position,
    RiskAssessment,
    RiskSetting,
    TradeCommand,
    TradeCycle,
)
from app.risk.engine import RiskDecision, RiskInputContext, RiskOperatingMode, risk_engine
from app.risk.metrics import compute_account_risk_metrics, is_ea_online_and_fresh
from app.strategies.builder.engine import evaluate_strategy_setup
from app.strategies.modes import ModeConfig
from app.trade_cycle.manager import CycleState, trade_cycle_manager


@dataclass(frozen=True)
class ConsensusEvaluation:
    status: str  # CONSENSUS_BUY | CONSENSUS_SELL | NO_TRADE | WAIT | REJECTED | CONFLICT | HOLD_ERROR | EXPIRED
    direction: str  # BUY | SELL | NONE
    reason: str


@dataclass
class RoleProviderBundle:
    adapter: AIProviderAdapter | None
    provider_id: str | None
    provider_slug: str
    model_id: str
    credential_id: str | None
    error_code: str | None = None
    error_message: str = ""


@dataclass
class DualAIDispatchResult:
    status: str  # QUEUED_MT5 | RISK_REJECTED | BLOCKED_LOCK | BLOCKED_OPEN_POSITION | EXPIRED | PRICE_DRIFT_CANCELLED | INVALID_CONSENSUS
    reason: str
    cycle: TradeCycle | None = None
    command: TradeCommand | None = None
    risk_decision: RiskDecision | None = None
    drift_points: float | None = None


@dataclass
class DualAIPipelineOutcome:
    status: str
    correlation_id: str
    run: DualAIConsensusRun | None = None
    cycle: TradeCycle | None = None
    command: TradeCommand | None = None
    risk_decision: RiskDecision | None = None
    reason: str = ""


def _to_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def evaluate_dual_ai_consensus(
    *,
    symbol: str,
    ai1_status: str,
    ai1: DualAI1Proposal | None,
    ai2_status: str,
    ai2_blind: DualAI2BlindRead | None,
    ai2_critique: DualAI2CritiqueVerdict | None,
    min_confidence: float,
    signal_valid_until: datetime | None,
    now_utc: datetime,
) -> ConsensusEvaluation:
    """Pure deterministic fail-closed Dual-AI Consensus Engine truth table."""
    # 1. Fail-closed on AI 1 error/timeout/invalid JSON
    if ai1_status != "OK" or ai1 is None:
        return ConsensusEvaluation(
            status="HOLD_ERROR",
            direction="NONE",
            reason=f"AI 1 (Primary Analyst) gagal atau timeout (status={ai1_status}). Fail-closed HOLD.",
        )

    if ai1.symbol.upper() != symbol.upper():
        return ConsensusEvaluation(
            status="HOLD_ERROR",
            direction="NONE",
            reason=f"Simbol AI 1 ({ai1.symbol}) tidak cocok dengan simbol akun ({symbol}). Fail-closed HOLD.",
        )

    # 2. AI 1 found no valid trade opportunity
    if ai1.direction == DualAI1DirectionEnum.NO_TRADE:
        return ConsensusEvaluation(
            status="NO_TRADE",
            direction="NONE",
            reason=ai1.technical_reason or "AI 1 menilai kondisi market belum memiliki setup berkualitas (NO_TRADE).",
        )

    # 3. AI 1 confidence threshold check (never diluted by AI 2)
    if min_confidence > 0.0 and ai1.confidence < min_confidence:
        return ConsensusEvaluation(
            status="NO_TRADE",
            direction="NONE",
            reason=f"Confidence AI 1 ({ai1.confidence:.1f}%) di bawah batas minimum ({min_confidence:.1f}%).",
        )

    # 4. Fail-closed on AI 2 error/timeout/invalid JSON
    if ai2_status not in ("OK", "SHORT_CIRCUITED") or ai2_blind is None:
        return ConsensusEvaluation(
            status="HOLD_ERROR",
            direction="NONE",
            reason=f"AI 2 (Independent Validator) gagal atau timeout (status={ai2_status}). Fail-closed HOLD (bukan persetujuan).",
        )

    if ai2_blind.symbol.upper() != symbol.upper():
        return ConsensusEvaluation(
            status="HOLD_ERROR",
            direction="NONE",
            reason=f"Simbol AI 2 ({ai2_blind.symbol}) tidak cocok dengan simbol akun ({symbol}). Fail-closed HOLD.",
        )

    # 5. Blind independent safety & conflict checks (AI-006: enforce recommended_stance & blind confidence)
    if ai2_blind.independent_bias == DualAI2BlindBiasEnum.DANGEROUS or not ai2_blind.tradable:
        return ConsensusEvaluation(
            status="REJECTED",
            direction="NONE",
            reason=(
                f"AI 2 Blind Analysis menandai market berbahaya/tidak layak trading "
                f"(bias={ai2_blind.independent_bias.value}, tradable={ai2_blind.tradable}): "
                f"{ai2_blind.trap_or_reversal_risk or ai2_blind.structure_summary}"
            )[:600],
        )

    stance = (ai2_blind.recommended_stance or "").upper()
    if stance == "AVOID_MARKET":
        return ConsensusEvaluation(
            status="REJECTED",
            direction="NONE",
            reason=f"AI 2 Blind Analysis merekomendasikan AVOID_MARKET: {ai2_blind.trap_or_reversal_risk or ai2_blind.structure_summary}"[:600],
        )
    if stance == "WAIT":
        return ConsensusEvaluation(
            status="WAIT",
            direction="NONE",
            reason=f"AI 2 Blind Analysis merekomendasikan WAIT: {ai2_blind.structure_summary}"[:600],
        )
    if (
        (ai1.direction == DualAI1DirectionEnum.BUY and stance == "LOOK_FOR_SELL")
        or (ai1.direction == DualAI1DirectionEnum.SELL and stance == "LOOK_FOR_BUY")
    ):
        return ConsensusEvaluation(
            status="CONFLICT",
            direction="NONE",
            reason=f"CONFLICT stance independen: AI 1 mengusulkan {ai1.direction.value}, namun AI 2 Blind merekomendasikan {stance}.",
        )
    if min_confidence > 0.0 and ai2_blind.confidence < min_confidence:
        return ConsensusEvaluation(
            status="WAIT",
            direction="NONE",
            reason=(
                f"Confidence AI 2 Blind Analysis ({ai2_blind.confidence:.1f}%) "
                f"di bawah batas minimum ({min_confidence:.1f}%)."
            ),
        )

    if (
        (ai1.direction == DualAI1DirectionEnum.BUY and ai2_blind.independent_bias == DualAI2BlindBiasEnum.BEARISH)
        or (ai1.direction == DualAI1DirectionEnum.SELL and ai2_blind.independent_bias == DualAI2BlindBiasEnum.BULLISH)
    ):
        return ConsensusEvaluation(
            status="CONFLICT",
            direction="NONE",
            reason=(
                f"CONFLICT arah independen: AI 1 mengusulkan {ai1.direction.value}, "
                f"namun AI 2 Blind Analysis membaca struktur {ai2_blind.independent_bias.value}."
            ),
        )

    # 6. Stage 2 Critique required for any actionable consensus
    if ai2_critique is None:
        return ConsensusEvaluation(
            status="HOLD_ERROR",
            direction="NONE",
            reason="AI 2 Stage 2 Critique tidak tersedia/gagal. Fail-closed HOLD.",
        )

    if ai2_critique.verdict == DualAI2VerdictEnum.CONFLICT or not ai2_critique.direction_agreed:
        return ConsensusEvaluation(
            status="CONFLICT",
            direction="NONE",
            reason=ai2_critique.critique or "AI 2 menemukan konflik arah/struktur terhadap proposal AI 1.",
        )

    if ai2_critique.verdict == DualAI2VerdictEnum.REJECT or not ai2_critique.entry_sl_tp_valid:
        return ConsensusEvaluation(
            status="REJECTED",
            direction="NONE",
            reason=ai2_critique.critique or "AI 2 menolak kelayakan entry/SL/TP proposal AI 1.",
        )

    if ai2_critique.verdict == DualAI2VerdictEnum.WAIT:
        return ConsensusEvaluation(
            status="WAIT",
            direction="NONE",
            reason=ai2_critique.critique or "AI 2 meminta sistem menunggu konfirmasi struktur lebih lanjut (WAIT).",
        )

    # 7. AI 2 APPROVE — verify independent confidence threshold & signal expiry & geometry
    if min_confidence > 0.0 and ai2_critique.confidence < min_confidence:
        return ConsensusEvaluation(
            status="WAIT",
            direction="NONE",
            reason=(
                f"AI 2 menyetujui arah namun confidence validator ({ai2_critique.confidence:.1f}%) "
                f"di bawah minimum ({min_confidence:.1f}%)."
            ),
        )

    valid_until = _to_utc(signal_valid_until)
    if valid_until is not None and now_utc > valid_until:
        return ConsensusEvaluation(
            status="EXPIRED",
            direction="NONE",
            reason="Masa berlaku sinyal telah kedaluwarsa sebelum consensus selesai.",
        )

    if ai1.entry_price is None or ai1.stop_loss is None or ai1.take_profit_1 is None:
        return ConsensusEvaluation(
            status="HOLD_ERROR",
            direction="NONE",
            reason="Harga entry/SL/TP1 tidak lengkap pada proposal AI 1.",
        )

    if ai1.direction == DualAI1DirectionEnum.BUY:
        if not (ai1.stop_loss < ai1.entry_price < ai1.take_profit_1):
            return ConsensusEvaluation(
                status="HOLD_ERROR",
                direction="NONE",
                reason="Geometri BUY invalid (SL < Entry < TP1 tidak terpenuhi).",
            )
        return ConsensusEvaluation(
            status="CONSENSUS_BUY",
            direction="BUY",
            reason=(
                f"CONSENSUS BUY tercapai: AI 1 ({ai1.confidence:.0f}%) & AI 2 APPROVE ({ai2_critique.confidence:.0f}%) "
                f"sepakat pada {ai1.order_type} @ {ai1.entry_price} (SL {ai1.stop_loss}, TP1 {ai1.take_profit_1})."
            ),
        )

    if not (ai1.take_profit_1 < ai1.entry_price < ai1.stop_loss):
        return ConsensusEvaluation(
            status="HOLD_ERROR",
            direction="NONE",
            reason="Geometri SELL invalid (TP1 < Entry < SL tidak terpenuhi).",
        )
    return ConsensusEvaluation(
        status="CONSENSUS_SELL",
        direction="SELL",
        reason=(
            f"CONSENSUS SELL tercapai: AI 1 ({ai1.confidence:.0f}%) & AI 2 APPROVE ({ai2_critique.confidence:.0f}%) "
            f"sepakat pada {ai1.order_type} @ {ai1.entry_price} (SL {ai1.stop_loss}, TP1 {ai1.take_profit_1})."
        ),
    )


def check_price_drift(
    *,
    direction: str,
    order_type: str,
    reference_entry: float | None,
    snapshot_bid: float | None,
    snapshot_ask: float | None,
    live_bid: float | None,
    live_ask: float | None,
    stop_loss: float | None,
    take_profit_1: float | None,
    max_drift_points: float,
    point_size: float,
) -> tuple[bool, float, str]:
    """Verify live MT5 price has not drifted too far from snapshot / invalidated SL-TP geometry."""
    safe_point = point_size if point_size and point_size > 0 else 0.01
    is_buy = direction.upper() == "BUY"
    live_quote = live_ask if is_buy else live_bid
    snap_quote = snapshot_ask if is_buy else snapshot_bid
    if live_quote is None or live_quote <= 0:
        return False, 0.0, ""

    # Compare live quote vs snapshot quote (or entry for market orders)
    ref_price = snap_quote if (snap_quote and snap_quote > 0) else reference_entry
    drift_pts = 0.0
    if ref_price and ref_price > 0:
        drift_pts = round(abs(live_quote - ref_price) / safe_point, 2)
        if drift_pts > max_drift_points:
            return (
                True,
                drift_pts,
                (
                    f"Harga market bergerak terlalu jauh ({drift_pts:.1f} pts > batas {max_drift_points:.1f} pts; "
                    f"snapshot={ref_price}, live={live_quote}). Sinyal lama dibatalkan."
                ),
            )

    # For direct market orders, also verify live quote still sits strictly between SL and TP1
    if order_type in ("BUY_NOW", "SELL_NOW") and stop_loss and take_profit_1:
        if is_buy and not (stop_loss < live_quote < take_profit_1):
            return (
                True,
                drift_pts,
                f"Live Ask ({live_quote}) sudah keluar dari rentang SL ({stop_loss}) - TP1 ({take_profit_1}).",
            )
        if (not is_buy) and not (take_profit_1 < live_quote < stop_loss):
            return (
                True,
                drift_pts,
                f"Live Bid ({live_quote}) sudah keluar dari rentang TP1 ({take_profit_1}) - SL ({stop_loss}).",
            )

    return False, drift_pts, ""


async def _resolve_role_provider(
    db: AsyncSession,
    *,
    user_id: str,
    credential_id: str | None,
    explicit_model_id: str | None,
    active_cfg: AIActiveConfig | None,
    adapter_override: AIProviderAdapter | None,
    fallback_slug_label: str,
) -> RoleProviderBundle:
    """Resolve an AI role (AI 1 or AI 2) to its decrypted BYOK provider adapter with strict ownership checks."""
    if adapter_override is not None:
        return RoleProviderBundle(
            adapter=adapter_override,
            provider_id=None,
            provider_slug=fallback_slug_label,
            model_id=explicit_model_id or f"{fallback_slug_label}-model",
            credential_id=credential_id,
        )

    chosen_cred_id = credential_id or (active_cfg.credential_id if active_cfg else None)
    if not chosen_cred_id:
        return RoleProviderBundle(
            adapter=None,
            provider_id=None,
            provider_slug="none",
            model_id="none",
            credential_id=None,
            error_code="NOT_CONFIGURED",
            error_message="Provider/API key BYOK belum dikonfigurasi.",
        )

    cred = await db.get(AICredential, chosen_cred_id)
    if cred is None or cred.user_id != user_id:
        return RoleProviderBundle(
            adapter=None,
            provider_id=None,
            provider_slug="none",
            model_id="none",
            credential_id=None,
            error_code="INVALID_CREDENTIAL",
            error_message="Credential AI tidak ditemukan atau bukan milik akun ini.",
        )

    prov = await db.get(AIProvider, cred.provider_id)
    provider_slug = prov.slug if prov else "custom"
    if provider_slug == "custom":
        try:
            validated_url = await async_validate_custom_ai_base_url(
                cred.custom_base_url, provider_slug="custom", resolve_dns=True
            )
            base_url = validated_url or ""
        except Exception as exc:
            return RoleProviderBundle(
                adapter=None,
                provider_id=prov.id if prov else None,
                provider_slug=provider_slug,
                model_id="none",
                credential_id=cred.id,
                error_code="SSRF_BLOCKED",
                error_message=f"URL provider kustom ditolak validasi keamanan: {exc}",
            )
    else:
        base_url = prov.base_url_default if prov else ""

    model_id = (explicit_model_id or "").strip()
    if not model_id and active_cfg and active_cfg.credential_id == cred.id and active_cfg.model_id:
        model_id = active_cfg.model_id.strip()
    if not model_id:
        # Fail-closed instead of guessing alphabetically (avoids selecting dall-e/whisper/o1-pro — AI-005)
        return RoleProviderBundle(
            adapter=None,
            provider_id=prov.id if prov else None,
            provider_slug=provider_slug,
            model_id="none",
            credential_id=cred.id,
            error_code="MODEL_NOT_SELECTED",
            error_message=f"Model untuk provider {provider_slug} belum dipilih secara eksplisit.",
        )

    try:
        api_key = SecretCipher().decrypt(cred.encrypted_api_key)
        adapter = build_adapter(provider_slug, api_key=api_key, base_url=base_url)
    except Exception as exc:
        return RoleProviderBundle(
            adapter=None,
            provider_id=prov.id if prov else None,
            provider_slug=provider_slug,
            model_id=model_id,
            credential_id=cred.id,
            error_code="DECRYPT_ERROR",
            error_message=f"Gagal menginisialisasi adapter/API key: {exc}",
        )

    return RoleProviderBundle(
        adapter=adapter,
        provider_id=prov.id if prov else None,
        provider_slug=provider_slug,
        model_id=model_id,
        credential_id=cred.id,
    )


async def _estimate_model_cost(
    db: AsyncSession,
    *,
    provider_id: str | None,
    model_id: str,
    call_result: NormalizedAICallResult,
) -> float:
    return await estimate_usage_cost_usd(
        db,
        provider_id=provider_id,
        model_id=model_id,
        prompt_tokens=call_result.prompt_tokens,
        completion_tokens=call_result.completion_tokens,
        reported_cost_usd=float(call_result.estimated_cost_usd or 0.0),
    )


async def _invoke_json_with_retry(
    bundle: RoleProviderBundle,
    *,
    system_prompt: str,
    user_payload_json: str,
    timeout_sec: int,
    max_retries: int,
    max_output_tokens: int = 3072,
) -> tuple[NormalizedAICallResult | None, str | None]:
    """Execute provider JSON call with explicit asyncio timeout, accurate retry codes & cumulative token accounting (AI-012)."""
    if bundle.adapter is None:
        return None, bundle.error_code or "NOT_CONFIGURED"

    attempts = max(1, 1 + max_retries)
    last_result: NormalizedAICallResult | None = None
    last_error: str | None = None
    acc_prompt = 0
    acc_completion = 0
    acc_total = 0
    acc_latency = 0

    for attempt in range(attempts):
        t0 = time.monotonic()
        try:
            res = await asyncio.wait_for(
                bundle.adapter.evaluate_setup(
                    model_id=bundle.model_id,
                    system_prompt=system_prompt,
                    user_payload_json=user_payload_json,
                    max_output_tokens=max_output_tokens,
                    timeout_seconds=timeout_sec,
                ),
                timeout=float(timeout_sec) + 2.0,
            )
            acc_prompt += res.prompt_tokens
            acc_completion += res.completion_tokens
            acc_total += res.total_tokens
            acc_latency += res.latency_ms
            last_result = NormalizedAICallResult(
                ok=res.ok,
                provider_slug=res.provider_slug,
                model_id=res.model_id,
                raw_text=res.raw_text,
                parsed_json=res.parsed_json,
                prompt_tokens=acc_prompt,
                completion_tokens=acc_completion,
                total_tokens=acc_total,
                estimated_cost_usd=res.estimated_cost_usd,
                latency_ms=acc_latency,
                error_code=res.error_code,
                error_message=res.error_message,
            )
            if res.ok and res.parsed_json is not None:
                return last_result, None
            last_error = res.error_code or "PROVIDER_ERROR"
            # Retry only on actual transient error codes emitted by adapters (AI-012)
            if last_error not in (
                "TIMEOUT",
                "RATE_LIMITED",
                "MALFORMED_JSON",
                "PROVIDER_ERROR",
                "HTTP_500",
                "HTTP_502",
                "HTTP_503",
                "HTTP_504",
            ):
                break
        except TimeoutError:
            elapsed = int((time.monotonic() - t0) * 1000)
            acc_latency += elapsed
            last_result = NormalizedAICallResult(
                ok=False,
                provider_slug=bundle.provider_slug,
                model_id=bundle.model_id,
                prompt_tokens=acc_prompt,
                completion_tokens=acc_completion,
                total_tokens=acc_total,
                latency_ms=acc_latency,
                error_code="TIMEOUT",
                error_message=f"Provider call exceeded {timeout_sec}s timeout",
            )
            last_error = "TIMEOUT"
        except Exception as exc:
            elapsed = int((time.monotonic() - t0) * 1000)
            acc_latency += elapsed
            last_result = NormalizedAICallResult(
                ok=False,
                provider_slug=bundle.provider_slug,
                model_id=bundle.model_id,
                prompt_tokens=acc_prompt,
                completion_tokens=acc_completion,
                total_tokens=acc_total,
                latency_ms=acc_latency,
                error_code="PROVIDER_EXCEPTION",
                error_message=str(exc)[:300],
            )
            last_error = "PROVIDER_EXCEPTION"
        if attempt + 1 < attempts:
            await asyncio.sleep(0.25)

    return last_result, last_error


async def dispatch_dual_ai_run_to_mt5(
    db: AsyncSession,
    *,
    run: DualAIConsensusRun,
    account: BrokerAccount,
    mt5_conn: MT5Connection | None,
    latest_snapshot: AccountSnapshot | None,
    risk_setting: RiskSetting | None,
    lot_setting: LotSetting | None,
    mode_config: ModeConfig,
    latest_candle_utc: datetime,
    actor_type: str = "SYSTEM",
    approved_by_user_id: str | None = None,
    daily_loss_pct: float = 0.0,
    weekly_loss_pct: float = 0.0,
    drawdown_pct: float = 0.0,
    consecutive_losses: int = 0,
    now_utc: datetime | None = None,
) -> DualAIDispatchResult:
    """Shared fail-closed MT5 dispatch path for BOTH Automatic Dual-AI & Manual User Approval.

    Enforces:
    1. Valid CONSENSUS_BUY / CONSENSUS_SELL verdict.
    2. Signal TTL expiry check.
    3. Fresh MT5 Bid/Ask price drift guard.
    4. Single Active Trade Cycle Lock & zero open MT5 position check.
    5. Independent Backend Risk Engine & Lot Calculator (final authority — AI never overrides).
    6. Idempotent MT5 TradeCommand creation & AuditLog + Notification.
    """
    now = now_utc or datetime.now(UTC)

    if run.consensus_status not in ("CONSENSUS_BUY", "CONSENSUS_SELL") or run.consensus_direction not in ("BUY", "SELL"):
        return DualAIDispatchResult(
            status="INVALID_CONSENSUS",
            reason=f"Run tidak berada dalam status CONSENSUS_BUY/CONSENSUS_SELL (status={run.consensus_status}).",
        )

    # 1. Expiry guard
    valid_until = _to_utc(run.signal_valid_until)
    if valid_until is not None and now > valid_until:
        run.consensus_status = "EXPIRED"
        run.approval_status = "EXPIRED"
        run.execution_status = "EXPIRED"
        run.consensus_reason = "Sinyal Dual-AI telah melewati masa berlaku (EXPIRED). Lakukan analisa ulang."
        return DualAIDispatchResult(status="EXPIRED", reason=run.consensus_reason)

    # 2. Fresh snapshot & Price Drift guard (always prefer freshest MT5 snapshot from DB if newer)
    snap_res = await db.execute(
        select(AccountSnapshot)
        .where(AccountSnapshot.broker_account_id == account.id)
        .order_by(AccountSnapshot.created_at.desc())
        .limit(1)
    )
    db_latest_snap = snap_res.scalar_one_or_none()
    if latest_snapshot is None:
        latest_snapshot = db_latest_snap
    elif db_latest_snap is not None and db_latest_snap.id != latest_snapshot.id:
        db_ts = _to_utc(db_latest_snap.created_at)
        arg_ts = _to_utc(latest_snapshot.created_at)
        if db_ts is not None and (arg_ts is None or db_ts >= arg_ts):
            latest_snapshot = db_latest_snap

    broker_spec = BrokerSymbolSpec.from_dict(account.symbol_specs_json)
    order_type = run.ai1_order_type or ("BUY_LIMIT" if run.consensus_direction == "BUY" else "SELL_LIMIT")
    allow_mkt = bool(
        account.market_execution_enabled
        and (account.environment.upper() != "LIVE" or account.live_market_execution_confirmed_at is not None)
    )
    # Fail-closed: NEVER silently mutate BUY_NOW/SELL_NOW into BUY_LIMIT/SELL_LIMIT when market exec is OFF (AI-004)
    if not allow_mkt and order_type in ("BUY_NOW", "SELL_NOW"):
        run.execution_status = "RISK_REJECTED"
        run.risk_status = "REJECTED"
        run.risk_rejections_json = [f"MARKET_EXECUTION_DISABLED:{order_type}"]
        return DualAIDispatchResult(
            status="RISK_REJECTED",
            reason=f"Direct Market Execution dinonaktifkan untuk order {order_type}.",
        )

    drifted, drift_pts, drift_reason = check_price_drift(
        direction=run.consensus_direction,
        order_type=order_type,
        reference_entry=run.ai1_entry_price,
        snapshot_bid=run.snapshot_bid,
        snapshot_ask=run.snapshot_ask,
        live_bid=latest_snapshot.current_bid if latest_snapshot else None,
        live_ask=latest_snapshot.current_ask if latest_snapshot else None,
        stop_loss=run.ai1_stop_loss,
        take_profit_1=run.ai1_take_profit_1,
        max_drift_points=float(getattr(account, "dual_ai_max_price_drift_points", 150.0)),
        point_size=broker_spec.point if broker_spec else 0.01,
    )
    if drifted:
        run.consensus_status = "PRICE_DRIFT_CANCELLED"
        run.approval_status = "EXPIRED"
        run.execution_status = "PRICE_DRIFT_CANCELLED"
        run.consensus_reason = drift_reason
        await record_audit(
            db,
            event_type="DUAL_AI_PRICE_DRIFT_CANCELLED",
            resource_type="dual_ai_run",
            actor_type=actor_type,
            user_id=account.user_id,
            broker_account_id=account.id,
            resource_id=run.id,
            severity="WARNING",
            details={
                "correlation_id": run.correlation_id,
                "drift_points": drift_pts,
                "max_drift_points": float(getattr(account, "dual_ai_max_price_drift_points", 150.0)),
                "reason": drift_reason,
            },
        )
        return DualAIDispatchResult(status="PRICE_DRIFT_CANCELLED", reason=drift_reason, drift_points=drift_pts)

    # 3. Single Active Trade Cycle Lock & Open Position Guard
    existing_lock = await trade_cycle_manager.get_active_cycle(db, account.id)
    if existing_lock is not None:
        run.execution_status = "BLOCKED_LOCK"
        return DualAIDispatchResult(
            status="BLOCKED_LOCK",
            cycle=existing_lock,
            reason=f"Single Active Trade Cycle Lock aktif (state={existing_lock.state}). Menunggu posisi selesai.",
        )

    open_pos_res = await db.execute(
        select(Position)
        .where(
            Position.broker_account_id == account.id,
            Position.status.in_(["OPEN", "PARTIAL", "CLOSING"]),
        )
        .limit(1)
    )
    open_pos = open_pos_res.scalar_one_or_none()
    if open_pos is not None:
        run.execution_status = "BLOCKED_OPEN_POSITION"
        return DualAIDispatchResult(
            status="BLOCKED_OPEN_POSITION",
            reason=f"Posisi MT5 aktif masih terbuka (ticket={open_pos.broker_position_ticket}).",
        )

    entry_price = float(run.ai1_entry_price or 0.0)
    stop_loss = float(run.ai1_stop_loss or 0.0)
    take_profit = float(run.ai1_take_profit_1 or 0.0)

    # For direct market execution, refresh entry reference to latest live MT5 quote when geometry holds
    if order_type in ("BUY_NOW", "SELL_NOW") and latest_snapshot is not None:
        live_q = latest_snapshot.current_ask if order_type == "BUY_NOW" else latest_snapshot.current_bid
        if live_q and live_q > 0:
            if order_type == "BUY_NOW" and stop_loss < live_q < take_profit:
                entry_price = live_q
            elif order_type == "SELL_NOW" and take_profit < live_q < stop_loss:
                entry_price = live_q

    active_strategy_id, _ = await _load_active_strategy_context(
        db, user_id=account.user_id, symbol=account.active_symbol
    )
    cycle = await trade_cycle_manager.acquire_lock(
        db,
        broker_account=account,
        setup_id=run.correlation_id,
        symbol=account.active_symbol,
        direction=run.consensus_direction,
        strategy_id=active_strategy_id,
        risk_mode_locked=risk_setting.risk_mode if risk_setting else RiskOperatingMode.PROTECTED.value,
        locked_params={
            "mode": "DUAL_AI_CONSENSUS",
            "dual_ai_run_id": run.id,
            "entry_price": entry_price,
            "stop_loss": stop_loss,
            "take_profit": take_profit,
            "order_type": order_type,
            "ai1_provider": f"{run.ai1_provider_slug}/{run.ai1_model_id}",
            "ai2_provider": f"{run.ai2_provider_slug}/{run.ai2_model_id}",
        },
    )
    if cycle is None:
        run.execution_status = "BLOCKED_LOCK"
        return DualAIDispatchResult(
            status="BLOCKED_LOCK",
            reason="Concurrent lock acquisition blocked by persistent Single Active Trade Cycle Lock.",
        )

    await trade_cycle_manager.transition(db, cycle, CycleState.AI_PENDING, reason="DUAL_AI_CONSENSUS_VALIDATING_RISK")

    # 4. Independent Backend Risk Engine (Final Authority!)
    spread = (
        latest_snapshot.current_spread_points
        if latest_snapshot and latest_snapshot.current_spread_points is not None
        else (run.snapshot_spread_points or 0.0)
    )
    # Manual user approval is explicitly authorized by user even if auto_trading_enabled is OFF,
    # while Automatic Dual-AI requires auto_trading_enabled=True.
    effective_auto_flag = True if actor_type == "USER" else account.auto_trading_enabled

    if daily_loss_pct == 0.0 and weekly_loss_pct == 0.0 and drawdown_pct == 0.0 and consecutive_losses == 0:
        rm = await compute_account_risk_metrics(
            db, broker_account_id=account.id, latest_snapshot=latest_snapshot, now_utc=now
        )
        daily_loss_pct = rm.daily_loss_pct
        weekly_loss_pct = rm.weekly_loss_pct
        drawdown_pct = rm.drawdown_pct
        consecutive_losses = rm.consecutive_losses

    risk_ctx = RiskInputContext(
        environment=account.environment,
        auto_trading_enabled=effective_auto_flag,
        live_trading_enabled=account.live_trading_enabled,
        live_risk_confirmed=account.live_risk_confirmed_at is not None,
        emergency_stop_active=account.emergency_stop_active,
        ea_online=is_ea_online_and_fresh(mt5_conn, now_utc=now),
        reconciliation_ok=bool(mt5_conn and mt5_conn.reconciliation_status == "OK"),
        order_type=order_type,
        direction=run.consensus_direction,
        entry_price=entry_price,
        stop_loss=stop_loss,
        take_profit=take_profit,
        current_bid=latest_snapshot.current_bid if latest_snapshot else None,
        current_ask=latest_snapshot.current_ask if latest_snapshot else None,
        current_spread_points=spread,
        latest_candle_utc=latest_candle_utc,
        market_data_max_age_seconds=mode_config.setup_expiry_minutes * 60,
        balance=latest_snapshot.balance if latest_snapshot else 0.0,
        equity=latest_snapshot.equity if latest_snapshot else 0.0,
        margin_used=latest_snapshot.margin if latest_snapshot else 0.0,
        free_margin=latest_snapshot.free_margin if latest_snapshot else 0.0,
        open_positions_count=latest_snapshot.open_positions_count if latest_snapshot else 0,
        pending_orders_count=latest_snapshot.pending_orders_count if latest_snapshot else 0,
        daily_loss_pct=daily_loss_pct,
        weekly_loss_pct=weekly_loss_pct,
        drawdown_pct=drawdown_pct,
        consecutive_losses=consecutive_losses,
        broker_spec=broker_spec,
        risk_configured_by_user=bool(risk_setting and risk_setting.configured_by_user),
        require_stop_loss=risk_setting.require_stop_loss if risk_setting else True,
        min_risk_reward=risk_setting.min_risk_reward if risk_setting else mode_config.min_risk_reward,
        max_risk_per_trade_pct=risk_setting.max_risk_per_trade_pct if risk_setting else None,
        max_daily_loss_pct=risk_setting.max_daily_loss_pct if risk_setting else None,
        max_weekly_loss_pct=risk_setting.max_weekly_loss_pct if risk_setting else None,
        max_drawdown_pct=risk_setting.max_drawdown_pct if risk_setting else None,
        max_consecutive_losses=risk_setting.max_consecutive_losses if risk_setting else None,
        max_spread_points=risk_setting.max_spread_points if risk_setting else mode_config.max_spread_points,
        max_margin_usage_pct=risk_setting.max_margin_usage_pct if risk_setting else None,
        min_margin_level_pct=risk_setting.min_margin_level_pct if risk_setting else None,
        allow_overnight=risk_setting.allow_overnight if risk_setting else mode_config.allow_overnight,
        allow_weekend=risk_setting.allow_weekend if risk_setting else mode_config.allow_weekend,
        lot_configured_by_user=bool(lot_setting and lot_setting.configured_by_user),
        lot_mode=lot_setting.lot_mode if lot_setting else "MANUAL",
        manual_lot_size=lot_setting.manual_lot_size if lot_setting else None,
        auto_lot_basis=lot_setting.auto_lot_basis if lot_setting else "EQUITY",
        auto_risk_percent=lot_setting.auto_risk_percent if lot_setting else None,
        allow_market_execution=account.market_execution_enabled,
        live_market_execution_confirmed=account.live_market_execution_confirmed_at is not None,
        max_market_slippage_points=account.max_market_slippage_points,
        risk_mode=risk_setting.risk_mode if risk_setting else RiskOperatingMode.PROTECTED.value,
        parameter_states=dict(risk_setting.parameter_states_json or {}) if risk_setting else {},
        off_acknowledged=bool(risk_setting and risk_setting.off_acknowledged),
        now_utc=now,
    )

    risk_dec = risk_engine.evaluate(risk_ctx)
    cycle.risk_mode_locked = risk_dec.risk_mode
    db.add(
        RiskAssessment(
            trade_cycle_id=cycle.id,
            setup_id=run.correlation_id,
            broker_account_id=account.id,
            approved=risk_dec.approved,
            lot_mode=risk_ctx.lot_mode,
            calculated_lot=risk_dec.lot_result.calculated_lot if risk_dec.lot_result else None,
            estimated_risk_amount=risk_dec.lot_result.estimated_risk_amount if risk_dec.lot_result else None,
            estimated_risk_percent=risk_dec.lot_result.estimated_risk_percent if risk_dec.lot_result else None,
            estimated_margin=risk_dec.lot_result.estimated_margin if risk_dec.lot_result else None,
            checks_passed_json=risk_dec.checks_passed,
            rejection_reasons_json=risk_dec.rejection_reasons,
            risk_mode=risk_dec.risk_mode,
            disabled_policies_json=risk_dec.disabled_policies,
            mandatory_checks_json=risk_dec.mandatory_checks,
            effective_config_json={
                "audit_label": risk_dec.audit_label,
                "display_notice": risk_dec.display_notice,
                "source": "DUAL_AI_CONSENSUS",
            },
        )
    )

    risk_passed = bool(risk_dec.approved and risk_dec.lot_result and risk_dec.lot_result.calculated_lot)
    risk_status_str = (
        ("RISK_MANAGEMENT_OFF" if risk_dec.risk_mode == RiskOperatingMode.OFF.value else "APPROVED")
        if risk_passed
        else "REJECTED"
    )
    run.trade_cycle_id = cycle.id
    run.risk_status = risk_status_str
    run.risk_rejections_json = list(risk_dec.rejection_reasons or [])

    if not risk_passed or not risk_dec.lot_result or not risk_dec.lot_result.calculated_lot:
        run.execution_status = "RISK_REJECTED"
        if actor_type == "USER":
            run.approval_status = "RISK_REJECTED"
        # Sync unified AIAnalysis record with final risk rejection (AI-016)
        an_res = await db.execute(select(AIAnalysis).where(AIAnalysis.correlation_id == run.correlation_id).limit(1))
        an_rec = an_res.scalar_one_or_none()
        if an_rec is not None:
            an_rec.trade_cycle_id = cycle.id
            an_rec.risk_status = "REJECTED"
        await trade_cycle_manager.transition(
            db,
            cycle,
            CycleState.REJECTED,
            reason=f"DUAL_AI_RISK_REJECTED: {', '.join(risk_dec.rejection_reasons[:3])}",
        )
        return DualAIDispatchResult(
            status="RISK_REJECTED",
            reason="; ".join(risk_dec.rejection_reasons) or "Ditolak oleh Independent Risk Engine.",
            cycle=cycle,
            risk_decision=risk_dec,
        )

    # 5. Approved -> Queue idempotent MT5 TradeCommand (tag actor so Manual Approval dispatches cleanly — BUG-002)
    await trade_cycle_manager.transition(db, cycle, CycleState.APPROVED, reason=f"DUAL_AI_APPROVED:{order_type}")
    if order_type in ("BUY_LIMIT", "SELL_LIMIT"):
        cmd = await trade_cycle_manager.create_idempotent_pending_limit_command(
            db,
            cycle=cycle,
            order_type=order_type,
            volume=risk_dec.lot_result.calculated_lot,
            entry_price=entry_price,
            stop_loss=stop_loss,
            take_profit=take_profit,
            expiry_minutes=mode_config.pending_order_expiry_minutes,
            authorized_by_actor=actor_type,
        )
    else:
        cmd = await trade_cycle_manager.create_idempotent_market_command(
            db,
            cycle=cycle,
            order_type=order_type,
            volume=risk_dec.lot_result.calculated_lot,
            entry_price=entry_price,
            stop_loss=stop_loss,
            take_profit=take_profit,
            deviation_points=int(account.max_market_slippage_points),
            authorized_by_actor=actor_type,
        )

    # Sync unified AIAnalysis record with active trade_cycle_id and risk_status (AI-016)
    an_res2 = await db.execute(select(AIAnalysis).where(AIAnalysis.correlation_id == run.correlation_id).limit(1))
    an_rec2 = an_res2.scalar_one_or_none()
    if an_rec2 is not None:
        an_rec2.trade_cycle_id = cycle.id
        an_rec2.risk_status = risk_status_str

    run.trade_command_id = cmd.command_id
    run.execution_price = cmd.entry_price
    run.execution_status = "QUEUED_MT5"
    if actor_type == "USER":
        run.approval_status = "USER_APPROVED"
        run.approved_by_user_id = approved_by_user_id
        run.approved_at = now
    else:
        run.approval_status = "AUTO_DISPATCHED"

    await record_audit(
        db,
        event_type="DUAL_AI_COMMAND_QUEUED",
        resource_type="trade_command",
        actor_type=actor_type,
        user_id=approved_by_user_id or account.user_id,
        broker_account_id=account.id,
        resource_id=cmd.command_id,
        details={
            "correlation_id": run.correlation_id,
            "dual_ai_run_id": run.id,
            "action": cmd.action,
            "order_type": order_type,
            "volume": cmd.volume,
            "entry": cmd.entry_price,
            "sl": cmd.stop_loss,
            "tp": cmd.take_profit,
            "ai1": f"{run.ai1_provider_slug}/{run.ai1_model_id}",
            "ai2": f"{run.ai2_provider_slug}/{run.ai2_model_id}",
        },
    )
    await create_notification(
        db,
        user_id=account.user_id,
        broker_account_id=account.id,
        category="DUAL_AI",
        severity="INFO",
        title=f"Dual-AI {run.consensus_status}: {order_type} Dikirim ke MT5",
        message=(
            f"AI 1 ({run.ai1_model_id}) & AI 2 ({run.ai2_model_id}) sepakat {order_type} {account.active_symbol} "
            f"@ {cmd.entry_price} (SL {cmd.stop_loss}, TP {cmd.take_profit}, Lot {cmd.volume})."
        ),
        metadata={"correlation_id": run.correlation_id, "command_id": cmd.command_id, "run_id": run.id},
    )
    return DualAIDispatchResult(
        status="QUEUED_MT5",
        reason=f"{cmd.action} ({order_type}) dikirim ke antrean MT5 EA setelah Dual-AI Consensus & Risk Engine lulus.",
        cycle=cycle,
        command=cmd,
        risk_decision=risk_dec,
    )


async def run_dual_ai_pipeline(
    db: AsyncSession,
    *,
    account: BrokerAccount,
    mt5_conn: MT5Connection | None,
    latest_snapshot: AccountSnapshot | None,
    risk_setting: RiskSetting | None,
    lot_setting: LotSetting | None,
    mode_config: ModeConfig,
    candles_by_tf: dict[str, list[Candle]],
    trigger_reason: str = "MANUAL_USER_ANALYSIS",
    daily_loss_pct: float = 0.0,
    weekly_loss_pct: float = 0.0,
    drawdown_pct: float = 0.0,
    consecutive_losses: int = 0,
    adapter1_override: AIProviderAdapter | None = None,
    adapter2_override: AIProviderAdapter | None = None,
    reanalysis_of_run_id: str | None = None,
    reanalysis_depth: int = 0,
    now_utc: datetime | None = None,
) -> DualAIPipelineOutcome:
    """Execute complete DBS TRADE v2.1.0 Dual-AI Blind-First Consensus pipeline."""
    t_pipeline_start = time.monotonic()
    corr_id = f"dai_{uuid.uuid4().hex[:16]}"
    now = now_utc or datetime.now(UTC)

    # 1. Master AI Pause Guard (0 tokens when OFF)
    if not getattr(account, "ai_enabled", True):
        return DualAIPipelineOutcome(
            status="AI_PAUSED",
            correlation_id=corr_id,
            reason="AI Center sedang dinonaktifkan (AI Aktif: OFF). 0 token terpakai.",
        )

    # Acquire per-account in-flight analysis lock at top level to block concurrent duplicate LLM calls (AI-009)
    lock_token: str | None = None
    if reanalysis_depth == 0:
        lock_token = ai_analysis_lock.acquire(account.id)
        if lock_token is None:
            return DualAIPipelineOutcome(
                status="ANALYSIS_IN_PROGRESS",
                correlation_id=corr_id,
                reason="Analisis Dual-AI untuk akun ini sedang berjalan. Menunggu selesai (0 token).",
            )
    try:
        return await _run_dual_ai_pipeline_locked(
            db,
            t_pipeline_start=t_pipeline_start,
            corr_id=corr_id,
            now=now,
            account=account,
            mt5_conn=mt5_conn,
            latest_snapshot=latest_snapshot,
            risk_setting=risk_setting,
            lot_setting=lot_setting,
            mode_config=mode_config,
            candles_by_tf=candles_by_tf,
            trigger_reason=trigger_reason,
            daily_loss_pct=daily_loss_pct,
            weekly_loss_pct=weekly_loss_pct,
            drawdown_pct=drawdown_pct,
            consecutive_losses=consecutive_losses,
            adapter1_override=adapter1_override,
            adapter2_override=adapter2_override,
            reanalysis_of_run_id=reanalysis_of_run_id,
            reanalysis_depth=reanalysis_depth,
            now_utc=now_utc,
        )
    finally:
        if lock_token is not None:
            ai_analysis_lock.release(account.id, lock_token)


async def _run_dual_ai_pipeline_locked(
    db: AsyncSession,
    *,
    t_pipeline_start: float,
    corr_id: str,
    now: datetime,
    account: BrokerAccount,
    mt5_conn: MT5Connection | None,
    latest_snapshot: AccountSnapshot | None,
    risk_setting: RiskSetting | None,
    lot_setting: LotSetting | None,
    mode_config: ModeConfig,
    candles_by_tf: dict[str, list[Candle]],
    trigger_reason: str = "MANUAL_USER_ANALYSIS",
    daily_loss_pct: float = 0.0,
    weekly_loss_pct: float = 0.0,
    drawdown_pct: float = 0.0,
    consecutive_losses: int = 0,
    adapter1_override: AIProviderAdapter | None = None,
    adapter2_override: AIProviderAdapter | None = None,
    reanalysis_of_run_id: str | None = None,
    reanalysis_depth: int = 0,
    now_utc: datetime | None = None,
) -> DualAIPipelineOutcome:

    # 2. Single Active Trade Cycle Lock & Open Position Guard (0 tokens while trade open)
    existing_lock = await trade_cycle_manager.get_active_cycle(db, account.id)
    if existing_lock is not None:
        return DualAIPipelineOutcome(
            status="BLOCKED_LOCK",
            correlation_id=corr_id,
            cycle=existing_lock,
            reason=f"Single Active Trade Cycle Lock aktif ({existing_lock.state}). Menunggu posisi selesai (0 token).",
        )

    open_pos_res = await db.execute(
        select(Position)
        .where(
            Position.broker_account_id == account.id,
            Position.status.in_(["OPEN", "PARTIAL", "CLOSING"]),
        )
        .limit(1)
    )
    open_pos = open_pos_res.scalar_one_or_none()
    if open_pos is not None:
        return DualAIPipelineOutcome(
            status="BLOCKED_OPEN_POSITION",
            correlation_id=corr_id,
            reason=f"Posisi MT5 aktif masih terbuka (ticket={open_pos.broker_position_ticket}). Menunggu close sebelum Dual-AI analisa ulang.",
        )

    # 3. Verify authoritative closed candles exist (NEVER fabricate market data!)
    m5_closed = filter_closed_candles(candles_by_tf.get("M5") or [], allow_intrabar_risky=False)
    m15_closed = filter_closed_candles(candles_by_tf.get("M15") or [], allow_intrabar_risky=False)
    primary_bars = m5_closed if len(m5_closed) >= 10 else m15_closed
    if len(primary_bars) < 10:
        return DualAIPipelineOutcome(
            status="NO_MARKET_DATA",
            correlation_id=corr_id,
            reason="Data candle tertutup MT5 belum mencukupi (butuh minimal 10 bar M5 atau M15).",
        )

    spread = (
        latest_snapshot.current_spread_points
        if latest_snapshot and latest_snapshot.current_spread_points is not None
        else primary_bars[-1].spread_points
    )

    # 4. Optional Scanner Pre-Filter (saves tokens on flat/dead market)
    scanner_setup = evaluate_strategy_setup(
        symbol=account.active_symbol,
        mode_config=mode_config,
        entry_candles_raw=primary_bars,
        confirmation_candles_raw=candles_by_tf.get("M15"),
        higher_tf_candles_raw=candles_by_tf.get("H1"),
        current_spread_points=spread,
    )
    if bool(getattr(account, "dual_ai_scanner_prefilter", False)) and trigger_reason != "MANUAL_USER_ANALYSIS":
        has_structure = bool(
            scanner_setup.valid
            or scanner_setup.confluence_score >= 30.0
            or len(scanner_setup.modules_triggered) >= 2
        )
        if not has_structure:
            return DualAIPipelineOutcome(
                status="SCANNER_PREFILTERED",
                correlation_id=corr_id,
                reason=(
                    f"Dual-AI Scanner Pre-Filter: belum ada struktur awal "
                    f"(score={scanner_setup.confluence_score:.0f}, modul={len(scanner_setup.modules_triggered)}). 0 token terpakai."
                ),
            )

    _, active_strategy_ctx = await _load_active_strategy_context(
        db, user_id=account.user_id, symbol=account.active_symbol
    )
    scanner_hint = {
        "valid": scanner_setup.valid,
        "direction": scanner_setup.direction,
        "confluence_score": scanner_setup.confluence_score,
        "modules_triggered": scanner_setup.modules_triggered,
        "active_strategy": active_strategy_ctx,
    }

    # 5. Build SINGLE Consistent Market Snapshot shared identically by AI 1 and AI 2!
    market_ctx, snapshot_hash = build_full_ai_market_context(
        symbol=account.active_symbol,
        candles_by_tf=candles_by_tf,
        current_bid=latest_snapshot.current_bid if latest_snapshot else None,
        current_ask=latest_snapshot.current_ask if latest_snapshot else None,
        current_spread_points=spread,
        broker_specs=account.symbol_specs_json,
        risk_summary=_build_risk_summary_dict(risk_setting, lot_setting),
        scanner_context=scanner_hint,
        trigger_reason=trigger_reason,
    )
    primary_tf = str(market_ctx.get("primary_timeframe", "M5"))
    snapshot_json = json.dumps(market_ctx, separators=(",", ":"), sort_keys=True, default=str)
    # Strip scanner_hint from AI 2 Blind payload to eliminate directional anchoring bias (AI-006)
    blind_market_ctx = {k: v for k, v in market_ctx.items() if k != "scanner_hint"}
    blind_snapshot_json = json.dumps(blind_market_ctx, separators=(",", ":"), sort_keys=True, default=str)

    # 6. Resolve independent provider adapters for AI 1 and AI 2 + enforce Budget Guard (AI-001)
    active_cfg_res = await db.execute(select(AIActiveConfig).where(AIActiveConfig.user_id == account.user_id))
    active_cfg = active_cfg_res.scalar_one_or_none()

    if active_cfg is not None:
        est_s1_tokens = estimate_token_count(snapshot_json) + estimate_token_count(blind_snapshot_json)
        budget = await ai_optimizer.check_budget_limits(
            db,
            user_id=account.user_id,
            config=active_cfg,
            estimated_input_tokens=est_s1_tokens,
            max_input_tokens_override=32000,
        )
        if not budget.allowed:
            db.add(
                AIUsage(
                    user_id=account.user_id,
                    broker_account_id=account.id,
                    setup_id=f"{corr_id}:budget",
                    provider_slug="dual_ai",
                    model_id="dual_ai",
                    status="BUDGET_BLOCKED",
                    error_code=budget.reason,
                )
            )
            await db.flush()
            return DualAIPipelineOutcome(
                status="BUDGET_BLOCKED",
                correlation_id=corr_id,
                reason=f"Dual-AI diblokir oleh budget guard ({budget.reason}). 0 token terpakai.",
            )

    bundle1 = await _resolve_role_provider(
        db,
        user_id=account.user_id,
        credential_id=getattr(account, "dual_ai_ai1_credential_id", None),
        explicit_model_id=getattr(account, "dual_ai_ai1_model_id", None),
        active_cfg=active_cfg,
        adapter_override=adapter1_override,
        fallback_slug_label=getattr(account, "dual_ai_ai1_provider_slug", None) or "ai1_custom",
    )
    bundle2 = await _resolve_role_provider(
        db,
        user_id=account.user_id,
        credential_id=getattr(account, "dual_ai_ai2_credential_id", None),
        explicit_model_id=getattr(account, "dual_ai_ai2_model_id", None),
        active_cfg=active_cfg,
        adapter_override=adapter2_override,
        fallback_slug_label=getattr(account, "dual_ai_ai2_provider_slug", None) or "ai2_custom",
    )

    timeout_sec = int(getattr(account, "dual_ai_timeout_sec", 45) or 45)
    max_retries = int(getattr(account, "dual_ai_max_retries", 1) or 0)
    signal_ttl_sec = int(getattr(account, "dual_ai_signal_ttl_sec", 300) or 300)
    min_confidence = float(getattr(account, "dual_ai_min_confidence", 65.0))
    execution_mode = str(getattr(account, "dual_ai_execution_mode", "ANALYSIS_ONLY") or "ANALYSIS_ONLY").upper()
    allow_mkt = bool(
        account.market_execution_enabled
        and (account.environment.upper() != "LIVE" or account.live_market_execution_confirmed_at is not None)
    )

    # 7. STAGE 1 — PARALLEL & BLIND (`asyncio.gather`):
    #    AI 2 receives ONLY `snapshot_json` with ZERO knowledge of AI 1!
    ai1_prompt = build_ai1_analyst_prompt(
        account.active_symbol,
        primary_tf,
        allow_market_execution=allow_mkt,
        signal_ttl_sec=signal_ttl_sec,
        min_confidence=min_confidence,
        custom_playbook=getattr(account, "ai_custom_playbook_json", None),
    )
    ai2_blind_prompt = build_ai2_blind_prompt(account.active_symbol, primary_tf)

    (ai1_res, ai1_err), (ai2_s1_res, ai2_s1_err) = await asyncio.gather(
        _invoke_json_with_retry(
            bundle1,
            system_prompt=ai1_prompt,
            user_payload_json=snapshot_json,
            timeout_sec=timeout_sec,
            max_retries=max_retries,
        ),
        _invoke_json_with_retry(
            bundle2,
            system_prompt=ai2_blind_prompt,
            user_payload_json=blind_snapshot_json,
            timeout_sec=timeout_sec,
            max_retries=max_retries,
        ),
    )

    # Parse & validate AI 1 Proposal
    ai1_proposal: DualAI1Proposal | None = None
    ai1_status = "OK"
    ai1_error_code = ai1_err
    ai1_cost = 0.0
    if ai1_res is not None:
        ai1_cost = await _estimate_model_cost(
            db, provider_id=bundle1.provider_id, model_id=bundle1.model_id, call_result=ai1_res
        )
    if ai1_res is None or not ai1_res.ok or ai1_res.parsed_json is None:
        ai1_status = "TIMEOUT" if ai1_error_code == "TIMEOUT" else ("NOT_CONFIGURED" if ai1_error_code in ("NOT_CONFIGURED", "INVALID_CREDENTIAL", "MODEL_NOT_SELECTED") else "ERROR")
    else:
        try:
            ai1_proposal = DualAI1Proposal.model_validate(ai1_res.parsed_json)
            if ai1_proposal.symbol.upper() != account.active_symbol.upper():
                raise ValueError(f"Symbol mismatch: expected {account.active_symbol}, got {ai1_proposal.symbol}")
        except (ValidationError, ValueError) as exc:
            ai1_status = "SCHEMA_INVALID"
            ai1_error_code = f"SCHEMA_INVALID:{str(exc)[:48]}"

    if ai1_res is not None:
        db.add(
            AIUsage(
                user_id=account.user_id,
                broker_account_id=account.id,
                setup_id=f"{corr_id}:ai1",
                provider_slug=bundle1.provider_slug,
                model_id=bundle1.model_id,
                prompt_tokens=ai1_res.prompt_tokens,
                completion_tokens=ai1_res.completion_tokens,
                total_tokens=ai1_res.total_tokens,
                estimated_cost_usd=ai1_cost,
                latency_ms=ai1_res.latency_ms,
                status="SUCCESS" if ai1_status == "OK" else ai1_status,
                error_code=ai1_error_code,
            )
        )

    # Parse & validate AI 2 Stage 1 Blind Read
    ai2_blind: DualAI2BlindRead | None = None
    ai2_status = "OK"
    ai2_error_code = ai2_s1_err
    ai2_prompt_tok = ai2_s1_res.prompt_tokens if ai2_s1_res else 0
    ai2_comp_tok = ai2_s1_res.completion_tokens if ai2_s1_res else 0
    ai2_total_tok = ai2_s1_res.total_tokens if ai2_s1_res else 0
    ai2_latency_ms = ai2_s1_res.latency_ms if ai2_s1_res else 0
    ai2_cost = 0.0
    if ai2_s1_res is not None:
        ai2_cost = await _estimate_model_cost(
            db, provider_id=bundle2.provider_id, model_id=bundle2.model_id, call_result=ai2_s1_res
        )
    if ai2_s1_res is None or not ai2_s1_res.ok or ai2_s1_res.parsed_json is None:
        ai2_status = "TIMEOUT" if ai2_error_code == "TIMEOUT" else ("NOT_CONFIGURED" if ai2_error_code in ("NOT_CONFIGURED", "INVALID_CREDENTIAL", "MODEL_NOT_SELECTED") else "ERROR")
    else:
        try:
            ai2_blind = DualAI2BlindRead.model_validate(ai2_s1_res.parsed_json)
            if ai2_blind.symbol.upper() != account.active_symbol.upper():
                raise ValueError(f"Symbol mismatch: expected {account.active_symbol}, got {ai2_blind.symbol}")
        except (ValidationError, ValueError) as exc:
            ai2_status = "SCHEMA_INVALID"
            ai2_error_code = f"SCHEMA_INVALID:{str(exc)[:48]}"

    if ai2_s1_res is not None:
        db.add(
            AIUsage(
                user_id=account.user_id,
                broker_account_id=account.id,
                setup_id=f"{corr_id}:ai2_blind",
                provider_slug=bundle2.provider_slug,
                model_id=bundle2.model_id,
                prompt_tokens=ai2_s1_res.prompt_tokens,
                completion_tokens=ai2_s1_res.completion_tokens,
                total_tokens=ai2_s1_res.total_tokens,
                estimated_cost_usd=ai2_cost,
                latency_ms=ai2_s1_res.latency_ms,
                status="SUCCESS" if ai2_status == "OK" else ai2_status,
                error_code=ai2_error_code,
            )
        )

    # 8. SHORT-CIRCUIT CHECK + STAGE 2 ADVERSARIAL CRITIQUE
    ai2_critique: DualAI2CritiqueVerdict | None = None
    ai2_stage2_called = False
    should_call_stage2 = (
        ai1_status == "OK"
        and ai1_proposal is not None
        and ai1_proposal.direction in (DualAI1DirectionEnum.BUY, DualAI1DirectionEnum.SELL)
        and (min_confidence <= 0.0 or ai1_proposal.confidence >= min_confidence)
        and ai2_status == "OK"
        and ai2_blind is not None
        and ai2_blind.tradable
        and ai2_blind.independent_bias != DualAI2BlindBiasEnum.DANGEROUS
        and (ai2_blind.recommended_stance or "").upper() not in ("AVOID_MARKET", "WAIT")
        and (min_confidence <= 0.0 or ai2_blind.confidence >= min_confidence)
        and not (
            (ai1_proposal.direction == DualAI1DirectionEnum.BUY and ai2_blind.independent_bias == DualAI2BlindBiasEnum.BEARISH)
            or (ai1_proposal.direction == DualAI1DirectionEnum.SELL and ai2_blind.independent_bias == DualAI2BlindBiasEnum.BULLISH)
            or (ai1_proposal.direction == DualAI1DirectionEnum.BUY and (ai2_blind.recommended_stance or "").upper() == "LOOK_FOR_SELL")
            or (ai1_proposal.direction == DualAI1DirectionEnum.SELL and (ai2_blind.recommended_stance or "").upper() == "LOOK_FOR_BUY")
        )
    )

    if should_call_stage2 and ai1_proposal is not None and ai2_blind is not None:
        # Check budget guard before Stage 2 LLM call (AI-001)
        s2_budget_ok = True
        if active_cfg is not None:
            s2_budget = await ai_optimizer.check_budget_limits(
                db,
                user_id=account.user_id,
                config=active_cfg,
                estimated_input_tokens=estimate_token_count(blind_snapshot_json) + 500,
                max_input_tokens_override=32000,
            )
            if not s2_budget.allowed:
                s2_budget_ok = False
                ai2_status = "BUDGET_BLOCKED"
                ai2_error_code = s2_budget.reason or "BUDGET_BLOCKED"

        if s2_budget_ok:
            ai2_stage2_called = True
            # Pass ONLY structured numeric/enum fields of AI 1 to Stage 2 — strip all free-text prose (SEC-016)
            structured_ai1_proposal = {
                "symbol": ai1_proposal.symbol,
                "timeframe": ai1_proposal.timeframe,
                "direction": ai1_proposal.direction.value,
                "order_type": ai1_proposal.order_type,
                "entry_price": ai1_proposal.entry_price,
                "entry_zone_low": ai1_proposal.entry_zone_low,
                "entry_zone_high": ai1_proposal.entry_zone_high,
                "stop_loss": ai1_proposal.stop_loss,
                "take_profit_1": ai1_proposal.take_profit_1,
                "take_profit_2": ai1_proposal.take_profit_2,
                "take_profit_3": ai1_proposal.take_profit_3,
                "risk_reward": ai1_proposal.risk_reward,
                "confidence": ai1_proposal.confidence,
                "market_bias": ai1_proposal.market_bias.value,
                "market_condition": ai1_proposal.market_condition.value,
                "signal_ttl_seconds": ai1_proposal.signal_ttl_seconds,
            }
            critique_payload = json.dumps(
                {
                    "market_snapshot": blind_market_ctx,
                    "your_prior_independent_blind_analysis": ai2_blind.model_dump(),
                    "ai1_proposed_signal": structured_ai1_proposal,
                },
                separators=(",", ":"),
                sort_keys=True,
                default=str,
            )
            ai2_s2_res, ai2_s2_err = await _invoke_json_with_retry(
                bundle2,
                system_prompt=build_ai2_critique_prompt(account.active_symbol, primary_tf),
                user_payload_json=critique_payload,
                timeout_sec=timeout_sec,
                max_retries=max_retries,
            )
            s2_cost = 0.0
            if ai2_s2_res is not None:
                s2_cost = await _estimate_model_cost(
                    db, provider_id=bundle2.provider_id, model_id=bundle2.model_id, call_result=ai2_s2_res
                )
                ai2_prompt_tok += ai2_s2_res.prompt_tokens
                ai2_comp_tok += ai2_s2_res.completion_tokens
                ai2_total_tok += ai2_s2_res.total_tokens
                ai2_latency_ms += ai2_s2_res.latency_ms
                ai2_cost = round(ai2_cost + s2_cost, 6)

            s2_status = "OK"
            if ai2_s2_res is None or not ai2_s2_res.ok or ai2_s2_res.parsed_json is None:
                s2_status = "TIMEOUT" if ai2_s2_err == "TIMEOUT" else "ERROR"
                ai2_status = s2_status
                ai2_error_code = ai2_s2_err or "STAGE2_ERROR"
            else:
                try:
                    ai2_critique = DualAI2CritiqueVerdict.model_validate(ai2_s2_res.parsed_json)
                except (ValidationError, ValueError) as exc:
                    s2_status = "SCHEMA_INVALID"
                    ai2_status = "SCHEMA_INVALID"
                    ai2_error_code = f"STAGE2_SCHEMA:{str(exc)[:48]}"

            if ai2_s2_res is not None:
                db.add(
                    AIUsage(
                        user_id=account.user_id,
                        broker_account_id=account.id,
                        setup_id=f"{corr_id}:ai2_critique",
                        provider_slug=bundle2.provider_slug,
                        model_id=bundle2.model_id,
                        prompt_tokens=ai2_s2_res.prompt_tokens,
                        completion_tokens=ai2_s2_res.completion_tokens,
                        total_tokens=ai2_s2_res.total_tokens,
                        estimated_cost_usd=s2_cost,
                        latency_ms=ai2_s2_res.latency_ms,
                        status="SUCCESS" if s2_status == "OK" else s2_status,
                        error_code=ai2_error_code if s2_status != "OK" else None,
                    )
                )
    elif ai2_status == "OK" and ai2_blind is not None:
        ai2_status = "SHORT_CIRCUITED"

    # 9. Compute Deterministic Consensus using POST-LLM wall clock (AI-008)
    post_llm_now = datetime.now(UTC) if now_utc is None else now_utc
    eff_ttl = min(signal_ttl_sec, ai1_proposal.signal_ttl_seconds) if ai1_proposal else signal_ttl_sec
    valid_until_dt = now + timedelta(seconds=max(30, eff_ttl))
    consensus = evaluate_dual_ai_consensus(
        symbol=account.active_symbol,
        ai1_status=ai1_status,
        ai1=ai1_proposal,
        ai2_status=ai2_status,
        ai2_blind=ai2_blind,
        ai2_critique=ai2_critique,
        min_confidence=min_confidence,
        signal_valid_until=valid_until_dt,
        now_utc=post_llm_now,
    )

    # Determine effective AI 2 verdict for display even when short-circuited or errored (AI-014)
    derived_ai2_verdict = (
        ai2_critique.verdict.value
        if ai2_critique is not None
        else (
            "ERROR"
            if ai2_status not in ("OK", "SHORT_CIRCUITED")
            else (
                "CONFLICT"
                if consensus.status == "CONFLICT"
                else ("REJECT" if consensus.status == "REJECTED" else "WAIT")
            )
        )
    )
    derived_ai2_conf = (
        ai2_critique.confidence
        if ai2_critique is not None
        else (ai2_blind.confidence if ai2_blind is not None else 0.0)
    )

    ai1_prompt_tok = ai1_res.prompt_tokens if ai1_res else 0
    ai1_comp_tok = ai1_res.completion_tokens if ai1_res else 0
    ai1_total_tok = ai1_res.total_tokens if ai1_res else 0
    ai1_latency_ms = ai1_res.latency_ms if ai1_res else 0
    total_latency_ms = int((time.monotonic() - t_pipeline_start) * 1000)
    total_tokens = ai1_total_tok + ai2_total_tok
    total_cost = round(ai1_cost + ai2_cost, 6)

    # 10. Persist complete DualAIConsensusRun audit record
    run = DualAIConsensusRun(
        correlation_id=corr_id,
        broker_account_id=account.id,
        user_id=account.user_id,
        symbol=account.active_symbol,
        timeframe=primary_tf,
        trigger_reason=trigger_reason,
        execution_mode=execution_mode,
        snapshot_hash=snapshot_hash,
        snapshot_bid=latest_snapshot.current_bid if latest_snapshot else None,
        snapshot_ask=latest_snapshot.current_ask if latest_snapshot else None,
        snapshot_spread_points=spread,
        snapshot_timestamp_utc=primary_bars[-1].time_utc,
        # AI 1
        ai1_provider_slug=bundle1.provider_slug,
        ai1_model_id=bundle1.model_id,
        ai1_status=ai1_status,
        ai1_direction=ai1_proposal.direction.value if ai1_proposal else "NO_TRADE",
        ai1_order_type=ai1_proposal.order_type if ai1_proposal else "NONE",
        ai1_entry_price=ai1_proposal.entry_price if ai1_proposal else None,
        ai1_entry_zone_low=ai1_proposal.entry_zone_low if ai1_proposal else None,
        ai1_entry_zone_high=ai1_proposal.entry_zone_high if ai1_proposal else None,
        ai1_stop_loss=ai1_proposal.stop_loss if ai1_proposal else None,
        ai1_take_profit_1=ai1_proposal.take_profit_1 if ai1_proposal else None,
        ai1_take_profit_2=ai1_proposal.take_profit_2 if ai1_proposal else None,
        ai1_take_profit_3=ai1_proposal.take_profit_3 if ai1_proposal else None,
        ai1_risk_reward=ai1_proposal.risk_reward if ai1_proposal else None,
        ai1_confidence=ai1_proposal.confidence if ai1_proposal else 0.0,
        ai1_reason=ai1_proposal.technical_reason if ai1_proposal else (bundle1.error_message or ""),
        ai1_invalidation=ai1_proposal.invalidation if ai1_proposal else "",
        ai1_analysis_json=ai1_proposal.analysis.model_dump() if ai1_proposal else None,
        ai1_latency_ms=ai1_latency_ms,
        ai1_prompt_tokens=ai1_prompt_tok,
        ai1_completion_tokens=ai1_comp_tok,
        ai1_total_tokens=ai1_total_tok,
        ai1_estimated_cost_usd=ai1_cost,
        ai1_error_code=ai1_error_code,
        # AI 2
        ai2_provider_slug=bundle2.provider_slug,
        ai2_model_id=bundle2.model_id,
        ai2_status=ai2_status,
        ai2_blind_bias=ai2_blind.independent_bias.value if ai2_blind else None,
        ai2_blind_tradable=ai2_blind.tradable if ai2_blind else None,
        ai2_blind_confidence=ai2_blind.confidence if ai2_blind else None,
        ai2_blind_summary=ai2_blind.structure_summary if ai2_blind else (bundle2.error_message or ""),
        ai2_blind_trap_risk=ai2_blind.trap_or_reversal_risk if ai2_blind else "",
        ai2_verdict=derived_ai2_verdict,
        ai2_direction_agreed=bool(ai2_critique.direction_agreed) if ai2_critique else False,
        ai2_confidence=derived_ai2_conf,
        ai2_critique=ai2_critique.critique if ai2_critique else (ai2_blind.trap_or_reversal_risk if ai2_blind else ""),
        ai2_differences_json=list(ai2_critique.differences) if ai2_critique else [],
        ai2_stage2_called=ai2_stage2_called,
        ai2_analysis_json={
            "blind": ai2_blind.model_dump() if ai2_blind else None,
            "critique": ai2_critique.model_dump() if ai2_critique else None,
        },
        ai2_latency_ms=ai2_latency_ms,
        ai2_prompt_tokens=ai2_prompt_tok,
        ai2_completion_tokens=ai2_comp_tok,
        ai2_total_tokens=ai2_total_tok,
        ai2_estimated_cost_usd=ai2_cost,
        ai2_error_code=ai2_error_code,
        # Consensus
        consensus_status=consensus.status,
        consensus_direction=consensus.direction,
        consensus_reason=consensus.reason,
        signal_valid_until=valid_until_dt if consensus.status in ("CONSENSUS_BUY", "CONSENSUS_SELL") else None,
        approval_status="NOT_REQUIRED",
        execution_status="NO_EXECUTION",
        reanalysis_of_run_id=reanalysis_of_run_id,
        total_latency_ms=total_latency_ms,
        total_tokens=total_tokens,
        total_estimated_cost_usd=total_cost,
    )
    db.add(run)
    await db.flush()

    # Unified AIAnalysis visibility record
    db.add(
        AIAnalysis(
            broker_account_id=account.id,
            trade_cycle_id=None,
            setup_id=corr_id,
            correlation_id=corr_id,
            analysis_mode="DUAL_AI_CONSENSUS",
            symbol=account.active_symbol,
            provider_slug=f"{bundle1.provider_slug}+{bundle2.provider_slug}"[:32],
            model_id=f"{bundle1.model_id} | {bundle2.model_id}"[:128],
            prompt_version=DUAL_AI_PROMPT_VERSION,
            schema_version="v2.1.0",
            request_payload_hash=snapshot_hash,
            decision=consensus.status[:16],
            direction=consensus.direction,
            setup_valid=consensus.status in ("CONSENSUS_BUY", "CONSENSUS_SELL"),
            confidence_score=min(run.ai1_confidence, run.ai2_confidence)
            if consensus.status in ("CONSENSUS_BUY", "CONSENSUS_SELL")
            else run.ai1_confidence,
            market_bias=ai1_proposal.market_bias.value if ai1_proposal else "NEUTRAL",
            market_condition=ai1_proposal.market_condition.value if ai1_proposal else "UNCLEAR",
            timeframe=primary_tf,
            entry_type="MARKET" if (run.ai1_order_type in ("BUY_NOW", "SELL_NOW")) else ("LIMIT" if run.ai1_order_type in ("BUY_LIMIT", "SELL_LIMIT") else "NONE"),
            risk_status="PENDING_EXECUTION" if consensus.status in ("CONSENSUS_BUY", "CONSENSUS_SELL") else "NOT_APPLICABLE",
            entry_assessment_json={"order_type": run.ai1_order_type, "entry_price": run.ai1_entry_price},
            stop_loss_json={"price": run.ai1_stop_loss},
            take_profit_json={"price": run.ai1_take_profit_1, "tp2": run.ai1_take_profit_2, "tp3": run.ai1_take_profit_3},
            risk_reward=run.ai1_risk_reward,
            invalidation_json=[run.ai1_invalidation] if run.ai1_invalidation else [],
            warnings_json=list(ai2_critique.risk_flags) if ai2_critique else [],
            reasoning_summary=consensus.reason,
            analysis_details_json={
                "ai1_direction": run.ai1_direction,
                "ai1_confidence": run.ai1_confidence,
                "ai2_blind_bias": run.ai2_blind_bias,
                "ai2_verdict": run.ai2_verdict,
                "ai2_confidence": run.ai2_confidence,
                "consensus_status": run.consensus_status,
            },
            valid_until=run.signal_valid_until,
            cache_hit=False,
            latency_ms=total_latency_ms,
        )
    )

    # 11. Handle Execution Mode when Consensus Achieved!
    if consensus.status not in ("CONSENSUS_BUY", "CONSENSUS_SELL"):
        run.execution_status = "NO_EXECUTION"
        await record_audit(
            db,
            event_type="DUAL_AI_NON_CONSENSUS",
            resource_type="dual_ai_run",
            actor_type="SYSTEM",
            user_id=account.user_id,
            broker_account_id=account.id,
            resource_id=run.id,
            details={
                "correlation_id": corr_id,
                "consensus_status": consensus.status,
                "ai1_direction": run.ai1_direction,
                "ai2_blind_bias": run.ai2_blind_bias,
                "ai2_verdict": run.ai2_verdict,
                "reason": consensus.reason[:240],
            },
        )
        return DualAIPipelineOutcome(
            status=consensus.status,
            correlation_id=corr_id,
            run=run,
            reason=consensus.reason,
        )

    # Consensus achieved (CONSENSUS_BUY or CONSENSUS_SELL)
    if execution_mode == "ANALYSIS_ONLY":
        run.approval_status = "NOT_REQUIRED"
        run.execution_status = "ANALYSIS_ONLY"
        return DualAIPipelineOutcome(
            status=consensus.status,
            correlation_id=corr_id,
            run=run,
            reason=f"{consensus.reason} (Mode: Analysis Only — tidak mengirim order ke MT5).",
        )

    if execution_mode == "MANUAL_APPROVAL":
        run.approval_status = "PENDING_USER"
        run.execution_status = "AWAITING_USER"
        await create_notification(
            db,
            user_id=account.user_id,
            broker_account_id=account.id,
            category="DUAL_AI",
            severity="WARNING",
            title=f"Menunggu Konfirmasi: Dual-AI {consensus.status} ({account.active_symbol})",
            message=(
                f"AI 1 & AI 2 sepakat {run.ai1_order_type} @ {run.ai1_entry_price} "
                f"(SL {run.ai1_stop_loss}, TP1 {run.ai1_take_profit_1}). "
                f"Buka AI Center untuk Approve sebelum masa berlaku habis."
            ),
            metadata={"correlation_id": corr_id, "run_id": run.id},
        )
        return DualAIPipelineOutcome(
            status="AWAITING_USER_APPROVAL",
            correlation_id=corr_id,
            run=run,
            reason=f"{consensus.reason} Menunggu persetujuan manual pengguna di AI Center.",
        )

    # AUTOMATIC mode -> dispatch immediately through Risk Engine + MT5 Queue (with Price Drift + Auto Re-Analysis!)
    dispatch = await dispatch_dual_ai_run_to_mt5(
        db,
        run=run,
        account=account,
        mt5_conn=mt5_conn,
        latest_snapshot=latest_snapshot,
        risk_setting=risk_setting,
        lot_setting=lot_setting,
        mode_config=mode_config,
        latest_candle_utc=primary_bars[-1].time_utc,
        actor_type="SYSTEM",
        daily_loss_pct=daily_loss_pct,
        weekly_loss_pct=weekly_loss_pct,
        drawdown_pct=drawdown_pct,
        consecutive_losses=consecutive_losses,
        now_utc=post_llm_now,
    )

    # Optional bounded Auto Re-Analysis (max 1 automatic retry) if price drifted during AI thinking
    if (
        dispatch.status in ("PRICE_DRIFT_CANCELLED", "EXPIRED")
        and bool(getattr(account, "dual_ai_auto_reanalysis", True))
        and reanalysis_depth == 0
    ):
        fresh_snap_res = await db.execute(
            select(AccountSnapshot)
            .where(AccountSnapshot.broker_account_id == account.id)
            .order_by(AccountSnapshot.created_at.desc())
            .limit(1)
        )
        return await run_dual_ai_pipeline(
            db,
            account=account,
            mt5_conn=mt5_conn,
            latest_snapshot=fresh_snap_res.scalar_one_or_none() or latest_snapshot,
            risk_setting=risk_setting,
            lot_setting=lot_setting,
            mode_config=mode_config,
            candles_by_tf=candles_by_tf,
            trigger_reason="AUTO_REANALYSIS_PRICE_DRIFT",
            daily_loss_pct=daily_loss_pct,
            weekly_loss_pct=weekly_loss_pct,
            drawdown_pct=drawdown_pct,
            consecutive_losses=consecutive_losses,
            adapter1_override=adapter1_override,
            adapter2_override=adapter2_override,
            reanalysis_of_run_id=run.id,
            reanalysis_depth=1,
            now_utc=datetime.now(UTC) if now_utc is None else now_utc,
        )

    return DualAIPipelineOutcome(
        status="COMMAND_CREATED" if dispatch.status == "QUEUED_MT5" else dispatch.status,
        correlation_id=corr_id,
        run=run,
        cycle=dispatch.cycle,
        command=dispatch.command,
        risk_decision=dispatch.risk_decision,
        reason=dispatch.reason,
    )
