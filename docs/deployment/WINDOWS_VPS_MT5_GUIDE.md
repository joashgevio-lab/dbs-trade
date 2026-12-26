# DBS TRADE — Windows VPS, MetaTrader 5 & EA Installation Guide

## 1. Spesifikasi Windows VPS Minimum
- Windows Server 2022 (64-bit), 2 vCPU, 4 GB RAM, SSD 40 GB, uptime 24/7, latency rendah ke server broker MT5.
- Akses RDP WAJIB dibatasi ke IP statis admin atau VPN (jalankan `infrastructure/windows-vps/harden_firewall.ps1`).

## 2. Instalasi MetaTrader 5 & Kompilasi `DBS_TRADE.mq5`
1. Pasang MetaTrader 5 Desktop resmi dari broker Anda dan login terlebih dahulu ke **AKUN DEMO** (wajib untuk forward test).
2. Buka `File -> Open Data Folder` di MT5, masuk ke `MQL5/Experts/`.
3. Salin seluruh isi folder `DBS-TRADE/mt5-ea/` ke `MQL5/Experts/DBS-TRADE/`:
   - `DBS_TRADE.mq5`
   - `Include/Config.mqh`
   - `Include/CryptoHMAC.mqh`
   - `Include/HttpClient.mqh`
   - `Include/StateStore.mqh`
   - `Include/BrokerValidator.mqh`
   - `Include/OrderExecutor.mqh`
   - `Include/Reconciler.mqh`
4. Buka MetaEditor, kompilasi `DBS_TRADE.mq5` hingga 0 errors & 0 warnings.

## 3. Whitelist URL Backend & Pengaturan MT5
1. Di MT5, buka `Tools -> Options -> Expert Advisors`:
   - Centang **Allow Algorithmic Trading**.
   - Centang **Allow WebRequest for listed URL** dan tambahkan base URL HTTPS backend Anda (mis. `https://api.yourdomain.com`).
2. Dari aplikasi Android **DBS TRADE** atau API `POST /api/v1/mt5/connect`, buat kredensial EA (`ea_client_id` & `ea_client_secret_once`).
3. Pasang EA `DBS_TRADE` pada chart **XAUUSD** (timeframe M5/M15) dan masukkan:
   - `InpBackendBaseUrl`: `https://api.yourdomain.com/api/v1`
   - `InpClientId`: `<ea_client_id>`
   - `InpClientSecret`: `<ea_client_secret_once>` (hanya di input terminal, JANGAN simpan di source code/Git!)
   - `InpSymbol`: `XAUUSD` (sesuaikan suffix broker jika ada, mis. `XAUUSD.m`)

## 4. Perilaku Keselamatan Saat Disconnect / VPS Restart
- Saat `OnInit()` (termasuk setelah VPS restart), EA langsung mengirim `SyncSymbolSpecs()`, `SendHeartbeat()`, dan `SendReconcileSnapshot()` ke backend.
- Jika backend tidak dapat dihubungi, EA **tidak pernah** membuka entry baru dan menerapkan *exponential backoff*.
- Posisi terbuka tetap dilindungi oleh **SL dan TP di sisi server broker** — EA tidak pernah menghapus SL/TP saat koneksi terputus.
- EA **tidak pernah** mengeksekusi market order (`BUY_LIMIT` dan `SELL_LIMIT` saja).
