# DBS TRADE — Implementation Plan & Acceptance Roadmap

Versi: 1.0 | Strategi: Eksekusi Bertahap (8 Fase)

## 1. Fase Implementasi

### Pre-Coding (Selesai di Tahap Awal)
- Audit repository & environment (Python 3.12, JDK 17, Gradle 8.10.2, Android SDK 34/35).
- Dokumen baseline: `ARCHITECTURE.md`, `DATABASE_SCHEMA.md`, `API_SPEC.md`, `SECURITY.md`, `TRADE_CYCLE_SPEC.md`, `IMPLEMENTATION_PLAN.md`.
- Pembuatan aset ikon resmi **DBS TRADE** dari referensi `DBS_TRADE_App_Icon_Reference.png` (adaptive foreground/background, legacy mipmap semua density, splash logo, panduan penggantian).

### Phase 1 — Foundation
- Struktur monorepo `DBS-TRADE/`.
- Backend FastAPI + konfigurasi `pydantic-settings` + SQLAlchemy 2.0 + Alembic initial migration (30 entitas).
- Auth baseline: `/auth/register`, `/auth/login`, `/auth/refresh` (rotation + reuse detection), `/auth/logout`, `/users/me`, `/devices`.
- Security baseline: Argon2id, Fernet encryption service, log redaction, CORS ketat, secure headers, rate limiter, audit logging.
- Health check `/api/v1/system/health`.
- Infrastruktur: `Dockerfile`, `docker-compose.yml` (Backend, Worker, PostgreSQL, Redis), backup scripts.
- Android project skeleton (Gradle Kotlin DSL, Jetpack Compose, Material 3, adaptive icon & splash DBS TRADE).
- Automated tests: auth, token rotation/reuse, encryption/redaction, health.

### Phase 2 — AI Center
- Unified `AIProviderAdapter` interface + 6 adapter: OpenAI, Google Gemini, Anthropic Claude, DeepSeek, OpenRouter, Custom OpenAI-compatible.
- BYOK encrypted credentials CRUD + masked output + connection test.
- Dynamic model catalog fetcher + documented fallback catalog (berlabel jelas `DOCUMENTED_STATIC`) + snapshot cache + manual refresh.
- Active single provider/model selection (auto fallback OFF by default).
- AI Token Optimizer: compact JSON builder, setup fingerprint cache, token/request/monthly budget hard stop, usage & estimated cost tracking.
- Automated tests: adapter normalization, timeout/invalid key/rate limit/malformed JSON/budget stop, catalog refresh & cache.

### Phase 3 — Strategy Engine & Backtesting
- Market data validator (closed-candle enforcement, timestamp ordering, spread & staleness guard).
- Modular SMC/ICT/CISD/FVG engine: Swing High/Low, BOS/CHoCH/MSS, Liquidity Pools & Sweep, Order Block, Fair Value Gap, Displacement, CISD, Premium/Discount Dealing Range, MTF Alignment, Session Filter, ATR Volatility, Spread Filter, Optional EMA/RSI/ADX.
- Strategy Builder (enable/disable modules, weights, thresholds, version hash).
- 3 Mode Trading independen (`SCALPING`, `INTRADAY`, `SWING`) dengan parameter terpisah penuh.
- Non-repainting Backtest Engine (spread, commission, swap, slippage, execution delay, pending limit fill & expiry, broker contract specs, equity curve, drawdown, win rate, profit factor, expectancy, average R, controlled AI rerun metadata).
- Automated tests: tiap modul SMC/ICT/CISD/FVG, anti-lookahead/non-repainting, mode isolation, backtest per mode.

### Phase 4 — Decision, Risk Engine, Lot & Single Active Trade Cycle
- Candidate detector & AI trigger guard (AI hanya dipanggil jika setup lokal valid & lock IDLE).
- Strict Pydantic AI Decision Schema + cross-field validation (tolak harga null saat APPROVE, tolak order_type mismatch, tolak perubahan manual lot).
- SMC-AI agreement checker.
- Risk Engine terpisah sebagai otoritas terakhir (SL wajib, RR min, max risk/trade, daily/weekly loss, drawdown, consecutive losses, spread, slippage, margin, holding time, overnight/weekend, emergency stop).
- Manual Lot (validasi ketat broker min/max/step tanpa pembulatan diam-diam) & Auto Lot (spesifikasi simbol broker aktual).
- Single Active Trade Cycle Manager (12 states, DB transactional lock, idempotent command generator, pending next mode queue).
- Automated tests: race condition lock, pending/position blocking, AI failure -> WAIT, manual lot immutability, risk rejection, mode change isolation.

### Phase 5 — MT5 Bridge & MQL5 Expert Advisor
- Backend MT5 Bridge: HMAC-SHA256 + anti-replay nonce auth, heartbeat ingestion, symbol spec sync, command queue (`BUY_LIMIT` / `SELL_LIMIT` ONLY), event ingestion (idempotent), reconciliation engine (fail-closed `ERROR_LOCKED`).
- MQL5 Expert Advisor `mt5-ea/DBS_TRADE.mq5` + modular `Include/`:
  - `Config.mqh`, `CryptoHMAC.mqh`, `HttpClient.mqh`, `BrokerValidator.mqh`, `OrderExecutor.mqh`, `StateStore.mqh`, `Reconciler.mqh`.
- Strict no-market-order-fallback enforcement di `OrderExecutor.mqh`.
- Automated tests: HMAC auth/replay, EA command lifecycle, duplicate events, restart & reconciliation, unknown broker state -> `ERROR_LOCKED`.

### Phase 6 — Android Control Center (13 Screens)
- Tema visual DBS TRADE (navy/dark blue + cyan/turquoise accent, Material 3, dark-first profesional).
- Splash screen + launcher adaptive icon DBS TRADE.
- Core: Retrofit/OkHttp + Auth Interceptor + Token Refresh Authenticator, WebSocket client dengan reconnect backoff, Room offline cache (berlabel non-authoritative & stale banner), Keystore `EncryptedTokenStore`, WorkManager sync/alerts.
- 13 Layar Navigasi Utama:
  1. Dashboard
  2. Trading Mode
  3. Strategies
  4. AI Center
  5. Trading (tanpa tombol market order!)
  6. History
  7. Risk Management
  8. Lot Management
  9. Backtesting
  10. VPS / MT5 Monitor
  11. Reports
  12. Notifications
  13. Settings
- State UI lengkap: Loading, Empty, Offline/Stale, Error, Success.

### Phase 7 & 8 — QA, Fault Injection, Docs & Production Build
- Eksekusi full test suite (`pytest`, `ruff`, `mypy`), fault injection tests (disconnect, restart, duplicate events, stale data), security tests, backtest report per mode (`SCALPING`, `INTRADAY`, `SWING`).
- Export OpenAPI spec (`docs/api/openapi.json`).
- Dokumentasi lengkap: dev setup, backend deployment, Windows VPS + MT5 setup, EA installation, AI BYOK guide, risk & safety guide, backtest/demo validation report, known limitations.
- Build Android APK (Debug & Release) menggunakan Gradle + JDK 17 + Android SDK dan verifikasi paket APK serta aset ikon.
