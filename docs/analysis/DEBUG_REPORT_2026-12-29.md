# DBS TRADE — Debugging & QA Report (`main` @ `fe339c5`, v2.1.0)

- **Tanggal Audit:** 2026-12-29
- **Branch Aktif:** `main` (`fe339c5766ad787076c16029c9abc3e59ee44552`)
- **Baseline Referensi:** `G:\App\dbs-trade\docs\analysis\SYSTEM_STUDY_2026-12-29.md`
- **Mode Kerja:** Read-Only Root-Cause Analysis (tidak ada kode produksi yang diubah)
- **Status Lingkungan Uji Lokal:** Shell sandbox tidak memiliki akses eksekusi `python.exe` (`ResourceUnavailable`), sehingga `pytest` / `ruff` / `mypy` tidak dapat dijalankan secara lokal. Seluruh temuan dibuktikan melalui inspeksi statis baris-demi-baris lintas Backend (FastAPI/SQLAlchemy), MT5 EA (MQL5), Web App (React/TS), dan Android Hybrid (Kotlin/WebView).

---

## Ringkasan Eksekutif

- **Status Audit:** **`BUG DITEMUKAN`**
- **Total Bug Terverifikasi:** **15 bug** (`DBS-BUG-001` s/d `DBS-BUG-015`)

| Severity | Jumlah | Daftar ID |
|---|---:|---|
| **Critical** | **4** | `DBS-BUG-001`, `DBS-BUG-002`, `DBS-BUG-003`, `DBS-BUG-004` |
| **High** | **6** | `DBS-BUG-005`, `DBS-BUG-006`, `DBS-BUG-007`, `DBS-BUG-008`, `DBS-BUG-009`, `DBS-BUG-010` |
| **Medium** | **4** | `DBS-BUG-011`, `DBS-BUG-012`, `DBS-BUG-013`, `DBS-BUG-014` |
| **Low** | **1** | `DBS-BUG-015` |

Seluruh **13 titik rawan P0/P1/P2** dari `SYSTEM_STUDY_2026-12-29.md` terkonfirmasi sebagai bug nyata, ditambah **2 bug tambahan** yang ditemukan saat audit mendalam:
1. **Timezone candle MT5 EA (`DBS-BUG-006`)**: `SendClosedCandlesForTf()` menandai `rates[i].time` (waktu server broker `TimeTradeServer()`, umumnya GMT+2/GMT+3) langsung sebagai UTC (`Z`).
2. **WebSocket 401 refresh skip & Android concurrent refresh storm (`DBS-BUG-010`)**: `/auth/ws-ticket` dilewati oleh logika auto-refresh 401 di Web & Android karena prefix `/auth/`, dan `DbsNativeBridge.tryNativeRefresh` tidak mengecek apakah token sudah diperbarui oleh coroutine lain.

---

## Daftar Bug Terverifikasi

### CRITICAL

---

#### `DBS-BUG-001` — Risk Engine Loss, Drawdown, & Consecutive-Loss Limits Tidak Pernah Diisi di Jalur Entry Otomatis maupun Manual Approval
- **Severity:** Critical
- **Status:** `OPEN`
- **Lokasi:**
  - `backend/app/api/v1/mt5_bridge.py:546-556` (`run_dual_ai_pipeline`)
  - `backend/app/api/v1/mt5_bridge.py:588-599` (`run_full_ai_decision_pipeline`)
  - `backend/app/api/v1/mt5_bridge.py:615-626` (`run_decision_pipeline`)
  - `backend/app/api/v1/ai.py:1500-1510` (`trigger_dual_ai_analysis`)
  - `backend/app/api/v1/ai.py:1580-1592` (`approve_dual_ai_run`)
- **Bukti & Skenario Repro:**
  1. User mengonfigurasi batas proteksi di Risk Management Center (`max_daily_loss_pct=3.0`, `max_weekly_loss_pct=6.0`, `max_drawdown_pct=10.0`, `max_consecutive_losses=3`) pada mode `PROTECTED`.
  2. Akun mengalami 4 kali kekalahan berturut-turut dengan total loss harian `-5%` (tercatat di tabel `deals` & `account_snapshots`).
  3. Saat closed candle M5/M15 baru masuk ke `POST /mt5/ea/market-data` atau user menekan Analyze/Approve di Dual-AI, tidak satu pun pemanggil di atas meneruskan argumen `daily_loss_pct`, `weekly_loss_pct`, `drawdown_pct`, maupun `consecutive_losses`.
  4. Seluruh parameter tersebut selalu jatuh ke nilai default `0.0` / `0` pada `RiskInputContext` (`risk/engine.py:506-536`).
