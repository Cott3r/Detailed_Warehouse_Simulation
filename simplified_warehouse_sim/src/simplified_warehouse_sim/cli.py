"""Command-line interface runner for simplified_warehouse_sim (ADR-V4-13, ADR-V4-15)."""

from __future__ import annotations

import argparse
import json
import math
import shlex
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, NoReturn

from pydantic import ValidationError

from simplified_warehouse_sim.baseline_solver import DeterministicBaselineSolverAdapter
from simplified_warehouse_sim.orchestrator import RollingHorizonOrchestrator
from simplified_warehouse_sim.preprocessing import (
    enrich_inbound_payload,
    enrich_outbound_payload,
)
from simplified_warehouse_sim.scenarios import (
    ScenarioConfig,
    ScenarioConfigError,
    load_scenario_file,
)
from simplified_warehouse_sim.schedule_verifier import (
    CONSTRAINT_FLOAT_TOL,
    DEFAULT_OBJECTIVE_TOL,
    verify_outbound_schedule,
)
from simplified_warehouse_sim.schemas import (
    InboundPayload,
    InboundRunMetadata,
    OutboundPayload,
)
from simplified_warehouse_sim.simulator import ScheduleVerificationError
from simplified_warehouse_sim.solver_adapters import (
    DEFAULT_ACCEPTED_STATUSES,
    DEFAULT_TIMEOUT_GRACE_SECONDS,
    CLISolverAdapter,
    PreFlightValidationError,
    SolverAdapter,
    SolverExecutionError,
    StaticScheduleSolverAdapter,
)
from simplified_warehouse_sim.validation import validate_inbound_preflight

EXIT_SUCCESS: int = 0
EXIT_CONFIG_OR_USAGE_ERROR: int = 1
EXIT_PREFLIGHT_ERROR: int = 2
EXIT_VERIFICATION_ERROR: int = 3
EXIT_SOLVER_ERROR: int = 4

_DERIVED_OUTBOUND_ITEM_FIELDS: tuple[str, ...] = (
    "total_pallets_retrieved",
    "cumulative_cases_cr",
    "cumulative_workload_cw",
    "net_stock_ns",
)

__all__ = [
    "EXIT_SUCCESS",
    "EXIT_CONFIG_OR_USAGE_ERROR",
    "EXIT_PREFLIGHT_ERROR",
    "EXIT_VERIFICATION_ERROR",
    "EXIT_SOLVER_ERROR",
    "build_parser",
    "main",
]


class _CLIUsageError(ValueError):
    """Raised on CLI argument parsing or flag combination errors (exit code 1)."""


class _CLIInputError(ValueError):
    """Raised on input file reading or JSON decoding errors (exit code 1)."""


class _WarehouseArgumentParser(argparse.ArgumentParser):
    """ArgumentParser subclass converting usage errors into exit code 1 instead of 2."""

    def error(self, message: str) -> NoReturn:
        raise _CLIUsageError(message)


def _write_json_output(payload_text: str, output_path: Path | None) -> None:
    """Write formatted JSON text to ``output_path`` or ``sys.stdout``."""
    rendered = payload_text if payload_text.endswith("\n") else f"{payload_text}\n"
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(rendered, encoding="utf-8")
    else:
        sys.stdout.write(rendered)
        sys.stdout.flush()


def _emit_error_json(
    exit_code: int,
    error_type: str,
    message: str,
    *,
    output_path: Path | None = None,
    details: Mapping[str, Any] | None = None,
    to_stderr: bool = False,
) -> int:
    """Emit a structured JSON error payload and return ``exit_code``."""
    payload: dict[str, Any] = {
        "status": "error",
        "exit_code": exit_code,
        "error_type": error_type,
        "message": message,
    }
    if details is not None:
        payload["details"] = dict(details)

    rendered = json.dumps(payload, indent=2) + "\n"
    if to_stderr:
        sys.stderr.write(rendered)
        sys.stderr.flush()
        return exit_code

    try:
        _write_json_output(rendered, output_path)
    except OSError as write_exc:
        fallback = {
            "status": "error",
            "exit_code": EXIT_CONFIG_OR_USAGE_ERROR,
            "error_type": type(write_exc).__name__,
            "message": f"Failed to write output file {str(output_path)!r}: {write_exc}",
        }
        sys.stderr.write(json.dumps(fallback, indent=2) + "\n")
        sys.stderr.flush()
        return EXIT_CONFIG_OR_USAGE_ERROR
    return exit_code


