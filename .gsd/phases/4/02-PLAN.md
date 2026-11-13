---
phase: 4
plan: "02"
wave: 2
depends_on: ["01"]
files_modified:
  - warehouse_sim/main.py
  - warehouse_sim/tests/test_cli.py
autonomous: true
gap_closure: false
must_haves:
  truths:
    - "main.py CLI supports --config, --speed, --duration, --db, and --demo-multi-state flags"
    - "main.py registers SIGINT and SIGTERM handlers that pause simulation and save a shutdown checkpoint before exiting"
    - "Normal CLI execution prints a rich telemetry summary table with simulation overview, picking reserve, stations, queues, and SLA"
    - "main.py --demo-multi-state executes the 5-step multi-profile verification sequence, verifying bit-for-bit state_digest matches across rewind and genesis restart"
  artifacts:
    - warehouse_sim/main.py
    - warehouse_sim/tests/test_cli.py
  key_links:
    - "main.py imports SimulationManager from warehouse_sim.src.services.sim_service"
    - "main.py formats telemetry using rich.console.Console and rich.table.Table"
---

# Plan 4.02: Command-Line Interface (`main.py`) & Multi-State CLI Verification

## Objective
Implement the executable CLI runner in `warehouse_sim/main.py` supporting standard command-line arguments (`--config`, `--speed`, `--duration`, `--db`, `--demo-multi-state`), graceful `SIGINT`/`SIGTERM` pause-and-save shutdown handlers, formatted terminal reporting with `rich` tables, and the automated 5-step `--demo-multi-state` verification workflow that proves multi-profile SQLite isolation, arbitrary timestamp rewind, and genesis restart determinism. Validate all CLI arguments, signal shutdowns, and demo workflows via integration tests in `warehouse_sim/tests/test_cli.py`.

## Context
Load these files for context:
- .gsd/SPEC.md (Goals 1-4 and Success Criteria 31-35)
- .gsd/DECISIONS.md (ADR-06 and Phase 4 Decisions 4 & 5)
- .gsd/phases/4/RESEARCH.md
- Documentation/05_Service_Layer_and_CLI.md (Section 3 CLI Runner Contract & Workflow)
- warehouse_sim/src/services/sim_service.py
- warehouse_sim/config/default_warehouse.yaml
- warehouse_sim/config/high_throughput_warehouse.yaml

## Tasks

<task type="auto">
  <name>Implement CLI runner with rich tables, signal handlers, and demo-multi-state workflow in main.py</name>
  <files>
    warehouse_sim/main.py
  </files>
  <action>
    1. Create `warehouse_sim/main.py`.
    2. Configure CLI argument parser via `argparse.ArgumentParser`:
       - `--config`: Path to YAML configuration file (default: `"warehouse_sim/config/default_warehouse.yaml"`).
       - `--speed`: Clock speed multiplier float between `0.1` and `10000.0` (default: `10000.0`).
       - `--duration`: Simulated duration in seconds to run (default: `7200.0`).
       - `--db`: SQLite database file path or URL (default: `"warehouse_sim/data/warehouse_sim.db"`).
       - `--demo-multi-state`: Boolean flag (`action="store_true"`) to execute the automated multi-profile verification sequence.
    3. Implement terminal reporting using `rich.console.Console` and `rich.table.Table`:
       - Function `render_telemetry_table(metrics: WarehouseMetricsSnapshot, console: Optional[Console] = None) -> None`:
         - Prints a styled `rich.table.Table(title="Warehouse Simulation Telemetry Summary", box=box.ROUNDED)`.
         - Table Columns: `Metric Category`, `Property`, `Value`.
         - Sections:
           - **Simulation Overview:** Profile Name, State Name, Simulated Time (`sim_time_formatted` and `sim_time_s`), Speed Multiplier, Run Status, Hours of Supply, State Digest (SHA-256 short/full).
           - **Storage Buffers:** High Bay Pallets (`high_bay_pallets_count`), Shipping Buffer Pallets (`shipping_buffer_pallets_count`), Picking Reserve Trays (`current_trays` / `max_trays`), Inbound Reserved Trays, Picking Reserve Utilization %, Distinct SKUs in Reserve.
           - **Repacking & Picking Stations:** Repacking Robot (total, busy, idle, util %), Repacking Worker (total, busy, idle, util %), Picking Robot (total, busy, idle, util %).
           - **Order Queues & SLA:** RPO Counts (planned, released, in_progress, completed, blocked), PIO Counts (planned, released, in_progress, completed, blocked), TPO Counts (planned, released, in_progress, completed), SLA On-Time % (`sla_on_time_pct`).
    4. Implement graceful signal handling for `SIGINT` and `SIGTERM`:
       - Define signal handler function `handle_shutdown(signum, frame, sim_manager, console)`.
       - When triggered:
         - Print a warning message to the console (e.g. `"[yellow]Shutdown signal received. Pausing simulation and saving checkpoint...[/yellow]"`).
         - Invoke `sim_manager.pause()`.
         - Invoke `sim_manager.save_state("shutdown_checkpoint")`.
         - Print confirmation of saved checkpoint.
         - Exit cleanly with code `0`.
    5. Implement normal CLI execution flow:
       - Instantiate `sim_manager = SimulationManager(db_url=args.db)`.
       - Resolve config path (handling CWD differences relative to project root).
       - Call `config = sim_manager.load_config(config_path)`.
       - Call `state_dto = sim_manager.create_state(config.profile_name, f"cli_run_{int(time.time())}")`.
       - Register signal handlers with the active `sim_manager`.
       - Call `sim_manager.set_speed(args.speed)`.
       - Advance simulation to `args.duration` simulated seconds (e.g. via `sim_manager.step(args.duration)` or batched slices while updating progress).
       - Fetch `metrics = sim_manager.get_metrics()`.
       - Display telemetry via `render_telemetry_table(metrics, console)`.
       - Call `sim_manager.pause()` and `sim_manager.save_state("run_complete")`.
       - Print completion notice.
    6. Implement `--demo-multi-state` automated verification workflow:
       - Function `run_demo_multi_state(db_url: str, console: Optional[Console] = None) -> int`:
         - Instantiate `sim_manager = SimulationManager(db_url=db_url)`.
         - Step 1: Load both `default_warehouse.yaml` and `high_throughput_warehouse.yaml`.
         - Step 2: Create state for `default_warehouse` (`"demo_default"`).
           - Capture $D_0 = \text{metrics.state_digest}$ at `t = 0.0` (`GENESIS`).
           - Set speed to `10000.0`. Advance by `1800.0` simulated seconds (to `t = 1800.0`).
           - Capture $D_{1800} = \text{metrics.state_digest}$ at `t = 1800.0`.
           - Call `sim_manager.save_state("default_30m")`.
           - Advance by another `1800.0` simulated seconds to `t = 3600.0`.
           - Capture $D_{3600} = \text{metrics.state_digest}$ at `t = 3600.0`.
         - Step 3: Switch to `high_throughput_warehouse`.
           - Create state (`"demo_high_tp"`).
           - Set speed to `10000.0`. Advance for `3600.0` simulated seconds.
           - Call `sim_manager.save_state("high_tp_1h")`.
           - Verify that `demo_high_tp` and `demo_default` coexist in the database without interference.
         - Step 4: Switch back to `demo_default` via `sim_manager.resume_state(default_state_id)`.
           - Call `rewind_metrics = sim_manager.rewind_to_time(1800.0)`.
           - Assert `rewind_metrics.state_digest == D_{1800}` bit-for-bit.
         - Step 5: Reset `demo_default` to Genesis.
           - Call `restart_metrics = sim_manager.restart_state()`.
           - Assert `restart_metrics.state_digest == D_0` bit-for-bit.
           - Replay forward to `t = 3600.0` via `sim_manager.step(3600.0)`.
           - Assert `replayed_metrics.state_digest == D_{3600}` bit-for-bit.
         - Render a rich summary table detailing the 5 steps and displaying green checkmarks (`[green]✓ PASS[/green]`) for all determinism and isolation checks.
         - Return `0` on success.
    7. Wrap `main()` with standard `if __name__ == "__main__": sys.exit(main())`.
    
    AVOID: Hardcoding relative paths that break when running from different working directories.
    USE: `Path(__file__).resolve().parent` to reliably locate default configuration files and data directories.
  </action>
  <verify>
    warehouse_sim/.venv/bin/python warehouse_sim/main.py --help
  </verify>
  <done>
    warehouse_sim/main.py displays help documentation with all expected CLI arguments and flags.
  </done>
