---
phase: 4
plan: 3
wave: 3
depends_on:
  - "1"
  - "2"
files_modified:
  - simplified_warehouse_sim/tests/test_requirements_compliance.py
  - simplified_warehouse_sim/README.md
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "Every requirement across Sections 1, 2.1-2.5, 2.6, 3.1-3.4, 4.1-4.5, and 5.1-5.2 of warehouse_solver_interface_requirements.md is explicitly traced and verified in tests/test_requirements_compliance.py"
    - "Live subprocess round-trips of CLISolverAdapter invoking `simplified-warehouse-sim baseline-optimizer` over stdin/stdout pass in both single-shot and multi-step rolling-horizon orchestration"
    - "YAML-only scenario loading rejects .json scenario files while CLI exit codes 0, 1, 2, 3, and 4 are verified end-to-end"
    - "simplified_warehouse_sim/README.md concisely documents installation, architecture, CLI subcommands, exit codes, YAML scenarios, and external CLI optimizer contract"
    - "The complete simplified_warehouse_sim/tests pytest suite passes with zero regressions and ./warehouse_sim remains completely untouched"
  artifacts:
    - "simplified_warehouse_sim/tests/test_requirements_compliance.py exists and passes"
    - "simplified_warehouse_sim/README.md exists"
  key_links:
    - "test_requirements_compliance.py traces every numbered section of warehouse_solver_interface_requirements.md to simplified_warehouse_sim schemas, preprocessing, validation, schedule_verifier, simulator, solver_adapters, orchestrator, scenarios, and CLI entry points"
    - "README.md references exact file paths, subcommand names, YAML scenario paths, and exit codes implemented in Phase 4"
---

# Plan 4.3: Full Interface Compliance Verification Suite & Documentation

## Objective
Create the comprehensive end-to-end requirements traceability suite (`tests/test_requirements_compliance.py`) proving compliance with every section and edge case in `warehouse_solver_interface_requirements.md`, author concise package documentation in `simplified_warehouse_sim/README.md` (`REQ-V4-09`), and execute the full `simplified_warehouse_sim` test suite to confirm milestone `v4.0` completion with `./warehouse_sim` untouched.

Purpose: Provide an auditable requirement-by-requirement proof of contract compliance and clear operational documentation for thesis experiments.
Output: `simplified_warehouse_sim/tests/test_requirements_compliance.py` and `simplified_warehouse_sim/README.md`.

## Context
Load these files for context:
- .gsd/SPEC.md
- .gsd/REQUIREMENTS.md
- .gsd/DECISIONS.md
- warehouse_solver_interface_requirements.md
- simplified_warehouse_sim/src/simplified_warehouse_sim/__init__.py
- simplified_warehouse_sim/src/simplified_warehouse_sim/scenarios.py
- simplified_warehouse_sim/src/simplified_warehouse_sim/cli.py
- simplified_warehouse_sim/scenarios/section_5_example.yaml
- simplified_warehouse_sim/scenarios/rolling_horizon_example.yaml
- simplified_warehouse_sim/scenarios/strict_deadline_example.yaml

## Tasks

