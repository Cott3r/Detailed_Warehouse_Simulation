# SPEC.md — Project Specification

> **Status**: `FINALIZED` (Updated for Milestone `v8.0` — Scalable External/Procedural SKU Catalogs & Repacking Optimization YAML Export)

## Vision
Build **Configurable Simulated Warehouse (SCP System)** (`warehouse_sim`, completed across Milestones `v1.0`–`v3.0`) and **`./simplified_warehouse_sim`** (Milestone `v4.0`), a discrete time-bucket warehouse simulator for the Repacking / Depalletizing & Picking Reserve optimization loop that strictly satisfies [warehouse_solver_interface_requirements.md](../warehouse_solver_interface_requirements.md) and communicates with the shared external Python optimizer via a CLI interface.

While `warehouse_sim` provides the full-stack continuous/discrete-event Digital Twin (corridor lanes, SQLite persistence, FastAPI, and React UI), `simplified_warehouse_sim` models the warehouse directly at the discrete time-bucket level ($t \in \mathcal{T} = \{1, \dots, T_{max}\}$) with homogeneous stations ($A$), SKU packaging/layer cubature ($L_i, CPP_i, CPL_i, LPP_i$), Picking Reserve capacities ($S_{lim}, S$), High Bay pallet limits ($K_i$), and bucketed Picking Order demand ($O_{i,t}$), enabling fast, verifiable single-shot and rolling-horizon solver benchmarking.

## Goals

### Milestones v1.0 – v3.0 (Completed — `warehouse_sim/`)
- **`v1.0`**: Simulation Core, `PCG64` PIO Generator, SQLModel/SQLite `WAL` multi-state persistence, `SimulationManager` service facade, and CLI runner.
- **`v2.0`**: `MovementRecorder` historical replay persistence, FastAPI REST & 20–30 Hz WebSocket backend, and React 18+ TypeScript Digital Twin HMI.
- **`v3.0`**: Parallel capacity-constrained Corridor B/C lanes, simplified Zone Overview, dedicated `/zones/*` detail routes, and continuous `sim_time` `/orders` timeline.

### Milestone v4.0 (Completed — `./simplified_warehouse_sim`)
1. **Inbound/Outbound Interface Contracts & Pre-Flight Validation (`warehouse_solver_interface_requirements.md` Sections 2, 3, 4, 5):** Exact Pydantic v2 models for the Section 5.1 Inbound Request (`run_metadata`, `horizon`, `warehouse_config`, `policy`, `items` with 1-indexed string bucket keys `"1".."T_max"`) and Section 5.2 Outbound Response (`run_metadata`, `station_schedule`, `reserve_utilization`, `item_schedules`), automatic Section 2.5 pre-computation ($CO_{i,t}$, $NS_{i,t}^{pre}$), and all 5 Section 4 pre-flight validation checks (Layer Divisibility, Capacity Consistency, Weight Normalization, Convex Piecewise Penalty, Strict Deadline Feasibility) returning structured validation error codes.
2. **Outbound Schedule Constraint Verifier & Discrete Time-Bucket Simulation Engine:** Verify solver schedules against all physical and mathematical constraints (homogeneous station count $Z_t \in \{0..A\}$, station spread $Z_{max} - Z_{min} \le Z_{\Delta}$, station processing capacity $\sum_i L_i W_{i,t} \le T_{bucket} Z_t$, High Bay retrieval cap $P_{i,t}^{full} + P_{i,t}^{part} \le K_i$, pallet-layer coupling $N_{i,t} = LPP_i P_{i,t}^{full} + N_{i,t}^{part}$ and $0 \le N_{i,t}^{part} \le (LPP_i - 1) P_{i,t}^{part}$, case replenishment $R_{i,t} = CPL_i N_{i,t}$, cumulative workload/layer work-splitting invariants $CW_{i,t}$ vs $\sum_{\tau=1}^t N_{i,\tau}$, inventory balance $NS_{i,t} = I_{i,t} - \Delta_{i,t} = NS_{i,t}^{pre} + CR_{i,t}$, piecewise reserve capacity $\sum_i I_{i,t} = \theta_t^{(1)} + \theta_t^{(2)} \le S$ with $\theta_t^{(1)} \in [0, S_{lim}]$ and $\theta_t^{(2)} \in [0, S - S_{lim}]$, strict deadline enforcement $\Delta_{i,t} = 0$, and objective $J$ evaluation), and execute single-shot ($1..T_{max}$) or rolling-horizon ($M \le T_{max}$ buckets per step) state transitions.
3. **External Python Optimizer CLI Interface & Rolling-Horizon Orchestrator:** Subprocess-based `CLISolverAdapter` that invokes the external Python optimizer via CLI (passing Section 5.1 JSON via file or `stdin` and reading Section 5.2 JSON from file or `stdout`, with configurable `time_limit_seconds` timeout and error handling), alongside static JSON file / deterministic test adapters so `simplified_warehouse_sim` and `warehouse_sim` share the exact same external optimizer contract.
4. **Python Library, Scenario Runner CLI & Verification Suite (`simplified_warehouse_sim/`):** Clean Python package and CLI entry point supporting JSON/YAML scenario execution, single-shot and rolling-horizon runs, inbound snapshot export, outbound schedule verification, and fast `pytest` coverage of all requirements in `warehouse_solver_interface_requirements.md`.

