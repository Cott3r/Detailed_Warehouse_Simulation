---
phase: 4
plan: 3
wave: 3
depends_on:
  - "02"
files_modified:
  - warehouse_sim/frontend/src/constants/routes.ts
  - warehouse_sim/frontend/src/pages/StatisticsPage.tsx
  - warehouse_sim/frontend/src/pages/__tests__/StatisticsPage.test.tsx
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "STATISTICS_PATH = '/statistics' is exported from src/constants/routes.ts."
    - "StatisticsPage displays all 5 persisted statistics via 5 KPI summary cards (High Bay Pallets, SCP Reserve Cases, Active Repacking Stations, Active TPOs, Active Picking Stations) and 3 interactive StatisticsLineChart panels (Per-Item & Total High Bay Pallets, Per-Item & Total SCP Reserve Cases, Active Repacking Stations / Picking Stations / TPOs) with interactive SkuFilterBar item filter pills."
    - "StatisticsPage stays synchronized with LIVE 30 Hz WebSocket snapshot.extended_statistics and throttled /statistics auto-refresh, handles REPLAY mode with replay cursor & replaySimTime KPI resolution without flooding HTTP /statistics during scrub playback, and resets/refetches cleanly on profile/state/branch switches."
    - "StatisticsPage.test.tsx verifies KPI cards, chart series, SKU filtering, LIVE updates, REPLAY cursor without scrub HTTP flood, state/branch switching, empty/t=0 states, and manual refresh."
  artifacts:
    - "warehouse_sim/frontend/src/constants/routes.ts updated with STATISTICS_PATH = '/statistics'."
    - "warehouse_sim/frontend/src/pages/StatisticsPage.tsx created with KPI cards, 3 interactive time-series charts, SKU filter state reconciliation, and LIVE/REPLAY/branch synchronization."
    - "warehouse_sim/frontend/src/pages/__tests__/StatisticsPage.test.tsx created with thorough behavioral Vitest coverage."
---

# Plan 4.3: `/statistics` Route Constant & `StatisticsPage` Implementation

