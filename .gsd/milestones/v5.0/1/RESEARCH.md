# Phase 1 Research: Core Modifiable & Exact PIO Generation Engine

**Milestone:** `v5.0` — Modifiable & Exact Picking Order (PIO) Generation (`warehouse_sim`)  
**Scope:** Core schema (`config_schema.py`), PIO generator (`generators/pio_generator.py`), engine/bootstrap (`simulation/engine.py`, `simulation/bootstrap.py`), persistence/rewind (`models.py`, `database.py`), recorder/audit (`simulation/recorder.py`, `SimulationEventRecord`), and existing `warehouse_sim/tests/` coverage.

---

## 1. Config Schema, `PickingOrderGenerator`, `PIOStrategyRegistry`, and YAML Loading

### Current Implementation
- **`PIOGeneratorConfig`** (`warehouse_sim/src/config_schema.py:127-139`):
  - Holds `strategy_name: str = "statistical_multi_sku"`, `random_seed: int = 42`, `avg_items_needed_per_order: float (> 0)`, `sku_count_distribution: Literal["POISSON", "NORMAL", "FIXED"] = "POISSON"`, `avg_cases_per_item: float = 4.0 (> 0)`, `cases_per_item_distribution: Literal["POISSON", "NORMAL", "UNIFORM", "FIXED"] = "POISSON"`, `simultaneous_items_picked: int = 3 (>= 1)`, `order_arrival_interval_s: float = 120.0 (> 0)`, `planned_start_lead_time_s: float = 600.0 (>= 0)`, `staging_slack_time_s: float = 1800.0 (> 0)`, `target_outbound_cubature: str = "CUB-EURO-PALLET-STD"`, and `custom_options: dict[str, Any] = Field(default_factory=dict)`.
- **`WarehouseConfig` & YAML Loading** (`warehouse_sim/src/config_schema.py:142-278`):
  - `load_warehouse_config(yaml_path)` (`warehouse_sim/src/config_schema.py:266-278`) parses YAML via `yaml.safe_load` and runs `WarehouseConfig.model_validate(data)`.
  - `validate_cross_field_rules()` (`warehouse_sim/src/config_schema.py:154-255`) enforces:
    1. Initial picking reserve tray count (`warehouse_sim/src/config_schema.py:157-162`).
    2. Cubature existence, loading-aid references, and `max_load_volume_m3 + own_volume_m3 <= max_total_volume_m3` (`warehouse_sim/src/config_schema.py:165-184`).
    3. `pio_generator.target_outbound_cubature in cubature_map` (`warehouse_sim/src/config_schema.py:187-191`).
    4. SKU `default_pkv_code` membership plus case-fits-tray and pallet-fits-pallet checks (`warehouse_sim/src/config_schema.py:204-231`).
    5. Station fleet viability and `corridor_c_paths` defaulting (`warehouse_sim/src/config_schema.py:234-253`).
  - Existing reference profiles (`warehouse_sim/config/default_warehouse.yaml:203-215`, `warehouse_sim/config/high_throughput_warehouse.yaml:373-385`) specify only the existing `pio_generator` fields with `custom_options: {}`.
- **`PIOStrategyRegistry` & Strategies** (`warehouse_sim/src/generators/pio_generator.py:104-484`):
  - `PIOStrategyRegistry` (`warehouse_sim/src/generators/pio_generator.py:129-167`) registers case-insensitive strategy names via `@PIOStrategyRegistry.register(...)`: `"statistical_multi_sku"` (`StatisticalMultiSKUStrategy`, `pio_generator.py:170`) and `"abc_velocity_weighted"` (`ABCVelocityWeightedStrategy`, `pio_generator.py:404`).
  - `StatisticalMultiSKUStrategy.generate_orders(context, batch_size=None, order_offset=0)` (`pio_generator.py:210-401`):
    - Validates single-case weight/volume against `context.target_cubature` (`_validate_cubature`, `pio_generator.py:179-199`).
    - Canonically sorts `available_items` by `item_number` and PKVs by `version_code` (`pio_generator.py:219-226`).
    - Computes implicit wave size when `batch_size is None` (`pio_generator.py:229-235`): `max(1, int(round(self.config.simultaneous_items_picked / self.config.avg_items_needed_per_order)))`.
    - Samples SKU count and cases per item via `sample_distribution()` (`pio_generator.py:66-101, 259-291`), sorts candidates with `_pack_pattern_key` (densest, heaviest layer, largest case volume, `item_number`, `pio_generator.py:243-252`), partitions across pallets via `custom_options.get("cubature_overflow_mode", "split")` (`"split"` or `"cap"`, `pio_generator.py:237-348`), and computes `planned_start_time`, `estimated_duration`, `planned_finish_time`, `latest_finish_time` (`pio_generator.py:374-383`).
