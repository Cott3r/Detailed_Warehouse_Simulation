# STATE.md — Project Memory

> **Last Updated**: 2026-11-20 16:21
> **Milestone**: `v7.0` — Branching Checkpoints, Unified Profile/State/Checkpoint Selector & Extended Simulation Statistics (`warehouse_sim`)

## Current Position
- **Milestone**: `v7.0` — Branching Checkpoints, Unified Profile/State/Checkpoint Selector & Extended Simulation Statistics (`warehouse_sim`)
- **Phase**: 3 (Frontend Unified Profile/State/Checkpoint Selector & Save/Branch Controls)
- **Task**: Phase 3 planning complete (`01-PLAN.md`, `02-PLAN.md`, `03-PLAN.md`, `04-PLAN.md`); ready for execution
- **Status**: Ready for execution

## Last Session Summary
- Phase 1 executed across 3 waves (`3` plans, `9` tasks) and independently verified (`PASS`, `10/10` must-haves in `.gsd/phases/1/VERIFICATION.md`).
- Phase 2 executed across 4 waves (`4` plans, `10` tasks) and independently verified (`PASS`, `13/13` must-haves in `.gsd/phases/2/VERIFICATION.md`).
- Completed Phase 3 research (`.gsd/phases/3/RESEARCH.md`) and authored & `plan-checker`-verified 4 Phase 3 execution plans across 4 waves:
  - `.gsd/phases/3/01-PLAN.md` (Wave 1, 2 tasks): Extend TypeScript wire contracts (including extended statistics) and REST API client for checkpoints and branching.
  - `.gsd/phases/3/02-PLAN.md` (Wave 2, 3 tasks): Add `t=0` savestate creation, live/replay checkpoints, non-destructive branching, timeline toggle, and WS state-switch sync in `useSimStore`.
  - `.gsd/phases/3/03-PLAN.md` (Wave 3, 3 tasks): Build hierarchical `ProfileStateSelector` popover and integrate Save Checkpoint and Timeline toggle controls in `ControlHeader`.
  - `.gsd/phases/3/04-PLAN.md` (Wave 4, 2 tasks): Add Save Checkpoint, Branch Here, and branch markers to `ReplayTimeline`, mount collapsible drawer in `App`, and verify full frontend build.

## In-Progress Work
- None (Phase 3 plans verified and ready for execution).
- Files modified: `.gsd/phases/3/RESEARCH.md`, `.gsd/phases/3/01-PLAN.md`..`04-PLAN.md`, `.gsd/STATE.md`.
- Tests status: ready for `/execute 3`.

## Blockers
- None.

## Context Dump

### Decisions Made
- **Non-destructive branching tree**: Loading/resuming a checkpoint (or saving/branching at a scrubbed replay timestamp) creates or activates a branched `SimulationState` (`parent_state_id`, `parent_checkpoint_id`) that preserves historical `MovementLog` and `TelemetrySample` rows up to time `t`, keeping the original branch and all checkpoints intact in the selector hierarchy.
- **Full-stack statistics persistence & display**: Persist the 5 time-series statistics (per-item and total High Bay pallets, per-item and total SCP Reserve cases, active repacking stations, active TPOs, active picking stations) in SQLite (`TelemetrySample`), expose via FastAPI endpoints (`/timeline` & state/statistics payloads), and display in the React UI.
- **Digest backward compatibility**: Exclude `parent_state_id` and `parent_checkpoint_id` from `compute_state_digest` and provide defaults on all new model/DTO columns so existing tests pass without modification.

### Files of Interest
- `.gsd/phases/3/RESEARCH.md`: Phase 3 frontend research findings.
- `.gsd/phases/3/01-PLAN.md`, `.gsd/phases/3/02-PLAN.md`, `.gsd/phases/3/03-PLAN.md`, `.gsd/phases/3/04-PLAN.md`: Phase 3 execution plans ready for `/execute 3`.
- `warehouse_sim/frontend/src/types/warehouse.ts`, `warehouse_sim/frontend/src/services/api.ts`, `warehouse_sim/frontend/src/store/useSimStore.ts`, `warehouse_sim/frontend/src/components/ControlHeader.tsx`, `warehouse_sim/frontend/src/components/ReplayTimeline.tsx`, `warehouse_sim/frontend/src/App.tsx`: Target files for Phase 3.

## Next Steps
1. Run `/execute 3` to execute Phase 3 plans.
2. Run `/plan 4` to plan Phase 4 (`Frontend Time-Series Statistics Visualization & End-to-End Verification`).
