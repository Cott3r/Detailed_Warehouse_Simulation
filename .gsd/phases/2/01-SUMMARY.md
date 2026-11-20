---
phase: 2
plan: 1
completed_at: 2026-11-20T15:12:15+01:00
duration_minutes: 6
---

# Summary: Plan 2.1 — Extended Simulation Statistics in `MovementRecorder` & Snapshot Payloads

## Results
- 2 tasks completed (`7b3532c`, `76df8ee`)
- All targeted verifications passed (`108 passed in 10.75s` across `test_sim_service_recorder.py`, `test_extended_statistics.py`, `test_backend_schemas.py`, and `test_recorder.py`)
- All plan must-haves verified with zero regressions

## Tasks Completed
| Task | Description | Commit | Status |
|------|-------------|--------|--------|
| 1 | Add `ExtendedSimulationStatistics` schema and populate extended stats in `MovementRecorder.reconstruct_snapshot_at` | `7b3532c` | ✅ |
| 2 | Add behavioral LIVE/REPLAY snapshot extended statistics integration tests | `76df8ee` | ✅ |

## Deviations Applied
None — executed as planned.

## Files Changed
- `warehouse_sim/src/simulation/recorder.py` — Added `ExtendedSimulationStatistics` Pydantic schema (exported in `__all__`), added defaulted `total_cases` and `sku_case_counts` fields to `SCPReserveZoneState`, added defaulted `extended_statistics` field to `WarehouseSnapshotPayload`, and populated all 5 extended statistics in `MovementRecorder.reconstruct_snapshot_at` for `LIVE` mode (via `_collect_extended_telemetry_metrics`), `REPLAY` mode (from `latest_sample` when valid), and legacy/empty-sample `REPLAY` fallback (from `catalog_items`, `sku_breakdown`, `reserve_logs`, `transit_logs`, and station card statuses).
- `warehouse_sim/tests/test_sim_service_recorder.py` — Added `test_snapshot_extended_statistics_live_replay_and_timeline_parity`, `test_replay_snapshot_legacy_empty_sample_fallback`, and `test_extended_statistics_defaults_and_backward_compatibility` verifying LIVE/REPLAY parity with `TimelineResponse.series`, `SCPReserveZoneState` case totals/breakdown parity, legacy fallback handling, backward-compatible defaults, and `< 64 KB` high-speed snapshot serialization.

## Verification
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_extended_statistics.py warehouse_sim/tests/test_backend_schemas.py -q`: `85 passed in 1.41s` ✅
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_recorder.py -q`: `14 passed in 1.25s` ✅
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_sim_service_recorder.py -v`: `9 passed in 8.78s` ✅
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_sim_service_recorder.py warehouse_sim/tests/test_extended_statistics.py warehouse_sim/tests/test_backend_schemas.py warehouse_sim/tests/test_recorder.py -q`: `108 passed in 10.75s` ✅

## Deferred
None.
