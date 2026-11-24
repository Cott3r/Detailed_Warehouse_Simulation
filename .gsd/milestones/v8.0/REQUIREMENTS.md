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

## v2.0 Requirements
| ID | Requirement | Source | Status |
|----|-------------|--------|--------|
| REQ-V2-01 | `MovementRecorder` (`recorder.py`), `MovementLog`, and `TelemetrySample` historical replay tables | `Documentation/06_Historical_Replay_and_FastAPI_Backend.md` | Complete (`v2.0 Phase 1`) |
| REQ-V2-02 | FastAPI REST & WebSocket server (`warehouse_sim/backend/`) and React 18+ TypeScript Digital Twin UI (`warehouse_sim/frontend/`) | `Documentation/06`, `Documentation/07` | Complete (`v2.0 Phases 2–5`) |

## v3.0 Requirements
| ID | Requirement | Source | Status |
|----|-------------|--------|--------|
| REQ-V3-01 | Corridor B enforces configurable `n` (`TransportConfig.corridor_b_paths`, defaulting to `repacking_robot.count + repacking_worker.count`) parallel movement lanes with 1 LU/lane and deterministic FIFO queuing + rewind parity | `ROADMAP.md` (`v3.0`, updated `v7.0`) | Complete (`v3.0 Phase 1 & Phase 5`, `corridor_b_paths` YAML override added `2026-11-23`) |
| REQ-V3-02 | Corridor C enforces configurable `m` (`TransportConfig.corridor_c_paths`, defaulting to `picking_robot.count`) parallel movement lanes with 1 LU/lane and deterministic FIFO queuing + rewind parity | `ROADMAP.md` (`v3.0`) | Complete (`v3.0 Phase 1 & Phase 5`) |
| REQ-V3-03 | Backend telemetry & REST APIs (`lane_count`, `lane_index`, `queued_count`, `/zones/{zone_id}`, `/orders/timeline`, `EntityInspector` lineage/lane parity) | `ROADMAP.md` (`v3.0`) | Complete (`v3.0 Phase 2 & Phase 5`) |
| REQ-V3-04 | Simplified Warehouse Overview (`WarehouseMap`, `ZoneCard` summaries, multi-lane `TransitCorridor` with queue indicators) and `react-router-dom` navigation | `ROADMAP.md` (`v3.0`) | Complete (`v3.0 Phase 3 & Phase 5`) |
| REQ-V3-05 | 5 dedicated `/zones/*` detail routes with `EntityInspector` integration and continuous `sim_time` `/orders` timeline route | `ROADMAP.md` (`v3.0`) | Complete (`v3.0 Phase 4 & Phase 5`) |

## v4.0 Requirements (`simplified_warehouse_sim`)
| ID | Requirement | Source | Status |
|----|-------------|--------|--------|
| REQ-V4-01 | Package scaffolding under `./simplified_warehouse_sim` with Pydantic v2 models matching Section 2, Section 3, and Section 5.1/5.2 JSON schemas (`1..T_max` bucket indexing) of `warehouse_solver_interface_requirements.md` | SPEC v4.0 goal 1 | Complete (`Phase 1 1-PLAN.md`..`3-PLAN.md`) |
| REQ-V4-02 | Automatic pre-processing of Cumulative Picking Order Demand ($CO_{i,t} = \sum_{\tau=1}^t O_{i,\tau}$) and Pre-Replenishment Net Stock ($NS_{i,t}^{pre} = I_{i,0} - CO_{i,t}$) per Section 2.5 | SPEC v4.0 goal 1 | Complete (`Phase 1 1-PLAN.md`..`3-PLAN.md`) |
| REQ-V4-03 | Pre-flight validation layer enforcing all 5 Section 4 checks (Layer Divisibility including $LPP_i = 1 \implies P_{i,t}^{part} = N_{i,t}^{part} = 0$, Capacity Consistency, Weight Normalization, Convex Piecewise Penalty, and Strict Deadline Feasibility) with structured error codes | SPEC v4.0 goal 1 | Complete (`Phase 1 1-PLAN.md`..`3-PLAN.md`) |
| REQ-V4-04 | Outbound schedule validator & KPI evaluator verifying all Section 3 constraints ($Z_t, Z_{min}, Z_{max}, Z_{\Delta}$, station layer-time capacity, $P_{i,t}^{full} + P_{i,t}^{part} \le K_i$, $N_{i,t}, N_{i,t}^{part}, R_{i,t}, CR_{i,t}, W_{i,t}, CW_{i,t}$, $I_{i,t}, \Delta_{i,t}, NS_{i,t}, \theta_t^{(1)}, \theta_t^{(2)}$) and computing objective value $J$ | SPEC v4.0 goal 2 | Complete (`Phase 2 1-PLAN.md`..`2-PLAN.md`) |
| REQ-V4-05 | Discrete time-bucket simulation engine supporting both single-shot horizon execution ($1..T_{max}$) and rolling-horizon execution (applying $M \le T_{max}$ buckets per step, updating $t=0$ inventory $I_{i,0}$, carried-over workload/backlog, and rolling demand $O_{i,t}$) | SPEC v4.0 goal 2 | Complete (`Phase 2 1-PLAN.md`..`2-PLAN.md`) |
| REQ-V4-06 | External Python optimizer CLI adapter (`CLISolverAdapter`) invoking the external optimizer via subprocess CLI with Section 5.1/5.2 JSON payloads, plus static JSON / deterministic fallback adapters for standalone testing | SPEC v4.0 goal 3 | Complete (`Phase 3 1-PLAN.md`..`3-PLAN.md`) |
| REQ-V4-07 | Rolling-horizon orchestrator coordinating snapshot extraction $\rightarrow$ pre-computation & Section 4 validation $\rightarrow$ external CLI optimizer invocation $\rightarrow$ outbound schedule verification $\rightarrow$ bucket execution and trajectory logging | SPEC v4.0 goal 3 | Complete (`Phase 3 1-PLAN.md`..`3-PLAN.md`) |
| REQ-V4-08 | CLI runner (`simplified_warehouse_sim/cli.py` or `main.py`) and reference scenario fixtures (including the exact Section 5.1/5.2 `SKU_A`/`SKU_B` payload example) for single-shot, rolling-horizon, and payload-validation workflows | SPEC v4.0 goal 4 | Complete (`Phase 4 1-PLAN.md`, `2-PLAN.md`) |
| REQ-V4-09 | Automated `pytest` suite under `simplified_warehouse_sim/tests/` proving compliance with every requirement and edge case in `warehouse_solver_interface_requirements.md` | SPEC v4.0 goal 4 | Complete (`Phase 4 1-PLAN.md`..`3-PLAN.md`) |

