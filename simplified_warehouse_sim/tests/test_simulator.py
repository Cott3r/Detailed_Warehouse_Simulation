"""Unit and integration tests for DiscreteWarehouseSimulator and Phase 2 exports."""

from __future__ import annotations

import copy
from typing import Any

import pytest

import simplified_warehouse_sim as sim
from simplified_warehouse_sim import (
    CumulativeSimulationKPIs,
    DiscreteWarehouseSimulator,
    ExecutedBucketRecord,
    InboundPayload,
    OutboundPayload,
    RollingStepResult,
    ScheduleVerificationError,
    SimulatorState,
    SingleShotResult,
    enrich_inbound_payload,
    enrich_outbound_payload,
    validate_inbound_preflight,
)
from simplified_warehouse_sim.schedule_verifier import OutboundErrorCode


def _raw_section_5_1_payload() -> dict[str, Any]:
    """Return raw Section 5.1 Inbound JSON payload."""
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
    """Return literal raw Section 5.2 Outbound JSON payload."""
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
    """Return enriched Section 5.1/5.2 payloads with physically consistent theta1."""
    raw_in = _raw_section_5_1_payload()
    raw_out = _raw_section_5_2_payload()
    raw_out["reserve_utilization"]["normal_utilization_theta1"] = {
        "1": 22.0,
        "2": 16.0,
        "3": 16.0,
        "4": 16.0,
    }
    return enrich_inbound_payload(raw_in), enrich_outbound_payload(raw_out)


def test_phase_1_and_2_public_exports_complete() -> None:
    expected_all = {
        # Phase 1 (20)
        "InboundRunMetadata",
        "HorizonConfig",
        "WarehouseConfig",
        "SolverPolicyConfig",
        "InboundItemData",
        "InboundPayload",
        "OutboundRunMetadata",
        "StationSchedule",
        "ReserveUtilization",
        "OutboundItemSchedule",
        "OutboundPayload",
        "precompute_item_demand_and_net_stock",
        "enrich_inbound_payload",
        "enrich_outbound_payload",
        "PreFlightErrorCode",
        "PreFlightViolation",
        "PartialPalletFixingRule",
        "PreFlightValidationResult",
        "validate_inbound_preflight",
        "enrich_and_validate_inbound",
        # Phase 2 (16)
        "CONSTRAINT_FLOAT_TOL",
        "DEFAULT_OBJECTIVE_TOL",
        "OutboundErrorCode",
        "OutboundVerificationViolation",
        "ObjectiveBreakdown",
        "OutboundVerificationResult",
        "evaluate_objective_j",
        "verify_outbound_schedule",
        "ScheduleVerificationError",
        "ExecutedItemBucketState",
        "ExecutedBucketRecord",
        "CumulativeSimulationKPIs",
        "SimulatorState",
        "SingleShotResult",
        "RollingStepResult",
        "DiscreteWarehouseSimulator",
    }
    assert set(sim.__all__) == expected_all
    assert len(sim.__all__) == 36
    for symbol in expected_all:
        assert hasattr(sim, symbol)


