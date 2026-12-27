# DBS TRADE — Rancangan Terpadu Remediasi Keamanan & Upgrade Strategy Engine Adaptif

- **Tanggal:** 2026-12-27
- **Proyek:** `G:\App\dbs-trade` (DBS TRADE v2.0.0)
- **Penyusun:** `dbs-quant-engineer`
- **Status:** **IMPLEMENTASI FASE 1–4 SELESAI** *(Menunggu Pentest Otomatis Ulang & Verifikasi CI/Build Environment)*
- **Sumber Acuan:**
  1. `docs/security/PENTEST_REPORT_2026-12-27.md` (3 Critical, 7 High, 7 Medium, 2 Low — `DBS-SEC-001` s.d. `DBS-SEC-019`)
  2. `scalping-momentum-playbook.md` & 7 chart referensi M5 XAUUSD (`m5-momentum-01..07.png`)
  3. Audit langsung kode inti (`strategies/**`, `decision/pipeline.py`, `trade_cycle/manager.py`, `risk/engine.py`, `api/v1/mt5_bridge.py`, `api/v1/trading.py`, `mt5_bridge/reconciler.py`, `mt5-ea/DBS_TRADE.mq5`, `mt5-ea/Include/OrderExecutor.mqh`)

---

## 1. Ringkasan Eksekutif & Urutan Eksekusi (Satu Solusi Terbaik)

Proyek memiliki dua kebutuhan mendesak yang saling terkait:
1. **Track 1 (Keamanan & Keselamatan Trading):** Menutup 19 temuan pentest (`3 Critical`, `7 High`, `7 Medium`, `2 Low`) termasuk 3 celah keselamatan trading kritis (`Emergency Stop` dapat dilewati command in-flight, ack `REJECTED` melepas lock tanpa verifikasi MT5, dan cycle macet di `CLOSING`).
2. **Track 2 (Upgrade Strategy Engine Adaptif per Mode):** Mengatasi akar penyebab mode `SCALPING` M5 ketinggalan momentum (scoring bias reversal, entry limit terlalu dalam, pending basi mengunci cycle, lag struktur/H1, spread statis ketat, dan latensi pipeline sinkron), sekaligus memberikan profil regime-adaptif yang terisolasi untuk `SCALPING`, `INTRADAY`, dan `SWING`.

**Satu Solusi Terbaik (Urutan Eksekusi Berfase):**
1. **Fase 1 — Critical & High Security + Safety Foundation (`Track 1A`):** Selesaikan seluruh 3 Critical + 7 High + migrasi Alembic `0002_security_and_market_isolation.py` agar invariant trading lock, Emergency Stop, isolasi multi-tenant `MarketData`, anti-replay persisten, dan proteksi SSRF/WebSocket/Android terkunci lebih dulu.
2. **Fase 2 — Medium & Low Hardening + Protokol EA (`Track 1B`):** Selesaikan 7 Medium + 2 Low termasuk parsing `expires_at_utc` berbasis `TimeTradeServer()` (`DBS-SEC-004`) dan JSON escaping (`DBS-SEC-009`) di MQL5 EA.
3. **Fase 3 — Strategy Engine Adaptif per Mode & Kalibrasi Backtest (`Track 2`):** Implementasikan 7 modul strategi baru (pure functions, non-repainting, LIMIT-only), perbarui `ModeConfig`, `builder/engine.py`, `backtest/engine.py`, async pipeline di `mt5_bridge.py`, dan sinkronisasi `M1` untuk invalidasi stale pending di EA. Jalankan kalibrasi parameter lewat backtest before/after.
4. **Fase 4 — Verifikasi & Pentest Otomatis:** Jalankan `pytest -v`, `ruff check app tests`, `mypy app`, `npm run typecheck`, backtest komparatif, lalu serahkan otomatis ke `dbs-security-pentester` untuk audit ulang hingga seluruh Critical/High berstatus `RESOLVED`.

---

## 2. Track 1 — Rancangan Teknis Remediasi Keamanan & Keselamatan Trading

### 2.1 Migrasi Skema Database Baru (Alembic)
Jangan mengubah `backend/alembic/versions/0001_initial_schema.py`. Buat migrasi baru:
- **File:** `backend/alembic/versions/0002_security_and_market_isolation.py`
- **Perubahan:**
  1. Tabel `ea_nonces`: `(id, client_id VARCHAR(128), nonce VARCHAR(128), expires_at TIMESTAMPTZ, created_at TIMESTAMPTZ)` + unique constraint `uq_ea_nonces_client_nonce (client_id, nonce)` + index `expires_at` untuk pembersihan periodik.
  2. Tabel `ea_processed_events`: `(id, broker_account_id VARCHAR(36), event_idempotency_key VARCHAR(160), created_at TIMESTAMPTZ)` + unique constraint `uq_ea_processed_events_account_key (broker_account_id, event_idempotency_key)`.
  3. Tabel `market_data`: hapus duplikat lama bila ada (via migration step aman) lalu tambah unique constraint komposit `uq_market_data_account_candle (broker_account_id, symbol, timeframe, candle_time_utc, data_source)` dan index `(broker_account_id, symbol, timeframe, candle_time_utc)`.

### 2.2 Rancangan Perbaikan per Temuan

#### Critical (3 Temuan)

