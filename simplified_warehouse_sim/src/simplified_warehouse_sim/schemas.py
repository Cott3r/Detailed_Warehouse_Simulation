"""Pydantic v2 Inbound and Outbound interface schemas (Sections 2, 3, 5.1, 5.2)."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Annotated, Any

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

DERIVED_FLOAT_TOL: float = 1e-6


def _validate_non_bool_int(value: Any) -> int:
    """Accept only true integer values (reject bool, float, str, etc.)."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"Expected a non-boolean integer, got {type(value).__name__}")
    return value


def _validate_finite_float(value: Any) -> float:
    """Accept finite ints or floats (reject bool, NaN, +/-inf, non-numeric)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Expected a finite number, got {type(value).__name__}")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("Expected a finite float (NaN and +/-inf are forbidden)")
    return result


NonBoolInt = Annotated[int, BeforeValidator(_validate_non_bool_int)]
FiniteFloat = Annotated[float, BeforeValidator(_validate_finite_float)]
NonEmptyStr = Annotated[str, StringConstraints(min_length=1, strip_whitespace=True)]


def validate_bucket_series(
    series: Mapping[Any, Any],
    expected_t_max: int,
    field_name: str,
) -> None:
    """Ensure ``series`` uses contiguous 1-indexed string keys ``'1'..'T_max'``."""
    if expected_t_max < 1:
        raise ValueError(f"{field_name}: expected_t_max must be >= 1, got {expected_t_max}")
    non_str_keys = [k for k in series.keys() if not isinstance(k, str)]
    if non_str_keys:
        raise ValueError(
            f"{field_name}: bucket keys must be strings, got {non_str_keys!r}"
        )
    expected_keys = {str(t) for t in range(1, expected_t_max + 1)}
    actual_keys = set(series.keys())
    if actual_keys != expected_keys:
        missing = sorted(expected_keys - actual_keys, key=lambda x: (len(x), x))
        extra = sorted(actual_keys - expected_keys, key=lambda x: (len(x), x))
        raise ValueError(
            f"{field_name}: bucket keys must equal contiguous '1'..'{expected_t_max}'; "
            f"missing={missing}, unexpected={extra}"
        )


def _validate_non_negative_series(
    series: Mapping[str, int | float],
    field_name: str,
) -> None:
    """Verify every value in a bucketed numeric series is >= 0."""
    for bucket, value in series.items():
        if value < 0:
            raise ValueError(f"{field_name}['{bucket}'] must be >= 0, got {value}")


class _StrictSchema(BaseModel):
    """Base Pydantic model forbidding unexpected keys."""

    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------------------
# Inbound Interface Models (Sections 2 & 5.1)
# ---------------------------------------------------------------------------


class InboundRunMetadata(_StrictSchema):
    """Inbound run metadata header."""

    run_id: NonEmptyStr
    solver_strategy: NonEmptyStr
    time_limit_seconds: FiniteFloat = Field(gt=0.0)


class HorizonConfig(_StrictSchema):
    """Discrete planning horizon definition (Section 2.1)."""

    t_max: NonBoolInt = Field(gt=0)
    t_bucket_duration: FiniteFloat = Field(gt=0.0)


class WarehouseConfig(_StrictSchema):
    """Static infrastructure and capacity parameters (Section 2.2)."""

    total_capacity_s: NonBoolInt = Field(gt=0)
    safety_limit_s_lim: NonBoolInt
    max_stations_a: NonBoolInt = Field(gt=0)
    max_station_spread_z_delta: NonBoolInt = Field(ge=0)

    @model_validator(mode="after")
    def _validate_station_spread_bound(self) -> WarehouseConfig:
        if self.max_station_spread_z_delta > self.max_stations_a:
            raise ValueError(
                "max_station_spread_z_delta "
                f"({self.max_station_spread_z_delta}) must be <= max_stations_a ({self.max_stations_a})"
            )
        return self


class SolverPolicyConfig(_StrictSchema):
    """Solver policy and objective weights (Section 2.6).

    Relational checks (weight non-negativity/normalization and 0 < alpha_1 < alpha_2)
    are deferred to Section 4 pre-flight validation so multiple violations can be
    reported in a single pass.
    """

    objective_weights: list[FiniteFloat] = Field(min_length=4, max_length=4)
    alpha_1_normal_penalty: FiniteFloat
    alpha_2_safety_penalty: FiniteFloat
    strict_deadline_mode: bool


class InboundItemData(_StrictSchema):
    """Per-SKU packaging, state, demand, and derived parameters (Sections 2.3–2.5)."""

    layer_proc_time_l: FiniteFloat = Field(gt=0.0)
    max_pallets_per_bucket_k: NonBoolInt = Field(ge=0)
    cases_per_pallet_cpp: NonBoolInt = Field(gt=0)
    cases_per_layer_cpl: NonBoolInt = Field(gt=0)
    initial_inventory_i0: NonBoolInt = Field(ge=0)
    pio_demand_o: dict[str, NonBoolInt]

    # Explicitly required derived fields (ADR-V4-04)
    layers_per_pallet_lpp: NonBoolInt = Field(ge=1)
    cumulative_demand_co: dict[str, NonBoolInt]
    pre_replenishment_net_stock_ns_pre: dict[str, NonBoolInt]

    @model_validator(mode="after")
    def _validate_series_and_derived_fields(self) -> InboundItemData:
        if not self.pio_demand_o:
            raise ValueError("pio_demand_o must be non-empty")

        t_max = len(self.pio_demand_o)
        validate_bucket_series(self.pio_demand_o, t_max, "pio_demand_o")
        _validate_non_negative_series(self.pio_demand_o, "pio_demand_o")
        validate_bucket_series(self.cumulative_demand_co, t_max, "cumulative_demand_co")
        validate_bucket_series(
            self.pre_replenishment_net_stock_ns_pre,
            t_max,
            "pre_replenishment_net_stock_ns_pre",
        )

        # Verify LPP_i when divisible; non-divisible CPP % CPL is handled by pre-flight check 1.
        if self.cases_per_pallet_cpp % self.cases_per_layer_cpl == 0:
            expected_lpp = self.cases_per_pallet_cpp // self.cases_per_layer_cpl
            if self.layers_per_pallet_lpp != expected_lpp:
                raise ValueError(
                    f"layers_per_pallet_lpp ({self.layers_per_pallet_lpp}) does not match "
                    f"cases_per_pallet_cpp // cases_per_layer_cpl ({expected_lpp})"
                )

        running_co = 0
        for t in range(1, t_max + 1):
            key = str(t)
            running_co += self.pio_demand_o[key]
            if self.cumulative_demand_co[key] != running_co:
                raise ValueError(
                    f"cumulative_demand_co['{key}'] ({self.cumulative_demand_co[key]}) "
                    f"does not match expected cumulative demand ({running_co})"
                )
            expected_ns_pre = self.initial_inventory_i0 - running_co
            if self.pre_replenishment_net_stock_ns_pre[key] != expected_ns_pre:
                raise ValueError(
                    f"pre_replenishment_net_stock_ns_pre['{key}'] "
                    f"({self.pre_replenishment_net_stock_ns_pre[key]}) does not match "
                    f"initial_inventory_i0 - cumulative_demand_co['{key}'] ({expected_ns_pre})"
                )
        return self


class InboundPayload(_StrictSchema):
    """Complete Inbound Request Payload (Section 5.1 + ADR-V4-04 derived fields)."""

    run_metadata: InboundRunMetadata
    horizon: HorizonConfig
    warehouse_config: WarehouseConfig
    policy: SolverPolicyConfig
    items: dict[NonEmptyStr, InboundItemData] = Field(min_length=1)

    @model_validator(mode="after")
    def _validate_item_horizons(self) -> InboundPayload:
        t_max = self.horizon.t_max
        for sku_id, item in self.items.items():
            validate_bucket_series(item.pio_demand_o, t_max, f"items.{sku_id}.pio_demand_o")
            validate_bucket_series(
                item.cumulative_demand_co,
                t_max,
                f"items.{sku_id}.cumulative_demand_co",
            )
            validate_bucket_series(
                item.pre_replenishment_net_stock_ns_pre,
                t_max,
                f"items.{sku_id}.pre_replenishment_net_stock_ns_pre",
            )
        return self


# ---------------------------------------------------------------------------
# Outbound Interface Models (Sections 3 & 5.2)
# ---------------------------------------------------------------------------


class OutboundRunMetadata(_StrictSchema):
    """Outbound run metadata header."""

    run_id: NonEmptyStr
    status: NonEmptyStr
    objective_value_j: FiniteFloat = Field(ge=0.0)
    solve_time_seconds: FiniteFloat = Field(ge=0.0)


class StationSchedule(_StrictSchema):
    """Station activation schedule (Section 3.1)."""

    min_active_stations: NonBoolInt = Field(ge=0)
    max_active_stations: NonBoolInt = Field(ge=0)
    active_stations_z: dict[str, NonBoolInt]

    @model_validator(mode="after")
    def _validate_station_schedule(self) -> StationSchedule:
        if not self.active_stations_z:
            raise ValueError("active_stations_z must be non-empty")

        t_max = len(self.active_stations_z)
        validate_bucket_series(self.active_stations_z, t_max, "active_stations_z")
        _validate_non_negative_series(self.active_stations_z, "active_stations_z")

        if self.min_active_stations > self.max_active_stations:
            raise ValueError(
                f"min_active_stations ({self.min_active_stations}) must be <= "
                f"max_active_stations ({self.max_active_stations})"
            )

        for bucket, z_t in self.active_stations_z.items():
            if not (self.min_active_stations <= z_t <= self.max_active_stations):
                raise ValueError(
                    f"active_stations_z['{bucket}'] ({z_t}) must lie within "
                    f"[{self.min_active_stations}, {self.max_active_stations}]"
                )
        return self


class ReserveUtilization(_StrictSchema):
    """Piecewise Picking Reserve utilization series (Section 3.4)."""

    normal_utilization_theta1: dict[str, FiniteFloat]
    excess_utilization_theta2: dict[str, FiniteFloat]

    @model_validator(mode="after")
    def _validate_utilization_series(self) -> ReserveUtilization:
        if not self.normal_utilization_theta1:
            raise ValueError("normal_utilization_theta1 must be non-empty")

        t_max = len(self.normal_utilization_theta1)
        validate_bucket_series(
            self.normal_utilization_theta1, t_max, "normal_utilization_theta1"
        )
        validate_bucket_series(
            self.excess_utilization_theta2, t_max, "excess_utilization_theta2"
        )
        _validate_non_negative_series(
            self.normal_utilization_theta1, "normal_utilization_theta1"
        )
        _validate_non_negative_series(
            self.excess_utilization_theta2, "excess_utilization_theta2"
        )
        return self


class OutboundItemSchedule(_StrictSchema):
    """Per-SKU outbound schedule with explicitly required derived fields (Sections 3.2–3.4)."""

    # Base Section 5.2 fields
    completed_layers_n: dict[str, NonBoolInt]
    replenished_cases_r: dict[str, NonBoolInt]
    full_pallets_p_full: dict[str, NonBoolInt]
    partial_pallets_p_part: dict[str, NonBoolInt]
    partial_pallet_layers_n_part: dict[str, NonBoolInt]
    effective_workload_w: dict[str, FiniteFloat]
    on_hand_inventory_i: dict[str, FiniteFloat]
    backlog_delta: dict[str, FiniteFloat]

    # Explicitly required derived fields (ADR-V4-04)
    total_pallets_retrieved: dict[str, NonBoolInt]
    cumulative_cases_cr: dict[str, NonBoolInt]
    cumulative_workload_cw: dict[str, FiniteFloat]
    net_stock_ns: dict[str, FiniteFloat]

    @model_validator(mode="after")
    def _validate_item_schedule(self) -> OutboundItemSchedule:
        if not self.completed_layers_n:
            raise ValueError("completed_layers_n must be non-empty")

        t_max = len(self.completed_layers_n)
        all_series: dict[str, Mapping[Any, Any]] = {
            "completed_layers_n": self.completed_layers_n,
            "replenished_cases_r": self.replenished_cases_r,
            "full_pallets_p_full": self.full_pallets_p_full,
            "partial_pallets_p_part": self.partial_pallets_p_part,
            "partial_pallet_layers_n_part": self.partial_pallet_layers_n_part,
            "effective_workload_w": self.effective_workload_w,
            "on_hand_inventory_i": self.on_hand_inventory_i,
            "backlog_delta": self.backlog_delta,
            "total_pallets_retrieved": self.total_pallets_retrieved,
            "cumulative_cases_cr": self.cumulative_cases_cr,
            "cumulative_workload_cw": self.cumulative_workload_cw,
            "net_stock_ns": self.net_stock_ns,
        }
        for field_name, series in all_series.items():
            validate_bucket_series(series, t_max, field_name)

        non_negative_series: dict[str, Mapping[str, int | float]] = {
            "completed_layers_n": self.completed_layers_n,
            "replenished_cases_r": self.replenished_cases_r,
            "full_pallets_p_full": self.full_pallets_p_full,
            "partial_pallets_p_part": self.partial_pallets_p_part,
            "partial_pallet_layers_n_part": self.partial_pallet_layers_n_part,
            "effective_workload_w": self.effective_workload_w,
            "on_hand_inventory_i": self.on_hand_inventory_i,
            "backlog_delta": self.backlog_delta,
            "total_pallets_retrieved": self.total_pallets_retrieved,
            "cumulative_cases_cr": self.cumulative_cases_cr,
            "cumulative_workload_cw": self.cumulative_workload_cw,
        }
        for field_name, series in non_negative_series.items():
            _validate_non_negative_series(series, field_name)

        running_cr = 0
        running_cw = 0.0
        for t in range(1, t_max + 1):
            key = str(t)
            expected_pallets = (
                self.full_pallets_p_full[key] + self.partial_pallets_p_part[key]
            )
            if self.total_pallets_retrieved[key] != expected_pallets:
                raise ValueError(
                    f"total_pallets_retrieved['{key}'] ({self.total_pallets_retrieved[key]}) "
                    f"does not match full_pallets_p_full + partial_pallets_p_part ({expected_pallets})"
                )

            running_cr += self.replenished_cases_r[key]
            if self.cumulative_cases_cr[key] != running_cr:
                raise ValueError(
                    f"cumulative_cases_cr['{key}'] ({self.cumulative_cases_cr[key]}) "
                    f"does not match cumulative replenished_cases_r ({running_cr})"
                )

            running_cw += self.effective_workload_w[key]
            if abs(self.cumulative_workload_cw[key] - running_cw) > DERIVED_FLOAT_TOL:
                raise ValueError(
                    f"cumulative_workload_cw['{key}'] ({self.cumulative_workload_cw[key]}) "
                    f"does not match cumulative effective_workload_w ({running_cw})"
                )

            expected_ns = self.on_hand_inventory_i[key] - self.backlog_delta[key]
            if abs(self.net_stock_ns[key] - expected_ns) > DERIVED_FLOAT_TOL:
                raise ValueError(
                    f"net_stock_ns['{key}'] ({self.net_stock_ns[key]}) does not match "
                    f"on_hand_inventory_i - backlog_delta ({expected_ns})"
                )
        return self


class OutboundPayload(_StrictSchema):
    """Complete Outbound Response Payload (Section 5.2 + ADR-V4-04 derived fields)."""

    run_metadata: OutboundRunMetadata
    station_schedule: StationSchedule
    reserve_utilization: ReserveUtilization
    item_schedules: dict[NonEmptyStr, OutboundItemSchedule] = Field(min_length=1)

    @property
    def t_max(self) -> int:
        """Return inferred horizon length without adding a computed dump key."""
        return len(self.station_schedule.active_stations_z)

    @model_validator(mode="after")
    def _validate_horizon_alignment(self) -> OutboundPayload:
        t_max = self.t_max
        validate_bucket_series(
            self.station_schedule.active_stations_z,
            t_max,
            "station_schedule.active_stations_z",
        )
        validate_bucket_series(
            self.reserve_utilization.normal_utilization_theta1,
            t_max,
            "reserve_utilization.normal_utilization_theta1",
        )
        validate_bucket_series(
            self.reserve_utilization.excess_utilization_theta2,
            t_max,
            "reserve_utilization.excess_utilization_theta2",
        )
        for sku_id, schedule in self.item_schedules.items():
            validate_bucket_series(
                schedule.completed_layers_n,
                t_max,
                f"item_schedules.{sku_id}.completed_layers_n",
            )
        return self
