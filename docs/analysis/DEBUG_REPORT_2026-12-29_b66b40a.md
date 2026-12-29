# DBS TRADE — Debugging, QA & Invariant Audit Report (`main` @ `b66b40a8`, v2.2.0)

- **Tanggal Audit:** 2026-12-29
- **Mode Metodologi:** `FULL` + `RETEST` (Static Read-Only Root-Cause Analysis — **tanpa perubahan kode produksi**)
- **Branch Aktif:** `main`
- **Commit HEAD:** `b66b40a8bd5f522fb6b6cb17af935b13639255ce` (`v2.2.0` + Native Rust Quant Core)
- **Baseline Referensi:**
  - `G:\App\dbs-trade\docs\analysis\SYSTEM_STUDY_2026-12-29_b66b40a.md`
  - `G:\App\dbs-trade\docs\analysis\DEBUG_REPORT_2026-12-29.md` (`fe339c57`, v2.1.0)
  - `e:\Download\DBS_TRADE_FULL_AUDIT_SKILL (1).md` (Section 8, 9, 11, 12)
- **Label Penilaian:** **Static Review Only** *(bukan Dynamic Test / Full Pentest)*
- **Status Lingkungan Uji Lokal:**
  - `python` / `pytest` / `ruff` / `mypy`: **BLOCKED** (`python.exe` → `ResourceUnavailable`; `pytest` tidak tersedia di PATH).
  - `cargo test`: **BLOCKED** (`cargo 1.100.1` terpasang, namun OS sandbox menolak baca `G:\App\dbs-trade\rust-core\dbs_core_rs\Cargo.toml` dengan `Access is denied (os error 5)`).
  - `npm audit` / `tsc`: **BLOCKED** (akses baca shell sandbox ke `G:\App\dbs-trade` ditolak OS).
  - Seluruh temuan dibuktikan melalui inspeksi langsung baris-demi-baris kode sumber pada commit `b66b40a8`.

---

## 1. Executive Summary & Release Gate Verdict

- **Status Audit:** **`BUG DITEMUKAN`**
- **Release Gate Verdict (Section 12):** **`NO-GO`** *(untuk Live Trading maupun Rilis Produksi pada commit `b66b40a8`, 2026-12-29)*
  - **Alasan `NO-GO`:**
    1. Terdapat **2 Trading Safety Invariant berstatus `FAIL`** (`INV-12` dan `INV-13`) yang terbukti langsung di kode sumber.
    2. Terdapat **5 temuan `High` berstatus `Open`** (dan 0 `Critical` terbuka — seluruh 4 `Critical` dari `fe339c57` telah diperbaiki di kode, namun belum diretest dinamis).
    3. Sebanyak **11 invariant lainnya berstatus `UNVERIFIED`** karena seluruh test suite dinamis (`pytest`, `cargo test`, `npm audit`, demo MT5) terblokir di lingkungan sandbox ini.
- **Ringkasan Temuan Aktif (`b66b40a8`):** **12 temuan aktif (`Open`)**

| Severity | Jumlah (`Open`) | Daftar ID Aktif |
|---|---:|---|
| **Critical** | **0** | *(Seluruh 4 Critical dari `fe339c57` telah `Fixed (not retested)`)* |
| **High** | **5** | `DBS-TRD-001`, `DBS-TRD-002`, `DBS-TRD-003`, `DBS-TRD-004`, `DBS-REL-001` |
| **Medium** | **5** | `DBS-TRD-005`, `DBS-TRD-006`, `DBS-BUG-016`, `DBS-REL-002`, `DBS-OPS-001` |
| **Low** | **2** | `DBS-BUG-017`, `DBS-BUG-018` |

- **3 Aksi Prioritas Sebelum Retest:**
  1. **Tutup `INV-12` & `INV-13` (`DBS-TRD-001`, `DBS-TRD-002`):** Kirim & verifikasi `ACCOUNT_TRADE_MODE` MT5 di EA/Backend (tolak fail-closed jika `DEMO` terhubung ke terminal `REAL`), dan reset `reconciliation_status = "PENDING_RECONCILE"` saat EA `OFFLINE`/reconnect sehingga order baru wajib menunggu rekonsiliasi fresh.
  2. **Perbaiki Reliabilitas Emergency Stop & Concurrency (`DBS-TRD-003`, `DBS-TRD-004`, `DBS-REL-001`):** Ganti parser 1-objek JSON di `DBS_TRADE.mq5` dengan loop brace-depth, transisikan `TradeCycle` `APPROVED → CANCELLED` saat Emergency Stop membatalkan command `CREATED` + buat `emg_cancel`/`emg_close` idempoten, dan ubah `InFlightAnalysisLock.release()` ke Lua atomic compare-and-delete.
  3. **Jalankan Validasi Dinamis di Host/CI:** Jalankan `cargo test`, `pytest -q`, `ruff`, `mypy`, dan `npm audit` pada environment non-sandbox untuk mengonversi `Fixed (not retested)` menjadi `Verified fixed` dan mengevaluasi ulang `INV-01` s.d. `INV-13`.

---

## 2. Retest Matrix: Status Temuan Baseline (`fe339c57` → `b66b40a8`)

Verifikasi ulang terhadap seluruh 15 temuan dari `DEBUG_REPORT_2026-12-29.md`:

