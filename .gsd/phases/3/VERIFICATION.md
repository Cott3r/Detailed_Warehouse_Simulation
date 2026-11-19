---
phase: 3
verified: 2026-11-19T10:16:39Z
status: passed
score: 11/11 must-haves verified
is_re_verification: false
---

# Phase 3 Verification

**Objective (ROADMAP.md):** Implement the subprocess-based `CLISolverAdapter` for invoking the external Python optimizer via CLI, static JSON / deterministic stub adapters for standalone verification, and the end-to-end rolling-horizon orchestrator.  
**Scope:** `REQ-V4-06`, `REQ-V4-07`, `ADR-V4-10`, `ADR-V4-11`, `ADR-V4-12`.

## Must-Haves

### Truths
| Truth | Status | Evidence |
|-------|--------|----------|
| `SolverAdapter` defines runtime-checkable `solve(inbound: InboundPayload) -> OutboundPayload` contract alongside structured `PreFlightValidationError` and `SolverExecutionError` exceptions | ✓ VERIFIED | `simplified_warehouse_sim/src/simplified_warehouse_sim/solver_adapters.py` lines 277–360; verified by `test_adapters_satisfy_runtime_protocol_and_defaults` and `test_preflight_validation_error_formatting_and_attributes` (`test_solver_adapters.py`), plus `isinstance(..., SolverAdapter)` in `test_baseline_solver.py` |
| `CLISolverAdapter` invokes external Python optimizer commands via `subprocess.run` (`shell=False`) using `stdin`/`stdout` JSON pipe mode only (ADR-V4-10), deriving timeout from `inbound.run_metadata.time_limit_seconds + timeout_grace_seconds` with explicit `timeout_seconds` override | ✓ VERIFIED | `solver_adapters.py` lines 432–455 (`subprocess.run(..., input=inbound_json, text=True, capture_output=True, timeout=effective_timeout, check=False, shell=False)`); verified end-to-end with real child Python processes in `test_cli_adapter_happy_path_auto_enriches_and_verifies` and `test_cli_adapter_timeout_derivation_and_override` |
| `CLISolverAdapter` raises `SolverExecutionError` with full diagnostics (`command`, `returncode`, `stderr`, `stdout_snippet`, `timeout_seconds`, `solver_status`) on non-zero exit code, subprocess timeout, OS spawn error, empty/invalid JSON stdout, schema error, or unaccepted solver status (default `{"OPTIMAL", "FEASIBLE"}`) | ✓ VERIFIED | `solver_adapters.py` lines 140–163, 309–351, 456–525; verified by `test_cli_adapter_failure_diagnostics_nonzero_missing_empty_invalid`, `test_cli_adapter_rejects_unaccepted_statuses_and_supports_custom_statuses`, and empirical `NaN` JSON test (`Cause: ValidationError returncode: 0`) |
| `CLISolverAdapter`, `StaticScheduleSolverAdapter`, and `CallableSolverAdapter` support `auto_enrich_outbound=True` by default (passing raw mappings through 1-argument `enrich_outbound_payload`) and strict raw `OutboundPayload.model_validate` when `auto_enrich_outbound=False` (ADR-V4-11) | ✓ VERIFIED | `solver_adapters.py` lines 115–165, 517–525, 635–639, 675–679; verified by `test_cli_adapter_strict_raw_mode_toggle_adr_v4_11`, `test_cli_adapter_does_not_mask_mismatched_derived_fields`, `test_static_adapter_single_payload_dict_and_immutability`, and `test_callable_adapter_enrichment_strict_errors_and_statuses` |
| `DeterministicBaselineSolverAdapter` implements `SolverAdapter` and deterministically generates valid Section 3/4 `OutboundPayload` schedules for any feasible pre-flight-valid `InboundPayload` | ✓ VERIFIED | `simplified_warehouse_sim/src/simplified_warehouse_sim/baseline_solver.py` lines 111–462; verified by `test_protocol_and_status_validation`, `test_section_5_1_fixture_deterministic_and_verified`, and `test_zero_k_item_alongside_active_mixed_items` |
| `DeterministicBaselineSolverAdapter` schedules strictly satisfy `0 <= Z_t <= A`, `Z_max - Z_min <= Z_delta`, `sum_i L_i W_{i,t} <= T_bucket Z_t`, `P_full + P_part <= K_i`, `LPP_i == 1` zeroing, `CW_{i,t}` work-splitting & closure (`CW_{i,T_max} == CN_{i,T_max}`), inventory complementarity, `sum_i I_{i,t} <= S`, convex `theta1`/`theta2` fill, and exact reported Objective `J` | ✓ VERIFIED | `baseline_solver.py` lines 63–109, 163–462; verified across all 15 tests in `test_baseline_solver.py` with `verify_outbound_schedule(..., enforce_objective_match=True)` plus empirical edge checks (`T_max=1`, `L_i=1/3`, multi-SKU `LPP_i=1` + work-splitting, `K_i=0` backlog) |
| Invalid inbound inputs raise `PreFlightValidationError` before scheduling, and infeasible `strict_deadline_mode=True` problems under joint station/reserve limits raise `SolverExecutionError` with `solver_status="INFEASIBLE"` | ✓ VERIFIED | `baseline_solver.py` lines 133–138, 372–382; verified by `test_preflight_invalid_raises_preflight_validation_error`, `test_strict_deadline_joint_reserve_and_high_bay_infeasible`, and `test_strict_deadline_station_infeasible_raises_solver_execution_error` |
| `RollingHorizonOrchestrator` executes end-to-end single-shot (`run_single_shot`) and multi-step rolling-horizon (`run_rolling_horizon`) workflows using any `SolverAdapter` and `DiscreteWarehouseSimulator` | ✓ VERIFIED | `simplified_warehouse_sim/src/simplified_warehouse_sim/orchestrator.py` lines 322–595; verified across `DeterministicBaselineSolverAdapter`, real subprocess `CLISolverAdapter`, `StaticScheduleSolverAdapter`, and `CallableSolverAdapter` in `test_orchestrator.py` |
| `RollingHorizonOrchestrator` auto-enriches initial `InboundPayload`, runs Section 4 pre-flight validation BEFORE every `SolverAdapter.solve` call (raising `PreFlightValidationError` without invoking solver), and delegates verification/state transitions to `DiscreteWarehouseSimulator` (raising `ScheduleVerificationError` without committing invalid state) | ✓ VERIFIED | `orchestrator.py` lines 396–415, 428–438, 528–575; verified by `test_preflight_gate_and_verification_error_isolation` (confirming `call_count == 0` on step 1 failure, `call_count == 1` & `step_count == 1` on step 2 preflight failure, and `step_count == 1` on step 2 `ScheduleVerificationError`) |
| `RollingHorizonRunResult` exposes `steps` (`list[RollingStepResult]`), `payload_pairs` (`list[StepPayloadPair]`), `trajectory` (`list[ExecutedBucketRecord]`), `kpis` (`CumulativeSimulationKPIs`), and `final_state` (`SimulatorState`) | ✓ VERIFIED | `orchestrator.py` lines 50–93, 586–595; verified by `test_multistep_rolling_horizon_demand_shapes_partial_tail_and_cli_parity` and empirical JSON `model_validate_json(model_dump_json())` round-trips |
| All Phase 1–3 public symbols (49 total) export cleanly from `simplified_warehouse_sim.__all__`, `./warehouse_sim` is untouched, and the complete `simplified_warehouse_sim/tests` pytest suite passes | ✓ VERIFIED | `simplified_warehouse_sim/src/simplified_warehouse_sim/__init__.py` lines 1–126 (`len(sim.__all__) == 49`, unique); `git diff --stat 5db81b5..HEAD -- warehouse_sim` empty; `./simplified_warehouse_sim/.venv/bin/pytest simplified_warehouse_sim/tests -v` passed `112 passed in 1.47s` |

