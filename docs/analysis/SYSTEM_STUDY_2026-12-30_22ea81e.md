# DBS TRADE — System Study, Delta & Critical Path Analysis (`main` @ `22ea81e6`)

- **Tanggal Analisis:** 2026-12-30
- **Mode Metodologi:** `FULL` + `DIFF` — **Phase 1 (Reconnaissance & Threat Model)** & **Phase 2 (Critical Path Tracing)** *(Static Read-Only Review; tanpa perubahan kode produksi)*
- **Branch Aktif:** `main` (`.git/HEAD` → `ref: refs/heads/main`)
- **Commit HEAD Aktual:** `22ea81e610ef5fe85ce338f6cce263c32547eb67` (Fast-forward `origin/main`, rilis aplikasi `v2.2.2`)
- **Baseline Pembanding:** `b66b40a8bd5f522fb6b6cb17af935b13639255ce` (`v2.2.0`, laporan [SYSTEM_STUDY_2026-12-29_b66b40a.md](SYSTEM_STUDY_2026-12-29_b66b40a.md))
- **Target Repository:** `G:\App\dbs-trade`

---

## 1. Delta `b66b40a8` (`v2.2.0`) → `22ea81e6` (`v2.2.2`)

### 1.1 Matriks Versi Komponen Aktual
| Komponen | Lokasi File | Versi `b66b40a8` | Versi `22ea81e6` | Perubahan Utama |
|---|---|---|---|---|
| Backend App Config | `backend/app/core/config.py:24` | `2.2.0` | **`2.2.2`** | Bump versi runtime; fail-closed secret guard (`config.py:80-106`) tetap utuh |
| Backend Packaging | `backend/pyproject.toml:7` | `2.2.0` | **`2.2.2`** | Bump versi; floor dependensi aman (`starlette>=1.11.2`, `cryptography>=50.0.1`, `pyjwt>=2.15.1`, `python-multipart>=0.0.31`) tetap |
| Native Rust Quant Core | `rust-core/dbs_core_rs/Cargo.toml:3` | `0.1.0` (C ABI v1) | **`0.1.0` (C ABI v1)** | Tidak berubah |
| Database / Alembic | `backend/migrations/versions/0008_v211_security_indexes_and_constraints.py:13` | `0008_v211_security_indexes` | **`0008_v211_security_indexes`** | Tidak ada migrasi baru (`daily_token_limit` sudah ada di skema `ai_active_configs`) |
| MT5 Expert Advisor | `mt5-ea/Include/Config.mqh:21` | `2.0.5` | **`2.0.5`** | Tidak berubah; `BrokerValidator.mqh`, `CryptoHMAC.mqh`, `StateStore.mqh` kini telah diaudit penuh |
| Web Dashboard PRO | `web-app/package.json:4,25` | `2.2.0` | **`2.2.2`** | Upgrade `vite` ke `^6.4.6`; fitur konversi kurs AI USD→IDR, kontrol `daily_token_limit`, refactoring modular halaman |
| Android Hybrid APK | `android-app/app/build.gradle.kts:16-17` | `2.2.0` (`vCode 12`) | **`2.2.2` (`vCode 14`)** | Bump versi + sinkronisasi aset WebView v2.2.2; `MainActivity.kt` & `DbsNativeBridge.kt` hardening tetap utuh |
| Infrastructure & CI | `infrastructure/docker/*`, `infrastructure/ci/github-actions-ci.yml` | 2-Stage Rust+Python | **Tetap** | Tidak ada perubahan Dockerfile, `entrypoint.sh`, atau CI workflow |
| Dokumentasi Changelog | `CHANGELOG.md:5` | `2.2.0` | **`2.2.0`** *(drift)* | Belum diperbarui untuk mencatat rilis `v2.2.1` / `v2.2.2` |

