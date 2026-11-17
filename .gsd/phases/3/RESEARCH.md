# Phase 3 Research — Frontend Routing, Simplified Overview & Multi-Lane Corridors

> **Milestone**: `v3.0` — Parallel Corridor Lanes, Simplified Zone Overview, Zone Detail Routes & Order Timeline
> **Phase**: `3` (Level 2 Discovery)
> **Scope**: Client-side routing + navigation, TypeScript contracts/API/store updates for Phase 2 backend additions, simplified overview `WarehouseMap`/`ZoneCard`, multi-lane `TransitCorridor`, and impacted Vitest tests.

---

## 1. Routing Setup, Vite Config, FastAPI Static Serving & App Shell

### Current File Inventory
- **`warehouse_sim/frontend/package.json`** (`package.json:1-35`):
  - Runtime dependencies (`package.json:15-20`): `lucide-react@^0.359.0`, `react@^18.3.1`, `react-dom@^18.3.1`, `zustand@^4.5.2`. **No router package (`react-router-dom`) is currently installed.**
  - Dev dependencies (`package.json:21-34`): `vitest@^1.4.0`, `@testing-library/react@^14.2.1`, `@testing-library/jest-dom@^6.4.2`, `jsdom@^24.0.0`, `typescript@^5.4.2`, `vite@^5.1.6`, `tailwindcss@^3.4.1`.
  - Verification scripts (`package.json:10-13`): `test` (`vitest run`), `verify` (`tsc --noEmit && vitest run && vite build`).
- **`warehouse_sim/frontend/vite.config.ts`** (`vite.config.ts:1-33`):
  - Uses `@vitejs/plugin-react` (`vite.config.ts:7`) and `@` alias to `./src` (`vite.config.ts:8-12`).
  - Dev server runs on port `3000` (`vite.config.ts:14`) and proxies `/api` (`http://127.0.0.1:8000`) and `/ws` (`ws://127.0.0.1:8000`, `ws: true`) (`vite.config.ts:15-25`).
  - Does not override `appType` or `base`, so Vite defaults to `appType: 'spa'` and `base: '/'` — meaning Vite dev (`vite`) and preview (`vite preview`) natively serve `index.html` for deep routes like `/zones/high-bay` and `/orders`.
- **`warehouse_sim/frontend/index.html`** (`index.html:1-13`):
  - Uses root-relative `/vite.svg` (`index.html:5`) and `/src/main.tsx` (`index.html:11`), which correctly resolves from root on nested routes as long as `base` stays `'/'`.
- **`warehouse_sim/frontend/src/main.tsx`** (`main.tsx:1-16`):
  - Mounts `<App />` inside `<React.StrictMode>` without a router provider (`main.tsx:12-16`).
- **`warehouse_sim/frontend/src/App.tsx`** (`App.tsx:1-124`):
  - Boots profile list and auto-loads `default_warehouse` (or first available profile) on mount (`App.tsx:19-45`).
  - Layout (`App.tsx:47-121`): `<ControlHeader />` on top, flex workspace containing `<main id="canvas-framing">` (loading spinner / error fallback / `<WarehouseMap />`, `App.tsx:55-105`), right-hand `<aside id="entity-inspector-slot">` (`w-96` when `selectedEntityId` set, `App.tsx:108-115`), and `<OrderGeneratorModal />` (`App.tsx:119`).
  - `ReplayTimeline` is intentionally **not** mounted in `App.tsx` (verified by `App.test.tsx:203-208`).
- **`warehouse_sim/frontend/src/components/ControlHeader.tsx`** (`ControlHeader.tsx:1-309`):
  - Renders single control strip (`ControlHeader.tsx:82-272`): Brand + Profile/State `<select>` (`ControlHeader.tsx:83-132`), `WS LIVE` / `RECONNECT` / `OFFLINE` status pill + speed selector (`1x`–`10,000x`) + Play/Pause/Step (`ControlHeader.tsx:134-239`), `Generate Orders` button + Sim Time + `SimulationRunStatus` badge (`ControlHeader.tsx:241-271`), plus reconnecting and error banners (`ControlHeader.tsx:274-304`).
  - Has **no** route navigation links yet.
