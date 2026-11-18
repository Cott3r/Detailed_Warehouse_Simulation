---
phase: 2
plan: 2
wave: 2
depends_on:
  - "1"
files_modified:
  - simplified_warehouse_sim/src/simplified_warehouse_sim/simulator.py
  - simplified_warehouse_sim/src/simplified_warehouse_sim/__init__.py
  - simplified_warehouse_sim/tests/test_preflight_validation.py
  - simplified_warehouse_sim/tests/test_simulator.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "DiscreteWarehouseSimulator validates pre-flight and outbound schedules via verify_outbound_schedule before mutating simulator state; invalid schedules raise ScheduleVerificationError and leave history and state completely untouched"
    - "execute_single_shot and apply_schedule execute buckets 1..T_max (or execution_buckets prefix) and return complete bucket-by-bucket trajectory, cumulative KPIs, and ObjectiveBreakdown"
    - "step_rolling_horizon and advance_state execute the first M <= T_max buckets, track global bucket offsets, inventory, carried backlog, and carried WIP layers, and construct the next t=0 InboundPayload snapshot per ADR-V4-09 (I_{i,0}^{new} = round(I_{i,M}), O_{i,1}^{new} = O_{i,M+1}^{global} + round(Delta_{i,M}), O_{i,tau}^{new} = O_{i,M+tau}^{global}) with Section 2.5 pre-computed fields"
    - "All Phase 1 and Phase 2 public symbols are exported cleanly from simplified_warehouse_sim and the full simplified_warehouse_sim/tests pytest suite passes"
  artifacts:
    - "simplified_warehouse_sim/src/simplified_warehouse_sim/simulator.py exists"
    - "simplified_warehouse_sim/src/simplified_warehouse_sim/__init__.py exports schemas, preprocessing, validation, schedule_verifier, and simulator public symbols"
    - "simplified_warehouse_sim/tests/test_simulator.py exists and passes"
  key_links:
    - "simulator.py imports verify_outbound_schedule and evaluate_objective_j from schedule_verifier.py and enrich_inbound_payload from preprocessing.py"
    - "__init__.py exposes Phase 1 and Phase 2 public API via __all__"
    - "test_preflight_validation.py checks Phase 1 exports via subset membership so Phase 2+ __all__ additions stay compatible"
    - "test_simulator.py exercises single-shot and multi-step rolling-horizon state evolution end-to-end"
---

# Plan 2.2: Discrete Time-Bucket Simulation Engine & Rolling-Horizon State Carry-Over

## Objective
Implement `DiscreteWarehouseSimulator` and its trajectory/KPI/state models in `simulator.py` (`REQ-V4-05`), supporting verified single-shot (`1..T_max`) execution and rolling-horizon (`M <= T_max` buckets/step) state carry-over per ADR-V4-09, wire Phase 2 exports in `__init__.py`, and verify the entire Phase 1 + Phase 2 suite under `./simplified_warehouse_sim/.venv/bin/pytest`.

Purpose: Provide the deterministic discrete-bucket state engine that Phase 3's external CLI optimizer adapter and rolling-horizon orchestrator will drive across single-shot and rolling experiments.
Output: `simulator.py`, updated `__init__.py`, updated `test_preflight_validation.py` export assertion, and `tests/test_simulator.py`.

## Context
Load these files for context:
- .gsd/SPEC.md
- .gsd/DECISIONS.md
- warehouse_solver_interface_requirements.md
- simplified_warehouse_sim/src/simplified_warehouse_sim/schemas.py
- simplified_warehouse_sim/src/simplified_warehouse_sim/preprocessing.py
- simplified_warehouse_sim/src/simplified_warehouse_sim/validation.py
- simplified_warehouse_sim/src/simplified_warehouse_sim/schedule_verifier.py
- simplified_warehouse_sim/src/simplified_warehouse_sim/__init__.py
- simplified_warehouse_sim/tests/test_preflight_validation.py

