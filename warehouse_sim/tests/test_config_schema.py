"""Unit tests for configuration schema and cross-field validators."""

import copy
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError
from sqlmodel import select

from warehouse_sim.backend.runtime import RunnerRegistry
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
    ProceduralCatalogConfig,
    RepackingStationGroupConfig,
    StationsConfig,
    StorageConfig,
    TransportDurationsConfig,
    WarehouseConfig,
    load_warehouse_config,
    yaml_safe_dump_fast,
    yaml_safe_load_fast,
)
from warehouse_sim.src.models import Item
from warehouse_sim.src.services.sim_service import SimulationManager
from warehouse_sim.src.simulation.bootstrap import StateBootstrapper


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
    assert zero_cfg.storage.zero_initial_picking_reserve is True
    assert base_cfg.storage.zero_initial_picking_reserve is False
    assert (
        zero_cfg.storage.model_copy(update={"zero_initial_picking_reserve": False})
        == base_cfg.storage
    )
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


def _make_base_profile_without_items(
    *,
    profile_name: str = "proc_warehouse",
    picking_reserve_max_trays: int = 500,
    zero_initial_picking_reserve: bool = False,
) -> dict:
    base = make_valid_config_dict()
    base["profile_name"] = profile_name
    base["storage"]["picking_reserve_max_trays"] = picking_reserve_max_trays
    if zero_initial_picking_reserve:
        base["storage"]["zero_initial_picking_reserve"] = True
    base.pop("items")
    return base


def _make_procedural_spec_dict(
    *,
    total_skus: int = 10_000,
    seed: int = 42,
    max_total_initial_reserve_cases: int | None = 250,
    reserve_range: list[int] | None = None,
) -> dict:
    res_range = reserve_range if reserve_range is not None else [0, 5]
    return {
        "seed": seed,
        "total_skus": total_skus,
        "sku_prefix": "SKU-",
        "pkv_prefix": "PKV-",
        "max_total_initial_reserve_cases": max_total_initial_reserve_cases,
        "archetypes": [
            {
                "code": "FAST",
                "name_prefix": "Fast Mover",
                "abc_class": "A",
                "share_weight": 0.2,
                "weight_kg_per_case": [2.0, 8.0],
                "case_length_m": [0.25, 0.35],
                "case_width_m": [0.20, 0.30],
                "case_height_m": [0.15, 0.25],
                "layers_per_pallet": [4, 6],
                "cases_per_layer": [6, 10],
                "initial_high_bay_pallets": [2, 5],
                "initial_picking_reserve_cases": res_range,
                "robot_depalletizable": True,
            },
            {
                "code": "SLOW",
                "name_prefix": "Slow Mover",
                "abc_class": "C",
                "share_weight": 0.8,
                "weight_kg_per_case": [1.0, 6.0],
                "case_length_m": [0.20, 0.30],
                "case_width_m": [0.20, 0.28],
                "case_height_m": [0.12, 0.20],
                "layers_per_pallet": [3, 5],
                "cases_per_layer": [6, 12],
                "initial_high_bay_pallets": [1, 3],
                "initial_picking_reserve_cases": [0, 0],
                "robot_depalletizable_prob": 0.75,
            },
        ],
    }


