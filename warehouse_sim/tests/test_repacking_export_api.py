"""FastAPI REST API tests for Section 5.1 discrete time-bucket repacking optimization YAML export."""

from __future__ import annotations

from pathlib import Path
import sys
from uuid import uuid4

import pytest
from starlette.testclient import TestClient

_SIMPLIFIED_SRC = Path(__file__).resolve().parents[2] / "simplified_warehouse_sim" / "src"
if str(_SIMPLIFIED_SRC) not in sys.path:
    sys.path.insert(0, str(_SIMPLIFIED_SRC))

from simplified_warehouse_sim.scenarios import load_scenario_yaml
from simplified_warehouse_sim.validation import enrich_and_validate_inbound
from warehouse_sim.backend.main import create_app
from warehouse_sim.src.config_schema import yaml_safe_load_fast


@pytest.fixture()
def client_default(tmp_path: Path):
    """Function-scoped isolated TestClient pre-loaded with default_warehouse."""
    db_file = tmp_path / f"test_export_api_{uuid4().hex[:8]}.db"
    config_dir = Path("warehouse_sim/config").resolve()
    app = create_app(db_url=f"sqlite:///{db_file}", config_dir=config_dir)

    with TestClient(app) as test_client:
        load_resp = test_client.post(
            "/api/profiles/load",
            json={"profile_name": "default_warehouse"},
        )
        assert load_resp.status_code == 200, load_resp.text
        yield test_client


@pytest.fixture(scope="module")
def client_10k_export(tmp_path_factory: pytest.TempPathFactory):
    """Module-scoped isolated TestClient pre-loaded with warehouse_10000_skus."""
    tmp_dir = tmp_path_factory.mktemp("repacking_export_api_10k")
    db_file = tmp_dir / f"test_export_10k_{uuid4().hex[:8]}.db"
    config_dir = Path("warehouse_sim/config").resolve()
    app = create_app(db_url=f"sqlite:///{db_file}", config_dir=config_dir)

    with TestClient(app) as test_client:
        load_resp = test_client.post(
            "/api/profiles/load",
            json={"profile_name": "warehouse_10000_skus"},
        )
        assert load_resp.status_code == 200, load_resp.text
        yield test_client


def test_export_yaml_download_and_alias_round_trip(client_default: TestClient) -> None:
    """Verify both /export and /export/repacking.yaml return valid Section 5.1 YAML downloads."""
    for path in (
        "/api/simulation/default_warehouse/export",
        "/api/simulation/default_warehouse/export/repacking.yaml",
    ):
        resp = client_default.get(path)
        assert resp.status_code == 200, resp.text
        assert resp.headers["content-type"].startswith("application/x-yaml")
        content_disp = resp.headers.get("content-disposition", "")
        assert 'attachment; filename="default_warehouse_' in content_disp
        assert content_disp.endswith('.yaml"')

        parsed = yaml_safe_load_fast(resp.text)
        assert set(parsed.keys()) == {
            "run_metadata",
            "horizon",
            "warehouse_config",
            "policy",
            "items",
        }
        inbound, preflight = enrich_and_validate_inbound(parsed)
        scenario = load_scenario_yaml(resp.text)
        assert preflight.is_valid is True
        assert preflight.errors == []
        assert len(inbound.items) == 8
        assert scenario.inbound.horizon.t_bucket_duration == 15.0
        assert scenario.inbound.horizon.t_max == 4


def test_export_custom_query_parameter_overrides(client_default: TestClient) -> None:
    """Verify query overrides for horizon, capacities, weights, penalties, and derived fields."""
    resp = client_default.get(
        "/api/simulation/default_warehouse/export"
        "?t_bucket_duration=30.0"
        "&t_max=6"
        "&safety_limit_s_lim=250"
        "&max_station_spread_z_delta=2"
        "&solver_strategy=BASELINE"
        "&time_limit_seconds=120.0"
        "&run_id=custom_run_01"
        "&w1=0.1&w2=0.5&w3=0.2&w4=0.2"
        "&alpha_1_normal_penalty=0.2"
        "&alpha_2_safety_penalty=4.0"
        "&include_derived_fields=true"
    )
    assert resp.status_code == 200, resp.text
    assert resp.headers.get("content-disposition") == 'attachment; filename="custom_run_01.yaml"'

    parsed = yaml_safe_load_fast(resp.text)
    assert parsed["run_metadata"]["run_id"] == "custom_run_01"
    assert parsed["run_metadata"]["solver_strategy"] == "BASELINE"
    assert parsed["run_metadata"]["time_limit_seconds"] == 120.0
    assert parsed["horizon"]["t_bucket_duration"] == 30.0
    assert parsed["horizon"]["t_max"] == 6
    assert parsed["warehouse_config"]["safety_limit_s_lim"] == 250
    assert parsed["warehouse_config"]["max_station_spread_z_delta"] == 2
    assert parsed["policy"]["objective_weights"] == [0.1, 0.5, 0.2, 0.2]
    assert parsed["policy"]["alpha_1_normal_penalty"] == 0.2
    assert parsed["policy"]["alpha_2_safety_penalty"] == 4.0

    for item_payload in parsed["items"].values():
        assert list(item_payload["pio_demand_o"].keys()) == ["1", "2", "3", "4", "5", "6"]
        assert "layers_per_pallet_lpp" in item_payload
        assert "cumulative_demand_co" in item_payload
        assert "pre_replenishment_net_stock_ns_pre" in item_payload

    inbound, preflight = enrich_and_validate_inbound(parsed)
    assert preflight.is_valid is True
    assert inbound.horizon.t_max == 6


