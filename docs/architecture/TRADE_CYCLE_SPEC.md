# DBS TRADE — Single Active Trade Cycle Specification

Versi: 1.0 | Status: Core Safety Invariant (Non-Disableable)

## 1. Aturan Inti

> **1 Sinyal Valid → 1 Pending Limit Order → 1 Posisi Aktif → Close Terverifikasi dari MT5 → Lepas Lock → Analisis Setup Baru**

Aturan yang tidak dapat dinonaktifkan di semua mode (`SCALPING`, `INTRADAY`, `SWING`):
1. Maksimal **1 pending order aktif** per akun broker.
2. Maksimal **1 posisi aktif** per akun broker.
3. Pending order dihitung sebagai **cycle aktif** meskipun belum terisi (*unfilled*).
4. Selama lock aktif (`is_active_lock = true`), sistem **dilarang** menganalisis setup baru untuk eksekusi dan **dilarang** memanggil AI untuk setup lain.
5. Dilarang melakukan stacking, averaging, martingale, grid, atau membuka posisi kedua.
6. Perubahan Trading Mode saat cycle aktif **tidak mengubah** lot, SL, TP, atau parameter cycle berjalan, dan **tidak membatalkan** pending order secara diam-diam. Mode baru disimpan pada `pending_next_mode` dan diterapkan hanya setelah cycle kembali ke `IDLE`.
7. Lock **tidak pernah** dilepas hanya karena timeout komunikasi, restart, atau status lokal. Penutupan/pembatalan wajib diverifikasi dari snapshot/event MT5.
8. Jika status broker tidak diketahui atau terjadi mismatch rekonsiliasi → masuk status **`ERROR_LOCKED`** (fail-closed) dan pertahankan lock (`is_active_lock = true`) hingga rekonsiliasi bersih.

---

## 2. State Machine (12 Status Wajib)

```mermaid
stateDiagram-v2
    [*] --> IDLE
    IDLE --> CANDIDATE_DETECTED : Local scanner detects valid setup\n(Acquire PG Lock)

    CANDIDATE_DETECTED --> AI_PENDING : Budget & cache OK, send compact payload to AI
    CANDIDATE_DETECTED --> REJECTED : Pre-AI guard / setup expired
    CANDIDATE_DETECTED --> ERROR_LOCKED : Lock/state integrity anomaly

    AI_PENDING --> APPROVED : AI APPROVE + SMC agreement + Risk Engine APPROVE
    AI_PENDING --> REJECTED : AI REJECT/WAIT/timeout/error OR Risk Engine REJECT
    AI_PENDING --> EXPIRED : Setup expired while awaiting decision

    APPROVED --> ORDER_PENDING : MT5 EA confirms BUY_LIMIT / SELL_LIMIT placed
    APPROVED --> REJECTED : MT5 EA / broker rejects pending order (verified 0 order/pos)
    APPROVED --> EXPIRED : Command expired before placement (verified via MT5)
    APPROVED --> ERROR_LOCKED : Command status unknown after dispatch/restart

    ORDER_PENDING --> POSITION_ACTIVE : MT5 confirms pending order filled (full or partial)
    ORDER_PENDING --> CANCELLED : MT5 verifies order cancelled & 0 related position
    ORDER_PENDING --> EXPIRED : MT5 verifies order expired & 0 related position
    ORDER_PENDING --> ERROR_LOCKED : Broker mismatch / unknown order state

    POSITION_ACTIVE --> CLOSING : Close request / SL-TP / manual close initiated
    POSITION_ACTIVE --> CLOSED : MT5 verifies 0 pending & 0 open position (reconciled)
    POSITION_ACTIVE --> ERROR_LOCKED : Broker mismatch / EA offline anomaly on close check

    CLOSING --> CLOSED : MT5 reconciliation confirms 0 pending & 0 open position
    CLOSING --> POSITION_ACTIVE : Close failed & position still open on MT5
    CLOSING --> ERROR_LOCKED : Close outcome uncertain

    REJECTED --> IDLE : Release lock (only if no order/position ever created or MT5 verified)
    CANCELLED --> IDLE : Release lock (MT5 verified 0 pending & 0 open)
    EXPIRED --> IDLE : Release lock (MT5 verified 0 pending & 0 open)
    CLOSED --> IDLE : Release lock (MT5 verified 0 pending & 0 open)

    ERROR_LOCKED --> POSITION_ACTIVE : Reconciliation finds active MT5 position
    ERROR_LOCKED --> ORDER_PENDING : Reconciliation finds active MT5 pending order
    ERROR_LOCKED --> CLOSED : Reconciliation confirms 0 pending & 0 open + operator/auto clear
```

---