def test_single_shot_execution_trajectory_kpis_and_reset() -> None:
    inbound, outbound = _consistent_section_5_pair()
    simulator = DiscreteWarehouseSimulator()

    result = simulator.execute_single_shot(inbound, outbound)

    assert isinstance(result, SingleShotResult)
    assert result.verification.is_valid is True
    assert result.objective.computed_objective_j == pytest.approx(2.75)
    assert len(result.trajectory) == 4
    assert all(isinstance(rec, ExecutedBucketRecord) for rec in result.trajectory)

    assert [rec.global_bucket for rec in result.trajectory] == [1, 2, 3, 4]
    assert [rec.local_bucket for rec in result.trajectory] == [1, 2, 3, 4]
    assert [rec.step_index for rec in result.trajectory] == [1, 1, 1, 1]
    assert [rec.active_stations_z for rec in result.trajectory] == [2, 2, 2, 2]
    assert [rec.normal_utilization_theta1 for rec in result.trajectory] == pytest.approx(
        [22.0, 16.0, 16.0, 16.0]
    )
    assert [rec.total_on_hand_inventory for rec in result.trajectory] == pytest.approx(
        [22.0, 16.0, 16.0, 16.0]
    )
    assert [rec.total_replenished_cases for rec in result.trajectory] == [14, 36, 40, 42]
    assert [rec.total_pallets_retrieved for rec in result.trajectory] == [2, 2, 2, 2]
    assert [rec.total_partial_pallets for rec in result.trajectory] == [2, 2, 2, 2]

    b1_sku_a = result.trajectory[0].item_states["SKU_A"]
    assert b1_sku_a.demand_o == 8
    assert b1_sku_a.completed_layers_n == 1
    assert b1_sku_a.replenished_cases_r == 8
    assert b1_sku_a.on_hand_inventory_i == pytest.approx(16.0)
    assert b1_sku_a.carried_wip_layers == pytest.approx(0.0)

    kpis = result.kpis
    assert isinstance(kpis, CumulativeSimulationKPIs)
    assert kpis.executed_buckets == 4
    assert kpis.total_demand_o == 72 + 72
    assert kpis.total_replenished_cases == 72 + 60 == 132
    assert kpis.total_completed_layers == 9 + 10
    assert kpis.total_pallets_retrieved == 8
    assert kpis.total_full_pallets == 0
    assert kpis.total_partial_pallets == 8
    assert kpis.total_effective_workload == pytest.approx(19.0)
    assert kpis.total_station_buckets_z == 8
    assert kpis.min_active_stations_executed == 2
    assert kpis.max_active_stations_executed == 2
    assert kpis.peak_reserve_utilization == pytest.approx(22.0)
    assert kpis.peak_excess_utilization_theta2 == pytest.approx(0.0)
    assert kpis.total_normal_utilization_theta1 == pytest.approx(70.0)
    assert kpis.total_excess_utilization_theta2 == pytest.approx(0.0)
    assert kpis.total_backlog_case_buckets == pytest.approx(0.0)
    assert kpis.final_on_hand_inventory == {"SKU_A": 16, "SKU_B": 0}
    assert kpis.final_backlog == {"SKU_A": 0, "SKU_B": 0}
    assert kpis.final_carried_wip_layers == {"SKU_A": 0.0, "SKU_B": 0.0}
    assert kpis.total_executed_objective_j == pytest.approx(2.75)

    assert result.final_state.step_count == 1
    assert result.final_state.global_bucket_offset == 4
    assert result.final_state.current_inventory == {"SKU_A": 16, "SKU_B": 0}

    # Defensive copy guarantees on simulator accessors
    state_view = simulator.state
    state_view.current_inventory["SKU_A"] = 999
    assert simulator.state.current_inventory["SKU_A"] == 16

    # execute_single_shot rejects dirty simulator until reset()
    with pytest.raises(RuntimeError, match="reset\\(\\)"):
        simulator.execute_single_shot(inbound, outbound)

    simulator.reset()
    assert simulator.state == SimulatorState()
    assert simulator.history == []
    assert simulator.step_results == []

    rerun = simulator.apply_schedule(inbound, outbound)
    assert rerun.kpis.total_executed_objective_j == pytest.approx(2.75)
    assert len(simulator.history) == 4


