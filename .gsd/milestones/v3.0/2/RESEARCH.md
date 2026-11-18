# Phase 2 Research: Backend Schemas, Order Timeline API & Lane Telemetry

> **Milestone**: `v3.0` — Phase 2 Discovery (`level: 2`)
> **Scope**: Corridor lane telemetry schemas & snapshot integration; Zone state population, WebSocket serialization (< 64 KB cap), and Overview vs. Zone Detail coverage; Order (`PIO` / `PickingOrderLine` / `RPO` / `TPO`) linkage & lifecycle timestamps + Order Processing Timeline API design; existing backend & recorder `pytest` inventory.

---

## 1. Corridor Lane Telemetry (Phase 1 State vs. Phase 2 Gaps)

### 1.1 What Phase 1 Already Records & Exposes

1. **Configuration & Capacity Derivation** (`warehouse_sim/src/config_schema.py`):
   - `StationsConfig.total_repacking_stations` (`config_schema.py:65-67`) computes `repacking_robot.count + repacking_worker.count` (`n` lanes for Corridor B).
   - `TransportDurationsConfig.corridor_c_paths` (`config_schema.py:76-80`) configures `m` lanes for Corridor C, defaulting in `validate_cross_field_rules` (`config_schema.py:251-253`) to `self.stations.picking_robot.count` if omitted/`None`.
   - `WarehouseConfig.corridor_b_paths` and `WarehouseConfig.corridor_c_paths` (`config_schema.py:257-263`) expose `n` and `m` (`default_warehouse.yaml`: `n=3`, `m=2`; `high_throughput_warehouse.yaml`: `n=11`, `m=10`).

2. **Database Models & State Repository** (`warehouse_sim/src/models.py`, `warehouse_sim/src/database.py`):
   - `TransportOrder.lane_index: Optional[int]` (`models.py:434-439`) stores the 0-indexed parallel lane (`None` when queued with `OrderStatus.WAITING_FOR_TRANSPORT`).
   - `MovementLog.lane_index: Optional[int]` (`models.py:472-477`) persists the 0-indexed lane on `LUStateType.IN_TRANSIT` interval rows.
   - `DatabaseManager.create_db_and_tables` auto-migrates `lane_index` (`database.py:97-98`), `_copy_child_entities` clones it (`database.py:473`), and `compute_state_digest` hashes it (`database.py:932`).

3. **Engine Allocation & Queuing** (`warehouse_sim/src/simulation/engine.py`):
   - `_get_corridor_capacity(corridor_id)` (`engine.py:150-156`) returns `corridor_b_paths` for `CORRIDOR_B`, `corridor_c_paths` for `CORRIDOR_C`, and `1_000_000` (unconstrained) for Corridors A and D.
   - `_dispatch_or_queue_corridor_tpo(...)` (`engine.py:176-284`) assigns `tpo.lane_index = min(free_lanes)` for Corridors B and C and calls `recorder.record_lu_transit_start(..., lane_index=tpo.lane_index)` (`engine.py:205-213`). When all lanes are occupied, it sets `tpo.status = OrderStatus.WAITING_FOR_TRANSPORT` and `tpo.lane_index = None` (`engine.py:231-235`).
   - `_handle_tpo_arrival(...)` (`engine.py:563-644`) releases the lane and promotes queued `WAITING_FOR_TRANSPORT` TPOs in deterministic FIFO order `(release_time, priority, tpo_number)`.

4. **Recorder & Wire Schemas** (`warehouse_sim/src/simulation/recorder.py`, `warehouse_sim/backend/schemas.py`):
   - `InTransitLU` (`recorder.py:76-98`, re-exported at `schemas.py:20`) **already includes** `lane_index: Optional[int] = Field(default=None, description="Corridor lane index (0-indexed)")` (`recorder.py:97`), populated in `reconstruct_snapshot_at` from `ml.lane_index` (`recorder.py:1219`).
   - `MovementRecorder.record_lu_transit_start` (`recorder.py:403-445`) persists `lane_index` on `MovementLog` (`recorder.py:441`).
   - `MovementRecorder.get_corridor_queued_count(uow, state_id, corridor_id, target_sim_time=None)` (`recorder.py:651-686`) **already exists** and computes exact queue depth for both live (`tpo.status == OrderStatus.WAITING_FOR_TRANSPORT`) and historical (`rel_time <= target_sim_time and (st_time is None or st_time > target_sim_time) and tpo.status != OrderStatus.CANCELLED`) queries.

