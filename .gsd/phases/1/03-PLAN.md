---
phase: 1
plan: 3
wave: 3
depends_on: ["02"]
files_modified:
  - warehouse_sim/config/catalogs/default_warehouse_catalog.yaml
  - warehouse_sim/config/catalogs/high_throughput_warehouse_catalog.yaml
  - warehouse_sim/config/catalogs/warehouse_10000_skus_catalog.yaml
  - warehouse_sim/config/default_warehouse.yaml
  - warehouse_sim/config/default_warehouse_zero_reserve.yaml
  - warehouse_sim/config/high_throughput_warehouse.yaml
  - warehouse_sim/config/warehouse_10000_skus.yaml
  - warehouse_sim/tests/test_config_schema.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "`default_warehouse.yaml`, `default_warehouse_zero_reserve.yaml`, and `high_throughput_warehouse.yaml` reference external catalog files under `warehouse_sim/config/catalogs/` (`default_warehouse_zero_reserve.yaml` shares `default_warehouse_catalog.yaml` with `storage.zero_initial_picking_reserve: true`) and produce the exact same SKU lists, inventory totals, and field values as before migration."
    - "`warehouse_sim/config/warehouse_10000_skus.yaml` + `warehouse_sim/config/catalogs/warehouse_10000_skus_catalog.yaml` generate exactly 10,000 deterministic A/B/C SKUs (2-5 High Bay pallets/SKU, ~30k total pallets) without manual per-item definitions, satisfying all `WarehouseConfig` cubature, robot-compatibility, and `picking_reserve_max_trays` rules."
    - "Existing test helpers that copy `default_warehouse.yaml` dicts into `tmp_path` continue passing without regressions."
  artifacts:
    - "3 catalog YAML files exist under `warehouse_sim/config/catalogs/` (`default_warehouse_catalog.yaml`, `high_throughput_warehouse_catalog.yaml`, `warehouse_10000_skus_catalog.yaml`)."
    - "4 warehouse profile YAML files exist under `warehouse_sim/config/` (`default_warehouse.yaml`, `default_warehouse_zero_reserve.yaml`, `high_throughput_warehouse.yaml`, `warehouse_10000_skus.yaml`)."
    - "Reference profile & backward-compatibility tests pass in `warehouse_sim/tests/test_config_schema.py` alongside `test_simulation_bootstrap.py`, `test_sim_service_pio_config.py`, and `test_api_pio_orders.py`."
  key_links:
    - "Each migrated warehouse YAML sets `item_catalog_file: catalogs/<catalog_file>.yaml` and removes its inline `items:` list."
    - "`warehouse_10000_skus.yaml` sets `item_catalog_file: catalogs/warehouse_10000_skus_catalog.yaml` with `storage.picking_reserve_max_trays: 5000` and procedural `max_total_initial_reserve_cases: 2500`."
---

# Plan 1.3: Baseline Profile Migration & 10,000-SKU Reference Catalog/Profile