- **Dampak Nyata:**
  - **Risk Protection Bypass total** untuk 4 pagar pengaman finansial utama (`DAILY_LOSS_LIMIT`, `WEEKLY_LOSS_LIMIT`, `MAX_DRAWDOWN`, `MAX_CONSECUTIVE_LOSSES`). Sistem akan terus mengeksekusi entry baru meskipun akun sudah melewati batas kerugian harian/drawdown di akun LIVE.
- **Rekomendasi Perbaikan Minimal-Invasif:**
  - Tambahkan satu fungsi helper async `compute_account_risk_metrics(db, broker_account_id, latest_snapshot)` (mis. di `backend/app/risk/metrics.py`) yang menghitung `daily_loss_pct` (realized loss hari UTC ini + floating loss / starting balance), `weekly_loss_pct`, `drawdown_pct` (dari peak equity `AccountSnapshot` vs current equity), dan `consecutive_losses` (rentetan `Deal` `OUT`/`INOUT` terbaru dengan net PnL `< 0`), lalu teruskan hasilnya pada kelima titik pemanggilan pipeline di `mt5_bridge.py` dan `ai.py`.

---

#### `DBS-BUG-002` — `AttributeError` (`NoneType`) Crash di Dual-AI Dispatch Saat `symbol_specs_json` Belum Tersinkronisasi
- **Severity:** Critical
- **Status:** `OPEN`
- **Lokasi:** `backend/app/decision/dual_ai_engine.py:591, 612`
- **Bukti & Skenario Repro:**
  1. Akun baru atau akun sebelum EA berhasil menyelesaikan `POST /mt5/ea/symbol-specs` memiliki `account.symbol_specs_json = None` (atau dict tidak lengkap).
  2. `dispatch_dual_ai_run_to_mt5()` memanggil `broker_spec = BrokerSymbolSpec.from_dict(account.symbol_specs_json)` (baris 591), yang mengembalikan `None` (`lot/calculator.py:27-28`).
  3. Di baris 612, `check_price_drift(...)` langsung mengevaluasi `point_size=broker_spec.point` sebelum `risk_engine.evaluate()` sempat menolak dengan `BROKER_SYMBOL_SPEC_MISSING`.
- **Dampak Nyata:**
  - Unhandled `AttributeError: 'NoneType' object has no attribute 'point'` menyebabkan HTTP 500 pada `POST /ai/dual-mode/analyze`, `POST /ai/dual-mode/runs/{run_id}/approve`, dan `POST /mt5/ea/market-data`, serta meninggalkan `DualAIConsensusRun` dalam state tidak ter-commit.
- **Rekomendasi Perbaikan Minimal-Invasif:**
  - Ganti baris 612 di `backend/app/decision/dual_ai_engine.py` menjadi `point_size=broker_spec.point if (broker_spec and broker_spec.point > 0) else 0.01`, sehingga `check_price_drift` tidak pernah crash dan validasi `BROKER_SYMBOL_SPEC_MISSING` tetap ditangani fail-closed oleh `risk_engine.evaluate()`.

---

#### `DBS-BUG-003` — Eksekusi LLM Sinkron di Dalam `POST /mt5/ea/market-data` Melanggar Timeout 5 Detik EA & Melumpuhkan `OnTimer()` (Termasuk Auto-BE / Trailing Stop)
- **Severity:** Critical
- **Status:** `OPEN`
- **Lokasi:**
  - `backend/app/api/v1/mt5_bridge.py:546-628` (`ea_market_data`)
  - `mt5-ea/Include/Config.mqh:16` (`InpHttpTimeoutMs = 5000`)
  - `mt5-ea/Include/HttpClient.mqh:80-89` (exponential backoff saat `WebRequest` timeout)
  - `mt5-ea/DBS_TRADE.mq5:385-424` (`OnTimer()` langsung `return` saat `IsBackoffActive()`)
