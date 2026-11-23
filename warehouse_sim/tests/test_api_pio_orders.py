"""Integration tests for FastAPI PIO configuration, exact order generation, and WS broadcasts."""

from __future__ import annotations

import copy
from pathlib import Path
from uuid import uuid4

import pytest
import yaml
from starlette.testclient import TestClient

from warehouse_sim.backend.main import create_app
from warehouse_sim.backend.schemas import WarehouseSnapshotPayload


@pytest.fixture
def client(tmp_path: Path):
    """Provides a TestClient wired to an isolated SQLite DB and real warehouse configs."""
    db_file = tmp_path / f"test_pio_orders_{uuid4().hex[:8]}.db"
    config_dir = Path("warehouse_sim/config").resolve()
    app = create_app(db_url=f"sqlite:///{db_file}", config_dir=config_dir)

    with TestClient(app) as test_client:
        yield test_client


def _load_default_profile(client: TestClient) -> dict:
    resp = client.post("/api/profiles/load", json={"profile_name": "default_warehouse"})
    assert resp.status_code == 200, resp.text
    return resp.json()


def _step(client: TestClient, seconds: float, profile_id: str = "default_warehouse") -> dict:
    resp = client.post(
        f"/api/simulation/{profile_id}/control",
        json={"action": "step", "step_seconds": seconds},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_get_orders_config_404_and_initial_defaults(client: TestClient) -> None:
    """Verifies 404 before profile load and complete initial PIO config + catalog payload."""
    unloaded_resp = client.get("/api/simulation/default_warehouse/orders/config")
    assert unloaded_resp.status_code == 404

    _load_default_profile(client)

    resp = client.get("/api/simulation/default_warehouse/orders/config")
    assert resp.status_code == 200, resp.text
    data = resp.json()

    assert data["profile_id"] == "default_warehouse"
    assert data["sim_time"] == 0.0
    assert data["auto_generate_pios"] is True
    assert data["auto_mode"] == "statistical"
    assert data["auto_wave_batch_size"] is None
    assert data["order_arrival_interval_s"] == 180.0
    assert data["strategy_name"] == "statistical_multi_sku"
    assert data["avg_items_needed_per_order"] == 4.0
    assert data["sku_count_distribution"] == "POISSON"
    assert data["avg_cases_per_item"] == 3.0
    assert data["cases_per_item_distribution"] == "POISSON"
    assert data["simultaneous_items_picked"] == 2
    assert data["planned_start_lead_time_s"] == 600.0
    assert data["staging_slack_time_s"] == 1800.0
    assert data["target_outbound_cubature"] == "CUB-EURO-PALLET-STD"
    assert data["random_seed"] == 42
    assert data["custom_options"] == {}
    assert data["exact_orders"] == []
    assert data["exact_wave_queue"] == []
    assert data["queue_exhausted_behavior"] == "stop"

    assert data["exact_wave_cursor"] == 0
    assert data["remaining_exact_waves"] == 0
    # Bootstrap schedules initial PIO_WAVE_ARRIVAL at t=0.0; after stepping past t=0.0, next wave is at 180.0
    assert data["next_wave_sim_time"] == 0.0
    assert data["picking_station_count"] == 2
    assert data["fastest_picking_case_time_s"] == pytest.approx(8.0)
    assert data["picking_reserve_to_station_transit_s"] == pytest.approx(20.0)
    assert data["snapshot"] is None

    _step(client, 1.0)
    after_step = client.get("/api/simulation/default_warehouse/orders/config").json()
    assert after_step["next_wave_sim_time"] == 180.0

    assert data["target_cubature"] == {
        "name": "CUB-EURO-PALLET-STD",
        "loading_aid_code": "PALLET-EURO",
        "max_load_volume_m3": 1.75,
        "max_weight_kg": 1000.0,
    }

    items = data["available_items"]
    assert len(items) == 8
    item_numbers = [item["item_number"] for item in items]
    assert item_numbers == sorted(item_numbers)
    assert item_numbers[0] == "SKU-1001"
    assert item_numbers[-1] == "SKU-3002"
    for item in items:
        assert item["weight_kg_per_case"] > 0.0
        assert item["case_volume_m3"] > 0.0
        assert item["default_pkv_code"].startswith("PKV-")


def test_put_orders_config_live_interval_and_toggle(client: TestClient) -> None:
    """Verifies interval/batch size updates reschedule waves, refresh HoS, and toggle stops arrivals."""
    _load_default_profile(client)
    # Step past the bootstrap t=0.0 wave so the next pending wave is at 180.0 (> sim_time)
    step1_snap = _step(client, 1.0)
    hos_before = step1_snap["scp_reserve_zone"]["hours_of_supply"]
    orders_before = client.get(
        "/api/simulation/default_warehouse/orders/timeline"
    ).json()["total_orders"]

    put_resp = client.put(
        "/api/simulation/default_warehouse/orders/config",
        json={"order_arrival_interval_s": 30.0, "auto_wave_batch_size": 2},
    )
    assert put_resp.status_code == 200, put_resp.text
    put_data = put_resp.json()

    assert put_data["order_arrival_interval_s"] == 30.0
    assert put_data["auto_wave_batch_size"] == 2
    assert put_data["next_wave_sim_time"] == pytest.approx(31.0)
    assert put_data["snapshot"] is not None
    updated_hos = put_data["snapshot"]["scp_reserve_zone"]["hours_of_supply"]
    assert updated_hos < hos_before

    _step(client, 31.0)
    tl_after_wave = client.get("/api/simulation/default_warehouse/orders/timeline")
    assert tl_after_wave.status_code == 200
    assert tl_after_wave.json()["total_orders"] == orders_before + 2

    disable_resp = client.put(
        "/api/simulation/default_warehouse/orders/config",
        json={"auto_generate_pios": False},
    )
    assert disable_resp.status_code == 200, disable_resp.text
    disable_data = disable_resp.json()
    assert disable_data["auto_generate_pios"] is False
    assert disable_data["next_wave_sim_time"] is None

    _step(client, 60.0)
    tl_after_disable = client.get("/api/simulation/default_warehouse/orders/timeline")
    assert tl_after_disable.status_code == 200
    assert tl_after_disable.json()["total_orders"] == orders_before + 2


def test_put_orders_config_exact_queue_exhaustion_and_reset(client: TestClient) -> None:
    """Verifies exact_queue cursor progression, stop on exhaustion, and cursor reset."""
    _load_default_profile(client)

    wave_1 = [
        {
            "lines": [
                {"item_number": "SKU-1001", "cases_needed": 3},
                {"item_number": "SKU-3002", "cases_needed": 2},
            ]
        }
    ]
    wave_2 = [
        {"lines": [{"item_number": "SKU-2001", "cases_needed": 4}]},
        {"lines": [{"item_number": "SKU-1002", "cases_needed": 5}]},
    ]

    put_resp = client.put(
        "/api/simulation/default_warehouse/orders/config",
        json={
            "auto_generate_pios": True,
            "auto_mode": "exact_queue",
            "queue_exhausted_behavior": "stop",
            "order_arrival_interval_s": 30.0,
            "exact_wave_queue": [wave_1, wave_2],
        },
    )
    assert put_resp.status_code == 200, put_resp.text
    cfg_0 = put_resp.json()
    assert cfg_0["exact_wave_cursor"] == 0
    assert cfg_0["remaining_exact_waves"] == 2
    assert cfg_0["next_wave_sim_time"] == 0.0

    # Stepping 1.0s executes the t=0.0 wave (wave 1) and schedules wave 2 at t=30.0
    _step(client, 1.0)
    cfg_1 = client.get("/api/simulation/default_warehouse/orders/config").json()
    assert cfg_1["exact_wave_cursor"] == 1
    assert cfg_1["remaining_exact_waves"] == 1
    assert cfg_1["auto_generate_pios"] is True
    assert cfg_1["next_wave_sim_time"] == 30.0

    tl_1 = client.get("/api/simulation/default_warehouse/orders/timeline").json()
    assert tl_1["total_orders"] == 1
    pio_1_num = tl_1["orders"][0]["pio_number"]
    pio_1_detail = client.get(
        f"/api/simulation/default_warehouse/entities/{pio_1_num}"
    ).json()
    assert {item["item_number"]: item["cases_required"] for item in pio_1_detail["items"]} == {
        "SKU-1001": 3,
        "SKU-3002": 2,
    }

    # Cross wave 2 at t=30.0 -> queue exhausted and auto_generate_pios stops
    _step(client, 30.0)
    cfg_2 = client.get("/api/simulation/default_warehouse/orders/config").json()
    assert cfg_2["exact_wave_cursor"] == 2
    assert cfg_2["remaining_exact_waves"] == 0
    assert cfg_2["auto_generate_pios"] is False
    assert cfg_2["next_wave_sim_time"] is None

    tl_2 = client.get("/api/simulation/default_warehouse/orders/timeline").json()
    assert tl_2["total_orders"] == 3

    # Additional time produces no new orders while stopped
    _step(client, 40.0)
    tl_3 = client.get("/api/simulation/default_warehouse/orders/timeline").json()
    assert tl_3["total_orders"] == 3

    # Re-enable and reset exact wave cursor
    reset_resp = client.put(
        "/api/simulation/default_warehouse/orders/config",
        json={"auto_generate_pios": True, "reset_exact_wave_cursor": True},
    )
    assert reset_resp.status_code == 200, reset_resp.text
    reset_data = reset_resp.json()
    assert reset_data["exact_wave_cursor"] == 0
    assert reset_data["remaining_exact_waves"] == 2
    assert reset_data["auto_generate_pios"] is True
    assert reset_data["next_wave_sim_time"] == pytest.approx(reset_data["sim_time"] + 30.0)

    # Stepping past next wave replays wave 1
    _step(client, 31.0)
    cfg_4 = client.get("/api/simulation/default_warehouse/orders/config").json()
    assert cfg_4["exact_wave_cursor"] == 1
    assert cfg_4["remaining_exact_waves"] == 1
    tl_4 = client.get("/api/simulation/default_warehouse/orders/timeline").json()
    assert tl_4["total_orders"] == 4


def test_put_orders_config_exact_repeat_generates_configured_lines(
    client: TestClient,
) -> None:
    """Verifies exact_repeat mode repeatedly produces configured SKU/case lines and timing."""
    _load_default_profile(client)

    put_resp = client.put(
        "/api/simulation/default_warehouse/orders/config",
        json={
            "auto_generate_pios": True,
            "auto_mode": "exact_repeat",
            "order_arrival_interval_s": 20.0,
            "exact_orders": [
                {
                    "lines": [
                        {"item_number": "SKU-1001", "cases_needed": 3},
                        {"item_number": "SKU-3002", "cases_needed": 2},
                    ],
                    "planned_start_lead_time_s": 50.0,
                    "staging_slack_time_s": 250.0,
                }
            ],
        },
    )
    assert put_resp.status_code == 200, put_resp.text

    # Step 1.0s executes t=0.0 wave (1 order) and schedules next wave at t=20.0
    _step(client, 1.0)
    tl_1 = client.get("/api/simulation/default_warehouse/orders/timeline").json()
    assert tl_1["total_orders"] == 1
    pio_1 = tl_1["orders"][0]["pio_number"]
    detail_1 = client.get(f"/api/simulation/default_warehouse/entities/{pio_1}").json()
    assert {item["item_number"]: item["cases_required"] for item in detail_1["items"]} == {
        "SKU-1001": 3,
        "SKU-3002": 2,
    }
    assert detail_1["general_info"]["planned_start_time"] == pytest.approx(50.0)
    assert (
        detail_1["general_info"]["latest_finish_time"]
        - detail_1["general_info"]["planned_finish_time"]
    ) == pytest.approx(250.0)

    # Step 20.0s executes t=20.0 wave (2nd order)
    _step(client, 20.0)
    tl_2 = client.get("/api/simulation/default_warehouse/orders/timeline").json()
    assert tl_2["total_orders"] == 2
    second_pio = next(o["pio_number"] for o in tl_2["orders"] if o["pio_number"] != pio_1)
    detail_2 = client.get(
        f"/api/simulation/default_warehouse/entities/{second_pio}"
    ).json()
    assert {item["item_number"]: item["cases_required"] for item in detail_2["items"]} == {
        "SKU-1001": 3,
        "SKU-3002": 2,
    }
    assert detail_2["general_info"]["planned_start_time"] == pytest.approx(70.0)


def test_put_orders_config_rewind_and_restart_parity(client: TestClient) -> None:
    """Verifies rewind to t=0 and restart restore the pre-update GENESIS PIO config."""
    _load_default_profile(client)
    genesis_cfg = client.get("/api/simulation/default_warehouse/orders/config").json()

    _step(client, 5.0)
    put_resp = client.put(
        "/api/simulation/default_warehouse/orders/config",
        json={
            "auto_mode": "exact_repeat",
            "order_arrival_interval_s": 25.0,
            "avg_cases_per_item": 7.0,
            "exact_orders": [
                {"lines": [{"item_number": "SKU-1002", "cases_needed": 4}]}
            ],
        },
    )
    assert put_resp.status_code == 200, put_resp.text
    _step(client, 30.0)

    mid_cfg = client.get("/api/simulation/default_warehouse/orders/config").json()
    assert mid_cfg["auto_mode"] == "exact_repeat"
    assert mid_cfg["order_arrival_interval_s"] == 25.0

    rewind_resp = client.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "rewind", "target_sim_time": 0.0},
    )
    assert rewind_resp.status_code == 200, rewind_resp.text
    assert rewind_resp.json()["sim_time"] == 0.0

    rewound_cfg = client.get("/api/simulation/default_warehouse/orders/config").json()
    assert rewound_cfg["auto_mode"] == genesis_cfg["auto_mode"]
    assert rewound_cfg["order_arrival_interval_s"] == genesis_cfg["order_arrival_interval_s"]
    assert rewound_cfg["avg_cases_per_item"] == genesis_cfg["avg_cases_per_item"]
    assert rewound_cfg["exact_orders"] == []
    assert rewound_cfg["next_wave_sim_time"] == genesis_cfg["next_wave_sim_time"]

    # Mutate again, step, and test restart parity
    _step(client, 10.0)
    put_resp_2 = client.put(
        "/api/simulation/default_warehouse/orders/config",
        json={"auto_generate_pios": False, "order_arrival_interval_s": 45.0},
    )
    assert put_resp_2.status_code == 200
    _step(client, 10.0)

    restart_resp = client.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "restart"},
    )
    assert restart_resp.status_code == 200, restart_resp.text
    assert restart_resp.json()["sim_time"] == 0.0

    restarted_cfg = client.get("/api/simulation/default_warehouse/orders/config").json()
    assert restarted_cfg["auto_generate_pios"] is True
    assert restarted_cfg["order_arrival_interval_s"] == genesis_cfg["order_arrival_interval_s"]
    assert restarted_cfg["next_wave_sim_time"] == genesis_cfg["next_wave_sim_time"]