- **`warehouse_sim/backend/main.py`** (`main.py:1-68`):
  - Registers `CORSMiddleware`, `api_router`, `ws_router`, and `/api/health` (`main.py:46-61`).
  - Does **not** mount any static files or serve `frontend/dist`; frontend runs via Vite dev server (`port 3000`) proxying `/api` and `/ws`.

### Recommendation for Routing
- **Install `react-router-dom`** (e.g. `^6.28.0`, compatible with React `^18.3.1` in `package.json:17`) rather than building a custom History API router:
  - Gives `<BrowserRouter>` in `main.tsx:12-16` and `<MemoryRouter initialEntries={[...]}>` in Vitest (`App.test.tsx`, `ControlHeader.test.tsx`, `WarehouseMap.test.tsx`), `<Routes>`/`<Route>` in `App.tsx`, `<NavLink>` active styling in `ControlHeader.tsx`, and `useNavigate()`/`<Link>` inside `WarehouseMap`/`ZoneCard`.
  - Keep `BrowserRouter` in `main.tsx` (outside `App`) so tests can wrap `<App />` in `<MemoryRouter>` cleanly without router-nesting errors.
- **Required Routes in `App.tsx`**:
  - `/` → Overview (`<WarehouseMap />`)
  - `/zones/high-bay` → Zone 1 detail placeholder/shell (Phase 4 full view)
  - `/zones/repacking` → Zone 2 detail placeholder/shell (Phase 4 full view)
  - `/zones/picking-reserve` → Zone 3 detail placeholder/shell (Phase 4 full view)
  - `/zones/picking` → Zone 4 detail placeholder/shell (Phase 4 full view)
  - `/zones/shipping-buffer` → Zone 5 detail placeholder/shell (Phase 4 full view)
  - `/orders` → Order Timeline placeholder/shell (Phase 4 full view)
  - `*` → Fallback/redirect to `/`
  - Note: Backend `get_zone_detail` (`sim_service.py:942-1024`) accepts all 5 slugs (`high-bay`, `repacking`, `picking-reserve`, `picking`, `shipping-buffer`) and maps them to canonical IDs (`ZONE_1_HIGH_BAY` .. `ZONE_5_SHIPPING_BUFFER`).
- **ControlHeader Navigation Bar**:
  - Add a compact navigation bar/tab strip in `ControlHeader.tsx` (e.g. secondary row inside `<header>` or nav tabs) linking to Overview (`/`), the 5 Zone detail routes (`/zones/high-bay`, `/zones/repacking`, `/zones/picking-reserve`, `/zones/picking`, `/zones/shipping-buffer`), and Order Timeline (`/orders`) using `<NavLink>`.
  - **Constraint check**: `ControlHeader.test.tsx:228` asserts `expect(screen.queryByTitle(/switch to/i)).not.toBeInTheDocument()` — do **not** put `"Switch to ..."` in nav link `title` attributes.
- **Vite / FastAPI Static Serving**:
  - No `vite.config.ts` change is required for Vite SPA fallback (`appType: 'spa'` and `base: '/'` are defaults).
  - No `backend/main.py` static serving exists currently; if production static serving from FastAPI is out of scope for Phase 3, leave `backend/main.py` untouched (note in unknowns if static serving from FastAPI is desired later).

---

## 2. TypeScript Contracts, API Client & Store Updates (Phase 2 Backend Alignment)

### `warehouse_sim/frontend/src/types/warehouse.ts`
Backend schemas in `warehouse_sim/src/simulation/recorder.py` and `warehouse_sim/backend/schemas.py` added the following fields and models missing from `warehouse.ts`:

1. **`InTransitLU`** (`warehouse.ts:82-102` vs `recorder.py:76-97`):
   - Add: `lane_index?: number | null;` (`recorder.py:97`, 0-indexed corridor lane index).
2. **`QueuedLU`** (NEW — missing from `warehouse.ts`, defined at `recorder.py:100-113`):
   - `tpo_id: string`
   - `tpo_number: string`
   - `related_order_number?: string | null`
   - `loading_aid_type: LoadingAidType`
   - `item_number: string`
   - `quantity_cases: number`
   - `source_zone: string`
   - `target_zone: string`
   - `priority: number`
   - `release_time: number`
