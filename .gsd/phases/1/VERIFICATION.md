---
phase: 1
verified: "2026-11-20T09:23:42+01:00"
status: passed
score: 12/12 must-haves verified
is_re_verification: false
---

# Phase 1 Verification — Multi-Lane & Multi-Instance Order Timeline (`v6.0`)

## Must-Haves

### Truths
| # | Truth | Status | Evidence |
|---|-------|--------|----------|
| 1 | `OrderTimelineStage` (Pydantic) exposes optional backward-compatible instance metadata (`instance_id`, `label`, `entity_id`, `entity_code`) defaulting to `None`. | ✓ VERIFIED | `warehouse_sim/backend/schemas.py:397-408`; `TestOrderTimelineSchemas` in `warehouse_sim/tests/test_backend_schemas.py:534-582` passed inside `pytest` (`160 passed`). |
| 2 | `SimulationManager.get_order_timeline` emits one separate `REPACKING` `OrderTimelineStage` per linked `RepackingOrder` and one separate `SHIPPING` stage per Corridor D `TransportOrder` (plus a separate zero-duration `SHIPPED` completion milestone) instead of collapsing into `[min(start), max(end)]`. | ✓ VERIFIED | `warehouse_sim/src/services/sim_service.py:1948-2392`; `TestOrderTimelineMultiInstance` (`warehouse_sim/tests/test_sim_service.py:638-1147`), `test_get_order_timeline_multi_rpo_exact_order` (`warehouse_sim/tests/test_api_routes.py:679-771`), and `test_e2e_multi_rpo_order_timeline_instances` (`warehouse_sim/tests/test_e2e_digital_twin.py:1161-1344`) all passed. |
| 3 | All existing `OrderTimelineItem` summary fields (`repacking_start_time`, `repacking_end_time`, `picking_start_time`, `picking_end_time`, `shipped_sim_time`, `linked_rpo_count`, `counts_by_stage`) remain intact and consistent with emitted stage instances (preserving `0.0` timestamps). | ✓ VERIFIED | `_first_present` (`is not None`) and summary calculations at `sim_service.py:1913-1917, 2032-2095, 2395-2439`; verified by `test_zero_repacking_start_time_preserved_on_planned_stage` (`test_sim_service.py:1072-1147`) and `test_mixed_completed_and_active_rpos_keep_repacking_end_none` (`test_sim_service.py:789-927`). |
| 4 | `EntityInspectorDetail` for PIO entities includes `linked_rpos` and `shipping_tpos` instance records in `order_lineage`. | ✓ VERIFIED | `warehouse_sim/backend/runtime.py:628-714`; verified via `test_get_order_timeline_multi_rpo_exact_order`, `test_e2e_multi_rpo_order_timeline_instances`, and live `/orders` `EntityInspector` (`5` RPO + `1` TPO inspect buttons rendered). |
| 5 | Frontend `OrderTimelineStage` TypeScript interface includes optional nullable `instance_id`, `label`, `entity_id`, `entity_code` while keeping legacy shapes and `EntityInspectorDetail.order_lineage` compatible. | ✓ VERIFIED | `warehouse_sim/frontend/src/types/warehouse.ts:505-515`; verified by `warehouse.test.ts:467-537` (`8/8` passed) and `tsc -p warehouse_sim/frontend/tsconfig.json --noEmit` (exit `0`). |
| 6 | `orderTimeline.ts` computes deterministic per-row vertical sub-lane layouts (`STAGE_LANE_ORDER`, `computeOrderRowLayout`, `getStageBarTestId`) while keeping `computeStageSegmentStyle`, `computeTimelineBounds`, and `filterOrdersForDisplay` backward-compatible. | ✓ VERIFIED | `warehouse_sim/frontend/src/utils/orderTimeline.ts:242-471`; verified by `orderTimeline.test.ts:299-564` (`19/19` passed). |
| 7 | `OrderTimelineChart` renders every visible stage type (`PLANNED`, `REPACKING`, `PICKING`, `SHIPPING`, `SHIPPED`, `BLOCKED`) on its own non-overlapping vertical sub-lane instead of `top-1/2 -translate-y-1/2`. | ✓ VERIFIED | `warehouse_sim/frontend/src/components/orders/OrderTimelineChart.tsx:219-399` (no `top-1/2 -translate-y-1/2` on stage bars); verified by `OrderTimelinePage.test.tsx:664-736` (`10/10` passed) and live Chrome DOM rects (`543..565` through `767..789`). |
| 8 | Multi-lane PIO rows render multiple instances of the same stage on separate sub-lanes with compact labels, unique React keys, and unique `data-testid`s while keeping sticky left column, SLA markers, and full-height playhead/replay cursor aligned. | ✓ VERIFIED | `OrderTimelineChart.tsx:249-398`; `OrderTimelinePage.test.tsx:738-882` (0 `console.error` warnings) and live headless Chrome verification on `PIO-000599` (`9 lanes`, 5 distinct `REPACKING` RPO bars, `slaRect.height=252`, `playheadRect.height=265`, sticky column `left=80` unchanged at `scrollLeft=240` under `2x` zoom). |
| 9 | `EntityInspector` renders linked RPOs and shipping TPOs for inspected PIOs (`section-pio-stage-instances`) with timings and one-click RPO/TPO drill-down. | ✓ VERIFIED | `warehouse_sim/frontend/src/components/EntityInspector.tsx:88-138, 217-230, 1027-1130`; `EntityInspector.test.tsx:609-713` (`13/13` passed) and live Chrome click-through opening `EntityInspector` with `btn-inspect-pio-rpo-*` and `btn-inspect-pio-tpo-*`. |
| 10 | End-to-end multi-SKU exact PIO requiring multiple RPOs executes through physical simulation and emits non-collapsed `REPACKING` instances plus separate `SHIPPING` and `SHIPPED` stages across LIVE, `state_id`, and `REPLAY` `/state` queries. | ✓ VERIFIED | `warehouse_sim/tests/test_e2e_digital_twin.py:1161-1344` passed inside targeted `pytest` run (`10/10` in file). |
| 11 | Frontend TypeScript typecheck, full Vitest suite, and Vite production build pass with zero errors. | ✓ VERIFIED | `tsc -p warehouse_sim/frontend/tsconfig.json --noEmit` (exit `0`), `npm --prefix warehouse_sim/frontend run test` (`20/20` files, `256/256` tests in `7.77s`), `npm --prefix warehouse_sim/frontend run build` (`1519` modules built in `2.66s`). |
| 12 | Targeted backend `pytest` suites (all 5 files covering schemas, `sim_service`, API routes, PIO orders, and E2E) and live `/orders` full-stack verification pass with zero errors. | ✓ VERIFIED | `pytest` on `test_backend_schemas.py`, `test_sim_service.py`, `test_api_routes.py`, `test_e2e_digital_twin.py`, `test_api_pio_orders.py`: `160 passed, 9 warnings in 140.88s`; live `uvicorn` + `vite preview` + headless Chrome `/orders` check exited `0` with `consoleErrors: []`, `pageExceptions: []`, `httpErrors: []`. |

