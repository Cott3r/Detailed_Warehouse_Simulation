---
phase: 4
verified: 2026-11-19T10:52:09Z
status: passed
score: 11/11 must-haves verified
is_re_verification: false
---

# Phase 4 Verification

**Objective (ROADMAP.md):** Deliver the user-facing CLI runner, Section 5.1/5.2 reference scenario fixtures (`SKU_A`/`SKU_B`) and rolling-horizon scenario configs, and a complete `pytest` verification suite covering all requirements in `warehouse_solver_interface_requirements.md`.  
**Scope:** `REQ-V4-08`, `REQ-V4-09`, `ADR-V4-13`, `ADR-V4-14`, `ADR-V4-15`.

## Must-Haves

### Truths
| Truth | Status | Evidence |
|-------|--------|----------|
| Scenario configuration files are loaded exclusively from YAML (`.yaml`/`.yml` via `yaml.safe_load`) and non-YAML extensions such as `.json` are rejected with `ScenarioConfigError` (`ADR-V4-14`) | ✓ VERIFIED | `simplified_warehouse_sim/src/simplified_warehouse_sim/scenarios.py` lines 37, 495–498, 531–537 (`ALLOWED_YAML_EXTENSIONS = frozenset({".yaml", ".yml"})`, `yaml.safe_load`); verified by `test_load_scenario_file_rejects_non_yaml_extensions` (`.json`, `.JSON`, `.txt`, `.toml`, `""`), `test_load_scenario_file_accepts_yml_extension`, and empirical CLI `validate-inbound --scenario bad.json` returning exit code `1` (`ScenarioConfigError`) |
| `ScenarioConfig` validates single-shot scenarios (with optional `reference_outbound`) and rolling-horizon scenarios (`execution_buckets`, `steps`/`num_steps` or `total_buckets`, `future_demand`, `zero_pad_future_demand`, and solver configuration) using Pydantic v2 `extra="forbid"` models | ✓ VERIFIED | `scenarios.py` lines 72–75, 215–406 (`_ScenarioModel` with `ConfigDict(extra="forbid")`, `ScenarioSolverConfig`, `RollingHorizonScenarioConfig`, `ScenarioConfig`, `_promote_flat_inbound`, `_normalize_yaml_bucket_map`); verified across all 15 tests in `test_scenarios.py` plus empirical relative `static_schedules` CLI execution (`static-rel-rc: 0 valid: True`) |
| Three canonical YAML scenario fixtures exist under `simplified_warehouse_sim/scenarios/`: `section_5_example.yaml` (`SKU_A`/`SKU_B` Section 5.1/5.2), `rolling_horizon_example.yaml` (multi-step `LPP_i == 1` + `LPP_i > 1`), and `strict_deadline_example.yaml` (`strict_deadline_mode: true`) | ✓ VERIFIED | Inspected all three YAML fixtures (`170`, `63`, and `55` lines); `section_5_example.yaml` preserves Section 5.1 inputs, Section 5.2 `objective_value_j: 1.54`, and physically consistent `theta1` (`22/16/16/16`); verified by `test_scenarios.py` and live CLI runs (`exit 0`) |
| Both `python -m simplified_warehouse_sim` and `./simplified_warehouse_sim/.venv/bin/simplified-warehouse-sim` expose all 5 subcommands: `validate-inbound`, `verify-schedule`, `run-single-shot`, `run-rolling-horizon`, and `baseline-optimizer` (`ADR-V4-13`) | ✓ VERIFIED | `simplified_warehouse_sim/src/simplified_warehouse_sim/cli.py` lines 704–914, `__main__.py` lines 1–8, `pyproject.toml` lines 20–21; verified via `--help` on both `python -m simplified_warehouse_sim` and `simplified-warehouse-sim` (in the main repo `.venv`, identical at commit `5d801fb`, while gitignored `.venv` is absent in the isolated git worktree) and `test_dual_cli_entry_points_and_phase4_exports` |
| CLI commands emit structured JSON results to `stdout` (or `--output <path>`) and return deterministic exit codes: `0` success, `1` CLI usage/file/YAML/scenario error, `2` `PreFlightValidationError`, `3` `ScheduleVerificationError`, `4` `SolverExecutionError` (`ADR-V4-15`) | ✓ VERIFIED | `cli.py` lines 49–53, 81–136, 917–986 (`_WarehouseArgumentParser.error` raises `_CLIUsageError` -> exit `1` instead of argparse default `2`); verified in `test_cli.py`, `test_requirements_compliance.py`, and direct empirical CLI checks for exit codes `0`, `1` (`CLIUsageError` & `.json` `ScenarioConfigError`), `2` (`ERR_CONVEX_PENALTY`), `3` (`ERR_OBJECTIVE_MISMATCH`), and `4` (`SolverExecutionError` `returncode: 7`) |
| `baseline-optimizer` reads Section 5.1 `InboundPayload` JSON from `stdin` and writes Section 5.2 `OutboundPayload` JSON to `stdout` so `CLISolverAdapter` can invoke `simplified-warehouse-sim baseline-optimizer` as a real external CLI solver | ✓ VERIFIED | `cli.py` lines 615–637 (`_handle_baseline_optimizer`, including `--raw-outbound` and `stderr`-only errors); verified by `test_baseline_optimizer_pipe_raw_outbound_and_errors`, `test_run_single_shot_static_baseline_cli_and_exit_codes`, `test_run_rolling_horizon_cli_and_overrides`, and direct CLI `run-rolling-horizon --solver cli` invocation (`total_steps: 3`, `total_executed_buckets: 6`) |
| All Phase 4 public symbols export cleanly from `simplified_warehouse_sim.__all__` without breaking existing Phase 1–3 export checks | ✓ VERIFIED | `simplified_warehouse_sim/src/simplified_warehouse_sim/__init__.py` lines 1–160 exports `63` unique symbols (`len(sim.__all__) == 63`, `unique: True`); `test_orchestrator.py::test_phase_1_2_and_3_public_exports_complete`, `test_cli.py::test_dual_cli_entry_points_and_phase4_exports`, `test_simulator.py`, and `test_preflight_validation.py` all pass |
| Every requirement across Sections `1`, `2.1`–`2.6`, `3.1`–`3.4`, `4.1`–`4.5`, and `5.1`–`5.2` of `warehouse_solver_interface_requirements.md` is explicitly traced and verified in `tests/test_requirements_compliance.py` | ✓ VERIFIED | `simplified_warehouse_sim/tests/test_requirements_compliance.py` (`1234` lines, `15/15` tests passed covering Sections 1, 2.1–2.6, 3.1–3.4, 4.1–4.5, 5.1–5.2, and Phase 4 YAML/CLI contracts) |
| Live subprocess round-trips of `CLISolverAdapter` invoking `simplified-warehouse-sim baseline-optimizer` over `stdin`/`stdout` pass in both single-shot and multi-step rolling-horizon orchestration | ✓ VERIFIED | `test_sec1_four_step_data_flow_single_shot_and_cli_parity`, `test_sec1_rolling_horizon_live_cli_subprocess_and_mass_conservation`, `test_run_single_shot_static_baseline_cli_and_exit_codes`, `test_run_rolling_horizon_cli_and_overrides`, plus direct CLI `run-rolling-horizon --solver cli` execution (`exit 0`, zero backlog) |
| `simplified_warehouse_sim/README.md` concisely documents installation, architecture, CLI subcommands, exit codes, YAML scenarios, and external CLI optimizer contract | ✓ VERIFIED | `simplified_warehouse_sim/README.md` (`139` lines) matches `pyproject.toml`, `cli.py`, `scenarios.py`, `scenarios/*.yaml`, and `solver_adapters.py`; all 4 documented example CLI commands executed empirically with exit code `0` |
| The complete `simplified_warehouse_sim/tests` pytest suite passes with zero regressions and `./warehouse_sim` remains completely untouched | ✓ VERIFIED | Full suite passed `150 passed in 17.93s` (`0` failed, `0` skipped); `git diff --stat 823ec2b..HEAD -- warehouse_sim` empty and `git status -- warehouse_sim` clean |

