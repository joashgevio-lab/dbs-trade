#!/usr/bin/env bash
set -euo pipefail

# DBS TRADE PostgreSQL restore & verification script
if [ $# -lt 1 ]; then
  echo "Usage: $0 <backup_file.sql.gz>"
  exit 1
fi

BACKUP_FILE="$1"
if [ -f "${BACKUP_FILE}.sha256" ]; then
  sha256sum -c "${BACKUP_FILE}.sha256"
fi

: "${PGHOST:=localhost}"
: "${PGPORT:=5432}"
: "${PGUSER:=dbs_trade}"
: "${PGDATABASE:=dbs_trade_restore_test}"

gunzip -c "${BACKUP_FILE}" | psql -v ON_ERROR_STOP=1 -h "${PGHOST}" -p "${PGPORT}" -U "${PGUSER}" -d "${PGDATABASE}"
echo "Restore completed successfully into ${PGDATABASE}"
