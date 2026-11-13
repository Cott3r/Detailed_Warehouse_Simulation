# Plan 1.1 Summary: Historical Replay Persistence Models & Database Schema

## Objective
Implement the interval-based historical replay enumerations (`LUStateType`, `StationVisualStatus`, `CorridorId`) and SQLModel persistence entities (`MovementLog`, `TelemetrySample`) with composite time-interval indexes in `warehouse_sim/src/models.py`, register them in `warehouse_sim/src/database.py`, and verify with dedicated tests while strictly preserving `compute_state_digest()` determinism invariants.

## Executed Tasks
| Task | Description | Status | Commit |
|------|-------------|--------|--------|
| 1 | Add replay enums and SQLModel entities to `models.py` | Completed | `246bd74` |
| 2 | Register replay models in `database.py` and verify isolation | Completed | `44d0f0e` |
| 3 | Add unit tests for replay persistence models and determinism invariance | Completed | `da7bf2d` |

## Verification
- Verified `MovementLog` and `TelemetrySample` tables and composite indexes (`ix_movement_state_time`, `ix_movement_lu`, `uq_telemetry_state_sim_time`, `ix_telemetry_state_time`) in SQLite.
- Verified unconstrained foreign keys on `MovementLog.lu_id` and `MovementLog.item_id`, ensuring LoadingUnit deletion leaves MovementLog intact without FK constraint violations.
- Verified `ON DELETE CASCADE` deletion when the parent `SimulationState` is deleted.
- Verified bit-for-bit SHA-256 invariance of `compute_state_digest()` when inserting `MovementLog` and `TelemetrySample` records.
- All 10 unit tests across `test_models.py` and `test_replay_models.py` passed with 100% green assertions.

## Deviations
None.

## Next Steps
Proceed to Plan 1.2: MovementRecorder Engine Integration & Lifecycle Hooks (`.gsd/phases/1/02-PLAN.md`).
