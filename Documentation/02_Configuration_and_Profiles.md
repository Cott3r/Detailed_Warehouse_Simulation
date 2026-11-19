# YAML Configuration Schema & Profile Management (`config_schema.py` & `config/*.yaml`)

## 1. Overview & Objective
- **Summary:** Defines the Pydantic v2 configuration schema (`warehouse_sim/src/config_schema.py`) and reference YAML profile specifications (`warehouse_sim/config/default_warehouse.yaml` and `warehouse_sim/config/high_throughput_warehouse.yaml`) that parameterize storage capacities, station fleets, transport matrix durations, item/PKV catalogs, initial inventory seeding, simulation clock speeds, and extensible/exact Picking Order (PIO) generation rules (`statistical`, `exact_repeat`, `exact_queue`).
- **Scope:**
  - **Included:** Pydantic validation models (`WarehouseConfig`, `StorageConfig`, `StationsConfig`, `TransportDurationsConfig`, `ItemCatalogEntry`, `PKVConfig`, `LoadingAidConfig`, `CubatureConfig`, `ExactOrderLineSpec`, `ExactOrderSpec`, `PIOGeneratorConfig`, `ClockConfig`), cross-field validators (including Rule 5 exact-order validation and legacy `custom_options['auto_generate_pios']` synchronization), YAML examples for exact/queued modes, and complete reference configurations for `default_warehouse.yaml` and `high_throughput_warehouse.yaml`.
  - **Out of Scope:** Runtime order generation algorithms (covered in [03_Picking_Order_Generator.md](./03_Picking_Order_Generator.md)) and database persistence implementation (covered in [01_Domain_Models_and_Persistence.md](./01_Domain_Models_and_Persistence.md)).
- **Related Docs:**
  - [README.md](./README.md)
  - [01_Domain_Models_and_Persistence.md](./01_Domain_Models_and_Persistence.md)
  - [03_Picking_Order_Generator.md](./03_Picking_Order_Generator.md)
  - [04_Simulation_Clock_and_Engine.md](./04_Simulation_Clock_and_Engine.md)

## 2. Architectural Impact & Integration
- **Affected Components:**
  - `warehouse_sim/src/config_schema.py`: Parses raw YAML dictionaries via `PyYAML` (`yaml.safe_load`) into strongly-typed Pydantic v2 models.
  - `warehouse_sim/config/default_warehouse.yaml` & `warehouse_sim/config/high_throughput_warehouse.yaml`: Baseline and high-volume warehouse configuration profiles.
  - `warehouse_sim/src/services/sim_service.py`: Computes a deterministic SHA-256 `config_hash` from the normalized configuration to bind each profile to its isolated `SimulationProfile` and `SimulationState` records in SQLite.
- **System Flow:**
  1. **YAML Ingestion:** `load_warehouse_config(yaml_path: str | Path) -> WarehouseConfig` reads the YAML file and validates syntax, types, and `PIOGeneratorConfig` options (`validate_and_sync_pio_options()`).
  2. **Cross-Entity Validation:** `@model_validator(mode="after")` verifies picking reserve seeding bounds, cubature integrity, target outbound cubature existence, SKU PKV & tray/pallet compatibility, exact-order SKU/cubature validation (Rule 5), station fleet viability, and default `corridor_c_paths` fallback.
  3. **Database Seeding:** When initializing a new `SimulationState` from a `WarehouseConfig`, the bootstrapper creates `StorageArea`, `RepackingStation`, `LoadingAid`, `LoadingUnitCubature`, `Item`, `PackagingVersion`, and initial `HIGH_BAY_RESERVE` pallet / `PICKING_RESERVE` tray `LoadingUnit` records inside a single transaction, alongside serializing `pio_generator` into `SimulationState.pio_config_json`.

