---
phase: 2
plan: 03
wave: 3
depends_on: ["02"]
files_modified:
  - warehouse_sim/backend/schemas.py
  - warehouse_sim/src/services/sim_service.py
  - warehouse_sim/backend/runtime.py
  - warehouse_sim/backend/routes.py
  - warehouse_sim/tests/test_api_routes.py
  - warehouse_sim/tests/test_backend_schemas.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "GET /api/simulation/{profile_id}/orders/timeline returns all Picking Orders (PIOs) with continuous sim_time stage spans (Planned -> Repacking/Stock Prep -> Picking -> Shipped/Blocked)."
    - "OrderTimelineItem includes essential summary fields (pio_id, pio_number, status, lifecycle_stage, cases required/picked, sku_count, stage timestamps, is_on_time, linked_rpo_count)."
    - "Lifecycle stages and continuous timestamps are computed in a single-pass batch query without N+1 database queries."
    - "Endpoint supports optional status and stage filtering alongside limit and offset pagination."
    - "Orders satisfied directly from reserve (no linked RPOs) and blocked orders (stockout) are handled gracefully."
  artifacts:
    - "warehouse_sim/backend/schemas.py"
    - "warehouse_sim/src/services/sim_service.py"
    - "warehouse_sim/backend/runtime.py"
    - "warehouse_sim/backend/routes.py"
    - "warehouse_sim/tests/test_api_routes.py"
    - "warehouse_sim/tests/test_backend_schemas.py"
---

# Plan 2.03: Order Processing Timeline Schemas & Continuous Timeline REST API

