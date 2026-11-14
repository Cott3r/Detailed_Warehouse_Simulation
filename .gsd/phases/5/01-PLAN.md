---
phase: 5
plan: 1
wave: 1
gap_closure: false
depends_on: []
files_modified:
  - warehouse_sim/src/config_schema.py
  - warehouse_sim/src/simulation/bootstrap.py
  - warehouse_sim/src/simulation/engine.py
  - warehouse_sim/tests/test_simulation_bootstrap.py
autonomous: true
must_haves:
  truths:
    - "Automatic periodic checkpoint creation is disabled by default in ClockConfig, preventing CPU and disk IO resource waste during long simulation runs"
    - "Bootstrap skips scheduling initial AUTO_SAVE_CHECKPOINT events when enable_auto_checkpoints is False"
    - "SCPEngine early-returns in _handle_auto_save_checkpoint without cloning states or scheduling next auto checkpoints if enable_auto_checkpoints is False"
    - "Manual checkpoint creation, GENESIS checkpoint creation, and rewind_to_time remain fully intact and operational"
  artifacts:
    - warehouse_sim/src/config_schema.py
    - warehouse_sim/src/simulation/bootstrap.py
    - warehouse_sim/src/simulation/engine.py
    - warehouse_sim/tests/test_simulation_bootstrap.py
---

# Plan 5.1: Disable Auto-Checkpoints by Default in Config and Simulation Engine

## Objective
Disable automatic periodic checkpoint creation by default in the warehouse configuration and simulation engine loop so simulation runs do not consume unnecessary CPU, memory, and database IO cloning SQLite states every 300 simulation seconds. The underlying snapshot, checkpoint cloning, and rewind mechanisms are kept fully intact for manual save and rewind operations.

## Context
Load these files for context:
- .gsd/SPEC.md
- .gsd/phases/5/RESEARCH.md
- warehouse_sim/src/config_schema.py
- warehouse_sim/src/simulation/bootstrap.py
- warehouse_sim/src/simulation/engine.py
- warehouse_sim/tests/test_simulation_bootstrap.py

## Tasks

<task type="auto">
  <name>Add enable_auto_checkpoints to ClockConfig and guard bootstrap and engine checkpoint handlers</name>
  <files>
    warehouse_sim/src/config_schema.py
    warehouse_sim/src/simulation/bootstrap.py
    warehouse_sim/src/simulation/engine.py
  </files>
  <action>
    1. In `warehouse_sim/src/config_schema.py`, add `enable_auto_checkpoints: bool = Field(default=False, description="Whether automatic periodic checkpoint snapshots are scheduled and created during simulation")` to `ClockConfig`.
    2. In `warehouse_sim/src/simulation/bootstrap.py` (around lines 398-407), wrap the initial scheduling of `EventType.AUTO_SAVE_CHECKPOINT` inside `if config.clock.enable_auto_checkpoints:`. The one-time `GENESIS` checkpoint (lines 427-430) and `SCHEDULER_TICK` (lines 388-396) MUST remain completely unchanged.
    3. In `warehouse_sim/src/simulation/engine.py` (`_handle_auto_save_checkpoint`, lines 231-253), add an early return at the very top: `if not self.config.clock.enable_auto_checkpoints: return`. This ensures that even if an existing state had an `AUTO_SAVE_CHECKPOINT` event queued, the engine will neither clone the state nor reschedule subsequent auto checkpoints.
    
    AVOID: Deleting `create_checkpoint`, `restore_checkpoint_into_active`, or checkpoint data models because manual state saves and historical rewinds rely on them.
    USE: A configuration toggle defaulting to `False` that cleanly gates scheduling and handling of automatic checkpoints.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_simulation_bootstrap.py
  </verify>
  <done>
    `ClockConfig.enable_auto_checkpoints` defaults to `False`, bootstrap only enqueues `AUTO_SAVE_CHECKPOINT` when true, and engine early-returns when false.
  </done>
</task>

<task type="auto">
  <name>Update bootstrap tests for disabled default auto-checkpoints and verify engine compatibility</name>
  <files>
    warehouse_sim/tests/test_simulation_bootstrap.py
  </files>
  <action>
    1. In `warehouse_sim/tests/test_simulation_bootstrap.py` (around lines 126-133), update the assertion on `event_types`:
       - Assert `"AUTO_SAVE_CHECKPOINT" not in event_types` for the default bootstrap configuration.
       - Assert `"PIO_WAVE_ARRIVAL" in event_types` and `"SCHEDULER_TICK" in event_types`.
    2. Add a new test function `test_bootstrap_auto_checkpoints_when_enabled` in `test_simulation_bootstrap.py` that loads the config, sets `config.clock.enable_auto_checkpoints = True`, runs `initialize_state_from_config`, and verifies `"AUTO_SAVE_CHECKPOINT" in event_types`.
    3. Run pytest across `test_simulation_bootstrap.py`, `test_simulation_engine.py`, and `test_sim_service.py` to ensure all simulation tests pass cleanly.
    
    AVOID: Modifying test assertions for `GENESIS` checkpoint or manual checkpoints.
    USE: Explicit test assertions for both `enable_auto_checkpoints=False` (default) and `enable_auto_checkpoints=True`.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_simulation_bootstrap.py warehouse_sim/tests/test_simulation_engine.py warehouse_sim/tests/test_sim_service.py
  </verify>
  <done>
    All bootstrap and engine tests pass with 0 failures, confirming automatic checkpoints are disabled by default without breaking simulation functionality.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `ClockConfig.enable_auto_checkpoints` is `False` by default
- [ ] Bootstrap does not schedule `AUTO_SAVE_CHECKPOINT` when `enable_auto_checkpoints` is `False`
- [ ] `SCPEngine._handle_auto_save_checkpoint` early-returns when `enable_auto_checkpoints` is `False`
- [ ] `GENESIS` and manual checkpoints remain functional

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in backend simulation tests
