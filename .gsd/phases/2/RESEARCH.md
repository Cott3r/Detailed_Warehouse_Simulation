# Phase 2 Research: `SimulationManager` Service & FastAPI Backend API

> **Milestone:** `v5.0` — Modifiable & Exact Picking Order (PIO) Generation (`warehouse_sim`)
> **Phase:** `2` (Level 2 Discovery)
> **Scope:** Wiring Phase 1's modifiable `PIOGeneratorConfig`, `SCPEngine.update_pio_config()`, and `PickingOrderGenerator.generate_exact_orders()` through `SimulationManager`, `ProfileRunner`, Pydantic v2 schemas, and FastAPI REST endpoints.

---

## 1. Current State, Catalog/SKU, Metrics & Order Generation Exposure

### 1.1 `SimulationManager` (`warehouse_sim/src/services/sim_service.py`)
- **State & Lifecycle:**
  - `load_config(yaml_path)` (`sim_service.py:430-455`) validates YAML into `WarehouseConfig`, persists `SimulationProfile`, and sets `self._config`.
  - `create_state(profile_name, state_name, master_seed, state_id)` (`sim_service.py:457-502`) runs `StateBootstrapper.initialize_state_from_config(...)`, instantiates `SCPEngine(active_sid, config, self.db)`, and initializes `self._cached_metrics` + `self._cached_snapshot`.
  - `resume_state(state_id)` (`sim_service.py:528-564`) loads an existing `SimulationState` + `SimulationProfile`, rebuilds `SCPEngine`, and populates `_cached_metrics` and `_cached_snapshot`. (Note: there is no `load_state()` method on `SimulationManager`; the method is `resume_state()`.)
  - `save_state()`, `list_states()`, `list_checkpoints()`, `revert_to_checkpoint()`, `rewind_to_time()`, `restart_state()` (`sim_service.py:504-687`).
- **Metrics & Snapshots:**
  - `get_metrics(state_id=None) -> WarehouseMetricsSnapshot` (`sim_service.py:877-895`) returns O(1) `self._cached_metrics` for the active state, or computes `_build_metrics_snapshot_in_uow(...)` (`sim_service.py:293-424`) for non-active states. `WarehouseMetricsSnapshot` (`sim_service.py:145-163`) contains `state_digest`, `picking_reserve.hours_of_supply`, `rpo_counts`/`pio_counts`/`tpo_counts`, `sla_on_time_pct`, etc.
  - `get_snapshot(state_id=None, sim_time=None, mode="LIVE") -> WarehouseSnapshotPayload` (`sim_service.py:897-926`) returns `self._cached_snapshot` when querying active state LIVE, or delegates to `self.recorder.reconstruct_snapshot_at(...)`.
  - `get_timeline()`, `get_zone_detail()`, `get_order_timeline()` (`sim_service.py:928-1861`).
- **Catalog Items / SKUs:**
  - `SimulationManager` has **no dedicated catalog/SKU getter** today.
  - Full SKU catalog definitions exist on `self._config.items` (`list[ItemCatalogEntry]`, `config_schema.py:127-135, 232`) and are persisted as `Item` + `PackagingVersion` rows per `state_id`.
  - Partial SKU information is currently exposed in two indirect ways:
    1. `WarehouseSnapshotPayload.high_bay_zone.sku_breakdown` (`list[SKUBreakdownItem]`, `recorder.py:43-53, 847-866, 918`) and `ZoneDetailResponse` for `ZONE_1_HIGH_BAY` (`sim_service.py:1113`), which expose `item_id`, `item_number`, `item_name`, `abc_class`, and High Bay pallet/case counts — **not** `weight_kg_per_case`, `default_pkv_code`, `case_volume_m3`, or target outbound cubature limits.
    2. `GET /api/profiles` (`routes.py:59-64`, `runtime.py:897-951`), which returns raw `config_yaml` inside `ProfileWithStatesDTO`.