### 1.2 What Needs to Be Added / Updated for Phase 2

1. **`CorridorTelemetry` (`warehouse_sim/src/simulation/recorder.py:100-112`, re-exported in `warehouse_sim/backend/schemas.py:18`)**:
   - Currently lacks `lane_count`, `queued_count`, and `queued_lus`.
   - **Recommended fields**:
     - `lane_count: Optional[int] = Field(default=None, ge=1, description="Number of parallel lanes (n for Corridor B, m for Corridor C, None for unconstrained)")` — populated from profile config in `reconstruct_snapshot_at` (`stations` for Corridor B, `transport.corridor_c_paths` defaulting to `picking_robot.count` for Corridor C, `None` or `1` for A/D depending on frontend contract; `Optional[int] = None` cleanly distinguishes lane-constrained corridors B/C from unconstrained A/D).
     - `queued_count: int = Field(default=0, ge=0, description="Number of LUs queued waiting for a free lane")` — populated via single-pass `TransportOrder` scan (avoiding 5 redundant `get_transport_orders` queries inside the corridor loop in `reconstruct_snapshot_at`).
     - Optional `queued_lus: List[QueuedLU] = Field(default_factory=list)` (or lightweight `QueuedLU` with `tpo_id`, `tpo_number`, `lu_id`, `lu_barcode`, `item_number`, `related_order_number`, `release_time`, `priority`) **with a strict high-speed/size cap** (e.g., `[:20]` or omitted when `high_speed_aggregation_active=True`, while keeping `queued_count` exact) so 30 Hz WebSocket payloads never breach the `< 64 KB` target.
   - Note: Only `recorder.py:1227` instantiates `CorridorTelemetry(...)` in the codebase, and giving defaults keeps backward compatibility for any test/client constructing `CorridorTelemetry` without the new fields.

2. **`InTransitLU` (`warehouse_sim/src/simulation/recorder.py:76-98, 1200-1220`)**:
   - `lane_index` is already present and populated (`recorder.py:97, 1219`).
   - **Gap observed**: `InTransitLU.related_order_number` is currently hardcoded to `None` (`recorder.py:1205`) even though `TransportOrder` carries `related_rpo_id` and `related_pio_id` (`models.py:424-425`) and `ml.order_id` references `tpo.id` (`recorder.py:439`). Resolving `related_order_number` (e.g., `PIO-XXXXXX` or `RPO-XXXXXX`) in `reconstruct_snapshot_at` enriches corridor hover/inspection without changing the schema shape.
   - **High-speed cap note**: `recorder.py:1224-1225` caps `in_transit_list` at `50` when `high_speed_aggregation_active` is `True` (`test_recorder.py:763-813` asserts `50`), while `test_e2e_digital_twin.py:67` asserts `<= 10` during 1s of `10,000x` in `default_warehouse`. `CorridorTelemetry` already uses `active_transit_count = len(c_logs)` (`recorder.py:1168, 1233`) so total active count remains accurate even when `in_transit_lus` is capped.

3. **`WarehouseSnapshotPayload` & `backend/schemas.py`**:
   - `WarehouseSnapshotPayload` (`recorder.py:171-190`) embeds `corridors: Dict[CorridorId, CorridorTelemetry]`, and `backend/schemas.py:17-30, 131-145` re-exports `WarehouseSnapshotPayload`, `CorridorTelemetry`, and `InTransitLU` directly from `recorder.py`. Updating `CorridorTelemetry` in `recorder.py` automatically propagates to `backend/schemas.py` and the FastAPI OpenAPI schema.
   - `warehouse_sim/frontend/src/types/warehouse.ts:82-114` currently lacks `lane_index` on `InTransitLU` and `lane_count` / `queued_count` on `CorridorTelemetry` (to be synced in Phase 3).

---

## 2. Zone States, MovementRecorder Population, WebSocket Cap & Zone Detail Coverage

### 2.1 How Zone States Are Populated in `MovementRecorder` (Live vs. Historical)

