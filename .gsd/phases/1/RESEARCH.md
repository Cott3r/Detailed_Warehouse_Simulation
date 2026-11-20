# Phase 1 Research: Multi-Lane & Multi-Instance Order Timeline

**Mode:** `research` | **Phase:** `1` | **Level:** `2`  
**Scope:** Backend timeline emission (`sim_service.py`, `schemas.py`), domain entities & engine flow (`models.py`, `scheduler.py`, `engine.py`), frontend types/layout/rendering (`warehouse.ts`, `orderTimeline.ts`, `OrderTimelineChart.tsx`, `OrderTimelinePage.tsx`, `EntityInspector.tsx`), and affected `pytest` / `vitest` suites.

---

## 1. Current `get_order_timeline` Construction & Simulation Entity Storage

### 1.1 How `SimulationManager.get_order_timeline` Currently Builds Stages
`SimulationManager.get_order_timeline` (`warehouse_sim/src/services/sim_service.py:1827-2273`) acquires `self._lock` and queries a single `UnitOfWork` batch (`sim_service.py:1846-1876`):
- `pios = uow.orders.get_picking_orders(target_state_id)` (`sim_service.py:1856`)
- `lines` (`PickingOrderLine`), `tpos` (`uow.orders.get_transport_orders`), `rpos` (`uow.orders.get_repacking_orders`), `stations` (`RepackingStation`), and `SimulationEventRecord` rows with `event_type == "PIO_BATCH_GENERATED"` (`sim_service.py:1857-1876`).

For each `PickingOrder` (`pio`), it resolves linked entities and collapses stages into at most one `OrderTimelineStage` per stage type (`sim_service.py:1915-2221`):

1. **Creation & `PLANNED`** (`sim_service.py:1917-1919, 2046-2080`):
   - `created_sim_time` is looked up from `PIO_BATCH_GENERATED` event payloads (`creation_time_map[pio.pio_number]`), falling back to `max(0.0, float(pio.planned_start_time) - 120.0)`.
   - Emits one `PLANNED` stage from `created_sim_time` to `repacking_start_time or picking_start_time or float(pio.planned_start_time)` (or `current_sim_time` if `ACTIVE`/`BLOCKED` with no repacking/picking start).

2. **`REPACKING` (Collapsed across all linked RPOs)** (`sim_service.py:1886-1897, 1921-1969, 2082-2113`):
   - Links `RepackingOrder` rows to a PIO exclusively via `TransportOrder` rows that carry `t.related_pio_id == pio.id` and `t.related_rpo_id is not None` (`sim_service.py:1922-1927`).
   - Collects `corridor_b_tpos_by_rpo` (`t.related_rpo_id is not None` and `target_zone in ("PICKING_RESERVE", "ZONE_3_SCP_RESERVE")` or `source_zone` starts with `RS-`/`REP-`/`ZONE_2`) (`sim_service.py:1891-1897`).
   - **Collapsing behavior:** If `linked_rpo_count > 0`, it computes a single `repacking_start_time = min(candidate_starts)` across all linked RPOs (using `r.actual_start_time`, or fallback to TPO `start_time`/`release_time`, or `pio.planned_start_time`) (`sim_service.py:1933-1949`). It computes `repacking_end_time = max(candidate_ends)` only when `all(r.status == OrderStatus.COMPLETED for r in linked_rpos)` (`sim_service.py:1951-1969`), otherwise `repacking_end_time = None`.
   - Emits a single `OrderTimelineStage(stage="REPACKING", ...)` (`sim_service.py:2101-2113`), discarding per-RPO boundaries, per-RPO statuses, and overlaps when multiple RPOs execute concurrently or sequentially.

3. **`PICKING`** (`sim_service.py:1971-1981, 2115-2145`):
   - Uses `pio.actual_start_time` and `pio.actual_finish_time` directly.
   - Emits one `PICKING` stage (`PENDING` if `picking_start_time is None`, `COMPLETED` if `picking_end_time is not None`, `BLOCKED` if `lifecycle_stage == "BLOCKED"`, else `ACTIVE` to `current_sim_time`).