def _load_json_text(raw_text: str, label: str) -> Any:
    """Decode raw JSON text, wrapping decode failures in ``_CLIInputError``."""
    if not raw_text.strip():
        raise _CLIInputError(f"{label} is empty; expected valid JSON")
    try:
        return json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise _CLIInputError(f"Invalid JSON in {label}: {exc}") from exc


def _load_json_file(path: Path, label: str) -> Any:
    """Read UTF-8 JSON from disk, raising ``_CLIInputError`` on IO or syntax errors."""
    if path.is_dir():
        raise _CLIInputError(
            f"{label} path is a directory, expected a JSON file: {str(path)!r}"
        )
    try:
        raw_text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise _CLIInputError(
            f"Failed to read {label} file {str(path)!r}: {exc}"
        ) from exc
    return _load_json_text(raw_text, f"{label} file {str(path)!r}")


def _validate_non_negative_finite(value: float, flag_name: str) -> float:
    """Validate that a numeric CLI tolerance is finite and >= 0.0."""
    if not math.isfinite(value) or value < 0.0:
        raise _CLIUsageError(f"{flag_name} must be a finite number >= 0.0, got {value!r}")
    return float(value)


def _validate_positive_finite(value: float, flag_name: str) -> float:
    """Validate that a numeric CLI timeout is finite and > 0.0."""
    if not math.isfinite(value) or value <= 0.0:
        raise _CLIUsageError(f"{flag_name} must be a finite number > 0.0, got {value!r}")
    return float(value)


def _validate_positive_int(value: int, flag_name: str) -> int:
    """Validate that an integer CLI count is >= 1."""
    if value < 1:
        raise _CLIUsageError(f"{flag_name} must be an integer >= 1, got {value!r}")
    return int(value)


def _parse_inbound_data(
    raw_inbound: Any,
    *,
    enrich: bool,
) -> InboundPayload:
    """Enrich or strictly validate raw inbound JSON data into ``InboundPayload``."""
    if enrich:
        return enrich_inbound_payload(raw_inbound)
    return InboundPayload.model_validate(raw_inbound)


def _parse_outbound_data(
    raw_outbound: Any,
    *,
    enrich: bool,
) -> OutboundPayload:
    """Enrich or strictly validate raw outbound JSON data into ``OutboundPayload``."""
    if enrich:
        return enrich_outbound_payload(raw_outbound)
    return OutboundPayload.model_validate(raw_outbound)


def _apply_time_limit_override(
    inbound: InboundPayload,
    time_limit: float | None,
) -> InboundPayload:
    """Return ``inbound`` with a validated ``time_limit_seconds`` override if given."""
    if time_limit is None:
        return inbound
    meta_dict = inbound.run_metadata.model_dump()
    meta_dict["time_limit_seconds"] = time_limit
    validated_meta = InboundRunMetadata.model_validate(meta_dict)
    return inbound.model_copy(update={"run_metadata": validated_meta})


def _resolve_solver_kind(
    *,
    explicit_solver: str | None,
    solver_cmd: str | None,
    outbound_json: Path | None,
    scenario: ScenarioConfig | None,
) -> str:
    """Resolve effective solver kind and reject conflicting CLI solver flags."""
    if solver_cmd is not None and outbound_json is not None:
        raise _CLIUsageError("Cannot specify both --solver-cmd and --outbound-json")

    if explicit_solver is not None:
        if explicit_solver == "cli" and outbound_json is not None:
            raise _CLIUsageError("--outbound-json cannot be used with --solver cli")
        if explicit_solver == "static" and solver_cmd is not None:
            raise _CLIUsageError("--solver-cmd cannot be used with --solver static")
        if explicit_solver == "baseline" and (
            solver_cmd is not None or outbound_json is not None
        ):
            raise _CLIUsageError(
                "--solver baseline cannot be combined with --solver-cmd or --outbound-json"
            )
        return explicit_solver

    if solver_cmd is not None:
        return "cli"
    if outbound_json is not None:
        return "static"
    if scenario is not None:
        return scenario.solver.kind
    return "baseline"