- **`PickingOrderGenerator`** (`warehouse_sim/src/generators/pio_generator.py:486-611`):
  - `build_context(session, state, config)` (`pio_generator.py:509-552`) queries `Item`, `PackagingVersion`, `LoadingUnitCubature`, `LoadingAid` for `state.id` and reads `picking_robot.time_per_case_s` + `picking_reserve_to_picking_s`.
  - `generate_and_persist(uow, state_id, config, batch_size=None)` (`pio_generator.py:554-611`) restores `state.rng_state_json` if non-empty, delegates to `self.strategy.generate_orders(...)`, assigns monotonic `PIO`/`POL` `uuid5` IDs and `PIO-{seq:06d}` numbers (`pio_generator.py:573-590`), persists updated `state.rng_state_json`, and writes a `"PIO_BATCH_GENERATED"` `SimulationEventRecord` (`pio_generator.py:595-608`).

### Clean Backward-Compatible Extension Design
1. **Exact Order Schema (`warehouse_sim/src/config_schema.py`)**:
   - `ExactOrderLineSpec(BaseModel)`: `item_number: str`, `cases_needed: int = Field(..., ge=1)`.
   - `ExactOrderSpec(BaseModel)`: `lines: list[ExactOrderLineSpec] = Field(..., min_length=1)`, `simultaneous_items_picked: Optional[int] = Field(default=None, ge=1)`, `planned_start_lead_time_s: Optional[float] = Field(default=None, ge=0.0)`, `staging_slack_time_s: Optional[float] = Field(default=None, gt=0.0)`.
     - *Note on `simultaneous_items_picked`*: `PickingOrder` (`models.py:373-393`) has no `simultaneous_items_picked` column, and `SCPScheduler` (`scheduler.py:145-585`) does not constrain concurrency per order using it — currently `PIOGeneratorConfig.simultaneous_items_picked` is only used in `StatisticalMultiSKUStrategy` wave sizing (`pio_generator.py:232`). Keeping `simultaneous_items_picked: Optional[int]` on `ExactOrderSpec` (and/or batch overrides) allows metadata capture / wave-level grouping without breaking `PickingOrder` DB columns.
   - `PIOGeneratorConfig` additions (all defaulted for 100% YAML & constructor backward compatibility):
     - `auto_generate_pios: bool = Field(default=True)` — in a `@model_validator(mode="after")` on `PIOGeneratorConfig`, if `"auto_generate_pios"` was not explicitly in `model_fields_set` and `"auto_generate_pios"` exists in `custom_options`, inherit `bool(custom_options["auto_generate_pios"])` so legacy `custom_options={"auto_generate_pios": False}` configs continue working identically.
     - `auto_wave_batch_size: Optional[int] = Field(default=None, ge=1)` — used in `StatisticalMultiSKUStrategy.generate_orders()` when `batch_size is None` (falling back to `round(simultaneous_items_picked / avg_items_needed_per_order)` when `auto_wave_batch_size is None`).
     - `auto_mode: Literal["statistical", "exact_repeat", "exact_queue"] = Field(default="statistical")`.
     - `exact_orders: list[ExactOrderSpec] = Field(default_factory=list)` (repeating template orders for `exact_repeat`, or queued wave/order sequence for `exact_queue` — see Open Choices below on wave grouping vs 1-order-per-wave).
     - `queue_exhausted_behavior: Literal["stop", "fallback_statistical"] = Field(default="stop")`.
   - In `WarehouseConfig.validate_cross_field_rules()` (`config_schema.py:154-255`): validate any configured `pio_generator.exact_orders` `item_number`s exist in `self.items` (raising `ConfigValidationError`), and validate `auto_mode in ("exact_repeat", "exact_queue")` constraints cleanly (or allow empty templates when `auto_generate_pios=False` / runtime-populated).
