# Phase 2 Research — Service Facade & FastAPI Endpoints for Checkpoints, Branching & Statistics

> **Phase**: `2` (`v7.0` — Branching Checkpoints, Unified Profile/State/Checkpoint Selector & Extended Simulation Statistics)
> **Discovery Level**: `2`
> **Date**: `2026-11-20`
> **Scope**: `warehouse_sim/src/{models.py,database.py,simulation/recorder.py,simulation/engine.py,services/sim_service.py}`, `warehouse_sim/backend/{main.py,runtime.py,routes.py,schemas.py,websocket.py}`, `warehouse_sim/tests/*`

---

## Executive Summary

Phase 1 has already implemented the persistence, lineage, history-cloning, and event-boundary extended telemetry core across `models.py`, `database.py`, `recorder.py`, and `engine.py`. Notably, `TimelinePoint` and `MovementRecorder.get_timeline_response` already populate and return all 5 extended statistics on `GET /api/simulation/{profile_id}/timeline`.

What remains for Phase 2 is wiring these capabilities through `SimulationManager`, `ProfileRunner`, `RunnerRegistry`, Pydantic v2 schemas, and FastAPI REST/WebSocket handlers while keeping every existing test contract backward-compatible:

1. Expose branch lineage (`parent_state_id`, `parent_checkpoint_id`, `genesis_checkpoint_id`) in `StateSummaryDTO`, `CheckpointSummaryDTO`, `SavedStateItem`, and `GET /api/profiles` (`ProfileWithStatesDTO`).
2. Add `SimulationManager` methods (and `ProfileRunner` async locks/broadcasts) for historical/live checkpointing (`create_checkpoint_at_time`), non-destructive checkpoint/timestamp branching (`branch_from_checkpoint`, `branch_at_time`), state switching (`resume_state` with snapshot guard), and explicit `t = 0` genesis creation (`create_state`).
3. Coordinate WebSocket live sessions and `_broadcaster_loop` on state switches/branching (fixing the missing `state_id` change check in `ProfileRunner._broadcaster_loop` so paused state switches at matching `(sim_time, status, speed)` still broadcast).
4. Expose the 5 extended statistics on snapshot/metrics payloads (`WarehouseSnapshotPayload`, `SCPReserveZoneState`, `WarehouseMetricsSnapshot`) and/or a statistics endpoint in addition to `/timeline`.
5. **Path Note**: `warehouse_sim/backend/app.py` does **not** exist in the repository; the FastAPI application factory `create_app()` and module-level `app` live in `warehouse_sim/backend/main.py:17-68`.

---

## 1. Phase 1 APIs, Signatures & Return Types (`models.py`, `database.py`, `recorder.py`, `engine.py`)

### 1.1 `warehouse_sim/src/models.py`
- **`SimulationState`** (`models.py:125-145`):
  - `genesis_checkpoint_id: Optional[UUID] = Field(default=None)` (`models.py:128`)
  - `parent_state_id: Optional[UUID] = Field(default=None, index=True)` (`models.py:129`)
  - `parent_checkpoint_id: Optional[UUID] = Field(default=None, index=True)` (`models.py:130`)
  - `is_checkpoint_snapshot: bool = Field(default=False)` (`models.py:132`) — internal snapshot states created per checkpoint; must never be exposed in user state selectors or resumed as live active states.
- **`SimulationCheckpoint`** (`models.py:148-158`):
  - `active_state_id: UUID` (`models.py:150`), `snapshot_state_id: UUID` (`models.py:151`), `parent_checkpoint_id: Optional[UUID] = Field(default=None, index=True)` (`models.py:152`).
- **`TelemetrySample`** (`models.py:486-550`):
  - Existing fields: `high_bay_pallets: int`, `scp_reserve_trays: int`, `scp_reserve_max_trays: int`, `scp_reserve_utilization_pct: float`, `hours_of_supply: float`, `shipping_buffer_pallets: int`, plus 5 corridor flow rates (`models.py:497-508`).
  - Phase 1 extended columns (`models.py:509-514`):
    - `high_bay_pallets_by_item_json: str = Field(default="{}")`
    - `scp_reserve_cases: int = Field(default=0)`
    - `scp_reserve_cases_by_item_json: str = Field(default="{}")`
    - `active_repacking_stations: int = Field(default=0)`
    - `active_tpos: int = Field(default=0)`
    - `active_picking_stations: int = Field(default=0)`
  - Properties (`models.py:534-550`):
    - `high_bay_pallets_total -> int` (`models.py:535-536`)
    - `high_bay_pallets_by_item -> dict[str, int]` (`models.py:539-540`)
    - `scp_reserve_cases_total -> int` (`models.py:543-546`, falls back to `scp_reserve_trays` on legacy zero/empty rows)
    - `scp_reserve_cases_by_item -> dict[str, int]` (`models.py:549-550`)

