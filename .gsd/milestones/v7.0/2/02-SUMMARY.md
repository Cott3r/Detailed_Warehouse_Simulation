---
phase: 2
plan: 2
completed_at: 2026-11-20T15:20:00+01:00
duration_minutes: 7
---

# Summary: Plan 2.2 — `SimulationManager` Service Facade for Lineage, Historical Checkpoints, Branching & Extended Metrics

## Results
- 3/3 tasks completed and committed atomically
- All verifications passed with zero failures or skipped tests (`66 passed` in final service regression run)
- Must-haves confirmed:
  - `StateSummaryDTO` carries `parent_state_id`, `parent_checkpoint_id`, and `genesis_checkpoint_id`; `CheckpointSummaryDTO` carries `parent_checkpoint_id`; `WarehouseMetricsSnapshot` carries all 5 extended statistics with backward-compatible defaults; `SimulationStatisticsDTO` provides combined live/replay extended statistics and timeline bundle.
  - `SimulationManager.resume_state` (and all state-querying service methods) rejects internal `is_checkpoint_snapshot=True` states with `StateNotFoundError`, and `create_state` / `resume_state` atomically clear `_cached_snapshot` and `_cached_metrics` during transitions.
  - `SimulationManager.save_state`, `create_checkpoint`, `branch_from_checkpoint`, `branch_at_time`, and `get_extended_statistics` operate across live/historical timestamps and active/inactive states while preserving the `pause()`-before-`RLock` deadlock invariant and O(1) lock-free active `get_metrics()`.

## Tasks Completed
| Task | Description | Commit | Status |
|------|-------------|--------|--------|
| 1 | Extend service DTOs, `_build_metrics_snapshot_in_uow`, and `resume_state` snapshot/cache safety | `a3e4373` | ✅ |
| 2 | Add historical checkpointing, non-destructive branching, and statistics query methods to `SimulationManager` | `68abe6b` | ✅ |
| 3 | Create comprehensive service-level integration tests for branching, historical checkpoints, and extended metrics | `d912d49` | ✅ |

## Deviations Applied
- [Rule 2 - Missing Critical] Shared `_require_non_snapshot_state` and `_load_non_snapshot_state_and_config` helpers in `warehouse_sim/src/services/sim_service.py` also enforce `is_checkpoint_snapshot=False` on `get_metrics(state_id)`, `get_zone_detail(state_id=...)`, `get_order_timeline(state_id=...)`, and `save_state(state_id=...)` in addition to `resume_state`, `get_snapshot`, `get_timeline`, and `list_checkpoints`, preventing any internal checkpoint snapshot state from leaking via non-active queries.

## Files Changed
- `warehouse_sim/src/services/sim_service.py` — Added lineage defaults on `StateSummaryDTO` and `CheckpointSummaryDTO` (mapped in `_state_to_summary_dto` and `_checkpoint_to_summary_dto`), extended `WarehouseMetricsSnapshot` and `_build_metrics_snapshot_in_uow` with the 5 extended telemetry statistics, added `SimulationStatisticsDTO`, added atomic cache invalidation (`_cached_snapshot = None`, `_cached_metrics = None`) on state transitions, added `_require_non_snapshot_state` / `_load_non_snapshot_state_and_config`, extended `save_state(checkpoint_name, target_sim_time, state_id)` + `create_checkpoint(...)`, and implemented `branch_from_checkpoint`, `branch_at_time`, and `get_extended_statistics`.
- `warehouse_sim/tests/test_sim_service_branching.py` — Added 7 integration tests across 5 test classes (`TestSnapshotStateGuards`, `TestHistoricalCheckpointing`, `TestNonDestructiveBranchingFromCheckpoint`, `TestBranchAtTimeAndConcurrency`, `TestExtendedMetricsAndStatisticsQuery`) using real `SimulationManager`, `SCPEngine`, and SQLite persistence.

## Verification
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_sim_service.py -k "TestHelperFormattingAndDTOs or test_get_metrics_o1_nonblocking or test_resume_state" -v`: ✅ `7 passed, 32 deselected in 1.77s`
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_sim_service.py -v`: ✅ `39 passed in 24.23s`
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_sim_service_branching.py warehouse_sim/tests/test_sim_service.py warehouse_sim/tests/test_sim_service_recorder.py warehouse_sim/tests/test_sim_service_pio_config.py -v`: ✅ `66 passed in 61.07s (0:01:01)`