def test_post_orders_generate_legacy_statistical_overrides_and_exact(
    client: TestClient,
) -> None:
    """Verifies legacy scalar batching, statistical overrides, and exact order generation."""
    _load_default_profile(client)

    # 1. Legacy payload
    legacy_resp = client.post(
        "/api/simulation/default_warehouse/orders/generate",
        json={
            "count": 3,
            "avg_items_needed": 2.5,
            "simultaneous_items_picked": 2,
            "avg_cases_per_item": 3.0,
        },
    )
    assert legacy_resp.status_code == 200, legacy_resp.text
    legacy_data = legacy_resp.json()
    assert legacy_data["generated_count"] == 3
    assert len(legacy_data["pio_numbers"]) == 3

    # 2. Statistical overrides
    stat_resp = client.post(
        "/api/simulation/default_warehouse/orders/generate",
        json={
            "count": 2,
            "mode": "statistical",
            "strategy_name": "abc_velocity_weighted",
            "sku_count_distribution": "FIXED",
            "cases_per_item_distribution": "FIXED",
            "avg_items_needed": 2.0,
            "avg_cases_per_item": 4.0,
            "planned_start_lead_time_s": 90.0,
            "staging_slack_time_s": 300.0,
        },
    )
    assert stat_resp.status_code == 200, stat_resp.text
    stat_data = stat_resp.json()
    assert stat_data["generated_count"] == 2
    stat_detail = client.get(
        f"/api/simulation/default_warehouse/entities/{stat_data['pio_numbers'][0]}"
    ).json()
    assert len(stat_detail["items"]) == 2
    assert all(line["cases_required"] == 4 for line in stat_detail["items"])
    assert stat_detail["general_info"]["planned_start_time"] == pytest.approx(90.0)
    assert (
        stat_detail["general_info"]["latest_finish_time"]
        - stat_detail["general_info"]["planned_finish_time"]
    ) == pytest.approx(300.0)

    # 3. Exact mode (ignores default count=5)
    exact_resp = client.post(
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
                    "planned_start_lead_time_s": 100.0,
                    "staging_slack_time_s": 500.0,
                }
            ],
        },
    )
    assert exact_resp.status_code == 200, exact_resp.text
    exact_data = exact_resp.json()
    assert exact_data["generated_count"] == 1
    assert len(exact_data["pio_numbers"]) == 1

    pio_detail = client.get(
        f"/api/simulation/default_warehouse/entities/{exact_data['pio_numbers'][0]}"
    ).json()
    assert pio_detail["entity_type"] == "PIO"
    assert pio_detail["general_info"]["total_cases_required"] == 5
    assert pio_detail["general_info"]["planned_start_time"] == pytest.approx(100.0)
    assert (
        pio_detail["general_info"]["latest_finish_time"]
        - pio_detail["general_info"]["planned_finish_time"]
    ) == pytest.approx(500.0)
    assert {item["item_number"]: item["cases_required"] for item in pio_detail["items"]} == {
        "SKU-1001": 3,
        "SKU-3002": 2,
    }


