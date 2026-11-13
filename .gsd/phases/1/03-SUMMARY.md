# Plan 1.3: Simulation Engine & Bootstrapper Integration — Summary

## Overview
Successfully integrated `MovementRecorder` into `StateBootstrapper` and `SCPEngine`. All inventory initialization, discrete event transitions across 5 transport corridors and 5 warehouse zones, periodic telemetry sampling, and checkpoint rollback/genesis reset operations now automatically record into SQLite without affecting state hashes, PRNG state, or sequence counters.

## Completed Tasks

| Task | Description | Commit | Files Modified |
|------|-------------|--------|----------------|
| 1 | Wire initial storage intervals and telemetry sampling into StateBootstrapper and SCPEngine | `3c9a1e8` | `warehouse_sim/src/simulation/bootstrap.py`, `warehouse_sim/src/simulation/engine.py`, `warehouse_sim/src/simulation/recorder.py` |
| 2 | Wire MovementRecorder hooks into SCPEngine event lifecycle and rewind mechanics | `56f9af8` | `warehouse_sim/src/simulation/engine.py` |
| 3 | Create integration tests for engine and recorder interaction | `548059a` | `warehouse_sim/tests/test_engine_recorder_integration.py` |

## Key Implementation Details

1. **Deterministic Seeding in StateBootstrapper**:
   - Palette seeding in `HIGH_BAY_RESERVE` calls `recorder.record_lu_storage_enter(uow, lu, StorageAreaType.HIGH_BAY_RESERVE, 0.0)`.
   - Tray seeding in `PICKING_RESERVE` calls `recorder.record_lu_storage_enter(uow, lu, StorageAreaType.PICKING_RESERVE, 0.0)`.
   - Initial telemetry sample recorded at `sim_time=0.0` before creating `GENESIS` checkpoint.
   - All bootstrap recordings use `uuid4()` IDs; `next_entity_seq`, `next_event_seq`, and `rng_state_json` remain 100% untouched.

2. **Event Lifecycle Hooks in SCPEngine**:
   - `_handle_scheduler_tick`: Dispatched TPOs log transit starts with corridor resolution via `recorder.resolve_corridor_id(...)`; periodic telemetry sample recorded at each tick.
   - `_handle_tpo_arrival`: Station entry recorded for Repacking and Picking stations; storage area entry recorded for Picking Reserve, High Bay Reserve, and Shipping Buffer.
   - `_handle_rpo_layer_complete`: Trays dispatched on Corridor B; decommissioned source pallets closed before delete; returning partial pallets dispatched on Corridor A Return.
   - `_handle_pio_case_picked`: Consumed single-case trays decommissioned before delete; next tray dispatched on Corridor C.
   - `_handle_pio_complete`: Outbound pallets dispatched on Corridor D to Shipping Buffer.

3. **Rewind and Genesis Reset**:
   - `revert_to_checkpoint`: Calls `recorder.prune_after_rewind(uow, state_id, state.sim_time)` immediately after snapshot restoration.
   - `restart_from_genesis`: Calls `recorder.prune_after_rewind(uow, state_id, 0.0)` which purges all non-initial rows and resets all remaining intervals to `IN_STORAGE` at $T=0.0$.
   - `rewind_to_time`: Checkpoint rollback prunes to `ckpt_time` *before* replaying `run_slice(target_sim_time)`, and prunes again at `target_sim_time` to reopen spanning intervals.

## Verification & Empirical Evidence

- **Bootstrap Determinism**: `pytest warehouse_sim/tests/test_simulation_bootstrap.py` — 3/3 passed.
- **Rewind Determinism & Digests**: `pytest warehouse_sim/tests/test_engine_rewind_determinism.py` — 6/6 passed.
- **Engine-Recorder Integration Suite**: `pytest warehouse_sim/tests/test_engine_recorder_integration.py` — 4/4 passed:
  - `test_engine_execution_records_movement_logs`: PASSED
  - `test_engine_telemetry_samples_recorded`: PASSED
  - `test_rewind_pruning_and_replay_consistency`: PASSED
  - `test_restart_genesis_cleans_replay`: PASSED
- **Full Phase 1 Regression Suite**: 24/24 passed across `test_replay_models.py`, `test_recorder.py`, `test_simulation_bootstrap.py`, `test_engine_rewind_determinism.py`, and `test_engine_recorder_integration.py`.

## Deviations & In-Scope Adjustments
- Added alias `resolve_corridor_id = map_zones_to_corridor` on `MovementRecorder` to ensure clean compatibility with both naming conventions.
- Configured integration test fixture to use 0 initial picking reserve and 0 planned start lead time so replenishment from High Bay Reserve is actively triggered within the 120s test window, exercising all corridors and stations end-to-end.