Both live and replay snapshots execute `MovementRecorder.reconstruct_snapshot_at(uow, state_id, target_sim_time, mode)` (`recorder.py:692-1256`):
- **Live path**: `SimulationManager._run_loop` (`sim_service.py:957-959`), `create_state` (`484-486`), `save_state` (`507-509`), `resume_state` (`546-548`), `step`, `rewind_to_time`, `restart_state`, and `get_snapshot(mode="LIVE")` (`sim_service.py:882-911`) build and cache `self._cached_snapshot`.
- **Replay path**: `get_snapshot(sim_time=T, mode="REPLAY")` (`sim_service.py:882-911`) calls `reconstruct_snapshot_at(..., target_sim_time=T, mode="REPLAY")` without mutating `self._cached_snapshot`.

Per-zone population in `reconstruct_snapshot_at`:
1. **`HighBayZoneState` (`recorder.py:134-144, 787-864`)**:
   - Queries `MovementLog` rows active at `T` (`enter_sim_time <= T` and `exit_sim_time is None or >= T`, deduplicated per `lu_id` by latest `enter_sim_time`, `recorder.py:738-764`) with `state_type == IN_STORAGE` and `location_or_source == "HIGH_BAY_RESERVE"` (`recorder.py:767-770`).
   - Computes `total_pallets`, `full_pallets_count`, `partial_pallets_count`, `total_cases`, `sku_breakdown: List[SKUBreakdownItem]` (over all catalog `Item`s, `recorder.py:795-832`), and `sample_lus: List[StationaryLUSummary]` sorted by `(is_full_pallet, lu_barcode)` **capped at `[:100]`** (`recorder.py:835`).
2. **`SCPReserveZoneState` (`recorder.py:146-159, 867-941`)**:
   - Filters `MovementLog` rows at `T` for `PICKING_RESERVE` (`recorder.py:771-774`) for `current_trays`, `sku_tray_counts`, and `sample_trays` (**capped at `[:100]`**, `recorder.py:909`).
   - `inbound_reserved_trays`: counts `transit_logs` in `CORRIDOR_B` at `T` (`recorder.py:870`).
   - `hours_of_supply`: reads `state.hours_of_supply` in `LIVE` mode, or latest `TelemetrySample.hours_of_supply` with `sim_time <= T` in `REPLAY` mode (`recorder.py:873-887`).
   - `health_level`: derives `EMERALD`/`AMBER`/`CRIMSON` from `utilization_pct`, `hours_of_supply` vs. `target_hos`, and active PIO demand (`recorder.py:890-903`).
3. **`ShippingBufferZoneState` (`recorder.py:161-169, 944-989`)**:
   - Filters `MovementLog` rows at `T` for `SHIPPING_BUFFER` (`recorder.py:775-778`) for `completed_pallets_count`, `total_cases_shipped`, and `outbound_pallets` (**capped at `[:100]`**, `recorder.py:962`).
   - `on_time_pct`: queries `PickingOrder` rows with `actual_finish_time <= T` (`recorder.py:950-960`).
4. **`repacking_stations` & `picking_stations: List[StationCardState]` (`recorder.py:114-132, 992-1120`)**:
   - Iterates `RepackingStation` rows (`recorder.py:994-1000`), matching `lu_at_station` (`station_logs` at `T`) and `inbound_lu` (`transit_logs` at `T` targeting `st.station_code`).
   - **Important live-vs-historical caveat (`recorder.py:1013-1033, 1041, 1059-1062, 1076-1097`)**: While `lu_at_station` and `inbound_lu` come from historical `MovementLog` rows at `T`, `StationCardState` reads `st.active_order_id`, `st.is_busy`, current `RepackingOrder`/`PickingOrder` statuses (`in_([WAITING_FOR_TRANSPORT, IN_PROGRESS, BLOCKED])`), `rpo.layers_completed`, and `PickingOrderLine.cases_picked` from **current live DB rows** rather than reconstructing order/station progress at historical `T`. (When `T == state.sim_time` in `LIVE` mode, this is exact; in `REPLAY` mode at `T < state.sim_time`, station order/progress reflects current state rather than `T`.)
5. **Hardcoded `StationaryLUSummary` fields (`recorder.py:846-850, 920-924, 973-977`)**:
   - `cubature_name` (`"STANDARD_PALLET"`, `"STANDARD_TRAY"`, `"OUTBOUND_PALLET"`), `current_load_volume_m3` (`0.0`), and `max_load_volume_m3` (`1.5`, `0.05`, `1.5`) are currently hardcoded in `reconstruct_snapshot_at` because `MovementLog` does not store cubature/volume columns.

