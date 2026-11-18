"""Unit tests for simplified_warehouse_sim Pydantic v2 Inbound/Outbound schemas."""

from __future__ import annotations

import copy
import json
import math
from typing import Any

import pytest
from pydantic import ValidationError

from simplified_warehouse_sim.schemas import InboundPayload, OutboundPayload


def _build_valid_inbound_dict() -> dict[str, Any]:
    """Return Section 5.1 Inbound example enriched with ADR-V4-04 derived fields."""
    return {
        "run_metadata": {
            "run_id": "OPT-2026-11-18T08:00:00Z",
            "solver_strategy": "MILP",
            "time_limit_seconds": 60,
        },
        "horizon": {
            "t_max": 4,
            "t_bucket_duration": 15.0,
        },
        "warehouse_config": {
            "total_capacity_s": 150,
            "safety_limit_s_lim": 100,
            "max_stations_a": 4,
            "max_station_spread_z_delta": 1,
        },
        "policy": {
            "objective_weights": [0.05, 0.65, 0.15, 0.15],
            "alpha_1_normal_penalty": 0.1,
            "alpha_2_safety_penalty": 5.0,
            "strict_deadline_mode": False,
        },
        "items": {
            "SKU_A": {
                "layer_proc_time_l": 2.5,
                "max_pallets_per_bucket_k": 2,
                "cases_per_pallet_cpp": 40,
                "cases_per_layer_cpl": 8,
                "initial_inventory_i0": 16,
                "pio_demand_o": {"1": 8, "2": 24, "3": 16, "4": 24},
                "layers_per_pallet_lpp": 5,
                "cumulative_demand_co": {"1": 8, "2": 32, "3": 48, "4": 72},
                "pre_replenishment_net_stock_ns_pre": {
                    "1": 8,
                    "2": -16,
                    "3": -32,
                    "4": -56,
                },
            },
            "SKU_B": {
                "layer_proc_time_l": 3.0,
                "max_pallets_per_bucket_k": 2,
                "cases_per_pallet_cpp": 36,
                "cases_per_layer_cpl": 6,
                "initial_inventory_i0": 12,
                "pio_demand_o": {"1": 12, "2": 18, "3": 24, "4": 18},
                "layers_per_pallet_lpp": 6,
                "cumulative_demand_co": {"1": 12, "2": 30, "3": 54, "4": 72},
                "pre_replenishment_net_stock_ns_pre": {
                    "1": 0,
                    "2": -18,
                    "3": -42,
                    "4": -60,
                },
            },
        },
    }


