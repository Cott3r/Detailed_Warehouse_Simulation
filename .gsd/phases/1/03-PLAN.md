---
phase: 1
plan: 3
wave: 3
depends_on:
  - "02-PLAN"
files_modified:
  - warehouse_sim/src/simulation/bootstrap.py
  - warehouse_sim/src/simulation/engine.py
  - warehouse_sim/tests/test_engine_recorder_integration.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "StateBootstrapper records initial IN_STORAGE intervals at enter_sim_time=0.0 and initial TelemetrySample at sim_time=0.0 using uuid4() without altering next_entity_seq or PRNG state"
    - "SCPEngine records transit start for all dispatched TPOs in _handle_scheduler_tick and samples telemetry at each tick"
    - "SCPEngine records station arrival, storage placement, depalletization, case picking, and outbound shipping in respective event handlers"
    - "revert_to_checkpoint, restart_from_genesis, and rewind_to_time call prune_after_rewind BEFORE replaying events"
    - "All existing rewind and bootstrap determinism tests (test_engine_rewind_determinism.py, test_simulation_bootstrap.py) pass with identical state digests"
  artifacts:
    - "warehouse_sim/src/simulation/bootstrap.py"
    - "warehouse_sim/src/simulation/engine.py"
    - "warehouse_sim/tests/test_engine_recorder_integration.py"
---

# Plan 1.3: Simulation Engine & Bootstrapper Integration

<objective>
Integrate `MovementRecorder` with `StateBootstrapper` and `SCPEngine`, ensuring all inventory seeding, discrete event transitions, periodic telemetry samples, and rewind/restart operations automatically update `MovementLog` and `TelemetrySample` tables while keeping engine determinism 100% intact.
</objective>

<context>
Load for context:
- .gsd/SPEC.md
- .gsd/ROADMAP.md
- .gsd/phases/1/RESEARCH.md
- Documentation/06_Historical_Replay_and_FastAPI_Backend.md
- warehouse_sim/src/simulation/bootstrap.py
- warehouse_sim/src/simulation/engine.py
- warehouse_sim/src/simulation/recorder.py
</context>

<tasks>

<task type="auto">
  <name>Wire initial storage intervals and telemetry sampling into StateBootstrapper</name>
  <files>
    warehouse_sim/src/simulation/bootstrap.py
    warehouse_sim/src/simulation/engine.py
  </files>
  <action>
    Update `warehouse_sim/src/simulation/bootstrap.py` and `warehouse_sim/src/simulation/engine.py`:
    1. In `StateBootstrapper.initialize_state_from_config()`:
       - Instantiate `recorder = MovementRecorder()`.
       - When seeding initial pallets in `HIGH_BAY_RESERVE` (around line 309), invoke `recorder.record_lu_storage_enter(uow, lu, StorageAreaType.HIGH_BAY_RESERVE, 0.0)`.
       - When seeding initial trays in `PICKING_RESERVE` (around line 346), invoke `recorder.record_lu_storage_enter(uow, lu, StorageAreaType.PICKING_RESERVE, 0.0)`.
       - After computing initial `hours_of_supply` and before creating the `GENESIS` checkpoint (around line 418), invoke `recorder.record_telemetry_sample(uow, state, 0.0)`.
    2. In `SCPEngine.__init__()` and `_rebuild_in_memory_state()` (`engine.py`):
       - Instantiate `self.recorder = MovementRecorder()` on `SCPEngine`.
       - In `_rebuild_in_memory_state(state, uow)`: If `state.sim_time == 0.0` and no `MovementLog` rows exist yet for `self.state_id` (e.g. state initialized without bootstrapper in a test), seed initial `MovementLog` rows idempotently from current `LoadingUnit` rows.

    AVOID: Using `uow.states.generate_deterministic_id(state, ...)` when recording bootstrap intervals or telemetry. Always use `uuid4()`.
    USE: Direct calls to `MovementRecorder` methods so `state.next_entity_seq`, `state.next_event_seq`, and `state.rng_state_json` are completely untouched.
  </action>
  <verify>warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_simulation_bootstrap.py -v</verify>
  <done>All bootstrap tests pass with exact deterministic digest matching.</done>
</task>

