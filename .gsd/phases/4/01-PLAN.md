---
phase: 4
plan: 1
wave: 1
depends_on: []
files_modified:
  - warehouse_sim/frontend/src/utils/statistics.ts
  - warehouse_sim/frontend/src/utils/__tests__/statistics.test.ts
  - warehouse_sim/frontend/src/store/useSimStore.ts
  - warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "Pure utility functions in utils/statistics.ts safely extract sorted dynamic SKU item keys across current and time-series points, assign deterministic palette colors, compute NaN-safe time bounds and integer-friendly count Y-axis domains (including empty series, single-point t=0, and all-zero Y values), generate SVG line/area path strings, binary-search nearest TimelinePoint by sim_time, compute SKU preset selections (All, Non-Zero, Top N), and resolve LIVE vs REPLAY point-in-time ExtendedSimulationStatistics."
    - "useSimStore exposes statistics, isLoadingStatistics, and fetchStatistics({ simTime?, maxPoints? }) with stale-response protection across profile/state/branch switches and reset(), and clears stale statistics in createStateSwitchPatch, rewindToTime, and reset."
    - "All existing Vitest tests and TypeScript strict checks pass with zero regressions alongside comprehensive new behavioral tests in statistics.test.ts and useSimStore.test.ts."
  artifacts:
    - "warehouse_sim/frontend/src/utils/statistics.ts created with pure time-series chart geometry, SKU extraction, and LIVE/REPLAY KPI resolution helpers."
    - "warehouse_sim/frontend/src/utils/__tests__/statistics.test.ts created covering edge cases and transformation invariants."
    - "warehouse_sim/frontend/src/store/useSimStore.ts updated with statistics state, fetchStatistics action, and stale-clearing lifecycle hooks."
    - "warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts extended with fetchStatistics, state-switch, branch, rewind, and stale-response cancellation tests."
---

# Plan 4.1: Pure Statistics Data Utilities & Zustand Store Integration

