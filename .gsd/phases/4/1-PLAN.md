---
phase: 4
plan: 1
wave: 1
depends_on: []
files_modified:
  - simplified_warehouse_sim/src/simplified_warehouse_sim/scenarios.py
  - simplified_warehouse_sim/scenarios/section_5_example.yaml
  - simplified_warehouse_sim/scenarios/rolling_horizon_example.yaml
  - simplified_warehouse_sim/scenarios/strict_deadline_example.yaml
  - simplified_warehouse_sim/tests/test_scenarios.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "Scenario configuration files are loaded exclusively from YAML (.yaml/.yml via yaml.safe_load) and non-YAML extensions such as .json are rejected with ScenarioConfigError (ADR-V4-14)"
    - "ScenarioConfig validates single-shot scenarios (with optional reference_outbound) and rolling-horizon scenarios (execution_buckets, steps/num_steps or total_buckets, future_demand, zero_pad_future_demand, and solver configuration) using Pydantic v2 extra='forbid' models"
    - "Three canonical YAML scenario fixtures exist under simplified_warehouse_sim/scenarios/: section_5_example.yaml (SKU_A/SKU_B Section 5.1/5.2), rolling_horizon_example.yaml (multi-step LPP_i==1 + LPP_i>1), and strict_deadline_example.yaml (strict_deadline_mode: true)"
  artifacts:
    - "simplified_warehouse_sim/src/simplified_warehouse_sim/scenarios.py exists"
    - "simplified_warehouse_sim/scenarios/section_5_example.yaml exists"
    - "simplified_warehouse_sim/scenarios/rolling_horizon_example.yaml exists"
    - "simplified_warehouse_sim/scenarios/strict_deadline_example.yaml exists"
    - "simplified_warehouse_sim/tests/test_scenarios.py exists and passes"
  key_links:
    - "scenarios.py reuses enrich_inbound_payload and enrich_outbound_payload from preprocessing.py, InboundPayload and OutboundPayload from schemas.py, DEFAULT_OBJECTIVE_TOL from schedule_verifier.py, and DEFAULT_TIMEOUT_GRACE_SECONDS from solver_adapters.py"
    - "section_5_example.yaml inbound matches Section 5.1 SKU_A/SKU_B and reference_outbound matches Section 5.2 with physically consistent theta1"
---

# Plan 4.1: YAML-Only Scenario Loader & Canonical YAML Scenario Fixtures

## Objective
Implement the YAML-only scenario configuration loader and Pydantic v2 schema module (`scenarios.py`) per `ADR-V4-14` (`REQ-V4-08`), create the three canonical YAML scenario fixtures under `simplified_warehouse_sim/scenarios/`, and verify schema parsing, enrichment, rolling-horizon configuration, and `.json` rejection via `tests/test_scenarios.py`.

Purpose: Give researchers and the CLI runner a clean, strictly validated YAML scenario format for single-shot, rolling-horizon, and strict-deadline experiments while keeping JSON strictly at the solver wire boundary.
Output: `scenarios.py`, three YAML scenario files in `simplified_warehouse_sim/scenarios/`, and `tests/test_scenarios.py`.

## Context
Load these files for context:
- .gsd/SPEC.md
- .gsd/DECISIONS.md
- warehouse_solver_interface_requirements.md
- simplified_warehouse_sim/src/simplified_warehouse_sim/schemas.py
- simplified_warehouse_sim/src/simplified_warehouse_sim/preprocessing.py
- simplified_warehouse_sim/src/simplified_warehouse_sim/schedule_verifier.py
- simplified_warehouse_sim/src/simplified_warehouse_sim/solver_adapters.py

## Tasks

