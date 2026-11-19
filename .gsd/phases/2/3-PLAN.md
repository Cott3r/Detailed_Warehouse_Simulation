---
phase: 2
plan: 3
wave: 2
depends_on:
  - "1"
files_modified:
  - warehouse_sim/backend/schemas.py
  - warehouse_sim/backend/runtime.py
  - warehouse_sim/backend/routes.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "Pydantic wire schemas (ExactOrderLineSchema, ExactOrderSpecSchema, AvailableCatalogItemSchema, TargetCubatureSummarySchema, PIOConfigResponse, UpdatePIOConfigRequest, and backward-compatible GenerateOrdersRequest) validate and serialize all Phase 2 fields."
    - "ProfileRunner exposes get_pio_config(), update_pio_config(), and extended trigger_pio_batch(), and broadcasts refreshed WarehouseSnapshotPayload to connected LIVE WebSocket clients on both update_pio_config() and trigger_pio_batch() so paused UIs update immediately."
    - "FastAPI endpoints GET /api/simulation/{profile_id}/orders/config, PUT /api/simulation/{profile_id}/orders/config, and extended POST /api/simulation/{profile_id}/orders/generate return HTTP 200 on valid calls, HTTP 404 on unknown profile/state, and HTTP 422 on DomainError subclasses (UnknownPIOStrategyError, IncompatibleCubatureError, CubatureOverflowError), ConfigValidationError, and ValueError."
  artifacts:
    - "warehouse_sim/backend/schemas.py defines and exports ExactOrderLineSchema, ExactOrderSpecSchema, AvailableCatalogItemSchema, TargetCubatureSummarySchema, PIOConfigResponse, UpdatePIOConfigRequest, and extended GenerateOrdersRequest"
    - "warehouse_sim/backend/runtime.py implements ProfileRunner.get_pio_config(), update_pio_config(), and WS-broadcasting trigger_pio_batch()"
    - "warehouse_sim/backend/routes.py registers GET/PUT /simulation/{profile_id}/orders/config and updates POST /simulation/{profile_id}/orders/generate"
  key_links:
    - "PIOConfigResponse.from_dto() maps SimulationManager.get_pio_config()/update_pio_config() PIOConfigSnapshot cleanly into flat REST JSON"
    - "ProfileRunner.update_pio_config() and trigger_pio_batch() call await self.broadcast_snapshot(snapshot) under self.lock"
    - "routes.py catches StateNotFoundError/ProfileNotFoundError -> 404 BEFORE catching DomainError/ConfigValidationError/ValueError -> 422"
---

# Plan 2.3: FastAPI Schemas, `ProfileRunner` WS Broadcasts & REST Endpoints

## Objective
Wire Phase 2's `SimulationManager` PIO configuration and exact/statistical order generation capabilities into the FastAPI backend (`schemas.py`, `runtime.py`, `routes.py`), ensuring immediate WebSocket updates for paused clients and clean 404/422 HTTP error mapping.

