# DBS TRADE — Debugging, QA & Invariant Audit Report (`main` @ `22ea81e6`, v2.2.2)

- **Tanggal Audit:** 2026-12-30
- **Mode Metodologi:** `RETEST` + `DIFF` + `GATE` (Static Read-Only Root-Cause Analysis — **tanpa perubahan kode produksi**)
- **Branch Aktif:** `main`
- **Commit HEAD:** `22ea81e610ef5fe85ce338f6cce263c32547eb67` (`v2.2.2`)
- **Baseline Pembanding:**
  - `G:\App\dbs-trade\docs\analysis\SYSTEM_STUDY_2026-12-30_22ea81e.md`
  - `G:\App\dbs-trade\docs\analysis\DEBUG_REPORT_2026-12-29_b66b40a.md` (`b66b40a8`, v2.2.0)
  - `e:\Download\DBS_TRADE_FULL_AUDIT_SKILL (1).md` (Section 8, 9, 11, 12)
- **Label Penilaian:** **Static Review Only** *(bukan Dynamic Test / Full Pentest)*
- **Status Lingkungan Uji Lokal (Diverifikasi Aktual):**
  - `python` / `pytest` / `ruff` / `mypy`: **BLOCKED** (`python.exe` → `ResourceUnavailable: The file cannot be accessed by the system`; `pytest` tidak dikenali di PATH).
  - `cargo test`: **BLOCKED** (`cargo 1.100.1` terpasang, namun akses baca shell sandbox ke `G:\App\dbs-trade` ditolak OS dengan `UnauthorizedAccessException` / `Access is denied`).
  - `npm audit` / `tsc`: **BLOCKED** (akses baca shell sandbox ke `G:\App\dbs-trade` ditolak OS).
  - Seluruh bukti dan baris kode diverifikasi langsung melalui pembacaan sumber aktual pada commit `22ea81e6`.

---

## 1. Executive Summary & Release Gate Verdict

- **Status Audit:** **`BUG DITEMUKAN`**
- **Release Gate Verdict (Section 12):** **`NO-GO`** *(untuk Live Trading maupun Rilis Produksi pada commit `22ea81e6`, 2026-12-30)*
  - **Alasan `NO-GO`:**
    1. Terdapat **2 Trading Safety Invariant berstatus `FAIL`** (`INV-12` dan `INV-13`) yang masih terbuka dan terbukti langsung di kode sumber.
    2. Terdapat **5 temuan `High` berstatus `Open`** (seluruh 12 temuan `Open` dari `b66b40a8` belum diperbaiki pada delta `v2.2.2`).
    3. Terdapat **2 temuan baru** pada delta `v2.2.2` (**1 Medium** `DBS-REL-003` pada `fx_rate.py` dan **1 Low** `DBS-BUG-019` pada version drift UI/Changelog), serta perluasan bukti memory growth pada `DBS-REL-002`.
    4. Sebanyak **11 invariant lainnya berstatus `UNVERIFIED`** karena seluruh eksekusi test dinamis (`pytest`, `cargo test`, `npm audit`, demo MT5) terblokir di lingkungan sandbox ini.
- **Ringkasan Temuan Aktif (`22ea81e6`):** **14 temuan aktif (`Open`)** *(12 carry-over dari `b66b40a8` + 2 temuan baru `v2.2.2`)*

| Severity | Jumlah (`Open`) | Daftar ID Aktif |
|---|---:|---|
| **Critical** | **0** | *(Tetap 0)* |
| **High** | **5** | `DBS-TRD-001`, `DBS-TRD-002`, `DBS-TRD-003`, `DBS-TRD-004`, `DBS-REL-001` |
| **Medium** | **6** | `DBS-TRD-005`, `DBS-TRD-006`, `DBS-BUG-016`, `DBS-REL-002` *(diperluas)*, `DBS-OPS-001`, **`DBS-REL-003` (NEW)** |
| **Low** | **3** | `DBS-BUG-017`, `DBS-BUG-018`, **`DBS-BUG-019` (NEW)** |