- **`trigger_pio_batch()` (`sim_service.py:819-875`):**
  - Current signature:
    ```python
    def trigger_pio_batch(
        self,
        count: Optional[int] = None,
        avg_items_needed: Optional[float] = None,
        simultaneous_items_picked: Optional[int] = None,
        avg_cases_per_item: Optional[float] = None,
    ) -> list[PickingOrder]:
    ```
  - Acquires `self._lock`, syncs `st.sim_time = self._engine.clock.sim_time`, applies only the 3 scalar overrides via `self._config.pio_generator.model_copy(update=pio_updates)`, instantiates a temporary `PickingOrderGenerator(effective_pio_cfg)`, and calls `generator.generate_and_persist(uow, self._active_state_id, effective_cfg, batch_size=count)`.
  - Syncs `self._engine.rng` from `st.rng_state_json`, recreates `self._engine.generator`, recalculates `st.hours_of_supply`, records a `TelemetrySample`, and rebuilds `self._cached_metrics` and `self._cached_snapshot`.

### 1.2 `ProfileRunner` (`warehouse_sim/backend/runtime.py`)
- Wraps `SimulationManager` with `self.lock = asyncio.Lock()` (`runtime.py:88`), WebSocket `ClientSession` tracking (`runtime.py:74-108`), and the ~30 Hz `_broadcaster_loop` (`runtime.py:149-202`) + `broadcast_snapshot` (`runtime.py:124-147`).
- `execute_control()` (`runtime.py:204-238`) runs lifecycle actions under `self.lock` via `asyncio.to_thread` and returns `get_snapshot()`.
- `trigger_pio_batch()` (`runtime.py:240-258`) acquires `self.lock`, calls `self.manager.trigger_pio_batch(...)` via `asyncio.to_thread`, collects `[o.pio_number for o in orders]`, fetches `self.manager.get_snapshot()`, and returns `(pio_numbers, snapshot)`. It does **not** currently call `await self.broadcast_snapshot(snapshot)`.

### 1.3 `backend/routes.py` & `backend/schemas.py`
- `POST /api/simulation/{profile_id}/orders/generate` (`routes.py:150-183`):
  - Accepts `GenerateOrdersRequest` (`schemas.py:66-72`): `count` (`ge=1`, default `5`), `avg_items_needed` (`gt=0.0`), `simultaneous_items_picked` (`ge=1`), `avg_cases_per_item` (`gt=0.0`).
  - Returns `GenerateOrdersResponse` (`schemas.py:75-80`): `generated_count`, `pio_numbers`, `snapshot`.
  - Error mapping (`routes.py:179-182`): `StateNotFoundError -> 404`, `ValueError -> 422`.
  - **Gap:** `UnknownPIOStrategyError`, `IncompatibleCubatureError`, and `CubatureOverflowError` inherit from `DomainError` (`models.py:16-38`), **not** `ValueError`, so they would currently raise HTTP 500 if triggered.

---

## 2. Wiring Phase 1 Capabilities into `SimulationManager`, `ProfileRunner` & FastAPI

### 2.1 Phase 1 Core Building Blocks Available
- `PIOGeneratorConfig` (`config_schema.py:162-221`):
  - Existing fields: `strategy_name`, `random_seed`, `avg_items_needed_per_order`, `sku_count_distribution`, `avg_cases_per_item`, `cases_per_item_distribution`, `simultaneous_items_picked`, `order_arrival_interval_s`, `planned_start_lead_time_s`, `staging_slack_time_s`, `target_outbound_cubature`, `custom_options`.
  - Phase 1 fields: `auto_generate_pios` (`bool`), `auto_wave_batch_size` (`Optional[int] >= 1`), `auto_mode` (`"statistical" | "exact_repeat" | "exact_queue"`), `exact_orders` (`list[ExactOrderSpec]`), `exact_wave_queue` (`list[list[ExactOrderSpec]]`), `queue_exhausted_behavior` (`"stop" | "fallback_statistical"`).
  - Helpers: `ExactOrderLineSpec` (`item_number`, `cases_needed >= 1`, non-blank check), `ExactOrderSpec` (`lines` min 1, optional `simultaneous_items_picked`, `planned_start_lead_time_s`, `staging_slack_time_s`), `validate_and_sync_pio_options()`, `effective_auto_generate_pios()`.