def test_invalid_schedule_rejection_leaves_state_untouched() -> None:
    inbound = enrich_inbound_payload(_raw_section_5_1_payload())
    literal_invalid_outbound = enrich_outbound_payload(_raw_section_5_2_payload())

    # 1. Single-shot rejection on literal Section 5.2 (invalid theta1)
    sim_single = DiscreteWarehouseSimulator()
    with pytest.raises(ScheduleVerificationError) as exc_info:
        sim_single.execute_single_shot(inbound, literal_invalid_outbound)
    assert OutboundErrorCode.ERR_RESERVE_UTILIZATION in exc_info.value.verification_result.error_codes
    assert sim_single.history == []
    assert sim_single.step_results == []
    assert sim_single.state.step_count == 0
    assert sim_single.state.global_bucket_offset == 0

    # 2. Rolling-horizon rejection on station capacity violation
    _, cap_viol_out = _consistent_section_5_pair()
    bad_cap_raw = cap_viol_out.model_dump()
    bad_cap_raw["station_schedule"]["min_active_stations"] = 0
    bad_cap_raw["station_schedule"]["max_active_stations"] = 0
    bad_cap_raw["station_schedule"]["active_stations_z"] = {
        "1": 0,
        "2": 0,
        "3": 0,
        "4": 0,
    }
    sim_rolling = DiscreteWarehouseSimulator()
    with pytest.raises(ScheduleVerificationError) as cap_exc:
        sim_rolling.step_rolling_horizon(
            inbound,
            bad_cap_raw,
            execution_buckets=2,
            future_demand={"SKU_A": [10, 12], "SKU_B": [6, 8]},
        )
    assert OutboundErrorCode.ERR_STATION_CAPACITY in cap_exc.value.verification_result.error_codes
    assert sim_rolling.history == []
    assert sim_rolling.step_results == []
    assert sim_rolling.state.step_count == 0

    # 3. Objective mismatch enforcement rejection leaves prior state untouched
    consistent_in, consistent_out = _consistent_section_5_pair()
    with pytest.raises(ScheduleVerificationError) as obj_exc:
        sim_rolling.execute_single_shot(
            consistent_in,
            consistent_out,
            enforce_objective_match=True,
        )
    assert OutboundErrorCode.ERR_OBJECTIVE_MISMATCH in obj_exc.value.verification_result.error_codes
    assert sim_rolling.history == []
    assert sim_rolling.state.step_count == 0


def test_rolling_horizon_case_a_inventory_carry_over_and_demand_formats() -> None:
    inbound, outbound = _consistent_section_5_pair()

    expected_a_demand = {"1": 16, "2": 24, "3": 10, "4": 12}
    expected_b_demand = {"1": 24, "2": 18, "3": 6, "4": 8}

    demand_variants: list[dict[str, Any]] = [
        # Sequence[int] length M (tail)
        {"SKU_A": [10, 12], "SKU_B": [6, 8]},
        # Sequence[int] length T_max (full shifted horizon)
        {"SKU_A": [16, 24, 10, 12], "SKU_B": [24, 18, 6, 8]},
        # Mapping relative tail "1".."M"
        {"SKU_A": {"1": 10, "2": 12}, "SKU_B": {"1": 6, "2": 8}},
        # Mapping relative full horizon "1".."T_max"
        {
            "SKU_A": {"1": 16, "2": 24, "3": 10, "4": 12},
            "SKU_B": {"1": 24, "2": 18, "3": 6, "4": 8},
        },
        # Mapping global tail "5".."6" (global_offset=0, T_max=4, M=2)
        {"SKU_A": {"5": 10, "6": 12}, "SKU_B": {"5": 6, "6": 8}},
        # Mapping full global experiment dict "1".."6" (superset of "3".."6")
        {
            "SKU_A": {"1": 8, "2": 24, "3": 16, "4": 24, "5": 10, "6": 12},
            "SKU_B": {"1": 12, "2": 18, "3": 24, "4": 18, "5": 6, "6": 8},
        },
    ]

    for future_demand in demand_variants:
        simulator = DiscreteWarehouseSimulator()
        step1 = simulator.step_rolling_horizon(
            inbound,
            outbound,
            execution_buckets=2,
            future_demand=future_demand,
        )

        assert isinstance(step1, RollingStepResult)
        assert step1.step_index == 1
        assert step1.execution_buckets == 2
        assert len(step1.executed_trajectory) == 2
        assert [r.global_bucket for r in step1.executed_trajectory] == [1, 2]
        assert step1.planned_objective.computed_objective_j == pytest.approx(2.75)
        # 2-bucket objective: w1*0.1*(22+16) + w3*(2+2) + w4*(2+2)
        # = 0.05*3.8 + 0.15*4 + 0.15*4 = 0.19 + 0.60 + 0.60 = 1.39
        assert step1.executed_objective.computed_objective_j == pytest.approx(1.39)
        assert step1.next_inbound is not None

        next_in = step1.next_inbound
        assert next_in.run_metadata.run_id == "OPT-2026-11-18T08:00:00Z-step-2"
        assert next_in.items["SKU_A"].initial_inventory_i0 == 16
        assert next_in.items["SKU_B"].initial_inventory_i0 == 0
        assert next_in.items["SKU_A"].pio_demand_o == expected_a_demand
        assert next_in.items["SKU_B"].pio_demand_o == expected_b_demand
        assert next_in.items["SKU_A"].cumulative_demand_co == {
            "1": 16,
            "2": 40,
            "3": 50,
            "4": 62,
        }
        assert next_in.items["SKU_A"].pre_replenishment_net_stock_ns_pre == {
            "1": 0,
            "2": -24,
            "3": -34,
            "4": -46,
        }
        assert next_in.items["SKU_B"].cumulative_demand_co == {
            "1": 24,
            "2": 42,
            "3": 48,
            "4": 56,
        }
        assert next_in.items["SKU_B"].pre_replenishment_net_stock_ns_pre == {
            "1": -24,
            "2": -42,
            "3": -48,
            "4": -56,
        }
        assert validate_inbound_preflight(next_in).is_valid is True