2. **Exact Order Generation in `PickingOrderGenerator` (`warehouse_sim/src/generators/pio_generator.py`)**:
   - Add a dedicated pure construction path (e.g., `build_orders_from_exact_specs(context, specs, order_offset=0)` or `ExactOrderStrategy` / method on `PickingOrderGenerator` + `generate_exact_and_persist(...)`) that:
     - Validates every `item_number` against `context.available_items` (raising `ValueError` / `ConfigValidationError` on unknown SKU or empty catalog).
     - Resolves each SKU's `default_pkv_id` (falling back to first sorted PKV) and runs `_validate_cubature(context)` (or validates referenced SKUs against `context.target_cubature`).
     - Aggregates duplicate `item_number` lines within a single `ExactOrderSpec` (or preserves combined cases), sorts lines using the same `_pack_pattern_key` heuristic (`pio_generator.py:243-252`), and applies the same `"split"` / `"cap"` cubature partitioning (`pio_generator.py:297-348`) so oversized exact orders split safely across outbound pallets without violating `max_load_volume_m3` / `max_weight_kg`.
     - Computes `planned_start_time = round(current_sim_time + (spec.planned_start_lead_time_s ?? config.planned_start_lead_time_s), 6)`, `estimated_duration`, `planned_finish_time`, and `latest_finish_time = round(planned_finish_time + (spec.staging_slack_time_s ?? config.staging_slack_time_s), 6)`.
     - **Does not advance `self.rng`**, preserving statistical PRNG sequence bit-for-bit across exact insertions.
     - Persists via the shared `PIO`/`POL` `uuid5` + `PIO_BATCH_GENERATED` path (`pio_generator.py:572-611`).

---

## 2. `SCPEngine`, Persistence, Checkpointing, Rewind, and Genesis Reset

### Current State & Gaps for Live Updates
- **`bootstrap.py`** (`warehouse_sim/src/simulation/bootstrap.py:374-433`):
  - Reads `auto_generate_pios = config.pio_generator.custom_options.get("auto_generate_pios", True)` (`bootstrap.py:374`) and inserts initial `PIO_WAVE_ARRIVAL` at `sim_time = 0.0, priority = 10` (`bootstrap.py:375-385`).
  - Computes initial `state.hours_of_supply` from `3600.0 / order_arrival_interval_s * avg_items_needed_per_order * avg_cases_per_item` (`bootstrap.py:412-416`), matching `SCPScheduler.calculate_hours_of_supply()` (`warehouse_sim/src/simulation/scheduler.py:182-186`).
  - Saves `GENESIS` checkpoint at `t = 0.0` (`bootstrap.py:428-431`).
- **`SCPEngine`** (`warehouse_sim/src/simulation/engine.py`):
  - `__init__` (`engine.py:65-96`) holds `self.config` in memory and sets `self.auto_generate_pios` from constructor kwarg or `config.pio_generator.custom_options.get("auto_generate_pios", True)` (`engine.py:84-89`). **Neither `auto_generate_pios` nor live changes to `PIOGeneratorConfig` are stored on `SimulationState` today.**
  - `_handle_pio_wave_arrival` (`engine.py:289-320`): calls `self.generator.generate_and_persist(uow, self.state_id, self.config)` (`engine.py:301`), re-syncs `self.rng` from `state.rng_state_json` (`engine.py:305-306`), and if `self.auto_generate_pios`, schedules the next `PIO_WAVE_ARRIVAL` at `event.sim_time + self.config.pio_generator.order_arrival_interval_s` (`engine.py:308-320`).
  - `_rebuild_in_memory_state(state, uow)` (`engine.py:1122-1160`): rebuilds `self.clock`, `self.rng`, `self.generator = PickingOrderGenerator(self.config.pio_generator, self.rng)` (`engine.py:1127`), and `self.events` from `SimulationEventRecord`s matching `EventType` (`engine.py:1129-1144`).
  - `revert_to_checkpoint` (`engine.py:1211-1225`), `restart_from_genesis` (`engine.py:1227-1233`), and `rewind_to_time` (`engine.py:1235-1279`) all restore DB rows via `StateRepository.restore_checkpoint_into_active` / `reset_to_genesis`, prune `MovementRecorder` rows, call `_rebuild_in_memory_state(state, uow)`, and (for `rewind_to_time`) replay `run_slice(target_sim_time)`.
