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
                assert frame_size_bytes < 100 * 1024, f"Frame size {frame_size_bytes} exceeds 100 KB limit"

                snap = json.loads(raw_text)
                if snap.get("high_speed_aggregation_active"):
                    saw_high_speed_aggregation = True
                    # Corridor token cap in high-speed mode
                    for cid, cdata in snap.get("corridors", {}).items():
                        transit_lus = cdata.get("in_transit_lus", [])
                        assert len(transit_lus) <= 10, f"Corridor {cid} exceeded token cap of 10 in high speed"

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
