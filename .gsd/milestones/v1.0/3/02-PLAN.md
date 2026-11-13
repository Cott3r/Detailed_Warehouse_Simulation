---
phase: 3
plan: "02"
wave: 2
depends_on: ["01"]
files_modified:
  - warehouse_sim/src/simulation/scheduler.py
  - warehouse_sim/tests/test_simulation_scheduler.py
autonomous: true
gap_closure: false
must_haves:
  truths:
    - "select_repacking_station enforces strict station exclusivity (at most 1 active order per station)"
    - "select_repacking_station prefers idle ROBOT stations for robot-compatible pallets and falls back to WORKER only if waiting for ROBOT violates rpo.latest_finish_time"
    - "select_repacking_station strictly restricts non-robot-compatible pallets to WORKER stations"
    - "schedule_tick scans PIOs in EDD order (planned_start_time, latest_finish_time, pio_number) and allocates existing Picking Reserve trays by lu_barcode ASC"
    - "schedule_tick enforces Picking Reserve capacity gate C_free and layer quantization L_req, withholding RPO release when C_free < M"
    - "schedule_tick reserves head-of-line deficit D_head in Picking Reserve to prevent subsequent PIOs from deadlocking earliest-due PIO"
    - "HIGH_BAY_STOCKOUT transitions affected PIO to OrderStatus.BLOCKED without creating unauthorized pallets"
    - "calculate_hours_of_supply accurately computes Picking Reserve hours of supply against max(pending_demand_rate, configured_demand_rate)"
  artifacts:
    - warehouse_sim/src/simulation/scheduler.py
    - warehouse_sim/tests/test_simulation_scheduler.py
  key_links:
    - "SCPScheduler creates RepackingOrder and inbound TransportOrder matching transport duration configuration"
    - "SCPScheduler maintains StorageArea.reserved_inbound_count for PICKING_RESERVE"
---

# Plan 3.02: SCP Scheduler, Demand Replenishment & Capacity Gating

## Objective
Implement `SCPScheduler` in `warehouse_sim/src/simulation/scheduler.py`. This component handles all demand analysis and replenishment dispatching for the warehouse: robot-preferred repacking station selection with strict `<= 1` active order exclusivity and deadline-aware worker fallback (Phase 3 Decision 3), finite Picking Reserve capacity gating ($C_{\text{free}} = C_{\text{max}} - (U_{\text{current}} + U_{\text{inbound}})$), layer quantization ($L_{\text{req}} = \lceil D_{\text{item}} / M \rceil$), Earliest-Due-Date (EDD) deadlock prevention via head-of-line deficit reservation ($D_{\text{head}}$), `HIGH_BAY_STOCKOUT` transition to `OrderStatus.BLOCKED` (Phase 3 Decision ADR-05), `StorageArea.reserved_inbound_count` synchronization, and continuous Picking Reserve Hours of Supply telemetry.

## Context
Load these files for context:
- .gsd/SPEC.md
- .gsd/REQUIREMENTS.md (REQ-07)
- .gsd/DECISIONS.md (ADR-05, Phase 3 decisions 3 & 4)
- Documentation/04_Simulation_Clock_and_Engine.md
- warehouse_sim/src/models.py
- warehouse_sim/src/config_schema.py
- warehouse_sim/src/database.py
- warehouse_sim/src/simulation/clock.py
- warehouse_sim/src/simulation/bootstrap.py

## Tasks

