# Phase 3 Research — Simulation Clock, Scheduler & Engine

> **Phase:** 3 (`SimulationClock`, `SCPScheduler`, `SCPEngine`, `StateBootstrapper`)
> **Discovery Level:** 2
> **Date:** 2026-11-13
> **Sources:** `warehouse_sim/src/models.py`, `warehouse_sim/src/database.py`, `warehouse_sim/src/generators/pio_generator.py`, `warehouse_sim/src/config_schema.py`, `warehouse_sim/config/*.yaml`, `Documentation/01_Domain_Models_and_Persistence.md`, `Documentation/04_Simulation_Clock_and_Engine.md`, `Documentation/05_Service_Layer_and_CLI.md`, `.gsd/DECISIONS.md`, `.gsd/SPEC.md`

---

## 1. Existing Persistence, Repository, PRNG, Checkpointing & Digest APIs

### 1.1 `DatabaseManager` & `UnitOfWork` (`warehouse_sim/src/database.py`)
- **`DatabaseManager(db_url="sqlite:///warehouse_sim/data/warehouse_sim.db", echo=False)`** (`database.py:42-103`):
  - Sets `check_same_thread=False` for SQLite (`database.py:54-55`).
  - Enforces SQLite pragmas on every connection via `@event.listens_for(self.engine, "connect")`: `PRAGMA foreign_keys=ON`, `PRAGMA journal_mode=WAL`, `PRAGMA busy_timeout=5000`, `PRAGMA synchronous=NORMAL` (`database.py:65-75`).
  - `create_db_and_tables()` creates parent directories for file-backed SQLite and runs `SQLModel.metadata.create_all(self.engine)` (`database.py:77-85`).
  - `get_session()` returns `Session(self.engine, expire_on_commit=False)` (`database.py:87-89`).
  - `unit_of_work()` yields a `UnitOfWork(session)`, auto-commits if `not uow.committed`, and rolls back on exception (`database.py:91-102`).
- **`UnitOfWork(session)`** (`database.py:1171-1200`):
  - Exposes `session: Session`, `profiles: ProfileRepository`, `states: StateRepository`, `inventory: InventoryRepository`, `orders: OrderRepository`, `stations: StationRepository`, and `committed: bool`.
  - Provides `commit()`, `rollback()`, `__enter__()`, `__exit__()`.

### 1.2 Repositories (`warehouse_sim/src/database.py`)
- **`ProfileRepository`** (`database.py:109-133`): `get_by_id`, `get_by_name`, `list_all`, `save`, `delete`.
- **`InventoryRepository`** (`database.py:951-1058`):
  - `save(entity)` (`database.py:957-960`)
  - Items: `get_items(state_id)`, `get_item_by_number(state_id, item_number)`, `save_item(item)` (`database.py:963-974`)
  - PKVs: `get_packaging_versions(state_id, item_id=None)`, `save_packaging_version(pkv)` (`database.py:977-986`)
  - LoadingAids: `get_loading_aids(state_id)`, `get_loading_aid_by_code(state_id, code)`, `save_loading_aid(aid)` (`database.py:989-1000`)
  - Cubatures: `get_cubatures(state_id)`, `get_cubature_by_name(state_id, name)`, `save_cubature(cubature)` (`database.py:1003-1014`)
  - StorageAreas: `get_storage_areas(state_id)`, `get_storage_area_by_type(state_id, area_type)`, `save_storage_area(area)` (`database.py:1017-1028`)
  - LoadingUnits: `get_loading_units(state_id, area_type=None)`, `get_loading_unit_by_barcode(state_id, barcode)`, `save_loading_unit(lu)` (`database.py:1031-1048`)
  - LoadingUnitItems: `get_loading_unit_items(lu_id)`, `save_loading_unit_item(lui)` (`database.py:1051-1058`)
  - *Note:* No delete helpers exist on `InventoryRepository`; decommissioning empty pallets or consumed trays must use `uow.session.delete(obj)` + `uow.session.flush()` (note `LoadingUnit.items` has `cascade="all, delete-orphan"` at `models.py:258`).
