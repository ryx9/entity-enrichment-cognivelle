#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

HOST="${HOST:-127.0.0.1}"
PREFERRED_PORT="${PORT:-8080}"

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

PORT="$(pick_free_port "$HOST" "$PREFERRED_PORT")"
if [[ "$PORT" != "$PREFERRED_PORT" ]]; then
  echo "Port ${PREFERRED_PORT} is in use — automatically selected free port ${PORT}."
fi

if [[ ! -d "web/dist" ]]; then
  echo "Building React frontend..."
  npm --prefix web install --no-audit --no-fund
  npm --prefix web run build
fi

echo "Starting Cognivelle Command Center on http://${HOST}:${PORT}"
exec env PYTHONPATH="$ROOT_DIR" uv run --project backend uvicorn backend.src.app:app --host "$HOST" --port "$PORT"
