# DBS TRADE v2.0.5 — Laporan FASE 0: Read-Only Audit, Baseline & Rencana Implementasi (Fase 1–7)

> [!IMPORTANT]
> **Status Fase**: **FASE 0 SELESAI (READ-ONLY — 0 file kode diubah pada repository)**.  
> **Branch Kerja**: `feature/v2.0.5-redesign` (`HEAD = main = 0fddce1f983dfecc875d80a522bf2205ed050a76`).  
> **Kepatuhan Safety**: Branch `main` tidak disentuh, tidak ada merge, tidak ada push, tidak ada tag/release, dan tidak ada deployment.  
> **Checkpoint**: Menunggu persetujuan eksplisit Anda untuk memulai **FASE 1 — Design System & App Shell**.

---

## 1. Verifikasi Repository, Branch, Logo Asli & Baseline Checks

### 1.1 Status Git & Identitas Merek
- **Branch aktif**: `feature/v2.0.5-redesign` (tracking `origin/feature/v2.0.5-redesign`)
- **Working tree**: Bersih (`0 modified`, `0 untracked`)
- **Commit HEAD / Basis (`main` / tag `v2.0.4`)**: `0fddce1f983dfecc875d80a522bf2205ed050a76`
- **Verifikasi Logo Asli DBS TRADE (WAJIB dipertahankan 100% tanpa ubah artwork)**:
  - `web-app/public/brand/dbs-trade-logo.png` — `228 KB` — SHA-256: `6126d46139fab9109ff717d25a3b2eb6aa399111327ed22c0e4406f1bf5be5d8`
  - `web-app/public/favicon.png` — `228 KB` — SHA-256: identik (`6126d461...`)
  - `android-app/app/src/main/res/drawable/dbs_trade_splash_logo.png` — `228 KB` — SHA-256: identik (`6126d461...`)

### 1.2 Hasil Baseline Checks (Read-Only / Terisolasi)

| Pemeriksaan | Perintah | Status | Detail Hasil |
|---|---|---|---|
| **Web TypeScript** | `npm run typecheck` (`tsc --noEmit`, di `/tmp/dbs_web_build`) | **PASS** | 0 error TypeScript |
| **Web Production Build** | `npm run build` (`vite build`, di `/tmp/dbs_web_build`) | **PASS** | 1.602 modul, `index.js 392.40 kB`, `charts.js 162.77 kB`, `css 43.42 kB` (42.38s) |
| **Web ESLint / Unit Test** | Cek konfigurasi `.eslintrc` / `vitest` / `jest` | **BLOCKED (Not Configured)** | Belum ada konfigurasi linter/unit test di `web-app/package.json` pada baseline `v2.0.4` |
| **Backend Pytest Suite** | `/tmp/dbs_trade_venv/bin/pytest -q` (Phase 1–10) | **PASS** | **36/36 passed** dalam 197.80s (in-memory/tmp SQLite, tidak menyentuh DB produksi) |
| **Android Kotlin Compile & Unit Test** | `gradle testDebugUnitTest --no-daemon --offline` | **PASS (Compile) / NO-SOURCE (Tests)** | `BUILD SUCCESSFUL` dalam 3m 14s; 0 file unit test Android di baseline (`testDebugUnitTest NO-SOURCE`) |
| **MQL5 MetaEditor Compile** | Cek `metaeditor64` / `wine` di Linux ARM64 | **BLOCKED (Toolchain Unavailable)** | MetaEditor tidak tersedia di Linux ARM64; diverifikasi via static audit test (`test_mql5_ea_v204_static_audit` PASS di Phase 10) |

---

## 2. Inventaris Arsitektur & Kontrak Integrasi (`v2.0.4` — Zero Breaking Changes)

