---
phase: 2
plan: 1
wave: 1
depends_on: []
files_modified:
  - warehouse_sim/src/simulation/recorder.py
  - warehouse_sim/tests/test_sim_service_recorder.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "WarehouseSnapshotPayload includes extended_statistics covering all 5 Phase 2/v7.0 metrics (high_bay_pallets_total & high_bay_pallets_by_item, scp_reserve_cases_total & scp_reserve_cases_by_item, active_repacking_stations, active_tpos, active_picking_stations) with safe defaults so existing constructors remain valid."
    - "SCPReserveZoneState includes total_cases and sku_case_counts with defaults so zone payloads expose per-item and total SCP Reserve cases without breaking legacy schema tests."
    - "MovementRecorder.reconstruct_snapshot_at populates extended_statistics and scp_reserve_zone case counts consistently in both LIVE mode and REPLAY mode (matching TelemetrySample / TimelinePoint values at timestamp T) while keeping serialized snapshot frames well below 64 KB."
  artifacts:
    - "warehouse_sim/src/simulation/recorder.py exports ExtendedSimulationStatistics and updated SCPReserveZoneState and WarehouseSnapshotPayload."
    - "warehouse_sim/tests/test_sim_service_recorder.py verifies LIVE/REPLAY snapshot extended statistics parity with TimelineResponse.series and < 64 KB serialization."
---

# Plan 2.1: Extended Simulation Statistics in `MovementRecorder` & Snapshot Payloads

