# DBS TRADE — System Study, Attack Surface & Critical Path Analysis (`main` @ `b66b40a8`)

- **Tanggal Analisis:** 2026-12-29
- **Mode Metodologi:** `FULL` — **Phase 1 (Reconnaissance & Threat Model)** & **Phase 2 (Critical Path Tracing)** *(Static Read-Only Review; tanpa perubahan kode produksi)*
- **Branch Aktif:** `main` (`.git/HEAD` → `ref: refs/heads/main`)
- **Commit HEAD Aktual:** `b66b40a8bd5f522fb6b6cb17af935b13639255ce` (Merge `origin/main` rilis tag `v2.2.0`)
- **Baseline Pembanding:** `fe339c5766ad787076c16029c9abc3e59ee44552` (`v2.1.0`, laporan [SYSTEM_STUDY_2026-12-29.md](SYSTEM_STUDY_2026-12-29.md))
- **Target Repository:** `G:\App\dbs-trade`

---

## 1. Versi Komponen Terbaru & Delta `fe339c57` → `b66b40a8` (`v2.2.0`)

### 1.1 Matriks Versi Komponen Aktual
| Komponen | Lokasi File | Versi `fe339c57` | Versi `b66b40a8` | Perubahan Utama |
|---|---|---|---|---|
| Backend App Config | `backend/app/core/config.py:24` | `2.1.0` | **`2.2.0`** | Fail-closed secret check menolak placeholder `.env.example` & duplikasi JWT/Fernet (`config.py:80-106`) |
| Backend Packaging | `backend/pyproject.toml:7` | `2.0.3` *(drift)* | **`2.2.0`** | Sinkron versi + floor aman: `starlette>=1.11.2`, `cryptography>=50.0.1`, `pyjwt>=2.15.1`, `python-multipart>=0.0.31` |
| **Native Rust Quant Core** *(BARU)* | `rust-core/dbs_core_rs/src/lib.rs:23`, `backend/app/rust_core/bridge.py:33` | *Tidak ada* | **C ABI v1** | Engine native `libdbs_core_rs.so` (ATR/EMA/RSI/ADX, SMC, Strategy, Backtest), fallback Pure-Python |
| Database / Alembic | `backend/migrations/versions/0008_v211_security_indexes_and_constraints.py:13` | `0007_v210_dual_ai_consensus` | **`0008_v211_security_indexes`** | 9 composite index baru untuk sessions, mt5_connections, snapshots, deals, audit, notifications, ai_analyses |
| MT5 Expert Advisor | `mt5-ea/Include/Config.mqh:21`, `mt5-ea/DBS_TRADE.mq5:14` | `2.0.4` | **`2.0.5`** | `IsDbsOpenedPosition()` (manual close sync), `OnTick()` Auto-BE/Trailing + `FREEZE_LEVEL`, filter `ORDER_DELETE` magic, `margin_per_1_lot`, `DONE_PARTIAL` |
| Web Dashboard PRO | `web-app/package.json:4` | `2.1.0` | **`2.2.0`** | Persistent device UUID, CSP `_headers`, About Update v2.2.0, proteksi validasi URL HTTPS |
| Android Hybrid APK | `android-app/app/build.gradle.kts:16-17` | `2.1.0` (`vCode 10`) | **`2.2.0` (`vCode 12`)** | Origin check sinkron, blokir `/auth/refresh` dari JS, redaksi token rekursif, batas `saveFile` 10 MB, `network_security_config.xml` tanpa cleartext |
| Infrastructure & CI | `infrastructure/docker/Dockerfile.backend`, `docker-compose.yml`, `entrypoint.sh` | 1-stage Python | **2-Stage Rust+Python** | `rust:1.88-slim-bookworm` → `python:3.12.8-slim-bookworm`, Redis `--requirepass` + `maxmemory 256mb`, `cap_drop: ALL`, `entrypoint.sh` `--proxy-headers`, CI workflow |

