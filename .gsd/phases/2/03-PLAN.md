---
phase: 2
plan: 3
wave: 3
depends_on:
  - "02"
files_modified:
  - warehouse_sim/backend/schemas.py
  - warehouse_sim/backend/runtime.py
  - warehouse_sim/backend/websocket.py
  - warehouse_sim/tests/test_backend_schemas.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "Pydantic v2 wire schemas in backend/schemas.py support profile/state/checkpoint hierarchy lineage (ProfileWithStatesDTO, SavedStateItem), checkpoint/new-genesis loading (LoadProfileRequest), checkpoint creation & branching requests/responses (CreateCheckpointRequest, CheckpointResponse, BranchCheckpointRequest, BranchAtTimeRequest, BranchStateResponse), and statistics responses (SimulationStatisticsResponse, ExtendedSimulationStatistics) while keeping all existing __all__ exports and constructor defaults intact."
    - "RunnerRegistry.list_profiles_with_states returns profile_id, active_state_id, saved states with branch lineage/speed/seed, and checkpoints with parent_checkpoint_id while excluding internal checkpoint snapshot states."
    - "ProfileRunner serializes all state switches/branches under self.lock, enforces profile-ownership & non-snapshot validation (raising StateNotFoundError / CheckpointNotFoundError on cross-profile or snapshot IDs), tracks last_broadcast_state_id in _broadcaster_loop / broadcast_snapshot / websocket connect so paused state switches broadcast cleanly, and resets stale REPLAY WS clients on state switch/branch/rewind/restart (while preserving REPLAY mode on save_checkpoint)."
  artifacts:
    - "warehouse_sim/backend/schemas.py updated with all Phase 2 wire schemas and re-exports."
    - "warehouse_sim/backend/runtime.py updated with RunnerRegistry hierarchy fields, ProfileRunner checkpoint/branch/load/statistics orchestration, profile guards, and last_broadcast_state_id tracking."
    - "warehouse_sim/backend/websocket.py updated to record runner.last_broadcast_state_id on initial connect."
    - "warehouse_sim/tests/test_backend_schemas.py extended with schema validation and backward-compatibility tests."
---

# Plan 2.3: Backend Schemas, `RunnerRegistry` Hierarchy, `ProfileRunner` Orchestration & WebSocket State Coordination

