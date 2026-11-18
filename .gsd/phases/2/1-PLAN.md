---
phase: 2
plan: 1
wave: 1
depends_on: []
files_modified:
  - simplified_warehouse_sim/src/simplified_warehouse_sim/schedule_verifier.py
  - simplified_warehouse_sim/tests/test_schedule_verifier.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "verify_outbound_schedule checks all Section 3 physical and mathematical constraints (run_id/item/horizon alignment, pre-flight validity, station bounds/spread/layer-time capacity, High Bay retrieval limits, pallet-layer coupling including LPP_i == 1 zero-fixing, case replenishment, inter-bucket work-splitting & horizon-end closure, net stock balance & complementarity, strict deadline enforcement, and piecewise reserve utilization + convex fill order) in a single pass without short-circuiting"
    - "evaluate_objective_j computes exact J = w1 * sum_t(alpha1*theta1_t + alpha2*theta2_t) + w2 * sum_{i,t}(Delta_{i,t}) + w3 * sum_t(Z_t) + w4 * sum_{i,t}(P_{i,t}^{part}) and returns all 4 unweighted and weighted component breakdowns"
    - "By default (enforce_objective_match=False), objective difference vs run_metadata.objective_value_j is reported as informational metadata (computed_objective_j, reported_objective_j, objective_diff) without failing physical verification; when enforce_objective_match=True and objective_diff > objective_tolerance, ERR_OBJECTIVE_MISMATCH is emitted"
    - "Literal Section 5.1/5.2 diagnostics flag the exact theta1 vs sum_i I_{i,t} mismatch at buckets 1..3, while a physically consistent Section 5.1/5.2 fixture (theta1={1:22, 2:16, 3:16, 4:16}) passes physical verification with computed_objective_j=2.75"
  artifacts:
    - "simplified_warehouse_sim/src/simplified_warehouse_sim/schedule_verifier.py exists"
    - "simplified_warehouse_sim/tests/test_schedule_verifier.py exists and passes"
  key_links:
    - "schedule_verifier.py consumes InboundPayload, OutboundPayload from schemas.py and validate_inbound_preflight, PreFlightValidationResult from validation.py"
    - "test_schedule_verifier.py proves single-pass violation collection, exact tolerances (1e-6), LPP_i == 1 enforcement, work-splitting bounds, and ADR-V4-07 objective comparison policy"
---

# Plan 2.1: Outbound Schedule Constraint Verifier & Objective J Evaluator

## Objective
Implement the single-pass Section 3 outbound schedule constraint verifier and Objective Function $J$ evaluator in `schedule_verifier.py` (`REQ-V4-04`), enforcing all station, High Bay, pallet-layer, work-splitting, inventory/backlog complementarity, strict deadline, and piecewise reserve capacity constraints alongside ADR-V4-07 objective comparison semantics.

Purpose: Guarantee any schedule returned by an external solver or fixture is strictly verified against `warehouse_solver_interface_requirements.md` and `ADR-V4-07`/`ADR-V4-08` before discrete-bucket simulation state transitions occur.
Output: `simplified_warehouse_sim/src/simplified_warehouse_sim/schedule_verifier.py` and `simplified_warehouse_sim/tests/test_schedule_verifier.py`.

## Context
Load these files for context:
- .gsd/SPEC.md
- .gsd/DECISIONS.md
- warehouse_solver_interface_requirements.md
- simplified_warehouse_sim/src/simplified_warehouse_sim/schemas.py
- simplified_warehouse_sim/src/simplified_warehouse_sim/validation.py

## Tasks

