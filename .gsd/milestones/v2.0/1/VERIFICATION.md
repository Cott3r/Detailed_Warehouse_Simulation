# Phase 1 Verification Report: Historical Replay Persistence & MovementRecorder Engine Integration (Re-Verification)

## Verdict: PASS
- **Phase**: 1
- **Status**: pass
- **Must-Haves Verified**: 19 / 19 (100%)
- **Full Test Suite**: 149 / 149 passed (0 failures, 0 errors, 994.29s)
- **Gap Closure Status**: Resolved via Plan 1.5 (`05-PLAN.md` / `05-SUMMARY.md`)

---

## Executive Summary

Re-verification of Phase 1 was conducted following the execution of gap closure plan `05-PLAN.md`.

During initial verification, an `AttributeError` on `PickingOrderLine.cases_needed` at `warehouse_sim/src/simulation/recorder.py:1051` caused snapshot reconstruction failures whenever picking stations possessed active orders, breaking 5 long-horizon regression tests in `test_cli.py` and `test_e2e_determinism.py`.

In `05-PLAN.md` (commit `9871dc9`), `warehouse_sim/src/simulation/recorder.py:1051` was corrected to reference `line.cases_required`, aligning with the SQLModel schema in `warehouse_sim/src/models.py`.

Empirical re-verification confirms:
1. Snapshot reconstruction executes cleanly at all simulated timestamps without `AttributeError`.
2. All 149 tests across the entire test suite pass with 100% green assertions in 994.29s (16m 34s).
3. All replay models, composite indexes, unconstrained foreign keys, rewind deterministic digest invariants, live interval logging, telemetry sampling, and service snapshot/timeline accessors meet all specification criteria with empirical proof.

---

## Must-Haves Verification Matrix

