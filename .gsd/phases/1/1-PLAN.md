---
phase: 1
plan: 1
wave: 1
depends_on: []
files_modified:
  - simplified_warehouse_sim/pyproject.toml
  - simplified_warehouse_sim/requirements.txt
  - simplified_warehouse_sim/src/simplified_warehouse_sim/__init__.py
  - simplified_warehouse_sim/src/simplified_warehouse_sim/schemas.py
  - simplified_warehouse_sim/tests/test_schemas.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "Dedicated Python 3.13 virtual environment exists at ./simplified_warehouse_sim/.venv with pydantic>=2.0, pytest>=8.0, pyyaml>=6.0, and editable simplified-warehouse-sim installed"
    - "InboundPayload and OutboundPayload Pydantic v2 models strictly enforce Section 2, Section 3, and Section 5.1/5.2 schemas with 1-indexed string bucket keys '1'..'T_max'"
    - "Derived fields (layers_per_pallet_lpp, cumulative_demand_co, pre_replenishment_net_stock_ns_pre, total_pallets_retrieved, cumulative_cases_cr, cumulative_workload_cw, net_stock_ns) are explicitly required in InboundPayload and OutboundPayload and verified for mathematical consistency against base fields"
    - "./warehouse_sim remains completely unmodified"
  artifacts:
    - "simplified_warehouse_sim/pyproject.toml exists"
    - "simplified_warehouse_sim/requirements.txt exists"
    - "simplified_warehouse_sim/.venv/bin/python exists (Python 3.13)"
    - "simplified_warehouse_sim/src/simplified_warehouse_sim/__init__.py exists"
    - "simplified_warehouse_sim/src/simplified_warehouse_sim/schemas.py exists"
    - "simplified_warehouse_sim/tests/test_schemas.py exists and passes"
  key_links:
    - "pyproject.toml configures src layout pythonpath and pytest testpaths for simplified_warehouse_sim"
    - "InboundPayload validates all item bucket series against horizon.t_max"
    - "OutboundPayload validates station_schedule, reserve_utilization, and all item_schedules against contiguous 1..T_max bucket keys"
---

# Plan 1.1: Package Scaffolding, Python 3.13 Environment & Inbound/Outbound Schemas

## Objective
Establish the `./simplified_warehouse_sim` package layout, Python 3.13 virtual environment, and exact Pydantic v2 Inbound (Sections 2 & 5.1) and Outbound (Sections 3 & 5.2) JSON schemas with explicit derived-field validation.

Purpose: Provide the isolated runtime and authoritative contract models required before implementing Section 2.5 pre-computation and Section 4 pre-flight validation, without touching `./warehouse_sim`.
Output: `./simplified_warehouse_sim/.venv`, packaging manifests (`pyproject.toml`, `requirements.txt`), `schemas.py`, and `tests/test_schemas.py`.

## Context
Load these files for context:
- .gsd/SPEC.md
- .gsd/DECISIONS.md
- warehouse_solver_interface_requirements.md

## Tasks