### 1.2 Verifikasi Status Temuan `fe339c57` pada Commit `b66b40a8`
| # | Temuan `fe339c57` | Status di `b66b40a8` | Bukti Kode Aktual |
|---|---|---|---|
| 1 | Risk Engine loss/DD/consecutive losses selalu `0.0` | **FIXED** | `backend/app/risk/metrics.py:50-130` (`compute_account_risk_metrics`), dipanggil di `dual_ai_engine.py:803-810` & `pipeline.py:217-224` |
| 2 | Crash `NoneType` saat `symbol_specs_json` kosong di Dual-AI | **FIXED** | `dual_ai_engine.py:698` memakai `broker_spec.point if broker_spec else 0.01` |
| 3 | LLM sinkron di HTTP `POST /mt5/ea/market-data` memicu EA 5s timeout | **FIXED** | `mt5_bridge.py:696-708` memindahkan eksekusi ke `asyncio.create_task(_run_ea_pipeline_for_account(...))` pada non-test |
| 4 | Konflik Dual-AI vs `ea_poll_commands` (market exec, manual approval, cycle stuck `APPROVED`) | **FIXED** | `mt5_bridge.py:968-1003` (`_block_command_safely`), `1040-1069` (dukungan `place_limit_usr:`/`place_market_usr:` & `DUAL_AI`) |
| 5 | Blocking Redis `ping()` per request tanpa pool | **PARTIALLY FIXED** | `core/rate_limit.py:43-82` kini singleton pooled + 30s backoff + Lua script; namun client masih synchronous (`redis.Redis`, bukan `redis.asyncio`) |
| 6 | EA `ORDER_DELETE` tidak memfilter `InpMagicNumber` | **FIXED** | `DBS_TRADE.mq5:554` kini memverifikasi `HistoryOrderGetInteger(trans.order, ORDER_MAGIC) == InpMagicNumber` |
| 7 | EA `PollAndProcessCommands` hanya mem-parsing 1 objek JSON pertama | **MASIH TERBUKA** | `DBS_TRADE.mq5:298-300` masih memakai `StringFind(resp, "{")` .. `StringFind(resp, "}")` |
| 8 | Stale `now` pasca-LLM di Dual-AI automatic dispatch | **FIXED** | `dual_ai_engine.py:1744` kini meneruskan `now_utc=post_llm_now` |
| 9 | `allow_overnight` & `max_holding_minutes` no-op di Risk Engine | **MASIH TERBUKA** | `risk/engine.py:443-444` masih hanya memanggil `_policy_enabled(...)` tanpa evaluasi aktual |
| 10 | Non-idempotent `create_idempotent_cancel_pending_command` | **MASIH TERBUKA** | `trade_cycle/manager.py:389` masih menyisipkan `uuid.uuid4().hex[:8]` di `idem_key` |
| 11 | Bypass `trade_cycle_manager.transition()` di Reconciler | **FIXED** | `reconciler.py:105-107` kini memanggil `trade_cycle_manager.transition()` |
| 12 | Dead code & `NameError` di `monitoring/worker.py` | **FIXED** | `monitoring/worker.py:90-102` bersih + tambah `prune_expired_ea_nonces_once()` |
| 13 | Metadata drift (`pyproject.toml`, `CHANGELOG.md`, `system_health`) | **PARTIALLY FIXED** | `pyproject.toml` & `CHANGELOG.md` sudah `2.2.0`; namun `system.py:56` masih hardcode `"market_order_enabled": False` |

---

## 2. Phase 1: Reconnaissance, Attack Surface & Threat Model

