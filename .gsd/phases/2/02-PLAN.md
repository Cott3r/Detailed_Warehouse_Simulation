---
phase: 2
plan: 2
wave: 2
depends_on:
  - "01"
files_modified:
  - warehouse_sim/src/services/sim_service.py
  - warehouse_sim/tests/test_sim_service_branching.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "StateSummaryDTO exposes parent_state_id, parent_checkpoint_id, and genesis_checkpoint_id; CheckpointSummaryDTO exposes parent_checkpoint_id; WarehouseMetricsSnapshot exposes all 5 extended statistics with backward-compatible defaults."
    - "SimulationManager.resume_state rejects internal is_checkpoint_snapshot=True states with StateNotFoundError and atomically invalidates _cached_snapshot during state switches."
    - "SimulationManager supports saving manual checkpoints at live or historical sim_time (save_state / create_checkpoint), non-destructive branching from any checkpoint (branch_from_checkpoint) or timestamp (branch_at_time) with optional activation, and querying combined live/replay extended statistics (get_extended_statistics) while preserving the pause()-before-RLock deadlock invariant."
  artifacts:
    - "warehouse_sim/src/services/sim_service.py updated with lineage DTOs, extended metrics, snapshot-state guard, historical checkpointing, branching methods, and statistics query."
    - "warehouse_sim/tests/test_sim_service_branching.py verifying all new SimulationManager methods, concurrency/auto-pause invariants, and non-destructive branching."
---

# Plan 2.2: `SimulationManager` Service Facade for Lineage, Historical Checkpoints, Branching & Extended Metrics

