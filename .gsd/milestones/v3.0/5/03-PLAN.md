---
phase: 5
plan: 03
wave: 2
depends_on:
  - "01"
files_modified:
  - warehouse_sim/tests/test_api_routes.py
  - warehouse_sim/tests/test_e2e_digital_twin.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "REST API endpoints (/state, /zones/{zone_id}, /orders/timeline) return accurate station counts, 18 SKUs, corridor lane_count (11/10), and stage spans for high_throughput_warehouse."
    - "test_e2e_digital_twin.py verifies Milestone v3.0 end-to-end flows: 50-token high-speed corridor cap, Corridor B/C lane_count/lane_index/queued_count parity between WS and REST /state, all 5 /zones/{zone_id} endpoints (live & replay), /orders/timeline progression through SHIPPED and post-rewind rollback, and TPO/RPO/STATION/PIO/LU/ZONE entity inspection."
    - "test_e2e_digital_twin.py covers high_throughput_warehouse 10,000x streaming cadence (20-35 fps, <64 KB frames) and lane_count 11/10."
  artifacts:
    - "warehouse_sim/tests/test_api_routes.py"
    - "warehouse_sim/tests/test_e2e_digital_twin.py"
  key_links:
    - "test_e2e_digital_twin.py -> recorder.py 50-token high-speed cap & CorridorTelemetry lane fields"
    - "test_e2e_digital_twin.py -> GET /entities/{id} STATION order_lineage.order_number & TPO general_info.lane_index (from Plan 5.01)"
    - "test_e2e_digital_twin.py -> GET /zones/{zone_id} & GET /orders/timeline parity across step, generate, and rewind"
---

# Plan 5.03: High-Throughput REST Parity & Full Milestone v3.0 Backend E2E Verification

## Objective
Update and expand the backend REST API and Digital Twin E2E integration suites (`test_api_routes.py` and `test_e2e_digital_twin.py`) so Milestone v3.0 features—Corridor B/C parallel lanes and queuing, `high_throughput_warehouse` configuration, all 5 uncapped `/zones/{zone_id}` detail views, `/orders/timeline` lifecycle & rewind sync, and `TPO`/`RPO`/`STATION` inspection—are verified end-to-end without stale v2.0 assertions.

## Context
Load these files for context:
- [.gsd/SPEC.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/SPEC.md)
- [.gsd/ROADMAP.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/ROADMAP.md)
- [.gsd/phases/5/RESEARCH.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/phases/5/RESEARCH.md)
- [warehouse_sim/tests/test_api_routes.py](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/tests/test_api_routes.py)
- [warehouse_sim/tests/test_e2e_digital_twin.py](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/tests/test_e2e_digital_twin.py)
- [warehouse_sim/src/simulation/recorder.py](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/src/simulation/recorder.py)
- [warehouse_sim/backend/runtime.py](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/backend/runtime.py)

## Tasks

<task type="auto">
  <name>Add high_throughput_warehouse REST API parity tests in test_api_routes.py</name>
  <files>
    warehouse_sim/tests/test_api_routes.py
  </files>
  <action>
    Add `test_high_throughput_profile_zones_and_order_timeline` to `warehouse_sim/tests/test_api_routes.py`:
    1. Load `high_throughput_warehouse` via `POST /api/profiles/load` and assert `CORRIDOR_B.lane_count == 11` (`8` robot + `3` worker repacking stations) and `CORRIDOR_C.lane_count == 10`.
    2. Generate 4 orders via `POST /api/simulation/high_throughput_warehouse/orders/generate` and step 10s via `POST /api/simulation/high_throughput_warehouse/control`.
    3. Query `GET /api/simulation/high_throughput_warehouse/zones/ZONE_1_HIGH_BAY`, `ZONE_2_REPACKING`, `ZONE_3_SCP_RESERVE`, `ZONE_4_PICKING`, and `ZONE_5_SHIPPING_BUFFER`:
       - Assert Zone 1 has 18 distinct SKUs in `sku_breakdown` (`high_throughput_warehouse.yaml` defines 18 items).
       - Assert Zone 2 has 11 stations (`8` `ROBOT`, `3` `WORKER`).
       - Assert Zone 4 has 10 `ROBOT` stations.
       - Assert Zone 3 `hours_of_supply` and `health_level` are populated and Zone 5 returns valid schema fields.
    4. Query `GET /api/simulation/high_throughput_warehouse/orders/timeline` and assert `total_orders >= 4`, valid stage counts, and valid stage spans.

    AVOID: Running multi-minute `100.0x` continuous threads inside `test_api_routes.py` without pausing, because `TestClient` waits on lifespan shutdown.
    USE: Deterministic `POST /control` `step` calls inside the existing isolated `client` fixture.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_api_routes.py -v
  </verify>
  <done>
    All tests in `test_api_routes.py` pass, including `test_high_throughput_profile_zones_and_order_timeline`.
  </done>
</task>

