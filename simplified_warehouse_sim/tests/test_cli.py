"""End-to-end CLI tests across all 5 subcommands, dual entry points, and exit codes 0..4."""

from __future__ import annotations

import copy
import json
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

import simplified_warehouse_sim as sim
from simplified_warehouse_sim import (
    CLISolverAdapter,
    InboundPayload,
    OutboundErrorCode,
    OutboundPayload,
    OutboundVerificationResult,
    PreFlightErrorCode,
    PreFlightValidationResult,
    RollingHorizonRunResult,
    SingleShotRunResult,
    SolverExecutionError,
    cli_main,
)

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
SCENARIOS_DIR = PACKAGE_ROOT / "scenarios"
CONSOLE_SCRIPT = Path(sys.executable).parent / "simplified-warehouse-sim"


def _run_cli(
    args: list[str],
    *,
    use_console_script: bool = False,
    stdin_text: str | None = None,
) -> subprocess.CompletedProcess[str]:
    """Invoke the simulator CLI via ``python -m`` or the installed console script."""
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


def _raw_section_5_1_inbound(*, strict_deadline_mode: bool = False) -> dict[str, Any]:
    """Return canonical Section 5.1 raw Inbound JSON dictionary."""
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
    """Return literal Section 5.2 Outbound JSON containing the 24/18/18 theta1 typo."""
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


def _station_infeasible_strict_inbound() -> dict[str, Any]:
    """Return inbound that passes Section 4 pre-flight but violates station time under strict deadlines."""
    return {
        "run_metadata": {
            "run_id": "STATION-INFEAS-001",
            "solver_strategy": "BASELINE",
            "time_limit_seconds": 10.0,
        },
        "horizon": {
            "t_max": 1,
            "t_bucket_duration": 10.0,
        },
        "warehouse_config": {
            "total_capacity_s": 100,
            "safety_limit_s_lim": 50,
            "max_stations_a": 1,
            "max_station_spread_z_delta": 1,
        },
        "policy": {
            "objective_weights": [0.1, 0.6, 0.15, 0.15],
            "alpha_1_normal_penalty": 0.1,
            "alpha_2_safety_penalty": 4.0,
            "strict_deadline_mode": True,
        },
        "items": {
            "SKU_HEAVY": {
                "layer_proc_time_l": 12.0,
                "max_pallets_per_bucket_k": 1,
                "cases_per_pallet_cpp": 16,
                "cases_per_layer_cpl": 8,
                "initial_inventory_i0": 0,
                "pio_demand_o": {"1": 8},
            }
        },
    }


# ---------------------------------------------------------------------------
# Entry Points & Phase 4 Public Exports
# ---------------------------------------------------------------------------


def test_dual_cli_entry_points_and_phase4_exports() -> None:
    """Both module and console-script entry points work and Phase 4 symbols export cleanly."""
    assert CONSOLE_SCRIPT.exists(), f"Missing console script at {CONSOLE_SCRIPT}"

    for use_console in (False, True):
        proc = _run_cli(["--help"], use_console_script=use_console)
        assert proc.returncode == 0
        for subcmd in (
            "validate-inbound",
            "verify-schedule",
            "run-single-shot",
            "run-rolling-horizon",
            "baseline-optimizer",
        ):
            assert subcmd in proc.stdout

    expected_phase4 = {
        "ALLOWED_YAML_EXTENSIONS",
        "ScenarioConfigError",
        "ScenarioSolverConfig",
        "RollingHorizonScenarioConfig",
        "ScenarioConfig",
        "load_scenario_dict",
        "load_scenario_yaml",
        "load_scenario_file",
        "EXIT_SUCCESS",
        "EXIT_CONFIG_OR_USAGE_ERROR",
        "EXIT_PREFLIGHT_ERROR",
        "EXIT_VERIFICATION_ERROR",
        "EXIT_SOLVER_ERROR",
        "cli_main",
    }
    assert expected_phase4.issubset(set(sim.__all__))
    assert len(sim.__all__) == len(set(sim.__all__))
    for symbol in expected_phase4:
        assert hasattr(sim, symbol)
    assert callable(cli_main)


# ---------------------------------------------------------------------------
# 1. validate-inbound
# ---------------------------------------------------------------------------


