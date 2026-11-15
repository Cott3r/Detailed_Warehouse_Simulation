---
phase: 1
plan: 02
wave: 2
depends_on: ["01"]
files_modified:
  - warehouse_sim/src/simulation/engine.py
  - warehouse_sim/src/simulation/recorder.py
  - warehouse_sim/tests/test_simulation_engine.py
  - warehouse_sim/tests/test_recorder.py
  - warehouse_sim/tests/test_engine_recorder_integration.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "Corridor B enforces n = repacking_robot.count + repacking_worker.count parallel paths with 1 LU/lane capacity."
    - "Corridor C enforces m = corridor_c_paths parallel paths with 1 LU/lane capacity."
    - "LUs queue deterministically with OrderStatus.WAITING_FOR_TRANSPORT when all lanes in Corridor B or C are occupied."
    - "Lanes in Corridors B and C are released on TPO_ARRIVAL, immediately dispatching the next queued TPO in deterministic FIFO order (release_time, tpo_number)."
    - "MovementRecorder records lane_index on MovementLog during transit, populates lane_index on InTransitLU in reconstruct_snapshot_at, and handles rewind pruning cleanly."
  artifacts:
    - "warehouse_sim/src/simulation/engine.py"
    - "warehouse_sim/src/simulation/recorder.py"
---

# Plan 1.02: Parallel Lane Allocation, Deterministic Queuing & Release in SCPEngine and MovementRecorder

## Objective
Implement capacity-constrained parallel lane movement paths (1 LU per lane at a time) for Corridor B (`n = repacking_robot.count + repacking_worker.count`) and Corridor C (`m = corridor_c_paths`), with deterministic FIFO queuing (`OrderStatus.WAITING_FOR_TRANSPORT`) when all lanes are occupied and sequential lane release on `TPO_ARRIVAL`, integrated with `MovementRecorder` interval tracking and snapshot reconstruction.

## Context
Load these files for context:
- [.gsd/SPEC.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/SPEC.md)
- [.gsd/ROADMAP.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/ROADMAP.md)
- [.gsd/phases/1/RESEARCH.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/phases/1/RESEARCH.md)
- [.gsd/phases/1/01-PLAN.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/phases/1/01-PLAN.md)
- [warehouse_sim/src/simulation/engine.py](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/src/simulation/engine.py)
- [warehouse_sim/src/simulation/recorder.py](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/src/simulation/recorder.py)

## Tasks

