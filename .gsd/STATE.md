# STATE.md — Project Memory

> **Last Updated**: 2026-11-13 17:26
> **Milestone**: v1.0

## Current Position
- **Phase**: Phase 4 — Service Facade, CLI & End-to-End Verification (Planned, ready for `/execute 4`)
- **Task**: Planning complete (3 plans across 3 waves, 6 tasks total; plan-checker PASS)
- **Status**: Ready for execution

## Last Session Summary
- Phase 1 planned, executed, and verified across 3 waves (`11/11` must-haves verified in `.gsd/phases/1/VERIFICATION.md`).
- Phase 2 executed cleanly across 2 waves (`11/11` must-haves PASS in `.gsd/phases/2/VERIFICATION.md`).
- Phase 3 executed cleanly across 4 waves (`01-PLAN.md`..`04-PLAN.md`; 8 tasks total) and verified (`27/27` must-haves PASS in `.gsd/phases/3/VERIFICATION.md`).

## In-Progress Work
- Files completed in Phase 3: `warehouse_sim/src/simulation/clock.py`, `warehouse_sim/src/simulation/bootstrap.py`, `warehouse_sim/src/simulation/scheduler.py`, `warehouse_sim/src/simulation/engine.py`, `warehouse_sim/src/models.py`, `warehouse_sim/src/database.py`, `warehouse_sim/tests/test_clock_bootstrap.py`, `warehouse_sim/tests/test_scheduler.py`, `warehouse_sim/tests/test_engine_material_flow.py`, `warehouse_sim/tests/test_engine_rewind_determinism.py`
- Tests status: Verified by `gsd-verifier` (`27/27` must-haves passing)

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
- `.gsd/ROADMAP.md`: 4-phase roadmap (Phases 1, 2 & 3 complete, Phase 4 next)
- `.gsd/DECISIONS.md`: ADRs + Phase 1, 2, 3 & 4 decisions
- `.gsd/phases/4/RESEARCH.md`, `.gsd/phases/4/01-PLAN.md`..`03-PLAN.md`: Phase 4 research & execution plans
- `Documentation/05_Service_Layer_and_CLI.md`: Phase 4 technical spec

## Next Steps
1. Run `/execute 4` to execute Phase 4 plans (`01-PLAN.md`..`03-PLAN.md` across 3 waves).
2. Run `/verify 4` to verify Phase 4 against `REQ-09`, `REQ-10` and complete v1.0.
