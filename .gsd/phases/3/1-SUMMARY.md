---
phase: 3
plan: 1
completed_at: 2026-11-19T11:01:00Z
duration_minutes: 5
---

# Summary: Plan 3.1 — Pluggable Solver Adapter Contract, Exceptions & Core Adapters

## Results
- 3/3 tasks completed
- All verifications passed (`16/16` in `test_solver_adapters.py`; `91/91` across `simplified_warehouse_sim/tests/`)
- `./warehouse_sim` untouched

## Tasks Completed
| Task | Description | Commit | Status |
|------|-------------|--------|--------|
| 1 | Define SolverAdapter protocol, structured exceptions, and outbound normalization helpers | `824c94c` | ✅ |
| 2 | Implement CLISolverAdapter (stdin/stdout pipe mode), StaticScheduleSolverAdapter, and CallableSolverAdapter | `f9609b1` | ✅ |
| 3 | Write comprehensive unit and subprocess integration tests for solver adapters | `9ac2539` | ✅ |

## Deviations Applied
None — executed as planned.

## Files Changed
- `simplified_warehouse_sim/src/simplified_warehouse_sim/solver_adapters.py` — Implemented `SolverAdapter`, `PreFlightValidationError`, `SolverExecutionError`, `CLISolverAdapter` (`stdin`/`stdout` JSON pipe mode per ADR-V4-10, `time_limit_seconds + timeout_grace_seconds` timeouts, `auto_enrich_outbound` toggle per ADR-V4-11), `StaticScheduleSolverAdapter`, `CallableSolverAdapter`, and shared validation/normalization helpers.
- `simplified_warehouse_sim/tests/test_solver_adapters.py` — Added 16 unit and real Python subprocess integration tests covering `stdin`/`stdout` piping, `auto_enrich_outbound=True/False`, timeout derivation/override, failure diagnostics, status filtering, `cwd`/`env` propagation, static replay/file/array/exhaustion/reset/`sync_run_id`, callable adapter error wrapping, and `PreFlightValidationError` formatting.

## Verification
- `./simplified_warehouse_sim/.venv/bin/python -c "from simplified_warehouse_sim.solver_adapters import SolverAdapter, SolverExecutionError, PreFlightValidationError; print(SolverAdapter.__name__, SolverExecutionError.__name__, PreFlightValidationError.__name__)"`: ✅ Passed (`SolverAdapter SolverExecutionError PreFlightValidationError`)
- `./simplified_warehouse_sim/.venv/bin/python -c "from simplified_warehouse_sim.solver_adapters import CLISolverAdapter, StaticScheduleSolverAdapter, CallableSolverAdapter; print(CLISolverAdapter.__name__, StaticScheduleSolverAdapter.__name__, CallableSolverAdapter.__name__)"`: ✅ Passed (`CLISolverAdapter StaticScheduleSolverAdapter CallableSolverAdapter`)
- `./simplified_warehouse_sim/.venv/bin/pytest simplified_warehouse_sim/tests/test_solver_adapters.py -v`: ✅ Passed (`16 passed in 1.12s`)
- `./simplified_warehouse_sim/.venv/bin/pytest simplified_warehouse_sim/tests/ -v`: ✅ Passed (`91 passed in 0.92s`)
- `git diff --stat 5db81b5..HEAD`: ✅ Verified only `simplified_warehouse_sim/src/simplified_warehouse_sim/solver_adapters.py` and `simplified_warehouse_sim/tests/test_solver_adapters.py` modified (`./warehouse_sim` untouched).

## Deferred
None.
