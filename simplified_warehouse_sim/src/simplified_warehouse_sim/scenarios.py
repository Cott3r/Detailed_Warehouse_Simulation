"""YAML-only scenario configuration schemas and loaders (ADR-V4-14)."""

from __future__ import annotations

import copy
import os
import shlex
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Annotated, Any, Literal

import yaml
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    ValidationInfo,
    field_validator,
    model_validator,
)

from simplified_warehouse_sim.preprocessing import (
    enrich_inbound_payload,
    enrich_outbound_payload,
)
from simplified_warehouse_sim.schedule_verifier import DEFAULT_OBJECTIVE_TOL
from simplified_warehouse_sim.schemas import (
    FiniteFloat,
    InboundPayload,
    NonBoolInt,
    NonEmptyStr,
    OutboundPayload,
)
from simplified_warehouse_sim.solver_adapters import DEFAULT_TIMEOUT_GRACE_SECONDS

ALLOWED_YAML_EXTENSIONS: frozenset[str] = frozenset({".yaml", ".yml"})

_INBOUND_TOP_LEVEL_KEYS: frozenset[str] = frozenset(
    {
        "run_metadata",
        "horizon",
        "warehouse_config",
        "policy",
        "items",
    }
)
_INBOUND_BUCKET_FIELDS: tuple[str, ...] = (
    "pio_demand_o",
    "cumulative_demand_co",
    "pre_replenishment_net_stock_ns_pre",
)

NonNegInt = Annotated[NonBoolInt, Field(ge=0)]

__all__ = [
    "ALLOWED_YAML_EXTENSIONS",
    "ScenarioConfigError",
    "ScenarioSolverConfig",
    "RollingHorizonScenarioConfig",
    "ScenarioConfig",
    "load_scenario_dict",
    "load_scenario_yaml",
    "load_scenario_file",
]


class ScenarioConfigError(ValueError):
    """Raised for non-YAML scenario paths, YAML parse errors, or schema violations."""


class _ScenarioModel(BaseModel):
    """Base Pydantic v2 model for scenario configs with strict extra-field rejection."""

    model_config = ConfigDict(extra="forbid")


def _normalize_yaml_bucket_map(series: Any, context: str) -> Any:
    """Normalize YAML int/str bucket keys to strings without mutating caller inputs.

    Rejects ``bool`` keys, non-``(str, int)`` keys, and normalized key collisions
    (such as both ``1`` and ``'1'``). Non-mapping inputs are returned untouched so
    Pydantic validation handles type errors consistently.
    """
    if not isinstance(series, Mapping):
        return series

    normalized: dict[str, Any] = {}
    for raw_key, value in series.items():
        if isinstance(raw_key, bool) or not isinstance(raw_key, (str, int)):
            raise ScenarioConfigError(
                f"{context}: bucket keys must be str or non-bool int, "
                f"got {type(raw_key).__name__} ({raw_key!r})"
            )
        norm_key = str(raw_key) if isinstance(raw_key, int) else raw_key
        if norm_key in normalized:
            raise ScenarioConfigError(
                f"{context}: duplicate normalized bucket key {norm_key!r} "
                "(e.g., colliding int and str forms)"
            )
        normalized[norm_key] = copy.deepcopy(value)
    return normalized


def _normalize_inbound_mapping(raw_inbound: Mapping[str, Any]) -> dict[str, Any]:
    """Deep-copy ``raw_inbound`` and normalize bucket maps inside ``items[sku]``."""
    normalized = copy.deepcopy(dict(raw_inbound))
    items = normalized.get("items")
    if not isinstance(items, Mapping):
        return normalized

    items_dict = dict(items)
    for sku_id, item_data in list(items_dict.items()):
        if not isinstance(item_data, Mapping):
            continue
        item_dict = dict(item_data)
        for field_name in _INBOUND_BUCKET_FIELDS:
            if field_name in item_dict:
                item_dict[field_name] = _normalize_yaml_bucket_map(
                    item_dict[field_name],
                    f"inbound.items.{sku_id}.{field_name}",
                )
        items_dict[sku_id] = item_dict
    normalized["items"] = items_dict
    return normalized


