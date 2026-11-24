---
phase: 3
plan: 3
wave: 2
depends_on:
  - "01"
files_modified:
  - warehouse_sim/main.py
  - warehouse_sim/tests/test_repacking_export_cli.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "`warehouse_sim/main.py` supports `--export-yaml <PATH>` along with `--export-sim-time`, `--t-bucket-duration`, `--t-max`, `--safety-limit`, `--max-station-spread`, `--solver-strategy`, `--time-limit-seconds`, and `--strict-deadline-mode`."
    - "When `--export-yaml` is passed, `--duration 0` is allowed so users can export the initial $t = 0$ warehouse state without advancing the simulation clock, or run `--duration > 0` and export either the live end state or any historical replay timestamp via `--export-sim-time`."
    - "CLI-exported `.yaml` files are written cleanly to disk (creating parent directories if needed) and round-trip through `simplified_warehouse_sim` `load_scenario_file` / `enrich_and_validate_inbound` and `BaselineSolverAdapter`."
  artifacts:
    - "warehouse_sim/main.py updated with CLI export arguments and YAML file writing."
    - "warehouse_sim/tests/test_repacking_export_cli.py created with CLI live export, `t=0` export, historical replay (`--export-sim-time`) export, error exit code, and `simplified_warehouse_sim` solver round-trip tests."
  key_links:
    - "`warehouse_sim/main.py:main()` calls `sim_manager.export_repacking_optimization_yaml(...)` and writes the output to `Path(args.export_yaml)`."
    - "Plan 3.3 modifies `warehouse_sim/main.py` and `warehouse_sim/tests/test_repacking_export_cli.py`, which are strictly disjoint from Plan 3.2's `files_modified` (`runtime.py`, `routes.py`, `schemas.py`, `test_repacking_export_api.py`), allowing parallel Wave 2 execution."
---

# Plan 3.3: CLI Section 5.1 `.yaml` Export Flag & End-to-End `simplified_warehouse_sim` Round-Trip Verification

