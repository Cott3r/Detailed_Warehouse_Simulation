---
phase: 4
verified: 2026-11-17T22:09:41Z
status: gaps_found
score: 11/13 must-haves verified
is_re_verification: false
gaps:
  - truth: "All 5 dedicated zone detail views (High Bay Reserve, Repacking Stations, Picking Reserve, Picking Stations, Shipping Buffer) render complete individual SKU, Pallet, Tray, Worker, Robot, Station, and Corridor Queue details from ZoneDetailResponse."
    status: failed
    reason: "Backend SimulationManager.get_zone_detail crashes with HTTP 500 AttributeError on ZONE_2_REPACKING (rpo.cases_yielded) and ZONE_4_PICKING (pio.customer_number) whenever any Repacking or Picking station has an active order."
    artifacts:
      - path: "warehouse_sim/src/services/sim_service.py"
        issue: "Line 1152 accesses non-existent RepackingOrder.cases_yielded; line 1275 accesses non-existent PickingOrder.customer_number."
      - path: "warehouse_sim/tests/test_api_routes.py"
        issue: "test_get_zone_detail_all_five_zones only queries zones at t=0.0 when all stations are IDLE, missing active-order crashes."
    missing:
      - "Derive cases_yielded from RepackingOrder layers_completed and cases_to_yield/layers_to_repack in sim_service.py:1152."
      - "Use getattr(pio, 'customer_number', None) in sim_service.py:1275."
      - "Add active-station Zone 2 & Zone 4 tests in test_api_routes.py and null customer_number test in ZoneDetailViews.test.tsx."
  - truth: "All 5 dedicated zone routes (/zones/high-bay, /zones/repacking, /zones/picking-reserve, /zones/picking, /zones/shipping-buffer) render their specialized Zone 1–5 detail views via ZoneDetailPage with live/step/pause/rewind/state-switch auto-refresh and manual refresh."
    status: failed
    reason: "Because GET /api/simulation/{profile_id}/zones/ZONE_2_REPACKING and ZONE_4_PICKING return HTTP 500 once orders start processing on stations, /zones/repacking and /zones/picking cannot load live or replay station/order details against the real backend."
    artifacts:
      - path: "warehouse_sim/src/services/sim_service.py"
        issue: "HTTP 500 Internal Server Error prevents ZoneDetailPage from receiving ZoneDetailResponse for active Zone 2 and Zone 4 stations."
    missing:
      - "Fix sim_service.get_zone_detail for active Repacking and Picking stations (Plan 4.05)."
---

# Phase 4 Verification: Dedicated Zone Detail Routes & Continuous Order Timeline Route

## Must-Haves

