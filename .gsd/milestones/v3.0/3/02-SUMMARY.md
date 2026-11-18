---
phase: 3
plan: 02
completed_at: 2026-11-17T22:05:00+01:00
---

# Plan 3.02: Client-Side Routing, ControlHeader Navigation & Route Shell Views Summary

## Objective
Wire React Router v6 client-side routing between `/` (Overview), the 5 dedicated Zone Detail routes (`/zones/high-bay`, `/zones/repacking`, `/zones/picking-reserve`, `/zones/picking`, `/zones/shipping-buffer`), and `/orders` (Order Timeline), add top-level `<NavLink>` navigation in `ControlHeader.tsx`, and create clean shell pages (`ZoneDetailPage.tsx`, `OrderTimelinePage.tsx`) ready for Phase 4 full implementations.

## Tasks Completed

| Task | Description | Commit | Status |
|------|-------------|--------|--------|
| 1 | Create shared zone route constants, mount `BrowserRouter` in `main.tsx`, and create Zone/Order shell pages | `189cecb` | ✅ |
| 2 | Add primary route navigation to `ControlHeader.tsx` and configure `<Routes>` in `App.tsx` | `b89ee52` | ✅ |
| 3 | Update `ControlHeader.test.tsx` and `App.test.tsx` with router context and route navigation tests | `91324c3` | ✅ |

## Key Changes
1. **Route Constants & Helpers (`warehouse_sim/frontend/src/constants/routes.ts`)**:
   - Defined `ZoneRouteMeta`, `ORDER_TIMELINE_PATH` (`/orders`), and `ZONE_ROUTES` mapping all 5 zone slugs (`high-bay`, `repacking`, `picking-reserve`, `picking`, `shipping-buffer`) to canonical zone IDs (`ZONE_1_HIGH_BAY` .. `ZONE_5_SHIPPING_BUFFER`), paths, short labels, labels, and zone numbers.
   - Exported `getZoneMetaBySlug`, `getZoneRouteMetaByType`, and `getZoneRouteByType`.
2. **Router Root (`warehouse_sim/frontend/src/main.tsx`)**:
   - Wrapped `<App />` in `<BrowserRouter>` inside `<React.StrictMode>`, keeping `<App />` router-agnostic so tests can mount it inside `<MemoryRouter>`.
3. **Shell Pages (`warehouse_sim/frontend/src/pages/ZoneDetailPage.tsx`, `OrderTimelinePage.tsx`)**:
   - Created `ZoneDetailPage` accepting `zoneSlug`, triggering `fetchZoneDetail(meta.zoneId, snapshot?.mode === 'REPLAY' ? snapshot.sim_time : undefined)`, rendering `← Back to Overview`, zone title/ID badge/sim time, live or snapshot-derived telemetry counts (`Loading Units`, `Stations`, `Distinct SKUs`), and Phase 4 placeholder notice.
   - Created `OrderTimelinePage` triggering `fetchOrderTimeline()`, rendering `← Back to Overview`, sim time, total order count, stage pipeline summary chips (`Planned`, `Repacking/Stock Prep`, `Picking`, `Shipped`, `Blocked`) from `orderTimeline.counts_by_stage`, and Phase 4 placeholder notice.
4. **Header Navigation & App Routes (`warehouse_sim/frontend/src/components/ControlHeader.tsx`, `warehouse_sim/frontend/src/App.tsx`)**:
   - Added `<nav aria-label="Primary Navigation" data-testid="primary-nav">` inside `ControlHeader` with `<NavLink>` items for `Overview`, all 5 `ZONE_ROUTES`, and `Order Timeline`, styled via `isActive` without any `"Switch to ..."` titles or `Save State` controls.
   - Updated `App.tsx` to render `<Routes>` inside `<main id="canvas-framing">` for `/`, the 5 `/zones/*` paths, `/orders`, and `*` redirect to `/` while keeping `EntityInspector` and `OrderGeneratorModal` mounted across routes.
5. **Router & Navigation Tests (`ControlHeader.test.tsx`, `App.test.tsx`)**:
   - Wrapped existing renders in `<MemoryRouter>` and added tests for primary navigation links, active route highlighting (`aria-current="page"` and `bg-sky-600/20`), all 5 zone routes, `/orders` stage counts, `*` fallback redirect, header/back-link transitions, and persistent `EntityInspector` / `OrderGeneratorModal` access.

## Deviations Applied
None — executed as planned.

(Note on verification command invocation: as in Plan 3.01, running `npm --prefix warehouse_sim/frontend exec tsc -- --noEmit` from the repository root invokes `tsc` without the `frontend` working directory, so Tasks 1 and 2 ran `./warehouse_sim/frontend/node_modules/.bin/tsc -p warehouse_sim/frontend/tsconfig.json --noEmit`, and Task 3 ran the full `npm --prefix warehouse_sim/frontend run verify` script.)

## Must-Haves Verification

| Must-Have | Verified | Proof |
|-----------|----------|-------|
| `BrowserRouter` wraps `<App />` in `main.tsx`; `App.tsx` defines `<Routes>` for `/`, all 5 `/zones/*` slugs, `/orders`, and `*` fallback | YES | `main.tsx`, `App.tsx`, and `App.test.tsx` (`15/15` tests passed) |
| `ControlHeader.tsx` renders `<NavLink>` navigation across Overview, 5 Zones, and Order Timeline with active styling and no `Switch to` title attributes | YES | `ControlHeader.tsx` and `ControlHeader.test.tsx` (`12/12` tests passed) |
| `ZoneDetailPage.tsx` and `OrderTimelinePage.tsx` render clean shell views wired to `useSimStore` and back-to-overview navigation | YES | `ZoneDetailPage.tsx`, `OrderTimelinePage.tsx`, and `App.test.tsx` route/navigation tests |
| `npm --prefix warehouse_sim/frontend run verify` passes with zero errors | YES | `tsc --noEmit` exited `0`, `vitest run` passed `12/12` files (`116/116` tests), `vite build` transformed `1511` modules (`2.72s`) |

## Verification
```bash
npm --prefix warehouse_sim/frontend run verify
# tsc --noEmit && vitest run && vite build
# Test Files  12 passed (12)
#      Tests  116 passed (116)
# ✓ 1511 modules transformed.
# ✓ built in 2.72s
```