## Objective
Create deterministic, NaN-safe pure data transformation and chart geometry utilities (`src/utils/statistics.ts`) and integrate `statistics` / `fetchStatistics` into `useSimStore.ts` so all 5 persisted time-series statistics (per-item & total High Bay Reserve pallets, per-item & total SCP Reserve cases, active repacking stations, active TPOs, active picking stations) stay synchronized across LIVE streaming, REPLAY scrubbing, state/profile switches, rewinds, and checkpoint branches.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/ROADMAP.md`
- `.gsd/phases/4/RESEARCH.md`
- `warehouse_sim/frontend/src/types/warehouse.ts`
- `warehouse_sim/frontend/src/services/api.ts`
- `warehouse_sim/frontend/src/utils/orderTimeline.ts`
- `warehouse_sim/frontend/src/store/useSimStore.ts`
- `warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts`

## Tasks

<task type="auto">
  <name>Create pure statistics transformation, axis-math, SKU-filter, and LIVE/REPLAY resolution utilities</name>
  <files>
    warehouse_sim/frontend/src/utils/statistics.ts
  </files>
  <action>
    Create `warehouse_sim/frontend/src/utils/statistics.ts` exporting pure, side-effect-free TypeScript helpers used by the statistics SVG charts and `StatisticsPage`.

    Steps:
    1. Define constants & types:
       - `SKU_SERIES_PALETTE`: 18+ distinct high-contrast hex colors suited to dark `#090D16` / `bg-slate-900` backgrounds (wrapping cleanly via `% SKU_SERIES_PALETTE.length` for arbitrary SKU counts).
       - `STATISTIC_SERIES_COLORS`: fixed semantic colors for aggregate/resource metrics (`highBayTotal: '#38bdf8'`, `scpCasesTotal: '#34d399'`, `activeRepacking: '#f59e0b'`, `activePicking: '#a78bfa'`, `activeTpos: '#2dd4bf'`).
       - `TimeDomain` (`minTime: number; maxTime: number; span: number; ticks: number[]`) and `CountYDomain` (`min: number; max: number; ticks: number[]`).
       - `ItemSeriesField = 'high_bay_pallets_by_item' | 'scp_reserve_cases_by_item'`.
       - `ResolvedStatisticsResult` (`stats: ExtendedSimulationStatistics; source: 'snapshot' | 'statistics_current' | 'series_point' | 'fallback'; effectiveSimTime: number`).
    2. Implement SKU key & preset selection helpers:
       - `extractSortedSkuKeys(series: TimelinePoint[], currentMap?: Record<string, number>, field?: ItemSeriesField): string[]`: gathers union of all keys across `currentMap` and each `pt[field]` (ignoring non-object/null entries), sorted deterministically via `a.localeCompare(b)`.
       - `getSkuColor(index: number): string`: deterministic color lookup with safe wrap-around (`SKU_SERIES_PALETTE[((index % len) + len) % len]`).
       - `selectNonZeroSkuKeys(series: TimelinePoint[], currentMap: Record<string, number> | undefined, itemKeys: string[], field: ItemSeriesField): string[]`: returns keys having `> 0` in `currentMap` or any `series` point.
       - `selectTopSkuKeys(series: TimelinePoint[], currentMap: Record<string, number> | undefined, itemKeys: string[], field: ItemSeriesField, limit = 5): string[]`: ranks SKUs by `(maxObservedValueInSeriesOrCurrent)` descending (tie-breaking alphabetically) and returns up to `limit` keys.
    3. Implement NaN-safe time domain, integer-friendly Y domain, SVG path, and binary-search helpers:
       - `computeStatisticsTimeDomain(series: TimelinePoint[], minSimTime?: number | null, maxSimTime?: number | null, activeTime?: number | null): TimeDomain`:
         - Resolves finite `minTime` (earliest of `minSimTime`, `series[0]?.sim_time`, or `0`) and finite `rawMax` (maximum across `maxSimTime`, `activeTime`, `series[last]?.sim_time`, and `minTime`).
         - When `rawMax <= minTime` (e.g., empty `series` or single-point `t = 0`), sets `maxTime = minTime + 60` so `span >= 60` (`>= 1`) and `xScale` never divides by zero.
         - Computes up to ~7 clean ticks using `[1, 2, 5, 10, 30, 60, 120, 300, 600, 1800, 3600, 7200, 14400, 28800, 86400]`.
       - `computeCountYDomain(values: number[]): CountYDomain`:
         - Filters finite `>= 0` numbers; computes `rawMax = filtered.length > 0 ? Math.max(...filtered, 0) : 0`.
         - When `rawMax === 0`, returns `{ min: 0, max: 1, ticks: [0, 1] }`.
         - Otherwise picks the smallest integer nice step from `[1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 5000, 10000, 20000, 50000, 100000]` yielding `<= 5` intervals (`Math.ceil(rawMax / step) <= 5`), returning `max = step * intervals` and integer `ticks = [0, step, ..., max]`.
       - `buildPolylinePath(coords: Array<{ x: number; y: number }>): string`: returns `""` for 0 coords, `"M x y"` for 1 coord, and `"M x0 y0 L x1 y1 ..."` for 2+ coords (all finite formatted to 2 decimal places).
       - `buildAreaPath(coords: Array<{ x: number; y: number }>, baselineY: number): string`: returns `""` for `< 2` coords; otherwise closes path down to `baselineY` cleanly.
       - `findNearestPointIndex(series: TimelinePoint[], targetSimTime: number): number`: binary-searches sorted `series` (`-1` if empty, `0` if 1 point or before start, `length - 1` if past end, nearest neighbor otherwise).
    4. Implement LIVE/REPLAY KPI resolution:
       - `deriveSnapshotFallbackStatistics(snapshot: WarehouseSnapshotPayload | null): ExtendedSimulationStatistics`: builds safe `ExtendedSimulationStatistics` from `snapshot.high_bay_zone` (including `sku_breakdown` map), `snapshot.scp_reserve_zone.total_cases ?? 0`, `snapshot.scp_reserve_zone.sku_case_counts ?? {}`, non-`IDLE` `(snapshot.repacking_stations ?? [])` / `(snapshot.picking_stations ?? [])` counts, and unique non-null `tpo_id` count across `Object.values(snapshot.corridors ?? {})` (guarding `corridor?.in_transit_lus ?? []` and `corridor?.queued_lus ?? []` safely for partial test fixtures).
       - `resolveCurrentStatistics(params: { snapshot: WarehouseSnapshotPayload | null; statistics: SimulationStatisticsResponse | null; mode: SimMode; replaySimTime: number | null }): ResolvedStatisticsResult`:
         - Resolves `effectiveSimTime` (`mode === 'REPLAY' ? (replaySimTime ?? snapshot?.sim_time ?? statistics?.sim_time ?? 0) : (snapshot?.sim_time ?? statistics?.sim_time ?? 0)`).
         - In `LIVE` mode: prefers `snapshot.extended_statistics` when present and (`!statistics` or `snapshot.sim_time >= statistics.sim_time`), else `statistics.current`, else `deriveSnapshotFallbackStatistics(snapshot)`.
         - In `REPLAY` mode: prefers `snapshot.extended_statistics` when `snapshot.mode === 'REPLAY'` and `Math.abs(snapshot.sim_time - effectiveSimTime) < 0.05`, else nearest `TimelinePoint` in `statistics.series` via `findNearestPointIndex` (defaulting missing optional `TimelinePoint` extended fields with `?? 0` / `?? {}`), else `statistics?.current ?? snapshot?.extended_statistics ?? deriveSnapshotFallbackStatistics(snapshot)`.
         - Also export `getPointStatisticNumber(point: TimelinePoint, key: 'high_bay_pallets_total' | 'scp_reserve_cases_total' | 'active_repacking_stations' | 'active_tpos' | 'active_picking_stations'): number` and `getPointItemCount(point: TimelinePoint, field: ItemSeriesField, itemNumber: string): number` so chart renderers handle optional fields uniformly.

    AVOID: Duplicating `HH:MM:SS` formatting logic — import `formatTimelineTime` from `'./orderTimeline'`.
    AVOID: Calling `Math.max(...largeArray)` directly on huge arrays without a loop or guarding empty arrays, and never divide by `(maxTime - minTime)` without `Math.max(..., 1)`.
    USE: Pure functions with explicit types so every calculation can be unit-tested deterministically without DOM rendering.
  </action>
  <verify>
    cd warehouse_sim/frontend && npx tsc --noEmit
  </verify>
  <done>
    `warehouse_sim/frontend/src/utils/statistics.ts` compiles cleanly with strict TypeScript (`tsc --noEmit` exits 0).
  </done>