<task type="auto">
  <name>Write full requirements compliance suite in tests/test_requirements_compliance.py</name>
  <files>
    simplified_warehouse_sim/tests/test_requirements_compliance.py
  </files>
  <action>
    Create `simplified_warehouse_sim/tests/test_requirements_compliance.py` systematically tracing and verifying every section of `warehouse_solver_interface_requirements.md` plus Phase 4 YAML/CLI integration.

    Steps:
    1. **Section 1 (System Overview & Rolling-Horizon Execution Architecture)**:
       - Test the full 4-step data flow (`t=0` snapshot -> Section 2.5 pre-processing & Section 4 validation -> external CLI subprocess `CLISolverAdapter` calling `simplified-warehouse-sim baseline-optimizer` over `stdin`/`stdout` -> Section 3 outbound verification -> discrete bucket execution & carried `t=0` state) in both single-shot (`1..T_max`) and multi-step rolling-horizon (`M < T_max`) runs, verifying global mass conservation (`I_0 + sum R - sum O == I_final - Delta_final`) and exact parity between in-process `DeterministicBaselineSolverAdapter` and subprocess `simplified-warehouse-sim baseline-optimizer`.
    2. **Section 2 (Inbound Interface Requirements — Sections 2.1–2.6)**:
       - Section 2.1 (`items` non-empty, `t_max > 0` int, `t_bucket_duration > 0` float, contiguous 1-indexed string bucket keys `"1".."T_max"`).
       - Section 2.2 (`total_capacity_s`, `safety_limit_s_lim`, `max_stations_a`, `0 <= max_station_spread_z_delta <= max_stations_a`).
       - Section 2.3 (`layer_proc_time_l > 0`, `cases_per_pallet_cpp > 0`, `cases_per_layer_cpl > 0`, `layers_per_pallet_lpp == CPP_i / CPL_i >= 1`).
       - Section 2.4 (`initial_inventory_i0 >= 0`, `pio_demand_o >= 0`, `max_pallets_per_bucket_k >= 0`).
       - Section 2.5 (`CO_{i,t} = sum_{tau=1..t} O_{i,tau}` and `NS_{i,t}^{pre} = I_{i,0} - CO_{i,t}` verified against exact Section 5.1 values for `SKU_A` and `SKU_B`).
       - Section 2.6 (`objective_weights` length-4 list, `alpha_1_normal_penalty`, `alpha_2_safety_penalty`, `strict_deadline_mode`).
    3. **Section 3 (Outbound Interface Requirements — Sections 3.1–3.4 & Objective J)**:
       - Section 3.1: `Z_t in {0..A}`, `min_active_stations`, `max_active_stations`, `Z_max - Z_min <= Z_delta`, and station layer-time capacity `sum_i L_i W_{i,t} <= T_bucket Z_t` (both compliant and rejected violations).
       - Section 3.2: `P_{i,t}^{full}`, `P_{i,t}^{part}`, `total_pallets_retrieved = P_full + P_part <= K_i`.
       - Section 3.3: `N_{i,t} = LPP_i P_{i,t}^{full} + N_{i,t}^{part}`, `0 <= N_{i,t}^{part} <= (LPP_i - 1) P_{i,t}^{part}` (including `LPP_i == 1` forcing `P_part = N_part = 0`), `R_{i,t} = CPL_i N_{i,t}`, `CR_{i,t}`, `W_{i,t}`, `CW_{i,t}` inter-bucket work-splitting bounds and horizon-end closure `CW_{i,T_max} == CN_{i,T_max}`.
       - Section 3.4: `I_{i,t} >= 0`, `Delta_{i,t} >= 0`, `NS_{i,t} = I_{i,t} - Delta_{i,t} = NS_{i,t}^{pre} + CR_{i,t}`, reserve balance `sum_i I_{i,t} = theta1 + theta2 <= S`, `theta1 in [0, S_lim]`, `theta2 in [0, S - S_lim]`, convex fill order (`theta2 > 0 => theta1 == S_lim`), `strict_deadline_mode` (`Delta_{i,t} == 0`), and weighted Objective `J` breakdown (`ADR-V4-07`).
    4. **Section 4 (Interface Validation & Pre-Flight Checks — 4.1–4.5)**:
       - Explicitly test all 5 checks in single-pass validation: Check 1 (`ERR_LAYER_DIVISIBILITY` + `LPP_i == 1` `PartialPalletFixingRule` metadata), Check 2 (`ERR_CAPACITY_CONSISTENCY`: `0 < S_lim < S` and `sum_i I_{i,0} <= S`), Check 3 (`ERR_WEIGHT_NORMALIZATION`: negative weight & `|sum w_k - 1| > 1e-6`), Check 4 (`ERR_CONVEX_PENALTY`: `0 < alpha_1 < alpha_2`), Check 5 (`ERR_STRICT_DEADLINE_INFEASIBLE`: `I_{i,0} + t K_i CPP_i < CO_{i,t}` when `strict_deadline_mode=True`, and allowed when `False`), plus multi-violation single-pass aggregation.
    5. **Section 5 (Payload Schema Examples) + Phase 4 YAML/CLI Contracts**:
       - Verify literal Section 5.1/5.2 JSON payload structures, explicit ADR-V4-04 enrichment vs raw strict mode (`ADR-V4-11`), literal Section 5.2 `theta1` mismatch detection (`ERR_RESERVE_UTILIZATION` at buckets `1,2,3`), `section_5_example.yaml` end-to-end validation/verification/single-shot execution, `rolling_horizon_example.yaml` and `strict_deadline_example.yaml` CLI execution, YAML-only rejection of `.json` scenario files (`ADR-V4-14`), and all 5 CLI exit codes (`0`, `1`, `2`, `3`, `4`) via the installed console script (`ADR-V4-13`, `ADR-V4-15`).

    AVOID: Duplicating low-level helper mocks when the real bundled YAML scenarios and `simplified-warehouse-sim baseline-optimizer` binary can be exercised directly.
    USE: `./simplified_warehouse_sim/.venv/bin/pytest simplified_warehouse_sim/tests/test_requirements_compliance.py -v` to prove full requirements compliance.
  </action>
  <verify>
    ./simplified_warehouse_sim/.venv/bin/pytest simplified_warehouse_sim/tests/test_requirements_compliance.py -v
  </verify>
  <done>
    All tests in `simplified_warehouse_sim/tests/test_requirements_compliance.py` pass, proving complete coverage of `warehouse_solver_interface_requirements.md`.
  </done>
