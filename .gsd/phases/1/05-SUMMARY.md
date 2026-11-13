# Plan 1.5: Fix `PickingOrderLine.cases_required` Attribute Access in Snapshot Reconstruction — Summary

## Overview
Resolved the gap detected during Phase 1 verification where `MovementRecorder.reconstruct_snapshot_at` in `warehouse_sim/src/simulation/recorder.py` attempted to access non-existent attribute `line.cases_needed` instead of `line.cases_required` on `PickingOrderLine` when computing `progress_total` for station cards. Verified that CLI execution (`test_demo_multi_state_execution`) and the entire 149-test suite across the codebase pass cleanly with 100% green assertions.

## Completed Tasks

| Task | Description | Commit | Files Modified | Status |
|------|-------------|--------|----------------|--------|
| 1 | Correct attribute access on `PickingOrderLine` in `recorder.py` | `9871dc9` | `warehouse_sim/src/simulation/recorder.py` | ✅ |
| 2 | Run full test suite to confirm complete regression-free operation | N/A (Verification) | None | ✅ |

## Key Implementation Details

1. **`PickingOrderLine.cases_required` Attribute Fix**:
   - In `warehouse_sim/src/simulation/recorder.py` line 1051, replaced:
     ```python
     progress_total = max(1, sum(line.cases_needed for line in lines))
     ```
     with:
     ```python
     progress_total = max(1, sum(line.cases_required for line in lines))
     ```
   - Matches the SQLModel field definition `cases_required: int = Field(..., ge=1)` in `warehouse_sim/src/models.py`.

2. **Snapshot Reconstruction Integrity**:
   - Picking station card reconstruction now reliably calculates `progress_completed` and `progress_total` during both live and historical replay queries without raising `AttributeError`.

## Verification & Empirical Evidence

- **Targeted CLI Multi-State Execution Test**:
  `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_cli.py -k test_demo_multi_state_execution`
  - Output: `1 passed, 12 deselected in 248.64s (0:04:08)`
  - Confirmed: `test_demo_multi_state_execution` passes cleanly without `AttributeError`.

- **Full Pytest Suite Across Entire Codebase**:
  `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/`
  - Total tests collected: 149
  - Passed: 149
  - Failed: 0
  - Duration: 888.60s (0:14:48)
  - Results breakdown:
    - `test_cli.py`: 13/13 passed
    - `test_config_schema.py`: 13/13 passed
    - `test_e2e_determinism.py`: 4/4 passed
    - `test_engine_recorder_integration.py`: 4/4 passed
    - `test_engine_rewind_determinism.py`: 6/6 passed
    - `test_models.py`: 6/6 passed
    - `test_pio_generator.py`: 12/12 passed
    - `test_recorder.py`: 7/7 passed
    - `test_replay_models.py`: 4/4 passed
    - `test_sim_service.py`: 34/34 passed
    - `test_sim_service_recorder.py`: 6/6 passed
    - `test_simulation_bootstrap.py`: 3/3 passed
    - `test_simulation_clock.py`: 7/7 passed
    - `test_simulation_engine.py`: 8/8 passed
    - `test_simulation_scheduler.py`: 15/15 passed
    - `test_state_repository.py`: 7/7 passed

## Deviations Applied

- **Task 2 Execution**: Task 2 was defined as a verification-only task running the full test suite (`warehouse_sim/tests/`). Because Task 1 already incorporated the necessary code change in `warehouse_sim/src/simulation/recorder.py`, Task 2 left no additional untracked file changes to commit (`--allow-empty` is forbidden per GSD rules). Empirical verification completed with all 149 tests passing.
