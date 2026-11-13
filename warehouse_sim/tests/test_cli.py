"""Integration and functional test suite for the warehouse simulation CLI and multi-state runner."""

from __future__ import annotations

import signal
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from rich.console import Console

from warehouse_sim.main import (
    build_parser,
    handle_shutdown,
    main,
    render_telemetry_table,
    resolve_config_path,
    run_demo_multi_state,
)
from warehouse_sim.src.services.sim_service import SimulationManager

DEFAULT_CONFIG_PATH = Path("warehouse_sim/config/default_warehouse.yaml").resolve()
HIGH_TP_CONFIG_PATH = Path("warehouse_sim/config/high_throughput_warehouse.yaml").resolve()


class TestCliArgumentParsing:
    """Verifies CLI argument parsing with default and custom arguments."""

    def test_argument_defaults(self):
        parser = build_parser()
        args = parser.parse_args([])
        assert args.config == "warehouse_sim/config/default_warehouse.yaml"
        assert args.speed == 10000.0
        assert args.duration == 7200.0
        assert args.db == "warehouse_sim/data/warehouse_sim.db"
        assert args.demo_multi_state is False

    def test_argument_custom_values(self):
        parser = build_parser()
        args = parser.parse_args(
            [
                "--config",
                "custom_warehouse.yaml",
                "--speed",
                "2500.5",
                "--duration",
                "1800.0",
                "--db",
                "sqlite:///tmp/custom.db",
                "--demo-multi-state",
            ]
        )
        assert args.config == "custom_warehouse.yaml"
        assert args.speed == 2500.5
        assert args.duration == 1800.0
        assert args.db == "sqlite:///tmp/custom.db"
        assert args.demo_multi_state is True

    def test_config_path_resolution(self):
        resolved = resolve_config_path("warehouse_sim/config/default_warehouse.yaml")
        assert resolved.is_file()
        assert resolved.name == "default_warehouse.yaml"


class TestCliValidationAndErrors:
    """Verifies CLI input validation and exit code error handling."""

    def test_invalid_speed_too_low(self, tmp_path: Path):
        db_path = str(tmp_path / "test.db")
        code = main(["--speed", "0.05", "--db", db_path])
        assert code == 1

    def test_invalid_speed_too_high(self, tmp_path: Path):
        db_path = str(tmp_path / "test.db")
        code = main(["--speed", "15000.0", "--db", db_path])
        assert code == 1

    def test_invalid_duration_negative(self, tmp_path: Path):
        db_path = str(tmp_path / "test.db")
        code = main(["--duration", "-50.0", "--db", db_path])
        assert code == 1

    def test_missing_config_file(self, tmp_path: Path):
        db_path = str(tmp_path / "test.db")
        code = main(["--config", "nonexistent_warehouse_sim_file.yaml", "--db", db_path])
        assert code == 1


class TestCliExecutionWorkflow:
    """Verifies end-to-end simulation runs through the CLI main() entrypoint."""

    def test_normal_cli_run_creates_state_and_checkpoint(self, tmp_path: Path):
        temp_db = str(tmp_path / "cli_run.db")
        argv = [
            "--config",
            str(DEFAULT_CONFIG_PATH),
            "--speed",
            "1000.0",
            "--duration",
            "60.0",
            "--db",
            temp_db,
        ]

        exit_code = main(argv)
        assert exit_code == 0

        # Verify state and checkpoint in SQLite
        sim_manager = SimulationManager(db_url=temp_db)
        states = sim_manager.list_states()
        assert len(states) == 1
        state = states[0]
        assert state.profile_name == "default_warehouse"
        assert state.state_name.startswith("cli_run_")
        assert state.sim_time >= 60.0

        # Checkpoints: GENESIS + run_complete
        ckpts = sim_manager.list_checkpoints(state.state_id)
        ckpt_names = {c.checkpoint_name for c in ckpts}
        assert "run_complete" in ckpt_names
        assert "GENESIS" in ckpt_names

    def test_cli_database_isolation(self, tmp_path: Path):
        db1 = str(tmp_path / "warehouse_1.db")
        db2 = str(tmp_path / "warehouse_2.db")

        code1 = main(
            ["--config", str(DEFAULT_CONFIG_PATH), "--speed", "1000.0", "--duration", "10.0", "--db", db1]
        )
        assert code1 == 0

        code2 = main(
            ["--config", str(DEFAULT_CONFIG_PATH), "--speed", "1000.0", "--duration", "20.0", "--db", db2]
        )
        assert code2 == 0

        mgr1 = SimulationManager(db_url=db1)
        mgr2 = SimulationManager(db_url=db2)

        states1 = mgr1.list_states()
        states2 = mgr2.list_states()

        assert len(states1) == 1
        assert len(states2) == 1
        assert states1[0].state_id != states2[0].state_id
        assert states1[0].sim_time == pytest.approx(10.0, abs=1.0)
        assert states2[0].sim_time == pytest.approx(20.0, abs=1.0)


