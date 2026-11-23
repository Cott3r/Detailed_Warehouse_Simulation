---
phase: 5
plan: 2
completed_at: 2026-11-23T13:02:12+01:00
duration_minutes: 6
---

# Summary: Plan 5.2 — Service Facade, FastAPI Contracts & Integration Verification

## Results
- `3/3` tasks completed cleanly and committed atomically using explicit file paths.
- Combined verification across `test_backend_schemas.py`, `test_sim_service_pio_config.py`, and `test_api_pio_orders.py` passed (`120 passed` in `25.92s`).
- Pre-existing modified SQLite shared-memory/WAL files (`warehouse_sim/src/data/warehouse_sim.db-shm`, `warehouse_sim/src/data/warehouse_sim.db-wal`) were left untouched.

## Tasks Completed
| Task | Description | Commit | Status |
|------|-------------|--------|--------|
| 1 | Wire concurrency/stagger options and PIO config timing metadata across service, runner, schemas, and routes | `4a8202e` | ✅ |
| 2 | Add schema validation, SimulationManager, and SCPScheduler dispatch tests | `169242d` | ✅ |
| 3 | Add FastAPI endpoint, timeline, and WebSocket tests for staggered manual batches | `e78421f` | ✅ |

## Deviations Applied
None — executed as planned.

## Files Changed
- `warehouse_sim/src/services/sim_service.py` — Extended `PIOConfigSnapshot` with optional `picking_station_count`, `fastest_picking_case_time_s`, and `picking_reserve_to_station_transit_s` (defaulting to `None` and populated in `SimulationManager.get_pio_config()`), appended optional `max_concurrent_orders` and `stagger_gap_s` to `SimulationManager.trigger_pio_batch(...)`, validated them via `validate_concurrency_schedule_args` before building overrides, and forwarded them to both `generate_exact_orders` and `generate_and_persist`.
- `warehouse_sim/backend/schemas.py` — Imported `math`, added optional `picking_station_count`, `fastest_picking_case_time_s`, and `picking_reserve_to_station_transit_s` to `PIOConfigResponse` and `PIOConfigResponse.from_dto(...)`, and extended `GenerateOrdersRequest` with `max_concurrent_orders` (`ge=1`), `stagger_gap_s` (`ge=0.0`), and `validate_generation_mode` guards rejecting non-finite `stagger_gap_s` or `stagger_gap_s > 0` without `max_concurrent_orders`.
- `warehouse_sim/backend/runtime.py` — Extended `ProfileRunner.trigger_pio_batch(...)` with optional `max_concurrent_orders` and `stagger_gap_s` forwarded to `self.manager.trigger_pio_batch(...)`.
- `warehouse_sim/backend/routes.py` — Forwarded `payload.max_concurrent_orders` and `payload.stagger_gap_s` from `POST /api/simulation/{profile_id}/orders/generate` to `runner.trigger_pio_batch(...)`.
- `warehouse_sim/tests/test_backend_schemas.py` — Extended `TestPIOConfigSchemas` and `TestExtendedGenerateOrdersRequest` with timing/station metadata round-trip tests, default/valid concurrency & stagger cases, and parametrized rejection of invalid inputs (`0`, `-2`, `-0.1`, `nan`, `inf`, missing `max_concurrent_orders`).
- `warehouse_sim/tests/test_sim_service_pio_config.py` — Verified `get_pio_config()` timing/station metadata (`2`, `8.0`, `20.0`), added `test_trigger_pio_batch_staggered_statistical_and_exact_with_scheduler_progression` verifying real `SCPScheduler` step progression at `t = 40.0` and `t = 90.0` against pinned vs. staggered `planned_start_time` values, and added `test_trigger_pio_batch_staggered_statistical_prng_invariance_and_validation`.
- `warehouse_sim/tests/test_api_pio_orders.py` — Verified `GET /orders/config` timing/station fields, added `test_post_orders_generate_staggered_statistical_and_exact_endpoints` verifying staggered statistical and exact/pinned REST payloads, `/orders/timeline` parity, HTTP 422 rejections, and paused WebSocket broadcast immediately following staggered `POST /orders/generate`.

## Verification
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_backend_schemas.py warehouse_sim/tests/test_sim_service_pio_config.py warehouse_sim/tests/test_api_pio_orders.py -v` (Task 1): ✅ Passed (`107` passed in `22.50s`)
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_backend_schemas.py warehouse_sim/tests/test_sim_service_pio_config.py -v` (Task 2): ✅ Passed (`109` passed in `14.62s`)
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_api_pio_orders.py -v` (Task 3): ✅ Passed (`11` passed in `11.72s`)
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_backend_schemas.py warehouse_sim/tests/test_sim_service_pio_config.py warehouse_sim/tests/test_api_pio_orders.py -v` (Final combined): ✅ Passed (`120` passed in `25.92s`)

## Must-Haves Confirmed
- [x] `GenerateOrdersRequest`, `ProfileRunner`, `SimulationManager`, and `POST /orders/generate` forward and validate `max_concurrent_orders` and `stagger_gap_s` across both `statistical` and `exact` modes.
- [x] `PIOConfigSnapshot` and `PIOConfigResponse` expose optional `picking_station_count`, `fastest_picking_case_time_s`, and `picking_reserve_to_station_transit_s` populated from the active warehouse config.
- [x] Real `SCPScheduler` progression honors staggered `planned_start_time` values when stepping the simulation.
- [x] All tests in `test_backend_schemas.py`, `test_sim_service_pio_config.py`, and `test_api_pio_orders.py` pass.
