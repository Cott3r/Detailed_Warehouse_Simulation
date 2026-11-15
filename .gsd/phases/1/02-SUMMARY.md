# Phase 1 Plan 02: Parallel Lane Allocation, Deterministic Queuing & Release in SCPEngine and MovementRecorder Summary

## Execution Overview
- **Phase**: 1 (`Warehouse Config & Parallel Corridor Lane Logic`)
- **Plan**: `02-PLAN.md` (Wave 2)
- **Status**: Completed successfully
- **Commits**:
  - `497432a`: `feat(phase-1): parallel lane allocation, queuing, and release logic in SCPEngine`
  - `200f343`: `feat(phase-1): MovementRecorder lane_index logging, snapshot reconstruction, and queue depth`

## Changes Summary

### Task 1: Implement parallel lane allocation, queuing, and release logic in SCPEngine
- Added `_get_corridor_capacity` helper in `SCPEngine` returning `corridor_b_paths` for Corridor B, `corridor_c_paths` for Corridor C, and 1,000,000 (unconstrained) for Corridors A and D.
- Added `_resolve_tpo_corridor_id` and `_get_occupied_lanes` to query active `IN_PROGRESS` transport orders and extract currently occupied lane indices in the target corridor.
- Added `_dispatch_or_queue_corridor_tpo` helper:
  - If a free lane exists (`free_lanes = [i for i in range(capacity) if i not in occupied]`):
    - Sets `tpo.lane_index = min(free_lanes)`, `status = OrderStatus.IN_PROGRESS`, `start_time = sim_time`, `arrival_time = round(sim_time + transit_duration_s, 6)`.
    - Clears LU station/area, sets `lu.in_transit_tpo_id = tpo.id`.
    - Calls `record_lu_transit_start` with `lane_index=tpo.lane_index`.
    - Schedules `TPO_ARRIVAL` event at `arrival_time`.
    - Returns `True`.
  - Else (all lanes occupied):
    - Sets `tpo.status = OrderStatus.WAITING_FOR_TRANSPORT`, `lane_index = None`, `start_time = None`, `arrival_time = None`.
    - Keeps LU at current station (Corridor B) or in `PICKING_RESERVE` (Corridor C) with `in_transit_tpo_id = tpo.id`.
    - Does NOT record transit start or schedule `TPO_ARRIVAL`.
    - Returns `False`.
- Updated `_handle_rpo_layer_complete` to create single-case tray TPOs with `status = OrderStatus.PLANNED`, call `_dispatch_or_queue_corridor_tpo` for Corridor B, and record `record_lu_station_enter` when queued.
- Updated `_handle_scheduler_tick` to dispatch or queue TPOs and restore `picking_reserve.current_units_count` when queued.
- Updated `_handle_pio_case_picked` to call `_dispatch_or_queue_corridor_tpo` for Corridor C and decrement reserve count only when dispatched.
- Updated `_handle_tpo_arrival` to release the arriving TPO's lane, query queued TPOs (`status == OrderStatus.WAITING_FOR_TRANSPORT`), sort deterministically by `(release_time, priority, tpo_number)`, and dispatch queued TPOs into freed lanes immediately.
- Added unit and integration tests in `warehouse_sim/tests/test_simulation_engine.py`:
  - `test_corridor_b_parallel_lane_allocation_and_queuing`: verifies 4-case layer with 2 paths dispatches 2 TPOs on lanes {0, 1} and queues 2 TPOs as `WAITING_FOR_TRANSPORT`, then promotes next queued TPO onto freed lane on arrival.
  - `test_corridor_c_parallel_lane_allocation_and_fifo_release`: verifies Corridor C with capacity 1 enforces sequential lane usage and dispatches queued TPOs in strict deterministic FIFO release_time order.

### Task 2: Update MovementRecorder for lane_index logging, snapshot reconstruction, and queue depth
- Extended `InTransitLU` Pydantic model with `lane_index: Optional[int] = Field(default=None, description="Corridor lane index (0-indexed)")`.
- Extended `record_lu_transit_start` with `lane_index: Optional[int] = None`, populating `MovementLog.lane_index`.
- Updated `reconstruct_snapshot_at` when building `InTransitLU` objects to populate `lane_index=ml.lane_index`.
- Added `get_corridor_queued_count(uow, state_id, corridor_id, target_sim_time=None)` to count queued orders both in real-time (`status == OrderStatus.WAITING_FOR_TRANSPORT`) and historically at target simulation timestamps.
- Added unit tests in `warehouse_sim/tests/test_recorder.py`:
  - `test_record_lu_transit_start_and_snapshot_lane_index`: verifies `record_lu_transit_start` writes `lane_index` and `reconstruct_snapshot_at` populates `lane_index` on `InTransitLU`.
  - `test_get_corridor_queued_count`: verifies accurate live and historical queue counts.
  - `test_rewind_pruning_preserves_lane_index`: verifies `prune_after_rewind` reopens spanning intervals while preserving `lane_index`.
- Added integration test in `warehouse_sim/tests/test_engine_recorder_integration.py`:
  - `test_engine_lane_recording_and_snapshot_reconstruction`: verifies end-to-end engine execution records `lane_index` on `MovementLog` rows within `[0, corridor_b_paths)` and snapshot reconstruction preserves lane index integrity.

## Verification
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_simulation_engine.py`: 10 passed in 9.33s
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_recorder.py warehouse_sim/tests/test_engine_recorder_integration.py`: 15 passed in 8.45s
- Combined targeted run: 25 passed in 17.23s
- Zero regressions across simulation engine, recorder, and engine-recorder integration suites.

## Deviations & In-Scope Bug Fixes
- None.
