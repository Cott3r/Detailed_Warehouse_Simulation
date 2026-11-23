"""Command-line interface and multi-state verification runner for warehouse simulation."""

from __future__ import annotations

import argparse
import os
import signal
import sys
import time
from pathlib import Path
from typing import Any, List, Optional
from uuid import UUID

# Ensure repository root is on sys.path when executed directly as a script
_repo_root = Path(__file__).resolve().parent.parent
if str(_repo_root) not in sys.path:
    sys.path.insert(0, str(_repo_root))

from rich import box
from rich.console import Console
from rich.table import Table

from warehouse_sim.src.models import CheckpointType, DomainError, SimulationRunStatus
from warehouse_sim.src.services.sim_service import (
    CheckpointSummaryDTO,
    SimulationManager,
    StateSummaryDTO,
    WarehouseMetricsSnapshot,
    format_sim_time,
)

# Global handles for signal handler fallback
_active_sim_manager: Optional[SimulationManager] = None
_active_console: Optional[Console] = None


def resolve_config_path(config_str: str | Path) -> Path:
    """Resolves a YAML configuration file path robustly across execution working directories."""
    p = Path(config_str)
    if p.is_file():
        return p.resolve()
    base_dir = Path(__file__).resolve().parent
    candidate = base_dir / config_str
    if candidate.is_file():
        return candidate.resolve()
    if str(config_str).startswith("warehouse_sim/"):
        stripped = str(config_str)[len("warehouse_sim/") :]
        candidate = base_dir / stripped
        if candidate.is_file():
            return candidate.resolve()
    candidate = base_dir / "config" / p.name
    if candidate.is_file():
        return candidate.resolve()
    candidate = base_dir.parent / config_str
    if candidate.is_file():
        return candidate.resolve()
    return p.resolve()


def render_telemetry_table(metrics: WarehouseMetricsSnapshot, console: Optional[Console] = None) -> None:
    """Renders a styled rich table summarizing simulation telemetry."""
    con = console or Console()
    table = Table(title="Warehouse Simulation Telemetry Summary", box=box.ROUNDED)
    table.add_column("Metric Category", style="cyan", no_wrap=True)
    table.add_column("Property", style="magenta")
    table.add_column("Value", style="green")

    # Simulation Overview
    status_str = metrics.run_status.value if hasattr(metrics.run_status, "value") else str(metrics.run_status)
    table.add_row("Simulation Overview", "Profile Name", str(metrics.profile_name))
    table.add_row("Simulation Overview", "State Name", str(metrics.state_name))
    table.add_row("Simulation Overview", "Simulated Time", f"{metrics.sim_time_formatted} ({metrics.sim_time_s:.1f}s)")
    table.add_row("Simulation Overview", "Speed Multiplier", f"{metrics.speed_multiplier:.1f}x")
    table.add_row("Simulation Overview", "Run Status", status_str)
    table.add_row("Simulation Overview", "Hours of Supply", f"{metrics.picking_reserve.hours_of_supply:.2f}h")
    table.add_row("Simulation Overview", "State Digest", f"{metrics.state_digest[:16]}... ({metrics.state_digest})")

    table.add_section()

    # Storage Buffers
    table.add_row("Storage Buffers", "High Bay Pallets", str(metrics.high_bay_pallets_count))
    table.add_row("Storage Buffers", "Shipping Buffer Pallets", str(metrics.shipping_buffer_pallets_count))
    table.add_row(
        "Storage Buffers",
        "Picking Reserve Trays",
        f"{metrics.picking_reserve.current_trays} / {metrics.picking_reserve.max_trays}",
    )
    table.add_row("Storage Buffers", "Inbound Reserved Trays", str(metrics.picking_reserve.inbound_reserved_trays))
    table.add_row("Storage Buffers", "Picking Reserve Utilization", f"{metrics.picking_reserve.utilization_pct:.1f}%")
    table.add_row("Storage Buffers", "Distinct SKUs in Reserve", str(metrics.picking_reserve.distinct_skus_in_reserve))

    table.add_section()

    # Repacking & Picking Stations
    table.add_row(
        "Stations",
        "Repacking Robot",
        f"Total: {metrics.repacking_robot_stations.total_stations}, Busy: {metrics.repacking_robot_stations.busy_stations}, Idle: {metrics.repacking_robot_stations.idle_stations} ({metrics.repacking_robot_stations.utilization_pct:.1f}%)",
    )
    table.add_row(
        "Stations",
        "Repacking Worker",
        f"Total: {metrics.repacking_worker_stations.total_stations}, Busy: {metrics.repacking_worker_stations.busy_stations}, Idle: {metrics.repacking_worker_stations.idle_stations} ({metrics.repacking_worker_stations.utilization_pct:.1f}%)",
    )
    table.add_row(
        "Stations",
        "Picking Robot",
        f"Total: {metrics.picking_robot_stations.total_stations}, Busy: {metrics.picking_robot_stations.busy_stations}, Idle: {metrics.picking_robot_stations.idle_stations} ({metrics.picking_robot_stations.utilization_pct:.1f}%)",
    )

    table.add_section()

    # Order Queues & SLA
    table.add_row(
        "Order Queues & SLA",
        "RPO Counts",
        f"Planned: {metrics.rpo_counts.planned}, Rel: {metrics.rpo_counts.released}, InProg: {metrics.rpo_counts.in_progress}, Done: {metrics.rpo_counts.completed}, Blocked: {metrics.rpo_counts.blocked}",
    )
    table.add_row(
        "Order Queues & SLA",
        "PIO Counts",
        f"Planned: {metrics.pio_counts.planned}, Rel: {metrics.pio_counts.released}, InProg: {metrics.pio_counts.in_progress}, Done: {metrics.pio_counts.completed}, Blocked: {metrics.pio_counts.blocked}",
    )
    table.add_row(
        "Order Queues & SLA",
        "TPO Counts",
        f"Planned: {metrics.tpo_counts.planned}, Rel: {metrics.tpo_counts.released}, InProg: {metrics.tpo_counts.in_progress}, Done: {metrics.tpo_counts.completed}",
    )
    table.add_row("Order Queues & SLA", "SLA On-Time %", f"{metrics.sla_on_time_pct:.1f}%")

    con.print(table)


