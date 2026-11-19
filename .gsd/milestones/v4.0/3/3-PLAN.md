---
phase: 3
plan: 3
wave: 3
depends_on:
  - "1"
  - "2"
files_modified:
  - simplified_warehouse_sim/src/simplified_warehouse_sim/orchestrator.py
  - simplified_warehouse_sim/src/simplified_warehouse_sim/__init__.py
  - simplified_warehouse_sim/tests/test_simulator.py
  - simplified_warehouse_sim/tests/test_orchestrator.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "RollingHorizonOrchestrator executes end-to-end single-shot (run_single_shot) and multi-step rolling-horizon (run_rolling_horizon) workflows using any SolverAdapter and DiscreteWarehouseSimulator"
    - "RollingHorizonOrchestrator auto-enriches raw or enriched initial InboundPayload via enrich_inbound_payload, validates Section 4 pre-flight constraints BEFORE every SolverAdapter.solve invocation (raising PreFlightValidationError on failure without invoking the solver), and delegates schedule verification and state transitions to DiscreteWarehouseSimulator (raising ScheduleVerificationError without committing invalid state)"
    - "RollingHorizonRunResult exposes all step records (list[RollingStepResult]), inbound/outbound payload pairs per step (list[StepPayloadPair]), full executed bucket trajectory (list[ExecutedBucketRecord]), cumulative KPIs (CumulativeSimulationKPIs), and final SimulatorState"
    - "All Phase 1, Phase 2, and Phase 3 public classes, protocols, exceptions, and functions export cleanly from simplified_warehouse_sim.__all__, and the complete simplified_warehouse_sim/tests pytest suite passes"
  artifacts:
    - "simplified_warehouse_sim/src/simplified_warehouse_sim/orchestrator.py exists"
    - "simplified_warehouse_sim/src/simplified_warehouse_sim/__init__.py exports all Phase 1, 2, and 3 public symbols"
    - "simplified_warehouse_sim/tests/test_orchestrator.py exists and passes"
  key_links:
    - "orchestrator.py connects enrich_inbound_payload (preprocessing.py), validate_inbound_preflight (validation.py), SolverAdapter / PreFlightValidationError (solver_adapters.py), and DiscreteWarehouseSimulator (simulator.py)"
    - "__init__.py exports SolverAdapter, SolverExecutionError, PreFlightValidationError, CLISolverAdapter, StaticScheduleSolverAdapter, CallableSolverAdapter, DeterministicBaselineSolverAdapter, StepPayloadPair, SingleShotRunResult, RollingHorizonRunResult, RollingHorizonOrchestrator"
    - "test_simulator.py uses subset membership for Phase 1+2 exports so Phase 3 __all__ additions pass cleanly"
    - "test_orchestrator.py tests end-to-end orchestration with DeterministicBaselineSolverAdapter, real subprocess CLISolverAdapter, StaticScheduleSolverAdapter, and CallableSolverAdapter"
---

# Plan 3.3: Rolling-Horizon Orchestrator, Package Exports & End-to-End Integration

## Objective
Implement `RollingHorizonOrchestrator` and its structured result models (`StepPayloadPair`, `SingleShotRunResult`, `RollingHorizonRunResult`) in `orchestrator.py` (`REQ-V4-07`), export all Phase 3 public symbols in `simplified_warehouse_sim/__init__.py`, keep `test_simulator.py`'s export assertion forward-compatible, and prove end-to-end single-shot and multi-step rolling-horizon compliance across all adapters via `tests/test_orchestrator.py` and the full `simplified_warehouse_sim/tests` suite.

Purpose: Deliver the unified execution coordinator linking Inbound snapshot enrichment, Section 4 pre-flight gating, pluggable CLI/baseline/static/callable solvers, Section 3/4 verification, and ADR-V4-09 discrete-bucket simulation.
Output: `orchestrator.py`, updated `__init__.py`, updated `test_simulator.py`, and `tests/test_orchestrator.py`.

## Context
Load these files for context:
- .gsd/SPEC.md
- .gsd/DECISIONS.md
- warehouse_solver_interface_requirements.md
- simplified_warehouse_sim/src/simplified_warehouse_sim/__init__.py
- simplified_warehouse_sim/src/simplified_warehouse_sim/preprocessing.py
- simplified_warehouse_sim/src/simplified_warehouse_sim/validation.py
- simplified_warehouse_sim/src/simplified_warehouse_sim/schedule_verifier.py
- simplified_warehouse_sim/src/simplified_warehouse_sim/simulator.py
- simplified_warehouse_sim/src/simplified_warehouse_sim/solver_adapters.py
- simplified_warehouse_sim/src/simplified_warehouse_sim/baseline_solver.py
- simplified_warehouse_sim/tests/test_simulator.py