</task>

<task type="auto">
  <name>Create comprehensive unit tests for statistics utilities in statistics.test.ts</name>
  <files>
    warehouse_sim/frontend/src/utils/__tests__/statistics.test.ts
  </files>
  <action>
    Write thorough Vitest behavioral and edge-case tests in `warehouse_sim/frontend/src/utils/__tests__/statistics.test.ts` validating every helper exported from `../statistics`.

    Steps:
    1. Test `extractSortedSkuKeys` & `getSkuColor`:
       - Extracts sorted union across `current` and multiple `series` points where early points have empty `{}` and later points introduce new SKUs.
       - Handles 18+ SKUs (`SKU-HT-101`..`SKU-HT-306`) without color collisions on index lookup and safe wrap-around (`getSkuColor(25)` returns valid hex string).
    2. Test `selectNonZeroSkuKeys` and `selectTopSkuKeys`:
       - Correctly distinguishes all-zero SKUs vs SKUs that had non-zero counts mid-series even if currently `0`.
       - Ranks Top N SKUs by peak count descending with alphabetical tie-breaking.
    3. Test `computeStatisticsTimeDomain` and `computeCountYDomain`:
       - Empty `series` returns valid non-`NaN` `[0, 60]` domain and monotonic ticks.
       - Single-point `t = 0` genesis state (`min_sim_time = 0, max_sim_time = 0`) sets `span >= 60` (`x = 0` valid, zero division impossible).
       - `activeTime` ahead of `max_sim_time` expands domainMax so live/replay playhead never overflows right edge.
       - `computeCountYDomain([])` and `computeCountYDomain([0, 0, 0])` return `{ min: 0, max: 1, ticks: [0, 1] }` with strictly integer ticks (no `0.25`/`0.5` fractional ticks).
       - Non-zero discrete counts (`[0, 3, 7]`, `[12, 480]`) always produce integer ticks starting at `0` covering `rawMax`.
    4. Test `findNearestPointIndex`, `buildPolylinePath`, and `buildAreaPath`:
       - Binary search returns `-1` for empty, `0` for single point or `< first`, `last` for `> last`, and exact closest index for interior timestamps.
       - Single-point `buildPolylinePath` yields `"M x y"`, `buildAreaPath` yields `""` for `< 2` points and closed polygon for `>= 2`.
    5. Test `resolveCurrentStatistics`:
       - In `LIVE` mode, prefers fresher 30 Hz `snapshot.extended_statistics` over older `statistics.current`, and falls back to `statistics.current` when `snapshot.extended_statistics` is absent.
       - In `REPLAY` mode, uses `snapshot.extended_statistics` when scrubbed snapshot timestamp matches `replaySimTime`, and falls back to nearest `series` point when `snapshot` is missing or lagging `replaySimTime`.
       - Legacy snapshot fallback derives High Bay pallets, SCP cases, non-IDLE stations, and unique corridor TPOs cleanly when `extended_statistics` is omitted.

    AVOID: Tautological assertions (checking only `toBeDefined()`) — assert concrete numerical bounds, exact tick arrays, exact SKU ordering, and exact resolved KPI counts.
    USE: Pure Vitest `describe`/`it`/`expect` without mocking the module under test.
  </action>
  <verify>
    cd warehouse_sim/frontend && npx tsc --noEmit && npx vitest run src/utils/__tests__/statistics.test.ts
  </verify>
  <done>
    All tests in `src/utils/__tests__/statistics.test.ts` pass and `tsc --noEmit` exits 0.
  </done>
</task>