- `SCPEngine.update_pio_config()` (`engine.py:1148-1236`):
  - Signature: `(new_pio_config: PIOGeneratorConfig, reset_queue_cursor: Optional[bool] = None, reschedule_pending_wave: bool = True) -> SimulationState`.
  - Validates `PIOGeneratorConfig`, `PIOStrategyRegistry.get(...)`, and `WarehouseConfig.validate_cross_field_rules()` (including SKU existence + single-case cubature fit for `exact_orders` / `exact_wave_queue`).
  - Auto-resets `state.exact_wave_cursor = 0` when `reset_queue_cursor is True` or when `reset_queue_cursor is None` and `exact_wave_queue` changed.
  - Updates `self.config`, `self.auto_generate_pios`, `self.generator`, `state.pio_config_json`, `state.hours_of_supply`, and reconciles a single `PIO_WAVE_ARRIVAL` across heap + DB (`_sync_heap_to_db`).
- `PickingOrderGenerator.generate_exact_orders()` (`pio_generator.py:800-824`):
  - Signature: `(uow, state_id, config, exact_orders: Sequence[ExactOrderSpec]) -> list[PickingOrder]`.
  - Uses `ExactOrderStrategy.generate_from_specs()` (`pio_generator.py:557-633`) with `advance_rng=False`, preserving statistical `PCG64` PRNG stream.
  - Validates SKU existence and single-case cubature fit, aggregates duplicate SKU lines, sorts by pack pattern, and partitions overflow onto pallets when `cubature_overflow_mode == "split"`.
  - **Note on `ExactOrderSpec.simultaneous_items_picked`:** In Phase 1 (`pio_generator.py:610-630`), `ExactOrderStrategy.generate_from_specs()` honors `spec.planned_start_lead_time_s` and `spec.staging_slack_time_s`; `ExactOrderSpec.simultaneous_items_picked` is validated in `config_schema.py:157` and stored on the spec (not applied to `PickingOrder` because `PickingOrder` has no column for it).

### 2.2 Recommended `SimulationManager` & `ProfileRunner` Methods
1. **`SimulationManager.get_pio_config() -> dict / DTO`** (e.g., `PIOConfigStateDTO` in `sim_service.py` or `schemas.py`):
   - Acquire `self._lock`; require active state (`StateNotFoundError` if none).
   - Sync/read from `self._engine.config.pio_generator` (ensuring `self._config` matches `self._engine.config`) and query `SimulationState` (`sim_time`, `exact_wave_cursor`) plus next pending `PIO_WAVE_ARRIVAL` event time from `self._engine.events` (`next_wave_sim_time`).
   - Return:
     - `pio_config: PIOGeneratorConfig` (full validated config with all 15+ fields, with `auto_generate_pios` reflecting `effective_auto_generate_pios()`).
     - Runtime status metadata: `sim_time`, `exact_wave_cursor`, `exact_wave_queue_length`, `remaining_queued_waves` (`max(0, len(queue) - cursor)` when `auto_mode == "exact_queue"`), `next_wave_sim_time` (`Optional[float]`), `target_outbound_cubature`.
2. **`SimulationManager.get_catalog_items() -> list[CatalogSKUInfo]`**:
   - Acquire `self._lock`; require loaded `self._config` (`StateNotFoundError` / `ProfileNotFoundError` if none).
   - Expose each `ItemCatalogEntry` (`config_schema.py:127-135`) with its resolved `default_pkv_code`, `case_volume_m3`, `weight_kg_per_case`, `abc_class`, `layers_per_pallet`, `cases_per_layer`, `robot_depalletizable`/`robot_palletizable`, plus target cubature compatibility metadata (`max_weight_kg`, `max_load_volume_m3` from `self._config.cubatures`).
