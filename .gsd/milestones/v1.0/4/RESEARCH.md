# Phase 4 Research: Service Layer (`SimulationManager`), CLI (`main.py`), and E2E Verification

**Mode:** `research` | **Phase:** 4 | **Level:** 2
**Sources:** `warehouse_sim/src/*`, `warehouse_sim/tests/*`, `.gsd/DECISIONS.md`, `.gsd/SPEC.md`, `.gsd/REQUIREMENTS.md`, `Documentation/05_Service_Layer_and_CLI.md`

---

## 1. Existing Signatures & Return Types to Wrap in `SimulationManager`

### 1.1 `warehouse_sim/src/simulation/clock.py`
- **`EventType(str, Enum)`** (`clock.py:15-25`): `PIO_WAVE_ARRIVAL`, `TPO_ARRIVAL`, `RPO_LAYER_COMPLETE`, `RPO_COMPLETE`, `PIO_CASE_PICKED`, `PIO_COMPLETE`, `SCHEDULER_TICK`, `AUTO_SAVE_CHECKPOINT`.
- **`SimEvent`** (`clock.py:29-46`): `@dataclass(order=True)` with fields `sim_time: float = 0.0`, `priority: int = 50`, `sequence_id: int = 0`, `event_type: EventType = EventType.SCHEDULER_TICK`, `entity_id: Optional[UUID] = None`, `payload: dict[str, Any]`. `__post_init__` rounds `sim_time` to 6 decimal places (`clock.py:45-46`).
- **`SimulationClock`** (`clock.py:49-110`):
  - `__init__(self, sim_time: float = 0.0, speed_multiplier: float = 1.0, status: SimulationRunStatus = SimulationRunStatus.INITIALIZED) -> None` (`clock.py:52-57`)
  - `set_speed(self, multiplier: float) -> None` — enforces `0.1 <= multiplier <= 10000.0`, else raises `ValueError` (`clock.py:64-71`).
  - `start(self) -> None` — sets `status = RUNNING`, records `perf_counter()` (`clock.py:73-77`).
  - `pause(self) -> None` — sets `status = PAUSED`, clears `_last_wall_time` (`clock.py:79-83`).
  - `resume(self) -> None` — sets `status = RUNNING`, records `perf_counter()` (`clock.py:85-89`).
  - `stop(self) -> None` — sets `status = COMPLETED`, clears `_last_wall_time` (`clock.py:91-95`).
  - `advance_to(self, target_sim_time: float) -> None` (`clock.py:97-100`).
  - `step_delta(self, delta_sim_seconds: float) -> float` (`clock.py:102-106`).
  - `calculate_wall_batch_budget_ms(self, max_batch_window_wall_ms: float = 50.0) -> float` (`clock.py:108-110`).

### 1.2 `warehouse_sim/src/simulation/bootstrap.py`
- **`StateBootstrapper.initialize_state_from_config(...) -> SimulationState`** (`bootstrap.py:39-48`):
  ```python
  @classmethod
  def initialize_state_from_config(
      cls,
      uow: UnitOfWork,
      profile_name: str,
      state_name: str,
      config: WarehouseConfig,
      master_seed: Optional[int] = None,
      state_id: Optional[UUID] = None,
  ) -> SimulationState
  ```
- **Module-level wrapper `initialize_state_from_config(...) -> SimulationState`** (`bootstrap.py:429-445`): same parameters (without `cls`).
- Behavior: creates/reuses `SimulationProfile` by `profile_name` (`bootstrap.py:51-61`), seeds `StorageArea`s, `LoadingAid`s, `LoadingUnitCubature`s, `Item`s, `PackagingVersion`s, `RepackingStation`s, initial `HIGH_BAY_RESERVE` pallets, initial `PICKING_RESERVE` trays, initial `SimulationEventRecord`s (`PIO_WAVE_ARRIVAL` at `0.0` if `auto_generate_pios`, `SCHEDULER_TICK`, `AUTO_SAVE_CHECKPOINT`, `bootstrap.py:370-403`), initial `hours_of_supply` (`bootstrap.py:406-415`), and creates the `t=0.0` `GENESIS` checkpoint setting `state.genesis_checkpoint_id` (`bootstrap.py:421-424`).

