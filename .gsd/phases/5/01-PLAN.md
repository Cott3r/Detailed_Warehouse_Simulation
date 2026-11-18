---
phase: 5
plan: 01
wave: 1
depends_on: []
files_modified:
  - warehouse_sim/tests/test_engine_rewind_determinism.py
  - warehouse_sim/backend/runtime.py
  - warehouse_sim/tests/test_api_websocket.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "SCPEngine checkpointing and rewind during active Corridor C queuing (and concurrent Corridor B + C queuing) restores bit-for-bit state digests, exact lane_index assignments, FIFO WAITING_FOR_TRANSPORT queues, pruned MovementLogs, and identical forward-resumed digests."
    - "GET /api/simulation/{profile_id}/entities/{entity_id} returns human-readable order_number in STATION order_lineage (alongside rpo_number/pio_number) and lane_index in TPO general_info."
    - "WebSocket /ws/simulation/{profile_id} streams Corridor B/C lane_count, lane_index bounds, queued_count, and high-speed aggregation toggles across both default_warehouse and high_throughput_warehouse."
  artifacts:
    - "warehouse_sim/tests/test_engine_rewind_determinism.py"
    - "warehouse_sim/backend/runtime.py"
    - "warehouse_sim/tests/test_api_websocket.py"
  key_links:
    - "SCPEngine.revert_to_checkpoint -> MovementRecorder.prune_after_rewind -> Corridor C lane & queue restoration"
    - "ProfileRunner._inspect_entity_sync -> STATION order_lineage.order_number & TPO general_info.lane_index"
    - "WebSocket /ws/simulation/{profile_id} -> WarehouseSnapshotPayload corridors CORRIDOR_B & CORRIDOR_C lane telemetry"
---

# Plan 5.01: Corridor C Rewind Determinism, Backend Inspector Parity & WebSocket v3.0 Tests

## Objective
Close the Wave 1 backend engine, inspector serialization, and WebSocket test gaps identified in `.gsd/phases/5/RESEARCH.md` by adding Corridor C and concurrent Corridor B+C rewind determinism tests, enriching `ProfileRunner._inspect_entity_sync` with `STATION` `order_lineage.order_number` and `TPO` `general_info.lane_index`, and expanding WebSocket integration tests for v3.0 corridor lane telemetry across `default_warehouse` and `high_throughput_warehouse`.

## Context
Load these files for context:
- [.gsd/SPEC.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/SPEC.md)
- [.gsd/ROADMAP.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/ROADMAP.md)
- [.gsd/phases/5/RESEARCH.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/phases/5/RESEARCH.md)
- [warehouse_sim/tests/test_engine_rewind_determinism.py](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/tests/test_engine_rewind_determinism.py)
- [warehouse_sim/tests/test_corridor_lanes.py](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/tests/test_corridor_lanes.py)
- [warehouse_sim/backend/runtime.py](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/backend/runtime.py)
- [warehouse_sim/tests/test_api_websocket.py](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/tests/test_api_websocket.py)

## Tasks