### 2.2 WebSocket Serialization & `< 64 KB` Frame Cap

- **`backend/websocket.py:21-115`**: On connect (`websocket.py:51`), on `live` (`84`), and on `scrub` (`103`), calls `snapshot.model_dump_json()` and sends via `websocket.send_text(...)`.
- **`backend/runtime.py:122-198`**: `ProfileRunner._broadcaster_loop` runs every `1/30` s (~30 Hz, `runtime.py:149`), reads `self.manager._cached_snapshot`, skips unchanged paused frames (`166-172`), serializes `snapshot.model_dump_json()` (`178`), and broadcasts to all `mode == "LIVE"` `ClientSession`s with a `0.1s` `asyncio.wait_for` backpressure timeout (`183`).
- **`test_e2e_digital_twin.py:33-82`**: Tests 20–35 fps cadence and payload size under high speed (docstring cites `<64 KB frames`, assertion line 59 checks `100 * 1024`).
- **Why Zone Detail full lists must NOT be put into `WarehouseSnapshotPayload`**: Each `StationaryLUSummary` JSON object is ~320–380 bytes. Truncating `sample_lus`, `sample_trays`, and `outbound_pallets` to `[:100]` and `in_transit_lus` to `[:50]` keeps `WarehouseSnapshotPayload` safely under 64 KB at 30 Hz. Expanding those lists inside the WebSocket snapshot for `high_throughput_warehouse.yaml` (`picking_reserve_max_trays: 5000`, hundreds of High Bay pallets) would immediately exceed 64 KB and degrade 30 Hz serialization.

### 2.3 Coverage Gap Analysis: Simplified Overview vs. 5 Zone Detail Routes

| Zone | Simplified Overview (Phase 3) — Sufficient in `WarehouseSnapshotPayload`? | Dedicated Zone Detail Route (Phase 4) — What Exists vs. What Is Missing |
|---|---|---|
| **Zone 1: High Bay Reserve** | **Yes** (`total_pallets`, `full_pallets_count`, `partial_pallets_count`, `total_cases` in `HighBayZoneState`, `recorder.py:134-144`). | Has `sku_breakdown` (all SKUs) + `sample_lus` (capped at `100`). **Missing**: full/paginated pallet list when `total_pallets > 100`, and true cubature/load volume on `StationaryLUSummary` (currently hardcoded `0.0 / 1.5`). |
| **Zone 2: Repacking Stations** | **Yes** (`repacking_stations: List[StationCardState]` has 3–11 items; counts of total/robot/worker/busy/waiting/blocked/idle are directly derivable). | Has per-station `operator_type`, `status`, `active_order_number`, `current_lu_barcode`, `progress_completed/total/pct`, `staging_countdown_s`. **Missing**: `processing_time_per_unit_s`, `available_at_sim_time`, active RPO `item_number`/`source_lu_barcode` without extra `/entities/{id}` calls, and per-station queued/outbound Corridor B tray info. |
| **Zone 3: SCP Reserve** | **Yes** (`current_trays`, `inbound_reserved_trays`, `max_trays`, `utilization_pct`, `hours_of_supply`, `target_hours_of_supply`, `health_level` in `SCPReserveZoneState`, `recorder.py:146-159`). | Has `sku_tray_counts` (`Dict[str, int]`) + `sample_trays` (capped at `100`). **Missing**: full/paginated tray list when `current_trays > 100`, SKU metadata (`item_name`, `abc_class`, allocated vs. unallocated tray count per SKU). |
| **Zone 4: Picking Stations** | **Yes** (`picking_stations: List[StationCardState]` has 2–10 items; counts/statuses are directly derivable; note `config_schema.py:53-56` only has `ROBOT` picking stations). | Has per-station `operator_type`, `status`, `active_order_number` (`PIO-*`), `current_lu_barcode`, `progress_completed/total/pct`, `staging_countdown_s`. **Missing**: `processing_time_per_unit_s`, `available_at_sim_time`, active PIO line-item progress, and Corridor C queued tray count/list targeting each station. |
| **Zone 5: Shipping Buffer** | **Yes** (`completed_pallets_count`, `total_cases_shipped`, `on_time_pct` in `ShippingBufferZoneState`, `recorder.py:161-169`). | Has `outbound_pallets` (capped at `100`). **Missing**: full/paginated outbound pallet list when `> 100`, `on_time_count` / `late_count` breakdown, and per-pallet SKU line summary (mixed pallets currently show `item_number="MIXED"` at `recorder.py:308`). |

