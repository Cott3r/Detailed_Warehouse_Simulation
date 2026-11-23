# STATE.md — Project Memory

> **Last Updated**: 2026-11-23 12:26
> **Milestone**: `v7.0` — Branching Checkpoints, Unified Profile/State/Checkpoint Selector & Extended Simulation Statistics (`warehouse_sim`)

## Current Position
- **Milestone**: `v7.0` — Branching Checkpoints, Unified Profile/State/Checkpoint Selector & Extended Simulation Statistics (`warehouse_sim`)
- **Phase**: 5 (Staggered Batch Picking Order Scheduling & Concurrency Control)
- **Task**: Phase 5 planning complete (`01-PLAN.md`, `02-PLAN.md`, `03-PLAN.md`, `04-PLAN.md`, `05-PLAN.md`); ready for execution
- **Status**: Ready for execution

## Last Session Summary
- Phase 1 executed across 3 waves (`3` plans, `9` tasks) and independently verified (`PASS`, `10/10` must-haves in `.gsd/phases/1/VERIFICATION.md`).
- Phase 2 executed across 4 waves (`4` plans, `10` tasks) and independently verified (`PASS`, `13/13` must-haves in `.gsd/phases/2/VERIFICATION.md`).
- Phase 3 executed across 4 waves (`4` plans, `10` tasks) and independently verified (`PASS`, `15/15` must-haves in `.gsd/phases/3/VERIFICATION.md`).
- Phase 4 executed across 5 waves (`5` plans, `13` tasks) and independently verified (`PASS`, `12/12` must-haves in `.gsd/phases/4/VERIFICATION.md`):
  - Frontend verification (`npm --prefix warehouse_sim/frontend run verify`): `tsc --noEmit` (0 errors), `vitest run` (`24` test files, `330` tests passed), `vite build` (`1525` modules transformed).
  - Live isolated FastAPI + WebSocket + Vite preview SPA smoke verification (`/`, `/statistics`, `/api/health`, `/api/profiles`, genesis `t = 0`, checkpoints, branching, `LIVE`/`REPLAY` statistics parity, WebSocket `extended_statistics`) passed with `warehouse_sim/src/data/warehouse_sim.db` unchanged.
  - Full backend `pytest` suite (`warehouse_sim/.venv/bin/pytest warehouse_sim/tests -v`): `383 passed` across all `27` test modules.
- Added Phase 5 (`Staggered Batch Picking Order Scheduling & Concurrency Control`) to `.gsd/ROADMAP.md` and recorded design decisions in `.gsd/DECISIONS.md`.
- Completed Phase 5 research (`.gsd/phases/5/RESEARCH.md`) and authored & `plan-checker`-verified 5 Phase 5 execution plans across 3 waves:
  - `.gsd/phases/5/01-PLAN.md` (Wave 1, 2 tasks): Core duration-packed virtual concurrency lane scheduler in `pio_generator.py` + unit tests.
  - `.gsd/phases/5/02-PLAN.md` (Wave 2, 3 tasks): Service facade, FastAPI schemas/routes, `SCPScheduler` progression & API/schema integration tests.
  - `.gsd/phases/5/03-PLAN.md` (Wave 1, 2 tasks): Frontend TypeScript DTO contracts, pure schedule preview utility & unit/API serialization tests.
  - `.gsd/phases/5/04-PLAN.md` (Wave 2, 2 tasks): `OrderGeneratorModal` Manual-tab concurrency controls, live preview, station hint & Vitest tests.
  - `.gsd/phases/5/05-PLAN.md` (Wave 3, 2 tasks): E2E staggered batch test, frontend verify, isolated `/tmp` live smoke check & full `pytest` suite.

## In-Progress Work
- None (Phase 5 plans verified and ready for execution).
- Tests status: ready for `/execute 5`.

## Blockers
- None.

## Context Dump

### Decisions Made
- **Non-destructive branching tree**: Loading/resuming a checkpoint (or saving/branching at a scrubbed replay timestamp) creates or activates a branched `SimulationState` (`parent_state_id`, `parent_checkpoint_id`) that preserves historical `MovementLog` and `TelemetrySample` rows up to time `t`, keeping the original branch and all checkpoints intact in the selector hierarchy.
- **Full-stack statistics persistence & display**: Persist the 5 time-series statistics (per-item and total High Bay pallets, per-item and total SCP Reserve cases, active repacking stations, active TPOs, active picking stations) in SQLite (`TelemetrySample`), expose via FastAPI endpoints (`/timeline` & state/statistics payloads), and display in the React UI.
- **Digest backward compatibility**: Exclude `parent_state_id` and `parent_checkpoint_id` from `compute_state_digest` and provide defaults on all new model/DTO columns so existing tests pass without modification.

### Files of Interest
- `.gsd/phases/4/01-SUMMARY.md`..`05-SUMMARY.md` & `.gsd/phases/4/VERIFICATION.md`: Phase 4 execution summaries and independent verification report (`12/12` must-haves).
- `warehouse_sim/frontend/src/utils/statistics.ts`, `warehouse_sim/frontend/src/store/useSimStore.ts`, `warehouse_sim/frontend/src/components/statistics/StatisticsLineChart.tsx`, `warehouse_sim/frontend/src/components/statistics/SkuFilterBar.tsx`, `warehouse_sim/frontend/src/pages/StatisticsPage.tsx`, `warehouse_sim/frontend/src/components/WarehouseMap.tsx`, `warehouse_sim/frontend/src/components/ControlHeader.tsx`, `warehouse_sim/frontend/src/App.tsx`: Phase 4 implementation files.

## Next Steps
1. Run `/execute 5` to execute Phase 5 plans.
