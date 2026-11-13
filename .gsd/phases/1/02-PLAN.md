---
phase: 1
plan: 2
wave: 2
depends_on:
  - "01-PLAN"
files_modified:
  - warehouse_sim/src/simulation/recorder.py
  - warehouse_sim/tests/test_recorder.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "Pydantic v2 DTO schemas matching Documentation/06 (WarehouseSnapshotPayload, StationCardState, InTransitLU, CorridorTelemetry, ZoneState schemas, TimelineResponse) are defined and importable from warehouse_sim.src.simulation.recorder"
    - "MovementRecorder logs enter/exit intervals for storage, corridor transit, station processing, and decommissioning"
    - "MovementRecorder.reconstruct_snapshot_at(uow, state_id, T) reconstructs full warehouse state at arbitrary timestamp T with progress in [0.0, 1.0]"
    - "StationVisualStatus derivation satisfies the 5-rule precedence (BLOCKED_BY_RESERVE_CAPACITY -> WAITING_FOR_LU -> REPACKING/PICKING -> IDLE)"
    - "SCPReserveZoneState.health_level correctly derives CRIMSON, AMBER, or EMERALD based on utilization and hours of supply"
    - "prune_after_rewind deletes entries after target_sim_time and reopens intervals spanning target_sim_time"
  artifacts:
    - "warehouse_sim/src/simulation/recorder.py"
    - "warehouse_sim/tests/test_recorder.py"
---

# Plan 1.2: Pydantic Replay DTOs & Core `MovementRecorder` Engine

<objective>
Implement the shared Pydantic v2 snapshot and replay DTO models and the core `MovementRecorder` class in `warehouse_sim/src/simulation/recorder.py`, including interval transition logging, rewind pruning, and arbitrary-timestamp snapshot reconstruction with exact transit progress math and telemetry aggregation.
</objective>

<context>
Load for context:
- .gsd/SPEC.md
- .gsd/ROADMAP.md
- .gsd/phases/1/RESEARCH.md
- Documentation/06_Historical_Replay_and_FastAPI_Backend.md
- warehouse_sim/src/models.py
- warehouse_sim/src/database.py
</context>

<tasks>

<task type="auto">
  <name>Define Pydantic v2 snapshot and replay DTO models in recorder.py</name>
  <files>warehouse_sim/src/simulation/recorder.py</files>
  <action>
    Create `warehouse_sim/src/simulation/recorder.py` and implement all Pydantic v2 wire models specified in Documentation/06 lines 96-240:
    1. `SKUBreakdownItem`: `item_id`, `item_number`, `item_name`, `abc_class`, `pallet_count`, `full_pallet_count`, `partial_pallet_count`, `total_cases`.
    2. `StationaryLUSummary`: `lu_id`, `lu_barcode`, `loading_aid_type` ("PALLET" | "TRAY"), `is_full_pallet`, `is_homogeneous`, `is_robot_compatible`, `item_number`, `pkv_code`, `cubature_name`, `quantity_cases`, `quantity_layers`, `current_load_volume_m3`, `max_load_volume_m3`, `allocated_order_number`, `enter_sim_time`.
    3. `InTransitLU`: `lu_id`, `lu_barcode`, `tpo_id`, `tpo_number`, `related_order_number`, `loading_aid_type`, `is_full_pallet`, `is_homogeneous`, `item_number`, `pkv_code`, `quantity_cases`, `quantity_layers`, `corridor_id`, `source_zone`, `target_zone`, `start_sim_time`, `end_sim_time`, `progress: float = Field(..., ge=0.0, le=1.0)`.
    4. `CorridorTelemetry`: `corridor_id`, `source_zone`, `target_zone`, `direction` ("FORWARD" | "RETURN" | "UNIDIRECTIONAL"), `loading_aid_type`, `active_transit_count`, `flow_rate_lus_per_min`, `high_speed_aggregated_mode`, `in_transit_lus: list[InTransitLU]`.
    5. `StationCardState`: `station_id`, `station_code`, `station_type` ("REPACKING" | "PICKING"), `operator_type` ("ROBOT" | "WORKER"), `status: StationVisualStatus`, `active_order_id`, `active_order_number`, `current_lu_id`, `current_lu_barcode`, `progress_completed`, `progress_total`, `progress_pct: float = Field(..., ge=0.0, le=100.0)`, `planned_start_time`, `latest_finish_time`, `staging_countdown_s`.
    6. `HighBayZoneState`: `zone_id = "ZONE_1_HIGH_BAY"`, `total_pallets`, `full_pallets_count`, `partial_pallets_count`, `total_cases`, `sku_breakdown: list[SKUBreakdownItem]`, `sample_lus: list[StationaryLUSummary]`.
    7. `SCPReserveZoneState`: `zone_id = "ZONE_3_SCP_RESERVE"`, `current_trays`, `inbound_reserved_trays`, `max_trays`, `utilization_pct`, `hours_of_supply`, `target_hours_of_supply`, `health_level: Literal["EMERALD", "AMBER", "CRIMSON"]`, `sku_tray_counts: dict[str, int]`, `sample_trays: list[StationaryLUSummary]`.
    8. `ShippingBufferZoneState`: `zone_id = "ZONE_5_SHIPPING_BUFFER"`, `completed_pallets_count`, `total_cases_shipped`, `on_time_pct`, `outbound_pallets: list[StationaryLUSummary]`.
    9. `WarehouseSnapshotPayload`: `profile_id`, `profile_name`, `state_id`, `state_name`, `mode: Literal["LIVE", "REPLAY"]`, `run_status: SimulationRunStatus`, `sim_time: float`, `sim_time_formatted: str`, `speed_multiplier: float`, `high_speed_aggregation_active: bool`, `high_bay_zone: HighBayZoneState`, `repacking_stations: list[StationCardState]`, `scp_reserve_zone: SCPReserveZoneState`, `picking_stations: list[StationCardState]`, `shipping_buffer_zone: ShippingBufferZoneState`, `corridors: dict[CorridorId, CorridorTelemetry]`.
    10. `TimelinePoint`, `TimelineEventMarker`, `TimelineResponse`: Time-series and event markers for timeline chart.

    AVOID: Importing schemas from `warehouse_sim.backend` (which does not exist yet).
    USE: Self-contained Pydantic v2 BaseModel definitions inside `recorder.py` so core simulation remains independent and reusable.
  </action>
  <verify>warehouse_sim/.venv/bin/python -c "from warehouse_sim.src.simulation.recorder import WarehouseSnapshotPayload, InTransitLU, StationCardState, TimelineResponse; print('DTOs loaded')"</verify>
  <done>All snapshot and timeline DTO schemas instantiate and validate correctly.</done>