def _build_solver_adapter(
    *,
    explicit_solver: str | None,
    solver_cmd: str | None,
    outbound_json: Path | None,
    sync_run_id: bool | None,
    timeout_seconds: float | None,
    auto_enrich_outbound: bool | None,
    scenario: ScenarioConfig | None,
) -> SolverAdapter:
    """Construct the configured ``SolverAdapter`` from CLI flags and optional scenario."""
    if timeout_seconds is not None:
        _validate_positive_finite(timeout_seconds, "--timeout-seconds")

    kind = _resolve_solver_kind(
        explicit_solver=explicit_solver,
        solver_cmd=solver_cmd,
        outbound_json=outbound_json,
        scenario=scenario,
    )

    scenario_solver = scenario.solver if scenario is not None else None
    eff_auto_enrich = (
        auto_enrich_outbound
        if auto_enrich_outbound is not None
        else (scenario_solver.auto_enrich_outbound if scenario_solver is not None else True)
    )
    eff_timeout = (
        timeout_seconds
        if timeout_seconds is not None
        else (scenario_solver.timeout_seconds if scenario_solver is not None else None)
    )
    eff_grace = (
        scenario_solver.timeout_grace_seconds
        if scenario_solver is not None
        else DEFAULT_TIMEOUT_GRACE_SECONDS
    )
    eff_statuses = (
        scenario_solver.accepted_statuses
        if scenario_solver is not None and scenario_solver.accepted_statuses is not None
        else DEFAULT_ACCEPTED_STATUSES
    )
    eff_sync_run_id = (
        sync_run_id
        if sync_run_id is not None
        else (scenario_solver.sync_run_id if scenario_solver is not None else False)
    )

    if kind == "cli":
        if solver_cmd is not None:
            if not solver_cmd.strip():
                raise _CLIUsageError("--solver-cmd must not be empty")
            try:
                cmd_tokens = shlex.split(solver_cmd)
            except ValueError as exc:
                raise _CLIUsageError(
                    f"Invalid shell syntax in --solver-cmd: {exc}"
                ) from exc
            if not cmd_tokens:
                raise _CLIUsageError("--solver-cmd must not be empty")
        elif scenario_solver is not None and scenario_solver.solver_cmd:
            cmd_tokens = list(scenario_solver.solver_cmd)
        else:
            raise _CLIUsageError(
                "CLI solver requires --solver-cmd or scenario.solver.solver_cmd"
            )
        return CLISolverAdapter(
            cmd_tokens,
            timeout_seconds=eff_timeout,
            timeout_grace_seconds=eff_grace,
            auto_enrich_outbound=eff_auto_enrich,
            accepted_statuses=eff_statuses,
        )

    if kind == "baseline":
        baseline_status = (
            scenario_solver.baseline_status if scenario_solver is not None else "FEASIBLE"
        )
        return DeterministicBaselineSolverAdapter(status=baseline_status)

    if kind == "static":
        static_source: Any
        if outbound_json is not None:
            static_source = _load_json_file(outbound_json, "outbound JSON")
        elif scenario_solver is not None and scenario_solver.static_schedules is not None:
            static_source = scenario_solver.static_schedules
        elif scenario is not None and scenario.reference_outbound is not None:
            static_source = scenario.reference_outbound
        else:
            raise ScenarioConfigError(
                "Static solver selected, but no --outbound-json, "
                "scenario.solver.static_schedules, or scenario.reference_outbound was provided"
            )

        static_statuses = (
            scenario_solver.accepted_statuses if scenario_solver is not None else None
        )
        return StaticScheduleSolverAdapter(
            static_source,
            auto_enrich_outbound=eff_auto_enrich,
            accepted_statuses=static_statuses,
            sync_run_id=eff_sync_run_id,
        )

    raise _CLIUsageError(f"Unsupported solver kind: {kind!r}")


