"""CLI integration and simplified_warehouse_sim round-trip tests for Section 5.1 YAML export."""

from __future__ import annotations

import sys
from pathlib import Path

_SIMPLIFIED_SRC = Path(__file__).resolve().parents[2] / "simplified_warehouse_sim" / "src"
if str(_SIMPLIFIED_SRC) not in sys.path:
    sys.path.insert(0, str(_SIMPLIFIED_SRC))

from simplified_warehouse_sim.baseline_solver import (
    DeterministicBaselineSolverAdapter as BaselineSolverAdapter,
)
from simplified_warehouse_sim.orchestrator import RollingHorizonOrchestrator
from simplified_warehouse_sim.scenarios import load_scenario_file
from simplified_warehouse_sim.schedule_verifier import verify_outbound_schedule
from simplified_warehouse_sim.validation import validate_inbound_preflight
from warehouse_sim.main import main


def test_cli_export_at_genesis_duration_zero(tmp_path: Path) -> None:
    """Verify CLI --duration 0 --export-yaml exports initial t=0 state and validates in simplified_warehouse_sim."""
    out_yaml = tmp_path / "exports" / "nested" / "genesis_t0.yaml"
    exit_code = main(
        [
            "--config",
            "warehouse_sim/config/default_warehouse.yaml",
            "--db",
            f"sqlite:///{tmp_path / 'cli_t0.db'}",
            "--duration",
            "0",
            "--export-yaml",
            str(out_yaml),
            "--t-bucket-duration",
            "15",
            "--t-max",
            "4",
        ]
    )

    assert exit_code == 0
    assert out_yaml.is_file()

    scenario = load_scenario_file(out_yaml)
    preflight = validate_inbound_preflight(scenario.inbound)
    assert preflight.is_valid is True
    assert preflight.errors == []
    assert scenario.inbound.horizon.t_bucket_duration == 15.0
    assert scenario.inbound.horizon.t_max == 4
    assert scenario.inbound.run_metadata.run_id.endswith("_t0s")


def test_cli_export_live_and_replay_and_simplified_sim_execution(tmp_path: Path) -> None:
    """Verify CLI live post-step and historical replay (--export-sim-time) exports solve cleanly in simplified_warehouse_sim."""
    out_yaml = tmp_path / "live_t600.yaml"
    exit_code = main(
        [
            "--config",
            "warehouse_sim/config/default_warehouse.yaml",
            "--db",
            f"sqlite:///{tmp_path / 'cli_live.db'}",
            "--duration",
            "600",
            "--export-yaml",
            str(out_yaml),
            "--t-bucket-duration",
            "15",
            "--t-max",
            "4",
            "--safety-limit",
            "250",
            "--max-station-spread",
            "2",
            "--solver-strategy",
            "BASELINE",
            "--time-limit-seconds",
            "45",
        ]
    )

    assert exit_code == 0
    assert out_yaml.is_file()

    scenario = load_scenario_file(out_yaml)
    assert scenario.inbound.run_metadata.run_id.endswith("_t600s")
    assert scenario.inbound.run_metadata.solver_strategy == "BASELINE"
    assert scenario.inbound.run_metadata.time_limit_seconds == 45.0
    assert scenario.inbound.warehouse_config.safety_limit_s_lim == 250
    assert scenario.inbound.warehouse_config.max_station_spread_z_delta == 2

    solver = BaselineSolverAdapter()
    outbound = solver.solve(scenario.inbound)
    verification = verify_outbound_schedule(scenario.inbound, outbound)
    assert verification.is_valid is True
    assert verification.errors == []

    orchestrator = RollingHorizonOrchestrator(solver)
    single_shot_result = orchestrator.run_single_shot(scenario.inbound)
    assert single_shot_result.preflight.is_valid is True
    assert single_shot_result.verification.is_valid is True
    assert len(single_shot_result.trajectory) == 4

    # Historical replay export via --export-sim-time 120.0
    replay_yaml = tmp_path / "replay_t120.yaml"
    replay_exit_code = main(
        [
            "--config",
            "warehouse_sim/config/default_warehouse.yaml",
            "--db",
            f"sqlite:///{tmp_path / 'cli_replay.db'}",
            "--duration",
            "600",
            "--export-sim-time",
            "120.0",
            "--export-yaml",
            str(replay_yaml),
            "--t-bucket-duration",
            "15",
            "--t-max",
            "4",
        ]
    )

    assert replay_exit_code == 0
    assert replay_yaml.is_file()

    replay_scenario = load_scenario_file(replay_yaml)
    assert "t120s" in replay_scenario.inbound.run_metadata.run_id
    replay_outbound = solver.solve(replay_scenario.inbound)
    replay_verification = verify_outbound_schedule(replay_scenario.inbound, replay_outbound)
    assert replay_verification.is_valid is True
    assert replay_verification.errors == []


def test_cli_export_invalid_arguments_return_nonzero(tmp_path: Path) -> None:
    """Verify invalid CLI export flags return exit code 1 and do not write corrupt files."""
    bad_tmax_yaml = tmp_path / "bad.yaml"
    rc_tmax = main(
        [
            "--config",
            "warehouse_sim/config/default_warehouse.yaml",
            "--db",
            "sqlite:///:memory:",
            "--duration",
            "0",
            "--export-yaml",
            str(bad_tmax_yaml),
            "--t-max",
            "0",
        ]
    )
    assert rc_tmax == 1
    assert not bad_tmax_yaml.exists()

    bad_sim_time_yaml = tmp_path / "bad2.yaml"
    rc_sim_time = main(
        [
            "--config",
            "warehouse_sim/config/default_warehouse.yaml",
            "--db",
            "sqlite:///:memory:",
            "--duration",
            "0",
            "--export-yaml",
            str(bad_sim_time_yaml),
            "--export-sim-time",
            "-10",
        ]
    )
    assert rc_sim_time == 1
    assert not bad_sim_time_yaml.exists()

    bad_safety_yaml = tmp_path / "bad3.yaml"
    rc_safety = main(
        [
            "--config",
            "warehouse_sim/config/default_warehouse.yaml",
            "--db",
            "sqlite:///:memory:",
            "--duration",
            "0",
            "--export-yaml",
            str(bad_safety_yaml),
            "--safety-limit",
            "0",
        ]
    )
    assert rc_safety == 1
    assert not bad_safety_yaml.exists()

    # Without --export-yaml, --duration 0 is still rejected
    rc_duration_zero_no_export = main(
        [
            "--config",
            "warehouse_sim/config/default_warehouse.yaml",
            "--db",
            "sqlite:///:memory:",
            "--duration",
            "0",
        ]
    )
    assert rc_duration_zero_no_export == 1