### Truths
| Truth | Status | Evidence |
|-------|--------|----------|
| `useSimStore` tracks `dataRevision` (incremented on `generateOrders`, `rewindToTime`, and `loadProfile`; reset to `0` on `reset`) and passes `replaySimTime` to `api.getEntityDetail` when `mode` is `REPLAY` | ✓ VERIFIED | `warehouse_sim/frontend/src/store/useSimStore.ts` (lines 49, 110, 125, 156, 324, 388, 430–440); `useSimStore.test.ts` (`17/17` passed) |
| `useSimAutoRefresh` triggers exactly once on initial mount, re-fetches immediately on `scopeKey` or `dataRevision` changes and non-`RUNNING` `simTime` transitions, and throttles live `RUNNING` updates without double-firing on mount | ✓ VERIFIED | `warehouse_sim/frontend/src/hooks/useSimAutoRefresh.ts` (lines 27–134); fake-timer `useSimAutoRefresh.test.ts` (`5/5` passed) |
| `orderTimeline` utilities compute NaN-safe continuous `sim_time` bounds (handling `t=0`, empty orders, and future SLA deadlines), axis ticks, minimum-width stage segments for zero-duration stages, and search filtering | ✓ VERIFIED | `warehouse_sim/frontend/src/utils/orderTimeline.ts` (lines 15–301); `orderTimeline.test.ts` (`14/14` passed) |
| All 5 dedicated zone detail views (High Bay Reserve, Repacking Stations, Picking Reserve, Picking Stations, Shipping Buffer) render complete individual SKU, Pallet, Tray, Worker, Robot, Station, and Corridor Queue details from `ZoneDetailResponse` | ✗ FAILED | Frontend views pass mocked tests (`ZoneDetailViews.test.tsx`, `12/12`), **but** empirical `TestClient` testing against the real backend reveals `GET /zones/ZONE_2_REPACKING` crashes with HTTP 500 (`AttributeError: 'RepackingOrder' object has no attribute 'cases_yielded'` at `sim_service.py:1152`) and `GET /zones/ZONE_4_PICKING` crashes with HTTP 500 (`AttributeError: 'PickingOrder' object has no attribute 'customer_number'` at `sim_service.py:1275`) whenever any station has an active order |
| All interactive tokens and rows (Pallets, Trays, Stations, RPOs, PIOs, and Queued TPOs) invoke `onSelectEntity` with the correct `EntityType` for `EntityInspector` drill-down | ✓ VERIFIED | Verified in `ZoneDetailViews.test.tsx` and `ZoneDetailPage.test.tsx`, and verified HTTP 200 against real `/api/simulation/default_warehouse/entities/{id}` for LU (`lu_id`), STATION (`station_id`), RPO (`active_order_id` and `RPO-*`), PIO (`active_order_id`, `pio_id`, and `PIO-*`), and queued TPO (`tpo_id`) |
| Known backend edge cases are handled safely (`0.0` volume bar omitted, Zone 2/4 `status !== 'IDLE'`, Zone 3 `metrics.sku_tray_counts` & `max_trays === 0`, Zone 4 `active_order_id != null`, Zone 5 `completed_orders_count === 0`) | ✓ VERIFIED | `ZoneDetailShared.tsx` (lines 401–406, 791–808, 921–1001), `ZoneSpecificViews.tsx` (lines 43–86, 379–402, 741–775); all edge cases verified in `ZoneDetailViews.test.tsx` and confirmed against real Zone 1, 3, 5 payloads |
| `/orders` renders all Picking Orders (`PIO`) along a continuous `sim_time` axis with `Planned -> Repacking/Stock Prep -> Picking -> Shipping/Shipped -> Blocked` stage interval bars, SLA markers, and a vertical `current_sim_time` playhead | ✓ VERIFIED | `OrderTimelineChart.tsx` (lines 65–355), `OrderTimelinePage.tsx` (lines 57–418); `OrderTimelinePage.test.tsx` (`8/8` passed) and real backend `/orders/timeline` verified across `PLANNED`, `REPACKING`, `PICKING`, `SHIPPING`, and `SHIPPED` stages |
| Each PIO row displays only essential information (`pio_number`, `lifecycle_stage`, cases picked/required, SKU count, `target_station_code`, SLA status) and clicking any row or stage bar opens `EntityInspector` for that PIO | ✓ VERIFIED | `OrderTimelineChart.tsx` (lines 222–346); verified in `OrderTimelinePage.test.tsx` and `App.test.tsx` |
| Interactive stage filter chips (preserving `order-stage-chip-{PLANNED|REPACKING|PICKING|SHIPPED|BLOCKED}` plus `SHIPPING` and `ALL`), status filter, PIO#/station search, zoom (`1x`/`2x`/`4x`), pagination load-more, and auto-refresh work without flickering loaded data | ✓ VERIFIED | `OrderTimelinePage.tsx` (lines 112–414); `OrderTimelinePage.test.tsx` (`8/8` passed) and `App.test.tsx` (`18/18` passed) |
| All 5 dedicated zone routes (`/zones/high-bay`, `/zones/repacking`, `/zones/picking-reserve`, `/zones/picking`, `/zones/shipping-buffer`) render their specialized Zone 1–5 detail views via `ZoneDetailPage` with live/step/pause/rewind/state-switch auto-refresh and manual refresh | ✗ FAILED | `ZoneDetailPage.test.tsx` (`9/9`) and `App.test.tsx` (`18/18`) pass with mocked payloads, and Zones 1, 3, 5 return HTTP 200 against real backend; however `/zones/repacking` and `/zones/picking` fail with HTTP 500 once orders run on stations (`sim_service.py:1152,1275`) |
| Zone 3 (`/zones/picking-reserve`) displays the accurate distinct SKU count from `metrics.sku_tray_counts` instead of empty `sku_breakdown.length` | ✓ VERIFIED | `ZoneDetailPage.tsx` (lines 134–144); verified `zone-summary-skus` shows `2` when `sku_breakdown` is `[]` in `ZoneDetailPage.test.tsx` and real backend `ZONE_3_SCP_RESERVE` returns `metrics.sku_tray_counts` |
| Selecting any LU, Station, RPO, PIO, or Queued TPO on any Zone Detail route or `/orders` opens the persistent `EntityInspector` drawer inside `App` | ✓ VERIFIED | `App.tsx` (lines 122–130), `App.test.tsx` (lines 348–619) confirming `w-96` drawer opens on `/zones/high-bay`, `/zones/repacking`, and `/orders` |
| Full Phase 4 frontend verification (`tsc --noEmit`, all Vitest suites, and Vite production build) passes with 0 errors | ✓ VERIFIED | `npm --prefix warehouse_sim/frontend run verify` exited `0`: `0` TS errors, `17/17` test files (`184/184` tests) passed, `vite build` transformed `1516` modules in `2.21s` |