<task type="auto">
  <name>Create ./simplified_warehouse_sim package scaffolding and Python 3.13 .venv</name>
  <files>
    simplified_warehouse_sim/pyproject.toml
    simplified_warehouse_sim/requirements.txt
    simplified_warehouse_sim/src/simplified_warehouse_sim/__init__.py
  </files>
  <action>
    Create the isolated `./simplified_warehouse_sim` project skeleton and its dedicated Python 3.13 virtual environment per ADR-V4-06.

    Steps:
    1. Create directories `simplified_warehouse_sim/src/simplified_warehouse_sim` and `simplified_warehouse_sim/tests`.
    2. Write `simplified_warehouse_sim/requirements.txt` containing:
       - `pydantic>=2.0`
       - `pytest>=8.0`
       - `pyyaml>=6.0`
    3. Write `simplified_warehouse_sim/pyproject.toml` with:
       - `[build-system]` requiring `setuptools>=68.0` with `setuptools.build_meta`
       - `[project]` named `simplified-warehouse-sim`, `version = "0.1.0"`, `requires-python = ">=3.13"`, `dependencies = ["pydantic>=2.0", "pyyaml>=6.0"]`, `[project.optional-dependencies] dev = ["pytest>=8.0"]`
       - `[tool.setuptools.packages.find]` with `where = ["src"]`
       - `[tool.pytest.ini_options]` with `testpaths = ["tests"]` and `pythonpath = ["src"]`
    4. Write a minimal docstring-only `simplified_warehouse_sim/src/simplified_warehouse_sim/__init__.py` (exports will be wired in Plan 1.3 once all Phase 1 modules exist).
    5. Create `./simplified_warehouse_sim/.venv` using Python 3.13 (`python3.13 -m venv simplified_warehouse_sim/.venv`; if `python3.13` is not directly on PATH, locate the Python 3.13 interpreter on the host without modifying `./warehouse_sim`).
    6. Install packages into `./simplified_warehouse_sim/.venv` with sequential single commands (no `&&` or `||`):
       - `./simplified_warehouse_sim/.venv/bin/python -m pip install --upgrade pip setuptools`
       - `./simplified_warehouse_sim/.venv/bin/python -m pip install -r simplified_warehouse_sim/requirements.txt`
       - `./simplified_warehouse_sim/.venv/bin/python -m pip install --no-build-isolation -e ./simplified_warehouse_sim`

    AVOID: Modifying or installing anything inside `./warehouse_sim` or `./warehouse_sim/.venv`, because ADR-V4-06 mandates complete environment isolation.
    AVOID: Placing `__init__.py` directly inside `./simplified_warehouse_sim/` without `src/`, because running Python from the repo root would cause namespace-shadowing issues.
    USE: `src/simplified_warehouse_sim/` layout with editable install and `pyproject.toml` `pythonpath = ["src"]` so imports resolve cleanly from both repo root and `./simplified_warehouse_sim`.
  </action>
  <verify>
    ./simplified_warehouse_sim/.venv/bin/python -c "import sys, pydantic, yaml, pytest, simplified_warehouse_sim; assert sys.version_info[:2] == (3, 13); print(sys.version, pydantic.__version__, simplified_warehouse_sim.__file__)"
    ./simplified_warehouse_sim/.venv/bin/pytest --version
  </verify>
  <done>
    Python 3.13 `.venv` is active at `./simplified_warehouse_sim/.venv`, `pydantic`, `yaml`, `pytest`, and `simplified_warehouse_sim` import cleanly, and `./warehouse_sim` has zero changes.
  </done>
</task>

