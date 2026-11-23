"""Pydantic configuration schema and loader for warehouse profiles."""

from __future__ import annotations

from itertools import chain
from pathlib import Path
from typing import Any, Literal, Optional

import yaml
from pydantic import (
    BaseModel,
    Field,
    PrivateAttr,
    TypeAdapter,
    computed_field,
    field_validator,
    model_validator,
)

_BOOL_ADAPTER = TypeAdapter(bool)


class ConfigValidationError(ValueError):
    """Raised when warehouse configuration validation fails."""


class ClockConfig(BaseModel):
    initial_speed_multiplier: float = Field(default=1.0, ge=0.1, le=10000.0)
    scheduler_tick_interval_sim_s: float = Field(default=5.0, gt=0.0, le=60.0)
    max_batch_window_wall_ms: float = Field(default=50.0, gt=1.0, le=500.0)
    checkpoint_interval_sim_s: float = Field(
        default=300.0,
        gt=0.0,
        description="Virtual-time interval between automatic SimulationCheckpoint snapshots",
    )
    max_retained_auto_checkpoints: int = Field(
        default=64,
        ge=1,
        description="Maximum rolling AUTO checkpoints retained per state",
    )
    enable_auto_checkpoints: bool = Field(
        default=False,
        description="Whether automatic periodic checkpoint snapshots are scheduled and created during simulation",
    )


class StorageConfig(BaseModel):
    picking_reserve_max_trays: int = Field(
        ...,
        gt=0,
        description="Strict finite tray capacity of Picking Reserve",
    )
    high_bay_infinite: bool = Field(default=True, frozen=True)
    shipping_buffer_infinite: bool = Field(default=True, frozen=True)
    target_hours_of_supply: float = Field(default=2.0, gt=0.0)


class RepackingStationGroupConfig(BaseModel):
    count: int = Field(..., ge=0)
    operator_type: Literal["ROBOT", "WORKER"]
    time_per_layer_s: float = Field(..., gt=0.0)


class PickingStationGroupConfig(BaseModel):
    count: int = Field(..., ge=1)
    operator_type: Literal["ROBOT"] = "ROBOT"
    time_per_case_s: float = Field(..., gt=0.0)


class StationsConfig(BaseModel):
    repacking_robot: RepackingStationGroupConfig
    repacking_worker: RepackingStationGroupConfig
    picking_robot: PickingStationGroupConfig
    global_robot_compatibility_rate: float = Field(default=0.85, ge=0.0, le=1.0)

    @property
    def total_repacking_stations(self) -> int:
        return self.repacking_robot.count + self.repacking_worker.count


class TransportDurationsConfig(BaseModel):
    high_bay_to_repacking_s: float = Field(..., gt=0.0)
    repacking_to_high_bay_s: float = Field(..., gt=0.0)
    repacking_to_picking_reserve_s: float = Field(..., gt=0.0)
    picking_reserve_to_picking_s: float = Field(..., gt=0.0)
    picking_to_shipping_buffer_s: float = Field(..., gt=0.0)
    corridor_b_paths: Optional[int] = Field(
        default=None,
        ge=1,
        description="Number of parallel movement paths for Corridor B (Repacking -> Picking Reserve). Defaults to total repacking stations.",
    )
    corridor_c_paths: Optional[int] = Field(
        default=None,
        ge=1,
        description="Number of parallel movement paths for Corridor C (Picking Reserve -> Picking). Defaults to picking_robot.count.",
    )


class LoadingAidConfig(BaseModel):
    code: str
    aid_type: Literal["PALLET", "TRAY"]
    tare_weight_kg: float = Field(..., ge=0.0)
    own_volume_m3: float = Field(..., gt=0.0)


class CubatureConfig(BaseModel):
    name: str
    loading_aid_code: str
    max_base_area_m2: float = Field(..., gt=0.0)
    max_height_m: float = Field(..., gt=0.0)
    max_total_volume_m3: float = Field(..., gt=0.0)
    max_load_volume_m3: float = Field(..., gt=0.0)
    max_weight_kg: float = Field(..., gt=0.0)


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


