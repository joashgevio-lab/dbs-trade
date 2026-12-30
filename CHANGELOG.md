# Changelog — DBS TRADE

Semua perubahan penting pada proyek **DBS TRADE** didokumentasikan secara inkremental di file ini.

## [2.2.4] — 2026-12-30 (Pure Custom AI Prompt 8K, Auto AI SL/TP & MT5 Broker Timezone Fix)

### Diperbaiki & Ditingkatkan
- **Auto-Fix `MARKET_DATA_STALE` (Normalisasi Offset Jam Server Broker MT5 + Pembersihan Candle Masa Depan)**:
  - Menambahkan `detect_broker_future_offset_seconds()` di `backend/app/market_data/validator.py` untuk mendeteksi otomatis candle dari EA lama yang memakai jam server broker (`UTC+2` / `UTC+3`) dan menormalisasinya ke UTC asli secara akurat (kelipatan 15 menit).
  - Menambahkan pembersihan otomatis baris `market_data` ber-timestamp masa depan (`+2 menit` s/d `+15 jam`) saat sinkronisasi EA (`POST /api/v1/mt5/ea/market-data`) serta filter pembacaan pada seluruh pipeline AI & live chart (`GET /api/v1/market-data/candles`), sehingga sinyal `BUY_NOW` / `SELL_NOW` tidak lagi ditolak `MARKET_DATA_STALE` dan jam chart tampil akurat.
- **Mode `Pure Custom Prompt` (Ganti Total Gaya Analisis Bawaan) & Kapasitas `8.000` Karakter**:
  - Memperbesar batas `custom_instructions` dari `1.500` → **`8.000` karakter** agar prompt kustom penuh tidak terpotong.
  - Menambahkan toggle **`Mode Pure Custom Prompt`** (otomatis ON saat klik preset **`Custom SOP`**): menghapus aturan kaku bawaan (*"Quality > frequency / institutional-grade edge"*, filter `HTF/ADX/Asia`) sehingga AI 100% mengikuti logika prompt pengguna sembari tetap mengunci JSON schema, anti-halusinasi harga, Independent Risk Engine, Single Active Trade Cycle Lock, dan isolasi **AI 2 Blind Validator**.
- **SL/TP & Target R:R `0 = Auto AI`**:
  - Mengizinkan nilai **`0`** pada **`Min Jarak SL/TP ($)`** dan **`Target Min R:R`** agar AI bebas menentukan jarak SL/TP dan R:R secara dinamis mengikuti struktur market & ATR (hanya patuh batas wajib `stops_level` + spread broker MT5).
- Android Hybrid APK diperbarui ke **`v2.2.4` (`versionCode = 16`)**.

---

## [2.2.3] — 2026-12-30 (Custom AI Analysis Playbook, 5 Presets & Live Prompt Preview)

### Ditambahkan
- **Custom AI Analysis Playbook & 5 Preset Cepat di AI Center UI**:
  - Menambahkan kolom aditif `broker_accounts.ai_custom_playbook_json` melalui migrasi Alembic idempoten **`0009_v223_custom_ai_playbook.py`**.
  - Menambahkan skema tervalidasi `FullAICustomPlaybook` dengan 5 preset 1-klik (`INSTITUTIONAL_STRICT`, `BALANCED_SMC`, `AGGRESSIVE_SCALPING`, `ASIA_RANGE_REVERSAL`, `CUSTOM`), toggle **Wajib Searah HTF (H1/H4)**, **Izinkan Sesi Asia**, **Terapkan ke Dual-AI (AI 1 saja)**, parameter numerik (**Min Jarak SL/TP Gold (\$)**, **Min ADX M5/M15 (`0 = OFF`)**, **Target Min R:R**), serta kolom **Instruksi / SOP Trading Pribadi** (maks. 1.500 karakter dengan sanitasi karakter kontrol).
  - **Live Prompt Preview (`GET` & `POST /api/v1/ai/full-mode/prompt-preview`)**: Tombol **Lihat Prompt Asli** menampilkan teks system prompt persis yang akan dikirim ke LLM (termasuk draft sebelum disimpan), lengkap dengan tombol salin.
  - **Keamanan & Isolasi Tetap Terkunci**: Custom Playbook hanya mengatur gaya strategi analisis — tidak pernah bisa mem-bypass validasi JSON schema, Independent Risk Engine, Single Active Trade Cycle Lock, maupun memengaruhi **AI 2 Blind Validator** di mode Dual-AI Consensus.
  - Android Hybrid APK diperbarui ke **`v2.2.3` (`versionCode = 15`)**.