<task type="auto">
  <name>Implement select_repacking_station, tie-breakers, and calculate_hours_of_supply in scheduler.py</name>
  <files>
    warehouse_sim/src/simulation/scheduler.py
    warehouse_sim/tests/test_simulation_scheduler.py
  </files>
  <action>
    1. In `warehouse_sim/src/simulation/scheduler.py`:
       - Define `SchedulerTickReport` dataclass:
         ```python
         @dataclass
         class SchedulerTickReport:
             sim_time: float
             hours_of_supply: float
             allocated_trays: int = 0
             created_rpos: list[UUID] = field(default_factory=list)
             released_rpos: list[UUID] = field(default_factory=list)
             blocked_pios: list[UUID] = field(default_factory=list)
             assigned_pios: list[UUID] = field(default_factory=list)
             dispatched_tpos: list[UUID] = field(default_factory=list)
         ```
       - Implement `SCPScheduler`:
         - `select_repacking_station(self, lu: LoadingUnit, pkv: PackagingVersion, stations: list[RepackingStation], rpo_latest_finish_time: Optional[float] = None, l_req: int = 1, sim_time: float = 0.0) -> Optional[RepackingStation]`:
           a. Station exclusivity: filter candidates to `s.is_busy == False and s.current_lu_id is None` (and no active inbound order assigned).
           b. Compatibility check: `is_robot_compatible = bool(lu.is_robot_compatible and pkv.robot_depalletizable)`.
           c. If `is_robot_compatible`:
              - Candidate robots = `[s for s in stations if s.station_type == StationType.REPACKING and s.operator_type == OperatorType.ROBOT]`
              - Idle robots = `[s for s in candidate_robots if not s.is_busy and s.current_lu_id is None]`
              - If `idle_robots`:
                return best idle robot sorted by `(available_at_sim_time ASC, station_code ASC)`.
              - If all robots busy:
                Candidate workers = `[s for s in stations if s.station_type == StationType.REPACKING and s.operator_type == OperatorType.WORKER]`
                Idle workers = `[s for s in candidate_workers if not s.is_busy and s.current_lu_id is None]`
                if not idle_workers:
                  return None
                - Check deadline constraint (Phase 3 Decision 3):
                  earliest_robot_free = min(s.available_at_sim_time for s in candidate_robots)
                  robot_time_per_layer = candidate_robots[0].processing_time_per_unit_s if candidate_robots else 25.0
                  earliest_robot_finish = earliest_robot_free + (l_req * robot_time_per_layer)
                  if rpo_latest_finish_time is not None and earliest_robot_finish > rpo_latest_finish_time:
                    # Waiting for ROBOT violates latest_finish_time -> fallback to idle WORKER!
                    return min(idle_workers, key=lambda s: (s.available_at_sim_time, s.station_code))
                  else:
                    # Waiting for ROBOT satisfies latest_finish_time -> hold RPO in PLANNED for ROBOT!
                    return None
           d. If NOT `is_robot_compatible`:
              - Restrict strictly to `operator_type == OperatorType.WORKER` stations.
              - Idle workers = `[s for s in stations if s.station_type == StationType.REPACKING and s.operator_type == OperatorType.WORKER and not s.is_busy and s.current_lu_id is None]`
              - Return min(idle_workers, key=lambda s: (s.available_at_sim_time, s.station_code)) if idle_workers else None.
         - `calculate_hours_of_supply(self, uow: UnitOfWork, state_id: UUID, config: WarehouseConfig, sim_time: float, rolling_window_s: float = 3600.0) -> float`:
           a. Query `PICKING_RESERVE` storage area for `state_id`. Count current units $U_{\text{current}}$ (or `picking_reserve.current_units_count`).
           b. If $U_{\text{current}} == 0$: return `0.0`.
           c. Compute pending demand rate:
              - Query active/planned PIOs (`status in (OrderStatus.PLANNED, OrderStatus.RELEASED, OrderStatus.IN_PROGRESS)`).
              - Horizon $H = \max(1.0, (\max(p.latest_finish_time\text{ for }p) - sim\_time) / 3600.0)$ or $1.0\text{ h}$.
              - $R_{\text{pending}} = \sum (p.\text{total\_cases\_required} - p.\text{total\_cases\_picked}) / H$.
           d. Compute configured demand rate:
              $R_{\text{configured}} = (3600.0 / config.pio\_generator.order\_arrival\_interval\_s) \times config.pio\_generator.avg\_items\_needed\_per\_order \times config.pio\_generator.avg\_cases\_per\_item$.
           e. Return round($U_{\text{current}} / \max(R_{\text{pending}}, R_{\text{configured}})$, 4).

    2. In `warehouse_sim/tests/test_simulation_scheduler.py`:
       - Unit tests verifying:
         - `select_repacking_station`:
           - Prefers idle ROBOT over idle WORKER for robot-compatible pallet 100% of the time.
           - Assigns to WORKER when pallet is not robot-compatible, even when idle ROBOTs are present.
           - Holds order (returns `None`) when all ROBOTs are busy but projected finish `<= rpo_latest_finish_time`.
           - Falls back to idle WORKER when all ROBOTs are busy and waiting would exceed `rpo_latest_finish_time`.
           - Enforces exclusivity: never returns a station that has `is_busy=True` or `current_lu_id is not None`.
           - Respects lexical tie-breaker `(available_at_sim_time, station_code)`.
         - `calculate_hours_of_supply`:
           - Returns `0.0` when Picking Reserve is empty.
           - Accurately computes hours of supply against both configured demand rate and pending order demand rate.

    AVOID: Allowing a robot-compatible order to fall back to a worker when the robot will become free in time.
    USE: Explicit comparison `earliest_robot_finish > rpo_latest_finish_time` to trigger worker fallback only when strictly needed to prevent tardiness.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_simulation_scheduler.py -k "test_select_repacking_station or test_hours_of_supply" -v
  </verify>
  <done>
    All unit tests for `select_repacking_station` and `calculate_hours_of_supply` pass; station exclusivity, robot preference, and deadline-aware worker fallback are verified.
  </done>