def test_validate_inbound_scenario_and_json_paths(tmp_path: Path) -> None:
    """validate-inbound validates YAML scenarios and JSON payloads with expected outputs/exit codes."""
    scenario_path = SCENARIOS_DIR / "section_5_example.yaml"
    emit_path = tmp_path / "emitted" / "inbound.json"
    out_path = tmp_path / "out" / "preflight.json"

    proc = _run_cli(
        [
            "validate-inbound",
            "--scenario",
            str(scenario_path),
            "--emit-inbound",
            str(emit_path),
            "--include-inbound",
            "--output",
            str(out_path),
        ],
        use_console_script=True,
    )
    assert proc.returncode == 0
    assert proc.stdout == ""
    assert emit_path.exists()
    assert out_path.exists()

    emitted_inbound = InboundPayload.model_validate_json(
        emit_path.read_text(encoding="utf-8")
    )
    assert emitted_inbound.items["SKU_A"].layers_per_pallet_lpp == 5
    assert emitted_inbound.items["SKU_A"].cumulative_demand_co["4"] == 72

    bundle = json.loads(out_path.read_text(encoding="utf-8"))
    preflight = PreFlightValidationResult.model_validate(bundle["preflight"])
    included_inbound = InboundPayload.model_validate(bundle["inbound"])
    assert preflight.is_valid is True
    assert included_inbound == emitted_inbound

    # Raw Section 5.1 JSON: --enrich passes (exit 0), --no-enrich fails schema check (exit 1)
    raw_in_path = tmp_path / "raw_inbound.json"
    raw_in_path.write_text(json.dumps(_raw_section_5_1_inbound()), encoding="utf-8")

    proc_enrich = _run_cli(["validate-inbound", "--inbound-json", str(raw_in_path)])
    assert proc_enrich.returncode == 0
    pf_enrich = PreFlightValidationResult.model_validate_json(proc_enrich.stdout)
    assert pf_enrich.is_valid is True

    proc_no_enrich = _run_cli(
        ["validate-inbound", "--inbound-json", str(raw_in_path), "--no-enrich"]
    )
    assert proc_no_enrich.returncode == 1
    err_payload = json.loads(proc_no_enrich.stdout)
    assert err_payload["status"] == "error"
    assert err_payload["exit_code"] == 1

    # Enriched JSON with --no-enrich passes (exit 0)
    proc_pre_enriched = _run_cli(
        ["validate-inbound", "--inbound-json", str(emit_path), "--no-enrich"]
    )
    assert proc_pre_enriched.returncode == 0

    # Non-YAML scenario path is rejected (exit 1 per ADR-V4-14)
    proc_json_scen = _run_cli(["validate-inbound", "--scenario", str(raw_in_path)])
    assert proc_json_scen.returncode == 1


def test_validate_inbound_preflight_failures_exit_2(tmp_path: Path) -> None:
    """Section 4 pre-flight failures return exit code 2 with canonical error codes."""
    bad_div = _raw_section_5_1_inbound()
    bad_div["items"]["SKU_A"]["cases_per_pallet_cpp"] = 41
    bad_div_yaml = tmp_path / "bad_div.yaml"
    bad_div_yaml.write_text(yaml.safe_dump(bad_div), encoding="utf-8")

    proc_div = _run_cli(["validate-inbound", "--scenario", str(bad_div_yaml)])
    assert proc_div.returncode == 2
    pf_div = PreFlightValidationResult.model_validate_json(proc_div.stdout)
    assert pf_div.is_valid is False
    assert PreFlightErrorCode.ERR_LAYER_DIVISIBILITY in pf_div.error_codes

    bad_strict = _raw_section_5_1_inbound(strict_deadline_mode=True)
    bad_strict["items"]["SKU_A"]["max_pallets_per_bucket_k"] = 0
    bad_strict_json = tmp_path / "bad_strict.json"
    bad_strict_json.write_text(json.dumps(bad_strict), encoding="utf-8")

    proc_strict = _run_cli(
        ["validate-inbound", "--inbound-json", str(bad_strict_json)],
        use_console_script=True,
    )
    assert proc_strict.returncode == 2
    pf_strict = PreFlightValidationResult.model_validate_json(proc_strict.stdout)
    assert pf_strict.is_valid is False
    assert PreFlightErrorCode.ERR_STRICT_DEADLINE_INFEASIBLE in pf_strict.error_codes


