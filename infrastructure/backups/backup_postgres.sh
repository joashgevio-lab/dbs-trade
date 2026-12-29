#!/usr/bin/env bash
set -euo pipefail

# DBS TRADE PostgreSQL encrypted backup script (DBS-SEC-017: AES-256 encrypted at rest)
BACKUP_DIR="${BACKUP_DIR:-/var/backups/dbs-trade}"
BACKUP_PASSPHRASE_FILE="${BACKUP_PASSPHRASE_FILE:-}"
TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT_FILE="${BACKUP_DIR}/dbs_trade_${TIMESTAMP}.sql.gz.gpg"

if [[ -z "${BACKUP_PASSPHRASE_FILE}" || ! -r "${BACKUP_PASSPHRASE_FILE}" ]]; then
  echo "ERROR: BACKUP_PASSPHRASE_FILE must be set to a readable secret passphrase file." >&2
  exit 1
fi

umask 077
mkdir -p "${BACKUP_DIR}"
: "${PGHOST:=localhost}"
: "${PGPORT:=5432}"
: "${PGUSER:=dbs_trade}"
: "${PGDATABASE:=dbs_trade}"

pg_dump -h "${PGHOST}" -p "${PGPORT}" -U "${PGUSER}" -d "${PGDATABASE}" --format=plain --no-owner \
  | gzip -9 \
  | gpg --batch --yes --pinentry-mode loopback --symmetric --cipher-algo AES256 --passphrase-file "${BACKUP_PASSPHRASE_FILE}" \
  > "${OUT_FILE}"

sha256sum "${OUT_FILE}" > "${OUT_FILE}.sha256"
echo "Encrypted backup written: ${OUT_FILE}"
