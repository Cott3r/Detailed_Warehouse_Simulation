# Phase 1 Research: Config Schema, Engine/Scheduler/Recorder Corridor Lifecycle, Persistence & Test Coverage

## Question 1: `TransportDurationsConfig`, `StationsConfig`, and YAML Config Structure & Validation

### `StationsConfig` (`warehouse_sim/src/config_schema.py:47-63`)
- `RepackingStationGroupConfig` (`config_schema.py:47-50`):
  - `count: int = Field(..., ge=0)`
  - `operator_type: Literal["ROBOT", "WORKER"]`
  - `time_per_layer_s: float = Field(..., gt=0.0)`
- `PickingStationGroupConfig` (`config_schema.py:53-56`):
  - `count: int = Field(..., ge=1)`
  - `operator_type: Literal["ROBOT"] = "ROBOT"`
  - `time_per_case_s: float = Field(..., gt=0.0)`
- `StationsConfig` (`config_schema.py:59-63`):
  - `repacking_robot: RepackingStationGroupConfig`
  - `repacking_worker: RepackingStationGroupConfig`
  - `picking_robot: PickingStationGroupConfig`
  - `global_robot_compatibility_rate: float = Field(default=0.85, ge=0.0, le=1.0)`

### `TransportDurationsConfig` (`warehouse_sim/src/config_schema.py:66-71`)
- Contains 5 required strictly positive duration fields (`gt=0.0`):
  - `high_bay_to_repacking_s: float` (Corridor A Forward)
  - `repacking_to_high_bay_s: float` (Corridor A Return)
  - `repacking_to_picking_reserve_s: float` (Corridor B)
  - `picking_reserve_to_picking_s: float` (Corridor C)
  - `picking_to_shipping_buffer_s: float` (Corridor D)
- Currently has **no** lane/path count or queue configuration fields.

### Cross-Field Validation (`WarehouseConfig.validate_cross_field_rules`, `config_schema.py:145-242`)
- `WarehouseConfig` (`config_schema.py:133-143`) holds `clock`, `storage`, `stations`, `transport`, `loading_aids`, `cubatures`, `items`, `pio_generator`.
- Cross-field validator rules:
  1. Initial picking reserve cases <= `storage.picking_reserve_max_trays` (`config_schema.py:148-153`).
  2. Cubature uniqueness, aid references, and volume consistency (`config_schema.py:159-175`).
  3. `pio_generator.target_outbound_cubature` exists (`config_schema.py:178-182`).
  4. SKU `default_pkv_code` and tray/pallet cubature volume fit (`config_schema.py:195-222`).
  5. Station fleet viability (`config_schema.py:225-240`): `total_repacking = repacking_robot.count + repacking_worker.count >= 1`; if `repacking_worker.count == 0`, requires `global_robot_compatibility_rate == 1.0` and no PKV with `robot_depalletizable is False`.
- `load_warehouse_config(yaml_path)` (`config_schema.py:245-257`) parses YAML with `yaml.safe_load` and validates via `WarehouseConfig.model_validate(data)`.

### YAML Profiles (`warehouse_sim/config/`)
- `warehouse_sim/config/default_warehouse.yaml:17-37`:
  - `stations`: `repacking_robot.count: 2`, `repacking_worker.count: 1` (total repacking = `3`), `picking_robot.count: 2`.
  - `transport`: `repacking_to_picking_reserve_s: 30.0`, `picking_reserve_to_picking_s: 20.0`.
- `warehouse_sim/config/high_throughput_warehouse.yaml:17-37`:
  - `stations`: `repacking_robot.count: 8`, `repacking_worker.count: 3` (total repacking = `11`), `picking_robot.count: 10`.
  - `transport`: `repacking_to_picking_reserve_s: 15.0`, `picking_reserve_to_picking_s: 10.0`.