### 1.3 `warehouse_sim/src/simulation/scheduler.py`
- **`SchedulerTickReport`** (`scheduler.py:31-42`): dataclass with `sim_time: float`, `hours_of_supply: float`, `allocated_trays: int`, `created_rpos: list[UUID]`, `released_rpos: list[UUID]`, `blocked_pios: list[UUID]`, `assigned_pios: list[UUID]`, `dispatched_tpos: list[UUID]`.
- **`SCPScheduler`** (`scheduler.py:45-550`):
  - `select_repacking_station(self, lu: LoadingUnit, pkv: PackagingVersion, stations: list[RepackingStation], rpo_latest_finish_time: Optional[float] = None, l_req: int = 1, sim_time: float = 0.0) -> Optional[RepackingStation]` (`scheduler.py:58-66`).
  - `calculate_hours_of_supply(self, uow: UnitOfWork, state_id: UUID, config: WarehouseConfig, sim_time: float, rolling_window_s: float = 3600.0) -> float` (`scheduler.py:143-150`).
  - `schedule_tick(self, uow: UnitOfWork, state_id: UUID, config: WarehouseConfig, sim_time: float) -> SchedulerTickReport` (`scheduler.py:192-198`).

### 1.4 `warehouse_sim/src/simulation/engine.py`
- **`EngineBatchSummary`** (`engine.py:39-48`): dataclass with `target_sim_time: float`, `events_processed: int`, `orders_completed: int`, `cases_picked: int`, `pallets_depalletized: int`, `wall_duration_s: float`.
- **`SCPEngine`** (`engine.py:51-995`):
  - `__init__(self, state_id: UUID, config: WarehouseConfig, db: DatabaseManager, auto_generate_pios: Optional[bool] = None) -> None` (`engine.py:63-69`) — raises `ValueError` if `state_id` missing (`engine.py:90-91`).
  - `schedule_event(self, event: SimEvent) -> None` (`engine.py:99-101`).
  - `peek_event(self) -> Optional[SimEvent]` (`engine.py:103-105`).
  - `pop_event(self) -> SimEvent` (`engine.py:107-109`).
  - `handle_event(self, event: SimEvent, uow: UnitOfWork) -> None` (`engine.py:793-810`).
  - `run_slice(self, target_sim_time: float) -> EngineBatchSummary` (`engine.py:812-846`).
  - `create_checkpoint(self, checkpoint_name: str, checkpoint_type: CheckpointType = CheckpointType.MANUAL, uow: Optional[UnitOfWork] = None) -> SimulationCheckpoint` (`engine.py:891-901`).
  - `revert_to_checkpoint(self, checkpoint_id: UUID, prune_future_checkpoints: bool = True) -> SimulationState` (`engine.py:930-943`).
  - `restart_from_genesis(self) -> SimulationState` (`engine.py:945-950`).
  - `rewind_to_time(self, target_sim_time: float, prune_future_checkpoints: bool = True) -> SimulationState` (`engine.py:952-995`).

### 1.5 `warehouse_sim/src/database.py`
- **`DatabaseManager`** (`database.py:42-103`):
  - `__init__(self, db_url: str = "sqlite:///warehouse_sim/data/warehouse_sim.db", echo: bool = False) -> None` (`database.py:45-49`) — configures `PRAGMA foreign_keys=ON`, `journal_mode=WAL`, `busy_timeout=5000`, `synchronous=NORMAL`, `check_same_thread=False` (`database.py:54-75`).
  - `create_db_and_tables(self) -> None` (`database.py:77-85`) — creates parent directory and SQLModel tables.
  - `get_session(self) -> Session` (`database.py:87-89`) — `Session(self.engine, expire_on_commit=False)`.
  - `unit_of_work(self) -> Generator[UnitOfWork, None, None]` (`database.py:91-102`).
