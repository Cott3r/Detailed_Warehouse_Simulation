---
phase: 4
plan: 2
wave: 1
depends_on: []
files_modified:
  - warehouse_sim/tests/test_e2e_digital_twin.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "FastAPI E2E checkpointing at t_ckpt > 0 under dynamic PUT /orders/config mutations, advancing past queue exhaustion + further config mutation, and calling POST /control rewind to target_sim_time > t_ckpt restores the checkpoint, deterministically replays exact waves, and reproduces bit-for-bit identical state_digest, orders/config, orders/timeline, and /state."
    - "Calling POST /control restart after mid-run PIO config mutations restores t=0.0 GENESIS state_digest, auto_mode='statistical', auto_generate_pios=True, and exact_wave_cursor=0."
    - "Exact orders generated via POST /orders/generate (mode='exact') execute end-to-end through the full physical warehouse pipeline (RPO -> Corridor B -> Picking Reserve -> Corridor C -> Picking Station -> Corridor D -> Shipping Buffer) with SHIPPED timeline completion, exact picked line quantities, and valid historical REPLAY progress scrubbing."
  artifacts:
    - "warehouse_sim/tests/test_e2e_digital_twin.py adds mid-run rewind replay determinism under dynamic PIO config updates and full physical exact-order E2E verification"
  key_links:
    - "POST /control (save_state) -> PUT /orders/config -> POST /control (step across waves) -> POST /control (rewind target_sim_time > ckpt_time) -> SCPEngine.rewind_to_time -> compute_state_digest() & GET /orders/config parity"
    - "POST /orders/generate (mode='exact') -> SCPScheduler -> MovementRecorder -> GET /orders/timeline (SHIPPED) & GET /state?sim_time=... (REPLAY)"
---

# Plan 4.2: FastAPI E2E Mid-Run Rewind Determinism & Physical Exact-Order Execution

## Objective
Close the two FastAPI end-to-end verification gaps identified in `.gsd/phases/4/RESEARCH.md` (Section 3.2):
1. Mid-run `MANUAL` checkpoint + `rewind_to_time(target_sim_time > ckpt_time > 0.0)` deterministic event replay parity (plus `restart` to GENESIS) after multiple live `PUT /orders/config` mutations (`exact_queue` mid-cursor + `order_arrival_interval_s` rescheduling + post-exhaustion config override).
2. Full physical material execution (`RPO` -> `CORRIDOR_B` -> `ZONE_3_SCP_RESERVE` -> `CORRIDOR_C` -> `ZONE_4_PICKING` -> `CORRIDOR_D` -> `ZONE_5_SHIPPING_BUFFER`) and historical `REPLAY` scrubbing (`GET /state?sim_time=...` and WebSocket `scrub`) for exact orders generated via `POST /orders/generate` (`mode: "exact"`).

