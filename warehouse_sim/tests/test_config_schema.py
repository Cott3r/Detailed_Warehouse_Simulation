"""Unit tests for configuration schema and cross-field validators."""

import pytest
from pydantic import ValidationError

from warehouse_sim.src.config_schema import (
    ClockConfig,
    CubatureConfig,
    ItemCatalogEntry,
    LoadingAidConfig,
    PickingStationGroupConfig,
    PIOGeneratorConfig,
    PKVConfig,
    RepackingStationGroupConfig,
    StationsConfig,
    StorageConfig,
    TransportDurationsConfig,
    WarehouseConfig,
    load_warehouse_config,
)


def make_valid_config_dict() -> dict:
    return {
        "profile_name": "test_warehouse",
        "description": "Test warehouse profile",
        "clock": {
            "initial_speed_multiplier": 1.0,
            "scheduler_tick_interval_sim_s": 5.0,
            "max_batch_window_wall_ms": 50.0,
            "checkpoint_interval_sim_s": 300.0,
            "max_retained_auto_checkpoints": 64,
        },
        "storage": {
            "picking_reserve_max_trays": 500,
            "high_bay_infinite": True,
            "shipping_buffer_infinite": True,
            "target_hours_of_supply": 2.0,
        },
        "stations": {
            "repacking_robot": {"count": 2, "operator_type": "ROBOT", "time_per_layer_s": 25.0},
            "repacking_worker": {"count": 1, "operator_type": "WORKER", "time_per_layer_s": 45.0},
            "picking_robot": {"count": 2, "operator_type": "ROBOT", "time_per_case_s": 8.0},
            "global_robot_compatibility_rate": 0.85,
        },
        "transport": {
            "high_bay_to_repacking_s": 60.0,
            "repacking_to_high_bay_s": 60.0,
            "repacking_to_picking_reserve_s": 30.0,
            "picking_reserve_to_picking_s": 20.0,
            "picking_to_shipping_buffer_s": 45.0,
        },
        "loading_aids": [
            {"code": "PALLET-EURO", "aid_type": "PALLET", "tare_weight_kg": 25.0, "own_volume_m3": 0.045},
            {"code": "TRAY-STD", "aid_type": "TRAY", "tare_weight_kg": 2.0, "own_volume_m3": 0.008},
        ],
        "cubatures": [
            {
                "name": "CUB-EURO-PALLET-STD",
                "loading_aid_code": "PALLET-EURO",
                "max_base_area_m2": 0.96,
                "max_height_m": 1.8,
                "max_total_volume_m3": 1.8,
                "max_load_volume_m3": 1.75,
                "max_weight_kg": 1000.0,
            },
            {
                "name": "CUB-TRAY-STD",
                "loading_aid_code": "TRAY-STD",
                "max_base_area_m2": 0.24,
                "max_height_m": 0.35,
                "max_total_volume_m3": 0.08,
                "max_load_volume_m3": 0.07,
                "max_weight_kg": 35.0,
            },
        ],
        "items": [
            {
                "item_number": "SKU-001",
                "name": "Test Item 1",
                "weight_kg_per_case": 5.0,
                "abc_class": "A",
                "initial_high_bay_pallets": 10,
                "initial_picking_reserve_cases": 20,
                "default_pkv_code": "PKV-01",
                "packaging_versions": [
                    {
                        "version_code": "PKV-01",
                        "layers_per_pallet": 5,
                        "cases_per_layer": 6,
                        "case_length_m": 0.3,
                        "case_width_m": 0.2,
                        "case_height_m": 0.15,
                        "robot_depalletizable": True,
                        "robot_palletizable": True,
                    }
                ],
            }
        ],
        "pio_generator": {
            "strategy_name": "statistical_multi_sku",
            "random_seed": 42,
            "avg_items_needed_per_order": 3.0,
            "sku_count_distribution": "POISSON",
            "avg_cases_per_item": 2.0,
            "cases_per_item_distribution": "POISSON",
            "simultaneous_items_picked": 2,
            "order_arrival_interval_s": 120.0,
            "planned_start_lead_time_s": 600.0,
            "staging_slack_time_s": 1800.0,
            "target_outbound_cubature": "CUB-EURO-PALLET-STD",
        },
    }


def test_valid_config_parses_cleanly():
    cfg_dict = make_valid_config_dict()
    config = WarehouseConfig.model_validate(cfg_dict)
    assert config.profile_name == "test_warehouse"
    assert config.clock.initial_speed_multiplier == 1.0
    assert config.storage.picking_reserve_max_trays == 500
    assert len(config.items) == 1
    assert config.items[0].packaging_versions[0].case_volume_m3 == 0.009


def test_initial_picking_reserve_overflow_raises():
    cfg_dict = make_valid_config_dict()
    cfg_dict["storage"]["picking_reserve_max_trays"] = 10
    cfg_dict["items"][0]["initial_picking_reserve_cases"] = 15
    with pytest.raises(ValidationError, match="exceeds storage.picking_reserve_max_trays"):
        WarehouseConfig.model_validate(cfg_dict)


def test_cubature_unknown_loading_aid_raises():
    cfg_dict = make_valid_config_dict()
    cfg_dict["cubatures"][0]["loading_aid_code"] = "UNKNOWN-AID"
    with pytest.raises(ValidationError, match="references unknown loading aid"):
        WarehouseConfig.model_validate(cfg_dict)


def test_cubature_volume_overflow_raises():
    cfg_dict = make_valid_config_dict()
    # load (1.78) + own (0.045) = 1.825 > total (1.80)
    cfg_dict["cubatures"][0]["max_load_volume_m3"] = 1.78
    cfg_dict["cubatures"][0]["max_total_volume_m3"] = 1.80
    with pytest.raises(ValidationError, match="volume overflow"):
        WarehouseConfig.model_validate(cfg_dict)


