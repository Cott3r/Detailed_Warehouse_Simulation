---
phase: 3
plan: 02
wave: 2
depends_on:
  - "01"
files_modified:
  - warehouse_sim/frontend/src/constants/routes.ts
  - warehouse_sim/frontend/src/main.tsx
  - warehouse_sim/frontend/src/pages/ZoneDetailPage.tsx
  - warehouse_sim/frontend/src/pages/OrderTimelinePage.tsx
  - warehouse_sim/frontend/src/components/ControlHeader.tsx
  - warehouse_sim/frontend/src/App.tsx
  - warehouse_sim/frontend/src/components/__tests__/ControlHeader.test.tsx
  - warehouse_sim/frontend/src/__tests__/App.test.tsx
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "Client-side routing handles / (Overview), /zones/high-bay, /zones/repacking, /zones/picking-reserve, /zones/picking, /zones/shipping-buffer, /orders (Order Timeline), and * fallback to /."
    - "ControlHeader displays top-level NavLink navigation across Overview, all 5 Zones, and Order Timeline with active route highlighting and without violating existing ControlHeader constraints."
    - "All 5 Zone Detail routes and /orders render clean shell views connected to useSimStore and ready for Phase 4 full implementations, while EntityInspector and OrderGeneratorModal stay accessible across routes."
    - "BrowserRouter wraps App in main.tsx while App.tsx exports Router-agnostic <Routes>, allowing Vitest tests to mount App inside MemoryRouter."
  artifacts:
    - "warehouse_sim/frontend/src/constants/routes.ts"
    - "warehouse_sim/frontend/src/main.tsx"
    - "warehouse_sim/frontend/src/pages/ZoneDetailPage.tsx"
    - "warehouse_sim/frontend/src/pages/OrderTimelinePage.tsx"
    - "warehouse_sim/frontend/src/components/ControlHeader.tsx"
    - "warehouse_sim/frontend/src/App.tsx"
    - "warehouse_sim/frontend/src/components/__tests__/ControlHeader.test.tsx"
    - "warehouse_sim/frontend/src/__tests__/App.test.tsx"
---

# Plan 3.02: Client-Side Routing, ControlHeader Navigation & Route Shell Views

## Objective
Wire React Router v6 client-side routing between `/` (Overview), the 5 dedicated Zone Detail routes (`/zones/high-bay`, `/zones/repacking`, `/zones/picking-reserve`, `/zones/picking`, `/zones/shipping-buffer`), and `/orders` (Order Timeline), add top-level navigation in `ControlHeader.tsx`, and create clean shell views ready for Phase 4 full implementations.

## Context
Load these files for context:
- [.gsd/SPEC.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/SPEC.md)
- [.gsd/ROADMAP.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/ROADMAP.md)
- [.gsd/phases/3/RESEARCH.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/phases/3/RESEARCH.md)
- [warehouse_sim/frontend/src/types/warehouse.ts](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/frontend/src/types/warehouse.ts)
- [warehouse_sim/frontend/src/main.tsx](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/frontend/src/main.tsx)
- [warehouse_sim/frontend/src/App.tsx](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/frontend/src/App.tsx)
- [warehouse_sim/frontend/src/components/ControlHeader.tsx](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/frontend/src/components/ControlHeader.tsx)
- [warehouse_sim/frontend/src/__tests__/App.test.tsx](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/frontend/src/__tests__/App.test.tsx)
- [warehouse_sim/frontend/src/components/__tests__/ControlHeader.test.tsx](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/frontend/src/components/__tests__/ControlHeader.test.tsx)

## Tasks

