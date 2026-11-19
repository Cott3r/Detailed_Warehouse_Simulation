---
phase: 1
plan: 3
wave: 3
depends_on:
  - "1"
  - "2"
files_modified:
  - simplified_warehouse_sim/src/simplified_warehouse_sim/validation.py
  - simplified_warehouse_sim/src/simplified_warehouse_sim/__init__.py
  - simplified_warehouse_sim/tests/test_preflight_validation.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "validate_inbound_preflight evaluates all 5 Section 4 checks (Layer Divisibility, Capacity Consistency, Weight Normalization, Convex Piecewise Penalty, Strict Deadline Feasibility) in a single pass without short-circuiting"
    - "PreFlightValidationResult returns canonical error codes (ERR_LAYER_DIVISIBILITY, ERR_CAPACITY_CONSISTENCY, ERR_WEIGHT_NORMALIZATION, ERR_CONVEX_PENALTY, ERR_STRICT_DEADLINE_INFEASIBLE) with per-item/per-bucket details"
    - "Items with LPP_i == 1 pass Check 1 and populate partial_pallet_zero_fixing metadata documenting P_{i,t}^{part} = 0 and N_{i,t}^{part} = 0"
    - "All Phase 1 public classes and helpers are exported from simplified_warehouse_sim and the full Phase 1 pytest suite passes"
  artifacts:
    - "simplified_warehouse_sim/src/simplified_warehouse_sim/validation.py exists"
    - "simplified_warehouse_sim/src/simplified_warehouse_sim/__init__.py exports schemas, preprocessing, and validation symbols"
    - "simplified_warehouse_sim/tests/test_preflight_validation.py exists and passes"
  key_links:
    - "validation.py consumes InboundPayload from simplified_warehouse_sim.schemas"
    - "__init__.py re-exports schemas, preprocessing, and validation public API"
    - "test_preflight_validation.py uses enrich_inbound_payload and validate_inbound_preflight end-to-end"
---

# Plan 1.3: Single-Pass Section 4 Pre-Flight Validation & Package Exports

## Objective
Implement the Section 4 pre-flight validation layer (`validation.py`) returning structured `PreFlightValidationResult` diagnostics in a single pass, wire public exports in `__init__.py`, and verify all 5 checks and edge cases with comprehensive `pytest` tests.

Purpose: Guarantee invalid configurations (non-divisible layers, capacity inconsistencies, unnormalized weights, non-convex penalties, and strict-deadline infeasibility) are caught cleanly with canonical error codes before solver invocation, while capturing `LPP_i == 1` partial-pallet zero-fixing metadata per ADR-V4-05.
Output: `validation.py`, updated `__init__.py`, and `tests/test_preflight_validation.py`.

## Context
Load these files for context:
- .gsd/SPEC.md
- .gsd/DECISIONS.md
- warehouse_solver_interface_requirements.md
- simplified_warehouse_sim/src/simplified_warehouse_sim/schemas.py
- simplified_warehouse_sim/src/simplified_warehouse_sim/preprocessing.py

## Tasks

