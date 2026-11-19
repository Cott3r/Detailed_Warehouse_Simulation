---
phase: 4
plan: 2
wave: 2
depends_on:
  - "1"
files_modified:
  - simplified_warehouse_sim/src/simplified_warehouse_sim/cli.py
  - simplified_warehouse_sim/src/simplified_warehouse_sim/__main__.py
  - simplified_warehouse_sim/pyproject.toml
  - simplified_warehouse_sim/src/simplified_warehouse_sim/__init__.py
  - simplified_warehouse_sim/tests/test_orchestrator.py
  - simplified_warehouse_sim/tests/test_cli.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "Both `python -m simplified_warehouse_sim` and `./simplified_warehouse_sim/.venv/bin/simplified-warehouse-sim` expose all 5 subcommands: validate-inbound, verify-schedule, run-single-shot, run-rolling-horizon, and baseline-optimizer (ADR-V4-13)"
    - "CLI commands emit structured JSON results to stdout (or --output <path>) and return deterministic exit codes: 0 success, 1 CLI usage/file/YAML/scenario error, 2 PreFlightValidationError, 3 ScheduleVerificationError, 4 SolverExecutionError (ADR-V4-15)"
    - "baseline-optimizer reads Section 5.1 InboundPayload JSON from stdin and writes Section 5.2 OutboundPayload JSON to stdout so CLISolverAdapter can invoke `simplified-warehouse-sim baseline-optimizer` as a real external CLI solver"
    - "All Phase 4 public symbols export cleanly from simplified_warehouse_sim.__all__ without breaking existing Phase 1-3 export checks"
  artifacts:
    - "simplified_warehouse_sim/src/simplified_warehouse_sim/cli.py exists"
    - "simplified_warehouse_sim/src/simplified_warehouse_sim/__main__.py exists"
    - "simplified_warehouse_sim/pyproject.toml defines [project.scripts] simplified-warehouse-sim"
    - "simplified_warehouse_sim/.venv/bin/simplified-warehouse-sim exists and executes"
    - "simplified_warehouse_sim/tests/test_cli.py exists and passes"
  key_links:
    - "cli.py connects scenarios.py (load_scenario_file), preprocessing.py, validation.py, schedule_verifier.py, solver_adapters.py (CLISolverAdapter, StaticScheduleSolverAdapter), baseline_solver.py, and orchestrator.py"
    - "test_orchestrator.py uses subset export checking (matching test_simulator.py) so Phase 4 exports in __init__.py pass cleanly"
---

# Plan 4.2: CLI Runner, Dual Entry Points, Console Script & Package Exports

## Objective
Implement the user-facing CLI runner (`cli.py` and `__main__.py`) with all 5 subcommands (`validate-inbound`, `verify-schedule`, `run-single-shot`, `run-rolling-horizon`, `baseline-optimizer`), add `[project.scripts]` to `pyproject.toml`, export Phase 4 public symbols in `__init__.py` (updating `test_orchestrator.py` export compatibility), reinstall the editable package in `./simplified_warehouse_sim/.venv`, and verify every subcommand and exit code in `tests/test_cli.py` (`REQ-V4-08`, `ADR-V4-13`, `ADR-V4-15`).

Purpose: Provide deterministic CLI workflows for validation, verification, single-shot/rolling-horizon execution, and external `stdin`/`stdout` solver piping.
Output: `cli.py`, `__main__.py`, updated `pyproject.toml`, updated `__init__.py`, updated `test_orchestrator.py`, installed `simplified-warehouse-sim` script, and `tests/test_cli.py`.

## Context
Load these files for context:
- .gsd/SPEC.md
- .gsd/DECISIONS.md
- warehouse_solver_interface_requirements.md
- simplified_warehouse_sim/pyproject.toml
- simplified_warehouse_sim/src/simplified_warehouse_sim/__init__.py
- simplified_warehouse_sim/src/simplified_warehouse_sim/scenarios.py
- simplified_warehouse_sim/src/simplified_warehouse_sim/solver_adapters.py
- simplified_warehouse_sim/src/simplified_warehouse_sim/baseline_solver.py
- simplified_warehouse_sim/src/simplified_warehouse_sim/orchestrator.py
- simplified_warehouse_sim/tests/test_orchestrator.py

## Tasks

