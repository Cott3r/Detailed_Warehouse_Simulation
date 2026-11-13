# STATE.md — Project Memory

> **Last Updated**: 2026-11-13 17:35
> **Milestone**: v1.0

## Current Position
- **Phase**: Phase 4 — Service Facade, CLI & End-to-End Verification (Planned, ready for `/execute 4`)
- **Task**: Between `/plan 4` and `/execute 4` (3 plans across 3 waves, 6 tasks total; plan-checker PASS)
- **Status**: Paused at 2026-11-13 17:35

## Last Session Summary
- Executed and verified Phase 2 across 2 waves (`11/11` must-haves PASS in `.gsd/phases/2/VERIFICATION.md`).
- Discussed, researched, planned, executed (4 waves, 8 tasks), and verified Phase 3 (`27/27` must-haves PASS in `.gsd/phases/3/VERIFICATION.md`).
- Discussed, researched, and planned Phase 4 across 3 waves (`01-PLAN.md`..`03-PLAN.md` in `.gsd/phases/4/`, plan-checker PASS).
- Cleared all temporary session subagent worktrees; working tree clean at `262911b`.

## In-Progress Work
- Files completed in Phase 2 & 3: `warehouse_sim/src/generators/pio_generator.py`, `warehouse_sim/src/simulation/{clock.py,bootstrap.py,scheduler.py,engine.py}`, `warehouse_sim/src/{models.py,database.py}`, and Phase 1–3 test suites.
- Tests status: Phase 1–3 suites verified (`11/11` Phase 2 must-haves, `27/27` Phase 3 must-haves passing). No uncommitted code changes.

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
- **Phase 3 Engine & Scheduler:** Reusable `StateBootstrapper` (`src/simulation/bootstrap.py`); pallet `is_robot_compatible` sampled via `PCG64` only when `pkv.robot_depalletizable is None`; strict `<= 1` order/station with busy `ROBOT` vs idle `WORKER` SLA fallback; auto `PIO_WAVE_ARRIVAL` + EDD head-of-line deficit `D_head` reservation; `round(sim_time, 6)` timestamps and `SimulationEventRecord` heap sync preserving `PIO_BATCH_GENERATED`.
- **Phase 4 Service & CLI:** `SimulationManager` & `main.py --db` default to `warehouse_sim/data/warehouse_sim.db` (ADR-06); daemon background loop acquires `RLock` only per `run_slice()` batch and caches `WarehouseMetricsSnapshot`; `trigger_pio_batch() -> list[PickingOrder]`; `sla_on_time_pct` defaults to `100.0` at 0 completed; `sim_time_formatted` as `HH:MM:SS` / `Xd HH:MM:SS`; normal CLI mode prints `rich` table + `SIGINT`/`SIGTERM` pause-and-save.

### Files of Interest
- `.gsd/SPEC.md`: Finalized v1.0 specification
- `.gsd/ROADMAP.md`: 4-phase roadmap (Phases 1, 2 & 3 complete, Phase 4 next)
- `.gsd/DECISIONS.md`: ADRs + Phase 1, 2, 3 & 4 decisions
- `.gsd/phases/4/RESEARCH.md`, `.gsd/phases/4/01-PLAN.md`..`03-PLAN.md`: Phase 4 research & execution plans
- `Documentation/05_Service_Layer_and_CLI.md`: Phase 4 technical spec

## Next Steps
1. Run `/execute 4` to execute Phase 4 plans (`01-PLAN.md`..`03-PLAN.md` across 3 waves).
2. Run `/verify 4` to verify Phase 4 against `REQ-09`, `REQ-10` and complete v1.0.