## Objective
Extend `SimulationManager` and its service DTOs in `warehouse_sim/src/services/sim_service.py` so the service facade exposes branch lineage metadata, guards against activating internal snapshot states, creates checkpoints at either live or historical `sim_time`, performs non-destructive branching from any checkpoint or timestamp `t`, and surfaces all 5 extended statistics on `WarehouseMetricsSnapshot` and a dedicated statistics query method.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/ROADMAP.md`
- `.gsd/phases/2/RESEARCH.md`
- `warehouse_sim/src/services/sim_service.py` (lines 110-300, 345-750, 1285-1355)
- `warehouse_sim/src/simulation/engine.py` (lines 1419-1580)
- `warehouse_sim/src/database.py` (lines 1225-1340)

## Tasks

<task type="auto">
  <name>Extend service DTOs, _build_metrics_snapshot_in_uow, and resume_state snapshot/cache safety</name>
  <files>
    warehouse_sim/src/services/sim_service.py
  </files>
  <action>
    Update service DTOs, metrics builder, and state activation safety in `warehouse_sim/src/services/sim_service.py`.

    Steps:
    1. Import `ExtendedSimulationStatistics` from `warehouse_sim.src.simulation.recorder`.
    2. Add optional defaulted lineage fields to `StateSummaryDTO`:
       - `parent_state_id: Optional[UUID] = None`
       - `parent_checkpoint_id: Optional[UUID] = None`
       - `genesis_checkpoint_id: Optional[UUID] = None`
       Update `_state_to_summary_dto(state, profile_name)` to populate all three from `state`.
    3. Add optional defaulted field to `CheckpointSummaryDTO`:
       - `parent_checkpoint_id: Optional[UUID] = None`
       Update `_checkpoint_to_summary_dto(checkpoint)` to populate `parent_checkpoint_id=checkpoint.parent_checkpoint_id`.
    4. Add optional defaulted extended statistics fields to `WarehouseMetricsSnapshot`:
       - `high_bay_pallets_by_item: dict[str, int] = Field(default_factory=dict)`
       - `scp_reserve_cases_total: int = 0`
       - `scp_reserve_cases_by_item: dict[str, int] = Field(default_factory=dict)`
       - `active_repacking_stations: int = 0`
       - `active_tpos: int = 0`
       - `active_picking_stations: int = 0`
       Update `_build_metrics_snapshot_in_uow` to compute these via `self.recorder._collect_extended_telemetry_metrics(uow=uow, state=state, sim_time=state.sim_time, hb_area=hb, pr_trays=current_trays)` (parsing the two JSON maps cleanly) and pass them to `WarehouseMetricsSnapshot(...)`. Keep `get_metrics(state_id=None)` lock-free O(1) when returning `self._cached_metrics` for the active state.
    5. Define `SimulationStatisticsDTO(BaseModel)` (or `ExtendedStatisticsBundle`) in `sim_service.py` with:
       - `profile_name: str`
       - `state_id: UUID`
       - `sim_time: float`
       - `mode: Literal["LIVE", "REPLAY"]`
       - `current: ExtendedSimulationStatistics`
       - `timeline: TimelineResponse`
    6. In `resume_state(self, state_id: UUID)`:
       - Reject `state is None or state.is_checkpoint_snapshot` by raising `StateNotFoundError(f"State {state_id} not found.")` so internal checkpoint snapshot states can never be resumed as active live runs.
       - Immediately clear `self._cached_snapshot = None` and `self._cached_metrics = None` right when updating `self._active_state_id = state_id` (and do the same in `create_state`) before initializing `_engine` and rebuilding the caches, preventing any concurrent reader from observing an old snapshot paired with the new `_active_state_id`.

    AVOID: Calling `self.pause()` inside `with self._lock:` (deadlock risk with `_run_loop`).
    AVOID: Making any new DTO field required without defaults, which would break `test_dto_json_roundtrip_*` in `test_sim_service.py`.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_sim_service.py -k "TestHelperFormattingAndDTOs or test_get_metrics_o1_nonblocking or test_resume_state" -v
  </verify>
  <done>
    DTO round-trips, O(1) `get_metrics`, lineage population, extended metrics fields, and `resume_state` snapshot guard work cleanly with zero regressions.
  </done>
</task>

<task type="auto">
  <name>Add historical checkpointing, non-destructive branching, and statistics query methods to SimulationManager</name>
  <files>
    warehouse_sim/src/services/sim_service.py
  </files>
  <action>
    Implement live/historical checkpoint creation, non-destructive checkpoint/timestamp branching, and combined extended statistics queries on `SimulationManager` in `warehouse_sim/src/services/sim_service.py`.

    Steps:
    1. Extend `save_state`:
       ```python
       def save_state(
           self,
           checkpoint_name: Optional[str] = None,
           target_sim_time: Optional[float] = None,
           state_id: Optional[UUID] = None,
       ) -> CheckpointSummaryDTO:
       ```
       - Determine if targeting active state (`state_id is None or state_id == self._active_state_id`).
       - If targeting active state and `self.is_running`: call `self.pause()` **before** `with self._lock:`.
       - Inside `with self._lock:`:
         - If targeting active state: require `self._active_state_id is not None and self._engine is not None` (`StateNotFoundError`). Determine `ckpt_name = checkpoint_name or f"MANUAL-{int(target_sim_time if target_sim_time is not None else self._engine.clock.sim_time)}"`. If `target_sim_time is None`, call `self._engine.create_checkpoint(ckpt_name, CheckpointType.MANUAL)`; else call `self._engine.create_checkpoint_at_time(ckpt_name, target_sim_time=target_sim_time, checkpoint_type=CheckpointType.MANUAL)`. Refresh `_cached_metrics` and `_cached_snapshot` inside `uow`.
         - If targeting non-active `state_id`: inside `uow`, validate `st = uow.states.get_by_id(state_id)` exists and `not st.is_checkpoint_snapshot` (`StateNotFoundError`), load `prof` and `WarehouseConfig`, instantiate temporary `SCPEngine(state_id, cfg, self.db)` outside `uow` (still under `self._lock`), compute `ckpt_name = checkpoint_name or f"MANUAL-{int(target_sim_time if target_sim_time is not None else st.sim_time)}"`, and call `temp_engine.create_checkpoint_at_time(ckpt_name, target_sim_time=target_sim_time, checkpoint_type=CheckpointType.MANUAL)`.
       - Return `_checkpoint_to_summary_dto(ckpt)`.
       - Also add `create_checkpoint(...)` delegating directly to `save_state(...)` for explicit API clarity.
    2. Add `branch_from_checkpoint`:
       ```python
       def branch_from_checkpoint(
           self,
           checkpoint_id: UUID,
           new_state_name: Optional[str] = None,
           activate: bool = True,
       ) -> StateSummaryDTO:
       ```
       - If `activate and self.is_running`: call `self.pause()` **before** `with self._lock:`.
       - Inside `with self._lock:`:
         - Open `with self.db.unit_of_work() as uow:`:
           - Fetch `ckpt = uow.states.get_checkpoint(checkpoint_id)`; if `ckpt is None`, raise `CheckpointNotFoundError(f"Checkpoint {checkpoint_id} not found.")`.
           - Fetch `src_state = uow.states.get_by_id(ckpt.active_state_id)` and `prof = uow.profiles.get_by_id(src_state.profile_id) if src_state else None`; raise `StateNotFoundError` / `ProfileNotFoundError` if missing.
           - Call `branched = uow.states.branch_from_checkpoint(checkpoint_id, new_state_name=new_state_name)`.
           - Capture `branched_id = branched.id`, `profile_name = prof.profile_name`.
         - If `activate`: return `self.resume_state(branched_id)` (safe under `RLock` after `self.pause()` ran outside lock).
         - Else: inside `with self.db.unit_of_work() as uow:`, fetch `st = uow.states.get_by_id(branched_id)` and return `_state_to_summary_dto(st, profile_name)`.
    3. Add `branch_at_time`:
       ```python
       def branch_at_time(
           self,
           target_sim_time: float,
           new_state_name: Optional[str] = None,
           checkpoint_name: Optional[str] = None,
           state_id: Optional[UUID] = None,
           activate: bool = True,
       ) -> StateSummaryDTO:
       ```
       - If `(activate or state_id is None or state_id == self._active_state_id) and self.is_running`: call `self.pause()` **before** `with self._lock:`.
       - Inside `with self._lock:`:
         - Resolve `target_sid = state_id or self._active_state_id`; if `None`, raise `StateNotFoundError`.
         - If `target_sid == self._active_state_id and self._engine is not None`:
           `branched = self._engine.branch_at_time(target_sim_time, new_state_name=new_state_name, checkpoint_name=checkpoint_name)`
           `profile_name = self._active_profile_name or ""`
         - Else:
           Inside `uow`, validate `st = uow.states.get_by_id(target_sid)` exists and `not st.is_checkpoint_snapshot` (`StateNotFoundError`), load `prof = uow.profiles.get_by_id(st.profile_id)` (`ProfileNotFoundError` if `None`) & `WarehouseConfig`, capture `profile_name = prof.profile_name`, build `temp_engine = SCPEngine(target_sid, cfg, self.db)`, and call `branched = temp_engine.branch_at_time(target_sim_time, new_state_name=new_state_name, checkpoint_name=checkpoint_name)`.
         - Capture `branched_id = branched.id`.
         - If `activate`: return `self.resume_state(branched_id)`.
         - Else: inside `uow`, fetch `st = uow.states.get_by_id(branched_id)` and return `_state_to_summary_dto(st, profile_name)`.
    4. Add `get_extended_statistics(self, state_id: Optional[UUID] = None, sim_time: Optional[float] = None, max_points: int = 500) -> SimulationStatisticsDTO`:
       - Resolve `target_state_id = state_id or self._active_state_id` (`StateNotFoundError` if `None`).
       - Validate `sim_time` is not negative (`InvalidRewindTargetError` if `< 0.0`).
       - Determine `mode: Literal["LIVE", "REPLAY"] = "REPLAY" if sim_time is not None else "LIVE"`.
       - Reuse `snapshot = self.get_snapshot(state_id=target_state_id, sim_time=sim_time, mode=mode)` and `timeline = self.get_timeline(state_id=target_state_id, max_points=max_points)` and return `SimulationStatisticsDTO(profile_name=snapshot.profile_name, state_id=snapshot.state_id, sim_time=snapshot.sim_time, mode=mode, current=snapshot.extended_statistics, timeline=timeline)`.
    5. Also verify `get_snapshot`, `get_timeline`, `list_checkpoints` reject `st.is_checkpoint_snapshot == True` with `StateNotFoundError` (except internal callers never pass snapshot IDs to service methods).

    AVOID: Holding `UnitOfWork` open while instantiating or running `SCPEngine` in `branch_at_time` or `save_state(state_id=..., target_sim_time=...)`, because `SCPEngine.create_checkpoint_at_time` opens its own short-lived UoWs and runs `temp_engine.run_slice(T)` outside UoW to avoid SQLite write lock contention.
    AVOID: Mutating `self._active_state_id` when `activate=False`.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_sim_service.py -v
  </verify>
  <done>
    `SimulationManager` exposes `save_state(target_sim_time=..., state_id=...)`, `create_checkpoint`, `branch_from_checkpoint`, `branch_at_time`, and `get_extended_statistics`, and existing `test_sim_service.py` passes completely.
  </done>
</task>

<task type="auto">
  <name>Create comprehensive service-level integration tests for branching, historical checkpoints, and extended metrics</name>
  <files>
    warehouse_sim/tests/test_sim_service_branching.py
  </files>
  <action>
    Write a new integration test suite `warehouse_sim/tests/test_sim_service_branching.py` using real `SimulationManager`, `SCPEngine`, and SQLite persistence (no mocking) to prove every new Phase 2 service capability and concurrency invariant.

    Steps:
    1. Test `resume_state` rejects an internal `checkpoint.snapshot_state_id` (`is_checkpoint_snapshot=True`) with `StateNotFoundError`, and rejects `get_snapshot` / `get_timeline` / `list_checkpoints` on snapshot IDs with `StateNotFoundError`.
    2. Test historical `save_state(checkpoint_name="hist_15", target_sim_time=15.0)` after stepping to `t=60.0`:
       - Verify live `sim_time` remains `60.0` and live `state_digest` is unchanged.
       - Verify returned `CheckpointSummaryDTO` has `sim_time == 15.0`, `parent_checkpoint_id` linked to prior ancestor checkpoint, and `get_timeline()` includes both `"hist_15"` marker and a `TelemetrySample` at `15.0`.
       - Verify out-of-bounds `target_sim_time` (`< 0.0` or `> 60.0`) raises `InvalidRewindTargetError`.
    3. Test `branch_from_checkpoint(checkpoint_id, new_state_name="branch_A", activate=True)` and `activate=False`:
       - Verify `StateSummaryDTO` has `parent_state_id == orig_state_id`, `parent_checkpoint_id == checkpoint_id`, `genesis_checkpoint_id` pointing to the cloned genesis checkpoint, `status == SimulationRunStatus.PAUSED`, and `sim_time == ckpt.sim_time`.
       - Advance original state to `t=120.0`, advance branched state to `t=90.0` with a `trigger_pio_batch`, and prove original state's `sim_time`, checkpoints, and orders remain completely untouched.
       - Verify `get_snapshot(sim_time=...)` and `get_timeline()` on the branched state return cloned historical `MovementLog` and `TelemetrySample` data up to the branch point plus new branched events after it.
       - Verify `CheckpointNotFoundError` is raised for an unknown `checkpoint_id`.
    4. Test `branch_at_time(target_sim_time=25.0, new_state_name="mid_branch")` at a timestamp strictly between existing checkpoints, both while `PAUSED` and while `RUNNING` (verifying auto-pause without deadlock), plus branching from a non-active `state_id` (`activate=False` leaves active state unchanged; `activate=True` switches cleanly).
    5. Test `WarehouseMetricsSnapshot` extended fields (`high_bay_pallets_by_item`, `scp_reserve_cases_total`, `scp_reserve_cases_by_item`, `active_repacking_stations`, `active_tpos`, `active_picking_stations`) and `mgr.get_extended_statistics(sim_time=...)` parity against `get_timeline()`.
    6. Run all service-level tests (`test_sim_service.py`, `test_sim_service_recorder.py`, `test_sim_service_pio_config.py`, `test_sim_service_branching.py`).

    AVOID: Using mocks for `StateRepository` or `SCPEngine`; verify true SQLite persistence across fresh `SimulationManager(db_url=...)` instances too.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_sim_service_branching.py warehouse_sim/tests/test_sim_service.py warehouse_sim/tests/test_sim_service_recorder.py warehouse_sim/tests/test_sim_service_pio_config.py -v
  </verify>
  <done>
    All tests in `test_sim_service_branching.py` and the existing `test_sim_service*.py` regression suites pass with zero failures or skipped assertions.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `StateSummaryDTO` and `CheckpointSummaryDTO` carry lineage fields, and `WarehouseMetricsSnapshot` carries all 5 extended stats with backward-compatible defaults.
- [ ] `SimulationManager.resume_state` blocks internal checkpoint snapshots (`StateNotFoundError`) and clears stale `_cached_snapshot` during transitions.
- [ ] `SimulationManager.save_state`, `branch_from_checkpoint`, `branch_at_time`, and `get_extended_statistics` work cleanly across live/historical times and active/inactive states without deadlocking `_run_loop`.
- [ ] `test_sim_service_branching.py` and existing `test_sim_service*.py` tests pass.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in tests
