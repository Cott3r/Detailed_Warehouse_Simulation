---
phase: 4
plan: 4
wave: 4
depends_on:
  - "03"
files_modified:
  - warehouse_sim/frontend/src/App.tsx
  - warehouse_sim/frontend/src/components/ControlHeader.tsx
  - warehouse_sim/frontend/src/components/WarehouseMap.tsx
  - warehouse_sim/frontend/src/components/__tests__/ControlHeader.test.tsx
  - warehouse_sim/frontend/src/components/__tests__/WarehouseMap.test.tsx
  - warehouse_sim/frontend/src/__tests__/App.test.tsx
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "App.tsx mounts <Route path={STATISTICS_PATH} element={<StatisticsPage />} /> inside <Routes> before the catch-all fallback, preserving ControlHeader and collapsible ReplayTimeline drawer across /statistics."
    - "ControlHeader.tsx renders a Statistics NavLink pointing to STATISTICS_PATH (/statistics) with active highlight styling after Order Timeline without disturbing existing Overview, 5 Zone links, Order Timeline, or Timeline / Replay toggle controls."
    - "WarehouseMap.tsx displays a concise live extended-statistics KPI badge strip (hud-extended-stats showing HB pallets, SCP cases, active RS/PS/TPOs with graceful fallback when extended_statistics is omitted and a router-safe link to /statistics) without obscuring the 2188x700 SVG map or breaking existing WarehouseMap tests."
    - "ControlHeader.test.tsx, WarehouseMap.test.tsx, and App.test.tsx pass all existing and new behavioral tests."
  artifacts:
    - "warehouse_sim/frontend/src/App.tsx updated to route /statistics to StatisticsPage."
    - "warehouse_sim/frontend/src/components/ControlHeader.tsx updated with Statistics primary navigation link."
    - "warehouse_sim/frontend/src/components/WarehouseMap.tsx updated with compact hud-extended-stats KPI strip and router-safe Statistics link."
    - "warehouse_sim/frontend/src/components/__tests__/ControlHeader.test.tsx, WarehouseMap.test.tsx, and App.test.tsx updated with /statistics navigation, KPI HUD, and ReplayTimeline integration tests."
---

# Plan 4.4: App Routing, `ControlHeader` Navigation & Overview KPI HUD Integration

## Objective
Wire `StatisticsPage` into `App.tsx` (`/statistics`), add the `Statistics` primary navigation tab to `ControlHeader.tsx`, add a compact non-intrusive live extended-statistics KPI summary pill group to `WarehouseMap.tsx`'s HUD, and update/extend `ControlHeader.test.tsx`, `WarehouseMap.test.tsx`, and `App.test.tsx`.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/ROADMAP.md`
- `.gsd/phases/4/RESEARCH.md`
- `warehouse_sim/frontend/src/constants/routes.ts`
- `warehouse_sim/frontend/src/pages/StatisticsPage.tsx`
- `warehouse_sim/frontend/src/utils/statistics.ts`
- `warehouse_sim/frontend/src/App.tsx`
- `warehouse_sim/frontend/src/components/ControlHeader.tsx`
- `warehouse_sim/frontend/src/components/WarehouseMap.tsx`
- `warehouse_sim/frontend/src/__tests__/App.test.tsx`
- `warehouse_sim/frontend/src/components/__tests__/ControlHeader.test.tsx`
- `warehouse_sim/frontend/src/components/__tests__/WarehouseMap.test.tsx`

## Tasks