## 3. Technical Design
- **Data Models & Schemas:**
  - **Pydantic Configuration Hierarchy (`warehouse_sim/src/config_schema.py`):**

    ```python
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
        picking_reserve_max_trays: int = Field(..., gt=0, description="Strict finite tray capacity of Picking Reserve")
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

    class TransportDurationsConfig(BaseModel):
        high_bay_to_repacking_s: float = Field(..., gt=0.0)
        repacking_to_high_bay_s: float = Field(..., gt=0.0)
        repacking_to_picking_reserve_s: float = Field(..., gt=0.0)
        picking_reserve_to_picking_s: float = Field(..., gt=0.0)
        picking_to_shipping_buffer_s: float = Field(..., gt=0.0)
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
        item_number: str = Field(..., min_length=1)
        cases_needed: int = Field(..., ge=1)

        @field_validator("item_number")
        @classmethod
        def validate_item_number_not_blank(cls, value: str) -> str:
            """Strips surrounding whitespace and rejects blank item_number values."""
            stripped = value.strip()
            if not stripped:
                raise ValueError("item_number must not be blank")
            return stripped

    class ExactOrderSpec(BaseModel):
        lines: list[ExactOrderLineSpec] = Field(..., min_length=1)
        simultaneous_items_picked: Optional[int] = Field(default=None, ge=1)
        planned_start_lead_time_s: Optional[float] = Field(default=None, ge=0.0)
        staging_slack_time_s: Optional[float] = Field(default=None, gt=0.0)

    class PIOGeneratorConfig(BaseModel):
        strategy_name: str = Field(default="statistical_multi_sku")
        random_seed: int = Field(default=42, description="Deterministic integer seed for PCG64 PRNG initialization")
        avg_items_needed_per_order: float = Field(..., gt=0.0, description="Mean distinct SKUs per PIO")
        sku_count_distribution: Literal["POISSON", "NORMAL", "FIXED"] = "POISSON"
        avg_cases_per_item: float = Field(default=4.0, gt=0.0)
        cases_per_item_distribution: Literal["POISSON", "NORMAL", "UNIFORM", "FIXED"] = "POISSON"
        simultaneous_items_picked: int = Field(default=3, ge=1, description="Concurrency/batching factor for simultaneous order/item release")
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

        @model_validator(mode="after")
        def validate_and_sync_pio_options(self) -> "PIOGeneratorConfig": ...

        def effective_auto_generate_pios(self) -> bool:
            """Resolve effective auto_generate_pios honoring post-load custom_options mutations."""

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
    ```

  - **YAML Examples (`v5.0` Exact & Queued Profiles):**
    - **`exact_repeat` mode** (repeats the configured exact order list every `order_arrival_interval_s`):
      ```yaml
      pio_generator:
        strategy_name: statistical_multi_sku
        random_seed: 42
        avg_items_needed_per_order: 4.0
        auto_generate_pios: true
        auto_mode: exact_repeat
        order_arrival_interval_s: 180.0
        exact_orders:
          - planned_start_lead_time_s: 300.0
            staging_slack_time_s: 900.0
            lines:
              - item_number: SKU-001
                cases_needed: 4
              - item_number: SKU-002
                cases_needed: 2
      ```
    - **`exact_queue` mode** (consumes one inner wave per interval until exhausted, then stops or falls back to statistical):
      ```yaml
      pio_generator:
        strategy_name: statistical_multi_sku
        random_seed: 42
        avg_items_needed_per_order: 4.0
        auto_generate_pios: true
        auto_mode: exact_queue
        auto_wave_batch_size: 2
        queue_exhausted_behavior: fallback_statistical  # or "stop"
        exact_wave_queue:
          - # Wave 0
            - lines:
                - item_number: SKU-001
                  cases_needed: 3
          - # Wave 1
            - lines:
                - item_number: SKU-002
                  cases_needed: 5
                - item_number: SKU-003
                  cases_needed: 1
      ```

- **Interfaces & Contracts:**
  - **Reference Profile Specifications (`config/default_warehouse.yaml` vs. `config/high_throughput_warehouse.yaml`):**

    | Parameter | `default_warehouse.yaml` | `high_throughput_warehouse.yaml` |
    | :--- | :--- | :--- |
    | `profile_name` | `"default_warehouse"` | `"high_throughput_warehouse"` |
    | `clock.initial_speed_multiplier` | `1.0` | `100.0` |
    | `storage.picking_reserve_max_trays` | `500` | `5000` |
    | `stations.repacking_robot` | `count: 2`, `time_per_layer_s: 25.0` | `count: 8`, `time_per_layer_s: 15.0` |
    | `stations.repacking_worker` | `count: 1`, `time_per_layer_s: 45.0` | `count: 3`, `time_per_layer_s: 35.0` |
    | `stations.picking_robot` | `count: 2`, `time_per_case_s: 8.0` | `count: 10`, `time_per_case_s: 5.0` |
    | `stations.global_robot_compatibility_rate` | `0.80` | `0.92` |
    | `transport.high_bay_to_repacking_s` | `60.0` | `35.0` |
    | `transport.repacking_to_picking_reserve_s` | `30.0` | `15.0` |
    | `transport.picking_reserve_to_picking_s` | `20.0` | `10.0` |
    | `pio_generator.avg_items_needed_per_order` | `4.0` | `8.0` |
    | `pio_generator.avg_cases_per_item` | `3.0` | `5.0` |
    | `pio_generator.simultaneous_items_picked` | `2` | `6` |
    | `pio_generator.order_arrival_interval_s` | `180.0` | `30.0` |

