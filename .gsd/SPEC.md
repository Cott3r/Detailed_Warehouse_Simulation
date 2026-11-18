# SPEC.md — Project Specification

> **Status**: `FINALIZED` (Updated for Milestone `v4.0` — `simplified_warehouse_sim`)

## Vision
Build **Configurable Simulated Warehouse (SCP System)** (`warehouse_sim`, completed across Milestones `v1.0`–`v3.0`) and **`./simplified_warehouse_sim`** (Milestone `v4.0`), a discrete time-bucket warehouse simulator for the Repacking / Depalletizing & Picking Reserve optimization loop that strictly satisfies [warehouse_solver_interface_requirements.md](../warehouse_solver_interface_requirements.md) and communicates with the shared external Python optimizer via a CLI interface.

While `warehouse_sim` provides the full-stack continuous/discrete-event Digital Twin (corridor lanes, SQLite persistence, FastAPI, and React UI), `simplified_warehouse_sim` models the warehouse directly at the discrete time-bucket level ($t \in \mathcal{T} = \{1, \dots, T_{max}\}$) with homogeneous stations ($A$), SKU packaging/layer cubature ($L_i, CPP_i, CPL_i, LPP_i$), Picking Reserve capacities ($S_{lim}, S$), High Bay pallet limits ($K_i$), and bucketed Picking Order demand ($O_{i,t}$), enabling fast, verifiable single-shot and rolling-horizon solver benchmarking.

## Goals

### Milestones v1.0 – v3.0 (Completed — `warehouse_sim/`)
- **`v1.0`**: Simulation Core, `PCG64` PIO Generator, SQLModel/SQLite `WAL` multi-state persistence, `SimulationManager` service facade, and CLI runner.
- **`v2.0`**: `MovementRecorder` historical replay persistence, FastAPI REST & 20–30 Hz WebSocket backend, and React 18+ TypeScript Digital Twin HMI.
- **`v3.0`**: Parallel capacity-constrained Corridor B/C lanes, simplified Zone Overview, dedicated `/zones/*` detail routes, and continuous `sim_time` `/orders` timeline.

### Milestone v4.0 (Current — `./simplified_warehouse_sim`)
1. **Inbound/Outbound Interface Contracts & Pre-Flight Validation (`warehouse_solver_interface_requirements.md` Sections 2, 3, 4, 5):** Exact Pydantic v2 models for the Section 5.1 Inbound Request (`run_metadata`, `horizon`, `warehouse_config`, `policy`, `items` with 1-indexed string bucket keys `"1".."T_max"`) and Section 5.2 Outbound Response (`run_metadata`, `station_schedule`, `reserve_utilization`, `item_schedules`), automatic Section 2.5 pre-computation ($CO_{i,t}$, $NS_{i,t}^{pre}$), and all 5 Section 4 pre-flight validation checks (Layer Divisibility, Capacity Consistency, Weight Normalization, Convex Piecewise Penalty, Strict Deadline Feasibility) returning structured validation error codes.
2. **Outbound Schedule Constraint Verifier & Discrete Time-Bucket Simulation Engine:** Verify solver schedules against all physical and mathematical constraints (homogeneous station count $Z_t \in \{0..A\}$, station spread $Z_{max} - Z_{min} \le Z_{\Delta}$, station processing capacity $\sum_i L_i W_{i,t} \le T_{bucket} Z_t$, High Bay retrieval cap $P_{i,t}^{full} + P_{i,t}^{part} \le K_i$, pallet-layer coupling $N_{i,t} = LPP_i P_{i,t}^{full} + N_{i,t}^{part}$ and $0 \le N_{i,t}^{part} \le (LPP_i - 1) P_{i,t}^{part}$, case replenishment $R_{i,t} = CPL_i N_{i,t}$, cumulative workload/layer work-splitting invariants $CW_{i,t}$ vs $\sum_{\tau=1}^t N_{i,\tau}$, inventory balance $NS_{i,t} = I_{i,t} - \Delta_{i,t} = NS_{i,t}^{pre} + CR_{i,t}$, piecewise reserve capacity $\sum_i I_{i,t} = \theta_t^{(1)} + \theta_t^{(2)} \le S$ with $\theta_t^{(1)} \in [0, S_{lim}]$ and $\theta_t^{(2)} \in [0, S - S_{lim}]$, strict deadline enforcement $\Delta_{i,t} = 0$, and objective $J$ evaluation), and execute single-shot ($1..T_{max}$) or rolling-horizon ($M \le T_{max}$ buckets per step) state transitions.
3. **External Python Optimizer CLI Interface & Rolling-Horizon Orchestrator:** Subprocess-based `CLISolverAdapter` that invokes the external Python optimizer via CLI (passing Section 5.1 JSON via file or `stdin` and reading Section 5.2 JSON from file or `stdout`, with configurable `time_limit_seconds` timeout and error handling), alongside static JSON file / deterministic test adapters so `simplified_warehouse_sim` and `warehouse_sim` share the exact same external optimizer contract.
4. **Python Library, Scenario Runner CLI & Verification Suite (`simplified_warehouse_sim/`):** Clean Python package and CLI entry point supporting JSON/YAML scenario execution, single-shot and rolling-horizon runs, inbound snapshot export, outbound schedule verification, and fast `pytest` coverage of all requirements in `warehouse_solver_interface_requirements.md`.

