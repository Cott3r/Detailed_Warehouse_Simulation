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
    "verify_outbound_schedule",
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


def _check_preflight(
    inbound_model: InboundPayload,
    preflight_result: PreFlightValidationResult | None,
    errors: list[OutboundVerificationViolation],
) -> PreFlightValidationResult:
    """Validate inbound pre-flight constraints (or consume caller-supplied result)."""
    pf_result = (
        validate_inbound_preflight(inbound_model)
        if preflight_result is None
        else preflight_result
    )
    if not pf_result.is_valid:
        codes = [code.value for code in pf_result.error_codes]
        code_summary = ", ".join(codes) if codes else "unknown"
        errors.append(
            OutboundVerificationViolation(
                code=OutboundErrorCode.ERR_PREFLIGHT_INVALID,
                message=(
                    f"Inbound payload failed Section 4 pre-flight validation ({code_summary})."
                ),
                details={
                    "preflight_error_codes": codes,
                    "preflight_error_count": len(pf_result.errors),
                    "preflight_messages": [v.message for v in pf_result.errors],
                },
            )
        )
    return pf_result


def _check_alignment(
    inbound_model: InboundPayload,
    outbound_model: OutboundPayload,
    errors: list[OutboundVerificationViolation],
) -> tuple[list[str], int]:
    """Verify run_id, item set, and horizon alignment; return (common_items, common_t_max)."""
    inbound_run_id = inbound_model.run_metadata.run_id
    outbound_run_id = outbound_model.run_metadata.run_id
    if outbound_run_id != inbound_run_id:
        errors.append(
            OutboundVerificationViolation(
                code=OutboundErrorCode.ERR_RUN_ID_MISMATCH,
                message=(
                    f"Run ID mismatch: outbound run_id '{outbound_run_id}' "
                    f"!= inbound run_id '{inbound_run_id}'."
                ),
                details={
                    "inbound_run_id": inbound_run_id,
                    "outbound_run_id": outbound_run_id,
                },
            )
        )

    inbound_keys = set(inbound_model.items.keys())
    outbound_keys = set(outbound_model.item_schedules.keys())
    if outbound_keys != inbound_keys:
        missing_items = sorted(inbound_keys - outbound_keys)
        unexpected_items = sorted(outbound_keys - inbound_keys)
        errors.append(
            OutboundVerificationViolation(
                code=OutboundErrorCode.ERR_ITEM_SET_MISMATCH,
                message=(
                    f"Item set mismatch between inbound and outbound schedules: "
                    f"missing={missing_items}, unexpected={unexpected_items}."
                ),
                details={
                    "missing_items": missing_items,
                    "unexpected_items": unexpected_items,
                },
            )
        )

    common_items = [
        item_id
        for item_id in inbound_model.items
        if item_id in outbound_model.item_schedules
    ]

    inbound_t_max = inbound_model.horizon.t_max
    outbound_t_max = outbound_model.t_max
    if outbound_t_max != inbound_t_max:
        errors.append(
            OutboundVerificationViolation(
                code=OutboundErrorCode.ERR_HORIZON_MISMATCH,
                message=(
                    f"Horizon mismatch: outbound t_max={outbound_t_max} "
                    f"!= inbound t_max={inbound_t_max}."
                ),
                details={
                    "inbound_t_max": inbound_t_max,
                    "outbound_t_max": outbound_t_max,
                },
            )
        )

    return common_items, min(inbound_t_max, outbound_t_max)


