"""Unit and integration tests for YAML-only scenario loading and canonical fixtures."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest

from simplified_warehouse_sim import (
    DeterministicBaselineSolverAdapter,
    RollingHorizonOrchestrator,
    StaticScheduleSolverAdapter,
    verify_outbound_schedule,
)
from simplified_warehouse_sim.scenarios import (
    ALLOWED_YAML_EXTENSIONS,
    ScenarioConfig,
    ScenarioConfigError,
    load_scenario_dict,
    load_scenario_file,
    load_scenario_yaml,
)

SCENARIOS_DIR = Path(__file__).resolve().parents[1] / "scenarios"


def _minimal_raw_inbound(*, t_max: int = 4) -> dict[str, Any]:
    demand = {str(t): 8 for t in range(1, t_max + 1)}
    return {
        "run_metadata": {
            "run_id": "SCEN-TEST-001",
            "solver_strategy": "MILP",
            "time_limit_seconds": 30,
        },
        "horizon": {
            "t_max": t_max,
            "t_bucket_duration": 15.0,
        },
        "warehouse_config": {
            "total_capacity_s": 120,
            "safety_limit_s_lim": 80,
            "max_stations_a": 4,
            "max_station_spread_z_delta": 1,
        },
        "policy": {
            "objective_weights": [0.1, 0.6, 0.15, 0.15],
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
                "pio_demand_o": demand,
            }
        },
    }


def _minimal_raw_outbound(*, run_id: str = "SCEN-TEST-001") -> dict[str, Any]:
    return {
        "run_metadata": {
            "run_id": run_id,
            "status": "OPTIMAL",
            "objective_value_j": 1.0,
            "solve_time_seconds": 0.05,
        },
        "station_schedule": {
            "min_active_stations": 1,
            "max_active_stations": 1,
            "active_stations_z": {"1": 1, "2": 1, "3": 1, "4": 1},
        },
        "reserve_utilization": {
            "normal_utilization_theta1": {"1": 16.0, "2": 16.0, "3": 16.0, "4": 16.0},
            "excess_utilization_theta2": {"1": 0.0, "2": 0.0, "3": 0.0, "4": 0.0},
        },
        "item_schedules": {
            "SKU_A": {
                "completed_layers_n": {"1": 1, "2": 1, "3": 1, "4": 1},
                "replenished_cases_r": {"1": 8, "2": 8, "3": 8, "4": 8},
                "full_pallets_p_full": {"1": 0, "2": 0, "3": 0, "4": 0},
                "partial_pallets_p_part": {"1": 1, "2": 1, "3": 1, "4": 1},
                "partial_pallet_layers_n_part": {"1": 1, "2": 1, "3": 1, "4": 1},
                "effective_workload_w": {"1": 1.0, "2": 1.0, "3": 1.0, "4": 1.0},
                "on_hand_inventory_i": {"1": 16.0, "2": 16.0, "3": 16.0, "4": 16.0},
                "backlog_delta": {"1": 0.0, "2": 0.0, "3": 0.0, "4": 0.0},
            }
        },
    }


# ---------------------------------------------------------------------------
# Bundled Canonical YAML Fixtures
# ---------------------------------------------------------------------------


def test_section_5_example_yaml_loads_and_verifies() -> None:
    """Section 5.1/5.2 YAML fixture enriches derived fields and passes physical verification."""
    cfg = load_scenario_file(SCENARIOS_DIR / "section_5_example.yaml")

    assert isinstance(cfg, ScenarioConfig)
    assert cfg.name == "section_5_example"
    assert cfg.mode == "single_shot"
    assert cfg.solver.kind == "static"
    assert cfg.solver.enforce_objective_match is False
    assert cfg.reference_outbound is not None

    sku_a = cfg.inbound.items["SKU_A"]
    assert sku_a.layers_per_pallet_lpp == 5
    assert sku_a.cumulative_demand_co == {"1": 8, "2": 32, "3": 48, "4": 72}
    assert sku_a.pre_replenishment_net_stock_ns_pre == {
        "1": 8,
        "2": -16,
        "3": -32,
        "4": -56,
    }

    sku_b = cfg.inbound.items["SKU_B"]
    assert sku_b.layers_per_pallet_lpp == 6
    assert sku_b.cumulative_demand_co == {"1": 12, "2": 30, "3": 54, "4": 72}
    assert sku_b.pre_replenishment_net_stock_ns_pre == {
        "1": 0,
        "2": -18,
        "3": -42,
        "4": -60,
    }

    verification = verify_outbound_schedule(
        cfg.inbound,
        cfg.reference_outbound,
        enforce_objective_match=cfg.solver.enforce_objective_match,
    )
    assert verification.is_valid is True
    assert verification.objective.reported_objective_j == pytest.approx(1.54)
    assert verification.objective.objective_matches is False

    adapter = StaticScheduleSolverAdapter(cfg.reference_outbound)
    orchestrator = RollingHorizonOrchestrator(
        adapter,
        enforce_objective_match=cfg.solver.enforce_objective_match,
        objective_tolerance=cfg.solver.objective_tolerance,
    )
    run_result = orchestrator.run_single_shot(cfg.inbound)
    assert run_result.verification.is_valid is True
    assert run_result.kpis.executed_buckets == 4
    assert run_result.kpis.total_backlog_case_buckets == pytest.approx(0.0)


def test_rolling_horizon_example_yaml_runs_and_enforces_lpp_one_zero_fixing() -> None:
    """Bundled rolling-horizon YAML runs 3 steps (6 buckets) with LPP==1 zero-fixing."""
    cfg = load_scenario_file(SCENARIOS_DIR / "rolling_horizon_example.yaml")

    assert cfg.name == "rolling_horizon_example"
    assert cfg.mode == "rolling_horizon"
    assert cfg.rolling_horizon is not None
    assert cfg.rolling_horizon.execution_buckets == 2
    assert cfg.rolling_horizon.num_steps == 3
    assert cfg.rolling_horizon.total_buckets is None
    assert cfg.rolling_horizon.zero_pad_future_demand is False
    assert cfg.solver.kind == "baseline"
    assert cfg.solver.enforce_objective_match is True

    assert cfg.inbound.items["SKU_SINGLE_LAYER"].layers_per_pallet_lpp == 1
    assert cfg.inbound.items["SKU_MULTI_LAYER"].layers_per_pallet_lpp == 4

    solver = DeterministicBaselineSolverAdapter(status=cfg.solver.baseline_status)
    orchestrator = RollingHorizonOrchestrator(
        solver,
        enforce_objective_match=cfg.solver.enforce_objective_match,
        objective_tolerance=cfg.solver.objective_tolerance,
    )
    result = orchestrator.run_rolling_horizon(
        cfg.inbound,
        execution_buckets=cfg.rolling_horizon.execution_buckets,
        num_steps=cfg.rolling_horizon.num_steps,
        total_buckets=cfg.rolling_horizon.total_buckets,
        future_demand=cfg.rolling_horizon.future_demand,
        zero_pad_future_demand=cfg.rolling_horizon.zero_pad_future_demand,
    )

    assert result.total_steps == 3
    assert result.total_executed_buckets == 6
    assert len(result.trajectory) == 6
    for pair in result.payload_pairs:
        assert "SKU_SINGLE_LAYER" in pair.preflight.partial_pallet_zero_fixing
        single_sched = pair.outbound.item_schedules["SKU_SINGLE_LAYER"]
        assert all(v == 0 for v in single_sched.partial_pallets_p_part.values())
        assert all(v == 0 for v in single_sched.partial_pallet_layers_n_part.values())


def test_strict_deadline_example_yaml_runs_with_zero_backlog() -> None:
    """Strict-deadline YAML scenario requires High Bay pre-pull and ends with zero backlog."""
    cfg = load_scenario_file(SCENARIOS_DIR / "strict_deadline_example.yaml")

    assert cfg.name == "strict_deadline_example"
    assert cfg.mode == "single_shot"
    assert cfg.inbound.policy.strict_deadline_mode is True
    assert cfg.solver.kind == "baseline"
    assert cfg.solver.enforce_objective_match is True

    solver = DeterministicBaselineSolverAdapter(status=cfg.solver.baseline_status)
    orchestrator = RollingHorizonOrchestrator(
        solver,
        enforce_objective_match=cfg.solver.enforce_objective_match,
        objective_tolerance=cfg.solver.objective_tolerance,
    )
    result = orchestrator.run_single_shot(cfg.inbound)

    assert result.verification.is_valid is True
    assert result.verification.objective.objective_matches is True
    assert result.kpis.total_backlog_case_buckets == pytest.approx(0.0)
    urgent_sched = result.outbound.item_schedules["SKU_URGENT"]
    assert urgent_sched.on_hand_inventory_i["2"] >= 16.0


# ---------------------------------------------------------------------------
# YAML-Only Enforcement & File Input Validation (ADR-V4-14)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("suffix", [".json", ".JSON", ".txt", ".toml", ""])
def test_load_scenario_file_rejects_non_yaml_extensions(
    tmp_path: Path,
    suffix: str,
) -> None:
    """Non-YAML files (including valid JSON inside .json) must raise ScenarioConfigError."""
    assert ALLOWED_YAML_EXTENSIONS == frozenset({".yaml", ".yml"})
    bad_file = tmp_path / f"scenario{suffix}"
    bad_file.write_text('{"inbound": {}}', encoding="utf-8")

    with pytest.raises(ScenarioConfigError, match="YAML"):
        load_scenario_file(bad_file)


def test_load_scenario_file_accepts_yml_extension(tmp_path: Path) -> None:
    """Both .yaml and .yml extensions load cleanly."""
    yml_file = tmp_path / "scenario.yml"
    yml_file.write_text(
        """