<task type="auto">
  <name>Add Corridor C and concurrent Corridors B+C rewind determinism tests</name>
  <files>
    warehouse_sim/tests/test_engine_rewind_determinism.py
  </files>
  <action>
    Expand `warehouse_sim/tests/test_engine_rewind_determinism.py` following the existing `test_corridor_queuing_checkpoint_and_rewind` pattern (`test_engine_rewind_determinism.py:445-584`) and Corridor C setup pattern (`test_corridor_lanes.py:210-380`):
    1. Add `test_corridor_c_queuing_checkpoint_and_rewind`:
       - Load `default_warehouse.yaml`, set `config.transport.corridor_c_paths = 2` and `config.transport.picking_reserve_to_picking_s = 12.0`.
       - Initialize state in an in-memory DB, seed 6 trays in `PICKING_RESERVE`, create an `IN_PROGRESS` `PickingOrder` + `PickingOrderLine`, and instantiate `SCPEngine(..., auto_generate_pios=False)`.
       - Dispatch 6 Corridor C `TransportOrder`s at `t = 10.0` (or staggered before `t = 15.0`) via `engine._dispatch_or_queue_corridor_tpo(..., CorridorId.CORRIDOR_C, ...)` so that at `t = 15.0` exactly 2 TPOs are `IN_PROGRESS` (`lane_index` 0 and 1) and 4 TPOs are `WAITING_FOR_TRANSPORT` (`lane_index is None`).
       - Capture `digest_15`, `(status, lane_index)` per TPO, `MovementRecorder.reconstruct_snapshot_at(..., mode="LIVE")` Corridor C `lane_count == 2`, `queued_count == 4`, `len(queued_lus) == 4`, and create a `MANUAL` checkpoint at `t = 15.0`.
       - Run `engine.run_slice(75.0)` until all 6 Corridor C TPOs are `COMPLETED` and capture `digest_75_initial`.
       - Call `engine.revert_to_checkpoint(ckpt.id)`, assert `engine.clock.sim_time == 15.0`, assert `compute_state_digest` == `digest_15`, assert restored `(status, lane_index)` matches snapshot at `t = 15.0`, assert `MovementLog` entries with `enter_sim_time > 15.0` are pruned and open logs at `t = 15.0` have `exit_sim_time is None`, and assert `reconstruct_snapshot_at` restores `queued_count == 4` and 2 in-transit LUs on distinct lanes `[0, 1]`.
       - Resume `engine.run_slice(75.0)` and assert `compute_state_digest == digest_75_initial`.
    2. Add `test_corridor_b_and_c_concurrent_queuing_rewind`:
       - Configure `default_warehouse.yaml` with `repacking_robot.count = 1`, `repacking_worker.count = 1` (`corridor_b_paths = 2`), `picking_robot.count = 2`, `corridor_c_paths = 2`, and `repacking_to_picking_reserve_s = 15.0`, `picking_reserve_to_picking_s = 15.0`.
       - Seed both an active Corridor B repacking burst (`RPO_LAYER_COMPLETE` yielding 4+ trays) and 4 Corridor C `PICKING_RESERVE -> PickingStation` TPOs so both Corridors B and C simultaneously hold `IN_PROGRESS` + `WAITING_FOR_TRANSPORT` orders at checkpoint time `T1 = 15.0`.
       - Create checkpoint at `T1 = 15.0`, advance to `T2 = 80.0`, verify both corridors drained/completed (`digest_80_initial`), rewind via `engine.rewind_to_time(15.0)`, assert exact `digest_15` parity + Corridor B/C lane & queue counts, then advance again to `T2 = 80.0` and assert bit-for-bit `digest_80_initial` parity.

    AVOID: Sharing mutable global DB instances across tests or leaving `auto_generate_pios=True` when deterministic manual event sequences are asserted, because background wave arrivals would perturb exact expected TPO counts.
    USE: Fresh `sqlite:///:memory:` `DatabaseManager` instances per test and `MovementRecorder` snapshot parity assertions alongside `compute_state_digest`.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_engine_rewind_determinism.py -v
  </verify>
  <done>
    All tests in `test_engine_rewind_determinism.py` pass, including `test_corridor_c_queuing_checkpoint_and_rewind` and `test_corridor_b_and_c_concurrent_queuing_rewind`.
  </done>
</task>

