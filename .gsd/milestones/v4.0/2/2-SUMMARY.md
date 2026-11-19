---
phase: 2
plan: 2
completed_at: 2026-11-18T23:25:00+01:00
duration_minutes: 5
---

# Summary: Plan 2.2 — Discrete Time-Bucket Simulation Engine & Rolling-Horizon State Carry-Over

## Results
- 3 tasks completed
- All verifications passed (`18/18` tests in `simplified_warehouse_sim/tests/test_simulator.py`; `25/25` in `simplified_warehouse_sim/tests/test_preflight_validation.py`; `75/75` total tests across `simplified_warehouse_sim/tests`)
- `./warehouse_sim` untouched (verified via `git diff --stat c87ac29..HEAD`)

## Tasks Completed
| Task | Description | Commit | Status |
|------|-------------|--------|--------|
| 1 | Implement `DiscreteWarehouseSimulator` single-shot and rolling-horizon state engine | `cc32e76` | ✅ |
| 2 | Export Phase 2 public API in `__init__.py` and keep Phase 1 export test compatible | `0ccd41c` | ✅ |
| 3 | Write comprehensive simulator tests and run full Phase 1 + Phase 2 pytest suite | `64b83b5` | ✅ |

## Deviations Applied
None — executed as planned.

## Files Changed
- `simplified_warehouse_sim/src/simplified_warehouse_sim/simulator.py` — `ScheduleVerificationError`, Pydantic trajectory/KPI/state models (`ExecutedItemBucketState`, `ExecutedBucketRecord`, `CumulativeSimulationKPIs`, `SimulatorState`, `SingleShotResult`, `RollingStepResult`), ADR-V4-09 `future_demand` resolver `_resolve_next_horizon_base_demand` supporting `Sequence[int]` (`M` tail or `T_max` horizon) and all 4 unambiguous `Mapping[str, int]` layouts plus `zero_pad_future_demand`, and `DiscreteWarehouseSimulator` (`execute_single_shot`, `apply_schedule`, `step_rolling_horizon`, `advance_state`, `reset`, and deep-copied state/history/step_results/kpis accessors) with atomic pre-commit verification.
- `simplified_warehouse_sim/src/simplified_warehouse_sim/__init__.py` — Exported all 16 Phase 2 symbols alongside the 20 Phase 1 symbols (36 total entries in `__all__`) in strict acyclic order.
- `simplified_warehouse_sim/tests/test_preflight_validation.py` — Updated `test_public_package_exports_complete` to check `expected_exports.issubset(set(sim.__all__))` so Phase 2+ `__all__` additions remain compatible.
- `simplified_warehouse_sim/tests/test_simulator.py` — 18 unit/integration tests covering all 36 public package exports, single-shot execution and KPIs on the physically consistent Section 5.1/5.2 fixture (`objective=2.75`, `total_replenished_cases=132`), dirty-simulator rejection and `reset()`, invalid schedule rejection (`ScheduleVerificationError`) with zero state mutation, rolling-horizon Case A (inventory carry-over across all `future_demand` sequence and mapping layouts), Case B (ADR-V4-09 backlog carry-over `Delta_{B,2} = 6` -> `O_{B,1}^{new} = 30`), Case C (fractional WIP carry-over `0.8` layers), Case D (multi-step execution, continuity guards, and `zero_pad_future_demand`), and invalid `future_demand`/`execution_buckets` error isolation.

## Verification
- `./simplified_warehouse_sim/.venv/bin/python -c "from simplified_warehouse_sim.simulator import DiscreteWarehouseSimulator, ScheduleVerificationError; print(DiscreteWarehouseSimulator.__name__, ScheduleVerificationError.__name__)"`: ✅ Passed (`DiscreteWarehouseSimulator ScheduleVerificationError`)
- `./simplified_warehouse_sim/.venv/bin/python -c "import simplified_warehouse_sim as sim; print(len(sim.__all__), sim.DiscreteWarehouseSimulator.__name__, sim.verify_outbound_schedule.__name__)"`: ✅ Passed (`36 DiscreteWarehouseSimulator verify_outbound_schedule`)
- `./simplified_warehouse_sim/.venv/bin/pytest simplified_warehouse_sim/tests/test_preflight_validation.py -v`: ✅ Passed (`25 passed in 0.14s`)
- `./simplified_warehouse_sim/.venv/bin/pytest simplified_warehouse_sim/tests/test_simulator.py -v`: ✅ Passed (`18 passed in 0.20s`)
- `./simplified_warehouse_sim/.venv/bin/pytest simplified_warehouse_sim/tests -v`: ✅ Passed (`75 passed in 0.20s`)
- `git diff --stat c87ac29..HEAD`: ✅ Passed (only `simulator.py`, `__init__.py`, `test_preflight_validation.py`, and `test_simulator.py` changed; `./warehouse_sim` untouched)
