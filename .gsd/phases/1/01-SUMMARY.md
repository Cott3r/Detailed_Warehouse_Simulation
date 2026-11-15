# Phase 1 Plan 01: Warehouse Config & Persistence Layer Support for Corridor Lanes Summary

## Execution Overview
- **Phase**: 1 (`Warehouse Config & Parallel Corridor Lane Logic`)
- **Plan**: `01-PLAN.md` (Wave 1)
- **Status**: Completed successfully
- **Commits**:
  - `c9f7c39`: `feat(phase-1): add corridor_c_paths and corridor_b_paths to config_schema and YAML profiles`
  - `5e91b22`: `feat(phase-1): extend TransportOrder and MovementLog with lane_index and update database layer`

## Changes Summary

### Task 1: Add corridor_c_paths and corridor_b_paths to config_schema.py and YAML profiles
- Extended `TransportDurationsConfig` with optional `corridor_c_paths: Optional[int] = Field(default=None, ge=1)`.
- Added `StationsConfig.total_repacking_stations` property returning `repacking_robot.count + repacking_worker.count`.
- Added cross-field fallback in `WarehouseConfig.validate_cross_field_rules` defaulting `transport.corridor_c_paths` to `stations.picking_robot.count` if omitted or None.
- Added `corridor_b_paths` and `corridor_c_paths` computed properties on `WarehouseConfig`.
- Updated `warehouse_sim/config/default_warehouse.yaml` with `corridor_c_paths: 2`.
- Updated `warehouse_sim/config/high_throughput_warehouse.yaml` with `corridor_c_paths: 10`.
- Added unit tests in `warehouse_sim/tests/test_config_schema.py` verifying fallback resolution, explicit overrides, `<= 0` validation error guards, and profile load checks.

### Task 2: Extend TransportOrder and MovementLog with lane_index and update database layer
- Added `lane_index: Optional[int] = Field(default=None, ge=0, nullable=True)` to `TransportOrder` and `MovementLog` models.
- Updated `DatabaseManager.create_db_and_tables` to auto-migrate existing SQLite tables (`transportorder`, `movementlog`) adding column `lane_index` if missing.
- Updated `StateRepository._copy_child_entities` to preserve `lane_index=tpo.lane_index` across checkpoint cloning and snapshot restorations.
- Updated `StateRepository.compute_state_digest` to include `"lane_index": tpo.lane_index` in `tpo_list` hashing entries, ensuring lane assignments are strictly hashed into deterministic state digests.
- Added unit tests in `warehouse_sim/tests/test_replay_models.py` verifying `MovementLog.lane_index` persistence and `create_db_and_tables` auto-migration of legacy SQLite tables.
- Added unit test in `warehouse_sim/tests/test_state_repository.py` verifying `TransportOrder.lane_index` cloning, state digest sensitivity to lane mutations, and checkpoint restoration.

## Verification
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_config_schema.py`: 16 passed
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_replay_models.py warehouse_sim/tests/test_state_repository.py`: 14 passed
- Combined targeted run: 30 passed in 1.12s
- Zero regressions in existing config, replay, or state repository suites.

## Deviations & In-Scope Bug Fixes
- None. (Test parameter fixes in new tests: used `uow.replay.get_movement_logs` instead of non-existent `get_active_movements`, and passed `cp.id` instead of `cp.snapshot_state_id` to `restore_checkpoint_into_active`.)