def _build_valid_outbound_dict() -> dict[str, Any]:
    """Return Section 5.2 Outbound example enriched with ADR-V4-04 derived fields."""
    return {
        "run_metadata": {
            "run_id": "OPT-2026-11-18T08:00:00Z",
            "status": "OPTIMAL",
            "objective_value_j": 1.54,
            "solve_time_seconds": 0.08,
        },
        "station_schedule": {
            "min_active_stations": 2,
            "max_active_stations": 2,
            "active_stations_z": {"1": 2, "2": 2, "3": 2, "4": 2},
        },
        "reserve_utilization": {
            "normal_utilization_theta1": {"1": 24.0, "2": 18.0, "3": 18.0, "4": 16.0},
            "excess_utilization_theta2": {"1": 0.0, "2": 0.0, "3": 0.0, "4": 0.0},
        },
        "item_schedules": {
            "SKU_A": {
                "completed_layers_n": {"1": 1, "2": 3, "3": 2, "4": 3},
                "replenished_cases_r": {"1": 8, "2": 24, "3": 16, "4": 24},
                "full_pallets_p_full": {"1": 0, "2": 0, "3": 0, "4": 0},
                "partial_pallets_p_part": {"1": 1, "2": 1, "3": 1, "4": 1},
                "partial_pallet_layers_n_part": {"1": 1, "2": 3, "3": 2, "4": 3},
                "effective_workload_w": {"1": 1.0, "2": 3.0, "3": 2.0, "4": 3.0},
                "on_hand_inventory_i": {"1": 16.0, "2": 16.0, "3": 16.0, "4": 16.0},
                "backlog_delta": {"1": 0.0, "2": 0.0, "3": 0.0, "4": 0.0},
                "total_pallets_retrieved": {"1": 1, "2": 1, "3": 1, "4": 1},
                "cumulative_cases_cr": {"1": 8, "2": 32, "3": 48, "4": 72},
                "cumulative_workload_cw": {"1": 1.0, "2": 4.0, "3": 6.0, "4": 9.0},
                "net_stock_ns": {"1": 16.0, "2": 16.0, "3": 16.0, "4": 16.0},
            },
            "SKU_B": {
                "completed_layers_n": {"1": 1, "2": 2, "3": 4, "4": 3},
                "replenished_cases_r": {"1": 6, "2": 12, "3": 24, "4": 18},
                "full_pallets_p_full": {"1": 0, "2": 0, "3": 0, "4": 0},
                "partial_pallets_p_part": {"1": 1, "2": 1, "3": 1, "4": 1},
                "partial_pallet_layers_n_part": {"1": 1, "2": 2, "3": 4, "4": 3},
                "effective_workload_w": {"1": 1.0, "2": 2.0, "3": 4.0, "4": 3.0},
                "on_hand_inventory_i": {"1": 6.0, "2": 0.0, "3": 0.0, "4": 0.0},
                "backlog_delta": {"1": 0.0, "2": 0.0, "3": 0.0, "4": 0.0},
                "total_pallets_retrieved": {"1": 1, "2": 1, "3": 1, "4": 1},
                "cumulative_cases_cr": {"1": 6, "2": 18, "3": 42, "4": 60},
                "cumulative_workload_cw": {"1": 1.0, "2": 3.0, "3": 7.0, "4": 10.0},
                "net_stock_ns": {"1": 6.0, "2": 0.0, "3": 0.0, "4": 0.0},
            },
        },
    }


def test_inbound_payload_happy_path_and_json_roundtrip() -> None:
    raw = _build_valid_inbound_dict()
    model = InboundPayload.model_validate(raw)

    assert model.horizon.t_max == 4
    assert model.items["SKU_A"].layers_per_pallet_lpp == 5
    assert model.items["SKU_A"].pre_replenishment_net_stock_ns_pre == {
        "1": 8,
        "2": -16,
        "3": -32,
        "4": -56,
    }
    assert model.items["SKU_B"].cumulative_demand_co == {
        "1": 12,
        "2": 30,
        "3": 54,
        "4": 72,
    }

    serialized = model.model_dump_json()
    reloaded = InboundPayload.model_validate_json(serialized)
    assert reloaded == model


def test_outbound_payload_happy_path_json_roundtrip_and_signed_net_stock() -> None:
    raw = _build_valid_outbound_dict()
    model = OutboundPayload.model_validate(raw)

    assert model.t_max == 4
    assert "t_max" not in model.model_dump()
    assert model.item_schedules["SKU_A"].cumulative_cases_cr["4"] == 72
    assert model.item_schedules["SKU_B"].cumulative_workload_cw["4"] == 10.0

    reloaded = OutboundPayload.model_validate_json(model.model_dump_json())
    assert reloaded == model

    # Negative net_stock_ns must be accepted when backlog_delta exceeds on_hand_inventory_i
    with_backlog = copy.deepcopy(raw)
    with_backlog["item_schedules"]["SKU_B"]["on_hand_inventory_i"]["4"] = 0.0
    with_backlog["item_schedules"]["SKU_B"]["backlog_delta"]["4"] = 5.0
    with_backlog["item_schedules"]["SKU_B"]["net_stock_ns"]["4"] = -5.0
    backlog_model = OutboundPayload.model_validate(with_backlog)
    assert backlog_model.item_schedules["SKU_B"].net_stock_ns["4"] == -5.0