3. **`SimulationManager.update_pio_config(...) -> ...`**:
   - Signature: `(self, updates: PIOGeneratorConfig | dict[str, Any], reset_queue_cursor: Optional[bool] = None, reschedule_pending_wave: bool = True)`.
   - Acquire `self._lock` (serializes cleanly with `_run_loop()` without forcing a pause, matching `set_speed()` at `sim_service.py:691`).
   - Merge partial updates onto `self._engine.config.pio_generator.model_dump(mode="python")` if partial dict/DTO is passed. **Important:** if `"auto_generate_pios"` is being updated and `"auto_generate_pios"` exists in `custom_options`, update `custom_options["auto_generate_pios"]` as well so `validate_and_sync_pio_options()` (`config_schema.py:186-195`) and `effective_auto_generate_pios()` stay consistent.
   - Validate via `PIOGeneratorConfig.model_validate(...)`, call `self._engine.update_pio_config(validated_pio, reset_queue_cursor=reset_queue_cursor, reschedule_pending_wave=reschedule_pending_wave)`.
   - Sync `self._config = self._engine.config`.
   - Rebuild `self._cached_metrics` and `self._cached_snapshot` inside `uow` (since `hours_of_supply`, `state_digest`, and `snapshot` reflect the updated config), and return updated `PIOConfigStateDTO` (and/or snapshot via `ProfileRunner`).
4. **Extended `SimulationManager.trigger_pio_batch(...) -> list[PickingOrder]`**:
   - **Preserve backward compatibility:** keep existing parameters `(count=None, avg_items_needed=None, simultaneous_items_picked=None, avg_cases_per_item=None)` and return type `list[PickingOrder]`.
   - Add optional keyword-only / trailing parameters:
     - `mode: Optional[Literal["statistical", "exact"]] = None`
     - `exact_orders: Optional[Sequence[ExactOrderSpec]] = None`
     - `strategy_name: Optional[str] = None`
     - `sku_count_distribution: Optional[Literal["POISSON", "NORMAL", "FIXED"]] = None`
     - `cases_per_item_distribution: Optional[Literal["POISSON", "NORMAL", "UNIFORM", "FIXED"]] = None`
     - `planned_start_lead_time_s: Optional[float] = None`
     - `staging_slack_time_s: Optional[float] = None`
   - **Dispatch rules:**
     - If `mode == "exact"` or (`mode is None` and `exact_orders is not None`):
       - Require non-empty `exact_orders` (raise `ValueError` if missing/empty).
       - Validate `ExactOrderSpec` items via `ExactOrderSpec.model_validate` if dicts, then invoke `PickingOrderGenerator(self._config.pio_generator, self._engine.rng).generate_exact_orders(uow, self._active_state_id, self._config, exact_orders)`.
       - Note: `generate_exact_orders()` does **not** advance `self._engine.rng` (`advance_rng=False`, `pio_generator.py:822`).
     - If statistical (`mode == "statistical"` or `exact_orders is None`):
       - Build `pio_updates` for all non-None overrides.
       - **Important edge case:** if `mode == "statistical"` and `strategy_name is None` while `self._config.pio_generator.strategy_name in ("exact", "exact_orders")`, override `pio_updates["strategy_name"] = "statistical_multi_sku"` (otherwise `PickingOrderGenerator` would instantiate `ExactOrderStrategy` instead of a statistical strategy!).
       - Also support explicit `strategy_name` validation via `PIOStrategyRegistry.get(...)` and validate `effective_pio_cfg` via `PIOGeneratorConfig.model_validate(...)` before generating.
       - Call `generator.generate_and_persist(uow, self._active_state_id, effective_cfg, batch_size=count)`.
     - Always sync `self._config = self._engine.config` first, update `self._engine.rng` / `self._engine.generator`, recompute `st.hours_of_supply`, record `TelemetrySample`, and refresh `self._cached_metrics` + `self._cached_snapshot`.