</task>

<task type="auto">
  <name>Implement MovementRecorder interval recording, rewind pruning, and snapshot reconstruction</name>
  <files>warehouse_sim/src/simulation/recorder.py</files>
  <action>
    Implement `MovementRecorder` inside `warehouse_sim/src/simulation/recorder.py`:
    1. Interval logging methods:
       - `record_lu_storage_enter(uow, lu, area_type, sim_time, order_number=None)`: Closes prior open `MovementLog` for `lu.id` (setting `exit_sim_time = sim_time`) and creates new row (`state_type=LUStateType.IN_STORAGE`, `location_or_source=area_type.value`, `enter_sim_time=sim_time`, `exit_sim_time=None`, `id=uuid4()`).
       - `record_lu_transit_start(uow, lu, tpo, corridor_id, start_sim_time, end_sim_time)`: Closes prior open interval, creates new `IN_TRANSIT` row (`enter_sim_time=start_sim_time`, `exit_sim_time=end_sim_time`, `corridor_id=corridor_id`, `order_id=tpo.id`, `order_number=tpo.tpo_number`, `id=uuid4()`).
       - `record_lu_station_enter(uow, lu, station, order_number, sim_time)`: Closes prior interval, creates new `AT_STATION` row (`location_or_source=station.station_code`, `enter_sim_time=sim_time`, `id=uuid4()`).
       - `record_lu_decommissioned(uow, lu_id, sim_time)`: Closes open interval for `lu_id` at `exit_sim_time = sim_time`.
       - `record_telemetry_sample(uow, state, sim_time)`: Inserts `TelemetrySample` row (`id=uuid4()`) using current storage counts, reserve utilization %, hours of supply, and corridor rates.
    2. Rewind pruning:
       - `prune_after_rewind(uow, state_id, target_sim_time)`:
         - Deletes `MovementLog` and `TelemetrySample` rows where `enter_sim_time > target_sim_time`.
         - If `target_sim_time == 0.0` (Genesis reset), deletes any `MovementLog` rows where `state_type != LUStateType.IN_STORAGE`.
         - Resets `exit_sim_time = None` on rows where `enter_sim_time <= target_sim_time < exit_sim_time`.
    3. Corridor mapping helper:
       - Map `(source_zone, target_zone)` to `CorridorId` supporting both `RS-` and `REP-` prefixes for repacking and `PS-` and `PICK-` for picking.
    4. Snapshot reconstruction:
       - `reconstruct_snapshot_at(uow, state_id, target_sim_time, mode="REPLAY") -> WarehouseSnapshotPayload`:
         - Validate/clamp: if `target_sim_time < 0.0`, raise `InvalidRewindTargetError`. Clamp `T = min(float(target_sim_time), float(state.sim_time))`.
         - Query active `MovementLog` rows at `T`: `enter_sim_time <= T and (exit_sim_time is None or exit_sim_time >= T)`. When deduplicating boundary transitions at `T`, pick the row with latest `enter_sim_time`.
         - Group stationary LUs into Zone 1 (`HIGH_BAY_RESERVE`), Zone 3 (`PICKING_RESERVE`), and Zone 5 (`SHIPPING_BUFFER`). Populate SKU breakdowns and cap `sample_lus` at 100 items sorted appropriately.
         - Derive `SCPReserveZoneState.health_level`:
           - `CRIMSON`: `utilization_pct >= 95.0` OR (`hours_of_supply < 0.25 * target_hours_of_supply` and active PIO demand exists).
           - `AMBER`: `80.0 <= utilization_pct < 95.0` OR `0.25 * target_hours_of_supply <= hours_of_supply < 0.60 * target_hours_of_supply`.
           - `EMERALD`: otherwise.
         - Reconstruct `StationCardState` for Repacking (Zone 2) and Picking (Zone 4) stations applying the 5 status rules (`BLOCKED_BY_RESERVE_CAPACITY` -> `WAITING_FOR_LU` -> `REPACKING`/`PICKING` -> `IDLE`).
         - Reconstruct all 5 `CorridorTelemetry` lanes: compute normalized transit progress:
           `progress = min(1.0, max(0.0, (T - start_sim_time) / max(1e-6, end_sim_time - start_sim_time)))`.
         - Trailing 60s flow rate: count transits overlapping `[max(0.0, T - 60.0), T]`.
         - High-speed aggregation: if `mode == "LIVE"` and `state.speed_multiplier >= 1000.0`, set `high_speed_aggregation_active = True` and cap `in_transit_lus` to 50 items while keeping exact `active_transit_count`.
    5. Timeline method:
       - `get_timeline_response(uow, state_id, max_points=500) -> TimelineResponse`: Query min/max time, sample series up to `max_points`, and collect event markers from checkpoints.

    AVOID: Using `uow.states.generate_deterministic_id()` for `MovementLog.id` or `TelemetrySample.id`. Always use `uuid4()`.
  </action>
  <verify>warehouse_sim/.venv/bin/python -c "from warehouse_sim.src.simulation.recorder import MovementRecorder; r = MovementRecorder(); print('MovementRecorder initialized')"</verify>
  <done>MovementRecorder class implements all interval recording, pruning, and snapshot reconstruction logic.</done>
