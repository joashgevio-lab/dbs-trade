# DBS TRADE — Panduan Deploy Backend dengan HTTPS Gratis (Demo Forward Test)

Panduan ini membantu Anda men-deploy backend **DBS TRADE** dengan **HTTPS gratis** (tanpa membeli domain) agar langsung bisa dihubungkan ke **Aplikasi Android DBS TRADE** dan **MetaTrader 5 EA (`DBS_TRADE.mq5`)** di Windows VPS.

---

## Perbandingan 3 Opsi HTTPS Gratis

| Opsi | Biaya Domain | Uptime 24/7 | Cocok Untuk |
|---|---|---|---|
| **1. Render (`render.yaml`)** | Rp 0 (`*.onrender.com`) | Free tier sleep setelah 15 menit idle (terbangun oleh heartbeat EA tiap 10 detik, namun ada batas jam/bulan) | Demo cepat & mudah 1-klik |
| **2. Railway (`railway.json`)** | Rp 0 (`*.up.railway.app`) | 24/7 aktif (tanpa sleep) dengan trial/credit bulanan | Demo forward test 24 jam stabil |
| **3. DuckDNS + VPS + Caddy** | Rp 0 (`*.duckdns.org`) | **24/7 penuh** + SSL Let's Encrypt otomatis | Demo panjang & siap naik ke Live |

---

## Opsi 1: Deploy 1-Klik di Render (Gratis)