3. **`CorridorTelemetry`** (`warehouse.ts:104-114` vs `recorder.py:115-140`):
   - Add:
     - `lane_count?: number | null;` (`recorder.py:127-131` — `n` for Corridor B, `m` for Corridor C, `null` for unconstrained Corridors A & D)
     - `queued_count?: number;` (`recorder.py:132-136`, backend default `0`)
     - `queued_lus?: QueuedLU[];` (`recorder.py:137-140`, backend default `[]`)
   - *Design note*: Typing `lane_count`, `queued_count`, `queued_lus`, and `lane_index` as optional (`?`) matches backend defaults (`default=None`, `default=0`, `default_factory=list`) and prevents breaking existing mock `WarehouseSnapshotPayload` fixtures across 8 test files while remaining strictly type-safe.
4. **Zone Detail & Order Timeline Types** (NEW — missing from `warehouse.ts`):
   - `OrderStatus` (`models.py:65-72`): `'PLANNED' | 'RELEASED' | 'WAITING_FOR_TRANSPORT' | 'IN_PROGRESS' | 'COMPLETED' | 'BLOCKED' | 'CANCELLED'`
   - `ZoneStationDetail` (`schemas.py:108-127`): `station_id`, `station_code`, `station_type`, `operator_type`, `status`, `is_busy`, `active_order_id?`, `active_order_number?`, `order_type?: 'RPO' | 'PIO' | null`, `current_lu_id?`, `current_lu_barcode?`, `progress_completed`, `progress_total`, `progress_pct`, `processing_time_per_unit_s?`, `staging_countdown_s?`, `order_details?: Record<string, unknown> | null`
   - `ZoneQueueSummary` (`schemas.py:130-138`): `corridor_id`, `direction`, `queued_count`, `active_transit_count`, `flow_rate_lus_per_min`, `queued_lus: QueuedLU[]`
   - `ZoneDetailResponse` (`schemas.py:141-157`): `profile_id`, `state_id`, `sim_time`, `sim_time_formatted`, `zone_id`, `zone_name`, `metrics: Record<string, unknown>`, `sku_breakdown: SKUBreakdownItem[]`, `stationary_lus: StationaryLUSummary[]`, `total_lus_count: number`, `stations: ZoneStationDetail[]`, `inbound_queues: ZoneQueueSummary[]`, `outbound_queues: ZoneQueueSummary[]`, `extra: Record<string, unknown>`
   - `OrderLifecycleStage` (`schemas.py:163,176`): `'PLANNED' | 'REPACKING' | 'PICKING' | 'SHIPPING' | 'SHIPPED' | 'BLOCKED'`
   - `OrderStageStatus` (`schemas.py:164`): `'PENDING' | 'ACTIVE' | 'COMPLETED' | 'BLOCKED'`
   - `OrderTimelineStage` (`schemas.py:160-167`): `stage: OrderLifecycleStage`, `status: OrderStageStatus`, `start_sim_time?`, `end_sim_time?`, `duration_s?`
   - `OrderTimelineItem` (`schemas.py:170-194`): `pio_id`, `pio_number`, `status: OrderStatus`, `lifecycle_stage: OrderLifecycleStage`, `total_cases_required`, `total_cases_picked`, `sku_count`, `target_station_code?`, `created_sim_time`, `planned_start_time`, `planned_finish_time`, `latest_finish_time`, `actual_start_time?`, `actual_finish_time?`, `repacking_start_time?`, `repacking_end_time?`, `picking_start_time?`, `picking_end_time?`, `shipped_sim_time?`, `is_on_time?`, `linked_rpo_count: number`, `stages: OrderTimelineStage[]`
   - `OrderTimelineResponse` (`schemas.py:197-206`): `profile_id`, `state_id`, `current_sim_time`, `total_orders`, `filtered_orders_count`, `counts_by_stage: Record<string, number>`, `orders: OrderTimelineItem[]`

### `warehouse_sim/frontend/src/services/api.ts`
- Add `getZoneDetail(profileId, zoneId, options?: { simTime?: number; stateId?: string }): Promise<ZoneDetailResponse>` targeting `GET /simulation/${encodeURIComponent(profileId)}/zones/${encodeURIComponent(zoneId)}` (`routes.py:278-312`).
- Add `getOrderTimeline(profileId, options?: { stateId?: string; status?: string; stage?: string; limit?: number; offset?: number }): Promise<OrderTimelineResponse>` targeting `GET /simulation/${encodeURIComponent(profileId)}/orders/timeline` (`routes.py:315-345`).
- Export both on `api` (`api.ts:217-226`).

