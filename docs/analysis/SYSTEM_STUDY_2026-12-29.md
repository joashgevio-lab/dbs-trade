# DBS TRADE — System Study & Architecture Analysis (`main`)

- **Tanggal Analisis:** 2026-12-29
- **Branch Aktif:** `main` (`.git/HEAD` -> `ref: refs/heads/main`)
- **Commit HEAD Aktual:** `fe339c5766ad787076c16029c9abc3e59ee44552`
- **Target Audit:** `G:\App\dbs-trade` (Read-Only Analysis)
- **Status Perbandingan Sebelumnya:** File `docs/analysis/SYSTEM_STUDY_2026-12-28.md` tidak ditemukan pada repository; perbandingan inkremental dilakukan terhadap baseline `CHANGELOG.md` (`v2.0.3`, migrasi `0004`) untuk memetakan seluruh fitur baru di `v2.0.4`–`v2.1.0` (migrasi `0005`–`0007`).

---

## 1. Identitas Branch, Versi Komponen, & Delta Inkremental

### 1.1 Matriks Versi Komponen Aktual
| Komponen | Lokasi File | Versi Aktual | Catatan |
|---|---|---|---|
| Backend App Config | `backend/app/core/config.py:23` | `2.1.0` | `app_version = "2.1.0"` |
| Backend Packaging | `backend/pyproject.toml:7` | `2.0.3` | **Version mismatch** terhadap `config.py` (`2.1.0`) |
| Database / Alembic | `backend/migrations/versions/0007_v210_dual_ai_consensus.py:13` | `0007_v210_dual_ai_consensus` | Rantai `0001` -> `0007` |
| MT5 Expert Advisor | `mt5-ea/Include/Config.mqh:21`, `mt5-ea/DBS_TRADE.mq5:14` | `2.0.4` | `#define DBS_EA_VERSION "2.0.4"`, `InpAllowMarketExecution = false` |
| Web Dashboard PRO | `web-app/package.json:4` | `2.1.0` | React `^19.0.0`, Vite `^6.4.6`, Tailwind `^4.0.14`, Lightweight Charts `^4.2.3` |
| Android Hybrid APK | `android-app/app/build.gradle.kts:16-17` | `2.1.0` (`versionCode = 10`) | `compileSdk = 35`, `minSdk = 26`, WebView Host (`https://appassets.dbs.local/`) + Native Keystore Bridge |
| Changelog | `CHANGELOG.md:5` | `2.0.3` | Belum diperbarui untuk `v2.0.4`, `v2.0.5`, dan `v2.1.0` |

### 1.2 Perubahan Baru Sejak Baseline `v2.0.3` (Migrasi `0005`–`0007`)
1. **`0005_full_ai_min_confidence.py` (2026-12-28):** Menambahkan `broker_accounts.full_ai_min_confidence` (default `65.0`).
2. **`0006_v204_ai_modes_be_trailing.py` (2026-12-28, v2.0.4):**
   - Menambahkan master switch `ai_enabled`, 3-mode AI (`ai_operating_mode`: `STANDARD` | `FULL_AI` | `HYBRID`, kini ditambah `DUAL_AI` di v2.1.0).
   - Menambahkan **Auto Break-Even** (`auto_breakeven_enabled`, `breakeven_trigger_pct`, `breakeven_offset_points`) dan **Trailing Stop** (`trailing_stop_enabled`, `trailing_distance_points`, `trailing_step_points`) yang dikirim ke EA via response `POST /mt5/ea/heartbeat` (`mt5_bridge.py:410-415`) dan dieksekusi di `DBS_TRADE.mq5:412-423` (`ManageOpenPositionsProtection`).
   - Menambahkan auto-sync closed deals MT5 (7 hari terakhir, max 30 deals per sync) pada `SendReconcileSnapshot` (`Reconciler.mqh:78-125` -> `mt5_bridge.py:1363-1414`).
3. **`0007_v210_dual_ai_consensus.py` (2026-12-29, v2.1.0 — Dual-AI Consensus):**
   - Menambahkan 15 kolom baru di `broker_accounts` (`dual_ai_execution_mode`: `ANALYSIS_ONLY` | `MANUAL_APPROVAL` | `AUTOMATIC`, `dual_ai_scanner_prefilter`, `dual_ai_auto_reanalysis`, `dual_ai_timeout_sec`, `dual_ai_max_retries`, `dual_ai_signal_ttl_sec`, `dual_ai_min_confidence`, `dual_ai_max_price_drift_points`, konfigurasi slot AI 1 & AI 2 independen, serta `analytics_reset_at`).
   - Menambahkan tabel baru `dual_ai_consensus_runs` (audit lengkap AI 1 proposal, AI 2 blind read + adversarial critique, consensus status, TTL, approval, execution status, token/latency/cost).
   - Menambahkan engine `backend/app/decision/dual_ai_engine.py`, prompt `backend/app/ai/prompts/dual_ai_templates.py`, UI Web `DualAiControlPanel.tsx` & `DualAiComparisonTab.tsx`, serta test `test_phase11_v210_dual_ai_consensus.py`.

