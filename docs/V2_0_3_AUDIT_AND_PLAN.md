# DBS TRADE v2.0.3 — Phase Zero Audit & Technical Implementation Plan

- **Verified Rollback Point**: Git commit `70355c94eef62e0032dd9830e878071592f779a1` (annotated tag `v2.0.2`, live & healthy on Railway, 30/30 pytest passing).
- **Upgrade Scope**: Incremental enhancement directly on top of `v2.0.2` (zero rewrite, zero duplicate modules, zero feature removal, logo & security controls preserved bit-for-bit).

## Audit Findings
1. **Strategy Management (`strategies.py`, `StrategiesPage.tsx`)**:
   - Currently supports `GET /strategies`, `POST /strategies`, `GET /strategies/{id}`, `PUT /strategies/{id}`, and `POST /strategies/{id}/backtest`.
   - Missing: soft-delete/archive (`DELETE /strategies/{id}`) with Active Strategy Protection, `POST /strategies/{id}/duplicate`, explicit `POST /strategies/{id}/enable` & `disable`, enriched version/module/timestamp fields in list response, and Edit/Duplicate/Enable-Disable/Delete UI controls + confirmation modal.
2. **Risk Management (`risk/engine.py`, `trading.py`, `RiskAndLotPages.tsx`)**:
   - Currently enforces a single hardcoded mode with all configurable limits always active.
   - Missing: 5 selectable operating modes (`PROTECTED`, `BALANCED`, `AGGRESSIVE`, `CUSTOM`, `OFF`), central `resolve_effective_risk_config()`, per-parameter enabled/disabled state tracking, mandatory confirmation acknowledgments for `AGGRESSIVE` & `OFF`, queued mode changes during active trade cycles (`pending_risk_mode`), `RISK_MODE_OFF` execution audit trail, strict separation between disabled configurable policies vs always-active mandatory technical & broker validations, and persistent warning banners across Web & Android.

## Implementation Order
1. **DB & Migration (`0004_strategy_mgmt_and_five_risk_modes.py`)**: Additive columns on `strategies`, `risk_settings`, `risk_assessments`, and `trade_cycles` (safe `upgrade()` and `downgrade()`).
2. **Central Effective Risk Configuration Engine (`app/risk/engine.py`)**: 5 operating modes, presets, per-parameter switches, OFF-mode configurable-policy bypass while preserving all mandatory technical & broker checks.
3. **Backend APIs (`app/api/v1/strategies.py`, `app/api/v1/trading.py`)**: Full Strategy CRUD + active protection + soft delete, Risk 5-mode endpoints + acknowledgments + active-cycle queuing + audit history, enriched Dashboard payload.
4. **AI, Pipeline & Cycle Manager Integration (`app/decision/pipeline.py`, `app/decision/market_context.py`, `app/ai/prompts/templates.py`, `app/trade_cycle/manager.py`)**: Pass active strategy & effective risk mode to AI & Risk Engine, persist `RISK_MODE_OFF` audit records, apply queued `pending_risk_mode` at cycle boundary.
5. **Web Dashboard & Hybrid Android APK (`web-app/`, `android-app/`)**: Upgraded Strategy Builder cards/edit/delete modal, Risk Operating Mode 5-card selector, Aggressive/OFF confirmation modals, per-parameter toggles, persistent OFF warning banner across screens, rebuild Vite bundle + cPanel ZIP + Android APK `v2.0.3` (`versionCode=6`).
6. **Testing, Docs & Local Commit**: Comprehensive `test_phase9_strategy_and_risk_modes_v203.py` covering every checklist item, full regression verification (`ruff`, `mypy`, `pytest`), `CHANGELOG.md`, `docs/V2_0_3_RELEASE_REPORT.md`, and local commit (no auto-deploy).
