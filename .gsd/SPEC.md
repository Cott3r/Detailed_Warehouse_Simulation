# SPEC.md — Project Specification

> **Status**: `FINALIZED` (Updated for Milestone `v2.0`)

## Vision
Build **Configurable Simulated Warehouse (SCP System)** (`warehouse_sim`), a deterministic, continuous-time automated case picking warehouse simulator in Python 3.13 with a FastAPI REST/WebSocket backend and React 18+ TypeScript Digital Twin web interface. Grounded in [Documentation/README.md](../Documentation/README.md) and specifications `01`–`07`, the system models end-to-end material flows from High Bay Reserve through Repacking Stations (`ROBOT` preferred / `WORKER` fallback) and a finite-capacity Picking Reserve to Picking/Palletizing Stations and Shipping Buffer, with SQLite multi-profile state isolation, pluggable Picking Order (`PIO`) generation, `1x`–`10,000x` time-scaling, bit-for-bit determinism, arbitrary-timestamp historical replay/scrubbing, and a live 20–30 Hz Digital Twin dashboard.

## Goals

### Milestone v1.0 (Completed)
1. **Domain Models, Config & Multi-State SQLite Persistence:** Validated YAML configuration profiles (`default_warehouse.yaml`, `high_throughput_warehouse.yaml`), SQLModel/SQLAlchemy 2.0 domain entities partitioned by `state_id`, atomic `UnitOfWork` transactions, `WAL` mode, and `StateRepository` snapshot/checkpoint management in `warehouse_sim/data/warehouse_sim.db`.
2. **Deterministic Picking Order Generation:** Extensible `PickingOrderGenerator` and `PIOStrategyRegistry` supporting `POISSON`, `UNIFORM`, `NORMAL`, and `FIXED` distributions, canonical `item_number`/`version_code` sorting, cubature-bounded `PCG64` sampling, and density-based `PickingOrderLine` pack-pattern ordering.
3. **Continuous-Time SCP Simulation Core:** `SimulationClock` (`1x`–`10,000x` time-scaling target), `SCPScheduler` (robot station preference, layer-quantized `RPO` generation, finite Picking Reserve capacity gating, EDD deadlock prevention, Hours-of-Supply telemetry), and `SCPEngine` (strict `(sim_time, priority, sequence_id)` event ordering, `GENESIS` and periodic checkpoints, `rewind_to_time`, and `restart_from_genesis`).
4. **Service Facade & CLI Runner:** Thread-safe `SimulationManager` (`threading.RLock`, Pydantic DTOs, $O(1)$ cached metrics) and `warehouse_sim/main.py` CLI including `--demo-multi-state`, `SIGINT`/`SIGTERM` graceful pause-and-save, and a comprehensive `pytest` verification suite.

### Milestone v2.0 (Current)
5. **Historical Replay Recorder & Persistence (`06_Historical_Replay_and_FastAPI_Backend.md`):** Implement `MovementLog`, `TelemetrySample`, `LUStateType`, `StationVisualStatus`, and `CorridorId` models with composite time-interval indexing `(state_id, enter_sim_time, exit_sim_time)`, plus `MovementRecorder` (`warehouse_sim/src/simulation/recorder.py`) for interval logging during simulation batch windows, rewind pruning (`prune_after_rewind`), and exact point-in-time snapshot reconstruction (`reconstruct_snapshot_at`) with normalized transit `progress` in `[0.0, 1.0]`.
6. **FastAPI REST & 20–30 Hz WebSocket Backend (`warehouse_sim/backend/`):** Implement Pydantic v2 wire schemas (`WarehouseSnapshotPayload`, `TimelineResponse`, `EntityInspectorDetail`, etc.), REST endpoints (`/api/profiles`, `/api/profiles/load`, `/api/simulation/{profile_id}/control`, `/api/simulation/{profile_id}/orders/generate`, `/api/simulation/{profile_id}/state`, `/api/simulation/{profile_id}/timeline`, `/api/simulation/{profile_id}/entities/{entity_id}`), and the throttled `20–30 Hz` (`33.3ms–50.0ms`) WebSocket broadcaster and bidirectional command handler (`/ws/simulation/{profile_id}`) with `1,000x–10,000x` corridor aggregation and backpressure coalescing.
7. **React 18+ Digital Twin Web Interface (`warehouse_sim/frontend/`):** Build the Vite + React 18 + TypeScript + Tailwind CSS + Zustand + Lucide React dark industrial HMI featuring `ControlHeader`, `WarehouseMap` (5 color-coded Zones + 4 Transport Corridors with 5 directional lanes), unmistakable Pallet vs. Tray visual tokens, smooth mid-corridor interpolation, high-speed flow-rate badges (`LUs/min`), `ZoneCard` station and reserve health gauges (`EMERALD`/`AMBER`/`CRIMSON`), `ReplayTimeline` with SVG sparkline & scrubber, `EntityInspector` drawer, and `OrderGeneratorModal`.

