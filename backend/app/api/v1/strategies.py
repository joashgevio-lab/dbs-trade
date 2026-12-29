"""REST API router for Strategies, Strategy Builder, Backtesting, and Trading Mode Manager."""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record_audit
from app.auth.dependencies import get_current_user, get_owned_account
from app.core.rate_limit import rate_limiter
from app.database.session import get_db
from app.market_data.validator import Candle
from app.models.entities import (
    BrokerAccount,
    DetectedSetup,
    Strategy,
    StrategyModeProfile,
    StrategyVersion,
    TradeCycle,
    User,
)
from app.strategies.backtest.engine import BacktestBrokerSpec, run_backtest
from app.strategies.modes import ModeConfig, default_mode_configs

router = APIRouter(tags=["Strategies & Trading Modes"])


class StrategyCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    description: str | None = None
    instrument: str = Field(default="XAUUSD", max_length=32)
    modules_config: dict[str, Any] = Field(default_factory=dict)
    weights: dict[str, float] = Field(default_factory=dict)
    thresholds: dict[str, Any] = Field(default_factory=dict)


class StrategyUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = None
    instrument: str | None = Field(default=None, min_length=2, max_length=32)
    is_active: bool | None = None
    modules_config: dict[str, Any] | None = None
    weights: dict[str, float] | None = None
    thresholds: dict[str, Any] | None = None
    notes: str | None = Field(default=None, max_length=500)


class StrategyDuplicateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)


class ModeProfileUpdateRequest(BaseModel):
    mode: str = Field(pattern="^(SCALPING|INTRADAY|SWING)$")
    account_id: str | None = None
    activate_mode: bool = True
    entry_timeframe: str | None = None
    confirmation_timeframe: str | None = None
    higher_timeframe: str | None = None
    score_threshold: float | None = Field(default=None, ge=10.0, le=200.0)
    confluence_threshold: int | None = Field(default=None, ge=1, le=10)
    min_risk_reward: float | None = Field(default=None, ge=1.0, le=20.0)
    max_spread_points: float | None = Field(default=None, ge=1.0, le=500.0)
    max_holding_minutes: int | None = Field(default=None, ge=5, le=20160)
    setup_expiry_minutes: int | None = Field(default=None, ge=5, le=1440)
    pending_order_expiry_minutes: int | None = Field(default=None, ge=5, le=4320)
    allow_overnight: bool | None = None
    allow_weekend: bool | None = None
    allowed_sessions: list[str] | None = None
    active_modules: list[str] | None = None


