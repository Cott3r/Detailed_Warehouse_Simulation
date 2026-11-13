# STATE.md — Project Memory

> **Last Updated**: 2026-11-13 19:48
> **Milestone**: v1.0

## Current Position
- **Phase**: Phase 4 — Service Facade, CLI & End-to-End Verification (completed)
- **Task**: All tasks complete (v1.0 milestone complete)
- **Status**: Verified (`18/18` must-haves PASS)

## Last Session Summary
- Executed and verified Phase 2 across 2 waves (`11/11` must-haves PASS in `.gsd/phases/2/VERIFICATION.md`).
- Executed and verified Phase 3 across 4 waves (`27/27` must-haves PASS in `.gsd/phases/3/VERIFICATION.md`).
- Executed Phase 4 across 3 waves (`01-PLAN.md`..`03-PLAN.md`, `6/6` tasks) and verified via `gsd-verifier` (`18/18` must-haves PASS in `.gsd/phases/4/VERIFICATION.md`).
- Implemented thread-safe `SimulationManager` + DTOs (`warehouse_sim/src/services/sim_service.py`, commits `44385c1`, `1b27356`), `warehouse_sim/main.py` CLI (`cb2431f`, `cce827b`), and E2E determinism/rewind/genesis/multi-state tests (`d21df0c`, `ca1d09e`).

## In-Progress Work
- None — all v1.0 phases (Phases 1–4) are executed and verified (`128/128` tests passing across `warehouse_sim/tests/`).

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
- **Pytest Suite Runtime:** Running the full `warehouse_sim/.venv/bin/pytest` suite now takes **~15 minutes**; AI agents running the suite must wait this long for completion (via background task notification) instead of killing or assuming a hang.

### Files of Interest
- `.gsd/SPEC.md`: Finalized v1.0 specification
- `.gsd/ROADMAP.md`: 4-phase roadmap (Phases 1, 2 & 3 complete, Phase 4 next)
- `.gsd/DECISIONS.md`: ADRs + Phase 1, 2, 3 & 4 decisions
- `.gsd/phases/4/RESEARCH.md`, `.gsd/phases/4/01-PLAN.md`..`03-PLAN.md`: Phase 4 research & execution plans
- `Documentation/05_Service_Layer_and_CLI.md`: Phase 4 technical spec

## Next Steps
1. Milestone v1.0 complete! Review `.gsd/phases/4/VERIFICATION.md` or run `warehouse_sim/main.py` directly.
2. When ready, plan v2.0 (FastAPI backend, React frontend, `MovementRecorder`, `TelemetrySample`).