### Artifacts
| Path | Exists | Substantive | Wired | Status |
|------|:------:|:-----------:|:-----:|:------:|
| `warehouse_sim/frontend/src/store/useSimStore.ts` | ✓ | ✓ | ✓ | ✓ VERIFIED |
| `warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts` | ✓ | ✓ | ✓ | ✓ VERIFIED |
| `warehouse_sim/frontend/src/hooks/useSimAutoRefresh.ts` | ✓ | ✓ | ✓ | ✓ VERIFIED |
| `warehouse_sim/frontend/src/hooks/__tests__/useSimAutoRefresh.test.ts` | ✓ | ✓ | ✓ | ✓ VERIFIED |
| `warehouse_sim/frontend/src/utils/orderTimeline.ts` | ✓ | ✓ | ✓ | ✓ VERIFIED |
| `warehouse_sim/frontend/src/utils/__tests__/orderTimeline.test.ts` | ✓ | ✓ | ✓ | ✓ VERIFIED |
| `warehouse_sim/frontend/src/components/zone-detail/ZoneDetailShared.tsx` | ✓ | ✓ | ✓ | ✓ VERIFIED |
| `warehouse_sim/frontend/src/components/zone-detail/ZoneSpecificViews.tsx` | ✓ | ✓ | ✓ | ✓ VERIFIED |
| `warehouse_sim/frontend/src/components/zone-detail/__tests__/ZoneDetailViews.test.tsx` | ✓ | ✓ | ✓ | ✓ VERIFIED |
| `warehouse_sim/frontend/src/components/orders/OrderTimelineChart.tsx` | ✓ | ✓ | ✓ | ✓ VERIFIED |
| `warehouse_sim/frontend/src/pages/OrderTimelinePage.tsx` | ✓ | ✓ | ✓ | ✓ VERIFIED |
| `warehouse_sim/frontend/src/pages/__tests__/OrderTimelinePage.test.tsx` | ✓ | ✓ | ✓ | ✓ VERIFIED |
| `warehouse_sim/frontend/src/pages/ZoneDetailPage.tsx` | ✓ | ✓ | ✓ | ✓ VERIFIED |
| `warehouse_sim/frontend/src/pages/__tests__/ZoneDetailPage.test.tsx` | ✓ | ✓ | ✓ | ✓ VERIFIED |
| `warehouse_sim/frontend/src/__tests__/App.test.tsx` | ✓ | ✓ | ✓ | ✓ VERIFIED |
| `warehouse_sim/src/services/sim_service.py` (backend contract dependency) | ✓ | ✗ | ✗ | ✗ FAILED (`cases_yielded` & `customer_number` crash) |

### Key Links
| From | To | Via | Status |
|------|----|-----|--------|
| `useSimStore.selectEntity` | `api.getEntityDetail` | Uses `replaySimTime` in `REPLAY` mode | ✓ WIRED |
| `useSimAutoRefresh` | `ZoneDetailPage`, `OrderTimelinePage` | `scopeKey`, `simTime`, `runStatus`, `mode`, `dataRevision` | ✓ WIRED |
| `orderTimeline.ts` | `OrderTimelineChart.tsx` | `computeTimelineBounds`, `computeStageSegmentStyle`, `timeToPercent` | ✓ WIRED |
| `ZoneDetailShared.tsx` | `ZoneCard.tsx` | `getSkuDotColor`, `formatCountdown`, `OperatorBadge`, `StatusPill`, `PalletMiniToken`, `TrayMiniToken` | ✓ WIRED |
| `ZoneDetailPage.tsx` | `ZoneSpecificViewRouter` -> `useSimStore.selectEntity` | `ZoneSpecificViews.tsx` -> `EntityInspector` | ✓ WIRED (UI) / ✗ BROKEN AT API FOR Z2 & Z4 ACTIVE STATIONS |
| `OrderTimelinePage.tsx` | `OrderTimelineChart.tsx` -> `useSimStore.selectEntity` | `selectEntity(pioId, 'PIO')` -> `EntityInspector` | ✓ WIRED |
| `ZoneDetailPage.tsx` | `GET /api/simulation/{profile_id}/zones/{zone_id}` | `fetchZoneDetail` -> `SimulationManager.get_zone_detail` | ✗ BROKEN FOR Z2 & Z4 ACTIVE STATIONS (HTTP 500) |
| `OrderTimelinePage.tsx` | `GET /api/simulation/{profile_id}/orders/timeline` | `fetchOrderTimeline` -> `SimulationManager.get_order_timeline` | ✓ WIRED |

