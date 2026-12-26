#!/usr/bin/env sh
set -eu

# Run idempotent Alembic migrations before starting FastAPI
alembic upgrade head

PORT_NUM="${PORT:-8000}"
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT_NUM}" --proxy-headers --forwarded-allow-ips="*"