---

## [2.2.2] — 2026-12-29 (Live USD → IDR FX Conversion for AI Center Costs)
- Menambahkan konversi mata uang **USD → IDR live** (`backend/app/ai/fx_rate.py`, cache 6 jam + fallback `Rp 16.300`) khusus untuk biaya token & anggaran AI Center (saldo/profit trading MT5 tetap dalam USD), lengkap dengan override kurs manual di Settings.

---

## [2.2.1] — 2026-12-29 (Daily Token Limit ON/OFF & Budget Hard-Stop Controls)
- Menambahkan toggle **Daily Token Limit (`ON/OFF`, `0 = Unlimited`)** dan **Budget Hard-Stop (`ON/OFF`)** di AI Center agar pengguna BYOK tidak terblokir `DAILY_TOKEN_LIMIT_REACHED` secara tidak sengaja.

---

## [2.2.0] — 2026-12-29 (Hybrid Native Rust Quant Core, Full Security Audit Remediation & MT5 EA v2.0.5)

### Ditambahkan & Ditingkatkan (Major Performance + Full P0/P1/P2/P3 Remediation)
- **Hybrid Native Rust Quant Core (`rust-core/dbs_core_rs`, C ABI v1) + P3 FFI Hardening (`RST-001`–`RST-003`)**:
  - Implementasi native zero-dependency dalam bahasa Rust (`libdbs_core_rs.so`, 302 KB LTO stripped) untuk Indikator (`ATR`, `EMA`, `RSI`, `ADX/DI`), SMC Market Structure (`Swings`, `BOS`, `CHoCH`, `MSS`), Strategy Evaluator, dan Walk-Forward Backtest Engine dengan **paritas matematis 100%** terhadap engine Pure Python.
  - Benchmark terverifikasi pada 600 bar walk-forward backtest: **6.21 ms (Rust) vs 223.43 ms (Python) — 36.0x lebih cepat** dengan fallback Pure-Python otomatis bila binary native tidak tersedia atau `DBS_DISABLE_RUST_CORE=1`.
  - **Hardening FFI (`RST-001`, `RST-002`, `RST-003`)**: Staging library menggunakan direktori privat `tempfile.mkdtemp(prefix="dbs_core_")` (`0o700`) + atomic `os.replace()` + cleanup `atexit`; batas `MAX_CANDLES = 200_000` + `Vec::try_reserve_exact` + validasi finite `NaN/Inf` + harga positif; seluruh 11 entrypoint `extern "C"` dibungkus `std::panic::catch_unwind`; `dbs_analyze_structure` melaporkan jumlah swing tersalin (`<= swings_cap`); pointer kosong mengembalikan `NULL` (tidak pernah dangling); seluruh `assert` di bridge Python diganti guard eksplisit `_require_lib()`.
  - **2-Stage Production Dockerfile**: `rust:1.88-slim-bookworm` → `python:3.12.8-slim-bookworm` (Debian 12 ABI identik) + eksposur `compute_engine` & `rust_core_abi` pada `GET /api/v1/system/health`.
- **Remediasi Keamanan Backend, Auth, WebSocket, SSRF & Redis (`SEC-001`–`SEC-028`)**:
  - Menghilangkan kebocoran koneksi DB di `/api/v1/ws` (sesi singkat khusus handshake tiket WS), menambahkan validasi `Origin` (`4403`), batas koneksi pool DB, SQLite WAL, dan status HTTP `503` saat DB down.
  - Redis singleton pooled dengan atomic Lua sliding-window rate-limit, backoff 30 detik, batas memori, dan `ai_analysis_lock` anti-race concurrent AI call.
  - Validasi SSRF ketat (termasuk verifikasi runtime DNS/IP pada setiap panggilan Custom AI Base URL), validasi regex anti path-traversal `model_id` di Single-AI & Dual-AI (`SEC-015`), penolakan secret placeholder `.env.example` & duplikasi kunci JWT/Fernet di produksi, penonaktifan Swagger/ReDoc di `production`/`staging`, dan header HSTS.
  - Hashing Argon2 & simulasi backtest dijalankan di thread pool (`asyncio.to_thread`), rotasi refresh token atomik, dan `POST /api/v1/auth/logout` selalu mencabut sesi aktif pemanggil + memutus WebSocket (`SEC-022`).
