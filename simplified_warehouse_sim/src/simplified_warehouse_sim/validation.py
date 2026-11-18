"""Section 4 single-pass pre-flight validation and LPP=1 zero-fixing metadata."""

from __future__ import annotations

from collections.abc import Mapping
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from simplified_warehouse_sim.preprocessing import enrich_inbound_payload
from simplified_warehouse_sim.schemas import InboundPayload

WEIGHT_SUM_TOL: float = 1e-6

__all__ = [
    "WEIGHT_SUM_TOL",
    "PreFlightErrorCode",
    "PreFlightViolation",
    "PartialPalletFixingRule",
    "PreFlightValidationResult",
    "validate_inbound_preflight",
    "enrich_and_validate_inbound",
]


class _ValidationModel(BaseModel):
    """Base Pydantic model for pre-flight validation diagnostics."""

    model_config = ConfigDict(extra="forbid")


class PreFlightErrorCode(str, Enum):
    """Canonical Section 4 pre-flight validation error codes (ADR-V4-05)."""

    ERR_LAYER_DIVISIBILITY = "ERR_LAYER_DIVISIBILITY"
    ERR_CAPACITY_CONSISTENCY = "ERR_CAPACITY_CONSISTENCY"
    ERR_WEIGHT_NORMALIZATION = "ERR_WEIGHT_NORMALIZATION"
    ERR_CONVEX_PENALTY = "ERR_CONVEX_PENALTY"
    ERR_STRICT_DEADLINE_INFEASIBLE = "ERR_STRICT_DEADLINE_INFEASIBLE"


class PreFlightViolation(_ValidationModel):
    """Single pre-flight check violation with optional item/bucket context."""

    code: PreFlightErrorCode
    message: str
    item_id: str | None = None
    bucket: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class PartialPalletFixingRule(_ValidationModel):
    """Metadata documenting mandatory partial-pallet zero-fixing when LPP_i == 1."""

    item_id: str
    layers_per_pallet_lpp: int
    fix_partial_pallets_to_zero: bool = True
    fixed_fields: list[str] = Field(
        default_factory=lambda: [
            "partial_pallets_p_part",
            "partial_pallet_layers_n_part",
        ]
    )
    reason: str


class PreFlightValidationResult(_ValidationModel):
    """Aggregate Section 4 single-pass pre-flight validation result."""

    is_valid: bool
    errors: list[PreFlightViolation] = Field(default_factory=list)
    partial_pallet_zero_fixing: dict[str, PartialPalletFixingRule] = Field(
        default_factory=dict
    )

    @property
    def error_codes(self) -> list[PreFlightErrorCode]:
        """Return ordered unique canonical error codes present in ``errors``."""
        seen: set[PreFlightErrorCode] = set()
        ordered: list[PreFlightErrorCode] = []
        for violation in self.errors:
            if violation.code not in seen:
                seen.add(violation.code)
                ordered.append(violation.code)
        return ordered

    @property
    def lpp_one_fixed_items(self) -> list[str]:
        """Return item IDs requiring partial-pallet zero-fixing (LPP_i == 1)."""
        return list(self.partial_pallet_zero_fixing.keys())


def _check_layer_divisibility(
    inbound: InboundPayload,
    errors: list[PreFlightViolation],
    partial_pallet_zero_fixing: dict[str, PartialPalletFixingRule],
) -> None:
    """Section 4 Check 1: verify CPP_i % CPL_i == 0 and LPP_i = CPP_i // CPL_i >= 1."""
    for item_id, item in inbound.items.items():
        cpp = item.cases_per_pallet_cpp
        cpl = item.cases_per_layer_cpl
        lpp = item.layers_per_pallet_lpp
        divisible = cpl > 0 and (cpp % cpl == 0)
        expected_lpp = cpp // cpl if cpl > 0 else 0

        if not divisible or expected_lpp < 1 or lpp != expected_lpp:
            errors.append(
                PreFlightViolation(
                    code=PreFlightErrorCode.ERR_LAYER_DIVISIBILITY,
                    item_id=item_id,
                    message=(
                        f"Item '{item_id}' fails Layer Divisibility check: "
                        f"cases_per_pallet_cpp={cpp}, cases_per_layer_cpl={cpl}, "
                        f"layers_per_pallet_lpp={lpp} "
                        "(requires CPP_i % CPL_i == 0 and LPP_i == CPP_i // CPL_i >= 1)."
                    ),
                    details={
                        "cases_per_pallet_cpp": cpp,
                        "cases_per_layer_cpl": cpl,
                        "layers_per_pallet_lpp": lpp,
                        "remainder": cpp % cpl if cpl > 0 else None,
                        "expected_layers_per_pallet": expected_lpp if divisible else None,
                    },
                )
            )
        elif lpp == 1:
            partial_pallet_zero_fixing[item_id] = PartialPalletFixingRule(
                item_id=item_id,
                layers_per_pallet_lpp=lpp,
                reason=(
                    "layers_per_pallet_lpp == 1 implies (LPP_i - 1) == 0, so "
                    "partial_pallets_p_part (P_{i,t}^{part}) and "
                    "partial_pallet_layers_n_part (N_{i,t}^{part}) must be fixed to 0 "
                    "across all buckets."
                ),
            )


