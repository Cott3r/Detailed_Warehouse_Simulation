---
phase: 1
plan: 1
wave: 1
depends_on: []
files_modified:
  - warehouse_sim/requirements.txt
  - warehouse_sim/src/__init__.py
  - warehouse_sim/src/generators/__init__.py
  - warehouse_sim/src/simulation/__init__.py
  - warehouse_sim/src/services/__init__.py
  - warehouse_sim/tests/__init__.py
  - warehouse_sim/src/config_schema.py
  - warehouse_sim/config/default_warehouse.yaml
  - warehouse_sim/config/high_throughput_warehouse.yaml
  - warehouse_sim/tests/test_config_schema.py
autonomous: true
gap_closure: false
must_haves:
  truths:
    - "Python 3.13 virtual environment exists at warehouse_sim/.venv with all dependencies installed."
    - "WarehouseConfig Pydantic model parses and validates both default_warehouse.yaml and high_throughput_warehouse.yaml with zero errors."
    - "Config cross-field validation catches picking reserve capacity overflow, invalid cubature volume, and station operator mismatches."
  artifacts:
    - "warehouse_sim/requirements.txt"
    - "warehouse_sim/src/config_schema.py"
    - "warehouse_sim/config/default_warehouse.yaml"
    - "warehouse_sim/config/high_throughput_warehouse.yaml"
    - "warehouse_sim/tests/test_config_schema.py"
---

# Plan 1.1: Project Scaffolding, Python 3.13 venv & Configuration Layer

## Objective
Establish the foundational project structure under `warehouse_sim/`, initialize the dedicated Python 3.13 virtual environment with required dependencies, and implement the Pydantic v2 configuration schema (`config_schema.py`) and reference YAML profiles (`default_warehouse.yaml` and `high_throughput_warehouse.yaml`) with comprehensive cross-field validation guards.

## Context
Load these files for context:
- .gsd/SPEC.md
- .gsd/REQUIREMENTS.md
- .gsd/DECISIONS.md
- Documentation/README.md
- Documentation/02_Configuration_and_Profiles.md

## Tasks

<task type="auto">
  <name>Set up project directory layout, requirements.txt, and Python 3.13 virtual environment</name>
  <files>
    warehouse_sim/requirements.txt
    warehouse_sim/src/__init__.py
    warehouse_sim/src/generators/__init__.py
    warehouse_sim/src/simulation/__init__.py
    warehouse_sim/src/services/__init__.py
    warehouse_sim/tests/__init__.py
  </files>
  <action>
    Create the directory structure under `warehouse_sim/`:
    `warehouse_sim/src/`
    `warehouse_sim/src/generators/`
    `warehouse_sim/src/simulation/`
    `warehouse_sim/src/services/`
    `warehouse_sim/config/`
    `warehouse_sim/tests/`
    `warehouse_sim/data/`

    Create empty `__init__.py` files in each Python package directory (`src/`, `src/generators/`, `src/simulation/`, `src/services/`, `tests/`).

    Create `warehouse_sim/requirements.txt` pinning compatible v1.0 dependencies:
    ```text
    sqlmodel>=0.0.16
    sqlalchemy>=2.0.25
    pydantic>=2.6.0
    pyyaml>=6.0.1
    numpy>=2.1.0
    rich>=13.7.0
    pytest>=8.0.0
    ```

    Initialize Python 3.13 virtual environment at `warehouse_sim/.venv`:
    ```bash
    python3.13 -m venv warehouse_sim/.venv || python3 -m venv warehouse_sim/.venv
    warehouse_sim/.venv/bin/pip install --upgrade pip
    warehouse_sim/.venv/bin/pip install -r warehouse_sim/requirements.txt
    ```

    AVOID: Installing packages into global environment or root directory.
    USE: `warehouse_sim/.venv` isolated environment for all subsequent test executions.
  </action>
  <verify>
    warehouse_sim/.venv/bin/python -c "import sqlmodel, sqlalchemy, pydantic, yaml, numpy, rich, pytest; print('Environment OK')"
  </verify>
  <done>
    `warehouse_sim/.venv` exists with all packages installed, imports succeed without error, and directory layout matches specification.
  </done>
</task>

