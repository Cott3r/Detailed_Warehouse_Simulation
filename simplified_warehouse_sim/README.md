# `simplified_warehouse_sim`

Discrete time-bucket warehouse simulator for the **Repacking / Depalletizing & Picking Reserve** optimization loop (`t ∈ {1..T_max}`), strictly implementing [`../warehouse_solver_interface_requirements.md`](../warehouse_solver_interface_requirements.md).

---

## Overview

`simplified_warehouse_sim` models warehouse replenishment and order fulfillment at discrete time-bucket resolution (`t_bucket_duration` minutes per bucket) and connects to any external Python optimizer over a strict `stdin`/`stdout` JSON CLI contract:

1. **Inbound (`t = 0` Snapshot):** Warehouse capacities (`S`, `S_lim`, `A`, `Z_Δ`), SKU packaging/processing master data (`L_i`, `CPP_i`, `CPL_i`, `LPP_i`), High Bay pull limits (`K_i`), current on-hand reserve inventory (`I_{i,0}`), and bucketed PIO demand (`O_{i,t}` with `"1".."T_max"` keys).
2. **Pre-Processing & Validation:** Automatic computation of cumulative demand (`CO_{i,t}`) and pre-replenishment net stock (`NS_{i,t}^{pre}`), followed by single-pass Section 4 pre-flight validation (including `LPP_i == 1` partial-pallet zero-fixing metadata).
3. **Optimization Execution:** Delegates scheduling to an external optimizer via `CLISolverAdapter` (`stdin`/`stdout` JSON pipe), a static JSON replay adapter (`StaticScheduleSolverAdapter`), an in-process callable (`CallableSolverAdapter`), or the built-in greedy lookahead baseline (`DeterministicBaselineSolverAdapter`).
4. **Outbound Verification & Bucket Execution:** Verifies every Section 3 physical/mathematical constraint (`Z_t`, spread, station layer-time capacity, High Bay limits `K_i`, pallet-layer coupling, replenishment cases, inter-bucket work-splitting & horizon-end closure, inventory/backlog balance, convex reserve utilization `θ_t^{(1)}`/`θ_t^{(2)}`, strict deadlines, and weighted Objective `J`) before executing single-shot (`1..T_max`) or rolling-horizon (`M <= T_max` buckets/step) state transitions.

---

## Installation & Environment

Use the dedicated Python `>=3.13` virtual environment inside `./simplified_warehouse_sim/.venv`:

```bash
python3 -m venv ./simplified_warehouse_sim/.venv
./simplified_warehouse_sim/.venv/bin/pip install -r ./simplified_warehouse_sim/requirements.txt
./simplified_warehouse_sim/.venv/bin/pip install --no-deps --no-build-isolation -e ./simplified_warehouse_sim
```

Run the full test suite (including the requirements traceability suite):

```bash
./simplified_warehouse_sim/.venv/bin/pytest simplified_warehouse_sim/tests -v
```

---

## Package Architecture

All package modules live under `simplified_warehouse_sim/src/simplified_warehouse_sim/`:

| Module | Responsibility |
| :--- | :--- |
| `schemas.py` | Strict Pydantic v2 Section 2/3/5.1/5.2 models (`InboundPayload`, `OutboundPayload`) enforcing `"1".."T_max"` string keys and derived-field consistency. |
| `preprocessing.py` | Section 2.5 pre-computations (`precompute_item_demand_and_net_stock`) and non-mutating enrichment helpers (`enrich_inbound_payload`, `enrich_outbound_payload`). |
| `validation.py` | Single-pass Section 4 pre-flight checks (`validate_inbound_preflight`, `enrich_and_validate_inbound`) returning `PreFlightValidationResult` and `PartialPalletFixingRule` metadata. |
| `schedule_verifier.py` | Single-pass Section 3 outbound constraint verifier (`verify_outbound_schedule`) and unnormalized weighted Objective `J` evaluator (`evaluate_objective_j`). |
| `simulator.py` | `DiscreteWarehouseSimulator` executing single-shot (`execute_single_shot`) and rolling-horizon (`step_rolling_horizon`, `apply_schedule`) transitions with integer `I_{i,0}` and backlog carry-over. |
| `solver_adapters.py` | `SolverAdapter` protocol plus `CLISolverAdapter` (`stdin`/`stdout` JSON pipe), `StaticScheduleSolverAdapter`, and `CallableSolverAdapter`. |
| `baseline_solver.py` | `DeterministicBaselineSolverAdapter` deterministic greedy + lookahead feasibility-respecting baseline solver. |
| `orchestrator.py` | `RollingHorizonOrchestrator` coordinating enrichment, Section 4 pre-flight gating, solver invocation, Section 3 verification, execution, and trajectory/KPI logging (`SingleShotRunResult`, `RollingHorizonRunResult`). |
| `scenarios.py` | YAML-only scenario models (`ScenarioConfig`, `RollingHorizonScenarioConfig`, `ScenarioSolverConfig`) and loaders (`load_scenario_file`, `load_scenario_yaml`, `load_scenario_dict`). |
| `cli.py` & `__main__.py` | CLI runner exposing all 5 subcommands via `simplified-warehouse-sim` and `python -m simplified_warehouse_sim` with deterministic exit codes `0`–`4`. |