- **Dual-AI Intelligence, Budget Guard & Real Risk Engine Metrics (`AI-001`–`AI-016`, `BUG-001`–`BUG-019`)**:
  - **Real Risk Metrics (`backend/app/risk/metrics.py`)**: `daily_loss_pct`, `weekly_loss_pct`, `drawdown_pct`, dan `consecutive_losses` kini dihitung secara riil (UTC) dari tabel `Deal` & `AccountSnapshot`, disertai pemeriksaan kesegaran heartbeat EA inline dan batas anti-halusinasi harga (`AI-007`).
  - **Dual-AI Isolation & Dispatch**: Menghapus `scanner_hint` dari AI 2 Blind, menyaring teks bebas AI 1 di Stage 2 anti prompt-injection (`SEC-016`), menegakkan stance `AVOID_MARKET`/`WAIT` (`AI-006`), memperbaiki dispatch `BUY_NOW`/`SELL_NOW` Dual-AI & `MANUAL_APPROVAL` saat `auto_trading_enabled=False` (`BUG-001`, `BUG-002`), serta klaim CAS atomik pada endpoint Approve (`AI-009`).
  - **Budget Guard & Pricing Safety**: Pemblokiran hard-stop anggaran berjalan sebelum pemanggilan LLM pada Full-AI maupun Dual-AI (`AI-001`), penolakan harga negatif OpenRouter (`"-1"`) + tabel harga fallback (`AI-002`), pembersihan slot Dual-AI saat kredensial dihapus (`BUG-019`), dan izin mematikan AI Master pada akun LIVE tanpa mengetik ulang frasa (`BUG-004`).
- **MT5 Bridge Fail-Closed, Background Worker & MT5 EA `v2.0.5` (`TRD-001`–`TRD-019`)**:
  - **Manual Close MT5 Auto-Sync**: Fungsi `IsDbsOpenedPosition()` di `DBS_TRADE.mq5` & `Reconciler.mqh` mendeteksi penutupan manual oleh trader pada posisi yang dibuka EA (meskipun deal `OUT` memiliki `DEAL_MAGIC == 0`), langsung mengirim `POSITION_CLOSED`, melepas Single Active Cycle Lock, dan menyinkronkan ke Trade History & Reports.
  - Auto Break-Even & Trailing Stop dieksekusi pada `OnTick()` sebelum HTTP backoff dan menghormati `SYMBOL_TRADE_FREEZE_LEVEL` broker.
  - Pengiriman `margin_per_1_lot` (`OrderCalcMargin`) & `account_currency` untuk akurasi margin akun cent (`USC`), penanganan `DONE_PARTIAL`, konversi timestamp candle ke UTC akurat, penghapusan bug clamp expiry `+60` detik, dan arah deal `OUT` terbalik yang akurat saat rekonsiliasi.
  - Backend fail-closed `ERROR_LOCKED` saat perintah `DISPATCHED` kedaluwarsa (`SEC-004`) atau retcode broker ambigu seperti `10031` (`SEC-005`), validasi `error_locked_at` saat resolve lock (`SEC-006`), blokir `/trading/start` saat terkunci (`TRD-007`), perbaikan `NameError` & pruning nonce kedaluwarsa di `worker.py` (`BUG-005`), dan penghapusan biner `mt5-ea/mt5-ea.zip` dari tracking Git.