### Artifacts
| Path | Exists | Substantive | Wired |
|------|--------|-------------|-------|
| `warehouse_sim/backend/schemas.py` | ✓ | ✓ | ✓ |
| `warehouse_sim/src/services/sim_service.py` | ✓ | ✓ | ✓ |
| `warehouse_sim/backend/runtime.py` | ✓ | ✓ | ✓ |
| `warehouse_sim/backend/routes.py` | ✓ | ✓ | ✓ |
| `warehouse_sim/frontend/src/types/warehouse.ts` | ✓ | ✓ | ✓ |
| `warehouse_sim/frontend/src/utils/orderTimeline.ts` | ✓ | ✓ | ✓ |
| `warehouse_sim/frontend/src/components/orders/OrderTimelineChart.tsx` | ✓ | ✓ | ✓ |
| `warehouse_sim/frontend/src/components/EntityInspector.tsx` | ✓ | ✓ | ✓ |
| `warehouse_sim/tests/test_backend_schemas.py` | ✓ | ✓ | ✓ |
| `warehouse_sim/tests/test_sim_service.py` | ✓ | ✓ | ✓ |
| `warehouse_sim/tests/test_api_routes.py` | ✓ | ✓ | ✓ |
| `warehouse_sim/tests/test_e2e_digital_twin.py` | ✓ | ✓ | ✓ |
| `warehouse_sim/frontend/src/types/__tests__/warehouse.test.ts` | ✓ | ✓ | ✓ |
| `warehouse_sim/frontend/src/utils/__tests__/orderTimeline.test.ts` | ✓ | ✓ | ✓ |
| `warehouse_sim/frontend/src/pages/__tests__/OrderTimelinePage.test.tsx` | ✓ | ✓ | ✓ |
| `warehouse_sim/frontend/src/components/__tests__/EntityInspector.test.tsx` | ✓ | ✓ | ✓ |

### Key Links
| From | To | Via | Status |
|------|----|-----|--------|
| `sim_service.py:get_order_timeline` | `schemas.py:OrderTimelineStage` | Constructs `OrderTimelineStage` with `instance_id`, `label`, `entity_id`, `entity_code` | ✓ WIRED |
| `routes.py:get_order_timeline` | `runtime.py:get_order_timeline` | FastAPI `/simulation/{profile_id}/orders/timeline` -> `runner.get_order_timeline` -> `manager.get_order_timeline` | ✓ WIRED |
| `runtime.py:_inspect_entity_sync` | `EntityInspector.tsx` | `order_lineage.linked_rpos` & `order_lineage.shipping_tpos` consumed by `section-pio-stage-instances` + `selectEntity(..., 'RPO' \| 'TPO')` | ✓ WIRED |
| `OrderTimelineChart.tsx` | `orderTimeline.ts:computeOrderRowLayout` | Computes `rowLayout` per PIO and renders `rowLayout.lanes` with `lane.reactKey`, `lane.testId`, `lane.topPx`, `lane.heightPx` | ✓ WIRED |
| `OrderTimelinePage.tsx` | `OrderTimelineChart.tsx` | Passes `displayedOrders`, `currentSimTime`, `replaySimTime`, `zoom`, and `selectEntity(pioId, 'PIO')` | ✓ WIRED |