- **`ProfileRepository`** (`database.py:109-133`): `get_by_id(profile_id) -> Optional[SimulationProfile]`, `get_by_name(profile_name) -> Optional[SimulationProfile]`, `list_all() -> List[SimulationProfile]`, `save(profile) -> SimulationProfile`, `delete(profile) -> None`.
- **`StateRepository`** (`database.py:136-953`):
  - `get_by_id(state_id) -> Optional[SimulationState]`, `list_states_for_profile(profile_id) -> List[SimulationState]`, `save(state)`, `delete(state)`.
  - `get_checkpoint(checkpoint_id) -> Optional[SimulationCheckpoint]`, `list_checkpoints(active_state_id) -> List[SimulationCheckpoint]` (ordered by `sim_time`), `save_checkpoint(checkpoint)`, `delete_checkpoint(checkpoint)`.
  - `get_events(state_id) -> List[SimulationEventRecord]`, `save_event(event)`.
  - `generate_deterministic_id(state, entity_prefix) -> tuple[UUID, int]`, `next_event_sequence_id(state) -> int`.
  - `export_rng_state(rng) -> str`, `create_seeded_rng(master_seed, rng_state_json=None) -> np.random.Generator`.
  - `create_checkpoint(active_state_id, checkpoint_name, checkpoint_type) -> SimulationCheckpoint` (`database.py:527-565`).
  - `restore_checkpoint_into_active(active_state_id, checkpoint_id, prune_future_checkpoints=True) -> SimulationState` (`database.py:567-653`).
  - `find_nearest_checkpoint_before(active_state_id, target_sim_time) -> Optional[SimulationCheckpoint]` (`database.py:655-672`).
  - `reset_to_genesis(active_state_id) -> SimulationState` (`database.py:674-686`).
  - `compute_state_digest(state_id) -> str` (`database.py:688-953`).
- **`InventoryRepository`** (`database.py:956-1063`): `get_items`, `get_packaging_versions`, `get_loading_aids`, `get_cubatures`, `get_storage_areas`, `get_storage_area_by_type(state_id, area_type)`, `get_loading_units(state_id, area_type=None)`, `get_loading_unit_items(lu_id)`, etc.
- **`OrderRepository`** (`database.py:1066-1137`): `get_repacking_orders(state_id, status=None)`, `get_picking_orders(state_id, status=None)`, `get_picking_order_lines(pio_id)`, `get_transport_orders(state_id, status=None)`, plus `save_*` methods.
- **`StationRepository`** (`database.py:1140-1169`): `get_stations(state_id, station_type=None)`, `get_station_by_code(state_id, code)`, `save_station(station)`.
- **`UnitOfWork`** (`database.py:1176-1205`): exposes `.session`, `.profiles`, `.states`, `.inventory`, `.orders`, `.stations`, `.commit()`, `.rollback()`.

### 1.6 `warehouse_sim/src/models.py`
- **Enums:** `LoadingAidType` (`PALLET`, `TRAY`), `StorageAreaType` (`HIGH_BAY_RESERVE`, `PICKING_RESERVE`, `SHIPPING_BUFFER`), `StationType` (`REPACKING`, `PICKING`), `OperatorType` (`ROBOT`, `WORKER`), `OrderStatus` (`PLANNED`, `RELEASED`, `WAITING_FOR_TRANSPORT`, `IN_PROGRESS`, `COMPLETED`, `BLOCKED`, `CANCELLED`), `SimulationRunStatus` (`INITIALIZED`, `RUNNING`, `PAUSED`, `SAVED`, `COMPLETED`), `CheckpointType` (`GENESIS`, `AUTO`, `MANUAL`) (`models.py:44-87`).
- **Entities used by `SimulationManager`:** `SimulationProfile` (`models.py:93-99`), `SimulationState` (`models.py:102-118`), `SimulationCheckpoint` (`models.py:121-130`), `SimulationEventRecord` (`models.py:133-145`), `StorageArea` (`models.py:221-228`), `RepackingStation` (`models.py:231-242`), `LoadingUnit` (`models.py:245-315`), `LoadingUnitItem` (`models.py:317-326`), `RepackingOrder` (`models.py:329-348`), `PickingOrder` (`models.py:351-371`), `PickingOrderLine` (`models.py:374-394`), `TransportOrder` (`models.py:397-411`).

### 1.7 `warehouse_sim/src/config_schema.py`
- **`WarehouseConfig(BaseModel)`** (`config_schema.py:129-238`) with `profile_name`, `description`, `clock: ClockConfig`, `storage: StorageConfig`, `stations: StationsConfig`, `transport: TransportDurationsConfig`, `loading_aids: list[LoadingAidConfig]`, `cubatures: list[CubatureConfig]`, `items: list[ItemCatalogEntry]`, `pio_generator: PIOGeneratorConfig`.
- **`load_warehouse_config(yaml_path: str | Path) -> WarehouseConfig`** (`config_schema.py:241-253`) — raises `FileNotFoundError` if path missing, `ConfigValidationError(ValueError)` if YAML root is not a `dict`, or `pydantic.ValidationError` on schema/cross-field failures.

