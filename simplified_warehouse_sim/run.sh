#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(dirname "$SCRIPT_DIR")"
VENV_DIR="$SCRIPT_DIR/.venv"
PYTHON_BIN="$VENV_DIR/bin/python"
CLI_BIN="$VENV_DIR/bin/simplified-warehouse-sim"
PYTEST_BIN="$VENV_DIR/bin/pytest"

usage() {
  cat <<EOF
Usage: $(basename "$0") [COMMAND] [ARGS...]

Runner script for simplified_warehouse_sim (discrete-bucket warehouse simulator).

Commands:
  (none) | demo              Run the default rolling-horizon scenario via live CLI
                             stdin/stdout pipe (rolling_horizon_example.yaml +
                             baseline-optimizer).
  single-shot [ARGS...]      Run single-shot simulation (defaults to
                             scenarios/section_5_example.yaml if no --scenario
                             or --inbound-json is provided).
  rolling-horizon [ARGS...]  Run rolling-horizon simulation (defaults to
                             scenarios/rolling_horizon_example.yaml with CLI
                             baseline-optimizer if no --scenario is provided).
  validate [ARGS...]         Run validate-inbound (defaults to
                             scenarios/section_5_example.yaml).
  verify [ARGS...]           Run verify-schedule (defaults to
                             scenarios/section_5_example.yaml).
  test [PYTEST_ARGS...]      Run simplified_warehouse_sim pytest suite.
  help | -h | --help         Show this help message and underlying CLI help.

Direct CLI passthrough:
  validate-inbound | verify-schedule | run-single-shot | run-rolling-horizon | baseline-optimizer
                             Forwarded directly to simplified-warehouse-sim.

Examples:
  ./simplified_warehouse_sim/run.sh
  ./simplified_warehouse_sim/run.sh single-shot
  ./simplified_warehouse_sim/run.sh single-shot --scenario simplified_warehouse_sim/scenarios/strict_deadline_example.yaml
  ./simplified_warehouse_sim/run.sh run-rolling-horizon --scenario simplified_warehouse_sim/scenarios/rolling_horizon_example.yaml
  ./simplified_warehouse_sim/run.sh test -q
EOF
}

ensure_venv() {
  if [[ ! -x "$PYTHON_BIN" || ! -x "$CLI_BIN" ]]; then
    echo "Error: simplified_warehouse_sim virtual environment not found or incomplete at $VENV_DIR" >&2
    echo "Set it up with:" >&2
    echo "  python3 -m venv $VENV_DIR" >&2
    echo "  $VENV_DIR/bin/pip install -r $SCRIPT_DIR/requirements.txt" >&2
    echo "  $VENV_DIR/bin/pip install --no-deps --no-build-isolation -e $SCRIPT_DIR" >&2
    exit 1
  fi
}

has_any_flag() {
  local target_flags=("$@")
  for arg in "${REMAINING_ARGS[@]}"; do
    for flag in "${target_flags[@]}"; do
      if [[ "$arg" == "$flag" || "$arg" == "$flag="* ]]; then
        return 0
      fi
    done
  done
  return 1
}

cd "$REPO_ROOT"

CMD="${1:-demo}"
if [[ $# -gt 0 ]]; then
  shift
fi
REMAINING_ARGS=("$@")

case "$CMD" in
  -h|--help|help)
    usage
    if [[ -x "$CLI_BIN" ]]; then
      echo ""
      "$CLI_BIN" --help
    fi
    exit 0
    ;;
  demo)
    ensure_venv
    exec "$CLI_BIN" run-rolling-horizon \
      --scenario "$SCRIPT_DIR/scenarios/rolling_horizon_example.yaml" \
      --solver cli \
      --solver-cmd "$CLI_BIN baseline-optimizer" \
      "${REMAINING_ARGS[@]}"
    ;;
  single-shot)
    ensure_venv
    EXTRA_ARGS=()
    if ! has_any_flag --scenario --inbound-json; then
      EXTRA_ARGS+=(--scenario "$SCRIPT_DIR/scenarios/section_5_example.yaml")
    fi
    exec "$CLI_BIN" run-single-shot "${EXTRA_ARGS[@]}" "${REMAINING_ARGS[@]}"
    ;;
  rolling-horizon)
    ensure_venv
    EXTRA_ARGS=()
    if ! has_any_flag --scenario; then
      EXTRA_ARGS+=(--scenario "$SCRIPT_DIR/scenarios/rolling_horizon_example.yaml")
    fi
    if ! has_any_flag --solver; then
      EXTRA_ARGS+=(--solver cli --solver-cmd "$CLI_BIN baseline-optimizer")
    fi
    exec "$CLI_BIN" run-rolling-horizon "${EXTRA_ARGS[@]}" "${REMAINING_ARGS[@]}"
    ;;
  validate)
    ensure_venv
    EXTRA_ARGS=()
    if ! has_any_flag --scenario --inbound-json; then
      EXTRA_ARGS+=(--scenario "$SCRIPT_DIR/scenarios/section_5_example.yaml")
    fi
    exec "$CLI_BIN" validate-inbound "${EXTRA_ARGS[@]}" "${REMAINING_ARGS[@]}"
    ;;
  verify)
    ensure_venv
    EXTRA_ARGS=()
    if ! has_any_flag --scenario --inbound-json; then
      EXTRA_ARGS+=(--scenario "$SCRIPT_DIR/scenarios/section_5_example.yaml")
    fi
    exec "$CLI_BIN" verify-schedule "${EXTRA_ARGS[@]}" "${REMAINING_ARGS[@]}"
    ;;
  test|pytest)
    ensure_venv
    if [[ ! -x "$PYTEST_BIN" ]]; then
      echo "Error: pytest not found at $PYTEST_BIN" >&2
      exit 1
    fi
    exec "$PYTEST_BIN" "$SCRIPT_DIR/tests" "${REMAINING_ARGS[@]}"
    ;;
  validate-inbound|verify-schedule|run-single-shot|run-rolling-horizon|baseline-optimizer)
    ensure_venv
    exec "$CLI_BIN" "$CMD" "${REMAINING_ARGS[@]}"
    ;;
  *)
    echo "Error: unknown command '$CMD'" >&2
    echo "" >&2
    usage >&2
    exit 1
    ;;
esac
