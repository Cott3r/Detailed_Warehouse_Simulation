"""Unit tests for Section 2.5 pre-computation and Section 5.1/5.2 enrichment builders."""

from __future__ import annotations

import copy
from types import MappingProxyType

import pytest
from pydantic import ValidationError

from simplified_warehouse_sim.preprocessing import (
    enrich_inbound_payload,
    enrich_outbound_payload,
    precompute_item_demand_and_net_stock,
)
from simplified_warehouse_sim.schemas import InboundPayload, OutboundPayload


def _raw_section_5_1_payload() -> dict:
    """Return exact raw Section 5.1 JSON payload from warehouse_solver_interface_requirements.md."""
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
            },
            "SKU_B": {
                "layer_proc_time_l": 3.0,
                "max_pallets_per_bucket_k": 2,
                "cases_per_pallet_cpp": 36,
                "cases_per_layer_cpl": 6,
                "initial_inventory_i0": 12,
                "pio_demand_o": {"1": 12, "2": 18, "3": 24, "4": 18},
            },
        },
    }


def _raw_section_5_2_payload() -> dict:
    """Return exact raw Section 5.2 JSON payload from warehouse_solver_interface_requirements.md."""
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
            "normal_utilization_theta1": {
                "1": 24.0,
                "2": 18.0,
                "3": 18.0,
                "4": 16.0,
            },
            "excess_utilization_theta2": {
                "1": 0.0,
                "2": 0.0,
                "3": 0.0,
                "4": 0.0,
            },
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
            },
        },
    }


def test_precompute_item_demand_and_net_stock_section_5_1_values() -> None:
    co_a, ns_pre_a = precompute_item_demand_and_net_stock(
        16, {"1": 8, "2": 24, "3": 16, "4": 24}, 4
    )
    assert co_a == {"1": 8, "2": 32, "3": 48, "4": 72}
    assert ns_pre_a == {"1": 8, "2": -16, "3": -32, "4": -56}

    co_b, ns_pre_b = precompute_item_demand_and_net_stock(
        12, {"1": 12, "2": 18, "3": 24, "4": 18}, 4
    )
    assert co_b == {"1": 12, "2": 30, "3": 54, "4": 72}
    assert ns_pre_b == {"1": 0, "2": -18, "3": -42, "4": -60}


def test_precompute_zero_demand_and_invalid_inputs() -> None:
    co_zero, ns_zero = precompute_item_demand_and_net_stock(
        10, {"1": 0, "2": 0, "3": 0}, 3
    )
    assert co_zero == {"1": 0, "2": 0, "3": 0}
    assert ns_zero == {"1": 10, "2": 10, "3": 10}

    with pytest.raises(ValueError):
        precompute_item_demand_and_net_stock(10, {"1": 0}, 0)

    with pytest.raises(ValueError):
        precompute_item_demand_and_net_stock(10, {"1": 0}, True)  # type: ignore[arg-type]

    with pytest.raises(ValueError):
        precompute_item_demand_and_net_stock(-1, {"1": 0}, 1)

    with pytest.raises(ValueError):
        precompute_item_demand_and_net_stock(False, {"1": 0}, 1)  # type: ignore[arg-type]

    # Non-1-indexed, missing, integer-typed, extra keys
    with pytest.raises(ValueError):
        precompute_item_demand_and_net_stock(10, {"0": 1, "1": 2}, 2)
    with pytest.raises(ValueError):
        precompute_item_demand_and_net_stock(10, {"1": 1, "3": 2}, 3)
    with pytest.raises(ValueError):
        precompute_item_demand_and_net_stock(10, {1: 5}, 1)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        precompute_item_demand_and_net_stock(10, {"1": 1, "2": 2}, 1)

    # Negative or boolean demand values
    with pytest.raises(ValueError):
        precompute_item_demand_and_net_stock(10, {"1": -1}, 1)
    with pytest.raises(ValueError):
        precompute_item_demand_and_net_stock(10, {"1": True}, 1)  # type: ignore[dict-item]