| # | Must-Have Description | Source | Status | Empirical Evidence / Validation |
|---|----------------------|--------|--------|---------------------------------|
| 1 | `LUStateType`, `StationVisualStatus`, and `CorridorId` enums exist in `warehouse_sim/src/models.py` with exact specified member values | Plan 1.1 | **PASS** | `warehouse_sim/src/models.py:89-109`. Validated in `test_replay_models.py` (4/4 passed). |
| 2 | `MovementLog` and `TelemetrySample` SQLModel entities exist with composite indexes (`ix_movement_state_time`, `ix_movement_lu`, `uq_telemetry_state_sim_time`, `ix_telemetry_state_time`) | Plan 1.1 | **PASS** | Schema and SQLite composite index definitions verified in `test_replay_models.py::test_replay_models_schema_and_indexes`. |
| 3 | `MovementLog.lu_id` and `MovementLog.item_id` do not have database-level foreign keys to `loadingunit.id` or `item.id` | Plan 1.1 | **PASS** | Verified in `test_replay_models.py::test_movement_log_lifecycle_and_unconstrained_fk`. Deletion of `LoadingUnit` leaves `MovementLog` records intact without FK constraint violations. |
| 4 | `MovementLog` and `TelemetrySample` are excluded from `compute_state_digest()` and `_copy_child_entities()` so v1.0 state digests remain bit-for-bit identical | Plan 1.1 | **PASS** | SHA-256 state digest bit-for-bit invariance verified in `test_replay_models.py::test_compute_state_digest_invariance`. |
| 5 | Pydantic v2 DTO schemas matching Documentation/06 (`WarehouseSnapshotPayload`, `StationCardState`, `InTransitLU`, `CorridorTelemetry`, ZoneState schemas, `TimelineResponse`) defined in `recorder.py` | Plan 1.2 | **PASS** | Models defined in `warehouse_sim/src/simulation/recorder.py:43-220` with validation rules and field schemas verified. |
| 6 | `MovementRecorder` logs enter/exit intervals for storage, corridor transit, station processing, and decommissioning | Plan 1.2 | **PASS** | Verified in `test_recorder.py::test_record_storage_and_transit_lifecycle` (all intervals closed and reopened correctly). |
| 7 | `MovementRecorder.reconstruct_snapshot_at(uow, state_id, T)` reconstructs full warehouse state at arbitrary timestamp T with progress in `[0.0, 1.0]` without `AttributeError` | Plan 1.2, 1.5 | **PASS** | Corrected `line.cases_needed` -> `line.cases_required` in `recorder.py:1051`. Verified in `test_recorder.py`, `test_sim_service_recorder.py`, and multi-step CLI / E2E runs. |
| 8 | `StationVisualStatus` derivation satisfies the 5-rule precedence (`BLOCKED_BY_RESERVE_CAPACITY` -> `WAITING_FOR_LU` -> `REPACKING`/`PICKING` -> `IDLE`) | Plan 1.2 | **PASS** | Verified in `test_recorder.py::test_station_visual_status_derivation`. |
| 9 | `SCPReserveZoneState.health_level` correctly derives `CRIMSON`, `AMBER`, or `EMERALD` based on utilization and hours of supply | Plan 1.2 | **PASS** | Verified in `test_recorder.py::test_reserve_health_level_derivation`. |
| 10 | `prune_after_rewind` deletes entries after `target_sim_time` and reopens intervals spanning `target_sim_time` | Plan 1.2 | **PASS** | Verified in `test_recorder.py::test_prune_after_rewind` and `test_engine_recorder_integration.py::test_rewind_pruning_and_replay_consistency`. |
| 11 | `StateBootstrapper` records initial `IN_STORAGE` intervals at `enter_sim_time=0.0` and initial `TelemetrySample` at `sim_time=0.0` using `uuid4()` without altering `next_entity_seq` or PRNG state | Plan 1.3 | **PASS** | Verified in `test_simulation_bootstrap.py` (3/3 passed). Initial state digests match expectations. |
| 12 | `SCPEngine` records transit start for all dispatched TPOs in `_handle_scheduler_tick` and samples telemetry at each tick | Plan 1.3 | **PASS** | `warehouse_sim/src/simulation/engine.py:211-218`. Verified in `test_engine_recorder_integration.py::test_engine_telemetry_samples_recorded`. |
| 13 | `SCPEngine` records station arrival, storage placement, depalletization, case picking, and outbound shipping in respective event handlers | Plan 1.3 | **PASS** | Verified in `test_engine_recorder_integration.py::test_engine_lifecycle_events_logged`. |
| 14 | `revert_to_checkpoint`, `restart_from_genesis`, and `rewind_to_time` call `prune_after_rewind` BEFORE replaying events | Plan 1.3 | **PASS** | Prune ordering in `engine.py:1027, 1035, 1072, 1079` verified before `run_slice(target_sim_time)`. |
| 15 | All existing rewind and bootstrap determinism tests pass with identical state digests | Plan 1.3 | **PASS** | `test_simulation_bootstrap.py` (3/3 passed) and `test_engine_rewind_determinism.py` (6/6 passed). |
| 16 | `SimulationManager` exposes `get_snapshot(state_id, sim_time, mode)` and `get_timeline(state_id, max_points)` returning validated Pydantic DTOs | Plan 1.4 | **PASS** | `warehouse_sim/src/services/sim_service.py:756-835`. Verified in `test_sim_service_recorder.py::test_simulation_manager_get_snapshot_live_and_replay` and `test_simulation_manager_get_timeline`. |
| 17 | `SimulationManager` maintains an in-memory cached `WarehouseSnapshotPayload` updated on step, batch runs, and state control operations | Plan 1.4 | **PASS** | Cached in `_build_metrics_snapshot_in_uow`, `create_state`, `save_state`, `step`, `rewind_to_time`, `restart_state`. Verified in `test_sim_service_recorder.py::test_cached_snapshot_maintained_across_controls`. |
| 18 | `SimulationManager.trigger_pio_batch` supports runtime parameter overrides (`avg_items_needed`, `simultaneous_items_picked`, `avg_cases_per_item`) and immediately recomputes `state.hours_of_supply` | Plan 1.4 | **PASS** | `sim_service.py:722-754`. Verified in `test_sim_service_recorder.py::test_trigger_pio_batch_runtime_overrides`. |
| 19 | Full test suite regression-free operation (all 149 tests across all test modules) | Plan 1.4, 1.5 | **PASS** | Full pytest suite completed with 149 passed, 0 failed in 994.29s (16m 34s). |

