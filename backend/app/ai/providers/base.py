"""Unified AI Provider Adapter interface and normalized DTOs."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class NormalizedModelInfo:
    model_id: str
    display_name: str
    source_type: str  # PROVIDER_API | DOCUMENTED_STATIC
    context_window: int | None = None
    max_output_tokens: int | None = None
    input_price_per_1m: float | None = None
    output_price_per_1m: float | None = None
    supports_structured_output: bool = False
    supports_json_mode: bool = True
    is_available: bool = True
    capabilities: dict[str, Any] = field(default_factory=dict)


@dataclass
class NormalizedAICallResult:
    ok: bool
    provider_slug: str
    model_id: str
    raw_text: str = ""
    parsed_json: dict[str, Any] | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float = 0.0
    cost_is_estimated: bool = True
    latency_ms: int = 0
    error_code: str | None = None
    error_message: str | None = None


@dataclass
class ConnectionTestResult:
    ok: bool
    status: str
    latency_ms: int
    message: str


class AIProviderAdapter(ABC):
    provider_slug: str
    default_base_url: str

    def __init__(self, api_key: str, base_url: str | None = None) -> None:
        self.api_key = api_key
        self.base_url = (base_url or self.default_base_url).rstrip("/")

    @abstractmethod
    async def test_connection(self, timeout_seconds: int = 10) -> ConnectionTestResult:
        """Validate API key and endpoint connectivity."""

    @abstractmethod
    async def fetch_models(self, timeout_seconds: int = 15) -> tuple[list[NormalizedModelInfo], str]:
        """Fetch live model catalog from provider API. Returns (models, source_type)."""

    @abstractmethod
    async def evaluate_setup(
        self,
        *,
        model_id: str,
        system_prompt: str,
        user_payload_json: str,
        max_output_tokens: int = 350,
        timeout_seconds: int = 15,
    ) -> NormalizedAICallResult:
        """Call provider to evaluate a compact trading setup and return normalized JSON result."""
