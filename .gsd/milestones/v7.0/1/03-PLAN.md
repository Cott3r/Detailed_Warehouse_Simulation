---
phase: 1
plan: 3
wave: 3
depends_on:
  - "01"
  - "02"
files_modified:
  - warehouse_sim/src/simulation/engine.py
  - warehouse_sim/tests/test_branching_checkpoints.py
  - warehouse_sim/tests/test_extended_statistics.py
autonomous: true
gap_closure: false
must_haves:
  truths:
    - "SCPEngine records TelemetrySample rows (including all 5 extended statistics) at every distinct event timestamp across TPO arrivals, repacking completions, case picks, PIO completions, wave arrivals, and scheduler ticks, plus at checkpoint boundaries."
    - "SCPEngine.create_checkpoint_at_time saves a named checkpoint at current or any historical timestamp 0 <= T <= clock.sim_time without mutating or pruning the active parent state or its history."
    - "SCPEngine.branch_from_checkpoint and SCPEngine.branch_at_time create independent branched states that can be executed forward, rewound, or restarted from genesis without affecting parent or sibling branches."
  artifacts:
    - "warehouse_sim/src/simulation/engine.py implements event-boundary telemetry sampling in handle_event, checkpoint telemetry capture, create_checkpoint_at_time, branch_from_checkpoint, and branch_at_time."
    - "warehouse_sim/tests/test_branching_checkpoints.py covers end-to-end SCPEngine historical checkpointing, branching, divergent execution, replay reconstruction, and parent preservation."
    - "warehouse_sim/tests/test_extended_statistics.py covers live SCPEngine event-boundary persistence of all 5 statistics across full material-flow lifecycles."
  key_links:
    - "SCPEngine.handle_event records TelemetrySample once per settled distinct sim_time before AUTO_SAVE_CHECKPOINT runs."
    - "SCPEngine.create_checkpoint_at_time replays an isolated temporary SCPEngine from nearest_ckpt to T, reconciles _CHECKPOINT_ID_MAP back to active state entity UUIDs (including decommissioned LUs via MovementLog), and attaches the new SimulationCheckpoint onto self.state_id."
    - "SCPEngine.branch_from_checkpoint and branch_at_time delegate to StateRepository.branch_from_checkpoint so branched SCPEngine instances resume cleanly from T."
---

# Plan 1.3: SCPEngine Event-Boundary Statistics, Historical Checkpointing & Branching

