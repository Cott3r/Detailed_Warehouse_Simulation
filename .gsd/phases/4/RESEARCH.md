# Phase 4 Research: Dedicated Zone Detail Routes & Continuous Order Timeline Route

**Date:** 2026-11-17
**Milestone:** `v3.0` — Parallel Corridor Lanes, Simplified Zone Overview, Zone Detail Routes & Order Timeline
**Phase:** 4 (`Dedicated Zone Detail Routes & Continuous Order Timeline Route`)
**Discovery Level:** 2

---

## 1. Phase 4 Requirements (`.gsd/SPEC.md` & `.gsd/ROADMAP.md`)

### From `.gsd/ROADMAP.md`
- **5 Dedicated Zone Detail Routes** (`.gsd/ROADMAP.md:10, 31-33`):
  - Separate client-side routes for each of the 5 warehouse zones:
    1. High Bay Reserve (`/zones/high-bay` → `ZONE_1_HIGH_BAY`)
    2. Repacking Stations (`/zones/repacking` → `ZONE_2_REPACKING`)
    3. Picking Reserve (`/zones/picking-reserve` → `ZONE_3_SCP_RESERVE`)
    4. Picking Stations (`/zones/picking` → `ZONE_4_PICKING`)
    5. Shipping Buffer (`/zones/shipping-buffer` → `ZONE_5_SHIPPING_BUFFER`)
  - Must display full individual SKU, Pallet, Tray, Worker, Robot, and Station details & metrics (uncapped, unlike the overview snapshot's 100-item WebSocket cap).
  - Must preserve `EntityInspector` integration across all 5 zone routes.
- **Continuous Order Processing Timeline Route (`/orders`)** (`.gsd/ROADMAP.md:11, 33`):
  - Displays all Picking Orders (`PIO`) along a continuous `sim_time` timeline.
  - Visualizes processing lifecycle stages (`Planned → Repacking/Stock Prep → Picking → Shipped / Blocked`).
  - Displays only essential information (clean, minimal info without payload or UI bloat).

### From `.gsd/SPEC.md` & `.gsd/REQUIREMENTS.md`
- **Theme & Stack** (`.gsd/SPEC.md:19, 30`): Vite + React 18 + TypeScript + Tailwind CSS + Zustand + Lucide React dark industrial HMI (`#090D16` / `bg-slate-950` / `bg-slate-900` aesthetic).
- **Performance & Determinism Constraints** (`.gsd/SPEC.md:32`): Overview WebSocket frames remain `< 64 KB` at `20–30 Hz`; uncapped zone/order detail data is served via dedicated REST endpoints rather than inflating WebSocket frames.

---

## 2. Existing Backend Endpoints, Schemas & Store Synchronization

### 2.1 Backend REST Endpoints (`warehouse_sim/backend/routes.py`)
1. **`GET /api/simulation/{profile_id}/zones/{zone_id}`** (`routes.py:278-312`, `runtime.py:263-275`, `sim_service.py:942-1405`):
   - Accepts `zone_id` (canonical `ZONE_1_HIGH_BAY`..`ZONE_5_SHIPPING_BUFFER` or aliases like `high-bay`, `repacking`, `picking-reserve`, `picking`, `shipping-buffer`; `sim_service.py:955-1024`). Unknown `zone_id` returns HTTP `404`.
   - Query params: optional `sim_time` (`>= 0.0`, negative returns `422`, `routes.py:290-294`) and optional `state_id` (`UUID`).
   - Returns `ZoneDetailResponse` (`schemas.py:141-157`):
     - `profile_id`, `state_id`, `sim_time`, `sim_time_formatted`, `zone_id`, `zone_name`
     - `metrics: dict[str, Any]` (zone-specific KPIs, see Section 4.1)
     - `sku_breakdown: list[SKUBreakdownItem]` (populated for Zone 1; `[]` for Zones 2–5)
     - `stationary_lus: list[StationaryLUSummary]` (uncapped list of Pallets/Trays in storage or at stations)
     - `total_lus_count: int`
     - `stations: list[ZoneStationDetail]` (populated for Zones 2 and 4; `[]` for Zones 1, 3, 5)
     - `inbound_queues: list[ZoneQueueSummary]` & `outbound_queues: list[ZoneQueueSummary]` (corridor queue & transit summaries with `queued_lus: list[QueuedLU]`)
     - `extra: dict[str, Any]` (currently `{}` for all zones in `sim_service.py:1080`)
2. **`GET /api/simulation/{profile_id}/orders/timeline`** (`routes.py:315-345`, `runtime.py:277-293`, `sim_service.py:1407-1853`):
   - Query params: `state_id` (`UUID`), `status` (`OrderStatus` string), `stage` (`PLANNED|REPACKING|PICKING|SHIPPING|SHIPPED|BLOCKED`), `limit` (`1..5000`, default `500`), `offset` (`>= 0`, default `0`).
   - Single-pass batch query (`pios`, `lines`, `tpos`, `rpos`, `stations`, `events` — `sim_service.py:1436-1456`), sorted deterministically by `(planned_start_time, pio_number)` (`sim_service.py:1804`).
   - Returns `OrderTimelineResponse` (`schemas.py:197-206`):
     - `profile_id`, `state_id`, `current_sim_time`
     - `total_orders`, `filtered_orders_count`, `counts_by_stage` (computed across **all** orders before filter/pagination, `sim_service.py:1808-1820`)
     - `orders: list[OrderTimelineItem]` (`schemas.py:170-194`): `pio_id`, `pio_number`, `status`, `lifecycle_stage`, `total_cases_required`, `total_cases_picked`, `sku_count`, `target_station_code`, `created_sim_time`, `planned_start_time`, `planned_finish_time`, `latest_finish_time`, `actual_start_time`, `actual_finish_time`, `repacking_start_time`, `repacking_end_time`, `picking_start_time`, `picking_end_time`, `shipped_sim_time`, `is_on_time`, `linked_rpo_count`, `stages: list[OrderTimelineStage]`.
3. **`GET /api/simulation/{profile_id}/entities/{entity_id}`** (`routes.py:249-275`, `runtime.py:257-261, 295-809`):
   - Resolves `LU` (UUID, `lu_barcode`, or historical `MovementLog` fallback for decommissioned LUs), `STATION` (UUID or `station_code`), `PIO` (UUID or `pio_number`), `RPO` (UUID or `rpo_number`), `TPO` (UUID or `tpo_number`), and `ZONE` (UUID, name, or `ZONE_1_HIGH_BAY`/`ZONE_3_SCP_RESERVE`/`ZONE_5_SHIPPING_BUFFER`).

### 2.2 Frontend Types, API Client & Zustand Store (`warehouse_sim/frontend/src/`)
- **TypeScript Contracts** (`types/warehouse.ts:357-444`): `ZoneStationDetail`, `ZoneQueueSummary`, `ZoneDetailResponse`, `OrderTimelineStage`, `OrderTimelineItem`, `OrderTimelineResponse`, `QueuedLU`, `StationaryLUSummary`, `SKUBreakdownItem`, `CanonicalZoneId`, `ZoneSlug` are all defined and tested (`types/__tests__/warehouse.test.ts`).
- **API Client** (`services/api.ts:224-275`): `api.getZoneDetail(profileId, zoneId, { simTime, stateId })` and `api.getOrderTimeline(profileId, { stateId, status, stage, limit, offset })` are implemented and tested (`services/__tests__/api.test.ts`).
- **Store State & Actions** (`store/useSimStore.ts:39-42, 71-77, 465-510`):
  - `zoneDetail`, `isLoadingZoneDetail`, `orderTimeline`, `isLoadingOrderTimeline`
  - `fetchZoneDetail(zoneId, simTime?)` and `fetchOrderTimeline(filters?)` include staleness guards checking `activeProfileId` and `activeStateId` before writing (`useSimStore.ts:475, 501`).

### 2.3 Update Behavior During Play / Pause / Step / Rewind / Config Reload
- **Config Reload / Profile Switch (`loadProfile`)** (`useSimStore.ts:137-164`):
  - Clears `zoneDetail: null`, `orderTimeline: null`, resets loading flags, updates `activeProfileId`/`activeStateId`, reconnects WebSocket, and calls `fetchTimeline()`.
  - Because `activeProfileId` and/or `activeStateId` (and `snapshot.sim_time`) change, mounted `ZoneDetailPage` / `OrderTimelinePage` `useEffect` hooks re-fetch. *(Gap check: `ZoneDetailPage.tsx:100` and `OrderTimelinePage.tsx:53` currently list `activeProfileId` in their `useEffect` deps, NOT `activeStateId` — if switching saved states within the same `activeProfileId`, `useEffect` would not re-run unless `activeStateId` is included in dependencies!)*
- **Live Play / WebSocket Stream (`onSnapshot`)** (`useSimStore.ts:180-189`, `runtime.py:149-193`):
  - WebSocket broadcasts `WarehouseSnapshotPayload` at `~30 Hz` (`1/30s` interval) when `run_status === 'RUNNING'` and skips broadcasts when paused with unchanged `(sim_time, run_status, speed_multiplier)`.
  - **Crucial finding:** `onSnapshot` only updates `snapshot`, `mode`, and `speedMultiplier`. Neither `ZoneDetailPage` nor `OrderTimelinePage` currently refreshes on `snapshot.sim_time` changes! During `play`, `step`, `pause`, `rewindToTime`, or `generateOrders`, `zoneDetail` and `orderTimeline` stay frozen at the initial mount snapshot unless refreshed.
- **Step & Pause**:
  - `step` / `pause` / `play` send WS commands when connected (which trigger `runner.broadcast_snapshot`), or call REST `controlSimulation` (`useSimStore.ts:223-274`).
- **Rewind (`rewindToTime`) & Order Generation (`generateOrders`)** (`useSimStore.ts:311-327, 368-392`):
  - Both update `snapshot` and call `fetchTimeline()`, **but do not trigger `fetchZoneDetail` or `fetchOrderTimeline`**.
- **Replay Scrubbing (`scrubToTime`)** (`useSimStore.ts:394-405`):
  - Sets `mode: 'REPLAY'`, `replaySimTime: simTime`. `ZoneDetailPage.tsx:94-100` already passes `replaySimTime` to `fetchZoneDetail(meta.zoneId, replaySimTime)` when `snapshot?.mode === 'REPLAY'`.
- **Recommendation for Phase 4 Live Sync:**
  - Add `activeStateId` to page `useEffect` dependencies.
  - Implement throttled live auto-refresh (e.g., `>= 500ms`–`1000ms` wall-clock throttle while `snapshot.run_status === 'RUNNING'`, plus immediate refresh on `snapshot.run_status` transition to `PAUSED`/`COMPLETED`, `step`/`rewindToTime`/`generateOrders` when `snapshot.sim_time` changes while paused/rewound) so Zone Detail and Order Timeline stay synchronized without flooding REST endpoints at 30 Hz. Ensure `isLoadingZoneDetail` / `isLoadingOrderTimeline` background polling does not flash/hide already-loaded data (only show skeleton when `!currentDetail` / `!orderTimeline`).

---

## 3. Existing Frontend Routes, Shell Components, Preserved Helpers & Test Patterns

### 3.1 Routing & Application Shell
- **Router Setup**: `main.tsx:13-19` wraps `<App />` in `<BrowserRouter>`; `App.tsx:107-118` renders `<Routes>` without a nested router so Vitest tests can wrap `<App />` in `<MemoryRouter>`.
- **Route Definitions** (`constants/routes.ts:12-106`):
  - `/` → `<WarehouseMap />`
  - `/zones/high-bay` (`ZONE_1_HIGH_BAY`) → `<ZoneDetailPage zoneSlug="high-bay" />`
  - `/zones/repacking` (`ZONE_2_REPACKING`) → `<ZoneDetailPage zoneSlug="repacking" />`
  - `/zones/picking-reserve` (`ZONE_3_SCP_RESERVE`) → `<ZoneDetailPage zoneSlug="picking-reserve" />`
  - `/zones/picking` (`ZONE_4_PICKING`) → `<ZoneDetailPage zoneSlug="picking" />`
  - `/zones/shipping-buffer` (`ZONE_5_SHIPPING_BUFFER`) → `<ZoneDetailPage zoneSlug="shipping-buffer" />`
  - `/orders` → `<OrderTimelinePage />`
  - `*` → `<Navigate to="/" replace />`
- **Navigation** (`ControlHeader.tsx:286-319`): Primary `<nav data-testid="primary-nav">` renders `<NavLink>` items for Overview, all 5 zones, and Order Timeline. `WarehouseMap` zone cards navigate via `RouterNavigateBridge` (`WarehouseMap.tsx:236+`, `ZoneCard.tsx:808+`).
- **Global Persistent Drawers/Modals** (`App.tsx:122-135`):
  - `<aside id="entity-inspector-slot">` (`w-96` when `selectedEntityId` is non-null, `w-0` otherwise) renders `<EntityInspector />` outside `<Routes>`, so selection persists across all route transitions (`/`, `/zones/*`, `/orders`)!
  - `<OrderGeneratorModal />` is likewise mounted globally outside `<Routes>`.

### 3.2 Preserved Shared Zone/Entity Helpers (`components/ZoneCard.tsx`)
Phase 3 preserved and exported reusable UI helpers in `ZoneCard.tsx:51-190`:
- `getSkuDotColor(itemNumber: string): string` (`ZoneCard.tsx:51-67`) — deterministic 8-color SKU dot palette.
- `formatCountdown(seconds?: number | null): string` (`ZoneCard.tsx:69-77`) — formats `MM:SS` or `-MM:SS` or `--:--`.
- `OperatorBadge({ operatorType })` (`ZoneCard.tsx:83-106`) — `ROBOT` (cyan `Bot` icon) vs `WORKER` (orange `User` icon).
- `StatusPill({ status })` (`ZoneCard.tsx:108-126`) — `IDLE`, `WAITING_FOR_LU`, `REPACKING`, `PICKING`, `BLOCKED_BY_RESERVE_CAPACITY` (with pulsing red border).
- `PalletMiniToken({ lu, onClick })` (`ZoneCard.tsx:132-165`) — `24x24` amber square (`P` full, `L:{n}` partial, dashed cyan border if inhomogeneous), `data-testid="pallet-token-{lu.lu_id}"`.
- `TrayMiniToken({ tray, onClick })` (`ZoneCard.tsx:167-190`) — `16x12` emerald rectangle with SKU color dot, `data-testid="tray-token-{tray.lu_id}"`.

### 3.3 `EntityInspector` Contracts (`components/EntityInspector.tsx`, `backend/runtime.py`)
- Triggered via `useSimStore((s) => s.selectEntity)(entityId, entityType)`.
- Supported `EntityType` values (`types/warehouse.ts:47`, `runtime.py:308-807`):
  - `'LU'`: accepts `lu.lu_id` (UUID) or `lu.lu_barcode`; displays packaging version, cubature load volume, order lineage, SKU line items, and movement log status (including decommissioned LUs).
  - `'STATION'`: accepts `station_id` (UUID) or `station_code`; displays operator type, busy/idle state, processing speed, active order (`RPO`/`PIO`) drill-down, and current LU drill-down.
  - `'PIO'`: accepts `pio_id` (UUID) or `pio_number`; displays status, cases required/picked, target station drill-down, outbound LU drill-down, timestamps (`planned_start_time`, `planned_finish_time`, `latest_finish_time`, `actual_start_time`, `actual_finish_time`), and `PickingOrderLine` table.
  - `'RPO'`: accepts `rpo_id` (UUID) or `rpo_number`; displays layers/cases, source LU drill-down, target station drill-down, and timestamps.
  - `'TPO'`: accepts `tpo_id` (UUID) or `tpo_number`; displays source/target zone, priority, transit duration, LU drill-down, and related RPO/PIO drill-downs.
  - `'ZONE'`: accepts `StorageArea` UUID/name or `ZONE_1_HIGH_BAY`, `ZONE_3_SCP_RESERVE`, `ZONE_5_SHIPPING_BUFFER`.
- Note on `selectEntity` (`useSimStore.ts:407-433`): passes `snapshot?.sim_time` to `api.getEntityDetail`. It does **not** automatically clear `selectedEntityId` on route change (verified by `App.test.tsx:323-342`), which allows inspecting an entity across routes.

### 3.4 Vitest & TypeScript Conventions
- Strict TypeScript (`tsconfig.json:18-21`): `strict: true`, `noUnusedLocals: true`, `noUnusedParameters: true`, `noFallthroughCasesInSwitch: true`.
- Verification command (`package.json:12`): `npm --prefix warehouse_sim/frontend run verify` runs `tsc --noEmit && vitest run && vite build`.
- Test conventions (`src/__tests__/App.test.tsx`, `src/components/__tests__/*.test.tsx`):
  - Vitest + `@testing-library/react` + `@testing-library/jest-dom/vitest` (`test/setup.ts:1`) in `jsdom`.
  - Components are tested standalone by seeding `useSimStore.setState(...)` in `beforeEach` (with `vi.fn()` spies for store actions) and using `MemoryRouter` when `<Link>` / router hooks are rendered.
  - Deterministic `data-testid` attributes on containers, badges, station cards, LU tokens, and timeline rows/bars.

---

## 4. Data & UI Edge Cases

### 4.1 Edge Cases Across the 5 Zone Detail Views (`ZoneDetailResponse`)
1. **Zone 1 (`ZONE_1_HIGH_BAY` — High Bay Reserve)** (`sim_service.py:1082-1120`):
   - `sku_breakdown` is populated (`SKUBreakdownItem[]`), `stationary_lus` is sorted by `(is_full_pallet, lu_barcode)` (partial pallets first, then full pallets).
   - `stationary_lus[i].current_load_volume_m3` is hardcoded to `0.0` in `sim_service.py:1106` (real volume is fetched lazily via `EntityInspector` `cubature`). Do not render a `0%` volume bar from `StationaryLUSummary.current_load_volume_m3`; show `quantity_cases`, `quantity_layers`, `is_full_pallet`, `is_homogeneous`, `is_robot_compatible`, `pkv_code`, `allocated_order_number`.
   - Scale: High Bay can contain `> 100` (potentially hundreds) of pallets, so SKU filtering / search / full vs partial filter or virtual/paginated display helps usability without capping API data.
   - `inbound_queues` = `[CORRIDOR_A_RETURN]` (empty partial pallets returning from repacking), `outbound_queues` = `[CORRIDOR_A_FORWARD]`.
2. **Zone 2 (`ZONE_2_REPACKING` — Repacking Stations)** (`sim_service.py:1121-1210`):
   - `stations` contains `ZoneStationDetail[]` with `operator_type` (`ROBOT` | `WORKER`), `processing_time_per_unit_s`, `order_details` (when busy: `rpo_number`, `layers_to_repack`, `layers_completed`, `cases_to_yield`, `cases_yielded`, `status`).
   - `stationary_lus` lists LUs currently `AT_STATION` (both source pallets and staging trays).
   - `metrics` has `total_stations`, `busy_stations`, `idle_stations`, `robot_stations`, `worker_stations`.
   - `inbound_queues` = `[CORRIDOR_A_FORWARD]`, `outbound_queues` = `[CORRIDOR_B, CORRIDOR_A_RETURN]`.
   - **Replay caveat (`sim_service.py:1135-1176`):** When `sim_time` is provided (`REPLAY` mode), `ZoneStationDetail.status`, `active_order_id`, `current_lu_*`, `progress_*`, and `staging_countdown_s` come from the historical snapshot `card_by_id`, whereas `is_busy` and `metrics.busy_stations` / `idle_stations` are read from live DB `st_ent.is_busy`! UI should derive visual busyness from `station.status !== 'IDLE'` (or check `status`) rather than relying solely on `is_busy` during replay.
3. **Zone 3 (`ZONE_3_SCP_RESERVE` — Picking Reserve)** (`sim_service.py:1211-1250`):
   - `sku_breakdown` is **`[]`** (empty)! Instead, SKU tray counts live in `metrics.sku_tray_counts` (`Record<string, number>`).
   - **Existing shell bug in `ZoneDetailPage.tsx:108`:** `currentDetail?.sku_breakdown.length` evaluates to `0` for Zone 3 when `currentDetail` is loaded; Phase 4 must read `Object.keys((currentDetail.metrics.sku_tray_counts as Record<string, number>) ?? {})` for Zone 3's SKU breakdown & distinct SKU count!
   - `metrics` also includes `current_trays`, `inbound_reserved_trays`, `max_trays`, `utilization_pct`, `hours_of_supply`, `target_hours_of_supply`, `health_level` (`EMERALD` | `AMBER` | `CRIMSON`), `sku_tray_counts`.
   - **Empty tray storage / capacity edge case:** `max_trays` can be `0` in edge configs (guard division by zero), and `inbound_reserved_trays` should be shown alongside `current_trays` since inbound trays reserve capacity.
   - `stationary_lus` contains uncapped `TRAY` items (`> 100` trays possible).
4. **Zone 4 (`ZONE_4_PICKING` — Picking Stations)** (`sim_service.py:1251-1335`):
   - `stations` contains `ZoneStationDetail[]` with `operator_type` (`ROBOT` | `WORKER`), `order_details` (`pio_number`, `customer_number`, `status`, `cases_required`, `cases_picked`), `staging_countdown_s` (may be negative if past `latest_finish_time`!).
   - `progress_total` defaults to `1` when idle (`sim_service.py:1295`); check `active_order_id != null` before displaying active progress.
   - Same `REPLAY` caveat as Zone 2: prefer `station.status` over `station.is_busy`.
   - `inbound_queues` = `[CORRIDOR_C]`, `outbound_queues` = `[CORRIDOR_D]`.
5. **Zone 5 (`ZONE_5_SHIPPING_BUFFER` — Shipping Buffer)** (`sim_service.py:1336-1389`):
   - `sku_breakdown` is `[]`; `stations` is `[]`; `outbound_queues` is `[]`; `inbound_queues` = `[CORRIDOR_D]`.
   - `metrics` contains `completed_pallets_count`, `total_cases_shipped`, `on_time_pct`, `on_time_count`, `late_count`, `completed_orders_count`.
   - **Zero completed orders edge case (`sim_service.py:1376-1379`):** When `completed_pios` is empty, `on_time_pct` defaults to `100.0` with `on_time_count = 0, late_count = 0`; UI should clearly display `0 / 0` orders or `N/A` alongside `100.0%` so it's not misread as having shipped orders.
   - `stationary_lus` contains outbound pallets with `allocated_order_number` (e.g., `PIO-...`), enabling click-to-inspect for both the pallet (`'LU'`) and its `allocated_order_number` (`'PIO'`).
6. **Queued LUs Across Zones (`inbound_queues` / `outbound_queues`)**:
   - Note that `QueuedLU` has `tpo_id` and `tpo_number`, **not** `lu_id` or `lu_barcode` (`types/warehouse.ts:139-150`). Clicking a queued item in a queue table should call `selectEntity(qlu.tpo_id, 'TPO')`, and clicking `qlu.related_order_number` (when present) should infer `'RPO'` if prefixed with `RPO` or `'PIO'` if prefixed with `PIO`.
   - In high-speed aggregated mode (`>= 1000x`), `recorder.py` may leave `queued_lus` capped or empty while `queued_count` remains accurate (`VERIFICATION.md:19`).

### 4.2 Edge Cases for `/orders` Continuous `sim_time` Timeline (`OrderTimelineResponse`)
1. **Null & Missing Stage Timestamps** (`sim_service.py:1624-1768`):
   - Pending stages (`status === 'PENDING'`) have `start_sim_time: null`, `end_sim_time: null`, `duration_s: null`.
   - `BLOCKED` stage (`stage === 'BLOCKED'`) always has `end_sim_time: null`, `duration_s: null`, and `start_sim_time: repacking_start_time || planned_start_time`. Earlier stages (`PLANNED`, `REPACKING`, `PICKING`) may also carry `status === 'BLOCKED'` with `end_sim_time: current_sim_time`.
   - Orders satisfied directly from Picking Reserve have `linked_rpo_count === 0` and **omit the `REPACKING` stage entirely** from `order.stages` (`sim_service.py:1663`).
   - `target_station_code`, `actual_start_time`, `actual_finish_time`, `repacking_*`, `picking_*`, `shipped_sim_time` can all be `null` before an order reaches those phases.
2. **Zero-Duration & Instantaneous Intervals**:
   - At `t = 0` or when `created_sim_time === planned_start_time === current_sim_time`, or `picking_end_time === shipped_sim_time`, `end_sim_time - start_sim_time === 0`. Timeline bars must enforce a minimum visible width (e.g., `minWidth: '4px'`) or milestone diamond/dot so active/completed instant transitions remain visible.
   - Active stages extend dynamically to `current_sim_time` (`sim_service.py:1630, 1679, 1711, 1742`).
3. **Continuous `sim_time` Domain, Current Playhead & Planned vs Actual Bounds**:
   - Notice `OrderTimelineItem` has `created_sim_time`, `planned_start_time`, `planned_finish_time`, and `latest_finish_time` (SLA deadline) in addition to `stages`.
   - The timeline's time domain `[minTime, maxTime]` may have `latest_finish_time` or `planned_finish_time` extending **beyond** `current_sim_time` (future due dates), or `current_sim_time` extending **beyond** `latest_finish_time` (overdue/late orders).
   - A vertical **`current_sim_time` playhead line** should render across the continuous time axis at `orderTimeline.current_sim_time` (clamped or included in `[minTime, maxTime]`), plus optional subtle SLA deadline markers (`latest_finish_time`) and planned window guides.
   - If `maxTime === minTime` (e.g., `sim_time === 0` and `0` orders or all timestamps equal `0`), guard `(maxTime - minTime) || 1` to avoid `NaN%` CSS positioning!
4. **No Historical `sim_time` Parameter on `/orders/timeline`**:
   - Unlike `GET /zones/{zone_id}`, `GET /orders/timeline` (`routes.py:319-345`, `sim_service.py:1407-1433`) does **not** accept a `sim_time` query param — it always reflects `state.sim_time` (`orderTimeline.current_sim_time`). If the user is in `REPLAY` mode (`replaySimTime !== null`), the UI can still show the `replaySimTime` indicator or clarify that order stages reflect the active simulation state up to `current_sim_time` (or draw a secondary replay cursor if desired).
5. **Zoom, Horizontal Pan/Scroll, Filtering & Large Order Batches**:
   - Default backend `limit` is `500` (max `5000`); if `total_orders > orders.length` (`filtered_orders_count > orders.length`), surface a load-more / limit notice or pagination control.
   - Stage filter chips (`ALL`, `PLANNED`, `REPACKING`, `PICKING`, `SHIPPING`, `SHIPPED`, `BLOCKED`) can filter via server query (`fetchOrderTimeline({ stage })`) or client-side; note that `counts_by_stage` in `OrderTimelineResponse` always represents **all** orders (`sim_service.py:1808-1820`), making it ideal for chip badges even when a filter is active!
   - Search by `pio_number` / `target_station_code` and zoom (`1x`, `2x`, `4x`, `Fit`) on the horizontal `sim_time` axis keep dense multi-hour timelines legible with sticky left-hand order labels (`pio_number`, stage/on-time pill, `cases_picked/cases_required`).
6. **Essential Info Discipline & `EntityInspector` Integration**:
   - Keep each PIO timeline row focused on essential fields (`pio_number`, `lifecycle_stage` / `status`, `total_cases_picked / total_cases_required`, `sku_count`, `target_station_code`, `is_on_time`, and the continuous `stages` bars).
   - Clicking a PIO row/bar triggers `selectEntity(order.pio_id, 'PIO')` so deep line-item (`PickingOrderLine`) and cubature details open in the `EntityInspector` drawer without cluttering the timeline rows.
   - Keep existing `data-testid="order-timeline-page"` and `data-testid="order-stage-chip-{STAGE}"` from `OrderTimelinePage.tsx:61, 124` so existing Phase 3 `App.test.tsx` tests continue to pass!

---

## 5. Unknowns / Items to Verify During Planning

- **Replay Timeline Component Visibility:** `ReplayTimeline.tsx` exists and is tested standalone (`ReplayTimeline.test.tsx`), while `App.test.tsx:219` explicitly asserts `replay-timeline-slot` is not rendered in `App`'s main viewport. Phase 4 does not need to re-mount `ReplayTimeline` unless requested, though `ZoneDetailPage` still forwards `replaySimTime` when `snapshot?.mode === 'REPLAY'`.
- **Stage `SHIPPING` Chip Count in Phase 3 Shell:** `OrderTimelinePage.tsx:12-38` defines 5 chips (`PLANNED`, `REPACKING`, `PICKING`, `SHIPPED`, `BLOCKED`) and omits `SHIPPING` (even though `counts_by_stage` includes `SHIPPING`, `sim_service.py:1813`). Phase 4 should decide whether to include a `SHIPPING` chip alongside `SHIPPED` (while keeping the existing `order-stage-chip-*` testids intact for `App.test.tsx:290-294`).
