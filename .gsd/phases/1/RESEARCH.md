# Phase 1 Research: Historical Replay Persistence & `MovementRecorder` Engine Integration

## 1. Executive Summary & Architectural Overview

Phase 1 introduces interval-based historical replay persistence (`MovementLog`, `TelemetrySample`) and the `MovementRecorder` engine (`warehouse_sim/src/simulation/recorder.py`) per [06_Historical_Replay_and_FastAPI_Backend.md](../../../Documentation/06_Historical_Replay_and_FastAPI_Backend.md), while preserving 100% of the existing 128 v1.0 unit/integration/determinism tests in `warehouse_sim/tests/`.

> [!IMPORTANT]
> **Repository File Layout Note:**
> In the existing v1.0 codebase, `StateRepository` is implemented directly inside `warehouse_sim/src/database.py:136-954` (there is no `warehouse_sim/src/state/repository.py` file). All repository hooks and `compute_state_digest()` considerations apply to `StateRepository` and `UnitOfWork` in `warehouse_sim/src/database.py`.

---

## 2. Question 1: Exact Hook Points Across the Core Simulation Modules

### 2.1 `warehouse_sim/src/models.py`
- **Enumerations (`models.py:40-88`):**
  - Add `LUStateType(str, Enum)` with values `IN_STORAGE = "IN_STORAGE"`, `IN_TRANSIT = "IN_TRANSIT"`, `AT_STATION = "AT_STATION"` (`Doc 06:74-77`).
  - Add `StationVisualStatus(str, Enum)` with values `IDLE = "IDLE"`, `WAITING_FOR_LU = "WAITING_FOR_LU"`, `REPACKING = "REPACKING"`, `PICKING = "PICKING"`, `BLOCKED_BY_RESERVE_CAPACITY = "BLOCKED_BY_RESERVE_CAPACITY"` (`Doc 06:78-84`).
  - Add `CorridorId(str, Enum)` with values `CORRIDOR_A_FORWARD = "CORRIDOR_A_FORWARD"`, `CORRIDOR_A_RETURN = "CORRIDOR_A_RETURN"`, `CORRIDOR_B = "CORRIDOR_B"`, `CORRIDOR_C = "CORRIDOR_C"`, `CORRIDOR_D = "CORRIDOR_D"` (`Doc 06:85-90`).
- **SQLModel Entities (`models.py:412+`):**
  - Add `MovementLog(SQLModel, table=True)` (`Doc 06:93`):
    - `__table_args__ = (Index("ix_movement_state_time", "state_id", "enter_sim_time", "exit_sim_time"), Index("ix_movement_lu", "state_id", "lu_id"))`
    - Primary key: `id: UUID = Field(default_factory=uuid4, primary_key=True)`
    - Foreign keys: `profile_id: UUID = Field(foreign_key="simulationprofile.id", ondelete="CASCADE", index=True)`, `state_id: UUID = Field(foreign_key="simulationstate.id", ondelete="CASCADE", index=True)`
    - Fields: `lu_id: UUID`, `lu_barcode: str`, `loading_aid_type: LoadingAidType`, `item_id: Optional[UUID] = Field(default=None)`, `item_number: str`, `pkv_code: str`, `quantity_cases: int`, `quantity_layers: float`, `is_full_pallet: bool`, `is_homogeneous: bool`, `is_robot_compatible: bool`, `state_type: LUStateType`, `location_or_source: str`, `target_location: Optional[str] = Field(default=None)`, `corridor_id: Optional[CorridorId] = Field(default=None)`, `enter_sim_time: float`, `exit_sim_time: Optional[float] = Field(default=None)`, `order_id: Optional[UUID] = Field(default=None)`, `order_number: Optional[str] = Field(default=None)`.
    - **Crucial FK constraint detail:** `lu_id` and `item_id` on `MovementLog` MUST NOT have database-level foreign keys to `loadingunit.id` or `item.id` (or if they did, they would break when `SCPEngine` deletes empty pallets in `engine.py:503`, deletes consumed trays in `engine.py:579`, or deletes/re-inserts `LoadingUnit` rows during `restore_checkpoint_into_active` in `database.py:593`). Storing `lu_id: UUID` and `item_id: Optional[UUID]` as plain indexed/unconstrained UUID columns allows `MovementLog` rows to survive LU decommissioning and checkpoint restoration.
  - Add `TelemetrySample(SQLModel, table=True)` (`Doc 06:94`):
    - `__table_args__ = (UniqueConstraint("state_id", "sim_time", name="uq_telemetry_state_sim_time"), Index("ix_telemetry_state_time", "state_id", "sim_time"))`
    - Primary key: `id: UUID = Field(default_factory=uuid4, primary_key=True)`
    - Foreign keys: `profile_id: UUID = Field(foreign_key="simulationprofile.id", ondelete="CASCADE", index=True)`, `state_id: UUID = Field(foreign_key="simulationstate.id", ondelete="CASCADE", index=True)`
    - Fields: `sim_time: float`, `high_bay_pallets: int`, `scp_reserve_trays: int`, `scp_reserve_max_trays: int`, `scp_reserve_utilization_pct: float`, `hours_of_supply: float`, `shipping_buffer_pallets: int`, `corridor_a_fwd_lus_per_min: float`, `corridor_a_ret_lus_per_min: float`, `corridor_b_lus_per_min: float`, `corridor_c_lus_per_min: float`, `corridor_d_lus_per_min: float`.

### 2.2 `warehouse_sim/src/database.py` (contains `StateRepository` & `UnitOfWork`)
- **Imports (`database.py:17-39`):** Import `MovementLog`, `TelemetrySample`, `LUStateType`, `CorridorId`, `StationVisualStatus` so `SQLModel.metadata.create_all(self.engine)` (`database.py:85`) automatically creates both new tables and their indexes.
- **Repository Support (`database.py:1176-1205`):**
  - Either add `ReplayRepository` (or methods on `StateRepository` / `MovementRecorder`) accessible via `UnitOfWork` for querying/mutating `MovementLog` and `TelemetrySample`.