def _normalize_outbound_mapping(raw_outbound: Mapping[str, Any]) -> dict[str, Any]:
    """Deep-copy ``raw_outbound`` and normalize all nested bucket-keyed maps."""
    normalized = copy.deepcopy(dict(raw_outbound))

    station_sched = normalized.get("station_schedule")
    if isinstance(station_sched, Mapping):
        station_dict = dict(station_sched)
        if "active_stations_z" in station_dict:
            station_dict["active_stations_z"] = _normalize_yaml_bucket_map(
                station_dict["active_stations_z"],
                "outbound.station_schedule.active_stations_z",
            )
        normalized["station_schedule"] = station_dict

    reserve_util = normalized.get("reserve_utilization")
    if isinstance(reserve_util, Mapping):
        reserve_dict = dict(reserve_util)
        for field_name in ("normal_utilization_theta1", "excess_utilization_theta2"):
            if field_name in reserve_dict:
                reserve_dict[field_name] = _normalize_yaml_bucket_map(
                    reserve_dict[field_name],
                    f"outbound.reserve_utilization.{field_name}",
                )
        normalized["reserve_utilization"] = reserve_dict

    item_schedules = normalized.get("item_schedules")
    if isinstance(item_schedules, Mapping):
        items_dict = dict(item_schedules)
        for sku_id, sched in list(items_dict.items()):
            if not isinstance(sched, Mapping):
                continue
            sched_dict = dict(sched)
            for field_name, series in list(sched_dict.items()):
                sched_dict[field_name] = _normalize_yaml_bucket_map(
                    series,
                    f"outbound.item_schedules.{sku_id}.{field_name}",
                )
            items_dict[sku_id] = sched_dict
        normalized["item_schedules"] = items_dict

    return normalized


def _normalize_sku_demand_mapping(raw_mapping: Mapping[Any, Any], context: str) -> dict[Any, Any]:
    """Normalize per-SKU demand mappings while leaving sequence demand arrays untouched."""
    normalized: dict[Any, Any] = {}
    for sku_id, series in raw_mapping.items():
        if isinstance(series, Mapping):
            normalized[sku_id] = _normalize_yaml_bucket_map(
                series,
                f"{context}[{sku_id!r}]",
            )
        else:
            normalized[sku_id] = copy.deepcopy(series)
    return normalized


def _normalize_future_demand(raw_fd: Any) -> Any:
    """Normalize bucket maps inside ``Mapping[sku, ...]`` or ``Sequence[Mapping[sku, ...]]``."""
    if raw_fd is None:
        return None
    if isinstance(raw_fd, Mapping):
        return _normalize_sku_demand_mapping(raw_fd, "rolling_horizon.future_demand")
    if isinstance(raw_fd, Sequence) and not isinstance(raw_fd, (str, bytes, bytearray)):
        normalized_steps: list[Any] = []
        for idx, entry in enumerate(raw_fd):
            if isinstance(entry, Mapping):
                normalized_steps.append(
                    _normalize_sku_demand_mapping(
                        entry,
                        f"rolling_horizon.future_demand[{idx}]",
                    )
                )
            else:
                normalized_steps.append(copy.deepcopy(entry))
        return normalized_steps
    return copy.deepcopy(raw_fd)


def _promote_flat_inbound(data: dict[str, Any]) -> dict[str, Any]:
    """Wrap flat Section 5.1 top-level keys under ``inbound`` when ``inbound`` is absent."""
    if "inbound" not in data and _INBOUND_TOP_LEVEL_KEYS.issubset(data.keys()):
        inbound_block = {key: data.pop(key) for key in _INBOUND_TOP_LEVEL_KEYS}
        data["inbound"] = inbound_block
    return data