def test_external_item_catalog_file_explicit_and_procedural_10k(tmp_path: Path):
    catalogs_dir = tmp_path / "catalogs"
    catalogs_dir.mkdir()

    # 1. Explicit external catalog via relative path catalogs/custom.yaml
    explicit_items = copy.deepcopy(make_valid_config_dict()["items"])
    explicit_items.append(
        {
            "item_number": "SKU-002",
            "name": "Test Item 2",
            "weight_kg_per_case": 4.0,
            "abc_class": "B",
            "initial_high_bay_pallets": 6,
            "initial_picking_reserve_cases": 10,
            "default_pkv_code": "PKV-02",
            "packaging_versions": [
                {
                    "version_code": "PKV-02",
                    "layers_per_pallet": 4,
                    "cases_per_layer": 8,
                    "case_length_m": 0.25,
                    "case_width_m": 0.20,
                    "case_height_m": 0.15,
                    "robot_depalletizable": True,
                    "robot_palletizable": True,
                }
            ],
        }
    )
    (catalogs_dir / "custom.yaml").write_text(
        yaml_safe_dump_fast({"catalog_name": "custom_explicit", "items": explicit_items}),
        encoding="utf-8",
    )

    explicit_profile_path = tmp_path / "explicit_profile.yaml"
    explicit_payload = _make_base_profile_without_items(profile_name="explicit_ext")
    explicit_payload["item_catalog_file"] = "catalogs/custom.yaml"
    explicit_profile_path.write_text(yaml_safe_dump_fast(explicit_payload), encoding="utf-8")

    explicit_cfg = load_warehouse_config(explicit_profile_path)
    assert explicit_cfg.item_catalog_file == "catalogs/custom.yaml"
    assert explicit_cfg.procedural_catalog is None
    assert [it.item_number for it in explicit_cfg.items] == ["SKU-001", "SKU-002"]

    dumped_explicit = explicit_cfg.model_dump()
    assert "items" in dumped_explicit
    assert "item_catalog_file" not in dumped_explicit
    assert "procedural_catalog" not in dumped_explicit
    assert WarehouseConfig.model_validate(dumped_explicit).items == explicit_cfg.items

    persisted_explicit = yaml_safe_load_fast(explicit_cfg.to_persisted_yaml())
    assert "items" in persisted_explicit
    assert "item_catalog_file" not in persisted_explicit
    assert WarehouseConfig.model_validate(persisted_explicit).items == explicit_cfg.items

    # 2. Procedural external catalog generating 10,000 SKUs
    proc_spec = _make_procedural_spec_dict(total_skus=10_000, seed=77, max_total_initial_reserve_cases=250)
    (catalogs_dir / "proc_10k.yaml").write_text(
        yaml_safe_dump_fast({"catalog_name": "proc_10k", "procedural": proc_spec}),
        encoding="utf-8",
    )

    proc_profile_path = tmp_path / "proc_profile.yaml"
    proc_payload = _make_base_profile_without_items(profile_name="proc_ext_10k")
    proc_payload["item_catalog_file"] = "catalogs/proc_10k.yaml"
    proc_profile_path.write_text(yaml_safe_dump_fast(proc_payload), encoding="utf-8")

    proc_cfg = load_warehouse_config(proc_profile_path)
    assert len(proc_cfg.items) == 10_000
    assert isinstance(proc_cfg.procedural_catalog, ProceduralCatalogConfig)
    assert proc_cfg.procedural_catalog.total_skus == 10_000

    persisted_yaml = proc_cfg.to_persisted_yaml()
    assert len(persisted_yaml.encode("utf-8")) < 10_000
    parsed_persisted = yaml_safe_load_fast(persisted_yaml)
    assert "procedural_catalog" in parsed_persisted
    assert "items" not in parsed_persisted
    assert "item_catalog_file" not in parsed_persisted

    # Reload offline without disk files or context
    reloaded = WarehouseConfig.model_validate(parsed_persisted)
    assert reloaded.items == proc_cfg.items


def test_inline_procedural_catalog_10k_compact_round_trip():
    cfg_dict = _make_base_profile_without_items(profile_name="inline_proc_10k")
    proc_spec = _make_procedural_spec_dict(
        total_skus=10_000,
        seed=123,
        max_total_initial_reserve_cases=200,
    )
    proc_spec["archetypes"].append(
        {
            "code": "FIXED_BULK",
            "name_prefix": "Fixed Bulk",
            "abc_class": "B",
            "count": 1000,
            "weight_kg_per_case": [3.0, 7.0],
            "case_length_m": [0.25, 0.35],
            "case_width_m": [0.20, 0.28],
            "case_height_m": [0.15, 0.22],
            "layers_per_pallet": [4, 5],
            "cases_per_layer": [8, 10],
            "initial_high_bay_pallets": [2, 4],
            "initial_picking_reserve_cases": [0, 0],
            "robot_depalletizable": None,
        }
    )
    cfg_dict["procedural_catalog"] = proc_spec
    cfg_snapshot = copy.deepcopy(cfg_dict)

    cfg = WarehouseConfig.model_validate(cfg_dict)
    # Input dictionary must not be mutated
    assert cfg_dict == cfg_snapshot
    assert len(cfg.items) == 10_000
    assert cfg.procedural_catalog is not None

    # model_dump() retains items for backward compatibility
    dumped = cfg.model_dump()
    assert len(dumped["items"]) == 10_000
    assert "procedural_catalog" not in dumped
    assert WarehouseConfig.model_validate(dumped).items == cfg.items

    # to_persisted_yaml() emits compact procedural_catalog without expanded items
    persisted_yaml = cfg.to_persisted_yaml()
    assert len(persisted_yaml.encode("utf-8")) < 10_000
    parsed = yaml_safe_load_fast(persisted_yaml)
    assert "procedural_catalog" in parsed
    assert "items" not in parsed

    reloaded = WarehouseConfig.model_validate(parsed)
    assert reloaded.items == cfg.items