### 2.3 FastAPI Endpoints & Pydantic v2 Schemas (`routes.py` & `schemas.py`)
1. **`GET /api/simulation/{profile_id}/orders/config`** -> `PIOConfigResponse`:
   - Returns full `PIOGeneratorConfig` fields (`auto_generate_pios`, `auto_mode`, `auto_wave_batch_size`, `order_arrival_interval_s`, `strategy_name`, `avg_items_needed_per_order`, `sku_count_distribution`, `avg_cases_per_item`, `cases_per_item_distribution`, `simultaneous_items_picked`, `planned_start_lead_time_s`, `staging_slack_time_s`, `exact_orders`, `exact_wave_queue`, `queue_exhausted_behavior`, `random_seed`, `target_outbound_cubature`, `custom_options`) plus live runtime fields:
     - `profile_id`, `state_id`, `sim_time`, `exact_wave_cursor`, `exact_wave_queue_length`, `remaining_queued_waves`, `next_wave_sim_time`.
     - Optionally embed `catalog_items` / `target_cubature_limits` here OR serve via dedicated `GET /api/simulation/{profile_id}/catalog/items` (or both — dedicated `GET /api/simulation/{profile_id}/items` or `catalog/items` keeps `PUT`/`GET /orders/config` symmetric while giving Phase 3 UI direct typed SKU + cubature metadata without parsing raw YAML).
2. **`PUT /api/simulation/{profile_id}/orders/config`** -> `UpdatePIOConfigResponse` (containing `pio_config` / `PIOConfigResponse` fields + `snapshot: WarehouseSnapshotPayload`):
   - Request schema `UpdatePIOConfigRequest` (partial or full fields from `PIOGeneratorConfig`, all optional so clients can toggle `auto_generate_pios` or change `order_arrival_interval_s` alone without resending the whole object, plus `reset_queue_cursor: Optional[bool] = None`, `reschedule_pending_wave: bool = True`).
   - Validates bounds (`order_arrival_interval_s > 0`, `auto_wave_batch_size >= 1`, `avg_items_needed_per_order > 0`, `avg_cases_per_item > 0`, `simultaneous_items_picked >= 1`, `planned_start_lead_time_s >= 0`, `staging_slack_time_s > 0`, `ExactOrderSpec` lines).
   - Maps `StateNotFoundError -> 404`; `(ValueError, ConfigValidationError, UnknownPIOStrategyError, IncompatibleCubatureError, CubatureOverflowError) -> 422`.
3. **Extended `POST /api/simulation/{profile_id}/orders/generate`**:
   - Extend `GenerateOrdersRequest` (`schemas.py:66-72`) preserving all existing defaults (`count: int = Field(default=5, ge=1)`, `avg_items_needed`, `simultaneous_items_picked`, `avg_cases_per_item`):
     - Add `mode: Optional[Literal["statistical", "exact"]] = None`
     - Add `exact_orders: Optional[list[ExactOrderSpec]] = None`
     - Add `strategy_name: Optional[str] = None`
     - Add `sku_count_distribution: Optional[Literal["POISSON", "NORMAL", "FIXED"]] = None`
     - Add `cases_per_item_distribution: Optional[Literal["POISSON", "NORMAL", "UNIFORM", "FIXED"]] = None`
     - Add `planned_start_lead_time_s: Optional[float] = Field(default=None, ge=0.0)`
     - Add `staging_slack_time_s: Optional[float] = Field(default=None, gt=0.0)`
     - Model validator: if `mode == "exact"`, require non-empty `exact_orders`; if `exact_orders` is provided with `mode == "statistical"`, reject with 422 (`ValueError`). Existing payloads like `{"count": 5, "avg_items_needed": 3.0}` remain 100% valid.
   - Error mapping in `routes.py`: catch `StateNotFoundError -> 404`, and `(ValueError, UnknownPIOStrategyError, IncompatibleCubatureError, CubatureOverflowError) -> 422`.