@pytest.mark.parametrize(
    "missing_field",
    [
        "layers_per_pallet_lpp",
        "cumulative_demand_co",
        "pre_replenishment_net_stock_ns_pre",
    ],
)
def test_inbound_requires_explicit_derived_fields(missing_field: str) -> None:
    raw = _build_valid_inbound_dict()
    del raw["items"]["SKU_A"][missing_field]

    with pytest.raises(ValidationError) as exc_info:
        InboundPayload.model_validate(raw)

    assert missing_field in str(exc_info.value)


def test_inbound_rejects_inconsistent_derived_fields() -> None:
    bad_lpp = _build_valid_inbound_dict()
    bad_lpp["items"]["SKU_A"]["layers_per_pallet_lpp"] = 6
    with pytest.raises(ValidationError) as exc_lpp:
        InboundPayload.model_validate(bad_lpp)
    assert "layers_per_pallet_lpp" in str(exc_lpp.value)

    bad_co = _build_valid_inbound_dict()
    bad_co["items"]["SKU_A"]["cumulative_demand_co"]["2"] = 99
    with pytest.raises(ValidationError) as exc_co:
        InboundPayload.model_validate(bad_co)
    assert "cumulative_demand_co" in str(exc_co.value)

    bad_ns_pre = _build_valid_inbound_dict()
    bad_ns_pre["items"]["SKU_A"]["pre_replenishment_net_stock_ns_pre"]["3"] = 0
    with pytest.raises(ValidationError) as exc_ns:
        InboundPayload.model_validate(bad_ns_pre)
    assert "pre_replenishment_net_stock_ns_pre" in str(exc_ns.value)


def test_inbound_defers_section_4_relational_checks_to_preflight() -> None:
    raw = _build_valid_inbound_dict()
    raw["warehouse_config"]["safety_limit_s_lim"] = 200  # > total_capacity_s
    raw["policy"]["objective_weights"] = [0.5, 0.5, 0.5, 0.5]  # sum != 1
    raw["policy"]["alpha_1_normal_penalty"] = 5.0
    raw["policy"]["alpha_2_safety_penalty"] = 1.0  # alpha_1 > alpha_2
    raw["items"]["SKU_A"]["cases_per_pallet_cpp"] = 40
    raw["items"]["SKU_A"]["cases_per_layer_cpl"] = 6  # non-divisible
    raw["items"]["SKU_A"]["layers_per_pallet_lpp"] = 6

    model = InboundPayload.model_validate(raw)
    assert model.items["SKU_A"].cases_per_pallet_cpp == 40


@pytest.mark.parametrize(
    "missing_field",
    [
        "total_pallets_retrieved",
        "cumulative_cases_cr",
        "cumulative_workload_cw",
        "net_stock_ns",
    ],
)
def test_outbound_requires_explicit_derived_fields(missing_field: str) -> None:
    raw = _build_valid_outbound_dict()
    del raw["item_schedules"]["SKU_A"][missing_field]

    with pytest.raises(ValidationError) as exc_info:
        OutboundPayload.model_validate(raw)

    assert missing_field in str(exc_info.value)


def test_outbound_rejects_inconsistent_derived_fields() -> None:
    bad_pallets = _build_valid_outbound_dict()
    bad_pallets["item_schedules"]["SKU_A"]["total_pallets_retrieved"]["1"] = 2
    with pytest.raises(ValidationError) as exc_pallets:
        OutboundPayload.model_validate(bad_pallets)
    assert "total_pallets_retrieved" in str(exc_pallets.value)

    bad_cr = _build_valid_outbound_dict()
    bad_cr["item_schedules"]["SKU_A"]["cumulative_cases_cr"]["3"] = 999
    with pytest.raises(ValidationError) as exc_cr:
        OutboundPayload.model_validate(bad_cr)
    assert "cumulative_cases_cr" in str(exc_cr.value)

    bad_cw = _build_valid_outbound_dict()
    bad_cw["item_schedules"]["SKU_A"]["cumulative_workload_cw"]["4"] = 9.5
    with pytest.raises(ValidationError) as exc_cw:
        OutboundPayload.model_validate(bad_cw)
    assert "cumulative_workload_cw" in str(exc_cw.value)

    bad_ns = _build_valid_outbound_dict()
    bad_ns["item_schedules"]["SKU_A"]["net_stock_ns"]["2"] = 10.0
    with pytest.raises(ValidationError) as exc_ns:
        OutboundPayload.model_validate(bad_ns)
    assert "net_stock_ns" in str(exc_ns.value)