### Artifacts
| Path | Exists | Substantive | Wired |
|------|--------|-------------|-------|
| `simplified_warehouse_sim/src/simplified_warehouse_sim/scenarios.py` | ✓ | ✓ (558 lines, 0 stubs) | ✓ (imported by `cli.py`, `__init__.py`, `test_scenarios.py`, `test_requirements_compliance.py`) |
| `simplified_warehouse_sim/src/simplified_warehouse_sim/cli.py` | ✓ | ✓ (986 lines, 0 stubs) | ✓ (imported by `__main__.py`, `__init__.py`, `pyproject.toml` console script, `test_cli.py`) |
| `simplified_warehouse_sim/src/simplified_warehouse_sim/__main__.py` | ✓ | ✓ (8 lines, 0 stubs) | ✓ (invoked via `python -m simplified_warehouse_sim`) |
| `simplified_warehouse_sim/pyproject.toml` | ✓ | ✓ (28 lines, defines `[project.scripts] simplified-warehouse-sim`) | ✓ (console script installed in main `.venv/bin/simplified-warehouse-sim`) |
| `simplified_warehouse_sim/src/simplified_warehouse_sim/__init__.py` | ✓ | ✓ (160 lines, 63 unique exports) | ✓ (imported across test suites and CLI tests) |
| `simplified_warehouse_sim/scenarios/section_5_example.yaml` | ✓ | ✓ (170 lines, Section 5.1/5.2 fixture) | ✓ (loaded and verified by `test_scenarios.py`, `test_cli.py`, `test_requirements_compliance.py`, CLI) |
| `simplified_warehouse_sim/scenarios/rolling_horizon_example.yaml` | ✓ | ✓ (63 lines, `LPP_i == 1` + `LPP_i > 1`, 3 steps) | ✓ (loaded and executed by `test_scenarios.py`, `test_cli.py`, `test_requirements_compliance.py`, CLI) |
| `simplified_warehouse_sim/scenarios/strict_deadline_example.yaml` | ✓ | ✓ (55 lines, `strict_deadline_mode: true`) | ✓ (loaded and executed by `test_scenarios.py`, `test_cli.py`, `test_requirements_compliance.py`, CLI) |
| `simplified_warehouse_sim/tests/test_scenarios.py` | ✓ | ✓ (742 lines, 15 tests) | ✓ (`15 passed` in pytest) |
| `simplified_warehouse_sim/tests/test_cli.py` | ✓ | ✓ (853 lines, 8 tests) | ✓ (`8 passed` in pytest) |
| `simplified_warehouse_sim/tests/test_orchestrator.py` | ✓ | ✓ (679 lines, 6 tests, subset export check) | ✓ (`6 passed` in pytest) |
| `simplified_warehouse_sim/tests/test_requirements_compliance.py` | ✓ | ✓ (1234 lines, 15 tests) | ✓ (`15 passed` in pytest) |
| `simplified_warehouse_sim/README.md` | ✓ | ✓ (139 lines, 0 stubs) | ✓ (all 4 example CLI invocations verified end-to-end) |

