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


def test_get_zone_detail_all_five_zones(client: TestClient) -> None:
    """Verifies uncapped Zone details for all 5 warehouse zones."""
    client.post("/api/profiles/load", json={"profile_name": "default_warehouse"})

    # Zone 1: High Bay
    resp_z1 = client.get("/api/simulation/default_warehouse/zones/ZONE_1_HIGH_BAY")
    assert resp_z1.status_code == 200
    z1_data = resp_z1.json()
    assert z1_data["zone_id"] == "ZONE_1_HIGH_BAY"
    assert z1_data["zone_name"] == "High Bay Pallet Reserve"
    assert len(z1_data["stationary_lus"]) > 0
    assert len(z1_data["sku_breakdown"]) > 0
    assert z1_data["total_lus_count"] == len(z1_data["stationary_lus"])
    assert z1_data["metrics"]["total_pallets"] > 0
    assert len(z1_data["outbound_queues"]) == 1

    # Zone 2: Repacking
    resp_z2 = client.get("/api/simulation/default_warehouse/zones/ZONE_2_REPACKING")
    assert resp_z2.status_code == 200
    z2_data = resp_z2.json()
    assert z2_data["zone_id"] == "ZONE_2_REPACKING"
    assert z2_data["zone_name"] == "Repacking Stations"
    assert len(z2_data["stations"]) == 3  # 2 robots + 1 worker in default_warehouse
    robot_stations = [s for s in z2_data["stations"] if s["operator_type"] == "ROBOT"]
    worker_stations = [s for s in z2_data["stations"] if s["operator_type"] == "WORKER"]
    assert len(robot_stations) == 2
    assert len(worker_stations) == 1
    for st in z2_data["stations"]:
        assert st["station_type"] == "REPACKING"
        assert "status" in st
    assert len(z2_data["inbound_queues"]) == 1
    assert len(z2_data["outbound_queues"]) == 2

    # Zone 3: SCP Reserve
    resp_z3 = client.get("/api/simulation/default_warehouse/zones/ZONE_3_SCP_RESERVE")
    assert resp_z3.status_code == 200
    z3_data = resp_z3.json()
    assert z3_data["zone_id"] == "ZONE_3_SCP_RESERVE"
    assert z3_data["zone_name"] == "SCP Picking Reserve"
    assert "hours_of_supply" in z3_data["metrics"]
    assert "health_level" in z3_data["metrics"]
    assert len(z3_data["stationary_lus"]) > 0
    assert z3_data["total_lus_count"] == len(z3_data["stationary_lus"])
    assert len(z3_data["inbound_queues"]) == 1
    assert len(z3_data["outbound_queues"]) == 1

    # Zone 4: Picking
    resp_z4 = client.get("/api/simulation/default_warehouse/zones/ZONE_4_PICKING")
    assert resp_z4.status_code == 200
    z4_data = resp_z4.json()
    assert z4_data["zone_id"] == "ZONE_4_PICKING"
    assert z4_data["zone_name"] == "Picking Stations"
    assert len(z4_data["stations"]) == 2  # picking_robot.count == 2
    for st in z4_data["stations"]:
        assert st["station_type"] == "PICKING"
        assert st["operator_type"] == "ROBOT"
        assert "status" in st
    assert len(z4_data["inbound_queues"]) == 1
    assert len(z4_data["outbound_queues"]) == 1

    # Zone 5: Shipping Buffer
    resp_z5 = client.get("/api/simulation/default_warehouse/zones/ZONE_5_SHIPPING_BUFFER")
    assert resp_z5.status_code == 200
    z5_data = resp_z5.json()
    assert z5_data["zone_id"] == "ZONE_5_SHIPPING_BUFFER"
    assert z5_data["zone_name"] == "Shipping Buffer"
    assert "completed_pallets_count" in z5_data["metrics"]
    assert "on_time_pct" in z5_data["metrics"]
    assert len(z5_data["inbound_queues"]) == 1


