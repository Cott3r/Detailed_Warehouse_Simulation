"""Discrete time-bucket warehouse simulation engine (single-shot & rolling-horizon)."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from simplified_warehouse_sim.preprocessing import enrich_inbound_payload
from simplified_warehouse_sim.schedule_verifier import (
    CONSTRAINT_FLOAT_TOL,
    DEFAULT_OBJECTIVE_TOL,
    ObjectiveBreakdown,
    OutboundVerificationResult,
    evaluate_objective_j,
    verify_outbound_schedule,
)
from simplified_warehouse_sim.schemas import InboundPayload, OutboundPayload

__all__ = [
    "ScheduleVerificationError",
    "ExecutedItemBucketState",
    "ExecutedBucketRecord",
    "CumulativeSimulationKPIs",
    "SimulatorState",
    "SingleShotResult",
    "RollingStepResult",
    "DiscreteWarehouseSimulator",
]


class _SimulatorModel(BaseModel):
    """Base Pydantic model forbidding unexpected attributes."""

    model_config = ConfigDict(extra="forbid")


class ScheduleVerificationError(ValueError):
    """Raised when an outbound schedule fails Section 3/4 verification."""

    def __init__(self, verification_result: OutboundVerificationResult) -> None:
        self.verification_result = verification_result
        codes = [code.value for code in verification_result.error_codes]
        code_summary = ", ".join(codes) if codes else "UNKNOWN"
        preview_messages = [v.message for v in verification_result.errors[:3]]
        preview = "; ".join(preview_messages) if preview_messages else "no violation details"
        if len(verification_result.errors) > 3:
            preview = f"{preview} (+{len(verification_result.errors) - 3} more)"
        super().__init__(f"Outbound schedule verification failed [{code_summary}]: {preview}")


class ExecutedItemBucketState(_SimulatorModel):
    """Realized per-SKU state and flows in a single executed time bucket."""

    item_id: str
    demand_o: int
    completed_layers_n: int
    partial_pallet_layers_n_part: int
    full_pallets_p_full: int
    partial_pallets_p_part: int
    total_pallets_retrieved: int
    replenished_cases_r: int
    effective_workload_w: float
    carried_wip_layers: float
    on_hand_inventory_i: float
    backlog_delta: float
    net_stock_ns: float


class ExecutedBucketRecord(_SimulatorModel):
    """Aggregate realized warehouse state for a single executed time bucket."""

    global_bucket: int
    local_bucket: int
    step_index: int
    run_id: str
    active_stations_z: int
    normal_utilization_theta1: float
    excess_utilization_theta2: float
    total_on_hand_inventory: float
    total_backlog: float
    total_replenished_cases: int
    total_pallets_retrieved: int
    total_partial_pallets: int
    item_states: dict[str, ExecutedItemBucketState]


class CumulativeSimulationKPIs(_SimulatorModel):
    """Cumulative KPI metrics across all executed discrete time buckets."""

    executed_buckets: int = 0
    total_demand_o: int = 0
    total_replenished_cases: int = 0
    total_completed_layers: int = 0
    total_pallets_retrieved: int = 0
    total_full_pallets: int = 0
    total_partial_pallets: int = 0
    total_effective_workload: float = 0.0
    total_station_buckets_z: int = 0
    min_active_stations_executed: int | None = None
    max_active_stations_executed: int | None = None
    peak_reserve_utilization: float = 0.0
    peak_excess_utilization_theta2: float = 0.0
    total_normal_utilization_theta1: float = 0.0
    total_excess_utilization_theta2: float = 0.0
    total_backlog_case_buckets: float = 0.0
    final_on_hand_inventory: dict[str, int] = Field(default_factory=dict)
    final_backlog: dict[str, int] = Field(default_factory=dict)
    final_carried_wip_layers: dict[str, float] = Field(default_factory=dict)
    total_executed_objective_j: float = 0.0


class SimulatorState(_SimulatorModel):
    """Snapshot of the discrete-bucket simulator state."""

    step_count: int = 0
    global_bucket_offset: int = 0
    current_inventory: dict[str, int] = Field(default_factory=dict)
    carried_backlog: dict[str, int] = Field(default_factory=dict)
    carried_wip_layers: dict[str, float] = Field(default_factory=dict)
    kpis: CumulativeSimulationKPIs = Field(default_factory=CumulativeSimulationKPIs)


class SingleShotResult(_SimulatorModel):
    """Result returned by single-shot or prefix schedule execution."""

    verification: OutboundVerificationResult
    objective: ObjectiveBreakdown
    trajectory: list[ExecutedBucketRecord]
    kpis: CumulativeSimulationKPIs
    final_state: SimulatorState


class RollingStepResult(_SimulatorModel):
    """Result returned by a rolling-horizon step transition."""

    step_index: int
    execution_buckets: int
    verification: OutboundVerificationResult
    planned_objective: ObjectiveBreakdown
    executed_objective: ObjectiveBreakdown
    executed_trajectory: list[ExecutedBucketRecord]
    next_inbound: InboundPayload | None
    state: SimulatorState


def _validate_non_negative_tol(value: Any, name: str) -> float:
    """Validate that a tolerance parameter is a finite non-boolean number >= 0.0."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number >= 0.0, got {value!r}")
    result = float(value)
    if not math.isfinite(result) or result < 0.0:
        raise ValueError(f"{name} must be finite and >= 0.0, got {value!r}")
    return result


