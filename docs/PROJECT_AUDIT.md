# DBS TRADE — Comprehensive Repository & System Audit

Tanggal Audit: 2026-12-26 | Versi Repo Saat Audit: `v1.1.0` (`38a8c17`)

## 1. Ringkasan Eksekutif Kondisi Aktual

Repository `DBS-TRADE/` adalah monorepo fungsional dan operasional yang saat ini terdiri dari:
- **Backend (`backend/`)**: Python 3.12 + FastAPI + Pydantic v2 + SQLAlchemy 2.0 (async) + Alembic + PostgreSQL 16 (live di Railway: `https://dbs-trade-backend-production.up.railway.app/api/v1/`).
- **Android Client (`android-app/`)**: Kotlin 2.0.21 + Jetpack Compose Material 3 + Retrofit/OkHttp (dengan auto-refresh token) + WebSocket + Keystore (`app-debug.apk` v1.1.0 terverifikasi build).
- **MT5 Expert Advisor (`mt5-ea/`)**: MQL5 `DBS_TRADE.mq5` + 7 modul `Include/*.mqh` (terhubung nyata ke backend Railway dengan akun Demo MT5, heartbeat aktif, rekonsiliasi OK).
- **Responsive Web Application (`web-app/`)**: **BELUM ADA** di repository saat audit ini. V2.0 akan menambahkan aplikasi Web Responsif Institutional Grade di `web-app/` (React 19 + TypeScript + Vite + Tailwind CSS + TradingView Lightweight Charts) yang memakai seluruh backend & kontrak API yang sudah berjalan.

## 2. Inventaris Stack & Versi Aktual

| Subsistem | Teknologi & Versi Aktual | Status Operasional |
|---|---|---|
| Backend API | Python 3.12.16, FastAPI >=0.115, Uvicorn, Pydantic v2, SQLAlchemy[asyncio] >=2.0.35, Alembic >=1.13 | Operasional (Live di Railway + 19/19 pytest pass) |
| Database | PostgreSQL 16 (Railway `dbs-trade-db`), 30 tabel ternormalisasi + partial unique index `uq_trade_cycles_active_account` | Operasional (migrasi `0001_initial_schema`) |
| Cache / Rate Limit | In-memory sliding window & anti-replay nonce guard; `DBS_REDIS_URL` siap digunakan bila Redis diaktifkan | Operasional (Redis opsional di Railway) |
| WebSocket | FastAPI WebSocket `/api/v1/ws` via `WebSocketHub` (`app/monitoring/ws_hub.py`) | Operasional |
| MT5 EA | MQL5 `DBS_TRADE.mq5` + `Config.mqh`, `CryptoHMAC.mqh`, `HttpClient.mqh`, `StateStore.mqh`, `BrokerValidator.mqh`, `OrderExecutor.mqh`, `Reconciler.mqh` | Operasional di MT5 Demo Windows |
| Deployment | Railway (`railway.json`, `Dockerfile.backend`, `entrypoint.sh`) LIVE; Render (`render.yaml`) & DuckDNS+Caddy (`docker-compose.duckdns.yml`) siap pakai. **Cloudflare Tunnel belum terpasang aktif** (tercatat sebagai target deployment tambahan). | Railway Live |
| Android Client | Kotlin 2.0.21, AGP 8.7.3, Compose BOM 2024.10.01, SDK 35 | Terkompilasi & berjalan di perangkat user |
| Web Frontend | Belum tersedia (`web-app/` akan dibuat untuk V2.0) | Gap — dibangun di V2.0 |

## 3. Verifikasi Kontrol Inti Trading & Keselamatan

- **Single Active Trade Cycle Lock**: Ditegakkan secara persisten di PostgreSQL (`uq_trade_cycles_active_account`) dan `SingleActiveTradeCycleManager` (12 status termasuk fail-closed `ERROR_LOCKED`).
- **Execution Policy**: `BUY_LIMIT` & `SELL_LIMIT` saja. Market order dinonaktifkan permanen di Strategy Engine, AI Decision Schema, Risk Engine, TradeCycleManager, MT5 Bridge, `BrokerValidator.mqh`, dan `OrderExecutor.mqh`.
- **AI Decision Service**: 6 adapter BYOK (OpenAI, Gemini, Anthropic, DeepSeek, OpenRouter, Custom OpenAI-compatible), strict schema (`extra="forbid"`), Token Optimizer & hard-stop budget. Gagal/timeout/budget habis → `WAIT / NO TRADE`.
- **Risk Engine**: Terpisah penuh dari AI; memvalidasi SL wajib, R:R, daily/weekly loss, drawdown, consecutive losses, spread, margin, weekend, dan Manual/Auto Lot berbasis broker spec.

## 4. Temuan Gap & Bug Kecil Saat Audit

1. Belum ada Web Control Center (`web-app/`) yang merekonstruksi master visual institutional V2.0 beserta TradingView Lightweight Charts dan Animated Splash Screen.
2. Endpoint `/api/v1/dashboard` saat ini mengembalikan `account_metrics` tanpa `margin` (used margin) & `margin_level`, serta belum menyertakan ringkasan agregasi `performance_30d` (total trades, wins, losses, win rate, net profit, profit factor, max drawdown) dan detail `risk_guard` lengkap untuk kartu Dashboard V2.0.
3. Endpoint `/api/v1/history` belum menyediakan ekspor CSV langsung, dan belum ada endpoint khusus `/api/v1/reports/analytics` untuk metrik laporan harian/mingguan/bulanan.
4. `DBS_TRADE.mq5` saat ini men-sync timeframe `M5, M15, H1, H4`; timeframe `M1, M30, D1` pada chart V2.0 akan didukung penuh oleh API `/api/v1/market-data/candles` dan menampilkan status diagnostik profesional bila timeframe tertentu belum dikirim EA.
5. CORS di `backend/app/core/config.py` perlu menerima origin Web App V2.0 (atau melayani `web-app/dist` dari origin yang sama / Cloudflare Pages origin yang dikonfigurasi lewat `DBS_ALLOWED_ORIGINS`).
