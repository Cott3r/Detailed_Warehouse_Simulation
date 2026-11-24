---
phase: 4
plan: 3
status: complete
completed_at: 2026-11-24T10:16:50Z
tasks_completed: 2/2
commits:
  - e429764
  - 3f98e56
files_modified:
  - warehouse_sim/tests/test_repacking_export_api.py
  - warehouse_sim/README.md
deviations: 3
---

# Summary — Plan 4.3: End-to-End 10,000-SKU Simulation + Export + Solver Round-Trip Verification & Documentation

## Results
- `2/2` tasks completed
- All backend and frontend verification gates passed with zero regressions

## What Was Built
1. **End-to-End 10,000-SKU Stepped Simulation, LIVE/REPLAY Export & Solver Round-Trip Test (`warehouse_sim/tests/test_repacking_export_api.py`):**
   - Added `create_test_client(tmp_path)` creating an isolated `tmp_path` SQLite database and copying `warehouse_10000_skus.yaml` + `catalogs/warehouse_10000_skus_catalog.yaml`.
   - Added `test_export_repacking_yaml_10000_skus_stepped_live_replay_and_solver_round_trip(tmp_path)`:
     - Loads `warehouse_10000_skus` via `POST /api/profiles/load`.
     - Generates an exact picking order (`SKU-00001`: 10 cases, `SKU-00002`: 8 cases, `planned_start_lead_time_s: 300.0`) via `POST /api/simulation/warehouse_10000_skus/orders/generate` and steps forward `120.0s` via `POST /api/simulation/warehouse_10000_skus/control`.
     - Exports `LIVE` full-catalog Section 5.1 YAML (`GET /api/simulation/warehouse_10000_skus/export/repacking.yaml?t_bucket_duration=15.0&t_max=4`), parses via `yaml_safe_load_fast`, validates via `enrich_and_validate_inbound` (`10,000` items, `_t120s` run ID, active bucket-1 PIO demand for `SKU-00001` and `SKU-00002`).
     - Exports historical `REPLAY` Section 5.1 YAML at `?sim_time=0.0`, verifies `10,000` items, `_t0s` run ID, `enrich_and_validate_inbound` validity, and divergence from stepped `LIVE` state.
     - Exports `LIVE` active-items YAML (`?only_active_items=true`) and verifies full solver & orchestrator execution through `DeterministicBaselineSolverAdapter().solve(...)`, `verify_outbound_schedule(...)` (`is_valid is True`, `errors == []`), and `RollingHorizonOrchestrator(solver).run_single_shot(load_scenario_dict(active_parsed).inbound)` (`preflight.is_valid is True`, `verification.is_valid is True`, `len(trajectory) == 4`, `kpis.executed_buckets == 4`).

2. **Milestone `v8.0` Documentation (`warehouse_sim/README.md`):**
   - Updated the `./warehouse_sim/run.sh cli` table row and CLI examples with `--export-yaml` and Section 5.1 CLI export flags.
   - Added **"External & Procedural SKU Catalogs (`v8.0`)"** documenting `item_catalog_file`, the `procedural:` archetype generator (`seed`, `total_skus`, `archetypes`, `max_total_initial_reserve_cases`), `warehouse_10000_skus.yaml` / `warehouse_10000_skus_catalog.yaml`, `GET /api/simulation/{profile_id}/catalog`, and `GET /api/simulation/{profile_id}/statistics` (`?skus=`, `?top_n=`).
   - Added **"Section 5.1 Repacking Optimization YAML Export (`v8.0`)"** documenting the Section 5.1 schema mapping, headless CLI flags (`--export-yaml`, `--export-sim-time`, `--t-bucket-duration`, `--t-max`, `--safety-limit`, `--max-station-spread`, `--solver-strategy`, `--time-limit-seconds`, `--strict-deadline-mode`, `--duration 0`), `SimulationManager` Python export methods, FastAPI endpoints (`/export` and `/export/repacking.yaml`), and React UI `ExportRepackingModal` (`ControlHeader` & `ReplayTimeline` triggers in `LIVE`/`REPLAY` modes).
   - Added a targeted Milestone `v8.0` backend `pytest` command example.

## Tasks Completed
| Task | Description | Commit | Status |
|------|-------------|--------|--------|
| 1 | Add end-to-end 10,000-SKU stepped simulation + LIVE/REPLAY HTTP export + `simplified_warehouse_sim` solver round-trip test | `e429764` | ✅ |
| 2 | Document Milestone `v8.0` external/procedural SKU catalogs and Section 5.1 YAML export in `warehouse_sim/README.md` and run verification gates | `3f98e56` | ✅ |

## Deviations Applied
- `[Rule 1 - API Alignment]` Passed `load_scenario_dict(active_parsed).inbound` (`InboundPayload`) to `RollingHorizonOrchestrator(solver).run_single_shot(...)` and asserted `sim_result.preflight.is_valid`, `sim_result.verification.is_valid`, `len(sim_result.trajectory) == 4`, and `sim_result.kpis.executed_buckets == 4` to match `simplified_warehouse_sim.orchestrator.SingleShotRunResult`.
- `[Rule 3 - Blocking / Plan Filename Correction]` Replaced the nonexistent `test_external_procedural_catalogs.py` in the plan's verify block and `warehouse_sim/README.md` with the actual Phase 1 catalog/config suites (`test_item_catalog.py` and `test_config_schema.py`, plus `test_scalability_api.py`). Also documented the exact implemented `item_catalog_file` / `procedural:` keys and exact CLI vs. REST/service export options present in `warehouse_sim/main.py` and `warehouse_sim/backend/routes.py`.
- `[Rule 3 - Git Workspace Isolation]` Staged task files explicitly (`git add warehouse_sim/tests/test_repacking_export_api.py` and `git add warehouse_sim/README.md`) instead of `git add -A` to avoid staging pre-existing unstaged deletions of `warehouse_sim/src/data/warehouse_sim.db-shm` and `warehouse_sim/src/data/warehouse_sim.db-wal`.

## Files Changed
- `warehouse_sim/tests/test_repacking_export_api.py` — Added `create_test_client` and `test_export_repacking_yaml_10000_skus_stepped_live_replay_and_solver_round_trip`.
- `warehouse_sim/README.md` — Updated CLI docs/examples and added Milestone `v8.0` External & Procedural SKU Catalogs and Section 5.1 YAML Export sections.

## Verification
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_repacking_export_api.py -v` -> `6 passed, 3 warnings in 46.04s`
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_item_catalog.py warehouse_sim/tests/test_config_schema.py warehouse_sim/tests/test_repacking_export_service.py warehouse_sim/tests/test_repacking_export_api.py warehouse_sim/tests/test_repacking_export_cli.py warehouse_sim/tests/test_scalability_api.py -v` -> `89 passed, 3 warnings in 93.93s`
- `npm --prefix warehouse_sim/frontend run verify` (`tsc --noEmit && vitest run && vite build`) -> exited `0`; `28` test files passed, `377` tests passed; `vite build` succeeded (`1527 modules transformed`, built in `2.03s`)
