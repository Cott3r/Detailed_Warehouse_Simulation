# Architecture

> Refreshed on 2026-11-14 after Milestone `v2.0` completion

## Overview

`warehouse_sim/` implements a full-stack discrete-event automated case picking warehouse Digital Twin:
1. **Simulation Core & Persistence (`warehouse_sim/src/`)** — Deterministic discrete-event engine, `PCG64` PIO generator, `MovementRecorder`, and SQLite (`WAL`) multi-state ORM.
2. **FastAPI REST & WebSocket Backend (`warehouse_sim/backend/`)** — Profile/runtime management, REST control/inspection endpoints, and 20–30 Hz throttled WebSocket streaming.
3. **React Digital Twin Frontend (`warehouse_sim/frontend/`)** — Dark industrial HMI with scrollable SVG warehouse map, widened zone cards, directional transit corridors, entity inspector, and order generator modal.

```
┌─────────────────────────────────────────────────────────────────────────┐
│             React 18+ TypeScript SPA (warehouse_sim/frontend/)          │
│  ControlHeader · WarehouseMap (sum-sized viewBox + overflow-auto)       │
│  ZoneCard · TransitCorridor · EntityInspector · OrderGeneratorModal     │
│  Zustand (useSimStore) ──▶ REST (services/api.ts) + WS (websocket.ts)   │
└──────────────────────────────────┬──────────────────────────────────────┘
                                   │ HTTP + WS (20–30 Hz)
                                   ▼
┌─────────────────────────────────────────────────────────────────────────┐
│               FastAPI Backend (warehouse_sim/backend/)                  │
│  main.py · routes.py · websocket.py · runtime.py (RunnerRegistry)       │
│  schemas.py (WarehouseSnapshotPayload, Timeline, EntityInspect)         │
└──────────────────────────────────┬──────────────────────────────────────┘
                                   │
                                   ▼
┌─────────────────────────────────────────────────────────────────────────┐
│             Simulation Core & Persistence (warehouse_sim/src/)          │
│  SimulationManager (services/sim_service.py)                            │
│   ├─ StateBootstrapper (simulation/bootstrap.py)                        │
│   ├─ SCPEngine, SimulationClock, SCPScheduler (simulation/)             │
│   ├─ MovementRecorder (simulation/recorder.py)                          │
│   ├─ PickingOrderGenerator (generators/pio_generator.py)                │
│   └─ SQLModel/SQLAlchemy 2.0 (models.py, database.py -> SQLite WAL)     │
└─────────────────────────────────────────────────────────────────────────┘
```

## Components

### 1. Core Simulation & Persistence (`warehouse_sim/src/`)
- **`config_schema.py` & `warehouse_sim/config/`:** Pydantic v2 YAML validation (`default_warehouse.yaml`, `high_throughput_warehouse.yaml`). `ClockConfig.enable_auto_checkpoints` defaults to `False` to avoid continuous `AUTO` checkpoint overhead while keeping `GENESIS`, `MANUAL`, and replay infrastructure intact.
- **`models.py` & `database.py`:** SQLite (`WAL`, `PRAGMA foreign_keys=ON`) ORM partitioned by `state_id`. Includes `MovementLog` and `TelemetrySample` (composite `(state_id, enter_sim_time, exit_sim_time)` index, excluded from `compute_state_digest()`).
- **`simulation/recorder.py` (`MovementRecorder`):** Records storage, corridor transit, and station intervals + `SCHEDULER_TICK` telemetry samples, prunes on rewind (`prune_after_rewind`), and reconstructs point-in-time `WarehouseSnapshotPayload` DTOs.
- **`simulation/engine.py`, `clock.py`, `scheduler.py`, `bootstrap.py`:** `(sim_time, priority, sequence_id)` discrete event loop, `1x`–`10,000x` speed scaling, `ROBOT`-preferred repacking, finite `PICKING_RESERVE` gating, and `SimulationManager` (`services/sim_service.py`) 30 Hz slice loop.

### 2. FastAPI Backend (`warehouse_sim/backend/`)
- **`runtime.py` (`RunnerRegistry`, `ProfileRunner`):** Manages per-profile `SimulationManager` instances and ~30 Hz WebSocket fan-out with slow-consumer frame coalescing.
- **`routes.py` & `websocket.py`:** Exposes `/api/profiles`, `/api/profiles/load`, `/api/simulation/{profile_id}/control`, `/api/simulation/{profile_id}/orders/generate`, `/api/simulation/{profile_id}/state`, `/api/simulation/{profile_id}/timeline`, `/api/simulation/{profile_id}/entities/{entity_id}`, and `/ws/simulation/{profile_id}`.

### 3. React Digital Twin Frontend (`warehouse_sim/frontend/src/`)
- **`App.tsx` & `ControlHeader.tsx`:** Simplified operational header (profile selector, play/pause/step, speed selector, order generator trigger) with `Save State`, mode toggle, and `ReplayTimeline` omitted from the active viewport (background store/replay code retained).
- **`WarehouseMap.tsx`, `ZoneCard.tsx`, `TransitCorridor.tsx`:** Widened zone cards and `foreignObject` containers with responsive wrapping; SVG `viewBox` dynamically sized from the sum of all zone containers and corridors inside an `overflow-auto` scroll container.
- **`EntityInspector.tsx` & `OrderGeneratorModal.tsx`:** Slide-over inspection drawer (LU, Station, RPO, PIO, TPO) and runtime PIO wave generator modal.

---

*Last updated: 2026-11-14 (Milestone v2.0)*
