# DBS TRADE — System Architecture

Versi: 1.0 | Status: Baseline Architecture | Instrumen Awal: `XAUUSD` (Multi-symbol configurable)

## 1. Ringkasan Produk

**DBS TRADE** adalah sistem otomasi trading modular berbasis kontrol penuh risiko dan integritas broker MetaTrader 5 (MT5). Sistem terdiri atas lima subsistem terpisah:

1. **Android Control Center (`android-app/`)**: Aplikasi Kotlin + Jetpack Compose + Material 3 sebagai pusat pemantauan, konfigurasi strategi/mode/AI/risiko/lot, notifikasi, dan tombol kendali (Start, Stop, Emergency Stop). Android **bukan** komponen eksekutor dan tidak pernah terhubung langsung ke MT5.
2. **Backend Orchestrator (`backend/`)**: Layanan Python + FastAPI + SQLAlchemy + PostgreSQL + Redis + Alembic sebagai sumber kebenaran konfigurasi, autentikasi, Strategy Engine, Risk Engine, Lot Engine, Single Active Trade Cycle Manager, audit log, dan jembatan komunikasi MT5 EA.
3. **AI Decision Service (`backend/app/ai/`)**: Lapisan konfirmasi keputusan opsional dengan arsitektur *Bring Your Own Key* (BYOK), adapter seragam lintas provider (OpenAI, Google Gemini, Anthropic Claude, DeepSeek, OpenRouter, Custom OpenAI-compatible), katalog model dinamis, dan Token Optimizer + Cost Control. AI **tidak pernah** mengirim order langsung atau melewati Risk Engine.
4. **Windows VPS + MetaTrader 5 Desktop (`infrastructure/windows-vps/`)**: Lingkungan eksekusi 24/7 yang menjalankan terminal MT5 Desktop dan Expert Advisor `DBS_TRADE.mq5`.
5. **MQL5 Expert Advisor (`mt5-ea/DBS_TRADE.mq5`)**: Satu-satunya komponen yang mengirim instruksi trading ke broker MT5. Memvalidasi ulang seluruh parameter terhadap spesifikasi broker real-time, hanya mengizinkan `BUY_LIMIT` dan `SELL_LIMIT` (tanpa market-order fallback), dan melaporkan status/event secara idempoten ke backend.

---

## 2. Prinsip Arsitektur Inti (Non-Negotiable)

- **Single Active Trade Cycle Lock**: Maksimal 1 siklus aktif (1 pending order aktif ATAU 1 posisi aktif) per broker account pada satu waktu. Lock disimpan persisten di PostgreSQL dengan *partial unique index* dan transaksi `SELECT ... FOR UPDATE`.
- **Fail-Closed Default**: Jika koneksi MT5/EA terputus, data pasar *stale*, status broker tidak pasti, AI gagal/timeout/melebihi anggaran, atau spesifikasi simbol broker tidak lengkap → **NO TRADE / WAIT / ERROR_LOCKED**.
- **Pending Limit Only**: Hanya `ORDER_TYPE_BUY_LIMIT` dan `ORDER_TYPE_SELL_LIMIT` yang diperbolehkan. Market order dinonaktifkan secara permanen di backend, EA, dan UI Android.
- **Separation of Concerns (AI vs Risk vs Execution)**:
  - *Strategy Engine* mendeteksi setup kandidat (non-repainting, candle closed).
  - *AI Decision Service* hanya mengonfirmasi setup kandidat yang lolos scanner lokal saat lock tidak aktif.
  - *Risk Engine* adalah otoritas terakhir yang menentukan izin eksekusi.
  - *MT5 EA* memvalidasi ulang aturan broker dan mengeksekusi pending limit order.
- **Broker as Truth for Order/Position State**: Lock siklus trading **tidak pernah** dilepas berdasarkan status lokal atau timeout saja. Penutupan/pembatalan harus diverifikasi melalui rekonsiliasi dengan MT5.
- **Resilient to Android Disconnect**: Jika aplikasi Android ditutup atau offline, backend + VPS + EA tetap mengelola siklus berjalan, SL/TP broker tetap melindungi posisi terbuka, dan cache lokal Room di Android menandai data *stale* sampai tersinkron ulang.