| ID Lama | Severity | Ringkasan Temuan | Remediation di `b66b40a8` | Bukti Kode Aktual di `b66b40a8` | Pelacakan Lanjutan |
|---|---|---|---|---|---|
| `DBS-BUG-001` | Critical | Risk Engine loss/DD/consecutive losses selalu `0.0` | **`Fixed (not retested)`** | `backend/app/risk/metrics.py:50-130` (`compute_account_risk_metrics`), dipanggil di `dual_ai_engine.py:803-810` & `pipeline.py:217-224` | — |
| `DBS-BUG-002` | Critical | `AttributeError` (`NoneType`) saat `symbol_specs_json` kosong di Dual-AI | **`Fixed (not retested)`** | `backend/app/decision/dual_ai_engine.py:698` (`broker_spec.point if broker_spec else 0.01`) | — |
| `DBS-BUG-003` | Critical | LLM sinkron di `POST /mt5/ea/market-data` memicu 5s EA timeout & blokir Auto-BE | **`Fixed (not retested)`** | `mt5_bridge.py:696-708` (`asyncio.create_task`) + `DBS_TRADE.mq5:426-438` (`RunLocalPositionProtection()` di `OnTick` & sebelum backoff `OnTimer`) | — |
| `DBS-BUG-004` | Critical | Konflik Dual-AI vs `ea_poll_commands` & `get_trading_status` + cycle stuck `APPROVED` | **`Fixed (not retested)`** | `mt5_bridge.py:968-1003` (`_block_command_safely`), `1040-1069` (`place_limit_usr:`/`place_market_usr:` & `DUAL_AI`), `trading.py:1230-1234` | — |
| `DBS-BUG-005` | High | Redis sinkron baru + `ping()` per request tanpa pool | **`Open`** *(Partially Fixed)* | Pool + 30s backoff + Lua INCR/EXPIRE sudah ada, namun masih `redis.Redis` sinkron (`rate_limit.py:65-73`) & `release()` non-atomik (`293-294`) | **`DBS-REL-001`** |
| `DBS-BUG-006` | High | Timestamp candle EA melabeli `TimeTradeServer()` sebagai UTC (`Z`) | **`Fixed (not retested)`** | `DBS_TRADE.mq5:63-67, 107, 112` (`GetSnappedServerUtcOffsetSec()` & `rates[i].time - srv_offset_sec`) | — |
| `DBS-BUG-007` | High | `TRADE_TRANSACTION_ORDER_DELETE` tidak memfilter `InpMagicNumber` | **`Fixed (not retested)`** | `DBS_TRADE.mq5:554-555` (`HistoryOrderGetInteger(trans.order, ORDER_MAGIC) != InpMagicNumber`) | — |
| `DBS-BUG-008` | High | `PollAndProcessCommands` EA hanya parse 1 objek JSON pertama | **`Open`** | `DBS_TRADE.mq5:298-302` masih memakai `StringFind(resp, "{")` .. `StringFind(resp, "}")` | **`DBS-TRD-003`** |
| `DBS-BUG-009` | High | Stale `now` pra-LLM pada cek TTL & dispatch Dual-AI | **`Fixed (not retested)`** | `dual_ai_engine.py:1744` meneruskan `now_utc=post_llm_now` | — |
| `DBS-BUG-010` | High | WebSocket 401 refresh skip `/auth/ws-ticket` & Android concurrent refresh storm | **`Fixed (not retested)`** | `web-app/src/api/client.ts:324-332` & `DbsNativeBridge.kt:369-384, 407-412` | — |
| `DBS-BUG-011` | Medium | `allow_overnight` & `max_holding_minutes` no-op di Risk Engine | **`Open`** | `backend/app/risk/engine.py:443-444` masih hanya memanggil `_policy_enabled(...)` | **`DBS-TRD-006`** |
| `DBS-BUG-012` | Medium | `create_idempotent_cancel_pending_command` menyisipkan `uuid4` | **`Open`** | `backend/app/trade_cycle/manager.py:389` masih menyisipkan `uuid.uuid4().hex[:8]` | **`DBS-BUG-016`** |
| `DBS-BUG-013` | Medium | Reconciler bypass `transition()` saat `APPROVED → POSITION_ACTIVE` | **`Fixed (not retested)`** | `backend/app/mt5_bridge/reconciler.py:104-107` kini memanggil `trade_cycle_manager.transition()` | — |
| `DBS-BUG-014` | Medium | Dead code & `NameError` di `monitoring/worker.py` | **`Fixed (not retested)`** | `backend/app/monitoring/worker.py:99-101` bersih | — |
| `DBS-BUG-015` | Low | Drift versi (`pyproject.toml`, `CHANGELOG.md`) & `/system/health` | **`Open`** *(Partially Fixed)* | `pyproject.toml` & `CHANGELOG.md` sudah `2.2.0`; `system.py:56` masih hardcode `"market_order_enabled": False` | **`DBS-BUG-018`** |

---

## 3. Evaluasi 13 Trading Safety Invariants (`INV-01` s.d. `INV-13`)

Sesuai aturan ketat Section 8: **hanya `PASS` jika ada bukti test dinamis nyata**, **`FAIL` jika pelanggaran terbukti di kode**, dan **`UNVERIFIED` jika review statis tanpa pelanggaran nyata**.

| ID | Invariant | Status | Bukti / Alasan Penilaian |
|---|---|---|---|
| **INV-01** | No order is sent without deterministic risk approval outside any AI model. | **`UNVERIFIED`** | Review statis: `RiskEngine.evaluate()` dipanggil di `pipeline.py:226` & `dual_ai_engine.py:812` sebelum pembuatan `TradeCommand`. Belum ada eksekusi test dinamis di sandbox. |
| **INV-02** | One signal ID produces at most one intended order, under retries, redelivery, and concurrent workers. | **`UNVERIFIED`** | Review statis: partial unique index `uq_trade_cycles_active_account`, `idempotency_key` pada `PLACE_PENDING_LIMIT`/`PLACE_MARKET_ORDER`, dan `StateStore.mqh` ada. Catatan: `StateStore.mqh` non-atomik (`DBS-REL-002`) dan `CANCEL_PENDING` non-idempoten (`DBS-BUG-016`). Uji konkurensi dinamis terblokir. |
| **INV-03** | Unknown execution outcome triggers reconciliation, never a blind resend. | **`UNVERIFIED`** | Review statis: `ea_ack_command` (`mt5_bridge.py:1132-1178`) & `ea_poll_commands` (`1010-1017`) masuk fail-closed `ERROR_LOCKED` saat retcode ambiguous / expired post-dispatch. Failure injection dinamis belum dijalankan. |
| **INV-04** | A failed or unconfirmed order is never reported or stored as successful. | **`UNVERIFIED`** | Review statis: `PendingOrder` & transisi `ORDER_PENDING` hanya dibuat setelah ack `EXECUTED` + `broker_order_ticket` (`mt5_bridge.py:1145-1167`). Belum diuji dinamis. |
| **INV-05** | Kill switch blocks new orders promptly, persists across restart, and only authorized users can change it. | **`UNVERIFIED`** | Review statis: persisten di `broker_accounts.emergency_stop_active`, user-scoped via `get_owned_account`, diblokir di `RiskEngine` & `ea_poll_commands`. **Catatan risiko High:** `DBS-TRD-003` (EA parser 1-objek menunda `CLOSE_POSITION` jika ada `CANCEL_PENDING`) & `DBS-TRD-004` (cycle `CREATED` tertinggal di `APPROVED` 20s). Belum diuji dinamis. |
| **INV-06** | Volume is computed from policy, respects min/max/step, and never exceeds the configured limit. Rounding never increases risk. | **`UNVERIFIED`** | Review statis: `lot/calculator.py:183-192` & `BrokerValidator.mqh:103-116, 340-353` menolak silent rounding dan memvalidasi min/max/step/margin. Belum diuji dinamis. |
| **INV-07** | Stop loss and take profit follow owner policy and are valid for direction, price, and stop level. | **`UNVERIFIED`** | Review statis: `risk/engine.py:446-501` & `BrokerValidator.mqh:118-168, 366-409` memvalidasi mandatory SL/TP, arah, sanity bounds, dan `STOPS_LEVEL`. Belum diuji dinamis. |
| **INV-08** | Stale signals, stale prices, and excessive spread or slippage are rejected. | **`UNVERIFIED`** | Review statis: `is_market_data_stale`, `check_price_drift`, `max_spread_points`, `max_market_slippage_points`, `GetSnappedServerUtcOffsetSec()` (`DBS_TRADE.mq5:63-67`), dan `post_llm_now` sudah terpasang. Belum diuji dinamis. |
| **INV-09** | AI timeout, malformed output, or disagreement between models results in no trade. | **`UNVERIFIED`** | Review statis: Dual-AI & Full-AI mengembalikan `NO_TRADE` / `DISAGREE` saat error/timeout/disagree. Belum diuji dengan mock failure injection dinamis. |
| **INV-10** | Daily loss, drawdown, and exposure limits hold across restarts, time zones, and concurrent signals. | **`UNVERIFIED`** | Review statis: `compute_account_risk_metrics` (`risk/metrics.py:50-130`) menghitung dari tabel persisten `deals` & `account_snapshots` dalam UTC. Catatan: `allow_overnight`/`max_holding_minutes` no-op (`DBS-TRD-006`). Belum diuji dinamis. |
| **INV-11** | One user cannot view, trigger, modify, or close anything on another user's account. | **`UNVERIFIED`** | Review statis: `get_owned_account(db, user_id=current_user.id, ...)` dan filter `user_id` terpasang di router. Belum diuji cross-user dinamis. |
| **INV-12** | Live trading needs an explicit, deliberate setting. Defaults and missing config mean demo or off. | **`FAIL`** | **Pelanggaran terbukti di kode (`DBS-TRD-001`):** EA (`DBS_TRADE.mq5:192-262`) tidak pernah memeriksa atau mengirim `AccountInfoInteger(ACCOUNT_TRADE_MODE)` (`DEMO`/`CONTEST`/`REAL`) ke backend, dan backend (`mt5_bridge.py:389-481`) tidak pernah memvalidasinya terhadap `BrokerAccount.environment`. Akun backend bertipe `DEMO` (default) dapat mengeksekusi order pada terminal MT5 `REAL` tanpa penolakan fail-closed. |
| **INV-13** | After disconnect or restart, positions are reconciled before new orders are accepted. | **`FAIL`** | **Pelanggaran terbukti di kode (`DBS-TRD-002`):** Saat EA offline, `monitoring/worker.py:49` hanya menyetel `connection_status = "OFFLINE"` tanpa mereset `reconciliation_status` (tetap `"OK"`). Saat EA reconnect/restart, `ea_heartbeat` (`mt5_bridge.py:398`) langsung menyetel `connection_status = "ONLINE"`, sementara `reconciliation_status` masih `"OK"` dari sesi sebelum disconnect. Order baru dapat disetujui `RiskEngine` (`risk/engine.py:365`) sebelum `POST /mt5/ea/reconcile-snapshot` baru berhasil diterima. |