- **Database, Web Dashboard PRO (`v2.2.0`), Android Hybrid (`versionCode = 12`) & CI/Infra**:
  - Migrasi Alembic aditif & idempoten **`0008_v211_security_indexes_and_constraints.py`** (9 composite index baru) dan eliminasi query N+1 di `GET /api/v1/strategies`.
  - **Web Dashboard**: Tab baru **About Update `v2.2.0`** dengan telemetri runtime live (`Rust Native ABI v1`), UUID perangkat unik persisten, proteksi nilai `0` (`Min Confidence` & `BE Offset`), KPI closing-deals akurat di Trade History & Reports, penghapusan storm polling `ea_heartbeat`, form akun broker & aktivasi LIVE di Settings, dan pembaruan CSP `public/_headers`.
  - **Android Hybrid**: Origin verification di `DbsNativeBridge.kt`, blokir akses `/auth/refresh` dari JS, redaksi token rekursif, validasi ekstensi & batas 10 MB untuk `saveFile`, pemisahan `network_security_config.xml` rilis tanpa cleartext, dan pembatalan worker lawas.
  - **Supply Chain & CI**: Pembaruan floor dependensi aman (`cryptography>=50.0.1`, `pyjwt>=2.15.1`, `python-multipart>=0.0.31`, `starlette>=1.11.2`), hardening `docker-compose` (Redis `--requirepass`, `--maxmemory 256mb`, `cap_drop: ALL`), perbaikan `restore_postgres.sh` & `harden_firewall.ps1`, serta GitHub Actions CI gate (`infrastructure/ci/github-actions-ci.yml`).
  - **Verifikasi Lengkap**: `cargo check/build`, `ruff`, `mypy` (75 files), `alembic upgrade/downgrade`, `tsc`/`vite build`, dan **54 tes `pytest` (Phases 1–13) lulus 100%**.

---

## [2.1.0] — 2026-12-29 (Dual-AI Institutional Trading Intelligence)
- Menambahkan arsitektur **Mode 4: Dual-AI Consensus** (AI 1 Primary Analyst + AI 2 Independent Blind Analysis & Adversarial Critique) dengan provider & model terpisah, 3 mode eksekusi (`ANALYSIS_ONLY`, `MANUAL_APPROVAL`, `AUTOMATIC`), proteksi drift harga & TTL sinyal, serta panel **Dual-AI Comparison** di AI Center.
- Menambahkan fitur hapus riwayat log (AI Decision History, Dual-AI Runs, Notifications) dan fitur reset analitik di Reports & Trade History.

---

## [2.0.5] — 2026-12-28 (Institutional Premium UI/UX Redesign)
- Redesain antarmuka penuh bertema Institutional Dark-Gold pada seluruh 13 halaman Web Dashboard PRO, SplashScreen, navigasi responsif, dan integrasi Hybrid Android WebView.

---

## [2.0.4] — 2026-12-28 (3-Mode AI Control, Auto BE/Trailing & Deal Auto-Sync)
- Menambahkan Master Toggle **AI Aktif ON/OFF** (0 token saat OFF), 3 mode AI (**Standard AI**, **Full AI**, **Hybrid Opsi A**), pengaturan **Auto Break-Even** & **Trailing Stop** tersinkron ke MT5 EA via heartbeat, serta auto-sync riwayat deal MT5.

---

## [2.0.3] — 2026-12-27 (Advanced Strategy Management & Five-Mode Risk Control)

### Ditambahkan (Additive)
- **Complete Strategy Builder Management**:
  - Operasi penuh `CREATE`, `READ`, `UPDATE` (dengan immutable versioning baru tanpa menulis ulang data historis), `DUPLICATE` (`POST /api/v1/strategies/{id}/duplicate`), `ENABLE` / `DISABLE` (`POST /api/v1/strategies/{id}/enable|disable`), dan `DELETE` / soft-archival (`DELETE /api/v1/strategies/{id}`).
  - **Active Strategy Protection**: Memblokir penghapusan strategi yang sedang dipakai pada `TradeCycle` aktif (`HTTP 409 STRATEGY CURRENTLY IN USE`) tanpa menutup posisi atau membatalkan pending order broker.
  - **Integritas Database**: Soft-delete (`is_deleted=True`, `status="ARCHIVED"`, `deleted_at`) menjaga 100% riwayat `strategy_versions`, `detected_setups`, `deals`, dan `audit_logs`.
  - Kartu strategi diperkaya dengan versi (`v1/v2`), simbol broker eksak, tanggal buat/perbarui, status `ENABLED/DISABLED`, tombol aksi ringkas, dan modal konfirmasi `Hapus Strategi?`.
