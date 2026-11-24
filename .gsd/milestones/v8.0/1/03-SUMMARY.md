---
phase: 1
plan: 3
completed_at: 2026-11-23T16:17:30+01:00
duration_minutes: 4
---

# Summary: Baseline Profile Migration & 10,000-SKU Reference Catalog/Profile

## Results
- 3/3 tasks completed
- All targeted verifications passed (102/102 tests passing across 5 suites)

## Tasks Completed
| Task | Description | Commit | Status |
|------|-------------|--------|--------|
| 1 | Migrate baseline warehouse profiles to external catalog files under `warehouse_sim/config/catalogs/` | `6f3b28b` | ✅ |
| 2 | Create the 10,000-SKU procedural reference catalog and `warehouse_10000_skus.yaml` profile | `8757d2f` | ✅ |
| 3 | Add 10,000-SKU reference profile tests and run targeted backward-compatibility suite | `5d96f42` | ✅ |

## Deviations Applied
None — executed as planned.

## Files Changed
- `warehouse_sim/config/catalogs/default_warehouse_catalog.yaml` - Extracted exact 8 baseline SKUs (`SKU-1001`..`SKU-3002`) from `default_warehouse.yaml`.
- `warehouse_sim/config/catalogs/high_throughput_warehouse_catalog.yaml` - Extracted exact 18 SKUs (`SKU-HT-101`..`SKU-HT-306`) from `high_throughput_warehouse.yaml`.
- `warehouse_sim/config/default_warehouse.yaml` - Replaced inline `items:` with `item_catalog_file: catalogs/default_warehouse_catalog.yaml`.
- `warehouse_sim/config/default_warehouse_zero_reserve.yaml` - Added `storage.zero_initial_picking_reserve: true` and shared `item_catalog_file: catalogs/default_warehouse_catalog.yaml`.
- `warehouse_sim/config/high_throughput_warehouse.yaml` - Replaced inline `items:` with `item_catalog_file: catalogs/high_throughput_warehouse_catalog.yaml`.
- `warehouse_sim/config/catalogs/warehouse_10000_skus_catalog.yaml` - Added 6-archetype (20% A, 30% B, 50% C) deterministic `PCG64` procedural catalog (`seed: 2026`, `total_skus: 10000`, `2–5` High Bay pallets/SKU totaling `29,510` pallets, `max_total_initial_reserve_cases: 2500`, mixed `robot_depalletizable_prob` and `null`).
- `warehouse_sim/config/warehouse_10000_skus.yaml` - Added 10,000-SKU warehouse profile (`picking_reserve_max_trays: 5000`, 8/3/10 stations, `global_robot_compatibility_rate: 0.85`, `abc_velocity_weighted` PIO strategy).
- `warehouse_sim/tests/test_config_schema.py` - Updated `test_reference_profiles_default_warehouse_zero_reserve`, added `test_reference_profile_warehouse_10000_skus` and `test_runner_registry_ignores_catalogs_subdir`.

## Verification
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_config_schema.py -k "reference_profiles" -v`: ✅ 3 passed, 30 deselected in 0.39s.
- Migrated inventory parity check: ✅ `default_warehouse` (`8` SKUs, `140` pallets, `145` reserve), `default_warehouse_zero_reserve` (`8` SKUs, `140` pallets, `0` reserve), `high_throughput_warehouse` (`18` SKUs, `875` pallets, `805` reserve).
- `warehouse_sim/.venv/bin/python` 10,000-SKU profile check: ✅ 10,000 SKUs (`{'A': 2000, 'B': 3000, 'C': 5000}`), `29,510` High Bay pallets, `2,500` reserve cases, max case weight `20.0 kg`, max pallet weight `800.0 kg`, max case volume `0.040904 m³`, max pallet volume `1.2918 m³`, persisted YAML `6,007` bytes (<10 KB).
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_item_catalog.py warehouse_sim/tests/test_config_schema.py warehouse_sim/tests/test_simulation_bootstrap.py warehouse_sim/tests/test_sim_service_pio_config.py warehouse_sim/tests/test_api_pio_orders.py -v`: ✅ 102 passed, 3 warnings in 35.55s.