<task type="auto">
  <name>Implement Pydantic configuration schema with cross-field validators</name>
  <files>
    warehouse_sim/src/config_schema.py
    warehouse_sim/tests/test_config_schema.py
  </files>
  <action>
    Implement `warehouse_sim/src/config_schema.py` based on `Documentation/02_Configuration_and_Profiles.md`:
    - `ClockConfig`:
      - `initial_speed_multiplier`: float = Field(default=1.0, ge=0.1, le=10000.0)
      - `scheduler_tick_interval_sim_s`: float = Field(default=5.0, gt=0.0, le=60.0)
      - `max_batch_window_wall_ms`: float = Field(default=50.0, gt=1.0, le=500.0)
      - `checkpoint_interval_sim_s`: float = Field(default=300.0, gt=0.0)
      - `max_retained_auto_checkpoints`: int = Field(default=64, ge=1)
    - `StorageConfig`:
      - `picking_reserve_max_trays`: int = Field(..., gt=0)
      - `high_bay_infinite`: bool = Field(default=True, frozen=True)
      - `shipping_buffer_infinite`: bool = Field(default=True, frozen=True)
      - `target_hours_of_supply`: float = Field(default=2.0, gt=0.0)
    - `RepackingStationGroupConfig`:
      - `count`: int = Field(..., ge=0)
      - `operator_type`: Literal["ROBOT", "WORKER"]
      - `time_per_layer_s`: float = Field(..., gt=0.0)
    - `PickingStationGroupConfig`:
      - `count`: int = Field(..., ge=1)
      - `operator_type`: Literal["ROBOT"] = "ROBOT"
      - `time_per_case_s`: float = Field(..., gt=0.0)
    - `StationsConfig`:
      - `repacking_robot`: RepackingStationGroupConfig
      - `repacking_worker`: RepackingStationGroupConfig
      - `picking_robot`: PickingStationGroupConfig
      - `global_robot_compatibility_rate`: float = Field(default=0.85, ge=0.0, le=1.0)
    - `TransportDurationsConfig`:
      - `high_bay_to_repacking_s`: float = Field(..., gt=0.0)
      - `repacking_to_high_bay_s`: float = Field(..., gt=0.0)
      - `repacking_to_picking_reserve_s`: float = Field(..., gt=0.0)
      - `picking_reserve_to_picking_s`: float = Field(..., gt=0.0)
      - `picking_to_shipping_buffer_s`: float = Field(..., gt=0.0)
    - `LoadingAidConfig`:
      - `code`: str
      - `aid_type`: Literal["PALLET", "TRAY"]
      - `tare_weight_kg`: float = Field(..., ge=0.0)
      - `own_volume_m3`: float = Field(..., gt=0.0)
    - `CubatureConfig`:
      - `name`: str
      - `loading_aid_code`: str
      - `max_base_area_m2`: float = Field(..., gt=0.0)
      - `max_height_m`: float = Field(..., gt=0.0)
      - `max_total_volume_m3`: float = Field(..., gt=0.0)
      - `max_load_volume_m3`: float = Field(..., gt=0.0)
      - `max_weight_kg`: float = Field(..., gt=0.0)
    - `PKVConfig`:
      - `version_code`: str
      - `layers_per_pallet`: int = Field(..., ge=1)
      - `cases_per_layer`: int = Field(..., ge=1)
      - `case_length_m`: float = Field(..., gt=0.0)
      - `case_width_m`: float = Field(..., gt=0.0)
      - `case_height_m`: float = Field(..., gt=0.0)
      - `robot_depalletizable`: Optional[bool] = None
      - `robot_palletizable`: bool = True
      - Computed property or field: `case_volume_m3 = round(case_length_m * case_width_m * case_height_m, 6)`
    - `ItemCatalogEntry`:
      - `item_number`: str
      - `name`: str
      - `weight_kg_per_case`: float = Field(..., gt=0.0)
      - `abc_class`: Literal["A", "B", "C"] = "B"
      - `initial_high_bay_pallets`: int = Field(default=20, ge=1)
      - `initial_picking_reserve_cases`: int = Field(default=0, ge=0)
      - `default_pkv_code`: str
      - `packaging_versions`: list[PKVConfig] = Field(..., min_length=1)
    - `PIOGeneratorConfig`:
      - `strategy_name`: str = Field(default="statistical_multi_sku")
      - `random_seed`: int = Field(default=42)
      - `avg_items_needed_per_order`: float = Field(..., gt=0.0)
      - `sku_count_distribution`: Literal["POISSON", "NORMAL", "FIXED"] = "POISSON"
      - `avg_cases_per_item`: float = Field(default=4.0, gt=0.0)
      - `cases_per_item_distribution`: Literal["POISSON", "NORMAL", "UNIFORM", "FIXED"] = "POISSON"
      - `simultaneous_items_picked`: int = Field(default=3, ge=1)
      - `order_arrival_interval_s`: float = Field(default=120.0, gt=0.0)
      - `planned_start_lead_time_s`: float = Field(default=600.0, ge=0.0)
      - `staging_slack_time_s`: float = Field(default=1800.0, gt=0.0)
      - `target_outbound_cubature`: str = Field(default="CUB-EURO-PALLET-STD")
      - `custom_options`: dict[str, Any] = Field(default_factory=dict)
    - `WarehouseConfig`:
      - `profile_name`: str
      - `description`: str = ""
      - `clock`: ClockConfig
      - `storage`: StorageConfig
      - `stations`: StationsConfig
      - `transport`: TransportDurationsConfig
      - `loading_aids`: list[LoadingAidConfig]
      - `cubatures`: list[CubatureConfig]
      - `items`: list[ItemCatalogEntry]
      - `pio_generator`: PIOGeneratorConfig

    Implement `@model_validator(mode="after")` cross-field validators on `WarehouseConfig`:
    1. `initial_picking_reserve_cases` guard: `sum(item.initial_picking_reserve_cases for item in self.items) <= self.storage.picking_reserve_max_trays`.
    2. Cubature consistency: Each cubature's `loading_aid_code` exists in `loading_aids`. Each cubature satisfies `max_load_volume_m3 + aid.own_volume_m3 <= max_total_volume_m3` (within 1e-6 float precision).
    3. Target outbound cubature exists: `pio_generator.target_outbound_cubature` matches one of `cubatures[*].name`.
    4. SKU PKV resolution: Each item's `default_pkv_code` matches one of its `packaging_versions[*].version_code`.
    5. Station fleet viability: `repacking_robot.count + repacking_worker.count >= 1`. If `repacking_worker.count == 0`, every item PKV must have `robot_depalletizable == True` and `global_robot_compatibility_rate == 1.0`.

    Add helper function:
    `load_warehouse_config(yaml_path: str | Path) -> WarehouseConfig`
    using `yaml.safe_load`.

    AVOID: Silent coercion or skipping cross-entity checks.
    USE: Clear Pydantic `ValueError` with descriptive message on validation failures.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_config_schema.py -v
  </verify>
  <done>
    Unit tests in `warehouse_sim/tests/test_config_schema.py` verify that valid configs parse cleanly and invalid configs (excess initial reserve cases, mismatched PKVs, invalid cubatures) raise `pydantic.ValidationError`.
  </done>
