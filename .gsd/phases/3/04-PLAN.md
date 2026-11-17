---
phase: 3
plan: 04
wave: 3
depends_on:
  - "02"
  - "03"
files_modified:
  - warehouse_sim/frontend/src/components/ZoneCard.tsx
  - warehouse_sim/frontend/src/components/WarehouseMap.tsx
  - warehouse_sim/frontend/src/components/__tests__/ZoneCard.test.tsx
  - warehouse_sim/frontend/src/components/__tests__/WarehouseMap.test.tsx
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "Overview ZoneCards remove all individual SKU rows, Pallet tokens, Tray tokens, Worker/Robot individual station listings, and individual order links, displaying concise live operational summaries instead."
    - "Shared subcomponents and helpers (getSkuDotColor, OperatorBadge, StatusPill, PalletMiniToken, TrayMiniToken, formatCountdown) remain exported from ZoneCard.tsx for TransitCorridor and Phase 4 Zone Detail views."
    - "Clicking any ZoneCard on the Overview navigates to its dedicated /zones/{slug} detail route (/zones/high-bay, /zones/repacking, /zones/picking-reserve, /zones/picking, /zones/shipping-buffer)."
    - "WarehouseMap preserves its 2188x700 SVG viewBox, wires multi-lane Corridor B/C fallbacks and queue telemetry, and passes tsc --noEmit, Vitest, and Vite production build."
  artifacts:
    - "warehouse_sim/frontend/src/components/ZoneCard.tsx"
    - "warehouse_sim/frontend/src/components/WarehouseMap.tsx"
    - "warehouse_sim/frontend/src/components/__tests__/ZoneCard.test.tsx"
    - "warehouse_sim/frontend/src/components/__tests__/WarehouseMap.test.tsx"
---

# Plan 3.04: Simplified Overview (ZoneCard & WarehouseMap) & Full Verification

## Objective
Simplify all 5 Overview `ZoneCard` views to show concise live operational summaries (removing all individual SKU, Pallet, Tray, Worker, and Robot listings/tokens while preserving shared subcomponent exports), wire ZoneCard click-to-navigate to `/zones/{slug}` in `WarehouseMap.tsx` alongside multi-lane corridor fallbacks, and update/verify the full frontend test suite.

## Context
Load these files for context:
- [.gsd/SPEC.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/SPEC.md)
- [.gsd/ROADMAP.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/ROADMAP.md)
- [.gsd/phases/3/RESEARCH.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/phases/3/RESEARCH.md)
- [warehouse_sim/frontend/src/constants/routes.ts](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/frontend/src/constants/routes.ts)
- [warehouse_sim/frontend/src/components/ZoneCard.tsx](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/frontend/src/components/ZoneCard.tsx)
- [warehouse_sim/frontend/src/components/WarehouseMap.tsx](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/frontend/src/components/WarehouseMap.tsx)
- [warehouse_sim/frontend/src/components/__tests__/ZoneCard.test.tsx](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/frontend/src/components/__tests__/ZoneCard.test.tsx)
- [warehouse_sim/frontend/src/components/__tests__/WarehouseMap.test.tsx](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/frontend/src/components/__tests__/WarehouseMap.test.tsx)

## Tasks