---

## 4. Findings Register (`main` @ `b66b40a8`)

| ID | Severity | Component | Finding | Verification | Remediation | Exploitation Demonstrated | Priority |
|---|---|---|---|---|---|---|---|
| `DBS-TRD-001` | **High** | MT5 EA + Bridge | Tidak ada verifikasi `ACCOUNT_TRADE_MODE` MT5 vs `BrokerAccount.environment` (`INV-12` FAIL) | `Confirmed` | `Open` | `No` | **P0** |
| `DBS-TRD-002` | **High** | Worker + Bridge + Risk | Reconnect pasca-disconnect menerima order baru tanpa rekonsiliasi ulang (`INV-13` FAIL) | `Confirmed` | `Open` | `No` | **P0** |
| `DBS-TRD-003` | **High** | MT5 EA (`DBS_TRADE.mq5`) | `PollAndProcessCommands` hanya mem-parsing 1 objek JSON pertama & rentan karakter `}` | `Confirmed` | `Open` | `No` | **P1** |
| `DBS-TRD-004` | **High** | Backend (`trading.py`, `mt5_bridge.py`) | Emergency Stop: cycle `CREATED` tertinggal di `APPROVED`, `emg_cancel`/`emg_close` non-idempoten, & ORM stale di async pipeline | `Confirmed` | `Open` | `No` | **P1** |
| `DBS-REL-001` | **High** | Backend (`rate_limit.py`) | Redis client masih sinkron di event loop async & `InFlightAnalysisLock.release()` non-atomik | `Confirmed` | `Open` | `No` | **P1** |
| `DBS-TRD-005` | **Medium** | MT5 EA (`OrderExecutor.mqh`, `BrokerValidator.mqh`) | Fallback `ORDER_TIME_SPECIFIED` → `ORDER_TIME_GTC` & ketiadaan guard `ACCOUNT_MARGIN_MODE` (Netting vs Hedging) | `Confirmed` | `Open` | `No` | **P1** |
| `DBS-TRD-006` | **Medium** | Backend (`risk/engine.py`) | Kebijakan `allow_overnight` & `max_holding_minutes` masih no-op | `Confirmed` | `Open` | `No` | **P2** |
| `DBS-BUG-016` | **Medium** | Backend (`trade_cycle/manager.py`) | `create_idempotent_cancel_pending_command` non-idempoten karena `uuid4` pada `idempotency_key` | `Confirmed` | `Open` | `No` | **P2** |
| `DBS-REL-002` | **Medium** | MT5 EA (`StateStore.mqh`, `Config.mqh`) | `StateStore.SaveToDisk()` menimpa file non-atomik & nama file global `DBS_TRADE_state.dat` bersama antar-instance | `Confirmed` | `Open` | `No` | **P2** |
| `DBS-OPS-001` | **Medium** | Infra & CI (`entrypoint.sh`, `github-actions-ci.yml`) | `DBS_FORWARDED_ALLOW_IPS` default `127.0.0.1` (risiko bucket rate-limit tunggal) & CI actions tidak dipin SHA / di luar `.github/workflows/` | `Confirmed` | `Open` | `No` | **P2** |
| `DBS-BUG-017` | **Low** | Rust Core FFI (`lib.rs`, `backtest.rs`) | Field `CModeParams`/`CBrokerSpec` tidak divalidasi `is_finite()`, `expiry_secs` non-saturating, & loop backtest `O(N^2)` | `Confirmed` | `Open` | `No` | **P3** |
| `DBS-BUG-018` | **Low** | Backend (`system.py`) | `GET /api/v1/system/health` masih hardcode `"market_order_enabled": False` | `Confirmed` | `Open` | `No` | **P3** |

---

## 5. Detailed Findings

---

### `[DBS-TRD-001]` Tidak Ada Verifikasi `ACCOUNT_TRADE_MODE` MT5 (`DEMO` vs `REAL`) Terhadap `BrokerAccount.environment`

- **Severity:** High | **Verification:** `Confirmed` | **Remediation:** `Open`
- **Component:** MT5 EA + MT5 Bridge Backend | **Location:** `mt5-ea/DBS_TRADE.mq5:192-262` (`SyncSymbolSpecs`, `SendHeartbeat`), `backend/app/api/v1/mt5_bridge.py:389-481` (`ea_heartbeat`, `ea_symbol_specs`)
- **Production reachability:** Direct (setiap koneksi EA MT5 ke backend) | **Exploitation demonstrated:** `No`
- **Invariant / standard:** **`INV-12` (`FAIL`)**

