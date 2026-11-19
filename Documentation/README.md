# Configurable Simulated Warehouse (SCP System) — Master Specification

## 1. Overview & Objective
- **Summary:** This specification suite defines the architecture, domain models, configuration schemas, simulation engine, and service contracts for the **Configurable Simulated Warehouse (Automated Case Picking / SCP System)** (`warehouse_sim`). The system models end-to-end automated case picking flows on a continuous timescale (supporting live time-scaling from `0.1x` / `1x` to `10,000x` real-time), enforces **strict bit-for-bit determinism** across all speed multipliers, supports **reversing (rewinding) to any prior simulation state or restarting from `sim_time = 0.0`**, persists isolated simulation states per configuration profile in SQLite, supports **modifiable and exact Picking Order (`PIO`) generation** (`statistical`, `exact_repeat`, and `exact_queue` automatic wave modes plus live `auto_generate_pios` / `order_arrival_interval_s` reconfiguration and manual exact/statistical batch injection), and exposes a decoupled service layer, FastAPI backend, and React Digital Twin UI.
- **Scope:**
  - **Included:** Complete technical specifications for all modules under `warehouse_sim/`, including domain entities (`Item`, `PKV`, `LA`, `Cubature`, `LU`, `RPO`, `PIO`, `TPO`, `RepackingStation`, `StorageArea`, `SimulationState`, `SimulationCheckpoint`, `SimulationEventRecord`, `MovementLog`, `TelemetrySample`), YAML configuration schemas (with `ExactOrderLineSpec`, `ExactOrderSpec`, and `PIOGeneratorConfig` v5.0 extensions), pluggable `PickingOrderGenerator` (`StatisticalMultiSKUStrategy`, `ABCVelocityWeightedStrategy`, and zero-PRNG `ExactOrderStrategy`), deterministic PRNG/ID management, continuous-time `SimulationClock` (`1x`–`10,000x`), `SCPEngine` and `SCPScheduler` (with robot station preference, Picking Reserve Hours-of-Supply tracking, live PIO config updates & wave rescheduling, state rewind/time-travel, and genesis restart), the FastAPI-ready `SimulationManager` service facade, interval-based `MovementRecorder`, FastAPI REST + throttled WebSocket backend (`warehouse_sim/backend/`), and the React 18+ TypeScript Digital Twin visualization dashboard (`warehouse_sim/frontend/`).
  - **Out of Scope:** Direct implementation of hardware PLC communication protocols.
- **Related Docs:**
  - [01_Domain_Models_and_Persistence.md](./01_Domain_Models_and_Persistence.md)
  - [02_Configuration_and_Profiles.md](./02_Configuration_and_Profiles.md)
  - [03_Picking_Order_Generator.md](./03_Picking_Order_Generator.md)
  - [04_Simulation_Clock_and_Engine.md](./04_Simulation_Clock_and_Engine.md)
  - [05_Service_Layer_and_CLI.md](./05_Service_Layer_and_CLI.md)
  - [06_Historical_Replay_and_FastAPI_Backend.md](./06_Historical_Replay_and_FastAPI_Backend.md)
  - [07_React_Frontend_and_Visualization.md](./07_React_Frontend_and_Visualization.md)

