#!/usr/bin/env bash
set -euo pipefail

# DBS TRADE PostgreSQL restore & verification script (supports AES-256 .sql.gz.gpg & .sql.gz)
if [ $# -lt 1 ]; then
  echo "Usage: $0 <backup_file.sql.gz.gpg|backup_file.sql.gz>"
  exit 1
fi

BACKUP_FILE="$1"
BACKUP_PASSPHRASE_FILE="${BACKUP_PASSPHRASE_FILE:-}"
if [ -f "${BACKUP_FILE}.sha256" ]; then
  sha256sum -c "${BACKUP_FILE}.sha256"
fi

: "${PGHOST:=localhost}"
: "${PGPORT:=5432}"
: "${PGUSER:=dbs_trade}"
: "${PGDATABASE:=dbs_trade_restore_test}"

if [[ "${BACKUP_FILE}" == *.gpg ]]; then
  if [[ -z "${BACKUP_PASSPHRASE_FILE}" || ! -r "${BACKUP_PASSPHRASE_FILE}" ]]; then
    echo "ERROR: BACKUP_PASSPHRASE_FILE must be set to a readable passphrase file to decrypt .gpg backup." >&2
    exit 1
  fi
  gpg --batch --yes --pinentry-mode loopback --decrypt --passphrase-file "${BACKUP_PASSPHRASE_FILE}" "${BACKUP_FILE}" \
    | gunzip -c \
    | psql -v ON_ERROR_STOP=1 -h "${PGHOST}" -p "${PGPORT}" -U "${PGUSER}" -d "${PGDATABASE}"
else
  gunzip -c "${BACKUP_FILE}" | psql -v ON_ERROR_STOP=1 -h "${PGHOST}" -p "${PGPORT}" -U "${PGUSER}" -d "${PGDATABASE}"
fi
echo "Restore completed successfully into ${PGDATABASE}"
