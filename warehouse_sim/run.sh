#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(dirname "$SCRIPT_DIR")"
VENV_DIR="$SCRIPT_DIR/.venv"
PYTHON_BIN="$VENV_DIR/bin/python"
UVICORN_BIN="$VENV_DIR/bin/uvicorn"
PYTEST_BIN="$VENV_DIR/bin/pytest"
FRONTEND_DIR="$SCRIPT_DIR/frontend"

BACKEND_HOST="${BACKEND_HOST:-127.0.0.1}"
BACKEND_PORT="${BACKEND_PORT:-8000}"
FRONTEND_HOST="${FRONTEND_HOST:-127.0.0.1}"
FRONTEND_PORT="${FRONTEND_PORT:-3000}"

usage() {
  cat <<EOF
Usage: $(basename "$0") [COMMAND] [ARGS...]

Runner script for warehouse_sim (Detailed Warehouse Digital Twin & Discrete Event Simulator).

Commands:
  (none) | ui | web | dev    Start both FastAPI backend and React Vite frontend
                             together (stops both cleanly on Ctrl+C).
  backend [UVICORN_ARGS...]  Start only the FastAPI backend server.
  frontend [VITE_ARGS...]    Start only the React Vite dev server.
  cli [MAIN_ARGS...]         Run headless warehouse_sim/main.py simulation CLI.
  demo [MAIN_ARGS...]        Run warehouse_sim/main.py --demo-multi-state.
  test [all|backend|frontend] [ARGS...]
                             Run automated tests (default: all).
  help | -h | --help         Show this help message.

Environment variables (for ui/backend/frontend):
  BACKEND_HOST   (default: 127.0.0.1)
  BACKEND_PORT   (default: 8000)
  FRONTEND_HOST  (default: 127.0.0.1)
  FRONTEND_PORT  (default: 3000)

Examples:
  ./warehouse_sim/run.sh
  ./warehouse_sim/run.sh cli --duration 3600 --speed 1000
  ./warehouse_sim/run.sh demo --db sqlite:///:memory:
  ./warehouse_sim/run.sh backend --reload
  ./warehouse_sim/run.sh test frontend
EOF
}

ensure_python_venv() {
  if [[ ! -x "$PYTHON_BIN" ]]; then
    echo "Error: warehouse_sim virtual environment not found at $VENV_DIR" >&2
    echo "Set it up with:" >&2
    echo "  python3 -m venv $VENV_DIR" >&2
    echo "  $VENV_DIR/bin/pip install -r $SCRIPT_DIR/requirements.txt" >&2
    exit 1
  fi
}

ensure_uvicorn() {
  ensure_python_venv
  if [[ ! -x "$UVICORN_BIN" ]]; then
    echo "Error: uvicorn not found at $UVICORN_BIN" >&2
    echo "Install backend dependencies with: $VENV_DIR/bin/pip install -r $SCRIPT_DIR/requirements.txt" >&2
    exit 1
  fi
}

ensure_frontend() {
  if ! command -v npm >/dev/null 2>&1; then
    echo "Error: npm is required to run the warehouse_sim frontend." >&2
    exit 1
  fi
  if [[ ! -d "$FRONTEND_DIR/node_modules" ]]; then
    echo "Error: frontend dependencies missing at $FRONTEND_DIR/node_modules" >&2
    echo "Install them with: npm --prefix $FRONTEND_DIR install" >&2
    exit 1
  fi
}

wait_for_backend() {
  local url="http://$BACKEND_HOST:$BACKEND_PORT/api/health"
  local backend_pid="$1"
  local attempts=30

  for ((i = 1; i <= attempts; i++)); do
    if ! kill -0 "$backend_pid" >/dev/null 2>&1; then
      echo "Error: FastAPI backend exited unexpectedly during startup." >&2
      return 1
    fi
    if "$PYTHON_BIN" -c "import urllib.request; urllib.request.urlopen('$url', timeout=1).read()" >/dev/null 2>&1; then
      return 0
    fi
    sleep 0.5
  done
  echo "Warning: Backend health check timed out at $url; continuing..." >&2
  return 0
}

