#!/usr/bin/env bash
set -euo pipefail

mkdir -p "${DATA_DIR:-/data}/logs" "${DATA_DIR:-/data}/secrets" "${DATA_DIR:-/data}/sync"

exec gunicorn \
    --bind 0.0.0.0:5000 \
    --workers 1 \
    --threads 8 \
    --timeout 120 \
    --access-logfile - \
    --error-logfile - \
    "app.app:create_app()"