## Anti-Patterns Found
- 🛑 **Blocker:** `warehouse_sim/src/services/sim_service.py:1152` reads `rpo.cases_yielded` (non-existent on `RepackingOrder`) and `warehouse_sim/src/services/sim_service.py:1275` reads `pio.customer_number` (non-existent on `PickingOrder`), causing HTTP 500 failures on `ZONE_2_REPACKING` and `ZONE_4_PICKING` whenever stations are active.
- ⚠️ **Warning:** `warehouse_sim/tests/test_api_routes.py:283-352` (`test_get_zone_detail_all_five_zones`) only verified Zone 2 and Zone 4 at `sim_time = 0.0` (all stations `IDLE`), and frontend unit tests (`ZoneDetailViews.test.tsx`, `ZoneDetailPage.test.tsx`) mocked `cases_yielded` and `customer_number`, hiding the schema mismatch.
- ℹ️ **Info:** `grep -rnE "TODO|FIXME|XXX|HACK|PLACEHOLDER|coming soon|Not implemented|console\.log" warehouse_sim/frontend/src/` found zero stubs or debug logs (`placeholder` matches were only `<input placeholder=...>` props and a pre-existing skeleton test name). Empty-return scan (`return null|return {}|return []`) showed only intentional guard clauses (`EntityInspector.tsx:91`, `OrderGeneratorModal.tsx:75`, `OrderTimelineChart.tsx:58,312`, `ZoneDetailShared.tsx:718,727,734`, `ZoneSpecificViews.tsx:45`).

## Human Verification Needed
### 1. Live Browser Visual & Interactive Review
**Test:** Once Plan 4.05 is executed, start the FastAPI backend + Vite dev server, load `default_warehouse`, generate orders, run at `10x`–`100x`, and click through `/`, all 5 `/zones/*` routes, and `/orders`, opening `EntityInspector` on pallets, trays, stations, RPOs, PIOs, and queued TPOs.
**Expected:** All 5 zone views render active stations and LUs without HTTP 500 errors, `/orders` renders legible continuous `sim_time` stage bars without overlapping text, and `EntityInspector` opens smoothly across all routes.
**Why human:** Visual layout, CSS styling/scroll behavior, and live 30 Hz interaction feel require human browser inspection (scheduled alongside Phase 5 E2E verification).

## Empirical Test Output
1. `npm --prefix warehouse_sim/frontend run verify` → exit code `0`:
   - `tsc --noEmit`: `0` errors
   - `vitest run`: `17 passed (17)` test files, `184 passed (184)` tests in `5.54s`
   - `vite build`: `1516 modules transformed`, `dist/index.html` (`0.56 kB`), `dist/assets/index-DmvBdq8P.css` (`41.95 kB`), `dist/assets/index-CKz8F4sb.js` (`347.40 kB`), built in `2.21s`
2. `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_api_routes.py warehouse_sim/tests/test_backend_schemas.py -q` → exit code `0` (`62 passed, 5 warnings in 16.10s`)
3. Empirical `TestClient` active-simulation verification (`default_warehouse`, generated `6`–`200` orders, stepped `60s`–`2400s`):
   - `ZONE_1_HIGH_BAY`, `ZONE_3_SCP_RESERVE`, `ZONE_5_SHIPPING_BUFFER`: `200 OK` (live and replay `sim_time=300.0`)
   - `ZONE_2_REPACKING` when repacking stations active (`t+=60.0`..`600.0`): **`500 Internal Server Error`** — `AttributeError: 'RepackingOrder' object has no attribute 'cases_yielded'` at `warehouse_sim/src/services/sim_service.py:1152`
   - `ZONE_4_PICKING` when picking stations active (`t+=600.0`..`1080.0`): **`500 Internal Server Error`** — `AttributeError: 'PickingOrder' object has no attribute 'customer_number'` at `warehouse_sim/src/services/sim_service.py:1275`
   - `GET /api/simulation/default_warehouse/orders/timeline`: `200 OK` across `PLANNED`, `REPACKING`, `PICKING`, `SHIPPING`, `SHIPPED` stages and `?stage=` / `?status=` filters
   - `GET /api/simulation/default_warehouse/entities/{id}`: `200 OK` for LU UUIDs, Station UUIDs, RPO UUIDs & `RPO-*` numbers, PIO UUIDs & `PIO-*` numbers, and queued TPO UUIDs

## Gaps
Gap closure plan created at `.gsd/phases/4/05-PLAN.md` (`gap_closure: true`) to fix `sim_service.py:1152` and `sim_service.py:1275` and add active-station Zone 2/4 backend + frontend regression tests.

## Verdict
Status: `gaps_found` (`11/13` must-haves verified). Phase 4 frontend components, routing, auto-refresh, and `/orders` continuous timeline pass all static/unit/build checks and work against real `/orders/timeline`, `/entities/{id}`, and Zones 1, 3, and 5; however, real-backend execution fails with HTTP 500 on Zones 2 and 4 whenever stations have active orders. Execute `.gsd/phases/4/05-PLAN.md` and re-verify Phase 4.