- **`OrderRepository`** (`database.py:1061-1132`):
  - `save(entity)`, `get_repacking_orders(state_id, status=None)`, `save_repacking_order(rpo)`, `get_picking_orders(state_id, status=None)`, `save_picking_order(pio)`, `get_picking_order_lines(pio_id)` (ordered by `sequence_index`), `save_picking_order_line(line)`, `get_transport_orders(state_id, status=None)`, `save_transport_order(tpo)`.
- **`StationRepository`** (`database.py:1135-1164`):
  - `get_stations(state_id, station_type=None)`, `get_station_by_code(state_id, code)`, `save_station(station)`, `save(station)`.

### 1.3 `StateRepository`: Events, Deterministic IDs, PRNG, Checkpoints & Digest (`database.py:136-948`)
- **State CRUD:** `get_by_id(state_id)`, `list_states_for_profile(profile_id)`, `save(state)`, `delete(state)` (`database.py:142-156`).
- **Deterministic IDs & Monotonic Sequences:**
  - `generate_deterministic_id(state, entity_prefix) -> tuple[UUID, int]`: increments `state.next_entity_seq` and returns `(uuid5(state.id, f"{entity_prefix}:{seq}"), seq)` (`database.py:195-200`).
  - `next_event_sequence_id(state) -> int`: increments and returns `state.next_event_seq` (`database.py:202-206`).
- **PRNG State Helpers:**
  - `export_rng_state(rng: np.random.Generator) -> str`: `json.dumps(rng.bit_generator.state)` (`database.py:208-210`).
  - `create_seeded_rng(master_seed: int, rng_state_json: Optional[str] = None) -> np.random.Generator`: constructs `np.random.PCG64(master_seed)` and optionally restores `bit_gen.state = json.loads(rng_state_json)` (`database.py:212-217`).
- **Event Persistence (`SimulationEventRecord`):**
  - `get_events(state_id) -> List[SimulationEventRecord]`: queries `SimulationEventRecord` for `state_id`, ordered by `(sim_time, priority, sequence_id)` (`database.py:178-188`).
  - `save_event(event) -> SimulationEventRecord`: adds and flushes (`database.py:190-193`).
  - *Important:* There is no `delete_events()` helper on `StateRepository`. `SimulationEventRecord` has composite index `ix_event_record_state_sim_time_priority_seq` (`models.py:131`).
- **Checkpointing & Restore:**
  - `get_checkpoint(checkpoint_id)`, `list_checkpoints(active_state_id)` (ordered by `sim_time`), `save_checkpoint(checkpoint)`, `delete_checkpoint(checkpoint)` (`database.py:158-176`).
  - `clone_state_as_checkpoint(source_state_id, new_state_name, is_checkpoint_snapshot=True) -> SimulationState` (`database.py:485-520`): deep-copies `SimulationState` and all 13 child tables using `uuid5(target_state_id, str(old_id))`, writing `_CHECKPOINT_ID_MAP` when `is_checkpoint_snapshot=True` (`database.py:471-480`).
  - `create_checkpoint(active_state_id, checkpoint_name, checkpoint_type) -> SimulationCheckpoint` (`database.py:522-560`): calls `compute_state_digest(active_state_id)`, clones snapshot, sets `active_state.genesis_checkpoint_id = checkpoint.id` if `CheckpointType.GENESIS`.
  - `restore_checkpoint_into_active(active_state_id, checkpoint_id, prune_future_checkpoints=True) -> SimulationState` (`database.py:562-648`): deletes active child rows in reverse FK order, restores original active entity UUIDs via `_CHECKPOINT_ID_MAP`, restores scalar fields (`sim_time`, `speed_multiplier`, `hours_of_supply`, `master_seed`, `rng_state_json`, `next_entity_seq`, `next_event_seq`, `state_digest`), sets `status = SimulationRunStatus.PAUSED`, and optionally deletes future non-`GENESIS` checkpoints and their snapshot states (`database.py:628-646`).
  - `find_nearest_checkpoint_before(active_state_id, target_sim_time) -> Optional[SimulationCheckpoint]` (`database.py:650-667`): returns latest checkpoint with `sim_time <= target_sim_time`, ordered by `(sim_time.desc(), created_at.desc())`.
  - `reset_to_genesis(active_state_id) -> SimulationState` (`database.py:669-681`): delegates to `restore_checkpoint_into_active(..., checkpoint_id=active_state.genesis_checkpoint_id, prune_future_checkpoints=True)`.