### 2.1 Data Flow End-to-End (Signal → Filled Order)
```
[MT5 Terminal (VPS Windows)]
  └─ DBS_TRADE.mq5 (HMAC-SHA256 + Timestamp ±30s + Nonce)
       ├─ POST /mt5/ea/symbol-specs ──► BrokerAccount.symbol_specs_json
       ├─ POST /mt5/ea/heartbeat (10s) ─► MT5Connection, VPSHeartbeat, AccountSnapshot ◄── returns Auto-BE/Trailing config
       ├─ POST /mt5/ea/market-data (closed shift=1) ─► MarketData ─► async task _run_ea_pipeline_for_account()
       │    ├─ STANDARD: Rust/Python SMC Scanner ─► TradeCycle Lock ─► AI Confirm ─► RiskEngine ─► TradeCommand (CREATED)
       │    ├─ FULL_AI / HYBRID: Market Context ─► AI Decision ─► RiskEngine ─► TradeCommand (CREATED)
       │    └─ DUAL_AI: AI 1 Proposal + AI 2 Blind & Critique ─► Consensus ─► (ANALYSIS_ONLY | MANUAL_APPROVAL | AUTOMATIC)
       │         └─ dispatch_dual_ai_run_to_mt5() ─► Drift/TTL Guard ─► TradeCycle Lock ─► RiskEngine ─► TradeCommand
       ├─ POST /mt5/ea/commands/poll (3s) ◄── TradeCommand (DISPATCHED) [re-checks Emergency Stop, Auto, Market Policy]
       │    └─ OrderExecutor.mqh (BrokerValidator + StateStore) ─► CTrade/OrderSend ─► POST /mt5/ea/commands/{id}/ack
       ├─ OnTradeTransaction ─► POST /mt5/ea/events (EAProcessedEvent dedup) ─► Position/Deal/TradeCycle transition
       └─ POST /mt5/ea/reconcile-snapshot (20s + on close) ─► reconcile_mt5_snapshot() [Fail-Closed ERROR_LOCKED]
            └─ WebSocketHub (/api/v1/ws) ──► Web Dashboard PRO & Android Hybrid APK (https://appassets.dbs.local/)
```

### 2.2 Inventaris Attack Surface
1. **HTTP REST API (`/api/v1`, 6 router di `backend/app/main.py:84-89`)**:
   - **Auth & Users (`auth.py`)**: `POST /auth/register`, `POST /auth/login`, `POST /auth/refresh`, `POST /auth/logout`, `POST /auth/ws-ticket`, `GET/PATCH /users/me`, `GET/POST /devices`, `DELETE /devices/{device_id}`.
   - **System (`system.py`)**: `GET /system/health` *(unauthenticated)*, `GET /audit-logs`, `GET/POST/DELETE /notifications*`.
   - **Trading & Risk (`trading.py`)**: `GET/POST /accounts`, `POST /accounts/{id}/activate-live`, `GET /dashboard`, `GET/PUT /risk/settings`, `GET /risk/modes`, `POST /risk/mode`, `GET /risk/effective`, `GET /risk/audit`, `GET/PUT /lot/settings`, `GET/PUT /trading/protection`, `GET /trading/status`, `POST /trading/start`, `POST /trading/stop`, `POST /trading/emergency-stop`, `GET /signals`, `GET /orders`, `GET /positions`, `GET /history`, `GET /trade-cycles`, `GET /reports/analytics`, `POST /reports/analytics/reset|restore`.
   - **Strategies (`strategies.py`)**: `GET/POST/PUT/DELETE /strategies*`, `POST /strategies/{id}/duplicate|enable|disable`, `GET/PUT /trading/modes`, `POST /backtest/run`.
   - **AI Center (`ai.py`)**: `GET /ai/providers`, `GET/POST/DELETE /ai/credentials*`, `POST /ai/test-connection`, `GET /ai/models`, `POST /ai/models/refresh`, `GET/PUT /ai/active-config`, `GET /ai/usage`, `GET/PUT /ai/full-mode/*`, `POST /ai/full-mode/analyze`, `DELETE /ai/full-mode/history`, `GET/PUT /ai/dual-mode/*`, `POST /ai/dual-mode/analyze`, `POST /ai/dual-mode/runs/{id}/approve|reject`, `DELETE /ai/dual-mode/history`.
   - **MT5 Bridge (`mt5_bridge.py`)**: User-facing (`GET /mt5/status`, `POST /mt5/connect`, `POST /mt5/disconnect`, `POST /trade-cycles/{id}/resolve-error-lock`) + **HMAC EA-facing** (`POST /mt5/ea/heartbeat`, `POST /mt5/ea/symbol-specs`, `POST /mt5/ea/market-data`, `GET /mt5/ea/commands`, `POST /mt5/ea/commands/poll`, `POST /mt5/ea/commands/{id}/ack`, `POST /mt5/ea/events`, `POST /mt5/ea/reconcile-snapshot`).