def _preflight_error_details(exc: PreFlightValidationError) -> dict[str, Any]:
    """Build structured diagnostic details from ``PreFlightValidationError``."""
    return {
        "step_index": exc.step_index,
        "run_id": exc.run_id,
        "error_codes": [code.value for code in exc.preflight_result.error_codes],
        "preflight": exc.preflight_result.model_dump(mode="json"),
    }


def _verification_error_details(exc: ScheduleVerificationError) -> dict[str, Any]:
    """Build structured diagnostic details from ``ScheduleVerificationError``."""
    return {
        "error_codes": [code.value for code in exc.verification_result.error_codes],
        "verification": exc.verification_result.model_dump(mode="json"),
    }


def _solver_error_details(exc: SolverExecutionError) -> dict[str, Any]:
    """Build structured diagnostic details from ``SolverExecutionError``."""
    details: dict[str, Any] = dict(exc.details)
    if exc.command is not None:
        details["command"] = list(exc.command)
    if exc.returncode is not None:
        details["returncode"] = exc.returncode
    if exc.timeout_seconds is not None:
        details["timeout_seconds"] = exc.timeout_seconds
    if exc.solver_status is not None:
        details["solver_status"] = exc.solver_status
    if exc.stdout_snippet is not None:
        details["stdout_snippet"] = exc.stdout_snippet
    if exc.stderr is not None:
        details["stderr"] = exc.stderr
    return details


def _handle_validate_inbound(args: argparse.Namespace) -> int:
    """Execute ``validate-inbound`` subcommand."""
    if args.scenario is not None:
        scenario = load_scenario_file(
            args.scenario,
            enrich_inbound=args.enrich,
            enrich_outbound=True,
        )
        inbound = scenario.inbound
    else:
        raw_inbound = _load_json_file(args.inbound_json, "inbound JSON")
        inbound = _parse_inbound_data(raw_inbound, enrich=args.enrich)

    result = validate_inbound_preflight(inbound)

    if args.emit_inbound is not None:
        _write_json_output(inbound.model_dump_json(indent=2), args.emit_inbound)

    if args.include_inbound:
        rendered = json.dumps(
            {
                "preflight": result.model_dump(mode="json"),
                "inbound": inbound.model_dump(mode="json"),
            },
            indent=2,
        )
    else:
        rendered = result.model_dump_json(indent=2)

    _write_json_output(rendered, args.output)
    return EXIT_SUCCESS if result.is_valid else EXIT_PREFLIGHT_ERROR


def _handle_verify_schedule(args: argparse.Namespace) -> int:
    """Execute ``verify-schedule`` subcommand."""
    if args.scenario is not None and args.inbound_json is not None:
        raise _CLIUsageError("Cannot specify both --scenario and --inbound-json")
    if args.scenario is None and args.inbound_json is None:
        raise _CLIUsageError("Must specify either --scenario or --inbound-json")

    objective_tol = _validate_non_negative_finite(args.objective_tol, "--objective-tol")
    float_tol = _validate_non_negative_finite(args.float_tol, "--float-tol")

    if args.scenario is not None:
        scenario = load_scenario_file(
            args.scenario,
            enrich_inbound=args.enrich_inbound,
            enrich_outbound=args.enrich_outbound,
        )
        inbound = scenario.inbound
        if args.outbound_json is not None:
            raw_outbound = _load_json_file(args.outbound_json, "outbound JSON")
            outbound = _parse_outbound_data(raw_outbound, enrich=args.enrich_outbound)
        elif scenario.reference_outbound is not None:
            outbound = scenario.reference_outbound
        else:
            raise ScenarioConfigError(
                "Scenario has no reference_outbound and --outbound-json was not provided"
            )
    else:
        if args.outbound_json is None:
            raise _CLIUsageError(
                "--outbound-json is required when using --inbound-json"
            )
        raw_inbound = _load_json_file(args.inbound_json, "inbound JSON")
        inbound = _parse_inbound_data(raw_inbound, enrich=args.enrich_inbound)
        raw_outbound = _load_json_file(args.outbound_json, "outbound JSON")
        outbound = _parse_outbound_data(raw_outbound, enrich=args.enrich_outbound)

    result = verify_outbound_schedule(
        inbound,
        outbound,
        enforce_objective_match=args.enforce_objective_match,
        objective_tolerance=objective_tol,
        float_tol=float_tol,
    )
    _write_json_output(result.model_dump_json(indent=2), args.output)

    if result.is_valid:
        return EXIT_SUCCESS
    if not result.preflight_result.is_valid:
        return EXIT_PREFLIGHT_ERROR
    return EXIT_VERIFICATION_ERROR