- **`SimulationState` & `StateRepository`** (`warehouse_sim/src/models.py:124-140`, `warehouse_sim/src/database.py`):
  - `SimulationState` (`models.py:124-140`) stores `sim_time`, `speed_multiplier`, `status`, `hours_of_supply`, `master_seed`, `rng_state_json`, `next_entity_seq`, `next_event_seq`, `state_digest`.
  - `DatabaseManager.create_db_and_tables()` (`database.py:82-99`) already runs idempotent `PRAGMA table_info(...)` + `ALTER TABLE ... ADD COLUMN` migrations for SQLite (`database.py:92-98`).
  - `clone_state_as_checkpoint` (`database.py:504-539`) and `restore_checkpoint_into_active` (`database.py:581-667`) copy scalar fields on `SimulationState` (`database.py:515-529, 635-644`) and child entities (`_copy_child_entities`, `database.py:237-502`).
  - `compute_state_digest(state_id)` (`database.py:702-969`) hashes `canonical_obj` (`database.py:948-968`) including `sim_time`, `rng_state_json`, `next_entity_seq`, `next_event_seq`, and all sorted child entities (explicitly excluding `_CHECKPOINT_ID_MAP` and replay tables `MovementLog`/`TelemetrySample`). No existing test hardcodes a raw SHA-256 digest string (verified across `warehouse_sim/tests/`).

### Deterministic Persistence Design for Live Config & Exact Queue State
To guarantee 100% deterministic `checkpoint`, `revert_to_checkpoint()`, `rewind_to_time()`, `restart_from_genesis()`, and `resume_state()`:
1. **Persist Runtime PIO Config & Queue Cursor on `SimulationState`**:
   - Add two columns to `SimulationState` (`warehouse_sim/src/models.py:124-140`) with `PRAGMA table_info(simulationstate)` `ALTER TABLE` migration in `DatabaseManager.create_db_and_tables()` (`warehouse_sim/src/database.py:92-98`):
     - `pio_config_json: str = Field(default="{}")` — canonical JSON (`model_dump_json` / `json.dumps(..., sort_keys=True)`) of the active `PIOGeneratorConfig` (which includes `auto_generate_pios`, `order_arrival_interval_s`, `auto_wave_batch_size`, `auto_mode`, `exact_orders`, `queue_exhausted_behavior`, and statistical fields).
     - `pio_queue_cursor: int = Field(default=0, ge=0)` — 0-based index into the `exact_queue` sequence.
   - Propagate both fields in:
     - `StateBootstrapper.initialize_state_from_config()` (`bootstrap.py`): initialize `pio_config_json` from `config.pio_generator` (respecting `auto_generate_pios`) and `pio_queue_cursor = 0`.
     - `StateRepository.clone_state_as_checkpoint()` (`database.py:515-529`).
     - `StateRepository.restore_checkpoint_into_active()` (`database.py:635-644`).
     - `StateRepository.compute_state_digest()` (`database.py:948-968`): include `pio_config_json` (canonicalized) and `pio_queue_cursor` in `canonical_obj` so any config or queue cursor divergence is immediately detected by digest checks, while existing tests creating bare `SimulationState(...)` rows (`pio_config_json="{}"`, `pio_queue_cursor=0`) stay deterministic.
