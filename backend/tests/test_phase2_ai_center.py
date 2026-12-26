"""Phase 2 Automated Tests: AI Center, BYOK masking, Strict Schema, Token Optimizer, Budget Hard Stop, Cache."""

from __future__ import annotations

import pytest
from httpx import AsyncClient
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.optimizer.service import ai_optimizer
from app.ai.providers.base import (
    AIProviderAdapter,
    ConnectionTestResult,
    NormalizedAICallResult,
    NormalizedModelInfo,
)
from app.ai.schemas import AIDecisionEnum, AIDecisionResponse
from app.models.entities import AIActiveConfig, BrokerAccount, User


class FakeAIAdapter(AIProviderAdapter):
    provider_slug = "openai"
    default_base_url = "https://mock.openai.local/v1"

    def __init__(self, mode: str = "APPROVE") -> None:
        super().__init__(api_key="sk-test-fake-key-1234567890")
        self.mode = mode
        self.call_count = 0

    async def test_connection(self, timeout_seconds: int = 10) -> ConnectionTestResult:
        return ConnectionTestResult(ok=True, status="CONNECTED", latency_ms=25, message="Mock OK")

    async def fetch_models(self, timeout_seconds: int = 15) -> tuple[list[NormalizedModelInfo], str]:
        return [
            NormalizedModelInfo(
                model_id="mock-gpt-analyst",
                display_name="Mock GPT Analyst",
                source_type="PROVIDER_API",
                context_window=128000,
                input_price_per_1m=1.0,
                output_price_per_1m=3.0,
                supports_structured_output=True,
            )
        ], "PROVIDER_API"

    async def evaluate_setup(
        self,
        *,
        model_id: str,
        system_prompt: str,
        user_payload_json: str,
        max_output_tokens: int = 350,
        timeout_seconds: int = 15,
    ) -> NormalizedAICallResult:
        self.call_count += 1
        if self.mode == "TIMEOUT":
            return NormalizedAICallResult(
                ok=False, provider_slug="openai", model_id=model_id, error_code="TIMEOUT", error_message="Timeout"
            )
        if self.mode == "RATE_LIMIT":
            return NormalizedAICallResult(
                ok=False, provider_slug="openai", model_id=model_id, error_code="RATE_LIMITED", error_message="429"
            )
        if self.mode == "MALFORMED":
            return NormalizedAICallResult(
                ok=False, provider_slug="openai", model_id=model_id, error_code="MALFORMED_JSON", error_message="Bad JSON"
            )
        if self.mode == "INJECT_LOT":
            return NormalizedAICallResult(
                ok=True,
                provider_slug="openai",
                model_id=model_id,
                prompt_tokens=180,
                completion_tokens=90,
                total_tokens=270,
                parsed_json={
                    "setup_id": "setup_001",
                    "decision": "APPROVE",
                    "direction": "BUY",
                    "setup_valid": True,
                    "confidence_score": 84,
                    "volume": 5.0,  # FORBIDDEN extra field!
                    "entry_assessment": {"order_type": "BUY_LIMIT", "entry_price": 2650.0, "reason": "FVG"},
                    "stop_loss": {"price": 2645.0, "reason": "Below swing"},
                    "take_profit": {"price": 2665.0, "reason": "BSL"},
                    "risk_reward": 3.0,
                    "invalidation": ["Break 2645"],
                    "warnings": [],
                    "reasoning_summary": "Clean bullish CISD + FVG.",
                },
            )
        return NormalizedAICallResult(
            ok=True,
            provider_slug="openai",
            model_id=model_id,
            prompt_tokens=200,
            completion_tokens=110,
            total_tokens=310,
            estimated_cost_usd=0.0008,
            latency_ms=140,
            parsed_json={
                "setup_id": "setup_001",
                "decision": "APPROVE",
                "direction": "BUY",
                "setup_valid": True,
                "confidence_score": 82,
                "entry_assessment": {"order_type": "BUY_LIMIT", "entry_price": 2650.0, "reason": "Discount FVG"},
                "stop_loss": {"price": 2645.0, "reason": "Below swept low"},
                "take_profit": {"price": 2665.0, "reason": "External BSL"},
                "risk_reward": 3.0,
                "invalidation": ["M5 close below 2645"],
                "warnings": ["Check spread before fill"],
                "reasoning_summary": "Aligned H1 bullish structure with M5 sweep, CISD, and discount FVG.",
            },
        )


def test_ai_decision_schema_rejects_null_prices_and_market_order_and_extra_fields():
    # Reject null price on APPROVE
    with pytest.raises(ValidationError):
        AIDecisionResponse.model_validate(
            {
                "setup_id": "setup_null",
                "decision": "APPROVE",
                "direction": "BUY",
                "setup_valid": True,
                "confidence_score": 80,
                "entry_assessment": {"order_type": "BUY_LIMIT", "entry_price": None, "reason": ""},
                "stop_loss": {"price": 2640.0, "reason": ""},
                "take_profit": {"price": 2660.0, "reason": ""},
                "risk_reward": 2.0,
                "invalidation": [],
                "warnings": [],
                "reasoning_summary": "",
            }
        )

    # Reject mismatched order_type (BUY with SELL_LIMIT)
    with pytest.raises(ValidationError):
        AIDecisionResponse.model_validate(
            {
                "setup_id": "setup_mismatch",
                "decision": "APPROVE",
                "direction": "BUY",
                "setup_valid": True,
                "confidence_score": 80,
                "entry_assessment": {"order_type": "SELL_LIMIT", "entry_price": 2650.0, "reason": ""},
                "stop_loss": {"price": 2640.0, "reason": ""},
                "take_profit": {"price": 2660.0, "reason": ""},
                "risk_reward": 2.0,
                "invalidation": [],
                "warnings": [],
                "reasoning_summary": "",
            }
        )

    # Reject AI trying to inject lot/volume
    with pytest.raises(ValidationError):
        AIDecisionResponse.model_validate(
            {
                "setup_id": "setup_lot",
                "decision": "APPROVE",
                "direction": "BUY",
                "setup_valid": True,
                "confidence_score": 80,
                "lot_size": 1.0,
                "entry_assessment": {"order_type": "BUY_LIMIT", "entry_price": 2650.0, "reason": ""},
                "stop_loss": {"price": 2640.0, "reason": ""},
                "take_profit": {"price": 2670.0, "reason": ""},
                "risk_reward": 2.0,
                "invalidation": [],
                "warnings": [],
                "reasoning_summary": "",
            }
        )