- **State Digest (`compute_state_digest(state_id) -> str`):** (`database.py:683-948`):
  - Flushes session (`database.py:685`) and computes SHA-256 over canonical sorted JSON (`database.py:947-948`) containing: `sim_time` (rounded 6), `rng_state_json`, `next_entity_seq`, `next_event_seq`, and sorted natural-key representations of `StorageArea`, `RepackingStation`, `LoadingAid`, `LoadingUnitCubature`, `Item`, `PackagingVersion`, `LoadingUnit`, `LoadingUnitItem`, `RepackingOrder`, `PickingOrder`, `PickingOrderLine`, `TransportOrder`, and `SimulationEventRecord` (excluding `event_type == "_CHECKPOINT_ID_MAP"`).
  - *Note:* `SimulationState.status`, `speed_multiplier`, and `hours_of_supply` are excluded from the digest (`database.py:928-932`), preserving cross-speed and pause/resume digest invariance.

### 1.4 Domain Models, Enums & Methods (`warehouse_sim/src/models.py`)
- **Exceptions:** `DomainError`, `CubatureOverflowError`, `InvalidPickingReserveTrayError`, `UnknownPIOStrategyError`, `IncompatibleCubatureError` (`models.py:16-34`).
- **Enums:** `LoadingAidType`, `StorageAreaType`, `StationType`, `OperatorType`, `OrderStatus`, `SimulationRunStatus`, `CheckpointType` (`models.py:40-83`).
- **Domain Helpers & Constraints:**
  - `PackagingVersion.__init__`: auto-computes/validates `cases_per_pallet == layers_per_pallet * cases_per_layer` and `case_volume_m3 = round(L * W * H, 6)` (`models.py:181-194`).
  - `LoadingUnit`: `calculate_volumes(loading_aid, pkv_map)`, `validate_cubature(loading_aid, cubature, pkv_map)` (raises `CubatureOverflowError`), `validate_picking_reserve_tray(loading_aid)` (requires `TRAY`, `<= 1` unique `item_id`, `total_cases == 1`, raises `InvalidPickingReserveTrayError`) (`models.py:261-310`).
  - `LoadingUnitItem.case_quantity` has `ge=1` (`models.py:319`) — `case_quantity` cannot be updated to `0`; depleted `LoadingUnitItem` rows must be deleted.
  - `PickingOrderLine`: uses `sequence_index` (`0..k-1`) and `@property line_sequence` (`1..k`) (`models.py:379-390`).
  - Aliases (`models.py:414-417`): `StorageLocation = StorageArea`, `Container = LoadingUnit`, `OrderLine = PickingOrderLine`, `Station = RepackingStation`.

---

## 2. Integration of `pio_generator.py` with `SCPEngine`, RNG State & `UnitOfWork`

- **Instantiation & Strategy Registry (`warehouse_sim/src/generators/pio_generator.py`):**
  - `PIOStrategyRegistry` registers `"statistical_multi_sku"` (`StatisticalMultiSKUStrategy`, `pio_generator.py:170`) and `"abc_velocity_weighted"` (`ABCVelocityWeightedStrategy`, `pio_generator.py:404`).
  - `PickingOrderGenerator(config: PIOGeneratorConfig, rng: Optional[np.random.Generator] = None)` calls `PIOStrategyRegistry.create(config, rng)` (`pio_generator.py:493-499`).
- **Context Assembly (`build_context`):** (`pio_generator.py:509-552`)
  - Queries `Item`, `PackagingVersion`, target `LoadingUnitCubature` matching `config.pio_generator.target_outbound_cubature`, and its `LoadingAid` for `state.id`.
  - Reads `current_sim_time=state.sim_time`, `fastest_picking_case_time_s=config.stations.picking_robot.time_per_case_s`, and `picking_reserve_to_station_transit_s=config.transport.picking_reserve_to_picking_s`.
  - **Engine Requirement:** Before calling `generator.generate_and_persist(uow, state_id, config)`, `SCPEngine` MUST update `state.sim_time` to the current event's `sim_time` so `PIO.planned_start_time` (`current_sim_time + planned_start_lead_time_s`), `planned_finish_time`, and `latest_finish_time` (`pio_generator.py:374-383`) reflect the arrival event timestamp rather than a stale `state.sim_time`.
