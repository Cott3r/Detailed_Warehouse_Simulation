"""Comprehensive test suite for FastAPI REST API endpoints."""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest
from fastapi import FastAPI
from starlette.testclient import TestClient

from warehouse_sim.backend.routes import api_router
from warehouse_sim.backend.runtime import RunnerRegistry


@pytest.fixture
def client(tmp_path: Path):
    """Provides a TestClient initialized with an isolated SQLite database."""
    db_file = tmp_path / f"test_api_{uuid4().hex[:8]}.db"
    db_url = f"sqlite:///{db_file}"
    config_dir = Path("warehouse_sim/config").resolve()

    registry = RunnerRegistry(db_url=db_url, config_dir=config_dir)
    app = FastAPI(title="WarehouseSim Test App")
    app.state.registry = registry
    app.include_router(api_router)

    with TestClient(app) as test_client:
        yield test_client

    registry.shutdown()


def test_get_profiles(client: TestClient) -> None:
    """Verifies that GET /api/profiles returns discovered YAML configurations."""
    resp = client.get("/api/profiles")
    assert resp.status_code == 200
    data = resp.json()
    assert isinstance(data, list)
    profile_names = [p["profile_name"] for p in data]
    assert "default_warehouse" in profile_names


def test_load_profile(client: TestClient) -> None:
    """Verifies profile initialization and snapshot creation."""
    # Successful profile initialization
    resp = client.post("/api/profiles/load", json={"profile_name": "default_warehouse"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["profile_name"] == "default_warehouse"
    assert data["run_status"] == "INITIALIZED"
    assert data["sim_time"] == 0.0
    assert data["high_bay_zone"]["zone_id"] == "ZONE_1_HIGH_BAY"
    assert len(data["repacking_stations"]) > 0
    assert len(data["picking_stations"]) > 0

    # Path traversal protection
    resp_bad = client.post(
        "/api/profiles/load",
        json={"profile_name": "default_warehouse", "yaml_path": "/etc/passwd"},
    )
    assert resp_bad.status_code == 400

    # Missing profile
    resp_missing = client.post(
        "/api/profiles/load",
        json={"profile_name": "non_existent_profile_xyz"},
    )
    assert resp_missing.status_code == 404


def test_control_lifecycle(client: TestClient) -> None:
    """Tests lifecycle actions (set_speed, step, save_state, rewind, restart)."""
    # Initialize profile
    client.post("/api/profiles/load", json={"profile_name": "default_warehouse"})

    # Set speed
    resp = client.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "set_speed", "speed": 5.0},
    )
    assert resp.status_code == 200
    assert resp.json()["speed_multiplier"] == 5.0

    # Step simulation
    resp = client.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "step", "step_seconds": 10.0},
    )
    assert resp.status_code == 200
    assert resp.json()["sim_time"] >= 10.0

    # Save state checkpoint
    resp = client.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "save_state", "checkpoint_name": "test_ckpt_manual"},
    )
    assert resp.status_code == 200

    # Rewind to t=0.0
    resp = client.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "rewind", "target_sim_time": 0.0},
    )
    assert resp.status_code == 200
    assert resp.json()["sim_time"] == 0.0

    # Restart state back to GENESIS
    resp = client.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "restart"},
    )
    assert resp.status_code == 200
    assert resp.json()["sim_time"] == 0.0


def test_control_conflict_error(client: TestClient) -> None:
    """Verifies that attempting to step a running simulation returns HTTP 409 Conflict."""
    client.post("/api/profiles/load", json={"profile_name": "default_warehouse"})

    # Start simulation running
    start_resp = client.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "start"},
    )
    assert start_resp.status_code == 200

    # Attempt to step while running
    step_resp = client.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "step", "step_seconds": 10.0},
    )
    assert step_resp.status_code == 409
    assert "pause() first" in step_resp.json()["detail"]

    # Pause simulation to clean up thread
    client.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "pause"},
    )


def test_control_invalid_speed(client: TestClient) -> None:
    """Verifies that invalid speeds outside [0.1, 10000.0] return HTTP 422."""
    client.post("/api/profiles/load", json={"profile_name": "default_warehouse"})

    # Speed < 0.1
    resp_low = client.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "set_speed", "speed": 0.05},
    )
    assert resp_low.status_code == 422

    # Speed > 10000.0
    resp_high = client.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "set_speed", "speed": 20000.0},
    )
    assert resp_high.status_code == 422


