"""REST API router for AI Center: providers, BYOK credentials, catalog refresh, active config, usage & cost."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.adapters.providers import build_adapter
from app.ai.schemas import (
    AIActiveConfigOut,
    AIActiveConfigUpdate,
    AICredentialCreate,
    AICredentialOut,
    AIModelOut,
    AIModelsRefreshRequest,
    AIProviderOut,
    AITestConnectionRequest,
    AITestConnectionResponse,
)
from app.audit.service import record_audit
from app.auth.dependencies import get_current_user
from app.core.security import SecretCipher, mask_secret, validate_custom_ai_base_url
from app.database.session import get_db
from app.models.entities import (
    AIActiveConfig,
    AICredential,
    AIModel,
    AIModelCatalogSnapshot,
    AIProvider,
    AIUsage,
    User,
)

router = APIRouter(prefix="/ai", tags=["AI Center"])


@router.get("/providers", response_model=list[AIProviderOut])
async def list_ai_providers(
    _current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[AIProviderOut]:
    res = await db.execute(select(AIProvider).where(AIProvider.is_enabled.is_(True)).order_by(AIProvider.display_name))
    return [
        AIProviderOut(
            id=p.id,
            slug=p.slug,
            display_name=p.display_name,
            base_url_default=p.base_url_default,
            supports_dynamic_catalog=p.supports_dynamic_catalog,
            supports_structured_output=p.supports_structured_output,
            docs_url=p.docs_url,
        )
        for p in res.scalars().all()
    ]


@router.get("/credentials", response_model=list[AICredentialOut])
async def list_ai_credentials(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[AICredentialOut]:
    res = await db.execute(
        select(AICredential, AIProvider)
        .join(AIProvider, AICredential.provider_id == AIProvider.id)
        .where(AICredential.user_id == current_user.id)
        .order_by(AICredential.created_at.desc())
    )
    return [
        AICredentialOut(
            id=c.id,
            provider_slug=p.slug,
            provider_name=p.display_name,
            label=c.label,
            key_masked_display=c.key_masked_display,
            custom_base_url=c.custom_base_url,
            is_valid=c.is_valid,
            last_tested_at=c.last_tested_at,
            last_test_status=c.last_test_status,
            last_test_latency_ms=c.last_test_latency_ms,
        )
        for c, p in res.all()
    ]


@router.post("/credentials", response_model=AICredentialOut, status_code=status.HTTP_201_CREATED)
async def upsert_ai_credential(
    payload: AICredentialCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AICredentialOut:
    p_res = await db.execute(select(AIProvider).where(AIProvider.slug == payload.provider_slug))
    provider = p_res.scalar_one_or_none()
    if provider is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="AI provider not found")
    if provider.slug == "custom" and not payload.custom_base_url:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Custom provider requires custom_base_url")

    validated_base_url: str | None = None
    if payload.custom_base_url:
        try:
            validated_base_url = validate_custom_ai_base_url(
                payload.custom_base_url,
                provider_slug=provider.slug,
            )
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    cipher = SecretCipher()
    cred = AICredential(
        user_id=current_user.id,
        provider_id=provider.id,
        label=payload.label.strip(),
        encrypted_api_key=cipher.encrypt(payload.api_key.strip()),
        key_masked_display=mask_secret(payload.api_key),
        custom_base_url=validated_base_url,
        is_valid=False,
    )
    db.add(cred)
    await db.flush()
    await record_audit(
        db,
        event_type="AI_CREDENTIAL_CREATED",
        resource_type="ai_credential",
        actor_type="USER",
        user_id=current_user.id,
        resource_id=cred.id,
        details={"provider_slug": provider.slug, "masked": cred.key_masked_display},
    )
    await db.commit()
    await db.refresh(cred)
    return AICredentialOut(
        id=cred.id,
        provider_slug=provider.slug,
        provider_name=provider.display_name,
        label=cred.label,
        key_masked_display=cred.key_masked_display,
        custom_base_url=cred.custom_base_url,
        is_valid=cred.is_valid,
        last_tested_at=cred.last_tested_at,
        last_test_status=cred.last_test_status,
        last_test_latency_ms=cred.last_test_latency_ms,
    )


@router.delete("/credentials/{credential_id}")
async def delete_ai_credential(
    credential_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    res = await db.execute(
        select(AICredential).where(
            AICredential.id == credential_id,
            AICredential.user_id == current_user.id,
        )
    )
    cred = res.scalar_one_or_none()
    if cred is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Credential not found")
    await db.execute(delete(AICredential).where(AICredential.id == credential_id))
    await record_audit(
        db,
        event_type="AI_CREDENTIAL_DELETED",
        resource_type="ai_credential",
        actor_type="USER",
        user_id=current_user.id,
        resource_id=credential_id,
    )
    await db.commit()
    return {"status": "deleted"}


@router.post("/test-connection", response_model=AITestConnectionResponse)
async def test_ai_connection(
    payload: AITestConnectionRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AITestConnectionResponse:
    res = await db.execute(
        select(AICredential, AIProvider)
        .join(AIProvider, AICredential.provider_id == AIProvider.id)
        .where(
            AICredential.id == payload.credential_id,
            AICredential.user_id == current_user.id,
        )
    )
    row = res.first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Credential not found")
    cred, provider = row
    api_key = SecretCipher().decrypt(cred.encrypted_api_key)
    target_base_url = provider.base_url_default
    if cred.custom_base_url:
        try:
            target_base_url = validate_custom_ai_base_url(cred.custom_base_url, provider_slug=provider.slug)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    adapter = build_adapter(provider.slug, api_key=api_key, base_url=target_base_url)
    result = await adapter.test_connection(timeout_seconds=10)

    cred.is_valid = result.ok
    cred.last_tested_at = datetime.now(UTC)
    cred.last_test_status = result.status
    cred.last_test_latency_ms = result.latency_ms
    await record_audit(
        db,
        event_type="AI_CONNECTION_TESTED",
        resource_type="ai_credential",
        actor_type="USER",
        user_id=current_user.id,
        resource_id=cred.id,
        details={"provider_slug": provider.slug, "ok": result.ok, "status": result.status},
    )
    await db.commit()
    return AITestConnectionResponse(
        credential_id=cred.id,
        provider_slug=provider.slug,
        ok=result.ok,
        status=result.status,
        latency_ms=result.latency_ms,
        message=result.message,
    )


@router.get("/models", response_model=list[AIModelOut])
async def list_ai_models(
    provider_slug: str | None = Query(default=None),
    _current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[AIModelOut]:
    query = select(AIModel, AIProvider).join(AIProvider, AIModel.provider_id == AIProvider.id)
    if provider_slug:
        query = query.where(AIProvider.slug == provider_slug)
    query = query.order_by(AIProvider.slug, AIModel.model_id)
    res = await db.execute(query)
    return [
        AIModelOut(
            id=m.id,
            provider_slug=p.slug,
            model_id=m.model_id,
            display_name=m.display_name,
            source_type=m.source_type,
            context_window=m.context_window,
            max_output_tokens=m.max_output_tokens,
            input_price_per_1m=m.input_price_per_1m,
            output_price_per_1m=m.output_price_per_1m,
            supports_structured_output=m.supports_structured_output,
            supports_json_mode=m.supports_json_mode,
            is_available=m.is_available,
            last_synced_at=m.last_synced_at,
        )
        for m, p in res.all()
    ]


@router.post("/models/refresh")
async def refresh_ai_models(
    payload: AIModelsRefreshRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    p_res = await db.execute(select(AIProvider).where(AIProvider.slug == payload.provider_slug))
    provider = p_res.scalar_one_or_none()
    if provider is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="AI provider not found")

    cred_query = select(AICredential).where(
        AICredential.user_id == current_user.id,
        AICredential.provider_id == provider.id,
    )
    if payload.credential_id:
        cred_query = cred_query.where(AICredential.id == payload.credential_id)
    cred_res = await db.execute(cred_query)
    cred = cred_res.scalars().first()
    if cred is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Add a BYOK credential for this provider before refreshing its live model catalog.",
        )

    api_key = SecretCipher().decrypt(cred.encrypted_api_key)
    target_base_url = provider.base_url_default
    if cred.custom_base_url:
        try:
            target_base_url = validate_custom_ai_base_url(cred.custom_base_url, provider_slug=provider.slug)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    adapter = build_adapter(provider.slug, api_key=api_key, base_url=target_base_url)
    fetched_models, source_type = await adapter.fetch_models(timeout_seconds=15)

    now = datetime.now(UTC)
    # DBS-SEC-013: Never allow 'custom' user endpoints to overwrite global built-in AIModel catalog
    if provider.slug != "custom":
        for item in fetched_models:
            existing_res = await db.execute(
                select(AIModel).where(
                    AIModel.provider_id == provider.id,
                    AIModel.model_id == item.model_id,
                )
            )
            existing = existing_res.scalar_one_or_none()
            if existing is None:
                db.add(
                    AIModel(
                        provider_id=provider.id,
                        model_id=item.model_id,
                        display_name=item.display_name,
                        source_type=item.source_type,
                        context_window=item.context_window,
                        max_output_tokens=item.max_output_tokens,
                        input_price_per_1m=item.input_price_per_1m,
                        output_price_per_1m=item.output_price_per_1m,
                        supports_structured_output=item.supports_structured_output,
                        supports_json_mode=item.supports_json_mode,
                        is_available=item.is_available,
                        capabilities_json=item.capabilities,
                        last_synced_at=now,
                    )
                )
            else:
                existing.display_name = item.display_name
                existing.source_type = item.source_type
                existing.context_window = item.context_window
                existing.max_output_tokens = item.max_output_tokens
                existing.input_price_per_1m = item.input_price_per_1m
                existing.output_price_per_1m = item.output_price_per_1m
                existing.supports_structured_output = item.supports_structured_output
                existing.is_available = item.is_available
                existing.last_synced_at = now

    snap = AIModelCatalogSnapshot(
        provider_id=provider.id,
        credential_id=cred.id,
        source_type=source_type,
        models_count=len(fetched_models),
        fetched_at=now,
        status="SUCCESS" if fetched_models else "EMPTY",
    )
    db.add(snap)
    await db.commit()
    return {
        "provider_slug": provider.slug,
        "source_type": source_type,
        "models_synced": len(fetched_models),
        "last_synced_at": now.isoformat(),
    }


@router.get("/active-config", response_model=AIActiveConfigOut)
async def get_active_ai_config(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AIActiveConfigOut:
    res = await db.execute(select(AIActiveConfig).where(AIActiveConfig.user_id == current_user.id))
    cfg = res.scalar_one_or_none()
    if cfg is None:
        cfg = AIActiveConfig(user_id=current_user.id, fallback_enabled=False, hard_stop_on_budget=True)
        db.add(cfg)
        await db.commit()
        await db.refresh(cfg)

    provider_slug = None
    if cfg.provider_id:
        p = await db.get(AIProvider, cfg.provider_id)
        provider_slug = p.slug if p else None

    return AIActiveConfigOut(
        provider_slug=provider_slug,
        credential_id=cfg.credential_id,
        model_id=cfg.model_id,
        fallback_enabled=cfg.fallback_enabled,
        max_input_tokens=cfg.max_input_tokens,
        max_output_tokens=cfg.max_output_tokens,
        timeout_seconds=cfg.timeout_seconds,
        daily_request_limit=cfg.daily_request_limit,
        daily_token_limit=cfg.daily_token_limit,
        monthly_budget_usd=cfg.monthly_budget_usd,
        hard_stop_on_budget=cfg.hard_stop_on_budget,
        cache_ttl_seconds=cfg.cache_ttl_seconds,
        metadata={"single_provider_default": True, "auto_fallback_disabled_by_default": True},
    )


@router.put("/active-config", response_model=AIActiveConfigOut)
async def update_active_ai_config(
    payload: AIActiveConfigUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AIActiveConfigOut:
    res = await db.execute(select(AIActiveConfig).where(AIActiveConfig.user_id == current_user.id))
    cfg = res.scalar_one_or_none()
    if cfg is None:
        cfg = AIActiveConfig(user_id=current_user.id)
        db.add(cfg)

    provider_slug: str | None = None
    if payload.provider_slug:
        p_res = await db.execute(select(AIProvider).where(AIProvider.slug == payload.provider_slug))
        provider = p_res.scalar_one_or_none()
        if provider is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="AI provider not found")
        cfg.provider_id = provider.id
        provider_slug = provider.slug
    else:
        cfg.provider_id = None

    if payload.credential_id:
        c_res = await db.execute(
            select(AICredential).where(
                AICredential.id == payload.credential_id,
                AICredential.user_id == current_user.id,
            )
        )
        cred = c_res.scalar_one_or_none()
        if cred is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Credential not found")
        cfg.credential_id = cred.id
    else:
        cfg.credential_id = None

    cfg.model_id = payload.model_id
    cfg.fallback_enabled = payload.fallback_enabled
    cfg.max_input_tokens = payload.max_input_tokens
    cfg.max_output_tokens = payload.max_output_tokens
    cfg.timeout_seconds = payload.timeout_seconds
    cfg.daily_request_limit = payload.daily_request_limit
    cfg.daily_token_limit = payload.daily_token_limit
    cfg.monthly_budget_usd = payload.monthly_budget_usd
    cfg.hard_stop_on_budget = payload.hard_stop_on_budget
    cfg.cache_ttl_seconds = payload.cache_ttl_seconds

    await record_audit(
        db,
        event_type="AI_ACTIVE_CONFIG_UPDATED",
        resource_type="ai_active_config",
        actor_type="USER",
        user_id=current_user.id,
        details={"provider_slug": provider_slug, "model_id": cfg.model_id, "monthly_budget_usd": cfg.monthly_budget_usd},
    )
    await db.commit()
    return AIActiveConfigOut(
        provider_slug=provider_slug,
        credential_id=cfg.credential_id,
        model_id=cfg.model_id,
        fallback_enabled=cfg.fallback_enabled,
        max_input_tokens=cfg.max_input_tokens,
        max_output_tokens=cfg.max_output_tokens,
        timeout_seconds=cfg.timeout_seconds,
        daily_request_limit=cfg.daily_request_limit,
        daily_token_limit=cfg.daily_token_limit,
        monthly_budget_usd=cfg.monthly_budget_usd,
        hard_stop_on_budget=cfg.hard_stop_on_budget,
        cache_ttl_seconds=cfg.cache_ttl_seconds,
    )


@router.get("/usage")
async def get_ai_usage(
    days: int = Query(default=30, ge=1, le=365),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    since = datetime.now(UTC) - timedelta(days=days)
    res = await db.execute(
        select(AIUsage).where(
            AIUsage.user_id == current_user.id,
            AIUsage.created_at >= since,
        )
    )
    rows = res.scalars().all()
    total_reqs = len(rows)
    cache_hits = sum(1 for r in rows if r.cache_hit)
    errors = sum(1 for r in rows if r.status != "SUCCESS")
    total_tokens = sum(r.total_tokens for r in rows)
    avg_latency = int(sum(r.latency_ms for r in rows) / total_reqs) if total_reqs else 0
    return {
        "window_days": days,
        "total_requests": total_reqs,
        "provider_calls": total_reqs - cache_hits,
        "cache_hits": cache_hits,
        "cache_savings_ratio": round(cache_hits / total_reqs, 3) if total_reqs else 0.0,
        "error_count": errors,
        "total_tokens": total_tokens,
        "avg_latency_ms": avg_latency,
    }


@router.get("/cost")
async def get_ai_cost(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    now = datetime.now(UTC)
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    cfg_res = await db.execute(select(AIActiveConfig).where(AIActiveConfig.user_id == current_user.id))
    cfg = cfg_res.scalar_one_or_none()
    budget = cfg.monthly_budget_usd if cfg else 10.0

    day_cost_res = await db.execute(
        select(func.coalesce(func.sum(AIUsage.estimated_cost_usd), 0.0)).where(
            AIUsage.user_id == current_user.id, AIUsage.created_at >= day_start
        )
    )
    month_cost_res = await db.execute(
        select(func.coalesce(func.sum(AIUsage.estimated_cost_usd), 0.0)).where(
            AIUsage.user_id == current_user.id, AIUsage.created_at >= month_start
        )
    )
    day_cost = round(float(day_cost_res.scalar_one() or 0.0), 6)
    month_cost = round(float(month_cost_res.scalar_one() or 0.0), 6)
    return {
        "daily_estimated_cost_usd": day_cost,
        "monthly_estimated_cost_usd": month_cost,
        "monthly_budget_usd": budget,
        "remaining_budget_usd": round(max(0.0, budget - month_cost), 6),
        "hard_stop_triggered": bool(cfg and cfg.hard_stop_on_budget and month_cost >= budget),
        "cost_is_estimated": True,
    }