<task type="auto">
  <name>Implement single-pass Section 4 pre-flight validator with structured error codes and LPP=1 metadata</name>
  <files>
    simplified_warehouse_sim/src/simplified_warehouse_sim/validation.py
  </files>
  <action>
    Implement `validation.py` covering all 5 Section 4 validation rules from `warehouse_solver_interface_requirements.md` and ADR-V4-05.

    Steps:
    1. Define `PreFlightErrorCode(str, Enum)` with the exact 5 canonical codes:
       - `ERR_LAYER_DIVISIBILITY = "ERR_LAYER_DIVISIBILITY"`
       - `ERR_CAPACITY_CONSISTENCY = "ERR_CAPACITY_CONSISTENCY"`
       - `ERR_WEIGHT_NORMALIZATION = "ERR_WEIGHT_NORMALIZATION"`
       - `ERR_CONVEX_PENALTY = "ERR_CONVEX_PENALTY"`
       - `ERR_STRICT_DEADLINE_INFEASIBLE = "ERR_STRICT_DEADLINE_INFEASIBLE"`
    2. Define structured Pydantic result models:
       - `PreFlightViolation`: `code: PreFlightErrorCode`, `message: str`, `item_id: str | None = None`, `bucket: str | None = None`, `details: dict[str, Any] = Field(default_factory=dict)`.
       - `PartialPalletFixingRule`: `item_id: str`, `layers_per_pallet_lpp: int`, `fix_partial_pallets_to_zero: bool = True`, `fixed_fields: list[str] = Field(default_factory=lambda: ["partial_pallets_p_part", "partial_pallet_layers_n_part"])`, `reason: str`.
       - `PreFlightValidationResult`: `is_valid: bool`, `errors: list[PreFlightViolation] = Field(default_factory=list)`, `partial_pallet_zero_fixing: dict[str, PartialPalletFixingRule] = Field(default_factory=dict)`, plus helper properties `error_codes -> list[PreFlightErrorCode]` (ordered unique codes) and `lpp_one_fixed_items -> list[str]` (list of item IDs in `partial_pallet_zero_fixing`).
    3. Implement `validate_inbound_preflight(payload: InboundPayload | Mapping[str, Any]) -> PreFlightValidationResult`:
       - If `payload` is a raw `Mapping` (not an `InboundPayload` instance), validate it via `InboundPayload.model_validate(payload)` first so un-enriched or structurally broken payloads fail ADR-V4-04 schema validation cleanly.
       - Run ALL 5 checks in a single pass, appending every violation to `errors` (do NOT return early on first failure):
         1. **Check 1 — Layer Divisibility (`ERR_LAYER_DIVISIBILITY`)**:
            For each `item_id, item` in `inbound.items.items()`:
            - Verify `item.cases_per_pallet_cpp % item.cases_per_layer_cpl == 0`, `(item.cases_per_pallet_cpp // item.cases_per_layer_cpl) >= 1`, and `item.layers_per_pallet_lpp == item.cases_per_pallet_cpp // item.cases_per_layer_cpl`.
            - If invalid, emit `PreFlightViolation(code=ERR_LAYER_DIVISIBILITY, item_id=item_id, ...)`.
            - Else if `item.layers_per_pallet_lpp == 1`, record `PartialPalletFixingRule` in `partial_pallet_zero_fixing[item_id]` noting that `(LPP_i - 1) == 0` requires `P_{i,t}^{part} = 0` and `N_{i,t}^{part} = 0` across all buckets.
         2. **Check 2 — Capacity Consistency (`ERR_CAPACITY_CONSISTENCY`)**:
            - Verify `0 < safety_limit_s_lim < total_capacity_s`; emit `PreFlightViolation` if violated.
            - Verify `sum(item.initial_inventory_i0 for item in inbound.items.values()) <= total_capacity_s`; emit `PreFlightViolation` if violated.
         3. **Check 3 — Weight Normalization (`ERR_WEIGHT_NORMALIZATION`)**:
            - Verify every weight `w_k >= 0.0` (emit violation with weight index details if any weight is negative).
            - Verify `abs(sum(objective_weights) - 1.0) <= 1e-6` (emit violation with actual sum if outside tolerance).
         4. **Check 4 — Convex Piecewise Penalty (`ERR_CONVEX_PENALTY`)**:
            - Verify `0.0 < alpha_1_normal_penalty < alpha_2_safety_penalty`; emit `PreFlightViolation` if violated.
         5. **Check 5 — Strict Deadline Feasibility (`ERR_STRICT_DEADLINE_INFEASIBLE`)**:
            - Only when `inbound.policy.strict_deadline_mode` is `True`:
              For each `item_id, item` in `inbound.items.items()` and each `t` in `1..inbound.horizon.t_max`:
              Compute `max_supply = item.initial_inventory_i0 + t * item.max_pallets_per_bucket_k * item.cases_per_pallet_cpp` and `co_t = item.cumulative_demand_co[str(t)]`.
              If `max_supply < co_t`, emit `PreFlightViolation(code=ERR_STRICT_DEADLINE_INFEASIBLE, item_id=item_id, bucket=str(t), details={...})`.
       - Return `PreFlightValidationResult(is_valid=(len(errors) == 0), errors=errors, partial_pallet_zero_fixing=partial_pallet_zero_fixing)`.
    4. Also provide convenience helper `enrich_and_validate_inbound(raw_payload: Mapping[str, Any] | InboundPayload) -> tuple[InboundPayload, PreFlightValidationResult]` calling `enrich_inbound_payload` followed by `validate_inbound_preflight`.

    AVOID: Returning early or raising an exception on the first failed check inside `validate_inbound_preflight`, because ADR-V4-05 requires collecting all violations across all 5 checks in a single pass.
    USE: Exact `1e-6` tolerance from Section 4 Rule 3 (`abs(sum(weights) - 1.0) <= 1e-6`) and strict inequality `0 < alpha_1 < alpha_2` from Section 4 Rule 4.
  </action>
  <verify>
    ./simplified_warehouse_sim/.venv/bin/python -c "from simplified_warehouse_sim.validation import PreFlightErrorCode, validate_inbound_preflight; print([c.value for c in PreFlightErrorCode])"
  </verify>
  <done>
    `validation.py` defines all 5 canonical `PreFlightErrorCode` values, structured `PreFlightValidationResult`, and single-pass `validate_inbound_preflight`.
  </done>
