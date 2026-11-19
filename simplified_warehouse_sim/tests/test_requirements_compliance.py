"""Comprehensive requirements traceability & compliance suite.

Traces and verifies every numbered requirement across Sections 1, 2.1-2.6, 3.1-3.4,
4.1-4.5, and 5.1-5.2 of ``warehouse_solver_interface_requirements.md`` as well as
Phase 4 YAML-only scenario loading and CLI exit-code/JSON contracts (ADR-V4-01..15).
"""

from __future__ import annotations

import copy
import json
import math
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from simplified_warehouse_sim import (
    CONSTRAINT_FLOAT_TOL,
    EXIT_CONFIG_OR_USAGE_ERROR,
    EXIT_PREFLIGHT_ERROR,
    EXIT_SOLVER_ERROR,
    EXIT_SUCCESS,
    EXIT_VERIFICATION_ERROR,
    CLISolverAdapter,
    DeterministicBaselineSolverAdapter,
    HorizonConfig,
    InboundItemData,
    InboundPayload,
    InboundRunMetadata,
    OutboundErrorCode,
    OutboundItemSchedule,
    OutboundPayload,
    OutboundRunMetadata,
    PreFlightErrorCode,
    PreFlightValidationError,
    ReserveUtilization,
    RollingHorizonOrchestrator,
    RollingHorizonRunResult,
    ScenarioConfigError,
    SingleShotRunResult,
    SolverExecutionError,
    SolverPolicyConfig,
    StationSchedule,
    WarehouseConfig,
    enrich_and_validate_inbound,
    enrich_inbound_payload,
    enrich_outbound_payload,
    evaluate_objective_j,
    load_scenario_file,
    precompute_item_demand_and_net_stock,
    validate_inbound_preflight,
    verify_outbound_schedule,
)

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
SCENARIOS_DIR = PACKAGE_ROOT / "scenarios"
CONSOLE_SCRIPT = Path(sys.executable).parent / "simplified-warehouse-sim"


# ---------------------------------------------------------------------------
# Local Canonical Payload Builders
# ---------------------------------------------------------------------------


def _raw_section_5_1_inbound(*, strict_deadline_mode: bool = False) -> dict[str, Any]:
    """Return canonical raw Section 5.1 Inbound JSON dictionary (omits derived fields)."""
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


def _literal_section_5_2_outbound() -> dict[str, Any]:
    """Return literal Section 5.2 Outbound JSON payload (compact, with 24/18/18 theta1)."""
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


def _corrected_section_5_2_outbound() -> dict[str, Any]:
    """Return Section 5.2 Outbound JSON with physically consistent theta1 = [22, 16, 16, 16]."""
    outbound = _literal_section_5_2_outbound()
    outbound["reserve_utilization"]["normal_utilization_theta1"] = {
        "1": 22.0,
        "2": 16.0,
        "3": 16.0,
        "4": 16.0,
    }
    return outbound


def _single_sku_inbound(
    *,
    run_id: str = "COMP-SINGLE-001",
    t_max: int = 2,
    t_bucket: float = 10.0,
    total_capacity_s: int = 100,
    safety_limit_s_lim: int = 60,
    max_stations_a: int = 2,
    z_delta: int = 1,
    weights: list[float] | None = None,
    alpha_1: float = 0.1,
    alpha_2: float = 5.0,
    strict_deadline_mode: bool = False,
    layer_proc_time_l: float = 5.0,
    k_max: int = 2,
    cpp: int = 20,
    cpl: int = 10,
    i0: int = 0,
    demand: dict[str, int] | None = None,
) -> InboundPayload:
    """Build an enriched single-SKU InboundPayload for focused constraint checks."""
    pio = demand if demand is not None else {str(t): 10 for t in range(1, t_max + 1)}
    raw = {
        "run_metadata": {
            "run_id": run_id,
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
            "max_station_spread_z_delta": z_delta,
        },
        "policy": {
            "objective_weights": weights if weights is not None else [0.1, 0.5, 0.2, 0.2],
            "alpha_1_normal_penalty": alpha_1,
            "alpha_2_safety_penalty": alpha_2,
            "strict_deadline_mode": strict_deadline_mode,
        },
        "items": {
            "SKU_1": {
                "layer_proc_time_l": layer_proc_time_l,
                "max_pallets_per_bucket_k": k_max,
                "cases_per_pallet_cpp": cpp,
                "cases_per_layer_cpl": cpl,
                "initial_inventory_i0": i0,
                "pio_demand_o": pio,
            }
        },
    }
    return enrich_inbound_payload(raw)


