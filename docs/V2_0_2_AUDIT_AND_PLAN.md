# DBS TRADE v2.0.2 — Repository Audit, Gap Analysis & Incremental Upgrade Plan
**Target Release:** `DBS TRADE v2.0.2 — FULL AI ANALYSIS MODE` (from baseline `v2.0.1`)

## 1. Repository Audit (Verified Actual Structure)
| Component | Actual Path | Existing Capability (`v2.0.1`) | Action for `v2.0.2` |
|---|---|---|---|
| Market Analysis & Indicators | `backend/app/strategies/{smc,ict,cisd,fvg,builder}/` | Closed-candle SMC/ICT/CISD/FVG, ATR, EMA, RSI, ADX, Session | **Reuse directly** via new compact multi-TF context builder |
| AI Schemas & Prompts | `backend/app/ai/schemas.py`, `backend/app/ai/prompts/templates.py` | Strict `AIDecisionResponse` (`APPROVE/REJECT/WAIT`, limit-only) | **Extend** additively with `FullAIDecisionResponse` & `PendingReanalysisResponse` |
| AI Optimizer & BYOK | `backend/app/ai/optimizer/service.py`, `adapters/providers.py` | Fernet BYOK 6 providers, SSRF protection, budget guard, caching | **Extend** with `evaluate_full_ai_analysis` & `evaluate_pending_reanalysis` |
| Decision Pipeline | `backend/app/decision/pipeline.py` | Scanner-first 16-step pipeline | **Extend** with `run_full_ai_decision_pipeline` & `run_pending_order_reanalysis` |
| Independent Risk Engine | `backend/app/risk/engine.py` | Final authority (SL, RR, spread, drawdown, lot, margin, exposure) | **Extend** with opt-in `allow_market_execution` (LIVE off by default) + slippage & pending modification validation |
| Trade Cycle Manager | `backend/app/trade_cycle/manager.py` | Persistent Single Active Trade Cycle Lock (`uq_trade_cycles_active_account`) | **Extend** with `create_idempotent_market_command`, `create_idempotent_modify_pending_command`, `create_idempotent_cancel_pending_command` |
| MT5 Bridge & Reconciler | `backend/app/api/v1/mt5_bridge.py`, `reconciler.py`, `auth.py` | HMAC-SHA256, persistent `EANonce`/`EAProcessedEvent`, fail-closed reconciliation | **Extend** for `PLACE_MARKET_ORDER`, `MODIFY_PENDING`, cancel-before-replace (`REPLACE_PENDING`), auto re-analysis on closed M5/M15 |
| Monitoring Worker | `backend/app/monitoring/worker.py` | Stale heartbeat detection & fail-closed alerts | **Extend** with periodic pending order re-analysis check (no duplicate worker) |
| Database & Migrations | `backend/app/models/entities.py`, `migrations/versions/0001..0002` | 32 normalized entities (PostgreSQL / SQLite test) | **Additive** columns on `BrokerAccount`, `PendingOrder`, `AIAnalysis` + `PendingOrderEvaluation` table (`0003_full_ai_analysis_mode.py`) |
| MT5 Expert Advisor | `mt5-ea/DBS_TRADE.mq5`, `Include/{BrokerValidator,OrderExecutor,Config}.mqh` | `BUY_LIMIT`/`SELL_LIMIT` only, `JsonEscape`, `TimeTradeServer` expiry, HMAC | **Extend** with separated `ExecuteMarketOrder` (`InpAllowMarketExecution = false` default) & `ModifyPendingOrder` |
| Web & Hybrid Android UI | `web-app/src/`, `android-app/` (`versionCode=4`, `v2.0.1`) | Institutional PRO Dashboard + 13 modules bundled in Hybrid Android APK | **Extend** `AiCenterPage`, `DashboardPage`, `TradingModePage` + bump to `v2.0.2` (`versionCode=5`) |

## 2. Gap Analysis
1. **Autonomous Full AI Decision (`BUY_LIMIT`, `SELL_LIMIT`, `BUY_NOW`, `SELL_NOW`, `WAIT`, `NO_TRADE`)**: Currently AI only confirms pre-detected scanner setups.
2. **Pending Order Auto Re-Analysis & Lifecycle**: Currently untouched pending orders wait passively until expiry. Needs event-driven M5/M15 re-evaluation with `KEEP_PENDING`, `MODIFY_PENDING`, `CANCEL_PENDING`, `REPLACE_PENDING`, `EXECUTE_MARKET`, `WAIT`, `NO_TRADE`, cooldowns, max modification cap, and cancel-first safety before replacement.
3. **Separated Market Execution Path**: Needs opt-in `PLACE_MARKET_ORDER` passing Risk Engine, quote freshness, slippage check, and LIVE explicit confirmation (OFF by default on LIVE).
4. **Full AI Observability & UI**: Needs `/ai/full-mode/*` endpoints and non-disruptive UI panels in Web Dashboard & Android APK.

## 3. Compatibility & Rollback Strategy
- **Backward Compatibility**: `full_ai_mode_enabled=False` and `market_execution_enabled=False` by default on all accounts. All `v2.0.1` endpoints, scanner-confirm flow, and 26 existing tests remain 100% functional.
- **Database Rollback**: `0003_full_ai_analysis_mode.py` is purely additive (nullable/defaulted columns + 1 new table). Rollback can either disable `full_ai_mode_enabled=False` via API with zero downtime, or run `alembic downgrade 0002_security_hardening` without touching any existing `v2.0.1` data.
