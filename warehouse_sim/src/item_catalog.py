"""External and procedural SKU catalog schema, fast YAML helpers, and path resolution."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal, Optional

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
