---
phase: 4
plan: 1
completed_at: 2026-11-20T17:59:50+01:00
duration_minutes: 5
---

# Summary: Plan 4.1 — Pure Statistics Data Utilities & Zustand Store Integration

## Results
- `3/3` tasks completed cleanly and committed atomically.
- Strict TypeScript check (`tsc -p warehouse_sim/frontend/tsconfig.json --noEmit`) passed with exit code 0.
- Full frontend Vitest suite passed (`22` test files, `303` tests passed, zero regressions), including `10` new utility unit tests and `4` new Zustand store statistics lifecycle tests (`34` total store tests).
- Pre-existing modified SQLite shared-memory/WAL files (`warehouse_sim/src/data/warehouse_sim.db-shm`, `warehouse_sim/src/data/warehouse_sim.db-wal`) and `.gsd/STATE.md` were left untouched.

## Tasks Completed
| Task | Description | Commit | Status |
|------|-------------|--------|--------|
| 1 | Create pure statistics transformation, axis-math, SKU-filter, and LIVE/REPLAY resolution utilities | `192ea19` | ✅ |
| 2 | Create comprehensive unit tests for statistics utilities in `statistics.test.ts` | `9de2e03` | ✅ |
| 3 | Add `statistics` state, `fetchStatistics` action, and stale-clearing guards in `useSimStore` | `a6abfeb` | ✅ |

## Deviations Applied
None — executed as planned.

## Files Changed
- `warehouse_sim/frontend/src/utils/statistics.ts` — Created pure side-effect-free statistics helpers (`SKU_SERIES_PALETTE` with 20 dark-theme colors, `STATISTIC_SERIES_COLORS`, `extractSortedSkuKeys`, `getSkuColor`, `selectNonZeroSkuKeys`, `selectTopSkuKeys`, `computeStatisticsTimeDomain`, `computeCountYDomain`, `buildPolylinePath`, `buildAreaPath`, `findNearestPointIndex`, `getPointStatisticNumber`, `getPointItemCount`, `deriveSnapshotFallbackStatistics`, `resolveCurrentStatistics`, and re-exported `formatTimelineTime` from `./orderTimeline`).
- `warehouse_sim/frontend/src/utils/__tests__/statistics.test.ts` — Created 10 Vitest test cases covering dynamic 18+ SKU extraction and color wrap-around, non-zero & Top-N preset selection, empty/single-point `t=0`/ahead-of-max time domain bounds, integer-only count Y-domains including all-zero fallback, binary search, SVG polyline/area path generation, optional field defaults, and LIVE/REPLAY/fallback KPI resolution.
- `warehouse_sim/frontend/src/store/useSimStore.ts` — Added `statistics: SimulationStatisticsResponse | null` and `isLoadingStatistics: boolean` to `SimState` and `initialState`, added `fetchStatistics` with `statisticsFetchSeq`/`storeResetSeq`/`activeProfileId`/`activeStateId` stale-response protection, and cleared stale `statistics` in `createStateSwitchPatch`, `rewindToTime`, and `reset`.
- `warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts` — Added 4 Vitest test cases covering `statistics` initial state, `fetchStatistics` option forwarding (including `simTime: 0`), stale response cancellation across `loadProfile`/`branchFromCheckpoint`/`reset`/overlapping fetches, stale cleanup across `branchFromCheckpoint`/`rewindToTime`/WebSocket `stateChanged`, and clean error handling without stale rejection leaks.

## Verification
- `./warehouse_sim/frontend/node_modules/.bin/tsc -p warehouse_sim/frontend/tsconfig.json --noEmit`: ✅ Passed (exit code 0)
- `npm --prefix warehouse_sim/frontend test -- src/utils/__tests__/statistics.test.ts`: ✅ Passed (`1` file, `10` tests passed)
- `npm --prefix warehouse_sim/frontend test -- src/utils/__tests__/statistics.test.ts src/store/__tests__/useSimStore.test.ts`: ✅ Passed (`2` files, `44` tests passed)
- `npm --prefix warehouse_sim/frontend test`: ✅ Passed (`22` files, `303` tests passed)

## Must-Haves Confirmed
- [x] `warehouse_sim/frontend/src/utils/statistics.ts` handles empty series, single-point `t = 0`, all-zero counts, dynamic 8/18+ SKU keys, binary search nearest point, and LIVE/REPLAY KPI resolution without `NaN` or division-by-zero.
- [x] `warehouse_sim/frontend/src/store/useSimStore.ts` exposes `statistics`, `isLoadingStatistics`, and `fetchStatistics` with stale-response cancellation and state-switch/rewind/reset cleanup.
- [x] TypeScript strict check and Vitest suites (`statistics.test.ts`, `useSimStore.test.ts`, and full frontend suite) pass cleanly with zero regressions.
