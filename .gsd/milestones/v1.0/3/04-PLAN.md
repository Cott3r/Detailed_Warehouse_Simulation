---
phase: 3
plan: "04"
wave: 4
depends_on: ["03"]
files_modified:
  - warehouse_sim/src/simulation/engine.py
  - warehouse_sim/tests/test_engine_rewind_determinism.py
autonomous: true
gap_closure: false
must_haves:
  truths:
    - "SCPEngine creates manual and auto checkpoints, pruning oldest AUTO checkpoints beyond max_retained_auto_checkpoints while preserving GENESIS"
    - "SCPEngine.rewind_to_time restores nearest prior checkpoint and deterministically replays events to any valid arbitrary timestamp"
    - "SCPEngine.rewind_to_time shortcuts target_sim_time == current_sim_time (no-op) and target_sim_time == 0.0 (genesis restart)"
    - "SCPEngine.rewind_to_time raises InvalidRewindTargetError when target_sim_time < 0.0 or target_sim_time > current_sim_time"
    - "SCPEngine.restart_from_genesis resets state to t=0.0 GENESIS snapshot with identical initial state_digest"
    - "Cross-speed execution (e.g. 10x stepped vs 10,000x batched) produces bit-for-bit identical compute_state_digest hashes at identical virtual timestamps"
    - "Rewinding to a prior timestamp produces the exact same state_digest as observed when that timestamp was originally passed"
  artifacts:
    - warehouse_sim/src/simulation/engine.py
    - warehouse_sim/tests/test_engine_rewind_determinism.py
  key_links:
    - "SCPEngine.rewind_to_time restores SimulationEventRecord min-heap and PRNG state before replaying event slice"
    - "SCPEngine checkpointing uses StateRepository.create_checkpoint and StateRepository.restore_checkpoint_into_active"
---

# Plan 3.04: Checkpointing, Time-Travel Rewind, Genesis Restart & Cross-Speed Determinism

## Objective
Implement checkpoint management, arbitrary timestamp state rewind (`rewind_to_time`), genesis restart (`restart_from_genesis`), rolling auto-checkpoint pruning (`max_retained_auto_checkpoints`), and end-to-end verification of bit-for-bit determinism in `SCPEngine`. This completes the core simulation triad (`SimulationClock`, `SCPScheduler`, `SCPEngine`) by guaranteeing that cross-speed executions (e.g. stepped `10x` vs batched `10,000x`) produce identical state digests, that rewinding to any prior timestamp restores the exact historical state digest via checkpoint rollback and event replay, and that genesis restart restores the pristine `t = 0.0` state digest.

## Context
Load these files for context:
- .gsd/SPEC.md
- .gsd/REQUIREMENTS.md (REQ-06, REQ-08, REQ-10)
- .gsd/DECISIONS.md (ADR-04, Phase 3 decision 5)
- Documentation/04_Simulation_Clock_and_Engine.md
- warehouse_sim/src/models.py
- warehouse_sim/src/config_schema.py
- warehouse_sim/src/database.py
- warehouse_sim/src/simulation/clock.py
- warehouse_sim/src/simulation/bootstrap.py
- warehouse_sim/src/simulation/scheduler.py
- warehouse_sim/src/simulation/engine.py

## Tasks