<task type="auto">
  <name>Wire MovementRecorder hooks into SCPEngine event lifecycle and rewind mechanics</name>
  <files>warehouse_sim/src/simulation/engine.py</files>
  <action>
    Wire `self.recorder` hooks into `SCPEngine` (`warehouse_sim/src/simulation/engine.py`):
    1. In `_handle_scheduler_tick` (lines 191-209):
       - For each dispatched `tpo_id` in `report.dispatched_tpos`: fetch `lu = uow.session.get(LoadingUnit, tpo.lu_id)`, determine `corridor_id` via `self.recorder.resolve_corridor_id(tpo.source_zone, tpo.target_zone)`, and invoke `self.recorder.record_lu_transit_start(uow, lu, tpo, corridor_id, event.sim_time, arrival_time)`.
       - Record tick telemetry: invoke `self.recorder.record_telemetry_sample(uow, state, event.sim_time)`.
    2. In `_handle_tpo_arrival` (lines 248-367):
       - Case 1 (Repacking station arrival): invoke `self.recorder.record_lu_station_enter(uow, pallet, station, rpo.rpo_number if rpo else tpo.tpo_number, event.sim_time)`.
       - Case 2 (`PICKING_RESERVE` arrival): invoke `self.recorder.record_lu_storage_enter(uow, tray, StorageAreaType.PICKING_RESERVE, event.sim_time, order_number=rpo.rpo_number if rpo else None)`.
       - Case 3 (`HIGH_BAY_RESERVE` return arrival): invoke `self.recorder.record_lu_storage_enter(uow, pallet, StorageAreaType.HIGH_BAY_RESERVE, event.sim_time, order_number=rpo.rpo_number if rpo else None)`.
       - Case 4 (Picking station arrival): invoke `self.recorder.record_lu_station_enter(uow, tray, station, pio.pio_number if pio else tpo.tpo_number, event.sim_time)`.
       - Case 5 (`SHIPPING_BUFFER` arrival): invoke `self.recorder.record_lu_storage_enter(uow, outbound_pallet, StorageAreaType.SHIPPING_BUFFER, event.sim_time, order_number=pio.pio_number if pio else None)`.
    3. In `_handle_rpo_layer_complete` (lines 368-546):
       - Trays created and dispatched to Corridor B: invoke `self.recorder.record_lu_transit_start(uow, tray, tpo, CorridorId.CORRIDOR_B, event.sim_time, arrival_time)`.
       - Empty source pallet decommissioned: invoke `self.recorder.record_lu_decommissioned(uow, source_pallet.id, event.sim_time)` BEFORE `uow.session.delete(source_pallet)`.
       - Partial source pallet returning on Corridor A Return: invoke `self.recorder.record_lu_transit_start(uow, source_pallet, tpo, CorridorId.CORRIDOR_A_RETURN, event.sim_time, arrival_time)`.
    4. In `_handle_pio_case_picked` (lines 547-684):
       - Consumed tray decommissioned: invoke `self.recorder.record_lu_decommissioned(uow, tray.id, event.sim_time)` BEFORE `uow.session.delete(tray)`.
       - Next tray dispatched to Corridor C: invoke `self.recorder.record_lu_transit_start(uow, chosen_tray, tpo, CorridorId.CORRIDOR_C, event.sim_time, arrival_time)`.
    5. In `_handle_pio_complete` (lines 685-788):
       - Outbound pallet dispatched on Corridor D: invoke `self.recorder.record_lu_transit_start(uow, outbound_lu, tpo, CorridorId.CORRIDOR_D, event.sim_time, arrival_time)`.
    6. Rewind and Restart methods (lines 930-995):
       - In `revert_to_checkpoint(checkpoint_id)`: after `restore_checkpoint_into_active(...)`, invoke `self.recorder.prune_after_rewind(uow, self.state_id, state.sim_time)`.
       - In `restart_from_genesis()`: after `reset_to_genesis(...)`, invoke `self.recorder.prune_after_rewind(uow, self.state_id, 0.0)`.
       - In `rewind_to_time(target_sim_time)`: `revert_to_checkpoint` already prunes back to `ckpt_time`. After replaying `run_slice(target_sim_time)` from `ckpt_time` to `target_sim_time`, with `uow`: invoke `self.recorder.prune_after_rewind(uow, self.state_id, target_sim_time)` to ensure intervals spanning `target_sim_time` have `exit_sim_time = None`.

    AVOID: Pruning only after `run_slice()` re-executes events during rewind, because re-executing would duplicate movement rows in `(ckpt_time, target_sim_time]`. Always prune to `ckpt_time` inside `revert_to_checkpoint()` BEFORE `run_slice()`.
  </action>
  <verify>warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_engine_rewind_determinism.py -v</verify>
  <done>All checkpoint rewind determinism tests pass with 100% green assertions.</done>
</task>

<task type="auto">
  <name>Create integration tests for engine and recorder interaction</name>
  <files>warehouse_sim/tests/test_engine_recorder_integration.py</files>
  <action>
    Create `warehouse_sim/tests/test_engine_recorder_integration.py` testing:
    1. `test_engine_execution_records_movement_logs`: Bootstraps default warehouse, executes `engine.run_slice(120.0)`, and asserts `MovementLog` rows are created for Corridor A Forward, Repacking Station, Corridor B, and Picking Reserve.
    2. `test_engine_telemetry_samples_recorded`: Verify that `TelemetrySample` rows are recorded at every `scheduler_tick_interval_sim_s` with non-null reserve tray counts and utilization %.
    3. `test_rewind_pruning_and_replay_consistency`: Run simulation to $T=300.0$, inspect snapshot at $T=150.0$, rewind engine to $T=150.0$, and verify `MovementRecorder.reconstruct_snapshot_at(uow, state_id, 150.0)` matches the pre-rewind state at $150.0$.
    4. `test_restart_genesis_cleans_replay`: Run to $T=200.0$, call `restart_from_genesis()`, verify all `enter_sim_time > 0.0` rows are purged, and all remaining rows are `IN_STORAGE` at $0.0$.
  </action>
  <verify>warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_engine_recorder_integration.py -v</verify>
  <done>All tests in test_engine_recorder_integration.py pass with 100% green assertions.</done>
</task>

</tasks>

<verification>
After all tasks, verify:
- [ ] Discrete event executions log intervals across all zones and corridors
- [ ] Rewind cleanly prunes future records and reopens spanning intervals
- [ ] Determinism tests in `test_engine_rewind_determinism.py` and `test_simulation_bootstrap.py` pass cleanly
</verification>

<success_criteria>
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] `test_engine_recorder_integration.py` passes cleanly
</success_criteria>