## Non-Goals
- **Automatic High Bay Replenishment:** On `HIGH_BAY_STOCKOUT`, affected `PIO`s transition to `OrderStatus.BLOCKED`; automatic High Bay replenishment is out of scope.
- **Hardware PLC Protocols:** Direct PLC communication protocols are out of scope.

## Users
- **Simulation Engineers & Researchers:** Run configurable warehouse throughput experiments, inspect live `1x`–`10,000x` material flows, scrub historical timelines, inspect individual LUs/stations/orders, and trigger on-demand PIO batches via the Digital Twin web interface or CLI.

## Constraints
- **Directory Layout:** Core engine lives under `warehouse_sim/src/`, FastAPI backend lives under `warehouse_sim/backend/`, and React frontend lives under `warehouse_sim/frontend/`.
- **Runtime & Environment:** Python 3.13 inside `warehouse_sim/.venv` (extending dependencies with `fastapi`, `uvicorn[standard]`, `websockets`, `httpx`), and Node.js / Vite + React 18 + TypeScript + Tailwind CSS + Zustand + Lucide React in `warehouse_sim/frontend/`.
- **Default Persistence Path:** SQLite database defaults to `warehouse_sim/data/warehouse_sim.db` with `WAL` mode and `busy_timeout=5000`.
- **Speed Multiplier Invariance & Frame Throttling:** Bit-for-bit determinism (`compute_state_digest()`) across `1x`–`10,000x` is preserved; WebSocket frames are throttled to `20–30 Hz` (`33.3ms–50.0ms`) wall-clock intervals and `< 64 KB` per frame (`sample_lus` capped at 100, high-speed corridor tokens capped at 50 per corridor when `speed >= 1000x`).

## Success Criteria (Milestone v2.0)
- [ ] `MovementRecorder` logs `MovementLog` and `TelemetrySample` intervals during simulation runs, prunes cleanly on `rewind_to_time`, and reconstructs exact `WarehouseSnapshotPayload` state at any arbitrary timestamp `T` with `progress` in `[0.0, 1.0]`.
- [ ] FastAPI server in `warehouse_sim/backend/` serves all REST endpoints (`/api/profiles`, `/load`, `/control`, `/orders/generate`, `/state`, `/timeline`, `/entities/{entity_id}`) and streams `/ws/simulation/{profile_id}` at a throttled `20–30 Hz` wall-clock rate even at `10,000x` speed.
- [ ] React Digital Twin UI in `warehouse_sim/frontend/` builds cleanly and renders all 5 Warehouse Zones and 4 Transport Corridors (5 directional lanes) with distinct Pallet (`24x24` amber square) and Tray (`14x10` emerald rectangle) tokens, smooth transit interpolation, and `1,000x–10,000x` flow-rate badges.
- [ ] Interactive Replay Scrubber (`ReplayTimeline`), Deep Entity Inspection (`EntityInspector`), and On-Demand Order Generation (`OrderGeneratorModal`) work end-to-end against the FastAPI backend.
