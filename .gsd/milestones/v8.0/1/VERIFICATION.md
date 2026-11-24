---
phase: 1
verified: 2026-11-23T15:20:30Z
status: passed
score: 10/10 must-haves verified
is_re_verification: false
---

# Phase 1 Verification

## Scope & Method
Verified Milestone `v8.0` Phase 1 (**External & Procedural SKU Catalog Schema & Generator**) empirically against the codebase across `01-PLAN.md`, `02-PLAN.md`, `03-PLAN.md`, `ROADMAP.md`, `SPEC.md`, and `DECISIONS.md` without touching `warehouse_sim/src/data/warehouse_sim.db*`.

## Must-Haves

### Truths
| Truth | Status | Evidence |
|-------|--------|----------|
| External SKU catalog YAML files support both explicit `items:` lists and procedural `procedural:` archetype specs via `ItemCatalogFileSpec` (strict single-mode). | ✓ VERIFIED | `warehouse_sim/src/item_catalog.py:277-300`; verified by `test_explicit_and_procedural_catalog_yaml_files` and `test_item_catalog_file_spec_rejects_invalid_modes_and_non_dict` (PASSED). |
| Procedural archetype generation uses isolated `numpy.random.PCG64` seeding to deterministically generate 10,000+ valid `ItemCatalogEntry` objects without manual per-item descriptions or definitions. | ✓ VERIFIED | `warehouse_sim/src/item_catalog.py:380-473` uses `np.random.Generator(np.random.PCG64(spec.seed))`; verified by `test_generate_procedural_items_10000_and_12500_determinism` (10k and 12.5k SKUs, bit-for-bit equality on same seed, distinct on different seed). |
| Archetype SKU count allocation via Hamilton largest-remainder apportionment guarantees exact `sum(counts) == total_skus`, unique zero-padded `item_number`s (widening above 99,999), and optional `max_total_initial_reserve_cases` budget enforcement. | ✓ VERIFIED | `warehouse_sim/src/item_catalog.py:302-352, 383-448`; verified by `test_allocate_archetype_counts_hamilton_5_weights`, `test_allocate_archetype_counts_mixed_fixed_and_weighted`, `test_generate_procedural_items_widens_zero_pad_above_99999`, and `test_reserve_budget_cap_and_probability_modes` (PASSED). |
| `WarehouseConfig` accepts inline `items:`, external `item_catalog_file:`, or inline `procedural_catalog:`, rejects missing/empty/conflicting multiple sources, and rejects duplicate `item_number` and PKV `version_code` in O(N) time. | ✓ VERIFIED | `warehouse_sim/src/config_schema.py:224-291`; verified by `test_valid_config_parses_cleanly`, `test_external_item_catalog_file_explicit_and_procedural_10k`, `test_inline_procedural_catalog_10k_compact_round_trip`, and `test_catalog_source_exclusivity_missing_and_duplicate_rejections` (PASSED). |
| `SimulationProfile.config_yaml` persisted by `SimulationManager.load_config` and `StateBootstrapper.initialize_state_from_config` is self-contained (offline reload with disk files deleted) and compact (no 10k materialized `items:` rows). | ✓ VERIFIED | `warehouse_sim/src/config_schema.py:439-451`, `sim_service.py:388, 558-573, 594`, `bootstrap.py:52-59`; verified by `test_simulation_manager_diskless_sqlite_reload_round_trip` (unlinks both temp YAMLs, steps/resumes via SQLite cleanly) and `warehouse_10000_skus` persisted YAML check (`6,007` bytes < 10 KB, re-validates identically). |
| `RunnerRegistry` discovers profile names using `profile_name` before `profile.name` or `yf.stem`, and ignores `catalogs/*.yaml`. | ✓ VERIFIED | `warehouse_sim/backend/runtime.py:1271-1282, 1302-1303, 1332-1333`; verified by `test_runner_registry_discovers_profile_name_and_ignores_catalog_subdir` and `test_runner_registry_ignores_catalogs_subdir` (discovers exact 4 profiles: `default_warehouse`, `default_warehouse_zero_reserve`, `high_throughput_warehouse`, `warehouse_10000_skus`). |
| `default_warehouse.yaml`, `default_warehouse_zero_reserve.yaml`, and `high_throughput_warehouse.yaml` reference external catalogs under `warehouse_sim/config/catalogs/` (`default_warehouse_zero_reserve.yaml` sharing `default_warehouse_catalog.yaml` with `storage.zero_initial_picking_reserve: true`) and match pre-migration SKUs/totals/fields identically. | ✓ VERIFIED | Verified via git pre-migration comparison (`6f3b28b~1`): `default_warehouse.yaml` (`parity=True`, 8 SKUs, 140 pallets, 145 reserve), `default_warehouse_zero_reserve.yaml` (`parity=True`, 8 SKUs, 140 pallets, 0 reserve), `high_throughput_warehouse.yaml` (`parity=True`, 18 SKUs, 875 pallets, 805 reserve), plus `test_reference_profiles_*` and `test_zero_initial_picking_reserve_override_and_round_trip` (PASSED). |
| `warehouse_10000_skus.yaml` + `catalogs/warehouse_10000_skus_catalog.yaml` deterministically generate 10,000 A/B/C SKUs (2–5 High Bay pallets/SKU, ~30k total pallets) without manual per-item definitions, satisfying all cubature, robot-compatibility, and `picking_reserve_max_trays` rules. | ✓ VERIFIED | Empirical check (`load_s=0.0721`): 10,000 SKUs (`A: 2000, B: 3000, C: 5000`), `pallets_min_max=(2, 5)`, `total_pallets=29510`, `reserve=2500 <= 5000`, `max_cw=20.0 <= 35.0`, `max_pw=800.00 <= 1000.0`, `max_cv=0.040904 <= 0.07`, `max_pv=1.2918 <= 1.75`, `depal={False: 1241, True: 6259, None: 2500}`, plus `test_reference_profile_warehouse_10000_skus` (PASSED). |
| Existing test helpers copying `default_warehouse.yaml` dicts into `tmp_path` continue passing without regressions (`resolve_catalog_path` fallback to `DEFAULT_CONFIG_DIR`). | ✓ VERIFIED | `item_catalog.py:476-503` + `test_resolve_catalog_path_priority_and_errors`; existing tests (`test_load_yaml_exact_repeat_and_exact_queue_profiles`, `test_load_yaml_rejects_invalid_exact_configs`, `test_sim_service_pio_config.py`, `test_api_pio_orders.py`) all PASSED unmodified. |
| All targeted Phase 1 `pytest` suites pass with zero failures or errors. | ✓ VERIFIED | `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_item_catalog.py warehouse_sim/tests/test_config_schema.py warehouse_sim/tests/test_simulation_bootstrap.py warehouse_sim/tests/test_sim_service.py warehouse_sim/tests/test_sim_service_pio_config.py warehouse_sim/tests/test_api_pio_orders.py -v` -> **141 passed, 3 warnings in 59.64s** (`35 + 35 + 8 + 39 + 13 + 11`). |

