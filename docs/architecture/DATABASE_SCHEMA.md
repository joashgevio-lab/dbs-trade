# DBS TRADE — Database Schema Specification

Versi: 1.0 | Engine Target: PostgreSQL 16 (dengan dukungan test lokal SQLite/SQLAlchemy 2.0) | Migrasi: Alembic

## 1. Prinsip Desain Skema

- **Normalisasi & Integritas Referensial**: Seluruh relasi antar entitas memakai `FOREIGN KEY` eksplisit dan index pada kolom query utama (`user_id`, `broker_account_id`, `setup_id`, `state`, `created_at`).
- **UTC Timestamps**: Seluruh kolom waktu (`created_at`, `updated_at`, `occurred_at`, `expires_at`) disimpan dalam UTC (`TIMESTAMP WITH TIME ZONE`). Timestamp server broker disimpan terpisah (`broker_time_utc`, `broker_timezone_offset`).
- **Encryption at Rest untuk Secret**: API key AI dan kredensial sensitif EA **tidak pernah** disimpan plaintext. Kolom `encrypted_secret` dienkripsi menggunakan AES-256-GCM / Fernet dengan master key terpisah dari database (`SECRET_ENCRYPTION_KEY` di environment/secret store), ditambah `secret_fingerprint` (SHA-256 prefix / last-4 masked display).
- **Single Active Trade Cycle Enforcement**: Tabel `trade_cycles` memiliki kolom `is_active_lock` (boolean) dan **partial unique index** `uq_trade_cycles_active_account ON trade_cycles (broker_account_id) WHERE is_active_lock = true` sehingga secara fisik mustahil bagi dua siklus aktif berada pada akun broker yang sama secara bersamaan, bahkan di bawah race condition multi-worker.
- **Idempotency**: `trade_commands.idempotency_key`, `detected_setups.setup_id`, dan `mt5_events.event_idempotency_key` bersifat `UNIQUE`.

---

## 2. Diagram Entitas (ER Diagram Ringkas)

```mermaid
erDiagram
    users ||--o{ sessions : has
    users ||--o{ devices : owns
    users ||--o{ broker_accounts : manages
    users ||--o{ ai_credentials : stores
    users ||--o{ strategies : authors
    users ||--o{ notifications : receives
    users ||--o{ audit_logs : generates

    broker_accounts ||--o| mt5_connections : links
    broker_accounts ||--o{ vps_heartbeats : reports
    broker_accounts ||--o{ account_snapshots : snapshots
    broker_accounts ||--o| risk_settings : governed_by
    broker_accounts ||--o| lot_settings : sized_by
    broker_accounts ||--o{ trade_cycles : executes

    ai_providers ||--o{ ai_credentials : authenticates
    ai_providers ||--o{ ai_models : provides
    ai_providers ||--o{ ai_model_catalog_snapshots : caches
    users ||--o| ai_active_configs : selects
    users ||--o{ ai_usage : tracks

    strategies ||--o{ strategy_versions : versions
    strategies ||--o{ strategy_mode_profiles : configures

    trade_cycles ||--o| detected_setups : originated_from
    trade_cycles ||--o{ ai_analyses : evaluated_by
    trade_cycles ||--o{ risk_assessments : vetted_by
    trade_cycles ||--o{ trade_commands : dispatches
    trade_cycles ||--o{ pending_orders : tracks
    trade_cycles ||--o{ positions : tracks
    trade_cycles ||--o{ deals : settles
```

---

## 3. Daftar 30 Entitas Minimum & Kolom Kunci

### A. Autentikasi, Pengguna & Perangkat
1. **`users`**: `id (UUID PK)`, `email (UNIQUE)`, `password_hash (Argon2id)`, `full_name`, `role (USER|ADMIN)`, `timezone (default UTC)`, `is_active`, `is_verified`, `created_at`, `updated_at`.
2. **`sessions`**: `id (UUID PK)`, `user_id (FK)`, `device_id (FK nullable)`, `refresh_token_hash (UNIQUE)`, `token_family_id (UUID)`, `expires_at`, `revoked_at`, `revoked_reason`, `ip_address`, `user_agent`, `created_at`, `updated_at`.
3. **`devices`**: `id (UUID PK)`, `user_id (FK)`, `device_identifier`, `device_name`, `platform (ANDROID|WEB)`, `app_version`, `push_token`, `last_seen_at`, `is_trusted`, `created_at`, `updated_at`.

