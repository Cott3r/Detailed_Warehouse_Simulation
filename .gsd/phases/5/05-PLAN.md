---
phase: 5
plan: 5
wave: 3
depends_on: ["02", "04"]
files_modified:
  - warehouse_sim/tests/test_e2e_digital_twin.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "Frontend full verification (`npm --prefix warehouse_sim/frontend run verify`: `tsc --noEmit && vitest run && vite build`) passes with zero errors or skipped tests."
    - "End-to-end backend test and live isolated FastAPI + WebSocket + Vite preview SPA smoke check confirm staggered manual batch generation (`statistical` and `exact` modes with `max_concurrent_orders` and `stagger_gap_s`), `GET /orders/config` timing/station fields, live UI modal controls + preview + station hint, and `SCPScheduler` progression against a `/tmp` SQLite DB without mutating `warehouse_sim/src/data/warehouse_sim.db*`."
    - "Full backend `pytest` suite (`warehouse_sim/.venv/bin/pytest warehouse_sim/tests -v`) passes with zero regressions across all test modules."
  artifacts:
    - "warehouse_sim/tests/test_e2e_digital_twin.py extended with an E2E staggered manual batch order generation and timeline progression test."
    - "Verified clean build/test results from frontend `npm run verify`, isolated `/tmp` live FastAPI + Vite smoke check, and full `pytest` suite."
---

# Plan 5.5: End-to-End Integration, Full-Stack Verification & Live Smoke Check