def _run_cli(
    args: list[str],
    *,
    use_console_script: bool = True,
    stdin_text: str | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run ``simplified-warehouse-sim`` or ``python -m simplified_warehouse_sim``."""
    cmd = (
        [str(CONSOLE_SCRIPT), *args]
        if use_console_script
        else [sys.executable, "-m", "simplified_warehouse_sim", *args]
    )
    return subprocess.run(
        cmd,
        input=stdin_text,
        text=True,
        capture_output=True,
        check=False,
    )


# ---------------------------------------------------------------------------
# Section 1: System Overview & Rolling-Horizon Execution Architecture
# ---------------------------------------------------------------------------


def test_sec1_four_step_data_flow_single_shot_and_cli_parity() -> None:
    """Section 1: Full 4-step pipeline passes single-shot via live CLI subprocess & matches in-process solver."""
    assert CONSOLE_SCRIPT.exists(), f"Missing console script: {CONSOLE_SCRIPT}"

    raw_inbound = _raw_section_5_1_inbound()
    cli_solver = CLISolverAdapter([str(CONSOLE_SCRIPT), "baseline-optimizer"])
    inproc_solver = DeterministicBaselineSolverAdapter()

    cli_orch = RollingHorizonOrchestrator(cli_solver, enforce_objective_match=True)
    inproc_orch = RollingHorizonOrchestrator(inproc_solver, enforce_objective_match=True)

    cli_res = cli_orch.run_single_shot(raw_inbound)
    inproc_res = inproc_orch.run_single_shot(raw_inbound)

    assert isinstance(cli_res, SingleShotRunResult)
    assert cli_res.preflight.is_valid is True
    assert cli_res.verification.is_valid is True
    assert cli_res.objective.objective_matches is True
    assert len(cli_res.trajectory) == 4

    # Subprocess stdin/stdout baseline-optimizer matches in-process adapter deterministically.
    assert cli_res.outbound.station_schedule == inproc_res.outbound.station_schedule
    assert cli_res.outbound.reserve_utilization == inproc_res.outbound.reserve_utilization
    assert cli_res.outbound.item_schedules == inproc_res.outbound.item_schedules
    assert cli_res.objective.computed_objective_j == pytest.approx(
        inproc_res.objective.computed_objective_j, abs=1e-9
    )
    assert cli_res.kpis == inproc_res.kpis

    # Global mass conservation per SKU: I_{i,0} + sum_t R_{i,t} - sum_t O_{i,t} == I_{i,T} - Delta_{i,T}
    for sku_id, item in cli_res.inbound.items.items():
        i0 = item.initial_inventory_i0
        total_r = sum(rec.item_states[sku_id].replenished_cases_r for rec in cli_res.trajectory)
        total_o = sum(rec.item_states[sku_id].demand_o for rec in cli_res.trajectory)
        i_final = cli_res.final_state.current_inventory[sku_id]
        delta_final = cli_res.final_state.carried_backlog[sku_id]
        assert i0 + total_r - total_o == i_final - delta_final


def test_sec1_rolling_horizon_live_cli_subprocess_and_mass_conservation() -> None:
    """Section 1: Multi-step rolling-horizon live CLI subprocess run preserves state carry-over and mass conservation."""
    scenario = load_scenario_file(SCENARIOS_DIR / "rolling_horizon_example.yaml")
    assert scenario.rolling_horizon is not None
    rh_cfg = scenario.rolling_horizon

    cli_solver = CLISolverAdapter([str(CONSOLE_SCRIPT), "baseline-optimizer"])
    inproc_solver = DeterministicBaselineSolverAdapter()

    cli_orch = RollingHorizonOrchestrator(cli_solver, enforce_objective_match=True)
    inproc_orch = RollingHorizonOrchestrator(inproc_solver, enforce_objective_match=True)

    cli_res = cli_orch.run_rolling_horizon(
        scenario.inbound,
        execution_buckets=rh_cfg.execution_buckets,
        num_steps=rh_cfg.num_steps,
        future_demand=rh_cfg.future_demand,
        zero_pad_future_demand=rh_cfg.zero_pad_future_demand,
    )
    inproc_res = inproc_orch.run_rolling_horizon(
        scenario.inbound,
        execution_buckets=rh_cfg.execution_buckets,
        num_steps=rh_cfg.num_steps,
        future_demand=rh_cfg.future_demand,
        zero_pad_future_demand=rh_cfg.zero_pad_future_demand,
    )

    assert isinstance(cli_res, RollingHorizonRunResult)
    assert cli_res.total_steps == 3
    assert cli_res.total_executed_buckets == 6
    assert len(cli_res.payload_pairs) == 3

    for idx, pair in enumerate(cli_res.payload_pairs):
        assert pair.preflight.is_valid is True
        assert "SKU_SINGLE_LAYER" in pair.preflight.partial_pallet_zero_fixing
        assert pair.outbound.station_schedule == inproc_res.payload_pairs[idx].outbound.station_schedule
        assert pair.outbound.item_schedules == inproc_res.payload_pairs[idx].outbound.item_schedules

        step = cli_res.steps[idx]
        assert step.verification.is_valid is True
        if idx < cli_res.total_steps - 1:
            next_inbound = cli_res.payload_pairs[idx + 1].inbound
            for sku_id in scenario.inbound.items:
                last_state = step.executed_trajectory[-1].item_states[sku_id]
                assert next_inbound.items[sku_id].initial_inventory_i0 == round(
                    last_state.on_hand_inventory_i
                )
                global_bucket_next = (idx + 1) * rh_cfg.execution_buckets + 1
                expected_base_o1 = rh_cfg.future_demand[sku_id][global_bucket_next - 1]  # type: ignore[index]
                assert next_inbound.items[sku_id].pio_demand_o["1"] == (
                    expected_base_o1 + round(last_state.backlog_delta)
                )

    assert cli_res.kpis == inproc_res.kpis
    assert cli_res.final_state == inproc_res.final_state

    # Global Sequence[int] future_demand (len > t_max) is indexed 1..N across global buckets.
    assert isinstance(rh_cfg.future_demand, dict)
    for sku_id, item in scenario.inbound.items.items():
        init_o = [item.pio_demand_o["1"], item.pio_demand_o["2"]]
        ext_future = list(rh_cfg.future_demand[sku_id][2:6])  # type: ignore[index]
        global_demand = sum(init_o) + sum(ext_future)
        total_r = sum(rec.item_states[sku_id].replenished_cases_r for rec in cli_res.trajectory)
        i_final = cli_res.final_state.current_inventory[sku_id]
        delta_final = cli_res.final_state.carried_backlog[sku_id]
        assert item.initial_inventory_i0 + total_r - global_demand == i_final - delta_final


# ---------------------------------------------------------------------------
# Section 2: Inbound Interface Requirements (Sections 2.1 - 2.6)
# ---------------------------------------------------------------------------


def test_sec2_1_sets_and_horizon_definition() -> None:
    """Section 2.1: Enforce non-empty items, positive int t_max, positive float t_bucket_duration, and '1'..'T_max' keys."""
    valid = _raw_section_5_1_inbound()
    enriched = enrich_inbound_payload(valid)
    assert list(enriched.items.keys()) == ["SKU_A", "SKU_B"]
    assert enriched.horizon.t_max == 4
    assert enriched.horizon.t_bucket_duration == 15.0

    # Empty items rejected
    bad_items = copy.deepcopy(valid)
    bad_items["items"] = {}
    with pytest.raises(ValidationError):
        enrich_inbound_payload(bad_items)

    # Non-positive / non-int / bool t_max rejected
    for bad_t_max in (0, -2, 4.0, True):
        with pytest.raises(ValidationError):
            HorizonConfig(t_max=bad_t_max, t_bucket_duration=15.0)  # type: ignore[arg-type]

    # Non-positive / non-finite / bool t_bucket_duration rejected
    for bad_dur in (0.0, -5.0, float("nan"), float("inf"), True):
        with pytest.raises(ValidationError):
            HorizonConfig(t_max=4, t_bucket_duration=bad_dur)  # type: ignore[arg-type]

    # Bucket key continuity & string type enforced
    bad_keys = copy.deepcopy(valid)
    bad_keys["items"]["SKU_A"]["pio_demand_o"] = {"0": 8, "1": 8, "2": 24, "3": 16}
    with pytest.raises(ValidationError):
        enrich_inbound_payload(bad_keys)

    int_keys = enrich_inbound_payload(valid).model_dump()
    int_keys["items"]["SKU_A"]["pio_demand_o"] = {1: 8, 2: 24, 3: 16, 4: 24}  # type: ignore[dict-item]
    with pytest.raises(ValidationError):
        InboundPayload.model_validate(int_keys)


def test_sec2_2_static_infrastructure_and_capacity_parameters() -> None:
    """Section 2.2: Enforce total_capacity_s, safety_limit_s_lim, max_stations_a, and 0 <= Z_delta <= A."""
    cfg_zero = WarehouseConfig(
        total_capacity_s=150,
        safety_limit_s_lim=100,
        max_stations_a=4,
        max_station_spread_z_delta=0,
    )
    cfg_max = WarehouseConfig(
        total_capacity_s=150,
        safety_limit_s_lim=100,
        max_stations_a=4,
        max_station_spread_z_delta=4,
    )
    assert cfg_zero.max_station_spread_z_delta == 0
    assert cfg_max.max_station_spread_z_delta == 4

    with pytest.raises(ValidationError):
        WarehouseConfig(
            total_capacity_s=0,
            safety_limit_s_lim=0,
            max_stations_a=4,
            max_station_spread_z_delta=1,
        )
    with pytest.raises(ValidationError):
        WarehouseConfig(
            total_capacity_s=150,
            safety_limit_s_lim=100,
            max_stations_a=0,
            max_station_spread_z_delta=0,
        )
    with pytest.raises(ValidationError):
        WarehouseConfig(
            total_capacity_s=150,
            safety_limit_s_lim=100,
            max_stations_a=4,
            max_station_spread_z_delta=5,
        )
    with pytest.raises(ValidationError):
        WarehouseConfig(
            total_capacity_s=150,
            safety_limit_s_lim=100,
            max_stations_a=4,
            max_station_spread_z_delta=-1,
        )


def test_sec2_3_sku_packaging_and_processing_master_data() -> None:
    """Section 2.3: Enforce L_i > 0, CPP_i > 0, CPL_i > 0, and LPP_i == CPP_i / CPL_i >= 1."""
    enriched = enrich_inbound_payload(_raw_section_5_1_inbound())
    assert enriched.items["SKU_A"].layers_per_pallet_lpp == 5
    assert enriched.items["SKU_B"].layers_per_pallet_lpp == 6

    # Non-positive L_i, CPP_i, CPL_i rejected at schema level
    for field_name, bad_val in (
        ("layer_proc_time_l", 0.0),
        ("layer_proc_time_l", -1.5),
        ("cases_per_pallet_cpp", 0),
        ("cases_per_layer_cpl", 0),
    ):
        raw = _raw_section_5_1_inbound()
        raw["items"]["SKU_A"][field_name] = bad_val
        with pytest.raises(ValidationError):
            enrich_inbound_payload(raw)

    # Explicit LPP mismatch when divisible is rejected by schema
    mismatched_lpp = enrich_inbound_payload(_raw_section_5_1_inbound()).model_dump()
    mismatched_lpp["items"]["SKU_A"]["layers_per_pallet_lpp"] = 4
    with pytest.raises(ValidationError):
        InboundPayload.model_validate(mismatched_lpp)


def test_sec2_4_dynamic_operational_state_and_demand_parameters() -> None:
    """Section 2.4: Enforce I_{i,0} >= 0, O_{i,t} >= 0, and K_i >= 0 (including K_i = 0)."""
    zero_k = _single_sku_inbound(k_max=0, i0=20, demand={"1": 10, "2": 10})
    assert zero_k.items["SKU_1"].max_pallets_per_bucket_k == 0

    for field_name, bad_val in (
        ("initial_inventory_i0", -1),
        ("max_pallets_per_bucket_k", -1),
        ("pio_demand_o", {"1": -1, "2": 5}),
    ):
        raw = _raw_section_5_1_inbound()
        if field_name == "pio_demand_o":
            raw["items"]["SKU_A"]["pio_demand_o"] = {"1": -1, "2": 24, "3": 16, "4": 24}
        else:
            raw["items"]["SKU_A"][field_name] = bad_val
        with pytest.raises(ValidationError):
            enrich_inbound_payload(raw)


def test_sec2_5_precomputed_co_and_ns_pre_exact_section_5_1() -> None:
    """Section 2.5: Verify exact CO_{i,t} and NS_{i,t}^{pre} formulas against Section 5.1 SKU_A & SKU_B."""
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

    enriched = enrich_inbound_payload(_raw_section_5_1_inbound())
    assert enriched.items["SKU_A"].cumulative_demand_co == co_a
    assert enriched.items["SKU_A"].pre_replenishment_net_stock_ns_pre == ns_pre_a
    assert enriched.items["SKU_B"].cumulative_demand_co == co_b
    assert enriched.items["SKU_B"].pre_replenishment_net_stock_ns_pre == ns_pre_b

    # Mismatched explicit derived fields cannot be masked
    bad_co = enriched.model_dump()
    bad_co["items"]["SKU_A"]["cumulative_demand_co"]["4"] = 999
    with pytest.raises(ValidationError):
        InboundPayload.model_validate(bad_co)


def test_sec2_6_solver_policy_and_objective_weights() -> None:
    """Section 2.6: Enforce 4-element objective_weights, finite alpha_1/alpha_2, and boolean strict_deadline_mode."""
    policy = SolverPolicyConfig(
        objective_weights=[0.05, 0.65, 0.15, 0.15],
        alpha_1_normal_penalty=0.1,
        alpha_2_safety_penalty=5.0,
        strict_deadline_mode=False,
    )
    assert len(policy.objective_weights) == 4
    assert policy.strict_deadline_mode is False

    with pytest.raises(ValidationError):
        SolverPolicyConfig(
            objective_weights=[0.5, 0.5, 0.0],
            alpha_1_normal_penalty=0.1,
            alpha_2_safety_penalty=5.0,
            strict_deadline_mode=False,
        )
    with pytest.raises(ValidationError):
        SolverPolicyConfig(
            objective_weights=[0.05, 0.65, 0.15, 0.15],
            alpha_1_normal_penalty=float("nan"),
            alpha_2_safety_penalty=5.0,
            strict_deadline_mode=False,
        )


# ---------------------------------------------------------------------------
# Section 3: Outbound Interface Requirements (Sections 3.1 - 3.4 & J)
# ---------------------------------------------------------------------------


def test_sec3_1_station_control_bounds_spread_and_capacity() -> None:
    """Section 3.1 & ADR-V4-08: Verify Z_t in {0..A}, min/max consistency, Z_max-Z_min <= Z_delta, and sum L_i W_{i,t} <= T_bucket Z_t."""
    inbound = _single_sku_inbound(
        t_max=2,
        t_bucket=10.0,
        max_stations_a=2,
        z_delta=1,
        layer_proc_time_l=5.0,
        k_max=2,
        cpp=20,
        cpl=10,
        i0=0,
        demand={"1": 10, "2": 10},
    )
    valid_outbound = enrich_outbound_payload(
        {
            "run_metadata": {
                "run_id": inbound.run_metadata.run_id,
                "status": "OPTIMAL",
                "objective_value_j": 0.0,
                "solve_time_seconds": 0.01,
            },
            "station_schedule": {
                "min_active_stations": 1,
                "max_active_stations": 1,
                "active_stations_z": {"1": 1, "2": 1},
            },
            "reserve_utilization": {
                "normal_utilization_theta1": {"1": 0.0, "2": 0.0},
                "excess_utilization_theta2": {"1": 0.0, "2": 0.0},
            },
            "item_schedules": {
                "SKU_1": {
                    "completed_layers_n": {"1": 1, "2": 1},
                    "replenished_cases_r": {"1": 10, "2": 10},
                    "full_pallets_p_full": {"1": 0, "2": 0},
                    "partial_pallets_p_part": {"1": 1, "2": 1},
                    "partial_pallet_layers_n_part": {"1": 1, "2": 1},
                    "effective_workload_w": {"1": 1.0, "2": 1.0},
                    "on_hand_inventory_i": {"1": 0.0, "2": 0.0},
                    "backlog_delta": {"1": 0.0, "2": 0.0},
                }
            },
        }
    )
    assert verify_outbound_schedule(inbound, valid_outbound).is_valid is True

    # Violation 1: Z_t > A -> ERR_STATION_BOUNDS
    bad_bounds = valid_outbound.model_copy(deep=True)
    bad_bounds.station_schedule = StationSchedule(
        min_active_stations=1,
        max_active_stations=3,
        active_stations_z={"1": 1, "2": 3},
    )
    res_bounds = verify_outbound_schedule(inbound, bad_bounds)
    assert res_bounds.is_valid is False
    assert OutboundErrorCode.ERR_STATION_BOUNDS in res_bounds.error_codes
    assert OutboundErrorCode.ERR_STATION_SPREAD in res_bounds.error_codes

    # Violation 2: Z_max - Z_min > Z_delta -> ERR_STATION_SPREAD (with Z_t <= A)
    tight_delta_inbound = _single_sku_inbound(
        t_max=2,
        t_bucket=10.0,
        max_stations_a=2,
        z_delta=0,
        layer_proc_time_l=5.0,
        k_max=2,
        cpp=20,
        cpl=10,
        i0=0,
        demand={"1": 10, "2": 10},
    )
    spread_outbound = valid_outbound.model_copy(deep=True)
    spread_outbound.station_schedule = StationSchedule(
        min_active_stations=1,
        max_active_stations=2,
        active_stations_z={"1": 1, "2": 2},
    )
    res_spread = verify_outbound_schedule(tight_delta_inbound, spread_outbound)
    assert res_spread.is_valid is False
    assert OutboundErrorCode.ERR_STATION_SPREAD in res_spread.error_codes

    # Violation 3: sum_i L_i * W_{i,t} > T_bucket * Z_t -> ERR_STATION_CAPACITY
    cap_outbound = valid_outbound.model_copy(deep=True)
    cap_outbound.station_schedule = StationSchedule(
        min_active_stations=0,
        max_active_stations=1,
        active_stations_z={"1": 0, "2": 1},
    )
    res_cap = verify_outbound_schedule(inbound, cap_outbound)
    assert res_cap.is_valid is False
    assert OutboundErrorCode.ERR_STATION_CAPACITY in res_cap.error_codes


def test_sec3_2_high_bay_retrieval_limits() -> None:
    """Section 3.2: Enforce P_full + P_part == total_pallets_retrieved <= K_i."""
    inbound = _single_sku_inbound(
        t_max=1,
        t_bucket=30.0,
        max_stations_a=2,
        layer_proc_time_l=5.0,
        k_max=1,
        cpp=20,
        cpl=10,
        i0=0,
        demand={"1": 20},
    )
    # Using 2 partial pallets (instead of 1 full pallet) violates K_i = 1
    bad_hb = enrich_outbound_payload(
        {
            "run_metadata": {
                "run_id": inbound.run_metadata.run_id,
                "status": "FEASIBLE",
                "objective_value_j": 0.0,
                "solve_time_seconds": 0.01,
            },
            "station_schedule": {
                "min_active_stations": 1,
                "max_active_stations": 1,
                "active_stations_z": {"1": 1},
            },
            "reserve_utilization": {
                "normal_utilization_theta1": {"1": 0.0},
                "excess_utilization_theta2": {"1": 0.0},
            },
            "item_schedules": {
                "SKU_1": {
                    "completed_layers_n": {"1": 2},
                    "replenished_cases_r": {"1": 20},
                    "full_pallets_p_full": {"1": 0},
                    "partial_pallets_p_part": {"1": 2},
                    "partial_pallet_layers_n_part": {"1": 2},
                    "effective_workload_w": {"1": 2.0},
                    "on_hand_inventory_i": {"1": 0.0},
                    "backlog_delta": {"1": 0.0},
                }
            },
        }
    )
    res = verify_outbound_schedule(inbound, bad_hb)
    assert res.is_valid is False
    assert OutboundErrorCode.ERR_HIGH_BAY_RETRIEVAL_LIMIT in res.error_codes


def test_sec3_3_layer_schedule_replenishment_and_work_splitting() -> None:
    """Section 3.3 & ADR-V4-08: Verify pallet-layer coupling, LPP=1 zero-fixing, R=CPL*N, and inter-bucket work splitting."""
    # Part A: Valid work-splitting across 2 buckets with fractional WIP 0.5 in bucket 1 and closure CW_2 == CN_2 == 1
    inbound_ws = _single_sku_inbound(
        t_max=2,
        t_bucket=5.0,
        max_stations_a=1,
        z_delta=0,
        layer_proc_time_l=10.0,  # 10 min/layer across two 5-min buckets
        k_max=1,
        cpp=20,
        cpl=10,
        i0=10,
        demand={"1": 10, "2": 10},
    )
    valid_ws = enrich_outbound_payload(
        {
            "run_metadata": {
                "run_id": inbound_ws.run_metadata.run_id,
                "status": "OPTIMAL",
                "objective_value_j": 0.0,
                "solve_time_seconds": 0.01,
            },
            "station_schedule": {
                "min_active_stations": 1,
                "max_active_stations": 1,
                "active_stations_z": {"1": 1, "2": 1},
            },
            "reserve_utilization": {
                "normal_utilization_theta1": {"1": 0.0, "2": 0.0},
                "excess_utilization_theta2": {"1": 0.0, "2": 0.0},
            },
            "item_schedules": {
                "SKU_1": {
                    "completed_layers_n": {"1": 0, "2": 1},
                    "replenished_cases_r": {"1": 0, "2": 10},
                    "full_pallets_p_full": {"1": 0, "2": 0},
                    "partial_pallets_p_part": {"1": 0, "2": 1},
                    "partial_pallet_layers_n_part": {"1": 0, "2": 1},
                    "effective_workload_w": {"1": 0.5, "2": 0.5},
                    "on_hand_inventory_i": {"1": 0.0, "2": 0.0},
                    "backlog_delta": {"1": 0.0, "2": 0.0},
                }
            },
        }
    )
    assert valid_ws.item_schedules["SKU_1"].cumulative_workload_cw == {"1": 0.5, "2": 1.0}
    assert verify_outbound_schedule(inbound_ws, valid_ws).is_valid is True

    # Violation: unclosed WIP at T_max (CW_2 = 1.25 != CN_2 = 1) -> ERR_WORK_SPLITTING
    unclosed_ws = enrich_outbound_payload(
        {
            **valid_ws.model_dump(exclude={"item_schedules"}),
            "item_schedules": {
                "SKU_1": {
                    "completed_layers_n": {"1": 0, "2": 1},
                    "replenished_cases_r": {"1": 0, "2": 10},
                    "full_pallets_p_full": {"1": 0, "2": 0},
                    "partial_pallets_p_part": {"1": 0, "2": 1},
                    "partial_pallet_layers_n_part": {"1": 0, "2": 1},
                    "effective_workload_w": {"1": 0.5, "2": 0.75},
                    "on_hand_inventory_i": {"1": 0.0, "2": 0.0},
                    "backlog_delta": {"1": 0.0, "2": 0.0},
                }
            },
        }
    )
    # Increase t_bucket so station capacity doesn't mask ERR_WORK_SPLITTING
    inbound_ws_room = _single_sku_inbound(
        t_max=2,
        t_bucket=10.0,
        max_stations_a=1,
        z_delta=0,
        layer_proc_time_l=10.0,
        k_max=1,
        cpp=20,
        cpl=10,
        i0=10,
        demand={"1": 10, "2": 10},
    )
    res_ws = verify_outbound_schedule(inbound_ws_room, unclosed_ws)
    assert res_ws.is_valid is False
    assert OutboundErrorCode.ERR_WORK_SPLITTING in res_ws.error_codes

    # Part B: LPP_i == 1 forbids non-zero P_part / N_part & detects R != CPL*N
    inbound_lpp1 = _single_sku_inbound(
        t_max=1,
        t_bucket=20.0,
        max_stations_a=2,
        layer_proc_time_l=2.0,
        k_max=2,
        cpp=10,
        cpl=10,
        i0=0,
        demand={"1": 10},
    )
    bad_lpp1 = enrich_outbound_payload(
        {
            "run_metadata": {
                "run_id": inbound_lpp1.run_metadata.run_id,
                "status": "FEASIBLE",
                "objective_value_j": 0.0,
                "solve_time_seconds": 0.01,
            },
            "station_schedule": {
                "min_active_stations": 1,
                "max_active_stations": 1,
                "active_stations_z": {"1": 1},
            },
            "reserve_utilization": {
                "normal_utilization_theta1": {"1": 0.0},
                "excess_utilization_theta2": {"1": 0.0},
            },
            "item_schedules": {
                "SKU_1": {
                    "completed_layers_n": {"1": 1},
                    "replenished_cases_r": {"1": 9},  # != CPL(10) * N(1)
                    "full_pallets_p_full": {"1": 0},
                    "partial_pallets_p_part": {"1": 1},  # forbidden when LPP == 1
                    "partial_pallet_layers_n_part": {"1": 1},  # forbidden when LPP == 1
                    "effective_workload_w": {"1": 1.0},
                    "on_hand_inventory_i": {"1": 0.0},
                    "backlog_delta": {"1": 1.0},
                }
            },
        }
    )
    res_lpp1 = verify_outbound_schedule(inbound_lpp1, bad_lpp1)
    assert res_lpp1.is_valid is False
    assert OutboundErrorCode.ERR_PALLET_LAYER_COUPLING in res_lpp1.error_codes
    assert OutboundErrorCode.ERR_REPLENISHMENT_CONSISTENCY in res_lpp1.error_codes


def test_sec3_4_reserve_inventory_convex_utilization_strict_deadline_and_objective_j() -> None:
    """Section 3.4 & ADR-V4-07: Verify I, Delta, NS, theta1/theta2 convex fill, strict_deadline_mode, and Objective J."""
    inbound = _single_sku_inbound(
        t_max=2,
        t_bucket=30.0,
        total_capacity_s=30,
        safety_limit_s_lim=20,
        max_stations_a=2,
        z_delta=1,
        weights=[0.1, 0.5, 0.2, 0.2],
        alpha_1=0.2,
        alpha_2=4.0,
        strict_deadline_mode=False,
        layer_proc_time_l=2.0,
        k_max=3,
        cpp=20,
        cpl=10,
        i0=25,
        demand={"1": 0, "2": 30},
    )
    # Bucket 1: I_1 = 25 -> theta1 = 20 = S_lim, theta2 = 5 <= S - S_lim = 10
    # Bucket 2: I_2 = 0, demand=30 -> Delta_2 = 5.0, NS_2 = -5.0, theta1=0, theta2=0
    # J = 0.1*(0.2*20 + 4.0*5) + 0.5*5.0 + 0.2*(0 + 0) + 0.2*0 = 0.1*24 + 2.5 = 4.9
    outbound_valid = enrich_outbound_payload(
        {
            "run_metadata": {
                "run_id": inbound.run_metadata.run_id,
                "status": "OPTIMAL",
                "objective_value_j": 4.9,
                "solve_time_seconds": 0.02,
            },
            "station_schedule": {
                "min_active_stations": 0,
                "max_active_stations": 0,
                "active_stations_z": {"1": 0, "2": 0},
            },
            "reserve_utilization": {
                "normal_utilization_theta1": {"1": 20.0, "2": 0.0},
                "excess_utilization_theta2": {"1": 5.0, "2": 0.0},
            },
            "item_schedules": {
                "SKU_1": {
                    "completed_layers_n": {"1": 0, "2": 0},
                    "replenished_cases_r": {"1": 0, "2": 0},
                    "full_pallets_p_full": {"1": 0, "2": 0},
                    "partial_pallets_p_part": {"1": 0, "2": 0},
                    "partial_pallet_layers_n_part": {"1": 0, "2": 0},
                    "effective_workload_w": {"1": 0.0, "2": 0.0},
                    "on_hand_inventory_i": {"1": 25.0, "2": 0.0},
                    "backlog_delta": {"1": 0.0, "2": 5.0},
                }
            },
        }
    )
    res_valid = verify_outbound_schedule(inbound, outbound_valid, enforce_objective_match=True)
    assert res_valid.is_valid is True
    assert res_valid.objective.computed_objective_j == pytest.approx(4.9, abs=1e-9)
    assert res_valid.objective.objective_matches is True

    # Convex fill violation: theta1=15, theta2=10 (theta2 > 0 while theta1 < S_lim=20)
    bad_convex = outbound_valid.model_copy(deep=True)
    bad_convex.reserve_utilization = ReserveUtilization(
        normal_utilization_theta1={"1": 15.0, "2": 0.0},
        excess_utilization_theta2={"1": 10.0, "2": 0.0},
    )
    res_convex = verify_outbound_schedule(inbound, bad_convex)
    assert res_convex.is_valid is False
    assert OutboundErrorCode.ERR_RESERVE_UTILIZATION in res_convex.error_codes

    # Inventory complementarity violation: I_2 = 1.0, Delta_2 = 6.0 (NS still -5.0, but both > 0)
    bad_inv = outbound_valid.model_copy(deep=True)
    bad_inv.item_schedules["SKU_1"] = OutboundItemSchedule(
        completed_layers_n={"1": 0, "2": 0},
        replenished_cases_r={"1": 0, "2": 0},
        full_pallets_p_full={"1": 0, "2": 0},
        partial_pallets_p_part={"1": 0, "2": 0},
        partial_pallet_layers_n_part={"1": 0, "2": 0},
        effective_workload_w={"1": 0.0, "2": 0.0},
        on_hand_inventory_i={"1": 25.0, "2": 1.0},
        backlog_delta={"1": 0.0, "2": 6.0},
        total_pallets_retrieved={"1": 0, "2": 0},
        cumulative_cases_cr={"1": 0, "2": 0},
        cumulative_workload_cw={"1": 0.0, "2": 0.0},
        net_stock_ns={"1": 25.0, "2": -5.0},
    )
    res_inv = verify_outbound_schedule(inbound, bad_inv)
    assert res_inv.is_valid is False
    assert OutboundErrorCode.ERR_INVENTORY_BALANCE in res_inv.error_codes

    # Strict deadline violation when strict_deadline_mode=True and Delta > 0
    strict_inbound = _single_sku_inbound(
        t_max=2,
        t_bucket=30.0,
        total_capacity_s=30,
        safety_limit_s_lim=20,
        max_stations_a=2,
        z_delta=1,
        weights=[0.1, 0.5, 0.2, 0.2],
        alpha_1=0.2,
        alpha_2=4.0,
        strict_deadline_mode=True,
        layer_proc_time_l=2.0,
        k_max=3,
        cpp=20,
        cpl=10,
        i0=25,
        demand={"1": 0, "2": 30},
    )
    res_strict = verify_outbound_schedule(strict_inbound, outbound_valid)
    assert res_strict.is_valid is False
    assert OutboundErrorCode.ERR_STRICT_DEADLINE_VIOLATED in res_strict.error_codes

    # Objective mismatch check when enforce_objective_match=True vs False
    bad_obj = outbound_valid.model_copy(deep=True)
    bad_obj.run_metadata = OutboundRunMetadata(
        run_id=inbound.run_metadata.run_id,
        status="OPTIMAL",
        objective_value_j=99.0,
        solve_time_seconds=0.02,
    )
    assert verify_outbound_schedule(inbound, bad_obj, enforce_objective_match=False).is_valid is True
    res_obj = verify_outbound_schedule(inbound, bad_obj, enforce_objective_match=True)
    assert res_obj.is_valid is False
    assert OutboundErrorCode.ERR_OBJECTIVE_MISMATCH in res_obj.error_codes

    obj_eval = evaluate_objective_j(inbound, outbound_valid)
    assert obj_eval.computed_objective_j == pytest.approx(4.9, abs=CONSTRAINT_FLOAT_TOL)


# ---------------------------------------------------------------------------
# Section 4: Interface Validation & Pre-Flight Checks (Sections 4.1 - 4.5)
# ---------------------------------------------------------------------------


def test_sec4_1_to_4_5_individual_checks_and_single_pass_aggregation() -> None:
    """Sections 4.1-4.5: Verify all 5 pre-flight checks individually, LPP=1 metadata, and single-pass aggregation."""
    # Check 1: Non-divisible CPP/CPL -> ERR_LAYER_DIVISIBILITY; LPP == 1 -> PartialPalletFixingRule
    non_div = _raw_section_5_1_inbound()
    non_div["items"]["SKU_A"]["cases_per_pallet_cpp"] = 40
    non_div["items"]["SKU_A"]["cases_per_layer_cpl"] = 7
    _, pf_non_div = enrich_and_validate_inbound(non_div)
    assert pf_non_div.is_valid is False
    assert pf_non_div.error_codes == [PreFlightErrorCode.ERR_LAYER_DIVISIBILITY]

    lpp1_inbound = _single_sku_inbound(cpp=10, cpl=10, i0=0, demand={"1": 10, "2": 10})
    pf_lpp1 = validate_inbound_preflight(lpp1_inbound)
    assert pf_lpp1.is_valid is True
    assert "SKU_1" in pf_lpp1.partial_pallet_zero_fixing
    fixing = pf_lpp1.partial_pallet_zero_fixing["SKU_1"]
    assert fixing.fix_partial_pallets_to_zero is True
    assert fixing.layers_per_pallet_lpp == 1
    assert set(fixing.fixed_fields) == {
        "partial_pallets_p_part",
        "partial_pallet_layers_n_part",
    }

    # Check 2: Capacity consistency (0 < S_lim < S and sum I_{i,0} <= S)
    cap_bad = _single_sku_inbound(total_capacity_s=50, safety_limit_s_lim=50, i0=60)
    pf_cap = validate_inbound_preflight(cap_bad)
    assert pf_cap.is_valid is False
    assert pf_cap.error_codes == [PreFlightErrorCode.ERR_CAPACITY_CONSISTENCY]
    assert len(pf_cap.errors) == 2

    # Check 3: Weight normalization (w_k >= 0 and |sum w_k - 1| <= 1e-6)
    neg_w = _single_sku_inbound(weights=[-0.1, 0.6, 0.3, 0.2])
    assert validate_inbound_preflight(neg_w).error_codes == [
        PreFlightErrorCode.ERR_WEIGHT_NORMALIZATION
    ]
    bad_sum_w = _single_sku_inbound(weights=[0.25, 0.25, 0.25, 0.251])
    assert validate_inbound_preflight(bad_sum_w).error_codes == [
        PreFlightErrorCode.ERR_WEIGHT_NORMALIZATION
    ]
    tol_ok_w = _single_sku_inbound(weights=[0.25, 0.25, 0.25, 0.25 + 5e-7])
    assert validate_inbound_preflight(tol_ok_w).is_valid is True

    # Check 4: Convex piecewise penalty (0 < alpha_1 < alpha_2)
    bad_alpha = _single_sku_inbound(alpha_1=2.0, alpha_2=2.0)
    assert validate_inbound_preflight(bad_alpha).error_codes == [
        PreFlightErrorCode.ERR_CONVEX_PENALTY
    ]

    # Check 5: Strict deadline feasibility (I_0 + t*K*CPP >= CO_{i,t} iff strict_deadline_mode=True)
    infeasible_raw = _raw_section_5_1_inbound(strict_deadline_mode=True)
    infeasible_raw["items"]["SKU_A"]["max_pallets_per_bucket_k"] = 0
    _, pf_strict = enrich_and_validate_inbound(infeasible_raw)
    assert pf_strict.is_valid is False
    assert pf_strict.error_codes == [PreFlightErrorCode.ERR_STRICT_DEADLINE_INFEASIBLE]
    infeasible_raw["policy"]["strict_deadline_mode"] = False
    _, pf_non_strict = enrich_and_validate_inbound(infeasible_raw)
    assert pf_non_strict.is_valid is True

    # Single-pass aggregation: all 5 checks failing simultaneously in one InboundPayload
    all_five = InboundPayload.model_construct(
        run_metadata=InboundRunMetadata(
            run_id="ALL-5-FAIL", solver_strategy="MILP", time_limit_seconds=30.0
        ),
        horizon=HorizonConfig(t_max=2, t_bucket_duration=15.0),
        warehouse_config=WarehouseConfig(
            total_capacity_s=20,
            safety_limit_s_lim=20,  # fails Check 2 (S_lim not < S)
            max_stations_a=2,
            max_station_spread_z_delta=1,
        ),
        policy=SolverPolicyConfig(
            objective_weights=[-0.1, 0.5, 0.2, 0.2],  # fails Check 3 (neg + sum != 1)
            alpha_1_normal_penalty=5.0,
            alpha_2_safety_penalty=2.0,  # fails Check 4 (alpha_1 >= alpha_2)
            strict_deadline_mode=True,
        ),
        items={
            "SKU_BAD": InboundItemData.model_construct(
                layer_proc_time_l=2.0,
                max_pallets_per_bucket_k=0,
                cases_per_pallet_cpp=15,
                cases_per_layer_cpl=4,  # fails Check 1 (15 % 4 != 0)
                initial_inventory_i0=25,  # fails Check 2 (25 > S=20)
                pio_demand_o={"1": 20, "2": 20},
                layers_per_pallet_lpp=3,
                cumulative_demand_co={"1": 20, "2": 40},  # fails Check 5 at t=2 (25 < 40)
                pre_replenishment_net_stock_ns_pre={"1": 5, "2": -15},
            )
        },
    )
    pf_all = validate_inbound_preflight(all_five)
    assert pf_all.is_valid is False
    assert set(pf_all.error_codes) == {
        PreFlightErrorCode.ERR_LAYER_DIVISIBILITY,
        PreFlightErrorCode.ERR_CAPACITY_CONSISTENCY,
        PreFlightErrorCode.ERR_WEIGHT_NORMALIZATION,
        PreFlightErrorCode.ERR_CONVEX_PENALTY,
        PreFlightErrorCode.ERR_STRICT_DEADLINE_INFEASIBLE,
    }


# ---------------------------------------------------------------------------
# Section 5 & Phase 4 Contracts: Examples, YAML-Only & CLI Exit Codes
# ---------------------------------------------------------------------------


def test_sec5_literal_json_enrichment_raw_strict_and_theta1_typo_detection() -> None:
    """Section 5.1/5.2 & ADR-V4-04/11: Strict vs enriched parsing and literal Section 5.2 theta1 mismatch."""
    raw_in = _raw_section_5_1_inbound()
    raw_out = _literal_section_5_2_outbound()

    # Raw JSON omits derived fields -> strict InboundPayload/OutboundPayload reject it (ADR-V4-04)
    with pytest.raises(ValidationError):
        InboundPayload.model_validate(raw_in)
    with pytest.raises(ValidationError):
        OutboundPayload.model_validate(raw_out)

    # Enriched payloads populate all derived fields and verify consistency
    inbound = enrich_inbound_payload(raw_in)
    outbound_literal = enrich_outbound_payload(raw_out)
    assert outbound_literal.item_schedules["SKU_A"].cumulative_cases_cr == {
        "1": 8,
        "2": 32,
        "3": 48,
        "4": 72,
    }
    assert outbound_literal.item_schedules["SKU_B"].cumulative_workload_cw == {
        "1": 1.0,
        "2": 3.0,
        "3": 7.0,
        "4": 10.0,
    }

    # Literal Section 5.2 has theta1 = [24, 18, 18, 16] vs sum_i I_{i,t} = [22, 16, 16, 16]
    lit_res = verify_outbound_schedule(inbound, outbound_literal)
    assert lit_res.is_valid is False
    assert lit_res.error_codes == [OutboundErrorCode.ERR_RESERVE_UTILIZATION]
    assert [err.bucket for err in lit_res.errors] == ["1", "2", "3"]

    # Corrected Section 5.2 passes physical verification (and flags J=1.54 vs 2.75 only in strict mode)
    outbound_corrected = enrich_outbound_payload(_corrected_section_5_2_outbound())
    corr_res = verify_outbound_schedule(inbound, outbound_corrected, enforce_objective_match=False)
    assert corr_res.is_valid is True
    assert corr_res.objective.reported_objective_j == pytest.approx(1.54)
    assert corr_res.objective.computed_objective_j == pytest.approx(2.75)

    strict_obj_res = verify_outbound_schedule(
        inbound, outbound_corrected, enforce_objective_match=True
    )
    assert strict_obj_res.is_valid is False
    assert strict_obj_res.error_codes == [OutboundErrorCode.ERR_OBJECTIVE_MISMATCH]

    # ADR-V4-11: CLISolverAdapter auto_enrich_outbound=True vs False on compact Section 5.2 stdout
    raw_stdout_cmd = [
        sys.executable,
        "-c",
        (
            "import json, sys; "
            "_ = json.load(sys.stdin); "
            f"print(json.dumps({json.dumps(_corrected_section_5_2_outbound())}))"
        ),
    ]
    enriched_out = CLISolverAdapter(raw_stdout_cmd, auto_enrich_outbound=True).solve(inbound)
    assert enriched_out.item_schedules["SKU_A"].net_stock_ns["4"] == pytest.approx(16.0)
    with pytest.raises(SolverExecutionError):
        CLISolverAdapter(raw_stdout_cmd, auto_enrich_outbound=False).solve(inbound)


def test_phase4_yaml_only_scenarios_and_all_five_cli_exit_codes(tmp_path: Path) -> None:
    """ADR-V4-13/14/15: YAML-only scenario rejection of .json and live CLI exit codes 0, 1, 2, 3, 4."""
    # ADR-V4-14: Reject .json scenario files in load_scenario_file & CLI
    json_scenario_path = tmp_path / "forbidden.json"
    json_scenario_path.write_text(
        json.dumps({"inbound": _raw_section_5_1_inbound()}), encoding="utf-8"
    )
    with pytest.raises(ScenarioConfigError, match="YAML"):
        load_scenario_file(json_scenario_path)

    proc_json = _run_cli(["run-single-shot", "--scenario", str(json_scenario_path)])
    assert proc_json.returncode == EXIT_CONFIG_OR_USAGE_ERROR
    err_json = json.loads(proc_json.stdout)
    assert err_json["status"] == "error"
    assert err_json["exit_code"] == EXIT_CONFIG_OR_USAGE_ERROR

    # Exit code 0 across all bundled YAML scenarios & subcommands
    for cmd in (
        ["validate-inbound", "--scenario", str(SCENARIOS_DIR / "section_5_example.yaml")],
        ["verify-schedule", "--scenario", str(SCENARIOS_DIR / "section_5_example.yaml")],
        ["run-single-shot", "--scenario", str(SCENARIOS_DIR / "section_5_example.yaml")],
        ["run-single-shot", "--scenario", str(SCENARIOS_DIR / "strict_deadline_example.yaml")],
        [
            "run-rolling-horizon",
            "--scenario",
            str(SCENARIOS_DIR / "rolling_horizon_example.yaml"),
            "--solver",
            "cli",
            "--solver-cmd",
            f"{CONSOLE_SCRIPT} baseline-optimizer",
        ],
    ):
        proc_ok = _run_cli(cmd, use_console_script=True)
        assert proc_ok.returncode == EXIT_SUCCESS, f"Command failed {cmd}: {proc_ok.stdout} {proc_ok.stderr}"
        assert json.loads(proc_ok.stdout)

    # Exit code 1: invalid CLI usage / missing scenario file
    proc_e1 = _run_cli(["run-single-shot", "--scenario", str(tmp_path / "does_not_exist.yaml")])
    assert proc_e1.returncode == EXIT_CONFIG_OR_USAGE_ERROR
    assert json.loads(proc_e1.stdout)["exit_code"] == EXIT_CONFIG_OR_USAGE_ERROR

    # Exit code 2: Section 4 pre-flight validation failure (via validate-inbound & run-single-shot)
    bad_pf_path = tmp_path / "bad_preflight.json"
    bad_pf = _raw_section_5_1_inbound()
    bad_pf["policy"]["alpha_1_normal_penalty"] = 9.0  # > alpha_2=5.0
    bad_pf_path.write_text(json.dumps(bad_pf), encoding="utf-8")

    proc_e2 = _run_cli(["validate-inbound", "--inbound-json", str(bad_pf_path)])
    assert proc_e2.returncode == EXIT_PREFLIGHT_ERROR
    pf_out = json.loads(proc_e2.stdout)
    assert pf_out["is_valid"] is False
    assert pf_out["errors"][0]["code"] == PreFlightErrorCode.ERR_CONVEX_PENALTY.value

    proc_e2_run = _run_cli(["run-single-shot", "--inbound-json", str(bad_pf_path)])
    assert proc_e2_run.returncode == EXIT_PREFLIGHT_ERROR
    assert json.loads(proc_e2_run.stdout)["exit_code"] == EXIT_PREFLIGHT_ERROR

    # Exit code 3: Section 3 outbound verification failure (literal Section 5.2 theta1 mismatch)
    valid_in_path = tmp_path / "sec5_in.json"
    valid_in_path.write_text(json.dumps(_raw_section_5_1_inbound()), encoding="utf-8")
    lit_out_path = tmp_path / "sec5_lit_out.json"
    lit_out_path.write_text(json.dumps(_literal_section_5_2_outbound()), encoding="utf-8")

    proc_e3 = _run_cli(
        [
            "verify-schedule",
            "--inbound-json",
            str(valid_in_path),
            "--outbound-json",
            str(lit_out_path),
        ]
    )
    assert proc_e3.returncode == EXIT_VERIFICATION_ERROR
    ver_out = json.loads(proc_e3.stdout)
    assert ver_out["is_valid"] is False
    assert ver_out["errors"][0]["code"] == OutboundErrorCode.ERR_RESERVE_UTILIZATION.value

    proc_e3_run = _run_cli(
        [
            "run-single-shot",
            "--inbound-json",
            str(valid_in_path),
            "--outbound-json",
            str(lit_out_path),
        ]
    )
    assert proc_e3_run.returncode == EXIT_VERIFICATION_ERROR
    assert json.loads(proc_e3_run.stdout)["exit_code"] == EXIT_VERIFICATION_ERROR

    # Exit code 4: External solver failure (non-zero subprocess exit)
    fail_cmd = f"{sys.executable} -c 'import sys; sys.stderr.write(\"boom\"); sys.exit(9)'"
    proc_e4 = _run_cli(
        [
            "run-single-shot",
            "--scenario",
            str(SCENARIOS_DIR / "section_5_example.yaml"),
            "--solver",
            "cli",
            "--solver-cmd",
            fail_cmd,
        ]
    )
    assert proc_e4.returncode == EXIT_SOLVER_ERROR
    e4_json = json.loads(proc_e4.stdout)
    assert e4_json["exit_code"] == EXIT_SOLVER_ERROR
    assert e4_json["details"]["returncode"] == 9
