"""Concrete AI Provider Adapters for OpenAI, Gemini, Anthropic, DeepSeek, OpenRouter, and Custom OpenAI-Compatible."""

from __future__ import annotations

import json
import math
import re
import time
from typing import Any

import httpx

from app.ai.providers.base import (
    AIProviderAdapter,
    ConnectionTestResult,
    NormalizedAICallResult,
    NormalizedModelInfo,
)
from app.core.logging import redact_string

_VALID_MODEL_ID_RE = re.compile(r"^[A-Za-z0-9._:/-]{1,128}$")
_NON_CHAT_MODEL_MARKERS = (
    "dall-e",
    "whisper",
    "tts-",
    "text-embedding",
    "embedding",
    "omni-moderation",
    "moderation",
    "babbage",
    "davinci",
    "realtime",
    "audio-preview",
    "transcribe",
    "image-generation",
    "sora",
)


def _reject_non_finite_constant(token: str) -> Any:
    raise ValueError(f"Non-finite JSON constant rejected: {token}")


def _is_chat_capable_model(model_id: str) -> bool:
    low = model_id.strip().lower()
    return bool(low) and not any(m in low for m in _NON_CHAT_MODEL_MARKERS)


def _safe_price_per_1m(raw_val: Any) -> float | None:
    try:
        val = float(raw_val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(val) or val < 0.0:
        # Reject OpenRouter variable/negative "-1" sentinels (AI-002)
        return None
    return round(val * 1_000_000.0, 6)


def _extract_json_object(text: str) -> dict[str, Any] | None:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if len(lines) >= 3:
            cleaned = "\n".join(lines[1:-1]).strip()
    try:
        parsed = json.loads(cleaned, parse_constant=_reject_non_finite_constant)
        return parsed if isinstance(parsed, dict) else None
    except (json.JSONDecodeError, ValueError):
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end > start:
            try:
                parsed = json.loads(cleaned[start : end + 1], parse_constant=_reject_non_finite_constant)
                return parsed if isinstance(parsed, dict) else None
            except (json.JSONDecodeError, ValueError):
                return None
        return None


def _estimate_cost(
    prompt_tokens: int,
    completion_tokens: int,
    input_price_per_1m: float | None,
    output_price_per_1m: float | None,
) -> tuple[float, bool]:
    if input_price_per_1m is None or output_price_per_1m is None:
        return 0.0, True
    cost = (prompt_tokens / 1_000_000.0) * input_price_per_1m + (
        completion_tokens / 1_000_000.0
    ) * output_price_per_1m
    return round(cost, 6), True


class OpenAICompatibleBaseAdapter(AIProviderAdapter):
    """Shared implementation for OpenAI, DeepSeek, OpenRouter, and Custom OpenAI-compatible APIs."""

    extra_headers: dict[str, str] = {}
    documented_fallback_models: list[NormalizedModelInfo] = []

    def _headers(self) -> dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        headers.update(self.extra_headers)
        return headers

    async def test_connection(self, timeout_seconds: int = 10) -> ConnectionTestResult:
        if not self.base_url:
            return ConnectionTestResult(
                ok=False, status="CONFIG_ERROR", latency_ms=0, message="Base URL is required"
            )
        t0 = time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=timeout_seconds, follow_redirects=False) as client:
                resp = await client.get(f"{self.base_url}/models", headers=self._headers())
            latency = int((time.monotonic() - t0) * 1000)
            if resp.status_code == 200:
                return ConnectionTestResult(
                    ok=True, status="CONNECTED", latency_ms=latency, message="Connection verified"
                )
            if resp.status_code in (401, 403):
                return ConnectionTestResult(
                    ok=False, status="INVALID_KEY", latency_ms=latency, message="API key rejected by provider"
                )
            if resp.status_code == 429:
                return ConnectionTestResult(
                    ok=False, status="RATE_LIMITED", latency_ms=latency, message="Provider rate limit exceeded"
                )
            return ConnectionTestResult(
                ok=False,
                status=f"HTTP_{resp.status_code}",
                latency_ms=latency,
                message=f"Provider returned status {resp.status_code}",
            )
        except httpx.TimeoutException:
            return ConnectionTestResult(
                ok=False,
                status="TIMEOUT",
                latency_ms=int((time.monotonic() - t0) * 1000),
                message="Connection timed out",
            )
        except Exception as exc:
            return ConnectionTestResult(
                ok=False,
                status="ERROR",
                latency_ms=int((time.monotonic() - t0) * 1000),
                message=redact_string(str(exc)),
            )

    async def fetch_models(self, timeout_seconds: int = 15) -> tuple[list[NormalizedModelInfo], str]:
        if not self.base_url:
            return list(self.documented_fallback_models), "DOCUMENTED_STATIC"
        try:
            async with httpx.AsyncClient(timeout=timeout_seconds, follow_redirects=False) as client:
                resp = await client.get(f"{self.base_url}/models", headers=self._headers())
            if resp.status_code == 200:
                data = resp.json()
                raw_items = data.get("data", []) if isinstance(data, dict) else []
                models: list[NormalizedModelInfo] = []
                for item in raw_items:
                    mid = item.get("id")
                    if not mid or not _is_chat_capable_model(str(mid)):
                        continue
                    pricing = item.get("pricing") or {}
                    in_price = _safe_price_per_1m(pricing.get("prompt")) if "prompt" in pricing else None
                    out_price = _safe_price_per_1m(pricing.get("completion")) if "completion" in pricing else None
                    models.append(
                        NormalizedModelInfo(
                            model_id=str(mid),
                            display_name=str(item.get("name") or mid),
                            source_type="PROVIDER_API",
                            context_window=item.get("context_length") or item.get("context_window"),
                            max_output_tokens=item.get("max_output_tokens"),
                            input_price_per_1m=in_price,
                            output_price_per_1m=out_price,
                            supports_structured_output=self.provider_slug in ("openai", "openrouter", "deepseek"),
                            supports_json_mode=True,
                            is_available=True,
                        )
                    )
                if models:
                    return models, "PROVIDER_API"
        except Exception as exc:
            _ = redact_string(str(exc))
        return list(self.documented_fallback_models), "DOCUMENTED_STATIC"

    async def _evaluate_streaming_chat(
        self,
        *,
        model_id: str,
        system_prompt: str,
        user_payload_json: str,
        max_output_tokens: int,
        timeout_seconds: int,
    ) -> NormalizedAICallResult:
        """Execute chat completion via SSE (`stream=true`) — required by GLM-5.3-flash gateways like Helipod."""
        base_body: dict[str, Any] = {
            "model": model_id,
            "temperature": 0.0,
            "max_tokens": max_output_tokens,
            "stream": True,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_payload_json},
            ],
        }
        candidates: list[dict[str, Any]] = [
            {**base_body, "stream_options": {"include_usage": True}, "reasoning_effort": "none", "thinking": {"type": "disabled"}},
            {**base_body, "stream_options": {"include_usage": True}, "reasoning_effort": "none"},
            {**base_body},
        ]

        t0 = time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=timeout_seconds, follow_redirects=False) as client:
                status_code = 0
                content_parts: list[str] = []
                reasoning_parts: list[str] = []
                finish_reason: str | None = None
                p_tok = 0
                c_tok = 0
                t_tok = 0

                for idx, cand in enumerate(candidates):
                    async with client.stream(
                        "POST",
                        f"{self.base_url}/chat/completions",
                        headers=self._headers(),
                        json=cand,
                    ) as resp:
                        status_code = resp.status_code
                        if status_code in (400, 422) and idx < len(candidates) - 1:
                            await resp.aread()
                            continue
                        if status_code == 429:
                            await resp.aread()
                            return NormalizedAICallResult(
                                ok=False,
                                provider_slug=self.provider_slug,
                                model_id=model_id,
                                latency_ms=int((time.monotonic() - t0) * 1000),
                                error_code="RATE_LIMITED",
                                error_message="Provider rate limited request",
                            )
                        if status_code in (401, 403):
                            await resp.aread()
                            return NormalizedAICallResult(
                                ok=False,
                                provider_slug=self.provider_slug,
                                model_id=model_id,
                                latency_ms=int((time.monotonic() - t0) * 1000),
                                error_code="INVALID_KEY",
                                error_message="API key unauthorized",
                            )
                        if status_code >= 400:
                            await resp.aread()
                            return NormalizedAICallResult(
                                ok=False,
                                provider_slug=self.provider_slug,
                                model_id=model_id,
                                latency_ms=int((time.monotonic() - t0) * 1000),
                                error_code=f"HTTP_{status_code}",
                                error_message=f"Provider HTTP error {status_code}",
                            )

                        ctype = (resp.headers.get("content-type") or "").lower()
                        if "application/json" in ctype:
                            raw_bytes = await resp.aread()
                            payload = json.loads(raw_bytes.decode("utf-8", errors="ignore"))
                            choices = payload.get("choices") or []
                            first_choice = choices[0] if choices else {}
                            first_msg = first_choice.get("message") or {}
                            if first_msg.get("content"):
                                content_parts.append(str(first_msg["content"]))
                            if first_msg.get("reasoning_content"):
                                reasoning_parts.append(str(first_msg["reasoning_content"]))
                            finish_reason = first_choice.get("finish_reason")
                            usage = payload.get("usage") or {}
                            p_tok = int(usage.get("prompt_tokens") or 0)
                            c_tok = int(usage.get("completion_tokens") or 0)
                            t_tok = int(usage.get("total_tokens") or (p_tok + c_tok))
                            break

                        async for raw_line in resp.aiter_lines():
                            line = raw_line.strip()
                            if not line or line.startswith(":"):
                                continue
                            if line.startswith("data:"):
                                data_str = line[5:].strip()
                            else:
                                data_str = line
                            if data_str == "[DONE]":
                                break
                            try:
                                chunk = json.loads(data_str)
                            except json.JSONDecodeError:
                                continue
                            if not isinstance(chunk, dict):
                                continue
                            usage = chunk.get("usage")
                            if isinstance(usage, dict):
                                p_tok = int(usage.get("prompt_tokens") or p_tok)
                                c_tok = int(usage.get("completion_tokens") or c_tok)
                                t_tok = int(usage.get("total_tokens") or (p_tok + c_tok) or t_tok)
                            choices = chunk.get("choices") or []
                            if choices and isinstance(choices[0], dict):
                                ch0 = choices[0]
                                if ch0.get("finish_reason"):
                                    finish_reason = str(ch0["finish_reason"])
                                delta = ch0.get("delta") or ch0.get("message") or {}
                                if isinstance(delta, dict):
                                    c_piece = delta.get("content")
                                    if isinstance(c_piece, str) and c_piece:
                                        content_parts.append(c_piece)
                                    r_piece = delta.get("reasoning_content") or delta.get("reasoning")
                                    if isinstance(r_piece, str) and r_piece:
                                        reasoning_parts.append(r_piece)
                        break

            latency = int((time.monotonic() - t0) * 1000)
            raw_text = "".join(content_parts)
            reasoning_fallback = "".join(reasoning_parts)
            if t_tok == 0:
                p_tok = max(1, int((len(system_prompt) + len(user_payload_json)) / 3.8))
                c_tok = max(1, int((len(raw_text) + len(reasoning_fallback)) / 3.8)) if (raw_text or reasoning_fallback) else 0
                t_tok = p_tok + c_tok
            parsed = _extract_json_object(raw_text)
            if parsed is None and reasoning_fallback:
                parsed = _extract_json_object(reasoning_fallback)
            if parsed is None:
                err_msg = (
                    "Provider hit max_tokens before finishing JSON output"
                    if finish_reason == "length"
                    else "Provider stream response was not valid JSON"
                )
                return NormalizedAICallResult(
                    ok=False,
                    provider_slug=self.provider_slug,
                    model_id=model_id,
                    raw_text=raw_text or reasoning_fallback,
                    prompt_tokens=p_tok,
                    completion_tokens=c_tok,
                    total_tokens=t_tok,
                    latency_ms=latency,
                    error_code="MALFORMED_JSON",
                    error_message=err_msg,
                )
            return NormalizedAICallResult(
                ok=True,
                provider_slug=self.provider_slug,
                model_id=model_id,
                raw_text=raw_text or reasoning_fallback,
                parsed_json=parsed,
                prompt_tokens=p_tok,
                completion_tokens=c_tok,
                total_tokens=t_tok,
                latency_ms=latency,
            )
        except httpx.TimeoutException:
            return NormalizedAICallResult(
                ok=False,
                provider_slug=self.provider_slug,
                model_id=model_id,
                latency_ms=int((time.monotonic() - t0) * 1000),
                error_code="TIMEOUT",
                error_message="AI provider request timed out",
            )
        except Exception as exc:
            return NormalizedAICallResult(
                ok=False,
                provider_slug=self.provider_slug,
                model_id=model_id,
                latency_ms=int((time.monotonic() - t0) * 1000),
                error_code="PROVIDER_ERROR",
                error_message=redact_string(str(exc)),
            )

    async def evaluate_setup(
        self,
        *,
        model_id: str,
        system_prompt: str,
        user_payload_json: str,
        max_output_tokens: int = 350,
        timeout_seconds: int = 15,
    ) -> NormalizedAICallResult:
        if not self.base_url:
            return NormalizedAICallResult(
                ok=False,
                provider_slug=self.provider_slug,
                model_id=model_id,
                error_code="CONFIG_ERROR",
                error_message="Provider base URL missing",
            )
        low_mid = model_id.lower()
        if self.provider_slug in ("openai", "deepseek", "openrouter", "custom") and "glm" in low_mid:
            return await self._evaluate_streaming_chat(
                model_id=model_id,
                system_prompt=system_prompt,
                user_payload_json=user_payload_json,
                max_output_tokens=max_output_tokens,
                timeout_seconds=timeout_seconds,
            )
        body: dict[str, Any] = {
            "model": model_id,
            "temperature": 0.0,
            "max_tokens": max_output_tokens,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_payload_json},
            ],
        }
        if self.provider_slug in ("openai", "deepseek", "openrouter", "custom"):
            body["response_format"] = {"type": "json_object"}
            # Disable long hidden chain-of-thought on known reasoning/flash model families (AI-010 + Qwen support)
            if any(
                k in low_mid
                for k in ("deepseek", "glm", "qwen", "qwq", "kimi", "minimax", "r1", "o1", "o3", "o4", "reason", "thinking")
            ):
                body["reasoning_effort"] = "none"

        t0 = time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=timeout_seconds, follow_redirects=False) as client:
                resp = await client.post(
                    f"{self.base_url}/chat/completions",
                    headers=self._headers(),
                    json=body,
                )
                # Step 1a fallback: strip GLM-specific `thinking` field first if gateway rejects it
                if resp.status_code in (400, 422) and "thinking" in body:
                    body_no_think = {k: v for k, v in body.items() if k != "thinking"}
                    resp = await client.post(
                        f"{self.base_url}/chat/completions",
                        headers=self._headers(),
                        json=body_no_think,
                    )
                # Step 1b fallback: strip `reasoning_effort` while preserving response_format JSON mode (AI-010)
                if resp.status_code in (400, 422) and "reasoning_effort" in body:
                    body_no_re = {k: v for k, v in body.items() if k not in ("thinking", "reasoning_effort")}
                    resp = await client.post(
                        f"{self.base_url}/chat/completions",
                        headers=self._headers(),
                        json=body_no_re,
                    )
                # Step 2 fallback: strip response_format only if gateway still rejects it
                if resp.status_code in (400, 422) and "response_format" in body:
                    fallback_body = {
                        k: v for k, v in body.items() if k not in ("thinking", "reasoning_effort", "response_format")
                    }
                    resp = await client.post(
                        f"{self.base_url}/chat/completions",
                        headers=self._headers(),
                        json=fallback_body,
                    )
            latency = int((time.monotonic() - t0) * 1000)
            if resp.status_code == 429:
                return NormalizedAICallResult(
                    ok=False,
                    provider_slug=self.provider_slug,
                    model_id=model_id,
                    latency_ms=latency,
                    error_code="RATE_LIMITED",
                    error_message="Provider rate limited request",
                )
            if resp.status_code in (401, 403):
                return NormalizedAICallResult(
                    ok=False,
                    provider_slug=self.provider_slug,
                    model_id=model_id,
                    latency_ms=latency,
                    error_code="INVALID_KEY",
                    error_message="API key unauthorized",
                )
            if resp.status_code >= 400:
                return NormalizedAICallResult(
                    ok=False,
                    provider_slug=self.provider_slug,
                    model_id=model_id,
                    latency_ms=latency,
                    error_code=f"HTTP_{resp.status_code}",
                    error_message=f"Provider HTTP error {resp.status_code}",
                )

            payload = resp.json()
            choices = payload.get("choices") or []
            first_choice = choices[0] if choices else {}
            first_msg = first_choice.get("message") or {}
            raw_text = first_msg.get("content") or ""
            reasoning_fallback = first_msg.get("reasoning_content") or ""
            finish_reason = first_choice.get("finish_reason")
            usage = payload.get("usage") or {}
            p_tok = int(usage.get("prompt_tokens") or 0)
            c_tok = int(usage.get("completion_tokens") or 0)
            t_tok = int(usage.get("total_tokens") or (p_tok + c_tok))
            if t_tok == 0:
                p_tok = max(1, int((len(system_prompt) + len(user_payload_json)) / 3.8))
                c_tok = max(1, int(len(raw_text) / 3.8)) if raw_text else 0
                t_tok = p_tok + c_tok
            parsed = _extract_json_object(raw_text)
            if parsed is None and reasoning_fallback:
                parsed = _extract_json_object(reasoning_fallback)
            if parsed is None:
                err_msg = (
                    "Provider hit max_tokens before finishing JSON output"
                    if finish_reason == "length"
                    else "Provider response was not valid JSON"
                )
                return NormalizedAICallResult(
                    ok=False,
                    provider_slug=self.provider_slug,
                    model_id=model_id,
                    raw_text=raw_text,
                    prompt_tokens=p_tok,
                    completion_tokens=c_tok,
                    total_tokens=t_tok,
                    latency_ms=latency,
                    error_code="MALFORMED_JSON",
                    error_message=err_msg,
                )
            return NormalizedAICallResult(
                ok=True,
                provider_slug=self.provider_slug,
                model_id=model_id,
                raw_text=raw_text,
                parsed_json=parsed,
                prompt_tokens=p_tok,
                completion_tokens=c_tok,
                total_tokens=t_tok,
                latency_ms=latency,
            )
        except httpx.TimeoutException:
            return NormalizedAICallResult(
                ok=False,
                provider_slug=self.provider_slug,
                model_id=model_id,
                latency_ms=int((time.monotonic() - t0) * 1000),
                error_code="TIMEOUT",
                error_message="AI provider request timed out",
            )
        except Exception as exc:
            return NormalizedAICallResult(
                ok=False,
                provider_slug=self.provider_slug,
                model_id=model_id,
                latency_ms=int((time.monotonic() - t0) * 1000),
                error_code="PROVIDER_ERROR",
                error_message=redact_string(str(exc)),
            )


