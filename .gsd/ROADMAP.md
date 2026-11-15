# ROADMAP.md

> **Current Milestone**: `v3.0` — Parallel Corridor Lanes, Simplified Zone Overview, Zone Detail Routes & Order Timeline
> **Goal**: Add capacity-constrained parallel movement paths to Corridors B and C in the simulation engine and profile config, simplify the warehouse overview to high-level zone summaries, and add dedicated routes for all 5 zone details and a continuous Picking Order (PIO) processing timeline.

## Must-Haves
- [ ] **Corridor B Parallel Paths (`n` = Repacking Stations):** Corridor B enforces `n` (`repacking_robot.count + repacking_worker.count`) parallel movement paths (1 LU per path at a time, deterministic queuing when all paths are occupied).
- [ ] **Corridor C Parallel Paths (`m` = Configured, default = Picking Stations):** `WarehouseConfig` / YAML profile supports configuring Corridor C path count (defaulting to `picking_robot.count`), enforcing `m` parallel paths with 1 LU per path and deterministic queuing.
- [ ] **Simplified Warehouse Overview:** Overview (`WarehouseMap`) removes individual SKU, Pallet, Tray, Worker, and Robot listings/tokens from zone cards and displays concise operational summaries per zone, while rendering `n` / `m` parallel tracks (and queue counts) on Corridors B and C.
- [ ] **5 Dedicated Zone Detail Routes:** Separate routes for each of the 5 zones (High Bay Reserve, Repacking Stations, Picking Reserve, Picking Stations, Shipping Buffer) showing full individual SKU/Pallet/Tray/Worker/Robot/Station details and preserving `EntityInspector` support.
- [ ] **Continuous Order Processing Timeline Route:** New route displaying all Picking Orders (`PIO`) along a continuous `sim_time` timeline with their processing stages (`Planned → Repacking/Stock Prep → Picking → Shipped/Blocked`) and only essential information.

## Archived Milestones
- **`v1.0`** — Simulation Core, PIO Generator, Service Facade & CLI (`Phases 1–4`, `67/67` must-haves verified). See [.gsd/milestones/v1.0-SUMMARY.md](milestones/v1.0-SUMMARY.md).
- **`v2.0`** — Historical Replay Recorder, FastAPI Backend & React Digital Twin Webpage (`Phases 1–5`, all verified). See [.gsd/milestones/v2.0-SUMMARY.md](milestones/v2.0-SUMMARY.md).

## Phases

### Phase 1: Warehouse Config & Parallel Corridor Lane Logic
**Status**: ⬜ Not Started
**Objective**: Add Corridor C path count configuration (`corridor_c_paths`, defaulting to `picking_robot.count`) in `config_schema.py` and YAML profiles; implement deterministic parallel lane occupancy (`1` LU per lane), entry queuing, and lane release on `TPO_ARRIVAL` for Corridors B and C in `SCPEngine` and `MovementRecorder`, preserving bit-for-bit determinism and rewind compatibility.

### Phase 2: Backend Schemas, Order Timeline API & Lane Telemetry
**Status**: ⬜ Not Started
**Objective**: Extend `CorridorTelemetry` and `InTransitLU` schemas with `lane_count`, `lane_index`, and `queued_count`, and add REST endpoint(s) and schemas for the continuous PIO order-processing timeline (lifecycle stage timestamps and statuses across all PIOs).

### Phase 3: Frontend Routing, Simplified Overview & Multi-Lane Corridors
**Status**: ⬜ Not Started
**Objective**: Introduce client-side routing and top-level navigation between `/` (Overview), the 5 zone detail routes, and `/orders` (Order Timeline); simplify overview `ZoneCard` rendering to operational summaries only (no individual SKU/Pallet/Tray/Worker/Robot items); and update `TransitCorridor` to render `n` / `m` parallel lanes and queue indicators.

### Phase 4: Dedicated Zone Detail Routes & Continuous Order Timeline Route
**Status**: ⬜ Not Started
**Objective**: Implement the 5 dedicated zone detail routes displaying all individual SKUs, Pallets, Trays, Workers, Robots, and station metrics with `EntityInspector` integration, and implement the `/orders` continuous `sim_time` timeline displaying PIO lifecycle stages with clean, minimal information.

### Phase 5: Integration & End-to-End Verification
**Status**: ⬜ Not Started
**Objective**: Add and update `pytest` and frontend (`vitest`, `tsc --noEmit`, `vite build`) test coverage for parallel corridor lane queuing, order timeline APIs, simplified overview, all 5 zone detail routes, and the continuous order timeline, and verify the full stack end-to-end.