- **Bukti & Skenario Repro:**
  1. Setiap bar M5 tertutup, `DBS_TRADE.mq5:395-400` memanggil `SyncAllTimeframeCandles(5)` -> `POST /mt5/ea/market-data`.
  2. Handler `ea_market_data()` mengeksekusi `await run_dual_ai_pipeline(...)` (Stage 1 paralel + Stage 2 critique + retry = 15–90 detik) atau `run_full_ai_decision_pipeline(...)` secara sinkron sebelum mengembalikan HTTP response.
  3. `WebRequest()` di EA dibatasi `InpHttpTimeoutMs = 5000` (5 detik), sehingga pasti gagal (`http_code == -1`), menaikkan `m_consecutive_failures`, dan mengaktifkan backoff (`m_next_allowed_call = TimeGMT() + 2^n`, hingga 60 detik).
  4. Karena baris pertama `OnTimer()` adalah `if(g_http.IsBackoffActive()) return;` (`DBS_TRADE.mq5:385-386`), seluruh loop EA — heartbeat, polling command order, reconciler, **dan `ManageOpenPositionsProtection()` (Auto Break-Even & Trailing Stop)** — berhenti total selama durasi backoff.
- **Dampak Nyata:**
  - Setiap trigger AI otomatis memicu EA timeout + backoff beruntun -> backend menandai EA `OFFLINE` -> order baru ditolak (`MT5_EA_OFFLINE`) -> Auto Break-Even & Trailing Stop pada posisi terbuka gagal dieksekusi saat market bergerak cepat.
- **Rekomendasi Perbaikan Minimal-Invasif:**
  - (1) Di `backend/app/api/v1/mt5_bridge.py`, pindahkan pemanggilan pipeline AI (`run_dual_ai_pipeline` / `run_full_ai_decision_pipeline` / `run_decision_pipeline`) ke `BackgroundTasks` dengan sesi DB mandiri (`AsyncSessionLocal()`) dan guard in-flight per `broker_account_id`, sehingga `POST /mt5/ea/market-data` langsung merespons HTTP 200 dalam <100ms.
  - (2) Di `mt5-ea/DBS_TRADE.mq5:OnTimer()`, pindahkan pemanggilan `ManageOpenPositionsProtection()` ke **sebelum** pengecekan `if(g_http.IsBackoffActive()) return;` agar proteksi SL lokal tetap berjalan meski jaringan backend sedang terputus.

---

#### `DBS-BUG-004` — Konflik Kontrak Dual-AI vs `ea_poll_commands` & `get_trading_status` (Market Order Dibatalkan Diam-Diam, Manual Approval Ditolak Saat Auto-Trading OFF, & Cycle Tersangkut di `APPROVED`)
- **Severity:** Critical
- **Status:** `OPEN`
- **Lokasi:**
  - `backend/app/api/v1/ai.py:1414-1416` (`acct.full_ai_mode_enabled = False` saat aktifkan `DUAL_AI`)
  - `backend/app/api/v1/mt5_bridge.py:784-814` (`ea_poll_commands`)
  - `backend/app/decision/dual_ai_engine.py:715` (`effective_auto_flag = True if actor_type == "USER"`)
  - `backend/app/api/v1/trading.py:1212-1217` (`get_trading_status`)
- **Bukti & Skenario Repro:**
  - **Kasus A (Market Execution di Mode `DUAL_AI`):** User mengaktifkan `DUAL_AI` + `market_execution_enabled=True` melalui `PUT /ai/dual-mode/config`. Baris `ai.py:1416` menyetel `acct.full_ai_mode_enabled = False`. Saat Dual-AI membuat `PLACE_MARKET_ORDER` (`BUY_NOW`/`SELL_NOW`), `ea_poll_commands` (`mt5_bridge.py:804`) memeriksa `or not ctx.account.full_ai_mode_enabled` -> langsung mengubah `cmd.status = "CANCELLED"`! Endpoint `GET /trading/status` (`trading.py:1213`) juga melaporkan `market_orders_disabled: true`.
  - **Kasus B (Manual Approval saat `auto_trading_enabled=False`):** User menggunakan `dual_ai_execution_mode = "MANUAL_APPROVAL"` dengan `auto_trading_enabled = False`, lalu menekan tombol Approve (`POST /ai/dual-mode/runs/{run_id}/approve`). `dispatch_dual_ai_run_to_mt5` (`dual_ai_engine.py:715`) sengaja meloloskan `actor_type == "USER"`, sehingga `TradeCommand` dibuat dengan `status="CREATED"`. Namun 3 detik kemudian, `ea_poll_commands` (`mt5_bridge.py:785, 803`) membatalkan command tersebut karena `not ctx.account.auto_trading_enabled`.
  - **Kasus C (Cycle Tersangkut di `APPROVED`):** Pada baris `mt5_bridge.py:787, 792, 808, 812`, ketika `ea_poll_commands` mengubah `cmd.status = "CANCELLED"` atau `"REJECTED"`, `TradeCycle` yang sudah berada di state `APPROVED` (`is_active_lock=True`) **tidak** ikut ditransisikan ke terminal state. Karena `cmd.status` bukan lagi `CREATED`/`DISPATCHED`, cabang expiry di `ea_poll_commands` tidak akan pernah menyentuhnya lagi; lock menggantung hingga rekonsiliasi 20 detik berikutnya (yang lalu salah menandainya `EXPIRED`).