</task>

<task type="auto">
  <name>Implement CLI integration test suite in test_cli.py</name>
  <files>
    warehouse_sim/tests/test_cli.py
  </files>
  <action>
    1. Create `warehouse_sim/tests/test_cli.py`.
    2. Write tests covering:
       - **CLI Argument Parsing:** Test parsing with defaults and custom flags (`--config`, `--speed`, `--duration`, `--db`, `--demo-multi-state`).
       - **Normal CLI Execution via Programmatic Entrypoint:** Test running `main(["--config", valid_yaml, "--speed", "1000", "--duration", "60", "--db", temp_db])` and verify it runs cleanly, outputs rich telemetry without errors, and returns exit code 0.
       - **SIGINT / SIGTERM Graceful Shutdown:**
         - Simulate `handle_shutdown` by calling the handler directly with a mock or active `SimulationManager`.
         - Verify `sim_manager.pause()` and `sim_manager.save_state("shutdown_checkpoint")` are called, creating an isolated snapshot checkpoint.
       - **Demo Multi-State Execution:**
         - Call `run_demo_multi_state(temp_db)` directly.
         - Verify that:
           1. Both `default_warehouse` and `high_throughput_warehouse` states are created.
           2. Checkpoint `"default_30m"` and `"high_tp_1h"` are created in the database.
           3. Rewind to `1800.0` matches the original `t=1800.0` digest.
           4. Genesis restart matches `t=0.0` digest.
           5. Replay to `3600.0` matches original `t=3600.0` digest.
           6. Returns exit code `0`.
       - **Database Isolation in CLI:**
         - Verify that running CLI commands against separate `--db` paths keeps data isolated.
    
    AVOID: Using global production DB `warehouse_sim/data/warehouse_sim.db` during test execution.
    USE: `tmp_path` pytest fixture to provide isolated temporary database paths for every test run.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_cli.py -v
  </verify>
  <done>
    All CLI integration tests in test_cli.py pass with 100% green status.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `warehouse_sim/main.py` accepts `--config`, `--speed`, `--duration`, `--db`, and `--demo-multi-state`
- [ ] `rich` telemetry summary table prints simulation overview, inventory buffers, stations, order queues, and SLA
- [ ] `SIGINT` / `SIGTERM` pause and save state cleanly
- [ ] `--demo-multi-state` passes all 5 determinism steps and exits with 0
- [ ] `pytest warehouse_sim/tests/test_cli.py` passes without errors

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in existing tests
