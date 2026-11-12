# YAML Configuration Schema & Profile Management (`config_schema.py` & `config/*.yaml`)

## 1. Overview & Objective
- **Summary:** Defines the Pydantic v2 configuration schema (`src/config_schema.py`) and reference YAML profile specifications (`config/default_warehouse.yaml` and `config/high_throughput_warehouse.yaml`) that parameterize storage capacities, station fleets, transport matrix durations, item/PKV catalogs, initial inventory seeding, simulation clock speeds, and extensible Picking Order (PIO) generation rules.
- **Scope:**
  - **Included:** Pydantic validation models (`WarehouseConfig`, `StorageConfig`, `StationsConfig`, `TransportMatrixConfig`, `ItemCatalogEntry`, `PKVConfig`, `LoadingAidConfig`, `CubatureConfig`, `PIOGeneratorConfig`, `ClockConfig`), cross-field validators, and complete reference configurations for `default_warehouse.yaml` and `high_throughput_warehouse.yaml`.
  - **Out of Scope:** Runtime order generation algorithms (covered in [03_Picking_Order_Generator.md](./03_Picking_Order_Generator.md)) and database persistence implementation (covered in [01_Domain_Models_and_Persistence.md](./01_Domain_Models_and_Persistence.md)).
- **Related Docs:**
  - [README.md](./README.md)
  - [01_Domain_Models_and_Persistence.md](./01_Domain_Models_and_Persistence.md)
  - [03_Picking_Order_Generator.md](./03_Picking_Order_Generator.md)
  - [04_Simulation_Clock_and_Engine.md](./04_Simulation_Clock_and_Engine.md)

## 2. Architectural Impact & Integration
- **Affected Components:**
  - `src/config_schema.py`: Parses raw YAML dictionaries via `PyYAML` (`yaml.safe_load`) into strongly-typed Pydantic v2 models.
  - `config/default_warehouse.yaml` & `config/high_throughput_warehouse.yaml`: Baseline and high-volume warehouse configuration profiles.
  - `src/services/sim_service.py`: Computes a deterministic SHA-256 `config_hash` from the normalized configuration to bind each profile to its isolated `SimulationProfile` and `SimulationState` records in SQLite.
- **System Flow:**
  1. **YAML Ingestion:** `load_warehouse_config(path: Path) -> WarehouseConfig` reads the YAML file and validates syntax and types.
  2. **Cross-Entity Validation:** `@model_validator(mode="after")` verifies that all SKU default PKVs exist, all cubatures reference valid Loading Aids, and all required transport route pairs are defined.
  3. **Database Seeding:** When initializing a new `SimulationState` from a `WarehouseConfig`, the service creates `StorageArea`, `Station`, `LoadingAid`, `LoadingUnitCubature`, `Item`, `PackagingVersion`, and initial `HIGH_BAY_RESERVE` pallet `LoadingUnit` records inside a single transaction.

## 3. Technical Design
- **Data Models & Schemas:**
  - **Pydantic Configuration Hierarchy (`src/config_schema.py`):**

    ```python
    class ClockConfig(BaseModel):
        initial_speed_multiplier: float = Field(default=1.0, ge=0.1, le=10000.0)
        scheduler_tick_interval_sim_s: float = Field(default=5.0, gt=0.0, le=60.0)
        max_batch_window_wall_ms: float = Field(default=50.0, gt=1.0, le=500.0)
        checkpoint_interval_sim_s: float = Field(
            default=300.0,
            gt=0.0,
            description="Virtual-time interval between automatic SimulationCheckpoint snapshots for fast rewind",
        )
        max_retained_auto_checkpoints: int = Field(
            default=64,
            ge=1,
            description="Maximum rolling AUTO checkpoints retained per state (GENESIS and MANUAL checkpoints are never pruned)",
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
  - **Initial Picking Reserve Seeding Guard:** The sum of `initial_picking_reserve_cases` across all `items` in the YAML configuration must be strictly less than or equal to `storage.picking_reserve_max_trays`.
  - **Cubature Consistency Rule:** Every `CubatureConfig` must satisfy `max_load_volume_m3 + loading_aid.own_volume_m3 <= max_total_volume_m3`, and any single-case tray cubature must accommodate the largest case volume defined in `items[*].packaging_versions`.
  - **Full Pallet Volume Check:** For every `PKVConfig`, `layers_per_pallet * cases_per_layer * (case_length_m * case_width_m * case_height_m)` must not exceed the source pallet cubature's `max_load_volume_m3`.

## 4. Edge Cases & Error Handling
- **Boundary Conditions:**
  - **Zero Robot Repacking Stations (`repacking_robot.count == 0`):** Allowed only if `repacking_worker.count >= 1`. Conversely, if `repacking_worker.count == 0` and any item has `robot_depalletizable == False` (or `global_robot_compatibility_rate < 1.0`), validation raises a `ConfigValidationError` because non-robot-compatible LUs could never be repacked.
- **Failure Modes:**
  - **Profile Hash Mismatch on Reload:** If a user modifies `default_warehouse.yaml` on disk and attempts to resume an existing saved state created under an older schema/topology of `"default_warehouse"`, `SimulationManager` detects the `config_hash` difference and prompts/requires either creating a new `SimulationState` or running under the snapshot's stored `config_yaml`.

## 5. Verification & Acceptance Criteria
- **Testable Conditions:**
  - Parsing both `config/default_warehouse.yaml` and `config/high_throughput_warehouse.yaml` returns valid `WarehouseConfig` instances with zero validation errors.
  - Setting `picking_reserve_max_trays: 50` while configuring `initial_picking_reserve_cases` summing to `60` raises a `pydantic.ValidationError` during `WarehouseConfig` instantiation.
  - Defining a `CubatureConfig` where `max_load_volume_m3 > max_total_volume_m3` raises a `pydantic.ValidationError`.