- Downstream direct readers of `config.transport.picking_reserve_to_picking_s` / `repacking_to_picking_reserve_s` / `config.stations.picking_robot.count`:
  - `warehouse_sim/src/generators/pio_generator.py:539-540` (reads `picking_robot.time_per_case_s` and `transport.picking_reserve_to_picking_s` for lead time estimation).
  - `warehouse_sim/src/simulation/bootstrap.py:177-217` (creates `RepackingStation` rows from station counts).
  - `warehouse_sim/src/simulation/scheduler.py:418,568,572` and `warehouse_sim/src/simulation/engine.py:490,697`.

---

## Question 2: Scheduling, Persistence, Reconstruction, Digest & Rewind for Corridor B & Corridor C

### Scheduling & Dispatching (`SCPScheduler` & `SCPEngine`)
- **Corridor B (`REPACKING -> PICKING_RESERVE`, trays)**:
  - `SCPScheduler` (`scheduler.py:418`) uses `config.transport.repacking_to_picking_reserve_s` only to compute `rpo_latest_finish`. It does not dispatch Corridor B TPOs.
  - `SCPEngine._handle_rpo_layer_complete` (`engine.py:462-525`) loops `for _ in range(m_cases):` synchronously at the exact layer-completion `sim_time`, creating `M` single-case `LoadingUnit` trays and `M` `TransportOrder` rows (`status=OrderStatus.IN_PROGRESS`, `source_zone=station.station_code`, `target_zone=StorageAreaType.PICKING_RESERVE.value`, `transit_duration_s=self.config.transport.repacking_to_picking_reserve_s`, `start_time=event.sim_time`, `arrival_time=round(event.sim_time + transit_duration, 6)`).
  - For every tray in that batch, `engine.py:512-525` immediately calls `self.recorder.record_lu_transit_start(uow, tray, tpo, CorridorId.CORRIDOR_B, event.sim_time, arrival_time)` and schedules `EventType.TPO_ARRIVAL` at `arrival_time` (all `M` trays currently overlap in Corridor B with zero lane limit or queueing).
- **Corridor C (`PICKING_RESERVE -> PICKING`, trays)**:
  - **First tray of a PIO** is dispatched by `SCPScheduler.schedule_tick` (`scheduler.py:550-582`): creates `TransportOrder` (`status=OrderStatus.IN_PROGRESS`, `source_zone=StorageAreaType.PICKING_RESERVE.value`, `target_zone=assigned_station.station_code`, `transit_duration_s=config.transport.picking_reserve_to_picking_s`, `start_time=sim_time`, `arrival_time=round(sim_time + transit_duration, 6)`), sets `first_tray.in_transit_tpo_id = tray_tpo.id`, decrements `picking_reserve.current_units_count`, and appends `tray_tpo.id` to `report.dispatched_tpos`.
  - `SCPEngine._handle_scheduler_tick` (`engine.py:194-216`) iterates `report.dispatched_tpos`, schedules `TPO_ARRIVAL` at `round(event.sim_time + tpo.transit_duration_s, 6)`, resolves `CorridorId` via `self.recorder.resolve_corridor_id(tpo.source_zone, tpo.target_zone)`, and calls `self.recorder.record_lu_transit_start(...)`. (Note: `engine.py:200` recomputes `arrival_time = round(event.sim_time + tpo.transit_duration_s, 6)` rather than reading `tpo.arrival_time`.)
  - **Subsequent trays of a PIO** are dispatched by `SCPEngine._handle_pio_case_picked` (`engine.py:670-741`): selects next allocated tray in `PICKING_RESERVE` (`in_transit_tpo_id is None`), creates `TransportOrder` (`status=OrderStatus.IN_PROGRESS`, `transit_duration_s=self.config.transport.picking_reserve_to_picking_s`), calls `self.recorder.record_lu_transit_start(..., CorridorId.CORRIDOR_C, event.sim_time, arrival_time)`, and schedules `TPO_ARRIVAL`.
- **Arrival (`_handle_tpo_arrival`, `engine.py:262-425`)**:
  - Marks `tpo.status = OrderStatus.COMPLETED`, `tpo.arrival_time = event.sim_time` (`engine.py:268-270`).
  - For Corridor B (`PICKING_RESERVE`, `engine.py:314-340`): places tray into `PICKING_RESERVE`, increments `current_units_count`, decrements `reserved_inbound_count`, records `record_lu_storage_enter`.
  - For Corridor C (Picking Station, `engine.py:369-399`): places tray at station, schedules `PIO_CASE_PICKED`, records `record_lu_station_enter`.