### 1.2 Fitur & Perubahan Baru pada `22ea81e6`
1. **AI Cost Live USD → IDR FX Service (Baru — Egress Surface Baru)**:
   - Backend: `backend/app/ai/fx_rate.py:1-96` (`get_usd_to_idr_rate`) mengambil kurs harian dari 2 endpoint publik pihak ketiga (`https://open.er-api.com/v6/latest/USD` dan `https://api.frankfurter.app/latest?from=USD&to=IDR`) via `httpx.AsyncClient(timeout=4.0, follow_redirects=False)`, dengan cache in-memory 6 jam, `asyncio.Lock()`, validasi batas wajar `10000..30000`, serta fallback `16300.0` (dan bypass di `DBS_ENV=test`).
   - API: `GET /api/v1/ai/cost` (`backend/app/api/v1/ai.py:548-590`) kini mengembalikan field IDR (`usd_to_idr_rate`, `usd_to_idr_source`, `daily_estimated_cost_idr`, `monthly_estimated_cost_idr`, `monthly_budget_idr`, `remaining_budget_idr`).
   - Frontend: `web-app/src/utils/aiCurrency.ts:1-98` (preferensi `AUTO`/`MANUAL` di `localStorage`), panel pengaturan kurs di `web-app/src/pages/SettingsPage.tsx:303-355`, integrasi di `web-app/src/App.tsx:51,160,375` & `web-app/src/pages/AiCenterPage.tsx:34`.
2. **Eksposur & Kontrol `daily_token_limit` & `daily_request_limit` (`ge=0`)**:
   - `backend/app/ai/schemas.py:176-177`: `daily_request_limit` (`ge=0, le=100_000`) dan `daily_token_limit` (`ge=0, le=50_000_000`, nullable di request; default `200000` di `ai.py:479-480`).
   - `backend/app/ai/optimizer/service.py:238-241`: Nilai `0` menonaktifkan batas harian terkait, namun `monthly_budget_usd` (`ge=0.1`) tetap bertindak sebagai hard-stop bulanan bila `hard_stop_on_budget=True`.
3. **Refactoring Modular Web Dashboard PRO**:
   - `web-app/src/pages/ReportsNotificationsSettingsPages.tsx` diubah menjadi barrel export (`SettingsPage.tsx`, `ReportsPage.tsx`, `NotificationsPage.tsx`); panel Dual-AI dipisah ke `web-app/src/components/ai/DualAiControlPanel.tsx` & `DualAiComparisonTab.tsx`.
   - `web-app/src/api/client.ts:362` mengirim `app_version: '2.2.2'` saat login.

### 1.3 Status 10 Titik Rawan `b66b40a8` pada Commit `22ea81e6`
Seluruh 10 titik rawan prioritas dari studi `b66b40a8` diverifikasi langsung di kode aktual dan **seluruhnya masih terbuka**:

| # | Area Rawan (`b66b40a8`) | Status di `22ea81e6` | Bukti Kode Aktual |
|---|---|---|---|
| 1 | EA Command Poller hanya mem-parsing 1 objek JSON pertama | **MASIH TERBUKA** | `mt5-ea/DBS_TRADE.mq5:298-300` (`StringFind(resp, "{")` .. `StringFind(resp, "}")`) |
| 2 | Tidak ada verifikasi `ACCOUNT_TRADE_MODE` MT5 vs `BrokerAccount.environment` | **MASIH TERBUKA** | `mt5-ea/DBS_TRADE.mq5:232-262` tidak mengirim `ACCOUNT_TRADE_MODE` |
| 3 | Emergency Stop membatalkan command `CREATED` tanpa transisi `TradeCycle` dari `APPROVED` | **MASIH TERBUKA** | `backend/app/api/v1/trading.py:1342-1363` hanya fail-closed jika `cancelled_dispatched` |
| 4 | Synchronous Redis client di async loop & non-atomic `InFlightAnalysisLock.release` | **MASIH TERBUKA** | `backend/app/core/rate_limit.py:65-73, 293-294` (`redis.Redis` sinkron; `get` + `delete` non-Lua) |
| 5 | EA `OrderExecutor.mqh` fallback `ORDER_TIME_GTC` & cek netting/hedging | **MASIH TERBUKA** | `mt5-ea/Include/OrderExecutor.mqh:98-107`; `BrokerValidator.mqh` belum cek `ACCOUNT_MARGIN_MODE` |
| 6 | Kebijakan `allow_overnight` & `max_holding_minutes` no-op di Risk Engine | **MASIH TERBUKA** | `backend/app/risk/engine.py:443-444` masih hanya memanggil `_policy_enabled(...)` |
| 7 | Non-idempotent `create_idempotent_cancel_pending_command` | **MASIH TERBUKA** | `backend/app/trade_cycle/manager.py:389` masih menyisipkan `uuid.uuid4().hex[:8]` |
| 8 | Audit mendalam Rust Core parity & `DBS_RUST_CORE_LIB` | **MASIH TERBUKA** | Modul `backtest.rs`/`strategy.rs`/`smc.rs`/`indicators.rs` belum diaudit dinamis |
| 9 | Rate limit IP reverse proxy (`DBS_FORWARDED_ALLOW_IPS`) & `system_health` drift | **MASIH TERBUKA** | `infrastructure/docker/entrypoint.sh:8` (`127.0.0.1`); `backend/app/api/v1/system.py:56` (`market_order_enabled: False`) |
| 10 | CI/CD action pinning mutable tags (`@v4`/`@v5`) & Web SPA `sessionStorage` token | **MASIH TERBUKA** | `infrastructure/ci/github-actions-ci.yml:20-68`; `web-app/src/api/client.ts:193-194` |

---

## 2. Evaluasi Ulang 5 Critical Paths (`22ea81e6`)