def test_orders_config_and_generate_404_and_422_errors(
    client: TestClient, tmp_path: Path
) -> None:
    """Verifies HTTP 404 for unknown profiles and HTTP 422 for domain/validation failures."""
    # 1. Unknown profile -> 404
    assert client.get("/api/simulation/missing_profile/orders/config").status_code == 404
    assert (
        client.put(
            "/api/simulation/missing_profile/orders/config",
            json={"auto_generate_pios": False},
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/simulation/missing_profile/orders/generate",
            json={"count": 1},
        ).status_code
        == 404
    )

    _load_default_profile(client)

    # 2. PUT /orders/config -> 422 domain errors
    bad_strat_put = client.put(
        "/api/simulation/default_warehouse/orders/config",
        json={"strategy_name": "bad_strategy"},
    )
    assert bad_strat_put.status_code == 422

    bad_sku_put = client.put(
        "/api/simulation/default_warehouse/orders/config",
        json={
            "exact_orders": [
                {"lines": [{"item_number": "SKU-DOES-NOT-EXIST", "cases_needed": 1}]}
            ]
        },
    )
    assert bad_sku_put.status_code == 422

    empty_repeat_put = client.put(
        "/api/simulation/default_warehouse/orders/config",
        json={
            "auto_mode": "exact_repeat",
            "exact_orders": [],
            "auto_generate_pios": True,
        },
    )
    assert empty_repeat_put.status_code == 422

    # 3. POST /orders/generate -> 422 errors
    bad_strat_post = client.post(
        "/api/simulation/default_warehouse/orders/generate",
        json={"strategy_name": "bad_strategy"},
    )
    assert bad_strat_post.status_code == 422

    empty_exact_post = client.post(
        "/api/simulation/default_warehouse/orders/generate",
        json={"mode": "exact", "exact_orders": []},
    )
    assert empty_exact_post.status_code == 422

    stat_with_exact_post = client.post(
        "/api/simulation/default_warehouse/orders/generate",
        json={
            "mode": "statistical",
            "exact_orders": [
                {"lines": [{"item_number": "SKU-1001", "cases_needed": 1}]}
            ],
        },
    )
    assert stat_with_exact_post.status_code == 422

    # 4. IncompatibleCubatureError via temporary YAML with tight target outbound max_weight_kg
    base_yaml = yaml.safe_load(
        Path("warehouse_sim/config/default_warehouse.yaml").read_text(encoding="utf-8")
    )
    base_yaml["profile_name"] = "tight_cubature_warehouse"
    base_yaml["cubatures"].append(
        {
            "name": "CUB-TIGHT-PALLET",
            "loading_aid_code": "PALLET-EURO",
            "max_base_area_m2": 0.96,
            "max_height_m": 1.8,
            "max_total_volume_m3": 1.8,
            "max_load_volume_m3": 1.75,
            "max_weight_kg": 15.0,  # Smaller than SKU-1003's 20.5 kg/case
        }
    )
    base_yaml["pio_generator"]["target_outbound_cubature"] = "CUB-TIGHT-PALLET"

    tmp_cfg_dir = tmp_path / "tight_configs"
    tmp_cfg_dir.mkdir(parents=True, exist_ok=True)
    (tmp_cfg_dir / "tight_cubature_warehouse.yaml").write_text(
        yaml.safe_dump(base_yaml, sort_keys=False),
        encoding="utf-8",
    )
    tight_db = tmp_path / f"tight_{uuid4().hex[:8]}.db"
    tight_app = create_app(db_url=f"sqlite:///{tight_db}", config_dir=tmp_cfg_dir)

    with TestClient(tight_app) as tight_client:
        load_tight = tight_client.post(
            "/api/profiles/load",
            json={"profile_name": "tight_cubature_warehouse"},
        )
        assert load_tight.status_code == 200, load_tight.text

        cubature_err_resp = tight_client.post(
            "/api/simulation/tight_cubature_warehouse/orders/generate",
            json={
                "mode": "exact",
                "exact_orders": [
                    {"lines": [{"item_number": "SKU-1003", "cases_needed": 1}]}
                ],
            },
        )
        assert cubature_err_resp.status_code == 422
        assert "exceeds target cubature" in cubature_err_resp.json()["detail"].lower()


