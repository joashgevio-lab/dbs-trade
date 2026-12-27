#!/usr/bin/env bash
set -euo pipefail

# DBS TRADE PostgreSQL AES-256 encrypted backup script (DBS-SEC-017)
BACKUP_DIR="${BACKUP_DIR:-/var/backups/dbs-trade}"
TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT_FILE="${BACKUP_DIR}/dbs_trade_${TIMESTAMP}.sql.gz.gpg"

: "${DBS_BACKUP_KEY_FILE:?Set DBS_BACKUP_KEY_FILE to a root-only passphrase file (chmod 600)}"
if [ ! -r "${DBS_BACKUP_KEY_FILE}" ]; then
  echo "ERROR: DBS_BACKUP_KEY_FILE is not readable: ${DBS_BACKUP_KEY_FILE}" >&2
  exit 1
fi

mkdir -p "${BACKUP_DIR}"
umask 077
: "${PGHOST:=localhost}"
: "${PGPORT:=5432}"
: "${PGUSER:=dbs_trade}"
: "${PGDATABASE:=dbs_trade}"

pg_dump -h "${PGHOST}" -p "${PGPORT}" -U "${PGUSER}" -d "${PGDATABASE}" --format=plain --no-owner \
  | gzip -9 \
  | gpg --batch --yes --symmetric --cipher-algo AES256 --passphrase-file "${DBS_BACKUP_KEY_FILE}" \
  > "${OUT_FILE}"

sha256sum "${OUT_FILE}" > "${OUT_FILE}.sha256"
echo "Encrypted backup written: ${OUT_FILE}"
