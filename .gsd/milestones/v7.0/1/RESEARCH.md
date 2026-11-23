# Phase 1 Research — Branching Checkpoints & Extended Statistics Persistence Core

**Phase:** 1  
**Discovery Level:** 2  
**Status:** Complete  

---

## 1. Current Modeling, Auto-Migrations, and State Cloning/Restoration (`models.py` & `database.py`)

### 1.1 Entity Schemas (`warehouse_sim/src/models.py`)
- **`SimulationState` (`warehouse_sim/src/models.py:124-143`)**:
  - Table `simulationstate`, primary key `id: UUID`.
  - Tracks `profile_id: UUID` (FK `simulationprofile.id`), `genesis_checkpoint_id: Optional[UUID] = None` (unconstrained UUID reference to avoid circular foreign-key cascade conflicts with `simulationcheckpoint`), `state_name: str`, `is_checkpoint_snapshot: bool = False`, `sim_time: float = 0.0`, `speed_multiplier: float = 1.0`, `status: SimulationRunStatus = INITIALIZED`, `hours_of_supply: float = 0.0`, `master_seed: int = 42`, `rng_state_json: str = "{}"`, `pio_config_json: str = "{}"`, `exact_wave_cursor: int = 0`, `next_entity_seq: int = 1`, `next_event_seq: int = 1`, `state_digest: str = ""`, `created_at: datetime`, `updated_at: datetime`.
  - **Missing for v7.0:** `parent_state_id: Optional[UUID] = Field(default=None, index=True)` and `parent_checkpoint_id: Optional[UUID] = Field(default=None, index=True)`.
- **`SimulationCheckpoint` (`warehouse_sim/src/models.py:145-155`)**:
  - Table `simulationcheckpoint`, primary key `id: UUID`.
  - Tracks `active_state_id: UUID` (FK `simulationstate.id`, `ondelete="CASCADE"`), `snapshot_state_id: UUID` (FK `simulationstate.id`, `ondelete="CASCADE"`), `checkpoint_name: str`, `checkpoint_type: CheckpointType` (`GENESIS`, `AUTO`, `MANUAL`), `sim_time: float = 0.0`, `event_seq_at_snapshot: int = 0`, `state_digest: str = ""`, `created_at: datetime`.
  - **Missing for v7.0:** `parent_checkpoint_id: Optional[UUID] = Field(default=None, index=True)`.
- **`MovementLog` (`warehouse_sim/src/models.py:444-480`)**:
  - Table `movementlog`, composite indexes `ix_movement_state_time (state_id, enter_sim_time, exit_sim_time)` and `ix_movement_lu (state_id, lu_id)`.
  - Tracks `id: UUID`, `profile_id: UUID` (FK `simulationprofile.id` CASCADE), `state_id: UUID` (FK `simulationstate.id` CASCADE), `lu_id: UUID` (unconstrained FK so historical logs survive LU deletion/decommissioning), `lu_barcode: str`, `loading_aid_type: LoadingAidType`, `item_id: Optional[UUID]`, `item_number: str`, `pkv_code: str`, `quantity_cases: int`, `quantity_layers: float`, `is_full_pallet: bool`, `is_homogeneous: bool`, `is_robot_compatible: bool`, `state_type: LUStateType` (`IN_STORAGE`, `IN_TRANSIT`, `AT_STATION`, `DECOMMISSIONED`), `location_or_source: str`, `target_location: Optional[str]`, `corridor_id: Optional[CorridorId]`, `enter_sim_time: float`, `exit_sim_time: Optional[float]`, `order_id: Optional[UUID]`, `order_number: Optional[str]`, `lane_index: Optional[int]`.
- **`TelemetrySample` (`warehouse_sim/src/models.py:482-505`)**:
  - Table `telemetrysample`, `UniqueConstraint("state_id", "sim_time", name="uq_telemetry_state_sim_time")` and `Index("ix_telemetry_state_time", "state_id", "sim_time")`.
  - Tracks `id: UUID`, `profile_id: UUID` (FK `simulationprofile.id` CASCADE), `state_id: UUID` (FK `simulationstate.id` CASCADE), `sim_time: float`, `high_bay_pallets: int`, `scp_reserve_trays: int`, `scp_reserve_max_trays: int`, `scp_reserve_utilization_pct: float`, `hours_of_supply: float`, `shipping_buffer_pallets: int`, and the 5 corridor flow rates (`corridor_a_fwd_lus_per_min` .. `corridor_d_lus_per_min`).
  - **Missing for v7.0:** `high_bay_pallets_by_item_json`, `scp_reserve_cases`, `scp_reserve_cases_by_item_json`, `active_repacking_stations`, `active_tpos`, `active_picking_stations`.