def test_ws_receives_snapshot_while_paused_on_generate_and_config_update(
    tmp_path: Path,
) -> None:
    """Verifies paused LIVE WS clients immediately receive refreshed snapshots on generate/config PUT."""
    db_file = tmp_path / f"ws_pio_orders_{uuid4().hex[:8]}.db"
    config_dir = Path("warehouse_sim/config").resolve()
    app = create_app(db_url=f"sqlite:///{db_file}", config_dir=config_dir)

    with TestClient(app) as client:
        load_resp = client.post(
            "/api/profiles/load",
            json={"profile_name": "default_warehouse"},
        )
        assert load_resp.status_code == 200, load_resp.text

        step_resp = client.post(
            "/api/simulation/default_warehouse/control",
            json={"action": "step", "step_seconds": 1.0},
        )
        assert step_resp.status_code == 200, step_resp.text

        pause_resp = client.post(
            "/api/simulation/default_warehouse/control",
            json={"action": "pause"},
        )
        assert pause_resp.status_code == 200, pause_resp.text
        assert pause_resp.json()["run_status"] == "PAUSED"

        with client.websocket_connect("/ws/simulation/default_warehouse") as ws:
            initial_ws_snap = ws.receive_json()
            validated_init = WarehouseSnapshotPayload.model_validate(initial_ws_snap)
            assert validated_init.mode == "LIVE"
            assert validated_init.run_status.value == "PAUSED"
            initial_hos = initial_ws_snap["scp_reserve_zone"]["hours_of_supply"]

            gen_resp = client.post(
                "/api/simulation/default_warehouse/orders/generate",
                json={
                    "mode": "exact",
                    "exact_orders": [
                        {
                            "lines": [
                                {"item_number": "SKU-1001", "cases_needed": 200},
                                {"item_number": "SKU-1002", "cases_needed": 200},
                            ],
                            "planned_start_lead_time_s": 30.0,
                            "staging_slack_time_s": 120.0,
                        }
                    ],
                },
            )
            assert gen_resp.status_code == 200, gen_resp.text
            gen_http_hos = gen_resp.json()["snapshot"]["scp_reserve_zone"]["hours_of_supply"]

            gen_ws_raw = ws.receive_json()
            gen_ws_snap = WarehouseSnapshotPayload.model_validate(gen_ws_raw)
            assert gen_ws_snap.mode == "LIVE"
            assert gen_ws_snap.run_status.value == "PAUSED"
            assert gen_ws_snap.scp_reserve_zone.hours_of_supply < initial_hos
            assert gen_ws_snap.scp_reserve_zone.hours_of_supply == pytest.approx(gen_http_hos)

            put_resp = client.put(
                "/api/simulation/default_warehouse/orders/config",
                json={"order_arrival_interval_s": 30.0, "avg_cases_per_item": 12.0},
            )
            assert put_resp.status_code == 200, put_resp.text
            put_http_hos = put_resp.json()["snapshot"]["scp_reserve_zone"]["hours_of_supply"]

            put_ws_raw = ws.receive_json()
            put_ws_snap = WarehouseSnapshotPayload.model_validate(put_ws_raw)
            assert put_ws_snap.mode == "LIVE"
            assert put_ws_snap.run_status.value == "PAUSED"
            assert put_ws_snap.scp_reserve_zone.hours_of_supply == pytest.approx(put_http_hos)
            assert put_ws_snap.scp_reserve_zone.hours_of_supply < gen_ws_snap.scp_reserve_zone.hours_of_supply