name: "yml_test"
inbound:
  run_metadata:
    run_id: "YML-1"
    solver_strategy: "MILP"
    time_limit_seconds: 20
  horizon:
    t_max: 2
    t_bucket_duration: 15.0
  warehouse_config:
    total_capacity_s: 100
    safety_limit_s_lim: 60
    max_stations_a: 2
    max_station_spread_z_delta: 1
  policy:
    objective_weights: [0.25, 0.25, 0.25, 0.25]
    alpha_1_normal_penalty: 0.1
    alpha_2_safety_penalty: 2.0
    strict_deadline_mode: false
  items:
    SKU_A:
      layer_proc_time_l: 2.0
      max_pallets_per_bucket_k: 2
      cases_per_pallet_cpp: 20
      cases_per_layer_cpl: 10
      initial_inventory_i0: 10
      pio_demand_o:
        1: 10
        2: 10
""",
        encoding="utf-8",
    )

    cfg = load_scenario_file(yml_file)
    assert cfg.name == "yml_test"
    assert cfg.mode == "single_shot"
    assert cfg.inbound.items["SKU_A"].pio_demand_o == {"1": 10, "2": 10}


def test_load_scenario_file_and_yaml_reject_missing_dir_empty_malformed_and_non_mapping(
    tmp_path: Path,
) -> None:
    """Missing files, directories, empty/comment YAML, syntax errors, and non-mapping roots raise."""
    missing = tmp_path / "does_not_exist.yaml"
    with pytest.raises(ScenarioConfigError, match="not found"):
        load_scenario_file(missing)

    dir_path = tmp_path / "folder.yaml"
    dir_path.mkdir()
    with pytest.raises(ScenarioConfigError, match="directory"):
        load_scenario_file(dir_path)

    for bad_path in ("", "   ", 123, b"scenario.yaml"):
        with pytest.raises(ScenarioConfigError):
            load_scenario_file(bad_path)  # type: ignore[arg-type]

    empty_file = tmp_path / "empty.yaml"
    empty_file.write_text("# comment only\n", encoding="utf-8")
    with pytest.raises(ScenarioConfigError, match="empty"):
        load_scenario_file(empty_file)

    malformed = tmp_path / "malformed.yaml"
    malformed.write_text("inbound:\n  horizon: [1, 2\n", encoding="utf-8")
    with pytest.raises(ScenarioConfigError, match="Malformed YAML"):
        load_scenario_file(malformed)

    for non_mapping in ("- item1\n- item2\n", '"just a string"\n', "42\n", "true\n"):
        with pytest.raises(ScenarioConfigError, match="mapping"):
            load_scenario_yaml(non_mapping)

    with pytest.raises(ScenarioConfigError):
        load_scenario_yaml(b"name: test")  # type: ignore[arg-type]

    with pytest.raises(ScenarioConfigError, match="mapping"):
        load_scenario_dict(["not", "a", "mapping"])  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Schema Edge Cases & Normalization
# ---------------------------------------------------------------------------


def test_flat_section_5_1_yaml_loads_and_rejects_mixed_inbound_keys() -> None:
    """Top-level run_metadata..items loads without an explicit inbound wrapper."""
    flat_yaml = """
