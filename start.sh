#!/bin/bash
set -euo pipefail
python init_db.py
if [ "${DEMO_MODE:-false}" = "true" ]; then
  python demo_seed.py
fi
python worker.py &
worker_pid=$!
python -m uvicorn main:app --host 0.0.0.0 --port "${PORT:-8000}" &
api_pid=$!
trap 'kill "$worker_pid" "$api_pid" 2>/dev/null || true' EXIT INT TERM
wait -n "$worker_pid" "$api_pid"
