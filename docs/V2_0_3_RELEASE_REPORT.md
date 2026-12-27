# DBS TRADE v2.0.3 — Technical Release Report
## Advanced Strategy Management + Five-Mode Risk Management + Full Risk Management OFF

- **Baseline / Rollback Point**: `v2.0.2` (`70355c94eef62e0032dd9830e878071592f779a1`)
- **Target Version**: **`v2.0.3`** (Web `2.0.3`, Backend `2.0.3`, Android `versionCode=6 / versionName=2.0.3`)
- **Status Produksi**: **BELUM di-push / BELUM di-deploy otomatis** (menunggu otorisasi eksplisit pengguna).

---

## 1. Files Modified & Added
### Added
- `docs/V2_0_3_AUDIT_AND_PLAN.md`
- `docs/V2_0_3_RELEASE_REPORT.md`
- `backend/migrations/versions/0004_strategy_risk_modes.py`
- `backend/tests/test_phase9_strategy_and_risk_modes_v203.py`

### Modified
- **Backend**: `backend/pyproject.toml`, `backend/app/core/config.py`, `backend/app/models/entities.py`, `backend/app/risk/engine.py`, `backend/app/api/v1/strategies.py`, `backend/app/api/v1/trading.py`, `backend/app/trade_cycle/manager.py`, `backend/app/decision/pipeline.py`, `backend/app/ai/prompts/templates.py`, `backend/app/ai/optimizer/service.py`, `docs/api/openapi.json`.
- **Web & Android**: `web-app/package.json`, `web-app/src/types/api.ts`, `web-app/src/api/client.ts`, `web-app/src/App.tsx`, `web-app/src/pages/StrategiesPage.tsx`, `web-app/src/pages/RiskAndLotPages.tsx`, `web-app/src/pages/DashboardPage.tsx`, `web-app/dist/*`, `android-app/app/build.gradle.kts`, `android-app/app/src/main/assets/web/*`, `CHANGELOG.md`.

## 2. Modules Modified
- **Risk Engine**: `app.risk.engine` (`RiskOperatingMode`, `resolve_effective_risk_config`, `RiskEngine.evaluate`).
- **Strategy API**: `app.api.v1.strategies` (CRUD lengkap + Duplicate + Enable/Disable + Soft-Delete + Active Strategy Protection).
- **Risk & Dashboard API**: `app.api.v1.trading` (5-mode selector, presets, acknowledgments, active-cycle queuing, effective config, risk audit, dashboard `risk_status`).
- **Decision Pipeline, AI & Cycle Manager**: `app.decision.pipeline`, `app.ai.prompts.templates`, `app.ai.optimizer.service`, `app.trade_cycle.manager`.
- **Frontend & Android Hybrid**: `StrategiesPage`, `RiskManagementPage`, `DashboardPage`, `App` shell persistent banner, bundled into `com.dbstrade.app` APK.

## 3. Database Changes (Migration `0004_strategy_risk_modes`)
- `strategies`: `+status`, `+is_deleted` (indexed), `+deleted_at` (soft-archival — zero cascade delete of historical trades/versions/audits).
- `risk_settings`: `+risk_mode` (default `PROTECTED` — NEVER auto-OFF for existing users!), `+pending_risk_mode`, `+parameter_states_json`, `+aggressive_acknowledged`, `+aggressive_acknowledged_at`, `+off_acknowledged`, `+off_acknowledged_at`, `+off_activated_by_user_id`, `+mode_updated_at`.
- `risk_assessments`: `+risk_mode`, `+disabled_policies_json`, `+mandatory_checks_json`, `+effective_config_json`.
- `trade_cycles`: `+strategy_id` (indexed), `+risk_mode_locked`.
- Idempotent `upgrade()` & safe `downgrade()` back to `0003_full_ai_analysis_mode`.

## 4. API Changes
- **Strategy**:
  - `GET /api/v1/strategies` (non-deleted by default; returns `version_number`, `modules_config`, `thresholds`, `status`, `in_active_cycle`, `created_at`, `updated_at`)
  - `PUT /api/v1/strategies/{strategy_id}` (supports `instrument` edit, creates new immutable `StrategyVersion`, syncs mode profiles)
  - `POST /api/v1/strategies/{strategy_id}/duplicate`
  - `POST /api/v1/strategies/{strategy_id}/enable` & `/disable`
  - `DELETE /api/v1/strategies/{strategy_id}` (soft-delete + HTTP 409 `STRATEGY CURRENTLY IN USE` protection)
- **Risk**:
  - `GET /api/v1/risk/modes`
  - `POST /api/v1/risk/mode`
  - `GET /api/v1/risk/effective`
  - `GET /api/v1/risk/audit`
  - Extended `GET/PUT /api/v1/risk/settings` & `GET /api/v1/dashboard`.

