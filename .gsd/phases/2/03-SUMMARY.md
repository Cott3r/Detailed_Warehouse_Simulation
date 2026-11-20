---
phase: 2
plan: 3
completed_at: 2026-11-20T15:26:30+01:00
duration_minutes: 6
---

# Summary: Plan 2.3 — Backend Schemas, `RunnerRegistry` Hierarchy, `ProfileRunner` Orchestration & WebSocket State Coordination

## Results
- 2/2 tasks completed and committed atomically
- All targeted verifications passed with zero failures or skipped tests
- Must-haves confirmed:
  - `warehouse_sim/backend/schemas.py` re-exports `ExtendedSimulationStatistics`, extends `LoadProfileRequest` (`checkpoint_id`, `create_new`, `master_seed`, conflict model validator), `SimulationControlRequest` (`"branch"`, `checkpoint_id`, `new_state_name`), `SavedStateItem` (`parent_state_id`, `parent_checkpoint_id`, `genesis_checkpoint_id`, `speed_multiplier`, `master_seed`), and `ProfileWithStatesDTO` (`profile_id`, `active_state_id`), and adds `CreateCheckpointRequest`, `CheckpointResponse`, `BranchCheckpointRequest`, `BranchAtTimeRequest`, `BranchStateResponse`, and `SimulationStatisticsResponse` in `__all__` with full backward compatibility.
  - `RunnerRegistry.list_profiles_with_states()` returns `profile_id`, `active_state_id`, deterministically sorted non-snapshot states (`(created_at, state_name)`) with branch lineage, speed, seed, and checkpoints with `parent_checkpoint_id`.
  - `ProfileRunner` serializes `load_state`, `save_checkpoint`, `branch_from_checkpoint`, `branch_at_time`, and `execute_control` under `self.lock`, enforces profile-ownership and non-snapshot checks via `validate_state_belongs_to_profile` and `validate_checkpoint_belongs_to_profile`, tracks `last_broadcast_state_id` across `broadcast_snapshot`, `_broadcaster_loop`, and `websocket.py` initial connect, and resets stale `REPLAY` WebSocket sessions on state switch/branch/rewind/restart while preserving `REPLAY` mode on `save_checkpoint` / `execute_control("save_state")`.

## Tasks Completed
| Task | Description | Commit | Status |
|------|-------------|--------|--------|
| 1 | Extend `backend/schemas.py` with Phase 2 wire contracts and add schema validation tests | `f1bb5f1` | ✅ |
| 2 | Update `RunnerRegistry`, `ProfileRunner`, and `websocket.py` for hierarchy, branching, profile guards, and state-switch broadcasts | `0eb7d29` | ✅ |

## Deviations Applied
None — executed as planned.

## Deferred
None.

## Files Changed
- `warehouse_sim/backend/schemas.py` — Added `ExtendedSimulationStatistics` re-export, extended `LoadProfileRequest`, `SimulationControlRequest`, `SavedStateItem`, and `ProfileWithStatesDTO` with backward-compatible defaults/validators, added `CreateCheckpointRequest`, `CheckpointResponse`, `BranchCheckpointRequest`, `BranchAtTimeRequest`, `BranchStateResponse`, and `SimulationStatisticsResponse`, and updated `__all__`.
- `warehouse_sim/tests/test_backend_schemas.py` — Updated `test_reexports_availability` and added `TestPhase2BranchingAndCheckpointSchemas` covering all new/extended schemas, conflict validation, bounds validation, defaults, and JSON round-trips.
- `warehouse_sim/backend/runtime.py` — Added `last_broadcast_state_id` tracking and `state_id` paused-deduplication check in `ProfileRunner`, added `_reset_replay_sessions`, `_finalize_state_switch`, `validate_state_belongs_to_profile`, `validate_checkpoint_belongs_to_profile`, `load_state`, `list_checkpoints`, `save_checkpoint`, `branch_from_checkpoint`, `branch_at_time`, `get_statistics`, extended `execute_control` with `"save_state"` `target_sim_time` and `"branch"` actions, and populated `RunnerRegistry.list_profiles_with_states()` hierarchy fields.
- `warehouse_sim/backend/websocket.py` — Recorded `runner.last_broadcast_state_id = snapshot.state_id` alongside `sim_time`/`status`/`speed` on initial WebSocket connect.

## Verification
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_backend_schemas.py -v`: ✅ `86 passed in 0.42s`
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_api_websocket.py warehouse_sim/tests/test_api_pio_orders.py -v`: ✅ `19 passed, 5 warnings in 26.63s`
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_api_routes.py -v`: ✅ `20 passed, 5 warnings in 29.69s`
- `warehouse_sim/.venv/bin/python -c '...'` isolated temp-DB smoke check exercising `ProfileRunner.load_state`, `save_checkpoint` (REPLAY preservation), `validate_state_belongs_to_profile`, `validate_checkpoint_belongs_to_profile`, `list_checkpoints`, `get_statistics`, `branch_from_checkpoint` (`activate=False`), `branch_at_time` (`activate=True` + REPLAY reset + `last_broadcast_state_id`), `execute_control("branch")`, and `RunnerRegistry.list_profiles_with_states()` hierarchy: ✅ `SMOKE_OK 5 fa53982c-5dd3-4a15-8ee8-e1b44677bf36`