4. **`SHIPPING` / `SHIPPED`** (`sim_service.py:1983-2003, 2147-2176`):
   - Selects only the **first** matching Corridor D TPO (`t.target_zone in ("SHIPPING_BUFFER", "ZONE_5_SHIPPING_BUFFER")`, `break` at `sim_service.py:1988`).
   - `shipped_sim_time` is `corridor_d_tpo.arrival_time or corridor_d_tpo.start_time or pio.actual_finish_time or current_sim_time` when completed, or `picking_end_time` if `corridor_d_tpo is None` and `pio.status == OrderStatus.COMPLETED` (`sim_service.py:1990-2002`).
   - Emits **either** a `SHIPPING` stage (`PENDING` or `ACTIVE`) **or** a `SHIPPED` stage (`COMPLETED`, spanning `[picking_end_time, shipped_sim_time]`), not separate `SHIPPING` + `SHIPPED` entries (`sim_service.py:2148-2176`).

5. **`BLOCKED`** (`sim_service.py:2005-2006, 2178-2188`):
   - When `pio.status == OrderStatus.BLOCKED`, appends one `OrderTimelineStage(stage="BLOCKED", status="BLOCKED", start_sim_time=repacking_start_time or float(pio.planned_start_time), end_sim_time=None, duration_s=None)`.

### 1.2 SQLModel Storage & Multi-Instance Possibilities in the Engine

#### SQLModel Entities (`warehouse_sim/src/models.py`)
- **`RepackingOrder`** (`models.py:353-373`): `id`, `state_id`, `rpo_number`, `item_id`, `pkv_id`, `source_lu_id`, `target_station_id`, `layers_to_repack`, `cases_to_yield`, `layers_completed`, `status: OrderStatus`, `planned_start_time`, `estimated_duration`, `planned_finish_time`, `latest_finish_time`, `actual_start_time`, `actual_finish_time`. Note: `RepackingOrder` has **no** direct `pio_id` column; linkage to a PIO is stored on the initial `TransportOrder` (`related_rpo_id` + `related_pio_id`).
- **`PickingOrder`** (`models.py:375-395`): `id`, `state_id`, `pio_number`, `target_station_id`, `outbound_lu_id`, `target_cubature_id`, `status: OrderStatus`, `total_cases_required`, `total_cases_picked`, `planned_start_time`, `estimated_duration`, `planned_finish_time`, `latest_finish_time`, `actual_start_time`, `actual_finish_time`, plus `lines: List[PickingOrderLine]`.
- **`TransportOrder`** (`models.py:421-441`): `id`, `state_id`, `tpo_number`, `lu_id`, `related_rpo_id`, `related_pio_id`, `source_zone`, `target_zone`, `priority`, `transit_duration_s`, `status: OrderStatus`, `release_time`, `start_time`, `arrival_time`, `lane_index`.
- **`MovementLog`** (`models.py:444-480`): Historical LU interval log (`lu_id`, `state_type`, `location_or_source`, `target_location`, `corridor_id`, `enter_sim_time`, `exit_sim_time`, `order_id`, `order_number`, `lane_index`).

