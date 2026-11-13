# Architecture

> Refreshed on 2026-11-13 after Milestone `v1.0` completion

## Overview

The repository contains the implemented **`warehouse_sim` v1.0** discrete-event automated case picking warehouse simulator alongside the **GSD Methodology Framework** and **technical specifications (`Documentation/`)**.

```
┌─────────────────────────────────────────────────────────────────────────┐
│                     IMPLEMENTED: warehouse_sim/ (v1.0)                  │
│                                                                         │
│  YAML Profiles (config/*.yaml) + CLI (main.py, rich, SIGINT/SIGTERM)    │
│                                  │                                      │
│                                  ▼                                      │
│          SimulationManager (src/services/sim_service.py)                │
│          - Thread-safe RLock per run_slice(), O(1) cached telemetry     │
│                                  │                                      │
│        ┌─────────────────────────┼─────────────────────────┐            │
│        ▼                         ▼                         ▼            │
│  StateBootstrapper        SCPEngine & Clock         PickingOrderGen     │
│  (simulation/bootstrap)   (simulation/engine,       (generators/        │
│                           clock, scheduler)          pio_generator)     │
│        │                         │                         │            │
│        └─────────────────────────┼─────────────────────────┘            │
│                                  ▼                                      │
│     SQLModel / SQLAlchemy 2.0 + StateRepository + UnitOfWork            │
│     (src/models.py, src/database.py -> data/warehouse_sim.db [WAL])     │
└─────────────────────────────────────────────────────────────────────────┘
                                   │
                                   ▼  (Reserved for v2.0)
┌─────────────────────────────────────────────────────────────────────────┐
│  PLANNED v2.0: MovementRecorder + FastAPI (backend/) + React (frontend/)│
└─────────────────────────────────────────────────────────────────────────┘
```

## Components

### 1. Configuration & Profiles (`warehouse_sim/src/config_schema.py`, `warehouse_sim/config/`)
- **Purpose:** Validates warehouse topology, storage area capacities, repacking/picking station capabilities, SKU/PKV hierarchies, cubature bounds, and PIO generator distributions via Pydantic v2.
- **Profiles:** `default_warehouse.yaml` and `high_throughput_warehouse.yaml`.

### 2. Persistence & State Management (`warehouse_sim/src/models.py`, `warehouse_sim/src/database.py`)
- **Purpose:** SQLModel / SQLAlchemy 2.0 ORM entities partitioned by `state_id: UUID` stored in SQLite (`WAL`, `PRAGMA foreign_keys=ON`, `busy_timeout=5000`, default `warehouse_sim/data/warehouse_sim.db`).
- **Core Classes:** `DatabaseManager`, `UnitOfWork`, `StateRepository` (ORM-driven `create_checkpoint()` / `restore_checkpoint_into_active()` with deterministic `uuid5` remapping), and canonical SHA-256 `compute_state_digest(state_id)`.

### 3. Picking Order Generator (`warehouse_sim/src/generators/pio_generator.py`)
- **Purpose:** Deterministic `PickingOrderGenerator` + extensible `PIOStrategyRegistry` (`"statistical_multi_sku"`, `"abc_velocity_weighted"`).
- **Determinism & Invariants:** Uses `numpy.random.Generator(PCG64)` over canonically sorted `Item` (`item_number`) and `PackagingVersion` (`version_code`) catalogs, `uuid5` primary keys, cubature overflow handling (`"split"` / `"cap"`), and pack-pattern density-sorted `PickingOrderLine`s.

### 4. Simulation Core (`warehouse_sim/src/simulation/`)
- **`bootstrap.py` (`StateBootstrapper`):** Seeds storage areas, `RepackingStation`s, loading aids, cubatures, items, initial High Bay pallets / Picking Reserve trays, initial scheduled events, and `t = 0.0` `GENESIS` checkpoint.
- **`clock.py` (`SimulationClock`):** Continuous-time `1x`–`10,000x` speed-scaled clock with batched simulation slice execution.
- **`scheduler.py` (`SCPScheduler`):** `ROBOT`-preferred repacking station assignment with `<= 1` order exclusivity and SLA-guarded `WORKER` fallback, layer-quantized `RPO` release, finite `PICKING_RESERVE` capacity gating, EDD head-of-line deficit reservation (`D_head`), `HIGH_BAY_STOCKOUT` -> `OrderStatus.BLOCKED`, and `Hours of Supply` telemetry.
- **`engine.py` (`SCPEngine`):** Strict `(sim_time, priority, sequence_id)` discrete event loop (`round(sim_time, 6)` quantization, persisted `SimulationEventRecord` heap state), `rewind_to_time()`, and `restart_from_genesis()`.

### 5. Service Facade & CLI (`warehouse_sim/src/services/sim_service.py`, `warehouse_sim/main.py`)
- **`SimulationManager`:** Thread-safe service facade (`threading.RLock` acquired per `run_slice()` batch), Pydantic v2 DTOs (`StateSummaryDTO`, `CheckpointSummaryDTO`, `WarehouseMetricsSnapshot`), and $O(1)$ cached telemetry snapshots.
- **`main.py`:** CLI supporting `--config`, `--speed`, `--duration`, `--db`, and `--demo-multi-state`, rendering `rich` telemetry summary tables and handling `SIGINT`/`SIGTERM` with pause-and-save shutdown checkpoints.

### 6. Verification Suite (`warehouse_sim/tests/`)
- 12 `pytest` modules (`128` tests total) covering config validation, ORM/checkpoint digest determinism, PIO generation, clock/scheduler/engine mechanics, service concurrency, CLI workflows, multi-profile SQLite isolation, `10x` vs `10,000x` cross-speed determinism, arbitrary-timestamp rewind, and `GENESIS` restart.

## Reserved for v2.0 (Not Yet Implemented)
- `MovementRecorder` (`recorder.py`), `MovementLog`, and `TelemetrySample` tables (`Documentation/06_Historical_Replay_and_FastAPI_Backend.md`)
- `warehouse_sim/backend/` (FastAPI REST + WebSocket broadcaster) and `warehouse_sim/frontend/` (React 18+ TypeScript Digital Twin SPA)

---

*Last updated: 2026-11-13 (Milestone v1.0)*