def _validate_execution_buckets(execution_buckets: Any, t_max: int) -> int:
    """Validate execution prefix M as a non-bool integer in [1, t_max]."""
    if isinstance(execution_buckets, bool) or not isinstance(execution_buckets, int):
        raise ValueError(
            "execution_buckets must be a non-boolean integer, "
            f"got {type(execution_buckets).__name__}"
        )
    if not (1 <= execution_buckets <= t_max):
        raise ValueError(
            f"execution_buckets must satisfy 1 <= M <= t_max ({t_max}), got {execution_buckets}"
        )
    return execution_buckets


def _validate_non_negative_int(value: Any, context: str) -> int:
    """Ensure ``value`` is a non-boolean integer >= 0."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(
            f"{context}: expected a non-boolean integer, got {type(value).__name__}"
        )
    if value < 0:
        raise ValueError(f"{context}: expected integer >= 0, got {value}")
    return value


def _coerce_inbound_payload(inbound: InboundPayload | Mapping[str, Any]) -> InboundPayload:
    """Coerce mapping or InboundPayload via strict Pydantic v2 validation."""
    if isinstance(inbound, InboundPayload):
        return inbound
    return InboundPayload.model_validate(inbound)


def _coerce_outbound_payload(outbound: OutboundPayload | Mapping[str, Any]) -> OutboundPayload:
    """Coerce mapping or OutboundPayload via strict Pydantic v2 validation."""
    if isinstance(outbound, OutboundPayload):
        return outbound
    return OutboundPayload.model_validate(outbound)


def _resolve_next_horizon_base_demand(
    inbound_model: InboundPayload,
    sku_id: str,
    execution_buckets: int,
    global_offset: int,
    future_demand: Mapping[str, Any] | None,
    *,
    zero_pad_future_demand: bool = False,
) -> list[int]:
    """Resolve base demand ``O_{i,1..T_max}^{base}`` for the shifted rolling horizon (ADR-V4-09).

    Supports ``Sequence[int]`` of length ``M`` (tail appended after shifted inbound
    ``M+1..T_max``) or ``T_max`` (full shifted horizon), and ``Mapping[str, int]`` in all
    four unambiguous key layouts:
    1. Exact relative tail ``{'1'..'M'}`` (when ``M < T_max``)
    2. Exact relative full horizon ``{'1'..'T_max'}``
    3. Exact global tail ``{str(G + T_max + 1) .. str(G + T_max + M)}``
    4. Exact or superset global next horizon ``{str(G + M + 1) .. str(G + M + T_max)}``
    """
    t_max = inbound_model.horizon.t_max
    inbound_item = inbound_model.items[sku_id]
    shifted_prefix = [
        int(inbound_item.pio_demand_o[str(t)])
        for t in range(execution_buckets + 1, t_max + 1)
    ]

    if future_demand is None:
        if zero_pad_future_demand:
            return shifted_prefix + [0] * execution_buckets
        raise ValueError(
            "future_demand is required to construct next_inbound when "
            "zero_pad_future_demand=False"
        )

    if not isinstance(future_demand, Mapping):
        raise ValueError(
            f"future_demand must be a mapping keyed by SKU ID, got {type(future_demand).__name__}"
        )
    if sku_id not in future_demand:
        raise ValueError(f"future_demand is missing demand series for item '{sku_id}'")

    sku_demand = future_demand[sku_id]
    if isinstance(sku_demand, (str, bytes, bytearray)):
        raise ValueError(
            f"future_demand['{sku_id}'] cannot be a string/bytes, got {type(sku_demand).__name__}"
        )

    if isinstance(sku_demand, Sequence):
        values = [
            _validate_non_negative_int(val, f"future_demand['{sku_id}'][{idx}]")
            for idx, val in enumerate(sku_demand)
        ]
        if len(values) == execution_buckets:
            return shifted_prefix + values
        if len(values) == t_max:
            return values
        raise ValueError(
            f"future_demand['{sku_id}'] sequence length ({len(values)}) must equal "
            f"execution_buckets ({execution_buckets}) or t_max ({t_max})"
        )

    if isinstance(sku_demand, Mapping):
        non_str_keys = [k for k in sku_demand.keys() if not isinstance(k, str)]
        if non_str_keys:
            raise ValueError(
                f"future_demand['{sku_id}'] bucket keys must be strings, got {non_str_keys!r}"
            )
        validated_map = {
            key: _validate_non_negative_int(val, f"future_demand['{sku_id}']['{key}']")
            for key, val in sku_demand.items()
        }
        keys = set(validated_map.keys())

        rel_tail_keys = {str(t) for t in range(1, execution_buckets + 1)}
        if execution_buckets < t_max and keys == rel_tail_keys:
            tail = [validated_map[str(t)] for t in range(1, execution_buckets + 1)]
            return shifted_prefix + tail

        rel_full_keys = {str(t) for t in range(1, t_max + 1)}
        if keys == rel_full_keys:
            return [validated_map[str(t)] for t in range(1, t_max + 1)]

        global_tail_range = range(
            global_offset + t_max + 1,
            global_offset + t_max + execution_buckets + 1,
        )
        global_tail_keys = {str(t) for t in global_tail_range}
        if keys == global_tail_keys:
            tail = [validated_map[str(t)] for t in global_tail_range]
            return shifted_prefix + tail

        global_next_range = range(
            global_offset + execution_buckets + 1,
            global_offset + execution_buckets + t_max + 1,
        )
        global_next_keys = {str(t) for t in global_next_range}
        if global_next_keys.issubset(keys):
            return [validated_map[str(t)] for t in global_next_range]

        raise ValueError(
            f"future_demand['{sku_id}'] keys {sorted(keys)!r} do not match any supported "
            "bucket layout (relative tail, relative full horizon, global tail, or "
            "global next-horizon superset)"
        )

    raise ValueError(
        f"future_demand['{sku_id}'] must be a Sequence[int] or Mapping[str, int], "
        f"got {type(sku_demand).__name__}"
    )


class DiscreteWarehouseSimulator:
    """Deterministic discrete time-bucket warehouse simulation engine."""

    def __init__(self, *, float_tol: float = CONSTRAINT_FLOAT_TOL) -> None:
        self._float_tol = _validate_non_negative_tol(float_tol, "float_tol")
        self.reset()

    def reset(self) -> None:
        """Reset all simulation trajectory, state carry-over, and KPI accumulators."""
        self._step_count: int = 0
        self._global_bucket_offset: int = 0
        self._base_run_id: str | None = None
        self._current_inventory: dict[str, int] = {}
        self._carried_backlog: dict[str, int] = {}
        self._carried_wip_layers: dict[str, float] = {}
        self._history: list[ExecutedBucketRecord] = []
        self._step_results: list[RollingStepResult] = []
        self._kpis: CumulativeSimulationKPIs = CumulativeSimulationKPIs()

    @property
    def float_tol(self) -> float:
        """Return configured floating-point verification tolerance."""
        return self._float_tol

    @property
    def state(self) -> SimulatorState:
        """Return a deep-copied snapshot of the current simulator state."""
        return SimulatorState(
            step_count=self._step_count,
            global_bucket_offset=self._global_bucket_offset,
            current_inventory=dict(self._current_inventory),
            carried_backlog=dict(self._carried_backlog),
            carried_wip_layers=dict(self._carried_wip_layers),
            kpis=self._kpis.model_copy(deep=True),
        )

    @property
    def history(self) -> list[ExecutedBucketRecord]:
        """Return a deep-copied list of all executed bucket records."""
        return [record.model_copy(deep=True) for record in self._history]

    @property
    def step_results(self) -> list[RollingStepResult]:
        """Return a deep-copied list of all committed step results."""
        return [result.model_copy(deep=True) for result in self._step_results]

    @property
    def kpis(self) -> CumulativeSimulationKPIs:
        """Return a deep-copied snapshot of cumulative KPIs."""
        return self._kpis.model_copy(deep=True)

    def _validate_continuity(self, inbound_model: InboundPayload) -> None:
        """Verify inbound SKU set and I_{i,0} match carried simulator inventory."""
        expected_skus = set(self._current_inventory.keys())
        actual_skus = set(inbound_model.items.keys())
        if actual_skus != expected_skus:
            missing = sorted(expected_skus - actual_skus)
            extra = sorted(actual_skus - expected_skus)
            raise ValueError(
                "State continuity mismatch: inbound items do not match active simulator "
                f"SKUs (missing={missing}, unexpected={extra})"
            )

        for sku_id, item in inbound_model.items.items():
            expected_i0 = self._current_inventory[sku_id]
            if item.initial_inventory_i0 != expected_i0:
                raise ValueError(
                    f"State continuity mismatch for '{sku_id}': "
                    f"initial_inventory_i0 ({item.initial_inventory_i0}) != "
                    f"simulator current_inventory ({expected_i0})"
                )

    def _build_next_inbound(
        self,
        inbound_model: InboundPayload,
        outbound_model: OutboundPayload,
        execution_buckets: int,
        future_demand: Mapping[str, Any] | None,
        next_run_id: str | None,
        zero_pad_future_demand: bool,
    ) -> InboundPayload:
        """Construct enriched t=0 InboundPayload for the next rolling step (ADR-V4-09)."""
        if next_run_id is not None:
            if not isinstance(next_run_id, str) or not next_run_id.strip():
                raise ValueError("next_run_id must be a non-empty string when provided")
            resolved_run_id = next_run_id.strip()
        else:
            base_run_id = (
                self._base_run_id
                if self._step_count > 0 and self._base_run_id is not None
                else inbound_model.run_metadata.run_id
            )
            resolved_run_id = f"{base_run_id}-step-{self._step_count + 2}"

        t_max = inbound_model.horizon.t_max
        bucket_key = str(execution_buckets)
        next_items: dict[str, dict[str, Any]] = {}

        for sku_id, inbound_item in inbound_model.items.items():
            base_future = _resolve_next_horizon_base_demand(
                inbound_model=inbound_model,
                sku_id=sku_id,
                execution_buckets=execution_buckets,
                global_offset=self._global_bucket_offset,
                future_demand=future_demand,
                zero_pad_future_demand=zero_pad_future_demand,
            )
            outbound_item = outbound_model.item_schedules[sku_id]
            i0_new = max(0, int(round(float(outbound_item.on_hand_inventory_i[bucket_key]))))
            backlog_m = max(0, int(round(float(outbound_item.backlog_delta[bucket_key]))))

            shifted_demand: dict[str, int] = {
                "1": base_future[0] + backlog_m,
            }
            for tau in range(2, t_max + 1):
                shifted_demand[str(tau)] = base_future[tau - 1]

            next_items[sku_id] = {
                "layer_proc_time_l": inbound_item.layer_proc_time_l,
                "max_pallets_per_bucket_k": inbound_item.max_pallets_per_bucket_k,
                "cases_per_pallet_cpp": inbound_item.cases_per_pallet_cpp,
                "cases_per_layer_cpl": inbound_item.cases_per_layer_cpl,
                "initial_inventory_i0": i0_new,
                "pio_demand_o": shifted_demand,
            }

        raw_next = {
            "run_metadata": {
                **inbound_model.run_metadata.model_dump(),
                "run_id": resolved_run_id,
            },
            "horizon": inbound_model.horizon.model_dump(),
            "warehouse_config": inbound_model.warehouse_config.model_dump(),
            "policy": inbound_model.policy.model_dump(),
            "items": next_items,
        }
        return enrich_inbound_payload(raw_next)

    def _build_step_trajectory(
        self,
        inbound_model: InboundPayload,
        outbound_model: OutboundPayload,
        execution_buckets: int,
        step_index: int,
    ) -> tuple[
        list[ExecutedBucketRecord],
        dict[str, int],
        dict[str, int],
        dict[str, float],
    ]:
        """Build ExecutedBucketRecord trajectory and ending SKU state for buckets 1..M."""
        running_cn: dict[str, int] = {sku_id: 0 for sku_id in inbound_model.items}
        step_records: list[ExecutedBucketRecord] = []
        run_id = inbound_model.run_metadata.run_id

        z_series = outbound_model.station_schedule.active_stations_z
        theta1_series = outbound_model.reserve_utilization.normal_utilization_theta1
        theta2_series = outbound_model.reserve_utilization.excess_utilization_theta2

        for t in range(1, execution_buckets + 1):
            bucket_key = str(t)
            item_states: dict[str, ExecutedItemBucketState] = {}
            total_inv = 0.0
            total_backlog = 0.0
            total_replenished = 0
            total_pallets = 0
            total_partial = 0

            for sku_id, inbound_item in inbound_model.items.items():
                sched = outbound_model.item_schedules[sku_id]
                n_t = int(sched.completed_layers_n[bucket_key])
                running_cn[sku_id] += n_t
                cw_t = float(sched.cumulative_workload_cw[bucket_key])
                carried_wip = round(max(0.0, cw_t - float(running_cn[sku_id])), 12)

                demand_o = int(inbound_item.pio_demand_o[bucket_key])
                n_part = int(sched.partial_pallet_layers_n_part[bucket_key])
                p_full = int(sched.full_pallets_p_full[bucket_key])
                p_part = int(sched.partial_pallets_p_part[bucket_key])
                pallets_retrieved = int(sched.total_pallets_retrieved[bucket_key])
                r_t = int(sched.replenished_cases_r[bucket_key])
                w_t = float(sched.effective_workload_w[bucket_key])
                i_t = float(sched.on_hand_inventory_i[bucket_key])
                delta_t = float(sched.backlog_delta[bucket_key])
                ns_t = float(sched.net_stock_ns[bucket_key])

                item_states[sku_id] = ExecutedItemBucketState(
                    item_id=sku_id,
                    demand_o=demand_o,
                    completed_layers_n=n_t,
                    partial_pallet_layers_n_part=n_part,
                    full_pallets_p_full=p_full,
                    partial_pallets_p_part=p_part,
                    total_pallets_retrieved=pallets_retrieved,
                    replenished_cases_r=r_t,
                    effective_workload_w=w_t,
                    carried_wip_layers=carried_wip,
                    on_hand_inventory_i=i_t,
                    backlog_delta=delta_t,
                    net_stock_ns=ns_t,
                )

                total_inv += i_t
                total_backlog += delta_t
                total_replenished += r_t
                total_pallets += pallets_retrieved
                total_partial += p_part

            step_records.append(
                ExecutedBucketRecord(
                    global_bucket=self._global_bucket_offset + t,
                    local_bucket=t,
                    step_index=step_index,
                    run_id=run_id,
                    active_stations_z=int(z_series[bucket_key]),
                    normal_utilization_theta1=float(theta1_series[bucket_key]),
                    excess_utilization_theta2=float(theta2_series[bucket_key]),
                    total_on_hand_inventory=total_inv,
                    total_backlog=total_backlog,
                    total_replenished_cases=total_replenished,
                    total_pallets_retrieved=total_pallets,
                    total_partial_pallets=total_partial,
                    item_states=item_states,
                )
            )

        last_states = step_records[-1].item_states
        end_inventory = {
            sku_id: max(0, int(round(state.on_hand_inventory_i)))
            for sku_id, state in last_states.items()
        }
        end_backlog = {
            sku_id: max(0, int(round(state.backlog_delta)))
            for sku_id, state in last_states.items()
        }
        end_wip = {
            sku_id: state.carried_wip_layers
            for sku_id, state in last_states.items()
        }
        return step_records, end_inventory, end_backlog, end_wip

    def _compute_updated_kpis(
        self,
        step_records: list[ExecutedBucketRecord],
        executed_objective: ObjectiveBreakdown,
        end_inventory: dict[str, int],
        end_backlog: dict[str, int],
        end_wip: dict[str, float],
    ) -> CumulativeSimulationKPIs:
        """Compute updated cumulative KPIs from previous accumulators and new records."""
        prev = self._kpis
        step_z_values = [rec.active_stations_z for rec in step_records]
        step_min_z = min(step_z_values)
        step_max_z = max(step_z_values)

        min_z = (
            step_min_z
            if prev.min_active_stations_executed is None
            else min(prev.min_active_stations_executed, step_min_z)
        )
        max_z = (
            step_max_z
            if prev.max_active_stations_executed is None
            else max(prev.max_active_stations_executed, step_max_z)
        )

        peak_reserve = max(
            prev.peak_reserve_utilization,
            *(
                rec.normal_utilization_theta1 + rec.excess_utilization_theta2
                for rec in step_records
            ),
        )
        peak_excess = max(
            prev.peak_excess_utilization_theta2,
            *(rec.excess_utilization_theta2 for rec in step_records),
        )

        step_demand = 0
        step_completed_layers = 0
        step_full_pallets = 0
        step_workload = 0.0
        for rec in step_records:
            for item_state in rec.item_states.values():
                step_demand += item_state.demand_o
                step_completed_layers += item_state.completed_layers_n
                step_full_pallets += item_state.full_pallets_p_full
                step_workload += item_state.effective_workload_w

        return CumulativeSimulationKPIs(
            executed_buckets=prev.executed_buckets + len(step_records),
            total_demand_o=prev.total_demand_o + step_demand,
            total_replenished_cases=(
                prev.total_replenished_cases
                + sum(rec.total_replenished_cases for rec in step_records)
            ),
            total_completed_layers=prev.total_completed_layers + step_completed_layers,
            total_pallets_retrieved=(
                prev.total_pallets_retrieved
                + sum(rec.total_pallets_retrieved for rec in step_records)
            ),
            total_full_pallets=prev.total_full_pallets + step_full_pallets,
            total_partial_pallets=(
                prev.total_partial_pallets
                + sum(rec.total_partial_pallets for rec in step_records)
            ),
            total_effective_workload=prev.total_effective_workload + step_workload,
            total_station_buckets_z=(
                prev.total_station_buckets_z
                + sum(rec.active_stations_z for rec in step_records)
            ),
            min_active_stations_executed=min_z,
            max_active_stations_executed=max_z,
            peak_reserve_utilization=peak_reserve,
            peak_excess_utilization_theta2=peak_excess,
            total_normal_utilization_theta1=(
                prev.total_normal_utilization_theta1
                + sum(rec.normal_utilization_theta1 for rec in step_records)
            ),
            total_excess_utilization_theta2=(
                prev.total_excess_utilization_theta2
                + sum(rec.excess_utilization_theta2 for rec in step_records)
            ),
            total_backlog_case_buckets=(
                prev.total_backlog_case_buckets
                + sum(rec.total_backlog for rec in step_records)
            ),
            final_on_hand_inventory=dict(end_inventory),
            final_backlog=dict(end_backlog),
            final_carried_wip_layers=dict(end_wip),
            total_executed_objective_j=(
                prev.total_executed_objective_j + executed_objective.computed_objective_j
            ),
        )

    def _execute_prefix(
        self,
        inbound: InboundPayload | Mapping[str, Any],
        outbound: OutboundPayload | Mapping[str, Any],
        *,
        execution_buckets: int | None,
        enforce_objective_match: bool,
        objective_tolerance: float,
        validate_state_continuity: bool,
        build_next_inbound: bool,
        future_demand: Mapping[str, Any] | None = None,
        next_run_id: str | None = None,
        zero_pad_future_demand: bool = False,
    ) -> RollingStepResult:
        """Validate, build trajectory/next-inbound snapshot, and commit state atomically."""
        inbound_model = _coerce_inbound_payload(inbound)
        outbound_model = _coerce_outbound_payload(outbound)

        t_max = inbound_model.horizon.t_max
        m_buckets = (
            t_max
            if execution_buckets is None
            else _validate_execution_buckets(execution_buckets, t_max)
        )

        if self._step_count > 0 and validate_state_continuity:
            self._validate_continuity(inbound_model)

        verification = verify_outbound_schedule(
            inbound_model,
            outbound_model,
            enforce_objective_match=enforce_objective_match,
            objective_tolerance=objective_tolerance,
            float_tol=self._float_tol,
        )
        if not verification.is_valid:
            raise ScheduleVerificationError(verification)

        executed_objective = evaluate_objective_j(
            inbound_model,
            outbound_model,
            bucket_limit=m_buckets,
            objective_tolerance=objective_tolerance,
        )

        next_inbound: InboundPayload | None = None
        if build_next_inbound:
            next_inbound = self._build_next_inbound(
                inbound_model=inbound_model,
                outbound_model=outbound_model,
                execution_buckets=m_buckets,
                future_demand=future_demand,
                next_run_id=next_run_id,
                zero_pad_future_demand=zero_pad_future_demand,
            )

        step_index = self._step_count + 1
        step_records, end_inventory, end_backlog, end_wip = self._build_step_trajectory(
            inbound_model=inbound_model,
            outbound_model=outbound_model,
            execution_buckets=m_buckets,
            step_index=step_index,
        )
        updated_kpis = self._compute_updated_kpis(
            step_records=step_records,
            executed_objective=executed_objective,
            end_inventory=end_inventory,
            end_backlog=end_backlog,
            end_wip=end_wip,
        )

        # Atomic state commit after all validation, objective, and carry-over steps succeed.
        if self._step_count == 0:
            self._base_run_id = inbound_model.run_metadata.run_id
        self._step_count = step_index
        self._global_bucket_offset += m_buckets
        self._current_inventory = end_inventory
        self._carried_backlog = end_backlog
        self._carried_wip_layers = end_wip
        self._kpis = updated_kpis
        self._history.extend(step_records)

        committed_state = self.state
        step_result = RollingStepResult(
            step_index=step_index,
            execution_buckets=m_buckets,
            verification=verification,
            planned_objective=verification.objective,
            executed_objective=executed_objective,
            executed_trajectory=[record.model_copy(deep=True) for record in step_records],
            next_inbound=next_inbound.model_copy(deep=True) if next_inbound is not None else None,
            state=committed_state,
        )
        self._step_results.append(step_result)
        return step_result.model_copy(deep=True)

    def execute_single_shot(
        self,
        inbound: InboundPayload | Mapping[str, Any],
        outbound: OutboundPayload | Mapping[str, Any],
        *,
        enforce_objective_match: bool = False,
        objective_tolerance: float = DEFAULT_OBJECTIVE_TOL,
    ) -> SingleShotResult:
        """Verify and execute a complete 1..T_max single-shot schedule on a clean simulator."""
        if self._step_count > 0:
            raise RuntimeError(
                "execute_single_shot requires a fresh or reset() simulator "
                f"(current step_count={self._step_count}); call reset() first"
            )

        step_result = self._execute_prefix(
            inbound,
            outbound,
            execution_buckets=None,
            enforce_objective_match=enforce_objective_match,
            objective_tolerance=objective_tolerance,
            validate_state_continuity=True,
            build_next_inbound=False,
        )
        return SingleShotResult(
            verification=step_result.verification,
            objective=step_result.executed_objective,
            trajectory=step_result.executed_trajectory,
            kpis=step_result.state.kpis,
            final_state=step_result.state,
        )

    def apply_schedule(
        self,
        inbound: InboundPayload | Mapping[str, Any],
        outbound: OutboundPayload | Mapping[str, Any],
        *,
        execution_buckets: int | None = None,
        enforce_objective_match: bool = False,
        objective_tolerance: float = DEFAULT_OBJECTIVE_TOL,
        validate_state_continuity: bool = True,
    ) -> SingleShotResult:
        """Verify and apply buckets 1..M (default T_max), advancing simulator state."""
        step_result = self._execute_prefix(
            inbound,
            outbound,
            execution_buckets=execution_buckets,
            enforce_objective_match=enforce_objective_match,
            objective_tolerance=objective_tolerance,
            validate_state_continuity=validate_state_continuity,
            build_next_inbound=False,
        )
        return SingleShotResult(
            verification=step_result.verification,
            objective=step_result.executed_objective,
            trajectory=step_result.executed_trajectory,
            kpis=step_result.state.kpis,
            final_state=step_result.state,
        )

    def step_rolling_horizon(
        self,
        inbound: InboundPayload | Mapping[str, Any],
        outbound: OutboundPayload | Mapping[str, Any],
        *,
        execution_buckets: int,
        future_demand: Mapping[str, Sequence[int] | Mapping[str, int]] | None = None,
        next_run_id: str | None = None,
        enforce_objective_match: bool = False,
        objective_tolerance: float = DEFAULT_OBJECTIVE_TOL,
        zero_pad_future_demand: bool = False,
        validate_state_continuity: bool = True,
    ) -> RollingStepResult:
        """Verify and execute M <= T_max buckets and build the next t=0 InboundPayload."""
        inbound_model = _coerce_inbound_payload(inbound)
        t_max = inbound_model.horizon.t_max
        m_buckets = _validate_execution_buckets(execution_buckets, t_max)

        if m_buckets < t_max and future_demand is None and not zero_pad_future_demand:
            raise ValueError(
                f"future_demand is required when execution_buckets ({m_buckets}) < "
                f"t_max ({t_max}) unless zero_pad_future_demand=True"
            )

        build_next = (
            m_buckets < t_max
            or future_demand is not None
            or zero_pad_future_demand
        )
        return self._execute_prefix(
            inbound_model,
            outbound,
            execution_buckets=m_buckets,
            enforce_objective_match=enforce_objective_match,
            objective_tolerance=objective_tolerance,
            validate_state_continuity=validate_state_continuity,
            build_next_inbound=build_next,
            future_demand=future_demand,
            next_run_id=next_run_id,
            zero_pad_future_demand=zero_pad_future_demand,
        )

    def advance_state(
        self,
        inbound: InboundPayload | Mapping[str, Any],
        outbound: OutboundPayload | Mapping[str, Any],
        *,
        execution_buckets: int,
        future_demand: Mapping[str, Sequence[int] | Mapping[str, int]] | None = None,
        next_run_id: str | None = None,
        enforce_objective_match: bool = False,
        objective_tolerance: float = DEFAULT_OBJECTIVE_TOL,
        zero_pad_future_demand: bool = False,
        validate_state_continuity: bool = True,
    ) -> RollingStepResult:
        """Alias forwarding directly to :meth:`step_rolling_horizon`."""
        return self.step_rolling_horizon(
            inbound,
            outbound,
            execution_buckets=execution_buckets,
            future_demand=future_demand,
            next_run_id=next_run_id,
            enforce_objective_match=enforce_objective_match,
            objective_tolerance=objective_tolerance,
            zero_pad_future_demand=zero_pad_future_demand,
            validate_state_continuity=validate_state_continuity,
        )