## Objective
Implement wire schemas and the `GET /api/simulation/{profile_id}/orders/timeline` REST endpoint for the continuous Picking Order (PIO) processing timeline, deriving continuous `sim_time` stage spans (`Planned -> Repacking/Stock Prep -> Picking -> Shipped/Blocked`) via single-pass batch database queries without N+1 overhead.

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
  <name>Define Order Processing Timeline schemas and implement batch get_order_timeline in SimulationManager</name>
  <files>
    warehouse_sim/backend/schemas.py
    warehouse_sim/src/services/sim_service.py
    warehouse_sim/backend/runtime.py
  </files>
  <action>
    1. In `warehouse_sim/backend/schemas.py`:
       - Define `OrderTimelineStage(BaseModel)`:
         - `stage: Literal["PLANNED", "REPACKING", "PICKING", "SHIPPING", "SHIPPED", "BLOCKED"]`
         - `status: Literal["PENDING", "ACTIVE", "COMPLETED", "BLOCKED"]`
         - `start_sim_time: Optional[float] = None`
         - `end_sim_time: Optional[float] = None`
         - `duration_s: Optional[float] = None`
       - Define `OrderTimelineItem(BaseModel)` (essential fields only):
         - `pio_id: UUID`
         - `pio_number: str`
         - `status: OrderStatus`
         - `lifecycle_stage: Literal["PLANNED", "REPACKING", "PICKING", "SHIPPING", "SHIPPED", "BLOCKED"]`
         - `total_cases_required: int`
         - `total_cases_picked: int`
         - `sku_count: int`
         - `target_station_code: Optional[str] = None`
         - `created_sim_time: float`
         - `planned_start_time: float`
         - `planned_finish_time: float`
         - `latest_finish_time: float`
         - `actual_start_time: Optional[float] = None`
         - `actual_finish_time: Optional[float] = None`
         - `repacking_start_time: Optional[float] = None`
         - `repacking_end_time: Optional[float] = None`
         - `picking_start_time: Optional[float] = None`
         - `picking_end_time: Optional[float] = None`
         - `shipped_sim_time: Optional[float] = None`
         - `is_on_time: Optional[bool] = None`
         - `linked_rpo_count: int = 0`
         - `stages: list[OrderTimelineStage] = Field(default_factory=list)`
       - Define `OrderTimelineResponse(BaseModel)`:
         - `profile_id: str`
         - `state_id: UUID`
         - `current_sim_time: float`
         - `total_orders: int`
         - `filtered_orders_count: int`
         - `counts_by_stage: dict[str, int] = Field(default_factory=dict)`
         - `orders: list[OrderTimelineItem] = Field(default_factory=list)`
       - Export new models in `__all__`.
    2. In `warehouse_sim/src/services/sim_service.py`:
       - Add `SimulationManager.get_order_timeline(self, state_id: Optional[UUID] = None, status: Optional[str] = None, stage: Optional[str] = None, limit: int = 500, offset: int = 0) -> OrderTimelineResponse`:
         - Resolve `target_state_id = state_id or self._active_state_id` (raise `StateNotFoundError` if None).
         - Acquire `self._lock` and open `self.db.unit_of_work() as uow`.
         - Perform batch queries (no N+1):
           - `pios = uow.orders.get_picking_orders(target_state_id)`
           - `lines = uow.session.exec(select(PickingOrderLine).where(PickingOrderLine.state_id == target_state_id)).all()`
           - `tpos = uow.orders.get_transport_orders(target_state_id)`
           - `rpos = uow.orders.get_repacking_orders(target_state_id)`
           - `stations = uow.stations.get_all(target_state_id)`
           - `events = uow.session.exec(select(SimulationEventRecord).where(SimulationEventRecord.state_id == target_state_id, SimulationEventRecord.event_type == "PIO_BATCH_GENERATED")).all()`
         - Build indexes:
           - `lines_by_pio: Dict[UUID, List[PickingOrderLine]]` -> computes `sku_count = len(lines_by_pio.get(pio.id, []))`
           - `station_map: Dict[UUID, str]` -> maps `target_station_id -> station_code`
           - `rpo_map: Dict[UUID, RepackingOrder]`
           - `tpos_by_pio: Dict[UUID, List[TransportOrder]]` -> maps `tpo.related_pio_id -> list of TPOs`
           - `corridor_b_tpos_by_rpo: Dict[UUID, List[TransportOrder]]` -> maps `tpo.related_rpo_id -> list of Corridor B TPOs`
           - `creation_time_map: Dict[str, float]` -> extracted from `PIO_BATCH_GENERATED` payload JSON `order_numbers` mapped to event `sim_time`
         - For each PIO:
           - `created_sim_time`: read from `creation_time_map.get(pio.pio_number, max(0.0, pio.planned_start_time - 120.0))`.
           - Find linked RPOs: collect unique `tpo.related_rpo_id` from `tpos_by_pio.get(pio.id, [])` where `tpo.related_rpo_id is not None`.
           - Derive `repacking_start_time` and `repacking_end_time`:
             - If linked RPOs exist:
               `repacking_start_time = min(rpo.actual_start_time or tpo.release_time or pio.planned_start_time)`
               If all linked RPOs are `COMPLETED`: `repacking_end_time = max(corridor_b_tpo.arrival_time or rpo.actual_finish_time)`.
               Else: `repacking_end_time = None`.
             - If no linked RPOs (PIO satisfied directly from reserve inventory): `repacking_start_time = None`, `repacking_end_time = None`.
           - Derive `picking_start_time = pio.actual_start_time` and `picking_end_time = pio.actual_finish_time`.
           - Derive `shipped_sim_time`: find Corridor D TPO (`related_pio_id == pio.id` and `target_zone == "SHIPPING_BUFFER"`). If `tpo.status == OrderStatus.COMPLETED`, `shipped_sim_time = tpo.arrival_time`.
           - Determine `lifecycle_stage`:
             - If `pio.status == OrderStatus.BLOCKED`: `"BLOCKED"`
             - Else if Corridor D TPO and `tpo.status == OrderStatus.COMPLETED`: `"SHIPPED"`
             - Else if Corridor D TPO and `tpo.status in (OrderStatus.IN_PROGRESS, OrderStatus.WAITING_FOR_TRANSPORT)`: `"SHIPPING"`
             - Else if `pio.status == OrderStatus.IN_PROGRESS`: `"PICKING"`
             - Else if `pio.status == OrderStatus.RELEASED` or (linked RPOs active): `"REPACKING"`
             - Else: `"PLANNED"`
           - Determine `is_on_time`:
             - If `shipped_sim_time is not None`: `shipped_sim_time <= pio.latest_finish_time`
             - Else if `actual_finish_time is not None`: `actual_finish_time <= pio.latest_finish_time`
             - Else if `pio.status == OrderStatus.BLOCKED`: False
             - Else: `current_sim_time <= pio.latest_finish_time`
           - Assemble continuous `stages: list[OrderTimelineStage]`:
             - Planned: `start = created_sim_time`, `end = repacking_start_time or picking_start_time or (current_sim_time if lifecycle_stage == "PLANNED" else planned_start_time)`
             - Repacking (if linked RPOs exist): `start = repacking_start_time`, `end = repacking_end_time or (current_sim_time if lifecycle_stage == "REPACKING" else None)`
             - Picking: `start = picking_start_time`, `end = picking_end_time or (current_sim_time if lifecycle_stage == "PICKING" else None)`
             - Shipping / Shipped: `start = picking_end_time`, `end = shipped_sim_time or (current_sim_time if lifecycle_stage == "SHIPPING" else None)`
             - Blocked (if blocked): `start = repacking_start_time or planned_start_time`, `end = None`, `status = "BLOCKED"`
         - Sort all items deterministically by `(planned_start_time, pio_number)`.
         - Compute `counts_by_stage: Dict[str, int]` across all items.
         - Filter items if `status` (matching `OrderStatus`) or `stage` (matching `lifecycle_stage`) filter is provided.
         - Apply `offset` and `limit` slicing.
    3. In `warehouse_sim/backend/runtime.py`:
       - In `ProfileRunner`, implement async wrapper:
         `async def get_order_timeline(self, state_id: Optional[UUID] = None, status: Optional[str] = None, stage: Optional[str] = None, limit: int = 500, offset: int = 0) -> OrderTimelineResponse`
         delegating via `await asyncio.to_thread(self.manager.get_order_timeline, state_id=state_id, status=status, stage=stage, limit=limit, offset=offset)`.

    AVOID: Looping with individual database queries per PIO. Batch load all entities into lookup dictionaries for $O(N)$ execution.
    USE: Deterministic stage evaluation and continuous timestamp spans with duration calculations.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_backend_schemas.py
  </verify>
  <done>
    `test_backend_schemas.py` passes; `OrderTimelineResponse` models validate and serialize correctly; `get_order_timeline` extracts continuous lifecycle stage spans and order metrics.
  </done>
