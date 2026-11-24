# Architecture

> Refreshed on 2026-11-24 after Milestone `v8.0` completion

## Overview

This repository houses two complementary warehouse simulators sharing YAML scenario conventions and external optimizer integration boundaries:

1. **`warehouse_sim/` (`v1.0`–`v3.0`, `v5.0`–`v8.0`) — Full-Stack Continuous-Time Digital Twin:**
   - **Simulation Core & Persistence (`warehouse_sim/src/`):** Deterministic discrete-event engine (`SCPEngine`, `SimulationClock`, `SCPScheduler`), external & deterministic `PCG64` procedural SKU catalogs (`item_catalog.py`, `warehouse_sim/config/catalogs/*.yaml` scaling to 10,000+ SKUs with compact `SimulationProfile.config_yaml` persistence), configurable parallel capacity-constrained corridor lanes (`corridor_b_paths` & `corridor_c_paths`), dual-mode `PCG64` statistical + exact SKU/case PIO generator (`ExactOrderStrategy`, `auto_mode`, duration-packed virtual concurrency-lane scheduling via `max_concurrent_orders` / `stagger_gap_s`), `MovementRecorder` (5 extended time-series statistics + snapshot reconstruction), SQLite (`WAL`) multi-state ORM with bulk seeding & non-destructive checkpoint branching lineage (`parent_state_id`, `parent_checkpoint_id`, `clone_replay_history`), and Section 5.1 discrete time-bucket repacking optimization YAML export (`repacking_export.py`).
   - **FastAPI REST & WebSocket Backend (`warehouse_sim/backend/`):** Profile/state/checkpoint registry (`RunnerRegistry`), REST control/zone/order-timeline/statistics/PIO-config/branching/catalog/export endpoints (`GET /api/profiles`, `POST /api/profiles/load`, `/checkpoints`, `/branch`, `/statistics`, `GET`/`PUT /orders/config`, `POST /orders/generate`, `GET /export/repacking-yaml`), and 20–30 Hz throttled WebSocket streaming (`extended_statistics`, `state_changed`, paused-state broadcasts, bounded <64 KB frames via `MAX_WS_TOP_SKUS`).
   - **React Digital Twin Frontend (`warehouse_sim/frontend/`):** Multi-route dark industrial HMI (`react-router-dom`) featuring the simplified warehouse overview with KPI HUD & multi-lane transit corridors, 5 dedicated `/zones/*` detail routes, multi-lane/multi-instance `/orders` timeline (`OrderTimelineChart`), `/statistics` time-series charts (`StatisticsPage`, `StatisticsLineChart`, `SkuFilterBar`), slide-over `EntityInspector`, hierarchical `ProfileStateSelector` with Save/Branch checkpoint controls (`ControlHeader`, `ReplayTimeline`), dual-mode `OrderGeneratorModal` with live concurrency schedule preview (`orderSchedulePreview.ts`), and `ExportRepackingModal` for Section 5.1 YAML export in `LIVE` and `REPLAY` modes.
   - **Runner & Docs (`warehouse_sim/run.sh`, `warehouse_sim/main.py`, `warehouse_sim/README.md`):** Launches full-stack UI (`uvicorn` + Vite), standalone backend/frontend, headless CLI, demo, and backend/frontend test suites.

2. **`simplified_warehouse_sim/` (`v4.0`) — Discrete Time-Bucket Optimization & Verification Simulator:**
   - **Contracts, Pre-Computation & Validation (`schemas.py`, `preprocessing.py`, `validation.py`):** Strict Pydantic v2 Section 5.1/5.2 JSON schemas (`1..T_max` bucket indexing), Section 2.5 pre-computations ($CO_{i,t}, NS_{i,t}^{pre}$), and single-pass Section 4 pre-flight validation with structured error codes and `LPP_i == 1` partial-pallet zero-fixing metadata.
   - **Schedule Verification & Simulation (`schedule_verifier.py`, `simulator.py`):** Full Section 3 outbound constraint verification, unnormalized Objective $J$ evaluation, and `DiscreteWarehouseSimulator` supporting single-shot ($1..T_{max}$) and rolling-horizon ($M \le T_{max}$ buckets/step) execution with integer $I_{i,0}$ and backlog carry-over.
   - **Solver Adapters & Orchestration (`solver_adapters.py`, `baseline_solver.py`, `orchestrator.py`):** `CLISolverAdapter` (`stdin`/`stdout` JSON pipe), `StaticScheduleSolverAdapter`, `CallableSolverAdapter`, `DeterministicBaselineSolverAdapter`, and `RollingHorizonOrchestrator`.
   - **YAML Scenarios & CLI (`scenarios.py`, `cli.py`, `__main__.py`, `scenarios/*.yaml`, `run.sh`):** YAML-only scenario loader, 3 canonical scenarios (`section_5_example.yaml`, `rolling_horizon_example.yaml`, `strict_deadline_example.yaml`), and 5 CLI subcommands (`validate-inbound`, `verify-schedule`, `run-single-shot`, `run-rolling-horizon`, `baseline-optimizer`) with exit codes `0`–`4`.

