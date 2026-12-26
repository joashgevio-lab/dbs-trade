# DBS TRADE V2.0 — Actual & Upgraded System Architecture

## 1. Arsitektur Aktual + Web Control Center V2.0

```mermaid
flowchart TB
    subgraph Clients["Control Center Clients"]
        WEB["DBS TRADE PRO Web App V2.0<br/>React 19 + TypeScript + Tailwind + Lightweight Charts"]
        AND["DBS TRADE Android App v1.1<br/>Kotlin + Jetpack Compose + Keystore"]
    end

    subgraph Edge["Edge / Ingress"]
        CF["Cloudflare Pages / Tunnel (Target) or Railway HTTPS Edge (Active)"]
    end

    subgraph Backend["FastAPI Backend (/api/v1)"]
        AUTH["JWT + Refresh Rotation + RBAC"]
        REST["50+ REST Endpoints + Performance/Analytics"]
        WS["WebSocket Hub (/api/v1/ws)"]
        CORE["Strategy Engine + AI Center + Risk Engine + Single Cycle Lock"]
        BRIDGE["MT5 HMAC Bridge & Fail-Closed Reconciler"]
    end

    subgraph Storage["Data Layer"]
        PG[("PostgreSQL 16 (Railway dbs-trade-db)")]
        RD[("Redis (Optional Rate-Limit/Nonce)")]
    end

    subgraph VPS["Windows VPS 24/7"]
        MT5["MetaTrader 5 Desktop"]
        EA["DBS_TRADE.mq5 + 7 Include Modules"]
    end

    WEB <-->|"HTTPS + WSS"| CF
    AND <-->|"HTTPS + WSS"| CF
    CF <--> Backend
    Backend <--> PG
    Backend <--> RD
    EA <-->|"HTTPS + HMAC-SHA256"| BRIDGE
    EA <--> MT5
```

## 2. Perbedaan Target Referensi vs Infrastruktur Aktual
- **Aktif Saat Ini**: Backend & PostgreSQL berjalan di **Railway** (`https://dbs-trade-backend-production.up.railway.app/api/v1/`).
- **Target Referensi V2.0**: **Cloudflare** (Cloudflare Pages untuk frontend `web-app/` dan/atau Cloudflare Tunnel menuju `api.dbstrade.com`) + **Windows VPS**.
- **Kompatibilitas**: Web App V2.0 mendukung konfigurasi `VITE_API_BASE_URL` sekaligus runtime server switcher di layar Login/Settings (default mengarah ke backend HTTPS aktif), sehingga bekerja mulus baik di Railway, Cloudflare Pages/Tunnel, maupun staging lokal tanpa mengubah kode.