### 1.8 `warehouse_sim/src/generators/pio_generator.py`
- **`PickingOrderGenerator`** (`pio_generator.py:486-611`):
  - `__init__(self, config: PIOGeneratorConfig, rng: Optional[np.random.Generator] = None) -> None` (`pio_generator.py:493-499`)
  - `export_rng_state(self) -> str` (`pio_generator.py:501-503`)
  - `restore_rng_state(self, rng_state_json: str) -> None` (`pio_generator.py:505-507`)
  - `build_context(self, session: Session, state: SimulationState, config: WarehouseConfig) -> PIOGenerationContext` (`pio_generator.py:509-552`)
  - `generate_and_persist(self, uow: UnitOfWork, state_id: UUID, config: WarehouseConfig, batch_size: Optional[int] = None) -> list[PickingOrder]` (`pio_generator.py:554-611`) — restores RNG from `state.rng_state_json`, creates orders + lines, updates `state.rng_state_json`, logs `PIO_BATCH_GENERATED` `SimulationEventRecord`.

---

## 2. Domain Exceptions & Required Phase 4 Service Exceptions

### Existing Exceptions
- In `warehouse_sim/src/models.py:16-38`:
  - `DomainError(Exception)` (`models.py:16`)
  - `CubatureOverflowError(DomainError)` (`models.py:20`)
  - `InvalidPickingReserveTrayError(DomainError)` (`models.py:24`)
  - `UnknownPIOStrategyError(DomainError)` (`models.py:28`)
  - `IncompatibleCubatureError(DomainError)` (`models.py:32`)
  - `InvalidRewindTargetError(DomainError)` (`models.py:36`) — already raised by `SCPEngine.rewind_to_time()` (`engine.py:961,980`).
- In `warehouse_sim/src/config_schema.py:12`:
  - `ConfigValidationError(ValueError)`.

### New Phase 4 Service Exceptions Needed (`Documentation/05_Service_Layer_and_CLI.md:218-222`)
Defined in `warehouse_sim/src/services/sim_service.py` (or in `models.py` and re-exported in `sim_service.py`; inheriting from `DomainError` keeps all domain/service errors under one hierarchy):
1. **`StateNotFoundError(DomainError)`**: Raised by `resume_state`, `get_metrics`, `list_checkpoints`, `restart_state`, or operations requiring an active/valid `SimulationState` when `state_id` does not exist or no active state is loaded (maps to HTTP `404` in v2.0 FastAPI).
2. **`CheckpointNotFoundError(DomainError)`**: Raised by `revert_to_checkpoint(checkpoint_id)` when `checkpoint_id` does not exist or does not belong to the active state (maps to HTTP `404`).
3. **`SimulationStateConflictError(DomainError)`**: Raised by `step()` when the background simulation loop is `RUNNING` (`"Cannot manually step while continuous loop is RUNNING; call pause() first."`, Doc 05:218), or when an operation conflicts with lifecycle state (maps to HTTP `409`).
4. *(Optional/Helpful)* **`ProfileNotFoundError(DomainError)`**: Raised by `create_state(profile_name, ...)` if `profile_name` has not been loaded via `load_config()` (or raise `StateNotFoundError`/`ValueError` — `ProfileNotFoundError(DomainError)` is cleanest).
- **Important translation note:** Underlying `SCPEngine.__init__` (`engine.py:91`), `StateRepository.restore_checkpoint_into_active` (`database.py:576,580`), `StateRepository.reset_to_genesis` (`database.py:678`), and `SCPScheduler.schedule_tick` (`scheduler.py:205`) raise `ValueError` for missing IDs; `SimulationManager` should pre-check existence inside `UnitOfWork` (or translate) so callers always receive `StateNotFoundError` / `CheckpointNotFoundError`.
- Invalid speed multiplier (`multiplier < 0.1` or `multiplier > 10000.0`, or `<= 0`) continues to raise `ValueError` via `SimulationClock.set_speed` (`clock.py:67-70`, Doc 05:222).

---

## 3. `SCPEngine` State, Clock, Checkpointing, Rewind, Restart, and Resume Mechanics

