# STATE.md — Project Memory

> **Last Updated**: 2026-11-19 19:37
> **Milestone**: `v5.0` — Modifiable & Exact Picking Order (PIO) Generation (`warehouse_sim`)

## Current Position
- **Milestone**: `v5.0` — Modifiable & Exact Picking Order (PIO) Generation (`warehouse_sim`)
- **Phase**: `2` (completed) — between Phase 2 and Phase 3 (`React Frontend UI — OrderGeneratorModal & Auto-Generation Controls`)
- **Task**: All Phase 1 and Phase 2 tasks complete and verified
- **Status**: Paused at 2026-11-19T19:37:23+01:00

## Last Session Summary
- Created Milestone `v5.0` (`Modifiable & Exact Picking Order (PIO) Generation`) with 4 phases.
- Completed & verified **Phase 1** (`Core Modifiable & Exact PIO Generation Engine`, `4/4` plans, `10/10` tasks, `12/12` must-haves verified in `.gsd/phases/1/VERIFICATION.md`).
- Completed & verified **Phase 2** (`SimulationManager Service & FastAPI Backend API`, `4/4` plans, `11/11` tasks, `11/11` must-haves verified in `.gsd/phases/2/VERIFICATION.md`).

## In-Progress Work
- None (clean handoff between Phase 2 and Phase 3).
- Note: `warehouse_sim/src/data/warehouse_sim.db-shm` and `warehouse_sim/src/data/warehouse_sim.db-wal` are pre-existing untracked-in-state SQLite WAL sidecars; empty `.gsd/phases/3/` directory exists (created cleanly).

## Blockers
- None

## Context Dump

### Decisions Made
- **Dual Order Modes (Statistical + Exact):** Users can both preserve/customize statistical generation (`strategy_name`, `avg_items_needed_per_order`, `sku_count_distribution`, `avg_cases_per_item`, `cases_per_item_distribution`, `simultaneous_items_picked`, `auto_wave_batch_size`) and specify exact SKU + case orders (`ExactOrderSpec` / `ExactOrderLineSpec`).
- **Automatic Wave Behaviors:** `auto_mode` supports `"statistical"`, `"exact_repeat"` (repeat `exact_orders` every `order_arrival_interval_s`), and `"exact_queue"` (step through `exact_wave_queue` via `exact_wave_cursor` with `queue_exhausted_behavior`: `"stop"` or `"fallback_statistical"`).
- **Live Persistence & Rewind Parity:** Live `PIOGeneratorConfig` (`pio_config_json`) and `exact_wave_cursor` are persisted on `SimulationState`, included in `SimulationCheckpoint` and `compute_state_digest()`, and synced back to `SimulationManager._config` on `resume_state`, `revert_to_checkpoint`, `rewind_to_time`, `restart_state`, and `run_slice`.
- **Paused WebSocket Broadcasts & Catalog Exposure:** `ProfileRunner.trigger_pio_batch` and `update_pio_config` explicitly broadcast snapshots via WebSocket even while simulation is paused; `GET/PUT /simulation/{profile_id}/orders/config` returns `available_items` and `target_cubature` alongside live `PIOGeneratorConfig` and `next_wave_sim_time` so the Phase 3 React UI has everything in one API payload.

### Files of Interest
- `warehouse_sim/src/config_schema.py`: `ExactOrderLineSpec`, `ExactOrderSpec`, `PIOGeneratorConfig` extensions
- `warehouse_sim/src/generators/pio_generator.py`: `ExactOrderStrategy`, `generate_exact_orders()`, `generate_wave()`
- `warehouse_sim/src/simulation/engine.py` & `bootstrap.py`: `SCPEngine.update_pio_config()`, live `PIO_WAVE_ARRIVAL` rescheduling
- `warehouse_sim/src/services/sim_service.py`: `get_pio_config()`, `update_pio_config()`, extended `trigger_pio_batch()`
- `warehouse_sim/backend/schemas.py`, `runtime.py`, `routes.py`: `GET/PUT /simulation/{profile_id}/orders/config`, extended `POST /simulation/{profile_id}/orders/generate`, `DomainError` -> 422 mapping
- `warehouse_sim/frontend/src/components/OrderGeneratorModal.tsx`, `ControlHeader.tsx`, `store/useSimStore.ts`, `services/api.ts`, `types/warehouse.ts`: Phase 3 targets

## Next Steps
1. Run `/plan 3` to plan Phase 3 (`React Frontend UI — OrderGeneratorModal & Auto-Generation Controls`).
2. Run `/execute 3` to implement and verify Phase 3 in `warehouse_sim/frontend/`.
3. Run `/plan 4` and `/execute 4` to complete Milestone `v5.0` end-to-end verification and documentation.