class ScenarioSolverConfig(_ScenarioModel):
    """Solver configuration block within a YAML scenario."""

    kind: Literal["baseline", "cli", "static"] = "baseline"
    solver_cmd: list[NonEmptyStr] | None = None
    baseline_status: NonEmptyStr = "FEASIBLE"
    timeout_seconds: FiniteFloat | None = Field(default=None, gt=0.0)
    timeout_grace_seconds: FiniteFloat = Field(
        default=DEFAULT_TIMEOUT_GRACE_SECONDS,
        ge=0.0,
    )
    auto_enrich_outbound: bool = True
    accepted_statuses: list[NonEmptyStr] | None = Field(default=None, min_length=1)
    enforce_objective_match: bool = False
    objective_tolerance: FiniteFloat = Field(default=DEFAULT_OBJECTIVE_TOL, ge=0.0)
    static_schedules: list[str | dict[str, Any]] | None = Field(default=None, min_length=1)
    sync_run_id: bool = False

    @model_validator(mode="before")
    @classmethod
    def _normalize_command_alias_and_kind(cls, data: Any) -> Any:
        if not isinstance(data, Mapping):
            return data
        updated = copy.deepcopy(dict(data))
        if "command" in updated:
            if "solver_cmd" in updated:
                raise ValueError("Cannot specify both 'solver_cmd' and 'command'")
            updated["solver_cmd"] = updated.pop("command")
        if "kind" not in updated and updated.get("solver_cmd") is not None:
            updated["kind"] = "cli"
        return updated

    @field_validator("solver_cmd", mode="before")
    @classmethod
    def _parse_solver_cmd(cls, value: Any) -> list[str] | None:
        if value is None:
            return None
        if isinstance(value, str):
            if not value.strip():
                raise ValueError("solver_cmd string must not be empty")
            try:
                tokens = shlex.split(value)
            except ValueError as exc:
                raise ValueError(f"Invalid solver_cmd shell syntax: {exc}") from exc
            if not tokens or any(not tok.strip() for tok in tokens):
                raise ValueError("solver_cmd must not be empty")
            return tokens
        if isinstance(value, (bytes, bytearray)):
            raise ValueError("solver_cmd must be a string or sequence of strings, not bytes")
        if isinstance(value, Sequence):
            if len(value) == 0:
                raise ValueError("solver_cmd sequence must not be empty")
            return list(value)
        raise ValueError(
            f"solver_cmd must be a string or sequence of strings, got {type(value).__name__}"
        )

    @field_validator("static_schedules", mode="before")
    @classmethod
    def _normalize_static_schedules(
        cls,
        value: Any,
        info: ValidationInfo,
    ) -> Any:
        if value is None:
            return None
        if isinstance(value, (str, bytes, bytearray)) or not isinstance(value, Sequence):
            return value

        base_dir: Path | None = None
        if isinstance(info.context, Mapping) and info.context.get("base_dir") is not None:
            base_dir = Path(info.context["base_dir"])

        normalized_entries: list[Any] = []
        for idx, entry in enumerate(value):
            if isinstance(entry, Mapping):
                normalized_entries.append(_normalize_outbound_mapping(entry))
            elif isinstance(entry, str):
                cleaned = entry.strip()
                if not cleaned:
                    raise ValueError(f"static_schedules[{idx}] path string must not be empty")
                entry_path = Path(cleaned)
                if base_dir is not None and not entry_path.is_absolute():
                    normalized_entries.append(str((base_dir / entry_path).resolve()))
                else:
                    normalized_entries.append(cleaned)
            else:
                normalized_entries.append(entry)
        return normalized_entries

    @model_validator(mode="after")
    def _validate_kind_and_cmd(self) -> ScenarioSolverConfig:
        if self.kind == "cli":
            if not self.solver_cmd:
                raise ValueError("solver.kind='cli' requires a non-empty 'solver_cmd'")
        elif self.solver_cmd is not None:
            raise ValueError(
                f"solver_cmd is only permitted when solver.kind='cli', got kind={self.kind!r}"
            )
        return self


class RollingHorizonScenarioConfig(_ScenarioModel):
    """Rolling-horizon execution parameters and future demand configuration."""

    execution_buckets: NonBoolInt = Field(gt=0)
    num_steps: NonBoolInt | None = Field(default=None, gt=0)
    total_buckets: NonBoolInt | None = Field(default=None, gt=0)
    future_demand: (
        dict[NonEmptyStr, list[NonNegInt] | dict[NonEmptyStr, NonNegInt]]
        | list[dict[NonEmptyStr, list[NonNegInt] | dict[NonEmptyStr, NonNegInt]]]
        | None
    ) = None
    zero_pad_future_demand: bool = False

    @model_validator(mode="before")
    @classmethod
    def _normalize_steps_and_future_demand(cls, data: Any) -> Any:
        if not isinstance(data, Mapping):
            return data
        updated = copy.deepcopy(dict(data))
        if "steps" in updated:
            steps_val = updated.pop("steps")
            if "num_steps" in updated:
                num_steps_val = updated["num_steps"]
                if (
                    num_steps_val != steps_val
                    or type(num_steps_val) is not type(steps_val)
                ):
                    raise ValueError(
                        "Conflicting values specified for 'steps' and 'num_steps'"
                    )
            else:
                updated["num_steps"] = steps_val
        if "future_demand" in updated:
            updated["future_demand"] = _normalize_future_demand(updated["future_demand"])
        return updated

    @model_validator(mode="after")
    def _validate_step_stopping_rule(self) -> RollingHorizonScenarioConfig:
        if (self.num_steps is None) == (self.total_buckets is None):
            raise ValueError("Specify exactly one of 'num_steps' (or 'steps') or 'total_buckets'")
        return self