def _check_station_control(
    inbound_model: InboundPayload,
    outbound_model: OutboundPayload,
    errors: list[OutboundVerificationViolation],
) -> None:
    """Section 3.1: station count bounds [0, A], min/max consistency, and spread <= Z_delta."""
    max_stations_a = inbound_model.warehouse_config.max_stations_a
    z_delta = inbound_model.warehouse_config.max_station_spread_z_delta
    station_sched = outbound_model.station_schedule
    z_series = station_sched.active_stations_z

    z_values: list[int] = []
    for t in range(1, outbound_model.t_max + 1):
        bucket = str(t)
        z_t = z_series[bucket]
        z_values.append(z_t)
        if not (0 <= z_t <= max_stations_a):
            errors.append(
                OutboundVerificationViolation(
                    code=OutboundErrorCode.ERR_STATION_BOUNDS,
                    bucket=bucket,
                    message=(
                        f"Active stations Z_{t}={z_t} at bucket '{bucket}' "
                        f"lies outside [0, {max_stations_a}]."
                    ),
                    details={
                        "active_stations_z": z_t,
                        "max_stations_a": max_stations_a,
                    },
                )
            )

    if not z_values:
        return

    actual_min = min(z_values)
    actual_max = max(z_values)
    reported_min = station_sched.min_active_stations
    reported_max = station_sched.max_active_stations

    if reported_min != actual_min:
        errors.append(
            OutboundVerificationViolation(
                code=OutboundErrorCode.ERR_STATION_BOUNDS,
                message=(
                    f"station_schedule.min_active_stations ({reported_min}) "
                    f"does not match min(Z_t) ({actual_min})."
                ),
                details={
                    "reported_min_active_stations": reported_min,
                    "actual_min_active_stations": actual_min,
                },
            )
        )

    if reported_max != actual_max:
        errors.append(
            OutboundVerificationViolation(
                code=OutboundErrorCode.ERR_STATION_BOUNDS,
                message=(
                    f"station_schedule.max_active_stations ({reported_max}) "
                    f"does not match max(Z_t) ({actual_max})."
                ),
                details={
                    "reported_max_active_stations": reported_max,
                    "actual_max_active_stations": actual_max,
                },
            )
        )

    reported_spread = reported_max - reported_min
    actual_spread = actual_max - actual_min
    if reported_spread > z_delta or actual_spread > z_delta:
        errors.append(
            OutboundVerificationViolation(
                code=OutboundErrorCode.ERR_STATION_SPREAD,
                message=(
                    f"Station spread exceeds max_station_spread_z_delta ({z_delta}): "
                    f"reported_spread={reported_spread}, actual_spread={actual_spread}."
                ),
                details={
                    "reported_spread": reported_spread,
                    "actual_spread": actual_spread,
                    "max_station_spread_z_delta": z_delta,
                    "min_active_stations": reported_min,
                    "max_active_stations": reported_max,
                    "actual_min_active_stations": actual_min,
                    "actual_max_active_stations": actual_max,
                },
            )
        )


def _check_station_capacity(
    inbound_model: InboundPayload,
    outbound_model: OutboundPayload,
    common_items: list[str],
    common_t_max: int,
    float_tol: float,
    errors: list[OutboundVerificationViolation],
) -> None:
    """ADR-V4-08: sum_i L_i * W_{i,t} <= T_bucket * Z_t across common buckets."""
    t_bucket = float(inbound_model.horizon.t_bucket_duration)
    z_series = outbound_model.station_schedule.active_stations_z
    for t in range(1, common_t_max + 1):
        bucket = str(t)
        z_t = z_series[bucket]
        used_time = sum(
            float(inbound_model.items[item_id].layer_proc_time_l)
            * float(outbound_model.item_schedules[item_id].effective_workload_w[bucket])
            for item_id in common_items
        )
        cap_time = t_bucket * float(z_t)
        if used_time > cap_time + float_tol:
            errors.append(
                OutboundVerificationViolation(
                    code=OutboundErrorCode.ERR_STATION_CAPACITY,
                    bucket=bucket,
                    message=(
                        f"Station layer-time capacity exceeded at bucket '{bucket}': "
                        f"used_time={used_time} > cap_time={cap_time} (+ tol {float_tol})."
                    ),
                    details={
                        "used_time": used_time,
                        "capacity_time": cap_time,
                        "excess_time": used_time - cap_time,
                        "active_stations_z": z_t,
                        "t_bucket_duration": t_bucket,
                        "float_tol": float_tol,
                    },
                )
            )