<task type="auto">
  <name>Simplify ZoneCard.tsx overview views while keeping shared subcomponents exported</name>
  <files>
    warehouse_sim/frontend/src/components/ZoneCard.tsx
  </files>
  <action>
    Update `warehouse_sim/frontend/src/components/ZoneCard.tsx`:
    1. Keep ALL shared helpers and subcomponents exported (`getSkuDotColor`, `formatCountdown`, `OperatorBadge`, `StatusPill`, `PalletMiniToken`, `TrayMiniToken`) so `TransitCorridor.tsx` and Phase 4 Zone Detail views can import them cleanly.
       AVOID: Deleting or un-exporting `OperatorBadge`, `StatusPill`, `PalletMiniToken`, `TrayMiniToken`, `formatCountdown`, or `getSkuDotColor` from `ZoneCard.tsx`.
    2. Update `ZoneCardProps` to add `onNavigate?: (route: string) => void;` (keep `onSelectEntity` optional in `ZoneCardProps` for signature compatibility).
    3. Resolve `const routeMeta = getZoneRouteMetaByType(zoneType);` using `getZoneRouteMetaByType` from `../constants/routes`. Make the outer `ZoneCard` container interactive (`role="button"`, `tabIndex={0}`, `data-testid={`zone-card-${routeMeta.slug}`}`, `aria-label={`Open ${routeMeta.label} details`}`, `onClick={() => onNavigate?.(routeMeta.path)}`, keyboard `Enter`/`Space` support) while keeping each inner zone view's existing `data-testid` (`zone-1-high-bay`, `zone-2-repacking`, `zone-3-scp-reserve`, `zone-4-picking`, `zone-5-shipping-buffer`) and adding a clean `View Details →` footer CTA.
    4. Replace individual entity listings in all 5 zone views with concise live operational summaries:
       - **Zone 1 (`HighBayZoneView`)**:
         - REMOVE: `SKU Breakdown` table (per-SKU rows, `sku-abc-*`, per-SKU pallet/case counts) and `Sample Pallets` grid (`PalletMiniToken` instances).
         - RENDER: `ZONE 1` / `HIGH BAY RESERVE`, `{data.total_pallets} Pallets`, `{data.total_cases.toLocaleString()} Cases`, `Full Pallets` (`{data.full_pallets_count}`), `Partial Pallets` (`{data.partial_pallets_count}`), aggregate `Active SKUs` count (`{data.sku_breakdown?.length ?? 0}`), operational status summary (`Ready for Retrieval` vs `Empty Reserve`), and `View Details →` CTA.
       - **Zone 2 (`RepackingZoneView`)**:
         - REMOVE: Individual station cards (`repack-station-*`), individual station codes, individual `<OperatorBadge>`/`<StatusPill>` instances, individual RPO order buttons, individual Pallet barcode buttons, and per-station layer progress bars.
         - RENDER: `ZONE 2` / `REPACKING STATIONS`, `{stations.length} Stations`, aggregate fleet mix summary (`{robotCount} Robots · {workerCount} Workers`), aggregate status breakdown counts (`Active`, `Waiting`, `Blocked`, `Idle`), active RPO count (`{activeOrderCount} Active RPOs`), aggregate average layer progress bar (`{avgProgressPct.toFixed(0)}%`), and `View Details →` CTA.
       - **Zone 3 (`SCPReserveZoneView`)**:
         - REMOVE: `Sample Trays` grid (`TrayMiniToken` instances).
         - RENDER: `ZONE 3` / `SCP RESERVE`, `health-badge-${health}`, existing health border/pulse theme (`border-emerald-500`, `border-amber-500`, `border-red-500 animate-pulse`), Tray Capacity gauge (`{data.current_trays} / {data.max_trays}`, `{data.utilization_pct.toFixed(1)}% Utilized`, `Inbound Res: {data.inbound_reserved_trays}`), Hours of Supply (`{data.hours_of_supply.toFixed(1)}h` vs Target `{data.target_hours_of_supply.toFixed(1)}h`), aggregate `Stocked SKUs` count (`{Object.keys(data.sku_tray_counts || {}).length}`), and `View Details →` CTA.
       - **Zone 4 (`PickingZoneView`)**:
         - REMOVE: Individual station cards (`pick-station-*`), individual station codes, individual `<OperatorBadge>`/`<StatusPill>` instances, individual PIO order buttons, individual `staging-countdown-*`, and per-station case progress bars.
         - RENDER: `ZONE 4` / `PICKING STATIONS`, `{stations.length} Stations`, aggregate fleet mix summary (`{robotCount} Robots · {workerCount} Workers`), aggregate status breakdown counts (`Picking`, `Waiting`, `Blocked`, `Idle`), active PIO count (`{activeOrderCount} Active PIOs`), aggregate case progress bar (`{totalCompleted}/{totalTarget}`, `{avgPct.toFixed(0)}%`), earliest active staging countdown summary (`Next Staging Due`: `formatCountdown(minCountdown)` with urgency pulse when `<= 60s`), and `View Details →` CTA.
       - **Zone 5 (`ShippingBufferZoneView`)**:
         - REMOVE: `Outbound Pallets` grid (`PalletMiniToken` instances).
         - RENDER: `ZONE 5` / `SHIPPING BUFFER`, `Completed Pallets` (`{data.completed_pallets_count}`), `Shipped Cases` (`{data.total_cases_shipped.toLocaleString()}`), `On-Time SLA` gauge (`{data.on_time_pct.toFixed(1)}%`), and `View Details →` CTA.
  </action>
  <verify>
    npm --prefix warehouse_sim/frontend exec tsc -- --noEmit
  </verify>
  <done>
    All 5 `ZoneCard` views render concise operational summaries with zero individual SKU/Pallet/Tray/Worker/Robot items, support `onNavigate`, and keep shared subcomponents exported.
  </done>