- **3 Aksi Prioritas Sebelum Retest:**
  1. **Tutup `INV-12` & `INV-13` (`DBS-TRD-001`, `DBS-TRD-002`):** Kirim & verifikasi `ACCOUNT_TRADE_MODE` MT5 di EA/Backend (fail-closed `MISMATCH` jika terminal `REAL` terhubung ke akun `DEMO`), dan invalidasi `reconciliation_status = "PENDING_RECONCILE"` saat EA `OFFLINE`/reconnect.
  2. **Perbaiki Reliabilitas Eksekusi, Lock & FX Fallback (`DBS-TRD-003`, `DBS-TRD-004`, `DBS-REL-001`, `DBS-REL-003`):** Ganti parser 1-objek JSON di `DBS_TRADE.mq5`, transisikan `TradeCycle` `APPROVED → CANCELLED` saat Emergency Stop membatalkan command `CREATED` + buat `emg_cancel`/`emg_close` idempoten, ubah `InFlightAnalysisLock.release()` ke Lua atomic compare-and-delete, dan perbaiki bug cache fallback 8s stall di `backend/app/ai/fx_rate.py`.
  3. **Jalankan Validasi Dinamis di Host/CI:** Eksekusi `cargo test`, `pytest -q`, `ruff`, `mypy`, dan `npm audit` pada lingkungan non-sandbox untuk mengevaluasi ulang `INV-01`–`INV-13` dan mengonversi temuan yang diperbaiki ke `Verified fixed`.

---

## 2. Retest Matrix: 12 Temuan `Open` dari `b66b40a8` pada Commit `22ea81e6`

Delta `b66b40a8` (`v2.2.0`) → `22ea81e6` (`v2.2.2`) berfokus pada fitur kurs AI USD→IDR, eksposur `daily_token_limit`, dan refactoring modular Web Dashboard. **Tidak satu pun dari 12 temuan `Open` sebelumnya yang diperbaiki pada commit `22ea81e6`:**

| ID | Severity | Ringkasan Temuan | Remediation (`22ea81e6`) | Bukti Kode Aktual di `22ea81e6` |
|---|---|---|---|---|
| `DBS-TRD-001` | **High** | Tidak ada verifikasi `ACCOUNT_TRADE_MODE` MT5 vs `BrokerAccount.environment` (`INV-12`) | **`Open`** | `mt5-ea/DBS_TRADE.mq5:232-262` (`SendHeartbeat`) tidak mengirim `ACCOUNT_TRADE_MODE`; `mt5_bridge.py:389-425` tidak memvalidasinya |
| `DBS-TRD-002` | **High** | Reconnect pasca-disconnect menerima order baru tanpa rekonsiliasi ulang (`INV-13`) | **`Open`** | `monitoring/worker.py:49` hanya set `connection_status = "OFFLINE"` tanpa reset `reconciliation_status`; `mt5_bridge.py:398` langsung set `"ONLINE"` |
| `DBS-TRD-003` | **High** | EA `PollAndProcessCommands` hanya parse 1 objek JSON pertama & rentan `}` | **`Open`** | `mt5-ea/DBS_TRADE.mq5:298-302` masih menggunakan `StringFind(resp, "{")` .. `StringFind(resp, "}")` |
| `DBS-TRD-004` | **High** | Emergency Stop: cycle `CREATED` tertinggal di `APPROVED`, `emg_cancel`/`emg_close` non-idempoten, ORM stale | **`Open`** | `trading.py:1342-1363` tidak mentransisikan `APPROVED` saat `cancelled_dispatched=False`; `1379, 1408` masih memakai `uuid.uuid4().hex[:8]` |
| `DBS-REL-001` | **High** | Redis client sinkron di async loop & `InFlightAnalysisLock.release()` non-atomik | **`Open`** | `core/rate_limit.py:293-294` masih memakai `if rclient.get(rkey) == token: rclient.delete(rkey)` non-Lua |
| `DBS-TRD-005` | **Medium** | Fallback `ORDER_TIME_SPECIFIED` → `ORDER_TIME_GTC` & ketiadaan guard `ACCOUNT_MARGIN_MODE` | **`Open`** | `mt5-ea/Include/OrderExecutor.mqh:98-107` masih fallback `ORDER_TIME_GTC`; `BrokerValidator.mqh:40-52` belum cek `ACCOUNT_MARGIN_MODE` |
| `DBS-TRD-006` | **Medium** | Kebijakan `allow_overnight` & `max_holding_minutes` no-op di Risk Engine | **`Open`** | `backend/app/risk/engine.py:443-444` masih hanya memanggil `_policy_enabled(...)` |
| `DBS-BUG-016` | **Medium** | `create_idempotent_cancel_pending_command` non-idempoten (`uuid4`) | **`Open`** | `backend/app/trade_cycle/manager.py:389` masih menyisipkan `uuid.uuid4().hex[:8]` |
| `DBS-REL-002` | **Medium** | `StateStore.mqh` non-atomik, nama file global bersama, **+ unbounded RAM array `m_executed_ids`** | **`Open`** *(Diperluas)* | `Config.mqh:22` (`DBS_TRADE_state.dat`); `StateStore.mqh:17-24` (in-place `FILE_WRITE`); **`StateStore.mqh:60-67` tidak memangkas `m_executed_ids` di RAM** |
| `DBS-OPS-001` | **Medium** | `DBS_FORWARDED_ALLOW_IPS` default `127.0.0.1` & CI actions mutable tags di luar `.github/workflows/` | **`Open`** | `infrastructure/docker/entrypoint.sh:8` (`127.0.0.1`); `infrastructure/ci/github-actions-ci.yml:20-68` (`@v4`/`@v5`/`@stable`) |
| `DBS-BUG-017` | **Low** | Rust Core FFI: `is_finite()` pada struct parameter, `expiry_secs` non-saturating, backtest `O(N^2)` | **`Open`** | `rust-core/dbs_core_rs/src/backtest.rs:139` (`params.pending_order_expiry_minutes * 60`); `lib.rs` tidak berubah |
| `DBS-BUG-018` | **Low** | `GET /api/v1/system/health` masih hardcode `"market_order_enabled": False` | **`Open`** | `backend/app/api/v1/system.py:56` masih `"market_order_enabled": False` |