def _check_single_item_schedule(
    item_id: str,
    inbound_model: InboundPayload,
    outbound_model: OutboundPayload,
    pf_result: PreFlightValidationResult,
    common_t_max: int,
    float_tol: float,
    errors: list[OutboundVerificationViolation],
) -> None:
    """Verify High Bay, pallet-layer, replenishment, work-splitting, balance, and deadline rules."""
    item = inbound_model.items[item_id]
    sched = outbound_model.item_schedules[item_id]

    cpp = item.cases_per_pallet_cpp
    cpl = item.cases_per_layer_cpl
    lpp = item.layers_per_pallet_lpp
    lpp_valid = cpl > 0 and (cpp % cpl == 0) and lpp == (cpp // cpl) and lpp >= 1
    is_lpp_one = (lpp == 1) or (item_id in pf_result.partial_pallet_zero_fixing)
    check_horizon_closure = outbound_model.t_max == inbound_model.horizon.t_max
    strict_deadline = inbound_model.policy.strict_deadline_mode

    running_cr = 0
    running_cw = 0.0
    running_cn = 0

    for t in range(1, common_t_max + 1):
        bucket = str(t)

        # 1. High Bay retrieval limit (Section 3.2)
        p_full = sched.full_pallets_p_full[bucket]
        p_part = sched.partial_pallets_p_part[bucket]
        total_pallets = sched.total_pallets_retrieved[bucket]
        k_limit = item.max_pallets_per_bucket_k
        hb_reasons: list[str] = []
        if p_full < 0:
            hb_reasons.append(f"full_pallets_p_full ({p_full}) < 0")
        if p_part < 0:
            hb_reasons.append(f"partial_pallets_p_part ({p_part}) < 0")
        if total_pallets != p_full + p_part:
            hb_reasons.append(
                f"total_pallets_retrieved ({total_pallets}) != P_full + P_part ({p_full + p_part})"
            )
        if total_pallets > k_limit or (p_full + p_part) > k_limit:
            hb_reasons.append(
                f"pallets retrieved (total={total_pallets}, sum={p_full + p_part}) > K_i ({k_limit})"
            )
        if hb_reasons:
            errors.append(
                OutboundVerificationViolation(
                    code=OutboundErrorCode.ERR_HIGH_BAY_RETRIEVAL_LIMIT,
                    item_id=item_id,
                    bucket=bucket,
                    message=(
                        f"High Bay retrieval violation for '{item_id}' at bucket '{bucket}': "
                        + "; ".join(hb_reasons)
                    ),
                    details={
                        "full_pallets_p_full": p_full,
                        "partial_pallets_p_part": p_part,
                        "total_pallets_retrieved": total_pallets,
                        "max_pallets_per_bucket_k": k_limit,
                        "reasons": hb_reasons,
                    },
                )
            )

        # 2. Pallet-layer coupling & LPP_i == 1 partial-pallet zero-fixing (Sections 3.2-3.3, 4.1)
        n_t = sched.completed_layers_n[bucket]
        n_part = sched.partial_pallet_layers_n_part[bucket]
        if lpp_valid:
            plc_reasons: list[str] = []
            if n_t < 0:
                plc_reasons.append(f"completed_layers_n ({n_t}) < 0")
            if is_lpp_one and (p_part != 0 or n_part != 0):
                plc_reasons.append(
                    f"LPP_i == 1 requires P_part == 0 and N_part == 0 (got P_part={p_part}, N_part={n_part})"
                )
            max_n_part = (lpp - 1) * p_part
            if n_part < 0 or n_part > max_n_part:
                plc_reasons.append(
                    f"N_part ({n_part}) outside [0, (LPP_i - 1) * P_part = {max_n_part}]"
                )
            expected_n = lpp * p_full + n_part
            if n_t != expected_n:
                plc_reasons.append(
                    f"completed_layers_n ({n_t}) != LPP_i * P_full + N_part ({expected_n})"
                )
            if plc_reasons:
                errors.append(
                    OutboundVerificationViolation(
                        code=OutboundErrorCode.ERR_PALLET_LAYER_COUPLING,
                        item_id=item_id,
                        bucket=bucket,
                        message=(
                            f"Pallet-layer coupling violation for '{item_id}' at bucket '{bucket}': "
                            + "; ".join(plc_reasons)
                        ),
                        details={
                            "layers_per_pallet_lpp": lpp,
                            "is_lpp_one": is_lpp_one,
                            "full_pallets_p_full": p_full,
                            "partial_pallets_p_part": p_part,
                            "partial_pallet_layers_n_part": n_part,
                            "completed_layers_n": n_t,
                            "expected_completed_layers_n": expected_n,
                            "reasons": plc_reasons,
                        },
                    )
                )

        # 3. Case replenishment consistency (Section 3.3)
        r_t = sched.replenished_cases_r[bucket]
        cr_t = sched.cumulative_cases_cr[bucket]
        running_cr += r_t
        expected_r = cpl * n_t
        rep_reasons: list[str] = []
        if r_t < 0:
            rep_reasons.append(f"replenished_cases_r ({r_t}) < 0")
        if r_t != expected_r:
            rep_reasons.append(
                f"replenished_cases_r ({r_t}) != CPL_i * N_{{i,t}} ({expected_r})"
            )
        if cr_t != running_cr:
            rep_reasons.append(
                f"cumulative_cases_cr ({cr_t}) != cumulative sum ({running_cr})"
            )
        if rep_reasons:
            errors.append(
                OutboundVerificationViolation(
                    code=OutboundErrorCode.ERR_REPLENISHMENT_CONSISTENCY,
                    item_id=item_id,
                    bucket=bucket,
                    message=(
                        f"Replenishment consistency violation for '{item_id}' at bucket '{bucket}': "
                        + "; ".join(rep_reasons)
                    ),
                    details={
                        "cases_per_layer_cpl": cpl,
                        "completed_layers_n": n_t,
                        "replenished_cases_r": r_t,
                        "expected_replenished_cases_r": expected_r,
                        "cumulative_cases_cr": cr_t,
                        "expected_cumulative_cases_cr": running_cr,
                        "reasons": rep_reasons,
                    },
                )
            )

        # 4. Inter-bucket work-splitting & horizon-end closure (ADR-V4-08)
        w_t = float(sched.effective_workload_w[bucket])
        cw_t = float(sched.cumulative_workload_cw[bucket])
        running_cn += n_t
        running_cw += w_t
        ws_reasons: list[str] = []
        if w_t < -float_tol:
            ws_reasons.append(f"effective_workload_w ({w_t}) < -tol ({-float_tol})")
        if abs(cw_t - running_cw) > float_tol:
            ws_reasons.append(
                f"cumulative_workload_cw ({cw_t}) != cumulative sum ({running_cw})"
            )
        if cw_t < float(running_cn) - float_tol:
            ws_reasons.append(
                f"cumulative_workload_cw ({cw_t}) < cumulative completed layers CN ({running_cn}) - tol"
            )
        if cw_t >= float(running_cn) + 1.0 - float_tol:
            ws_reasons.append(
                f"cumulative_workload_cw ({cw_t}) >= CN + 1.0 - tol ({float(running_cn) + 1.0 - float_tol})"
            )
        if (
            check_horizon_closure
            and t == common_t_max
            and abs(cw_t - float(running_cn)) > float_tol
        ):
            ws_reasons.append(
                f"horizon-end closure violated: CW_{{{item_id},{t}}} ({cw_t}) != CN ({running_cn})"
            )
        if ws_reasons:
            errors.append(
                OutboundVerificationViolation(
                    code=OutboundErrorCode.ERR_WORK_SPLITTING,
                    item_id=item_id,
                    bucket=bucket,
                    message=(
                        f"Work-splitting violation for '{item_id}' at bucket '{bucket}': "
                        + "; ".join(ws_reasons)
                    ),
                    details={
                        "effective_workload_w": w_t,
                        "cumulative_workload_cw": cw_t,
                        "expected_cumulative_workload_cw": running_cw,
                        "cumulative_completed_layers_cn": running_cn,
                        "float_tol": float_tol,
                        "reasons": ws_reasons,
                    },
                )
            )

        # 5. Net stock balance & complementarity (Section 3.4)
        i_t = float(sched.on_hand_inventory_i[bucket])
        delta_t = float(sched.backlog_delta[bucket])
        ns_t = float(sched.net_stock_ns[bucket])
        ns_pre_t = float(item.pre_replenishment_net_stock_ns_pre[bucket])
        expected_ns = ns_pre_t + float(cr_t)
        expected_i = max(0.0, expected_ns)
        expected_delta = max(0.0, -expected_ns)

        inv_reasons: list[str] = []
        if i_t < -float_tol:
            inv_reasons.append(f"on_hand_inventory_i ({i_t}) < -tol")
        if delta_t < -float_tol:
            inv_reasons.append(f"backlog_delta ({delta_t}) < -tol")
        if abs(ns_t - (i_t - delta_t)) > float_tol:
            inv_reasons.append(
                f"net_stock_ns ({ns_t}) != I - Delta ({i_t - delta_t})"
            )
        if abs(ns_t - expected_ns) > float_tol:
            inv_reasons.append(
                f"net_stock_ns ({ns_t}) != NS_pre + CR ({expected_ns})"
            )
        if abs(i_t - expected_i) > float_tol:
            inv_reasons.append(
                f"on_hand_inventory_i ({i_t}) != max(0, expected_ns) ({expected_i})"
            )
        if abs(delta_t - expected_delta) > float_tol:
            inv_reasons.append(
                f"backlog_delta ({delta_t}) != max(0, -expected_ns) ({expected_delta})"
            )
        if inv_reasons:
            errors.append(
                OutboundVerificationViolation(
                    code=OutboundErrorCode.ERR_INVENTORY_BALANCE,
                    item_id=item_id,
                    bucket=bucket,
                    message=(
                        f"Inventory balance violation for '{item_id}' at bucket '{bucket}': "
                        + "; ".join(inv_reasons)
                    ),
                    details={
                        "on_hand_inventory_i": i_t,
                        "backlog_delta": delta_t,
                        "net_stock_ns": ns_t,
                        "ns_pre": ns_pre_t,
                        "cumulative_cases_cr": cr_t,
                        "expected_ns": expected_ns,
                        "expected_on_hand_inventory_i": expected_i,
                        "expected_backlog_delta": expected_delta,
                        "reasons": inv_reasons,
                    },
                )
            )

        # 6. Strict deadline mode enforcement (Section 2.6)
        if strict_deadline and delta_t > float_tol:
            errors.append(
                OutboundVerificationViolation(
                    code=OutboundErrorCode.ERR_STRICT_DEADLINE_VIOLATED,
                    item_id=item_id,
                    bucket=bucket,
                    message=(
                        f"Strict deadline violated for '{item_id}' at bucket '{bucket}': "
                        f"backlog_delta={delta_t} > {float_tol}."
                    ),
                    details={
                        "backlog_delta": delta_t,
                        "float_tol": float_tol,
                    },
                )
            )


def _check_reserve_utilization(
    inbound_model: InboundPayload,
    outbound_model: OutboundPayload,
    common_t_max: int,
    float_tol: float,
    errors: list[OutboundVerificationViolation],
) -> None:
    """Section 3.4: piecewise reserve utilization balance, capacity bounds, and convex fill order."""
    s = float(inbound_model.warehouse_config.total_capacity_s)
    s_lim = float(inbound_model.warehouse_config.safety_limit_s_lim)
    excess_cap = max(0.0, s - s_lim)
    theta1_series = outbound_model.reserve_utilization.normal_utilization_theta1
    theta2_series = outbound_model.reserve_utilization.excess_utilization_theta2
    schedules = list(outbound_model.item_schedules.values())

    for t in range(1, common_t_max + 1):
        bucket = str(t)
        total_inv_t = sum(float(sched.on_hand_inventory_i[bucket]) for sched in schedules)
        theta1 = float(theta1_series[bucket])
        theta2 = float(theta2_series[bucket])

        reasons: list[str] = []
        if abs(total_inv_t - (theta1 + theta2)) > float_tol:
            reasons.append(
                f"sum_i I_{{i,{t}}} ({total_inv_t}) != theta1 + theta2 ({theta1 + theta2})"
            )
        if total_inv_t > s + float_tol:
            reasons.append(
                f"sum_i I_{{i,{t}}} ({total_inv_t}) > total_capacity_s ({s})"
            )
        if theta1 < -float_tol or theta1 > s_lim + float_tol:
            reasons.append(
                f"normal_utilization_theta1 ({theta1}) outside [0, S_lim={s_lim}]"
            )
        if theta2 < -float_tol or theta2 > excess_cap + float_tol:
            reasons.append(
                f"excess_utilization_theta2 ({theta2}) outside [0, S - S_lim={excess_cap}]"
            )
        if theta2 > float_tol and abs(theta1 - s_lim) > float_tol:
            reasons.append(
                f"convex fill order violated: theta2 ({theta2}) > 0 while theta1 ({theta1}) != S_lim ({s_lim})"
            )

        if reasons:
            errors.append(
                OutboundVerificationViolation(
                    code=OutboundErrorCode.ERR_RESERVE_UTILIZATION,
                    bucket=bucket,
                    message=(
                        f"Reserve utilization violation at bucket '{bucket}': "
                        + "; ".join(reasons)
                    ),
                    details={
                        "total_inventory": total_inv_t,
                        "normal_utilization_theta1": theta1,
                        "excess_utilization_theta2": theta2,
                        "total_capacity_s": s,
                        "safety_limit_s_lim": s_lim,
                        "excess_capacity": excess_cap,
                        "float_tol": float_tol,
                        "reasons": reasons,
                    },
                )
            )


def verify_outbound_schedule(
    inbound: InboundPayload | Mapping[str, Any],
    outbound: OutboundPayload | Mapping[str, Any],
    *,
    preflight_result: PreFlightValidationResult | None = None,
    enforce_objective_match: bool = False,
    objective_tolerance: float = DEFAULT_OBJECTIVE_TOL,
    float_tol: float = CONSTRAINT_FLOAT_TOL,
) -> OutboundVerificationResult:
    """Verify an outbound schedule against all Section 3 constraints in a single pass.

    Does not short-circuit on the first failed check; collects all alignment, pre-flight,
    station, High Bay, pallet-layer (including ``LPP_i == 1`` zero-fixing), replenishment,
    work-splitting/horizon-closure, inventory complementarity, strict deadline, reserve
    utilization, and (when ``enforce_objective_match=True``) Objective J violations.
    """
    if not isinstance(enforce_objective_match, bool):
        raise ValueError(
            f"enforce_objective_match must be a bool, got {type(enforce_objective_match).__name__}"
        )

    inbound_model = _coerce_inbound(inbound)
    outbound_model = _coerce_outbound(outbound)
    tol = _validate_non_negative_tolerance(float_tol, "float_tol")
    obj_tol = _validate_non_negative_tolerance(objective_tolerance, "objective_tolerance")

    errors: list[OutboundVerificationViolation] = []
    pf_result = _check_preflight(inbound_model, preflight_result, errors)
    common_items, common_t_max = _check_alignment(inbound_model, outbound_model, errors)
    _check_station_control(inbound_model, outbound_model, errors)
    _check_station_capacity(
        inbound_model, outbound_model, common_items, common_t_max, tol, errors
    )

    for item_id in common_items:
        _check_single_item_schedule(
            item_id,
            inbound_model,
            outbound_model,
            pf_result,
            common_t_max,
            tol,
            errors,
        )

    _check_reserve_utilization(
        inbound_model, outbound_model, common_t_max, tol, errors
    )

    objective = evaluate_objective_j(
        inbound_model,
        outbound_model,
        objective_tolerance=obj_tol,
    )
    if enforce_objective_match and not objective.objective_matches:
        errors.append(
            OutboundVerificationViolation(
                code=OutboundErrorCode.ERR_OBJECTIVE_MISMATCH,
                message=(
                    f"Objective J mismatch: computed={objective.computed_objective_j} vs "
                    f"reported={objective.reported_objective_j} "
                    f"(diff={objective.objective_diff} > tol={obj_tol})."
                ),
                details={
                    "computed_objective_j": objective.computed_objective_j,
                    "reported_objective_j": objective.reported_objective_j,
                    "objective_diff": objective.objective_diff,
                    "signed_objective_diff": objective.signed_objective_diff,
                    "objective_tolerance": obj_tol,
                },
            )
        )

    return OutboundVerificationResult(
        is_valid=(len(errors) == 0),
        errors=errors,
        preflight_result=pf_result,
        objective=objective,
        enforce_objective_match=enforce_objective_match,
    )