- **Dampak Nyata:**
  - Fitur baru v2.1.0 **Market Execution pada Dual-AI** dan **Manual Approval saat Auto-Trading OFF** sama-sama gagal total di tahap polling EA, disertai stuck lock `APPROVED`.
- **Rekomendasi Perbaikan Minimal-Invasif:**
  - (1) Di `mt5_bridge.py:804` dan `trading.py:1213`, ganti syarat `full_ai_mode_enabled` menjadi `(acct.full_ai_mode_enabled or str(getattr(acct, "ai_operating_mode", "STANDARD")).upper() in ("FULL_AI", "HYBRID", "DUAL_AI"))`.
  - (2) Di `dual_ai_engine.py:687-696`, simpan `"user_approved": (actor_type == "USER")` di `cycle.locked_params_json`; di `mt5_bridge.py:785, 803`, izinkan command jika `ctx.account.auto_trading_enabled or is_user_approved_cycle` (tetap blokir mutlak jika `emergency_stop_active`).
  - (3) Di `mt5_bridge.py:787-814`, setiap kali `ea_poll_commands` menandai `cmd.status` sebagai `CANCELLED`/`REJECTED`, transisikan `TradeCycle` (bila masih `APPROVED`) ke `CycleState.CANCELLED`/`CycleState.REJECTED` dengan `broker_verified_closed=True`.

---

### HIGH

---

#### `DBS-BUG-005` — Koneksi Redis Sinkron Baru + `ping()` di Setiap Request Async Tanpa Pool maupun `close()`
- **Severity:** High
- **Status:** `OPEN`
- **Lokasi:** `backend/app/core/rate_limit.py:20-37, 48, 89, 126, 145`
- **Bukti & Skenario Repro:**
  1. Setiap panggilan `rate_limiter.allow()`, `nonce_guard.check_and_record()`, `ws_ticket_store.issue()`, dan `ws_ticket_store.consume()` memanggil `_get_sync_redis_client()`.
  2. Fungsi tersebut membuat instance `redis.Redis.from_url(...)` baru dan memanggil `client.ping()` secara **sinkron** di dalam event loop async FastAPI tanpa pernah memanggil `client.close()`.
  3. Bila Redis dikonfigurasi di `REDIS_URL` tetapi sedang lambat/tidak aktif, setiap request EA (heartbeat, poll 3s, market-data, reconcile) mem-block seluruh event loop hingga `500ms`. Bila Redis aktif, setiap request membocorkan koneksi TCP & menambah 1 RTT `PING` ekstra.
- **Dampak Nyata:**
  - Degradasi throughput parah, potensi exhaustion file descriptor/koneksi Redis, dan peningkatan latensi sistem yang memicu timeout EA.
- **Rekomendasi Perbaikan Minimal-Invasif:**
  - Simpan satu singleton pooled `redis.Redis` client di level modul `rate_limit.py` dengan lazy init dan circuit-breaker cooldown (mis. 30 detik skip Redis setelah koneksi gagal) tanpa memanggil `client.ping()` di setiap request.

---

#### `DBS-BUG-006` — Timestamp Candle MT5 EA (`SendClosedCandlesForTf`) Melabeli Waktu Server Broker sebagai UTC (`Z`)
- **Severity:** High
- **Status:** `OPEN`
- **Lokasi:** `mt5-ea/DBS_TRADE.mq5:42-47, 104` (bandingkan dengan konversi benar di `mt5-ea/Include/Reconciler.mqh:98-101`)
- **Bukti & Skenario Repro:**
  1. Di MQL5, `CopyRates(InpSymbol, tf, 1, count, rates)` mengisi `rates[i].time` dalam **MT5 Broker Server Time (`TimeTradeServer()`)**, yang pada mayoritas broker XAUUSD berada di GMT+2 (musim dingin) atau GMT+3 (musim panas).
  2. `SendClosedCandlesForTf()` baris 104 langsung memanggil `FormatIsoUtc(rates[i].time)` yang menempelkan akhiran `"Z"` (UTC) tanpa mengurangi offset `(TimeTradeServer() - TimeGMT())`.
  3. Sebaliknya, `Reconciler.mqh:100-101` sudah melakukan konversi offset `long srv_offset = (long)(TimeTradeServer() - TimeGMT()); datetime d_time_utc = (datetime)(d_time - srv_offset);`.