def _check_capacity_consistency(
    inbound: InboundPayload,
    errors: list[PreFlightViolation],
) -> None:
    """Section 4 Check 2: verify 0 < S_lim < S and sum_i I_{i,0} <= S."""
    cfg = inbound.warehouse_config
    total_capacity_s = cfg.total_capacity_s
    safety_limit_s_lim = cfg.safety_limit_s_lim

    if not (0 < safety_limit_s_lim < total_capacity_s):
        errors.append(
            PreFlightViolation(
                code=PreFlightErrorCode.ERR_CAPACITY_CONSISTENCY,
                message=(
                    f"Capacity Consistency failed: safety_limit_s_lim ({safety_limit_s_lim}) "
                    f"must satisfy 0 < safety_limit_s_lim < total_capacity_s ({total_capacity_s})."
                ),
                details={
                    "safety_limit_s_lim": safety_limit_s_lim,
                    "total_capacity_s": total_capacity_s,
                    "rule": "0 < safety_limit_s_lim < total_capacity_s",
                },
            )
        )

    total_initial_inventory = sum(
        item.initial_inventory_i0 for item in inbound.items.values()
    )
    if total_initial_inventory > total_capacity_s:
        errors.append(
            PreFlightViolation(
                code=PreFlightErrorCode.ERR_CAPACITY_CONSISTENCY,
                message=(
                    f"Capacity Consistency failed: sum of initial_inventory_i0 "
                    f"({total_initial_inventory}) exceeds total_capacity_s ({total_capacity_s})."
                ),
                details={
                    "total_initial_inventory": total_initial_inventory,
                    "total_capacity_s": total_capacity_s,
                    "rule": "sum(initial_inventory_i0) <= total_capacity_s",
                },
            )
        )


def _check_weight_normalization(
    inbound: InboundPayload,
    errors: list[PreFlightViolation],
) -> None:
    """Section 4 Check 3: verify w_k >= 0 for k in 1..4 and |sum(w_k) - 1.0| <= 1e-6."""
    weights = inbound.policy.objective_weights
    for idx, weight in enumerate(weights):
        if weight < 0.0:
            errors.append(
                PreFlightViolation(
                    code=PreFlightErrorCode.ERR_WEIGHT_NORMALIZATION,
                    message=(
                        f"Weight Normalization failed: objective_weights[{idx}] "
                        f"(w_{idx + 1}={weight}) must be >= 0.0."
                    ),
                    details={
                        "weight_index": idx,
                        "weight_number": idx + 1,
                        "weight_value": weight,
                        "objective_weights": list(weights),
                        "rule": "w_k >= 0",
                    },
                )
            )

    weight_sum = sum(weights)
    deviation = abs(weight_sum - 1.0)
    if deviation > WEIGHT_SUM_TOL:
        errors.append(
            PreFlightViolation(
                code=PreFlightErrorCode.ERR_WEIGHT_NORMALIZATION,
                message=(
                    f"Weight Normalization failed: sum(objective_weights)={weight_sum} "
                    f"deviates from 1.0 by {deviation} (> {WEIGHT_SUM_TOL})."
                ),
                details={
                    "weight_sum": weight_sum,
                    "deviation": deviation,
                    "tolerance": WEIGHT_SUM_TOL,
                    "objective_weights": list(weights),
                    "rule": "|sum(w_k) - 1.0| <= 1e-6",
                },
            )
        )