# ---------------------------------------------------------------------------
# 2. verify-schedule
# ---------------------------------------------------------------------------


def test_verify_schedule_scenario_override_and_error_codes(tmp_path: Path) -> None:
    """verify-schedule verifies YAML/JSON schedules and emits exit codes 0, 1, 2, 3."""
    scen_path = SCENARIOS_DIR / "section_5_example.yaml"

    proc_ok = _run_cli(
        ["verify-schedule", "--scenario", str(scen_path)],
        use_console_script=True,
    )
    assert proc_ok.returncode == 0
    res_ok = OutboundVerificationResult.model_validate_json(proc_ok.stdout)
    assert res_ok.is_valid is True
    assert res_ok.objective.computed_objective_j == pytest.approx(2.75)
    assert res_ok.objective.reported_objective_j == pytest.approx(1.54)
    assert res_ok.objective.objective_matches is False

    # --enforce-objective-match triggers ERR_OBJECTIVE_MISMATCH (exit 3)
    proc_obj = _run_cli(
        [
            "verify-schedule",
            "--scenario",
            str(scen_path),
            "--enforce-objective-match",
        ]
    )
    assert proc_obj.returncode == 3
    res_obj = OutboundVerificationResult.model_validate_json(proc_obj.stdout)
    assert res_obj.is_valid is False
    assert OutboundErrorCode.ERR_OBJECTIVE_MISMATCH in res_obj.error_codes

    # Literal Section 5.2 (theta1 24/18/18) via --inbound-json + --outbound-json -> exit 3
    raw_in_path = tmp_path / "in.json"
    literal_out_path = tmp_path / "literal_out.json"
    raw_in_path.write_text(json.dumps(_raw_section_5_1_inbound()), encoding="utf-8")
    literal_out_path.write_text(
        json.dumps(_literal_section_5_2_outbound()), encoding="utf-8"
    )

    proc_phys = _run_cli(
        [
            "verify-schedule",
            "--inbound-json",
            str(raw_in_path),
            "--outbound-json",
            str(literal_out_path),
        ]
    )
    assert proc_phys.returncode == 3
    res_phys = OutboundVerificationResult.model_validate_json(proc_phys.stdout)
    assert OutboundErrorCode.ERR_RESERVE_UTILIZATION in res_phys.error_codes

    # --scenario + --outbound-json override works
    proc_override = _run_cli(
        [
            "verify-schedule",
            "--scenario",
            str(scen_path),
            "--outbound-json",
            str(literal_out_path),
        ]
    )
    assert proc_override.returncode == 3
    res_override = OutboundVerificationResult.model_validate_json(proc_override.stdout)
    assert OutboundErrorCode.ERR_RESERVE_UTILIZATION in res_override.error_codes

    # Pre-flight invalid inbound during verify-schedule -> exit 2
    bad_in = _raw_section_5_1_inbound()
    bad_in["warehouse_config"]["safety_limit_s_lim"] = 160
    bad_in_path = tmp_path / "bad_in.json"
    bad_in_path.write_text(json.dumps(bad_in), encoding="utf-8")
    proc_pf = _run_cli(
        [
            "verify-schedule",
            "--inbound-json",
            str(bad_in_path),
            "--outbound-json",
            str(literal_out_path),
        ]
    )
    assert proc_pf.returncode == 2
    res_pf = OutboundVerificationResult.model_validate_json(proc_pf.stdout)
    assert res_pf.preflight_result.is_valid is False

    # Missing reference_outbound without --outbound-json -> exit 1
    proc_missing_ref = _run_cli(
        [
            "verify-schedule",
            "--scenario",
            str(SCENARIOS_DIR / "strict_deadline_example.yaml"),
        ]
    )
    assert proc_missing_ref.returncode == 1

    # Conflicting --scenario + --inbound-json -> exit 1
    proc_conflict = _run_cli(
        [
            "verify-schedule",
            "--scenario",
            str(scen_path),
            "--inbound-json",
            str(raw_in_path),
        ]
    )
    assert proc_conflict.returncode == 1