<task type="auto">
  <name>Implement CLI runner (cli.py) and module entry point (__main__.py)</name>
  <files>
    simplified_warehouse_sim/src/simplified_warehouse_sim/cli.py
    simplified_warehouse_sim/src/simplified_warehouse_sim/__main__.py
  </files>
  <action>
    Create `simplified_warehouse_sim/src/simplified_warehouse_sim/cli.py` and `simplified_warehouse_sim/src/simplified_warehouse_sim/__main__.py`.

    Steps:
    1. Define deterministic exit code constants (`ADR-V4-15`):
       - `EXIT_SUCCESS: int = 0`
       - `EXIT_CONFIG_OR_USAGE_ERROR: int = 1`
       - `EXIT_PREFLIGHT_ERROR: int = 2`
       - `EXIT_VERIFICATION_ERROR: int = 3`
       - `EXIT_SOLVER_ERROR: int = 4`
    2. Override `argparse.ArgumentParser` in `_WarehouseArgumentParser`:
       - Override `error(self, message: str) -> NoReturn` to raise `_CLIUsageError(message)` instead of `argparse`'s default exit code `2`! That guarantees CLI usage errors return `EXIT_CONFIG_OR_USAGE_ERROR (1)` rather than colliding with `EXIT_PREFLIGHT_ERROR (2)`, while keeping `--help` exiting `0`.
    3. Implement shared JSON IO & solver construction helpers:
       - `_write_json_output(payload_text: str, output_path: Path | None) -> None`: if `output_path` is provided, create parent dirs if needed and write UTF-8 text (with trailing newline); else write to `sys.stdout`.
       - `_emit_error_json(exit_code: int, error_type: str, message: str, *, output_path: Path | None = None, details: Mapping[str, Any] | None = None, to_stderr: bool = False) -> int`: emit structured JSON error object `{"status": "error", "exit_code": exit_code, "error_type": error_type, "message": message, ...}` to `sys.stderr` (when `to_stderr=True`, e.g., for `baseline-optimizer` or CLI usage errors) or `--output`/`sys.stdout` (for simulation/validation errors), and return `exit_code`.
       - `_load_json_file(path: Path, label: str) -> Any`: read UTF-8 JSON and wrap `OSError`/`json.JSONDecodeError` cleanly so `main()` exits `1`.
       - `_build_solver_adapter(...) -> SolverAdapter`: resolve `--solver` (`cli|baseline|static`), `--solver-cmd` (parsed with `shlex.split`), `--outbound-json`, `--sync-run-id`, `--timeout-seconds`, `--auto-enrich-outbound` against optional `ScenarioConfig` settings, constructing `CLISolverAdapter`, `DeterministicBaselineSolverAdapter`, or `StaticScheduleSolverAdapter`. When resolved kind is `"static"`, select schedule source in order: `--outbound-json` > `scenario.solver.static_schedules` > `scenario.reference_outbound` (else raise `ScenarioConfigError` -> exit `1`). Validate numeric CLI overrides (`--time-limit > 0` via `InboundRunMetadata.model_validate`, `--timeout-seconds > 0`, `--objective-tol >= 0`, `--float-tol >= 0`, positive ints for `--execution-buckets`/`--steps`/`--total-buckets`) rather than unvalidated `model_copy`.
    4. Implement all 5 subcommands (`ADR-V4-13`):
       - `validate-inbound`:
         - Mutually exclusive required group: `--scenario <path.yaml>` | `--inbound-json <path.json>`.
         - `--enrich` / `--no-enrich` (`argparse.BooleanOptionalAction`, default `True`).
         - `--emit-inbound <path.json>` (optional path to dump enriched/validated `InboundPayload` JSON).
         - `--include-inbound` (`action="store_true"`).
         - `--output <path.json>`.
         - Runs `enrich_inbound_payload` (if enriching) + `validate_inbound_preflight`. Emits `PreFlightValidationResult` JSON (or `{"preflight": ..., "inbound": ...}` if `--include-inbound`). Exits `0` if `is_valid` else `2`.
       - `verify-schedule`:
         - `--scenario <path.yaml>` OR (`--inbound-json <path.json>` + `--outbound-json <path.json>`), allowing `--outbound-json` to override `scenario.reference_outbound` when `--scenario` is passed, and rejecting `--scenario` + `--inbound-json` together or missing outbound schedule.
         - `--enrich-inbound` / `--no-enrich-inbound` (`BooleanOptionalAction`, default `True`).
         - `--enrich-outbound` / `--no-enrich-outbound` (`BooleanOptionalAction`, default `True`).
         - `--enforce-objective-match` (`action="store_true"`).
         - `--objective-tol <float>` (default `DEFAULT_OBJECTIVE_TOL`).
         - `--float-tol <float>` (default `CONSTRAINT_FLOAT_TOL`).
         - `--output <path.json>`.
         - Runs `verify_outbound_schedule` and emits `OutboundVerificationResult` JSON. Exits `0` on valid, `2` if `not result.preflight_result.is_valid`, else `3`.
       - `run-single-shot`:
         - Mutually exclusive required group: `--scenario <path.yaml>` | `--inbound-json <path.json>`.
         - Solver & run flags: `--solver {cli,baseline,static}`, `--solver-cmd <str>`, `--outbound-json <path.json>`, `--sync-run-id`, `--time-limit <float>`, `--timeout-seconds <float>`, `--auto-enrich-outbound/--no-auto-enrich-outbound` (`default=None`), `--enforce-objective-match/--no-enforce-objective-match` (`default=None`), `--objective-tol <float>` (`default=None`), `--output <path.json>`.
         - Runs `RollingHorizonOrchestrator.run_single_shot`, emits `SingleShotRunResult` JSON (`model_dump_json(indent=2)`), exits `0`, or `2` (`PreFlightValidationError`), `3` (`ScheduleVerificationError`), `4` (`SolverExecutionError`), `1` (config/usage/file/schema error).
       - `run-rolling-horizon`:
         - Required `--scenario <path.yaml>`.
         - Rolling overrides: `--execution-buckets <int>`, mutually exclusive `--steps <int>` | `--total-buckets <int>` (if `--steps` is passed, clear scenario `total_buckets`; if `--total-buckets` is passed, clear scenario `num_steps`; if `scenario.rolling_horizon` is `None`, require `--execution-buckets` and one of `--steps`/`--total-buckets` or exit `1`), `--zero-pad-future-demand/--no-zero-pad-future-demand` (`default=None`).
         - Same solver/objective/output flags as `run-single-shot`.
         - Runs `RollingHorizonOrchestrator.run_rolling_horizon`, emits `RollingHorizonRunResult.model_dump_json(indent=2)` (preserving exact Pydantic round-trip keys `steps`, `payload_pairs`, `trajectory`, `kpis`, `final_state`, `total_steps`, `total_executed_buckets`), exits `0`, or `2`/`3`/`4`/`1`.
       - `baseline-optimizer`:
         - Reads Section 5.1 `InboundPayload` JSON from `sys.stdin` (or optional `--input <path.json>`).
         - `--enrich-inbound/--no-enrich-inbound` (`default=True`).
         - `--raw-outbound` (`action="store_true"`): strips the 4 derived `item_schedules` fields (`total_pallets_retrieved`, `cumulative_cases_cr`, `cumulative_workload_cw`, `net_stock_ns`) before serializing so callers can exercise compact Section 5.2 wire responses with `CLISolverAdapter(auto_enrich_outbound=...)`.
         - `--status <str>` (`default="FEASIBLE"`).
         - `--output <path.json>` (defaults to `sys.stdout`).
         - Runs `DeterministicBaselineSolverAdapter(status=args.status).solve(...)`. Writes `OutboundPayload` JSON to `stdout` (or `--output`), exits `0`. On error (`1`/`2`/`4`), writes diagnostic JSON to `sys.stderr` (never polluting `stdout`!).
    5. Create `simplified_warehouse_sim/src/simplified_warehouse_sim/__main__.py` invoking `raise SystemExit(main())`.

    AVOID: Letting `argparse` emit exit code `2` on invalid CLI arguments (would collide with `EXIT_PREFLIGHT_ERROR = 2`).
    AVOID: Writing error text to `stdout` in `baseline-optimizer` on failure (`CLISolverAdapter` expects `stdout` to contain valid Outbound JSON on success and reads `stderr` on failure).
    USE: `model_dump_json(indent=2)` on `PreFlightValidationResult`, `OutboundVerificationResult`, `SingleShotRunResult`, `RollingHorizonRunResult`, and `OutboundPayload` so every CLI output round-trips back into Pydantic v2 models cleanly.
  </action>
  <verify>
    ./simplified_warehouse_sim/.venv/bin/python -m simplified_warehouse_sim --help
  </verify>
  <done>
    `cli.py` and `__main__.py` implement all 5 subcommands with deterministic exit codes `0..4` and JSON output.
  </done>