- **Dampak Nyata:**
  - Seluruh candle di database `market_data` dan grafik Web/Android meleset +2/+3 jam ke masa depan.
  - Pengecekan staleness `is_market_data_stale()` di `risk/engine.py:424` menghitung selisih negatif (candle tampak berasal dari masa depan) sehingga data candle yang sebenarnya sudah basi hingga 2–3 jam dapat lolos sebagai `MARKET_DATA_FRESH`.
- **Rekomendasi Perbaikan Minimal-Invasif:**
  - Di `mt5-ea/DBS_TRADE.mq5:SendClosedCandlesForTf()`, hitung `long srv_offset = (long)(TimeTradeServer() - TimeGMT());` sebelum loop dan ubah baris 104 menjadi `FormatIsoUtc((datetime)(rates[i].time - srv_offset))`.

---

#### `DBS-BUG-007` — `OnTradeTransaction` `TRADE_TRANSACTION_ORDER_DELETE` di MT5 EA Tidak Memfilter `InpMagicNumber`
- **Severity:** High
- **Status:** `OPEN`
- **Lokasi:** `mt5-ea/DBS_TRADE.mq5:485-503`
- **Bukti & Skenario Repro:**
  1. Pada cabang `TRADE_TRANSACTION_DEAL_ADD` (baris 442–443), EA memverifikasi `if(magic != InpMagicNumber) return;`.
  2. Namun pada cabang `TRADE_TRANSACTION_ORDER_DELETE` (baris 485–503), EA hanya mengecek `trans.symbol == InpSymbol` (baris 435) dan `trans.order_state != ORDER_STATE_FILLED` (baris 489) tanpa memeriksa `ORDER_MAGIC`.
  3. Jika trader menempatkan lalu membatalkan pending order manual pada simbol `XAUUSD` di terminal MT5 yang sama, EA tetap mengirim event `ORDER_CANCELLED` ke `POST /mt5/ea/events`.
- **Dampak Nyata:**
  - Jika terjadi bersamaan dengan siklus DBS aktif atau race condition sebelum order DBS tercatat, event cancel palsu dari order manual dapat melepas lock `ORDER_PENDING` di backend secara tidak sah (`mt5_bridge.py:1278-1286`).
- **Rekomendasi Perbaikan Minimal-Invasif:**
  - Tambahkan pengecekan magic number di awal blok `TRADE_TRANSACTION_ORDER_DELETE` (`DBS_TRADE.mq5:487`):
    `if(!HistoryOrderSelect(trans.order) || HistoryOrderGetInteger(trans.order, ORDER_MAGIC) != InpMagicNumber) return;`

---

#### `DBS-BUG-008` — Parser JSON `PollAndProcessCommands` di MT5 EA Hanya Membaca 1 Objek Pertama & Rentan Karakter `}`
- **Severity:** High
- **Status:** `OPEN`
- **Lokasi:** `mt5-ea/DBS_TRADE.mq5:271-275`
- **Bukti & Skenario Repro:**
  1. `PollAndProcessCommands()` mencari objek pertama secara naif:
     `int obj_start = StringFind(resp, "{"); int obj_end = StringFind(resp, "}", obj_start);`
  2. Ketika Emergency Stop mengantrekan dua command sekaligus (`CANCEL_PENDING` dan `CLOSE_POSITION`), hanya command pertama yang diproses per siklus poll (command kedua tertunda minimal 3 detik, atau tidak pernah diproses bila command pertama terus kembali dalam status `DISPATCHED`).
  3. Bila ada nilai string (mis. `comment` atau `setup_id`) yang mengandung karakter `}`, `obj_end` memotong JSON di tengah objek sehingga field berikutnya gagal di-parse.