---

## CLI Subcommands & Exit Codes

Both entry points behave identically inside the environment:

- `./simplified_warehouse_sim/.venv/bin/simplified-warehouse-sim <subcommand> ...`
- `./simplified_warehouse_sim/.venv/bin/python -m simplified_warehouse_sim <subcommand> ...`

### Subcommands

1. **`validate-inbound`**: Validate a YAML scenario (`--scenario`) or Section 5.1 JSON file (`--inbound-json`) against Section 4 pre-flight checks. Supports `--enrich` / `--no-enrich`, `--emit-inbound <path>`, `--include-inbound`, and `--output <path>`.
2. **`verify-schedule`**: Verify a Section 5.2 Outbound schedule against all Section 3 & 4 constraints using `--scenario` (with bundled `reference_outbound` or `--outbound-json`) or `--inbound-json` + `--outbound-json`. Supports `--enrich-inbound` / `--no-enrich-inbound`, `--enrich-outbound` / `--no-enrich-outbound`, `--enforce-objective-match`, `--objective-tol`, `--float-tol`, and `--output <path>`.
3. **`run-single-shot`**: Run a full `1..T_max` optimization, verification, and discrete simulation from `--scenario` or `--inbound-json`.
4. **`run-rolling-horizon`**: Run a multi-step rolling-horizon simulation from `--scenario` with optional overrides `--execution-buckets`, `--steps` or `--total-buckets`, and `--zero-pad-future-demand` / `--no-zero-pad-future-demand`.
5. **`baseline-optimizer`**: Read Section 5.1 Inbound JSON from `stdin` (or `--input <path>`), run `DeterministicBaselineSolverAdapter`, and emit Section 5.2 Outbound JSON on `stdout` (or `--output <path>`). Supports `--enrich-inbound` / `--no-enrich-inbound`, `--raw-outbound` (strips derived `item_schedules` fields), and `--status <str>`.

Run subcommands (`run-single-shot`, `run-rolling-horizon`) share solver and verification flags: `--solver {cli,baseline,static}`, `--solver-cmd <cmd>`, `--outbound-json <path>`, `--sync-run-id` / `--no-sync-run-id`, `--time-limit <sec>`, `--timeout-seconds <sec>`, `--auto-enrich-outbound` / `--no-auto-enrich-outbound`, `--enforce-objective-match` / `--no-enforce-objective-match`, `--objective-tol <val>`, and `--output <path>`.

### Example Invocations

```bash
# 1. Validate canonical Section 5.1/5.2 scenario
./simplified_warehouse_sim/.venv/bin/simplified-warehouse-sim validate-inbound \
  --scenario simplified_warehouse_sim/scenarios/section_5_example.yaml

# 2. Verify bundled reference_outbound schedule against Section 3 constraints
./simplified_warehouse_sim/.venv/bin/simplified-warehouse-sim verify-schedule \
  --scenario simplified_warehouse_sim/scenarios/section_5_example.yaml

# 3. Run single-shot strict-deadline scenario using baseline solver
./simplified_warehouse_sim/.venv/bin/simplified-warehouse-sim run-single-shot \
  --scenario simplified_warehouse_sim/scenarios/strict_deadline_example.yaml

# 4. Run multi-step rolling-horizon scenario over live stdin/stdout CLI solver pipe
./simplified_warehouse_sim/.venv/bin/simplified-warehouse-sim run-rolling-horizon \
  --scenario simplified_warehouse_sim/scenarios/rolling_horizon_example.yaml \
  --solver cli \
  --solver-cmd "./simplified_warehouse_sim/.venv/bin/simplified-warehouse-sim baseline-optimizer"
```

### JSON Output Schema Summary

All commands emit structured JSON to `stdout` (or `--output <path>`):

