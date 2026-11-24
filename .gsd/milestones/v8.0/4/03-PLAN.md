---
phase: 4
plan: 3
wave: 3
depends_on:
  - "01"
  - "02"
files_modified:
  - warehouse_sim/tests/test_repacking_export_api.py
  - warehouse_sim/README.md
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "An end-to-end backend test in `warehouse_sim/tests/test_repacking_export_api.py` steps the `10,000`-SKU procedural warehouse simulation (`warehouse_10000_skus.yaml`) with generated picking orders, exports Section 5.1 YAMLs over FastAPI HTTP in both `LIVE` mode and scrubbed historical `REPLAY` mode (`?sim_time=0.0`), validates both with `simplified_warehouse_sim` `enrich_and_validate_inbound`, and executes a full `DeterministicBaselineSolverAdapter` + `verify_outbound_schedule` + `RollingHorizonOrchestrator.run_single_shot()` round-trip."
    - "`warehouse_sim/README.md` documents external & procedural 10,000-SKU catalogs (`catalog_file`, `procedural:` archetypes, `/api/simulation/{profile_id}/catalog`) and Section 5.1 Repacking Optimization YAML Export across the CLI (`--export-yaml` and horizon/policy flags), FastAPI REST endpoints (`/api/simulation/{profile_id}/export` and `/export/repacking.yaml`), and React Digital Twin UI (`ExportRepackingModal`)."
    - "All Milestone `v8.0` backend targeted `pytest` suites and the full frontend `npm --prefix warehouse_sim/frontend run verify` gate (`tsc --noEmit && vitest run && vite build`) pass with zero regressions."
  artifacts:
    - "warehouse_sim/tests/test_repacking_export_api.py updated with end-to-end 10,000-SKU stepped simulation, `LIVE`/`REPLAY` HTTP Section 5.1 YAML export, and `simplified_warehouse_sim` solver round-trip test."
    - "warehouse_sim/README.md updated with Milestone `v8.0` external/procedural SKU catalog and Section 5.1 YAML export documentation."
  key_links:
    - "FastAPI `GET /api/simulation/warehouse_10000_skus/export/repacking.yaml` output after simulation stepping and order generation round-trips through `simplified_warehouse_sim.validation.enrich_and_validate_inbound`, `DeterministicBaselineSolverAdapter`, `verify_outbound_schedule`, and `RollingHorizonOrchestrator`."
---

# Plan 4.3: End-to-End 10,000-SKU Simulation + Export + Solver Round-Trip Verification & Documentation

