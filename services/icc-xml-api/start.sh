#!/bin/bash
# Startup script: run Alembic migrations then launch uvicorn.
set -e

echo "[start] Running alembic upgrade head ..."
alembic upgrade head
echo "[start] Migrations complete."

exec uvicorn app.main:app --host 0.0.0.0 --port 8000
