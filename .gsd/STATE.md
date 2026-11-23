# STATE.md — Project Memory

> **Last Updated**: 2026-11-23 14:17
> **Milestone**: `v7.0` — Branching Checkpoints, Unified Profile/State/Checkpoint Selector & Extended Simulation Statistics (`warehouse_sim`)

## Current Position
- **Milestone**: `v7.0` — Branching Checkpoints, Unified Profile/State/Checkpoint Selector & Extended Simulation Statistics (`warehouse_sim`)
- **Phase**: 5 (completed)
- **Task**: All tasks complete (Milestone `v7.0` Phases 1–5 complete)
- **Status**: Verified

## Last Session Summary
- Phase 1 executed across 3 waves (`3` plans, `9` tasks) and independently verified (`PASS`, `10/10` must-haves in `.gsd/phases/1/VERIFICATION.md`).
- Phase 2 executed across 4 waves (`4` plans, `10` tasks) and independently verified (`PASS`, `13/13` must-haves in `.gsd/phases/2/VERIFICATION.md`).
- Phase 3 executed across 4 waves (`4` plans, `10` tasks) and independently verified (`PASS`, `15/15` must-haves in `.gsd/phases/3/VERIFICATION.md`).
- Phase 4 executed across 5 waves (`5` plans, `13` tasks) and independently verified (`PASS`, `12/12` must-haves in `.gsd/phases/4/VERIFICATION.md`):
  - Frontend verification (`npm --prefix warehouse_sim/frontend run verify`): `tsc --noEmit` (0 errors), `vitest run` (`24` test files, `330` tests passed), `vite build` (`1525` modules transformed).
  - Live isolated FastAPI + WebSocket + Vite preview SPA smoke verification (`/`, `/statistics`, `/api/health`, `/api/profiles`, genesis `t = 0`, checkpoints, branching, `LIVE`/`REPLAY` statistics parity, WebSocket `extended_statistics`) passed with `warehouse_sim/src/data/warehouse_sim.db` unchanged.
  - Full backend `pytest` suite (`warehouse_sim/.venv/bin/pytest warehouse_sim/tests -v`): `383 passed` across all `27` test modules.
- Added Phase 5 (`Staggered Batch Picking Order Scheduling & Concurrency Control`) to `.gsd/ROADMAP.md` and recorded design decisions in `.gsd/DECISIONS.md`.
- Phase 5 executed across 3 waves (`5` plans, `11` tasks) and independently verified (`PASS`, `16/16` must-haves in `.gsd/phases/5/VERIFICATION.md`):
  - Backend duration-packed virtual concurrency lane scheduler (`pio_generator.py`), service/runner/FastAPI schemas & routes (`sim_service.py`, `runtime.py`, `schemas.py`, `routes.py`), and frontend `warehouse.ts` / `orderSchedulePreview.ts` / `OrderGeneratorModal.tsx` controls & live preview.
  - Frontend verification (`npm --prefix warehouse_sim/frontend run verify`): `tsc --noEmit` (`0` errors), `vitest run` (`25` test files, `342` tests passed), `vite build` (`1526` modules transformed).
  - Live isolated FastAPI + WebSocket + Vite preview SPA smoke verification against `/tmp` DB passed with `warehouse_sim/src/data/warehouse_sim.db*` unchanged.
  - Full backend `pytest` suite (`warehouse_sim/.venv/bin/pytest warehouse_sim/tests -v`): `401 passed` across all `27` test modules.

## In-Progress Work
- None (Milestone `v7.0` Phases 1–5 complete and verified).

## Blockers
- None.

## Context Dump

### Decisions Made
- **Non-destructive branching tree**: Loading/resuming a checkpoint (or saving/branching at a scrubbed replay timestamp) creates or activates a branched `SimulationState` (`parent_state_id`, `parent_checkpoint_id`) that preserves historical `MovementLog` and `TelemetrySample` rows up to time `t`, keeping the original branch and all checkpoints intact in the selector hierarchy.
- **Full-stack statistics persistence & display**: Persist the 5 time-series statistics (per-item and total High Bay pallets, per-item and total SCP Reserve cases, active repacking stations, active TPOs, active picking stations) in SQLite (`TelemetrySample`), expose via FastAPI endpoints (`/timeline` & state/statistics payloads), and display in the React UI.
- **Digest backward compatibility**: Exclude `parent_state_id` and `parent_checkpoint_id` from `compute_state_digest` and provide defaults on all new model/DTO columns so existing tests pass without modification.

### Files of Interest
- `.gsd/phases/5/01-SUMMARY.md`..`05-SUMMARY.md` & `.gsd/phases/5/VERIFICATION.md`: Phase 5 execution summaries and independent verification report (`16/16` must-haves).
- `warehouse_sim/src/generators/pio_generator.py`, `warehouse_sim/src/services/sim_service.py`, `warehouse_sim/backend/schemas.py`, `warehouse_sim/backend/runtime.py`, `warehouse_sim/backend/routes.py`, `warehouse_sim/frontend/src/types/warehouse.ts`, `warehouse_sim/frontend/src/utils/orderSchedulePreview.ts`, `warehouse_sim/frontend/src/components/OrderGeneratorModal.tsx`: Phase 5 implementation files.

## Next Steps
1. All Milestone `v7.0` phases (`1`–`5`) are complete and verified — archive Milestone `v7.0` or add/plan a new phase/milestone when ready.