---

## 3. Hasil Audit Mendalam Delta `v2.2.2`

| Area Delta `v2.2.2` | Hasil Audit | Ringkasan Bukti |
|---|---|---|
| **1. `backend/app/ai/fx_rate.py` & `GET /api/v1/ai/cost`** | **BUG DITEMUKAN (`DBS-REL-003`, Medium)** | Cooldown 15 menit mati saat `_cached_rate is None` (setiap panggilan `/ai/cost` memblokir 8 detik berturut-turut saat egress gagal), `_cached_source` tidak diperbarui menjadi `*_STALE` saat refresh gagal, dan module-level `asyncio.Lock()`. Validasi `math.isfinite`, range `10000..30000`, `bool` guard, dan `aiCurrency.ts` aman dari NaN/0. |
| **2. Semantik `daily_token_limit=0` / `daily_request_limit=0`** | **CONSISTENT (NO BUG)** | Backend (`schemas.py:176-177`, `optimizer/service.py:238-241`) dan Web UI (`AiCenterPage.tsx:508-548, 1236-1314`) konsisten: nilai `0` menonaktifkan limit harian tersebut (unlimited), sementara `monthly_budget_usd` (`ge=0.1`) tetap berlaku bila `hard_stop_on_budget=True`. |
| **3. Refactoring Web Modular (`SettingsPage`, `ReportsPage`, `NotificationsPage`, `DualAiControlPanel`, `DualAiComparisonTab`)** | **CLEAN (Import/State) + VERSION DRIFT (`DBS-BUG-019`, Low)** | Barrel export `ReportsNotificationsSettingsPages.tsx:1-3`, import di `App.tsx:24-28` & `AiCenterPage.tsx:32-33`, serta state sync FX `localStorage` antar-halaman bersih. Ditemukan version drift di `SettingsPage.tsx` (tab About masih `v2.2.0` / `vCode 12`) & `CHANGELOG.md` (`[2.2.0]`). |
| **4. `CryptoHMAC.mqh` (`MathRand` tanpa `MathSrand`)** | **DISPROVED (NOT A BUG)** | `MathSrand((uint)GetTickCount64() ^ (uint)TimeLocal())` **sudah dipanggil** di `mt5-ea/DBS_TRADE.mq5:390` (`OnInit()`). Tetap dicatat sebagai observasi minor (PRNG non-CSPRNG, namun aman sebagai komponen nonce bersama `GetMicrosecondCount()`, HMAC-SHA256, window ±30s, dan persistent `ea_nonces`). |
| **5. `StateStore.mqh` Memory Growth** | **CONFIRMED (Digabung ke `DBS-REL-002`, Medium)** | `SaveToDisk()` (`StateStore.mqh:19-23`) hanya menulis 500 ID terakhir ke disk, tetapi `MarkExecuted()` (`StateStore.mqh:60-67`) tidak pernah memangkas array `m_executed_ids` di RAM — tumbuh tak terbatas & memperlambat `HasExecuted()` (`O(N)`) pada EA jangka panjang. |