- **Five-Mode Risk Management Control + Full Risk Management OFF**:
  - Lima mode operasi yang ditegakkan oleh Backend (`PROTECTED`, `BALANCED`, `AGGRESSIVE`, `CUSTOM`, dan `OFF`) via `resolve_effective_risk_config()` di `backend/app/risk/engine.py`.
  - Endpoint aditif: `GET /api/v1/risk/modes`, `POST /api/v1/risk/mode`, `GET /api/v1/risk/effective`, `GET /api/v1/risk/audit`, serta pengayaan `GET/PUT /api/v1/risk/settings` dan `GET /api/v1/dashboard`.
  - Konfirmasi wajib dengan checkbox eksplisit di UI & validasi Backend untuk aktivasi `AGGRESSIVE` (`Aktifkan Aggressive Mode?`) dan `OFF` (`Matikan Risk Management?`).
  - **Mode `RISK MANAGEMENT OFF`**: Menonaktifkan 13 kebijakan batas risiko strategi yang dapat dikonfigurasi, mencatat audit `RISK_MODE_OFF` (`RISK MANAGEMENT CHECKS DISABLED BY USER`), dan menampilkan banner peringatan merah persisten (`RISK MANAGEMENT DISABLED — HIGH RISK — TRADE AT YOUR OWN RISK`) di seluruh layar Web & Android — **sementara seluruh validasi teknis & broker wajib** (Auth/HMAC, simbol & spesifikasi broker, presisi/step volume tanpa pembulatan diam-diam, margin broker, stops_level, integritas/freshness data pasar, anti-duplikat/idempotency, Single Active Trade Cycle Lock, emergency stop, audit log) **tetap aktif 100%**.
  - **Safe Active-Cycle Queuing**: Perubahan Risk Mode saat siklus aktif berlangsung disimpan di `pending_risk_mode` dan diterapkan otomatis saat siklus berakhir tanpa menyentuh order/posisi berjalan.
- **Migrasi DB Aditif**: `backend/migrations/versions/0004_strategy_risk_modes.py` (dengan jalur `downgrade()` aman ke `0003_full_ai_analysis_mode`).
- **Web Dashboard & Hybrid Android APK (`v2.0.3`, `versionCode = 6`)**: Sinkron penuh melalui sumber kebenaran tunggal di Backend.

### Dipertahankan (100% Backward Compatible)
- Seluruh fitur `v2.0.2` (FULL AI ANALYSIS MODE, Pending Order Auto Re-Analysis, Opt-In Market Execution), 19 kontrol keamanan `v2.0.1`, logo asli `dbs-trade-logo.png`, package ID `com.dbstrade.app`, domain `dbs-trade.my.id`, dan seluruh test regresi sebelumnya tetap utuh.

---

## [2.0.2] — 2026-12-27 (FULL AI ANALYSIS MODE — Incremental Upgrade)

### Ditambahkan (Additive)
- **FULL AI ANALYSIS MODE (Autonomous Multi-Timeframe Analysis)**:
  - Builder konteks pasar multi-timeframe (`H1`, `M30`, `M15`, `M5`, `M1`) dari candle tertutup MT5 riil (`backend/app/decision/market_context.py`), memanfaatkan ulang modul SMC, ICT, CISD, FVG, ATR, EMA, RSI, ADX, dan Session tanpa fabrikasi data.
  - Skema keputusan AI terstruktur (`FullAIDecisionResponse`) & prompt institusional (`FULL_AI_PROMPT_VERSION = "v2.0.2-full-ai"`) mendukung keputusan `BUY_LIMIT`, `SELL_LIMIT`, `BUY_NOW`, `SELL_NOW`, `WAIT`, dan `NO_TRADE`.
  - Pipeline `run_full_ai_decision_pipeline` dengan validasi **Independent Risk Engine** dan **Single Active Trade Cycle Lock** yang tetap tidak bisa dilewati oleh AI.