<task type="auto">
  <name>Upgrade test_e2e_digital_twin.py for Milestone v3.0 corridor lanes, zones, order timeline, and high_throughput E2E</name>
  <files>
    warehouse_sim/tests/test_e2e_digital_twin.py
  </files>
  <action>
    Update `warehouse_sim/tests/test_e2e_digital_twin.py`:
    1. Fix the stale high-speed corridor cap assertion in `test_e2e_10000x_streaming_and_cadence` (`test_e2e_digital_twin.py:67`) from `<= 10` to `<= 50` (matching `MovementRecorder.reconstruct_snapshot_at` at `recorder.py:1342`), tighten frame size check to `frame_size_bytes < 64 * 1024`, and validate `CORRIDOR_B.lane_count == 3`, `CORRIDOR_C.lane_count == 2`, and `0 <= lu["lane_index"] < cdata["lane_count"]` when `lu.get("lane_index") is not None`.
    2. Add `test_e2e_v3_corridor_lanes_zones_and_order_timeline`:
       - Load `default_warehouse`, generate 5 orders (`POST /orders/generate`), step `15.0s` (`POST /control`), save checkpoint `CP_V3_START`, and capture `T1 = sim_time` along with baseline `/state`, `/zones/ZONE_3_SCP_RESERVE`, and `/orders/timeline` (`counts_by_stage["SHIPPED"] == 0`).
       - Step iteratively in `120.0s` increments (up to ~25 steps / `sim_time <= 3000s`, breaking early once every required observation has been captured) while checking `/state`, `/zones/*`, and `/orders/timeline`:
         a. Whenever `CORRIDOR_B` or `CORRIDOR_C` has `in_transit_lus`, assert `0 <= lu["lane_index"] < corridor["lane_count"]`, no duplicate `lane_index` within the same corridor in non-aggregated frames, and `corridor["queued_count"] == len(corridor["queued_lus"])` when `queued_count <= 20`. Capture at least one in-transit `tpo_id` from Corridor B or C (and an active `STATION` + `active_order_id` from Zone 2/4).
         b. Inspect the captured active `STATION` (`order_lineage["order_number"]` present and non-empty), the captured `TPO` (`general_info["lane_index"] is not None` and `0 <= lane_index < lane_count`), and an `RPO` via `GET /api/simulation/default_warehouse/entities/{id}`.
         c. Verify all 5 `/zones/{zone_id}` endpoints return HTTP 200 with uncapped `total_lus_count == len(stationary_lus)` matching `/state` totals (`high_bay_zone.total_pallets` in Zone 1, `scp_reserve_zone.current_trays` in Zone 3, `shipping_buffer_zone.completed_pallets_count` in Zone 5) and replay `?sim_time=T1` matches `/state?sim_time=T1`.
         d. Verify `/orders/timeline` observes orders progressing past `PLANNED` through `REPACKING`/`PICKING` to `SHIPPED` (`counts_by_stage["SHIPPED"] >= 1` and `shipped_sim_time is not None`).
       - Execute `POST /control` `{"action": "rewind", "target_sim_time": T1}` and assert `/orders/timeline`, `/zones/ZONE_3_SCP_RESERVE`, and `/state` match the rewound `T1` baseline (no post-rewind `SHIPPED` future artifacts remain).
    3. Add `test_e2e_high_throughput_10000x_and_lanes`:
       - Load `high_throughput_warehouse`, connect via `/ws/simulation/high_throughput_warehouse`, set `10000.0x`, start, stream for `1.0s` verifying `20 <= count <= 35` frames, frame size `< 64 * 1024`, `CORRIDOR_B.lane_count == 11`, `CORRIDOR_C.lane_count == 10`, and `len(in_transit_lus) <= 50` per corridor; pause cleanly in `finally`, then assert `/zones/ZONE_2_REPACKING` (11 stations) and `/orders/timeline` return HTTP 200.

    AVOID: Stepping endlessly or making hard assertions on exact wall-clock seconds or exact random SKU names; remember `default_warehouse.yaml` has `planned_start_lead_time_s: 600.0`, so `120.0s` steps up to `3000.0s` sim_time reach `SHIPPED` within a few wall-clock seconds.
    USE: Bounded loop with early exit once active `STATION`/`TPO`/`RPO` and `SHIPPED` order are observed, plus `try / finally` WebSocket pause cleanup.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_e2e_digital_twin.py -v
  </verify>
  <done>
    All tests in `test_e2e_digital_twin.py` pass quickly (`< 60s`), validating v3.0 corridor lanes, 50-token cap, 5 zones, `/orders/timeline` full lifecycle + rewind, `TPO`/`RPO`/`STATION` inspection, and `high_throughput_warehouse` 10,000x cadence.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `test_api_routes.py` passes including `high_throughput_warehouse` zones and order timeline parity.
- [ ] `test_e2e_digital_twin.py` enforces `<= 50` corridor cap, validates `CORRIDOR_B`/`CORRIDOR_C` `lane_count` & `lane_index`, verifies all 5 `/zones/*`, `/orders/timeline` lifecycle & rewind, `TPO`/`RPO`/`STATION` inspection, and `high_throughput_warehouse` streaming.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in `test_api_routes.py` or `test_e2e_digital_twin.py`