---

## 2. Inventaris Komponen Proyek
- **`backend/`**: FastAPI (`>=0.115.12`), SQLAlchemy 2.0 Async (`psycopg[binary]`, `aiosqlite`), Alembic, Pydantic v2, PyJWT (`>=2.14.0`), Argon2 (`argon2-cffi`), Cryptography (Fernet), HTTPX, Redis (`>=5.0.0`), WebSockets.
  - Routers (`backend/app/api/v1/`): `auth.py`, `system.py`, `ai.py`, `strategies.py`, `trading.py`, `mt5_bridge.py`.
  - Engines: `strategies/` (`smc`, `ict`, `cisd`, `fvg`, `builder`, `backtest`, `modes`), `decision/` (`pipeline.py`, `dual_ai_engine.py`, `market_context.py`), `ai/` (`adapters`, `optimizer`, `prompts`, `providers`, `schemas`), `risk/engine.py`, `lot/calculator.py`, `trade_cycle/manager.py`, `mt5_bridge/` (`auth.py`, `reconciler.py`), `monitoring/` (`worker.py`, `ws_hub.py`).
- **`mt5-ea/`**: `DBS_TRADE.mq5` + 7 header modular (`Config.mqh`, `CryptoHMAC.mqh`, `HttpClient.mqh`, `StateStore.mqh`, `BrokerValidator.mqh`, `OrderExecutor.mqh`, `Reconciler.mqh`).
- **`web-app/`**: SPA React 19 + TypeScript + Vite 6 + Tailwind v4 + Lightweight Charts (`web-app/src/pages/*`, `web-app/src/api/client.ts`).
- **`android-app/`**: Hybrid Institutional Host (`MainActivity.kt`) yang menyajikan bundle Web PRO dari virtual HTTPS origin `https://appassets.dbs.local/` melalui `DbsWebAssetInterceptor` + `DbsNativeBridge` (JWT custody di Android Keystore `SecureTokenStore`, OkHttp allowlisted transport).
- **`infrastructure/`**: `Dockerfile.backend` (`python:3.12.8-slim`, non-root user `dbstrade`), `entrypoint.sh` (`alembic upgrade head` lalu `uvicorn`), `docker-compose.yml`, `Caddyfile`, script backup/restore PostgreSQL, dan hardening firewall Windows VPS.

---

## 3. Arsitektur End-to-End & State Machine

### 3.1 Alur Data Utama (MT5 EA -> Backend -> Client)
1. **Inisialisasi & Telemetry EA (`DBS_TRADE.mq5:360-424`):**
   - `OnInit()`: `SyncSymbolSpecs()` -> `POST /mt5/ea/symbol-specs`, `SendHeartbeat()` -> `POST /mt5/ea/heartbeat`, `SendReconcileSnapshot()` -> `POST /mt5/ea/reconcile-snapshot`, `SyncAllTimeframeCandles(60)` -> `POST /mt5/ea/market-data` (7 TF: `M1, M5, M15, M30, H1, H4, D1`, `shift=1` closed-only).
   - `OnTimer()` (1s tick): Heartbeat (10s, menerima balik config Auto-BE & Trailing Stop), Candle Sync saat `iTime(PERIOD_M5, 1)` berubah, Command Poll (3s via `POST /mt5/ea/commands/poll`), Reconcile (20s + recent closed deals), dan `ManageOpenPositionsProtection()`.
2. **Decision Pipeline (`mt5_bridge.py:482-629`):**
   - Saat closed candle baru masuk dan `mode_cfg.entry_timeframe` ada di `synced_tfs`, backend memilih 1 dari 4 jalur berdasarkan `ai_enabled` & `ai_operating_mode`:
     - `ai_enabled=False` -> `AI_PAUSED` (0 token).
     - `DUAL_AI` -> `run_dual_ai_pipeline()` (Stage 1 paralel blind `AI 1` + `AI 2`, short-circuit guard, Stage 2 adversarial critique, deterministic consensus `CONSENSUS_BUY`/`CONSENSUS_SELL`, lalu `ANALYSIS_ONLY` | `MANUAL_APPROVAL` | `AUTOMATIC` -> `dispatch_dual_ai_run_to_mt5()`).
     - `FULL_AI` / `HYBRID` -> `run_full_ai_decision_pipeline()` (dengan `require_scanner_prefilter=True` pada `HYBRID`).
     - `STANDARD` -> `run_decision_pipeline()` (SMC/ICT/CISD/FVG scanner lokal -> lock -> AI confirmation -> directional agreement -> Risk Engine -> `PLACE_PENDING_LIMIT`).