4. **Catalog / SKU List Exposure**:
   - Currently **no REST endpoint** returns typed SKU catalog items with weights, PKVs, or outbound cubature caps (`GET /profiles` only returns raw `config_yaml`, and `WarehouseSnapshotPayload.high_bay_zone.sku_breakdown` lacks `weight_kg_per_case` / `case_volume_m3` / `target_outbound_cubature`).
   - Exposing `GET /api/simulation/{profile_id}/items` (or `catalog/items`) and/or `catalog_items` on `PIOConfigResponse` gives Phase 3's `OrderGeneratorModal` clean SKU dropdowns and client-side single-case cubature hints.

---

## 3. State Synchronization, Rewind/Restart Parity, WebSockets & Existing Tests

### 3.1 Critical Sync Gaps Identified in `SimulationManager` & `ProfileRunner`
1. **`SimulationManager._config` vs `self._engine.config` Divergence (HIGH PRIORITY):**
   - `SCPEngine` mutates `self.config` (`self._engine.config`) in three places:
     1. `_rebuild_in_memory_state()` (`engine.py:1248-1250`), called during `SCPEngine.__init__`, `revert_to_checkpoint()`, and `restart_from_genesis()` (and `rewind_to_time()` via `revert_to_checkpoint()` + `run_slice()`).
     2. `_handle_pio_wave_arrival()` (`engine.py:322`), which sets `auto_generate_pios=False` on `self.config` and `state.pio_config_json` when `exact_queue` exhausts with `queue_exhausted_behavior == "stop"`.
     3. `update_pio_config()` (`engine.py:1177`).
   - Meanwhile, `SimulationManager` holds its own `self._config` (`sim_service.py:273`) and currently **does not sync `self._config = self._engine.config`** in:
     - `resume_state()` (`sim_service.py:550-560`): sets `self._config = config` from `profile.config_yaml` *before* `SCPEngine(state_id, config, self.db)` loads `state.pio_config_json` into `self._engine.config`.
     - `revert_to_checkpoint()` (`sim_service.py:624-631`), `rewind_to_time()` (`sim_service.py:649-656`), `restart_state()` (`sim_service.py:675-682`): pass potentially stale `self._config` to `_build_metrics_snapshot_in_uow(...)`.
     - `step()` (`sim_service.py:801-812`) and `_run_loop()` (`sim_service.py:1881-1895`): if `exact_queue` exhausts during `run_slice`, `self._config` remains stale (`auto_generate_pios=True`).
     - `trigger_pio_batch()` (`sim_service.py:848-870`): reads `self._config.pio_generator` and resets `self._engine.generator = PickingOrderGenerator(self._config.pio_generator, self._engine.rng)`. If `self._config` is stale after a `rewind_to_time()`, `resume_state()`, or queue exhaustion, `trigger_pio_batch()` would overwrite `self._engine.generator` with stale YAML config!
   - **Required Phase 2 fix:** Always synchronize `self._config = self._engine.config` immediately after `SCPEngine` initialization (`create_state`, `resume_state`), after `revert_to_checkpoint`, `rewind_to_time`, `restart_state`, `run_slice` (`step`, `_run_loop`), and `update_pio_config`.
2. **`rewind_to_time()` / `restart_from_genesis()` / `revert_to_checkpoint()` Parity:**
   - Phase 1 already restores `state.pio_config_json`, `state.exact_wave_cursor`, `engine.config.pio_generator`, `engine.auto_generate_pios`, and `engine.generator` inside `SCPEngine` (`database.py:538-539, 654-655`; `engine.py:1248-1260, 1344-1412`).
   - Once `SimulationManager` syncs `self._config = self._engine.config` after those calls, `_build_metrics_snapshot_in_uow(...)`, `self._cached_metrics`, `self._cached_snapshot`, `get_pio_config()`, and subsequent `trigger_pio_batch()` calls all remain 100% consistent across rewinds, genesis restarts, and state resumes.
   - Note: `rewind_to_time()` fast shortcut when `target_sim_time == current_sim_time` (`engine.py:1382-1387`) returns `state` without rebuilding; `self._engine.config` and `self._config` are already current.
