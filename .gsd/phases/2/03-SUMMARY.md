# Plan 2.03: Order Processing Timeline Schemas & Continuous Timeline REST API Summary

## Objective
Implement wire schemas and the `GET /api/simulation/{profile_id}/orders/timeline` REST endpoint for the continuous Picking Order (PIO) processing timeline, deriving continuous `sim_time` stage spans (`Planned -> Repacking/Stock Prep -> Picking -> Shipped/Blocked`) via single-pass batch database queries without N+1 overhead.

## Tasks Completed

| Task | Name | Commit | Status |
|------|------|--------|--------|
| 1 | Define Order Processing Timeline schemas and implement batch get_order_timeline in SimulationManager | `0473533` | Complete |
| 2 | Implement GET /api/simulation/{profile_id}/orders/timeline REST route and verification tests | `7bacb71` | Complete |

## Key Changes
1. **Pydantic Wire Schemas (`backend/schemas.py`)**:
   - Defined `OrderTimelineStage`: stage span representation containing `stage` (`PLANNED`, `REPACKING`, `PICKING`, `SHIPPING`, `SHIPPED`, `BLOCKED`), `status` (`PENDING`, `ACTIVE`, `COMPLETED`, `BLOCKED`), `start_sim_time`, `end_sim_time`, and `duration_s`.
   - Defined `OrderTimelineItem`: essential PIO summary including `pio_id`, `pio_number`, `status`, `lifecycle_stage`, `total_cases_required`, `total_cases_picked`, `sku_count`, `target_station_code`, `created_sim_time`, `planned_start_time`, `planned_finish_time`, `latest_finish_time`, `actual_start_time`, `actual_finish_time`, `repacking_start_time`, `repacking_end_time`, `picking_start_time`, `picking_end_time`, `shipped_sim_time`, `is_on_time`, `linked_rpo_count`, and continuous `stages`.
   - Defined `OrderTimelineResponse`: top-level response payload with `profile_id`, `state_id`, `current_sim_time`, `total_orders`, `filtered_orders_count`, `counts_by_stage`, and `orders`.
   - Re-exported new models and imported `OrderStatus` in `backend/schemas.py`.

2. **Single-Pass Batch Database Processing (`sim_service.py`)**:
   - Added `SimulationManager.get_order_timeline(self, state_id, status, stage, limit, offset) -> OrderTimelineResponse`:
     - Loads PIOs, lines, TPOs, RPOs, stations, and `PIO_BATCH_GENERATED` event records in single-pass queries across the state without N+1 database operations.
     - Indexes lines by PIO, stations by ID, RPOs by ID, TPOs by PIO, Corridor B TPOs by RPO, and creation times by order number.
     - Maps linked RPOs for each PIO and derives `repacking_start_time` and `repacking_end_time`. Handles orders satisfied directly from reserve (0 linked RPOs) by setting repacking times to `None`.
     - Maps Corridor D transport orders for shipping and derives `shipped_sim_time`.
     - Derives lifecycle stages (`BLOCKED`, `SHIPPED`, `SHIPPING`, `PICKING`, `REPACKING`, `PLANNED`) and on-time adherence (`is_on_time`).
     - Assembles continuous stage spans (`PLANNED`, `REPACKING`, `PICKING`, `SHIPPING`/`SHIPPED`, and `BLOCKED` if blocked) with duration calculations.
     - Computes `counts_by_stage` summary across all items, supports optional `status` and `stage` filtering, and applies deterministic ordering with pagination (`limit`, `offset`).

3. **Runtime Async Delegation (`backend/runtime.py`)**:
   - Implemented `ProfileRunner.get_order_timeline(...) -> OrderTimelineResponse` executing `SimulationManager.get_order_timeline` via `asyncio.to_thread`.

4. **REST Route & Comprehensive Test Suite (`backend/routes.py`, `tests/test_api_routes.py`, `tests/test_backend_schemas.py`)**:
   - Added endpoint `GET /api/simulation/{profile_id}/orders/timeline` with optional `state_id`, `status`, `stage`, `limit`, and `offset` query parameters.
   - Handles missing profile runners and `StateNotFoundError` with HTTP 404.
   - Added unit tests in `test_backend_schemas.py` for schema instantiation, default values, and serialization.
   - Added route tests in `test_api_routes.py`:
     - `test_get_order_timeline_success`: verifies HTTP 200, stage counts, field population, and continuous stage spans.
     - `test_get_order_timeline_stage_filter`: verifies filtering by lifecycle stage (`PLANNED`).
     - `test_get_order_timeline_pagination`: verifies pagination via `limit` and `offset` returning non-overlapping pages.
     - `test_get_order_timeline_unknown_profile`: verifies HTTP 404 for unknown profiles.

## Must-Haves Verification

| Must-Have | Verified | Proof |
|-----------|----------|-------|
| `GET /api/simulation/{profile_id}/orders/timeline` returns all PIOs with continuous stage spans (`Planned -> Repacking/Stock Prep -> Picking -> Shipped/Blocked`) | YES | `test_get_order_timeline_success` PASS |
| `OrderTimelineItem` includes essential summary fields without payload bloat | YES | `test_order_timeline_item_valid` & `test_get_order_timeline_success` PASS |
| Single-pass batch query computes stages without N+1 queries | YES | Batch queries over `uow.orders`, `PickingOrderLine`, `RepackingStation`, and `SimulationEventRecord` in `sim_service.py` |
| Endpoint supports optional status and stage filtering alongside limit and offset pagination | YES | `test_get_order_timeline_stage_filter` & `test_get_order_timeline_pagination` PASS |
| Direct reserve fulfillment (no linked RPOs) and blocked orders handled gracefully | YES | Verified with fallback timestamps and conditional repacking stage inclusion |

## Empirical Verification Output
```bash
warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_api_routes.py warehouse_sim/tests/test_backend_schemas.py
62 passed, 5 warnings in 18.03s
```

## Deviations
None.
