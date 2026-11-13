# Plan 3.03: SCP Engine Discrete-Event Simulation Core & Material Flow Loop — Summary

## Plan Metadata
- **Phase**: 3
- **Plan**: 03
- **Wave**: 3
- **Status**: Complete

## Key Accomplishments
1. **Priority Min-Heap & Discrete-Event Core**:
   - Implemented `SCPEngine` in `warehouse_sim/src/simulation/engine.py` coordinating an in-memory priority min-heap ordered strictly by `(sim_time, priority, sequence_id)`.
   - Reconstituted discrete simulation events from `SimulationEventRecord` upon engine initialization while strictly filtering to valid `EventType` instances.
   - Implemented `schedule_event`, `peek_event`, and `pop_event` with microsecond-quantized virtual timestamps.

2. **Audit-Preserving Database Synchronization**:
   - Implemented `_sync_heap_to_db` conforming to Phase 3 Decision 5: deletes only pending `EventType` rows belonging to `self.state_id` while strictly preserving persistent audit logs such as `"PIO_BATCH_GENERATED"` and snapshot mapping markers like `"_CHECKPOINT_ID_MAP"`.

3. **Recurring Event Loops**:
   - Implemented `_handle_pio_wave_arrival`: sets state virtual time, restores generator PRNG state, invokes `PickingOrderGenerator.generate_and_persist()`, re-synchronizes the engine PRNG, and automatically schedules the next wave arrival at `+order_arrival_interval_s`.
   - Implemented `_handle_scheduler_tick`: evaluates demand and capacity via `SCPScheduler.schedule_tick()`, schedules arrival events for all newly dispatched `TransportOrder`s, and schedules the next tick at `+scheduler_tick_interval_sim_s`.
   - Implemented `_handle_auto_save_checkpoint`: persists pending heap state and snapshots periodic simulation state.

4. **Complete Discrete Material Flow Loop**:
   - `_handle_tpo_arrival`: completes transport orders and routes loading units to target zones:
     - Repacking Station: initiates `IN_PROGRESS` repacking order and schedules first layer depalletization.
     - `PICKING_RESERVE`: increments stored tray count and decrements reserved inbound count.
     - `HIGH_BAY_RESERVE`: places returned partial pallets back into high bay storage.
     - Picking Station: schedules case picking for assigned picking order.
     - `SHIPPING_BUFFER`: places completed outbound pallets into buffer storage.
   - `_handle_rpo_layer_complete`: depalletizes source pallets layer-by-layer into single-case `TRAY` loading units dispatched to `PICKING_RESERVE`; cleanly deletes emptied source pallets without orphans or dispatches partial pallet returns back to `HIGH_BAY_RESERVE`.
   - `_handle_pio_case_picked`: consumes single-case trays, deletes empty trays, updates line/order pick progress, and dispatches the next allocated tray from `PICKING_RESERVE` in sequence order.
   - `_handle_pio_complete`: finalizes `PickingOrder`, frees the robot picking station, generates completed outbound pallet loading unit with child items, and dispatches it to `SHIPPING_BUFFER`.
   - `run_slice(target_sim_time)`: advances virtual time slice-by-slice, processing all events in min-heap order, synchronizing heap and PRNG state, and returning `EngineBatchSummary`.

5. **Schema Compatibility**:
   - Updated `TransportOrder.lu_id` with `ondelete="SET NULL"` so that decommissioned source pallets and consumed single-case trays can be cleanly deleted without foreign key violations while preserving full transport order audit history.

## Verification
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_simulation_engine.py -v`: 8/8 tests pass.
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/ -v`: 71/71 tests pass across the entire repository with 0 failures.

## Commits Landed
- `f193d48`: `feat(phase-3): implement SCPEngine core heap, DB synchronization, PRNG syncing, and recurring event triggers`
- `8b48491`: `feat(phase-3): implement material flow handlers and run_slice execution loop in SCPEngine`