<task type="auto">
  <name>Implement Pydantic v2 Inbound and Outbound schemas with explicit derived-field validation</name>
  <files>
    simplified_warehouse_sim/src/simplified_warehouse_sim/schemas.py
  </files>
  <action>
    Implement exact Pydantic v2 models matching `warehouse_solver_interface_requirements.md` Sections 2, 3, 5.1, and 5.2 and ADR-V4-04.

    Steps:
    1. Define shared type guards and bucket-validation helpers:
       - `NonBoolInt`: `Annotated[int, BeforeValidator(...)]` rejecting `bool`, `float`, and non-int values (`isinstance(v, bool) or not isinstance(v, int)`).
       - `FiniteFloat`: `Annotated[float, BeforeValidator(...)]` rejecting `bool` and non-finite floats (`NaN`, `inf`, `-inf`), while accepting Python/JSON ints and floats (e.g. `time_limit_seconds: 60` or `1.0`).
       - `NonEmptyStr`: `Annotated[str, StringConstraints(min_length=1, strip_whitespace=True)]`.
       - `validate_bucket_series(series, expected_t_max, field_name)`: verifies all dict keys are `str` (rejecting non-string keys like int `1`) and exact key set equals `{str(t) for t in range(1, expected_t_max + 1)}`, rejecting `"0"`, missing buckets, or buckets beyond `t_max`.
       - Configure all models with `ConfigDict(extra="forbid")` so typos in JSON field names fail fast.
    2. Implement Inbound models (Sections 2 & 5.1):
       - `InboundRunMetadata`: `run_id: NonEmptyStr`, `solver_strategy: NonEmptyStr`, `time_limit_seconds: FiniteFloat = Field(gt=0.0)`.
       - `HorizonConfig`: `t_max: NonBoolInt = Field(gt=0)`, `t_bucket_duration: FiniteFloat = Field(gt=0.0)`.
       - `WarehouseConfig`: `total_capacity_s: NonBoolInt = Field(gt=0)`, `safety_limit_s_lim: NonBoolInt`, `max_stations_a: NonBoolInt = Field(gt=0)`, `max_station_spread_z_delta: NonBoolInt = Field(ge=0)`. Validate `max_station_spread_z_delta <= max_stations_a`. Note: keep `0 < safety_limit_s_lim < total_capacity_s` in Section 4 pre-flight validation (Plan 1.3) so `InboundPayload` instances can be passed to `validate_inbound_preflight` to emit `ERR_CAPACITY_CONSISTENCY`.
       - `SolverPolicyConfig`: `objective_weights: list[FiniteFloat] = Field(min_length=4, max_length=4)`, `alpha_1_normal_penalty: FiniteFloat`, `alpha_2_safety_penalty: FiniteFloat`, `strict_deadline_mode: bool`. Note: keep `w_k >= 0`, `|sum(w_k) - 1| <= 1e-6`, and `0 < alpha_1 < alpha_2` in Section 4 pre-flight validation (Plan 1.3) so invalid policies can be collected in a single pre-flight pass.
       - `InboundItemData`:
         - Base fields: `layer_proc_time_l: FiniteFloat = Field(gt=0.0)`, `max_pallets_per_bucket_k: NonBoolInt = Field(ge=0)`, `cases_per_pallet_cpp: NonBoolInt = Field(gt=0)`, `cases_per_layer_cpl: NonBoolInt = Field(gt=0)`, `initial_inventory_i0: NonBoolInt = Field(ge=0)`, `pio_demand_o: dict[str, NonBoolInt]`.
         - Explicitly required derived fields (ADR-V4-04): `layers_per_pallet_lpp: NonBoolInt = Field(ge=1)`, `cumulative_demand_co: dict[str, NonBoolInt]`, `pre_replenishment_net_stock_ns_pre: dict[str, NonBoolInt]`. (Do NOT put `ge=0` on `pre_replenishment_net_stock_ns_pre` because $NS_{i,t}^{pre}$ is signed and frequently negative!).
         - Model validator on `InboundItemData`: verify `pio_demand_o` values `>= 0`; verify `pio_demand_o`, `cumulative_demand_co`, and `pre_replenishment_net_stock_ns_pre` all have contiguous `"1".."T"` keys; verify `cumulative_demand_co[str(t)] == sum(pio_demand_o[str(tau)] for tau in 1..t)`; verify `pre_replenishment_net_stock_ns_pre[str(t)] == initial_inventory_i0 - cumulative_demand_co[str(t)]`; and when `cases_per_pallet_cpp % cases_per_layer_cpl == 0`, verify `layers_per_pallet_lpp == cases_per_pallet_cpp // cases_per_layer_cpl`. (Leave non-divisible `cpp % cpl != 0` to Section 4 pre-flight `ERR_LAYER_DIVISIBILITY`!).
       - `InboundPayload`: `run_metadata`, `horizon`, `warehouse_config`, `policy`, `items: dict[NonEmptyStr, InboundItemData] = Field(min_length=1)`. Model validator verifies every SKU's bucket series has exact keys `"1".."horizon.t_max"`.
    3. Implement Outbound models (Sections 3 & 5.2):
       - `OutboundRunMetadata`: `run_id: NonEmptyStr`, `status: NonEmptyStr`, `objective_value_j: FiniteFloat = Field(ge=0.0)`, `solve_time_seconds: FiniteFloat = Field(ge=0.0)`.
       - `StationSchedule`: `min_active_stations: NonBoolInt = Field(ge=0)`, `max_active_stations: NonBoolInt = Field(ge=0)`, `active_stations_z: dict[str, NonBoolInt]`. Validate non-empty contiguous `"1".."T_max"` keys, all `active_stations_z` values `>= 0`, `min_active_stations <= max_active_stations`, and `min_active_stations <= Z_t <= max_active_stations` for all `t`.
       - `ReserveUtilization`: `normal_utilization_theta1: dict[str, FiniteFloat]`, `excess_utilization_theta2: dict[str, FiniteFloat]`. Validate non-empty contiguous `"1".."T_max"` keys matching each other and all values `>= 0.0`.
       - `OutboundItemSchedule`:
         - Base Section 5.2 fields: `completed_layers_n`, `replenished_cases_r`, `full_pallets_p_full`, `partial_pallets_p_part`, `partial_pallet_layers_n_part` (all `dict[str, NonBoolInt]` with values `>= 0`); `effective_workload_w`, `on_hand_inventory_i`, `backlog_delta` (all `dict[str, FiniteFloat]` with values `>= 0.0`).
         - Explicitly required derived fields (ADR-V4-04): `total_pallets_retrieved: dict[str, NonBoolInt]`, `cumulative_cases_cr: dict[str, NonBoolInt]`, `cumulative_workload_cw: dict[str, FiniteFloat]`, `net_stock_ns: dict[str, FiniteFloat]`. (Do NOT put `ge=0` on `net_stock_ns`, as domain is $\mathbb{R}$!).
         - Model validator on `OutboundItemSchedule`: verify all 12 bucketed dicts are non-empty and share exact contiguous `"1".."T_max"` keys; verify `total_pallets_retrieved[t] == full_pallets_p_full[t] + partial_pallets_p_part[t]`; verify `cumulative_cases_cr[t] == sum(replenished_cases_r[1..t])`; verify `abs(cumulative_workload_cw[t] - sum(effective_workload_w[1..t])) <= 1e-6`; verify `abs(net_stock_ns[t] - (on_hand_inventory_i[t] - backlog_delta[t])) <= 1e-6`.
       - `OutboundPayload`: `run_metadata`, `station_schedule`, `reserve_utilization`, `item_schedules: dict[NonEmptyStr, OutboundItemSchedule] = Field(min_length=1)`. Add `@property def t_max(self) -> int` (NOT `@computed_field`, so `.model_dump()` matches Section 5.2 JSON without extra keys) and validate all bucketed series across `station_schedule`, `reserve_utilization`, and every SKU in `item_schedules` have exact keys `"1".."t_max"`.

    AVOID: Putting the 5 Section 4 relational checks (`CPP_i % CPL_i == 0`, `0 < S_lim < S`, `sum(I_0) <= S`, `w_k >= 0` & `sum(w) == 1`, `0 < alpha_1 < alpha_2`, strict deadline feasibility) inside `InboundPayload` validators, because doing so would prevent passing an `InboundPayload` with multiple Section 4 violations into `validate_inbound_preflight` for single-pass error reporting.
    AVOID: Putting `ge=0` on `pre_replenishment_net_stock_ns_pre` or `net_stock_ns`, because net stock can legitimately be negative.
    USE: `BeforeValidator` guards against `bool` and non-finite floats so Python's `isinstance(True, int)` behavior cannot silently corrupt numeric fields.
  </action>
  <verify>
    ./simplified_warehouse_sim/.venv/bin/python -c "from simplified_warehouse_sim.schemas import InboundPayload, OutboundPayload; print(InboundPayload.__name__, OutboundPayload.__name__)"
  </verify>
  <done>
    `schemas.py` defines all Inbound and Outbound Pydantic v2 models with strict 1-indexed `"1".."T_max"` bucket validation and ADR-V4-04 derived-field checks, and imports without error in `.venv`.
  </done>