def test_rolling_horizon_case_b_backlog_carry_over_adr_v4_09() -> None:
    inbound = enrich_inbound_payload(_raw_section_5_1_payload())
    raw_out = _raw_section_5_2_payload()
    raw_out["reserve_utilization"]["normal_utilization_theta1"] = {
        "1": 22.0,
        "2": 16.0,
        "3": 16.0,
        "4": 16.0,
    }
    # SKU_B bucket 2 delivers only 1 layer (6 cases), creating Delta_{B,2} = 6.0 and I_{B,2} = 0.0,
    # then recovers in bucket 3 with 5 layers (30 cases).
    raw_out["item_schedules"]["SKU_B"] = {
        "completed_layers_n": {"1": 1, "2": 1, "3": 5, "4": 3},
        "replenished_cases_r": {"1": 6, "2": 6, "3": 30, "4": 18},
        "full_pallets_p_full": {"1": 0, "2": 0, "3": 0, "4": 0},
        "partial_pallets_p_part": {"1": 1, "2": 1, "3": 1, "4": 1},
        "partial_pallet_layers_n_part": {"1": 1, "2": 1, "3": 5, "4": 3},
        "effective_workload_w": {"1": 1.0, "2": 1.0, "3": 5.0, "4": 3.0},
        "on_hand_inventory_i": {"1": 6.0, "2": 0.0, "3": 0.0, "4": 0.0},
        "backlog_delta": {"1": 0.0, "2": 6.0, "3": 0.0, "4": 0.0},
    }
    outbound = enrich_outbound_payload(raw_out)

    simulator = DiscreteWarehouseSimulator()
    step1 = simulator.step_rolling_horizon(
        inbound,
        outbound,
        execution_buckets=2,
        future_demand={"SKU_A": [10, 12], "SKU_B": [5, 7]},
    )

    assert step1.state.current_inventory == {"SKU_A": 16, "SKU_B": 0}
    assert step1.state.carried_backlog == {"SKU_A": 0, "SKU_B": 6}
    assert step1.state.kpis.final_backlog == {"SKU_A": 0, "SKU_B": 6}
    assert step1.state.kpis.total_backlog_case_buckets == pytest.approx(6.0)
    assert simulator.kpis.final_backlog == {"SKU_A": 0, "SKU_B": 6}

    next_in = step1.next_inbound
    assert next_in is not None
    sku_b_next = next_in.items["SKU_B"]
    assert sku_b_next.initial_inventory_i0 == 0
    # O_{B,3}^{global} = 24, unpaid Delta_{B,2} = 6 -> O_{B,1}^{new} = 30
    assert sku_b_next.pio_demand_o == {"1": 30, "2": 18, "3": 5, "4": 7}
    # NS_{B,1}^{pre,new} = 0 - 30 = -30 == NS_{B,2} (-6) - O_{B,3}^{global} (24)
    ns_b_2 = float(outbound.item_schedules["SKU_B"].net_stock_ns["2"])
    o_b_3_global = inbound.items["SKU_B"].pio_demand_o["3"]
    assert sku_b_next.pre_replenishment_net_stock_ns_pre["1"] == -30
    assert sku_b_next.pre_replenishment_net_stock_ns_pre["1"] == pytest.approx(
        ns_b_2 - o_b_3_global
    )
    assert validate_inbound_preflight(next_in).is_valid is True


