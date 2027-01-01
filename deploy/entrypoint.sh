#!/usr/bin/env bash
set -euo pipefail

DB_PATH="${DATABASE_PATH:-/data/lotus.db}"
mkdir -p "$(dirname "$DB_PATH")"

if [ -s "${DB_PATH}.incoming" ]; then
  rm -f "${DB_PATH}-wal" "${DB_PATH}-shm"
  mv -f "${DB_PATH}.incoming" "$DB_PATH"
fi

exec uvicorn app.main:app --app-dir /app/backend --host 0.0.0.0 --port "${PORT:-8000}"