</task>

<task type="auto">
  <name>Wire public Phase 1 exports in simplified_warehouse_sim/__init__.py</name>
  <files>
    simplified_warehouse_sim/src/simplified_warehouse_sim/__init__.py
  </files>
  <action>
    Expose the clean public Phase 1 API from `simplified_warehouse_sim/__init__.py`.

    Steps:
    1. Import and re-export from `.schemas`:
       `InboundRunMetadata`, `HorizonConfig`, `WarehouseConfig`, `SolverPolicyConfig`, `InboundItemData`, `InboundPayload`, `OutboundRunMetadata`, `StationSchedule`, `ReserveUtilization`, `OutboundItemSchedule`, `OutboundPayload`.
    2. Import and re-export from `.preprocessing`:
       `precompute_item_demand_and_net_stock`, `enrich_inbound_payload`, `enrich_outbound_payload`.
    3. Import and re-export from `.validation`:
       `PreFlightErrorCode`, `PreFlightViolation`, `PartialPalletFixingRule`, `PreFlightValidationResult`, `validate_inbound_preflight`, `enrich_and_validate_inbound`.
    4. Define `__all__` listing every exported symbol in alphabetical or logical group order.

    AVOID: Circular imports across `schemas.py`, `preprocessing.py`, and `validation.py` (dependency order is strictly `schemas` -> `preprocessing` -> `validation` -> `__init__`).
    USE: Explicit `__all__` so static analyzers and downstream Phase 2–4 modules have a clear package surface.
  </action>
  <verify>
    ./simplified_warehouse_sim/.venv/bin/python -c "import simplified_warehouse_sim as sim; print(len(sim.__all__), sim.PreFlightErrorCode.ERR_LAYER_DIVISIBILITY.value)"
  </verify>
  <done>
    Top-level `import simplified_warehouse_sim` cleanly exposes all Phase 1 schemas, preprocessing builders, and pre-flight validation types/functions without circular imports.
  </done>
</task>