### Artifacts
| Path | Exists | Substantive | Wired |
|------|--------|-------------|-------|
| `simplified_warehouse_sim/src/simplified_warehouse_sim/solver_adapters.py` | ✓ | ✓ (679 lines, 0 stubs) | ✓ (imported by `baseline_solver.py`, `orchestrator.py`, `__init__.py`) |
| `simplified_warehouse_sim/src/simplified_warehouse_sim/baseline_solver.py` | ✓ | ✓ (462 lines, 0 stubs) | ✓ (imported by `orchestrator` tests, `__init__.py`, CLI subprocess tests) |
| `simplified_warehouse_sim/src/simplified_warehouse_sim/orchestrator.py` | ✓ | ✓ (595 lines, 0 stubs) | ✓ (imported by `__init__.py` and `test_orchestrator.py`) |
| `simplified_warehouse_sim/src/simplified_warehouse_sim/__init__.py` | ✓ | ✓ (126 lines, 49 exports) | ✓ (verified via `test_phase_1_2_and_3_public_exports_complete` and `python -c` import check) |
| `simplified_warehouse_sim/tests/test_solver_adapters.py` | ✓ | ✓ (701 lines, 16 tests) | ✓ (`16 passed` in pytest) |
| `simplified_warehouse_sim/tests/test_baseline_solver.py` | ✓ | ✓ (776 lines, 15 tests) | ✓ (`15 passed` in pytest) |
| `simplified_warehouse_sim/tests/test_orchestrator.py` | ✓ | ✓ (679 lines, 6 tests) | ✓ (`6 passed` in pytest) |