#### What Multiple Instances Exist per PIO in `scheduler.py` & `engine.py`
1. **Multiple `RepackingOrder` (RPO) instances per PIO:**
   - In `SCPScheduler.schedule_tick` (`warehouse_sim/src/simulation/scheduler.py:354-517`), each `PickingOrderLine` with an unallocated deficit `d_item > 0` (`scheduler.py:364`) can generate a `RepackingOrder` (`scheduler.py:435-454`). Multi-SKU PIOs create at least one RPO per SKU needing replenishment, and capacity/pallet constraints (`l_req = min(..., avail_pallet_layers, c_avail // m_cases_per_layer)` at `scheduler.py:409-413`) can also split a single SKU line across multiple RPOs over multiple scheduler ticks.
   - Each RPO has its own lifecycle:
     - **Corridor A Forward TPO** (`HIGH_BAY_RESERVE` -> `station.station_code`, `scheduler.py:460-476`): sets **both** `related_rpo_id=rpo.id` and `related_pio_id=pio.id`, `status=IN_PROGRESS`, `release_time=sim_time`, `start_time=sim_time`, `arrival_time=sim_time + high_bay_to_repacking_s`.
     - **Repacking Station Execution** (`engine.py:436-472, 672-788`): on Corridor A arrival (`_handle_tpo_arrival`), `rpo.status = IN_PROGRESS` and `rpo.actual_start_time = event.sim_time` (`engine.py:450-451`). After all `layers_to_repack` complete in `_handle_rpo_layer_complete`, `rpo.status = COMPLETED` and `rpo.actual_finish_time = event.sim_time` (`engine.py:785-786`).
     - **Corridor B Tray TPOs** (`station.station_code` -> `PICKING_RESERVE`, `engine.py:707-759`): creates `m_cases` single-case tray TPOs per layer with `related_rpo_id=rpo.id` and **`related_pio_id=None`**. Queued/dispatched across Corridor B parallel lanes (`WAITING_FOR_TRANSPORT` -> `IN_PROGRESS` -> `COMPLETED`).
     - **Corridor A Return TPO** (`station.station_code` -> `HIGH_BAY_RESERVE`, `engine.py:809-827`): partial pallet return with `related_rpo_id=rpo.id`, `related_pio_id=None`.
2. **Multiple `TransportOrder` (TPO) instances per PIO:**
   - **Corridor A Forward TPOs:** 1 per linked RPO (`related_pio_id=pio.id`, `related_rpo_id=rpo.id`).
   - **Corridor B TPOs:** `cases_to_yield` per linked RPO (linked via `related_rpo_id=rpo.id`, not `related_pio_id`).
   - **Corridor C Tray TPOs (`PICKING_RESERVE` -> `PS-*`):** Created once per picked case (`total_cases_required` TPOs total per PIO): first tray in `scheduler.py:559-574` and subsequent trays in `engine.py:932-947`, all with `related_pio_id=pio.id` and `related_rpo_id=None`. Each has `tpo_number`, `status` (`WAITING_FOR_TRANSPORT`, `IN_PROGRESS`, `COMPLETED`), `release_time`, `start_time`, `arrival_time`, `lane_index`.
   - **Corridor D Outbound TPO (`PS-*` -> `SHIPPING_BUFFER`):** Created in `engine.py:1049-1064` on `PIO_COMPLETE` with `related_pio_id=pio.id`, `related_rpo_id=None` (1 per completed PIO).
3. **Picking & Blocked intervals:**
   - `PickingOrder` only stores a single scalar pair (`actual_start_time`, `actual_finish_time`) (`models.py:389-390`). There is no separate `PickingSession` table or `BlockedInterval` table in `models.py`.
   - `MovementLog` (`models.py:444-480`) stores LU-level station/transit/storage intervals (`order_id`/`order_number`), not PIO-level blocked intervals.
   - In `scheduler.py:371-376`, a stockout sets `pio.status = OrderStatus.BLOCKED` once and subsequent ticks skip `pio.status == OrderStatus.BLOCKED` (`scheduler.py:292, 348`). Thus the current simulation produces at most one PIO-level `PICKING` span (`actual_start_time`..`actual_finish_time`) and one `BLOCKED` state, though multiple Corridor C tray TPOs execute during picking, and an order could still carry multiple `PICKING` / `SHIPPING` / `BLOCKED` `OrderTimelineStage` items in API payloads/tests.

---

## 2. Schemas & TypeScript Types (`schemas.py` & `warehouse.ts`)