2. **WebSocket (`/api/v1/ws`, `system.py:198-302`)**: Validasi `Origin` (`4403`), menolak `?token=`, menerima `?ticket=` (single-use 30s) atau header `Authorization: Bearer`, sesi DB singkat sebelum accept, max 10 koneksi/user (`ws_hub.py:33`), max inbound frame `4096` bytes (`system.py:27`).
3. **Android Hybrid (`AndroidManifest.xml`, `MainActivity.kt`, `DbsNativeBridge.kt`)**:
   - Exported component: Hanya 1 launcher `MainActivity` (`allowBackup="false"`, `network_security_config.xml` `cleartextTrafficPermitted="false"`).
   - WebView: Virtual HTTPS origin `https://appassets.dbs.local/`, `allowFileAccess=false`, `allowContentAccess=false`, `MIXED_CONTENT_NEVER_ALLOW`, navigasi dikunci ke virtual host (`MainActivity.kt:116-127`).
   - `@JavascriptInterface` (`DbsNativeBridge.kt:254-331`): `isNativeAndroid`, `hasSession`, `clearTokens`, `getApiBaseUrl`, `setApiBaseUrl`, `saveFile`, `apiRequest`. Semua mutasi memeriksa origin; `/auth/refresh` diblokir dari JS; respon di-redaksi rekursif (`redactResponseTokens`).
4. **MT5 EA Inputs (`mt5-ea/Include/Config.mqh:8-19`)**: `InpBackendBaseUrl`, `InpClientId`, `InpClientSecret`, `InpSymbol`, `InpMagicNumber` (`260501`), `InpHeartbeatSec` (`10`), `InpCommandPollSec` (`3`), `InpReconcileSec` (`20`), `InpHttpTimeoutMs` (`5000`), `InpMaxRetryBackoffSec` (`60`), `InpVpsHostname`, `InpAllowMarketExecution` (`false`).
5. **Rust FFI Surface (`rust-core/dbs_core_rs/src/lib.rs`)**: 11 `extern "C"` entrypoint dibungkus `catch_unwind`, `MAX_CANDLES = 200_000`, `try_reserve_exact`, validasi `is_finite()`, staging privat `0o700` di `bridge.py:343-352`.
6. **Background Workers & Infra**: `backend/app/monitoring/worker.py` (interval 15s: stale heartbeat + prune `ea_nonces` tiap 20 siklus), `infrastructure/docker/docker-compose.yml` (Postgres 16.6, Redis 7.4.2 `--requirepass`, Backend `127.0.0.1:8000`, Worker), `infrastructure/ci/github-actions-ci.yml`.

### 2.3 Aset, Aktor, & Trust Boundaries
- **Aset Kritis:** Dana akun MT5 (terutama `LIVE`), BYOK AI API keys (`ai_credentials.encrypted_api_key`), EA HMAC secrets (`mt5_connections.ea_secret_encrypted`), JWT/Refresh tokens & `DBS_JWT_SECRET_KEY`/`DBS_SECRET_ENCRYPTION_KEY`, integritas TradeCycle Lock.
- **Trust Boundaries:**
  1. Client Browser / Android WebView ↔ Backend API (JWT/Refresh + Origin/CORS + Android Native Bridge).
  2. Backend ↔ MT5 EA Windows VPS (HMAC-SHA256 + Timestamp + Persistent Nonce over HTTPS).
  3. Backend ↔ External AI Providers (BYOK API keys + SSRF DNS/IP validation di `core/url_safety.py`).
  4. Python Process ↔ Rust FFI Shared Library (`ctypes` C ABI v1).
  5. **Catatan Migrasi VPS Ubuntu:** Backend **tidak** mengimpor paket Windows `MetaTrader5`; seluruh interaksi terminal dilakukan oleh EA MQL5 di VPS Windows melalui HTTPS Bridge, sehingga backend 100% kompatibel Linux/Ubuntu VPS.

---

