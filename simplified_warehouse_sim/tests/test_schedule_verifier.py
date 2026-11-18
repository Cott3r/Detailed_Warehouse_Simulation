"""Unit tests for Section 3 outbound schedule verification and Objective J."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from simplified_warehouse_sim.preprocessing import (
    enrich_inbound_payload,
    enrich_outbound_payload,
)
from simplified_warehouse_sim.schedule_verifier import (
    CONSTRAINT_FLOAT_TOL,
    DEFAULT_OBJECTIVE_TOL,
    ObjectiveBreakdown,
    OutboundErrorCode,
    OutboundVerificationResult,
    evaluate_objective_j,
    verify_outbound_schedule,
)
from simplified_warehouse_sim.schemas import (
    InboundPayload,
    OutboundItemSchedule,
    OutboundPayload,
    StationSchedule,
)


def _raw_section_5_1_payload() -> dict[str, Any]:
    """Return raw Section 5.1 JSON payload from warehouse_solver_interface_requirements.md."""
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


def _raw_section_5_2_payload() -> dict[str, Any]:
    """Return literal raw Section 5.2 JSON payload from warehouse_solver_interface_requirements.md."""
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


def _consistent_section_5_pair() -> tuple[InboundPayload, OutboundPayload]:
    """Return enriched Section 5.1/5.2 fixtures with theta1 matching sum_i I_{i,t}."""
    inbound = enrich_inbound_payload(_raw_section_5_1_payload())
    raw_out = _raw_section_5_2_payload()
    raw_out["reserve_utilization"]["normal_utilization_theta1"] = {
        "1": 22.0,
        "2": 16.0,
        "3": 16.0,
        "4": 16.0,
    }
    outbound = enrich_outbound_payload(raw_out)
    return inbound, outbound


def _single_sku_pair(
    *,
    t_max: int = 2,
    t_bucket: float = 15.0,
    total_capacity_s: int = 100,
    safety_limit_s_lim: int = 60,
    max_stations_a: int = 2,
    max_station_spread_z_delta: int = 1,
    strict_deadline_mode: bool = False,
    layer_proc_time_l: float = 5.0,
    max_pallets_per_bucket_k: int = 2,
    cpp: int = 16,
    cpl: int = 8,
    i0: int = 0,
    pio_demand_o: dict[str, int] | None = None,
    active_stations_z: dict[str, int] | None = None,
    completed_layers_n: dict[str, int] | None = None,
    full_pallets_p_full: dict[str, int] | None = None,
    partial_pallets_p_part: dict[str, int] | None = None,
    partial_pallet_layers_n_part: dict[str, int] | None = None,
    effective_workload_w: dict[str, float] | None = None,
) -> tuple[InboundPayload, OutboundPayload]:
    """Build a physically consistent single-SKU Inbound/Outbound pair from schedule controls."""
    demand = pio_demand_o or {str(t): 8 for t in range(1, t_max + 1)}
    z_sched = active_stations_z or {str(t): 1 for t in range(1, t_max + 1)}
    n_sched = completed_layers_n or {str(t): 1 for t in range(1, t_max + 1)}
    p_full = full_pallets_p_full or {str(t): 0 for t in range(1, t_max + 1)}
    p_part = partial_pallets_p_part or {str(t): 1 for t in range(1, t_max + 1)}
    n_part = partial_pallet_layers_n_part or dict(n_sched)
    w_sched = effective_workload_w or {str(t): float(n_sched[str(t)]) for t in range(1, t_max + 1)}

    raw_inbound: dict[str, Any] = {
        "run_metadata": {
            "run_id": "RUN-TEST-1",
            "solver_strategy": "MILP",
            "time_limit_seconds": 30.0,
        },
        "horizon": {
            "t_max": t_max,
            "t_bucket_duration": t_bucket,
        },
        "warehouse_config": {
            "total_capacity_s": total_capacity_s,
            "safety_limit_s_lim": safety_limit_s_lim,
            "max_stations_a": max_stations_a,
            "max_station_spread_z_delta": max_station_spread_z_delta,
        },
        "policy": {
            "objective_weights": [0.1, 0.5, 0.2, 0.2],
            "alpha_1_normal_penalty": 0.1,
            "alpha_2_safety_penalty": 2.0,
            "strict_deadline_mode": strict_deadline_mode,
        },
        "items": {
            "SKU_1": {
                "layer_proc_time_l": layer_proc_time_l,
                "max_pallets_per_bucket_k": max_pallets_per_bucket_k,
                "cases_per_pallet_cpp": cpp,
                "cases_per_layer_cpl": cpl,
                "initial_inventory_i0": i0,
                "pio_demand_o": demand,
            }
        },
    }
    inbound = enrich_inbound_payload(raw_inbound)
    item = inbound.items["SKU_1"]

    r_sched = {str(t): cpl * n_sched[str(t)] for t in range(1, t_max + 1)}
    cr = 0
    inv_i: dict[str, float] = {}
    delta: dict[str, float] = {}
    theta1: dict[str, float] = {}
    theta2: dict[str, float] = {}
    for t in range(1, t_max + 1):
        key = str(t)
        cr += r_sched[key]
        ns = float(item.pre_replenishment_net_stock_ns_pre[key] + cr)
        i_val = max(0.0, ns)
        d_val = max(0.0, -ns)
        inv_i[key] = i_val
        delta[key] = d_val
        theta1[key] = min(float(safety_limit_s_lim), i_val)
        theta2[key] = max(0.0, i_val - float(safety_limit_s_lim))

    raw_outbound: dict[str, Any] = {
        "run_metadata": {
            "run_id": "RUN-TEST-1",
            "status": "OPTIMAL",
            "objective_value_j": 0.0,
            "solve_time_seconds": 0.01,
        },
        "station_schedule": {
            "min_active_stations": min(z_sched.values()),
            "max_active_stations": max(z_sched.values()),
            "active_stations_z": z_sched,
        },
        "reserve_utilization": {
            "normal_utilization_theta1": theta1,
            "excess_utilization_theta2": theta2,
        },
        "item_schedules": {
            "SKU_1": {
                "completed_layers_n": n_sched,
                "replenished_cases_r": r_sched,
                "full_pallets_p_full": p_full,
                "partial_pallets_p_part": p_part,
                "partial_pallet_layers_n_part": n_part,
                "effective_workload_w": w_sched,
                "on_hand_inventory_i": inv_i,
                "backlog_delta": delta,
            }
        },
    }
    outbound = enrich_outbound_payload(raw_outbound)
    computed = evaluate_objective_j(inbound, outbound).computed_objective_j
    outbound = outbound.model_copy(
        update={
            "run_metadata": outbound.run_metadata.model_copy(
                update={"objective_value_j": computed}
            )
        }
    )
    return inbound, outbound


# ---------------------------------------------------------------------------
# Section 5.1/5.2 & ADR-V4-07 Objective J tests
# ---------------------------------------------------------------------------


def test_literal_section_5_2_flags_exact_theta1_mismatch_buckets_1_to_3() -> None:
    inbound = enrich_inbound_payload(_raw_section_5_1_payload())
    outbound_literal = enrich_outbound_payload(_raw_section_5_2_payload())

    result = verify_outbound_schedule(inbound, outbound_literal)

    assert isinstance(result, OutboundVerificationResult)
    assert result.is_valid is False
    assert result.error_codes == [OutboundErrorCode.ERR_RESERVE_UTILIZATION]
    assert [err.bucket for err in result.errors] == ["1", "2", "3"]
    assert result.objective.computed_objective_j == pytest.approx(2.78)
    assert result.objective.reported_objective_j == pytest.approx(1.54)
    assert result.objective.objective_diff == pytest.approx(1.24)
    assert result.objective.objective_matches is False


def test_consistent_section_5_2_passes_by_default_and_checks_strict_objective() -> None:
    inbound, outbound = _consistent_section_5_pair()

    # Default informational comparison policy (ADR-V4-07)
    info_result = verify_outbound_schedule(inbound, outbound)
    assert info_result.is_valid is True
    assert info_result.errors == []
    assert info_result.enforce_objective_match is False
    assert info_result.objective.computed_objective_j == pytest.approx(2.75)
    assert info_result.objective.reported_objective_j == pytest.approx(1.54)
    assert info_result.objective.objective_diff == pytest.approx(1.21)
    assert info_result.objective.signed_objective_diff == pytest.approx(1.21)
    assert info_result.objective.objective_tolerance == DEFAULT_OBJECTIVE_TOL
    assert info_result.objective.objective_matches is False

    # Opt-in strict objective check rejects 2.75 vs 1.54
    strict_fail = verify_outbound_schedule(
        inbound, outbound, enforce_objective_match=True
    )
    assert strict_fail.is_valid is False
    assert strict_fail.error_codes == [OutboundErrorCode.ERR_OBJECTIVE_MISMATCH]

    # Exact objective_value_j = 2.75 passes strict check
    outbound_exact = outbound.model_copy(
        update={
            "run_metadata": outbound.run_metadata.model_copy(
                update={"objective_value_j": 2.75}
            )
        }
    )
    strict_pass = verify_outbound_schedule(
        inbound, outbound_exact, enforce_objective_match=True
    )
    assert strict_pass.is_valid is True
    assert strict_pass.objective.objective_matches is True

    # Within tolerance passes; exceeding objective_tolerance fails
    outbound_within = outbound.model_copy(
        update={
            "run_metadata": outbound.run_metadata.model_copy(
                update={"objective_value_j": 2.75 + 0.5e-4}
            )
        }
    )
    assert (
        verify_outbound_schedule(
            inbound,
            outbound_within,
            enforce_objective_match=True,
            objective_tolerance=1e-4,
        ).is_valid
        is True
    )

    outbound_beyond = outbound.model_copy(
        update={
            "run_metadata": outbound.run_metadata.model_copy(
                update={"objective_value_j": 2.75 + 2e-4}
            )
        }
    )
    beyond_res = verify_outbound_schedule(
        inbound,
        outbound_beyond,
        enforce_objective_match=True,
        objective_tolerance=1e-4,
    )
    assert beyond_res.is_valid is False
    assert beyond_res.error_codes == [OutboundErrorCode.ERR_OBJECTIVE_MISMATCH]


def test_evaluate_objective_j_breakdowns_and_bucket_limit() -> None:
    inbound, outbound = _consistent_section_5_pair()
    full_obj = evaluate_objective_j(inbound, outbound)

    assert isinstance(full_obj, ObjectiveBreakdown)
    assert full_obj.total_theta1 == pytest.approx(70.0)
    assert full_obj.total_theta2 == pytest.approx(0.0)
    assert full_obj.raw_storage_penalty == pytest.approx(7.0)
    assert full_obj.raw_backlog == pytest.approx(0.0)
    assert full_obj.raw_active_stations == 8
    assert full_obj.raw_partial_pallets == 8
    assert full_obj.weighted_storage_cost == pytest.approx(0.35)
    assert full_obj.weighted_backlog_cost == pytest.approx(0.0)
    assert full_obj.weighted_station_cost == pytest.approx(1.2)
    assert full_obj.weighted_partial_pallet_cost == pytest.approx(1.2)
    assert full_obj.computed_objective_j == pytest.approx(2.75)

    # Prefix evaluation for rolling-horizon realized buckets (buckets 1..2 only)
    prefix_obj = evaluate_objective_j(inbound, outbound, bucket_limit=2)
    assert prefix_obj.total_theta1 == pytest.approx(38.0)
    assert prefix_obj.raw_storage_penalty == pytest.approx(3.8)
    assert prefix_obj.raw_active_stations == 4
    assert prefix_obj.raw_partial_pallets == 4
    assert prefix_obj.weighted_storage_cost == pytest.approx(0.19)
    assert prefix_obj.weighted_station_cost == pytest.approx(0.6)
    assert prefix_obj.weighted_partial_pallet_cost == pytest.approx(0.6)
    assert prefix_obj.computed_objective_j == pytest.approx(1.39)

    # Exercise excess theta2 and backlog terms
    inbound_ex, outbound_ex = _single_sku_pair(
        t_max=1,
        total_capacity_s=100,
        safety_limit_s_lim=10,
        cpp=32,
        cpl=8,
        i0=16,
        pio_demand_o={"1": 10},
        completed_layers_n={"1": 1},
        full_pallets_p_full={"1": 0},
        partial_pallets_p_part={"1": 1},
        partial_pallet_layers_n_part={"1": 1},
    )
    # I_1 = 16 - 10 + 8 = 14 => theta1 = 10, theta2 = 4; backlog=0; z=1; p_part=1
    obj_ex = evaluate_objective_j(inbound_ex, outbound_ex)
    assert obj_ex.total_theta1 == pytest.approx(10.0)
    assert obj_ex.total_theta2 == pytest.approx(4.0)
    assert obj_ex.raw_storage_penalty == pytest.approx(0.1 * 10.0 + 2.0 * 4.0)
    assert obj_ex.weighted_storage_cost == pytest.approx(0.1 * 9.0)
    assert obj_ex.computed_objective_j == pytest.approx(0.9 + 0.0 + 0.2 + 0.2)

    # Invalid bucket_limit and tolerance checks
    with pytest.raises(ValueError, match="bucket_limit"):
        evaluate_objective_j(inbound, outbound, bucket_limit=0)
    with pytest.raises(ValueError, match="bucket_limit"):
        evaluate_objective_j(inbound, outbound, bucket_limit=5)
    with pytest.raises(ValueError, match="bucket_limit"):
        evaluate_objective_j(inbound, outbound, bucket_limit=True)
    with pytest.raises(ValueError, match="objective_tolerance"):
        evaluate_objective_j(inbound, outbound, objective_tolerance=-1e-5)


# ---------------------------------------------------------------------------
# Pre-flight, alignment, and station constraints
# ---------------------------------------------------------------------------


def test_preflight_and_alignment_errors() -> None:
    inbound, outbound = _consistent_section_5_pair()

    # Invalid inbound pre-flight
    bad_policy = inbound.policy.model_copy(update={"objective_weights": [0.5, 0.5, 0.5, 0.0]})
    bad_inbound = inbound.model_copy(update={"policy": bad_policy})
    pf_res = verify_outbound_schedule(bad_inbound, outbound)
    assert pf_res.is_valid is False
    assert OutboundErrorCode.ERR_PREFLIGHT_INVALID in pf_res.error_codes

    # Run ID mismatch
    bad_run_out = outbound.model_copy(
        update={
            "run_metadata": outbound.run_metadata.model_copy(
                update={"run_id": "OTHER-RUN"}
            )
        }
    )
    run_res = verify_outbound_schedule(inbound, bad_run_out)
    assert run_res.error_codes == [OutboundErrorCode.ERR_RUN_ID_MISMATCH]

    # Item set mismatch (missing SKU_B + unexpected SKU_C)
    schedules_bad_items = {
        "SKU_A": outbound.item_schedules["SKU_A"],
        "SKU_C": outbound.item_schedules["SKU_B"],
    }
    bad_items_out = outbound.model_copy(update={"item_schedules": schedules_bad_items})
    item_res = verify_outbound_schedule(inbound, bad_items_out)
    assert OutboundErrorCode.ERR_ITEM_SET_MISMATCH in item_res.error_codes
    item_err = next(e for e in item_res.errors if e.code == OutboundErrorCode.ERR_ITEM_SET_MISMATCH)
    assert item_err.details["missing_items"] == ["SKU_B"]
    assert item_err.details["unexpected_items"] == ["SKU_C"]

    # Horizon mismatch (shorter outbound horizon) without KeyError
    raw_short_out = _raw_section_5_2_payload()
    raw_short_out["station_schedule"]["active_stations_z"] = {"1": 2, "2": 2}
    raw_short_out["reserve_utilization"]["normal_utilization_theta1"] = {"1": 22.0, "2": 16.0}
    raw_short_out["reserve_utilization"]["excess_utilization_theta2"] = {"1": 0.0, "2": 0.0}
    for sku in ("SKU_A", "SKU_B"):
        for field_name, series in list(raw_short_out["item_schedules"][sku].items()):
            raw_short_out["item_schedules"][sku][field_name] = {
                "1": series["1"],
                "2": series["2"],
            }
    short_out = enrich_outbound_payload(raw_short_out)
    horizon_res = verify_outbound_schedule(inbound, short_out)
    assert horizon_res.error_codes == [OutboundErrorCode.ERR_HORIZON_MISMATCH]


def test_station_bounds_spread_and_capacity_boundary() -> None:
    inbound, outbound = _single_sku_pair(
        t_max=2,
        t_bucket=15.0,
        max_stations_a=2,
        max_station_spread_z_delta=1,
        layer_proc_time_l=15.0,
        active_stations_z={"1": 1, "2": 1},
        completed_layers_n={"1": 1, "2": 1},
    )
    # Exact station capacity boundary: 15.0 * 1.0 == 15.0 * 1
    assert verify_outbound_schedule(inbound, outbound, enforce_objective_match=True).is_valid is True

    # Z_t > A
    bad_z_out = outbound.model_copy(
        update={
            "station_schedule": StationSchedule(
                min_active_stations=1,
                max_active_stations=3,
                active_stations_z={"1": 1, "2": 3},
            )
        }
    )
    res_z_bounds = verify_outbound_schedule(inbound, bad_z_out)
    assert OutboundErrorCode.ERR_STATION_BOUNDS in res_z_bounds.error_codes
    assert OutboundErrorCode.ERR_STATION_SPREAD in res_z_bounds.error_codes

    # min_active_stations != min(Z_t) and max_active_stations != max(Z_t)
    bad_minmax_out = outbound.model_copy(
        update={
            "station_schedule": StationSchedule(
                min_active_stations=0,
                max_active_stations=2,
                active_stations_z={"1": 1, "2": 1},
            )
        }
    )
    res_minmax = verify_outbound_schedule(inbound, bad_minmax_out)
    assert OutboundErrorCode.ERR_STATION_BOUNDS in res_minmax.error_codes
    assert OutboundErrorCode.ERR_STATION_SPREAD in res_minmax.error_codes

    # Spread violation only: Z = {1: 0, 2: 2}, A=2, Z_delta=1
    inbound_spread, outbound_spread = _single_sku_pair(
        t_max=2,
        t_bucket=30.0,
        max_stations_a=2,
        max_station_spread_z_delta=1,
        layer_proc_time_l=5.0,
        pio_demand_o={"1": 0, "2": 8},
        active_stations_z={"1": 0, "2": 2},
        completed_layers_n={"1": 0, "2": 1},
        partial_pallets_p_part={"1": 0, "2": 1},
    )
    res_spread = verify_outbound_schedule(inbound_spread, outbound_spread)
    assert res_spread.error_codes == [OutboundErrorCode.ERR_STATION_SPREAD]

    # Station capacity exceeded: used_time = 15.0 * 1.0 + 2e-6 > 15.0 * 1 + 1e-6
    sched = outbound.item_schedules["SKU_1"]
    bad_w_sched = OutboundItemSchedule.model_construct(
        **{
            **sched.model_dump(),
            "effective_workload_w": {"1": 1.0 + 1e-5, "2": 1.0 - 1e-5},
            "cumulative_workload_cw": {"1": 1.0 + 1e-5, "2": 2.0},
        }
    )
    cap_fail_out = outbound.model_copy(update={"item_schedules": {"SKU_1": bad_w_sched}})
    res_cap = verify_outbound_schedule(inbound, cap_fail_out)
    assert res_cap.error_codes == [OutboundErrorCode.ERR_STATION_CAPACITY]
    assert res_cap.errors[0].bucket == "1"


# ---------------------------------------------------------------------------
# High Bay, pallet-layer, work-splitting, balance, deadline, reserve checks
# ---------------------------------------------------------------------------


def test_high_bay_limit_and_pallet_layer_coupling_including_lpp_one() -> None:
    # High Bay retrieval limit exceeded (P_full + P_part > K_i)
    inbound_hb, outbound_hb = _single_sku_pair(
        t_max=1,
        max_pallets_per_bucket_k=1,
        cpp=16,
        cpl=8,
        pio_demand_o={"1": 24},
        completed_layers_n={"1": 3},
        full_pallets_p_full={"1": 1},
        partial_pallets_p_part={"1": 1},
        partial_pallet_layers_n_part={"1": 1},
    )
    res_hb = verify_outbound_schedule(inbound_hb, outbound_hb)
    assert res_hb.error_codes == [OutboundErrorCode.ERR_HIGH_BAY_RETRIEVAL_LIMIT]

    # Pallet-layer coupling failures: N != LPP*P_full + N_part and N_part > (LPP-1)*P_part
    inbound_plc, outbound_plc = _single_sku_pair(
        t_max=1,
        cpp=16,
        cpl=8,
        pio_demand_o={"1": 16},
        completed_layers_n={"1": 2},
        full_pallets_p_full={"1": 0},
        partial_pallets_p_part={"1": 1},
        partial_pallet_layers_n_part={"1": 2},  # LPP=2 => max N_part is (2-1)*1 = 1
    )
    res_plc = verify_outbound_schedule(inbound_plc, outbound_plc)
    assert res_plc.error_codes == [OutboundErrorCode.ERR_PALLET_LAYER_COUPLING]

    sched_plc = outbound_plc.item_schedules["SKU_1"]
    mismatch_n_sched = OutboundItemSchedule.model_construct(
        **{
            **sched_plc.model_dump(),
            "partial_pallet_layers_n_part": {"1": 1},
            "completed_layers_n": {"1": 2},  # 2*0 + 1 != 2
        }
    )
    res_n_mismatch = verify_outbound_schedule(
        inbound_plc, outbound_plc.model_copy(update={"item_schedules": {"SKU_1": mismatch_n_sched}})
    )
    assert OutboundErrorCode.ERR_PALLET_LAYER_COUPLING in res_n_mismatch.error_codes

    # LPP_i == 1 zero-fixing: P_part=1, N_part=0 must fail even though 0 <= 0 <= (1-1)*1 holds!
    inbound_lpp1, outbound_lpp1 = _single_sku_pair(
        t_max=1,
        cpp=8,
        cpl=8,
        pio_demand_o={"1": 8},
        completed_layers_n={"1": 1},
        full_pallets_p_full={"1": 1},
        partial_pallets_p_part={"1": 0},
        partial_pallet_layers_n_part={"1": 0},
    )
    valid_lpp1 = verify_outbound_schedule(
        inbound_lpp1, outbound_lpp1, enforce_objective_match=True
    )
    assert valid_lpp1.is_valid is True
    assert "SKU_1" in valid_lpp1.preflight_result.partial_pallet_zero_fixing

    bad_lpp1_sched = outbound_lpp1.item_schedules["SKU_1"].model_copy(
        update={
            "partial_pallets_p_part": {"1": 1},
            "total_pallets_retrieved": {"1": 2},
            "partial_pallet_layers_n_part": {"1": 0},
        }
    )
    res_lpp1_bad = verify_outbound_schedule(
        inbound_lpp1,
        outbound_lpp1.model_copy(update={"item_schedules": {"SKU_1": bad_lpp1_sched}}),
    )
    assert res_lpp1_bad.error_codes == [OutboundErrorCode.ERR_PALLET_LAYER_COUPLING]


def test_replenishment_and_inter_bucket_work_splitting() -> None:
    # Inter-bucket work-splitting happy path: W = [0.6, 0.4] across 2 buckets with N = [0, 1]
    inbound_ws, outbound_ws = _single_sku_pair(
        t_max=2,
        t_bucket=15.0,
        layer_proc_time_l=5.0,
        pio_demand_o={"1": 0, "2": 8},
        active_stations_z={"1": 1, "2": 1},
        completed_layers_n={"1": 0, "2": 1},
        full_pallets_p_full={"1": 0, "2": 0},
        partial_pallets_p_part={"1": 0, "2": 1},
        partial_pallet_layers_n_part={"1": 0, "2": 1},
        effective_workload_w={"1": 0.6, "2": 0.4},
    )
    res_ws_happy = verify_outbound_schedule(
        inbound_ws, outbound_ws, enforce_objective_match=True
    )
    assert res_ws_happy.is_valid is True

    # Failure 1: CW >= CN + 1.0 - 1e-6 (W_1 = 1.0, N_1 = 0, and near-boundary 1.0 - 0.5e-6)
    sched_ws = outbound_ws.item_schedules["SKU_1"]
    upper_fail_sched = sched_ws.model_copy(
        update={
            "effective_workload_w": {"1": 1.0, "2": 0.0},
            "cumulative_workload_cw": {"1": 1.0, "2": 1.0},
        }
    )
    res_ws_upper = verify_outbound_schedule(
        inbound_ws, outbound_ws.model_copy(update={"item_schedules": {"SKU_1": upper_fail_sched}})
    )
    assert res_ws_upper.error_codes == [OutboundErrorCode.ERR_WORK_SPLITTING]
    assert [e.bucket for e in res_ws_upper.errors] == ["1"]

    boundary_upper_sched = sched_ws.model_copy(
        update={
            "effective_workload_w": {"1": 1.0 - 0.5e-6, "2": 0.5e-6},
            "cumulative_workload_cw": {"1": 1.0 - 0.5e-6, "2": 1.0},
        }
    )
    res_ws_boundary = verify_outbound_schedule(
        inbound_ws,
        outbound_ws.model_copy(update={"item_schedules": {"SKU_1": boundary_upper_sched}}),
    )
    assert res_ws_boundary.error_codes == [OutboundErrorCode.ERR_WORK_SPLITTING]
    assert [e.bucket for e in res_ws_boundary.errors] == ["1"]

    # Failure 2: CW < CN - 1e-6 (W = [0.5, 0.4], N = [0, 1])
    lower_fail_sched = sched_ws.model_copy(
        update={
            "effective_workload_w": {"1": 0.5, "2": 0.4},
            "cumulative_workload_cw": {"1": 0.5, "2": 0.9},
        }
    )
    res_ws_lower = verify_outbound_schedule(
        inbound_ws, outbound_ws.model_copy(update={"item_schedules": {"SKU_1": lower_fail_sched}})
    )
    assert res_ws_lower.error_codes == [OutboundErrorCode.ERR_WORK_SPLITTING]
    assert [e.bucket for e in res_ws_lower.errors] == ["2"]

    # Failure 3: Nonzero horizon-end WIP (CW_{T_max} != CN_{T_max})
    inbound_wip, outbound_wip = _single_sku_pair(
        t_max=2,
        pio_demand_o={"1": 0, "2": 0},
        completed_layers_n={"1": 0, "2": 0},
        partial_pallets_p_part={"1": 0, "2": 0},
        effective_workload_w={"1": 0.5, "2": 0.0},
    )
    res_wip = verify_outbound_schedule(inbound_wip, outbound_wip)
    assert res_wip.error_codes == [OutboundErrorCode.ERR_WORK_SPLITTING]
    assert [e.bucket for e in res_wip.errors] == ["2"]

    # Replenishment consistency failure (R != CPL * N and CR mismatch via model_construct)
    bad_rep_sched = OutboundItemSchedule.model_construct(
        **{
            **sched_ws.model_dump(),
            "replenished_cases_r": {"1": 4, "2": 8},
            "cumulative_cases_cr": {"1": 0, "2": 8},
        }
    )
    res_rep = verify_outbound_schedule(
        inbound_ws, outbound_ws.model_copy(update={"item_schedules": {"SKU_1": bad_rep_sched}})
    )
    assert res_rep.error_codes == [OutboundErrorCode.ERR_REPLENISHMENT_CONSISTENCY]


def test_inventory_complementarity_strict_deadline_and_reserve_utilization() -> None:
    # Backlog happy path when strict_deadline_mode=False
    inbound_bl, outbound_bl = _single_sku_pair(
        t_max=1,
        strict_deadline_mode=False,
        i0=0,
        pio_demand_o={"1": 12},
        completed_layers_n={"1": 1},
        partial_pallets_p_part={"1": 1},
    )
    assert verify_outbound_schedule(inbound_bl, outbound_bl, enforce_objective_match=True).is_valid is True

    # Strict deadline violation when strict_deadline_mode=True (feasible preflight, schedule leaves backlog)
    inbound_strict = inbound_bl.model_copy(
        update={
            "policy": inbound_bl.policy.model_copy(update={"strict_deadline_mode": True})
        }
    )
    res_strict = verify_outbound_schedule(inbound_strict, outbound_bl)
    assert res_strict.preflight_result.is_valid is True
    assert res_strict.error_codes == [OutboundErrorCode.ERR_STRICT_DEADLINE_VIOLATED]

    # Phantom simultaneous stock and backlog (I=10, Delta=10 when expected_ns=0)
    inbound_ok, outbound_ok = _single_sku_pair(
        t_max=1,
        pio_demand_o={"1": 8},
        completed_layers_n={"1": 1},
        partial_pallets_p_part={"1": 1},
    )
    phantom_sched = outbound_ok.item_schedules["SKU_1"].model_copy(
        update={
            "on_hand_inventory_i": {"1": 10.0},
            "backlog_delta": {"1": 10.0},
            "net_stock_ns": {"1": 0.0},
        }
    )
    phantom_out = outbound_ok.model_copy(
        update={
            "item_schedules": {"SKU_1": phantom_sched},
            "reserve_utilization": outbound_ok.reserve_utilization.model_copy(
                update={"normal_utilization_theta1": {"1": 10.0}}
            ),
        }
    )
    res_phantom = verify_outbound_schedule(inbound_ok, phantom_out)
    assert res_phantom.error_codes == [OutboundErrorCode.ERR_INVENTORY_BALANCE]

    # Net stock balance mismatch via model_construct
    bad_ns_sched = OutboundItemSchedule.model_construct(
        **{
            **outbound_ok.item_schedules["SKU_1"].model_dump(),
            "net_stock_ns": {"1": 99.0},
        }
    )
    res_ns = verify_outbound_schedule(
        inbound_ok, outbound_ok.model_copy(update={"item_schedules": {"SKU_1": bad_ns_sched}})
    )
    assert res_ns.error_codes == [OutboundErrorCode.ERR_INVENTORY_BALANCE]

    # Reserve utilization: convex fill violation (theta2 > 0 while theta1 < S_lim)
    inbound_res, outbound_res = _single_sku_pair(
        t_max=1,
        total_capacity_s=20,
        safety_limit_s_lim=10,
        cpp=32,
        cpl=8,
        i0=16,
        pio_demand_o={"1": 10},
        completed_layers_n={"1": 1},
        partial_pallets_p_part={"1": 1},
    )
    # Valid convex fill: I=14 -> theta1=10, theta2=4
    assert verify_outbound_schedule(inbound_res, outbound_res, enforce_objective_match=True).is_valid is True

    # Invalid convex fill: I=14 split as theta1=8, theta2=6
    non_convex_out = outbound_res.model_copy(
        update={
            "reserve_utilization": outbound_res.reserve_utilization.model_copy(
                update={
                    "normal_utilization_theta1": {"1": 8.0},
                    "excess_utilization_theta2": {"1": 6.0},
                }
            )
        }
    )
    res_non_convex = verify_outbound_schedule(inbound_res, non_convex_out)
    assert res_non_convex.error_codes == [OutboundErrorCode.ERR_RESERVE_UTILIZATION]

    # Exceeds S and S_lim and S - S_lim
    inbound_cap, outbound_cap = _single_sku_pair(
        t_max=1,
        total_capacity_s=20,
        safety_limit_s_lim=10,
        cpp=32,
        cpl=8,
        i0=20,
        pio_demand_o={"1": 4},
        completed_layers_n={"1": 1},
        partial_pallets_p_part={"1": 1},
    )
    # I_1 = 20 - 4 + 8 = 24 > S=20
    res_over_s = verify_outbound_schedule(inbound_cap, outbound_cap)
    assert res_over_s.error_codes == [OutboundErrorCode.ERR_RESERVE_UTILIZATION]

    # theta1 > S_lim and theta2 > S - S_lim
    bad_theta_out = outbound_res.model_copy(
        update={
            "reserve_utilization": outbound_res.reserve_utilization.model_copy(
                update={
                    "normal_utilization_theta1": {"1": 12.0},
                    "excess_utilization_theta2": {"1": 12.0},
                }
            )
        }
    )
    res_bad_theta = verify_outbound_schedule(inbound_res, bad_theta_out)
    assert res_bad_theta.error_codes == [OutboundErrorCode.ERR_RESERVE_UTILIZATION]


# ---------------------------------------------------------------------------
# Single-pass multi-error collection without short-circuiting
# ---------------------------------------------------------------------------


def test_single_pass_collects_all_15_error_codes_without_short_circuiting() -> None:
    # Construct inbound with LPP=1 item (SKU_A), an unfulfilled item (SKU_MISSING),
    # unnormalized weights -> ERR_PREFLIGHT_INVALID, and strict_deadline_mode=True.
    raw_in: dict[str, Any] = {
        "run_metadata": {
            "run_id": "INBOUND-RUN",
            "solver_strategy": "MILP",
            "time_limit_seconds": 30.0,
        },
        "horizon": {"t_max": 3, "t_bucket_duration": 15.0},
        "warehouse_config": {
            "total_capacity_s": 100,
            "safety_limit_s_lim": 60,
            "max_stations_a": 4,
            "max_station_spread_z_delta": 1,
        },
        "policy": {
            "objective_weights": [0.5, 0.5, 0.5, 0.5],  # unnormalized -> preflight invalid
            "alpha_1_normal_penalty": 0.1,
            "alpha_2_safety_penalty": 2.0,
            "strict_deadline_mode": True,
        },
        "items": {
            "SKU_A": {
                "layer_proc_time_l": 10.0,
                "max_pallets_per_bucket_k": 1,
                "cases_per_pallet_cpp": 8,
                "cases_per_layer_cpl": 8,  # LPP = 1
                "initial_inventory_i0": 0,
                "pio_demand_o": {"1": 8, "2": 8, "3": 8},
            },
            "SKU_MISSING": {
                "layer_proc_time_l": 5.0,
                "max_pallets_per_bucket_k": 1,
                "cases_per_pallet_cpp": 8,
                "cases_per_layer_cpl": 8,
                "initial_inventory_i0": 0,
                "pio_demand_o": {"1": 8, "2": 8, "3": 8},
            },
        },
    }
    inbound = enrich_inbound_payload(raw_in)

    # Outbound with t_max=2, wrong run_id, SKU_EXTRA instead of SKU_MISSING, bad Z,
    # bad capacity, bad High Bay, bad LPP=1 coupling, bad R, bad work splitting,
    # phantom I/Delta + nonzero backlog, bad theta1/theta2, and mismatched objective_value_j.
    outbound = enrich_outbound_payload(
        {
            "run_metadata": {
                "run_id": "OUTBOUND-RUN",
                "status": "OPTIMAL",
                "objective_value_j": 999.0,
                "solve_time_seconds": 0.05,
            },
            "station_schedule": {
                "min_active_stations": 0,
                "max_active_stations": 5,
                "active_stations_z": {"1": 5, "2": 0},
            },
            "reserve_utilization": {
                "normal_utilization_theta1": {"1": 99.0, "2": 99.0},
                "excess_utilization_theta2": {"1": 0.0, "2": 0.0},
            },
            "item_schedules": {
                "SKU_A": {
                    "completed_layers_n": {"1": 0, "2": 0},
                    "replenished_cases_r": {"1": 4, "2": 0},
                    "full_pallets_p_full": {"1": 1, "2": 0},
                    "partial_pallets_p_part": {"1": 1, "2": 0},
                    "partial_pallet_layers_n_part": {"1": 0, "2": 0},
                    "effective_workload_w": {"1": 1.0, "2": 2.0},
                    "on_hand_inventory_i": {"1": 5.0, "2": 0.0},
                    "backlog_delta": {"1": 5.0, "2": 12.0},
                },
                "SKU_EXTRA": {
                    "completed_layers_n": {"1": 0, "2": 0},
                    "replenished_cases_r": {"1": 0, "2": 0},
                    "full_pallets_p_full": {"1": 0, "2": 0},
                    "partial_pallets_p_part": {"1": 0, "2": 0},
                    "partial_pallet_layers_n_part": {"1": 0, "2": 0},
                    "effective_workload_w": {"1": 0.0, "2": 0.0},
                    "on_hand_inventory_i": {"1": 0.0, "2": 0.0},
                    "backlog_delta": {"1": 0.0, "2": 0.0},
                },
            },
        }
    )

    result = verify_outbound_schedule(
        inbound, outbound, enforce_objective_match=True
    )
    assert result.is_valid is False
    assert set(result.error_codes) == set(OutboundErrorCode)
    assert CONSTRAINT_FLOAT_TOL == 1e-6


def test_raw_mapping_inputs_accepted_by_verifier_and_objective_evaluator() -> None:
    inbound, outbound = _consistent_section_5_pair()
    inbound_dict = inbound.model_dump()
    outbound_dict = outbound.model_dump()

    obj = evaluate_objective_j(inbound_dict, outbound_dict)
    assert obj.computed_objective_j == pytest.approx(2.75)

    res = verify_outbound_schedule(inbound_dict, outbound_dict)
    assert res.is_valid is True
    assert res.objective.computed_objective_j == pytest.approx(2.75)