## Tasks

<task type="auto">
  <name>Implement RollingHorizonOrchestrator and structured run result models</name>
  <files>
    simplified_warehouse_sim/src/simplified_warehouse_sim/orchestrator.py
  </files>
  <action>
    Create `simplified_warehouse_sim/src/simplified_warehouse_sim/orchestrator.py` implementing `StepPayloadPair`, `SingleShotRunResult`, `RollingHorizonRunResult`, and `RollingHorizonOrchestrator`.

    Steps:
    1. Define Pydantic v2 result models (`ConfigDict(extra="forbid")`):
       - `StepPayloadPair(_OrchestratorModel)`:
         - `step_index: int`
         - `inbound: InboundPayload`
         - `preflight: PreFlightValidationResult`
         - `outbound: OutboundPayload`
       - `SingleShotRunResult(_OrchestratorModel)`:
         - `inbound: InboundPayload`
         - `preflight: PreFlightValidationResult`
         - `outbound: OutboundPayload`
         - `simulation: SingleShotResult`
         - `verification: OutboundVerificationResult`
         - `objective: ObjectiveBreakdown`
         - `trajectory: list[ExecutedBucketRecord]`
         - `kpis: CumulativeSimulationKPIs`
         - `final_state: SimulatorState`
       - `RollingHorizonRunResult(_OrchestratorModel)`:
         - `steps: list[RollingStepResult]`
         - `payload_pairs: list[StepPayloadPair]`
         - `trajectory: list[ExecutedBucketRecord]`
         - `kpis: CumulativeSimulationKPIs`
         - `final_state: SimulatorState`
         - `total_steps: int`
         - `total_executed_buckets: int`
         - Convenience properties (not serialized keys): `@property def inbound_payloads(self) -> list[InboundPayload]` and `@property def outbound_payloads(self) -> list[OutboundPayload]`.
    2. Implement `RollingHorizonOrchestrator`:
       - `__init__(self, solver: SolverAdapter, *, simulator: DiscreteWarehouseSimulator | None = None, float_tol: float = CONSTRAINT_FLOAT_TOL, enforce_objective_match: bool = False, objective_tolerance: float = DEFAULT_OBJECTIVE_TOL) -> None`:
         - Validate `isinstance(solver, SolverAdapter)` (or check `hasattr(solver, "solve") and callable(solver.solve)`), `enforce_objective_match` (`bool`), and `objective_tolerance` (finite `>= 0.0`).
         - Create `DiscreteWarehouseSimulator(float_tol=float_tol)` if `simulator is None`, else use supplied `simulator`.
         - Expose `@property def simulator(self) -> DiscreteWarehouseSimulator` and `@property def solver(self) -> SolverAdapter`.
       - Helper `_prepare_and_solve(self, raw_or_enriched_inbound: InboundPayload | Mapping[str, Any], *, step_index: int) -> tuple[InboundPayload, PreFlightValidationResult, OutboundPayload]`:
         1. Auto-enrich via `inbound = enrich_inbound_payload(raw_or_enriched_inbound)`.
         2. Run `preflight = validate_inbound_preflight(inbound)`.
         3. If `not preflight.is_valid`, raise `PreFlightValidationError(preflight, step_index=step_index, run_id=inbound.run_metadata.run_id)` BEFORE calling `self._solver.solve(...)`.
         4. Call `outbound = self._solver.solve(inbound)`.
         5. Return `(inbound, preflight, outbound)`.
       - `run_single_shot(self, initial_inbound: InboundPayload | Mapping[str, Any], *, enforce_objective_match: bool | None = None, objective_tolerance: float | None = None) -> SingleShotRunResult`:
         - Call `self._simulator.reset()`.
         - Run `inbound, preflight, outbound = self._prepare_and_solve(initial_inbound, step_index=1)`.
         - Call `sim_res = self._simulator.execute_single_shot(inbound, outbound, enforce_objective_match=..., objective_tolerance=...)`.
         - Return `SingleShotRunResult(...)`.
       - `run_rolling_horizon(self, initial_inbound: InboundPayload | Mapping[str, Any], *, execution_buckets: int, num_steps: int | None = None, total_buckets: int | None = None, future_demand: Mapping[str, Sequence[int] | Mapping[str, int]] | Sequence[Mapping[str, Sequence[int] | Mapping[str, int]]] | None = None, zero_pad_future_demand: bool = False, enforce_objective_match: bool | None = None, objective_tolerance: float | None = None) -> RollingHorizonRunResult`:
         - Validate `execution_buckets` (non-bool int `>= 1` and `<= initial t_max`) and ensure exactly one of `num_steps` (`>= 1`) or `total_buckets` (`>= 1`) is provided (rejecting bools and invalid counts).
         - Compute per-step execution sizes `step_sizes`: `[execution_buckets] * num_steps` when `num_steps` is provided, or chunk `total_buckets` into `min(execution_buckets, remaining)` steps.
         - Support three clean `future_demand` shapes:
           (a) `None`
           (b) `Sequence[Mapping[...]]` (per-step future demand list of length `len(step_sizes) - 1` or `len(step_sizes)`; raise `ValueError` if length does not match)
           (c) `Mapping[str, Sequence[int] | Mapping[str, int]]`: if any SKU value is a `Sequence[int]` of length `> t_max` (global demand array), normalize its indices to 1-based global bucket mapping `{"1": ..., "2": ...}` once so `DiscreteWarehouseSimulator` can slice `global_offset + step_m + 1 .. global_offset + step_m + t_max` cleanly on every step!
         - Call `self._simulator.reset()`.
         - For `idx, step_m in enumerate(step_sizes)`:
           - `step_index = idx + 1`, `is_final_step = (idx == len(step_sizes) - 1)`.
           - Run `current_inbound, preflight, outbound = self._prepare_and_solve(current_input, step_index=step_index)`.
           - Resolve `step_future_demand` for this step:
             - On `is_final_step` when `not zero_pad_future_demand`: if `step_m == t_max` and no future demand was supplied beyond this step, OR caller passed a per-step sequence of length `len(step_sizes) - 1`, OR (`len(step_sizes) == 1` and `future_demand is None`), OR (`idx > 0` and a global `future_demand` mapping ends before `global_offset + step_m + t_max` after supplying earlier rolling steps), call `self._simulator.apply_schedule(current_inbound, outbound, execution_buckets=step_m, enforce_objective_match=..., objective_tolerance=...)` and read `step_result = self._simulator.step_results[-1]` (so `next_inbound` is `None`). Note: if `idx == 0` and a non-`None` `future_demand` was explicitly supplied with missing/malformed keys, do NOT bypass validation—let `step_rolling_horizon` reject it with `ValueError`.
             - Otherwise (every intermediate step, or final step when future demand / `zero_pad_future_demand=True` is provided):
               call `step_result = self._simulator.step_rolling_horizon(current_inbound, outbound, execution_buckets=step_m, future_demand=step_future_demand, zero_pad_future_demand=zero_pad_future_demand, enforce_objective_match=..., objective_tolerance=...)`, then set `current_input = step_result.next_inbound`.
           - Append `StepPayloadPair(step_index=step_index, inbound=current_inbound, preflight=preflight, outbound=outbound)` and `step_result`.
         - Return `RollingHorizonRunResult(steps=steps, payload_pairs=payload_pairs, trajectory=self._simulator.history, kpis=self._simulator.kpis, final_state=self._simulator.state, total_steps=len(steps), total_executed_buckets=self._simulator.kpis.executed_buckets)`.

    AVOID: Calling `self._solver.solve` before `validate_inbound_preflight` passes, because Section 4 explicitly mandates pre-flight checks BEFORE invoking any solver.
    AVOID: Duplicating ADR-V4-09 carry-over or Section 3 verification logic inside `orchestrator.py`; delegate all verification and carry-over to `DiscreteWarehouseSimulator`.
    USE: `self._simulator.history`, `self._simulator.kpis`, and `self._simulator.state` after the loop so `RollingHorizonRunResult` reflects exact committed simulator state.
  </action>
  <verify>
    ./simplified_warehouse_sim/.venv/bin/python -c "from simplified_warehouse_sim.orchestrator import RollingHorizonOrchestrator, RollingHorizonRunResult, SingleShotRunResult, StepPayloadPair; print(RollingHorizonOrchestrator.__name__, RollingHorizonRunResult.__name__, SingleShotRunResult.__name__, StepPayloadPair.__name__)"
  </verify>
  <done>
    `orchestrator.py` implements `RollingHorizonOrchestrator` and all structured single-shot / rolling-horizon orchestration models cleanly.
  </done>
