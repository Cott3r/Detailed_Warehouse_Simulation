---
phase: 4
plan: 05
wave: 1
depends_on:
  - "04"
files_modified:
  - warehouse_sim/src/services/sim_service.py
  - warehouse_sim/tests/test_api_routes.py
  - warehouse_sim/frontend/src/components/zone-detail/__tests__/ZoneDetailViews.test.tsx
autonomous: true
gap_closure: true

must_haves:
  truths:
    - "GET /api/simulation/{profile_id}/zones/ZONE_2_REPACKING returns HTTP 200 with valid Repacking order_details (including derived cases_yielded) when repacking stations have active RPOs in both LIVE and REPLAY queries."
    - "GET /api/simulation/{profile_id}/zones/ZONE_4_PICKING returns HTTP 200 with valid Picking order_details (safely omitting/nulling absent customer_number) when picking stations have active PIOs in both LIVE and REPLAY queries."
    - "Zone 2 and Zone 4 dedicated UI routes (/zones/repacking and /zones/picking) render active station cards cleanly against the real backend ZoneDetailResponse shape."
  artifacts:
    - "warehouse_sim/src/services/sim_service.py"
    - "warehouse_sim/tests/test_api_routes.py"
    - "warehouse_sim/frontend/src/components/zone-detail/__tests__/ZoneDetailViews.test.tsx"
  key_links:
    - "SimulationManager.get_zone_detail (ZONE_2_REPACKING, ZONE_4_PICKING) -> RepackingOrder / PickingOrder SQLModel attributes -> ZoneDetailResponse"
    - "ZoneDetailPage (/zones/repacking, /zones/picking) -> ZoneStationGrid -> renderStationOrderDetails"
---

# Plan 4.05: Fix Active-Station `ZoneDetailResponse` Crashes in Zones 2 & 4

## Objective
Fix two `AttributeError` HTTP 500 crashes in `SimulationManager.get_zone_detail` (`warehouse_sim/src/services/sim_service.py:1152` and `:1275`) uncovered during Phase 4 empirical verification, where `ZONE_2_REPACKING` reads nonexistent `rpo.cases_yielded` and `ZONE_4_PICKING` reads nonexistent `pio.customer_number` whenever any station has an active order. Add backend active-station integration tests and a frontend null-`customer_number` regression test so all 5 dedicated zone routes work end-to-end across idle, active, and replay states.

## Context
Load these files for context:
- [.gsd/SPEC.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/SPEC.md)
- [.gsd/ROADMAP.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/ROADMAP.md)
- [.gsd/phases/4/VERIFICATION.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/phases/4/VERIFICATION.md)
- [warehouse_sim/src/models.py](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/src/models.py) (lines 351–389)
- [warehouse_sim/src/services/sim_service.py](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/src/services/sim_service.py) (lines 1121–1335)
- [warehouse_sim/src/simulation/scheduler.py](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/src/simulation/scheduler.py) (lines 295–315)
- [warehouse_sim/tests/test_api_routes.py](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/tests/test_api_routes.py) (lines 283–406)
- [warehouse_sim/frontend/src/components/zone-detail/ZoneDetailShared.tsx](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/frontend/src/components/zone-detail/ZoneDetailShared.tsx) (lines 732–785)

## Tasks