### Persistence & Snapshot Reconstruction (`MovementRecorder`)
- `MovementLog` (`models.py:436-465`): stores interval rows (`state_type=LUStateType.IN_TRANSIT`, `location_or_source`, `target_location`, `corridor_id: Optional[CorridorId]`, `enter_sim_time`, `exit_sim_time`, `order_id=tpo.id`, `order_number=tpo.tpo_number`). Currently has **no** `lane_index` or queue status field.
- `MovementRecorder.record_lu_transit_start` (`recorder.py:402-442`): closes prior open interval for `lu.id` and creates `MovementLog(state_type=LUStateType.IN_TRANSIT, corridor_id=corridor_id, enter_sim_time=start_sim_time, exit_sim_time=end_sim_time, ...)`.
- `MovementRecorder.record_telemetry_sample` (`recorder.py:508-595`): writes `TelemetrySample` with `corridor_b_lus_per_min` / `corridor_c_lus_per_min` (trailing 60s `MovementLog` count).
- `MovementRecorder.reconstruct_snapshot_at` (`recorder.py:652-1210`):
  - Queries `MovementLog` active at `T` (`enter_sim_time <= T` and `(exit_sim_time is None or exit_sim_time >= T)`), deduplicates per `lu_id` taking latest `enter_sim_time` (`recorder.py:698-724`).
  - Counts `inbound_reserved = sum(1 for ml in transit_logs if ml.corridor_id == CorridorId.CORRIDOR_B)` (`recorder.py:830`).
  - Builds `CorridorTelemetry` (`recorder.py:99-111`, `1084-1196`) and `InTransitLU` (`recorder.py:76-97`, `1145-1180`) using `progress = min(1.0, max(0.0, (T - st_time) / dur))` where `dur = max(1e-6, en_time - st_time)`. In `LIVE` mode when `speed_multiplier >= 1000.0`, `in_transit_list` is capped at 50 items (`recorder.py:1122,1183-1184`).

### `compute_state_digest()` and `rewind_to_time()`
- `StateRepository.compute_state_digest(state_id)` (`database.py:693-958`):
  - Canonicalizes `SimulationState` (`sim_time`, `rng_state_json`, `next_entity_seq`, `next_event_seq`), `StorageArea`, `RepackingStation`, `LoadingAid`, `LoadingUnitCubature`, `Item`, `PackagingVersion`, `LoadingUnit`, `LoadingUnitItem`, `RepackingOrder`, `PickingOrder`, `PickingOrderLine`, `TransportOrder` (`database.py:908-924`), and `SimulationEventRecord` (`database.py:926-936`, excluding `_CHECKPOINT_ID_MAP`).
  - **Excludes** `MovementLog` and `TelemetrySample` (replay/telemetry tables are not part of the state digest or checkpoint snapshots).
  - Any new persisted field on `TransportOrder`, `SimulationState`, `SimulationEventRecord` (payload), or a new state-scoped entity (e.g., corridor lane/queue state) **will affect** determinism verification across speeds and rewind unless properly serialized in `compute_state_digest` and `_copy_child_entities` (`database.py:230-493`) and deleted in `restore_checkpoint_into_active` (`database.py:591-605`).
- `SCPEngine.rewind_to_time` (`engine.py:1042-1086`):
  1. Finds latest checkpoint `<= target_sim_time` (`database.py:660-677`).
  2. Calls `revert_to_checkpoint` (`engine.py:1018-1032`) -> `restore_checkpoint_into_active` (`database.py:572-658`), then `self.recorder.prune_after_rewind(uow, self.state_id, state.sim_time)` (`recorder.py:601-646`), then `self._rebuild_in_memory_state(state, uow)` (`engine.py:929-966`).
  3. Calls `self.run_slice(target_sim_time)` if `ckpt_time < target_sim_time` (`engine.py:1078-1079`).
  4. Calls `self.recorder.prune_after_rewind(uow, self.state_id, target_sim_time)` (`engine.py:1082`).
