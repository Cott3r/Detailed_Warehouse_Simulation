# Plan 3.04 Summary: Checkpointing, Time-Travel Rewind, Genesis Restart & Cross-Speed Determinism

## Objective
Implemented checkpoint management, arbitrary timestamp time-travel rewind (`rewind_to_time`), genesis restart (`restart_from_genesis`), rolling auto-checkpoint pruning (`max_retained_auto_checkpoints`), and verified bit-for-bit cross-speed determinism and digest preservation in `SCPEngine`.

## Tasks Completed

| Task | Name | Commit | Files |
|------|------|--------|-------|
| 1 | Implement checkpointing, auto-save retention pruning, rewind_to_time, and restart_from_genesis in SCPEngine | `e8efff0` | `warehouse_sim/src/database.py`, `warehouse_sim/src/simulation/engine.py`, `warehouse_sim/tests/test_engine_rewind_determinism.py` |
| 2 | Implement cross-speed determinism and arbitrary-timestamp replay verification tests | `d1b5bc0` | `warehouse_sim/tests/test_engine_rewind_determinism.py` |

## Key Implementations

1. **Checkpointing & State Synchronization (`warehouse_sim/src/simulation/engine.py`)**:
   - `create_checkpoint(checkpoint_name, checkpoint_type, uow=None)`: Synchronizes in-memory virtual clock time and PRNG state (`export_rng_state`), persists active heap contents to `SimulationEventRecord` via `_sync_heap_to_db()`, creates immutable snapshot state with canonical SHA-256 state digest, and triggers auto-checkpoint retention pruning if `checkpoint_type == AUTO`.
   - `_prune_auto_checkpoints(uow)`: Enforces `config.clock.max_retained_auto_checkpoints` by deleting oldest excess `AUTO` checkpoints (and their snapshot states via `uow.states.delete_checkpoint()`) while strictly preserving `GENESIS` and `MANUAL` checkpoints.
   - `_handle_auto_save_checkpoint(event, uow)`: Schedules the next recurring `AUTO_SAVE_CHECKPOINT` event in the queue and creates the auto-save checkpoint snapshot.

2. **Time-Travel Rewind & Genesis Restart (`warehouse_sim/src/simulation/engine.py`)**:
   - `rewind_to_time(target_sim_time, prune_future_checkpoints=True)`:
     - Validates bounds `[0.0, current_sim_time]` and raises `InvalidRewindTargetError` if out of bounds.
     - Shortcuts: returns immediately if `target_sim_time == current_sim_time`; delegates to `restart_from_genesis()` if `target_sim_time == 0.0`.
     - Queries nearest prior checkpoint using `uow.states.find_nearest_checkpoint_before(state_id, target_sim_time)`.
     - Calls `revert_to_checkpoint()`, which restores snapshot child entities, clock time, RNG state, and event heap.
     - If checkpoint timestamp is strictly before `target_sim_time`, executes `run_slice(target_sim_time)` to deterministically replay events up to the exact microsecond timestamp.
   - `restart_from_genesis()`: Restores active state from `genesis_checkpoint_id` (t = 0.0) and prunes all subsequent checkpoints, restoring pristine initial digest.
   - `_rebuild_in_memory_state(state, uow)`: Centralized helper resetting clock, PRNG, `PickingOrderGenerator`, priority min-heap (`heapify`), and slice counters.

3. **Cascade Deletion in StateRepository (`warehouse_sim/src/database.py`)**:
   - Enhanced `StateRepository.delete_checkpoint()` to clean up the underlying snapshot `SimulationState` row (triggering SQLite foreign key cascades for snapshot child entities) preventing orphaned snapshot records.

4. **Comprehensive Determinism & Verification Suite (`warehouse_sim/tests/test_engine_rewind_determinism.py`)**:
   - `test_checkpoint_creation_and_restoration`: Manual checkpoint creation and rollback matching original state digest.
   - `test_auto_save_retention_pruning`: Retention limit enforcement pruning oldest auto checkpoints while preserving GENESIS and MANUAL checkpoints.
   - `test_rewind_bounds_and_shortcuts`: Boundary validation and fast shortcuts for current time and genesis.
   - `test_cross_speed_determinism_identical_digests`: Stepped execution (`10x`, 5.0s steps to t = 360.0) vs batched execution (`10,000x`, single slice to t = 360.0) produce 100% bit-for-bit identical SHA-256 state digests and sequence counters.
   - `test_arbitrary_timestamp_rewind_and_digest_preservation`: Advancing to t = 500.0 and rewinding to arbitrary timestamp t = 250.0 restores t = 200.0 checkpoint, replays discrete events to t = 250.0, and reproduces the exact historical state digest captured when t = 250.0 was first passed.
   - `test_genesis_restart_digest_preservation`: Advancing to t = 600.0 and calling `restart_from_genesis()` cleanly resets virtual clock to 0.0 and reproduces the initial GENESIS state digest.

## Deviations Applied

1. **Snapshot State Cleanup in delete_checkpoint**: Extended `StateRepository.delete_checkpoint` to delete `snapshot_state_id` in addition to the checkpoint record, ensuring child snapshot tables are cascade-cleaned during auto-checkpoint retention pruning.
2. **Pydantic Config Harmonization**: Adjusted test fixture to use `load_warehouse_config` with valid schema attributes (`order_arrival_interval_s`, `scheduler_tick_interval_sim_s`, `checkpoint_interval_sim_s`).

## Verification Evidence

- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_engine_rewind_determinism.py -v`: 6/6 passed (100%).
- Full regression test suite (`warehouse_sim/.venv/bin/pytest warehouse_sim/tests/ -v`): 77/77 passed (100%).