### Key Links
| From | To | Via | Status |
|------|----|-----|--------|
| `solver_adapters.py` | `schemas.py`, `preprocessing.py`, `validation.py` | `InboundPayload`, `OutboundPayload`, 1-arg `enrich_outbound_payload`, `PreFlightValidationResult` | ✓ WIRED |
| `baseline_solver.py` | `preprocessing.py`, `validation.py`, `schedule_verifier.py`, `solver_adapters.py` | `enrich_inbound_payload`, `enrich_outbound_payload`, `validate_inbound_preflight`, `evaluate_objective_j`, `PreFlightValidationError`, `SolverExecutionError` | ✓ WIRED |
| `orchestrator.py` | `preprocessing.py`, `validation.py`, `solver_adapters.py`, `simulator.py` | `enrich_inbound_payload`, `validate_inbound_preflight`, `SolverAdapter`, `PreFlightValidationError`, `DiscreteWarehouseSimulator` | ✓ WIRED |
| `__init__.py` | `solver_adapters.py`, `baseline_solver.py`, `orchestrator.py` | 13 Phase 3 exports added to `__all__` (49 total across Phases 1–3) | ✓ WIRED |
| `test_simulator.py` | `__init__.py` | `expected_all.issubset(set(sim.__all__))` forward-compatible export check (`18 passed`) | ✓ WIRED |