</task>

<task type="auto">
  <name>Create default and high-throughput reference warehouse YAML configuration profiles</name>
  <files>
    warehouse_sim/config/default_warehouse.yaml
    warehouse_sim/config/high_throughput_warehouse.yaml
    warehouse_sim/tests/test_config_schema.py
  </files>
  <action>
    Create `warehouse_sim/config/default_warehouse.yaml` and `warehouse_sim/config/high_throughput_warehouse.yaml` strictly matching `Documentation/02_Configuration_and_Profiles.md`:

    1. `default_warehouse.yaml`:
       - `profile_name`: "default_warehouse"
       - `clock`: initial_speed_multiplier: 1.0, scheduler_tick_interval_sim_s: 5.0, max_batch_window_wall_ms: 50.0, checkpoint_interval_sim_s: 300.0, max_retained_auto_checkpoints: 64
       - `storage`: picking_reserve_max_trays: 500, target_hours_of_supply: 2.0
       - `stations`:
         - repacking_robot: count: 2, operator_type: "ROBOT", time_per_layer_s: 25.0
         - repacking_worker: count: 1, operator_type: "WORKER", time_per_layer_s: 45.0
         - picking_robot: count: 2, operator_type: "ROBOT", time_per_case_s: 8.0
         - global_robot_compatibility_rate: 0.80
       - `transport`:
         - high_bay_to_repacking_s: 60.0
         - repacking_to_high_bay_s: 60.0
         - repacking_to_picking_reserve_s: 30.0
         - picking_reserve_to_picking_s: 20.0
         - picking_to_shipping_buffer_s: 45.0
       - `loading_aids`:
         - PALLET-EURO (own_volume: 0.045 m3, tare: 25.0 kg)
         - TRAY-STD (own_volume: 0.008 m3, tare: 2.0 kg)
       - `cubatures`:
         - CUB-EURO-PALLET-STD (loading_aid: PALLET-EURO, max_total: 1.8 m3, max_load: 1.75 m3, max_weight: 1000.0 kg, max_height: 1.8 m, max_base_area: 0.96 m2)
         - CUB-TRAY-STD (loading_aid: TRAY-STD, max_total: 0.08 m3, max_load: 0.07 m3, max_weight: 35.0 kg, max_height: 0.35 m, max_base_area: 0.24 m2)
       - `items`: 8 distinct realistic SKUs (ABC classes A, B, C; weights 2.0-18.0 kg; layers_per_pallet: 4-6, cases_per_layer: 4-8; initial_high_bay_pallets: 10-30; initial_picking_reserve_cases: summing to <= 200).
       - `pio_generator`:
         - strategy_name: "statistical_multi_sku"
         - random_seed: 42
         - avg_items_needed_per_order: 4.0
         - sku_count_distribution: "POISSON"
         - avg_cases_per_item: 3.0
         - cases_per_item_distribution: "POISSON"
         - simultaneous_items_picked: 2
         - order_arrival_interval_s: 180.0
         - planned_start_lead_time_s: 600.0
         - staging_slack_time_s: 1800.0
         - target_outbound_cubature: "CUB-EURO-PALLET-STD"

    2. `high_throughput_warehouse.yaml`:
       - `profile_name`: "high_throughput_warehouse"
       - `clock`: initial_speed_multiplier: 100.0
       - `storage`: picking_reserve_max_trays: 5000, target_hours_of_supply: 2.0
       - `stations`:
         - repacking_robot: count: 8, operator_type: "ROBOT", time_per_layer_s: 15.0
         - repacking_worker: count: 3, operator_type: "WORKER", time_per_layer_s: 35.0
         - picking_robot: count: 10, operator_type: "ROBOT", time_per_case_s: 5.0
         - global_robot_compatibility_rate: 0.92
       - `transport`:
         - high_bay_to_repacking_s: 35.0
         - repacking_to_high_bay_s: 35.0
         - repacking_to_picking_reserve_s: 15.0
         - picking_reserve_to_picking_s: 10.0
         - picking_to_shipping_buffer_s: 25.0
       - `loading_aids` & `cubatures`: same specs as default warehouse
       - `items`: 18 distinct SKUs (ABC classes A, B, C; initial_high_bay_pallets: 30-80; initial_picking_reserve_cases: summing to <= 1500)
       - `pio_generator`:
         - avg_items_needed_per_order: 8.0
         - avg_cases_per_item: 5.0
         - simultaneous_items_picked: 6
         - order_arrival_interval_s: 30.0
         - target_outbound_cubature: "CUB-EURO-PALLET-STD"

    Add test cases to `warehouse_sim/tests/test_config_schema.py` ensuring both YAML files load and pass validation cleanly.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_config_schema.py -k "test_reference_profiles" -v
  </verify>
  <done>
    `default_warehouse.yaml` and `high_throughput_warehouse.yaml` load without warnings or errors, validating all cross-entity constraints.
  </done>
</task>

</tasks>

## Must-Haves
After all tasks complete, verify:
- [ ] `warehouse_sim/.venv` is created with Python 3.13 and all dependencies installed.
- [ ] `load_warehouse_config("warehouse_sim/config/default_warehouse.yaml")` parses successfully.
- [ ] `load_warehouse_config("warehouse_sim/config/high_throughput_warehouse.yaml")` parses successfully.
- [ ] `pytest warehouse_sim/tests/test_config_schema.py` passes 100%.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in tests