## Objective
Extend the `warehouse_sim` CLI (`warehouse_sim/main.py`) with `--export-yaml` and configurable Section 5.1 horizon/policy flags (supporting both `t = 0` immediate export with `--duration 0`, live post-run export, and historical replay export via `--export-sim-time`), and verify end-to-end CLI export and `simplified_warehouse_sim` scenario loading + baseline solver execution.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/phases/3/RESEARCH.md`
- `.gsd/phases/3/01-PLAN.md`
- `warehouse_sim/main.py`
- `simplified_warehouse_sim/src/simplified_warehouse_sim/scenarios.py`
- `simplified_warehouse_sim/src/simplified_warehouse_sim/solver/baseline_solver.py`

## Tasks

<task type="auto">
  <name>Extend `warehouse_sim/main.py` with `--export-yaml` and Section 5.1 export CLI options</name>
  <files>
    warehouse_sim/main.py
  </files>
  <action>
    Update `build_parser()` and `main()` in `warehouse_sim/main.py` to support exporting the Section 5.1 repacking optimization YAML file from the CLI at live `sim_time`, initial `t = 0` (`--duration 0`), or any historical replay timestamp (`--export-sim-time`).

    Steps:
    1. In `warehouse_sim/main.py:build_parser()`, add the following optional CLI arguments (preserving all existing arguments `--config`, `--speed`, `--duration`, `--db`, `--demo-multi-state` and their default values):
       - `--export-yaml`: `type=str, default=None`, path to write the Section 5.1 repacking optimization `.yaml` file.
       - `--export-sim-time`: `type=float, default=None`, optional point-in-time simulation timestamp in seconds to export (uses live `sim_time` when omitted).
       - `--t-bucket-duration`: `type=float, default=15.0`, planning bucket duration in minutes (default: `15.0`).
       - `--t-max`: `type=int, default=4`, number of discrete planning time buckets (default: `4`).
       - `--safety-limit`: `type=int, default=None`, optional Picking Reserve soft safety limit $S_{lim}$ override.
       - `--max-station-spread`: `type=int, default=None`, optional max active repacking station spread $Z_\Delta$ override.
       - `--solver-strategy`: `type=str, default="MILP"`, solver strategy metadata string (default: `"MILP"`).
       - `--time-limit-seconds`: `type=float, default=60.0`, solver execution timeout metadata in seconds (default: `60.0`).
       - `--strict-deadline-mode`: `action="store_true", default=False`, enable `strict_deadline_mode: true` in the exported policy block.
    2. In `warehouse_sim/main.py:main()`:
       - Update the `--duration` validation check:
         - When `args.export_yaml` is NOT provided, keep `if args.duration <= 0.0:` error and return `1`.
         - When `args.export_yaml` IS provided, allow `args.duration >= 0.0` (rejecting only `args.duration < 0.0` with return code `1`).
       - If `args.duration > 0.0`, advance the simulation (`metrics = sim_manager.step(args.duration)`), render telemetry, pause, and save checkpoint `"run_complete"` as before; if `args.duration == 0.0`, skip `sim_manager.step(...)` and inspect initial telemetry via `sim_manager.get_telemetry_snapshot()`.
       - If `args.export_yaml` is provided:
         - Call `sim_manager.export_repacking_optimization_yaml(sim_time=args.export_sim_time, t_bucket_duration=args.t_bucket_duration, t_max=args.t_max, safety_limit_s_lim=args.safety_limit, max_station_spread_z_delta=args.max_station_spread, solver_strategy=args.solver_strategy, time_limit_seconds=args.time_limit_seconds, strict_deadline_mode=args.strict_deadline_mode)` inside a `try ... except (ValueError, DomainError) as exc:` block (printing `[red]Error exporting YAML: ...[/red]` and returning `1` on validation failure).
         - Resolve `export_path = Path(args.export_yaml).resolve()`, create `export_path.parent.mkdir(parents=True, exist_ok=True)`, and write `yaml_content` with UTF-8 encoding.
         - Print confirmation message with the output file path and return `0`.

    AVOID: Breaking existing CLI invocation signatures or requiring `--duration > 0` when `--export-yaml` is used to snapshot `t = 0`.
    USE: Clean error handling returning exit code `1` on invalid export flags (such as negative `--export-sim-time`, `--t-max 0`, or invalid `--safety-limit`).
  </action>
  <verify>
    warehouse_sim/.venv/bin/python -m warehouse_sim.main --help
  </verify>
  <done>
    `warehouse_sim/main.py` exposes `--export-yaml` and all Section 5.1 export flags, supports `--duration 0` when exporting, and writes the YAML output file cleanly.
  </done>
</task>

<task type="auto">
  <name>Create CLI export and `simplified_warehouse_sim` solver round-trip test suite (`test_repacking_export_cli.py`)</name>
  <files>
    warehouse_sim/tests/test_repacking_export_cli.py
  </files>
  <action>
    Create `warehouse_sim/tests/test_repacking_export_cli.py` testing `warehouse_sim.main.main()` with `--export-yaml` across initial `t = 0`, live post-step, historical replay (`--export-sim-time`), invalid flag handling, and full round-trip execution in `simplified_warehouse_sim`.

    Steps:
    1. Write test `test_cli_export_at_genesis_duration_zero(tmp_path)`:
       - Run `exit_code = main(["--config", "warehouse_sim/config/default_warehouse.yaml", "--db", f"sqlite:///{tmp_path / 'cli_t0.db'}", "--duration", "0", "--export-yaml", str(out_yaml), "--t-bucket-duration", "15", "--t-max", "4"])`.
       - Assert `exit_code == 0` and `out_yaml.is_file()`.
       - Load `scenario = load_scenario_file(out_yaml)` from `simplified_warehouse_sim`, run `preflight = validate_inbound_preflight(scenario.inbound)`, and assert `preflight.is_valid is True`.
    2. Write test `test_cli_export_live_and_replay_and_simplified_sim_execution(tmp_path)`:
       - Run `main(...)` with `--duration 600`, `--export-yaml`, `--t-bucket-duration 15`, `--t-max 4`, `--safety-limit 250`, `--max-station-spread 2`, `--solver-strategy BASELINE`.
       - Assert `exit_code == 0`, load `scenario = load_scenario_file(out_yaml)`, and execute `simplified_warehouse_sim`'s `run_single_shot(scenario.inbound, BaselineSolverAdapter())` (or `BaselineSolverAdapter().solve(scenario.inbound)`) plus `verify_outbound_schedule(scenario.inbound, outbound)` to prove the exported YAML is directly solvable and verifiable by `simplified_warehouse_sim`!
       - Also run `main(...)` with `--duration 600 --export-sim-time 120.0 --export-yaml <replay_yaml>` and verify `replay_yaml` loads cleanly via `load_scenario_file(replay_yaml)` with `t120s` in `run_metadata.run_id`.
    3. Write test `test_cli_export_invalid_arguments_return_nonzero(tmp_path)`:
       - Verify `main(["--config", "warehouse_sim/config/default_warehouse.yaml", "--db", "sqlite:///:memory:", "--duration", "0", "--export-yaml", str(tmp_path / "bad.yaml"), "--t-max", "0"])` returns `1`.
       - Verify `main(["--config", "warehouse_sim/config/default_warehouse.yaml", "--db", "sqlite:///:memory:", "--duration", "0", "--export-yaml", str(tmp_path / "bad2.yaml"), "--export-sim-time", "-10"])` returns `1`.

    AVOID: Using the default `--db` path (`warehouse_sim/data/warehouse_sim.db` or `warehouse_sim/src/data/warehouse_sim.db`); always pass an isolated `tmp_path` SQLite DB or `sqlite:///:memory:` in every CLI test call.
    USE: `load_scenario_file`, `BaselineSolverAdapter`, and `verify_outbound_schedule` from `simplified_warehouse_sim` to prove full end-to-end solver contract compatibility.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_repacking_export_cli.py -v
  </verify>
  <done>
    All tests in `warehouse_sim/tests/test_repacking_export_cli.py` pass, proving CLI export at `t=0`, live post-step, and historical replay timestamps and confirming end-to-end execution with `simplified_warehouse_sim`.
  </done>
</task>

## Must-Haves
- [ ] `warehouse_sim/main.py` supports `--export-yaml` and Section 5.1 export flags (`--export-sim-time`, `--t-bucket-duration`, `--t-max`, `--safety-limit`, `--max-station-spread`, `--solver-strategy`, `--time-limit-seconds`, `--strict-deadline-mode`).
- [ ] CLI-exported YAML files load directly via `simplified_warehouse_sim.load_scenario_file` and solve cleanly with `BaselineSolverAdapter` + `verify_outbound_schedule`.
- [ ] Invalid CLI export parameters exit cleanly with code `1`.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] Zero regressions in CLI or backend test suites
