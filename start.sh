#!/usr/bin/env bash
set -euo pipefail
# Create tables (idempotent). A failing external database should not stop the reader and search from serving.
python -m flask --app app init-db || echo "WARNING: database init failed; accounts will not work until DATABASE_URL is fixed" >&2
exec gunicorn --bind 0.0.0.0:${PORT:-10000} --workers ${WEB_CONCURRENCY:-2} --timeout 90 app:app