| Critical Path | Alur & Kontrol Inti | Server-Side? | Fails Closed? | Survives Restart? | Holds Under Concurrency? | Catatan / Celah Aktual |
|---|---|---|---|---|---|---|
| **1. Login → Authorized API Call** | `POST /auth/login` (Argon2id off-loop, dummy hash anti-timing, rate limit IP+email) → `SessionRecord` + JWT 15m + Refresh 14d → `get_auth_context` cek DB session → `get_owned_account` (IDOR guard) → Refresh rotation CAS atomik + reuse detection. | **Ya** | **Ya** | **Ya** (DB `sessions`; rate limit fallback in-memory jika Redis down) | **Ya** (CAS `UPDATE ... WHERE revoked_at IS NULL`) | `DBS_FORWARDED_ALLOW_IPS` default `127.0.0.1` (`entrypoint.sh:8`) berisiko menyatukan bucket IP rate-limit jika reverse proxy beda IP. |
| **2. AI/Dual-AI → Risk Approval → Order → Confirmation → Reconciliation** | Closed candle → async task `_run_ea_pipeline_for_account` → `ai_analysis_lock` → `AITokenOptimizerService.check_budget_limits` (`daily_request_limit`, `daily_token_limit`, `monthly_budget_usd`) → Dual-AI/Full-AI/Standard → `dispatch_dual_ai_run_to_mt5` (TTL + Drift guard) → `acquire_lock` (`uq_trade_cycles_active_account`) → `compute_account_risk_metrics` + `risk_engine.evaluate()` → `TradeCommand` idempoten → `ea_poll_commands` re-check → EA `BrokerValidator` + `StateStore` → `ea_ack_command` → `ea_events` → `reconcile_mt5_snapshot`. | **Ya** | **Ya** (AI error/disagree/timeout/budget → WAIT/NO_TRADE; ambiguous ack/expiry → `ERROR_LOCKED`) | **Ya** (DB lock, `ea_nonces`, `ea_processed_events`, EA `DBS_TRADE_state.dat`) | **Sebagian** (DB lock & CAS approve kuat; `InFlightAnalysisLock.release` Redis non-atomik GET+DEL di `rate_limit.py:293-294`; `StateStore.mqh:17` menulis ulang file secara non-atomik langsung ke `DBS_TRADE_state.dat` tanpa temp+rename) | `allow_overnight` & `max_holding_minutes` no-op (`risk/engine.py:443-444`); EA hanya parse 1 objek JSON (`DBS_TRADE.mq5:298`); `OrderExecutor.mqh:98` fallback `ORDER_TIME_GTC`; `BrokerValidator.mqh` tidak memverifikasi `ACCOUNT_MARGIN_MODE` (netting vs hedging). |
| **3. Kill Switch / Emergency Stop** | `POST /trading/emergency-stop` (`trading.py:1322-1455`) → `auto_trading_enabled=False`, `emergency_stop_active=True` → batalkan in-flight `PLACE_PENDING_LIMIT`/`PLACE_MARKET_ORDER`/`MODIFY_PENDING` → jika ada yg `DISPATCHED` → `fail_closed_error_lock` → opsional antrekan `CANCEL_PENDING` dan/atau `CLOSE_POSITION` → EA poll (≤3s). | **Ya** | **Ya** (fail-closed `ERROR_LOCKED` bila `DISPATCHED`) | **Ya** (`broker_accounts.emergency_stop_active`) | **Sebagian** (jika `CANCEL_PENDING` + `CLOSE_POSITION` diantrekan bersamaan, EA butuh 2 siklus poll karena parser 1 objek) | Command `CREATED` yang dibatalkan oleh Emergency Stop meninggalkan `TradeCycle` di `APPROVED` sampai reconciler 20s berikutnya (`trading.py:1342-1363`). |
| **4. Secret Lifecycle** | `DBS_JWT_SECRET_KEY` & `DBS_SECRET_ENCRYPTION_KEY` divalidasi fail-closed di `staging`/`production` (`config.py:80-106`). BYOK AI keys & EA HMAC secrets dienkripsi Fernet (`SecretCipher`). Android menyimpan JWT eksklusif di Keystore (`SecureTokenStore`) + redaksi rekursif (`DbsNativeBridge.kt:216-252`). Web SPA menyimpan JWT di `sessionStorage` (`client.ts:193-194`). | **Ya** (kecuali Web SPA `sessionStorage`) | **Ya** | **Ya** | **Ya** | Web SPA `sessionStorage` tetap bergantung pada CSP ketat & nihil XSS. Belum ada dukungan multi-Fernet untuk rotasi `DBS_SECRET_ENCRYPTION_KEY`. |
| **5. Admin / Privileged Actions** | Tidak ada role `ADMIN` terpisah (seluruh user `role="USER"`). Aksi berisiko tinggi (user-scoped): `POST /accounts/{id}/activate-live` (frasa `ENABLE LIVE DBS TRADE`), `POST /risk/mode` `OFF` (`acknowledge_off=True`), `POST /trade-cycles/{id}/resolve-error-lock` (EA online + fresh reconcile pasca `error_locked_at` + 0 exposure), `POST /mt5/connect` (rotasi HMAC secret). | **Ya** | **Ya** | **Ya** | **Ya** | **INV-12 gap**: EA tidak mengirim `ACCOUNT_TRADE_MODE` (`DEMO`/`CONTEST`/`REAL`), sehingga akun backend `DEMO` dapat terhubung ke terminal MT5 `REAL` tanpa penolakan fail-closed. |

### Pembaruan Trust Boundaries & Egress Surface (`22ea81e6`)
- **Egress Baru**: `backend/app/ai/fx_rate.py:26-29` menambahkan panggilan keluar HTTPS dari backend ke `open.er-api.com` dan `api.frankfurter.app` (tanpa kredensial, `follow_redirects=False`, timeout 4s, hanya saat `GET /api/v1/ai/cost` dan cache 6 jam habis). Tidak memengaruhi jalur eksekusi order, namun perlu diperhitungkan pada kebijakan firewall egress VPS Ubuntu.

---

## 3. Component Coverage Matrix (`22ea81e6`)