### 1.2 SQLite Auto-Migrations (`warehouse_sim/src/database.py:82-111`)
- `DatabaseManager.create_db_and_tables()` calls `SQLModel.metadata.create_all(self.engine)` (`warehouse_sim/src/database.py:90`) and then executes idempotent `PRAGMA table_info(...)` column checks inside `with self.engine.begin() as conn:` (`warehouse_sim/src/database.py:93-111`).
- It currently auto-migrates:
  - `lane_index INTEGER` on `transportorder` and `movementlog` (`warehouse_sim/src/database.py:94-98`).
  - `pio_config_json TEXT NOT NULL DEFAULT '{}'` and `exact_wave_cursor INTEGER NOT NULL DEFAULT 0` on `simulationstate` (`warehouse_sim/src/database.py:100-110`).
- New columns on `simulationstate`, `simulationcheckpoint`, and `telemetrysample` must be added to this same `PRAGMA table_info(...)` auto-migration block so existing SQLite databases upgrade seamlessly.

### 1.3 State Cloning & Checkpoint Restoration (`warehouse_sim/src/database.py:249-717`)
- **`StateRepository._copy_child_entities` (`warehouse_sim/src/database.py:249-514`)**:
  - Copies all 13 operational child tables (`StorageArea`, `RepackingStation`, `LoadingAid`, `Item`, `LoadingUnitCubature`, `PackagingVersion`, `LoadingUnit`, `RepackingOrder`, `PickingOrder`, `LoadingUnitItem`, `PickingOrderLine`, `TransportOrder`, `SimulationEventRecord`) in 4 FK-safe stages.
  - Uses deterministic UUID5 remapping: `new_id = UUID(target_id_override_map[str(old_id)])` if present, else `uuid5(target_state_id, str(old_id))` (`warehouse_sim/src/database.py:280-285`).
  - When `is_checkpoint_snapshot=True`, persists `reverse_id_map` (`{str(new_id): str(old_id)}`) in a synthetic `SimulationEventRecord(event_type="_CHECKPOINT_ID_MAP")` (`warehouse_sim/src/database.py:502-511`).
  - `_copy_child_entities` intentionally does **not** copy `MovementLog` or `TelemetrySample` rows into immutable checkpoint snapshot states (`is_checkpoint_snapshot=True`).
- **`StateRepository.restore_checkpoint_into_active` (`warehouse_sim/src/database.py:595-683`)**:
  - Deletes existing child entities of `active_state_id` in reverse FK order (`warehouse_sim/src/database.py:615-628`).
  - Reads `_CHECKPOINT_ID_MAP` from `checkpoint.snapshot_state_id` (`warehouse_sim/src/database.py:631-638`) and passes `target_id_override_map` to `_copy_child_entities` so the restored entities in `active_state_id` recover their exact original UUIDs (`warehouse_sim/src/database.py:641-646`).
  - Restores scalar fields on `active_state` (`sim_time`, `speed_multiplier`, `hours_of_supply`, `master_seed`, `rng_state_json`, `pio_config_json`, `exact_wave_cursor`, `next_entity_seq`, `next_event_seq`, `state_digest`, `status=SimulationRunStatus.PAUSED`) (`warehouse_sim/src/database.py:649-660`).
  - If `prune_future_checkpoints=True`, deletes checkpoints on `active_state_id` with `sim_time > checkpoint.sim_time` (except `GENESIS`) and their backing `snapshot_state_id` rows (`warehouse_sim/src/database.py:663-681`).

---

## 2. Branch Lineage, Non-Destructive Checkpoint Branching, and Historical Checkpoint Creation

### 2.1 Lineage Schema & Digest Invariance
- **`SimulationState` (`warehouse_sim/src/models.py:124`)**:
  - Add `parent_state_id: Optional[UUID] = Field(default=None, index=True)` and `parent_checkpoint_id: Optional[UUID] = Field(default=None, index=True)`.
  - Keep both unconstrained (like `genesis_checkpoint_id` at `warehouse_sim/src/models.py:127`) so there is no circular foreign key between `simulationstate` and `simulationcheckpoint` and deleting/pruning never cascades unexpectedly across sibling branches.