### Key Links
| From | To | Via | Status |
|------|----|-----|--------|
| `scenarios.py` | `schemas.py`, `preprocessing.py`, `schedule_verifier.py`, `solver_adapters.py` | `InboundPayload`, `OutboundPayload`, `enrich_inbound_payload`, `enrich_outbound_payload`, `DEFAULT_OBJECTIVE_TOL`, `DEFAULT_TIMEOUT_GRACE_SECONDS` | ✓ WIRED |
| `cli.py` | `scenarios.py`, `preprocessing.py`, `validation.py`, `schedule_verifier.py`, `solver_adapters.py`, `baseline_solver.py`, `orchestrator.py` | `load_scenario_file`, `validate_inbound_preflight`, `verify_outbound_schedule`, `CLISolverAdapter`, `StaticScheduleSolverAdapter`, `DeterministicBaselineSolverAdapter`, `RollingHorizonOrchestrator` | ✓ WIRED |
| `__main__.py`, `pyproject.toml` | `cli.py` | `simplified_warehouse_sim.cli:main` entry points | ✓ WIRED |
| `test_orchestrator.py` | `__init__.py` | `expected_all.issubset(set(sim.__all__))` (`6 passed`) | ✓ WIRED |
| `test_requirements_compliance.py` | `warehouse_solver_interface_requirements.md`, `scenarios/*.yaml`, `simplified-warehouse-sim` | Section-by-section assertions + live subprocess CLI runs (`15 passed`) | ✓ WIRED |

