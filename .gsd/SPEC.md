# SPEC.md — Project Specification

> **Status**: `FINALIZED`

## Vision
Build **Configurable Simulated Warehouse (SCP System)** (`warehouse_sim`), a deterministic, continuous-time automated case picking warehouse simulator in Python 3.13. Grounded in [Documentation/README.md](../Documentation/README.md) and specifications `01`–`05`, v1.0 models end-to-end material flows from High Bay Reserve through Repacking Stations (`ROBOT` preferred / `WORKER` fallback) and a finite-capacity Picking Reserve to Picking/Palletizing Stations and Shipping Buffer, with SQLite multi-profile state isolation, pluggable Picking Order (`PIO`) generation, `1x`–`10,000x` time-scaling, bit-for-bit determinism, arbitrary-timestamp rewind, genesis restart, and a CLI/service facade ready for v2.0 FastAPI and React integration.

## Goals
1. **Domain Models, Config & Multi-State SQLite Persistence:** Implement validated YAML configuration profiles (`default_warehouse.yaml`, `high_throughput_warehouse.yaml`), SQLModel/SQLAlchemy 2.0 domain entities partitioned by `state_id`, atomic `UnitOfWork` transactions, `WAL` mode, and `StateRepository` snapshot/checkpoint management in `warehouse_sim/data/warehouse_sim.db`.
2. **Deterministic Picking Order Generation:** Implement the extensible `PickingOrderGenerator` and `PIOStrategyRegistry` supporting `POISSON`, `UNIFORM`, `NORMAL`, and `FIXED` distributions, canonical `item_number`/`version_code` sorting, cubature-bounded `PCG64` sampling, and density-based `PickingOrderLine` pack-pattern ordering.
3. **Continuous-Time SCP Simulation Core:** Implement `SimulationClock` (`1x`–`10,000x` time-scaling target), `SCPScheduler` (robot station preference, layer-quantized `RPO` generation, finite Picking Reserve capacity gating, EDD deadlock prevention, Hours-of-Supply telemetry), and `SCPEngine` (strict `(sim_time, priority, sequence_id)` event ordering, `GENESIS` and periodic checkpoints, `rewind_to_time`, and `restart_from_genesis`).
4. **Service Facade & CLI Runner:** Implement the thread-safe `SimulationManager` (`threading.RLock`, Pydantic DTOs, $O(1)$ cached metrics) and `warehouse_sim/main.py` CLI including `--demo-multi-state`, `SIGINT`/`SIGTERM` graceful pause-and-save, and a comprehensive `pytest` verification suite.

## Non-Goals (Out of Scope for v1.0)
- **Webpage, Backend API & Visualization:** FastAPI REST/WebSocket backend (`warehouse_sim/backend/`), React 18+ TypeScript Digital Twin frontend (`warehouse_sim/frontend/`), `MovementRecorder` (`recorder.py`), `MovementLog`, and `TelemetrySample` tables are deferred to v2.0.
- **Automatic High Bay Replenishment:** On `HIGH_BAY_STOCKOUT`, affected `PIO`s transition to `OrderStatus.BLOCKED`; automatic High Bay replenishment is skipped in v1.0.
- **Hardware PLC Protocols:** Direct PLC communication protocols are out of scope.

## Users
- **Simulation Engineers & Researchers:** Run configurable warehouse throughput experiments, test scheduling/capacity bottlenecks, inspect deterministic state digests, and verify rewind/replay via CLI (`warehouse_sim/main.py`) and `pytest`.
- **v2.0 Backend/Frontend Consumers:** Consume `SimulationManager` and `warehouse_sim/src/*` cleanly from `warehouse_sim/backend/` without refactoring the core engine.

## Constraints
- **Directory Layout:** All v1.0 code lives under `warehouse_sim/` (`src/`, `config/`, `tests/`, `data/`, `main.py`, `requirements.txt`, `.venv/`). `warehouse_sim/backend/` and `warehouse_sim/frontend/` are reserved for v2.0.
- **Runtime & Environment:** Python 3.13 inside a dedicated `warehouse_sim/.venv`, using `sqlmodel`, `sqlalchemy>=2.0`, `pydantic>=2.6`, `pyyaml`, `numpy>=2.1` (`PCG64`), `rich`, and `pytest`.
- **Default Persistence Path:** SQLite database defaults to `warehouse_sim/data/warehouse_sim.db` with `WAL` mode and `busy_timeout=5000`.
- **Speed Multiplier Invariance & Performance:** `10,000x` is a performance goal (not a hard wall-clock pass/fail limit); high-speed execution batches SQLite commits per batch window while guaranteeing **bit-for-bit determinism** (`compute_state_digest()`) across `1x`, `10x`, `100x`, and `10,000x`.
- **Core Domain Invariants:** Single-case `TRAY` in `PICKING_RESERVE`, layer-quantized depalletizing, strict station exclusivity (`<= 1` active order per station), `ROBOT` station preference for robot-compatible LUs, and `PICKING_RESERVE` capacity gating (`current + inbound <= max_trays`).

## Success Criteria
- [ ] `warehouse_sim/.venv` is created with all dependencies installed and `pytest` passes all unit and integration tests.
- [ ] `default_warehouse.yaml` and `high_throughput_warehouse.yaml` load into isolated `SimulationProfile`/`SimulationState` records in `warehouse_sim/data/warehouse_sim.db` without cross-talk.
- [ ] Cross-speed determinism test: running identical seed/profile to `t = 3600.0` at `10x` vs `10,000x` yields identical `compute_state_digest()`, entity UUIDs, and inventory locations.
- [ ] Rewind & genesis restart test: advancing to `t = 3600.0`, rewinding to `t = 1800.0`, and calling `restart_state()` reproduce bit-for-bit identical `state_digest` values at `t = 1800.0`, `t = 0.0` (`GENESIS`), and replayed `t = 3600.0`.
- [ ] `python main.py --demo-multi-state` completes cleanly end-to-end and demonstrates all core invariants.