</task>

<task type="auto">
  <name>Export Phase 3 public API in __init__.py and update test_simulator.py export compatibility</name>
  <files>
    simplified_warehouse_sim/src/simplified_warehouse_sim/__init__.py
    simplified_warehouse_sim/tests/test_simulator.py
  </files>
  <action>
    Export all Phase 3 symbols from `simplified_warehouse_sim/__init__.py` and update `tests/test_simulator.py` so Phase 1+2 export checks remain compatible with Phase 3+ exports.

    Steps:
    1. In `simplified_warehouse_sim/src/simplified_warehouse_sim/__init__.py`:
       - Import from `.solver_adapters`:
         `DEFAULT_ACCEPTED_STATUSES`, `DEFAULT_TIMEOUT_GRACE_SECONDS`, `PreFlightValidationError`, `SolverExecutionError`, `SolverAdapter`, `CLISolverAdapter`, `StaticScheduleSolverAdapter`, `CallableSolverAdapter`.
       - Import from `.baseline_solver`:
         `DeterministicBaselineSolverAdapter`.
       - Import from `.orchestrator`:
         `StepPayloadPair`, `SingleShotRunResult`, `RollingHorizonRunResult`, `RollingHorizonOrchestrator`.
       - Add all 13 new Phase 3 symbols cleanly to `__all__`.
    2. In `simplified_warehouse_sim/tests/test_simulator.py` (`test_phase_1_and_2_public_exports_complete`, lines 170-171):
       - Replace `assert set(sim.__all__) == expected_all` and `assert len(sim.__all__) == 36` with `assert expected_all.issubset(set(sim.__all__))` (matching the pattern established in `test_preflight_validation.py` line 89) so Phase 1+2 exports stay verified without breaking when Phase 3 and Phase 4 extend `__all__`.

    AVOID: Introducing circular imports (`schemas` -> `preprocessing` -> `validation` -> `schedule_verifier` -> `simulator` -> `solver_adapters` -> `baseline_solver` -> `orchestrator` -> `__init__` must remain strictly acyclic).
    USE: Explicit grouped imports and `__all__` entries matching existing Phase 1/2 formatting.
  </action>
  <verify>
    ./simplified_warehouse_sim/.venv/bin/python -c "import simplified_warehouse_sim as sim; print(len(sim.__all__), sim.RollingHorizonOrchestrator.__name__, sim.CLISolverAdapter.__name__, sim.DeterministicBaselineSolverAdapter.__name__)"
    ./simplified_warehouse_sim/.venv/bin/pytest simplified_warehouse_sim/tests/test_simulator.py -v
  </verify>
  <done>
    `import simplified_warehouse_sim` exports all 49 Phase 1–3 public symbols in `__all__` without circular imports, and `test_simulator.py` passes cleanly.
  </done>