- **RNG Synchronization & Persistence (`generate_and_persist`):** (`pio_generator.py:554-611`)
  - Restores `self.strategy.rng` from `state.rng_state_json` if non-empty and `!= "{}"` (`pio_generator.py:566-567`).
  - Assigns deterministic IDs and barcodes (`PIO-{seq:06d}`, `POL` IDs) via `uow.states.generate_deterministic_id(state, ...)` (`pio_generator.py:574-586`).
  - Exports updated PRNG state back to `state.rng_state_json` and saves `state` (`pio_generator.py:592-593`).
  - **Critical Engine Synchronization:** If `SCPEngine` also holds an in-memory `np.random.Generator` (e.g., for other stochastic draws), it MUST keep `state.rng_state_json` synced before calling `generate_and_persist()` and reload its in-memory RNG from `state.rng_state_json` afterward so PRNG state never forks or goes stale.
  - Calls `uow.session.flush()`, NOT `uow.commit()` (`pio_generator.py:609`), participating atomically in `SCPEngine`'s `UnitOfWork` transaction.
- **Event Record Side-Effect (`PIO_BATCH_GENERATED`):**
  - `generate_and_persist()` appends an audit `SimulationEventRecord` with `event_type="PIO_BATCH_GENERATED"`, `sim_time=state.sim_time`, `priority=10`, using `uow.states.next_event_sequence_id(state)` (`pio_generator.py:595-608`).
  - `compute_state_digest()` hashes all `SimulationEventRecord` rows except `"_CHECKPOINT_ID_MAP"` (`database.py:702-710, 916-926`), so `"PIO_BATCH_GENERATED"` records are part of the canonical state digest and MUST NOT be deleted when `SCPEngine` flushes/replaces pending `SimEvent` records in `SimulationEventRecord`! Likewise, when restoring the pending min-heap from `SimulationEventRecord`, `SCPEngine` MUST filter out `"_CHECKPOINT_ID_MAP"` and `"PIO_BATCH_GENERATED"` (only loading recognized pending `EventType` records).
- **Automatic `PIO_WAVE_ARRIVAL` Scheduling (`.gsd/DECISIONS.md:55`):**
  - `SCPEngine` schedules recurring `PIO_WAVE_ARRIVAL` events every `config.pio_generator.order_arrival_interval_s` (`180.0s` in `default`, `30.0s` in `high_throughput`) by default, toggleable via `config.pio_generator.custom_options.get("auto_generate_pios", True)` or an engine constructor flag.
  - When `PIO_WAVE_ARRIVAL` fires (e.g., first wave at `t = 0.0` or `order_arrival_interval_s`, and recurring every `order_arrival_interval_s`), `SCPEngine` calls `generator.generate_and_persist(uow, state_id, config)` and schedules the next `PIO_WAVE_ARRIVAL` at `round(event.sim_time + order_arrival_interval_s, 6)`.

---

## 3. Config Schema, YAML Profiles & `04_Simulation_Clock_and_Engine.md` Constraints