def test_get_zone_detail_aliases(client: TestClient) -> None:
    """Verifies that friendly zone aliases map to canonical zone IDs."""
    client.post("/api/profiles/load", json={"profile_name": "default_warehouse"})

    alias_expectations = {
        "high_bay": "ZONE_1_HIGH_BAY",
        "repacking": "ZONE_2_REPACKING",
        "scp_reserve": "ZONE_3_SCP_RESERVE",
        "picking": "ZONE_4_PICKING",
        "shipping": "ZONE_5_SHIPPING_BUFFER",
    }
    for alias, canonical_id in alias_expectations.items():
        resp = client.get(f"/api/simulation/default_warehouse/zones/{alias}")
        assert resp.status_code == 200, f"Alias {alias} failed with status {resp.status_code}"
        data = resp.json()
        assert data["zone_id"] == canonical_id


def test_get_zone_detail_unknown_zone(client: TestClient) -> None:
    """Verifies that unknown zone_id or profile_id returns HTTP 404."""
    client.post("/api/profiles/load", json={"profile_name": "default_warehouse"})

    # Unknown zone
    resp = client.get("/api/simulation/default_warehouse/zones/unknown_zone_xyz")
    assert resp.status_code == 404
    assert "Unknown zone_id" in resp.json()["detail"]

    # Unknown profile
    resp_profile = client.get("/api/simulation/non_existent_profile/zones/ZONE_1_HIGH_BAY")
    assert resp_profile.status_code == 404
    assert "not found" in resp_profile.json()["detail"].lower()


def test_get_zone_detail_replay_sim_time(client: TestClient) -> None:
    """Verifies point-in-time zone reconstruction via sim_time query param."""
    client.post("/api/profiles/load", json={"profile_name": "default_warehouse"})
    client.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "step", "step_seconds": 15.0},
    )

    # Reconstruct at sim_time=0.0
    resp_0 = client.get("/api/simulation/default_warehouse/zones/ZONE_1_HIGH_BAY?sim_time=0.0")
    assert resp_0.status_code == 200
    data_0 = resp_0.json()
    assert data_0["sim_time"] == 0.0

    # Negative sim_time rejected with 422
    resp_neg = client.get("/api/simulation/default_warehouse/zones/ZONE_1_HIGH_BAY?sim_time=-5.0")
    assert resp_neg.status_code == 422
    assert "sim_time" in resp_neg.json()["detail"]


def test_get_order_timeline_success(client: TestClient) -> None:
    """Verifies that GET /api/simulation/{profile_id}/orders/timeline returns valid continuous stage spans."""
    client.post("/api/profiles/load", json={"profile_name": "default_warehouse"})
    client.post(
        "/api/simulation/default_warehouse/orders/generate",
        json={"count": 5},
    )

    resp = client.get("/api/simulation/default_warehouse/orders/timeline")
    assert resp.status_code == 200
    data = resp.json()

    assert data["profile_id"] == "default_warehouse"
    assert data["total_orders"] >= 5
    assert data["filtered_orders_count"] == data["total_orders"]
    for stage_key in ["PLANNED", "REPACKING", "PICKING", "SHIPPED", "BLOCKED"]:
        assert stage_key in data["counts_by_stage"]

    assert len(data["orders"]) >= 5
    for order in data["orders"]:
        assert order["pio_number"].startswith("PIO-")
        assert order["lifecycle_stage"] in ["PLANNED", "REPACKING", "PICKING", "SHIPPING", "SHIPPED", "BLOCKED"]
        assert len(order["stages"]) >= 1
        assert order["created_sim_time"] is not None
        assert order["planned_start_time"] is not None
        assert order["planned_finish_time"] >= order["planned_start_time"]
        assert order["latest_finish_time"] >= order["planned_finish_time"]
        assert order["total_cases_required"] >= 1
        assert order["sku_count"] >= 1
        # Validate stages continuity
        for st in order["stages"]:
            assert st["stage"] in ["PLANNED", "REPACKING", "PICKING", "SHIPPING", "SHIPPED", "BLOCKED"]
            assert st["status"] in ["PENDING", "ACTIVE", "COMPLETED", "BLOCKED"]