## 3. Phase 2: Penelusuran 5 Critical Paths End-to-End

| Critical Path | Alur & Kontrol Inti | Server-Side? | Fails Closed? | Survives Restart? | Holds Under Concurrency? | Catatan / Celah |
|---|---|---|---|---|---|---|
| **1. Login → Authorized API Call** | `POST /auth/login` (Argon2id via `asyncio.to_thread`, dummy hash anti-timing `auth/service.py:165`, rate limit IP + email) → `SessionRecord` + JWT 15m + Refresh 14d → `get_auth_context` verifikasi DB session (`revoked_at`, `expires_at`, `is_active`) → `get_owned_account` (IDOR guard) → Refresh rotation CAS atomik + reuse detection (`auth/service.py:354-367`). | **Ya** | **Ya** | **Ya** (DB `sessions`; rate limit fallback in-memory jika Redis down) | **Ya** (CAS `UPDATE ... WHERE revoked_at IS NULL`) | `enforce_auth_rate_limit` (`dependencies.py:116`) bergantung pada `DBS_FORWARDED_ALLOW_IPS` (`entrypoint.sh:8`, default `127.0.0.1`); jika reverse proxy beda IP, semua user berbagi 1 bucket IP (20 req/m). |
| **2. AI/Dual-AI → Risk Approval → Order → Confirmation → Reconciliation** | Closed candle → async task `_run_ea_pipeline_for_account` → `ai_analysis_lock` → Dual-AI/Full-AI/Standard → `dispatch_dual_ai_run_to_mt5` (TTL + Drift guard) → `acquire_lock` (partial unique index `uq_trade_cycles_active_account`) → `compute_account_risk_metrics` + `is_ea_online_and_fresh` + `risk_engine.evaluate()` → `TradeCommand` idempoten → `ea_poll_commands` re-check → EA `BrokerValidator` + `StateStore` → `ea_ack_command` (ambiguous retcode → `ERROR_LOCKED`) → `ea_events` (`EAProcessedEvent`) → `reconcile_mt5_snapshot`. | **Ya** | **Ya** (AI error/disagree/timeout → NO_TRADE; ambiguous ack/expiry → `ERROR_LOCKED`) | **Ya** (DB lock, `ea_nonces`, `ea_processed_events`, EA `DBS_TRADE_state.dat`) | **Sebagian** (DB lock & CAS approve kuat; `InFlightAnalysisLock.release` Redis non-atomik GET+DEL di `rate_limit.py:293-294`; background task memakai ORM `acct` lama jika Emergency Stop dipicu di tengah LLM call, namun tertangkap ulang di `ea_poll_commands:1044`) | `allow_overnight` & `max_holding_minutes` no-op (`risk/engine.py:443-444`); EA `PollAndProcessCommands` hanya parse 1 objek JSON (`DBS_TRADE.mq5:298`); `OrderExecutor.mqh:98` fallback ke `ORDER_TIME_GTC` jika `INVALID_EXPIRATION`. |
| **3. Kill Switch / Emergency Stop** | `POST /trading/emergency-stop` (`trading.py:1322-1455`) → set `auto_trading_enabled=False`, `emergency_stop_active=True` → batalkan semua `TradeCommand` in-flight (`PLACE_PENDING_LIMIT`, `PLACE_MARKET_ORDER`, `MODIFY_PENDING`) → jika ada yg `DISPATCHED` → `fail_closed_error_lock` → opsional antrekan `CANCEL_PENDING` dan/atau `CLOSE_POSITION` → EA poll (≤3s) & eksekusi. | **Ya** | **Ya** (fail-closed `ERROR_LOCKED` bila command sudah `DISPATCHED`) | **Ya** (persisten di `broker_accounts.emergency_stop_active`) | **Sebagian** (race dengan background LLM task tertahan di `ea_poll_commands`; jika user mengantrekan `CANCEL_PENDING` + `CLOSE_POSITION` bersamaan, EA butuh 2 siklus poll karena parser 1 objek) | Jika command in-flight berstatus `CREATED` dibatalkan oleh Emergency Stop, `TradeCycle` tetap di `APPROVED` sampai reconciler 20s berikutnya menandai `EXPIRED` (`reconciler.py:281`). |
| **4. Secret Lifecycle** | `DBS_JWT_SECRET_KEY` & `DBS_SECRET_ENCRYPTION_KEY` (env, divalidasi fail-closed di `staging`/`production`, `config.py:80-106`). BYOK API keys & EA HMAC secrets dienkripsi Fernet (`SecretCipher`), hanya tampil masked/once. Android menyimpan JWT eksklusif di Keystore `SecureTokenStore` (fallback memory-only, tak pernah plaintext disk) + redaksi rekursif di `DbsNativeBridge`. Web SPA menyimpan JWT di `sessionStorage` (`web-app/src/api/client.ts:193-194`). | **Ya** (kecuali Web SPA `sessionStorage`) | **Ya** (`config.py` menolak startup prod dengan default/placeholder; `SecureTokenStore` tidak fallback ke plaintext) | **Ya** | **Ya** | Web SPA masih menyimpan `access_token` & `refresh_token` di `sessionStorage` (rentan jika ada XSS — mitigasi utama CSP ketat di `public/_headers`). Tidak ada mekanisme rotasi kunci Fernet (multi-Fernet) bila `DBS_SECRET_ENCRYPTION_KEY` perlu diganti. |
| **5. Admin / Privileged Actions** | Tidak ada endpoint khusus role `ADMIN` (seluruh user terdaftar sebagai `role="USER"`, `auth/service.py:75`; tidak ada panel admin). Aksi berisiko tinggi (user-scoped): `POST /accounts/{id}/activate-live` (wajib frasa `ENABLE LIVE DBS TRADE`), `POST /risk/mode` `OFF` (wajib `acknowledge_off=True`), `POST /trade-cycles/{id}/resolve-error-lock` (wajib EA online + fresh reconcile pasca `error_locked_at` + 0 exposure), `POST /mt5/connect` (rotasi HMAC secret). | **Ya** | **Ya** | **Ya** | **Ya** | Akun `LIVE` tanpa verifikasi `ACCOUNT_TRADE_MODE` dari EA (EA tidak mengirim `ACCOUNT_TRADE_MODE` pada heartbeat/specs — potensi mismatch label `DEMO` di backend vs terminal `LIVE` di MT5!). |

