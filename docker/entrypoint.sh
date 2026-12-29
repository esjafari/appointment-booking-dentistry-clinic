#!/bin/sh
set -e

echo "Waiting for database..."
until python - <<'PY'
import os

import psycopg

conn = psycopg.connect(
    host=os.environ.get("POSTGRES_HOST", "db"),
    port=os.environ.get("POSTGRES_PORT", "5432"),
    dbname=os.environ.get("POSTGRES_DB", "dentistry"),
    user=os.environ.get("POSTGRES_USER", "dentistry"),
    password=os.environ.get("POSTGRES_PASSWORD", ""),
)
conn.close()
PY
do
  sleep 2
done

if [ "${RUN_MIGRATIONS:-true}" = "true" ]; then
  python manage.py migrate --noinput
fi

exec "$@"