</task>

<task type="auto">
  <name>Implement SCPScheduler.schedule_tick with capacity gate, EDD reservation, stockout blocking, and order generation</name>
  <files>
    warehouse_sim/src/simulation/scheduler.py
    warehouse_sim/tests/test_simulation_scheduler.py
  </files>
  <action>
    1. In `warehouse_sim/src/simulation/scheduler.py`:
       - Implement `schedule_tick(self, uow: UnitOfWork, state_id: UUID, config: WarehouseConfig, sim_time: float) -> SchedulerTickReport`:
         a. State lookup and update:
            - Query `state = uow.states.get_by_id(state_id)`.
            - Calculate and set `state.hours_of_supply = self.calculate_hours_of_supply(uow, state_id, config, sim_time)`.
            - Initialize `report = SchedulerTickReport(sim_time=sim_time, hours_of_supply=state.hours_of_supply)`.
         b. Capacity calculations:
            - Query `picking_reserve = uow.inventory.get_storage_area_by_type(state_id, StorageAreaType.PICKING_RESERVE)`.
            - Current units $U_{\text{current}} = picking\_reserve.current\_units\_count$.
            - Inbound units $U_{\text{inbound}} = picking\_reserve.reserved\_inbound\_count$.
            - $C_{\text{max}} = config.storage.picking\_reserve\_max\_trays$.
            - $C_{\text{free}} = \max(0, C_{\text{max}} - (U_{\text{current}} + U_{\text{inbound}}))$.
         c. PIO Demand Scanning in Earliest-Due-Date (EDD) Order:
            - Query all active PIOs: `uow.orders.get_picking_orders(state_id)` filtered to `status in (OrderStatus.PLANNED, OrderStatus.RELEASED)`.
            - Sort PIOs strictly by `(p.planned_start_time, p.latest_finish_time, p.pio_number)`.
            - Query unallocated trays physically present in `PICKING_RESERVE` (matching `StorageAreaType.PICKING_RESERVE`, `in_transit_tpo_id is None`).
              Sort trays by `lu_barcode ASC` (FIFO).
            - For each candidate PIO in EDD order:
              - Query lines: `uow.orders.get_picking_order_lines(pio.id)` (ordered by `sequence_index`).
              - Match unallocated trays in Picking Reserve by `item_id`:
                For each unallocated tray matching `item_id`:
                  If line `cases_allocated_in_reserve < line.cases_required`:
                    allocate tray to this line, increment `cases_allocated_in_reserve`, record tray allocation.
                    report.allocated_trays += 1.
              - Compute remaining case deficit for this PIO:
                $D_{\text{pio}} = \sum (\text{line.cases\_required} - \text{line.cases\_allocated\_in\_reserve} - \text{active\_rpo\_cases})$.
            - Deadlock Prevention (Head-of-Line Deficit Reservation):
              - Identify the head-of-line PIO (the first PIO in EDD order with $D_{\text{pio}} > 0$).
              - Let $D_{\text{head}} = D_{\text{pio}}$ for that head-of-line PIO.
              - When evaluating replenishment for non-head PIOs, reservable capacity is gated by $\max(0, C_{\text{free}} - D_{\text{head}})$, preventing downstream orders from filling all remaining tray slots and starving the earliest due PIO.
         d. Replenishment Order (RPO) Generation & Release:
            - For each candidate PIO in EDD order:
              - If PIO is blocked or already fully allocated: continue.
              - For each line with unallocated deficit $D_{\text{item}} > 0$:
                - High Bay Stockout Check (ADR-05):
                  Count total available cases across pallets in `HIGH_BAY_RESERVE` for `line.item_id`.
                  If total available cases < $D_{\text{item}}$:
                    transition PIO to `OrderStatus.BLOCKED` (`HIGH_BAY_STOCKOUT`), save PIO, record `report.blocked_pios.append(pio.id)`.
                    break to next PIO.
                - PKV and layer calculations:
                  Query item and default PKV. $M = pkv.cases\_per\_layer$.
                  Available capacity for this order:
                  $C_{\text{avail}} = C_{\text{free}}$ if this is head-of-line PIO else $\max(0, C_{\text{free}} - D_{\text{head}})$.
                  If $C_{\text{avail}} < M$:
                    cannot release RPO for this item yet ($C_{\text{free}} < M$). Continue.
                - Source pallet selection:
                  Query available pallets in `HIGH_BAY_RESERVE` for `line.item_id` (`current_area_type == StorageAreaType.HIGH_BAY_RESERVE` and `in_transit_tpo_id is None`).
                  Sort pallets strictly by `(pallet_item.case_quantity ASC, pallet.barcode ASC)` (consuming partial pallets first to minimize stock fragmentation).
                  If no pallet available: continue.
                  source_pallet = candidate_pallets[0].
                  avail_pallet_layers = source_pallet_item.case_quantity // M.
                  if avail_pallet_layers == 0: continue.
                - Layer quantization:
                  $L_{\text{req}} = \min(\lceil D_{\text{item}} / M \rceil, avail\_pallet\_layers, C_{\text{avail}} // M)$.
                  if $L_{\text{req}} < 1$: continue.
                - Repacking Station selection:
                  Query all repacking stations.
                  rpo_latest_finish = pio.planned_start_time - config.transport.repacking_to_picking_reserve_s.
                  station = self.select_repacking_station(source_pallet, pkv, stations, rpo_latest_finish, L_req, sim_time).
                  if station is None: continue.
                - Schedule bounds calculation (Doc 04:158-162):
                  estimated_duration = config.transport.high_bay_to_repacking_s + (L_req * station.processing_time_per_unit_s).
                  planned_start_time = max(sim_time, rpo_latest_finish - estimated_duration).
                  planned_finish_time = planned_start_time + estimated_duration.
                - Create and save `RepackingOrder`:
                  rpo_id, rpo_seq = uow.states.generate_deterministic_id(state, "RPO")
                  rpo = RepackingOrder(
                      id=rpo_id,
                      state_id=state_id,
                      rpo_number=f"RPO-{rpo_seq:06d}",
                      status=OrderStatus.RELEASED,
                      item_id=line.item_id,
                      packaging_version_id=pkv.id,
                      source_loading_unit_id=source_pallet.id,
                      assigned_station_id=station.id,
                      feeding_picking_order_id=pio.id,
                      required_layers=L_req,
                      total_cases_depalletized=0,
                      planned_start_time=planned_start_time,
                      planned_finish_time=planned_finish_time,
                      latest_finish_time=rpo_latest_finish,
                      estimated_duration=estimated_duration,
                  )
                  uow.orders.save_repacking_order(rpo).
                  report.created_rpos.append(rpo.id).
                  report.released_rpos.append(rpo.id).
                - Dispatch inbound `TransportOrder`:
                  tpo_id, tpo_seq = uow.states.generate_deterministic_id(state, "TPO")
                  tpo = TransportOrder(
                      id=tpo_id,
                      state_id=state_id,
                      tpo_number=f"TPO-{tpo_seq:06d}",
                      status=OrderStatus.IN_PROGRESS,
                      priority=20,
                      loading_unit_id=source_pallet.id,
                      from_area_type=StorageAreaType.HIGH_BAY_RESERVE,
                      to_station_id=station.id,
                      transit_duration_s=config.transport.high_bay_to_repacking_s,
                      started_at_sim_time=sim_time,
                      completed_at_sim_time=round(sim_time + config.transport.high_bay_to_repacking_s, 6),
                  )
                  uow.orders.save_transport_order(tpo).
                  report.dispatched_tpos.append(tpo.id).
                - Update entity locations and counters:
                  source_pallet.current_area_type = None
                  source_pallet.in_transit_tpo_id = tpo.id
                  uow.inventory.save_loading_unit(source_pallet)
                  high_bay_area = uow.inventory.get_storage_area_by_type(state_id, StorageAreaType.HIGH_BAY_RESERVE)
                  high_bay_area.current_units_count = max(0, high_bay_area.current_units_count - 1)
                  uow.inventory.save_storage_area(high_bay_area)
                  trays_inbound = L_req * M
                  picking_reserve.reserved_inbound_count += trays_inbound
                  uow.inventory.save_storage_area(picking_reserve)
                  C_free -= trays_inbound
                  station.is_busy = True  # Station exclusivity
                  station.current_lu_id = source_pallet.id
                  uow.stations.save_station(station)
         e. PIO Picking Station Assignment:
            - For each candidate PIO in EDD order:
              - If `pio.status in (OrderStatus.PLANNED, OrderStatus.RELEASED)`:
                lines = uow.orders.get_picking_order_lines(pio.id)
                if all(l.cases_allocated_in_reserve == l.cases_required for l in lines) and sim_time >= pio.planned_start_time:
                  # All cases present in reserve and ready to pick!
                  # Find idle picking robot:
                  picking_stations = uow.stations.get_stations(state_id, StationType.PICKING)
                  idle_picking = [s for s in picking_stations if not s.is_busy and s.current_lu_id is None]
                  if idle_picking:
                    assigned_station = min(idle_picking, key=lambda s: (s.available_at_sim_time, s.station_code))
                    pio.status = OrderStatus.IN_PROGRESS
                    uow.orders.save_picking_order(pio)
                    assigned_station.is_busy = True
                    uow.stations.save_station(assigned_station)
                    report.assigned_pios.append(pio.id)
                    # Dispatch first tray from Picking Reserve to Picking Station
                    # (Remaining trays are dispatched sequentially as cases are picked in SCPEngine)
         f. Flush session and return report.

    2. In `warehouse_sim/tests/test_simulation_scheduler.py`:
       - Unit tests for `schedule_tick`:
         - Capacity gate test: verifies that when `C_free < M`, no `RPO` is released and existing trays are preserved.
         - Head-of-line deficit reservation test: verifies that order 2 does not consume capacity required by order 1.
         - High Bay stockout test: verifies that an order requesting items exceeding High Bay stock transitions to `OrderStatus.BLOCKED`.
         - Layer quantization test: verifies that $L_{\text{req}}$ rounds up to integer layers but does not exceed available pallet layers or free capacity.
         - Exclusivity test: verifies that repacking and picking stations never take more than 1 active order at a time.
         - Inbound reserved count test: verifies `StorageArea.reserved_inbound_count` increases by $L_{\text{req}} \times M$.

    AVOID: Modifying `LoadingUnitItem.case_quantity = 0` (validation requires `ge=1`).
    USE: FIFO tray consumption `ORDER BY lu_barcode ASC` and partial pallet preference `ORDER BY case_quantity ASC, lu_barcode ASC`.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_simulation_scheduler.py -v
  </verify>
  <done>
    All tests in `test_simulation_scheduler.py` pass; capacity gating, layer quantization, EDD deadlock prevention, and stockout blocking operate deterministically.
  </done>
</task>

## Verification
After all tasks complete, verify:
- [ ] `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_simulation_scheduler.py -v` passes with 0 failures
- [ ] Station exclusivity (`<= 1` active order per station) is verified under stress
- [ ] Picking Reserve capacity never exceeds `picking_reserve_max_trays`

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in existing test suite (`pytest warehouse_sim/tests/`)
