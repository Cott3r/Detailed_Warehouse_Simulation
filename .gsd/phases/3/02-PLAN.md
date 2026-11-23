---
phase: 3
plan: 2
wave: 2
depends_on:
  - "01"
files_modified:
  - warehouse_sim/backend/runtime.py
  - warehouse_sim/backend/routes.py
  - warehouse_sim/backend/schemas.py
  - warehouse_sim/tests/test_repacking_export_api.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "`ProfileRunner.export_repacking_yaml()` validates `state_id` membership for the runner's profile, offloads YAML generation to a worker thread via `asyncio.to_thread`, and returns `(yaml_content, filename)` with a clean deterministic `.yaml` filename."
    - "`GET /api/simulation/{profile_id}/export` (and alias `GET /api/simulation/{profile_id}/export/repacking.yaml`) returns `HTTP 200` with `application/x-yaml` content type, `Content-Disposition: attachment; filename=\"...yaml\"`, and valid Section 5.1 YAML body for both live and replay (`sim_time`) queries."
    - "Invalid parameters (`sim_time < 0`, `t_max < 1`, `t_bucket_duration <= 0`, invalid weights/penalties/safety limits, or infeasible `strict_deadline_mode=true`) return `HTTP 422`, and unknown `profile_id` or `state_id` returns `HTTP 404`."
  artifacts:
    - "warehouse_sim/backend/runtime.py updated with `ProfileRunner.export_repacking_yaml()`."
    - "warehouse_sim/backend/routes.py updated with `GET /api/simulation/{profile_id}/export` and `GET /api/simulation/{profile_id}/export/repacking.yaml`."
    - "warehouse_sim/backend/schemas.py updated with `RepackingExportQueryParams` (or export parameter schema/re-exports)."
    - "warehouse_sim/tests/test_repacking_export_api.py created with FastAPI `.yaml` download, live/replay, parameter override, error handling, `simplified_warehouse_sim` round-trip, and 10,000-SKU API tests."
  key_links:
    - "`GET /api/simulation/{profile_id}/export` calls `await runner.export_repacking_yaml(...)` and wraps the YAML payload in `fastapi.Response(content=yaml_content, media_type='application/x-yaml', headers={'Content-Disposition': f'attachment; filename=\"{filename}\"'})`."
    - "`ProfileRunner.export_repacking_yaml()` calls `self.validate_state_belongs_to_profile(state_id)` before invoking `self.manager.export_repacking_optimization_yaml(...)`."
---

# Plan 3.2: FastAPI Section 5.1 `.yaml` Download Endpoint & `ProfileRunner` Integration