#### Summary
Backend menyimpan status akun (`DEMO` vs `LIVE`) hanya sebagai label konfigurasi di database (`BrokerAccount.environment`). EA tidak pernah membaca atau mengirimkan `AccountInfoInteger(ACCOUNT_TRADE_MODE)` dari terminal MT5, sehingga jika operator salah memasang `InpClientId`/`InpClientSecret` akun `DEMO` pada terminal MT5 `REAL`, backend akan meloloskan order tanpa pernah meminta konfirmasi LIVE (`ENABLE LIVE DBS TRADE`) dan tanpa validasi `live_trading_enabled`.

#### Preconditions and trigger
1. User membuat akun bertipe `DEMO` di DBS TRADE (`environment="DEMO"`, `live_trading_enabled=False`) dan menyalin kredensial EA.
2. Operator tanpa sengaja melampirkan `DBS_TRADE.mq5` dengan kredensial tersebut pada terminal MT5 yang login ke akun broker **REAL**.
3. EA mengirim `POST /mt5/ea/heartbeat` dan `POST /mt5/ea/symbol-specs` tanpa field `account_trade_mode`.
4. `RiskEngine.evaluate()` (`risk/engine.py:348-356`) melihat `ctx.environment == "DEMO"` dan langsung meloloskan `DEMO_ENVIRONMENT`.

#### Evidence and reproduction
- `mt5-ea/DBS_TRADE.mq5:232-262`: `SendHeartbeat()` hanya mengirim `balance`, `equity`, `margin`, `free_margin`, `margin_level`, `floating_pl`, dll. — tidak ada `AccountInfoInteger(ACCOUNT_TRADE_MODE)`.
- `backend/app/api/v1/mt5_bridge.py:389-460`: `ea_heartbeat()` tidak menerima maupun membandingkan mode akun terminal MT5 dengan `acct.environment`.

#### Impact
Eksekusi order otomatis dengan uang asli (`REAL`) melewati seluruh gerbang aktivasi LIVE (`activate-live`, `live_risk_confirmed_at`, dan `live_market_execution_confirmed_at`).

#### Root cause
Absennya pelaporan `ACCOUNT_TRADE_MODE` di protokol EA Bridge dan absennya cross-check fail-closed di backend & `BrokerValidator.mqh`.

#### Recommended fix
1. Di `mt5-ea/DBS_TRADE.mq5:SendHeartbeat()`, kirim field `"account_trade_mode"` (`"DEMO"` untuk `ACCOUNT_TRADE_MODE_DEMO`, `"CONTEST"` untuk `ACCOUNT_TRADE_MODE_CONTEST`, `"REAL"` untuk `ACCOUNT_TRADE_MODE_REAL`).
2. Di `backend/app/api/v1/mt5_bridge.py:ea_heartbeat()`, jika `payload.account_trade_mode == "REAL"` sedangkan `acct.environment.upper() != "LIVE"` (atau sebaliknya `DEMO` vs `LIVE`), set `conn.connection_status = "DEGRADED"`, `conn.reconciliation_status = "MISMATCH"`, catat `AuditLog` (`CRITICAL`), dan tolak eksekusi baru (fail-closed) hingga mismatch diperbaiki.

#### Regression test
Test unit/integrasi `POST /mt5/ea/heartbeat` dengan `account_trade_mode="REAL"` pada `BrokerAccount(environment="DEMO")` harus memicu `reconciliation_status="MISMATCH"` dan menolak order di `RiskEngine`.

---

### `[DBS-TRD-002]` Reconnect Pasca-Disconnect Menerima Order Baru Tanpa Rekonsiliasi Ulang

- **Severity:** High | **Verification:** `Confirmed` | **Remediation:** `Open`
- **Component:** Monitoring Worker + MT5 Bridge + Risk Engine | **Location:** `backend/app/monitoring/worker.py:49` (`check_stale_heartbeats_once`), `backend/app/api/v1/mt5_bridge.py:398` (`ea_heartbeat`), `backend/app/risk/engine.py:365` (`RiskEngine.evaluate`), `backend/app/decision/dual_ai_engine.py:819`, `backend/app/decision/pipeline.py:233`
- **Production reachability:** Direct (setiap kali VPS/MT5 disconnect atau restart) | **Exploitation demonstrated:** `No`
- **Invariant / standard:** **`INV-13` (`FAIL`)**

#### Summary
Ketika koneksi EA terputus lalu menyambung kembali (atau MT5 restart), status `reconciliation_status` di database tetap tertinggal di `"OK"` dari sesi sebelum disconnect. Begitu heartbeat pertama masuk, backend langsung menandai EA `ONLINE` + `reconciliation_status == "OK"`, sehingga order baru bisa disetujui dan dikirim sebelum snapshot posisi/pending MT5 pasca-disconnect selesai direkonsiliasi.

#### Preconditions and trigger
1. EA sebelumnya `ONLINE` dengan `reconciliation_status = "OK"`.
2. Koneksi internet VPS terputus selama 2 menit; `worker.py:49` mengubah `conn.connection_status = "OFFLINE"`, tetapi `conn.reconciliation_status` tetap `"OK"`. Di MT5, posisi lama terkena SL atau trader membuka order manual.
3. Koneksi pulih; `SendHeartbeat()` (`DBS_TRADE.mq5:397` / `446`) tiba lebih dulu atau `SendReconcileSnapshot()` gagal/timeout sesaat.
4. `ea_heartbeat()` (`mt5_bridge.py:398`) menyetel `conn.connection_status = "ONLINE"`.
5. Pipeline keputusan mengecek `is_ea_online_and_fresh(...)` (`True`) dan `mt5_conn.reconciliation_status == "OK"` (`True`) — order baru disetujui tanpa menunggu rekonsiliasi pasca-disconnect.

#### Evidence and reproduction
- `backend/app/monitoring/worker.py:49`: hanya mengubah `conn.connection_status = "OFFLINE"`, tidak menyentuh `conn.reconciliation_status`.
- `backend/app/api/v1/mt5_bridge.py:398`: `conn.connection_status = "ONLINE" if payload.terminal_connected else "DEGRADED"` tanpa mengecek apakah sebelumnya `OFFLINE`/`DEGRADED` dan tanpa mereset `reconciliation_status`.
- `backend/app/decision/dual_ai_engine.py:819` & `pipeline.py:233`: hanya mengecek `mt5_conn.reconciliation_status == "OK"` tanpa memeriksa kesegaran `mt5_conn.last_reconciliation_at`.

#### Impact
Order baru dapat dikirim berdasarkan state database basi setelah disconnect/restart, berisiko membuka posisi ganda atau melanggar Single Active Trade Cycle Lock.

#### Root cause
State `reconciliation_status` tidak diinvalidasi saat koneksi beralih ke `OFFLINE`/`DEGRADED` dan tidak ada pengecekan freshness terhadap `last_reconciliation_at` pada `RiskEngine`.