def test_export_live_vs_replay_sim_time(client_default: TestClient) -> None:
    """Verify historical replay export (?sim_time=0.0 and ?sim_time=10.0) reconstructs historical inventory and demands after stepping."""
    # Step to t=10.0s so the t=0.0 initial wave is generated
    step_10 = client_default.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "step", "step_seconds": 10.0},
    )
    assert step_10.status_code == 200, step_10.text

    live_t10_resp = client_default.get("/api/simulation/default_warehouse/export")
    assert live_t10_resp.status_code == 200
    parsed_t10_live = yaml_safe_load_fast(live_t10_resp.text)

    # Advance to t=20.0s, generate an extra order at t=20.0s, and step forward to t=300.0s
    step_20 = client_default.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "step", "step_seconds": 10.0},
    )
    assert step_20.status_code == 200, step_20.text

    gen_resp = client_default.post(
        "/api/simulation/default_warehouse/orders/generate",
        json={
            "mode": "exact",
            "exact_orders": [
                {
                    "lines": [{"item_number": "SKU-1001", "cases_needed": 12}],
                    "planned_start_lead_time_s": 60.0,
                }
            ],
        },
    )
    assert gen_resp.status_code == 200, gen_resp.text

    step_300 = client_default.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "step", "step_seconds": 280.0},
    )
    assert step_300.status_code == 200, step_300.text

    # Live export at t=300.0s vs replay export at sim_time=10.0s and sim_time=0.0s
    live_t300_resp = client_default.get("/api/simulation/default_warehouse/export")
    replay_t10_resp = client_default.get(
        "/api/simulation/default_warehouse/export?sim_time=10.0"
    )
    replay_t0_resp = client_default.get(
        "/api/simulation/default_warehouse/export?sim_time=0.0"
    )
    assert live_t300_resp.status_code == 200
    assert replay_t10_resp.status_code == 200
    assert replay_t0_resp.status_code == 200

    parsed_t300_live = yaml_safe_load_fast(live_t300_resp.text)
    parsed_t10_replay = yaml_safe_load_fast(replay_t10_resp.text)
    parsed_t0_replay = yaml_safe_load_fast(replay_t0_resp.text)

    assert parsed_t0_replay["run_metadata"]["run_id"].endswith("_t0s")
    assert parsed_t10_replay["run_metadata"]["run_id"].endswith("_t10s")
    assert parsed_t300_live["run_metadata"]["run_id"].endswith("_t300s")

    # Replay at sim_time=10.0 matches the live export captured at t=10.0 (excluding the order generated at t=20.0)
    assert parsed_t10_replay["items"] == parsed_t10_live["items"]
    assert parsed_t300_live["items"] != parsed_t10_live["items"]

    _, preflight_t0 = enrich_and_validate_inbound(parsed_t0_replay)
    _, preflight_t10 = enrich_and_validate_inbound(parsed_t10_replay)
    _, preflight_t300 = enrich_and_validate_inbound(parsed_t300_live)
    assert preflight_t0.is_valid is True
    assert preflight_t10.is_valid is True
    assert preflight_t300.is_valid is True


def test_export_error_responses_404_and_422(client_default: TestClient) -> None:
    """Verify HTTP 404 for unknown profile/state and HTTP 422 for invalid query parameters."""
    # Unknown profile -> 404
    resp_unknown_prof = client_default.get("/api/simulation/non_existent_profile/export")
    assert resp_unknown_prof.status_code == 404

    # Unknown state_id -> 404
    resp_unknown_state = client_default.get(
        f"/api/simulation/default_warehouse/export?state_id={uuid4()}"
    )
    assert resp_unknown_state.status_code == 404

    # Invalid parameters -> 422
    invalid_queries = [
        "sim_time=-5.0",
        "t_max=0",
        "t_bucket_duration=0",
        "safety_limit_s_lim=99999",
        "alpha_1_normal_penalty=10.0&alpha_2_safety_penalty=1.0",
        "w1=0.5&w2=0.5&w3=0.5&w4=0.5",
        "w1=0.5",
    ]
    for query in invalid_queries:
        resp = client_default.get(f"/api/simulation/default_warehouse/export?{query}")
        assert resp.status_code == 422, f"Expected 422 for query '{query}', got {resp.status_code}: {resp.text}"


def test_export_10000_skus_over_http(client_10k_export: TestClient) -> None:
    """Verify 10,000-SKU export over HTTP returns valid Section 5.1 YAML with 10,000 items."""
    resp = client_10k_export.get(
        "/api/simulation/warehouse_10000_skus/export?t_bucket_duration=15&t_max=4"
    )
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"].startswith("application/x-yaml")
    assert 'attachment; filename="warehouse_10000_skus_' in resp.headers.get(
        "content-disposition", ""
    )

    parsed = yaml_safe_load_fast(resp.text)
    inbound, preflight = enrich_and_validate_inbound(parsed)
    assert preflight.is_valid is True
    assert preflight.errors == []
    assert len(inbound.items) == 10_000
