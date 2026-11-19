---
phase: 1
plan: 3
completed_at: 2026-11-19T17:52:49+01:00
duration_minutes: 6
---

# Summary: Plan 1.3 — `ExactOrderStrategy`, `auto_wave_batch_size`, and `PickingOrderGenerator` Wave Dispatch

## Results
- 3 tasks completed
- All verifications passed (`19 passed in 1.45s` in `warehouse_sim/tests/test_pio_generator.py`; `50 passed in 1.90s` across `test_pio_generator.py`, `test_config_schema.py`, and `test_state_repository.py`)

## Tasks Completed
| Task | Description | Commit | Status |
|------|-------------|--------|--------|
| 1 | Extract shared packing/cubature helpers, support `auto_wave_batch_size`, and implement `ExactOrderStrategy` | `927b628` | ✅ |
| 2 | Add `PickingOrderGenerator.generate_exact_orders()` and `generate_wave()` with cursor advancement | `f78c52c` | ✅ |
| 3 | Add unit and persistence tests for exact orders, `auto_wave_batch_size`, and exact wave modes | `9e6ee96` | ✅ |

## Deviations Applied
None — executed as planned.

## Files Changed
- `warehouse_sim/src/generators/pio_generator.py` — Extracted module-level helpers (`_validate_items_cubature`, `_resolve_default_pkv`, `_pack_pattern_key`, `_partition_candidates_into_pallets`, `_build_picking_order_from_pallet`); updated `StatisticalMultiSKUStrategy` (and inherited `ABCVelocityWeightedStrategy`) to honor `auto_wave_batch_size` when `batch_size is None`; implemented `@PIOStrategyRegistry.register("exact_orders", "exact")` `ExactOrderStrategy` (`generate_from_specs`, `generate_orders`) with duplicate SKU aggregation, cubature validation/splitting, pack-pattern sorting, lead/slack timing overrides, and zero `PCG64` PRNG consumption; added `PickingOrderGenerator.rng` property, `_persist_generated_orders()`, `generate_exact_orders()`, and `generate_wave()` (`statistical`, `exact_repeat`, `exact_queue` with `stop` and `fallback_statistical`, plus `exact_wave_cursor` advancement).
- `warehouse_sim/tests/test_pio_generator.py` — Added `test_exact_strategy_registry_lookup`, `test_auto_wave_batch_size_and_legacy_fallback`, `test_exact_order_strategy_specs_aggregation_sorting_and_timing`, `test_exact_order_strategy_cubature_split_cap_and_validation_errors`, `test_generate_exact_orders_persistence_and_prng_invariance`, and `test_generate_wave_exact_repeat_and_exact_queue_modes`.

## Verification
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_pio_generator.py -v`: ✅ Passed (`19 passed in 1.45s`)
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_pio_generator.py warehouse_sim/tests/test_config_schema.py warehouse_sim/tests/test_state_repository.py -v`: ✅ Passed (`50 passed in 1.90s`)
