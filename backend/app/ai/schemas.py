"""Strict Pydantic schemas for AI Center and AI Decision Response."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator


class AIDecisionEnum(StrEnum):
    APPROVE = "APPROVE"
    REJECT = "REJECT"
    WAIT = "WAIT"


class AIDirectionEnum(StrEnum):
    BUY = "BUY"
    SELL = "SELL"
    NONE = "NONE"


class AIOrderTypeEnum(StrEnum):
    BUY_LIMIT = "BUY_LIMIT"
    SELL_LIMIT = "SELL_LIMIT"
    NONE = "NONE"


class AIEntryAssessment(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    order_type: AIOrderTypeEnum
    entry_price: float | None = Field(default=None, gt=0)
    reason: str = Field(default="", max_length=400)


class AIPriceLevel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    price: float | None = Field(default=None, gt=0)
    reason: str = Field(default="", max_length=400)


class AIDecisionResponse(BaseModel):
    """Strict validated schema for AI trading setup confirmation.

    Notice `extra='forbid'`: AI cannot inject volume/lot fields or bypass Risk Engine.
    """

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    setup_id: str = Field(min_length=4, max_length=64)
    decision: AIDecisionEnum
    direction: AIDirectionEnum
    setup_valid: bool
    confidence_score: float = Field(ge=0.0, le=100.0)
    entry_assessment: AIEntryAssessment
    stop_loss: AIPriceLevel
    take_profit: AIPriceLevel
    risk_reward: float | None = Field(default=None, ge=0.0, le=50.0)
    invalidation: list[str] = Field(default_factory=list, max_length=10)
    warnings: list[str] = Field(default_factory=list, max_length=10)
    reasoning_summary: str = Field(default="", max_length=800)

    @model_validator(mode="after")
    def validate_cross_field_consistency(self) -> AIDecisionResponse:
        if self.decision == AIDecisionEnum.APPROVE:
            if not self.setup_valid:
                raise ValueError("APPROVE decision requires setup_valid=true")
            if self.direction == AIDirectionEnum.NONE:
                raise ValueError("APPROVE decision requires BUY or SELL direction")
            if self.direction == AIDirectionEnum.BUY and self.entry_assessment.order_type != AIOrderTypeEnum.BUY_LIMIT:
                raise ValueError("BUY direction must use BUY_LIMIT order_type (no market orders)")
            if self.direction == AIDirectionEnum.SELL and self.entry_assessment.order_type != AIOrderTypeEnum.SELL_LIMIT:
                raise ValueError("SELL direction must use SELL_LIMIT order_type (no market orders)")
            if (
                self.entry_assessment.entry_price is None
                or self.stop_loss.price is None
                or self.take_profit.price is None
            ):
                raise ValueError("APPROVE decision cannot have null entry, stop_loss, or take_profit prices")

            entry = self.entry_assessment.entry_price
            sl = self.stop_loss.price
            tp = self.take_profit.price
            if self.direction == AIDirectionEnum.BUY and not (sl < entry < tp):
                raise ValueError("BUY_LIMIT requires stop_loss < entry_price < take_profit")
            if self.direction == AIDirectionEnum.SELL and not (tp < entry < sl):
                raise ValueError("SELL_LIMIT requires take_profit < entry_price < stop_loss")

            computed_rr = abs(tp - entry) / abs(entry - sl)
            if computed_rr > 50.0:
                raise ValueError("Computed risk_reward exceeds maximum 50.0")
            if self.risk_reward is not None and abs(self.risk_reward - computed_rr) > max(0.35, computed_rr * 0.25):
                raise ValueError("Reported risk_reward is inconsistent with entry/SL/TP prices")
            self.risk_reward = round(computed_rr, 3)
        return self


# --- AI Center REST API DTOs ---
class AIProviderOut(BaseModel):
    id: str
    slug: str
    display_name: str
    base_url_default: str
    supports_dynamic_catalog: bool
    supports_structured_output: bool
    docs_url: str | None


class AICredentialCreate(BaseModel):
    provider_slug: str = Field(min_length=2, max_length=32)
    label: str = Field(min_length=2, max_length=120)
    api_key: str = Field(min_length=8, max_length=512)
    custom_base_url: str | None = Field(default=None, max_length=255)


class AICredentialOut(BaseModel):
    id: str
    provider_slug: str
    provider_name: str
    label: str
    key_masked_display: str
    custom_base_url: str | None
    is_valid: bool
    last_tested_at: datetime | None
    last_test_status: str | None
    last_test_latency_ms: int | None


class AITestConnectionRequest(BaseModel):
    credential_id: str


class AITestConnectionResponse(BaseModel):
    credential_id: str
    provider_slug: str
    ok: bool
    status: str
    latency_ms: int
    message: str


class AIModelOut(BaseModel):
    id: str
    provider_slug: str
    model_id: str
    display_name: str
    source_type: str
    context_window: int | None
    max_output_tokens: int | None
    input_price_per_1m: float | None
    output_price_per_1m: float | None
    supports_structured_output: bool
    supports_json_mode: bool
    is_available: bool
    last_synced_at: datetime


class AIModelsRefreshRequest(BaseModel):
    provider_slug: str
    credential_id: str | None = None


class AIActiveConfigUpdate(BaseModel):
    provider_slug: str | None = None
    credential_id: str | None = None
    model_id: str | None = Field(default=None, max_length=128)
    fallback_enabled: bool = False
    fallback_provider_slug: str | None = None
    fallback_model_id: str | None = Field(default=None, max_length=128)
    max_input_tokens: int = Field(default=8000, ge=300, le=16000)
    max_output_tokens: int = Field(default=1200, ge=150, le=8192)
    timeout_seconds: int = Field(default=45, ge=5, le=120)
    daily_request_limit: int = Field(default=100, ge=0, le=100_000)
    daily_token_limit: int | None = Field(default=None, ge=0, le=50_000_000)
    monthly_budget_usd: float = Field(default=10.0, ge=0.1, le=10000.0)
    hard_stop_on_budget: bool = True
    cache_ttl_seconds: int = Field(default=300, ge=0, le=3600)

    @model_validator(mode="after")
    def validate_safe_model_ids(self) -> AIActiveConfigUpdate:
        import re

        pat = re.compile(r"^[A-Za-z0-9._:/-]{1,128}$")
        for fld in (self.model_id, self.fallback_model_id):
            if fld is not None and fld.strip():
                v = fld.strip()
                if not pat.match(v) or ".." in v:
                    raise ValueError("model_id contains forbidden characters or path traversal")
        return self


class AIActiveConfigOut(BaseModel):
    provider_slug: str | None
    credential_id: str | None
    model_id: str | None
    fallback_enabled: bool
    max_input_tokens: int
    max_output_tokens: int
    timeout_seconds: int
    daily_request_limit: int
    daily_token_limit: int
    monthly_budget_usd: float
    hard_stop_on_budget: bool
    cache_ttl_seconds: int
    metadata: dict[str, Any] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# v2.0.2 FULL AI ANALYSIS MODE & PENDING ORDER RE-ANALYSIS SCHEMAS
# ---------------------------------------------------------------------------
class FullAIDecisionEnum(StrEnum):
    BUY_LIMIT = "BUY_LIMIT"
    SELL_LIMIT = "SELL_LIMIT"
    BUY_NOW = "BUY_NOW"
    SELL_NOW = "SELL_NOW"
    WAIT = "WAIT"
    NO_TRADE = "NO_TRADE"


class MarketBiasEnum(StrEnum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    NEUTRAL = "NEUTRAL"
    SIDEWAYS = "SIDEWAYS"


class MarketConditionEnum(StrEnum):
    TRENDING = "TRENDING"
    RANGING = "RANGING"
    VOLATILE = "VOLATILE"
    COMPRESSED = "COMPRESSED"
    EXPANSION = "EXPANSION"
    UNCLEAR = "UNCLEAR"


class EntryTypeEnum(StrEnum):
    LIMIT = "LIMIT"
    MARKET = "MARKET"
    NONE = "NONE"


class PendingActionEnum(StrEnum):
    KEEP_PENDING = "KEEP_PENDING"
    MODIFY_PENDING = "MODIFY_PENDING"
    CANCEL_PENDING = "CANCEL_PENDING"
    REPLACE_PENDING = "REPLACE_PENDING"
    EXECUTE_MARKET = "EXECUTE_MARKET"
    WAIT = "WAIT"
    NO_TRADE = "NO_TRADE"


class FullAIAnalysisBreakdown(BaseModel):
    model_config = ConfigDict(extra="ignore")

    market_structure: str = Field(default="", max_length=600)
    liquidity: str = Field(default="", max_length=600)
    smc: str = Field(default="", max_length=600)
    ict: str = Field(default="", max_length=600)
    cisd: str = Field(default="", max_length=600)
    fvg: str = Field(default="", max_length=600)
    multi_timeframe: str = Field(default="", max_length=600)
    volatility: str = Field(default="", max_length=600)
    invalidation: str = Field(default="", max_length=600)

    @model_validator(mode="before")
    @classmethod
    def sanitize_breakdown_strings(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return {}
        out: dict[str, Any] = {}
        for k, v in data.items():
            if v is None:
                out[k] = ""
            elif isinstance(v, str):
                out[k] = v[:600]
            else:
                out[k] = str(v)[:600]
        return out


_CONDITION_ALIASES = {
    "COMPRESSION": "COMPRESSED",
    "CHOPPY": "RANGING",
    "CONSOLIDATION": "RANGING",
    "CONSOLIDATING": "RANGING",
    "SIDEWAYS": "RANGING",
    "HIGH_VOLATILITY": "VOLATILE",
    "UNKNOWN": "UNCLEAR",
}


def _normalize_market_condition(val: Any) -> Any:
    if isinstance(val, str):
        u = val.strip().upper().replace(" ", "_").replace("-", "_")
        return _CONDITION_ALIASES.get(u, u)
    return val


def _normalize_market_bias(val: Any) -> Any:
    if isinstance(val, str):
        u = val.strip().upper()
        if u in ("BULL", "UP", "LONG"):
            return "BULLISH"
        if u in ("BEAR", "DOWN", "SHORT"):
            return "BEARISH"
        return u
    return val


def _nullify_nonpositive_prices(d: dict[str, Any], keys: tuple[str, ...]) -> None:
    for k in keys:
        if k in d:
            v = d[k]
            if v in ("", None, 0, 0.0, "0", "0.0", "null", "NONE", "N/A"):
                d[k] = None
            elif isinstance(v, (int, float)) and v <= 0:
                d[k] = None


class FullAIDecisionResponse(BaseModel):
    """Strict validated output schema for DBS TRADE v2.0.2 FULL AI ANALYSIS MODE.

    `extra='forbid'` prevents AI from injecting lot/volume or bypassing Risk Engine.
    """

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    mode: str = Field(default="FULL_AI_ANALYSIS", pattern="^FULL_AI_ANALYSIS$")
    symbol: str = Field(min_length=3, max_length=32)
    decision: FullAIDecisionEnum
    confidence: float = Field(ge=0.0, le=100.0)
    market_bias: MarketBiasEnum
    market_condition: MarketConditionEnum
    timeframe: str = Field(pattern="^(M1|M5|M15|M30|H1|H4|D1)$")
    entry_type: EntryTypeEnum
    entry_price: float | None = Field(default=None, gt=0)
    stop_loss: float | None = Field(default=None, gt=0)
    take_profit: float | None = Field(default=None, gt=0)
    risk_reward: float | None = Field(default=None, ge=0.0, le=50.0)
    analysis: FullAIAnalysisBreakdown = Field(default_factory=FullAIAnalysisBreakdown)
    reason: str = Field(default="", max_length=1000)
    risk_status: str = Field(default="PENDING_VALIDATION", max_length=32)
    timestamp: str = Field(default="", max_length=64)
    valid_until: str = Field(default="", max_length=64)

    @model_validator(mode="before")
    @classmethod
    def normalize_full_ai_llm_quirks(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        d = dict(data)
        if isinstance(d.get("decision"), str):
            d["decision"] = d["decision"].strip().upper()
        if isinstance(d.get("timeframe"), str):
            d["timeframe"] = d["timeframe"].strip().upper()
        if isinstance(d.get("entry_type"), str):
            d["entry_type"] = d["entry_type"].strip().upper()
        if "market_bias" in d:
            d["market_bias"] = _normalize_market_bias(d["market_bias"])
        if "market_condition" in d:
            d["market_condition"] = _normalize_market_condition(d["market_condition"])
        if isinstance(d.get("reason"), str) and len(d["reason"]) > 1000:
            d["reason"] = d["reason"][:1000]
        if d.get("decision") in ("WAIT", "NO_TRADE"):
            _nullify_nonpositive_prices(d, ("entry_price", "stop_loss", "take_profit", "risk_reward"))
            d["entry_type"] = "NONE"
        return d

    @model_validator(mode="after")
    def validate_full_ai_consistency(self) -> FullAIDecisionResponse:
        actionable = {
            FullAIDecisionEnum.BUY_LIMIT,
            FullAIDecisionEnum.SELL_LIMIT,
            FullAIDecisionEnum.BUY_NOW,
            FullAIDecisionEnum.SELL_NOW,
        }
        if self.decision in actionable:
            is_limit = self.decision in (FullAIDecisionEnum.BUY_LIMIT, FullAIDecisionEnum.SELL_LIMIT)
            expected_type = EntryTypeEnum.LIMIT if is_limit else EntryTypeEnum.MARKET
            if self.entry_type != expected_type:
                raise ValueError(f"{self.decision.value} requires entry_type={expected_type.value}")
            if self.entry_price is None or self.stop_loss is None or self.take_profit is None:
                raise ValueError(f"{self.decision.value} requires non-null positive entry_price, stop_loss, take_profit")

            is_buy = self.decision in (FullAIDecisionEnum.BUY_LIMIT, FullAIDecisionEnum.BUY_NOW)
            if is_buy and not (self.stop_loss < self.entry_price < self.take_profit):
                raise ValueError(f"{self.decision.value} requires stop_loss < entry_price < take_profit")
            if not is_buy and not (self.take_profit < self.entry_price < self.stop_loss):
                raise ValueError(f"{self.decision.value} requires take_profit < entry_price < stop_loss")

            computed_rr = abs(self.take_profit - self.entry_price) / abs(self.entry_price - self.stop_loss)
            if computed_rr > 50.0:
                raise ValueError("Computed risk_reward exceeds maximum 50.0")
            if self.risk_reward is not None and self.risk_reward != 0 and abs(self.risk_reward - computed_rr) > max(0.35, computed_rr * 0.25):
                raise ValueError("Reported risk_reward is inconsistent with entry/SL/TP prices")
            self.risk_reward = round(computed_rr, 3)
        else:
            self.entry_type = EntryTypeEnum.NONE
        return self


class PendingReanalysisResponse(BaseModel):
    """Strict validated output schema for Pending Order Auto Re-Analysis (v2.0.2)."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    action: PendingActionEnum
    thesis_status: str = Field(pattern="^(VALID|WEAKENED|INVALIDATED)$")
    confidence: float = Field(ge=0.0, le=100.0)
    market_bias: MarketBiasEnum
    market_condition: MarketConditionEnum
    proposed_order_type: str = Field(
        default="NONE", pattern="^(BUY_LIMIT|SELL_LIMIT|BUY_NOW|SELL_NOW|NONE)$"
    )
    proposed_entry_price: float | None = Field(default=None, gt=0)
    proposed_stop_loss: float | None = Field(default=None, gt=0)
    proposed_take_profit: float | None = Field(default=None, gt=0)
    proposed_risk_reward: float | None = Field(default=None, ge=0.0, le=50.0)
    analysis: FullAIAnalysisBreakdown = Field(default_factory=FullAIAnalysisBreakdown)
    reason: str = Field(default="", max_length=1000)
    invalidation_reason: str = Field(default="", max_length=400)

    @model_validator(mode="after")
    def validate_pending_action(self) -> PendingReanalysisResponse:
        if self.action in (
            PendingActionEnum.MODIFY_PENDING,
            PendingActionEnum.REPLACE_PENDING,
            PendingActionEnum.EXECUTE_MARKET,
        ):
            if (
                self.proposed_entry_price is None
                or self.proposed_stop_loss is None
                or self.proposed_take_profit is None
            ):
                raise ValueError(f"{self.action.value} requires proposed_entry_price, proposed_stop_loss, proposed_take_profit")
            if self.action == PendingActionEnum.EXECUTE_MARKET and self.proposed_order_type not in ("BUY_NOW", "SELL_NOW"):
                raise ValueError("EXECUTE_MARKET requires proposed_order_type BUY_NOW or SELL_NOW")
            if self.action in (PendingActionEnum.MODIFY_PENDING, PendingActionEnum.REPLACE_PENDING) and self.proposed_order_type not in ("BUY_LIMIT", "SELL_LIMIT"):
                raise ValueError(f"{self.action.value} requires proposed_order_type BUY_LIMIT or SELL_LIMIT")
            is_buy = self.proposed_order_type in ("BUY_LIMIT", "BUY_NOW")
            if is_buy and not (self.proposed_stop_loss < self.proposed_entry_price < self.proposed_take_profit):
                raise ValueError("BUY action requires stop_loss < entry_price < take_profit")
            if not is_buy and not (self.proposed_take_profit < self.proposed_entry_price < self.proposed_stop_loss):
                raise ValueError("SELL action requires take_profit < entry_price < stop_loss")
            computed_rr = abs(self.proposed_take_profit - self.proposed_entry_price) / abs(
                self.proposed_entry_price - self.proposed_stop_loss
            )
            if self.proposed_risk_reward is None or self.proposed_risk_reward == 0:
                self.proposed_risk_reward = round(computed_rr, 3)
            elif abs(self.proposed_risk_reward - computed_rr) > max(0.35, computed_rr * 0.25):
                raise ValueError("proposed_risk_reward inconsistent with proposed prices")
        return self


