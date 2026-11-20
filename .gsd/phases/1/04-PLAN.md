---
phase: 1
plan: "04"
wave: 3
depends_on: ["03"]
files_modified:
  - warehouse_sim/tests/test_e2e_digital_twin.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "An end-to-end multi-SKU exact PIO requiring multiple RPOs runs through physical repacking, picking, and shipping and emits separate REPACKING stage instances (with distinct instance_id/entity_code) plus separate SHIPPING and SHIPPED stages in both LIVE and REPLAY/state queries."
    - "Full frontend verification (tsc --noEmit, vitest run, vite build) and full backend pytest suite pass with zero failures."
    - "Live FastAPI + built Vite preview /orders verification confirms multi-lane and multi-instance timeline rendering in the live application with zero API or console errors."
  artifacts:
    - "warehouse_sim/tests/test_e2e_digital_twin.py includes E2E multi-RPO non-collapsed stage verification"
  key_links:
    - "Live FastAPI /api/simulation/{profile_id}/orders/timeline payload feeds built SPA /orders route rendered via OrderTimelinePage and OrderTimelineChart"
---

# Plan 1.4: End-to-End Multi-Instance Timeline Verification & Live `/orders` Check

## Objective
Add an end-to-end multi-RPO order timeline test in `test_e2e_digital_twin.py`, run the full backend `pytest` and frontend `verify` suites, and execute a live full-stack `/orders` verification against `uvicorn` + `vite preview` to confirm multi-lane and multi-instance rendering end-to-end.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/ROADMAP.md`
- `.gsd/phases/1/RESEARCH.md`
- `warehouse_sim/tests/test_e2e_digital_twin.py`
- `warehouse_sim/frontend/package.json`

## Tasks

<task type="auto">
  <name>Add E2E multi-RPO order timeline test in test_e2e_digital_twin.py</name>
  <files>
    warehouse_sim/tests/test_e2e_digital_twin.py
  </files>
  <action>
    Add an end-to-end test in `warehouse_sim/tests/test_e2e_digital_twin.py` (following the exact pattern of lines 1055-1155 using `TestClient(create_app(...))` and `exact_orders` generation):
    1. Load `default_warehouse`, disable automatic waves via `PUT /api/simulation/default_warehouse/orders/config` (`{"auto_generate_pios": False}`) so only the test order consumes reserve stock, and generate an exact multi-SKU order whose required cases across 2+ SKUs exceed initial Picking Reserve stock (`SKU-1001` has 20 cases in reserve and `SKU-1003` has 15 cases in reserve, so `cases_needed: 24` for `SKU-1001` and `cases_needed: 18` for `SKU-1003` fits `CUB-EURO-PALLET-STD` and forces TWO separate `RepackingOrder`s!).
    2. Step the simulation in `15.0s` increments until the exact PIO completes shipping (`lifecycle_stage == "SHIPPED"`), capturing mid-flight `GET /orders/timeline` responses when `REPACKING` is active and after `SHIPPED` completes.
    3. Assert on `GET /api/simulation/default_warehouse/orders/timeline`:
       - `order["linked_rpo_count"] >= 2`.
       - `repacking_stages = [s for s in order["stages"] if s["stage"] == "REPACKING"]` has `len(repacking_stages) >= 2`, with distinct `instance_id` / `entity_code` values (`len({s["instance_id"] for s in repacking_stages}) == len(repacking_stages)`), valid `entity_id`, non-null `start_sim_time`/`end_sim_time`, and `end_sim_time >= start_sim_time`.
       - `shipping_stages = [s for s in order["stages"] if s["stage"] == "SHIPPING"]` and `shipped_stages = [s for s in order["stages"] if s["stage"] == "SHIPPED"]` are BOTH present and distinct (`len(shipping_stages) >= 1`, `len(shipped_stages) == 1`, `shipped_stages[0]["duration_s"] == 0.0`).
    4. Also query `GET /api/simulation/default_warehouse/entities/{pio_number}` and verify `order_lineage["linked_rpos"]` has length `>= 2` and `len(order_lineage["shipping_tpos"]) >= 1`.

    AVOID: Leaving `auto_generate_pios: True` active (a bootstrap wave at `t=0` would compete for stations and reserve inventory) or relying on fixed wall-clock sleeps.
    USE: Deterministic `control` `step` increments until the target PIO reaches `SHIPPED` (with a bounded `sim_time` loop guard).
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_e2e_digital_twin.py
  </verify>
  <done>
    All tests in `test_e2e_digital_twin.py` pass, proving end-to-end multi-RPO non-collapsed stage emission and PIO lineage inspection.
  </done>
</task>

<task type="auto">
  <name>Execute full frontend verify, full backend pytest suite, and live /orders route check</name>
  <files>
    warehouse_sim/backend/main.py
    warehouse_sim/frontend/src/pages/OrderTimelinePage.tsx
    warehouse_sim/frontend/src/components/orders/OrderTimelineChart.tsx
    warehouse_sim/tests/test_e2e_digital_twin.py
  </files>
  <action>
    Run full verification across frontend, live full-stack `/orders`, and backend (read-only verification across these targets; no source edits unless fixing a discovered regression):
    1. Run `npm --prefix warehouse_sim/frontend run verify` (`tsc --noEmit && vitest run && vite build`) and capture exact pass counts.
    2. Launch live backend (`uvicorn warehouse_sim.backend.main:app` on an ephemeral free port with a temporary SQLite DB) and built frontend (`npx --prefix warehouse_sim/frontend vite preview` or equivalent proxy check), load `default_warehouse`, disable auto-waves (`PUT /orders/config` `{"auto_generate_pios": false}`), generate a multi-SKU exact PIO (`SKU-1001`: 24 cases, `SKU-1003`: 18 cases), step simulation through repacking/picking/shipping, verify `GET /orders/timeline` returns multiple `REPACKING` instances + `SHIPPING` + `SHIPPED`, and verify the `/orders` route in a headless browser if Playwright/Chromium is available in the environment (checking `data-testid="order-timeline-chart"`, distinct non-overlapping bounding boxes / `top` positions across sub-lanes, sticky column alignment, SLA markers, and 0 console/page errors — or document exact HTTP/API + built-asset verification if no headless browser binary is installed). Cleanly terminate background server processes after the check.
    3. Run the full backend test suite (`warehouse_sim/.venv/bin/pytest warehouse_sim/tests`). NOTE: Per workspace `AGENTS.md`, full `pytest` takes >15 minutes; launch it in the background and wait for automatic completion notification without polling or killing prematurely.

    AVOID: Leaving orphaned `uvicorn` or `vite preview` background processes running, polling `manage_task(Action="status")` in a loop, or ignoring test failures.
    USE: Clean ephemeral temp DB + deterministic server teardown, and wait cleanly for the full `pytest` completion notification.
  </action>
  <verify>
    npm --prefix warehouse_sim/frontend run verify && warehouse_sim/.venv/bin/pytest warehouse_sim/tests
  </verify>
  <done>
    `npm --prefix warehouse_sim/frontend run verify` passes (`0` TS errors, all Vitest suites passing, clean Vite production build), live `/orders` verification passes with zero API/console errors and verified multi-lane sub-tracks, and the full `warehouse_sim/.venv/bin/pytest warehouse_sim/tests` suite passes completely.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] E2E multi-SKU test in `test_e2e_digital_twin.py` confirms separate `REPACKING` instances and separate `SHIPPING`/`SHIPPED` stages through physical simulation execution.
- [ ] `npm --prefix warehouse_sim/frontend run verify` (`tsc --noEmit && vitest run && vite build`) passes completely.
- [ ] Live `/orders` verification confirms multi-lane and multi-instance rendering with zero errors.
- [ ] Full `warehouse_sim/.venv/bin/pytest warehouse_sim/tests` passes completely.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in tests