## 2. Architectural Impact & Integration
- **Affected Components:**
  - **Configuration & Validation Layer (`warehouse_sim/src/config_schema.py`, `warehouse_sim/config/*.yaml`):** Parses and validates warehouse topologies, station capabilities, item catalogs, PKVs, exact order specifications, and generator settings. See [02_Configuration_and_Profiles.md](./02_Configuration_and_Profiles.md).
  - **Persistence & ORM Layer (`warehouse_sim/src/database.py`, `warehouse_sim/src/models.py`):** Provides SQLModel/SQLAlchemy 2.0 entities, unit-of-work transaction management, legacy SQLite schema migration, and multi-profile state isolation including live `pio_config_json` and `exact_wave_cursor` persistence. See [01_Domain_Models_and_Persistence.md](./01_Domain_Models_and_Persistence.md).
  - **Order Generation Layer (`warehouse_sim/src/generators/pio_generator.py`):** Implements the Strategy pattern (`StatisticalMultiSKUStrategy`, `ABCVelocityWeightedStrategy`, and `ExactOrderStrategy`) plus `generate_exact_orders()` and `generate_wave()` supporting statistical, `exact_repeat`, and `exact_queue` waves (`stop` or `fallback_statistical` on exhaustion). See [03_Picking_Order_Generator.md](./03_Picking_Order_Generator.md).
  - **Simulation Core (`warehouse_sim/src/simulation/{bootstrap.py,clock.py,engine.py,scheduler.py,recorder.py}`):** Executes the continuous-time event loop, material flows, station dispatching, capacity enforcement, live `SCPEngine.update_pio_config()` wave rescheduling, and movement recording. See [04_Simulation_Clock_and_Engine.md](./04_Simulation_Clock_and_Engine.md).
  - **Application Service & Runner Layer (`warehouse_sim/src/services/sim_service.py`, `warehouse_sim/main.py`, `warehouse_sim/run.sh`):** Exposes thread-safe, Pydantic-backed control, live PIO config inspection/mutation (`get_pio_config`, `update_pio_config`), extended batch injection (`trigger_pio_batch`), and telemetry interfaces for CLI and FastAPI consumers. See [05_Service_Layer_and_CLI.md](./05_Service_Layer_and_CLI.md).
  - **FastAPI Backend (`warehouse_sim/backend/{main.py,routes.py,runtime.py,schemas.py,websocket.py}`):** Exposes REST profile/control/orders endpoints (`GET`/`PUT /api/simulation/{profile_id}/orders/config`, `POST /api/simulation/{profile_id}/orders/generate`), throttled WebSocket broadcasts (including paused-state updates), and replay endpoints. See [06_Historical_Replay_and_FastAPI_Backend.md](./06_Historical_Replay_and_FastAPI_Backend.md).
  - **React Digital Twin Frontend (`warehouse_sim/frontend/`):** Visualizes live/replay warehouse state, `ControlHeader` auto-wave controls, and the `OrderGeneratorModal` (`ExactOrdersEditor`, `AutoWaveConfigPanel`). See [07_React_Frontend_and_Visualization.md](./07_React_Frontend_and_Visualization.md).
- **System Flow:**
  1. **Initialization:** `SimulationManager.load_config()` parses a YAML configuration file into a validated `WarehouseConfig` Pydantic model and registers or retrieves a `SimulationProfile` in SQLite.
  2. **State Creation / Resumption:** `SimulationManager.create_state()` seeds initial inventory in the **High Bay Reserve** (and optionally the **Picking Reserve**) inside a scoped `state_id` namespace and persists the initial `pio_config_json` and `exact_wave_cursor = 0`, or `resume_state()` restores an existing snapshot from SQLite and synchronizes live config state.
  3. **Demand Generation (Automatic & Manual, Statistical & Exact):** `PickingOrderGenerator` generates `PickingOrder` (`PIO`) records automatically at `order_arrival_interval_s` waves when `auto_generate_pios` is enabled—using `"statistical"`, `"exact_repeat"`, or `"exact_queue"` (stepping through `exact_wave_queue` via `exact_wave_cursor` with `"stop"` or `"fallback_statistical"` exhaustion behavior)—and supports live runtime reconfiguration (`auto_generate_pios`, `order_arrival_interval_s`, `auto_wave_batch_size`, `auto_mode`, `exact_orders`, `exact_wave_queue`, `queue_exhausted_behavior`) as well as manual on-demand statistical or exact batch generation (`trigger_pio_batch`) without mutating the `PCG64` PRNG stream in exact mode.
  4. **Replenishment & Scheduling (`SCPScheduler`):** Evaluates pending `PIO` case requirements against current **Picking Reserve** inventory and in-flight orders. When deficits exist and Picking Reserve capacity (`picking_reserve_max_trays`) permits, it generates **Repacking Orders (`RPO`)** (in whole layers per PKV) and dispatches **Transport Orders (`TPO`)** from the **High Bay Reserve** to **Repacking Stations** (preferring `ROBOT` stations whenever the source Loading Unit is robot-compatible).
  5. **Depalletizing & Tray Storage (`SCPEngine`):** Repacking Stations process one `RPO` at a time, converting pallet layers into single-case `TRAY` Loading Units (`LU`). Trays travel via `TPO` to the **Picking Reserve**; partially depalletized source pallets return via `TPO` to the **High Bay Reserve**.
  6. **Order Picking & Palletizing (`SCPEngine`):** Once all required cases for a `PIO` reside in the **Picking Reserve** at or after `planned_start_time`, an available **Picking / Palletizing Station** (`ROBOT`) locks the `PIO` (processing one `PIO` at a time), requests sequential `TPO` deliveries of single-case Trays from the Picking Reserve, stacks cases onto an inhomogeneous target outbound `PALLET` LU, and dispatches the finished pallet to the **Shipping Buffer**.
  7. **Continuous Clock & Telemetry:** `SimulationClock` advances `sim_time` continuously from `1x` to `10,000x`, batching state commits per tick/event window and continuously updating the Picking Reserve **Hours of Supply** metric.
  8. **Deterministic Checkpointing, Rewind & Restart:** Every state creation records an immutable `GENESIS` (`sim_time = 0.0`) checkpoint, and periodic/manual checkpoints persist the complete entity state, serialized `PCG64` PRNG bit-generator state, live `pio_config_json` and `exact_wave_cursor`, monotonic sequence counters, and pending `SimEvent` queue. Users can revert to any saved checkpoint (`revert_to_checkpoint`), rewind to any arbitrary prior timestamp (`rewind_to_time`) via nearest-checkpoint restoration plus deterministic event replay (under the checkpointed `pio_config_json` and `exact_wave_cursor`), or restart cleanly from `t = 0.0` (`restart_state`), restoring initial `GENESIS` config and `exact_wave_cursor = 0`.