## Objective
Expose the Section 5.1 discrete time-bucket repacking optimization YAML export through `ProfileRunner` (`warehouse_sim/backend/runtime.py`) and FastAPI download endpoints (`GET /api/simulation/{profile_id}/export` and `GET /api/simulation/{profile_id}/export/repacking.yaml` in `warehouse_sim/backend/routes.py`) supporting live and replay (`sim_time`) exports, horizon/policy query parameters, attachment download headers, and full API test coverage.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/phases/3/RESEARCH.md`
- `.gsd/phases/3/01-PLAN.md`
- `warehouse_sim/backend/runtime.py`
- `warehouse_sim/backend/routes.py`
- `warehouse_sim/backend/schemas.py`
- `warehouse_sim/tests/test_scalability_api.py`

## Tasks

<task type="auto">
  <name>Add `ProfileRunner.export_repacking_yaml()` and export schema types in `runtime.py` and `schemas.py`</name>
  <files>
    warehouse_sim/backend/runtime.py
    warehouse_sim/backend/schemas.py
  </files>
  <action>
    Add `ProfileRunner.export_repacking_yaml()` in `warehouse_sim/backend/runtime.py` and export query/parameter helper models in `warehouse_sim/backend/schemas.py`.

    Steps:
    1. In `warehouse_sim/backend/schemas.py`:
       - Define `DemandTimeBasis = Literal["planned_start_time", "latest_finish_time", "planned_finish_time"]` (and export it in `__all__`).
    2. In `warehouse_sim/backend/runtime.py` on `ProfileRunner`:
       - Implement `async def export_repacking_yaml(self, *, state_id: Optional[UUID] = None, sim_time: Optional[float] = None, t_bucket_duration: float = 15.0, t_max: int = 4, safety_limit_s_lim: Optional[int] = None, max_station_spread_z_delta: Optional[int] = None, solver_strategy: str = "MILP", time_limit_seconds: float = 60.0, run_id: Optional[str] = None, objective_weights: Optional[Sequence[float]] = None, alpha_1_normal_penalty: float = 0.1, alpha_2_safety_penalty: float = 5.0, strict_deadline_mode: bool = False, demand_time_basis: Literal["planned_start_time", "latest_finish_time", "planned_finish_time"] = "planned_start_time", include_derived_fields: bool = False, only_active_items: bool = False) -> tuple[str, str]`:
         - If `state_id is not None`: call `await asyncio.to_thread(self.validate_state_belongs_to_profile, state_id)`.
         - Delegate to a sync helper executed via `await asyncio.to_thread(...)` that builds the inbound dict via `self.manager.build_repacking_optimization_inbound(...)`, serializes it with `yaml_safe_dump_fast(payload, sort_keys=False)`, and constructs a sanitized filename `f"{safe_run_id}.yaml"` (e.g., replacing non-alphanumeric/underscore/hyphen characters in `payload["run_metadata"]["run_id"]` with `"_"` and appending `".yaml"`).
         - Return `(yaml_content, filename)`.

    AVOID: Running `build_repacking_optimization_inbound` or `yaml_safe_dump_fast` directly on the asyncio event loop thread, because 10,000-SKU YAML serialization takes ~0.5s of CPU work.
    USE: `await asyncio.to_thread(...)` and `self.validate_state_belongs_to_profile(state_id)` for consistent cross-profile state isolation.
  </action>
  <verify>
    warehouse_sim/.venv/bin/python -c "from warehouse_sim.backend.runtime import ProfileRunner; print(hasattr(ProfileRunner, 'export_repacking_yaml'))"
  </verify>
  <done>
    `ProfileRunner.export_repacking_yaml()` is implemented and offloads state validation, Section 5.1 payload construction, and fast YAML serialization to a worker thread.
  </done>
</task>

<task type="auto">
  <name>Add `GET /api/simulation/{profile_id}/export` and `/export/repacking.yaml` download endpoints in `routes.py`</name>
  <files>
    warehouse_sim/backend/routes.py
  </files>
  <action>
    Add the FastAPI YAML download endpoints in `warehouse_sim/backend/routes.py` with full query parameter support, attachment headers, and domain error mapping.

    Steps:
    1. Import `Response` from `fastapi` in `warehouse_sim/backend/routes.py`.
    2. Register both `@api_router.get("/simulation/{profile_id}/export", response_class=Response)` and `@api_router.get("/simulation/{profile_id}/export/repacking.yaml", response_class=Response)` on the same handler `export_repacking_optimization_yaml`:
       - Accept query parameters:
         - `state_id: Optional[UUID] = Query(default=None, description="Optional target state UUID")`
         - `sim_time: Optional[float] = Query(default=None, description="Point-in-time timestamp in seconds for historical replay export")`
         - `t_bucket_duration: float = Query(default=15.0, gt=0.0, description="Planning bucket duration in minutes")`
         - `t_max: int = Query(default=4, ge=1, le=200, description="Number of discrete planning time buckets")`
         - `safety_limit_s_lim: Optional[int] = Query(default=None, ge=1, description="Optional Picking Reserve soft safety limit S_lim")`
         - `max_station_spread_z_delta: Optional[int] = Query(default=None, ge=0, description="Optional max active station spread Z_delta")`
         - `solver_strategy: str = Query(default="MILP", min_length=1, description="Solver strategy identifier")`
         - `time_limit_seconds: float = Query(default=60.0, gt=0.0, description="Solver execution timeout in seconds")`
         - `run_id: Optional[str] = Query(default=None, description="Optional custom run_id override")`
         - `objective_weights: Optional[list[float]] = Query(default=None, description="Optional 4 objective weights [w1, w2, w3, w4] summing to 1.0")`
         - `w1: Optional[float] = Query(default=None, ge=0.0)`
         - `w2: Optional[float] = Query(default=None, ge=0.0)`
         - `w3: Optional[float] = Query(default=None, ge=0.0)`
         - `w4: Optional[float] = Query(default=None, ge=0.0)`
         - `alpha_1_normal_penalty: float = Query(default=0.1, gt=0.0)`
         - `alpha_2_safety_penalty: float = Query(default=5.0, gt=0.0)`
         - `strict_deadline_mode: bool = Query(default=False)`
         - `demand_time_basis: Literal["planned_start_time", "latest_finish_time", "planned_finish_time"] = Query(default="planned_start_time")`
         - `include_derived_fields: bool = Query(default=False)`
         - `only_active_items: bool = Query(default=False)`
         - `registry: RunnerRegistry = Depends(get_registry)`
       - If `sim_time is not None and sim_time < 0.0`, raise `HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="sim_time must be >= 0.0")`.
       - Resolve `weights`: if any of `w1, w2, w3, w4` is not `None`, require all 4 (`w1, w2, w3, w4`) to be provided (otherwise raise `HTTP 422`) and pass `[w1, w2, w3, w4]`; else pass `objective_weights`.
       - Call `runner = _require_runner(registry, profile_id)` and `yaml_content, filename = await runner.export_repacking_yaml(...)`.
       - Catch `(StateNotFoundError, CheckpointNotFoundError, ProfileNotFoundError, SimulationStateConflictError, ValueError, InvalidRewindTargetError, DomainError)` and delegate to `_raise_http_for_domain_error(exc)`.
       - Return `Response(content=yaml_content, media_type="application/x-yaml", headers={"Content-Disposition": f'attachment; filename="{filename}"'})`.

    AVOID: Returning JSON-encoded string responses (`"\"run_metadata:...\""`); the endpoint must return raw YAML text with `media_type="application/x-yaml"` and `Content-Disposition: attachment; filename="..."` so browsers and CLI tools download a valid `.yaml` file directly.
    USE: `fastapi.Response` with `media_type="application/x-yaml"` and `_raise_http_for_domain_error(exc)`.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_scalability_api.py -k "small" -v
  </verify>
  <done>
    Both `GET /api/simulation/{profile_id}/export` and `GET /api/simulation/{profile_id}/export/repacking.yaml` are registered and return raw `.yaml` attachment responses.
  </done>
</task>

<task type="auto">
  <name>Create FastAPI export endpoint test suite (`test_repacking_export_api.py`)</name>
  <files>
    warehouse_sim/tests/test_repacking_export_api.py
  </files>
  <action>
    Create `warehouse_sim/tests/test_repacking_export_api.py` covering live download, replay (`sim_time`) download, parameter overrides, error status codes (`404`/`422`), `simplified_warehouse_sim` round-trip validation, and 10,000-SKU export over HTTP.

    Steps:
    1. Test `GET /api/simulation/default_warehouse/export` and `/api/simulation/default_warehouse/export/repacking.yaml` on an initialized `TestClient`:
       - Verify `status_code == 200`, `content-type` starts with `application/x-yaml`, `Content-Disposition` contains `attachment; filename="default_warehouse_` and `.yaml"`.
       - Parse `resp.text` with `yaml_safe_load_fast` and validate with `enrich_and_validate_inbound` and `load_scenario_yaml` from `simplified_warehouse_sim` (`preflight.is_valid is True`).
    2. Test custom query overrides (`t_bucket_duration=30.0`, `t_max=6`, `safety_limit_s_lim=250`, `max_station_spread_z_delta=2`, `solver_strategy=BASELINE`, `w1=0.1&w2=0.5&w3=0.2&w4=0.2`, `alpha_1_normal_penalty=0.2`, `alpha_2_safety_penalty=4.0`, `include_derived_fields=true`):
       - Verify all overrides appear in the downloaded YAML and pass `enrich_and_validate_inbound`.
    3. Test live vs. replay (`sim_time=0.0`) after stepping the simulation via `/api/simulation/default_warehouse/control` (`action="step", step_seconds=300.0`) and generating orders via `/api/simulation/default_warehouse/orders/generate`:
       - Verify `GET .../export?sim_time=0.0` reconstructs the exact $t = 0.0$ inventory and demands while `GET .../export` reflects the live $t = 300.0$ state.
    4. Test error responses:
       - Unknown profile -> `HTTP 404`
       - Unknown `state_id` -> `HTTP 404`
       - `sim_time=-5.0`, `t_max=0`, `t_bucket_duration=0`, `safety_limit_s_lim=99999`, `alpha_1_normal_penalty=10.0&alpha_2_safety_penalty=1.0`, `w1=0.5&w2=0.5&w3=0.5&w4=0.5`, or incomplete `w1=0.5` -> `HTTP 422`.
    5. Test 10,000-SKU profile (`warehouse_10000_skus`) export via `GET /api/simulation/warehouse_10000_skus/export?t_bucket_duration=15&t_max=4`:
       - Verify `status_code == 200`, parse with `yaml_safe_load_fast(resp.text)`, validate with `enrich_and_validate_inbound(parsed)`, and assert `len(inbound.items) == 10_000` and `preflight.is_valid is True`.

    AVOID: Using the shared production SQLite file `warehouse_sim/src/data/warehouse_sim.db*`.
    USE: Isolated `tmp_path` SQLite DBs in all test fixtures.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_repacking_export_api.py -v
  </verify>
  <done>
    All tests in `warehouse_sim/tests/test_repacking_export_api.py` pass with 0 failures.
  </done>
</task>

## Must-Haves
- [ ] `ProfileRunner.export_repacking_yaml()` validates profile/state ownership and generates the Section 5.1 YAML off the event loop thread.
- [ ] `GET /api/simulation/{profile_id}/export` (and `/export/repacking.yaml`) streams a downloadable `.yaml` file with `application/x-yaml` and `Content-Disposition: attachment` for live and replay `sim_time`.
- [ ] Downloaded YAML payloads for both `default_warehouse` and `warehouse_10000_skus` pass `simplified_warehouse_sim` pre-flight validation in `test_repacking_export_api.py`.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] Zero regressions in existing FastAPI backend tests