#### Recommended fix
1. Di `backend/app/monitoring/worker.py:49`, saat menandai `conn.connection_status = "OFFLINE"`, set juga `conn.reconciliation_status = "PENDING_RECONCILE"`.
2. Di `backend/app/api/v1/mt5_bridge.py:ea_heartbeat()`, jika `not payload.terminal_connected` atau status sebelumnya `!= "ONLINE"`, set `conn.reconciliation_status = "PENDING_RECONCILE"` hingga `reconcile_mt5_snapshot()` menyetel `"OK"` kembali.
3. Di `risk/metrics.py`, tambahkan validasi kesegaran `last_reconciliation_at` (mis. `<= max(ea_heartbeat_stale_seconds * 2, 60)` detik pada non-test) bersama `reconciliation_status == "OK"`.

#### Regression test
Simulasikan `check_stale_heartbeats_once()` → `POST /mt5/ea/heartbeat` (tanpa `reconcile-snapshot`) → verifikasi `RiskEngine.evaluate()` menolak dengan `BROKER_RECONCILIATION_UNVERIFIED` sampai `POST /mt5/ea/reconcile-snapshot` sukses.

---

### `[DBS-TRD-003]` EA `PollAndProcessCommands` Hanya Mem-parsing 1 Objek JSON Pertama & Rentan Karakter `}` *(Lanjutan `DBS-BUG-008`)*

- **Severity:** High | **Verification:** `Confirmed` | **Remediation:** `Open`
- **Component:** MT5 EA | **Location:** `mt5-ea/DBS_TRADE.mq5:298-302` (`PollAndProcessCommands`)
- **Production reachability:** Direct (setiap polling 3 detik, krusial saat Emergency Stop) | **Exploitation demonstrated:** `No`
- **Invariant / standard:** `INV-05`, Section 9.4

#### Summary
`PollAndProcessCommands()` masih mengekstrak objek JSON pertama secara naif menggunakan `StringFind(resp, "{")` dan `StringFind(resp, "}")`. Jika backend mengembalikan lebih dari 1 command (mis. `CANCEL_PENDING` + `CLOSE_POSITION` dari Emergency Stop), command ke-2 diabaikan hingga siklus poll berikutnya; dan jika field string mengandung `}`, JSON terpotong di tengah.

#### Preconditions and trigger
1. User mengaktifkan Emergency Stop dengan `cancel_pending_orders=True` dan `confirm_close_open_positions=True` (atau ada 2 command `CREATED` bersamaan).
2. `POST /mt5/ea/commands/poll` mengembalikan array JSON `[cmd1, cmd2]`.
3. `DBS_TRADE.mq5:298-300` hanya memproses `cmd1` dan mengabaikan `cmd2`.

#### Evidence and reproduction
- `mt5-ea/DBS_TRADE.mq5:298-302`:
  ```mql5
  int obj_start = StringFind(resp, "{");
  int obj_end   = StringFind(resp, "}", obj_start);
  if(obj_start < 0 || obj_end < 0) return;
  string obj = StringSubstr(resp, obj_start, obj_end - obj_start + 1);
  ```

#### Impact
Penutupan posisi darurat (`CLOSE_POSITION`) tertunda minimal 3 detik (atau terus tertunda bila `cmd1` gagal di-ack dan tetap kembali sebagai `DISPATCHED`), meningkatkan risiko slippage/loss saat volatilitas tinggi.

#### Root cause
Asumsi tunggal-objek pada parser string naif tanpa pelacakan kedalaman kurung kurawal (`depth`) dan state string quote.

#### Recommended fix
Ganti baris `298-382` di `mt5-ea/DBS_TRADE.mq5` dengan loop scanner berbasis `depth` (melacak `in_string` dan `escaped`) untuk mengekstrak dan mengeksekusi setiap objek `{...}` dalam array JSON `resp` secara berurutan dalam satu siklus poll.

#### Regression test
Uji parser dengan array 2 command (`CANCEL_PENDING` + `CLOSE_POSITION`) dan dengan karakter `}` di dalam field `"comment"` untuk memastikan keduanya tereksekusi & di-ack dalam 1 siklus.

---

### `[DBS-TRD-004]` Emergency Stop: Cycle `CREATED` Tertinggal di `APPROVED`, `emg_cancel`/`emg_close` Non-Idempoten, & ORM Stale di Async Pipeline

- **Severity:** High | **Verification:** `Confirmed` | **Remediation:** `Open`
- **Component:** Backend Trading & MT5 Bridge | **Location:** `backend/app/api/v1/trading.py:1342-1419` (`emergency_stop`), `backend/app/api/v1/mt5_bridge.py:494-558` (`_run_ea_pipeline_for_account`)
- **Production reachability:** Direct (saat user memicu Emergency Stop) | **Exploitation demonstrated:** `No`
- **Invariant / standard:** `INV-05`, `INV-02`

#### Summary
Terdapat 3 celah terkait pada alur Emergency Stop:
1. Jika Emergency Stop membatalkan command in-flight berstatus `CREATED` (`cancelled_dispatched == False`), `TradeCycle` yang sudah di state `APPROVED` (`is_active_lock=True`) **tidak** ditransisikan ke `CycleState.CANCELLED`, sehingga menggantung hingga reconciler 20 detik berikutnya salah menandainya `EXPIRED`.
2. `emg_cancel` (`trading.py:1379`) dan `emg_close` (`trading.py:1408`) menyisipkan `uuid.uuid4().hex[:8]` pada `idempotency_key` tanpa cek existing command, sehingga double-click Emergency Stop menggandakan command di antrean EA.
3. `_run_ea_pipeline_for_account()` (`mt5_bridge.py:494`) memuat objek ORM `acct` sekali sebelum LLM berjalan 15–60 detik; jika Emergency Stop ditekan di tengah panggilan LLM, `acct.emergency_stop_active` di memori task masih `False` saat `RiskEngine.evaluate()` dipanggil (meski akhirnya tertahan di `ea_poll_commands:1044`, cycle lock & command sempat terbuat sia-sia).

#### Evidence and reproduction
- `backend/app/api/v1/trading.py:1342-1363`: hanya memanggil `fail_closed_error_lock` jika `cancelled_dispatched` adalah `True`; tidak ada cabang `elif active_cycle.state == CycleState.APPROVED.value:` untuk membatalkan cycle saat semua command masih `CREATED`.
- `backend/app/api/v1/trading.py:1379, 1408`: `idempotency_key=f"emg_cancel:{active_cycle.id}:{uuid.uuid4().hex[:8]}"` dan `f"emg_close:{active_cycle.id}:{uuid.uuid4().hex[:8]}"`.
- `backend/app/api/v1/mt5_bridge.py:494-558`: `acct` dimuat di awal fungsi tanpa `await bg_db.refresh(acct)` sebelum `acquire_lock`/`risk_engine.evaluate`.

#### Impact
Lock siklus trading menggantung 20 detik pasca-Emergency Stop, duplikasi command darurat saat retry/double-click, dan potensi pembuatan `TradeCycle`/`TradeCommand` sementara setelah Emergency Stop aktif.

