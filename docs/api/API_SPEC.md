# DBS TRADE — REST API & WebSocket Specification

Versi: `v1` | Base Path: `/api/v1` | OpenAPI JSON: `/api/v1/openapi.json` | Docs: `/api/v1/docs`

## 1. Standar Kontrak API

- **Auth Client (Android/Dashboard)**: `Authorization: Bearer <access_token>` (JWT HS256/RS256 berumur pendek, default 15 menit). Refresh token dirotasi pada setiap panggilan `/api/v1/auth/refresh` dan seluruh token family dicabut bila terdeteksi *reuse*.
- **Auth MT5 EA**: Header `X-DBS-Client-Id`, `X-DBS-Timestamp` (UTC Unix seconds, window toleransi ±30s), `X-DBS-Nonce` (UUID anti-replay), `X-DBS-Signature` (`HMAC-SHA256(secret, method + path + timestamp + nonce + sha256(body))`).
- **Ownership & Authorization**: Backend selalu mengikat resource ke `current_user.id` dari token terautentikasi; `user_id` pada body tidak pernah dipercaya.
- **Format Error Standar**:
```json
{
  "error": {
    "code": "RISK_REJECTED",
    "message": "Manual lot size violates broker volume step",
    "details": { "lot": 0.015, "volume_step": 0.01 },
    "request_id": "req_01J..."
  }
}
```

---

## 2. Daftar Endpoint REST (`/api/v1`)

### Autentikasi, User & Perangkat
| Method | Endpoint | Deskripsi |
|---|---|---|
| `POST` | `/auth/register` | Registrasi akun pengguna baru (Argon2id hash). |
| `POST` | `/auth/login` | Login dan penerbitan access token + refresh token (terikat device). |
| `POST` | `/auth/refresh` | Rotasi refresh token; mendeteksi token reuse dan mencabut family. |
| `POST` | `/auth/logout` | Mencabut sesi aktif / refresh token saat ini. |
| `GET` | `/users/me` | Profil pengguna aktif, timezone, dan preferensi. |
| `PATCH` | `/users/me` | Pembaruan nama/timezone pengguna. |
| `GET` | `/devices` | Daftar perangkat/sesi aktif milik pengguna. |
| `POST` | `/devices` | Registrasi metadata perangkat Android & push token. |
| `DELETE` | `/devices/{id}` | Cabut perangkat dan sesi terkait. |

### Dashboard, Akun Broker & MT5
| Method | Endpoint | Deskripsi |
|---|---|---|
| `GET` | `/dashboard` | Agregasi real-time: mode aktif, status auto trading, VPS/EA/MT5, balance/equity/free margin, spread, active cycle & lock, posisi/pending aktif, AI config/usage, risk status, heartbeat terakhir, dan alert. |
| `GET` | `/accounts` | Daftar broker account milik pengguna. |
| `POST` | `/accounts` | Tambah broker account (default `DEMO`, `auto_trading_enabled=false`, `live_trading_enabled=false`). |
| `PATCH` | `/accounts/{id}` | Ubah metadata akun atau konfirmasi eksplisit aktivasi Live mode. |
| `GET` | `/mt5/status` | Status koneksi MT5, heartbeat terakhir, reconciliation status, dan spesifikasi simbol broker. |
| `POST` | `/mt5/connect` | Generate/rotate kredensial koneksi EA (`ea_client_id` & secret sekali tampil) untuk akun broker. |
| `POST` | `/mt5/disconnect` | Nonaktifkan koneksi EA & cabut kredensial aktif (tanpa menghapus SL/TP broker). |
| `POST` | `/mt5/reconcile` | Memicu rekonsiliasi manual status order/posisi MT5 vs DB. |

### MT5 EA Bridge Endpoints (HMAC Authenticated)
| Method | Endpoint | Deskripsi |
|---|---|---|
| `POST` | `/mt5/ea/heartbeat` | Heartbeat periodik VPS/EA + snapshot akun + spread + status koneksi terminal. |
| `POST` | `/mt5/ea/symbol-specs` | Sinkronisasi spesifikasi simbol aktual dari broker (`digits`, `point`, `tick_size`, `tick_value`, `contract_size`, `volume_min`, `volume_max`, `volume_step`, `stops_level`, `freeze_level`). |
| `POST` | `/mt5/ea/market-data` | Kirim batch candle closed OHLCV multi-timeframe dari MT5. |
| `GET` | `/mt5/ea/commands` | Ambil pending trade command yang disetujui untuk akun ini (`BUY_LIMIT` / `SELL_LIMIT` / `CANCEL_PENDING` / `CLOSE_POSITION`). |
| `POST` | `/mt5/ea/commands/{command_id}/ack` | Konfirmasi penerimaan/eksekusi/penolakan broker (`retcode`, ticket, pesan). |
| `POST` | `/mt5/ea/events` | Kirim event idempoten (`ORDER_PLACED`, `ORDER_FILLED`, `ORDER_PARTIAL`, `ORDER_CANCELLED`, `ORDER_EXPIRED`, `POSITION_CLOSED`, `SL_HIT`, `TP_HIT`, `BROKER_ERROR`). |
| `POST` | `/mt5/ea/reconcile-snapshot` | Kirim seluruh daftar pending order & open position aktual di MT5 untuk rekonsiliasi state machine & lock. |