2. **Engine Synchronization in `_rebuild_in_memory_state` & Live Update Method**:
   - In `_rebuild_in_memory_state(state, uow)` (`engine.py:1122-1128`): if `state.pio_config_json` is non-empty and `!= "{}"`, parse `PIOGeneratorConfig.model_validate_json(state.pio_config_json)` and update `self.config.pio_generator`, `self.auto_generate_pios` (unless explicitly overridden at `SCPEngine(..., auto_generate_pios=...)` construction before any live DB state exists — note that `SCPEngine(..., auto_generate_pios=False)` in tests like `test_simulation_engine.py:305` must remain honored when `state.pio_config_json == "{}"` or on initial attach), and `self.generator = PickingOrderGenerator(effective_pio_cfg, self.rng)`.
   - Provide an engine method (e.g. `update_pio_config(new_pio_cfg: PIOGeneratorConfig, reschedule_pending_wave: bool = True)`) that inside a `UnitOfWork`:
     1. Persists `state.pio_config_json` (and resets/updates `state.pio_queue_cursor` when queue/mode changes if requested).
     2. Updates `self.config` (`model_copy(update={"pio_generator": new_pio_cfg})`), `self.auto_generate_pios`, and `self.generator`.
     3. Reconciles pending `PIO_WAVE_ARRIVAL` events in `self.events` and syncs to DB (`_sync_heap_to_db(uow)`):
        - If toggled **on -> off**: remove pending `PIO_WAVE_ARRIVAL` events from `self.events` (and `_handle_pio_wave_arrival` should also guard `if not self.auto_generate_pios: return` before generating if an event ever fires).
        - If toggled **off -> on** (and no `PIO_WAVE_ARRIVAL` is in `self.events`): schedule next `PIO_WAVE_ARRIVAL` (e.g. at `round(self.clock.sim_time + new_pio_cfg.order_arrival_interval_s, 6)` or `self.clock.sim_time` — see Open Choices).
        - If `order_arrival_interval_s` changed while `auto_generate_pios` is True and a pending `PIO_WAVE_ARRIVAL` exists: reschedule its `sim_time` (e.g., `min` or `round(self.clock.sim_time + new_interval, 6)` and re-`heapify`), then `_sync_heap_to_db(uow)`.
   - **Important Rewind Caveat**: Just like `trigger_pio_batch()`, a live config update made at `t_1` without a checkpoint at `t_1` cannot be reconstructed by `rewind_to_time(t_2)` if `t_2 > t_1` and the nearest checkpoint is at `t_0 < t_1`. Recording an auto/manual checkpoint or documenting this boundary (while ensuring `checkpoint -> mutate -> rewind to checkpoint` and `mutate -> checkpoint -> advance -> rewind to checkpoint` are 100% exact) aligns with `v1.0–v3.0` checkpoint semantics.
3. **`_handle_pio_wave_arrival` Mode Dispatch (`engine.py:289-320`)**:
   - `statistical`: existing `self.generator.generate_and_persist(uow, self.state_id, self.config)` (with `auto_wave_batch_size` respected when `batch_size=None`).
   - `exact_repeat`: generate from `pio_cfg.exact_orders` (all configured template specs in the wave); if `exact_orders` is empty, emit 0 orders (or validate non-empty on config update).
   - `exact_queue`: consume next item/wave at `state.pio_queue_cursor`, increment `state.pio_queue_cursor += 1`, persist `state`. When `cursor >= len(queue)`:
     - `queue_exhausted_behavior == "stop"`: set `auto_generate_pios = False` in `state.pio_config_json` / `self.auto_generate_pios` and do **not** schedule another `PIO_WAVE_ARRIVAL`.
     - `queue_exhausted_behavior == "fallback_statistical"`: run statistical wave generation (and optionally switch `auto_mode` or keep falling back cleanly on subsequent waves) and schedule next `PIO_WAVE_ARRIVAL`.

---

## 3. Domain Models, `uuid5`, Audit Events, `MovementRecorder`, and Existing Tests

### Models, IDs, Audit Events, and Recorder Interaction
- **`PickingOrder` & `PickingOrderLine`** (`warehouse_sim/src/models.py:373-417`):
  - `PickingOrder` fields: `id`, `state_id`, `pio_number`, `target_station_id`, `outbound_lu_id`, `target_cubature_id`, `status` (`OrderStatus.PLANNED`), `total_cases_required`, `total_cases_picked`, `planned_start_time`, `estimated_duration`, `planned_finish_time`, `latest_finish_time`, `actual_start_time`, `actual_finish_time`.
  - `PickingOrderLine` fields: `id`, `state_id`, `pio_id`, `item_id`, `pkv_id`, `cases_required (>= 1)`, `cases_allocated_in_reserve`, `cases_picked`, `sequence_index (>= 0)` (with 1-based `line_sequence` property at `models.py:410-416`).
  - Downstream `SCPScheduler` (`scheduler.py:291-480`) and `SCPEngine._handle_pio_case_picked` / `_handle_pio_complete` (`engine.py:823-1058`) depend **only** on these standard `PickingOrder` / `PickingOrderLine` columns (and `Item`/`PackagingVersion`/`LoadingUnitCubature` references), so exact-generated PIOs flow seamlessly through repacking, Picking Reserve allocation, Corridor C, picking stations, and Corridor D shipping without any scheduler/material-flow changes.