```mermaid
flowchart LR
    HBR["High Bay Reserve (Infinite Pallets)"] -->|TPO: Source Pallet| RPS["Repacking Station (ROBOT preferred / WORKER)"]
    RPS -->|TPO: Partial Pallet Return| HBR
    RPS -->|TPO: Single-Case Trays| PR["Picking Reserve (Finite Tray Capacity)"]
    PR -->|TPO: Sequential Case Trays| PPS["Picking / Palletizing Station (ROBOT)"]
    PPS -->|TPO: Finished Outbound Pallet| SB["Shipping Buffer (Infinite Pallets)"]
```

## 3. Technical Design
- **Data Models & Schemas:**
  - Actual implemented project directory layout under `warehouse_sim/`:
    ```text
    warehouse_sim/
    ├── config/
    │   ├── default_warehouse.yaml
    │   └── high_throughput_warehouse.yaml
    ├── backend/
    │   ├── __init__.py
    │   ├── main.py                  # FastAPI app, CORS, lifespan management
    │   ├── routes.py                # REST endpoints for profiles, controls, orders/config, orders/generate, replay
    │   ├── runtime.py               # ProfileRunner, RunnerRegistry, paused/live WS snapshot broadcasts
    │   ├── schemas.py               # Pydantic request/response models (snapshots, PIOConfigResponse, ExactOrders, etc.)
    │   └── websocket.py             # Throttled 20-30 FPS WebSocket broadcaster & command handler
    ├── src/
    │   ├── __init__.py
    │   ├── config_schema.py
    │   ├── database.py
    │   ├── models.py
    │   ├── generators/
    │   │   ├── __init__.py
    │   │   └── pio_generator.py
    │   ├── simulation/
    │   │   ├── __init__.py
    │   │   ├── bootstrap.py         # Initial inventory, storage areas, stations, and genesis seeding
    │   │   ├── clock.py
    │   │   ├── engine.py
    │   │   ├── scheduler.py
    │   │   └── recorder.py          # Interval-based MovementLog recorder & state reconstructor
    │   └── services/
    │       ├── __init__.py
    │       └── sim_service.py
    ├── frontend/
    │   ├── package.json
    │   ├── vite.config.ts
    │   ├── index.html
    │   └── src/
    │       ├── main.tsx
    │       ├── App.tsx
    │       ├── types/warehouse.ts   # TypeScript interfaces matching FastAPI schemas
    │       ├── store/useSimStore.ts # Zustand store handling WebSocket stream, ordersConfig & Replay scrubbing
    │       ├── hooks/
    │       │   └── useSimAutoRefresh.ts
    │       ├── pages/
    │       │   ├── OrderTimelinePage.tsx
    │       │   └── ZoneDetailPage.tsx
    │       ├── services/
    │       │   ├── api.ts           # REST API client (including getOrdersConfig / updateOrdersConfig)
    │       │   └── websocket.ts     # Resilient WebSocket connection manager
    │       ├── utils/
    │       │   ├── orderBuilder.ts  # Exact-order builders, SKU/cubature preview & validation helpers
    │       │   └── orderTimeline.ts # Timeline binning & charting utilities
    │       └── components/
    │           ├── ControlHeader.tsx       # Profile selector, Live/Replay toggle, Auto-Wave pill/toggle, 1x-10,000x controls
    │           ├── WarehouseMap.tsx        # SVG schematic map with zones & animated transport corridors
    │           ├── ZoneCard.tsx            # High Bay, Repacking Stations, SCP Reserve, Picking Stations, Shipping
    │           ├── TransitCorridor.tsx     # Moving Pallet & Tray tokens at exact progress (0.0 - 1.0)
    │           ├── EntityInspector.tsx     # Side panel inspecting clicked LUs, Stations, RPOs, PIOs, TPOs
    │           ├── ReplayTimeline.tsx      # Time scrubber with SCP Reserve capacity & Hours-of-Supply chart
    │           ├── OrderGeneratorModal.tsx # Multi-tab modal: Generate Batch (Statistical/Exact) & Auto-Wave Config
    │           ├── orders/
    │           │   ├── AutoWaveConfigPanel.tsx # Live auto_generate_pios, interval, mode, exact queue & exhaustion panel
    │           │   ├── ExactOrdersEditor.tsx   # Reusable exact order + SKU/case line builder with cubature checks
    │           │   └── OrderTimelineChart.tsx
    │           └── zone-detail/
    │               ├── ZoneDetailShared.tsx
    │               └── ZoneSpecificViews.tsx
    ├── tests/                       # Pytest unit, determinism, service, API & E2E suites
    ├── main.py
    ├── requirements.txt
    └── run.sh                       # Unified launcher for backend, frontend, CLI, demo, and test suites
    ```
  - All persistent models inherit from `SQLModel` (`table=True`), partitioned by `state_id: UUID` referencing `SimulationState.id` so multiple simulation runs and profiles coexist in a single SQLite database without collision.
