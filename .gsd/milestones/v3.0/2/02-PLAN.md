---
phase: 2
plan: 02
wave: 2
depends_on: ["01"]
files_modified:
  - warehouse_sim/backend/schemas.py
  - warehouse_sim/src/services/sim_service.py
  - warehouse_sim/backend/runtime.py
  - warehouse_sim/backend/routes.py
  - warehouse_sim/tests/test_api_routes.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "GET /api/simulation/{profile_id}/zones/{zone_id} returns uncapped zone details (all SKUs, Pallets, Trays, Workers, Robots, Stations) for all 5 zones."
    - "Zone detail payloads return complete stationary loading unit lists without the 100-item WebSocket cap."
    - "Zone aliases (e.g., high_bay, repacking, scp_reserve, picking, shipping) map cleanly to canonical zone IDs."
    - "Historical point-in-time zone state reconstruction is supported via optional sim_time query parameter."
    - "Invalid zone_id or profile_id requests return HTTP 404 with informative detail."
  artifacts:
    - "warehouse_sim/backend/schemas.py"
    - "warehouse_sim/src/services/sim_service.py"
    - "warehouse_sim/backend/runtime.py"
    - "warehouse_sim/backend/routes.py"
    - "warehouse_sim/tests/test_api_routes.py"
---

# Plan 2.02: Dedicated Zone Detail REST API & Uncapped Schemas

## Objective
Implement dedicated Zone Detail wire schemas and the `GET /api/simulation/{profile_id}/zones/{zone_id}` REST endpoint across `sim_service.py`, `runtime.py`, and `routes.py`, returning uncapped entities (all SKUs, Pallets, Trays, Workers, Robots, Stations, and Corridor Queues) for all 5 warehouse zones in both live and historical replay modes, isolating heavy inventory listings from 20–30 Hz WebSocket frames.

## Context
Load these files for context:
- [.gsd/SPEC.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/SPEC.md)
- [.gsd/ROADMAP.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/ROADMAP.md)
- [.gsd/phases/2/RESEARCH.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/phases/2/RESEARCH.md)
- [warehouse_sim/backend/schemas.py](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/backend/schemas.py)
- [warehouse_sim/src/services/sim_service.py](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/src/services/sim_service.py)
- [warehouse_sim/backend/runtime.py](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/backend/runtime.py)
- [warehouse_sim/backend/routes.py](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/backend/routes.py)

## Tasks