### 2.1 Web App (`web-app/src/` — 6.962 baris)
- **Stack**: React `19.0.0`, TypeScript `5.7.3`, Vite `6.4.6`, Tailwind CSS `4.0.14`, `lightweight-charts 4.2.3`, `lucide-react 0.468.0`.
- **Route & Layar (13 Rute `NavRoute` + Splash + Login/Register)**:
  - `SplashScreen` (6 tahap boot nyata: `config`, `backend`, `auth`, `sync`, `mt5`, `ready`) & `LoginPage` (Login/Register + Backend URL).
  - `dashboard`, `trading-mode`, `strategies`, `ai-center`, `trading`, `history`, `risk`, `lot`, `backtesting`, `vps-monitor`, `reports`, `notifications`, `settings`.
- **API Client (`src/api/client.ts` — 653 LOC, 58+ method)**: Dual transport Browser `fetch` + Android `DbsNativeBridge`, single-flight JWT refresh, `DbsWebSocketManager` (short-lived single-use `/auth/ws-ticket`), `downloadTextFile` (Browser Blob + Android MediaStore), fallback kalkulasi lokal `reportsAnalytics` bila backend `404`.
- **Kontrak Tipe (`src/types/api.ts` — 525 LOC)**: Seluruh kontrak payload & response tetap dipertahankan 100%.

### 2.2 Android Hybrid (`android-app/`)
- **Package ID**: `com.dbstrade.app` (`minSdk 26`, `targetSdk 35`, `versionCode 7`, `versionName "2.0.4"`).
- **Runtime**: `MainActivity.kt` (edge-to-edge system bar insets, hardware WebView, virtual origin `https://appassets.dbs.local/`) + `DbsNativeBridge.kt` (`DbsWebAssetInterceptor`, Keystore `SecureTokenStore`, allowlist host HTTPS, single-flight refresh `401`, `saveFile` ke `Download/DBS_TRADE/`).
- **Bridge Public Contract (WAJIB dipertahankan)**: `isNativeAndroid`, `hasSession`, `apiRequest`, `clearTokens`, `getApiBaseUrl`, `setApiBaseUrl`, `saveFile`, callback `window.__dbsNativeHttpCallback`.

### 2.3 Backend (`backend/`), Database (32 Tabel, 6 Migrasi), & MT5 EA (`mt5-ea/`)
- **Backend**: 6 router (`/api/v1` — 64 endpoint), tidak diubah kontraknya di `v2.0.5`.
- **Database**: 32 model ORM (`entities.py`), migrasi `0001 → 0006`, tidak diubah skemanya.
- **MT5 EA**: `DBS_TRADE.mq5 v2.04` + 7 file `Include/*.mqh` (HMAC auth, polling, Auto BE/Trailing sync, Auto-Sync 7d closed deals), tetap 100% kompatibel tanpa perlu ubah EA VPS.

---

## 3. Inventaris Fitur `v2.0.4` Wajib Dipertahankan & Alignment Mockup vs Data Riil