def test_catalog_source_exclusivity_missing_and_duplicate_rejections(tmp_path: Path):
    # 1. Empty items: []
    empty_items_dict = make_valid_config_dict()
    empty_items_dict["items"] = []
    with pytest.raises(ValidationError, match="must not be empty"):
        WarehouseConfig.model_validate(empty_items_dict)

    # 2. Zero catalog sources
    no_source_dict = _make_base_profile_without_items()
    with pytest.raises(ValidationError, match="exactly one catalog source"):
        WarehouseConfig.model_validate(no_source_dict)

    no_source_none_dict = make_valid_config_dict()
    no_source_none_dict["items"] = None
    with pytest.raises(ValidationError, match="exactly one catalog source"):
        WarehouseConfig.model_validate(no_source_none_dict)

    # 3. Conflicting multiple catalog sources
    proc_spec = _make_procedural_spec_dict(total_skus=5, max_total_initial_reserve_cases=10)
    catalog_file = tmp_path / "small_cat.yaml"
    catalog_file.write_text(
        yaml_safe_dump_fast({"items": copy.deepcopy(make_valid_config_dict()["items"])}),
        encoding="utf-8",
    )

    conflict_items_file = make_valid_config_dict()
    conflict_items_file["item_catalog_file"] = str(catalog_file)
    with pytest.raises(ValidationError, match="exactly one catalog source"):
        WarehouseConfig.model_validate(conflict_items_file)

    conflict_items_proc = make_valid_config_dict()
    conflict_items_proc["procedural_catalog"] = proc_spec
    with pytest.raises(ValidationError, match="exactly one catalog source"):
        WarehouseConfig.model_validate(conflict_items_proc)

    conflict_file_proc = _make_base_profile_without_items()
    conflict_file_proc["item_catalog_file"] = str(catalog_file)
    conflict_file_proc["procedural_catalog"] = proc_spec
    with pytest.raises(ValidationError, match="exactly one catalog source"):
        WarehouseConfig.model_validate(conflict_file_proc)

    # 4. Missing item_catalog_file
    missing_file_profile = tmp_path / "missing_cat_profile.yaml"
    missing_payload = _make_base_profile_without_items()
    missing_payload["item_catalog_file"] = "catalogs/non_existent_catalog.yaml"
    missing_file_profile.write_text(yaml_safe_dump_fast(missing_payload), encoding="utf-8")
    with pytest.raises(FileNotFoundError):
        load_warehouse_config(missing_file_profile)

    # 5. Duplicate item_number
    dup_sku_dict = make_valid_config_dict()
    dup_sku_dict["items"].append(copy.deepcopy(dup_sku_dict["items"][0]))
    with pytest.raises(ValidationError, match="Duplicate item_number: 'SKU-001'"):
        WarehouseConfig.model_validate(dup_sku_dict)

    # 6. Duplicate PKV version_code on same item
    dup_pkv_dict = make_valid_config_dict()
    dup_pkv_dict["items"][0]["packaging_versions"].append(
        copy.deepcopy(dup_pkv_dict["items"][0]["packaging_versions"][0])
    )
    with pytest.raises(ValidationError, match="Duplicate PKV version_code 'PKV-01' on item 'SKU-001'"):
        WarehouseConfig.model_validate(dup_pkv_dict)