## Tasks

<task type="auto">
  <name>Implement DiscreteWarehouseSimulator single-shot and rolling-horizon state engine</name>
  <files>
    simplified_warehouse_sim/src/simplified_warehouse_sim/simulator.py
  </files>
  <action>
    Create `simplified_warehouse_sim/src/simplified_warehouse_sim/simulator.py` implementing `DiscreteWarehouseSimulator` and structured Pydantic state/trajectory/KPI models.

    Steps:
    1. Define `ScheduleVerificationError(ValueError)`:
       - Stores `self.verification_result: OutboundVerificationResult` and formats a concise diagnostic message listing `verification_result.error_codes` and the first few violation messages.
    2. Define Pydantic models (`ConfigDict(extra="forbid")`):
       - `ExecutedItemBucketState`: `item_id: str`, `demand_o: int`, `completed_layers_n: int`, `partial_pallet_layers_n_part: int`, `full_pallets_p_full: int`, `partial_pallets_p_part: int`, `total_pallets_retrieved: int`, `replenished_cases_r: int`, `effective_workload_w: float`, `carried_wip_layers: float` (`max(0.0, CW_{i,t} - CN_{i,t})`), `on_hand_inventory_i: float`, `backlog_delta: float`, `net_stock_ns: float`.
       - `ExecutedBucketRecord`: `global_bucket: int`, `local_bucket: int`, `step_index: int`, `run_id: str`, `active_stations_z: int`, `normal_utilization_theta1: float`, `excess_utilization_theta2: float`, `total_on_hand_inventory: float`, `total_backlog: float`, `total_replenished_cases: int`, `total_pallets_retrieved: int`, `total_partial_pallets: int`, `item_states: dict[str, ExecutedItemBucketState]`.
       - `CumulativeSimulationKPIs`: `executed_buckets: int = 0`, `total_demand_o: int = 0`, `total_replenished_cases: int = 0`, `total_completed_layers: int = 0`, `total_pallets_retrieved: int = 0`, `total_full_pallets: int = 0`, `total_partial_pallets: int = 0`, `total_effective_workload: float = 0.0`, `total_station_buckets_z: int = 0`, `min_active_stations_executed: int | None = None`, `max_active_stations_executed: int | None = None`, `peak_reserve_utilization: float = 0.0`, `peak_excess_utilization_theta2: float = 0.0`, `total_normal_utilization_theta1: float = 0.0`, `total_excess_utilization_theta2: float = 0.0`, `total_backlog_case_buckets: float = 0.0`, `final_on_hand_inventory: dict[str, int] = Field(default_factory=dict)`, `final_backlog: dict[str, int] = Field(default_factory=dict)`, `final_carried_wip_layers: dict[str, float] = Field(default_factory=dict)`, `total_executed_objective_j: float = 0.0`.
       - `SimulatorState`: `step_count: int = 0`, `global_bucket_offset: int = 0`, `current_inventory: dict[str, int] = Field(default_factory=dict)`, `carried_backlog: dict[str, int] = Field(default_factory=dict)`, `carried_wip_layers: dict[str, float] = Field(default_factory=dict)`, `kpis: CumulativeSimulationKPIs = Field(default_factory=CumulativeSimulationKPIs)`.
       - `SingleShotResult`: `verification: OutboundVerificationResult`, `objective: ObjectiveBreakdown`, `trajectory: list[ExecutedBucketRecord]`, `kpis: CumulativeSimulationKPIs`, `final_state: SimulatorState`.
       - `RollingStepResult`: `step_index: int`, `execution_buckets: int`, `verification: OutboundVerificationResult`, `planned_objective: ObjectiveBreakdown`, `executed_objective: ObjectiveBreakdown`, `executed_trajectory: list[ExecutedBucketRecord]`, `next_inbound: InboundPayload | None`, `state: SimulatorState`.
    3. Implement ADR-V4-09 `future_demand` resolver helper `_resolve_next_horizon_base_demand(...)`:
       - Given `inbound_model`, `sku_id`, `execution_buckets = M`, `t_max = inbound_model.horizon.t_max`, `global_offset = self._global_bucket_offset`, and `future_demand`:
         - Support `Sequence[int]` of length `M` (newly revealed tail appended after shifted `inbound` buckets `M+1..T_max`) OR length `T_max` (full shifted next-horizon demand `M+1..M+T_max`).
         - Support `Mapping[str, int]` in all 4 unambiguous key layouts (since `global_offset >= 0`, `M >= 1`, `T_max >= 1`):
           1. Exact relative tail keys `{"1".."M"}` (when `M < T_max`): prepend `inbound` buckets `M+1..T_max`, append relative tail.
           2. Exact relative full horizon keys `{"1".."T_max"}`: use `"1".."T_max"` directly.
           3. Exact global tail keys `{str(global_offset + T_max + 1) .. str(global_offset + T_max + M)}`: prepend `inbound` buckets `M+1..T_max`, append global tail.
           4. Superset or exact global next-horizon keys `{str(global_offset + M + 1) .. str(global_offset + M + T_max)}` (covering full experiment demand maps passed on every step): extract `[mapping[str(t)] for t in range(global_offset + M + 1, global_offset + M + T_max + 1)]`.
         - Reject booleans, negative ints, missing SKUs, or mismatched lengths/keys with `ValueError`.
         - If `future_demand is None` and `zero_pad_future_demand=True`, pad `M` zeros after `inbound` buckets `M+1..T_max`.
    4. Implement `DiscreteWarehouseSimulator`:
       - Constructor `__init__(self, *, float_tol: float = CONSTRAINT_FLOAT_TOL)` plus properties `state`, `history`, `step_results`, `kpis` returning deep-copied/safe views, and `reset()`.
       - Shared private atomic execution helper `_execute_prefix(...)`:
         1. Validate `inbound` / `outbound` payloads via `InboundPayload.model_validate` / `OutboundPayload.model_validate` if passed as `Mapping`.
         2. Validate `execution_buckets` (`1 <= M <= inbound.horizon.t_max`, rejecting bools).
         3. If `self._step_count > 0` and `validate_state_continuity`: verify `set(inbound.items) == set(self._current_inventory)` and `item.initial_inventory_i0 == self._current_inventory[sku]` for every SKU (raise `ValueError` on mismatch before mutating state).
         4. Run `verify_outbound_schedule(inbound, outbound, enforce_objective_match=enforce_objective_match, objective_tolerance=objective_tolerance, float_tol=self._float_tol)`; if `not verification.is_valid`, raise `ScheduleVerificationError(verification)` without mutating state.
         5. Compute `executed_objective = evaluate_objective_j(inbound, outbound, bucket_limit=M, objective_tolerance=objective_tolerance)`.
         6. If `build_next_inbound`: construct `next_inbound` BEFORE mutating state using ADR-V4-09:
            - `I_{i,0}^{new} = max(0, int(round(outbound_item.on_hand_inventory_i[str(M)])))`
            - `backlog_m = max(0, int(round(outbound_item.backlog_delta[str(M)])))`
            - `O_{i,1}^{new} = base_future[0] + backlog_m`, `O_{i,tau}^{new} = base_future[tau - 1]` (`tau = 2..T_max`)
            - Enrich automatically via `enrich_inbound_payload(...)` so `layers_per_pallet_lpp`, `cumulative_demand_co`, and `pre_replenishment_net_stock_ns_pre` match Section 2.5.
            - Set `run_id = next_run_id or f"{self._base_run_id}-step-{self._step_count + 2}"` (setting `self._base_run_id = inbound.run_metadata.run_id` on step 1).
         7. Build the `M` `ExecutedBucketRecord` entries for `t = 1..M`, then commit state (`_history`, `_current_inventory`, `_carried_backlog`, `_carried_wip_layers`, `_global_bucket_offset`, `_step_count`, `_kpis`, `_step_results`) atomically.
       - Public methods:
         - `execute_single_shot(inbound, outbound, *, enforce_objective_match=False, objective_tolerance=DEFAULT_OBJECTIVE_TOL) -> SingleShotResult`: requires `_step_count == 0` (raises `RuntimeError` if dirty, prompting `reset()`), executes `M = t_max`.
         - `apply_schedule(inbound, outbound, *, execution_buckets=None, enforce_objective_match=False, objective_tolerance=DEFAULT_OBJECTIVE_TOL, validate_state_continuity=True) -> SingleShotResult`: executes `execution_buckets` (defaulting to `t_max`); when `_step_count > 0`, verifies state continuity against `_current_inventory` (when `validate_state_continuity=True`) and advances state cleanly.
         - `step_rolling_horizon(inbound, outbound, *, execution_buckets, future_demand=None, next_run_id=None, enforce_objective_match=False, objective_tolerance=DEFAULT_OBJECTIVE_TOL, zero_pad_future_demand=False, validate_state_continuity=True) -> RollingStepResult`: requires `future_demand` (or `zero_pad_future_demand=True`) whenever `execution_buckets < t_max`, and returns `next_inbound=None` when `execution_buckets == t_max` and `future_demand is None` and `not zero_pad_future_demand`.
         - `advance_state(...) -> RollingStepResult`: forwards directly to `step_rolling_horizon(...)`.

    AVOID: Mutating simulator state before verification and `future_demand` resolution succeed, because a failed verification or bad `future_demand` must leave the simulator state cleanly rolled back / untouched.
    AVOID: Duplicating objective or Section 2.5 pre-computation logic; call `evaluate_objective_j` and `enrich_inbound_payload` directly.
    USE: `int(round(...))` when computing `I_{i,0}^{new}` and `round(Delta_{i,M})` per ADR-V4-09 so integer invariants `I_{i,0} >= 0` and `O_{i,t} >= 0` hold even in the presence of tiny floating-point rounding residuals.
  </action>
  <verify>
    ./simplified_warehouse_sim/.venv/bin/python -c "from simplified_warehouse_sim.simulator import DiscreteWarehouseSimulator, ScheduleVerificationError; print(DiscreteWarehouseSimulator.__name__, ScheduleVerificationError.__name__)"
  </verify>
  <done>
    `simulator.py` defines `DiscreteWarehouseSimulator`, `ScheduleVerificationError`, trajectory/KPI/state models, single-shot execution, and ADR-V4-09 rolling-horizon state carry-over.
  </done>
