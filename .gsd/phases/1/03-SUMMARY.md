---
phase: 1
plan: "03"
completed_at: 2026-11-20T08:45:00+01:00
duration_minutes: 4
---

# Summary: Plan 1.3 — Multi-Lane `OrderTimelineChart` & `EntityInspector` Stage Instance UI

## Results
- `3/3` tasks completed
- All verifications passed (`tsc --noEmit`, `vitest run` `20/20` files / `256/256` tests, `vite build`)

## Tasks Completed
| Task | Description | Commit | Status |
|------|-------------|--------|--------|
| 1 | Render multi-lane vertical sub-tracks and compact labels in `OrderTimelineChart.tsx` | `cfb9211` | ✅ |
| 2 | Add PIO stage-instance & linked RPO/TPO inspection view in `EntityInspector.tsx` | `571b1b3` | ✅ |
| 3 | Add multi-lane and multi-instance Vitest tests in `OrderTimelinePage.test.tsx` and `EntityInspector.test.tsx` | `a3541fb` | ✅ |

## Deviations Applied
None — executed as planned.

## Files Changed
- `warehouse_sim/frontend/src/components/orders/OrderTimelineChart.tsx` — Integrated `computeOrderRowLayout(order, bounds, currentSimTime)` to size each row (`rowHeightPx`), added subtle sub-lane indicator (`order-lane-count-{pio_number}`) in the sticky left column and horizontal guide bands in multi-lane rows, replaced the centered single-track `top-1/2 -translate-y-1/2` bar list with per-lane vertical positioning (`topPx`, `heightPx`), unique `reactKey`/`data-testid` (`lane.testId`), compact `lane.barLabel`, enriched tooltips, and adjacent labels for narrow bars (`widthPct < 10 && leftPct < 88`) while keeping SLA markers, playhead, replay cursor, and sticky column aligned.
- `warehouse_sim/frontend/src/components/EntityInspector.tsx` — Added `formatOptionalSimTime` and `StageInstanceRow` helper, plus conditional `section-pio-stage-instances` inside `section-order-lineage` for `PIO` entities when `order_lineage.linked_rpos` or `order_lineage.shipping_tpos` is non-empty, rendering status badges, station/zone/case metadata, timestamps, and `Inspect` buttons invoking `selectEntity(..., 'RPO' | 'TPO')`.
- `warehouse_sim/frontend/src/pages/__tests__/OrderTimelinePage.test.tsx` — Added tests verifying canonical 5-lane vertical separation (`PLANNED`, `REPACKING`, `PICKING`, `SHIPPING`, `SHIPPED`) on `PIO-001` and overlapping stages, and multi-instance rendering (`PIO-MULTI` with 2 `REPACKING` RPOs, 1 `PICKING`, 2 `SHIPPING` TPOs), zero `console.error` duplicate-key warnings, unique `data-testid`s, compact labels, aligned SLA marker/playhead, and `onSelectOrder` click handling.
- `warehouse_sim/frontend/src/components/__tests__/EntityInspector.test.tsx` — Added `test_inspector_renders_pio_stage_instances_with_rpo_and_tpo_drill_down` verifying `section-pio-stage-instances` metadata rendering and `selectEntity(..., 'RPO')` / `selectEntity(..., 'TPO')` drill-down callbacks.

## Verification
- `warehouse_sim/frontend/node_modules/.bin/tsc -p warehouse_sim/frontend/tsconfig.json --noEmit`: ✅ Passed (exit 0)
- `npm --prefix warehouse_sim/frontend run test -- src/pages/__tests__/OrderTimelinePage.test.tsx src/__tests__/App.test.tsx`: ✅ Passed (`2` files, `31/31` tests)
- `npm --prefix warehouse_sim/frontend run test -- src/components/__tests__/EntityInspector.test.tsx`: ✅ Passed (`1` file, `12/12` existing tests before Task 3 addition)
- `npm --prefix warehouse_sim/frontend run verify` (`tsc --noEmit && vitest run && vite build`): ✅ Passed (`20` test files, `256/256` tests including `10/10` in `OrderTimelinePage.test.tsx` and `13/13` in `EntityInspector.test.tsx`; `vite build` built `1519` modules in `2.44s`)

## Must-Haves Check
- [x] `OrderTimelineChart.tsx` renders each stage type (`PLANNED`, `REPACKING`, `PICKING`, `SHIPPING`, `SHIPPED`, `BLOCKED`) on its own vertical sub-lane without `top-1/2 -translate-y-1/2` overlap.
- [x] Multiple instances of the same stage on a single PIO render on separate sub-lanes with unique React keys, `data-testid`s, and compact labels while sticky column, SLA markers, and playhead remain aligned.
- [x] `EntityInspector.tsx` displays PIO linked RPO and shipping TPO instances with drill-down.
- [x] Full frontend `tsc --noEmit`, `vitest run`, and `vite build` pass.

## Deferred
None.