### Milestone v5.0 (Completed — `warehouse_sim` Modifiable & Exact PIO Generation)
1. **Backward-Compatible Statistical Order Generation & Exact Order Specifications:** Preserve existing statistical PIO generation (`statistical_multi_sku`, `abc_velocity_weighted`, distributions, cubature validation, pack-pattern sorting, and `PCG64` determinism) while adding exact/custom order definitions (`ExactOrderSpec` with explicit SKU `item_number` + `cases_needed` lines, optional `simultaneous_items_picked`, and lead/slack timing) for both manual and automatic waves.
2. **Modifiable Automatic Wave Configuration & Scheduling (`SCPEngine`):** Support toggling `auto_generate_pios` on/off, changing `order_arrival_interval_s` (generation frequency) live, setting explicit `auto_wave_batch_size` and statistical parameters, and configuring exact automatic waves (`repeat_template` vs. `queued_sequence` with `stop` or `fallback_statistical` on exhaustion), all persisted across checkpoints and rewinds.
3. **`SimulationManager` & FastAPI REST Endpoints:** Expose live configuration inspection/update (`GET`/`PUT /simulation/{profile_id}/orders/config`) and extended manual batch generation (`POST /simulation/{profile_id}/orders/generate` supporting statistical overrides and exact order specs).
4. **React UI (`OrderGeneratorModal` & Auto-Wave Controls):** Enable users to switch between Statistical and Exact order builders for both immediate manual batches and automatic waves, and adjust automatic generation toggle and interval (`order_arrival_interval_s`).

### Milestone v6.0 (Completed — `warehouse_sim` Multi-Lane & Multi-Instance Order Timeline)
1. **Multi-Instance Stage Emission (`sim_service.py` & `schemas.py`):** Emit separate `OrderTimelineStage` spans with instance metadata (`instance_id`, `label`, `entity_id`, `entity_code`) for each linked `RepackingOrder` and distinct picking/shipping/transport segment on a single PIO rather than collapsing into `[min(start), max(end)]`.
2. **Separate Vertical Sub-Lanes per Stage Type & Instance (`OrderTimelineChart.tsx` & `orderTimeline.ts`):** Render `PLANNED`, `REPACKING`, `PICKING`, `SHIPPING`/`SHIPPED`, and `BLOCKED` on distinct non-overlapping vertical sub-lanes within each PIO row.

### Milestone v7.0 (Completed — `warehouse_sim` Branching Checkpoints, Unified Profile/State/Checkpoint Selector & Extended Simulation Statistics)
1. **Non-Destructive Branching Checkpoints & History Cloning (`models.py`, `database.py`, `engine.py`):** Track state & checkpoint lineage (`parent_state_id`, `parent_checkpoint_id`) and support saving checkpoints at any simulation time (live or historical replay timestamp $t$) and loading/branching from any checkpoint into a new or resumed `SimulationState` while cloning historical `MovementLog` and `TelemetrySample` records up to $t$ so the parent branch and all its checkpoints remain intact.
2. **Comprehensive Time-Series Statistics Persistence (`models.py`, `recorder.py`, `engine.py`):** Record and persist full time-series statistics across all simulation events/ticks and checkpoint branches:
   - High Bay Reserve pallets per item (`item_number`) as well as total sum (`high_bay_pallets_total` + `high_bay_pallets_by_item`).
   - SCP Picking Reserve cases per item (`item_number`) as well as total sum (`scp_reserve_cases_total` + `scp_reserve_cases_by_item`).
   - Active repacking stations count at any simulation time (`active_repacking_stations`).
   - Active transport orders (TPOs) count at any simulation time (`active_tpos`).
   - Active picking stations count at any simulation time (`active_picking_stations`).
