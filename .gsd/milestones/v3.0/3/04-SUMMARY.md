---
phase: 3
plan: 04
completed_at: 2026-11-17T22:10:34+01:00
---

# Plan 3.04: Simplified Overview (ZoneCard & WarehouseMap) & Full Verification Summary

## Objective
Simplify all 5 Overview `ZoneCard` views to show concise live operational summaries (removing all individual SKU, Pallet, Tray, Worker, and Robot listings/tokens while preserving shared subcomponent exports), wire ZoneCard click-to-navigate to `/zones/{slug}` in `WarehouseMap.tsx` alongside multi-lane corridor fallbacks, and update/verify the full frontend test suite.

## Results
- 3 tasks completed
- All verifications passed (`tsc --noEmit`, `vitest run`, `vite build`)

## Tasks Completed

| Task | Description | Commit | Status |
|------|-------------|--------|--------|
| 1 | Simplify `ZoneCard.tsx` overview views while keeping shared subcomponents exported | `6760ea7` | ✅ |
| 2 | Wire zone click-to-navigate and multi-lane corridor fallbacks in `WarehouseMap.tsx` | `56ec452` | ✅ |
| 3 | Update `ZoneCard.test.tsx` & `WarehouseMap.test.tsx` and run full frontend verification | `c45db29` | ✅ |

## Key Changes
1. **Simplified Overview `ZoneCard` (`warehouse_sim/frontend/src/components/ZoneCard.tsx`)**:
   - Kept all shared helpers and subcomponents exported (`getSkuDotColor`, `formatCountdown`, `OperatorBadge`, `StatusPill`, `PalletMiniToken`, `TrayMiniToken`) for `TransitCorridor.tsx` and Phase 4 Zone Detail views.
   - Added `onNavigate?: (route: string) => void;` to `ZoneCardProps` (keeping `onSelectEntity` optional for signature compatibility), resolved `getZoneRouteMetaByType(zoneType)` from `../constants/routes`, and made the outer `ZoneCard` container interactive (`role="button"`, `tabIndex={0}`, `data-testid={`zone-card-${routeMeta.slug}`}`, `aria-label={`Open ${routeMeta.label} details`}`, `onClick`, and `Enter`/`Space` keyboard navigation) while preserving all inner `zone-*` `data-testid` attributes and adding a shared `ZoneFooterCta` (`View Details →`).
   - Replaced individual entity rows/cards/tokens across all 5 zone views using shared `aggregateStationSummary`, `StationStatusSummaryGrid`, and `ZoneFooterCta` helpers:
     - **Zone 1 (`HighBayZoneView`)**: Removed `SKU Breakdown` table and `Sample Pallets` grid; displays total pallets/cases, `Full Pallets` / `Partial Pallets`, aggregate `Active SKUs` count (`high-bay-active-sku-count`), and `Ready for Retrieval` / `Empty Reserve` status.
     - **Zone 2 (`RepackingZoneView`)**: Removed individual station cards, station codes, `<OperatorBadge>`, `<StatusPill>`, RPO buttons, pallet buttons, and per-station progress bars; displays station count, `{robotCount} Robots · {workerCount} Workers`, `{activeOrderCount} Active RPOs`, `Active`/`Waiting`/`Blocked`/`Idle` counts, and aggregate `Avg Layer Progress` (`{avgProgressPct.toFixed(0)}%`).
     - **Zone 3 (`SCPReserveZoneView`)**: Removed `Sample Trays` grid; preserves `health-badge-${health}` and `EMERALD`/`AMBER`/`CRIMSON` border/pulse theming, tray capacity gauge, hours of supply vs target, and aggregate `Stocked SKUs` count (`scp-stocked-sku-count`).
     - **Zone 4 (`PickingZoneView`)**: Removed individual station cards, station codes, `<OperatorBadge>`, `<StatusPill>`, PIO buttons, per-station countdowns, and per-station progress bars; displays station count, `{robotCount} Robots · {workerCount} Workers`, `{activeOrderCount} Active PIOs`, `Picking`/`Waiting`/`Blocked`/`Idle` counts, aggregate `Cases: {totalCompleted}/{totalTarget}` (`{caseProgressPct.toFixed(0)}%`), and earliest active staging countdown summary (`picking-next-staging-countdown`, urgent red pulse when `<= 60s`).
     - **Zone 5 (`ShippingBufferZoneView`)**: Removed `Outbound Pallets` grid; displays `Completed Pallets`, `Shipped Cases`, and `On-Time SLA` gauge.
