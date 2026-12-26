# DBS TRADE V2.0 — Security Audit

## 1. Kontrol Keamanan yang Sudah Ada & Dipertahankan
- **Password Hashing**: Argon2id (`argon2-cffi`).
- **JWT + Refresh Token Rotation + Reuse Family Revocation**: Ditegakkan di `app/auth/service.py`.
- **BYOK Secret Encryption at Rest**: Fernet AES + HMAC dengan master key terpisah dari DB; output API selalu masked (`mask_secret`).
- **EA Authentication**: HMAC-SHA256 + ±30s timestamp drift check + anti-replay nonce.
- **Redacting Structured Logger**: Otomatis menyensor token, password, dan pola API key.
- **Execution Safety**: Market order dinonaktifkan permanen; Single Active Trade Cycle Lock persisten; Risk Engine terpisah dari AI.

## 2. Penguatan Keamanan Khusus Web App V2.0
1. **Zero API Key Storage di Browser**: BYOK AI API Key hanya dikirim sekali via HTTPS `POST /api/v1/ai/credentials` dan **TIDAK PERNAH** disimpan di `localStorage`, `sessionStorage`, atau state persisten browser.
2. **Safe Session Handling**: Access token & refresh token disimpan terisolasi pada `sessionStorage` (bukan `localStorage` permanen lintas sesi browser kecuali pengguna memilihnya, dan dibersihkan total saat Logout / reuse error), dengan auto-refresh 401 tunggal anti-race-condition.
3. **Strict Confirmation Gates**: Emergency Stop (cancel pending / close posisi) dan perubahan parameter Risk Engine / aktivasi Live Mode memerlukan modal konfirmasi eksplisit serta membedakan status `requested`, `pending`, `confirmed`, dan `failed` berdasarkan respons aktual backend.
4. **No XSS / No `dangerouslySetInnerHTML`**: Seluruh tampilan React merender teks ter-escape aman; ekspor CSV menyaring formula injection (`=`, `+`, `-`, `@`).
5. **CORS Ketat**: `DBS_ALLOWED_ORIGINS` dikonfigurasi eksplisit (tidak menggunakan wildcard `*` bersama `allow_credentials=True`).
