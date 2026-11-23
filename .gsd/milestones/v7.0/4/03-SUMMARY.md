---
phase: 4
plan: 3
completed_at: 2026-11-21T01:16:30+01:00
duration_minutes: 5
---

# Summary: Plan 4.3 — `/statistics` Route Constant & `StatisticsPage` Implementation

## Results
- 2 tasks completed (`2/2`)
- All verifications passed (`tsc --noEmit` exit 0, `8/8` `StatisticsPage.test.tsx` tests passed, `324/324` full frontend Vitest tests across `24` files passed)
- Zero regressions across existing pages, hooks, or components; pure React + SVG implementation preserved

## Tasks Completed
| Task | Description | Commit | Status |
|------|-------------|--------|--------|
| 1 | Add `STATISTICS_PATH` route constant and implement `StatisticsPage.tsx` | `ec2cf58` | ✅ |
| 2 | Write comprehensive behavioral Vitest tests for `StatisticsPage` | `d8712fd` | ✅ |

## Deviations Applied
None — executed as planned (inspected and verified pre-staged Task 1 changes from the interrupted prior attempt in `routes.ts` and `StatisticsPage.tsx`, committed Task 1, then implemented and verified Task 2).

## Files Changed
- `warehouse_sim/frontend/src/constants/routes.ts` - Exported `STATISTICS_PATH = '/statistics'` alongside `ORDER_TIMELINE_PATH`.
- `warehouse_sim/frontend/src/pages/StatisticsPage.tsx` - Implemented the full-page `/statistics` view with top navigation/status header (`← Back to Overview`, profile/state pill, conditional `statistics-branch-badge` for branched states, conditional `statistics-replay-notice`, `Sim Time` readout, `Max Points` selector `200 | 500 | 1500`, and manual `Refresh` button), 5 KPI summary cards (`kpi-high-bay-pallets`, `kpi-scp-reserve-cases`, `kpi-active-repacking`, `kpi-active-tpos`, `kpi-active-picking`), 3 interactive `StatisticsLineChart` panels (`chart-high-bay-pallets`, `chart-scp-reserve-cases`, `chart-active-resources`), independent `hbFilter` and `scpFilter` `SkuFilterBar` state machines that reset cleanly on `${activeProfileId}|${activeStateId}` switches, `useSimAutoRefresh` configured with `simTime: isReplayMode ? null : snapshot?.sim_time` to prevent HTTP `/statistics` floods during REPLAY scrubbing, LIVE 30 Hz `snapshot.extended_statistics` resolution via `resolveCurrentStatistics`, and initial/background loading indicators.
- `warehouse_sim/frontend/src/pages/__tests__/StatisticsPage.test.tsx` - Added 8 behavioral Vitest tests rendering real `StatisticsPage`, `SkuFilterBar`, and `StatisticsLineChart` components inside `MemoryRouter` covering mount fetch & all 5 KPI cards + 3 SVG charts, LIVE 30 Hz `snapshot.extended_statistics` updates, independent High Bay & SCP Reserve SKU filter presets (`Clear`, `Non-Zero`, `Top 5`, `All`, `Total`, individual SKU pills), Active Stations & TPOs legend toggles, `REPLAY` notice & dashed cursor with `replaySimTime` KPI tracking without HTTP `/statistics` floods + plot click-to-scrub, branched state badge & state/branch switch refetch + filter reset, empty `series` & single-point `t = 0` dot markers without `NaN` + `maxPoints`/manual refresh, and initial/background loading indicators + hover tooltip inspection.

## Verification
- `warehouse_sim/frontend/node_modules/.bin/tsc -p warehouse_sim/frontend/tsconfig.json --noEmit`: ✅ Passed (exit 0)
- `npm --prefix warehouse_sim/frontend test -- src/pages/__tests__/StatisticsPage.test.tsx`: ✅ Passed (`1` file, `8/8` tests passed in `359ms`)
- `npm --prefix warehouse_sim/frontend test`: ✅ Passed (`24` files, `324/324` tests passed in `4.50s` total run)

## Deferred
None.