- **Deterministic `uuid5` IDs** (`warehouse_sim/src/database.py:213-224`, `warehouse_sim/src/generators/pio_generator.py:573-608`):
  - `uow.states.generate_deterministic_id(state, "PIO")` and `("POL")` derive `uuid5(state.id, f"{prefix}:{seq}")` from `state.next_entity_seq` (`database.py:213-218`).
  - Note: `StatisticalMultiSKUStrategy.generate_orders()` temporarily assigns draft `uuid5(context.state_id, f"PIO:{order_counter}")` (`pio_generator.py:353, 359`) for pure unit tests, and `generate_and_persist()` replaces them with `uow.states.generate_deterministic_id(state, "PIO"|"POL")` (`pio_generator.py:574-585`).
- **`SimulationEventRecord` Audit Logging** (`warehouse_sim/src/models.py:155-168`, `pio_generator.py:595-608`):
  - `generate_and_persist` writes `SimulationEventRecord(event_type="PIO_BATCH_GENERATED", priority=10, payload_json=json.dumps({"orders_generated": ..., "order_numbers": [...]}))`.
  - `SCPEngine._sync_heap_to_db` (`engine.py:118-144`) deletes only `r.event_type in {e.value for e in EventType}`, strictly preserving `"PIO_BATCH_GENERATED"` and `"_CHECKPOINT_ID_MAP"`.
  - `SimulationManager.get_order_timeline()` (`warehouse_sim/src/services/sim_service.py:1457-1507`) reads `"PIO_BATCH_GENERATED"` records to populate `created_sim_time` per `pio_number` (falling back to `max(0.0, planned_start_time - 120.0)` if missing). Preserving `"PIO_BATCH_GENERATED"` for exact/auto/manual waves keeps `/orders/timeline` accurate.
- **`MovementRecorder`** (`warehouse_sim/src/simulation/recorder.py`):
  - `MovementRecorder` logs `MovementLog` intervals (`IN_STORAGE`, `IN_TRANSIT`, `AT_STATION`, `DECOMMISSIONED`) for `LoadingUnit`s (`recorder.py:406-555`) and `TelemetrySample` snapshots (`recorder.py:556-643`), and prunes `enter_sim_time > target_sim_time` / `TelemetrySample.sim_time > target_sim_time` on rewind (`recorder.py:649-695`). It does **not** directly read `PIOGeneratorConfig` or `PickingOrder` lines during logging; `SimulationManager.trigger_pio_batch()` (`sim_service.py:862-866`) updates `st.hours_of_supply` and calls `self.recorder.record_telemetry_sample(uow, st, st.sim_time)` after batch persistence.
  - Note on `SCPScheduler.calculate_hours_of_supply()` (`scheduler.py:182-186`): uses `3600.0 / config.pio_generator.order_arrival_interval_s * avg_items_needed_per_order * avg_cases_per_item` for `r_configured` (or `0.0` if `auto_generate_pios` is False? Currently it always computes `r_configured` from `order_arrival_interval_s` and takes `max(r_pending, r_configured)`). Live updates to `order_arrival_interval_s` will naturally flow into `calculate_hours_of_supply` if `self.config` is kept in sync.