---

## 4. Component Coverage Matrix

| Komponen | Path Utama | Status Coverage | Catatan Audit |
|---|---|---|---|
| Backend Entrypoint, Config, Security, Rate Limit | `backend/app/main.py`, `core/config.py`, `core/security.py`, `core/rate_limit.py`, `core/url_safety.py` | **REVIEWED** | Diperiksa penuh; catatan: Redis client synchronous & `InFlightAnalysisLock.release` non-atomik |
| Auth & Session Management | `backend/app/api/v1/auth.py`, `auth/dependencies.py`, `auth/service.py` | **REVIEWED** | Diperiksa penuh; Argon2id off-loop, atomic refresh CAS, reuse detection, WebSocket disconnect on logout |
| Trading, Risk Engine, Metrics & Trade Cycle | `backend/app/api/v1/trading.py`, `risk/engine.py`, `risk/metrics.py`, `trade_cycle/manager.py` | **REVIEWED** | Diperiksa penuh; `allow_overnight`/`max_holding_minutes` masih no-op, cancel idem_key non-idempoten |
| MT5 Bridge & Reconciler | `backend/app/api/v1/mt5_bridge.py`, `mt5_bridge/auth.py`, `mt5_bridge/reconciler.py` | **REVIEWED** | Diperiksa penuh; async LLM dispatch, fail-closed `ERROR_LOCKED`, `resolve-error-lock` hardened |
| AI Center, Dual-AI & Adapters | `backend/app/api/v1/ai.py`, `decision/dual_ai_engine.py`, `decision/pipeline.py`, `ai/adapters/providers.py` | **PARTIAL** | Jalur utama & dispatch ditelusuri; prompt templates, budget guard detail, & optimizer cache perlu audit mendalam di `dbs-debugger` |
| Strategies & Backtest | `backend/app/api/v1/strategies.py`, `strategies/*` | **PARTIAL** | Router & N+1 fix diperiksa; detail logika indikator/SMC Python vs Rust parity perlu uji dinamis |
| **Native Rust Quant Core** | `rust-core/dbs_core_rs/src/lib.rs`, `backend/app/rust_core/bridge.py` | **PARTIAL** | FFI boundary (`lib.rs` 1-300 & `bridge.py` 1-800) diperiksa; modul `backtest.rs`, `strategy.rs`, `smc.rs`, `indicators.rs` perlu audit di `dbs-debugger` |
| Background Worker & WebSocket | `backend/app/monitoring/worker.py`, `monitoring/ws_hub.py`, `api/v1/system.py` | **REVIEWED** | Diperiksa penuh; catatan: `system_health` hardcode `market_order_enabled: False` |
| Database & Migrations | `backend/app/database/session.py`, `migrations/versions/0008_*.py` | **REVIEWED** | Pool limits, SQLite WAL, & 9 composite index terverifikasi |
| MT5 Expert Advisor (MQL5) | `mt5-ea/DBS_TRADE.mq5`, `Include/Config.mqh`, `HttpClient.mqh`, `OrderExecutor.mqh`, `Reconciler.mqh` | **REVIEWED** | `BrokerValidator.mqh`, `CryptoHMAC.mqh`, `StateStore.mqh` berstatus **PARTIAL** (perlu inspeksi detail di `dbs-debugger`) |
| Android Hybrid APK | `android-app/app/build.gradle.kts`, `AndroidManifest.xml`, `MainActivity.kt`, `DbsNativeBridge.kt`, `SecureTokenStore.kt`, `network_security_config.xml` | **REVIEWED** | Hardening v2.2.0 terverifikasi penuh pada kode aktual |
| Web Dashboard PRO | `web-app/package.json`, `src/api/client.ts`, `public/_headers` | **PARTIAL** | Transport & CSP diperiksa; halaman React (`src/pages/*`) belum diaudit satu per satu |
| Infrastructure & CI/CD | `infrastructure/docker/*`, `infrastructure/ci/github-actions-ci.yml` | **PARTIAL** | Dockerfile, Compose, Entrypoint, CI diperiksa; script backup/restore & Caddyfile belum dibaca penuh |
| Automated Tests / Dynamic Execution | `backend/tests/*`, `cargo test`, `npm audit` | **BLOCKED** | Sandbox shell tidak dapat mengakses `G:\App\dbs-trade` (read-only static review) |