def test_get_order_timeline_stage_filter(client: TestClient) -> None:
    """Verifies that ?stage=... filters returned orders by lifecycle stage."""
    client.post("/api/profiles/load", json={"profile_name": "default_warehouse"})
    client.post(
        "/api/simulation/default_warehouse/orders/generate",
        json={"count": 5},
    )

    resp = client.get("/api/simulation/default_warehouse/orders/timeline?stage=PLANNED")
    assert resp.status_code == 200
    data = resp.json()
    assert data["filtered_orders_count"] <= data["total_orders"]
    for order in data["orders"]:
        assert order["lifecycle_stage"] == "PLANNED"


def test_get_order_timeline_pagination(client: TestClient) -> None:
    """Verifies pagination via limit and offset parameters."""
    client.post("/api/profiles/load", json={"profile_name": "default_warehouse"})
    client.post(
        "/api/simulation/default_warehouse/orders/generate",
        json={"count": 5},
    )

    resp_p1 = client.get("/api/simulation/default_warehouse/orders/timeline?limit=2&offset=0")
    assert resp_p1.status_code == 200
    data_p1 = resp_p1.json()
    assert len(data_p1["orders"]) == 2

    resp_p2 = client.get("/api/simulation/default_warehouse/orders/timeline?limit=2&offset=2")
    assert resp_p2.status_code == 200
    data_p2 = resp_p2.json()
    assert len(data_p2["orders"]) == 2

    ids_p1 = {o["pio_id"] for o in data_p1["orders"]}
    ids_p2 = {o["pio_id"] for o in data_p2["orders"]}
    assert ids_p1.isdisjoint(ids_p2)


def test_get_order_timeline_unknown_profile(client: TestClient) -> None:
    """Verifies HTTP 404 when querying an unknown profile."""
    resp = client.get("/api/simulation/non_existent_profile_xyz/orders/timeline")
    assert resp.status_code == 404
    assert "not found" in resp.json()["detail"].lower()


def test_get_zone_detail_active_repacking_and_picking_stations(client: TestClient) -> None:
    """Verifies Zone 2 & Zone 4 return HTTP 200 with valid order_details when stations are active."""
    load_resp = client.post("/api/profiles/load", json={"profile_name": "default_warehouse"})
    assert load_resp.status_code == 200

    gen_resp = client.post(
        "/api/simulation/default_warehouse/orders/generate",
        json={"count": 10},
    )
    assert gen_resp.status_code == 200

    repacking_active_time: float | None = None
    picking_active_time: float | None = None

    for _ in range(30):
        step_resp = client.post(
            "/api/simulation/default_warehouse/control",
            json={"action": "step", "step_seconds": 60.0},
        )
        assert step_resp.status_code == 200

        z2_resp = client.get("/api/simulation/default_warehouse/zones/ZONE_2_REPACKING")
        assert z2_resp.status_code == 200, z2_resp.text
        z2_data = z2_resp.json()
        active_z2 = [st for st in z2_data["stations"] if st["active_order_id"] is not None]
        if active_z2 and repacking_active_time is None:
            st = active_z2[0]
            details = st["order_details"]
            assert details is not None
            assert isinstance(details["layers_completed"], int)
            assert isinstance(details["cases_yielded"], int)
            assert details["layers_to_repack"] >= 1
            assert details["cases_to_yield"] >= 0
            ent_resp = client.get(
                f"/api/simulation/default_warehouse/entities/{st['active_order_id']}"
            )
            assert ent_resp.status_code == 200
            repacking_active_time = z2_data["sim_time"]

        z4_resp = client.get("/api/simulation/default_warehouse/zones/ZONE_4_PICKING")
        assert z4_resp.status_code == 200, z4_resp.text
        z4_data = z4_resp.json()
        active_z4 = [st for st in z4_data["stations"] if st["active_order_id"] is not None]
        if active_z4 and picking_active_time is None:
            st = active_z4[0]
            details = st["order_details"]
            assert details is not None
            assert isinstance(details["cases_picked"], int)
            assert isinstance(details["cases_required"], int)
            assert details.get("customer_number") is None
            ent_resp = client.get(
                f"/api/simulation/default_warehouse/entities/{st['active_order_id']}"
            )
            assert ent_resp.status_code == 200
            picking_active_time = z4_data["sim_time"]

        if repacking_active_time is not None and picking_active_time is not None:
            break

    assert repacking_active_time is not None, "Expected at least one active Repacking station"
    assert picking_active_time is not None, "Expected at least one active Picking station"

    # Verify historical replay reconstruction (?sim_time=...) at active timestamps
    z2_replay = client.get(
        f"/api/simulation/default_warehouse/zones/ZONE_2_REPACKING?sim_time={repacking_active_time}"
    )
    assert z2_replay.status_code == 200
    assert z2_replay.json()["sim_time"] == repacking_active_time

    z4_replay = client.get(
        f"/api/simulation/default_warehouse/zones/ZONE_4_PICKING?sim_time={picking_active_time}"
    )
    assert z4_replay.status_code == 200
    assert z4_replay.json()["sim_time"] == picking_active_time


