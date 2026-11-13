---
phase: 3
verified: 2026-11-13T17:15:00+01:00
status: passed
score: 27/27 must-haves verified
is_re_verification: false
---

# Phase 3 Verification Report: Simulation Clock, Scheduler & Engine

## Executive Summary

Phase 3 implements the continuous-time discrete-event simulation core of the Simultaneous Can-and-Pick (SCP) warehouse simulator across `warehouse_sim/src/simulation/` (`clock.py`, `bootstrap.py`, `scheduler.py`, `engine.py`). Independent empirical verification confirms that all 27 must-have truths, 10 primary and test artifacts, 8 key architectural links, and requirements REQ-06, REQ-07, and REQ-08 have been fully implemented, rigorously tested, and pass without gaps.

Empirical verification executed:
- All 77 unit, domain, and integration tests pass across the repository (15.54s).
- Dedicated Phase 3 tests pass:
  - `test_simulation_clock.py`: 7/7 tests passed.
  - `test_simulation_bootstrap.py`: 3/3 tests passed.
  - `test_simulation_scheduler.py`: 15/15 tests passed.
  - `test_simulation_engine.py`: 8/8 tests passed.
  - `test_engine_rewind_determinism.py`: 6/6 tests passed.
- Independent verification scripts proved bit-for-bit cross-speed state digest equivalence between stepped 10x (`digest = 3d0e386b498a0b50fd8916e8a4985af608d929ddf29a2dadd25401140cb3391c`) and single-batch 10,000x execution, arbitrary-timestamp replay restoration, genesis reset digest preservation, and strict auto-checkpoint retention pruning retaining `GENESIS` and `MANUAL` snapshots.

---

## Must-Haves Verification

### 1. Observable Truths (27 / 27 Verified)

