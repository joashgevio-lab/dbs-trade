"""AI Token Optimizer, Cost Controller, Setup Cache, and Fail-Closed Decision Orchestrator."""

from __future__ import annotations

import hashlib
import json
import math
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.adapters.providers import build_adapter
from app.ai.prompts.templates import (
    FULL_AI_PROMPT_VERSION,
    PENDING_REANALYSIS_PROMPT_VERSION,
    PROMPT_VERSION,
    build_full_ai_system_prompt,
    build_pending_reanalysis_system_prompt,
    build_system_prompt,
)
from app.ai.providers.base import AIProviderAdapter
from app.ai.schemas import (
    AIDecisionEnum,
    AIDecisionResponse,
    AIDirectionEnum,
    AIEntryAssessment,
    AIOrderTypeEnum,
    AIPriceLevel,
    EntryTypeEnum,
    FullAIAnalysisBreakdown,
    FullAIDecisionEnum,
    FullAIDecisionResponse,
    MarketBiasEnum,
    MarketConditionEnum,
    PendingActionEnum,
    PendingReanalysisResponse,
)
from app.core.security import SecretCipher
from app.core.url_safety import async_validate_custom_ai_base_url
from app.models.entities import (
    AIActiveConfig,
    AIAnalysis,
    AICredential,
    AIModel,
    AIProvider,
    AIUsage,
)

# Curated fallback pricing ($ per 1M input / output tokens) so monthly_budget_usd works
# even when provider /models omits pricing metadata (AI-002).
FALLBACK_MODEL_PRICING_PER_1M: list[tuple[str, tuple[float, float]]] = [
    ("gpt-4o-mini", (0.15, 0.60)),
    ("gpt-4.1-mini", (0.40, 1.60)),
    ("gpt-4.1-nano", (0.10, 0.40)),
    ("gpt-4.1", (2.00, 8.00)),
    ("gpt-4o", (2.50, 10.00)),
    ("o3-mini", (1.10, 4.40)),
    ("o4-mini", (1.10, 4.40)),
    ("claude-3-5-haiku", (0.80, 4.00)),
    ("claude-haiku", (0.80, 4.00)),
    ("claude-3-5-sonnet", (3.00, 15.00)),
    ("claude-3-7-sonnet", (3.00, 15.00)),
    ("claude-sonnet", (3.00, 15.00)),
    ("claude-opus", (15.00, 75.00)),
    ("gemini-2.5-flash", (0.15, 0.60)),
    ("gemini-2.0-flash", (0.10, 0.40)),
    ("gemini-2.5-pro", (1.25, 10.00)),
    ("gemini-1.5-pro", (1.25, 5.00)),
    ("gemini-1.5-flash", (0.075, 0.30)),
    ("deepseek-reasoner", (0.55, 2.19)),
    ("deepseek-chat", (0.27, 1.10)),
    ("deepseek", (0.27, 1.10)),
]
_CONSERVATIVE_DEFAULT_PRICING_PER_1M = (0.25, 1.00)


async def estimate_usage_cost_usd(
    db: AsyncSession,
    *,
    provider_id: str | None,
    model_id: str,
    prompt_tokens: int,
    completion_tokens: int,
    reported_cost_usd: float = 0.0,
) -> float:
    """Compute strictly non-negative USD cost from provider metadata, DB pricing, or curated fallback (AI-002)."""
    if math.isfinite(reported_cost_usd) and reported_cost_usd > 0.0:
        return round(float(reported_cost_usd), 6)
    if prompt_tokens <= 0 and completion_tokens <= 0:
        return 0.0

    in_price: float | None = None
    out_price: float | None = None
    if provider_id:
        m_res = await db.execute(
            select(AIModel).where(AIModel.provider_id == provider_id, AIModel.model_id == model_id)
        )
        m_row = m_res.scalar_one_or_none()
        if (
            m_row
            and m_row.input_price_per_1m is not None
            and m_row.output_price_per_1m is not None
            and math.isfinite(m_row.input_price_per_1m)
            and math.isfinite(m_row.output_price_per_1m)
            and m_row.input_price_per_1m >= 0.0
            and m_row.output_price_per_1m >= 0.0
        ):
            in_price = float(m_row.input_price_per_1m)
            out_price = float(m_row.output_price_per_1m)

    if in_price is None or out_price is None:
        low_mid = (model_id or "").lower()
        for prefix, (p_in, p_out) in FALLBACK_MODEL_PRICING_PER_1M:
            if prefix in low_mid:
                in_price, out_price = p_in, p_out
                break

    if in_price is None or out_price is None:
        in_price, out_price = _CONSERVATIVE_DEFAULT_PRICING_PER_1M

    cost = (max(0, prompt_tokens) / 1_000_000.0) * in_price + (
        max(0, completion_tokens) / 1_000_000.0
    ) * out_price
    return round(max(0.0, cost), 6)


