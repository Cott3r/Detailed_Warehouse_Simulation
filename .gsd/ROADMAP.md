# ROADMAP.md

> **Current Phase**: Phase 1 (Complete)
> **Milestone**: `v4.0` — Simplified Warehouse Simulator (`./simplified_warehouse_sim`)

## Archived Milestones
- **`v1.0`** — Simulation Core, PIO Generator, Service Facade & CLI (`Phases 1–4`, `67/67` must-haves verified). See [.gsd/milestones/v1.0-SUMMARY.md](milestones/v1.0-SUMMARY.md).
- **`v2.0`** — Historical Replay Recorder, FastAPI Backend & React Digital Twin Webpage (`Phases 1–5`, `81/81` must-haves verified). See [.gsd/milestones/v2.0-SUMMARY.md](milestones/v2.0-SUMMARY.md).
- **`v3.0`** — Parallel Corridor Lanes, Simplified Zone Overview, Zone Detail Routes & Order Timeline (`Phases 1–5`, `66/66` must-haves verified). See [.gsd/milestones/v3.0-SUMMARY.md](milestones/v3.0-SUMMARY.md).

## Must-Haves (from SPEC v4.0)
- [x] Pydantic v2 Inbound (Section 5.1) & Outbound (Section 5.2) schemas, Section 2.5 pre-computation ($CO_{i,t}, NS_{i,t}^{pre}$), and all 5 Section 4 pre-flight validation checks with structured error codes
- [ ] Outbound schedule verifier enforcing all Section 3 physical/mathematical constraints and evaluating objective $J$
- [ ] Discrete time-bucket simulation engine supporting both single-shot ($1..T_{max}$) and rolling-horizon ($M \le T_{max}$ buckets/step) state evolution
- [ ] External Python optimizer CLI adapter (`CLISolverAdapter`) + deterministic test/static adapters + rolling-horizon orchestrator
- [ ] CLI runner, Section 5.1/5.2 reference scenarios, and comprehensive `pytest` verification suite under `./simplified_warehouse_sim`

## Phases

### Phase 1: Inbound/Outbound Schemas, Pre-Computation & Pre-Flight Validation
**Status**: ✅ Complete
**Objective**: Establish `./simplified_warehouse_sim` package layout, exact Pydantic v2 Inbound/Outbound JSON schemas (`1..T_max` bucket indexing), Section 2.5 pre-computation ($CO_{i,t}, NS_{i,t}^{pre}$), and all 5 Section 4 pre-flight checks with structured validation error codes.
**Requirements**: `REQ-V4-01`, `REQ-V4-02`, `REQ-V4-03`

### Phase 2: Outbound Schedule Verifier & Discrete Time-Bucket Simulation Engine
**Status**: ⬜ Not Started
**Objective**: Implement full Section 3 outbound schedule constraint verification, objective $J$ calculation, and the discrete time-bucket simulation engine supporting single-shot and rolling-horizon state updates.
**Requirements**: `REQ-V4-04`, `REQ-V4-05`

### Phase 3: External CLI Optimizer Adapter & Rolling-Horizon Orchestrator
**Status**: ⬜ Not Started
**Objective**: Implement the subprocess-based `CLISolverAdapter` for invoking the external Python optimizer via CLI, static JSON / deterministic stub adapters for standalone verification, and the end-to-end rolling-horizon orchestrator.
**Requirements**: `REQ-V4-06`, `REQ-V4-07`

### Phase 4: CLI Runner, Reference Scenarios & Full Compliance Verification
**Status**: ⬜ Not Started
**Objective**: Deliver the user-facing CLI runner, Section 5.1/5.2 reference scenario fixtures (`SKU_A`/`SKU_B`) and rolling-horizon scenario configs, and a complete `pytest` verification suite covering all requirements in `warehouse_solver_interface_requirements.md`.
**Requirements**: `REQ-V4-08`, `REQ-V4-09`