2. **Zone Navigation & Multi-Lane Fallbacks in `WarehouseMap` (`warehouse_sim/frontend/src/components/WarehouseMap.tsx`)**:
   - Added `onNavigateZone?: (route: string) => void;` to `WarehouseMapProps` and created `RouterNavigateBridge` using `useInRouterContext()` + `useNavigate()` so clicking any zone card navigates to `/zones/{slug}` inside a Router without throwing when rendered standalone outside Router context.
   - Updated `buildFallbackCorridor` defaults when corridors are omitted from `snapshot.corridors` to supply `queued_count: 0`, `queued_lus: []`, `lane_count: null` (A/D), `Math.max(1, snapshot.repacking_stations?.length ?? 1)` (B), and `Math.max(1, snapshot.picking_stations?.length ?? 1)` (C).
   - Preserved `viewBox="0 0 2188 700"`, `width={TOTAL_WIDTH}`, `height={MAP_LAYOUT.canvasHeight}`, HUD badges, and `onSelectEntity` on `<TransitCorridor>` tokens.
3. **Updated Test Suites (`ZoneCard.test.tsx`, `WarehouseMap.test.tsx`)**:
   - Rewrote `ZoneCard.test.tsx` (`14` tests) to verify concise operational summaries, explicit absence of individual SKU/Pallet/Tray/Worker/Robot/Order elements, `/zones/{slug}` navigation clicks and keyboard activation, utility functions, and exported shared components (`OperatorBadge`, `StatusPill`, `PalletMiniToken`, `TrayMiniToken`).
   - Updated `WarehouseMap.test.tsx` (`15` tests) with `<MemoryRouter>` + `<Routes>` real navigation verification across all 5 `/zones/{slug}` routes, standalone non-router safety with `onNavigateZone`, explicit verification that individual station/SKU/LU tokens are absent inside overview zone containers, multi-lane `CORRIDOR_B`/`CORRIDOR_C` rendering (`corridor-lane-track-*`, `corridor-queue-badge`, `lane_index: 2`), omitted corridor fallback `lane_count` derivation, and preserved `2188x700` viewBox/HUD/in-transit LU/skeleton checks.

## Deviations Applied
None — executed as planned.

(Note on `tsc` invocation for Tasks 1 & 2: from the repository root, `npm --prefix warehouse_sim/frontend exec tsc -- --noEmit` executes `tsc` without resolving `warehouse_sim/frontend/tsconfig.json`, so Tasks 1 & 2 were type-checked directly via `warehouse_sim/frontend/node_modules/.bin/tsc -p warehouse_sim/frontend/tsconfig.json --noEmit` — plus `App.test.tsx` after Task 2 — and Task 3 ran the full `npm --prefix warehouse_sim/frontend run verify` script which runs `tsc --noEmit && vitest run && vite build` inside `warehouse_sim/frontend`.)

## Files Changed
- `warehouse_sim/frontend/src/components/ZoneCard.tsx` — Simplified overview zone views with interactive navigation wrapper and preserved shared exports.
- `warehouse_sim/frontend/src/components/WarehouseMap.tsx` — Safe router navigation bridge for zone cards and multi-lane corridor fallback telemetry.
- `warehouse_sim/frontend/src/components/__tests__/ZoneCard.test.tsx` — Updated summary, negative-entity, navigation, and shared-export tests.
- `warehouse_sim/frontend/src/components/__tests__/WarehouseMap.test.tsx` — Added router navigation, absent-entity, multi-lane corridor, and corridor-fallback tests.

## Must-Haves Verification

| Must-Have | Verified | Proof |
|-----------|----------|-------|
| All 5 `ZoneCard` overview views display concise operational summaries with zero individual SKU, Pallet, Tray, Worker, or Robot items | YES | `ZoneCard.test.tsx` (`14/14`) & `WarehouseMap.test.tsx` (`queryByTestId`/`queryByText` assertions across all 5 zones) |
| `getSkuDotColor`, `OperatorBadge`, `StatusPill`, `PalletMiniToken`, `TrayMiniToken`, and `formatCountdown` remain exported from `ZoneCard.tsx` | YES | `ZoneCard.test.tsx` export smoke test & `tsc --noEmit` |
| Clicking any ZoneCard on `WarehouseMap` navigates to its `/zones/{slug}` detail route | YES | `WarehouseMap.test.tsx` `<MemoryRouter>` + `<Routes>` parameterized test across all 5 `/zones/*` paths |
| `WarehouseMap` preserves `viewBox="0 0 2188 700"` and renders multi-lane Corridor B/C tracks and queue badges | YES | `WarehouseMap.test.tsx` (`15/15` passed, asserting `viewBox="0 0 2188 700"`, `corridor-lane-track-*`, `corridor-queue-badge`) |
| `npm --prefix warehouse_sim/frontend run verify` passes (`tsc --noEmit && vitest run && vite build`) | YES | `12/12` test files (`131/131` tests), `tsc --noEmit`, and `vite build` (`1511` modules, `2.49s`) passed |

## Verification
```bash
warehouse_sim/frontend/node_modules/.bin/tsc -p warehouse_sim/frontend/tsconfig.json --noEmit
# Exit code 0

npm --prefix warehouse_sim/frontend run verify
# tsc --noEmit && vitest run && vite build
# Test Files  12 passed (12)
#      Tests  131 passed (131)
# ✓ 1511 modules transformed.
# ✓ built in 2.49s
```