class ScenarioConfig(_ScenarioModel):
    """Top-level validated YAML scenario configuration."""

    schema_version: NonEmptyStr = "1.0"
    name: NonEmptyStr | None = None
    description: str | None = None
    mode: Literal["single_shot", "rolling_horizon"] | None = None
    inbound: InboundPayload
    reference_outbound: OutboundPayload | None = None
    rolling_horizon: RollingHorizonScenarioConfig | None = None
    solver: ScenarioSolverConfig = Field(default_factory=ScenarioSolverConfig)

    @model_validator(mode="before")
    @classmethod
    def _normalize_top_level_scenario(cls, data: Any) -> Any:
        if not isinstance(data, Mapping):
            return data
        updated = _promote_flat_inbound(copy.deepcopy(dict(data)))
        if isinstance(updated.get("inbound"), Mapping):
            updated["inbound"] = _normalize_inbound_mapping(updated["inbound"])
        if isinstance(updated.get("reference_outbound"), Mapping):
            updated["reference_outbound"] = _normalize_outbound_mapping(
                updated["reference_outbound"]
            )
        return updated

    @model_validator(mode="after")
    def _validate_mode_and_horizon(self) -> ScenarioConfig:
        if self.mode is None:
            self.mode = "rolling_horizon" if self.rolling_horizon is not None else "single_shot"

        if self.mode == "rolling_horizon" and self.rolling_horizon is None:
            raise ValueError("mode='rolling_horizon' requires a 'rolling_horizon' configuration")

        if self.mode == "single_shot" and self.rolling_horizon is not None:
            raise ValueError(
                "mode='single_shot' cannot be combined with a 'rolling_horizon' configuration"
            )

        if self.rolling_horizon is not None:
            t_max = self.inbound.horizon.t_max
            if self.rolling_horizon.execution_buckets > t_max:
                raise ValueError(
                    f"rolling_horizon.execution_buckets ({self.rolling_horizon.execution_buckets}) "
                    f"must be <= inbound.horizon.t_max ({t_max})"
                )
        return self


def _validate_bool_flag(value: Any, name: str) -> bool:
    """Validate that a loader boolean option is strictly a ``bool``."""
    if not isinstance(value, bool):
        raise ScenarioConfigError(f"{name} must be a bool, got {type(value).__name__}")
    return value


