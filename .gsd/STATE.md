# STATE.md — Project Memory

> **Last Updated**: 2026-11-14 00:15
> **Milestone**: v2.0 — Historical Replay Recorder, FastAPI Backend & React Digital Twin Webpage

## Current Position
- **Milestone**: `v2.0`
- **Phase**: 1 (completed)
- **Task**: All tasks complete
- **Status**: Verified (19/19 must-haves, 149 tests passing)

## Last Session Summary
Phase 1 executed: 5 plans (incl. gap-closure 05: `cases_needed`→`cases_required` in recorder.py). Verified PASS after PC crash recovery.

## In-Progress Work
- None (all planning artifacts committed cleanly; no uncommitted changes).
- Files modified this session: `.gsd/SPEC.md`, `.gsd/ROADMAP.md`, `.gsd/STATE.md`, `.gsd/DECISIONS.md`, `.gsd/phases/1/RESEARCH.md`, `.gsd/phases/1/01-PLAN.md`, `.gsd/phases/1/02-PLAN.md`, `.gsd/phases/1/03-PLAN.md`, `.gsd/phases/1/04-PLAN.md`.
- Tests status: Existing 128 v1.0 tests passing; Phase 1 tests planned in `01-PLAN.md` – `04-PLAN.md`.

## Blockers
- None

## Context Dump

### Decisions Made
- **ADR-v2-01 (Directory Layout & Phases)**: Core simulation extensions (`MovementRecorder`, `MovementLog`, `TelemetrySample`) live in `warehouse_sim/src/`, FastAPI REST + WebSocket backend lives in `warehouse_sim/backend/`, and React 18+ TypeScript frontend lives in `warehouse_sim/frontend/`.
- **Determinism Invariants for Phase 1**:
  1. `MovementLog` and `TelemetrySample` must use `uuid4()` (never `generate_deterministic_id`, which increments `state.next_entity_seq`).
  2. `MovementLog` and `TelemetrySample` must NOT declare foreign keys to `loadingunit.id` so historical rows survive LU decommissioning/deletion in `SCPEngine` and checkpoint restoration in `StateRepository`.
  3. Exclude `MovementLog` and `TelemetrySample` from `compute_state_digest()` and `_copy_child_entities()`.
  4. Prune `MovementLog` and `TelemetrySample` inside `revert_to_checkpoint()` / `restart_from_genesis()` *before* `rewind_to_time()` replays `run_slice()`.

### Persistent Operational Notes
- **Database Path:** Default SQLite DB at `warehouse_sim/data/warehouse_sim.db` with `WAL`, `busy_timeout=5000`, and `PRAGMA foreign_keys=ON`.
- **Pytest Suite Runtime:** Running the full `warehouse_sim/.venv/bin/pytest` suite takes **~15 minutes**; use targeted test files during plan execution and wait for background task completion when running the full suite.

### Files of Interest
- `.gsd/SPEC.md`: Finalized v2.0 project specification
- `.gsd/ROADMAP.md`: v2.0 4-phase roadmap
- `.gsd/phases/1/RESEARCH.md`: Phase 1 integration research and hook locations
- `.gsd/phases/1/01-PLAN.md` – `04-PLAN.md`: Phase 1 executable wave plans

## Next Steps
1. Run `/plan 2` for the FastAPI REST & WebSocket backend (`warehouse_sim/backend/`).
2. Run `/execute 2`.