- **Dampak Nyata:**
  - Keterlambatan eksekusi Emergency Stop (tutup posisi tertunda setelah cancel pending) dan risiko gagal parsing command bila payload memiliki `}`.
- **Rekomendasi Perbaikan Minimal-Invasif:**
  - Ganti ekstraksi objek tunggal di `DBS_TRADE.mq5:271-275` dengan loop scanner sederhana berbasis kedalaman kurung kurawal (`depth`) yang mengabaikan karakter di dalam tanda kutip `"` (memperhatikan escape `\"`) untuk mengeksekusi seluruh command dalam array respons `resp` secara berurutan.

---

#### `DBS-BUG-009` — Timestamp `now` Stale (Pra-LLM) Dipakai pada Cek Expiry TTL & Dispatch Otomatis Dual-AI
- **Severity:** High
- **Status:** `OPEN`
- **Lokasi:** `backend/app/decision/dual_ai_engine.py:926, 1254, 1264, 1493`
- **Bukti & Skenario Repro:**
  1. Baris 926 menangkap `now = now_utc or datetime.now(UTC)` **sebelum** panggilan Stage 1 dan Stage 2 LLM (yang dapat memakan waktu 20–90 detik).
  2. Di baris 1254, `valid_until_dt = now + timedelta(seconds=max(30, eff_ttl))`, lalu baris 1264 meneruskan `now_utc=now` ke `evaluate_dual_ai_consensus()` -> kondisi `now_utc > valid_until` secara matematis **selalu False**.
  3. Di baris 1493, `now_utc=now` yang sama diteruskan ke `dispatch_dual_ai_run_to_mt5()` -> pengecekan TTL expiry (`baris 568`) dan market data freshness (`baris 770`) keduanya menggunakan waktu pra-LLM, bukan waktu aktual pasca-LLM.
- **Dampak Nyata:**
  - Sinyal Dual-AI dengan TTL singkat (mis. 30–60 detik) yang sudah kedaluwarsa selama LLM berpikir tetap lolos ke MT5 pada mode `AUTOMATIC`, dan auto re-analysis untuk kasus `EXPIRED` tidak pernah terpicu.
- **Rekomendasi Perbaikan Minimal-Invasif:**
  - Di `backend/app/decision/dual_ai_engine.py`, setelah Stage 1 & Stage 2 selesai (sebelum baris 1253), definisikan `post_llm_now = datetime.now(UTC) if now_utc is None else now_utc`, lalu gunakan `post_llm_now` pada `evaluate_dual_ai_consensus(..., now_utc=post_llm_now)` dan `dispatch_dual_ai_run_to_mt5(..., now_utc=post_llm_now)`.

---

#### `DBS-BUG-010` — WebSocket Reconnect Gagal Auto-Refresh Token pada `/auth/ws-ticket` (Web & Android) + Concurrent Refresh Storm di Android
- **Severity:** High
- **Status:** `OPEN`
- **Lokasi:**
  - `web-app/src/api/client.ts:291, 344-348`
  - `android-app/app/src/main/java/com/dbstrade/app/hybrid/DbsNativeBridge.kt:257-265, 290-310`
- **Bukti & Skenario Repro:**
  - **Masalah A (Web & Android WS Reconnect):** `dbsApi.wsTicket()` memanggil `POST /auth/ws-ticket` yang membutuhkan JWT access token. Ketika access token kedaluwarsa (setelah 15 menit) dan WebSocket terputus lalu mencoba reconnect, `POST /auth/ws-ticket` mengembalikan HTTP 401. Namun baik `client.ts:291` (`!path.startsWith('/auth/')`) maupun `DbsNativeBridge.kt:257` (`!cleanPath.startsWith("/auth/")`) melewati mekanisme refresh token karena prefix `/auth/`! Akibatnya WebSocket masuk loop gagal reconnect permanen hingga ada request REST lain yang kebetulan memicu refresh.
  - **Masalah B (Android Concurrent 401 Refresh Storm):** Di `DbsNativeBridge.kt:290-310`, ketika 3 request paralel mendapat 401 saat token expired, ketiganya mengantre di `refreshMutex.withLock`. Setelah request #1 sukses merotasi `accessToken` & `refreshToken`, request #2 dan #3 **tidak mengecek apakah `tokenStore.accessToken` sudah berubah**, sehingga memanggil `POST /auth/refresh` berulang kali (3x rotasi beruntun dalam milidetik, berisiko kena rate limit atau race state).