### `warehouse_sim/frontend/src/store/useSimStore.ts`
- Add optional state & actions so Phase 3 placeholder shells and Phase 4 pages can fetch cleanly via Zustand (`useSimStore.ts:22-92, 427-443`):
  - State: `zoneDetail: ZoneDetailResponse | null`, `isLoadingZoneDetail: boolean`, `orderTimeline: OrderTimelineResponse | null`, `isLoadingOrderTimeline: boolean`.
  - Actions: `fetchZoneDetail(zoneId: string, simTime?: number): Promise<void>`, `fetchOrderTimeline(filters?: { status?: string; stage?: string; limit?: number; offset?: number }): Promise<void>`.
  - Clear `zoneDetail` and `orderTimeline` on `reset()` and `loadProfile()`.

---

## 3. Simplified Overview (`WarehouseMap.tsx` & `ZoneCard.tsx`)

### Current Rendering & Elements to Remove from Overview
`WarehouseMap.tsx:627-715` renders 5 `<foreignObject>` containers (`zone-container-ZONE_1_HIGH_BAY` through `zone-container-ZONE_5_SHIPPING_BUFFER`), each rendering `<ZoneCard>`.

| Zone | Component / Lines | Elements to REMOVE in Overview | Concise Summary to PRESERVE / SHOW | Target Route |
|------|-------------------|--------------------------------|------------------------------------|--------------|
| **Zone 1: High Bay** | `HighBayZoneView` (`ZoneCard.tsx:193-321`) | SKU Breakdown table (`ZoneCard.tsx:244-298`: per-SKU rows, ABC badges, pallet/case counts); Sample LUs grid (`ZoneCard.tsx:300-318`: `<PalletMiniToken>` elements) | `ZONE 1` / `HIGH BAY RESERVE`, `total_pallets`, `total_cases`, `full_pallets_count`, `partial_pallets_count`, aggregate SKU count (`sku_breakdown.length` as count only) + navigate CTA | `/zones/high-bay` |
| **Zone 2: Repacking** | `RepackingZoneView` (`ZoneCard.tsx:327-440`) | Individual station cards (`ZoneCard.tsx:355-437`: `repack-station-*`, `station_code`, `<OperatorBadge>` per station, `<StatusPill>` per station, RPO order link, Pallet barcode link, per-station layer progress bar) | `ZONE 2` / `REPACKING STATIONS`, total station count, aggregated counts (e.g., busy/idle/waiting/blocked counts, robot vs worker count summary, active RPO count, aggregate layer progress %) + navigate CTA | `/zones/repacking` |
| **Zone 3: SCP Reserve** | `SCPReserveZoneView` (`ZoneCard.tsx:446-565`) | Sample Trays grid (`ZoneCard.tsx:542-562`: `<TrayMiniToken>` elements) | `ZONE 3` / `SCP RESERVE`, health badge (`EMERALD`/`AMBER`/`CRIMSON`) & border theme, Tray Capacity (`current_trays / max_trays`, `utilization_pct`, `inbound_reserved_trays`), Hours of Supply (`hours_of_supply` vs `target`), optional distinct SKU count + navigate CTA | `/zones/picking-reserve` |
| **Zone 4: Picking** | `PickingZoneView` (`ZoneCard.tsx:571-685`) | Individual station cards (`ZoneCard.tsx:599-682`: `pick-station-*`, `station_code`, `<OperatorBadge>`, `<StatusPill>`, PIO order link, per-station `staging_countdown_s`, per-station case progress bar) | `ZONE 4` / `PICKING STATIONS`, total station count, aggregated counts (active/idle/blocked counts, active PIO count, aggregate case progress %, earliest staging countdown summary if active) + navigate CTA | `/zones/picking` |
| **Zone 5: Shipping** | `ShippingBufferZoneView` (`ZoneCard.tsx:691-774`) | Outbound Pallets grid (`ZoneCard.tsx:753-771`: `<PalletMiniToken>` elements) | `ZONE 5` / `SHIPPING BUFFER`, `completed_pallets_count`, `total_cases_shipped`, `on_time_pct` SLA gauge + navigate CTA | `/zones/shipping-buffer` |

