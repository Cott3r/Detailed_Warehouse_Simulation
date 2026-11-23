"""End-to-End full-stack verification suite for Warehouse Digital Twin.

Covers:
- 10,000x streaming cadence (20-35 frames/sec, <64 KB frames, aggregation)
- Runtime order generation overrides and timeline series/markers
- Historical point-in-time replay scrubbing and transit LU progress (0.0 <= progress <= 1.0)
- Deep entity inspection across STATION, LU, PIO, and ZONE entities + 404 handling
- Checkpoint saving and deterministic rewind state parity
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from uuid import UUID

import pytest
from starlette.testclient import TestClient

from warehouse_sim.backend.main import create_app
from warehouse_sim.backend.schemas import WarehouseSnapshotPayload


@pytest.fixture
def client(tmp_path: Path):
    """Provides a TestClient connected to a fresh isolated SQLite database instance."""
    db_file = tmp_path / "e2e_warehouse.db"
    app = create_app(db_url=f"sqlite:///{db_file}")
    with TestClient(app) as test_client:
        yield test_client


def test_e2e_10000x_streaming_and_cadence(client: TestClient) -> None:
    """Verifies that 10,000x streaming produces 20-35 frames/sec, <64 KB frames, and aggregated corridors."""
    load_resp = client.post("/api/profiles/load", json={"profile_name": "default_warehouse"})
    assert load_resp.status_code == 200

    with client.websocket_connect("/ws/simulation/default_warehouse") as ws:
        # Initial snapshot frame
        _ = ws.receive_json()

        try:
            # Set 10,000x speed
            ws.send_json({"action": "set_speed", "speed": 10000.0})
            _ = ws.receive_json()

            # Start continuous background simulation
            ws.send_json({"action": "start"})
            _ = ws.receive_json()

            # Read frames over 1.0 wall-clock second
            start_wall = time.perf_counter()
            count = 0
            last_snap = None
            saw_high_speed_aggregation = False
            while time.perf_counter() - start_wall < 1.0:
                raw_text = ws.receive_text()
                frame_size_bytes = len(raw_text.encode("utf-8"))
                assert frame_size_bytes < 64 * 1024, (
                    f"Frame size {frame_size_bytes} exceeds 64 KB limit"
                )

                snap = json.loads(raw_text)
                corridors = snap.get("corridors", {})
                assert corridors["CORRIDOR_B"]["lane_count"] == 10
                assert corridors["CORRIDOR_C"]["lane_count"] == 4
                for cid, cdata in corridors.items():
                    transit_lus = cdata.get("in_transit_lus", [])
                    lane_count = cdata.get("lane_count")
                    if lane_count is not None:
                        for lu in transit_lus:
                            if lu.get("lane_index") is not None:
                                assert 0 <= lu["lane_index"] < lane_count

                if snap.get("high_speed_aggregation_active"):
                    saw_high_speed_aggregation = True
                    # Corridor token cap in high-speed mode (50 per recorder.py)
                    for cid, cdata in corridors.items():
                        transit_lus = cdata.get("in_transit_lus", [])
                        assert len(transit_lus) <= 50, (
                            f"Corridor {cid} exceeded token cap of 50 in high speed"
                        )

                last_snap = snap
                count += 1

            assert 20 <= count <= 35, f"Expected 20-35 frames per second, received {count}"
            assert saw_high_speed_aggregation is True, "High speed aggregation should become active"
            assert last_snap is not None
            assert last_snap["sim_time"] > 0.0, "sim_time should advance during 10,000x streaming"
        finally:
            try:
                ws.send_json({"action": "pause"})
            except Exception:
                pass
            client.post("/api/simulation/default_warehouse/control", json={"action": "pause"})


def test_e2e_order_generation_with_runtime_overrides(client: TestClient) -> None:
    """Verifies POST /orders/generate with runtime overrides, batch creation, and GET /timeline markers."""
    load_resp = client.post("/api/profiles/load", json={"profile_name": "default_warehouse"})
    assert load_resp.status_code == 200

    # Submit order generation request with specific runtime overrides
    resp = client.post(
        "/api/simulation/default_warehouse/orders/generate",
        json={
            "count": 4,
            "avg_items_needed": 3.5,
            "simultaneous_items_picked": 2,
            "avg_cases_per_item": 2.0,
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["generated_count"] == 4
    assert len(data["pio_numbers"]) == 4
    assert data["snapshot"]["profile_name"] == "default_warehouse"

    # Step simulation slightly to generate timeline points
    client.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "step", "step_seconds": 15.0},
    )

    # Check GET /timeline
    timeline_resp = client.get("/api/simulation/default_warehouse/timeline")
    assert timeline_resp.status_code == 200
    timeline_data = timeline_resp.json()
    assert "series" in timeline_data
    assert "markers" in timeline_data
    assert len(timeline_data["series"]) > 0
    assert len(timeline_data["markers"]) > 0


def test_e2e_staggered_manual_batch_orders_and_scheduler_progression(
    client: TestClient,
) -> None:
    """Verifies staggered manual batch order generation, timeline schedules, and SCPScheduler dispatch progression."""
    load_resp = client.post("/api/profiles/load", json={"profile_name": "default_warehouse"})
    assert load_resp.status_code == 200, load_resp.text

    disable_resp = client.put(
        "/api/simulation/default_warehouse/orders/config",
        json={"auto_generate_pios": False},
    )
    assert disable_resp.status_code == 200, disable_resp.text
    assert disable_resp.json()["auto_generate_pios"] is False

    cfg_resp = client.get("/api/simulation/default_warehouse/orders/config")
    assert cfg_resp.status_code == 200, cfg_resp.text
    cfg = cfg_resp.json()
    assert cfg["picking_station_count"] == 2
    assert cfg["fastest_picking_case_time_s"] > 0.0
    assert cfg["picking_reserve_to_station_transit_s"] > 0.0

    est_dur = round(
        3.0 * cfg["fastest_picking_case_time_s"]
        + cfg["picking_reserve_to_station_transit_s"],
        6,
    )
    expected_second_start = round(15.0 + est_dur + 20.0, 6)

    gen_resp = client.post(
        "/api/simulation/default_warehouse/orders/generate",
        json={
            "count": 4,
            "max_concurrent_orders": 2,
            "stagger_gap_s": 20.0,
            "planned_start_lead_time_s": 15.0,
            "staging_slack_time_s": 300.0,
            "sku_count_distribution": "FIXED",
            "avg_items_needed": 1.0,
            "cases_per_item_distribution": "FIXED",
            "avg_cases_per_item": 3.0,
        },
    )
    assert gen_resp.status_code == 200, gen_resp.text
    gen_data = gen_resp.json()
    assert gen_data["generated_count"] == 4
    pios = gen_data["pio_numbers"]
    assert len(pios) == 4

    tl_init_resp = client.get("/api/simulation/default_warehouse/orders/timeline")
    assert tl_init_resp.status_code == 200, tl_init_resp.text
    tl_init = tl_init_resp.json()
    assert tl_init["total_orders"] == 4
    tl_by_pio = {o["pio_number"]: o for o in tl_init["orders"]}

    for idx, pio in enumerate(pios):
        expected_start = 15.0 if idx < 2 else expected_second_start
        expected_finish = round(expected_start + est_dur, 6)
        expected_latest = round(expected_finish + 300.0, 6)

        entity_resp = client.get(f"/api/simulation/default_warehouse/entities/{pio}")
        assert entity_resp.status_code == 200, entity_resp.text
        entity_data = entity_resp.json()
        info = entity_data["general_info"]
        assert entity_data["raw_data"]["estimated_duration"] == pytest.approx(est_dur)
        assert info["planned_start_time"] == pytest.approx(expected_start)
        assert info["planned_finish_time"] == pytest.approx(expected_finish)
        assert info["latest_finish_time"] == pytest.approx(expected_latest)

        tl_order = tl_by_pio[pio]
        assert tl_order["planned_start_time"] == pytest.approx(expected_start)
        assert tl_order["planned_finish_time"] == pytest.approx(expected_finish)
        assert tl_order["latest_finish_time"] == pytest.approx(expected_latest)

    # Step to t=25.0 (past first slot's 15.0 start, before second slot's staggered start)
    step_25_resp = client.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "step", "step_seconds": 25.0},
    )
    assert step_25_resp.status_code == 200, step_25_resp.text
    assert step_25_resp.json()["sim_time"] == pytest.approx(25.0)

    tl_25_resp = client.get("/api/simulation/default_warehouse/orders/timeline")
    assert tl_25_resp.status_code == 200, tl_25_resp.text
    tl_25_by_pio = {o["pio_number"]: o for o in tl_25_resp.json()["orders"]}

    for pio in pios[:2]:
        assert tl_25_by_pio[pio]["lifecycle_stage"] != "PLANNED"
    for pio in pios[2:]:
        assert tl_25_by_pio[pio]["lifecycle_stage"] in ("PLANNED", "REPACKING")
        assert tl_25_by_pio[pio]["picking_start_time"] is None

    # Step past second slot's staggered planned_start_time and verify second-slot orders enter picking/progression
    step_past_second = (expected_second_start - 25.0) + 15.0
    step_2_resp = client.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "step", "step_seconds": step_past_second},
    )
    assert step_2_resp.status_code == 200, step_2_resp.text
    assert step_2_resp.json()["sim_time"] > expected_second_start

    tl_after_by_pio: dict[str, dict] = {}
    for _ in range(40):
        tl_after_resp = client.get("/api/simulation/default_warehouse/orders/timeline")
        assert tl_after_resp.status_code == 200, tl_after_resp.text
        tl_after_by_pio = {o["pio_number"]: o for o in tl_after_resp.json()["orders"]}
        if all(
            tl_after_by_pio[pio]["lifecycle_stage"] in ("PICKING", "SHIPPING", "SHIPPED")
            and tl_after_by_pio[pio]["picking_start_time"] is not None
            for pio in pios[2:]
        ):
            break
        cont_resp = client.post(
            "/api/simulation/default_warehouse/control",
            json={"action": "step", "step_seconds": 15.0},
        )
        assert cont_resp.status_code == 200, cont_resp.text

    for pio in pios[:2]:
        assert tl_after_by_pio[pio]["lifecycle_stage"] in (
            "PICKING",
            "SHIPPING",
            "SHIPPED",
        )
        assert tl_after_by_pio[pio]["picking_start_time"] is not None
        assert tl_after_by_pio[pio]["picking_start_time"] >= 15.0
    for pio in pios[2:]:
        assert tl_after_by_pio[pio]["lifecycle_stage"] in (
            "PICKING",
            "SHIPPING",
            "SHIPPED",
        )
        assert tl_after_by_pio[pio]["picking_start_time"] is not None
        assert tl_after_by_pio[pio]["picking_start_time"] >= expected_second_start


def test_e2e_historical_scrubbing_and_progress(client: TestClient) -> None:
    """Verifies stepping forward, scrubbing back to T, progress normalization, and returning to LIVE."""
    load_resp = client.post("/api/profiles/load", json={"profile_name": "default_warehouse"})
    assert load_resp.status_code == 200

    # Step simulation forward to create material and order flows
    step_resp = client.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "step", "step_seconds": 60.0},
    )
    assert step_resp.status_code == 200
    advanced_time = step_resp.json()["sim_time"]
    assert advanced_time >= 60.0

    target_t = 25.0

    with client.websocket_connect("/ws/simulation/default_warehouse") as ws:
        _ = ws.receive_json()

        # Scrub via WebSocket
        ws.send_json({"action": "scrub", "sim_time": target_t})
        ws_scrub_snap = ws.receive_json()
        assert ws_scrub_snap["mode"] == "REPLAY"
        assert ws_scrub_snap["sim_time"] == target_t

        # Verify equivalent point-in-time state via REST GET /state?sim_time=T
        rest_snap_resp = client.get(f"/api/simulation/default_warehouse/state?sim_time={target_t}")
        assert rest_snap_resp.status_code == 200
        rest_snap = rest_snap_resp.json()
        assert rest_snap["mode"] == "REPLAY"
        assert rest_snap["sim_time"] == target_t

        # Verify any in-transit LUs have valid normalized progress bounds
        for cid, corridor in rest_snap.get("corridors", {}).items():
            for lu in corridor.get("in_transit_lus", []):
                assert 0.0 <= lu["progress"] <= 1.0, f"Progress {lu['progress']} out of bounds in corridor {cid}"

        # Resume LIVE mode
        ws.send_json({"action": "live"})
        live_snap = ws.receive_json()
        assert live_snap["mode"] == "LIVE"
        assert live_snap["sim_time"] >= advanced_time


def test_e2e_deep_entity_inspection(client: TestClient) -> None:
    """Verifies deep entity inspection across STATION, LU, PIO, and ZONE entities + 404 handling."""
    load_resp = client.post("/api/profiles/load", json={"profile_name": "default_warehouse"})
    assert load_resp.status_code == 200

    # Advance simulation to initialize station state
    client.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "step", "step_seconds": 10.0},
    )

    # 1. Station Inspection
    resp_st = client.get("/api/simulation/default_warehouse/entities/RS-ROBOT-01")
    assert resp_st.status_code == 200
    st_data = resp_st.json()
    assert st_data["entity_type"] == "STATION"
    assert st_data["name"] == "RS-ROBOT-01"
    assert st_data["general_info"]["station_code"] == "RS-ROBOT-01"
    assert "operator_type" in st_data["general_info"]

    # 2. Zone Inspection (Zone 1 High Bay & Zone 3 SCP Reserve)
    resp_z1 = client.get("/api/simulation/default_warehouse/entities/ZONE_1_HIGH_BAY")
    assert resp_z1.status_code == 200
    z1_data = resp_z1.json()
    assert z1_data["entity_type"] == "ZONE"
    assert "High Bay" in z1_data["name"]

    resp_z3 = client.get("/api/simulation/default_warehouse/entities/ZONE_3_SCP_RESERVE")
    assert resp_z3.status_code == 200
    z3_data = resp_z3.json()
    assert z3_data["entity_type"] == "ZONE"
    assert "Reserve" in z3_data["name"] or "Picking" in z3_data["name"]
    assert z3_data["general_info"]["area_type"] == "PICKING_RESERVE"

    # 3. Loading Unit Inspection (by sample pallet barcode)
    snap_resp = client.get("/api/simulation/default_warehouse/state")
    assert snap_resp.status_code == 200
    sample_lus = snap_resp.json()["high_bay_zone"]["sample_lus"]
    assert len(sample_lus) > 0, "Expected at least one sample pallet in high bay"
    lu_barcode = sample_lus[0]["lu_barcode"]

    resp_lu = client.get(f"/api/simulation/default_warehouse/entities/{lu_barcode}")
    assert resp_lu.status_code == 200
    lu_data = resp_lu.json()
    assert lu_data["entity_type"] == "LU"
    assert lu_data["name"] == lu_barcode
    assert lu_data["cubature"] is not None
    assert lu_data["packaging_version"] is not None
    assert len(lu_data["items"]) > 0

    # 4. Picking Order Inspection (by generated PIO number)
    gen_resp = client.post(
        "/api/simulation/default_warehouse/orders/generate",
        json={"count": 1},
    )
    assert gen_resp.status_code == 200
    pio_number = gen_resp.json()["pio_numbers"][0]

    resp_pio = client.get(f"/api/simulation/default_warehouse/entities/{pio_number}")
    assert resp_pio.status_code == 200
    pio_data = resp_pio.json()
    assert pio_data["entity_type"] == "PIO"
    assert pio_data["name"] == pio_number
    assert pio_data["cubature"] is not None
    assert len(pio_data["items"]) > 0
    assert pio_data["general_info"]["pio_number"] == pio_number

    # 5. Unknown Entity Inspection -> 404
    resp_missing = client.get("/api/simulation/default_warehouse/entities/UNKNOWN_NONEXISTENT_9999")
    assert resp_missing.status_code == 404
    assert resp_missing.json()["detail"] == "Entity not found"


def test_e2e_deterministic_rewind(client: TestClient) -> None:
    """Verifies that saving checkpoint at T1, stepping to T2, and rewinding to T1 reproduces exact state digest."""
    load_resp = client.post("/api/profiles/load", json={"profile_name": "default_warehouse"})
    assert load_resp.status_code == 200

    # Step to T1
    step1_resp = client.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "step", "step_seconds": 15.0},
    )
    assert step1_resp.status_code == 200
    t1 = step1_resp.json()["sim_time"]
    assert t1 >= 15.0

    # Save manual checkpoint CP_E2E at T1
    ckpt_resp = client.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "save_state", "checkpoint_name": "CP_E2E"},
    )
    assert ckpt_resp.status_code == 200

    # Record digest at T1
    runner = client.app.state.registry.get_runner("default_warehouse")
    assert runner is not None
    with runner.manager.db.unit_of_work() as uow:
        digest_t1 = uow.states.compute_state_digest(runner.manager._active_state_id)

    # Step simulation forward to T2
    step2_resp = client.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "step", "step_seconds": 30.0},
    )
    assert step2_resp.status_code == 200
    t2 = step2_resp.json()["sim_time"]
    assert t2 > t1

    # Call rewind to T1
    rewind_resp = client.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "rewind", "target_sim_time": t1},
    )
    assert rewind_resp.status_code == 200
    rewind_data = rewind_resp.json()
    assert rewind_data["sim_time"] == t1
    assert rewind_data["mode"] == "LIVE"

    # Compute digest after rewind and verify parity
    with runner.manager.db.unit_of_work() as uow:
        digest_rewound = uow.states.compute_state_digest(runner.manager._active_state_id)
    assert digest_rewound == digest_t1


def test_e2e_v3_corridor_lanes_zones_and_order_timeline(client: TestClient) -> None:
    """Verifies Milestone v3.0 corridor lanes, all 5 zones, /orders/timeline lifecycle & rewind, and entity inspection."""
    load_resp = client.post("/api/profiles/load", json={"profile_name": "default_warehouse"})
    assert load_resp.status_code == 200

    gen_resp = client.post(
        "/api/simulation/default_warehouse/orders/generate",
        json={"count": 5},
    )
    assert gen_resp.status_code == 200
    assert gen_resp.json()["generated_count"] == 5

    step_init_resp = client.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "step", "step_seconds": 15.0},
    )
    assert step_init_resp.status_code == 200
    t1 = step_init_resp.json()["sim_time"]
    assert t1 >= 15.0

    ckpt_resp = client.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "save_state", "checkpoint_name": "CP_V3_START"},
    )
    assert ckpt_resp.status_code == 200

    baseline_state_resp = client.get("/api/simulation/default_warehouse/state")
    assert baseline_state_resp.status_code == 200
    baseline_state = baseline_state_resp.json()

    baseline_z3_resp = client.get("/api/simulation/default_warehouse/zones/ZONE_3_SCP_RESERVE")
    assert baseline_z3_resp.status_code == 200
    baseline_z3 = baseline_z3_resp.json()

    baseline_tl_resp = client.get("/api/simulation/default_warehouse/orders/timeline")
    assert baseline_tl_resp.status_code == 200
    baseline_tl = baseline_tl_resp.json()
    assert baseline_tl["counts_by_stage"]["SHIPPED"] == 0

    observed_corridor_b = False
    observed_corridor_c = False
    verified_ws_rest_parity = False
    inspected_tpo = False
    inspected_station = False
    inspected_rpo = False
    inspected_pio = False
    inspected_lu = False
    inspected_zone = False
    observed_mid_stage = False
    observed_shipped = False

    zone_ids = (
        "ZONE_1_HIGH_BAY",
        "ZONE_2_REPACKING",
        "ZONE_3_SCP_RESERVE",
        "ZONE_4_PICKING",
        "ZONE_5_SHIPPING_BUFFER",
    )

    for _ in range(25):
        step_resp = client.post(
            "/api/simulation/default_warehouse/control",
            json={"action": "step", "step_seconds": 120.0},
        )
        assert step_resp.status_code == 200

        state_resp = client.get("/api/simulation/default_warehouse/state")
        assert state_resp.status_code == 200
        state = state_resp.json()

        corridors = state["corridors"]
        assert corridors["CORRIDOR_B"]["lane_count"] == 10
        assert corridors["CORRIDOR_C"]["lane_count"] == 4

        for cid in ("CORRIDOR_B", "CORRIDOR_C"):
            cdata = corridors[cid]
            if cdata["queued_count"] <= 20:
                assert cdata["queued_count"] == len(cdata["queued_lus"])
            else:
                assert len(cdata["queued_lus"]) == 20

            transit_lus = cdata["in_transit_lus"]
            if transit_lus:
                if cid == "CORRIDOR_B":
                    observed_corridor_b = True
                else:
                    observed_corridor_c = True

                seen_lanes: set[int] = set()
                for lu in transit_lus:
                    assert lu["lane_index"] is not None
                    assert 0 <= lu["lane_index"] < cdata["lane_count"]
                    if not state["high_speed_aggregation_active"]:
                        assert lu["lane_index"] not in seen_lanes
                        seen_lanes.add(lu["lane_index"])

                if not inspected_tpo:
                    tpo_id = transit_lus[0]["tpo_id"]
                    tpo_resp = client.get(
                        f"/api/simulation/default_warehouse/entities/{tpo_id}"
                    )
                    assert tpo_resp.status_code == 200
                    tpo_data = tpo_resp.json()
                    assert tpo_data["entity_type"] == "TPO"
                    assert tpo_data["general_info"]["lane_index"] is not None
                    assert 0 <= tpo_data["general_info"]["lane_index"] < cdata["lane_count"]
                    inspected_tpo = True

        # Verify WS and REST /state parity on Corridor B/C when traffic is visible
        if not verified_ws_rest_parity and (
            corridors["CORRIDOR_B"]["in_transit_lus"]
            or corridors["CORRIDOR_C"]["in_transit_lus"]
        ):
            with client.websocket_connect("/ws/simulation/default_warehouse") as ws:
                ws_snap = ws.receive_json()
            for cid in ("CORRIDOR_B", "CORRIDOR_C"):
                assert ws_snap["corridors"][cid]["lane_count"] == corridors[cid]["lane_count"]
                assert ws_snap["corridors"][cid]["queued_count"] == corridors[cid]["queued_count"]
                ws_lanes = [
                    (lu["tpo_id"], lu["lane_index"])
                    for lu in ws_snap["corridors"][cid]["in_transit_lus"]
                ]
                rest_lanes = [
                    (lu["tpo_id"], lu["lane_index"])
                    for lu in corridors[cid]["in_transit_lus"]
                ]
                assert ws_lanes == rest_lanes
            verified_ws_rest_parity = True

        # Inspect all 5 zones & verify parity with /state
        zones_by_id: dict[str, dict] = {}
        for zid in zone_ids:
            z_resp = client.get(f"/api/simulation/default_warehouse/zones/{zid}")
            assert z_resp.status_code == 200
            z_data = z_resp.json()
            assert z_data["zone_id"] == zid
            assert z_data["total_lus_count"] == len(z_data["stationary_lus"])
            zones_by_id[zid] = z_data

        assert (
            zones_by_id["ZONE_1_HIGH_BAY"]["metrics"]["total_pallets"]
            == state["high_bay_zone"]["total_pallets"]
        )
        assert (
            zones_by_id["ZONE_3_SCP_RESERVE"]["metrics"]["current_trays"]
            == state["scp_reserve_zone"]["current_trays"]
        )
        assert (
            zones_by_id["ZONE_5_SHIPPING_BUFFER"]["metrics"]["completed_pallets_count"]
            == state["shipping_buffer_zone"]["completed_pallets_count"]
        )

        # Inspect active STATION + RPO (Zone 2) and PIO (Zone 4) while active
        if not inspected_station or not inspected_rpo:
            active_z2 = [
                s
                for s in zones_by_id["ZONE_2_REPACKING"]["stations"]
                if s["active_order_id"] is not None
            ]
            if active_z2:
                st_detail = active_z2[0]
                st_resp = client.get(
                    f"/api/simulation/default_warehouse/entities/{st_detail['station_code']}"
                )
                assert st_resp.status_code == 200
                st_ent = st_resp.json()
                assert st_ent["entity_type"] == "STATION"
                assert st_ent["order_lineage"] is not None
                order_num = st_ent["order_lineage"].get("order_number")
                assert isinstance(order_num, str) and len(order_num) > 0
                inspected_station = True

                rpo_resp = client.get(
                    f"/api/simulation/default_warehouse/entities/{st_detail['active_order_id']}"
                )
                assert rpo_resp.status_code == 200
                rpo_ent = rpo_resp.json()
                assert rpo_ent["entity_type"] == "RPO"
                assert rpo_ent["general_info"]["rpo_number"] == order_num
                inspected_rpo = True

        if not inspected_pio:
            active_z4 = [
                s
                for s in zones_by_id["ZONE_4_PICKING"]["stations"]
                if s["active_order_id"] is not None
            ]
            if active_z4:
                pio_resp = client.get(
                    f"/api/simulation/default_warehouse/entities/{active_z4[0]['active_order_id']}"
                )
                assert pio_resp.status_code == 200
                pio_ent = pio_resp.json()
                assert pio_ent["entity_type"] == "PIO"
                assert pio_ent["general_info"]["pio_number"].startswith("PIO-")
                inspected_pio = True

        if not inspected_lu and state["high_bay_zone"]["sample_lus"]:
            lu_barcode = state["high_bay_zone"]["sample_lus"][0]["lu_barcode"]
            lu_resp = client.get(
                f"/api/simulation/default_warehouse/entities/{lu_barcode}"
            )
            assert lu_resp.status_code == 200
            assert lu_resp.json()["entity_type"] == "LU"
            inspected_lu = True

        if not inspected_zone:
            zn_resp = client.get(
                "/api/simulation/default_warehouse/entities/ZONE_3_SCP_RESERVE"
            )
            assert zn_resp.status_code == 200
            assert zn_resp.json()["entity_type"] == "ZONE"
            inspected_zone = True

        # Check /orders/timeline progression
        tl_resp = client.get("/api/simulation/default_warehouse/orders/timeline")
        assert tl_resp.status_code == 200
        tl = tl_resp.json()
        if tl["counts_by_stage"]["REPACKING"] > 0 or tl["counts_by_stage"]["PICKING"] > 0:
            observed_mid_stage = True
        if tl["counts_by_stage"]["SHIPPED"] >= 1:
            shipped_orders = [
                o for o in tl["orders"] if o["lifecycle_stage"] == "SHIPPED"
            ]
            if shipped_orders and any(
                o["shipped_sim_time"] is not None for o in shipped_orders
            ):
                observed_shipped = True

        if (
            observed_corridor_b
            and observed_corridor_c
            and verified_ws_rest_parity
            and inspected_tpo
            and inspected_station
            and inspected_rpo
            and inspected_pio
            and inspected_lu
            and inspected_zone
            and observed_mid_stage
            and observed_shipped
        ):
            break

        if state["sim_time"] >= 3000.0:
            break

    assert observed_corridor_b, "Expected to observe in-transit LUs on Corridor B"
    assert observed_corridor_c, "Expected to observe in-transit LUs on Corridor C"
    assert verified_ws_rest_parity, "Expected to verify WS/REST corridor parity"
    assert inspected_tpo, "Expected to inspect an in-transit TPO from Corridor B/C"
    assert inspected_station, "Expected to inspect an active STATION with order_lineage"
    assert inspected_rpo, "Expected to inspect an active RPO"
    assert inspected_pio, "Expected to inspect an active PIO"
    assert inspected_lu, "Expected to inspect a High Bay LU"
    assert inspected_zone, "Expected to inspect a ZONE entity"
    assert observed_mid_stage, "Expected orders to progress through REPACKING/PICKING"
    assert observed_shipped, "Expected at least one order to reach SHIPPED with shipped_sim_time"

    # Verify historical replay parity at T1 across /state and all 5 /zones/{zone_id}?sim_time=T1
    replay_state_resp = client.get(
        f"/api/simulation/default_warehouse/state?sim_time={t1}"
    )
    assert replay_state_resp.status_code == 200
    replay_state = replay_state_resp.json()
    assert replay_state["mode"] == "REPLAY"
    assert replay_state["sim_time"] == t1

    replay_zones: dict[str, dict] = {}
    for zid in zone_ids:
        rz_resp = client.get(
            f"/api/simulation/default_warehouse/zones/{zid}?sim_time={t1}"
        )
        assert rz_resp.status_code == 200
        rz_data = rz_resp.json()
        assert rz_data["sim_time"] == t1
        assert rz_data["total_lus_count"] == len(rz_data["stationary_lus"])
        replay_zones[zid] = rz_data

    assert (
        replay_zones["ZONE_1_HIGH_BAY"]["metrics"]["total_pallets"]
        == replay_state["high_bay_zone"]["total_pallets"]
    )
    assert (
        replay_zones["ZONE_3_SCP_RESERVE"]["metrics"]["current_trays"]
        == replay_state["scp_reserve_zone"]["current_trays"]
    )
    assert (
        replay_zones["ZONE_5_SHIPPING_BUFFER"]["metrics"]["completed_pallets_count"]
        == replay_state["shipping_buffer_zone"]["completed_pallets_count"]
    )

    # Execute rewind to T1 and verify no post-rewind future artifacts remain
    rewind_resp = client.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "rewind", "target_sim_time": t1},
    )
    assert rewind_resp.status_code == 200
    assert rewind_resp.json()["sim_time"] == t1

    rewound_state_resp = client.get("/api/simulation/default_warehouse/state")
    assert rewound_state_resp.status_code == 200
    rewound_state = rewound_state_resp.json()
    assert rewound_state["sim_time"] == t1
    assert (
        rewound_state["high_bay_zone"]["total_pallets"]
        == baseline_state["high_bay_zone"]["total_pallets"]
    )
    assert (
        rewound_state["scp_reserve_zone"]["current_trays"]
        == baseline_state["scp_reserve_zone"]["current_trays"]
    )
    assert (
        rewound_state["shipping_buffer_zone"]["completed_pallets_count"]
        == baseline_state["shipping_buffer_zone"]["completed_pallets_count"]
    )

    rewound_z3_resp = client.get(
        "/api/simulation/default_warehouse/zones/ZONE_3_SCP_RESERVE"
    )
    assert rewound_z3_resp.status_code == 200
    rewound_z3 = rewound_z3_resp.json()
    assert rewound_z3["sim_time"] == t1
    assert rewound_z3["total_lus_count"] == baseline_z3["total_lus_count"]
    assert (
        rewound_z3["metrics"]["current_trays"]
        == baseline_z3["metrics"]["current_trays"]
    )

    rewound_tl_resp = client.get("/api/simulation/default_warehouse/orders/timeline")
    assert rewound_tl_resp.status_code == 200
    rewound_tl = rewound_tl_resp.json()
    assert rewound_tl["current_sim_time"] == t1
    assert rewound_tl["total_orders"] == baseline_tl["total_orders"]
    assert rewound_tl["counts_by_stage"]["SHIPPED"] == 0
    assert rewound_tl["counts_by_stage"] == baseline_tl["counts_by_stage"]
    assert all(o["shipped_sim_time"] is None for o in rewound_tl["orders"])


def test_e2e_high_throughput_10000x_and_lanes(client: TestClient) -> None:
    """Verifies high_throughput_warehouse 10,000x streaming cadence, <64 KB frames, and 11/10 corridor lanes."""
    load_resp = client.post(
        "/api/profiles/load", json={"profile_name": "high_throughput_warehouse"}
    )
    assert load_resp.status_code == 200

    with client.websocket_connect("/ws/simulation/high_throughput_warehouse") as ws:
        _ = ws.receive_json()

        try:
            ws.send_json({"action": "set_speed", "speed": 10000.0})
            _ = ws.receive_json()

            ws.send_json({"action": "start"})
            _ = ws.receive_json()

            start_wall = time.perf_counter()
            count = 0
            last_snap = None
            while time.perf_counter() - start_wall < 1.0:
                raw_text = ws.receive_text()
                frame_size_bytes = len(raw_text.encode("utf-8"))
                assert frame_size_bytes < 64 * 1024, (
                    f"Frame size {frame_size_bytes} exceeds 64 KB limit"
                )

                snap = json.loads(raw_text)
                corridors = snap.get("corridors", {})
                assert corridors["CORRIDOR_B"]["lane_count"] == 11
                assert corridors["CORRIDOR_C"]["lane_count"] == 10
                for cid, cdata in corridors.items():
                    transit_lus = cdata.get("in_transit_lus", [])
                    assert len(transit_lus) <= 50, (
                        f"Corridor {cid} exceeded token cap of 50"
                    )
                    lane_count = cdata.get("lane_count")
                    if lane_count is not None:
                        for lu in transit_lus:
                            if lu.get("lane_index") is not None:
                                assert 0 <= lu["lane_index"] < lane_count

                last_snap = snap
                count += 1

            assert 20 <= count <= 35, (
                f"Expected 20-35 frames per second, received {count}"
            )
            # high_throughput_warehouse's first 50s SQLite slice (~1,740 LUs) can take ~0.9-1.5s under load;
            # drain briefly if sim_time has not yet ticked past 0.0 during the 1.0s cadence window.
            deadline = time.perf_counter() + 2.5
            while (last_snap is None or last_snap["sim_time"] <= 0.0) and time.perf_counter() < deadline:
                raw_text = ws.receive_text()
                frame_size_bytes = len(raw_text.encode("utf-8"))
                assert frame_size_bytes < 64 * 1024, (
                    f"Frame size {frame_size_bytes} exceeds 64 KB limit"
                )
                last_snap = json.loads(raw_text)
                corridors = last_snap.get("corridors", {})
                assert corridors["CORRIDOR_B"]["lane_count"] == 11
                assert corridors["CORRIDOR_C"]["lane_count"] == 10

            assert last_snap is not None
            assert last_snap["sim_time"] > 0.0
        finally:
            try:
                ws.send_json({"action": "pause"})
            except Exception:
                pass
            client.post(
                "/api/simulation/high_throughput_warehouse/control",
                json={"action": "pause"},
            )

    z2_resp = client.get(
        "/api/simulation/high_throughput_warehouse/zones/ZONE_2_REPACKING"
    )
    assert z2_resp.status_code == 200
    assert len(z2_resp.json()["stations"]) == 11

    tl_resp = client.get(
        "/api/simulation/high_throughput_warehouse/orders/timeline"
    )
    assert tl_resp.status_code == 200


def test_e2e_mid_run_rewind_determinism_under_dynamic_pio_config(client: TestClient) -> None:
    """Verifies mid-run checkpoint + rewind_to_time(>0) replay parity and restart after live PIO updates."""
    load_resp = client.post("/api/profiles/load", json={"profile_name": "default_warehouse"})
    assert load_resp.status_code == 200, load_resp.text

    runner = client.app.state.registry.get_runner("default_warehouse")
    assert runner is not None
    with runner.manager.db.unit_of_work() as uow:
        genesis_digest = uow.states.compute_state_digest(runner.manager._active_state_id)

    genesis_cfg_resp = client.get("/api/simulation/default_warehouse/orders/config")
    assert genesis_cfg_resp.status_code == 200, genesis_cfg_resp.text
    genesis_cfg = genesis_cfg_resp.json()

    # Step 10.0s (consumes bootstrap t=0.0 wave; next wave scheduled at 180.0s)
    step_10 = client.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "step", "step_seconds": 10.0},
    )
    assert step_10.status_code == 200, step_10.text
    assert step_10.json()["sim_time"] == pytest.approx(10.0)

    # First live PUT /orders/config: configure exact_queue with 3 waves at 30.0s interval -> next at 40.0s
    put_1_resp = client.put(
        "/api/simulation/default_warehouse/orders/config",
        json={
            "auto_mode": "exact_queue",
            "order_arrival_interval_s": 30.0,
            "queue_exhausted_behavior": "stop",
            "exact_wave_queue": [
                [{"lines": [{"item_number": "SKU-1001", "cases_needed": 2}]}],
                [{"lines": [{"item_number": "SKU-1002", "cases_needed": 2}]}],
                [{"lines": [{"item_number": "SKU-1003", "cases_needed": 1}]}],
            ],
        },
    )
    assert put_1_resp.status_code == 200, put_1_resp.text
    put_1 = put_1_resp.json()
    assert put_1["auto_mode"] == "exact_queue"
    assert put_1["exact_wave_cursor"] == 0
    assert put_1["remaining_exact_waves"] == 3
    assert put_1["next_wave_sim_time"] == pytest.approx(40.0)

    # Step 35.0s to t=45.0 (executes wave 0 at 40.0s -> cursor=1, next wave at 70.0s)
    step_45 = client.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "step", "step_seconds": 35.0},
    )
    assert step_45.status_code == 200, step_45.text
    assert step_45.json()["sim_time"] == pytest.approx(45.0)

    cfg_45 = client.get("/api/simulation/default_warehouse/orders/config").json()
    assert cfg_45["exact_wave_cursor"] == 1
    assert cfg_45["remaining_exact_waves"] == 2
    assert cfg_45["next_wave_sim_time"] == pytest.approx(70.0)

    # Second live PUT /orders/config: reschedule interval to 20.0s -> next wave moves to 65.0s
    put_2_resp = client.put(
        "/api/simulation/default_warehouse/orders/config",
        json={"order_arrival_interval_s": 20.0},
    )
    assert put_2_resp.status_code == 200, put_2_resp.text
    put_2 = put_2_resp.json()
    assert put_2["order_arrival_interval_s"] == 20.0
    assert put_2["exact_wave_cursor"] == 1
    assert put_2["remaining_exact_waves"] == 2
    assert put_2["next_wave_sim_time"] == pytest.approx(65.0)

    # Save MANUAL checkpoint CP_MID_QUEUE at t_ckpt = 45.0 > 0.0
    ckpt_resp = client.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "save_state", "checkpoint_name": "CP_MID_QUEUE"},
    )
    assert ckpt_resp.status_code == 200, ckpt_resp.text
    assert ckpt_resp.json()["sim_time"] == pytest.approx(45.0)

    # Step 30.0s to t_target = 75.0 (crosses wave 1 at 65.0s -> cursor=2, next wave at 85.0s)
    step_75 = client.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "step", "step_seconds": 30.0},
    )
    assert step_75.status_code == 200, step_75.text
    assert step_75.json()["sim_time"] == pytest.approx(75.0)

    with runner.manager.db.unit_of_work() as uow:
        digest_75_ref = uow.states.compute_state_digest(runner.manager._active_state_id)
    cfg_75_ref = client.get("/api/simulation/default_warehouse/orders/config").json()
    tl_75_ref = client.get("/api/simulation/default_warehouse/orders/timeline").json()
    state_75_ref = client.get("/api/simulation/default_warehouse/state").json()

    assert cfg_75_ref["auto_mode"] == "exact_queue"
    assert cfg_75_ref["order_arrival_interval_s"] == 20.0
    assert cfg_75_ref["exact_wave_cursor"] == 2
    assert cfg_75_ref["remaining_exact_waves"] == 1
    assert cfg_75_ref["next_wave_sim_time"] == pytest.approx(85.0)

    # Step 30.0s to t=105.0 (crosses wave 2 at 85.0s -> exhausts queue & disables auto_generate_pios)
    step_105 = client.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "step", "step_seconds": 30.0},
    )
    assert step_105.status_code == 200, step_105.text
    assert step_105.json()["sim_time"] == pytest.approx(105.0)

    cfg_105 = client.get("/api/simulation/default_warehouse/orders/config").json()
    assert cfg_105["auto_generate_pios"] is False
    assert cfg_105["exact_wave_cursor"] == 3
    assert cfg_105["remaining_exact_waves"] == 0
    assert cfg_105["next_wave_sim_time"] is None

    # Further mutate config post-exhaustion and advance to t=110.0
    put_3_resp = client.put(
        "/api/simulation/default_warehouse/orders/config",
        json={
            "auto_generate_pios": True,
            "auto_mode": "statistical",
            "order_arrival_interval_s": 99.0,
        },
    )
    assert put_3_resp.status_code == 200, put_3_resp.text
    step_110 = client.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "step", "step_seconds": 5.0},
    )
    assert step_110.status_code == 200, step_110.text
    assert step_110.json()["sim_time"] == pytest.approx(110.0)

    # Rewind to t_target = 75.0 > t_ckpt (45.0): forces CP_MID_QUEUE restore + deterministic replay of wave 1
    rewind_resp = client.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "rewind", "target_sim_time": 75.0},
    )
    assert rewind_resp.status_code == 200, rewind_resp.text
    assert rewind_resp.json()["sim_time"] == pytest.approx(75.0)
    assert rewind_resp.json()["mode"] == "LIVE"

    with runner.manager.db.unit_of_work() as uow:
        digest_75_rew = uow.states.compute_state_digest(runner.manager._active_state_id)
    assert digest_75_rew == digest_75_ref

    cfg_75_rew = client.get("/api/simulation/default_warehouse/orders/config").json()
    tl_75_rew = client.get("/api/simulation/default_warehouse/orders/timeline").json()
    state_75_rew = client.get("/api/simulation/default_warehouse/state").json()

    assert cfg_75_rew["auto_mode"] == "exact_queue"
    assert cfg_75_rew["order_arrival_interval_s"] == 20.0
    assert cfg_75_rew["auto_generate_pios"] is True
    assert cfg_75_rew["exact_wave_cursor"] == 2
    assert cfg_75_rew["remaining_exact_waves"] == 1
    assert cfg_75_rew["next_wave_sim_time"] == pytest.approx(85.0)
    assert cfg_75_rew == cfg_75_ref

    assert tl_75_rew["total_orders"] == tl_75_ref["total_orders"]
    assert tl_75_rew["counts_by_stage"] == tl_75_ref["counts_by_stage"]
    assert tl_75_rew["orders"] == tl_75_ref["orders"]

    assert (
        state_75_rew["high_bay_zone"]["total_pallets"]
        == state_75_ref["high_bay_zone"]["total_pallets"]
    )
    assert (
        state_75_rew["scp_reserve_zone"]["current_trays"]
        == state_75_ref["scp_reserve_zone"]["current_trays"]
    )
    assert (
        state_75_rew["shipping_buffer_zone"]["completed_pallets_count"]
        == state_75_ref["shipping_buffer_zone"]["completed_pallets_count"]
    )
    assert state_75_rew["run_status"] == "PAUSED"
    assert {k: v for k, v in state_75_rew.items() if k != "run_status"} == {
        k: v for k, v in state_75_ref.items() if k != "run_status"
    }

    # Restart to GENESIS and confirm full initial state_digest and PIO config restoration
    restart_resp = client.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "restart"},
    )
    assert restart_resp.status_code == 200, restart_resp.text
    assert restart_resp.json()["sim_time"] == 0.0

    with runner.manager.db.unit_of_work() as uow:
        digest_genesis_rew = uow.states.compute_state_digest(runner.manager._active_state_id)
    assert digest_genesis_rew == genesis_digest

    cfg_genesis_rew = client.get("/api/simulation/default_warehouse/orders/config").json()
    assert cfg_genesis_rew["auto_mode"] == "statistical"
    assert cfg_genesis_rew["auto_generate_pios"] is True
    assert cfg_genesis_rew["exact_wave_cursor"] == 0
    assert cfg_genesis_rew["exact_wave_queue"] == []
    assert cfg_genesis_rew == genesis_cfg


def test_e2e_exact_orders_full_physical_flow_and_replay_scrub(client: TestClient) -> None:
    """Verifies exact orders execute end-to-end through all zones/corridors with valid REPLAY scrubbing."""
    load_resp = client.post("/api/profiles/load", json={"profile_name": "default_warehouse"})
    assert load_resp.status_code == 200, load_resp.text

    # Disable automatic waves so only manually triggered exact orders flow through the warehouse
    disable_resp = client.put(
        "/api/simulation/default_warehouse/orders/config",
        json={"auto_generate_pios": False},
    )
    assert disable_resp.status_code == 200, disable_resp.text
    disable_data = disable_resp.json()
    assert disable_data["auto_generate_pios"] is False
    assert disable_data["next_wave_sim_time"] is None

    # 1. Trigger multi-SKU exact order (satisfied from initial Picking Reserve)
    gen_resp = client.post(
        "/api/simulation/default_warehouse/orders/generate",
        json={
            "mode": "exact",
            "exact_orders": [
                {
                    "lines": [
                        {"item_number": "SKU-1001", "cases_needed": 3},
                        {"item_number": "SKU-3002", "cases_needed": 2},
                    ],
                    "simultaneous_items_picked": 2,
                    "planned_start_lead_time_s": 30.0,
                    "staging_slack_time_s": 600.0,
                }
            ],
        },
    )
    assert gen_resp.status_code == 200, gen_resp.text
    gen_data = gen_resp.json()
    assert gen_data["generated_count"] == 1
    pio_number = gen_data["pio_numbers"][0]

    transit_timestamps: list[float] = []
    mid_stage_timestamps: list[float] = []
    shipped_order_1: dict | None = None

    for _ in range(30):  # up to 1800.0s in 60.0s increments
        step_resp = client.post(
            "/api/simulation/default_warehouse/control",
            json={"action": "step", "step_seconds": 60.0},
        )
        assert step_resp.status_code == 200, step_resp.text
        snap = step_resp.json()
        t_now = snap["sim_time"]

        corridors = snap["corridors"]
        if (
            corridors["CORRIDOR_B"]["in_transit_lus"]
            or corridors["CORRIDOR_C"]["in_transit_lus"]
        ):
            transit_timestamps.append(t_now)

        tl_resp = client.get("/api/simulation/default_warehouse/orders/timeline")
        assert tl_resp.status_code == 200, tl_resp.text
        tl_data = tl_resp.json()
        if (
            tl_data["counts_by_stage"]["REPACKING"] > 0
            or tl_data["counts_by_stage"]["PICKING"] > 0
        ):
            mid_stage_timestamps.append(t_now)

        if tl_data["counts_by_stage"]["SHIPPED"] == 1:
            matching = [
                o for o in tl_data["orders"] if o["pio_number"] == pio_number
            ]
            assert len(matching) == 1
            if matching[0]["shipped_sim_time"] is not None:
                shipped_order_1 = matching[0]
                break

    assert shipped_order_1 is not None, "Expected exact order 1 to reach SHIPPED stage"
    assert shipped_order_1["shipped_sim_time"] is not None

    # Inspect exact PIO entity details and Zone 5 Shipping Buffer totals
    pio_detail_resp = client.get(
        f"/api/simulation/default_warehouse/entities/{pio_number}"
    )
    assert pio_detail_resp.status_code == 200, pio_detail_resp.text
    pio_detail = pio_detail_resp.json()
    assert pio_detail["entity_type"] == "PIO"
    assert pio_detail["general_info"]["status"] == "COMPLETED"
    assert pio_detail["general_info"]["total_cases_required"] == 5
    assert pio_detail["general_info"]["total_cases_picked"] == 5
    assert {
        item["item_number"]: (item["cases_required"], item["cases_picked"])
        for item in pio_detail["items"]
    } == {
        "SKU-1001": (3, 3),
        "SKU-3002": (2, 2),
    }

    z5_resp = client.get(
        "/api/simulation/default_warehouse/zones/ZONE_5_SHIPPING_BUFFER"
    )
    assert z5_resp.status_code == 200, z5_resp.text
    z5_metrics = z5_resp.json()["metrics"]
    assert z5_metrics["completed_pallets_count"] >= 1
    assert z5_metrics["total_cases_shipped"] >= 5

    # Verify historical REPLAY scrubbing via REST and WebSocket at observed mid-flight transit timestamp
    assert transit_timestamps or mid_stage_timestamps
    t_transit = (
        transit_timestamps[0]
        if transit_timestamps
        else mid_stage_timestamps[0]
    )

    replay_resp = client.get(
        f"/api/simulation/default_warehouse/state?sim_time={t_transit}"
    )
    assert replay_resp.status_code == 200, replay_resp.text
    replay_state = replay_resp.json()
    assert replay_state["mode"] == "REPLAY"
    assert replay_state["sim_time"] == pytest.approx(t_transit)
    for cid, corridor in replay_state["corridors"].items():
        for lu in corridor["in_transit_lus"]:
            assert 0.0 <= lu["progress"] <= 1.0, (
                f"Progress {lu['progress']} out of [0.0, 1.0] in {cid}"
            )
    if transit_timestamps:
        assert (
            replay_state["corridors"]["CORRIDOR_B"]["in_transit_lus"]
            or replay_state["corridors"]["CORRIDOR_C"]["in_transit_lus"]
        )

    with client.websocket_connect("/ws/simulation/default_warehouse") as ws:
        _ = ws.receive_json()
        ws.send_json({"action": "scrub", "sim_time": t_transit})
        ws_replay = ws.receive_json()
        assert ws_replay["mode"] == "REPLAY"
        assert ws_replay["sim_time"] == pytest.approx(t_transit)

        ws.send_json({"action": "live"})
        ws_live = ws.receive_json()
        assert ws_live["mode"] == "LIVE"

    # 2. Trigger a second exact order exceeding remaining SKU-3002 reserve (8 cases left -> needs 12)
    # to force full upstream RPO -> CORRIDOR_B -> ZONE_3_SCP_RESERVE -> CORRIDOR_C -> ZONE_4_PICKING -> CORRIDOR_D -> ZONE_5_SHIPPING_BUFFER flow
    gen_resp_2 = client.post(
        "/api/simulation/default_warehouse/orders/generate",
        json={
            "mode": "exact",
            "exact_orders": [
                {
                    "lines": [{"item_number": "SKU-3002", "cases_needed": 12}],
                    "simultaneous_items_picked": 1,
                    "planned_start_lead_time_s": 30.0,
                    "staging_slack_time_s": 900.0,
                }
            ],
        },
    )
    assert gen_resp_2.status_code == 200, gen_resp_2.text
    assert gen_resp_2.json()["generated_count"] == 1
    pio_number_2 = gen_resp_2.json()["pio_numbers"][0]

    corridor_b_timestamps: list[float] = []
    observed_repacking = False
    observed_corridor_c = False
    observed_corridor_d = False
    shipped_order_2: dict | None = None

    for _ in range(120):  # up to +1800.0s in 15.0s increments so all corridors/stages are sampled
        step_resp = client.post(
            "/api/simulation/default_warehouse/control",
            json={"action": "step", "step_seconds": 15.0},
        )
        assert step_resp.status_code == 200, step_resp.text
        snap = step_resp.json()
        t_now = snap["sim_time"]
        corridors = snap["corridors"]

        if corridors["CORRIDOR_B"]["in_transit_lus"]:
            corridor_b_timestamps.append(t_now)
        if corridors["CORRIDOR_C"]["in_transit_lus"]:
            observed_corridor_c = True
        if corridors["CORRIDOR_D"]["in_transit_lus"]:
            observed_corridor_d = True

        tl_resp = client.get("/api/simulation/default_warehouse/orders/timeline")
        assert tl_resp.status_code == 200, tl_resp.text
        tl_data = tl_resp.json()
        if tl_data["counts_by_stage"]["REPACKING"] > 0:
            observed_repacking = True

        if tl_data["counts_by_stage"]["SHIPPED"] == 2:
            matching_2 = [
                o for o in tl_data["orders"] if o["pio_number"] == pio_number_2
            ]
            assert len(matching_2) == 1
            if matching_2[0]["shipped_sim_time"] is not None:
                shipped_order_2 = matching_2[0]
                break

    assert observed_repacking, "Expected exact order 2 to trigger RPO repacking in Zone 2"
    assert corridor_b_timestamps, "Expected exact order 2 trays to transit CORRIDOR_B"
    assert observed_corridor_c, "Expected exact order 2 trays to transit CORRIDOR_C"
    assert observed_corridor_d, "Expected exact order 2 pallet to transit CORRIDOR_D"
    assert shipped_order_2 is not None, "Expected exact order 2 to reach SHIPPED stage"
    assert shipped_order_2["repacking_start_time"] is not None
    assert shipped_order_2["picking_start_time"] is not None
    assert shipped_order_2["shipped_sim_time"] is not None

    pio_2_detail = client.get(
        f"/api/simulation/default_warehouse/entities/{pio_number_2}"
    ).json()
    assert pio_2_detail["general_info"]["status"] == "COMPLETED"
    assert pio_2_detail["general_info"]["total_cases_required"] == 12
    assert pio_2_detail["general_info"]["total_cases_picked"] == 12
    assert {
        item["item_number"]: (item["cases_required"], item["cases_picked"])
        for item in pio_2_detail["items"]
    } == {"SKU-3002": (12, 12)}

    z5_after_2 = client.get(
        "/api/simulation/default_warehouse/zones/ZONE_5_SHIPPING_BUFFER"
    ).json()["metrics"]
    assert z5_after_2["completed_pallets_count"] >= 2
    assert z5_after_2["total_cases_shipped"] >= 17

    # Also validate REPLAY scrub during CORRIDOR_B transit
    t_corridor_b = corridor_b_timestamps[0]
    replay_b = client.get(
        f"/api/simulation/default_warehouse/state?sim_time={t_corridor_b}"
    ).json()
    assert replay_b["mode"] == "REPLAY"
    assert len(replay_b["corridors"]["CORRIDOR_B"]["in_transit_lus"]) > 0
    for lu in replay_b["corridors"]["CORRIDOR_B"]["in_transit_lus"]:
        assert 0.0 <= lu["progress"] <= 1.0


def test_e2e_multi_rpo_order_timeline_instances(client: TestClient) -> None:
    """Verifies a multi-SKU PIO forcing multiple RPOs emits non-collapsed REPACKING instances and separate SHIPPING/SHIPPED stages."""
    load_resp = client.post("/api/profiles/load", json={"profile_name": "default_warehouse"})
    assert load_resp.status_code == 200, load_resp.text

    # Disable automatic waves so only the exact test PIO consumes initial Picking Reserve stock
    disable_resp = client.put(
        "/api/simulation/default_warehouse/orders/config",
        json={"auto_generate_pios": False},
    )
    assert disable_resp.status_code == 200, disable_resp.text
    assert disable_resp.json()["auto_generate_pios"] is False

    # SKU-1001 starts with 20 reserve cases; SKU-1003 starts with 15 reserve cases.
    # Requesting 24 + 18 fits CUB-EURO-PALLET-STD and forces 2 separate RepackingOrders.
    gen_resp = client.post(
        "/api/simulation/default_warehouse/orders/generate",
        json={
            "mode": "exact",
            "exact_orders": [
                {
                    "lines": [
                        {"item_number": "SKU-1001", "cases_needed": 24},
                        {"item_number": "SKU-1003", "cases_needed": 18},
                    ],
                    "simultaneous_items_picked": 2,
                    "planned_start_lead_time_s": 30.0,
                    "staging_slack_time_s": 900.0,
                }
            ],
        },
    )
    assert gen_resp.status_code == 200, gen_resp.text
    gen_data = gen_resp.json()
    assert gen_data["generated_count"] == 1
    pio_number = gen_data["pio_numbers"][0]

    mid_flight_repacking_order: dict | None = None
    mid_flight_repacking_time: float | None = None
    mid_flight_shipping_order: dict | None = None
    shipped_order: dict | None = None
    final_timeline_payload: dict | None = None

    for _ in range(120):  # bounded up to 1800.0s in deterministic 15.0s increments
        step_resp = client.post(
            "/api/simulation/default_warehouse/control",
            json={"action": "step", "step_seconds": 15.0},
        )
        assert step_resp.status_code == 200, step_resp.text
        snap = step_resp.json()
        t_now = snap["sim_time"]

        tl_resp = client.get("/api/simulation/default_warehouse/orders/timeline")
        assert tl_resp.status_code == 200, tl_resp.text
        tl_data = tl_resp.json()

        matching = [o for o in tl_data["orders"] if o["pio_number"] == pio_number]
        assert len(matching) == 1
        order = matching[0]

        repacking_now = [s for s in order["stages"] if s["stage"] == "REPACKING"]
        if (
            order["lifecycle_stage"] == "REPACKING"
            or any(s["status"] == "ACTIVE" for s in repacking_now)
        ):
            if mid_flight_repacking_order is None or len(repacking_now) >= len(
                [
                    s
                    for s in mid_flight_repacking_order["stages"]
                    if s["stage"] == "REPACKING"
                ]
            ):
                mid_flight_repacking_order = order
                mid_flight_repacking_time = t_now

        if order["lifecycle_stage"] == "SHIPPING" and mid_flight_shipping_order is None:
            mid_flight_shipping_order = order

        if order["lifecycle_stage"] == "SHIPPED":
            shipped_order = order
            final_timeline_payload = tl_data
            break

        if t_now >= 1800.0:
            break

    assert mid_flight_repacking_order is not None, (
        "Expected to observe active REPACKING stage in mid-flight /orders/timeline"
    )
    assert mid_flight_repacking_time is not None
    mid_repacking_stages = [
        s for s in mid_flight_repacking_order["stages"] if s["stage"] == "REPACKING"
    ]
    assert len(mid_repacking_stages) >= 2
    assert len({s["instance_id"] for s in mid_repacking_stages}) == len(
        mid_repacking_stages
    )
    assert any(s["status"] == "ACTIVE" for s in mid_repacking_stages)

    if mid_flight_shipping_order is not None:
        mid_shipping_stages = [
            s for s in mid_flight_shipping_order["stages"] if s["stage"] == "SHIPPING"
        ]
        mid_shipped_stages = [
            s for s in mid_flight_shipping_order["stages"] if s["stage"] == "SHIPPED"
        ]
        assert len(mid_shipping_stages) >= 1
        assert mid_shipping_stages[0]["status"] == "ACTIVE"
        assert len(mid_shipped_stages) == 0

    assert shipped_order is not None, "Expected multi-SKU exact PIO to reach SHIPPED"
    assert final_timeline_payload is not None
    assert shipped_order["linked_rpo_count"] >= 2

    repacking_stages = [
        s for s in shipped_order["stages"] if s["stage"] == "REPACKING"
    ]
    assert len(repacking_stages) >= 2
    assert len({s["instance_id"] for s in repacking_stages}) == len(repacking_stages)
    assert len({s["entity_code"] for s in repacking_stages}) == len(repacking_stages)
    for st in repacking_stages:
        assert st["instance_id"]
        assert st["entity_code"]
        assert st["entity_id"] is not None
        UUID(st["entity_id"])
        assert st["status"] == "COMPLETED"
        assert st["start_sim_time"] is not None
        assert st["end_sim_time"] is not None
        assert st["end_sim_time"] >= st["start_sim_time"]
        assert st["duration_s"] is not None and st["duration_s"] >= 0.0

    shipping_stages = [s for s in shipped_order["stages"] if s["stage"] == "SHIPPING"]
    shipped_stages = [s for s in shipped_order["stages"] if s["stage"] == "SHIPPED"]
    assert len(shipping_stages) >= 1
    assert len(shipped_stages) == 1
    for sh_st in shipping_stages:
        assert sh_st["status"] == "COMPLETED"
        assert sh_st["instance_id"]
        assert sh_st["entity_code"]
        assert sh_st["entity_id"] is not None
        UUID(sh_st["entity_id"])
        assert sh_st["start_sim_time"] is not None
        assert sh_st["end_sim_time"] is not None
        assert sh_st["end_sim_time"] >= sh_st["start_sim_time"]
    assert shipped_stages[0]["status"] == "COMPLETED"
    assert shipped_stages[0]["duration_s"] == 0.0
    assert (
        shipped_stages[0]["start_sim_time"]
        == shipped_stages[0]["end_sim_time"]
        == shipped_order["shipped_sim_time"]
    )

    # Verify explicit state_id query parity + REPLAY /state query at mid-flight REPACKING timestamp
    state_tl_resp = client.get(
        f"/api/simulation/default_warehouse/orders/timeline?state_id={final_timeline_payload['state_id']}"
    )
    assert state_tl_resp.status_code == 200, state_tl_resp.text
    state_tl_order = next(
        o for o in state_tl_resp.json()["orders"] if o["pio_number"] == pio_number
    )
    assert state_tl_order == shipped_order

    replay_resp = client.get(
        f"/api/simulation/default_warehouse/state?sim_time={mid_flight_repacking_time}"
    )
    assert replay_resp.status_code == 200, replay_resp.text
    replay_state = replay_resp.json()
    assert replay_state["mode"] == "REPLAY"
    assert replay_state["sim_time"] == pytest.approx(mid_flight_repacking_time)

    # Verify deep PIO entity inspection lineage
    pio_detail_resp = client.get(
        f"/api/simulation/default_warehouse/entities/{pio_number}"
    )
    assert pio_detail_resp.status_code == 200, pio_detail_resp.text
    pio_detail = pio_detail_resp.json()
    assert pio_detail["entity_type"] == "PIO"
    assert pio_detail["general_info"]["status"] == "COMPLETED"
    assert len(pio_detail["order_lineage"]["linked_rpos"]) >= 2
    assert len(pio_detail["order_lineage"]["shipping_tpos"]) >= 1
    assert {
        r["rpo_number"] for r in pio_detail["order_lineage"]["linked_rpos"]
    } == {s["entity_code"] for s in repacking_stages}