### 2.1 Current Definitions
- **Backend Pydantic v2** (`warehouse_sim/backend/schemas.py:397-432`):
  - `OrderTimelineStage`:
    - `stage: Literal["PLANNED", "REPACKING", "PICKING", "SHIPPING", "SHIPPED", "BLOCKED"]`
    - `status: Literal["PENDING", "ACTIVE", "COMPLETED", "BLOCKED"]`
    - `start_sim_time: Optional[float] = None`
    - `end_sim_time: Optional[float] = None`
    - `duration_s: Optional[float] = None`
  - `OrderTimelineItem` (`schemas.py:407-432`): includes `pio_id`, `pio_number`, `status`, `lifecycle_stage`, `total_cases_required`, `total_cases_picked`, `sku_count`, `target_station_code`, `created_sim_time`, `planned_start_time`, `planned_finish_time`, `latest_finish_time`, `actual_start_time`, `actual_finish_time`, `repacking_start_time`, `repacking_end_time`, `picking_start_time`, `picking_end_time`, `shipped_sim_time`, `is_on_time`, `linked_rpo_count: int = 0`, `stages: list[OrderTimelineStage] = Field(default_factory=list)`.
- **Frontend TypeScript** (`warehouse_sim/frontend/src/types/warehouse.ts:505-536`):
  - `OrderTimelineStage` (`warehouse.ts:505-511`) mirrors `schemas.py` with `stage: OrderLifecycleStage`, `status: OrderStageStatus`, and optional `start_sim_time?: number | null`, `end_sim_time?: number | null`, `duration_s?: number | null`.
  - `OrderTimelineItem` (`warehouse.ts:513-536`) mirrors `schemas.py:407-432`.

### 2.2 Safe Additive Extension Fields (Backward Compatibility)
To support multiple instances per stage without breaking existing API consumers or tests (`test_backend_schemas.py:552`, `warehouse.test.ts:410-425`, `orderTimeline.test.ts:83, 171`, `OrderTimelinePage.test.tsx:144-178`, `App.test.tsx:582-604`):
- All new fields on `OrderTimelineStage` **must be optional with `None` default** in Python (`Optional[...] = None`) and optional nullable (`?: ... | null`) in TypeScript:
  - `instance_id: Optional[str] = None` — deterministic unique identifier within the order (e.g., RPO UUID/number, TPO UUID/number, or `"REPACKING-1"` / `"PICKING"`), usable for React keys and `data-testid` disambiguation.
  - `label: Optional[str] = None` — compact human-readable label for sub-lane/bar/tooltip (e.g., `"RPO-000001"`, `"TPO-000012"`, `"PS-01"`).
  - `entity_id: Optional[UUID] = None` (or `Optional[str]` if serialized as string in TS) — underlying entity UUID (e.g., `rpo.id`, `tpo.id`, `pio.id`) for inspection/cross-linking.
  - `entity_code: Optional[str] = None` — human entity code (e.g., `rpo.rpo_number`, `tpo.tpo_number`, `station_code`).
  - `sub_lane: Optional[int] = None` — optional explicit 0-indexed lane hint if emitted by backend (though frontend lane assignment should also deterministically assign lanes when `sub_lane` is omitted for legacy/mock payloads).
- **Keep existing `OrderTimelineItem` scalar fields intact** (`repacking_start_time`, `repacking_end_time`, `picking_start_time`, `picking_end_time`, `shipped_sim_time`, `linked_rpo_count`), as E2E tests (`test_e2e_digital_twin.py:1128-1130`) assert on them directly.
- **Note on `test_api_routes.py:437-439, 671-676`:** Existing API route tests validate that `st["stage"]` is one of the 6 `OrderLifecycleStage` literals (`PLANNED`, `REPACKING`, `PICKING`, `SHIPPING`, `SHIPPED`, `BLOCKED`) and `st["status"]` is one of the 4 `OrderStageStatus` literals (`PENDING`, `ACTIVE`, `COMPLETED`, `BLOCKED`), and that `end_sim_time >= start_sim_time` and `duration_s >= 0.0` when both are non-null. Keeping `stage` within those 6 literals (rather than inventing new `stage` enum values like `CORRIDOR_A`) ensures zero breakage in existing schema/API/summary-chip contracts.

---

## 3. Frontend Consumption, Layout & Constraints