#### Root cause
Penanganan state `APPROVED` saat cancel pra-dispatch tidak seragam dengan `_block_command_safely()`, `idempotency_key` memakai UUID acak, dan ORM `acct` tidak di-refresh pasca-LLM.

#### Recommended fix
1. Di `trading.py:1356`, tambahkan cabang `elif cancelled_inflight_ids and active_cycle is not None and active_cycle.state == CycleState.APPROVED.value:` untuk mentransisikan cycle ke `CycleState.CANCELLED` (`broker_verified_closed=True`).
2. Di `trading.py:1379, 1408`, cek existing `TradeCommand` dengan `status.in_(["CREATED", "DISPATCHED"])` untuk `(trade_cycle_id, action)` sebelum membuat `CANCEL_PENDING`/`CLOSE_POSITION` baru.
3. Di `dual_ai_engine.py:dispatch_dual_ai_run_to_mt5()` (sebelum `acquire_lock`) dan `pipeline.py` (sebelum `RiskEngine.evaluate`), lakukan `await db.refresh(account)` untuk memastikan flag `emergency_stop_active` dan `auto_trading_enabled` selalu mutakhir.

#### Regression test
Test: buat cycle `APPROVED` + command `CREATED` → panggil `POST /trading/emergency-stop` 2x → verifikasi cycle langsung `CANCELLED` (`is_active_lock=False`) dan tidak ada command duplikat.

---

### `[DBS-REL-001]` Redis Client Sinkron di Async Event Loop & Non-Atomic `InFlightAnalysisLock.release()` *(Lanjutan `DBS-BUG-005`)*

- **Severity:** High | **Verification:** `Confirmed` | **Remediation:** `Open`
- **Component:** Backend Core (`rate_limit.py`) | **Location:** `backend/app/core/rate_limit.py:65-73, 286-298` (`_get_shared_redis_client`, `InFlightAnalysisLock.release`)
- **Production reachability:** Direct (saat `REDIS_URL` aktif di produksi/Docker) | **Exploitation demonstrated:** `No`
- **Invariant / standard:** Section 9.7 (blocking calls in async code, race conditions)

#### Summary
Meskipun `rate_limit.py` di v2.2.0 telah beralih ke singleton pooled client dengan cooldown 30s dan Lua atomic `INCR+EXPIRE`, dua masalah tetap ada:
1. Client masih menggunakan `redis.Redis` **sinkron** (`socket_connect_timeout=0.5`, `socket_timeout=0.5`) yang dipanggil langsung di dalam coroutine async FastAPI — mem-block seluruh event loop hingga 500ms setiap kali Redis melambat atau saat probe reconnect setiap 30 detik.
2. `InFlightAnalysisLock.release()` baris `293-294` memakai pola non-atomik `if rclient.get(rkey) == token: rclient.delete(rkey)`. Jika TTL lock (180s) habis tepat antara `GET` dan `DELETE` lalu worker lain mengakuisisi lock dengan token baru, `DELETE` dari worker lama akan menghapus lock milik worker baru.

#### Evidence and reproduction
- `backend/app/core/rate_limit.py:65-73`: `client = redis.Redis.from_url(...)` lalu `client.ping()` secara sinkron.
- `backend/app/core/rate_limit.py:293-294`:
  ```python
  if rclient.get(rkey) == token:
      rclient.delete(rkey)
  ```

#### Impact
Event loop stalling hingga 500ms saat Redis terganggu (memicu latensi/timeout EA) dan potensi eksekusi analisis Dual-AI ganda secara bersamaan jika lock milik worker baru terhapus oleh worker lama.

#### Root cause
Penggunaan `GET` + `DELETE` terpisah alih-alih Lua script compare-and-delete, serta penggunaan client Redis sinkron di jalur async.

#### Recommended fix
1. Ganti `rate_limit.py:293-294` dengan Lua atomic compare-and-delete:
   `if redis.call('GET', KEYS[1]) == ARGV[1] then return redis.call('DEL', KEYS[1]) else return 0 end`.
2. Kurangi `socket_connect_timeout`/`socket_timeout` ke `0.15` detik (atau migrasikan ke `redis.asyncio` pada refactor minor berikutnya) agar tidak menahan event loop.

#### Regression test
Unit test `InFlightAnalysisLock.release()` memastikan token lama tidak pernah menghapus key ketika value di Redis sudah berubah menjadi token baru.

---

### `[DBS-TRD-005]` EA Fallback `ORDER_TIME_GTC` & Ketiadaan Guard `ACCOUNT_MARGIN_MODE` (Netting vs Hedging)

- **Severity:** Medium | **Verification:** `Confirmed` | **Remediation:** `Open`
- **Component:** MT5 EA (`OrderExecutor.mqh`, `BrokerValidator.mqh`) | **Location:** `mt5-ea/Include/OrderExecutor.mqh:98-107`, `mt5-ea/Include/BrokerValidator.mqh:40-52`
- **Production reachability:** Conditional (broker menolak `ORDER_TIME_SPECIFIED` atau akun bertipe Netting) | **Exploitation demonstrated:** `No`
- **Invariant / standard:** `INV-08`, Section 9.4

#### Summary
1. Di `OrderExecutor.mqh:98-107`, bila broker mengembalikan `TRADE_RETCODE_INVALID_EXPIRATION`, EA secara diam-diam mengirim ulang order sebagai `ORDER_TIME_GTC` (Good-Till-Cancelled, tanpa expiry di broker). Jika backend/EA offline setelahnya, pending order basi tetap hidup di broker dan bisa terisi berjam-jam/berhari-hari kemudian pada kondisi market berbeda.
2. Di `BrokerValidator.mqh:40-52`, `CountDbsOpenPositions()` hanya menghitung posisi dengan `POSITION_MAGIC == InpMagicNumber` tanpa memeriksa `AccountInfoInteger(ACCOUNT_MARGIN_MODE)`. Pada akun **Netting** (`ACCOUNT_MARGIN_MODE_RETAIL_NETTING` / `EXCHANGE`), jika trader memiliki posisi manual pada `InpSymbol` (`magic == 0`), EA tetap meloloskan order baru yang akan di-netting (digabung/dikurangi) dengan posisi manual trader dan mewarisi `magic == 0`.

#### Evidence and reproduction
- `mt5-ea/Include/OrderExecutor.mqh:98-107`: retry dengan `ORDER_TIME_GTC, 0` saat `retcode_out == TRADE_RETCODE_INVALID_EXPIRATION`.
- `mt5-ea/Include/BrokerValidator.mqh:40-52`: tidak ada pengecekan `ACCOUNT_MARGIN_MODE` maupun posisi non-DBS pada akun Netting.

#### Impact
Pending order tanpa batas waktu kedaluwarsa di sisi broker, atau penggabungan posisi EA dengan posisi manual pada akun MT5 Netting yang merusak tracking `POSITION_MAGIC` & SL/TP.

#### Root cause
Fallback GTC terlalu permisif dan desain validator EA mengasumsikan semua akun MT5 bertipe Hedging.

