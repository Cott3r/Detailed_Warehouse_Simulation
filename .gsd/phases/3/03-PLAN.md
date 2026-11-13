---
phase: 3
plan: "03"
wave: 3
depends_on: ["02"]
files_modified:
  - warehouse_sim/src/simulation/engine.py
  - warehouse_sim/tests/test_simulation_engine.py
autonomous: true
gap_closure: false
must_haves:
  truths:
    - "SCPEngine maintains an in-memory priority min-heap of SimEvents ordered by (sim_time, priority, sequence_id)"
    - "SCPEngine synchronizes pending heap events to SimulationEventRecord on commits without overwriting PIO_BATCH_GENERATED audit records or _CHECKPOINT_ID_MAP"
    - "SCPEngine advances virtual time in run_slice and dispatches recurring PIO_WAVE_ARRIVAL and SCHEDULER_TICK events"
    - "Repacking execution depalletizes source pallets layer-by-layer, generating single-case TRAY LUs into PICKING_RESERVE and updating reserved_inbound_count"
    - "Empty source pallets are decommissioned cleanly and partial pallets are dispatched back to HIGH_BAY_RESERVE via return TPO"
    - "Picking execution transports single-case trays in sequence_index order to Picking Station, updates Picking Reserve capacity, and delivers completed outbound pallet to SHIPPING_BUFFER"
  artifacts:
    - warehouse_sim/src/simulation/engine.py
    - warehouse_sim/tests/test_simulation_engine.py
  key_links:
    - "SCPEngine integrates SimulationClock, SCPScheduler, and PickingOrderGenerator atomically within UnitOfWork"
    - "SCPEngine event handling advances simulation state and keeps state.rng_state_json synchronized with generator PRNG"
---

# Plan 3.03: SCP Engine Discrete-Event Simulation Core & Material Flow Loop

## Objective
Implement the discrete-event execution core in `warehouse_sim/src/simulation/engine.py`. `SCPEngine` coordinates the in-memory min-heap of `SimEvent` priority items, atomic persistence of pending events to `SimulationEventRecord` (strictly preserving audit records such as `"PIO_BATCH_GENERATED"` and snapshot markers `"_CHECKPOINT_ID_MAP"` as required by Phase 3 Decision 5), PRNG state synchronization with `PickingOrderGenerator`, and the full physical logistics lifecycle: automatic `PIO_WAVE_ARRIVAL` wave generation, `SCHEDULER_TICK` periodic evaluation, `TPO_ARRIVAL` inbound/outbound transit completion, layer-quantized depalletizing into single-case trays, partial pallet returns to `HIGH_BAY_RESERVE`, empty pallet deletion, sequential tray picking to outbound pallets, and delivery to `SHIPPING_BUFFER`.

## Context
Load these files for context:
- .gsd/SPEC.md
- .gsd/REQUIREMENTS.md (REQ-06, REQ-08)
- .gsd/DECISIONS.md (Phase 3 decisions 4 & 5)
- Documentation/04_Simulation_Clock_and_Engine.md
- warehouse_sim/src/models.py
- warehouse_sim/src/config_schema.py
- warehouse_sim/src/database.py
- warehouse_sim/src/generators/pio_generator.py
- warehouse_sim/src/simulation/clock.py
- warehouse_sim/src/simulation/bootstrap.py
- warehouse_sim/src/simulation/scheduler.py

## Tasks

