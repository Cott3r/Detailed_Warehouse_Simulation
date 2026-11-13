# Phase 4 Plan 02: Command-Line Interface (`main.py`) & Multi-State CLI Verification — Summary

## Execution Details
- **Phase**: 4 (Service Facade, CLI & End-to-End Verification)
- **Plan**: 02 (`02-PLAN.md`)
- **Status**: Completed
- **Tasks Completed**: 2 / 2
- **Commits**:
  - Task 1: `cb2431f` — `feat(phase-4): implement CLI runner with rich tables, signal handlers, and demo-multi-state workflow in main.py`
  - Task 2: `cce827b` — `feat(phase-4): implement CLI integration test suite in test_cli.py and optimize scheduler queries`

---

## Deliverables & Accomplishments

### 1. Executable CLI Runner (`warehouse_sim/main.py`)
- Configured CLI argument parser via `argparse.ArgumentParser` supporting:
  - `--config`: Configuration YAML file path (defaults to `"warehouse_sim/config/default_warehouse.yaml"` with robust path resolution).
  - `--speed`: Speed multiplier between `0.1` and `10000.0` (default: `10000.0`).
  - `--duration`: Virtual duration to simulate (default: `7200.0`).
  - `--db`: SQLite database connection string or file path (default: `"warehouse_sim/data/warehouse_sim.db"`).
  - `--demo-multi-state`: Automated multi-profile verification sequence flag.
- Integrated `rich.console.Console` and `rich.table.Table` with rounded borders (`box.ROUNDED`) for formatted terminal telemetry reporting covering:
  - Simulation Overview (Profile, State, Sim Time in formatted and seconds, Speed, Status, Hours of Supply, Digest).
  - Storage Buffers (High Bay Pallets, Shipping Buffer Pallets, Picking Reserve Trays, Inbound Reserved, Utilization %, Distinct SKUs).
  - Repacking and Picking Stations (counts, busy, idle, utilization % across robots and workers).
  - Order Queues & SLA (RPO, PIO, TPO statuses, on-time SLA %).
- Registered `signal.SIGINT` and `signal.SIGTERM` handlers (`handle_shutdown`) to gracefully pause simulation, save a `"shutdown_checkpoint"`, and exit cleanly with code `0`.
- Implemented the 5-step `--demo-multi-state` verification sequence in `run_demo_multi_state`:
  1. Loads `default_warehouse.yaml` and `high_throughput_warehouse.yaml`.
  2. Runs default warehouse profile, recording digests $D_0$, $D_{1800}$ (saving checkpoint `"default_30m"`), and $D_{3600}$.
  3. Switches to high-throughput profile, stepping 3600s, saving `"high_tp_1h"`, and validating multi-state DB coexistence.
  4. Resumes default profile, rewinds to $t=1800.0$, and asserts bit-for-bit digest match with $D_{1800}$.
  5. Resets default profile to Genesis ($t=0.0$), asserts match with $D_0$, and deterministically replays forward to $t=3600.0$, asserting bit-for-bit match with $D_{3600}$.

### 2. Integration Test Suite (`warehouse_sim/tests/test_cli.py`)
- Built 13 comprehensive tests:
  - `TestCliArgumentParsing`: Defaults, custom arguments, and configuration path resolution across directories.
  - `TestCliValidationAndErrors`: Speed multiplier validation (<0.1 or >10,000), negative duration validation, missing configuration file errors.
  - `TestCliExecutionWorkflow`: Normal CLI run creating states and checkpoints, database isolation across distinct SQLite URLs.
  - `TestCliSignalHandling`: Graceful shutdown handler pausing and saving snapshot checkpoints with active manager and fallback handlers.
  - `TestCliTelemetryRendering`: Validates rich table output formatting and metric presentation.
  - `TestCliMultiStateDemo`: Automated 5-step multi-profile verification sequence execution and table output assertions.

### 3. Scheduler Performance Optimization (`warehouse_sim/src/simulation/scheduler.py`)
- Identified and eliminated an $O(N^3)$ query bottleneck in `schedule_tick`:
  - Batched PIO line querying: replaced individual `uow.orders.get_picking_order_lines(pio.id)` inside nested loops with a single pre-queried `lines_by_pio` mapping.
  - Indexed High Bay source pallet candidates: indexed pallets by `item_id` in `hb_pallets_by_item`, avoiding full 1,440-pallet linear scans across every order line.
  - Retained 100% deterministic bit-for-bit digest parity while drastically reducing execution time for multi-thousand loading unit scenarios.

---

## Verification Evidence

1. **CLI Help Output:**
   - Ran `warehouse_sim/.venv/bin/python warehouse_sim/main.py --help` -> exited code 0, displaying all CLI flags and descriptions.

2. **CLI Test Suite:**
   - Ran `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_cli.py` -> `13 passed in 236.66s (100%)`.

3. **Full Project Regression Suite:**
   - Ran `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/` -> `124 passed (100%)` across all Phase 1–4 tests.

