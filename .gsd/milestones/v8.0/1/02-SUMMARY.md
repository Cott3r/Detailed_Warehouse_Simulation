---
phase: 1
plan: 2
completed_at: 2026-11-23T16:12:34+01:00
duration_minutes: 6
---

# Summary: Plan 1.2 — `WarehouseConfig` External/Procedural Integration & Self-Contained Persistence

## Results
- 3/3 tasks completed atomically (`373b881`, `ef0d69a`, `74d918b`)
- All verifications passed (`68/68` in `test_item_catalog.py` + `test_config_schema.py`, `47/47` in `test_simulation_bootstrap.py` + `test_sim_service.py`)
- 1 deviation applied (`[Rule 1 - Bug]`)

## Tasks Completed
| Task | Description | Commit | Status |
|------|-------------|--------|--------|
| 1 | Add external/procedural catalog resolution, uniqueness checks, and compact persistence helpers to `warehouse_sim/src/config_schema.py` | `373b881` | ✅ |
| 2 | Wire self-contained `to_persisted_yaml()`, fast YAML loading, and `profile_name` discovery into service, bootstrap, and runtime | `ef0d69a` | ✅ |
| 3 | Add `WarehouseConfig`, self-contained SQLite persistence, and 10k-SKU round-trip tests to `warehouse_sim/tests/test_config_schema.py` | `74d918b` | ✅ |

## Deviations Applied
- **[Rule 1 - Bug] Preserve `model_fields_set` mutual exclusion during `to_persisted_dict()` serialization (`warehouse_sim/src/config_schema.py`, committed in `74d918b`):**
  When Task 3's round-trip tests re-validated `to_persisted_yaml()` output for procedural catalogs using `robot_depalletizable_prob`, `self.procedural_catalog.model_dump(mode="json")` emitted unset default fields (`robot_depalletizable: None` alongside `robot_depalletizable_prob`, and `share_weight: 1.0` alongside `count`), causing `ItemArchetypeSpec.validate_exclusive_fields()` to fail on reload. Updated `WarehouseConfig.to_persisted_dict()` to serialize `self.procedural_catalog.model_dump(mode="json", exclude_unset=True)` and added mixed fixed-`count` + `robot_depalletizable_prob` round-trip coverage in `test_inline_procedural_catalog_10k_compact_round_trip`.

## Files Changed
- `warehouse_sim/src/config_schema.py` — Re-exported `ConfigValidationError`, `PKVConfig`, `ItemCatalogEntry`, and catalog helpers from `warehouse_sim.src.item_catalog` (eliminating duplicate definitions); added `StorageConfig.zero_initial_picking_reserve`; added `item_catalog_file` (`exclude=True`) and `procedural_catalog` (`exclude=True`) plus `resolve_catalog_source` `@model_validator(mode="before")`; added empty-catalog guard, zero-reserve override, and O(N) duplicate `item_number` / `PKVConfig.version_code` checks in `validate_cross_field_rules()`; added `to_persisted_dict()` / `to_persisted_yaml()`; updated `load_warehouse_config()` to use `yaml_safe_load_fast` and pass `context={"base_dir": path.resolve().parent}`.
- `warehouse_sim/src/services/sim_service.py` — Updated `SimulationManager.load_config()` to hash and persist `config.to_persisted_yaml()`, and switched `_load_non_snapshot_state_and_config()` and `create_state()` to `yaml_safe_load_fast`.
- `warehouse_sim/src/simulation/bootstrap.py` — Updated `StateBootstrapper.initialize_state_from_config()` to persist `config.to_persisted_yaml()` when creating missing `SimulationProfile` rows.
- `warehouse_sim/backend/runtime.py` — Added `RunnerRegistry._resolve_profile_name()` (checking `profile_name` before `profile.name` and `yf.stem`) and switched `get_or_create_runner()` and `list_profiles_with_states()` to `yaml_safe_load_fast`.
- `warehouse_sim/tests/test_config_schema.py` — Added 6 new test suites covering explicit & 10k procedural `item_catalog_file`, inline 10k `procedural_catalog` compact `<10 KB` round-trips, catalog-source mutual-exclusion/missing/duplicate rejections, `SimulationManager` + `StateBootstrapper` diskless SQLite reload round-trip (20 SKUs), `RunnerRegistry` `profile_name` discovery ignoring `catalogs/*.yaml`, and `storage.zero_initial_picking_reserve` round-trips.

## Verification
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_config_schema.py -v` (after Task 1) -> `27 passed in 0.27s`
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_simulation_bootstrap.py warehouse_sim/tests/test_sim_service.py -v` (after Task 2) -> `47 passed in 27.74s`
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_item_catalog.py warehouse_sim/tests/test_config_schema.py -v` (after Task 3 + final edit) -> `68 passed in 2.09s`
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_simulation_bootstrap.py warehouse_sim/tests/test_sim_service.py -v` (after final edit) -> `47 passed in 27.13s`

## Deferred
- None.