name: "flat_section_5_1"
run_metadata:
  run_id: "OPT-FLAT-1"
  solver_strategy: "MILP"
  time_limit_seconds: 60
horizon:
  t_max: 4
  t_bucket_duration: 15.0
warehouse_config:
  total_capacity_s: 150
  safety_limit_s_lim: 100
  max_stations_a: 4
  max_station_spread_z_delta: 1
policy:
  objective_weights: [0.05, 0.65, 0.15, 0.15]
  alpha_1_normal_penalty: 0.1
  alpha_2_safety_penalty: 5.0
  strict_deadline_mode: false
items:
  SKU_A:
    layer_proc_time_l: 2.5
    max_pallets_per_bucket_k: 2
    cases_per_pallet_cpp: 40
    cases_per_layer_cpl: 8
    initial_inventory_i0: 16
    pio_demand_o:
      1: 8
      2: 24
      3: 16
      4: 24
"""
    cfg = load_scenario_yaml(flat_yaml)
    assert cfg.name == "flat_section_5_1"
    assert cfg.mode == "single_shot"
    assert cfg.inbound.items["SKU_A"].layers_per_pallet_lpp == 5
    assert cfg.inbound.items["SKU_A"].pio_demand_o == {"1": 8, "2": 24, "3": 16, "4": 24}

    mixed = {"inbound": _minimal_raw_inbound(), "items": {}}
    with pytest.raises(ScenarioConfigError):
        load_scenario_dict(mixed)


def test_yaml_bucket_key_normalization_and_collision_guards() -> None:
    """Int bucket keys normalize cleanly while bool, non-int/str, and colliding keys fail."""
    yaml_with_int_keys = """