</task>

<task type="auto">
  <name>Export Phase 2 public API in __init__.py and keep Phase 1 export test compatible</name>
  <files>
    simplified_warehouse_sim/src/simplified_warehouse_sim/__init__.py
    simplified_warehouse_sim/tests/test_preflight_validation.py
  </files>
  <action>
    Wire all Phase 2 public classes, exceptions, and functions into `simplified_warehouse_sim/__init__.py` and ensure `test_preflight_validation.py` remains compatible across Phase 2+ exports.

    Steps:
    1. In `simplified_warehouse_sim/src/simplified_warehouse_sim/__init__.py`:
       - Import from `.schedule_verifier`: `CONSTRAINT_FLOAT_TOL`, `DEFAULT_OBJECTIVE_TOL`, `OutboundErrorCode`, `OutboundVerificationViolation`, `ObjectiveBreakdown`, `OutboundVerificationResult`, `evaluate_objective_j`, `verify_outbound_schedule`.
       - Import from `.simulator`: `ScheduleVerificationError`, `ExecutedItemBucketState`, `ExecutedBucketRecord`, `CumulativeSimulationKPIs`, `SimulatorState`, `SingleShotResult`, `RollingStepResult`, `DiscreteWarehouseSimulator`.
       - Append all new symbols cleanly to `__all__`.
    2. In `simplified_warehouse_sim/tests/test_preflight_validation.py` (`test_public_package_exports_complete`, line 89):
       - Update `assert set(sim.__all__) == expected_exports` to `assert expected_exports.issubset(set(sim.__all__))` so Phase 1 export verification proves all 20 Phase 1 symbols remain exported without failing when Phase 2–4 add symbols to `__all__`.

    AVOID: Creating circular imports (`schemas` -> `preprocessing` -> `validation` -> `schedule_verifier` -> `simulator` -> `__init__` must remain strictly acyclic).
    USE: Grouped imports and explicit `__all__` entries matching Phase 1 formatting.
  </action>
  <verify>
    ./simplified_warehouse_sim/.venv/bin/python -c "import simplified_warehouse_sim as sim; print(len(sim.__all__), sim.DiscreteWarehouseSimulator.__name__, sim.verify_outbound_schedule.__name__)"
    ./simplified_warehouse_sim/.venv/bin/pytest simplified_warehouse_sim/tests/test_preflight_validation.py -v
  </verify>
  <done>
    `import simplified_warehouse_sim` exports all 36 Phase 1 + Phase 2 public symbols in `__all__`, and `test_preflight_validation.py` passes without breaking on Phase 2 exports.
  </done>