3. **WebSocket Broadcast Suppression While Paused (`backend/runtime.py:170-177`):**
   - `ProfileRunner._broadcaster_loop()` suppresses broadcasts when `is_paused` (`run_status != RUNNING`) and `(snapshot.sim_time, snapshot.run_status, snapshot.speed_multiplier)` match `self.last_broadcast_*`.
   - When `trigger_pio_batch()` or `update_pio_config()` runs while `PAUSED` or `INITIALIZED`, `sim_time`, `run_status`, and `speed_multiplier` do **not** change — so `_broadcaster_loop()` will **not** push the refreshed `WarehouseSnapshotPayload` to connected LIVE WebSocket clients!
   - **Required Phase 2 fix:** Call `await self.broadcast_snapshot(snapshot)` at the end of `ProfileRunner.trigger_pio_batch()` and `ProfileRunner.update_pio_config()` (matching `websocket.py:73`), or track a monotonic config/snapshot version in `_broadcaster_loop`. Calling `await self.broadcast_snapshot(snapshot)` inside `ProfileRunner` is simple, deterministic, and guarantees immediate WS delivery.

### 3.2 Existing Test Coverage (`sim_service` & `backend`)
- `warehouse_sim/tests/test_sim_service.py` (**35 tests**): `TestUrlAndPathNormalization`, `TestHelperFormattingAndDTOs`, `TestSimulationManagerCoreMethods` (incl. `test_trigger_pio_batch` at L346), `TestRewindRevertAndRestart` (L365-404), `TestExceptionHandling` (L411), `TestTelemetryFormulas` (L459), `TestConcurrencyAndBackgroundLoop` (L508-625).
- `warehouse_sim/tests/test_sim_service_recorder.py` (**6 tests**): snapshot live/replay, timeline, `test_trigger_pio_batch_runtime_overrides` (L146), rewind snapshot update, error handling, digest determinism.
- `warehouse_sim/tests/test_backend_schemas.py`: `TestGenerateOrdersRequestResponse` (L152-187), `TestLoadProfileRequest`, `TestSimulationControlRequest`, `TestSavedStateAndProfileDTO`, `TestWSClientCommand`, `TestEntityInspectorDetail`, `TestCorridorTelemetryAndQueuedLU`, `TestZoneDetailSchemas`, `TestOrderTimelineSchemas`.
- `warehouse_sim/tests/test_api_routes.py` (**19 tests**): `test_get_profiles`, `test_load_profile`, `test_control_lifecycle`, `test_control_conflict_error`, `test_control_invalid_speed`, `test_generate_orders` (L162-187), `test_get_state_live_and_replay`, `test_get_timeline`, `test_inspect_entity`, `test_get_zone_detail_*`, `test_get_order_timeline_*`.
- `warehouse_sim/tests/test_api_websocket.py` (**9 tests**): connect/initial snapshot, WS commands (`set_speed`, `step`, `scrub`, `live`), invalid commands, 10000x cadence, corridor lane telemetry.
- `warehouse_sim/tests/test_e2e_digital_twin.py` (**7 tests**): incl. `test_e2e_order_generation_with_runtime_overrides` (L99-134) and `test_e2e_deterministic_rewind` (L253-304).

### 3.3 Explicit Unknowns / Planner Decisions
- **Exact SKU catalog endpoint shape:** Should catalog SKU items (`ItemCatalogEntry` + target outbound cubature limits) be exposed via a dedicated `GET /api/simulation/{profile_id}/items` (or `/catalog/items`) endpoint, embedded inside `GET /api/simulation/{profile_id}/orders/config`, or both? (Dedicated endpoint avoids bloating `PUT /orders/config` responses, while embedding or providing a separate endpoint is easy to consume in Phase 3.)
- **Whether `ExactOrderSpec.simultaneous_items_picked` needs any service/API special handling:** Phase 1 accepts and validates `simultaneous_items_picked: Optional[int]` on `ExactOrderSpec` (`config_schema.py:157`), while `PickingOrder` has no column for it (`pio_generator.py:610-630`); Phase 2 should pass `ExactOrderSpec` through untouched to `config_schema` / `pio_generator` without dropping the field.