name: "int_keys"
mode: "rolling_horizon"
inbound:
  run_metadata:
    run_id: "INT-KEY-1"
    solver_strategy: "BASELINE"
    time_limit_seconds: 30
  horizon:
    t_max: 4
    t_bucket_duration: 15.0
  warehouse_config:
    total_capacity_s: 120
    safety_limit_s_lim: 80
    max_stations_a: 4
    max_station_spread_z_delta: 1
  policy:
    objective_weights: [0.1, 0.6, 0.15, 0.15]
    alpha_1_normal_penalty: 0.1
    alpha_2_safety_penalty: 5.0
    strict_deadline_mode: false
  items:
    SKU_A:
      layer_proc_time_l: 2.5
      max_pallets_per_bucket_k: 2
      cases_per_pallet_cpp: 40
      cases_per_layer_cpl: 8
      initial_inventory_i0: 16
      pio_demand_o:
        1: 8
        2: 8
        3: 8
        4: 8
rolling_horizon:
  execution_buckets: 2
  steps: 2
  future_demand:
    - SKU_A:
        1: 8
        2: 8
    - SKU_A:
        1: 8
        2: 8
solver:
  kind: "static"
  static_schedules:
    - run_metadata:
        run_id: "INT-KEY-1"
        status: "OPTIMAL"
        objective_value_j: 1.0
        solve_time_seconds: 0.05
      station_schedule:
        min_active_stations: 1
        max_active_stations: 1
        active_stations_z: {1: 1, 2: 1, 3: 1, 4: 1}
      reserve_utilization:
        normal_utilization_theta1: {1: 16.0, 2: 16.0, 3: 16.0, 4: 16.0}
        excess_utilization_theta2: {1: 0.0, 2: 0.0, 3: 0.0, 4: 0.0}
      item_schedules:
        SKU_A:
          completed_layers_n: {1: 1, 2: 1, 3: 1, 4: 1}
          replenished_cases_r: {1: 8, 2: 8, 3: 8, 4: 8}
          full_pallets_p_full: {1: 0, 2: 0, 3: 0, 4: 0}
          partial_pallets_p_part: {1: 1, 2: 1, 3: 1, 4: 1}
          partial_pallet_layers_n_part: {1: 1, 2: 1, 3: 1, 4: 1}
          effective_workload_w: {1: 1.0, 2: 1.0, 3: 1.0, 4: 1.0}
          on_hand_inventory_i: {1: 16.0, 2: 16.0, 3: 16.0, 4: 16.0}
          backlog_delta: {1: 0.0, 2: 0.0, 3: 0.0, 4: 0.0}
