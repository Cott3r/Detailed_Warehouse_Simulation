# Architecture

> Refreshed on 2026-11-20 after Milestone `v5.0` completion

## Overview

This repository houses two complementary warehouse simulators sharing YAML scenario conventions and external optimizer integration boundaries:

1. **`warehouse_sim/` (`v1.0`–`v3.0`, `v5.0`) — Full-Stack Continuous-Time Digital Twin:**
   - **Simulation Core & Persistence (`warehouse_sim/src/`):** Deterministic discrete-event engine (`SCPEngine`, `SimulationClock`, `SCPScheduler`), parallel capacity-constrained corridor lanes (Corridors B & C), dual-mode `PCG64` statistical + exact SKU/case PIO generator (`ExactOrderStrategy`, `auto_mode` statistical / `exact_repeat` / `exact_queue`, live `PIO_WAVE_ARRIVAL` rescheduling), `MovementRecorder`, and SQLite (`WAL`) multi-state ORM (`pio_config_json`, `exact_wave_cursor`).
   - **FastAPI REST & WebSocket Backend (`warehouse_sim/backend/`):** Profile/runtime management (`RunnerRegistry`), REST control/zone/order-timeline/PIO-config (`GET`/`PUT /orders/config`, extended `POST /orders/generate`)/inspection endpoints, and 20–30 Hz throttled WebSocket streaming (including paused-state broadcasts).
   - **React Digital Twin Frontend (`warehouse_sim/frontend/`):** Multi-route dark industrial HMI (`react-router-dom`) featuring a simplified warehouse overview with multi-lane transit corridors, 5 dedicated zone detail routes, a continuous `sim_time` PIO order timeline, slide-over `EntityInspector`, live `ControlHeader` Auto-Wave controls, and dual-mode Manual + Automatic `OrderGeneratorModal` (`ExactOrdersEditor`, `AutoWaveConfigPanel`).
   - **Runner & Docs (`warehouse_sim/run.sh`, `warehouse_sim/main.py`, `warehouse_sim/README.md`):** Launches full-stack UI (`uvicorn` + Vite), standalone backend/frontend, headless CLI, demo, and backend/frontend test suites.

2. **`simplified_warehouse_sim/` (`v4.0`) — Discrete Time-Bucket Optimization & Verification Simulator:**
   - **Contracts, Pre-Computation & Validation (`schemas.py`, `preprocessing.py`, `validation.py`):** Strict Pydantic v2 Section 5.1/5.2 JSON schemas (`1..T_max` string bucket keys), Section 2.5 pre-computations ($CO_{i,t}, NS_{i,t}^{pre}$), and single-pass Section 4 pre-flight validation with structured error codes and `LPP_i == 1` partial-pallet zero-fixing metadata.
   - **Schedule Verification & Simulation (`schedule_verifier.py`, `simulator.py`):** Full Section 3 outbound constraint verification, unnormalized Objective $J$ evaluation, and `DiscreteWarehouseSimulator` supporting single-shot ($1..T_{max}$) and rolling-horizon ($M \le T_{max}$ buckets/step) execution with integer $I_{i,0}$ and backlog carry-over.
   - **Solver Adapters & Orchestration (`solver_adapters.py`, `baseline_solver.py`, `orchestrator.py`):** `CLISolverAdapter` (`stdin`/`stdout` JSON pipe), `StaticScheduleSolverAdapter`, `CallableSolverAdapter`, `DeterministicBaselineSolverAdapter`, and `RollingHorizonOrchestrator`.
   - **YAML Scenarios & CLI (`scenarios.py`, `cli.py`, `__main__.py`, `scenarios/*.yaml`, `run.sh`):** YAML-only scenario loader, 3 canonical scenarios (`section_5_example.yaml`, `rolling_horizon_example.yaml`, `strict_deadline_example.yaml`), and 5 CLI subcommands (`validate-inbound`, `verify-schedule`, `run-single-shot`, `run-rolling-horizon`, `baseline-optimizer`) with exit codes `0`–`4`.

```
┌─────────────────────────────────────────────────────────────────────────┐
│             Detailed Digital Twin (warehouse_sim/)                      │
│  React 18 SPA (frontend/) ◀─HTTP/WS─▶ FastAPI (backend/)                │
│                                            │                            │
│                                            ▼                            │
│  SimulationManager ─▶ SCPEngine / Clock / Scheduler / Recorder ─▶ SQLite│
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
- **`warehouse_sim/src/`:** `config_schema.py` (`ExactOrderLineSpec`, `ExactOrderSpec`, `PIOGeneratorConfig`), `models.py`, `database.py`, `generators/pio_generator.py` (`ExactOrderStrategy`, `generate_exact_orders()`, `generate_wave()`), `simulation/` (`engine.py`, `clock.py`, `scheduler.py`, `bootstrap.py`, `recorder.py`), `services/sim_service.py` (`get_pio_config()`, `update_pio_config()`, `trigger_pio_batch()`).
- **`warehouse_sim/backend/`:** `main.py`, `routes.py`, `runtime.py`, `schemas.py`, `websocket.py`.
- **`warehouse_sim/frontend/src/`:** `App.tsx`, `constants/routes.ts`, `pages/` (`ZoneDetailPage.tsx`, `OrderTimelinePage.tsx`), `components/` (`WarehouseMap.tsx`, `ZoneCard.tsx`, `TransitCorridor.tsx`, `EntityInspector.tsx`, `ControlHeader.tsx`, `OrderGeneratorModal.tsx`, `ReplayTimeline.tsx`, `orders/ExactOrdersEditor.tsx`, `orders/AutoWaveConfigPanel.tsx`), `utils/orderBuilder.ts`, `services/api.ts`, `store/useSimStore.ts`.
- **`warehouse_sim/run.sh` & `warehouse_sim/README.md`:** Unified launcher for full-stack UI (`uvicorn` + Vite), backend/frontend alone, headless `main.py` CLI/demo, and `pytest`/`vitest` suites, plus package quick-start documentation.

### `simplified_warehouse_sim/`
- **`simplified_warehouse_sim/src/simplified_warehouse_sim/`:** `schemas.py`, `preprocessing.py`, `validation.py`, `schedule_verifier.py`, `simulator.py`, `solver_adapters.py`, `baseline_solver.py`, `orchestrator.py`, `scenarios.py`, `cli.py`, `__main__.py`, `__init__.py`.
- **`simplified_warehouse_sim/scenarios/`:** `section_5_example.yaml`, `rolling_horizon_example.yaml`, `strict_deadline_example.yaml`.
- **`simplified_warehouse_sim/run.sh`:** Unified runner for rolling-horizon CLI pipe demo, single-shot, validation, verification, direct CLI subcommands, and `pytest`.

---

*Last updated: 2026-11-20 (Milestone v5.0)*
