# ROADMAP.md

> **Current Milestone**: `v5.0` — Modifiable & Exact Picking Order (PIO) Generation (`warehouse_sim`)
> **Goal**: Make picking order generation inside `warehouse_sim` fully modifiable across Core, Backend API, and React UI — preserving existing stochastic behavior as-is, adding exact/custom SKU + case order specifications for manual and automatic waves (repeating template or queued sequence), and allowing live configuration of automatic order generation parameters and frequency (`order_arrival_interval_s`).

## Must-Haves
- [ ] Preserve all existing statistical PIO generation (`statistical_multi_sku`, `abc_velocity_weighted`, distributions `POISSON`/`NORMAL`/`UNIFORM`/`FIXED`, manual wave overrides, and deterministic `PCG64` seeding/checkpointing/rewind).
- [ ] Support exact/custom order specifications (`ExactOrderSpec` with SKU `item_number` + `cases_needed` lines, optional `simultaneous_items_picked`, lead/slack timing, and cubature/SKU validation) for both immediate manual generation and automatic waves.
- [ ] Support configurable automatic order generation: toggle `auto_generate_pios` on/off, modify `order_arrival_interval_s` (frequency) live, configure statistical wave parameters (including explicit wave batch size/count), and select exact-order auto behavior (`repeat_template` vs. `queued_sequence` with stop/fallback on exhaustion) with checkpoint/rewind state parity.
- [ ] Expose `SimulationManager`, `ProfileRunner`, and FastAPI endpoints (`GET`/`PUT` auto-generation config + extended `POST /orders/generate`) with Pydantic v2 validation.
- [ ] Update React UI (`OrderGeneratorModal` & store/API client) so users can configure both immediate and automatic order generation (statistical or exact SKU/case definitions) plus automatic wave frequency (`order_arrival_interval_s`).
- [ ] Full unit, API, and frontend test coverage with zero regressions in existing `warehouse_sim` suites.

## Nice-to-Haves
- [ ] YAML profile support for pre-configuring exact order templates or queued waves alongside existing `pio_generator` defaults.
- [ ] Live UI status summary showing active auto-generation mode, interval, next scheduled wave time, and remaining queued waves.

## Phases

### Phase 1: Core Modifiable & Exact PIO Generation Engine
**Status**: ⬜ Not Started
**Objective**: Extend `PIOGeneratorConfig`, `PickingOrderGenerator` / strategy registry, `SCPEngine`, and checkpoint/rewind persistence in `warehouse_sim/src/` to support exact SKU/case order specs, explicit wave batch sizes, repeating vs. queued exact auto-waves, and live modification of auto-generation state and `order_arrival_interval_s`.

### Phase 2: `SimulationManager` Service & FastAPI Backend API
**Status**: ⬜ Not Started
**Objective**: Expose live PIO configuration inspection/update and exact/statistical batch generation in `SimulationManager`, `ProfileRunner`, Pydantic schemas, and FastAPI REST endpoints, backed by comprehensive `pytest` integration tests.

### Phase 3: React Frontend UI (`OrderGeneratorModal` & Auto-Generation Controls)
**Status**: ⬜ Not Started
**Objective**: Update `warehouse_sim/frontend` types, API client, Zustand store, and `OrderGeneratorModal` (with supporting header/status indicators) so users can configure Statistical or Exact orders for both manual batches and automatic waves, as well as toggle and set automatic wave frequency (`order_arrival_interval_s`), backed by Vitest tests.

### Phase 4: End-to-End Verification & Documentation
**Status**: ⬜ Not Started
**Objective**: Verify backward compatibility with existing profiles, run the full `warehouse_sim` `pytest` suite and frontend `tsc`/`vitest`/`vite build` checks, validate checkpoint/rewind determinism under dynamic config updates, and document the new capabilities.

## Archived Milestones
- **`v1.0`** — Simulation Core, PIO Generator, Service Facade & CLI (`Phases 1–4`, `67/67` must-haves verified). See [.gsd/milestones/v1.0-SUMMARY.md](milestones/v1.0-SUMMARY.md).
- **`v2.0`** — Historical Replay Recorder, FastAPI Backend & React Digital Twin Webpage (`Phases 1–5`, `81/81` must-haves verified). See [.gsd/milestones/v2.0-SUMMARY.md](milestones/v2.0-SUMMARY.md).
- **`v3.0`** — Parallel Corridor Lanes, Simplified Zone Overview, Zone Detail Routes & Order Timeline (`Phases 1–5`, `66/66` must-haves verified). See [.gsd/milestones/v3.0-SUMMARY.md](milestones/v3.0-SUMMARY.md).
- **`v4.0`** — Simplified Discrete-Bucket Warehouse Simulator (`./simplified_warehouse_sim`, `Phases 1–4`, `37/37` must-haves verified). See [.gsd/milestones/v4.0-SUMMARY.md](milestones/v4.0-SUMMARY.md).
