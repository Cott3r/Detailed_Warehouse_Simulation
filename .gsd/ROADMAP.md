# ROADMAP.md

> **Current Milestone**: `v2.0` — Historical Replay Recorder, FastAPI Backend & React Digital Twin Webpage
> **Goal**: Build the interval-based `MovementRecorder`, FastAPI REST + 20–30 Hz WebSocket backend (`warehouse_sim/backend/`), and React 18+ TypeScript Digital Twin web interface (`warehouse_sim/frontend/`) per specifications `06` and `07`.

## Archived Milestones
- **`v1.0`** — Simulation Core, PIO Generator, Service Facade & CLI (`Phases 1–4`, `67/67` must-haves verified). See [.gsd/milestones/v1.0-SUMMARY.md](milestones/v1.0-SUMMARY.md).

## Must-Haves (Milestone v2.0)
- [x] Interval-based `MovementLog` & `TelemetrySample` persistence models with composite `(state_id, enter_sim_time, exit_sim_time)` indexing and `LUStateType`, `StationVisualStatus`, and `CorridorId` enums
- [x] `MovementRecorder` (`warehouse_sim/src/simulation/recorder.py`) integrated with `SCPEngine` & `SimulationManager` for live interval recording, `SCHEDULER_TICK` telemetry sampling, rewind pruning (`prune_after_rewind`), and point-in-time snapshot reconstruction (`reconstruct_snapshot_at`) with normalized transit `progress` in `[0.0, 1.0]`
- [x] FastAPI REST API (`warehouse_sim/backend/`) implementing `/api/profiles`, `/api/profiles/load`, `/api/simulation/{profile_id}/control`, `/api/simulation/{profile_id}/orders/generate` (with runtime overrides), `/api/simulation/{profile_id}/state`, `/api/simulation/{profile_id}/timeline`, and `/api/simulation/{profile_id}/entities/{entity_id}`
- [x] Throttled `20–30 Hz` (`33.3ms–50.0ms`) WebSocket broadcaster and bidirectional command handler (`/ws/simulation/{profile_id}`) supporting `set_speed`, `pause`, `resume`, `start`, `step`, and `scrub`, plus `1,000x–10,000x` high-speed corridor aggregation and slow-consumer frame coalescing
- [x] React 18+ TypeScript + Vite + Tailwind CSS + Zustand (`useSimStore`) + Lucide React Digital Twin frontend (`warehouse_sim/frontend/`) with dark industrial HMI styling
- [x] `WarehouseMap`, `ZoneCard`, and `TransitCorridor` rendering all 5 color-coded Zones (`High Bay`, `Repacking Stations`, `SCP Reserve`, `Picking Stations`, `Shipping Buffer`) and 4 Transport Corridors (5 directional lanes: `CORRIDOR_A_FORWARD`, `CORRIDOR_A_RETURN`, `CORRIDOR_B`, `CORRIDOR_C`, `CORRIDOR_D`) with distinct Pallet vs. Tray visual tokens, smooth mid-corridor interpolation, and `EMERALD`/`AMBER`/`CRIMSON` SCP Reserve health gauges
- [x] `ControlHeader`, `ReplayTimeline` (with SVG sparkline & historical scrubber), `EntityInspector` (right-hand drawer for LU, Station, RPO, PIO, TPO), and `OrderGeneratorModal` (on-demand PIO wave generator)
- [x] End-to-end backend `pytest` suite and frontend build/integration verification confirming 20–30 Hz streaming at `10,000x`, historical replay scrubbing, rewind consistency, and interactive inspection

## Phases

