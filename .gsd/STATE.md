# STATE.md — Project Memory

> **Last Updated**: 2026-11-20 17:22
> **Milestone**: `v7.0` — Branching Checkpoints, Unified Profile/State/Checkpoint Selector & Extended Simulation Statistics (`warehouse_sim`)

## Current Position
- **Milestone**: `v7.0` — Branching Checkpoints, Unified Profile/State/Checkpoint Selector & Extended Simulation Statistics (`warehouse_sim`)
- **Phase**: 4 (Frontend Time-Series Statistics Visualization & End-to-End Verification)
- **Task**: Phase 4 planning complete (`01-PLAN.md`, `02-PLAN.md`, `03-PLAN.md`, `04-PLAN.md`, `05-PLAN.md`); ready for execution
- **Status**: Ready for execution

## Last Session Summary
- Phase 1 executed across 3 waves (`3` plans, `9` tasks) and independently verified (`PASS`, `10/10` must-haves in `.gsd/phases/1/VERIFICATION.md`).
- Phase 2 executed across 4 waves (`4` plans, `10` tasks) and independently verified (`PASS`, `13/13` must-haves in `.gsd/phases/2/VERIFICATION.md`).
- Phase 3 executed across 4 waves (`4` plans, `10` tasks) and independently verified (`PASS`, `15/15` must-haves in `.gsd/phases/3/VERIFICATION.md`).
- Completed Phase 4 research (`.gsd/phases/4/RESEARCH.md`) and authored & `plan-checker`-verified 5 Phase 4 execution plans across 5 waves:
  - `.gsd/phases/4/01-PLAN.md` (Wave 1, 3 tasks): Create pure statistics transformation/axis utilities and integrate `fetchStatistics` into `useSimStore` with LIVE/REPLAY/branch sync.
  - `.gsd/phases/4/02-PLAN.md` (Wave 2, 3 tasks): Build pure-SVG `StatisticsLineChart` and interactive `SkuFilterBar` components with behavioral and edge-case Vitest coverage.
  - `.gsd/phases/4/03-PLAN.md` (Wave 3, 2 tasks): Define `/statistics` route constant and implement `StatisticsPage` with 5 KPI cards, 3 filtered charts, and LIVE/REPLAY tests.
  - `.gsd/phases/4/04-PLAN.md` (Wave 4, 2 tasks): Mount `/statistics` route in `App`, add `ControlHeader` nav link and `WarehouseMap` KPI HUD badges, and update shell tests.
  - `.gsd/phases/4/05-PLAN.md` (Wave 5, 3 tasks): Execute full frontend `npm run verify`, isolated live FastAPI+Vite SPA smoke verification, and complete backend `pytest` suite.

## In-Progress Work
- None (Phase 4 plans verified and ready for execution).
- Files modified: `.gsd/phases/4/RESEARCH.md`, `.gsd/phases/4/01-PLAN.md`..`05-PLAN.md`, `.gsd/STATE.md`.
- Tests status: ready for `/execute 4`.

## Blockers
- None.

## Context Dump

### Decisions Made
- **Non-destructive branching tree**: Loading/resuming a checkpoint (or saving/branching at a scrubbed replay timestamp) creates or activates a branched `SimulationState` (`parent_state_id`, `parent_checkpoint_id`) that preserves historical `MovementLog` and `TelemetrySample` rows up to time `t`, keeping the original branch and all checkpoints intact in the selector hierarchy.
- **Full-stack statistics persistence & display**: Persist the 5 time-series statistics (per-item and total High Bay pallets, per-item and total SCP Reserve cases, active repacking stations, active TPOs, active picking stations) in SQLite (`TelemetrySample`), expose via FastAPI endpoints (`/timeline` & state/statistics payloads), and display in the React UI.
- **Digest backward compatibility**: Exclude `parent_state_id` and `parent_checkpoint_id` from `compute_state_digest` and provide defaults on all new model/DTO columns so existing tests pass without modification.

### Files of Interest
- `.gsd/phases/4/RESEARCH.md`: Phase 4 statistics visualization & E2E verification research findings.
- `.gsd/phases/4/01-PLAN.md`..`05-PLAN.md`: Phase 4 execution plans ready for `/execute 4`.
- `warehouse_sim/frontend/src/utils/statistics.ts`, `warehouse_sim/frontend/src/store/useSimStore.ts`, `warehouse_sim/frontend/src/components/statistics/StatisticsLineChart.tsx`, `warehouse_sim/frontend/src/components/statistics/SkuFilterBar.tsx`, `warehouse_sim/frontend/src/pages/StatisticsPage.tsx`, `warehouse_sim/frontend/src/components/WarehouseMap.tsx`, `warehouse_sim/frontend/src/components/ControlHeader.tsx`, `warehouse_sim/frontend/src/App.tsx`: Target files for Phase 4.

## Next Steps
1. Run `/execute 4` to execute Phase 4 plans and complete Milestone `v7.0`.