---

## 5. Peta Titik Rawan Prioritas (Handoff ke `dbs-debugger`)

Daftar area kritis yang masih tersisa atau baru muncul di commit `b66b40a8` (`v2.2.0`) untuk diaudit mendalam, direproduksi, dan diprioritaskan oleh `dbs-debugger`:

### Prioritas Tinggi (P1 — Trading Safety, Concurrency & Execution Reliability)
1. **EA Command Poller Hanya Mem-parsing 1 Objek JSON (`mt5-ea/DBS_TRADE.mq5:298-300`)**:
   - Masih menggunakan `StringFind(resp, "{")` .. `StringFind(resp, "}")`. Jika Emergency Stop mengantrekan `CANCEL_PENDING` + `CLOSE_POSITION` bersamaan, command ke-2 tertunda ke poll berikutnya; jika field string (`comment`/`symbol`) memuat `}`, parsing rusak.
2. **Tidak Ada Verifikasi `ACCOUNT_TRADE_MODE` MT5 vs `BrokerAccount.environment` (`DEMO` vs `LIVE`)**:
   - `SendHeartbeat()` (`DBS_TRADE.mq5:232-262`) dan `SyncSymbolSpecs()` (`DBS_TRADE.mq5:192-227`) tidak melaporkan `AccountInfoInteger(ACCOUNT_TRADE_MODE)` (`DEMO`/`CONTEST`/`REAL`). Akun backend yang berstatus `DEMO` bisa terhubung ke terminal MT5 `REAL` tanpa penolakan fail-closed (menyentuh **INV-12**).
