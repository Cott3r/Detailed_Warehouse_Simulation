---
phase: 1
plan: 4
wave: 4
depends_on:
  - "03-PLAN"
files_modified:
  - warehouse_sim/src/services/sim_service.py
  - warehouse_sim/tests/test_sim_service_recorder.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "SimulationManager exposes get_snapshot(state_id, sim_time, mode) and get_timeline(state_id, max_points) returning validated Pydantic DTOs"
    - "SimulationManager maintains an in-memory cached WarehouseSnapshotPayload updated on step, batch runs, and state control operations"
    - "SimulationManager.trigger_pio_batch supports runtime parameter overrides (avg_items_needed, simultaneous_items_picked, avg_cases_per_item) and immediately recomputes state.hours_of_supply"
    - "All replay test modules pass with zero regressions in existing engine, bootstrap, and rewind determinism suites"
  artifacts:
    - "warehouse_sim/src/services/sim_service.py"
    - "warehouse_sim/tests/test_sim_service_recorder.py"
---

# Plan 1.4: Service Facade Extensions, PIO Overrides & E2E Verification

<objective>
Extend `SimulationManager` in `warehouse_sim/src/services/sim_service.py` to expose snapshot and timeline accessors, cache live snapshots for downstream broadcaster consumers, support runtime parameter overrides in `trigger_pio_batch()`, and conduct comprehensive verification across all Phase 1 and regression test suites.
</objective>

<context>
Load for context:
- .gsd/SPEC.md
- .gsd/ROADMAP.md
- .gsd/phases/1/RESEARCH.md
- Documentation/06_Historical_Replay_and_FastAPI_Backend.md
- warehouse_sim/src/services/sim_service.py
- warehouse_sim/src/simulation/recorder.py
</context>

<tasks>

<task type="auto">
  <name>Extend SimulationManager with snapshot, timeline, and runtime PIO overrides</name>
  <files>warehouse_sim/src/services/sim_service.py</files>
  <action>
    Update `warehouse_sim/src/services/sim_service.py`:
    1. In `SimulationManager.__init__()`:
       - Instantiate `self.recorder = MovementRecorder()`.
       - Initialize `self._cached_snapshot: Optional[WarehouseSnapshotPayload] = None`.
    2. Add snapshot accessor methods:
       - `get_snapshot(self, state_id: Optional[UUID] = None, sim_time: Optional[float] = None, mode: Literal["LIVE", "REPLAY"] = "LIVE") -> WarehouseSnapshotPayload`:
         - When `state_id` is None or `self._active_state_id`, and `sim_time` is None and `mode == "LIVE"`: return `self._cached_snapshot` if valid.
         - Otherwise, query `uow` and invoke `self.recorder.reconstruct_snapshot_at(uow, target_state_id, target_sim_time, mode=mode)`.
       - `get_timeline(self, state_id: Optional[UUID] = None, max_points: int = 500) -> TimelineResponse`:
         - Query `uow` and invoke `self.recorder.get_timeline_response(uow, target_state_id, max_points=max_points)`.
    3. Update `_cached_snapshot` maintenance:
       - Whenever `_build_metrics_snapshot_in_uow` is called (in `create_state`, `resume_state`, `step`, `pause`, `revert_to_checkpoint`, `rewind_to_time`, `restart_state`, and `_run_loop`), also update `self._cached_snapshot = self.recorder.reconstruct_snapshot_at(uow, st.id, st.sim_time, mode="LIVE")`.
    4. Extend `trigger_pio_batch()` signature and logic (lines 753-779):
       - `def trigger_pio_batch(self, count: Optional[int] = None, avg_items_needed: Optional[float] = None, simultaneous_items_picked: Optional[int] = None, avg_cases_per_item: Optional[float] = None) -> list[PickingOrder]:`
       - If any override is provided: construct updated `PIOGeneratorConfig` via `self._config.pio_generator.model_copy(update=...)` and temporary `WarehouseConfig` via `self._config.model_copy(update={"pio_generator": overridden_pio_cfg})`.
       - Generate and persist PIOs with the overridden generator.
       - Immediately recompute `st.hours_of_supply = self._engine.scheduler.calculate_hours_of_supply(uow, self._active_state_id, self._config, st.sim_time)`.
       - Update `_cached_metrics` and `_cached_snapshot`.
       - Return generated orders list.

    AVOID: Breaking existing callers of `trigger_pio_batch(count=...)` that pass only `count` or no arguments.
    USE: Optional keyword arguments with default `None`.
  </action>
  <verify>warehouse_sim/.venv/bin/python -c "from warehouse_sim.src.services.sim_service import SimulationManager; print('SimulationManager imports cleanly with recorder methods')"</verify>
  <done>SimulationManager exposes get_snapshot, get_timeline, and extended trigger_pio_batch.</done>