</task>

<task type="auto">
  <name>Add comprehensive unit tests for MovementRecorder</name>
  <files>warehouse_sim/tests/test_recorder.py</files>
  <action>
    Create `warehouse_sim/tests/test_recorder.py` covering:
    1. `test_record_storage_and_transit_lifecycle`: Seed an LU, record storage enter, start transit on Corridor A Forward, record station arrival, and verify interval timestamps and closing of prior intervals.
    2. `test_transit_progress_interpolation`: At $T_{\text{start}}=10.0$ and $T_{\text{end}}=20.0$, verify `progress == 0.0` at $T=10.0$, `0.5` at $T=15.0$, `1.0` at $T=20.0$, and clamped bounds outside the interval.
    3. `test_station_visual_status_derivation`: Test each of the 5 visual status rules (blocked by capacity, waiting for transport, active repacking/picking, idle).
    4. `test_reserve_health_level_derivation`: Test CRIMSON, AMBER, and EMERALD conditions based on utilization % and hours of supply.
    5. `test_prune_after_rewind`: Record events up to $T=100.0$, call `prune_after_rewind(uow, state_id, 50.0)`, verify rows $> 50.0$ are deleted, and rows spanning $50.0$ have `exit_sim_time = None`.
    6. `test_reconstruct_snapshot_at_boundary_conditions`: Verify timestamp clamping, negative timestamp error, SKU breakdown totals, and 5 corridor keys presence.
    7. `test_high_speed_aggregation_cap`: Verify that with speed multiplier 1000.0 in LIVE mode, in-transit list is capped at 50 while active count is accurate.
  </action>
  <verify>warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_recorder.py -v</verify>
  <done>All tests in test_recorder.py pass with 100% green assertions.</done>
</task>

</tasks>

<verification>
After all tasks, verify:
- [ ] `MovementRecorder` logs interval transitions and closes open rows accurately
- [ ] `reconstruct_snapshot_at()` computes `progress` in `[0.0, 1.0]` for all moving LUs
- [ ] Rewind pruning reopens spanning intervals and cleans up future intervals
</verification>

<success_criteria>
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] `test_recorder.py` passes cleanly
</success_criteria>