### 3.1 Active State & `SimulationClock` Lifecycle
- `SCPEngine.__init__(state_id, config, db)` instantiates `self.clock = SimulationClock(speed_multiplier=config.clock.initial_speed_multiplier)` (`engine.py:74`) and calls `_rebuild_in_memory_state(state, uow)` (`engine.py:93`).
- **Critical Gap in `_rebuild_in_memory_state` (`engine.py:852-856`):** `_rebuild_in_memory_state` sets `self.clock.sim_time = round(state.sim_time, 6)` and `self.clock.status = state.status`, **but does NOT restore `self.clock.speed_multiplier` from `state.speed_multiplier`**. When `SimulationManager.resume_state(state_id)` or `revert_to_checkpoint` / `restart_from_genesis` runs, `SimulationManager` must explicitly call `engine.clock.set_speed(state.speed_multiplier)` so `clock.speed_multiplier` matches the persisted `SimulationState`.
- **Critical Gap in `SCPEngine.run_slice` (`engine.py:830-836`):** `run_slice()` updates `state.sim_time` and `state.rng_state_json`, **but does NOT persist `state.status`, `state.speed_multiplier`, `state.updated_at`, or `state.state_digest`**. `SimulationManager` must persist `state.status` (`RUNNING`, `PAUSED`, `SAVED`, `COMPLETED`), `state.speed_multiplier`, and `state.updated_at` via `UnitOfWork` on `start()`, `pause()`, `resume()`, `set_speed()`, `step()`, and `save_state()`.
- **Digest Stability:** `StateRepository.compute_state_digest(state_id)` (`database.py:933-953`) hashes `sim_time`, `rng_state_json`, `next_entity_seq`, `next_event_seq`, and all persistent warehouse entities/events—explicitly **excluding** `state.status`, `state.speed_multiplier`, `state.hours_of_supply`, `state.state_digest`, and `updated_at`. Therefore, changing `speed_multiplier` or pausing/resuming never invalidates bit-for-bit digest determinism.

### 3.2 Auto-Checkpointing (`engine.py:220-243, 880-890`)
- `StateBootstrapper` schedules the first `AUTO_SAVE_CHECKPOINT` event at `sim_time = config.clock.checkpoint_interval_sim_s` with `priority = 90` (`bootstrap.py:394-403`).
- `_handle_auto_save_checkpoint` (`engine.py:220-243`) first schedules the *next* `AUTO_SAVE_CHECKPOINT` at `event.sim_time + checkpoint_interval_sim_s` (`engine.py:227-236`), then calls `self.create_checkpoint(f"AUTO-{int(event.sim_time)}", CheckpointType.AUTO, uow=uow)` (`engine.py:238-242`). Because the next event is scheduled before snapshotting, restoring an `AUTO` checkpoint automatically restores the recurring `AUTO_SAVE_CHECKPOINT` timer.
- `_create_checkpoint_in_uow` (`engine.py:903-928`) flushes `clock.sim_time` and `rng` state to `SimulationState`, syncs the in-memory `self.events` heap to `SimulationEventRecord` (`_sync_heap_to_db`, `engine.py:115-141`), calls `uow.states.create_checkpoint(...)`, and calls `_prune_auto_checkpoints(uow)` (`engine.py:880-890`) to keep at most `config.clock.max_retained_auto_checkpoints` `AUTO` checkpoints (never deleting `GENESIS` or `MANUAL`).

### 3.3 `revert_to_checkpoint`, `rewind_to_time`, and `restart_from_genesis`
- **`revert_to_checkpoint(checkpoint_id, prune_future_checkpoints=True)` (`engine.py:930-943`):** Calls `uow.states.restore_checkpoint_into_active(...)` (`database.py:567-653`), which deletes active child rows in reverse FK order, copies snapshot child rows with `_CHECKPOINT_ID_MAP` to preserve original active entity UUIDs, restores scalar fields (setting `status = SimulationRunStatus.PAUSED`), optionally prunes future non-`GENESIS` checkpoints, and calls `self._rebuild_in_memory_state(state, uow)`.
- **`restart_from_genesis()` (`engine.py:945-950`):** Calls `uow.states.reset_to_genesis(self.state_id)` (`database.py:674-686`), reverting to `state.genesis_checkpoint_id` with `prune_future_checkpoints=True` and rebuilding in-memory state.
- **`rewind_to_time(target_sim_time, prune_future_checkpoints=True)` (`engine.py:952-995`):**
  1. Validates `0.0 <= target_sim_time <= current_sim_time`, else raises `InvalidRewindTargetError` (`engine.py:958-963`).
  2. Shortcuts: `target_sim_time == current_sim_time` returns current `SimulationState`; `target_sim_time == 0.0` calls `restart_from_genesis()` (`engine.py:966-974`).
  3. Calls `uow.states.find_nearest_checkpoint_before(self.state_id, target_sim_time)` (`engine.py:978-982`), reverts to that checkpoint (`engine.py:985`), and if `ckpt_time < target_sim_time`, deterministically fast-forwards via `self.run_slice(target_sim_time)` (`engine.py:988-989`).