def test_enrich_inbound_payload_section_5_1_and_non_mutation() -> None:
    raw_5_1 = _raw_section_5_1_payload()
    raw_snapshot = copy.deepcopy(raw_5_1)

    inbound = enrich_inbound_payload(raw_5_1)

    # Caller input dictionary must remain completely untouched
    assert raw_5_1 == raw_snapshot
    assert "layers_per_pallet_lpp" not in raw_5_1["items"]["SKU_A"]
    assert "cumulative_demand_co" not in raw_5_1["items"]["SKU_A"]
    assert "pre_replenishment_net_stock_ns_pre" not in raw_5_1["items"]["SKU_A"]

    assert isinstance(inbound, InboundPayload)
    assert inbound.items["SKU_A"].layers_per_pallet_lpp == 5
    assert inbound.items["SKU_A"].cumulative_demand_co == {
        "1": 8,
        "2": 32,
        "3": 48,
        "4": 72,
    }
    assert inbound.items["SKU_A"].pre_replenishment_net_stock_ns_pre == {
        "1": 8,
        "2": -16,
        "3": -32,
        "4": -56,
    }

    assert inbound.items["SKU_B"].layers_per_pallet_lpp == 6
    assert inbound.items["SKU_B"].cumulative_demand_co == {
        "1": 12,
        "2": 30,
        "3": 54,
        "4": 72,
    }
    assert inbound.items["SKU_B"].pre_replenishment_net_stock_ns_pre == {
        "1": 0,
        "2": -18,
        "3": -42,
        "4": -60,
    }

    # Idempotency on an already-validated InboundPayload (deep copy)
    re_enriched = enrich_inbound_payload(inbound)
    assert re_enriched == inbound
    assert re_enriched is not inbound


def test_enrich_inbound_does_not_overwrite_inconsistent_derived_fields() -> None:
    bad_lpp = _raw_section_5_1_payload()
    bad_lpp["items"]["SKU_A"]["layers_per_pallet_lpp"] = 99
    with pytest.raises(ValidationError):
        enrich_inbound_payload(bad_lpp)

    bad_co = _raw_section_5_1_payload()
    bad_co["items"]["SKU_A"]["cumulative_demand_co"] = {
        "1": 999,
        "2": 32,
        "3": 48,
        "4": 72,
    }
    with pytest.raises(ValidationError):
        enrich_inbound_payload(bad_co)

    bad_ns_pre = _raw_section_5_1_payload()
    bad_ns_pre["items"]["SKU_B"]["pre_replenishment_net_stock_ns_pre"] = {
        "1": 0,
        "2": 0,
        "3": -42,
        "4": -60,
    }
    with pytest.raises(ValidationError):
        enrich_inbound_payload(bad_ns_pre)


def test_enrich_inbound_non_divisible_lpp_flows_through_and_invalid_demand_fails_schema() -> None:
    non_divisible = _raw_section_5_1_payload()
    non_divisible["items"]["SKU_A"]["cases_per_pallet_cpp"] = 5
    non_divisible["items"]["SKU_A"]["cases_per_layer_cpl"] = 8
    enriched = enrich_inbound_payload(non_divisible)
    assert enriched.items["SKU_A"].layers_per_pallet_lpp == 1

    bad_demand = _raw_section_5_1_payload()
    bad_demand["items"]["SKU_A"]["pio_demand_o"]["1"] = -5
    with pytest.raises(ValidationError):
        enrich_inbound_payload(bad_demand)

    with pytest.raises(ValidationError):
        enrich_inbound_payload("not-a-mapping")  # type: ignore[arg-type]