## Objective
Expose the 5 persisted extended simulation statistics (per-item & total High Bay pallets, per-item & total SCP Reserve cases, active repacking stations, active TPOs, and active picking stations) directly on `SCPReserveZoneState` and `WarehouseSnapshotPayload`, and populate them accurately during `MovementRecorder.reconstruct_snapshot_at` in both `LIVE` and `REPLAY` modes. This establishes the snapshot wire contract needed by `SimulationManager`, FastAPI REST endpoints, and the 30 Hz WebSocket stream while preserving backward compatibility for all existing tests.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/ROADMAP.md`
- `.gsd/phases/2/RESEARCH.md`
- `warehouse_sim/src/simulation/recorder.py`
- `warehouse_sim/src/models.py` (lines 510-555 for `TelemetrySample` properties)
- `warehouse_sim/tests/test_sim_service_recorder.py`

## Tasks

<task type="auto">
  <name>Add ExtendedSimulationStatistics schema and populate extended stats in MovementRecorder.reconstruct_snapshot_at</name>
  <files>
    warehouse_sim/src/simulation/recorder.py
  </files>
  <action>
    Extend the Pydantic snapshot DTOs and `MovementRecorder.reconstruct_snapshot_at` in `warehouse_sim/src/simulation/recorder.py` so every live and reconstructed warehouse snapshot carries all 5 extended statistics with zero regressions to existing callers.

    Steps:
    1. Define `ExtendedSimulationStatistics(BaseModel)` right before `WarehouseSnapshotPayload` with defaulted fields:
       - `high_bay_pallets_total: int = 0`
       - `high_bay_pallets_by_item: Dict[str, int] = Field(default_factory=dict)`
       - `scp_reserve_cases_total: int = 0`
       - `scp_reserve_cases_by_item: Dict[str, int] = Field(default_factory=dict)`
       - `active_repacking_stations: int = 0`
       - `active_tpos: int = 0`
       - `active_picking_stations: int = 0`
    2. On `SCPReserveZoneState`, add defaulted fields:
       - `total_cases: int = 0`
       - `sku_case_counts: Dict[str, int] = Field(default_factory=dict)`
    3. On `WarehouseSnapshotPayload`, add defaulted field:
       - `extended_statistics: ExtendedSimulationStatistics = Field(default_factory=ExtendedSimulationStatistics)`
    4. Export `"ExtendedSimulationStatistics"` in `__all__` at the bottom of `warehouse_sim/src/simulation/recorder.py`.
    5. In `MovementRecorder.reconstruct_snapshot_at(self, uow, state_id, target_sim_time, mode="REPLAY")`:
       - Compute extended statistics accurately for the requested `mode` and timestamp `T`:
         - When `mode == "LIVE"`: call `self._collect_extended_telemetry_metrics(uow=uow, state=state, sim_time=T, hb_area=areas.get(StorageAreaType.HIGH_BAY_RESERVE), pr_trays=current_trays)` and parse `high_bay_pallets_by_item_json` and `scp_reserve_cases_by_item_json` with `json.loads(...)` so LIVE snapshots match `record_telemetry_sample` 1:1.
         - When `mode == "REPLAY"` and `latest_sample is not None` (and not an empty legacy pre-migration row where `latest_sample.high_bay_pallets_by_item == {}` while `hb_total_pallets > 0`): read `latest_sample.high_bay_pallets_total`, `latest_sample.high_bay_pallets_by_item`, `latest_sample.scp_reserve_cases_total`, `latest_sample.scp_reserve_cases_by_item`, `latest_sample.active_repacking_stations`, `latest_sample.active_tpos`, `latest_sample.active_picking_stations` directly from `latest_sample` so `GET /state?sim_time=T` matches `GET /timeline` (`TimelinePoint`) identically.
         - Fallback (when `mode == "REPLAY"` and no valid `latest_sample` exists): derive `hb_pallets_by_item` from `catalog_items` + `sku_breakdown`, `scp_cases_by_item` from `catalog_items` + `reserve_logs` (`ml.quantity_cases`), `active_repacking_stations` from `repacking_stations` cards (`status in (REPACKING, BLOCKED_BY_RESERVE_CAPACITY)` or `active_order_id is not None`), `active_picking_stations` from `picking_stations` cards (`status == PICKING` or `active_order_id is not None`), and `active_tpos` from `len(transit_logs)`.
       - Pass `total_cases=scp_reserve_cases_total` and `sku_case_counts=scp_reserve_cases_by_item` into `SCPReserveZoneState(...)`.
       - Pass `extended_statistics=ExtendedSimulationStatistics(...)` into `WarehouseSnapshotPayload(...)`.

    AVOID: Making `extended_statistics`, `total_cases`, or `sku_case_counts` required fields without defaults, because existing tests (`test_backend_schemas.py::_make_dummy_snapshot`) instantiate `WarehouseSnapshotPayload` and `SCPReserveZoneState` without them.
    AVOID: Returning unsorted or non-catalog-seeded maps in `LIVE` mode; `_collect_extended_telemetry_metrics` already seeds all catalog SKUs at `0` so downstream charts stay consistent.
    USE: `latest_sample` (already queried in `reconstruct_snapshot_at` at `TelemetrySample.sim_time <= T`) for `REPLAY` mode so historical scrubbing matches `/timeline` series points exactly.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_extended_statistics.py warehouse_sim/tests/test_backend_schemas.py -q
  </verify>
  <done>
    `ExtendedSimulationStatistics` is defined and exported; `SCPReserveZoneState` and `WarehouseSnapshotPayload` carry defaulted extended statistics fields; `test_extended_statistics.py` and `test_backend_schemas.py` pass with zero regressions.
  </done>
</task>

<task type="auto">
  <name>Add behavioral LIVE/REPLAY snapshot extended statistics integration tests</name>
  <files>
    warehouse_sim/tests/test_sim_service_recorder.py
  </files>
  <action>
    Add behavioral integration tests to `warehouse_sim/tests/test_sim_service_recorder.py` verifying that `WarehouseSnapshotPayload.extended_statistics` and `SCPReserveZoneState.total_cases`/`sku_case_counts` reflect real simulation state changes across `LIVE` and `REPLAY` modes and maintain exact parity with `TimelineResponse.series`.

    Steps:
    1. Import `ExtendedSimulationStatistics` from `warehouse_sim.src.simulation.recorder`.
    2. Add a test method on `TestSimulationManagerRecorderIntegration` (e.g., `test_snapshot_extended_statistics_live_replay_and_timeline_parity`) that:
       - Uses `loaded_manager` (`default_warehouse`), verifies at `t=0.0` that `snap.extended_statistics.high_bay_pallets_total == snap.high_bay_zone.total_pallets`, `sum(snap.extended_statistics.high_bay_pallets_by_item.values()) == snap.extended_statistics.high_bay_pallets_total`, `snap.scp_reserve_zone.total_cases == snap.extended_statistics.scp_reserve_cases_total`, and `snap.scp_reserve_zone.sku_case_counts == snap.extended_statistics.scp_reserve_cases_by_item`.
       - Triggers an exact/statistical PIO batch (`trigger_pio_batch(count=4)`) and steps forward across intervals until active repacking stations, active picking stations, and/or active TPOs are observed in `TimelineResponse.series` (`max_active_repack > 0`, `max_active_tpos > 0`, `max_active_pick > 0`, or inventory deltas).
       - Picks specific `TimelinePoint` timestamps `t_sample` from `mgr.get_timeline().series` (including one where stations/TPOs are active and one later timestamp) and calls `mgr.get_snapshot(sim_time=t_sample, mode="REPLAY")`.
       - Asserts that `replay_snap.extended_statistics` matches the corresponding `TimelinePoint` values (`high_bay_pallets_total`, `high_bay_pallets_by_item`, `scp_reserve_cases_total`, `scp_reserve_cases_by_item`, `active_repacking_stations`, `active_tpos`, `active_picking_stations`) and matches `replay_snap.scp_reserve_zone.total_cases` and `sku_case_counts`.
       - Asserts `len(snap.model_dump_json().encode("utf-8")) < 64 * 1024` even at high speed (`set_speed(10000.0)`).
    3. Add a test method verifying `ExtendedSimulationStatistics` default construction and `WarehouseSnapshotPayload` backward compatibility when optional fields are omitted.

    AVOID: Mocking `MovementRecorder` or `SCPEngine`; run real `SimulationManager` steps over SQLite so `MovementLog`, `TelemetrySample`, `LoadingUnitItem`, stations, and TPOs interact naturally.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_sim_service_recorder.py -v
  </verify>
  <done>
    All tests in `test_sim_service_recorder.py` pass, proving LIVE/REPLAY extended statistics population, `/timeline` parity, invariant sums (`total == sum(by_item.values())`), and `< 64 KB` JSON payload size.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `ExtendedSimulationStatistics`, `SCPReserveZoneState.total_cases`/`sku_case_counts`, and `WarehouseSnapshotPayload.extended_statistics` exist with backward-compatible defaults.
- [ ] `MovementRecorder.reconstruct_snapshot_at` populates extended statistics in both `LIVE` and `REPLAY` modes matching `TelemetrySample` / `TimelinePoint`.
- [ ] Targeted tests in `test_sim_service_recorder.py`, `test_extended_statistics.py`, and `test_backend_schemas.py` pass.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in tests