## 5. Frontend Changes (Web App `v2.0.3`)
- **Strategy Builder**: Full Create/Edit form with symbol selector, saved cards with version/status/dates/active-cycle badge, compact Edit/Duplicate/Enable-Disable/Delete buttons, exact `Hapus Strategi?` confirmation modal.
- **Risk Management Center**: `RISK OPERATING MODE` 5-card color-coded selector (Green Protected, Blue Balanced, Amber Aggressive, Neutral Custom, Red OFF), mandatory confirmation modals (`Aktifkan Aggressive Mode?` & `Matikan Risk Management?`) with required checkboxes, per-parameter ON/OFF toggles in Custom/Aggressive, Effective Configuration explainability card, persistent red OFF warning across all screens (`App.tsx` shell + `RiskManagementPage` + `DashboardPage`).

## 6. Android Changes (`DBS-TRADE-v2.0.3-PRO.apk`)
- Hybrid APK (`com.dbstrade.app`, `versionCode=6`, `versionName="2.0.3"`) bundles the upgraded `v2.0.3` UI directly into `assets/web/` and shares the exact same authoritative Backend APIs & native Kotlin JWT bridge, guaranteeing 100% Web/Android parity and persistence across restarts.
- Original logo `dbs-trade-logo.png` verified bit-for-bit (`SHA-256: 6126d46139fab9109ff717d25a3b2eb6aa399111327ed22c0e4406f1bf5be5d8`).

## 7. Backend & 8. Risk Engine Changes
- Central `resolve_effective_risk_config()` resolves enabled, relaxed, disabled configurable policies alongside all 13 mandatory technical protections.
- In `RISK MANAGEMENT OFF`: disables all 13 user-configurable risk limits, never misrepresents them as passed, marks `audit_label="RISK_MODE_OFF"` and `display_notice="RISK MANAGEMENT CHECKS DISABLED BY USER"`, records `RISK_MODE_OFF_EXECUTION` audit events, and continues strictly enforcing all mandatory technical & broker checks (HMAC, auth, exact symbol, volume step/limits, broker margin, SL/TP geometry, broker stops_level, data staleness, idempotency, Single Active Trade Cycle Lock, emergency stop).
- Active-cycle risk mode changes are safely queued to `pending_risk_mode` and automatically applied by `SingleActiveTradeCycleManager.transition()` on terminal cycle exit.

## 9. Security Changes
- Strict ownership validation (`user_id == current_user.id` / `get_owned_account`) on every strategy & risk endpoint.
- Mandatory backend-enforced acknowledgments (`acknowledge_aggressive`, `acknowledge_off`) cannot be bypassed from the frontend.
- Comprehensive audit logging for all strategy & risk lifecycle events with zero secrets or passwords logged.
- Preserved all 19 `v2.0.1` security controls (`DBS-SEC-001`..`DBS-SEC-019`).

## 10. Test Results
- Executed in automated test run (`ruff`, `mypy`, `pytest -v`, `tsc --noEmit`, `vite build`, `gradle assembleDebug`):
  - **33 / 33 backend pytest PASSED** (26 `v2.0.1` + 4 `v2.0.2` + 3 `v2.0.3` Phase 9 suites covering Strategy CRUD/Ownership/Active Protection/Soft-Delete, 5 Risk Modes/Confirmations/Active-Cycle Queuing/Audit, and OFF Mode Configurable-Disable vs Mandatory-Technical-Enforcement).
  - `ruff check app tests`: 0 errors.
  - `mypy app`: 0 errors (72 source files).
  - `web-app`: `tsc --noEmit` 0 errors, `vite build` succeeded, cPanel ZIP (`0644`) built.
  - `android-app`: `DBS-TRADE-v2.0.3-PRO.apk` (`BUILD SUCCESSFUL`).

## 11. Remaining Limitations & Recommendations
- Recommend testing `AGGRESSIVE`, `CUSTOM`, and `OFF` modes exclusively on a **DEMO** MT5 account first before considering any LIVE account changes.
- Existing MT5 EA `v2.0.2` remains 100% compatible without requiring recompilation on VPS, because all five risk modes and strategy controls are enforced authoritatively in Backend while MT5 EA retains its mandatory broker-side safety checks.

## 12. Deployment Readiness & Rollback Plan
- **Rollback**:
  1. Instant: switch `risk_mode` back to `PROTECTED` via UI or `POST /api/v1/risk/mode`.
  2. Database: `alembic downgrade 0003_full_ai_analysis_mode`.
  3. Release: redeploy git tag `v2.0.2` (`70355c9`), re-extract `DBS-TRADE-WebApp-v2.0.2.zip`, and reinstall `DBS-TRADE-v2.0.2-PRO.apk`.
- **Ready for push & release** once explicitly authorized by the user.