# ---------------------------------------------------------------------------
# 3. run-single-shot
# ---------------------------------------------------------------------------


def test_run_single_shot_static_baseline_cli_and_exit_codes(tmp_path: Path) -> None:
    """run-single-shot runs static, baseline, and external CLI solver and preserves exit codes 0..4."""
    sec5_yaml = SCENARIOS_DIR / "section_5_example.yaml"
    strict_yaml = SCENARIOS_DIR / "strict_deadline_example.yaml"

    # 1. Static scenario default -> exit 0
    proc_static = _run_cli(
        ["run-single-shot", "--scenario", str(sec5_yaml)],
        use_console_script=True,
    )
    assert proc_static.returncode == 0
    res_static = SingleShotRunResult.model_validate_json(proc_static.stdout)
    assert res_static.verification.is_valid is True
    assert res_static.kpis.executed_buckets == 4
    assert res_static.kpis.total_replenished_cases == 132
    assert res_static.objective.computed_objective_j == pytest.approx(2.75)

    # 2. Strict deadline baseline scenario -> exit 0, zero backlog, objective matched
    proc_strict = _run_cli(["run-single-shot", "--scenario", str(strict_yaml)])
    assert proc_strict.returncode == 0
    res_strict = SingleShotRunResult.model_validate_json(proc_strict.stdout)
    assert res_strict.verification.is_valid is True
    assert res_strict.verification.enforce_objective_match is True
    assert res_strict.objective.objective_matches is True
    assert res_strict.kpis.total_backlog_case_buckets == pytest.approx(0.0)

    # 3. External CLI subprocess via baseline-optimizer -> exit 0
    solver_cmd = shlex.join([str(CONSOLE_SCRIPT), "baseline-optimizer"])
    out_file = tmp_path / "single_cli.json"
    proc_cli = _run_cli(
        [
            "run-single-shot",
            "--scenario",
            str(sec5_yaml),
            "--solver",
            "cli",
            "--solver-cmd",
            solver_cmd,
            "--enforce-objective-match",
            "--output",
            str(out_file),
        ],
        use_console_script=True,
    )
    assert proc_cli.returncode == 0
    assert out_file.exists()
    res_cli = SingleShotRunResult.model_validate_json(
        out_file.read_text(encoding="utf-8")
    )
    assert res_cli.verification.is_valid is True
    assert res_cli.objective.objective_matches is True

    # 4. --inbound-json + --time-limit override -> exit 0
    raw_in_path = tmp_path / "raw_single.json"
    raw_in_path.write_text(json.dumps(_raw_section_5_1_inbound()), encoding="utf-8")
    proc_in_json = _run_cli(
        [
            "run-single-shot",
            "--inbound-json",
            str(raw_in_path),
            "--time-limit",
            "12.5",
        ]
    )
    assert proc_in_json.returncode == 0
    res_in_json = SingleShotRunResult.model_validate_json(proc_in_json.stdout)
    assert res_in_json.inbound.run_metadata.time_limit_seconds == pytest.approx(12.5)

    # 5. Exit code 4: failing CLI solver command
    fail_cmd = shlex.join([sys.executable, "-c", "import sys; sys.stderr.write('boom'); sys.exit(9)"])
    proc_fail_solver = _run_cli(
        [
            "run-single-shot",
            "--scenario",
            str(sec5_yaml),
            "--solver",
            "cli",
            "--solver-cmd",
            fail_cmd,
        ]
    )
    assert proc_fail_solver.returncode == 4
    err_solver = json.loads(proc_fail_solver.stdout)
    assert err_solver["exit_code"] == 4
    assert err_solver["error_type"] == "SolverExecutionError"

    # 6. Exit code 3: schedule verification failure (--enforce-objective-match on section_5_example)
    proc_verif_err = _run_cli(
        [
            "run-single-shot",
            "--scenario",
            str(sec5_yaml),
            "--enforce-objective-match",
        ]
    )
    assert proc_verif_err.returncode == 3
    err_verif = json.loads(proc_verif_err.stdout)
    assert err_verif["exit_code"] == 3
    assert err_verif["error_type"] == "ScheduleVerificationError"

    # 7. Exit code 2: pre-flight validation failure
    bad_pf = _raw_section_5_1_inbound()
    bad_pf["policy"]["objective_weights"] = [0.2, 0.2, 0.2, 0.2]
    bad_pf_path = tmp_path / "bad_pf.json"
    bad_pf_path.write_text(json.dumps(bad_pf), encoding="utf-8")
    proc_pf_err = _run_cli(["run-single-shot", "--inbound-json", str(bad_pf_path)])
    assert proc_pf_err.returncode == 2
    err_pf = json.loads(proc_pf_err.stdout)
    assert err_pf["exit_code"] == 2
    assert err_pf["error_type"] == "PreFlightValidationError"

    # 8. Exit code 1: bad CLI flags (explicitly NOT argparse's default 2) & invalid numeric overrides
    proc_bad_flag = _run_cli(["run-single-shot", "--unknown-flag"])
    assert proc_bad_flag.returncode == 1
    err_flag = json.loads(proc_bad_flag.stderr)
    assert err_flag["exit_code"] == 1
    assert err_flag["error_type"] == "CLIUsageError"

    proc_bad_tl = _run_cli(
        ["run-single-shot", "--scenario", str(sec5_yaml), "--time-limit", "0"]
    )
    assert proc_bad_tl.returncode == 1