### B. Akun Broker, MT5 & VPS
4. **`broker_accounts`**: `id (UUID PK)`, `user_id (FK)`, `label`, `broker_name`, `account_number`, `server_name`, `environment (DEMO|LIVE)`, `currency`, `leverage`, `active_symbol (default XAUUSD)`, `active_mode (SCALPING|INTRADAY|SWING)`, `pending_next_mode`, `auto_trading_enabled (default false)`, `live_trading_enabled (default false)`, `live_risk_confirmed_at`, `emergency_stop_active (default false)`, `symbol_specs_json`, `created_at`, `updated_at`.
5. **`mt5_connections`**: `id (UUID PK)`, `broker_account_id (FK UNIQUE)`, `ea_client_id (UNIQUE)`, `ea_secret_encrypted`, `ea_secret_prefix`, `ea_version`, `terminal_build`, `connection_status (ONLINE|OFFLINE|DEGRADED|DISCONNECTED)`, `mt5_trade_allowed`, `last_heartbeat_at`, `last_reconciliation_at`, `reconciliation_status (OK|MISMATCH|UNKNOWN)`, `created_at`, `updated_at`.
6. **`vps_heartbeats`**: `id (UUID PK)`, `broker_account_id (FK)`, `mt5_connection_id (FK)`, `vps_hostname`, `cpu_percent`, `memory_percent`, `ping_ms`, `terminal_connected`, `ea_loaded`, `broker_server_time_utc`, `received_at`, `created_at`.
7. **`account_snapshots`**: `id (UUID PK)`, `broker_account_id (FK)`, `balance`, `equity`, `margin`, `free_margin`, `margin_level`, `floating_pl`, `open_positions_count`, `pending_orders_count`, `current_spread_points`, `current_bid`, `current_ask`, `broker_time_utc`, `created_at`.

### C. AI Center & Cost Control
8. **`ai_providers`**: `id (UUID PK)`, `slug (UNIQUE: openai|gemini|anthropic|deepseek|openrouter|custom)`, `display_name`, `base_url_default`, `supports_dynamic_catalog`, `supports_structured_output`, `auth_header_type`, `docs_url`, `is_enabled`, `created_at`, `updated_at`.
9. **`ai_credentials`**: `id (UUID PK)`, `user_id (FK)`, `provider_id (FK)`, `label`, `encrypted_api_key`, `key_masked_display`, `custom_base_url`, `is_valid`, `last_tested_at`, `last_test_status`, `last_test_latency_ms`, `created_at`, `updated_at`.
10. **`ai_models`**: `id (UUID PK)`, `provider_id (FK)`, `model_id`, `display_name`, `source_type (PROVIDER_API|DOCUMENTED_STATIC)`, `context_window`, `max_output_tokens`, `input_price_per_1m`, `output_price_per_1m`, `supports_structured_output`, `supports_json_mode`, `is_available`, `capabilities_json`, `last_synced_at`, `created_at`, `updated_at`. (`UNIQUE(provider_id, model_id)`).
11. **`ai_model_catalog_snapshots`**: `id (UUID PK)`, `provider_id (FK)`, `credential_id (FK nullable)`, `source_type`, `models_count`, `raw_summary_json`, `fetched_at`, `status (SUCCESS|FAILED)`, `error_message`, `created_at`.
12. **`ai_active_configs`**: `id (UUID PK)`, `user_id (FK UNIQUE)`, `provider_id (FK nullable)`, `credential_id (FK nullable)`, `model_id (nullable)`, `fallback_enabled (default false)`, `fallback_provider_id (nullable)`, `fallback_model_id (nullable)`, `max_input_tokens (default 2000)`, `max_output_tokens (default 350)`, `timeout_seconds (default 15)`, `daily_request_limit (default 100)`, `daily_token_limit (default 200000)`, `monthly_budget_usd (default 10.0)`, `hard_stop_on_budget (default true)`, `cache_ttl_seconds (default 300)`, `created_at`, `updated_at`.
13. **`ai_usage`**: `id (UUID PK)`, `user_id (FK)`, `broker_account_id (FK nullable)`, `setup_id (nullable)`, `provider_slug`, `model_id`, `prompt_tokens`, `completion_tokens`, `total_tokens`, `estimated_cost_usd`, `cost_is_estimated (default true)`, `latency_ms`, `cache_hit (default false)`, `status (SUCCESS|TIMEOUT|ERROR|RATE_LIMITED|BUDGET_BLOCKED|SCHEMA_INVALID)`, `error_code`, `created_at`.

