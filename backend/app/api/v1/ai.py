"""REST API router for AI Center: providers, BYOK credentials, catalog refresh, active config, usage & cost."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import and_, delete, func, not_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.adapters.providers import build_adapter
from app.ai.prompts.templates import build_full_ai_system_prompt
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
    DualAIConfigUpdate,
    FullAICustomPlaybook,
    FullAIModeConfigUpdate,
    normalize_full_ai_playbook,
)
from app.audit.service import record_audit
from app.auth.dependencies import get_current_user, get_owned_account
from app.core.rate_limit import rate_limiter
from app.core.security import SecretCipher, mask_secret
from app.core.url_safety import async_validate_custom_ai_base_url
from app.database.session import get_db
from app.decision.dual_ai_engine import dispatch_dual_ai_run_to_mt5, run_dual_ai_pipeline
from app.decision.pipeline import run_full_ai_decision_pipeline
from app.market_data.validator import Candle
from app.models.entities import (
    AccountSnapshot,
    AIActiveConfig,
    AIAnalysis,
    AICredential,
    AIModel,
    AIModelCatalogSnapshot,
    AIProvider,
    AIUsage,
    BrokerAccount,
    Deal,
    DualAIConsensusRun,
    LotSetting,
    MarketData,
    MT5Connection,
    PendingOrder,
    PendingOrderEvaluation,
    RiskSetting,
    User,
)
from app.strategies.modes import default_mode_configs
from app.trade_cycle.manager import trade_cycle_manager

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
    safe_custom_url = await async_validate_custom_ai_base_url(
        payload.custom_base_url,
        provider_slug=provider.slug,
        resolve_dns=True,
    )

    cipher = SecretCipher()
    cred = AICredential(
        user_id=current_user.id,
        provider_id=provider.id,
        label=payload.label.strip(),
        encrypted_api_key=cipher.encrypt(payload.api_key.strip()),
        key_masked_display=mask_secret(payload.api_key),
        custom_base_url=safe_custom_url,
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
    cfg_res = await db.execute(select(AIActiveConfig).where(AIActiveConfig.user_id == current_user.id))
    cfg = cfg_res.scalar_one_or_none()
    if cfg is not None and cfg.credential_id == credential_id:
        cfg.credential_id = None
        cfg.provider_id = None
        cfg.model_id = None
    # BUG-019: Clear dangling Dual-AI slot references on all accounts owned by this user
    accts_res = await db.execute(select(BrokerAccount).where(BrokerAccount.user_id == current_user.id))
    for acct_item in accts_res.scalars().all():
        if acct_item.dual_ai_ai1_credential_id == credential_id:
            acct_item.dual_ai_ai1_credential_id = None
            acct_item.dual_ai_ai1_provider_slug = None
            acct_item.dual_ai_ai1_model_id = None
        if acct_item.dual_ai_ai2_credential_id == credential_id:
            acct_item.dual_ai_ai2_credential_id = None
            acct_item.dual_ai_ai2_provider_slug = None
            acct_item.dual_ai_ai2_model_id = None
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
    effective_base_url = (
        await async_validate_custom_ai_base_url(cred.custom_base_url, provider_slug=provider.slug, resolve_dns=True)
        if provider.slug == "custom"
        else provider.base_url_default
    )
    api_key = SecretCipher().decrypt(cred.encrypted_api_key)
    adapter = build_adapter(provider.slug, api_key=api_key, base_url=effective_base_url)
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

    effective_base_url = (
        await async_validate_custom_ai_base_url(cred.custom_base_url, provider_slug=provider.slug, resolve_dns=True)
        if provider.slug == "custom"
        else provider.base_url_default
    )
    api_key = SecretCipher().decrypt(cred.encrypted_api_key)
    adapter = build_adapter(provider.slug, api_key=api_key, base_url=effective_base_url)
    fetched_models, source_type = await adapter.fetch_models(timeout_seconds=15)

    now = datetime.now(UTC)
    # Prevent user-controlled custom endpoints from mutating shared global AIModel catalog/pricing (DBS-SEC-013)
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
                if item.context_window is not None:
                    existing.context_window = item.context_window
                if item.max_output_tokens is not None:
                    existing.max_output_tokens = item.max_output_tokens
                # SEC-014: Never wipe existing non-null DB pricing to None when provider omits pricing fields
                if item.input_price_per_1m is not None:
                    existing.input_price_per_1m = item.input_price_per_1m
                if item.output_price_per_1m is not None:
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
    resp_payload: dict[str, Any] = {
        "provider_slug": provider.slug,
        "source_type": source_type,
        "models_synced": len(fetched_models),
        "last_synced_at": now.isoformat(),
    }
    if provider.slug == "custom":
        resp_payload["models"] = [
            {"model_id": m.model_id, "display_name": m.display_name}
            for m in fetched_models
        ]
    return resp_payload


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
    active_model_id = None
    if cfg.credential_id and cfg.provider_id:
        p = await db.get(AIProvider, cfg.provider_id)
        provider_slug = p.slug if p else None
        active_model_id = cfg.model_id

    return AIActiveConfigOut(
        provider_slug=provider_slug,
        credential_id=cfg.credential_id,
        model_id=active_model_id,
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
        if cfg.provider_id is not None and cred.provider_id != cfg.provider_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Selected BYOK credential does not belong to the selected AI provider.",
            )
        cfg.credential_id = cred.id
    else:
        cfg.credential_id = None

    cfg.model_id = payload.model_id
    cfg.fallback_enabled = payload.fallback_enabled
    cfg.max_input_tokens = payload.max_input_tokens
    cfg.max_output_tokens = payload.max_output_tokens
    cfg.timeout_seconds = payload.timeout_seconds
    cfg.daily_request_limit = payload.daily_request_limit
    if payload.daily_token_limit is not None:
        cfg.daily_token_limit = payload.daily_token_limit
    elif cfg.daily_token_limit is None:
        cfg.daily_token_limit = 200000
    cfg.monthly_budget_usd = payload.monthly_budget_usd
    cfg.hard_stop_on_budget = payload.hard_stop_on_budget
    cfg.cache_ttl_seconds = payload.cache_ttl_seconds

    await record_audit(
        db,
        event_type="AI_ACTIVE_CONFIG_UPDATED",
        resource_type="ai_active_config",
        actor_type="USER",
        user_id=current_user.id,
        details={
            "provider_slug": provider_slug,
            "model_id": cfg.model_id,
            "monthly_budget_usd": cfg.monthly_budget_usd,
            "daily_request_limit": cfg.daily_request_limit,
            "daily_token_limit": cfg.daily_token_limit,
            "hard_stop_on_budget": cfg.hard_stop_on_budget,
        },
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
    remaining_usd = round(max(0.0, budget - month_cost), 6)
    from app.ai.fx_rate import get_usd_to_idr_rate

    fx = await get_usd_to_idr_rate()
    return {
        "daily_estimated_cost_usd": day_cost,
        "monthly_estimated_cost_usd": month_cost,
        "monthly_budget_usd": budget,
        "remaining_budget_usd": remaining_usd,
        "usd_to_idr_rate": fx.rate,
        "usd_to_idr_source": fx.source,
        "daily_estimated_cost_idr": round(day_cost * fx.rate, 2),
        "monthly_estimated_cost_idr": round(month_cost * fx.rate, 2),
        "monthly_budget_idr": round(budget * fx.rate, 2),
        "remaining_budget_idr": round(remaining_usd * fx.rate, 2),
        "hard_stop_triggered": bool(cfg and cfg.hard_stop_on_budget and month_cost >= budget),
        "cost_is_estimated": True,
    }


# ---------------------------------------------------------------------------
# DBS TRADE v2.0.2 — FULL AI ANALYSIS MODE & PENDING ORDER RE-ANALYSIS APIs
# ---------------------------------------------------------------------------
async def _load_account_tf_candles(
    db: AsyncSession,
    *,
    account_id: str,
    symbol: str,
    timeframe: str,
    limit: int = 80,
) -> list[Candle]:
    target_upper = symbol.strip().upper()
    now_q = datetime.now(UTC)
    no_future_skew = not_(
        and_(
            MarketData.candle_time_utc > now_q + timedelta(seconds=120),
            MarketData.candle_time_utc <= now_q + timedelta(hours=15),
        )
    )
    res = await db.execute(
        select(MarketData)
        .where(
            MarketData.broker_account_id == account_id,
            func.upper(MarketData.symbol) == target_upper,
            MarketData.timeframe == timeframe,
            MarketData.is_closed.is_(True),
            no_future_skew,
        )
        .order_by(MarketData.candle_time_utc.desc())
        .limit(limit)
    )
    rows = list(reversed(res.scalars().all()))
    if not rows:
        # AI-008: Only allow fallback to a broker-suffix alias of the SAME instrument (e.g. XAUUSD <-> XAUUSD.vx)
        base_sym = target_upper.split(".")[0].split("_")[0]
        latest_sym_res = await db.execute(
            select(MarketData.symbol)
            .where(
                MarketData.broker_account_id == account_id,
                MarketData.timeframe == timeframe,
                MarketData.is_closed.is_(True),
                no_future_skew,
            )
            .order_by(MarketData.candle_time_utc.desc())
            .limit(10)
        )
        alt_sym = None
        for cand in latest_sym_res.scalars().all():
            cand_up = str(cand or "").strip().upper()
            cand_base = cand_up.split(".")[0].split("_")[0]
            if cand_up and (cand_base == base_sym or cand_up.startswith(base_sym) or base_sym.startswith(cand_base)):
                alt_sym = cand_up
                break
        if alt_sym:
            res2 = await db.execute(
                select(MarketData)
                .where(
                    MarketData.broker_account_id == account_id,
                    func.upper(MarketData.symbol) == alt_sym,
                    MarketData.timeframe == timeframe,
                    MarketData.is_closed.is_(True),
                    no_future_skew,
                )
                .order_by(MarketData.candle_time_utc.desc())
                .limit(limit)
            )
            rows = list(reversed(res2.scalars().all()))
    return [
        Candle(
            time_utc=r.candle_time_utc if r.candle_time_utc.tzinfo else r.candle_time_utc.replace(tzinfo=UTC),
            open=r.open,
            high=r.high,
            low=r.low,
            close=r.close,
            tick_volume=int(r.tick_volume),
            spread_points=float(r.spread_points or 0.0),
            is_closed=True,
        )
        for r in rows
    ]


def _format_analysis_details(raw: dict[str, Any] | None) -> dict[str, Any]:
    details = dict(raw or {})
    if "multi_timeframe" in details and "mtf_alignment" not in details:
        details["mtf_alignment"] = details["multi_timeframe"]
    return details


@router.get("/full-mode/status")
async def get_full_ai_mode_status(
    account_id: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    acct = await get_owned_account(db, user_id=current_user.id, account_id=account_id)
    mt5_res = await db.execute(select(MT5Connection).where(MT5Connection.broker_account_id == acct.id))
    mt5 = mt5_res.scalar_one_or_none()
    risk_res = await db.execute(select(RiskSetting).where(RiskSetting.broker_account_id == acct.id))
    risk_cfg = risk_res.scalar_one_or_none()
    active_cycle = await trade_cycle_manager.get_active_cycle(db, acct.id)

    pend_res = await db.execute(
        select(PendingOrder)
        .where(PendingOrder.broker_account_id == acct.id, PendingOrder.status == "PLACED")
        .order_by(PendingOrder.created_at.desc())
        .limit(1)
    )
    active_pending = pend_res.scalar_one_or_none()

    latest_analysis_res = await db.execute(
        select(AIAnalysis)
        .where(
            AIAnalysis.broker_account_id == acct.id,
            AIAnalysis.analysis_mode == "FULL_AI_ANALYSIS",
        )
        .order_by(AIAnalysis.created_at.desc())
        .limit(1)
    )
    latest_ai = latest_analysis_res.scalar_one_or_none()

    latest_eval_res = await db.execute(
        select(PendingOrderEvaluation)
        .where(PendingOrderEvaluation.broker_account_id == acct.id)
        .order_by(PendingOrderEvaluation.created_at.desc())
        .limit(1)
    )
    latest_eval = latest_eval_res.scalar_one_or_none()

    eff_mode = (acct.ai_operating_mode or "STANDARD").upper()
    if eff_mode == "STANDARD" and acct.full_ai_mode_enabled:
        eff_mode = "FULL_AI"

    return {
        "account_id": acct.id,
        "environment": acct.environment,
        "symbol": acct.active_symbol,
        "config": {
            "ai_enabled": bool(getattr(acct, "ai_enabled", True)),
            "ai_operating_mode": eff_mode,
            "full_ai_mode_enabled": acct.full_ai_mode_enabled,
            "market_execution_enabled": acct.market_execution_enabled,
            "live_market_execution_confirmed": acct.live_market_execution_confirmed_at is not None,
            "live_market_execution_confirmed_at": (
                acct.live_market_execution_confirmed_at.isoformat()
                if acct.live_market_execution_confirmed_at
                else None
            ),
            "max_pending_modifications": acct.max_pending_modifications,
            "pending_reanalysis_cooldown_sec": acct.pending_reanalysis_cooldown_sec,
            "max_market_slippage_points": acct.max_market_slippage_points,
            "min_confidence": acct.full_ai_min_confidence,
            "custom_playbook": normalize_full_ai_playbook(getattr(acct, "ai_custom_playbook_json", None)),
        },
        "safety_status": {
            "risk_engine_active": bool(risk_cfg and risk_cfg.configured_by_user and risk_cfg.risk_mode != "OFF"),
            "single_active_cycle_lock": active_cycle.state if active_cycle else "IDLE",
            "is_cycle_locked": active_cycle is not None,
            "mt5_ea_status": mt5.connection_status if mt5 else "DISCONNECTED",
            "reconciliation_status": mt5.reconciliation_status if mt5 else "UNKNOWN",
            "emergency_stop_active": acct.emergency_stop_active,
            "auto_trading_enabled": acct.auto_trading_enabled,
            "market_execution_allowed_now": bool(
                (acct.full_ai_mode_enabled or eff_mode == "DUAL_AI")
                and acct.market_execution_enabled
                and (acct.environment.upper() != "LIVE" or acct.live_market_execution_confirmed_at is not None)
            ),
        },
        "latest_analysis": (
            {
                "id": latest_ai.id,
                "correlation_id": latest_ai.correlation_id,
                "symbol": latest_ai.symbol or acct.active_symbol,
                "timeframe": latest_ai.timeframe or "M5",
                "decision": latest_ai.decision,
                "market_bias": latest_ai.market_bias,
                "market_condition": latest_ai.market_condition,
                "entry_type": latest_ai.entry_type,
                "confidence": latest_ai.confidence_score,
                "entry_price": (latest_ai.entry_assessment_json or {}).get("entry_price"),
                "stop_loss": (latest_ai.stop_loss_json or {}).get("price"),
                "take_profit": (latest_ai.take_profit_json or {}).get("price"),
                "risk_reward": latest_ai.risk_reward,
                "risk_status": latest_ai.risk_status,
                "reason": latest_ai.reasoning_summary,
                "valid_until": latest_ai.valid_until.isoformat() if latest_ai.valid_until else None,
                "analysis": _format_analysis_details(latest_ai.analysis_details_json),
                "provider_slug": latest_ai.provider_slug,
                "model_id": latest_ai.model_id,
                "latency_ms": latest_ai.latency_ms,
                "created_at": latest_ai.created_at.isoformat(),
            }
            if latest_ai
            else None
        ),
        "active_pending_order": (
            {
                "id": active_pending.id,
                "broker_ticket": active_pending.broker_ticket,
                "symbol": active_pending.symbol,
                "order_type": active_pending.order_type,
                "volume": active_pending.volume,
                "entry_price": active_pending.price_open,
                "stop_loss": active_pending.sl,
                "take_profit": active_pending.tp,
                "expiration_utc": (
                    active_pending.expiration_utc.isoformat() if active_pending.expiration_utc else None
                ),
                "modification_count": active_pending.modification_count,
                "max_modifications": acct.max_pending_modifications,
                "thesis_status": active_pending.thesis_status,
                "last_ai_action": active_pending.last_ai_action,
                "last_reanalyzed_at": (
                    active_pending.last_reanalyzed_at.isoformat() if active_pending.last_reanalyzed_at else None
                ),
            }
            if active_pending
            else None
        ),
        "latest_pending_evaluation": (
            {
                "id": latest_eval.id,
                "correlation_id": latest_eval.correlation_id,
                "broker_ticket": latest_eval.broker_ticket,
                "trigger_reason": latest_eval.trigger_reason,
                "ai_action": latest_eval.ai_action,
                "thesis_status": latest_eval.thesis_status,
                "confidence": latest_eval.confidence,
                "previous_entry": latest_eval.previous_entry,
                "proposed_entry": latest_eval.proposed_entry,
                "proposed_sl": latest_eval.proposed_sl,
                "proposed_tp": latest_eval.proposed_tp,
                "reason": latest_eval.reason,
                "invalidation_reason": latest_eval.invalidation_reason,
                "risk_approved": latest_eval.risk_approved,
                "execution_status": latest_eval.execution_status,
                "created_at": latest_eval.created_at.isoformat(),
            }
            if latest_eval
            else None
        ),
    }


@router.put("/full-mode/config")
async def update_full_ai_mode_config(
    payload: FullAIModeConfigUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    acct = await get_owned_account(db, user_id=current_user.id, account_id=payload.account_id)

    if payload.market_execution_enabled and acct.environment.upper() == "LIVE":
        # BUG-004: Only demand confirmation phrase when LIVE market execution is not yet confirmed
        if acct.live_market_execution_confirmed_at is None:
            if (
                not payload.confirm_live_market_execution
                or payload.confirmation_phrase.strip().upper() != "ENABLE LIVE MARKET EXECUTION"
            ):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        "Market execution pada akun LIVE wajib konfirmasi eksplisit dan frasa "
                        "'ENABLE LIVE MARKET EXECUTION'."
                    ),
                )
            acct.live_market_execution_confirmed_at = datetime.now(UTC)
    elif not payload.market_execution_enabled:
        acct.live_market_execution_confirmed_at = None

    resolved_mode = (
        payload.ai_operating_mode.upper()
        if payload.ai_operating_mode
        else ("FULL_AI" if payload.full_ai_mode_enabled else "STANDARD")
    )
    acct.ai_enabled = payload.ai_enabled
    acct.ai_operating_mode = resolved_mode
    acct.full_ai_mode_enabled = resolved_mode in ("FULL_AI", "HYBRID")
    acct.market_execution_enabled = payload.market_execution_enabled
    acct.max_pending_modifications = payload.max_pending_modifications
    acct.pending_reanalysis_cooldown_sec = payload.pending_reanalysis_cooldown_sec
    acct.max_market_slippage_points = payload.max_market_slippage_points
    acct.full_ai_min_confidence = payload.min_confidence
    if payload.custom_playbook is not None:
        acct.ai_custom_playbook_json = payload.custom_playbook.model_dump()
    eff_playbook = normalize_full_ai_playbook(getattr(acct, "ai_custom_playbook_json", None))

    await record_audit(
        db,
        event_type="FULL_AI_MODE_CONFIG_UPDATED",
        resource_type="broker_account",
        actor_type="USER",
        user_id=current_user.id,
        broker_account_id=acct.id,
        resource_id=acct.id,
        severity="WARNING" if payload.market_execution_enabled else "INFO",
        details={
            "ai_enabled": acct.ai_enabled,
            "ai_operating_mode": acct.ai_operating_mode,
            "full_ai_mode_enabled": acct.full_ai_mode_enabled,
            "market_execution_enabled": acct.market_execution_enabled,
            "live_market_confirmed": acct.live_market_execution_confirmed_at is not None,
            "max_pending_modifications": acct.max_pending_modifications,
            "pending_reanalysis_cooldown_sec": acct.pending_reanalysis_cooldown_sec,
            "max_market_slippage_points": acct.max_market_slippage_points,
            "min_confidence": acct.full_ai_min_confidence,
            "custom_playbook_enabled": eff_playbook["enabled"],
            "custom_playbook_preset": eff_playbook["preset"],
        },
    )
    await db.commit()
    return {
        "account_id": acct.id,
        "ai_enabled": acct.ai_enabled,
        "ai_operating_mode": acct.ai_operating_mode,
        "full_ai_mode_enabled": acct.full_ai_mode_enabled,
        "market_execution_enabled": acct.market_execution_enabled,
        "live_market_execution_confirmed": acct.live_market_execution_confirmed_at is not None,
        "max_pending_modifications": acct.max_pending_modifications,
        "pending_reanalysis_cooldown_sec": acct.pending_reanalysis_cooldown_sec,
        "max_market_slippage_points": acct.max_market_slippage_points,
        "min_confidence": acct.full_ai_min_confidence,
        "custom_playbook": eff_playbook,
    }


def _resolve_preview_tf(active_mode: str | None) -> str:
    mode_cfg = default_mode_configs().get(str(active_mode or "INTRADAY").upper(), default_mode_configs()["INTRADAY"])
    return str(getattr(mode_cfg, "entry_tf", "M5") or "M5").upper()


@router.get("/full-mode/prompt-preview")
async def get_full_ai_prompt_preview(
    account_id: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Return the exact live rendered Full-AI system prompt for the user's saved account settings."""
    acct = await get_owned_account(db, user_id=current_user.id, account_id=account_id)
    risk_res = await db.execute(select(RiskSetting).where(RiskSetting.broker_account_id == acct.id))
    risk_cfg = risk_res.scalar_one_or_none()
    risk_mode = str(risk_cfg.risk_mode if risk_cfg and risk_cfg.risk_mode else "PROTECTED").upper()
    primary_tf = _resolve_preview_tf(acct.active_mode)
    allow_mkt = bool(
        acct.market_execution_enabled
        and (acct.environment.upper() != "LIVE" or acct.live_market_execution_confirmed_at is not None)
    )
    eff_playbook = normalize_full_ai_playbook(getattr(acct, "ai_custom_playbook_json", None))
    rendered = build_full_ai_system_prompt(
        acct.active_symbol,
        primary_tf,
        allow_market_execution=allow_mkt,
        risk_mode=risk_mode,
        min_confidence=float(acct.full_ai_min_confidence),
        custom_playbook=eff_playbook,
    )
    return {
        "account_id": acct.id,
        "symbol": acct.active_symbol,
        "primary_tf": primary_tf,
        "risk_mode": risk_mode,
        "market_execution_enabled": allow_mkt,
        "min_confidence": float(acct.full_ai_min_confidence),
        "custom_playbook": eff_playbook,
        "system_prompt": rendered,
    }