# ---------------------------------------------------------------------------
# 4. run-rolling-horizon
# ---------------------------------------------------------------------------


def test_run_rolling_horizon_cli_and_overrides(tmp_path: Path) -> None:
    """run-rolling-horizon runs 3-step scenario with baseline and CLI solver parity + overrides."""
    rh_yaml = SCENARIOS_DIR / "rolling_horizon_example.yaml"

    # 1. Default baseline run from scenario
    proc_base = _run_cli(
        ["run-rolling-horizon", "--scenario", str(rh_yaml)],
        use_console_script=True,
    )
    assert proc_base.returncode == 0
    res_base = RollingHorizonRunResult.model_validate_json(proc_base.stdout)
    assert res_base.total_steps == 3
    assert res_base.total_executed_buckets == 6
    assert len(res_base.trajectory) == 6
    for pair in res_base.payload_pairs:
        sched = pair.outbound.item_schedules["SKU_SINGLE_LAYER"]
        assert all(v == 0 for v in sched.partial_pallets_p_part.values())
        assert all(v == 0 for v in sched.partial_pallet_layers_n_part.values())

    # 2. External CLI solver parity using baseline-optimizer
    solver_cmd = shlex.join([str(CONSOLE_SCRIPT), "baseline-optimizer"])
    proc_cli = _run_cli(
        [
            "run-rolling-horizon",
            "--scenario",
            str(rh_yaml),
            "--solver",
            "cli",
            "--solver-cmd",
            solver_cmd,
        ]
    )
    assert proc_cli.returncode == 0
    res_cli = RollingHorizonRunResult.model_validate_json(proc_cli.stdout)
    assert res_cli.kpis == res_base.kpis
    assert res_cli.trajectory == res_base.trajectory
    assert res_cli.final_state == res_base.final_state

    # 3. CLI overrides: --execution-buckets, --total-buckets, --zero-pad-future-demand, --output
    out_path = tmp_path / "rh_override.json"
    proc_override = _run_cli(
        [
            "run-rolling-horizon",
            "--scenario",
            str(rh_yaml),
            "--execution-buckets",
            "2",
            "--total-buckets",
            "5",
            "--zero-pad-future-demand",
            "--output",
            str(out_path),
        ]
    )
    assert proc_override.returncode == 0
    res_override = RollingHorizonRunResult.model_validate_json(
        out_path.read_text(encoding="utf-8")
    )
    assert res_override.total_steps == 3
    assert res_override.total_executed_buckets == 5

    # 4. --steps override clears scenario total_buckets if present
    raw_scen = yaml.safe_load(rh_yaml.read_text(encoding="utf-8"))
    raw_scen["rolling_horizon"].pop("steps")
    raw_scen["rolling_horizon"]["total_buckets"] = 6
    tb_yaml = tmp_path / "rh_total_buckets.yaml"
    tb_yaml.write_text(yaml.safe_dump(raw_scen), encoding="utf-8")
    proc_steps = _run_cli(
        [
            "run-rolling-horizon",
            "--scenario",
            str(tb_yaml),
            "--steps",
            "2",
        ]
    )
    assert proc_steps.returncode == 0
    res_steps = RollingHorizonRunResult.model_validate_json(proc_steps.stdout)
    assert res_steps.total_steps == 2
    assert res_steps.total_executed_buckets == 4

    # 5. Single-shot scenario without --execution-buckets/--steps fails exit 1; works with flags + zero-pad
    sec5_yaml = SCENARIOS_DIR / "section_5_example.yaml"
    proc_missing_rh = _run_cli(["run-rolling-horizon", "--scenario", str(sec5_yaml)])
    assert proc_missing_rh.returncode == 1

    proc_ad_hoc = _run_cli(
        [
            "run-rolling-horizon",
            "--scenario",
            str(sec5_yaml),
            "--solver",
            "baseline",
            "--execution-buckets",
            "2",
            "--steps",
            "2",
            "--zero-pad-future-demand",
        ]
    )
    assert proc_ad_hoc.returncode == 0
    res_ad_hoc = RollingHorizonRunResult.model_validate_json(proc_ad_hoc.stdout)
    assert res_ad_hoc.total_steps == 2
    assert res_ad_hoc.total_executed_buckets == 4