3. **Service Facade & FastAPI REST Endpoints (`sim_service.py`, `runtime.py`, `routes.py`, `schemas.py`):** Expose hierarchical profile/state/checkpoint trees (`GET /api/profiles`), support creating a brand-new `t = 0` genesis savestate from any warehouse profile, switching between any existing state or warehouse profile, saving a checkpoint at current or scrubbed `sim_time`, loading/branching from any checkpoint (`POST /api/profiles/load` and checkpoint control endpoints), and querying full time-series statistics via `/timeline` and snapshot/statistics payloads.
4. **React UI — Unified Profile/State/Checkpoint Selector, Checkpoint Controls & Statistics Views (`ControlHeader.tsx`, `ReplayTimeline.tsx`, `useSimStore.ts`):** Upgrade the profile selection UI to display all warehouse profiles, their saved states, and branching checkpoints (with explicit option to create a brand-new `t = 0` savestate from any profile, switch between states/warehouses, or load/branch from any checkpoint), add UI actions to save checkpoints in time, and visualize the persisted per-item & aggregate inventory and active stations/TPO statistics in the frontend UI.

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

## Success Criteria (Milestone v5.0)
- [x] Existing `warehouse_sim` statistical order generation and YAML profiles behave identically with zero regressions.
- [x] Users can specify exact SKU + case orders and full statistical parameters for both immediate manual generation and automatic waves (`repeat_template` or `queued_sequence`), plus live automatic generation frequency (`order_arrival_interval_s`) and enable/disable state.
- [x] Backend API (`GET`/`PUT /orders/config`, `POST /orders/generate`) and React UI (`OrderGeneratorModal`) support all new controls cleanly with full `pytest` and Vitest/`tsc`/`vite build` verification.

## Success Criteria (Milestone v7.0)
- [x] Users can save named checkpoints at any point in simulation time (both live and historical replay timestamps) and load or branch from any checkpoint without destroying parent states or sibling branches.
- [x] The profile selector displays all warehouse profiles, their saved simulation states (with branch lineage), and their checkpoints, allowing the user to switch between any warehouse/state/checkpoint or explicitly create a brand-new `t = 0` genesis savestate from any profile.
- [x] Statistics are persisted across all time samples and branches for: (1) High Bay Reserve pallets per item and total sum, (2) SCP Picking Reserve cases per item and total sum, (3) active repacking stations at any time, (4) active TPOs at any given time, and (5) active picking stations at any given time.
- [x] All new statistics and checkpoint/branch capabilities are exposed via the FastAPI REST/WebSocket backend, rendered in the React Digital Twin UI, and verified by backend `pytest` and frontend Vitest/`tsc`/`vite build` suites.


### Milestone v8.0 (Current — `warehouse_sim` External/Procedural 10,000-SKU Catalogs & Section 5.1 Repacking Optimization YAML Export)
1. **External & Procedural SKU Catalog Configuration (`config_schema.py`, `warehouse_sim/config/catalogs/`):** Separate item/SKU lineups from warehouse configuration YAML files into dedicated catalog files referenced by profiles (preserving inline `items:` compatibility), with deterministic procedural archetype generation supporting **10,000+ SKUs** without manual per-item descriptions or definitions.
2. **10,000-SKU Scalability (`bootstrap.py`, `database.py`, `recorder.py`, `engine.py`, `frontend/`):** Bulk database seeding, bounded WebSocket/telemetry serialization, and searchable/paginated frontend views supporting 10,000-SKU profiles interactively.
3. **Section 5.1 Discrete Time-Bucket Repacking Optimization YAML Export (`sim_service.py`, `routes.py`, `main.py`, `frontend/`):** Export current warehouse state (live or scrubbed replay `sim_time`) as a `.yaml` file compatible with `simplified_warehouse_sim` Section 5.1 inbound format (`horizon` with `t_bucket_duration` and `t_max`, High Bay pallet inventory per item, repacking station count `max_stations_a`, bucketed planned picking order demands `pio_demand_o`, SCP reserve inventory `initial_inventory_i0` and size `total_capacity_s`/`safety_limit_s_lim`, and combined travel + repacking time `layer_proc_time_l`) across `SimulationManager`, FastAPI download endpoint, CLI, and React UI.

## Success Criteria (Milestone v8.0)
- [ ] Warehouse configuration YAMLs reference external SKU catalog files (while remaining backward-compatible with inline `items:`), and procedural archetype generation deterministically produces 10,000+ valid SKUs without per-item definitions or descriptions.
- [ ] 10,000-SKU simulation states bootstrap, execute, scrub, and stream within WebSocket frame budgets and render smoothly in the React Digital Twin UI.
- [ ] Exporting state at live or replay `sim_time` produces a valid Section 5.1 discrete time-bucket YAML containing High Bay pallet inventory, repacking station count, bucketed planned picking orders, SCP reserve inventory & capacity, and combined travel + repacking time per item, accessible via Python service, FastAPI download endpoint, CLI, and React UI.
- [ ] Backend `pytest` (including 10,000-SKU integration and `simplified_warehouse_sim` Section 5.1 validation round-trip) and frontend `tsc --noEmit` / Vitest / `vite build` pass with zero regressions.