<task type="auto">
  <name>Implement YAML-only scenario Pydantic models and loader in scenarios.py</name>
  <files>
    simplified_warehouse_sim/src/simplified_warehouse_sim/scenarios.py
  </files>
  <action>
    Create `simplified_warehouse_sim/src/simplified_warehouse_sim/scenarios.py` providing strict YAML-only scenario parsing and Pydantic v2 validation.

    Steps:
    1. Define constants and error class:
       - `ALLOWED_YAML_EXTENSIONS: frozenset[str] = frozenset({".yaml", ".yml"})`
       - `class ScenarioConfigError(ValueError):` raised for missing/unreadable files, non-YAML file extensions (`.json`, `.toml`, etc.), YAML parse errors, non-mapping YAML roots, and Pydantic validation failures.
    2. Define helper functions for YAML normalization without mutating caller inputs:
       - `_normalize_yaml_bucket_map(series: Any, context: str) -> Any`: if `series` is a `Mapping`, reject `bool` keys or non-`(str, int)` keys with `ScenarioConfigError`, convert non-bool `int` keys to `str(k)` (so both `"1": 8` and `1: 8` in YAML parse cleanly), and reject normalized key collisions (e.g., both `1` and `"1"`). Leave non-mappings untouched for Pydantic validation.
       - `_normalize_inbound_mapping(raw_inbound: Mapping[str, Any]) -> dict[str, Any]`: deep-copy `raw_inbound` and normalize bucket maps inside each `items[sku]` (`pio_demand_o`, `cumulative_demand_co`, `pre_replenishment_net_stock_ns_pre`).
       - `_normalize_outbound_mapping(raw_outbound: Mapping[str, Any]) -> dict[str, Any]`: deep-copy `raw_outbound` and normalize bucket maps in `station_schedule.active_stations_z`, `reserve_utilization.normal_utilization_theta1`, `reserve_utilization.excess_utilization_theta2`, and `item_schedules[sku].*`.
       - `_normalize_future_demand(raw_fd: Any) -> Any`: normalize bucket maps inside either `Mapping[sku, Mapping]` or `Sequence[Mapping[sku, Mapping]]` without touching `Sequence[int]` values.
    3. Define Pydantic v2 models (`ConfigDict(extra="forbid")`):
       - `ScenarioSolverConfig(_ScenarioModel)`:
         - `kind: Literal["baseline", "cli", "static"] = "baseline"` (if `"kind"` is absent in a before-validator and `"solver_cmd"` or `"command"` is provided and non-None, default `kind = "cli"`; accept `"command"` as alias for `"solver_cmd"` if `"solver_cmd"` is absent).
         - `solver_cmd: list[NonEmptyStr] | None = None`: accept either a `str` (split via `shlex.split`, rejecting empty or unbalanced quotes) or a non-empty `Sequence[str]` of non-empty strings.
         - `baseline_status: NonEmptyStr = "FEASIBLE"`
         - `timeout_seconds: FiniteFloat | None = Field(default=None, gt=0.0)`
         - `timeout_grace_seconds: FiniteFloat = Field(default=DEFAULT_TIMEOUT_GRACE_SECONDS, ge=0.0)`
         - `auto_enrich_outbound: bool = True`
         - `accepted_statuses: list[NonEmptyStr] | None = None` (reject empty list when provided)
         - `enforce_objective_match: bool = False`
         - `objective_tolerance: FiniteFloat = Field(default=DEFAULT_OBJECTIVE_TOL, ge=0.0)`
         - `static_schedules: list[str | dict[str, Any]] | None = None` (when `base_dir` context is passed or in `load_scenario_file`, resolve relative string file paths against `scenario_path.parent`, and apply `_normalize_outbound_mapping` to any inline `dict` schedule entries)
         - `sync_run_id: bool = False`
         - Model validator enforcing: `kind == "cli"` requires non-empty `solver_cmd`, and `kind != "cli"` forbids non-None `solver_cmd`.
       - `RollingHorizonScenarioConfig(_ScenarioModel)`:
         - `execution_buckets: NonBoolInt = Field(gt=0)`
         - `num_steps: NonBoolInt | None = Field(default=None, gt=0)` (accept `steps` as input alias in a before-validator; reject specifying both `steps` and `num_steps` with conflicting values)
         - `total_buckets: NonBoolInt | None = Field(default=None, gt=0)`
         - `future_demand: dict[NonEmptyStr, list[NonBoolInt] | dict[str, NonBoolInt]] | list[dict[NonEmptyStr, list[NonBoolInt] | dict[str, NonBoolInt]]] | None = None` (validate every integer demand entry is a non-bool `int >= 0`!)
         - `zero_pad_future_demand: bool = False`
         - Model validator enforcing `(self.num_steps is None) != (self.total_buckets is None)`.
       - `ScenarioConfig(_ScenarioModel)`:
         - `schema_version: NonEmptyStr = "1.0"`
         - `name: NonEmptyStr | None = None`
         - `description: str | None = None`
         - `mode: Literal["single_shot", "rolling_horizon"] | None = None`
         - `inbound: InboundPayload`
         - `reference_outbound: OutboundPayload | None = None`
         - `rolling_horizon: RollingHorizonScenarioConfig | None = None`
         - `solver: ScenarioSolverConfig = Field(default_factory=ScenarioSolverConfig)`
         - Before-validator supporting both nested `inbound: {...}` AND flat Section 5.1 YAML (when `"inbound"` is absent and `{"run_metadata", "horizon", "warehouse_config", "policy", "items"}.issubset(data.keys())`).
         - After-validator resolving `mode` (`"rolling_horizon"` if `rolling_horizon` is present else `"single_shot"` when `mode is None`), rejecting `mode == "rolling_horizon"` without `rolling_horizon`, and checking `rolling_horizon.execution_buckets <= inbound.horizon.t_max` when `rolling_horizon` is present.
    4. Implement public loader functions:
       - `load_scenario_dict(raw_data: Mapping[str, Any], *, enrich_inbound: bool = True, enrich_outbound: bool = True, base_dir: Path | None = None) -> ScenarioConfig`:
         - Pre-enrich `inbound` via `enrich_inbound_payload` when `enrich_inbound=True` (else strict `InboundPayload.model_validate`), pre-enrich `reference_outbound` via `enrich_outbound_payload` when `enrich_outbound=True` (else strict `OutboundPayload.model_validate`), resolve relative string paths in `solver.static_schedules` against `base_dir` if provided, validate `ScenarioConfig`, and wrap any `ValidationError` or `ValueError` in `ScenarioConfigError`.
       - `load_scenario_yaml(yaml_text: str, *, enrich_inbound: bool = True, enrich_outbound: bool = True, base_dir: Path | None = None) -> ScenarioConfig`:
         - Parse via `yaml.safe_load`, verify root is a non-empty `Mapping`, delegate to `load_scenario_dict`.
       - `load_scenario_file(path: str | os.PathLike[str], *, enrich_inbound: bool = True, enrich_outbound: bool = True) -> ScenarioConfig`:
         - Enforce `Path(path).suffix.lower() in ALLOWED_YAML_EXTENSIONS` BEFORE/regardless of content so `.json` scenario paths always raise `ScenarioConfigError` per `ADR-V4-14`.
         - Read UTF-8 file and delegate to `load_scenario_yaml(..., base_dir=file_path.parent)`.

    AVOID: Using `yaml.load` instead of `yaml.safe_load`, or accepting `.json` files in `load_scenario_file` (violates ADR-V4-14).
    AVOID: Mutating `raw_data` passed to `load_scenario_dict`.
    USE: `enrich_inbound_payload` and `enrich_outbound_payload` so compact Section 5.1/5.2 YAML definitions work seamlessly while still allowing `enrich_inbound=False`/`enrich_outbound=False` strict mode.
  </action>
  <verify>
    ./simplified_warehouse_sim/.venv/bin/python -c "from simplified_warehouse_sim.scenarios import ScenarioConfig, load_scenario_file, load_scenario_yaml, ScenarioConfigError; print(ScenarioConfig.__name__, load_scenario_file.__name__)"
  </verify>
  <done>
    `scenarios.py` implements strict YAML-only scenario schemas (`ScenarioConfig`, `RollingHorizonScenarioConfig`, `ScenarioSolverConfig`), `ScenarioConfigError`, and loaders (`load_scenario_dict`, `load_scenario_yaml`, `load_scenario_file`).
  </done>
