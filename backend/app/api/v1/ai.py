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
    FullAIModeConfigUpdate,
)
from app.audit.service import record_audit
from app.auth.dependencies import get_current_user, get_owned_account
from app.core.security import SecretCipher, mask_secret
from app.core.url_safety import validate_custom_ai_base_url
from app.database.session import get_db
from app.decision.pipeline import run_full_ai_decision_pipeline, run_pending_order_reanalysis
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
    LotSetting,
    MarketData,
    MT5Connection,
    PendingOrder,
    PendingOrderEvaluation,
    RiskSetting,
    User,
)
from app.strategies.modes import default_mode_configs
from app.trade_cycle.manager import CycleState, trade_cycle_manager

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
    safe_custom_url = validate_custom_ai_base_url(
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
        validate_custom_ai_base_url(cred.custom_base_url, provider_slug=provider.slug, resolve_dns=True)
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
        validate_custom_ai_base_url(cred.custom_base_url, provider_slug=provider.slug, resolve_dns=True)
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
    res = await db.execute(
        select(MarketData)
        .where(
            MarketData.broker_account_id == account_id,
            func.upper(MarketData.symbol) == symbol.strip().upper(),
            MarketData.timeframe == timeframe,
            MarketData.is_closed.is_(True),
        )
        .order_by(MarketData.candle_time_utc.desc())
        .limit(limit)
    )
    rows = list(reversed(res.scalars().all()))
    if not rows:
        latest_sym_res = await db.execute(
            select(MarketData.symbol)
            .where(
                MarketData.broker_account_id == account_id,
                MarketData.timeframe == timeframe,
                MarketData.is_closed.is_(True),
            )
            .order_by(MarketData.candle_time_utc.desc())
            .limit(1)
        )
        alt_sym = latest_sym_res.scalar_one_or_none()
        if alt_sym:
            res2 = await db.execute(
                select(MarketData)
                .where(
                    MarketData.broker_account_id == account_id,
                    func.upper(MarketData.symbol) == alt_sym.upper(),
                    MarketData.timeframe == timeframe,
                    MarketData.is_closed.is_(True),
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
        },
        "safety_status": {
            "risk_engine_active": bool(risk_cfg and risk_cfg.configured_by_user),
            "single_active_cycle_lock": active_cycle.state if active_cycle else "IDLE",
            "is_cycle_locked": active_cycle is not None,
            "mt5_ea_status": mt5.connection_status if mt5 else "DISCONNECTED",
            "reconciliation_status": mt5.reconciliation_status if mt5 else "UNKNOWN",
            "emergency_stop_active": acct.emergency_stop_active,
            "auto_trading_enabled": acct.auto_trading_enabled,
            "market_execution_allowed_now": bool(
                acct.full_ai_mode_enabled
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
    }


@router.post("/full-mode/analyze")
async def trigger_full_ai_analysis(
    account_id: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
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
        "H1": await _load_account_tf_candles(db, account_id=acct.id, symbol=acct.active_symbol, timeframe="H1"),
        "M30": await _load_account_tf_candles(db, account_id=acct.id, symbol=acct.active_symbol, timeframe="M30"),
        "M15": await _load_account_tf_candles(db, account_id=acct.id, symbol=acct.active_symbol, timeframe="M15"),
        "M5": await _load_account_tf_candles(db, account_id=acct.id, symbol=acct.active_symbol, timeframe="M5"),
        "M1": await _load_account_tf_candles(db, account_id=acct.id, symbol=acct.active_symbol, timeframe="M1", limit=60),
    }

    active_cycle = await trade_cycle_manager.get_active_cycle(db, acct.id)
    if active_cycle is not None:
        return {
            "mode": "FULL_AI_ANALYSIS",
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