<task type="auto">
  <name>Create shared zone route constants, mount BrowserRouter in main.tsx, and create Zone/Order shell pages</name>
  <files>
    warehouse_sim/frontend/src/constants/routes.ts
    warehouse_sim/frontend/src/main.tsx
    warehouse_sim/frontend/src/pages/ZoneDetailPage.tsx
    warehouse_sim/frontend/src/pages/OrderTimelinePage.tsx
  </files>
  <action>
    1. Create `warehouse_sim/frontend/src/constants/routes.ts`:
       - Export `ZoneRouteMeta` interface (`slug: ZoneSlug`, `zoneId: CanonicalZoneId`, `path: string`, `shortLabel: string`, `label: string`, `zoneNumber: number`).
       - Export `ZONE_ROUTES: ZoneRouteMeta[]` covering all 5 zones:
         - `high-bay` -> `ZONE_1_HIGH_BAY` (`/zones/high-bay`, `Z1 High Bay`, `High Bay Reserve`, `zoneNumber: 1`)
         - `repacking` -> `ZONE_2_REPACKING` (`/zones/repacking`, `Z2 Repacking`, `Repacking Stations`, `zoneNumber: 2`)
         - `picking-reserve` -> `ZONE_3_SCP_RESERVE` (`/zones/picking-reserve`, `Z3 Picking Reserve`, `Picking Reserve`, `zoneNumber: 3`)
         - `picking` -> `ZONE_4_PICKING` (`/zones/picking`, `Z4 Picking`, `Picking Stations`, `zoneNumber: 4`)
         - `shipping-buffer` -> `ZONE_5_SHIPPING_BUFFER` (`/zones/shipping-buffer`, `Z5 Shipping`, `Shipping Buffer`, `zoneNumber: 5`)
       - Export `ORDER_TIMELINE_PATH = '/orders'`.
       - Export `getZoneRouteMetaByType(zoneType: string): ZoneRouteMeta` (mapping `'HIGH_BAY' | 'ZONE_1' | 'ZONE_1_HIGH_BAY'`, `'REPACKING' | 'ZONE_2' | 'ZONE_2_REPACKING'`, `'SCP_RESERVE' | 'ZONE_3' | 'ZONE_3_SCP_RESERVE'`, `'PICKING' | 'ZONE_4' | 'ZONE_4_PICKING'`, `'SHIPPING_BUFFER' | 'ZONE_5' | 'ZONE_5_SHIPPING_BUFFER'`), `getZoneRouteByType(zoneType: string): string` (returning `getZoneRouteMetaByType(zoneType).path`), and `getZoneMetaBySlug(slug: ZoneSlug): ZoneRouteMeta`.
    2. In `warehouse_sim/frontend/src/main.tsx`:
       - Import `BrowserRouter` from `react-router-dom` and wrap `<App />` inside `<BrowserRouter>` inside `<React.StrictMode>`.
       - AVOID: Placing `<BrowserRouter>` inside `App.tsx`, because Vitest tests wrap `<App />` in `<MemoryRouter>` and nested routers throw a runtime error.
    3. Create `warehouse_sim/frontend/src/pages/ZoneDetailPage.tsx`:
       - Accept `{ zoneSlug: ZoneSlug }`.
       - Resolve `meta = getZoneMetaBySlug(zoneSlug)`.
       - Read `snapshot`, `activeProfileId`, `zoneDetail`, `isLoadingZoneDetail`, `fetchZoneDetail` from `useSimStore()`.
       - Use `useEffect` to trigger `void fetchZoneDetail?.(meta.zoneId, snapshot?.mode === 'REPLAY' ? snapshot.sim_time : undefined)` when `activeProfileId` and `meta.zoneId` are present.
       - Render clean dark-industrial shell container (`data-testid="zone-detail-page"` and `data-testid={`zone-detail-${zoneSlug}`}`):
         - Top bar with `<Link to="/" ...>← Back to Overview</Link>`, `Zone {meta.zoneNumber}: {meta.label}`, `meta.zoneId` badge, and current sim time (`zoneDetail?.sim_time_formatted ?? snapshot?.sim_time_formatted ?? '00:00:00'`).
         - Quick status summary panel showing loaded `zoneDetail` count metrics (`total_lus_count`, `stations.length`, `sku_breakdown.length`) when fetched, or fallback summary from `snapshot`, plus clean placeholder notice indicating full individual SKU/Pallet/Tray/Worker/Robot/Station inspection arrives in Phase 4.
    4. Create `warehouse_sim/frontend/src/pages/OrderTimelinePage.tsx`:
       - Read `snapshot`, `activeProfileId`, `orderTimeline`, `isLoadingOrderTimeline`, `fetchOrderTimeline` from `useSimStore()`.
       - Use `useEffect` to call `void fetchOrderTimeline?.()` when `activeProfileId` is present.
       - Render clean dark-industrial shell container (`data-testid="order-timeline-page"`):
         - Top bar with `<Link to="/" ...>← Back to Overview</Link>`, title `Order Processing Timeline`, `sim_time_formatted`, and total order count (`orderTimeline?.total_orders ?? 0`).
         - Stage pipeline summary chips (`Planned`, `Repacking/Stock Prep`, `Picking`, `Shipped`, `Blocked`) showing counts from `orderTimeline?.counts_by_stage` when present, plus clean placeholder notice indicating the full continuous `sim_time` timeline arrives in Phase 4.
  </action>
  <verify>
    npm --prefix warehouse_sim/frontend exec tsc -- --noEmit
  </verify>
  <done>
    `routes.ts`, `main.tsx`, `ZoneDetailPage.tsx`, and `OrderTimelinePage.tsx` exist and compile cleanly with `tsc --noEmit`.
  </done>