</task>

<task type="auto">
  <name>Create canonical YAML scenario fixtures under simplified_warehouse_sim/scenarios/</name>
  <files>
    simplified_warehouse_sim/scenarios/section_5_example.yaml
    simplified_warehouse_sim/scenarios/rolling_horizon_example.yaml
    simplified_warehouse_sim/scenarios/strict_deadline_example.yaml
  </files>
  <action>
    Author the three canonical YAML scenario fixtures in `simplified_warehouse_sim/scenarios/`.

    Steps:
    1. Create `simplified_warehouse_sim/scenarios/section_5_example.yaml`:
       - `schema_version: "1.0"`, `name: "section_5_example"`, `mode: "single_shot"`.
       - Exact Section 5.1 `inbound` parameters for `SKU_A` (`L=2.5`, `K=2`, `CPP=40`, `CPL=8`, `I0=16`, `pio_demand_o: {"1": 8, "2": 24, "3": 16, "4": 24}`) and `SKU_B` (`L=3.0`, `K=2`, `CPP=36`, `CPL=6`, `I0=12`, `pio_demand_o: {"1": 12, "2": 18, "3": 24, "4": 18}`), `horizon: {t_max: 4, t_bucket_duration: 15.0}`, `warehouse_config: {total_capacity_s: 150, safety_limit_s_lim: 100, max_stations_a: 4, max_station_spread_z_delta: 1}`, `policy: {objective_weights: [0.05, 0.65, 0.15, 0.15], alpha_1_normal_penalty: 0.1, alpha_2_safety_penalty: 5.0, strict_deadline_mode: false}`, `run_metadata: {run_id: "OPT-2026-11-18T08:00:00Z", solver_strategy: "MILP", time_limit_seconds: 60}`.
       - Companion Section 5.2 `reference_outbound` (`run_id: "OPT-2026-11-18T08:00:00Z"`, `status: "OPTIMAL"`, `objective_value_j: 1.54`, `solve_time_seconds: 0.08`, `station_schedule` `Z_t=2`, `item_schedules` matching Section 5.2, and physically consistent `normal_utilization_theta1: {"1": 22.0, "2": 16.0, "3": 16.0, "4": 16.0}`, `excess_utilization_theta2: {"1": 0.0, "2": 0.0, "3": 0.0, "4": 0.0}` with a YAML comment explaining that `22/16/16/16` equals `sum_i I_{i,t}` vs the illustrative `24/18/18` typo in Section 5.2 text, and keeping `1.54` per ADR-V4-07).
       - `solver: {kind: "static", enforce_objective_match: false}` so `run-single-shot` runs the Section 5.1/5.2 pair cleanly out of the box.
    2. Create `simplified_warehouse_sim/scenarios/rolling_horizon_example.yaml`:
       - `schema_version: "1.0"`, `name: "rolling_horizon_example"`, `mode: "rolling_horizon"`.
       - `horizon: {t_max: 4, t_bucket_duration: 15.0}`, `warehouse_config: {total_capacity_s: 150, safety_limit_s_lim: 90, max_stations_a: 4, max_station_spread_z_delta: 1}`, `policy: {objective_weights: [0.05, 0.65, 0.15, 0.15], alpha_1_normal_penalty: 0.1, alpha_2_safety_penalty: 5.0, strict_deadline_mode: false}`.
       - Multi-SKU items including BOTH an `LPP_i == 1` SKU (`SKU_SINGLE_LAYER`: `layer_proc_time_l: 3.0`, `max_pallets_per_bucket_k: 2`, `cases_per_pallet_cpp: 10`, `cases_per_layer_cpl: 10`, `initial_inventory_i0: 10`, `pio_demand_o: {"1": 10, "2": 10, "3": 20, "4": 10}`) and an `LPP_i > 1` SKU (`SKU_MULTI_LAYER`: `layer_proc_time_l: 2.5`, `max_pallets_per_bucket_k: 2`, `cases_per_pallet_cpp: 32`, `cases_per_layer_cpl: 8`, `initial_inventory_i0: 16`, `pio_demand_o: {"1": 8, "2": 24, "3": 16, "4": 24}`).
       - `rolling_horizon`: `execution_buckets: 2`, `steps: 3`, `zero_pad_future_demand: false`, and 8-bucket global `future_demand`:
         - `SKU_SINGLE_LAYER: [10, 10, 20, 10, 10, 20, 10, 10]`
         - `SKU_MULTI_LAYER: [8, 24, 16, 24, 16, 8, 24, 16]`
       - `solver: {kind: "baseline", baseline_status: "FEASIBLE", enforce_objective_match: true}`.
    3. Create `simplified_warehouse_sim/scenarios/strict_deadline_example.yaml`:
       - `schema_version: "1.0"`, `name: "strict_deadline_example"`, `mode: "single_shot"`.
       - `horizon: {t_max: 4, t_bucket_duration: 15.0}`, `warehouse_config: {total_capacity_s: 120, safety_limit_s_lim: 70, max_stations_a: 3, max_station_spread_z_delta: 1}`, `policy: {objective_weights: [0.10, 0.60, 0.15, 0.15], alpha_1_normal_penalty: 0.1, alpha_2_safety_penalty: 4.0, strict_deadline_mode: true}`.
       - Items exercising High Bay pre-pull under strict deadline feasibility (`I_{i,0} + t * K_i * CPP_i >= CO_{i,t}`):
         - `SKU_URGENT`: `layer_proc_time_l: 2.5`, `max_pallets_per_bucket_k: 1`, `cases_per_pallet_cpp: 32`, `cases_per_layer_cpl: 8`, `initial_inventory_i0: 8`, `pio_demand_o: {"1": 8, "2": 16, "3": 48, "4": 16}`
         - `SKU_BUFFER`: `layer_proc_time_l: 3.0`, `max_pallets_per_bucket_k: 2`, `cases_per_pallet_cpp: 24`, `cases_per_layer_cpl: 6`, `initial_inventory_i0: 12`, `pio_demand_o: {"1": 6, "2": 18, "3": 12, "4": 24}`
       - `solver: {kind: "baseline", baseline_status: "FEASIBLE", enforce_objective_match: true}`.

    AVOID: Using JSON syntax or unquoted non-standard types in the YAML fixtures; always quote bucket keys `"1"`, `"2"`, etc.
    USE: `load_scenario_file` + `verify_outbound_schedule` + `RollingHorizonOrchestrator` to verify all three bundled YAML files load and execute cleanly.
  </action>
  <verify>
    ./simplified_warehouse_sim/.venv/bin/python -c "from simplified_warehouse_sim.scenarios import load_scenario_file; s1 = load_scenario_file('simplified_warehouse_sim/scenarios/section_5_example.yaml'); s2 = load_scenario_file('simplified_warehouse_sim/scenarios/rolling_horizon_example.yaml'); s3 = load_scenario_file('simplified_warehouse_sim/scenarios/strict_deadline_example.yaml'); print(s1.name, s2.name, s3.name)"
  </verify>
  <done>
    All three canonical YAML scenario fixtures exist under `simplified_warehouse_sim/scenarios/` and validate cleanly with `load_scenario_file`.
  </done>