def _resolve_orchestrator_options(
    args: argparse.Namespace,
    scenario: ScenarioConfig | None,
) -> tuple[bool, float]:
    """Resolve objective verification flags from CLI overrides or scenario defaults."""
    eff_enforce = (
        args.enforce_objective_match
        if args.enforce_objective_match is not None
        else (scenario.solver.enforce_objective_match if scenario is not None else False)
    )
    eff_tol = (
        args.objective_tol
        if args.objective_tol is not None
        else (
            scenario.solver.objective_tolerance
            if scenario is not None
            else DEFAULT_OBJECTIVE_TOL
        )
    )
    eff_tol = _validate_non_negative_finite(eff_tol, "--objective-tol")
    return eff_enforce, eff_tol


def _handle_run_single_shot(args: argparse.Namespace) -> int:
    """Execute ``run-single-shot`` subcommand."""
    scenario: ScenarioConfig | None = None
    if args.scenario is not None:
        scenario = load_scenario_file(args.scenario)
        inbound = scenario.inbound
    else:
        raw_inbound = _load_json_file(args.inbound_json, "inbound JSON")
        inbound = _parse_inbound_data(raw_inbound, enrich=True)

    inbound = _apply_time_limit_override(inbound, args.time_limit)
    eff_enforce, eff_tol = _resolve_orchestrator_options(args, scenario)

    solver = _build_solver_adapter(
        explicit_solver=args.solver,
        solver_cmd=args.solver_cmd,
        outbound_json=args.outbound_json,
        sync_run_id=args.sync_run_id,
        timeout_seconds=args.timeout_seconds,
        auto_enrich_outbound=args.auto_enrich_outbound,
        scenario=scenario,
    )
    orchestrator = RollingHorizonOrchestrator(
        solver,
        enforce_objective_match=eff_enforce,
        objective_tolerance=eff_tol,
    )
    result = orchestrator.run_single_shot(inbound)
    _write_json_output(result.model_dump_json(indent=2), args.output)
    return EXIT_SUCCESS