### Existing Test Coverage (`warehouse_sim/tests/`)
- **`warehouse_sim/tests/test_config_schema.py`**: `make_valid_config_dict` (`:23`), `test_valid_config_parses_cleanly` (`:116`), cross-field cubature/PKV/station/corridor tests (`:126-260`), reference profile tests (`:204-232`).
- **`warehouse_sim/tests/test_pio_generator.py`**:
  - Registry & distributions: `test_strategy_registry_registration_and_lookup` (`:125`), `test_statistical_distributions_sampling` (`:162`).
  - Determinism & sorting: `test_canonical_sku_sorting_invariance` (`:200`), `test_pack_pattern_line_sequencing` (`:274`), `test_prng_state_export_and_restore_pure_strategy` (`:417`).
  - Cubature & ABC & timing: `test_incompatible_cubature_error_raised` (`:348`), `test_abc_velocity_weighting_distribution` (`:546`), `test_cubature_overflow_capping` (`:624`), `test_cubature_overflow_splitting` (`:699`), `test_schedule_calculations` (`:780`).
  - DB persistence & restore: `test_database_generate_and_persist` (`:839`), `test_cross_run_determinism_and_state_restore` (`:878`).
- **`warehouse_sim/tests/test_simulation_bootstrap.py`**: `test_bootstrap_default_warehouse` (`:29`), `test_bootstrap_determinism_across_runs` (`:147`), `test_bootstrap_high_throughput_warehouse` (`:198`), `test_bootstrap_auto_checkpoints_when_enabled` (`:251`).
- **`warehouse_sim/tests/test_simulation_engine.py`**: `test_event_heap_initialization` (`:45`), `test_event_heap_db_sync_audit_preservation` (`:81`), `test_recurring_events_pio_wave_arrival` (`:145`), `test_recurring_events_scheduler_tick` (`:179`), material flow & corridor lane tests (`:221-905`).
- **`warehouse_sim/tests/test_engine_rewind_determinism.py`**: `test_checkpoint_creation_and_restoration` (`:51`), `test_auto_save_retention_pruning` (`:98`), `test_rewind_bounds_and_shortcuts` (`:143`), `test_cross_speed_determinism_identical_digests` (`:187`), `test_arbitrary_timestamp_rewind_and_digest_preservation` (`:250`), `test_genesis_restart_digest_preservation` (`:294`), corridor queuing rewind tests (`:331-1040`).
- **`warehouse_sim/tests/test_state_repository.py` & `warehouse_sim/tests/test_e2e_determinism.py`**: `StateRepository` clone/restore/digest tests (`test_state_repository.py:45-485`) and E2E `SimulationManager` rewind/cross-speed tests (`test_e2e_determinism.py:31-250+`).
- **`warehouse_sim/tests/test_sim_service.py`, `test_sim_service_recorder.py`, `test_api_routes.py`, `test_e2e_digital_twin.py`**: `trigger_pio_batch` & `POST /orders/generate` tests (relevant to Phase 2).

---

## 4. Open Design Decisions / Unknowns for Planning
1. **`exact_queue` Granularity (Orders vs. Waves)**: Does each entry in `PIOGeneratorConfig.exact_orders` under `auto_mode == "exact_queue"` represent **one wave** (where each wave can contain 1 `ExactOrderSpec` or a list of `ExactOrderSpec`s, e.g. `exact_wave_queue: list[list[ExactOrderSpec]]` vs flat `exact_orders: list[ExactOrderSpec]` yielding 1 order per wave)? Clarifying this in Phase 1 Plan ensures Phase 2 API schemas and Phase 3 UI queue builder align without impedance mismatch.
2. **Toggle `auto_generate_pios` Off -> On Timing**: When `auto_generate_pios` is turned on live and no `PIO_WAVE_ARRIVAL` is in `engine.events`, should the next wave be scheduled at `sim_time + order_arrival_interval_s` or immediately at `sim_time`? (Scheduling at `sim_time + order_arrival_interval_s` avoids unexpected immediate generation when the user only enabled auto-waves, whereas immediate generation is already covered by `POST /orders/generate`.)
3. **Rescheduling on Live `order_arrival_interval_s` Change**: When `order_arrival_interval_s` is modified while a `PIO_WAVE_ARRIVAL` is already pending at `t_pending > current_sim_time`, rescheduling it to `round(current_sim_time + new_interval_s, 6)` makes frequency changes take effect immediately rather than after the old interval elapses.
4. **Live `hours_of_supply` Formula When `auto_generate_pios=False`**: `SCPScheduler.calculate_hours_of_supply` (`scheduler.py:182-186`) currently always includes `r_configured` from `order_arrival_interval_s` even when `auto_generate_pios` is False; planning should decide whether to keep that unchanged for backward compatibility or gate `r_configured` on `auto_generate_pios`.