class FullAICustomPlaybook(BaseModel):
    """User-configurable Full-AI / Dual-AI (AI 1) trading analysis playbook.

    Strictly governs strategy style, session rules, SL/TP distance preference, and custom SOP notes.
    Cannot weaken JSON schema validation, Risk Engine checks, or Single Active Trade Cycle Lock.
    """

    preset: str = Field(
        default="INSTITUTIONAL_STRICT",
        pattern="^(INSTITUTIONAL_STRICT|BALANCED_SMC|AGGRESSIVE_SCALPING|ASIA_RANGE_REVERSAL|CUSTOM)$",
    )
    enabled: bool = False
    pure_custom_prompt: bool = False
    require_htf_alignment: bool = True
    allow_asia_session: bool = False
    min_adx: float = Field(default=15.0, ge=0.0, le=60.0)
    min_sl_tp_distance_usd: float = Field(default=0.0, ge=0.0, le=25.0)
    target_min_rr: float = Field(default=0.0, ge=0.0, le=10.0)
    apply_to_dual_ai: bool = True
    custom_instructions: str = Field(default="", max_length=8000)

    @model_validator(mode="before")
    @classmethod
    def sanitize_playbook_inputs(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        d = dict(data)
        if isinstance(d.get("preset"), str):
            d["preset"] = d["preset"].strip().upper()
        if isinstance(d.get("custom_instructions"), str):
            # Strip non-printable control chars except newline/tab
            cleaned = "".join(
                ch for ch in d["custom_instructions"] if ch in ("\n", "\t") or ord(ch) >= 32
            ).strip()
            d["custom_instructions"] = cleaned[:8000]
        return d


def default_full_ai_playbook_dict() -> dict[str, Any]:
    return FullAICustomPlaybook().model_dump()


def normalize_full_ai_playbook(raw: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return default_full_ai_playbook_dict()
    try:
        return FullAICustomPlaybook.model_validate(raw).model_dump()
    except Exception:
        return default_full_ai_playbook_dict()


class FullAIModeConfigUpdate(BaseModel):
    account_id: str | None = None
    ai_enabled: bool = True
    ai_operating_mode: str | None = Field(default=None, pattern="^(STANDARD|FULL_AI|HYBRID|DUAL_AI)$")
    full_ai_mode_enabled: bool = False
    market_execution_enabled: bool = False
    confirm_live_market_execution: bool = False
    confirmation_phrase: str = ""
    max_pending_modifications: int = Field(default=3, ge=0, le=10)
    pending_reanalysis_cooldown_sec: int = Field(default=120, ge=30, le=3600)
    max_market_slippage_points: float = Field(default=25.0, gt=0.0, le=1000.0)
    min_confidence: float = Field(default=65.0, ge=0.0, le=100.0)
    custom_playbook: FullAICustomPlaybook | None = None


# ---------------------------------------------------------------------------
# DBS TRADE v2.1.0 — Dual-AI Institutional Trading Intelligence Schemas
# ---------------------------------------------------------------------------
class DualAIExecutionModeEnum(StrEnum):
    ANALYSIS_ONLY = "ANALYSIS_ONLY"
    MANUAL_APPROVAL = "MANUAL_APPROVAL"
    AUTOMATIC = "AUTOMATIC"


class DualAI1DirectionEnum(StrEnum):
    BUY = "BUY"
    SELL = "SELL"
    NO_TRADE = "NO_TRADE"


class DualAI2BlindBiasEnum(StrEnum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    NEUTRAL = "NEUTRAL"
    DANGEROUS = "DANGEROUS"


class DualAI2VerdictEnum(StrEnum):
    APPROVE = "APPROVE"
    REJECT = "REJECT"
    WAIT = "WAIT"
    CONFLICT = "CONFLICT"


class DualAI1Proposal(BaseModel):
    """Strict validated output schema for AI 1 (Primary Market Analyst)."""

    model_config = ConfigDict(extra="ignore", allow_inf_nan=False)

    symbol: str = Field(min_length=3, max_length=32)
    timeframe: str = Field(default="M5", pattern="^(M1|M5|M15|M30|H1|H4|D1)$")
    direction: DualAI1DirectionEnum
    order_type: str = Field(default="NONE", pattern="^(BUY_NOW|SELL_NOW|BUY_LIMIT|SELL_LIMIT|NONE)$")
    entry_price: float | None = Field(default=None, gt=0)
    entry_zone_low: float | None = Field(default=None, gt=0)
    entry_zone_high: float | None = Field(default=None, gt=0)
    stop_loss: float | None = Field(default=None, gt=0)
    take_profit_1: float | None = Field(default=None, gt=0)
    take_profit_2: float | None = Field(default=None, gt=0)
    take_profit_3: float | None = Field(default=None, gt=0)
    risk_reward: float | None = Field(default=None, ge=0.0, le=50.0)
    confidence: float = Field(ge=0.0, le=100.0)
    market_bias: MarketBiasEnum = MarketBiasEnum.NEUTRAL
    market_condition: MarketConditionEnum = MarketConditionEnum.UNCLEAR
    analysis: FullAIAnalysisBreakdown = Field(default_factory=FullAIAnalysisBreakdown)
    technical_reason: str = Field(default="", max_length=1200)
    invalidation: str = Field(default="", max_length=500)
    signal_ttl_seconds: int = Field(default=300, ge=30, le=3600)

    @model_validator(mode="before")
    @classmethod
    def normalize_ai1_llm_quirks(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        d = dict(data)
        if isinstance(d.get("direction"), str):
            d["direction"] = d["direction"].strip().upper().replace(" ", "_")
        if isinstance(d.get("order_type"), str):
            d["order_type"] = d["order_type"].strip().upper().replace(" ", "_")
        if isinstance(d.get("timeframe"), str):
            d["timeframe"] = d["timeframe"].strip().upper()
        if "market_bias" in d:
            d["market_bias"] = _normalize_market_bias(d["market_bias"])
        if "market_condition" in d:
            d["market_condition"] = _normalize_market_condition(d["market_condition"])
        if isinstance(d.get("technical_reason"), str):
            d["technical_reason"] = d["technical_reason"][:1200]
        if isinstance(d.get("invalidation"), str):
            d["invalidation"] = d["invalidation"][:500]
        # Optional non-critical price fields that LLMs emit as 0/"" when unused
        _nullify_nonpositive_prices(d, ("entry_zone_low", "entry_zone_high", "take_profit_2", "take_profit_3"))
        if d.get("direction") == "NO_TRADE":
            _nullify_nonpositive_prices(d, ("entry_price", "stop_loss", "take_profit_1", "risk_reward"))
            d["order_type"] = "NONE"
        return d

    @model_validator(mode="after")
    def validate_ai1_geometry(self) -> DualAI1Proposal:
        if self.direction == DualAI1DirectionEnum.NO_TRADE:
            self.order_type = "NONE"
            return self

        if self.direction == DualAI1DirectionEnum.BUY and self.order_type not in ("BUY_NOW", "BUY_LIMIT"):
            raise ValueError(f"BUY direction requires order_type BUY_NOW or BUY_LIMIT, got {self.order_type}")
        if self.direction == DualAI1DirectionEnum.SELL and self.order_type not in ("SELL_NOW", "SELL_LIMIT"):
            raise ValueError(f"SELL direction requires order_type SELL_NOW or SELL_LIMIT, got {self.order_type}")

        if self.entry_price is None or self.stop_loss is None or self.take_profit_1 is None:
            raise ValueError(f"{self.direction.value} requires positive entry_price, stop_loss, take_profit_1")

        if self.direction == DualAI1DirectionEnum.BUY:
            if not (self.stop_loss < self.entry_price < self.take_profit_1):
                raise ValueError("BUY requires stop_loss < entry_price < take_profit_1")
            if self.take_profit_2 is not None and self.take_profit_2 <= self.take_profit_1:
                self.take_profit_2 = None
            if self.take_profit_3 is not None and (
                self.take_profit_2 is None or self.take_profit_3 <= self.take_profit_2
            ):
                self.take_profit_3 = None
        else:
            if not (self.take_profit_1 < self.entry_price < self.stop_loss):
                raise ValueError("SELL requires take_profit_1 < entry_price < stop_loss")
            if self.take_profit_2 is not None and self.take_profit_2 >= self.take_profit_1:
                self.take_profit_2 = None
            if self.take_profit_3 is not None and (
                self.take_profit_2 is None or self.take_profit_3 >= self.take_profit_2
            ):
                self.take_profit_3 = None

        computed_rr = abs(self.take_profit_1 - self.entry_price) / abs(self.entry_price - self.stop_loss)
        if computed_rr > 50.0:
            raise ValueError("Computed risk_reward exceeds maximum 50.0")
        if self.risk_reward is not None and self.risk_reward != 0 and abs(self.risk_reward - computed_rr) > max(0.35, computed_rr * 0.25):
            raise ValueError("AI 1 reported risk_reward is inconsistent with entry/SL/TP1 prices")
        self.risk_reward = round(computed_rr, 3)
        return self


class DualAI2BlindRead(BaseModel):
    """Strict validated output schema for AI 2 Stage 1 (Independent Blind Market Analysis)."""

    model_config = ConfigDict(extra="ignore", allow_inf_nan=False)

    symbol: str = Field(min_length=3, max_length=32)
    timeframe: str = Field(default="M5", pattern="^(M1|M5|M15|M30|H1|H4|D1)$")
    independent_bias: DualAI2BlindBiasEnum
    tradable: bool
    confidence: float = Field(ge=0.0, le=100.0)
    structure_summary: str = Field(default="", max_length=800)
    key_levels: list[str] = Field(default_factory=list, max_length=10)
    trap_or_reversal_risk: str = Field(default="", max_length=600)
    recommended_stance: str = Field(
        default="WAIT", pattern="^(LOOK_FOR_BUY|LOOK_FOR_SELL|WAIT|AVOID_MARKET)$"
    )

    @model_validator(mode="before")
    @classmethod
    def normalize_ai2_blind_quirks(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        d = dict(data)
        if isinstance(d.get("independent_bias"), str):
            b = d["independent_bias"].strip().upper()
            d["independent_bias"] = {"BULL": "BULLISH", "BEAR": "BEARISH", "SIDEWAYS": "NEUTRAL"}.get(b, b)
        if isinstance(d.get("timeframe"), str):
            d["timeframe"] = d["timeframe"].strip().upper()
        if isinstance(d.get("recommended_stance"), str):
            d["recommended_stance"] = d["recommended_stance"].strip().upper().replace(" ", "_")
        if isinstance(d.get("structure_summary"), str):
            d["structure_summary"] = d["structure_summary"][:800]
        if isinstance(d.get("trap_or_reversal_risk"), str):
            d["trap_or_reversal_risk"] = d["trap_or_reversal_risk"][:600]
        if isinstance(d.get("key_levels"), list):
            d["key_levels"] = [str(x)[:120] for x in d["key_levels"][:10]]
        return d


class DualAI2CritiqueVerdict(BaseModel):
    """Strict validated output schema for AI 2 Stage 2 (Adversarial Validation & Critique of AI 1)."""

    model_config = ConfigDict(extra="ignore", allow_inf_nan=False)

    verdict: DualAI2VerdictEnum
    direction_agreed: bool
    confidence: float = Field(ge=0.0, le=100.0)
    entry_sl_tp_valid: bool = False
    critique: str = Field(default="", max_length=1200)
    differences: list[str] = Field(default_factory=list, max_length=12)
    risk_flags: list[str] = Field(default_factory=list, max_length=12)

    @model_validator(mode="before")
    @classmethod
    def normalize_ai2_critique_quirks(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        d = dict(data)
        if isinstance(d.get("verdict"), str):
            d["verdict"] = d["verdict"].strip().upper()
        if isinstance(d.get("critique"), str):
            d["critique"] = d["critique"][:1200]
        if isinstance(d.get("differences"), list):
            d["differences"] = [str(x)[:200] for x in d["differences"][:12]]
        if isinstance(d.get("risk_flags"), list):
            d["risk_flags"] = [str(x)[:200] for x in d["risk_flags"][:12]]
        return d

    @model_validator(mode="after")
    def validate_verdict_consistency(self) -> DualAI2CritiqueVerdict:
        if self.verdict == DualAI2VerdictEnum.APPROVE:
            if not self.direction_agreed:
                raise ValueError("AI 2 APPROVE verdict requires direction_agreed=true")
            if not self.entry_sl_tp_valid:
                raise ValueError("AI 2 APPROVE verdict requires entry_sl_tp_valid=true")
        return self


class DualAIConfigUpdate(BaseModel):
    account_id: str | None = None
    ai_enabled: bool = True
    activate_dual_ai_mode: bool = True
    execution_mode: str = Field(default="ANALYSIS_ONLY", pattern="^(ANALYSIS_ONLY|MANUAL_APPROVAL|AUTOMATIC)$")
    market_execution_enabled: bool = False
    confirm_live_market_execution: bool = False
    confirmation_phrase: str = ""
    scanner_prefilter: bool = False
    auto_reanalysis: bool = True
    timeout_sec: int = Field(default=45, ge=10, le=120)
    max_retries: int = Field(default=1, ge=0, le=3)
    signal_ttl_sec: int = Field(default=300, ge=60, le=1800)
    min_confidence: float = Field(default=65.0, ge=0.0, le=100.0)
    max_price_drift_points: float = Field(default=150.0, ge=10.0, le=2000.0)
    ai1_credential_id: str | None = None
    ai1_model_id: str | None = Field(default=None, max_length=128)
    ai2_credential_id: str | None = None
    ai2_model_id: str | None = Field(default=None, max_length=128)

    @model_validator(mode="after")
    def validate_safe_dual_model_ids(self) -> DualAIConfigUpdate:
        import re

        pat = re.compile(r"^[A-Za-z0-9._:/-]{1,128}$")
        for fld in (self.ai1_model_id, self.ai2_model_id):
            if fld is not None and fld.strip():
                v = fld.strip()
                if not pat.match(v) or ".." in v:
                    raise ValueError("model_id contains forbidden characters or path traversal")
        return self