### 3.1 Configuration Fields & Invariants (`config_schema.py` & `config/*.yaml`)
| Section | Key Fields & Defaults | `default_warehouse.yaml` | `high_throughput_warehouse.yaml` | Constraints for Phase 3 |
|---|---|---|---|---|
| `clock` (`config_schema.py:16-29`) | `initial_speed_multiplier` (`1.0`), `scheduler_tick_interval_sim_s` (`5.0`), `max_batch_window_wall_ms` (`50.0`), `checkpoint_interval_sim_s` (`300.0`), `max_retained_auto_checkpoints` (`64`) | `1.0x`, `5.0s`, `50.0ms`, `300.0s`, `64` | `100.0x`, `5.0s`, `50.0ms`, `300.0s`, `64` | `SimulationClock` must use `max_batch_window_wall_ms` as wall-clock batch budget; `SCPEngine` must schedule `SCHEDULER_TICK` every `scheduler_tick_interval_sim_s` and `AUTO_SAVE_CHECKPOINT` every `checkpoint_interval_sim_s`, pruning oldest `AUTO` checkpoints beyond `max_retained_auto_checkpoints`. |
| `storage` (`config_schema.py:32-40`) | `picking_reserve_max_trays`, `high_bay_infinite=True`, `shipping_buffer_infinite=True`, `target_hours_of_supply` (`2.0`) | `500`, `2.0` | `5000`, `2.0` | `StateBootstrapper` creates 3 `StorageArea`s: `HIGH_BAY_RESERVE` (`max_capacity_units=None`), `PICKING_RESERVE` (`max_capacity_units=picking_reserve_max_trays`), `SHIPPING_BUFFER` (`max_capacity_units=None`). `sum(initial_picking_reserve_cases) <= picking_reserve_max_trays` (`140 <= 500`, `805 <= 5000`). |
| `stations` (`config_schema.py:43-59`) | `repacking_robot` (`count`, `time_per_layer_s`), `repacking_worker` (`count`, `time_per_layer_s`), `picking_robot` (`count >= 1`, `time_per_case_s`), `global_robot_compatibility_rate` (`0.85`) | 2 robot @ `25s`, 1 worker @ `45s`, 2 picking @ `8s`, rate `0.80` | 8 robot @ `15s`, 3 worker @ `35s`, 10 picking @ `5s`, rate `0.92` | `RepackingStation.processing_time_per_unit_s` holds `time_per_layer_s` for `StationType.REPACKING` and `time_per_case_s` for `StationType.PICKING` (Doc 01:75). If `repacking_worker.count == 0`, `global_robot_compatibility_rate == 1.0` and no PKV has `robot_depalletizable == False` (`config_schema.py:225-236`). |
| `transport` (`config_schema.py:62-67`) | `high_bay_to_repacking_s`, `repacking_to_high_bay_s`, `repacking_to_picking_reserve_s`, `picking_reserve_to_picking_s`, `picking_to_shipping_buffer_s` | `60`, `60`, `30`, `20`, `45` | `35`, `35`, `15`, `10`, `25` | Used for all `TPO.transit_duration_s` and `RPO` schedule bounds (`latest_finish_time`, `estimated_duration`). |
| `loading_aids` & `cubatures` (`config_schema.py:70-84`) | `PALLET-EURO` (`0.045 m3`), `TRAY-STD` (`0.008 m3`); `CUB-EURO-PALLET-STD` (`1.75 m3` load, `1000 kg`), `CUB-TRAY-STD` (`0.07 m3` load, `35 kg`) | Both present | Both present | Validated `max_load_volume_m3 + own_volume_m3 <= max_total_volume_m3 + 1e-6` (`config_schema.py:167`). Each case fits at least one tray cubature; each full pallet fits at least one pallet cubature (`config_schema.py:202-218`). |
| `items` (`config_schema.py:87-111`) | `item_number`, `weight_kg_per_case`, `abc_class`, `initial_high_bay_pallets >= 1`, `initial_picking_reserve_cases >= 0`, `default_pkv_code`, `packaging_versions` | 8 SKUs (`SKU-3001` has `robot_depalletizable: null`; `SKU-3002` has `false`) | 18 SKUs (`SKU-HT-301` has `robot_depalletizable: null`; `SKU-HT-302` has `false`) | `StateBootstrapper` must sort items canonically (e.g., `item_number ASC`, `version_code ASC`) when seeding so `uuid5` IDs and `PCG64` draws for `robot_depalletizable is None` are 100% deterministic. |
| `pio_generator` (`config_schema.py:114-126`) | `order_arrival_interval_s`, `planned_start_lead_time_s`, `staging_slack_time_s`, `avg_items_needed_per_order`, `avg_cases_per_item`, `simultaneous_items_picked`, `target_outbound_cubature`, `custom_options` | interval `180s`, lead `600s`, slack `1800s`, `4.0` items x `3.0` cases | interval `30s`, lead `600s`, slack `1800s`, `8.0` items x `5.0` cases | Drives `PIO_WAVE_ARRIVAL` cadence and configured demand rate in `Hours of Supply`. |