<task type="auto">
  <name>Define ZoneDetailResponse schemas and implement uncapped get_zone_detail in SimulationManager and ProfileRunner</name>
  <files>
    warehouse_sim/backend/schemas.py
    warehouse_sim/src/services/sim_service.py
    warehouse_sim/backend/runtime.py
  </files>
  <action>
    1. In `warehouse_sim/backend/schemas.py`:
       - Define `ZoneStationDetail(BaseModel)`:
         - `station_id: UUID`
         - `station_code: str`
         - `station_type: Literal["REPACKING", "PICKING"]`
         - `operator_type: Literal["ROBOT", "WORKER"]`
         - `status: StationVisualStatus`
         - `is_busy: bool`
         - `active_order_id: Optional[UUID] = None`
         - `active_order_number: Optional[str] = None`
         - `order_type: Optional[Literal["RPO", "PIO"]] = None`
         - `current_lu_id: Optional[UUID] = None`
         - `current_lu_barcode: Optional[str] = None`
         - `progress_completed: int`
         - `progress_total: int`
         - `progress_pct: float`
         - `processing_time_per_unit_s: Optional[float] = None`
         - `staging_countdown_s: Optional[float] = None`
         - `order_details: Optional[dict[str, Any]] = None`
       - Define `ZoneQueueSummary(BaseModel)`:
         - `corridor_id: str`
         - `direction: str`
         - `queued_count: int`
         - `active_transit_count: int`
         - `flow_rate_lus_per_min: float`
         - `queued_lus: list[QueuedLU] = Field(default_factory=list)`
       - Define `ZoneDetailResponse(BaseModel)`:
         - `profile_id: str`
         - `state_id: UUID`
         - `sim_time: float`
         - `sim_time_formatted: str`
         - `zone_id: str`
         - `zone_name: str`
         - `metrics: dict[str, Any] = Field(default_factory=dict)`
         - `sku_breakdown: list[SKUBreakdownItem] = Field(default_factory=list)`
         - `stationary_lus: list[StationaryLUSummary] = Field(default_factory=list)` (UNCAPPED — all LUs in the zone)
         - `total_lus_count: int = 0`
         - `stations: list[ZoneStationDetail] = Field(default_factory=list)`
         - `inbound_queues: list[ZoneQueueSummary] = Field(default_factory=list)`
         - `outbound_queues: list[ZoneQueueSummary] = Field(default_factory=list)`
         - `extra: dict[str, Any] = Field(default_factory=dict)`
       - Export new models in `__all__`.
    2. In `warehouse_sim/src/services/sim_service.py`:
       - Add `SimulationManager.get_zone_detail(self, zone_id: str, state_id: Optional[UUID] = None, sim_time: Optional[float] = None) -> ZoneDetailResponse`:
         - Canonical zone identifier mapping:
           - Zone 1: `ZONE_1_HIGH_BAY` (aliases: `high_bay`, `high_bay_reserve`, `zone_1`, `high-bay`)
           - Zone 2: `ZONE_2_REPACKING` (aliases: `repacking`, `repacking_stations`, `zone_2`, `repacking-stations`)
           - Zone 3: `ZONE_3_SCP_RESERVE` (aliases: `scp_reserve`, `picking_reserve`, `reserve`, `zone_3`)
           - Zone 4: `ZONE_4_PICKING` (aliases: `picking`, `picking_stations`, `zone_4`, `picking-stations`)
           - Zone 5: `ZONE_5_SHIPPING_BUFFER` (aliases: `shipping`, `shipping_buffer`, `zone_5`, `shipping-buffer`)
           - If unrecognized: raise `ValueError(f"Unknown zone_id: '{zone_id}'")`.
         - Target state resolution: `target_state_id = state_id or self._active_state_id` (raise `StateNotFoundError` if None).
         - Acquire `self._lock` and open `self.db.unit_of_work() as uow`.
         - Clamp `T = min(float(sim_time), float(st.sim_time))` if `sim_time` is specified, else `T = float(st.sim_time)`.
         - Assemble uncapped zone details:
           - **ZONE_1_HIGH_BAY**: Query `MovementLog` rows for `HIGH_BAY_RESERVE` active at `T`. Build complete `stationary_lus: list[StationaryLUSummary]` for ALL pallets without `[:100]` truncation. Build complete `sku_breakdown: list[SKUBreakdownItem]`. Populate metrics (`total_pallets`, `full_pallets_count`, `partial_pallets_count`, `total_cases`).
           - **ZONE_2_REPACKING**: Query all `RepackingStation` rows. Populate `stations: list[ZoneStationDetail]` with robot/worker operator type, visual status, active RPO details (cases to yield, layers completed), and staging countdown. Populate `inbound_queues` (Corridor A) and `outbound_queues` (Corridor B) with queue counts and queued LUs.
           - **ZONE_3_SCP_RESERVE**: Query `MovementLog` rows for `PICKING_RESERVE` active at `T`. Build complete `stationary_lus` for ALL trays without `[:100]` truncation. Populate SKU tray breakdown, `current_trays`, `max_trays`, `utilization_pct`, `hours_of_supply`, and `health_level`.
           - **ZONE_4_PICKING**: Query all `PickingStation` rows. Populate `stations: list[ZoneStationDetail]` with station code, visual status, active PIO details (total cases required, cases picked), and staging countdown. Populate `inbound_queues` (Corridor C) and `outbound_queues` (Corridor D).
           - **ZONE_5_SHIPPING_BUFFER**: Query `MovementLog` rows for `SHIPPING_BUFFER` active at `T`. Build complete `stationary_lus` for ALL outbound pallets without `[:100]` truncation. Populate metrics (`completed_pallets_count`, `total_cases_shipped`, `on_time_pct`, `on_time_count`, `late_count`).
    3. In `warehouse_sim/backend/runtime.py`:
       - In `ProfileRunner`, implement async wrapper:
         `async def get_zone_detail(self, zone_id: str, sim_time: Optional[float] = None, state_id: Optional[UUID] = None) -> ZoneDetailResponse`
         delegating via `await asyncio.to_thread(self.manager.get_zone_detail, zone_id=zone_id, state_id=state_id, sim_time=sim_time)`.

    AVOID: Replicating 100-item truncation in `get_zone_detail`. The entire reason for a dedicated REST route is to deliver uncapped entity collections so Phase 4 detail views have full visibility.
    USE: Reuse existing `MovementLog` interval query filtering logic `(enter_sim_time <= T and (exit_sim_time is None or exit_sim_time >= T))` for accurate historical and live inspection.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_backend_schemas.py
  </verify>
  <done>
    `test_backend_schemas.py` passes; `ZoneDetailResponse` validates and serializes correctly; `get_zone_detail` is callable across all 5 zones in `sim_service.py` and `runtime.py`.
  </done>