3. **Independent Risk Engine & Lot Calculator (`risk/engine.py`, `lot/calculator.py`):**
   - Mendukung 5 mode (`PROTECTED`, `BALANCED`, `AGGRESSIVE`, `CUSTOM`, `OFF`).
   - Mode `OFF` mematikan 13 kebijakan konfigurasi user, namun mempertahankan validasi teknis wajib (emergency stop, auto_trading, LIVE confirmation, EA online, reconciliation OK, lot confirmed, order type, zero exposure, market data freshness, SL/TP geometry, broker stops level, margin & volume step tanpa silent rounding pada Manual Lot).
4. **Trade Cycle State Machine (`trade_cycle/manager.py:18-61`):**
   - States: `IDLE` -> `CANDIDATE_DETECTED` -> `AI_PENDING` -> `APPROVED` -> `ORDER_PENDING` -> `POSITION_ACTIVE` -> `CLOSING` -> Terminal (`CLOSED` | `CANCELLED` | `EXPIRED` | `REJECTED`), plus fail-closed `ERROR_LOCKED`.
   - Enforced oleh partial unique index DB `uq_trade_cycles_active_account` (`is_active_lock=True`).
   - Invarian inti: Lock dari `ORDER_PENDING` / `POSITION_ACTIVE` / `CLOSING` / `ERROR_LOCKED` **tidak boleh dilepas** tanpa `broker_verified_closed=True`.
   - Perubahan `pending_next_mode` dan `pending_risk_mode` hanya diterapkan saat transisi ke terminal state (`manager.py:172-198`).
5. **Eksekusi EA, Event, & Rekonsiliasi:**
   - EA poll command -> validasi lokal (`BrokerValidator.mqh`) -> `ExecutePendingLimit` / `ExecuteMarketOrder` (opt-in `InpAllowMarketExecution`, default `false`) / `ModifyPendingOrder` / `CancelPendingOrdersForSymbol` / `CloseOpenPositionsForSymbol` -> `POST /mt5/ea/commands/{command_id}/ack`.
   - `OnTradeTransaction` mengirim event idempoten ke `POST /mt5/ea/events` (dedup persisten di tabel `ea_processed_events`).
   - `reconcile_mt5_snapshot` (`reconciler.py`) bersifat fail-closed: terminal disconnect, >1 item di broker, atau unmanaged order/position -> `ERROR_LOCKED`.
6. **Client & Realtime:**
   - Web & Android Hybrid menerima push event via WebSocket (`/api/v1/ws` dengan single-use ticket dari `POST /api/v1/auth/ws-ticket`, `DBS-SEC-014`).