### 3.2 Constraints from `Documentation/04_Simulation_Clock_and_Engine.md` & `.gsd/DECISIONS.md`
- **StateBootstrapper (`warehouse_sim/src/simulation/bootstrap.py`, Phase 3 Decision):**
  - Seeds `StorageArea`s, `RepackingStation`s, `LoadingAid`s, `LoadingUnitCubature`s, `Item`s (with `default_pkv_id` linked), `PackagingVersion`s, initial `HIGH_BAY_RESERVE` full pallets (`initial_high_bay_pallets` per SKU), initial `PICKING_RESERVE` single-case `TRAY` LUs (`initial_picking_reserve_cases` per SKU), initial scheduled `SimEvent`s (`SCHEDULER_TICK`, `AUTO_SAVE_CHECKPOINT`, and `PIO_WAVE_ARRIVAL` if enabled) persisted to `SimulationEventRecord`, and records the `t = 0.0` `CheckpointType.GENESIS` checkpoint.
  - Pallet `is_robot_compatible` rule (`.gsd/DECISIONS.md:53`): `False` -> `False`; `True` -> `True`; `None` -> `rng.random() < config.stations.global_robot_compatibility_rate`.
  - Must update `StorageArea.current_units_count` for `HIGH_BAY_RESERVE` and `PICKING_RESERVE` to match seeded LUs, and export `state.rng_state_json` before creating `GENESIS` checkpoint.
- **`SimulationClock` (`warehouse_sim/src/simulation/clock.py`):**
  - Defines `EventType(str, Enum)` (`PIO_WAVE_ARRIVAL`, `TPO_ARRIVAL`, `RPO_LAYER_COMPLETE`, `RPO_COMPLETE`, `PIO_CASE_PICKED`, `PIO_COMPLETE`, `SCHEDULER_TICK`, `AUTO_SAVE_CHECKPOINT`) and `@dataclass(order=True) SimEvent` ordered by `(sim_time, priority, sequence_id)` (`04_Simulation_Clock_and_Engine.md:56-74`).
  - Every `SimEvent.sim_time` must be quantized with `round(sim_time, 6)` (`.gsd/DECISIONS.md:58`).
  - Dual execution regime (`04_Simulation_Clock_and_Engine.md:21-23`): `<= 100x` sleeps small wall increments (`10–25ms`) and advances `sim_time` via `delta_wall * speed_multiplier`; `> 100x` up to `10,000x` runs Batched Event-Stride Mode over `config.clock.max_batch_window_wall_ms`, processing heap events without per-event sleeps and committing once per batch window.
