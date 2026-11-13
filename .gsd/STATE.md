# STATE.md — Project Memory

> **Last Updated**: 2026-11-13 14:05
> **Milestone**: v1.0

## Current Position
- **Phase**: Phase 2 — Picking Order Generator
- **Task**: Planning complete (2 plans across 2 waves)
- **Status**: Ready for execution (`/execute 2`)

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
- **Phase 2 PIO Generator:** Built-in strategy names `"statistical_multi_sku"` and `"abc_velocity_weighted"`; cubature overflow defaults to `"split"` (Option A); pack-pattern sort key `(-density, -layer_weight, -case_volume_m3, item_number)` with `sequence_index` (`0..k-1`) and `@property line_sequence` (`1..k`); default wave size `max(1, round(simultaneous_items_picked / avg_items_needed_per_order))` (Option B).
- **`10,000x` Speed & Stockout:** `10,000x` is a target goal, not a hard limit; `HIGH_BAY_STOCKOUT` transitions `PIO` to `OrderStatus.BLOCKED` (auto-replenishment skipped in v1.0).

### Files of Interest
- `.gsd/SPEC.md`: Finalized v1.0 specification
- `.gsd/ROADMAP.md`: 4-phase roadmap
- `.gsd/DECISIONS.md`: ADRs + Phase 1 decisions
- `Documentation/01_Domain_Models_and_Persistence.md`, `Documentation/02_Configuration_and_Profiles.md`: Phase 1 technical specs

## Next Steps
1. Run `/execute 2` to execute Phase 2 plans (`01-PLAN.md`, `02-PLAN.md`).
2. Run `/verify 2` to verify Phase 2 against requirements `REQ-04`, `REQ-05`.
3. Proceed to Phase 3 (Simulation Clock, Scheduler & Engine).