<task type="auto">
  <name>Integrate /statistics route in App.tsx, Statistics nav link in ControlHeader.tsx, and compact KPI HUD badges in WarehouseMap.tsx</name>
  <files>
    warehouse_sim/frontend/src/App.tsx
    warehouse_sim/frontend/src/components/ControlHeader.tsx
    warehouse_sim/frontend/src/components/WarehouseMap.tsx
  </files>
  <action>
    Connect `/statistics` into the application shell, navigation strip, and Overview HUD cleanly.

    Steps:
    1. In `warehouse_sim/frontend/src/App.tsx`:
       - Import `StatisticsPage` from `'./pages/StatisticsPage'` and `STATISTICS_PATH` from `'./constants/routes'`.
       - Inside `<Routes>` right after `<Route path={ORDER_TIMELINE_PATH} element={<OrderTimelinePage />} />` and before `<Route path="*" element={<Navigate to="/" replace />} />`, add:
         `<Route path={STATISTICS_PATH} element={<StatisticsPage />} />`
    2. In `warehouse_sim/frontend/src/components/ControlHeader.tsx`:
       - Import `BarChart3` from `'lucide-react'` and `STATISTICS_PATH` from `'../constants/routes'`.
       - Inside `<nav data-testid="primary-nav">` right after the `Order Timeline` `<NavLink>` and before `<button data-testid="toggle-replay-timeline-btn">`, add:
         ```tsx
         <NavLink
           to={STATISTICS_PATH}
           className={navLinkClass}
           title="Simulation Time-Series Statistics"
         >
           <BarChart3 className="w-3.5 h-3.5" />
           <span>Statistics</span>
         </NavLink>
         ```
       - Do NOT use `title` text containing `switch to` (preserves `ControlHeader.test.tsx` negative assertion `queryByTitle(/switch to/i)`).
    3. In `warehouse_sim/frontend/src/components/WarehouseMap.tsx`:
       - Import `Link` from `'react-router-dom'`, `BarChart3` from `'lucide-react'`, `STATISTICS_PATH` from `'../constants/routes'`, and `deriveSnapshotFallbackStatistics` from `'../utils/statistics'`.
       - Compute `extStats = snapshot.extended_statistics ?? deriveSnapshotFallbackStatistics(snapshot)`.
       - Inside the right HUD cluster (`warehouse-status-hud`, right before `hud-aggregation-status`), render a compact `data-testid="hud-extended-stats"` pill showing:
         - `HB: {extStats.high_bay_pallets_total} plt`
         - `SCP: {extStats.scp_reserve_cases_total} cs`
         - `RS: {extStats.active_repacking_stations}`
         - `PS: {extStats.active_picking_stations}`
         - `TPO: {extStats.active_tpos}`
       - When `inRouter` is `true`, render `hud-extended-stats` as `<Link to={STATISTICS_PATH} ...>` (with subtle hover highlight and `title="View Simulation Time-Series Statistics"`); when `inRouter` is `false` (preserving router-less tests like `WarehouseMap.test.tsx:408`), render it as a `<div>` so `WarehouseMap` never crashes outside a Router context!

    AVOID: Modifying `MAP_LAYOUT`, `TOTAL_WIDTH`, `ZONE_COORDINATES`, or existing HUD test IDs (`hud-profile-badge`, `hud-sim-time`, `hud-in-transit-count`, `hud-aggregation-status`), because `WarehouseMap.test.tsx` asserts exact `2188x700` SVG dimensions and HUD badges.
    AVOID: Calling `<Link>` unconditionally inside `WarehouseMap.tsx`, because `WarehouseMap.test.tsx` tests rendering `<WarehouseMap />` without a `<MemoryRouter>`.
    USE: `inRouter` (`useInRouterContext()`) already present in `WarehouseMap.tsx` before rendering `<Link to={STATISTICS_PATH}>`.
  </action>
  <verify>
    cd warehouse_sim/frontend && npx tsc --noEmit
  </verify>
  <done>
    `App.tsx`, `ControlHeader.tsx`, and `WarehouseMap.tsx` integrate `/statistics` and compact HUD KPI metrics cleanly with `npx tsc --noEmit` exiting 0.
  </done>
</task>