- **`SCPScheduler` (`warehouse_sim/src/simulation/scheduler.py`):**
  - **Canonical tie-breakers (`04_Simulation_Clock_and_Engine.md:129-132`):**
    - `PIO`s: `(planned_start_time, latest_finish_time, pio_number)`
    - `RepackingStation`s: `(available_at_sim_time, station_code)`
    - Source pallets in `HIGH_BAY_RESERVE`: `(case_quantity, lu_barcode)` (consume partial pallets first)
    - Trays in `PICKING_RESERVE`: `(lu_barcode,)` (FIFO)
  - **Robot Station Preference (`select_repacking_station`, `04_Simulation_Clock_and_Engine.md:133-141`, `.gsd/DECISIONS.md:54`):**
    - Strict `<= 1` active order per station (`is_busy == False` and no inbound assigned `RPO`/`PIO`).
    - Compatibility: `lu.is_robot_compatible and pkv.robot_depalletizable`.
    - If compatible and `ROBOT` stations exist: pick idle `ROBOT` by `(available_at_sim_time, station_code)`. If all `ROBOT` stations are busy while a `WORKER` is idle, return `None` (hold `RPO` in `PLANNED`) as long as earliest busy `ROBOT` projected finish `<= rpo.latest_finish_time`; fall back to idle `WORKER` only if waiting would violate `rpo.latest_finish_time`.
    - If incompatible: restrict strictly to `OperatorType.WORKER`.
  - **Picking Reserve Capacity Gate & EDD Deadlock Prevention (`04_Simulation_Clock_and_Engine.md:142-148, 166-167`, `.gsd/DECISIONS.md:55`):**
    - $C_{\text{free}} = C_{\text{max}} - (U_{\text{current}} + U_{\text{inbound}})$.
    - Layer quantization: $L_{\text{req}} = \lceil D_{\text{item}} / M \rceil$, capped to available layers on chosen pallet and $\lfloor C_{\text{free}} / M \rfloor$. If $C_{\text{free}} < M$, cannot release `RPO`.
    - Reserve head-of-line `PIO`'s remaining unallocated deficit $D_{\text{head}}$ from $C_{\text{free}}$ so subsequent `PIO`s cannot fill the final tray slots and deadlock the earliest-due `PIO`.
  - **`HIGH_BAY_STOCKOUT` (`04_Simulation_Clock_and_Engine.md:171`, `.gsd/DECISIONS.md` ADR-05):** Transition affected `PIO` to `OrderStatus.BLOCKED`; no auto-replenishment in v1.0.
  - **`RPO` schedule bounds (`04_Simulation_Clock_and_Engine.md:158-162`):**
    - `rpo.latest_finish_time = pio.planned_start_time - transport.repacking_to_picking_reserve_s`
    - `rpo.estimated_duration = transport.high_bay_to_repacking_s + (L_req * station.processing_time_per_unit_s)`
    - `rpo.planned_start_time = max(sim_time, rpo.latest_finish_time - rpo.estimated_duration)`
    - `rpo.planned_finish_time = rpo.planned_start_time + rpo.estimated_duration`
  - **Hours of Supply (`04_Simulation_Clock_and_Engine.md:149-156`):**
    - `0.0` if $U_{\text{current}} == 0$; otherwise $U_{\text{current}} / \max(R_{\text{pending}}, R_{\text{configured/empirical}})$.
- **`SCPEngine` (`warehouse_sim/src/simulation/engine.py`):**
  - Implements `run_slice(target_sim_time)`, `handle_event(event, uow)`, `create_checkpoint(...)`, `revert_to_checkpoint(...)`, `rewind_to_time(...)`, `restart_from_genesis()`.
  - Rewind shortcuts (`04_Simulation_Clock_and_Engine.md:168-169`): `target_sim_time == current_sim_time` -> no-op returning current `SimulationState`; `target_sim_time == 0.0` -> delegates to `restart_from_genesis()`.

---

## 4. Gaps & Mismatches Between `04_Simulation_Clock_and_Engine.md` and Phase 1/2 Code