| # | Truth Statement | Status | Empirical Evidence |
|---|-----------------|--------|--------------------|
| 1 | `InvalidRewindTargetError` domain exception is defined in `models.py` and inherits from `DomainError` | ✓ VERIFIED | Python assertion `issubclass(InvalidRewindTargetError, DomainError)` succeeded; verified in `test_invalid_rewind_target_error_inheritance`. |
| 2 | `SimEvent` orders discrete events strictly by `(sim_time, priority, sequence_id)` with microsecond-quantized `sim_time` | ✓ VERIFIED | Heap ordering verified via python test; `SimEvent.__post_init__` quantizes to 6 decimal places (`round(sim_time, 6)`); non-comparison fields (`event_type`, `entity_id`, `payload`) do not affect comparison. |
| 3 | `SimulationClock` supports dynamic speed scaling from `0.1x` to `10,000x` with pause/resume state tracking | ✓ VERIFIED | Speed boundary checks pass for `[0.1, 10000.0]`; out-of-range values raise `ValueError`; lifecycle transitions (`INITIALIZED`, `RUNNING`, `PAUSED`, `COMPLETED`) verified. |
| 4 | `StateBootstrapper` seeds `StorageAreas`, `LoadingAids`, `Cubatures`, `RepackingStations`, `Items`, and `PackagingVersions` deterministically | ✓ VERIFIED | Tested with `default_warehouse.yaml`: exactly 3 storage areas, 2 loading aids, 2 cubatures, 5 stations, 8 items seeded with deterministic IDs. |
| 5 | Pallet robot compatibility deterministically samples `global_robot_compatibility_rate` via `PCG64` when `PackagingVersion.robot_depalletizable` is None and coerces `PackagingVersion` column to `True` | ✓ VERIFIED | `SKU-3001` (`robot_depalletizable: null` in YAML) coerced to `True` on PKV record; high-bay pallets sampled with `PCG64` rate 0.8; `SKU-3002` (`false`) strictly evaluated to `False`. |
| 6 | `StateBootstrapper` initializes `HIGH_BAY_RESERVE` full pallets and `PICKING_RESERVE` single-case trays with exact unit counts and creates `t=0.0` `GENESIS` checkpoint | ✓ VERIFIED | Seeded 140 high bay pallets and 145 picking reserve trays; `GENESIS` checkpoint verified at `sim_time = 0.0` with matching state digest. |
| 7 | `select_repacking_station` enforces strict station exclusivity (at most 1 active order per station) | ✓ VERIFIED | Candidate stations filtered to `not s.is_busy and s.active_order_id is None and getattr(s, 'current_lu_id', None) is None`. Station marked busy is excluded from selection. |
| 8 | `select_repacking_station` prefers idle ROBOT stations for robot-compatible pallets and falls back to WORKER only if waiting for ROBOT violates `rpo.latest_finish_time` | ✓ VERIFIED | Tested: when robot is busy and deadline is distant (1000s), returns `None` (holds for robot); when deadline is imminent (30s < 65s), falls back to idle WORKER. |
| 9 | `select_repacking_station` strictly restricts non-robot-compatible pallets to WORKER stations | ✓ VERIFIED | Pallet with `is_robot_compatible=False` strictly routes to WORKER station even when ROBOT station is idle. |
| 10 | `schedule_tick` scans PIOs in EDD order `(planned_start_time, latest_finish_time, pio_number)` and allocates existing Picking Reserve trays by `lu_barcode ASC` | ✓ VERIFIED | Verified in `test_schedule_tick_fifo_tray_allocation` and code lines 230-238 of `scheduler.py`. |
| 11 | `schedule_tick` enforces Picking Reserve capacity gate $C_{\text{free}}$ and layer quantization $L_{\text{req}}$, withholding RPO release when $C_{\text{free}} < M$ | ✓ VERIFIED | Verified in `test_schedule_tick_capacity_gate` and `test_schedule_tick_layer_quantization`: RPO withheld when $C_{\text{avail}} < M$. |
| 12 | `schedule_tick` reserves head-of-line deficit $D_{\text{head}}$ in Picking Reserve to prevent subsequent PIOs from deadlocking earliest-due PIO | ✓ VERIFIED | Verified in `test_schedule_tick_head_of_line_deficit_reservation`: non-head PIO release withheld when $C_{\text{free}} - D_{\text{head}} < M$. |
| 13 | `HIGH_BAY_STOCKOUT` transitions affected PIO to `OrderStatus.BLOCKED` without creating unauthorized pallets | ✓ VERIFIED | Verified in `test_schedule_tick_high_bay_stockout_blocks_pio` (ADR-05 conformity). PIO transitioned to `BLOCKED`. |
| 14 | `calculate_hours_of_supply` accurately computes Picking Reserve hours of supply against $\max(R_{\text{pending}}, R_{\text{configured}})$ | ✓ VERIFIED | Verified in `test_hours_of_supply_computes_against_configured_and_pending_rates` and empty-reserve zero guard. |
| 15 | `SCPEngine` maintains an in-memory priority min-heap of `SimEvents` ordered by `(sim_time, priority, sequence_id)` | ✓ VERIFIED | Verified in `test_event_heap_initialization`: `events` heapified, `schedule_event`, `peek_event`, and `pop_event` maintain strict order. |
| 16 | `SCPEngine` synchronizes pending heap events to `SimulationEventRecord` on commits without overwriting `PIO_BATCH_GENERATED` audit records or `_CHECKPOINT_ID_MAP` | ✓ VERIFIED | Verified in `test_event_heap_db_sync_audit_preservation`: `_sync_heap_to_db()` deletes only active `EventType` rows, strictly retaining audit records. |
| 17 | `SCPEngine` advances virtual time in `run_slice` and dispatches recurring `PIO_WAVE_ARRIVAL` and `SCHEDULER_TICK` events | ✓ VERIFIED | Verified in `test_recurring_events_pio_wave_arrival` and `test_recurring_events_scheduler_tick`: events recur at configured intervals (`order_arrival_interval_s` and `scheduler_tick_interval_sim_s`). |
| 18 | Repacking execution depalletizes source pallets layer-by-layer, generating single-case `TRAY` LUs into `PICKING_RESERVE` and updating `reserved_inbound_count` | ✓ VERIFIED | Verified in `test_material_flow_1_layer_repacking`: single-case trays created, `reserved_inbound_count` decremented, `current_units_count` incremented. |
| 19 | Empty source pallets are decommissioned cleanly and partial pallets are dispatched back to `HIGH_BAY_RESERVE` via return TPO | ✓ VERIFIED | Verified in `test_material_flow_1_layer_repacking` (partial pallet return TPO) and `test_material_flow_full_pallet_repacking` (clean pallet decommissioning). |
| 20 | Picking execution transports single-case trays in `sequence_index` order to Picking Station, updates Picking Reserve capacity, and delivers completed outbound pallet to `SHIPPING_BUFFER` | ✓ VERIFIED | Verified in `test_material_flow_picking_execution`: trays consumed, line progress updated, outbound pallet delivered to `SHIPPING_BUFFER`. |
| 21 | `SCPEngine` creates manual and auto checkpoints, pruning oldest `AUTO` checkpoints beyond `max_retained_auto_checkpoints` while preserving `GENESIS` | ✓ VERIFIED | Tested with `max_retained_auto_checkpoints = 2`: 3 auto checkpoints created, oldest auto pruned, `GENESIS` and `MANUAL` checkpoints preserved. |
| 22 | `SCPEngine.rewind_to_time` restores nearest prior checkpoint and deterministically replays events to any valid arbitrary timestamp | ✓ VERIFIED | Tested in `test_arbitrary_timestamp_rewind_and_digest_preservation` and independent verification script: rewinding to t = 100.0 from t = 200.0 reproduced identical state digest. |
| 23 | `SCPEngine.rewind_to_time` shortcuts `target_sim_time == current_sim_time` (no-op) and `target_sim_time == 0.0` (genesis restart) | ✓ VERIFIED | Verified in `test_rewind_bounds_and_shortcuts`: fast path returns immediately for current time, delegates to genesis restart for 0.0. |
| 24 | `SCPEngine.rewind_to_time` raises `InvalidRewindTargetError` when `target_sim_time < 0.0` or `target_sim_time > current_sim_time` | ✓ VERIFIED | Verified in independent test script: target -5.0 and target 500.0 (beyond current time) raise `InvalidRewindTargetError`. |
| 25 | `SCPEngine.restart_from_genesis` resets state to `t=0.0` `GENESIS` snapshot with identical initial `state_digest` | ✓ VERIFIED | Verified in `test_genesis_restart_digest_preservation`: state reset to `sim_time = 0.0` matches initial `GENESIS` state digest exactly. |
| 26 | Cross-speed execution (`10x` stepped vs `10,000x` batched) produces bit-for-bit identical `compute_state_digest` hashes at identical virtual timestamps | ✓ VERIFIED | Independent script executed default warehouse to `t = 360.0`: stepped (5s slices) digest `3d0e386b498a0b50fd8916e8a4985af608d929ddf29a2dadd25401140cb3391c` matches batched single slice digest 100%. |
| 27 | Rewinding to a prior timestamp produces the exact same `state_digest` as observed when that timestamp was originally passed | ✓ VERIFIED | Verified in independent script: `rewound_digest_100 == digest_100`. |