def test_simulation_manager_diskless_sqlite_reload_round_trip(tmp_path: Path):
    catalogs_dir = tmp_path / "catalogs"
    catalogs_dir.mkdir()

    proc_spec = _make_procedural_spec_dict(total_skus=20, seed=99, max_total_initial_reserve_cases=30)
    catalog_path = catalogs_dir / "proc_20.yaml"
    catalog_path.write_text(
        yaml_safe_dump_fast({"catalog_name": "proc_20", "procedural": proc_spec}),
        encoding="utf-8",
    )

    profile_path = tmp_path / "proc_20_profile.yaml"
    profile_payload = _make_base_profile_without_items(profile_name="proc_20_profile")
    profile_payload["item_catalog_file"] = "catalogs/proc_20.yaml"
    profile_path.write_text(yaml_safe_dump_fast(profile_payload), encoding="utf-8")

    db_url = f"sqlite:///{tmp_path / 'diskless_roundtrip.db'}"
    mgr = SimulationManager(db_url=db_url)
    loaded_cfg = mgr.load_config(profile_path)
    expected_item_numbers = [it.item_number for it in loaded_cfg.items]
    assert len(expected_item_numbers) == 20

    # Delete BOTH temporary YAML files from disk before creating/resuming state
    profile_path.unlink()
    catalog_path.unlink()
    assert not profile_path.exists()
    assert not catalog_path.exists()

    with mgr.db.unit_of_work() as uow:
        persisted_profile = uow.profiles.get_by_name("proc_20_profile")
        assert persisted_profile is not None
        parsed_prof_yaml = yaml_safe_load_fast(persisted_profile.config_yaml)
        assert "procedural_catalog" in parsed_prof_yaml
        assert "items" not in parsed_prof_yaml

    state_summary = mgr.create_state("proc_20_profile", "diskless_state")
    metrics = mgr.step(60.0)
    assert metrics.sim_time_s == 60.0

    # Resume from a fresh SimulationManager instance with zero disk files
    mgr_reloaded = SimulationManager(db_url=db_url)
    resumed = mgr_reloaded.resume_state(state_summary.state_id)
    assert resumed.state_id == state_summary.state_id

    with mgr_reloaded.db.unit_of_work() as uow:
        db_items = uow.session.exec(
            select(Item)
            .where(Item.state_id == state_summary.state_id)
            .order_by(Item.item_number)
        ).all()
        assert [it.item_number for it in db_items] == sorted(expected_item_numbers)

    # Also verify StateBootstrapper.initialize_state_from_config persists compact procedural YAML directly
    with mgr_reloaded.db.unit_of_work() as uow:
        boot_state = StateBootstrapper.initialize_state_from_config(
            uow=uow,
            profile_name="direct_bootstrap_proc",
            state_name="s_boot",
            config=loaded_cfg,
        )
        boot_profile = uow.profiles.get_by_id(boot_state.profile_id)
        assert boot_profile is not None
        parsed_boot = yaml_safe_load_fast(boot_profile.config_yaml)
        assert "procedural_catalog" in parsed_boot
        assert "items" not in parsed_boot


def test_runner_registry_discovers_profile_name_and_ignores_catalog_subdir(tmp_path: Path):
    cfg_dir = tmp_path / "cfg_dir"
    catalogs_dir = cfg_dir / "catalogs"
    catalogs_dir.mkdir(parents=True)

    proc_spec = _make_procedural_spec_dict(total_skus=10, seed=11, max_total_initial_reserve_cases=10)
    (catalogs_dir / "alpha_catalog.yaml").write_text(
        yaml_safe_dump_fast({"catalog_name": "alpha_catalog", "procedural": proc_spec}),
        encoding="utf-8",
    )

    profile_payload = _make_base_profile_without_items(profile_name="canonical_alpha_profile")
    profile_payload["item_catalog_file"] = "catalogs/alpha_catalog.yaml"
    # Filename deliberately differs from top-level profile_name
    (cfg_dir / "different_filename.yaml").write_text(
        yaml_safe_dump_fast(profile_payload),
        encoding="utf-8",
    )

    registry = RunnerRegistry(db_url=tmp_path / "registry.db", config_dir=cfg_dir)
    discovered = registry.list_profiles_with_states()
    assert [p.profile_name for p in discovered] == ["canonical_alpha_profile"]

    runner = registry.get_or_create_runner("canonical_alpha_profile")
    assert runner.profile_name == "canonical_alpha_profile"
    assert runner.manager._config is not None
    assert len(runner.manager._config.items) == 10