## Objective
Add an end-to-end digital twin test for staggered batch picking order generation, run the complete frontend verification pipeline (`tsc --noEmit`, Vitest, `vite build`), execute the full backend `pytest` suite, and verify live FastAPI + Vite SPA behavior against an isolated temporary SQLite DB in `/tmp` while confirming `warehouse_sim/src/data/warehouse_sim.db*` remains completely untouched.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/ROADMAP.md`
- `.gsd/DECISIONS.md`
- `AGENTS.md`
- `warehouse_sim/tests/test_e2e_digital_twin.py`

## Tasks

<task type="auto">
  <name>Add E2E staggered batch test, run frontend verify, and execute isolated live FastAPI + Vite smoke verification</name>
  <files>
    warehouse_sim/tests/test_e2e_digital_twin.py
  </files>
  <action>
    Add a dedicated E2E test in `warehouse_sim/tests/test_e2e_digital_twin.py`, run the full frontend verification suite (`tsc --noEmit && vitest run && vite build`), and verify the real backend + built frontend against an isolated `/tmp` database.

    Steps:
    1. In `warehouse_sim/tests/test_e2e_digital_twin.py`:
       - Add `test_e2e_staggered_manual_batch_orders_and_scheduler_progression(client: TestClient)` right after `test_e2e_order_generation_with_runtime_overrides`:
         - Load `default_warehouse`, disable auto waves (`PUT /api/simulation/default_warehouse/orders/config` `{"auto_generate_pios": false}`).
         - Check `GET /orders/config` returns `picking_station_count == 2`, `fastest_picking_case_time_s > 0`, `picking_reserve_to_station_transit_s > 0`.
         - Generate a staggered statistical batch (`count: 4`, `max_concurrent_orders: 2`, `stagger_gap_s: 20.0`, `planned_start_lead_time_s: 15.0`, `staging_slack_time_s: 300.0`, `sku_count_distribution: "FIXED"`, `avg_items_needed: 1.0`, `cases_per_item_distribution: "FIXED"`, `avg_cases_per_item: 3.0`).
         - Assert HTTP 200 and verify via `/orders/timeline` and `/entities/{pio}` that the first 2 orders start at `15.0` and orders 3 & 4 start at `round(15.0 + est_dur + 20.0, 6)`.
         - Step simulation to `t = 25.0` (past first slot's `15.0` start, before second slot's staggered start) and verify via `/orders/timeline` that the first-slot orders have transitioned beyond `PLANNED` while second-slot orders remain in `PLANNED`/`REPACKING` prior to their staggered `planned_start_time`.
         - Step simulation past the second slot's `planned_start_time` and verify second-slot orders enter active picking/progression as well.
    2. Run targeted E2E + Phase 5 backend tests:
       - `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_pio_generator.py warehouse_sim/tests/test_backend_schemas.py warehouse_sim/tests/test_sim_service_pio_config.py warehouse_sim/tests/test_api_pio_orders.py warehouse_sim/tests/test_e2e_digital_twin.py -v`
    3. Run full frontend verification:
       - `npm --prefix warehouse_sim/frontend run verify` (`tsc --noEmit && vitest run && vite build`).
    4. Run live isolated smoke verification:
       - Record SHA-256 checksums / `ls -la` of `warehouse_sim/src/data/warehouse_sim.db*` before starting.
       - Launch an isolated Python Uvicorn subprocess (`create_app(db_url=f"sqlite:///{tmp_dir}/smoke.db", config_dir=Path("warehouse_sim/config").resolve())` bound to `127.0.0.1:8000` with `start_new_session=True`) alongside `npm --prefix warehouse_sim/frontend run preview` (or proxy-connected port `4173`), and verify via HTTP + WebSocket requests:
         - Vite SPA serves `/` cleanly (HTTP 200) and `/api/health` returns `200`.
         - `POST /api/profiles/load`, `GET /api/simulation/default_warehouse/orders/config` (asserting `picking_station_count == 2`, `fastest_picking_case_time_s > 0`, `picking_reserve_to_station_transit_s > 0`), `POST /api/simulation/default_warehouse/orders/generate` with `max_concurrent_orders: 2, stagger_gap_s: 20.0` (both `statistical` and `exact` with explicit `planned_start_lead_time_s` override), WebSocket `/ws/simulation/default_warehouse` snapshot delivery, and `GET /api/simulation/default_warehouse/orders/timeline` all return expected staggered schedules.
         - Cleanly terminate background smoke server process groups (`os.killpg`) and remove `/tmp/phase5_smoke_*`.
         - Confirm `warehouse_sim/src/data/warehouse_sim.db` SHA-256 is unchanged and no new DB files were left behind.

    AVOID: Running live verification against the default `warehouse_sim/src/data/warehouse_sim.db` path.
    USE: Isolated `/tmp` DB path (`tmp_path` in pytest and `/tmp/...` in live smoke check).
  </action>
  <verify>
    npm --prefix warehouse_sim/frontend run verify && warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_pio_generator.py warehouse_sim/tests/test_backend_schemas.py warehouse_sim/tests/test_sim_service_pio_config.py warehouse_sim/tests/test_api_pio_orders.py warehouse_sim/tests/test_e2e_digital_twin.py -v
  </verify>
  <done>
    Frontend `tsc --noEmit`, all Vitest tests, `vite build`, all Phase 5 targeted backend tests, and isolated `/tmp` live FastAPI + Vite smoke verification pass with `warehouse_sim/src/data/warehouse_sim.db*` unchanged.
  </done>
</task>

<task type="auto">
  <name>Execute full backend pytest regression suite and final repository hygiene check</name>
  <files>
    warehouse_sim/tests/test_e2e_digital_twin.py
  </files>
  <action>
    Run the entire backend `pytest` suite per `AGENTS.md` (background execution > 15 minutes; do NOT poll `manage_task(Action="status")` in a loop — wait for completion notification!) and verify zero regressions across all backend modules and repo cleanliness.

    Steps:
    1. Launch `warehouse_sim/.venv/bin/pytest warehouse_sim/tests -v` in background mode and end turn to await completion notification without polling (strictly obeying `AGENTS.md`).
    2. Once completion notification arrives, verify 100% pass rate with zero failed or unintended skipped tests.
    3. Verify `git status` shows only expected Phase 5 code/test changes and `warehouse_sim/src/data/warehouse_sim.db*` is untouched.

    AVOID: Polling `manage_task(Action="status")` repeatedly or timing out/killing the full `pytest` run prematurely (takes > 15 minutes per `AGENTS.md`).
    USE: Clean background run awaiting automatic completion notification.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests -v
  </verify>
  <done>
    Full `warehouse_sim/.venv/bin/pytest warehouse_sim/tests -v` suite completes with 0 failures and `warehouse_sim/src/data/warehouse_sim.db*` untouched.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] E2E staggered manual batch test passes in `test_e2e_digital_twin.py`.
- [ ] Frontend `tsc --noEmit`, full Vitest suite, and `vite build` pass (`npm --prefix warehouse_sim/frontend run verify`).
- [ ] Live isolated `/tmp` FastAPI + Vite preview smoke verification succeeds without touching `warehouse_sim/src/data/warehouse_sim.db*`.
- [ ] Full backend `pytest` suite (`warehouse_sim/tests`) passes with zero regressions.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] Zero regressions across backend and frontend suites