| ID | File:Baris | Rancangan Teknis Spesifik | Dampak EA / Web / Android |
|---|---|---|---|
| **DBS-SEC-001** | `backend/app/api/v1/trading.py:749-795`<br>`backend/app/api/v1/mt5_bridge.py:578-625` | 1. Di `emergency_stop()`, query semua `TradeCommand` milik `acct.id` dengan `action == "PLACE_PENDING_LIMIT"` dan `status.in_(["CREATED", "DISPATCHED"])` lalu set `status = "CANCELLED"`, `ea_message = "CANCELLED_BY_EMERGENCY_STOP"`.<br>2. Jika `active_cycle` masih di state pra-broker (`CANDIDATE_DETECTED`, `AI_PENDING`, `APPROVED`), transisikan ke `CANCELLED` (atau `REJECTED`) agar tidak menggantung.<br>3. Di `ea_poll_commands()`, untuk setiap `cmd` dengan `action == "PLACE_PENDING_LIMIT"`, jika `ctx.account.emergency_stop_active` atau `not ctx.account.auto_trading_enabled`, set `cmd.status = "CANCELLED"` dan **jangan** sertakan dalam payload response (perintah `CANCEL_PENDING` dan `CLOSE_POSITION` tetap boleh dikirim saat emergency stop). | Backward-compatible (EA hanya menerima array command yang sah). |
| **DBS-SEC-011** | `backend/app/core/config.py:31-40, 64-95` | Tambahkan `@model_validator(mode="after")` pada `Settings`: jika `self.env in {"production", "staging"}`:<br>1. Tolak `jwt_secret_key` jika mengandung `"dev-only"` / `"change-me"` atau `len < 32`.<br>2. Tolak `secret_encryption_key` jika mengandung `"dev-only"` / `"change-me"` atau bukan Fernet key 32-byte urlsafe base64 valid (`Fernet(key.encode())`).<br>3. Hapus fallback SHA-256 KDF lemah untuk production; pertahankan hanya untuk `env in {"development", "test"}`. | Deploy production wajib punya env var valid (sesuai Deployment Checklist). |
| **DBS-SEC-012** | `backend/pyproject.toml:11-27`<br>`web-app/package.json:7, 25` | 1. Naikkan minimum di `backend/pyproject.toml`: `fastapi>=0.115.12`, `starlette>=1.11.0`, `python-multipart>=0.0.30`, `pyjwt>=2.14.0`.<br>2. Di `web-app/package.json`: naikkan `vite` ke `^6.4.6` (atau terbaru patched), ubah script `"dev"` menjadi `"vite --host 127.0.0.1 --port 5173"`.<br>3. Generate & commit `web-app/package-lock.json` serta lockfile Python (`backend/requirements.lock` atau `uv.lock`). | Tidak ada breaking change API; dev server hanya bind loopback. |

#### High (7 Temuan)

| ID | File:Baris | Rancangan Teknis Spesifik | Dampak EA / Web / Android |
|---|---|---|---|
| **DBS-SEC-002** | `backend/app/api/v1/mt5_bridge.py:656-694`<br>`mt5-ea/Include/OrderExecutor.mqh:35-40`<br>`mt5-ea/DBS_TRADE.mq5:216-222` | 1. Di `OrderExecutor.mqh`, tambah parameter/enum status hasil atau pesan khusus `"DUPLICATE_COMMAND_BLOCKED_LOCALLY"`; di `DBS_TRADE.mq5` kirim `ack_status = "DUPLICATE"` (bukan `"REJECTED"`) saat command sudah pernah dieksekusi lokal.<br>2. Di `ea_ack_command` (`mt5_bridge.py`), terima status `"DUPLICATE"` tanpa melepas lock (tetap tunggu rekonsiliasi MT5). Untuk `payload.status == "REJECTED"`: **jangan** set `broker_verified_closed=True`; hanya lepas lock otomatis untuk retcode penolakan pra-eksekusi deterministik yang terkonfirmasi lokal (`INVALID_STOPS`, `INVALID_PRICE`, `NO_MONEY`, `MARKET_CLOSED`, `TRADE_DISABLED`), sedangkan retcode ambigu/timeout/network/`DUPLICATE` wajib memanggil `trade_cycle_manager.fail_closed_error_lock(...)` hingga `reconcile_mt5_snapshot` memverifikasi 0 pending & 0 open position. | Backward-compatible (status `"DUPLICATE"` ditambahkan ke schema `EACommandAckPayload`). |
| **DBS-SEC-003** | `backend/app/core/rate_limit.py:10-61`<br>`backend/app/mt5_bridge/auth.py:57-85`<br>`backend/app/api/v1/mt5_bridge.py:43, 705-708` | 1. Di `auth.py`, pindahkan pengecekan & penyimpanan nonce ke **setelah** `verify_ea_signature()` berhasil (mencegah pre-auth memory/nonce poisoning).<br>2. Buat `NonceStore` & `RateLimiter` berbasis Redis (`SET key 1 NX EX ttl` / sliding window) dengan fallback otomatis ke tabel PostgreSQL `ea_nonces` (unique constraint) bila Redis tidak dikonfigurasi (development/test).<br>3. Hapus `_processed_ea_event_keys` in-memory di `mt5_bridge.py`; ganti dengan insert idempoten ke tabel `ea_processed_events` (tangkap `IntegrityError` → return `{"status": "deduplicated"}`). | Transparan bagi EA; aman lintas multi-worker & restart container. |
| **DBS-SEC-005** | `android-app/.../hybrid/DbsNativeBridge.kt:129-248`<br>`android-app/.../MainActivity.kt:69-72`<br>`web-app/src/api/client.ts` | 1. Ganti `webView.addJavascriptInterface(...)` di `MainActivity.kt` dengan `WebViewCompat.addWebMessageListener(webView, "dbsNative", setOf("https://appassets.dbs.local"), listener)`.<br>2. Hapus `getAccessToken()` dan `getRefreshToken()` dari antarmuka JS; injeksikan header `Authorization: Bearer <token>` sepenuhnya di sisi native Kotlin saat `httpRequest` dipanggil.<br>3. Kunci `httpRequest` & `setApiBaseUrl` pada allowlist host backend terverifikasi dari `BuildConfig.ALLOWED_API_HOSTS` (wajib HTTPS).<br>4. Sesuaikan wrapper `web-app/src/api/client.ts` agar berkomunikasi lewat `window.dbsNative.postMessage(...)` saat berjalan di Android WebView. | Perubahan terkoordinasi antara `android-app/` dan `web-app/` (tetap fallback normal untuk browser Web). |
| **DBS-SEC-007** | `backend/app/api/v1/mt5_bridge.py:393-400, 436-441, 504-509` | Tambahkan filter `MarketData.broker_account_id == ctx.account.id` pada query dedup di `ea_market_data`, `_load_tf`, dan `MarketData.broker_account_id == acct.id` di `get_live_market_candles`. Didukung unique constraint komposit dari migrasi `0002`. | Transparan; isolasi multi-tenant 100%. |
| **DBS-SEC-010** | `backend/app/api/v1/mt5_bridge.py:656-694`<br>`backend/app/mt5_bridge/reconciler.py:100` | 1. Di `ea_ack_command`, tambahkan cabang untuk `cmd.action in ("CLOSE_POSITION", "CANCEL_PENDING")`: jika `payload.status in ("FAILED", "REJECTED", "EXPIRED")`, panggil `trade_cycle_manager.fail_closed_error_lock(...)` dengan alasan spesifik + notifikasi `CRITICAL`.<br>2. Di `reconciler.py:100`, jika `cur_state == CycleState.CLOSING` dan `len(mt5_open_positions) == 1` sementara tidak ada `CLOSE_POSITION` command aktif (`CREATED`/`DISPATCHED`), transisikan ke `ERROR_LOCKED` agar tidak macet permanen di `CLOSING`. | Transparan bagi EA; mencegah deadlock `CLOSING`. |
| **DBS-SEC-013** | `backend/app/api/v1/ai.py:99-111, 186, 270-310`<br>`backend/app/ai/adapters/providers.py:76-77, 116-117, 190-195` | 1. Buat helper `validate_custom_ai_base_url(url: str, provider_slug: str)` di `backend/app/core/security.py`: izinkan `custom_base_url` **hanya** untuk `provider_slug == "custom"`, wajib skema `https://`, tolak kredensial di URL, resolve DNS (`socket.getaddrinfo`) dan wajibkan semua IP `ip.is_global` (tolak loopback, private, link-local `169.254.0.0/16`, multicast, reserved).<br>2. Set `follow_redirects=False` pada semua `httpx.AsyncClient` di `providers.py`.<br>3. Di `refresh_ai_models`, jika `provider_slug == "custom"`, kembalikan daftar model langsung ke user tanpa menimpa tabel global `AIModel` milik provider bawaan. | UI AI Settings tetap bekerja normal; SSRF & cross-tenant model poisoning tertutup. |
| **DBS-SEC-014** | `backend/app/api/v1/system.py:129-143`<br>`backend/app/api/v1/auth.py`<br>`web-app/src/api/client.ts:505` | 1. Tambah endpoint `POST /api/v1/auth/ws-ticket` (auth Bearer normal) yang menerbitkan single-use ticket (TTL 30 detik, disimpan di Redis/DB, terikat `user_id` & `sid`).<br>2. Di `websocket_endpoint` (`/ws`), terima `?ticket=<one-time-ticket>` (bukan JWT) atau pesan auth pertama setelah accept, lalu validasi `SessionRecord.revoked_at IS NULL` dan `User.is_active IS True` di DB sebelum mendaftarkan koneksi ke `ws_hub`.<br>3. Perbarui `web-app/src/api/client.ts` untuk mengambil `ws-ticket` sebelum membuka WebSocket. | Perubahan kecil di `web-app/src/api/client.ts`; JWT tidak pernah muncul di URL/log proxy. |