</task>

<task type="auto">
  <name>Implement service-level integration tests for snapshot, timeline, and PIO overrides</name>
  <files>warehouse_sim/tests/test_sim_service_recorder.py</files>
  <action>
    Create `warehouse_sim/tests/test_sim_service_recorder.py` testing:
    1. `test_simulation_manager_get_snapshot_live_and_replay`: Start a state in `SimulationManager`, advance by stepping, retrieve live snapshot from cache, and retrieve replay snapshot at historical timestamp. Verify zones, stations, and corridor payload integrity.
    2. `test_simulation_manager_get_timeline`: Advance simulation through multiple ticks and verify `get_timeline()` returns valid `TimelineResponse` with series data, bounds, and checkpoint event markers.
    3. `test_trigger_pio_batch_runtime_overrides`: Call `trigger_pio_batch(count=10, avg_items_needed=6.0, simultaneous_items_picked=4)` and verify that 10 new PIOs are persisted and `st.hours_of_supply` updates immediately on the subsequent snapshot.
    4. `test_simulation_manager_rewind_updates_snapshot`: Step simulation forward, rewind to earlier timestamp via `mgr.rewind_to_time(earlier_t)`, and assert snapshot at earlier time matches active state.
  </action>
  <verify>warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_sim_service_recorder.py -v</verify>
  <done>All tests in test_sim_service_recorder.py pass with 100% green assertions.</done>
</task>

<task type="auto">
  <name>Run targeted verification suite confirming determinism and zero regressions</name>
  <files>warehouse_sim/tests/test_sim_service_recorder.py</files>
  <action>
    Run targeted pytest verification suite covering all replay modules and critical engine/bootstrap regression suites:
    1. `warehouse_sim/tests/test_replay_models.py`
    2. `warehouse_sim/tests/test_recorder.py`
    3. `warehouse_sim/tests/test_engine_recorder_integration.py`
    4. `warehouse_sim/tests/test_sim_service_recorder.py`
    5. `warehouse_sim/tests/test_simulation_bootstrap.py`
    6. `warehouse_sim/tests/test_engine_rewind_determinism.py`
    7. `warehouse_sim/tests/test_models.py`

    Confirm all targeted test files execute and pass 100% cleanly without broken assertions, foreign key conflicts, or altered state digests.
  </action>
  <verify>warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_replay_models.py warehouse_sim/tests/test_recorder.py warehouse_sim/tests/test_engine_recorder_integration.py warehouse_sim/tests/test_sim_service_recorder.py warehouse_sim/tests/test_simulation_bootstrap.py warehouse_sim/tests/test_engine_rewind_determinism.py -v</verify>
  <done>All targeted test suites pass with 0 failures and 0 regressions.</done>
</task>

</tasks>

<verification>
After all tasks, verify:
- [ ] `SimulationManager.get_snapshot()` and `get_timeline()` return validated DTO payloads
- [ ] `trigger_pio_batch()` runtime overrides immediately update demand and hours of supply
- [ ] Targeted regression suite confirms determinism and zero regressions
</verification>

<success_criteria>
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] Complete Phase 1 test suite passes cleanly
</success_criteria>