## Non-Goals (Milestone v4.0)
- **Internal Solver Algorithms:** Implementing the internal MILP or meta-heuristic (GA/SA) solver algorithms inside `simplified_warehouse_sim` is out of scope; optimization is delegated to the shared external Python optimizer via CLI.
- **Continuous-Time / 3D / Web UI Mechanics in `simplified_warehouse_sim`:** Sub-bucket continuous-time corridor transit, 3D cubature packing, SQLite multi-profile replay DB, and FastAPI/React web interfaces are out of scope for `simplified_warehouse_sim` (already covered by `warehouse_sim/`).

## Users
- **Master Thesis Researchers & Optimization Engineers:** Run fast, deterministic discrete-bucket rolling-horizon experiments, benchmark external MILP/meta-heuristic optimizers via CLI against exact physical/interface constraints, validate JSON payloads, and compare single-shot vs. rolling-horizon KPIs.

## Constraints
- **Directory Layout:** All new code and tests live under `./simplified_warehouse_sim` (`simplified_warehouse_sim/`).
- **Contract Authority:** Every field name, data type, bucket index convention (`"1"`..`"T_max"`), pre-computed parameter, pre-flight validation check, and constraint must match [warehouse_solver_interface_requirements.md](../warehouse_solver_interface_requirements.md).
- **External Optimizer Boundary:** The external Python optimizer is invoked via a CLI subprocess interface using the Section 5.1 Inbound JSON and Section 5.2 Outbound JSON formats.
- **Environment:** Python 3.13 with Pydantic v2 and `pytest` (reusing existing project tooling conventions without polluting `warehouse_sim/`).

## Success Criteria (Milestone v4.0)
- [ ] All Section 2, 3, 4, and 5 data structures, pre-computations ($CO_{i,t}, NS_{i,t}^{pre}$), and 5 pre-flight validation checks from `warehouse_solver_interface_requirements.md` pass schema and edge-case tests, including the exact Section 5.1/5.2 `SKU_A`/`SKU_B` example.
- [ ] Outbound schedule verifier validates every physical and mathematical constraint (station bounds/spread/capacity, pallet-layer coupling, $LPP_i = 1$ partial rules, work-splitting $W_{i,t}/CW_{i,t}$, inventory balance $I_{i,t}/\Delta_{i,t}/NS_{i,t}$, piecewise reserve utilization $\theta_t^{(1)}/\theta_t^{(2)}$, strict deadline $\Delta_{i,t}=0$, and objective $J$) and rejects invalid schedules with diagnostic errors.
- [ ] Discrete time-bucket simulation engine executes both single-shot ($1..T_{max}$) and rolling-horizon ($M \le T_{max}$ buckets/step) runs cleanly with deterministic state carry-over ($I_{i,0}$, carried workload/backlog, and rolling demand $O_{i,t}$).
- [ ] `CLISolverAdapter` invokes an external Python optimizer via CLI subprocess (file and `stdin`/`stdout` modes, timeouts, exit-code handling), and the CLI runner + `pytest` suite verify end-to-end compliance with `warehouse_solver_interface_requirements.md`.