1. Upload folder `DBS-TRADE/` ke repository GitHub pribadi (**Private Repo**, pastikan `.env` tidak ikut ter-upload karena sudah ada di `.gitignore`).
2. Masuk ke [render.com](https://render.com) → klik **New +** → pilih **Blueprint**.
3. Hubungkan repository GitHub `DBS-TRADE` Anda. Render otomatis membaca file `render.yaml` yang sudah disiapkan (membuat **PostgreSQL** + **Web Service FastAPI** + auto-generate `DBS_JWT_SECRET_KEY` & `DBS_SECRET_ENCRYPTION_KEY`).
4. Klik **Apply** dan tunggu build selesai (±3–5 menit).
5. Anda akan mendapat URL HTTPS gratis, contoh:
   `https://dbs-trade-backend.onrender.com`
6. Cek di browser:
   `https://dbs-trade-backend.onrender.com/api/v1/system/health` → harus mengembalikan `"status": "healthy"`.

> **Catatan Free Tier Render**: Layanan gratis Render tidur jika tidak ada trafik selama 15 menit (tetapi heartbeat EA tiap 10 detik akan menjaganya tetap bangun selama kuota jam bulanan masih tersedia). Untuk forward test 24/7 non-stop, gunakan **Opsi 2 (Railway)** atau **Opsi 3 (DuckDNS + VPS)**.

---

## Opsi 2: Deploy di Railway (24/7 Stabil)

1. Push folder `DBS-TRADE/` ke GitHub Private Repo.
2. Masuk ke [railway.app](https://railway.app) → **New Project** → **Deploy from GitHub repo**.
3. Tambahkan service **PostgreSQL** di dalam project yang sama (`+ New` → `Database` → `PostgreSQL`).
4. Di service backend `DBS-TRADE` (otomatis membaca `railway.json` & `Dockerfile.backend`), buka tab **Variables** dan tambahkan:
   - `DBS_ENV` = `production`
   - `DBS_DATABASE_URL` = `${{Postgres.DATABASE_URL}}` *(backend otomatis mengonversi `postgresql://` ke `postgresql+psycopg://`)*
   - `DBS_JWT_SECRET_KEY` = *(generate 48 karakter acak)*
   - `DBS_SECRET_ENCRYPTION_KEY` = *(generate Fernet key)*
5. Buka tab **Settings → Networking → Generate Domain** → Anda mendapat URL HTTPS permanen:
   `https://dbs-trade-production-xxxx.up.railway.app`
6. Verifikasi `https://<domain-railway>/api/v1/system/health`.

---

## Opsi 3: DuckDNS + VPS + Caddy (Gratis Selamanya & 24/7 Penuh)

Cocok jika Anda punya VPS Linux kecil (mis. Ubuntu/Debian 1 vCPU / 1–2 GB RAM, atau Oracle Cloud Always Free):

1. Buka [duckdns.org](https://www.duckdns.org), login, buat subdomain gratis (contoh: `dbstrade-anda.duckdns.org`), dan arahkan ke **IP Publik VPS Linux Anda**.
2. Di VPS Linux, buka port **80** dan **443** (TCP) pada firewall.
3. Salin folder `DBS-TRADE` ke VPS, lalu buat `DBS-TRADE/backend/.env` dari `.env.example` dengan:
   - `DBS_ENV="production"`
   - `DBS_DATABASE_URL="postgresql+psycopg://dbs_trade:PASSWORD_KUAT@postgres:5432/dbs_trade"`
   - `DBS_REDIS_URL="redis://redis:6379/0"`
   - `DBS_JWT_SECRET_KEY` & `DBS_SECRET_ENCRYPTION_KEY` hasil generate acak.
   - `DBS_ALLOWED_ORIGINS="https://dbstrade-anda.duckdns.org"`
4. Jalankan seluruh stack + **Caddy SSL otomatis**:
   ```bash
   cd DBS-TRADE/infrastructure/docker
   export DUCKDNS_DOMAIN="dbstrade-anda.duckdns.org"
   export POSTGRES_PASSWORD="PASSWORD_KUAT"
   docker compose -f docker-compose.duckdns.yml up -d --build
   ```
5. Caddy otomatis menerbitkan sertifikat **HTTPS Let's Encrypt** dalam ±15 detik! Uji:
   `https://dbstrade-anda.duckdns.org/api/v1/system/health`

---

## Langkah Menghubungkan ke Android & Windows VPS MT5

Misalkan URL HTTPS backend Anda adalah `https://dbstrade-anda.duckdns.org` (atau URL Render/Railway Anda):

### 1. Di Aplikasi Android **DBS TRADE**
- Buka aplikasi → pada kolom **Backend HTTPS API URL**, masukkan:
  `https://dbstrade-anda.duckdns.org/api/v1/`
- Daftar akun baru & login.

### 2. Generate Kredensial EA MT5
- Buka `https://dbstrade-anda.duckdns.org/api/v1/docs` di browser → klik **Authorize** (masukkan JWT token dari login `/auth/login`).
- Panggil `POST /api/v1/mt5/connect` (kosongkan `account_id` untuk memakai akun Demo default).
- Salin **`ea_client_id`** dan **`ea_client_secret_once`** (simpan baik-baik, hanya tampil 1 kali).

### 3. Di Windows VPS (MetaTrader 5 Desktop — Akun DEMO)
1. Salin `DBS-TRADE/mt5-ea/` ke `MQL5/Experts/DBS-TRADE/` dan kompilasi `DBS_TRADE.mq5` di MetaEditor.
2. Di MT5: **Tools → Options → Expert Advisors**:
   - Centang **Allow Algorithmic Trading**.
   - Centang **Allow WebRequest for listed URL** → tambahkan:
     `https://dbstrade-anda.duckdns.org` *(tanpa `/api/v1`, cukup base domain HTTPS)*.
3. Pasang EA `DBS_TRADE` di chart **XAUUSD** (M5/M15) dan isi input:
   - `InpBackendBaseUrl`: `https://dbstrade-anda.duckdns.org/api/v1`
   - `InpClientId`: `<ea_client_id>`
   - `InpClientSecret`: `<ea_client_secret_once>`
   - `InpSymbol`: `XAUUSD` *(sesuaikan suffix broker Anda jika ada, mis. `XAUUSDm`)*
4. Periksa tab **Experts** di MT5 dan menu **VPS / MT5 Monitor** di Android:
   - Status EA berubah menjadi **ONLINE**
   - Status Rekonsiliasi menjadi **OK**
   - Balance, Equity, Free Margin, dan Spread muncul real-time di **Dashboard** Android!
