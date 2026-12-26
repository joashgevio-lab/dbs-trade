# DBS TRADE — Security Architecture & Controls

Versi: 1.0

## 1. Threat Model Ringkas

| Aset Kritis | Ancaman Utama | Mitigasi Wajib |
|---|---|---|
| Akun Trading MT5 (Demo/Live) | Order ganda, market order liar, manipulasi lot oleh AI, hijack endpoint EA | Single Active Trade Cycle Lock di PostgreSQL, larangan permanen market order di Backend & EA, Risk Engine terpisah dari AI, HMAC-SHA256 + timestamp + nonce anti-replay antara Backend & EA. |
| BYOK AI API Keys | Kebocoran kunci di DB, log, APK, atau EA | Enkripsi at-rest (AES-256-GCM / Fernet dengan master key terpisah dari DB), API key tidak pernah dikirim ke APK/EA, tidak pernah ditampilkan penuh setelah disimpan, redaksi otomatis di seluruh logger. |
| Sesi Pengguna Android | Pencurian JWT / refresh token replay | Access token berumur pendek (15 menit), refresh token disimpan di Android Keystore (`EncryptedSharedPreferences`), refresh-token rotation + reuse detection (cabut seluruh token family). |
| Integritas Status Order | Split-brain saat VPS/Backend restart atau koneksi putus | Fail-closed (`ERROR_LOCKED`) saat status broker tak pasti; rekonsiliasi broker MT5 wajib sebelum melepas lock. |
| Infrastruktur VPS | Akses tak sah ke VPS/MT5 | Firewall whitelist hanya port HTTPS keluar ke Backend dan RDP via VPN/IP terbatas; tidak menyimpan AI API key atau password broker hardcoded di EA. |

---

## 2. Autentikasi & Otorisasi

1. **Password Hashing**: `Argon2id` (via `argon2-cffi`) dengan fallback verifikasi aman bila diperlukan. Tidak ada MD5/SHA1/plaintext.
2. **JWT Access Token**: Berumur pendek (default 15 menit), berisi `sub` (user_id), `role`, `sid` (session_id), `jti`, `iat`, `exp`, `type="access"`.
3. **Refresh Token Rotation**: Disimpan sebagai SHA-256 hash di tabel `sessions` bersama `token_family_id`. Setiap pemakaian `/auth/refresh` menerbitkan token baru dan mencabut token lama. Jika token lama dipakai ulang (*replay*), seluruh sesi dalam `token_family_id` langsung dicabut dan dicatat di `audit_logs` sebagai event `CRITICAL`.
4. **Ownership Check**: Setiap query terhadap akun broker, strategi, kredensial AI, siklus trading, order, dan posisi wajib memfilter `user_id == current_user.id`.

---

## 3. Manajemen Secret & Redaksi Log

- **Enkripsi BYOK & EA Secret**: Menggunakan `cryptography.fernet.Fernet` (AES-128-CBC + HMAC-SHA256) atau AES-256-GCM dengan kunci dari environment variable `DBS_SECRET_ENCRYPTION_KEY` (tidak pernah disimpan di tabel database atau Git).
- **Zero Plaintext Exposure**:
  - Endpoint `GET /ai/credentials` hanya mengembalikan `key_masked_display` (contoh: `sk-...a1b2`).
  - Secret koneksi EA hanya ditampilkan sekali saat pembuatan/rotasi (`POST /mt5/connect`).
- **Log Redaction Filter**: Seluruh structured logger backend memiliki filter otomatis yang me-redact field `authorization`, `api_key`, `password`, `refresh_token`, `access_token`, `secret`, `x-dbs-signature`, dan pola kunci (`sk-...`, `AIza...`, `sk-ant-...`).
- **No Secrets in APK / EA / Git**:
  - Android APK hanya menyimpan URL server konfigurasi dan menggunakan Android Keystore untuk token sesi runtime.
  - EA `DBS_TRADE.mq5` menerima `InpClientId` dan `InpClientSecret` melalui parameter input terminal (tidak hardcoded di source code) dan **tidak pernah** menyimpan AI API key.

---

## 4. Keamanan Komunikasi Backend ↔ MT5 EA

Setiap request dari `DBS_TRADE.mq5` wajib menyertakan:
- `X-DBS-Client-Id`: ID unik koneksi EA.
- `X-DBS-Timestamp`: Epoch UTC detik (ditolak jika drift > 30 detik).
- `X-DBS-Nonce`: Random unique token per request (disimpan di Redis/cache selama 120 detik untuk menolak *replay*).
- `X-DBS-Signature`: `HMAC-SHA256(ea_secret, METHOD + "\n" + PATH + "\n" + TIMESTAMP + "\n" + NONCE + "\n" + SHA256_HEX(BODY))`.

Validasi dilakukan menggunakan `hmac.compare_digest` (constant-time).

---

## 5. HTTP Security, Rate Limiting & Operasional

- **HTTPS/TLS**: Wajib di produksi (Nginx/Caddy TLS 1.2+ dengan HSTS).
- **CORS Ketat**: Daftar origin eksplisit dari konfigurasi (`DBS_ALLOWED_ORIGINS`), tidak menggunakan wildcard `*` bersama credentials.
- **Secure Headers**: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store` untuk endpoint sensitif.
- **Rate Limiting**: Berbasis Redis (dengan fallback in-memory untuk mode test lokal) pada endpoint login, register, test-connection AI, dan EA polling.
- **Backup & Restore**: Skrip backup PostgreSQL terenkripsi dan prosedur uji restore terdokumentasi di `infrastructure/backups/`.
