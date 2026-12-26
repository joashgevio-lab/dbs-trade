"""AI Token Optimizer, Cost Controller, Setup Cache, and Fail-Closed Decision Orchestrator."""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.adapters.providers import build_adapter
from app.ai.prompts.templates import PROMPT_VERSION, build_system_prompt
from app.ai.providers.base import AIProviderAdapter
from app.ai.schemas import (
    AIDecisionEnum,
    AIDecisionResponse,
    AIDirectionEnum,
    AIEntryAssessment,
    AIOrderTypeEnum,
    AIPriceLevel,
)
from app.core.security import SecretCipher
from app.models.entities import (
    AIActiveConfig,
    AIAnalysis,
    AICredential,
    AIModel,
    AIProvider,
    AIUsage,
)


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
            )
        )
        daily_req, daily_tok = daily_res.one()

        month_res = await db.execute(
            select(func.coalesce(func.sum(AIUsage.estimated_cost_usd), 0.0)).where(
                AIUsage.user_id == user_id,
                AIUsage.created_at >= month_start,
            )
        )
        monthly_cost = float(month_res.scalar_one() or 0.0)

        if estimated_input_tokens > config.max_input_tokens:
            return BudgetStatus(False, "INPUT_TOKEN_LIMIT_EXCEEDED", int(daily_req), int(daily_tok), monthly_cost)
        if int(daily_req) >= config.daily_request_limit:
            return BudgetStatus(False, "DAILY_REQUEST_LIMIT_REACHED", int(daily_req), int(daily_tok), monthly_cost)
        if int(daily_tok) + estimated_input_tokens > config.daily_token_limit:
            return BudgetStatus(False, "DAILY_TOKEN_LIMIT_REACHED", int(daily_req), int(daily_tok), monthly_cost)
        if config.hard_stop_on_budget and monthly_cost >= config.monthly_budget_usd:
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

        # 1. Check cache for identical setup structure (never reuse stale/expired setup across changed structures)
        cache_key = (user_id, f"{setup_id}:{structure_fp}")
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
                return cached_resp, True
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

        # 3. Build provider adapter using decrypted BYOK API key
        adapter = adapter_override
        if adapter is None:
            cred = await db.get(AICredential, config.credential_id)
            if cred is None:
                return make_wait_decision(setup_id, "MISSING_CREDENTIAL", "AI credential not found"), False
            api_key = SecretCipher().decrypt(cred.encrypted_api_key)
            prov = await db.get(AIProvider, config.provider_id)
            base_url = cred.custom_base_url or (prov.base_url_default if prov else "")
            adapter = build_adapter(provider_slug, api_key=api_key, base_url=base_url)

        call_result = await adapter.evaluate_setup(
            model_id=model_id,
            system_prompt=system_prompt,
            user_payload_json=compact_json,
            max_output_tokens=config.max_output_tokens,
            timeout_seconds=config.timeout_seconds,
        )

        # Estimate cost from cached AIModel pricing if available
        est_cost = call_result.estimated_cost_usd
        if config.provider_id and call_result.total_tokens > 0 and est_cost == 0.0:
            m_res = await db.execute(
                select(AIModel).where(
                    AIModel.provider_id == config.provider_id,
                    AIModel.model_id == model_id,
                )
            )
            m_row = m_res.scalar_one_or_none()
            if m_row and m_row.input_price_per_1m is not None and m_row.output_price_per_1m is not None:
                est_cost = round(
                    (call_result.prompt_tokens / 1_000_000.0) * m_row.input_price_per_1m
                    + (call_result.completion_tokens / 1_000_000.0) * m_row.output_price_per_1m,
                    6,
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


ai_optimizer = AITokenOptimizerService()