</task>

<task type="auto">
  <name>Wire zone click-to-navigate and multi-lane corridor fallbacks in WarehouseMap.tsx</name>
  <files>
    warehouse_sim/frontend/src/components/WarehouseMap.tsx
  </files>
  <action>
    Update `warehouse_sim/frontend/src/components/WarehouseMap.tsx`:
    1. Add `onNavigateZone?: (route: string) => void;` to `WarehouseMapProps`.
    2. Use `useInRouterContext` and `useNavigate` from `react-router-dom` safely without crashing if rendered outside a Router:
       - Create a tiny local helper component `RouterNavigateBridge` that calls `useNavigate()` and renders children with `(route) => navigate(route)`.
       - Inside `WarehouseMap`, check `const inRouter = useInRouterContext();`. If `propOnNavigateZone` is passed, pass it to all 5 `<ZoneCard onNavigate={...} />`; else if `inRouter` is `true`, wrap the SVG `<ZoneCard>` section (or the canvas) with `<RouterNavigateBridge>` so clicking any ZoneCard navigates to `/zones/{slug}`; else pass a safe no-op.
       - AVOID: Calling `useNavigate()` unconditionally in `WarehouseMap` without checking `useInRouterContext()`, which throws if any standalone render omits `<MemoryRouter>`.
    3. Update fallback corridor objects (`corridorAForward`, `corridorAReturn`, `corridorB`, `corridorC`, `corridorD` when omitted from `snapshot.corridors`) to include `queued_count: 0`, `queued_lus: []`, `lane_count: null` (A/D), `lane_count: Math.max(1, snapshot.repacking_stations?.length ?? 1)` (B), and `lane_count: Math.max(1, snapshot.picking_stations?.length ?? 1)` (C).
    4. Preserve `viewBox="0 0 2188 700"`, `width={TOTAL_WIDTH}`, `height={MAP_LAYOUT.canvasHeight}`, HUD badges (`hud-profile-badge`, `hud-sim-time`, `hud-in-transit-count`, `hud-aggregation-status`), and `onSelectEntity` on `<TransitCorridor>` tokens.
  </action>
  <verify>
    npm --prefix warehouse_sim/frontend exec tsc -- --noEmit
  </verify>
  <done>
    `WarehouseMap.tsx` preserves the `2188 x 700` viewBox, connects all 5 zone cards to `/zones/{slug}` navigation, supplies multi-lane corridor defaults, and compiles cleanly.
  </done>
</task>