<task type="auto">
  <name>Update ControlHeader.test.tsx, WarehouseMap.test.tsx, and App.test.tsx for /statistics navigation, KPI HUD, and ReplayTimeline integration</name>
  <files>
    warehouse_sim/frontend/src/components/__tests__/ControlHeader.test.tsx
    warehouse_sim/frontend/src/components/__tests__/WarehouseMap.test.tsx
    warehouse_sim/frontend/src/__tests__/App.test.tsx
  </files>
  <action>
    Extend existing component and application-shell test suites to verify `/statistics` routing, navigation active state, Overview KPI HUD display & fallback, and `ReplayTimeline` drawer compatibility on `/statistics`.

    Steps:
    1. In `warehouse_sim/frontend/src/components/__tests__/ControlHeader.test.tsx`:
       - Import `STATISTICS_PATH` from `'../../constants/routes'`.
       - In the primary navigation test (`renders primary navigation links...`), also verify `<Link>` named `'Statistics'` has `href={STATISTICS_PATH}`.
       - Add test verifying navigating/rendering at `['/statistics']` highlights `'Statistics'` (`aria-current="page"`, `bg-sky-600/20`) while `Overview` and `Order Timeline` stay inactive.
    2. In `warehouse_sim/frontend/src/components/__tests__/WarehouseMap.test.tsx`:
       - Add test verifying `hud-extended-stats` renders `snapshot.extended_statistics` values (`HB`, `SCP`, `RS`, `PS`, `TPO`) and links to `/statistics` when inside `<MemoryRouter>`.
       - Verify `hud-extended-stats` renders graceful fallback metrics when `extended_statistics` is omitted and renders safely outside a Router (`render(<WarehouseMap />)`).
    3. In `warehouse_sim/frontend/src/__tests__/App.test.tsx`:
       - Import `STATISTICS_PATH` from `'../constants/routes'`.
       - In `beforeEach`, include `statistics: null, isLoadingStatistics: false, fetchStatistics: vi.fn().mockResolvedValue(null)` in `useSimStore.setState({...})`.
       - Add behavioral integration tests:
         - Renders `StatisticsPage` on `/statistics` (`statistics-page` present), triggers `fetchStatistics`, displays all 5 KPI cards and 3 charts when `statistics` is populated.
         - Navigates from `/` to `/statistics` by clicking `Statistics` link in `ControlHeader` and returns to `/` via `← Back to Overview` link.
         - Clicking `toggle-replay-timeline-btn` while on `/statistics` opens `replay-timeline-slot` without leaving `/statistics`.

    AVOID: Breaking any existing test assertions in `ControlHeader.test.tsx`, `WarehouseMap.test.tsx`, or `App.test.tsx` (keep all existing tests intact and passing).
    USE: `MemoryRouter` + real store state transitions matching the patterns already established in each test file.
  </action>
  <verify>
    cd warehouse_sim/frontend && npx tsc --noEmit && npx vitest run src/components/__tests__/ControlHeader.test.tsx src/components/__tests__/WarehouseMap.test.tsx src/__tests__/App.test.tsx
  </verify>
  <done>
    All tests in `ControlHeader.test.tsx`, `WarehouseMap.test.tsx`, and `App.test.tsx` pass completely with zero TypeScript errors.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `/statistics` route renders `StatisticsPage` inside `App.tsx` with `ControlHeader`, `EntityInspector`, and collapsible `ReplayTimeline` drawer intact.
- [ ] `ControlHeader.tsx` links to `/statistics` (`Statistics`) and highlights active state on `/statistics`.
- [ ] `WarehouseMap.tsx` displays `hud-extended-stats` safely both with and without `extended_statistics` and both inside and outside Router context.
- [ ] `cd warehouse_sim/frontend && npx tsc --noEmit && npx vitest run src/components/__tests__/ControlHeader.test.tsx src/components/__tests__/WarehouseMap.test.tsx src/__tests__/App.test.tsx` passes cleanly.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] Zero regressions in existing shell, navigation, or warehouse map tests