### Important Implementation Notes for `ZoneCard.tsx` & `WarehouseMap.tsx`
- **Preserve shared exports**: `TransitCorridor.tsx:6` imports `getSkuDotColor` from `./ZoneCard`. Phase 4 detail views will reuse `PalletMiniToken`, `TrayMiniToken`, `OperatorBadge`, `StatusPill`, `formatCountdown`, and `getSkuDotColor` (`ZoneCard.tsx:48-187`). Keep them exported from `ZoneCard.tsx` (or re-export from a shared module).
- **Click-to-Navigate integration**:
  - `WarehouseMap.tsx` can pass `onNavigateZone={(route) => navigate(route)}` (or `ZoneCard` can accept optional `onNavigateZone?: (route: string) => void` alongside `onSelectEntity` or `<Link>`).
  - Note: Inside `ZoneCard`, clicking the zone card / "View Details →" button should navigate to the zone detail route (`/zones/high-bay`, etc.). Be mindful of whether clicking the card navigates vs opens `EntityInspector` (`onSelectEntity?.('ZONE_...', 'ZONE')`): in simplified overview, clicking the ZoneCard (or its header/CTA) should navigate to the 5 zone detail routes per the Phase 3 goal ("click-to-navigate to the zone's detail route"). If `EntityInspector` zone-level selection is still desired on overview, a small separate info icon button or keeping `EntityInspector` on the detail route avoids click conflicts.

---

## 4. Multi-Lane `TransitCorridor.tsx` & `WarehouseMap.tsx` Layout

### Current Coordinates & Telemetry Shape
- **`WarehouseMap.tsx`**:
  - Canvas `viewBox="0 0 2188 700"` (`TOTAL_WIDTH = 2188`, `MAP_LAYOUT.canvasHeight = 700`, `zoneY = 40`, `zoneHeight = 620`, `WarehouseMap.tsx:11-39, 522-528`).
  - Corridor X/Y coordinates (`WarehouseMap.tsx:48-159`):
    - `corridorA`: `startX: 304, endX: 464`, `forwardY: 200`, `returnY: 480`
    - `corridorB`: `startX: 804, endX: 964`, `y: 340`
    - `corridorC`: `startX: 1244, endX: 1404`, `y: 340`
    - `corridorD`: `startX: 1744, endX: 1904`, `y: 340`
  - Fallback corridor objects (`WarehouseMap.tsx:380-448`) currently omit `lane_count`, `queued_count`, `queued_lus`; update them to include `queued_count: 0, queued_lus: []` and sensible `lane_count` (`null` for A/D, fallback `snapshot.repacking_stations.length || 1` for B, `snapshot.picking_stations.length || 1` for C if omitted).
- **Real profile lane counts**:
  - `default_warehouse.yaml:18-28,38`: Corridor B `n = 2 + 1 = 3` lanes; Corridor C `m = 2` lanes.
  - `high_throughput_warehouse.yaml:18-29,38`: Corridor B `n = 8 + 3 = 11` lanes; Corridor C `m = 10` lanes.
- **`TransitCorridor.tsx`** (`TransitCorridor.tsx:36-268`):
  - Currently draws a single track of `strokeWidth="28"` (`TransitCorridor.tsx:61-70`) with rails at `startY ± 14` (`TransitCorridor.tsx:73-88`), label at `midY - 18` (`TransitCorridor.tsx:117-125`), high-speed pill at `midY - 14` (`TransitCorridor.tsx:129-142`), and positions every `InTransitLU` at `currentY = startY + progress * (endY - startY)` (`TransitCorridor.tsx:159-160`).