<task type="auto">
  <name>Update ZoneCard.test.tsx & WarehouseMap.test.tsx and run full frontend verification</name>
  <files>
    warehouse_sim/frontend/src/components/__tests__/ZoneCard.test.tsx
    warehouse_sim/frontend/src/components/__tests__/WarehouseMap.test.tsx
  </files>
  <action>
    1. Update `warehouse_sim/frontend/src/components/__tests__/ZoneCard.test.tsx`:
       - Rewrite the 5 zone test groups to assert concise live operational summaries (totals, full/partial counts, aggregate SKU count, aggregate fleet mix `1 Robots · 1 Workers`, aggregate status counts, aggregate layer/case progress, health borders/badges `EMERALD`/`AMBER`/`CRIMSON`, tray capacity & hours of supply, earliest staging countdown summary, completed pallets / shipped cases / on-time SLA).
       - Explicitly assert via `queryByTestId` / `queryByText` that individual SKU rows (`sku-abc-SKU-001`, `SKU-001`), individual Pallet/Tray tokens (`pallet-token-*`, `tray-token-*`), individual station cards (`repack-station-*`, `pick-station-*`), individual station codes (`RS-ROBOT-01`, `PS-PICK-01`), individual `operator-badge-*` / `status-pill-*`, and individual order codes (`RPO-1001`, `PIO-5001`) are NOT rendered in overview `ZoneCard`.
       - Verify clicking each ZoneCard invokes `onNavigate` with the exact target route (`/zones/high-bay`, `/zones/repacking`, `/zones/picking-reserve`, `/zones/picking`, `/zones/shipping-buffer`).
       - Preserve `formatCountdown` and `getSkuDotColor` unit tests, and add an export smoke test verifying `OperatorBadge`, `StatusPill`, `PalletMiniToken`, and `TrayMiniToken` remain exported and renderable.
    2. Update `warehouse_sim/frontend/src/components/__tests__/WarehouseMap.test.tsx`:
       - Wrap `<WarehouseMap />` renders in `<MemoryRouter>` (including a route-probe or `<Routes>` test verifying real client-side navigation to `/zones/high-bay`, `/zones/repacking`, `/zones/picking-reserve`, `/zones/picking`, `/zones/shipping-buffer` when clicking each zone card).
       - Replace the obsolete `dispatches selectEntity when a station card is clicked` test (`repack-station-RS-ROBOT-01`) with zone click-to-navigate assertions + verification that individual station/SKU/LU tokens are absent inside zone containers.
       - Add a test with multi-lane `CORRIDOR_B` (`lane_count: 3`, `queued_count: 4`, tray at `lane_index: 2`) and `CORRIDOR_C` (`lane_count: 2`) verifying `corridor-lane-track-*`, `corridor-queue-badge` (`Queued: 4`), and `2188 x 700` viewBox intact.
       - Keep existing `2188x700` viewBox, 5 zones, 4 corridors, HUD, in-transit LU click (`selectEntity`), and skeleton tests passing.
    3. Run `npm --prefix warehouse_sim/frontend run verify` (`tsc --noEmit && vitest run && vite build`).
  </action>
  <verify>
    npm --prefix warehouse_sim/frontend run verify
  </verify>
  <done>
    All tests in `ZoneCard.test.tsx`, `WarehouseMap.test.tsx`, and the entire frontend Vitest suite, `tsc --noEmit`, and `vite build` pass with exit code 0.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] All 5 `ZoneCard` overview views display concise operational summaries with zero individual SKU, Pallet, Tray, Worker, or Robot items.
- [ ] `getSkuDotColor`, `OperatorBadge`, `StatusPill`, `PalletMiniToken`, `TrayMiniToken`, and `formatCountdown` remain exported from `ZoneCard.tsx`.
- [ ] Clicking any ZoneCard on `WarehouseMap` navigates to its `/zones/{slug}` detail route.
- [ ] `WarehouseMap` preserves `viewBox="0 0 2188 700"` and renders multi-lane Corridor B/C tracks and queue badges.
- [ ] `npm --prefix warehouse_sim/frontend run verify` passes (`tsc --noEmit && vitest run && vite build`).

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in tests or build
