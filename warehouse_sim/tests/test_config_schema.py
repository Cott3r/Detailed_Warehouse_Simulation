"""Unit tests for configuration schema and cross-field validators."""

import copy
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from warehouse_sim.src.config_schema import (
    ClockConfig,
    ConfigValidationError,
    CubatureConfig,
    ExactOrderLineSpec,
    ExactOrderSpec,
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
    assert cfg.transport.corridor_b_paths == 10
    assert cfg.corridor_b_paths == 10
    assert cfg.transport.corridor_c_paths == 4
    assert cfg.corridor_c_paths == 4
    assert len(cfg.items) == 8
    # Verify initial reserve sum <= max trays
    assert sum(item.initial_picking_reserve_cases for item in cfg.items) <= cfg.storage.picking_reserve_max_trays


def test_reference_profiles_default_warehouse_zero_reserve():
    base_cfg = load_warehouse_config("warehouse_sim/config/default_warehouse.yaml")
    zero_cfg = load_warehouse_config("warehouse_sim/config/default_warehouse_zero_reserve.yaml")
    assert zero_cfg.profile_name == "default_warehouse_zero_reserve"
    assert zero_cfg.clock == base_cfg.clock
    assert zero_cfg.storage == base_cfg.storage
    assert zero_cfg.stations == base_cfg.stations
    assert zero_cfg.transport == base_cfg.transport
    assert zero_cfg.corridor_b_paths == 10
    assert zero_cfg.corridor_c_paths == 4
    assert zero_cfg.loading_aids == base_cfg.loading_aids
    assert zero_cfg.cubatures == base_cfg.cubatures
    assert zero_cfg.pio_generator == base_cfg.pio_generator
    assert len(zero_cfg.items) == len(base_cfg.items) == 8
    assert all(item.initial_picking_reserve_cases == 0 for item in zero_cfg.items)
    assert [
        item.model_copy(update={"initial_picking_reserve_cases": base_item.initial_picking_reserve_cases})
        for item, base_item in zip(zero_cfg.items, base_cfg.items)
    ] == base_cfg.items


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


def test_corridor_b_paths_default_fallback():
    cfg_dict = make_valid_config_dict()
    assert "corridor_b_paths" not in cfg_dict["transport"]
    cfg = WarehouseConfig.model_validate(cfg_dict)
    expected = cfg.stations.repacking_robot.count + cfg.stations.repacking_worker.count
    assert cfg.transport.corridor_b_paths == expected
    assert cfg.corridor_b_paths == expected


def test_corridor_b_paths_explicit_override():
    cfg_dict = make_valid_config_dict()
    cfg_dict["transport"]["corridor_b_paths"] = 10
    cfg = WarehouseConfig.model_validate(cfg_dict)
    assert cfg.transport.corridor_b_paths == 10
    assert cfg.corridor_b_paths == 10


def test_corridor_b_paths_invalid_raises():
    cfg_dict = make_valid_config_dict()
    cfg_dict["transport"]["corridor_b_paths"] = 0
    with pytest.raises(ValidationError):
        WarehouseConfig.model_validate(cfg_dict)

    cfg_dict["transport"]["corridor_b_paths"] = -1
    with pytest.raises(ValidationError):
        WarehouseConfig.model_validate(cfg_dict)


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


def test_pio_generator_config_backward_compatibility_defaults():
    cfg = PIOGeneratorConfig(avg_items_needed_per_order=3.0)
    assert cfg.auto_generate_pios is True
    assert cfg.auto_wave_batch_size is None
    assert cfg.auto_mode == "statistical"
    assert cfg.exact_orders == []
    assert cfg.exact_wave_queue == []
    assert cfg.queue_exhausted_behavior == "stop"
    assert cfg.custom_options == {}
    assert cfg.effective_auto_generate_pios() is True

    default_cfg = load_warehouse_config("warehouse_sim/config/default_warehouse.yaml")
    assert default_cfg.pio_generator.auto_generate_pios is True
    assert default_cfg.pio_generator.auto_mode == "statistical"
    assert default_cfg.pio_generator.custom_options == {}


def test_pio_generator_legacy_custom_options_sync_and_effective_resolution():
    # Legacy form populates auto_generate_pios when not explicitly set
    cfg_legacy = PIOGeneratorConfig(
        avg_items_needed_per_order=3.0,
        custom_options={"auto_generate_pios": False},
    )
    assert cfg_legacy.auto_generate_pios is False
    assert cfg_legacy.custom_options == {"auto_generate_pios": False}
    assert cfg_legacy.effective_auto_generate_pios() is False

    # String "false" parses cleanly via TypeAdapter(bool) instead of Python bool("false") == True
    cfg_str_false = PIOGeneratorConfig(
        avg_items_needed_per_order=3.0,
        custom_options={"auto_generate_pios": "false"},
    )
    assert cfg_str_false.auto_generate_pios is False
    assert cfg_str_false.effective_auto_generate_pios() is False

    # Invalid boolean string in custom_options raises ValidationError
    with pytest.raises(ValidationError):
        PIOGeneratorConfig(
            avg_items_needed_per_order=3.0,
            custom_options={"auto_generate_pios": "invalid"},
        )

    # Explicit auto_generate_pios overrides conflicting custom_options and syncs it
    cfg_explicit = PIOGeneratorConfig(
        avg_items_needed_per_order=3.0,
        auto_generate_pios=False,
        custom_options={"auto_generate_pios": True, "other_key": 123},
    )
    assert cfg_explicit.auto_generate_pios is False
    assert cfg_explicit.custom_options == {"auto_generate_pios": False, "other_key": 123}
    assert cfg_explicit.effective_auto_generate_pios() is False

    # model_copy update on auto_generate_pios takes effect even when custom_options holds synced value
    cfg_copied = cfg_explicit.model_copy(update={"auto_generate_pios": True})
    assert cfg_copied.effective_auto_generate_pios() is True

    # Post-load mutation of custom_options["auto_generate_pios"] also takes effect
    cfg_mutated = PIOGeneratorConfig(avg_items_needed_per_order=3.0)
    assert cfg_mutated.effective_auto_generate_pios() is True
    cfg_mutated.custom_options["auto_generate_pios"] = False
    assert cfg_mutated.effective_auto_generate_pios() is False

    cfg_legacy.custom_options["auto_generate_pios"] = True
    assert cfg_legacy.effective_auto_generate_pios() is True


def test_exact_order_line_and_order_spec_validation():
    line = ExactOrderLineSpec(item_number="  SKU-001  ", cases_needed=3)
    assert line.item_number == "SKU-001"
    assert line.cases_needed == 3

    for bad_item in ["", "   ", "\t\n"]:
        with pytest.raises(ValidationError):
            ExactOrderLineSpec(item_number=bad_item, cases_needed=1)

    for bad_cases in [0, -2]:
        with pytest.raises(ValidationError):
            ExactOrderLineSpec(item_number="SKU-001", cases_needed=bad_cases)

    order = ExactOrderSpec(
        lines=[line],
        simultaneous_items_picked=1,
        planned_start_lead_time_s=0.0,
        staging_slack_time_s=0.5,
    )
    assert len(order.lines) == 1
    assert order.simultaneous_items_picked == 1
    assert order.planned_start_lead_time_s == 0.0
    assert order.staging_slack_time_s == 0.5

    with pytest.raises(ValidationError):
        ExactOrderSpec(lines=[])
    with pytest.raises(ValidationError):
        ExactOrderSpec(lines=[line], simultaneous_items_picked=0)
    with pytest.raises(ValidationError):
        ExactOrderSpec(lines=[line], planned_start_lead_time_s=-1.0)
    with pytest.raises(ValidationError):
        ExactOrderSpec(lines=[line], staging_slack_time_s=0.0)


def test_pio_generator_exact_mode_and_wave_queue_validation():
    sample_order = ExactOrderSpec(lines=[ExactOrderLineSpec(item_number="SKU-001", cases_needed=2)])

    # exact_repeat requires non-empty exact_orders when auto_generate_pios is True
    with pytest.raises(ValidationError, match="exact_orders"):
        PIOGeneratorConfig(avg_items_needed_per_order=2.0, auto_mode="exact_repeat")

    # Passes when auto_generate_pios is False (explicit or legacy custom_options)
    cfg_repeat_disabled = PIOGeneratorConfig(
        avg_items_needed_per_order=2.0,
        auto_mode="exact_repeat",
        auto_generate_pios=False,
    )
    assert cfg_repeat_disabled.auto_mode == "exact_repeat"

    cfg_repeat_legacy_disabled = PIOGeneratorConfig(
        avg_items_needed_per_order=2.0,
        auto_mode="exact_repeat",
        custom_options={"auto_generate_pios": False},
    )
    assert cfg_repeat_legacy_disabled.auto_generate_pios is False

    # exact_queue requires non-empty exact_wave_queue when auto_generate_pios is True
    with pytest.raises(ValidationError, match="exact_wave_queue"):
        PIOGeneratorConfig(avg_items_needed_per_order=2.0, auto_mode="exact_queue")

    cfg_queue_disabled = PIOGeneratorConfig(
        avg_items_needed_per_order=2.0,
        auto_mode="exact_queue",
        auto_generate_pios=False,
    )
    assert cfg_queue_disabled.auto_mode == "exact_queue"

    # Empty inner waves are always rejected regardless of auto_generate_pios
    with pytest.raises(ValidationError, match="empty waves"):
        PIOGeneratorConfig(
            avg_items_needed_per_order=2.0,
            auto_mode="exact_queue",
            exact_wave_queue=[[sample_order], []],
        )
    with pytest.raises(ValidationError, match="empty waves"):
        PIOGeneratorConfig(
            avg_items_needed_per_order=2.0,
            auto_generate_pios=False,
            exact_wave_queue=[[]],
        )

    # auto_wave_batch_size and queue_exhausted_behavior bounds
    cfg_valid_exact = PIOGeneratorConfig(
        avg_items_needed_per_order=2.0,
        auto_wave_batch_size=3,
        auto_mode="exact_queue",
        exact_wave_queue=[[sample_order]],
        queue_exhausted_behavior="fallback_statistical",
    )
    assert cfg_valid_exact.auto_wave_batch_size == 3
    assert cfg_valid_exact.queue_exhausted_behavior == "fallback_statistical"

    with pytest.raises(ValidationError):
        PIOGeneratorConfig(avg_items_needed_per_order=2.0, auto_wave_batch_size=0)


def test_warehouse_config_exact_orders_cross_field_validation():
    # Valid exact_orders and exact_wave_queue pass
    cfg_dict = make_valid_config_dict()
    cfg_dict["pio_generator"]["auto_mode"] = "exact_repeat"
    cfg_dict["pio_generator"]["exact_orders"] = [
        {"lines": [{"item_number": "SKU-001", "cases_needed": 4}], "simultaneous_items_picked": 1}
    ]
    cfg_dict["pio_generator"]["exact_wave_queue"] = [
        [{"lines": [{"item_number": "SKU-001", "cases_needed": 2}]}]
    ]
    cfg = WarehouseConfig.model_validate(cfg_dict)
    assert len(cfg.pio_generator.exact_orders) == 1
    assert len(cfg.pio_generator.exact_wave_queue) == 1

    # Unknown SKU in exact_orders raises ValidationError
    bad_repeat_dict = make_valid_config_dict()
    bad_repeat_dict["pio_generator"]["auto_mode"] = "exact_repeat"
    bad_repeat_dict["pio_generator"]["exact_orders"] = [
        {"lines": [{"item_number": "SKU-UNKNOWN", "cases_needed": 1}]}
    ]
    with pytest.raises(ValidationError, match="unknown SKU 'SKU-UNKNOWN'"):
        WarehouseConfig.model_validate(bad_repeat_dict)

    # Unknown SKU in exact_wave_queue raises ValidationError
    bad_queue_dict = make_valid_config_dict()
    bad_queue_dict["pio_generator"]["auto_mode"] = "exact_queue"
    bad_queue_dict["pio_generator"]["exact_wave_queue"] = [
        [{"lines": [{"item_number": "SKU-MISSING", "cases_needed": 2}]}]
    ]
    with pytest.raises(ValidationError, match="unknown SKU 'SKU-MISSING'"):
        WarehouseConfig.model_validate(bad_queue_dict)

    # Single-case weight exceeding target_outbound_cubature max_weight_kg raises ValidationError
    heavy_case_dict = make_valid_config_dict()
    heavy_case_dict["cubatures"][0]["max_weight_kg"] = 4.0  # SKU-001 is 5.0 kg/case
    heavy_case_dict["pio_generator"]["auto_mode"] = "exact_repeat"
    heavy_case_dict["pio_generator"]["exact_orders"] = [
        {"lines": [{"item_number": "SKU-001", "cases_needed": 1}]}
    ]
    with pytest.raises(ValidationError, match="single-case weight.*exceeds target outbound cubature"):
        WarehouseConfig.model_validate(heavy_case_dict)

    # Single-case volume exceeding target_outbound_cubature max_load_volume_m3 raises ValidationError
    vol_case_dict = make_valid_config_dict()
    vol_case_dict["cubatures"].append(
        {
            "name": "CUB-SMALL-OUTBOUND",
            "loading_aid_code": "TRAY-STD",
            "max_base_area_m2": 0.24,
            "max_height_m": 0.35,
            "max_total_volume_m3": 0.05,
            "max_load_volume_m3": 0.005,  # SKU-001 case is 0.009 m3
            "max_weight_kg": 35.0,
        }
    )
    vol_case_dict["pio_generator"]["target_outbound_cubature"] = "CUB-SMALL-OUTBOUND"
    vol_case_dict["pio_generator"]["auto_mode"] = "exact_queue"
    vol_case_dict["pio_generator"]["exact_wave_queue"] = [
        [{"lines": [{"item_number": "SKU-001", "cases_needed": 1}]}]
    ]
    with pytest.raises(ValidationError, match="single-case volume.*exceeds target outbound cubature"):
        WarehouseConfig.model_validate(vol_case_dict)


def _load_default_yaml_dict() -> dict:
    """Load the baseline default_warehouse.yaml into a fresh dictionary."""
    default_yaml_path = (
        Path(__file__).resolve().parents[1] / "config" / "default_warehouse.yaml"
    )
    with default_yaml_path.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle)
    assert isinstance(data, dict)
    return data


