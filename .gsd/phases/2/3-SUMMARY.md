---
phase: 2
plan: 3
completed_at: 2026-11-19T18:44:00+01:00
duration_minutes: 7
---

# Summary: Plan 2.3 — FastAPI Schemas, `ProfileRunner` WS Broadcasts & REST Endpoints

## Results
- 3 tasks completed (`bac1386`, `a1eff98`, `8f0ef6b`)
- All task verifications, smoke checks, and combined regression tests passed (`73/73` across `test_backend_schemas.py`, `test_api_routes.py`, and `test_api_websocket.py`)

## Tasks Completed
| Task | Description | Commit | Status |
|------|-------------|--------|--------|
| 1 | Add Pydantic v2 PIO config & exact-order schemas and backward-compatibly extend `GenerateOrdersRequest` | `bac1386` | ✅ |
| 2 | Add `ProfileRunner` PIO config methods and paused-client WebSocket broadcast on order/config updates | `a1eff98` | ✅ |
| 3 | Add `GET`/`PUT /orders/config` endpoints and update `POST /orders/generate` with 422 domain error mapping | `8f0ef6b` | ✅ |

## Deviations Applied
- [Rule 1 - Bug / Contract Alignment] Updated `test_ws_corridor_lane_telemetry_and_high_speed_toggle` and `test_ws_high_throughput_warehouse_lane_telemetry` in `warehouse_sim/tests/test_api_websocket.py` to receive and assert the `WarehouseSnapshotPayload` broadcast emitted when `POST /api/simulation/{profile_id}/orders/generate` runs while a `LIVE` WebSocket session is connected. Previously, `ProfileRunner.trigger_pio_batch()` did not call `broadcast_snapshot()`, so those two tests left the newly-pushed `orders/generate` frame unread in the WebSocket buffer before reading responses to subsequent `step` and `set_speed` commands.

## Files Changed
- `warehouse_sim/backend/schemas.py` — Added `ExactOrderLineSchema`, `ExactOrderSpecSchema` (with `to_core_spec()` and `from_core_spec()` preserving `simultaneous_items_picked`), `AvailableCatalogItemSchema`, `TargetCubatureSummarySchema`, `PIOConfigResponse` (with `from_dto()`), and `UpdatePIOConfigRequest`; backward-compatibly extended `GenerateOrdersRequest` (`count: Optional[int] = Field(default=5, ge=1)`, `mode`, `strategy_name`, distributions, lead/slack timing, and `exact_orders`); re-exported `PIOConfigSnapshot`, `AvailableCatalogItemDTO`, `TargetCubatureSummaryDTO`, and all new schemas in `__all__`.
- `warehouse_sim/backend/runtime.py` — Added `ProfileRunner.get_pio_config()` and `ProfileRunner.update_pio_config()`, extended `ProfileRunner.trigger_pio_batch()` with all Phase 2 statistical/exact arguments, and added `await self.broadcast_snapshot(snapshot)` under `self.lock` on both `update_pio_config()` and `trigger_pio_batch()`.
- `warehouse_sim/backend/routes.py` — Registered `GET /api/simulation/{profile_id}/orders/config` and `PUT /api/simulation/{profile_id}/orders/config`, updated `POST /api/simulation/{profile_id}/orders/generate` to forward all extended fields, and mapped `(StateNotFoundError, ProfileNotFoundError) -> 404` before `(UnknownPIOStrategyError, IncompatibleCubatureError, CubatureOverflowError, ConfigValidationError, ValueError, DomainError) -> 422`.
- `warehouse_sim/tests/test_api_websocket.py` — Consumed and validated the pushed `LIVE` snapshot frame emitted after `POST /orders/generate` in the two active-WS lane telemetry tests.

## Verification
- `PYTHONPATH=. /home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_backend_schemas.py -v`: ✅ Passed (`45 passed in 0.57s`)
- Schema smoke check (`ExactOrderSpecSchema`, `PIOConfigResponse.from_dto`, `UpdatePIOConfigRequest` null/empty-wave validation, `GenerateOrdersRequest` mode/exact rules): ✅ Passed (`ALL_SCHEMA_CHECKS_OK`)
- `PYTHONPATH=. /home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_api_websocket.py -v`: ✅ Passed (`9 passed in 15.80s`)
- `ProfileRunner` async smoke check (`get_pio_config`, `update_pio_config`, `trigger_pio_batch` with paused `ClientSession` broadcast count verification): ✅ Passed (`RUNNER_METHODS_OK PIO-000599 0.0`)
- `PYTHONPATH=. /home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_api_routes.py -v`: ✅ Passed (`19 passed in 29.51s`)
- FastAPI `TestClient` HTTP smoke check (`GET`/`PUT /orders/config`, `POST /orders/generate` exact + statistical overrides, `404` on unknown profile / `StateNotFoundError`, `422` on `UnknownPIOStrategyError` / `ConfigValidationError` / invalid SKU): ✅ Passed (`ALL_HTTP_ENDPOINT_CHECKS_OK`)
- Combined final regression (`PYTHONPATH=. /home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_backend_schemas.py warehouse_sim/tests/test_api_routes.py warehouse_sim/tests/test_api_websocket.py -v`): ✅ Passed (`73 passed in 44.05s`)

## Deferred
- Full Phase 2 backend schema unit tests and FastAPI `TestClient` REST/paused-WS integration tests remain scoped to Plan 2.4 (`warehouse_sim/tests/test_backend_schemas.py`, `test_api_routes.py`, `test_api_websocket.py`).