def handle_shutdown(
    signum: int,
    frame: Any = None,
    sim_manager: Optional[SimulationManager] = None,
    console: Optional[Console] = None,
) -> None:
    """Handles SIGINT/SIGTERM by pausing simulation and persisting shutdown checkpoint."""
    mgr = sim_manager or _active_sim_manager
    con = console or _active_console or Console()
    con.print("[yellow]Shutdown signal received. Pausing simulation and saving checkpoint...[/yellow]")
    if mgr is not None:
        try:
            mgr.pause()
        except Exception as e:
            con.print(f"[red]Error pausing simulation: {e}[/red]")
        try:
            ckpt = mgr.save_state("shutdown_checkpoint")
            con.print(f"[green]Shutdown checkpoint '{ckpt.checkpoint_name}' saved successfully.[/green]")
        except Exception as e:
            con.print(f"[red]Error saving shutdown checkpoint: {e}[/red]")
    sys.exit(0)


def register_signal_handlers(sim_manager: SimulationManager, console: Console) -> None:
    """Registers graceful shutdown handlers for SIGINT and SIGTERM."""
    global _active_sim_manager, _active_console
    _active_sim_manager = sim_manager
    _active_console = console
    try:
        signal.signal(signal.SIGINT, handle_shutdown)
        signal.signal(signal.SIGTERM, handle_shutdown)
    except (ValueError, AttributeError):
        # Ignore when executed outside main interpreter thread
        pass


