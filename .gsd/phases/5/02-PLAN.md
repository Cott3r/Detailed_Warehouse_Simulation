---
phase: 5
plan: 2
wave: 2
depends_on: ["01"]
files_modified:
  - warehouse_sim/src/services/sim_service.py
  - warehouse_sim/backend/schemas.py
  - warehouse_sim/backend/runtime.py
  - warehouse_sim/backend/routes.py
  - warehouse_sim/tests/test_backend_schemas.py
  - warehouse_sim/tests/test_sim_service_pio_config.py
  - warehouse_sim/tests/test_api_pio_orders.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "`GenerateOrdersRequest`, `ProfileRunner.trigger_pio_batch`, `SimulationManager.trigger_pio_batch`, and `POST /api/simulation/{profile_id}/orders/generate` accept optional `max_concurrent_orders` (`>= 1`) and `stagger_gap_s` (`>= 0.0`) and forward them to `PickingOrderGenerator` in both `statistical` and `exact` modes while rejecting invalid payloads (`max_concurrent_orders < 1`, negative/non-finite `stagger_gap_s`, or `stagger_gap_s > 0` without `max_concurrent_orders`) with HTTP 422 / `ValueError`."
    - "`PIOConfigSnapshot` and `PIOConfigResponse` expose optional `picking_station_count`, `fastest_picking_case_time_s`, and `picking_reserve_to_station_transit_s` (populated in `SimulationManager.get_pio_config()`, defaulting to `None` for existing DTO/schema constructor compatibility) so the frontend live schedule preview and physical-station hint have exact profile parameters."
    - "Stepping the real `SimulationManager` / `SCPScheduler` dispatches staggered PIOs to physical picking stations only after each PIO's staggered `planned_start_time` is reached, and FastAPI `POST /orders/generate` broadcasts refreshed WebSocket snapshots immediately."
  artifacts:
    - "warehouse_sim/src/services/sim_service.py updated with `max_concurrent_orders`/`stagger_gap_s` forwarding on `trigger_pio_batch` and timing/station fields on `PIOConfigSnapshot` & `get_pio_config`."
    - "warehouse_sim/backend/schemas.py, warehouse_sim/backend/runtime.py, and warehouse_sim/backend/routes.py updated with schema validation, DTO mapping, and route/runner forwarding."
    - "warehouse_sim/tests/test_backend_schemas.py, warehouse_sim/tests/test_sim_service_pio_config.py, and warehouse_sim/tests/test_api_pio_orders.py extended with schema, service, SCPScheduler execution, and FastAPI/WebSocket tests."
---

# Plan 5.2: Service Facade, FastAPI Contracts & Integration Verification