<task type="auto">
  <name>Write comprehensive pre-flight validation tests and run full Phase 1 test suite</name>
  <files>
    simplified_warehouse_sim/tests/test_preflight_validation.py
  </files>
  <action>
    Write targeted `pytest` coverage in `simplified_warehouse_sim/tests/test_preflight_validation.py` proving all 5 Section 4 checks, boundary conditions, single-pass multi-error collection, and `LPP_i == 1` zero-fixing metadata, then execute the entire Phase 1 test suite.

    Steps:
    1. Test happy-path Section 5.1 (`SKU_A`, `SKU_B`) via `enrich_and_validate_inbound`: `is_valid is True`, `errors == []`, `partial_pallet_zero_fixing == {}`.
    2. Test Check 1 (`ERR_LAYER_DIVISIBILITY`) & `LPP_i == 1` metadata:
       - `cpp=40, cpl=7` triggers `ERR_LAYER_DIVISIBILITY` for that `item_id`.
       - `cpp=4, cpl=8` triggers `ERR_LAYER_DIVISIBILITY`.
       - Item with `cpp=10, cpl=10` (`LPP_i == 1`) is valid (`is_valid is True`) and populates `partial_pallet_zero_fixing[sku]` with `fix_partial_pallets_to_zero is True` and `["partial_pallets_p_part", "partial_pallet_layers_n_part"]` in `fixed_fields`.
    3. Test Check 2 (`ERR_CAPACITY_CONSISTENCY`):
       - `safety_limit_s_lim = 0`, `safety_limit_s_lim == total_capacity_s`, `safety_limit_s_lim > total_capacity_s`, and `sum(initial_inventory_i0) > total_capacity_s` each emit `ERR_CAPACITY_CONSISTENCY`.
       - Boundary `sum(initial_inventory_i0) == total_capacity_s` passes.
    4. Test Check 3 (`ERR_WEIGHT_NORMALIZATION`):
       - Negative weight `[-0.1, 0.5, 0.3, 0.3]` (even summing to `1.0`) emits `ERR_WEIGHT_NORMALIZATION`.
       - Sum `[0.25, 0.25, 0.25, 0.26]` and `[0.25, 0.25, 0.25, 0.25 + 1e-5]` emit `ERR_WEIGHT_NORMALIZATION`.
       - Boundary `[0.0, 1.0, 0.0, 0.0]` and `[0.25, 0.25, 0.25, 0.25 + 5e-7]` pass.
    5. Test Check 4 (`ERR_CONVEX_PENALTY`):
       - `alpha_1 = 0.0`, `alpha_1 = -1.0`, `alpha_1 == alpha_2`, and `alpha_1 > alpha_2` each emit `ERR_CONVEX_PENALTY`.
    6. Test Check 5 (`ERR_STRICT_DEADLINE_INFEASIBLE`):
       - When `strict_deadline_mode=False`, demand exceeding `I_{i,0} + t * K_i * CPP_i` passes.
       - When `strict_deadline_mode=True`, early-bucket demand spike at `t=1` (even when `t=4` total capacity would cover total demand) emits `ERR_STRICT_DEADLINE_INFEASIBLE` with `item_id` and `bucket="1"`.
       - `K_i = 0` with `CO_{i,t} > I_{i,0}` emits `ERR_STRICT_DEADLINE_INFEASIBLE` under `strict_deadline_mode=True`.
       - Exact equality `I_{i,0} + t * K_i * CPP_i == CO_{i,t}` passes.
    7. Test single-pass multi-error collection & ADR-V4-04 guard:
       - Build a single payload violating ALL 5 Section 4 checks simultaneously while including an extra SKU with `LPP_i == 1`, call `validate_inbound_preflight`, and assert all 5 `PreFlightErrorCode` values are present in `result.error_codes`, `result.is_valid is False`, and `result.lpp_one_fixed_items` still includes the `LPP_i == 1` SKU.
       - Passing an un-enriched raw Section 5.1 dict directly to `validate_inbound_preflight` raises `ValidationError`.

    AVOID: Testing checks only in isolation without a combined 5-violation single-pass test.
    USE: Independent verification of `tests/test_preflight_validation.py` followed by the full `./simplified_warehouse_sim/tests` run.
  </action>
  <verify>
    ./simplified_warehouse_sim/.venv/bin/pytest simplified_warehouse_sim/tests/test_preflight_validation.py -v
    ./simplified_warehouse_sim/.venv/bin/pytest simplified_warehouse_sim/tests -v
  </verify>
  <done>
    All tests in `test_preflight_validation.py` and the full `simplified_warehouse_sim/tests` suite pass with 0 failures under `./simplified_warehouse_sim/.venv/bin/pytest`.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] All 5 Section 4 checks emit exact canonical codes (`ERR_LAYER_DIVISIBILITY`, `ERR_CAPACITY_CONSISTENCY`, `ERR_WEIGHT_NORMALIZATION`, `ERR_CONVEX_PENALTY`, `ERR_STRICT_DEADLINE_INFEASIBLE`) in a single pass
- [ ] `LPP_i == 1` items record `P_{i,t}^{part} = 0, N_{i,t}^{part} = 0` zero-fixing metadata
- [ ] Public Phase 1 package API imports cleanly from `simplified_warehouse_sim`
- [ ] Full Phase 1 test suite passes under `./simplified_warehouse_sim/.venv/bin/pytest`

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in `test_schemas.py` or `test_preprocessing.py`
- [ ] `./warehouse_sim` untouched