def _handle_run_rolling_horizon(args: argparse.Namespace) -> int:
    """Execute ``run-rolling-horizon`` subcommand."""
    if args.execution_buckets is not None:
        _validate_positive_int(args.execution_buckets, "--execution-buckets")
    if args.steps is not None:
        _validate_positive_int(args.steps, "--steps")
    if args.total_buckets is not None:
        _validate_positive_int(args.total_buckets, "--total-buckets")

    scenario = load_scenario_file(args.scenario)
    inbound = _apply_time_limit_override(scenario.inbound, args.time_limit)
    eff_enforce, eff_tol = _resolve_orchestrator_options(args, scenario)

    rh = scenario.rolling_horizon
    if rh is None:
        if args.execution_buckets is None or (
            args.steps is None and args.total_buckets is None
        ):
            raise _CLIUsageError(
                "Scenario has no rolling_horizon block; specify --execution-buckets "
                "and one of --steps or --total-buckets"
            )
        execution_buckets = args.execution_buckets
        num_steps = args.steps
        total_buckets = args.total_buckets
        future_demand = None
        zero_pad = (
            args.zero_pad_future_demand
            if args.zero_pad_future_demand is not None
            else False
        )
    else:
        execution_buckets = (
            args.execution_buckets
            if args.execution_buckets is not None
            else rh.execution_buckets
        )
        if args.steps is not None:
            num_steps = args.steps
            total_buckets = None
        elif args.total_buckets is not None:
            num_steps = None
            total_buckets = args.total_buckets
        else:
            num_steps = rh.num_steps
            total_buckets = rh.total_buckets
        future_demand = rh.future_demand
        zero_pad = (
            args.zero_pad_future_demand
            if args.zero_pad_future_demand is not None
            else rh.zero_pad_future_demand
        )

    solver = _build_solver_adapter(
        explicit_solver=args.solver,
        solver_cmd=args.solver_cmd,
        outbound_json=args.outbound_json,
        sync_run_id=args.sync_run_id,
        timeout_seconds=args.timeout_seconds,
        auto_enrich_outbound=args.auto_enrich_outbound,
        scenario=scenario,
    )
    orchestrator = RollingHorizonOrchestrator(
        solver,
        enforce_objective_match=eff_enforce,
        objective_tolerance=eff_tol,
    )
    result = orchestrator.run_rolling_horizon(
        inbound,
        execution_buckets=execution_buckets,
        num_steps=num_steps,
        total_buckets=total_buckets,
        future_demand=future_demand,
        zero_pad_future_demand=zero_pad,
    )
    _write_json_output(result.model_dump_json(indent=2), args.output)
    return EXIT_SUCCESS


def _handle_baseline_optimizer(args: argparse.Namespace) -> int:
    """Execute ``baseline-optimizer`` stdin/stdout solver subcommand."""
    adapter = DeterministicBaselineSolverAdapter(status=args.status)

    if args.input is not None:
        raw_inbound = _load_json_file(args.input, "inbound JSON")
    else:
        raw_inbound = _load_json_text(sys.stdin.read(), "stdin")

    inbound = _parse_inbound_data(raw_inbound, enrich=args.enrich_inbound)
    outbound = adapter.solve(inbound)

    if args.raw_outbound:
        raw_dict = outbound.model_dump(mode="json")
        for sched in raw_dict["item_schedules"].values():
            for derived_field in _DERIVED_OUTBOUND_ITEM_FIELDS:
                sched.pop(derived_field, None)
        rendered = json.dumps(raw_dict, indent=2)
    else:
        rendered = outbound.model_dump_json(indent=2)

    _write_json_output(rendered, args.output)
    return EXIT_SUCCESS


def _add_shared_solver_and_run_flags(parser: _WarehouseArgumentParser) -> None:
    """Attach common solver/objective/output flags to run subcommands."""
    parser.add_argument(
        "--solver",
        choices=["cli", "baseline", "static"],
        default=None,
        help="Solver adapter override (cli, baseline, or static).",
    )
    parser.add_argument(
        "--solver-cmd",
        type=str,
        default=None,
        help="External solver command string (parsed via shlex.split) for CLI solver.",
    )
    parser.add_argument(
        "--outbound-json",
        type=Path,
        default=None,
        help="Path to static Outbound JSON file (object or list) for static solver.",
    )
    parser.add_argument(
        "--sync-run-id",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Synchronize static outbound run_id with inbound run_id.",
    )
    parser.add_argument(
        "--time-limit",
        type=float,
        default=None,
        help="Override inbound.run_metadata.time_limit_seconds (> 0).",
    )
    parser.add_argument(
        "--timeout-seconds",
        type=float,
        default=None,
        help="Override external CLI subprocess timeout (> 0).",
    )
    parser.add_argument(
        "--auto-enrich-outbound",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Auto-populate omitted derived Outbound fields from solver responses.",
    )
    parser.add_argument(
        "--enforce-objective-match",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Enforce strict computed-vs-reported Objective J agreement.",
    )
    parser.add_argument(
        "--objective-tol",
        type=float,
        default=None,
        help="Absolute tolerance for Objective J comparison (>= 0).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Optional file path for JSON output (defaults to stdout).",
    )