| Komponen | Path Utama | Status Coverage | Catatan Audit |
|---|---|---|---|
| Backend Entrypoint, Config, Security, Rate Limit | `backend/app/main.py`, `core/config.py`, `core/security.py`, `core/rate_limit.py`, `core/url_safety.py` | **REVIEWED** | Diperiksa penuh; Redis sinkron & `InFlightAnalysisLock.release` non-atomik masih terbuka |
| Auth & Session Management | `backend/app/api/v1/auth.py`, `auth/dependencies.py`, `auth/service.py` | **REVIEWED** | Diperiksa penuh; Argon2id off-loop, atomic refresh CAS, reuse detection |
| Trading, Risk Engine, Metrics & Trade Cycle | `backend/app/api/v1/trading.py`, `risk/engine.py`, `risk/metrics.py`, `trade_cycle/manager.py` | **REVIEWED** | Diperiksa penuh; `allow_overnight`/`max_holding_minutes` no-op, cancel `idem_key` non-idempoten |
| MT5 Bridge & Reconciler | `backend/app/api/v1/mt5_bridge.py`, `mt5_bridge/auth.py`, `mt5_bridge/reconciler.py` | **REVIEWED** | Diperiksa penuh; async LLM dispatch, fail-closed `ERROR_LOCKED` |
| AI Center, Optimizer, FX Rate & Dual-AI | `backend/app/api/v1/ai.py`, `ai/schemas.py`, `ai/optimizer/service.py`, `ai/fx_rate.py`, `decision/dual_ai_engine.py`, `decision/pipeline.py`, `ai/adapters/providers.py` | **REVIEWED** *(naik dari PARTIAL)* | Optimizer, budget guard (`daily_token_limit`), FX rate service, & consensus truth table telah diperiksa; prompt templates detail diserahkan ke `dbs-debugger` |
| Strategies & Backtest | `backend/app/api/v1/strategies.py`, `strategies/*` | **PARTIAL** | Router & N+1 fix diperiksa; detail paritas Python vs Rust perlu uji dinamis |
| Native Rust Quant Core | `rust-core/dbs_core_rs/Cargo.toml`, `src/lib.rs`, `backend/app/rust_core/bridge.py` | **PARTIAL** | FFI boundary (`lib.rs`, `bridge.py`) diperiksa; modul `backtest.rs`/`strategy.rs`/`smc.rs`/`indicators.rs` perlu audit di `dbs-debugger` |
| Background Worker & WebSocket | `backend/app/monitoring/worker.py`, `monitoring/ws_hub.py`, `api/v1/system.py` | **REVIEWED** | Diperiksa penuh; `system_health` masih hardcode `market_order_enabled: False` |
| Database & Migrations | `backend/app/database/session.py`, `models/entities.py`, `migrations/versions/0008_*.py` | **REVIEWED** | Head tetap di `0008_v211_security_indexes` |
| MT5 Expert Advisor (MQL5) | `mt5-ea/DBS_TRADE.mq5`, `Include/Config.mqh`, `HttpClient.mqh`, `OrderExecutor.mqh`, `Reconciler.mqh`, `BrokerValidator.mqh`, `CryptoHMAC.mqh`, `StateStore.mqh` | **REVIEWED** *(naik dari PARTIAL)* | Seluruh file EA kini diperiksa; temuan tambahan pada `BrokerValidator.mqh`, `StateStore.mqh`, dan `CryptoHMAC.mqh` dicatat di Bagian 4 |
| Android Hybrid APK | `android-app/app/build.gradle.kts`, `AndroidManifest.xml`, `MainActivity.kt`, `hybrid/DbsNativeBridge.kt`, `SecureTokenStore.kt`, `network_security_config.xml` | **REVIEWED** | Hardening v2.2.2 (`vCode 14`) terverifikasi penuh |
| Web Dashboard PRO | `web-app/package.json`, `src/App.tsx`, `src/api/client.ts`, `src/utils/aiCurrency.ts`, `src/pages/SettingsPage.tsx`, `ReportsPage.tsx`, `AiCenterPage.tsx`, `DashboardPage.tsx`, `public/_headers` | **PARTIAL** | Transport, CSP, FX currency, & halaman utama diperiksa; sisa halaman (`TradingPage`, `StrategiesPage`, `RiskAndLotPages`, `BacktestingAndMonitorPages`) perlu audit XSS/state di `dbs-debugger` |
| Infrastructure & CI/CD | `infrastructure/docker/Dockerfile.backend`, `docker-compose.yml`, `entrypoint.sh`, `infrastructure/ci/github-actions-ci.yml` | **PARTIAL** | Dockerfile, Compose, Entrypoint, CI diperiksa; script backup/restore & Caddyfile belum dibaca penuh |
| Automated Tests / Dynamic Execution | `backend/tests/*`, `cargo test`, `npm audit` | **BLOCKED** | Sandbox shell tidak dapat mengakses `G:\App\dbs-trade` (read-only static review) |