---

## 3. Diagram Komponen Sistem

```mermaid
flowchart TB
    subgraph Android["Android Control Center (Kotlin / Jetpack Compose)"]
        UI["13 Material 3 Screens<br/>Dashboard, Mode, Strategies, AI, Trading, etc."]
        VM["MVVM ViewModels + Repositories"]
        ROOM["Room Local Cache (Non-Authoritative)"]
        KS["Android Keystore (JWT/Refresh Secrets)"]
        WM["WorkManager (Sync & Alerts)"]
        UI --> VM
        VM --> ROOM
        VM --> KS
        WM --> VM
    end

    subgraph Backend["Backend Server (FastAPI + Python 3.12)"]
        API["REST API /api/v1 + OpenAPI"]
        WS["WebSocket Hub (Real-time Events)"]
        AUTH["Auth & Security (JWT + Refresh Rotation + RBAC)"]
        STRAT["Strategy Engine (SMC/ICT/CISD/FVG + 3 Modes)"]
        AI_SVC["AI Center (BYOK Adapters + Catalog + Token Optimizer)"]
        RISK["Risk Engine & Lot Calculator (Final Authority)"]
        CYCLE["Single Active Trade Cycle Manager (Fail-Closed)"]
        BRIDGE["MT5 Bridge (HMAC Auth + Idempotent Commands + Reconciliation)"]
        AUDIT["Structured Audit & Notification Service"]

        API --> AUTH
        API --> STRAT
        API --> AI_SVC
        API --> RISK
        API --> CYCLE
        API --> BRIDGE
        STRAT --> CYCLE
        CYCLE --> AI_SVC
        AI_SVC --> RISK
        RISK --> CYCLE
        CYCLE --> BRIDGE
        BRIDGE --> WS
        CYCLE --> AUDIT
        BRIDGE --> AUDIT
    end

    subgraph Data["Persistent & Cache Layer"]
        PG[("PostgreSQL<br/>Authoritative State & Cycle Lock")]
        REDIS[("Redis<br/>Rate Limit, Cache, Pub/Sub")]
    end

    subgraph ExternalAI["External AI Providers (BYOK)"]
        OPENAI["OpenAI"]
        GEMINI["Google Gemini"]
        CLAUDE["Anthropic Claude"]
        DEEPSEEK["DeepSeek"]
        OPENROUTER["OpenRouter"]
        CUSTOM["Custom OpenAI-Compatible"]
    end

    subgraph VPS["Windows VPS 24/7"]
        MT5["MetaTrader 5 Desktop"]
        EA["DBS_TRADE.mq5 Expert Advisor"]
        BROKER["Broker Trading Server (Demo / Live)"]
        EA <--> MT5
        MT5 <--> BROKER
    end

    VM <-->|"HTTPS REST + WSS"| API
    VM <-->|"WSS"| WS
    Backend <--> PG
    Backend <--> REDIS
    AI_SVC <-->|"HTTPS (Encrypted BYOK)"| ExternalAI
    EA <-->|"HTTPS + HMAC-SHA256<br/>Heartbeat / Commands / Events"| BRIDGE
```

---

## 4. Alur Keputusan End-to-End (Sequence Diagram)

