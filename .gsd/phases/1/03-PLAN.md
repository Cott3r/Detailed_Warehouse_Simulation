---
phase: 1
plan: 03
wave: 3
depends_on: ["02"]
files_modified:
  - warehouse_sim/tests/test_corridor_lanes.py
  - warehouse_sim/tests/test_engine_rewind_determinism.py
  - warehouse_sim/tests/test_engine_recorder_integration.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "Corridor B strictly limits in-transit LUs to n lanes, with exactly 1 LU per lane at any sim_time."
    - "Corridor C strictly limits in-transit LUs to m lanes (defaulting to picking_robot.count or configured value), with exactly 1 LU per lane at any sim_time."
    - "When lanes are full, excess LUs queue in FIFO order (release_time, tpo_number) and are released sequentially upon arrival events."
    - "Cross-speed simulation runs (1.0x vs 10,000.0x) produce identical bit-for-bit state digests with parallel corridor queuing."
    - "Rewinding to checkpoints during active corridor queuing restores identical in-transit and queued states, and resuming simulation produces identical digests."
  artifacts:
    - "warehouse_sim/tests/test_corridor_lanes.py"
    - "warehouse_sim/tests/test_engine_rewind_determinism.py"
---

# Plan 1.03: Comprehensive Verification Suite for Corridor Parallelism, Queuing & Determinism

## Objective
Build a comprehensive verification suite in `warehouse_sim/tests/test_corridor_lanes.py` and extend `test_engine_rewind_determinism.py` to validate Corridor B and C parallel lane capacities, 1 LU/lane invariants, FIFO queuing, sequential lane release, cross-speed bit-for-bit determinism, and rewind consistency.

## Context
Load these files for context:
- [.gsd/SPEC.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/SPEC.md)
- [.gsd/ROADMAP.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/ROADMAP.md)
- [.gsd/phases/1/RESEARCH.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/phases/1/RESEARCH.md)
- [.gsd/phases/1/01-PLAN.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/phases/1/01-PLAN.md)
- [.gsd/phases/1/02-PLAN.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/phases/1/02-PLAN.md)
- [warehouse_sim/tests/test_engine_rewind_determinism.py](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/tests/test_engine_rewind_determinism.py)

## Tasks

<task type="auto">
  <name>Create dedicated corridor parallel lanes and queuing test suite</name>
  <files>
    warehouse_sim/tests/test_corridor_lanes.py
  </files>
  <action>
    Create `warehouse_sim/tests/test_corridor_lanes.py` containing comprehensive, fast-running unit & integration tests:
    1. `test_corridor_b_capacity_and_queuing`:
       - Use `default_warehouse` configuration (2 repacking robots + 1 worker = 3 lanes in Corridor B).
       - Create an RPO producing a layer of 6 cases (6 trays).
       - Run simulation up to the exact sim_time of layer depalletization.
       - Assert that exactly 3 trays are in transit with distinct `lane_index in {0, 1, 2}` and `status == OrderStatus.IN_PROGRESS`.
       - Assert that the remaining 3 trays have `status == OrderStatus.WAITING_FOR_TRANSPORT` with `lane_index is None`.
       - Advance simulation to the arrival of the first 3 trays at `PICKING_RESERVE`.
       - Assert that lanes 0, 1, 2 are released and the remaining 3 trays transition to `IN_PROGRESS` with assigned lane indices in deterministic FIFO order.
       - Advance simulation to completion and verify all 6 trays are placed in `PICKING_RESERVE`.
    2. `test_corridor_c_capacity_and_queuing`:
       - Use configuration with `corridor_c_paths: 2`.
       - Stage 4 trays allocated to picking orders.
       - Trigger dispatch and assert that exactly 2 trays are `IN_PROGRESS` on lanes 0 and 1, while 2 trays are `WAITING_FOR_TRANSPORT`.
       - Verify that as trays arrive at the picking station, queued trays are released sequentially into the freed lanes.
    3. `test_corridor_lanes_1_lu_per_lane_invariant`:
       - In a running simulation scenario with high throughput, assert at each arrival/dispatch event that no two active TPOs in Corridor B share the same `lane_index`, and no two active TPOs in Corridor C share the same `lane_index`.
    4. `test_corridor_c_paths_custom_override`:
       - Verify that configuring `corridor_c_paths: 4` (different from `picking_robot.count == 2`) correctly provisions 4 parallel lanes and allows 4 simultaneous in-transit trays before queuing begins.
    5. `test_corridor_snapshot_reconstruction_with_lanes_and_queues`:
       - During active queuing in Corridor B, invoke `MovementRecorder.reconstruct_snapshot_at(..., T)` and verify that each `InTransitLU` in `corridors["CORRIDOR_B"].in_transit_lus` carries its assigned `lane_index`, and `get_corridor_queued_count` accurately returns the queued tray count.

    AVOID: Running long-duration simulations. Keep test intervals short (< 150 simulated seconds) to ensure tests execute within seconds.
    USE: Explicit event scheduling and step-by-step `run_slice` assertions.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_corridor_lanes.py
  </verify>
  <done>
    All tests in `test_corridor_lanes.py` pass without warnings or failures, confirming parallel lane constraints, deterministic FIFO queuing, and snapshot reconstruction.
  </done>