def build_parser() -> _WarehouseArgumentParser:
    """Build the top-level argparse parser with all 5 subcommands (ADR-V4-13)."""
    parser = _WarehouseArgumentParser(
        prog="simplified-warehouse-sim",
        description=(
            "Simplified discrete-bucket warehouse simulator CLI "
            "(validation, verification, single-shot, rolling-horizon, and baseline solver)."
        ),
    )
    subparsers = parser.add_subparsers(
        dest="subcommand",
        required=True,
        parser_class=_WarehouseArgumentParser,
        help="Available subcommands",
    )

    # 1. validate-inbound
    p_validate = subparsers.add_parser(
        "validate-inbound",
        help="Validate a YAML scenario or Inbound JSON payload against Section 4 checks.",
    )
    src_validate = p_validate.add_mutually_exclusive_group(required=True)
    src_validate.add_argument(
        "--scenario",
        type=Path,
        default=None,
        help="Path to YAML scenario file (.yaml/.yml).",
    )
    src_validate.add_argument(
        "--inbound-json",
        type=Path,
        default=None,
        help="Path to Section 5.1 Inbound JSON file.",
    )
    p_validate.add_argument(
        "--enrich",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Auto-populate derived Section 2.5/LPP fields before validation (default: true).",
    )
    p_validate.add_argument(
        "--emit-inbound",
        type=Path,
        default=None,
        help="Optional path to write enriched/validated InboundPayload JSON.",
    )
    p_validate.add_argument(
        "--include-inbound",
        action="store_true",
        help="Include validated InboundPayload alongside preflight result in JSON output.",
    )
    p_validate.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Optional file path for JSON output (defaults to stdout).",
    )

    # 2. verify-schedule
    p_verify = subparsers.add_parser(
        "verify-schedule",
        help="Verify a Section 5.2 Outbound schedule against all Section 3/4 constraints.",
    )
    p_verify.add_argument(
        "--scenario",
        type=Path,
        default=None,
        help="Path to YAML scenario file (.yaml/.yml) providing inbound and optional reference_outbound.",
    )
    p_verify.add_argument(
        "--inbound-json",
        type=Path,
        default=None,
        help="Path to Section 5.1 Inbound JSON file.",
    )
    p_verify.add_argument(
        "--outbound-json",
        type=Path,
        default=None,
        help="Path to Section 5.2 Outbound JSON file (overrides scenario.reference_outbound).",
    )
    p_verify.add_argument(
        "--enrich-inbound",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Auto-populate derived Inbound fields (default: true).",
    )
    p_verify.add_argument(
        "--enrich-outbound",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Auto-populate derived Outbound fields (default: true).",
    )
    p_verify.add_argument(
        "--enforce-objective-match",
        action="store_true",
        help="Fail verification if computed Objective J differs from reported objective_value_j.",
    )
    p_verify.add_argument(
        "--objective-tol",
        type=float,
        default=DEFAULT_OBJECTIVE_TOL,
        help=f"Absolute tolerance for Objective J comparison (default: {DEFAULT_OBJECTIVE_TOL}).",
    )
    p_verify.add_argument(
        "--float-tol",
        type=float,
        default=CONSTRAINT_FLOAT_TOL,
        help=f"Floating-point constraint tolerance (default: {CONSTRAINT_FLOAT_TOL}).",
    )
    p_verify.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Optional file path for JSON output (defaults to stdout).",
    )

    # 3. run-single-shot
    p_single = subparsers.add_parser(
        "run-single-shot",
        help="Run full 1..T_max single-shot optimization, verification, and simulation.",
    )
    src_single = p_single.add_mutually_exclusive_group(required=True)
    src_single.add_argument(
        "--scenario",
        type=Path,
        default=None,
        help="Path to YAML scenario file (.yaml/.yml).",
    )
    src_single.add_argument(
        "--inbound-json",
        type=Path,
        default=None,
        help="Path to Section 5.1 Inbound JSON file.",
    )
    _add_shared_solver_and_run_flags(p_single)

    # 4. run-rolling-horizon
    p_rh = subparsers.add_parser(
        "run-rolling-horizon",
        help="Run a multi-step rolling-horizon simulation from a YAML scenario.",
    )
    p_rh.add_argument(
        "--scenario",
        type=Path,
        required=True,
        help="Path to YAML scenario file (.yaml/.yml).",
    )
    p_rh.add_argument(
        "--execution-buckets",
        type=int,
        default=None,
        help="Override rolling_horizon.execution_buckets (>= 1).",
    )
    rh_stop_group = p_rh.add_mutually_exclusive_group()
    rh_stop_group.add_argument(
        "--steps",
        type=int,
        default=None,
        help="Override rolling step count (clears scenario total_buckets).",
    )
    rh_stop_group.add_argument(
        "--total-buckets",
        type=int,
        default=None,
        help="Override total executed buckets (clears scenario num_steps).",
    )
    p_rh.add_argument(
        "--zero-pad-future-demand",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Zero-pad future demand after provided horizon/data.",
    )
    _add_shared_solver_and_run_flags(p_rh)

    # 5. baseline-optimizer
    p_base = subparsers.add_parser(
        "baseline-optimizer",
        help="External stdin->stdout JSON solver using DeterministicBaselineSolverAdapter.",
    )
    p_base.add_argument(
        "--input",
        type=Path,
        default=None,
        help="Optional Inbound JSON file path (defaults to reading stdin).",
    )
    p_base.add_argument(
        "--enrich-inbound",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Auto-populate derived Inbound fields before solving (default: true).",
    )
    p_base.add_argument(
        "--raw-outbound",
        action="store_true",
        help="Strip derived item_schedules fields to emit compact Section 5.2 wire JSON.",
    )
    p_base.add_argument(
        "--status",
        type=str,
        default="FEASIBLE",
        help="Status metadata string to emit in OutboundPayload (default: FEASIBLE).",
    )
    p_base.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Optional Outbound JSON output path (defaults to stdout).",
    )

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point returning deterministic exit codes 0..4 (ADR-V4-15)."""
    parser = build_parser()
    try:
        args = parser.parse_args(list(argv) if argv is not None else None)
    except _CLIUsageError as exc:
        return _emit_error_json(
            EXIT_CONFIG_OR_USAGE_ERROR,
            "CLIUsageError",
            str(exc),
            to_stderr=True,
        )

    is_pipe_solver = args.subcommand == "baseline-optimizer"
    output_path: Path | None = getattr(args, "output", None)
    err_output = None if is_pipe_solver else output_path

    handlers = {
        "validate-inbound": _handle_validate_inbound,
        "verify-schedule": _handle_verify_schedule,
        "run-single-shot": _handle_run_single_shot,
        "run-rolling-horizon": _handle_run_rolling_horizon,
        "baseline-optimizer": _handle_baseline_optimizer,
    }

    try:
        return handlers[args.subcommand](args)
    except PreFlightValidationError as exc:
        return _emit_error_json(
            EXIT_PREFLIGHT_ERROR,
            type(exc).__name__,
            str(exc),
            output_path=err_output,
            details=_preflight_error_details(exc),
            to_stderr=is_pipe_solver,
        )
    except ScheduleVerificationError as exc:
        return _emit_error_json(
            EXIT_VERIFICATION_ERROR,
            type(exc).__name__,
            str(exc),
            output_path=err_output,
            details=_verification_error_details(exc),
            to_stderr=is_pipe_solver,
        )
    except SolverExecutionError as exc:
        return _emit_error_json(
            EXIT_SOLVER_ERROR,
            type(exc).__name__,
            str(exc),
            output_path=err_output,
            details=_solver_error_details(exc),
            to_stderr=is_pipe_solver,
        )
    except (
        _CLIUsageError,
        _CLIInputError,
        ScenarioConfigError,
        ValidationError,
        ValueError,
        TypeError,
        OSError,
    ) as exc:
        return _emit_error_json(
            EXIT_CONFIG_OR_USAGE_ERROR,
            type(exc).__name__,
            str(exc),
            output_path=err_output,
            to_stderr=is_pipe_solver,
        )