- **`SimulationCheckpoint` (`warehouse_sim/src/models.py:145`)**:
  - Add `parent_checkpoint_id: Optional[UUID] = Field(default=None, index=True)`.
  - In `StateRepository.create_checkpoint(active_state_id, checkpoint_name, checkpoint_type, parent_checkpoint_id=None)` (`warehouse_sim/src/database.py:555-593`):
    - If `parent_checkpoint_id` is not explicitly provided and `checkpoint_type != CheckpointType.GENESIS`, automatically resolve `parent_ckpt = self.find_nearest_checkpoint_before(active_state_id, active_state.sim_time)` prior to inserting the new checkpoint (falling back to `active_state.parent_checkpoint_id`), and set `checkpoint.parent_checkpoint_id = parent_ckpt.id if parent_ckpt else active_state.parent_checkpoint_id`.
- **`compute_state_digest` Invariance (`warehouse_sim/src/database.py:718-993`)**:
  - `parent_state_id` and `parent_checkpoint_id` **must not** be added to `canonical_obj` in `compute_state_digest` (`warehouse_sim/src/database.py:971-991`). A branched `SimulationState` at timestamp $T$ must produce the exact same SHA-256 `state_digest` as its source checkpoint and parent state at timestamp $T$.

### 2.2 Non-Destructive Branching (`StateRepository.branch_from_checkpoint` & `SCPEngine.branch_from_checkpoint`)
When branching from a `checkpoint_id` (at `T = round(checkpoint.sim_time, 6)`) into a new active `SimulationState` (`branch_state`):
1. **Create `branch_state` (`SimulationState`)**:
   - `is_checkpoint_snapshot=False`
   - `profile_id=snapshot_state.profile_id`
   - `state_name=new_state_name`
   - `parent_state_id=checkpoint.active_state_id`
   - `parent_checkpoint_id=checkpoint.id`
   - Copy all simulation scalars from `snapshot_state` (`sim_time`, `speed_multiplier`, `status=SimulationRunStatus.PAUSED`, `hours_of_supply`, `master_seed`, `rng_state_json`, `pio_config_json`, `exact_wave_cursor`, `next_entity_seq`, `next_event_seq`, `state_digest`).
2. **Consistent Entity ID Remapping between Child Entities and Historical `MovementLog` Rows**:
   - In `checkpoint.active_state_id` (`source_active_state`), `MovementLog` rows store `lu_id`, `item_id`, and `order_id` using `source_active_state`'s entity UUIDs.
   - Meanwhile, `checkpoint.snapshot_state_id` stores `_CHECKPOINT_ID_MAP` (`reverse_id_map: {str(snap_entity_id): str(source_active_entity_id)}`) (`warehouse_sim/src/database.py:502-511`).
   - When `MovementRecorder._close_open_interval(uow, branch_state.id, lu.id, exit_time)` runs later on `branch_state` (`warehouse_sim/src/simulation/recorder.py:266-289`), it matches open `MovementLog` intervals by `MovementLog.lu_id == lu.id`. Similarly, `reconstruct_snapshot_at` matches `ml.item_id == item.id` and `ml.order_id` (`warehouse_sim/src/simulation/recorder.py:854, 1308`).
   - Therefore, define a single deterministic remapping from `source_active_state` entity UUIDs to `branch_state` entity UUIDs:
     `remap_source_to_branch(old_source_id) = uuid5(branch_state.id, str(old_source_id))`.
   - Build `target_id_override_map` for `_copy_child_entities(source_state_id=snapshot_state.id, target_state_id=branch_state.id, ...)` from `snapshot_state`'s `_CHECKPOINT_ID_MAP`:
     `target_id_override_map = {snap_id_str: str(uuid5(branch_state.id, orig_source_id_str)) for snap_id_str, orig_source_id_str in snap_reverse_map.items()}`.
   - This guarantees every cloned entity in `branch_state` has `id = uuid5(branch_state.id, str(orig_source_id))`, and every cloned `MovementLog` row in `branch_state` remaps `lu_id`, `item_id`, and `order_id` via the exact same `uuid5(branch_state.id, str(orig_id))` function!