Purpose: Prove end-to-end through the real FastAPI HTTP/WebSocket + SQLite stack that dynamic `v5.0` PIO configuration changes preserve bit-for-bit rewind determinism and execute cleanly through all physical warehouse logistics stages without scheduler or recorder regressions.
Output: Two comprehensive E2E test functions appended to `warehouse_sim/tests/test_e2e_digital_twin.py` and verified green.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/ROADMAP.md`
- `.gsd/phases/4/RESEARCH.md`
- `warehouse_sim/backend/routes.py`
- `warehouse_sim/backend/runtime.py`
- `warehouse_sim/src/simulation/engine.py`
- `warehouse_sim/tests/test_e2e_digital_twin.py`
- `warehouse_sim/tests/test_api_pio_orders.py`

## Tasks

<task type="auto">
  <name>Add FastAPI E2E mid-run checkpoint and rewind_to_time(&gt; 0) replay parity test under live PIO config mutations</name>
  <files>
    warehouse_sim/tests/test_e2e_digital_twin.py
  </files>
  <action>
    Add `test_e2e_mid_run_rewind_determinism_under_dynamic_pio_config(client: TestClient)` to `warehouse_sim/tests/test_e2e_digital_twin.py`.

    Steps:
    1. Keep all existing tests in `warehouse_sim/tests/test_e2e_digital_twin.py` intact.
    2. Load `default_warehouse` (`POST /api/profiles/load`) and capture the initial GENESIS `state_digest` via `runner.manager.db.unit_of_work()` (`uow.states.compute_state_digest(runner.manager._active_state_id)`) and initial `GET /api/simulation/default_warehouse/orders/config`.
    3. Step `10.0s` (consumes bootstrap `t=0.0` wave; next wave at `180.0s`). Apply live `PUT /api/simulation/default_warehouse/orders/config` configuring `auto_mode: "exact_queue"`, `order_arrival_interval_s: 30.0`, `queue_exhausted_behavior: "stop"`, and 3 single-order waves (`SKU-1001: 2`, `SKU-1002: 2`, `SKU-1003: 1`) — verifying `next_wave_sim_time == pytest.approx(40.0)`.
    4. Step `35.0s` to `sim_time == 45.0` (executes wave 0 at `40.0s`, setting `exact_wave_cursor == 1` and next wave at `70.0s`). Call a second live `PUT /orders/config` changing `order_arrival_interval_s: 20.0` (rescheduling next wave to `65.0s`), then save a `MANUAL` checkpoint `"CP_MID_QUEUE"` at `t_ckpt = 45.0` via `POST /control` (`action: "save_state"`).
    5. Step `30.0s` to `t_target = 75.0` (crosses wave 1 at `65.0s` so `cursor == 2`, `remaining_exact_waves == 1`, next wave at `85.0s`). Capture baseline reference snapshots at `t = 75.0`:
       - `digest_75_ref = compute_state_digest(active_state_id)`
       - `cfg_75_ref = client.get("/api/simulation/default_warehouse/orders/config").json()`
       - `tl_75_ref = client.get("/api/simulation/default_warehouse/orders/timeline").json()`
       - `state_75_ref = client.get("/api/simulation/default_warehouse/state").json()`
    6. Step `30.0s` to `t = 105.0` (crosses wave 2 at `85.0s`, exhausting queue and setting `auto_generate_pios is False`, `cursor == 3`), then mutate `PUT /orders/config` to `auto_generate_pios: True`, `auto_mode: "statistical"`, `order_arrival_interval_s: 99.0`, and step `5.0s` (`t = 110.0`).
    7. Call `POST /api/simulation/default_warehouse/control` with `{"action": "rewind", "target_sim_time": 75.0}` (forcing restoration of `"CP_MID_QUEUE"` at `t_ckpt = 45.0 > 0.0` and deterministic replay of wave 1 at `65.0s` up to `75.0s`, since `checkpoint_interval_sim_s` is `300.0`).
    8. Assert `rewind` returns `sim_time == pytest.approx(75.0)` and:
       - `compute_state_digest(active_state_id) == digest_75_ref` (bit-for-bit identical)
       - `GET /orders/config` matches `cfg_75_ref` (`auto_mode == "exact_queue"`, `order_arrival_interval_s == 20.0`, `exact_wave_cursor == 2`, `remaining_exact_waves == 1`, `next_wave_sim_time == pytest.approx(85.0)`)
       - `GET /orders/timeline` (`total_orders`, `counts_by_stage`, `orders`) and `GET /state` (`high_bay_zone.total_pallets`, `scp_reserve_zone.current_trays`, `shipping_buffer_zone.completed_pallets_count`) match `tl_75_ref` and `state_75_ref`.
    9. Call `POST /control` `{"action": "restart"}` and assert `sim_time == 0.0`, `compute_state_digest(active_state_id)` equals the initial GENESIS digest, and `GET /orders/config` matches the initial GENESIS configuration (`auto_mode == "statistical"`, `exact_wave_cursor == 0`, `exact_wave_queue == []`).

    AVOID: Rewinding to `target_sim_time == 0.0` instead of `75.0 > t_ckpt (45.0)` or creating a checkpoint at `75.0`, because `target_sim_time == 0.0` triggers the `GENESIS` shortcut and a checkpoint at `75.0` skips event replay.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_e2e_digital_twin.py -k "test_e2e_mid_run_rewind_determinism_under_dynamic_pio_config" -v
  </verify>
  <done>
    Mid-run checkpoint + rewind_to_time(75.0 > 45.0) replay + restart parity passes with bit-for-bit state_digest match through FastAPI endpoints.
  </done>
</task>

<task type="auto">
  <name>Add FastAPI E2E full physical execution and historical REPLAY scrub test for exact orders</name>
  <files>
    warehouse_sim/tests/test_e2e_digital_twin.py
  </files>
  <action>
    Add `test_e2e_exact_orders_full_physical_flow_and_replay_scrub(client: TestClient)` to `warehouse_sim/tests/test_e2e_digital_twin.py`.

    Steps:
    1. Load `default_warehouse` (`POST /api/profiles/load`) and immediately disable automatic waves via `PUT /api/simulation/default_warehouse/orders/config` (`{"auto_generate_pios": False}`) so only the manually triggered exact order flows through the warehouse.
    2. Trigger a multi-SKU exact order via `POST /api/simulation/default_warehouse/orders/generate`:
       - `mode: "exact"`
       - `exact_orders`: `[{"lines": [{"item_number": "SKU-1001", "cases_needed": 3}, {"item_number": "SKU-3002", "cases_needed": 2}], "simultaneous_items_picked": 2, "planned_start_lead_time_s": 30.0, "staging_slack_time_s": 600.0}]`
       - Assert `generated_count == 1` and capture `pio_number = gen_resp.json()["pio_numbers"][0]`.
    3. Step simulation forward in `60.0s` increments (up to e.g. `1800.0s` max) while recording mid-flight timestamps where `CORRIDOR_B` or `CORRIDOR_C` or `REPACKING` / `PICKING` is active, until `/orders/timeline` shows `counts_by_stage["SHIPPED"] == 1` and the order's `shipped_sim_time` is non-null.
    4. Inspect `/api/simulation/default_warehouse/entities/{pio_number}` and assert:
       - `general_info["status"] == "COMPLETED"`
       - `general_info["total_cases_required"] == 5` and `general_info["total_cases_picked"] == 5`
       - Line items map `{"SKU-1001": 3, "SKU-3002": 2}` with `cases_picked == cases_required`
       - `ZONE_5_SHIPPING_BUFFER` (`GET /zones/ZONE_5_SHIPPING_BUFFER`) shows `metrics["completed_pallets_count"] >= 1` and `metrics["total_cases_shipped"] >= 5`.
    5. Verify historical `REPLAY` scrub at a mid-flight timestamp `t_transit` (captured when an in-transit LU was observed on `CORRIDOR_B` or `CORRIDOR_C`, or fallback to a recorded timeline point):
       - Query `GET /api/simulation/default_warehouse/state?sim_time={t_transit}` and assert `mode == "REPLAY"` and every `in_transit_lus[*]["progress"]` lies in `[0.0, 1.0]`.
       - Also scrub via WebSocket `/ws/simulation/default_warehouse` (`{"action": "scrub", "sim_time": t_transit}`) and verify `mode == "REPLAY"` and `sim_time == pytest.approx(t_transit)`, followed by `{"action": "live"}` returning `mode == "LIVE"`.
    6. Run the full `test_e2e_digital_twin.py` file to verify all existing and newly added E2E tests pass cleanly.

    AVOID: Leaving `auto_generate_pios=True` during this isolated physical completion check if extra statistical orders could obscure `total_cases_shipped == 5` assertions; disabling auto waves first ensures exact accountability while testing `PUT /orders/config` + `POST /orders/generate` together.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_e2e_digital_twin.py -v
  </verify>
  <done>
    All tests in `test_e2e_digital_twin.py` pass with 0 failures, proving end-to-end exact-order physical execution, REPLAY progress accuracy, and mid-run rewind determinism under dynamic config updates.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] FastAPI `POST /control` `rewind` to `target_sim_time > ckpt_time > 0` after live `PUT /orders/config` mutations produces bit-for-bit identical `state_digest`, `orders/config`, `orders/timeline`, and `/state`.
- [ ] FastAPI `POST /control` `restart` after mid-run PIO config mutations restores GENESIS `state_digest` and initial `PIOGeneratorConfig`.
- [ ] Exact orders (`mode: "exact"`) flow through all 5 zones and corridors to `SHIPPED` / `COMPLETED` with exact SKU/case totals and valid `REPLAY` scrubbing.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in tests