---

## 4. Peta Titik Rawan Prioritas (Handoff ke `dbs-debugger`)

### Prioritas Tinggi (P1 — Trading Safety, Concurrency & Execution Reliability)
1. **EA Command Poller Hanya Mem-parsing 1 Objek JSON (`mt5-ea/DBS_TRADE.mq5:298-300`)** *(masih terbuka)*:
   - Menggunakan `StringFind(resp, "{")` .. `StringFind(resp, "}")`. Jika Emergency Stop mengantrekan `CANCEL_PENDING` + `CLOSE_POSITION` bersamaan, command ke-2 tertunda ke poll berikutnya; jika string field mengandung `}`, parsing rusak.
2. **Tidak Ada Verifikasi `ACCOUNT_TRADE_MODE` MT5 vs `BrokerAccount.environment` (`mt5-ea/DBS_TRADE.mq5:232-262`, `BrokerValidator.mqh`)** *(masih terbuka — INV-12)*:
   - EA tidak melaporkan `AccountInfoInteger(ACCOUNT_TRADE_MODE)` (`DEMO`/`CONTEST`/`REAL`) ke backend, dan `BrokerValidator.mqh` tidak memverifikasi mode akun sebelum mengirim order. Terminal MT5 `REAL` dapat terhubung ke akun backend bertanda `DEMO` tanpa fail-closed.
3. **Emergency Stop Membatalkan Command `CREATED` Tanpa Transisi `TradeCycle` dari `APPROVED` (`backend/app/api/v1/trading.py:1342-1363`)** *(masih terbuka)*:
   - Jika command in-flight masih `CREATED`, `TradeCycle` tertinggal di `APPROVED` sampai reconciler 20s berikutnya menandai `EXPIRED`. Cek juga race antara Emergency Stop dan background task `_run_ea_pipeline_for_account` yang memegang ORM `acct` stale.
4. **Synchronous Redis Client di Async Loop & Non-Atomic Lock Release (`backend/app/core/rate_limit.py:65-73, 293-294`)** *(masih terbuka)*:
   - `redis.Redis` sinkron mem-block event loop hingga `0.5s` saat probe/timeout; `InFlightAnalysisLock.release` memakai `GET` lalu `DELETE` (seharusnya Lua atomic compare-and-delete agar tidak menghapus lock worker lain pasca-TTL).
5. **EA Execution & Persistence Edge Cases (`OrderExecutor.mqh:98-107`, `BrokerValidator.mqh`, `StateStore.mqh:15-25`, `CryptoHMAC.mqh:89-92`)** *(diperdalam di `22ea81e6`)*:
   - `OrderExecutor.mqh:98-107`: Fallback diam-diam ke `ORDER_TIME_GTC` saat broker menolak `ORDER_TIME_SPECIFIED` (order tidak kedaluwarsa otomatis di broker).
   - `BrokerValidator.mqh`: Tidak memeriksa `ACCOUNT_MARGIN_MODE` (netting vs hedging); pada akun netting, posisi manual/lain pada simbol sama akan tergabung dengan posisi EA.
   - `StateStore.mqh:15-25`: `SaveToDisk()` menulis langsung menimpa `DBS_TRADE_state.dat` tanpa write-to-temp + rename (berisiko korup/kosong jika VPS crash saat flush, menghilangkan proteksi anti-duplikat lokal pasca-restart) dan array `m_executed_ids` di RAM tidak dipangkas meski disk menyimpan 500 terakhir.
   - `CryptoHMAC.mqh:89-92`: `GenerateNonce()` memakai `GetMicrosecondCount()` + `MathRand()` tanpa `MathSrand()` eksplisit (entropi lemah; meski masih dilindungi HMAC + timestamp ±30s + persistent `ea_nonces`).