### 3.1 `warehouse_sim/frontend/src/utils/orderTimeline.ts`
- `STAGE_VISUAL_META` (`orderTimeline.ts:15-58`) defines `label`, `shortLabel`, `barClass`, `badgeClass`, `dotColor` for all 6 `OrderLifecycleStage` keys.
- `computeTimelineBounds(orders, currentSimTime)` (`orderTimeline.ts:131-188`) iterates every `stage` in `order.stages` and pushes finite `stage.start_sim_time` and `stage.end_sim_time` (`orderTimeline.ts:156-159`). Multi-instance `order.stages` entries work automatically without modification.
- `computeStageSegmentStyle(stage, bounds, currentSimTime)` (`orderTimeline.ts:242-281`) returns `{ visible: false }` for `PENDING` or null `start_sim_time`, and `{ visible: true, leftPct, widthPct, isZeroDuration, minWidthPx, startSimTime, endSimTime }` otherwise (extending open-ended `ACTIVE`/`BLOCKED` stages to `currentSimTime`). Existing unit tests in `orderTimeline.test.ts:165-274` assert exact deep-equality on this return object, so its signature and return shape should remain unchanged, with new sub-lane layout helpers added separately.

### 3.2 `warehouse_sim/frontend/src/components/orders/OrderTimelineChart.tsx`
- **Root & Canvas:** `<section data-testid="order-timeline-chart">` (`OrderTimelineChart.tsx:79-82`), horizontal scroll container (`overflow-x-auto`, line 119), zoomed canvas (`data-testid="order-timeline-canvas"`, `style={{ width: "${zoom * 100}%", minWidth: "100%" }}`, lines 120-124).
- **Sticky Left Column Constraint:**
  - Header left cell (`w-64 sm:w-72 shrink-0 sticky left-0 z-30 bg-slate-950 border-r border-slate-800`, line 127).
  - Row container uses `flex items-stretch` (`line 237`), and the sticky left column uses `w-64 sm:w-72 shrink-0 sticky left-0 z-20 border-r border-slate-800 px-3 py-2 flex flex-col justify-center gap-1` (`lines 244-250`). Because the row is `flex items-stretch`, expanding the right track cell height for multiple vertical sub-lanes automatically stretches the sticky left column to the exact same height without breaking horizontal-scroll stickiness. (If sub-lane labels are rendered on the left or inside the track, left/right alignment must stay synchronized by fixed lane height + row padding.)
- **Playhead, Replay Cursor & Gridlines Overlay Constraint:**
  - Full-height overlay (`pointer-events-none absolute inset-0 flex z-10`, `lines 174-200`) has a spacer `<div className="w-64 sm:w-72 shrink-0" />` matching the sticky column width (`line 175`) and a `relative flex-1` track containing gridlines, `data-testid="timeline-playhead"` (`line 188`), and `data-testid="timeline-replay-cursor"` (`line 194`) with `top-0 bottom-0`. It automatically spans any vertical row height growth.
- **SLA Deadline Marker Constraint:**
  - Rendered inside the row's right track cell (`relative flex-1 ...`, `line 283`) as `data-testid="order-sla-marker-${order.pio_number}"` (`lines 285-302`) with `absolute top-1.5 bottom-1.5 w-0.5 pointer-events-none z-10`. It automatically spans all vertical sub-lanes of that PIO row.
- **Current Single-Track Bottleneck (What Must Change):**
  - Lines `305-344` map `order.stages` directly onto a single centered `min-h-[48px]` flex container using `key={stage.stage}`, `data-testid="order-stage-bar-${order.pio_number}-${stage.stage}"`, and `className="absolute top-1/2 -translate-y-1/2 h-6 ..."`.
  - Consequence 1: Overlapping/concurrent stages (e.g., `PLANNED`, `REPACKING`, `PICKING`, `BLOCKED`) collide on the exact same vertical `top-1/2 -translate-y-1/2` axis.
  - Consequence 2: Multiple instances of the same `stage.stage` (e.g., two `REPACKING` RPOs) produce duplicate React `key` warnings, duplicate `data-testid`s, and visually hide one behind the other.
  - Note on `z-index` vs playhead: Playhead overlay is `z-10` (`line 174`), sticky column is `z-20` (`line 245`), SLA marker is `z-10` (`line 289`). Stage bars currently sit in the track without explicit `z-index` (or above/below playhead cleanly) and remain clickable `<button type="button">` elements that call `e.stopPropagation(); onSelectOrder(order.pio_id);` (`lines 320-327`).

