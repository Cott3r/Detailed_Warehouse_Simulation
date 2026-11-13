---
phase: 2
plan: "02"
wave: 2
status: complete
commits:
  - 1b76969
  - 80a7bc7
  - 9a344b9
files_modified:
  - warehouse_sim/src/generators/pio_generator.py
  - warehouse_sim/tests/test_pio_generator.py
---

# Plan 2.02 Summary: PickingOrderGenerator Coordinator, Cubature Capping/Splitting & Persistence

## Overview
Completed the implementation and verification of the Picking Order (`PIO`) Generator subsystem in `warehouse_sim/src/generators/pio_generator.py`:
1. **`ABCVelocityWeightedStrategy`**: Extends multi-SKU generation with configurable ABC class velocity weighting (default 70% A, 20% B, 10% C) and seasonal multipliers, normalizing across available catalog classes.
2. **Cubature Capping & Splitting**: Enforces target outbound `LoadingUnitCubature` constraints (`max_load_volume_m3` and `max_weight_kg`). Supports `cubature_overflow_mode="cap"` (clamping cases to fit single pallet) and `"split"` (partitioning excess cases into companion outbound pallet PIOs, pack-pattern sorted).
3. **Schedule Timestamps**: Formulated exact calculations for `planned_start_time`, `estimated_duration`, `planned_finish_time`, and `latest_finish_time` rounded to 6 decimal places.
4. **`PickingOrderGenerator` Coordinator**: Integrated with `UnitOfWork` and `StateRepository` for database persistence, assigning deterministic entity UUIDs via `generate_deterministic_id(state, prefix)`, serializing PCG64 PRNG state to `SimulationState.rng_state_json`, and logging `SimulationEventRecord`s.
5. **Comprehensive Integration Tests**: Expanded `warehouse_sim/tests/test_pio_generator.py` with 6 integration tests covering ABC weighting distribution, cubature capping/splitting, schedule timestamp formulas, SQLite persistence, and checkpoint state restore cross-run determinism.

## Tasks Completed

| Task | Description | Commit | Files |
|------|-------------|--------|-------|
| 1 | Implement ABCVelocityWeightedStrategy and Cubature Capping/Splitting | `1b76969` | `warehouse_sim/src/generators/pio_generator.py` |
| 2 | Implement PickingOrderGenerator Coordinator with Database Persistence | `80a7bc7` | `warehouse_sim/src/generators/pio_generator.py` |
| 3 | Integration tests for ABC velocity, cubature splitting, DB persistence, and determinism | `9a344b9` | `warehouse_sim/tests/test_pio_generator.py` |

## Verification Evidence

- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_pio_generator.py -v`: 12/12 tests passing.
- `warehouse_sim/.venv/bin/pytest`: 38/38 tests passing across all modules.

### Key Behaviors Verified
- **ABC Velocity Bias**: Over 1,000 draws, A items sampled ~70.0% of the time, B items ~20.0%, and C items ~10.0%, with A sampled > 5x more often than C.
- **Cubature Capping**: Capped 10 requested cases down to 5 whole cases to fit 0.05 m3 / 50 kg limits without generating companion orders.
- **Cubature Splitting**: Split 12 cases into 3 companion `PickingOrder`s (5, 5, 2 cases) respecting the 0.05 m3 outbound limit, each pack-pattern sorted with `OrderStatus.PLANNED`.
- **Database Persistence**: Successfully generated and persisted orders and lines with deterministic `PIO-000001` format, sequential `sequence_index`, event logs, and updated `rng_state_json`.
- **Cross-Run Determinism**: Running `generate_and_persist()`, creating a checkpoint, restoring the checkpoint, and re-running produced 100% bit-for-bit identical entity IDs, numbers, case counts, and line attributes.

## Deviations & Deferred
- **Deviations:** None.
- **Deferred Work:** None for Phase 2. Ready for Phase 2 verification (`/verify 2`) and Phase 3 (Simulation Clock, Scheduler & Engine).