### Required Layout & Coordinate Adjustments
1. **Preserve `2188 x 700` `viewBox` via Adaptive Vertical Lane Pitch**:
   - `WarehouseMap.test.tsx:288-290, 398-400` explicitly assert `viewBox="0 0 2188 700"`, `width="2188"`, `height="700"`.
   - Because `zoneHeight = 620` (`y = 40..660`) and corridors are centered at `y = 340`, up to ~`480px–520px` of vertical height is available around `y = 340` without expanding `canvasHeight`.
   - For `laneCount = corridor.lane_count ?? 1`:
     - If `laneCount <= 1`: keep existing single-track geometry (`trackWidth = 28`, `laneY = startY`) so Corridors A & D and legacy single-lane tests render identically (`data-y="200"` etc.).
     - If `laneCount > 1`: compute vertical pitch `pitch = Math.min(26, 480 / Math.max(1, laneCount - 1))` (for `n=3`: `26px`, span `52px`; for `n=11`: `26px`, span `260px` → `y` in `[210, 470]`; for `n=25`: `20px`, span `480px` → `y` in `[100, 580]`). Track stroke width per lane scales cleanly: `laneTrackWidth = Math.min(18, Math.max(8, pitch - 4))`.
     - Lane `i` (`0 <= i < laneCount`) center Y: `laneCenterY(i) = startY + (i - (laneCount - 1) / 2) * pitch`.
2. **Label, Empty State & Queue Badge Positioning**:
   - In multi-lane mode, `midY - 18` would collide with upper tracks. Place `corridor-label` above the top-most track (`topLaneY - laneTrackWidth / 2 - 12`).
   - Place `corridor-empty-state` (`0 in transit`) in a readable pill or centered at `midY` above tracks, and `high-speed-flow-pill` centered at `midY` (`z`-last in SVG so it paints cleanly over the cyan tracks).
   - Render a queued indicator (e.g. `data-testid="corridor-queue-badge"`) below the bottom-most track (`bottomLaneY + laneTrackWidth / 2 + 8`) showing `Queued: {queued_count}` when `queued_count > 0` (highlighted in amber/red when lanes are saturated), plus a subtle lane count tag (e.g. `{laneCount} lanes`).
3. **Lane-Positioned In-Transit LUs**:
   - Use `lu.lane_index` (0-indexed from `recorder.py:97`):
     - When `laneCount > 1`: resolve `resolvedLane = lu.lane_index !== null && lu.lane_index !== undefined ? Math.max(0, Math.min(laneCount - 1, lu.lane_index)) : idx % laneCount`, and set `currentY = laneCenterY(resolvedLane) + progress * (endY - startY)`.
     - Expose `data-lane-index={lu.lane_index ?? ''}` on the wrapper/token for deterministic Vitest assertions.
   - In high-speed mode (`speedMultiplier >= 1000 || corridor.high_speed_aggregated_mode`): render all `n` / `m` parallel tracks with animated cyan dashed streams (`data-testid="high-speed-conveyor-stream"`), render `high-speed-flow-pill` (including queued count if `queued_count > 0`), and suppress individual LU tokens.

---

## 5. Impacted Vitest Test Files

Note: `node_modules` is not currently installed in this git worktree (`npm ci` / `npm install` will be needed before running `vitest`).