def test_rolling_horizon_case_c_fractional_wip_carry_over() -> None:
    raw_in = _raw_section_5_1_payload()
    raw_in["items"]["SKU_A"]["pio_demand_o"] = {"1": 8, "2": 8, "3": 8, "4": 0}
    inbound = enrich_inbound_payload(raw_in)

    raw_out = _raw_section_5_2_payload()
    raw_out["reserve_utilization"]["normal_utilization_theta1"] = {
        "1": 14.0,
        "2": 0.0,
        "3": 0.0,
        "4": 0.0,
    }
    raw_out["item_schedules"]["SKU_A"] = {
        "completed_layers_n": {"1": 0, "2": 0, "3": 1, "4": 0},
        "replenished_cases_r": {"1": 0, "2": 0, "3": 8, "4": 0},
        "full_pallets_p_full": {"1": 0, "2": 0, "3": 0, "4": 0},
        "partial_pallets_p_part": {"1": 0, "2": 0, "3": 1, "4": 0},
        "partial_pallet_layers_n_part": {"1": 0, "2": 0, "3": 1, "4": 0},
        "effective_workload_w": {"1": 0.6, "2": 0.2, "3": 0.2, "4": 0.0},
        "on_hand_inventory_i": {"1": 8.0, "2": 0.0, "3": 0.0, "4": 0.0},
        "backlog_delta": {"1": 0.0, "2": 0.0, "3": 0.0, "4": 0.0},
    }
    outbound = enrich_outbound_payload(raw_out)

    simulator = DiscreteWarehouseSimulator()
    step1 = simulator.step_rolling_horizon(
        inbound,
        outbound,
        execution_buckets=2,
        future_demand={"SKU_A": [0, 0], "SKU_B": [0, 0]},
    )

    assert step1.executed_trajectory[0].item_states["SKU_A"].carried_wip_layers == pytest.approx(0.6)
    assert step1.executed_trajectory[1].item_states["SKU_A"].carried_wip_layers == pytest.approx(0.8)
    assert step1.state.carried_wip_layers == {"SKU_A": pytest.approx(0.8), "SKU_B": 0.0}
    assert step1.state.kpis.final_carried_wip_layers["SKU_A"] == pytest.approx(0.8)
    assert simulator.kpis.final_carried_wip_layers["SKU_A"] == pytest.approx(0.8)


def _step2_consistent_outbound(next_inbound: InboundPayload) -> OutboundPayload:
    """Build valid 4-bucket outbound schedule matching Case A step 2 next_inbound."""
    return enrich_outbound_payload(
        {
            "run_metadata": {
                "run_id": next_inbound.run_metadata.run_id,
                "status": "OPTIMAL",
                "objective_value_j": 2.81,
                "solve_time_seconds": 0.05,
            },
            "station_schedule": {
                "min_active_stations": 2,
                "max_active_stations": 2,
                "active_stations_z": {"1": 2, "2": 2, "3": 2, "4": 2},
            },
            "reserve_utilization": {
                "normal_utilization_theta1": {
                    "1": 16.0,
                    "2": 16.0,
                    "3": 22.0,
                    "4": 22.0,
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
                    "completed_layers_n": {"1": 2, "2": 3, "3": 2, "4": 1},
                    "replenished_cases_r": {"1": 16, "2": 24, "3": 16, "4": 8},
                    "full_pallets_p_full": {"1": 0, "2": 0, "3": 0, "4": 0},
                    "partial_pallets_p_part": {"1": 1, "2": 1, "3": 1, "4": 1},
                    "partial_pallet_layers_n_part": {"1": 2, "2": 3, "3": 2, "4": 1},
                    "effective_workload_w": {"1": 2.0, "2": 3.0, "3": 2.0, "4": 1.0},
                    "on_hand_inventory_i": {"1": 16.0, "2": 16.0, "3": 22.0, "4": 18.0},
                    "backlog_delta": {"1": 0.0, "2": 0.0, "3": 0.0, "4": 0.0},
                },
                "SKU_B": {
                    "completed_layers_n": {"1": 4, "2": 3, "3": 1, "4": 2},
                    "replenished_cases_r": {"1": 24, "2": 18, "3": 6, "4": 12},
                    "full_pallets_p_full": {"1": 0, "2": 0, "3": 0, "4": 0},
                    "partial_pallets_p_part": {"1": 1, "2": 1, "3": 1, "4": 1},
                    "partial_pallet_layers_n_part": {"1": 4, "2": 3, "3": 1, "4": 2},
                    "effective_workload_w": {"1": 4.0, "2": 3.0, "3": 1.0, "4": 2.0},
                    "on_hand_inventory_i": {"1": 0.0, "2": 0.0, "3": 0.0, "4": 4.0},
                    "backlog_delta": {"1": 0.0, "2": 0.0, "3": 0.0, "4": 0.0},
                },
            },
        }
    )