### 1.2 `warehouse_sim/src/database.py`
- **`DatabaseManager.create_db_and_tables()`** (`database.py:82-133`): Automatically runs idempotent SQLite `ALTER TABLE` + `CREATE INDEX IF NOT EXISTS` migrations for `simulationstate.parent_state_id`, `simulationstate.parent_checkpoint_id`, `simulationcheckpoint.parent_checkpoint_id`, and all 6 new `telemetrysample` columns (`database.py:100-116`).
- **`StateRepository`**:
  - `list_checkpoints(self, active_state_id: UUID) -> List[SimulationCheckpoint]` (`database.py:296-302`): Ordered by `sim_time`.
  - `delete_checkpoint(self, checkpoint: SimulationCheckpoint) -> None` (`database.py:309-329`): Re-links child checkpoints' `parent_checkpoint_id` to `checkpoint.parent_checkpoint_id` before deleting the checkpoint and its `snapshot_state_id`.
  - `create_checkpoint(self, active_state_id: UUID, checkpoint_name: str, checkpoint_type: CheckpointType, parent_checkpoint_id: Optional[UUID] = None) -> SimulationCheckpoint` (`database.py:962-1010`): Resolves `parent_checkpoint_id` (`None` for `GENESIS`, explicit override, or nearest prior checkpoint / `active_state.parent_checkpoint_id`).
  - `restore_checkpoint_into_active(self, active_state_id: UUID, checkpoint_id: UUID, prune_future_checkpoints: bool = True) -> SimulationState` (`database.py:1012-1087`): Destructive in-place rewind preserving active UUIDs.
  - `find_nearest_checkpoint_before(self, active_state_id: UUID, target_sim_time: float) -> Optional[SimulationCheckpoint]` (`database.py:1089-1107`).
  - `clone_replay_history(self, source_state_id: UUID, target_state_id: UUID, target_profile_id: UUID, cutoff_sim_time: float, entity_id_remap: Optional[dict[UUID, UUID]] = None) -> None` (`database.py:1123-1223`): Clones `MovementLog` (`<= cutoff_t`, reopening intervals with `exit_sim_time > cutoff_t` to `None`, keeping only `IN_STORAGE` at `0.0`) and `TelemetrySample` (`<= cutoff_t`, including all 6 extended fields), remapping `lu_id`, `item_id`, `order_id` via `uuid5(target_state_id, str(uid))`.
  - `branch_from_checkpoint(self, checkpoint_id: UUID, new_state_name: Optional[str] = None) -> SimulationState` (`database.py:1225-1339`): Non-destructive branch creation:
    - Creates a new `SimulationState` (`is_checkpoint_snapshot=False`, `parent_state_id=checkpoint.active_state_id`, `parent_checkpoint_id=checkpoint.id`, `status=SimulationRunStatus.PAUSED`, default name `f"{source_active_state.state_name} [{checkpoint.checkpoint_name}]"`).
    - Copies child entities from `checkpoint.snapshot_state_id` using deterministic `uuid5(branch_state.id, orig_source_id_str)`.
    - Calls `clone_replay_history(...)` up to `checkpoint.sim_time`.
    - Clones all ancestor checkpoints on `source_active_state` with `sim_time <= cutoff_t` onto `branch_state.id`, preserving `parent_checkpoint_id` lineage and setting `branch_state.genesis_checkpoint_id`.
    - Raises `ValueError` if `checkpoint`, `source_active_state`, or `snapshot_state` is missing (`database.py:1231-1241`).
  - `compute_state_digest(self, state_id: UUID) -> str` (`database.py:1341-1617`): Excludes `parent_state_id` and `parent_checkpoint_id`, preserving digest invariance across branches.
- **`ReplayRepository`**:
  - `get_telemetry_samples(self, state_id: UUID, start_time: Optional[float] = None, end_time: Optional[float] = None) -> List[TelemetrySample]` (`database.py:1874-1886`).
  - `get_telemetry_sample_at(self, state_id: UUID, sim_time: float) -> Optional[TelemetrySample]` (`database.py:1888-1898`).

### 1.3 `warehouse_sim/src/simulation/recorder.py`
- **`TimelinePoint(BaseModel)`** (`recorder.py:222-235`):
  ```python
  sim_time: float
  scp_reserve_trays: int
  scp_reserve_utilization_pct: float
  hours_of_supply: float
  high_bay_pallets_total: int = 0
  high_bay_pallets_by_item: Dict[str, int] = Field(default_factory=dict)
  scp_reserve_cases_total: int = 0
  scp_reserve_cases_by_item: Dict[str, int] = Field(default_factory=dict)
  active_repacking_stations: int = 0
  active_tpos: int = 0
  active_picking_stations: int = 0
  ```
- **`TimelineResponse(BaseModel)`** (`recorder.py:246-257`): Includes `profile_id: str`, `state_id: UUID`, `min_sim_time`, `max_sim_time`, `current_sim_time`, `max_trays`, `target_hours_of_supply`, `series: List[TimelinePoint]`, `markers: List[TimelineEventMarker]`.
- **`MovementRecorder.record_telemetry_sample(self, uow: any, state: SimulationState, sim_time: float) -> TelemetrySample`** (`recorder.py:721-814`): Calls `_collect_extended_telemetry_metrics` (`recorder.py:564-719`) to persist all 5 extended stats (with `MovementLog` fallbacks if entity tables are unpopulated in unit tests).
- **`MovementRecorder.get_timeline_response(self, uow: any, state_id: UUID, max_points: int = 500) -> TimelineResponse`** (`recorder.py:1607-1690`): Already maps every `TelemetrySample` to a populated `TimelinePoint` including all 5 extended statistics, plus `CHECKPOINT` markers from `uow.states.list_checkpoints(state_id)`.
- **`WarehouseSnapshotPayload` & `reconstruct_snapshot_at(...)`** (`recorder.py:201-220`, `recorder.py:941-1601`):
  - `HighBayZoneState` (`recorder.py:164-173`) already includes `total_pallets`, `total_cases`, and `sku_breakdown` (with `pallet_count` per SKU).
  - `SCPReserveZoneState` (`recorder.py:176-188`) currently includes `current_trays` and `sku_tray_counts` (tray counts only — **no** `total_cases` or `sku_case_counts` yet).
  - `WarehouseSnapshotPayload` (`recorder.py:201-219`) has no explicit `active_tpos`, `active_repacking_stations`, `active_picking_stations`, or `scp_reserve_cases_*` summary fields yet (even though `reconstruct_snapshot_at` already queries `latest_sample` at `<= T` at `recorder.py:1100-1114`).