def _write_yaml_profile(
    base_data: dict,
    out_path: Path,
    *,
    pio_updates: dict | None = None,
    mutator=None,
) -> Path:
    """Write a modified copy of base_data as a YAML profile on disk."""
    payload = copy.deepcopy(base_data)
    if pio_updates:
        payload["pio_generator"].update(pio_updates)
    if mutator is not None:
        mutator(payload)
    out_path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    return out_path


def test_load_yaml_exact_repeat_and_exact_queue_profiles(tmp_path: Path):
    base_data = _load_default_yaml_dict()

    repeat_yaml = _write_yaml_profile(
        base_data,
        tmp_path / "exact_repeat.yaml",
        pio_updates={
            "auto_mode": "exact_repeat",
            "auto_wave_batch_size": 2,
            "exact_orders": [
                {
                    "lines": [
                        {"item_number": "SKU-1001", "cases_needed": 3},
                        {"item_number": "SKU-3002", "cases_needed": 2},
                    ],
                    "simultaneous_items_picked": 1,
                    "planned_start_lead_time_s": 45.0,
                    "staging_slack_time_s": 240.0,
                }
            ],
        },
    )
    cfg_repeat = load_warehouse_config(repeat_yaml)
    assert cfg_repeat.pio_generator.auto_generate_pios is True
    assert cfg_repeat.pio_generator.effective_auto_generate_pios() is True
    assert cfg_repeat.pio_generator.auto_mode == "exact_repeat"
    assert cfg_repeat.pio_generator.auto_wave_batch_size == 2
    assert len(cfg_repeat.pio_generator.exact_orders) == 1
    repeat_order = cfg_repeat.pio_generator.exact_orders[0]
    assert [(line.item_number, line.cases_needed) for line in repeat_order.lines] == [
        ("SKU-1001", 3),
        ("SKU-3002", 2),
    ]
    assert repeat_order.simultaneous_items_picked == 1
    assert repeat_order.planned_start_lead_time_s == 45.0
    assert repeat_order.staging_slack_time_s == 240.0

    queue_yaml = _write_yaml_profile(
        base_data,
        tmp_path / "exact_queue.yaml",
        pio_updates={
            "auto_mode": "exact_queue",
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
                    {
                        "lines": [{"item_number": "SKU-1002", "cases_needed": 5}],
                        "simultaneous_items_picked": 1,
                    },
                ],
            ],
        },
    )
    cfg_queue = load_warehouse_config(queue_yaml)
    assert cfg_queue.pio_generator.auto_generate_pios is True
    assert cfg_queue.pio_generator.effective_auto_generate_pios() is True
    assert cfg_queue.pio_generator.auto_mode == "exact_queue"
    assert cfg_queue.pio_generator.queue_exhausted_behavior == "fallback_statistical"
    assert cfg_queue.pio_generator.auto_wave_batch_size == 2
    assert len(cfg_queue.pio_generator.exact_wave_queue) == 2
    wave_1, wave_2 = cfg_queue.pio_generator.exact_wave_queue
    assert len(wave_1) == 1
    assert [(line.item_number, line.cases_needed) for line in wave_1[0].lines] == [
        ("SKU-1001", 2),
        ("SKU-3002", 1),
    ]
    assert len(wave_2) == 2
    assert [(line.item_number, line.cases_needed) for line in wave_2[0].lines] == [
        ("SKU-2001", 4),
    ]
    assert [(line.item_number, line.cases_needed) for line in wave_2[1].lines] == [
        ("SKU-1002", 5),
    ]
    assert wave_2[1].simultaneous_items_picked == 1

    def _clear_top_level_auto(payload: dict) -> None:
        payload["pio_generator"].pop("auto_generate_pios", None)

    legacy_yaml = _write_yaml_profile(
        base_data,
        tmp_path / "legacy_disabled.yaml",
        pio_updates={"custom_options": {"auto_generate_pios": False}},
        mutator=_clear_top_level_auto,
    )
    cfg_legacy = load_warehouse_config(legacy_yaml)
    assert cfg_legacy.pio_generator.auto_generate_pios is False
    assert cfg_legacy.pio_generator.custom_options == {"auto_generate_pios": False}
    assert cfg_legacy.pio_generator.effective_auto_generate_pios() is False