"""
    cfg = load_scenario_yaml(yaml_with_int_keys)
    assert cfg.inbound.items["SKU_A"].pio_demand_o == {"1": 8, "2": 8, "3": 8, "4": 8}
    assert cfg.rolling_horizon is not None
    assert cfg.rolling_horizon.future_demand == [
        {"SKU_A": {"1": 8, "2": 8}},
        {"SKU_A": {"1": 8, "2": 8}},
    ]
    assert isinstance(cfg.solver.static_schedules, list)
    inline_sched = cfg.solver.static_schedules[0]
    assert isinstance(inline_sched, dict)
    assert inline_sched["station_schedule"]["active_stations_z"] == {
        "1": 1,
        "2": 1,
        "3": 1,
        "4": 1,
    }

    bad_bool_key = _minimal_raw_inbound(t_max=1)
    bad_bool_key["items"]["SKU_A"]["pio_demand_o"] = {True: 8}
    with pytest.raises(ScenarioConfigError, match="bool"):
        load_scenario_dict({"inbound": bad_bool_key})

    bad_float_key = _minimal_raw_inbound(t_max=1)
    bad_float_key["items"]["SKU_A"]["pio_demand_o"] = {1.5: 8}
    with pytest.raises(ScenarioConfigError, match="float"):
        load_scenario_dict({"inbound": bad_float_key})

    colliding_keys = _minimal_raw_inbound(t_max=1)
    colliding_keys["items"]["SKU_A"]["pio_demand_o"] = {1: 8, "1": 8}
    with pytest.raises(ScenarioConfigError, match="duplicate"):
        load_scenario_dict({"inbound": colliding_keys})


def test_strict_enrichment_flags_reject_missing_derived_fields() -> None:
    """enrich_inbound=False and enrich_outbound=False enforce explicit ADR-V4-04 derived fields."""
    raw_inbound = _minimal_raw_inbound()
    raw_outbound = _minimal_raw_outbound()

    with pytest.raises(ScenarioConfigError):
        load_scenario_dict({"inbound": raw_inbound}, enrich_inbound=False)

    with pytest.raises(ScenarioConfigError):
        load_scenario_dict(
            {"inbound": raw_inbound, "reference_outbound": raw_outbound},
            enrich_inbound=True,
            enrich_outbound=False,
        )

    enriched_cfg = load_scenario_dict(
        {"inbound": raw_inbound, "reference_outbound": raw_outbound},
        enrich_inbound=True,
        enrich_outbound=True,
    )
    assert enriched_cfg.reference_outbound is not None
    explicit_dict = {
        "inbound": enriched_cfg.inbound.model_dump(),
        "reference_outbound": enriched_cfg.reference_outbound.model_dump(),
    }
    strict_cfg = load_scenario_dict(
        explicit_dict,
        enrich_inbound=False,
        enrich_outbound=False,
    )
    assert strict_cfg.inbound.items["SKU_A"].layers_per_pallet_lpp == 5
    assert strict_cfg.reference_outbound is not None
    assert strict_cfg.reference_outbound.item_schedules["SKU_A"].cumulative_cases_cr == {
        "1": 8,
        "2": 16,
        "3": 24,
        "4": 32,
    }


def test_rolling_horizon_validation_and_future_demand_guards() -> None:
    """Validate steps/num_steps/total_buckets, mode consistency, t_max bounds, and demand types."""
    base_inbound = _minimal_raw_inbound(t_max=4)

    # Default mode resolves to single_shot without rolling_horizon, rolling_horizon with it
    single_cfg = load_scenario_dict({"inbound": base_inbound})
    assert single_cfg.mode == "single_shot"

    rh_total = load_scenario_dict(
        {
            "inbound": base_inbound,
            "rolling_horizon": {
                "execution_buckets": 2,
                "total_buckets": 6,
                "zero_pad_future_demand": True,
            },
        }
    )
    assert rh_total.mode == "rolling_horizon"
    assert rh_total.rolling_horizon is not None
    assert rh_total.rolling_horizon.total_buckets == 6
    assert rh_total.rolling_horizon.num_steps is None

    # Equal steps and num_steps accepted cleanly
    rh_equal = load_scenario_dict(
        {
            "inbound": base_inbound,
            "rolling_horizon": {
                "execution_buckets": 2,
                "steps": 2,
                "num_steps": 2,
                "zero_pad_future_demand": True,
            },
        }
    )
    assert rh_equal.rolling_horizon is not None
    assert rh_equal.rolling_horizon.num_steps == 2

    invalid_cases: list[dict[str, Any]] = [
        # Both num_steps and total_buckets
        {
            "inbound": base_inbound,
            "rolling_horizon": {"execution_buckets": 2, "num_steps": 2, "total_buckets": 4},
        },
        # Neither num_steps/steps nor total_buckets
        {
            "inbound": base_inbound,
            "rolling_horizon": {"execution_buckets": 2},
        },
        # Conflicting steps vs num_steps
        {
            "inbound": base_inbound,
            "rolling_horizon": {"execution_buckets": 2, "steps": 2, "num_steps": 3},
        },
        # execution_buckets > t_max
        {
            "inbound": base_inbound,
            "rolling_horizon": {"execution_buckets": 5, "steps": 2},
        },
        # mode=rolling_horizon without block
        {
            "mode": "rolling_horizon",
            "inbound": base_inbound,
        },
        # mode=single_shot with rolling_horizon block
        {
            "mode": "single_shot",
            "inbound": base_inbound,
            "rolling_horizon": {"execution_buckets": 2, "steps": 2},
        },
        # Negative demand in list
        {
            "inbound": base_inbound,
            "rolling_horizon": {
                "execution_buckets": 2,
                "steps": 2,
                "future_demand": {"SKU_A": [8, -1, 8, 8]},
            },
        },
        # Boolean demand in dict
        {
            "inbound": base_inbound,
            "rolling_horizon": {
                "execution_buckets": 2,
                "steps": 2,
                "future_demand": {"SKU_A": {"1": True, "2": 8}},
            },
        },
        # Float demand in per-step list
        {
            "inbound": base_inbound,
            "rolling_horizon": {
                "execution_buckets": 2,
                "steps": 2,
                "future_demand": [{"SKU_A": [8.5, 8]}],
            },
        },
    ]

    for payload in invalid_cases:
        with pytest.raises(ScenarioConfigError):
            load_scenario_dict(payload)


def test_solver_config_parsing_and_static_schedule_resolution_without_mutation(
    tmp_path: Path,
) -> None:
    """Validate solver_cmd/command parsing, kind checks, path resolution, and immutability."""
    base_inbound = _minimal_raw_inbound()

    # String solver_cmd via 'command' alias infers kind='cli'
    cli_from_alias = load_scenario_dict(
        {
            "inbound": base_inbound,
            "solver": {"command": 'python -m simplified_warehouse_sim baseline-optimizer --flag "a b"'},
        }
    )
    assert cli_from_alias.solver.kind == "cli"
    assert cli_from_alias.solver.solver_cmd == [
        "python",
        "-m",
        "simplified_warehouse_sim",
        "baseline-optimizer",
        "--flag",
        "a b",
    ]

    # Sequence solver_cmd
    cli_from_list = load_scenario_dict(
        {
            "inbound": base_inbound,
            "solver": {"kind": "cli", "solver_cmd": ["python", "-m", "my_solver"]},
        }
    )
    assert cli_from_list.solver.solver_cmd == ["python", "-m", "my_solver"]

    invalid_solvers: list[dict[str, Any]] = [
        {"kind": "cli"},
        {"kind": "cli", "solver_cmd": None},
        {"kind": "cli", "solver_cmd": ""},
        {"kind": "cli", "solver_cmd": "   "},
        {"kind": "cli", "solver_cmd": []},
        {"kind": "cli", "solver_cmd": ["python", "   "]},
        {"kind": "cli", "solver_cmd": 'python -c "unbalanced'},
        {"kind": "cli", "solver_cmd": "echo hi", "command": "echo hi"},
        {"kind": "baseline", "solver_cmd": ["echo", "nope"]},
        {"kind": "static", "solver_cmd": "echo nope"},
        {"kind": "baseline", "accepted_statuses": []},
        {"kind": "static", "static_schedules": []},
        {"kind": "static", "static_schedules": ["   "]},
        {"kind": "baseline", "unknown_extra_field": 1},
    ]
    for bad_solver in invalid_solvers:
        with pytest.raises(ScenarioConfigError):
            load_scenario_dict({"inbound": base_inbound, "solver": bad_solver})

    # Relative path resolution against scenario file directory & non-mutation of caller dict
    scenario_dir = tmp_path / "nested"
    scenario_dir.mkdir()
    scenario_file = scenario_dir / "scen.yaml"
    scenario_file.write_text(
        """