## Requirements & ADR Coverage
| ID | Description | Status | Evidence |
|----|-------------|--------|----------|
| `REQ-V4-08` | CLI runner and reference scenario fixtures (including exact Section 5.1/5.2 `SKU_A`/`SKU_B` payload) | ✓ SATISFIED | `scenarios.py`, `cli.py`, `__main__.py`, `pyproject.toml`, `scenarios/{section_5_example,rolling_horizon_example,strict_deadline_example}.yaml`, `test_scenarios.py`, `test_cli.py` |
| `REQ-V4-09` | Automated `pytest` suite proving compliance with every requirement and edge case in `warehouse_solver_interface_requirements.md`, plus documentation | ✓ SATISFIED | `test_requirements_compliance.py` (`15 passed`), full `simplified_warehouse_sim/tests` suite (`150 passed`), `README.md` |
| `ADR-V4-13` | 5 CLI subcommands exposed via `python -m simplified_warehouse_sim` and `simplified-warehouse-sim` | ✓ SATISFIED | Verified via `--help` and end-to-end execution across both entry points |
| `ADR-V4-14` | YAML-only scenario configuration files (`.yaml`/`.yml`) rejecting `.json` while preserving JSON at solver boundary | ✓ SATISFIED | Verified in `scenarios.py`, `test_scenarios.py`, `test_cli.py`, `test_requirements_compliance.py`, and direct CLI `.json` rejection |
| `ADR-V4-15` | Structured JSON CLI output and deterministic exit codes `0`–`4` | ✓ SATISFIED | Verified empirically across all 5 exit codes (`0`, `1`, `2`, `3`, `4`) |

## Empirical Verification Commands & Outputs

> **Environment note:** Because `.venv/` is listed in `.gitignore`, the git worktree checks out tracked source/tests/scenarios identically to the main repository (`diff -rq --exclude=.venv --exclude=__pycache__ --exclude=.pytest_cache --exclude=*.egg-info` against `/home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/simplified_warehouse_sim` returned empty at commit `5d801fb`), while the Python 3.13 virtual environment and installed console script reside at `/home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/simplified_warehouse_sim/.venv/bin/`. Commands below set `PYTHONPATH=.../simplified_warehouse_sim/src` so both `pytest` and child `simplified-warehouse-sim` processes execute directly against this worktree's code.

1. **Full pytest suite (`PYTHONPATH=.../simplified_warehouse_sim/src .../simplified_warehouse_sim/.venv/bin/pytest -c simplified_warehouse_sim/pyproject.toml simplified_warehouse_sim/tests -v`)**:
   - Result: Exit code `0`, `150 passed in 17.93s` (`0` failed, `0` skipped).
2. **Phase 4 targeted pytest suite (`test_scenarios.py`, `test_cli.py`, `test_orchestrator.py`, `test_requirements_compliance.py`)**:
   - Result: Exit code `0`, `44 passed in 14.45s` (`15 + 8 + 6 + 15 = 44`).
3. **Dual CLI entry point `--help` (`python -m simplified_warehouse_sim --help` & `simplified-warehouse-sim --help`)**:
   - Result: Both exited `0` and listed all 5 subcommands (`validate-inbound`, `verify-schedule`, `run-single-shot`, `run-rolling-horizon`, `baseline-optimizer`).
