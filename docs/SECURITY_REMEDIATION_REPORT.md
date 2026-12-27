# DBS TRADE — Security Remediation Report (`v2.0.1`)

**Tanggal:** 2026-12-27  
**Referensi Audit:** `DBS-SEC-001` s.d. `DBS-SEC-019` (3 Critical, 7 High, 7 Medium, 2 Low)  
**Status:** **19/19 TEMUAN DITANGANI & DIVERIFIKASI** (siap staging; tidak auto-deploy ke produksi tanpa persetujuan eksplisit)

---

## Ringkasan Status Perbaikan (19/19 Resolved)

| ID | Severity | Status | File Utama yang Diperbaiki |
|---|---|---|---|
| `DBS-SEC-001` | Critical | **FIXED** | `backend/app/api/v1/trading.py`, `backend/app/api/v1/mt5_bridge.py` |
| `DBS-SEC-011` | Critical | **FIXED** | `backend/app/core/config.py` |
| `DBS-SEC-012` | Critical | **FIXED** | `backend/pyproject.toml`, `web-app/package.json`, `web-app/package-lock.json` |
| `DBS-SEC-002` | High | **FIXED** | `backend/app/api/v1/mt5_bridge.py`, `mt5-ea/DBS_TRADE.mq5` |
| `DBS-SEC-003` | High | **FIXED** | `backend/app/mt5_bridge/auth.py`, `backend/app/core/rate_limit.py`, `backend/app/models/entities.py`, `backend/migrations/versions/0002_security_hardening.py` |
| `DBS-SEC-005` | High | **FIXED** | `android-app/.../hybrid/DbsNativeBridge.kt`, `MainActivity.kt`, `web-app/src/api/client.ts` |
| `DBS-SEC-007` | High | **FIXED** | `backend/app/api/v1/mt5_bridge.py`, `backend/app/models/entities.py`, `0002_security_hardening.py` |
| `DBS-SEC-010` | High | **FIXED** | `backend/app/api/v1/mt5_bridge.py` |
| `DBS-SEC-013` | High | **FIXED** | `backend/app/core/url_safety.py`, `backend/app/api/v1/ai.py`, `backend/app/ai/adapters/providers.py` |
| `DBS-SEC-014` | High | **FIXED** | `backend/app/api/v1/auth.py`, `backend/app/api/v1/system.py`, `backend/app/core/rate_limit.py`, `web-app/src/api/client.ts` |
| `DBS-SEC-004` | Medium | **FIXED** | `mt5-ea/DBS_TRADE.mq5` |
| `DBS-SEC-006` | Medium | **FIXED** | `backend/app/api/v1/trading.py` |
| `DBS-SEC-008` | Medium | **FIXED** | `backend/app/main.py` |
| `DBS-SEC-009` | Medium | **FIXED** | `mt5-ea/DBS_TRADE.mq5` |
| `DBS-SEC-015` | Medium | **FIXED** | `backend/app/api/v1/mt5_bridge.py` |
| `DBS-SEC-016` | Medium | **FIXED** | `android-app/.../core/security/SecureTokenStore.kt`, `web-app/src/api/client.ts` |
| `DBS-SEC-017` | Medium | **FIXED** | `infrastructure/backups/backup_postgres.sh`, `infrastructure/docker/entrypoint.sh`, `Dockerfile.backend`, `docker-compose.yml`, `web-app/public/_headers` |
| `DBS-SEC-018` | Low | **FIXED** | `android-app/app/build.gradle.kts`, `android-app/app/proguard-rules.pro`, `mt5-ea/Include/HttpClient.mqh`, `mt5-ea/DBS_TRADE.mq5` |
| `DBS-SEC-019` | Low | **FIXED** | `backend/app/auth/service.py`, `backend/app/core/rate_limit.py` |

---

## Catatan Pengamanan Tambahan (Bonus)
- **Android 15 Tablet Safe-Area Insets**: `MainActivity.kt` kini menerapkan `WindowInsetsCompat` (`systemBars | displayCutout`) sehingga jam status bar tablet di pojok kiri atas tidak lagi menumpuk dengan judul **DBS TRADE**.
- **ZIP File Permissions (`0644`)**: Paket `DBS-TRADE-WebApp-v2.0.1-dist.zip` kini ditulis dengan atribut UNIX `0644` eksplisit agar langsung siap ekstrak di cPanel tanpa `403 Forbidden`.
