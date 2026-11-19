"""End-to-end integration tests for RollingHorizonOrchestrator and Phase 1-3 exports."""

from __future__ import annotations

import copy
import sys
from pathlib import Path
from typing import Any

import pytest

import simplified_warehouse_sim as sim
from simplified_warehouse_sim import (
    CONSTRAINT_FLOAT_TOL,
    DEFAULT_OBJECTIVE_TOL,
    CallableSolverAdapter,
    CLISolverAdapter,
    CumulativeSimulationKPIs,
    DeterministicBaselineSolverAdapter,
    DiscreteWarehouseSimulator,
    ExecutedBucketRecord,
    InboundPayload,
    OutboundErrorCode,
    OutboundPayload,
    PreFlightErrorCode,
    PreFlightValidationError,
    RollingHorizonOrchestrator,
    RollingHorizonRunResult,
    RollingStepResult,
    ScheduleVerificationError,
    SimulatorState,
    SingleShotResult,
    SingleShotRunResult,
    SolverExecutionError,
    StaticScheduleSolverAdapter,
    StepPayloadPair,
    enrich_inbound_payload,
    enrich_outbound_payload,
)


def _raw_section_5_1_payload(
    *,
    run_id: str = "BASE",
    strict_deadline_mode: bool = False,
) -> dict[str, Any]:
    """Return canonical Section 5.1 raw Inbound JSON dictionary."""
    return {
        "run_metadata": {
            "run_id": run_id,
            "solver_strategy": "MILP",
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
            "strict_deadline_mode": strict_deadline_mode,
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


def _consistent_compact_section_5_2_payload(
    *,
    run_id: str = "BASE",
) -> dict[str, Any]:
    """Return compact Section 5.2 Outbound JSON dict (omitting derived fields) with valid theta1."""
    return {
        "run_metadata": {
            "run_id": run_id,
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
            "normal_utilization_theta1": {"1": 22.0, "2": 16.0, "3": 16.0, "4": 16.0},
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


def _write_baseline_cli_solver(tmp_path: Path) -> Path:
    """Create a real CLI subprocess solver script reading Inbound JSON from stdin and writing Outbound JSON to stdout."""
    script_path = tmp_path / "mock_cli_solver.py"
    script_path.write_text(
        (
            "import json\n"
            "import sys\n"
            "from simplified_warehouse_sim import DeterministicBaselineSolverAdapter, InboundPayload\n"
            "\n"
            "def main() -> None:\n"
            "    raw_text = sys.stdin.read()\n"
            "    inbound = InboundPayload.model_validate_json(raw_text)\n"
            "    adapter = DeterministicBaselineSolverAdapter(status='OPTIMAL')\n"
            "    outbound = adapter.solve(inbound)\n"
            "    sys.stdout.write(outbound.model_dump_json())\n"
            "    sys.stdout.flush()\n"
            "\n"
            "if __name__ == '__main__':\n"
            "    main()\n"
        ),
        encoding="utf-8",
    )
    return script_path


def test_phase_1_2_and_3_public_exports_complete() -> None:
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
        # Phase 3 (13)
        "DEFAULT_TIMEOUT_GRACE_SECONDS",
        "DEFAULT_ACCEPTED_STATUSES",
        "PreFlightValidationError",
        "SolverExecutionError",
        "SolverAdapter",
        "CLISolverAdapter",
        "StaticScheduleSolverAdapter",
        "CallableSolverAdapter",
        "DeterministicBaselineSolverAdapter",
        "StepPayloadPair",
        "SingleShotRunResult",
        "RollingHorizonRunResult",
        "RollingHorizonOrchestrator",
    }
    assert len(expected_all) == 49
    assert expected_all.issubset(set(sim.__all__))
    assert len(sim.__all__) == len(set(sim.__all__))
    for symbol in expected_all:
        assert hasattr(sim, symbol)


def test_single_shot_orchestration_with_all_adapters(tmp_path: Path) -> None:
    raw_in = _raw_section_5_1_payload(run_id="SINGLE-RUN")
    raw_in_snapshot = copy.deepcopy(raw_in)

    # 1. DeterministicBaselineSolverAdapter
    baseline = DeterministicBaselineSolverAdapter(status="OPTIMAL")
    orch_base = RollingHorizonOrchestrator(baseline)
    assert orch_base.solver is baseline
    assert isinstance(orch_base.simulator, DiscreteWarehouseSimulator)
    assert orch_base.enforce_objective_match is False
    assert orch_base.objective_tolerance == DEFAULT_OBJECTIVE_TOL

    base_res = orch_base.run_single_shot(raw_in)
    assert raw_in == raw_in_snapshot
    assert isinstance(base_res, SingleShotRunResult)
    assert isinstance(base_res.inbound, InboundPayload)
    assert base_res.inbound.items["SKU_A"].layers_per_pallet_lpp == 5
    assert base_res.inbound.items["SKU_B"].pre_replenishment_net_stock_ns_pre["4"] == -60
    assert base_res.preflight.is_valid is True
    assert isinstance(base_res.outbound, OutboundPayload)
    assert isinstance(base_res.simulation, SingleShotResult)
    assert base_res.verification.is_valid is True
    assert len(base_res.trajectory) == 4
    assert base_res.kpis.executed_buckets == 4
    assert base_res.final_state == orch_base.simulator.state
    assert base_res.final_state.step_count == 1

    # 2. StaticScheduleSolverAdapter (compact Section 5.2 without derived fields)
    compact_out = _consistent_compact_section_5_2_payload(run_id="SINGLE-RUN")
    orch_static = RollingHorizonOrchestrator(StaticScheduleSolverAdapter(compact_out))
    static_res = orch_static.run_single_shot(raw_in)
    assert static_res.kpis.total_replenished_cases == 132
    assert static_res.objective.computed_objective_j == pytest.approx(2.75)
    assert static_res.verification.is_valid is True

    # Strict objective match toggle fails cleanly when reported J (1.54) != computed J (2.75)
    orch_static_strict = RollingHorizonOrchestrator(
        StaticScheduleSolverAdapter(compact_out),
        enforce_objective_match=True,
    )
    with pytest.raises(ScheduleVerificationError) as obj_exc:
        orch_static_strict.run_single_shot(raw_in)
    assert OutboundErrorCode.ERR_OBJECTIVE_MISMATCH in obj_exc.value.verification_result.error_codes
    assert orch_static_strict.simulator.state.step_count == 0

    # 3. Real subprocess CLISolverAdapter over stdin/stdout pipes
    cli_script = _write_baseline_cli_solver(tmp_path)
    cli_adapter = CLISolverAdapter([sys.executable, cli_script])
    orch_cli = RollingHorizonOrchestrator(cli_adapter)
    cli_res = orch_cli.run_single_shot(raw_in)
    assert cli_res.verification.is_valid is True
    assert cli_res.trajectory == base_res.trajectory
    assert cli_res.kpis == base_res.kpis
    assert cli_res.objective.computed_objective_j == pytest.approx(
        base_res.objective.computed_objective_j
    )

    # 4. CallableSolverAdapter
    orch_callable = RollingHorizonOrchestrator(
        CallableSolverAdapter(lambda _inb: _consistent_compact_section_5_2_payload(run_id="SINGLE-RUN"))
    )
    callable_res = orch_callable.run_single_shot(raw_in)
    assert callable_res.kpis.total_replenished_cases == 132
    assert callable_res.objective.computed_objective_j == pytest.approx(2.75)


def test_preflight_gate_and_verification_error_isolation() -> None:
    call_counter = {"count": 0}
    baseline = DeterministicBaselineSolverAdapter(status="OPTIMAL")

    def spy_solver(inbound: InboundPayload) -> OutboundPayload:
        call_counter["count"] += 1
        return baseline.solve(inbound)

    orch = RollingHorizonOrchestrator(CallableSolverAdapter(spy_solver))

    # 1. Pre-flight Check 1 failure (CPP % CPL != 0) on step 1 never invokes solver
    bad_cpp_in = _raw_section_5_1_payload()
    bad_cpp_in["items"]["SKU_A"]["cases_per_pallet_cpp"] = 41
    with pytest.raises(PreFlightValidationError) as pf_exc:
        orch.run_single_shot(bad_cpp_in)
    assert pf_exc.value.step_index == 1
    assert PreFlightErrorCode.ERR_LAYER_DIVISIBILITY in pf_exc.value.preflight_result.error_codes
    assert call_counter["count"] == 0
    assert orch.simulator.state.step_count == 0

    # 2. Pre-flight Check 5 failure (strict_deadline_mode=True) on step 1 never invokes solver
    bad_deadline_in = _raw_section_5_1_payload(strict_deadline_mode=True)
    bad_deadline_in["items"]["SKU_A"]["pio_demand_o"]["1"] = 500
    with pytest.raises(PreFlightValidationError) as pf_deadline_exc:
        orch.run_single_shot(bad_deadline_in)
    assert pf_deadline_exc.value.step_index == 1
    assert (
        PreFlightErrorCode.ERR_STRICT_DEADLINE_INFEASIBLE
        in pf_deadline_exc.value.preflight_result.error_codes
    )
    assert call_counter["count"] == 0

    # 3. 2-step rolling run: step 1 succeeds, step 2 next_inbound fails Check 5 before calling solver again
    call_counter["count"] = 0
    feasible_strict_in = _raw_section_5_1_payload(
        run_id="STRICT-ROLL",
        strict_deadline_mode=True,
    )
    with pytest.raises(PreFlightValidationError) as step2_pf_exc:
        orch.run_rolling_horizon(
            feasible_strict_in,
            execution_buckets=2,
            num_steps=2,
            future_demand={"SKU_A": [500, 10], "SKU_B": [6, 8]},
        )
    assert step2_pf_exc.value.step_index == 2
    assert step2_pf_exc.value.run_id == "STRICT-ROLL-step-2"
    assert (
        PreFlightErrorCode.ERR_STRICT_DEADLINE_INFEASIBLE
        in step2_pf_exc.value.preflight_result.error_codes
    )
    assert call_counter["count"] == 1
    assert orch.simulator.state.step_count == 1
    assert len(orch.simulator.history) == 2

    # 4. Step 2 ScheduleVerificationError leaves step 1 committed state intact
    step_calls = {"count": 0}

    def bad_step2_solver(inbound: InboundPayload) -> OutboundPayload:
        step_calls["count"] += 1
        out = baseline.solve(inbound)
        if step_calls["count"] == 2:
            raw_bad = out.model_dump()
            raw_bad["station_schedule"]["min_active_stations"] = 0
            raw_bad["station_schedule"]["max_active_stations"] = 0
            raw_bad["station_schedule"]["active_stations_z"] = {
                "1": 0,
                "2": 0,
                "3": 0,
                "4": 0,
            }
            return OutboundPayload.model_validate(raw_bad)
        return out

    orch_bad_sched = RollingHorizonOrchestrator(CallableSolverAdapter(bad_step2_solver))
    with pytest.raises(ScheduleVerificationError) as sched_exc:
        orch_bad_sched.run_rolling_horizon(
            _raw_section_5_1_payload(run_id="ROLL-ERR"),
            execution_buckets=2,
            num_steps=2,
            future_demand={"SKU_A": [10, 12], "SKU_B": [6, 8]},
        )
    assert OutboundErrorCode.ERR_STATION_CAPACITY in sched_exc.value.verification_result.error_codes
    assert orch_bad_sched.simulator.state.step_count == 1
    assert len(orch_bad_sched.simulator.history) == 2


def test_multistep_rolling_horizon_demand_shapes_partial_tail_and_cli_parity(
    tmp_path: Path,
) -> None:
    raw_in = _raw_section_5_1_payload(run_id="BASE")
    global_demand_dict = {
        "SKU_A": {"1": 8, "2": 24, "3": 16, "4": 24, "5": 10, "6": 12, "7": 14, "8": 8},
        "SKU_B": {"1": 12, "2": 18, "3": 24, "4": 18, "5": 6, "6": 8, "7": 12, "8": 10},
    }
    global_demand_lists = {
        "SKU_A": [8, 24, 16, 24, 10, 12, 14, 8],
        "SKU_B": [12, 18, 24, 18, 6, 8, 12, 10],
    }
    per_step_future_demand = [
        {"SKU_A": [10, 12], "SKU_B": [6, 8]},
        {"SKU_A": [14, 8], "SKU_B": [12, 10]},
    ]

    orch_base = RollingHorizonOrchestrator(DeterministicBaselineSolverAdapter(status="OPTIMAL"))

    res_dict = orch_base.run_rolling_horizon(
        raw_in,
        execution_buckets=2,
        num_steps=3,
        future_demand=global_demand_dict,
    )
    res_list = orch_base.run_rolling_horizon(
        raw_in,
        execution_buckets=2,
        num_steps=3,
        future_demand=global_demand_lists,
    )
    res_seq = orch_base.run_rolling_horizon(
        raw_in,
        execution_buckets=2,
        num_steps=3,
        future_demand=per_step_future_demand,
    )

    for res in (res_dict, res_list, res_seq):
        assert isinstance(res, RollingHorizonRunResult)
        assert res.total_steps == 3
        assert res.total_executed_buckets == 6
        assert len(res.steps) == 3
        assert len(res.payload_pairs) == 3
        assert all(isinstance(p, StepPayloadPair) for p in res.payload_pairs)
        assert all(isinstance(s, RollingStepResult) for s in res.steps)
        assert all(isinstance(r, ExecutedBucketRecord) for r in res.trajectory)
        assert len(res.trajectory) == 6
        assert [r.global_bucket for r in res.trajectory] == [1, 2, 3, 4, 5, 6]
        assert [r.local_bucket for r in res.trajectory] == [1, 2, 1, 2, 1, 2]
        assert [r.step_index for r in res.trajectory] == [1, 1, 2, 2, 3, 3]
        assert [p.inbound.run_metadata.run_id for p in res.payload_pairs] == [
            "BASE",
            "BASE-step-2",
            "BASE-step-3",
        ]
        assert [r.run_id for r in res.trajectory] == [
            "BASE",
            "BASE",
            "BASE-step-2",
            "BASE-step-2",
            "BASE-step-3",
            "BASE-step-3",
        ]
        # Final step stops cleanly without fabricating step 4 inbound
        assert res.steps[-1].next_inbound is None

        # Convenience properties exist and are excluded from model_dump()
        assert len(res.inbound_payloads) == 3
        assert len(res.outbound_payloads) == 3
        dumped = res.model_dump()
        assert "inbound_payloads" not in dumped
        assert "outbound_payloads" not in dumped

        # Global mass conservation across all 6 executed buckets
        for sku_id, item in raw_in["items"].items():
            i0 = item["initial_inventory_i0"]
            total_rep = sum(
                rec.item_states[sku_id].replenished_cases_r for rec in res.trajectory
            )
            total_dem = sum(global_demand_lists[sku_id][:6])
            final_inv = res.kpis.final_on_hand_inventory[sku_id]
            final_blk = res.kpis.final_backlog[sku_id]
            assert i0 + total_rep - total_dem == final_inv - final_blk

    # All three demand input shapes yield identical trajectories and KPIs
    assert res_list.trajectory == res_dict.trajectory
    assert res_list.kpis == res_dict.kpis
    assert res_seq.trajectory == res_dict.trajectory
    assert res_seq.kpis == res_dict.kpis

    # Partial tail test: total_buckets=5 with execution_buckets=2 -> step sizes [2, 2, 1]
    res_partial = orch_base.run_rolling_horizon(
        raw_in,
        execution_buckets=2,
        total_buckets=5,
        future_demand=global_demand_lists,
    )
    assert res_partial.total_steps == 3
    assert res_partial.total_executed_buckets == 5
    assert [s.execution_buckets for s in res_partial.steps] == [2, 2, 1]
    assert [r.global_bucket for r in res_partial.trajectory] == [1, 2, 3, 4, 5]
    assert [r.step_index for r in res_partial.trajectory] == [1, 1, 2, 2, 3]
    for sku_id, item in raw_in["items"].items():
        i0 = item["initial_inventory_i0"]
        total_rep = sum(
            rec.item_states[sku_id].replenished_cases_r for rec in res_partial.trajectory
        )
        total_dem = sum(global_demand_lists[sku_id][:5])
        final_inv = res_partial.kpis.final_on_hand_inventory[sku_id]
        final_blk = res_partial.kpis.final_backlog[sku_id]
        assert i0 + total_rep - total_dem == final_inv - final_blk

    # Real subprocess CLISolverAdapter rolling-horizon parity check
    cli_script = _write_baseline_cli_solver(tmp_path)
    orch_cli = RollingHorizonOrchestrator(CLISolverAdapter([sys.executable, cli_script]))
    res_cli = orch_cli.run_rolling_horizon(
        raw_in,
        execution_buckets=2,
        num_steps=3,
        future_demand=global_demand_lists,
    )
    assert res_cli.trajectory == res_dict.trajectory
    assert res_cli.kpis == res_dict.kpis
    assert res_cli.final_state == res_dict.final_state


def test_rolling_horizon_backlog_carry_over_and_zero_padding_variants() -> None:
    raw_in = _raw_section_5_1_payload(run_id="BACKLOG-RUN")

    # Step 1 creates Delta_{B,2} = 6.0 (I_{B,2} = 0.0), Step 2 solves with baseline solver.
    step1_backlog_out = _consistent_compact_section_5_2_payload(run_id="BACKLOG-RUN")
    step1_backlog_out["item_schedules"]["SKU_B"] = {
        "completed_layers_n": {"1": 1, "2": 1, "3": 5, "4": 3},
        "replenished_cases_r": {"1": 6, "2": 6, "3": 30, "4": 18},
        "full_pallets_p_full": {"1": 0, "2": 0, "3": 0, "4": 0},
        "partial_pallets_p_part": {"1": 1, "2": 1, "3": 1, "4": 1},
        "partial_pallet_layers_n_part": {"1": 1, "2": 1, "3": 5, "4": 3},
        "effective_workload_w": {"1": 1.0, "2": 1.0, "3": 5.0, "4": 3.0},
        "on_hand_inventory_i": {"1": 6.0, "2": 0.0, "3": 0.0, "4": 0.0},
        "backlog_delta": {"1": 0.0, "2": 6.0, "3": 0.0, "4": 0.0},
    }
    baseline = DeterministicBaselineSolverAdapter(status="OPTIMAL")

    def backlog_then_baseline(inbound: InboundPayload) -> OutboundPayload:
        if inbound.run_metadata.run_id == "BACKLOG-RUN":
            return enrich_outbound_payload(step1_backlog_out)
        return baseline.solve(inbound)

    orch = RollingHorizonOrchestrator(CallableSolverAdapter(backlog_then_baseline))
    res = orch.run_rolling_horizon(
        raw_in,
        execution_buckets=2,
        num_steps=2,
        future_demand=[{"SKU_A": [10, 12], "SKU_B": [5, 7]}],
    )
    assert res.total_steps == 2
    assert res.total_executed_buckets == 4
    # ADR-V4-09: O_{B,3}^{global} (24) + carried Delta_{B,2} (6) = 30
    step2_inbound = res.payload_pairs[1].inbound
    assert step2_inbound.items["SKU_B"].initial_inventory_i0 == 0
    assert step2_inbound.items["SKU_B"].pio_demand_o["1"] == 30
    assert step2_inbound.items["SKU_B"].pio_demand_o == {
        "1": 30,
        "2": 18,
        "3": 5,
        "4": 7,
    }
    assert res.kpis.total_backlog_case_buckets >= 6.0

    # zero_pad_future_demand=True with future_demand=None and full per-step sequence
    orch_base = RollingHorizonOrchestrator(baseline)
    res_padded = orch_base.run_rolling_horizon(
        raw_in,
        execution_buckets=2,
        num_steps=2,
        future_demand=None,
        zero_pad_future_demand=True,
    )
    assert res_padded.steps[0].next_inbound is not None
    assert res_padded.steps[1].next_inbound is not None
    assert res_padded.payload_pairs[1].inbound.items["SKU_A"].pio_demand_o == {
        "1": 16,
        "2": 24,
        "3": 0,
        "4": 0,
    }

    # Global array with zero_pad_future_demand=True pads buckets beyond array end with 0
    res_padded_global = orch_base.run_rolling_horizon(
        raw_in,
        execution_buckets=2,
        num_steps=3,
        future_demand={
            "SKU_A": [8, 24, 16, 24, 10, 12],
            "SKU_B": [12, 18, 24, 18, 6, 8],
        },
        zero_pad_future_demand=True,
    )
    assert res_padded_global.payload_pairs[2].inbound.items["SKU_A"].pio_demand_o == {
        "1": 10,
        "2": 12,
        "3": 0,
        "4": 0,
    }
    assert res_padded_global.steps[-1].next_inbound is not None

    # Full-horizon single rolling step (M == T_max) with future_demand=None produces next_inbound=None
    res_single_roll = orch_base.run_rolling_horizon(
        raw_in,
        execution_buckets=4,
        num_steps=1,
        future_demand=None,
    )
    assert res_single_roll.total_executed_buckets == 4
    assert res_single_roll.steps[0].next_inbound is None

    # Per-step future_demand list of length == num_steps keeps final next_inbound
    res_full_seq = orch_base.run_rolling_horizon(
        raw_in,
        execution_buckets=2,
        num_steps=2,
        future_demand=[
            {"SKU_A": [10, 12], "SKU_B": [6, 8]},
            {"SKU_A": [4, 6], "SKU_B": [2, 4]},
        ],
    )
    assert res_full_seq.steps[-1].next_inbound is not None
    assert res_full_seq.steps[-1].next_inbound.items["SKU_A"].pio_demand_o["3"] == 4


def test_orchestrator_validation_and_malformed_future_demand_guards() -> None:
    baseline = DeterministicBaselineSolverAdapter()
    with pytest.raises(TypeError):
        RollingHorizonOrchestrator("not-a-solver")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        RollingHorizonOrchestrator(baseline, simulator="not-a-sim")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        RollingHorizonOrchestrator(baseline, enforce_objective_match="yes")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        RollingHorizonOrchestrator(baseline, objective_tolerance=-1e-4)

    orch = RollingHorizonOrchestrator(baseline)
    raw_in = _raw_section_5_1_payload()

    # Invalid step/horizon counts
    with pytest.raises(ValueError):
        orch.run_rolling_horizon(raw_in, execution_buckets=2)
    with pytest.raises(ValueError):
        orch.run_rolling_horizon(raw_in, execution_buckets=2, num_steps=2, total_buckets=4)
    with pytest.raises(ValueError):
        orch.run_rolling_horizon(raw_in, execution_buckets=0, num_steps=1)
    with pytest.raises(ValueError):
        orch.run_rolling_horizon(raw_in, execution_buckets=5, num_steps=1)
    with pytest.raises(ValueError):
        orch.run_rolling_horizon(raw_in, execution_buckets=True, num_steps=1)
    with pytest.raises(ValueError):
        orch.run_rolling_horizon(raw_in, execution_buckets=2, num_steps=0)
    with pytest.raises(ValueError):
        orch.run_rolling_horizon(raw_in, execution_buckets=2, total_buckets=True)

    # Multi-step without future_demand and without zero_pad_future_demand
    with pytest.raises(ValueError):
        orch.run_rolling_horizon(raw_in, execution_buckets=2, num_steps=2, future_demand=None)

    # Wrong per-step sequence length or non-Mapping elements
    with pytest.raises(ValueError):
        orch.run_rolling_horizon(
            raw_in,
            execution_buckets=2,
            num_steps=3,
            future_demand=[{"SKU_A": [10, 12], "SKU_B": [6, 8]}],
        )
    with pytest.raises(ValueError):
        orch.run_rolling_horizon(
            raw_in,
            execution_buckets=2,
            num_steps=2,
            future_demand=["invalid"],  # type: ignore[list-item]
        )

    # idx == 0 with explicit malformed future_demand is NOT bypassed even for 1 step
    with pytest.raises(ValueError):
        orch.run_rolling_horizon(
            raw_in,
            execution_buckets=2,
            num_steps=1,
            future_demand={"SKU_A": [10, 12]},  # missing SKU_B
        )
    with pytest.raises(ValueError):
        orch.run_rolling_horizon(
            raw_in,
            execution_buckets=4,
            num_steps=1,
            future_demand={"SKU_A": {"2": 10}, "SKU_B": {"2": 8}},
        )

    # SolverExecutionError from CLI subprocess propagates cleanly
    orch_bad_cli = RollingHorizonOrchestrator(
        CLISolverAdapter([sys.executable, "-c", "import sys; sys.exit(2)"])
    )
    with pytest.raises(SolverExecutionError):
        orch_bad_cli.run_single_shot(raw_in)