## 3. Tabel Kepemilikan Lock per Status

| Status | `is_active_lock` | Boleh Scan Setup Baru? | Boleh Panggil AI? | Syarat Pelepasan Lock |
|---|---|---|---|---|
| `IDLE` | `false` | Ya | Ya (hanya jika setup lokal valid) | N/A |
| `CANDIDATE_DETECTED` | `true` | Tidak | Transisi ke `AI_PENDING` | Batal sebelum command dikirim |
| `AI_PENDING` | `true` | Tidak | Sedang menunggu 1 setup ini | Hasil AI/Risk `REJECT`/`WAIT` (belum ada order) |
| `APPROVED` | `true` | Tidak | Tidak | Verifikasi MT5 bahwa command tidak jadi order |
| `ORDER_PENDING` | `true` | Tidak | Tidak | Verifikasi MT5: order cancel/expire & 0 posisi terkait |
| `POSITION_ACTIVE` | `true` | Tidak | Tidak | Verifikasi MT5: 0 posisi & 0 pending terkait |
| `CLOSING` | `true` | Tidak | Tidak | Verifikasi MT5: 0 posisi & 0 pending terkait |
| `CLOSED` | `false` (transisi selesai) | Ya (cycle baru) | Ya (setup baru) | Sudah terverifikasi MT5 (`broker_verified_closed = true`) |
| `CANCELLED` | `false` | Ya (cycle baru) | Ya (setup baru) | Sudah terverifikasi MT5 |
| `EXPIRED` | `false` | Ya (cycle baru) | Ya (setup baru) | Sudah terverifikasi MT5 |
| `REJECTED` | `false` | Ya (cycle baru) | Ya (setup baru) | Tidak pernah ada order atau terverifikasi 0 di MT5 |
| `ERROR_LOCKED` | `true` | **TIDAK** | **TIDAK** | Rekonsiliasi MT5 sukses & konfirmasi resolusi |

---

## 4. Mekanisme Concurrency & Database Locking

1. **PostgreSQL Row & Unique Constraint**:
   - Pengambilan lock dilakukan dalam transaksi atomik:
     - Kunci baris akun broker (`SELECT id FROM broker_accounts WHERE id = :id FOR UPDATE`).
     - Periksa apakah ada `trade_cycles` dengan `is_active_lock = true`.
     - Sisipkan baris baru `trade_cycles` dengan `is_active_lock = true`.
     - Jika ada race condition lain yang lolos bersamaan, **Partial Unique Index** `uq_trade_cycles_active_account` melempar `IntegrityError` dan menggagalkan duplikat secara deterministik.
2. **Idempotency Command & Event**:
   - Satu `setup_id` maksimal menghasilkan 1 `trade_command` penempatan order (`UNIQUE(trade_cycle_id, action)` untuk `PLACE_PENDING_LIMIT`).
   - Event dari EA membawa `event_idempotency_key`; pengiriman ulang event duplikat dikembalikan `200 OK (deduplicated)` tanpa mengubah state ulang.
3. **Partial Fill Handling**:
   - Jika pending order terisi sebagian (*partial fill*) lalu sisa pending order dibatalkan, karena posisi terkait masih terbuka di MT5, status tetap **`POSITION_ACTIVE`** dan lock **tetap aktif**.

---

## 5. Skenario Restart & Rekonsiliasi

```mermaid
sequenceDiagram
    participant VPS as Windows VPS / MT5 EA
    participant BE as Backend Reconciliation Engine
    participant DB as PostgreSQL

    Note over VPS,BE: Backend / VPS / EA Restart or Reconnect
    VPS->>BE: POST /mt5/ea/reconcile-snapshot (all pending orders + open positions)
    BE->>DB: Load active TradeCycle (is_active_lock=true) FOR UPDATE
    alt DB has active cycle & MT5 has matching open position
        BE->>DB: Ensure state = POSITION_ACTIVE, keep lock = true
    else DB has active cycle & MT5 has matching pending order
        BE->>DB: Ensure state = ORDER_PENDING, keep lock = true
    else DB has active cycle (ORDER_PENDING/POSITION_ACTIVE/CLOSING) & MT5 has 0 orders & 0 positions
        BE->>DB: Mark broker_verified_closed=true, transition CLOSED/CANCELLED, release lock -> IDLE
        BE->>DB: Apply pending_next_mode if queued
    else DB has NO active cycle & MT5 has unmanaged pending order or open position
        BE->>DB: Create ERROR_LOCKED cycle (is_active_lock=true) + log MISMATCH + notify user
    else MT5 snapshot missing / terminal disconnected / unknown
        BE->>DB: Transition active cycle -> ERROR_LOCKED (fail-closed), DO NOT release lock
    end
```