- **Dampak Nyata:**
  - Live telemetry WebSocket (heartbeat, status posisi, notifikasi) terputus permanen setelah 15 menit pada sesi idle, dan Android APK dapat memicu burst rotasi sesi/429 saat dashboard dibuka kembali.
- **Rekomendasi Perbaikan Minimal-Invasif:**
  - (1) Di `client.ts:291` dan `DbsNativeBridge.kt:257`, ganti pengecualian `!path.startsWith('/auth/')` menjadi pengecualian eksplisit hanya untuk `['/auth/login', '/auth/register', '/auth/refresh', '/auth/logout']` agar `/auth/ws-ticket` tetap mendapat auto-refresh 401.
  - (2) Di `DbsNativeBridge.kt`, simpan `val usedToken = tokenStore.accessToken` sebelum `executeSingleCall`, teruskan ke `tryNativeRefresh(base, usedToken)`, dan di dalam `refreshMutex.withLock` langsung `return true` bila `!tokenStore.accessToken.isNullOrBlank() && tokenStore.accessToken != usedToken`.

---

### MEDIUM

---

#### `DBS-BUG-011` — Kebijakan `allow_overnight` dan `max_holding_minutes` Hanya No-Op di Risk Engine
- **Severity:** Medium
- **Status:** `OPEN`
- **Lokasi:** `backend/app/risk/engine.py:442-443`
- **Bukti & Skenario Repro:**
  1. User mengaktifkan `allow_overnight = False` atau mengatur `max_holding_minutes = 240` di Risk Management Center.
  2. Di `risk/engine.py:442-443`, engine hanya memanggil `_policy_enabled("allow_overnight")` dan `_policy_enabled("max_holding_minutes")` tanpa satu baris pun logika evaluasi atau penolakan.
- **Dampak Nyata:**
  - Kebijakan risiko yang ditampilkan aktif di UI (`PROTECTED` / `BALANCED` / `CUSTOM`) sebenarnya tidak pernah memblokir entry menjelang rollover malam maupun memantau batas durasi holding posisi.
- **Rekomendasi Perbaikan Minimal-Invasif:**
  - Tambahkan evaluasi `allow_overnight` di `risk/engine.py:442` (mis. blokir entry baru dengan `OVERNIGHT_TRADING_BLOCKED` jika `not ctx.allow_overnight` dan jam UTC berada pada jendela rollover `>= 21` UTC), serta tambahkan pengecekan durasi posisi terbuka terhadap `max_holding_minutes` di `monitoring/worker.py` untuk mengirim notifikasi/peringatan (tanpa memaksa close tanpa izin user).

---

#### `DBS-BUG-012` — `create_idempotent_cancel_pending_command` Tidak Idempoten Karena `uuid.uuid4()` pada `idempotency_key`
- **Severity:** Medium
- **Status:** `OPEN`
- **Lokasi:** `backend/app/trade_cycle/manager.py:372-397`
- **Bukti & Skenario Repro:**
  1. Baris 380 membentuk `idem_key = f"cancel_pending:{cycle.id}:{reason_tag}:{uuid.uuid4().hex[:8]}"` dan tidak melakukan query cek existing `TradeCommand` seperti halnya `create_idempotent_pending_limit_command` (baris 242–247).
  2. Pemanggilan ulang (mis. retry HTTP atau double-click emergency stop) membuat baris `TradeCommand(action="CANCEL_PENDING")` duplikat di database.
- **Dampak Nyata:**
  - Antrean command tercemar command `CANCEL_PENDING` ganda yang menimpa `cycle.active_command_id` dan memicu eksekusi/ack berulang di EA.
- **Rekomendasi Perbaikan Minimal-Invasif:**
  - Hilangkan `:{uuid.uuid4().hex[:8]}` dari `idem_key` (gunakan `f"cancel_pending:{cycle.id}:{reason_tag}"`) dan tambahkan pengecekan `select(TradeCommand).where(TradeCommand.idempotency_key == idem_key, TradeCommand.status.in_(["CREATED", "DISPATCHED"]))` sebelum membuat command baru.

---