| Test File | Impact Level | Exact Existing Assertions Affected | Required Updates |
|-----------|--------------|-----------------------------------|------------------|
| `src/components/__tests__/ZoneCard.test.tsx` | **High (Breaking)** | `Zone 1` (`210-250`) asserts `sku-abc-SKU-001`, `50p`, `pallet-token-lu-pallet-1`, `L:2`, LU click; `Zone 2` (`253-340`) asserts `RS-ROBOT-01`, `operator-badge-robot`, `status-pill-REPACKING`, `RPO-1001`, `PAL-101`, `Layers: 3/4`, `RS-ROBOT-99`; `Zone 3` (`381-400`) asserts `tray-token-tray-1` click; `Zone 4` (`404-437`) asserts `PS-PICK-01`, `PIO-5001`, `staging-countdown-PS-PICK-01`, `Cases: 18/20`; `Zone 5` (`440-464`) asserts `pallet-token-out-pal-1` click. | Rewrite zone tests to assert simplified operational summaries (counts, health badges, utilization/SLA gauges, aggregate station counts) and absence of individual SKU/Pallet/Tray/Worker/Robot tokens, plus click-to-navigate callback/link to `/zones/*`. Keep `formatCountdown` & `getSkuDotColor` unit tests (`495-512`). |
| `src/components/__tests__/WarehouseMap.test.tsx` | **Medium (Breaking)** | Line `378-390` (`dispatches selectEntity when a station card is clicked`) queries `repack-station-RS-ROBOT-01` and `button` `RS-ROBOT-01`. Also renders `<WarehouseMap />` without `<MemoryRouter>`. | Replace station-card click test with zone click-to-navigate test; wrap `<WarehouseMap />` in `<MemoryRouter>` if `WarehouseMap`/`ZoneCard` uses `react-router-dom` hooks/links; add multi-lane Corridor B/C & queue indicator coverage. Keep `2188x700` viewBox test (`282-332`) & `hud-in-transit-count` (`354`). |
| `src/components/__tests__/ControlHeader.test.tsx` | **Medium (Router Context)** | All 10 `render(<ControlHeader />)` calls (`147-260`) lack `<MemoryRouter>`. Line `228` forbids `title` matching `/switch to/i`. | Wrap renders in `<MemoryRouter>`; add tests for Overview, 5 Zone links, and Orders nav links + active route styling; ensure no `title` matches `/switch to/i`. |
| `src/__tests__/App.test.tsx` | **Medium (Router Context + New Routes)** | All 6 `render(<App />)` calls (`140-215`) render `<App />` directly. | Put `<BrowserRouter>` in `main.tsx` and wrap `<App />` in `<MemoryRouter>` in `App.test.tsx`; add route tests verifying `/`, all 5 `/zones/*` routes, `/orders`, and unknown-route fallback. |
| `src/components/__tests__/TransitCorridor.test.tsx` | **Low (Additive)** | Existing 5 tests (`84-212`) use single-lane `mockCorridorWithLUs`, `mockEmptyCorridor`, and `mockHighSpeedCorridor` (`CORRIDOR_B` with no `lane_count`). | Keep existing 5 tests passing via `lane_count ?? 1` fallback; add tests for multi-lane (`lane_count: 3` and `10`), `lane_index` Y positioning, `queued_count` badge, and multi-lane high-speed mode. |
| `src/types/__tests__/warehouse.test.ts` | **Low (Additive)** | Tests existing `WarehouseSnapshotPayload`, `TimelineResponse`, etc. | Existing tests remain valid if new `CorridorTelemetry`/`InTransitLU` fields are optional; add type-check fixtures for `lane_count`, `queued_count`, `QueuedLU`, `ZoneDetailResponse`, `OrderTimelineResponse`. |
| `src/services/__tests__/api.test.ts` | **Low (Additive)** | Tests existing REST functions (`134-368`). | Add unit tests for `getZoneDetail` and `getOrderTimeline` (URL encoding + query params). |
| `src/store/__tests__/useSimStore.test.ts` | **Low (Additive)** | Tests existing store actions (`169-443`). | Add unit tests for `fetchZoneDetail` and `fetchOrderTimeline` if added to `useSimStore`. |
| `ReplayTimeline.test.tsx`, `EntityInspector.test.tsx`, `OrderGeneratorModal.test.tsx`, `websocket.test.ts` | **None / Minimal** | Do not depend on `ZoneCard`, `TransitCorridor`, `ControlHeader`, or routing; `ReplayTimeline.test.tsx:56` casts `CORRIDOR_B: {} as any`. | Unaffected if new `CorridorTelemetry` / `InTransitLU` fields are optional (`?`). |

---

## Unknowns / Open Decisions for Planning
- **`node_modules` installation & npm registry access**: `warehouse_sim/frontend/node_modules` is not present in this git worktree; installing `react-router-dom` and running `vitest`/`vite build` requires `npm install` (network access or local cache).
- **Production static serving in FastAPI**: `warehouse_sim/backend/main.py` does not currently serve `frontend/dist`. Whether Phase 3 leaves serving to Vite (`port 3000`) or also adds FastAPI static/SPA fallback should be confirmed by the planner (roadmap targets Vite SPA + client-side routing).
- **Overview Zone Click Behavior**: In `ZoneCard.tsx`, clicking the Zone 1/3/5 header previously called `onSelectEntity?.('ZONE_...', 'ZONE')` for `EntityInspector`. Confirm whether clicking a ZoneCard in Overview exclusively navigates to `/zones/...` (with `EntityInspector` for zones available on the detail route) or keeps a separate inspect button.
