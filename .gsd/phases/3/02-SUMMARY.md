---
phase: 3
plan: 2
status: complete
tasks_completed: 3/3
commits:
  - 9d5a29f
  - ee25a2f
  - dc25de2
files_modified:
  - warehouse_sim/backend/runtime.py
  - warehouse_sim/backend/routes.py
  - warehouse_sim/backend/schemas.py
  - warehouse_sim/tests/test_repacking_export_api.py
deviations: 0
---

# Summary — Plan 3.2: FastAPI Section 5.1 `.yaml` Download Endpoint & `ProfileRunner` Integration

## What Was Built
1. **`ProfileRunner.export_repacking_yaml()` & Export Schemas (`warehouse_sim/backend/runtime.py`, `warehouse_sim/backend/schemas.py`):**
   - Added `DemandTimeBasis` and `RepackingExportQueryParams` to `warehouse_sim/backend/schemas.py` (and exported in `__all__`).
   - Implemented `ProfileRunner.export_repacking_yaml()` and `_export_repacking_yaml_sync()` in `warehouse_sim/backend/runtime.py` to validate `state_id` profile ownership via `validate_state_belongs_to_profile(state_id)`, build the Section 5.1 payload via `self.manager.build_repacking_optimization_inbound(...)` off the asyncio event loop (`asyncio.to_thread`), serialize via `yaml_safe_dump_fast(..., sort_keys=False)`, and construct a sanitized `<safe_run_id>.yaml` filename.

2. **FastAPI `.yaml` Attachment Download Endpoints (`warehouse_sim/backend/routes.py`):**
   - Registered `GET /api/simulation/{profile_id}/export` and alias `GET /api/simulation/{profile_id}/export/repacking.yaml` returning raw YAML via `fastapi.Response(content=yaml_content, media_type="application/x-yaml", headers={"Content-Disposition": f'attachment; filename="{filename}"'})`.
   - Added full query parameter support (`state_id`, `sim_time`, `t_bucket_duration`, `t_max`, `safety_limit_s_lim`, `max_station_spread_z_delta`, `solver_strategy`, `time_limit_seconds`, `run_id`, `objective_weights`, individual `w1..w4`, `alpha_1_normal_penalty`, `alpha_2_safety_penalty`, `strict_deadline_mode`, `demand_time_basis`, `include_derived_fields`, `only_active_items`) and mapped domain/validation errors to `HTTP 404` / `HTTP 422`.

3. **FastAPI Export Test Suite (`warehouse_sim/tests/test_repacking_export_api.py`):**
   - Verified `GET /api/simulation/default_warehouse/export` and `/export/repacking.yaml` headers, YAML parsing, and `simplified_warehouse_sim` round-trip validation (`enrich_and_validate_inbound` and `load_scenario_yaml`).
   - Verified custom query parameter overrides (`t_bucket_duration`, `t_max`, `safety_limit_s_lim`, `max_station_spread_z_delta`, `solver_strategy`, `w1..w4`, `alpha_1`, `alpha_2`, `include_derived_fields`).
   - Verified live vs. replay (`sim_time=0.0` and `sim_time=10.0`) exports after stepping simulation time and generating orders.
   - Verified `HTTP 404` and `HTTP 422` error responses on invalid profiles, states, and Section 4 invariant violations.
   - Verified 10,000-SKU (`warehouse_10000_skus`) HTTP export and `simplified_warehouse_sim` validation.

## Verification
- `PYTHONPATH=. /home/astegger/Documents/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_scalability_api.py -k "small" -v` -> `1 passed in 0.82s`
- `PYTHONPATH=. /home/astegger/Documents/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_repacking_export_api.py -v` -> `5 passed in 13.88s`

## Deviations
- None.