class OpenAIAdapter(OpenAICompatibleBaseAdapter):
    provider_slug = "openai"
    default_base_url = "https://api.openai.com/v1"


class DeepSeekAdapter(OpenAICompatibleBaseAdapter):
    provider_slug = "deepseek"
    default_base_url = "https://api.deepseek.com/v1"


class OpenRouterAdapter(OpenAICompatibleBaseAdapter):
    provider_slug = "openrouter"
    default_base_url = "https://openrouter.ai/api/v1"
    extra_headers = {"X-Title": "DBS TRADE"}


class CustomOpenAICompatibleAdapter(OpenAICompatibleBaseAdapter):
    provider_slug = "custom"
    default_base_url = ""


class GeminiAdapter(AIProviderAdapter):
    provider_slug = "gemini"
    default_base_url = "https://generativelanguage.googleapis.com/v1beta"

    async def test_connection(self, timeout_seconds: int = 10) -> ConnectionTestResult:
        t0 = time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=timeout_seconds, follow_redirects=False) as client:
                resp = await client.get(
                    f"{self.base_url}/models",
                    headers={"x-goog-api-key": self.api_key},
                )
            latency = int((time.monotonic() - t0) * 1000)
            if resp.status_code == 200:
                return ConnectionTestResult(ok=True, status="CONNECTED", latency_ms=latency, message="Gemini connected")
            if resp.status_code in (400, 401, 403):
                return ConnectionTestResult(ok=False, status="INVALID_KEY", latency_ms=latency, message="Gemini API key rejected")
            if resp.status_code == 429:
                return ConnectionTestResult(ok=False, status="RATE_LIMITED", latency_ms=latency, message="Gemini rate limit")
            return ConnectionTestResult(ok=False, status=f"HTTP_{resp.status_code}", latency_ms=latency, message=f"HTTP {resp.status_code}")
        except httpx.TimeoutException:
            return ConnectionTestResult(ok=False, status="TIMEOUT", latency_ms=int((time.monotonic() - t0) * 1000), message="Timeout")
        except Exception as exc:
            return ConnectionTestResult(ok=False, status="ERROR", latency_ms=int((time.monotonic() - t0) * 1000), message=redact_string(str(exc)))

    async def fetch_models(self, timeout_seconds: int = 15) -> tuple[list[NormalizedModelInfo], str]:
        try:
            async with httpx.AsyncClient(timeout=timeout_seconds, follow_redirects=False) as client:
                resp = await client.get(
                    f"{self.base_url}/models",
                    headers={"x-goog-api-key": self.api_key},
                )
            if resp.status_code == 200:
                raw = resp.json().get("models", [])
                models: list[NormalizedModelInfo] = []
                for item in raw:
                    methods = item.get("supportedGenerationMethods") or []
                    if "generateContent" not in methods:
                        continue
                    full_name = str(item.get("name", ""))
                    short_id = full_name.replace("models/", "", 1)
                    models.append(
                        NormalizedModelInfo(
                            model_id=short_id,
                            display_name=str(item.get("displayName") or short_id),
                            source_type="PROVIDER_API",
                            context_window=item.get("inputTokenLimit"),
                            max_output_tokens=item.get("outputTokenLimit"),
                            supports_structured_output=True,
                            supports_json_mode=True,
                            is_available=True,
                        )
                    )
                if models:
                    return models, "PROVIDER_API"
        except Exception as exc:
            _ = redact_string(str(exc))
        return [], "DOCUMENTED_STATIC"

    async def evaluate_setup(
        self,
        *,
        model_id: str,
        system_prompt: str,
        user_payload_json: str,
        max_output_tokens: int = 350,
        timeout_seconds: int = 15,
    ) -> NormalizedAICallResult:
        t0 = time.monotonic()
        cleaned_mid = model_id.strip()
        if not _VALID_MODEL_ID_RE.match(cleaned_mid) or ".." in cleaned_mid:
            return NormalizedAICallResult(
                ok=False,
                provider_slug="gemini",
                model_id=model_id,
                error_code="INVALID_MODEL_ID",
                error_message="Gemini model_id contains forbidden characters or path traversal",
            )
        url = f"{self.base_url}/models/{cleaned_mid}:generateContent"
        body = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_payload_json}]}],
            "generationConfig": {
                "temperature": 0.0,
                "maxOutputTokens": max_output_tokens,
                "responseMimeType": "application/json",
            },
        }
        try:
            async with httpx.AsyncClient(timeout=timeout_seconds, follow_redirects=False) as client:
                resp = await client.post(
                    url,
                    headers={"x-goog-api-key": self.api_key, "Content-Type": "application/json"},
                    json=body,
                )
            latency = int((time.monotonic() - t0) * 1000)
            if resp.status_code == 429:
                return NormalizedAICallResult(ok=False, provider_slug="gemini", model_id=model_id, latency_ms=latency, error_code="RATE_LIMITED", error_message="Gemini rate limited")
            if resp.status_code in (401, 403):
                return NormalizedAICallResult(ok=False, provider_slug="gemini", model_id=model_id, latency_ms=latency, error_code="INVALID_KEY", error_message="Gemini key invalid")
            if resp.status_code >= 400:
                return NormalizedAICallResult(ok=False, provider_slug="gemini", model_id=model_id, latency_ms=latency, error_code=f"HTTP_{resp.status_code}", error_message=f"HTTP {resp.status_code}")

            data = resp.json()
            candidates = data.get("candidates") or []
            first_cand = candidates[0] if candidates and isinstance(candidates[0], dict) else {}
            raw_content = first_cand.get("content")
            content_obj: dict[str, Any] = raw_content if isinstance(raw_content, dict) else {}
            parts = content_obj.get("parts") or []
            raw_text = "".join(p.get("text", "") for p in parts if isinstance(p, dict))
            meta = data.get("usageMetadata") or {}
            p_tok = int(meta.get("promptTokenCount") or 0)
            thoughts_tok = int(meta.get("thoughtsTokenCount") or 0)
            c_tok = int(meta.get("candidatesTokenCount") or 0) + thoughts_tok
            t_tok = int(meta.get("totalTokenCount") or (p_tok + c_tok))
            if t_tok == 0:
                p_tok = max(1, int((len(system_prompt) + len(user_payload_json)) / 3.8))
                c_tok = max(1, int(len(raw_text) / 3.8)) if raw_text else 0
                t_tok = p_tok + c_tok
            parsed = _extract_json_object(raw_text)
            if parsed is None:
                return NormalizedAICallResult(ok=False, provider_slug="gemini", model_id=model_id, raw_text=raw_text, prompt_tokens=p_tok, completion_tokens=c_tok, total_tokens=t_tok, latency_ms=latency, error_code="MALFORMED_JSON", error_message="Invalid JSON from Gemini")
            return NormalizedAICallResult(ok=True, provider_slug="gemini", model_id=model_id, raw_text=raw_text, parsed_json=parsed, prompt_tokens=p_tok, completion_tokens=c_tok, total_tokens=t_tok, latency_ms=latency)
        except httpx.TimeoutException:
            return NormalizedAICallResult(ok=False, provider_slug="gemini", model_id=model_id, latency_ms=int((time.monotonic() - t0) * 1000), error_code="TIMEOUT", error_message="Gemini request timed out")
        except Exception as exc:
            return NormalizedAICallResult(ok=False, provider_slug="gemini", model_id=model_id, latency_ms=int((time.monotonic() - t0) * 1000), error_code="PROVIDER_ERROR", error_message=redact_string(str(exc)))