*(Note: `GET /api/simulation/{profile_id}/entities/{entity_id}` in `routes.py:246-272` & `runtime.py:261-776` already returns deep details for any individual `LU`, `STATION`, `PIO`, `RPO`, `TPO`, or `ZONE`, preserving `EntityInspector` support. If Phase 4 needs untruncated >100 LU/tray lists or enriched zone summaries, a dedicated paginated `GET /api/simulation/{profile_id}/zones/{zone_id}` REST endpoint can serve them without touching the 30 Hz WebSocket cap.)*

---

## 3. Order Lifecycle, Model Linkage & Continuous Order Timeline API Design

### 3.1 Entity Linkage & Foreign Keys (`models.py`, `scheduler.py`, `engine.py`)

1. **`PickingOrder` (`models.py:373-394`) ↔ `PickingOrderLine` (`models.py:396-416`)**:
   - Direct 1:N FK `PickingOrderLine.pio_id -> PickingOrder.id` (with `order.lines` relationship, `models.py:390-393`).
   - `PickingOrder` also tracks `target_station_id` (assigned Picking Station), `outbound_lu_id` (created in `_handle_pio_complete`, `engine.py:1016`), `total_cases_required`, `total_cases_picked`.
2. **`PickingOrder` ↔ `RepackingOrder` (`models.py:351-370`)**:
   - **No direct FK on `RepackingOrder`** (`models.py:351-370` has no `related_pio_id`).
   - **Linkage is via `TransportOrder` (`models.py:419-439`)**: When `SCPScheduler.schedule_tick` creates an RPO to fulfill a PIO line deficit, it immediately creates an inbound High-Bay-to-Repacking `TransportOrder` with **both** `related_rpo_id=rpo.id` AND `related_pio_id=pio.id` (`scheduler.py:465-466`). `scheduler.py:260-264` itself reconstructs this via `rpo_to_pio_map = {t.related_rpo_id: t.related_pio_id for t in all_tpos if t.related_rpo_id and t.related_pio_id}`.
   - **Edge case**: If a PIO is fully satisfied by pre-existing `PICKING_RESERVE` trays (initial inventory or excess trays from an earlier layer-quantized RPO), it has **zero** linked RPOs.
3. **`PickingOrder` / `RepackingOrder` ↔ `TransportOrder` (`models.py:419-439`)**:
   - **Corridor A Forward** (`HIGH_BAY_RESERVE` → `RS-*`): `related_rpo_id=rpo.id`, `related_pio_id=pio.id` (`scheduler.py:465-468`).
   - **Corridor A Return** (`RS-*` → `HIGH_BAY_RESERVE`): `related_rpo_id=rpo.id`, `related_pio_id=None` (`engine.py:793-795`).
   - **Corridor B** (`RS-*` → `PICKING_RESERVE`): `related_rpo_id=rpo.id`, `related_pio_id=None` (`engine.py:717-719`).
   - **Corridor C** (`PICKING_RESERVE` → `PS-*`): `related_rpo_id=None`, `related_pio_id=pio.id` (`scheduler.py:564-566`, `engine.py:913-915`).
   - **Corridor D** (`PS-*` → `SHIPPING_BUFFER`): `related_rpo_id=None`, `related_pio_id=pio.id` (`engine.py:1028-1030`).

### 3.2 Lifecycle Stage Timestamps Across `Planned → Repacking/Stock Prep → Picking → Shipped/Blocked`