class BacktestCandleInput(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    time_utc: datetime
    open: float
    high: float
    low: float
    close: float
    tick_volume: int = 0
    spread_points: float = Field(default=15.0, ge=0.0, le=5000.0)
    is_closed: bool = True


class BacktestRunRequest(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    mode: str = Field(default="INTRADAY", pattern="^(SCALPING|INTRADAY|SWING)$")
    initial_balance: float = Field(default=10000.0, gt=0, le=100_000_000.0)
    lot_size: float = Field(default=0.10, gt=0, le=100.0)
    candles: list[BacktestCandleInput] = Field(min_length=25, max_length=5000)


async def _is_strategy_in_active_cycle(db: AsyncSession, *, user_id: str, strategy_id: str) -> bool:
    """Check if any active locked TradeCycle belonging to user currently uses this strategy."""
    acct_ids_res = await db.execute(select(BrokerAccount.id).where(BrokerAccount.user_id == user_id))
    acct_ids = list(acct_ids_res.scalars().all())
    if not acct_ids:
        return False

    direct_res = await db.execute(
        select(TradeCycle.id).where(
            TradeCycle.broker_account_id.in_(acct_ids),
            TradeCycle.is_active_lock.is_(True),
            TradeCycle.strategy_id == strategy_id,
        )
    )
    if direct_res.first() is not None:
        return True

    ver_ids_res = await db.execute(select(StrategyVersion.id).where(StrategyVersion.strategy_id == strategy_id))
    ver_ids = list(ver_ids_res.scalars().all())
    if not ver_ids:
        return False

    active_setup_res = await db.execute(
        select(TradeCycle.setup_id).where(
            TradeCycle.broker_account_id.in_(acct_ids),
            TradeCycle.is_active_lock.is_(True),
        )
    )
    active_setup_ids = list(active_setup_res.scalars().all())
    if not active_setup_ids:
        return False

    via_setup = await db.execute(
        select(DetectedSetup.id).where(
            DetectedSetup.setup_id.in_(active_setup_ids),
            DetectedSetup.strategy_version_id.in_(ver_ids),
        )
    )
    return via_setup.first() is not None


@router.get("/strategies")
async def list_strategies(
    include_archived: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    query = select(Strategy).where(Strategy.user_id == current_user.id)
    if not include_archived:
        query = query.where(Strategy.is_deleted.is_(False))
    query = query.order_by(Strategy.created_at.desc())
    res = await db.execute(query)
    items = list(res.scalars().all())
    if not items:
        return []

    # BUG-027: Bulk-load latest versions & active-cycle usage (eliminates 1 + 6N query explosion)
    strat_ids = [s.id for s in items]
    all_vers_res = await db.execute(
        select(StrategyVersion)
        .where(StrategyVersion.strategy_id.in_(strat_ids))
        .order_by(StrategyVersion.strategy_id.asc(), StrategyVersion.version_number.desc())
    )
    latest_ver_by_strat: dict[str, StrategyVersion] = {}
    ver_id_to_strat: dict[str, str] = {}
    for v in all_vers_res.scalars().all():
        ver_id_to_strat[v.id] = v.strategy_id
        if v.strategy_id not in latest_ver_by_strat:
            latest_ver_by_strat[v.strategy_id] = v

    in_use_strategy_ids: set[str] = set()
    acct_ids_res = await db.execute(select(BrokerAccount.id).where(BrokerAccount.user_id == current_user.id))
    acct_ids = list(acct_ids_res.scalars().all())
    if acct_ids:
        active_cyc_res = await db.execute(
            select(TradeCycle.strategy_id, TradeCycle.setup_id).where(
                TradeCycle.broker_account_id.in_(acct_ids),
                TradeCycle.is_active_lock.is_(True),
            )
        )
        active_setup_ids: list[str] = []
        for cyc_strat_id, cyc_setup_id in active_cyc_res.all():
            if cyc_strat_id:
                in_use_strategy_ids.add(cyc_strat_id)
            if cyc_setup_id:
                active_setup_ids.append(cyc_setup_id)
        if active_setup_ids and ver_id_to_strat:
            setup_vers_res = await db.execute(
                select(DetectedSetup.strategy_version_id).where(
                    DetectedSetup.setup_id.in_(active_setup_ids),
                    DetectedSetup.strategy_version_id.in_(list(ver_id_to_strat.keys())),
                )
            )
            for sv_id in setup_vers_res.scalars().all():
                if sv_id and sv_id in ver_id_to_strat:
                    in_use_strategy_ids.add(ver_id_to_strat[sv_id])

    out: list[dict[str, Any]] = []
    for s in items:
        latest_ver = latest_ver_by_strat.get(s.id)
        out.append(
            {
                "id": s.id,
                "name": s.name,
                "description": s.description,
                "instrument": s.instrument,
                "is_active": s.is_active,
                "status": s.status,
                "is_deleted": s.is_deleted,
                "current_version_id": s.current_version_id,
                "version_number": latest_ver.version_number if latest_ver else 1,
                "config_hash": latest_ver.config_hash if latest_ver else None,
                "modules_config": latest_ver.modules_config_json if latest_ver else {},
                "thresholds": latest_ver.thresholds_json if latest_ver else {},
                "in_active_cycle": s.id in in_use_strategy_ids,
                "created_at": s.created_at.isoformat(),
                "updated_at": s.updated_at.isoformat() if s.updated_at else s.created_at.isoformat(),
            }
        )
    return out


def _parse_bounded_float(raw: Any, *, field_name: str, lo: float, hi: float) -> float:
    try:
        val = float(raw)
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid numeric value for {field_name}.",
        ) from exc
    if not math.isfinite(val) or val < lo or val > hi:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"{field_name} must be finite and between {lo} and {hi}.",
        )
    return val


@router.post("/strategies", status_code=status.HTTP_201_CREATED)
async def create_strategy(
    payload: StrategyCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    strat = Strategy(
        user_id=current_user.id,
        name=payload.name.strip(),
        description=payload.description,
        instrument=payload.instrument.strip(),
        is_active=True,
    )
    db.add(strat)
    await db.flush()

    defaults = default_mode_configs()
    cfg_payload = {
        "modules": payload.modules_config or {"non_repainting": True},
        "weights": payload.weights or defaults["INTRADAY"].module_weights,
        "thresholds": payload.thresholds or {"score_threshold": 70.0, "confluence_threshold": 3},
    }
    raw_mods = cfg_payload["modules"].get("active_modules") if isinstance(cfg_payload["modules"], dict) else None
    custom_mods = [str(m) for m in raw_mods] if isinstance(raw_mods, list) and raw_mods else None
    custom_score = (
        _parse_bounded_float(cfg_payload["thresholds"]["score_threshold"], field_name="score_threshold", lo=10.0, hi=200.0)
        if isinstance(cfg_payload["thresholds"], dict) and cfg_payload["thresholds"].get("score_threshold") is not None
        else None
    )
    custom_conf: int | None = None
    if isinstance(cfg_payload["thresholds"], dict) and cfg_payload["thresholds"].get("confluence_threshold") is not None:
        custom_conf = int(
            _parse_bounded_float(
                cfg_payload["thresholds"]["confluence_threshold"], field_name="confluence_threshold", lo=1.0, hi=10.0
            )
        )
    custom_rr = (
        _parse_bounded_float(cfg_payload["thresholds"]["min_risk_reward"], field_name="min_risk_reward", lo=0.5, hi=20.0)
        if isinstance(cfg_payload["thresholds"], dict) and cfg_payload["thresholds"].get("min_risk_reward") is not None
        else None
    )

    cfg_hash = hashlib.sha256(json.dumps(cfg_payload, sort_keys=True).encode()).hexdigest()
    ver = StrategyVersion(
        strategy_id=strat.id,
        version_number=1,
        config_hash=cfg_hash,
        modules_config_json=cfg_payload["modules"],
        weights_json=cfg_payload["weights"],
        thresholds_json=cfg_payload["thresholds"],
        non_repainting_enforced=True,
    )
    db.add(ver)
    await db.flush()
    strat.current_version_id = ver.id

    # Seed 3 independent mode profiles (SCALPING, INTRADAY, SWING), propagating user's builder selections (BUG-018)
    for mode_name, mc in defaults.items():
        db.add(
            StrategyModeProfile(
                strategy_id=strat.id,
                mode=mode_name,
                entry_timeframe=mc.entry_timeframe,
                confirmation_timeframe=mc.confirmation_timeframe,
                higher_timeframe=mc.higher_timeframe,
                active_modules_json=list(custom_mods) if custom_mods is not None else list(mc.active_modules),
                score_threshold=custom_score if custom_score is not None else mc.score_threshold,
                confluence_threshold=custom_conf if custom_conf is not None else mc.confluence_threshold,
                hard_filters_json=mc.hard_filters,
                optional_filters_json=mc.optional_filters,
                min_risk_reward=custom_rr if custom_rr is not None else mc.min_risk_reward,
                sl_method=mc.sl_method,
                tp_method=mc.tp_method,
                atr_period=mc.atr_period,
                atr_multiplier=mc.atr_multiplier,
                max_spread_points=mc.max_spread_points,
                session_config_json={"allowed_sessions": mc.allowed_sessions},
                max_holding_minutes=mc.max_holding_minutes,
                setup_expiry_minutes=mc.setup_expiry_minutes,
                pending_order_expiry_minutes=mc.pending_order_expiry_minutes,
                allow_overnight=mc.allow_overnight,
                allow_weekend=mc.allow_weekend,
                ai_prompt_profile=mc.ai_prompt_profile,
                ai_timeout_seconds=mc.ai_timeout_seconds,
            )
        )

    await record_audit(
        db,
        event_type="STRATEGY_CREATED",
        resource_type="strategy",
        actor_type="USER",
        user_id=current_user.id,
        resource_id=strat.id,
        details={"instrument": strat.instrument, "version": 1},
    )
    await db.commit()
    return {
        "id": strat.id,
        "name": strat.name,
        "instrument": strat.instrument,
        "version_number": 1,
        "config_hash": cfg_hash,
    }


@router.get("/strategies/{strategy_id}")
async def get_strategy_detail(
    strategy_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    res = await db.execute(
        select(Strategy).where(Strategy.id == strategy_id, Strategy.user_id == current_user.id)
    )
    strat = res.scalar_one_or_none()
    if strat is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Strategy not found")

    prof_res = await db.execute(
        select(StrategyModeProfile).where(StrategyModeProfile.strategy_id == strat.id)
    )
    profiles = prof_res.scalars().all()
    return {
        "id": strat.id,
        "name": strat.name,
        "description": strat.description,
        "instrument": strat.instrument,
        "current_version_id": strat.current_version_id,
        "mode_profiles": {
            p.mode: {
                "entry_timeframe": p.entry_timeframe,
                "confirmation_timeframe": p.confirmation_timeframe,
                "higher_timeframe": p.higher_timeframe,
                "active_modules": p.active_modules_json,
                "score_threshold": p.score_threshold,
                "confluence_threshold": p.confluence_threshold,
                "min_risk_reward": p.min_risk_reward,
                "max_spread_points": p.max_spread_points,
                "max_holding_minutes": p.max_holding_minutes,
                "setup_expiry_minutes": p.setup_expiry_minutes,
                "pending_order_expiry_minutes": p.pending_order_expiry_minutes,
                "allow_overnight": p.allow_overnight,
                "allow_weekend": p.allow_weekend,
                "session_config": p.session_config_json,
            }
            for p in profiles
        },
    }


@router.put("/strategies/{strategy_id}")
async def update_strategy(
    strategy_id: str,
    payload: StrategyUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    res = await db.execute(
        select(Strategy).where(
            Strategy.id == strategy_id,
            Strategy.user_id == current_user.id,
            Strategy.is_deleted.is_(False),
        )
    )
    strat = res.scalar_one_or_none()
    if strat is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Strategy not found")

    if payload.name is not None:
        strat.name = payload.name.strip()
    if payload.description is not None:
        strat.description = payload.description
    if payload.instrument is not None:
        strat.instrument = payload.instrument.strip()
    if payload.is_active is not None:
        strat.is_active = payload.is_active
        strat.status = "ENABLED" if payload.is_active else "DISABLED"

    latest_ver_res = await db.execute(
        select(StrategyVersion)
        .where(StrategyVersion.strategy_id == strat.id)
        .order_by(StrategyVersion.version_number.desc())
        .limit(1)
    )
    latest_ver = latest_ver_res.scalar_one_or_none()
    next_ver_num = (latest_ver.version_number + 1) if latest_ver else 1

    modules_cfg = (
        payload.modules_config
        if payload.modules_config is not None
        else (latest_ver.modules_config_json if latest_ver else {"non_repainting": True})
    )
    weights_cfg = (
        payload.weights
        if payload.weights is not None
        else (latest_ver.weights_json if latest_ver else default_mode_configs()["INTRADAY"].module_weights)
    )
    thresholds_cfg = (
        payload.thresholds
        if payload.thresholds is not None
        else (latest_ver.thresholds_json if latest_ver else {"score_threshold": 70.0, "confluence_threshold": 3})
    )

    cfg_payload = {"modules": modules_cfg, "weights": weights_cfg, "thresholds": thresholds_cfg}
    cfg_hash = hashlib.sha256(json.dumps(cfg_payload, sort_keys=True).encode()).hexdigest()

    validated_score_threshold: float | None = None
    if isinstance(thresholds_cfg, dict) and thresholds_cfg.get("score_threshold") is not None:
        validated_score_threshold = _parse_bounded_float(
            thresholds_cfg["score_threshold"], field_name="score_threshold", lo=10.0, hi=200.0
        )

    new_ver = StrategyVersion(
        strategy_id=strat.id,
        version_number=next_ver_num,
        config_hash=cfg_hash,
        modules_config_json=modules_cfg,
        weights_json=weights_cfg,
        thresholds_json=thresholds_cfg,
        non_repainting_enforced=True,
        notes=payload.notes,
    )
    try:
        async with db.begin_nested():
            db.add(new_ver)
            await db.flush()
    except IntegrityError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Concurrent strategy update detected; please retry.",
        ) from exc
    strat.current_version_id = new_ver.id

    # Keep mode profiles synchronized when active_modules or score_threshold are edited (never mutate active cycle!)
    raw_mods = modules_cfg.get("active_modules") if isinstance(modules_cfg, dict) else None
    if isinstance(raw_mods, list) or validated_score_threshold is not None:
        in_active_cycle = await _is_strategy_in_active_cycle(db, user_id=current_user.id, strategy_id=strat.id)
        if not in_active_cycle:
            prof_res = await db.execute(select(StrategyModeProfile).where(StrategyModeProfile.strategy_id == strat.id))
            for prof in prof_res.scalars().all():
                if isinstance(raw_mods, list):
                    prof.active_modules_json = [str(m) for m in raw_mods]
                if validated_score_threshold is not None:
                    prof.score_threshold = validated_score_threshold

    await record_audit(
        db,
        event_type="STRATEGY_UPDATED",
        resource_type="strategy",
        actor_type="USER",
        user_id=current_user.id,
        resource_id=strat.id,
        details={"version": next_ver_num, "is_active": strat.is_active, "config_hash": cfg_hash},
    )
    await db.commit()
    return {
        "id": strat.id,
        "name": strat.name,
        "description": strat.description,
        "instrument": strat.instrument,
        "is_active": strat.is_active,
        "status": strat.status,
        "current_version_id": strat.current_version_id,
        "version_number": next_ver_num,
        "config_hash": cfg_hash,
        "modules_config": modules_cfg,
        "thresholds": thresholds_cfg,
    }


@router.post("/strategies/{strategy_id}/duplicate", status_code=status.HTTP_201_CREATED)
async def duplicate_strategy(
    strategy_id: str,
    payload: StrategyDuplicateRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    res = await db.execute(
        select(Strategy).where(
            Strategy.id == strategy_id,
            Strategy.user_id == current_user.id,
            Strategy.is_deleted.is_(False),
        )
    )
    orig = res.scalar_one_or_none()
    if orig is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Strategi tidak ditemukan.")

    # Generate unique copy name while preserving original strategy untouched
    existing_names_res = await db.execute(
        select(Strategy.name).where(Strategy.user_id == current_user.id, Strategy.is_deleted.is_(False))
    )
    existing_names = set(existing_names_res.scalars().all())
    if payload and payload.name:
        copy_name = payload.name.strip()
    else:
        base = f"{orig.name} (Copy)"
        copy_name = base
        idx = 2
        while copy_name in existing_names:
            copy_name = f"{orig.name} (Copy {idx})"
            idx += 1

    orig_ver_res = await db.execute(
        select(StrategyVersion)
        .where(StrategyVersion.strategy_id == orig.id)
        .order_by(StrategyVersion.version_number.desc())
        .limit(1)
    )
    orig_ver = orig_ver_res.scalar_one_or_none()

    dup = Strategy(
        user_id=current_user.id,
        name=copy_name[:120],
        description=orig.description,
        instrument=orig.instrument,
        is_active=True,
        status="ENABLED",
        is_deleted=False,
    )
    db.add(dup)
    await db.flush()

    defaults = default_mode_configs()
    modules_cfg = dict(orig_ver.modules_config_json) if orig_ver else {"non_repainting": True}
    weights_cfg = dict(orig_ver.weights_json) if orig_ver else defaults["INTRADAY"].module_weights
    thresholds_cfg = dict(orig_ver.thresholds_json) if orig_ver else {"score_threshold": 70.0, "confluence_threshold": 3}
    cfg_hash = hashlib.sha256(
        json.dumps({"modules": modules_cfg, "weights": weights_cfg, "thresholds": thresholds_cfg}, sort_keys=True).encode()
    ).hexdigest()

    dup_ver = StrategyVersion(
        strategy_id=dup.id,
        version_number=1,
        config_hash=cfg_hash,
        modules_config_json=modules_cfg,
        weights_json=weights_cfg,
        thresholds_json=thresholds_cfg,
        non_repainting_enforced=True,
        notes=f"Duplicated from strategy {orig.id}",
    )
    db.add(dup_ver)
    await db.flush()
    dup.current_version_id = dup_ver.id

    prof_res = await db.execute(select(StrategyModeProfile).where(StrategyModeProfile.strategy_id == orig.id))
    for p in prof_res.scalars().all():
        db.add(
            StrategyModeProfile(
                strategy_id=dup.id,
                mode=p.mode,
                entry_timeframe=p.entry_timeframe,
                confirmation_timeframe=p.confirmation_timeframe,
                higher_timeframe=p.higher_timeframe,
                active_modules_json=list(p.active_modules_json or []),
                score_threshold=p.score_threshold,
                confluence_threshold=p.confluence_threshold,
                hard_filters_json=dict(p.hard_filters_json or {}),
                optional_filters_json=dict(p.optional_filters_json or {}),
                min_risk_reward=p.min_risk_reward,
                sl_method=p.sl_method,
                tp_method=p.tp_method,
                atr_period=p.atr_period,
                atr_multiplier=p.atr_multiplier,
                max_spread_points=p.max_spread_points,
                session_config_json=dict(p.session_config_json or {}),
                max_holding_minutes=p.max_holding_minutes,
                setup_expiry_minutes=p.setup_expiry_minutes,
                pending_order_expiry_minutes=p.pending_order_expiry_minutes,
                allow_overnight=p.allow_overnight,
                allow_weekend=p.allow_weekend,
                ai_prompt_profile=p.ai_prompt_profile,
                ai_timeout_seconds=p.ai_timeout_seconds,
            )
        )

    await record_audit(
        db,
        event_type="STRATEGY_DUPLICATED",
        resource_type="strategy",
        actor_type="USER",
        user_id=current_user.id,
        resource_id=dup.id,
        details={"source_strategy_id": orig.id, "new_name": dup.name, "version": 1},
    )
    await db.commit()
    return {
        "id": dup.id,
        "source_strategy_id": orig.id,
        "name": dup.name,
        "description": dup.description,
        "instrument": dup.instrument,
        "is_active": dup.is_active,
        "status": dup.status,
        "current_version_id": dup.current_version_id,
        "version_number": 1,
        "config_hash": cfg_hash,
    }


@router.post("/strategies/{strategy_id}/enable")
async def enable_strategy(
    strategy_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    res = await db.execute(
        select(Strategy).where(
            Strategy.id == strategy_id,
            Strategy.user_id == current_user.id,
            Strategy.is_deleted.is_(False),
        )
    )
    strat = res.scalar_one_or_none()
    if strat is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Strategi tidak ditemukan.")
    strat.is_active = True
    strat.status = "ENABLED"
    await record_audit(
        db,
        event_type="STRATEGY_ENABLED",
        resource_type="strategy",
        actor_type="USER",
        user_id=current_user.id,
        resource_id=strat.id,
        details={"name": strat.name},
    )
    await db.commit()
    return {"id": strat.id, "is_active": True, "status": "ENABLED"}


@router.post("/strategies/{strategy_id}/disable")
async def disable_strategy(
    strategy_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    res = await db.execute(
        select(Strategy).where(
            Strategy.id == strategy_id,
            Strategy.user_id == current_user.id,
            Strategy.is_deleted.is_(False),
        )
    )
    strat = res.scalar_one_or_none()
    if strat is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Strategi tidak ditemukan.")
    strat.is_active = False
    strat.status = "DISABLED"
    await record_audit(
        db,
        event_type="STRATEGY_DISABLED",
        resource_type="strategy",
        actor_type="USER",
        user_id=current_user.id,
        resource_id=strat.id,
        details={"name": strat.name},
    )
    await db.commit()
    return {"id": strat.id, "is_active": False, "status": "DISABLED"}


@router.delete("/strategies/{strategy_id}")
async def delete_strategy(
    strategy_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Soft-delete / archive a saved strategy with strict ownership & Active Strategy Protection.

    NEVER deletes historical trades, execution records, StrategyVersion snapshots, or audit logs.
    NEVER closes broker positions or cancels pending broker orders.
    """
    res = await db.execute(
        select(Strategy).where(Strategy.id == strategy_id, Strategy.user_id == current_user.id)
    )
    strat = res.scalar_one_or_none()
    if strat is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Strategi tidak ditemukan atau bukan milik Anda.")

    if strat.is_deleted:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Strategi sudah dihapus sebelumnya.")

    await record_audit(
        db,
        event_type="STRATEGY_DELETE_REQUESTED",
        resource_type="strategy",
        actor_type="USER",
        user_id=current_user.id,
        resource_id=strat.id,
        details={"name": strat.name, "instrument": strat.instrument},
    )

    if await _is_strategy_in_active_cycle(db, user_id=current_user.id, strategy_id=strat.id):
        await record_audit(
            db,
            event_type="STRATEGY_DELETE_BLOCKED",
            resource_type="strategy",
            actor_type="SYSTEM",
            user_id=current_user.id,
            resource_id=strat.id,
            severity="WARNING",
            details={"reason": "STRATEGY_CURRENTLY_IN_USE", "name": strat.name},
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="STRATEGY CURRENTLY IN USE — Strategi sedang digunakan pada siklus trading aktif. Nonaktifkan atau tunggu siklus selesai terlebih dahulu.",
        )

    now = datetime.now(UTC)
    strat.is_deleted = True
    strat.is_active = False
    strat.status = "ARCHIVED"
    strat.deleted_at = now

    await record_audit(
        db,
        event_type="STRATEGY_DELETED",
        resource_type="strategy",
        actor_type="USER",
        user_id=current_user.id,
        resource_id=strat.id,
        details={
            "name": strat.name,
            "instrument": strat.instrument,
            "soft_deleted": True,
            "historical_records_preserved": True,
        },
    )
    await db.commit()
    return {
        "id": strat.id,
        "status": "ARCHIVED",
        "is_deleted": True,
        "deleted_at": now.isoformat(),
        "historical_records_preserved": True,
        "message": "Strategi berhasil dihapus (diarsipkan dengan aman tanpa menghapus riwayat transaksi).",
    }


@router.post("/strategies/{strategy_id}/backtest")
async def run_strategy_backtest(
    strategy_id: str,
    payload: BacktestRunRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    allowed, _ = rate_limiter.allow(f"backtest:{current_user.id}", limit=15, window_seconds=60)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Terlalu banyak permintaan backtest. Coba lagi dalam 1 menit.",
        )
    res = await db.execute(
        select(Strategy).where(Strategy.id == strategy_id, Strategy.user_id == current_user.id)
    )
    strat = res.scalar_one_or_none()
    if strat is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Strategy not found")

    prof_res = await db.execute(
        select(StrategyModeProfile).where(
            StrategyModeProfile.strategy_id == strat.id,
            StrategyModeProfile.mode == payload.mode,
        )
    )
    profile = prof_res.scalar_one_or_none()
    ver_res = await db.execute(
        select(StrategyVersion)
        .where(StrategyVersion.strategy_id == strat.id)
        .order_by(StrategyVersion.version_number.desc())
        .limit(1)
    )
    latest_ver = ver_res.scalar_one_or_none()
    defaults = default_mode_configs()[payload.mode]
    saved_weights = (
        {str(k): float(v) for k, v in (latest_ver.weights_json or {}).items()}
        if latest_ver and isinstance(latest_ver.weights_json, dict) and latest_ver.weights_json
        else defaults.module_weights
    )
    mc = ModeConfig(
        mode=payload.mode,
        entry_timeframe=profile.entry_timeframe if profile else defaults.entry_timeframe,
        confirmation_timeframe=profile.confirmation_timeframe if profile else defaults.confirmation_timeframe,
        higher_timeframe=profile.higher_timeframe if profile else defaults.higher_timeframe,
        active_modules=profile.active_modules_json if profile else defaults.active_modules,
        module_weights=saved_weights,
        score_threshold=profile.score_threshold if profile else defaults.score_threshold,
        confluence_threshold=profile.confluence_threshold if profile else defaults.confluence_threshold,
        hard_filters=dict(profile.hard_filters_json) if profile and profile.hard_filters_json else defaults.hard_filters,
        optional_filters=(
            dict(profile.optional_filters_json)
            if profile and profile.optional_filters_json
            else defaults.optional_filters
        ),
        min_risk_reward=profile.min_risk_reward if profile else defaults.min_risk_reward,
        sl_method=profile.sl_method if profile else defaults.sl_method,
        tp_method=profile.tp_method if profile else defaults.tp_method,
        atr_period=profile.atr_period if profile else defaults.atr_period,
        atr_multiplier=profile.atr_multiplier if profile else defaults.atr_multiplier,
        max_spread_points=profile.max_spread_points if profile else defaults.max_spread_points,
        allowed_sessions=(profile.session_config_json or {}).get("allowed_sessions", defaults.allowed_sessions)
        if profile
        else defaults.allowed_sessions,
        max_holding_minutes=profile.max_holding_minutes if profile else defaults.max_holding_minutes,
        setup_expiry_minutes=profile.setup_expiry_minutes if profile else defaults.setup_expiry_minutes,
        pending_order_expiry_minutes=profile.pending_order_expiry_minutes
        if profile
        else defaults.pending_order_expiry_minutes,
        allow_overnight=profile.allow_overnight if profile else defaults.allow_overnight,
        allow_weekend=profile.allow_weekend if profile else defaults.allow_weekend,
        ai_prompt_profile=profile.ai_prompt_profile if profile else defaults.ai_prompt_profile,
        ai_timeout_seconds=profile.ai_timeout_seconds if profile else defaults.ai_timeout_seconds,
    )

    candles = [
        Candle(
            time_utc=c.time_utc if c.time_utc.tzinfo else c.time_utc.replace(tzinfo=UTC),
            open=c.open,
            high=c.high,
            low=c.low,
            close=c.close,
            tick_volume=c.tick_volume,
            spread_points=c.spread_points,
            is_closed=c.is_closed,
        )
        for c in payload.candles
    ]
    # SEC-017: Offload CPU-bound backtest loop so FastAPI event loop stays responsive
    result = await asyncio.to_thread(
        run_backtest,
        candles_raw=candles,
        mode_config=mc,
        broker_spec=BacktestBrokerSpec(symbol=strat.instrument),
        initial_balance=payload.initial_balance,
        lot_size=payload.lot_size,
        strategy_version=strat.current_version_id or "v1",
    )
    return {
        "mode": result.mode,
        "symbol": result.symbol,
        "strategy_version": result.strategy_version,
        "initial_balance": result.initial_balance,
        "final_balance": result.final_balance,
        "net_profit": result.net_profit,
        "total_trades": result.total_trades,
        "wins": result.wins,
        "losses": result.losses,
        "win_rate_pct": result.win_rate_pct,
        "profit_factor": result.profit_factor,
        "expectancy": result.expectancy,
        "average_r": result.average_r,
        "max_drawdown_pct": result.max_drawdown_pct,
        "pending_expired_count": result.pending_expired_count,
        "trades": [t.__dict__ for t in result.trades],
        "equity_curve": result.equity_curve,
        "assumptions_and_limitations": result.assumptions_and_limitations,
        "ai_replay_metadata": result.ai_replay_metadata,
    }


@router.get("/trading/mode")
async def get_trading_mode(
    account_id: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    account = await get_owned_account(db, user_id=current_user.id, account_id=account_id)
    cyc_res = await db.execute(
        select(TradeCycle).where(
            TradeCycle.broker_account_id == account.id,
            TradeCycle.is_active_lock.is_(True),
        )
    )
    active_cycle = cyc_res.scalar_one_or_none()
    defaults = default_mode_configs()
    return {
        "account_id": account.id,
        "active_mode": account.active_mode,
        "pending_next_mode": account.pending_next_mode,
        "active_cycle_running": active_cycle is not None,
        "active_cycle_state": active_cycle.state if active_cycle else "IDLE",
        "warning": (
            "Siklus trading sedang aktif. Perubahan mode hanya akan diterapkan pada siklus berikutnya."
            if active_cycle
            else None
        ),
        "modes": {k: vars(v) for k, v in defaults.items()},
    }


@router.put("/trading/mode")
async def update_trading_mode(
    payload: ModeProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    account = await get_owned_account(db, user_id=current_user.id, account_id=payload.account_id)
    cyc_res = await db.execute(
        select(TradeCycle).where(
            TradeCycle.broker_account_id == account.id,
            TradeCycle.is_active_lock.is_(True),
        )
    )
    active_cycle = cyc_res.scalar_one_or_none()

    applied_immediately = False
    if payload.activate_mode:
        if active_cycle is not None:
            # NEVER mutate an active trade cycle or silently cancel pending order!
            account.pending_next_mode = payload.mode
        else:
            account.active_mode = payload.mode
            account.pending_next_mode = None
            applied_immediately = True

    # Persist optional custom mode profile overrides onto the user's active strategy when cycle is IDLE
    profile_updated = False
    if active_cycle is None and any(
        getattr(payload, fld) is not None
        for fld in (
            "entry_timeframe",
            "confirmation_timeframe",
            "higher_timeframe",
            "score_threshold",
            "confluence_threshold",
            "min_risk_reward",
            "max_spread_points",
            "max_holding_minutes",
            "setup_expiry_minutes",
            "pending_order_expiry_minutes",
            "allow_overnight",
            "allow_weekend",
            "allowed_sessions",
            "active_modules",
        )
    ):
        strat_res = await db.execute(
            select(Strategy)
            .where(
                Strategy.user_id == current_user.id,
                Strategy.is_deleted.is_(False),
                Strategy.is_active.is_(True),
            )
            .order_by(Strategy.created_at.desc())
            .limit(1)
        )
        active_strat = strat_res.scalar_one_or_none()
        if active_strat is not None:
            prof_res = await db.execute(
                select(StrategyModeProfile).where(
                    StrategyModeProfile.strategy_id == active_strat.id,
                    StrategyModeProfile.mode == payload.mode,
                )
            )
            prof = prof_res.scalar_one_or_none()
            if prof is not None:
                if payload.entry_timeframe:
                    prof.entry_timeframe = payload.entry_timeframe.upper()
                if payload.confirmation_timeframe:
                    prof.confirmation_timeframe = payload.confirmation_timeframe.upper()
                if payload.higher_timeframe:
                    prof.higher_timeframe = payload.higher_timeframe.upper()
                if payload.score_threshold is not None:
                    prof.score_threshold = payload.score_threshold
                if payload.confluence_threshold is not None:
                    prof.confluence_threshold = payload.confluence_threshold
                if payload.min_risk_reward is not None:
                    prof.min_risk_reward = payload.min_risk_reward
                if payload.max_spread_points is not None:
                    prof.max_spread_points = payload.max_spread_points
                if payload.max_holding_minutes is not None:
                    prof.max_holding_minutes = payload.max_holding_minutes
                if payload.setup_expiry_minutes is not None:
                    prof.setup_expiry_minutes = payload.setup_expiry_minutes
                if payload.pending_order_expiry_minutes is not None:
                    prof.pending_order_expiry_minutes = payload.pending_order_expiry_minutes
                if payload.allow_overnight is not None:
                    prof.allow_overnight = payload.allow_overnight
                if payload.allow_weekend is not None:
                    prof.allow_weekend = payload.allow_weekend
                if payload.allowed_sessions is not None:
                    prof.session_config_json = {"allowed_sessions": [str(s) for s in payload.allowed_sessions]}
                if payload.active_modules is not None:
                    prof.active_modules_json = [str(m) for m in payload.active_modules]
                profile_updated = True

    await record_audit(
        db,
        event_type="TRADING_MODE_UPDATED",
        resource_type="broker_account",
        actor_type="USER",
        user_id=current_user.id,
        broker_account_id=account.id,
        resource_id=account.id,
        details={
            "requested_mode": payload.mode,
            "applied_immediately": applied_immediately,
            "active_cycle_locked": active_cycle is not None,
            "profile_updated": profile_updated,
        },
    )
    await db.commit()
    return {
        "account_id": account.id,
        "active_mode": account.active_mode,
        "pending_next_mode": account.pending_next_mode,
        "applied_immediately": applied_immediately,
        "active_cycle_unaffected": active_cycle is not None,
    }