</task>

<task type="auto">
  <name>Write unit and integration tests for YAML scenario loading in tests/test_scenarios.py</name>
  <files>
    simplified_warehouse_sim/tests/test_scenarios.py
  </files>
  <action>
    Create `simplified_warehouse_sim/tests/test_scenarios.py` covering YAML-only scenario parsing, bundled fixtures, validation guards, and orchestrator integration.

    Steps:
    1. Test loading all three bundled YAML fixtures (`section_5_example.yaml`, `rolling_horizon_example.yaml`, `strict_deadline_example.yaml`):
       - Verify Section 5.1 enrichment (`LPP_A=5`, `CO_A`, `NS_pre_A`), Section 5.2 `reference_outbound` verification passes (`verify_outbound_schedule(...).is_valid is True`), `rolling_horizon_example.yaml` runs cleanly for 3 steps (6 buckets) with `RollingHorizonOrchestrator` and enforces `LPP_i == 1` zero-fixing on `SKU_SINGLE_LAYER`, and `strict_deadline_example.yaml` runs with zero backlog (`enforce_objective_match=True`).
    2. Test YAML-only enforcement (`ADR-V4-14`):
       - Passing a `.json` file (even containing valid JSON/YAML data) to `load_scenario_file` raises `ScenarioConfigError`.
       - Passing `.txt`, missing files, directory paths, empty YAML files, malformed YAML syntax, or non-mapping YAML roots (lists/scalars) raises `ScenarioConfigError`.
       - Verify `.yml` extension is accepted alongside `.yaml`.
    3. Test schema edge cases:
       - Flat Section 5.1 YAML (top-level `run_metadata`..`items` without `inbound:` wrapper) loads cleanly.
       - Unquoted YAML integer bucket keys (`1: 8`) normalize safely, while `bool` keys or conflicting `1` + `"1"` keys raise `ScenarioConfigError`.
       - `enrich_inbound=False` / `enrich_outbound=False` reject scenarios missing derived ADR-V4-04 fields with `ScenarioConfigError`.
       - `rolling_horizon` accepts `steps` or `num_steps` or `total_buckets`, rejects providing both or neither, rejects `execution_buckets > t_max`, and parses `solver_cmd` strings/lists cleanly while rejecting `kind="cli"` without `solver_cmd` or `kind="baseline"` with `solver_cmd`.
       - Relative path resolution in `solver.static_schedules` resolves relative to the scenario YAML directory without mutating caller dicts in `load_scenario_dict`.

    AVOID: Skipping negative `.json` extension and malformed YAML tests.
    USE: `./simplified_warehouse_sim/.venv/bin/pytest simplified_warehouse_sim/tests/test_scenarios.py -v` to confirm all tests pass.
  </action>
  <verify>
    ./simplified_warehouse_sim/.venv/bin/pytest simplified_warehouse_sim/tests/test_scenarios.py -v
  </verify>
  <done>
    All tests in `simplified_warehouse_sim/tests/test_scenarios.py` pass under `./simplified_warehouse_sim/.venv/bin/pytest`.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `scenarios.py` rejects `.json` and non-YAML scenario files with `ScenarioConfigError` (`ADR-V4-14`)
- [ ] `section_5_example.yaml`, `rolling_horizon_example.yaml`, and `strict_deadline_example.yaml` exist, load cleanly, and validate against `InboundPayload`/`OutboundPayload`/orchestrator
- [ ] `simplified_warehouse_sim/tests/test_scenarios.py` passes completely via `./simplified_warehouse_sim/.venv/bin/pytest`