### 3.1 Kepatuhan 100% Feature Parity (`v2.0.4`)
Semua fitur berikut terverifikasi eksis di kode `v2.0.4` dan **wajib 100% berfungsi** setelah redesain:
- **Auth & Boot**: Logo asli DBS TRADE, Splash 6-stage real checks (tidak memblokir masuk bila MT5 offline), Login/Register, Backend HTTPS URL, JWT auto-refresh, Device list & revoke, Android Keystore native bridge.
- **Dashboard & Trading**: Active symbol (`XAUUSD.vx` dkk.), Bid/Ask/Spread, Account Metrics (Balance, Equity, Free/Used Margin, Margin Level, Floating P/L), Active Position & Pending Order, 30d Performance riil, Live Candlestick Chart (M1–D1, Volume, EMA 20/50, Bid/Ask/Entry/SL/TP lines), Single Active Trade Cycle Lock, START AUTO / STOP ENTRY / EMERGENCY STOP (modal 2-step + state machine), Pending Orders / Positions / Signals tables, Trading Mode (`SCALPING/INTRADAY/SWING` + `Pending Next Mode`).
- **AI Center**: Master toggle **`AI Aktif (ON/OFF)`** (0 token saat OFF), **3-Mode AI** (`STANDARD`, `FULL_AI`, `HYBRID` Opsi A), Market Execution opt-in (+ live confirmation phrase), Min Confidence (`0–100%`), Max Modify, Cooldown, Max Slippage (`<=1000 pts`), manual trigger `Jalankan Analisis AI Sekarang`, BYOK CRUD (6 provider termasuk Custom OpenAI-Compatible), Test Connection, Refresh Models, pilih/manual Model ID, Usage/Cost/Budget, Latest Analysis Breakdown (SMC/ICT/CISD/MTF/Volatilitas/Invalidasi), Pending Order Re-Analysis Monitor, Riwayat Keputusan Full AI & Pending Evaluations.
- **Strategies & Backtesting**: Strategy CRUD + versioning + duplicate + enable/disable + modal konfirmasi hapus dengan proteksi siklus aktif, Backtesting walk-forward zero-lookahead terpisah penuh dari performa riil.
- **Risk & Lot**: 5 Risk Modes (`PROTECTED`, `BALANCED`, `AGGRESSIVE` + modal konfirmasi, `CUSTOM`, `OFF` + modal konfirmasi + banner persisten Risk-Off), per-parameter toggle, **Auto Break-Even (`50%` TP + offset) & Trailing Stop dengan toggle ON/OFF terpisah** (live sync ke MT5 EA), Effective Risk Config & Risk Audit Log (`GET /risk/audit`), Lot Manual/Auto + kalkulator preview berbasis broker specs MT5.
- **History, Reports, VPS Monitor, Notifications, Settings**: Auto-sync MT5 deals + search/filter + pagination + Export CSV (Browser + Android MediaStore), Reports `7d/30d/90d/365d` + CSV + Print/PDF + Equity Curve & Daily Breakdown, VPS/MT5 Monitor + Rotate/Generate EA Secret (tampil 1x) + Disconnect MT5 + Symbol Specs + Resolve `ERROR_LOCKED` + Trade Cycle History, Notifications filter (`ALL/UNREAD/CRITICAL`) + `Tandai Dibaca` + `Tandai Semua Dibaca`, Settings profile/timezone/Backend URL/Devices/Audit Logs.

### 3.2 Alignment Gambar Referensi vs Kontrak Backend Riil (Aturan Anti-Tombol Dekoratif)

| Elemen pada Mockup Referensi | Keputusan Implementasi `v2.0.5` | Alasan Teknis / Kontrak |
|---|---|---|
| **Estetika Obsidian `#050911`, Champagne Gold `#D8B268`, Teal, `JetBrains Mono`, Grouped Sidebar 5 Kategori, Segmented Tabs, Equity Curve/Daily P&L/Win-Loss Donut** | **ADOPSI PENUH** (native React/Tailwind/SVG/Lightweight-Charts) | Peningkatan visual & UX langsung dengan 100% data aktual backend. |
| **Ticker multi-pair (`EURUSD`, `GBPUSD`, `USDJPY`) di header** | **TIDAK DITAMBAHKAN (Diganti Live Active Symbol Strip)** | Backend `v2.0.4` hanya melacak `active_symbol` broker MT5 (`XAUUSD.vx`); dilarang mengarang harga pair lain. |
| **Tombol manual `BUY NOW / SELL NOW / BUY LIMIT / SELL LIMIT` di Trading Workstation** | **TIDAK DITAMBAHKAN** | Backend tidak memiliki endpoint order diskresioner manual; eksekusi dilakukan melalui `START AUTO`, `STOP ENTRY`, `EMERGENCY STOP`, dan `Jalankan Analisis AI Sekarang` sesuai arsitektur DBS TRADE. |
| **Tombol `Lupa Password?` di Login & `Restart EA` di VPS Monitor** | **TIDAK DITAMBAHKAN** | Endpoint `/auth/forgot-password` & remote EA restart tidak ada di backend `v2.0.4`; tombol dekoratif dilarang (Section 13). |
| **Kartu `Today P/L` & tab `Execution Logs` di Dashboard** | **ADOPSI DARI DATA RIIL** | Dihitung jujur dari deal MT5 hari ini (UTC) pada `/history` dan log siklus/sinyal aktual dari `/trade-cycles` & `/signals` (bukan angka statis). |
| **Navigasi `Security & Devices` di grup `SYSTEM`** | **ADOPSI** (mengarah ke tab `Security & Devices` di `SettingsPage`) | Mempertahankan 13 `NavRoute` + deep tab ke fitur Devices & Audit Logs yang sudah ada di backend (`/devices`, `/audit-logs`). |
| **Navigasi `Trading Mode`** | **WAJIB TETAP ADA** (di grup `WORKSTATION` atau `INTELLIGENCE`) | `trading-mode` adalah rute aktif `v2.0.4` yang tidak boleh hilang; ditempatkan rapi di sidebar grup `WORKSTATION` atau `INTELLIGENCE`. |