</task>

<task type="auto">
  <name>Verify cross-speed determinism and checkpoint rewind consistency with corridor queuing</name>
  <files>
    warehouse_sim/tests/test_engine_rewind_determinism.py
    warehouse_sim/tests/test_engine_recorder_integration.py
  </files>
  <action>
    1. In `warehouse_sim/tests/test_engine_rewind_determinism.py`:
       - Add `test_corridor_parallel_lanes_cross_speed_determinism`:
         - Run identical warehouse scenarios involving Corridor B depalletization and queuing under `speed_multiplier=1.0` and `speed_multiplier=10000.0`.
         - Compute `StateRepository.compute_state_digest` at the end of both runs.
         - Assert that the digests are identical character-for-character.
       - Add `test_corridor_queuing_checkpoint_and_rewind`:
         - Run simulation into a timestamp where Corridor B has active in-transit trays and queued trays.
         - Create a checkpoint.
         - Run simulation forward for another 60 simulated seconds until all trays reach `PICKING_RESERVE`.
         - Rewind back to the checkpoint timestamp.
         - Assert that active and queued `TransportOrder` rows and `lane_index` assignments are restored exactly.
         - Run forward again to the same terminal timestamp and verify the resulting `state_digest` matches the initial forward run bit-for-bit.
    2. In `warehouse_sim/tests/test_engine_recorder_integration.py`:
       - Add verification that `MovementLog` rows recorded before and after rewind reflect identical intervals and lane indices without ghost records or gaps.

    AVOID: Running the full 15+ minute pytest suite. Only invoke the targeted test files.
    USE: Deterministic seeds and `compute_state_digest` assertions.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_engine_rewind_determinism.py warehouse_sim/tests/test_engine_recorder_integration.py
  </verify>
  <done>
    `test_engine_rewind_determinism.py` and `test_engine_recorder_integration.py` pass cleanly; cross-speed determinism and checkpoint rewind consistency are verified for parallel corridor queuing.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `test_corridor_lanes.py` passes all 5 test cases covering Corridor B, Corridor C, 1 LU/lane invariant, custom override, and snapshot reconstruction.
- [ ] `test_corridor_parallel_lanes_cross_speed_determinism` confirms bit-for-bit `compute_state_digest` equality between 1.0x and 10,000.0x speeds.
- [ ] `test_corridor_queuing_checkpoint_and_rewind` confirms checkpoint cloning, restoration, and arbitrary rewind consistency during active queuing.
- [ ] Targeted tests pass cleanly under targeted `pytest` execution.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in determinism or rewind behavior
