# ROADMAP.md

> **Current Milestone**: `v7.0` — Branching Checkpoints, Unified Profile/State/Checkpoint Selector & Extended Simulation Statistics (`warehouse_sim`)
> **Goal**: Enable users to save, load, and branch checkpoints in time across any warehouse profile or simulation state (including creating a brand-new `t = 0` genesis savestate from any profile), display branching states and checkpoints together with profile selection in the UI, and persist & surface full time-series statistics for per-item and total High Bay Reserve pallets, per-item and total SCP Reserve cases, active repacking stations, active transport orders (TPOs), and active picking stations at any simulation time.

## Must-Haves
- [x] **Branching Checkpoints & History Cloning (`models.py`, `database.py`, `engine.py`)**: Persist state/checkpoint branch lineage (`parent_state_id`, `parent_checkpoint_id`), allow saving checkpoints at any point in time (live or scrubbed replay `sim_time`), and support non-destructive branching from any checkpoint into a new `SimulationState` that clones entity state, PRNG/event queue, `MovementLog` history, and `TelemetrySample` statistics up to the checkpoint's `sim_time` while preserving the original state and checkpoints.
- [x] **Extended Time-Series Statistics Persistence (`models.py`, `recorder.py`, `engine.py`)**: Save and reconstruct at every telemetry sample / event boundary and checkpoint:
  - High Bay Reserve pallets for each item (`item_number`) as well as the total sum
  - SCP Picking Reserve cases for each item (`item_number`) as well as the total sum
  - Active repacking stations count at any time
  - Active transport orders (TPOs) count at any given time
  - Active picking stations count at any given time
- [x] **Unified Profile, Savestate & Checkpoint API (`sim_service.py`, `runtime.py`, `routes.py`, `schemas.py`)**: Expose the full hierarchy of warehouse profiles, branched simulation states, and checkpoints (`GET /api/profiles`), support explicitly creating a brand-new `t = 0` savestate from any profile, switching between any saved state or warehouse, saving checkpoints at live or replay `sim_time`, loading/branching from any checkpoint, and serving the extended time-series statistics via `/timeline` and snapshot/statistics payloads.
- [x] **Frontend Profile/State/Checkpoint Selector, Save/Branch Controls & Statistics UI (`ControlHeader.tsx`, `ReplayTimeline.tsx`, `useSimStore.ts`)**: Upgrade the profile selection UI to display profiles, states, and branching checkpoints together (allowing switching between any warehouse, state, or checkpoint, plus creating a brand-new `t = 0` savestate from any profile), provide intuitive Save Checkpoint / Branch Checkpoint controls in live and replay modes, and display the 5 new time-series statistics (per-item & total High Bay pallets, per-item & total SCP Reserve cases, active repacking stations, active TPOs, active picking stations) in the frontend UI.
- [x] **Tests & Build Verification**: Comprehensive backend `pytest` unit/integration tests and frontend Vitest, `tsc --noEmit`, and `vite build` verification with zero regressions.
- [ ] **Staggered Batch Picking Order Scheduling & Concurrency Control (`pio_generator.py`, `sim_service.py`, `schemas.py`, `OrderGeneratorModal.tsx`)**: Support staggering generated PIO batch start (`planned_start_time`) and finish (`planned_end_time`) times progressively across waves/slots, with a configurable concurrency limit controlling how many generated picking orders run at the same time.

## Nice-to-Haves
- [x] Visual branch badge / parent checkpoint indicator in the selector and timeline markers, plus interactive item filter pills on the per-item High Bay Pallets and SCP Reserve Cases statistics charts.

## Phases

### Phase 1: Branching Checkpoints & Extended Statistics Persistence Core
**Status**: ✅ Complete
**Objective**: Extend `SimulationState`, `SimulationCheckpoint`, and `TelemetrySample` schemas and SQLite auto-migrations in `models.py` and `database.py` to store branch lineage (`parent_state_id`, `parent_checkpoint_id`) and the 5 required statistics series (per-item & total High Bay pallets, per-item & total SCP Reserve cases, active repacking stations, active TPOs, active picking stations); update `MovementRecorder`, `StateRepository`, and `SCPEngine` so statistics are recorded accurately across simulation events and historical `MovementLog`/`TelemetrySample` data is cloned when branching from any checkpoint or timestamp `t`.