---

## Detailed Test Suite Results

Command:
```bash
warehouse_sim/.venv/bin/pytest warehouse_sim/tests/
```

Output:
```
============================= test session starts ==============================
platform linux -- Python 3.13.18, pytest-9.2.0, pluggy-1.7.0
rootdir: /home/astegger/.gemini/antigravity/worktrees/490e9c0e-706b-47e2-8a94-df796ed85252/subagent-Phase-1-Re-Verifier-gsd-verifier-0622ca48
collected 149 items

warehouse_sim/tests/test_cli.py .............                            [  8%]
warehouse_sim/tests/test_config_schema.py .............                  [ 17%]
warehouse_sim/tests/test_e2e_determinism.py ....                         [ 20%]
warehouse_sim/tests/test_engine_recorder_integration.py ....             [ 22%]
warehouse_sim/tests/test_engine_rewind_determinism.py ......             [ 26%]
warehouse_sim/tests/test_models.py ......                                [ 30%]
warehouse_sim/tests/test_pio_generator.py ............                   [ 38%]
warehouse_sim/tests/test_recorder.py .......                             [ 43%]
warehouse_sim/tests/test_replay_models.py ....                           [ 46%]
warehouse_sim/tests/test_sim_service.py ................................ [ 67%]
..                                                                       [ 69%]
warehouse_sim/tests/test_sim_service_recorder.py ......                  [ 73%]
warehouse_sim/tests/test_simulation_bootstrap.py ...                     [ 75%]
warehouse_sim/tests/test_simulation_clock.py .......                     [ 79%]
warehouse_sim/tests/test_simulation_engine.py ........                   [ 85%]
warehouse_sim/tests/test_simulation_scheduler.py ...............         [ 95%]
warehouse_sim/tests/test_state_repository.py .......                     [100%]

======================= 149 passed in 994.29s (0:16:34) ========================
```

### Module Breakdown
- `test_cli.py`: 13 / 13 passed (including `test_demo_multi_state_execution` which previously failed)
- `test_config_schema.py`: 13 / 13 passed
- `test_e2e_determinism.py`: 4 / 4 passed (all 4 long-horizon determinism tests previously failed, now passing cleanly)
- `test_engine_recorder_integration.py`: 4 / 4 passed
- `test_engine_rewind_determinism.py`: 6 / 6 passed
- `test_models.py`: 6 / 6 passed
- `test_pio_generator.py`: 12 / 12 passed
- `test_recorder.py`: 7 / 7 passed
- `test_replay_models.py`: 4 / 4 passed
- `test_sim_service.py`: 34 / 34 passed
- `test_sim_service_recorder.py`: 6 / 6 passed
- `test_simulation_bootstrap.py`: 3 / 3 passed
- `test_simulation_clock.py`: 7 / 7 passed
- `test_simulation_engine.py`: 8 / 8 passed
- `test_simulation_scheduler.py`: 15 / 15 passed
- `test_state_repository.py`: 7 / 7 passed

---

## Gap Resolution Verification

### Initial Failure:
- Location: `warehouse_sim/src/simulation/recorder.py:1051`
- Root Cause: `line.cases_needed` was referenced on `PickingOrderLine`, but the SQLModel definition specifies `cases_required`.
- Impact: Raised `AttributeError: 'PickingOrderLine' object has no attribute 'cases_needed'` during live/historical snapshot reconstruction whenever picking stations had active picking orders.

### Resolution:
- Implemented in `warehouse_sim/src/simulation/recorder.py:1051`:
  ```python
  progress_total = max(1, sum(line.cases_required for line in lines))
  ```
- Code inspection confirms exact alignment with `warehouse_sim/src/models.py:402` (`cases_required: int = Field(..., ge=1)`).
- Both unit snapshot reconstruction tests and multi-state end-to-end simulation runs now pass with zero errors.

---

## Conclusion

Phase 1 has fulfilled all objectives and must-haves defined in `.gsd/ROADMAP.md` and `.gsd/phases/1/*-PLAN.md`.
The codebase is ready to proceed to Phase 2 (FastAPI REST & 20–30 Hz WebSocket Backend).