### D. Strategi, Mode & Data Pasar
14. **`strategies`**: `id (UUID PK)`, `user_id (FK)`, `name`, `description`, `instrument (default XAUUSD)`, `is_active`, `current_version_id`, `created_at`, `updated_at`.
15. **`strategy_versions`**: `id (UUID PK)`, `strategy_id (FK)`, `version_number`, `config_hash`, `modules_config_json`, `weights_json`, `thresholds_json`, `non_repainting_enforced (default true)`, `notes`, `created_at`.
16. **`strategy_mode_profiles`**: `id (UUID PK)`, `strategy_id (FK)`, `mode (SCALPING|INTRADAY|SWING)`, `entry_timeframe`, `confirmation_timeframe`, `higher_timeframe`, `active_modules_json`, `score_threshold`, `confluence_threshold`, `hard_filters_json`, `optional_filters_json`, `min_risk_reward`, `sl_method`, `tp_method`, `atr_period`, `atr_multiplier`, `max_spread_points`, `session_config_json`, `max_holding_minutes`, `setup_expiry_minutes`, `pending_order_expiry_minutes`, `allow_overnight (default false)`, `allow_weekend (default false)`, `ai_prompt_profile`, `ai_timeout_seconds`, `risk_profile_json`, `lot_profile_json`, `position_mgmt_json`, `news_filter_json`, `created_at`, `updated_at`. (`UNIQUE(strategy_id, mode)`).
17. **`market_data`**: `id (UUID PK)`, `broker_account_id (FK nullable)`, `symbol`, `timeframe`, `candle_time_utc`, `open`, `high`, `low`, `close`, `tick_volume`, `spread_points`, `is_closed (default true)`, `data_source`, `created_at`. (`UNIQUE(symbol, timeframe, candle_time_utc, data_source)`).

### E. Siklus Trading, Keputusan & Eksekusi
18. **`detected_setups`**: `id (UUID PK)`, `setup_id (UNIQUE string)`, `broker_account_id (FK)`, `strategy_version_id (FK nullable)`, `mode`, `symbol`, `direction (BUY|SELL)`, `order_type (BUY_LIMIT|SELL_LIMIT)`, `entry_price`, `stop_loss_price`, `take_profit_price`, `risk_reward`, `confluence_score`, `structure_fingerprint`, `modules_triggered_json`, `rejection_reasons_json`, `status (VALID|REJECTED_LOCAL|EXPIRED)`, `candle_time_utc`, `expires_at`, `created_at`, `updated_at`.
19. **`ai_analyses`**: `id (UUID PK)`, `trade_cycle_id (FK nullable)`, `setup_id (FK/ref)`, `provider_slug`, `model_id`, `prompt_version`, `schema_version`, `request_payload_hash`, `decision (APPROVE|REJECT|WAIT)`, `direction (BUY|SELL|NONE)`, `setup_valid`, `confidence_score`, `entry_assessment_json`, `stop_loss_json`, `take_profit_json`, `risk_reward`, `invalidation_json`, `warnings_json`, `reasoning_summary`, `raw_validated_json`, `cache_hit`, `latency_ms`, `created_at`.
20. **`risk_assessments`**: `id (UUID PK)`, `trade_cycle_id (FK nullable)`, `setup_id`, `broker_account_id (FK)`, `approved (bool)`, `lot_mode (MANUAL|AUTO)`, `calculated_lot`, `estimated_risk_amount`, `estimated_risk_percent`, `estimated_margin`, `checks_passed_json`, `rejection_reasons_json`, `evaluated_at`, `created_at`.
21. **`trade_cycles`**: `id (UUID PK)`, `broker_account_id (FK)`, `setup_id (UNIQUE)`, `trading_mode_locked`, `symbol`, `direction`, `state (IDLE|CANDIDATE_DETECTED|AI_PENDING|APPROVED|ORDER_PENDING|POSITION_ACTIVE|CLOSING|CLOSED|CANCELLED|EXPIRED|REJECTED|ERROR_LOCKED)`, `is_active_lock (bool)`, `locked_at`, `released_at`, `lock_reason`, `broker_verified_closed (bool default false)`, `active_command_id (nullable)`, `broker_order_ticket (nullable)`, `broker_position_ticket (nullable)`, `locked_params_json`, `error_message`, `created_at`, `updated_at`.
    - **Partial Unique Index (PostgreSQL)**: `CREATE UNIQUE INDEX uq_trade_cycles_active_account ON trade_cycles (broker_account_id) WHERE is_active_lock = true;`