- **Interfaces & Contracts:**
  - **Runtime Environment:** Python `>=3.11` (verified on Python `3.13`).
  - **Required Dependencies (`warehouse_sim/requirements.txt`):** `sqlmodel>=0.0.16`, `sqlalchemy>=2.0.25`, `pydantic>=2.6.0`, `pyyaml>=6.0.1`, `numpy>=2.1.0` (for statistical distributions in PIO generation), `rich>=13.7.0` (optional CLI telemetry formatting), `pytest>=8.0.0`, `fastapi>=0.110.0`, `uvicorn[standard]>=0.28.0`, `websockets>=12.0`, `httpx>=0.27.0`.
  - Cross-module interaction occurs strictly via typed Pydantic/SQLModel DTOs and the `UnitOfWork` repository session interface defined in [01_Domain_Models_and_Persistence.md](./01_Domain_Models_and_Persistence.md) and [05_Service_Layer_and_CLI.md](./05_Service_Layer_and_CLI.md).
- **Core Logic & Rules:**
  - **Single-Case Tray Invariant:** Every `LoadingUnit` stored in the `PICKING_RESERVE` must use a `TRAY` Loading Aid, be homogeneous, and hold a quantity of exactly `1` Case.
  - **Layer-Quantized Depalletizing:** Repacking from a source pallet occurs strictly in multiples of `1 Layer` (`M` Cases as defined by the active `PackagingVersion`).
  - **Strict Station Exclusivity:** Each Repacking Station processes at most `1` active `RPO` at any given `sim_time`; each Picking Station processes at most `1` active `PIO` at any given `sim_time`.
  - **Robot Preference Rule:** Whenever an `RPO` involves a robot-compatible `LoadingUnit` (`is_robot_compatible == True`), the scheduler must assign it to an idle or earliest-available `ROBOT` Repacking Station before falling back to a `WORKER` station.
  - **Picking Reserve Capacity Gate:** The sum of currently stored Trays in the Picking Reserve plus inbound Trays from active/in-transit `RPO`s and `TPO`s must never exceed `picking_reserve_max_trays`.
  - **Strict Determinism & Speed-Multiplier Invariance:** All randomness (`PCG64` PRNG stream), entity UUIDs (`uuid5` over state namespace + monotonic `next_entity_seq`), barcodes, and discrete event ordering `(sim_time, priority, sequence_id)` are strictly deterministic. Exact order generation (`ExactOrderStrategy`) consumes zero `PCG64` PRNG calls, preserving downstream statistical PRNG trajectories across manual or automatic exact-order injections. Advancing virtual time at `1x`, `100x`, or `10,000x` yields the exact same database state at any target `sim_time`.
  - **Reversibility & Genesis Restart (Including Live PIO Config):** Every `SimulationState` maintains a lineage of `SimulationCheckpoint` snapshots starting with an immutable `GENESIS` snapshot at `sim_time = 0.0`, capturing both `pio_config_json` and `exact_wave_cursor` inside `SimulationState` and `compute_state_digest()`. Rewinding to a prior timestamp $t_{\text{target}} < t_{\text{current}}$ restores the latest checkpoint at $t_{\text{ckpt}} \le t_{\text{target}}$ and deterministically replays events up to $t_{\text{target}}$ under that checkpoint's `pio_config_json` and `exact_wave_cursor`; restarting restores the `GENESIS` snapshot at `sim_time = 0.0`, including initial YAML PIO config and `exact_wave_cursor = 0`.

