"""Rolling-horizon and single-shot orchestrator connecting solver adapters and simulator."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

from pydantic import BaseModel, ConfigDict

from simplified_warehouse_sim.preprocessing import enrich_inbound_payload
from simplified_warehouse_sim.schedule_verifier import (
    CONSTRAINT_FLOAT_TOL,
    DEFAULT_OBJECTIVE_TOL,
    ObjectiveBreakdown,
    OutboundVerificationResult,
)
from simplified_warehouse_sim.schemas import InboundPayload, OutboundPayload
from simplified_warehouse_sim.simulator import (
    CumulativeSimulationKPIs,
    DiscreteWarehouseSimulator,
    ExecutedBucketRecord,
    RollingStepResult,
    SimulatorState,
    SingleShotResult,
)
from simplified_warehouse_sim.solver_adapters import (
    PreFlightValidationError,
    SolverAdapter,
)
from simplified_warehouse_sim.validation import (
    PreFlightValidationResult,
    validate_inbound_preflight,
)

__all__ = [
    "StepPayloadPair",
    "SingleShotRunResult",
    "RollingHorizonRunResult",
    "RollingHorizonOrchestrator",
]


class _OrchestratorModel(BaseModel):
    """Base Pydantic model forbidding unexpected attributes."""

    model_config = ConfigDict(extra="forbid")


class StepPayloadPair(_OrchestratorModel):
    """Inbound snapshot, pre-flight validation result, and outbound schedule for one step."""

    step_index: int
    inbound: InboundPayload
    preflight: PreFlightValidationResult
    outbound: OutboundPayload


class SingleShotRunResult(_OrchestratorModel):
    """Structured result returned by :meth:`RollingHorizonOrchestrator.run_single_shot`."""

    inbound: InboundPayload
    preflight: PreFlightValidationResult
    outbound: OutboundPayload
    simulation: SingleShotResult
    verification: OutboundVerificationResult
    objective: ObjectiveBreakdown
    trajectory: list[ExecutedBucketRecord]
    kpis: CumulativeSimulationKPIs
    final_state: SimulatorState


class RollingHorizonRunResult(_OrchestratorModel):
    """Structured result returned by :meth:`RollingHorizonOrchestrator.run_rolling_horizon`."""

    steps: list[RollingStepResult]
    payload_pairs: list[StepPayloadPair]
    trajectory: list[ExecutedBucketRecord]
    kpis: CumulativeSimulationKPIs
    final_state: SimulatorState
    total_steps: int
    total_executed_buckets: int

    @property
    def inbound_payloads(self) -> list[InboundPayload]:
        """Return ordered inbound snapshots across all executed rolling steps."""
        return [pair.inbound for pair in self.payload_pairs]

    @property
    def outbound_payloads(self) -> list[OutboundPayload]:
        """Return ordered outbound schedules across all executed rolling steps."""
        return [pair.outbound for pair in self.payload_pairs]


def _validate_bool(value: Any, name: str) -> bool:
    """Validate that a flag is strictly a ``bool``."""
    if not isinstance(value, bool):
        raise ValueError(f"{name} must be a bool, got {type(value).__name__}")
    return value


def _validate_non_negative_float(value: Any, name: str) -> float:
    """Validate that a numeric parameter is finite, non-boolean, and >= 0.0."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number >= 0.0, got {value!r}")
    result = float(value)
    if not math.isfinite(result) or result < 0.0:
        raise ValueError(f"{name} must be finite and >= 0.0, got {value!r}")
    return result


def _validate_positive_int(value: Any, name: str) -> int:
    """Validate that a count parameter is a non-boolean integer >= 1."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(
            f"{name} must be a non-boolean integer >= 1, got {type(value).__name__}"
        )
    if value < 1:
        raise ValueError(f"{name} must be >= 1, got {value}")
    return value


def _validate_non_negative_int(value: Any, context: str) -> int:
    """Validate that a demand element is a non-boolean integer >= 0."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(
            f"{context}: expected non-boolean integer >= 0, got {type(value).__name__}"
        )
    if value < 0:
        raise ValueError(f"{context}: expected integer >= 0, got {value}")
    return value


