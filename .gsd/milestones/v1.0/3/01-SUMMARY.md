# Plan 3.01 Summary: Simulation Clock, Event Ordering & State Bootstrapper

## Objective
Implemented the continuous-time discrete-event scheduling foundations in `warehouse_sim/src/simulation/clock.py` and the complete state bootstrapper engine in `warehouse_sim/src/simulation/bootstrap.py`.

## Tasks Completed

| Task | Name | Commit | Files |
|------|------|--------|-------|
| 1 | Add InvalidRewindTargetError to models.py and implement EventType, SimEvent, and SimulationClock in clock.py | `c8fb9d2` | `warehouse_sim/src/models.py`, `warehouse_sim/src/simulation/clock.py`, `warehouse_sim/tests/test_simulation_clock.py` |
| 2 | Implement StateBootstrapper and initialize_state_from_config in bootstrap.py with unit tests | `9f4e11e` | `warehouse_sim/src/simulation/bootstrap.py`, `warehouse_sim/tests/test_simulation_bootstrap.py` |

## Key Implementations

1. **Domain Exceptions (`warehouse_sim/src/models.py`)**:
   - `InvalidRewindTargetError(DomainError)`: Base domain error raised for invalid rewind target timestamps.

2. **Simulation Clock & Discrete Event System (`warehouse_sim/src/simulation/clock.py`)**:
   - `EventType(str, Enum)`: 8 core events (`PIO_WAVE_ARRIVAL`, `TPO_ARRIVAL`, `RPO_LAYER_COMPLETE`, `RPO_COMPLETE`, `PIO_CASE_PICKED`, `PIO_COMPLETE`, `SCHEDULER_TICK`, `AUTO_SAVE_CHECKPOINT`).
   - `SimEvent`: Ordered dataclass comparing `(sim_time, priority, sequence_id)` with `round(sim_time, 6)` quantization in `__post_init__`. Non-comparison fields (`event_type`, `entity_id`, `payload`) are excluded from total ordering.
   - `SimulationClock`: Thread-safe virtual clock validating speed scaling in `[0.1, 10000.0]`, supporting `start()`, `pause()`, `resume()`, `stop()`, `advance_to()`, and `step_delta()`.

3. **Deterministic Warehouse Bootstrapper (`warehouse_sim/src/simulation/bootstrap.py`)**:
   - `StateBootstrapper.initialize_state_from_config()` seeds:
     - Profile caching/creation with SHA-256 config hashing
     - 3 `StorageArea` records (`HIGH_BAY_RESERVE`, `PICKING_RESERVE`, `SHIPPING_BUFFER`)
     - `LoadingAid` records (Pallets, Trays) and `LoadingUnitCubature` records
     - `RepackingStation` instances across `ROBOT` and `WORKER` types for repacking and picking
     - `Item` and `PackagingVersion` entities with canonical lexical ordering (`item_number ASC`, `version_code ASC`)
     - Phase 3 Decision 2: Pallet robot compatibility assignment (`robot_depalletizable == False -> False`, `True -> True`, `None -> sampled via PCG64` with coercion to `True` on `PackagingVersion.robot_depalletizable`)
     - High Bay inventory (full pallets) and Picking Reserve inventory (homogeneous single-case trays) with calculated volumes
     - Storage area current unit counts and initial hours of supply
     - Initial scheduled events (`PIO_WAVE_ARRIVAL`, `SCHEDULER_TICK`, `AUTO_SAVE_CHECKPOINT`)
     - `GENESIS` checkpoint created at `sim_time = 0.0` with matching state digest

## Deviations Applied

1. **Entity Insertion Ordering for Foreign Key Integrity**: `Item` is saved before its child `PackagingVersion` rows to satisfy SQLite `PRAGMA foreign_keys=ON`, and subsequently updated with `default_pkv_id`.
2. **Optional State ID Parameter in Bootstrapper**: Added `state_id: Optional[UUID] = None` parameter to `initialize_state_from_config` to allow cross-database test runs with matching master state UUIDs to verify exact byte-for-byte `state_digest` reproducibility.

## Verification

- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_simulation_clock.py warehouse_sim/tests/test_simulation_bootstrap.py -v`: 10/10 passed (100%).
- Full regression suite (`warehouse_sim/tests/`): 48/48 passed (100%).