## Objective
Integrate event-boundary `TelemetrySample` recording and non-destructive historical checkpointing & branching into `SCPEngine` (`warehouse_sim/src/simulation/engine.py`), and verify end-to-end branching, divergent forward simulation, historical snapshot reconstruction, and extended statistics persistence across full material-flow simulations.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/ROADMAP.md`
- `.gsd/phases/1/RESEARCH.md`
- `warehouse_sim/src/simulation/engine.py`
- `warehouse_sim/src/database.py`
- `warehouse_sim/src/simulation/recorder.py`

## Tasks

<task type="auto">
  <name>Record TelemetrySample at every distinct event timestamp and checkpoint boundary in SCPEngine</name>
  <files>
    warehouse_sim/src/simulation/engine.py
  </files>
  <action>
    Update `SCPEngine` so extended statistics are persisted whenever simulation state advances through discrete events or manual/auto checkpoints, without duplicate writes at identical timestamps.

    Steps:
    1. In `SCPEngine._handle_scheduler_tick` (`warehouse_sim/src/simulation/engine.py`):
       - Remove the standalone `self.recorder.record_telemetry_sample(uow, state, event.sim_time)` call from `_handle_scheduler_tick` (or move responsibility cleanly to `handle_event` so every non-auto-checkpoint event settles at `event.sim_time` before recording once).
       - Note: verify `test_simulation_engine.py::test_recurring_events_scheduler_tick` still passes (it only asserts `SCHEDULER_TICK` scheduling and `TPO_ARRIVAL` events).
    2. In `SCPEngine.handle_event(self, event: SimEvent, uow: UnitOfWork)`:
       - After dispatching `event` to its handler, if `event.event_type != EventType.AUTO_SAVE_CHECKPOINT`:
         ```python
         has_more_at_same_time = bool(
             self.events
             and round(self.events[0].sim_time, 6) == round(event.sim_time, 6)
             and self.events[0].event_type != EventType.AUTO_SAVE_CHECKPOINT
         )
         if not has_more_at_same_time:
             state = uow.states.get_by_id(self.state_id)
             if state is not None:
                 self.recorder.record_telemetry_sample(uow, state, event.sim_time)
         ```
         This ensures all simultaneous events at `event.sim_time` (for example `PIO_CASE_PICKED` followed immediately by `PIO_COMPLETE` at priority 25) settle before one `TelemetrySample` is recorded at that timestamp, and before any `AUTO_SAVE_CHECKPOINT` (priority 90) runs.
    3. In `SCPEngine._create_checkpoint_in_uow`:
       - Before calling `uow.states.create_checkpoint(...)`, check `uow.replay.get_telemetry_sample_at(self.state_id, state.sim_time)`; if `None`, call `self.recorder.record_telemetry_sample(uow, state, state.sim_time)`. This guarantees checkpoints saved between event timestamps still have an exact `TelemetrySample` at the checkpoint timestamp while avoiding overwriting existing samples unnecessarily.

    AVOID: Recording telemetry inside `AUTO_SAVE_CHECKPOINT` or while another non-checkpoint event at the exact same `sim_time` is still queued on `self.events`, which would capture transient mid-timestamp station/case states.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_engine_recorder_integration.py warehouse_sim/tests/test_simulation_engine.py -q
  </verify>
  <done>
    `test_engine_recorder_integration.py` and `test_simulation_engine.py` pass cleanly, and `TelemetrySample` rows are recorded at every distinct event timestamp and checkpoint boundary.
  </done>
</task>

<task type="auto">
  <name>Implement create_checkpoint_at_time, branch_from_checkpoint, and branch_at_time on SCPEngine</name>
  <files>
    warehouse_sim/src/simulation/engine.py
  </files>
  <action>
    Implement non-destructive historical checkpoint creation and branching methods on `SCPEngine`, keeping `self.state_id` and its timeline 100% intact.

    Steps:
    1. Add `SCPEngine.create_checkpoint_at_time(self, checkpoint_name: str, target_sim_time: Optional[float] = None, checkpoint_type: CheckpointType = CheckpointType.MANUAL) -> SimulationCheckpoint`:
       - If `target_sim_time is None`, delegate to `self.create_checkpoint(checkpoint_name, checkpoint_type)`.
       - Quantize `T = round(float(target_sim_time), 6)` and `now = round(float(self.clock.sim_time), 6)`.
       - If `T < 0.0 or T > now`: raise `InvalidRewindTargetError(f"Target sim_time {T} is out of bounds [0.0, {now}]")`.
       - If `T == now`: return `self.create_checkpoint(checkpoint_name, checkpoint_type)`.
       - Otherwise (`0.0 <= T < now`, historical timestamp), execute in discrete UoW steps (NEVER holding an outer SQLite write transaction while `temp_engine` runs):
         - **UoW 1**: Look up `nearest_ckpt = uow.states.find_nearest_checkpoint_before(self.state_id, T)`. If `None`, raise `InvalidRewindTargetError(f"No checkpoint found <= {T}")`.
           - **Exact hit (`round(nearest_ckpt.sim_time, 6) == T`)**:
             Clone `nearest_ckpt.snapshot_state_id` via `uow.states.clone_snapshot_for_checkpoint(nearest_ckpt.snapshot_state_id, f"{checkpoint_name}_snapshot")`, create `SimulationCheckpoint(active_state_id=self.state_id, snapshot_state_id=new_snap.id, parent_checkpoint_id=nearest_ckpt.id, checkpoint_name=checkpoint_name, checkpoint_type=checkpoint_type, sim_time=T, event_seq_at_snapshot=new_snap.next_event_seq, state_digest=nearest_ckpt.state_digest)`, ensure a `TelemetrySample` exists at `T` on `self.state_id` if missing, and return.
           - **Intermediate (`round(nearest_ckpt.sim_time, 6) < T`)**:
             Call `temp_state_id, snap_to_temp_map, nearest_rev_map = uow.states.prepare_temp_state_from_checkpoint(nearest_ckpt.id, f"{checkpoint_name}_temp")` and commit UoW 1.
         - **Outside UoW (wrapped in `try ... except:` cleanup that deletes `temp_state_id` on error)**:
           Instantiate `temp_engine = SCPEngine(temp_state_id, self.config, self.db, auto_generate_pios=self._explicit_auto_generate_override)` and run `temp_engine.run_slice(T)`.
         - **UoW 2**:
           - Ensure `TelemetrySample` at `T` exists on `self.state_id`: if `uow.replay.get_telemetry_sample_at(self.state_id, T)` is `None`, look up or record `temp_state`'s sample at `T` (`self.recorder.record_telemetry_sample(uow, temp_state, T)`) and persist a matching `TelemetrySample` onto `self.state_id`.
           - Call `ckpt = uow.states.finalize_temp_state_as_checkpoint(active_state_id=self.state_id, temp_state_id=temp_state_id, checkpoint_name=checkpoint_name, checkpoint_type=checkpoint_type, parent_checkpoint_id=nearest_ckpt_id, snap_to_temp_map=snap_to_temp_map, snap_reverse_map=nearest_rev_map)`.
           - If `checkpoint_type == CheckpointType.AUTO`, call `self._prune_auto_checkpoints(uow)`.
           - Return `ckpt`.
    2. Add `SCPEngine.branch_from_checkpoint(self, checkpoint_id: UUID, new_state_name: Optional[str] = None) -> SimulationState`:
       - Opens `with self.db.unit_of_work() as uow:` and returns `uow.states.branch_from_checkpoint(checkpoint_id, new_state_name)`.
    3. Add `SCPEngine.branch_at_time(self, target_sim_time: float, new_state_name: Optional[str] = None, checkpoint_name: Optional[str] = None) -> SimulationState`:
       - Quantizes `T = round(float(target_sim_time), 6)`.
       - If `checkpoint_name is None`, check if `self.state_id` already has a checkpoint at `round(c.sim_time, 6) == T`; if so, reuse that checkpoint. Otherwise (or whenever `checkpoint_name` is explicitly supplied), create a checkpoint at `T` via `self.create_checkpoint_at_time(checkpoint_name or f"BRANCH_POINT_{T:.1f}s", target_sim_time=T, checkpoint_type=CheckpointType.MANUAL)`.
       - Calls and returns `self.branch_from_checkpoint(ckpt.id, new_state_name=new_state_name)`.

    AVOID: Calling `self.rewind_to_time(T)` inside `create_checkpoint_at_time` or `branch_at_time`, because `rewind_to_time` mutates `self.state_id` and prunes future `MovementLog`/`TelemetrySample`/checkpoints on the parent state.
    AVOID: Keeping an open SQLite write `UnitOfWork` across `temp_engine = SCPEngine(...)` and `temp_engine.run_slice(T)`, because `SCPEngine` opens its own `UnitOfWork` sessions and file-backed SQLite would lock or miss uncommitted rows.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_engine_rewind_determinism.py warehouse_sim/tests/test_engine_recorder_integration.py -q
  </verify>
  <done>
    All rewind determinism and engine-recorder integration tests pass with zero regressions.
  </done>
</task>

<task type="auto">
  <name>Add end-to-end SCPEngine branching, historical checkpointing, and live extended statistics tests</name>
  <files>
    warehouse_sim/tests/test_branching_checkpoints.py
    warehouse_sim/tests/test_extended_statistics.py
  </files>
  <action>
    Expand `test_branching_checkpoints.py` and `test_extended_statistics.py` with end-to-end `SCPEngine` tests covering real simulation runs across multiple waves, divergent branches, and file-backed SQLite persistence.

    Steps:
    1. In `warehouse_sim/tests/test_extended_statistics.py`:
       - Add `test_engine_records_extended_statistics_across_material_flow_events(tmp_path)`:
         - Use file-backed SQLite (`tmp_path / "ext_stats.db"`), load `warehouse_sim/config/default_warehouse.yaml`, configure `initial_picking_reserve_cases = 0` on items and `scheduler_tick_interval_sim_s = 30.0`, `order_arrival_interval_s = 60.0` so material-flow events occur between ticks.
         - Run `engine.run_slice(300.0)` and query `TelemetrySample` rows and `MovementRecorder().get_timeline_response(uow, state_id)`.
         - Assert samples exist at intermediate material-flow timestamps (not solely multiples of `30.0`).
         - Assert `max(s.active_repacking_stations) >= 1`, `max(s.active_tpos) >= 1`, `max(s.active_picking_stations) >= 1`.
         - Assert `high_bay_pallets_total == sum(high_bay_pallets_by_item.values())` and `scp_reserve_cases_total == sum(scp_reserve_cases_by_item.values())` across every sample and `TimelinePoint`, and verify High Bay pallets decrease when pallets enter repacking while SCP Reserve cases rise during depalletization and fall during picking.
    2. In `warehouse_sim/tests/test_branching_checkpoints.py`:
       - Add `test_engine_create_checkpoint_at_historical_time_preserves_parent_state(tmp_path)`:
         - Use file-backed SQLite, run `engine.run_slice(240.0)`, capture parent `state_digest`, `sim_time`, `MovementLog` count, `TelemetrySample` count, and checkpoint list.
         - Call `hist_ckpt = engine.create_checkpoint_at_time("hist_t95", target_sim_time=95.0)` (intermediate timestamp between auto checkpoints).
         - Assert parent `engine.clock.sim_time == 240.0`, parent `state_digest`, `MovementLog`s, `TelemetrySample`s (>95.0 preserved!), and future checkpoints are 100% unchanged, and a `TelemetrySample` exists at `t = 95.0`.
         - Also verify `InvalidRewindTargetError` on `target_sim_time < 0` or `> 240.0`.
       - Add `test_engine_branch_and_diverge_with_independent_history_and_rewind(tmp_path)`:
         - Run parent `engine` to `t = 240.0`, call `branch_state = engine.branch_at_time(95.0, new_state_name="divergent_branch", checkpoint_name="branch_pt_95")`.
         - Create `branch_engine = SCPEngine(branch_state.id, config, db)` (starts at `t = 95.0`), mutate `branch_engine.update_pio_config(...)` (e.g., shorter `order_arrival_interval_s` or exact wave), and run `branch_engine.run_slice(220.0)`.
         - Assert parent `state_digest` at `t = 240.0` is untouched, while `branch_engine` diverges cleanly with valid `MovementRecorder.reconstruct_snapshot_at` and `get_timeline_response` at `t = 50.0`, `t = 95.0`, and `t = 220.0`.
         - Verify `branch_engine.rewind_to_time(50.0)` and `branch_engine.restart_from_genesis()` succeed without affecting the parent state.
       - Add `test_engine_branch_unmodified_matches_parent_digest_and_stats(tmp_path)`:
         - Run parent `engine` to `t = 120.0`, save checkpoint at `120.0`, branch to `branch_state`, advance BOTH parent and branch to `t = 240.0` with identical config, and assert `compute_state_digest(parent.id) == compute_state_digest(branch_state.id)` and identical extended statistics at `t = 240.0`.

    AVOID: Using `sqlite:///:memory:` for multi-engine historical replay tests where file-backed SQLite (`tmp_path`) exercises realistic WAL/UnitOfWork concurrency and persistence boundaries.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_branching_checkpoints.py warehouse_sim/tests/test_extended_statistics.py warehouse_sim/tests/test_engine_rewind_determinism.py warehouse_sim/tests/test_engine_recorder_integration.py warehouse_sim/tests/test_state_repository.py warehouse_sim/tests/test_recorder.py warehouse_sim/tests/test_models.py warehouse_sim/tests/test_replay_models.py -q
  </verify>
  <done>
    All Phase 1 tests and targeted regression test suites pass completely with zero failures or skipped assertions.
  </done>
</task>

</tasks>

## Must-Haves
After all tasks complete, verify:
- [ ] `SCPEngine` persists extended `TelemetrySample` rows at every distinct event timestamp and checkpoint boundary.
- [ ] `SCPEngine.create_checkpoint_at_time` supports creating checkpoints at any `0 <= T <= clock.sim_time` without mutating or pruning the active parent state.
- [ ] `SCPEngine.branch_from_checkpoint` and `SCPEngine.branch_at_time` produce isolated, self-contained branched states with full replay/statistics continuity and deterministic parity.

## Success Criteria
- [ ] All tasks verified passing via targeted `pytest` runs.
- [ ] Must-haves confirmed.
- [ ] Zero regressions in `test_engine_rewind_determinism.py`, `test_engine_recorder_integration.py`, `test_simulation_engine.py`, `test_state_repository.py`, `test_recorder.py`, `test_models.py`, and `test_replay_models.py`.
