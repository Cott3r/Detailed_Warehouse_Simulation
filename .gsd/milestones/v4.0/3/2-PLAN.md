---
phase: 3
plan: 2
wave: 2
depends_on:
  - "1"
files_modified:
  - simplified_warehouse_sim/src/simplified_warehouse_sim/baseline_solver.py
  - simplified_warehouse_sim/tests/test_baseline_solver.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "DeterministicBaselineSolverAdapter implements SolverAdapter and deterministically generates valid Section 3/4 OutboundPayload schedules for any feasible pre-flight-valid InboundPayload"
    - "Generated schedules strictly satisfy 0 <= Z_t <= A, Z_max - Z_min <= Z_delta, sum_i L_i W_{i,t} <= T_bucket Z_t, P_full + P_part <= K_i, LPP_i == 1 partial-pallet zeroing (P_part = N_part = 0), CW_{i,t} work-splitting bounds and horizon-end closure CW_{i,T_max} == CN_{i,T_max}, inventory complementarity, reserve capacity sum_i I_{i,t} <= S, convex theta1/theta2 fill order, and exact reported Objective J"
    - "Invalid inbound inputs raise PreFlightValidationError before scheduling, and problems where strict_deadline_mode=True cannot be met under joint station/reserve limits raise SolverExecutionError with solver_status='INFEASIBLE' rather than emitting invalid schedules"
  artifacts:
    - "simplified_warehouse_sim/src/simplified_warehouse_sim/baseline_solver.py exists"
    - "simplified_warehouse_sim/tests/test_baseline_solver.py exists and passes"
  key_links:
    - "baseline_solver.py imports SolverAdapter, SolverExecutionError, PreFlightValidationError from solver_adapters.py, validate_inbound_preflight from validation.py, enrich_inbound_payload / enrich_outbound_payload from preprocessing.py, and evaluate_objective_j from schedule_verifier.py"
    - "test_baseline_solver.py verifies generated schedules with verify_outbound_schedule(..., enforce_objective_match=True)"
---

# Plan 3.2: Deterministic Feasibility-Respecting Baseline Solver Adapter

## Objective
Implement `DeterministicBaselineSolverAdapter` in `baseline_solver.py` (`ADR-V4-12` / `REQ-V4-06`) as a deterministic, feasibility-respecting greedy replenishment + lookahead heuristic that produces Section 3/4-compliant `OutboundPayload` schedules for standalone rolling-horizon orchestration and verification without an external solver subprocess.

Purpose: Enable deterministic, repeatable multi-step rolling-horizon verification and baseline benchmarking across edge cases (`LPP_i == 1`, tight `S`, tight `K_i`, `Z_delta`, work-splitting, and `strict_deadline_mode`).
Output: `simplified_warehouse_sim/src/simplified_warehouse_sim/baseline_solver.py` and `simplified_warehouse_sim/tests/test_baseline_solver.py`.

## Context
Load these files for context:
- .gsd/SPEC.md
- .gsd/DECISIONS.md
- warehouse_solver_interface_requirements.md
- simplified_warehouse_sim/src/simplified_warehouse_sim/schemas.py
- simplified_warehouse_sim/src/simplified_warehouse_sim/preprocessing.py
- simplified_warehouse_sim/src/simplified_warehouse_sim/validation.py
- simplified_warehouse_sim/src/simplified_warehouse_sim/schedule_verifier.py
- simplified_warehouse_sim/src/simplified_warehouse_sim/solver_adapters.py

## Tasks

