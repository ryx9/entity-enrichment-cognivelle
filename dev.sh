#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

HOST="${HOST:-127.0.0.1}"
PREFERRED_API_PORT="${PORT:-8080}"
PREFERRED_WEB_PORT="${WEB_PORT:-5173}"

pick_free_port() {
  local host="$1"
  local start_port="$2"
  python3 - "$host" "$start_port" <<'PY'
import socket, sys
host = sys.argv[1]
port = int(sys.argv[2])
for candidate in range(port, port + 200):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind((host, candidate))
        except OSError:
            continue
        print(candidate)
        raise SystemExit(0)
raise SystemExit("No free port found")
PY
}

API_PORT="$(pick_free_port "$HOST" "$PREFERRED_API_PORT")"
WEB_PORT="$(pick_free_port "$HOST" "$PREFERRED_WEB_PORT")"
[[ "$API_PORT" != "$PREFERRED_API_PORT" ]] && echo "API port ${PREFERRED_API_PORT} busy — using ${API_PORT}."
[[ "$WEB_PORT" != "$PREFERRED_WEB_PORT" ]] && echo "Web port ${PREFERRED_WEB_PORT} busy — using ${WEB_PORT}."

trap 'kill 0 2>/dev/null || true' EXIT

echo "Starting FastAPI backend on http://${HOST}:${API_PORT}"
PYTHONPATH="$ROOT_DIR" uv run --project backend uvicorn backend.src.app:app --host "$HOST" --port "$API_PORT" --reload &

echo "Starting Vite dev server on http://${HOST}:${WEB_PORT} (proxying /api -> http://${HOST}:${API_PORT})"
VITE_API_TARGET="http://${HOST}:${API_PORT}" npm --prefix web run dev -- --host "$HOST" --port "$WEB_PORT" &

wait