<task type="auto">
  <name>Implement checkpointing, auto-save retention pruning, rewind_to_time, and restart_from_genesis in SCPEngine</name>
  <files>
    warehouse_sim/src/simulation/engine.py
    warehouse_sim/tests/test_engine_rewind_determinism.py
  </files>
  <action>
    1. In `warehouse_sim/src/simulation/engine.py`:
       - Implement checkpointing methods:
         - `create_checkpoint(self, checkpoint_name: str, checkpoint_type: CheckpointType = CheckpointType.MANUAL) -> SimulationCheckpoint`:
           a. Open `with self.db.unit_of_work() as uow`:
              - Update state sim_time, RNG state: `state.sim_time = self.clock.sim_time`, `state.rng_state_json = export_rng_state(self.rng)`.
              - Sync in-memory heap to DB via `self._sync_heap_to_db(uow)`.
              - Create checkpoint: `ckpt = uow.states.create_checkpoint(self.state_id, checkpoint_name, checkpoint_type)`.
              - Flush and return `ckpt`.
         - Auto-save checkpoint handling (`_handle_auto_save_checkpoint(self, event: SimEvent, uow: UnitOfWork)`):
           a. Call `ckpt = self.create_checkpoint(checkpoint_name=f"AUTO-{int(event.sim_time)}", checkpoint_type=CheckpointType.AUTO)`.
           b. Enforce auto-checkpoint retention limit (`config.clock.max_retained_auto_checkpoints`):
              - Query all checkpoints for `self.state_id`: `checkpoints = uow.states.list_checkpoints(self.state_id)`.
              - Filter to `c.checkpoint_type == CheckpointType.AUTO`.
              - If `len(auto_checkpoints) > self.config.clock.max_retained_auto_checkpoints`:
                excess = len(auto_checkpoints) - self.config.clock.max_retained_auto_checkpoints
                for old_ckpt in auto_checkpoints[:excess]:
                  # Delete snapshot state and checkpoint record
                  uow.states.delete_checkpoint(old_ckpt)
              - Never prune `GENESIS` or `MANUAL` checkpoints!
           c. Schedule next `AUTO_SAVE_CHECKPOINT`:
              next_time = round(event.sim_time + self.config.clock.checkpoint_interval_sim_s, 6)
              seq = uow.states.next_event_sequence_id(state)
              self.schedule_event(SimEvent(sim_time=next_time, priority=90, sequence_id=seq, event_type=EventType.AUTO_SAVE_CHECKPOINT))
         - Checkpoint restoration (`revert_to_checkpoint(self, checkpoint_id: UUID, prune_future_checkpoints: bool = True) -> SimulationState`):
           a. Open `with self.db.unit_of_work() as uow`:
              - Call `state = uow.states.restore_checkpoint_into_active(self.state_id, checkpoint_id, prune_future_checkpoints=prune_future_checkpoints)`.
           b. Re-initialize in-memory engine state from restored DB state:
              - Set `self.clock.sim_time = state.sim_time`.
              - Restore `self.rng = create_seeded_rng(state.master_seed, state.rng_state_json)`.
              - Rebuild `self.generator = PickingOrderGenerator(self.config.pio_generator, self.rng)`.
              - Rebuild in-memory heap from restored `SimulationEventRecord` rows where `event_type in [e.value for e in EventType]`.
              - Heapify into `self.events`.
           c. Return `state`.
         - Time-travel rewind (`rewind_to_time(self, target_sim_time: float, prune_future_checkpoints: bool = True) -> SimulationState`):
           a. Target validation:
              - If `target_sim_time < 0.0 or target_sim_time > self.clock.sim_time`:
                raise `InvalidRewindTargetError(f"Target sim_time {target_sim_time} is out of bounds [0.0, {self.clock.sim_time}]")`.
           b. Quantize: `target_sim_time = round(target_sim_time, 6)`.
           c. Fast shortcuts (Doc 04:168-169):
              - If `target_sim_time == round(self.clock.sim_time, 6)`:
                with self.db.unit_of_work() as uow:
                  return uow.states.get_by_id(self.state_id)
              - If `target_sim_time == 0.0`:
                return self.restart_from_genesis()
           d. Find nearest checkpoint:
              with self.db.unit_of_work() as uow:
                ckpt = uow.states.find_nearest_checkpoint_before(self.state_id, target_sim_time)
                if ckpt is None:
                  raise `InvalidRewindTargetError(f"No checkpoint found <= {target_sim_time}")`
                ckpt_id = ckpt.id
                ckpt_time = ckpt.sim_time
           e. Revert active state to nearest checkpoint:
              self.revert_to_checkpoint(ckpt_id, prune_future_checkpoints=prune_future_checkpoints)
           f. If `ckpt_time < target_sim_time`:
              # Deterministically replay simulation slice up to exact target_sim_time
              self.run_slice(target_sim_time)
           g. Return current active `SimulationState`.
         - Genesis restart (`restart_from_genesis(self) -> SimulationState`):
           a. Open `with self.db.unit_of_work() as uow`:
              - Call `state = uow.states.reset_to_genesis(self.state_id)`.
           b. Re-initialize in-memory engine state from restored DB state:
              - Set `self.clock.sim_time = 0.0`.
              - Restore `self.rng = create_seeded_rng(state.master_seed, state.rng_state_json)`.
              - Rebuild `self.generator = PickingOrderGenerator(self.config.pio_generator, self.rng)`.
              - Rebuild in-memory heap from `SimulationEventRecord` where `event_type in EventType`.
           c. Return `state`.

    2. In `warehouse_sim/tests/test_engine_rewind_determinism.py`:
       - Unit tests for checkpointing and rewind mechanics:
         - Manual checkpoint creation and restoration.
         - Rolling AUTO checkpoint creation and retention pruning beyond `max_retained_auto_checkpoints` (asserting `GENESIS` is never deleted).
         - Rewind shortcuts: `rewind_to_time(current_sim_time)` returns current state immediately; `rewind_to_time(0.0)` triggers genesis restart.
         - Rewind validation: `rewind_to_time(-1.0)` and `rewind_to_time(future_time)` raise `InvalidRewindTargetError`.

    AVOID: Pruning `CheckpointType.GENESIS` or `CheckpointType.MANUAL` checkpoints when pruning excess auto-checkpoints.
    USE: `find_nearest_checkpoint_before(state_id, target_sim_time)` followed by event replay to reach arbitrary floating-point virtual timestamps.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_engine_rewind_determinism.py -k "test_checkpoint or test_auto_save_retention or test_rewind_bounds" -v
  </verify>
  <done>
    All unit tests for manual/auto checkpointing, retention pruning, rewind target validation, and shortcuts pass.
  </done>