</task>

<task type="auto">
  <name>Implement GET /api/simulation/{profile_id}/zones/{zone_id} REST route and integration tests</name>
  <files>
    warehouse_sim/backend/routes.py
    warehouse_sim/tests/test_api_routes.py
  </files>
  <action>
    1. In `warehouse_sim/backend/routes.py`:
       - Import `ZoneDetailResponse` from `warehouse_sim.backend.schemas`.
       - Add endpoint:
         ```python
         @api_router.get(
             "/simulation/{profile_id}/zones/{zone_id}",
             response_model=ZoneDetailResponse,
         )
         async def get_zone_detail(
             profile_id: str,
             zone_id: str,
             sim_time: Optional[float] = Query(default=None, description="Point-in-time timestamp for historical reconstruction"),
             state_id: Optional[UUID] = Query(default=None, description="Optional target state UUID"),
             registry: RunnerRegistry = Depends(get_registry),
         ) -> ZoneDetailResponse:
             """Returns uncapped Zone details (SKUs, Pallets, Trays, Workers, Robots, Stations) for one of the 5 warehouse zones."""
         ```
       - Parameter validation: if `sim_time is not None and sim_time < 0.0`, raise HTTP 422.
       - Runner lookup: `runner = registry.get_runner(profile_id)` (raise HTTP 404 if None).
       - Exception handling: catch `ValueError` and raise HTTP 404 (unknown zone ID); catch `StateNotFoundError` and raise HTTP 404.
    2. In `warehouse_sim/tests/test_api_routes.py`:
       - Add test `test_get_zone_detail_all_five_zones`:
         - Loads `default_warehouse` profile.
         - Queries `GET /api/simulation/{profile_id}/zones/ZONE_1_HIGH_BAY`: asserts 200, checks `zone_id == "ZONE_1_HIGH_BAY"`, verifies non-empty `stationary_lus` and `sku_breakdown`.
         - Queries `GET /api/simulation/{profile_id}/zones/ZONE_2_REPACKING`: asserts 200, checks `stations` count equals 3 (`1` robot + `2` workers), checks `operator_type` is populated.
         - Queries `GET /api/simulation/{profile_id}/zones/ZONE_3_SCP_RESERVE`: asserts 200, checks `hours_of_supply`, `health_level`, and `stationary_lus`.
         - Queries `GET /api/simulation/{profile_id}/zones/ZONE_4_PICKING`: asserts 200, checks `stations` count equals 2 (`picking_robot.count`), checks visual status.
         - Queries `GET /api/simulation/{profile_id}/zones/ZONE_5_SHIPPING_BUFFER`: asserts 200, checks `metrics` contains `completed_pallets_count`.
       - Add test `test_get_zone_detail_aliases`: verifies `/zones/high_bay`, `/zones/repacking`, `/zones/scp_reserve`, `/zones/picking`, `/zones/shipping` all return 200 with matching canonical zone IDs.
       - Add test `test_get_zone_detail_unknown_zone`: verifies `/zones/unknown_zone_xyz` returns HTTP 404.
       - Add test `test_get_zone_detail_replay_sim_time`: verifies query with `sim_time=0.0` succeeds and returns `sim_time=0.0`.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_api_routes.py -k "zone" -v
  </verify>
  <done>
    `test_api_routes.py` passes all zone detail tests; `GET /api/simulation/{profile_id}/zones/{zone_id}` delivers uncapped entity details for all 5 zones and aliases with proper 404 error handling.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `GET /api/simulation/{profile_id}/zones/{zone_id}` serves all 5 warehouse zones with uncapped entity listings.
- [ ] Friendly zone aliases map to canonical zone IDs.
- [ ] Invalid zone IDs return HTTP 404.
- [ ] Point-in-time historical reconstruction works via `sim_time`.
- [ ] Targeted tests in `test_api_routes.py` pass.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in existing API routes