</task>

<task type="auto">
  <name>Implement GET /api/simulation/{profile_id}/orders/timeline REST route and verification tests</name>
  <files>
    warehouse_sim/backend/routes.py
    warehouse_sim/tests/test_api_routes.py
    warehouse_sim/tests/test_backend_schemas.py
  </files>
  <action>
    1. In `warehouse_sim/backend/routes.py`:
       - Import `OrderTimelineResponse` from `warehouse_sim.backend.schemas`.
       - Add endpoint:
         ```python
         @api_router.get(
             "/simulation/{profile_id}/orders/timeline",
             response_model=OrderTimelineResponse,
         )
         async def get_order_timeline(
             profile_id: str,
             state_id: Optional[UUID] = Query(default=None, description="Optional target state UUID"),
             status: Optional[str] = Query(default=None, description="Filter by OrderStatus string"),
             stage: Optional[str] = Query(default=None, description="Filter by lifecycle stage (PLANNED, REPACKING, PICKING, SHIPPING, SHIPPED, BLOCKED)"),
             limit: int = Query(default=500, ge=1, le=5000),
             offset: int = Query(default=0, ge=0),
             registry: RunnerRegistry = Depends(get_registry),
         ) -> OrderTimelineResponse:
             """Returns all Picking Orders (PIOs) with continuous sim_time stage spans and essential summary info."""
         ```
       - Lookup runner from registry (HTTP 404 if not found).
       - Call `await runner.get_order_timeline(state_id=state_id, status=status, stage=stage, limit=limit, offset=offset)`.
       - Catch `StateNotFoundError` and raise HTTP 404.
    2. In `warehouse_sim/tests/test_backend_schemas.py`:
       - Add unit tests for `OrderTimelineStage`, `OrderTimelineItem`, and `OrderTimelineResponse` serialization and default values.
    3. In `warehouse_sim/tests/test_api_routes.py`:
       - Add test `test_get_order_timeline_success`:
         - Loads `default_warehouse` profile.
         - Queries `GET /api/simulation/{profile_id}/orders/timeline`.
         - Asserts 200, checks `total_orders > 0`, checks `counts_by_stage` keys include `PLANNED`, `REPACKING`, `PICKING`, `SHIPPED`, `BLOCKED`.
         - Asserts each order in `orders` has valid `pio_number`, `lifecycle_stage`, `stages` list with continuous timestamps.
       - Add test `test_get_order_timeline_stage_filter`:
         - Queries with `?stage=PLANNED`.
         - Asserts all returned orders have `lifecycle_stage == "PLANNED"`.
         - Asserts `filtered_orders_count <= total_orders`.
       - Add test `test_get_order_timeline_pagination`:
         - Queries with `?limit=2&offset=0` and `?limit=2&offset=2`.
         - Asserts correct page lengths and non-overlapping PIO IDs.
       - Add test `test_get_order_timeline_unknown_profile`:
         - Queries unknown profile, asserts HTTP 404.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_api_routes.py warehouse_sim/tests/test_backend_schemas.py -k "order_timeline or timeline" -v
  </verify>
  <done>
    All timeline tests in `test_api_routes.py` and `test_backend_schemas.py` pass; `GET /api/simulation/{profile_id}/orders/timeline` delivers continuous order spans, filtering, and pagination.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `GET /api/simulation/{profile_id}/orders/timeline` returns all PIOs with continuous stage spans (`Planned -> Repacking/Stock Prep -> Picking -> Shipped/Blocked`).
- [ ] Order summaries include only essential fields without payload bloat.
- [ ] Stage filtering (`?stage=...`) and status filtering (`?status=...`) work accurately.
- [ ] Pagination (`limit` and `offset`) functions cleanly.
- [ ] Single-pass batch querying runs without N+1 queries.
- [ ] Targeted tests in `test_api_routes.py` and `test_backend_schemas.py` pass.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in API route tests
