---
phase: 2
plan: 4
wave: 3
depends_on:
  - "2"
  - "3"
files_modified:
  - warehouse_sim/tests/test_backend_schemas.py
  - warehouse_sim/tests/test_api_pio_orders.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "All new backend Pydantic schemas and GenerateOrdersRequest backward compatibility and validation edge cases are covered by unit tests."
    - "FastAPI TestClient integration tests against real SQLite verify GET/PUT /orders/config, exact_repeat & exact_queue exhaustion/reset, live interval & toggle updates, extended POST /orders/generate (statistical overrides + exact orders), rewind/restart parity, and HTTP 404/422 error responses."
    - "Connected LIVE WebSocket clients receive immediate WarehouseSnapshotPayload broadcasts while PAUSED/INITIALIZED when POST /orders/generate or PUT /orders/config executes."
  artifacts:
    - "warehouse_sim/tests/test_backend_schemas.py tests ExactOrderLineSchema, ExactOrderSpecSchema, AvailableCatalogItemSchema, TargetCubatureSummarySchema, PIOConfigResponse, UpdatePIOConfigRequest, and extended GenerateOrdersRequest"
    - "warehouse_sim/tests/test_api_pio_orders.py tests REST endpoints, SQLite persistence, error mappings (404/422), and paused WebSocket broadcasts"
  key_links:
    - "TestClient + real SQLite DB validates the complete path routes.py -> ProfileRunner -> SimulationManager -> SCPEngine -> SQLite"
---

# Plan 2.4: Backend Schema, FastAPI REST & Paused WebSocket Integration Tests

## Objective
Verify the entire Phase 2 FastAPI layer with thorough Pydantic unit tests (`test_backend_schemas.py`), real SQLite + `TestClient` REST integration tests (`test_api_pio_orders.py`), paused WebSocket broadcast verification, and regression runs across all affected existing suites.

Purpose: Empirically confirm zero regressions and full end-to-end compliance with `REQ-V5-04` and Phase 2 backend/service requirements before moving to Phase 3 UI work.
Output: Updated `warehouse_sim/tests/test_backend_schemas.py` and new `warehouse_sim/tests/test_api_pio_orders.py` passing cleanly.

## Context
Load these files for context:
- `.gsd/phases/2/RESEARCH.md`
- `warehouse_sim/backend/schemas.py`
- `warehouse_sim/backend/runtime.py`
- `warehouse_sim/backend/routes.py`
- `warehouse_sim/tests/test_backend_schemas.py`
- `warehouse_sim/tests/test_api_routes.py`
- `warehouse_sim/tests/test_api_websocket.py`

## Tasks

<task type="auto">
  <name>Add Pydantic v2 unit tests for PIO config, exact order, and extended GenerateOrdersRequest schemas</name>
  <files>
    warehouse_sim/tests/test_backend_schemas.py
  </files>
  <action>
    Update `warehouse_sim/tests/test_backend_schemas.py` to test every new schema and validation rule introduced in Plan 2.3 while keeping all existing tests intact.

    Steps:
    1. Import `ExactOrderLineSchema`, `ExactOrderSpecSchema`, `AvailableCatalogItemSchema`, `TargetCubatureSummarySchema`, `PIOConfigResponse`, `UpdatePIOConfigRequest` in `test_backend_schemas.py`.
    2. Add tests covering:
       - `ExactOrderLineSchema`: whitespace trimming on `item_number`, rejection of blank `item_number` and `cases_needed <= 0`.
       - `ExactOrderSpecSchema`: non-empty `lines`, optional `simultaneous_items_picked >= 1`, `planned_start_lead_time_s >= 0.0`, `staging_slack_time_s > 0.0`, and `to_core_spec()` / `from_core_spec()` round-trip preserving `simultaneous_items_picked`.
       - `UpdatePIOConfigRequest`: partial payloads (`{"auto_generate_pios": False}`), `model_dump(exclude_unset=True)` distinguishing omitted `auto_wave_batch_size` from explicit `auto_wave_batch_size=None`, rejection of explicit `None` on non-nullable fields (`order_arrival_interval_s=None`), rejection of empty inner waves in `exact_wave_queue`, and numeric bound checks (`order_arrival_interval_s > 0`, `staging_slack_time_s > 0`).
       - `PIOConfigResponse`: JSON serialization/deserialization round-trip including `target_cubature`, `available_items`, `exact_orders`, `exact_wave_queue`, `exact_wave_cursor`, `remaining_exact_waves`, `next_wave_sim_time`, and optional `snapshot`.
       - `GenerateOrdersRequest`: backward compatibility with empty `{}` and legacy scalar fields, valid `mode="exact"` with `exact_orders`, valid statistical overrides (`strategy_name`, distributions, lead/slack timing), rejection of `mode="exact"` with missing/empty `exact_orders`, rejection of `mode="statistical"` with `exact_orders` supplied.

    AVOID: Modifying or relaxing existing assertions in `TestGenerateOrdersRequestResponse`.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_backend_schemas.py -v
  </verify>
  <done>
    All existing and newly added schema unit tests in `test_backend_schemas.py` pass with 0 failures.
  </done>
