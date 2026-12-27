#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

HOST="${HOST:-127.0.0.1}"
PORT="${PORT:-8000}"

if [[ ! -d "web/dist" ]]; then
  echo "Building React frontend..."
  npm --prefix web install --no-audit --no-fund
  npm --prefix web run build
fi

echo "Starting Cognivelle Command Center on http://${HOST}:${PORT}"
exec env PYTHONPATH="$ROOT_DIR" uv run --project backend uvicorn backend.src.app:app --host "$HOST" --port "$PORT"