<task type="auto">
  <name>Implement DeterministicBaselineSolverAdapter greedy + lookahead replenishment heuristic</name>
  <files>
    simplified_warehouse_sim/src/simplified_warehouse_sim/baseline_solver.py
  </files>
  <action>
    Create `simplified_warehouse_sim/src/simplified_warehouse_sim/baseline_solver.py` implementing `DeterministicBaselineSolverAdapter` conforming to `SolverAdapter`.

    Steps:
    1. Define `DeterministicBaselineSolverAdapter`:
       - `__init__(self, *, status: str = "FEASIBLE") -> None` (validating `status` is a non-empty string).
       - `solve(self, inbound: InboundPayload) -> OutboundPayload`:
         1. Record `start_time = time.perf_counter()`.
         2. Coerce/enrich `inbound_model = inbound if isinstance(inbound, InboundPayload) else enrich_inbound_payload(inbound)` and run `pf_result = validate_inbound_preflight(inbound_model)`; if `not pf_result.is_valid`, raise `PreFlightValidationError(pf_result, run_id=inbound_model.run_metadata.run_id)`.
         3. For each SKU `i`, compute cumulative layer targets across `t = 1..T_max`:
            - `cum_needed_layers[i][t] = math.ceil(max(0, CO_{i,t} - I_{i,0}) / CPL_i)`
            - Backward High-Bay pull target (`must_cum_layers[i][t]`):
              `must_cum_layers[i][T_max] = cum_needed_layers[i][T_max]`, and for `t = T_max - 1 .. 1`:
              `must_cum_layers[i][t] = max(cum_needed_layers[i][t], must_cum_layers[i][t + 1] - K_i * LPP_i)`.
         4. Track per-SKU running totals `cn[i] = 0`, `cw[i] = 0.0`, `cr[i] = 0`, and per-bucket `w_series[i][bucket]`, `n_series[i][bucket]` across `t = 1..T_max`:
            - At bucket `t`, compute `net_before_rep[i] = NS_pre[i][bucket] + cr[i]`, initial `total_inv = sum(max(0, net_before_rep[i]))` (guaranteed `<= S` by induction from Check 2), and `rem_station_time = T_bucket * A`.
            - Define helper `_can_complete_layer(i)` checking:
              (a) High Bay cap: `n_t[i] + 1 <= K_i * LPP_i`
              (b) Reserve headroom: `delta_inv = max(0, net_before_rep[i] + (n_t[i] + 1) * CPL_i) - max(0, net_before_rep[i] + n_t[i] * CPL_i)` satisfies `total_inv + delta_inv <= S`
              (c) Station time: `wip_i = cw[i] + w_t[i] - (cn[i] + n_t[i])`, `needed_work = max(0.0, 1.0 - wip_i)`, `needed_time = needed_work * L_i <= rem_station_time + 1e-12`.
            - **Pass A (Urgent / `must_cum_layers[i][t]` satisfaction)**:
              Repeatedly pick the feasible SKU `i` with `cn[i] + n_t[i] < must_cum_layers[i][t]`, prioritizing current-bucket deficit (`cn[i] + n_t[i] < cum_needed_layers[i][t]`) before High-Bay pre-pull, then highest backlog reduction per minute (`min(CPL_i, max(0, CO_{i,t} - I_{i,0} - cr[i] - n_t[i]*CPL_i)) / L_i`), then remaining layer deficit, tie-breaking deterministically by `sku_id` ascending. Add 1 layer (`n_t[i] += 1`, exact integer `w_t[i]` delta `float(cn[i] + n_t[i]) - (cw[i] + w_t[i])`, update `total_inv`, `rem_station_time`).
            - **Pass B (Station-time lookahead pre-replenishment for `tau in t+1..T_max`)**:
              For each future `tau = t + 1 .. T_max`, compute `needed_future_time = sum(L_i * max(0.0, must_cum_layers[i][tau] - (cw[i] + w_t[i])) for i in items)`.
              While `rem_station_time > 1e-9` and `needed_future_time > (tau - t) * T_bucket * A + 1e-9`:
              First try completing a whole layer (`_can_complete_layer`) for a SKU with `cn[i] + n_t[i] < must_cum_layers[i][tau]` (sorted deterministically by largest remaining deficit / smallest `L_i`, tie-break `sku_id`).
              If no whole layer fits in `rem_station_time`, AND `t < T_max` AND `K_i > 0` AND `rem_station_time / L_i` can advance partial WIP (`wip_i = cw[i] + w_t[i] - (cn[i] + n_t[i])`, `add_w = min(rem_station_time / L_i, max(0.0, 1.0 - wip_i - 1e-5))` when `add_w > 1e-9` and remaining horizon time `(T_max - t) * T_bucket * A >= (1.0 - (wip_i + add_w)) * L_i`), apply fractional `add_w` to start work-splitting so items with `L_i > T_bucket * A` or tight bucket splits still succeed! (Keeping `1e-5 > float_tol` strictly below `1.0` ensures `CW_{i,t} < CN_{i,t} + 1.0 - float_tol` holds unambiguously.)
            - Commit bucket `t` updates to `cn[i]`, `cw[i]` (snapping exact integer sums when `abs(cw - cn) <= 1e-12`), and `cr[i] += CPL_i * n_t[i]`.
         5. **Horizon-end WIP closure guarantee**:
            For any item `i` where `excess = cw[i] - float(cn[i]) > 1e-9` (e.g., if `strict_deadline_mode=False` and `S`/`K_i` later blocked finishing fractional WIP): scan backwards `t = T_max .. 1` and trim `w_series[i][str(t)]` by `min(excess, w_series[i][str(t)], min_{s=t..T_max} (cw_hist[s] - cn_hist[s]))`, keeping `CN_{i,s} <= CW_{i,s} < CN_{i,s} + 1` at every bucket `s` and restoring `CW_{i,T_max} == CN_{i,T_max}`!
         6. **Pallet-layer decomposition & LPP_i == 1 zero-fixing**:
            For every item `i` and bucket `t`:
            - If `LPP_i == 1`: `P_full = N_{i,t}`, `P_part = 0`, `N_part = 0`.
            - Else: `P_full = N_{i,t} // LPP_i`, `N_part = N_{i,t} % LPP_i`, `P_part = 1 if N_part > 0 else 0`.
         7. **Inventory, backlog, reserve utilization, and strict deadline check**:
            Compute `R_{i,t} = CPL_i * N_{i,t}`, `CR_{i,t}`, `NS_{i,t} = NS_pre + CR_{i,t}`, `I_{i,t} = max(0.0, NS_{i,t})`, `Delta_{i,t} = max(0.0, -NS_{i,t})`.
            If `inbound_model.policy.strict_deadline_mode` is `True` and any `Delta_{i,t} > CONSTRAINT_FLOAT_TOL`:
            raise `SolverExecutionError(..., solver_status="INFEASIBLE", details={"item_id": i, "bucket": bucket, "backlog_delta": delta})`!
            Compute `total_inv_t = sum_i I_{i,t}`, `theta1_t = min(total_inv_t, float(S_lim))`, `theta2_t = max(0.0, total_inv_t - float(S_lim))`.
         8. **Station count & spread smoothing**:
            For each `t = 1..T_max`: `used_t = sum_i L_i * W_{i,t}`, `z_req[t] = 0 if used_t <= 1e-12 else math.ceil(max(0.0, used_t - 1e-9) / T_bucket)` (clamped to `[0, A]`).
            Let `z_max = max(z_req.values())`, `z_floor = max(0, z_max - Z_delta)`, and set `Z_t = max(z_req[t], z_floor)` for all `t`. Compute `min_active_stations = min(Z_t)` and `max_active_stations = max(Z_t)`.
         9. **Build `OutboundPayload` & exact Objective `J`**:
            Construct raw outbound dict (with `objective_value_j = 0.0` placeholder), run `outbound = enrich_outbound_payload(raw_outbound)`, compute exact `objective = evaluate_objective_j(inbound_model, outbound)`, and return `outbound.model_copy(update={"run_metadata": outbound.run_metadata.model_copy(update={"objective_value_j": round(objective.computed_objective_j, 12), "solve_time_seconds": round(max(0.0, time.perf_counter() - start_time), 6)})})`.

    AVOID: Letting fractional WIP persist past `T_max` (`CW_{i,T_max} != CN_{i,T_max}`) or letting `Z_max - Z_min > Z_delta` when demand varies sharply across buckets.
    AVOID: Emitting partial pallets when `LPP_i == 1`, or letting `sum_i I_{i,t}` exceed `total_capacity_s`.
    USE: `evaluate_objective_j` and `enrich_outbound_payload` directly instead of duplicating Objective J or derived-field math.
  </action>
  <verify>
    ./simplified_warehouse_sim/.venv/bin/python -c "from simplified_warehouse_sim.baseline_solver import DeterministicBaselineSolverAdapter; print(DeterministicBaselineSolverAdapter.__name__)"
  </verify>
  <done>
    `baseline_solver.py` implements `DeterministicBaselineSolverAdapter` satisfying `SolverAdapter` and all Section 3/4 constraints.
  </done>