3. **Clone Historical `MovementLog` and `TelemetrySample` Rows up to `T = checkpoint.sim_time` (`_clone_replay_history`)**:
   - **`MovementLog` rows**:
     - Query `MovementLog` for `source_active_state_id` with `MovementLog.enter_sim_time <= T` (ordered by `enter_sim_time`).
     - If `T == 0.0`, filter to `ml.state_type == LUStateType.IN_STORAGE` (matching `prune_after_rewind` at `warehouse_sim/src/simulation/recorder.py:676-682`).
     - For each row, if `ml.exit_sim_time is not None and ml.exit_sim_time > T`, set `exit_sim_time = None` (reopening intervals that were still active at timestamp `T`, matching `prune_after_rewind` at `warehouse_sim/src/simulation/recorder.py:684-693`).
     - Remap `lu_id = uuid5(branch_state.id, str(ml.lu_id))`, `item_id = uuid5(branch_state.id, str(ml.item_id))` (if not `None`), and `order_id = uuid5(branch_state.id, str(ml.order_id))` (if not `None`).
     - Insert cloned `MovementLog` for `state_id=branch_state.id`.
   - **`TelemetrySample` rows**:
     - Query `TelemetrySample` for `source_active_state_id` with `TelemetrySample.sim_time <= T` (ordered by `sim_time`).
     - Insert cloned `TelemetrySample` rows for `state_id=branch_state.id`, preserving all legacy and new v7.0 statistics fields.
4. **Self-Contained Ancestor & Genesis Checkpoints on `branch_state`**:
   - Clone checkpoints from `source_active_state_id` with `sim_time <= T` (including the `GENESIS` checkpoint at `t = 0.0` and `checkpoint` itself at `t = T`) into `branch_state` (with each cloned snapshot's `_CHECKPOINT_ID_MAP` remapped to `branch_state`'s entity UUIDs and `parent_checkpoint_id` linking the chain), and set `branch_state.genesis_checkpoint_id` to the cloned `GENESIS` checkpoint.
   - This makes `branch_state` 100% self-contained: calling `rewind_to_time(t_earlier)` for any $0 \le t_{earlier} \le T$ or `restart_from_genesis()` on `branch_state` works without depending on `source_active_state` remaining unmutated.