def test_ws_receives_snapshot_while_initialized_on_config_update_and_generate(
    tmp_path: Path,
) -> None:
    """Verifies INITIALIZED LIVE WS clients also receive immediate snapshots on PUT/POST."""
    db_file = tmp_path / f"ws_pio_init_{uuid4().hex[:8]}.db"
    config_dir = Path("warehouse_sim/config").resolve()
    app = create_app(db_url=f"sqlite:///{db_file}", config_dir=config_dir)

    with TestClient(app) as client:
        load_resp = client.post(
            "/api/profiles/load",
            json={"profile_name": "default_warehouse"},
        )
        assert load_resp.status_code == 200, load_resp.text
        assert load_resp.json()["run_status"] == "INITIALIZED"

        with client.websocket_connect("/ws/simulation/default_warehouse") as ws:
            init_frame = WarehouseSnapshotPayload.model_validate(ws.receive_json())
            assert init_frame.mode == "LIVE"
            assert init_frame.run_status.value == "INITIALIZED"
            init_hos = init_frame.scp_reserve_zone.hours_of_supply

            gen_resp = client.post(
                "/api/simulation/default_warehouse/orders/generate",
                json={
                    "mode": "exact",
                    "exact_orders": [
                        {
                            "lines": [
                                {"item_number": "SKU-1001", "cases_needed": 200},
                                {"item_number": "SKU-1002", "cases_needed": 200},
                            ],
                            "planned_start_lead_time_s": 30.0,
                            "staging_slack_time_s": 120.0,
                        }
                    ],
                },
            )
            assert gen_resp.status_code == 200, gen_resp.text
            gen_ws = WarehouseSnapshotPayload.model_validate(ws.receive_json())
            assert gen_ws.mode == "LIVE"
            assert gen_ws.run_status.value == "INITIALIZED"
            assert gen_ws.scp_reserve_zone.hours_of_supply < init_hos

            put_resp = client.put(
                "/api/simulation/default_warehouse/orders/config",
                json={"order_arrival_interval_s": 30.0, "avg_cases_per_item": 12.0},
            )
            assert put_resp.status_code == 200, put_resp.text
            put_hos = put_resp.json()["snapshot"]["scp_reserve_zone"]["hours_of_supply"]
            put_ws = WarehouseSnapshotPayload.model_validate(ws.receive_json())
            assert put_ws.mode == "LIVE"
            assert put_ws.run_status.value == "INITIALIZED"
            assert put_ws.scp_reserve_zone.hours_of_supply == pytest.approx(put_hos)


