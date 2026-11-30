#!/bin/sh
set -eu

PORT_VALUE="${PORT:-8000}"

if [ "${RUN_MIGRATIONS_ON_STARTUP:-false}" = "true" ]; then
  python -m app.db.migrate
fi

exec uvicorn app.main:app \
  --host 0.0.0.0 \
  --port "${PORT_VALUE}" \
  --proxy-headers \
  --forwarded-allow-ips "${FORWARDED_ALLOW_IPS:-127.0.0.1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16}" \
  --timeout-graceful-shutdown 30