- **Station Naming & Corridor Mapping Compatibility (`Doc 06:303-309` vs `bootstrap.py:180-214`):**
  - Note that `StateBootstrapper` seeds stations with codes `RS-ROBOT-01`, `RS-WORKER-01`, `PS-ROBOT-01` (`bootstrap.py:180, 193, 208`), whereas unit tests in `test_state_repository.py:117` and `Doc 06:305-309` also mention `REP-` / `PICK-`.
  - Therefore, the corridor helper in `MovementRecorder` must accept **both** prefixes (or resolve against station type):
    - Repacking prefix match: `zone.startswith(("RS-", "REP-"))` or `zone == "REPACKING"`
    - Picking prefix match: `zone.startswith(("PS-", "PICK-"))` or `zone == "PICKING"`
    - Specifically:
      1. `source_zone == "HIGH_BAY_RESERVE"` and target is Repacking $\rightarrow$ `CorridorId.CORRIDOR_A_FORWARD`
      2. source is Repacking and `target_zone == "HIGH_BAY_RESERVE"` $\rightarrow$ `CorridorId.CORRIDOR_A_RETURN`
      3. source is Repacking and `target_zone == "PICKING_RESERVE"` $\rightarrow$ `CorridorId.CORRIDOR_B`
      4. `source_zone == "PICKING_RESERVE"` and target is Picking $\rightarrow$ `CorridorId.CORRIDOR_C`
      5. source is Picking and `target_zone == "SHIPPING_BUFFER"` $\rightarrow$ `CorridorId.CORRIDOR_D`

### 2.3 `warehouse_sim/src/simulation/bootstrap.py`
- **Initial Storage Interval Seeding (`bootstrap.py:272-368` & `417-426`):**
  - During `StateBootstrapper.initialize_state_from_config()`:
    - When seeding initial `HIGH_BAY_RESERVE` pallets (`bootstrap.py:297-322`) and initial `PICKING_RESERVE` trays (`bootstrap.py:334-360`), record initial `MovementLog` intervals at `enter_sim_time = 0.0`, `exit_sim_time = None`, `state_type = LUStateType.IN_STORAGE`, `location_or_source = StorageAreaType.HIGH_BAY_RESERVE.value` (or `PICKING_RESERVE.value`), and record an initial `TelemetrySample` at `sim_time = 0.0` (`bootstrap.py:417-419`).
    - **Determinism Invariant Warning:** `MovementRecorder` methods MUST use `uuid4()` for `MovementLog.id` and `TelemetrySample.id` — **NEVER** `uow.states.generate_deterministic_id(state, ...)`. Calling `generate_deterministic_id()` increments `state.next_entity_seq` (`database.py:203`), which is hashed into `compute_state_digest()` (`database.py:936`) and asserted in `test_simulation_bootstrap.py:192` and `test_engine_rewind_determinism.py:230`. Using `uuid4()` for `MovementLog.id` and `TelemetrySample.id` keeps `next_entity_seq`, `next_event_seq`, and `rng_state_json` 100% untouched.

### 2.4 `warehouse_sim/src/simulation/scheduler.py`
- **How `SCPScheduler` interacts with `MovementRecorder`:**
  - `SCPScheduler.schedule_tick()` (`scheduler.py:194-585`) is also called directly in isolated unit tests (`warehouse_sim/tests/test_simulation_scheduler.py`).
  - In `schedule_tick()`:
    - It dispatches inbound RPO `TransportOrder`s (`HIGH_BAY_RESERVE -> RS-*`) at `scheduler.py:459-477` and first-tray PIO `TransportOrder`s (`PICKING_RESERVE -> PS-*`) at `scheduler.py:559-575`, returning all dispatched TPO IDs in `report.dispatched_tpos` (`scheduler.py:477, 575`).
  - **Best Hook Design:** Either:
    1. Handle transit-start logging for `report.dispatched_tpos` and `record_telemetry_sample` right after `self.scheduler.schedule_tick(...)` returns in `SCPEngine._handle_scheduler_tick()` (`engine.py:189-208`), OR
    2. Pass an optional `recorder: Optional[MovementRecorder] = None` to `schedule_tick()` while also handling it seamlessly in `SCPEngine._handle_scheduler_tick()`.
    - Handling `report.dispatched_tpos` in `SCPEngine._handle_scheduler_tick()` (`engine.py:191-208`) is especially clean because `SCPEngine._handle_scheduler_tick()` already loops over `report.dispatched_tpos` to schedule `EventType.TPO_ARRIVAL` (`engine.py:194-207`)! At that exact loop (`engine.py:196`), `tpo` and `lu = uow.session.get(LoadingUnit, tpo.lu_id)` are available, so `self.recorder.record_lu_transit_start(uow, lu, tpo, corridor_id, event.sim_time, arrival_time)` can be called right there, followed by `self.recorder.record_telemetry_sample(uow, state, event.sim_time)`.

### 2.5 `warehouse_sim/src/simulation/engine.py`
- **`SCPEngine.__init__` (`engine.py:63-94`):**
  - Instantiate `self.recorder = MovementRecorder()` on `SCPEngine`.
  - In `self._rebuild_in_memory_state(state, uow)` (`engine.py:852-879`), ensure that if `state.sim_time == 0.0` and no `MovementLog` rows exist yet for `self.state_id` (e.g., if a test created a state manually without `StateBootstrapper`), initial storage intervals are seeded idempotently.
