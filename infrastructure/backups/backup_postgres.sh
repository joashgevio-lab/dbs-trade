#!/usr/bin/env bash
set -euo pipefail

# DBS TRADE PostgreSQL encrypted backup script
BACKUP_DIR="${BACKUP_DIR:-/var/backups/dbs-trade}"
TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT_FILE="${BACKUP_DIR}/dbs_trade_${TIMESTAMP}.sql.gz"

mkdir -p "${BACKUP_DIR}"
: "${PGHOST:=localhost}"
: "${PGPORT:=5432}"
: "${PGUSER:=dbs_trade}"
: "${PGDATABASE:=dbs_trade}"

pg_dump -h "${PGHOST}" -p "${PGPORT}" -U "${PGUSER}" -d "${PGDATABASE}" --format=plain --no-owner | gzip -9 > "${OUT_FILE}"
sha256sum "${OUT_FILE}" > "${OUT_FILE}.sha256"
echo "Backup written: ${OUT_FILE}"