## Objective
Add backward-compatible FastAPI Pydantic v2 wire schemas for unified profile/state/checkpoint trees, checkpoint creation, non-destructive branching, and statistics queries; populate full hierarchy metadata in `RunnerRegistry.list_profiles_with_states()`; implement serialized checkpointing, branching, and state-switching methods on `ProfileRunner` with cross-profile and snapshot guards; and fix the missing `state_id` change tracking in `ProfileRunner._broadcaster_loop` and `websocket.py` so switching or branching into paused states always updates connected clients.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/ROADMAP.md`
- `.gsd/phases/2/RESEARCH.md`
- `warehouse_sim/backend/schemas.py`
- `warehouse_sim/backend/runtime.py`
- `warehouse_sim/backend/websocket.py`
- `warehouse_sim/tests/test_backend_schemas.py`

## Tasks

<task type="auto">
  <name>Extend backend/schemas.py with Phase 2 wire contracts and add schema validation tests</name>
  <files>
    warehouse_sim/backend/schemas.py
    warehouse_sim/tests/test_backend_schemas.py
  </files>
  <action>
    Extend `warehouse_sim/backend/schemas.py` with all Phase 2 request/response schemas and backward-compatible DTO extensions, and test them thoroughly in `warehouse_sim/tests/test_backend_schemas.py`.

    Steps:
    1. In `warehouse_sim/backend/schemas.py`:
       - Import and re-export `ExtendedSimulationStatistics` from `warehouse_sim.src.simulation.recorder`.
       - Extend `LoadProfileRequest`:
         - Keep `profile_name`, `yaml_path`, `state_id`, `new_state_name`.
         - Add `checkpoint_id: Optional[UUID] = None`, `create_new: bool = False`, `master_seed: Optional[int] = None`.
         - Add `@model_validator(mode="after")` rejecting `state_id is not None and checkpoint_id is not None` (`ValueError`) and `create_new and (state_id is not None or checkpoint_id is not None)` (`ValueError`).
       - Extend `SimulationControlRequest`:
         - Add `"branch"` to `action` `Literal["start", "pause", "resume", "step", "save_state", "set_speed", "rewind", "restart", "branch"]`.
         - Add `checkpoint_id: Optional[UUID] = None` and `new_state_name: Optional[str] = None`.
       - Extend `SavedStateItem` with optional defaulted fields:
         - `parent_state_id: Optional[UUID] = None`
         - `parent_checkpoint_id: Optional[UUID] = None`
         - `genesis_checkpoint_id: Optional[UUID] = None`
         - `speed_multiplier: float = 1.0`
         - `master_seed: Optional[int] = None`
       - Extend `ProfileWithStatesDTO` with optional defaulted fields:
         - `profile_id: Optional[UUID] = None`
         - `active_state_id: Optional[UUID] = None`
       - Add new REST schemas:
         - `CreateCheckpointRequest(BaseModel)`: `checkpoint_name: Optional[str] = None`, `target_sim_time: Optional[float] = Field(default=None, ge=0.0)`, `state_id: Optional[UUID] = None`.
         - `CheckpointResponse(BaseModel)`: `checkpoint: CheckpointSummaryDTO`, `snapshot: WarehouseSnapshotPayload`.
         - `BranchCheckpointRequest(BaseModel)`: `new_state_name: Optional[str] = None`, `activate: bool = True`.
         - `BranchAtTimeRequest(BaseModel)`: `target_sim_time: float = Field(..., ge=0.0)`, `new_state_name: Optional[str] = None`, `checkpoint_name: Optional[str] = None`, `state_id: Optional[UUID] = None`, `activate: bool = True`.
         - `BranchStateResponse(BaseModel)`: `state: StateSummaryDTO`, `source_checkpoint_id: UUID`, `snapshot: WarehouseSnapshotPayload`.
         - `SimulationStatisticsResponse(BaseModel)`: `profile_id: str`, `state_id: UUID`, `sim_time: float`, `mode: Literal["LIVE", "REPLAY"]`, `current: ExtendedSimulationStatistics`, `min_sim_time: float`, `max_sim_time: float`, `series: list[TimelinePoint] = Field(default_factory=list)`, `markers: list[TimelineEventMarker] = Field(default_factory=list)`.
       - Add every new schema symbol and `ExtendedSimulationStatistics` to `__all__` without removing any existing export.
    2. In `warehouse_sim/tests/test_backend_schemas.py`:
       - Add tests validating `LoadProfileRequest` (`checkpoint_id`, `create_new`, `master_seed`, and `ValidationError` on conflicting combinations), `SimulationControlRequest(action="branch", ...)`, `CreateCheckpointRequest` (negative `target_sim_time` rejected), `BranchAtTimeRequest` (negative `target_sim_time` rejected), `BranchCheckpointRequest`, `CheckpointResponse`, `BranchStateResponse`, `SimulationStatisticsResponse`, `SavedStateItem` / `ProfileWithStatesDTO` lineage defaults + populated round-trips, and verify all new symbols are in `schemas.__all__`.

    AVOID: Removing or renaming existing fields or breaking `TestLoadProfileRequest`, `TestSavedStateAndProfileDTO`, or `test_reexports_availability` in `test_backend_schemas.py`.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_backend_schemas.py -v
  </verify>
  <done>
    All existing and newly added tests in `test_backend_schemas.py` pass with zero validation regressions.
  </done>
</task>

<task type="auto">
  <name>Update RunnerRegistry, ProfileRunner, and websocket.py for hierarchy, branching, profile guards, and state-switch broadcasts</name>
  <files>
    warehouse_sim/backend/runtime.py
    warehouse_sim/backend/websocket.py
  </files>
  <action>
    Wire Phase 2 checkpointing, branching, state switching, hierarchy listing, cross-profile validation, and WebSocket `state_id` broadcast coordination into `warehouse_sim/backend/runtime.py` and `warehouse_sim/backend/websocket.py`.

    Steps:
    1. In `ProfileRunner.__init__` (`runtime.py`):
       - Add `self.last_broadcast_state_id: Optional[UUID] = None`.
       - In `broadcast_snapshot`, set `self.last_broadcast_state_id = snapshot.state_id`.
       - In `_broadcaster_loop`, update the paused deduplication guard to include `and snapshot.state_id == self.last_broadcast_state_id`, and set `self.last_broadcast_state_id = snapshot.state_id` before sending.
       - Add helper `_reset_replay_sessions(self) -> None`: sets `session.mode = "LIVE"` and `session.replay_sim_time = None` on all registered `self.sessions.values()`.
    2. In `warehouse_sim/backend/websocket.py`:
       - In `websocket_simulation_endpoint`, right alongside setting `runner.last_broadcast_sim_time`, set `runner.last_broadcast_state_id = snapshot.state_id`.
    3. Add profile-ownership & snapshot validation helpers on `ProfileRunner` (`runtime.py`):
       - `validate_state_belongs_to_profile(self, state_id: UUID) -> SimulationState`: queries `self.manager.db.unit_of_work()`, ensures `state is not None`, `not state.is_checkpoint_snapshot`, and `profile is not None and profile.profile_name == self.profile_name`; raises `StateNotFoundError` otherwise.
       - `validate_checkpoint_belongs_to_profile(self, checkpoint_id: UUID) -> SimulationCheckpoint`: queries `self.manager.db.unit_of_work()`, ensures `ckpt is not None`, `src_state` exists and `not src_state.is_checkpoint_snapshot`, and `profile is not None and profile.profile_name == self.profile_name`; raises `CheckpointNotFoundError` otherwise.
    4. Add async lock-serialized methods on `ProfileRunner`:
       - `async def load_state(self, *, state_id: Optional[UUID] = None, checkpoint_id: Optional[UUID] = None, new_state_name: Optional[str] = None, create_new: bool = False, master_seed: Optional[int] = None) -> WarehouseSnapshotPayload`:
         Under `async with self.lock:`:
         - If `checkpoint_id is not None`: call `validate_checkpoint_belongs_to_profile(checkpoint_id)`, then `await asyncio.to_thread(self.manager.branch_from_checkpoint, checkpoint_id, new_state_name=new_state_name, activate=True)`.
         - Else if `state_id is not None`: call `validate_state_belongs_to_profile(state_id)`, then `await asyncio.to_thread(self.manager.resume_state, state_id)`.
         - Else (`create_new` or default new state): `resolved_name = new_state_name or f"{self.profile_name}_{int(time.time())}"`, call `await asyncio.to_thread(self.manager.create_state, profile_name=self.profile_name, state_name=resolved_name, master_seed=master_seed)`.
         - Call `self._reset_replay_sessions()`, set `self.last_broadcast_state_id = None`, fetch `snapshot = await asyncio.to_thread(self.manager.get_snapshot)`, call `await self.broadcast_snapshot(snapshot)`, return `snapshot`.
       - `async def list_checkpoints(self, state_id: Optional[UUID] = None) -> list[CheckpointSummaryDTO]`:
         If `state_id is not None`, call `validate_state_belongs_to_profile(state_id)`. Return `await asyncio.to_thread(self.manager.list_checkpoints, state_id)`.
       - `async def save_checkpoint(self, *, checkpoint_name: Optional[str] = None, target_sim_time: Optional[float] = None, state_id: Optional[UUID] = None) -> CheckpointResponse`:
         Under `async with self.lock:`:
         - If `state_id is not None`, call `validate_state_belongs_to_profile(state_id)`.
         - Call `ckpt = await asyncio.to_thread(self.manager.save_state, checkpoint_name=checkpoint_name, target_sim_time=target_sim_time, state_id=state_id)`.
         - Fetch `snapshot = await asyncio.to_thread(self.manager.get_snapshot, state_id=ckpt.active_state_id, mode="LIVE")` (Note: do **NOT** call `_reset_replay_sessions()` here so clients scrubbing in REPLAY stay at their scrubbed timestamp!). If `ckpt.active_state_id == self.manager._active_state_id`, call `await self.broadcast_snapshot(snapshot)`.
         - Return `CheckpointResponse(checkpoint=ckpt, snapshot=snapshot)`.
       - `async def branch_from_checkpoint(self, checkpoint_id: UUID, *, new_state_name: Optional[str] = None, activate: bool = True) -> BranchStateResponse`:
         Under `async with self.lock:`:
         - Call `validate_checkpoint_belongs_to_profile(checkpoint_id)`.
         - Call `branched_dto = await asyncio.to_thread(self.manager.branch_from_checkpoint, checkpoint_id, new_state_name=new_state_name, activate=activate)`.
         - Fetch `snapshot = await asyncio.to_thread(self.manager.get_snapshot, state_id=branched_dto.state_id, mode="LIVE")`.
         - If `activate`: call `self._reset_replay_sessions()`, `self.last_broadcast_state_id = None`, `await self.broadcast_snapshot(snapshot)`.
         - Return `BranchStateResponse(state=branched_dto, source_checkpoint_id=checkpoint_id, snapshot=snapshot)`.
       - `async def branch_at_time(self, *, target_sim_time: float, new_state_name: Optional[str] = None, checkpoint_name: Optional[str] = None, state_id: Optional[UUID] = None, activate: bool = True) -> BranchStateResponse`:
         Under `async with self.lock:`:
         - If `state_id is not None`, call `validate_state_belongs_to_profile(state_id)`.
         - Call `branched_dto = await asyncio.to_thread(self.manager.branch_at_time, target_sim_time, new_state_name=new_state_name, checkpoint_name=checkpoint_name, state_id=state_id, activate=activate)`.
         - Fetch `snapshot = await asyncio.to_thread(self.manager.get_snapshot, state_id=branched_dto.state_id, mode="LIVE")`.
         - If `activate`: call `self._reset_replay_sessions()`, `self.last_broadcast_state_id = None`, `await self.broadcast_snapshot(snapshot)`.
         - Assert `branched_dto.parent_checkpoint_id is not None` and return `BranchStateResponse(state=branched_dto, source_checkpoint_id=branched_dto.parent_checkpoint_id, snapshot=snapshot)`.
       - `async def get_statistics(self, *, state_id: Optional[UUID] = None, sim_time: Optional[float] = None, max_points: int = 500) -> SimulationStatisticsResponse`:
         If `state_id is not None`, call `validate_state_belongs_to_profile(state_id)`.
         Call `stats_dto = await asyncio.to_thread(self.manager.get_extended_statistics, state_id=state_id, sim_time=sim_time, max_points=max_points)` and map to `SimulationStatisticsResponse(profile_id=self.profile_name, state_id=stats_dto.state_id, sim_time=stats_dto.sim_time, mode=stats_dto.mode, current=stats_dto.current, min_sim_time=stats_dto.timeline.min_sim_time, max_sim_time=stats_dto.timeline.max_sim_time, series=stats_dto.timeline.series, markers=stats_dto.timeline.markers)`.
    5. Update `ProfileRunner.execute_control(...)`:
       - Accept `checkpoint_id: Optional[UUID] = None` and `new_state_name: Optional[str] = None`.
       - For `"save_state"`: pass `checkpoint_name=checkpoint_name, target_sim_time=target_sim_time` to `self.manager.save_state(...)`.
       - For `"branch"`: reject missing or simultaneous `(checkpoint_id, target_sim_time)` with `ValueError`; if `checkpoint_id` is given, validate `validate_checkpoint_belongs_to_profile(checkpoint_id)` and call `self.manager.branch_from_checkpoint(checkpoint_id, new_state_name=new_state_name, activate=True)`; else call `self.manager.branch_at_time(target_sim_time, new_state_name=new_state_name, checkpoint_name=checkpoint_name, activate=True)`.
       - For `"rewind"`, `"restart"`, `"branch"`: call `self._reset_replay_sessions()`, set `self.last_broadcast_state_id = None`, fetch `snapshot`, and `await self.broadcast_snapshot(snapshot)`. (Keep `"start"`, `"pause"`, `"resume"`, `"step"`, `"set_speed"`, `"save_state"` return/WS behavior clean without breaking existing WS `receive_json()` sequencing in `test_api_websocket.py`!)
    6. Update `RunnerRegistry.list_profiles_with_states()`:
       - Populate `profile_id=db_p.id` and `active_state_id=self._runners[db_p.profile_name].manager._active_state_id if db_p.profile_name in self._runners else None`.
       - Filter `not s.is_checkpoint_snapshot`, sort `states` deterministically by `(st.created_at, st.state_name)`, and populate each `SavedStateItem` with `parent_state_id=st.parent_state_id`, `parent_checkpoint_id=st.parent_checkpoint_id`, `genesis_checkpoint_id=st.genesis_checkpoint_id`, `speed_multiplier=st.speed_multiplier`, `master_seed=st.master_seed`, and checkpoints via `_checkpoint_to_summary_dto(c)` (including `parent_checkpoint_id`).

    AVOID: Calling `self._reset_replay_sessions()` inside `save_checkpoint` or `execute_control("save_state")`, because saving a historical checkpoint while scrubbed in `REPLAY` mode must not kick the viewer out of replay scrubbing.
    AVOID: Letting `execute_control` for `"step"`/`"set_speed"`/`"start"`/`"pause"`/`"resume"` double-broadcast when called from `websocket.py` (`websocket.py` lines 68-73 already calls `await runner.broadcast_snapshot(updated_snapshot)` right after `execute_control`).
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_api_websocket.py warehouse_sim/tests/test_api_pio_orders.py -v
  </verify>
  <done>
    `ProfileRunner`, `RunnerRegistry`, and `websocket.py` support all hierarchy, checkpoint, branching, profile-guard, and `state_id` broadcast semantics while `test_api_websocket.py` and `test_api_pio_orders.py` pass without regressions.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `backend/schemas.py` contains all Phase 2 wire models and `__all__` exports while keeping existing schema tests green.
- [ ] `RunnerRegistry.list_profiles_with_states()` exposes full profile/state/checkpoint lineage and active state IDs.
- [ ] `ProfileRunner` orchestrates serialized checkpointing, branching, profile/snapshot validation, and `last_broadcast_state_id` WebSocket updates.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in tests
