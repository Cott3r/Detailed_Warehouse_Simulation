# ROADMAP.md

> **Current Milestone**: `v8.0` — Scalable External/Procedural SKU Catalogs & Repacking Optimization YAML Export (`warehouse_sim`)
> **Goal**: Decouple item/SKU lineups from warehouse configuration YAMLs into dedicated external catalog files with deterministic procedural archetype generation scaling smoothly to **10,000+ SKUs**, and add a full-stack **Section 5.1 discrete time-bucket YAML state export** capturing High Bay pallet inventory, repacking station counts, bucketed planned picking orders, SCP reserve inventory/capacity, and combined travel + repacking times for repacking planning optimization.

## Must-Haves
- [ ] **External & Procedural SKU Catalog Configuration (`config_schema.py`, `warehouse_sim/config/catalogs/`)**: Support referencing a separate SKU catalog YAML file from warehouse profiles (while keeping backward compatibility for inline `items:`), implement a deterministic procedural item-archetype generator supporting **10,000+ SKUs** without manual per-item descriptions/definitions, migrate `default_warehouse.yaml`, `default_warehouse_zero_reserve.yaml`, and `high_throughput_warehouse.yaml` to external catalog files, and provide a 10,000-SKU reference profile/catalog.
- [ ] **10,000-SKU Scalability & Performance (`bootstrap.py`, `database.py`, `recorder.py`, `engine.py`, `frontend/`)**: Optimize bulk SQLite state seeding, bounded WebSocket/telemetry payload sizing (<64 KB WS frame budget), and searchable/paginated/virtualized frontend UI views so 10,000-SKU simulations initialize, step, scrub, and render smoothly.
- [ ] **Section 5.1 Discrete Time-Bucket Repacking Optimization YAML Export (Backend & CLI)**: Export current warehouse state (at live `sim_time` or scrubbed replay timestamp `t`) as a `.yaml` file compatible with `simplified_warehouse_sim` Section 5.1 inbound format (`run_metadata`, `horizon` with configurable `t_bucket_duration` & `t_max`, `warehouse_config` with SCP reserve size `total_capacity_s`, `safety_limit_s_lim`, and repacking stations `max_stations_a`, `policy`, and per-item `items` mapping High Bay pallet inventory, `cases_per_pallet_cpp`, `cases_per_layer_cpl`, current SCP reserve `initial_inventory_i0`, bucketed planned picking order demands `pio_demand_o`, and combined travel + repacking time `layer_proc_time_l`) via `SimulationManager`, FastAPI `.yaml` download endpoint, and CLI option.
- [ ] **Frontend Export Controls & End-to-End Verification**: Add React UI export controls (supporting `t_bucket_duration`, `t_max`, and optional safety/policy overrides in both live and replay modes), verify backend `pytest` coverage (including 10,000-SKU procedural catalog integration & `simplified_warehouse_sim` Section 5.1 schema round-trip validation), and pass frontend `tsc --noEmit`, Vitest, and `vite build` with zero regressions.

## Phases

### Phase 1: External & Procedural SKU Catalog Schema & Generator
**Status**: ⬜ Not Started
**Objective**: Decouple item lineups into external catalog YAML files referenced by warehouse profiles, implement deterministic procedural item-archetype generation scaling to 10,000+ SKUs without per-item descriptions/definitions, preserve inline `items:` backward compatibility, migrate existing warehouse YAMLs, and add a 10,000-SKU reference profile/catalog with unit tests.

### Phase 2: 10,000-SKU Engine, Persistence, Telemetry & UI Scalability
**Status**: ⬜ Not Started
**Objective**: Optimize bulk SQLite seeding (`bootstrap.py`, `database.py`), telemetry/snapshot reconstruction and WebSocket <64 KB frame budgets (`recorder.py`, `engine.py`, `runtime.py`), and frontend SKU selectors/charts/tables (`warehouse_sim/frontend/`) so 10,000-SKU simulations execute and render responsively.
**Depends on**: Phase 1

### Phase 3: Section 5.1 Discrete Time-Bucket Repacking Optimization YAML Export (Backend & CLI)
**Status**: ⬜ Not Started
**Objective**: Implement the Section 5.1 discrete time-bucket YAML export builder (mapping High Bay pallet inventory, repacking station count, bucketed planned picking order demands, SCP reserve inventory & capacity, and combined travel + repacking time per item at live or scrubbed replay `sim_time`), expose it via `SimulationManager`, a FastAPI `.yaml` download endpoint, and a CLI command/flag, and verify schema compatibility with `simplified_warehouse_sim`.
**Depends on**: Phase 2

### Phase 4: Frontend Export Controls & End-to-End Verification
**Status**: ⬜ Not Started
**Objective**: Add the React UI export dialog/controls (`t_bucket_duration`, `t_max`, safety/policy parameters) for live and replay modes, add frontend Vitest coverage, run 10,000-SKU end-to-end simulation & YAML export verification, and run full backend/frontend verification suites.
**Depends on**: Phase 3

## Archived Milestones
- **`v1.0`** — Simulation Core, PIO Generator, Service Facade & CLI (`Phases 1–4`, `67/67` must-haves verified). See [.gsd/milestones/v1.0-SUMMARY.md](milestones/v1.0-SUMMARY.md).
- **`v2.0`** — Historical Replay Recorder, FastAPI Backend & React Digital Twin Webpage (`Phases 1–5`, `81/81` must-haves verified). See [.gsd/milestones/v2.0-SUMMARY.md](milestones/v2.0-SUMMARY.md).
- **`v3.0`** — Parallel Corridor Lanes, Simplified Zone Overview, Zone Detail Routes & Order Timeline (`Phases 1–5`, `66/66` must-haves verified). See [.gsd/milestones/v3.0-SUMMARY.md](milestones/v3.0-SUMMARY.md).
- **`v4.0`** — Simplified Discrete-Bucket Warehouse Simulator (`./simplified_warehouse_sim`, `Phases 1–4`, `37/37` must-haves verified). See [.gsd/milestones/v4.0-SUMMARY.md](milestones/v4.0-SUMMARY.md).
- **`v5.0`** — Modifiable & Exact Picking Order (PIO) Generation (`warehouse_sim`, `Phases 1–4`, `54/54` must-haves verified). See [.gsd/milestones/v5.0-SUMMARY.md](milestones/v5.0-SUMMARY.md).
- **`v6.0`** — Multi-Lane & Multi-Instance Order Timeline (`warehouse_sim`, `Phase 1`, `12/12` must-haves verified).
- **`v7.0`** — Branching Checkpoints, Unified Profile/State/Checkpoint Selector & Extended Simulation Statistics (`warehouse_sim`, `Phases 1–5`, `66/66` must-haves verified). See [.gsd/milestones/v7.0-SUMMARY.md](milestones/v7.0-SUMMARY.md).