def test_generate_orders(client: TestClient) -> None:
    """Verifies dynamic generation of Picking Orders with custom parameters."""
    client.post("/api/profiles/load", json={"profile_name": "default_warehouse"})

    # Step simulation forward slightly
    client.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "step", "step_seconds": 1.0},
    )

    resp = client.post(
        "/api/simulation/default_warehouse/orders/generate",
        json={
            "count": 5,
            "avg_items_needed": 3.0,
            "simultaneous_items_picked": 2,
            "avg_cases_per_item": 2.0,
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["generated_count"] == 5
    assert len(data["pio_numbers"]) == 5
    assert "snapshot" in data
    assert data["snapshot"]["run_status"] is not None


def test_get_state_live_and_replay(client: TestClient) -> None:
    """Verifies live snapshot vs historical point-in-time reconstruction."""
    client.post("/api/profiles/load", json={"profile_name": "default_warehouse"})

    # Step simulation forward 25.0 seconds
    client.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "step", "step_seconds": 25.0},
    )

    # 1. Live snapshot
    resp_live = client.get("/api/simulation/default_warehouse/state")
    assert resp_live.status_code == 200
    data_live = resp_live.json()
    assert data_live["mode"] == "LIVE"
    assert data_live["sim_time"] >= 25.0

    # 2. Historical reconstructed snapshot at sim_time=0.0
    resp_replay = client.get("/api/simulation/default_warehouse/state?sim_time=0.0")
    assert resp_replay.status_code == 200
    data_replay = resp_replay.json()
    assert data_replay["mode"] == "REPLAY"
    assert data_replay["sim_time"] == 0.0

    # 3. Negative sim_time rejected
    resp_neg = client.get("/api/simulation/default_warehouse/state?sim_time=-5.0")
    assert resp_neg.status_code == 422


def test_get_timeline(client: TestClient) -> None:
    """Verifies retrieval of timeline series data and markers."""
    client.post("/api/profiles/load", json={"profile_name": "default_warehouse"})

    # Step simulation forward
    client.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "step", "step_seconds": 15.0},
    )

    resp = client.get("/api/simulation/default_warehouse/timeline?max_points=50")
    assert resp.status_code == 200
    data = resp.json()
    assert "series" in data
    assert "markers" in data
    assert data["current_sim_time"] >= 15.0
    assert len(data["series"]) > 0
    assert any(m["marker_type"] == "CHECKPOINT" for m in data["markers"])


def test_inspect_entity(client: TestClient) -> None:
    """Verifies deep inspection of stations, zones, loading units, and 404 for unknown entities."""
    client.post("/api/profiles/load", json={"profile_name": "default_warehouse"})
    client.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "step", "step_seconds": 5.0},
    )

    # 1. Station lookup by station_code
    resp_st = client.get("/api/simulation/default_warehouse/entities/RS-ROBOT-01")
    assert resp_st.status_code == 200
    st_data = resp_st.json()
    assert st_data["entity_type"] == "STATION"
    assert st_data["name"] == "RS-ROBOT-01"
    assert "operator_type" in st_data["general_info"]
    assert st_data["general_info"]["station_code"] == "RS-ROBOT-01"

    # 2. Zone lookup by alias
    resp_zone = client.get("/api/simulation/default_warehouse/entities/ZONE_1_HIGH_BAY")
    assert resp_zone.status_code == 200
    zn_data = resp_zone.json()
    assert zn_data["entity_type"] == "ZONE"
    assert "High Bay" in zn_data["name"]

    # 3. Loading unit lookup by barcode
    snap_resp = client.get("/api/simulation/default_warehouse/state")
    pallets = snap_resp.json()["high_bay_zone"]["sample_lus"]
    assert len(pallets) > 0
    test_barcode = pallets[0]["lu_barcode"]

    resp_lu = client.get(f"/api/simulation/default_warehouse/entities/{test_barcode}")
    assert resp_lu.status_code == 200
    lu_data = resp_lu.json()
    assert lu_data["entity_type"] == "LU"
    assert lu_data["name"] == test_barcode
    assert "loading_aid_name" in lu_data["general_info"]
    assert lu_data["cubature"] is not None
    assert len(lu_data["items"]) > 0

    # 4. Unknown entity lookup
    resp_missing = client.get("/api/simulation/default_warehouse/entities/UNKNOWN_NON_EXISTENT")
    assert resp_missing.status_code == 404
    assert resp_missing.json()["detail"] == "Entity not found"
