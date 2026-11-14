# STATE.md — Project Memory

> **Last Updated**: 2026-11-14 11:40
> **Milestone**: v2.0 — Historical Replay Recorder, FastAPI Backend & React Digital Twin Webpage

## Current Position
- **Milestone**: `v2.0`
- **Phase**: 3 (completed) — Ready for Phase 4 (`Historical Replay Scrubber, Entity Inspector, Order Generator Modal & E2E Verification`)
- **Task**: All Phase 3 tasks complete (`01-PLAN.md`–`05-PLAN.md`, 14 tasks across 4 waves, verified 21/21)
- **Status**: Verified

## Last Session Summary
- Executed and verified **Phase 1** (`01-PLAN.md`–`05-PLAN.md` incl. gap closure fixing `cases_needed` → `cases_required` in `warehouse_sim/src/simulation/recorder.py`; 19/19 must-haves verified, 149 tests passing).
- Researched, planned, executed, and verified **Phase 2** (`01-PLAN.md`–`03-PLAN.md`; 11/11 must-haves verified in `.gsd/phases/2/VERIFICATION.md`).
- Researched, planned, executed, and verified **Phase 3** (`01-PLAN.md`–`05-PLAN.md`; 21/21 must-haves verified in `.gsd/phases/3/VERIFICATION.md`; 9 Vitest suites / 63 frontend tests passing; `tsc` + `vite build` clean).

## In-Progress Work
- None (clean working tree).
- Tests status: Backend full pytest suite (`199 passed`) + Frontend Vitest suite (`63 passed`) and production build (`tsc` + `vite build`) passing.

## Blockers
- None

## Context Dump

### Decisions Made
- **ADR-v2-01 (Directory Layout & Phases)**: Core simulation extensions live in `warehouse_sim/src/`, FastAPI REST + WebSocket backend lives in `warehouse_sim/backend/`, and React 18+ TypeScript frontend will live in `warehouse_sim/frontend/`.
- **Route Key `{profile_id}`**: Backend REST and WebSocket `{profile_id}` routes resolve by YAML `profile_name` (e.g., `default_warehouse`) or profile UUID (`RunnerRegistry.get_runner`).
- **30 Hz Simulation & WebSocket Cadence**: `SimulationManager._run_loop` runs with `wall_slice = 0.0333` and surfaces background exceptions via `last_error` + `PAUSED` fallback; `ProfileRunner._broadcaster_loop` throttles LIVE frames to ~30 Hz with `0.1s` slow-consumer send timeout.
- **Determinism Invariants (Phase 1)**: `MovementLog` and `TelemetrySample` use `uuid4()`, carry no FK to `loadingunit.id`, are excluded from `compute_state_digest()` and `_copy_child_entities()`, and are pruned prior to rewind replay.

### Persistent Operational Notes
- **Database Path:** `normalize_db_url(None)` in `warehouse_sim/src/services/sim_service.py` resolves relative to `warehouse_sim/src/` (`warehouse_sim/src/data/warehouse_sim.db`), and `warehouse_sim/backend/main.py` instantiates `app = create_app()` at import time; keep `warehouse_sim/src/data/` clean or pass explicit `db_url` in tests.
- **Pytest Suite Runtime:** Running the full `warehouse_sim/.venv/bin/pytest` suite takes **~15 minutes**; use targeted test files during plan execution and wait for background completion on full runs.

### Files of Interest
- `.gsd/SPEC.md`: Finalized v2.0 project specification
- `.gsd/ROADMAP.md`: v2.0 4-phase roadmap (Phases 1–3 ✅, Phase 4 ⬜)
- `.gsd/phases/2/VERIFICATION.md`: Phase 2 empirical verification report (11/11 PASS, 199 tests passing)
- `.gsd/phases/3/VERIFICATION.md`: Phase 3 empirical verification report (21/21 PASS, 63 frontend tests passing)
- `warehouse_sim/backend/`: FastAPI backend (`main.py`, `routes.py`, `runtime.py`, `schemas.py`, `websocket.py`)
- `warehouse_sim/frontend/`: React 18+ TypeScript Digital Twin frontend (`src/types/`, `src/services/`, `src/store/`, `src/components/`)
- `Documentation/07_React_Frontend_and_Visualization.md`: Specification for Phases 3 & 4 (`warehouse_sim/frontend/`)

## Next Steps
1. Run `/plan 4` to research and plan Phase 4 (Historical Replay Scrubber, Entity Inspector, Order Generator Modal & E2E Verification).
2. Run `/execute 4` and `/verify 4`.