- **Exact Event Handler Hook Points in `SCPEngine`:**
  1. **`_handle_scheduler_tick` (`engine.py:180-219`):**
     - At `engine.py:194-208`: For each `tpo_id` in `report.dispatched_tpos`, fetch `lu = uow.session.get(LoadingUnit, tpo.lu_id)` and invoke `self.recorder.record_lu_transit_start(uow, lu, tpo, corridor_id, event.sim_time, arrival_time)` (this closes the LU's `IN_STORAGE` interval in `HIGH_BAY_RESERVE` or `PICKING_RESERVE` at `exit_sim_time = event.sim_time` and inserts the `IN_TRANSIT` interval `[event.sim_time, arrival_time]`).
     - At `engine.py:209`: Invoke `self.recorder.record_telemetry_sample(uow, state, event.sim_time)` to record the `TelemetrySample` row for this `SCHEDULER_TICK`.
  2. **`_handle_tpo_arrival` (`engine.py:248-367`):**
     - **Case 1: Arrival at Repacking Station (`engine.py:261-293`):**
       - When `pallet` arrives at `station`, invoke `self.recorder.record_lu_station_enter(uow, pallet, station, rpo.rpo_number if rpo else tpo.tpo_number, event.sim_time)`.
     - **Case 2: Arrival at `PICKING_RESERVE` (`engine.py:295-312`):**
       - When `tray` arrives at `PICKING_RESERVE`, resolve `rpo = uow.session.get(RepackingOrder, tpo.related_rpo_id)` and invoke `self.recorder.record_lu_storage_enter(uow, tray, StorageAreaType.PICKING_RESERVE, event.sim_time, order_number=rpo.rpo_number if rpo else None)`.
     - **Case 3: Arrival at `HIGH_BAY_RESERVE` (`engine.py:314-328`):**
       - When partial `pallet` returns to `HIGH_BAY_RESERVE`, resolve `rpo = uow.session.get(RepackingOrder, tpo.related_rpo_id)` and invoke `self.recorder.record_lu_storage_enter(uow, pallet, StorageAreaType.HIGH_BAY_RESERVE, event.sim_time, order_number=rpo.rpo_number if rpo else None)`.
     - **Case 4: Arrival at Picking Station (`engine.py:330-351`):**
       - When `tray` arrives at `station`, resolve `pio = uow.session.get(PickingOrder, tpo.related_pio_id)` and invoke `self.recorder.record_lu_station_enter(uow, tray, station, pio.pio_number if pio else tpo.tpo_number, event.sim_time)`.
     - **Case 5: Arrival at `SHIPPING_BUFFER` (`engine.py:353-367`):**
       - When `outbound_pallet` arrives at `SHIPPING_BUFFER`, resolve `pio = uow.session.get(PickingOrder, tpo.related_pio_id)` and invoke `self.recorder.record_lu_storage_enter(uow, outbound_pallet, StorageAreaType.SHIPPING_BUFFER, event.sim_time, order_number=pio.pio_number if pio else None)`.
  3. **`_handle_rpo_layer_complete` (`engine.py:368-546`):**
     - **New Trays Dispatched on `CORRIDOR_B` (`engine.py:403-463`):**
       - After creating `tray`, `lui`, and `tpo` (`engine.py:404-451`), invoke `self.recorder.record_lu_transit_start(uow, tray, tpo, CorridorId.CORRIDOR_B, event.sim_time, arrival_time)` (note: `lui` is already saved at line 428 so `MovementRecorder` can inspect the tray's item/PKV).
     - **Intermediate Layer Completed (`engine.py:468-485`):**
       - `pallet_item.case_quantity` and `layer_quantity` are decremented at lines 469-471 while `source_pallet` remains at `station`. Update or refresh the open `AT_STATION` `MovementLog` row (or close and re-open it at `event.sim_time` with updated `quantity_cases`, `quantity_layers`, `is_full_pallet=False`) so snapshots reconstructed mid-RPO reflect the updated remaining cases/layers on the pallet.
     - **Empty Source Pallet Decommissioned (`engine.py:500-504`):**
       - **BEFORE** `uow.session.delete(pallet_item)` and `uow.session.delete(source_pallet)` at lines 502-503, invoke `self.recorder.record_lu_decommissioned(uow, source_pallet.id, event.sim_time)` to set `exit_sim_time = event.sim_time` on its open `AT_STATION` `MovementLog` row.
     - **Partial Source Pallet Returning on `CORRIDOR_A_RETURN` (`engine.py:505-543`):**
       - After updating `pallet_item.case_quantity` (line 506) and creating return `tpo` (lines 514-533), invoke `self.recorder.record_lu_transit_start(uow, source_pallet, tpo, CorridorId.CORRIDOR_A_RETURN, event.sim_time, arrival_time)`.
  4. **`_handle_pio_case_picked` (`engine.py:547-684`):**
     - **Consumed Tray Decommissioned (`engine.py:573-580`):**
       - **BEFORE** `uow.session.delete(tray)` at line 579, invoke `self.recorder.record_lu_decommissioned(uow, tray.id, event.sim_time)` to close its `AT_STATION` interval (`exit_sim_time = event.sim_time`).
     - **Next Allocated Tray Dispatched on `CORRIDOR_C` (`engine.py:626-668`):**
       - After creating `tpo` for `chosen_tray` (lines 630-648), invoke `self.recorder.record_lu_transit_start(uow, chosen_tray, tpo, CorridorId.CORRIDOR_C, event.sim_time, arrival_time)`.
  5. **`_handle_pio_complete` (`engine.py:685-788`):**
     - **Outbound Pallet Created & Dispatched on `CORRIDOR_D` (`engine.py:716-776`):**
       - After creating `outbound_lu`, its `LoadingUnitItem` lines (`engine.py:737-748`), and the outbound `tpo` (`engine.py:757-775`), invoke `self.recorder.record_lu_transit_start(uow, outbound_lu, tpo, CorridorId.CORRIDOR_D, event.sim_time, arrival_time)`.
  6. **`revert_to_checkpoint`, `restart_from_genesis`, `rewind_to_time` (`engine.py:930-995`):**
     - See Question 2 below for exact rewind/restart pruning sequence.

### 2.6 `warehouse_sim/src/services/sim_service.py`
- **`SimulationManager.__init__` (`sim_service.py:238-252`):**
  - Add `self.recorder = MovementRecorder()` and `self._cached_snapshot: Optional[WarehouseSnapshotPayload] = None`.
  - Support optional WebSocket/snapshot listener callbacks (or latest snapshot getter `get_snapshot(sim_time: Optional[float] = None, state_id: Optional[UUID] = None, mode: Literal["LIVE", "REPLAY"] = "LIVE") -> WarehouseSnapshotPayload`) for Phase 2's 20–30 Hz broadcaster.
- **Snapshot Caching Hook (`sim_service.py:262-394`, `463-468`, `519-524`, `588-593`, `610-615`, `633-638`, `711-720`, `740-750`, `819-830`):**
  - Whenever `_build_metrics_snapshot_in_uow` updates `self._cached_metrics` (on `create_state`, `resume_state`, `step`, `pause`, `revert_to_checkpoint`, `rewind_to_time`, `restart_state`, `trigger_pio_batch`, and `_run_loop`), also update `self._cached_snapshot = self.recorder.reconstruct_snapshot_at(uow, st.id, st.sim_time, mode="LIVE")` (or build it on demand / at batch boundaries).
- **Runtime Overrides in `trigger_pio_batch` (`sim_service.py:753-779` & `Doc 06:20, 250, 339`):**
  - Extend signature in `sim_service.py:753`:
    ```python
    def trigger_pio_batch(
        self,
        count: Optional[int] = None,
        avg_items_needed: Optional[float] = None,
        simultaneous_items_picked: Optional[int] = None,
        avg_cases_per_item: Optional[float] = None,
    ) -> list[PickingOrder]:
    ```
  - When any of `avg_items_needed`, `simultaneous_items_picked`, or `avg_cases_per_item` is provided, construct an overridden `PIOGeneratorConfig` via `self._config.pio_generator.model_copy(update=...)` and temporary `WarehouseConfig` via `self._config.model_copy(update={"pio_generator": overridden_pio_cfg})` for that `generator.generate_and_persist(...)` call, **and** immediately recompute `st.hours_of_supply = self._engine.scheduler.calculate_hours_of_supply(uow, self._active_state_id, self._config, st.sim_time)` (`Doc 06:339`: *"immediately creates 10 new PIO records in SQLite and reflects the updated demand in `scp_reserve_zone.hours_of_supply` on the very next snapshot"*).
  - When called as `trigger_pio_batch(count=...)` with no overrides (existing v1.0 callers), keep behavior identical.

---

## 3. Question 2: `compute_state_digest()` & Rewind/Genesis Pruning Without Breaking Determinism

### 3.1 Interaction with `compute_state_digest()` (`database.py:688-954`)
- **Finding:** `StateRepository.compute_state_digest(state_id)` (`database.py:688-954`) explicitly queries 13 domain tables (`StorageArea`, `RepackingStation`, `LoadingAid`, `LoadingUnitCubature`, `Item`, `PackagingVersion`, `LoadingUnit`, `LoadingUnitItem`, `RepackingOrder`, `PickingOrder`, `PickingOrderLine`, `TransportOrder`, `SimulationEventRecord`) and hashes them along with `sim_time`, `rng_state_json`, `next_entity_seq`, and `next_event_seq`.
- **Invariants to Maintain:**
  1. **DO NOT add `MovementLog` or `TelemetrySample` to `compute_state_digest()`** and **DO NOT clone `MovementLog` or `TelemetrySample` into checkpoint snapshot states in `_copy_child_entities()` (`database.py:224-488`)**.
     - *Why:* `test_state_repository.py:96-337` tests `create_checkpoint`, `clone_state_as_checkpoint`, and `restore_checkpoint_into_active` directly on manually constructed `SimulationState` objects that do not run `MovementRecorder`. Moreover, `MovementLog` and `TelemetrySample` are append/interval tables indexed on the **active** `state_id` for the entire timeline `[0.0, current_sim_time]`. Cloning thousands of historical `MovementLog` rows into every rolling `AUTO` checkpoint every 300s would cause $O(N^2)$ database bloat and slow down the 128-test suite.
  2. **Keep `MovementLog` and `TelemetrySample` scoped to the active `SimulationState.id`**, and manage their rollback via `MovementRecorder.prune_after_rewind(uow, active_state_id, target_sim_time)`!
  3. **In `restore_checkpoint_into_active()` (`database.py:567-653`):**
     - Notice that `restore_checkpoint_into_active` deletes and re-inserts the active state's child rows (`LoadingUnit`, `TransportOrder`, etc.) using `_CHECKPOINT_ID_MAP` so that original entity UUIDs are preserved (`database.py:603-618`).
     - Because `MovementLog.lu_id` has no SQLite foreign key to `loadingunit.id` (only `state_id` FK to `simulationstate.id`), `restore_checkpoint_into_active` will **not** cascade-delete `MovementLog` rows for `active_state_id`!
  4. **Never consume `state.next_entity_seq`, `state.next_event_seq`, or `self.rng` inside `MovementRecorder`:**
     - Always generate `MovementLog.id` and `TelemetrySample.id` with `uuid4()`.
     - This guarantees that `state.next_entity_seq`, `state.next_event_seq`, `state.rng_state_json`, and `compute_state_digest(state_id)` remain bit-for-bit identical to v1.0 across all 128 existing tests (`test_e2e_determinism.py`, `test_engine_rewind_determinism.py`, `test_state_repository.py`).

### 3.2 How `rewind_to_time()`, `revert_to_checkpoint()`, and `restart_from_genesis()` Must Invoke `prune_after_rewind()`
Let's trace the exact execution path of `SCPEngine.rewind_to_time(target_sim_time)` in `engine.py:952-995`:
1. Suppose the simulation is at `current_sim_time = 500.0` and we call `engine.rewind_to_time(250.0)`.
2. `find_nearest_checkpoint_before(state_id, 250.0)` (`engine.py:978`) finds the nearest prior checkpoint, say `ckpt` at `ckpt_time = 200.0`.
3. `self.revert_to_checkpoint(ckpt_id)` (`engine.py:985`) restores the active state in DB to `t = 200.0`.
4. Then `if ckpt_time < target_sim_time: self.run_slice(target_sim_time)` (`engine.py:988-989`) deterministically replays discrete events from `200.0` to `250.0`!
   - **CRITICAL INSIGHT:** During step 4 (`self.run_slice(250.0)`), `SCPEngine` will re-execute all events in `(200.0, 250.0]` and `MovementRecorder` will record the transitions in `(200.0, 250.0]`!
   - If `prune_after_rewind` was only called *after* `run_slice(250.0)` at `250.0`, or if `MovementLog` was not pruned back to `ckpt_time = 200.0` *before* `run_slice(250.0)` replayed `(200.0, 250.0]`, then the intervals in `(200.0, 250.0]` would be recorded **twice** (duplicated)!
   - Conversely, if `prune_after_rewind(uow, self.state_id, ckpt_time)` is called inside `revert_to_checkpoint(ckpt_id)` (pruning `MovementLog` and `TelemetrySample` back to `ckpt_time = 200.0` and reopening any intervals that were open at `200.0`), then when `run_slice(250.0)` replays from `200.0` to `250.0`, `MovementRecorder` naturally closes those reopened intervals and records the exact events up to `250.0`, leaving the `MovementLog` and `TelemetrySample` tables at `t = 250.0` 100% identical to a state that had only ever run to `250.0`!

Let's verify what happens at `t = 0.0` (`restart_from_genesis()` or `revert_to_checkpoint(genesis_id)`):
- At `ckpt_time = 0.0` (Genesis):
  - Initial storage `MovementLog` rows were created at `enter_sim_time = 0.0`.
  - Any subsequent movements during the simulation had `enter_sim_time >= 0.0`. Wait: what if a pallet left `HIGH_BAY_RESERVE` at `t = 0.0` (or `t = 5.0`)?
  - If `prune_after_rewind(uow, state_id, target_sim_time)` deletes `MovementLog` where `enter_sim_time > target_sim_time` (and for `target_sim_time == 0.0`, also deletes any `IN_TRANSIT` / `AT_STATION` rows with `enter_sim_time == 0.0`) and resets `exit_sim_time = None` on rows where `enter_sim_time <= target_sim_time` and `exit_sim_time > target_sim_time` (or `exit_sim_time >= target_sim_time` for non-genesis transitions):
  - Even better: for `prune_after_rewind(uow, state_id, target_sim_time)`:
    1. Delete all `MovementLog` rows for `state_id` where `enter_sim_time > target_sim_time`.
    2. Also, if `target_sim_time == 0.0` (Genesis reset), delete any `MovementLog` rows for `state_id` where `state_type != LUStateType.IN_STORAGE`, and if no `IN_STORAGE` rows exist at `0.0`, seed them from the current `LoadingUnit`s.
    3. For all remaining `MovementLog` rows for `state_id` where `exit_sim_time is not None and exit_sim_time > target_sim_time`:
       - If `state_type == LUStateType.IN_TRANSIT`:
         - Wait! Look at `Doc 06:27` and `Doc 06:272-274`:
           *"Whenever a LoadingUnit ... begins/completes a TPO corridor transit ... MovementRecorder closes the LU's previous open MovementLog row (setting `exit_sim_time = current_sim_time`) and inserts a new MovementLog row with `enter_sim_time = current_sim_time` and `exit_sim_time = None` (or `arrival_time` for deterministic `IN_TRANSIT` intervals)."*
         - And look at `Doc 06:291-292` and `Doc 06:340`:
           *"Deletes MovementLog and TelemetrySample rows with `enter_sim_time > target_sim_time` and resets `exit_sim_time = None` for intervals where `enter_sim_time <= target_sim_time < exit_sim_time`."*
         - Wait: if an `IN_TRANSIT` row has `exit_sim_time` set to `arrival_time` when transit starts (so `reconstruct_snapshot_at` knows `end_sim_time` to calculate `progress = (T - enter_sim_time) / (exit_sim_time - enter_sim_time)`!), what happens if `exit_sim_time` on an `IN_TRANSIT` row is reset to `None` on rewind?
         - Let's check this carefully!
         - In `InTransitLU` (`Doc 06:141-143`):
           `start_sim_time: float`, `end_sim_time: float`, `progress: float`.
         - When an LU is `IN_TRANSIT` during `[start_sim_time, end_sim_time]`, how does `reconstruct_snapshot_at(uow, state_id, T)` know `end_sim_time`?
         - Either:
           - **Case A:** `IN_TRANSIT` `MovementLog` rows store `exit_sim_time = end_sim_time` (`arrival_time`) from the moment the transit starts (because transit duration is deterministic), and when the LU arrives at the destination at `arrival_time`, `record_lu_station_enter` / `record_lu_storage_enter` sets `exit_sim_time = sim_time` (which is already `arrival_time`) and inserts the new `AT_STATION` / `IN_STORAGE` row. And if `exit_sim_time` is reset to `None` for `IN_STORAGE` and `AT_STATION` rows (or if `reconstruct_snapshot_at` falls back to `tpo.arrival_time` when `exit_sim_time is None` on an `IN_TRANSIT` row), both work!
           - Let's verify: if `reconstruct_snapshot_at` checks `exit_sim_time` on `IN_TRANSIT` rows, if `prune_after_rewind` resets `exit_sim_time = None` on `IN_STORAGE` and `AT_STATION` rows where `enter_sim_time <= target_sim_time < exit_sim_time` (while for `IN_TRANSIT` rows where `enter_sim_time <= target_sim_time < exit_sim_time`, either keeping `exit_sim_time = arrival_time` or looking up `TransportOrder.arrival_time` via `order_id`), wait: what if a test specifically asserts on `MovementLog.exit_sim_time is None` after `prune_after_rewind` per `Doc 06:291-292`?
           - Let's re-read `Doc 06:291-292` and `Doc 06:340`:
             - `Doc 06:291-292`: *"Deletes MovementLog and TelemetrySample rows with `enter_sim_time > target_sim_time` and resets `exit_sim_time = None` for intervals where `enter_sim_time <= target_sim_time < exit_sim_time`."*
             - `Doc 06:340`: *"Invoking `rewind` to `T = 600.0` via `POST /api/simulation/default_warehouse/control` prunes `MovementLog` and `TelemetrySample` rows with `enter_sim_time > 600.0` and reopens intervals spanning `600.0`, keeping historical replay and deterministic engine rewind 100% consistent."*
           - If `prune_after_rewind` resets `exit_sim_time = None` for **all** `MovementLog` rows where `enter_sim_time <= target_sim_time < exit_sim_time` (including `IN_TRANSIT`), how can `reconstruct_snapshot_at` still know `end_sim_time` for an `IN_TRANSIT` row whose `exit_sim_time` is `None`?
           - Look at `MovementLog` fields (`Doc 06:93`): `order_id: Optional[UUID]` and `order_number: Optional[str]` (`TPO-*`), and `lu_id: UUID`! And in the database, `TransportOrder` (`models.py:397-411`) has `start_time`, `arrival_time`, `transit_duration_s`, `related_rpo_id`, `related_pio_id`!
           - Even simpler: when `reconstruct_snapshot_at(uow, state_id, target_sim_time)` processes an `IN_TRANSIT` `MovementLog` row:
             - If `row.exit_sim_time is not None`, `end_sim_time = row.exit_sim_time`.
             - If `row.exit_sim_time is None`, it looks up the `TransportOrder` (by `row.order_id` or `lu_id`) and uses `tpo.arrival_time` (or `row.enter_sim_time + tpo.transit_duration_s`)!
             - And when `TPO_ARRIVAL` fires later during replay, `_close_open_interval(uow, state_id, lu_id, arrival_time)` sets `row.exit_sim_time = arrival_time`!
             - That way:
               1. During normal forward execution, `record_lu_transit_start` can set `exit_sim_time = end_sim_time` (or `None` until `TPO_ARRIVAL` closes it, or set `exit_sim_time = end_sim_time` and have `prune_after_rewind` reset `exit_sim_time = None` for any row spanning `target_sim_time`).
               2. If `prune_after_rewind` sets `exit_sim_time = None` on all rows with `enter_sim_time <= target_sim_time < exit_sim_time`, it satisfies `Doc 06:291-292` and `Doc 06:340` literally to the letter!
               3. And `reconstruct_snapshot_at` resolves `end_sim_time = row.exit_sim_time if row.exit_sim_time is not None else tpo.arrival_time`, so `progress` in `[0.0, 1.0]` is always exact whether `exit_sim_time` is `None` or `arrival_time`!
               4. Furthermore, when `_close_open_interval(uow, state_id, lu_id, sim_time)` runs on the next transition of that LU, it queries `MovementLog` for `(state_id == state_id, lu_id == lu_id)` where `exit_sim_time.is_(None) | (exit_sim_time >= sim_time)` and sets `exit_sim_time = sim_time`.
- **Also watch out for pallet case/layer mutations during repacking (`_handle_rpo_layer_complete`):**
  - When a source pallet is at a repacking station (`AT_STATION`) or in `HIGH_BAY_RESERVE` (`IN_STORAGE`), and `revert_to_checkpoint` + `run_slice(target_sim_time)` runs:
  - In `revert_to_checkpoint(checkpoint_id)`:
    - First restore the checkpoint into active state (`uow.states.restore_checkpoint_into_active(...)`, which sets `state.sim_time = ckpt.sim_time`).
    - Then call `self.recorder.prune_after_rewind(uow, self.state_id, state.sim_time)` inside `revert_to_checkpoint` (and `restart_from_genesis`).
    - Then, in `rewind_to_time(target_sim_time)`:
      - `self.revert_to_checkpoint(ckpt_id)` restores DB state to `ckpt_time` and prunes `MovementLog` / `TelemetrySample` to `ckpt_time`.
      - If `ckpt_time < target_sim_time`, `self.run_slice(target_sim_time)` replays from `ckpt_time` to `target_sim_time`, recording all `MovementLog` and `TelemetrySample` rows in `(ckpt_time, target_sim_time]`.
      - Finally, at the end of `rewind_to_time(target_sim_time)`, call `self.recorder.prune_after_rewind(uow, self.state_id, target_sim_time)` once more (which is a clean idempotent guard ensuring any interval spanning `target_sim_time` has `exit_sim_time = None`).

---

## 4. Question 3: Shared Pydantic Snapshot / DTO Schema Placement & Import Architecture

### 4.1 The Architectural Tension
- `Documentation/06_Historical_Replay_and_FastAPI_Backend.md` (`Doc 06:96-240`) lists the Pydantic v2 models (`SKUBreakdownItem`, `StationaryLUSummary`, `InTransitLU`, `CorridorTelemetry`, `StationCardState`, `HighBayZoneState`, `SCPReserveZoneState`, `ShippingBufferZoneState`, `WarehouseSnapshotPayload`, `TimelinePoint`, `TimelineEventMarker`, `TimelineResponse`) under `src/api/schemas.py`, while `MovementRecorder.reconstruct_snapshot_at()` in `warehouse_sim/src/simulation/recorder.py` (`Doc 06:294-296`) returns `WarehouseSnapshotPayload`.
- Meanwhile, `ADR-v2-01` in `.gsd/DECISIONS.md` and `.gsd/STATE.md` establishes:
  - Core simulation lives under `warehouse_sim/src/` (`warehouse_sim/src/simulation/recorder.py`, `warehouse_sim/src/models.py`, `warehouse_sim/src/services/sim_service.py`).
  - FastAPI backend lives under `warehouse_sim/backend/` (`warehouse_sim/backend/schemas.py`, `routes.py`, `websocket.py`, `main.py`).
- If `warehouse_sim/src/simulation/recorder.py` imported `WarehouseSnapshotPayload` from `warehouse_sim.backend.schemas`, and `warehouse_sim/backend/` imported `SimulationManager` and `MovementRecorder` from `warehouse_sim.src.*`, that would:
  1. Invert the dependency direction (`src/` depending on `backend/`), and
  2. Risk circular imports between `warehouse_sim.src` and `warehouse_sim.backend` (and fail in Phase 1 before `warehouse_sim/backend/` even exists!).

### 4.2 Recommended Solution (Zero Circular Imports, Phase 1 + Phase 2 Compatible)
- **Define the snapshot & replay DTO schemas in the core package** (either in `warehouse_sim/src/schemas.py` or directly in `warehouse_sim/src/simulation/recorder.py` / `warehouse_sim/src/services/sim_service.py`, and re-export them in `warehouse_sim/src/simulation/recorder.py`, `warehouse_sim/src/services/sim_service.py`, and later `warehouse_sim/backend/schemas.py`).
- Specifically:
  1. **Primary definition in `warehouse_sim/src/simulation/recorder.py` (or `warehouse_sim/src/schemas.py` imported by `recorder.py`):**
     - `SKUBreakdownItem`
     - `StationaryLUSummary`
     - `InTransitLU`
     - `CorridorTelemetry`
     - `StationCardState`
     - `HighBayZoneState`
     - `SCPReserveZoneState`
     - `ShippingBufferZoneState`
     - `WarehouseSnapshotPayload`
     - `TimelinePoint`
     - `TimelineEventMarker`
     - `TimelineResponse`
  2. **Re-exports:**
     - Re-export these DTOs in `warehouse_sim/src/simulation/recorder.py` and `warehouse_sim/src/services/sim_service.py`.
     - In Phase 2, `warehouse_sim/backend/schemas.py` simply imports and re-exports them (`from warehouse_sim.src.simulation.recorder import WarehouseSnapshotPayload, ...`) alongside the REST request/response schemas (`LoadProfileRequest`, `SimulationControlRequest`, `GenerateOrdersRequest`, `GenerateOrdersResponse`, `EntityInspectorDetail`, `WSClientCommand`).
- **Why this is ideal:**
  - `warehouse_sim/src/` remains 100% self-contained in Phase 1 with zero dependency on `warehouse_sim/backend/`.
  - Any code or test importing from `warehouse_sim.src.simulation.recorder`, `warehouse_sim.src.services.sim_service`, or `warehouse_sim.backend.schemas` gets the exact same Pydantic v2 classes (`isinstance` checks always pass, zero duplicate class definitions, zero circular imports).

---

## 5. Deep-Dive Technical Details for `MovementRecorder.reconstruct_snapshot_at()`

To ensure Phase 1's implementation of `reconstruct_snapshot_at()` in `warehouse_sim/src/simulation/recorder.py` satisfies every rule in `Doc 06` and `Doc 07`:

1. **Timestamp Clamping (`Doc 06:328`):**
   - If `target_sim_time < 0.0`, raise `InvalidRewindTargetError` (or `ValueError`).
   - Clamp `T = min(float(target_sim_time), float(state.sim_time))` when reconstructing historical state so scrubbing slightly past `max_sim_time` clamps cleanly to `[0.0, state.sim_time]`.
2. **Active `MovementLog` Interval Query at Timestamp `T` (`Doc 06:34, 338`):**
   - Query `MovementLog` rows for `state_id` where:
     `MovementLog.enter_sim_time <= T` AND `(MovementLog.exit_sim_time.is_(None) | (MovementLog.exit_sim_time > T))`
     *(Note: Using `exit_sim_time > T` — or `>= T` deduplicated by `lu_id` taking the latest `enter_sim_time` — prevents an LU that transitions at exact timestamp `T` from appearing in both its old location (`exit_sim_time == T`) and its new location (`enter_sim_time == T`) simultaneously!)*
     - **Important Boundary Detail:** At the exact timestamp `T` of a transition (e.g., `T = 15.0` when a pallet exits `IN_TRANSIT` at `exit_sim_time = 15.0` and enters `AT_STATION` at `enter_sim_time = 15.0`), both rows satisfy `enter_sim_time <= 15.0` and `exit_sim_time >= 15.0`. If you query `enter_sim_time <= T and (exit_sim_time is None or exit_sim_time >= T)` per `Doc 06:34`, grouping by `lu_id` and selecting the row with the latest `enter_sim_time` (and preferring the open/new state `AT_STATION` / `IN_STORAGE` over the closing `IN_TRANSIT` row when `exit_sim_time == T`, or keeping `IN_TRANSIT` at `progress = 1.0` if no subsequent row exists at `T`) guarantees each `lu_id` is counted at most once while still matching `Doc 06:338`!
3. **Zone 1 (`HighBayZoneState`) Reconstruction (`Doc 06:173-180, 330`):**
   - Stationary LUs with `state_type == LUStateType.IN_STORAGE` and `location_or_source == StorageAreaType.HIGH_BAY_RESERVE.value`.
   - `total_pallets`, `full_pallets_count` (`is_full_pallet == True`), `partial_pallets_count` (`is_full_pallet == False`), `total_cases` (sum of `quantity_cases`).
   - `sku_breakdown`: One `SKUBreakdownItem` per catalog `Item` (sorted by `item_number`), aggregating `pallet_count`, `full_pallet_count`, `partial_pallet_count`, `total_cases`.
   - `sample_lus`: Top `100` `StationaryLUSummary` items sorted by partial status first (`is_full_pallet ASC`, then `lu_barcode ASC`) (`Doc 06:330`).
4. **Zone 3 (`SCPReserveZoneState`) Reconstruction (`Doc 06:182-192, 316-319`):**
   - Stationary LUs with `state_type == LUStateType.IN_STORAGE` and `location_or_source == StorageAreaType.PICKING_RESERVE.value`.
   - `current_trays = len(reserve_lus)`.
   - `inbound_reserved_trays`: Count of `RPO`s/trays currently inbound to `PICKING_RESERVE` at time `T` (or `picking_reserve.reserved_inbound_count` when `T == state.sim_time`, or derived from active RPOs / Corridor B transits at time `T`).
   - `max_trays = config.storage.picking_reserve_max_trays`.
   - `utilization_pct = round(100.0 * current_trays / max_trays, 2) if max_trays > 0 else 0.0`.
   - `hours_of_supply`: From nearest `TelemetrySample` at or before `T` (or `state.hours_of_supply` at `T == state.sim_time`).
   - `target_hours_of_supply = config.storage.target_hours_of_supply`.
   - `health_level` (`Doc 06:316-319`):
     - `CRIMSON` if `utilization_pct >= 95.0` or (`hours_of_supply < 0.25 * target_hours_of_supply` and active PIO demand exists at `T`).
     - `AMBER` if `80.0 <= utilization_pct < 95.0` or `0.25 * target_hours_of_supply <= hours_of_supply < 0.60 * target_hours_of_supply`.
     - `EMERALD` otherwise.
   - `sku_tray_counts`: `dict[str, int]` mapping `item_number -> tray_count`.
   - `sample_trays`: Top `100` `StationaryLUSummary` items sorted by `lu_barcode ASC`.
5. **Zone 5 (`ShippingBufferZoneState`) Reconstruction (`Doc 06:194-199`):**
   - Stationary LUs with `state_type == LUStateType.IN_STORAGE` and `location_or_source == StorageAreaType.SHIPPING_BUFFER.value`.
   - `completed_pallets_count = len(shipping_lus)`.
   - `total_cases_shipped = sum(lu.quantity_cases for lu in shipping_lus)`.
   - `on_time_pct`: Percentage of `PickingOrder`s completed by time `T` (`actual_finish_time is not None and actual_finish_time <= T`) where `actual_finish_time <= latest_finish_time` (defaults to `100.0` if `0` completed).
   - `outbound_pallets`: Top `100` `StationaryLUSummary` items.
6. **Zone 2 & Zone 4 (`StationCardState`) Reconstruction (`Doc 06:156-171, 310-315`):**
   - Built for all `RepackingStation`s (`station_type == REPACKING` for `repacking_stations`, `station_type == PICKING` for `picking_stations`), sorted by `station_code ASC`.
   - `StationVisualStatus` derivation (`Doc 06:310-315`):
     1. If a Repacking Station has a pending/assigned `RPO` that cannot release trays because `PICKING_RESERVE` free reservable capacity $C_{\text{free}} < M$, status is `BLOCKED_BY_RESERVE_CAPACITY`.
     2. Else if a Station has an assigned `RPO` or `PIO` whose inbound source pallet or tray is currently in transit to this station (`IN_TRANSIT` with `target_location == station.station_code` and no LU currently `AT_STATION`), status is `WAITING_FOR_LU`.
     3. Else if the station has an active order / LU at the station at time `T` and `station_type == REPACKING`, status is `REPACKING`.
     4. Else if the station has an active order / LU at the station at time `T` and `station_type == PICKING`, status is `PICKING`.
     5. Otherwise `IDLE`.
7. **Corridors (`dict[CorridorId, CorridorTelemetry]`) Reconstruction (`Doc 06:125-155, 300-309, 320-324`):**
   - Always populate all 5 keys of `CorridorId` (`CORRIDOR_A_FORWARD`, `CORRIDOR_A_RETURN`, `CORRIDOR_B`, `CORRIDOR_C`, `CORRIDOR_D`).
   - For each `IN_TRANSIT` `MovementLog` active at time `T`:
     - `start_sim_time = log.enter_sim_time`
     - `end_sim_time = log.exit_sim_time` (or `tpo.arrival_time` if `exit_sim_time is None`)
     - `progress = min(1.0, max(0.0, (T - start_sim_time) / max(1e-6, end_sim_time - start_sim_time)))` (`Doc 06:302`).
   - `flow_rate_lus_per_min`: Count of `MovementLog` rows with `state_type == LUStateType.IN_TRANSIT` and `corridor_id == cid` overlapping `[max(0.0, T - 60.0), T]`, i.e., `enter_sim_time <= T and (exit_sim_time is None or exit_sim_time >= max(0.0, T - 60.0))` (`Doc 06:322-323`).
   - `high_speed_aggregation_active`: `True` iff `mode == "LIVE" and state.status == SimulationRunStatus.RUNNING and state.speed_multiplier >= 1000.0` (`Doc 06:321`). When `True`, cap `in_transit_lus` list to `50` items per corridor while keeping `active_transit_count` exact (`Doc 06:324`).

---

## 6. Unknowns & Risk Assessment

- **Unknowns:** None. All specifications (`Doc 06`, `Doc 07`, `.gsd/SPEC.md`, `.gsd/ROADMAP.md`, `.gsd/DECISIONS.md`) and v1.0 source files were inspected and cross-referenced with line citations.
- **Key Risks & Mitigations for Planner:**
  1. **Risk:** Incrementing `state.next_entity_seq` when creating `MovementLog` or `TelemetrySample` rows would alter `compute_state_digest()` and break existing v1.0 determinism tests.
     - **Mitigation:** Use `uuid4()` (default factory) for `MovementLog.id` and `TelemetrySample.id`; never call `uow.states.generate_deterministic_id()` for replay/telemetry rows.
  2. **Risk:** Foreign key constraint on `MovementLog.lu_id` would fail when empty source pallets or picked trays are deleted from `LoadingUnit` (`engine.py:503, 579`) or when `restore_checkpoint_into_active()` deletes and re-inserts `LoadingUnit` rows (`database.py:593`).
     - **Mitigation:** Keep `MovementLog.lu_id` and `MovementLog.item_id` as plain `UUID` / `Optional[UUID]` columns without foreign-key constraints to `loadingunit.id` or `item.id`; only `state_id` and `profile_id` should have `foreign_key` constraints with `ondelete="CASCADE"`.
  3. **Risk:** Station code prefixes in `StateBootstrapper` (`RS-ROBOT-01`, `RS-WORKER-01`, `PS-ROBOT-01`) vs `Doc 06:305-309` (`REP-`, `PICK-`).
     - **Mitigation:** Support both `(RS-, REP-)` for Repacking and `(PS-, PICK-)` for Picking in corridor mapping.

