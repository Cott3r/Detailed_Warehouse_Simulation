# Decisions

> Previous milestone decisions archived in `.gsd/milestones/v3.0/DECISIONS.md` (and `.gsd/milestones/v2.0/DECISIONS.md`, `.gsd/milestones/v1.0/DECISIONS.md`)

---

## Milestone v4.0 (`simplified_warehouse_sim`)

### ADR-V4-01: Discrete Time-Bucket Simulation Model
- **Decision:** Model `./simplified_warehouse_sim` as a discrete time-bucket simulation matching the solver formulation ($t \in \{1..T_{max}\}$, homogeneous stations $A$, item-level case/layer/pallet state, bucketed PIO demand $O_{i,t}$, High Bay pull limits $K_i$).
- **Rationale:** Aligns directly with `warehouse_solver_interface_requirements.md`, keeps experiments fast, and avoids duplicating the continuous-time corridor mechanics already built in `warehouse_sim/`.

### ADR-V4-02: Shared External Python Optimizer via CLI Interface
- **Decision:** Do not implement MILP/GA/SA solvers inside `simplified_warehouse_sim`. Communicate with the external Python optimizer via a CLI subprocess interface exchanging Section 5.1 Inbound JSON and Section 5.2 Outbound JSON payloads, backed by static JSON / deterministic stub adapters for offline tests.
- **Rationale:** Ensures `simplified_warehouse_sim` and `warehouse_sim` can plug into the exact same external Python optimizer binary/script.

### ADR-V4-03: Single-Shot & Rolling-Horizon Execution with Full Constraint Verification
- **Decision:** Support both single-shot ($1..T_{max}$) and rolling-horizon ($M \le T_{max}$ buckets/step) execution, and strictly validate all returned Section 3 outbound schedules (capacity, spread, pull limits, pallet-layer coupling, work splitting, net stock balance, piecewise utilization, and objective $J$) before applying state transitions.
- **Rationale:** Guarantees physical validity and catches solver contract violations immediately during thesis experiments.

---

## Phase 1 Decisions (Milestone v4.0)

**Date:** 2026-11-18

### Scope
- Require all derived Section 2 and Section 3 fields (`layers_per_pallet_lpp` in inbound item data; `total_pallets_retrieved`, `cumulative_cases_cr`, `cumulative_workload_cw`, and `net_stock_ns` in outbound `item_schedules`, plus Section 2.5 pre-computed `cumulative_demand_co` / $CO_{i,t}$ and `pre_replenishment_net_stock_ns_pre` / $NS_{i,t}^{pre}$) to be explicitly present in validated Inbound/Outbound JSON payloads.

### Approach
- **ADR-V4-04 (Explicit Derived Fields in Inbound/Outbound JSON Payloads):** Require derived fields to be explicitly present in validated JSON payloads and verify mathematical consistency against their base fields, while providing a builder/preprocessor helper to populate them from raw Section 5.1/5.2 fixtures when constructing payloads.
- **ADR-V4-05 (Single-Pass Structured Pre-Flight Validation):** Collect all violations across all 5 Section 4 checks in a single pass and return a structured `PreFlightValidationResult` containing canonical error codes (`ERR_LAYER_DIVISIBILITY`, `ERR_CAPACITY_CONSISTENCY`, `ERR_WEIGHT_NORMALIZATION`, `ERR_CONVEX_PENALTY`, `ERR_STRICT_DEADLINE_INFEASIBLE`), detailed per-item/per-bucket messages, and `LPP_i == 1` partial-pallet zero-fixing metadata (`P_{i,t}^{part} = 0`, `N_{i,t}^{part} = 0`).
- **ADR-V4-06 (Dedicated Virtual Environment):** Create and use a dedicated Python virtual environment at `./simplified_warehouse_sim/.venv` with `pyproject.toml` and `requirements.txt` inside `./simplified_warehouse_sim/`.

### Constraints
- All `simplified_warehouse_sim` dependencies, CLI runs, and `pytest` runs execute inside `./simplified_warehouse_sim/.venv`, completely isolated from `warehouse_sim/.venv`.

---

## Phase 2 Decisions (Milestone v4.0)

**Date:** 2026-11-18

### Scope
- Phase 2 covers full Section 3 outbound schedule verification, objective $J$ evaluation, and discrete time-bucket state evolution (single-shot and rolling-horizon).

### Approach
- **ADR-V4-07 (Objective Function $J$ Formula & Comparison Policy):** Compute the unnormalized weighted objective:
  $$J = w_1 \sum_{t=1}^{T_{max}} (\alpha_1 \theta_t^{(1)} + \alpha_2 \theta_t^{(2)}) + w_2 \sum_{t=1}^{T_{max}} \sum_{i \in \mathcal{I}} \Delta_{i,t} + w_3 \sum_{t=1}^{T_{max}} Z_t + w_4 \sum_{t=1}^{T_{max}} \sum_{i \in \mathcal{I}} P_{i,t}^{part}$$
  along with its 4 component terms. By default, record an informational comparison (`computed_objective_j`, `reported_objective_j`, `objective_diff`) against `run_metadata.objective_value_j` without failing verification (so illustrative fixtures like Section 5.2 pass physical verification), while supporting an opt-in strict check (`enforce_objective_match=True`, `objective_tolerance=1e-4`).