<task type="auto">
  <name>Implement parallel lane allocation, queuing, and release logic in SCPEngine</name>
  <files>
    warehouse_sim/src/simulation/engine.py
    warehouse_sim/tests/test_simulation_engine.py
  </files>
  <action>
    1. In `warehouse_sim/src/simulation/engine.py`:
       - Add helper `_get_corridor_capacity(self, corridor_id: CorridorId) -> int`:
         - Returns `self.config.corridor_b_paths` for `CORRIDOR_B`.
         - Returns `self.config.corridor_c_paths` for `CORRIDOR_C`.
         - Returns `1_000_000` (unconstrained) for Corridors A and D.
       - Add helper `_get_occupied_lanes(self, uow: UnitOfWork, corridor_id: CorridorId) -> set[int]`:
         - Queries active `TransportOrder` rows in `self.state_id` where `status == OrderStatus.IN_PROGRESS`.
         - Filters to those where `self.recorder.resolve_corridor_id(t.source_zone, t.target_zone) == corridor_id`.
         - Returns `{t.lane_index for t in tpos if t.lane_index is not None}`.
       - Add helper `_dispatch_or_queue_corridor_tpo(self, uow: UnitOfWork, state: SimulationState, tpo: TransportOrder, lu: Optional[LoadingUnit], corridor_id: CorridorId, sim_time: float) -> bool`:
         - If `corridor_id in (CorridorId.CORRIDOR_B, CorridorId.CORRIDOR_C)`:
           - Computes `capacity = self._get_corridor_capacity(corridor_id)`.
           - Computes `occupied = self._get_occupied_lanes(uow, corridor_id)`.
           - Finds `free_lanes = [i for i in range(capacity) if i not in occupied]`.
           - If `free_lanes`:
             - Assigns `tpo.lane_index = min(free_lanes)`.
             - Sets `tpo.status = OrderStatus.IN_PROGRESS`.
             - Sets `tpo.start_time = sim_time`.
             - Sets `tpo.arrival_time = round(sim_time + tpo.transit_duration_s, 6)`.
             - Saves `tpo` via `uow.orders.save_transport_order(tpo)`.
             - If `lu`: clears current location (`lu.current_area_type = None`, `lu.current_station_id = None`), sets `lu.in_transit_tpo_id = tpo.id`, saves `lu`.
             - Calls `self.recorder.record_lu_transit_start(uow, lu, tpo, corridor_id, sim_time, tpo.arrival_time, lane_index=tpo.lane_index)`.
             - Schedules `SimEvent(sim_time=tpo.arrival_time, priority=20, sequence_id=uow.states.next_event_sequence_id(state), event_type=EventType.TPO_ARRIVAL, entity_id=tpo.id)`.
             - Returns `True`.
           - Else (all lanes occupied):
             - Sets `tpo.status = OrderStatus.WAITING_FOR_TRANSPORT`.
             - Sets `tpo.lane_index = None`, `tpo.start_time = None`, `tpo.arrival_time = None`.
             - Saves `tpo` via `uow.orders.save_transport_order(tpo)`.
             - If `lu`: sets `lu.in_transit_tpo_id = tpo.id`, saves `lu`. (For Corridor B, `lu.current_station_id = station.id`; for Corridor C, `lu.current_area_type = StorageAreaType.PICKING_RESERVE`).
             - Does NOT schedule `TPO_ARRIVAL`.
             - Does NOT record transit start yet.
             - Returns `False`.
         - Else (Corridors A and D): sets `IN_PROGRESS`, `start_time = sim_time`, `arrival_time = round(sim_time + tpo.transit_duration_s, 6)`, calls `record_lu_transit_start`, schedules `TPO_ARRIVAL`.
       - In `_handle_rpo_layer_complete`:
         - For each depalletized case `c in range(m_cases)`, create `tpo` with `release_time = event.sim_time`, `status = OrderStatus.PLANNED`.
         - Call `self._dispatch_or_queue_corridor_tpo(uow, state, tpo, tray, CorridorId.CORRIDOR_B, event.sim_time)`.
         - If queued: record `self.recorder.record_lu_station_enter(uow, tray, station, rpo.rpo_number, event.sim_time)`.
       - In `_handle_scheduler_tick`:
         - For each `tpo_id` in `report.dispatched_tpos`: retrieve `tpo` and `lu`, resolve `cid = self.recorder.resolve_corridor_id(tpo.source_zone, tpo.target_zone)`.
         - Call `self._dispatch_or_queue_corridor_tpo(uow, state, tpo, lu, cid, event.sim_time)`.
       - In `_handle_pio_case_picked`:
         - When dispatching subsequent allocated tray from `PICKING_RESERVE` to picking station: create `tpo` with `release_time = event.sim_time`.
         - Call `self._dispatch_or_queue_corridor_tpo(uow, state, tpo, chosen_tray, CorridorId.CORRIDOR_C, event.sim_time)`.
       - In `_handle_tpo_arrival`:
         - Mark `tpo.status = OrderStatus.COMPLETED`, `tpo.arrival_time = event.sim_time`, save `tpo`.
         - If arrival is in Corridor B or C (`tpo.lane_index is not None`):
           - Lane `tpo.lane_index` is now free!
           - Query queued TPOs for this corridor:
             `queued = [t for t in uow.orders.get_transport_orders(self.state_id) if t.status == OrderStatus.WAITING_FOR_TRANSPORT and self.recorder.resolve_corridor_id(t.source_zone, t.target_zone) == cid]`.
           - Sort queued TPOs deterministically: `queued.sort(key=lambda t: (t.release_time, t.priority, t.tpo_number))`.
           - If `queued`:
             - Pop the first queued TPO `next_tpo = queued[0]`.
             - Assign `next_tpo.lane_index = tpo.lane_index`.
             - Set `next_tpo.status = OrderStatus.IN_PROGRESS`.
             - Set `next_tpo.start_time = event.sim_time`.
             - Set `next_tpo.arrival_time = round(event.sim_time + next_tpo.transit_duration_s, 6)`.
             - Save `next_tpo`.
             - Get `next_lu = uow.session.get(LoadingUnit, next_tpo.lu_id)`.
             - If `next_lu`: clear station or area, set `next_lu.in_transit_tpo_id = next_tpo.id`, save `next_lu`.
             - Call `self.recorder.record_lu_transit_start(uow, next_lu, next_tpo, cid, event.sim_time, next_tpo.arrival_time, lane_index=next_tpo.lane_index)`.
             - Schedule `SimEvent(sim_time=next_tpo.arrival_time, priority=20, sequence_id=uow.states.next_event_sequence_id(state), event_type=EventType.TPO_ARRIVAL, entity_id=next_tpo.id)`.

    AVOID: Keeping in-memory queues in `SCPEngine` instance attributes that get lost on checkpoint restore or rewind.
    USE: The database `TransportOrder.status == WAITING_FOR_TRANSPORT` as the authoritative single source of truth for queues.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_simulation_engine.py
  </verify>
  <done>
    All tests in `test_simulation_engine.py` pass; material flows in 1-layer repacking and full pallet repacking complete successfully under parallel lane constraints.
  </done>
