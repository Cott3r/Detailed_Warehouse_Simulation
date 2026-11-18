# Architecture

> Refreshed on 2026-11-18 after Milestone `v3.0` completion

## Overview

`warehouse_sim/` implements a full-stack discrete-event automated case picking warehouse Digital Twin:
1. **Simulation Core & Persistence (`warehouse_sim/src/`)** — Deterministic discrete-event engine with parallel capacity-constrained corridor lanes (Corridors B & C), `PCG64` PIO generator, `MovementRecorder`, and SQLite (`WAL`) multi-state ORM.
2. **FastAPI REST & WebSocket Backend (`warehouse_sim/backend/`)** — Profile/runtime management, REST control/zone/order-timeline/inspection endpoints, and 20–30 Hz throttled WebSocket streaming.
3. **React Digital Twin Frontend (`warehouse_sim/frontend/`)** — Multi-route dark industrial HMI (`react-router-dom`) featuring a simplified warehouse overview with multi-lane transit corridors, 5 dedicated zone detail routes, a continuous `sim_time` PIO order timeline, and slide-over `EntityInspector`.

```
┌─────────────────────────────────────────────────────────────────────────┐
│             React 18+ TypeScript SPA (warehouse_sim/frontend/)          │
│  ControlHeader · App Routes (/, /zones/*, /orders) · EntityInspector    │
│   ├─ Overview (/): WarehouseMap · ZoneCard (summary) · TransitCorridor  │
│   ├─ Zone Details (/zones/*): ZoneDetailPage · ZoneDetailShared/Specific│
│   └─ Order Timeline (/orders): OrderTimelinePage · OrderTimelineChart   │
│  Zustand (useSimStore) ──▶ REST (services/api.ts) + WS (websocket.ts)   │
└──────────────────────────────────┬──────────────────────────────────────┘
                                   │ HTTP + WS (20–30 Hz)
                                   ▼
┌─────────────────────────────────────────────────────────────────────────┐
│               FastAPI Backend (warehouse_sim/backend/)                  │
│  main.py · routes.py · websocket.py · runtime.py (RunnerRegistry)       │
│  schemas.py (WarehouseSnapshotPayload, ZoneDetail, OrderTimeline, etc.) │
└──────────────────────────────────┬──────────────────────────────────────┘
                                   │
                                   ▼
┌─────────────────────────────────────────────────────────────────────────┐
│             Simulation Core & Persistence (warehouse_sim/src/)          │
│  SimulationManager (services/sim_service.py)                            │
│   ├─ StateBootstrapper (simulation/bootstrap.py)                        │
│   ├─ SCPEngine, SimulationClock, SCPScheduler (simulation/)             │
│   │   └─ Parallel Corridor B (n) & C (m) lanes + FIFO transit queues    │
│   ├─ MovementRecorder (simulation/recorder.py)                          │
│   ├─ PickingOrderGenerator (generators/pio_generator.py)                │
│   └─ SQLModel/SQLAlchemy 2.0 (models.py, database.py -> SQLite WAL)     │
└─────────────────────────────────────────────────────────────────────────┘
```

## Components

### 1. Core Simulation & Persistence (`warehouse_sim/src/`)
- **`config_schema.py` & `warehouse_sim/config/`:** Pydantic v2 YAML validation (`default_warehouse.yaml`, `high_throughput_warehouse.yaml`). `TransportConfig.corridor_c_paths` configures Corridor C parallel lanes (defaulting to `picking_robot.count`), and `ClockConfig.enable_auto_checkpoints` defaults to `False`.
- **`models.py` & `database.py`:** SQLite (`WAL`, `PRAGMA foreign_keys=ON`) ORM partitioned by `state_id`. Includes `MovementLog` (`lane_index`, interval tracking) and `TelemetrySample` (excluded from `compute_state_digest()`).
- **`simulation/engine.py`, `clock.py`, `scheduler.py`, `bootstrap.py`:** `(sim_time, priority, sequence_id)` discrete event loop, `1x`–`10,000x` speed scaling, parallel lane occupancy (`1` LU per lane) and deterministic FIFO `WAITING_FOR_TRANSPORT` queuing for Corridors B (`n = repacking_robot.count + repacking_worker.count`) and C (`m = corridor_c_paths`), and `SimulationManager` (`services/sim_service.py`).
- **`simulation/recorder.py` (`MovementRecorder`):** Records storage, lane-indexed corridor transit, and station intervals + `SCHEDULER_TICK` telemetry samples, prunes on rewind (`prune_after_rewind`), enforces the `<= 50` corridor LU cap, and suppresses heavy sample payloads when `high_speed_aggregation` is active.

### 2. FastAPI Backend (`warehouse_sim/backend/`)
- **`runtime.py` (`RunnerRegistry`, `ProfileRunner`):** Manages per-profile `SimulationManager` instances, ~30 Hz WebSocket fan-out with slow-consumer frame coalescing, and live/replay entity inspection.
- **`routes.py` & `websocket.py`:** Exposes `/api/health`, `/api/profiles`, `/api/profiles/load`, `/api/simulation/{profile_id}/control`, `/api/simulation/{profile_id}/orders/generate`, `/api/simulation/{profile_id}/state`, `/api/simulation/{profile_id}/timeline`, `/api/simulation/{profile_id}/entities/{entity_id}`, `/api/simulation/{profile_id}/zones/{zone_id}`, `/api/simulation/{profile_id}/orders/timeline`, and `/ws/simulation/{profile_id}`.

### 3. React Digital Twin Frontend (`warehouse_sim/frontend/src/`)
- **`App.tsx`, `constants/routes.ts`, `ControlHeader.tsx`:** Client-side `react-router-dom` navigation across `/` (Overview), `/zones/high-bay`, `/zones/repacking`, `/zones/picking-reserve`, `/zones/picking`, `/zones/shipping-buffer`, and `/orders` (Order Timeline), plus simulation controls and `OrderGeneratorModal`.
- **`WarehouseMap.tsx`, `ZoneCard.tsx`, `TransitCorridor.tsx`:** Simplified overview showing operational summary metrics per zone card and `n`/`m` parallel lanes + queue badges on Corridors B and C inside an `overflow-auto` SVG viewport.
- **`pages/ZoneDetailPage.tsx` & `components/zone-detail/` (`ZoneDetailShared.tsx`, `ZoneSpecificViews.tsx`):** Dedicated per-zone live/replay inventory, station, worker, robot, pallet, tray, and SKU tables with `useSimAutoRefresh` polling and `EntityInspector` drill-down.
- **`pages/OrderTimelinePage.tsx`, `components/orders/OrderTimelineChart.tsx`, `utils/orderTimeline.ts`:** Continuous `sim_time` horizontal stage-span chart (`Planned → Repacking/Stock Prep → Picking → Shipped/Blocked`) across all PIOs.
- **`components/EntityInspector.tsx` & `store/useSimStore.ts`:** Slide-over inspection drawer (`LU`, `STATION`, `RPO`, `PIO`, `TPO`, `ZONE`) with lineage/corridor-lane display and automatic stale-selection cleanup on `loadProfile` and `rewindToTime`.

---

*Last updated: 2026-11-18 (Milestone v3.0)*