---

## 4. Evaluasi Ulang 13 Trading Safety Invariants (`INV-01` s.d. `INV-13`)

Sesuai aturan Section 8: **`PASS`** hanya dengan bukti test dinamis nyata, **`FAIL`** bila pelanggaran terbukti di kode, dan **`UNVERIFIED`** bila review statis tanpa pelanggaran nyata.

| ID | Invariant | Status (`22ea81e6`) | Bukti / Alasan Penilaian |
|---|---|---|---|
| **INV-01** | No order is sent without deterministic risk approval outside any AI model. | **`UNVERIFIED`** | Static review: `RiskEngine.evaluate()` tetap wajib dipanggil sebelum pembuatan `TradeCommand`. Eksekusi test dinamis terblokir. |
| **INV-02** | One signal ID produces at most one intended order, under retries, redelivery, and concurrent workers. | **`UNVERIFIED`** | Static review: partial unique index & idempotency key ada; catatan `DBS-REL-002` (`StateStore.mqh` non-atomik + RAM unbounded) & `DBS-BUG-016` (`CANCEL_PENDING` non-idempoten). Uji konkurensi dinamis terblokir. |
| **INV-03** | Unknown execution outcome triggers reconciliation, never a blind resend. | **`UNVERIFIED`** | Static review: fail-closed `ERROR_LOCKED` saat retcode ambiguous/expired post-dispatch utuh. Uji dinamis terblokir. |
| **INV-04** | A failed or unconfirmed order is never reported or stored as successful. | **`UNVERIFIED`** | Static review: `PendingOrder` hanya dicatat pasca ack `EXECUTED` + `broker_order_ticket`. Uji dinamis terblokir. |
| **INV-05** | Kill switch blocks new orders promptly, persists across restart, and only authorized users can change it. | **`UNVERIFIED`** | Static review: persisten & user-scoped, namun masih terdampak risiko High `DBS-TRD-003` (parser 1-objek EA menunda `CLOSE_POSITION`) & `DBS-TRD-004` (cycle `CREATED` tertinggal di `APPROVED` 20s). Uji dinamis terblokir. |
| **INV-06** | Volume is computed from policy, respects min/max/step, and never exceeds the configured limit. Rounding never increases risk. | **`UNVERIFIED`** | Static review: `lot/calculator.py` & `BrokerValidator.mqh` utuh. Uji dinamis terblokir. |
| **INV-07** | Stop loss and take profit follow owner policy and are valid for direction, price, and stop level. | **`UNVERIFIED`** | Static review: mandatory SL/TP & `STOPS_LEVEL` checks utuh. Uji dinamis terblokir. |
| **INV-08** | Stale signals, stale prices, and excessive spread or slippage are rejected. | **`UNVERIFIED`** | Static review: staleness/drift/spread checks utuh; catatan `DBS-TRD-005` (fallback `ORDER_TIME_GTC`). Uji dinamis terblokir. |
| **INV-09** | AI timeout, malformed output, or disagreement between models results in no trade. | **`UNVERIFIED`** | Static review: fail-closed `WAIT`/`NO_TRADE` utuh; semantik `daily_token_limit=0` terkonfirmasi konsisten. Uji dinamis terblokir. |
| **INV-10** | Daily loss, drawdown, and exposure limits hold across restarts, time zones, and concurrent signals. | **`UNVERIFIED`** | Static review: UTC metrics dari DB persisten utuh; catatan `DBS-TRD-006` (`allow_overnight`/`max_holding_minutes` no-op). Uji dinamis terblokir. |
| **INV-11** | One user cannot view, trigger, modify, or close anything on another user's account. | **`UNVERIFIED`** | Static review: `get_owned_account` & filter `user_id` utuh. Uji cross-user dinamis terblokir. |
| **INV-12** | Live trading needs an explicit, deliberate setting. Defaults and missing config mean demo or off. | **`FAIL`** | **Pelanggaran masih terbukti di `22ea81e6` (`DBS-TRD-001`):** EA (`DBS_TRADE.mq5:232-262`) tidak mengirim `ACCOUNT_TRADE_MODE`, sehingga akun backend `DEMO` dapat mengeksekusi order pada terminal MT5 `REAL` tanpa penolakan fail-closed. |
| **INV-13** | After disconnect or restart, positions are reconciled before new orders are accepted. | **`FAIL`** | **Pelanggaran masih terbukti di `22ea81e6` (`DBS-TRD-002`):** `worker.py:49` & `mt5_bridge.py:398` tidak mereset `reconciliation_status` saat EA `OFFLINE`/reconnect, sehingga order baru dapat lolos sebelum rekonsiliasi pasca-disconnect selesai. |