</task>

<task type="auto">
  <name>Update MovementRecorder for lane_index logging, snapshot reconstruction, and queue depth</name>
  <files>
    warehouse_sim/src/simulation/recorder.py
    warehouse_sim/tests/test_recorder.py
    warehouse_sim/tests/test_engine_recorder_integration.py
  </files>
  <action>
    1. In `warehouse_sim/src/simulation/recorder.py`:
       - In `InTransitLU` Pydantic model: add `lane_index: Optional[int] = Field(default=None, description="Corridor lane index (0-indexed)")`.
       - In `record_lu_transit_start`: accept parameter `lane_index: Optional[int] = None`. Set `log.lane_index = lane_index`.
       - In `reconstruct_snapshot_at`:
         - When iterating `ml in c_logs` to build `in_transit_list`: populate `lane_index=ml.lane_index`.
       - Add helper method `get_corridor_queued_count(self, uow: any, state_id: UUID, corridor_id: CorridorId, target_sim_time: Optional[float] = None) -> int`:
         - If `target_sim_time is None`: counts `TransportOrder` with `state_id == state_id`, `status == OrderStatus.WAITING_FOR_TRANSPORT`, matching `corridor_id`.
         - If `target_sim_time` is given: counts `TransportOrder` with `state_id == state_id`, matching `corridor_id`, where `release_time <= target_sim_time` and (`start_time is None or start_time > target_sim_time`) and `status != OrderStatus.CANCELLED`.
       - Verify `prune_after_rewind` preserves `lane_index` on reopened intervals and deletes rows where `enter_sim_time > target_sim_time`.
    2. In `warehouse_sim/tests/test_recorder.py` and `warehouse_sim/tests/test_engine_recorder_integration.py`:
       - Add tests verifying `record_lu_transit_start` correctly writes `lane_index` to `MovementLog`.
       - Add tests verifying `reconstruct_snapshot_at` returns `InTransitLU` objects with matching `lane_index`.
       - Verify rewind pruning preserves `lane_index` integrity.

    AVOID: Breaking existing callers of `record_lu_transit_start` by making `lane_index` a required argument; provide `default=None`.
    USE: Nullable `lane_index` on `InTransitLU` and optional argument on `record_lu_transit_start`.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_recorder.py warehouse_sim/tests/test_engine_recorder_integration.py
  </verify>
  <done>
    `test_recorder.py` and `test_engine_recorder_integration.py` pass; `MovementRecorder` logs and reconstructs `lane_index` on in-transit LUs and tracks queue depths accurately.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] Corridor B enforces `n = repacking_robot.count + repacking_worker.count` parallel paths with 1 LU/lane capacity.
- [ ] Corridor C enforces `m = corridor_c_paths` parallel paths with 1 LU/lane capacity.
- [ ] When all lanes in Corridor B or C are occupied, newly released TPOs transition to `OrderStatus.WAITING_FOR_TRANSPORT` without scheduling premature `TPO_ARRIVAL` events.
- [ ] When an in-transit TPO arrives, its lane index is assigned to the next queued TPO in deterministic FIFO order.
- [ ] `MovementRecorder.reconstruct_snapshot_at` populates `lane_index` on each `InTransitLU`.
- [ ] Tests in `test_simulation_engine.py`, `test_recorder.py`, and `test_engine_recorder_integration.py` pass.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in engine or recorder tests