def test_yaml_profiles_exact_repeat_exact_queue_and_legacy_disable_e2e(
    tmp_path: Path,
) -> None:
    """Loads disk YAML profiles (exact_repeat, exact_queue fallback, legacy disabled) via FastAPI E2E."""
    default_yaml_path = (
        Path(__file__).resolve().parents[1] / "config" / "default_warehouse.yaml"
    )
    base_cfg = yaml.safe_load(default_yaml_path.read_text(encoding="utf-8"))
    assert isinstance(base_cfg, dict)

    tmp_cfg_dir = tmp_path / "yaml_profiles"
    tmp_cfg_dir.mkdir(parents=True, exist_ok=True)

    def _write_profile(
        profile_name: str,
        pio_updates: dict,
        *,
        strip_auto_flag: bool = False,
    ) -> None:
        payload = copy.deepcopy(base_cfg)
        payload["profile_name"] = profile_name
        payload["pio_generator"].update(pio_updates)
        if strip_auto_flag:
            payload["pio_generator"].pop("auto_generate_pios", None)
        (tmp_cfg_dir / f"{profile_name}.yaml").write_text(
            yaml.safe_dump(payload, sort_keys=False),
            encoding="utf-8",
        )

    _write_profile(
        "yaml_exact_repeat",
        {
            "auto_mode": "exact_repeat",
            "order_arrival_interval_s": 25.0,
            "exact_orders": [
                {
                    "lines": [
                        {"item_number": "SKU-1001", "cases_needed": 3},
                        {"item_number": "SKU-3002", "cases_needed": 2},
                    ],
                    "planned_start_lead_time_s": 45.0,
                    "staging_slack_time_s": 240.0,
                }
            ],
        },
    )
    _write_profile(
        "yaml_exact_queue_fallback",
        {
            "auto_mode": "exact_queue",
            "order_arrival_interval_s": 20.0,
            "queue_exhausted_behavior": "fallback_statistical",
            "auto_wave_batch_size": 2,
            "exact_wave_queue": [
                [
                    {
                        "lines": [
                            {"item_number": "SKU-1001", "cases_needed": 2},
                            {"item_number": "SKU-3002", "cases_needed": 1},
                        ]
                    }
                ],
                [
                    {"lines": [{"item_number": "SKU-2001", "cases_needed": 4}]},
                    {"lines": [{"item_number": "SKU-1002", "cases_needed": 5}]},
                ],
            ],
        },
    )
    _write_profile(
        "yaml_legacy_disabled",
        {"custom_options": {"auto_generate_pios": False}},
        strip_auto_flag=True,
    )

    db_file = tmp_path / "yaml_e2e.db"
    app = create_app(db_url=f"sqlite:///{db_file}", config_dir=tmp_cfg_dir)

    with TestClient(app) as yaml_client:
        profiles_resp = yaml_client.get("/api/profiles")
        assert profiles_resp.status_code == 200, profiles_resp.text
        discovered_names = {p["profile_name"] for p in profiles_resp.json()}
        assert discovered_names == {
            "yaml_exact_repeat",
            "yaml_exact_queue_fallback",
            "yaml_legacy_disabled",
        }

        # 1. yaml_exact_repeat profile
        load_repeat = yaml_client.post(
            "/api/profiles/load", json={"profile_name": "yaml_exact_repeat"}
        )
        assert load_repeat.status_code == 200, load_repeat.text
        cfg_repeat = yaml_client.get(
            "/api/simulation/yaml_exact_repeat/orders/config"
        ).json()
        assert cfg_repeat["auto_generate_pios"] is True
        assert cfg_repeat["auto_mode"] == "exact_repeat"
        assert cfg_repeat["order_arrival_interval_s"] == 25.0
        assert cfg_repeat["next_wave_sim_time"] == 0.0
        assert len(cfg_repeat["exact_orders"]) == 1

        _step(yaml_client, 1.0, profile_id="yaml_exact_repeat")
        tl_r1 = yaml_client.get(
            "/api/simulation/yaml_exact_repeat/orders/timeline"
        ).json()
        assert tl_r1["total_orders"] == 1
        pio_r1 = tl_r1["orders"][0]["pio_number"]
        detail_r1 = yaml_client.get(
            f"/api/simulation/yaml_exact_repeat/entities/{pio_r1}"
        ).json()
        assert {
            item["item_number"]: item["cases_required"] for item in detail_r1["items"]
        } == {"SKU-1001": 3, "SKU-3002": 2}
        assert detail_r1["general_info"]["planned_start_time"] == pytest.approx(45.0)
        assert (
            detail_r1["general_info"]["latest_finish_time"]
            - detail_r1["general_info"]["planned_finish_time"]
        ) == pytest.approx(240.0)

        _step(yaml_client, 25.0, profile_id="yaml_exact_repeat")
        tl_r2 = yaml_client.get(
            "/api/simulation/yaml_exact_repeat/orders/timeline"
        ).json()
        assert tl_r2["total_orders"] == 2
        pio_r2 = next(
            o["pio_number"] for o in tl_r2["orders"] if o["pio_number"] != pio_r1
        )
        detail_r2 = yaml_client.get(
            f"/api/simulation/yaml_exact_repeat/entities/{pio_r2}"
        ).json()
        assert {
            item["item_number"]: item["cases_required"] for item in detail_r2["items"]
        } == {"SKU-1001": 3, "SKU-3002": 2}
        assert detail_r2["general_info"]["planned_start_time"] == pytest.approx(70.0)

        # 2. yaml_exact_queue_fallback profile
        load_queue = yaml_client.post(
            "/api/profiles/load", json={"profile_name": "yaml_exact_queue_fallback"}
        )
        assert load_queue.status_code == 200, load_queue.text
        cfg_q0 = yaml_client.get(
            "/api/simulation/yaml_exact_queue_fallback/orders/config"
        ).json()
        assert cfg_q0["auto_generate_pios"] is True
        assert cfg_q0["auto_mode"] == "exact_queue"
        assert cfg_q0["queue_exhausted_behavior"] == "fallback_statistical"
        assert cfg_q0["auto_wave_batch_size"] == 2
        assert cfg_q0["exact_wave_cursor"] == 0
        assert cfg_q0["remaining_exact_waves"] == 2
        assert cfg_q0["next_wave_sim_time"] == 0.0

        # Wave 1 at t=0.0
        _step(yaml_client, 1.0, profile_id="yaml_exact_queue_fallback")
        cfg_q1 = yaml_client.get(
            "/api/simulation/yaml_exact_queue_fallback/orders/config"
        ).json()
        assert cfg_q1["exact_wave_cursor"] == 1
        assert cfg_q1["remaining_exact_waves"] == 1
        assert cfg_q1["auto_generate_pios"] is True
        assert cfg_q1["next_wave_sim_time"] == pytest.approx(20.0)
        tl_q1 = yaml_client.get(
            "/api/simulation/yaml_exact_queue_fallback/orders/timeline"
        ).json()
        assert tl_q1["total_orders"] == 1
        detail_q1 = yaml_client.get(
            f"/api/simulation/yaml_exact_queue_fallback/entities/{tl_q1['orders'][0]['pio_number']}"
        ).json()
        assert {
            item["item_number"]: item["cases_required"] for item in detail_q1["items"]
        } == {"SKU-1001": 2, "SKU-3002": 1}

        # Wave 2 at t=20.0 (exhausts queue, stays enabled due to fallback_statistical)
        _step(yaml_client, 20.0, profile_id="yaml_exact_queue_fallback")
        cfg_q2 = yaml_client.get(
            "/api/simulation/yaml_exact_queue_fallback/orders/config"
        ).json()
        assert cfg_q2["exact_wave_cursor"] == 2
        assert cfg_q2["remaining_exact_waves"] == 0
        assert cfg_q2["auto_generate_pios"] is True
        assert cfg_q2["next_wave_sim_time"] == pytest.approx(40.0)
        tl_q2 = yaml_client.get(
            "/api/simulation/yaml_exact_queue_fallback/orders/timeline"
        ).json()
        assert tl_q2["total_orders"] == 3

        # Wave 3 at t=40.0 (fallback statistical wave with auto_wave_batch_size=2)
        _step(yaml_client, 20.0, profile_id="yaml_exact_queue_fallback")
        cfg_q3 = yaml_client.get(
            "/api/simulation/yaml_exact_queue_fallback/orders/config"
        ).json()
        assert cfg_q3["exact_wave_cursor"] == 2
        assert cfg_q3["remaining_exact_waves"] == 0
        assert cfg_q3["auto_generate_pios"] is True
        assert cfg_q3["next_wave_sim_time"] == pytest.approx(60.0)
        tl_q3 = yaml_client.get(
            "/api/simulation/yaml_exact_queue_fallback/orders/timeline"
        ).json()
        assert tl_q3["total_orders"] == 5

        # 3. yaml_legacy_disabled profile
        load_legacy = yaml_client.post(
            "/api/profiles/load", json={"profile_name": "yaml_legacy_disabled"}
        )
        assert load_legacy.status_code == 200, load_legacy.text
        cfg_legacy = yaml_client.get(
            "/api/simulation/yaml_legacy_disabled/orders/config"
        ).json()
        assert cfg_legacy["auto_generate_pios"] is False
        assert cfg_legacy["custom_options"] == {"auto_generate_pios": False}
        assert cfg_legacy["next_wave_sim_time"] is None

        _step(yaml_client, 240.0, profile_id="yaml_legacy_disabled")
        tl_legacy = yaml_client.get(
            "/api/simulation/yaml_legacy_disabled/orders/timeline"
        ).json()
        assert tl_legacy["total_orders"] == 0