| Area | Doc 04 Specification | Actual Phase 1/2 Implementation | Impact & Required Phase 3 Handling |
|---|---|---|---|
| **Station class name** | Uses `Station` (`04_Simulation_Clock_and_Engine.md:97-98`) | Table class is `RepackingStation` (`models.py:227-238`); `Station = RepackingStation` alias exists (`models.py:417`) | Safe to import `RepackingStation` or `Station`; `StationRepository` returns `RepackingStation` for both `StationType.REPACKING` and `StationType.PICKING`. |
| **`PKV.robot_depalletizable` nullability** | Treated as boolean; Phase 3 decision allows `None` in YAML (`default_warehouse.yaml:182`, `ht.yaml:284`, `config_schema.py:94`) | `PackagingVersion.robot_depalletizable: bool = Field(default=True)` is non-optional (`models.py:176`) | `StateBootstrapper` MUST coerce `pkv.robot_depalletizable is None` to `True` on `PackagingVersion` while sampling `LoadingUnit.is_robot_compatible` via `PCG64`. Setting `pkv.robot_depalletizable=False` would override `lu.is_robot_compatible` in `lu.is_robot_compatible and pkv.robot_depalletizable`. |
| **`StorageArea.reserved_inbound_count`** | Doc 04:145 computes $U_{\text{inbound}}$ from `RPO`s and `TPO`s without mentioning the column | Column exists (`models.py:224`), is cloned (`database.py:274`), and is hashed in `compute_state_digest()` (`database.py:741`) | Phase 3 `SCPScheduler`/`SCPEngine` MUST maintain `StorageArea.reserved_inbound_count` in sync whenever `RPO`s/inbound `TPO`s reserve or deliver trays to `PICKING_RESERVE`, ensuring digest accuracy and Phase 4 telemetry (`inbound_reserved_trays`). |
| **`LoadingUnit` & `LoadingUnitItem` constraints** | Doc 04:32/154 describes decrementing `case_quantity` on partial pallets and decommissioning empty pallets | `LoadingUnit` has no `status` column (`models.py:241-255`); `LoadingUnitItem.case_quantity` has `ge=1` (`models.py:319`) | When `remaining_cases == 0` on a depalletized pallet or picked tray, `SCPEngine` MUST delete the `LoadingUnitItem` and `LoadingUnit` (via `uow.session.delete()`) rather than setting `case_quantity = 0`. Note `LoadingUnit` location uses mutually exclusive `(current_area_type, current_station_id, in_transit_tpo_id)`. |
| **`SimulationEventRecord` mixed usage** | Doc 04:172 assumes `SimulationEventRecord` stores pending heap `SimEvent`s | `PickingOrderGenerator.generate_and_persist` writes `event_type="PIO_BATCH_GENERATED"` (`pio_generator.py:602`), and snapshot cloning writes `"_CHECKPOINT_ID_MAP"` (`database.py:478`). `get_events()` returns all rows (`database.py:178-188`); `compute_state_digest()` hashes all except `"_CHECKPOINT_ID_MAP"` (`database.py:702-710`) | `SCPEngine` MUST filter `get_events()` to load only `EventType` members onto the min-heap, and when syncing the heap to DB before commits/checkpoints, delete/replace only rows with `event_type in EventType` so `"PIO_BATCH_GENERATED"` audit records remain intact for `compute_state_digest()`. Also `SimEvent.entity_id` should reference one of the 9 entities in `entity_natural_map` (`database.py:722-732`), not `StorageArea`/`LoadingUnitItem`/`PickingOrderLine`. |
| **`StateRepository` checkpoint & reset return types/behavior** | Doc 01:125 types `find_nearest_checkpoint_before` as non-optional; Doc 04:169 / Doc 05:211 expect `reset_to_genesis()` to return to `t = 0.0` (`INITIALIZED` or `PAUSED`) | `find_nearest_checkpoint_before` returns `Optional[SimulationCheckpoint]` (`database.py:650-667`); `restore_checkpoint_into_active` & `reset_to_genesis` always set `status = SimulationRunStatus.PAUSED` (`database.py:624, 677`); `create_checkpoint` does not prune rolling `AUTO` checkpoints | `SCPEngine.rewind_to_time()` must raise if `find_nearest_checkpoint_before` returns `None`. `SCPEngine` must enforce `config.clock.max_retained_auto_checkpoints` by pruning oldest `AUTO` checkpoints (and their `snapshot_state` rows, never `GENESIS` or `MANUAL`). |
| **`InvalidRewindTargetError` missing** | Referenced in Doc 04:173 and Doc 05:221 | Not defined in `models.py` (`models.py:16-34`) | Phase 3 must define `InvalidRewindTargetError(DomainError)` (ideally in `models.py` or `simulation/engine.py` and exported cleanly for Phase 4 `SimulationManager`). |
| **Speed bounds & batch wall-clock window** | Doc 04:85 states `1.0x`–`10,000.0x` and prose uses `W_wall = 25 ms` (`04:23`) | `ClockConfig.initial_speed_multiplier` and `SimulationState.speed_multiplier` allow `[0.1, 10000.0]` (`config_schema.py:17`, `models.py:105`); `max_batch_window_wall_ms` defaults to `50.0` (`config_schema.py:19`, YAMLs: `50.0`) | `SimulationClock` should accept `[0.1, 10000.0]` (matching `config_schema.py`/`models.py`) or enforce explicit validation consistent with Phase 4, and read `config.clock.max_batch_window_wall_ms` rather than hardcoding `25 ms`. |
| **High Bay Stockout handling** | Doc 04:171 mentions optional auto-replenishment via `custom_options` | `.gsd/DECISIONS.md` ADR-05 & `.gsd/SPEC.md:16` defer auto-replenishment to v2.0 | `SCPScheduler` transitions affected `PIO` to `OrderStatus.BLOCKED` on `HIGH_BAY_STOCKOUT` without creating new High Bay pallets. |