22. **`trade_commands`**: `id (UUID PK)`, `command_id (UNIQUE string)`, `idempotency_key (UNIQUE string)`, `trade_cycle_id (FK)`, `broker_account_id (FK)`, `setup_id`, `action (PLACE_PENDING_LIMIT|CANCEL_PENDING|CLOSE_POSITION)`, `symbol`, `order_type (BUY_LIMIT|SELL_LIMIT nullable)`, `volume`, `entry_price`, `stop_loss`, `take_profit`, `deviation_points`, `magic_number`, `comment`, `expires_at`, `status (CREATED|DISPATCHED|ACKNOWLEDGED|EXECUTED|REJECTED|EXPIRED|FAILED)`, `ea_retcode`, `ea_message`, `dispatched_at`, `acknowledged_at`, `created_at`, `updated_at`.
23. **`pending_orders`**: `id (UUID PK)`, `trade_cycle_id (FK)`, `broker_account_id (FK)`, `command_id`, `broker_ticket (BIGINT)`, `symbol`, `order_type (BUY_LIMIT|SELL_LIMIT)`, `volume`, `price_open`, `sl`, `tp`, `expiration_utc`, `status (PLACED|FILLED|PARTIAL_FILLED|CANCELLED|EXPIRED|REJECTED)`, `broker_time_utc`, `created_at`, `updated_at`.
24. **`positions`**: `id (UUID PK)`, `trade_cycle_id (FK)`, `broker_account_id (FK)`, `broker_position_ticket (BIGINT)`, `symbol`, `direction (BUY|SELL)`, `volume_initial`, `volume_current`, `price_open`, `sl`, `tp`, `price_current`, `swap`, `commission`, `floating_profit`, `realized_profit`, `status (OPEN|PARTIAL|CLOSING|CLOSED)`, `opened_at_utc`, `closed_at_utc`, `close_reason`, `created_at`, `updated_at`.
25. **`deals`**: `id (UUID PK)`, `trade_cycle_id (FK nullable)`, `broker_account_id (FK)`, `broker_deal_ticket (BIGINT UNIQUE per account)`, `broker_order_ticket`, `broker_position_ticket`, `symbol`, `entry_type (IN|OUT|INOUT)`, `direction`, `volume`, `price`, `commission`, `swap`, `profit`, `fee`, `deal_time_utc`, `comment`, `created_at`.

### F. Risk, Lot, System, Audit & Notifikasi
26. **`risk_settings`**: `id (UUID PK)`, `broker_account_id (FK UNIQUE)`, `require_stop_loss (default true)`, `min_risk_reward`, `max_risk_per_trade_pct`, `max_daily_loss_pct`, `max_weekly_loss_pct`, `max_drawdown_pct`, `max_consecutive_losses`, `max_spread_points`, `max_slippage_points`, `max_margin_usage_pct`, `min_margin_level_pct`, `max_open_positions (fixed 1)`, `max_pending_orders (fixed 1)`, `max_holding_minutes`, `allow_overnight (default false)`, `allow_weekend (default false)`, `news_filter_enabled (default false)`, `emergency_close_positions_policy (MANUAL_CONFIRM|AUTO_ON_EMERGENCY)`, `configured_by_user (default false)`, `created_at`, `updated_at`.
27. **`lot_settings`**: `id (UUID PK)`, `broker_account_id (FK UNIQUE)`, `lot_mode (MANUAL|AUTO)`, `manual_lot_size (nullable — wajib diisi user)`, `auto_lot_basis (BALANCE|EQUITY)`, `auto_risk_percent (nullable — wajib diisi user)`, `configured_by_user (default false)`, `created_at`, `updated_at`.
28. **`system_settings`**: `id (UUID PK)`, `key (UNIQUE)`, `value_json`, `description`, `updated_by_user_id`, `created_at`, `updated_at`.
29. **`audit_logs`**: `id (UUID PK)`, `user_id (FK nullable)`, `broker_account_id (FK nullable)`, `actor_type (USER|SYSTEM|EA|AI|RISK_ENGINE)`, `event_type`, `resource_type`, `resource_id`, `severity (INFO|WARNING|CRITICAL)`, `details_json (redacted)`, `ip_address`, `created_at`.
30. **`notifications`**: `id (UUID PK)`, `user_id (FK)`, `broker_account_id (FK nullable)`, `category`, `severity (INFO|WARNING|ERROR|CRITICAL)`, `title`, `message`, `metadata_json`, `is_read (default false)`, `read_at`, `created_at`.