def test_rolling_horizon_case_d_multistep_continuity_and_zero_pad() -> None:
    inbound, outbound = _consistent_section_5_pair()
    simulator = DiscreteWarehouseSimulator()

    # Step 1: M = 2 with global full-horizon demand map "1".."8"
    global_demand = {
        "SKU_A": {"1": 8, "2": 24, "3": 16, "4": 24, "5": 10, "6": 12, "7": 4, "8": 6},
        "SKU_B": {"1": 12, "2": 18, "3": 24, "4": 18, "5": 6, "6": 8, "7": 6, "8": 6},
    }
    step1 = simulator.step_rolling_horizon(
        inbound,
        outbound,
        execution_buckets=2,
        future_demand=global_demand,
    )
    assert step1.next_inbound is not None
    step2_inbound = step1.next_inbound
    step2_outbound = _step2_consistent_outbound(step2_inbound)

    # Continuity guard rejects mismatched initial_inventory_i0 without mutating state
    bad_i0_raw = step2_inbound.model_dump()
    bad_i0_raw["items"]["SKU_A"]["initial_inventory_i0"] = 15  # expected 16
    bad_i0_in = enrich_inbound_payload(
        {
            **bad_i0_raw,
            "items": {
                sku: {
                    k: v
                    for k, v in item.items()
                    if k
                    not in {
                        "layers_per_pallet_lpp",
                        "cumulative_demand_co",
                        "pre_replenishment_net_stock_ns_pre",
                    }
                }
                for sku, item in bad_i0_raw["items"].items()
            },
        }
    )
    with pytest.raises(ValueError, match="State continuity mismatch"):
        simulator.step_rolling_horizon(
            bad_i0_in,
            step2_outbound,
            execution_buckets=4,
            future_demand=None,
        )
    assert simulator.state.step_count == 1
    assert len(simulator.history) == 2

    # Continuity guard rejects mismatched SKU set without mutating state
    bad_sku_raw = copy.deepcopy(step2_inbound.model_dump())
    bad_sku_raw["items"]["SKU_C"] = bad_sku_raw["items"].pop("SKU_B")
    with pytest.raises(ValueError, match="State continuity mismatch"):
        simulator.apply_schedule(bad_sku_raw, step2_outbound, execution_buckets=2)
    assert simulator.state.step_count == 1

    # Chain step 2 using M = 2 prefix via apply_schedule (global_bucket ticks 1..4)
    step2_prefix = simulator.apply_schedule(
        step2_inbound,
        step2_outbound,
        execution_buckets=2,
    )
    assert [r.global_bucket for r in simulator.history] == [1, 2, 3, 4]
    assert [r.local_bucket for r in simulator.history] == [1, 2, 1, 2]
    assert [r.step_index for r in simulator.history] == [1, 1, 2, 2]
    assert step2_prefix.kpis.executed_buckets == 4
    assert step2_prefix.kpis.total_replenished_cases == (14 + 36) + (40 + 42)
    assert step2_prefix.kpis.total_station_buckets_z == 8
    assert step2_prefix.kpis.final_on_hand_inventory == {"SKU_A": 16, "SKU_B": 0}
    assert len(simulator.step_results) == 2

    # Also verify full-horizon final rolling step (M == T_max, future_demand=None) via advance_state
    sim_full_final = DiscreteWarehouseSimulator()
    s1 = sim_full_final.step_rolling_horizon(
        inbound,
        outbound,
        execution_buckets=2,
        future_demand={"SKU_A": [10, 12], "SKU_B": [6, 8]},
    )
    assert s1.next_inbound is not None
    s2 = sim_full_final.advance_state(
        s1.next_inbound,
        _step2_consistent_outbound(s1.next_inbound),
        execution_buckets=4,
        future_demand=None,
    )
    assert s2.next_inbound is None
    assert s2.step_index == 2
    assert [r.global_bucket for r in sim_full_final.history] == [1, 2, 3, 4, 5, 6]
    assert sim_full_final.kpis.executed_buckets == 6
    assert sim_full_final.kpis.final_on_hand_inventory == {"SKU_A": 18, "SKU_B": 4}
    assert sim_full_final.kpis.total_executed_objective_j == pytest.approx(
        s1.executed_objective.computed_objective_j
        + s2.executed_objective.computed_objective_j
    )

    # M < T_max without future_demand (and zero_pad_future_demand=False) raises ValueError cleanly
    sim_pad = DiscreteWarehouseSimulator()
    with pytest.raises(ValueError, match="future_demand is required"):
        sim_pad.step_rolling_horizon(
            inbound,
            outbound,
            execution_buckets=2,
            future_demand=None,
            zero_pad_future_demand=False,
        )
    assert sim_pad.state.step_count == 0
    assert sim_pad.history == []

    # zero_pad_future_demand=True appends zeros after shifted inbound buckets M+1..T_max
    padded_step = sim_pad.step_rolling_horizon(
        inbound,
        outbound,
        execution_buckets=2,
        future_demand=None,
        zero_pad_future_demand=True,
    )
    assert padded_step.next_inbound is not None
    assert padded_step.next_inbound.items["SKU_A"].pio_demand_o == {
        "1": 16,
        "2": 24,
        "3": 0,
        "4": 0,
    }
    assert padded_step.next_inbound.items["SKU_B"].pio_demand_o == {
        "1": 24,
        "2": 18,
        "3": 0,
        "4": 0,
    }