### 3.2 Verifikasi Aturan Keselamatan Inti
| Aturan Keselamatan | Status Implementasi | Catatan Penting |
|---|---|---|
| Single Active Trade Cycle Lock | **Aktif** (DB partial unique index + guard di semua pipeline & reconciler) | Ada celah siklus tersangkut di `APPROVED` bila command dibatalkan di `ea_poll_commands` (lihat Temuan #3). |
| `BUY_LIMIT`/`SELL_LIMIT` Only (default) | **Aktif (default)**; Market Execution (`BUY_NOW`/`SELL_NOW`) adalah jalur terpisah opt-in (`market_execution_enabled=False`, `InpAllowMarketExecution=false`, wajib frasa LIVE). | Terdapat inkonsistensi flag `full_ai_mode_enabled` pada mode `DUAL_AI` (lihat Temuan #2). |
| AI Konfirmasi / Proposal Saja | **Aktif** — AI tidak punya akses MT5, lot selalu dari `LotSetting` + `lot/calculator.py`, Risk Engine otoritas akhir. | — |
| Fail-Closed `ERROR_LOCKED` | **Aktif** pada reconciler, ambiguous/failed ack, dan `resolve-error-lock` (wajib fresh reconciliation OK + 0 DB exposure). | — |

---

## 4. Skema Data, Kontrak API, & Mekanisme Auth

- **Auth User (Web & Android):** JWT Access Token (HS256, 15 menit) + Refresh Token (14 hari, rotasi di `sessions`), password hash Argon2. Di Android Hybrid, JWT disimpan eksklusif di `SecureTokenStore` (Android Keystore) dan tidak pernah diekspos ke JS (`DbsNativeBridge`, sentinel `__NATIVE_MANAGED_SESSION__`).
- **Auth MT5 EA (`mt5_bridge/auth.py`):** Header `X-DBS-Client-Id`, `X-DBS-Timestamp` (toleransi ±30s), `X-DBS-Nonce`, `X-DBS-Signature` (HMAC-SHA256 atas `METHOD\nPATH\nTIMESTAMP\nNONCE\nSHA256(BODY)`). Anti-replay nonce disimpan di Redis/memory (`nonce_guard`) + tabel persisten `ea_nonces` **setelah** verifikasi HMAC lulus.
- **Enkripsi Secret At-Rest:** Fernet (`SecretCipher`) dengan fail-closed validator di `staging`/`production` (`config.py:79-90`).
- **Tabel Inti DB (Migrasi `0001`–`0007`):** `users`, `sessions`, `devices`, `broker_accounts`, `mt5_connections`, `vps_heartbeats`, `account_snapshots`, `market_data`, `ai_providers`, `ai_credentials`, `ai_models`, `ai_active_configs`, `ai_analyses`, `ai_usage`, `strategies`, `strategy_versions`, `detected_setups`, `risk_settings`, `lot_settings`, `trade_cycles`, `risk_assessments`, `trade_commands`, `pending_orders`, `pending_order_evaluations`, `positions`, `deals`, `dual_ai_consensus_runs`, `ea_nonces`, `ea_processed_events`, `notifications`, `audit_logs`.

---

## 5. Peta Titik Rawan Prioritas (Handoff ke `dbs-debugger`)

Daftar temuan berbasis inspeksi kode yang **wajib diaudit, direproduksi dengan test, dan diprioritaskan** oleh `dbs-debugger`:

### P0 — Kritis (Crash, Risk Bypass, & Deadlock Operasional Live)
1. **Risk Engine Loss/Drawdown/Consecutive-Loss Limits Tidak Terisi di Jalur Otomatis (`mt5_bridge.py:546, 588, 615` & `ai.py:1500, 1580`)**
   - Pemanggilan `run_dual_ai_pipeline`, `run_full_ai_decision_pipeline`, `run_decision_pipeline`, dan `dispatch_dual_ai_run_to_mt5` tidak meneruskan nilai aktual `daily_loss_pct`, `weekly_loss_pct`, `drawdown_pct`, dan `consecutive_losses` dari tabel `deals`/`account_snapshots`, sehingga selalu memakai default `0.0` / `0`. Akibatnya batas proteksi loss harian/mingguan/DD/consecutive losses tidak pernah memblokir entry otomatis.
2. **Bug `NoneType` Crash di Dual-AI Dispatch Saat `symbol_specs_json` Kosong (`dual_ai_engine.py:591, 612`)**
   - `broker_spec = BrokerSymbolSpec.from_dict(account.symbol_specs_json)` bisa mengembalikan `None`, namun baris 612 langsung mengakses `broker_spec.point` sebelum Risk Engine mengevaluasi `BROKER_SYMBOL_SPEC_MISSING` -> potensi `AttributeError` (HTTP 500).
3. **Synchronous LLM Execution di Dalam HTTP Handler `POST /mt5/ea/market-data` vs EA 5s Timeout (`mt5_bridge.py:546-628` vs `Config.mqh:16`, `HttpClient.mqh:80-90`)**
   - `ea_market_data` menjalankan pipeline AI / Dual-AI (yang dapat memakan 15–90 detik) secara sinkron sebelum mengembalikan response HTTP ke EA, sedangkan `InpHttpTimeoutMs = 5000` (5 detik). Setiap trigger AI otomatis akan memicu timeout WebRequest di EA -> memicu exponential backoff (`m_next_allowed_call`) -> melumpuhkan `OnTimer()` (heartbeat, command polling, reconciler, dan Auto-BE/Trailing Stop!).
4. **Kontrak Konflik Dual-AI vs `ea_poll_commands` & `get_trading_status` (`mt5_bridge.py:784-814`, `dual_ai_engine.py:715`, `ai.py:1416`, `trading.py:1212-1217`)**
   - **Kasus A (Market Execution di Mode `DUAL_AI`):** `update_dual_ai_config` menyetel `acct.full_ai_mode_enabled = False` (`ai.py:1416`), tetapi `ea_poll_commands` (`mt5_bridge.py:804`) menolak `PLACE_MARKET_ORDER` jika `not ctx.account.full_ai_mode_enabled` -> semua market order dari `DUAL_AI` dibatalkan diam-diam! Hal serupa terjadi di `trading.py:1213`.
   - **Kasus B (Manual Approval saat `auto_trading_enabled=False`):** `dispatch_dual_ai_run_to_mt5` (`dual_ai_engine.py:715`) sengaja meloloskan `actor_type == "USER"` walau `auto_trading_enabled=False`, tetapi `ea_poll_commands` (`mt5_bridge.py:785, 803`) tetap membatalkan command tersebut!
   - **Kasus C (Cycle Stuck di `APPROVED`):** Ketika `ea_poll_commands` mengubah `cmd.status = "CANCELLED"` (baris 787, 808, 817), `TradeCycle` yang berstatus `APPROVED` tidak ikut ditransisikan ke `CANCELLED`, sehingga lock tetap menggantung hingga rekonsiliasi/expiry.

### P1 — Tinggi (Concurrency, State Integrity, & EA Parsing)
5. **Blocking Synchronous Redis Connection + `ping()` pada Setiap Request Async (`core/rate_limit.py:20-37`)**
   - `_get_sync_redis_client()` dipanggil di setiap `allow()`, `check_and_record()`, `issue()`, `consume()` tanpa connection pooling & tanpa `close()`. Di lingkungan tanpa Redis aktif, setiap request EA/Auth mem-block event loop FastAPI hingga `0.5s`.
6. **EA `OnTradeTransaction` `ORDER_DELETE` Tidak Memfilter `InpMagicNumber` (`DBS_TRADE.mq5:485-503`)**
   - Berbeda dengan `DEAL_ADD` (`magic != InpMagicNumber`), penghapusan order manual milik user pada simbol yang sama akan mengirim event `ORDER_CANCELLED`/`ORDER_EXPIRED` ke backend dan berpotensi mengganggu state `TradeCycle` aktif.
7. **EA Command Poller Hanya Mem-parsing 1 Objek JSON Pertama (`DBS_TRADE.mq5:271-275`)**
   - `StringFind(resp, "{")` .. `StringFind(resp, "}")` hanya mengeksekusi command pertama (berisiko jika emergency stop mengantrekan lebih dari 1 command) dan rentan rusak bila field string mengandung karakter `}`.
8. **Stale `now` Timestamp Pasca-LLM pada Dual-AI Automatic Dispatch (`dual_ai_engine.py:926, 1493`)**
   - `run_dual_ai_pipeline` meneruskan `now` (waktu *sebelum* panggilan AI Stage 1 & Stage 2) ke `dispatch_dual_ai_run_to_mt5`, bukan `datetime.now(UTC)` pasca-LLM, sehingga pengecekan expiry TTL sinyal tidak akurat saat latency LLM tinggi.

### P2 — Menengah (Kebijakan Belum Aktif, Idempotency, & Drift Metadata)
9. **Kebijakan `allow_overnight` & `max_holding_minutes` Hanya No-Op di Risk Engine (`risk/engine.py:442-443`)**
   - `_policy_enabled("allow_overnight")` dan `_policy_enabled("max_holding_minutes")` dipanggil tanpa logika evaluasi aktual.
10. **Non-Idempotent `create_idempotent_cancel_pending_command` (`trade_cycle/manager.py:380`)**
    - Menggunakan `uuid.uuid4().hex[:8]` di dalam `idempotency_key`, sehingga pemanggilan ulang membuat command duplikat.
11. **Bypass `trade_cycle_manager.transition()` di Reconciler (`mt5_bridge/reconciler.py:106-107`)**
    - Mengubah `active_cycle.state = CycleState.POSITION_ACTIVE.value` secara langsung tanpa audit log transisi saat `cur_state == APPROVED`.
12. **Dead Code di Background Worker (`monitoring/worker.py:91-203`)**
    - `check_pending_order_reanalyses_once()` langsung `return 0` di baris 93; sisa kode baris 94–203 unreachable dan memiliki variabel tak terdefinisi (`now`, `reanalyzed`).
13. **Metadata & Version Drift:** `backend/pyproject.toml` masih `2.0.3` (vs `config.py` `2.1.0`), `CHANGELOG.md` berhenti di `2.0.3`, dan `system_health` (`system.py:44`) men-hardcode `"market_order_enabled": False` meski fitur opt-in market execution sudah ada.

---

*Dokumen ini dibuat secara read-only sebagai baseline handoff langsung untuk `dbs-debugger`.*
