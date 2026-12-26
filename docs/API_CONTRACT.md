# DBS TRADE — Verified Actual API Contract (v1)

Sumber kebenaran: `docs/api/openapi.json` (50 paths terverifikasi di backend FastAPI).

## 1. Auth, Users & Devices
- `POST /api/v1/auth/register` — Registrasi user + auto-create default DEMO XAUUSD account
- `POST /api/v1/auth/login` — Login → `access_token` (15m), `refresh_token` (14d), `user_id`, `role`
- `POST /api/v1/auth/refresh` — Rotasi refresh token + deteksi reuse family revocation
- `POST /api/v1/auth/logout` — Revoke sesi aktif
- `GET /api/v1/users/me`, `PATCH /api/v1/users/me`
- `GET /api/v1/devices`, `POST /api/v1/devices`, `DELETE /api/v1/devices/{device_id}`

## 2. Dashboard, Accounts, Trading Mode & Execution Controls
- `GET /api/v1/dashboard` — Agregasi status sistem, metrik MT5, active cycle lock, pending/position, AI, risk status, alerts
- `GET /api/v1/accounts`, `POST /api/v1/accounts`, `POST /api/v1/accounts/{account_id}/activate-live`
- `GET /api/v1/trading/mode`, `PUT /api/v1/trading/mode`
- `GET /api/v1/trading/status`, `POST /api/v1/trading/start`, `POST /api/v1/trading/stop`, `POST /api/v1/trading/emergency-stop`
- `GET /api/v1/signals`, `GET /api/v1/orders`, `GET /api/v1/positions`, `GET /api/v1/history`, `GET /api/v1/trade-cycles`
- `POST /api/v1/trade-cycles/{cycle_id}/resolve-error-lock`

## 3. Strategies, Backtest, Risk & Lot
- `GET /api/v1/strategies`, `POST /api/v1/strategies`, `GET /api/v1/strategies/{strategy_id}`, `POST /api/v1/strategies/{strategy_id}/backtest`
- `GET /api/v1/risk/settings`, `PUT /api/v1/risk/settings`
- `GET /api/v1/lot/settings`, `PUT /api/v1/lot/settings`

## 4. AI Center (BYOK)
- `GET /api/v1/ai/providers`
- `GET /api/v1/ai/credentials`, `POST /api/v1/ai/credentials`, `DELETE /api/v1/ai/credentials/{credential_id}`
- `POST /api/v1/ai/test-connection`
- `GET /api/v1/ai/models`, `POST /api/v1/ai/models/refresh`
- `GET /api/v1/ai/active-config`, `PUT /api/v1/ai/active-config`
- `GET /api/v1/ai/usage`, `GET /api/v1/ai/cost`

## 5. Market Data, MT5 Bridge, System, Audit & Notifications
- `GET /api/v1/market-data/candles?symbol=XAUUSD&timeframe=M15&limit=80`
- `GET /api/v1/mt5/status`, `POST /api/v1/mt5/connect`, `POST /api/v1/mt5/disconnect`
- EA HMAC endpoints: `/mt5/ea/heartbeat`, `/mt5/ea/symbol-specs`, `/mt5/ea/market-data`, `/mt5/ea/commands`, `/mt5/ea/commands/{command_id}/ack`, `/mt5/ea/events`, `/mt5/ea/reconcile-snapshot`
- `GET /api/v1/system/health`, `GET /api/v1/audit-logs`, `GET /api/v1/notifications`, `POST /api/v1/notifications/{notification_id}/read`
- WebSocket: `WS /api/v1/ws?token=<access_token>`