---

## 5. Findings Register Lengkap (`main` @ `22ea81e6`)

| ID | Severity | Component | Finding | Verification | Remediation | Exploitation Demonstrated | Priority |
|---|---|---|---|---|---|---|---|
| `DBS-TRD-001` | **High** | MT5 EA + Bridge | Tidak ada verifikasi `ACCOUNT_TRADE_MODE` MT5 vs `BrokerAccount.environment` (`INV-12` FAIL) | `Confirmed` | `Open` | `No` | **P0** |
| `DBS-TRD-002` | **High** | Worker + Bridge + Risk | Reconnect pasca-disconnect menerima order baru tanpa rekonsiliasi ulang (`INV-13` FAIL) | `Confirmed` | `Open` | `No` | **P0** |
| `DBS-TRD-003` | **High** | MT5 EA (`DBS_TRADE.mq5`) | `PollAndProcessCommands` hanya mem-parsing 1 objek JSON pertama & rentan karakter `}` | `Confirmed` | `Open` | `No` | **P1** |
| `DBS-TRD-004` | **High** | Backend (`trading.py`, `mt5_bridge.py`) | Emergency Stop: cycle `CREATED` tertinggal di `APPROVED`, `emg_cancel`/`emg_close` non-idempoten, & ORM stale di async pipeline | `Confirmed` | `Open` | `No` | **P1** |
| `DBS-REL-001` | **High** | Backend (`rate_limit.py`) | Redis client masih sinkron di event loop async & `InFlightAnalysisLock.release()` non-atomik | `Confirmed` | `Open` | `No` | **P1** |
| `DBS-TRD-005` | **Medium** | MT5 EA (`OrderExecutor.mqh`, `BrokerValidator.mqh`) | Fallback `ORDER_TIME_SPECIFIED` → `ORDER_TIME_GTC` & ketiadaan guard `ACCOUNT_MARGIN_MODE` (Netting vs Hedging) | `Confirmed` | `Open` | `No` | **P1** |
| **`DBS-REL-003`** | **Medium** | Backend (`ai/fx_rate.py`) | **NEW (`v2.2.2`):** Cooldown 15m FX fallback mati saat `_cached_rate is None` (8s stall setiap request `/ai/cost`), label `_STALE` hilang, & module-level `asyncio.Lock()` | `Confirmed` | `Open` | `No` | **P1** |
| `DBS-TRD-006` | **Medium** | Backend (`risk/engine.py`) | Kebijakan `allow_overnight` & `max_holding_minutes` masih no-op | `Confirmed` | `Open` | `No` | **P2** |
| `DBS-BUG-016` | **Medium** | Backend (`trade_cycle/manager.py`) | `create_idempotent_cancel_pending_command` non-idempoten karena `uuid4` pada `idempotency_key` | `Confirmed` | `Open` | `No` | **P2** |
| `DBS-REL-002` | **Medium** | MT5 EA (`StateStore.mqh`, `Config.mqh`) | `StateStore` menimpa file non-atomik, nama file global bersama, **& `m_executed_ids` tumbuh tanpa batas di RAM** | `Confirmed` | `Open` | `No` | **P2** |
| `DBS-OPS-001` | **Medium** | Infra & CI (`entrypoint.sh`, `github-actions-ci.yml`) | `DBS_FORWARDED_ALLOW_IPS` default `127.0.0.1` & CI actions tidak dipin SHA / di luar `.github/workflows/` | `Confirmed` | `Open` | `No` | **P2** |
| `DBS-BUG-017` | **Low** | Rust Core FFI (`lib.rs`, `backtest.rs`) | Field `CModeParams`/`CBrokerSpec` tanpa validasi `is_finite()`, `expiry_secs` non-saturating, & loop backtest `O(N^2)` | `Confirmed` | `Open` | `No` | **P3** |
| `DBS-BUG-018` | **Low** | Backend (`system.py`) | `GET /api/v1/system/health` masih hardcode `"market_order_enabled": False` | `Confirmed` | `Open` | `No` | **P3** |
| **`DBS-BUG-019`** | **Low** | Web UI & Docs (`SettingsPage.tsx`, `CHANGELOG.md`) | **NEW (`v2.2.2`):** Version drift tab About (`v2.2.0` / `APK vCode 12`) & `CHANGELOG.md` (`[2.2.0]`) vs rilis aktual `v2.2.2` (`vCode 14`) | `Confirmed` | `Open` | `No` | **P3** |