@pytest.mark.parametrize(
    "bad_future_demand",
    [
        {"SKU_A": [10, 12]},  # missing SKU_B
        {"SKU_A": [10], "SKU_B": [6, 8]},  # wrong sequence length
        {"SKU_A": [True, 12], "SKU_B": [6, 8]},  # boolean rejected
        {"SKU_A": [10, -1], "SKU_B": [6, 8]},  # negative int rejected
        {"SKU_A": "10", "SKU_B": [6, 8]},  # string sequence rejected
        {"SKU_A": {1: 10, 2: 12}, "SKU_B": {"1": 6, "2": 8}},  # non-str mapping keys
        {"SKU_A": {"2": 10, "3": 12}, "SKU_B": {"1": 6, "2": 8}},  # unsupported key layout
    ],
)
def test_rolling_horizon_rejects_invalid_future_demand_without_mutation(
    bad_future_demand: dict[str, Any],
) -> None:
    inbound, outbound = _consistent_section_5_pair()
    simulator = DiscreteWarehouseSimulator()

    with pytest.raises(ValueError):
        simulator.step_rolling_horizon(
            inbound,
            outbound,
            execution_buckets=2,
            future_demand=bad_future_demand,
        )

    assert simulator.state.step_count == 0
    assert simulator.history == []
    assert simulator.step_results == []


@pytest.mark.parametrize("bad_m", [0, -1, 5, True])
def test_execution_buckets_validation_leaves_state_untouched(bad_m: Any) -> None:
    inbound, outbound = _consistent_section_5_pair()
    simulator = DiscreteWarehouseSimulator()

    with pytest.raises(ValueError):
        simulator.step_rolling_horizon(
            inbound,
            outbound,
            execution_buckets=bad_m,
            future_demand={"SKU_A": [1, 2], "SKU_B": [1, 2]},
        )

    assert simulator.state.step_count == 0
    assert simulator.history == []
