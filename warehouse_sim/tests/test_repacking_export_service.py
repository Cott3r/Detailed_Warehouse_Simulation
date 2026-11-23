"""Unit and integration tests for Section 5.1 discrete time-bucket repacking optimization export on SimulationManager."""

from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest

_SIMPLIFIED_SRC = Path(__file__).resolve().parents[2] / "simplified_warehouse_sim" / "src"
if str(_SIMPLIFIED_SRC) not in sys.path:
    sys.path.insert(0, str(_SIMPLIFIED_SRC))

from simplified_warehouse_sim.scenarios import load_scenario_dict, load_scenario_yaml
from simplified_warehouse_sim.validation import enrich_and_validate_inbound
from warehouse_sim.src.config_schema import yaml_safe_load_fast
from warehouse_sim.src.services.sim_service import SimulationManager


def test_live_export_round_trip_with_simplified_warehouse_sim(tmp_path: Path) -> None:
    """Verify LIVE export from default_warehouse.yaml round-trips cleanly through simplified_warehouse_sim."""
    db_path = tmp_path / "test_live_export.db"
    manager = SimulationManager(db_path)
    cfg = manager.load_config("warehouse_sim/config/default_warehouse.yaml")
    manager.create_state(cfg.profile_name, "live_round_trip")
    manager.trigger_pio_batch(count=2)

    yaml_text = manager.export_repacking_optimization_yaml(
        t_bucket_duration=15.0,
        t_max=4,
    )
    parsed = yaml_safe_load_fast(yaml_text)

    assert set(parsed.keys()) == {
        "run_metadata",
        "horizon",
        "warehouse_config",
        "policy",
        "items",
    }

    inbound, preflight = enrich_and_validate_inbound(parsed)
    scenario = load_scenario_yaml(yaml_text)

    assert preflight.is_valid is True
    assert preflight.errors == []
    assert scenario.inbound.horizon.t_max == 4
    assert scenario.inbound.horizon.t_bucket_duration == 15.0
    assert scenario.inbound.warehouse_config.max_stations_a == cfg.stations.total_repacking_stations
    assert scenario.inbound.warehouse_config.total_capacity_s == cfg.storage.picking_reserve_max_trays
    assert 0 < scenario.inbound.warehouse_config.safety_limit_s_lim < scenario.inbound.warehouse_config.total_capacity_s
    assert len(inbound.items) == 8

    expected_skus = {it.item_number for it in cfg.items}
    assert set(inbound.items.keys()) == expected_skus
    for sku_id, item in inbound.items.items():
        assert item.layer_proc_time_l > 0.0
        assert item.max_pallets_per_bucket_k >= 0
        assert item.initial_inventory_i0 >= 0
        assert list(item.pio_demand_o.keys()) == ["1", "2", "3", "4"]
        assert item.cases_per_pallet_cpp % item.cases_per_layer_cpl == 0