- `validate-inbound`: `PreFlightValidationResult` (`is_valid`, `errors`, `partial_pallet_zero_fixing`), or `{"preflight": ..., "inbound": ...}` with `--include-inbound`.
- `verify-schedule`: `OutboundVerificationResult` (`is_valid`, `errors`, `preflight_result`, `objective`, `enforce_objective_match`).
- `run-single-shot`: `SingleShotRunResult` (`inbound`, `preflight`, `outbound`, `simulation`, `verification`, `objective`, `trajectory`, `kpis`, `final_state`).
- `run-rolling-horizon`: `RollingHorizonRunResult` (`steps`, `payload_pairs`, `trajectory`, `kpis`, `final_state`, `total_steps`, `total_executed_buckets`). Each `payload_pairs[k]` records `{step_index, inbound, preflight, outbound}` for auditability.
- `baseline-optimizer`: Section 5.2 `OutboundPayload` JSON.
- Failures (on non-pipe commands): structured JSON error object `{ "status": "error", "exit_code": <code>, "error_type": "<Exception>", "message": "...", "details": {...} }` on `stdout` (or `--output`); `baseline-optimizer` writes errors to `stderr` so `stdout` stays reserved for solver JSON.

### Exit Codes

| Exit Code | Constant | Meaning |
| :---: | :--- | :--- |
| `0` | `EXIT_SUCCESS` | Validation, verification, simulation, or solver pipe succeeded. |
| `1` | `EXIT_CONFIG_OR_USAGE_ERROR` | CLI usage error, unreadable/missing file, malformed JSON/YAML, or invalid scenario configuration. |
| `2` | `EXIT_PREFLIGHT_ERROR` | Section 4 inbound pre-flight validation failed (`ERR_LAYER_DIVISIBILITY`, `ERR_CAPACITY_CONSISTENCY`, `ERR_WEIGHT_NORMALIZATION`, `ERR_CONVEX_PENALTY`, `ERR_STRICT_DEADLINE_INFEASIBLE`). |
| `3` | `EXIT_VERIFICATION_ERROR` | Section 3/4 outbound schedule verification failed (capacity, spread, High Bay limit `K_i`, pallet-layer coupling, work-splitting, inventory balance, convex reserve utilization, strict deadline, or objective mismatch). |
| `4` | `EXIT_SOLVER_ERROR` | External solver failure (non-zero exit code, subprocess timeout, invalid JSON/schema output, or unaccepted solver status). |

---

## YAML-Only Scenario Format

Scenario configuration files **must use YAML format (`.yaml` or `.yml`)**. Non-YAML scenario paths (including `.json` files) are explicitly rejected by `load_scenario_file` and the CLI with `ScenarioConfigError` (exit code `1`). The JSON format is reserved strictly for the Section 5.1 / 5.2 solver wire interface and CLI output payloads.

Three reference YAML scenarios are bundled under `simplified_warehouse_sim/scenarios/`:

| File | Mode | Purpose |
| :--- | :--- | :--- |
| `section_5_example.yaml` | `single_shot` | Canonical Section 5.1/5.2 `SKU_A` / `SKU_B` example (`T_max = 4`, `static` reference schedule). |
| `rolling_horizon_example.yaml` | `rolling_horizon` | 3-step rolling-horizon run (`execution_buckets = 2`, `steps = 3`) mixing `SKU_SINGLE_LAYER` (`LPP = 1`) and `SKU_MULTI_LAYER` (`LPP = 4`). |
| `strict_deadline_example.yaml` | `single_shot` | `strict_deadline_mode: true` scenario exercising High Bay pre-pull capacity ahead of a bucket-3 demand spike (`Delta_{i,t} = 0`). |

---

## External Optimizer CLI Contract (`CLISolverAdapter`)

`CLISolverAdapter` invokes an external Python optimizer subprocess using **`stdin` / `stdout` JSON pipe mode**:

- **Input (`stdin`):** Validated and enriched Section 5.1 `InboundPayload` JSON (including derived `layers_per_pallet_lpp`, `cumulative_demand_co`, and `pre_replenishment_net_stock_ns_pre`).
- **Output (`stdout`):** Section 5.2 `OutboundPayload` JSON with `run_metadata.status` in `accepted_statuses` (defaults to `{"OPTIMAL", "FEASIBLE"}`). `stderr` is captured for error diagnostics.
- **Timeout Derivation:** Uses explicit `timeout_seconds` if configured; otherwise `inbound.run_metadata.time_limit_seconds + timeout_grace_seconds` (default grace buffer: `5.0` seconds).
- **`auto_enrich_outbound`:** Defaults to `True`, populating omitted derived `item_schedules` fields (`total_pallets_retrieved`, `cumulative_cases_cr`, `cumulative_workload_cw`, `net_stock_ns`) via `enrich_outbound_payload` without masking mismatched values. Set `auto_enrich_outbound=False` (or `--no-auto-enrich-outbound`) to require all derived fields verbatim from the solver.
- **Local Pipe Testing:** Use `simplified-warehouse-sim baseline-optimizer` as a drop-in external optimizer binary to test end-to-end `CLISolverAdapter` single-shot and rolling-horizon pipelines.