## Objective
Define `STATISTICS_PATH = '/statistics'` and build `StatisticsPage.tsx` with its comprehensive behavioral Vitest suite, surfacing all 5 persisted time-series statistics (per-item & total High Bay Reserve pallets, per-item & total SCP Reserve cases, active repacking stations, active TPOs, active picking stations) with interactive SKU filter pills, LIVE WebSocket updates, REPLAY timeline synchronization, and clean state/branch transitions.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/ROADMAP.md`
- `.gsd/phases/4/RESEARCH.md`
- `warehouse_sim/frontend/src/constants/routes.ts`
- `warehouse_sim/frontend/src/hooks/useSimAutoRefresh.ts`
- `warehouse_sim/frontend/src/store/useSimStore.ts`
- `warehouse_sim/frontend/src/utils/statistics.ts`
- `warehouse_sim/frontend/src/components/statistics/StatisticsLineChart.tsx`
- `warehouse_sim/frontend/src/components/statistics/SkuFilterBar.tsx`
- `warehouse_sim/frontend/src/pages/OrderTimelinePage.tsx` (for dark-theme header/card layout conventions)

## Tasks

<task type="auto">
  <name>Add STATISTICS_PATH route constant and implement StatisticsPage.tsx</name>
  <files>
    warehouse_sim/frontend/src/constants/routes.ts
    warehouse_sim/frontend/src/pages/StatisticsPage.tsx
  </files>
  <action>
    Add `STATISTICS_PATH` to `warehouse_sim/frontend/src/constants/routes.ts` and implement `warehouse_sim/frontend/src/pages/StatisticsPage.tsx` following the layout, dark-theme palette, and synchronization conventions of `OrderTimelinePage.tsx`.

    Steps:
    1. In `warehouse_sim/frontend/src/constants/routes.ts`:
       - Export `export const STATISTICS_PATH = '/statistics';` alongside `ORDER_TIMELINE_PATH`.
    2. Create `warehouse_sim/frontend/src/pages/StatisticsPage.tsx`:
       - Subscribe via individual selectors (`useSimStore((s) => ...)`) to `snapshot`, `profiles`, `activeProfileId`, `activeStateId`, `mode`, `replaySimTime`, `dataRevision`, `statistics`, `isLoadingStatistics`, `fetchStatistics`, `scrubToTime`.
       - Determine `isReplayMode = mode === 'REPLAY' || snapshot?.mode === 'REPLAY'` and `effectiveReplayTime = isReplayMode ? (replaySimTime ?? snapshot?.sim_time ?? 0) : undefined`.
       - Keep `maxPoints` selector state (`200 | 500 | 1500`, default `500`, `data-testid="statistics-max-points-select"`).
       - Synchronize `/statistics` fetching via `useSimAutoRefresh`:
         - `enabled: Boolean(activeProfileId)`
         - `scopeKey: "${activeProfileId ?? ''}|${activeStateId ?? ''}|${maxPoints}|${isReplayMode ? 'REPLAY' : 'LIVE'}"`
         - `simTime: isReplayMode ? null : snapshot?.sim_time` (CRITICAL: passing `null` in REPLAY prevents `useSimAutoRefresh` from firing 10 HTTP `/statistics` requests/sec during `ReplayTimeline` playback, while `scopeKey` transition into `REPLAY` or initial mount fetches once and `resolveCurrentStatistics` tracks `replaySimTime` instantaneously!)
         - `runStatus: snapshot?.run_status`
         - `mode: isReplayMode ? 'REPLAY' : snapshot?.mode`
         - `dataRevision`
         - `throttleMs: 750`
         - `onRefresh: () => fetchStatistics?.({ simTime: effectiveReplayTime, maxPoints })`
       - Resolve active state metadata (`activeState` from `profiles`) to show state name and a subtle branch lineage badge (`data-testid="statistics-branch-badge"`) when `activeState?.parent_state_id` is present.
       - Compute `resolvedStats = resolveCurrentStatistics({ snapshot, statistics, mode: isReplayMode ? 'REPLAY' : 'LIVE', replaySimTime })`.
       - Top Bar (`flex-wrap items-center justify-between gap-4 pb-4 border-b border-slate-800`):
         - `← Back to Overview` `<Link to="/">`, `BarChart3` icon + `<h1>Simulation Time-Series Statistics</h1>`, active profile/state pill, optional branch pill, optional `REPLAY` banner (`data-testid="statistics-replay-notice"` showing `formatTimelineTime(resolvedStats.effectiveSimTime)`), `Sim Time` pill, `Max Points` `<select>`, and `Refresh` button (`data-testid="statistics-refresh-btn"` calling `void fetchStatistics?.({ simTime: effectiveReplayTime, maxPoints })`).
       - 5 KPI Summary Cards (`data-testid="statistics-kpi-grid"`):
         - `kpi-high-bay-pallets`: `resolvedStats.stats.high_bay_pallets_total` (`High Bay Pallets`, active SKU count subtitle)
         - `kpi-scp-reserve-cases`: `resolvedStats.stats.scp_reserve_cases_total` (`SCP Reserve Cases`, active SKU count subtitle)
         - `kpi-active-repacking`: `resolvedStats.stats.active_repacking_stations` (`Active Repacking Stations`, `/ ${snapshot?.repacking_stations.length ?? 0} total`)
         - `kpi-active-tpos`: `resolvedStats.stats.active_tpos` (`Active TPOs`, `In-flight / queued transport`)
         - `kpi-active-picking`: `resolvedStats.stats.active_picking_stations` (`Active Picking Stations`, `/ ${snapshot?.picking_stations.length ?? 0} total`)
       - Independent SKU Filter States & Reconciliation for Chart 1 (`high_bay_pallets_by_item`) and Chart 2 (`scp_reserve_cases_by_item`):
         - Extract `hbItemKeys = extractSortedSkuKeys(series, resolvedStats.stats.high_bay_pallets_by_item, 'high_bay_pallets_by_item')` and `scpItemKeys = extractSortedSkuKeys(series, resolvedStats.stats.scp_reserve_cases_by_item, 'scp_reserve_cases_by_item')`.
         - Maintain independent filter state objects `{ hasCustomized: boolean; selected: Set<string>; showTotal: boolean }` for High Bay (`hbFilter`) and SCP Reserve (`scpFilter`).
         - Reset `hasCustomized = false`, `selected = new Set()`, and `showTotal = true` whenever `${activeProfileId ?? ''}|${activeStateId ?? ''}` changes (via `useEffect`).
         - During render, derive `hbSelectedSkus = hbFilter.hasCustomized ? new Set(hbItemKeys.filter((k) => hbFilter.selected.has(k))) : new Set(hbItemKeys)` (and analogously for `scpSelectedSkus`). This guarantees all discovered SKUs show immediately on live updates when uncustomized, user filter actions (`All`, `Non-Zero`, `Top 5`, `Clear`, individual toggle) persist across live ticks (`hasCustomized: true`), and state/branch switches reset filters cleanly without stale SKUs.
         - Maintain `resourceVisibility` (`{ repacking: true, picking: true, tpos: true }`).
       - Render 3 `StatisticsLineChart` cards (`flex flex-col gap-5`):
         1. **High Bay Reserve Pallets (Per Item & Total)** (`testId="chart-high-bay-pallets"`):
            - `Total High Bay Pallets` (`areaFill: true`, `strokeWidth: 2.5`) + one line per `hbItemKeys` (`visible: hbSelectedSkus.has(sku)`).
            - Mounts `<SkuFilterBar testId="hb-sku-filter" ... />` in `headerExtra`.
         2. **SCP Picking Reserve Cases (Per Item & Total)** (`testId="chart-scp-reserve-cases"`):
            - `Total SCP Reserve Cases` (`areaFill: true`, `strokeWidth: 2.5`) + one line per `scpItemKeys` (`visible: scpSelectedSkus.has(sku)`).
            - Mounts `<SkuFilterBar testId="scp-sku-filter" ... />` in `headerExtra`.
         3. **Active Stations & Transport Orders (TPOs)** (`testId="chart-active-resources"`):
            - `Active Repacking Stations` (`#f59e0b`), `Active Picking Stations` (`#a78bfa`), `Active TPOs` (`#2dd4bf`).
         - Wire `onScrubTime` ONLY when `isReplayMode` is true (or add an optional click-in-replay handler `isReplayMode ? (t) => void scrubToTime?.(t) : undefined` so clicking charts in `LIVE` mode doesn't unexpectedly kick the user out of `LIVE`, while clicking in `REPLAY` mode scrubs seamlessly!).
       - Show initial loading state (`statistics-loading`) only when `isLoadingStatistics && !statistics && !snapshot?.extended_statistics`, and background refresh spinner (`statistics-refreshing`) when `isLoadingStatistics && statistics !== null`.

    AVOID: Passing `replaySimTime` into `useSimAutoRefresh.simTime` or `scopeKey` during `REPLAY` mode, because Replay playback ticks at 10 Hz (`100ms` interval) and would spam `/api/simulation/.../statistics`.
    AVOID: Sharing one SKU filter state between High Bay Pallets and SCP Reserve Cases, because users often inspect different SKUs in High Bay vs Picking Reserve.
    USE: `resolveCurrentStatistics` and `useSimAutoRefresh` with `simTime: isReplayMode ? null : snapshot?.sim_time`.
  </action>
  <verify>
    cd warehouse_sim/frontend && npx tsc --noEmit
  </verify>
  <done>
    `STATISTICS_PATH` is exported in `routes.ts` and `StatisticsPage.tsx` compiles with zero strict TypeScript errors.
  </done>
</task>

<task type="auto">
  <name>Write comprehensive behavioral Vitest tests for StatisticsPage</name>
  <files>
    warehouse_sim/frontend/src/pages/__tests__/StatisticsPage.test.tsx
  </files>
  <action>
    Create `warehouse_sim/frontend/src/pages/__tests__/StatisticsPage.test.tsx` testing all KPI cards, all 3 charts, SKU filter interactions, LIVE updates, REPLAY mode synchronization, state/branch switching, and edge cases.

    Steps:
    1. Build realistic `WarehouseSnapshotPayload`, `ProfileWithStatesDTO` (with Root + Branched child state), and `SimulationStatisticsResponse` fixtures in the test file covering multiple timestamps (`t = 0, 60, 120`) and multiple SKUs (`SKU-1001`, `SKU-1002`, `SKU-2001`).
    2. Test behavioral scenarios:
       - Initial mount fetches statistics via `fetchStatistics({ simTime: undefined, maxPoints: 500 })`, renders all 5 KPI cards with exact counts (`high_bay_pallets_total`, `scp_reserve_cases_total`, `active_repacking_stations`, `active_tpos`, `active_picking_stations`), and renders all 3 `StatisticsLineChart` regions (`chart-high-bay-pallets`, `chart-scp-reserve-cases`, `chart-active-resources`).
       - `LIVE` 30 Hz WS freshness: updating `snapshot.extended_statistics` at a newer `sim_time` immediately updates KPI cards even before a new HTTP `/statistics` response arrives.
       - Interactive SKU filter pills on High Bay & SCP Reserve charts: clicking `hb-sku-filter-preset-clear`, `hb-sku-filter-preset-nonzero`, `hb-sku-filter-preset-top5`, `hb-sku-filter-preset-all`, `hb-sku-filter-total-toggle`, and individual `hb-sku-filter-sku-SKU-1001` updates `aria-pressed` and hides/shows the corresponding SVG series paths without affecting the SCP chart filter!
       - Resource chart series toggles: toggling `chart-active-resources-legend-active_tpos` hides/shows the TPO line cleanly.
       - `REPLAY` mode behavior: renders `statistics-replay-notice`, renders `REPLAY` dashed cursor on charts, updates KPI cards when `replaySimTime` changes across points (`t=0` -> `t=60`), and does NOT flood `fetchStatistics` on every `replaySimTime` scrub increment!
       - Branch / State switch behavior: displays `statistics-branch-badge` for a branched state (`parent_state_id != null`), and switching `activeStateId` triggers a fresh `fetchStatistics` call and resets SKU filters for the new state.
       - Edge cases: empty `series` renders empty-state boxes inside all 3 charts while keeping KPI cards intact; single-point `t = 0` renders single-point dot markers cleanly; `statistics-max-points-select` change and `statistics-refresh-btn` click re-fetch `fetchStatistics` with updated `maxPoints`.

    AVOID: Skipping interaction assertions or mocking `StatisticsLineChart` / `SkuFilterBar` away — render the real child components inside `MemoryRouter` so integration bugs between `StatisticsPage`, `SkuFilterBar`, and `StatisticsLineChart` are caught directly.
    USE: `@testing-library/react` `render`, `screen`, `fireEvent`, `within`, `act`, and `waitFor`.
  </action>
  <verify>
    cd warehouse_sim/frontend && npx tsc --noEmit && npx vitest run src/pages/__tests__/StatisticsPage.test.tsx
  </verify>
  <done>
    All tests in `StatisticsPage.test.tsx` pass completely with zero TypeScript errors.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `warehouse_sim/frontend/src/constants/routes.ts` exports `STATISTICS_PATH = '/statistics'`.
- [ ] `warehouse_sim/frontend/src/pages/StatisticsPage.tsx` renders 5 KPI cards and 3 interactive time-series charts with per-item SKU filters, LIVE WS sync, REPLAY cursor/scrub support without HTTP flood, and state/branch reset.
- [ ] `cd warehouse_sim/frontend && npx tsc --noEmit && npx vitest run src/pages/__tests__/StatisticsPage.test.tsx` passes with zero errors.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] Zero regressions across existing pages or hooks