def test_combined_travel_and_repacking_time_and_pio_bucketing(tmp_path: Path) -> None:
    """Verify combined travel + station repacking time per layer (minutes) and exact PIO demand bucketing."""
    db_path = tmp_path / "test_math_and_bucketing.db"
    manager = SimulationManager(db_path)
    cfg = manager.load_config("warehouse_sim/config/default_warehouse.yaml")
    manager.create_state(cfg.profile_name, "math_and_bucketing")

    # Trigger exact orders at t=0.0 into Bucket 1 (300s <= 900s), Bucket 2 (1200s in (900s, 1800s]),
    # Bucket 4 (3000s in (2700s, 3600s]), and out-of-horizon (5000s > 3600s)
    manager.trigger_pio_batch(
        mode="exact",
        exact_orders=[
            {
                "lines": [{"item_number": "SKU-1001", "cases_needed": 5}],
                "planned_start_lead_time_s": 300.0,
            },
            {
                "lines": [
                    {"item_number": "SKU-1001", "cases_needed": 3},
                    {"item_number": "SKU-3002", "cases_needed": 4},
                ],
                "planned_start_lead_time_s": 1200.0,
            },
            {
                "lines": [{"item_number": "SKU-3002", "cases_needed": 7}],
                "planned_start_lead_time_s": 3000.0,
            },
            {
                "lines": [{"item_number": "SKU-1001", "cases_needed": 99}],
                "planned_start_lead_time_s": 5000.0,
            },
        ],
    )

    payload = manager.build_repacking_optimization_inbound(
        t_bucket_duration=15.0,
        t_max=4,
    )
    items = payload["items"]

    # default_warehouse.yaml:
    # repacking_robot: time_per_layer_s = 25.0s (count = 2)
    # repacking_worker: time_per_layer_s = 45.0s (count = 1)
    # transport: high_bay_to_repacking_s = 60.0s, repacking_to_picking_reserve_s = 30.0s (sum = 90.0s)
    #
    # SKU-1001: robot_depalletizable=True -> r_i = 1.0, layers_per_pallet = 5
    #   T_station = 25.0s, T_travel = 90.0 / 5 = 18.0s -> L_i = round((25.0 + 18.0) / 60.0, 4) = 0.7167 min
    # SKU-1002: robot_depalletizable=True -> r_i = 1.0, layers_per_pallet = 6
    #   T_station = 25.0s, T_travel = 90.0 / 6 = 15.0s -> L_i = round((25.0 + 15.0) / 60.0, 4) = 0.6667 min
    # SKU-3002: robot_depalletizable=False -> r_i = 0.0, layers_per_pallet = 5
    #   T_station = 45.0s, T_travel = 90.0 / 5 = 18.0s -> L_i = round((45.0 + 18.0) / 60.0, 4) = 1.05 min
    assert items["SKU-1001"]["layer_proc_time_l"] == pytest.approx(0.7167, abs=1e-4)
    assert items["SKU-1002"]["layer_proc_time_l"] == pytest.approx(0.6667, abs=1e-4)
    assert items["SKU-3002"]["layer_proc_time_l"] == pytest.approx(1.05, abs=1e-4)
    assert items["SKU-3002"]["layer_proc_time_l"] > items["SKU-1001"]["layer_proc_time_l"]

    # Verify exact bucket demands (out-of-horizon 99 cases at 5000s excluded)
    assert items["SKU-1001"]["pio_demand_o"] == {"1": 5, "2": 3, "3": 0, "4": 0}
    assert items["SKU-3002"]["pio_demand_o"] == {"1": 0, "2": 4, "3": 0, "4": 7}
    assert items["SKU-1002"]["pio_demand_o"] == {"1": 0, "2": 0, "3": 0, "4": 0}


def test_replay_export_matches_historical_state(tmp_path: Path) -> None:
    """Verify scrubbed historical REPLAY export at sim_time=0.0 and sim_time=10.0 matches LIVE states at those timestamps."""
    db_path = tmp_path / "test_replay_export.db"
    manager = SimulationManager(db_path)
    cfg = manager.load_config("warehouse_sim/config/default_warehouse.yaml")
    state_dto = manager.create_state(cfg.profile_name, "replay_causality")

    # Export initial t=0.0 LIVE state (before the scheduled PIO_WAVE_ARRIVAL at t=0.0 fires)
    export_t0_initial_live = manager.build_repacking_optimization_inbound(
        t_bucket_duration=15.0,
        t_max=4,
    )

    # Advance simulation to t=10.0s (after the t=0.0 PIO wave arrives, before t=180.0 wave)
    assert manager._engine is not None
    manager._engine.run_slice(10.0)
    export_t10_live = manager.build_repacking_optimization_inbound(
        state_id=state_dto.state_id,
        t_bucket_duration=15.0,
        t_max=4,
    )

    # Advance simulation to t=600.0s so subsequent PIO waves arrive and inventory moves
    manager._engine.run_slice(600.0)
    export_t600_live = manager.build_repacking_optimization_inbound(
        state_id=state_dto.state_id,
        t_bucket_duration=15.0,
        t_max=4,
    )

    # Historical replay at t=0.0 and t=10.0
    export_t0_replay = manager.build_repacking_optimization_inbound(
        state_id=state_dto.state_id,
        sim_time=0.0,
        t_bucket_duration=15.0,
        t_max=4,
    )
    export_t10_replay = manager.build_repacking_optimization_inbound(
        state_id=state_dto.state_id,
        sim_time=10.0,
        t_bucket_duration=15.0,
        t_max=4,
    )

    # Replay at t=0.0 has the exact same initial inventory as t=0.0 and the t=0.0 PIO wave
    for sku_id, item_t0 in export_t0_initial_live["items"].items():
        assert (
            export_t0_replay["items"][sku_id]["initial_inventory_i0"]
            == item_t0["initial_inventory_i0"]
        )
        assert (
            export_t0_replay["items"][sku_id]["max_pallets_per_bucket_k"]
            == item_t0["max_pallets_per_bucket_k"]
        )

    # Replay at t=10.0 matches LIVE at t=10.0 across all items (inventory, pallets, and bucketed PIO demand)
    assert export_t10_replay["items"] == export_t10_live["items"]
    assert export_t0_replay["run_metadata"]["run_id"].endswith("_t0s")
    assert export_t10_replay["run_metadata"]["run_id"].endswith("_t10s")
    assert export_t600_live["run_metadata"]["run_id"].endswith("_t600s")
    assert export_t600_live["items"] != export_t10_live["items"]

    # All replay and live exports pass simplified_warehouse_sim validation
    _, preflight_replay_t0 = enrich_and_validate_inbound(export_t0_replay)
    _, preflight_replay_t10 = enrich_and_validate_inbound(export_t10_replay)
    _, preflight_live_600 = enrich_and_validate_inbound(export_t600_live)
    assert preflight_replay_t0.is_valid is True
    assert preflight_replay_t10.is_valid is True
    assert preflight_live_600.is_valid is True