| Lifecycle Stage | Authoritative Source & Timestamp Fields | Observed Gaps / Nuances |
|---|---|---|
| **1. `PLANNED` (Created)** | `PickingOrder` created in `PickingOrderGenerator.generate_and_persist` (`pio_generator.py:554-611`) with `status=OrderStatus.PLANNED` (`pio_generator.py:390`). Has `planned_start_time`, `estimated_duration`, `planned_finish_time`, `latest_finish_time` (`pio_generator.py:374-397`). Exact creation `sim_time` is logged in `SimulationEventRecord` (`event_type="PIO_BATCH_GENERATED"`, `payload_json={"orders_generated": ..., "order_numbers": [...]}`) (`pio_generator.py:596-608`). | `PickingOrder` has **no** `created_sim_time` column (`models.py:373-389`). Can be resolved by mapping `pio_number` from `PIO_BATCH_GENERATED` `SimulationEventRecord` rows (preserved on `_sync_heap_to_db`, `engine.py:122`), falling back to `max(0.0, pio.planned_start_time - config.pio_generator.planned_start_lead_time_s)`. |
| **2. `REPACKING / STOCK PREP`** | **RPO prep**: Linked `RepackingOrder`s (via `rpo_to_pio_map`) have `planned_start_time`, `actual_start_time` (set on pallet arrival at RS in `engine.py:425`), `actual_finish_time` (set on final layer complete in `engine.py:760`), and `status` (`RELEASED`/`IN_PROGRESS`/`COMPLETED`/`BLOCKED`). Inbound HB→RS TPO has `release_time`/`start_time`/`arrival_time`. Outbound RS→Reserve Corridor B TPOs (`related_rpo_id=rpo.id`) have `release_time`, `start_time`, `arrival_time` (when trays enter `PICKING_RESERVE`, `engine.py:449-475`).<br>**Allocation / Release**: `PickingOrder.status` transitions `PLANNED` → `RELEASED` in `scheduler.py:525-528` once all lines have `cases_allocated_in_reserve >= cases_required`. | `PickingOrder` does not store a `released_at_sim_time` timestamp when transitioning `PLANNED -> RELEASED` (`scheduler.py:527`). If needed, stock-prep completion is observable as `max(corridor_b_tpo.arrival_time)` across linked RPOs (or `None` if satisfied from initial reserve). |
| **3. `PICKING`** | `PickingOrder.status = OrderStatus.IN_PROGRESS`, `target_station_id`, and `actual_start_time` are set in `scheduler.py:539-543` when assigned to an idle Picking Station (`sim_time >= planned_start_time`). `PickingOrder.total_cases_picked` increments on each `PIO_CASE_PICKED` (`engine.py:873`). `PickingOrder.status = OrderStatus.COMPLETED` and `actual_finish_time = event.sim_time` are set in `_handle_pio_complete` (`engine.py:960-962`). Corridor C tray TPOs (`related_pio_id=pio.id`, `target_zone=PS-*`) provide tray transit intervals (`release_time`, `start_time`, `arrival_time`). | Straightforward: `[pio.actual_start_time, pio.actual_finish_time]` directly bounds the active picking interval. |
| **4. `SHIPPED` / `BLOCKED`** | **Shipped**: `_handle_pio_complete` (`engine.py:1020-1045`) creates `outbound_lu_id` and dispatches Corridor D `TransportOrder` (`related_pio_id=pio.id`, `target_zone="SHIPPING_BUFFER"`, `status=IN_PROGRESS`, `start_time=event.sim_time`, `arrival_time=event.sim_time + transit_duration_s`). On `TPO_ARRIVAL` (`engine.py:403-405, 537-560`), that TPO becomes `OrderStatus.COMPLETED` with `arrival_time = event.sim_time`.<br>**Blocked**: `PickingOrder.status = OrderStatus.BLOCKED` is set in `scheduler.py:371-377` on High Bay stockout (`avail_hb_cases < d_item`). | `PickingOrder` has **no** `shipped_at_sim_time` or `blocked_at_sim_time` column (`models.py:373-389`). Shipped timestamp is authoritatively `corridor_d_tpo.arrival_time` when `corridor_d_tpo.status == OrderStatus.COMPLETED` (and in-transit to shipping while `IN_PROGRESS`). Blocked timestamp is not recorded on `PickingOrder` (only status `BLOCKED` is persisted). |

### 3.3 Recommended REST Endpoint & Pydantic Schema Design for Continuous Order Processing Timeline

Keeping the Order Timeline minimal, read-only, and separate from the 30 Hz WebSocket snapshot:

- **Endpoint**:
  `GET /api/simulation/{profile_id}/orders/timeline`
  - Optional query params:
    - `state_id: Optional[UUID] = Query(default=None)` (consistent with `/state` and `/timeline` in `routes.py:189, 224`)
    - `status: Optional[OrderStatus] = Query(default=None)` (optional filter)
    - `limit: int = Query(default=500, ge=1, le=5000)` / `offset: int = Query(default=0, ge=0)` (pagination guard for long runs)
- **Pydantic Schemas** (defined in `warehouse_sim/backend/schemas.py` and exported in `__all__`):
  1. `OrderTimelineStage(BaseModel)`:
     - `stage: Literal["PLANNED", "REPACKING", "PICKING", "SHIPPING", "SHIPPED", "BLOCKED"]`
     - `status: Literal["PENDING", "ACTIVE", "COMPLETED", "BLOCKED"]`
     - `start_sim_time: Optional[float] = None`
     - `end_sim_time: Optional[float] = None`
  2. `OrderTimelineItem(BaseModel)` (essential fields only, per constraint):
     - `pio_id: UUID`
     - `pio_number: str`
     - `status: OrderStatus`
     - `lifecycle_stage: Literal["PLANNED", "REPACKING", "PICKING", "SHIPPING", "SHIPPED", "BLOCKED"]` — derived stage (note: a `COMPLETED` PIO whose Corridor D TPO is still `IN_PROGRESS` is in `"SHIPPING"`, and becomes `"SHIPPED"` once its Corridor D TPO is `COMPLETED`)
     - `total_cases_required: int`
     - `total_cases_picked: int`
     - `sku_count: int`
     - `target_station_code: Optional[str] = None`
     - `created_sim_time: float` (from `PIO_BATCH_GENERATED` event record, fallback `max(0.0, planned_start_time - lead_time_s)`)
     - `planned_start_time: float`
     - `planned_finish_time: float`
     - `latest_finish_time: float`
     - `repacking_start_time: Optional[float] = None` (earliest `release_time` of Corridor A fwd TPO or `actual_start_time` of linked RPOs)
     - `repacking_end_time: Optional[float] = None` (latest `arrival_time` of Corridor B TPOs or `actual_finish_time` of linked RPOs, when all linked RPOs/Corridor B TPOs completed)
     - `picking_start_time: Optional[float] = None` (`pio.actual_start_time`)
     - `picking_end_time: Optional[float] = None` (`pio.actual_finish_time`)
     - `shipped_sim_time: Optional[float] = None` (`corridor_d_tpo.arrival_time` when `corridor_d_tpo.status == OrderStatus.COMPLETED`)
     - `is_on_time: Optional[bool] = None` (`shipped_sim_time <= latest_finish_time` or `actual_finish_time <= latest_finish_time` when finished; `sim_time <= latest_finish_time` or `None` if active)
     - `linked_rpo_count: int = 0`
     - `stages: List[OrderTimelineStage]`
  3. `OrderTimelineResponse(BaseModel)`:
     - `profile_id: str`
     - `state_id: UUID`
     - `current_sim_time: float`
     - `total_orders: int`
     - `counts_by_stage: Dict[str, int]`
     - `orders: List[OrderTimelineItem]` (sorted deterministically by `(planned_start_time, pio_number)`)

- **Efficiency Note**: Build this in a single `uow` pass using batch queries (`get_picking_orders`, `PickingOrderLine` grouped by `pio_id`, `get_transport_orders`, `get_repacking_orders`, `get_stations`, and `PIO_BATCH_GENERATED` `SimulationEventRecord`s) — zero N+1 per-order queries.

---

## 4. Existing `pytest` Coverage Inventory (Backend, Recorder & Lanes)