#### `DBS-BUG-013` — Reconciler Mengubah State `TradeCycle` Secara Langsung (Bypass `trade_cycle_manager.transition()`) Saat `APPROVED -> POSITION_ACTIVE`
- **Severity:** Medium
- **Status:** `OPEN`
- **Lokasi:** `backend/app/mt5_bridge/reconciler.py:100-107`
- **Bukti & Skenario Repro:**
  1. Saat market order dieksekusi di MT5 tetapi ack tertunda dan snapshot rekonsiliasi datang lebih dulu dengan `len(mt5_open_positions) == 1`, `active_cycle` masih berada di state `APPROVED`.
  2. Baris 101 hanya memeriksa `if cur_state in (CycleState.ORDER_PENDING, CycleState.ERROR_LOCKED):`, meskipun `ALLOWED_TRANSITIONS[CycleState.APPROVED]` (`trade_cycle/manager.py:45`) secara resmi mengizinkan transisi ke `CycleState.POSITION_ACTIVE`.
  3. Akibatnya, eksekusi masuk ke cabang `else` (baris 106–107) yang memutasi `active_cycle.state = CycleState.POSITION_ACTIVE.value` secara langsung tanpa `record_audit("TRADE_CYCLE_STATE_CHANGED")`.
- **Dampak Nyata:**
  - Hilangnya jejak audit transisi state pada `AuditLog` ketika posisi market order terekonsiliasi sebelum ack tiba.
- **Rekomendasi Perbaikan Minimal-Invasif:**
  - Tambahkan `CycleState.APPROVED` ke dalam tuple di `backend/app/mt5_bridge/reconciler.py:101`: `if cur_state in (CycleState.APPROVED, CycleState.ORDER_PENDING, CycleState.ERROR_LOCKED):`.

---

#### `DBS-BUG-014` — Dead Code Tidak Terjangkau dengan Variabel Tak Terdefinisi di `monitoring/worker.py`
- **Severity:** Medium
- **Status:** `OPEN`
- **Lokasi:** `backend/app/monitoring/worker.py:91-203`
- **Bukti & Skenario Repro:**
  1. Fungsi `check_pending_order_reanalyses_once()` langsung mengeksekusi `return 0` pada baris 93.
  2. Baris 94–203 merupakan dead code yang tidak pernah dijalankan, namun masih merujuk variabel yang tidak terdefinisi (`now` pada baris 133 & 143, `reanalyzed` pada baris 200–203) sehingga akan gagal jika suatu saat `return 0` dihapus atau jika dianalisis oleh `ruff` (`F821`) / `mypy`.
- **Dampak Nyata:**
  - Menimbulkan kegagalan static analysis (`ruff`/`mypy`) dan jebakan `NameError` bila fitur diaktifkan kembali tanpa perbaikan.
- **Rekomendasi Perbaikan Minimal-Invasif:**
  - Hapus blok unreachable baris 94–203 beserta import yang tidak terpakai pada `backend/app/monitoring/worker.py`, pertahankan fungsi stub `check_pending_order_reanalyses_once() -> int: return 0` yang bersih.

---

### LOW

---

#### `DBS-BUG-015` — Drift Versi & Metadata Health Check (`pyproject.toml`, `CHANGELOG.md`, `/system/health`)
- **Severity:** Low
- **Status:** `OPEN`
- **Lokasi:**
  - `backend/pyproject.toml:7` (`version = "2.0.3"` vs `backend/app/core/config.py:23` `"2.1.0"`)
  - `CHANGELOG.md:5` (berhenti di `v2.0.3`)
  - `backend/app/api/v1/system.py:44` (`"market_order_enabled": False` di-hardcode meski fitur opt-in market execution sudah aktif sejak v2.0.2/v2.1.0)
- **Bukti & Skenario Repro:**
  - Inspeksi langsung menunjukkan metadata paket Python dan changelog tertinggal di `2.0.3`, sedangkan `/system/health` mengembalikan `"market_order_enabled": False` secara statis.
- **Dampak Nyata:**
  - Inkonsistensi audit rilis, packaging wheel/Docker metadata, dan potensi kebingungan operator saat memeriksa endpoint health.
- **Rekomendasi Perbaikan Minimal-Invasif:**
  - Perbarui `backend/pyproject.toml` ke `version = "2.1.0"`, tambahkan entri rilis `v2.0.4`–`v2.1.0` di `CHANGELOG.md`, dan tambahkan field `"market_order_policy": "opt_in_per_account"` pada `system_health` di `backend/app/api/v1/system.py` (sambil mempertahankan `"market_order_enabled": False` untuk kompatibilitas tes lama).

---

*Laporan ini dibuat secara read-only oleh `dbs-debugger` sebagai handoff langsung untuk tahap remediasi oleh `dbs-fixer`.*