</task>

<task type="auto">
  <name>Add console script entry point, export Phase 4 public symbols, update test_orchestrator.py, and reinstall editable package</name>
  <files>
    simplified_warehouse_sim/pyproject.toml
    simplified_warehouse_sim/src/simplified_warehouse_sim/__init__.py
    simplified_warehouse_sim/tests/test_orchestrator.py
  </files>
  <action>
    Wire the console script entry point, export Phase 4 symbols in `__init__.py`, keep `test_orchestrator.py` forward-compatible, and reinstall the editable package inside `./simplified_warehouse_sim/.venv`.

    Steps:
    1. Update `simplified_warehouse_sim/pyproject.toml` to add:
       ```toml
       [project.scripts]
       simplified-warehouse-sim = "simplified_warehouse_sim.cli:main"
       ```
    2. Update `simplified_warehouse_sim/src/simplified_warehouse_sim/__init__.py` to import and export in `__all__`:
       - From `.scenarios`: `ALLOWED_YAML_EXTENSIONS`, `ScenarioConfigError`, `ScenarioSolverConfig`, `RollingHorizonScenarioConfig`, `ScenarioConfig`, `load_scenario_dict`, `load_scenario_yaml`, `load_scenario_file`
       - From `.cli`: `EXIT_SUCCESS`, `EXIT_CONFIG_OR_USAGE_ERROR`, `EXIT_PREFLIGHT_ERROR`, `EXIT_VERIFICATION_ERROR`, `EXIT_SOLVER_ERROR`, `cli_main` (imported as `main as cli_main` so it doesn't shadow).
    3. Update `simplified_warehouse_sim/tests/test_orchestrator.py` lines 217-219 (`test_phase_1_2_and_3_public_exports_complete`): change `assert set(sim.__all__) == expected_all` and `assert len(sim.__all__) == 49` to `assert expected_all.issubset(set(sim.__all__))` and `assert len(sim.__all__) == len(set(sim.__all__))` (matching `test_simulator.py`).
    4. Run `./simplified_warehouse_sim/.venv/bin/pip install --no-deps --no-build-isolation -e ./simplified_warehouse_sim` so `./simplified_warehouse_sim/.venv/bin/simplified-warehouse-sim` is installed in `.venv/bin/`.

    AVOID: Modifying `./warehouse_sim` or installing packages outside `./simplified_warehouse_sim/.venv` (`ADR-V4-06`).
    USE: `--no-deps --no-build-isolation` with `pip install -e ./simplified_warehouse_sim` so no network access or external package mutation occurs.
  </action>
  <verify>
    ./simplified_warehouse_sim/.venv/bin/simplified-warehouse-sim --help
  </verify>
  <done>
    `simplified-warehouse-sim` console script executes from `./simplified_warehouse_sim/.venv/bin/simplified-warehouse-sim`, `__init__.py` exports all Phase 1–4 symbols cleanly, and `test_orchestrator.py` remains green.
  </done>
</task>

<task type="auto">
  <name>Write CLI end-to-end tests across all 5 subcommands and exit codes in tests/test_cli.py</name>
  <files>
    simplified_warehouse_sim/tests/test_cli.py
  </files>
  <action>
    Create `simplified_warehouse_sim/tests/test_cli.py` thoroughly testing both `python -m simplified_warehouse_sim` and `./simplified_warehouse_sim/.venv/bin/simplified-warehouse-sim` (as well as in-process `cli.main`) across all 5 subcommands and exit codes `0..4`.

    Steps:
    1. Test `validate-inbound`:
       - `--scenario simplified_warehouse_sim/scenarios/section_5_example.yaml` -> exit `0`, valid `PreFlightValidationResult` JSON on stdout; test `--emit-inbound` + `--include-inbound` + `--output`.
       - `--inbound-json` with raw Section 5.1 JSON (with `--enrich` -> exit `0`; with `--no-enrich` -> exit `1`).
       - Invalid pre-flight scenario/JSON (e.g., non-divisible `CPP/CPL` or infeasible `strict_deadline_mode: true`) -> exit `2` with `PreFlightValidationResult` JSON listing canonical error code.
       - `.json` file passed to `--scenario` -> exit `1`.
    2. Test `verify-schedule`:
       - `--scenario simplified_warehouse_sim/scenarios/section_5_example.yaml` -> exit `0`, `OutboundVerificationResult` JSON with `computed_objective_j == 2.75`, `reported_objective_j == 1.54`.
       - Same scenario with `--enforce-objective-match` -> exit `3` (`ERR_OBJECTIVE_MISMATCH`).
       - `--inbound-json` + `--outbound-json` with physical violation (e.g., literal `theta1` `24/18/18`) -> exit `3`, and with pre-flight invalid inbound -> exit `2`.
       - `--scenario` with no `reference_outbound` and no `--outbound-json` -> exit `1`.
    3. Test `run-single-shot`:
       - `--scenario section_5_example.yaml` (static default) -> exit `0`, `SingleShotRunResult` JSON round-tripping cleanly.
       - `--scenario strict_deadline_example.yaml` -> exit `0`, zero backlog, `enforce_objective_match` verified.
       - `--scenario section_5_example.yaml --solver cli --solver-cmd "<venv>/simplified-warehouse-sim baseline-optimizer"` -> exit `0` over real external subprocess!
       - `--solver cli` with failing command -> exit `4`; schedule verification mismatch -> exit `3`; pre-flight failure -> exit `2`; bad CLI flags -> exit `1` (explicitly verifying exit code is `1`, NOT argparse's default `2`!).
    4. Test `run-rolling-horizon`:
       - `--scenario rolling_horizon_example.yaml` -> exit `0`, `RollingHorizonRunResult` JSON with `total_steps == 3`, `total_executed_buckets == 6`, and `SKU_SINGLE_LAYER` having `P_part == 0` / `N_part == 0`.
       - `--scenario rolling_horizon_example.yaml --solver cli --solver-cmd "<venv>/simplified-warehouse-sim baseline-optimizer"` -> exit `0` matching baseline trajectory!
       - `--steps`, `--execution-buckets`, `--zero-pad-future-demand`, and `--output` overrides work cleanly.
    5. Test `baseline-optimizer`:
       - Pipe raw Section 5.1 JSON to `stdin` -> exit `0`, emits valid `OutboundPayload` JSON on `stdout` (`--status OPTIMAL`).
       - `--raw-outbound` strips derived `item_schedules` fields so `CLISolverAdapter(..., auto_enrich_outbound=True)` accepts it and `CLISolverAdapter(..., auto_enrich_outbound=False)` rejects it (`ADR-V4-11`).
       - Invalid JSON -> exit `1`; pre-flight invalid inbound -> exit `2`; strict-deadline station-infeasible inbound -> exit `4` (writing errors to `stderr`, empty `stdout`).
    6. Verify Phase 4 exports exist in `simplified_warehouse_sim.__all__` and no duplicates exist.

    AVOID: Using brittle relative paths without `Path(__file__).resolve()` or `sys.executable` / `Path(sys.executable).parent / "simplified-warehouse-sim"`.
    USE: `./simplified_warehouse_sim/.venv/bin/pytest simplified_warehouse_sim/tests/test_cli.py -v` to prove every CLI path passes.
  </action>
  <verify>
    ./simplified_warehouse_sim/.venv/bin/pytest simplified_warehouse_sim/tests/test_cli.py -v
  </verify>
  <done>
    All CLI subcommands, dual entry points, `stdin`/`stdout` solver piping, and exit codes `0..4` pass in `tests/test_cli.py`.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `simplified-warehouse-sim` and `python -m simplified_warehouse_sim` expose `validate-inbound`, `verify-schedule`, `run-single-shot`, `run-rolling-horizon`, and `baseline-optimizer`
- [ ] CLI exit codes `0`, `1`, `2`, `3`, `4` behave deterministically (including exit `1` for CLI usage errors)
- [ ] `baseline-optimizer` works end-to-end as an external CLI solver with `CLISolverAdapter`
- [ ] `tests/test_cli.py` and `tests/test_orchestrator.py` pass via `./simplified_warehouse_sim/.venv/bin/pytest`