</task>

<task type="auto">
  <name>Write unit tests for Inbound/Outbound schemas and ADR-V4-04 derived-field enforcement</name>
  <files>
    simplified_warehouse_sim/tests/test_schemas.py
  </files>
  <action>
    Write targeted `pytest` coverage in `simplified_warehouse_sim/tests/test_schemas.py` proving schema compliance, bucket key discipline, and ADR-V4-04 explicit derived-field validation.

    Steps:
    1. Build helper dicts in the test file representing valid enriched Section 5.1 Inbound (`SKU_A`, `SKU_B`, `t_max=4`, including `layers_per_pallet_lpp`, `cumulative_demand_co`, `pre_replenishment_net_stock_ns_pre`) and valid enriched Section 5.2 Outbound (`SKU_A`, `SKU_B`, including `total_pallets_retrieved`, `cumulative_cases_cr`, `cumulative_workload_cw`, `net_stock_ns`).
    2. Test happy-path validation and JSON round-trip (`model_dump_json()` -> `model_validate_json()`) for both `InboundPayload` and `OutboundPayload`, verifying negative `pre_replenishment_net_stock_ns_pre` values (`-16`, `-32`, `-56`) and `OutboundPayload.t_max == 4`.
    3. Test ADR-V4-04 explicit presence & mismatch rejection:
       - Missing `layers_per_pallet_lpp`, missing `cumulative_demand_co`, or missing `pre_replenishment_net_stock_ns_pre` raises `ValidationError`.
       - Wrong `layers_per_pallet_lpp` when divisible (`cpp=40, cpl=8, lpp=6`), wrong `cumulative_demand_co`, or wrong `pre_replenishment_net_stock_ns_pre` raises `ValidationError`.
       - Missing `total_pallets_retrieved`, missing `cumulative_cases_cr`, missing `cumulative_workload_cw`, or missing `net_stock_ns` in Outbound raises `ValidationError`.
       - Inconsistent `total_pallets_retrieved`, `cumulative_cases_cr`, `cumulative_workload_cw`, or `net_stock_ns` raises `ValidationError`.
    4. Test 1-indexed bucket key enforcement and structural domain guards:
       - 0-indexed key `"0"`, missing bucket `"3"`, extra key `"5"`, non-string key `1` (if passed in dict), empty `items` / `item_schedules`, `t_max <= 0`, `z_delta > max_stations_a`, boolean passed as int (`True` for `t_max` or `cases_per_pallet_cpp`), and `NaN`/`inf` floats all raise `ValidationError`.
       - Verify `OutboundPayload` rejects mismatched bucket horizons between `station_schedule`, `reserve_utilization`, and `item_schedules`, and rejects `min_active_stations > active_stations_z[t]` or `max_active_stations < active_stations_z[t]`.

    AVOID: Importing from `warehouse_sim` anywhere in `tests/test_schemas.py`.
    USE: `pytest.raises(ValidationError)` with field-specific error substring assertions so tests prove the right validation rule fired.
  </action>
  <verify>
    ./simplified_warehouse_sim/.venv/bin/pytest simplified_warehouse_sim/tests/test_schemas.py -v
  </verify>
  <done>
    All tests in `simplified_warehouse_sim/tests/test_schemas.py` pass with 0 failures under `./simplified_warehouse_sim/.venv/bin/pytest`.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `./simplified_warehouse_sim/.venv` runs Python 3.13 with `pydantic>=2.0`, `pytest>=8.0`, `pyyaml>=6.0`, and `simplified_warehouse_sim` installed
- [ ] `InboundPayload` and `OutboundPayload` enforce all Section 2, 3, and 5.1/5.2 fields, 1-indexed `"1".."T_max"` bucket keys, and ADR-V4-04 derived-field presence & consistency
- [ ] `simplified_warehouse_sim/tests/test_schemas.py` passes completely via `./simplified_warehouse_sim/.venv/bin/pytest`

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] `./warehouse_sim` untouched
