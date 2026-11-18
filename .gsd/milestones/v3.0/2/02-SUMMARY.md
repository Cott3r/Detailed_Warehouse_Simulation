# Plan 2.02: Dedicated Zone Detail REST API & Uncapped Schemas Summary

## Objective
Implement dedicated Zone Detail wire schemas and the `GET /api/simulation/{profile_id}/zones/{zone_id}` REST endpoint across `sim_service.py`, `runtime.py`, and `routes.py`, returning uncapped entities (all SKUs, Pallets, Trays, Workers, Robots, Stations, and Corridor Queues) for all 5 warehouse zones in both live and historical replay modes, isolating heavy inventory listings from 20–30 Hz WebSocket frames.

## Tasks Completed

| Task | Name | Commit | Status |
|------|------|--------|--------|
| 1 | Define ZoneDetailResponse schemas and implement uncapped get_zone_detail in SimulationManager and ProfileRunner | `efd8a83` | Complete |
| 2 | Implement GET /api/simulation/{profile_id}/zones/{zone_id} REST route and integration tests | `992367d` | Complete |

## Key Changes
1. **Pydantic Schemas (`backend/schemas.py`)**:
   - Defined `ZoneStationDetail`: Detailed per-station state containing `station_id`, `station_code`, `station_type` (`REPACKING`/`PICKING`), `operator_type` (`ROBOT`/`WORKER`), visual `status`, `is_busy`, active order metadata (`active_order_id`, `active_order_number`, `order_type`, `order_details`), `current_lu_id`/`current_lu_barcode`, progress tracking (`progress_completed`, `progress_total`, `progress_pct`), `processing_time_per_unit_s`, and `staging_countdown_s`.
   - Defined `ZoneQueueSummary`: Summarizes corridor queue status with `corridor_id`, `direction`, `queued_count`, `active_transit_count`, `flow_rate_lus_per_min`, and `queued_lus`.
   - Defined `ZoneDetailResponse`: Complete zone payload containing `profile_id`, `state_id`, `sim_time`, `sim_time_formatted`, `zone_id`, `zone_name`, `metrics`, `sku_breakdown`, `stationary_lus` (UNCAPPED), `total_lus_count`, `stations`, `inbound_queues`, `outbound_queues`, and `extra`.
   - Re-exported new models and `StationVisualStatus` in `warehouse_sim/backend/schemas.py` and `__all__`.

2. **Uncapped Movement Log Query & Service Method (`recorder.py`, `sim_service.py`)**:
   - Added `MovementRecorder.get_active_movement_logs(uow, state_id, sim_time)` extracting deduplicated active `MovementLog` rows at timestamp `sim_time` without truncation.
   - Added `SimulationManager.get_zone_detail(self, zone_id, state_id, sim_time) -> ZoneDetailResponse`:
     - Canonicalized zone ID aliases: `high_bay`, `high_bay_reserve`, `zone_1`, `high-bay` -> `ZONE_1_HIGH_BAY`; `repacking`, `repacking_stations`, `zone_2`, `repacking-stations` -> `ZONE_2_REPACKING`; `scp_reserve`, `picking_reserve`, `reserve`, `zone_3` -> `ZONE_3_SCP_RESERVE`; `picking`, `picking_stations`, `zone_4`, `picking-stations` -> `ZONE_4_PICKING`; `shipping`, `shipping_buffer`, `zone_5`, `shipping-buffer` -> `ZONE_5_SHIPPING_BUFFER`. Raises `ValueError` for invalid IDs.
     - Supports live state and point-in-time historical reconstruction via `sim_time`.
     - Zone 1: Uncapped stationary pallets (all 140 pallets in default warehouse, no 100-item cap), complete catalog SKU breakdown, metrics, and Corridor A outbound queue.
     - Zone 2: All 3 repacking stations (2 robots + 1 worker), operator types, visual status, active RPO details, inbound Corridor A forward queue, and outbound Corridor B + Corridor A return queues.
     - Zone 3: Uncapped stationary trays (all 145 trays in default warehouse, no 100-item cap), SKU tray counts, hours of supply, target hours of supply, health level, inbound Corridor B queue, and outbound Corridor C queue.
     - Zone 4: All 2 picking stations (2 robots), visual status, active PIO progress, inbound Corridor C queue, and outbound Corridor D queue.
     - Zone 5: Uncapped outbound pallets, on-time percentage, on-time count, late count, total cases shipped, and inbound Corridor D queue.

3. **Runtime Async Delegation (`backend/runtime.py`)**:
   - Added `ProfileRunner.get_zone_detail(self, zone_id, sim_time, state_id) -> ZoneDetailResponse` delegating thread-safely via `asyncio.to_thread`.

4. **REST API Endpoint & Integration Tests (`backend/routes.py`, `tests/test_api_routes.py`)**:
   - Implemented `GET /api/simulation/{profile_id}/zones/{zone_id}`:
     - Validates `sim_time >= 0.0` (raises HTTP 422 if negative).
     - Returns HTTP 404 for missing runner/profile or unknown zone IDs.
     - Handles `StateNotFoundError` with HTTP 404.
   - Added integration test suite:
     - `test_get_zone_detail_all_five_zones`: verifies uncapped LUs, stations, queues, and metrics across all 5 zones.
     - `test_get_zone_detail_aliases`: verifies friendly aliases (`high_bay`, `repacking`, `scp_reserve`, `picking`, `shipping`) resolve to canonical zone IDs.
     - `test_get_zone_detail_unknown_zone`: verifies HTTP 404 for invalid zone and profile IDs.
     - `test_get_zone_detail_replay_sim_time`: verifies point-in-time historical replay and 422 validation for negative timestamps.

## Must-Haves Verification

| Must-Have | Verified | Proof |
|-----------|----------|-------|
| `GET /api/simulation/{profile_id}/zones/{zone_id}` returns uncapped zone details for all 5 zones | YES | `test_get_zone_detail_all_five_zones` PASS (all 5 zones return HTTP 200 with populated details) |
| Zone detail payloads return complete stationary loading unit lists without the 100-item WebSocket cap | YES | Verified on Zone 1 (140 pallets returned) and Zone 3 (145 trays returned), matching database active logs without `[:100]` truncation |
| Zone aliases map cleanly to canonical zone IDs | YES | `test_get_zone_detail_aliases` PASS |
| Historical point-in-time zone state reconstruction is supported via optional `sim_time` query parameter | YES | `test_get_zone_detail_replay_sim_time` PASS (sim_time=0.0 returns T=0.0 state) |
| Invalid zone_id or profile_id requests return HTTP 404 with informative detail | YES | `test_get_zone_detail_unknown_zone` PASS (HTTP 404 with informative message) |

## Empirical Verification Output
```bash
warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_backend_schemas.py warehouse_sim/tests/test_api_routes.py -q
54 passed, 5 warnings in 12.48s
```

## Deviations
- In `warehouse_sim/tests/test_api_routes.py`, the station count assertion for Zone 2 tests `len(robot_stations) == 2` and `len(worker_stations) == 1` matching `default_warehouse.yaml` (`repacking_robot.count == 2`, `repacking_worker.count == 1`, total 3 stations) instead of the plan text's typographical mention of "1 robot + 2 workers". Total station count remains 3.