### 1.4 `warehouse_sim/src/simulation/engine.py`
- **`SCPEngine.handle_event(self, event: SimEvent, uow: UnitOfWork) -> None`** (`engine.py:1088-1116`): Automatically records a `TelemetrySample` at every non-`AUTO_SAVE_CHECKPOINT` event boundary (coalesced when multiple events share the same `sim_time`).
- **`SCPEngine.create_checkpoint(self, checkpoint_name: str, checkpoint_type: CheckpointType = CheckpointType.MANUAL, uow: Optional[UnitOfWork] = None) -> SimulationCheckpoint`** (`engine.py:1315-1355`): Flushes clock/RNG/heap, ensures `TelemetrySample` exists at `state.sim_time`, and saves snapshot checkpoint.
- **`SCPEngine.create_checkpoint_at_time(self, checkpoint_name: str, target_sim_time: Optional[float] = None, checkpoint_type: CheckpointType = CheckpointType.MANUAL) -> SimulationCheckpoint`** (`engine.py:1419-1534`):
  - If `target_sim_time is None` or `T == now`: delegates to `create_checkpoint`.
  - Validates `0.0 <= T <= clock.sim_time`, else raises `InvalidRewindTargetError` (`engine.py:1431-1434`).
  - Finds `nearest_ckpt <= T` (`InvalidRewindTargetError` if none). Fast-clones if `nearest_ckpt.sim_time == T`; otherwise prepares an isolated `_temp` state, runs a temporary `SCPEngine` up to `T` outside UoW, records missing `TelemetrySample` onto `self.state_id`, and finalizes the snapshot via `finalize_temp_state_as_checkpoint` (cleaning up `_temp` state on exception). Does **not** mutate `self.state_id` or `self.clock`.
- **`SCPEngine.branch_from_checkpoint(self, checkpoint_id: UUID, new_state_name: Optional[str] = None) -> SimulationState`** (`engine.py:1535-1542`): Delegates to `uow.states.branch_from_checkpoint(checkpoint_id, new_state_name)`.
- **`SCPEngine.branch_at_time(self, target_sim_time: float, new_state_name: Optional[str] = None, checkpoint_name: Optional[str] = None) -> SimulationState`** (`engine.py:1544-1579`):
  - Validates `0.0 <= T <= clock.sim_time` (`InvalidRewindTargetError` otherwise).
  - Reuses an existing checkpoint at `T` when `checkpoint_name is None` (requiring digest match if `T == now`), otherwise creates one via `create_checkpoint_at_time(...)`, then returns `self.branch_from_checkpoint(ckpt.id, new_state_name=new_state_name)`.

---

## 2. `SimulationManager` (`warehouse_sim/src/services/sim_service.py`)

### 2.1 Current Lifecycle, Caching & Locking Architecture
- **Internal State & Lock** (`sim_service.py:310-327`):
  - `self._lock = threading.RLock()` (`:315`), `self._bg_thread`, `self._stop_event`, `self._last_error`.
  - Single active state per manager: `_active_state_id: Optional[UUID]`, `_active_profile_name: Optional[str]`, `_config: Optional[WarehouseConfig]`, `_engine: Optional[SCPEngine]`.
  - O(1) caches: `_cached_metrics: Optional[WarehouseMetricsSnapshot]` (`:324`) and `_cached_snapshot: Optional[WarehouseSnapshotPayload]` (`:326`).
- **Critical Lock-Ordering Invariant**:
  - `_run_loop()` (`sim_service.py:2477-2532`) acquires `self._lock` for each ~33ms slice, runs `_engine.run_slice()`, updates SQLite state, and refreshes `_cached_metrics` and `_cached_snapshot`.
  - `pause()` (`sim_service.py:813-840`) sets `_stop_event`, calls `self._bg_thread.join(timeout=2.0)` **before** acquiring `self._lock` (`:820-823`). Therefore, any method that pauses a running simulation (`create_state`, `save_state`, `resume_state`, `revert_to_checkpoint`, `rewind_to_time`, `restart_state`) **must** call `if self.is_running: self.pause()` **outside** `with self._lock:` to avoid deadlocking with `_run_loop`.
- **Non-Blocking Read Guarantees**:
  - `get_metrics(state_id=None)` (`sim_service.py:1289-1308`) returns `self._cached_metrics` directly without DB access or lock acquisition when `state_id is None or state_id == self._active_state_id` (enforced by `test_get_metrics_o1_nonblocking` at `test_sim_service.py:570-584`).
  - `get_snapshot(state_id=None, sim_time=None, mode="LIVE")` (`sim_service.py:1309-1338`) returns `self._cached_snapshot` O(1) for active live queries, and acquires `self._lock` + reconstructs via `self.recorder.reconstruct_snapshot_at(...)` for replay/non-active queries.
  - `get_timeline(state_id=None, max_points=500)` (`sim_service.py:1340-1352`) delegates to `self.recorder.get_timeline_response(uow, target_state_id, max_points=max_points)` — already returning `TimelinePoint` with all 5 extended stats.