def _compute_step_sizes(
    *,
    execution_buckets: int,
    t_max: int,
    num_steps: int | None,
    total_buckets: int | None,
) -> list[int]:
    """Validate horizon execution controls and compute per-step ``execution_buckets`` sizes."""
    m = _validate_positive_int(execution_buckets, "execution_buckets")
    if m > t_max:
        raise ValueError(
            f"execution_buckets must satisfy 1 <= execution_buckets <= t_max ({t_max}), got {m}"
        )

    if (num_steps is None) == (total_buckets is None):
        raise ValueError("Specify exactly one of num_steps or total_buckets")

    if num_steps is not None:
        steps = _validate_positive_int(num_steps, "num_steps")
        return [m] * steps

    assert total_buckets is not None
    remaining = _validate_positive_int(total_buckets, "total_buckets")
    sizes: list[int] = []
    while remaining > 0:
        chunk = min(m, remaining)
        sizes.append(chunk)
        remaining -= chunk
    return sizes


def _normalize_global_mapping(
    future_demand: Mapping[str, Any],
    t_max: int,
) -> dict[str, Any]:
    """Normalize any global ``Sequence[int]`` (len > ``t_max``) to a 1-based bucket mapping."""
    normalized: dict[str, Any] = {}
    for sku_id, series in future_demand.items():
        if (
            isinstance(series, Sequence)
            and not isinstance(series, (str, bytes, bytearray))
            and len(series) > t_max
        ):
            normalized[sku_id] = {
                str(idx + 1): _validate_non_negative_int(
                    val, f"future_demand['{sku_id}'][{idx}]"
                )
                for idx, val in enumerate(series)
            }
        else:
            normalized[sku_id] = series
    return normalized


def _prepare_future_demand(
    future_demand: Any,
    *,
    step_sizes: list[int],
    t_max: int,
    zero_pad_future_demand: bool,
) -> tuple[str, Any]:
    """Validate top-level ``future_demand`` shape and normalize global arrays once.

    Returns ``(mode, normalized_data)`` where ``mode`` is one of
    ``'none'``, ``'sequence'``, or ``'mapping'``.
    """
    if future_demand is None:
        if len(step_sizes) > 1 and not zero_pad_future_demand:
            raise ValueError(
                "future_demand is required for multi-step rolling-horizon runs "
                "when zero_pad_future_demand=False"
            )
        return "none", None

    if isinstance(future_demand, Mapping):
        return "mapping", _normalize_global_mapping(future_demand, t_max)

    if isinstance(future_demand, Sequence) and not isinstance(
        future_demand, (str, bytes, bytearray)
    ):
        num_steps = len(step_sizes)
        if len(future_demand) not in (num_steps - 1, num_steps):
            raise ValueError(
                f"Per-step future_demand sequence length ({len(future_demand)}) must equal "
                f"num_steps - 1 ({num_steps - 1}) or num_steps ({num_steps})"
            )
        steps_list: list[Mapping[str, Any]] = []
        for idx, entry in enumerate(future_demand):
            if not isinstance(entry, Mapping):
                raise ValueError(
                    f"future_demand[{idx}] must be a Mapping, got {type(entry).__name__}"
                )
            steps_list.append(entry)
        return "sequence", steps_list

    raise ValueError(
        "future_demand must be None, a Mapping, or a Sequence of Mappings; "
        f"got {type(future_demand).__name__}"
    )


def _extract_positive_int_keys(series: Any) -> set[int] | None:
    """Return integer bucket keys if ``series`` is a Mapping with ASCII positive-int keys."""
    if not isinstance(series, Mapping) or not series:
        return None
    keys: set[int] = set()
    for raw_key in series.keys():
        if not isinstance(raw_key, str) or not raw_key.isascii() or not raw_key.isdigit():
            return None
        parsed = int(raw_key)
        if parsed < 1:
            return None
        keys.add(parsed)
    return keys


