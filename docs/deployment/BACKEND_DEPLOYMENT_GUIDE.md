# DBS TRADE — Backend Production Deployment Guide

## 1. Persiapan Environment & Secrets
1. Buat file `backend/.env` dari `backend/.env.example` (JANGAN PERNAH commit `.env` ke Git).
2. Generate secret kriptografi kuat:
   ```bash
   python3 -c "import secrets; print('JWT:', secrets.token_urlsafe(48))"
   python3 -c "from cryptography.fernet import Fernet; print('FERNET:', Fernet.generate_key().decode())"
   ```
3. Set `DBS_ENV=production`, `DBS_DEBUG=false`, dan `DBS_ALLOWED_ORIGINS` ke domain resmi Anda saja (tanpa wildcard `*`).
4. Simpan `DBS_SECRET_ENCRYPTION_KEY` di secret manager / vault terpisah dari PostgreSQL.

## 2. Deploy dengan Docker Compose
```bash
cd DBS-TRADE/infrastructure/docker
export POSTGRES_PASSWORD="STRONG_DB_PASSWORD"
docker compose up -d --build
# Jalankan migrasi Alembic
docker compose exec backend alembic upgrade head
```

## 3. Reverse Proxy HTTPS/TLS (Wajib)
- Terminate TLS 1.2/1.3 melalui Nginx atau Caddy di depan `127.0.0.1:8000`.
- Aktifkan WebSocket upgrade headers (`Upgrade`, `Connection`) untuk `/api/v1/ws`.
- Aktifkan HSTS (`Strict-Transport-Security: max-age=63072000; includeSubDomains`).

## 4. Backup & Uji Restore PostgreSQL
Skrip tersedia di `infrastructure/backups/`:
- Backup harian terkompresi + checksum SHA-256: `infrastructure/backups/backup_postgres.sh`
- Verifikasi uji restore ke database terpisah: `infrastructure/backups/restore_postgres.sh <file.sql.gz>`
Lakukan uji restore minimal sebulan sekali untuk memastikan backup dapat dipulihkan.

## 5. Monitoring & Alerting
- Pantau `GET /api/v1/system/health` setiap 30 detik.
- Worker `app.monitoring.worker` memantau heartbeat EA setiap 15 detik dan mengubah status ke `OFFLINE` + mengirim notifikasi bila heartbeat stale (fail-closed — tidak pernah melepas `TRADE_CYCLE_LOCK` akibat timeout).
