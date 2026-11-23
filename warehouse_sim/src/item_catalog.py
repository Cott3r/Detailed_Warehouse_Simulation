"""External and procedural SKU catalog schema, fast YAML helpers, and path resolution."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Literal, Optional

import numpy as np
import yaml
from pydantic import (
    BaseModel,
    Field,
    computed_field,
    field_validator,
    model_validator,
)

DEFAULT_CONFIG_DIR: Path = Path(__file__).resolve().parent.parent / "config"

_YAML_SAFE_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
_YAML_SAFE_DUMPER = getattr(yaml, "CDumper", yaml.SafeDumper)


def yaml_safe_load_fast(raw: str | Any) -> Any:
    """Parse YAML safely using libyaml CSafeLoader when available."""
    return yaml.load(raw, Loader=_YAML_SAFE_LOADER)


def yaml_safe_dump_fast(data: Any, *, sort_keys: bool = False) -> str:
    """Serialize data to YAML safely using libyaml CDumper when available."""
    return yaml.dump(
        data,
        Dumper=_YAML_SAFE_DUMPER,
        sort_keys=sort_keys,
        allow_unicode=True,
    )


class ConfigValidationError(ValueError):
    """Raised when warehouse configuration validation fails."""


class PKVConfig(BaseModel):
    version_code: str
    layers_per_pallet: int = Field(..., ge=1)
    cases_per_layer: int = Field(..., ge=1)
    case_length_m: float = Field(..., gt=0.0)
    case_width_m: float = Field(..., gt=0.0)
    case_height_m: float = Field(..., gt=0.0)
    robot_depalletizable: Optional[bool] = None
    robot_palletizable: bool = True

    @computed_field
    @property
    def case_volume_m3(self) -> float:
        return round(self.case_length_m * self.case_width_m * self.case_height_m, 6)


class ItemCatalogEntry(BaseModel):
    item_number: str
    name: str
    weight_kg_per_case: float = Field(..., gt=0.0)
    abc_class: Literal["A", "B", "C"] = "B"
    initial_high_bay_pallets: int = Field(default=20, ge=1)
    initial_picking_reserve_cases: int = Field(default=0, ge=0)
    default_pkv_code: str
    packaging_versions: list[PKVConfig] = Field(..., min_length=1)


def _reject_bool_value(value: Any, *, field_label: str) -> Any:
    if isinstance(value, bool):
        raise ValueError(f"Boolean values are not valid for {field_label}")
    return value


def _normalize_range_input(value: Any, *, reject_bool: bool, range_label: str) -> Any:
    if isinstance(value, BaseModel):
        if hasattr(value, "min") and hasattr(value, "max"):
            return {"min": getattr(value, "min"), "max": getattr(value, "max")}
        return value

    if isinstance(value, dict):
        if reject_bool:
            if "min" in value:
                _reject_bool_value(value["min"], field_label=f"{range_label}.min")
            if "max" in value:
                _reject_bool_value(value["max"], field_label=f"{range_label}.max")
        return value

    if isinstance(value, (list, tuple)):
        if len(value) != 2:
            raise ValueError(f"{range_label} sequence must have exactly 2 elements [min, max]")
        lo, hi = value[0], value[1]
        if reject_bool:
            _reject_bool_value(lo, field_label=f"{range_label}[0]")
            _reject_bool_value(hi, field_label=f"{range_label}[1]")
        return {"min": lo, "max": hi}

    if reject_bool:
        _reject_bool_value(value, field_label=range_label)
    return {"min": value, "max": value}


class PositiveFloatRangeSpec(BaseModel):
    """Inclusive positive float range accepting scalar, [min, max], or {min, max}."""

    min: float = Field(..., gt=0.0, allow_inf_nan=False)
    max: float = Field(..., gt=0.0, allow_inf_nan=False)

    @model_validator(mode="before")
    @classmethod
    def coerce_range(cls, value: Any) -> Any:
        if isinstance(value, cls):
            return value
        return _normalize_range_input(value, reject_bool=True, range_label="PositiveFloatRangeSpec")

    @model_validator(mode="after")
    def validate_bounds(self) -> PositiveFloatRangeSpec:
        if self.max < self.min:
            raise ValueError(f"max ({self.max}) must be >= min ({self.min})")
        return self


class IntRangeSpec(BaseModel):
    """Inclusive integer range accepting scalar, [min, max], or {min, max}."""

    min: int
    max: int

    @model_validator(mode="before")
    @classmethod
    def coerce_range(cls, value: Any) -> Any:
        if type(value) is cls:
            return value
        return _normalize_range_input(value, reject_bool=True, range_label=cls.__name__)

    @model_validator(mode="after")
    def validate_bounds(self) -> IntRangeSpec:
        if self.max < self.min:
            raise ValueError(f"max ({self.max}) must be >= min ({self.min})")
        return self


class PositiveIntRangeSpec(IntRangeSpec):
    """Inclusive integer range with min >= 1."""

    min: int = Field(..., ge=1)
    max: int = Field(..., ge=1)


class NonNegativeIntRangeSpec(IntRangeSpec):
    """Inclusive integer range with min >= 0."""

    min: int = Field(..., ge=0)
    max: int = Field(..., ge=0)


PositiveIntRange = PositiveIntRangeSpec
NonNegativeIntRange = NonNegativeIntRangeSpec


class ItemArchetypeSpec(BaseModel):
    """Parametric archetype template for generating procedural SKUs."""

    code: str
    name_prefix: str
    abc_class: Literal["A", "B", "C"] = "B"
    share_weight: float = Field(default=1.0, gt=0.0, allow_inf_nan=False)
    count: Optional[int] = Field(default=None, ge=1)
    weight_kg_per_case: PositiveFloatRangeSpec
    case_length_m: PositiveFloatRangeSpec
    case_width_m: PositiveFloatRangeSpec
    case_height_m: PositiveFloatRangeSpec
    layers_per_pallet: PositiveIntRangeSpec
    cases_per_layer: PositiveIntRangeSpec
    initial_high_bay_pallets: PositiveIntRangeSpec = Field(
        default_factory=lambda: PositiveIntRangeSpec(min=10, max=25)
    )
    initial_picking_reserve_cases: NonNegativeIntRangeSpec = Field(
        default_factory=lambda: NonNegativeIntRangeSpec(min=0, max=0)
    )
    initial_picking_reserve_prob: float = Field(default=1.0, ge=0.0, le=1.0, allow_inf_nan=False)
    robot_depalletizable: Optional[bool] = None
    robot_depalletizable_prob: Optional[float] = Field(default=None, ge=0.0, le=1.0, allow_inf_nan=False)
    robot_palletizable: bool = True

    @field_validator("code", "name_prefix")
    @classmethod
    def validate_non_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Field must not be blank")
        return stripped

    @field_validator("count", mode="before")
    @classmethod
    def reject_bool_count(cls, value: Any) -> Any:
        if value is not None:
            _reject_bool_value(value, field_label="count")
        return value

    @model_validator(mode="after")
    def validate_exclusive_fields(self) -> ItemArchetypeSpec:
        if self.count is not None and "share_weight" in self.model_fields_set:
            raise ValueError("Cannot set both 'count' and 'share_weight' on the same archetype")
        if self.robot_depalletizable_prob is not None and "robot_depalletizable" in self.model_fields_set:
            raise ValueError(
                "Cannot set both 'robot_depalletizable_prob' and 'robot_depalletizable' on the same archetype"
            )
        return self


class ProceduralCatalogConfig(BaseModel):
    """Deterministic procedural SKU generator specification."""

    seed: int = 42
    total_skus: int = Field(..., ge=1)
    sku_prefix: str = Field(default="SKU-", min_length=1)
    start_index: int = Field(default=1, ge=1)
    sku_zero_pad: int = Field(default=5, ge=1, le=12)
    pkv_prefix: str = Field(default="PKV-", min_length=1)
    max_total_initial_reserve_cases: Optional[int] = Field(default=None, ge=0)
    archetypes: list[ItemArchetypeSpec] = Field(..., min_length=1)

    @field_validator(
        "seed",
        "total_skus",
        "start_index",
        "sku_zero_pad",
        "max_total_initial_reserve_cases",
        mode="before",
    )
    @classmethod
    def reject_bool_integers(cls, value: Any) -> Any:
        if value is not None:
            _reject_bool_value(value, field_label="integer configuration field")
        return value

    @field_validator("sku_prefix", "pkv_prefix")
    @classmethod
    def validate_prefix_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Prefix must not be blank")
        return value

    @model_validator(mode="after")
    def validate_archetypes(self) -> ProceduralCatalogConfig:
        seen_codes: set[str] = set()
        fixed_sum = 0
        weighted_count = 0

        for arch in self.archetypes:
            if arch.code in seen_codes:
                raise ConfigValidationError(f"Duplicate archetype code: '{arch.code}'")
            seen_codes.add(arch.code)

            if arch.count is not None:
                fixed_sum += arch.count
            else:
                weighted_count += 1

        if fixed_sum > self.total_skus:
            raise ConfigValidationError(
                f"Sum of explicit archetype counts ({fixed_sum}) exceeds total_skus ({self.total_skus})"
            )

        if weighted_count == 0 and fixed_sum != self.total_skus:
            raise ConfigValidationError(
                f"Sum of explicit archetype counts ({fixed_sum}) must equal total_skus ({self.total_skus}) "
                f"when no weighted archetypes are present"
            )

        return self


class ItemCatalogFileSpec(BaseModel):
    """External SKU catalog YAML document supporting explicit items or procedural archetypes."""

    catalog_name: Optional[str] = None
    description: str = ""
    items: Optional[list[ItemCatalogEntry]] = None
    procedural: Optional[ProceduralCatalogConfig] = None

    @model_validator(mode="after")
    def validate_single_catalog_mode(self) -> ItemCatalogFileSpec:
        if self.items is not None and self.procedural is not None:
            raise ConfigValidationError("Catalog cannot define both 'items' and 'procedural'")
        if self.items is None and self.procedural is None:
            raise ConfigValidationError("Catalog must define either 'items' or 'procedural'")
        if self.items is not None and len(self.items) == 0:
            raise ConfigValidationError("Catalog 'items' list must not be empty")
        return self

    def resolve_items(self) -> tuple[list[ItemCatalogEntry], Optional[ProceduralCatalogConfig]]:
        """Resolve catalog into concrete ItemCatalogEntry objects and optional procedural spec."""
        if self.procedural is not None:
            return (generate_procedural_items(self.procedural), self.procedural)
        return (list(self.items or []), None)


def allocate_archetype_counts(spec: ProceduralCatalogConfig) -> list[int]:
    """Allocate exact integer SKU counts across archetypes using Hamilton largest-remainder apportionment."""
    counts: list[Optional[int]] = [arch.count for arch in spec.archetypes]
    fixed_sum = sum(c for c in counts if c is not None)
    weighted_indices = [idx for idx, c in enumerate(counts) if c is None]

    if not weighted_indices:
        allocated = [int(c) for c in counts if c is not None]
        if sum(allocated) != spec.total_skus:
            raise ConfigValidationError(
                f"Allocated archetype count {sum(allocated)} does not equal total_skus ({spec.total_skus})"
            )
        return allocated

    remaining = spec.total_skus - fixed_sum
    if remaining < 0:
        raise ConfigValidationError(
            f"Fixed archetype counts ({fixed_sum}) exceed total_skus ({spec.total_skus})"
        )

    result = [0 if c is None else int(c) for c in counts]
    if remaining == 0:
        return result

    total_weight = math.fsum(spec.archetypes[idx].share_weight for idx in weighted_indices)
    floors: list[int] = []
    remainders: list[tuple[float, int]] = []

    for idx in weighted_indices:
        exact = remaining * (spec.archetypes[idx].share_weight / total_weight)
        floor_val = math.floor(exact)
        floors.append(floor_val)
        remainders.append((exact - floor_val, idx))
        result[idx] = floor_val

    leftover = remaining - sum(floors)
    if leftover > 0:
        ordered = sorted(remainders, key=lambda pair: (-pair[0], pair[1]))
        for _, idx in ordered[:leftover]:
            result[idx] += 1
    elif leftover < 0:
        ordered = sorted(remainders, key=lambda pair: (pair[0], -pair[1]))
        for _, idx in ordered[:-leftover]:
            if result[idx] > 0:
                result[idx] -= 1

    if sum(result) != spec.total_skus or any(c < 0 for c in result):
        raise ConfigValidationError(
            f"Failed to allocate exactly {spec.total_skus} SKUs across archetypes: {result}"
        )
    return result


def _sample_float_list(
    rng: np.random.Generator,
    spec_range: PositiveFloatRangeSpec,
    count: int,
    *,
    decimals: int,
    min_floor: float,
) -> list[float]:
    if spec_range.min == spec_range.max:
        val = max(min_floor, round(float(spec_range.min), decimals))
        return [val] * count
    raw = rng.uniform(spec_range.min, spec_range.max, size=count)
    return np.maximum(min_floor, np.round(raw, decimals)).tolist()


def _sample_int_list(
    rng: np.random.Generator,
    spec_range: IntRangeSpec,
    count: int,
) -> list[int]:
    if spec_range.min == spec_range.max:
        return [int(spec_range.min)] * count
    return rng.integers(spec_range.min, spec_range.max + 1, size=count).tolist()


def generate_procedural_items(spec: ProceduralCatalogConfig) -> list[ItemCatalogEntry]:
    """Deterministically generate SKU entries from a procedural archetype catalog spec."""
    rng = np.random.Generator(np.random.PCG64(spec.seed))
    effective_pad = max(spec.sku_zero_pad, len(str(spec.start_index + spec.total_skus - 1)))
    counts = allocate_archetype_counts(spec)
    remaining_reserve_budget = spec.max_total_initial_reserve_cases

    items: list[ItemCatalogEntry] = []
    sku_cursor = spec.start_index

    for arch, count in zip(spec.archetypes, counts):
        if count <= 0:
            continue

        weights = _sample_float_list(
            rng, arch.weight_kg_per_case, count, decimals=2, min_floor=0.01
        )
        lengths = _sample_float_list(
            rng, arch.case_length_m, count, decimals=3, min_floor=0.001
        )
        widths = _sample_float_list(
            rng, arch.case_width_m, count, decimals=3, min_floor=0.001
        )
        heights = _sample_float_list(
            rng, arch.case_height_m, count, decimals=3, min_floor=0.001
        )
        layers_list = _sample_int_list(rng, arch.layers_per_pallet, count)
        cpl_list = _sample_int_list(rng, arch.cases_per_layer, count)
        pallets_list = _sample_int_list(rng, arch.initial_high_bay_pallets, count)

        if arch.initial_picking_reserve_prob <= 0.0 or arch.initial_picking_reserve_cases.max == 0:
            reserve_list = [0] * count
        else:
            reserve_arr = (
                np.full(count, arch.initial_picking_reserve_cases.min, dtype=np.int64)
                if arch.initial_picking_reserve_cases.min == arch.initial_picking_reserve_cases.max
                else rng.integers(
                    arch.initial_picking_reserve_cases.min,
                    arch.initial_picking_reserve_cases.max + 1,
                    size=count,
                )
            )
            if arch.initial_picking_reserve_prob < 1.0:
                mask = rng.random(count) < arch.initial_picking_reserve_prob
                reserve_arr = np.where(mask, reserve_arr, 0)
            reserve_list = reserve_arr.tolist()

        if arch.robot_depalletizable_prob is not None:
            if arch.robot_depalletizable_prob <= 0.0:
                depal_list: list[Optional[bool]] = [False] * count
            elif arch.robot_depalletizable_prob >= 1.0:
                depal_list = [True] * count
            else:
                depal_list = (rng.random(count) < arch.robot_depalletizable_prob).tolist()
        else:
            depal_list = [arch.robot_depalletizable] * count

        for i in range(count):
            reserve_cases = reserve_list[i]
            if remaining_reserve_budget is not None:
                if reserve_cases > remaining_reserve_budget:
                    reserve_cases = remaining_reserve_budget
                remaining_reserve_budget -= reserve_cases

            sku_suffix = f"{sku_cursor:0{effective_pad}d}"
            sku_cursor += 1
            item_number = f"{spec.sku_prefix}{sku_suffix}"
            name = f"{arch.name_prefix} {sku_suffix}"
            pkv_code = f"{spec.pkv_prefix}{sku_suffix}-A"

            pkv = PKVConfig(
                version_code=pkv_code,
                layers_per_pallet=layers_list[i],
                cases_per_layer=cpl_list[i],
                case_length_m=lengths[i],
                case_width_m=widths[i],
                case_height_m=heights[i],
                robot_depalletizable=depal_list[i],
                robot_palletizable=arch.robot_palletizable,
            )
            items.append(
                ItemCatalogEntry(
                    item_number=item_number,
                    name=name,
                    weight_kg_per_case=weights[i],
                    abc_class=arch.abc_class,
                    initial_high_bay_pallets=pallets_list[i],
                    initial_picking_reserve_cases=reserve_cases,
                    default_pkv_code=pkv_code,
                    packaging_versions=[pkv],
                )
            )

    return items


def resolve_catalog_path(catalog_file: str | Path, base_dir: Optional[Path] = None) -> Path:
    """Resolve an external catalog path, checking base_dir (or CWD) before DEFAULT_CONFIG_DIR."""
    raw_str = str(catalog_file).strip()
    if not raw_str:
        raise FileNotFoundError("Item catalog path must not be empty")

    raw_path = Path(catalog_file)
    if raw_path.is_absolute():
        if raw_path.is_file():
            return raw_path.resolve()
        raise FileNotFoundError(f"Item catalog file not found: {raw_path}")

    candidates: list[Path] = []
    if base_dir is not None:
        candidates.append(Path(base_dir) / raw_path)
    else:
        candidates.append(Path.cwd() / raw_path)

    default_candidate = DEFAULT_CONFIG_DIR / raw_path
    if default_candidate not in candidates:
        candidates.append(default_candidate)

    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()

    searched = ", ".join(str(c) for c in candidates)
    raise FileNotFoundError(f"Item catalog file '{catalog_file}' not found (searched: {searched})")


def load_item_catalog_file(
    catalog_path: str | Path,
    base_dir: Optional[Path] = None,
) -> ItemCatalogFileSpec:
    """Load, parse, and validate an external SKU catalog YAML file."""
    resolved_path = resolve_catalog_path(catalog_path, base_dir=base_dir)
    with resolved_path.open("r", encoding="utf-8") as f:
        data = yaml_safe_load_fast(f)

    if not isinstance(data, dict):
        raise ConfigValidationError(
            f"Invalid YAML content in catalog {resolved_path}: expected a dictionary"
        )

    return ItemCatalogFileSpec.model_validate(data)