def test_target_outbound_cubature_missing_raises():
    cfg_dict = make_valid_config_dict()
    cfg_dict["pio_generator"]["target_outbound_cubature"] = "NON-EXISTENT"
    with pytest.raises(ValidationError, match="Target outbound cubature.*not found"):
        WarehouseConfig.model_validate(cfg_dict)


def test_item_default_pkv_mismatch_raises():
    cfg_dict = make_valid_config_dict()
    cfg_dict["items"][0]["default_pkv_code"] = "NON-EXISTENT-PKV"
    with pytest.raises(ValidationError, match="not in packaging versions"):
        WarehouseConfig.model_validate(cfg_dict)


def test_case_volume_exceeds_tray_cubature_raises():
    cfg_dict = make_valid_config_dict()
    # Make case huge: 1.0 x 1.0 x 1.0 = 1.0 m3 > tray max load volume 0.07 m3
    cfg_dict["items"][0]["packaging_versions"][0]["case_length_m"] = 1.0
    cfg_dict["items"][0]["packaging_versions"][0]["case_width_m"] = 1.0
    cfg_dict["items"][0]["packaging_versions"][0]["case_height_m"] = 1.0
    with pytest.raises(ValidationError, match="exceeds max_load_volume_m3 of all tray cubatures"):
        WarehouseConfig.model_validate(cfg_dict)


def test_zero_repacking_stations_raises():
    cfg_dict = make_valid_config_dict()
    cfg_dict["stations"]["repacking_robot"]["count"] = 0
    cfg_dict["stations"]["repacking_worker"]["count"] = 0
    with pytest.raises(ValidationError, match="At least one repacking station"):
        WarehouseConfig.model_validate(cfg_dict)


def test_zero_workers_with_incompatible_robot_raises():
    cfg_dict = make_valid_config_dict()
    cfg_dict["stations"]["repacking_worker"]["count"] = 0
    cfg_dict["stations"]["global_robot_compatibility_rate"] = 0.85
    with pytest.raises(ValidationError, match="Zero repacking workers requires global_robot_compatibility_rate == 1.0"):
        WarehouseConfig.model_validate(cfg_dict)


def test_zero_workers_with_non_robot_depalletizable_pkv_raises():
    cfg_dict = make_valid_config_dict()
    cfg_dict["stations"]["repacking_worker"]["count"] = 0
    cfg_dict["stations"]["global_robot_compatibility_rate"] = 1.0
    cfg_dict["items"][0]["packaging_versions"][0]["robot_depalletizable"] = False
    with pytest.raises(ValidationError, match="Zero repacking workers configured, but SKU.*has robot_depalletizable == False"):
        WarehouseConfig.model_validate(cfg_dict)


def test_load_warehouse_config_missing_file():
    with pytest.raises(FileNotFoundError):
        load_warehouse_config("non_existent_file.yaml")


def test_reference_profiles_default_warehouse():
    cfg = load_warehouse_config("warehouse_sim/config/default_warehouse.yaml")
    assert cfg.profile_name == "default_warehouse"
    assert cfg.clock.initial_speed_multiplier == 1.0
    assert cfg.storage.picking_reserve_max_trays == 500
    assert cfg.stations.repacking_robot.count == 2
    assert cfg.stations.repacking_worker.count == 1
    assert cfg.stations.picking_robot.count == 2
    assert cfg.corridor_b_paths == 3
    assert cfg.corridor_c_paths == 2
    assert len(cfg.items) == 8
    # Verify initial reserve sum <= max trays
    assert sum(item.initial_picking_reserve_cases for item in cfg.items) <= cfg.storage.picking_reserve_max_trays


def test_reference_profiles_high_throughput_warehouse():
    cfg = load_warehouse_config("warehouse_sim/config/high_throughput_warehouse.yaml")
    assert cfg.profile_name == "high_throughput_warehouse"
    assert cfg.clock.initial_speed_multiplier == 100.0
    assert cfg.storage.picking_reserve_max_trays == 5000
    assert cfg.stations.repacking_robot.count == 8
    assert cfg.stations.repacking_worker.count == 3
    assert cfg.stations.picking_robot.count == 10
    assert cfg.corridor_b_paths == 11
    assert cfg.corridor_c_paths == 10
    assert len(cfg.items) == 18
    # Verify initial reserve sum <= max trays
    assert sum(item.initial_picking_reserve_cases for item in cfg.items) <= cfg.storage.picking_reserve_max_trays


def test_corridor_c_paths_default_fallback():
    cfg_dict = make_valid_config_dict()
    assert "corridor_c_paths" not in cfg_dict["transport"]
    cfg = WarehouseConfig.model_validate(cfg_dict)
    assert cfg.transport.corridor_c_paths == cfg.stations.picking_robot.count
    assert cfg.corridor_c_paths == cfg.stations.picking_robot.count
    assert cfg.corridor_b_paths == cfg.stations.repacking_robot.count + cfg.stations.repacking_worker.count


def test_corridor_c_paths_explicit_override():
    cfg_dict = make_valid_config_dict()
    cfg_dict["transport"]["corridor_c_paths"] = 4
    cfg = WarehouseConfig.model_validate(cfg_dict)
    assert cfg.transport.corridor_c_paths == 4
    assert cfg.corridor_c_paths == 4


def test_corridor_c_paths_invalid_raises():
    cfg_dict = make_valid_config_dict()
    cfg_dict["transport"]["corridor_c_paths"] = 0
    with pytest.raises(ValidationError):
        WarehouseConfig.model_validate(cfg_dict)

    cfg_dict["transport"]["corridor_c_paths"] = -1
    with pytest.raises(ValidationError):
        WarehouseConfig.model_validate(cfg_dict)