def test_high_throughput_profile_zones_and_order_timeline(client: TestClient) -> None:
    """Verifies high_throughput_warehouse corridor lanes, all 5 zones, and order timeline parity."""
    load_resp = client.post(
        "/api/profiles/load", json={"profile_name": "high_throughput_warehouse"}
    )
    assert load_resp.status_code == 200
    load_data = load_resp.json()
    assert load_data["profile_name"] == "high_throughput_warehouse"
    assert load_data["corridors"]["CORRIDOR_B"]["lane_count"] == 11
    assert load_data["corridors"]["CORRIDOR_C"]["lane_count"] == 10

    gen_resp = client.post(
        "/api/simulation/high_throughput_warehouse/orders/generate",
        json={"count": 4},
    )
    assert gen_resp.status_code == 200
    assert gen_resp.json()["generated_count"] == 4

    step_resp = client.post(
        "/api/simulation/high_throughput_warehouse/control",
        json={"action": "step", "step_seconds": 10.0},
    )
    assert step_resp.status_code == 200
    assert step_resp.json()["sim_time"] >= 10.0

    # Zone 1: High Bay (18 distinct SKUs)
    z1_resp = client.get(
        "/api/simulation/high_throughput_warehouse/zones/ZONE_1_HIGH_BAY"
    )
    assert z1_resp.status_code == 200
    z1 = z1_resp.json()
    assert z1["zone_id"] == "ZONE_1_HIGH_BAY"
    assert len(z1["sku_breakdown"]) == 18
    assert len({item["item_number"] for item in z1["sku_breakdown"]}) == 18
    assert z1["total_lus_count"] == len(z1["stationary_lus"])

    # Zone 2: Repacking (11 stations: 8 ROBOT + 3 WORKER)
    z2_resp = client.get(
        "/api/simulation/high_throughput_warehouse/zones/ZONE_2_REPACKING"
    )
    assert z2_resp.status_code == 200
    z2 = z2_resp.json()
    assert z2["zone_id"] == "ZONE_2_REPACKING"
    assert len(z2["stations"]) == 11
    assert len([s for s in z2["stations"] if s["operator_type"] == "ROBOT"]) == 8
    assert len([s for s in z2["stations"] if s["operator_type"] == "WORKER"]) == 3
    assert z2["metrics"]["total_stations"] == 11
    assert z2["metrics"]["robot_stations"] == 8
    assert z2["metrics"]["worker_stations"] == 3

    # Zone 3: SCP Reserve (hours_of_supply & health_level populated)
    z3_resp = client.get(
        "/api/simulation/high_throughput_warehouse/zones/ZONE_3_SCP_RESERVE"
    )
    assert z3_resp.status_code == 200
    z3 = z3_resp.json()
    assert z3["zone_id"] == "ZONE_3_SCP_RESERVE"
    assert isinstance(z3["metrics"]["hours_of_supply"], (int, float))
    assert z3["metrics"]["health_level"] in ("EMERALD", "AMBER", "CRIMSON")
    assert z3["total_lus_count"] == len(z3["stationary_lus"])

    # Zone 4: Picking (10 ROBOT stations)
    z4_resp = client.get(
        "/api/simulation/high_throughput_warehouse/zones/ZONE_4_PICKING"
    )
    assert z4_resp.status_code == 200
    z4 = z4_resp.json()
    assert z4["zone_id"] == "ZONE_4_PICKING"
    assert len(z4["stations"]) == 10
    assert all(
        s["operator_type"] == "ROBOT" and s["station_type"] == "PICKING"
        for s in z4["stations"]
    )
    assert z4["metrics"]["total_stations"] == 10

    # Zone 5: Shipping Buffer (valid schema fields)
    z5_resp = client.get(
        "/api/simulation/high_throughput_warehouse/zones/ZONE_5_SHIPPING_BUFFER"
    )
    assert z5_resp.status_code == 200
    z5 = z5_resp.json()
    assert z5["zone_id"] == "ZONE_5_SHIPPING_BUFFER"
    assert z5["zone_name"] == "Shipping Buffer"
    assert z5["total_lus_count"] == len(z5["stationary_lus"])
    assert "completed_pallets_count" in z5["metrics"]
    assert "total_cases_shipped" in z5["metrics"]
    assert "on_time_pct" in z5["metrics"]
    assert "completed_orders_count" in z5["metrics"]
    assert len(z5["inbound_queues"]) == 1

    # Order timeline parity
    tl_resp = client.get(
        "/api/simulation/high_throughput_warehouse/orders/timeline"
    )
    assert tl_resp.status_code == 200
    tl = tl_resp.json()
    assert tl["profile_id"] == "high_throughput_warehouse"
    assert tl["total_orders"] >= 4
    assert tl["filtered_orders_count"] == tl["total_orders"]
    for stage_key in ("PLANNED", "REPACKING", "PICKING", "SHIPPING", "SHIPPED", "BLOCKED"):
        assert stage_key in tl["counts_by_stage"]
        assert tl["counts_by_stage"][stage_key] >= 0
    assert sum(tl["counts_by_stage"].values()) == tl["total_orders"]
    assert len(tl["orders"]) == tl["total_orders"]
    for order in tl["orders"]:
        assert order["pio_number"].startswith("PIO-")
        assert len(order["stages"]) >= 1
        for st in order["stages"]:
            assert st["stage"] in ("PLANNED", "REPACKING", "PICKING", "SHIPPING", "SHIPPED", "BLOCKED")
            assert st["status"] in ("PENDING", "ACTIVE", "COMPLETED", "BLOCKED")
            if st["start_sim_time"] is not None and st["end_sim_time"] is not None:
                assert st["end_sim_time"] >= st["start_sim_time"]
                assert st["duration_s"] is not None and st["duration_s"] >= 0.0


