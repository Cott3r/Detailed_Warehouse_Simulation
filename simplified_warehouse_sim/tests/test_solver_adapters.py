"""Unit and real-subprocess integration tests for ``solver_adapters.py``."""

from __future__ import annotations

import copy
import json
import os
import sys
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from simplified_warehouse_sim.preprocessing import (
    enrich_inbound_payload,
    enrich_outbound_payload,
)
from simplified_warehouse_sim.schedule_verifier import verify_outbound_schedule
from simplified_warehouse_sim.schemas import InboundPayload, OutboundPayload
from simplified_warehouse_sim.solver_adapters import (
    DEFAULT_ACCEPTED_STATUSES,
    DEFAULT_TIMEOUT_GRACE_SECONDS,
    CallableSolverAdapter,
    CLISolverAdapter,
    PreFlightValidationError,
    SolverAdapter,
    SolverExecutionError,
    StaticScheduleSolverAdapter,
)
from simplified_warehouse_sim.validation import (
    PreFlightErrorCode,
    validate_inbound_preflight,
)


def _raw_section_5_1_payload(
    *,
    run_id: str = "OPT-2026-11-18T08:00:00Z",
    time_limit_seconds: float = 60.0,
) -> dict[str, Any]:
    """Return the canonical Section 5.1 raw Inbound JSON dictionary."""
    return {
        "run_metadata": {
            "run_id": run_id,
            "solver_strategy": "MILP",
            "time_limit_seconds": time_limit_seconds,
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


def _consistent_raw_section_5_2_payload(
    *,
    run_id: str = "OPT-2026-11-18T08:00:00Z",
    status: str = "OPTIMAL",
) -> dict[str, Any]:
    """Return a compact, physically consistent Section 5.2 Outbound JSON dict (omitting derived fields)."""
    return {
        "run_metadata": {
            "run_id": run_id,
            "status": status,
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


def _build_inbound(
    *,
    run_id: str = "OPT-2026-11-18T08:00:00Z",
    time_limit_seconds: float = 60.0,
) -> InboundPayload:
    """Build an enriched Section 5.1 InboundPayload."""
    return enrich_inbound_payload(
        _raw_section_5_1_payload(run_id=run_id, time_limit_seconds=time_limit_seconds)
    )


def _write_cli_script(tmp_path: Path, name: str, body: str) -> Path:
    """Write an executable Python helper script inside ``tmp_path``."""
    script_path = tmp_path / name
    script_path.write_text(body, encoding="utf-8")
    return script_path


# ---------------------------------------------------------------------------
# Protocol conformance & constructor validation
# ---------------------------------------------------------------------------


def test_adapters_satisfy_runtime_protocol_and_defaults() -> None:
    outbound = enrich_outbound_payload(_consistent_raw_section_5_2_payload())
    cli_adapter = CLISolverAdapter([sys.executable, "-c", "pass"])
    static_adapter = StaticScheduleSolverAdapter(outbound)
    callable_adapter = CallableSolverAdapter(lambda _inbound: outbound)

    assert isinstance(cli_adapter, SolverAdapter)
    assert isinstance(static_adapter, SolverAdapter)
    assert isinstance(callable_adapter, SolverAdapter)
    assert DEFAULT_TIMEOUT_GRACE_SECONDS == 5.0
    assert DEFAULT_ACCEPTED_STATUSES == frozenset({"OPTIMAL", "FEASIBLE"})


def test_cli_adapter_constructor_validation() -> None:
    with pytest.raises(ValueError):
        CLISolverAdapter("python solver.py")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        CLISolverAdapter([])
    with pytest.raises(ValueError):
        CLISolverAdapter([sys.executable, ""])
    with pytest.raises(ValueError):
        CLISolverAdapter([sys.executable, "   "])
    with pytest.raises(ValueError):
        CLISolverAdapter([sys.executable, "-c", "pass"], timeout_seconds=0.0)
    with pytest.raises(ValueError):
        CLISolverAdapter([sys.executable, "-c", "pass"], timeout_seconds=-1.0)
    with pytest.raises(ValueError):
        CLISolverAdapter([sys.executable, "-c", "pass"], timeout_seconds=float("nan"))
    with pytest.raises(ValueError):
        CLISolverAdapter([sys.executable, "-c", "pass"], timeout_seconds=True)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        CLISolverAdapter([sys.executable, "-c", "pass"], timeout_grace_seconds=-0.1)
    with pytest.raises(ValueError):
        CLISolverAdapter([sys.executable, "-c", "pass"], auto_enrich_outbound="yes")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        CLISolverAdapter([sys.executable, "-c", "pass"], accepted_statuses=[])
    with pytest.raises(ValueError):
        CLISolverAdapter([sys.executable, "-c", "pass"], accepted_statuses=["   "])
    with pytest.raises(ValueError):
        CLISolverAdapter([sys.executable, "-c", "pass"], accepted_statuses="OPTIMAL")
    with pytest.raises(ValueError):
        CLISolverAdapter([sys.executable, "-c", "pass"], accepted_statuses=None)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# CLISolverAdapter real subprocess tests (ADR-V4-10 & ADR-V4-11)
# ---------------------------------------------------------------------------


def test_cli_adapter_happy_path_auto_enriches_and_verifies(tmp_path: Path) -> None:
    inbound = _build_inbound(run_id="CLI-HAPPY-01")
    raw_outbound = _consistent_raw_section_5_2_payload(run_id="CLI-HAPPY-01")

    script = _write_cli_script(
        tmp_path,
        "happy_solver.py",
        (
            "import json, sys\n"
            f"OUTBOUND = {json.dumps(raw_outbound)!r}\n"
            "payload = json.loads(sys.stdin.read())\n"
            "assert payload['run_metadata']['run_id'] == 'CLI-HAPPY-01'\n"
            "assert payload['items']['SKU_A']['pio_demand_o'] == {'1': 8, '2': 24, '3': 16, '4': 24}\n"
            "assert payload['items']['SKU_A']['layers_per_pallet_lpp'] == 5\n"
            "assert payload['items']['SKU_A']['cumulative_demand_co']['4'] == 72\n"
            "assert payload['items']['SKU_A']['pre_replenishment_net_stock_ns_pre']['4'] == -56\n"
            "sys.stdout.write(OUTBOUND)\n"
        ),
    )

    adapter = CLISolverAdapter([Path(sys.executable), script])
    assert adapter.command == (sys.executable, str(script))
    assert adapter.auto_enrich_outbound is True

    outbound = adapter.solve(inbound)
    assert isinstance(outbound, OutboundPayload)
    assert outbound.run_metadata.run_id == "CLI-HAPPY-01"
    assert outbound.item_schedules["SKU_A"].total_pallets_retrieved == {
        "1": 1,
        "2": 1,
        "3": 1,
        "4": 1,
    }
    assert outbound.item_schedules["SKU_A"].cumulative_cases_cr == {
        "1": 8,
        "2": 32,
        "3": 48,
        "4": 72,
    }
    assert outbound.item_schedules["SKU_B"].net_stock_ns == {
        "1": 6.0,
        "2": 0.0,
        "3": 0.0,
        "4": 0.0,
    }

    verification = verify_outbound_schedule(inbound, outbound)
    assert verification.is_valid, verification.errors


def test_cli_adapter_strict_raw_mode_toggle_adr_v4_11(tmp_path: Path) -> None:
    inbound = _build_inbound()
    compact_outbound = _consistent_raw_section_5_2_payload()
    enriched_outbound = enrich_outbound_payload(compact_outbound).model_dump()

    compact_script = _write_cli_script(
        tmp_path,
        "compact_solver.py",
        (
            "import json, sys\n"
            "sys.stdin.read()\n"
            f"print(json.dumps({compact_outbound!r}))\n"
        ),
    )
    strict_adapter = CLISolverAdapter(
        [sys.executable, compact_script],
        auto_enrich_outbound=False,
    )
    with pytest.raises(SolverExecutionError) as exc_info:
        strict_adapter.solve(inbound)
    assert exc_info.value.returncode == 0
    assert isinstance(exc_info.value.__cause__, ValidationError)
    assert exc_info.value.stdout_snippet is not None

    enriched_script = _write_cli_script(
        tmp_path,
        "enriched_solver.py",
        (
            "import json, sys\n"
            "sys.stdin.read()\n"
            f"print(json.dumps({enriched_outbound!r}))\n"
        ),
    )
    strict_ok_adapter = CLISolverAdapter(
        [sys.executable, enriched_script],
        auto_enrich_outbound=False,
    )
    result = strict_ok_adapter.solve(inbound)
    assert isinstance(result, OutboundPayload)
    assert verify_outbound_schedule(inbound, result).is_valid


def test_cli_adapter_does_not_mask_mismatched_derived_fields(tmp_path: Path) -> None:
    inbound = _build_inbound()
    bad_outbound = enrich_outbound_payload(_consistent_raw_section_5_2_payload()).model_dump()
    bad_outbound["item_schedules"]["SKU_A"]["cumulative_cases_cr"]["2"] = 999

    script = _write_cli_script(
        tmp_path,
        "bad_derived_solver.py",
        f"import json, sys\nsys.stdin.read()\nprint(json.dumps({bad_outbound!r}))\n",
    )
    adapter = CLISolverAdapter([sys.executable, script], auto_enrich_outbound=True)
    with pytest.raises(SolverExecutionError) as exc_info:
        adapter.solve(inbound)
    assert isinstance(exc_info.value.__cause__, ValidationError)


def test_cli_adapter_timeout_derivation_and_override(tmp_path: Path) -> None:
    sleep_script = _write_cli_script(
        tmp_path,
        "slow_solver.py",
        (
            "import sys, time\n"
            "sys.stdout.write('working...')\n"
            "sys.stdout.flush()\n"
            "sys.stderr.write('still optimizing\\n')\n"
            "sys.stderr.flush()\n"
            "time.sleep(2.0)\n"
        ),
    )

    inbound_short = _build_inbound(time_limit_seconds=0.1)
    derived_adapter = CLISolverAdapter(
        [sys.executable, sleep_script],
        timeout_grace_seconds=0.1,
    )
    with pytest.raises(SolverExecutionError) as exc_info:
        derived_adapter.solve(inbound_short)
    err = exc_info.value
    assert err.timeout_seconds == pytest.approx(0.2)
    assert err.command == (sys.executable, str(sleep_script))
    assert "0.200s" in str(err)

    inbound_long = _build_inbound(time_limit_seconds=60.0)
    override_adapter = CLISolverAdapter(
        [sys.executable, sleep_script],
        timeout_seconds=0.15,
        timeout_grace_seconds=5.0,
    )
    with pytest.raises(SolverExecutionError) as override_exc:
        override_adapter.solve(inbound_long)
    assert override_exc.value.timeout_seconds == pytest.approx(0.15)


def test_cli_adapter_failure_diagnostics_nonzero_missing_empty_invalid(tmp_path: Path) -> None:
    inbound = _build_inbound()

    # Non-zero exit code with stderr and partial stdout
    nonzero_script = _write_cli_script(
        tmp_path,
        "fail_exit.py",
        (
            "import sys\n"
            "sys.stdin.read()\n"
            "sys.stdout.write('partial output')\n"
            "sys.stderr.write('fatal model error\\nline 2')\n"
            "sys.exit(3)\n"
        ),
    )
    nonzero_adapter = CLISolverAdapter([sys.executable, nonzero_script])
    with pytest.raises(SolverExecutionError) as exc_nonzero:
        nonzero_adapter.solve(inbound)
    err_nz = exc_nonzero.value
    assert err_nz.returncode == 3
    assert err_nz.stderr == "fatal model error\nline 2"
    assert err_nz.command == (sys.executable, str(nonzero_script))
    assert err_nz.stdout_snippet == "partial output"

    # Missing executable
    missing_adapter = CLISolverAdapter(["nonexistent_solver_binary_xyz_98765"])
    with pytest.raises(SolverExecutionError) as exc_missing:
        missing_adapter.solve(inbound)
    assert exc_missing.value.command == ("nonexistent_solver_binary_xyz_98765",)

    # Empty stdout
    empty_script = _write_cli_script(
        tmp_path,
        "empty_stdout.py",
        "import sys\nsys.stdin.read()\nsys.stderr.write('no json produced')\n",
    )
    empty_adapter = CLISolverAdapter([sys.executable, empty_script])
    with pytest.raises(SolverExecutionError) as exc_empty:
        empty_adapter.solve(inbound)
    assert exc_empty.value.returncode == 0
    assert exc_empty.value.stdout_snippet == ""
    assert exc_empty.value.stderr == "no json produced"

    # Invalid JSON stdout (long text to verify bounded snippet)
    invalid_script = _write_cli_script(
        tmp_path,
        "invalid_json.py",
        "import sys\nsys.stdin.read()\nsys.stdout.write('X' * 700)\n",
    )
    invalid_adapter = CLISolverAdapter([sys.executable, invalid_script])
    with pytest.raises(SolverExecutionError) as exc_invalid:
        invalid_adapter.solve(inbound)
    assert exc_invalid.value.returncode == 0
    assert exc_invalid.value.stdout_snippet is not None
    assert len(exc_invalid.value.stdout_snippet) == 500
    assert exc_invalid.value.stdout_snippet.endswith("...")

    # JSON array stdout (non-object root)
    array_script = _write_cli_script(
        tmp_path,
        "array_json.py",
        "import sys\nsys.stdin.read()\nsys.stdout.write('[1, 2, 3]')\n",
    )
    array_adapter = CLISolverAdapter([sys.executable, array_script])
    with pytest.raises(SolverExecutionError) as exc_array:
        array_adapter.solve(inbound)
    assert exc_array.value.stdout_snippet == "[1, 2, 3]"


@pytest.mark.parametrize("bad_status", ["INFEASIBLE", "TIME_LIMIT", "ERROR"])
def test_cli_adapter_rejects_unaccepted_statuses_and_supports_custom_statuses(
    tmp_path: Path,
    bad_status: str,
) -> None:
    inbound = _build_inbound()
    payload = _consistent_raw_section_5_2_payload(status=bad_status)
    script = _write_cli_script(
        tmp_path,
        f"status_{bad_status.lower()}.py",
        f"import json, sys\nsys.stdin.read()\nprint(json.dumps({payload!r}))\n",
    )
    default_adapter = CLISolverAdapter([sys.executable, script])
    with pytest.raises(SolverExecutionError) as exc_info:
        default_adapter.solve(inbound)
    assert exc_info.value.solver_status == bad_status

    suboptimal_payload = _consistent_raw_section_5_2_payload(status="SUBOPTIMAL")
    suboptimal_script = _write_cli_script(
        tmp_path,
        f"status_suboptimal_{bad_status.lower()}.py",
        f"import json, sys\nsys.stdin.read()\nprint(json.dumps({suboptimal_payload!r}))\n",
    )
    custom_adapter = CLISolverAdapter(
        [sys.executable, suboptimal_script],
        accepted_statuses=["OPTIMAL", "FEASIBLE", "  suboptimal  "],
    )
    result = custom_adapter.solve(inbound)
    assert result.run_metadata.status == "SUBOPTIMAL"


def test_cli_adapter_propagates_cwd_and_env(tmp_path: Path) -> None:
    inbound = _build_inbound()
    workdir = tmp_path / "solver_workdir"
    workdir.mkdir()
    raw_outbound = _consistent_raw_section_5_2_payload()

    script = _write_cli_script(
        tmp_path,
        "env_cwd_solver.py",
        (
            "import json, os, sys\n"
            "sys.stdin.read()\n"
            f"out = {raw_outbound!r}\n"
            "assert os.environ.get('WAREHOUSE_SOLVER_TAG') == 'ALPHA-42'\n"
            f"assert os.path.realpath(os.getcwd()) == os.path.realpath({str(workdir)!r})\n"
            "sys.stdout.write(json.dumps(out))\n"
        ),
    )

    adapter = CLISolverAdapter(
        [sys.executable, script],
        cwd=workdir,
        env={"WAREHOUSE_SOLVER_TAG": "ALPHA-42"},
    )
    result = adapter.solve(inbound)
    assert result.run_metadata.status == "OPTIMAL"


# ---------------------------------------------------------------------------
# StaticScheduleSolverAdapter tests
# ---------------------------------------------------------------------------


def test_static_adapter_single_payload_dict_and_immutability(tmp_path: Path) -> None:
    inbound = _build_inbound(run_id="RUN-NEW")
    raw_dict = _consistent_raw_section_5_2_payload(run_id="RUN-FIXTURE")
    raw_snapshot = copy.deepcopy(raw_dict)
    enriched_model = enrich_outbound_payload(raw_dict)

    # Single OutboundPayload
    model_adapter = StaticScheduleSolverAdapter(enriched_model)
    assert model_adapter.schedule_count == 1
    assert model_adapter.call_count == 0
    res_model = model_adapter.solve(inbound)
    assert model_adapter.call_count == 1
    assert res_model.run_metadata.run_id == "RUN-FIXTURE"

    # Single raw dict with auto_enrich_outbound=True vs False
    dict_adapter_enrich = StaticScheduleSolverAdapter(raw_dict, auto_enrich_outbound=True)
    res_dict = dict_adapter_enrich.solve(inbound)
    assert res_dict.item_schedules["SKU_A"].cumulative_cases_cr["4"] == 72
    assert raw_dict == raw_snapshot  # caller dict not mutated

    dict_adapter_strict = StaticScheduleSolverAdapter(raw_dict, auto_enrich_outbound=False)
    with pytest.raises(SolverExecutionError) as exc_strict:
        dict_adapter_strict.solve(inbound)
    assert isinstance(exc_strict.value.__cause__, ValidationError)

    # Single JSON file path
    single_file = tmp_path / "single.json"
    single_file.write_text(json.dumps(raw_dict), encoding="utf-8")
    file_adapter = StaticScheduleSolverAdapter(single_file)
    assert file_adapter.schedule_count == 1
    res_file = file_adapter.solve(inbound)
    assert res_file.item_schedules["SKU_B"].total_pallets_retrieved["1"] == 1


def test_static_adapter_sequence_json_array_repeat_reset_and_sync_run_id(
    tmp_path: Path,
) -> None:
    inbound = _build_inbound(run_id="INBOUND-RUN-99")
    step1 = _consistent_raw_section_5_2_payload(run_id="STEP-1")
    step2 = _consistent_raw_section_5_2_payload(run_id="STEP-2")
    step3 = enrich_outbound_payload(_consistent_raw_section_5_2_payload(run_id="STEP-3"))

    step1_path = tmp_path / "step1.json"
    step1_path.write_text(json.dumps(step1), encoding="utf-8")

    mixed_adapter = StaticScheduleSolverAdapter([step1_path, step2, step3])
    assert mixed_adapter.schedule_count == 3
    assert mixed_adapter.solve(inbound).run_metadata.run_id == "STEP-1"
    assert mixed_adapter.solve(inbound).run_metadata.run_id == "STEP-2"
    assert mixed_adapter.solve(inbound).run_metadata.run_id == "STEP-3"
    assert mixed_adapter.call_count == 3

    with pytest.raises(SolverExecutionError, match="exhausted after 3 call"):
        mixed_adapter.solve(inbound)
    assert mixed_adapter.call_count == 3

    mixed_adapter.reset()
    assert mixed_adapter.call_count == 0
    assert mixed_adapter.solve(inbound).run_metadata.run_id == "STEP-1"

    # JSON array file root expansion + repeat_last + sync_run_id
    array_path = tmp_path / "array_schedules.json"
    array_path.write_text(json.dumps([step1, step2]), encoding="utf-8")

    replay_adapter = StaticScheduleSolverAdapter(
        array_path,
        repeat_last=True,
        sync_run_id=True,
    )
    assert replay_adapter.schedule_count == 2
    out1 = replay_adapter.solve(inbound)
    out2 = replay_adapter.solve(inbound)
    out3 = replay_adapter.solve(inbound)
    assert out1.run_metadata.run_id == "INBOUND-RUN-99"
    assert out2.run_metadata.run_id == "INBOUND-RUN-99"
    assert out3.run_metadata.run_id == "INBOUND-RUN-99"
    assert replay_adapter.call_count == 3
    # Ensure original fixtures were not mutated
    assert step1["run_metadata"]["run_id"] == "STEP-1"
    assert step2["run_metadata"]["run_id"] == "STEP-2"


def test_static_adapter_invalid_files_status_filter_and_bad_args(tmp_path: Path) -> None:
    inbound = _build_inbound()

    missing_adapter = StaticScheduleSolverAdapter(tmp_path / "missing.json")
    with pytest.raises(SolverExecutionError):
        missing_adapter.solve(inbound)

    invalid_json_file = tmp_path / "invalid.json"
    invalid_json_file.write_text("{bad json", encoding="utf-8")
    invalid_adapter = StaticScheduleSolverAdapter(invalid_json_file)
    with pytest.raises(SolverExecutionError):
        invalid_adapter.solve(inbound)

    non_mapping_file = tmp_path / "scalar.json"
    non_mapping_file.write_text("12345", encoding="utf-8")
    scalar_adapter = StaticScheduleSolverAdapter(non_mapping_file)
    with pytest.raises(SolverExecutionError):
        scalar_adapter.solve(inbound)

    empty_array_file = tmp_path / "empty_array.json"
    empty_array_file.write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError):
        StaticScheduleSolverAdapter(empty_array_file)

    bad_status_adapter = StaticScheduleSolverAdapter(
        _consistent_raw_section_5_2_payload(status="INFEASIBLE"),
        accepted_statuses={"OPTIMAL", "FEASIBLE"},
    )
    with pytest.raises(SolverExecutionError) as exc_status:
        bad_status_adapter.solve(inbound)
    assert exc_status.value.solver_status == "INFEASIBLE"

    with pytest.raises(ValueError):
        StaticScheduleSolverAdapter([])
    with pytest.raises(ValueError):
        StaticScheduleSolverAdapter(b"not valid")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        StaticScheduleSolverAdapter([123])  # type: ignore[list-item]


# ---------------------------------------------------------------------------
# CallableSolverAdapter & PreFlightValidationError tests
# ---------------------------------------------------------------------------


def test_callable_adapter_enrichment_strict_errors_and_statuses() -> None:
    inbound = _build_inbound(run_id="CALLABLE-RUN-1")

    def compact_solver(inb: InboundPayload) -> dict[str, Any]:
        return _consistent_raw_section_5_2_payload(run_id=inb.run_metadata.run_id)

    enriching = CallableSolverAdapter(compact_solver)
    out = enriching.solve(inbound)
    assert out.run_metadata.run_id == "CALLABLE-RUN-1"
    assert out.item_schedules["SKU_A"].total_pallets_retrieved["4"] == 1
    assert verify_outbound_schedule(inbound, out).is_valid

    strict = CallableSolverAdapter(compact_solver, auto_enrich_outbound=False)
    with pytest.raises(SolverExecutionError) as exc_strict:
        strict.solve(inbound)
    assert isinstance(exc_strict.value.__cause__, ValidationError)

    enriched_model = enrich_outbound_payload(_consistent_raw_section_5_2_payload())
    model_returning = CallableSolverAdapter(
        lambda _inb: enriched_model,
        auto_enrich_outbound=False,
    )
    assert model_returning.solve(inbound) == enriched_model

    with pytest.raises(TypeError):
        CallableSolverAdapter("not_callable")  # type: ignore[arg-type]

    def exploding_solver(_inb: InboundPayload) -> dict[str, Any]:
        raise RuntimeError("solver crash")

    exploding = CallableSolverAdapter(exploding_solver)
    with pytest.raises(SolverExecutionError, match="RuntimeError") as exc_boom:
        exploding.solve(inbound)
    assert isinstance(exc_boom.value.__cause__, RuntimeError)

    def direct_error_solver(_inb: InboundPayload) -> dict[str, Any]:
        raise SolverExecutionError("direct solver error", solver_status="ERROR")

    direct = CallableSolverAdapter(direct_error_solver)
    with pytest.raises(SolverExecutionError) as exc_direct:
        direct.solve(inbound)
    assert exc_direct.value.solver_status == "ERROR"
    assert exc_direct.value.__cause__ is None

    status_filtered = CallableSolverAdapter(
        lambda _inb: _consistent_raw_section_5_2_payload(status="TIME_LIMIT"),
        accepted_statuses={"OPTIMAL"},
    )
    with pytest.raises(SolverExecutionError) as exc_status:
        status_filtered.solve(inbound)
    assert exc_status.value.solver_status == "TIME_LIMIT"


def test_preflight_validation_error_formatting_and_attributes() -> None:
    raw_bad = _raw_section_5_1_payload()
    # Trigger multiple Section 4 violations in a single pass (> 3 errors)
    raw_bad["items"]["SKU_A"]["cases_per_pallet_cpp"] = 41  # ERR_LAYER_DIVISIBILITY
    raw_bad["warehouse_config"]["safety_limit_s_lim"] = 160  # ERR_CAPACITY_CONSISTENCY
    raw_bad["policy"]["objective_weights"] = [0.5, 0.5, 0.5, 0.5]  # ERR_WEIGHT_NORMALIZATION
    raw_bad["policy"]["alpha_1_normal_penalty"] = 5.0
    raw_bad["policy"]["alpha_2_safety_penalty"] = 1.0  # ERR_CONVEX_PENALTY

    inbound_bad = enrich_inbound_payload(raw_bad)
    pf_result = validate_inbound_preflight(inbound_bad)
    assert not pf_result.is_valid
    assert len(pf_result.errors) >= 4

    err = PreFlightValidationError(
        pf_result,
        step_index=2,
        run_id=inbound_bad.run_metadata.run_id,
    )
    assert err.preflight_result is pf_result
    assert err.step_index == 2
    assert err.run_id == "OPT-2026-11-18T08:00:00Z"

    msg = str(err)
    assert "step_index=2" in msg
    assert "OPT-2026-11-18T08:00:00Z" in msg
    for code in (
        PreFlightErrorCode.ERR_LAYER_DIVISIBILITY.value,
        PreFlightErrorCode.ERR_CAPACITY_CONSISTENCY.value,
        PreFlightErrorCode.ERR_WEIGHT_NORMALIZATION.value,
        PreFlightErrorCode.ERR_CONVEX_PENALTY.value,
    ):
        assert code in msg
    assert f"(+{len(pf_result.errors) - 3} more)" in msg

    err_minimal = PreFlightValidationError(pf_result)
    assert err_minimal.step_index is None
    assert err_minimal.run_id is None
    assert "step_index" not in str(err_minimal)