<task type="auto">
  <name>Fix non-existent RepackingOrder.cases_yielded and PickingOrder.customer_number lookups in sim_service.get_zone_detail</name>
  <files>
    warehouse_sim/src/services/sim_service.py
  </files>
  <action>
    Update `SimulationManager.get_zone_detail` in `warehouse_sim/src/services/sim_service.py`:
    1. In the `ZONE_2_REPACKING` branch (`lines 1141–1155`):
       - `RepackingOrder` (`models.py:351-371`) defines `layers_to_repack`, `cases_to_yield`, and `layers_completed`, NOT `cases_yielded`.
       - Compute `effective_layers = c.progress_completed if c else rpo.layers_completed`.
       - Compute `cases_per_layer = (rpo.cases_to_yield // rpo.layers_to_repack) if rpo.layers_to_repack else 0`.
       - Replace `"cases_yielded": rpo.cases_yielded` with `"cases_yielded": effective_layers * cases_per_layer` (matching `scheduler.py:303`), and set `"layers_completed": effective_layers`.
    2. In the `ZONE_4_PICKING` branch (`lines 1268–1280`):
       - `PickingOrder` (`models.py:373-389`) has no `customer_number` field.
       - Replace `"customer_number": pio.customer_number` with `"customer_number": getattr(pio, "customer_number", None)`.

    AVOID: Adding dummy columns to `RepackingOrder` or `PickingOrder` SQLite tables (which would mutate schema and break existing persisted DB compatibility).
    USE: Safe computed/optional dictionary values in `get_zone_detail` matching existing `models.py` and `ZoneDetailShared.tsx` expectations.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_api_routes.py warehouse_sim/tests/test_backend_schemas.py -q
  </verify>
  <done>
    `sim_service.get_zone_detail` never accesses non-existent attributes on `RepackingOrder` or `PickingOrder`, and existing API/schema tests pass.
  </done>
</task>

<task type="auto">
  <name>Add active-station Zone 2 & Zone 4 API regression tests and null-customer_number frontend view test</name>
  <files>
    warehouse_sim/tests/test_api_routes.py
    warehouse_sim/frontend/src/components/zone-detail/__tests__/ZoneDetailViews.test.tsx
  </files>
  <action>
    1. In `warehouse_sim/tests/test_api_routes.py`, add `test_get_zone_detail_active_repacking_and_picking_stations(client: TestClient)`:
       - Load `default_warehouse`, generate orders (`count: 10`), and step simulation forward in increments until at least one Repacking station has an active `RPO` and at least one Picking station has an active `PIO` (or step through `120s`, `300s`, `600s` verifying every step!).
       - Assert `GET /api/simulation/default_warehouse/zones/ZONE_2_REPACKING` returns `200`, at least one station has `active_order_id is not None`, `order_details["layers_completed"]` and `order_details["cases_yielded"]` are integers, and `GET /api/simulation/default_warehouse/entities/{active_order_id}` returns `200`.
       - Assert `GET /api/simulation/default_warehouse/zones/ZONE_4_PICKING` returns `200`, at least one station has `active_order_id is not None`, `order_details["cases_picked"]` / `order_details["cases_required"]` are present with `order_details.get("customer_number") is None`, and `GET /api/simulation/default_warehouse/entities/{active_order_id}` returns `200`.
       - Also verify `?sim_time=...` replay queries on both `ZONE_2_REPACKING` and `ZONE_4_PICKING` at an active timestamp return `200`.
    2. In `warehouse_sim/frontend/src/components/zone-detail/__tests__/ZoneDetailViews.test.tsx`, add a Zone 4 assertion (or test case) verifying `PickingDetailView` renders cleanly when `order_details.customer_number` is `null` (matching the real backend `PickingOrder` payload) while still rendering `Cases: {cases_picked} / {cases_required}` and clickable PIO link.

    AVOID: Mocking `RepackingOrder` or `PickingOrder` in `test_api_routes.py`; run against the real `SimulationManager` and SQLite engine.
    USE: Real simulation stepping in `TestClient` plus real-shape Zone 4 fixture verification in Vitest.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_api_routes.py warehouse_sim/tests/test_backend_schemas.py -q
  </verify>
  <done>
    Backend API regression tests prove Zones 2 and 4 return HTTP 200 with active stations (live and replay), and `npm --prefix warehouse_sim/frontend run verify` passes with 0 errors.
  </done>
</task>

</tasks>

## Must-Haves
After all tasks complete, verify:
- [ ] `GET /api/simulation/{profile_id}/zones/ZONE_2_REPACKING` returns HTTP 200 with valid `order_details` when repacking stations are active.
- [ ] `GET /api/simulation/{profile_id}/zones/ZONE_4_PICKING` returns HTTP 200 with valid `order_details` when picking stations are active.
- [ ] `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_api_routes.py warehouse_sim/tests/test_backend_schemas.py -q` and `npm --prefix warehouse_sim/frontend run verify` both pass cleanly.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Active-station regression tests added for backend and frontend
- [ ] Zero regressions across `pytest`, `tsc --noEmit`, `vitest run`, and `vite build`