def _is_exhausted_global_mapping(
    future_demand: Mapping[str, Any],
    *,
    sku_ids: Sequence[str],
    global_offset: int,
    step_m: int,
    t_max: int,
) -> bool:
    """Return True when a global demand mapping already served prior steps and stops before ``G + M + T_max``."""
    if not sku_ids or any(sku_id not in future_demand for sku_id in sku_ids):
        return False

    rel_full_keys = set(range(1, t_max + 1))
    rel_tail_keys = set(range(1, step_m + 1)) if step_m < t_max else set()
    global_tail_keys = set(
        range(global_offset + t_max + 1, global_offset + t_max + step_m + 1)
    )
    global_next_keys = set(
        range(global_offset + step_m + 1, global_offset + step_m + t_max + 1)
    )
    needed_end = global_offset + step_m + t_max

    for sku_id in sku_ids:
        int_keys = _extract_positive_int_keys(future_demand[sku_id])
        if int_keys is None:
            return False
        if int_keys == rel_full_keys or (rel_tail_keys and int_keys == rel_tail_keys):
            return False
        if int_keys == global_tail_keys or global_next_keys.issubset(int_keys):
            return False
        max_key = max(int_keys)
        if max_key <= t_max or max_key >= needed_end:
            return False

    return True


def _zero_pad_global_mapping_for_step(
    future_demand: Mapping[str, Any],
    *,
    sku_ids: Sequence[str],
    global_offset: int,
    step_m: int,
    t_max: int,
) -> dict[str, Any] | None:
    """Zero-pad buckets strictly beyond a global mapping's last key up to ``G + M + T_max``."""
    if not sku_ids or any(sku_id not in future_demand for sku_id in sku_ids):
        return None

    needed_range = range(global_offset + step_m + 1, global_offset + step_m + t_max + 1)
    padded: dict[str, dict[str, int]] = {}

    for sku_id in sku_ids:
        series = future_demand[sku_id]
        int_keys = _extract_positive_int_keys(series)
        if int_keys is None:
            return None
        max_key = max(int_keys)
        if max_key <= t_max:
            return None
        sku_map: dict[str, int] = {str(k): series[str(k)] for k in int_keys}
        for bucket in needed_range:
            if bucket not in int_keys:
                if bucket <= max_key:
                    # Leave interior gaps intact so simulator validation rejects them.
                    return None
                sku_map[str(bucket)] = 0
        padded[sku_id] = sku_map

    return padded