### AI Center (BYOK, Catalog, Optimizer)
| Method | Endpoint | Deskripsi |
|---|---|---|
| `GET` | `/ai/providers` | Daftar provider yang didukung (OpenAI, Gemini, Anthropic, DeepSeek, OpenRouter, Custom). |
| `GET` | `/ai/credentials` | Daftar kredensial tersimpan (HANYA masked key, tidak pernah plaintext). |
| `POST` | `/ai/credentials` | Simpan/update BYOK API key terenkripsi. |
| `DELETE` | `/ai/credentials/{id}` | Hapus kredensial BYOK. |
| `POST` | `/ai/test-connection` | Uji koneksi & validitas API key ke provider tertentu (mengembalikan status, latency, error ter-redaksi). |
| `GET` | `/ai/models` | Daftar model dari katalog cache (model ID, source, context window, pricing, structured output, last synced). |
| `POST` | `/ai/models/refresh` | Refresh manual katalog model dari provider API (atau fallback terdokumentasi berlabel). |
| `GET` | `/ai/active-config` | Konfigurasi provider/model aktif & batas Token Optimizer / budget. |
| `PUT` | `/ai/active-config` | Atur satu provider & model aktif + batas token/request/budget bulanan + hard stop. |
| `GET` | `/ai/usage` | Statistik pemakaian token, request, cache hit/savings, latency, error. |
| `GET` | `/ai/cost` | Ringkasan estimasi biaya harian/bulanan, sisa budget, dan status hard stop. |

### Strategi, Mode & Backtesting
| Method | Endpoint | Deskripsi |
|---|---|---|
| `GET` | `/strategies` | Daftar strategi & versi terbaru. |
| `POST` | `/strategies` | Buat strategi baru dengan modul SMC/ICT/CISD/FVG & bobot. |
| `GET` | `/strategies/{id}` | Detail strategi, versi, dan profil 3 mode independen. |
| `PUT` | `/strategies/{id}` | Perbarui konfigurasi strategi (membuat `strategy_version` baru untuk reproduktibilitas). |
| `POST` | `/strategies/{id}/backtest` | Jalankan backtest non-repainting untuk mode tertentu (spread, commission, swap, slippage, pending fill & expiry). |
| `GET` | `/trading/mode` | Ambil mode aktif, mode berikutnya (`pending_next_mode`), dan parameter independen Scalping / Intraday / Swing. |
| `PUT` | `/trading/mode` | Ubah mode atau parameter mode. Jika cycle aktif, perubahan berlaku hanya pada cycle berikutnya (`pending_next_mode`). |

### Kontrol Trading, Risk, Lot & Trade Cycles
| Method | Endpoint | Deskripsi |
|---|---|---|
| `GET` | `/trading/status` | Status auto trading, environment (`DEMO`/`LIVE`), active cycle lock, dan kelayakan mulai. |
| `POST` | `/trading/start` | Aktifkan auto trading (memerlukan risk settings, lot settings, dan koneksi MT5 valid). |
| `POST` | `/trading/stop` | Nonaktifkan entry baru (tidak menghapus SL/TP posisi berjalan). |
| `POST` | `/trading/emergency-stop` | Hentikan seluruh entry baru; pembatalan pending order & penutupan posisi terbuka memerlukan flag konfirmasi eksplisit. |
| `GET` | `/signals` | Daftar setup terdeteksi beserta alasan diterima/ditolak & hasil analisis AI. |
| `GET` | `/orders` | Daftar pending limit order dan statusnya. |
| `GET` | `/positions` | Daftar posisi aktif/historis berbasis data MT5. |
| `GET` | `/history` | Riwayat deal dan performa trading per akun/mode. |
| `GET` | `/risk/settings` | Konfigurasi Risk Engine akun aktif. |
| `PUT` | `/risk/settings` | Simpan & konfirmasi parameter Risk Engine. |
| `GET` | `/lot/settings` | Konfigurasi Manual Lot / Auto Lot + simulasi preview risiko. |
| `PUT` | `/lot/settings` | Simpan mode lot & nilai manual lot / persentase risiko auto lot. |
| `GET` | `/trade-cycles` | Riwayat & status detail siklus trading serta log rekonsiliasi. |
| `POST` | `/trade-cycles/{id}/resolve-error-lock` | Buka `ERROR_LOCKED` hanya setelah rekonsiliasi MT5 mengonfirmasi 0 pending order & 0 open position. |

### Sistem & Audit
| Method | Endpoint | Deskripsi |
|---|---|---|
| `GET` | `/system/health` | Status kesehatan Backend, PostgreSQL, Redis, dan Worker. |
| `GET` | `/audit-logs` | Log audit terstruktur dengan filter tipe event, waktu, dan severity. |
| `GET` | `/notifications` | Daftar notifikasi & status baca. |
| `POST` | `/notifications/{id}/read` | Tandai notifikasi sebagai sudah dibaca. |

---

## 3. Kontrak WebSocket (`/api/v1/ws`)

Autentikasi via query/header JWT (`Authorization: Bearer <token>` atau initial auth handshake). Semua pesan memakai amplop seragam:

```json
{
  "event": "trade_cycle_update",
  "timestamp_utc": "2026-12-26T10:00:00Z",
  "account_id": "uuid",
  "payload": {}
}
```

Event minimum yang disiarkan:
1. `account_update`
2. `market_update`
3. `ea_heartbeat`
4. `mt5_connection`
5. `ai_status`
6. `ai_usage`
7. `setup_detected`
8. `setup_rejected`
9. `trade_cycle_update`
10. `pending_order_update`
11. `position_update`
12. `deal_update`
13. `risk_alert`
14. `notification`
15. `system_health`
