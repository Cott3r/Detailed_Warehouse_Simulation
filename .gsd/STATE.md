# STATE.md — Project Memory

> **Last Updated**: 2026-11-20 14:04
> **Milestone**: `v7.0` — Branching Checkpoints, Unified Profile/State/Checkpoint Selector & Extended Simulation Statistics (`warehouse_sim`)

## Current Position
- **Milestone**: `v7.0` — Branching Checkpoints, Unified Profile/State/Checkpoint Selector & Extended Simulation Statistics (`warehouse_sim`)
- **Phase**: 1 (Branching Checkpoints & Extended Statistics Persistence Core)
- **Task**: Phase 1 planning complete (`01-PLAN.md`, `02-PLAN.md`, `03-PLAN.md`); execution not started yet
- **Status**: Paused at 2026-11-20 14:04

## Last Session Summary
- Defined Milestone `v7.0` (`4` phases) in `.gsd/SPEC.md` and `.gsd/ROADMAP.md`.
- Archived `v6.0` Phase 1 artifacts into `.gsd/milestones/v6.0/1/`.
- Completed Phase 1 research (`.gsd/phases/1/RESEARCH.md`) and authored & verified 3 Phase 1 execution plans across 3 waves:
  - `.gsd/phases/1/01-PLAN.md` (Wave 1, 3 tasks): Extend SQLModel schemas, SQLite auto-migrations, and `MovementRecorder` extended statistics persistence.
  - `.gsd/phases/1/02-PLAN.md` (Wave 2, 3 tasks): Implement checkpoint lineage, payload UUID remapping, replay history cloning, and non-destructive branching in `StateRepository`.
  - `.gsd/phases/1/03-PLAN.md` (Wave 3, 3 tasks): Integrate `SCPEngine` event-boundary statistics recording, historical checkpointing, and branching with end-to-end tests.

## In-Progress Work
- None (all planning artifacts committed cleanly).
- Files modified: none pending in code/docs.
- Tests status: ready for Phase 1 execution.

## Blockers
- None.

## Context Dump

### Decisions Made
- **Non-destructive branching tree**: Loading/resuming a checkpoint (or saving/branching at a scrubbed replay timestamp) creates or activates a branched `SimulationState` (`parent_state_id`, `parent_checkpoint_id`) that preserves historical `MovementLog` and `TelemetrySample` rows up to time `t`, keeping the original branch and all checkpoints intact in the selector hierarchy.
- **Full-stack statistics persistence & display**: Persist the 5 time-series statistics (per-item and total High Bay pallets, per-item and total SCP Reserve cases, active repacking stations, active TPOs, active picking stations) in SQLite (`TelemetrySample`), expose via FastAPI endpoints (`/timeline` & state/statistics payloads), and display in the React UI.
- **Digest backward compatibility**: Exclude `parent_state_id` and `parent_checkpoint_id` from `compute_state_digest` and provide defaults on all new model/DTO columns so existing tests pass without modification.

### Files of Interest
- `.gsd/phases/1/RESEARCH.md`: Detailed codebase research for Phase 1.
- `.gsd/phases/1/01-PLAN.md`, `.gsd/phases/1/02-PLAN.md`, `.gsd/phases/1/03-PLAN.md`: Phase 1 execution plans ready for `/execute 1`.
- `warehouse_sim/src/models.py`, `warehouse_sim/src/database.py`, `warehouse_sim/src/simulation/recorder.py`, `warehouse_sim/src/simulation/engine.py`: Target files for Phase 1.

## Next Steps
1. Run `/execute 1` to execute Phase 1 plans (`01-PLAN.md` → `02-PLAN.md` → `03-PLAN.md`).
2. Run `/verify 1` to validate Phase 1 against its must-haves.
3. Run `/plan 2` to plan Phase 2 (`Service Facade & FastAPI Endpoints for Checkpoints, Branching & Statistics`).
