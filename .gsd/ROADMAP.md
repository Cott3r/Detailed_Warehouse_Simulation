# ROADMAP.md

> **Current Phase**: Phase 4 — Service Facade, CLI & End-to-End Verification
> **Milestone**: v1.0

## Must-Haves (from SPEC)
- [x] `warehouse_sim/` package layout with Python 3.13 `.venv` and `pytest`
- [x] Validated YAML profiles (`default_warehouse.yaml`, `high_throughput_warehouse.yaml`) and SQLite multi-state persistence (`warehouse_sim/data/warehouse_sim.db`)
- [x] Deterministic `PickingOrderGenerator` with `PCG64` + `uuid5` + `PIOStrategyRegistry`
- [x] Continuous-time `SimulationClock` (`1x`–`10,000x`), `SCPScheduler`, and `SCPEngine` with bit-for-bit determinism, `rewind_to_time`, and `restart_from_genesis`
- [ ] Thread-safe `SimulationManager` and `main.py` CLI (`--demo-multi-state`)

## Phases

### Phase 1: Foundation, Configuration & Persistence
**Status**: ✅ Complete
**Objective**: Set up `warehouse_sim/.venv` and project layout, implement `config_schema.py` + YAML profiles, `models.py` (v1.0 entities), `database.py`, `UnitOfWork`, `StateRepository` (including `GENESIS` checkpointing & `compute_state_digest()`), and unit tests.
**Requirements**: REQ-01, REQ-02, REQ-03, REQ-04

### Phase 2: Picking Order Generator
**Status**: ✅ Complete
**Objective**: Implement `generators/pio_generator.py` with `PIOStrategyRegistry`, statistical distributions (`POISSON`, `UNIFORM`, `NORMAL`, `FIXED`), canonical SKU/PKV sorting, cubature checks, density-based `PickingOrderLine` ordering, and PRNG state export/restore tests.
**Requirements**: REQ-04, REQ-05

### Phase 3: Simulation Clock, Scheduler & Engine
**Status**: ✅ Complete
**Objective**: Implement `simulation/clock.py`, `simulation/scheduler.py`, and `simulation/engine.py` supporting `1x`–`10,000x` batched execution, `ROBOT` station preference, layer-quantized `RPO`s, finite `PICKING_RESERVE` capacity & EDD deadlock prevention, `Hours of Supply`, `HIGH_BAY_STOCKOUT` -> `BLOCKED`, `rewind_to_time()`, and `restart_from_genesis()`.
**Requirements**: REQ-06, REQ-07, REQ-08

### Phase 4: Service Facade, CLI & End-to-End Verification
**Status**: ⬜ Not Started
**Objective**: Implement thread-safe `SimulationManager` (`services/sim_service.py`), `warehouse_sim/main.py` CLI with `--demo-multi-state` and `SIGINT`/`SIGTERM` graceful shutdown, and run the full `pytest` determinism, rewind, restart, and stress verification suite.
**Requirements**: REQ-09, REQ-10