</task>

<task type="auto">
  <name>Write end-to-end orchestrator integration tests and run full Phase 1–3 pytest suite</name>
  <files>
    simplified_warehouse_sim/tests/test_orchestrator.py
  </files>
  <action>
    Create `simplified_warehouse_sim/tests/test_orchestrator.py` verifying end-to-end orchestration across single-shot and multi-step rolling-horizon runs with all adapter types, pre-flight gates, verification error handling, and full package exports, then run the entire `simplified_warehouse_sim/tests` suite.

    Steps:
    1. Test package exports:
       - Assert all expected Phase 1, Phase 2, and Phase 3 symbols (49 total) are present in `simplified_warehouse_sim.__all__` and importable directly from `simplified_warehouse_sim`.
    2. Test single-shot orchestration (`run_single_shot`):
       - Raw unenriched Section 5.1 dict + `DeterministicBaselineSolverAdapter`: assert `SingleShotRunResult` has enriched `inbound`, valid `preflight`, valid `outbound`, `len(trajectory) == 4`, `kpis.executed_buckets == 4`, and `verification.is_valid is True`.
       - Raw Section 5.1 dict + `StaticScheduleSolverAdapter` (consistent Section 5.2 dict without derived fields): assert `kpis.total_replenished_cases == 132`, `objective.computed_objective_j == pytest.approx(2.75)`.
       - Real subprocess `CLISolverAdapter` invoking a Python CLI script (`tmp_path / "mock_cli_solver.py"`) that imports/delegates to `DeterministicBaselineSolverAdapter` (or emits valid JSON) over `stdin`/`stdout` pipes: assert full end-to-end subprocess -> orchestrator -> simulator execution succeeds.
    3. Test Pre-Flight gate & Solver / Verification error isolation:
       - Pass a pre-flight-invalid inbound payload (`CPP % CPL != 0` or `strict_deadline_mode=True` failing Check 5) to `RollingHorizonOrchestrator` wrapping a spy `CallableSolverAdapter` that increments a counter: assert `PreFlightValidationError` is raised AND `call_count == 0` (solver was NEVER invoked!).
       - On a 2-step rolling-horizon run where step 1 succeeds and step 2's `next_inbound` triggers Check 5 failure (due to a huge demand spike in future demand under `strict_deadline_mode=True`), assert `PreFlightValidationError` is raised with `step_index == 2` and the spy solver was only called once (on step 1).
       - Pass a `CallableSolverAdapter` returning a Section 3 capacity-violating schedule on step 2 after a valid step 1: assert `ScheduleVerificationError` is raised AND `orchestrator.simulator.state.step_count == 1` (step 2 did NOT mutate committed simulator state!).
    4. Test multi-step rolling-horizon orchestration (`run_rolling_horizon`):
       - 3-step run (`T_max = 4, M = 2, num_steps = 3` -> `6` global buckets, plus `total_buckets = 5` partial tail test `M = 2, 2, 1`) with `DeterministicBaselineSolverAdapter` and global demand schedule (testing both global `dict[str, dict[str, int]]`, global `dict[str, list[int]]`, and per-step `list[dict]`).
       - Verify `RollingHorizonRunResult`:
         - `len(result.steps) == 3`, `len(result.payload_pairs) == 3`, `len(result.trajectory) == 6` (or `5` for `total_buckets=5`).
         - Global buckets tick monotonically `1..6`, `step_index` ticks `1, 1, 2, 2, 3, 3`, `run_id` advances `BASE`, `BASE-step-2`, `BASE-step-3`.
         - Global mass conservation across all 6 executed buckets holds: `I_{i,0} + sum(replenished_cases) - sum(global_demand) == final_on_hand_inventory[i] - final_backlog[i]`.
       - Test backlog carry-over across rolling steps using `CallableSolverAdapter` (or `StaticScheduleSolverAdapter`) where step 1 produces `Delta_{B,1} > 0`: verify step 2's `payload_pairs[1].inbound.items["SKU_B"].pio_demand_o["1"]` includes the carried backlog per ADR-V4-09.
       - Run a multi-step rolling-horizon experiment with a real subprocess `CLISolverAdapter` (`[sys.executable, str(cli_solver_script)]`) and verify identical results against direct `DeterministicBaselineSolverAdapter`.
    5. Run the complete `simplified_warehouse_sim/tests` pytest suite (separate command, no `&&`/`||`).

    AVOID: Modifying `./warehouse_sim/` or running `pytest` outside `./simplified_warehouse_sim/.venv/bin/pytest`.
    USE: Independent execution of `test_orchestrator.py` followed by the full `simplified_warehouse_sim/tests` suite.
  </action>
  <verify>
    ./simplified_warehouse_sim/.venv/bin/pytest simplified_warehouse_sim/tests/test_orchestrator.py -v
    ./simplified_warehouse_sim/.venv/bin/pytest simplified_warehouse_sim/tests -v
  </verify>
  <done>
    All tests in `test_orchestrator.py` and the entire `simplified_warehouse_sim/tests` suite pass with 0 failures under `./simplified_warehouse_sim/.venv/bin/pytest`.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `RollingHorizonOrchestrator` executes end-to-end single-shot and multi-step rolling-horizon experiments cleanly across `CLISolverAdapter`, `DeterministicBaselineSolverAdapter`, `StaticScheduleSolverAdapter`, and `CallableSolverAdapter`
- [ ] Section 4 pre-flight validation runs before every solver invocation and aborts with `PreFlightValidationError` before calling `SolverAdapter.solve`
- [ ] Section 3/4 schedule verification runs in `DiscreteWarehouseSimulator` before committing state, raising `ScheduleVerificationError` on violations with zero partial-step corruption
- [ ] `RollingHorizonRunResult` contains `steps`, `payload_pairs`, `trajectory`, `kpis`, `final_state`, `total_steps`, and `total_executed_buckets`
- [ ] All Phase 1–3 public symbols export cleanly from `simplified_warehouse_sim` and all `simplified_warehouse_sim/tests` pass under `./simplified_warehouse_sim/.venv/bin/pytest`

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in `test_schemas.py`, `test_preprocessing.py`, `test_preflight_validation.py`, `test_schedule_verifier.py`, `test_simulator.py`, `test_solver_adapters.py`, or `test_baseline_solver.py`
- [ ] `./warehouse_sim` untouched