class TestCliSignalHandling:
    """Verifies graceful SIGINT/SIGTERM pause-and-save shutdown handling."""

    def test_handle_shutdown_pauses_and_saves_checkpoint(self, tmp_path: Path):
        temp_db = str(tmp_path / "shutdown.db")
        mgr = SimulationManager(db_url=temp_db)
        cfg = mgr.load_config(DEFAULT_CONFIG_PATH)
        state_dto = mgr.create_state(cfg.profile_name, "shutdown_state")
        mgr.step(15.0)

        mock_console = Console(record=True)

        with pytest.raises(SystemExit) as exc_info:
            handle_shutdown(signal.SIGINT, None, sim_manager=mgr, console=mock_console)

        assert exc_info.value.code == 0

        # Verify that shutdown_checkpoint was committed to the DB
        verify_mgr = SimulationManager(db_url=temp_db)
        ckpts = verify_mgr.list_checkpoints(state_dto.state_id)
        shutdown_ckpts = [c for c in ckpts if c.checkpoint_name == "shutdown_checkpoint"]
        assert len(shutdown_ckpts) == 1
        assert shutdown_ckpts[0].sim_time == pytest.approx(15.0, abs=1.0)

        output = mock_console.export_text()
        assert "Shutdown signal received" in output
        assert "Shutdown checkpoint" in output

    def test_handle_shutdown_with_mock_manager(self):
        mock_mgr = MagicMock(spec=SimulationManager)
        mock_ckpt = MagicMock()
        mock_ckpt.checkpoint_name = "shutdown_checkpoint"
        mock_mgr.save_state.return_value = mock_ckpt

        mock_console = Console(record=True)

        with pytest.raises(SystemExit) as exc_info:
            handle_shutdown(signal.SIGTERM, None, sim_manager=mock_mgr, console=mock_console)

        assert exc_info.value.code == 0
        mock_mgr.pause.assert_called_once()
        mock_mgr.save_state.assert_called_once_with("shutdown_checkpoint")


class TestCliTelemetryRendering:
    """Verifies that rich telemetry tables format without errors."""

    def test_render_telemetry_table_output(self, tmp_path: Path):
        temp_db = str(tmp_path / "render.db")
        mgr = SimulationManager(db_url=temp_db)
        cfg = mgr.load_config(DEFAULT_CONFIG_PATH)
        mgr.create_state(cfg.profile_name, "render_state")
        mgr.step(10.0)
        metrics = mgr.get_metrics()

        console = Console(record=True, width=120)
        render_telemetry_table(metrics, console)
        output = console.export_text()

        assert "Warehouse Simulation Telemetry Summary" in output
        assert "Simulation Overview" in output
        assert "Storage Buffers" in output
        assert "Stations" in output
        assert "Order Queues & SLA" in output
        assert "High Bay Pallets" in output
        assert "Picking Reserve Utilization" in output
        assert "SLA On-Time %" in output


class TestCliMultiStateDemo:
    """Verifies the complete 5-step automated multi-profile verification workflow."""

    def test_demo_multi_state_execution(self, tmp_path: Path):
        temp_db = str(tmp_path / "demo_multi_state.db")
        console = Console(record=True)

        exit_code = run_demo_multi_state(temp_db, console=console)
        assert exit_code == 0

        # Verify DB contents
        mgr = SimulationManager(db_url=temp_db)
        states = mgr.list_states()
        state_names = {s.state_name for s in states}
        assert "demo_default" in state_names
        assert "demo_high_tp" in state_names

        default_state = next(s for s in states if s.state_name == "demo_default")
        high_tp_state = next(s for s in states if s.state_name == "demo_high_tp")

        default_ckpts = mgr.list_checkpoints(default_state.state_id)
        high_tp_ckpts = mgr.list_checkpoints(high_tp_state.state_id)

        assert any(c.checkpoint_name == "GENESIS" for c in default_ckpts)
        assert any(c.checkpoint_name == "high_tp_1h" for c in high_tp_ckpts)

        output = console.export_text()
        assert "Multi-Profile State Isolation & Determinism Verification" in output
        assert "All multi-profile isolation and determinism checks passed successfully!" in output