## v5.0 Requirements (`warehouse_sim` Modifiable & Exact PIO Generation)
| ID | Requirement | Source | Status |
|----|-------------|--------|--------|
| REQ-V5-01 | Preserve backward-compatible statistical PIO generation (`statistical_multi_sku`, `abc_velocity_weighted`, distributions `POISSON`/`NORMAL`/`UNIFORM`/`FIXED`, manual wave overrides, and deterministic `PCG64` checkpoint/rewind) | `ROADMAP.md` (`v5.0`) | Complete (`Phase 1 1-PLAN.md`..`4-PLAN.md`) |
| REQ-V5-02 | Support exact/custom picking order specifications (`ExactOrderSpec` with SKU `item_number` + `cases_needed` lines, optional `simultaneous_items_picked`, lead/slack timing, and cubature/SKU validation) for both manual batches and automatic waves | `ROADMAP.md` (`v5.0`) | Complete (`Phase 1 1-PLAN.md`, `3-PLAN.md`, `4-PLAN.md`) |
| REQ-V5-03 | Support configurable automatic PIO wave mode (`statistical`, `exact_repeat`, `exact_queue` with `stop` or `fallback_statistical` on exhaustion), explicit wave batch count, live `auto_generate_pios` toggle, and live `order_arrival_interval_s` frequency updates with checkpoint/rewind parity | `ROADMAP.md` (`v5.0`) | Complete (`Phase 1 1-PLAN.md`..`4-PLAN.md`) |
| REQ-V5-04 | Expose `SimulationManager`, `ProfileRunner`, Pydantic v2 schemas, and FastAPI endpoints (`GET`/`PUT /simulation/{profile_id}/orders/config` and extended `POST /simulation/{profile_id}/orders/generate`) | `ROADMAP.md` (`v5.0`) | Complete (`Phase 2 1-PLAN.md`..`4-PLAN.md`) |
| REQ-V5-05 | Update `warehouse_sim/frontend` (`OrderGeneratorModal`, store, API client, and types) to configure both manual and automatic order generation (Statistical and Exact SKU/case builders) plus automatic wave frequency (`order_arrival_interval_s`) | `ROADMAP.md` (`v5.0`) | Complete (`Phase 3 1-PLAN.md`..`5-PLAN.md`) |
| REQ-V5-06 | Automated unit, integration, API, and frontend (`pytest`, Vitest, `tsc`, `vite build`) test coverage with zero regressions | `ROADMAP.md` (`v5.0`) | Complete (Verified full `pytest` suite: 344 passed across 23 files, `npm run verify`: `tsc --noEmit` + 20 Vitest files / 247 tests + `vite build`, CLI `--demo-multi-state`, and live Uvicorn+Vite proxy smoke check in `Phase 4 5-PLAN.md`) |