- **Pending Order Auto Re-Analysis & Lifecycle Management**:
  - Tabel baru `pending_order_evaluations` + migrasi Alembic aditif & idempoten `0003_full_ai_analysis_mode.py` (dengan jalur `downgrade()` aman).
  - Pipeline `run_pending_order_reanalysis` pada penutupan candle M5/M15, pemicu worker periodik/near-expiry, dan pemicu manual dengan aksi: `KEEP_PENDING`, `MODIFY_PENDING`, `CANCEL_PENDING`, `REPLACE_PENDING` (strictly **cancel-first** sebelum membuat order pengganti), `EXECUTE_MARKET` (strictly **cancel-first** + validasi Risk Engine & slippage), `WAIT`, dan `NO_TRADE`.
  - Perlindungan cooldown (`pending_reanalysis_cooldown_sec`), batas maksimum modifikasi (`max_pending_modifications`), serta pemeriksaan rekonsiliasi broker `OK` (fail-closed bila `MISMATCH`/offline).
- **Separated Opt-In Market Execution (`BUY_NOW` / `SELL_NOW`)**:
  - Jalur eksekusi market terpisah (`PLACE_MARKET_ORDER`) — **NONAKTIF secara default (`market_execution_enabled=False`)**.
  - Pada akun `LIVE`, pengaktifan wajib konfirmasi eksplisit dengan frasa `ENABLE LIVE MARKET EXECUTION`.
  - Validasi harga Bid/Ask live, toleransi slippage (`max_market_slippage_points`), mandatory SL/TP, margin, dan single active cycle lock di Backend Risk Engine maupun di MT5 EA (`InpAllowMarketExecution = false` default).
- **Backend REST API (Aditif pada Router AI Center)**:
  - `GET /api/v1/ai/full-mode/status`
  - `PUT /api/v1/ai/full-mode/config`
  - `POST /api/v1/ai/full-mode/analyze`
  - `GET /api/v1/ai/full-mode/history`
  - `GET /api/v1/ai/full-mode/pending-evaluations`
  - Enrich `GET /api/v1/dashboard` (`full_ai_mode` & metadata pending order) dan `emergency-stop` (membatalkan in-flight `PLACE_MARKET_ORDER` & `MODIFY_PENDING`).
- **MT5 Expert Advisor (`DBS_TRADE.mq5` v2.0.2)**:
  - Sinkronisasi candle tertutup tambahan `M1` & `M30` (selain `M5/M15/H1/H4`).
  - Validator & eksekutor terpisah `ValidateModifyPendingCommand`, `ModifyPendingOrder`, `ValidateMarketOrderCommand`, dan `ExecuteMarketOrder` (dengan deteksi filling-mode broker `FOK`/`IOC`/`RETURN`).
- **Web Dashboard & Hybrid Android APK (`v2.0.2`, `versionCode = 5`)**:
  - Panel kontrol **FULL AI ANALYSIS MODE**, Market Execution safety toggle (dengan konfirmasi LIVE), tombol **Jalankan Analisis AI Sekarang**, kartu breakdown SMC/ICT/CISD/MTF/Volatility/Invalidation, Monitor Re-Analisis Pending Order, riwayat keputusan AI, dan indikator status keamanan.

### Dipertahankan (100% Backward Compatible)
- Seluruh fitur, API, kontrol keamanan `v2.0.1` (`DBS-SEC-001`..`DBS-SEC-019`), logo asli `dbs-trade-logo.png`, package ID `com.dbstrade.app`, domain `dbs-trade.my.id`, dan 26 test eksisting tetap utuh.

---

## [2.0.1] — 2026-12-27 (Security Hardening Release)
- Remediasi penuh 19 temuan audit keamanan (`DBS-SEC-001` s/d `DBS-SEC-019`), termasuk pengamanan JWT native Android, WebSocket single-use ticket, validasi SSRF custom AI URL, persistent EA event deduplication, dan hardening izin file ZIP cPanel `0644`.

## [2.0.0] — 2026-12-27 (Institutional Control Center PRO)
- Web Dashboard PRO (React 19 + Lightweight Charts) + Hybrid Android PRO APK, analitik realisasi 30 hari dari data MT5 riil, dan multi-device session management.

## [1.1.0] — 2026-12-26
- Auto-Refresh JWT di Android, Test Connection / Refresh Model Catalog di AI Center, dan Live Candlestick Chart XAUUSD.

## [1.0.0] — 2026-12-26
- Rilis awal DBS TRADE (FastAPI Backend, SMC/ICT/CISD/FVG Scanner, Independent Risk Engine, Single Active Trade Cycle Lock, BYOK AI Center, MT5 EA HMAC-SHA256).