### Artifacts
| Path | Exists | Substantive | Wired | Notes |
|------|--------|-------------|-------|-------|
| `warehouse_sim/src/item_catalog.py` | ✓ | ✓ (520 lines, zero stubs) | ✓ | Imported & re-exported by `config_schema.py`; identical `PKVConfig`, `ItemCatalogEntry`, `ConfigValidationError` class identity verified; zero imports from `config_schema.py`. |
| `warehouse_sim/src/config_schema.py` | ✓ | ✓ (469 lines, zero stubs) | ✓ | Integrates `item_catalog`, `resolve_catalog_source`, `zero_initial_picking_reserve`, duplicate checks, `to_persisted_dict()`/`to_persisted_yaml()`, `context={"base_dir": ...}`. |
| `warehouse_sim/src/services/sim_service.py` | ✓ | ✓ | ✓ | `load_config` hashes & stores `config.to_persisted_yaml()`; `create_state` & `_load_non_snapshot_state_and_config` use `yaml_safe_load_fast`. |
| `warehouse_sim/src/simulation/bootstrap.py` | ✓ | ✓ | ✓ | `initialize_state_from_config` persists `config.to_persisted_yaml()`. |
| `warehouse_sim/backend/runtime.py` | ✓ | ✓ | ✓ | `RunnerRegistry._resolve_profile_name`, `get_or_create_runner`, `list_profiles_with_states` use `yaml_safe_load_fast` & canonical `profile_name` precedence. |
| `warehouse_sim/config/catalogs/default_warehouse_catalog.yaml` | ✓ | ✓ (8 SKUs) | ✓ | Shared by `default_warehouse.yaml` and `default_warehouse_zero_reserve.yaml`. |
| `warehouse_sim/config/catalogs/high_throughput_warehouse_catalog.yaml` | ✓ | ✓ (18 SKUs) | ✓ | Referenced by `high_throughput_warehouse.yaml`. |
| `warehouse_sim/config/catalogs/warehouse_10000_skus_catalog.yaml` | ✓ | ✓ (6 archetypes, `total_skus: 10000`) | ✓ | Referenced by `warehouse_10000_skus.yaml`. |
| `warehouse_sim/config/default_warehouse.yaml` | ✓ | ✓ | ✓ | Uses `item_catalog_file: catalogs/default_warehouse_catalog.yaml`. |
| `warehouse_sim/config/default_warehouse_zero_reserve.yaml` | ✓ | ✓ | ✓ | Uses `storage.zero_initial_picking_reserve: true` + `item_catalog_file: catalogs/default_warehouse_catalog.yaml`. |
| `warehouse_sim/config/high_throughput_warehouse.yaml` | ✓ | ✓ | ✓ | Uses `item_catalog_file: catalogs/high_throughput_warehouse_catalog.yaml`. |
| `warehouse_sim/config/warehouse_10000_skus.yaml` | ✓ | ✓ | ✓ | Uses `item_catalog_file: catalogs/warehouse_10000_skus_catalog.yaml`, `picking_reserve_max_trays: 5000`, `abc_velocity_weighted`. |
| `warehouse_sim/tests/test_item_catalog.py` | ✓ | ✓ (35 tests) | ✓ | All 35 passed. |
| `warehouse_sim/tests/test_config_schema.py` | ✓ | ✓ (35 tests) | ✓ | All 35 passed. |

