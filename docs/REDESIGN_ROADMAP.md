# DBS TRADE PRO V2.0 — Incremental Redesign Roadmap

| Fase | Ruang Lingkup | Deliverable & Gate Verifikasi |
|---|---|---|
| **Phase 1–2** | Repository Audit, Architecture Audit, Brand Asset Inventory, API Gaps, Security Audit | 7 dokumen di `docs/` (SELESAI) |
| **Phase 3** | Institutional Design System (`#070D17` Navy, `#D6AE63` Gold, `#19C7C8` Cyan, Inter/Manrope, `tabular-nums`) + Original Logo Preservation | `web-app/` Vite + React + TypeScript + Tailwind v4 setup + `/brand/dbs-trade-logo.png` bit-for-bit |
| **Phase 4** | Premium 6-Stage Animated Splash Screen (`SplashScreen`, `SplashLogo`, `SplashProgress`, `InitializationStatus`, `SplashTransition`) | Real backend/auth/MT5 initialization, Cold/Warm start, `prefers-reduced-motion`, error & retry |
| **Phase 5** | Responsive Application Shell (Desktop >=1200px collapsible sidebar, Tablet 768–1199px drawer, Mobile 360–767px compact header + bottom nav) | Zero horizontal overflow across all 7 screen widths |
| **Phase 6–7** | Master Reference Dashboard + TradingView Lightweight Charts (`M1..D1`, volume, Bid/Ask, Entry/SL/TP, crosshair, zoom/pan, diagnostic states) + MT5/VPS Monitor | Data 100% dari API/WebSocket riil, tidak ada nilai fabrikasi |
| **Phase 8–11** | All 13 Real Modules: Dashboard, Trading Mode, Strategies, AI Center, Trading, Trade History (CSV), Risk Management, Lot Management, Backtesting, VPS/MT5 Monitor, Reports & Analytics, Notifications, Settings | Setiap halaman terhubung ke endpoint backend nyata |
| **Phase 12–13** | Backend Additive Enhancements (`performance_30d`, `risk_guard`, `used_margin`, `margin_level`, `/reports/analytics`, `/history/export.csv`, `PUT /strategies/{id}`), Security & Performance Optimization (lazy-loaded routes) | `pytest`, `ruff`, `mypy`, `tsc --noEmit`, `vite build` |
| **Phase 14–16** | Responsive QA (360px–1920px), Staging verification, Production Readiness Checklist | **Stop sebelum production deploy hingga mendapat persetujuan eksplisit pengguna** |