---

## 4. Audit 20 Temuan UX & Bug (Bukti `file:line`)

| # | Temuan | Bukti Lokasi | Dampak | Rencana Perbaikan |
|---|---|---|---|---|
| 1 | **Chart recreate/flicker & reset zoom setiap tick** | `LightweightXauChart.tsx:53-220` (`useEffect` bergantung pada `current_bid/ask/active_levels`) | Chart berkedip & zoom/pan ter-reset tiap update WS | Pisahkan inisialisasi chart vs update seri & price lines secara inkremental (Fase 4). |
| 2 | **Chart belum punya legend OHLC/EMA & tombol fullscreen** | `LightweightXauChart.tsx:225-312` | Trader sulit membaca nilai OHLC bar & EMA tepat saat hover | Tambah crosshair OHLC/EMA legend bar & fullscreen expand toggle (Fase 4). |
| 3 | **Hardcode simbol `'XAUUSD'` pada Backtesting** | `BacktestingAndMonitorPages.tsx:35` | Backtest gagal menemukan candle pada broker suffix (`XAUUSD.vx`) | Terima `activeSymbol` dari `dashboard?.active_symbol` + tampilkan simbol terpilih (Fase 6). |
| 4 | **Android hardware Back button langsung menutup aplikasi** | `App.tsx:34` + `MainActivity.kt:135-142` | `webView.canGoBack()` selalu `false` karena navigasi tidak memakai History API | Sinkronkan perpindahan `NavRoute` (saat authenticated) ke `window.history.pushState` + listener `popstate` (Fase 1 & 2). |
| 5 | **Tidak ada React ErrorBoundary global** | `App.tsx:191-293` | Error tak terduga menghasilkan blank screen di WebView | Tambah `AppErrorBoundary` dengan tombol recovery & reload (Fase 1). |
| 6 | **Monolithic page files & tanpa Design System (`components/ui/`)** | `RiskAndLotPages.tsx` (1.027 LOC), `AiCenterPage.tsx` (953 LOC), dsb. | Duplikasi ratusan warna/tombol/modal, sulit dijaga konsistensinya | Bangun `src/components/ui/*` & pecah halaman ke file modular per domain (Fase 1–6). |
| 7 | **Halaman sangat panjang tanpa segmented tabs** | `AiCenterPage.tsx`, `RiskAndLotPages.tsx` | Scroll vertikal terlalu jauh di HP & tablet | Segmented tabs 3 bagian di AI Center & 3 bagian di Risk Management dengan badge status di header tab (Fase 5 & 6). |
| 8 | **`Risk Audit` (`GET /risk/audit`) ada di API tapi belum tampil di UI** | `client.ts:445`, `RiskAndLotPages.tsx` | Pengguna tidak bisa melihat riwayat audit perubahan mode risiko di UI | Tampilkan tab **Risk Audit** terhubung ke `dbsApi.riskAudit()` (Fase 6). |
| 9 | **`ReportsPage` tidak merender grafik Equity Curve / Daily P&L** | `ReportsNotificationsSettingsPages.tsx:6-120` | `report.equity_curve` dan `daily_breakdown` sudah dikirim backend namun tidak divisualisasikan | Tambah komponen grafik SVG/Canvas Equity Curve, Daily P&L Bar Chart, & Win/Loss Distribution Donut (Fase 6). |
| 10 | **Layout tablet (`768–1279px`) kurang optimal** | `AppShell.tsx:237,393` (`xl:block` vs `md:hidden`) | Di rentang `768–1279px` tidak ada sidebar rail maupun bottom nav | Aktifkan collapsible icon rail/sidebar mulai `lg` (`1024px`), drawer rapi untuk portrait tablet/mobile (Fase 1). |
| 11 | **Banner `RISK MANAGEMENT DISABLED` terlalu tinggi (~75px)** | `App.tsx:203-223` | Memakan ruang vertikal chart di semua layar | Padatkan menjadi *High-Contrast Slim Safety Bar* (~42px) yang tetap merah mencolok & persisten (Fase 1). |
| 12 | **Tidak ada password visibility toggle di Login** | `LoginPage.tsx:126-133` | Sulit mengecek ketikan password di perangkat sentuh | Tambah tombol show/hide password dengan label aksesibel (Fase 2). |
| 13 | **Copy label usang di Login, TradingMode, dan `client.ts`** | `LoginPage.tsx:66-69`, `TradingModePage.tsx:147`, `client.ts:321` (`app_version: '2.0.3'`) | Informasi versi & mode eksekusi tidak akurat | Selaraskan versi `2.0.5` & mode eksekusi dinamis aktual (Fase 2 & 5). |
| 14 | **Delete BYOK Credential & Revoke Device tanpa konfirmasi / busy guard** | `AiCenterPage.tsx:818-823`, `ReportsNotificationsSettingsPages.tsx:325-331` | Risiko terhapus karena salah ketuk di layar sentuh | Tambah `ConfirmModal` + state `busy` cegah double submit (Fase 5 & 6). |
| 15 | **Uncaught sync throw di `SettingsPage` saat `setApiBaseUrl` gagal + unhandled promise di `NotificationsPage`** | `ReportsNotificationsSettingsPages.tsx:146,200,300` | URL non-HTTPS atau gagal mark-read tidak menampilkan toast error | Bungkus dengan `try/catch`, loading state, & feedback toast (Fase 6). |
| 16 | **Tidak ada loading skeleton & indikator kesegaran data (stale indicator)** | Mayoritas sub-halaman + `DashboardPage.tsx` | Tampilan kosong/loncat saat loading; tidak jelas apakah data segar atau stale saat WS putus | Tambah `PageSkeleton`, `EmptyState`, `ErrorState`, dan timestamp `Last sync / Heartbeat age` (Fase 1 & 3). |
| 17 | **Tipografi numerik belum memakai monospace khusus (`JetBrains Mono`)** | `index.html`, `styles/index.css` | Kolom harga/P&L kurang tajam; CSP `_headers` juga membatasi Google Fonts eksternal | Tambah stack font `'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, monospace` dengan `tabular-nums` dan fallback offline mulus (Fase 1). |
| 18 | **Lot Preview hardcode entry `2650` / SL `2645`** | `RiskAndLotPages.tsx:808-809` | Jauh di bawah harga XAUUSD aktual (~3590+) | Default dinamis ke live Bid aktual (jika tersedia) sambil tetap bisa diedit manual (Fase 6). |
| 19 | **EA Secret / Client ID di VPS Monitor tanpa tombol Copy 1-klik** | `BacktestingAndMonitorPages.tsx:281-287` | Rentan salah salin saat setup MT5 di VPS | Tambah tombol Copy-to-Clipboard aman tanpa menyimpan ke log/storage (Fase 6). |
| 20 | **Kepadatan tabel di layar mobile sempit** | `TradingAndHistoryPages.tsx`, `BacktestingAndMonitorPages.tsx`, `AiCenterPage.tsx` | Tabel lebar memaksa scroll horizontal canggung di HP | Tambahkan mobile card view responsif untuk tabel utama sambil mempertahankan tabel terstruktur di tablet/desktop (Fase 3, 5, 6). |

