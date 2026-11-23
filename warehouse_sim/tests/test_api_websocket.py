"""Integration tests for WebSocket simulation endpoints and throttled cadence."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from warehouse_sim.backend.main import create_app
from warehouse_sim.backend.schemas import WarehouseSnapshotPayload
from warehouse_sim.src.models import CorridorId


@pytest.fixture
def client(tmp_path: Path):
    """Provides a TestClient connected to a test app instance with a dedicated SQLite database."""
    db_file = tmp_path / "ws_test.db"
    app = create_app(db_url=f"sqlite:///{db_file}")
    with TestClient(app) as test_client:
        yield test_client


def test_ws_unknown_profile_close_1008(client: TestClient) -> None:
    """Asserts that connecting to an unknown profile immediately closes with code 1008."""
    with pytest.raises(WebSocketDisconnect) as exc_info:
        with client.websocket_connect("/ws/simulation/unknown_profile_xyz"):
            pass
    assert exc_info.value.code == 1008


def test_ws_connect_receives_initial_snapshot(client: TestClient) -> None:
    """Asserts that connecting to a loaded profile immediately receives a valid initial snapshot."""
    load_resp = client.post("/api/profiles/load", json={"profile_name": "default_warehouse"})
    assert load_resp.status_code == 200

    with client.websocket_connect("/ws/simulation/default_warehouse") as ws:
        data = ws.receive_json()
        snapshot = WarehouseSnapshotPayload.model_validate(data)
        assert snapshot.profile_name == "default_warehouse"
        assert snapshot.mode == "LIVE"
        assert snapshot.high_bay_zone is not None
        assert snapshot.scp_reserve_zone is not None
        assert snapshot.shipping_buffer_zone is not None
        assert len(snapshot.repacking_stations) > 0
        assert len(snapshot.picking_stations) > 0


def test_ws_command_set_speed_and_step(client: TestClient) -> None:
    """Asserts that client commands set_speed and step update speed and advance simulation time."""
    load_resp = client.post("/api/profiles/load", json={"profile_name": "default_warehouse"})
    assert load_resp.status_code == 200

    with client.websocket_connect("/ws/simulation/default_warehouse") as ws:
        _ = ws.receive_json()

        # Send set_speed command
        ws.send_json({"action": "set_speed", "speed": 50.0})
        snap_speed = ws.receive_json()
        assert snap_speed["speed_multiplier"] == 50.0

        current_time = snap_speed["sim_time"]

        # Send step command
        ws.send_json({"action": "step", "step_seconds": 10.0})
        snap_step = ws.receive_json()
        assert snap_step["sim_time"] >= current_time + 10.0


def test_ws_scrub_command(client: TestClient) -> None:
    """Asserts that scrubbing returns a point-in-time snapshot with mode REPLAY."""
    load_resp = client.post("/api/profiles/load", json={"profile_name": "default_warehouse"})
    assert load_resp.status_code == 200

    with client.websocket_connect("/ws/simulation/default_warehouse") as ws:
        _ = ws.receive_json()

        # Advance state with step
        ws.send_json({"action": "step", "step_seconds": 20.0})
        stepped = ws.receive_json()
        assert stepped["sim_time"] >= 20.0

        # Scrub back to sim_time = 0.0
        ws.send_json({"action": "scrub", "sim_time": 0.0})
        scrub_snap = ws.receive_json()
        assert scrub_snap["mode"] == "REPLAY"
        assert scrub_snap["sim_time"] == 0.0


def test_ws_live_command_transitions_from_replay(client: TestClient) -> None:
    """Asserts that client command live transitions session from REPLAY to LIVE and resumes broadcasting."""
    load_resp = client.post("/api/profiles/load", json={"profile_name": "default_warehouse"})
    assert load_resp.status_code == 200

    with client.websocket_connect("/ws/simulation/default_warehouse") as ws:
        _ = ws.receive_json()

        # Advance state with step
        ws.send_json({"action": "step", "step_seconds": 15.0})
        stepped = ws.receive_json()
        assert stepped["sim_time"] >= 15.0

        # Scrub back to 0.0 -> transitions to REPLAY
        ws.send_json({"action": "scrub", "sim_time": 0.0})
        scrub_snap = ws.receive_json()
        assert scrub_snap["mode"] == "REPLAY"
        assert scrub_snap["sim_time"] == 0.0

        # Send live command -> transitions back to LIVE
        ws.send_json({"action": "live"})
        live_snap = ws.receive_json()
        assert live_snap["mode"] == "LIVE"
        assert live_snap["sim_time"] >= 15.0

        # Verify subsequent frames are received when running
        ws.send_json({"action": "step", "step_seconds": 5.0})
        step_after_live = ws.receive_json()
        assert step_after_live["mode"] == "LIVE"
        assert step_after_live["sim_time"] >= live_snap["sim_time"] + 5.0


def test_ws_invalid_command_handling(client: TestClient) -> None:
    """Asserts that invalid command payloads return an error frame without closing the connection."""
    load_resp = client.post("/api/profiles/load", json={"profile_name": "default_warehouse"})
    assert load_resp.status_code == 200

    with client.websocket_connect("/ws/simulation/default_warehouse") as ws:
        _ = ws.receive_json()

        # Send invalid command
        ws.send_json({"action": "invalid_unknown_action"})
        err_msg = ws.receive_json()
        assert err_msg.get("type") == "error"
        assert "Invalid command payload" in err_msg.get("message", "")

        # Verify connection is still open by executing a valid command
        ws.send_json({"action": "set_speed", "speed": 25.0})
        valid_snap = ws.receive_json()
        assert valid_snap["speed_multiplier"] == 25.0


def test_ws_cadence_at_10000x_speed(client: TestClient) -> None:
    """Asserts that simulation broadcast runs at a throttled 20-30 Hz cadence (~20-35 frames/sec) even at 10,000x speed."""
    load_resp = client.post("/api/profiles/load", json={"profile_name": "default_warehouse"})
    assert load_resp.status_code == 200

    with client.websocket_connect("/ws/simulation/default_warehouse") as ws:
        # Initial snapshot upon connect
        _ = ws.receive_json()

        try:
            # Set ultra-high speed
            ws.send_json({"action": "set_speed", "speed": 10000.0})
            _ = ws.receive_json()

            # Start continuous simulation
            ws.send_json({"action": "start"})
            _ = ws.receive_json()

            # Read frames over 1.0 wall-clock second
            start_wall = time.perf_counter()
            count = 0
            while time.perf_counter() - start_wall < 1.0:
                _ = ws.receive_text()
                count += 1

            assert 20 <= count <= 35, f"Expected 20-35 frames per second, received {count}"
        finally:
            try:
                ws.send_json({"action": "pause"})
            except Exception:
                pass
            client.post("/api/simulation/default_warehouse/control", json={"action": "pause"})


def _assert_parallel_corridor_lanes(snapshot: WarehouseSnapshotPayload) -> None:
    """Assert every in-transit LU in Corridors B and C holds a valid unique lane_index."""
    for cid in (CorridorId.CORRIDOR_B, CorridorId.CORRIDOR_C):
        corr = snapshot.corridors[cid]
        assert corr.lane_count is not None and corr.lane_count >= 1
        seen_lanes: set[int] = set()
        for lu in corr.in_transit_lus:
            assert lu.lane_index is not None
            assert 0 <= lu.lane_index < corr.lane_count
            assert lu.lane_index not in seen_lanes
            seen_lanes.add(lu.lane_index)


def test_ws_corridor_lane_telemetry_and_high_speed_toggle(client: TestClient) -> None:
    """Verify Corridor B/C lane_count, lane_index bounds/uniqueness, and high-speed aggregation toggle over WS."""
    load_resp = client.post("/api/profiles/load", json={"profile_name": "default_warehouse"})
    assert load_resp.status_code == 200

    with client.websocket_connect("/ws/simulation/default_warehouse") as ws:
        try:
            initial = WarehouseSnapshotPayload.model_validate(ws.receive_json())
            assert initial.corridors[CorridorId.CORRIDOR_B].lane_count == 10
            assert initial.corridors[CorridorId.CORRIDOR_C].lane_count == 4
            assert initial.corridors[CorridorId.CORRIDOR_A_FORWARD].lane_count is None
            assert initial.corridors[CorridorId.CORRIDOR_A_RETURN].lane_count is None
            assert initial.corridors[CorridorId.CORRIDOR_D].lane_count is None

            gen_resp = client.post(
                "/api/simulation/default_warehouse/orders/generate",
                json={"count": 10},
            )
            assert gen_resp.status_code == 200
            gen_ws_snap = WarehouseSnapshotPayload.model_validate(ws.receive_json())
            assert gen_ws_snap.state_id == initial.state_id
            assert gen_ws_snap.mode == "LIVE"

            observed_transit = False
            for _ in range(30):
                ws.send_json({"action": "step", "step_seconds": 10.0})
                stepped = WarehouseSnapshotPayload.model_validate(ws.receive_json())
                _assert_parallel_corridor_lanes(stepped)
                if (
                    stepped.corridors[CorridorId.CORRIDOR_B].in_transit_lus
                    or stepped.corridors[CorridorId.CORRIDOR_C].in_transit_lus
                ):
                    observed_transit = True
                    break

            assert observed_transit, "Expected in-transit LUs in Corridor B or C after stepping"

            ws.send_json({"action": "set_speed", "speed": 1500.0})
            high_snap = WarehouseSnapshotPayload.model_validate(ws.receive_json())
            assert high_snap.speed_multiplier == 1500.0
            assert high_snap.high_speed_aggregation_active is True
            for corr in high_snap.corridors.values():
                assert corr.high_speed_aggregated_mode is True
                assert corr.queued_lus == []

            ws.send_json({"action": "set_speed", "speed": 500.0})
            low_snap = WarehouseSnapshotPayload.model_validate(ws.receive_json())
            assert low_snap.speed_multiplier == 500.0
            assert low_snap.high_speed_aggregation_active is False
            for corr in low_snap.corridors.values():
                assert corr.high_speed_aggregated_mode is False
        finally:
            try:
                ws.send_json({"action": "pause"})
            except Exception:
                pass
            client.post("/api/simulation/default_warehouse/control", json={"action": "pause"})


def test_ws_high_throughput_warehouse_lane_telemetry(client: TestClient) -> None:
    """Verify high_throughput_warehouse WS stream preserves 11/10 corridor lanes and stays < 100 KB per frame."""
    load_resp = client.post("/api/profiles/load", json={"profile_name": "high_throughput_warehouse"})
    assert load_resp.status_code == 200

    with client.websocket_connect("/ws/simulation/high_throughput_warehouse") as ws:
        try:
            initial = WarehouseSnapshotPayload.model_validate(ws.receive_json())
            assert initial.profile_name == "high_throughput_warehouse"
            assert initial.corridors[CorridorId.CORRIDOR_B].lane_count == 11
            assert initial.corridors[CorridorId.CORRIDOR_C].lane_count == 10

            gen_resp = client.post(
                "/api/simulation/high_throughput_warehouse/orders/generate",
                json={"count": 10},
            )
            assert gen_resp.status_code == 200
            gen_ws_snap = WarehouseSnapshotPayload.model_validate(ws.receive_json())
            assert gen_ws_snap.state_id == initial.state_id
            assert gen_ws_snap.mode == "LIVE"

            ws.send_json({"action": "set_speed", "speed": 10000.0})
            speed_snap = WarehouseSnapshotPayload.model_validate(ws.receive_json())
            assert speed_snap.high_speed_aggregation_active is True

            ws.send_json({"action": "start"})
            start_snap = WarehouseSnapshotPayload.model_validate(ws.receive_json())
            assert start_snap.corridors[CorridorId.CORRIDOR_B].lane_count == 11
            assert start_snap.corridors[CorridorId.CORRIDOR_C].lane_count == 10

            start_wall = time.perf_counter()
            frames_validated = 0
            while frames_validated < 10 and (time.perf_counter() - start_wall) < 1.0:
                raw_frame = ws.receive_text()
                assert len(raw_frame.encode("utf-8")) < 100 * 1024
                frame = WarehouseSnapshotPayload.model_validate_json(raw_frame)
                assert frame.corridors[CorridorId.CORRIDOR_B].lane_count == 11
                assert frame.corridors[CorridorId.CORRIDOR_C].lane_count == 10
                assert frame.high_speed_aggregation_active is True
                for corr in frame.corridors.values():
                    assert corr.queued_lus == []
                _assert_parallel_corridor_lanes(frame)
                frames_validated += 1

            assert frames_validated >= 3
        finally:
            try:
                ws.send_json({"action": "pause"})
            except Exception:
                pass
            client.post("/api/simulation/high_throughput_warehouse/control", json={"action": "pause"})