### Key Links
| From | To | Via | Status |
|------|----|-----|--------|
| `generate_procedural_items` (`item_catalog.py`) | `WarehouseConfig.items` (`config_schema.py`) | Shared `ItemCatalogEntry` / `PKVConfig` class identity | ✓ WIRED (`item_catalog.PKVConfig is config_schema.PKVConfig`) |
| `load_warehouse_config` (`config_schema.py`) | `WarehouseConfig.resolve_catalog_source` -> `resolve_catalog_path` | `context={"base_dir": path.resolve().parent}` + `DEFAULT_CONFIG_DIR` fallback | ✓ WIRED |
| `SimulationManager.load_config` & `StateBootstrapper.initialize_state_from_config` | `SimulationProfile.config_yaml` (`create_state` / `_load_non_snapshot_state_and_config`) | `config.to_persisted_yaml()` (`exclude_unset=True` on `procedural_catalog`) + `yaml_safe_load_fast` | ✓ WIRED |
| Migrated profiles (`warehouse_sim/config/*.yaml`) | External catalogs (`warehouse_sim/config/catalogs/*.yaml`) | `item_catalog_file: catalogs/<name>.yaml` | ✓ WIRED |

## Empirical Commands & Outputs

1. **Targeted Phase 1 `pytest` Run**:
   ```
   warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_item_catalog.py warehouse_sim/tests/test_config_schema.py warehouse_sim/tests/test_simulation_bootstrap.py warehouse_sim/tests/test_sim_service.py warehouse_sim/tests/test_sim_service_pio_config.py warehouse_sim/tests/test_api_pio_orders.py -v
   ```
   Output summary: `141 passed, 3 warnings in 59.64s` (exit code 0).

2. **Pre-/Post-Migration Item Parity Check (vs `6f3b28b~1`)**:
   ```
   default_warehouse.yaml parity= True skus= 8 pallets= 140 reserve= 145
   default_warehouse_zero_reserve.yaml parity= True skus= 8 pallets= 140 reserve= 0
   high_throughput_warehouse.yaml parity= True skus= 18 pallets= 875 reserve= 805
   ```

3. **10,000-SKU Profile & Class Identity Verification**:
   ```
   load_s=0.0721 skus=10000 abc={'A': 2000, 'B': 3000, 'C': 5000} pallets_min_max=(2,5) total_pallets=29510 reserve=2500 max_cw=20.0 max_pw=800.00 max_cv=0.040904 max_pv=1.2918 depal={False: 1241, True: 6259, None: 2500} persisted_bytes=6007
   ```

## Anti-Patterns Found
- Scanned `warehouse_sim/src/item_catalog.py`, `warehouse_sim/src/config_schema.py`, `warehouse_sim/config/`, `warehouse_sim/src/services/sim_service.py`, `warehouse_sim/src/simulation/bootstrap.py`, and `warehouse_sim/backend/runtime.py` for `TODO|FIXME|XXX|HACK|PLACEHOLDER|NotImplementedError|coming soon`: **0 matches** (exit code 1).
- Note for Phase 2 (out of Phase 1 scope, already tracked): `MovementRecorder` (`recorder.py:995, 1495, 1739`) still uses `yaml.safe_load(profile.config_yaml)` for `storage`/`stations`/`transport` fields; switching `recorder.py` to `yaml_safe_load_fast` is minor and non-blocking here since `profile.config_yaml` stays ~6 KB for procedural profiles.

## Human Verification Needed
None required — Phase 1 scope covers Python catalog schema/generator, warehouse config YAML migration, compact SQLite config persistence, and targeted backend/API tests.

## Gaps
None.

## Verdict
**PASSED** (`10/10` must-haves verified, `141/141` targeted pytest cases passing, zero regressions, zero blockers).