---

## 5. Review Keamanan Defensif (17 Domain — Section 8)

| Domain Keamanan | Status Audit Baseline | Catatan & Tindakan di `v2.0.5` |
|---|---|---|
| **Auth / JWT / Refresh / Logout** | Baik (`sessionStorage` di web, Keystore di Android, single-flight refresh) | Pertahankan; jangan pernah simpan token di `localStorage` atau cetak ke console. |
| **BYOK Credential Custody** | Baik (terenkripsi Fernet di backend, hanya tampil masked di UI) | Tambah modal konfirmasi saat hapus; jangan tampilkan plaintext key. |
| **SSRF & URL Validation** | Baik (`url_safety.py`, `validateServerUrl` enforce HTTPS, `DbsNativeBridge` allowlist) | Perbaiki `try/catch` di `SettingsPage` agar pesan error validasi tampil aman. |
| **WebSocket Auth** | Baik (single-use ticket `/auth/ws-ticket`, JWT tidak ada di query string) | Pertahankan penuh tanpa perubahan protokol. |
| **CORS, Security Headers & CSP** | Baik (`main.py` headers, `public/_headers` HSTS/CSP/nosniff/DENY) | Perhatikan CSP `style-src`/`font-src`: pastikan UI tampak tajam meski font eksternal diblokir CSP/offline. |
| **Android WebView & Bridge** | Baik (`allowFileAccess=false`, `allowContentAccess=false`, `MIXED_CONTENT_NEVER_ALLOW`, origin lock `appassets.dbs.local`, `allowBackup=false`) | Pertahankan seluruh hardening; tidak menambah `@JavascriptInterface` baru yang tidak perlu. |
| **CSV Export / MediaStore** | Baik (`sanitizeCsvCell` anti-formula injection, `safeName` regex di Kotlin) | Pertahankan di `TradeHistoryPage` & `ReportsPage`. |
| **Emergency Stop & Risk-Off** | Baik (backend enforced + 2-step UI confirmation + persistent banner) | Pertahankan seluruh konfirmasi eksplisit; jangan lemahkan pengaman. |
| **MT5 HMAC / Nonce / Isolation / Rate Limit / Audit Logs** | Baik (terverifikasi 36/36 test termasuk `test_phase7_security_hardening.py`) | Zero perubahan pada backend security layers. |
| **Risiko Tersisa yang Dicatat Jujur** | — | 1) Tidak ada automated frontend unit tests di baseline (akan ditambah verifikasi build + static/smoke checks); 2) `network_security_config.xml` mengizinkan HTTP hanya untuk loopback dev (`localhost/127.0.0.1/10.0.2.2`), `base-config` tetap `cleartextTrafficPermitted="false"`. |

---

## 6. Rencana Implementasi Bertahap (`FASE 1` → `FASE 7`)

Setiap fase ditutup dengan **typecheck + build + ringkasan perubahan + pemeriksaan zero-regression** sebelum lanjut ke fase berikutnya:

1. **FASE 1 — Design System & App Shell**:
   - Token Obsidian Institutional (`index.html`, `src/styles/index.css`).
   - Library modular `src/components/ui/` (`Button`, `Card`, `MetricTile`, `Badge`, `Tabs`, `Switch`, `Modal`, `FormControls`, `Table`, `States`, `ErrorBoundary`).
   - Redesign `AppShell.tsx` (Sidebar terkelompok 5 kategori `WORKSTATION / INTELLIGENCE / RISK & CAPITAL / OPERATIONS / SYSTEM`, collapsible mulai `lg/1024px`, live top status bar `Backend/MT5/EA/AI`, live active symbol strip, Command Palette `Ctrl/Cmd+K`, Mobile Bottom Nav + safe-area) & `App.tsx` (History API sync untuk Android Back, slim Risk-Off bar, ErrorBoundary, toast).
2. **FASE 2 — Splash Screen & Authentication**:
   - Poles 6-stage real `SplashScreen` (mempertahankan logo asli `6126d461...` + timeout & recovery tanpa infinite loading).
   - Redesign `LoginPage` (tab Login/Register, password visibility toggle, Backend HTTPS URL panel, update versi `v2.0.5`, hapus copy usang).
3. **FASE 3 — Dashboard & Trading Workstation**:
   - Redesign `DashboardPage` mengikuti hierarki referensi (Account Overview bar, 6–7 KPI row termasuk Today P/L riil, Chart 8-col + AI Trading Signal & Quick Control 4-col, tab bottom panel `Open Positions | Pending Orders | Trade History | Execution Logs` + `Market & System Status` card).
   - Pisahkan `TradingPage.tsx` & `TradeHistoryPage.tsx` dengan kontrol aman anti-double-submit, mobile card views, & Emergency Stop modal.
4. **FASE 4 — Live Chart Stability & Refactor**:
   - Refactor total `LightweightXauChart.tsx`: pisahkan lifecycle `createChart` dari update data/price-lines inkremental (**0 flicker, zoom/pan terjaga**), tambah OHLC/EMA legend bar, tombol fullscreen, cleanup ketat pada unmount/switch TF, dan handling aman `0`/`1`/invalid candles.
5. **FASE 5 — AI Center & Strategy Management**:
   - Redesign `AiCenterPage.tsx` menjadi 3 segmented tabs (`AI Control & Mode` | `Providers & Models` | `Decision History`) dengan Master Toggle `AI Aktif` selalu terlihat, 3-Mode Cards (`Standard / Full AI / Hybrid`), konfirmasi hapus BYOK, dan tampilan Breakdown/Pending Evaluations rapi.
   - Redesign `TradingModePage.tsx` (execution status dinamis) & `StrategiesPage.tsx` (search/filter + split editor + modal konfirmasi hapus).
6. **FASE 6 — Risk, Lot, Backtesting, Reports, VPS Monitor, Notifications & Settings**:
   - Pecah file monolitik menjadi halaman modular per domain.
   - **RiskManagementPage**: 3 tabs (`Risk Mode & Limits` | `Auto Protection (BE/Trailing)` | `Risk Audit` terhubung ke `GET /risk/audit`).
   - **LotManagementPage**: default preview harga dari live Bid aktual + tampilan broker spec jelas.
   - **BacktestingPage**: fix bug `activeSymbol` + grafik Equity Curve simulasi.
   - **ReportsPage**: tambah grafik **Equity Curve**, **Daily P&L Bar Chart**, dan **Win/Loss Distribution Donut** dari data deal MT5 riil + pertahankan CSV & Print/PDF.
   - **VpsMonitorPage**, **NotificationsPage**, **SettingsPage** (termasuk sub-tab `Security & Devices` + perbaikan `try/catch` URL & konfirmasi revoke).
7. **FASE 7 — Android Hybrid Alignment, Build & Final Verification**:
   - Selaraskan warna status/nav bar Android `MainActivity.kt` ke Obsidian `#050911` & versi `2.0.5` (`versionCode 8`), tanpa melemahkan hardening `DbsNativeBridge`.
   - Build produksi Web App → sinkronkan ke `android-app/app/src/main/assets/web/` → build APK debug → verifikasi lengkap (typecheck, web build, backend 36/36 pytest, Android Gradle build, regression checklist, `git diff --check`, konfirmasi `main` tidak disentuh).

---

**Apakah Anda menyetujui laporan FASE 0 ini untuk memulai FASE 1 — Design System & App Shell pada branch `feature/v2.0.5-redesign`?**
