# STATE.md — Project Memory

> **Last Updated**: 2026-11-20 15:56
> **Milestone**: `v7.0` — Branching Checkpoints, Unified Profile/State/Checkpoint Selector & Extended Simulation Statistics (`warehouse_sim`)

## Current Position
- **Milestone**: `v7.0` — Branching Checkpoints, Unified Profile/State/Checkpoint Selector & Extended Simulation Statistics (`warehouse_sim`)
- **Phase**: 2 (completed)
- **Task**: All tasks complete (`01-PLAN.md`, `02-PLAN.md`, `03-PLAN.md`, `04-PLAN.md`)
- **Status**: Verified

## Last Session Summary
- Phase 1 executed across 3 waves (`3` plans, `9` tasks) and independently verified (`PASS`, `10/10` must-haves in `.gsd/phases/1/VERIFICATION.md`).
- Phase 2 executed across 4 waves (`4` plans, `10` tasks completed) and independently verified (`PASS`, `13/13` must-haves in `.gsd/phases/2/VERIFICATION.md`):
  - `.gsd/phases/2/01-PLAN.md` (`01-SUMMARY.md`, commits `7b3532c`, `76df8ee`, `f4e5da6`): Extended simulation statistics in `MovementRecorder` and snapshot payloads.
  - `.gsd/phases/2/02-PLAN.md` (`02-SUMMARY.md`, commits `a3e4373`, `68abe6b`, `d912d49`, `467cb05`): `SimulationManager` facade for lineage DTOs, historical checkpoints, branching, and extended metrics.
  - `.gsd/phases/2/03-PLAN.md` (`03-SUMMARY.md`, commits `f1bb5f1`, `0eb7d29`, `ed5009b`): FastAPI Pydantic schemas, `RunnerRegistry` hierarchy, `ProfileRunner` branching/checkpointing, and WebSocket state-switch coordination.
  - `.gsd/phases/2/04-PLAN.md` (`04-SUMMARY.md`, commits `a9a2d67`, `fa1f5d7`, `dda259b`, `fb728d8`): FastAPI REST endpoints and end-to-end Phase 2 integration and regression verification.

## In-Progress Work
- None (Phase 2 complete and verified).
- Files modified: Phase 2 deliverables committed; ready for Phase 3 planning.
- Tests status: Phase 2 targeted test suite and regressions verified passing in `.gsd/phases/2/VERIFICATION.md`.

## Blockers
- None.

## Context Dump

### Decisions Made
- **Non-destructive branching tree**: Loading/resuming a checkpoint (or saving/branching at a scrubbed replay timestamp) creates or activates a branched `SimulationState` (`parent_state_id`, `parent_checkpoint_id`) that preserves historical `MovementLog` and `TelemetrySample` rows up to time `t`, keeping the original branch and all checkpoints intact in the selector hierarchy.
- **Full-stack statistics persistence & display**: Persist the 5 time-series statistics (per-item and total High Bay pallets, per-item and total SCP Reserve cases, active repacking stations, active TPOs, active picking stations) in SQLite (`TelemetrySample`), expose via FastAPI endpoints (`/timeline` & state/statistics payloads), and display in the React UI.
- **Digest backward compatibility**: Exclude `parent_state_id` and `parent_checkpoint_id` from `compute_state_digest` and provide defaults on all new model/DTO columns so existing tests pass without modification.

### Files of Interest
- `.gsd/phases/2/VERIFICATION.md`: Independent Phase 2 verification report (`PASS`, `13/13` must-haves).
- `.gsd/phases/2/01-SUMMARY.md`, `.gsd/phases/2/02-SUMMARY.md`, `.gsd/phases/2/03-SUMMARY.md`, `.gsd/phases/2/04-SUMMARY.md`: Phase 2 execution summaries.
- `warehouse_sim/src/simulation/recorder.py`, `warehouse_sim/src/services/sim_service.py`, `warehouse_sim/backend/schemas.py`, `warehouse_sim/backend/runtime.py`, `warehouse_sim/backend/websocket.py`, `warehouse_sim/backend/routes.py`: Completed Phase 2 backend/service modules.

## Next Steps
1. Run `/plan 3` to create execution plans for Phase 3 (`Frontend Unified Profile/State/Checkpoint Selector & Save/Branch Controls`).
2. Run `/execute 3` to execute Phase 3.