Purpose: Provide the typed, OpenAPI-documented REST & WebSocket backend contract required by Phase 3's React UI and external API clients.
Output: Updated `warehouse_sim/backend/schemas.py`, `warehouse_sim/backend/runtime.py`, and `warehouse_sim/backend/routes.py`.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/phases/2/RESEARCH.md`
- `warehouse_sim/src/services/sim_service.py`
- `warehouse_sim/backend/schemas.py`
- `warehouse_sim/backend/runtime.py`
- `warehouse_sim/backend/routes.py`

## Tasks

<task type="auto">
  <name>Add Pydantic v2 PIO config & exact-order schemas and backward-compatibly extend GenerateOrdersRequest</name>
  <files>
    warehouse_sim/backend/schemas.py
  </files>
  <action>
    Update `warehouse_sim/backend/schemas.py` to define the new request/response schemas and extend `GenerateOrdersRequest` without breaking any existing payload or test.

    Steps:
    1. Import `field_validator`, `model_validator` from `pydantic`, `ExactOrderSpec` from `warehouse_sim.src.config_schema`, and `AvailableCatalogItemDTO`, `PIOConfigSnapshot`, `TargetCubatureSummaryDTO` from `warehouse_sim.src.services.sim_service`.
    2. Define `ExactOrderLineSchema(BaseModel)`:
       - `item_number: str = Field(..., min_length=1)`
       - `cases_needed: int = Field(..., ge=1)`
       - `@field_validator("item_number")`: strip whitespace and raise `ValueError("item_number must not be blank")` if empty.
    3. Define `ExactOrderSpecSchema(BaseModel)`:
       - `lines: list[ExactOrderLineSchema] = Field(..., min_length=1)`
       - `simultaneous_items_picked: Optional[int] = Field(default=None, ge=1)`
       - `planned_start_lead_time_s: Optional[float] = Field(default=None, ge=0.0)`
       - `staging_slack_time_s: Optional[float] = Field(default=None, gt=0.0)`
       - Add helper methods `to_core_spec(self) -> ExactOrderSpec` and `@classmethod def from_core_spec(cls, spec: ExactOrderSpec) -> ExactOrderSpecSchema` preserving all fields untouched (including `simultaneous_items_picked`).
    4. Define `AvailableCatalogItemSchema(BaseModel)` (`item_number`, `name`, `abc_class: Literal["A", "B", "C"]`, `weight_kg_per_case`, `default_pkv_code`, `cases_per_layer`, `layers_per_pallet`, `case_volume_m3`) and `TargetCubatureSummarySchema(BaseModel)` (`name`, `loading_aid_code`, `max_load_volume_m3`, `max_weight_kg`).
    5. Define `PIOConfigResponse(BaseModel)`:
       - `profile_id: str`
       - `state_id: UUID`
       - `sim_time: float`
       - `auto_generate_pios: bool`
       - `auto_mode: Literal["statistical", "exact_repeat", "exact_queue"]`
       - `auto_wave_batch_size: Optional[int] = None`
       - `order_arrival_interval_s: float`
       - `strategy_name: str`
       - `avg_items_needed_per_order: float`
       - `sku_count_distribution: Literal["POISSON", "NORMAL", "FIXED"]`
       - `avg_cases_per_item: float`
       - `cases_per_item_distribution: Literal["POISSON", "NORMAL", "UNIFORM", "FIXED"]`
       - `simultaneous_items_picked: int`
       - `planned_start_lead_time_s: float`
       - `staging_slack_time_s: float`
       - `target_outbound_cubature: str`
       - `random_seed: int`
       - `custom_options: dict[str, Any] = Field(default_factory=dict)`
       - `exact_orders: list[ExactOrderSpecSchema] = Field(default_factory=list)`
       - `exact_wave_queue: list[list[ExactOrderSpecSchema]] = Field(default_factory=list)`
       - `queue_exhausted_behavior: Literal["stop", "fallback_statistical"]`
       - `exact_wave_cursor: int`
       - `remaining_exact_waves: int`
       - `next_wave_sim_time: Optional[float] = None`
       - `target_cubature: TargetCubatureSummarySchema`
       - `available_items: list[AvailableCatalogItemSchema] = Field(default_factory=list)`
       - `snapshot: Optional[WarehouseSnapshotPayload] = None`
       - Add `@classmethod def from_dto(cls, profile_id: str, dto: PIOConfigSnapshot, snapshot: Optional[WarehouseSnapshotPayload] = None) -> PIOConfigResponse`.
    6. Define `UpdatePIOConfigRequest(BaseModel)`:
       - Optional updatable fields: `auto_generate_pios: Optional[bool] = None`, `auto_mode: Optional[Literal["statistical", "exact_repeat", "exact_queue"]] = None`, `auto_wave_batch_size: Optional[int] = Field(default=None, ge=1)`, `order_arrival_interval_s: Optional[float] = Field(default=None, gt=0.0)`, `strategy_name: Optional[str] = None`, `avg_items_needed_per_order: Optional[float] = Field(default=None, gt=0.0)`, `sku_count_distribution: Optional[Literal["POISSON", "NORMAL", "FIXED"]] = None`, `avg_cases_per_item: Optional[float] = Field(default=None, gt=0.0)`, `cases_per_item_distribution: Optional[Literal["POISSON", "NORMAL", "UNIFORM", "FIXED"]] = None`, `simultaneous_items_picked: Optional[int] = Field(default=None, ge=1)`, `planned_start_lead_time_s: Optional[float] = Field(default=None, ge=0.0)`, `staging_slack_time_s: Optional[float] = Field(default=None, gt=0.0)`, `target_outbound_cubature: Optional[str] = None`, `random_seed: Optional[int] = None`, `custom_options: Optional[dict[str, Any]] = None`, `exact_orders: Optional[list[ExactOrderSpecSchema]] = None`, `exact_wave_queue: Optional[list[list[ExactOrderSpecSchema]]] = None`, `queue_exhausted_behavior: Optional[Literal["stop", "fallback_statistical"]] = None`, `reset_exact_wave_cursor: Optional[bool] = None`, `reschedule_pending_wave: bool = True`.
       - Add `@model_validator(mode="after")` rejecting explicitly passed `None` for any field in `model_fields_set` other than `auto_wave_batch_size` and `reset_exact_wave_cursor`, and rejecting empty inner waves inside `exact_wave_queue`.
    7. Extend `GenerateOrdersRequest(BaseModel)` backward-compatibly:
       - Keep `count: Optional[int] = Field(default=5, ge=1)`, `avg_items_needed: Optional[float] = Field(default=None, gt=0.0)`, `simultaneous_items_picked: Optional[int] = Field(default=None, ge=1)`, `avg_cases_per_item: Optional[float] = Field(default=None, gt=0.0)`.
       - Add `mode: Optional[Literal["statistical", "exact"]] = None`, `strategy_name: Optional[str] = None`, `sku_count_distribution: Optional[Literal["POISSON", "NORMAL", "FIXED"]] = None`, `cases_per_item_distribution: Optional[Literal["POISSON", "NORMAL", "UNIFORM", "FIXED"]] = None`, `planned_start_lead_time_s: Optional[float] = Field(default=None, ge=0.0)`, `staging_slack_time_s: Optional[float] = Field(default=None, gt=0.0)`, `exact_orders: Optional[list[ExactOrderSpecSchema]] = None`.
       - Add `@model_validator(mode="after")`: if `mode == "exact"` require non-empty `exact_orders`; if `mode == "statistical"` and `exact_orders is not None` raise `ValueError`; if `exact_orders is not None and len(exact_orders) == 0` raise `ValueError`.
    8. Export all new schemas (and `PIOConfigSnapshot`, `AvailableCatalogItemDTO`, `TargetCubatureSummaryDTO`) in `__all__`.

    AVOID: Dropping `simultaneous_items_picked` from `ExactOrderSpecSchema` or changing default `count=5` on `GenerateOrdersRequest()`, which existing callers and tests rely on.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_backend_schemas.py -v
  </verify>
  <done>
    All new schemas exist in `warehouse_sim/backend/schemas.py`, convert cleanly from/to `PIOConfigSnapshot` and `ExactOrderSpec`, and all existing tests in `test_backend_schemas.py` pass.
  </done>
</task>

<task type="auto">
  <name>Add ProfileRunner PIO config methods and paused-client WebSocket broadcast on order/config updates</name>
  <files>
    warehouse_sim/backend/runtime.py
  </files>
  <action>
    Update `ProfileRunner` in `warehouse_sim/backend/runtime.py` to expose `get_pio_config()`, `update_pio_config(...)`, and extended `trigger_pio_batch(...)`, ensuring immediate WebSocket `broadcast_snapshot()` whenever orders or PIO config are modified while paused.

    Steps:
    1. Import `Sequence` from `typing`, `ExactOrderSpec` from `warehouse_sim.src.config_schema`, and `PIOConfigSnapshot` from `warehouse_sim.src.services.sim_service`.
    2. Add `async def get_pio_config(self) -> PIOConfigSnapshot` on `ProfileRunner`:
       - Under `async with self.lock:`, call `return await asyncio.to_thread(self.manager.get_pio_config)`.
    3. Add `async def update_pio_config(...) -> tuple[PIOConfigSnapshot, WarehouseSnapshotPayload]` on `ProfileRunner`:
       - Accept `(self, updates: dict[str, Any], reset_exact_wave_cursor: Optional[bool] = None, reschedule_pending_wave: bool = True)`.
       - Under `async with self.lock:`:
         - `config_snapshot = await asyncio.to_thread(self.manager.update_pio_config, updates, reset_exact_wave_cursor=reset_exact_wave_cursor, reschedule_pending_wave=reschedule_pending_wave)`
         - `snapshot = await asyncio.to_thread(self.manager.get_snapshot)`
         - Call `await self.broadcast_snapshot(snapshot)` so connected LIVE WebSocket clients receive the updated snapshot immediately even when paused/initialized.
         - Return `(config_snapshot, snapshot)`.
    4. Extend `async def trigger_pio_batch(...) -> tuple[list[str], WarehouseSnapshotPayload]` on `ProfileRunner`:
       - Add optional parameters `mode: Optional[Literal["statistical", "exact"]] = None`, `strategy_name: Optional[str] = None`, `sku_count_distribution: Optional[Literal["POISSON", "NORMAL", "FIXED"]] = None`, `cases_per_item_distribution: Optional[Literal["POISSON", "NORMAL", "UNIFORM", "FIXED"]] = None`, `planned_start_lead_time_s: Optional[float] = None`, `staging_slack_time_s: Optional[float] = None`, `exact_orders: Optional[Sequence[ExactOrderSpec | dict[str, Any]]] = None`.
       - Forward all arguments to `self.manager.trigger_pio_batch(...)` under `async with self.lock:`.
       - After `snapshot = await asyncio.to_thread(self.manager.get_snapshot)`, call `await self.broadcast_snapshot(snapshot)` before returning `(pio_numbers, snapshot)`.

    AVOID: Relying on `_broadcaster_loop()` to push `trigger_pio_batch` or `update_pio_config` updates while paused, because `_broadcaster_loop()` suppresses frames when `(sim_time, run_status, speed_multiplier)` are unchanged.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_api_websocket.py -v
  </verify>
  <done>
    `ProfileRunner` exposes `get_pio_config()`, `update_pio_config()`, and extended `trigger_pio_batch()`, explicitly broadcasts snapshots over WebSocket, and existing WebSocket tests pass.
  </done>
</task>

<task type="auto">
  <name>Add GET/PUT /orders/config endpoints and update POST /orders/generate with 422 domain error mapping</name>
  <files>
    warehouse_sim/backend/routes.py
  </files>
  <action>
    Update `warehouse_sim/backend/routes.py` to add `GET /simulation/{profile_id}/orders/config` and `PUT /simulation/{profile_id}/orders/config`, forward extended `GenerateOrdersRequest` fields in `POST /simulation/{profile_id}/orders/generate`, and map all domain/config validation exceptions to HTTP 422 cleanly.

    Steps:
    1. Import `PIOConfigResponse`, `UpdatePIOConfigRequest` from `warehouse_sim.backend.schemas`, `ConfigValidationError` from `warehouse_sim.src.config_schema`, and `CubatureOverflowError`, `DomainError`, `IncompatibleCubatureError`, `UnknownPIOStrategyError` from `warehouse_sim.src.models`.
    2. Add `GET /simulation/{profile_id}/orders/config` (`response_model=PIOConfigResponse`):
       - Lookup `runner = registry.get_runner(profile_id)`; raise 404 if `None`.
       - `dto = await runner.get_pio_config()`
       - Return `PIOConfigResponse.from_dto(profile_id=runner.profile_name, dto=dto)`.
       - Catch `(StateNotFoundError, ProfileNotFoundError) -> 404`.
    3. Add `PUT /simulation/{profile_id}/orders/config` (`response_model=PIOConfigResponse`):
       - Lookup `runner = registry.get_runner(profile_id)`; raise 404 if `None`.
       - Extract `updates = payload.model_dump(exclude_unset=True)`, `reset_cursor = updates.pop("reset_exact_wave_cursor", None)`, `reschedule_pending = updates.pop("reschedule_pending_wave", True)`.
       - Call `dto, snapshot = await runner.update_pio_config(updates=updates, reset_exact_wave_cursor=reset_cursor, reschedule_pending_wave=reschedule_pending)`.
       - Return `PIOConfigResponse.from_dto(profile_id=runner.profile_name, dto=dto, snapshot=snapshot)`.
       - Catch `(StateNotFoundError, ProfileNotFoundError) -> 404` FIRST, then `(UnknownPIOStrategyError, IncompatibleCubatureError, CubatureOverflowError, ConfigValidationError, ValueError, DomainError) -> 422`.
    4. Update `POST /simulation/{profile_id}/orders/generate` (`response_model=GenerateOrdersResponse`):
       - Convert `exact_orders_specs = [spec.to_core_spec() for spec in payload.exact_orders] if payload.exact_orders is not None else None`.
       - Pass `count=payload.count`, `avg_items_needed=payload.avg_items_needed`, `simultaneous_items_picked=payload.simultaneous_items_picked`, `avg_cases_per_item=payload.avg_cases_per_item`, `mode=payload.mode`, `strategy_name=payload.strategy_name`, `sku_count_distribution=payload.sku_count_distribution`, `cases_per_item_distribution=payload.cases_per_item_distribution`, `planned_start_lead_time_s=payload.planned_start_lead_time_s`, `staging_slack_time_s=payload.staging_slack_time_s`, `exact_orders=exact_orders_specs` to `runner.trigger_pio_batch(...)`.
       - Catch `(StateNotFoundError, ProfileNotFoundError) -> 404` FIRST, then `(UnknownPIOStrategyError, IncompatibleCubatureError, CubatureOverflowError, ConfigValidationError, ValueError, DomainError) -> 422`.

    AVOID: Catching `DomainError` before `StateNotFoundError` / `ProfileNotFoundError`, because `StateNotFoundError` inherits from `DomainError` and must always return HTTP 404 rather than 422.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_api_routes.py -v
  </verify>
  <done>
    `GET`/`PUT /api/simulation/{profile_id}/orders/config` and extended `POST /api/simulation/{profile_id}/orders/generate` are registered in `routes.py`, map 404 vs 422 accurately, and all 19 existing tests in `test_api_routes.py` pass.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] All 6 new schemas (`ExactOrderLineSchema`, `ExactOrderSpecSchema`, `AvailableCatalogItemSchema`, `TargetCubatureSummarySchema`, `PIOConfigResponse`, `UpdatePIOConfigRequest`) and extended `GenerateOrdersRequest` exist in `warehouse_sim/backend/schemas.py`.
- [ ] `ProfileRunner.get_pio_config()`, `update_pio_config()`, and `trigger_pio_batch()` work under `self.lock` and trigger `broadcast_snapshot()` on mutations.
- [ ] `GET /api/simulation/{profile_id}/orders/config`, `PUT /api/simulation/{profile_id}/orders/config`, and extended `POST /api/simulation/{profile_id}/orders/generate` handle valid payloads, 404s, and 422s cleanly.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in `test_backend_schemas.py`, `test_api_routes.py`, or `test_api_websocket.py`
