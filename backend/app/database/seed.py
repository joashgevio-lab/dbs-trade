"""Seed baseline AI providers and helper utilities."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.entities import AIProvider

DEFAULT_AI_PROVIDERS = [
    {
        "slug": "openai",
        "display_name": "OpenAI",
        "base_url_default": "https://api.openai.com/v1",
        "supports_dynamic_catalog": True,
        "supports_structured_output": True,
        "auth_header_type": "BEARER",
        "docs_url": "https://platform.openai.com/docs/api-reference",
    },
    {
        "slug": "gemini",
        "display_name": "Google Gemini",
        "base_url_default": "https://generativelanguage.googleapis.com/v1beta",
        "supports_dynamic_catalog": True,
        "supports_structured_output": True,
        "auth_header_type": "X_GOOG_API_KEY",
        "docs_url": "https://ai.google.dev/api",
    },
    {
        "slug": "anthropic",
        "display_name": "Anthropic Claude",
        "base_url_default": "https://api.anthropic.com/v1",
        "supports_dynamic_catalog": True,
        "supports_structured_output": True,
        "auth_header_type": "X_API_KEY",
        "docs_url": "https://docs.anthropic.com/en/api",
    },
    {
        "slug": "deepseek",
        "display_name": "DeepSeek",
        "base_url_default": "https://api.deepseek.com/v1",
        "supports_dynamic_catalog": True,
        "supports_structured_output": True,
        "auth_header_type": "BEARER",
        "docs_url": "https://api-docs.deepseek.com/",
    },
    {
        "slug": "openrouter",
        "display_name": "OpenRouter",
        "base_url_default": "https://openrouter.ai/api/v1",
        "supports_dynamic_catalog": True,
        "supports_structured_output": True,
        "auth_header_type": "BEARER",
        "docs_url": "https://openrouter.ai/docs/api-reference",
    },
    {
        "slug": "custom",
        "display_name": "Custom OpenAI-Compatible",
        "base_url_default": "",
        "supports_dynamic_catalog": True,
        "supports_structured_output": False,
        "auth_header_type": "BEARER",
        "docs_url": None,
    },
]


async def seed_ai_providers(db: AsyncSession) -> None:
    existing_result = await db.execute(select(AIProvider.slug))
    existing_slugs = set(existing_result.scalars().all())
    added = False
    for spec in DEFAULT_AI_PROVIDERS:
        if spec["slug"] not in existing_slugs:
            try:
                async with db.begin_nested():
                    db.add(AIProvider(**spec))
                    await db.flush()
                added = True
            except IntegrityError:
                # Another worker seeded the same provider concurrently
                continue
    if added:
        await db.commit()