def load_scenario_dict(
    raw_data: Mapping[str, Any],
    *,
    enrich_inbound: bool = True,
    enrich_outbound: bool = True,
    base_dir: Path | None = None,
) -> ScenarioConfig:
    """Validate and optionally enrich a scenario mapping into a :class:`ScenarioConfig`."""
    _validate_bool_flag(enrich_inbound, "enrich_inbound")
    _validate_bool_flag(enrich_outbound, "enrich_outbound")

    if not isinstance(raw_data, Mapping):
        raise ScenarioConfigError(
            f"Scenario root must be a mapping, got {type(raw_data).__name__}"
        )

    resolved_base_dir: Path | None = None
    if base_dir is not None:
        if isinstance(base_dir, bytes) or not isinstance(base_dir, (str, os.PathLike)):
            raise ScenarioConfigError(
                f"base_dir must be a Path or None, got {type(base_dir).__name__}"
            )
        resolved_base_dir = Path(os.fspath(base_dir))

    try:
        prepared = _promote_flat_inbound(copy.deepcopy(dict(raw_data)))

        raw_inbound = prepared.get("inbound")
        if isinstance(raw_inbound, Mapping):
            norm_inbound = _normalize_inbound_mapping(raw_inbound)
            prepared["inbound"] = (
                enrich_inbound_payload(norm_inbound) if enrich_inbound else norm_inbound
            )
        elif isinstance(raw_inbound, InboundPayload):
            prepared["inbound"] = raw_inbound.model_copy(deep=True)

        raw_ref_outbound = prepared.get("reference_outbound")
        if isinstance(raw_ref_outbound, Mapping):
            norm_outbound = _normalize_outbound_mapping(raw_ref_outbound)
            prepared["reference_outbound"] = (
                enrich_outbound_payload(norm_outbound)
                if enrich_outbound
                else norm_outbound
            )
        elif isinstance(raw_ref_outbound, OutboundPayload):
            prepared["reference_outbound"] = raw_ref_outbound.model_copy(deep=True)

        raw_rh = prepared.get("rolling_horizon")
        if isinstance(raw_rh, Mapping):
            rh_dict = dict(raw_rh)
            if "future_demand" in rh_dict:
                rh_dict["future_demand"] = _normalize_future_demand(rh_dict["future_demand"])
            prepared["rolling_horizon"] = rh_dict

        return ScenarioConfig.model_validate(
            prepared,
            context={"base_dir": resolved_base_dir}
            if resolved_base_dir is not None
            else None,
        )
    except ScenarioConfigError:
        raise
    except (ValidationError, ValueError, TypeError) as exc:
        raise ScenarioConfigError(f"Invalid scenario configuration: {exc}") from exc


def load_scenario_yaml(
    yaml_text: str,
    *,
    enrich_inbound: bool = True,
    enrich_outbound: bool = True,
    base_dir: Path | None = None,
) -> ScenarioConfig:
    """Parse YAML text via ``yaml.safe_load`` and validate into :class:`ScenarioConfig`."""
    if not isinstance(yaml_text, str):
        raise ScenarioConfigError(
            f"yaml_text must be a str, got {type(yaml_text).__name__}"
        )

    try:
        parsed = yaml.safe_load(yaml_text)
    except yaml.YAMLError as exc:
        raise ScenarioConfigError(f"Malformed YAML scenario content: {exc}") from exc

    if parsed is None:
        raise ScenarioConfigError("Scenario YAML content is empty")
    if not isinstance(parsed, Mapping):
        raise ScenarioConfigError(
            f"Scenario YAML root must be a mapping/object, got {type(parsed).__name__}"
        )

    return load_scenario_dict(
        parsed,
        enrich_inbound=enrich_inbound,
        enrich_outbound=enrich_outbound,
        base_dir=base_dir,
    )


def load_scenario_file(
    path: str | os.PathLike[str],
    *,
    enrich_inbound: bool = True,
    enrich_outbound: bool = True,
) -> ScenarioConfig:
    """Load and validate a YAML-only (``.yaml``/``.yml``) scenario file (ADR-V4-14)."""
    if isinstance(path, (bytes, bytearray)) or not isinstance(path, (str, os.PathLike)):
        raise ScenarioConfigError(
            f"Scenario file path must be str or os.PathLike, got {type(path).__name__}"
        )

    raw_path = os.fspath(path)
    if not isinstance(raw_path, str) or not raw_path.strip():
        raise ScenarioConfigError("Scenario file path must not be empty")

    file_path = Path(raw_path)
    suffix = file_path.suffix.lower()
    if suffix not in ALLOWED_YAML_EXTENSIONS:
        raise ScenarioConfigError(
            f"Scenario files must use YAML format (.yaml or .yml per ADR-V4-14); "
            f"rejected {str(file_path)!r} (extension {suffix or '<none>'!r})"
        )

    if not file_path.exists():
        raise ScenarioConfigError(f"Scenario YAML file not found: {str(file_path)!r}")
    if file_path.is_dir():
        raise ScenarioConfigError(
            f"Scenario path is a directory, expected a YAML file: {str(file_path)!r}"
        )

    try:
        yaml_text = file_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ScenarioConfigError(
            f"Failed to read scenario YAML file {str(file_path)!r}: {exc}"
        ) from exc

    return load_scenario_yaml(
        yaml_text,
        enrich_inbound=enrich_inbound,
        enrich_outbound=enrich_outbound,
        base_dir=file_path.parent,
    )
