"""Section 3 single-pass outbound schedule constraint verifier and Objective J evaluator."""

from __future__ import annotations

import math
from collections.abc import Mapping
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from simplified_warehouse_sim.schemas import InboundPayload, OutboundPayload
from simplified_warehouse_sim.validation import (
    PreFlightValidationResult,
    validate_inbound_preflight,
)

CONSTRAINT_FLOAT_TOL: float = 1e-6
DEFAULT_OBJECTIVE_TOL: float = 1e-4

__all__ = [
    "CONSTRAINT_FLOAT_TOL",
    "DEFAULT_OBJECTIVE_TOL",
    "OutboundErrorCode",
    "OutboundVerificationViolation",
    "ObjectiveBreakdown",
    "OutboundVerificationResult",
    "evaluate_objective_j",
]


class _VerifierModel(BaseModel):
    """Base Pydantic model for outbound verification and objective diagnostics."""

    model_config = ConfigDict(extra="forbid")


class OutboundErrorCode(str, Enum):
    """Canonical Section 3 outbound schedule verification error codes."""

    ERR_PREFLIGHT_INVALID = "ERR_PREFLIGHT_INVALID"
    ERR_RUN_ID_MISMATCH = "ERR_RUN_ID_MISMATCH"
    ERR_ITEM_SET_MISMATCH = "ERR_ITEM_SET_MISMATCH"
    ERR_HORIZON_MISMATCH = "ERR_HORIZON_MISMATCH"
    ERR_STATION_BOUNDS = "ERR_STATION_BOUNDS"
    ERR_STATION_SPREAD = "ERR_STATION_SPREAD"
    ERR_STATION_CAPACITY = "ERR_STATION_CAPACITY"
    ERR_HIGH_BAY_RETRIEVAL_LIMIT = "ERR_HIGH_BAY_RETRIEVAL_LIMIT"
    ERR_PALLET_LAYER_COUPLING = "ERR_PALLET_LAYER_COUPLING"
    ERR_REPLENISHMENT_CONSISTENCY = "ERR_REPLENISHMENT_CONSISTENCY"
    ERR_WORK_SPLITTING = "ERR_WORK_SPLITTING"
    ERR_INVENTORY_BALANCE = "ERR_INVENTORY_BALANCE"
    ERR_STRICT_DEADLINE_VIOLATED = "ERR_STRICT_DEADLINE_VIOLATED"
    ERR_RESERVE_UTILIZATION = "ERR_RESERVE_UTILIZATION"
    ERR_OBJECTIVE_MISMATCH = "ERR_OBJECTIVE_MISMATCH"


class OutboundVerificationViolation(_VerifierModel):
    """Single outbound schedule constraint or metadata violation."""

    code: OutboundErrorCode
    message: str
    item_id: str | None = None
    bucket: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class ObjectiveBreakdown(_VerifierModel):
    """Unweighted and weighted Objective J breakdown plus reported comparison (ADR-V4-07)."""

    total_theta1: float
    total_theta2: float
    raw_storage_penalty: float
    raw_backlog: float
    raw_active_stations: int
    raw_partial_pallets: int
    weighted_storage_cost: float
    weighted_backlog_cost: float
    weighted_station_cost: float
    weighted_partial_pallet_cost: float
    computed_objective_j: float
    reported_objective_j: float
    objective_diff: float
    signed_objective_diff: float
    objective_tolerance: float
    objective_matches: bool


class OutboundVerificationResult(_VerifierModel):
    """Aggregate Section 3 single-pass outbound schedule verification result."""

    is_valid: bool
    errors: list[OutboundVerificationViolation] = Field(default_factory=list)
    preflight_result: PreFlightValidationResult
    objective: ObjectiveBreakdown
    enforce_objective_match: bool = False

    @property
    def error_codes(self) -> list[OutboundErrorCode]:
        """Return ordered unique canonical error codes present in ``errors``."""
        seen: set[OutboundErrorCode] = set()
        ordered: list[OutboundErrorCode] = []
        for violation in self.errors:
            if violation.code not in seen:
                seen.add(violation.code)
                ordered.append(violation.code)
        return ordered


def _coerce_inbound(inbound: InboundPayload | Mapping[str, Any]) -> InboundPayload:
    """Validate raw mapping via InboundPayload (ADR-V4-04) or return existing model."""
    return (
        inbound
        if isinstance(inbound, InboundPayload)
        else InboundPayload.model_validate(inbound)
    )


def _coerce_outbound(outbound: OutboundPayload | Mapping[str, Any]) -> OutboundPayload:
    """Validate raw mapping via OutboundPayload (ADR-V4-04) or return existing model."""
    return (
        outbound
        if isinstance(outbound, OutboundPayload)
        else OutboundPayload.model_validate(outbound)
    )