### 2.2 Required `SimulationManager` & DTO Extensions
1. **Lineage on DTOs** (`sim_service.py:113-136`, `270-299`):
   - `StateSummaryDTO`: Add `parent_state_id: Optional[UUID] = None`, `parent_checkpoint_id: Optional[UUID] = None`, `genesis_checkpoint_id: Optional[UUID] = None` with defaults; map them in `_state_to_summary_dto`.
   - `CheckpointSummaryDTO`: Add `parent_checkpoint_id: Optional[UUID] = None` with default; map it in `_checkpoint_to_summary_dto`.
2. **State Switching & Genesis `t = 0` Creation**:
   - `create_state(profile_name, state_name, master_seed=None, state_id=None) -> StateSummaryDTO` (`sim_service.py:511-556`): Already creates a fresh `t = 0.0` genesis state with `GENESIS` checkpoint and initializes `_engine` + caches.
   - `resume_state(state_id: UUID) -> StateSummaryDTO` (`sim_service.py:582-618`): Currently only checks `state is None` (`:590-591`). Should **reject** `state.is_checkpoint_snapshot == True` (raising `StateNotFoundError` or `SimulationStateConflictError`) so internal checkpoint snapshots can never be activated directly. Also verify `state.id` exists and rebuilds `_cached_metrics` / `_cached_snapshot`.
   - Optional convenience: `list_profiles(config_dir: Optional[Path] = None)` or `create_genesis_state(profile_name, state_name=None, master_seed=None)` if needed by service callers.
3. **Live & Historical Checkpointing**:
   - Extend `save_state(self, checkpoint_name: Optional[str] = None, target_sim_time: Optional[float] = None) -> CheckpointSummaryDTO` (and/or add `create_checkpoint(...)`):
     - When `target_sim_time is None`: preserve exact existing behavior (`if self.is_running: self.pause()`, call `self._engine.create_checkpoint(...)`, refresh caches).
     - When `target_sim_time is not None`: validate `self._active_state_id`/`self._engine` exist (`StateNotFoundError`); call `self._engine.create_checkpoint_at_time(ckpt_name, target_sim_time=target_sim_time, checkpoint_type=CheckpointType.MANUAL)`.
     - **Concurrency nuance**: Calling `if self.is_running: self.pause()` before `with self._lock:` prevents `_run_loop` starvation during temp replay (up to `target_sim_time`) and guarantees `self._engine.clock.sim_time` doesn't drift before `create_checkpoint_at_time` runs. Alternatively, an optional `pause_if_running: bool = True` parameter allows keeping existing `save_state()` auto-pause semantics while supporting non-pausing historical saves if Phase 3 desires it (note: while holding `self._lock`, `_run_loop` is blocked anyway until temp replay finishes).