def estimate_token_count(text: str) -> int:
    """Fast conservative token estimator (~3.8 chars per token for compact JSON)."""
    return max(1, int(len(text) / 3.8) + 1)


def build_compact_setup_payload(setup_dict: dict[str, Any]) -> tuple[str, str]:
    """Strip non-essential fields and produce deterministic compact JSON + SHA-256 hash."""
    compact = {
        "setup_id": setup_dict["setup_id"],
        "symbol": setup_dict["symbol"],
        "mode": setup_dict["mode"],
        "direction": setup_dict["direction"],
        "order_type": setup_dict["order_type"],
        "entry": round(float(setup_dict["entry_price"]), 5),
        "sl": round(float(setup_dict["stop_loss_price"]), 5),
        "tp": round(float(setup_dict["take_profit_price"]), 5),
        "rr": round(float(setup_dict["risk_reward"]), 3),
        "score": round(float(setup_dict["confluence_score"]), 2),
        "modules": setup_dict.get("modules_triggered", []),
        "htf_bias": setup_dict.get("htf_bias"),
        "spread_pts": setup_dict.get("spread_points"),
        "atr": setup_dict.get("atr"),
        "session": setup_dict.get("session"),
        "recent_bars": setup_dict.get("recent_bars", [])[-8:],
    }
    serialized = json.dumps(compact, separators=(",", ":"), sort_keys=True)
    fingerprint = hashlib.sha256(serialized.encode("utf-8")).hexdigest()
    return serialized, fingerprint


def make_wait_decision(setup_id: str, warning: str, reason: str) -> AIDecisionResponse:
    return AIDecisionResponse(
        setup_id=setup_id,
        decision=AIDecisionEnum.WAIT,
        direction=AIDirectionEnum.NONE,
        setup_valid=False,
        confidence_score=0.0,
        entry_assessment=AIEntryAssessment(order_type=AIOrderTypeEnum.NONE, entry_price=None, reason=reason),
        stop_loss=AIPriceLevel(price=None, reason=""),
        take_profit=AIPriceLevel(price=None, reason=""),
        risk_reward=None,
        invalidation=[],
        warnings=[warning],
        reasoning_summary=reason,
    )


@dataclass
class BudgetStatus:
    allowed: bool
    reason: str | None
    daily_requests: int
    daily_tokens: int
    monthly_cost_usd: float