def _validate_non_negative_tolerance(value: Any, name: str) -> float:
    """Ensure ``value`` is a finite non-boolean numeric tolerance >= 0.0."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number >= 0.0, got {value!r}")
    result = float(value)
    if not math.isfinite(result) or result < 0.0:
        raise ValueError(f"{name} must be finite and >= 0.0, got {value!r}")
    return result


def _validate_bucket_limit(bucket_limit: int | None, t_max: int) -> int:
    """Validate optional prefix ``bucket_limit`` within ``1..t_max``."""
    if bucket_limit is None:
        return t_max
    if isinstance(bucket_limit, bool) or not isinstance(bucket_limit, int):
        raise ValueError(
            f"bucket_limit must be a non-boolean integer, got {type(bucket_limit).__name__}"
        )
    if not (1 <= bucket_limit <= t_max):
        raise ValueError(
            f"bucket_limit must lie in [1, {t_max}], got {bucket_limit}"
        )
    return bucket_limit


def evaluate_objective_j(
    inbound: InboundPayload | Mapping[str, Any],
    outbound: OutboundPayload | Mapping[str, Any],
    *,
    bucket_limit: int | None = None,
    objective_tolerance: float = DEFAULT_OBJECTIVE_TOL,
) -> ObjectiveBreakdown:
    """Compute exact unnormalized weighted Objective Function J (ADR-V4-07).

    Evaluates:
        J = w1 * sum_t(alpha1 * theta1_t + alpha2 * theta2_t)
          + w2 * sum_{i,t}(Delta_{i,t})
          + w3 * sum_t(Z_t)
          + w4 * sum_{i,t}(P_{i,t}^{part})

    When ``bucket_limit`` is supplied, sums over the prefix ``1..bucket_limit`` to support
    rolling-horizon realized objective accounting without duplicating objective math.
    Does not reject non-matching ``objective_value_j``; comparison policy is enforced by
    ``verify_outbound_schedule``.
    """
    inbound_model = _coerce_inbound(inbound)
    outbound_model = _coerce_outbound(outbound)
    tol = _validate_non_negative_tolerance(objective_tolerance, "objective_tolerance")
    eval_t_max = _validate_bucket_limit(bucket_limit, outbound_model.t_max)

    policy = inbound_model.policy
    w1, w2, w3, w4 = policy.objective_weights
    alpha_1 = policy.alpha_1_normal_penalty
    alpha_2 = policy.alpha_2_safety_penalty

    theta1_series = outbound_model.reserve_utilization.normal_utilization_theta1
    theta2_series = outbound_model.reserve_utilization.excess_utilization_theta2
    z_series = outbound_model.station_schedule.active_stations_z
    schedules = outbound_model.item_schedules.values()

    total_theta1 = 0.0
    total_theta2 = 0.0
    raw_active_stations = 0
    raw_backlog = 0.0
    raw_partial_pallets = 0

    for t in range(1, eval_t_max + 1):
        bucket = str(t)
        total_theta1 += float(theta1_series[bucket])
        total_theta2 += float(theta2_series[bucket])
        raw_active_stations += int(z_series[bucket])
        for sched in schedules:
            raw_backlog += float(sched.backlog_delta[bucket])
            raw_partial_pallets += int(sched.partial_pallets_p_part[bucket])

    raw_storage_penalty = alpha_1 * total_theta1 + alpha_2 * total_theta2
    weighted_storage_cost = w1 * raw_storage_penalty
    weighted_backlog_cost = w2 * raw_backlog
    weighted_station_cost = w3 * float(raw_active_stations)
    weighted_partial_pallet_cost = w4 * float(raw_partial_pallets)

    computed_objective_j = (
        weighted_storage_cost
        + weighted_backlog_cost
        + weighted_station_cost
        + weighted_partial_pallet_cost
    )
    reported_objective_j = float(outbound_model.run_metadata.objective_value_j)
    signed_objective_diff = computed_objective_j - reported_objective_j
    objective_diff = abs(signed_objective_diff)

    return ObjectiveBreakdown(
        total_theta1=total_theta1,
        total_theta2=total_theta2,
        raw_storage_penalty=raw_storage_penalty,
        raw_backlog=raw_backlog,
        raw_active_stations=raw_active_stations,
        raw_partial_pallets=raw_partial_pallets,
        weighted_storage_cost=weighted_storage_cost,
        weighted_backlog_cost=weighted_backlog_cost,
        weighted_station_cost=weighted_station_cost,
        weighted_partial_pallet_cost=weighted_partial_pallet_cost,
        computed_objective_j=computed_objective_j,
        reported_objective_j=reported_objective_j,
        objective_diff=objective_diff,
        signed_objective_diff=signed_objective_diff,
        objective_tolerance=tol,
        objective_matches=(objective_diff <= tol),
    )