</task>

<task type="auto">
  <name>Write concise simplified_warehouse_sim/README.md and verify complete Phase 1-4 test suite</name>
  <files>
    simplified_warehouse_sim/README.md
  </files>
  <action>
    Write concise, accurate documentation in `simplified_warehouse_sim/README.md` covering setup, architecture, CLI usage, YAML scenarios, exit codes, and the external solver contract, then run the entire `simplified_warehouse_sim` test suite.

    Steps:
    1. Create `simplified_warehouse_sim/README.md` with sections:
       - **Overview**: Discrete time-bucket warehouse simulator (`t in {1..T_max}`) strictly implementing `../warehouse_solver_interface_requirements.md`.
       - **Installation & Environment**: Dedicated Python 3.13+ `.venv` setup and editable install (`./simplified_warehouse_sim/.venv/bin/pip install --no-deps --no-build-isolation -e ./simplified_warehouse_sim`), running tests with `./simplified_warehouse_sim/.venv/bin/pytest simplified_warehouse_sim/tests`.
       - **Package Architecture**: Brief mapping of `schemas.py`, `preprocessing.py`, `validation.py`, `schedule_verifier.py`, `simulator.py`, `solver_adapters.py`, `baseline_solver.py`, `orchestrator.py`, `scenarios.py`, `cli.py`.
       - **CLI Subcommands & Exit Codes**: Document both `simplified-warehouse-sim` and `python -m simplified_warehouse_sim`, all 5 subcommands (`validate-inbound`, `verify-schedule`, `run-single-shot`, `run-rolling-horizon`, `baseline-optimizer`) with runnable example invocations against `simplified_warehouse_sim/scenarios/*.yaml`, JSON output schema summary (`SingleShotRunResult`, `RollingHorizonRunResult` with `payload_pairs`, `PreFlightValidationResult`, `OutboundVerificationResult`), and exact exit codes (`0` success, `1` CLI usage/file/YAML/scenario error, `2` Section 4 pre-flight error, `3` Section 3/4 schedule verification error, `4` external solver execution error).
       - **YAML-Only Scenario Format**: Explain `.yaml`/`.yml` requirement (`ADR-V4-14`) vs JSON solver wire format, and summarize the three bundled fixtures (`section_5_example.yaml`, `rolling_horizon_example.yaml`, `strict_deadline_example.yaml`).
       - **External Optimizer CLI Contract (`CLISolverAdapter`)**: Document the `stdin` Section 5.1 JSON -> `stdout` Section 5.2 JSON pipe protocol, timeout derivation (`time_limit_seconds + timeout_grace_seconds`), `auto_enrich_outbound`, and testing with `simplified-warehouse-sim baseline-optimizer`.
    2. Verify all existing and new tests in `simplified_warehouse_sim/tests` pass with zero failures or skipped tests.

    AVOID: Documenting unimplemented flags, `.json` scenario support, or referencing `./warehouse_sim` paths as part of `simplified_warehouse_sim`.
    USE: `./simplified_warehouse_sim/.venv/bin/pytest simplified_warehouse_sim/tests -v` as the final verification command.
  </action>
  <verify>
    ./simplified_warehouse_sim/.venv/bin/pytest simplified_warehouse_sim/tests -v
  </verify>
  <done>
    `simplified_warehouse_sim/README.md` accurately documents the package and the entire `simplified_warehouse_sim/tests` suite passes completely.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] Every section of `warehouse_solver_interface_requirements.md` (1, 2.1–2.6, 3.1–3.4, 4.1–4.5, 5.1–5.2) passes automated compliance checks in `tests/test_requirements_compliance.py`
- [ ] Live `CLISolverAdapter` <-> `simplified-warehouse-sim baseline-optimizer` single-shot and rolling-horizon subprocess runs pass
- [ ] `simplified_warehouse_sim/README.md` is concise, accurate, and covers installation, CLI subcommands, exit codes, YAML scenarios, and external CLI solver contract
- [ ] Full `simplified_warehouse_sim/tests` suite passes cleanly with zero regressions
