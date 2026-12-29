"""DBS TRADE FastAPI Application Entrypoint."""

from __future__ import annotations

import re
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1 import ai as ai_router
from app.api.v1 import auth as auth_router
from app.api.v1 import mt5_bridge as mt5_bridge_router
from app.api.v1 import strategies as strategies_router
from app.api.v1 import system as system_router
from app.api.v1 import trading as trading_router
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.rate_limit import close_redis_client
from app.database.seed import seed_ai_providers
from app.database.session import AsyncSessionLocal, Base, engine

_VALID_REQ_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    configure_logging()
    settings = get_settings()
    # Only auto-create schema in local dev/test; staging & production MUST use Alembic migrations (DBS-SEC-008)
    if settings.env in {"development", "test"}:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    async with AsyncSessionLocal() as db:
        await seed_ai_providers(db)
    try:
        yield
    finally:
        close_redis_client()
        await engine.dispose()


def create_app() -> FastAPI:
    settings = get_settings()
    is_restricted = settings.env in {"production", "staging"}
    app = FastAPI(
        title="DBS TRADE API",
        description=(
            "DBS TRADE Automated Trading Control Center Backend — "
            "Strict Risk Engine, BYOK AI Decision Service, Single Active Trade Cycle Lock, "
            "and MT5 Expert Advisor Bridge."
        ),
        version=settings.app_version,
        openapi_url=None if is_restricted else f"{settings.api_prefix}/openapi.json",
        docs_url=None if is_restricted else f"{settings.api_prefix}/docs",
        redoc_url=None if is_restricted else f"{settings.api_prefix}/redoc",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-Id"],
    )

    @app.middleware("http")
    async def security_headers_middleware(request: Request, call_next) -> Response:
        raw_req_id = (request.headers.get("X-Request-Id") or "").strip()
        req_id = raw_req_id if _VALID_REQ_ID.match(raw_req_id) else f"req_{uuid.uuid4().hex[:16]}"
        response: Response = await call_next(request)
        response.headers["X-Request-Id"] = req_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
        if is_restricted:
            response.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"
        return response

    app.include_router(auth_router.router, prefix=settings.api_prefix)
    app.include_router(system_router.router, prefix=settings.api_prefix)
    app.include_router(ai_router.router, prefix=settings.api_prefix)
    app.include_router(strategies_router.router, prefix=settings.api_prefix)
    app.include_router(trading_router.router, prefix=settings.api_prefix)
    app.include_router(mt5_bridge_router.router, prefix=settings.api_prefix)

    return app


app = create_app()