### 3.4 PRNG & Heap Restoration on `resume_state(state_id)` and `trigger_pio_batch`
- Constructing `SCPEngine(state_id, config, db)` invokes `_rebuild_in_memory_state(state, uow)` (`engine.py:852-879`), which:
  1. Restores `self.rng = uow.states.create_seeded_rng(state.master_seed, state.rng_state_json)`.
  2. Instantiates `self.generator = PickingOrderGenerator(self.config.pio_generator, self.rng)`.
  3. Queries `uow.states.get_events(self.state_id)`, filters `r.event_type in {e.value for e in EventType}` (excluding audit-only records like `PIO_BATCH_GENERATED` and `_CHECKPOINT_ID_MAP`), builds `SimEvent` instances, and runs `heapq.heapify(self.events)`.
- To construct `SCPEngine` during `resume_state(state_id)`, `SimulationManager` loads `SimulationState`, fetches `SimulationProfile` via `uow.profiles.get_by_id(state.profile_id)`, parses `WarehouseConfig.model_validate(yaml.safe_load(profile.config_yaml))`, constructs `SCPEngine`, and syncs `engine.clock.set_speed(state.speed_multiplier)`.
- **PRNG Sync on `trigger_pio_batch(count)`:** `PickingOrderGenerator.generate_and_persist(uow, state_id, config, batch_size=count)` (`pio_generator.py:554-611`) reads `state.rng_state_json`, generates orders, and writes back the updated `state.rng_state_json`. If executed while `SCPEngine` is loaded, `SimulationManager` should ensure `state.sim_time = engine.clock.sim_time` beforehand (so `planned_start_time` uses live virtual time) and refresh `engine.rng` / `engine.generator` from `state.rng_state_json` afterward so subsequent auto-waves stay synchronized.

---

## 4. Computing `WarehouseMetricsSnapshot` & Maintaining the Cached Snapshot

### 4.1 Exact Field Mapping (`Documentation/05_Service_Layer_and_CLI.md:80-121`)
All queries execute within a single `UnitOfWork` (or SQL aggregates) for `state_id`:

| DTO / Field | Exact Computation / Source |
|---|---|
| `state_id`, `profile_name`, `state_name` | `SimulationState.id`, `SimulationProfile.profile_name`, `SimulationState.state_name` |
| `sim_time_s` | `round(state.sim_time, 6)` |
| `sim_time_formatted` | Phase 4 Decision: `HH:MM:SS` (`< 86400s`) or `Xd HH:MM:SS` (`>= 86400s`) from `int(sim_time_s)` |
| `speed_multiplier` | `clock.speed_multiplier` (or `state.speed_multiplier`) |
| `run_status` | `clock.status` (kept in sync with `state.status`) |
| `state_digest` | `uow.states.compute_state_digest(state_id)` — **Critical:** `SCPEngine.run_slice()` does NOT update `state.state_digest` (`engine.py:830-836`), yet Doc 05:204-205 asserts `metrics.state_digest` matches at `t=1800.0`, `GENESIS`, and replayed `t=3600.0`. Therefore `SimulationManager` must compute `compute_state_digest(state_id)` when building the snapshot (and can persist `state.state_digest` on pause/save/checkpoint/snapshot build). |
| `high_bay_pallets_count` | `StorageArea` (`area_type == HIGH_BAY_RESERVE`) -> `current_units_count` (`bootstrap.py:363`, `scheduler.py:466`, `engine.py:326`) |
| `shipping_buffer_pallets_count` | `StorageArea` (`area_type == SHIPPING_BUFFER`) -> `current_units_count` (`engine.py:365`) |
| `picking_reserve.current_trays` | `StorageArea` (`area_type == PICKING_RESERVE`) -> `current_units_count` |
| `picking_reserve.inbound_reserved_trays` | `StorageArea` (`area_type == PICKING_RESERVE`) -> `reserved_inbound_count` (`scheduler.py:470`, `engine.py:308`) |
| `picking_reserve.max_trays` | `picking_reserve.max_capacity_units or config.storage.picking_reserve_max_trays` |
| `picking_reserve.utilization_pct` | `round(100.0 * current_trays / max_trays, 2)` if `max_trays > 0` else `0.0` |
| `picking_reserve.hours_of_supply` | `state.hours_of_supply` (kept updated by `bootstrap.py:413` & `scheduler.py:208`) |
| `picking_reserve.distinct_skus_in_reserve` | Single SQL aggregate: `SELECT COUNT(DISTINCT LoadingUnitItem.item_id)` joined to `LoadingUnit` where `LoadingUnit.state_id == state_id`, `LoadingUnit.current_area_type == StorageAreaType.PICKING_RESERVE`, `LoadingUnit.in_transit_tpo_id.is_(None)` (`engine.py:298-300`, `scheduler.py:517-518`) |
| `repacking_robot_stations` | `RepackingStation` where `station_type == REPACKING` and `operator_type == ROBOT`: `total_stations`, `busy_stations = sum(s.is_busy)`, `idle_stations = total - busy`, `utilization_pct = round(100.0 * busy / total, 2)` (else `0.0`) |
| `repacking_worker_stations` | Same for `(REPACKING, WORKER)` |
| `picking_robot_stations` | Same for `(PICKING, ROBOT)` |
| `rpo_counts` (`OrderCountsTelemetry`) | `SELECT RepackingOrder.status, COUNT(*) ... GROUP BY status` mapped to `planned`, `released`, `waiting_for_transport`, `in_progress`, `completed`, `blocked` (note: `CANCELLED` excluded from those 6 fields per schema `Doc 05:94-100`) |
| `pio_counts` (`OrderCountsTelemetry`) | Same `GROUP BY status` on `PickingOrder` |
| `tpo_counts` (`OrderCountsTelemetry`) | Same `GROUP BY status` on `TransportOrder` |
| `sla_on_time_pct` | Phase 4 Decision: if `completed == 0`, return `100.0`; else `round(100.0 * on_time / total_completed, 2)` where `on_time` counts `PickingOrder` with `status == COMPLETED` and `actual_finish_time is not None` and `actual_finish_time <= latest_finish_time` (`engine.py:694-695`, `models.py:364-366`). |

