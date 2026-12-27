#!/usr/bin/env sh
set -eu

# Run idempotent Alembic migrations before starting FastAPI
alembic upgrade head

PORT_NUM="${PORT:-8000}"
FORWARDED_IPS="${DBS_FORWARDED_ALLOW_IPS:-127.0.0.1}"
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT_NUM}" --proxy-headers --forwarded-allow-ips="${FORWARDED_IPS}"