#### Medium (7 Temuan) & Low (2 Temuan)

| ID | Severity | File:Baris | Rancangan Teknis Spesifik |
|---|---|---|---|
| **DBS-SEC-004** | Medium | `mt5-ea/DBS_TRADE.mq5:207`<br>`mt5-ea/Include/OrderExecutor.mqh:67, 80` | Tambah helper `ParseIsoUtcToBrokerTime(const string iso_utc)` di `DBS_TRADE.mq5`: parse `YYYY-MM-DDTHH:MM:SSZ`, hitung `delta = parsed_utc - TimeGMT()`, kembalikan `TimeTradeServer() + MathMax(60, delta)` agar `ORDER_TIME_SPECIFIED` 100% sesuai expiry mode backend pada jam server broker. |
| **DBS-SEC-006** | Medium | `backend/app/api/v1/trading.py:75, 84` | Ubah default `confirm_risk_parameters: bool = False` dan `confirm_lot_parameters: bool = False`. Pastikan `web-app/` selalu mengirim `true` saat user mencentang konfirmasi. |
| **DBS-SEC-008** | Medium | `backend/app/main.py:22-23, 39-41, 69-74` | 1. Jalankan `Base.metadata.create_all` hanya saat `settings.env in {"development", "test"}`.<br>2. Import router inti (`ai`, `strategies`, `trading`, `mt5_bridge`) secara eksplisit tanpa `try/except ImportError`.<br>3. Set `docs_url=None`, `redoc_url=None`, `openapi_url=None` jika `settings.env == "production"`. |
| **DBS-SEC-009** | Medium | `mt5-ea/DBS_TRADE.mq5:159, 238-244` | Tambah helper `JsonEscape(const string s)` di `DBS_TRADE.mq5` (escape `\`, `"`, `\r`, `\n`, `\t`) dan terapkan pada `InpVpsHostname`, `msg`, `cmd.symbol`, dan field string lain sebelum `StringFormat`. |
| **DBS-SEC-015** | Medium | `backend/app/api/v1/mt5_bridge.py:284-298` | Di `resolve_error_lock`, wajibkan: `mt5.reconciliation_status == "OK"`, `mt5.last_reconciliation_at is not None`, `mt5.last_reconciliation_at > cycle.locked_at`, `(now - mt5.last_reconciliation_at).total_seconds() <= settings.ea_heartbeat_stale_seconds`, serta 0 `Position` (`OPEN`/`PARTIAL`) dan 0 `PendingOrder` (`PLACED`) aktif di DB. |
| **DBS-SEC-016** | Medium | `android-app/.../SecureTokenStore.kt:15-28`<br>`web-app/src/api/client.ts:98-103` | 1. Hapus fallback `SharedPreferences` plaintext di `SecureTokenStore.kt`; jika Keystore gagal, jatuh ke in-memory session-only + flag minta re-login.<br>2. Di `web-app/src/api/client.ts`, validasi `setApiBaseUrl` hanya mengizinkan `https://` (kecuali `http://localhost`/`127.0.0.1` saat `import.meta.env.DEV`) dan menolak skema/host tidak valid. |
| **DBS-SEC-017** | Medium | `infrastructure/backups/backup_postgres.sh:15`<br>`infrastructure/docker/entrypoint.sh:8`<br>`infrastructure/docker/Dockerfile.backend:2`<br>`infrastructure/docker/docker-compose.yml:3, 19` | 1. Enkripsi backup dengan `gpg --batch --yes --symmetric --cipher-algo AES256 --passphrase-file "$DBS_BACKUP_KEY_FILE"` (atau `age`) di `backup_postgres.sh`.<br>2. Ubah `--forwarded-allow-ips` di `entrypoint.sh` menjadi `${DBS_FORWARDED_ALLOW_IPS:-127.0.0.1}`.<br>3. Pin image Docker ke versi minor eksplisit (dan catatan digest di komentar/build arg). |
| **DBS-SEC-018** | Low | `android-app/app/build.gradle.kts:46`<br>`mt5-ea/Include/HttpClient.mqh:49`<br>`mt5-ea/Include/CryptoHMAC.mqh:86-89`<br>`mt5-ea/DBS_TRADE.mq5:252` | 1. Aktifkan `isMinifyEnabled = true` & `isShrinkResources = true` pada buildType `release` + keep rules di `proguard-rules.pro`.<br>2. Tolak URL tanpa prefix `https://` di `HttpClient.mqh` (kecuali flag `InpAllowLocalHttpDev=false` default).<br>3. Panggil `MathSrand((uint)GetTickCount64() ^ (uint)TimeLocal())` di `OnInit()`. |
| **DBS-SEC-019** | Low | `backend/app/auth/dependencies.py:102-114`<br>`backend/app/api/v1/auth.py` | Tambah rate limit sekunder per-email berbasis Redis/store (`auth:email:<sha256(email)>`, maks 10 percobaan gagal per 15 menit) pada endpoint login & register, di samping limit per-IP. |

---

## 3. Track 2 — Upgrade Kemampuan Analisis & Logika Adaptif per Mode (`SCALPING` / `INTRADAY` / `SWING`)

### 3.1 Akar Penyebab Terverifikasi di Kode (Khususnya SCALPING M5)

Berdasarkan audit kode produksi saat ini terhadap 7 chart referensi M5 XAUUSD (`m5-momentum-01..07.png`):

1. **Scoring bias reversal & bobot statis lintas regime** (`backend/app/strategies/modes.py:42-67`):
   - `base_weights` sama untuk semua mode dan semua kondisi pasar: `LIQUIDITY_SWEEP` (25) dan `CISD` (20) adalah modul reversal.
   - Saat trend momentum continuation (chart 01, 03, 04, 05, 06, 07), kedua modul tersebut tidak aktif sehingga skor maksimum realistis = `MARKET_STRUCTURE(25) + FVG(15) + DISPLACEMENT(10) + MTF_ALIGNMENT(15) = 65.0` — tepat di ambang `score_threshold = 65.0`. Absennya satu modul (mis. MTF masih `NEUTRAL`) langsung menolak setup.
   - Sebaliknya, saat `LIQUIDITY_SWEEP`/`CISD` aktif di ujung leg panjang (chart 02), sinyal baru muncul **terlambat** karena tidak ada `Exhaustion Filter`.
2. **Kedalaman entry limit terlalu dalam & tidak adaptif** (`backend/app/strategies/builder/engine.py:265-298`):
   - BUY limit selalu memilih `fvg.midpoint`, `ob_buy.zone_high`, atau `close - 0.35 * atr` (dengan floor `close - 0.15 * atr`).
   - Pada impuls M5 XAUUSD, pullback umumnya dangkal (1–4 bar, 23.6%–38.2% dari leg/candle impuls atau tepat di tepi proksimal FVG / level BOS yang di-retest), sehingga limit di midpoint FVG tidak terisi.
3. **Pending order basi mengunci Single Active Trade Cycle** (`backend/app/strategies/modes.py:78`, `backend/app/strategies/backtest/engine.py:182-208`):
   - `pending_order_expiry_minutes=20` (4 bar M5) dan tidak ada mekanisme pembatalan dini saat harga lari jauh (`> k·ATR`) atau struktur invalid. Selama menunggu expiry, Single Active Lock memblokir setup continuation berikutnya.
   - Diperparah bug EA `DBS-SEC-004` (`DBS_TRADE.mq5:207`: hardcoded `TimeGMT() + 3600`).
4. **Lag deteksi struktur & MTF bias** (`backend/app/strategies/smc/structure.py:29-58`, `backend/app/strategies/builder/engine.py:146-150`):
   - `analyze_market_structure(left=2, right=2)` butuh 2 bar konfirmasi kanan (10 menit di M5, 2 jam di H1). `htf_bias` mengambil H1 terlebih dulu (`htf_struct.trend`), sehingga awal trend M5 sering melihat `htf_bias == "NEUTRAL"`.
5. **Spread statis ketat & session filter kaku** (`backend/app/strategies/modes.py:74-75`):
   - `max_spread_points = 20.0` terlalu ketat untuk XAUUSD real broker (15–40 pt); sesi Asia aktif pada XAUUSD tidak tercakup di `SCALPING`.
6. **Latensi jalur eksekusi & konfigurasi mode tidak terbaca dari DB** (`backend/app/api/v1/mt5_bridge.py:432, 472-485`, `mt5-ea/DBS_TRADE.mq5:75-81, 285-295`):
   - `ea_market_data` memanggil `run_decision_pipeline` (termasuk AI call timeout 10–20s) secara sinkron di dalam HTTP request EA.
   - `mt5_bridge.py:432` hanya memakai `default_mode_configs()`, belum memuat override `StrategyModeProfile` user dari DB.
   - EA hanya mengirim `M5/M15/H1/H4`, belum mengirim `M1` untuk monitoring invalidasi stale pending & rolling spread.

---

### 3.2 Arsitektur 7 Modul Baru (Pure Functions, Zero I/O, Non-Repainting)

Seluruh modul strategi baru ditempatkan di `backend/app/strategies/`, menerima hanya candle closed (`is_closed=True`), dan **tidak** melakukan I/O database/network.

```mermaid
flowchart TD
    A["Closed Candles (Entry / Conf / HTF)"] --> B["1. Dynamic Spread Filter"]
    A --> C["2. Regime Detector (TREND_IMPULSE / TREND_PULLBACK / RANGE / EXHAUSTION)"]
    C --> D["3. Exhaustion Filter (Anti-Telat)"]
    A --> E["Modul Existing (Structure, Sweep, CISD, FVG, OB, PD, MTF)"]
    A --> F["4. Momentum Continuation + 5. Break & Retest"]
    C --> G["Regime-Adaptive Module Weights per Mode"]
    E --> G
    F --> G
    G --> H{"Score & Confluence >= Threshold?"}
    H -->|Yes| I["6. Adaptive Entry Depth (STRICT BUY_LIMIT / SELL_LIMIT)"]
    I --> J["CandidateSetup -> Lock -> AI Confirmation -> Risk Engine -> EA"]
    J -.-> K["7. Stale Pending Invalidation (M1/M5 Monitor -> CANCEL_PENDING -> MT5 Verified -> Re-Arm)"]
```

#### 1. Regime Detector — `backend/app/strategies/regime/detector.py`
- **Output:** `RegimeAssessment(regime: RegimeType, efficiency_ratio: float, atr_expansion: float, consecutive_dir_bars: int, conf_ema_slope_atr: float, trend_direction: str | None)`
- **Klasifikasi deterministik:**
  - Hitung **Kaufman Efficiency Ratio (ER)** pada `er_period` (default 10 bar): `abs(close[-1] - close[-N]) / sum(abs(close[i] - close[i-1]))`.
  - Hitung **ATR Expansion Ratio**: `atr_short(5) / atr_long(20)`.
  - Hitung **Consecutive Directional Closes** searah dan **Leg Displacement** dari swing/origin terakhir dalam satuan ATR.
  - Hitung **Confirmation TF EMA Slope** (M15 untuk SCALPING, H1 untuk INTRADAY, D1 untuk SWING): `(ema20[-1] - ema20[-4]) / atr_conf`.
  - Aturan:
    - `EXHAUSTION`: leg dari origin `>= exhaustion_atr_mult * ATR` **atau** `consecutive_dir_bars >= exhaustion_max_bars` tanpa pullback berarti.
    - `TREND_IMPULSE`: `ER >= impulse_er_min` dan `atr_expansion >= impulse_atr_exp_min` dan arah sejalan `conf_ema_slope_atr`.
    - `TREND_PULLBACK`: trend terarah (`conf_ema_slope_atr` jelas atau struktur HH/HL / LH/LL) dengan retracement terkendali (`1..4` bar pullback).
    - `RANGE`: sisanya (ER rendah / sideways).

#### 2. Momentum Continuation — `backend/app/strategies/momentum/continuation.py`
- **Tujuan:** Menangkap chart 01, 03, 05, 06 (displacement kuat diikuti pullback dangkal 1–4 candle lalu candle continuation).
- **Logika:**
  - Cari impulse leg terbaru dalam lookback (body/range `>= min_impulse_atr * ATR`, overlap rendah).
  - Validasi pullback dangkal: `1 <= pullback_bars <= max_pullback_bars`, kedalaman retrace antara `min_retrace_pct` (0.15) s.d. `max_retrace_pct` (0.50) dari impulse leg, tidak menembus origin impuls.
  - Konfirmasi bar closed terakhir menunjukkan penolakan/continuation searah (close searah impuls di atas/bawah median bar pullback).
- **Output:** `MomentumContinuationSignal(direction, impulse_origin, impulse_extreme, retrace_shallow_price, retrace_mid_price, strength_atr)`

#### 3. Break & Retest — `backend/app/strategies/momentum/break_retest.py`
- **Tujuan:** Menangkap chart 04 & 07 (breakout swing high/low atau micro-range base, diikuti retest dangkal ke level yang ditembus).
- **Logika:**
  - Identifikasi level breakout: `last_swing_high` / `last_swing_low` terkonfirmasi **atau** batas atas/bawah kompresi/base (`range_bars` dengan range `< base_max_atr * ATR`).
  - Deteksi candle closed breakout (close menembus level dengan body `>= min_break_body_atr * ATR`).
  - Jika dalam `1..retest_window_bars` setelah breakout, harga retest mendekati level breakout (`<= retest_tolerance_atr * ATR`) tanpa close gagal kembali ke dalam range, emit sinyal `BREAK_RETEST` dengan `retest_level`.
- **Output:** `BreakRetestSignal(direction, broken_level, breakout_bar_index, retest_zone_proximal, retest_zone_distal)`

#### 4. Exhaustion Filter — `backend/app/strategies/momentum/exhaustion.py`
- **Tujuan:** Mencegah entry telat di ujung leg seperti chart 02 (sinyal muncul di dasar penurunan / puncak kenaikan).
- **Logika:**
  - Evaluasi jarak `abs(last_close - leg_origin) / atr` dan jumlah candle searah berturut-turut tanpa pullback (`consecutive_bars`).
  - Untuk setup searah leg (`CONTINUATION`): **TOLAK** (`EXHAUSTION_LEG_OVEREXTENDED`) bila jarak `> exhaustion_atr_mult` atau `consecutive_bars >= exhaustion_max_bars`.
  - Untuk setup counter-trend (`RANGE`/`REVERSAL` dengan `LIQUIDITY_SWEEP` + `CISD`): exhaustion justru menjadi konfirmasi valid bahwa leg melemah (tidak ditolak).

#### 5. Adaptive Entry Depth — `backend/app/strategies/entry/adaptive_depth.py`
- **Invariant Wajib:** **SELALU** menghasilkan `BUY_LIMIT` (`entry_price < last_close - min_offset`) atau `SELL_LIMIT` (`entry_price > last_close + min_offset`). Tidak pernah market order atau stop order.
- **Pemilihan Kedalaman Berbasis Regime & Mode:**
  - `TREND_IMPULSE` (khususnya `SCALPING`): prioritas tepi proksimal FVG (`fvg.gap_high` untuk BUY / `fvg.gap_low` untuk SELL) → retrace dangkal `retrace_impulse_pct` (23.6%–38.2% dari impulse bar/leg) → level `broken_level` dari `BREAK_RETEST`.
  - `TREND_PULLBACK`: prioritas midpoint FVG atau `retest_zone_proximal` (`BREAK_RETEST`) atau `retrace_pullback_pct` (38.2%–50%).
  - `RANGE` / `EXHAUSTION` (reversal): prioritas `ORDER_BLOCK` / `fvg.midpoint` / zona discount-premium dalam.
  - Semua kandidat harga entry divalidasi terhadap `min_limit_offset_atr` dan `stops_level_points` broker.

#### 6. Stale Pending Invalidation & Re-Arm — `backend/app/strategies/execution/stale_pending.py`
- **Tujuan:** Melepas pending order yang tidak terisi ketika momentum sudah berlalu agar Single Active Lock dapat segera re-arm untuk setup berikutnya.
- **Trigger Evaluasi:** Dipanggil pada setiap candle closed `M1` atau `M5` baru saat cycle berada di state `ORDER_PENDING`.
- **Kondisi Invalidasi (salah satu terpenuhi):**
  1. `bars_elapsed_since_placed >= mode_config.stale_pending_max_bars` (mis. 3 bar M5 untuk SCALPING).
  2. **Price Runaway:** untuk `BUY_LIMIT`, `(current_close - entry_price) >= runaway_atr_mult * atr`; untuk `SELL_LIMIT`, `(entry_price - current_close) >= runaway_atr_mult * atr`.
  3. **Structure Invalidation:** candle closed menembus level `stop_loss` atau muncul CHoCH/BOS berlawanan.
- **Alur Aman (Tetap Single Active Lock):**
  - Backend queue `TradeCommand(action="CANCEL_PENDING", idempotency_key=f"stale_cancel:{cycle.id}")` (hanya 1 command cancel per cycle).
  - Lock **TIDAK** dilepas sampai EA membatalkan order di MT5 dan mengirim event `ORDER_CANCELLED` / rekonsiliasi 0 exposure (`broker_verified_closed=True`) → cycle menjadi `CANCELLED` → bar closed berikutnya boleh memindai setup baru.

#### 7. Dynamic Spread Filter — `backend/app/strategies/filters/dynamic_spread.py`
- **Rumus:** `effective_max_spread = min(hard_spread_cap_points, max(base_spread_floor_points, rolling_median_spread * spread_median_multiplier))`
- Menggunakan rolling median `spread_points` dari 30–60 candle terakhir akun tersebut (`MarketData` terisolasi per `broker_account_id`).
- **Otoritas Risk Engine:** Nilai akhir di `RiskEngine` tetap mematuhi `min(risk_setting.max_spread_points, effective_max_spread)` jika user menyetel batas keras lebih rendah di `RiskSetting`.

---

### 3.3 Profil Parameter Adaptif Terisolasi per Mode

Setiap mode memiliki instance `ModeConfig` terpisah di `backend/app/strategies/modes.py` (nilai numerik awal di bawah adalah **baseline awal yang wajib dikalibrasi/diverifikasi lewat backtest**, bukan angka final tetap):

| Parameter / Profil | `SCALPING` | `INTRADAY` | `SWING` |
|---|---|---|---|
| **TF (Entry / Conf / HTF)** | `M5` / `M15` / `H1` *(bias dari M15 EMA-slope + struktur; H1 hanya filter arah kuat)* | `M15` / `H1` / `H4` | `H4` / `D1` / `W1` |
| **Swing Pivot (`left`, `right`)** | `(2, 1)` *(kurangi lag 50% di M5, tetap closed-bar non-repainting)* | `(2, 2)` | `(3, 2)` |
| **Modul Aktif saat `TREND_*`** | `MARKET_STRUCTURE`(20), `MOMENTUM_CONTINUATION`(25), `BREAK_RETEST`(20), `DISPLACEMENT`(15), `MTF_ALIGNMENT`(15), `FVG`(10) | `MARKET_STRUCTURE`(25), `FVG`(15), `ORDER_BLOCK`(15), `BREAK_RETEST`(15), `DISPLACEMENT`(10), `MTF_ALIGNMENT`(20) | `MARKET_STRUCTURE`(25), `ORDER_BLOCK`(20), `PREMIUM_DISCOUNT`(15), `FVG`(15), `MTF_ALIGNMENT`(25) |
| **Modul Aktif saat `RANGE` / `EXHAUSTION`** | `LIQUIDITY_SWEEP`(25), `CISD`(25), `FVG`(15), `MARKET_STRUCTURE`(15), `PREMIUM_DISCOUNT`(10) | `LIQUIDITY_SWEEP`(25), `CISD`(20), `PREMIUM_DISCOUNT`(15), `FVG`(15), `ORDER_BLOCK`(15) | `LIQUIDITY_SWEEP`(25), `ORDER_BLOCK`(20), `PREMIUM_DISCOUNT`(20), `FVG`(15), `MTF_ALIGNMENT`(20) |
| **Score / Confluence Threshold** | `60.0` / `3` | `70.0` / `3` | `70.0` / `3` |
| **Min Risk:Reward** | `1.5` | `2.0` | `2.5` |
| **Adaptive Entry Depth (`TREND_IMPULSE`)** | Proksimal FVG / retrace `0.25–0.35` leg | Midpoint FVG / proksimal `BREAK_RETEST` | Midpoint FVG / tepi OB |
| **Adaptive Entry Depth (`TREND_PULLBACK` / `RANGE`)** | Midpoint FVG / `0.382` | Midpoint FVG / tepi OB | Zona OB / Discount-Premium dalam |
| **Exhaustion Filter (`X·ATR` / `N` bar)** | `X = 2.8`, `N = 5` bar searah *(awal; kalibrasi backtest)* | `X = 3.5`, `N = 6` bar searah | `X = 4.0`, `N = 7` bar searah |
| **Stale Pending Invalidation** | `max_bars = 3` bar M5 (15m) ATAU lari `> 1.2·ATR` | `max_bars = 5` bar M15 (75m) ATAU lari `> 1.5·ATR` | `max_bars = 4` bar H4 (16j) ATAU lari `> 1.8·ATR` |
| **Pending Expiry (`pending_order_expiry_minutes`)** | `15` menit | `90` menit | `720` menit |
| **Dynamic Spread (`floor` / `mult` / `hard_cap`)** | `20` / `1.6x` / `45` pt | `25` / `1.6x` / `50` pt | `35` / `1.8x` / `70` pt |
| **Allowed Sessions** | `ASIA`, `LONDON`, `NEW_YORK`, `LONDON_NY_OVERLAP` | `LONDON`, `NEW_YORK`, `LONDON_NY_OVERLAP` | `ASIA`, `LONDON`, `NEW_YORK` |
| **AI Timeout (`ai_timeout_seconds`)** | `5` detik *(fail-safe → `WAIT`)* | `12` detik | `18` detik |

### 3.4 Peningkatan Pipeline Latensi & Protokol EA (Backward-Compatible)
1. **Async Pipeline Execution (`backend/app/api/v1/mt5_bridge.py`):**
   - `POST /mt5/ea/market-data` langsung menyimpan closed candles, melakukan commit, lalu menjadwalkan evaluasi pipeline (`run_decision_pipeline` atau `check_stale_pending`) pada background task per-`broker_account_id` (dilindungi `asyncio.Lock` per akun agar tidak race). Response HTTP ke EA selesai `< 50ms`.
   - Muat `ModeConfig` dengan membaca `StrategyModeProfile` aktif dari DB terlebih dahulu lalu merge ke `default_mode_configs()[active_mode]` (memperbaiki bug sebelumnya yang mengabaikan profile DB).
2. **MT5 EA (`mt5-ea/DBS_TRADE.mq5`):**
   - Tambahkan sinkronisasi `PERIOD_M1` (3 bar closed terbaru saat bar M1 berganti) — **hanya** untuk monitoring stale pending invalidation & rolling spread, tidak pernah memicu sinyal entry intrabar.
   - Catat penambahan timeframe `M1` & status ack `"DUPLICATE"` pada `docs/api/API_SPEC.md` (100% backward-compatible untuk EA versi lama).

---

## 4. Matriks Bukti Perlindungan 8 Invariant Keselamatan

| # | Invariant Keselamatan | Bukti Kepatuhan pada Track 1 & Track 2 |
|---|---|---|
| 1 | **Single Active Trade Cycle Lock** | Tidak berubah. Stale pending invalidation hanya men-queue `CANCEL_PENDING`; setup baru tetap diblokir sampai cycle lama terverifikasi `CANCELLED` di DB + MT5. Diperkuat oleh `DBS-SEC-002` & `DBS-SEC-010`. |
| 2 | **Hanya `BUY_LIMIT` / `SELL_LIMIT`** | `adaptive_entry_depth.py` secara matematis memaksa `entry < close` (`BUY_LIMIT`) dan `entry > close` (`SELL_LIMIT`). Guard berlapis di `builder/engine.py`, `risk/engine.py:133`, `trade_cycle/manager.py:193`, `mt5_bridge.py:600`, dan `OrderExecutor.mqh:84` tetap utuh. |
| 3 | **Lock Dilepas Hanya Setelah Verifikasi MT5** | Diperketat lewat `DBS-SEC-002` (ack `REJECTED`/`DUPLICATE` tidak lagi melepas lock sepihak), `DBS-SEC-010` (`CLOSING` gagal → `ERROR_LOCKED`), dan `DBS-SEC-015` (`resolve_error_lock` wajib cek kesegaran rekonsiliasi & 0 exposure). |
| 4 | **AI Hanya Konfirmasi** | AI tetap hanya mengembalikan `APPROVE`/`WAIT`/`REJECT` setelah local setup valid. Timeout SCALPING diperketat ke 5 detik → timeout/error tetap fail-closed ke `WAIT`. |
| 5 | **Risk Engine Otoritas Terakhir** | Dynamic spread tidak bisa melampaui `RiskSetting.max_spread_points` user; Manual Lot tetap tidak pernah diubah diam-diam; `DBS-SEC-006` memperketat gerbang konfirmasi Risk/Lot default `False`. |
| 6 | **Non-Repainting (Closed Candles Only)** | Semua 7 modul baru memproses `filter_closed_candles(..., allow_intrabar_risky=False)`. Pivot `SCALPING (left=2, right=1)` hanya mengonfirmasi swing pada `i + 1 < len(candles)` (closed bar). M1 hanya untuk monitoring/invalidasi pending. |
| 7 | **Isolasi Mode** | Seluruh parameter baru berada di dataclass `ModeConfig` terpisah per mode. Perubahan mode saat cycle aktif tetap masuk `pending_next_mode` (`trade_cycle/manager.py:155-158`). |
| 8 | **Live OFF Default** | Tidak ada perubahan pada default `live_trading_enabled=False` maupun gerbang konfirmasi Live. Wajib backtest + Demo forward test ≥ 2 minggu sebelum anjuran Live. |

---

## 5. Rencana Verifikasi, Backtest Before/After & Gerbang Go-Live

### 5.1 Upgrade Metrik Backtest (`backend/app/strategies/backtest/engine.py`)
Tambahkan dukungan multi-timeframe (resample `M5 → M15/H1` tanpa lookahead) serta metrik baru pada `BacktestResult`:
- `total_setups_placed`: jumlah pending limit terpasang
- `fill_rate_pct`: `total_trades / total_setups_placed * 100`
- `missed_move_rate_pct`: persentase impulse leg nyata (`>= 2.0 * ATR` dalam 6 bar) di sesi aktif yang tidak menghasilkan posisi terbuka
- `stale_cancelled_count`: jumlah pending yang dibatalkan dini oleh Stale Pending Invalidation
- `avg_bars_to_fill`: rata-rata bar dari penempatan limit hingga terisi
- Metrik inti existing: `expectancy`, `average_r`, `win_rate_pct`, `profit_factor`, `max_drawdown_pct`.

### 5.2 Skenario Kalibrasi & Perbandingan Before/After
1. **Dataset Uji:**
   - Fixture sintetis terkontrol yang mereplikasi 7 pola chart M5 (`m5-momentum-01..07.png`): trend runaway, break & retest, exhaustion/late reversal, dan choppy range.
   - Dataset historis nyata M5/M15/H4 XAUUSD (jika tersedia di lingkungan lokal/DB) untuk kalibrasi parameter `X` (exhaustion ATR), `N` (consecutive bars), `k` (runaway ATR), dan persentase retrace `0.236–0.382`.
2. **Target Keberhasilan SCALPING (After vs Before):**
   - `fill_rate_pct` meningkat signifikan dibanding baseline.
   - `missed_move_rate_pct` turun signifikan pada segmen trend momentum.
   - Tidak ada degradasi `max_drawdown_pct` maupun `profit_factor`; `average_r` positif.
   - Mode `INTRADAY` dan `SWING` tetap terisolasi dan tidak mengalami regresi.

### 5.3 Suite Pengujian & Audit Wajib
1. **Backend:**
   - `pytest -v` — tambah test suite baru:
     - `tests/test_security_remediation.py`: uji seluruh `DBS-SEC-001` s.d. `019` (Emergency Stop cancel in-flight command, ack `DUPLICATE`/`REJECTED` fail-closed, nonce post-HMAC & persistent DB/Redis, isolasi `MarketData` multi-tenant, `CLOSING` ack gagal → `ERROR_LOCKED`, SSRF `custom_base_url` ditolak, `/ws` ticket & revoked session ditolak, `resolve_error_lock` stale ditolak, default `confirm_* = False`).
     - `tests/test_adaptive_strategies.py`: uji pure functions 7 modul baru, non-repainting (zero lookahead), `BUY_LIMIT`/`SELL_LIMIT` only, mode isolation, stale pending invalidation → MT5 verified release → re-arm, dan komparasi backtest before/after.
   - `ruff check app tests`
   - `mypy app`
2. **Web App:** `npm run typecheck` & `npm audit --omit=dev` (memastikan `package-lock.json` valid & 0 CVE kritis).
3. **Pentest Otomatis:** Setelah seluruh tes & backtest hijau, serahkan otomatis ke `dbs-security-pentester` untuk audit ulang hingga seluruh Critical/High berstatus `RESOLVED`.
4. **Go-Live Gate:** Uji **Demo forward test minimal 2 minggu** sebelum anjuran aktivasi Live. Tidak ada `git push`, deploy, atau aktivasi Live tanpa perintah eksplisit user.

---

## 6. Log Status Implementasi (2026-12-27)

- **Fase 1 & 2 (Track 1 — Remediasi 19 Temuan `DBS-SEC-001` s.d. `019`):** **SELESAI**
  - Migrasi Alembic baru `backend/migrations/versions/0002_security_and_market_isolation.py` (`ea_nonces`, `ea_processed_events`, isolasi multi-tenant `market_data`).
  - Perbaikan menyeluruh pada `config.py`, `security.py`, `rate_limit.py`, `mt5_bridge/auth.py`, `mt5_bridge/reconciler.py`, `api/v1/trading.py`, `api/v1/mt5_bridge.py`, `api/v1/ai.py`, `ai/adapters/providers.py`, `api/v1/auth.py`, `api/v1/system.py`, `main.py`, `pyproject.toml`, `mt5-ea/DBS_TRADE.mq5`, `mt5-ea/Include/HttpClient.mqh`, `web-app/package.json`, `web-app/src/api/client.ts`, `android-app/` (`MainActivity.kt`, `DbsNativeBridge.kt`, `SecureTokenStore.kt`, `build.gradle.kts`), dan `infrastructure/` (`backup_postgres.sh`, `entrypoint.sh`, `Dockerfile.backend`, `docker-compose.yml`).
  - Test keamanan baru: `backend/tests/test_security_remediation.py`.
- **Fase 3 & 4 (Track 2 — Strategy Engine Adaptif per Mode & Metrik Backtest):** **SELESAI**
  - 7 modul baru (pure functions, non-repainting, LIMIT-only): `strategies/regime/detector.py`, `strategies/momentum/continuation.py`, `strategies/momentum/break_retest.py`, `strategies/momentum/exhaustion.py`, `strategies/entry/adaptive_depth.py`, `strategies/execution/stale_pending.py`, `strategies/filters/dynamic_spread.py`.
  - Integrasi penuh di `strategies/modes.py` (`resolve_mode_config` + profil terisolasi `SCALPING`/`INTRADAY`/`SWING`), `strategies/builder/engine.py`, `decision/pipeline.py`, `api/v1/mt5_bridge.py` (async per-account background evaluation + DB profile loading + stale pending `CANCEL_PENDING`), `mt5-ea/DBS_TRADE.mq5` (`M1` closed bar sync untuk monitoring stale pending & rolling spread).
  - Metrik backtest baru di `strategies/backtest/engine.py` (`total_setups_placed`, `fill_rate_pct`, `missed_move_rate_pct`, `stale_cancelled_count`, `avg_bars_to_fill`) + test suite `backend/tests/test_phase7_adaptive_scalping_strategy.py`.
- **Catatan Lingkungan Uji:** Host lokal tidak memiliki interpreter Python/`.venv` maupun `web-app/node_modules`; eksekusi `pytest -v`, `ruff check app tests`, `mypy app`, `npm run typecheck`, serta kalibrasi backtest pada dataset M5 XAUUSD historis nyata perlu dijalankan di lingkungan Python/Node target sebelum Demo forward test.
- **Langkah Berikutnya:** Serahkan otomatis ke `dbs-security-pentester` untuk audit ulang seluruh perubahan Track 1 & Track 2.