def test_zero_initial_picking_reserve_override_and_round_trip(tmp_path: Path):
    catalogs_dir = tmp_path / "catalogs"
    catalogs_dir.mkdir()

    # 1. Explicit external catalog whose raw items exceed picking_reserve_max_trays (200 > 50)
    raw_items = copy.deepcopy(make_valid_config_dict()["items"])
    raw_items[0]["initial_picking_reserve_cases"] = 100
    second_item = copy.deepcopy(raw_items[0])
    second_item["item_number"] = "SKU-002"
    second_item["packaging_versions"][0]["version_code"] = "PKV-02"
    second_item["default_pkv_code"] = "PKV-02"
    raw_items.append(second_item)

    (catalogs_dir / "explicit_heavy_reserve.yaml").write_text(
        yaml_safe_dump_fast({"items": raw_items}),
        encoding="utf-8",
    )
    exp_profile = tmp_path / "zero_exp.yaml"
    exp_payload = _make_base_profile_without_items(
        profile_name="zero_exp",
        picking_reserve_max_trays=50,
        zero_initial_picking_reserve=True,
    )
    exp_payload["item_catalog_file"] = "catalogs/explicit_heavy_reserve.yaml"
    exp_profile.write_text(yaml_safe_dump_fast(exp_payload), encoding="utf-8")

    exp_cfg = load_warehouse_config(exp_profile)
    assert all(it.initial_picking_reserve_cases == 0 for it in exp_cfg.items)
    exp_reloaded = WarehouseConfig.model_validate(yaml_safe_load_fast(exp_cfg.to_persisted_yaml()))
    assert all(it.initial_picking_reserve_cases == 0 for it in exp_reloaded.items)

    # 2. Procedural catalog whose raw reserve would exceed picking_reserve_max_trays
    proc_spec = _make_procedural_spec_dict(
        total_skus=50,
        seed=55,
        max_total_initial_reserve_cases=None,
        reserve_range=[5, 10],
    )
    (catalogs_dir / "proc_heavy_reserve.yaml").write_text(
        yaml_safe_dump_fast({"procedural": proc_spec}),
        encoding="utf-8",
    )
    proc_profile = tmp_path / "zero_proc.yaml"
    proc_payload = _make_base_profile_without_items(
        profile_name="zero_proc",
        picking_reserve_max_trays=20,
        zero_initial_picking_reserve=True,
    )
    proc_payload["item_catalog_file"] = "catalogs/proc_heavy_reserve.yaml"
    proc_profile.write_text(yaml_safe_dump_fast(proc_payload), encoding="utf-8")

    proc_cfg = load_warehouse_config(proc_profile)
    assert len(proc_cfg.items) == 50
    assert all(it.initial_picking_reserve_cases == 0 for it in proc_cfg.items)

    persisted_proc = yaml_safe_load_fast(proc_cfg.to_persisted_yaml())
    assert persisted_proc["storage"]["zero_initial_picking_reserve"] is True
    assert "procedural_catalog" in persisted_proc
    assert "items" not in persisted_proc

    proc_reloaded = WarehouseConfig.model_validate(persisted_proc)
    assert all(it.initial_picking_reserve_cases == 0 for it in proc_reloaded.items)


def test_reference_profile_warehouse_10000_skus():
    cfg1 = load_warehouse_config("warehouse_sim/config/warehouse_10000_skus.yaml")
    cfg2 = load_warehouse_config("warehouse_sim/config/warehouse_10000_skus.yaml")

    assert cfg1.profile_name == "warehouse_10000_skus"
    assert cfg1.items == cfg2.items
    assert len(cfg1.items) == 10_000

    item_numbers = [item.item_number for item in cfg1.items]
    assert len(set(item_numbers)) == 10_000
    assert item_numbers == [f"SKU-{idx:05d}" for idx in range(1, 10_001)]
    assert {item.abc_class for item in cfg1.items} == {"A", "B", "C"}

    total_pallets = sum(item.initial_high_bay_pallets for item in cfg1.items)
    assert 20_000 <= total_pallets <= 50_000

    total_reserve = sum(item.initial_picking_reserve_cases for item in cfg1.items)
    assert total_reserve <= 2500 <= cfg1.storage.picking_reserve_max_trays

    persisted_yaml = cfg1.to_persisted_yaml()
    assert len(persisted_yaml.encode("utf-8")) < 10_000
    reloaded = WarehouseConfig.model_validate(yaml_safe_load_fast(persisted_yaml))
    assert reloaded.items == cfg1.items


def test_runner_registry_ignores_catalogs_subdir(tmp_path: Path):
    registry = RunnerRegistry(
        db_url=f"sqlite:///{tmp_path / 'registry.db'}",
        config_dir=Path("warehouse_sim/config"),
    )
    profiles = registry.list_profiles_with_states()
    profile_names = [profile.profile_name for profile in profiles]
    assert sorted(profile_names) == [
        "default_warehouse",
        "default_warehouse_zero_reserve",
        "high_throughput_warehouse",
        "warehouse_10000_skus",
    ]
    assert all("catalog" not in name for name in profile_names)