@router.post("/full-mode/prompt-preview")
async def preview_draft_full_ai_prompt(
    payload: FullAICustomPlaybook | None = None,
    account_id: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Preview the rendered Full-AI system prompt using an unsaved custom playbook draft."""
    acct = await get_owned_account(db, user_id=current_user.id, account_id=account_id)
    risk_res = await db.execute(select(RiskSetting).where(RiskSetting.broker_account_id == acct.id))
    risk_cfg = risk_res.scalar_one_or_none()
    risk_mode = str(risk_cfg.risk_mode if risk_cfg and risk_cfg.risk_mode else "PROTECTED").upper()
    primary_tf = _resolve_preview_tf(acct.active_mode)
    allow_mkt = bool(
        acct.market_execution_enabled
        and (acct.environment.upper() != "LIVE" or acct.live_market_execution_confirmed_at is not None)
    )
    eff_playbook = (
        payload.model_dump()
        if payload is not None
        else normalize_full_ai_playbook(getattr(acct, "ai_custom_playbook_json", None))
    )
    rendered = build_full_ai_system_prompt(
        acct.active_symbol,
        primary_tf,
        allow_market_execution=allow_mkt,
        risk_mode=risk_mode,
        min_confidence=float(acct.full_ai_min_confidence),
        custom_playbook=eff_playbook,
    )
    return {
        "account_id": acct.id,
        "symbol": acct.active_symbol,
        "primary_tf": primary_tf,
        "risk_mode": risk_mode,
        "market_execution_enabled": allow_mkt,
        "min_confidence": float(acct.full_ai_min_confidence),
        "custom_playbook": eff_playbook,
        "system_prompt": rendered,
    }


@router.post("/full-mode/analyze")
async def trigger_full_ai_analysis(
    account_id: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    allowed, _ = rate_limiter.allow(f"ai_manual:{current_user.id}", limit=20, window_seconds=60)
    if not allowed:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Terlalu banyak permintaan analisis AI manual. Tunggu 1 menit.")
    acct = await get_owned_account(db, user_id=current_user.id, account_id=account_id)
    if not getattr(acct, "ai_enabled", True):
        return {
            "mode": "FULL_AI_ANALYSIS",
            "status": "AI_PAUSED",
            "correlation_id": "ai_paused",
            "ai_called": False,
            "decision": None,
            "market_bias": None,
            "confidence": None,
            "command_id": None,
            "reason": "AI Center sedang dimatikan (AI Aktif: OFF). Nyalakan toggle AI Aktif terlebih dahulu.",
        }
    mt5_res = await db.execute(select(MT5Connection).where(MT5Connection.broker_account_id == acct.id))
    mt5 = mt5_res.scalar_one_or_none()
    snap_res = await db.execute(
        select(AccountSnapshot)
        .where(AccountSnapshot.broker_account_id == acct.id)
        .order_by(AccountSnapshot.created_at.desc())
        .limit(1)
    )
    risk_res = await db.execute(select(RiskSetting).where(RiskSetting.broker_account_id == acct.id))
    lot_res = await db.execute(select(LotSetting).where(LotSetting.broker_account_id == acct.id))
    mode_cfg = default_mode_configs().get(acct.active_mode, default_mode_configs()["INTRADAY"])

    candles_by_tf = {
        "H4": await _load_account_tf_candles(db, account_id=acct.id, symbol=acct.active_symbol, timeframe="H4"),
        "H1": await _load_account_tf_candles(db, account_id=acct.id, symbol=acct.active_symbol, timeframe="H1"),
        "M30": await _load_account_tf_candles(db, account_id=acct.id, symbol=acct.active_symbol, timeframe="M30"),
        "M15": await _load_account_tf_candles(db, account_id=acct.id, symbol=acct.active_symbol, timeframe="M15"),
        "M5": await _load_account_tf_candles(db, account_id=acct.id, symbol=acct.active_symbol, timeframe="M5"),
        "M1": await _load_account_tf_candles(db, account_id=acct.id, symbol=acct.active_symbol, timeframe="M1", limit=60),
    }

    active_cycle = await trade_cycle_manager.get_active_cycle(db, acct.id)
    if active_cycle is not None:
        return {
            "mode": "DUAL_AI_CONSENSUS" if str(acct.ai_operating_mode).upper() == "DUAL_AI" else "FULL_AI_ANALYSIS",
            "status": "BLOCKED_LOCK",
            "correlation_id": active_cycle.setup_id,
            "ai_called": False,
            "decision": None,
            "market_bias": None,
            "confidence": None,
            "command_id": active_cycle.active_command_id,
            "reason": (
                f"Order/posisi aktif sedang berjalan ({active_cycle.state}). "
                "Tidak dilakukan cancel/re-analisa; AI menunggu posisi close dulu agar hemat token."
            ),
        }

    if str(acct.ai_operating_mode).upper() == "DUAL_AI":
        dual_out = await run_dual_ai_pipeline(
            db,
            account=acct,
            mt5_conn=mt5,
            latest_snapshot=snap_res.scalar_one_or_none(),
            risk_setting=risk_res.scalar_one_or_none(),
            lot_setting=lot_res.scalar_one_or_none(),
            mode_config=mode_cfg,
            candles_by_tf=candles_by_tf,
            trigger_reason="MANUAL_USER_ANALYSIS",
        )
        await db.commit()
        return {
            "mode": "DUAL_AI_CONSENSUS",
            "status": dual_out.status,
            "correlation_id": dual_out.correlation_id,
            "ai_called": dual_out.run is not None,
            "decision": dual_out.run.consensus_status if dual_out.run else None,
            "market_bias": dual_out.run.ai2_blind_bias if dual_out.run else None,
            "confidence": dual_out.run.ai1_confidence if dual_out.run else None,
            "command_id": dual_out.command.command_id if dual_out.command else None,
            "run_id": dual_out.run.id if dual_out.run else None,
            "reason": dual_out.reason,
        }

    out = await run_full_ai_decision_pipeline(
        db,
        account=acct,
        mt5_conn=mt5,
        latest_snapshot=snap_res.scalar_one_or_none(),
        risk_setting=risk_res.scalar_one_or_none(),
        lot_setting=lot_res.scalar_one_or_none(),
        mode_config=mode_cfg,
        candles_by_tf=candles_by_tf,
        trigger_reason="MANUAL_USER_ANALYSIS",
    )
    await db.commit()
    return {
        "mode": "FULL_AI_ANALYSIS",
        "status": out.status,
        "correlation_id": out.correlation_id,
        "ai_called": out.ai_called,
        "decision": out.decision.decision.value if out.decision else None,
        "market_bias": out.decision.market_bias.value if out.decision else None,
        "confidence": out.decision.confidence if out.decision else None,
        "command_id": out.command.command_id if out.command else None,
        "reason": out.reason,
    }


@router.get("/full-mode/history")
async def list_full_ai_history(
    account_id: str | None = Query(default=None),
    limit: int = Query(default=30, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    acct = await get_owned_account(db, user_id=current_user.id, account_id=account_id)
    res = await db.execute(
        select(AIAnalysis)
        .where(
            AIAnalysis.broker_account_id == acct.id,
            AIAnalysis.analysis_mode == "FULL_AI_ANALYSIS",
        )
        .order_by(AIAnalysis.created_at.desc())
        .limit(limit)
    )
    return [
        {
            "id": row.id,
            "correlation_id": row.correlation_id,
            "symbol": row.symbol or acct.active_symbol,
            "timeframe": row.timeframe or "M5",
            "decision": row.decision,
            "market_bias": row.market_bias,
            "market_condition": row.market_condition,
            "entry_type": row.entry_type,
            "confidence": row.confidence_score,
            "entry_price": (row.entry_assessment_json or {}).get("entry_price"),
            "stop_loss": (row.stop_loss_json or {}).get("price"),
            "take_profit": (row.take_profit_json or {}).get("price"),
            "risk_reward": row.risk_reward,
            "risk_status": row.risk_status,
            "reason": row.reasoning_summary,
            "analysis": _format_analysis_details(row.analysis_details_json),
            "provider_slug": row.provider_slug,
            "model_id": row.model_id,
            "latency_ms": row.latency_ms,
            "created_at": row.created_at.isoformat(),
        }
        for row in res.scalars().all()
    ]


@router.get("/full-mode/pending-evaluations")
async def list_pending_evaluations(
    account_id: str | None = Query(default=None),
    limit: int = Query(default=30, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    acct = await get_owned_account(db, user_id=current_user.id, account_id=account_id)
    res = await db.execute(
        select(PendingOrderEvaluation)
        .where(PendingOrderEvaluation.broker_account_id == acct.id)
        .order_by(PendingOrderEvaluation.created_at.desc())
        .limit(limit)
    )
    return [
        {
            "id": ev.id,
            "correlation_id": ev.correlation_id,
            "broker_ticket": ev.broker_ticket,
            "symbol": ev.symbol,
            "trigger_reason": ev.trigger_reason,
            "ai_action": ev.ai_action,
            "thesis_status": ev.thesis_status,
            "confidence": ev.confidence,
            "previous_entry": ev.previous_entry,
            "previous_sl": ev.previous_sl,
            "previous_tp": ev.previous_tp,
            "proposed_entry": ev.proposed_entry,
            "proposed_sl": ev.proposed_sl,
            "proposed_tp": ev.proposed_tp,
            "reason": ev.reason,
            "invalidation_reason": ev.invalidation_reason,
            "risk_approved": ev.risk_approved,
            "risk_rejection_reasons": ev.risk_rejection_reasons_json or [],
            "execution_status": ev.execution_status,
            "ai_provider_slug": ev.ai_provider_slug,
            "ai_model_id": ev.ai_model_id,
            "created_at": ev.created_at.isoformat(),
        }
        for ev in res.scalars().all()
    ]


# ---------------------------------------------------------------------------
# DBS TRADE v2.1.0 — Dual-AI Institutional Trading Intelligence Endpoints
# ---------------------------------------------------------------------------
def _serialize_dual_ai_run(
    run: DualAIConsensusRun,
    *,
    realized_pnl_usd: float | None = None,
    closed_deals_count: int = 0,
) -> dict[str, Any]:
    return {
        "id": run.id,
        "correlation_id": run.correlation_id,
        "broker_account_id": run.broker_account_id,
        "trade_cycle_id": run.trade_cycle_id,
        "trade_command_id": run.trade_command_id,
        "symbol": run.symbol,
        "timeframe": run.timeframe,
        "trigger_reason": run.trigger_reason,
        "execution_mode": run.execution_mode,
        "snapshot_hash": run.snapshot_hash,
        "snapshot_bid": run.snapshot_bid,
        "snapshot_ask": run.snapshot_ask,
        "snapshot_spread_points": run.snapshot_spread_points,
        "snapshot_timestamp_utc": run.snapshot_timestamp_utc.isoformat() if run.snapshot_timestamp_utc else None,
        "ai1": {
            "provider_slug": run.ai1_provider_slug,
            "model_id": run.ai1_model_id,
            "status": run.ai1_status,
            "direction": run.ai1_direction,
            "order_type": run.ai1_order_type,
            "entry_price": run.ai1_entry_price,
            "entry_zone_low": run.ai1_entry_zone_low,
            "entry_zone_high": run.ai1_entry_zone_high,
            "stop_loss": run.ai1_stop_loss,
            "take_profit_1": run.ai1_take_profit_1,
            "take_profit_2": run.ai1_take_profit_2,
            "take_profit_3": run.ai1_take_profit_3,
            "risk_reward": run.ai1_risk_reward,
            "confidence": run.ai1_confidence,
            "reason": run.ai1_reason,
            "invalidation": run.ai1_invalidation,
            "analysis": _format_analysis_details(run.ai1_analysis_json),
            "latency_ms": run.ai1_latency_ms,
            "prompt_tokens": run.ai1_prompt_tokens,
            "completion_tokens": run.ai1_completion_tokens,
            "total_tokens": run.ai1_total_tokens,
            "estimated_cost_usd": run.ai1_estimated_cost_usd,
            "error_code": run.ai1_error_code,
        },
        "ai2": {
            "provider_slug": run.ai2_provider_slug,
            "model_id": run.ai2_model_id,
            "status": run.ai2_status,
            "blind_bias": run.ai2_blind_bias,
            "blind_tradable": run.ai2_blind_tradable,
            "blind_confidence": run.ai2_blind_confidence,
            "blind_summary": run.ai2_blind_summary,
            "blind_trap_risk": run.ai2_blind_trap_risk,
            "verdict": run.ai2_verdict,
            "direction_agreed": run.ai2_direction_agreed,
            "confidence": run.ai2_confidence,
            "critique": run.ai2_critique,
            "differences": list(run.ai2_differences_json or []),
            "stage2_called": run.ai2_stage2_called,
            "latency_ms": run.ai2_latency_ms,
            "prompt_tokens": run.ai2_prompt_tokens,
            "completion_tokens": run.ai2_completion_tokens,
            "total_tokens": run.ai2_total_tokens,
            "estimated_cost_usd": run.ai2_estimated_cost_usd,
            "error_code": run.ai2_error_code,
        },
        "consensus": {
            "status": run.consensus_status,
            "direction": run.consensus_direction,
            "reason": run.consensus_reason,
            "signal_valid_until": run.signal_valid_until.isoformat() if run.signal_valid_until else None,
            "approval_status": run.approval_status,
            "approved_at": run.approved_at.isoformat() if run.approved_at else None,
            "execution_status": run.execution_status,
            "execution_price": run.execution_price,
            "risk_status": run.risk_status,
            "risk_rejections": list(run.risk_rejections_json or []),
            "reanalysis_of_run_id": run.reanalysis_of_run_id,
        },
        "metrics": {
            "total_latency_ms": run.total_latency_ms,
            "total_tokens": run.total_tokens,
            "total_estimated_cost_usd": run.total_estimated_cost_usd,
            "realized_pnl_usd": realized_pnl_usd,
            "closed_deals_count": closed_deals_count,
        },
        "created_at": run.created_at.isoformat(),
    }


async def _load_cycle_realized_pnl_map(
    db: AsyncSession,
    *,
    broker_account_id: str,
    cycle_ids: list[str],
) -> dict[str, tuple[float, int]]:
    """Return map {trade_cycle_id: (realized_net_pnl_usd, closed_deals_count)} from authoritative MT5 Deals."""
    clean_ids = [cid for cid in cycle_ids if cid]
    if not clean_ids:
        return {}
    res = await db.execute(
        select(Deal).where(
            Deal.broker_account_id == broker_account_id,
            Deal.trade_cycle_id.in_(clean_ids),
        )
    )
    out: dict[str, list[float]] = {}
    for d in res.scalars().all():
        if (d.entry_type or "").upper() in ("OUT", "INOUT") and d.trade_cycle_id:
            pnl = float(d.profit + d.commission + d.swap + d.fee)
            out.setdefault(d.trade_cycle_id, []).append(pnl)
    return {cid: (round(sum(vals), 2), len(vals)) for cid, vals in out.items()}


async def _compute_dual_ai_scorecard(db: AsyncSession, *, broker_account_id: str) -> dict[str, Any]:
    """Compute real Dual-AI performance scorecard based strictly on persisted runs & verified MT5 Deals."""
    res = await db.execute(
        select(DualAIConsensusRun)
        .where(DualAIConsensusRun.broker_account_id == broker_account_id)
        .order_by(DualAIConsensusRun.created_at.desc())
        .limit(500)
    )
    runs = list(res.scalars().all())
    total_runs = len(runs)
    if total_runs == 0:
        return {
            "total_runs": 0,
            "consensus_approved": 0,
            "rejected_count": 0,
            "conflict_count": 0,
            "wait_or_no_trade_count": 0,
            "error_or_timeout_count": 0,
            "price_drift_or_expired_count": 0,
            "executed_trades": 0,
            "verified_closed_trades": 0,
            "winning_trades": 0,
            "losing_trades": 0,
            "verified_win_rate_pct": 0.0,
            "verified_net_pnl_usd": 0.0,
            "ai1_avg_latency_ms": 0,
            "ai2_avg_latency_ms": 0,
            "ai1_total_tokens": 0,
            "ai2_total_tokens": 0,
            "total_tokens": 0,
            "total_estimated_cost_usd": 0.0,
            "agreement_rate_pct": 0.0,
        }

    consensus_approved = sum(1 for r in runs if r.consensus_status in ("CONSENSUS_BUY", "CONSENSUS_SELL"))
    rejected_count = sum(1 for r in runs if r.consensus_status == "REJECTED")
    conflict_count = sum(1 for r in runs if r.consensus_status == "CONFLICT")
    wait_no_trade = sum(1 for r in runs if r.consensus_status in ("WAIT", "NO_TRADE"))
    error_count = sum(1 for r in runs if r.consensus_status == "HOLD_ERROR")
    drift_expired = sum(1 for r in runs if r.consensus_status in ("EXPIRED", "PRICE_DRIFT_CANCELLED"))
    executed_trades = sum(1 for r in runs if r.execution_status == "QUEUED_MT5")

    cycle_ids = [r.trade_cycle_id for r in runs if r.trade_cycle_id]
    pnl_map = await _load_cycle_realized_pnl_map(db, broker_account_id=broker_account_id, cycle_ids=cycle_ids)
    verified_pnls = [pnl_map[cid][0] for cid in pnl_map]
    winning_trades = sum(1 for p in verified_pnls if p > 0)
    losing_trades = sum(1 for p in verified_pnls if p < 0)
    verified_closed = len(verified_pnls)
    win_rate = round((winning_trades / verified_closed) * 100.0, 2) if verified_closed > 0 else 0.0
    net_pnl = round(sum(verified_pnls), 2)

    actionable_ai1 = sum(1 for r in runs if r.ai1_direction in ("BUY", "SELL"))
    agreement_rate = round((consensus_approved / actionable_ai1) * 100.0, 1) if actionable_ai1 > 0 else 0.0

    return {
        "total_runs": total_runs,
        "consensus_approved": consensus_approved,
        "rejected_count": rejected_count,
        "conflict_count": conflict_count,
        "wait_or_no_trade_count": wait_no_trade,
        "error_or_timeout_count": error_count,
        "price_drift_or_expired_count": drift_expired,
        "executed_trades": executed_trades,
        "verified_closed_trades": verified_closed,
        "winning_trades": winning_trades,
        "losing_trades": losing_trades,
        "verified_win_rate_pct": win_rate,
        "verified_net_pnl_usd": net_pnl,
        "ai1_avg_latency_ms": int(sum(r.ai1_latency_ms for r in runs) / total_runs),
        "ai2_avg_latency_ms": int(sum(r.ai2_latency_ms for r in runs) / total_runs),
        "ai1_total_tokens": sum(r.ai1_total_tokens for r in runs),
        "ai2_total_tokens": sum(r.ai2_total_tokens for r in runs),
        "total_tokens": sum(r.total_tokens for r in runs),
        "total_estimated_cost_usd": round(sum(r.total_estimated_cost_usd for r in runs), 6),
        "agreement_rate_pct": agreement_rate,
    }


@router.get("/dual-mode/status")
async def get_dual_ai_status(
    account_id: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    acct = await get_owned_account(db, user_id=current_user.id, account_id=account_id)
    mt5_res = await db.execute(select(MT5Connection).where(MT5Connection.broker_account_id == acct.id))
    mt5 = mt5_res.scalar_one_or_none()
    risk_res = await db.execute(select(RiskSetting).where(RiskSetting.broker_account_id == acct.id))
    risk_cfg = risk_res.scalar_one_or_none()
    active_cycle = await trade_cycle_manager.get_active_cycle(db, acct.id)

    active_cfg_res = await db.execute(select(AIActiveConfig).where(AIActiveConfig.user_id == current_user.id))
    active_cfg = active_cfg_res.scalar_one_or_none()

    async def _describe_slot(cred_id: str | None, stored_slug: str | None, stored_model: str | None) -> dict[str, Any]:
        eff_cred_id = cred_id or (active_cfg.credential_id if active_cfg else None)
        using_fallback = cred_id is None
        cred_label = None
        provider_slug = stored_slug
        provider_name = None
        model_id = stored_model or (active_cfg.model_id if active_cfg and using_fallback else None)
        if eff_cred_id:
            cred = await db.get(AICredential, eff_cred_id)
            if cred and cred.user_id == current_user.id:
                cred_label = cred.label
                prov = await db.get(AIProvider, cred.provider_id)
                if prov:
                    provider_slug = prov.slug
                    provider_name = prov.display_name
            else:
                eff_cred_id = None
        return {
            "credential_id": eff_cred_id,
            "credential_label": cred_label,
            "provider_slug": provider_slug,
            "provider_name": provider_name,
            "model_id": model_id,
            "using_default_fallback": using_fallback,
            "configured": bool(eff_cred_id and model_id),
        }

    ai1_slot = await _describe_slot(
        acct.dual_ai_ai1_credential_id, acct.dual_ai_ai1_provider_slug, acct.dual_ai_ai1_model_id
    )
    ai2_slot = await _describe_slot(
        acct.dual_ai_ai2_credential_id, acct.dual_ai_ai2_provider_slug, acct.dual_ai_ai2_model_id
    )
    same_model_warning = bool(
        ai1_slot["configured"]
        and ai2_slot["configured"]
        and ai1_slot["provider_slug"] == ai2_slot["provider_slug"]
        and ai1_slot["model_id"] == ai2_slot["model_id"]
    )

    latest_res = await db.execute(
        select(DualAIConsensusRun)
        .where(DualAIConsensusRun.broker_account_id == acct.id)
        .order_by(DualAIConsensusRun.created_at.desc())
        .limit(1)
    )
    latest_run = latest_res.scalar_one_or_none()

    pending_res = await db.execute(
        select(DualAIConsensusRun)
        .where(
            DualAIConsensusRun.broker_account_id == acct.id,
            DualAIConsensusRun.approval_status == "PENDING_USER",
            DualAIConsensusRun.consensus_status.in_(["CONSENSUS_BUY", "CONSENSUS_SELL"]),
        )
        .order_by(DualAIConsensusRun.created_at.desc())
        .limit(1)
    )
    pending_run = pending_res.scalar_one_or_none()
    if pending_run and pending_run.signal_valid_until is not None:
        vu = pending_run.signal_valid_until if pending_run.signal_valid_until.tzinfo else pending_run.signal_valid_until.replace(tzinfo=UTC)
        if datetime.now(UTC) > vu:
            pending_run = None

    cycle_ids = [r.trade_cycle_id for r in (latest_run, pending_run) if r and r.trade_cycle_id]
    pnl_map = await _load_cycle_realized_pnl_map(db, broker_account_id=acct.id, cycle_ids=cycle_ids)

    scorecard = await _compute_dual_ai_scorecard(db, broker_account_id=acct.id)

    return {
        "account_id": acct.id,
        "environment": acct.environment,
        "symbol": acct.active_symbol,
        "is_active_mode": str(acct.ai_operating_mode).upper() == "DUAL_AI",
        "config": {
            "ai_enabled": bool(acct.ai_enabled),
            "ai_operating_mode": str(acct.ai_operating_mode).upper(),
            "execution_mode": str(acct.dual_ai_execution_mode).upper(),
            "market_execution_enabled": bool(acct.market_execution_enabled),
            "live_market_execution_confirmed": acct.live_market_execution_confirmed_at is not None,
            "scanner_prefilter": bool(acct.dual_ai_scanner_prefilter),
            "auto_reanalysis": bool(acct.dual_ai_auto_reanalysis),
            "timeout_sec": int(acct.dual_ai_timeout_sec),
            "max_retries": int(acct.dual_ai_max_retries),
            "signal_ttl_sec": int(acct.dual_ai_signal_ttl_sec),
            "min_confidence": float(acct.dual_ai_min_confidence),
            "max_price_drift_points": float(acct.dual_ai_max_price_drift_points),
            "ai1": ai1_slot,
            "ai2": ai2_slot,
            "same_model_warning": same_model_warning,
        },
        "safety_status": {
            "risk_engine_active": bool(risk_cfg and risk_cfg.configured_by_user and risk_cfg.risk_mode != "OFF"),
            "single_active_cycle_lock": active_cycle.state if active_cycle else "IDLE",
            "is_cycle_locked": active_cycle is not None,
            "mt5_ea_status": mt5.connection_status if mt5 else "DISCONNECTED",
            "reconciliation_status": mt5.reconciliation_status if mt5 else "UNKNOWN",
            "emergency_stop_active": acct.emergency_stop_active,
            "auto_trading_enabled": acct.auto_trading_enabled,
        },
        "latest_run": (
            _serialize_dual_ai_run(
                latest_run,
                realized_pnl_usd=pnl_map[latest_run.trade_cycle_id][0] if latest_run.trade_cycle_id in pnl_map else None,
                closed_deals_count=pnl_map[latest_run.trade_cycle_id][1] if latest_run.trade_cycle_id in pnl_map else 0,
            )
            if latest_run
            else None
        ),
        "pending_approval_run": (
            _serialize_dual_ai_run(pending_run) if pending_run else None
        ),
        "scorecard": scorecard,
    }


@router.put("/dual-mode/config")
async def update_dual_ai_config(
    payload: DualAIConfigUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    acct = await get_owned_account(db, user_id=current_user.id, account_id=payload.account_id)

    # Strict LIVE market execution confirmation guard (never bypassed!)
    if payload.market_execution_enabled and acct.environment.upper() == "LIVE":
        # BUG-004: Only demand confirmation phrase when LIVE market execution is not yet confirmed
        if acct.live_market_execution_confirmed_at is None:
            if (
                not payload.confirm_live_market_execution
                or payload.confirmation_phrase.strip().upper() != "ENABLE LIVE MARKET EXECUTION"
            ):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        "Market execution pada akun LIVE wajib konfirmasi eksplisit dan frasa "
                        "'ENABLE LIVE MARKET EXECUTION'."
                    ),
                )
            acct.live_market_execution_confirmed_at = datetime.now(UTC)
    elif not payload.market_execution_enabled:
        acct.live_market_execution_confirmed_at = None

    # Strict user ownership validation on BOTH AI 1 & AI 2 BYOK credentials (zero IDOR!)
    async def _validate_cred(cred_id: str | None, role_label: str) -> tuple[str | None, str | None]:
        if not cred_id:
            return None, None
        cred = await db.get(AICredential, cred_id)
        if cred is None or cred.user_id != current_user.id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"BYOK credential untuk {role_label} tidak ditemukan atau bukan milik akun ini.",
            )
        prov = await db.get(AIProvider, cred.provider_id)
        return cred.id, (prov.slug if prov else "custom")

    ai1_cid, ai1_slug = await _validate_cred(payload.ai1_credential_id, "AI 1 (Primary Analyst)")
    ai2_cid, ai2_slug = await _validate_cred(payload.ai2_credential_id, "AI 2 (Independent Validator)")

    acct.ai_enabled = payload.ai_enabled
    if payload.activate_dual_ai_mode:
        acct.ai_operating_mode = "DUAL_AI"
        acct.full_ai_mode_enabled = False
    acct.dual_ai_execution_mode = payload.execution_mode.upper()
    acct.market_execution_enabled = payload.market_execution_enabled
    acct.dual_ai_scanner_prefilter = payload.scanner_prefilter
    acct.dual_ai_auto_reanalysis = payload.auto_reanalysis
    acct.dual_ai_timeout_sec = payload.timeout_sec
    acct.dual_ai_max_retries = payload.max_retries
    acct.dual_ai_signal_ttl_sec = payload.signal_ttl_sec
    acct.dual_ai_min_confidence = payload.min_confidence
    acct.dual_ai_max_price_drift_points = payload.max_price_drift_points
    acct.dual_ai_ai1_credential_id = ai1_cid
    acct.dual_ai_ai1_provider_slug = ai1_slug
    acct.dual_ai_ai1_model_id = payload.ai1_model_id.strip() if payload.ai1_model_id else None
    acct.dual_ai_ai2_credential_id = ai2_cid
    acct.dual_ai_ai2_provider_slug = ai2_slug
    acct.dual_ai_ai2_model_id = payload.ai2_model_id.strip() if payload.ai2_model_id else None

    await record_audit(
        db,
        event_type="DUAL_AI_CONFIG_UPDATED",
        resource_type="broker_account",
        actor_type="USER",
        user_id=current_user.id,
        broker_account_id=acct.id,
        resource_id=acct.id,
        severity="WARNING" if payload.execution_mode.upper() == "AUTOMATIC" else "INFO",
        details={
            "ai_operating_mode": acct.ai_operating_mode,
            "execution_mode": acct.dual_ai_execution_mode,
            "ai1_provider": ai1_slug,
            "ai1_model": acct.dual_ai_ai1_model_id,
            "ai2_provider": ai2_slug,
            "ai2_model": acct.dual_ai_ai2_model_id,
            "min_confidence": acct.dual_ai_min_confidence,
            "timeout_sec": acct.dual_ai_timeout_sec,
            "max_retries": acct.dual_ai_max_retries,
            "signal_ttl_sec": acct.dual_ai_signal_ttl_sec,
            "scanner_prefilter": acct.dual_ai_scanner_prefilter,
            "auto_reanalysis": acct.dual_ai_auto_reanalysis,
            "max_price_drift_points": acct.dual_ai_max_price_drift_points,
        },
    )
    await db.commit()
    return await get_dual_ai_status(account_id=acct.id, current_user=current_user, db=db)


@router.post("/dual-mode/analyze")
async def trigger_dual_ai_analysis(
    account_id: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    allowed, _ = rate_limiter.allow(f"ai_manual:{current_user.id}", limit=20, window_seconds=60)
    if not allowed:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Terlalu banyak permintaan analisis AI manual. Tunggu 1 menit.")
    acct = await get_owned_account(db, user_id=current_user.id, account_id=account_id)
    if not acct.ai_enabled:
        return {
            "mode": "DUAL_AI_CONSENSUS",
            "status": "AI_PAUSED",
            "correlation_id": "ai_paused",
            "run": None,
            "command_id": None,
            "reason": "AI Center sedang dimatikan (AI Aktif: OFF). Nyalakan AI Master terlebih dahulu.",
        }

    mt5_res = await db.execute(select(MT5Connection).where(MT5Connection.broker_account_id == acct.id))
    mt5 = mt5_res.scalar_one_or_none()
    snap_res = await db.execute(
        select(AccountSnapshot)
        .where(AccountSnapshot.broker_account_id == acct.id)
        .order_by(AccountSnapshot.created_at.desc())
        .limit(1)
    )
    risk_res = await db.execute(select(RiskSetting).where(RiskSetting.broker_account_id == acct.id))
    lot_res = await db.execute(select(LotSetting).where(LotSetting.broker_account_id == acct.id))
    mode_cfg = default_mode_configs().get(acct.active_mode, default_mode_configs()["INTRADAY"])

    candles_by_tf = {
        "H4": await _load_account_tf_candles(db, account_id=acct.id, symbol=acct.active_symbol, timeframe="H4"),
        "H1": await _load_account_tf_candles(db, account_id=acct.id, symbol=acct.active_symbol, timeframe="H1"),
        "M30": await _load_account_tf_candles(db, account_id=acct.id, symbol=acct.active_symbol, timeframe="M30"),
        "M15": await _load_account_tf_candles(db, account_id=acct.id, symbol=acct.active_symbol, timeframe="M15"),
        "M5": await _load_account_tf_candles(db, account_id=acct.id, symbol=acct.active_symbol, timeframe="M5"),
        "M1": await _load_account_tf_candles(db, account_id=acct.id, symbol=acct.active_symbol, timeframe="M1", limit=60),
    }

    out = await run_dual_ai_pipeline(
        db,
        account=acct,
        mt5_conn=mt5,
        latest_snapshot=snap_res.scalar_one_or_none(),
        risk_setting=risk_res.scalar_one_or_none(),
        lot_setting=lot_res.scalar_one_or_none(),
        mode_config=mode_cfg,
        candles_by_tf=candles_by_tf,
        trigger_reason="MANUAL_USER_ANALYSIS",
    )
    await db.commit()
    return {
        "mode": "DUAL_AI_CONSENSUS",
        "status": out.status,
        "correlation_id": out.correlation_id,
        "command_id": out.command.command_id if out.command else None,
        "run": _serialize_dual_ai_run(out.run) if out.run else None,
        "reason": out.reason,
    }


@router.get("/dual-mode/history")
async def list_dual_ai_history(
    account_id: str | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    acct = await get_owned_account(db, user_id=current_user.id, account_id=account_id)
    res = await db.execute(
        select(DualAIConsensusRun)
        .where(DualAIConsensusRun.broker_account_id == acct.id)
        .order_by(DualAIConsensusRun.created_at.desc())
        .limit(limit)
    )
    runs = list(res.scalars().all())
    cycle_ids = [r.trade_cycle_id for r in runs if r.trade_cycle_id]
    pnl_map = await _load_cycle_realized_pnl_map(db, broker_account_id=acct.id, cycle_ids=cycle_ids)
    return [
        _serialize_dual_ai_run(
            r,
            realized_pnl_usd=pnl_map[r.trade_cycle_id][0] if r.trade_cycle_id in pnl_map else None,
            closed_deals_count=pnl_map[r.trade_cycle_id][1] if r.trade_cycle_id in pnl_map else 0,
        )
        for r in runs
    ]


@router.post("/dual-mode/runs/{run_id}/approve")
async def approve_dual_ai_run(
    run_id: str,
    account_id: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    acct = await get_owned_account(db, user_id=current_user.id, account_id=account_id)
    run = await db.get(DualAIConsensusRun, run_id)
    if run is None or run.user_id != current_user.id or run.broker_account_id != acct.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sinyal Dual-AI tidak ditemukan.")
    # AI-009: Atomic compare-and-swap claim so concurrent double-clicks cannot dispatch duplicate orders
    claim_res = await db.execute(
        update(DualAIConsensusRun)
        .where(
            DualAIConsensusRun.id == run_id,
            DualAIConsensusRun.user_id == current_user.id,
            DualAIConsensusRun.broker_account_id == acct.id,
            DualAIConsensusRun.approval_status == "PENDING_USER",
        )
        .values(approval_status="PROCESSING")
    )
    if int(getattr(claim_res, "rowcount", 0) or 0) != 1:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Sinyal tidak sedang menunggu persetujuan (status={run.approval_status}).",
        )
    await db.flush()
    await db.refresh(run)

    mt5_res = await db.execute(select(MT5Connection).where(MT5Connection.broker_account_id == acct.id))
    snap_res = await db.execute(
        select(AccountSnapshot)
        .where(AccountSnapshot.broker_account_id == acct.id)
        .order_by(AccountSnapshot.created_at.desc())
        .limit(1)
    )
    risk_res = await db.execute(select(RiskSetting).where(RiskSetting.broker_account_id == acct.id))
    lot_res = await db.execute(select(LotSetting).where(LotSetting.broker_account_id == acct.id))
    mode_cfg = default_mode_configs().get(acct.active_mode, default_mode_configs()["INTRADAY"])

    m5_bars = await _load_account_tf_candles(db, account_id=acct.id, symbol=acct.active_symbol, timeframe="M5", limit=5)
    # AI-008: Never fabricate fresh datetime.now(UTC) when candle timestamps are missing — fail closed as stale!
    latest_candle_utc = m5_bars[-1].time_utc if m5_bars else (run.snapshot_timestamp_utc or datetime(1970, 1, 1, tzinfo=UTC))

    dispatch = await dispatch_dual_ai_run_to_mt5(
        db,
        run=run,
        account=acct,
        mt5_conn=mt5_res.scalar_one_or_none(),
        latest_snapshot=snap_res.scalar_one_or_none(),
        risk_setting=risk_res.scalar_one_or_none(),
        lot_setting=lot_res.scalar_one_or_none(),
        mode_config=mode_cfg,
        latest_candle_utc=latest_candle_utc,
        actor_type="USER",
        approved_by_user_id=current_user.id,
    )
    if run.approval_status == "PROCESSING":
        run.approval_status = (
            dispatch.status
            if dispatch.status in ("EXPIRED", "PRICE_DRIFT_CANCELLED", "RISK_REJECTED")
            else "PENDING_USER"
        )
    await db.commit()
    return {
        "status": dispatch.status,
        "command_id": dispatch.command.command_id if dispatch.command else None,
        "drift_points": dispatch.drift_points,
        "reanalysis_recommended": dispatch.status in ("EXPIRED", "PRICE_DRIFT_CANCELLED"),
        "reason": dispatch.reason,
        "run": _serialize_dual_ai_run(run),
    }


@router.post("/dual-mode/runs/{run_id}/reject")
async def reject_dual_ai_run(
    run_id: str,
    account_id: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    acct = await get_owned_account(db, user_id=current_user.id, account_id=account_id)
    run = await db.get(DualAIConsensusRun, run_id)
    if run is None or run.user_id != current_user.id or run.broker_account_id != acct.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sinyal Dual-AI tidak ditemukan.")
    if run.approval_status != "PENDING_USER":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Sinyal tidak sedang menunggu persetujuan (status={run.approval_status}).",
        )

    run.approval_status = "USER_REJECTED"
    run.execution_status = "USER_REJECTED"
    run.approved_by_user_id = current_user.id
    run.approved_at = datetime.now(UTC)

    await record_audit(
        db,
        event_type="DUAL_AI_SIGNAL_REJECTED_BY_USER",
        resource_type="dual_ai_run",
        actor_type="USER",
        user_id=current_user.id,
        broker_account_id=acct.id,
        resource_id=run.id,
        details={"correlation_id": run.correlation_id, "consensus_status": run.consensus_status},
    )
    await db.commit()
    return {
        "status": "USER_REJECTED",
        "reason": "Sinyal Dual-AI dibatalkan secara manual oleh pengguna.",
        "run": _serialize_dual_ai_run(run),
    }


@router.delete("/full-mode/history")
async def clear_full_ai_history(
    scope: str = Query(default="all", pattern="^(all|analyses|pending_evaluations)$"),
    account_id: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Clear user-visible Full AI decision history & pending re-analysis logs without touching active cycles or keys."""
    acct = await get_owned_account(db, user_id=current_user.id, account_id=account_id)
    deleted_analyses = 0
    deleted_evals = 0

    if scope in ("all", "analyses"):
        res_a = await db.execute(
            delete(AIAnalysis).where(
                AIAnalysis.broker_account_id == acct.id,
                AIAnalysis.analysis_mode == "FULL_AI_ANALYSIS",
            )
        )
        deleted_analyses = int(getattr(res_a, "rowcount", 0) or 0)

    if scope in ("all", "pending_evaluations"):
        res_e = await db.execute(
            delete(PendingOrderEvaluation).where(
                PendingOrderEvaluation.broker_account_id == acct.id,
            )
        )
        deleted_evals = int(getattr(res_e, "rowcount", 0) or 0)

    await record_audit(
        db,
        event_type="AI_HISTORY_CLEARED",
        resource_type="broker_account",
        actor_type="USER",
        user_id=current_user.id,
        broker_account_id=acct.id,
        resource_id=acct.id,
        details={
            "scope": scope,
            "deleted_analyses": deleted_analyses,
            "deleted_pending_evaluations": deleted_evals,
        },
    )
    await db.commit()
    return {
        "status": "ok",
        "scope": scope,
        "deleted_analyses": deleted_analyses,
        "deleted_pending_evaluations": deleted_evals,
    }


@router.delete("/dual-mode/history")
async def clear_dual_ai_history(
    account_id: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Clear Dual-AI consensus comparison history logs without affecting active MT5 cycles or BYOK keys."""
    acct = await get_owned_account(db, user_id=current_user.id, account_id=account_id)
    res_runs = await db.execute(
        delete(DualAIConsensusRun).where(
            DualAIConsensusRun.broker_account_id == acct.id,
            DualAIConsensusRun.user_id == current_user.id,
        )
    )
    res_summary = await db.execute(
        delete(AIAnalysis).where(
            AIAnalysis.broker_account_id == acct.id,
            AIAnalysis.analysis_mode == "DUAL_AI_CONSENSUS",
        )
    )
    deleted_runs = int(getattr(res_runs, "rowcount", 0) or 0)
    await record_audit(
        db,
        event_type="DUAL_AI_HISTORY_CLEARED",
        resource_type="broker_account",
        actor_type="USER",
        user_id=current_user.id,
        broker_account_id=acct.id,
        resource_id=acct.id,
        details={
            "deleted_runs": deleted_runs,
            "deleted_summaries": int(getattr(res_summary, "rowcount", 0) or 0),
        },
    )
    await db.commit()
    return {
        "status": "ok",
        "deleted_runs": deleted_runs,
    }