4. **Non-Destructive Branching**:
   - Add `branch_from_checkpoint(self, checkpoint_id: UUID, new_state_name: Optional[str] = None, activate: bool = True) -> StateSummaryDTO`:
     - If `activate and self.is_running`: `self.pause()` **before** `with self._lock:`.
     - Inside `with self._lock:`:
       - Verify `ckpt = uow.states.get_checkpoint(checkpoint_id)` exists; if `None`, raise `CheckpointNotFoundError` (`sim_service.py:92`, consistent with `revert_to_checkpoint` at `:674`).
       - Execute `uow.states.branch_from_checkpoint(checkpoint_id, new_state_name=new_state_name)` directly inside `uow` (note: calling `StateRepository.branch_from_checkpoint` rather than requiring `self._engine` allows branching from *any* inactive state's checkpoint on that profile!).
     - If `activate`: call `return self.resume_state(branched.id)` (safe under `RLock` after `pause()` already ran) so `_active_state_id`, `_engine`, `_cached_metrics`, and `_cached_snapshot` switch to the new branch. If `not activate`, return `_state_to_summary_dto(branched, profile_name)`.
   - Add `branch_at_time(self, target_sim_time: float, new_state_name: Optional[str] = None, checkpoint_name: Optional[str] = None, state_id: Optional[UUID] = None, activate: bool = True) -> StateSummaryDTO`:
     - If `activate and self.is_running`: `self.pause()` before `with self._lock:`.
     - If `state_id` is given and `state_id != self._active_state_id`, instantiate temporary/resumed `SCPEngine` (or call `resume_state(state_id)` first) and call `engine.branch_at_time(target_sim_time, new_state_name=new_state_name, checkpoint_name=checkpoint_name)`; otherwise use `self._engine.branch_at_time(...)`.
     - If `activate`: `return self.resume_state(branched.id)`.
5. **Exposing All 5 Extended Statistics**:
   - `/timeline` (`get_timeline`) **already** returns all 5 statistics in `TimelinePoint` (`recorder.py:229-235, 1658-1664`).
   - `WarehouseMetricsSnapshot` (`sim_service.py:164-183`) and `WarehouseSnapshotPayload` (`recorder.py:201-220`) / `SCPReserveZoneState` (`recorder.py:176-188`) should also carry point-in-time values with defaults:
     - `high_bay_pallets_total` (already `high_bay_pallets_count` / `high_bay_zone.total_pallets`) & `high_bay_pallets_by_item: dict[str, int]` (already derivable from `high_bay_zone.sku_breakdown`, missing on `WarehouseMetricsSnapshot`).
     - `scp_reserve_cases_total: int = 0` & `scp_reserve_cases_by_item: dict[str, int] = Field(default_factory=dict)` (missing on both `SCPReserveZoneState` and `WarehouseMetricsSnapshot`).
     - `active_repacking_stations: int = 0`, `active_tpos: int = 0`, `active_picking_stations: int = 0` (missing as explicit summary counts on `WarehouseSnapshotPayload` / `WarehouseMetricsSnapshot`, though `tpo_counts.in_progress` exists on `WarehouseMetricsSnapshot`).
   - Adding a dedicated `ExtendedStatisticsDTO` (or `get_statistics(state_id=None, sim_time=None, max_points=500)`) and embedding the 5 live/replay summary fields on `WarehouseSnapshotPayload` (or `SCPReserveZoneState` + top-level/nested `statistics` field on `WarehouseSnapshotPayload`) ensures both REST polling and 30 Hz WebSocket frames deliver live/scrubbed statistics. Keep frame size small (`< 64 KB` constraint in `test_e2e_digital_twin.py:59` and `test_api_websocket.py:285` — a ~300-byte summary easily fits).
   - **Replay Accuracy Note**: In `MovementRecorder.reconstruct_snapshot_at` (`recorder.py:1100-1114`), `latest_sample` (`TelemetrySample.sim_time <= T`) is already queried for `hours_of_supply` in `REPLAY` mode; reading the 5 extended statistics from `latest_sample` (when present, with `MovementLog`/entity fallback) guarantees 100% parity between `/timeline` series points and `/state?sim_time=T` replay snapshots!

---

## 3. `ProfileRunner`, `RunnerRegistry` & WebSocket Coordination (`runtime.py`, `websocket.py`)

### 3.1 Current Keying, Locking & Broadcasting
- **`RunnerRegistry`** (`runtime.py:953-1089`):
  - `_runners: dict[str, ProfileRunner]` keyed by `profile_name` (`runtime.py:969, 1024`).
  - `get_runner(profile_id: str)` (`:971-986`) resolves either `profile_name` or `SimulationProfile.id` UUID.
  - `get_or_create_runner(profile_name, yaml_path=None)` (`:988-1025`) creates one `SimulationManager(self.db_url)` per `ProfileRunner`.
  - `list_profiles_with_states()` (`:1027-1081`) scans `self.config_dir` YAMLs and queries `uow.profiles.list_all()`, `uow.states.list_states_for_profile(db_p.id)` (filtering `not s.is_checkpoint_snapshot`), and `uow.states.list_checkpoints(st.id)`. Currently constructs `SavedStateItem` without `parent_state_id`, `parent_checkpoint_id`, `genesis_checkpoint_id`, and `ProfileWithStatesDTO` without `profile_id` / `active_state_id`.
- **`ProfileRunner`** (`runtime.py:83-338`):
  - Uses `self.lock = asyncio.Lock()` (`:89`) to serialize `execute_control`, `get_pio_config`, `update_pio_config`, `trigger_pio_batch`, and `load_profile` (`routes.py:106`).
  - `_broadcaster_loop` (`:150-203`) ticks every `1/30`s, skips iteration if `self.lock.locked()` (`:157`), skips if `self.manager._active_state_id is None` (`:164`), and sends `self.manager._cached_snapshot` to all `ClientSession`s where `session.mode == "LIVE"`.
  - **Bug / Subtlety in `_broadcaster_loop` (`runtime.py:171-178`)**:
    ```python
    is_paused = (snapshot.run_status != SimulationRunStatus.RUNNING)
    if (
        is_paused
        and snapshot.sim_time == self.last_broadcast_sim_time
        and snapshot.run_status == self.last_broadcast_status
        and snapshot.speed_multiplier == self.last_broadcast_speed
    ):
        continue
    ```
    Notice `snapshot.state_id` is **not** tracked (`self.last_broadcast_state_id`)! If a user switches from State A (`sim_time=0.0, INITIALIZED, 1.0x`) to a brand-new `t=0` State B (`sim_time=0.0, INITIALIZED, 1.0x`), or branches to a paused state at identical `(sim_time, status, speed)`, `_broadcaster_loop` will silently suppress broadcasting the new state to connected `LIVE` WebSocket clients unless `last_broadcast_state_id` is added AND `broadcast_snapshot(snapshot)` is explicitly awaited!
- **`websocket.py`** (`websocket.py:21-114`):
  - `@ws_router.websocket("/ws/simulation/{profile_id}")` accepts `state_id: Optional[UUID] = None` (`:25`), currently unused (`:33-47`).
  - Frontend (`useSimStore.ts:186`, `websocket.ts:30-56`) calls `POST /api/profiles/load` first, then opens `/ws/simulation/{profile_id}?state_id={snapshot.state_id}`.
  - Note: While `load_profile` (`routes.py:106`) holds `runner.lock`, `WS` initial connection (`websocket.py:45-51`) reads `_cached_snapshot` without `runner.lock` — if `state_id` query param is passed on WS connect and `state_id != runner.manager._active_state_id`, we should either resume that state under `runner.lock` (only if valid non-snapshot state belonging to this profile) or keep `POST /api/profiles/load` as the authoritative state switcher and avoid cross-tab silent state flips unless explicit.

### 3.2 Coordination Rules for State Switching, Genesis Creation & Branching
1. **Serialize all state transitions under `async with runner.lock:`** (`ProfileRunner.lock`) before calling `asyncio.to_thread(...)` on `runner.manager.*`.
2. **Pause active background simulation first**: Already handled inside `SimulationManager.create_state`, `resume_state`, `save_state`, and new `branch_*` methods before acquiring `RLock`.
3. **Clear/update `_cached_snapshot` atomically before releasing locks**: Inside `SimulationManager`, `create_state` (`:540-555`) and `resume_state` (`:602-617`) assign `self._active_state_id` before rebuilding `_cached_snapshot`; setting `self._cached_snapshot = None` right after changing `_active_state_id` (and resetting `runner.last_broadcast_state_id`) prevents any concurrent reader from seeing a stale previous-state snapshot.
4. **Reset stale `"REPLAY"` sessions and broadcast on state switch / branch**:
   - When `ProfileRunner` switches `_active_state_id` (via `load_profile`, `create_state`, `branch_from_checkpoint`, `branch_at_time`), any existing `ClientSession` in `mode == "REPLAY"` holds a `replay_sim_time` from the *old* state. Resetting `session.mode = "LIVE"; session.replay_sim_time = None` on state switch and awaiting `await runner.broadcast_snapshot(snapshot)` immediately updates all connected clients to the new active state.
5. **Cross-state checkpoint validation on `ProfileRunner`**:
   - When `POST /api/simulation/{profile_id}/checkpoints/{checkpoint_id}/branch` (or `POST /api/profiles/load` with `checkpoint_id`) runs on `ProfileRunner`, verify that the checkpoint's `active_state_id` belongs to `runner.profile_name` (`SimulationProfile`) so checkpoints from Profile A cannot be mistakenly branched onto Profile B's runner (return 404/409).
6. **Switching between Warehouse Profiles**:
   - `RunnerRegistry._runners` holds one `ProfileRunner` per `profile_name` (`runtime.py:969`). Loading Profile B leaves Profile A's runner registered in `_runners` (required by tests like `test_api_websocket.py` / `test_api_routes.py` that load multiple profiles in one `TestClient`). Note: In `list_profiles_with_states()`, `ProfileWithStatesDTO.active_state_id` can report `runner.manager._active_state_id` if a runner exists for that profile.

---

## 4. Current FastAPI Endpoints & Pydantic v2 Schemas (`routes.py`, `schemas.py`, `main.py`, `websocket.py`)

### 4.1 Current Inventory
| Method & Path | Source (`file:line`) | Request Schema | Response Schema | Notes |
|---|---|---|---|---|
| `GET /api/health` | `main.py:58-61` | — | `dict[str, str]` | `create_app` in `main.py:17` (`app.py` absent) |
| `GET /api/profiles` | `routes.py:68-73` | — | `list[ProfileWithStatesDTO]` | Scans YAML + DB states + checkpoints |
| `POST /api/profiles/load` | `routes.py:76-123` | `LoadProfileRequest` | `WarehouseSnapshotPayload` | Resumes `state_id` or creates new genesis state |
| `POST /api/simulation/{profile_id}/control` | `routes.py:126-156` | `SimulationControlRequest` | `WarehouseSnapshotPayload` | `start, pause, resume, step, save_state, set_speed, rewind, restart` |
| `GET /api/simulation/{profile_id}/orders/config` | `routes.py:159-179` | — | `PIOConfigResponse` | Live PIO config + catalog |
| `PUT /api/simulation/{profile_id}/orders/config` | `routes.py:182-227` | `UpdatePIOConfigRequest` | `PIOConfigResponse` | Updates & WS broadcasts |
| `POST /api/simulation/{profile_id}/orders/generate` | `routes.py:230-285` | `GenerateOrdersRequest` | `GenerateOrdersResponse` | Generates PIOs & WS broadcasts |
| `GET /api/simulation/{profile_id}/state` | `routes.py:288-321` | `?sim_time&state_id` | `WarehouseSnapshotPayload` | `LIVE` or `REPLAY` snapshot |
| `GET /api/simulation/{profile_id}/timeline` | `routes.py:324-349` | `?state_id&max_points` | `TimelineResponse` | Already returns all 5 extended stats in `series` |
| `GET /api/simulation/{profile_id}/entities/{entity_id}` | `routes.py:352-378` | `?sim_time` | `EntityInspectorDetail` | Deep inspector |
| `GET /api/simulation/{profile_id}/zones/{zone_id}` | `routes.py:381-415` | `?sim_time&state_id` | `ZoneDetailResponse` | Zone detail |
| `GET /api/simulation/{profile_id}/orders/timeline` | `routes.py:418-448` | `?state_id&status&stage&limit&offset` | `OrderTimelineResponse` | Continuous PIO stages |
| `WS /ws/simulation/{profile_id}` | `websocket.py:21-114` | `WSClientCommand` (`?state_id`) | `WarehouseSnapshotPayload` frames | 30 Hz broadcast + `scrub`/`live`/controls |

### 4.2 Backward-Compatible Extensions for Phase 2 (and Phase 3/4 React UI)

1. **`GET /api/profiles` (`ProfileWithStatesDTO`, `SavedStateItem`, `CheckpointSummaryDTO`)**:
   - `CheckpointSummaryDTO` (`sim_service.py:127-136`): Add `parent_checkpoint_id: Optional[UUID] = None`.
   - `SavedStateItem` (`schemas.py:320-329`): Add optional fields with defaults:
     - `parent_state_id: Optional[UUID] = None`
     - `parent_checkpoint_id: Optional[UUID] = None`
     - `genesis_checkpoint_id: Optional[UUID] = None`
     - `speed_multiplier: float = 1.0`
     - `master_seed: Optional[int] = None`
   - `ProfileWithStatesDTO` (`schemas.py:332-337`): Add `profile_id: Optional[UUID] = None`, `active_state_id: Optional[UUID] = None`.
   - **Compatibility**: All existing assertions (`TestSavedStateAndProfileDTO` at `test_backend_schemas.py:205-243`, `test_get_profiles` at `test_api_routes.py:34-42`, `ControlHeader.tsx:192`) remain valid without changes.

2. **`POST /api/profiles/load` (`LoadProfileRequest`)**:
   - Current fields (`schemas.py:42-48`): `profile_name`, `yaml_path`, `state_id`, `new_state_name`.
   - Extend backward-compatibly with:
     - `checkpoint_id: Optional[UUID] = None` — branch non-destructively from `checkpoint_id` and activate the new branched state.
     - `create_new: bool = False` — explicit flag for Phase 3 UI ("Create Brand-New t=0 Savestate") while preserving default behavior when both `state_id` and `checkpoint_id` are `None` (which tests rely on at `test_api_routes.py:47` to create a new `t=0` `INITIALIZED` state!).
     - `master_seed: Optional[int] = None` — optional seed override for new `t=0` genesis creation.
   - Add `@model_validator(mode="after")` rejecting conflicting combinations (e.g. `state_id` + `checkpoint_id` together, or `create_new=True` alongside `state_id`/`checkpoint_id` -> `422`).
   - Broadcast the loaded/branched snapshot to connected WS clients under `runner.lock`.

3. **`POST /api/simulation/{profile_id}/control` (`SimulationControlRequest`)**:
   - Current actions (`schemas.py:54-63`): `"start" | "pause" | "resume" | "step" | "save_state" | "set_speed" | "rewind" | "restart"`.
   - `save_state` already has `checkpoint_name: Optional[str] = None` and `SimulationControlRequest` already has `target_sim_time: Optional[float] = None` (`schemas.py:66-67`):
     - When `action == "save_state"` and `target_sim_time is not None`, invoke `create_checkpoint_at_time` at that historical (or live) timestamp rather than failing or ignoring `target_sim_time`.
   - Optionally add `"branch"` action (`checkpoint_id: Optional[UUID] = None`, `target_sim_time: Optional[float] = None`, `new_state_name: Optional[str] = None`, `checkpoint_name: Optional[str] = None`) so `/control` can also trigger branching if desired, **and** broadcast snapshot after `save_state` / `rewind` / `restart` / `branch`.

4. **Dedicated Checkpoint & Branch REST Endpoints (Recommended for Phase 3 UI)**:
   - `GET /api/simulation/{profile_id}/checkpoints` (`?state_id=...`) -> `list[CheckpointSummaryDTO]`: Returns all checkpoints for active or specified state (with `parent_checkpoint_id`).
   - `POST /api/simulation/{profile_id}/checkpoints` (`CreateCheckpointRequest`: `checkpoint_name: Optional[str] = None`, `target_sim_time: Optional[float] = None`, `state_id: Optional[UUID] = None`) -> `CheckpointResponse` (`checkpoint: CheckpointSummaryDTO`, `snapshot: WarehouseSnapshotPayload`): Saves a manual checkpoint at live `sim_time` or historical `target_sim_time` without mutating the run, and refreshes timeline markers.
   - `POST /api/simulation/{profile_id}/checkpoints/{checkpoint_id}/branch` (`BranchCheckpointRequest`: `new_state_name: Optional[str] = None`, `activate: bool = True`) -> `BranchStateResponse` (`state: StateSummaryDTO`, `source_checkpoint_id: UUID`, `snapshot: WarehouseSnapshotPayload`): Non-destructively branches from `checkpoint_id`, activates the branched state (when `activate=True`), broadcasts via WS, and returns both full `StateSummaryDTO` lineage and `WarehouseSnapshotPayload`.
   - `POST /api/simulation/{profile_id}/states/branch` (`BranchAtTimeRequest`: `target_sim_time: float`, `new_state_name: Optional[str] = None`, `checkpoint_name: Optional[str] = None`, `state_id: Optional[UUID] = None`, `activate: bool = True`) -> `BranchStateResponse`: Non-destructively checkpoints (if needed) and branches at arbitrary scrubbed replay `target_sim_time`.

5. **Extended Statistics on Snapshot & Statistics Endpoints (for Phase 4 React UI)**:
   - `/timeline` (`TimelineResponse.series`) already serves all 5 statistics across time.
   - Add an `ExtendedStatisticsSnapshot` model (or optional defaulted fields) to:
     - `SCPReserveZoneState` (`recorder.py:176-188`): `total_cases: int = 0`, `sku_case_counts: Dict[str, int] = Field(default_factory=dict)`.
     - `WarehouseSnapshotPayload` (`recorder.py:201-219`): `extended_statistics: Optional[ExtendedSimulationStatistics] = None` (containing `high_bay_pallets_total`, `high_bay_pallets_by_item`, `scp_reserve_cases_total`, `scp_reserve_cases_by_item`, `active_repacking_stations`, `active_tpos`, `active_picking_stations`) — populated in both `LIVE` and `REPLAY` modes from `reconstruct_snapshot_at` (using `latest_sample` / live entities).
     - `WarehouseMetricsSnapshot` (`sim_service.py:164-183`): add the matching optional/defaulted extended fields.
     - Optional `GET /api/simulation/{profile_id}/statistics` (`?state_id=...&sim_time=...&max_points=...`) returning current snapshot statistics + series if Phase 4 wants a single dedicated statistics endpoint alongside `/timeline`.

---

## 5. Existing Pytest Coverage, Fixtures & Backward-Compatibility Contracts

| Test File | Fixtures & Setup Pattern | Key Contracts That Must Not Break |
|---|---|---|
| `warehouse_sim/tests/test_sim_service.py` | `temp_db_path`, `sim_manager`, `loaded_manager` (`:55-77`) | `create_state` returns `INITIALIZED` at `0.0`; `save_state` creates `MANUAL` checkpoint; `list_states` excludes snapshot states; `get_metrics()` O(1) non-blocking `< 50ms` for 100 reads while running (`:570-584`); `rewind_to_time` / `revert_to_checkpoint` / `restart_state` auto-pause (`:585-616`); exact domain exceptions (`StateNotFoundError`, `CheckpointNotFoundError`, `ProfileNotFoundError`, `InvalidRewindTargetError`, `SimulationStateConflictError`) (`:416-457`). |
| `warehouse_sim/tests/test_sim_service_recorder.py` | `temp_db_path`, `sim_manager`, `loaded_manager` (`:31-53`) | `get_snapshot()` live vs replay; `get_timeline()` returns `TimelineResponse` with `TimelinePoint` and `CHECKPOINT` markers. |
| `warehouse_sim/tests/test_sim_service_pio_config.py` | `temp_db_path`, `sim_manager`, `loaded_manager` (`:36-60`) | `get_pio_config`, `update_pio_config`, `trigger_pio_batch`, rewind/restart parity of `pio_config_json` and `exact_wave_cursor`. |
| `warehouse_sim/tests/test_api_routes.py` | `client(tmp_path)` building `FastAPI` + `RunnerRegistry` + `api_router` (`:16-31`) | `GET /api/profiles` returns list including `"default_warehouse"`; `POST /api/profiles/load` with only `profile_name` initializes `t=0.0` `INITIALIZED` state, rejects traversal `yaml_path` with `400`, missing profile with `404`; `/control` handles `set_speed`, `step`, `save_state`, `rewind`, `restart`, `409` on step-while-running, `422` invalid speed; `/timeline` returns `series` and `markers`. |
| `warehouse_sim/tests/test_api_websocket.py` | `client(tmp_path)` using `create_app(db_url=...)` (`:18-25`) | Unknown/unloaded profile closes WS with `1008`; initial snapshot on connect; `set_speed`, `step`, `scrub`, `live`, invalid command error frame; 10000x streaming cadence & `< 64 KB` / `< 100 KB` WS frame sizes (`:145-301`). |
| `warehouse_sim/tests/test_api_pio_orders.py` | `client(tmp_path)` using `create_app(db_url=..., config_dir=...)` (`:17-26`) | `/orders/config` GET/PUT, `/orders/generate`, 404/422 errors, WS broadcast on paused & initialized states. |
| `warehouse_sim/tests/test_backend_schemas.py` | Pure Pydantic v2 validation/serialization tests (`:61-951`) | `TestSavedStateAndProfileDTO` (`:205-243`), `TestLoadProfileRequest` (`:107-131`), `TestSimulationControlRequest` (`:133-166`), `_make_dummy_snapshot()` (`:61-104`), and `test_reexports_availability()` (`:437-460`) construct models **without** new Phase 2 fields — all new fields on existing DTOs/schemas **must** have defaults, and `__all__` re-exports in `schemas.py` must remain intact. |
| `warehouse_sim/tests/test_e2e_digital_twin.py` | `client(tmp_path)` using `create_app(...)` (`:25-32`) | 10000x WS cadence (`< 64 KB` frames), scrub/inspect/rewind digest parity (`:254-304`), corridor lanes/zones/order timeline, exact orders E2E. |
| `warehouse_sim/tests/test_branching_checkpoints.py` & `test_extended_statistics.py` | Isolated DBs & `SCPEngine` (`test_branching_checkpoints.py:43-1078`, `test_extended_statistics.py:40-707`) | Phase 1 invariants: `branch_from_checkpoint`, `create_checkpoint_at_time`, `branch_at_time`, SQLite migrations, `state_digest` invariance, and `high_bay_pallets_total == sum(high_bay_pallets_by_item.values())`, `scp_reserve_cases_total == sum(scp_reserve_cases_by_item.values())`. |

---

## Unknowns & Open Design Choices for Planning

1. **Historical Checkpoint Save While Running**: `SimulationManager.save_state()` currently pauses the simulation if `self.is_running` (`sim_service.py:560-561`). For Phase 2/3, saving a checkpoint at a historical `target_sim_time < clock.sim_time` *can* run without pausing the engine (via `SCPEngine.create_checkpoint_at_time` temp state), or it can pause like `save_state()` does today. Planner should decide whether `save_state(target_sim_time=...)` pauses unconditionally or preserves `RUNNING` status when `target_sim_time is not None` and `< now`.
2. **Error HTTP Status on Cross-Profile / Snapshot-State Violations**: Verify whether attempting to resume an internal `is_checkpoint_snapshot=True` state or branch a checkpoint via a mismatched `{profile_id}` URL should map to `404` (`StateNotFoundError` / `CheckpointNotFoundError`) or `409` (`SimulationStateConflictError`). Mapping snapshot-state resume / cross-profile mismatch to `404` (hidden/not found in user-visible profile states) avoids leaking internal snapshots while keeping `routes.py` error handling uniform.
3. **Statistics Exposure Shape**: Decide whether Phase 4 UI should consume the 5 extended statistics primarily from `TimelineResponse` (`/timeline`) + `WarehouseSnapshotPayload.extended_statistics` (and `SCPReserveZoneState.total_cases`/`sku_case_counts`), or also from a dedicated `GET /api/simulation/{profile_id}/statistics` endpoint. Including `extended_statistics` on `WarehouseSnapshotPayload` (with defaults) plus `GET /api/simulation/{profile_id}/timeline` already covers both live/replay single-point reads and full historical time series without breaking `< 64 KB` WS frame tests.

