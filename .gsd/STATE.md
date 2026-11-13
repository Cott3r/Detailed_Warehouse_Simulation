# STATE.md — Project Memory

> **Last Updated**: 2026-11-13 13:51
> **Milestone**: v1.0

## Current Position
- **Phase**: Phase 1 (completed) → Ready for Phase 2 (Picking Order Generator)
- **Task**: All Phase 1 tasks complete (`3/3` plans, `9/9` tasks, `11/11` must-haves verified)
- **Status**: Verified (`PASS`)

## Last Session Summary
- Executed Phase 1 across 3 waves (`01-PLAN.md`, `02-PLAN.md`, `03-PLAN.md`).
- Verified all 11 Phase 1 must-haves via `gsd-verifier` (`.gsd/phases/1/VERIFICATION.md`).
- Completed `REQ-01`, `REQ-02`, and `REQ-03` (`REQ-04` persistence/checkpointing portion complete).

## In-Progress Work
- Files modified: `warehouse_sim/` (config schema, YAML profiles, SQLModel entities, `database.py`, `UnitOfWork`, `StateRepository`, `pytest` suite)
- Tests status: All Phase 1 tests passing (`warehouse_sim/.venv/bin/pytest`)

## Blockers
- None

## Context Dump

### Decisions Made
- **v1.0 Scope:** Simulation Core + CLI + Picking Order Generator (`Documentation/01`–`05`). FastAPI backend, React frontend, `MovementRecorder`, `MovementLog`, and `TelemetrySample` are deferred to v2.0.
- **Directory Layout:** All v1.0 code under `warehouse_sim/` (`src/`, `config/`, `tests/`, `data/`, `main.py`, `requirements.txt`, `.venv/`). `warehouse_sim/backend/` and `warehouse_sim/frontend/` reserved for v2.0.
- **Database Path:** Default SQLite DB at `warehouse_sim/data/warehouse_sim.db` with `WAL`, `busy_timeout=5000`, and `PRAGMA foreign_keys=ON`.
- **Phase 1 Model Name:** Rename `Station` in `models.py` to `RepackingStation`.
- **Phase 1 Checkpointing & Digest:** SQLModel/ORM-driven cloning (Option A) with `uuid5` remapping in `StateRepository`; `compute_state_digest(state_id)` hashes canonical deterministic JSON (SHA-256).
- **`10,000x` Speed & Stockout:** `10,000x` is a target goal, not a hard limit; `HIGH_BAY_STOCKOUT` transitions `PIO` to `OrderStatus.BLOCKED` (auto-replenishment skipped in v1.0).

### Files of Interest
- `.gsd/SPEC.md`: Finalized v1.0 specification
- `.gsd/ROADMAP.md`: 4-phase roadmap
- `.gsd/DECISIONS.md`: ADRs + Phase 1 decisions
- `Documentation/01_Domain_Models_and_Persistence.md`, `Documentation/02_Configuration_and_Profiles.md`: Phase 1 technical specs

## Next Steps
1. Run `/plan 2` (or `/discuss-phase 2` first if desired) to plan Phase 2: Picking Order Generator.
2. Execute Phase 2 (`/execute 2`).
3. Proceed to Phase 3 (Simulation Clock, Scheduler & Engine).
