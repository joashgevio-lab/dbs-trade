"""Normalized SQLAlchemy 2.0 ORM Models for DBS TRADE (all 30 required entities)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.session import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


def new_uuid() -> str:
    return str(uuid.uuid4())


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


# ---------------------------------------------------------------------------
# A. Users, Sessions & Devices
# ---------------------------------------------------------------------------
class User(Base, TimestampMixin):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(512), nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    role: Mapped[str] = mapped_column(String(20), default="USER", nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), default="UTC", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    sessions: Mapped[list[SessionRecord]] = relationship(back_populates="user", cascade="all, delete-orphan")
    devices: Mapped[list[Device]] = relationship(back_populates="user", cascade="all, delete-orphan")
    broker_accounts: Mapped[list[BrokerAccount]] = relationship(back_populates="user", cascade="all, delete-orphan")


class Device(Base, TimestampMixin):
    __tablename__ = "devices"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    device_identifier: Mapped[str] = mapped_column(String(128), nullable=False)
    device_name: Mapped[str] = mapped_column(String(120), nullable=False)
    platform: Mapped[str] = mapped_column(String(32), default="ANDROID", nullable=False)
    app_version: Mapped[str] = mapped_column(String(32), default="1.0.0", nullable=False)
    push_token: Mapped[str | None] = mapped_column(String(512), nullable=True)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    is_trusted: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    user: Mapped[User] = relationship(back_populates="devices")

    __table_args__ = (
        UniqueConstraint("user_id", "device_identifier", name="uq_devices_user_identifier"),
    )


class SessionRecord(Base, TimestampMixin):
    __tablename__ = "sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    device_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("devices.id", ondelete="SET NULL"), nullable=True, index=True
    )
    refresh_token_hash: Mapped[str] = mapped_column(String(128), unique=True, index=True, nullable=False)
    token_family_id: Mapped[str] = mapped_column(String(36), index=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_reason: Mapped[str | None] = mapped_column(String(120), nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(255), nullable=True)

    user: Mapped[User] = relationship(back_populates="sessions")


# ---------------------------------------------------------------------------
# B. Broker Accounts, MT5 Connections, VPS Heartbeats & Account Snapshots
# ---------------------------------------------------------------------------
class BrokerAccount(Base, TimestampMixin):
    __tablename__ = "broker_accounts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    label: Mapped[str] = mapped_column(String(120), nullable=False)
    broker_name: Mapped[str] = mapped_column(String(120), nullable=False)
    account_number: Mapped[str] = mapped_column(String(64), nullable=False)
    server_name: Mapped[str] = mapped_column(String(120), nullable=False)
    environment: Mapped[str] = mapped_column(String(16), default="DEMO", nullable=False)  # DEMO | LIVE
    currency: Mapped[str] = mapped_column(String(16), default="USD", nullable=False)
    leverage: Mapped[int | None] = mapped_column(Integer, nullable=True)
    active_symbol: Mapped[str] = mapped_column(String(32), default="XAUUSD", nullable=False)
    active_mode: Mapped[str] = mapped_column(String(16), default="INTRADAY", nullable=False)
    pending_next_mode: Mapped[str | None] = mapped_column(String(16), nullable=True)
    auto_trading_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    live_trading_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    live_risk_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    emergency_stop_active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # v2.0.2–v2.0.4 AI operating mode, opt-in market execution, Auto Break-Even & Trailing Stop controls
    ai_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    ai_operating_mode: Mapped[str] = mapped_column(String(16), default="STANDARD", nullable=False)  # STANDARD | FULL_AI | HYBRID | DUAL_AI
    full_ai_mode_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    market_execution_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    live_market_execution_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    max_pending_modifications: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    pending_reanalysis_cooldown_sec: Mapped[int] = mapped_column(Integer, default=120, nullable=False)
    max_market_slippage_points: Mapped[float] = mapped_column(Float, default=25.0, nullable=False)
    full_ai_min_confidence: Mapped[float] = mapped_column(Float, default=65.0, nullable=False)
    # v2.0.4 Position Protection: Auto Break-Even & Trailing Stop (all OFF by default, synced to MT5 EA via heartbeat)
    auto_breakeven_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    breakeven_trigger_pct: Mapped[float] = mapped_column(Float, default=50.0, nullable=False)
    breakeven_offset_points: Mapped[float] = mapped_column(Float, default=5.0, nullable=False)
    trailing_stop_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    trailing_distance_points: Mapped[float] = mapped_column(Float, default=250.0, nullable=False)
    trailing_step_points: Mapped[float] = mapped_column(Float, default=50.0, nullable=False)
    # v2.1.0 Dual-AI Institutional Trading Intelligence controls (safe default: ANALYSIS_ONLY)
    dual_ai_execution_mode: Mapped[str] = mapped_column(String(24), default="ANALYSIS_ONLY", nullable=False)
    dual_ai_scanner_prefilter: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    dual_ai_auto_reanalysis: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    dual_ai_timeout_sec: Mapped[int] = mapped_column(Integer, default=45, nullable=False)
    dual_ai_max_retries: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    dual_ai_signal_ttl_sec: Mapped[int] = mapped_column(Integer, default=300, nullable=False)
    dual_ai_min_confidence: Mapped[float] = mapped_column(Float, default=65.0, nullable=False)
    dual_ai_max_price_drift_points: Mapped[float] = mapped_column(Float, default=150.0, nullable=False)
    dual_ai_ai1_credential_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    dual_ai_ai1_provider_slug: Mapped[str | None] = mapped_column(String(32), nullable=True)
    dual_ai_ai1_model_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    dual_ai_ai2_credential_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    dual_ai_ai2_provider_slug: Mapped[str | None] = mapped_column(String(32), nullable=True)
    dual_ai_ai2_model_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    # v2.1.0 Non-destructive Analytics & Trade History Reset Baseline (survives MT5 EA auto-sync!)
    analytics_reset_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # v2.2.3 Custom Full-AI & Dual-AI (AI 1) Analysis Playbook & Presets (strictly subordinate to Risk Engine)
    ai_custom_playbook_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    symbol_specs_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)

    user: Mapped[User] = relationship(back_populates="broker_accounts")
    mt5_connection: Mapped[MT5Connection | None] = relationship(
        back_populates="broker_account", uselist=False, cascade="all, delete-orphan"
    )
    risk_setting: Mapped[RiskSetting | None] = relationship(
        back_populates="broker_account", uselist=False, cascade="all, delete-orphan"
    )
    lot_setting: Mapped[LotSetting | None] = relationship(
        back_populates="broker_account", uselist=False, cascade="all, delete-orphan"
    )


class MT5Connection(Base, TimestampMixin):
    __tablename__ = "mt5_connections"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    broker_account_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("broker_accounts.id", ondelete="CASCADE"), unique=True, index=True
    )
    ea_client_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    ea_secret_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    ea_secret_prefix: Mapped[str] = mapped_column(String(16), nullable=False)
    ea_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    terminal_build: Mapped[str | None] = mapped_column(String(32), nullable=True)
    connection_status: Mapped[str] = mapped_column(String(24), default="DISCONNECTED", index=True, nullable=False)
    mt5_trade_allowed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_reconciliation_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reconciliation_status: Mapped[str] = mapped_column(String(24), default="UNKNOWN", nullable=False)

    broker_account: Mapped[BrokerAccount] = relationship(back_populates="mt5_connection")


class VPSHeartbeat(Base):
    __tablename__ = "vps_heartbeats"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    broker_account_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("broker_accounts.id", ondelete="CASCADE"), index=True
    )
    mt5_connection_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("mt5_connections.id", ondelete="CASCADE"), index=True
    )
    vps_hostname: Mapped[str] = mapped_column(String(128), nullable=False)
    cpu_percent: Mapped[float | None] = mapped_column(Float, nullable=True)
    memory_percent: Mapped[float | None] = mapped_column(Float, nullable=True)
    ping_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    terminal_connected: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    ea_loaded: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    broker_server_time_utc: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    __table_args__ = (
        Index("ix_vps_heartbeats_account_received", "broker_account_id", "received_at"),
    )


class AccountSnapshot(Base):
    __tablename__ = "account_snapshots"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    broker_account_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("broker_accounts.id", ondelete="CASCADE"), index=True
    )
    balance: Mapped[float] = mapped_column(Float, nullable=False)
    equity: Mapped[float] = mapped_column(Float, nullable=False)
    margin: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    free_margin: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    margin_level: Mapped[float | None] = mapped_column(Float, nullable=True)
    floating_pl: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    open_positions_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    pending_orders_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    current_spread_points: Mapped[float | None] = mapped_column(Float, nullable=True)
    current_bid: Mapped[float | None] = mapped_column(Float, nullable=True)
    current_ask: Mapped[float | None] = mapped_column(Float, nullable=True)
    broker_time_utc: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True, nullable=False)

    __table_args__ = (
        Index("ix_account_snapshots_account_created", "broker_account_id", "created_at"),
    )


# ---------------------------------------------------------------------------
# C. AI Providers, BYOK Credentials, Models, Snapshots, Active Config & Usage
# ---------------------------------------------------------------------------
class AIProvider(Base, TimestampMixin):
    __tablename__ = "ai_providers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    slug: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(64), nullable=False)
    base_url_default: Mapped[str] = mapped_column(String(255), nullable=False)
    supports_dynamic_catalog: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    supports_structured_output: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    auth_header_type: Mapped[str] = mapped_column(String(32), default="BEARER", nullable=False)
    docs_url: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class AICredential(Base, TimestampMixin):
    __tablename__ = "ai_credentials"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    provider_id: Mapped[str] = mapped_column(String(36), ForeignKey("ai_providers.id", ondelete="CASCADE"), index=True)
    label: Mapped[str] = mapped_column(String(120), nullable=False)
    encrypted_api_key: Mapped[str] = mapped_column(Text, nullable=False)
    key_masked_display: Mapped[str] = mapped_column(String(32), nullable=False)
    custom_base_url: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_valid: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    last_tested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_test_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    last_test_latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)


class AIModel(Base, TimestampMixin):
    __tablename__ = "ai_models"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    provider_id: Mapped[str] = mapped_column(String(36), ForeignKey("ai_providers.id", ondelete="CASCADE"), index=True)
    model_id: Mapped[str] = mapped_column(String(128), nullable=False)
    display_name: Mapped[str] = mapped_column(String(160), nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), default="PROVIDER_API", nullable=False)
    context_window: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    input_price_per_1m: Mapped[float | None] = mapped_column(Float, nullable=True)
    output_price_per_1m: Mapped[float | None] = mapped_column(Float, nullable=True)
    supports_structured_output: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    supports_json_mode: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_available: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    capabilities_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    last_synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint("provider_id", "model_id", name="uq_ai_models_provider_model"),
    )


class AIModelCatalogSnapshot(Base):
    __tablename__ = "ai_model_catalog_snapshots"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    provider_id: Mapped[str] = mapped_column(String(36), ForeignKey("ai_providers.id", ondelete="CASCADE"), index=True)
    credential_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("ai_credentials.id", ondelete="SET NULL"), nullable=True)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    models_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    raw_summary_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="SUCCESS", nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class AIActiveConfig(Base, TimestampMixin):
    __tablename__ = "ai_active_configs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), unique=True, index=True)
    provider_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("ai_providers.id", ondelete="SET NULL"), nullable=True)
    credential_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("ai_credentials.id", ondelete="SET NULL"), nullable=True)
    model_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    fallback_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    fallback_provider_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("ai_providers.id", ondelete="SET NULL"), nullable=True)
    fallback_model_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    max_input_tokens: Mapped[int] = mapped_column(Integer, default=8000, nullable=False)
    max_output_tokens: Mapped[int] = mapped_column(Integer, default=1200, nullable=False)
    timeout_seconds: Mapped[int] = mapped_column(Integer, default=45, nullable=False)
    daily_request_limit: Mapped[int] = mapped_column(Integer, default=100, nullable=False)
    daily_token_limit: Mapped[int] = mapped_column(Integer, default=200000, nullable=False)
    monthly_budget_usd: Mapped[float] = mapped_column(Float, default=10.0, nullable=False)
    hard_stop_on_budget: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    cache_ttl_seconds: Mapped[int] = mapped_column(Integer, default=300, nullable=False)


class AIUsage(Base):
    __tablename__ = "ai_usage"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    broker_account_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("broker_accounts.id", ondelete="SET NULL"), nullable=True)
    setup_id: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    provider_slug: Mapped[str] = mapped_column(String(32), nullable=False)
    model_id: Mapped[str] = mapped_column(String(128), nullable=False)
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    estimated_cost_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    cost_is_estimated: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    cache_hit: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="SUCCESS", nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True, nullable=False)

    __table_args__ = (
        Index("ix_ai_usage_user_created", "user_id", "created_at"),
    )


# ---------------------------------------------------------------------------
# D. Strategies, Versions, Mode Profiles & Market Data
# ---------------------------------------------------------------------------
class Strategy(Base, TimestampMixin):
    __tablename__ = "strategies"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    instrument: Mapped[str] = mapped_column(String(32), default="XAUUSD", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    current_version_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    # v2.0.3 Strategy Management soft-delete & status tracking (preserves historical records)
    status: Mapped[str] = mapped_column(String(24), default="ENABLED", nullable=False)  # ENABLED | DISABLED | ARCHIVED
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class StrategyVersion(Base):
    __tablename__ = "strategy_versions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    strategy_id: Mapped[str] = mapped_column(String(36), ForeignKey("strategies.id", ondelete="CASCADE"), index=True)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    config_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    modules_config_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    weights_json: Mapped[dict[str, float]] = mapped_column(JSON, nullable=False)
    thresholds_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    non_repainting_enforced: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint("strategy_id", "version_number", name="uq_strategy_versions_num"),
    )


class StrategyModeProfile(Base, TimestampMixin):
    __tablename__ = "strategy_mode_profiles"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    strategy_id: Mapped[str] = mapped_column(String(36), ForeignKey("strategies.id", ondelete="CASCADE"), index=True)
    mode: Mapped[str] = mapped_column(String(16), nullable=False)  # SCALPING | INTRADAY | SWING
    entry_timeframe: Mapped[str] = mapped_column(String(16), nullable=False)
    confirmation_timeframe: Mapped[str] = mapped_column(String(16), nullable=False)
    higher_timeframe: Mapped[str] = mapped_column(String(16), nullable=False)
    active_modules_json: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    score_threshold: Mapped[float] = mapped_column(Float, default=70.0, nullable=False)
    confluence_threshold: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    hard_filters_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    optional_filters_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    min_risk_reward: Mapped[float] = mapped_column(Float, default=2.0, nullable=False)
    sl_method: Mapped[str] = mapped_column(String(32), default="SWING_ATR_BUFFER", nullable=False)
    tp_method: Mapped[str] = mapped_column(String(32), default="LIQUIDITY_RR", nullable=False)
    atr_period: Mapped[int] = mapped_column(Integer, default=14, nullable=False)
    atr_multiplier: Mapped[float] = mapped_column(Float, default=1.2, nullable=False)
    max_spread_points: Mapped[float] = mapped_column(Float, default=30.0, nullable=False)
    session_config_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    max_holding_minutes: Mapped[int] = mapped_column(Integer, default=240, nullable=False)
    setup_expiry_minutes: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    pending_order_expiry_minutes: Mapped[int] = mapped_column(Integer, default=60, nullable=False)
    allow_overnight: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    allow_weekend: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    ai_prompt_profile: Mapped[str] = mapped_column(String(32), default="intraday_v1", nullable=False)
    ai_timeout_seconds: Mapped[int] = mapped_column(Integer, default=15, nullable=False)
    risk_profile_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    lot_profile_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    position_mgmt_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    news_filter_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    __table_args__ = (
        UniqueConstraint("strategy_id", "mode", name="uq_strategy_mode_profiles_mode"),
    )


class MarketData(Base):
    __tablename__ = "market_data"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    broker_account_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("broker_accounts.id", ondelete="SET NULL"), nullable=True, index=True
    )
    symbol: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    timeframe: Mapped[str] = mapped_column(String(16), index=True, nullable=False)
    candle_time_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True, nullable=False)
    open: Mapped[float] = mapped_column(Float, nullable=False)
    high: Mapped[float] = mapped_column(Float, nullable=False)
    low: Mapped[float] = mapped_column(Float, nullable=False)
    close: Mapped[float] = mapped_column(Float, nullable=False)
    tick_volume: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    spread_points: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_closed: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    data_source: Mapped[str] = mapped_column(String(32), default="MT5_EA", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "broker_account_id", "symbol", "timeframe", "candle_time_utc", "data_source",
            name="uq_market_data_account_bar",
        ),
    )


# ---------------------------------------------------------------------------
# E. Detected Setups, AI Analyses, Risk Assessments, Trade Cycles, Commands, Orders, Positions, Deals
# ---------------------------------------------------------------------------
class DetectedSetup(Base, TimestampMixin):
    __tablename__ = "detected_setups"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    setup_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    broker_account_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("broker_accounts.id", ondelete="CASCADE"), index=True
    )
    strategy_version_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("strategy_versions.id", ondelete="SET NULL"), nullable=True
    )
    mode: Mapped[str] = mapped_column(String(16), nullable=False)
    symbol: Mapped[str] = mapped_column(String(32), nullable=False)
    direction: Mapped[str] = mapped_column(String(8), nullable=False)  # BUY | SELL
    order_type: Mapped[str] = mapped_column(String(16), nullable=False)  # BUY_LIMIT | SELL_LIMIT
    entry_price: Mapped[float] = mapped_column(Float, nullable=False)
    stop_loss_price: Mapped[float] = mapped_column(Float, nullable=False)
    take_profit_price: Mapped[float] = mapped_column(Float, nullable=False)
    risk_reward: Mapped[float] = mapped_column(Float, nullable=False)
    confluence_score: Mapped[float] = mapped_column(Float, nullable=False)
    structure_fingerprint: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    modules_triggered_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    rejection_reasons_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="VALID", nullable=False)
    candle_time_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class TradeCycle(Base, TimestampMixin):
    __tablename__ = "trade_cycles"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    broker_account_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("broker_accounts.id", ondelete="CASCADE"), index=True
    )
    setup_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    trading_mode_locked: Mapped[str] = mapped_column(String(16), nullable=False)
    symbol: Mapped[str] = mapped_column(String(32), nullable=False)
    direction: Mapped[str | None] = mapped_column(String(8), nullable=True)
    state: Mapped[str] = mapped_column(String(32), default="CANDIDATE_DETECTED", index=True, nullable=False)
    is_active_lock: Mapped[bool] = mapped_column(Boolean, default=True, index=True, nullable=False)
    locked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    lock_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    broker_verified_closed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    active_command_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    broker_order_ticket: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    broker_position_ticket: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    locked_params_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    # v2.0.3 Strategy & Risk Mode snapshot locked for this trade cycle
    strategy_id: Mapped[str | None] = mapped_column(String(36), index=True, nullable=True)
    risk_mode_locked: Mapped[str] = mapped_column(String(24), default="PROTECTED", nullable=False)

    __table_args__ = (
        # Database-level guarantee: at most ONE active trade cycle per broker_account!
        Index(
            "uq_trade_cycles_active_account",
            "broker_account_id",
            unique=True,
            postgresql_where=text("is_active_lock = true"),
            sqlite_where=text("is_active_lock = 1"),
        ),
    )


class AIAnalysis(Base):
    __tablename__ = "ai_analyses"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    trade_cycle_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("trade_cycles.id", ondelete="SET NULL"), nullable=True, index=True
    )
    setup_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    provider_slug: Mapped[str] = mapped_column(String(32), nullable=False)
    model_id: Mapped[str] = mapped_column(String(128), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(32), default="v1", nullable=False)
    schema_version: Mapped[str] = mapped_column(String(32), default="v1", nullable=False)
    request_payload_hash: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    decision: Mapped[str] = mapped_column(String(16), nullable=False)  # APPROVE | REJECT | WAIT
    direction: Mapped[str] = mapped_column(String(8), nullable=False)  # BUY | SELL | NONE
    setup_valid: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    confidence_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    entry_assessment_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    stop_loss_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    take_profit_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    risk_reward: Mapped[float | None] = mapped_column(Float, nullable=True)
    invalidation_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    warnings_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    reasoning_summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    raw_validated_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    cache_hit: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # v2.0.2 FULL AI ANALYSIS MODE additive fields
    broker_account_id: Mapped[str | None] = mapped_column(String(36), index=True, nullable=True)
    analysis_mode: Mapped[str] = mapped_column(String(24), default="SCANNER_CONFIRM", nullable=False)
    correlation_id: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    symbol: Mapped[str | None] = mapped_column(String(32), nullable=True)
    market_bias: Mapped[str | None] = mapped_column(String(16), nullable=True)
    market_condition: Mapped[str | None] = mapped_column(String(24), nullable=True)
    timeframe: Mapped[str | None] = mapped_column(String(16), nullable=True)
    entry_type: Mapped[str | None] = mapped_column(String(16), nullable=True)
    risk_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    analysis_details_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    valid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    __table_args__ = (
        Index("ix_ai_analyses_account_mode_created", "broker_account_id", "analysis_mode", "created_at"),
    )


class PendingOrderEvaluation(Base):
    """Auditable history of every Pending Order Auto Re-Analysis cycle (v2.0.2)."""

    __tablename__ = "pending_order_evaluations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    correlation_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    broker_account_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("broker_accounts.id", ondelete="CASCADE"), index=True, nullable=False
    )
    trade_cycle_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("trade_cycles.id", ondelete="SET NULL"), nullable=True, index=True
    )
    pending_order_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("pending_orders.id", ondelete="SET NULL"), nullable=True
    )
    broker_ticket: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    symbol: Mapped[str] = mapped_column(String(32), nullable=False)
    trigger_reason: Mapped[str] = mapped_column(String(64), nullable=False)
    ai_action: Mapped[str] = mapped_column(String(24), nullable=False)
    thesis_status: Mapped[str] = mapped_column(String(24), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    previous_entry: Mapped[float | None] = mapped_column(Float, nullable=True)
    previous_sl: Mapped[float | None] = mapped_column(Float, nullable=True)
    previous_tp: Mapped[float | None] = mapped_column(Float, nullable=True)
    proposed_entry: Mapped[float | None] = mapped_column(Float, nullable=True)
    proposed_sl: Mapped[float | None] = mapped_column(Float, nullable=True)
    proposed_tp: Mapped[float | None] = mapped_column(Float, nullable=True)
    reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    invalidation_reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    risk_approved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    risk_rejection_reasons_json: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    execution_status: Mapped[str] = mapped_column(String(32), default="RECORDED", nullable=False)
    ai_provider_slug: Mapped[str | None] = mapped_column(String(32), nullable=True)
    ai_model_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    market_context_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True, nullable=False)


class RiskAssessment(Base):
    __tablename__ = "risk_assessments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    trade_cycle_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("trade_cycles.id", ondelete="SET NULL"), nullable=True, index=True
    )
    setup_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    broker_account_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("broker_accounts.id", ondelete="CASCADE"), index=True
    )
    approved: Mapped[bool] = mapped_column(Boolean, nullable=False)
    lot_mode: Mapped[str] = mapped_column(String(16), nullable=False)
    calculated_lot: Mapped[float | None] = mapped_column(Float, nullable=True)
    estimated_risk_amount: Mapped[float | None] = mapped_column(Float, nullable=True)
    estimated_risk_percent: Mapped[float | None] = mapped_column(Float, nullable=True)
    estimated_margin: Mapped[float | None] = mapped_column(Float, nullable=True)
    checks_passed_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    rejection_reasons_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    # v2.0.3 Five-Mode Risk Control audit fields
    risk_mode: Mapped[str] = mapped_column(String(24), default="PROTECTED", nullable=False)
    disabled_policies_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    mandatory_checks_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    effective_config_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class TradeCommand(Base, TimestampMixin):
    __tablename__ = "trade_commands"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    command_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, index=True, nullable=False)
    trade_cycle_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("trade_cycles.id", ondelete="CASCADE"), index=True
    )
    broker_account_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("broker_accounts.id", ondelete="CASCADE"), index=True
    )
    setup_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    action: Mapped[str] = mapped_column(String(32), nullable=False)  # PLACE_PENDING_LIMIT | CANCEL_PENDING | CLOSE_POSITION
    symbol: Mapped[str] = mapped_column(String(32), nullable=False)
    order_type: Mapped[str | None] = mapped_column(String(16), nullable=True)  # BUY_LIMIT | SELL_LIMIT ONLY
    volume: Mapped[float | None] = mapped_column(Float, nullable=True)
    entry_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    stop_loss: Mapped[float | None] = mapped_column(Float, nullable=True)
    take_profit: Mapped[float | None] = mapped_column(Float, nullable=True)
    deviation_points: Mapped[int] = mapped_column(Integer, default=20, nullable=False)
    magic_number: Mapped[int] = mapped_column(BigInteger, default=260501, nullable=False)
    comment: Mapped[str] = mapped_column(String(64), default="DBS TRADE", nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="CREATED", index=True, nullable=False)
    ea_retcode: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ea_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PendingOrder(Base, TimestampMixin):
    __tablename__ = "pending_orders"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    trade_cycle_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("trade_cycles.id", ondelete="CASCADE"), index=True
    )
    broker_account_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("broker_accounts.id", ondelete="CASCADE"), index=True
    )
    command_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    broker_ticket: Mapped[int] = mapped_column(BigInteger, index=True, nullable=False)
    symbol: Mapped[str] = mapped_column(String(32), nullable=False)
    order_type: Mapped[str] = mapped_column(String(16), nullable=False)  # BUY_LIMIT | SELL_LIMIT
    volume: Mapped[float] = mapped_column(Float, nullable=False)
    price_open: Mapped[float] = mapped_column(Float, nullable=False)
    sl: Mapped[float] = mapped_column(Float, nullable=False)
    tp: Mapped[float] = mapped_column(Float, nullable=False)
    expiration_utc: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="PLACED", nullable=False)
    broker_time_utc: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # v2.0.2 Pending Order Auto Re-Analysis lifecycle metadata
    modification_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_reanalyzed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    thesis_status: Mapped[str] = mapped_column(String(24), default="VALID", nullable=False)
    last_ai_action: Mapped[str | None] = mapped_column(String(24), nullable=True)
    entry_thesis_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)


class Position(Base, TimestampMixin):
    __tablename__ = "positions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    trade_cycle_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("trade_cycles.id", ondelete="CASCADE"), index=True
    )
    broker_account_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("broker_accounts.id", ondelete="CASCADE"), index=True
    )
    broker_position_ticket: Mapped[int] = mapped_column(BigInteger, index=True, nullable=False)
    symbol: Mapped[str] = mapped_column(String(32), nullable=False)
    direction: Mapped[str] = mapped_column(String(8), nullable=False)
    volume_initial: Mapped[float] = mapped_column(Float, nullable=False)
    volume_current: Mapped[float] = mapped_column(Float, nullable=False)
    price_open: Mapped[float] = mapped_column(Float, nullable=False)
    sl: Mapped[float] = mapped_column(Float, nullable=False)
    tp: Mapped[float] = mapped_column(Float, nullable=False)
    price_current: Mapped[float | None] = mapped_column(Float, nullable=True)
    swap: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    commission: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    floating_profit: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    realized_profit: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="OPEN", nullable=False)
    opened_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    closed_at_utc: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    close_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)


class Deal(Base):
    __tablename__ = "deals"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    trade_cycle_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("trade_cycles.id", ondelete="SET NULL"), nullable=True, index=True
    )
    broker_account_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("broker_accounts.id", ondelete="CASCADE"), index=True
    )
    broker_deal_ticket: Mapped[int] = mapped_column(BigInteger, nullable=False)
    broker_order_ticket: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    broker_position_ticket: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    symbol: Mapped[str] = mapped_column(String(32), nullable=False)
    entry_type: Mapped[str] = mapped_column(String(16), nullable=False)  # IN | OUT | INOUT
    direction: Mapped[str] = mapped_column(String(8), nullable=False)
    volume: Mapped[float] = mapped_column(Float, nullable=False)
    price: Mapped[float] = mapped_column(Float, nullable=False)
    commission: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    swap: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    profit: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    fee: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    deal_time_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    comment: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint("broker_account_id", "broker_deal_ticket", name="uq_deals_account_ticket"),
        Index("ix_deals_account_deal_time", "broker_account_id", "deal_time_utc"),
    )


# ---------------------------------------------------------------------------
# F. Risk Settings, Lot Settings, System Settings, Audit Logs & Notifications
# ---------------------------------------------------------------------------
class RiskSetting(Base, TimestampMixin):
    __tablename__ = "risk_settings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    broker_account_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("broker_accounts.id", ondelete="CASCADE"), unique=True, index=True
    )
    require_stop_loss: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    min_risk_reward: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_risk_per_trade_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_daily_loss_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_weekly_loss_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_drawdown_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_consecutive_losses: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_spread_points: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_slippage_points: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_margin_usage_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    min_margin_level_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_open_positions: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    max_pending_orders: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    max_holding_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    allow_overnight: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    allow_weekend: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    news_filter_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    emergency_close_positions_policy: Mapped[str] = mapped_column(
        String(32), default="MANUAL_CONFIRM", nullable=False
    )
    configured_by_user: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # v2.0.3 Five-Mode Risk Control (PROTECTED | BALANCED | AGGRESSIVE | CUSTOM | OFF)
    risk_mode: Mapped[str] = mapped_column(String(24), default="PROTECTED", nullable=False)
    pending_risk_mode: Mapped[str | None] = mapped_column(String(24), nullable=True)
    parameter_states_json: Mapped[dict[str, bool]] = mapped_column(JSON, default=dict, nullable=False)
    aggressive_acknowledged: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    aggressive_acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    off_acknowledged: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    off_acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    off_activated_by_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    mode_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    broker_account: Mapped[BrokerAccount] = relationship(back_populates="risk_setting")


class LotSetting(Base, TimestampMixin):
    __tablename__ = "lot_settings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    broker_account_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("broker_accounts.id", ondelete="CASCADE"), unique=True, index=True
    )
    lot_mode: Mapped[str] = mapped_column(String(16), default="MANUAL", nullable=False)  # MANUAL | AUTO
    manual_lot_size: Mapped[float | None] = mapped_column(Float, nullable=True)
    auto_lot_basis: Mapped[str] = mapped_column(String(16), default="EQUITY", nullable=False)  # BALANCE | EQUITY
    auto_risk_percent: Mapped[float | None] = mapped_column(Float, nullable=True)
    configured_by_user: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    broker_account: Mapped[BrokerAccount] = relationship(back_populates="lot_setting")


class SystemSetting(Base, TimestampMixin):
    __tablename__ = "system_settings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    key: Mapped[str] = mapped_column(String(120), unique=True, index=True, nullable=False)
    value_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_by_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    broker_account_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("broker_accounts.id", ondelete="SET NULL"), nullable=True, index=True
    )
    actor_type: Mapped[str] = mapped_column(String(24), default="SYSTEM", nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    resource_type: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    severity: Mapped[str] = mapped_column(String(16), default="INFO", nullable=False)
    details_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True, nullable=False)

    __table_args__ = (
        Index("ix_audit_logs_user_created", "user_id", "created_at"),
    )


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    broker_account_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("broker_accounts.id", ondelete="SET NULL"), nullable=True
    )
    category: Mapped[str] = mapped_column(String(48), index=True, nullable=False)
    severity: Mapped[str] = mapped_column(String(16), default="INFO", nullable=False)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True, nullable=False)

    __table_args__ = (
        Index("ix_notifications_user_read_created", "user_id", "is_read", "created_at"),
    )


class EANonce(Base):
    """Persistent anti-replay nonce store for MT5 EA HMAC requests (DBS-SEC-003)."""

    __tablename__ = "ea_nonces"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    ea_client_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    nonce: Mapped[str] = mapped_column(String(128), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint("ea_client_id", "nonce", name="uq_ea_nonces_client_nonce"),
    )


class EAProcessedEvent(Base):
    """Persistent deduplication log for MT5 EA trade lifecycle events (DBS-SEC-003)."""

    __tablename__ = "ea_processed_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    broker_account_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("broker_accounts.id", ondelete="CASCADE"), index=True, nullable=False
    )
    event_idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True, nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "broker_account_id", "event_idempotency_key", name="uq_ea_processed_events_account_key"
        ),
    )


class DualAIConsensusRun(Base):
    """Complete auditable record of a Dual-AI (AI 1 Analyst + AI 2 Blind/Critique Validator) Consensus run (v2.1.0)."""

    __tablename__ = "dual_ai_consensus_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    correlation_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    broker_account_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("broker_accounts.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    trade_cycle_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("trade_cycles.id", ondelete="SET NULL"), nullable=True, index=True
    )
    trade_command_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    symbol: Mapped[str] = mapped_column(String(32), nullable=False)
    timeframe: Mapped[str] = mapped_column(String(16), default="M5", nullable=False)
    trigger_reason: Mapped[str] = mapped_column(String(64), default="MANUAL_USER_ANALYSIS", nullable=False)
    execution_mode: Mapped[str] = mapped_column(String(24), default="ANALYSIS_ONLY", nullable=False)
    snapshot_hash: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    snapshot_bid: Mapped[float | None] = mapped_column(Float, nullable=True)
    snapshot_ask: Mapped[float | None] = mapped_column(Float, nullable=True)
    snapshot_spread_points: Mapped[float | None] = mapped_column(Float, nullable=True)
    snapshot_timestamp_utc: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # AI 1 — Primary Market Analyst
    ai1_provider_slug: Mapped[str] = mapped_column(String(32), default="none", nullable=False)
    ai1_model_id: Mapped[str] = mapped_column(String(128), default="none", nullable=False)
    ai1_status: Mapped[str] = mapped_column(String(24), default="PENDING", nullable=False)
    ai1_direction: Mapped[str] = mapped_column(String(16), default="NO_TRADE", nullable=False)
    ai1_order_type: Mapped[str] = mapped_column(String(16), default="NONE", nullable=False)
    ai1_entry_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    ai1_entry_zone_low: Mapped[float | None] = mapped_column(Float, nullable=True)
    ai1_entry_zone_high: Mapped[float | None] = mapped_column(Float, nullable=True)
    ai1_stop_loss: Mapped[float | None] = mapped_column(Float, nullable=True)
    ai1_take_profit_1: Mapped[float | None] = mapped_column(Float, nullable=True)
    ai1_take_profit_2: Mapped[float | None] = mapped_column(Float, nullable=True)
    ai1_take_profit_3: Mapped[float | None] = mapped_column(Float, nullable=True)
    ai1_risk_reward: Mapped[float | None] = mapped_column(Float, nullable=True)
    ai1_confidence: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    ai1_reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    ai1_invalidation: Mapped[str] = mapped_column(Text, default="", nullable=False)
    ai1_analysis_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    ai1_latency_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    ai1_prompt_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    ai1_completion_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    ai1_total_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    ai1_estimated_cost_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    ai1_error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)

    # AI 2 — Independent Market Validator (Blind Stage 1 + Critique Stage 2)
    ai2_provider_slug: Mapped[str] = mapped_column(String(32), default="none", nullable=False)
    ai2_model_id: Mapped[str] = mapped_column(String(128), default="none", nullable=False)
    ai2_status: Mapped[str] = mapped_column(String(24), default="PENDING", nullable=False)
    ai2_blind_bias: Mapped[str | None] = mapped_column(String(16), nullable=True)
    ai2_blind_tradable: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    ai2_blind_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    ai2_blind_summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    ai2_blind_trap_risk: Mapped[str] = mapped_column(Text, default="", nullable=False)
    ai2_verdict: Mapped[str] = mapped_column(String(16), default="WAIT", nullable=False)
    ai2_direction_agreed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    ai2_confidence: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    ai2_critique: Mapped[str] = mapped_column(Text, default="", nullable=False)
    ai2_differences_json: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    ai2_stage2_called: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    ai2_analysis_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    ai2_latency_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    ai2_prompt_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    ai2_completion_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    ai2_total_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    ai2_estimated_cost_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    ai2_error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)

    # Consensus & Execution Lifecycle
    consensus_status: Mapped[str] = mapped_column(String(32), default="HOLD_ERROR", index=True, nullable=False)
    consensus_direction: Mapped[str] = mapped_column(String(16), default="NONE", nullable=False)
    consensus_reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    signal_valid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approval_status: Mapped[str] = mapped_column(String(24), default="NOT_REQUIRED", nullable=False)
    approved_by_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    execution_status: Mapped[str] = mapped_column(String(32), default="ANALYSIS_ONLY", nullable=False)
    execution_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    risk_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    risk_rejections_json: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    reanalysis_of_run_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    total_latency_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_estimated_cost_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True, nullable=False)