- **Critical implication for corridor queuing / lane state**:
  - `MovementRecorder.prune_after_rewind` deletes `MovementLog` with `enter_sim_time > target_sim_time` and reopens intervals where `enter_sim_time <= target_sim_time < exit_sim_time` by setting `exit_sim_time = None` (`recorder.py:637-645`).
  - `SCPEngine._rebuild_in_memory_state` (`engine.py:929-951`) ONLY restores `clock`, `rng`, `generator`, and `self.events` from `SimulationEventRecord`. Any in-memory-only corridor lane occupancy or FIFO queue in `SCPEngine` or `SCPScheduler` would be **lost** on checkpoint restore, engine reload (`SCPEngine(...)`), or `rewind_to_time()`, breaking cross-speed and rewind determinism (`test_engine_rewind_determinism.py`, `test_e2e_determinism.py`). Therefore, corridor lane occupancy and queued TPO/LU order must be either persisted in DB (and included in `_copy_child_entities` / `restore_checkpoint_into_active` / `compute_state_digest`) or deterministically reconstructed from persisted `TransportOrder` / `SimulationEventRecord` rows.

---

## Question 3: Schema & Persistence Considerations (`models.py`, `database.py`, Existing SQLite DB)

- **Existing DB paths & WAL files**:
  - `DatabaseManager.__init__` defaults `db_url` to `"sqlite:///warehouse_sim/data/warehouse_sim.db"` (`database.py:52`).
  - `sim_service.normalize_db_url` defaults to `Path(__file__).resolve().parent.parent / "data" / "warehouse_sim.db"`, resolving to `warehouse_sim/src/data/warehouse_sim.db` (`sim_service.py:180-183`).
  - On disk: `warehouse_sim/data/` only has `.gitkeep`, while `warehouse_sim/src/data/` contains `warehouse_sim.db-shm` and `warehouse_sim.db-wal` (observed via `ls -la`).
- **Schema creation / lack of migrations**:
  - `DatabaseManager.create_db_and_tables()` (`database.py:82-90`) calls `SQLModel.metadata.create_all(self.engine)`.
  - There is **no** Alembic or `ALTER TABLE` migration logic in the codebase. Adding non-nullable or new columns to existing SQLModel tables (`MovementLog`, `TransportOrder`, `SimulationState`, `TelemetrySample`) will NOT update pre-existing SQLite tables created before the change unless handled explicitly (e.g., nullable columns + lightweight `PRAGMA table_info` / `ALTER TABLE` or recreating the DB).
- **Checkpoint cloning & UUID remapping (`database.py:230-658`)**:
  - `_copy_child_entities` (`database.py:230-493`) explicitly lists and clones 13 entity tables (`StorageArea`, `RepackingStation`, `LoadingAid`, `LoadingUnitCubature`, `Item`, `PackagingVersion`, `LoadingUnit`, `LoadingUnitItem`, `RepackingOrder`, `PickingOrder`, `PickingOrderLine`, `TransportOrder`, `SimulationEventRecord`), plus `_CHECKPOINT_ID_MAP` (`database.py:481-490`).
  - `restore_checkpoint_into_active` (`database.py:591-605`) explicitly deletes those exact 13 tables in reverse FK order before restoring.
  - Any new persisted fields on `TransportOrder` (e.g., `lane_index`, `queued_at_time` / `corridor_id`) or `SimulationState` must be copied in `_copy_child_entities` / `clone_state_as_checkpoint` (`database.py:449-465, 506-520`) and `restore_checkpoint_into_active` (`database.py:626-634`).
  - Any new child table (e.g., `CorridorLaneState` or queue table) would have to be added to `_copy_child_entities`, `restore_checkpoint_into_active`, and `compute_state_digest`.
  - Note: `MovementLog` and `TelemetrySample` are **not** cloned into checkpoint snapshots; they are scoped to `active_state_id` and pruned via `MovementRecorder.prune_after_rewind` (`engine.py:1030,1038,1082`). Note `MovementLog` has no FK on `lu_id` (`models.py:447`, verified by `test_replay_models.py:55`), so `MovementLog.lane_index` (nullable `Optional[int] = Field(default=None)`) can be stored directly on `MovementLog` for replay/snapshot reconstruction without touching checkpoint cloning.