<task type="auto">
  <name>Align STATION order_lineage.order_number and TPO general_info.lane_index in backend runtime</name>
  <files>
    warehouse_sim/backend/runtime.py
  </files>
  <action>
    Update `ProfileRunner._inspect_entity_sync` in `warehouse_sim/backend/runtime.py`:
    1. In the `STATION` `order_lineage` construction (`runtime.py:486-509`):
       - For `RepackingOrder`: add `"order_number": rpo.rpo_number` alongside existing keys (`"order_type": "RPO"`, `"order_id": str(rpo.id)`, `"rpo_number": rpo.rpo_number`, `"status"`, `"cases_to_yield"`, `"layers_completed"`).
       - For `PickingOrder`: add `"order_number": pio.pio_number` alongside existing keys (`"order_type": "PIO"`, `"order_id": str(pio.id)`, `"pio_number": pio.pio_number`, `"status"`, `"cases_required"`, `"cases_picked"`).
    2. In the `TPO` `general_info` construction (`runtime.py:697-710`):
       - Add `"lane_index": tpo_obj.lane_index` (int or None) so `GET /api/simulation/{profile_id}/entities/{tpo_id}` surfaces the corridor lane assignment directly in `general_info` as well as `raw_data`.

    AVOID: Removing existing keys (`rpo_number`, `pio_number`, `order_id`, `order_type`) from `order_lineage` or breaking `TPO` `general_info` keys, because existing tests and callers rely on them.
    USE: Additive dictionary keys (`order_number`, `lane_index`) matching `EntityInspector.tsx` expectations.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_api_routes.py -k "inspect_entity or active_repacking_and_picking" -v
  </verify>
  <done>
    Station entity responses include `order_lineage["order_number"]`, TPO entity responses include `general_info["lane_index"]`, and existing entity API tests pass.
  </done>
</task>

<task type="auto">
  <name>Expand WebSocket tests for v3.0 corridor lane telemetry and high_throughput_warehouse</name>
  <files>
    warehouse_sim/tests/test_api_websocket.py
  </files>
  <action>
    Add v3.0 WebSocket integration tests in `warehouse_sim/tests/test_api_websocket.py`:
    1. Add `test_ws_corridor_lane_telemetry_and_high_speed_toggle`:
       - Load `default_warehouse`, connect to `/ws/simulation/default_warehouse`, validate initial snapshot via `WarehouseSnapshotPayload`.
       - Assert `CORRIDOR_B.lane_count == 3`, `CORRIDOR_C.lane_count == 2`, and `CORRIDOR_A_FORWARD.lane_count is None`, `CORRIDOR_D.lane_count is None`.
       - Generate orders via `POST /api/simulation/default_warehouse/orders/generate`, step via WS `step` commands until in-transit LUs appear in `CORRIDOR_B` or `CORRIDOR_C`, and verify every in-transit LU in `CORRIDOR_B`/`CORRIDOR_C` satisfies `lane_index is not None and 0 <= lane_index < lane_count` with unique `lane_index` per corridor.
       - Send WS `{"action": "set_speed", "speed": 1500.0}` and assert the returned snapshot immediately flips `high_speed_aggregation_active is True` and `queued_lus == []`; then send `{"action": "set_speed", "speed": 500.0}` and assert `high_speed_aggregation_active is False`.
    2. Add `test_ws_high_throughput_warehouse_lane_telemetry`:
       - Load `high_throughput_warehouse`, connect to `/ws/simulation/high_throughput_warehouse`, verify `CORRIDOR_B.lane_count == 11` and `CORRIDOR_C.lane_count == 10`.
       - Generate orders and stream briefly at `10000.0x` (or step via WS), verifying frames validate against `WarehouseSnapshotPayload`, stay `< 100 * 1024` bytes, preserve `lane_count` (`11`/`10`), and pause cleanly in `finally`.

    AVOID: Leaving background simulation threads running if an assertion fails inside a WebSocket block, which hangs `TestClient` teardown.
    USE: `try / finally` blocks sending `{"action": "pause"}` and `POST /control` `pause` matching `test_ws_cadence_at_10000x_speed`.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_api_websocket.py -v
  </verify>
  <done>
    All tests in `test_api_websocket.py` pass, covering v3.0 corridor lane telemetry, `set_speed` high-speed aggregation toggle, and `high_throughput_warehouse`.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `test_corridor_c_queuing_checkpoint_and_rewind` and `test_corridor_b_and_c_concurrent_queuing_rewind` pass in `test_engine_rewind_determinism.py`.
- [ ] `ProfileRunner._inspect_entity_sync` emits `order_number` in `STATION` `order_lineage` and `lane_index` in `TPO` `general_info`.
- [ ] `test_api_websocket.py` verifies `CORRIDOR_B`/`CORRIDOR_C` `lane_count`, `lane_index`, high-speed toggling, and `high_throughput_warehouse` WS payloads.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in `test_engine_rewind_determinism.py`, `test_api_routes.py`, or `test_api_websocket.py`
