# DBS TRADE — Validation Report, Acceptance Checklist & Known Limitations

Versi: 1.0 | Tanggal Pengujian: 2026-12-26

## 1. Ringkasan Verifikasi Otomatis yang Benar-Benar Dijalankan

| Kategori | Alat / Suite | Hasil | Cakupan |
|---|---|---|---|
| Migrasi Database | `alembic upgrade head -> downgrade base -> upgrade head` | **PASS** | 30 entitas ternormalisasi + partial unique index `uq_trade_cycles_active_account` |
| Backend Automated Tests | `pytest -v` (`tests/test_phase1..5`) | **18 / 18 PASS** | Auth/JWT/Refresh Rotation+Reuse, Encryption/Redaction, AI BYOK/Schema/Optimizer/Budget/Cache, SMC/ICT/CISD/FVG Non-Repainting, 3 Modes, Backtest, Manual/Auto Lot, Risk Engine, Single Active Cycle Lock, EA HMAC/Replay, Partial Fill, Disconnect/Restart Reconciliation, Static MQL5 Safety Audit |
| Linter & Security Lint | `ruff check app tests` | **PASS (0 errors)** | Style, imports, bugbear, bandit security checks |
| Static Type Check | `mypy app` | **PASS (0 errors, 70 files)** | Type safety seluruh modul backend |
| OpenAPI Contract | `app.openapi()` -> `docs/api/openapi.json` | **PASS (49 paths)** | Seluruh endpoint `/api/v1/*` terdokumentasi |
| Branding & Icon Assets | `branding/assets/generate_icons.py` + inspeksi visual | **PASS** | Adaptive foreground/background (safe zone 56/108), legacy mipmap `mdpi..xxxhdpi`, splash logo 512px |
| Android APK Build | `gradle assembleDebug assembleRelease` (AGP 8.7.3, JDK 17, SDK 35) | **PASS (86/86 tasks)** | `app-debug.apk` (19 MB, 23 icon entries) & `app-release-unsigned.apk` (13 MB, `lintVitalRelease` clean) |

---

## 2. Acceptance Criteria Checklist (Bagian 19)

| # | Kriteria Utama | Status Verifikasi | Bukti |
|---|---|---|---|
| 1 | Satu cycle aktif pada satu waktu | **TERUJI (Automated)** | Partial unique index DB + `test_single_active_trade_cycle_lock_blocks_ai_and_second_setup` |
| 2 | Tidak ada trade baru sebelum cycle lama selesai & diverifikasi MT5 | **TERUJI (Automated)** | `ValueError` saat close tanpa `broker_verified_closed=True` + `test_full_ea_lifecycle_partial_fill_dedup_and_reconciliation` |
| 3 | Hanya Buy Limit / Sell Limit | **TERUJI (Automated)** | Ditegakkan di Strategy Engine, AI Schema, Risk Engine, TradeCycleManager, MT5 Bridge, `OrderExecutor.mqh`, dan UI Android |
| 4 | Tidak ada market order fallback | **TERUJI (Automated)** | `BrokerValidator.mqh` + `test_mql5_ea_static_safety_audit` |
| 5 | Manual lot tidak pernah diubah AI | **TERUJI (Automated)** | `extra="forbid"` pada `AIDecisionResponse` + `test_manual_lot_rejects_invalid_step_without_silent_rounding` |
| 6 | AI hanya dipanggil pada setup baru valid saat lock tidak aktif | **TERUJI (Automated)** | `CountingApproveAIAdapter.calls == 1` saat locked di Phase 4 test |
| 7 | AI failure menghasilkan WAIT / NO TRADE | **TERUJI (Automated)** | Timeout, 429, malformed JSON, extra field, budget stop -> `AIDecisionEnum.WAIT` |
| 8 | Risk Engine selalu menjadi otoritas terakhir | **TERUJI (Automated)** | `RiskEngine.evaluate()` dijalankan sesudah AI tanpa bisa ditimpa |
| 9 | Sistem fail-closed saat status broker tidak diketahui | **TERUJI (Automated)** | `terminal_connected=False` & unmanaged position -> `ERROR_LOCKED` |
| 10 | Android bukan komponen wajib hidup untuk siklus berjalan | **TERARSITEKTUR** | Backend + VPS + MT5 EA beroperasi independen; SL/TP di broker |

---

## 3. Known Limitations & Pekerjaan Sebelum Live Trading

> [!WARNING]
> **Sistem ini BELUM diuji pada akun broker live maupun terminal MT5 Windows secara langsung** karena lingkungan pengembangan saat ini adalah Linux ARM64 tanpa akses terminal MT5 Windows, akun broker live, atau API key AI eksternal berbayar.

1. **Integrasi Live AI Provider**: Adapter HTTP untuk OpenAI, Gemini, Anthropic, DeepSeek, OpenRouter, dan Custom telah diimplementasikan sesuai kontrak API resmi, namun pengujian di lingkungan ini menggunakan mock adapter. Wajib jalankan `POST /api/v1/ai/test-connection` dan `POST /api/v1/ai/models/refresh` dengan BYOK API key asli Anda.
2. **Kompilasi MetaEditor & Demo Forward Test MT5**: `DBS_TRADE.mq5` dan 7 file `Include/*.mqh` telah diaudit secara statis, namun belum dikompilasi di MetaEditor Windows atau diuji pada akun Demo broker nyata. Wajib lakukan kompilasi di MetaEditor dan **Demo forward test minimal 2 minggu** sebelum mempertimbangkan akun Live.
3. **Inspeksi Launcher Android pada Perangkat Fisik**: Aset adaptive icon & legacy mipmap telah dibuat dari `DBS_TRADE_App_Icon_Reference.png` dan diperiksa pratinjau mask lingkarannya; tetap wajib memasang APK pada perangkat/emulator Android untuk memverifikasi tampilan akhir di launcher.
4. **PostgreSQL & Redis Production**: Migrasi Alembic dan partial unique index `uq_trade_cycles_active_account` telah dikonfigurasi untuk PostgreSQL 16 dan diverifikasi pada SQLite async lokal; wajib jalankan `alembic upgrade head` dan uji concurrency di instance PostgreSQL 16 staging sebelum produksi.
5. **News Filter Eksternal**: Field konfigurasi `news_filter_enabled` dan `news_filter_json` telah tersedia di Risk/Mode settings, namun belum terhubung ke feed kalender ekonomi pihak ketiga yang terverifikasi (sehingga default nonaktif agar tidak mengarang data berita).