#### Recommended fix
1. Di `OrderExecutor.mqh:98-107`, hapus fallback `ORDER_TIME_GTC` (atau batasi hanya ke `ORDER_TIME_TODAY` jika broker mendukung) agar kegagalan expiry ditolak fail-closed.
2. Di `BrokerValidator.mqh`, pada `ValidatePendingLimitCommand` & `ValidateMarketOrderCommand`, jika `AccountInfoInteger(ACCOUNT_MARGIN_MODE) != ACCOUNT_MARGIN_MODE_RETAIL_HEDGING`, tolak entry bila terdapat posisi terbuka apa pun pada `cmd.symbol` (tanpa filter `InpMagicNumber`).

---

### `[DBS-TRD-006]` Kebijakan `allow_overnight` & `max_holding_minutes` Masih No-Op di Risk Engine *(Lanjutan `DBS-BUG-011`)*

- **Severity:** Medium | **Verification:** `Confirmed` | **Remediation:** `Open`
- **Component:** Backend Risk Engine | **Location:** `backend/app/risk/engine.py:443-444` (`RiskEngine.evaluate`)
- **Production reachability:** Direct | **Exploitation demonstrated:** `No`
- **Invariant / standard:** `INV-10`

#### Summary
Baris `443-444` hanya memanggil `_policy_enabled("allow_overnight")` dan `_policy_enabled("max_holding_minutes")` tanpa evaluasi aktual. Parameter yang dikonfigurasi user di UI/API tidak pernah memblokir entry menjelang rollover malam maupun memberi peringatan durasi holding.

#### Evidence and reproduction
- `backend/app/risk/engine.py:443-444`:
  ```python
  _policy_enabled("allow_overnight")
  _policy_enabled("max_holding_minutes")
  ```

#### Impact
User mengira proteksi overnight dan batas durasi holding aktif pada mode `PROTECTED`/`CUSTOM`, padahal sistem tidak pernah menegakkannya.

#### Root cause
Stub pemeriksaan policy tidak pernah dilengkapi logika penegakan.

#### Recommended fix
Tambahkan pengecekan `if _policy_enabled("allow_overnight") and not ctx.allow_overnight and now.hour >= 21: rejected.append("OVERNIGHT_TRADING_BLOCKED")` di `risk/engine.py:443`, serta pengecekan notifikasi `max_holding_minutes` di `monitoring/worker.py` (peringatan non-destruktif tanpa force-close otomatis).

---

### `[DBS-BUG-016]` `create_idempotent_cancel_pending_command` Non-Idempoten *(Lanjutan `DBS-BUG-012`)*

- **Severity:** Medium | **Verification:** `Confirmed` | **Remediation:** `Open`
- **Component:** Backend Trade Cycle Manager | **Location:** `backend/app/trade_cycle/manager.py:381-406`
- **Production reachability:** Direct (saat fungsi cancel pending dipanggil ulang) | **Exploitation demonstrated:** `No`
- **Invariant / standard:** `INV-02`

#### Summary
`idem_key = f"cancel_pending:{cycle.id}:{reason_tag}:{uuid.uuid4().hex[:8]}"` menghasilkan key unik baru setiap panggilan dan tidak mengecek `TradeCommand` existing, sehingga retry menciptakan command `CANCEL_PENDING` duplikat.

#### Evidence and reproduction
- `backend/app/trade_cycle/manager.py:389`: menyisipkan `uuid.uuid4().hex[:8]` tanpa query `select(TradeCommand)` sebelumnya.

#### Impact
Duplikasi antrean `CANCEL_PENDING` dan penimpaan `cycle.active_command_id`.

#### Root cause
Penggunaan UUID acak pada key idempotensi.

#### Recommended fix
Gunakan `idem_key = f"cancel_pending:{cycle.id}:{reason_tag}"` dan kembalikan existing `TradeCommand` jika sudah ada dengan `status.in_(["CREATED", "DISPATCHED"])`.

---

### `[DBS-REL-002]` `StateStore.mqh` Menimpa File Non-Atomik & Nama File Global Bersama Antar-Instance EA

- **Severity:** Medium | **Verification:** `Confirmed` | **Remediation:** `Open`
- **Component:** MT5 EA (`StateStore.mqh`, `Config.mqh`) | **Location:** `mt5-ea/Include/StateStore.mqh:15-25`, `mt5-ea/Include/Config.mqh:22`
- **Production reachability:** Conditional (crash terminal saat menulis state atau >1 EA di terminal yang sama) | **Exploitation demonstrated:** `No`
- **Invariant / standard:** `INV-02`, Section 9.4

#### Summary
`DBS_STATE_FILE` di-hardcode sebagai `"DBS_TRADE_state.dat"` (tidak memuat `InpClientId`/`InpMagicNumber`) dan `SaveToDisk()` langsung membuka file dengan `FILE_WRITE` (truncating in-place). Jika terminal crash di tengah penulisan, daftar executed command IDs hilang; jika 2 EA dijalankan pada 1 terminal MT5, keduanya saling menimpa state file.

#### Evidence and reproduction
- `mt5-ea/Include/Config.mqh:22`: `#define DBS_STATE_FILE "DBS_TRADE_state.dat"`.
- `mt5-ea/Include/StateStore.mqh:17-24`: `FileOpen(DBS_STATE_FILE, FILE_WRITE | FILE_TXT | FILE_ANSI)` langsung tanpa file sementara + `FileMove(..., FILE_REWRITE)`.

#### Impact
Potensi kehilangan catatan idempotensi lokal EA pasca-crash atau tabrakan antar-instance EA di satu VPS.

#### Root cause
Nama file statis global dan penulisan file non-atomik.

#### Recommended fix
Bentuk nama file per-instance (mis. `StringFormat("DBS_TRADE_state_%I64d_%s.dat", InpMagicNumber, InpSymbol)`) dan tulis ke file `.tmp` lalu ganti atomik dengan `FileMove(tmp_name, 0, final_name, FILE_REWRITE)`.

---

### `[DBS-OPS-001]` Reverse Proxy `DBS_FORWARDED_ALLOW_IPS` Default `127.0.0.1` & CI/CD Action Pinning

- **Severity:** Medium | **Verification:** `Confirmed` | **Remediation:** `Open`
- **Component:** Infrastructure & CI/CD | **Location:** `infrastructure/docker/entrypoint.sh:8`, `backend/app/auth/dependencies.py:116`, `infrastructure/ci/github-actions-ci.yml:20-68`
- **Production reachability:** Conditional (deploy di belakang reverse proxy non-loopback seperti Docker bridge/Railway/Caddy container) | **Exploitation demonstrated:** `No`
- **Invariant / standard:** Section 9.6