### 4.2 Snapshot Caching & Thread-Safety Design
- **Locking (`threading.RLock`):** `SimulationManager` acquires `self._lock` (`RLock`) around tick-boundary mutations (`step`, each `run_slice` batch inside the background daemon loop, `start`, `pause`, `resume`, `set_speed`, `trigger_pio_batch`, `save_state`, `revert_to_checkpoint`, `rewind_to_time`, `restart_state`, `create_state`, `resume_state`).
- **Background Loop (`start()`):** Spawns a `threading.Thread(..., daemon=True)` gated by a `threading.Event` stop/pause signal. Each iteration:
  1. Acquires `self._lock`, reads `speed_multiplier` and `max_batch_window_wall_ms`, computes `target_sim_time = clock.sim_time + delta_sim`, runs `engine.run_slice(target_sim_time)`, syncs `state.status` & `state.speed_multiplier`, rebuilds the immutable `WarehouseMetricsSnapshot`, and swaps `self._cached_metrics = snapshot` atomically.
  2. Releases `self._lock` and sleeps remaining wall-clock budget outside the lock (`Phase 4 Decision`, `.gsd/DECISIONS.md:70`) so `pause()`, `set_speed()`, `rewind_to_time()`, and `save_state()` are responsive.
- **Lock-Free $O(1)$ `get_metrics(state_id=None)`:**
  - If `state_id is None` or `state_id == self._active_state_id`: return `self._cached_metrics` immediately without acquiring DB connections or blocking the writer thread (if `self._cached_metrics is None`, raise `StateNotFoundError`).
  - If `state_id` refers to a different (inactive) state: query DB read-only via `UnitOfWork` and return a newly built `WarehouseMetricsSnapshot` (raising `StateNotFoundError` if missing).
- **Auto-Pause on Rewind/Revert/Restart (`Phase 4 Decision`, `.gsd/DECISIONS.md:75`):** If `_running` when `revert_to_checkpoint`, `rewind_to_time`, or `restart_state` is called, invoke `self.pause()` (waiting for the background thread to join cleanly) before calling `SCPEngine` restoration and refreshing `self._cached_metrics`.

---

## 5. Existing Tests vs. Needed Phase 4 Integration Tests (`REQ-09`, `REQ-10`)