## Objective
Migrate `default_warehouse.yaml`, `default_warehouse_zero_reserve.yaml`, and `high_throughput_warehouse.yaml` to external catalog YAML files under `warehouse_sim/config/catalogs/` with zero behavior change, create the 10,000-SKU procedural reference catalog and warehouse profile (`warehouse_10000_skus`), and verify all schema, bootstrap, service, and API PIO tests pass without regressions.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/ROADMAP.md`
- `.gsd/phases/1/RESEARCH.md`
- `warehouse_sim/config/default_warehouse.yaml`
- `warehouse_sim/config/default_warehouse_zero_reserve.yaml`
- `warehouse_sim/config/high_throughput_warehouse.yaml`
- `warehouse_sim/src/item_catalog.py`
- `warehouse_sim/src/config_schema.py`

## Tasks

<task type="auto">
  <name>Migrate baseline warehouse profiles to external catalog files under `warehouse_sim/config/catalogs/`</name>
  <files>
    warehouse_sim/config/catalogs/default_warehouse_catalog.yaml
    warehouse_sim/config/catalogs/high_throughput_warehouse_catalog.yaml
    warehouse_sim/config/default_warehouse.yaml
    warehouse_sim/config/default_warehouse_zero_reserve.yaml
    warehouse_sim/config/high_throughput_warehouse.yaml
    warehouse_sim/tests/test_config_schema.py
  </files>
  <action>
    Extract the inline `items:` lists from the baseline warehouse profiles into external catalog YAML files under `warehouse_sim/config/catalogs/`, sharing `default_warehouse_catalog.yaml` for `default_warehouse_zero_reserve.yaml` via `storage.zero_initial_picking_reserve: true` while preserving field-for-field item equality.

    Steps:
    1. Create `warehouse_sim/config/catalogs/default_warehouse_catalog.yaml` containing `catalog_name: default_warehouse_catalog`, `description`, and the exact 8 `items:` (`SKU-1001`..`SKU-3002`) currently in `warehouse_sim/config/default_warehouse.yaml`.
    2. Create `warehouse_sim/config/catalogs/high_throughput_warehouse_catalog.yaml` containing `catalog_name: high_throughput_warehouse_catalog`, `description`, and the exact 18 `items:` (`SKU-HT-101`..`SKU-HT-306`) currently in `warehouse_sim/config/high_throughput_warehouse.yaml`.
    3. Update `default_warehouse.yaml` and `high_throughput_warehouse.yaml`: replace their `items:` block with `item_catalog_file: catalogs/default_warehouse_catalog.yaml` and `item_catalog_file: catalogs/high_throughput_warehouse_catalog.yaml` respectively, leaving all other sections untouched.
    4. Update `default_warehouse_zero_reserve.yaml`: add `zero_initial_picking_reserve: true` under `storage:` and replace its `items:` block with `item_catalog_file: catalogs/default_warehouse_catalog.yaml` (no duplicate catalog YAML).
    5. Update `test_reference_profiles_default_warehouse_zero_reserve` in `warehouse_sim/tests/test_config_schema.py` to assert `zero_cfg.storage.zero_initial_picking_reserve is True`, `base_cfg.storage.zero_initial_picking_reserve is False`, and `zero_cfg.storage.model_copy(update={"zero_initial_picking_reserve": False}) == base_cfg.storage` (keeping all existing item/zero-reserve equality assertions intact).

    AVOID: Duplicating `default_warehouse_catalog.yaml` into a separate zero-reserve catalog, modifying any SKU number/dimensions/palletization/compatibility values, or placing catalog files directly inside `warehouse_sim/config/` where `RunnerRegistry` globs `*.yaml` as profiles.
    USE: Shared `catalogs/default_warehouse_catalog.yaml` + `storage.zero_initial_picking_reserve: true` on `default_warehouse_zero_reserve.yaml`, and `catalogs/high_throughput_warehouse_catalog.yaml` on `high_throughput_warehouse.yaml`.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_config_schema.py -k "reference_profiles" -v
  </verify>
  <done>
    All three migrated profiles load identically (`8`, `8` zero-reserve, and `18` SKUs) with exact parity on every item field, pallet total, and reserve total.
  </done>
</task>

<task type="auto">
  <name>Create the 10,000-SKU procedural reference catalog and `warehouse_10000_skus.yaml` profile</name>
  <files>
    warehouse_sim/config/catalogs/warehouse_10000_skus_catalog.yaml
    warehouse_sim/config/warehouse_10000_skus.yaml
  </files>
  <action>
    Author a realistic, Euro-pallet and tray-cubature compliant 10,000-SKU procedural catalog and matching warehouse profile without any manual per-item descriptions or definitions.

    Steps:
    1. Create `warehouse_sim/config/catalogs/warehouse_10000_skus_catalog.yaml` with `catalog_name: warehouse_10000_skus_catalog` and `procedural:` (`seed: 2026`, `total_skus: 10000`, `sku_prefix: "SKU-"`, `sku_zero_pad: 5`, `pkv_prefix: "PKV-"`, `max_total_initial_reserve_cases: 2500`) across 6 realistic A/B/C archetypes (20% A, 30% B, 50% C) using moderate `initial_high_bay_pallets` ranges of `2–5` pallets/SKU (~30,000 total High Bay pallets across 10,000 SKUs), verifying every archetype's worst-case single-case volume (`<= 0.07 m³` for `CUB-TRAY-STD`), worst-case full-pallet volume (`max_layers * max_cpl * max_case_vol <= 1.75 m³` for `CUB-EURO-PALLET-STD`), worst-case case weight (`<= 35.0 kg`), and worst-case pallet weight (`<= 1000.0 kg`). Include mixed `robot_depalletizable_prob` (e.g. `0.78`–`0.92`) and `null` on one archetype to exercise `global_robot_compatibility_rate`.
    2. Create `warehouse_sim/config/warehouse_10000_skus.yaml` with `profile_name: warehouse_10000_skus`, `storage.picking_reserve_max_trays: 5000`, high-throughput stations (`repacking_robot: 8`, `repacking_worker: 3`, `picking_robot: 10`, `global_robot_compatibility_rate: 0.85`), standard `loading_aids` (`PALLET-EURO`, `TRAY-STD`) and `cubatures` (`CUB-EURO-PALLET-STD`, `CUB-TRAY-STD`), `item_catalog_file: catalogs/warehouse_10000_skus_catalog.yaml`, and `pio_generator` configured with `strategy_name: abc_velocity_weighted`.

    AVOID: Giving all 10,000 SKUs `initial_picking_reserve_cases >= 1` without a cap (`max_total_initial_reserve_cases: 2500 <= picking_reserve_max_trays: 5000`), and avoid archetype dimension bounds whose maximum product exceeds `1.75 m³` per Euro pallet.
    USE: Bounded archetype geometry ranges verified mathematically against `CUB-TRAY-STD` (`0.07 m³`) and `CUB-EURO-PALLET-STD` (`1.75 m³`) plus explicit `max_total_initial_reserve_cases: 2500`.
  </action>
  <verify>
    warehouse_sim/.venv/bin/python -c "from warehouse_sim.src.config_schema import load_warehouse_config; cfg = load_warehouse_config('warehouse_sim/config/warehouse_10000_skus.yaml'); assert len(cfg.items) == 10000; assert sum(i.initial_picking_reserve_cases for i in cfg.items) <= cfg.storage.picking_reserve_max_trays; assert len(cfg.to_persisted_yaml()) < 10000; print('10000-SKU profile valid, YAML bytes:', len(cfg.to_persisted_yaml()))"
  </verify>
  <done>
    `warehouse_10000_skus.yaml` validates cleanly into 10,000 unique A/B/C SKUs satisfying all cubature and reserve constraints, with `to_persisted_yaml()` compact (<10 KB).
  </done>
</task>

<task type="auto">
  <name>Add 10,000-SKU reference profile tests and run targeted backward-compatibility suite</name>
  <files>
    warehouse_sim/tests/test_config_schema.py
  </files>
  <action>
    Add explicit validation tests for `warehouse_10000_skus.yaml` and external-catalog profile discovery in `warehouse_sim/tests/test_config_schema.py`, then verify all schema, bootstrap, service, and API PIO tests pass cleanly after profile migration.

    Steps:
    1. Add `test_reference_profile_warehouse_10000_skus()` to `warehouse_sim/tests/test_config_schema.py`:
       - Loads `warehouse_sim/config/warehouse_10000_skus.yaml` twice via `load_warehouse_config` and asserts deterministic bit-for-bit equality (`cfg1.items == cfg2.items`), `len(cfg1.items) == 10000`, unique `item_number`s (`SKU-00001`..`SKU-10000`), presence of all three ABC classes (`A`, `B`, `C`), `20_000 <= sum(i.initial_high_bay_pallets for i in cfg1.items) <= 50_000` (matching 2-5 pallets/SKU), and `sum(initial_picking_reserve_cases) <= 2500 <= cfg1.storage.picking_reserve_max_trays`.
       - Asserts `cfg1.to_persisted_yaml()` is `< 10_000` bytes and re-validates via `WarehouseConfig.model_validate(yaml_safe_load_fast(...))` to produce identical `items`.
    2. Add `test_runner_registry_ignores_catalogs_subdir(tmp_path: Path)` verifying `RunnerRegistry(db_url=f"sqlite:///{tmp_path / 'registry.db'}", config_dir=Path("warehouse_sim/config")).list_profiles_with_states()` returns the 4 warehouse profiles (`default_warehouse`, `default_warehouse_zero_reserve`, `high_throughput_warehouse`, `warehouse_10000_skus`) and zero catalog files (passing explicit `db_url` to keep `warehouse_sim/src/data/` clean).
    3. Run targeted pytest verification covering `test_item_catalog.py`, `test_config_schema.py`, `test_simulation_bootstrap.py`, `test_sim_service_pio_config.py`, and `test_api_pio_orders.py` (never running the >15-min full suite inside a task verify).

    AVOID: Running bare `pytest` over the entire repository (which exceeds 15 minutes per AGENTS.md), and avoid modifying existing test assertions in `test_simulation_bootstrap.py`, `test_sim_service_pio_config.py`, or `test_api_pio_orders.py` unless an actual bug is exposed (they must pass unmodified via backward compatibility).
    USE: Targeted pytest invocation over the affected test modules.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_item_catalog.py warehouse_sim/tests/test_config_schema.py warehouse_sim/tests/test_simulation_bootstrap.py warehouse_sim/tests/test_sim_service_pio_config.py warehouse_sim/tests/test_api_pio_orders.py -v
  </verify>
  <done>
    All tests across all 5 targeted test suites pass with 0 failures/errors, confirming baseline profile migration parity, backward-compatible temp YAML copies, `RunnerRegistry` isolation, and deterministic 10,000-SKU reference loading.
  </done>
</task>

## Must-Haves
- [ ] `default_warehouse.yaml`, `default_warehouse_zero_reserve.yaml`, and `high_throughput_warehouse.yaml` load exact migrated SKUs from `warehouse_sim/config/catalogs/*.yaml` with zero test regressions.
- [ ] `warehouse_10000_skus.yaml` + `catalogs/warehouse_10000_skus_catalog.yaml` deterministically generate 10,000 valid SKUs across A/B/C classes without per-item descriptions/definitions.
- [ ] `RunnerRegistry` discovers the 4 warehouse profiles cleanly without treating `catalogs/*.yaml` as profiles.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in targeted verification suites