@pytest.mark.asyncio
async def test_ai_center_endpoints_mask_api_key(client: AsyncClient):
    await client.post(
        "/api/v1/auth/register",
        json={"email": "ai@dbstrade.com", "password": "StrongPassword!123", "full_name": "AI User"},
    )
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "ai@dbstrade.com", "password": "StrongPassword!123"},
    )
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    provs = await client.get("/api/v1/ai/providers", headers=headers)
    assert provs.status_code == 200
    slugs = {p["slug"] for p in provs.json()}
    assert {"openai", "gemini", "anthropic", "deepseek", "openrouter", "custom"}.issubset(slugs)

    raw_secret = "sk-live-byok-secret-value-99887766"
    created = await client.post(
        "/api/v1/ai/credentials",
        headers=headers,
        json={"provider_slug": "openai", "label": "Personal OpenAI", "api_key": raw_secret},
    )
    assert created.status_code == 201
    assert raw_secret not in created.text
    assert created.json()["key_masked_display"] == "sk-l...7766"

    listed = await client.get("/api/v1/ai/credentials", headers=headers)
    assert listed.status_code == 200
    assert raw_secret not in listed.text


@pytest.mark.asyncio
async def test_optimizer_cache_failures_and_budget_hard_stop(db_session: AsyncSession):
    ai_optimizer.clear_cache()
    user = User(email="opt@dbstrade.test", password_hash="hash", full_name="Opt User")
    db_session.add(user)
    await db_session.flush()
    acct = BrokerAccount(
        user_id=user.id, label="Demo", broker_name="MockBroker", account_number="1001", server_name="Demo-1"
    )
    db_session.add(acct)
    await db_session.flush()
    cfg = AIActiveConfig(
        user_id=user.id,
        model_id="mock-gpt-analyst",
        daily_request_limit=20,
        daily_token_limit=50000,
        monthly_budget_usd=0.0015,
        hard_stop_on_budget=True,
        cache_ttl_seconds=300,
    )
    db_session.add(cfg)
    await db_session.commit()

    setup = {
        "setup_id": "setup_001",
        "symbol": "XAUUSD",
        "mode": "INTRADAY",
        "direction": "BUY",
        "order_type": "BUY_LIMIT",
        "entry_price": 2650.0,
        "stop_loss_price": 2645.0,
        "take_profit_price": 2665.0,
        "risk_reward": 3.0,
        "confluence_score": 85.0,
        "structure_fingerprint": "fp_abc",
        "modules_triggered": ["LIQUIDITY_SWEEP", "CISD", "FVG"],
    }

    # 1. Valid call -> APPROVE, second call -> cache hit (no extra provider call!)
    adapter = FakeAIAdapter("APPROVE")
    res1, hit1 = await ai_optimizer.evaluate_candidate_setup(
        db_session, user_id=user.id, broker_account_id=acct.id, trade_cycle_id=None, setup_dict=setup, adapter_override=adapter
    )
    assert res1.decision == AIDecisionEnum.APPROVE
    assert hit1 is False
    assert adapter.call_count == 1

    res2, hit2 = await ai_optimizer.evaluate_candidate_setup(
        db_session, user_id=user.id, broker_account_id=acct.id, trade_cycle_id=None, setup_dict=setup, adapter_override=adapter
    )
    assert res2.decision == AIDecisionEnum.APPROVE
    assert hit2 is True
    assert adapter.call_count == 1

    # 2. Timeout / malformed / injected lot -> ALWAYS WAIT
    ai_optimizer.clear_cache()
    for bad_mode in ("TIMEOUT", "RATE_LIMIT", "MALFORMED", "INJECT_LOT"):
        res_bad, _ = await ai_optimizer.evaluate_candidate_setup(
            db_session,
            user_id=user.id,
            broker_account_id=acct.id,
            trade_cycle_id=None,
            setup_dict={**setup, "structure_fingerprint": f"fp_{bad_mode}"},
            adapter_override=FakeAIAdapter(bad_mode),
        )
        assert res_bad.decision == AIDecisionEnum.WAIT

    # 3. Budget exceeded hard stop -> WAIT without calling adapter
    cfg.monthly_budget_usd = 0.0005  # Already spent 0.0008
    await db_session.commit()
    adapter_budget = FakeAIAdapter("APPROVE")
    res_b, _ = await ai_optimizer.evaluate_candidate_setup(
        db_session,
        user_id=user.id,
        broker_account_id=acct.id,
        trade_cycle_id=None,
        setup_dict={**setup, "structure_fingerprint": "fp_budget_stop"},
        adapter_override=adapter_budget,
    )
    assert res_b.decision == AIDecisionEnum.WAIT
    assert "MONTHLY_BUDGET_EXCEEDED" in res_b.warnings
    assert adapter_budget.call_count == 0
