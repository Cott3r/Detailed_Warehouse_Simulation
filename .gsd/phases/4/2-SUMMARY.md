---
phase: 4
plan: 2
completed_at: 2026-11-19T11:43:00+01:00
duration_minutes: 6
---

# Summary: Plan 4.2 — CLI Runner, Dual Entry Points, Console Script & Package Exports

## Results
- 3 tasks completed
- All verifications passed (`8/8` in `test_cli.py`, `6/6` in `test_orchestrator.py`, `135/135` across `simplified_warehouse_sim/tests`)

## Tasks Completed
| Task | Description | Commit | Status |
|------|-------------|--------|--------|
| 1 | Implement CLI runner (`cli.py`) and module entry point (`__main__.py`) | `b9c92c2` | ✅ |
| 2 | Add console script entry point, export Phase 4 public symbols, update `test_orchestrator.py`, and reinstall editable package | `79cc0d0` | ✅ |
| 3 | Write CLI end-to-end tests across all 5 subcommands and exit codes in `tests/test_cli.py` | `6420066` | ✅ |

## Deviations Applied
None — executed as planned.

## Files Changed
- `simplified_warehouse_sim/src/simplified_warehouse_sim/cli.py` — Implemented `_WarehouseArgumentParser` (mapping CLI usage errors to exit `1` instead of `argparse`'s default `2`), deterministic exit code constants (`EXIT_SUCCESS=0`, `EXIT_CONFIG_OR_USAGE_ERROR=1`, `EXIT_PREFLIGHT_ERROR=2`, `EXIT_VERIFICATION_ERROR=3`, `EXIT_SOLVER_ERROR=4`), structured JSON output/error emission, validated numeric overrides, solver adapter construction (`cli`, `baseline`, `static`), and all 5 subcommands (`validate-inbound`, `verify-schedule`, `run-single-shot`, `run-rolling-horizon`, `baseline-optimizer`).
- `simplified_warehouse_sim/src/simplified_warehouse_sim/__main__.py` — Added `python -m simplified_warehouse_sim` entry point invoking `cli.main()`.
- `simplified_warehouse_sim/pyproject.toml` — Added `[project.scripts]` defining `simplified-warehouse-sim = "simplified_warehouse_sim.cli:main"` and reinstalled editable package in `./simplified_warehouse_sim/.venv`.
- `simplified_warehouse_sim/src/simplified_warehouse_sim/__init__.py` — Exported all Phase 4 scenario and CLI symbols (`ALLOWED_YAML_EXTENSIONS`, `ScenarioConfigError`, `ScenarioSolverConfig`, `RollingHorizonScenarioConfig`, `ScenarioConfig`, `load_scenario_dict`, `load_scenario_yaml`, `load_scenario_file`, `EXIT_SUCCESS`, `EXIT_CONFIG_OR_USAGE_ERROR`, `EXIT_PREFLIGHT_ERROR`, `EXIT_VERIFICATION_ERROR`, `EXIT_SOLVER_ERROR`, `cli_main`) in `__all__`.
- `simplified_warehouse_sim/tests/test_orchestrator.py` — Updated `test_phase_1_2_and_3_public_exports_complete` to assert `expected_all.issubset(set(sim.__all__))` and unique `__all__` entries (matching `test_simulator.py`) so Phase 4 exports pass cleanly.
- `simplified_warehouse_sim/tests/test_cli.py` — Added 8 end-to-end tests verifying both `python -m simplified_warehouse_sim` and `./simplified_warehouse_sim/.venv/bin/simplified-warehouse-sim`, in-process `cli_main`, all 5 subcommands, `--raw-outbound` with `CLISolverAdapter`, real external subprocess solving, and exit codes `0..4`.

## Verification
- `./simplified_warehouse_sim/.venv/bin/python -m simplified_warehouse_sim --help`: ✅ Passed (exit `0`, all 5 subcommands listed)
- `./simplified_warehouse_sim/.venv/bin/pip install --no-deps --no-build-isolation -e ./simplified_warehouse_sim`: ✅ Passed (`Successfully installed simplified-warehouse-sim-0.1.0`)
- `./simplified_warehouse_sim/.venv/bin/simplified-warehouse-sim --help`: ✅ Passed (exit `0`, all 5 subcommands listed)
- `./simplified_warehouse_sim/.venv/bin/pytest simplified_warehouse_sim/tests/test_orchestrator.py -v`: ✅ Passed (`6 passed in 0.96s`)
- `./simplified_warehouse_sim/.venv/bin/pytest simplified_warehouse_sim/tests/test_cli.py -v`: ✅ Passed (`8 passed in 8.54s`)
- `./simplified_warehouse_sim/.venv/bin/pytest simplified_warehouse_sim/tests -v`: ✅ Passed (`135 passed in 10.51s`)