</task>

<task type="auto">
  <name>Add primary route navigation to ControlHeader.tsx and configure Routes in App.tsx</name>
  <files>
    warehouse_sim/frontend/src/components/ControlHeader.tsx
    warehouse_sim/frontend/src/App.tsx
  </files>
  <action>
    1. In `warehouse_sim/frontend/src/components/ControlHeader.tsx`:
       - Import `NavLink` from `react-router-dom`, `LayoutGrid` and `GanttChart` (or `ListOrdered`) from `lucide-react`, and `ZONE_ROUTES`, `ORDER_TIMELINE_PATH` from `../constants/routes`.
       - Add a secondary compact navigation strip (`<nav aria-label="Primary Navigation" data-testid="primary-nav" className="px-4 py-1.5 border-t border-slate-800/80 bg-slate-950/60 flex flex-wrap items-center gap-1.5">`) directly below the Main Control Strip and above the reconnect/error banners.
       - Include `<NavLink to="/" end ...>Overview</NavLink>`, `<NavLink>` entries for all 5 `ZONE_ROUTES` (`to={zone.path}` rendering `zone.shortLabel`), and `<NavLink to={ORDER_TIMELINE_PATH} ...>Order Timeline</NavLink>`.
       - Style active links using `({ isActive }) => ...` (`bg-sky-600/20 text-sky-300 border-sky-500/60 font-semibold` vs `text-slate-400 hover:text-slate-200 hover:bg-slate-800/70 border-transparent`).
       - AVOID: Using `"Switch to ..."` anywhere in `title` attributes (`ControlHeader.test.tsx:228` asserts `queryByTitle(/switch to/i)` is absent) and avoid adding any `Save State` controls (`ControlHeader.test.tsx:249`).
    2. In `warehouse_sim/frontend/src/App.tsx`:
       - Import `Routes`, `Route`, `Navigate` from `react-router-dom`.
       - Import `ZoneDetailPage` from `./pages/ZoneDetailPage`, `OrderTimelinePage` from `./pages/OrderTimelinePage`, and `ZONE_ROUTES`, `ORDER_TIMELINE_PATH` from `./constants/routes`.
       - Keep `<ControlHeader />`, the `snapshot === null` loading/error fallback inside `<main id="canvas-framing">`, `<aside id="entity-inspector-slot">`, and `<OrderGeneratorModal />` intact.
       - Replace the bare `<WarehouseMap />` inside the loaded branch of `<main id="canvas-framing">` with:
         ```tsx
         <Routes>
           <Route path="/" element={<WarehouseMap />} />
           {ZONE_ROUTES.map((zone) => (
             <Route
               key={zone.slug}
               path={zone.path}
               element={<ZoneDetailPage zoneSlug={zone.slug} />}
             />
           ))}
           <Route path={ORDER_TIMELINE_PATH} element={<OrderTimelinePage />} />
           <Route path="*" element={<Navigate to="/" replace />} />
         </Routes>
         ```
  </action>
  <verify>
    npm --prefix warehouse_sim/frontend exec tsc -- --noEmit
  </verify>
  <done>
    `ControlHeader` renders primary `<NavLink>` navigation for Overview, 5 Zones, and Order Timeline; `App.tsx` renders `<Routes>` for all 7 routes plus `*` fallback; `tsc --noEmit` exits 0.
  </done>