3. **Emergency Stop Membatalkan Command `CREATED` Tanpa Transisi `TradeCycle` dari `APPROVED` (`backend/app/api/v1/trading.py:1342-1363`)**:
   - Jika command belum `DISPATCHED`, `TradeCycle` tertinggal di `APPROVED` sampai reconciler 20s berikutnya menandai `EXPIRED`. Perlu dipastikan tidak ada race antara Emergency Stop dan background task `_run_ea_pipeline_for_account` yang memegang ORM `acct` stale (refresh `acct` sebelum `acquire_lock` & `risk_engine.evaluate`).
4. **Synchronous Redis Client di Async Event Loop & Non-Atomic Lock Release (`backend/app/core/rate_limit.py:65-73, 293-294`)**:
   - `redis.Redis` sinkron masih mem-block event loop hingga `0.5s` saat probe koneksi/timeout; `InFlightAnalysisLock.release` memakai pola `GET` lalu `DELETE` (seharusnya Lua atomic compare-and-delete agar tidak menghapus lock milik worker lain jika TTL habis).
5. **EA `OrderExecutor.mqh:98-107` Fallback ke `ORDER_TIME_GTC` & `BrokerValidator.mqh` / `StateStore.mqh`**:
   - Jika broker menolak `ORDER_TIME_SPECIFIED`, order dikirim sebagai `ORDER_TIME_GTC` tanpa expiry otomatis di broker. Audit juga `BrokerValidator.mqh` (netting vs hedging `ACCOUNT_MARGIN_MODE`, symbol suffix) dan `StateStore.mqh` (ketahanan restart & ukuran file).

### Prioritas Menengah (P2 — Kebijakan, FFI, Idempotency & Supply Chain)
6. **Kebijakan `allow_overnight` & `max_holding_minutes` Masih No-Op (`backend/app/risk/engine.py:443-444`)**:
   - Pengguna dapat mengonfigurasi parameter ini di UI/API, tetapi Risk Engine maupun EA tidak mengeksekusi penolakan/penutupan berdasarkan kedua kebijakan tersebut.
7. **Non-Idempotent `create_idempotent_cancel_pending_command` (`backend/app/trade_cycle/manager.py:389`)**:
   - Masih menyisipkan `uuid.uuid4().hex[:8]` di `idempotency_key`, sehingga retry dapat menggandakan command `CANCEL_PENDING`.
8. **Audit Mendalam Rust Core & Parity (`rust-core/dbs_core_rs/src/{backtest,strategy,smc,indicators}.rs`)**:
   - Verifikasi tidak ada integer overflow, NaN propagation, atau divergensi sinyal/backtest antara Rust Core vs Pure-Python, serta cek pemakaian `DBS_RUST_CORE_LIB` env var di `bridge.py:321` (pastikan tidak dapat dipengaruhi input tak tepercaya).
9. **Rate Limit IP Reverse Proxy & `system_health` Drift (`auth/dependencies.py:116`, `entrypoint.sh:8`, `system.py:56`)**:
   - `DBS_FORWARDED_ALLOW_IPS` default `127.0.0.1` perlu diverifikasi untuk deploy Railway/Docker (jika proxy tidak di `127.0.0.1`, `request.client.host` akan sama untuk semua user). `GET /api/v1/system/health` masih hardcode `"market_order_enabled": False`.
10. **CI/CD Action Pinning & Web SPA Token Storage (`infrastructure/ci/github-actions-ci.yml:20-68`, `web-app/src/api/client.ts:193-194`)**:
    - GitHub Actions memakai mutable tags (`@v4`, `@v5`, `@stable`), bukan commit SHA, dan file berada di `infrastructure/ci/` (bukan `.github/workflows/`). Verifikasi juga seluruh halaman `web-app/src/pages/*` terhadap potensi XSS karena token Web SPA tersimpan di `sessionStorage`.

---
*Laporan ini disusun secara read-only berbasis inspeksi langsung kode sumber pada commit `b66b40a8bd5f522fb6b6cb17af935b13639255ce` sebagai handoff langsung untuk `dbs-debugger`.*