def test_load_yaml_rejects_invalid_exact_configs(tmp_path: Path):
    base_data = _load_default_yaml_dict()

    def _shrink_pallet_weight(payload: dict) -> None:
        payload["cubatures"][0]["max_weight_kg"] = 5.0  # SKU-1001 is 12.5 kg/case

    def _use_tiny_outbound_cubature(payload: dict) -> None:
        payload["cubatures"].append(
            {
                "name": "CUB-SMALL-OUTBOUND",
                "loading_aid_code": "TRAY-STD",
                "max_base_area_m2": 0.24,
                "max_height_m": 0.35,
                "max_total_volume_m3": 0.05,
                "max_load_volume_m3": 0.005,  # SKU-1001 case is 0.027664 m3
                "max_weight_kg": 35.0,
            }
        )
        payload["pio_generator"]["target_outbound_cubature"] = "CUB-SMALL-OUTBOUND"

    invalid_cases = [
        (
            "unknown_sku.yaml",
            {
                "auto_mode": "exact_repeat",
                "exact_orders": [
                    {"lines": [{"item_number": "SKU-DOES-NOT-EXIST", "cases_needed": 1}]}
                ],
            },
            None,
            "unknown SKU 'SKU-DOES-NOT-EXIST'",
        ),
        (
            "empty_inner_wave.yaml",
            {
                "auto_mode": "exact_queue",
                "exact_wave_queue": [
                    [{"lines": [{"item_number": "SKU-1001", "cases_needed": 1}]}],
                    [],
                ],
            },
            None,
            "empty waves",
        ),
        (
            "weight_overflow.yaml",
            {
                "auto_mode": "exact_repeat",
                "exact_orders": [
                    {"lines": [{"item_number": "SKU-1001", "cases_needed": 1}]}
                ],
            },
            _shrink_pallet_weight,
            "single-case weight.*exceeds target outbound cubature",
        ),
        (
            "volume_overflow.yaml",
            {
                "auto_mode": "exact_queue",
                "exact_wave_queue": [
                    [{"lines": [{"item_number": "SKU-1001", "cases_needed": 1}]}]
                ],
            },
            _use_tiny_outbound_cubature,
            "single-case volume.*exceeds target outbound cubature",
        ),
        (
            "empty_exact_repeat.yaml",
            {
                "auto_generate_pios": True,
                "auto_mode": "exact_repeat",
                "exact_orders": [],
            },
            None,
            "exact_orders",
        ),
        (
            "empty_exact_queue.yaml",
            {
                "auto_generate_pios": True,
                "auto_mode": "exact_queue",
                "exact_wave_queue": [],
            },
            None,
            "exact_wave_queue",
        ),
    ]

    for filename, pio_updates, mutator, error_pattern in invalid_cases:
        bad_yaml = _write_yaml_profile(
            base_data,
            tmp_path / filename,
            pio_updates=pio_updates,
            mutator=mutator,
        )
        with pytest.raises((ValidationError, ConfigValidationError), match=error_pattern):
            load_warehouse_config(bad_yaml)