def test_inbound_bucket_key_discipline_and_domain_guards() -> None:
    # 0-indexed key "0"
    zero_indexed = _build_valid_inbound_dict()
    zero_indexed["items"]["SKU_A"]["pio_demand_o"] = {"0": 8, "1": 24, "2": 16, "3": 24}
    with pytest.raises(ValidationError) as exc_zero:
        InboundPayload.model_validate(zero_indexed)
    assert "pio_demand_o" in str(exc_zero.value)

    # Missing bucket "3"
    missing_bucket = _build_valid_inbound_dict()
    del missing_bucket["items"]["SKU_A"]["pio_demand_o"]["3"]
    with pytest.raises(ValidationError) as exc_missing:
        InboundPayload.model_validate(missing_bucket)
    assert "pio_demand_o" in str(exc_missing.value)

    # Extra bucket "5" beyond t_max=4
    extra_bucket = _build_valid_inbound_dict()
    extra_bucket["items"]["SKU_A"]["pio_demand_o"]["5"] = 0
    extra_bucket["items"]["SKU_A"]["cumulative_demand_co"]["5"] = 72
    extra_bucket["items"]["SKU_A"]["pre_replenishment_net_stock_ns_pre"]["5"] = -56
    with pytest.raises(ValidationError) as exc_extra:
        InboundPayload.model_validate(extra_bucket)
    assert "items.SKU_A.pio_demand_o" in str(exc_extra.value)

    # Non-string integer bucket key
    int_key = _build_valid_inbound_dict()
    int_key["items"]["SKU_A"]["pio_demand_o"] = {1: 8, "2": 24, "3": 16, "4": 24}
    with pytest.raises(ValidationError) as exc_int_key:
        InboundPayload.model_validate(int_key)
    assert "pio_demand_o" in str(exc_int_key.value)

    # Empty items
    empty_items = _build_valid_inbound_dict()
    empty_items["items"] = {}
    with pytest.raises(ValidationError) as exc_empty_items:
        InboundPayload.model_validate(empty_items)
    assert "items" in str(exc_empty_items.value)

    # t_max <= 0
    bad_tmax = _build_valid_inbound_dict()
    bad_tmax["horizon"]["t_max"] = 0
    with pytest.raises(ValidationError) as exc_tmax:
        InboundPayload.model_validate(bad_tmax)
    assert "t_max" in str(exc_tmax.value)

    # max_station_spread_z_delta > max_stations_a
    bad_spread = _build_valid_inbound_dict()
    bad_spread["warehouse_config"]["max_station_spread_z_delta"] = 5
    with pytest.raises(ValidationError) as exc_spread:
        InboundPayload.model_validate(bad_spread)
    assert "max_station_spread_z_delta" in str(exc_spread.value)

    # Boolean passed where NonBoolInt is required
    bool_tmax = _build_valid_inbound_dict()
    bool_tmax["horizon"]["t_max"] = True
    with pytest.raises(ValidationError) as exc_bool_tmax:
        InboundPayload.model_validate(bool_tmax)
    assert "t_max" in str(exc_bool_tmax.value)

    bool_cpp = _build_valid_inbound_dict()
    bool_cpp["items"]["SKU_A"]["cases_per_pallet_cpp"] = True
    with pytest.raises(ValidationError) as exc_bool_cpp:
        InboundPayload.model_validate(bool_cpp)
    assert "cases_per_pallet_cpp" in str(exc_bool_cpp.value)

    # NaN and +/-inf rejected in FiniteFloat fields (both Python dict and JSON)
    for bad_float in (math.nan, math.inf, -math.inf):
        bad_float_dict = _build_valid_inbound_dict()
        bad_float_dict["horizon"]["t_bucket_duration"] = bad_float
        with pytest.raises(ValidationError) as exc_float:
            InboundPayload.model_validate(bad_float_dict)
        assert "t_bucket_duration" in str(exc_float.value)

    bad_json_nan = json.dumps(_build_valid_inbound_dict()).replace("15.0", "NaN")
    with pytest.raises(ValidationError):
        InboundPayload.model_validate_json(bad_json_nan)

    # Extra unknown field forbidden
    extra_field = _build_valid_inbound_dict()
    extra_field["horizon"]["unknown_typo"] = 1
    with pytest.raises(ValidationError) as exc_forbid:
        InboundPayload.model_validate(extra_field)
    assert "unknown_typo" in str(exc_forbid.value)