## 4. Edge Cases & Error Handling
- **Boundary Conditions:**
  - **Picking Reserve Saturation (`100%` Capacity Allocated):** If a `PIO` requires additional cases not currently in the Picking Reserve while the reserve is full of trays allocated to later orders, `SCPScheduler` halts new `RPO` releases until active `PIO`s consume trays and free capacity, logging a `CapacityBottleneckWarning`.
  - **High-Speed Time Scaling (`10,000x`):** OS `sleep()` granularity (`1ms`–`15ms`) prevents sleeping per individual simulation second at `10,000x`. The clock must advance in discrete event steps or batched time windows (`dt_sim = dt_wall * speed_multiplier`) and flush SQLite writes in a single transaction per batch.
  - **Rewind to Timestamp Between Checkpoints (`t_ckpt < t_target < t_current`):** When `rewind_to_time(t_target)` is requested for a timestamp that does not coincide with an exact saved checkpoint boundary, the engine restores the closest preceding checkpoint (`t_ckpt`) and executes an unthrottled deterministic fast-forward to `t_target` before returning control.
- **Failure Modes:**
  - **Invalid Configuration File:** Missing PKV hierarchies, zero/negative capacities, or unresolvable SKU references raise `ConfigValidationError` at startup before mutating the database.
  - **Corrupted or Interrupted State Save:** All state mutations and manual snapshots execute inside atomic SQLite transactions (`BEGIN IMMEDIATE ... COMMIT`); any exception triggers a full rollback to the previous consistent tick boundary.
  - **Invalid Rewind Target (`t_target < 0.0` or `t_target > current_sim_time`):** Attempting to rewind to a negative timestamp or a future timestamp raises `InvalidRewindTargetError` without altering the active simulation state.

## 5. Verification & Acceptance Criteria
- **Testable Conditions:**
  - Loading both `default_warehouse.yaml` and `high_throughput_warehouse.yaml` creates distinct `SimulationProfile` and `SimulationState` records in SQLite without cross-talk.
  - Running the simulation at `10,000x` speed completes at least 1 simulated hour (`3,600s` of `sim_time`) in approximately `0.36s` of wall-clock time (plus bounded DB flush overhead) while preserving exact event ordering.
  - Pausing a simulation, calling `save_state()`, terminating the process, and calling `resume_state()` reconstructs identical station assignments, in-transit `TPO` progress, Picking Reserve tray counts, and `Hours of Supply` telemetry.
  - **Determinism Invariance Test:** Running the same profile with the same `random_seed` twice—once at `10x` and once at `10,000x`—to `sim_time = 3600.0` produces identical state hashes (`compute_state_digest()`), identical `PIO`/`RPO`/`TPO` IDs and timestamps, and identical inventory locations.
  - **Rewind & Restart Test:** Advancing a simulation to `t = 3600.0`, recording its state digest at `t = 1800.0` along the way, calling `rewind_to_time(1800.0)` produces a state digest at `t = 1800.0` bit-for-bit identical to the original pass; calling `restart_state()` resets `sim_time` to `0.0` with a state digest identical to initial creation, and re-running to `t = 3600.0` reproduces the exact `t = 3600.0` digest.