def test_enrich_outbound_payload_section_5_2_and_cross_check_with_inbound() -> None:
    raw_5_1 = _raw_section_5_1_payload()
    raw_5_2 = _raw_section_5_2_payload()
    raw_5_2_snapshot = copy.deepcopy(raw_5_2)

    inbound = enrich_inbound_payload(raw_5_1)
    outbound = enrich_outbound_payload(raw_5_2)

    # Caller input dictionary must remain untouched
    assert raw_5_2 == raw_5_2_snapshot
    assert "total_pallets_retrieved" not in raw_5_2["item_schedules"]["SKU_A"]
    assert "cumulative_cases_cr" not in raw_5_2["item_schedules"]["SKU_A"]
    assert "cumulative_workload_cw" not in raw_5_2["item_schedules"]["SKU_A"]
    assert "net_stock_ns" not in raw_5_2["item_schedules"]["SKU_A"]

    assert isinstance(outbound, OutboundPayload)
    sku_a = outbound.item_schedules["SKU_A"]
    sku_b = outbound.item_schedules["SKU_B"]

    assert sku_a.total_pallets_retrieved == {"1": 1, "2": 1, "3": 1, "4": 1}
    assert sku_b.total_pallets_retrieved == {"1": 1, "2": 1, "3": 1, "4": 1}

    assert sku_a.cumulative_cases_cr == {"1": 8, "2": 32, "3": 48, "4": 72}
    assert sku_b.cumulative_cases_cr == {"1": 6, "2": 18, "3": 42, "4": 60}

    assert sku_a.cumulative_workload_cw == {"1": 1.0, "2": 4.0, "3": 6.0, "4": 9.0}
    assert sku_b.cumulative_workload_cw == {"1": 1.0, "2": 3.0, "3": 7.0, "4": 10.0}

    assert sku_a.net_stock_ns == {"1": 16.0, "2": 16.0, "3": 16.0, "4": 16.0}
    assert sku_b.net_stock_ns == {"1": 6.0, "2": 0.0, "3": 0.0, "4": 0.0}

    # Cross-check Section 2.5 / Section 3.4 identity: NS_{i,t} == NS_{i,t}^{pre} + CR_{i,t}
    for sku_id in ("SKU_A", "SKU_B"):
        in_item = inbound.items[sku_id]
        out_sched = outbound.item_schedules[sku_id]
        for t in ("1", "2", "3", "4"):
            expected_ns = (
                in_item.pre_replenishment_net_stock_ns_pre[t]
                + out_sched.cumulative_cases_cr[t]
            )
            assert out_sched.net_stock_ns[t] == pytest.approx(expected_ns)

    # Idempotency on an already-validated OutboundPayload (deep copy)
    re_enriched = enrich_outbound_payload(outbound)
    assert re_enriched == outbound
    assert re_enriched is not outbound


def test_enrich_outbound_does_not_overwrite_inconsistent_derived_fields() -> None:
    for field_name, bad_series in (
        ("total_pallets_retrieved", {"1": 9, "2": 1, "3": 1, "4": 1}),
        ("cumulative_cases_cr", {"1": 8, "2": 99, "3": 48, "4": 72}),
        ("cumulative_workload_cw", {"1": 1.0, "2": 99.0, "3": 6.0, "4": 9.0}),
        ("net_stock_ns", {"1": 16.0, "2": 16.0, "3": 99.0, "4": 16.0}),
    ):
        bad_payload = _raw_section_5_2_payload()
        bad_payload["item_schedules"]["SKU_A"][field_name] = bad_series
        with pytest.raises(ValidationError):
            enrich_outbound_payload(bad_payload)


def test_enrich_outbound_float_rounding_negative_net_stock_and_mapping_proxy() -> None:
    raw = _raw_section_5_2_payload()
    raw["station_schedule"] = {
        "min_active_stations": 1,
        "max_active_stations": 1,
        "active_stations_z": {"1": 1, "2": 1, "3": 1},
    }
    raw["reserve_utilization"] = {
        "normal_utilization_theta1": {"1": 0.0, "2": 0.0, "3": 0.0},
        "excess_utilization_theta2": {"1": 0.0, "2": 0.0, "3": 0.0},
    }
    raw["item_schedules"] = {
        "SKU_A": {
            "completed_layers_n": {"1": 0, "2": 0, "3": 0},
            "replenished_cases_r": {"1": 0, "2": 0, "3": 0},
            "full_pallets_p_full": {"1": 0, "2": 0, "3": 0},
            "partial_pallets_p_part": {"1": 0, "2": 0, "3": 0},
            "partial_pallet_layers_n_part": {"1": 0, "2": 0, "3": 0},
            "effective_workload_w": {"1": 0.1, "2": 0.2, "3": 0.3},
            "on_hand_inventory_i": {"1": 2.0, "2": 0.0, "3": 0.0},
            "backlog_delta": {"1": 0.0, "2": 5.0, "3": 7.5},
        }
    }

    enriched = enrich_outbound_payload(MappingProxyType(raw))
    sched = enriched.item_schedules["SKU_A"]
    assert sched.cumulative_workload_cw == {"1": 0.1, "2": 0.3, "3": 0.6}
    assert sched.net_stock_ns == {"1": 2.0, "2": -5.0, "3": -7.5}
