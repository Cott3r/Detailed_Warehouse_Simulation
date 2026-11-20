# STATE.md — Project Memory

> **Last Updated**: 2026-11-20 16:52
> **Milestone**: `v7.0` — Branching Checkpoints, Unified Profile/State/Checkpoint Selector & Extended Simulation Statistics (`warehouse_sim`)

## Current Position
- **Milestone**: `v7.0` — Branching Checkpoints, Unified Profile/State/Checkpoint Selector & Extended Simulation Statistics (`warehouse_sim`)
- **Phase**: 3 (completed)
- **Task**: All tasks complete (`01-PLAN.md`, `02-PLAN.md`, `03-PLAN.md`, `04-PLAN.md`)
- **Status**: Verified

## Last Session Summary
- Phase 1 executed across 3 waves (`3` plans, `9` tasks) and independently verified (`PASS`, `10/10` must-haves in `.gsd/phases/1/VERIFICATION.md`).
- Phase 2 executed across 4 waves (`4` plans, `10` tasks) and independently verified (`PASS`, `13/13` must-haves in `.gsd/phases/2/VERIFICATION.md`).
- Phase 3 executed across 4 waves (`4` plans, `10` tasks completed) and independently verified (`PASS`, `15/15` must-haves in `.gsd/phases/3/VERIFICATION.md`):
  - `.gsd/phases/3/01-PLAN.md` (`01-SUMMARY.md`, commits `bbe9bf9`, `dabe152`, `e931c9c`): Extended TypeScript wire contracts and REST API client for checkpoints, branching, and extended statistics.
  - `.gsd/phases/3/02-PLAN.md` (`02-SUMMARY.md`, commits `9db58dd`, `c33272b`, `1924b1a`, `a161647`): Added `t=0` savestate creation, live/replay checkpoints, non-destructive branching, timeline toggle, and WS state-switch sync in `useSimStore`.
  - `.gsd/phases/3/03-PLAN.md` (`03-SUMMARY.md`, commits `c3d78a9`, `830d356`, `e6e5889`, `f1361be`): Built hierarchical `ProfileStateSelector` popover and integrated Save Checkpoint and Timeline toggle controls in `ControlHeader`.
  - `.gsd/phases/3/04-PLAN.md` (`04-SUMMARY.md`, commits `ef905fa`, `ce8c9e0`, `8e3d920`): Added Save Checkpoint, Branch Here, and branch markers to `ReplayTimeline`, mounted collapsible drawer in `App`, and verified full frontend build.

## In-Progress Work
- None (Phase 3 complete and verified).
- Files modified: Phase 3 deliverables committed; ready for Phase 4 planning.
- Tests status: Phase 3 TypeScript check, Vitest suite, and Vite production build verified passing in `.gsd/phases/3/VERIFICATION.md`.

## Blockers
- None.

## Context Dump

### Decisions Made
- **Non-destructive branching tree**: Loading/resuming a checkpoint (or saving/branching at a scrubbed replay timestamp) creates or activates a branched `SimulationState` (`parent_state_id`, `parent_checkpoint_id`) that preserves historical `MovementLog` and `TelemetrySample` rows up to time `t`, keeping the original branch and all checkpoints intact in the selector hierarchy.
- **Full-stack statistics persistence & display**: Persist the 5 time-series statistics (per-item and total High Bay pallets, per-item and total SCP Reserve cases, active repacking stations, active TPOs, active picking stations) in SQLite (`TelemetrySample`), expose via FastAPI endpoints (`/timeline` & state/statistics payloads), and display in the React UI.
- **Digest backward compatibility**: Exclude `parent_state_id` and `parent_checkpoint_id` from `compute_state_digest` and provide defaults on all new model/DTO columns so existing tests pass without modification.

### Files of Interest
- `.gsd/phases/3/VERIFICATION.md`: Independent Phase 3 verification report (`PASS`, `15/15` must-haves).
- `.gsd/phases/3/01-SUMMARY.md`, `.gsd/phases/3/02-SUMMARY.md`, `.gsd/phases/3/03-SUMMARY.md`, `.gsd/phases/3/04-SUMMARY.md`: Phase 3 execution summaries.
- `warehouse_sim/frontend/src/types/warehouse.ts`, `warehouse_sim/frontend/src/services/api.ts`, `warehouse_sim/frontend/src/store/useSimStore.ts`, `warehouse_sim/frontend/src/components/ProfileStateSelector.tsx`, `warehouse_sim/frontend/src/components/ControlHeader.tsx`, `warehouse_sim/frontend/src/components/ReplayTimeline.tsx`, `warehouse_sim/frontend/src/App.tsx`: Completed Phase 3 frontend modules.

## Next Steps
1. Run `/plan 4` to create execution plans for Phase 4 (`Frontend Time-Series Statistics Visualization & End-to-End Verification`).
2. Run `/execute 4` to execute Phase 4.