run_full_stack() {
  ensure_uvicorn
  ensure_frontend

  local backend_pid=""
  local frontend_pid=""

  cleanup() {
    local exit_code=$?
    trap - EXIT INT TERM
    if [[ -n "$frontend_pid" ]] && kill -0 "$frontend_pid" >/dev/null 2>&1; then
      kill "$frontend_pid" >/dev/null 2>&1 || true
      wait "$frontend_pid" 2>/dev/null || true
    fi
    if [[ -n "$backend_pid" ]] && kill -0 "$backend_pid" >/dev/null 2>&1; then
      kill "$backend_pid" >/dev/null 2>&1 || true
      wait "$backend_pid" 2>/dev/null || true
    fi
    exit "$exit_code"
  }
  trap cleanup EXIT INT TERM

  echo "Starting warehouse_sim FastAPI backend on http://$BACKEND_HOST:$BACKEND_PORT ..."
  "$UVICORN_BIN" warehouse_sim.backend.main:app \
    --host "$BACKEND_HOST" \
    --port "$BACKEND_PORT" &
  backend_pid=$!

  wait_for_backend "$backend_pid"

  echo "Starting warehouse_sim React frontend on http://$FRONTEND_HOST:$FRONTEND_PORT ..."
  npm --prefix "$FRONTEND_DIR" run dev -- \
    --host "$FRONTEND_HOST" \
    --port "$FRONTEND_PORT" &
  frontend_pid=$!

  echo ""
  echo "Digital Twin ready:"
  echo "  Frontend UI : http://$FRONTEND_HOST:$FRONTEND_PORT"
  echo "  Backend API : http://$BACKEND_HOST:$BACKEND_PORT/docs"
  echo "Press Ctrl+C to stop both services."
  echo ""

  wait -n "$backend_pid" "$frontend_pid"
}

cd "$REPO_ROOT"

CMD="${1:-ui}"
if [[ $# -gt 0 ]]; then
  shift
fi

case "$CMD" in
  -h|--help|help)
    usage
    exit 0
    ;;
  ui|web|dev)
    run_full_stack
    ;;
  backend)
    ensure_uvicorn
    exec "$UVICORN_BIN" warehouse_sim.backend.main:app \
      --host "$BACKEND_HOST" \
      --port "$BACKEND_PORT" \
      "$@"
    ;;
  frontend)
    ensure_frontend
    exec npm --prefix "$FRONTEND_DIR" run dev -- \
      --host "$FRONTEND_HOST" \
      --port "$FRONTEND_PORT" \
      "$@"
    ;;
  cli)
    ensure_python_venv
    exec "$PYTHON_BIN" "$SCRIPT_DIR/main.py" "$@"
    ;;
  demo)
    ensure_python_venv
    exec "$PYTHON_BIN" "$SCRIPT_DIR/main.py" --demo-multi-state "$@"
    ;;
  test)
    TARGET="${1:-all}"
    if [[ $# -gt 0 && ( "$1" == "all" || "$1" == "backend" || "$1" == "frontend" ) ]]; then
      shift
    else
      TARGET="all"
    fi
    case "$TARGET" in
      backend)
        ensure_python_venv
        exec "$PYTEST_BIN" "$SCRIPT_DIR/tests" "$@"
        ;;
      frontend)
        ensure_frontend
        exec npm --prefix "$FRONTEND_DIR" test -- "$@"
        ;;
      all)
        ensure_python_venv
        ensure_frontend
        "$PYTEST_BIN" "$SCRIPT_DIR/tests" "$@"
        npm --prefix "$FRONTEND_DIR" test
        ;;
    esac
    ;;
  *)
    echo "Error: unknown command '$CMD'" >&2
    echo "" >&2
    usage >&2
    exit 1
    ;;
esac