## v6.0 Requirements (`warehouse_sim` Multi-Lane & Multi-Instance Order Timeline)
| ID | Requirement | Source | Status |
|----|-------------|--------|--------|
| REQ-V6-01 | Multi-lane vertical sub-tracks and per-instance RPO/TPO stage breakdowns on `/orders` timeline and `EntityInspector` | `ROADMAP.md` (`v6.0`) | Complete (`v6.0 Phase 1`, `12/12` must-haves verified) |

## v7.0 Requirements (`warehouse_sim` Branching Checkpoints, Unified Selector, Statistics & Staggered Concurrency)
| ID | Requirement | Source | Status |
|----|-------------|--------|--------|
| REQ-V7-01 | Branching checkpoints & non-destructive history cloning (`parent_state_id`, `parent_checkpoint_id`, `clone_replay_history`, `branch_from_checkpoint`, `MovementLog`/`TelemetrySample` cloning up to `t`, SQLite auto-migrations) | `ROADMAP.md` (`v7.0`) | Complete (`Phase 1`, `10/10` must-haves verified) |
| REQ-V7-02 | Extended time-series statistics persistence & reconstruction (per-item & total High Bay pallets, per-item & total SCP Reserve cases, active repacking stations, active TPOs, active picking stations) | `ROADMAP.md` (`v7.0`) | Complete (`Phase 1` & `Phase 2`) |
| REQ-V7-03 | Unified Profile, Savestate & Checkpoint API (`GET /api/profiles`, `POST /api/profiles/load`, live & historical checkpoints, branching routes, `/statistics`, `/timeline`, WS `state_changed` & `extended_statistics`) | `ROADMAP.md` (`v7.0`) | Complete (`Phase 2`, `13/13` must-haves verified) |
| REQ-V7-04 | Frontend unified `ProfileStateSelector`, Save/Branch controls (`ControlHeader`, `ReplayTimeline`, `useSimStore`), and `/statistics` visualization (`StatisticsPage`, `StatisticsLineChart`, `SkuFilterBar`, Overview KPI HUD) | `ROADMAP.md` (`v7.0`) | Complete (`Phase 3` `15/15` & `Phase 4` `12/12` must-haves verified) |
| REQ-V7-05 | Staggered batch picking order scheduling & concurrency control (`max_concurrent_orders`, `stagger_gap_s`, duration-packed virtual lane scheduling in `pio_generator.py`, API schemas/routes, and `OrderGeneratorModal` live preview) | `ROADMAP.md` (`v7.0`) | Complete (`Phase 5`, `16/16` must-haves verified) |
| REQ-V7-06 | Comprehensive backend `pytest` (`406` tests across `27` files) and frontend verification (`tsc --noEmit`, `25` Vitest files / `342` tests, `vite build`), plus configurable `corridor_b_paths` & default profile lane tuning (`10`/`4`) | `ROADMAP.md` (`v7.0`) | Complete (`Phase 4`, `Phase 5` & post-Phase-5 verification) |

## v8.0 Requirements (`warehouse_sim` External/Procedural 10,000-SKU Catalogs & Section 5.1 YAML Export)
| ID | Requirement | Source | Status |
|----|-------------|--------|--------|
| REQ-V8-01 | External SKU catalog files (`warehouse_sim/config/catalogs/*.yaml`), deterministic `PCG64` procedural item-archetype generation for 10,000+ SKUs, `storage.zero_initial_picking_reserve`, compact self-contained SQLite `config_yaml`, and migrated/10k reference profiles | `ROADMAP.md` (`v8.0`) | Complete (`Phase 1 01-PLAN.md`..`03-PLAN.md`, `10/10` must-haves verified) |
| REQ-V8-02 | 10,000-SKU bulk SQLite seeding, bounded WebSocket/telemetry payload sizing (<64 KB frame budget), and searchable/paginated frontend handling | `ROADMAP.md` (`v8.0`) | Complete (`Phase 2 01-PLAN.md`..`06-PLAN.md`, `23/23` must-haves verified) |
| REQ-V8-03 | Section 5.1 discrete time-bucket repacking optimization YAML export (`SimulationManager`, FastAPI `.yaml` download endpoint, CLI) covering High Bay pallets, repacking stations, bucketed planned PIOs, SCP reserve state/size, and combined travel + repacking time | `ROADMAP.md` (`v8.0`) | Complete (`Phase 3 01-PLAN.md`..`03-PLAN.md`, `9/9` must-haves verified) |
| REQ-V8-04 | Frontend Section 5.1 YAML export controls (live & replay) plus end-to-end 10k-SKU & `simplified_warehouse_sim` round-trip verification | `ROADMAP.md` (`v8.0`) | Complete (`Phase 4 01-PLAN.md`..`03-PLAN.md`, `9/9` must-haves verified) |