### 5.1 Existing Test Suite (`warehouse_sim/tests/`)
1. `test_config_schema.py` (228 lines, 13 tests): YAML parsing, cross-field capacity/cubature/PKV/station validation, both reference YAML profiles.
2. `test_models.py` (424 lines, 6 tests): SQLite PRAGMAs, `PackagingVersion`, cubature validation, FK cascades, multi-state DB isolation, `repacking_station` table name.
3. `test_state_repository.py` (436 lines, 7 tests): deterministic `uuid5` IDs, PRNG serialization, checkpoint clone/digest equality, checkpoint restore, genesis reset, `find_nearest_checkpoint_before`, clone isolation.
4. `test_pio_generator.py` (936 lines, 12 tests): strategy registry, distributions, canonical SKU sorting, pack-pattern sequencing, `IncompatibleCubatureError`, ABC weighting, cubature overflow cap/split, `generate_and_persist`, cross-run determinism.
5. `test_simulation_clock.py` (139 lines, 7 tests): `InvalidRewindTargetError`, microsecond quantization, `SimEvent` ordering, `SimulationClock` speed bounds & lifecycle.
6. `test_simulation_bootstrap.py` (248 lines, 3 tests): `default_warehouse.yaml` & `high_throughput_warehouse.yaml` bootstrapping and determinism.
7. `test_simulation_scheduler.py` (807 lines, 14 tests): robot preference, worker fallback on deadline violation, station exclusivity, Hours of Supply, capacity gate, EDD head-of-line reservation, stockout -> `BLOCKED`, layer quantization, FIFO tray allocation, picking station assignment.
8. `test_simulation_engine.py` (661 lines, 8 tests): heap init, DB sync audit preservation, recurring waves/ticks, 1-layer & full-pallet repacking, picking execution, capacity bounds.
9. `test_engine_rewind_determinism.py` (312 lines, 6 tests): checkpoint pruning, rewind bounds/shortcuts, cross-speed determinism (`5s` steps vs `360s` batch), arbitrary timestamp rewind (`250s`), genesis restart (`600s -> 0s`).

*(Note: `.venv` was not present in this git worktree so `pytest` could not be executed here; test counts are from source inspection.)*

### 5.2 Remaining Tests Needed for Phase 4 (`REQ-09`, `REQ-10`)
1. **Service Layer Unit & Concurrency Tests (`test_sim_service.py`):**
   - `SimulationManager` DB path/URL resolution (default `warehouse_sim/data/warehouse_sim.db`, filesystem paths, `sqlite:///...`, `:memory:`).
   - All 16 public `SimulationManager` methods return valid Pydantic `BaseModel`s (`.model_dump_json()` round-trip) or `list[PickingOrder]`.
   - Exception mapping: `StateNotFoundError`, `CheckpointNotFoundError`, `SimulationStateConflictError` (`step()` while `RUNNING`), `InvalidRewindTargetError`, `ValueError` (invalid speed).
   - `start()` idempotency when `RUNNING`; `pause()` -> `resume()` -> `set_speed()` live updates; `get_metrics()` $O(1)$ non-blocking cached read while background thread runs; `trigger_pio_batch(count)` updates orders & PRNG state cleanly.
   - Auto-pause behavior when `revert_to_checkpoint`, `rewind_to_time`, or `restart_state` is called while `RUNNING`.
   - All `WarehouseMetricsSnapshot` fields verified (including `distinct_skus_in_reserve`, `inbound_reserved_trays`, `sla_on_time_pct` at 0 completed and >0 completed, station utilizations, order counts, `sim_time_formatted` for `<24h` and `>=24h`).
2. **End-to-End Integration & CLI Tests (`test_e2e_cli_and_determinism.py`):**
   - **Multi-profile isolation:** Load `default_warehouse.yaml` and `high_throughput_warehouse.yaml` into one SQLite DB, step both, verify zero cross-talk in counts/orders/digests.
   - **Cross-speed determinism (`REQ-10`, `SPEC.md:33`):** Run identical seed/profile to `t = 3600.0` at `10x` vs `10,000x` via `SimulationManager` and assert bit-for-bit identical `state_digest`, entity UUIDs, and inventory locations.
   - **Rewind & genesis restart (`SPEC.md:34`):** Advance to `t = 3600.0`, rewind to `t = 1800.0`, call `restart_state()`, replay to `t = 3600.0`, asserting bit-for-bit identical `state_digest` at `t = 1800.0`, `t = 0.0` (`GENESIS`), and `t = 3600.0`.
   - **CLI (`main.py`) verification:** Run normal mode (`--config`, `--speed`, `--duration`, `--db`), `--demo-multi-state` end-to-end (`SPEC.md:35`, `Doc 05:200-205`), and `SIGINT`/`SIGTERM` graceful pause-and-save verification (`Doc 05:223`).
