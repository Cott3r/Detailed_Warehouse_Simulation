# Phase 4 Plan 01 Summary: Service Layer Facade (`SimulationManager`) and Unit/Concurrency Tests

## Objective
Implemented the application service layer facade in `warehouse_sim/src/services/sim_service.py` (`SimulationManager`) along with its Pydantic v2 DTOs, domain service exceptions, daemon execution thread with fine-grained `threading.RLock` concurrency control, lock-free $O(1)$ telemetry caching, and state synchronization. Verified all 16 public methods, exception translations, concurrency lifecycles, and telemetry formulas with 34 comprehensive tests in `warehouse_sim/tests/test_sim_service.py`.

## Tasks Completed

| Task | Description | Commits | Result |
|---|---|---|---|
| Task 1 | Implement Pydantic DTOs, domain exceptions, and `SimulationManager` in `sim_service.py` | `44385c1` | PASS |
| Task 2 | Implement comprehensive unit and concurrency test suite in `test_sim_service.py` | `1b27356` | PASS |

## Changes Made

### 1. DTOs and Domain Exceptions (`warehouse_sim/src/services/sim_service.py`)
- Pydantic v2 schemas:
  - `StateSummaryDTO`: state metadata, simulation time, speed multiplier, hours of supply, PRNG seed, and canonical digest.
  - `CheckpointSummaryDTO`: checkpoint metadata, snapshot IDs, checkpoint types, and snapshot digests.
  - `PickingReserveTelemetry`: capacity, current trays, inbound reserved trays, utilization %, hours of supply, and distinct SKU count.
  - `StationGroupTelemetry`: total, busy, idle counts and utilization percentages across station/operator pairings.
  - `OrderCountsTelemetry`: counts for `PLANNED`, `RELEASED`, `WAITING_FOR_TRANSPORT`, `IN_PROGRESS`, `COMPLETED`, `BLOCKED`.
  - `WarehouseMetricsSnapshot`: comprehensive immutable telemetry snapshot including all station groups, storage areas, order counts, and SLA percentage.
- Domain exceptions inheriting from `DomainError`:
  - `StateNotFoundError`
  - `CheckpointNotFoundError`
  - `SimulationStateConflictError`
  - `ProfileNotFoundError`
  - Re-exported `DomainError` and `InvalidRewindTargetError`

### 2. Service Facade (`warehouse_sim/src/services/sim_service.py`)
- Implemented `SimulationManager` with all 16 specified public methods:
  1. `load_config(yaml_path)`
  2. `create_state(profile_name, state_name)`
  3. `save_state(checkpoint_name)`
  4. `resume_state(state_id)`
  5. `list_states(profile_name)`
  6. `list_checkpoints(state_id)`
  7. `revert_to_checkpoint(checkpoint_id, prune_future_checkpoints)`
  8. `rewind_to_time(target_sim_time, prune_future_checkpoints)`
  9. `restart_state(state_id)`
  10. `set_speed(multiplier)`
  11. `start()`
  12. `pause()`
  13. `resume()`
  14. `step(delta_sim_seconds)`
  15. `trigger_pio_batch(count)`
  16. `get_metrics(state_id)`
- Fine-grained locking: `threading.RLock` acquired only around tick-boundary mutations (`run_slice` slice, checkpointing, state switching). Background thread sleeps remaining wall-clock budget outside lock using `_stop_event.wait()` for immediate responsive wakeup.
- Zero-copy lock-free $O(1)$ metric access for active state.
- Automated pause before state rewind, checkpoint reversion, or genesis restart when running.

### 3. Unit and Concurrency Test Suite (`warehouse_sim/tests/test_sim_service.py`)
- 34 comprehensive tests covering:
  - DB path and URL normalization (`:memory:`, `sqlite:///...`, filesystem paths, default package location).
  - Sim time formatting (`<24h` as `HH:MM:SS`, `>=24h` as `Xd HH:MM:SS`).
  - DTO JSON round-trip serialization (`model_dump_json` and `model_validate_json`).
  - Public method contracts, persistence, and state isolation.
  - Exception handling (`StateNotFoundError`, `CheckpointNotFoundError`, `ProfileNotFoundError`, `SimulationStateConflictError`, `InvalidRewindTargetError`).
  - Telemetry formulas (`sla_on_time_pct` 100.0% at 0 completed, exact calculation when completed; `distinct_skus_in_reserve`).
  - Concurrency lifecycle (`start`, `pause`, `resume`, dynamic `set_speed`, non-blocking `get_metrics`, auto-pause on rewind/revert/restart).

## Verification Evidence
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_sim_service.py`: 34 passed in 15.12s.
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/`: 111 passed in 31.82s (100% green, 0 regressions across Phase 1–3 test suites).

## Deviations
- None out of scope. Fixed `LoadingUnitItem.lu_id` column reference in the aggregate distinct SKU query and handled session commit ordering when initializing `SCPEngine`.