def run_demo_multi_state(db_url: str, console: Optional[Console] = None) -> int:
    """Executes the 5-step multi-profile verification sequence.

    1. Loads default_warehouse.yaml and high_throughput_warehouse.yaml.
    2. Runs default warehouse profile, recording digests at t=0, t=1800 (checkpoint), and t=3600.
    3. Runs high-throughput profile, checkpointing at t=3600, verifying multi-state DB coexistence.
    4. Resumes default profile and rewinds to t=1800, asserting bit-for-bit digest match.
    5. Resets default profile to Genesis (t=0) and replays to t=3600, asserting bit-for-bit digest match.
    """
    con = console or Console()
    con.print("[bold cyan]=== Starting Multi-Profile CLI Verification Sequence ===[/bold cyan]")

    if db_url and not db_url.startswith("sqlite:///:memory:") and db_url != ":memory:":
        raw_path = db_url[len("sqlite:///") :] if db_url.startswith("sqlite:///") else db_url
        try:
            Path(raw_path).resolve().parent.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass

    sim_manager = SimulationManager(db_url=db_url)

    # Step 1: Load configurations
    con.print("[cyan]Step 1/5: Loading warehouse configuration profiles...[/cyan]")
    default_cfg_path = resolve_config_path("warehouse_sim/config/default_warehouse.yaml")
    high_tp_cfg_path = resolve_config_path("warehouse_sim/config/high_throughput_warehouse.yaml")

    cfg_default = sim_manager.load_config(default_cfg_path)
    cfg_high = sim_manager.load_config(high_tp_cfg_path)
    con.print(f"  [dim]Loaded profiles: {cfg_default.profile_name}, {cfg_high.profile_name}[/dim]")

    # Step 2: Create state for default_warehouse
    con.print("[cyan]Step 2/5: Initializing default profile & advancing to 1800s and 3600s...[/cyan]")
    state_default = sim_manager.create_state(cfg_default.profile_name, "demo_default")
    default_state_id = state_default.state_id

    d0 = sim_manager.get_metrics().state_digest
    con.print(f"  [dim]Genesis digest D_0: {d0[:16]}...[/dim]")
    sim_manager.set_speed(10000.0)

    metrics_1800 = sim_manager.step(1800.0)
    d1800 = metrics_1800.state_digest
    con.print(f"  [dim]t=1800.0s digest D_1800: {d1800[:16]}...[/dim]")

    sim_manager.save_state("default_30m")
    con.print("  [dim]Saved checkpoint 'default_30m'[/dim]")

    metrics_3600 = sim_manager.step(1800.0)
    d3600 = metrics_3600.state_digest
    con.print(f"  [dim]t=3600.0s digest D_3600: {d3600[:16]}...[/dim]")

    # Step 3: Switch to high_throughput_warehouse
    con.print("[cyan]Step 3/5: Switching to high-throughput profile & advancing 3600s...[/cyan]")
    state_high = sim_manager.create_state(cfg_high.profile_name, "demo_high_tp")
    high_state_id = state_high.state_id

    sim_manager.set_speed(10000.0)
    metrics_high_3600 = sim_manager.step(3600.0)
    d_high = metrics_high_3600.state_digest
    con.print(f"  [dim]High-throughput t=3600.0s digest: {d_high[:16]}...[/dim]")

    sim_manager.save_state("high_tp_1h")
    con.print("  [dim]Saved checkpoint 'high_tp_1h'[/dim]")

    # Verify coexistence in DB
    all_states = sim_manager.list_states()
    state_ids = {s.state_id for s in all_states}
    assert default_state_id in state_ids, "demo_default state missing from DB"
    assert high_state_id in state_ids, "demo_high_tp state missing from DB"

    default_ckpts = sim_manager.list_checkpoints(default_state_id)
    high_ckpts = sim_manager.list_checkpoints(high_state_id)
    assert any(c.checkpoint_name == "default_30m" for c in default_ckpts), "default_30m checkpoint missing"
    assert any(c.checkpoint_name == "high_tp_1h" for c in high_ckpts), "high_tp_1h checkpoint missing"
    con.print(f"  [dim]Validated multi-state DB coexistence ({len(all_states)} states active)[/dim]")

    # Step 4: Switch back to demo_default and rewind to 1800.0
    con.print("[cyan]Step 4/5: Resuming default profile and rewinding to t=1800.0s...[/cyan]")
    sim_manager.resume_state(default_state_id)
    rewind_metrics = sim_manager.rewind_to_time(1800.0)
    assert rewind_metrics.state_digest == d1800, (
        f"Rewind digest mismatch at t=1800.0: expected {d1800}, got {rewind_metrics.state_digest}"
    )
    con.print(f"  [dim]Rewound digest bit-for-bit matched D_1800: {rewind_metrics.state_digest[:16]}...[/dim]")

    # Step 5: Reset demo_default to Genesis and replay to 3600.0
    con.print("[cyan]Step 5/5: Resetting default profile to Genesis & replaying forward to 3600.0s...[/cyan]")
    restart_metrics = sim_manager.restart_state()
    assert restart_metrics.state_digest == d0, (
        f"Genesis restart digest mismatch: expected {d0}, got {restart_metrics.state_digest}"
    )
    con.print(f"  [dim]Genesis reset matched D_0: {restart_metrics.state_digest[:16]}...[/dim]")

    replayed_metrics = sim_manager.step(3600.0)
    assert replayed_metrics.state_digest == d3600, (
        f"Genesis replay digest mismatch at t=3600.0: expected {d3600}, got {replayed_metrics.state_digest}"
    )
    con.print(f"  [dim]Replay to 3600.0s bit-for-bit matched D_3600: {replayed_metrics.state_digest[:16]}...[/dim]")

    # Render summary verification table
    demo_table = Table(title="Multi-Profile State Isolation & Determinism Verification", box=box.ROUNDED)
    demo_table.add_column("Step", style="cyan", no_wrap=True)
    demo_table.add_column("Description", style="white")
    demo_table.add_column("State Digest / Details", style="yellow")
    demo_table.add_column("Status", style="bold green", justify="center")

    demo_table.add_row(
        "Step 1: Load Profiles",
        "Loaded default_warehouse.yaml & high_throughput_warehouse.yaml",
        f"Profiles: {cfg_default.profile_name}, {cfg_high.profile_name}",
        "[green]✓ PASS[/green]",
    )
    demo_table.add_row(
        "Step 2: Run Default Profile",
        "Created demo_default, advanced t=0 -> 1800s -> 3600s",
        f"D0={d0[:8]}..., D1800={d1800[:8]}..., D3600={d3600[:8]}...",
        "[green]✓ PASS[/green]",
    )
    demo_table.add_row(
        "Step 3: Multi-Profile Isolation",
        "Created demo_high_tp, advanced 3600s, verified DB coexistence",
        f"D_high={d_high[:8]}... (States: {len(all_states)} coexisting)",
        "[green]✓ PASS[/green]",
    )
    demo_table.add_row(
        "Step 4: Arbitrary Time Rewind",
        "Resumed demo_default, rewound to t=1800.0s",
        f"Digest match: {rewind_metrics.state_digest[:8]}... == {d1800[:8]}...",
        "[green]✓ PASS[/green]",
    )
    demo_table.add_row(
        "Step 5: Genesis Restart & Replay",
        "Reset to t=0.0s (matched D0), replayed to t=3600.0s (matched D3600)",
        f"Bit-for-bit replay: {replayed_metrics.state_digest[:8]}... == {d3600[:8]}...",
        "[green]✓ PASS[/green]",
    )

    con.print(demo_table)
    con.print("[bold green]All multi-profile isolation and determinism checks passed successfully![/bold green]")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Builds the argument parser for main.py."""
    parser = argparse.ArgumentParser(
        prog="warehouse_sim",
        description="Detailed Warehouse Discrete Event Simulation Runner & Telemetry CLI",
    )
    parser.add_argument(
        "--config",
        type=str,
        default="warehouse_sim/config/default_warehouse.yaml",
        help="Path to YAML configuration file (default: warehouse_sim/config/default_warehouse.yaml)",
    )
    parser.add_argument(
        "--speed",
        type=float,
        default=10000.0,
        help="Clock speed multiplier float between 0.1 and 10000.0 (default: 10000.0)",
    )
    parser.add_argument(
        "--duration",
        type=float,
        default=7200.0,
        help="Simulated duration in seconds to run (default: 7200.0)",
    )
    parser.add_argument(
        "--db",
        type=str,
        default="warehouse_sim/data/warehouse_sim.db",
        help="SQLite database file path or URL (default: warehouse_sim/data/warehouse_sim.db)",
    )
    parser.add_argument(
        "--demo-multi-state",
        action="store_true",
        default=False,
        help="Execute automated multi-profile verification sequence",
    )
    parser.add_argument(
        "--export-yaml",
        type=str,
        default=None,
        help="Path to write the Section 5.1 repacking optimization .yaml file",
    )
    parser.add_argument(
        "--export-sim-time",
        type=float,
        default=None,
        help="Optional point-in-time simulation timestamp in seconds to export (uses live sim_time when omitted)",
    )
    parser.add_argument(
        "--t-bucket-duration",
        type=float,
        default=15.0,
        help="Planning bucket duration in minutes (default: 15.0)",
    )
    parser.add_argument(
        "--t-max",
        type=int,
        default=4,
        help="Number of discrete planning time buckets (default: 4)",
    )
    parser.add_argument(
        "--safety-limit",
        type=int,
        default=None,
        help="Optional Picking Reserve soft safety limit S_lim override",
    )
    parser.add_argument(
        "--max-station-spread",
        type=int,
        default=None,
        help="Optional max active repacking station spread Z_delta override",
    )
    parser.add_argument(
        "--solver-strategy",
        type=str,
        default="MILP",
        help="Solver strategy metadata string (default: MILP)",
    )
    parser.add_argument(
        "--time-limit-seconds",
        type=float,
        default=60.0,
        help="Solver execution timeout metadata in seconds (default: 60.0)",
    )
    parser.add_argument(
        "--strict-deadline-mode",
        action="store_true",
        default=False,
        help="Enable strict_deadline_mode: true in the exported policy block",
    )
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    """Main CLI entrypoint for running warehouse simulations."""
    parser = build_parser()
    args = parser.parse_args(argv)

    console = Console()

    if args.demo_multi_state:
        return run_demo_multi_state(db_url=args.db, console=console)

    if not (0.1 <= args.speed <= 10000.0):
        console.print(f"[red]Error: --speed must be between 0.1 and 10000.0, got {args.speed}[/red]")
        return 1

    if args.export_yaml is None:
        if args.duration <= 0.0:
            console.print(f"[red]Error: --duration must be greater than 0, got {args.duration}[/red]")
            return 1
    else:
        if args.duration < 0.0:
            console.print(f"[red]Error: --duration must be non-negative when --export-yaml is used, got {args.duration}[/red]")
            return 1

    config_path = resolve_config_path(args.config)
    if not config_path.is_file():
        console.print(f"[red]Error: Config file not found at {args.config} (resolved: {config_path})[/red]")
        return 1

    if args.db and not args.db.startswith("sqlite:///:memory:") and args.db != ":memory:":
        raw_path = args.db[len("sqlite:///") :] if args.db.startswith("sqlite:///") else args.db
        try:
            Path(raw_path).resolve().parent.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass

    console.print(f"[bold cyan]Initializing warehouse simulation with DB: {args.db}[/bold cyan]")
    sim_manager = SimulationManager(db_url=args.db)

    config = sim_manager.load_config(config_path)
    state_name = f"cli_run_{int(time.time())}"
    state_dto = sim_manager.create_state(config.profile_name, state_name)
    console.print(
        f"[cyan]Created state '{state_dto.state_name}' (ID: {state_dto.state_id}) for profile '{config.profile_name}'[/cyan]"
    )

    register_signal_handlers(sim_manager, console)
    sim_manager.set_speed(args.speed)

    if args.duration > 0.0:
        console.print(
            f"[cyan]Advancing simulation for {args.duration:.1f} simulated seconds at {args.speed:.1f}x speed...[/cyan]"
        )
        metrics = sim_manager.step(args.duration)
        render_telemetry_table(metrics, console)
        sim_manager.pause()
        ckpt = sim_manager.save_state("run_complete")
        console.print(f"[bold green]Simulation run complete. Checkpoint '{ckpt.checkpoint_name}' saved.[/bold green]")
    else:
        metrics = sim_manager.get_metrics()
        render_telemetry_table(metrics, console)

    if args.export_yaml is not None:
        try:
            yaml_content = sim_manager.export_repacking_optimization_yaml(
                sim_time=args.export_sim_time,
                t_bucket_duration=args.t_bucket_duration,
                t_max=args.t_max,
                safety_limit_s_lim=args.safety_limit,
                max_station_spread_z_delta=args.max_station_spread,
                solver_strategy=args.solver_strategy,
                time_limit_seconds=args.time_limit_seconds,
                strict_deadline_mode=args.strict_deadline_mode,
            )
        except (ValueError, DomainError) as exc:
            console.print(f"[red]Error exporting YAML: {exc}[/red]")
            return 1

        export_path = Path(args.export_yaml).resolve()
        export_path.parent.mkdir(parents=True, exist_ok=True)
        export_path.write_text(yaml_content, encoding="utf-8")
        console.print(f"[bold green]Exported Section 5.1 repacking optimization YAML to {export_path}[/bold green]")

    return 0


if __name__ == "__main__":
    sys.exit(main())