<task type="auto">
  <name>Implement SCPEngine core heap, DB synchronization, PRNG syncing, and recurring event triggers</name>
  <files>
    warehouse_sim/src/simulation/engine.py
    warehouse_sim/tests/test_simulation_engine.py
  </files>
  <action>
    1. In `warehouse_sim/src/simulation/engine.py`:
       - Define `EngineBatchSummary` dataclass:
         ```python
         @dataclass
         class EngineBatchSummary:
             target_sim_time: float
             events_processed: int
             orders_completed: int
             cases_picked: int
             pallets_depalletized: int
             wall_duration_s: float
         ```
       - Implement `SCPEngine`:
         - `__init__(self, state_id: UUID, config: WarehouseConfig, db: DatabaseManager, auto_generate_pios: Optional[bool] = None) -> None`:
           a. Store `state_id`, `config`, `db`.
           b. Instantiate `SimulationClock(speed_multiplier=config.clock.initial_speed_multiplier)`.
           c. Instantiate `SCPScheduler()`.
           d. Read `auto_generate_pios`: default to `config.pio_generator.custom_options.get("auto_generate_pios", True)` if `auto_generate_pios is None`.
           e. Load initial state via `uow`:
              - Set `clock.sim_time = state.sim_time`.
              - Create/restore in-memory PRNG: `self.rng = create_seeded_rng(state.master_seed, state.rng_state_json)`.
              - Instantiate `self.generator = PickingOrderGenerator(config.pio_generator, self.rng)`.
              - Load pending events from `SimulationEventRecord`:
                Query `uow.states.get_events(state_id)`.
                Filter strictly to `event.event_type in [e.value for e in EventType]`.
                Reconstitute `SimEvent(sim_time=r.sim_time, priority=r.priority, sequence_id=r.sequence_id, event_type=EventType(r.event_type), entity_id=r.entity_id, payload=json.loads(r.payload_json or "{}"))`.
                Heapify into `self.events: list[SimEvent]`.
         - In-memory heap helpers:
           - `schedule_event(self, event: SimEvent) -> None`: `heapq.heappush(self.events, event)`.
           - `peek_event(self) -> Optional[SimEvent]`: `self.events[0]` if `self.events` else `None`.
           - `pop_event(self) -> SimEvent`: `heapq.heappop(self.events)`.
         - Database pending heap synchronization (`_sync_heap_to_db(self, uow: UnitOfWork)`):
           - Phase 3 Decision 5: query existing `SimulationEventRecord` rows for `self.state_id`.
           - Delete ONLY rows where `event_type in [e.value for e in EventType]`.
           - MUST PRESERVE records where `event_type == "PIO_BATCH_GENERATED"` and `event_type == "_CHECKPOINT_ID_MAP"`.
           - For each `ev` currently in `self.events`, create and save a `SimulationEventRecord(state_id=self.state_id, event_type=ev.event_type.value, sim_time=ev.sim_time, priority=ev.priority, sequence_id=ev.sequence_id, entity_id=ev.entity_id, payload_json=json.dumps(ev.payload))`.
           - Flush session.
         - Recurring event triggers:
           - `_handle_pio_wave_arrival(self, event: SimEvent, uow: UnitOfWork)`:
             - Update `state.sim_time = event.sim_time` before calling generator so order lead times match arrival timestamp.
             - Sync generator RNG from `state.rng_state_json` if needed.
             - Call `self.generator.generate_and_persist(uow, self.state_id, self.config)`.
             - Update `self.rng` from `state.rng_state_json`.
             - If `self.auto_generate_pios`:
               next_sim_time = round(event.sim_time + self.config.pio_generator.order_arrival_interval_s, 6)
               seq = uow.states.next_event_sequence_id(state)
               self.schedule_event(SimEvent(sim_time=next_sim_time, priority=10, sequence_id=seq, event_type=EventType.PIO_WAVE_ARRIVAL))
           - `_handle_scheduler_tick(self, event: SimEvent, uow: UnitOfWork)`:
             - Update `state.sim_time = event.sim_time`.
             - Run `report = self.scheduler.schedule_tick(uow, self.state_id, self.config, event.sim_time)`.
             - For each dispatched TPO id in `report.dispatched_tpos`:
               tpo = uow.orders.get_transport_orders(self.state_id) matching id
               arrival_time = round(event.sim_time + tpo.transit_duration_s, 6)
               seq = uow.states.next_event_sequence_id(state)
               self.schedule_event(SimEvent(sim_time=arrival_time, priority=20, sequence_id=seq, event_type=EventType.TPO_ARRIVAL, entity_id=tpo.id))
             - Schedule next `SCHEDULER_TICK`:
               next_tick = round(event.sim_time + self.config.clock.scheduler_tick_interval_sim_s, 6)
               seq = uow.states.next_event_sequence_id(state)
               self.schedule_event(SimEvent(sim_time=next_tick, priority=50, sequence_id=seq, event_type=EventType.SCHEDULER_TICK))

    2. In `warehouse_sim/tests/test_simulation_engine.py`:
       - Unit tests verifying:
         - Heap initialization from database: correctly loads only `EventType` items into `self.events` priority queue.
         - DB sync audit record preservation: verifies `_sync_heap_to_db` replaces pending event records but preserves `"PIO_BATCH_GENERATED"` audit records.
         - `PIO_WAVE_ARRIVAL` handler: verifies orders are generated and persisted into DB, RNG states remain synchronized, and next wave is scheduled at `+order_arrival_interval_s`.
         - `SCHEDULER_TICK` handler: verifies scheduler tick executes, dispatched TPO arrivals are scheduled, and next tick is scheduled.

    AVOID: Deleting all `SimulationEventRecord` rows when syncing the heap, because that destroys `"PIO_BATCH_GENERATED"` audit logs used by `compute_state_digest()`.
    USE: Explicit filter `record.event_type in [e.value for e in EventType]` to prune only pending discrete simulation events.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_simulation_engine.py -k "test_event_heap or test_recurring_events" -v
  </verify>
  <done>
    All unit tests for engine heap initialization, DB sync audit record preservation, and recurring event triggers pass cleanly.
  </done>