## Empirical Verification Commands & Results

1. **Anti-pattern / Stub Scan** (`grep -rnE "TODO|FIXME|XXX|HACK|PLACEHOLDER|coming soon|console\.log"` on all 7 modified source files): exited `1` with zero matches.
2. **Frontend TypeScript Check**: `warehouse_sim/frontend/node_modules/.bin/tsc -p warehouse_sim/frontend/tsconfig.json --noEmit` -> exit `0` (0 errors).
3. **Frontend Unit & Component Suite**: `npm --prefix warehouse_sim/frontend run test` -> exit `0`, `Test Files 20 passed (20)`, `Tests 256 passed (256)` in `7.77s` (including `warehouse.test.ts`: 8, `orderTimeline.test.ts`: 19, `OrderTimelinePage.test.tsx`: 10, `EntityInspector.test.tsx`: 13, `App.test.tsx`: 23).
4. **Frontend Production Build**: `npm --prefix warehouse_sim/frontend run build` (`tsc && vite build`) -> exit `0`, `1519 modules transformed`, built in `2.66s`.
5. **Targeted Backend `pytest` Suites** (all 5 test files referencing order timeline/API/schemas/`sim_service`/E2E confirmed via `grep -lE "get_order_timeline|orders/timeline|OrderTimeline" warehouse_sim/tests/*.py`):
   `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_backend_schemas.py warehouse_sim/tests/test_sim_service.py warehouse_sim/tests/test_api_routes.py warehouse_sim/tests/test_e2e_digital_twin.py warehouse_sim/tests/test_api_pio_orders.py` -> exit `0`, `160 passed, 9 warnings in 140.88s (0:02:20)`.
   *(Note: Per `AGENTS.md`, the full `warehouse_sim/tests` suite takes >15 minutes and was not re-run in this targeted verification pass; `04-SUMMARY.md` records `351 passed in 1487.29s` prior to verification.)*
6. **Live Full-Stack `/orders` Verification** (`uvicorn` `create_app` with temporary SQLite DB + `vite preview` serving built `dist/` + `/usr/bin/google-chrome --headless=new` over CDP on `http://127.0.0.1:<port>/orders` after loading `default_warehouse`, disabling auto-waves, generating exact order `SKU-1001`: 24 & `SKU-1003`: 18, and stepping 15.0s until `PIO-000599` reached `SHIPPED`):
   - `barCount: 9`, `laneCountText: "9 lanes"`:
     - `order-stage-bar-PIO-000599-PLANNED` (`top: 543, bottom: 565, height: 22`)
     - `order-stage-bar-PIO-000599-REPACKING-RPO-000602` (`top: 571, bottom: 593, height: 22`)
     - `order-stage-bar-PIO-000599-REPACKING-RPO-000604` (`top: 599, bottom: 621, height: 22`)
     - `order-stage-bar-PIO-000599-REPACKING-RPO-000650` (`top: 627, bottom: 649, height: 22`)
     - `order-stage-bar-PIO-000599-REPACKING-RPO-000652` (`top: 655, bottom: 677, height: 22`)
     - `order-stage-bar-PIO-000599-REPACKING-RPO-000698` (`top: 683, bottom: 705, height: 22`)
     - `order-stage-bar-PIO-000599-PICKING` (`top: 711, bottom: 733, height: 22`)
     - `order-stage-bar-PIO-000599-SHIPPING` (`top: 739, bottom: 761, height: 22`)
     - `order-stage-bar-PIO-000599-SHIPPED` (`top: 767, bottom: 789, height: 22`)
   - `order-sla-marker-PIO-000599`: `height: 252`; `timeline-playhead`: `height: 265`.
   - At `2x` zoom + `scrollLeft: 240`: sticky left column remained pinned (`left: 80` before & after scroll).
   - Clicking `PIO-000599` opened `entity-inspector` and `section-pio-stage-instances` with 5 RPO inspect buttons (`btn-inspect-pio-rpo-RPO-*`) and 1 TPO inspect button (`btn-inspect-pio-tpo-TPO-000770`).
   - `consoleErrors: []`, `pageExceptions: []`, `httpErrors: []`.

## Anti-Patterns Found
- None in Phase 1 modified files.
- ℹ️ Working tree note (`git status -s`): pre-existing unstaged deletions of `warehouse_sim/src/data/warehouse_sim.db-shm` and `warehouse_sim/src/data/warehouse_sim.db-wal` (unrelated runtime SQLite WAL sidecar files).

## Human Verification Needed
- None blocking; live headless Chrome DOM & screenshot inspection of `/orders` passed with zero errors.

## Verdict
All `12/12` Phase 1 must-haves are verified against the codebase and live execution with zero failing tests, zero build/type errors, zero stubs/anti-patterns, and zero console/HTTP errors on `/orders`. Phase 1 passes verification.