class ExactOrderLineSpec(BaseModel):
    """Exact line specification for a single SKU and case quantity."""

    item_number: str = Field(..., min_length=1)
    cases_needed: int = Field(..., ge=1)

    @field_validator("item_number")
    @classmethod
    def validate_item_number_not_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("item_number must not be blank")
        return stripped


class ExactOrderSpec(BaseModel):
    """Exact specification for a single picking order."""

    lines: list[ExactOrderLineSpec] = Field(..., min_length=1)
    simultaneous_items_picked: Optional[int] = Field(default=None, ge=1)
    planned_start_lead_time_s: Optional[float] = Field(default=None, ge=0.0)
    staging_slack_time_s: Optional[float] = Field(default=None, gt=0.0)


class PIOGeneratorConfig(BaseModel):
    strategy_name: str = Field(default="statistical_multi_sku")
    random_seed: int = Field(default=42)
    avg_items_needed_per_order: float = Field(..., gt=0.0)
    sku_count_distribution: Literal["POISSON", "NORMAL", "FIXED"] = "POISSON"
    avg_cases_per_item: float = Field(default=4.0, gt=0.0)
    cases_per_item_distribution: Literal["POISSON", "NORMAL", "UNIFORM", "FIXED"] = "POISSON"
    simultaneous_items_picked: int = Field(default=3, ge=1)
    order_arrival_interval_s: float = Field(default=120.0, gt=0.0)
    planned_start_lead_time_s: float = Field(default=600.0, ge=0.0)
    staging_slack_time_s: float = Field(default=1800.0, gt=0.0)
    target_outbound_cubature: str = Field(default="CUB-EURO-PALLET-STD")
    custom_options: dict[str, Any] = Field(default_factory=dict)
    auto_generate_pios: bool = Field(default=True)
    auto_wave_batch_size: Optional[int] = Field(default=None, ge=1)
    auto_mode: Literal["statistical", "exact_repeat", "exact_queue"] = Field(default="statistical")
    exact_orders: list[ExactOrderSpec] = Field(default_factory=list)
    exact_wave_queue: list[list[ExactOrderSpec]] = Field(default_factory=list)
    queue_exhausted_behavior: Literal["stop", "fallback_statistical"] = Field(default="stop")

    _synced_legacy_auto_opt: Optional[bool] = PrivateAttr(default=None)

    @model_validator(mode="after")
    def validate_and_sync_pio_options(self) -> PIOGeneratorConfig:
        if "auto_generate_pios" in self.custom_options:
            parsed_bool = _BOOL_ADAPTER.validate_python(self.custom_options["auto_generate_pios"])
            if "auto_generate_pios" not in self.model_fields_set:
                self.auto_generate_pios = parsed_bool
            else:
                self.custom_options = {
                    **self.custom_options,
                    "auto_generate_pios": self.auto_generate_pios,
                }
            self._synced_legacy_auto_opt = bool(self.auto_generate_pios)
        else:
            self._synced_legacy_auto_opt = None

        if any(len(wave) == 0 for wave in self.exact_wave_queue):
            raise ValueError("exact_wave_queue must not contain empty waves")

        if self.auto_generate_pios:
            if self.auto_mode == "exact_repeat" and not self.exact_orders:
                raise ValueError(
                    "auto_mode='exact_repeat' requires non-empty exact_orders when auto_generate_pios is True"
                )
            if self.auto_mode == "exact_queue" and not self.exact_wave_queue:
                raise ValueError(
                    "auto_mode='exact_queue' requires non-empty exact_wave_queue when auto_generate_pios is True"
                )

        return self

    def effective_auto_generate_pios(self) -> bool:
        """Resolve effective auto_generate_pios honoring post-load custom_options mutations."""
        if "auto_generate_pios" in self.custom_options:
            parsed_custom = _BOOL_ADAPTER.validate_python(self.custom_options["auto_generate_pios"])
            if parsed_custom != self._synced_legacy_auto_opt:
                return parsed_custom
        return bool(self.auto_generate_pios)