<task type="auto">
  <name>Add statistics state, fetchStatistics action, and stale-clearing guards in useSimStore</name>
  <files>
    warehouse_sim/frontend/src/store/useSimStore.ts
    warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts
  </files>
  <action>
    Extend `warehouse_sim/frontend/src/store/useSimStore.ts` to hold and fetch `SimulationStatisticsResponse`, clear stale statistics across state/branch/rewind/reset boundaries, and add behavioral tests to `useSimStore.test.ts`.

    Steps:
    1. In `warehouse_sim/frontend/src/store/useSimStore.ts`:
       - Import `SimulationStatisticsResponse` from `'../types/warehouse'`.
       - Add to `SimState` & `initialState`:
         - `statistics: SimulationStatisticsResponse | null;` (default `null`)
         - `isLoadingStatistics: boolean;` (default `false`)
       - Add to `SimActions`:
         - `fetchStatistics: (options?: { simTime?: number; maxPoints?: number }) => Promise<SimulationStatisticsResponse | null>;`
       - Add module-level `let statisticsFetchSeq = 0;` (incremented in `reset`, `createStateSwitchPatch` callers, and `rewindToTime`) alongside existing `storeResetSeq`.
       - Clear `statistics: null, isLoadingStatistics: false` inside:
         - `createStateSwitchPatch` (which automatically covers `loadProfile`, `createNewSavestate`, `branchFromCheckpoint`, `branchAtTime`, and WS `stateChanged`).
         - `rewindToTime` state reset block (`lines 761-773`).
         - `reset()` (already restores `initialState`).
       - Implement `fetchStatistics(options?: { simTime?: number; maxPoints?: number })`:
         - Early return `null` when `!activeProfileId`.
         - Capture `activeProfileId`, `activeStateId`, `fetchSeq = ++statisticsFetchSeq`, and `resetSeq = storeResetSeq`.
         - Set `{ isLoadingStatistics: true, lastError: null }`.
         - Call `api.getStatistics(activeProfileId, { stateId: activeStateId || undefined, simTime: options?.simTime, maxPoints: options?.maxPoints })`.
         - On resolve, check `fetchSeq === statisticsFetchSeq && resetSeq === storeResetSeq && get().activeProfileId === activeProfileId && get().activeStateId === activeStateId`; if still current, set `{ statistics, isLoadingStatistics: false }` and return `statistics`; if stale, return `null` without overwriting newer state!
         - On reject, apply the same currency guard before setting `{ isLoadingStatistics: false, lastError: message }`, and return `null`.
    2. In `warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts`:
       - Verify `initialState` sets `statistics: null` and `isLoadingStatistics: false`.
       - Verify `fetchStatistics` calls `api.getStatistics(activeProfileId, { stateId, simTime, maxPoints })` (including `simTime: 0`), toggles `isLoadingStatistics`, and stores `statistics`.
       - Verify stale-response guard: if `loadProfile`, `branchFromCheckpoint`, or `reset` switches `activeStateId` while an earlier `fetchStatistics` request is still pending, resolving the earlier request does NOT overwrite `statistics` or `isLoadingStatistics`.
       - Verify `branchFromCheckpoint`, `rewindToTime`, and WS `stateChanged` clear stale `statistics`.
       - Verify error handling sets `lastError` and resets `isLoadingStatistics: false` safely.

    AVOID: Overwriting `statistics` when a slow HTTP `/statistics` response resolves after the user has switched states, branched, or reset the store.
    USE: The `fetchSeq` + `storeResetSeq` + `activeProfileId`/`activeStateId` currency check established by `fetchOrdersConfig` / `fetchZoneDetail` in `useSimStore.ts`.
  </action>
  <verify>
    cd warehouse_sim/frontend && npx tsc --noEmit && npx vitest run src/utils/__tests__/statistics.test.ts src/store/__tests__/useSimStore.test.ts
  </verify>
  <done>
    `useSimStore.ts` exposes `statistics`, `isLoadingStatistics`, and `fetchStatistics` with stale guards and state-switch resets; `statistics.test.ts` and `useSimStore.test.ts` pass completely with zero TypeScript errors.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `warehouse_sim/frontend/src/utils/statistics.ts` handles empty series, single-point `t = 0`, all-zero counts, dynamic 8/18+ SKU keys, binary search nearest point, and LIVE/REPLAY KPI resolution without `NaN` or division-by-zero.
- [ ] `warehouse_sim/frontend/src/store/useSimStore.ts` exposes `statistics`, `isLoadingStatistics`, and `fetchStatistics` with stale-response cancellation and state-switch/rewind/reset cleanup.
- [ ] `cd warehouse_sim/frontend && npx tsc --noEmit && npx vitest run src/utils/__tests__/statistics.test.ts src/store/__tests__/useSimStore.test.ts` passes cleanly.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] Zero regressions in existing Vitest store tests