def _check_convex_penalty(
    inbound: InboundPayload,
    errors: list[PreFlightViolation],
) -> None:
    """Section 4 Check 4: verify 0 < alpha_1 < alpha_2."""
    alpha_1 = inbound.policy.alpha_1_normal_penalty
    alpha_2 = inbound.policy.alpha_2_safety_penalty
    if not (0.0 < alpha_1 < alpha_2):
        errors.append(
            PreFlightViolation(
                code=PreFlightErrorCode.ERR_CONVEX_PENALTY,
                message=(
                    f"Convex Piecewise Penalty failed: alpha_1_normal_penalty ({alpha_1}) "
                    f"and alpha_2_safety_penalty ({alpha_2}) must satisfy 0 < alpha_1 < alpha_2."
                ),
                details={
                    "alpha_1_normal_penalty": alpha_1,
                    "alpha_2_safety_penalty": alpha_2,
                    "rule": "0 < alpha_1_normal_penalty < alpha_2_safety_penalty",
                },
            )
        )


def _check_strict_deadline_feasibility(
    inbound: InboundPayload,
    errors: list[PreFlightViolation],
) -> None:
    """Section 4 Check 5: verify I_{i,0} + t * K_i * CPP_i >= CO_{i,t} when strict_deadline_mode=True."""
    if not inbound.policy.strict_deadline_mode:
        return

    t_max = inbound.horizon.t_max
    for item_id, item in inbound.items.items():
        i0 = item.initial_inventory_i0
        k_max = item.max_pallets_per_bucket_k
        cpp = item.cases_per_pallet_cpp
        for t in range(1, t_max + 1):
            bucket = str(t)
            max_supply = i0 + t * k_max * cpp
            co_t = item.cumulative_demand_co[bucket]
            if max_supply < co_t:
                errors.append(
                    PreFlightViolation(
                        code=PreFlightErrorCode.ERR_STRICT_DEADLINE_INFEASIBLE,
                        item_id=item_id,
                        bucket=bucket,
                        message=(
                            f"Strict Deadline Infeasible for item '{item_id}' at bucket '{bucket}': "
                            f"max cumulative supply {max_supply} < cumulative demand {co_t}."
                        ),
                        details={
                            "initial_inventory_i0": i0,
                            "bucket_index": t,
                            "max_pallets_per_bucket_k": k_max,
                            "cases_per_pallet_cpp": cpp,
                            "max_cumulative_supply": max_supply,
                            "cumulative_demand_co": co_t,
                            "shortfall": co_t - max_supply,
                        },
                    )
                )


def validate_inbound_preflight(
    payload: InboundPayload | Mapping[str, Any],
) -> PreFlightValidationResult:
    """Evaluate all 5 Section 4 pre-flight validation checks in a single pass.

    Does not short-circuit on the first violation; collects all diagnostics across
    all checks along with ``LPP_i == 1`` partial-pallet zero-fixing metadata.
    Raw mappings are validated against ``InboundPayload`` first (ADR-V4-04).
    """
    inbound = (
        payload
        if isinstance(payload, InboundPayload)
        else InboundPayload.model_validate(payload)
    )

    errors: list[PreFlightViolation] = []
    partial_pallet_zero_fixing: dict[str, PartialPalletFixingRule] = {}

    _check_layer_divisibility(inbound, errors, partial_pallet_zero_fixing)
    _check_capacity_consistency(inbound, errors)
    _check_weight_normalization(inbound, errors)
    _check_convex_penalty(inbound, errors)
    _check_strict_deadline_feasibility(inbound, errors)

    return PreFlightValidationResult(
        is_valid=(len(errors) == 0),
        errors=errors,
        partial_pallet_zero_fixing=partial_pallet_zero_fixing,
    )


def enrich_and_validate_inbound(
    raw_payload: Mapping[str, Any] | InboundPayload,
) -> tuple[InboundPayload, PreFlightValidationResult]:
    """Enrich derived Inbound fields (Section 2.5 / LPP) then run Section 4 pre-flight checks."""
    enriched = enrich_inbound_payload(raw_payload)
    result = validate_inbound_preflight(enriched)
    return enriched, result
