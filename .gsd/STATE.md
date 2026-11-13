# STATE.md — Project Memory

> **Last Updated**: 2026-11-13 21:27
> **Milestone**: v2.0 — Historical Replay Recorder, FastAPI Backend & React Digital Twin Webpage

## Current Position
- **Milestone**: `v2.0`
- **Phase**: 1 (Historical Replay Persistence & `MovementRecorder` Engine Integration)
- **Task**: Planning complete (4 plans across 4 waves)
- **Status**: Ready for execution

## Last Session Summary
- Completed Phase 1 research ([.gsd/phases/1/RESEARCH.md](phases/1/RESEARCH.md)) and created 4 execution plans (`01-PLAN.md` through `04-PLAN.md`) in `.gsd/phases/1/`.
- Verified plans with `plan-checker` (PASS).

## In-Progress Work
- None — ready for `/execute 1`.

## Blockers
- None

## Context Dump

### Persistent Operational Notes
- **Directory Layout:** Core simulation lives under `warehouse_sim/src/`, FastAPI backend under `warehouse_sim/backend/`, and React 18+ TypeScript frontend under `warehouse_sim/frontend/`.
- **Database Path:** Default SQLite DB at `warehouse_sim/data/warehouse_sim.db` with `WAL`, `busy_timeout=5000`, and `PRAGMA foreign_keys=ON`.
- **Pytest Suite Runtime:** Running the full `warehouse_sim/.venv/bin/pytest` suite takes **~15 minutes** (measured `720.0s` in v1.0 Phase 4 verification across 128 tests); AI agents running the full suite must wait for completion via background task notification rather than killing or assuming a hang. Targeted test files can be run individually during development.
- **Determinism Invariants (Phase 1):** `MovementLog` and `TelemetrySample` must use `uuid4()` (not `generate_deterministic_id`), must NOT have FKs to `loadingunit.id`, must be excluded from `compute_state_digest()` and `_copy_child_entities()`, and must be pruned in `revert_to_checkpoint` / `restart_from_genesis` before `rewind_to_time` replays `run_slice()`.

### Files of Interest
- `.gsd/SPEC.md`: Updated specification including v2.0 goals and success criteria
- `.gsd/ROADMAP.md`: v2.0 4-phase roadmap and must-haves
- `.gsd/phases/1/RESEARCH.md`: Phase 1 integration research
- `.gsd/phases/1/01-PLAN.md` – `04-PLAN.md`: Phase 1 execution plans

## Next Steps
1. `/execute 1` — Execute Phase 1 plans