```mermaid
sequenceDiagram
    autonumber
    participant EA as MT5 EA (DBS_TRADE.mq5)
    participant BR as Backend MT5 Bridge
    participant ST as Strategy Engine
    participant CY as Trade Cycle Manager (PG Lock)
    participant AI as AI Decision Service (BYOK)
    participant RK as Risk & Lot Engine
    participant WS as Android App (WSS)

    EA->>BR: POST /mt5/market-data + /mt5/heartbeat (HMAC signed)
    BR->>BR: Validate timestamp, spread, data quality
    BR->>CY: Check active cycle lock for account
    alt Lock ACTIVE or ERROR_LOCKED
        CY-->>BR: Block new candidate analysis (AI NOT called)
    else Lock IDLE
        BR->>ST: Evaluate closed candles for active Trading Mode
        alt No valid local setup
            ST-->>BR: Reject & log reason (AI NOT called)
        else Valid candidate setup detected
            ST->>CY: Acquire lock -> CANDIDATE_DETECTED (unique setup_id)
            CY->>AI: Check Token Optimizer budget & cache -> AI_PENDING
            alt AI error / timeout / budget exceeded / malformed JSON
                AI-->>CY: WAIT / NO TRADE
                CY->>CY: Transition -> REJECTED -> release lock (IDLE)
            else AI returns valid JSON matching strict schema
                AI-->>CY: Decision (APPROVE/REJECT/WAIT) + direction + prices
                CY->>CY: Verify SMC/ICT & AI agreement + threshold
                CY->>RK: Run Risk Engine + Manual/Auto Lot validation (Broker Specs)
                alt Risk Engine rejects
                    RK-->>CY: REJECT + reasons
                    CY->>CY: Transition -> REJECTED -> release lock (IDLE)
                else Risk Engine approves
                    RK-->>CY: APPROVED + validated lot/SL/TP
                    CY->>BR: Create idempotent TradeCommand (BUY_LIMIT / SELL_LIMIT only)
                    CY->>WS: Push trade_cycle_update (APPROVED)
                    EA->>BR: Poll /mt5/commands (HMAC)
                    BR-->>EA: TradeCommand (command_id, setup_id, expiry, prices, lot)
                    EA->>EA: Re-validate broker rules, spread, margin, limit price
                    EA->>EA: Place Pending Limit Order (NEVER Market Order)
                    EA->>BR: POST /mt5/events (ORDER_PLACED, broker_order_ticket)
                    BR->>CY: Transition -> ORDER_PENDING
                    CY->>WS: Push pending_order_update
                end
            end
        end
    end
```

---

## 5. Struktur Monorepo

```text
DBS-TRADE/
├── branding/assets/          # Referensi ikon asli + aset hasil ekspor & panduan
├── android-app/              # Kotlin + Jetpack Compose + Material 3 Control Center
├── backend/                  # FastAPI + SQLAlchemy + Alembic + Strategy/AI/Risk/Cycle
├── mt5-ea/                   # DBS_TRADE.mq5 + Include/*.mqh + test harness
├── infrastructure/           # Docker Compose, Windows VPS scripts, monitoring, backups
└── docs/                     # Architecture, API, Security, Deployment, Testing, User Guide
```

---

## 6. Identifikasi Asumsi & Batasan Lingkungan

| Area | Asumsi / Konfigurasi Default Aman | Catatan |
|---|---|---|
| Instrumen Awal | `XAUUSD` | Spesifikasi broker (digits, point, tick size/value, volume min/max/step, stops level) WAJIB diambil dari MT5 EA saat runtime; tidak di-hardcode. |
| Trading Mode Default | `INTRADAY` | `SCALPING`, `INTRADAY`, dan `SWING` memiliki profil parameter terpisah di DB. |
| Auto Trading & Live Mode | `OFF` / `DEMO` | Keduanya nonaktif secara default; aktivasi Live memerlukan konfirmasi risiko eksplisit. |
| AI Provider | Belum dipilih (`None`) | Pengguna memasukkan API key BYOK sendiri. Tanpa API key/provider aktif, keputusan otomatis menghasilkan `WAIT / NO TRADE`. |
| Manual Lot Default | Belum ditetapkan (`NULL`) | Pengguna wajib memilih lot manual (atau mengatur parameter Auto Lot) sebelum mengaktifkan auto trading. |
| Database Development/Test | PostgreSQL (prod) / SQLite async fallback (unit test lokal) | Migrasi Alembic dan schema didesain untuk PostgreSQL (termasuk partial unique index); test suite mencakup uji integrasi dengan simulasi concurrency/locking. |
| Integrasi Eksternal (AI API, Live MT5 Terminal) | Adapter + Mock Integration Test | Tanpa API key live atau terminal MT5 Windows di sandbox Linux ARM64 ini, semua adapter dan protokol EA diverifikasi melalui unit/integration test mock dan diberi label jelas. |