### Prioritas Menengah (P2 — Kebijakan, FFI, Idempotency, FX Egress & Drift)
6. **Kebijakan `allow_overnight` & `max_holding_minutes` Masih No-Op (`backend/app/risk/engine.py:443-444`)** *(masih terbuka)*:
   - Dapat dikonfigurasi pengguna, namun tidak dievaluasi oleh Risk Engine maupun EA.
7. **Non-Idempotent `create_idempotent_cancel_pending_command` (`backend/app/trade_cycle/manager.py:389`)** *(masih terbuka)*:
   - Menyisipkan `uuid.uuid4().hex[:8]` di `idempotency_key`, sehingga retry dapat menggandakan command `CANCEL_PENDING`.
8. **Audit Mendalam Rust Core & Parity (`rust-core/dbs_core_rs/src/{backtest,strategy,smc,indicators}.rs`)** *(masih terbuka)*:
   - Perlu verifikasi overflow/NaN/paritas sinyal & backtest Rust vs Python serta audit env var `DBS_RUST_CORE_LIB` di `bridge.py:321`.
9. **Rate Limit IP Reverse Proxy & `system_health` Drift (`entrypoint.sh:8`, `system.py:56`)** *(masih terbuka)*:
   - `DBS_FORWARDED_ALLOW_IPS` default `127.0.0.1`; `GET /api/v1/system/health` masih hardcode `"market_order_enabled": False`.
10. **Area Baru `22ea81e6` — FX Rate Egress, `daily_token_limit=0`, & UI/Doc Version Drift**:
    - `backend/app/ai/fx_rate.py:42`: `_fetch_lock = asyncio.Lock()` dibuat pada module import time (aman di Python 3.10+, namun pada multi-event-loop test suite dapat memicu cross-loop issue bila `DBS_ENV != test`); endpoint publik `open.er-api.com` / `api.frankfurter.app` adalah dependensi egress eksternal baru (maks 8 detik blokir worst-case bila kedua host timeout 4s + 4s secara berurutan pada request `/ai/cost` pertama).
    - `backend/app/ai/schemas.py:176-177` & `optimizer/service.py:238-241`: Pastikan di UI & tes bahwa `daily_request_limit=0` / `daily_token_limit=0` memang disengaja sebagai *unlimited* (hanya mengandalkan `monthly_budget_usd`) dan tidak membingungkan pengguna.
    - **Version Drift**: `CHANGELOG.md:5` masih berhenti di `[2.2.0]`, dan `web-app/src/pages/SettingsPage.tsx:224,527,531,548,559,731` masih menampilkan `About Update v2.2.0` & `APK vCode 12`, sementara `config.py:24`, `pyproject.toml:7`, `package.json:4`, `SettingsPage.tsx:281`, dan `build.gradle.kts:16-17` sudah `v2.2.2` (`vCode 14`).
11. **CI/CD Action Pinning & Audit XSS Halaman Web (`github-actions-ci.yml:20-68`, `web-app/src/pages/*`)** *(masih terbuka)*:
    - GitHub Actions memakai mutable tags (`@v4`, `@v5`, `@stable`) dan berada di `infrastructure/ci/` (bukan `.github/workflows/`). Audit sisa halaman React terhadap potensi XSS karena Web SPA menyimpan token di `sessionStorage`.

---
*Laporan ini disusun secara read-only berbasis inspeksi langsung kode sumber pada commit `22ea81e610ef5fe85ce338f6cce263c32547eb67` sebagai handoff langsung untuk `dbs-debugger`.*