#### Summary
1. `entrypoint.sh:8` menyetel default `DBS_FORWARDED_ALLOW_IPS=127.0.0.1`. Pada deploy Docker Compose/Railway di mana reverse proxy berada di IP container/private subnet (bukan `127.0.0.1`), Uvicorn akan mengabaikan `X-Forwarded-For` sehingga `request.client.host` di `enforce_auth_rate_limit` (`auth/dependencies.py:116`) menjadi IP proxy tunggal — seluruh pengguna berbagi 1 bucket rate limit login (20 req/menit) dan satu pengguna dapat memicu 429 untuk semua pengguna lain.
2. `infrastructure/ci/github-actions-ci.yml` menggunakan mutable tags (`actions/checkout@v4`, `actions/setup-python@v5`, `actions/setup-node@v4`, `dtolnay/rust-toolchain@stable`) alih-alih commit SHA penuh, serta terletak di `infrastructure/ci/` (tidak otomatis dieksekusi oleh GitHub Actions kecuali disalin ke `.github/workflows/`).

#### Evidence and reproduction
- `infrastructure/docker/entrypoint.sh:8`: `FORWARDED_IPS="${DBS_FORWARDED_ALLOW_IPS:-127.0.0.1}"`.
- `infrastructure/ci/github-actions-ci.yml:20,21,35,36,40,67,68`: mutable action tags.

#### Impact
Potensi DoS autentikasi lintas pengguna pada deployment belakang proxy container, dan risiko supply-chain CI jika tag GitHub Action dibajak.

#### Root cause
Default loopback untuk `--forwarded-allow-ips` dan workflow CI belum dipin ke SHA & belum ditempatkan di `.github/workflows/`.

#### Recommended fix
Dokumentasikan & set eksplisit `DBS_FORWARDED_ALLOW_IPS` sesuai CIDR reverse proxy (mis. IP container Caddy/Nginx) pada panduan deploy VPS/Docker; pin seluruh `uses:` di CI ke commit SHA penuh dan tempatkan workflow aktif di `.github/workflows/ci.yml`.

---

### `[DBS-BUG-017]` Rust Core FFI: Validasi `is_finite()` pada Struct Parameter, `expiry_secs` Non-Saturating, & Kompleksitas `O(N^2)` Backtest

- **Severity:** Low | **Verification:** `Confirmed` | **Remediation:** `Open`
- **Component:** Native Rust Quant Core (`rust-core/dbs_core_rs`) | **Location:** `rust-core/dbs_core_rs/src/lib.rs:312-374`, `rust-core/dbs_core_rs/src/backtest.rs:139, 141-287`
- **Production reachability:** Low (API `strategies.py:83, 96, 101` sudah memvalidasi `allow_inf_nan=False`, `max_length=5000`, dan memakai `asyncio.to_thread`) | **Exploitation demonstrated:** `No`
- **Invariant / standard:** Section 9.1, 9.7

#### Summary
Audit mendalam pada seluruh modul Rust Core (`lib.rs`, `indicators.rs`, `smc.rs`, `strategy.rs`, `backtest.rs`, `types.rs`) dan `backend/app/rust_core/bridge.py` menyimpulkan:
- **Memori & Panic Safety:** Baik — seluruh 11 `extern "C"` dibungkus `catch_unwind`, `MAX_CANDLES = 200_000`, `try_reserve_exact`, `swings_count <= swings_cap`, `#[repr(C)]` layout cocok 100% dengan `ctypes.Structure`, dan `dbs_free_backtest` selalu dipanggil di `finally:`. Non-repainting (`&candles[..=i]`, `confirmed_at < idx`) dan staging `0o700` terverifikasi baik.
- **Celah Hardening Tersisa:**
  1. `dbs_run_backtest` & `dbs_evaluate_strategy` tidak memvalidasi `is_finite()` pada field `CBrokerSpec` (`commission_per_lot_roundtrip`, `swap_per_night_per_lot`, `slippage_points`) dan `CModeParams` (`score_threshold`, `min_risk_reward`, `atr_multiplier`, `max_spread_points`, `w_*`). Jika FFI dipanggil langsung dengan `NaN`/`Inf`, hasil `balance`/`max_dd_pct` tercemar `NaN`.
  2. `backtest.rs:139`: `params.pending_order_expiry_minutes * 60` tidak memakai `saturating_mul(60)` (risiko overflow `i64` untuk nilai ekstrem).
  3. `backtest.rs:260-266`: memanggil `evaluate_strategy_setup_core(&candles[..=i], ...)` di setiap bar → kompleksitas `O(N^2)` (aman via API karena `max_length=5000`, tetapi tidak cocok dengan batas FFI `MAX_CANDLES=200_000`).

#### Recommended fix
Tambahkan helper `CModeParams::is_valid()` & `CBrokerSpec::is_valid()` yang memverifikasi `is_finite()` pada seluruh field `f64` di pintu masuk FFI `lib.rs`, ganti `* 60` menjadi `.saturating_mul(60)` di `backtest.rs:139`, dan batasi `MAX_BACKTEST_CANDLES = 20_000` di `dbs_run_backtest` (atau gunakan rolling window tetap pada evaluasi bar).

---

### `[DBS-BUG-018]` Drift Metadata `GET /api/v1/system/health` *(Lanjutan `DBS-BUG-015`)*

- **Severity:** Low | **Verification:** `Confirmed` | **Remediation:** `Open`
- **Component:** Backend System Router | **Location:** `backend/app/api/v1/system.py:56` (`system_health`)
- **Production reachability:** Direct | **Exploitation demonstrated:** `No`
- **Invariant / standard:** Section 9.1

#### Summary
`GET /api/v1/system/health` masih mengembalikan `"market_order_enabled": False` secara hardcode meskipun fitur opt-in market execution (`BUY_NOW`/`SELL_NOW`) telah aktif per akun untuk `FULL_AI`, `HYBRID`, dan `DUAL_AI`.

#### Recommended fix
Tambahkan field `"market_order_policy": "opt_in_per_account"` pada `components` di `backend/app/api/v1/system.py:56` sambil mempertahankan `"market_order_enabled": False` untuk kompatibilitas backward test lama.

---

## 6. Test & Scan Status (Disclosed Honestly)

| Suite / Tool | Status | Keterangan |
|---|---|---|
| `pytest -q` (Backend Phases 1–13) | **BLOCKED** | `python.exe` tidak dapat diakses di sandbox (`ResourceUnavailable`) |
| `ruff check` / `mypy` | **BLOCKED** | Tidak tersedia di sandbox |
| `cargo test --offline` (`rust-core/dbs_core_rs`) | **BLOCKED** | `cargo 1.100.1` ada, namun akses baca `G:\App\dbs-trade` ditolak OS (`os error 5`) |
| `npm audit` / `tsc --noEmit` (`web-app`) | **BLOCKED** | Akses baca `G:\App\dbs-trade` ditolak OS |
| MetaEditor Compile (`mt5-ea`) | **NOT RUN** | Tidak ada MetaEditor di sandbox |
| Static Code Review (Read-Only) | **COMPLETED** | Seluruh 10 area prioritas P1/P2, 15 bug baseline, Rust Core FFI, dan 13 Invariants diaudit baris-demi-baris |

---

*Laporan ini disusun secara read-only oleh `dbs-debugger` pada commit `b66b40a8bd5f522fb6b6cb17af935b13639255ce` sebagai handoff langsung untuk `dbs-fixer`.*