### 3.3 `OrderTimelinePage.tsx` & `EntityInspector.tsx`
- `OrderTimelinePage.tsx` (`lines 57-420`) consumes `orderTimeline.counts_by_stage`, `order.lifecycle_stage`, `order.status`, `order.pio_number`, and `order.target_station_code` (`lines 131-148`). It does **not** iterate `order.stages` directly; it passes `displayedOrders` to `<OrderTimelineChart>` (`lines 376-385`).
- `EntityInspector.tsx` (`lines 78-1058`) is the order detail drawer rendered in `App.tsx:129`. Clicking any PIO row or stage bar triggers `selectEntity(pioId, 'PIO')` (`OrderTimelinePage.tsx:384`), which calls `/api/simulation/{profile_id}/entities/{pioId}` (`runtime.py:581-651`). `EntityInspector.tsx` does **not** consume `order.stages` or `OrderTimelineStage` — it renders `general_info`, `cubature`, `order_lineage` timestamps, `items` (`PickingOrderLine` rows), and `raw_data`. (There is no separate order-stage drawer consuming `order.stages`.)

---

## 4. Test Coverage & Affected Assertions / `data-testid` Contracts

### 4.1 Backend Tests (`pytest`)
| File | Lines | What It Tests / Asserts | Impact / Compatibility Notes |
|---|---|---|---|
| `warehouse_sim/tests/test_backend_schemas.py` | 534–620 | `TestOrderTimelineSchemas`: constructs `OrderTimelineStage` with and without optional fields, `OrderTimelineItem`, `OrderTimelineResponse`. | New `OrderTimelineStage` fields must have `default=None` so minimal constructors (`OrderTimelineStage(stage="PLANNED", status="PENDING")`) remain valid. |
| `warehouse_sim/tests/test_api_routes.py` | 407–486, 654–677 | `GET /orders/timeline`, `?stage=PLANNED`, pagination, 404, and `high_throughput_warehouse` stage invariants (`stage` in 6 literals, `status` in 4 literals, `end_sim_time >= start_sim_time`, `duration_s >= 0`). | Multi-instance stages pass as long as `stage` stays in the 6 literals and timestamps/durations remain non-negative. |
| `warehouse_sim/tests/test_api_pio_orders.py` | 110–292, 800–913 | `total_orders`, `orders[i]["pio_number"]` on `/orders/timeline`. | Unaffected by multi-instance `stages`. |
| `warehouse_sim/tests/test_e2e_digital_twin.py` | 519–563, 634–642, 1108–1131 | `counts_by_stage`, `shipped_sim_time`, `repacking_start_time`, `picking_start_time`, rewind parity. | Preserving `OrderTimelineItem` summary timestamps & `counts_by_stage` keeps all E2E assertions intact. |
| *(Gap)* | — | No dedicated unit test currently tests `SimulationManager.get_order_timeline` multi-RPO/multi-TPO non-collapsing behavior. | Plan should add targeted `pytest` tests verifying multiple RPOs / TPOs emit separate `OrderTimelineStage` spans with instance metadata. |

