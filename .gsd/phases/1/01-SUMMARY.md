---
phase: 1
plan: 1
completed_at: 2026-11-20T14:13:00+01:00
---

# Summary: Plan 1.1 — Lineage & Telemetry Schemas, SQLite Auto-Migrations & Statistics Recording

## Results
- 3 tasks completed
- All verifications passed (`39 passed` across `test_extended_statistics.py`, `test_models.py`, `test_replay_models.py`, `test_state_repository.py`, and `test_recorder.py`, plus `87 passed` in `test_backend_schemas.py` and `test_sim_service_recorder.py`)
- Zero regressions and full `compute_state_digest()` invariance confirmed

## Tasks Completed
| Task | Description | Commit | Status |
|------|-------------|--------|--------|
| 1 | Extend `SimulationState`, `SimulationCheckpoint`, and `TelemetrySample` schemas and SQLite auto-migrations | `e0136e2` | ✅ |
| 2 | Compute, persist, and surface extended statistics in `MovementRecorder` and `TimelinePoint` | `38ec869` | ✅ |
| 3 | Create unit tests for extended statistics persistence, SQLite auto-migrations, and timeline serialization | `04511b3` | ✅ |

## Deviations Applied
None — executed as planned.

## Files Changed
- `warehouse_sim/src/models.py` - Added unconstrained indexed `parent_state_id` / `parent_checkpoint_id` on `SimulationState`, `parent_checkpoint_id` on `SimulationCheckpoint`, and the 6 extended telemetry columns plus `_parse_int_map` helper and `high_bay_pallets_total`, `high_bay_pallets_by_item`, `scp_reserve_cases_total`, and `scp_reserve_cases_by_item` properties on `TelemetrySample`.
- `warehouse_sim/src/database.py` - Refactored SQLite `PRAGMA table_info` auto-migrations in `DatabaseManager.create_db_and_tables()` into a declarative table-to-columns/indexes mapping covering `transportorder`, `movementlog`, `simulationstate`, `simulationcheckpoint`, and `telemetrysample`.
- `warehouse_sim/src/simulation/recorder.py` - Extended `TimelinePoint` with backward-compatible extended metric fields, added `MovementRecorder._collect_extended_telemetry_metrics()`, updated `record_telemetry_sample()` insert/update paths to persist all 6 new columns, and mapped all 7 new fields onto `TimelinePoint` in `get_timeline_response()`.
- `warehouse_sim/tests/test_extended_statistics.py` - Added unit tests for idempotent legacy SQLite migration, accurate computation/serialization of all 5 extended statistics (including zero-count SKU retention and idle-station queued-tray exclusion), and `compute_state_digest()` invariance.

## Must-Haves Verification
- [x] `SimulationState` and `SimulationCheckpoint` expose `parent_state_id` / `parent_checkpoint_id` with `None` defaults and zero circular FKs.
- [x] `TelemetrySample` persists all 6 extended statistics fields and exposes `high_bay_pallets_total`, `high_bay_pallets_by_item`, `scp_reserve_cases_total`, and `scp_reserve_cases_by_item`.
- [x] Existing SQLite databases auto-migrate idempotently via `DatabaseManager.create_db_and_tables()`.
- [x] `MovementRecorder.record_telemetry_sample()` and `get_timeline_response()` populate all 5 statistics accurately while remaining backward-compatible with legacy tests.

## Verification
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_models.py warehouse_sim/tests/test_replay_models.py warehouse_sim/tests/test_state_repository.py -q`: ✅ `22 passed in 0.75s`
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_recorder.py -q`: ✅ `14 passed in 1.27s`
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_backend_schemas.py warehouse_sim/tests/test_sim_service_recorder.py -q`: ✅ `87 passed in 4.44s`
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_extended_statistics.py warehouse_sim/tests/test_models.py warehouse_sim/tests/test_replay_models.py warehouse_sim/tests/test_recorder.py -q`: ✅ `29 passed in 1.61s`
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_extended_statistics.py warehouse_sim/tests/test_models.py warehouse_sim/tests/test_replay_models.py warehouse_sim/tests/test_state_repository.py warehouse_sim/tests/test_recorder.py -q`: ✅ `39 passed in 1.74s`

## Deferred
None.