</task>

<task type="auto">
  <name>Create FastAPI REST integration tests for GET/PUT orders/config, extended generate, rewind parity, and 422 errors</name>
  <files>
    warehouse_sim/tests/test_api_pio_orders.py
  </files>
  <action>
    Create `warehouse_sim/tests/test_api_pio_orders.py` using `TestClient` + `create_app` / `RunnerRegistry` with isolated SQLite DBs in `tmp_path` to verify every REST endpoint, live execution path, and error code.

    Steps:
    1. Test `GET /api/simulation/{profile_id}/orders/config`:
       - Unloaded profile returns 404.
       - Loaded `default_warehouse` returns 200 with all `PIOGeneratorConfig` fields, `exact_wave_cursor=0`, `remaining_exact_waves=0`, `next_wave_sim_time=180.0`, `target_cubature` (`CUB-EURO-PALLET-STD`, `1.75`, `1000.0`), and 8 sorted `available_items`.
    2. Test `PUT /api/simulation/{profile_id}/orders/config`:
       - Live interval & toggle update: change `order_arrival_interval_s=30.0` and `auto_wave_batch_size=2`; verify `next_wave_sim_time` updates to `30.0`, `snapshot` is returned with updated `hours_of_supply`, stepping `31.0s` generates exactly 2 PIOs; toggle `auto_generate_pios=False`, verify `next_wave_sim_time is None` and stepping `60.0s` generates 0 new PIOs.
       - Configure `auto_mode="exact_queue"` with 2 queued waves (`queue_exhausted_behavior="stop"`), step across wave 1 (`cursor=1`, `remaining_exact_waves=1`), then wave 2 (`cursor=2`, `remaining_exact_waves=0`, `auto_generate_pios=False`, `next_wave_sim_time is None`). Then `PUT` `auto_generate_pios=True, reset_exact_wave_cursor=True` and verify `cursor=0`, `remaining_exact_waves=2`, `next_wave_sim_time` rescheduled.
       - Configure `auto_mode="exact_repeat"` and verify stepping generates the exact configured SKU + case lines (verified via `/orders/timeline` or `/entities/{pio_number}`).
       - Rewind & restart parity via `/control`: update config after `t=0`, step forward, rewind/restart to `t=0`, verify `GET /orders/config` reflects the pre-update `GENESIS` config!
    3. Test extended `POST /api/simulation/{profile_id}/orders/generate`:
       - Legacy payload `{count, avg_items_needed, ...}` still returns 200 and generates `count` orders.
       - Statistical overrides (`mode="statistical"`, `strategy_name="abc_velocity_weighted"`, `sku_count_distribution="FIXED"`, `cases_per_item_distribution="FIXED"`, `planned_start_lead_time_s=90.0`, `staging_slack_time_s=300.0`) return 200.
       - Exact payload (`mode="exact"`, `exact_orders=[{"lines": [{"item_number": "SKU-1001", "cases_needed": 3}, {"item_number": "SKU-3002", "cases_needed": 2}], "simultaneous_items_picked": 2, "planned_start_lead_time_s": 100.0, "staging_slack_time_s": 500.0}]`) returns 200 with `generated_count == 1` (ignoring default `count=5`) and inspectable exact order lines (`SKU-1001`: 3, `SKU-3002`: 2) via `/entities/{pio_number}`.
    4. Test 404 & 422 error responses:
       - Unknown profile returns 404 on `GET`/`PUT /orders/config` and `POST /orders/generate`.
       - `PUT /orders/config` with `strategy_name="bad_strategy"` (`UnknownPIOStrategyError`), unknown SKU in `exact_orders` (`ConfigValidationError`), or `auto_mode="exact_repeat"` + empty `exact_orders` while `auto_generate_pios=True` returns HTTP 422.
       - `POST /orders/generate` with `strategy_name="bad_strategy"` (`UnknownPIOStrategyError`), `mode="exact"` + empty `exact_orders`, `mode="statistical"` + `exact_orders`, or single-case `IncompatibleCubatureError` (tested using a temporary YAML profile in a tmp `config_dir` whose `target_outbound_cubature` `max_weight_kg` is smaller than `SKU-1003`'s `20.5 kg`) returns HTTP 422.

    AVOID: Mocking `SimulationManager` or `SCPEngine` in `test_api_pio_orders.py`; run against real SQLite + `TestClient`.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_api_pio_orders.py -v
  </verify>
  <done>
    All REST endpoint, SQLite persistence, rewind parity, and 404/422 error mapping tests pass cleanly in `test_api_pio_orders.py`.
  </done>
</task>

<task type="auto">
  <name>Verify paused WebSocket snapshot broadcasts and run targeted regression suites</name>
  <files>
    warehouse_sim/tests/test_api_pio_orders.py
  </files>
  <action>
    Add WebSocket integration tests in `warehouse_sim/tests/test_api_pio_orders.py` proving paused LIVE WebSocket clients receive immediate snapshot updates on `POST /orders/generate` and `PUT /orders/config`, then execute all targeted Phase 1/2 backend & service regression test suites.

    Steps:
    1. Add `test_ws_receives_snapshot_while_paused_on_generate_and_config_update` in `warehouse_sim/tests/test_api_pio_orders.py` using `create_app(db_url=...)` + `TestClient`:
       - Load `default_warehouse`, step once (`PAUSED` status), connect via `client.websocket_connect("/ws/simulation/default_warehouse")`, consume initial snapshot (`initial_ws_snap`), and record `initial_hos = initial_ws_snap["scp_reserve_zone"]["hours_of_supply"]`.
       - Call `client.post("/api/simulation/default_warehouse/orders/generate", json={"mode": "exact", "exact_orders": [{"lines": [{"item_number": "SKU-1001", "cases_needed": 200}, {"item_number": "SKU-1002", "cases_needed": 200}], "planned_start_lead_time_s": 30.0, "staging_slack_time_s": 120.0}]})` (400 unpicked cases yields `r_pending >= 400 > r_configured == 240`, so `hours_of_supply` strictly decreases) and assert `ws.receive_json()` immediately returns a `LIVE` `WarehouseSnapshotPayload` whose `scp_reserve_zone.hours_of_supply` is strictly `< initial_hos` and matches the HTTP `POST` response `snapshot["scp_reserve_zone"]["hours_of_supply"]`.
       - Call `client.put("/api/simulation/default_warehouse/orders/config", json={"order_arrival_interval_s": 30.0, "avg_cases_per_item": 12.0})` (raising `r_configured` well above `r_pending`) and assert `ws.receive_json()` immediately returns a `LIVE` `WarehouseSnapshotPayload` whose `scp_reserve_zone.hours_of_supply` matches the HTTP `PUT` response `snapshot["scp_reserve_zone"]["hours_of_supply"]`.
    2. Run all targeted `pytest` suites (excluding the slow CLI subprocess test so verification completes quickly and reliably):
       `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_config_schema.py warehouse_sim/tests/test_pio_generator.py warehouse_sim/tests/test_simulation_engine.py warehouse_sim/tests/test_engine_rewind_determinism.py warehouse_sim/tests/test_sim_service.py warehouse_sim/tests/test_sim_service_pio_config.py warehouse_sim/tests/test_sim_service_recorder.py warehouse_sim/tests/test_backend_schemas.py warehouse_sim/tests/test_api_routes.py warehouse_sim/tests/test_api_pio_orders.py warehouse_sim/tests/test_api_websocket.py warehouse_sim/tests/test_e2e_digital_twin.py -v`

    AVOID: Polling or timing out a long-running pytest process; the targeted command above covers all core/service/API/WS/E2E suites directly.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_sim_service.py warehouse_sim/tests/test_sim_service_pio_config.py warehouse_sim/tests/test_sim_service_recorder.py warehouse_sim/tests/test_backend_schemas.py warehouse_sim/tests/test_api_routes.py warehouse_sim/tests/test_api_pio_orders.py warehouse_sim/tests/test_api_websocket.py warehouse_sim/tests/test_e2e_digital_twin.py -v
  </verify>
  <done>
    Paused WebSocket broadcast test and all 8 service/backend/API/E2E test suites pass with 0 failures and 0 skipped assertions.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] All Pydantic schemas (`ExactOrderLineSchema`, `ExactOrderSpecSchema`, `AvailableCatalogItemSchema`, `TargetCubatureSummarySchema`, `PIOConfigResponse`, `UpdatePIOConfigRequest`, extended `GenerateOrdersRequest`) are covered in `test_backend_schemas.py`.
- [ ] Real SQLite + FastAPI `TestClient` tests verify `GET`/`PUT /orders/config`, extended `POST /orders/generate`, queue exhaustion, rewind/restart config parity, 404/422 errors, and paused WebSocket broadcasts.
- [ ] Zero regressions across `test_sim_service.py`, `test_sim_service_recorder.py`, `test_backend_schemas.py`, `test_api_routes.py`, `test_api_websocket.py`, and `test_e2e_digital_twin.py`.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in tests