class AnthropicAdapter(AIProviderAdapter):
    provider_slug = "anthropic"
    default_base_url = "https://api.anthropic.com/v1"

    def _headers(self) -> dict[str, str]:
        return {
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }

    async def test_connection(self, timeout_seconds: int = 10) -> ConnectionTestResult:
        t0 = time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=timeout_seconds, follow_redirects=False) as client:
                resp = await client.get(f"{self.base_url}/models", headers=self._headers())
            latency = int((time.monotonic() - t0) * 1000)
            if resp.status_code == 200:
                return ConnectionTestResult(ok=True, status="CONNECTED", latency_ms=latency, message="Anthropic connected")
            if resp.status_code in (401, 403):
                return ConnectionTestResult(ok=False, status="INVALID_KEY", latency_ms=latency, message="Anthropic API key rejected")
            if resp.status_code == 429:
                return ConnectionTestResult(ok=False, status="RATE_LIMITED", latency_ms=latency, message="Anthropic rate limit")
            return ConnectionTestResult(ok=False, status=f"HTTP_{resp.status_code}", latency_ms=latency, message=f"HTTP {resp.status_code}")
        except httpx.TimeoutException:
            return ConnectionTestResult(ok=False, status="TIMEOUT", latency_ms=int((time.monotonic() - t0) * 1000), message="Timeout")
        except Exception as exc:
            return ConnectionTestResult(ok=False, status="ERROR", latency_ms=int((time.monotonic() - t0) * 1000), message=redact_string(str(exc)))

    async def fetch_models(self, timeout_seconds: int = 15) -> tuple[list[NormalizedModelInfo], str]:
        try:
            async with httpx.AsyncClient(timeout=timeout_seconds, follow_redirects=False) as client:
                resp = await client.get(f"{self.base_url}/models", headers=self._headers())
            if resp.status_code == 200:
                raw = resp.json().get("data", [])
                models = [
                    NormalizedModelInfo(
                        model_id=str(item["id"]),
                        display_name=str(item.get("display_name") or item["id"]),
                        source_type="PROVIDER_API",
                        supports_structured_output=True,
                        supports_json_mode=True,
                        is_available=True,
                    )
                    for item in raw
                    if item.get("id")
                ]
                if models:
                    return models, "PROVIDER_API"
        except Exception as exc:
            _ = redact_string(str(exc))
        return [], "DOCUMENTED_STATIC"

    async def evaluate_setup(
        self,
        *,
        model_id: str,
        system_prompt: str,
        user_payload_json: str,
        max_output_tokens: int = 350,
        timeout_seconds: int = 15,
    ) -> NormalizedAICallResult:
        t0 = time.monotonic()
        body = {
            "model": model_id,
            "max_tokens": max_output_tokens,
            "temperature": 0.0,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_payload_json}],
        }
        try:
            async with httpx.AsyncClient(timeout=timeout_seconds, follow_redirects=False) as client:
                resp = await client.post(
                    f"{self.base_url}/messages",
                    headers=self._headers(),
                    json=body,
                )
            latency = int((time.monotonic() - t0) * 1000)
            if resp.status_code == 429:
                return NormalizedAICallResult(ok=False, provider_slug="anthropic", model_id=model_id, latency_ms=latency, error_code="RATE_LIMITED", error_message="Anthropic rate limited")
            if resp.status_code in (401, 403):
                return NormalizedAICallResult(ok=False, provider_slug="anthropic", model_id=model_id, latency_ms=latency, error_code="INVALID_KEY", error_message="Anthropic key invalid")
            if resp.status_code >= 400:
                return NormalizedAICallResult(ok=False, provider_slug="anthropic", model_id=model_id, latency_ms=latency, error_code=f"HTTP_{resp.status_code}", error_message=f"HTTP {resp.status_code}")

            data = resp.json()
            blocks = data.get("content") or []
            raw_text = "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
            usage = data.get("usage") or {}
            p_tok = (
                int(usage.get("input_tokens") or 0)
                + int(usage.get("cache_creation_input_tokens") or 0)
                + int(usage.get("cache_read_input_tokens") or 0)
            )
            c_tok = int(usage.get("output_tokens") or 0)
            if p_tok + c_tok == 0:
                p_tok = max(1, int((len(system_prompt) + len(user_payload_json)) / 3.8))
                c_tok = max(1, int(len(raw_text) / 3.8)) if raw_text else 0
            parsed = _extract_json_object(raw_text)
            if parsed is None:
                return NormalizedAICallResult(ok=False, provider_slug="anthropic", model_id=model_id, raw_text=raw_text, prompt_tokens=p_tok, completion_tokens=c_tok, total_tokens=p_tok + c_tok, latency_ms=latency, error_code="MALFORMED_JSON", error_message="Invalid JSON from Anthropic")
            return NormalizedAICallResult(ok=True, provider_slug="anthropic", model_id=model_id, raw_text=raw_text, parsed_json=parsed, prompt_tokens=p_tok, completion_tokens=c_tok, total_tokens=p_tok + c_tok, latency_ms=latency)
        except httpx.TimeoutException:
            return NormalizedAICallResult(ok=False, provider_slug="anthropic", model_id=model_id, latency_ms=int((time.monotonic() - t0) * 1000), error_code="TIMEOUT", error_message="Anthropic request timed out")
        except Exception as exc:
            return NormalizedAICallResult(ok=False, provider_slug="anthropic", model_id=model_id, latency_ms=int((time.monotonic() - t0) * 1000), error_code="PROVIDER_ERROR", error_message=redact_string(str(exc)))


ADAPTER_REGISTRY: dict[str, type[AIProviderAdapter]] = {
    "openai": OpenAIAdapter,
    "gemini": GeminiAdapter,
    "anthropic": AnthropicAdapter,
    "deepseek": DeepSeekAdapter,
    "openrouter": OpenRouterAdapter,
    "custom": CustomOpenAICompatibleAdapter,
}


def build_adapter(provider_slug: str, api_key: str, base_url: str | None = None) -> AIProviderAdapter:
    cls = ADAPTER_REGISTRY.get(provider_slug)
    if cls is None:
        raise ValueError(f"Unsupported AI provider: {provider_slug}")
    return cls(api_key=api_key, base_url=base_url)
