# STATE.md — Project Memory

> **Last Updated**: 2026-11-20 15:01
> **Milestone**: `v7.0` — Branching Checkpoints, Unified Profile/State/Checkpoint Selector & Extended Simulation Statistics (`warehouse_sim`)

## Current Position
- **Milestone**: `v7.0` — Branching Checkpoints, Unified Profile/State/Checkpoint Selector & Extended Simulation Statistics (`warehouse_sim`)
- **Phase**: 2 (Service Facade & FastAPI Endpoints for Checkpoints, Branching & Statistics)
- **Task**: Phase 2 planning complete (`01-PLAN.md`, `02-PLAN.md`, `03-PLAN.md`, `04-PLAN.md`); ready for execution
- **Status**: Ready for execution

## Last Session Summary
- Phase 1 executed across 3 waves (`3` plans, `9` tasks) and independently verified (`PASS`, `10/10` must-haves in `.gsd/phases/1/VERIFICATION.md`).
- Completed Phase 2 research (`.gsd/phases/2/RESEARCH.md`) and authored & `plan-checker`-verified 4 Phase 2 execution plans across 4 waves:
  - `.gsd/phases/2/01-PLAN.md` (Wave 1, 2 tasks): Extended simulation statistics in `MovementRecorder` and snapshot payloads.
  - `.gsd/phases/2/02-PLAN.md` (Wave 2, 3 tasks): `SimulationManager` facade for lineage DTOs, historical checkpoints, branching, and extended metrics.
  - `.gsd/phases/2/03-PLAN.md` (Wave 3, 2 tasks): FastAPI Pydantic schemas, `RunnerRegistry` hierarchy, `ProfileRunner` branching/checkpointing, and WebSocket state-switch coordination.
  - `.gsd/phases/2/04-PLAN.md` (Wave 4, 3 tasks): FastAPI REST endpoints and end-to-end Phase 2 integration and regression verification.

## In-Progress Work
- None (Phase 2 plans verified and ready for execution).
- Files modified: `.gsd/phases/2/RESEARCH.md`, `.gsd/phases/2/01-PLAN.md`..`04-PLAN.md`, `.gsd/STATE.md`.
- Tests status: ready for `/execute 2`.

## Blockers
- None.

## Context Dump

### Decisions Made
- **Non-destructive branching tree**: Loading/resuming a checkpoint (or saving/branching at a scrubbed replay timestamp) creates or activates a branched `SimulationState` (`parent_state_id`, `parent_checkpoint_id`) that preserves historical `MovementLog` and `TelemetrySample` rows up to time `t`, keeping the original branch and all checkpoints intact in the selector hierarchy.
- **Full-stack statistics persistence & display**: Persist the 5 time-series statistics (per-item and total High Bay pallets, per-item and total SCP Reserve cases, active repacking stations, active TPOs, active picking stations) in SQLite (`TelemetrySample`), expose via FastAPI endpoints (`/timeline` & state/statistics payloads), and display in the React UI.
- **Digest backward compatibility**: Exclude `parent_state_id` and `parent_checkpoint_id` from `compute_state_digest` and provide defaults on all new model/DTO columns so existing tests pass without modification.

### Files of Interest
- `.gsd/phases/2/RESEARCH.md`: Phase 2 backend research findings.
- `.gsd/phases/2/01-PLAN.md`, `.gsd/phases/2/02-PLAN.md`, `.gsd/phases/2/03-PLAN.md`, `.gsd/phases/2/04-PLAN.md`: Phase 2 execution plans ready for `/execute 2`.
- `warehouse_sim/src/simulation/recorder.py`, `warehouse_sim/src/services/sim_service.py`, `warehouse_sim/backend/schemas.py`, `warehouse_sim/backend/runtime.py`, `warehouse_sim/backend/routes.py`: Target files for Phase 2.

## Next Steps
1. Run `/execute 2` to execute Phase 2 plans.
2. Run `/verify 2` (or verify automatically via `/execute 2`).
3. Run `/plan 3` to plan Phase 3 (`Frontend Unified Profile/State/Checkpoint Selector & Save/Branch Controls`).