---

### 2. Artifacts Analysis (Three Levels)

| Artifact Path | Level 1: Exists | Level 2: Substantive | Level 3: Wired | Notes |
|---------------|-----------------|----------------------|----------------|-------|
| `warehouse_sim/src/simulation/clock.py` | ✓ YES | ✓ YES (110 lines) | ✓ YES | Exports `EventType`, `SimEvent`, `SimulationClock`; consumed by engine, scheduler, and bootstrap. |
| `warehouse_sim/src/simulation/bootstrap.py` | ✓ YES | ✓ YES (445 lines) | ✓ YES | `StateBootstrapper.initialize_state_from_config()` seeds complete domain hierarchy and `GENESIS` checkpoint. |
| `warehouse_sim/src/simulation/scheduler.py` | ✓ YES | ✓ YES (550 lines) | ✓ YES | `SCPScheduler` with station selection, EDD scheduling, capacity gating, HoS calculation. |
| `warehouse_sim/src/simulation/engine.py` | ✓ YES | ✓ YES (995 lines) | ✓ YES | `SCPEngine` discrete event core, min-heap, material flows, checkpoints, rewind, restart. |
| `warehouse_sim/tests/test_simulation_clock.py` | ✓ YES | ✓ YES (139 lines) | ✓ YES | 7 unit tests for clock, event ordering, and microsecond quantization. |
| `warehouse_sim/tests/test_simulation_bootstrap.py` | ✓ YES | ✓ YES (248 lines) | ✓ YES | 3 comprehensive tests for bootstrapping default and high-throughput warehouses. |
| `warehouse_sim/tests/test_simulation_scheduler.py` | ✓ YES | ✓ YES (807 lines) | ✓ YES | 15 tests for station selection, capacity gates, HoS, stockout blocking, and order release. |
| `warehouse_sim/tests/test_simulation_engine.py` | ✓ YES | ✓ YES (661 lines) | ✓ YES | 8 tests for heap synchronization, recurring events, and material flow lifecycle. |
| `warehouse_sim/tests/test_engine_rewind_determinism.py` | ✓ YES | ✓ YES (312 lines) | ✓ YES | 6 tests for cross-speed determinism, rewind replay, genesis restart, auto-checkpoint pruning. |

