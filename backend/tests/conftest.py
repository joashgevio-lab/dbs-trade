"""Shared pytest fixtures for DBS TRADE Backend tests."""

from __future__ import annotations

import os
from collections.abc import AsyncGenerator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

# Ensure test settings before importing app modules
os.environ["DBS_ENV"] = "test"
os.environ["DBS_DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"
os.environ["DBS_JWT_SECRET_KEY"] = "test-jwt-secret-key-at-least-32-bytes-long-dbs-trade"
os.environ["DBS_SECRET_ENCRYPTION_KEY"] = "test-secret-encryption-key-seed-dbs-trade"
os.environ["DBS_RATE_LIMIT_AUTH_PER_MINUTE"] = "1000"

import app.database.session as db_mod
from app.core.config import get_settings
from app.core.rate_limit import nonce_guard, rate_limiter, ws_ticket_store
from app.database.seed import seed_ai_providers
from app.database.session import Base, configure_database, get_db
from app.main import create_app


@pytest.fixture(autouse=True)
def reset_guards():
    rate_limiter.clear()
    nonce_guard.clear()
    ws_ticket_store.clear()
    yield
    rate_limiter.clear()
    nonce_guard.clear()
    ws_ticket_store.clear()


@pytest_asyncio.fixture
async def db_session(tmp_path) -> AsyncGenerator[AsyncSession, None]:
    db_file = tmp_path / "test_dbs_trade.db"
    url = f"sqlite+aiosqlite:///{db_file}"
    os.environ["DBS_DATABASE_URL"] = url
    get_settings.cache_clear()
    engine = configure_database(url)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with db_mod.AsyncSessionLocal() as session:
        await seed_ai_providers(session)
        yield session
    await engine.dispose()


@pytest_asyncio.fixture
async def client(db_session: AsyncSession) -> AsyncGenerator[AsyncClient, None]:
    app = create_app()

    async def _override_get_db() -> AsyncGenerator[AsyncSession, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac
