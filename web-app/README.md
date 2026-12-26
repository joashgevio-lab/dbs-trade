# DBS TRADE — Institutional Trading Control Center PRO (Web App V2.0)

Responsive Institutional Web Control Center built with **React 19 + TypeScript + Vite + Tailwind CSS v4 + TradingView Lightweight Charts**.

## Key Invariants
- **Original Logo Preserved**: Uses bit-for-bit copy of `branding/assets/exports/dbs_trade_playstore_512.png` at `public/brand/dbs-trade-logo.png` with `object-fit: contain`.
- **Zero Fabricated Financial Data**: Displays real MT5 balances, equity, spread, candles, and 30-day deal analytics from the DBS TRADE Backend API (`—` / diagnostic states when MT5 is offline or has no deals).
- **Trading Safety**: BUY_LIMIT / SELL_LIMIT only (market orders permanently disabled), Single Active Trade Cycle Lock enforced server-side, Emergency Stop with explicit confirmation modal.
- **Security**: Auth JWTs stored in `sessionStorage` with single-flight auto-refresh on HTTP 401; BYOK AI API keys are never stored in browser storage.

## Local Development & Staging

```bash
cp .env.example .env.local
npm install
npm run typecheck
npm run dev      # http://127.0.0.1:5173
```

## Production Build

```bash
npm run build    # outputs to dist/
npm run preview  # http://127.0.0.1:4173
```

## Cloudflare Pages Deployment
- **Root Directory**: `web-app`
- **Build Command**: `npm ci && npm run build`
- **Output Directory**: `dist`
- **Environment Variable**: `VITE_API_BASE_URL=https://dbs-trade-backend-production.up.railway.app/api/v1`
- Remember to add your exact Cloudflare Pages domain (e.g., `https://dbs-trade.pages.dev`) to `DBS_ALLOWED_ORIGINS` on Railway `dbs-trade-backend`.
