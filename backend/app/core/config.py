"""DBS TRADE Backend Configuration."""

from __future__ import annotations

import base64
import hashlib
import os
from functools import lru_cache

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="DBS_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "DBS TRADE"
    app_version: str = "2.0.0"
    env: str = "development"
    debug: bool = False
    api_prefix: str = "/api/v1"

    database_url: str = "sqlite+aiosqlite:///./dbs_trade_dev.db"
    redis_url: str = "redis://localhost:6379/0"

    jwt_secret_key: str = Field(
        default="dev-only-insecure-jwt-secret-change-in-production-32chars"
    )
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 14

    secret_encryption_key: str = Field(
        default="dev-only-change-me-fernet-seed-key-dbs-trade"
    )

    allowed_origins: str = (
        "http://localhost:3000,http://127.0.0.1:3000,"
        "http://localhost:5173,http://127.0.0.1:5173,"
        "http://localhost:4173,http://127.0.0.1:4173,"
        "https://appassets.dbs.local"
    )

    ea_timestamp_tolerance_seconds: int = 30
    ea_heartbeat_stale_seconds: int = 45
    market_data_stale_seconds: int = 120

    rate_limit_auth_per_minute: int = 20
    rate_limit_api_per_minute: int = 180

    @field_validator("env")
    @classmethod
    def validate_env(cls, value: str) -> str:
        allowed = {"development", "test", "staging", "production"}
        if value not in allowed:
            raise ValueError(f"DBS_ENV must be one of {allowed}")
        return value

    @model_validator(mode="after")
    def normalize_and_validate_security(self) -> Settings:
        # Support standard PaaS env vars (Render / Railway) if DBS_* not explicitly provided
        if "DBS_DATABASE_URL" not in os.environ and os.environ.get("DATABASE_URL"):
            self.database_url = os.environ["DATABASE_URL"]
        if "DBS_REDIS_URL" not in os.environ and os.environ.get("REDIS_URL"):
            self.redis_url = os.environ["REDIS_URL"]

        # Normalize postgres:// or postgresql:// -> postgresql+psycopg:// for SQLAlchemy 2.0 async
        if self.database_url.startswith("postgres://"):
            self.database_url = self.database_url.replace("postgres://", "postgresql+psycopg://", 1)
        elif self.database_url.startswith("postgresql://"):
            self.database_url = self.database_url.replace("postgresql://", "postgresql+psycopg://", 1)

        # DBS-SEC-011: Reject weak/default dev secrets in staging and production
        if self.env in {"production", "staging"}:
            weak_markers = ("dev-only", "change-me", "insecure", "placeholder")
            jwt_lower = self.jwt_secret_key.lower()
            if len(self.jwt_secret_key) < 32 or any(m in jwt_lower for m in weak_markers):
                raise ValueError(
                    "DBS_JWT_SECRET_KEY must be a strong secret (>=32 chars, non-default) in staging/production"
                )
            enc_lower = self.secret_encryption_key.lower()
            if len(self.secret_encryption_key) < 32 or any(m in enc_lower for m in weak_markers):
                raise ValueError(
                    "DBS_SECRET_ENCRYPTION_KEY must be a valid 32-byte urlsafe base64 Fernet key in staging/production"
                )
            try:
                decoded = base64.urlsafe_b64decode(self.secret_encryption_key.encode("utf-8"))
            except Exception as exc:
                raise ValueError(
                    "DBS_SECRET_ENCRYPTION_KEY must be a valid urlsafe base64 Fernet key in staging/production"
                ) from exc
            if len(decoded) != 32:
                raise ValueError(
                    "DBS_SECRET_ENCRYPTION_KEY must decode to exactly 32 bytes (Fernet key) in staging/production"
                )
        return self

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.allowed_origins.split(",") if origin.strip()]

    @property
    def fernet_key_bytes(self) -> bytes:
        raw = self.secret_encryption_key.encode("utf-8")
        try:
            decoded = base64.urlsafe_b64decode(raw)
            if len(decoded) == 32:
                return raw
        except ValueError:
            decoded = b""
        if self.env in {"production", "staging"}:
            raise ValueError("Invalid Fernet key in staging/production; SHA-256 fallback is disabled")
        digest = hashlib.sha256(raw).digest()
        return base64.urlsafe_b64encode(digest)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