### 2.3 Saving a Checkpoint or Branching at Any Historical `sim_time` (`SCPEngine`)
- **`SCPEngine.create_checkpoint_at_time(checkpoint_name, target_sim_time=None, checkpoint_type=CheckpointType.MANUAL)`**:
  - Validate `0.0 <= target_sim_time <= self.clock.sim_time` (raising `InvalidRewindTargetError` if out of bounds, matching `rewind_to_time` at `warehouse_sim/src/simulation/engine.py:1376-1379`).
  - **If `target_sim_time is None` or `round(target_sim_time, 6) == round(self.clock.sim_time, 6)`**:
    - Delegate directly to `self.create_checkpoint(checkpoint_name, checkpoint_type)`.
  - **If `round(target_sim_time, 6) < round(self.clock.sim_time, 6)` (historical timestamp)**:
    - Find `nearest_ckpt = uow.states.find_nearest_checkpoint_before(self.state_id, target_sim_time)`.
    - **Exact hit (`round(nearest_ckpt.sim_time, 6) == round(target_sim_time, 6)`)**:
      - Clone `nearest_ckpt.snapshot_state_id` (preserving its `_CHECKPOINT_ID_MAP`) into a new snapshot `SimulationState(is_checkpoint_snapshot=True)` and insert `SimulationCheckpoint(active_state_id=self.state_id, snapshot_state_id=new_snap.id, parent_checkpoint_id=nearest_ckpt.id, checkpoint_name=checkpoint_name, checkpoint_type=checkpoint_type, sim_time=target_sim_time, event_seq_at_snapshot=new_snap.next_event_seq, state_digest=nearest_ckpt.state_digest)`.
    - **Intermediate timestamp (`nearest_ckpt.sim_time < target_sim_time`)**:
      - Do **not** rewind or mutate `self.state_id` (which would destroy `self.state_id`'s live state at `self.clock.sim_time` or prune future history).
      - Instead, clone `nearest_ckpt.snapshot_state_id` into a temporary state `temp_state` (`is_checkpoint_snapshot=False`), instantiate a temporary `SCPEngine(temp_state.id, self.config, self.db, auto_generate_pios=self._explicit_auto_generate_override)`, and run `temp_engine.run_slice(target_sim_time)`.
      - Reconcile `_CHECKPOINT_ID_MAP` on `temp_state` so entities map back to `self.state_id`'s UUIDs (using `nearest_ckpt`'s reverse map plus natural-key matching against `self.state_id`'s entities/movement logs for any entities created between `nearest_ckpt.sim_time` and `target_sim_time`).
      - Delete temporary `MovementLog`, `TelemetrySample`, and any auto-checkpoints generated on `temp_state`, mark `temp_state.is_checkpoint_snapshot = True`, compute `digest = uow.states.compute_state_digest(temp_state.id)`, and save the `SimulationCheckpoint` on `self.state_id` with `snapshot_state_id=temp_state.id` and `parent_checkpoint_id=nearest_ckpt.id`.
- **`SCPEngine.branch_from_checkpoint(checkpoint_id, new_state_name=None)` & `SCPEngine.branch_at_time(target_sim_time, new_state_name=None, checkpoint_name=None)`**:
  - `branch_from_checkpoint` delegates to `uow.states.branch_from_checkpoint(checkpoint_id, new_state_name)`.
  - `branch_at_time` ensures or creates a checkpoint at `target_sim_time` via `create_checkpoint_at_time` and then calls `branch_from_checkpoint`.

---

## 3. Extended Time-Series Statistics Persistence & Reconstruction (`models.py`, `recorder.py`, `engine.py`)

### 3.1 Required Statistics & Schema Additions
To persist all 5 required statistics across every time sample and checkpoint branch:

1. **`TelemetrySample` (`warehouse_sim/src/models.py:482-505`)**:
   Add 6 columns with backward-compatible defaults:
   - `high_bay_pallets_by_item_json: str = Field(default="{}")` (JSON dict mapping `item_number -> int`, supplementing existing `high_bay_pallets: int`)
   - `scp_reserve_cases: int = Field(default=0)` (total cases in SCP Picking Reserve)
   - `scp_reserve_cases_by_item_json: str = Field(default="{}")` (JSON dict mapping `item_number -> int`)
   - `active_repacking_stations: int = Field(default=0)`
   - `active_tpos: int = Field(default=0)`
   - `active_picking_stations: int = Field(default=0)`
   Add convenience properties on `TelemetrySample`:
   - `high_bay_pallets_total -> int` (`return self.high_bay_pallets`)
   - `high_bay_pallets_by_item -> dict[str, int]` (parses `high_bay_pallets_by_item_json`)
   - `scp_reserve_cases_total -> int` (`return self.scp_reserve_cases if (self.scp_reserve_cases or self.scp_reserve_cases_by_item_json not in ("", "{}")) else self.scp_reserve_trays`)
   - `scp_reserve_cases_by_item -> dict[str, int]` (parses `scp_reserve_cases_by_item_json`)

2. **SQLite Auto-Migration (`warehouse_sim/src/database.py:92-111`)**:
   Inspect `PRAGMA table_info(telemetrysample)` and add any missing columns:
   - `high_bay_pallets_by_item_json TEXT NOT NULL DEFAULT '{}'`
   - `scp_reserve_cases INTEGER NOT NULL DEFAULT 0`
   - `scp_reserve_cases_by_item_json TEXT NOT NULL DEFAULT '{}'`
   - `active_repacking_stations INTEGER NOT NULL DEFAULT 0`
   - `active_tpos INTEGER NOT NULL DEFAULT 0`
   - `active_picking_stations INTEGER NOT NULL DEFAULT 0`

3. **`TimelinePoint` (`warehouse_sim/src/simulation/recorder.py:221-228`)**:
   Extend `TimelinePoint` with default values so existing callers remain backward-compatible:
   ```python
   class TimelinePoint(BaseModel):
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
   Update `MovementRecorder.get_timeline_response` (`warehouse_sim/src/simulation/recorder.py:1481-1489`) to populate all new fields from each `TelemetrySample`.

### 3.2 Computing the 5 Statistics in `MovementRecorder.record_telemetry_sample` (`warehouse_sim/src/simulation/recorder.py:556-643`)
1. **Catalog SKU Baseline**:
   - Query `Item` rows for `state.id` ordered by `Item.item_number` (`warehouse_sim/src/models.py:172-185`).
   - Initialize `hb_pallets_by_item = {it.item_number: 0 for it in catalog_items}` and `scp_cases_by_item = {it.item_number: 0 for it in catalog_items}` so every catalog SKU is always present in the JSON map at every timestamp (even when count is `0`).
2. **(1) High Bay Reserve Pallets per Item & Total Sum**:
   - Query `LoadingUnit` joined with `LoadingUnitItem` for `LoadingUnit.state_id == state.id` and `LoadingUnit.current_area_type == StorageAreaType.HIGH_BAY_RESERVE`.
   - Group by `item_id` -> count distinct `LoadingUnit.id` per `item_number` into `hb_pallets_by_item`.
   - Fallback for synthetic unit tests that only populate `MovementLog` without `LoadingUnitItem`: if `sum(hb_pallets_by_item.values()) == 0`, check active `MovementLog` rows at `sim_time` (`state_type == LUStateType.IN_STORAGE`, `location_or_source == StorageAreaType.HIGH_BAY_RESERVE.value`).
   - `hb_pallets = sum(hb_pallets_by_item.values()) if sum(hb_pallets_by_item.values()) > 0 else (hb_area.current_units_count if hb_area else 0)`.
3. **(2) SCP Picking Reserve Cases per Item & Total Sum**:
   - Query `LoadingUnit` joined with `LoadingUnitItem` for `LoadingUnit.state_id == state.id` and `LoadingUnit.current_area_type == StorageAreaType.PICKING_RESERVE` (note: in `SCPEngine._dispatch_or_queue_corridor_tpo` at `warehouse_sim/src/simulation/engine.py:196, 237, 370-377`, `current_area_type` remains `PICKING_RESERVE` if queued in Corridor C and becomes `None` only when actually dispatched into transit, matching `pr_area.current_units_count` and active `MovementLog` rows).
   - Group by `item_id` -> sum `LoadingUnitItem.case_quantity` per `item_number` into `scp_cases_by_item`.
   - Fallback for synthetic unit tests: if `sum(scp_cases_by_item.values()) == 0`, check active `MovementLog` rows at `sim_time` (`state_type == LUStateType.IN_STORAGE`, `location_or_source == StorageAreaType.PICKING_RESERVE.value`) and sum `ml.quantity_cases`.
   - `scp_reserve_cases = sum(scp_cases_by_item.values()) if sum(scp_cases_by_item.values()) > 0 else pr_trays`.
4. **(3) Active Repacking Stations & (5) Active Picking Stations**:
   - Query `RepackingStation` for `state.id` (`warehouse_sim/src/models.py:255-267`).
   - Count stations with `station_type == StationType.REPACKING` and `(st.is_busy or st.active_order_id is not None)` -> `active_repacking_stations`.
   - Count stations with `station_type == StationType.PICKING` and `(st.is_busy or st.active_order_id is not None)` -> `active_picking_stations`.
   - Fallback if `0` in synthetic `MovementLog`-only tests: count distinct `location_or_source` among active `LUStateType.AT_STATION` `MovementLog` rows matching repacking/picking station codes.
5. **(4) Active TPOs (`active_tpos`)**:
   - Query `TransportOrder` for `state.id` where `TransportOrder.status == OrderStatus.IN_PROGRESS` (`warehouse_sim/src/simulation/engine.py:164-166`).
   - Fallback if `0` in synthetic `MovementLog`-only tests: count active `MovementLog` rows at `sim_time` with `state_type == LUStateType.IN_TRANSIT`.

### 3.3 Recording Telemetry Samples Across All Simulation Events (`warehouse_sim/src/simulation/engine.py`)
- Currently, `SCPEngine` only calls `self.recorder.record_telemetry_sample(uow, state, event.sim_time)` inside `_handle_scheduler_tick` (`warehouse_sim/src/simulation/engine.py:379`), plus at `t = 0.0` in `bootstrap.py:443` and `_rebuild_in_memory_state` (`warehouse_sim/src/simulation/engine.py:1292`).
- Material flow events (`TPO_ARRIVAL`, `RPO_LAYER_COMPLETE`, `PIO_CASE_PICKED`, `PIO_COMPLETE`) can occur at timestamps between scheduler ticks and mutate High Bay pallets, SCP Reserve cases, station busy states, and active TPOs.
- In `SCPEngine.handle_event(self, event: SimEvent, uow: UnitOfWork)` (`warehouse_sim/src/simulation/engine.py:1089-1106`):
  - After dispatching to the event handler (for any event other than `AUTO_SAVE_CHECKPOINT`), check whether another state-mutating event is queued at the exact same `event.sim_time`:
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
  - Because `self.events` is a min-heap ordered by `(sim_time, priority, sequence_id)` and `AUTO_SAVE_CHECKPOINT` has priority `90` (highest number), this $O(1)$ check ensures `record_telemetry_sample` is executed **once per distinct event timestamp** after all state mutations at `event.sim_time` have settled and **before** any `AUTO_SAVE_CHECKPOINT` at `event.sim_time` runs.

---

## 4. Existing Tests & Backward-Compatibility Invariants

### 4.1 Relevant Test Files (`warehouse_sim/tests/`)
- `warehouse_sim/tests/test_models.py`: Tests SQLite pragmas, foreign key cascades, multi-state isolation, and table names.
- `warehouse_sim/tests/test_replay_models.py`:
  - `test_replay_models_schema_and_indexes` (`test_replay_models.py:25-53`): Verifies `movementlog` and `telemetrysample` indexes and unique constraints.
  - `test_cascade_delete_with_state` (`test_replay_models.py:145-217`) & `test_compute_state_digest_invariance` (`test_replay_models.py:219-297`): Directly construct `TelemetrySample(...)` without the new v7.0 fields and assert `compute_state_digest` is strictly invariant to `MovementLog` and `TelemetrySample` rows.
- `warehouse_sim/tests/test_state_repository.py`:
  - Tests `generate_deterministic_id`, PRNG serialization, `clone_state_as_checkpoint`, `create_checkpoint`, `restore_checkpoint_into_active`, `reset_to_genesis`, `find_nearest_checkpoint_before`, `lane_index` and `pio_config_json` digest inclusion, and `test_sqlite_legacy_simulationstate_alter_table_migration` (`test_state_repository.py:548-640`).
- `warehouse_sim/tests/test_recorder.py`:
  - Tests `MovementRecorder` storage/transit/station intervals, `prune_after_rewind` (`test_recorder.py:602-723`), `reconstruct_snapshot_at`, corridor lane counts, and queued LUs.
- `warehouse_sim/tests/test_engine_recorder_integration.py`:
  - `test_engine_telemetry_samples_recorded` (`test_engine_recorder_integration.py:104-135`): Asserts `len(samples) >= 20` for a 120s run and checks sample attributes.
  - `test_rewind_pruning_and_replay_consistency` (`test_engine_recorder_integration.py:137-188`): Asserts `engine.rewind_to_time(150.0)` prunes `MovementLog` and `TelemetrySample` rows with `sim_time > 150.0` on the rewound state and reopens spanning intervals.
  - `test_restart_genesis_cleans_replay` (`test_engine_recorder_integration.py:190-223`): Asserts `engine.restart_from_genesis()` leaves only `t = 0.0` `IN_STORAGE` movement logs and 1 `TelemetrySample` at `sim_time == 0.0`.
- `warehouse_sim/tests/test_engine_rewind_determinism.py`:
  - Tests manual/auto checkpoints, `max_retained_auto_checkpoints` pruning, cross-speed digest equality, arbitrary timestamp rewind digest preservation, corridor B/C queuing across rewinds, and live PIO config updates across rewinds.
- `warehouse_sim/tests/test_simulation_engine.py` & `warehouse_sim/tests/test_simulation_bootstrap.py`:
  - Tests event heap initialization, audit event preservation (`_sync_heap_to_db`), material flow handlers, and bootstrap genesis checkpoint creation.

### 4.2 Critical Backward-Compatibility Invariants to Preserve
1. **Default values on all new SQLModel & Pydantic fields**: `TelemetrySample`, `SimulationState`, `SimulationCheckpoint`, `TimelinePoint`, and `TimelineEventMarker` must define defaults on all new fields so existing positional/keyword constructors in `test_replay_models.py:184, 273` and `test_backend_schemas.py` succeed unchanged.
2. **`compute_state_digest` canonical structure (`warehouse_sim/src/database.py:971-993`)**: Must remain strictly invariant to `MovementLog`, `TelemetrySample`, `parent_state_id`, and `parent_checkpoint_id`.
3. **In-place `rewind_to_time` and `restart_from_genesis` behavior**: Existing `engine.rewind_to_time(target_sim_time)` and `engine.restart_from_genesis()` must continue to prune `MovementLog` and `TelemetrySample` rows `> target_sim_time` on `self.state_id` (`test_engine_recorder_integration.py:166-223`), whereas the new `create_checkpoint_at_time` and `branch_from_checkpoint` / `branch_at_time` operations are non-destructive to the parent state and its history.