</task>

<task type="auto">
  <name>Implement material flow handlers and run_slice execution loop in SCPEngine</name>
  <files>
    warehouse_sim/src/simulation/engine.py
    warehouse_sim/tests/test_simulation_engine.py
  </files>
  <action>
    1. In `warehouse_sim/src/simulation/engine.py`:
       - Implement material flow handlers:
         a. `_handle_tpo_arrival(self, event: SimEvent, uow: UnitOfWork)`:
            - Find TPO by `event.entity_id`. Mark `tpo.status = OrderStatus.COMPLETED`, `completed_at_sim_time = event.sim_time`.
            - Case 1: TPO arriving at `RepackingStation` (`to_station_id is not None` and station is `StationType.REPACKING`):
              pallet = uow.inventory.get_loading_units(self.state_id) matching `tpo.loading_unit_id`
              pallet.current_station_id = tpo.to_station_id
              pallet.in_transit_tpo_id = None
              uow.inventory.save_loading_unit(pallet)
              station = uow.stations.get_station_by_id(tpo.to_station_id) or matching id
              station.is_busy = True
              station.current_lu_id = pallet.id
              uow.stations.save_station(station)
              # RPO is now IN_PROGRESS
              rpo = active RPO matching station.id and source_pallet.id
              rpo.status = OrderStatus.IN_PROGRESS
              rpo.started_at_sim_time = event.sim_time
              uow.orders.save_repacking_order(rpo)
              # Schedule first layer completion
              layer_duration = station.processing_time_per_unit_s
              finish_sim_time = round(event.sim_time + layer_duration, 6)
              seq = uow.states.next_event_sequence_id(state)
              self.schedule_event(SimEvent(sim_time=finish_sim_time, priority=30, sequence_id=seq, event_type=EventType.RPO_LAYER_COMPLETE, entity_id=rpo.id, payload={"layer": 1}))
            - Case 2: TPO arriving at `PICKING_RESERVE` (`to_area_type == StorageAreaType.PICKING_RESERVE`):
              tray = uow.inventory.get_loading_units(self.state_id) matching `tpo.loading_unit_id`
              tray.current_area_type = StorageAreaType.PICKING_RESERVE
              tray.in_transit_tpo_id = None
              uow.inventory.save_loading_unit(tray)
              picking_reserve = uow.inventory.get_storage_area_by_type(self.state_id, StorageAreaType.PICKING_RESERVE)
              picking_reserve.current_units_count += 1
              picking_reserve.reserved_inbound_count = max(0, picking_reserve.reserved_inbound_count - 1)
              uow.inventory.save_storage_area(picking_reserve)
            - Case 3: TPO arriving at `HIGH_BAY_RESERVE` (partial pallet return):
              pallet = uow.inventory.get_loading_units(self.state_id) matching `tpo.loading_unit_id`
              pallet.current_area_type = StorageAreaType.HIGH_BAY_RESERVE
              pallet.in_transit_tpo_id = None
              uow.inventory.save_loading_unit(pallet)
              high_bay = uow.inventory.get_storage_area_by_type(self.state_id, StorageAreaType.HIGH_BAY_RESERVE)
              high_bay.current_units_count += 1
              uow.inventory.save_storage_area(high_bay)
            - Case 4: TPO arriving at Picking Station (`to_station_id is not None` and station is `StationType.PICKING`):
              tray arrives at picking robot. Schedule `PIO_CASE_PICKED` event after `station.processing_time_per_unit_s`.
            - Case 5: TPO arriving at `SHIPPING_BUFFER`:
              outbound_pallet = uow.inventory.get_loading_units(self.state_id) matching `tpo.loading_unit_id`
              outbound_pallet.current_area_type = StorageAreaType.SHIPPING_BUFFER
              outbound_pallet.in_transit_tpo_id = None
              uow.inventory.save_loading_unit(outbound_pallet)
              shipping_buffer = uow.inventory.get_storage_area_by_type(self.state_id, StorageAreaType.SHIPPING_BUFFER)
              shipping_buffer.current_units_count += 1
              uow.inventory.save_storage_area(shipping_buffer)
         b. `_handle_rpo_layer_complete(self, event: SimEvent, uow: UnitOfWork)`:
            - Find RPO by `event.entity_id`.
            - Item & PKV: $M = pkv.cases\_per\_layer$.
            - Depalletize 1 layer:
              source_pallet = uow.inventory.get_loading_units(self.state_id) matching `rpo.source_loading_unit_id`
              pallet_item = uow.inventory.get_loading_unit_items(source_pallet.id)[0]
              pallet_item.case_quantity -= M
              rpo.total_cases_depalletized += M
              # Generate M single-case TRAY loading units:
              tray_aid = uow.inventory.get_loading_aid_by_code(self.state_id, self.config.loading_aids.tray.code)
              tray_cub = uow.inventory.get_cubature_by_name(self.state_id, self.config.cubatures.tray.name)
              for _ in range(M):
                tray_id, tray_seq = uow.states.generate_deterministic_id(state, "TRY")
                tray = LoadingUnit(id=tray_id, state_id=self.state_id, loading_aid_id=tray_aid.id, cubature_id=tray_cub.id, barcode=f"TRY-{tray_seq:06d}", is_robot_compatible=True)
                uow.inventory.save_loading_unit(tray)
                lui = LoadingUnitItem(loading_unit_id=tray.id, item_id=rpo.item_id, packaging_version_id=rpo.packaging_version_id, case_quantity=1)
                uow.inventory.save_loading_unit_item(lui)
                # Dispatch TPO from Repacking Station to PICKING_RESERVE:
                tpo_id, tpo_seq = uow.states.generate_deterministic_id(state, "TPO")
                tpo = TransportOrder(id=tpo_id, state_id=self.state_id, tpo_number=f"TPO-{tpo_seq:06d}", status=OrderStatus.IN_PROGRESS, priority=20, loading_unit_id=tray.id, from_station_id=rpo.assigned_station_id, to_area_type=StorageAreaType.PICKING_RESERVE, transit_duration_s=self.config.transport.repacking_to_picking_reserve_s, started_at_sim_time=event.sim_time, completed_at_sim_time=round(event.sim_time + self.config.transport.repacking_to_picking_reserve_s, 6))
                uow.orders.save_transport_order(tpo)
                tray.in_transit_tpo_id = tpo.id
                uow.inventory.save_loading_unit(tray)
                arr_seq = uow.states.next_event_sequence_id(state)
                self.schedule_event(SimEvent(sim_time=tpo.completed_at_sim_time, priority=20, sequence_id=arr_seq, event_type=EventType.TPO_ARRIVAL, entity_id=tpo.id))
            - Check if RPO requires more layers:
              layers_done = event.payload.get("layer", 1)
              station = uow.stations.get_station_by_id(rpo.assigned_station_id)
              if layers_done < rpo.required_layers and pallet_item.case_quantity >= M:
                # Schedule next layer
                finish_sim_time = round(event.sim_time + station.processing_time_per_unit_s, 6)
                seq = uow.states.next_event_sequence_id(state)
                self.schedule_event(SimEvent(sim_time=finish_sim_time, priority=30, sequence_id=seq, event_type=EventType.RPO_LAYER_COMPLETE, entity_id=rpo.id, payload={"layer": layers_done + 1}))
              else:
                # RPO COMPLETE
                rpo.status = OrderStatus.COMPLETED
                rpo.completed_at_sim_time = event.sim_time
                uow.orders.save_repacking_order(rpo)
                # Free station
                station.is_busy = False
                station.current_lu_id = None
                station.available_at_sim_time = event.sim_time
                uow.stations.save_station(station)
                # Handle source pallet
                if pallet_item.case_quantity == 0:
                  # Empty pallet decommission: delete LUI and LU
                  uow.session.delete(pallet_item)
                  uow.session.delete(source_pallet)
                else:
                  # Return partial pallet to HIGH_BAY_RESERVE
                  uow.inventory.save_loading_unit_item(pallet_item)
                  tpo_id, tpo_seq = uow.states.generate_deterministic_id(state, "TPO")
                  tpo = TransportOrder(id=tpo_id, state_id=self.state_id, tpo_number=f"TPO-{tpo_seq:06d}", status=OrderStatus.IN_PROGRESS, priority=10, loading_unit_id=source_pallet.id, from_station_id=station.id, to_area_type=StorageAreaType.HIGH_BAY_RESERVE, transit_duration_s=self.config.transport.repacking_to_high_bay_s, started_at_sim_time=event.sim_time, completed_at_sim_time=round(event.sim_time + self.config.transport.repacking_to_high_bay_s, 6))
                  uow.orders.save_transport_order(tpo)
                  source_pallet.current_station_id = None
                  source_pallet.in_transit_tpo_id = tpo.id
                  uow.inventory.save_loading_unit(source_pallet)
                  arr_seq = uow.states.next_event_sequence_id(state)
                  self.schedule_event(SimEvent(sim_time=tpo.completed_at_sim_time, priority=10, sequence_id=arr_seq, event_type=EventType.TPO_ARRIVAL, entity_id=tpo.id))
         c. `_handle_pio_case_picked(self, event: SimEvent, uow: UnitOfWork)`:
            - Decrement tray item / delete consumed single-case tray.
            - Update line and PIO cases picked: `line.cases_picked += 1`, `pio.total_cases_picked += 1`.
            - If `pio.total_cases_picked < pio.total_cases_required`:
              dispatch next allocated tray to station via TPO (`picking_reserve_to_picking_s`).
            - Else:
              schedule `PIO_COMPLETE`.
         d. `_handle_pio_complete(self, event: SimEvent, uow: UnitOfWork)`:
            - Mark PIO `COMPLETED`.
            - Free picking robot station: `station.is_busy = False`, `station.current_lu_id = None`.
            - Dispatch outbound pallet to `SHIPPING_BUFFER` via TPO (`picking_to_shipping_buffer_s`).
         e. `run_slice(self, target_sim_time: float) -> EngineBatchSummary`:
            - Target quantized: `target_sim_time = round(target_sim_time, 6)`.
            - Loop: while `self.events and self.events[0].sim_time <= target_sim_time`:
              ev = self.pop_event()
              self.clock.sim_time = ev.sim_time
              with self.db.unit_of_work() as uow:
                self.handle_event(ev, uow)
                # Commit at end of event or slice
            - Advance clock to `target_sim_time`: `self.clock.sim_time = target_sim_time`.
            - Final batch commit: sync heap to DB via `_sync_heap_to_db(uow)`, sync `state.sim_time = target_sim_time`, `state.rng_state_json = export_rng_state(self.rng)`.
            - Return `EngineBatchSummary`.

    2. In `warehouse_sim/tests/test_simulation_engine.py`:
       - Integration tests for end-to-end material flow:
         - 1-layer repacking: source pallet has 24 cases, repacks 1 layer (6 cases). Verifies 6 trays created in Picking Reserve, partial pallet with 18 cases returned to High Bay.
         - Full pallet repacking: source pallet has 6 cases, repacks 1 layer (6 cases). Verifies empty pallet is deleted with no orphans.
         - Picking execution: single-case trays move to Picking Station, cases picked, outbound pallet dispatched to Shipping Buffer, PIO marked COMPLETED.
         - Picking Reserve capacity bounds: verify capacity never exceeds `picking_reserve_max_trays`.

    AVOID: Setting `case_quantity = 0` on empty pallets or picked trays.
    USE: `uow.session.delete(obj)` to cleanly decommission empty pallets and consumed trays.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_simulation_engine.py -v
  </verify>
  <done>
    All tests in `test_simulation_engine.py` pass; end-to-end material flow from High Bay to Shipping Buffer executes deterministically with zero schema violations.
  </done>
</task>

## Verification
After all tasks complete, verify:
- [ ] `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_simulation_engine.py -v` passes with 0 failures
- [ ] Source pallet partial returns and empty pallet deletions succeed without foreign key errors
- [ ] Inbound reserved counts and Picking Reserve tray counts remain accurate

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in existing test suite (`pytest warehouse_sim/tests/`)