---

## 6. Detail Temuan Baru & Pembaruan (`v2.2.2`)

*(Detail penuh untuk `DBS-TRD-001`–`006`, `DBS-REL-001`, `DBS-BUG-016`–`018`, dan `DBS-OPS-001` tetap identik dengan `DEBUG_REPORT_2026-12-29_b66b40a.md` dan telah dikonfirmasi masih terbuka pada baris yang sama di `22ea81e6`.)*

---

### `[DBS-REL-003]` `fx_rate.py`: Cooldown 15 Menit Mati Saat Kegagalan Awal (8s Stall Berulang), Label `_STALE` Hilang, & Module-Level `asyncio.Lock()`

- **Severity:** Medium | **Verification:** `Confirmed` | **Remediation:** `Open`
- **Component:** Backend AI FX Service | **Location:** `backend/app/ai/fx_rate.py:42, 69, 74, 93-96` (`get_usd_to_idr_rate`)
- **Production reachability:** Direct (dipanggil pada setiap `GET /api/v1/ai/cost` oleh `App.tsx:160`, `SettingsPage.tsx:86`, `AiCenterPage.tsx:156`) | **Exploitation demonstrated:** `No`
- **Invariant / standard:** Section 9.7 (stale cache, blocking/latency storms, graceful degradation)

#### Summary
Ketika backend tidak dapat menjangkau `open.er-api.com` dan `api.frankfurter.app` sejak startup (mis. VPS dengan firewall egress ketat atau gangguan DNS/network), mekanisme cooldown retry 15 menit pada `fx_rate.py` **tidak pernah aktif**. Setiap request ke `GET /api/v1/ai/cost` kembali menembak kedua endpoint secara berurutan (`4.0s + 4.0s`) dan memblokir respons hingga **8 detik** sambil menahan `_fetch_lock` bagi semua pengguna lain.

#### Preconditions and trigger
1. `DBS_ENV` bukan `"test"` (`production`/`staging`/`development`) dan `_cached_rate` masih `None`.
2. Kedua endpoint eksternal (`open.er-api.com`, `api.frankfurter.app`) timeout atau diblokir egress firewall.
3. User membuka Dashboard (`App.tsx:160` memanggil `dbsApi.aiCost()`), lalu membuka Settings atau AI Center.