name: "rel_static"
inbound:
  run_metadata:
    run_id: "SCEN-TEST-001"
    solver_strategy: "MILP"
    time_limit_seconds: 30
  horizon:
    t_max: 4
    t_bucket_duration: 15.0
  warehouse_config:
    total_capacity_s: 120
    safety_limit_s_lim: 80
    max_stations_a: 4
    max_station_spread_z_delta: 1
  policy:
    objective_weights: [0.1, 0.6, 0.15, 0.15]
    alpha_1_normal_penalty: 0.1
    alpha_2_safety_penalty: 5.0
    strict_deadline_mode: false
  items:
    SKU_A:
      layer_proc_time_l: 2.5
      max_pallets_per_bucket_k: 2
      cases_per_pallet_cpp: 40
      cases_per_layer_cpl: 8
      initial_inventory_i0: 16
      pio_demand_o: {1: 8, 2: 8, 3: 8, 4: 8}
solver:
  kind: "static"
  static_schedules:
    - "schedules/out1.json"
    - "/abs/out2.json"
""",
        encoding="utf-8",
    )
    loaded_file = load_scenario_file(scenario_file)
    assert loaded_file.solver.static_schedules == [
        str((scenario_dir / "schedules/out1.json").resolve()),
        "/abs/out2.json",
    ]

    caller_dict: dict[str, Any] = {
        "run_metadata": copy.deepcopy(base_inbound["run_metadata"]),
        "horizon": copy.deepcopy(base_inbound["horizon"]),
        "warehouse_config": copy.deepcopy(base_inbound["warehouse_config"]),
        "policy": copy.deepcopy(base_inbound["policy"]),
        "items": {
            "SKU_A": {
                **copy.deepcopy(base_inbound["items"]["SKU_A"]),
                "pio_demand_o": {1: 8, 2: 8, 3: 8, 4: 8},
            }
        },
        "solver": {
            "kind": "static",
            "static_schedules": ["rel/schedule.json", _minimal_raw_outbound()],
        },
    }
    caller_snapshot = copy.deepcopy(caller_dict)
    loaded_dict = load_scenario_dict(caller_dict, base_dir=scenario_dir)
    assert caller_dict == caller_snapshot
    assert loaded_dict.solver.static_schedules is not None
    assert loaded_dict.solver.static_schedules[0] == str(
        (scenario_dir / "rel/schedule.json").resolve()
    )