## Objective
Add an end-to-end 10,000-SKU stepped simulation + `LIVE`/`REPLAY` HTTP Section 5.1 YAML export + `simplified_warehouse_sim` solver round-trip test in `warehouse_sim/tests/test_repacking_export_api.py`, document Milestone `v8.0` capabilities in `warehouse_sim/README.md`, and verify all Milestone `v8.0` backend and frontend verification gates.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/ROADMAP.md`
- `.gsd/DECISIONS.md`
- `.gsd/phases/4/RESEARCH.md`
- `warehouse_sim/tests/test_repacking_export_api.py`
- `warehouse_sim/tests/test_repacking_export_cli.py`
- `warehouse_sim/README.md`

## Tasks

<task type="auto">
  <name>Add end-to-end 10,000-SKU stepped simulation + LIVE/REPLAY HTTP export + `simplified_warehouse_sim` solver round-trip test</name>
  <files>
    warehouse_sim/tests/test_repacking_export_api.py
  </files>
  <action>
    Extend `warehouse_sim/tests/test_repacking_export_api.py` with an end-to-end test that loads `warehouse_10000_skus.yaml`, generates picking orders and steps the simulation forward, exports Section 5.1 YAMLs in both `LIVE` and historical `REPLAY` (`sim_time=0.0`) modes via FastAPI HTTP, validates both with `simplified_warehouse_sim`, and runs `DeterministicBaselineSolverAdapter` + `verify_outbound_schedule` + `RollingHorizonOrchestrator`.

    Steps:
    1. In `warehouse_sim/tests/test_repacking_export_api.py`, import `load_scenario_dict`, `DeterministicBaselineSolverAdapter`, `RollingHorizonOrchestrator`, and `verify_outbound_schedule` from `simplified_warehouse_sim`.
    2. Add `test_export_repacking_yaml_10000_skus_stepped_live_replay_and_solver_round_trip(tmp_path: Path)`:
       - Create an isolated SQLite DB on `tmp_path` (`create_test_client(tmp_path)`), copy `warehouse_10000_skus.yaml` and `catalogs/warehouse_10000_skus_catalog.yaml`, and load `warehouse_10000_skus` via `POST /api/profiles/load`.
       - Generate an exact picking order wave via `POST /api/simulation/warehouse_10000_skus/orders/generate` (e.g. `mode="exact"` with `SKU-00001` and `SKU-00002` lines) and step the simulation forward via `POST /api/simulation/warehouse_10000_skus/control` (`{"action": "step", "step_seconds": 120.0}`).
       - Perform a `LIVE` full-catalog HTTP export (`GET /api/simulation/warehouse_10000_skus/export/repacking.yaml?t_bucket_duration=15.0&t_max=4`):
         - Parse via `live_parsed = yaml_safe_load_fast(live_resp.text)`.
         - Validate with `live_inbound, live_preflight = enrich_and_validate_inbound(live_parsed)`.
         - Assert `live_preflight.is_valid is True`, `len(live_inbound.items) == 10_000`, and active bucketed PIO demand is present for the generated order items.
       - Perform a `REPLAY` HTTP export at `sim_time=0.0` (`GET /api/simulation/warehouse_10000_skus/export/repacking.yaml?sim_time=0.0&t_bucket_duration=15.0&t_max=4`):
         - Parse via `replay_parsed = yaml_safe_load_fast(replay_resp.text)`.
         - Validate with `replay_inbound, replay_preflight = enrich_and_validate_inbound(replay_parsed)`.
         - Assert `replay_preflight.is_valid is True`, `len(replay_inbound.items) == 10_000`, and `replay_inbound.run_metadata.run_id.endswith("_t0s")` (whereas `live_inbound.run_metadata.run_id.endswith("_t120s")`).
       - Perform a `LIVE` active-items HTTP export (`GET /api/simulation/warehouse_10000_skus/export/repacking.yaml?t_bucket_duration=15.0&t_max=4&only_active_items=true`) and execute the full `simplified_warehouse_sim` solver & verifier loop on `load_scenario_dict(live_parsed)` (or the exported payload):
         - Instantiate `solver = DeterministicBaselineSolverAdapter()`.
         - Call `outbound = solver.solve(live_inbound)` and `verification = verify_outbound_schedule(live_inbound, outbound)`.
         - Assert `verification.is_valid is True` and `verification.errors == []`.
         - Run `sim_result = RollingHorizonOrchestrator(solver).run_single_shot(load_scenario_dict(live_parsed))` and assert `sim_result.is_valid is True` and `len(sim_result.executed_buckets) == 4`.

    AVOID: Calling `load_scenario_yaml()` (which uses pure-Python `yaml.safe_load`) on a 10,000-SKU YAML string or touching `warehouse_sim/src/data/warehouse_sim.db*`.
    USE: `yaml_safe_load_fast(resp.text)` + `load_scenario_dict(parsed)` and an isolated `tmp_path` SQLite database.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_repacking_export_api.py -v
  </verify>
  <done>
    `test_repacking_export_api.py` passes including the 10,000-SKU stepped simulation, `LIVE` and `REPLAY` HTTP exports, and `simplified_warehouse_sim` solver round-trip verification.
  </done>
</task>

<task type="auto">
  <name>Document Milestone `v8.0` external/procedural SKU catalogs and Section 5.1 YAML export in `warehouse_sim/README.md` and run verification gates</name>
  <files>
    warehouse_sim/README.md
  </files>
  <action>
    Update `warehouse_sim/README.md` to document Milestone `v8.0` external/procedural 10,000-SKU catalogs and Section 5.1 Repacking Optimization YAML Export across the CLI, FastAPI REST API, and React UI, then run the targeted backend `pytest` suites and full frontend `npm --prefix warehouse_sim/frontend run verify` gate.

    Steps:
    1. In `warehouse_sim/README.md`:
       - Update the `./warehouse_sim/run.sh cli` table row and CLI examples to include `--export-yaml` and Section 5.1 export flags.
       - Add a section **"External & Procedural SKU Catalogs (`v8.0`)"** documenting:
         - External catalog references via `catalog_file: catalogs/<name>.yaml` in `warehouse_sim/config/` profiles (preserving backward compatibility for inline `items:`).
         - Deterministic procedural item-archetype generation (`procedural:` block with `total_items`, `random_seed`, `max_total_initial_reserve_cases`, and `[min, max]` cubature/layer/inventory ranges scaling to `10,000+` SKUs as in `warehouse_sim/config/warehouse_10000_skus.yaml` and `warehouse_sim/config/catalogs/warehouse_10000_skus_catalog.yaml`).
         - Server-side catalog search/pagination endpoint `GET /api/simulation/{profile_id}/catalog` (`?q=`, `?abc_class=`, `?limit=`, `?offset=`) and bounded statistics query params (`?skus=`, `?top_n=`).
       - Add a section **"Section 5.1 Repacking Optimization YAML Export (`v8.0`)"** documenting:
         - Domain mapping to `simplified_warehouse_sim` Section 5.1 format (`run_metadata`, `horizon` with `t_bucket_duration` & `t_max`, `warehouse_config` with `total_capacity_s`, `safety_limit_s_lim`, `max_stations_a`, `policy`, and per-item `items` with `max_pallets_per_bucket_k`, `cases_per_pallet_cpp`, `cases_per_layer_cpl`, `initial_inventory_i0`, `pio_demand_o`, and combined travel + repacking time `layer_proc_time_l`).
         - Headless CLI export flags (`--export-yaml PATH`, `--export-sim-time SECONDS`, `--t-bucket-duration`, `--t-max`, `--safety-limit`, `--max-station-spread`, `--solver-strategy`, `--time-limit-seconds`, `--strict-deadline-mode`, `--demand-time-basis`, `--include-derived-fields`, `--only-active-items`, and `--duration 0` immediate export).
         - FastAPI REST download endpoints `GET /api/simulation/{profile_id}/export` and `GET /api/simulation/{profile_id}/export/repacking.yaml` (supporting both live state and historical replay `?sim_time=`).
         - React Digital Twin UI `Export YAML` modal accessible from `ControlHeader` and `ReplayTimeline` in both `LIVE` and `REPLAY` modes.
    2. Run the targeted Milestone `v8.0` backend `pytest` suite (`test_repacking_export_service.py`, `test_repacking_export_api.py`, `test_repacking_export_cli.py`, `test_external_procedural_catalogs.py`) and the full frontend `npm --prefix warehouse_sim/frontend run verify` gate (`tsc --noEmit && vitest run && vite build`).

    AVOID: Running the entire `warehouse_sim/tests` directory without file targets (which takes >15 minutes per `AGENTS.md`).
    USE: Targeted Milestone `v8.0` `pytest` test files plus `npm --prefix warehouse_sim/frontend run verify`.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_repacking_export_service.py warehouse_sim/tests/test_repacking_export_api.py warehouse_sim/tests/test_repacking_export_cli.py warehouse_sim/tests/test_external_procedural_catalogs.py -v && npm --prefix warehouse_sim/frontend run verify
  </verify>
  <done>
    `warehouse_sim/README.md` documents all Milestone `v8.0` capabilities, and both the Milestone `v8.0` backend `pytest` suites and `npm --prefix warehouse_sim/frontend run verify` pass with zero errors.
  </done>
</task>

## Must-Haves
- [ ] `warehouse_sim/tests/test_repacking_export_api.py` verifies an end-to-end 10,000-SKU stepped simulation with `LIVE` and `REPLAY` HTTP Section 5.1 YAML export and `simplified_warehouse_sim` solver/verifier round-trip execution.
- [ ] `warehouse_sim/README.md` documents external/procedural 10,000-SKU catalogs and Section 5.1 YAML export across CLI, REST API, and React UI.
- [ ] Milestone `v8.0` backend `pytest` suites and frontend `npm --prefix warehouse_sim/frontend run verify` (`tsc --noEmit && vitest run && vite build`) pass with zero regressions.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] Zero regressions across backend and frontend verification gates