- **TransportOrder status enum**:
  - `OrderStatus` (`models.py:65-72`) already includes `WAITING_FOR_TRANSPORT = "WAITING_FOR_TRANSPORT"` (currently unused in `engine.py`/`scheduler.py`), alongside `PLANNED`, `RELEASED`, `IN_PROGRESS`, `COMPLETED`.

---

## Question 4: Existing Pytest Coverage (`warehouse_sim/tests/`)

| Area | Test File | Key Tests / Coverage |
|---|---|---|
| **Config Schema & YAML Profiles** | `warehouse_sim/tests/test_config_schema.py` | `make_valid_config_dict` (`:23-113`), `test_valid_config_parses_cleanly` (`:116`), `test_zero_repacking_stations_raises` (`:174`), `test_reference_profiles_default_warehouse` (`:204`), `test_reference_profiles_high_throughput_warehouse` (`:217`). |
| **Engine & Material Flow** | `warehouse_sim/tests/test_simulation_engine.py` | Event heap & DB sync (`:44`, `:80`), recurring waves/ticks (`:144`, `:178`), 1-layer & full-pallet repacking (`:220`, `:352`), picking execution (`:460`), reserve capacity bounds (`:639`). |
| **Scheduler** | `warehouse_sim/tests/test_simulation_scheduler.py` | Station selection & deadline fallback (`:120-216`), hours of supply (`:238`, `:310`), capacity gate & head-of-line deficit (`:406`, `:458`), picking station assignment & first-tray TPO dispatch (`:758`). |
| **Recorder & Replay Models** | `warehouse_sim/tests/test_recorder.py` | Storage/transit lifecycle (`:237`), progress interpolation (`:333`), station status & reserve health (`:403`, `:511`), rewind pruning (`:601`), boundary snapshot reconstruction (`:724`), high-speed aggregation (`:763`). |
| | `warehouse_sim/tests/test_replay_models.py` | `MovementLog` & `TelemetrySample` schema/indexes (`:25`), unconstrained `lu_id` FK (`:55`), cascade delete (`:145`), `compute_state_digest` invariance (`:219`). |
| | `warehouse_sim/tests/test_engine_recorder_integration.py` | Engine->MovementLog recording (`:40`), telemetry samples (`:97`), rewind pruning & replay consistency (`:130`), genesis reset (`:183`). |
| | `warehouse_sim/tests/test_sim_service_recorder.py` | Service-level corridor telemetry, rewind snapshot updates, digest invariance. |
| **Determinism, Checkpoints & Rewind** | `warehouse_sim/tests/test_state_repository.py` | Deterministic IDs (`:45`), PRNG serialization (`:73`), checkpoint clone & digest equality (`:96`), restoration (`:266`), genesis reset (`:339`), `find_nearest_checkpoint_before` (`:378`). |
| | `warehouse_sim/tests/test_engine_rewind_determinism.py` | Checkpoint creation/restoration (`:36`), auto-save retention (`:83`), rewind bounds (`:128`), cross-speed determinism (`:172`), arbitrary timestamp rewind digest preservation (`:235`), genesis restart (`:279`). |
| | `warehouse_sim/tests/test_e2e_determinism.py` | `TestMultiProfileDatabaseIsolation` (`:31`), `TestCrossSpeedDeterminism` (`:107`), `TestRewindAndGenesisDeterminism` (`:202`), `TestHighThroughputScalingAndResilience` (`:247`). |
| | `warehouse_sim/tests/test_e2e_digital_twin.py` | 10,000x streaming frame bounds & corridor `in_transit_lus` progress `[0.0, 1.0]` (`:34`, `:154`), rewind digest check (`:263`, `:286`). |
| | `warehouse_sim/tests/test_simulation_bootstrap.py` | Bootstrap determinism and `compute_state_digest` equality (`:169`, `:184`). |