### 4.2 Frontend Tests (`vitest`)
| File | Lines | What It Tests / Asserts | Impact / Compatibility Notes |
|---|---|---|---|
| `warehouse_sim/frontend/src/types/__tests__/warehouse.test.ts` | 408–465 | Constructs `OrderTimelineStage[]` with only the 5 existing fields. | New fields on `OrderTimelineStage` must be optional (`?: ... | null`). |
| `warehouse_sim/frontend/src/utils/__tests__/orderTimeline.test.ts` | 1–294 | `STAGE_VISUAL_META`, `computeTimelineBounds`, `formatTimelineTime`, `formatDuration`, `timeToPercent`, exact object equality on `computeStageSegmentStyle`, `filterOrdersForDisplay`. | Keep existing `computeStageSegmentStyle` signature/output intact; add new tests for sub-lane layout calculation. |
| `warehouse_sim/frontend/src/pages/__tests__/OrderTimelinePage.test.tsx` | 1–663 | **High-impact `data-testid` assertions:**<br>• `order-timeline-row-PIO-001`..`003` (`345, 374, 389, 482, 507, 525, 540, 548, 573, 645`)<br>• `order-sla-marker-PIO-001` (`367`)<br>• `order-stage-bar-PIO-001-PLANNED`, `-REPACKING`, `-PICKING`, `-SHIPPING`, `-SHIPPED` (`352–365`)<br>• `order-stage-bar-PIO-002-PLANNED`, `-PICKING` and `queryByTestId(...-REPACKING)`, `queryByTestId(...-SHIPPED)` (`377–387, 577`)<br>• `order-stage-bar-PIO-003-BLOCKED` (`392`)<br>• `order-stage-bar-PIO-000-PLANNED` (`437`, checks `parseFloat(zeroBar.style.minWidth) >= 4`, `left === '0%'`, `width === '0%'`)<br>• `timeline-playhead` (`343, 444, 460`), `timeline-replay-cursor` (`661`), `order-timeline-canvas` (`557`) | **Crucial constraint:** If single-instance stages (or the first instance when `instance_id` is absent) preserve `data-testid="order-stage-bar-${pio_number}-${stage.stage}"` and additional instances use a disambiguated testid (e.g. `order-stage-bar-${pio_number}-${stage.stage}-${instance_id}` or `-${index}` when `instance_id` is present / multiple instances exist), existing `getByTestId` assertions remain green while multi-instance bars have unique `data-testid`s. Note also: if `order-stage-bar-PIO-001-REPACKING` is expected to match single-instance `REPACKING` without `instance_id`, keep the base testid when `instance_id` is omitted or when count === 1 for that stage! |
| `warehouse_sim/frontend/src/__tests__/App.test.tsx` | 273–310, 523–626 | Renders `/orders`, checks stage chips (`order-stage-chip-*`) and clicks `order-timeline-row-PIO-00999` to open `EntityInspector`. | Preserved as long as row `data-testid` and `onClick` selection remain on `order-timeline-row-${order.pio_number}`. |
| `warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts` | 497–629 | `fetchOrderTimeline` store caching/reset. | Unaffected (mocks `OrderTimelineResponse` with `orders: []`). |
| `warehouse_sim/frontend/src/services/__tests__/api.test.ts` | 550–580 | `api.getOrderTimeline` URL/query params. | Unaffected. |

---

## 5. Unknowns / Items Not Determined
- **Whether `PICKING` sub-instances should represent Corridor C tray transport TPOs or only PIO-level picking:** The simulation creates one Corridor C `TransportOrder` per case picked (`total_cases_required` TPOs per PIO, `scheduler.py:559-574`, `engine.py:932-947`), whereas `PickingOrder` itself has only one `(actual_start_time, actual_finish_time)` interval (`models.py:389-390`). Planner should decide whether `PICKING` emits only the PIO picking span (plus optional/separate `TRANSPORT` or tray-level sub-instances) or whether high-case-count PIOs should avoid creating 50+ sub-lanes for individual single-case Corridor C trays unless grouped/bounded.
- **Exact backend representation of `SHIPPING` vs `SHIPPED`:** Currently `sim_service.py:2148-2176` emits `SHIPPING` (while active/pending) *or* `SHIPPED` (once completed, spanning `[picking_end_time, shipped_sim_time]`). Whether `SHIPPED` remains a completed span `[picking_end_time, shipped_sim_time]` or splits into `SHIPPING` `[picking_end_time, shipped_sim_time]` + milestone `SHIPPED` `[shipped_sim_time, shipped_sim_time]` is a design choice for the plan (note `test_api_routes.py:672-676` allows both).
- **Exact `data-testid` convention for multi-instance bars:** Whether `order-stage-bar-${pio_number}-${stage.stage}` is kept for the 1st/untagged instance and `-2`/`-${instance_id}` is appended for subsequent instances (preserving existing `OrderTimelinePage.test.tsx` tests untouched), vs updating `OrderTimelinePage.test.tsx`, must be decided in the plan.