</task>

<task type="auto">
  <name>Implement cross-speed determinism and arbitrary-timestamp replay verification tests</name>
  <files>
    warehouse_sim/tests/test_engine_rewind_determinism.py
  </files>
  <action>
    1. In `warehouse_sim/tests/test_engine_rewind_determinism.py`:
       - Cross-Speed Determinism Test (REQ-06, REQ-08, REQ-10):
         - Set up two separate database instances with identical profile (`default_warehouse.yaml`) and identical `master_seed = 42`.
         - Run Engine A at simulated `10x` (running in short slices e.g. 1.0s or 5.0s virtual increments up to `t = 360.0`).
         - Run Engine B at simulated `10,000x` (running in a single batch slice directly to `t = 360.0`).
         - Compute `digest_a = compute_state_digest(state_a.id)` and `digest_b = compute_state_digest(state_b.id)`.
         - Assert `digest_a == digest_b` bit-for-bit!
         - Assert all entity UUIDs, event sequences, and inventory counts are 100% identical between Engine A and Engine B.
       - Arbitrary Timestamp Rewind & Digest Preservation Test:
         - Bootstrap a fresh simulation state with `checkpoint_interval_sim_s = 100.0`.
         - Run to `t = 500.0`, recording the exact state digest at `t = 250.0`: `target_digest = compute_state_digest(state.id)` (captured by stopping at 250.0 or querying historical snapshot).
         - Continue running to `t = 500.0`. State digest has evolved.
         - Call `engine.rewind_to_time(250.0)`.
         - This restores the checkpoint at `t = 200.0` and replays discrete events to `t = 250.0`.
         - Compute `replayed_digest = compute_state_digest(state.id)`.
         - Assert `replayed_digest == target_digest` bit-for-bit!
       - Genesis Restart Test:
         - Record initial `genesis_digest = compute_state_digest(state.id)` at `t = 0.0`.
         - Advance simulation through several wave arrivals and scheduler ticks up to `t = 600.0`.
         - Call `engine.restart_from_genesis()`.
         - Assert `engine.clock.sim_time == 0.0`.
         - Compute `reset_digest = compute_state_digest(state.id)`.
         - Assert `reset_digest == genesis_digest` bit-for-bit!

    AVOID: Non-deterministic iteration or dictionary order during replay.
    USE: Canonical event ordering `(sim_time, priority, sequence_id)` and microsecond rounding to guarantee exact floating-point replay.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_engine_rewind_determinism.py -v && warehouse_sim/.venv/bin/pytest warehouse_sim/tests/ -v
  </verify>
  <done>
    Cross-speed determinism test passes with 100% identical SHA-256 state digests; arbitrary timestamp rewind accurately reproduces historical state digest; genesis restart reproduces t=0.0 genesis digest; full test suite passes with zero regressions.
  </done>
</task>

## Verification
After all tasks complete, verify:
- [ ] `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_engine_rewind_determinism.py -v` passes with 0 failures
- [ ] Cross-speed test produces identical `compute_state_digest` hashes
- [ ] Rewind to historical timestamp matches original state digest
- [ ] Entire test suite `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/` passes with 0 failures

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in test suite (`pytest warehouse_sim/tests/`)
