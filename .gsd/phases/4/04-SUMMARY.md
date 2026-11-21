---
phase: 4
plan: 4
completed_at: 2026-11-21T00:20:02Z
duration_minutes: 3
---

# Summary: Plan 4.4 — App Routing, `ControlHeader` Navigation & Overview KPI HUD Integration

## Results
- 2 tasks completed (`2/2`)
- TypeScript check (`tsc -p warehouse_sim/frontend/tsconfig.json --noEmit`) passed with 0 errors
- All 68 targeted Vitest tests across `ControlHeader.test.tsx` (22), `WarehouseMap.test.tsx` (17), and `App.test.tsx` (29) passed with zero regressions

## Tasks Completed
| Task | Description | Commit | Status |
|------|-------------|--------|--------|
| 1 | Integrate `/statistics` route in `App.tsx`, `Statistics` nav link in `ControlHeader.tsx`, and compact KPI HUD badges in `WarehouseMap.tsx` | `6a40d36` | ✅ |
| 2 | Update `ControlHeader.test.tsx`, `WarehouseMap.test.tsx`, and `App.test.tsx` for `/statistics` navigation, KPI HUD, and `ReplayTimeline` integration | `218a2df` | ✅ |

## Deviations Applied
None — executed as planned.

## Files Changed
- `warehouse_sim/frontend/src/App.tsx` - Imported `StatisticsPage` and `STATISTICS_PATH`; mounted `<Route path={STATISTICS_PATH} element={<StatisticsPage />} />` inside `<Routes>` before the `*` fallback route.
- `warehouse_sim/frontend/src/components/ControlHeader.tsx` - Imported `BarChart3` and `STATISTICS_PATH`; added the `Statistics` `<NavLink>` in `primary-nav` after `Order Timeline` with `title="Simulation Time-Series Statistics"`.
- `warehouse_sim/frontend/src/components/WarehouseMap.tsx` - Imported `Link`, `BarChart3`, `STATISTICS_PATH`, and `deriveSnapshotFallbackStatistics`; added `data-testid="hud-extended-stats"` in the right `warehouse-status-hud` cluster showing HB pallets, SCP cases, active RS/PS, and active TPOs (rendered as `<Link to={STATISTICS_PATH}>` when `inRouter` is `true` and as a `<div>` outside Router context), leaving `MAP_LAYOUT`, `TOTAL_WIDTH` (`2188x700`), and existing HUD badges unchanged.
- `warehouse_sim/frontend/src/components/__tests__/ControlHeader.test.tsx` - Added assertions verifying the `Statistics` link `href` (`/statistics`) and active highlight styling on `/statistics` while `Overview` and `Order Timeline` remain inactive.
- `warehouse_sim/frontend/src/components/__tests__/WarehouseMap.test.tsx` - Added tests verifying `hud-extended-stats` renders `snapshot.extended_statistics`, navigates to `/statistics` inside `MemoryRouter`, and falls back safely when `extended_statistics` is omitted or rendered outside Router context.
- `warehouse_sim/frontend/src/__tests__/App.test.tsx` - Added `statistics`, `isLoadingStatistics`, and `fetchStatistics` defaults to `beforeEach`; added integration tests for `/statistics` rendering (5 KPI cards + 3 charts + `fetchStatistics` call), Overview <-> Statistics link navigation, and toggling `ReplayTimeline` drawer while remaining on `/statistics`.

## Verification
- `warehouse_sim/frontend/node_modules/.bin/tsc -p warehouse_sim/frontend/tsconfig.json --noEmit`: ✅ Passed (exit 0)
- `npm --prefix warehouse_sim/frontend run test -- src/components/__tests__/ControlHeader.test.tsx src/components/__tests__/WarehouseMap.test.tsx src/__tests__/App.test.tsx`: ✅ Passed (`3` test files, `68` tests passed)