# ---------------------------------------------------------------------------
# 5. baseline-optimizer
# ---------------------------------------------------------------------------


def test_baseline_optimizer_pipe_raw_outbound_and_errors(tmp_path: Path) -> None:
    """baseline-optimizer reads stdin/file, supports --raw-outbound, and writes errors to stderr."""
    raw_in = _raw_section_5_1_inbound()
    raw_in_text = json.dumps(raw_in)

    # 1. Pipe raw Section 5.1 JSON via stdin -> stdout OutboundPayload JSON
    proc_ok = _run_cli(
        ["baseline-optimizer", "--status", "OPTIMAL"],
        use_console_script=True,
        stdin_text=raw_in_text,
    )
    assert proc_ok.returncode == 0
    assert proc_ok.stderr == ""
    outbound = OutboundPayload.model_validate_json(proc_ok.stdout)
    assert outbound.run_metadata.run_id == raw_in["run_metadata"]["run_id"]
    assert outbound.run_metadata.status == "OPTIMAL"

    # 2. --raw-outbound strips derived fields; CLISolverAdapter auto_enrich toggle enforces ADR-V4-11
    proc_raw = _run_cli(
        ["baseline-optimizer", "--raw-outbound"],
        stdin_text=raw_in_text,
    )
    assert proc_raw.returncode == 0
    raw_out_dict = json.loads(proc_raw.stdout)
    for sku_sched in raw_out_dict["item_schedules"].values():
        assert "total_pallets_retrieved" not in sku_sched
        assert "cumulative_cases_cr" not in sku_sched
        assert "cumulative_workload_cw" not in sku_sched
        assert "net_stock_ns" not in sku_sched

    enriched_in = sim.enrich_inbound_payload(raw_in)
    adapter_auto = CLISolverAdapter(
        [str(CONSOLE_SCRIPT), "baseline-optimizer", "--raw-outbound"],
        auto_enrich_outbound=True,
    )
    adapted_ok = adapter_auto.solve(enriched_in)
    assert isinstance(adapted_ok, OutboundPayload)

    adapter_strict = CLISolverAdapter(
        [str(CONSOLE_SCRIPT), "baseline-optimizer", "--raw-outbound"],
        auto_enrich_outbound=False,
    )
    with pytest.raises(SolverExecutionError, match="strict raw mode"):
        adapter_strict.solve(enriched_in)

    # 3. Error exit codes write structured JSON to stderr and leave stdout empty
    proc_bad_json = _run_cli(["baseline-optimizer"], stdin_text="{invalid-json")
    assert proc_bad_json.returncode == 1
    assert proc_bad_json.stdout == ""
    err_json = json.loads(proc_bad_json.stderr)
    assert err_json["exit_code"] == 1

    bad_pf = copy.deepcopy(raw_in)
    bad_pf["items"]["SKU_B"]["cases_per_pallet_cpp"] = 37
    proc_pf = _run_cli(["baseline-optimizer"], stdin_text=json.dumps(bad_pf))
    assert proc_pf.returncode == 2
    assert proc_pf.stdout == ""
    err_pf = json.loads(proc_pf.stderr)
    assert err_pf["exit_code"] == 2
    assert err_pf["error_type"] == "PreFlightValidationError"

    infeasible_in = _station_infeasible_strict_inbound()
    proc_infeas = _run_cli(
        ["baseline-optimizer"],
        stdin_text=json.dumps(infeasible_in),
        use_console_script=True,
    )
    assert proc_infeas.returncode == 4
    assert proc_infeas.stdout == ""
    err_infeas = json.loads(proc_infeas.stderr)
    assert err_infeas["exit_code"] == 4
    assert err_infeas["error_type"] == "SolverExecutionError"

    # 4. --input and --output file mode + --no-enrich-inbound check
    in_file = tmp_path / "pipe_in.json"
    out_file = tmp_path / "pipe_out.json"
    in_file.write_text(raw_in_text, encoding="utf-8")

    proc_no_enrich = _run_cli(
        ["baseline-optimizer", "--input", str(in_file), "--no-enrich-inbound"]
    )
    assert proc_no_enrich.returncode == 1
    assert proc_no_enrich.stdout == ""

    proc_files = _run_cli(
        ["baseline-optimizer", "--input", str(in_file), "--output", str(out_file)]
    )
    assert proc_files.returncode == 0
    assert out_file.exists()
    OutboundPayload.model_validate_json(out_file.read_text(encoding="utf-8"))


