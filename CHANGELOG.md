# Changelog — DBS TRADE

Semua perubahan penting pada proyek **DBS TRADE** didokumentasikan secara inkremental di file ini.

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
