---
phase: 4
plan: 05
completed_at: 2026-11-17T23:14:30+01:00
duration_minutes: 3
---

# Summary: Plan 4.05 — Fix Active-Station `ZoneDetailResponse` Crashes in Zones 2 & 4

## Results
- 2 tasks completed (`sim_service.get_zone_detail` fix for `RepackingOrder` and `PickingOrder` serialization, plus active-station backend API and frontend null-`customer_number` regression tests)
- All Must-Haves and verification gates passed cleanly (`63 passed` in backend API/schema `pytest`, `0` TS errors, `17/17` Vitest test files / `185/185` tests passed, and `vite build` passed)

## Tasks Completed
| Task | Description | Commit | Status |
|------|-------------|--------|--------|
| 1 | Fix non-existent `RepackingOrder.cases_yielded` and `PickingOrder.customer_number` lookups in `sim_service.get_zone_detail` | `2bd4be2` | ✅ |
| 2 | Add active-station Zone 2 & Zone 4 API regression tests and null-`customer_number` frontend view test | `d437735` | ✅ |

## Deviations Applied
None — executed as planned.

## Files Changed
- `warehouse_sim/src/services/sim_service.py` — Updated `SimulationManager.get_zone_detail` in `ZONE_2_REPACKING` to compute `effective_layers` (`c.progress_completed if c else rpo.layers_completed`) and `cases_per_layer` (`rpo.cases_to_yield // rpo.layers_to_repack` when `rpo.layers_to_repack` is truthy), deriving `cases_yielded` as `effective_layers * cases_per_layer` and setting `layers_completed` to `effective_layers`; updated `ZONE_4_PICKING` to use `getattr(pio, "customer_number", None)` instead of direct `pio.customer_number` access.
- `warehouse_sim/tests/test_api_routes.py` — Added `test_get_zone_detail_active_repacking_and_picking_stations` stepping a `default_warehouse` simulation with 10 generated orders until both Repacking (`ZONE_2_REPACKING`) and Picking (`ZONE_4_PICKING`) stations have active orders, verifying HTTP 200 responses, integer `layers_completed`/`cases_yielded` and `cases_picked`/`cases_required`, `customer_number is None`, `/entities/{active_order_id}` HTTP 200 lookups, and `?sim_time=` replay HTTP 200 queries at active timestamps.
- `warehouse_sim/frontend/src/components/zone-detail/__tests__/ZoneDetailViews.test.tsx` — Added a Zone 4 regression test verifying `PickingDetailView` renders cleanly when `order_details.customer_number` is `null` (omitting `Customer:` while displaying `Cases: 4 / 12` and clickable PIO link `PIO-000001`).

## Verification
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_api_routes.py warehouse_sim/tests/test_backend_schemas.py -q` (post-Task 1): ✅ Passed (`62 passed, 5 warnings in 14.87s`)
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_api_routes.py warehouse_sim/tests/test_backend_schemas.py -q` (post-Task 2): ✅ Passed (`63 passed, 5 warnings in 26.65s`)
- `npm --prefix warehouse_sim/frontend run verify` (`tsc --noEmit && vitest run && vite build`): ✅ Passed (`0` TS errors, `17 passed (17)` test files / `185 passed (185)` tests in `6.45s`, `1516 modules transformed`, production bundle built to `dist/` in `2.41s`)

## Deferred
- None (full `warehouse_sim/.venv/bin/pytest` suite and live browser E2E verification are scheduled in Phase 5).