- **ADR-V4-08 (Station Capacity & Inter-Bucket Work-Splitting Constraints):** Enforce per-bucket station capacity $\sum_{i \in \mathcal{I}} L_i \cdot W_{i,t} \le T_{bucket} \cdot Z_t$ ($\forall t \in \mathcal{T}$) and inter-bucket work-splitting coupling $\sum_{\tau=1}^t N_{i,\tau} \le CW_{i,t} < \sum_{\tau=1}^t N_{i,\tau} + 1$ ($\forall i \in \mathcal{I}, \forall t \in \mathcal{T}$, i.e., fractional WIP $\in [0, 1)$ layers) with horizon-end closure $CW_{i,T_{max}} = \sum_{\tau=1}^{T_{max}} N_{i,\tau}$ (within floating-point tolerance `1e-6`).
- **ADR-V4-09 (Rolling-Horizon State Carry-Over Rules):** After executing $M \le T_{max}$ buckets ($t = 1 \dots M$), construct the next $t=0$ Inbound Snapshot with $I_{i,0}^{new} = \text{round}(I_{i,M}) \ge 0$, and roll any unpaid backlog $\Delta_{i,M} > 0$ into bucket 1 of the new horizon ($O_{i,1}^{new} = O_{i,M+1}^{global} + \text{round}(\Delta_{i,M})$), preserving net stock balance $NS$ while satisfying $I_{i,0} \in \mathbb{Z}_{\ge 0}$.

### Constraints
- Keep outbound verification tolerances deterministic (default `1e-6` for floating-point equalities/bounds) and preserve `I_{i,0} \in \mathbb{Z}_{\ge 0}` and `O_{i,t} \in \mathbb{Z}_{\ge 0}` invariants across rolling steps.

---

## Phase 3 Decisions (Milestone v4.0)

**Date:** 2026-11-19

### Scope
- Phase 3 covers the external Python optimizer CLI subprocess interface, pluggable solver adapters for orchestration/testing, and the end-to-end rolling-horizon orchestrator connecting snapshot extraction, pre-computation/pre-flight validation, solver invocation, outbound schedule verification, discrete bucket execution, and trajectory logging.

### Approach
- **ADR-V4-10 (`stdin` / `stdout` JSON Pipe Mode for `CLISolverAdapter`):** `CLISolverAdapter` invokes the external Python optimizer CLI command via `subprocess.run` using **`stdin` / `stdout` JSON pipe mode only** (serializing the validated `InboundPayload` JSON to `stdin`, parsing the `OutboundPayload` JSON from `stdout`, capturing `stderr` for diagnostics, and enforcing a subprocess timeout derived from `inbound.run_metadata.time_limit_seconds` plus a configurable grace buffer).
- **ADR-V4-11 (Outbound Auto-Enrichment Toggle in Solver Adapters):** Default `auto_enrich_outbound=True` in solver adapters so compact Section 5.2 JSON responses from the external optimizer are passed through `enrich_outbound_payload(inbound, raw_outbound)` (which populates omitted derived fields and still verifies consistency if present), while supporting `auto_enrich_outbound=False` for strict raw-JSON validation.
- **ADR-V4-12 (Pluggable Solver Adapter Suite for Orchestration & Testing):** Provide `SolverAdapter` protocol/interface along with `CLISolverAdapter` (`stdin`/`stdout`), `StaticScheduleSolverAdapter` (pre-recorded JSON schedule replay), `CallableSolverAdapter` (in-process Python function wrapper), and `DeterministicBaselineSolverAdapter` (a deterministic, feasibility-respecting greedy replenishment heuristic that generates valid Section 3/4 outbound schedules for multi-step rolling-horizon verification without requiring an external solver process).

### Constraints
- Always run Section 4 pre-flight validation before invoking any solver adapter and Section 3/4 outbound schedule verification before committing any bucket execution in the rolling-horizon orchestrator.

---

## Phase 4 Decisions (Milestone v4.0)

**Date:** 2026-11-19

### Scope
- Phase 4 delivers the user-facing CLI runner, canonical YAML scenario fixtures (including the exact Section 5.1/5.2 `SKU_A`/`SKU_B` example and rolling-horizon scenarios), and the full compliance `pytest` suite against `warehouse_solver_interface_requirements.md`.

### Approach
- **ADR-V4-13 (CLI Subcommands & Dual Entry Points):** Expose `validate-inbound`, `verify-schedule`, `run-single-shot`, `run-rolling-horizon`, and `baseline-optimizer` (`stdin` $\rightarrow$ `stdout` JSON pipe solver wrapping `DeterministicBaselineSolverAdapter`) via both `python -m simplified_warehouse_sim` (`__main__.py`) and the `simplified-warehouse-sim` console script (`[project.scripts]` in `pyproject.toml`).
- **ADR-V4-14 (YAML-Only Scenario Configuration Files):** Scenario configuration files (`load_scenario` / `simplified_warehouse_sim/scenarios/*.yaml`) must use **YAML format only** (`.yaml` / `.yml`, consistent with `warehouse_sim/config/*.yaml`), while the solver wire boundary (`CLISolverAdapter` `stdin`/`stdout` pipe and Section 5.1/5.2 payload serialization) remains JSON as required by `warehouse_solver_interface_requirements.md`. Bundle canonical YAML scenarios under `simplified_warehouse_sim/scenarios/` (including the exact Section 5.1/5.2 `SKU_A`/`SKU_B` reference scenario and a multi-step rolling-horizon scenario).
- **ADR-V4-15 (Structured JSON CLI Output & Deterministic Exit Codes):** CLI commands emit structured JSON results to `stdout` (or `--output <path>`) and use deterministic exit codes: `0` (success / valid), `1` (CLI usage, file, or scenario config error), `2` (Section 4 pre-flight validation failure), `3` (Section 3/4 outbound schedule verification failure), and `4` (external solver execution failure).

### Constraints
- Keep `simplified_warehouse_sim` scenario inputs YAML-only while validating and emitting strict JSON at the solver interface boundary.
