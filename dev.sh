#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

trap 'kill 0 2>/dev/null || true' EXIT

echo "Starting FastAPI backend on http://127.0.0.1:8000"
PYTHONPATH="$ROOT_DIR" uv run --project backend uvicorn backend.src.app:app --host 127.0.0.1 --port 8000 --reload &

echo "Starting Vite dev server on http://127.0.0.1:5173"
npm --prefix web run dev -- --host 127.0.0.1 --port 5173 &

wait