#### Evidence and reproduction
- `backend/app/ai/fx_rate.py:68-75, 92-96`:
  ```python
  if not force_refresh and _cached_rate is not None and now < _cached_expires_at:
      return FxRateSnapshot(rate=_cached_rate, source=_cached_source, cached=True)
  ...
  # Preserve last known live rate if available, otherwise fallback default (short 15m retry)
  fallback_val = _cached_rate if _cached_rate is not None else DEFAULT_USD_TO_IDR_RATE
  fallback_src = f"{_cached_source}_STALE" if _cached_rate is not None else "FALLBACK_DEFAULT"
  _cached_expires_at = time.monotonic() + 900.0
  return FxRateSnapshot(rate=fallback_val, source=fallback_src, cached=True)
  ```
- **Bug 1:** Saat gagal awal, `_cached_rate` tetap `None`. Meskipun `_cached_expires_at` diset `now + 900.0`, kondisi `_cached_rate is not None` di baris `69` dan `74` selalu `False`, sehingga setiap panggilan berikutnya kembali mencoba kedua host (stall 8 detik berulang kali).
- **Bug 2:** Saat sebelumnya sempat sukses (`_cached_source = "OPEN_ER_API"`) lalu refresh 6 jam kemudian gagal, baris `94` mengembalikan `"OPEN_ER_API_STALE"` hanya untuk 1 request itu, tanpa memperbarui `_cached_source`; request berikutnya dalam 15 menit kembali menerima `"OPEN_ER_API"` (menyembunyikan status stale).
- **Hardening 3:** Baris `42` membuat `_fetch_lock = asyncio.Lock()` pada module import time; pada test suite multi-event-loop saat `DBS_ENV != "test"`, lock lintas event loop dapat memicu kegagalan/state tak terduga.

#### Impact
Latensi 8 detik berulang pada setiap refresh Dashboard / AI Center / Settings bila egress FX terblokir, dan antrean global pada `_fetch_lock` untuk semua request `/api/v1/ai/cost`.

#### Root cause
`_cached_rate` dan `_cached_source` tidak disimpan saat memasuki cabang fallback 15 menit, serta inisialisasi lock global di import time.

#### Recommended fix
Di `backend/app/ai/fx_rate.py`:
1. Simpan state fallback pada cabang kegagalan (`_cached_rate = fallback_val`, `_cached_source = fallback_src` tanpa menggandakan akhiran `_STALE`, `_cached_expires_at = time.monotonic() + 900.0`) sehingga jendela cooldown 15 menit benar-benar aktif pada kegagalan awal maupun stale refresh.
2. Buat helper `_get_fetch_lock() -> asyncio.Lock` berbasis `WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock]` (atau lazy per running loop) dan turunkan timeout per endpoint ke `2.0s` (maks 4s worst-case).

#### Regression test
Mock `httpx.AsyncClient.get` agar selalu raise `httpx.ConnectTimeout` dengan `DBS_ENV="production"`: panggil `get_usd_to_idr_rate()` 2 kali berturut-turut dan pastikan mock HTTP hanya dipanggil pada panggilan pertama (panggilan ke-2 langsung mengembalikan cache `FALLBACK_DEFAULT` dalam <5ms).

---

### `[DBS-REL-002]` *(Diperluas)* `StateStore.mqh`: Penimpaan File Non-Atomik, Nama File Global, & Pertumbuhan Memori `m_executed_ids` Tanpa Batas

- **Severity:** Medium | **Verification:** `Confirmed` | **Remediation:** `Open`
- **Component:** MT5 EA (`StateStore.mqh`, `Config.mqh`) | **Location:** `mt5-ea/Include/StateStore.mqh:15-25, 60-67`, `mt5-ea/Include/Config.mqh:22`
- **Production reachability:** Conditional (EA berjalan jangka panjang, crash terminal saat flush, atau >1 EA di satu terminal) | **Exploitation demonstrated:** `No`
- **Invariant / standard:** `INV-02`, Section 9.4, 9.7

