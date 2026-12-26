# DBS TRADE

Sistem otomasi trading modular berbasis kontrol risiko ketat dan integritas broker MetaTrader 5 untuk instrumen awal **XAUUSD** (multi-symbol configurable).

## Komponen Utama
- **`android-app/`**: Android Control Center (Kotlin, Jetpack Compose, Material 3, MVVM, Retrofit/OkHttp, WebSocket, Android Keystore, WorkManager, 13 layar navigasi).
- **`backend/`**: FastAPI + Pydantic + SQLAlchemy 2.0 + Alembic + PostgreSQL + Redis (Auth JWT + Refresh Rotation, AI Center BYOK + Token Optimizer, Strategy Engine SMC/ICT/CISD/FVG + 3 Mode Independen + Backtester, Risk Engine, Manual/Auto Lot, Single Active Trade Cycle Lock, MT5 Bridge).
- **`mt5-ea/`**: MetaTrader 5 Expert Advisor (`DBS_TRADE.mq5` + 7 modul `Include/*.mqh`) — pending `BUY_LIMIT`/`SELL_LIMIT` ONLY, HMAC-SHA256 signed, tanpa market-order fallback.
- **`branding/assets/`**: Referensi ikon resmi `DBS_TRADE_App_Icon_Reference.png`, skrip generator, dan seluruh hasil ekspor adaptive/legacy/splash.
- **`infrastructure/`**: Docker Compose (`postgres`, `redis`, `backend`, `worker`), skrip backup/restore PostgreSQL, dan skrip hardening firewall Windows VPS.
- **`docs/`**: Arsitektur, skema database, kontrak API + `openapi.json`, keamanan, spesifikasi Trade Cycle, panduan setup/deployment/VPS/MT5/BYOK, dan laporan validasi & known limitations.

## Aturan Keselamatan Inti
1. **Single Active Trade Cycle Lock** (persisten di PostgreSQL, non-disableable): 1 sinyal -> 1 pending limit order -> 1 posisi -> close terverifikasi dari MT5 -> lepas lock -> analisis baru.
2. **Hanya `BUY_LIMIT` / `SELL_LIMIT`**: Market order dinonaktifkan secara permanen.
3. **AI = Konfirmasi Saja**: Hanya dipanggil saat setup lokal valid dan lock `IDLE`. Gagal/timeout/budget habis -> `WAIT / NO TRADE`. Tidak pernah mengubah Manual Lot atau melewati Risk Engine.
4. **Fail-Closed**: Status broker tak pasti -> `ERROR_LOCKED`.
5. **Live Trading OFF secara default**: Wajib Demo forward test dan konfirmasi eksplisit sebelum mengaktifkan Live.