class AITokenOptimizerService:
    """Enforces compact payloads, caching, token/request/budget hard stops, and fail-closed WAIT."""

    def __init__(self) -> None:
        # In-memory cache keyed by (user_id, structure_fingerprint) -> (expires_monotonic, AIDecisionResponse)
        self._cache: dict[tuple[str, str], tuple[float, AIDecisionResponse]] = {}

    def clear_cache(self) -> None:
        self._cache.clear()

    async def check_budget_limits(
        self,
        db: AsyncSession,
        *,
        user_id: str,
        config: AIActiveConfig,
        estimated_input_tokens: int,
        max_input_tokens_override: int | None = None,
    ) -> BudgetStatus:
        now = datetime.now(UTC)
        day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

        daily_res = await db.execute(
            select(
                func.count(AIUsage.id),
                func.coalesce(func.sum(AIUsage.total_tokens), 0),
            ).where(
                AIUsage.user_id == user_id,
                AIUsage.created_at >= day_start,
                AIUsage.cache_hit.is_(False),
                AIUsage.status != "BUDGET_BLOCKED",
            )
        )
        daily_req, daily_tok = daily_res.one()

        month_res = await db.execute(
            select(func.coalesce(func.sum(AIUsage.estimated_cost_usd), 0.0)).where(
                AIUsage.user_id == user_id,
                AIUsage.created_at >= month_start,
                AIUsage.estimated_cost_usd > 0.0,
            )
        )
        monthly_cost = float(month_res.scalar_one() or 0.0)

        effective_max_input = max(config.max_input_tokens, max_input_tokens_override or 0)
        if estimated_input_tokens > effective_max_input:
            return BudgetStatus(False, "INPUT_TOKEN_LIMIT_EXCEEDED", int(daily_req), int(daily_tok), monthly_cost)
        if config.hard_stop_on_budget:
            if config.daily_request_limit > 0 and int(daily_req) >= config.daily_request_limit:
                return BudgetStatus(False, "DAILY_REQUEST_LIMIT_REACHED", int(daily_req), int(daily_tok), monthly_cost)
            if config.daily_token_limit > 0 and int(daily_tok) + estimated_input_tokens > config.daily_token_limit:
                return BudgetStatus(False, "DAILY_TOKEN_LIMIT_REACHED", int(daily_req), int(daily_tok), monthly_cost)
            if monthly_cost >= config.monthly_budget_usd:
                return BudgetStatus(False, "MONTHLY_BUDGET_EXCEEDED", int(daily_req), int(daily_tok), monthly_cost)

        return BudgetStatus(True, None, int(daily_req), int(daily_tok), monthly_cost)

    async def evaluate_candidate_setup(
        self,
        db: AsyncSession,
        *,
        user_id: str,
        broker_account_id: str,
        trade_cycle_id: str | None,
        setup_dict: dict[str, Any],
        adapter_override: AIProviderAdapter | None = None,
    ) -> tuple[AIDecisionResponse, bool]:
        """Evaluate a valid local candidate setup via active BYOK AI provider.

        Returns `(AIDecisionResponse, cache_hit)`.
        Any failure (no config, timeout, invalid JSON, budget exceeded, setup_id mismatch) -> WAIT.
        """
        setup_id = str(setup_dict["setup_id"])
        structure_fp = str(setup_dict.get("structure_fingerprint") or setup_id)

        cfg_res = await db.execute(select(AIActiveConfig).where(AIActiveConfig.user_id == user_id))
        config = cfg_res.scalar_one_or_none()
        if config is None or (adapter_override is None and (not config.provider_id or not config.credential_id or not config.model_id)):
            decision = make_wait_decision(
                setup_id,
                "AI_NOT_CONFIGURED",
                "Active AI provider/model/API key is not configured. Fail-closed WAIT.",
            )
            return decision, False

        model_id = config.model_id or "custom-model"
        provider_slug = "custom"
        if config.provider_id:
            prov = await db.get(AIProvider, config.provider_id)
            if prov:
                provider_slug = prov.slug

        compact_json, payload_hash = build_compact_setup_payload(setup_dict)
        system_prompt = build_system_prompt(setup_dict["mode"], setup_dict["symbol"])
        est_input_tokens = estimate_token_count(system_prompt + compact_json)

        # 1. Check cache keyed by stable structure fingerprint (NOT random setup_id — AI-011)
        cache_key = (user_id, f"{broker_account_id}:{structure_fp}")
        if config.cache_ttl_seconds > 0 and cache_key in self._cache:
            exp_ts, cached_resp = self._cache[cache_key]
            if time.monotonic() < exp_ts:
                db.add(
                    AIUsage(
                        user_id=user_id,
                        broker_account_id=broker_account_id,
                        setup_id=setup_id,
                        provider_slug=provider_slug,
                        model_id=model_id,
                        prompt_tokens=0,
                        completion_tokens=0,
                        total_tokens=0,
                        estimated_cost_usd=0.0,
                        cost_is_estimated=True,
                        latency_ms=0,
                        cache_hit=True,
                        status="SUCCESS",
                    )
                )
                await db.flush()
                return cached_resp.model_copy(update={"setup_id": setup_id}), True
            del self._cache[cache_key]

        # 2. Enforce Token Optimizer & Cost Control limits
        budget = await self.check_budget_limits(
            db, user_id=user_id, config=config, estimated_input_tokens=est_input_tokens
        )
        if not budget.allowed:
            db.add(
                AIUsage(
                    user_id=user_id,
                    broker_account_id=broker_account_id,
                    setup_id=setup_id,
                    provider_slug=provider_slug,
                    model_id=model_id,
                    status="BUDGET_BLOCKED",
                    error_code=budget.reason,
                )
            )
            decision = make_wait_decision(
                setup_id,
                budget.reason or "BUDGET_BLOCKED",
                f"AI call blocked by Token Optimizer ({budget.reason}). Fail-closed WAIT.",
            )
            await self._persist_analysis(
                db,
                trade_cycle_id=trade_cycle_id,
                setup_id=setup_id,
                provider_slug=provider_slug,
                model_id=model_id,
                payload_hash=payload_hash,
                decision=decision,
                cache_hit=False,
                latency_ms=0,
            )
            return decision, False

        # 3. Build provider adapter using decrypted BYOK API key with runtime SSRF & ownership checks
        adapter = adapter_override
        if adapter is None:
            cred = await db.get(AICredential, config.credential_id)
            if cred is None or cred.user_id != user_id or (config.provider_id and cred.provider_id != config.provider_id):
                return make_wait_decision(setup_id, "INVALID_CREDENTIAL", "AI credential invalid or provider mismatch"), False
            try:
                api_key = SecretCipher().decrypt(cred.encrypted_api_key)
                prov = await db.get(AIProvider, config.provider_id)
                if provider_slug == "custom":
                    validated_url = await async_validate_custom_ai_base_url(
                        cred.custom_base_url, provider_slug="custom", resolve_dns=True
                    )
                    base_url = validated_url or ""
                else:
                    base_url = prov.base_url_default if prov else ""
                adapter = build_adapter(provider_slug, api_key=api_key, base_url=base_url)
            except (HTTPException, ValueError, Exception) as exc:
                return make_wait_decision(setup_id, "PROVIDER_CONFIG_ERROR", f"Provider security/config check failed: {exc}"), False

        call_result = await adapter.evaluate_setup(
            model_id=model_id,
            system_prompt=system_prompt,
            user_payload_json=compact_json,
            max_output_tokens=config.max_output_tokens,
            timeout_seconds=config.timeout_seconds,
        )

        est_cost = await estimate_usage_cost_usd(
            db,
            provider_id=config.provider_id,
            model_id=model_id,
            prompt_tokens=call_result.prompt_tokens,
            completion_tokens=call_result.completion_tokens,
            reported_cost_usd=call_result.estimated_cost_usd,
        )

        if not call_result.ok or call_result.parsed_json is None:
            status_str = call_result.error_code if call_result.error_code in ("TIMEOUT", "RATE_LIMITED") else "ERROR"
            db.add(
                AIUsage(
                    user_id=user_id,
                    broker_account_id=broker_account_id,
                    setup_id=setup_id,
                    provider_slug=provider_slug,
                    model_id=model_id,
                    prompt_tokens=call_result.prompt_tokens,
                    completion_tokens=call_result.completion_tokens,
                    total_tokens=call_result.total_tokens,
                    estimated_cost_usd=est_cost,
                    cost_is_estimated=True,
                    latency_ms=call_result.latency_ms,
                    cache_hit=False,
                    status=status_str,
                    error_code=call_result.error_code,
                )
            )
            decision = make_wait_decision(
                setup_id,
                call_result.error_code or "PROVIDER_ERROR",
                f"AI evaluation failed ({call_result.error_code}): {call_result.error_message}. Fail-closed WAIT.",
            )
            await self._persist_analysis(
                db,
                trade_cycle_id=trade_cycle_id,
                setup_id=setup_id,
                provider_slug=provider_slug,
                model_id=model_id,
                payload_hash=payload_hash,
                decision=decision,
                cache_hit=False,
                latency_ms=call_result.latency_ms,
            )
            return decision, False

        # 4. Strict Pydantic Schema + setup_id match validation
        try:
            validated = AIDecisionResponse.model_validate(call_result.parsed_json)
            if validated.setup_id != setup_id:
                raise ValueError(f"setup_id mismatch: expected {setup_id}, got {validated.setup_id}")
        except (ValidationError, ValueError) as exc:
            db.add(
                AIUsage(
                    user_id=user_id,
                    broker_account_id=broker_account_id,
                    setup_id=setup_id,
                    provider_slug=provider_slug,
                    model_id=model_id,
                    prompt_tokens=call_result.prompt_tokens,
                    completion_tokens=call_result.completion_tokens,
                    total_tokens=call_result.total_tokens,
                    estimated_cost_usd=est_cost,
                    cost_is_estimated=True,
                    latency_ms=call_result.latency_ms,
                    cache_hit=False,
                    status="SCHEMA_INVALID",
                    error_code="SCHEMA_VALIDATION_FAILED",
                )
            )
            decision = make_wait_decision(
                setup_id,
                "SCHEMA_VALIDATION_FAILED",
                f"AI JSON failed strict schema validation: {exc}. Fail-closed WAIT.",
            )
            await self._persist_analysis(
                db,
                trade_cycle_id=trade_cycle_id,
                setup_id=setup_id,
                provider_slug=provider_slug,
                model_id=model_id,
                payload_hash=payload_hash,
                decision=decision,
                cache_hit=False,
                latency_ms=call_result.latency_ms,
            )
            return decision, False

        # 5. Record usage, persist analysis, and cache result for identical structure
        db.add(
            AIUsage(
                user_id=user_id,
                broker_account_id=broker_account_id,
                setup_id=setup_id,
                provider_slug=provider_slug,
                model_id=model_id,
                prompt_tokens=call_result.prompt_tokens,
                completion_tokens=call_result.completion_tokens,
                total_tokens=call_result.total_tokens,
                estimated_cost_usd=est_cost,
                cost_is_estimated=True,
                latency_ms=call_result.latency_ms,
                cache_hit=False,
                status="SUCCESS",
            )
        )
        await self._persist_analysis(
            db,
            trade_cycle_id=trade_cycle_id,
            setup_id=setup_id,
            provider_slug=provider_slug,
            model_id=model_id,
            payload_hash=payload_hash,
            decision=validated,
            cache_hit=False,
            latency_ms=call_result.latency_ms,
        )
        if config.cache_ttl_seconds > 0:
            if len(self._cache) >= 500:
                now_mono = time.monotonic()
                expired_k = [k for k, (exp, _) in self._cache.items() if exp <= now_mono]
                for k in expired_k:
                    del self._cache[k]
                while len(self._cache) >= 500:
                    del self._cache[next(iter(self._cache))]
            self._cache[cache_key] = (time.monotonic() + config.cache_ttl_seconds, validated)
        return validated, False

    async def _persist_analysis(
        self,
        db: AsyncSession,
        *,
        trade_cycle_id: str | None,
        setup_id: str,
        provider_slug: str,
        model_id: str,
        payload_hash: str,
        decision: AIDecisionResponse,
        cache_hit: bool,
        latency_ms: int,
    ) -> None:
        db.add(
            AIAnalysis(
                trade_cycle_id=trade_cycle_id,
                setup_id=setup_id,
                provider_slug=provider_slug,
                model_id=model_id,
                prompt_version=PROMPT_VERSION,
                schema_version="v1",
                request_payload_hash=payload_hash,
                decision=decision.decision.value,
                direction=decision.direction.value,
                setup_valid=decision.setup_valid,
                confidence_score=decision.confidence_score,
                entry_assessment_json=decision.entry_assessment.model_dump(),
                stop_loss_json=decision.stop_loss.model_dump(),
                take_profit_json=decision.take_profit.model_dump(),
                risk_reward=decision.risk_reward,
                invalidation_json=decision.invalidation,
                warnings_json=decision.warnings,
                reasoning_summary=decision.reasoning_summary,
                raw_validated_json=decision.model_dump(),
                cache_hit=cache_hit,
                latency_ms=latency_ms,
            )
        )
        await db.flush()

    async def evaluate_full_ai_analysis(
        self,
        db: AsyncSession,
        *,
        user_id: str,
        broker_account_id: str,
        symbol: str,
        primary_tf: str,
        market_context: dict[str, Any],
        payload_hash: str,
        correlation_id: str,
        allow_market_execution: bool = False,
        min_confidence: float = 65.0,
        custom_playbook: dict[str, Any] | None = None,
        trade_cycle_id: str | None = None,
        adapter_override: AIProviderAdapter | None = None,
    ) -> tuple[FullAIDecisionResponse, str, str, int]:
        """Run autonomous FULL AI ANALYSIS MODE via existing BYOK provider & Token Optimizer.

        Returns `(FullAIDecisionResponse, provider_slug, model_id, latency_ms)`.
        Any failure (no config, budget exceeded, timeout, schema error) fails closed to WAIT.
        """
        now_iso = datetime.now(UTC).isoformat()

        def _fail_wait(reason_msg: str, risk_st: str = "AI_UNAVAILABLE") -> FullAIDecisionResponse:
            return FullAIDecisionResponse(
                mode="FULL_AI_ANALYSIS",
                symbol=symbol.upper(),
                decision=FullAIDecisionEnum.WAIT,
                confidence=0.0,
                market_bias=MarketBiasEnum.NEUTRAL,
                market_condition=MarketConditionEnum.UNCLEAR,
                timeframe=primary_tf.upper() if primary_tf.upper() in ("M1", "M5", "M15", "M30", "H1", "H4", "D1") else "M5",
                entry_type=EntryTypeEnum.NONE,
                analysis=FullAIAnalysisBreakdown(invalidation=reason_msg),
                reason=reason_msg,
                risk_status=risk_st,
                timestamp=now_iso,
                valid_until=now_iso,
            )

        cfg_res = await db.execute(select(AIActiveConfig).where(AIActiveConfig.user_id == user_id))
        config = cfg_res.scalar_one_or_none()
        if config is None or (
            adapter_override is None and (not config.provider_id or not config.credential_id or not config.model_id)
        ):
            return _fail_wait("Active AI provider/model/BYOK API key is not configured. Fail-closed WAIT."), "none", "none", 0

        model_id = config.model_id or "custom-model"
        provider_slug = "custom"
        if config.provider_id:
            prov = await db.get(AIProvider, config.provider_id)
            if prov:
                provider_slug = prov.slug

        risk_mode_ctx = str((market_context.get("risk_constraints") or market_context.get("risk_summary") or {}).get("risk_mode", "PROTECTED"))
        system_prompt = build_full_ai_system_prompt(
            symbol,
            primary_tf,
            allow_market_execution=allow_market_execution,
            risk_mode=risk_mode_ctx,
            min_confidence=min_confidence,
            custom_playbook=custom_playbook,
        )
        compact_json = json.dumps(market_context, separators=(",", ":"), sort_keys=True, default=str)
        est_input_tokens = estimate_token_count(system_prompt + compact_json)

        # Enforce budget & daily hard stops on Full AI Analysis Mode (AI-001)
        budget = await self.check_budget_limits(
            db,
            user_id=user_id,
            config=config,
            estimated_input_tokens=est_input_tokens,
            max_input_tokens_override=16000,
        )
        if not budget.allowed:
            db.add(
                AIUsage(
                    user_id=user_id,
                    broker_account_id=broker_account_id,
                    setup_id=correlation_id,
                    provider_slug=provider_slug,
                    model_id=model_id,
                    status="BUDGET_BLOCKED",
                    error_code=budget.reason,
                )
            )
            await db.flush()
            return (
                _fail_wait(f"Full AI blocked by budget guard ({budget.reason}). Fail-closed WAIT.", "BUDGET_BLOCKED"),
                provider_slug,
                model_id,
                0,
            )

        adapter = adapter_override
        if adapter is None:
            cred = await db.get(AICredential, config.credential_id)
            if cred is None or cred.user_id != user_id or (config.provider_id and cred.provider_id != config.provider_id):
                return _fail_wait("AI BYOK credential invalid or provider mismatch."), provider_slug, model_id, 0
            try:
                api_key = SecretCipher().decrypt(cred.encrypted_api_key)
                prov = await db.get(AIProvider, config.provider_id)
                if provider_slug == "custom":
                    validated_url = await async_validate_custom_ai_base_url(
                        cred.custom_base_url, provider_slug="custom", resolve_dns=True
                    )
                    base_url = validated_url or ""
                else:
                    base_url = prov.base_url_default if prov else ""
                adapter = build_adapter(provider_slug, api_key=api_key, base_url=base_url)
            except (HTTPException, ValueError, Exception) as exc:
                return _fail_wait(f"AI provider security/config check failed: {exc}"), provider_slug, model_id, 0

        call_result = await adapter.evaluate_setup(
            model_id=model_id,
            system_prompt=system_prompt,
            user_payload_json=compact_json,
            max_output_tokens=min(max(config.max_output_tokens, 1200), 8192),
            timeout_seconds=min(max(config.timeout_seconds, 15), 120),
        )

        est_cost = await estimate_usage_cost_usd(
            db,
            provider_id=config.provider_id,
            model_id=model_id,
            prompt_tokens=call_result.prompt_tokens,
            completion_tokens=call_result.completion_tokens,
            reported_cost_usd=call_result.estimated_cost_usd,
        )

        if not call_result.ok or call_result.parsed_json is None:
            db.add(
                AIUsage(
                    user_id=user_id,
                    broker_account_id=broker_account_id,
                    setup_id=correlation_id,
                    provider_slug=provider_slug,
                    model_id=model_id,
                    prompt_tokens=call_result.prompt_tokens,
                    completion_tokens=call_result.completion_tokens,
                    total_tokens=call_result.total_tokens,
                    estimated_cost_usd=est_cost,
                    latency_ms=call_result.latency_ms,
                    status=call_result.error_code or "ERROR",
                    error_code=call_result.error_code,
                )
            )
            return (
                _fail_wait(f"AI provider error ({call_result.error_code}): {call_result.error_message}. Fail-closed WAIT."),
                provider_slug,
                model_id,
                call_result.latency_ms,
            )

        try:
            validated = FullAIDecisionResponse.model_validate(call_result.parsed_json)
            if validated.symbol.upper() != symbol.upper():
                raise ValueError(f"Symbol mismatch: expected {symbol}, got {validated.symbol}")
            if not validated.timestamp:
                validated.timestamp = now_iso
        except (ValidationError, ValueError) as exc:
            db.add(
                AIUsage(
                    user_id=user_id,
                    broker_account_id=broker_account_id,
                    setup_id=correlation_id,
                    provider_slug=provider_slug,
                    model_id=model_id,
                    prompt_tokens=call_result.prompt_tokens,
                    completion_tokens=call_result.completion_tokens,
                    total_tokens=call_result.total_tokens,
                    estimated_cost_usd=est_cost,
                    latency_ms=call_result.latency_ms,
                    status="SCHEMA_INVALID",
                    error_code="SCHEMA_VALIDATION_FAILED",
                )
            )
            return (
                _fail_wait(f"Full AI response failed strict schema validation: {exc}", "SCHEMA_INVALID"),
                provider_slug,
                model_id,
                call_result.latency_ms,
            )

        db.add(
            AIUsage(
                user_id=user_id,
                broker_account_id=broker_account_id,
                setup_id=correlation_id,
                provider_slug=provider_slug,
                model_id=model_id,
                prompt_tokens=call_result.prompt_tokens,
                completion_tokens=call_result.completion_tokens,
                total_tokens=call_result.total_tokens,
                estimated_cost_usd=est_cost,
                latency_ms=call_result.latency_ms,
                status="SUCCESS",
            )
        )
        await db.flush()
        return validated, provider_slug, model_id, call_result.latency_ms

    async def evaluate_pending_reanalysis(
        self,
        db: AsyncSession,
        *,
        user_id: str,
        broker_account_id: str,
        symbol: str,
        market_context: dict[str, Any],
        correlation_id: str,
        allow_market_execution: bool = False,
        adapter_override: AIProviderAdapter | None = None,
    ) -> tuple[PendingReanalysisResponse, str, str, int]:
        """Run Pending Order Auto Re-Analysis via existing BYOK provider & Token Optimizer."""

        def _fail_wait(reason_msg: str) -> PendingReanalysisResponse:
            return PendingReanalysisResponse(
                action=PendingActionEnum.WAIT,
                thesis_status="VALID",
                confidence=0.0,
                market_bias=MarketBiasEnum.NEUTRAL,
                market_condition=MarketConditionEnum.UNCLEAR,
                proposed_order_type="NONE",
                analysis=FullAIAnalysisBreakdown(invalidation=reason_msg),
                reason=reason_msg,
            )

        cfg_res = await db.execute(select(AIActiveConfig).where(AIActiveConfig.user_id == user_id))
        config = cfg_res.scalar_one_or_none()
        if config is None or (
            adapter_override is None and (not config.provider_id or not config.credential_id or not config.model_id)
        ):
            return _fail_wait("AI not configured for pending re-analysis. Fail-closed WAIT."), "none", "none", 0

        model_id = config.model_id or "custom-model"
        provider_slug = "custom"
        if config.provider_id:
            prov = await db.get(AIProvider, config.provider_id)
            if prov:
                provider_slug = prov.slug

        system_prompt = build_pending_reanalysis_system_prompt(symbol, allow_market_execution=allow_market_execution)
        compact_json = json.dumps(market_context, separators=(",", ":"), sort_keys=True, default=str)
        est_input_tokens = estimate_token_count(system_prompt + compact_json)

        budget = await self.check_budget_limits(
            db,
            user_id=user_id,
            config=config,
            estimated_input_tokens=est_input_tokens,
            max_input_tokens_override=16000,
        )
        if not budget.allowed:
            db.add(
                AIUsage(
                    user_id=user_id,
                    broker_account_id=broker_account_id,
                    setup_id=correlation_id,
                    provider_slug=provider_slug,
                    model_id=model_id,
                    status="BUDGET_BLOCKED",
                    error_code=budget.reason,
                )
            )
            await db.flush()
            return (
                _fail_wait(f"Pending re-analysis blocked by budget guard ({budget.reason})."),
                provider_slug,
                model_id,
                0,
            )

        adapter = adapter_override
        if adapter is None:
            cred = await db.get(AICredential, config.credential_id)
            if cred is None or cred.user_id != user_id or (config.provider_id and cred.provider_id != config.provider_id):
                return _fail_wait("AI credential invalid or provider mismatch."), provider_slug, model_id, 0
            try:
                api_key = SecretCipher().decrypt(cred.encrypted_api_key)
                prov = await db.get(AIProvider, config.provider_id)
                if provider_slug == "custom":
                    validated_url = await async_validate_custom_ai_base_url(
                        cred.custom_base_url, provider_slug="custom", resolve_dns=True
                    )
                    base_url = validated_url or ""
                else:
                    base_url = prov.base_url_default if prov else ""
                adapter = build_adapter(provider_slug, api_key=api_key, base_url=base_url)
            except (HTTPException, ValueError, Exception) as exc:
                return _fail_wait(f"AI provider security/config check failed: {exc}"), provider_slug, model_id, 0

        call_result = await adapter.evaluate_setup(
            model_id=model_id,
            system_prompt=system_prompt,
            user_payload_json=compact_json,
            max_output_tokens=min(max(config.max_output_tokens, 1200), 8192),
            timeout_seconds=min(max(config.timeout_seconds, 15), 120),
        )
        est_cost = await estimate_usage_cost_usd(
            db,
            provider_id=config.provider_id,
            model_id=model_id,
            prompt_tokens=call_result.prompt_tokens,
            completion_tokens=call_result.completion_tokens,
            reported_cost_usd=call_result.estimated_cost_usd,
        )
        if not call_result.ok or call_result.parsed_json is None:
            db.add(
                AIUsage(
                    user_id=user_id,
                    broker_account_id=broker_account_id,
                    setup_id=correlation_id,
                    provider_slug=provider_slug,
                    model_id=model_id,
                    prompt_tokens=call_result.prompt_tokens,
                    completion_tokens=call_result.completion_tokens,
                    total_tokens=call_result.total_tokens,
                    estimated_cost_usd=est_cost,
                    latency_ms=call_result.latency_ms,
                    status=call_result.error_code or "ERROR",
                    error_code=call_result.error_code,
                )
            )
            await db.flush()
            return (
                _fail_wait(f"Pending re-analysis provider error ({call_result.error_code}). Fail-closed WAIT."),
                provider_slug,
                model_id,
                call_result.latency_ms,
            )

        try:
            validated = PendingReanalysisResponse.model_validate(call_result.parsed_json)
        except (ValidationError, ValueError) as exc:
            db.add(
                AIUsage(
                    user_id=user_id,
                    broker_account_id=broker_account_id,
                    setup_id=correlation_id,
                    provider_slug=provider_slug,
                    model_id=model_id,
                    prompt_tokens=call_result.prompt_tokens,
                    completion_tokens=call_result.completion_tokens,
                    total_tokens=call_result.total_tokens,
                    estimated_cost_usd=est_cost,
                    latency_ms=call_result.latency_ms,
                    status="SCHEMA_INVALID",
                    error_code="SCHEMA_VALIDATION_FAILED",
                )
            )
            await db.flush()
            return (
                _fail_wait(f"Pending re-analysis failed schema validation: {exc}"),
                provider_slug,
                model_id,
                call_result.latency_ms,
            )

        db.add(
            AIUsage(
                user_id=user_id,
                broker_account_id=broker_account_id,
                setup_id=correlation_id,
                provider_slug=provider_slug,
                model_id=model_id,
                prompt_tokens=call_result.prompt_tokens,
                completion_tokens=call_result.completion_tokens,
                total_tokens=call_result.total_tokens,
                estimated_cost_usd=est_cost,
                latency_ms=call_result.latency_ms,
                status="SUCCESS",
            )
        )
        await db.flush()
        return validated, provider_slug, model_id, call_result.latency_ms

    async def persist_full_ai_analysis_record(
        self,
        db: AsyncSession,
        *,
        broker_account_id: str,
        trade_cycle_id: str | None,
        setup_id: str,
        correlation_id: str,
        provider_slug: str,
        model_id: str,
        payload_hash: str,
        decision: FullAIDecisionResponse,
        risk_status: str,
        latency_ms: int,
        analysis_mode: str = "FULL_AI_ANALYSIS",
    ) -> AIAnalysis:
        direction = (
            "BUY"
            if decision.decision in (FullAIDecisionEnum.BUY_LIMIT, FullAIDecisionEnum.BUY_NOW)
            else ("SELL" if decision.decision in (FullAIDecisionEnum.SELL_LIMIT, FullAIDecisionEnum.SELL_NOW) else "NONE")
        )
        valid_until_dt = None
        if decision.valid_until:
            try:
                valid_until_dt = datetime.fromisoformat(decision.valid_until.replace("Z", "+00:00"))
            except ValueError:
                valid_until_dt = None

        rec = AIAnalysis(
            broker_account_id=broker_account_id,
            trade_cycle_id=trade_cycle_id,
            setup_id=setup_id,
            correlation_id=correlation_id,
            analysis_mode=analysis_mode,
            symbol=decision.symbol,
            provider_slug=provider_slug,
            model_id=model_id,
            prompt_version=FULL_AI_PROMPT_VERSION if analysis_mode == "FULL_AI_ANALYSIS" else PENDING_REANALYSIS_PROMPT_VERSION,
            schema_version="v2.0.2",
            request_payload_hash=payload_hash,
            decision=decision.decision.value,
            direction=direction,
            setup_valid=decision.decision in (
                FullAIDecisionEnum.BUY_LIMIT,
                FullAIDecisionEnum.SELL_LIMIT,
                FullAIDecisionEnum.BUY_NOW,
                FullAIDecisionEnum.SELL_NOW,
            ),
            confidence_score=decision.confidence,
            market_bias=decision.market_bias.value,
            market_condition=decision.market_condition.value,
            timeframe=decision.timeframe,
            entry_type=decision.entry_type.value,
            risk_status=risk_status,
            entry_assessment_json={
                "order_type": decision.decision.value,
                "entry_price": decision.entry_price,
                "entry_type": decision.entry_type.value,
            },
            stop_loss_json={"price": decision.stop_loss},
            take_profit_json={"price": decision.take_profit},
            risk_reward=decision.risk_reward,
            invalidation_json=[decision.analysis.invalidation] if decision.analysis.invalidation else [],
            warnings_json=[],
            reasoning_summary=decision.reason,
            analysis_details_json=decision.analysis.model_dump(),
            raw_validated_json=decision.model_dump(),
            valid_until=valid_until_dt,
            cache_hit=False,
            latency_ms=latency_ms,
        )
        db.add(rec)
        await db.flush()
        return rec


ai_optimizer = AITokenOptimizerService()
