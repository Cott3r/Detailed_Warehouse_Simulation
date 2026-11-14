# Plan 5.01 Summary: Disable Auto-Checkpoints by Default in Config and Simulation Engine

## Execution Summary

Executed Plan 5.01 end-to-end to disable automatic periodic checkpoint creation by default in the warehouse configuration and simulation engine loop. This prevents unnecessary CPU, memory, and SQLite database IO from cloning database states every 300 simulation seconds during continuous runs, while keeping GENESIS checkpoints, manual state snapshots, and historical rewind operations fully intact and operational.

### Tasks Completed
1. **Add `enable_auto_checkpoints` to ClockConfig and Guard Checkpoint Handlers**
   - Added `enable_auto_checkpoints: bool = Field(default=False, description="...")` to `ClockConfig` in `warehouse_sim/src/config_schema.py`.
   - In `warehouse_sim/src/simulation/bootstrap.py`, wrapped the initial scheduling of `EventType.AUTO_SAVE_CHECKPOINT` inside `if config.clock.enable_auto_checkpoints:`, leaving `SCHEDULER_TICK` and the `GENESIS` checkpoint untouched.
   - In `warehouse_sim/src/simulation/engine.py`, added an early return `if not self.config.clock.enable_auto_checkpoints: return` to `_handle_auto_save_checkpoint`.
   - Commit: `a5cd968` (`feat(phase-5): add enable_auto_checkpoints to ClockConfig and guard checkpoint handlers`).

2. **Update Bootstrap Tests for Disabled Default Auto-Checkpoints and Verify Engine Compatibility**
   - Updated `test_bootstrap_default_warehouse` in `warehouse_sim/tests/test_simulation_bootstrap.py` to assert `"AUTO_SAVE_CHECKPOINT" not in event_types`.
   - Added `test_bootstrap_auto_checkpoints_when_enabled` in `warehouse_sim/tests/test_simulation_bootstrap.py` to verify that setting `config.clock.enable_auto_checkpoints = True` properly schedules `AUTO_SAVE_CHECKPOINT` at bootstrap.
   - Verified that all bootstrap, simulation engine, and simulation service tests pass cleanly.
   - Commit: `a1cecf4` (`test(phase-5): update bootstrap tests for disabled default auto-checkpoints and verify engine compatibility`).

## Verification Evidence
- **Targeted Test Suite Execution:**
  `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_simulation_bootstrap.py warehouse_sim/tests/test_simulation_engine.py warehouse_sim/tests/test_sim_service.py` -> 47 passed in 60.14s.
- **Empirical Check on Defaults & Genesis:**
  `ClockConfig().enable_auto_checkpoints is False`
  `load_warehouse_config("warehouse_sim/config/default_warehouse.yaml").clock.enable_auto_checkpoints is False`
  `GENESIS` checkpoint created at t=0.0 with type `CheckpointType.GENESIS`.
  `warehouse_sim/src/data/` kept clean.

## Deviations
- **[Rule 3 - Blocking]** Test assertion update in `test_simulation_bootstrap.py` was needed to pass the Task 1 `<verify>` command, and was completed and committed cleanly in Task 2.

## Deferred
None.