| Test File | Scope & Key Verified Behaviors |
|---|---|
| `warehouse_sim/tests/test_backend_schemas.py` | Unit tests for Pydantic schemas & re-exports in `backend/schemas.py`: `LoadProfileRequest`, `SimulationControlRequest`, `GenerateOrdersRequest/Response`, `SavedStateItem`, `ProfileWithStatesDTO`, `WSClientCommand`, `EntityInspectorDetail`, and `WarehouseSnapshotPayload` re-exports (`test_backend_schemas.py:1-296`). |
| `warehouse_sim/tests/test_api_routes.py` | FastAPI `TestClient` integration tests for `backend/routes.py`: `GET /api/profiles`, `POST /api/profiles/load` (including path-traversal 400 & 404), `POST /control` (lifecycle, 409 conflict, 422 speed), `POST /orders/generate`, `GET /state` (LIVE & `sim_time` REPLAY), `GET /timeline`, `GET /entities/{entity_id}` (`STATION`, `ZONE`, `LU`, 404) (`test_api_routes.py:34-280`). |
| `warehouse_sim/tests/test_api_websocket.py` | WebSocket integration tests for `backend/websocket.py` & `runtime.py`: close `1008` on unknown profile, initial snapshot validation against `WarehouseSnapshotPayload`, `set_speed`/`step`/`scrub`/`live` commands, invalid command error frames, 20–35 fps cadence at `10,000x` (`test_api_websocket.py:26-175`). |
| `warehouse_sim/tests/test_e2e_digital_twin.py` | Full-stack E2E tests via `create_app`: `10,000x` streaming cadence & frame size/aggregation cap, `POST /orders/generate` overrides + `/timeline`, historical scrubbing & `InTransitLU.progress`, deep entity inspection (`STATION`, `LU`, `PIO`, `ZONE`), and deterministic rewind (`test_e2e_digital_twin.py:33-287`). |
| `warehouse_sim/tests/test_recorder.py` | Unit tests for `MovementRecorder`: storage/transit lifecycle, transit progress interpolation, station visual status & reserve health derivation, `prune_after_rewind`, boundary snapshot reconstruction, `high_speed_aggregation_cap` (50 cap in LIVE vs full in REPLAY), `lane_index` on `InTransitLU`, `get_corridor_queued_count`, and rewind pruning preserving `lane_index` (`test_recorder.py:237-988`). |
| `warehouse_sim/tests/test_sim_service_recorder.py` | `SimulationManager` + `MovementRecorder` integration: `get_snapshot` (LIVE cached vs REPLAY), `get_timeline`, `trigger_pio_batch` runtime overrides, `rewind_to_time` snapshot parity, `StateNotFoundError`, and digest invariance across queries (`test_sim_service_recorder.py:61-249`). |
| `warehouse_sim/tests/test_engine_recorder_integration.py` | `SCPEngine` + `MovementRecorder` integration: `MovementLog` & `TelemetrySample` recording, rewind pruning, genesis restart cleanup, lane recording in `reconstruct_snapshot_at`, and rewind during corridor queuing (`test_engine_recorder_integration.py:47-290`). |
| `warehouse_sim/tests/test_corridor_lanes.py` | Phase 1 parallel corridor lane suite: Corridor B (`n`) & C (`m`) capacity/queuing, 1-LU-per-lane invariant, `corridor_c_paths` override, and snapshot reconstruction with `lane_index` + `get_corridor_queued_count` (`test_corridor_lanes.py:48-670`). |

---

## 5. Explicit Unknowns / Risks for Phase 2 Planning

1. **Historical `StationCardState` Accuracy in `REPLAY` Mode**: As documented in Section 2.1 (`recorder.py:1013-1097`), `reconstruct_snapshot_at` currently reads station `active_order_id`, `is_busy`, and RPO/PIO progress from live DB tables even when `mode="REPLAY"` at `T < state.sim_time`. Whether Phase 2 should leave this as-is or enhance historical station/order reconstruction (e.g., via `MovementLog.order_id`/`order_number`) was not specified and should be confirmed if Phase 4 Zone 2/4 replay views rely on historical station progress.
2. **Untruncated Zone Detail Payloads (>100 LUs)**: `WarehouseSnapshotPayload` caps `sample_lus`, `sample_trays`, and `outbound_pallets` at `100` (`recorder.py:835, 909, 962`) to stay below the 64 KB WebSocket limit. If Phase 4's 5 Zone Detail routes require *every* pallet/tray in `high_throughput_warehouse` (up to 5,000 trays), Phase 2 (or Phase 4) will need a dedicated paginated `GET /api/simulation/{profile_id}/zones/{zone_id}` endpoint rather than expanding the WebSocket snapshot.
3. **`blocked_at_sim_time` & `released_at_sim_time` on `PickingOrder`**: `PickingOrder` (`models.py:373-389`) does not store timestamps for when an order transitioned to `RELEASED` or `BLOCKED`; the Order Timeline API can represent `BLOCKED` status directly (`status == BLOCKED`) without a separate `blocked_at_sim_time` unless schema migration is desired.