---

### 3. Key Links Verification

| Link | Source | Target | Verification Method & Status |
|------|--------|--------|------------------------------|
| Initial Events | `StateBootstrapper` | `SimulationEventRecord` | ✓ WIRED — Seeds initial `SCHEDULER_TICK`, `AUTO_SAVE_CHECKPOINT`, and `PIO_WAVE_ARRIVAL` records in DB. |
| Genesis Checkpoint | `StateBootstrapper` | `StateRepository.create_checkpoint` | ✓ WIRED — Invokes `uow.states.create_checkpoint(..., CheckpointType.GENESIS)` at `sim_time = 0.0`. |
| Replenishment & Transport | `SCPScheduler` | `RepackingOrder` & `TransportOrder` | ✓ WIRED — `schedule_tick` creates `RepackingOrder` and inbound `TransportOrder` matching `transport.high_bay_to_repacking_s`. |
| Reserve Capacity Counter | `SCPScheduler` | `StorageArea.reserved_inbound_count` | ✓ WIRED — Increments `picking_reserve.reserved_inbound_count` by $L_{\text{req}} \times M$ cases on order release. |
| Core Coordination | `SCPEngine` | `SimulationClock`, `SCPScheduler`, `PickingOrderGenerator` | ✓ WIRED — Instantiates and coordinates all three components atomically inside `UnitOfWork`. |
| PRNG Synchronization | `SCPEngine` | `SimulationState.rng_state_json` | ✓ WIRED — Synchronizes generator PRNG state before order generation and restores engine PRNG state afterwards. |
| Heap & PRNG Rebuild on Rewind | `SCPEngine.rewind_to_time` | `_rebuild_in_memory_state` | ✓ WIRED — Restores min-heap from `SimulationEventRecord`, resets clock time, restores generator PRNG state before slice replay. |
| Snapshot Management | `SCPEngine` | `StateRepository.create_checkpoint` / `restore_checkpoint_into_active` | ✓ WIRED — Delegates snapshot creation and rollback to `StateRepository`. |

---

## Requirements Traceability

| ID | Specification Requirement | Phase 3 Implementation Status |
|----|---------------------------|-------------------------------|
| **REQ-06** | Continuous-time `SimulationClock` (`1x`–`10,000x` speed-scaling target, batched execution) | **SATISFIED** — `SimulationClock` supports dynamic scaling within `[0.1, 10000.0]`; `SCPEngine.run_slice` executes events in discrete slices across speed regimes with identical event outcomes. |
| **REQ-07** | `SCPScheduler` with `ROBOT`-preferred repacking station assignment, layer-quantized `RPO` release, finite `PICKING_RESERVE` capacity gating, EDD deadlock prevention, `HIGH_BAY_STOCKOUT` -> `BLOCKED`, and `Hours of Supply` calculation | **SATISFIED** — `SCPScheduler` implements station exclusivity `<= 1`, robot preference with deadline-aware fallback (Phase 3 Decision 3), layer quantization $L_{\text{req}}$, capacity gate $C_{\text{free}} < M$, EDD deficit reservation $D_{\text{head}}$ (Phase 3 Decision 4), stockout transition to `BLOCKED` (ADR-05), and dual-rate Hours of Supply calculation. |
| **REQ-08** | `SCPEngine` discrete event loop (`(sim_time, priority, sequence_id)`), material flow execution, checkpointing, `rewind_to_time()`, and `restart_from_genesis()` | **SATISFIED** — `SCPEngine` maintains min-heap with microsecond quantization, executes end-to-end material flows (depalletizing, partial returns, picking, pallet finalization), creates rolling auto checkpoints with retention pruning, rewinds to arbitrary timestamps via checkpoint rollback and replay, and resets cleanly to `GENESIS`. |

---

## Anti-Pattern Detection Results

- **TODO / FIXME / XXX / HACK / PLACEHOLDER comments**: 0 occurrences found in `warehouse_sim/src/simulation/` and Phase 3 tests.
- **Empty implementations / pass statements**: 0 stub functions found.
- **Console logging / Mocking bypass**: Clean logging and structured data returns only.

---

## Final Verdict

**Verdict: PASS**

Phase 3 has satisfied all requirements, architectural constraints, and must-have criteria with zero defects and zero regressions across the 77-test suite. The codebase is fully verified and ready for Phase 4 (Service Facade & CLI Runner).