### Phase 1: Historical Replay Persistence & `MovementRecorder` Engine Integration
**Status**: ✅ Complete (5 plans incl. gap closure; verified 19/19, 149 tests passing)
**Objective**: Extend `warehouse_sim/src/models.py` and `database.py` with `MovementLog`, `TelemetrySample`, `LUStateType`, `StationVisualStatus`, and `CorridorId` (plus composite time-interval indexes); implement `warehouse_sim/src/simulation/recorder.py` (`MovementRecorder`) and wire it into `SCPEngine` and `SimulationManager` so all storage, corridor transit, and station intervals as well as `SCHEDULER_TICK` telemetry samples are recorded, pruned accurately on `rewind_to_time`, and reconstructed into `WarehouseSnapshotPayload` DTOs at any arbitrary timestamp `T`.

### Phase 2: FastAPI REST & 20–30 Hz WebSocket Backend (`warehouse_sim/backend/`)
**Status**: ✅ Complete (3 plans; verified 11/11, 199 tests passing)
**Objective**: Create `warehouse_sim/backend/` (`schemas.py`, `routes.py`, `websocket.py`, `main.py`) exposing all REST endpoints (`/api/profiles`, `/api/profiles/load`, `/api/simulation/{profile_id}/control`, `/api/simulation/{profile_id}/orders/generate` with runtime parameter overrides, `/api/simulation/{profile_id}/state`, `/api/simulation/{profile_id}/timeline`, `/api/simulation/{profile_id}/entities/{entity_id}`) and the `20–30 Hz` throttled `/ws/simulation/{profile_id}` WebSocket broadcaster and command dispatcher with `1,000x–10,000x` corridor aggregation and unit/integration tests.

### Phase 3: React Digital Twin Core Map, Live Stream & Zone/Corridor Visualization (`warehouse_sim/frontend/`)
**Status**: ✅ Complete (5 plans; verified 21/21, 63 frontend tests passing)
**Objective**: Scaffold `warehouse_sim/frontend/` (Vite + React 18 + TypeScript + Tailwind CSS + Zustand + Lucide React) and implement `types/warehouse.ts`, `services/api.ts`, `services/websocket.ts` (with auto-reconnect), `store/useSimStore.ts`, `ControlHeader.tsx`, `WarehouseMap.tsx`, `ZoneCard.tsx`, and `TransitCorridor.tsx` featuring the 5 color-coded Warehouse Zones, 5 directional conveyor lanes, distinct Pallet vs. Tray tokens, smooth `progress` interpolation, and high-speed flow-rate badges.

### Phase 4: Historical Replay Scrubber, Entity Inspector, Order Generator Modal & E2E Verification
**Status**: ✅ Complete (5 plans; verified 26/26, 95 frontend tests + 65 targeted backend tests passing)
**Objective**: Implement `ReplayTimeline.tsx` (interactive timeline slider, SVG sparkline for SCP Reserve Utilization % and Hours of Supply, event markers, and multi-speed historical playback), `EntityInspector.tsx` (slide-over drawer for deep inspection of LUs, Stations, RPOs, PIOs, and TPOs), and `OrderGeneratorModal.tsx` (runtime PIO wave generator), followed by full-stack E2E verification across live `10,000x` streaming, historical scrubbing, and deterministic rewind.

---

### Phase 5: UI Layout, ViewBox Scrolling & Checkpoint/Live-Stream Resource Adjustment
**Status**: ⬜ Not Started
**Objective**: Adjust the website interface and runtime behavior:
- Disable/remove active Live Stream and Checkpoint creation from the UI and runtime loop so resources are not consumed by constantly creating checkpoints (keeping the underlying background checkpoint/replay code intact in the codebase).
- Increase Zone container widths (`foreignObject` and card layout) so all station/zone elements (headers, operator badges, status pills, order/pallet IDs, progress bars) fit cleanly without clipping or wrapping issues.
- Enable scrolling across the entirety of the `WarehouseMap` viewBox and compute the SVG `viewBox` size dynamically/explicitly from the sum of all zone containers and corridor widths/heights.
**Depends on**: Phase 4

**Tasks**:
- [ ] TBD (run /plan 5 to create)

**Verification**:
- TBD
