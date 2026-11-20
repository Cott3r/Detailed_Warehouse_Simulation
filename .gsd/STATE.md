# STATE.md — Project Memory

> **Last Updated**: 2026-11-20 14:49
> **Milestone**: `v7.0` — Branching Checkpoints, Unified Profile/State/Checkpoint Selector & Extended Simulation Statistics (`warehouse_sim`)

## Current Position
- **Milestone**: `v7.0` — Branching Checkpoints, Unified Profile/State/Checkpoint Selector & Extended Simulation Statistics (`warehouse_sim`)
- **Phase**: 1 (completed)
- **Task**: All tasks complete (`01-PLAN.md`, `02-PLAN.md`, `03-PLAN.md`)
- **Status**: Verified

## Last Session Summary
- Phase 1 executed successfully across 3 waves (`3` plans, `9` tasks completed) and independently verified (`PASS`, `10/10` must-haves in `.gsd/phases/1/VERIFICATION.md`):
  - `.gsd/phases/1/01-PLAN.md` (`01-SUMMARY.md`, commits `e0136e2`, `38ec869`, `04511b3`, `663e8a7`): Extended SQLModel schemas, SQLite auto-migrations, and `MovementRecorder` extended statistics persistence.
  - `.gsd/phases/1/02-PLAN.md` (`02-SUMMARY.md`, commits `a82b987`, `0811703`, `335f5cf`, `c097ce7`): Implemented checkpoint lineage, payload UUID remapping/normalization, replay history cloning, and non-destructive `StateRepository.branch_from_checkpoint`.
  - `.gsd/phases/1/03-PLAN.md` (`03-SUMMARY.md`, commits `ec55bcd`, `74c7439`, `1fb0c55`, `c2db8a2`): Integrated `SCPEngine` event-boundary statistics recording, historical checkpointing (`create_checkpoint_at_time`), and branching (`branch_from_checkpoint`, `branch_at_time`) with E2E tests.

## In-Progress Work
- None (Phase 1 complete and verified).
- Files modified: Phase 1 deliverables committed; ready for Phase 2 planning.
- Tests status: Phase 1 targeted test suite and regressions verified passing in `.gsd/phases/1/VERIFICATION.md`.

## Blockers
- None.

## Context Dump

### Decisions Made
- **Non-destructive branching tree**: Loading/resuming a checkpoint (or saving/branching at a scrubbed replay timestamp) creates or activates a branched `SimulationState` (`parent_state_id`, `parent_checkpoint_id`) that preserves historical `MovementLog` and `TelemetrySample` rows up to time `t`, keeping the original branch and all checkpoints intact in the selector hierarchy.
- **Full-stack statistics persistence & display**: Persist the 5 time-series statistics (per-item and total High Bay pallets, per-item and total SCP Reserve cases, active repacking stations, active TPOs, active picking stations) in SQLite (`TelemetrySample`), expose via FastAPI endpoints (`/timeline` & state/statistics payloads), and display in the React UI.
- **Digest backward compatibility**: Exclude `parent_state_id` and `parent_checkpoint_id` from `compute_state_digest` and provide defaults on all new model/DTO columns so existing tests pass without modification.

### Files of Interest
- `.gsd/phases/1/VERIFICATION.md`: Independent Phase 1 verification report (`PASS`, `10/10` must-haves).
- `.gsd/phases/1/01-SUMMARY.md`, `.gsd/phases/1/02-SUMMARY.md`, `.gsd/phases/1/03-SUMMARY.md`: Phase 1 execution summaries.
- `warehouse_sim/src/models.py`, `warehouse_sim/src/database.py`, `warehouse_sim/src/simulation/recorder.py`, `warehouse_sim/src/simulation/engine.py`: Completed Phase 1 core modules.

## Next Steps
1. Run `/plan 2` to create execution plans for Phase 2 (`Service Facade & FastAPI Endpoints for Checkpoints, Branching & Statistics`).
2. Run `/execute 2` to execute Phase 2.
