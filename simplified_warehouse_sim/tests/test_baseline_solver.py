"""Unit and Section 3/4 constraint-verification tests for ``baseline_solver.py``."""

from __future__ import annotations

from typing import Any

import pytest

from simplified_warehouse_sim.baseline_solver import DeterministicBaselineSolverAdapter
from simplified_warehouse_sim.preprocessing import enrich_inbound_payload
from simplified_warehouse_sim.schedule_verifier import verify_outbound_schedule
from simplified_warehouse_sim.schemas import InboundPayload
from simplified_warehouse_sim.solver_adapters import (
    PreFlightValidationError,
    SolverAdapter,
    SolverExecutionError,
)
from simplified_warehouse_sim.validation import PreFlightErrorCode


def _raw_section_5_1_payload(
    *,
    run_id: str = "OPT-2026-11-18T08:00:00Z",
) -> dict[str, Any]:
    """Return the canonical Section 5.1 raw Inbound JSON dictionary."""
    return {
        "run_metadata": {
            "run_id": run_id,
            "solver_strategy": "BASELINE",
            "time_limit_seconds": 30.0,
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


def _strip_solve_time(dump: dict[str, Any]) -> dict[str, Any]:
    """Return an outbound model dump without wall-clock ``solve_time_seconds``."""
    cleaned = dict(dump)
    cleaned["run_metadata"] = {
        k: v
        for k, v in dump["run_metadata"].items()
        if k != "solve_time_seconds"
    }
    return cleaned


def test_protocol_and_status_validation() -> None:
    adapter = DeterministicBaselineSolverAdapter()
    assert isinstance(adapter, SolverAdapter)
    assert adapter.status == "FEASIBLE"

    custom = DeterministicBaselineSolverAdapter(status="  OPTIMAL  ")
    assert custom.status == "OPTIMAL"

    for bad_status in ("", "   ", 123, None):
        with pytest.raises(ValueError):
            DeterministicBaselineSolverAdapter(status=bad_status)  # type: ignore[arg-type]


def test_section_5_1_fixture_deterministic_and_verified() -> None:
    raw_inbound = _raw_section_5_1_payload()
    inbound = enrich_inbound_payload(raw_inbound)
    adapter = DeterministicBaselineSolverAdapter(status="OPTIMAL")

    # Accepts both raw dict (auto-enriched) and InboundPayload identically
    outbound_from_raw = adapter.solve(raw_inbound)
    outbound_a = adapter.solve(inbound)
    outbound_b = adapter.solve(inbound)

    assert outbound_a.run_metadata.status == "OPTIMAL"
    assert _strip_solve_time(outbound_a.model_dump()) == _strip_solve_time(
        outbound_b.model_dump()
    )
    assert _strip_solve_time(outbound_from_raw.model_dump()) == _strip_solve_time(
        outbound_a.model_dump()
    )

    result = verify_outbound_schedule(
        inbound, outbound_a, enforce_objective_match=True
    )
    assert result.is_valid is True, result.errors
    assert result.objective.objective_matches is True

    # Zero backlog across all buckets and spread <= Z_delta
    for item_sched in outbound_a.item_schedules.values():
        assert all(v == 0.0 for v in item_sched.backlog_delta.values())

    spread = (
        outbound_a.station_schedule.max_active_stations
        - outbound_a.station_schedule.min_active_stations
    )
    assert spread <= inbound.warehouse_config.max_station_spread_z_delta


def test_lpp_one_partial_pallet_zero_fixing() -> None:
    raw: dict[str, Any] = {
        "run_metadata": {
            "run_id": "RUN-LPP-ONE",
            "solver_strategy": "BASELINE",
            "time_limit_seconds": 10.0,
        },
        "horizon": {"t_max": 3, "t_bucket_duration": 15.0},
        "warehouse_config": {
            "total_capacity_s": 120,
            "safety_limit_s_lim": 80,
            "max_stations_a": 3,
            "max_station_spread_z_delta": 1,
        },
        "policy": {
            "objective_weights": [0.1, 0.5, 0.2, 0.2],
            "alpha_1_normal_penalty": 0.2,
            "alpha_2_safety_penalty": 4.0,
            "strict_deadline_mode": True,
        },
        "items": {
            "SKU_ONE": {
                "layer_proc_time_l": 2.0,
                "max_pallets_per_bucket_k": 3,
                "cases_per_pallet_cpp": 10,
                "cases_per_layer_cpl": 10,
                "initial_inventory_i0": 0,
                "pio_demand_o": {"1": 10, "2": 20, "3": 10},
            },
            "SKU_MULTI": {
                "layer_proc_time_l": 2.5,
                "max_pallets_per_bucket_k": 2,
                "cases_per_pallet_cpp": 24,
                "cases_per_layer_cpl": 6,
                "initial_inventory_i0": 0,
                "pio_demand_o": {"1": 6, "2": 18, "3": 12},
            },
        },
    }
    inbound = enrich_inbound_payload(raw)
    outbound = DeterministicBaselineSolverAdapter().solve(inbound)

    sku_one = outbound.item_schedules["SKU_ONE"]
    for bucket in ("1", "2", "3"):
        assert sku_one.partial_pallets_p_part[bucket] == 0
        assert sku_one.partial_pallet_layers_n_part[bucket] == 0
        assert sku_one.full_pallets_p_full[bucket] == sku_one.completed_layers_n[bucket]

    sku_multi = outbound.item_schedules["SKU_MULTI"]
    assert sku_multi.partial_pallets_p_part["1"] == 1
    assert sku_multi.partial_pallet_layers_n_part["1"] == 1

    result = verify_outbound_schedule(
        inbound, outbound, enforce_objective_match=True
    )
    assert result.is_valid is True, result.errors


def test_high_bay_pre_pull_for_k_bottleneck() -> None:
    raw: dict[str, Any] = {
        "run_metadata": {
            "run_id": "RUN-HIGHBAY-PREPULL",
            "solver_strategy": "BASELINE",
            "time_limit_seconds": 10.0,
        },
        "horizon": {"t_max": 2, "t_bucket_duration": 30.0},
        "warehouse_config": {
            "total_capacity_s": 100,
            "safety_limit_s_lim": 60,
            "max_stations_a": 2,
            "max_station_spread_z_delta": 1,
        },
        "policy": {
            "objective_weights": [0.1, 0.6, 0.15, 0.15],
            "alpha_1_normal_penalty": 0.1,
            "alpha_2_safety_penalty": 5.0,
            "strict_deadline_mode": True,
        },
        "items": {
            "SKU_K1": {
                "layer_proc_time_l": 2.0,
                "max_pallets_per_bucket_k": 1,
                "cases_per_pallet_cpp": 40,
                "cases_per_layer_cpl": 8,
                "initial_inventory_i0": 0,
                "pio_demand_o": {"1": 0, "2": 80},
            }
        },
    }
    inbound = enrich_inbound_payload(raw)
    outbound = DeterministicBaselineSolverAdapter().solve(inbound)

    sched = outbound.item_schedules["SKU_K1"]
    assert sched.full_pallets_p_full == {"1": 1, "2": 1}
    assert sched.completed_layers_n == {"1": 5, "2": 5}
    assert sched.backlog_delta == {"1": 0.0, "2": 0.0}

    result = verify_outbound_schedule(
        inbound, outbound, enforce_objective_match=True
    )
    assert result.is_valid is True, result.errors


def test_excess_reserve_utilization_convex_fill_and_cap() -> None:
    # S_lim = 50, S = 100; high initial stock + replenishment fills past S_lim into S
    raw: dict[str, Any] = {
        "run_metadata": {
            "run_id": "RUN-THETA2",
            "solver_strategy": "BASELINE",
            "time_limit_seconds": 10.0,
        },
        "horizon": {"t_max": 2, "t_bucket_duration": 20.0},
        "warehouse_config": {
            "total_capacity_s": 100,
            "safety_limit_s_lim": 50,
            "max_stations_a": 2,
            "max_station_spread_z_delta": 1,
        },
        "policy": {
            "objective_weights": [0.25, 0.25, 0.25, 0.25],
            "alpha_1_normal_penalty": 0.5,
            "alpha_2_safety_penalty": 10.0,
            "strict_deadline_mode": True,
        },
        "items": {
            "SKU_HOLD": {
                "layer_proc_time_l": 2.0,
                "max_pallets_per_bucket_k": 1,
                "cases_per_pallet_cpp": 40,
                "cases_per_layer_cpl": 20,
                "initial_inventory_i0": 80,
                "pio_demand_o": {"1": 20, "2": 10},
            },
            "SKU_PRE": {
                "layer_proc_time_l": 2.0,
                "max_pallets_per_bucket_k": 1,
                "cases_per_pallet_cpp": 40,
                "cases_per_layer_cpl": 20,
                "initial_inventory_i0": 0,
                "pio_demand_o": {"1": 0, "2": 80},
            },
        },
    }
    inbound = enrich_inbound_payload(raw)
    outbound = DeterministicBaselineSolverAdapter().solve(inbound)

    # Bucket 1: SKU_HOLD has 60 on hand, SKU_PRE pre-pulls 40 -> total_inv=100 == S > S_lim=50
    theta1_1 = outbound.reserve_utilization.normal_utilization_theta1["1"]
    theta2_1 = outbound.reserve_utilization.excess_utilization_theta2["1"]
    total_inv_1 = sum(
        sched.on_hand_inventory_i["1"] for sched in outbound.item_schedules.values()
    )
    assert total_inv_1 == pytest.approx(100.0)
    assert theta1_1 == pytest.approx(50.0)
    assert theta2_1 == pytest.approx(50.0)

    result = verify_outbound_schedule(
        inbound, outbound, enforce_objective_match=True
    )
    assert result.is_valid is True, result.errors


def test_strict_deadline_joint_reserve_and_high_bay_infeasible() -> None:
    # Passes Check 5 individually, but SKU_HOLD=70 at t=1 leaves only 30 room (< 40 needed pre-pull)
    raw: dict[str, Any] = {
        "run_metadata": {
            "run_id": "RUN-JOINT-INFEAS",
            "solver_strategy": "BASELINE",
            "time_limit_seconds": 10.0,
        },
        "horizon": {"t_max": 2, "t_bucket_duration": 20.0},
        "warehouse_config": {
            "total_capacity_s": 100,
            "safety_limit_s_lim": 50,
            "max_stations_a": 2,
            "max_station_spread_z_delta": 1,
        },
        "policy": {
            "objective_weights": [0.25, 0.25, 0.25, 0.25],
            "alpha_1_normal_penalty": 0.5,
            "alpha_2_safety_penalty": 10.0,
            "strict_deadline_mode": True,
        },
        "items": {
            "SKU_HOLD": {
                "layer_proc_time_l": 2.0,
                "max_pallets_per_bucket_k": 1,
                "cases_per_pallet_cpp": 40,
                "cases_per_layer_cpl": 20,
                "initial_inventory_i0": 80,
                "pio_demand_o": {"1": 10, "2": 10},
            },
            "SKU_PRE": {
                "layer_proc_time_l": 2.0,
                "max_pallets_per_bucket_k": 1,
                "cases_per_pallet_cpp": 40,
                "cases_per_layer_cpl": 20,
                "initial_inventory_i0": 0,
                "pio_demand_o": {"1": 0, "2": 80},
            },
        },
    }
    inbound = enrich_inbound_payload(raw)
    with pytest.raises(SolverExecutionError) as exc_info:
        DeterministicBaselineSolverAdapter().solve(inbound)

    assert exc_info.value.solver_status == "INFEASIBLE"
    assert exc_info.value.details["item_id"] == "SKU_PRE"
    assert exc_info.value.details["backlog_delta"] == pytest.approx(20.0)


def test_station_spread_smoothing_z_delta_zero_and_one() -> None:
    # Z_delta = 0: zero demand in bucket 1, demand in bucket 2 -> Z_1 == Z_2
    raw_zero_spread: dict[str, Any] = {
        "run_metadata": {
            "run_id": "RUN-SPREAD-0",
            "solver_strategy": "BASELINE",
            "time_limit_seconds": 10.0,
        },
        "horizon": {"t_max": 2, "t_bucket_duration": 15.0},
        "warehouse_config": {
            "total_capacity_s": 100,
            "safety_limit_s_lim": 60,
            "max_stations_a": 3,
            "max_station_spread_z_delta": 0,
        },
        "policy": {
            "objective_weights": [0.1, 0.5, 0.2, 0.2],
            "alpha_1_normal_penalty": 0.1,
            "alpha_2_safety_penalty": 2.0,
            "strict_deadline_mode": True,
        },
        "items": {
            "SKU_A": {
                "layer_proc_time_l": 5.0,
                "max_pallets_per_bucket_k": 2,
                "cases_per_pallet_cpp": 24,
                "cases_per_layer_cpl": 8,
                "initial_inventory_i0": 0,
                "pio_demand_o": {"1": 0, "2": 24},
            }
        },
    }
    inbound_0 = enrich_inbound_payload(raw_zero_spread)
    outbound_0 = DeterministicBaselineSolverAdapter().solve(inbound_0)
    assert outbound_0.station_schedule.active_stations_z["1"] == (
        outbound_0.station_schedule.active_stations_z["2"]
    )
    assert (
        outbound_0.station_schedule.max_active_stations
        - outbound_0.station_schedule.min_active_stations
        == 0
    )
    res_0 = verify_outbound_schedule(
        inbound_0, outbound_0, enforce_objective_match=True
    )
    assert res_0.is_valid is True, res_0.errors

    # Z_delta = 1: demand spikes in bucket 3 requiring 3 stations -> min_Z >= 2
    raw_one_spread: dict[str, Any] = {
        "run_metadata": {
            "run_id": "RUN-SPREAD-1",
            "solver_strategy": "BASELINE",
            "time_limit_seconds": 10.0,
        },
        "horizon": {"t_max": 3, "t_bucket_duration": 15.0},
        "warehouse_config": {
            "total_capacity_s": 200,
            "safety_limit_s_lim": 120,
            "max_stations_a": 4,
            "max_station_spread_z_delta": 1,
        },
        "policy": {
            "objective_weights": [0.1, 0.5, 0.2, 0.2],
            "alpha_1_normal_penalty": 0.1,
            "alpha_2_safety_penalty": 2.0,
            "strict_deadline_mode": True,
        },
        "items": {
            "SKU_A": {
                "layer_proc_time_l": 10.0,
                "max_pallets_per_bucket_k": 4,
                "cases_per_pallet_cpp": 40,
                "cases_per_layer_cpl": 10,
                "initial_inventory_i0": 0,
                "pio_demand_o": {"1": 0, "2": 10, "3": 40},
            }
        },
    }
    inbound_1 = enrich_inbound_payload(raw_one_spread)
    outbound_1 = DeterministicBaselineSolverAdapter().solve(inbound_1)
    assert (
        outbound_1.station_schedule.max_active_stations
        - outbound_1.station_schedule.min_active_stations
        <= 1
    )
    res_1 = verify_outbound_schedule(
        inbound_1, outbound_1, enforce_objective_match=True
    )
    assert res_1.is_valid is True, res_1.errors


def test_inter_bucket_work_splitting_and_closure() -> None:
    raw: dict[str, Any] = {
        "run_metadata": {
            "run_id": "RUN-WORKSPLIT",
            "solver_strategy": "BASELINE",
            "time_limit_seconds": 10.0,
        },
        "horizon": {"t_max": 2, "t_bucket_duration": 15.0},
        "warehouse_config": {
            "total_capacity_s": 100,
            "safety_limit_s_lim": 60,
            "max_stations_a": 1,
            "max_station_spread_z_delta": 0,
        },
        "policy": {
            "objective_weights": [0.1, 0.5, 0.2, 0.2],
            "alpha_1_normal_penalty": 0.1,
            "alpha_2_safety_penalty": 2.0,
            "strict_deadline_mode": True,
        },
        "items": {
            "SKU_SLOW": {
                "layer_proc_time_l": 20.0,
                "max_pallets_per_bucket_k": 1,
                "cases_per_pallet_cpp": 16,
                "cases_per_layer_cpl": 8,
                "initial_inventory_i0": 0,
                "pio_demand_o": {"1": 0, "2": 8},
            }
        },
    }
    inbound = enrich_inbound_payload(raw)
    outbound = DeterministicBaselineSolverAdapter().solve(inbound)

    sched = outbound.item_schedules["SKU_SLOW"]
    assert sched.completed_layers_n == {"1": 0, "2": 1}
    assert sched.effective_workload_w["1"] == pytest.approx(0.75)
    assert sched.effective_workload_w["2"] == pytest.approx(0.25)
    assert sched.cumulative_workload_cw["2"] == pytest.approx(1.0)
    assert sched.backlog_delta == {"1": 0.0, "2": 0.0}

    result = verify_outbound_schedule(
        inbound, outbound, enforce_objective_match=True
    )
    assert result.is_valid is True, result.errors


def test_multi_bucket_work_splitting_over_three_buckets() -> None:
    raw: dict[str, Any] = {
        "run_metadata": {
            "run_id": "RUN-WORKSPLIT-3",
            "solver_strategy": "BASELINE",
            "time_limit_seconds": 10.0,
        },
        "horizon": {"t_max": 3, "t_bucket_duration": 15.0},
        "warehouse_config": {
            "total_capacity_s": 100,
            "safety_limit_s_lim": 60,
            "max_stations_a": 1,
            "max_station_spread_z_delta": 0,
        },
        "policy": {
            "objective_weights": [0.1, 0.5, 0.2, 0.2],
            "alpha_1_normal_penalty": 0.1,
            "alpha_2_safety_penalty": 2.0,
            "strict_deadline_mode": True,
        },
        "items": {
            "SKU_VERY_SLOW": {
                "layer_proc_time_l": 35.0,
                "max_pallets_per_bucket_k": 1,
                "cases_per_pallet_cpp": 16,
                "cases_per_layer_cpl": 8,
                "initial_inventory_i0": 0,
                "pio_demand_o": {"1": 0, "2": 0, "3": 8},
            }
        },
    }
    inbound = enrich_inbound_payload(raw)
    outbound = DeterministicBaselineSolverAdapter().solve(inbound)
    sched = outbound.item_schedules["SKU_VERY_SLOW"]
    assert sched.completed_layers_n == {"1": 0, "2": 0, "3": 1}
    assert sched.cumulative_workload_cw["3"] == pytest.approx(1.0)
    assert sched.backlog_delta["3"] == 0.0

    result = verify_outbound_schedule(
        inbound, outbound, enforce_objective_match=True
    )
    assert result.is_valid is True, result.errors


def test_non_strict_tight_capacity_trims_unfinishable_wip_and_allows_backlog() -> None:
    # Reserve capacity S=3 < CPL=8 prevents completing the layer even in bucket 2 (demand=4 -> +4 excess > S=3)
    raw: dict[str, Any] = {
        "run_metadata": {
            "run_id": "RUN-NONSTRICT-TRIM",
            "solver_strategy": "BASELINE",
            "time_limit_seconds": 10.0,
        },
        "horizon": {"t_max": 2, "t_bucket_duration": 15.0},
        "warehouse_config": {
            "total_capacity_s": 3,
            "safety_limit_s_lim": 1,
            "max_stations_a": 1,
            "max_station_spread_z_delta": 0,
        },
        "policy": {
            "objective_weights": [0.1, 0.5, 0.2, 0.2],
            "alpha_1_normal_penalty": 0.1,
            "alpha_2_safety_penalty": 2.0,
            "strict_deadline_mode": False,
        },
        "items": {
            "SKU_BLOCKED_BY_S": {
                "layer_proc_time_l": 20.0,
                "max_pallets_per_bucket_k": 1,
                "cases_per_pallet_cpp": 16,
                "cases_per_layer_cpl": 8,
                "initial_inventory_i0": 0,
                "pio_demand_o": {"1": 0, "2": 4},
            }
        },
    }
    inbound = enrich_inbound_payload(raw)
    outbound = DeterministicBaselineSolverAdapter().solve(inbound)

    sched = outbound.item_schedules["SKU_BLOCKED_BY_S"]
    assert sched.completed_layers_n == {"1": 0, "2": 0}
    assert sched.effective_workload_w["1"] == pytest.approx(0.0)
    assert sched.effective_workload_w["2"] == pytest.approx(0.0)
    assert sched.cumulative_workload_cw["2"] == pytest.approx(0.0)
    assert sched.backlog_delta["2"] == pytest.approx(4.0)

    result = verify_outbound_schedule(
        inbound, outbound, enforce_objective_match=True
    )
    assert result.is_valid is True, result.errors


def test_non_strict_tight_station_capacity_allows_backlog_cleanly() -> None:
    raw: dict[str, Any] = {
        "run_metadata": {
            "run_id": "RUN-NONSTRICT-A",
            "solver_strategy": "BASELINE",
            "time_limit_seconds": 10.0,
        },
        "horizon": {"t_max": 2, "t_bucket_duration": 10.0},
        "warehouse_config": {
            "total_capacity_s": 100,
            "safety_limit_s_lim": 60,
            "max_stations_a": 1,
            "max_station_spread_z_delta": 1,
        },
        "policy": {
            "objective_weights": [0.1, 0.5, 0.2, 0.2],
            "alpha_1_normal_penalty": 0.1,
            "alpha_2_safety_penalty": 2.0,
            "strict_deadline_mode": False,
        },
        "items": {
            "SKU_HEAVY": {
                "layer_proc_time_l": 10.0,
                "max_pallets_per_bucket_k": 5,
                "cases_per_pallet_cpp": 40,
                "cases_per_layer_cpl": 8,
                "initial_inventory_i0": 0,
                "pio_demand_o": {"1": 24, "2": 24},
            }
        },
    }
    inbound = enrich_inbound_payload(raw)
    outbound = DeterministicBaselineSolverAdapter().solve(inbound)

    sched = outbound.item_schedules["SKU_HEAVY"]
    assert sched.backlog_delta["2"] > 0.0
    result = verify_outbound_schedule(
        inbound, outbound, enforce_objective_match=True
    )
    assert result.is_valid is True, result.errors


def test_zero_demand_satisfied_by_initial_inventory() -> None:
    raw: dict[str, Any] = {
        "run_metadata": {
            "run_id": "RUN-ZERO-WORK",
            "solver_strategy": "BASELINE",
            "time_limit_seconds": 10.0,
        },
        "horizon": {"t_max": 2, "t_bucket_duration": 15.0},
        "warehouse_config": {
            "total_capacity_s": 100,
            "safety_limit_s_lim": 60,
            "max_stations_a": 2,
            "max_station_spread_z_delta": 1,
        },
        "policy": {
            "objective_weights": [0.25, 0.25, 0.25, 0.25],
            "alpha_1_normal_penalty": 0.1,
            "alpha_2_safety_penalty": 2.0,
            "strict_deadline_mode": True,
        },
        "items": {
            "SKU_STOCKED": {
                "layer_proc_time_l": 5.0,
                "max_pallets_per_bucket_k": 2,
                "cases_per_pallet_cpp": 20,
                "cases_per_layer_cpl": 10,
                "initial_inventory_i0": 30,
                "pio_demand_o": {"1": 10, "2": 15},
            }
        },
    }
    inbound = enrich_inbound_payload(raw)
    outbound = DeterministicBaselineSolverAdapter().solve(inbound)

    assert outbound.station_schedule.active_stations_z == {"1": 0, "2": 0}
    assert outbound.station_schedule.min_active_stations == 0
    assert outbound.station_schedule.max_active_stations == 0

    result = verify_outbound_schedule(
        inbound, outbound, enforce_objective_match=True
    )
    assert result.is_valid is True, result.errors


def test_strict_deadline_station_infeasible_raises_solver_execution_error() -> None:
    # Passes Section 4 Check 5 (K_i * CPP_i = 40 >= CO = 32), but A=1 * T_bucket=10 < 4 layers * 10 min
    raw: dict[str, Any] = {
        "run_metadata": {
            "run_id": "RUN-INFEAS-STATION",
            "solver_strategy": "BASELINE",
            "time_limit_seconds": 10.0,
        },
        "horizon": {"t_max": 2, "t_bucket_duration": 10.0},
        "warehouse_config": {
            "total_capacity_s": 100,
            "safety_limit_s_lim": 60,
            "max_stations_a": 1,
            "max_station_spread_z_delta": 0,
        },
        "policy": {
            "objective_weights": [0.1, 0.5, 0.2, 0.2],
            "alpha_1_normal_penalty": 0.1,
            "alpha_2_safety_penalty": 2.0,
            "strict_deadline_mode": True,
        },
        "items": {
            "SKU_TOO_SLOW": {
                "layer_proc_time_l": 10.0,
                "max_pallets_per_bucket_k": 2,
                "cases_per_pallet_cpp": 40,
                "cases_per_layer_cpl": 8,
                "initial_inventory_i0": 0,
                "pio_demand_o": {"1": 16, "2": 16},
            }
        },
    }
    inbound: InboundPayload = enrich_inbound_payload(raw)
    adapter = DeterministicBaselineSolverAdapter()

    with pytest.raises(SolverExecutionError) as exc_info:
        adapter.solve(inbound)

    err = exc_info.value
    assert err.solver_status == "INFEASIBLE"
    assert err.details["item_id"] == "SKU_TOO_SLOW"
    assert err.details["backlog_delta"] > 0.0


def test_preflight_invalid_raises_preflight_validation_error() -> None:
    bad_raw = _raw_section_5_1_payload()
    # Violate Check 1 (non-divisible CPP/CPL) and Check 3 (weights != 1.0)
    bad_raw["items"]["SKU_A"]["cases_per_pallet_cpp"] = 41
    bad_raw["policy"]["objective_weights"] = [0.5, 0.5, 0.5, 0.0]

    adapter = DeterministicBaselineSolverAdapter()
    with pytest.raises(PreFlightValidationError) as exc_info:
        adapter.solve(bad_raw)

    err = exc_info.value
    assert PreFlightErrorCode.ERR_LAYER_DIVISIBILITY in err.preflight_result.error_codes
    assert PreFlightErrorCode.ERR_WEIGHT_NORMALIZATION in err.preflight_result.error_codes


def test_zero_k_item_alongside_active_mixed_items() -> None:
    raw: dict[str, Any] = {
        "run_metadata": {
            "run_id": "RUN-MIXED-6",
            "solver_strategy": "BASELINE",
            "time_limit_seconds": 10.0,
        },
        "horizon": {"t_max": 6, "t_bucket_duration": 15.0},
        "warehouse_config": {
            "total_capacity_s": 120,
            "safety_limit_s_lim": 70,
            "max_stations_a": 2,
            "max_station_spread_z_delta": 1,
        },
        "policy": {
            "objective_weights": [0.1, 0.5, 0.2, 0.2],
            "alpha_1_normal_penalty": 0.1,
            "alpha_2_safety_penalty": 3.0,
            "strict_deadline_mode": True,
        },
        "items": {
            "SKU_K0_STOCKED": {
                "layer_proc_time_l": 4.0,
                "max_pallets_per_bucket_k": 0,
                "cases_per_pallet_cpp": 20,
                "cases_per_layer_cpl": 10,
                "initial_inventory_i0": 60,
                "pio_demand_o": {"1": 10, "2": 10, "3": 10, "4": 10, "5": 10, "6": 10},
            },
            "SKU_LPP1_SPLIT": {
                "layer_proc_time_l": 20.0,
                "max_pallets_per_bucket_k": 1,
                "cases_per_pallet_cpp": 10,
                "cases_per_layer_cpl": 10,
                "initial_inventory_i0": 0,
                "pio_demand_o": {"1": 0, "2": 10, "3": 0, "4": 10, "5": 0, "6": 10},
            },
            "SKU_FAST_MULTI": {
                "layer_proc_time_l": 3.0,
                "max_pallets_per_bucket_k": 1,
                "cases_per_pallet_cpp": 24,
                "cases_per_layer_cpl": 6,
                "initial_inventory_i0": 0,
                "pio_demand_o": {"1": 6, "2": 6, "3": 18, "4": 12, "5": 6, "6": 24},
            },
        },
    }
    inbound = enrich_inbound_payload(raw)
    outbound = DeterministicBaselineSolverAdapter().solve(inbound)

    k0_sched = outbound.item_schedules["SKU_K0_STOCKED"]
    assert all(v == 0 for v in k0_sched.completed_layers_n.values())
    assert all(v == 0.0 for v in k0_sched.effective_workload_w.values())

    lpp1_sched = outbound.item_schedules["SKU_LPP1_SPLIT"]
    assert all(v == 0 for v in lpp1_sched.partial_pallets_p_part.values())
    assert all(v == 0 for v in lpp1_sched.partial_pallet_layers_n_part.values())

    result = verify_outbound_schedule(
        inbound, outbound, enforce_objective_match=True
    )
    assert result.is_valid is True, result.errors