#### Pembaruan Bukti di `22ea81e6`
Selain penimpaan file non-atomik (`StateStore.mqh:17-24`) dan nama file global `"DBS_TRADE_state.dat"` (`Config.mqh:22`), inspeksi penuh `StateStore.mqh:60-67` menunjukkan:
- `SaveToDisk()` memangkas data di disk ke 500 ID terakhir (`int start = MathMax(0, total - 500);`), tetapi `MarkExecuted()` terus memanggil `ArrayResize(m_executed_ids, n + 1)` tanpa pernah memangkas array di RAM.
- Pada EA yang berjalan berbulan-bulan tanpa restart terminal, `m_executed_ids` tumbuh tak terbatas di memori dan memperlambat linear scan `HasExecuted()` (`O(N)`).

#### Recommended fix
Bentuk nama file per-instance (`DBS_TRADE_state_<Magic>_<Symbol>.dat`), tulis ke file `.tmp` lalu ganti atomik dengan `FileMove(tmp_name, 0, final_name, FILE_REWRITE)`, dan pangkas `m_executed_ids` di RAM (mis. saat `ArraySize > 600`, geser 500 elemen terakhir ke indeks `0..499` lalu `ArrayResize(..., 500)`).

---

### `[DBS-BUG-019]` Version Drift pada UI Tab About (`SettingsPage.tsx`) & `CHANGELOG.md`

- **Severity:** Low | **Verification:** `Confirmed` | **Remediation:** `Open`
- **Component:** Web Dashboard PRO & Dokumentasi | **Location:** `web-app/src/pages/SettingsPage.tsx:224, 527, 531, 548, 559, 685, 731`, `CHANGELOG.md:5`
- **Production reachability:** Direct (terlihat oleh setiap pengguna di halaman Settings → About) | **Exploitation demonstrated:** `No`
- **Invariant / standard:** Section 9.2 (version consistency)

#### Summary
Komponen runtime telah dinaikkan ke **`v2.2.2`** (`config.py:24`, `pyproject.toml:7`, `web-app/package.json:4`, `client.ts:362`, `SettingsPage.tsx:281`, dan `android-app/app/build.gradle.kts:16-17` dengan `vCode 14`), namun tab **About Update** di `SettingsPage.tsx` (baris `224, 527, 531, 548, 559, 685, 731`) masih menampilkan `v2.2.0` & `APK vCode 12`, dan `CHANGELOG.md:5` masih berhenti di `[2.2.0]`.

#### Recommended fix
Perbarui label versi dan riwayat rilis di `web-app/src/pages/SettingsPage.tsx` (`v2.2.2`, `APK vCode 14`, serta catatan fitur kurs AI USD→IDR & Daily Token Limit) dan tambahkan entri `## [2.2.2]` pada `CHANGELOG.md`.

---

## 7. Test & Scan Status (Disclosed Honestly)

| Suite / Tool | Status | Keterangan |
|---|---|---|
| `pytest -q` (Backend Phases 1–13) | **BLOCKED** | `python.exe` → `ResourceUnavailable`; `pytest` tidak tersedia di PATH sandbox |
| `ruff check` / `mypy` | **BLOCKED** | Tidak tersedia di sandbox |
| `cargo test --offline` (`rust-core/dbs_core_rs`) | **BLOCKED** | `cargo 1.100.1` ada, namun akses baca shell sandbox ke `G:\App\dbs-trade` ditolak OS (`UnauthorizedAccessException`) |
| `npm audit` / `tsc --noEmit` (`web-app`) | **BLOCKED** | Akses baca shell sandbox ke `G:\App\dbs-trade` ditolak OS |
| MetaEditor Compile (`mt5-ea`) | **NOT RUN** | Tidak ada MetaEditor di sandbox |
| Static Code Review (Read-Only) | **COMPLETED** | Retest 12 temuan `Open`, audit penuh delta `v2.2.2` (`fx_rate.py`, `daily_token_limit`, Web modular, `CryptoHMAC.mqh`, `StateStore.mqh`), dan re-evaluasi 13 Invariants selesai |

---

*Laporan ini disusun secara read-only oleh `dbs-debugger` pada commit `22ea81e610ef5fe85ce338f6cce263c32547eb67` sebagai handoff langsung untuk `dbs-fixer`.*