</task>

<task type="auto">
  <name>Write comprehensive unit and constraint-verification tests for DeterministicBaselineSolverAdapter</name>
  <files>
    simplified_warehouse_sim/tests/test_baseline_solver.py
  </files>
  <action>
    Create `simplified_warehouse_sim/tests/test_baseline_solver.py` verifying that `DeterministicBaselineSolverAdapter` produces strictly valid Section 3/4 schedules across standard, tight, boundary, and infeasible scenarios.

    Steps:
    1. Test Section 5.1 fixture (`SKU_A`/`SKU_B`):
       - Verify `isinstance(adapter, SolverAdapter)` is `True`.
       - Run `outbound = adapter.solve(inbound)` twice and assert exact deterministic identity on all decision variables (ignoring wall-clock `solve_time_seconds`).
       - Assert `verify_outbound_schedule(inbound, outbound, enforce_objective_match=True).is_valid is True`.
       - Assert zero backlog across all buckets for the Section 5.1 fixture and `Z_max - Z_min <= Z_delta`.
    2. Test `LPP_i == 1` partial-pallet zero-fixing:
       - Construct an `InboundPayload` where `CPP_i == CPL_i` (`LPP_i == 1`) alongside a multi-layer SKU (`LPP_j > 1`); assert `P_part == 0` and `N_part == 0` in all buckets for the `LPP_i == 1` item and `verify_outbound_schedule(..., enforce_objective_match=True).is_valid is True`.
    3. Test High Bay pre-replenishment (`K_i` bottleneck) and tight reserve capacity (`S` & excess `theta2 > 0`):
       - Construct an item with `K_i = 1, CPP_i = 40` and `O = {1: 0, 2: 80}` under `strict_deadline_mode=True`; assert baseline pre-pulls 1 pallet in bucket 1 and 1 pallet in bucket 2 so backlog is 0 and `verify_outbound_schedule(..., enforce_objective_match=True).is_valid is True`.
       - Construct a high-inventory scenario filling past `S_lim` into `S` (`theta2 > 0`); assert `theta1 == S_lim`, `theta2 == total_inv - S_lim > 0`, `total_inv <= S`, and strict verification passes.
    4. Test station spread smoothing (`Z_delta = 0` and `Z_delta = 1`) and inter-bucket work splitting:
       - Construct `Z_delta = 0` with zero demand in bucket 1 and positive demand in bucket 2; assert `Z_1 == Z_2` and spread constraint passes.
       - Construct a scenario with `L_i = 20.0`, `T_bucket = 15.0`, `max_stations_a = 1`, `O = {1: 0, 2: CPL_i}`, `strict_deadline_mode=True`; assert work splitting allocates `W_1 = 0.75, W_2 = 0.25` (or splits cleanly), `CW_{T_max} == CN_{T_max}`, and `verify_outbound_schedule(..., enforce_objective_match=True).is_valid is True`.
    5. Test `strict_deadline_mode=False` under tight `S` / `A` (producing valid schedule with `Delta > 0` without breaching `S`, `K_i`, or `A`), `strict_deadline_mode=True` with impossible station capacity raising `SolverExecutionError(solver_status="INFEASIBLE")`, and invalid pre-flight input raising `PreFlightValidationError`.

    AVOID: Skipping `enforce_objective_match=True` when running `verify_outbound_schedule` on `DeterministicBaselineSolverAdapter` outputs.
    USE: `./simplified_warehouse_sim/.venv/bin/pytest simplified_warehouse_sim/tests/test_baseline_solver.py -v` to prove every scenario passes.
  </action>
  <verify>
    ./simplified_warehouse_sim/.venv/bin/pytest simplified_warehouse_sim/tests/test_baseline_solver.py -v
  </verify>
  <done>
    All tests in `simplified_warehouse_sim/tests/test_baseline_solver.py` pass under `./simplified_warehouse_sim/.venv/bin/pytest`.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `DeterministicBaselineSolverAdapter` generates deterministic, Section 3/4-valid `OutboundPayload` schedules verified with `enforce_objective_match=True`
- [ ] All physical constraints (`0 <= Z_t <= A`, `Z_max - Z_min <= Z_delta`, `sum_i L_i W_{i,t} <= T_bucket Z_t`, `P_full + P_part <= K_i`, `LPP_i == 1` zeroing, `CW` closure, `sum_i I_{i,t} <= S`, `theta1/theta2` convex fill) hold across edge cases
- [ ] Pre-flight invalid inputs raise `PreFlightValidationError` and infeasible strict-deadline inputs raise `SolverExecutionError`
- [ ] `simplified_warehouse_sim/tests/test_baseline_solver.py` passes completely via `./simplified_warehouse_sim/.venv/bin/pytest`

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] `./warehouse_sim` untouched