def test_in_process_cli_main_sync_run_id_and_edge_guards(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """In-process cli_main handles --sync-run-id, static overrides, and usage guards with exit 1."""
    # Missing subcommand returns exit code 1 (not argparse default 2)
    assert cli_main([]) == 1
    captured = capsys.readouterr()
    assert json.loads(captured.err)["exit_code"] == 1

    # --sync-run-id allows replaying a static schedule with mismatched run_id
    raw_in = _raw_section_5_1_inbound()
    raw_in["run_metadata"]["run_id"] = "CUSTOM-RUN-999"
    in_path = tmp_path / "custom_in.json"
    in_path.write_text(json.dumps(raw_in), encoding="utf-8")

    # Use corrected theta1 values with mismatched run_id
    out_mismatch = _literal_section_5_2_outbound()
    out_mismatch["reserve_utilization"]["normal_utilization_theta1"] = {
        "1": 22.0,
        "2": 16.0,
        "3": 16.0,
        "4": 16.0,
    }
    out_path = tmp_path / "out_mismatch.json"
    out_path.write_text(json.dumps(out_mismatch), encoding="utf-8")

    rc_no_sync = cli_main(
        [
            "run-single-shot",
            "--inbound-json",
            str(in_path),
            "--outbound-json",
            str(out_path),
        ]
    )
    assert rc_no_sync == 3
    capsys.readouterr()

    rc_sync = cli_main(
        [
            "run-single-shot",
            "--inbound-json",
            str(in_path),
            "--outbound-json",
            str(out_path),
            "--sync-run-id",
        ]
    )
    assert rc_sync == 0
    res_sync = SingleShotRunResult.model_validate_json(capsys.readouterr().out)
    assert res_sync.outbound.run_metadata.run_id == "CUSTOM-RUN-999"

    # Static without outbound source, bad shlex quotes, and invalid numeric flags -> exit 1
    assert cli_main(["run-single-shot", "--inbound-json", str(in_path), "--solver", "static"]) == 1
    assert (
        cli_main(
            [
                "run-single-shot",
                "--inbound-json",
                str(in_path),
                "--solver",
                "cli",
                "--solver-cmd",
                "unclosed 'quote",
            ]
        )
        == 1
    )
    assert cli_main(["run-single-shot", "--inbound-json", str(in_path), "--timeout-seconds", "-1"]) == 1
    assert cli_main(["run-single-shot", "--inbound-json", str(in_path), "--objective-tol", "-0.5"]) == 1
    assert (
        cli_main(
            [
                "run-rolling-horizon",
                "--scenario",
                str(SCENARIOS_DIR / "rolling_horizon_example.yaml"),
                "--execution-buckets",
                "0",
            ]
        )
        == 1
    )
    capsys.readouterr()