### Phase 2: Service Facade & FastAPI Endpoints for Checkpoints, Branching & Statistics
**Status**: ✅ Complete
**Objective**: Extend `SimulationManager`, `ProfileRunner`, `RunnerRegistry`, and FastAPI routes/schemas (`GET /api/profiles`, `POST /api/profiles/load`, `POST /api/simulation/{profile_id}/control`, `GET /api/simulation/{profile_id}/timeline`, and state/checkpoint endpoints) to support creating a brand-new `t = 0` savestate from any profile, switching between any profile or state, saving a checkpoint at current or historical `sim_time`, branching/loading from any checkpoint, and returning full per-item and aggregate statistics series.

### Phase 3: Frontend Unified Profile/State/Checkpoint Selector & Save/Branch Controls
**Status**: ✅ Complete
**Objective**: Update TypeScript contracts (`warehouse.ts`), API client (`api.ts`), Zustand store (`useSimStore.ts`), `ControlHeader.tsx`, and `ReplayTimeline.tsx` so users can save checkpoints in time, view the full branching hierarchy of profiles, states, and checkpoints in the profile selector, switch between any warehouse/state/checkpoint, branch from a checkpoint in time, or launch a brand-new `t = 0` savestate from any profile.

### Phase 4: Frontend Time-Series Statistics Visualization & End-to-End Verification
**Status**: ✅ Complete
**Objective**: Build and integrate frontend visualization for the 5 persisted statistics (per-item and total High Bay Reserve pallets, per-item and total SCP Reserve cases, active repacking stations, active TPOs, and active picking stations over time), and run full backend `pytest`, frontend Vitest, `tsc --noEmit`, `vite build`, and live verification.

### Phase 5: Staggered Batch Picking Order Scheduling & Concurrency Control
**Status**: ⬜ Not Started
**Objective**: Extend batch Picking Order (PIO) generation (`pio_generator.py`, `sim_service.py`, `runtime.py`, `schemas.py`, `routes.py`, `warehouse.ts`, and `OrderGeneratorModal.tsx`) so generated picking orders can be scheduled with increasingly later start and finish times, with a configurable limit on how many generated picking orders run concurrently at the same time, backed by full backend `pytest` and frontend Vitest/`tsc`/`vite build` verification.
**Depends on**: Phase 4

## Archived Milestones
- **`v1.0`** — Simulation Core, PIO Generator, Service Facade & CLI (`Phases 1–4`, `67/67` must-haves verified). See [.gsd/milestones/v1.0-SUMMARY.md](milestones/v1.0-SUMMARY.md).
- **`v2.0`** — Historical Replay Recorder, FastAPI Backend & React Digital Twin Webpage (`Phases 1–5`, `81/81` must-haves verified). See [.gsd/milestones/v2.0-SUMMARY.md](milestones/v2.0-SUMMARY.md).
- **`v3.0`** — Parallel Corridor Lanes, Simplified Zone Overview, Zone Detail Routes & Order Timeline (`Phases 1–5`, `66/66` must-haves verified). See [.gsd/milestones/v3.0-SUMMARY.md](milestones/v3.0-SUMMARY.md).
- **`v4.0`** — Simplified Discrete-Bucket Warehouse Simulator (`./simplified_warehouse_sim`, `Phases 1–4`, `37/37` must-haves verified). See [.gsd/milestones/v4.0-SUMMARY.md](milestones/v4.0-SUMMARY.md).
- **`v5.0`** — Modifiable & Exact Picking Order (PIO) Generation (`warehouse_sim`, `Phases 1–4`, `54/54` must-haves verified). See [.gsd/milestones/v5.0-SUMMARY.md](milestones/v5.0-SUMMARY.md).
- **`v6.0`** — Multi-Lane & Multi-Instance Order Timeline (`warehouse_sim`, `Phase 1`, `12/12` must-haves verified).