</task>

<task type="auto">
  <name>Write comprehensive simulator tests and run full Phase 1 + Phase 2 pytest suite</name>
  <files>
    simplified_warehouse_sim/tests/test_simulator.py
  </files>
  <action>
    Write comprehensive `pytest` tests in `simplified_warehouse_sim/tests/test_simulator.py` covering `DiscreteWarehouseSimulator` single-shot execution, rolling-horizon ADR-V4-09 state carry-over, error isolation, and full package exports, then run the full `simplified_warehouse_sim/tests` suite.

    Steps:
    1. Test public package exports: verify all expected Phase 1 + Phase 2 symbols are present in `simplified_warehouse_sim.__all__` and importable via `simplified_warehouse_sim`.
    2. Test single-shot execution (`execute_single_shot` and `apply_schedule`):
       - Run the physically consistent Section 5.1/5.2 fixture (`theta1 = {1: 22, 2: 16, 3: 16, 4: 16}`): verify `len(trajectory) == 4`, exact per-bucket station/reserve/item trajectory values, `kpis.total_replenished_cases == 72 + 60 == 132`, `kpis.total_pallets_retrieved == 8`, `kpis.total_partial_pallets == 8`, `kpis.total_station_buckets_z == 8`, `kpis.final_on_hand_inventory == {"SKU_A": 16, "SKU_B": 0}`, `kpis.final_backlog == {"SKU_A": 0, "SKU_B": 0}`, `objective.computed_objective_j == pytest.approx(2.75)`, `kpis.total_executed_objective_j == pytest.approx(2.75)`.
       - Verify `execute_single_shot` rejects running on a non-reset simulator (`RuntimeError`) and succeeds again after `reset()`.
    3. Test invalid schedule rejection and atomicity:
       - Pass literal Section 5.2 (invalid `theta1`) or capacity-violating outbound schedule to `execute_single_shot` and `step_rolling_horizon`; assert `ScheduleVerificationError` is raised with populated `verification_result.error_codes`, and assert `sim.history == []` and `sim.state.step_count == 0` (zero state mutation!).
    4. Test rolling-horizon execution (`step_rolling_horizon` and `advance_state`):
       - **Case A (Inventory carry-over, zero backlog)**: execute `M = 2` on `T_max = 4` fixture with `future_demand = {"SKU_A": [10, 12], "SKU_B": [6, 8]}` (also test `Sequence[int]` length `T_max`, relative dict `"1".."M"` / `"1".."T_max"`, and global demand dict `"1".."6"`). Verify `next_inbound` has `I_{A,0}^{new} == 16`, `I_{B,0}^{new} == 0`, shifted `pio_demand_o == {"1": 16, "2": 24, "3": 10, "4": 12}` for `SKU_A`, exact auto-populated `cumulative_demand_co` and `pre_replenishment_net_stock_ns_pre`, and valid `validate_inbound_preflight(step1.next_inbound).is_valid is True`.
       - **Case B (Backlog carry-over `Delta_{i,M} > 0` per ADR-V4-09)**: construct a valid 4-bucket fixture where `SKU_B` has `I_{B,2} = 0.0` and `Delta_{B,2} = 6.0` (while `strict_deadline_mode=False`), execute `M = 2` with `future_demand={"SKU_B": [5, 7], ...}` where `O_{B,3}^{global} = 24`. Verify `next_inbound.items["SKU_B"].initial_inventory_i0 == 0` and `next_inbound.items["SKU_B"].pio_demand_o["1"] == 24 + 6 == 30`, preserving net stock balance `NS_{B,1}^{pre,new} = 0 - 30 == NS_{B,2} - O_{B,3}^{global}`!
       - **Case C (Fractional WIP carry-over at bucket `M`)**: construct a valid 4-bucket fixture where `SKU_A` performs `W = [0.6, 0.2, 0.2, 0.0]` (`N = [0, 0, 1, 0]`) and execute `M = 2`: verify `step1.state.carried_wip_layers["SKU_A"] == pytest.approx(0.8)` and bucket 2 record captures `carried_wip_layers == pytest.approx(0.8)`.
       - **Case D (Multi-step rolling run + continuity guard)**: chain step 1 (`M = 2`) -> step 2 (`M = 2` with `next_inbound` from step 1 and `future_demand=None` on final full-horizon step), verifying `global_bucket` ticks `1, 2, 3, 4` monotonically, cumulative KPIs aggregate across both steps, and passing a wrong `initial_inventory_i0` in step 2 triggers `ValueError` without mutating state.
       - Verify `M < T_max` without `future_demand` (and `zero_pad_future_demand=False`) raises `ValueError` without mutating state, while `zero_pad_future_demand=True` appends zeros cleanly.

    AVOID: Modifying `./warehouse_sim` or running `pytest` without `./simplified_warehouse_sim/.venv/bin/pytest`.
    USE: Independent verification of `tests/test_simulator.py` followed by the complete `./simplified_warehouse_sim/tests` suite run (separate commands, no `&&`/`||`).
  </action>
  <verify>
    ./simplified_warehouse_sim/.venv/bin/pytest simplified_warehouse_sim/tests/test_simulator.py -v
    ./simplified_warehouse_sim/.venv/bin/pytest simplified_warehouse_sim/tests -v
  </verify>
  <done>
    All tests in `test_simulator.py` and the entire `simplified_warehouse_sim/tests` suite (schemas, preprocessing, preflight validation, schedule verifier, and simulator) pass with 0 failures under `./simplified_warehouse_sim/.venv/bin/pytest`.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `DiscreteWarehouseSimulator` executes verified single-shot (`1..T_max`) and rolling-horizon (`M <= T_max`) transitions cleanly
- [ ] Invalid schedules raise `ScheduleVerificationError` with zero state or history mutation
- [ ] Rolling-horizon carry-over preserves ADR-V4-09 invariants (`I_{i,0}^{new} = round(I_{i,M}) \in Z_{\ge 0}`, `O_{i,1}^{new} = O_{i,M+1}^{global} + round(Delta_{i,M}) \in Z_{\ge 0}`, Section 2.5 pre-computations) and records carried WIP
- [ ] All Phase 1 + Phase 2 public symbols export cleanly from `simplified_warehouse_sim` and all `simplified_warehouse_sim/tests` pass under `./simplified_warehouse_sim/.venv/bin/pytest`

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in `test_schemas.py`, `test_preprocessing.py`, `test_preflight_validation.py`, or `test_schedule_verifier.py`
- [ ] `./warehouse_sim` untouched