## Objective
Wire `max_concurrent_orders` and `stagger_gap_s` through `SimulationManager.trigger_pio_batch`, Pydantic schemas (`GenerateOrdersRequest`), `ProfileRunner`, and `POST /api/simulation/{profile_id}/orders/generate`, expose physical picking station count and duration timing parameters on `PIOConfigSnapshot` / `PIOConfigResponse`, and verify end-to-end scheduling and `SCPScheduler` dispatch behavior across schema, service, and API integration tests.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/DECISIONS.md`
- `.gsd/phases/5/RESEARCH.md`
- `warehouse_sim/src/services/sim_service.py`
- `warehouse_sim/backend/schemas.py`
- `warehouse_sim/backend/runtime.py`
- `warehouse_sim/backend/routes.py`
- `warehouse_sim/tests/test_backend_schemas.py`
- `warehouse_sim/tests/test_sim_service_pio_config.py`
- `warehouse_sim/tests/test_api_pio_orders.py`

## Tasks

<task type="auto">
  <name>Wire concurrency/stagger options and PIO config timing metadata across service, runner, schemas, and routes</name>
  <files>
    warehouse_sim/src/services/sim_service.py
    warehouse_sim/backend/schemas.py
    warehouse_sim/backend/runtime.py
    warehouse_sim/backend/routes.py
  </files>
  <action>
    Update the service layer, DTOs/schemas, async runner, and REST endpoint with zero breaking changes to existing positional/keyword callers.

    Steps:
    1. In `warehouse_sim/src/services/sim_service.py`:
       - Extend `PIOConfigSnapshot` (lines 223-232) with optional fields defaulting to `None`:
         - `picking_station_count: Optional[int] = None`
         - `fastest_picking_case_time_s: Optional[float] = None`
         - `picking_reserve_to_station_transit_s: Optional[float] = None`
       - In `SimulationManager.get_pio_config()` (lines 1166-1176), populate those three fields from `self._config.stations.picking_robot.count`, `self._config.stations.picking_robot.time_per_case_s`, and `self._config.transport.picking_reserve_to_picking_s`.
       - Extend `SimulationManager.trigger_pio_batch(...)` (line 1332) by appending optional keyword arguments at the end of the signature:
         - `max_concurrent_orders: Optional[int] = None`
         - `stagger_gap_s: Optional[float] = None`
       - Validate `max_concurrent_orders` and `stagger_gap_s` cleanly inside `trigger_pio_batch` (importing and calling `validate_concurrency_schedule_args` from `warehouse_sim.src.generators.pio_generator` before building overrides) so direct Python callers get immediate `ValueError` on invalid inputs (`< 1`, `< 0.0`, non-finite, or `stagger_gap_s > 0` without `max_concurrent_orders`).
       - Forward `max_concurrent_orders=max_concurrent_orders, stagger_gap_s=stagger_gap_s` to both `generator.generate_exact_orders(...)` and `generator.generate_and_persist(...)`.
    2. In `warehouse_sim/backend/schemas.py`:
       - Ensure `math` is imported.
       - Extend `PIOConfigResponse` (lines 166-196) with optional fields defaulting to `None`:
         - `picking_station_count: Optional[int] = None`
         - `fastest_picking_case_time_s: Optional[float] = None`
         - `picking_reserve_to_station_transit_s: Optional[float] = None`
       - Update `PIOConfigResponse.from_dto(...)` (lines 198-256) to copy `picking_station_count=dto.picking_station_count`, `fastest_picking_case_time_s=dto.fastest_picking_case_time_s`, and `picking_reserve_to_station_transit_s=dto.picking_reserve_to_station_transit_s`.
       - Extend `GenerateOrdersRequest` (lines 301-327) with:
         - `max_concurrent_orders: Optional[int] = Field(default=None, ge=1)`
         - `stagger_gap_s: Optional[float] = Field(default=None, ge=0.0)`
       - In `GenerateOrdersRequest.validate_generation_mode`:
         - Reject `self.stagger_gap_s is not None and not math.isfinite(self.stagger_gap_s)` with `ValueError`.
         - Reject `self.stagger_gap_s is not None and self.stagger_gap_s > 0.0 and self.max_concurrent_orders is None` with `ValueError("stagger_gap_s > 0 requires max_concurrent_orders to be specified.")`.
         - Note: allow `stagger_gap_s=0.0` or `None` when `max_concurrent_orders` is `None` for caller tolerance.
    3. In `warehouse_sim/backend/runtime.py`:
       - Extend `ProfileRunner.trigger_pio_batch(...)` (lines 543-578) with `max_concurrent_orders: Optional[int] = None` and `stagger_gap_s: Optional[float] = None`, forwarding both to `self.manager.trigger_pio_batch(...)` inside `asyncio.to_thread`.
    4. In `warehouse_sim/backend/routes.py`:
       - Update `generate_orders(...)` (lines 292-304) to forward `max_concurrent_orders=payload.max_concurrent_orders` and `stagger_gap_s=payload.stagger_gap_s` to `runner.trigger_pio_batch(...)`.

    AVOID: Putting `max_concurrent_orders` or `stagger_gap_s` before existing parameters in `trigger_pio_batch` — existing tests invoke `trigger_pio_batch(2, 2.0, 2, 1.0)` positionally!
    AVOID: Making `picking_station_count`, `fastest_picking_case_time_s`, or `picking_reserve_to_station_transit_s` required on `PIOConfigSnapshot` or `PIOConfigResponse`, because existing schema tests instantiate `PIOConfigSnapshot(...)` without those fields.
    USE: Existing exception-to-422 mapping in `routes.py` (`ValueError` -> HTTP 422).
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_backend_schemas.py warehouse_sim/tests/test_sim_service_pio_config.py warehouse_sim/tests/test_api_pio_orders.py -v
  </verify>
  <done>
    Existing schema, service, and API PIO tests pass without regression and new fields/parameters are wired cleanly end-to-end.
  </done>
</task>

<task type="auto">
  <name>Add schema validation, SimulationManager, and SCPScheduler dispatch tests</name>
  <files>
    warehouse_sim/tests/test_backend_schemas.py
    warehouse_sim/tests/test_sim_service_pio_config.py
  </files>
  <action>
    Add thorough schema and service-level tests (including real `SCPScheduler` simulation stepping) in `test_backend_schemas.py` and `test_sim_service_pio_config.py`.

    Steps:
    1. In `warehouse_sim/tests/test_backend_schemas.py`:
       - Extend `TestExtendedGenerateOrdersRequest`:
         - Assert empty `{}` and legacy payloads default `max_concurrent_orders is None` and `stagger_gap_s is None`.
         - Test valid statistical + exact payloads with `max_concurrent_orders=2, stagger_gap_s=15.0` and `max_concurrent_orders=1, stagger_gap_s=0.0` (and `stagger_gap_s=0.0` with `max_concurrent_orders=None`).
         - Parametrize invalid cases: `{"max_concurrent_orders": 0}`, `{"max_concurrent_orders": -2}`, `{"stagger_gap_s": -0.1}`, `{"stagger_gap_s": float("nan")}`, `{"stagger_gap_s": float("inf")}`, `{"stagger_gap_s": 10.0}` (missing `max_concurrent_orders`).
       - Extend `TestPIOConfigSchemas` (`test_pio_config_response_json_round_trip_and_from_dto` or add companion test): verify `picking_station_count`, `fastest_picking_case_time_s`, and `picking_reserve_to_station_transit_s` round-trip through JSON when populated and default to `None` when omitted.
    2. In `warehouse_sim/tests/test_sim_service_pio_config.py`:
       - Verify `loaded_manager.get_pio_config()` returns `picking_station_count == 2`, `fastest_picking_case_time_s == pytest.approx(8.0)`, and `picking_reserve_to_station_transit_s == pytest.approx(20.0)` for `default_warehouse`.
       - Add `test_trigger_pio_batch_staggered_statistical_and_exact_with_scheduler_progression`:
         - Disable automatic waves (`update_pio_config(auto_generate_pios=False)`).
         - Generate an exact batch with `max_concurrent_orders=1`, `stagger_gap_s=20.0`, `planned_start_lead_time_s=30.0`, consisting of 2 unpinned orders (`SKU-1001`: 2 cases each -> duration `2*8 + 20 = 36s`) plus 1 pinned order (`planned_start_lead_time_s=5.0`).
         - Assert timestamps:
           - Pinned order starts at `5.0`, finishes at `5.0 + duration`, did not shift unpinned orders.
           - Unpinned #1 starts at `30.0`, finishes at `66.0`.
           - Unpinned #2 starts at `round(66.0 + 20.0, 6) = 86.0`, finishes at `122.0`.
         - Step simulation cleanly to `t = 40.0` (`loaded_manager.step(40.0)`) and query `PickingOrder` statuses from DB: assert pinned order (`planned_start=5.0`) and Unpinned #1 (`planned_start=30.0`) have progressed past `PLANNED`/`RELEASED` into picking/shipping (`actual_start_time is not None`), while Unpinned #2 (`planned_start=86.0`) has NOT started picking yet (`actual_start_time is None`) — proving `SCPScheduler` honors staggered `planned_start_time` naturally!
         - Step past `t = 90.0` and verify Unpinned #2 begins picking once `sim_time >= 86.0`.
       - Add statistical PRNG invariance test via `trigger_pio_batch(..., max_concurrent_orders=2, stagger_gap_s=15.0)` vs `max_concurrent_orders=None` on mirrored seeded managers, plus `ValueError` checks for invalid `max_concurrent_orders` / `stagger_gap_s`.

    AVOID: Stepping without disabling auto-wave generation first when asserting exact PIO counts and order progression, because bootstrap `PIO_WAVE_ARRIVAL` at `t = 0.0` would generate extra orders.
    USE: `loaded_manager.update_pio_config(auto_generate_pios=False)` or isolate states cleanly.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_backend_schemas.py warehouse_sim/tests/test_sim_service_pio_config.py -v
  </verify>
  <done>
    All schema validation, `get_pio_config()` timing fields, `trigger_pio_batch()` staggered scheduling, PRNG invariance, and `SCPScheduler` step progression tests pass.
  </done>
</task>

<task type="auto">
  <name>Add FastAPI endpoint, timeline, and WebSocket tests for staggered manual batches</name>
  <files>
    warehouse_sim/tests/test_api_pio_orders.py
  </files>
  <action>
    Extend `warehouse_sim/tests/test_api_pio_orders.py` to test the full HTTP/REST and WebSocket contract for staggered manual order batches and new `GET /orders/config` timing metadata.

    Steps:
    1. In `test_get_orders_config_404_and_initial_defaults` (or a new dedicated test function): assert `data["picking_station_count"] == 2`, `data["fastest_picking_case_time_s"] == pytest.approx(8.0)`, and `data["picking_reserve_to_station_transit_s"] == pytest.approx(20.0)`.
    2. Add `test_post_orders_generate_staggered_statistical_and_exact_endpoints(client: TestClient)`:
       - Load `default_warehouse` and pause / disable auto waves (`PUT /orders/config` `{"auto_generate_pios": false}`).
       - Call `POST /api/simulation/default_warehouse/orders/generate` with `mode: "statistical"`, `count: 4`, `sku_count_distribution: "FIXED"`, `avg_items_needed: 1.0`, `cases_per_item_distribution: "FIXED"`, `avg_cases_per_item: 5.0`, `planned_start_lead_time_s: 100.0`, `staging_slack_time_s: 400.0`, `max_concurrent_orders: 2`, `stagger_gap_s: 25.0`.
       - Assert HTTP 200 and fetch `/entities/{pio}` for all 4 PIOs; verify first 2 PIOs start at `100.0`, next 2 PIOs start at `lane_finish + 25.0`, and `latest_finish_time - planned_finish_time == pytest.approx(400.0)`.
       - Also check `GET /api/simulation/default_warehouse/orders/timeline` returns all 4 orders with matching staggered timestamps (`planned_start_time`, `planned_finish_time`, `latest_finish_time`).
       - Call `POST /orders/generate` with `mode: "exact"`, `max_concurrent_orders: 1`, `stagger_gap_s: 15.0`, including 2 unpinned exact orders and 1 pinned exact order (`planned_start_lead_time_s: 20.0`); verify HTTP 200 and exact staggered vs pinned timestamps via `/entities/{pio}`.
       - Assert HTTP 422 responses for invalid payloads (`max_concurrent_orders: 0`, `stagger_gap_s: -1`, `stagger_gap_s: 10` without `max_concurrent_orders`).
    3. Verify WebSocket broadcast test (`test_ws_receives_snapshot_while_paused_on_generate_and_config_update` or a new assertion inside `test_post_orders_generate_staggered...`) confirms paused WS client immediately receives updated snapshot after staggered `POST /orders/generate`.

    AVOID: Mutating `warehouse_sim/src/data/warehouse_sim.db*` — reuse the existing `tmp_path` isolated `client` fixture in `test_api_pio_orders.py`.
    USE: `GET /api/simulation/default_warehouse/entities/{pio_number}` and `GET /api/simulation/default_warehouse/orders/timeline` to assert persisted schedule fields cleanly.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_api_pio_orders.py -v
  </verify>
  <done>
    All tests in `test_api_pio_orders.py` pass, verifying REST validation, config timing metadata, staggered statistical/exact generation, timeline payload parity, and WebSocket broadcasts.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `GenerateOrdersRequest`, `ProfileRunner`, `SimulationManager`, and `POST /orders/generate` forward and validate `max_concurrent_orders` and `stagger_gap_s` across both `statistical` and `exact` modes.
- [ ] `PIOConfigSnapshot` and `PIOConfigResponse` expose optional `picking_station_count`, `fastest_picking_case_time_s`, and `picking_reserve_to_station_transit_s` populated from the active warehouse config.
- [ ] Real `SCPScheduler` progression honors staggered `planned_start_time` values when stepping the simulation.
- [ ] All tests in `test_backend_schemas.py`, `test_sim_service_pio_config.py`, and `test_api_pio_orders.py` pass.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in backend schema, service, or API test suites