```
┌─────────────────────────────────────────────────────────────────────────┐
│             Detailed Digital Twin (warehouse_sim/)                      │
│  React 18 SPA (frontend/: /, /zones/*, /orders, /statistics)            │
│      ◀─HTTP/WS─▶ FastAPI (backend/)                                     │
│                      │                                                  │
│                      ▼                                                  │
│  SimulationManager ─▶ SCPEngine / Clock / Scheduler / Recorder ─▶ SQLite│
│                       (Branching Checkpoints & 5-Series Telemetry)      │
└─────────────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────────────┐
│          Discrete-Bucket Simulator (simplified_warehouse_sim/)          │
│  YAML Scenario (scenarios.py) / CLI (cli.py, run.sh)                    │
│        │                                                                │
│        ▼                                                                │
│  RollingHorizonOrchestrator                                             │
│   ├─ schemas.py + preprocessing.py (CO_{i,t}, NS_{i,t}^{pre})           │
│   ├─ validation.py (5 Section 4 pre-flight checks)                      │
│   ├─ solver_adapters.py ◀──stdin/stdout JSON──▶ External CLI Optimizer  │
│   │   (CLISolverAdapter / Static / Callable / DeterministicBaseline)    │
│   ├─ schedule_verifier.py (Section 3 constraints + Objective J)         │
│   └─ simulator.py (DiscreteWarehouseSimulator: single-shot / rolling)   │
└─────────────────────────────────────────────────────────────────────────┘
```

## Components

### `warehouse_sim/`
- **`warehouse_sim/src/`:** `item_catalog.py` (external/procedural 10k-SKU catalog loader & `PCG64` archetype generator), `config_schema.py` (`TransportDurationsConfig.corridor_b_paths`/`corridor_c_paths`, `ExactOrderSpec`, `PIOGeneratorConfig`), `models.py` (branch lineage & `TelemetrySample` stats), `database.py` (auto-migrations, bulk seeding, `clone_replay_history`, `branch_from_checkpoint`), `generators/pio_generator.py` (`ExactOrderStrategy`, `_apply_concurrency_lane_schedule`), `simulation/` (`engine.py`, `clock.py`, `scheduler.py`, `bootstrap.py`, `recorder.py`), `services/` (`sim_service.py`, `repacking_export.py` for Section 5.1 YAML export).
- **`warehouse_sim/backend/`:** `main.py`, `routes.py` (including `/export/repacking-yaml` and paginated/searchable SKU endpoints), `runtime.py`, `schemas.py`, `websocket.py` (`MAX_WS_TOP_SKUS` bounded telemetry frames).
- **`warehouse_sim/frontend/src/`:** `App.tsx`, `constants/routes.ts`, `pages/` (`ZoneDetailPage.tsx`, `OrderTimelinePage.tsx`, `StatisticsPage.tsx`), `components/` (`WarehouseMap.tsx`, `ZoneCard.tsx`, `TransitCorridor.tsx`, `EntityInspector.tsx`, `ControlHeader.tsx`, `ProfileStateSelector.tsx`, `OrderGeneratorModal.tsx`, `ExportRepackingModal.tsx`, `ReplayTimeline.tsx`, `orders/ExactOrdersEditor.tsx`, `orders/AutoWaveConfigPanel.tsx`, `orders/OrderTimelineChart.tsx`, `statistics/StatisticsLineChart.tsx`, `statistics/SkuFilterBar.tsx`), `utils/` (`orderBuilder.ts`, `orderSchedulePreview.ts`, `orderTimeline.ts`, `statistics.ts`), `services/api.ts`, `services/websocket.ts`, `store/useSimStore.ts`.
- **`warehouse_sim/config/` & `warehouse_sim/config/catalogs/`:** Warehouse profiles (`default_warehouse.yaml`, `default_warehouse_zero_reserve.yaml`, `high_throughput_warehouse.yaml`, `warehouse_10000_skus.yaml`) and decoupled external/procedural SKU catalogs.
- **`warehouse_sim/run.sh` & `warehouse_sim/README.md`:** Unified launcher for full-stack UI (`uvicorn` + Vite), backend/frontend alone, headless `main.py` CLI/demo (including `--export-repacking-yaml`), and `pytest`/`vitest` suites, plus package quick-start documentation.

### `simplified_warehouse_sim/`
- **`simplified_warehouse_sim/src/simplified_warehouse_sim/`:** `schemas.py`, `preprocessing.py`, `validation.py`, `schedule_verifier.py`, `simulator.py`, `solver_adapters.py`, `baseline_solver.py`, `orchestrator.py`, `scenarios.py`, `cli.py`, `__main__.py`, `__init__.py`.
- **`simplified_warehouse_sim/scenarios/`:** `section_5_example.yaml`, `rolling_horizon_example.yaml`, `strict_deadline_example.yaml`.
- **`simplified_warehouse_sim/run.sh`:** Unified runner for rolling-horizon CLI pipe demo, single-shot, validation, verification, direct CLI subcommands, and `pytest`.

---

*Last updated: 2026-11-24 (Milestone v8.0)*
