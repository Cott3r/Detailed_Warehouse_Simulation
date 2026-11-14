# REQUIREMENTS.md

## v1.0 Requirements
| ID | Requirement | Source | Status |
|----|-------------|--------|--------|
| REQ-01 | Project scaffolding under `warehouse_sim/` with Python 3.13 `.venv`, `requirements.txt`, and `pytest` | SPEC goal 1 | Complete (`Phase 1 01-PLAN.md`) |
| REQ-02 | Pydantic YAML configuration schema (`config_schema.py`) and sample profiles (`default_warehouse.yaml`, `high_throughput_warehouse.yaml`) with cubature, PKV, and capacity guards | SPEC goal 1 | Complete (`Phase 1 01-PLAN.md`) |
| REQ-03 | SQLModel domain models (`models.py`) partitioned by `state_id` (excluding v2.0 `MovementLog`/`TelemetrySample`), SQLite `WAL` engine (`database.py`), `UnitOfWork`, and `StateRepository` with `GENESIS`/manual/auto checkpoints and `compute_state_digest()` | SPEC goal 1 | Complete (`Phase 1 02-PLAN.md`, `03-PLAN.md`) |
| REQ-04 | Deterministic `PCG64` PRNG state serialization (`rng_state_json`), monotonic `next_entity_seq`/`next_event_seq`, and `uuid5` deterministic primary key generation | SPEC goal 1, 2 | Complete (`Phase 1 02-PLAN/03-PLAN`, `Phase 2 01-PLAN/02-PLAN`) |
| REQ-05 | Extensible `PickingOrderGenerator` and `PIOStrategyRegistry` (`generators/pio_generator.py`) with `POISSON`/`UNIFORM`/`NORMAL`/`FIXED` distributions, cubature validation, and density-sorted `PickingOrderLine`s | SPEC goal 2 | Complete (`Phase 2 01-PLAN`, `02-PLAN`) |
| REQ-06 | Continuous-time `SimulationClock` (`1x`–`10,000x` speed-scaling target, batched execution) | SPEC goal 3 | Complete (`Phase 3 01-PLAN.md`) |
| REQ-07 | `SCPScheduler` with `ROBOT`-preferred repacking station assignment, layer-quantized `RPO` release, finite `PICKING_RESERVE` capacity gating, EDD deadlock prevention, `HIGH_BAY_STOCKOUT` -> `BLOCKED`, and `Hours of Supply` calculation | SPEC goal 3 | Complete (`Phase 3 02-PLAN.md`) |
| REQ-08 | `SCPEngine` discrete event loop (`(sim_time, priority, sequence_id)`), material flow execution, checkpointing, `rewind_to_time()`, and `restart_from_genesis()` | SPEC goal 3 | Complete (`Phase 3 03-PLAN.md`, `04-PLAN.md`) |
| REQ-09 | Thread-safe `SimulationManager` (`services/sim_service.py`) with `RLock`, Pydantic DTOs, $O(1)$ cached telemetry, and `main.py` CLI (`--config`, `--db`, `--speed`, `--duration`, `--demo-multi-state`, `SIGINT`/`SIGTERM` handling) | SPEC goal 4 | Complete (`Phase 4 01-PLAN.md`, `02-PLAN.md`) |
| REQ-10 | Automated `pytest` suite verifying config validation, domain invariants, cross-speed determinism (`10x` vs `10,000x`), arbitrary-timestamp rewind, genesis restart, and `--demo-multi-state` | SPEC goal 4 | Complete (`Phase 4 01-PLAN.md`..`03-PLAN.md`) |

## Deferred to v2.0 (Milestone v2.0 Active)
| ID | Requirement | Source | Status |
|----|-------------|--------|--------|
| REQ-V2-01 | `MovementRecorder` (`recorder.py`), `MovementLog`, and `TelemetrySample` historical replay tables | `Documentation/06_Historical_Replay_and_FastAPI_Backend.md` | Complete (`Phase 1 01-PLAN.md`..`05-PLAN.md`) |
| REQ-V2-02 | FastAPI REST & WebSocket server (`warehouse_sim/backend/`) and React 18+ TypeScript Digital Twin UI (`warehouse_sim/frontend/`) | `Documentation/06`, `Documentation/07` | In Progress (`Phase 2` Backend Complete; `Phase 3` Core Map/Live Stream Complete; `Phase 4` Scrubber/Inspector/Modal pending) |