class RollingHorizonOrchestrator:
    """End-to-end orchestrator coordinating pre-flight gating, solving, verification, and simulation."""

    def __init__(
        self,
        solver: SolverAdapter,
        *,
        simulator: DiscreteWarehouseSimulator | None = None,
        float_tol: float = CONSTRAINT_FLOAT_TOL,
        enforce_objective_match: bool = False,
        objective_tolerance: float = DEFAULT_OBJECTIVE_TOL,
    ) -> None:
        if not isinstance(solver, SolverAdapter):
            raise TypeError(
                "solver must implement SolverAdapter (have a callable solve method), "
                f"got {type(solver).__name__}"
            )
        if simulator is not None and not isinstance(simulator, DiscreteWarehouseSimulator):
            raise TypeError(
                "simulator must be a DiscreteWarehouseSimulator or None, "
                f"got {type(simulator).__name__}"
            )
        validated_float_tol = _validate_non_negative_float(float_tol, "float_tol")
        self._enforce_objective_match = _validate_bool(
            enforce_objective_match, "enforce_objective_match"
        )
        self._objective_tolerance = _validate_non_negative_float(
            objective_tolerance, "objective_tolerance"
        )
        self._solver: SolverAdapter = solver
        self._simulator: DiscreteWarehouseSimulator = (
            DiscreteWarehouseSimulator(float_tol=validated_float_tol)
            if simulator is None
            else simulator
        )

    @property
    def simulator(self) -> DiscreteWarehouseSimulator:
        """Return the underlying discrete-bucket warehouse simulator."""
        return self._simulator

    @property
    def solver(self) -> SolverAdapter:
        """Return the configured solver adapter."""
        return self._solver

    @property
    def enforce_objective_match(self) -> bool:
        """Return default strict objective-match enforcement policy."""
        return self._enforce_objective_match

    @property
    def objective_tolerance(self) -> float:
        """Return default Objective J comparison tolerance."""
        return self._objective_tolerance

    def _resolve_objective_options(
        self,
        enforce_objective_match: bool | None,
        objective_tolerance: float | None,
    ) -> tuple[bool, float]:
        """Resolve per-run objective verification options against orchestrator defaults."""
        eff_enforce = (
            self._enforce_objective_match
            if enforce_objective_match is None
            else _validate_bool(enforce_objective_match, "enforce_objective_match")
        )
        eff_tol = (
            self._objective_tolerance
            if objective_tolerance is None
            else _validate_non_negative_float(objective_tolerance, "objective_tolerance")
        )
        return eff_enforce, eff_tol

    def _prepare_and_solve(
        self,
        raw_or_enriched_inbound: InboundPayload | Mapping[str, Any],
        *,
        step_index: int,
    ) -> tuple[InboundPayload, PreFlightValidationResult, OutboundPayload]:
        """Enrich inbound payload, enforce Section 4 pre-flight checks, then invoke solver."""
        inbound = enrich_inbound_payload(raw_or_enriched_inbound)
        preflight = validate_inbound_preflight(inbound)
        if not preflight.is_valid:
            raise PreFlightValidationError(
                preflight,
                step_index=step_index,
                run_id=inbound.run_metadata.run_id,
            )

        outbound = self._solver.solve(inbound)
        if not isinstance(outbound, OutboundPayload):
            outbound = OutboundPayload.model_validate(outbound)
        return inbound, preflight, outbound

    def run_single_shot(
        self,
        initial_inbound: InboundPayload | Mapping[str, Any],
        *,
        enforce_objective_match: bool | None = None,
        objective_tolerance: float | None = None,
    ) -> SingleShotRunResult:
        """Run a full 1..T_max single-shot optimization, verification, and simulation cycle."""
        eff_enforce, eff_tol = self._resolve_objective_options(
            enforce_objective_match, objective_tolerance
        )
        self._simulator.reset()

        inbound, preflight, outbound = self._prepare_and_solve(
            initial_inbound, step_index=1
        )
        sim_res = self._simulator.execute_single_shot(
            inbound,
            outbound,
            enforce_objective_match=eff_enforce,
            objective_tolerance=eff_tol,
        )
        return SingleShotRunResult(
            inbound=inbound,
            preflight=preflight,
            outbound=outbound,
            simulation=sim_res,
            verification=sim_res.verification,
            objective=sim_res.objective,
            trajectory=sim_res.trajectory,
            kpis=sim_res.kpis,
            final_state=sim_res.final_state,
        )

    def run_rolling_horizon(
        self,
        initial_inbound: InboundPayload | Mapping[str, Any],
        *,
        execution_buckets: int,
        num_steps: int | None = None,
        total_buckets: int | None = None,
        future_demand: (
            Mapping[str, Sequence[int] | Mapping[str, int]]
            | Sequence[Mapping[str, Sequence[int] | Mapping[str, int]]]
            | None
        ) = None,
        zero_pad_future_demand: bool = False,
        enforce_objective_match: bool | None = None,
        objective_tolerance: float | None = None,
    ) -> RollingHorizonRunResult:
        """Execute a multi-step rolling-horizon workflow with full pre-flight and schedule gates."""
        eff_enforce, eff_tol = self._resolve_objective_options(
            enforce_objective_match, objective_tolerance
        )
        _validate_bool(zero_pad_future_demand, "zero_pad_future_demand")

        initial_enriched = enrich_inbound_payload(initial_inbound)
        t_max = initial_enriched.horizon.t_max
        step_sizes = _compute_step_sizes(
            execution_buckets=execution_buckets,
            t_max=t_max,
            num_steps=num_steps,
            total_buckets=total_buckets,
        )
        fd_mode, prepared_fd = _prepare_future_demand(
            future_demand,
            step_sizes=step_sizes,
            t_max=t_max,
            zero_pad_future_demand=zero_pad_future_demand,
        )

        self._simulator.reset()
        current_input: InboundPayload | Mapping[str, Any] = initial_enriched
        steps: list[RollingStepResult] = []
        payload_pairs: list[StepPayloadPair] = []

        for idx, step_m in enumerate(step_sizes):
            step_index = idx + 1
            is_final_step = idx == len(step_sizes) - 1

            current_inbound, preflight, outbound = self._prepare_and_solve(
                current_input, step_index=step_index
            )
            sku_ids = list(current_inbound.items.keys())
            global_offset = self._simulator.state.global_bucket_offset

            if fd_mode == "sequence":
                step_future_demand = prepared_fd[idx] if idx < len(prepared_fd) else None
            else:
                step_future_demand = prepared_fd

            skip_next_inbound = False
            if is_final_step and not zero_pad_future_demand:
                if fd_mode == "none":
                    # Only reach here when len(step_sizes) == 1.
                    skip_next_inbound = True
                elif fd_mode == "sequence" and step_future_demand is None:
                    skip_next_inbound = True
                elif (
                    fd_mode == "mapping"
                    and idx > 0
                    and _is_exhausted_global_mapping(
                        step_future_demand,
                        sku_ids=sku_ids,
                        global_offset=global_offset,
                        step_m=step_m,
                        t_max=current_inbound.horizon.t_max,
                    )
                ):
                    skip_next_inbound = True

            if skip_next_inbound:
                self._simulator.apply_schedule(
                    current_inbound,
                    outbound,
                    execution_buckets=step_m,
                    enforce_objective_match=eff_enforce,
                    objective_tolerance=eff_tol,
                )
                step_result = self._simulator.step_results[-1]
            else:
                effective_fd = step_future_demand
                if (
                    zero_pad_future_demand
                    and fd_mode == "mapping"
                    and _is_exhausted_global_mapping(
                        step_future_demand,
                        sku_ids=sku_ids,
                        global_offset=global_offset,
                        step_m=step_m,
                        t_max=current_inbound.horizon.t_max,
                    )
                ):
                    padded = _zero_pad_global_mapping_for_step(
                        step_future_demand,
                        sku_ids=sku_ids,
                        global_offset=global_offset,
                        step_m=step_m,
                        t_max=current_inbound.horizon.t_max,
                    )
                    if padded is not None:
                        effective_fd = padded

                step_result = self._simulator.step_rolling_horizon(
                    current_inbound,
                    outbound,
                    execution_buckets=step_m,
                    future_demand=effective_fd,
                    zero_pad_future_demand=zero_pad_future_demand,
                    enforce_objective_match=eff_enforce,
                    objective_tolerance=eff_tol,
                )
                if not is_final_step:
                    if step_result.next_inbound is None:
                        raise ValueError(
                            f"Cannot advance past step {step_index}: next_inbound was not constructed"
                        )
                    current_input = step_result.next_inbound

            payload_pairs.append(
                StepPayloadPair(
                    step_index=step_index,
                    inbound=current_inbound,
                    preflight=preflight,
                    outbound=outbound,
                )
            )
            steps.append(step_result)

        final_kpis = self._simulator.kpis
        return RollingHorizonRunResult(
            steps=steps,
            payload_pairs=payload_pairs,
            trajectory=self._simulator.history,
            kpis=final_kpis,
            final_state=self._simulator.state,
            total_steps=len(steps),
            total_executed_buckets=final_kpis.executed_buckets,
        )