def test_section_4_validation_errors(tmp_path: Path) -> None:
    """Verify Section 4 pre-flight invariants and argument bounds raise ValueError immediately."""
    db_path = tmp_path / "test_validation_errors.db"
    manager = SimulationManager(db_path)
    cfg = manager.load_config("warehouse_sim/config/default_warehouse.yaml")
    manager.create_state(cfg.profile_name, "validation_state")

    with pytest.raises(ValueError, match="sim_time"):
        manager.build_repacking_optimization_inbound(sim_time=-1.0)

    with pytest.raises(ValueError, match="t_max"):
        manager.build_repacking_optimization_inbound(t_max=0)

    with pytest.raises(ValueError, match="t_bucket_duration"):
        manager.build_repacking_optimization_inbound(t_bucket_duration=0.0)

    with pytest.raises(ValueError, match="ERR_CAPACITY_CONSISTENCY"):
        manager.build_repacking_optimization_inbound(safety_limit_s_lim=0)

    with pytest.raises(ValueError, match="ERR_CAPACITY_CONSISTENCY"):
        manager.build_repacking_optimization_inbound(safety_limit_s_lim=500)

    with pytest.raises(ValueError, match="max_station_spread_z_delta"):
        manager.build_repacking_optimization_inbound(max_station_spread_z_delta=99)

    with pytest.raises(ValueError, match="ERR_WEIGHT_NORMALIZATION"):
        manager.build_repacking_optimization_inbound(
            objective_weights=[0.5, 0.5, 0.5, 0.5]
        )

    with pytest.raises(ValueError, match="ERR_CONVEX_PENALTY"):
        manager.build_repacking_optimization_inbound(
            alpha_1_normal_penalty=5.0,
            alpha_2_safety_penalty=1.0,
        )

    # Trigger an order exceeding High Bay + SCP Reserve cumulative supply in bucket 1
    manager.trigger_pio_batch(
        mode="exact",
        exact_orders=[
            {
                "lines": [{"item_number": "SKU-3002", "cases_needed": 10_000}],
                "planned_start_lead_time_s": 60.0,
            }
        ],
    )
    with pytest.raises(ValueError, match="ERR_STRICT_DEADLINE_INFEASIBLE"):
        manager.build_repacking_optimization_inbound(strict_deadline_mode=True)


def test_10000_sku_export_scalability_and_round_trip(tmp_path: Path) -> None:
    """Verify 10,000-SKU procedural catalog export and simplified_warehouse_sim validation complete in < 10s."""
    db_path = tmp_path / "test_10000_sku_export.db"
    manager = SimulationManager(db_path)
    cfg = manager.load_config("warehouse_sim/config/warehouse_10000_skus.yaml")
    manager.create_state(cfg.profile_name, "scale_10k")

    t_start = time.perf_counter()
    yaml_text = manager.export_repacking_optimization_yaml(
        t_bucket_duration=15.0,
        t_max=4,
    )
    parsed = yaml_safe_load_fast(yaml_text)
    inbound, preflight = enrich_and_validate_inbound(parsed)
    scenario = load_scenario_dict(parsed)
    elapsed_s = time.perf_counter() - t_start

    assert preflight.is_valid is True
    assert preflight.errors == []
    assert len(inbound.items) == 10_000
    assert len(scenario.inbound.items) == 10_000
    assert inbound.warehouse_config.total_capacity_s == 5000
    assert elapsed_s < 10.0, f"10,000-SKU export + validation took {elapsed_s:.2f}s (expected < 10.0s)"