def test_post_orders_generate_staggered_statistical_and_exact_endpoints(
    client: TestClient,
) -> None:
    """Verifies staggered statistical & exact POST /orders/generate, /orders/timeline, and 422 validation."""
    _load_default_profile(client)

    disable_resp = client.put(
        "/api/simulation/default_warehouse/orders/config",
        json={"auto_generate_pios": False},
    )
    assert disable_resp.status_code == 200, disable_resp.text

    # 1. Staggered statistical batch across 2 concurrency lanes with 25s gap
    stat_resp = client.post(
        "/api/simulation/default_warehouse/orders/generate",
        json={
            "mode": "statistical",
            "count": 4,
            "sku_count_distribution": "FIXED",
            "avg_items_needed": 1.0,
            "cases_per_item_distribution": "FIXED",
            "avg_cases_per_item": 5.0,
            "planned_start_lead_time_s": 100.0,
            "staging_slack_time_s": 400.0,
            "max_concurrent_orders": 2,
            "stagger_gap_s": 25.0,
        },
    )
    assert stat_resp.status_code == 200, stat_resp.text
    stat_data = stat_resp.json()
    assert stat_data["generated_count"] == 4
    stat_pios = stat_data["pio_numbers"]
    assert len(stat_pios) == 4

    stat_details = []
    for pio in stat_pios:
        detail_resp = client.get(f"/api/simulation/default_warehouse/entities/{pio}")
        assert detail_resp.status_code == 200, detail_resp.text
        stat_details.append(detail_resp.json()["general_info"])

    # First 2 PIOs start at base_start=100.0; next 2 start at lane_finish + 25.0
    assert stat_details[0]["planned_start_time"] == pytest.approx(100.0)
    assert stat_details[1]["planned_start_time"] == pytest.approx(100.0)
    assert stat_details[2]["planned_start_time"] == pytest.approx(
        stat_details[0]["planned_finish_time"] + 25.0
    )
    assert stat_details[3]["planned_start_time"] == pytest.approx(
        stat_details[1]["planned_finish_time"] + 25.0
    )
    for info in stat_details:
        assert info["latest_finish_time"] - info["planned_finish_time"] == pytest.approx(
            400.0
        )

    # Verify /orders/timeline returns all 4 orders with matching staggered timestamps
    tl_stat_resp = client.get("/api/simulation/default_warehouse/orders/timeline")
    assert tl_stat_resp.status_code == 200, tl_stat_resp.text
    tl_stat = tl_stat_resp.json()
    assert tl_stat["total_orders"] == 4
    tl_by_pio = {o["pio_number"]: o for o in tl_stat["orders"]}
    for pio, info in zip(stat_pios, stat_details):
        assert tl_by_pio[pio]["planned_start_time"] == pytest.approx(
            info["planned_start_time"]
        )
        assert tl_by_pio[pio]["planned_finish_time"] == pytest.approx(
            info["planned_finish_time"]
        )
        assert tl_by_pio[pio]["latest_finish_time"] == pytest.approx(
            info["latest_finish_time"]
        )

    # 2. Staggered exact batch: 2 unpinned + 1 pinned (lead=20s) on 1 lane with 15s gap
    exact_resp = client.post(
        "/api/simulation/default_warehouse/orders/generate",
        json={
            "mode": "exact",
            "planned_start_lead_time_s": 100.0,
            "staging_slack_time_s": 300.0,
            "max_concurrent_orders": 1,
            "stagger_gap_s": 15.0,
            "exact_orders": [
                {"lines": [{"item_number": "SKU-1001", "cases_needed": 3}]},
                {
                    "lines": [{"item_number": "SKU-1002", "cases_needed": 2}],
                    "planned_start_lead_time_s": 20.0,
                },
                {"lines": [{"item_number": "SKU-1001", "cases_needed": 4}]},
            ],
        },
    )
    assert exact_resp.status_code == 200, exact_resp.text
    exact_data = exact_resp.json()
    assert exact_data["generated_count"] == 3
    exact_pios = exact_data["pio_numbers"]
    assert len(exact_pios) == 3

    exact_details = [
        client.get(f"/api/simulation/default_warehouse/entities/{pio}").json()[
            "general_info"
        ]
        for pio in exact_pios
    ]
    unpinned_1, pinned, unpinned_2 = exact_details
    # Unpinned #1: 3*8 + 20 = 44s -> [100.0, 144.0]
    assert unpinned_1["planned_start_time"] == pytest.approx(100.0)
    assert unpinned_1["planned_finish_time"] == pytest.approx(144.0)
    assert unpinned_1["latest_finish_time"] == pytest.approx(444.0)
    # Pinned: 2*8 + 20 = 36s -> [20.0, 56.0] (does not shift unpinned lane)
    assert pinned["planned_start_time"] == pytest.approx(20.0)
    assert pinned["planned_finish_time"] == pytest.approx(56.0)
    assert pinned["latest_finish_time"] == pytest.approx(356.0)
    # Unpinned #2: starts at 144.0 + 15.0 = 159.0, 4*8 + 20 = 52s -> [159.0, 211.0]
    assert unpinned_2["planned_start_time"] == pytest.approx(159.0)
    assert unpinned_2["planned_finish_time"] == pytest.approx(211.0)
    assert unpinned_2["latest_finish_time"] == pytest.approx(511.0)

    # 3. HTTP 422 validation checks for invalid concurrency/stagger payloads
    for invalid_payload in (
        {"max_concurrent_orders": 0},
        {"stagger_gap_s": -1},
        {"stagger_gap_s": 10},
    ):
        bad_resp = client.post(
            "/api/simulation/default_warehouse/orders/generate",
            json=invalid_payload,
        )
        assert bad_resp.status_code == 422, f"{invalid_payload} -> {bad_resp.status_code}"

    # 4. Paused WebSocket client immediately receives refreshed snapshot on staggered POST /orders/generate
    pause_resp = client.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "pause"},
    )
    assert pause_resp.status_code == 200, pause_resp.text
    assert pause_resp.json()["run_status"] == "PAUSED"

    with client.websocket_connect("/ws/simulation/default_warehouse") as ws:
        init_ws = WarehouseSnapshotPayload.model_validate(ws.receive_json())
        assert init_ws.run_status.value == "PAUSED"
        hos_before_ws_gen = init_ws.scp_reserve_zone.hours_of_supply

        ws_gen_resp = client.post(
            "/api/simulation/default_warehouse/orders/generate",
            json={
                "mode": "exact",
                "planned_start_lead_time_s": 40.0,
                "staging_slack_time_s": 120.0,
                "max_concurrent_orders": 1,
                "stagger_gap_s": 10.0,
                "exact_orders": [
                    {"lines": [{"item_number": "SKU-1002", "cases_needed": 150}]},
                    {"lines": [{"item_number": "SKU-1002", "cases_needed": 150}]},
                ],
            },
        )
        assert ws_gen_resp.status_code == 200, ws_gen_resp.text
        ws_http_snap = WarehouseSnapshotPayload.model_validate(
            ws_gen_resp.json()["snapshot"]
        )

        ws_broadcast = WarehouseSnapshotPayload.model_validate(ws.receive_json())
        assert ws_broadcast.mode == "LIVE"
        assert ws_broadcast.run_status.value == "PAUSED"
        assert ws_broadcast.scp_reserve_zone.hours_of_supply < hos_before_ws_gen
        assert ws_broadcast.scp_reserve_zone.hours_of_supply == pytest.approx(
            ws_http_snap.scp_reserve_zone.hours_of_supply
        )