def test_outbound_horizon_mismatch_and_station_bounds() -> None:
    # Empty item_schedules
    empty_schedules = _build_valid_outbound_dict()
    empty_schedules["item_schedules"] = {}
    with pytest.raises(ValidationError) as exc_empty:
        OutboundPayload.model_validate(empty_schedules)
    assert "item_schedules" in str(exc_empty.value)

    # Mismatched bucket horizon between station_schedule (4) and reserve_utilization (3)
    mismatch_reserve = _build_valid_outbound_dict()
    del mismatch_reserve["reserve_utilization"]["normal_utilization_theta1"]["4"]
    del mismatch_reserve["reserve_utilization"]["excess_utilization_theta2"]["4"]
    with pytest.raises(ValidationError) as exc_res:
        OutboundPayload.model_validate(mismatch_reserve)
    assert "reserve_utilization.normal_utilization_theta1" in str(exc_res.value)

    # Mismatched bucket horizon between station_schedule (4) and item_schedules["SKU_B"] (3)
    mismatch_item = _build_valid_outbound_dict()
    for field_dict in mismatch_item["item_schedules"]["SKU_B"].values():
        del field_dict["4"]
    with pytest.raises(ValidationError) as exc_item:
        OutboundPayload.model_validate(mismatch_item)
    assert "item_schedules.SKU_B.completed_layers_n" in str(exc_item.value)

    # min_active_stations > active_stations_z[t]
    below_min = _build_valid_outbound_dict()
    below_min["station_schedule"]["min_active_stations"] = 2
    below_min["station_schedule"]["max_active_stations"] = 3
    below_min["station_schedule"]["active_stations_z"]["2"] = 1
    with pytest.raises(ValidationError) as exc_min:
        OutboundPayload.model_validate(below_min)
    assert "active_stations_z['2']" in str(exc_min.value)

    # max_active_stations < active_stations_z[t]
    above_max = _build_valid_outbound_dict()
    above_max["station_schedule"]["min_active_stations"] = 1
    above_max["station_schedule"]["max_active_stations"] = 2
    above_max["station_schedule"]["active_stations_z"]["3"] = 3
    with pytest.raises(ValidationError) as exc_max:
        OutboundPayload.model_validate(above_max)
    assert "active_stations_z['3']" in str(exc_max.value)

    # min_active_stations > max_active_stations
    inverted_bounds = _build_valid_outbound_dict()
    inverted_bounds["station_schedule"]["min_active_stations"] = 3
    inverted_bounds["station_schedule"]["max_active_stations"] = 2
    with pytest.raises(ValidationError) as exc_inv:
        OutboundPayload.model_validate(inverted_bounds)
    assert "min_active_stations" in str(exc_inv.value)