<task type="auto">
  <name>Define outbound verification schemas, error codes, and Objective J evaluator</name>
  <files>
    simplified_warehouse_sim/src/simplified_warehouse_sim/schedule_verifier.py
  </files>
  <action>
    Create `simplified_warehouse_sim/src/simplified_warehouse_sim/schedule_verifier.py` with structured Pydantic v2 verification diagnostics and `evaluate_objective_j` per ADR-V4-07.

    Steps:
    1. Define constants `CONSTRAINT_FLOAT_TOL: float = 1e-6` and `DEFAULT_OBJECTIVE_TOL: float = 1e-4`, and base `_VerifierModel(BaseModel)` with `model_config = ConfigDict(extra="forbid")`.
    2. Define `OutboundErrorCode(str, Enum)` covering every verification failure mode cleanly:
       - `ERR_PREFLIGHT_INVALID = "ERR_PREFLIGHT_INVALID"`
       - `ERR_RUN_ID_MISMATCH = "ERR_RUN_ID_MISMATCH"`
       - `ERR_ITEM_SET_MISMATCH = "ERR_ITEM_SET_MISMATCH"`
       - `ERR_HORIZON_MISMATCH = "ERR_HORIZON_MISMATCH"`
       - `ERR_STATION_BOUNDS = "ERR_STATION_BOUNDS"`
       - `ERR_STATION_SPREAD = "ERR_STATION_SPREAD"`
       - `ERR_STATION_CAPACITY = "ERR_STATION_CAPACITY"`
       - `ERR_HIGH_BAY_RETRIEVAL_LIMIT = "ERR_HIGH_BAY_RETRIEVAL_LIMIT"`
       - `ERR_PALLET_LAYER_COUPLING = "ERR_PALLET_LAYER_COUPLING"`
       - `ERR_REPLENISHMENT_CONSISTENCY = "ERR_REPLENISHMENT_CONSISTENCY"`
       - `ERR_WORK_SPLITTING = "ERR_WORK_SPLITTING"`
       - `ERR_INVENTORY_BALANCE = "ERR_INVENTORY_BALANCE"`
       - `ERR_STRICT_DEADLINE_VIOLATED = "ERR_STRICT_DEADLINE_VIOLATED"`
       - `ERR_RESERVE_UTILIZATION = "ERR_RESERVE_UTILIZATION"`
       - `ERR_OBJECTIVE_MISMATCH = "ERR_OBJECTIVE_MISMATCH"`
    3. Define Pydantic result models:
       - `OutboundVerificationViolation(_VerifierModel)`: `code: OutboundErrorCode`, `message: str`, `item_id: str | None = None`, `bucket: str | None = None`, `details: dict[str, Any] = Field(default_factory=dict)`.
       - `ObjectiveBreakdown(_VerifierModel)`:
         - Unweighted totals: `total_theta1: float`, `total_theta2: float`, `raw_storage_penalty: float` ($\sum_t (\alpha_1 \theta_t^{(1)} + \alpha_2 \theta_t^{(2)})$), `raw_backlog: float` ($\sum_{i,t} \Delta_{i,t}$), `raw_active_stations: int` ($\sum_t Z_t$), `raw_partial_pallets: int` ($\sum_{i,t} P_{i,t}^{part}$).
         - Weighted terms: `weighted_storage_cost: float`, `weighted_backlog_cost: float`, `weighted_station_cost: float`, `weighted_partial_pallet_cost: float`.
         - Comparison fields: `computed_objective_j: float`, `reported_objective_j: float`, `objective_diff: float` (`abs(computed_objective_j - reported_objective_j)`), `signed_objective_diff: float` (`computed_objective_j - reported_objective_j`), `objective_tolerance: float`, `objective_matches: bool` (`objective_diff <= objective_tolerance`).
       - `OutboundVerificationResult(_VerifierModel)`: `is_valid: bool`, `errors: list[OutboundVerificationViolation] = Field(default_factory=list)`, `preflight_result: PreFlightValidationResult`, `objective: ObjectiveBreakdown`, `enforce_objective_match: bool = False`, plus `@property def error_codes(self) -> list[OutboundErrorCode]` returning ordered unique codes.
    4. Implement `evaluate_objective_j(inbound: InboundPayload | Mapping[str, Any], outbound: OutboundPayload | Mapping[str, Any], *, bucket_limit: int | None = None, objective_tolerance: float = DEFAULT_OBJECTIVE_TOL) -> ObjectiveBreakdown`:
       - Validate raw mappings via `InboundPayload.model_validate` / `OutboundPayload.model_validate` (preserving ADR-V4-04).
       - Validate `objective_tolerance >= 0.0` and finite; if `bucket_limit` is provided, validate `1 <= bucket_limit <= outbound.t_max` (non-bool int), defaulting to `outbound.t_max`.
       - Compute exact ADR-V4-07 terms over buckets `1..eval_t_max` across `outbound.item_schedules`:
         - `total_theta1 = sum(theta1[str(t)])`
         - `total_theta2 = sum(theta2[str(t)])`
         - `raw_storage_penalty = sum(alpha_1 * theta1[str(t)] + alpha_2 * theta2[str(t)])`
         - `raw_backlog = sum(sched.backlog_delta[str(t)] for sched in outbound.item_schedules.values() for t in 1..eval_t_max)`
         - `raw_active_stations = sum(active_stations_z[str(t)])`
         - `raw_partial_pallets = sum(sched.partial_pallets_p_part[str(t)] for sched in outbound.item_schedules.values() for t in 1..eval_t_max)`
         - Weighted costs = `w1 * raw_storage_penalty`, `w2 * raw_backlog`, `w3 * raw_active_stations`, `w4 * raw_partial_pallets`.
         - `computed_objective_j = sum` of the 4 weighted costs; compare against `outbound.run_metadata.objective_value_j`.

    AVOID: Duplicating objective math elsewhere or hardcoding `t_max` instead of supporting `bucket_limit` (needed by Phase 2 Plan 2's rolling-horizon realized objective calculation).
    AVOID: Rejecting non-matching `objective_value_j` inside `evaluate_objective_j`; comparison policy belongs in `verify_outbound_schedule`.
    USE: Exact ADR-V4-07 formula using `inbound.policy.objective_weights` (`[w1, w2, w3, w4]`) and `alpha_1_normal_penalty` / `alpha_2_safety_penalty`.
  </action>
  <verify>
    ./simplified_warehouse_sim/.venv/bin/python -c "from simplified_warehouse_sim.schedule_verifier import OutboundErrorCode, ObjectiveBreakdown, evaluate_objective_j; print(len(OutboundErrorCode), ObjectiveBreakdown.__name__)"
  </verify>
  <done>
    `schedule_verifier.py` defines all 15 `OutboundErrorCode` values, `ObjectiveBreakdown`, `OutboundVerificationResult`, and `evaluate_objective_j`.
  </done>
</task>

<task type="auto">
  <name>Implement single-pass Section 3 outbound schedule constraint verifier</name>
  <files>
    simplified_warehouse_sim/src/simplified_warehouse_sim/schedule_verifier.py
  </files>
  <action>
    Implement `verify_outbound_schedule` and modular single-pass constraint check helpers inside `simplified_warehouse_sim/src/simplified_warehouse_sim/schedule_verifier.py`.

    Steps:
    1. Implement `verify_outbound_schedule(inbound: InboundPayload | Mapping[str, Any], outbound: OutboundPayload | Mapping[str, Any], *, preflight_result: PreFlightValidationResult | None = None, enforce_objective_match: bool = False, objective_tolerance: float = DEFAULT_OBJECTIVE_TOL, float_tol: float = CONSTRAINT_FLOAT_TOL) -> OutboundVerificationResult`:
       - Validate `inbound`/`outbound` via `InboundPayload.model_validate` / `OutboundPayload.model_validate` if not already model instances.
       - Run `validate_inbound_preflight(inbound)` if `preflight_result is None`; if `not preflight_result.is_valid`, emit `ERR_PREFLIGHT_INVALID` with `preflight_result.error_codes` details, while continuing all remaining checks in a single pass.
    2. Check metadata and alignment:
       - **Run ID (`ERR_RUN_ID_MISMATCH`)**: `outbound.run_metadata.run_id == inbound.run_metadata.run_id`.
       - **Item Set (`ERR_ITEM_SET_MISMATCH`)**: `set(outbound.item_schedules.keys()) == set(inbound.items.keys())`; report missing and unexpected SKUs with details, and compute `common_items` in inbound order for per-SKU checks.
       - **Horizon (`ERR_HORIZON_MISMATCH`)**: `outbound.t_max == inbound.horizon.t_max`; use `common_t_max = min(inbound.horizon.t_max, outbound.t_max)` for bucket-level checks so mismatched horizons never raise `KeyError`.
    3. Check Station Control (Section 3.1):
       - For every bucket `t` in `1..outbound.t_max`: verify `0 <= Z_t <= A` (`inbound.warehouse_config.max_stations_a`); emit `ERR_STATION_BOUNDS` if outside `[0, A]`.
       - Verify `station_schedule.min_active_stations == min(Z_t)` and `station_schedule.max_active_stations == max(Z_t)` (`ERR_STATION_BOUNDS`).
       - Verify `station_schedule.max_active_stations - station_schedule.min_active_stations <= Z_delta` (`ERR_STATION_SPREAD`).
    4. Check Station Layer-Time Capacity (ADR-V4-08):
       - For every bucket `t` in `1..common_t_max`:
         compute `used_time = sum(inbound.items[i].layer_proc_time_l * outbound.item_schedules[i].effective_workload_w[str(t)] for i in common_items)` and `cap_time = inbound.horizon.t_bucket_duration * station_schedule.active_stations_z[str(t)]`.
         If `used_time > cap_time + float_tol`, emit `ERR_STATION_CAPACITY` for `bucket=str(t)`.
    5. Check per-item constraints for each `item_id` in `common_items` across `t = 1..common_t_max` (explicitly checking derived fields too in case `model_construct` bypassed schema validators):
       - Maintain `running_cr = 0`, `running_cw = 0.0`, `running_cn = 0`.
       - **High Bay Retrieval (`ERR_HIGH_BAY_RETRIEVAL_LIMIT`)**: verify `P_full >= 0`, `P_part >= 0`, `total_pallets == P_full + P_part`, and `total_pallets <= K_i`.
       - **Pallet-Layer Coupling (`ERR_PALLET_LAYER_COUPLING`)**: when `CPP_i % CPL_i == 0` and `LPP_i == CPP_i // CPL_i >= 1`:
         - If `LPP_i == 1` (or `item_id in preflight_result.partial_pallet_zero_fixing`): verify BOTH `P_part == 0` AND `N_part == 0`.
         - Verify `0 <= N_part <= (LPP_i - 1) * P_part`.
         - Verify `N_{i,t} == LPP_i * P_full + N_part`.
       - **Replenishment (`ERR_REPLENISHMENT_CONSISTENCY`)**: update `running_cr += R_{i,t}`; verify `R_{i,t} == CPL_i * N_{i,t}` and `CR_{i,t} == running_cr`.
       - **Work-Splitting (`ERR_WORK_SPLITTING`)**: update `running_cn += N_{i,t}` and `running_cw += W_{i,t}`; verify `W_{i,t} >= -float_tol`, `abs(CW_{i,t} - running_cw) <= float_tol`, lower bound `CW_{i,t} >= running_cn - float_tol`, and upper bound `CW_{i,t} < running_cn + 1.0 - float_tol`.
       - **Horizon-End Closure (`ERR_WORK_SPLITTING`)**: when `outbound.t_max == inbound.horizon.t_max` and `t == common_t_max`, verify `abs(CW_{i,T_max} - running_cn) <= float_tol`.
       - **Inventory Balance & Complementarity (`ERR_INVENTORY_BALANCE`)**:
         compute `expected_ns = inbound.items[item_id].pre_replenishment_net_stock_ns_pre[str(t)] + CR_{i,t}`.
         Verify `I_{i,t} >= -float_tol`, `Delta_{i,t} >= -float_tol`, `abs(NS_{i,t} - (I_{i,t} - Delta_{i,t})) <= float_tol`, `abs(NS_{i,t} - expected_ns) <= float_tol`, `abs(I_{i,t} - max(0.0, expected_ns)) <= float_tol`, and `abs(Delta_{i,t} - max(0.0, -expected_ns)) <= float_tol`.
       - **Strict Deadline (`ERR_STRICT_DEADLINE_VIOLATED`)**: if `inbound.policy.strict_deadline_mode` is `True`, verify `Delta_{i,t} <= float_tol`.
    6. Check Aggregate Reserve Utilization (Section 3.4) for every `t` in `1..common_t_max`:
       - Compute `total_inv_t = sum(outbound.item_schedules[i].on_hand_inventory_i[str(t)] for i in outbound.item_schedules)`.
       - `theta1 = normal_utilization_theta1[str(t)]`, `theta2 = excess_utilization_theta2[str(t)]`, `s = warehouse_config.total_capacity_s`, `s_lim = warehouse_config.safety_limit_s_lim`, `excess_cap = max(0, s - s_lim)`.
       - Verify `abs(total_inv_t - (theta1 + theta2)) <= float_tol`, `total_inv_t <= s + float_tol`, `-float_tol <= theta1 <= s_lim + float_tol`, `-float_tol <= theta2 <= excess_cap + float_tol`, and convex fill order (`if theta2 > float_tol: abs(theta1 - s_lim) <= float_tol`). Emit `ERR_RESERVE_UTILIZATION` on any breach.
    7. Evaluate `objective = evaluate_objective_j(inbound, outbound, objective_tolerance=objective_tolerance)`. If `enforce_objective_match` and `not objective.objective_matches`, emit `ERR_OBJECTIVE_MISMATCH`.
    8. Return `OutboundVerificationResult(is_valid=(len(errors) == 0), errors=errors, preflight_result=preflight_result, objective=objective, enforce_objective_match=enforce_objective_match)`.

    AVOID: Short-circuiting on the first failed constraint; every check must execute in one pass and append violations to `errors`.
    AVOID: Checking only `0 <= N_{i,t}^{part} <= (LPP_i - 1) * P_{i,t}^{part}` without explicitly checking `P_{i,t}^{part} == 0` when `LPP_i == 1`, because `0 <= 0 <= 0 * 1` would otherwise slip through when `N_{i,t}^{part} == 0`.
    USE: Explicit complementarity checks `I_{i,t} == max(0, NS_{i,t})` and `Delta_{i,t} == max(0, -NS_{i,t})` within `float_tol` so phantom simultaneous stock and backlog are always rejected.
  </action>
  <verify>
    ./simplified_warehouse_sim/.venv/bin/python -c "from simplified_warehouse_sim.schedule_verifier import verify_outbound_schedule; print(verify_outbound_schedule.__name__)"
  </verify>
  <done>
    `verify_outbound_schedule` enforces all Section 3 constraints, `LPP_i == 1` zero-fixing, work-splitting bounds/closure, complementarity, reserve utilization convex fill order, and ADR-V4-07 objective matching in a single pass.
  </done>
</task>

<task type="auto">
  <name>Write comprehensive unit tests for outbound schedule verification and Objective J</name>
  <files>
    simplified_warehouse_sim/tests/test_schedule_verifier.py
  </files>
  <action>
    Write comprehensive `pytest` coverage in `simplified_warehouse_sim/tests/test_schedule_verifier.py` proving every constraint, tolerance boundary, objective formula, and error code.

    Steps:
    1. Build clean fixture helpers using `enrich_inbound_payload` and `enrich_outbound_payload`:
       - Literal raw Section 5.1/5.2 fixture (where `theta1 = {1: 24, 2: 18, 3: 18, 4: 16}` and `objective_value_j = 1.54`).
       - Physically consistent Section 5.1/5.2 fixture (with `theta1 = {1: 22.0, 2: 16.0, 3: 16.0, 4: 16.0}` matching `sum_i I_{i,t}`).
    2. Test Section 5.1/5.2 & ADR-V4-07 Objective $J$:
       - Verify literal Section 5.2 fixture flags ONLY `ERR_RESERVE_UTILIZATION` at buckets `"1"`, `"2"`, `"3"` (since `16+6=22 != 24`, `16+0=16 != 18`, `16+0=16 != 18`) and computes exact `computed_objective_j == pytest.approx(2.78)`.
       - Verify physically consistent Section 5.1/5.2 fixture passes `verify_outbound_schedule(..., enforce_objective_match=False)` with `is_valid is True`, `objective.computed_objective_j == pytest.approx(2.75)`, `objective.reported_objective_j == 1.54`, `objective.objective_diff == pytest.approx(1.21)`, `objective.objective_matches is False`.
       - Verify `enforce_objective_match=True` rejects the `2.75 vs 1.54` fixture with `ERR_OBJECTIVE_MISMATCH`, and passes when `objective_value_j = 2.75` (and rejects boundary `2.75 + 2e-4` when `objective_tolerance=1e-4`).
       - Verify `evaluate_objective_j` component breakdown (`raw_storage_penalty`, `raw_backlog`, `raw_active_stations`, `raw_partial_pallets`, weighted terms, and `bucket_limit` prefix evaluation).
    3. Test alignment, pre-flight, and station constraints:
       - Invalid inbound pre-flight (`ERR_PREFLIGHT_INVALID`), mismatched `run_id` (`ERR_RUN_ID_MISMATCH`), missing/extra SKU (`ERR_ITEM_SET_MISMATCH`), mismatched `t_max` (`ERR_HORIZON_MISMATCH`).
       - `Z_t > A`, `min_active_stations != min(Z_t)`, `max_active_stations != max(Z_t)` (`ERR_STATION_BOUNDS`), `Z_max - Z_min > Z_delta` (`ERR_STATION_SPREAD`).
       - Station capacity exceeded (`sum(L_i * W_{i,t}) > T_bucket * Z_t + 1e-6`, `ERR_STATION_CAPACITY`), plus exact boundary `== T_bucket * Z_t` passing.
    4. Test High Bay, pallet-layer, work-splitting, inventory, strict deadline, and reserve constraints:
       - `P_full + P_part > K_i` (`ERR_HIGH_BAY_RETRIEVAL_LIMIT`).
       - `N != LPP*P_full + N_part`, `N_part > (LPP-1)*P_part`, and `LPP_i == 1` with `P_part == 1, N_part == 0` (`ERR_PALLET_LAYER_COUPLING`).
       - `R != CPL * N` (`ERR_REPLENISHMENT_CONSISTENCY`).
       - Inter-bucket work-splitting happy path (`W = [0.6, 0.4]` across 2 buckets with `N = [0, 1]` passing!), and failures for `CW < CN - 1e-6`, `CW >= CN + 1.0 - 1e-6` (`W_1 = 1.0, N_1 = 0`), and nonzero horizon-end WIP (`CW_{T_max} != CN_{T_max}`) (`ERR_WORK_SPLITTING`).
       - Net stock mismatch (`NS != NS_pre + CR`), phantom simultaneous stock & backlog (`I = 10, Delta = 10` violating complementarity) (`ERR_INVENTORY_BALANCE`), and `strict_deadline_mode=True` with `Delta > 1e-6` (`ERR_STRICT_DEADLINE_VIOLATED`).
       - Reserve utilization exceeding `S`, `theta1 > S_lim`, `theta2 > S - S_lim`, and convex fill violation (`theta2 > 1e-6` while `theta1 < S_lim`) (`ERR_RESERVE_UTILIZATION`).
    5. Test single-pass multi-error collection: construct one inbound/outbound pair triggering multiple distinct `OutboundErrorCode`s simultaneously and verify all expected codes appear without short-circuiting.

    AVOID: Modifying any file outside `simplified_warehouse_sim/` or importing from `warehouse_sim`.
    USE: `pytest.approx` for floating-point objective assertions and exact `OutboundErrorCode` assertions for every failure case.
  </action>
  <verify>
    ./simplified_warehouse_sim/.venv/bin/pytest simplified_warehouse_sim/tests/test_schedule_verifier.py -v
  </verify>
  <done>
    All tests in `simplified_warehouse_sim/tests/test_schedule_verifier.py` pass with 0 failures under `./simplified_warehouse_sim/.venv/bin/pytest`.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `verify_outbound_schedule` enforces all Section 3 constraints and `LPP_i == 1` zero-fixing in a single pass
- [ ] `evaluate_objective_j` computes exact Objective Function $J$ and 4 component breakdowns per ADR-V4-07
- [ ] Informational vs `enforce_objective_match=True` objective policies work as specified
- [ ] `simplified_warehouse_sim/tests/test_schedule_verifier.py` passes completely via `./simplified_warehouse_sim/.venv/bin/pytest`

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] `./warehouse_sim` untouched