## Requirements & ADR Coverage
| ID | Description | Status | Evidence |
|----|-------------|--------|----------|
| `REQ-V4-06` | External Python optimizer CLI adapter (`CLISolverAdapter`) + static JSON / deterministic fallback adapters | ✓ SATISFIED | `CLISolverAdapter`, `StaticScheduleSolverAdapter`, `CallableSolverAdapter` (`solver_adapters.py`) and `DeterministicBaselineSolverAdapter` (`baseline_solver.py`), all conforming to `@runtime_checkable SolverAdapter` |
| `REQ-V4-07` | Rolling-horizon orchestrator coordinating enrichment -> Section 4 validation -> solver invocation -> schedule verification -> bucket execution & trajectory logging | ✓ SATISFIED | `RollingHorizonOrchestrator` (`orchestrator.py`), `SingleShotRunResult`, `RollingHorizonRunResult`, verified across 6 integration tests (`test_orchestrator.py`) and empirical edge-case runs |
| `ADR-V4-10` | `stdin`/`stdout` JSON pipe mode, timeout `time_limit_seconds + timeout_grace_seconds`, `stderr` & failure diagnostics | ✓ SATISFIED | `CLISolverAdapter.solve` (`shell=False`, `input=inbound_json`, `capture_output=True`) tested with real Python subprocesses |
| `ADR-V4-11` | `auto_enrich_outbound=True` default with `auto_enrich_outbound=False` strict raw mode | ✓ SATISFIED | `_finalize_outbound` enforces strict `OutboundPayload.model_validate` when `False` and 1-arg `enrich_outbound_payload` when `True` |
| `ADR-V4-12` | Pluggable solver adapter suite including `DeterministicBaselineSolverAdapter` | ✓ SATISFIED | All 4 adapters + `SolverAdapter` protocol verified |

## Empirical Verification Commands & Outputs

1. **Full pytest suite (`./simplified_warehouse_sim/.venv/bin/pytest simplified_warehouse_sim/tests -v`)**:
   - Result: Exit code `0`, `112 passed in 1.47s` (`0` failed, `0` skipped).
   - Breakdown: `test_baseline_solver.py` (15), `test_orchestrator.py` (6), `test_preflight_validation.py` (25), `test_preprocessing.py` (8), `test_schedule_verifier.py` (10), `test_schemas.py` (14), `test_simulator.py` (18), `test_solver_adapters.py` (16).
2. **Package export uniqueness & count (`./simplified_warehouse_sim/.venv/bin/python -c "import simplified_warehouse_sim as sim; print(len(sim.__all__), sorted(sim.__all__) == sorted(set(sim.__all__)))"`)**:
   - Output: `49 True` (exit code `0`).
3. **Additional empirical edge-case checks (`./simplified_warehouse_sim/.venv/bin/python -c ...`)**:
   - `T_max=1`, `L_i=1/3`, `Z_delta=0` verified with `enforce_objective_match=True` (`Edge 1 PASS: {'1': 2} 0.625`).
   - 3-step `total_buckets=5`, `execution_buckets=2` rolling-horizon with `LPP_i=1` + fractional work-splitting + `zero_pad_future_demand=True` + `enforce_objective_match=True` + Pydantic JSON round-trip (`Edge 2 PASS: steps= 3 buckets= 5`, `Edge 3 PASS: single-shot roundtrip OK`).
   - `CLISolverAdapter` rejecting `NaN` in JSON `stdout` with `SolverExecutionError` caused by `ValidationError` (`Cause: ValidationError returncode: 0`).
   - `K_i=0, I_0=0, O>0` under `strict_deadline_mode=False` verified cleanly (`Edge 5 PASS: K_i=0 backlog verified`).
4. **Anti-pattern scan (`grep -rnE "TODO|FIXME|XXX|HACK|PLACEHOLDER|placeholder|NotImplementedError|coming soon" simplified_warehouse_sim/src simplified_warehouse_sim/tests`)**:
   - Output: empty (exit code `1` — no matches).
5. **Scope isolation (`git diff --stat 5db81b5..HEAD -- warehouse_sim`)**:
   - Output: empty (exit code `0` — `./warehouse_sim` untouched).

## Anti-Patterns Found
None.

## Human Verification Needed
None for Phase 3 (headless Python adapter, heuristic solver, and orchestration library). User-facing CLI runner and Section 5.1/5.2 scenario fixture execution are scoped to Phase 4 (`REQ-V4-08`, `REQ-V4-09`).

## Verdict
Phase 3 passed all 11/11 must-haves (`REQ-V4-06`, `REQ-V4-07`, `ADR-V4-10`, `ADR-V4-11`, `ADR-V4-12`) with zero gaps and zero regressions across the 112-test suite.