- **Core Logic & Rules:**
  - **Rule 1 — Initial Picking Reserve Seeding Guard:** The sum of `initial_picking_reserve_cases` across all `items` in the YAML configuration must be strictly less than or equal to `storage.picking_reserve_max_trays`.
  - **Rule 2 & 3 — Cubature Consistency & Target Outbound Cubature:** Every `CubatureConfig` must satisfy `max_load_volume_m3 + loading_aid.own_volume_m3 <= max_total_volume_m3 + 1e-6`, `target_outbound_cubature` must resolve to an existing `CubatureConfig`, and any single-case tray cubature must accommodate the largest case volume defined in `items[*].packaging_versions`.
  - **Rule 4 — Full Pallet Volume Check:** For every `PKVConfig`, `layers_per_pallet * cases_per_layer * (case_length_m * case_width_m * case_height_m)` must not exceed the source pallet cubature's `max_load_volume_m3 + 1e-6`.
  - **Rule 5 — Exact Order SKU & Single-Case Target Cubature Validation:** Across all `ExactOrderSpec` entries in `pio_generator.exact_orders` and every wave in `pio_generator.exact_wave_queue`:
    - Every `line.item_number` must exist in `items`.
    - For the item's `default_pkv_code`, `item.weight_kg_per_case <= target_cubature.max_weight_kg + 1e-6` and `default_pkv.case_volume_m3 <= target_cubature.max_load_volume_m3 + 1e-6`.
  - **PIO Option Sync & Queue Constraints (`validate_and_sync_pio_options()` & `effective_auto_generate_pios()`):**
    - Legacy `custom_options["auto_generate_pios"]` values (booleans or string flags such as `"false"`) are parsed via `TypeAdapter(bool)`. If `auto_generate_pios` was not explicitly supplied in `model_fields_set`, `self.auto_generate_pios` is initialized from `custom_options["auto_generate_pios"]`; otherwise `custom_options["auto_generate_pios"]` is updated to match `self.auto_generate_pios`. Post-load mutations to `custom_options["auto_generate_pios"]` remain honored via `effective_auto_generate_pios()`.
    - `exact_wave_queue` must not contain any empty inner wave list (`len(wave) == 0` raises `ValidationError`).
    - When `auto_generate_pios` is `True`, `auto_mode == "exact_repeat"` requires non-empty `exact_orders`, and `auto_mode == "exact_queue"` requires non-empty `exact_wave_queue`.
  - **Rule 7 — Default `corridor_c_paths` Resolution:** When `transport.corridor_c_paths` is `None`, `WarehouseConfig.validate_cross_field_rules()` defaults it to `stations.picking_robot.count`.

## 4. Edge Cases & Error Handling
- **Boundary Conditions:**
  - **Zero Robot Repacking Stations (`repacking_robot.count == 0`):** Allowed only if `repacking_worker.count >= 1`. Conversely, if `repacking_worker.count == 0` and any item has `robot_depalletizable == False` (or `global_robot_compatibility_rate < 1.0`), validation raises a `ConfigValidationError` because non-robot-compatible LUs could never be repacked.
  - **Disabled Automatic Waves (`auto_generate_pios: false` or `custom_options.auto_generate_pios: false`):** Valid even when `auto_mode` is `"exact_repeat"` or `"exact_queue"` with empty exact lists (used when operating purely via manual `trigger_pio_batch` calls or preparing exact definitions before toggling auto-generation on).
- **Failure Modes:**
  - **Profile Hash Mismatch on Reload:** If a user modifies `default_warehouse.yaml` on disk and attempts to resume an existing saved state created under an older schema/topology of `"default_warehouse"`, `SimulationManager` detects the `config_hash` difference and prompts/requires either creating a new `SimulationState` or running under the snapshot's stored `config_yaml`.
  - **Invalid Exact Orders:** Blank `item_number`, empty `lines`, empty inner wave in `exact_wave_queue`, unknown `item_number`, or single-case cubature/weight overflow raises `pydantic.ValidationError` / `ConfigValidationError` on load.

## 5. Verification & Acceptance Criteria
- **Testable Conditions:**
  - Parsing both `warehouse_sim/config/default_warehouse.yaml` and `warehouse_sim/config/high_throughput_warehouse.yaml` returns valid `WarehouseConfig` instances with zero validation errors and backward-compatible `v5.0` defaults (`auto_generate_pios=True`, `auto_mode="statistical"`, `auto_wave_batch_size=None`).
  - Setting `picking_reserve_max_trays: 50` while configuring `initial_picking_reserve_cases` summing to `60` raises a `pydantic.ValidationError` during `WarehouseConfig` instantiation.
  - Defining a `CubatureConfig` where `max_load_volume_m3 > max_total_volume_m3` raises a `pydantic.ValidationError`.
  - Loading YAML or dict configs with `auto_mode="exact_repeat"` + empty `exact_orders` (while `auto_generate_pios=True`), empty inner waves in `exact_wave_queue`, unknown exact SKUs, or single-case weight/volume exceeding `target_outbound_cubature` raises `pydantic.ValidationError` / `ConfigValidationError`.