def test_get_order_timeline_multi_rpo_exact_order(client: TestClient) -> None:
    """Verifies multi-SKU exact order emits separate REPACKING stages and PIO order_lineage."""
    load_resp = client.post("/api/profiles/load", json={"profile_name": "default_warehouse"})
    assert load_resp.status_code == 200

    cfg_resp = client.put(
        "/api/simulation/default_warehouse/orders/config",
        json={"auto_generate_pios": False},
    )
    assert cfg_resp.status_code == 200, cfg_resp.text

    gen_resp = client.post(
        "/api/simulation/default_warehouse/orders/generate",
        json={
            "mode": "exact",
            "exact_orders": [
                {
                    "lines": [
                        {"item_number": "SKU-3001", "cases_needed": 12},
                        {"item_number": "SKU-3002", "cases_needed": 12},
                    ],
                    "simultaneous_items_picked": 1,
                    "planned_start_lead_time_s": 10.0,
                    "staging_slack_time_s": 900.0,
                }
            ],
        },
    )
    assert gen_resp.status_code == 200, gen_resp.text
    pio_number = gen_resp.json()["pio_numbers"][0]

    shipped_order = None
    for _ in range(80):
        step_resp = client.post(
            "/api/simulation/default_warehouse/control",
            json={"action": "step", "step_seconds": 15.0},
        )
        assert step_resp.status_code == 200, step_resp.text
        tl_resp = client.get("/api/simulation/default_warehouse/orders/timeline")
        assert tl_resp.status_code == 200, tl_resp.text
        tl = tl_resp.json()
        matching = [o for o in tl["orders"] if o["pio_number"] == pio_number]
        if matching and matching[0]["lifecycle_stage"] == "SHIPPED":
            shipped_order = matching[0]
            break

    assert shipped_order is not None, f"Expected {pio_number} to reach SHIPPED"
    assert shipped_order["linked_rpo_count"] >= 2

    repacking_stages = [s for s in shipped_order["stages"] if s["stage"] == "REPACKING"]
    assert len(repacking_stages) == shipped_order["linked_rpo_count"]
    assert len({s["instance_id"] for s in repacking_stages}) == len(repacking_stages)
    assert len({s["entity_code"] for s in repacking_stages}) == len(repacking_stages)
    for st in repacking_stages:
        assert st["instance_id"]
        assert st["entity_id"]
        assert st["entity_code"].startswith("RPO-")
        assert st["entity_code"] in st["label"]
        assert st["status"] == "COMPLETED"
        assert st["start_sim_time"] is not None
        assert st["end_sim_time"] >= st["start_sim_time"]

    shipping_stages = [s for s in shipped_order["stages"] if s["stage"] == "SHIPPING"]
    shipped_stages = [s for s in shipped_order["stages"] if s["stage"] == "SHIPPED"]
    assert len(shipping_stages) >= 1
    assert shipping_stages[0]["entity_code"].startswith("TPO-")
    assert shipping_stages[0]["status"] == "COMPLETED"
    assert len(shipped_stages) == 1
    assert shipped_stages[0]["duration_s"] == 0.0
    assert shipped_stages[0]["start_sim_time"] == shipped_order["shipped_sim_time"]
    assert shipped_stages[0]["end_sim_time"] == shipped_order["shipped_sim_time"]

    detail_resp = client.get(f"/api/simulation/default_warehouse/entities/{pio_number}")
    assert detail_resp.status_code == 200, detail_resp.text
    detail = detail_resp.json()
    assert detail["entity_type"] == "PIO"
    lineage = detail["order_lineage"]
    assert lineage is not None
    assert len(lineage["linked_rpos"]) == shipped_order["linked_rpo_count"]
    assert {r["rpo_number"] for r in lineage["linked_rpos"]} == {
        s["entity_code"] for s in repacking_stages
    }
    for rpo_rec in lineage["linked_rpos"]:
        assert rpo_rec["entity_id"]
        assert rpo_rec["status"] == "COMPLETED"
        assert rpo_rec["target_station_code"]
        assert rpo_rec["layers_to_repack"] >= 1
        assert rpo_rec["cases_to_yield"] >= 1
    assert len(lineage["shipping_tpos"]) == len(shipping_stages)
    assert {t["tpo_number"] for t in lineage["shipping_tpos"]} == {
        s["entity_code"] for s in shipping_stages
    }