</task>

<task type="auto">
  <name>Update ControlHeader.test.tsx and App.test.tsx with router context and route navigation tests</name>
  <files>
    warehouse_sim/frontend/src/components/__tests__/ControlHeader.test.tsx
    warehouse_sim/frontend/src/__tests__/App.test.tsx
  </files>
  <action>
    1. In `warehouse_sim/frontend/src/components/__tests__/ControlHeader.test.tsx`:
       - Import `MemoryRouter` from `react-router-dom`.
       - Wrap all existing 10 `<ControlHeader />` renders in `<MemoryRouter>` (e.g., via a `renderHeader(initialEntries = ['/'])` helper).
       - Add tests verifying:
         - Primary nav renders `Overview` (`/`), all 5 zone links (`/zones/high-bay`, `/zones/repacking`, `/zones/picking-reserve`, `/zones/picking`, `/zones/shipping-buffer`), and `Order Timeline` (`/orders`).
         - Active route styling highlights `Z2 Repacking` on `/zones/repacking` while `Overview` is inactive (`aria-current="page"` on active `NavLink` only).
         - Existing `queryByTitle(/switch to/i)` and `Save State` absence assertions still pass.
    2. In `warehouse_sim/frontend/src/__tests__/App.test.tsx`:
       - Import `MemoryRouter` from `react-router-dom`.
       - In `beforeEach`, include mocked `fetchZoneDetail: vi.fn().mockResolvedValue(undefined)` and `fetchOrderTimeline: vi.fn().mockResolvedValue(undefined)` in `useSimStore.setState(...)`.
       - Wrap all existing `<App />` renders in `<MemoryRouter>` (via `renderApp(initialEntries = ['/'])`).
       - Add route coverage tests:
         - `/` renders `warehouse-map-canvas`
         - All 5 zone routes (`/zones/high-bay`, `/zones/repacking`, `/zones/picking-reserve`, `/zones/picking`, `/zones/shipping-buffer`) render their respective `zone-detail-{slug}` shell
         - `/orders` renders `order-timeline-page`
         - Unknown route `/unknown-route` redirects to `/` (`warehouse-map-canvas`)
         - Clicking `Order Timeline` link in `ControlHeader` transitions from `/` to `order-timeline-page`, and clicking `← Back to Overview` returns to `warehouse-map-canvas`.
    3. Run full verification (`tsc --noEmit && vitest run && vite build`).
  </action>
  <verify>
    npm --prefix warehouse_sim/frontend run verify
  </verify>
  <done>
    All tests in `ControlHeader.test.tsx`, `App.test.tsx`, and the complete frontend suite + TypeScript check + Vite build pass cleanly.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `BrowserRouter` wraps `<App />` in `main.tsx`; `App.tsx` defines `<Routes>` for `/`, all 5 `/zones/*` slugs, `/orders`, and `*` fallback.
- [ ] `ControlHeader.tsx` renders `<NavLink>` navigation across Overview, 5 Zones, and Order Timeline with active styling and no `Switch to` title attributes.
- [ ] `ZoneDetailPage.tsx` and `OrderTimelinePage.tsx` render clean shell views wired to `useSimStore` and back-to-overview navigation.
- [ ] `npm --prefix warehouse_sim/frontend run verify` passes with zero errors.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in tests or build
