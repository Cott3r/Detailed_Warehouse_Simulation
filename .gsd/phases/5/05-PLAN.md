---
phase: 5
plan: 5
wave: 4
gap_closure: true
depends_on:
  - "04"
files_modified:
  - warehouse_sim/tests/test_engine_rewind_determinism.py
autonomous: true
must_haves:
  truths:
    - "test_auto_save_retention_pruning in test_engine_rewind_determinism.py explicitly sets small_config.clock.enable_auto_checkpoints = True"
    - "All 6 tests in test_engine_rewind_determinism.py pass cleanly with 0 failures"
  artifacts:
    - warehouse_sim/tests/test_engine_rewind_determinism.py
---

# Plan 5.5: Fix Auto Checkpoint Retention Test After Default Toggle Change

## Objective
Update `test_auto_save_retention_pruning` in `warehouse_sim/tests/test_engine_rewind_determinism.py` to explicitly set `small_config.clock.enable_auto_checkpoints = True`. Following Plan 5.1's change to disable automatic checkpoints by default in `ClockConfig`, this unit test must explicitly enable auto checkpoints so the retention pruning mechanism can be verified end-to-end without regression.

## Context
Load these files for context:
- warehouse_sim/tests/test_engine_rewind_determinism.py
- warehouse_sim/src/config_schema.py
- warehouse_sim/src/simulation/bootstrap.py
- warehouse_sim/src/simulation/engine.py

## Tasks

<task type="auto">
  <name>Explicitly enable auto checkpoints in test_auto_save_retention_pruning</name>
  <files>
    warehouse_sim/tests/test_engine_rewind_determinism.py
  </files>
  <action>
    In `warehouse_sim/tests/test_engine_rewind_determinism.py` inside `test_auto_save_retention_pruning` (lines 83-88):
    Add `small_config.clock.enable_auto_checkpoints = True` alongside `small_config.clock.checkpoint_interval_sim_s = 20.0` and `small_config.clock.max_retained_auto_checkpoints = 3`.
    
    AVOID: Modifying any assertion or retention calculation logic in the test.
    USE: Explicit test configuration override `small_config.clock.enable_auto_checkpoints = True` matching `test_bootstrap_auto_checkpoints_when_enabled` in `test_simulation_bootstrap.py`.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_engine_rewind_determinism.py
  </verify>
  <done>
    All 6 tests in `test_engine_rewind_determinism.py` pass with 100% success.
  </done>
</task>

## Must-Haves
After task completes, verify:
- [ ] `test_auto_save_retention_pruning` in `test_engine_rewind_determinism.py` sets `enable_auto_checkpoints = True`
- [ ] `pytest warehouse_sim/tests/test_engine_rewind_determinism.py` passes 6/6 tests
- [ ] Full regression suite passes cleanly