4. **CLI exit code `0` runs across all bundled YAML scenarios & README examples**:
   - `validate-inbound --scenario simplified_warehouse_sim/scenarios/section_5_example.yaml`: Exit `0`, `{"is_valid": true, "errors": [], "partial_pallet_zero_fixing": {}}`.
   - `verify-schedule --scenario simplified_warehouse_sim/scenarios/section_5_example.yaml`: Exit `0`, `"is_valid": true`, `"computed_objective_j": 2.75`, `"reported_objective_j": 1.54`, `"objective_matches": false`.
   - `run-single-shot --scenario simplified_warehouse_sim/scenarios/strict_deadline_example.yaml`: Exit `0`, `"executed_buckets": 4`, `"total_backlog_case_buckets": 0.0`, `"total_executed_objective_j": 1.72`.
   - `run-rolling-horizon --scenario simplified_warehouse_sim/scenarios/rolling_horizon_example.yaml --solver cli --solver-cmd ".../simplified-warehouse-sim baseline-optimizer"`: Exit `0`, `"total_steps": 3`, `"total_executed_buckets": 6`, `"total_backlog_case_buckets": 0.0`, `"total_executed_objective_j": 1.54`.
   - Relative `static_schedules` path (`sub/sched.json`) inside YAML scenario via `run-single-shot`: Exit `0`, `static-rel-rc: 0 valid: True`.
5. **CLI exit codes `1`, `2`, `3`, `4` direct checks**:
   - Exit `1` (usage error): `python -m simplified_warehouse_sim run-single-shot --bogus-flag` -> Exit `1`, `{"status": "error", "exit_code": 1, "error_type": "CLIUsageError", ...}` (confirming argparse default `2` is overridden).
   - Exit `1` (`.json` scenario rejection): `validate-inbound --scenario .../bad.json` -> Exit `1`, `ScenarioConfigError` (`Scenario files must use YAML format (.yaml or .yml per ADR-V4-14)`).
   - Exit `2` (pre-flight failure): `validate-inbound --inbound-json .../bad_pf.json` -> Exit `2`, `ERR_CONVEX_PENALTY`.
   - Exit `3` (schedule verification failure): `verify-schedule --scenario simplified_warehouse_sim/scenarios/section_5_example.yaml --enforce-objective-match` -> Exit `3`, `ERR_OBJECTIVE_MISMATCH` (`computed=2.75 vs reported=1.54`).
   - Exit `4` (solver failure): `run-single-shot --scenario .../section_5_example.yaml --solver cli --solver-cmd ".../python -c '... sys.exit(7)'"` -> Exit `4`, `SolverExecutionError`, `"returncode": 7`, `"stderr": "solver boom"`.
6. **Public package exports (`python -c "import simplified_warehouse_sim as sim; ..."`):**
   - Result: Exit `0`, `count: 63 unique: True`.
7. **Anti-pattern scan (`grep -rnE "TODO|FIXME|XXX|HACK|PLACEHOLDER|placeholder|NotImplementedError|coming soon" simplified_warehouse_sim/src simplified_warehouse_sim/tests simplified_warehouse_sim/scenarios simplified_warehouse_sim/README.md`)**:
   - Result: Exit `1` (no matches found).
8. **Scope isolation (`git diff --stat 823ec2b..HEAD -- warehouse_sim` & `git status -- warehouse_sim`)**:
   - Result: `git diff` empty (exit `0`), `git status` clean (`nothing to commit, working tree clean`).

## Anti-Patterns Found
None.

## Human Verification Needed
None (Phase 4 delivers headless CLI subcommands, YAML scenario fixtures, `README.md`, and automated `pytest` suites, all verified programmatically).

## Verdict
Phase 4 passed all 11/11 must-haves (`REQ-V4-08`, `REQ-V4-09`, `ADR-V4-13`, `ADR-V4-14`, `ADR-V4-15`) with zero gaps, zero regressions across the 150-test suite, and `./warehouse_sim` untouched.