class WarehouseConfig(BaseModel):
    profile_name: str
    description: str = ""
    clock: ClockConfig
    storage: StorageConfig
    stations: StationsConfig
    transport: TransportDurationsConfig
    loading_aids: list[LoadingAidConfig]
    cubatures: list[CubatureConfig]
    items: list[ItemCatalogEntry]
    pio_generator: PIOGeneratorConfig

    @model_validator(mode="after")
    def validate_cross_field_rules(self) -> WarehouseConfig:
        # 1. Picking reserve initial capacity guard
        total_initial_cases = sum(item.initial_picking_reserve_cases for item in self.items)
        if total_initial_cases > self.storage.picking_reserve_max_trays:
            raise ConfigValidationError(
                f"Total initial picking reserve cases ({total_initial_cases}) exceeds "
                f"storage.picking_reserve_max_trays ({self.storage.picking_reserve_max_trays})"
            )

        # Build aid lookup map
        aid_map = {aid.code: aid for aid in self.loading_aids}

        # 2. Cubature consistency
        cubature_map = {}
        for cub in self.cubatures:
            if cub.name in cubature_map:
                raise ConfigValidationError(f"Duplicate cubature name: '{cub.name}'")
            cubature_map[cub.name] = cub

            if cub.loading_aid_code not in aid_map:
                raise ConfigValidationError(
                    f"Cubature '{cub.name}' references unknown loading aid '{cub.loading_aid_code}'"
                )

            aid = aid_map[cub.loading_aid_code]
            if cub.max_load_volume_m3 + aid.own_volume_m3 > cub.max_total_volume_m3 + 1e-6:
                raise ConfigValidationError(
                    f"Cubature '{cub.name}' volume overflow: max_load_volume_m3 ({cub.max_load_volume_m3}) "
                    f"+ own_volume_m3 ({aid.own_volume_m3}) > max_total_volume_m3 ({cub.max_total_volume_m3})"
                )

        # 3. Target outbound cubature exists
        target_cub = self.pio_generator.target_outbound_cubature
        if target_cub not in cubature_map:
            raise ConfigValidationError(
                f"Target outbound cubature '{target_cub}' not found in defined cubatures"
            )

        # 4. SKU PKV resolution and cubature compatibility
        # Find default tray cubature (if any) and default pallet cubature
        pallet_cubatures = [
            cub for cub in self.cubatures
            if aid_map[cub.loading_aid_code].aid_type == "PALLET"
        ]
        tray_cubatures = [
            cub for cub in self.cubatures
            if aid_map[cub.loading_aid_code].aid_type == "TRAY"
        ]

        for item in self.items:
            pkv_codes = {pkv.version_code for pkv in item.packaging_versions}
            if item.default_pkv_code not in pkv_codes:
                raise ConfigValidationError(
                    f"Item '{item.item_number}' default_pkv_code '{item.default_pkv_code}' "
                    f"not in packaging versions {list(pkv_codes)}"
                )

            for pkv in item.packaging_versions:
                case_vol = pkv.case_volume_m3
                # If tray cubatures exist, check that case fits within at least one tray cubature
                if tray_cubatures:
                    fits_tray = any(case_vol <= tc.max_load_volume_m3 + 1e-6 for tc in tray_cubatures)
                    if not fits_tray:
                        raise ConfigValidationError(
                            f"Case volume {case_vol} m3 for SKU '{item.item_number}' PKV '{pkv.version_code}' "
                            f"exceeds max_load_volume_m3 of all tray cubatures"
                        )

                # Check that full pallet volume does not exceed pallet cubature
                full_pallet_vol = pkv.layers_per_pallet * pkv.cases_per_layer * case_vol
                if pallet_cubatures:
                    fits_pallet = any(full_pallet_vol <= pc.max_load_volume_m3 + 1e-6 for pc in pallet_cubatures)
                    if not fits_pallet:
                        raise ConfigValidationError(
                            f"Full pallet volume {full_pallet_vol:.4f} m3 for SKU '{item.item_number}' "
                            f"PKV '{pkv.version_code}' exceeds max_load_volume_m3 of all pallet cubatures"
                        )

        # 5. Exact order SKU and single-case target cubature validation
        if self.pio_generator.exact_orders or self.pio_generator.exact_wave_queue:
            item_map = {item.item_number: item for item in self.items}
            default_pkv_by_item = {
                item.item_number: next(
                    pkv
                    for pkv in item.packaging_versions
                    if pkv.version_code == item.default_pkv_code
                )
                for item in self.items
            }
            target_cubature = cubature_map[target_cub]

            for order_spec in chain(
                self.pio_generator.exact_orders, *self.pio_generator.exact_wave_queue
            ):
                for line in order_spec.lines:
                    if line.item_number not in item_map:
                        raise ConfigValidationError(
                            f"Exact order references unknown SKU '{line.item_number}'"
                        )
                    item = item_map[line.item_number]
                    default_pkv = default_pkv_by_item[line.item_number]
                    if item.weight_kg_per_case > target_cubature.max_weight_kg + 1e-6:
                        raise ConfigValidationError(
                            f"Exact order SKU '{line.item_number}' single-case weight "
                            f"({item.weight_kg_per_case} kg) exceeds target outbound cubature "
                            f"'{target_cubature.name}' max_weight_kg ({target_cubature.max_weight_kg} kg)"
                        )
                    if default_pkv.case_volume_m3 > target_cubature.max_load_volume_m3 + 1e-6:
                        raise ConfigValidationError(
                            f"Exact order SKU '{line.item_number}' single-case volume "
                            f"({default_pkv.case_volume_m3} m3) exceeds target outbound cubature "
                            f"'{target_cubature.name}' max_load_volume_m3 ({target_cubature.max_load_volume_m3} m3)"
                        )

        # 6. Station fleet viability
        total_repacking = self.stations.total_repacking_stations
        if total_repacking < 1:
            raise ConfigValidationError("At least one repacking station (robot or worker) must be configured")

        if self.stations.repacking_worker.count == 0:
            if self.stations.global_robot_compatibility_rate < 1.0:
                raise ConfigValidationError(
                    "Zero repacking workers requires global_robot_compatibility_rate == 1.0"
                )
            for item in self.items:
                for pkv in item.packaging_versions:
                    if pkv.robot_depalletizable is False:
                        raise ConfigValidationError(
                            f"Zero repacking workers configured, but SKU '{item.item_number}' "
                            f"PKV '{pkv.version_code}' has robot_depalletizable == False"
                        )

        # 7. Default corridor_b_paths and corridor_c_paths to station counts if omitted
        if self.transport.corridor_b_paths is None:
            self.transport.corridor_b_paths = self.stations.total_repacking_stations
        if self.transport.corridor_c_paths is None:
            self.transport.corridor_c_paths = self.stations.picking_robot.count

        return self

    @property
    def corridor_b_paths(self) -> int:
        return self.transport.corridor_b_paths or self.stations.total_repacking_stations

    @property
    def corridor_c_paths(self) -> int:
        return self.transport.corridor_c_paths or self.stations.picking_robot.count


def load_warehouse_config(yaml_path: str | Path) -> WarehouseConfig:
    """Load, parse, and validate a WarehouseConfig from a YAML file."""
    path = Path(yaml_path)
    if not path.is_file():
        raise FileNotFoundError(f"Configuration file not found: {path}")

    with path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    if not isinstance(data, dict):
        raise ConfigValidationError(f"Invalid YAML content in {path}: expected a dictionary")

    return WarehouseConfig.model_validate(data)
