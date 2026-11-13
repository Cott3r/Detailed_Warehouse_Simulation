# Plan 2.01 Summary: Core PIO Strategy Architecture, Statistical Distributions & Registry

**Execution Date:** 2026-11-13
**Phase:** 2 — Picking Order Generator
**Plan:** 01
**Wave:** 1
**Status:** Complete

---

## 1. Objectives & Executive Summary

Implemented the extensible Strategy pattern architecture for Picking Order (`PIO`) generation in `warehouse_sim/src/generators/pio_generator.py`:
- Defined `PIOGenerationContext`, domain exceptions `UnknownPIOStrategyError` and `IncompatibleCubatureError`, and added the 1-based `@property line_sequence` to `PickingOrderLine` in `models.py`.
- Implemented discrete distribution sampler `sample_distribution` supporting `POISSON`, `NORMAL`, `UNIFORM`, and `FIXED` with boundary clamping.
- Implemented `BasePIOGenerationStrategy` with deterministic PCG64 PRNG state serialization (`export_rng_state`, `restore_rng_state`).
- Created `PIOStrategyRegistry` with case-insensitive plugin lookup and automatic PRNG initialization.
- Built `StatisticalMultiSKUStrategy` (`"statistical_multi_sku"`) featuring canonical SKU/PKV sorting for database query order invariance, single-case cubature capacity validation, wave sizing via `simultaneous_items_picked`, and pack-pattern line sorting (`-density, -layer_weight, -case_volume_m3, item_number`).
- Authored a comprehensive test suite in `warehouse_sim/tests/test_pio_generator.py` covering registry resolution, distribution sampling means, query-order invariance, pack-pattern sequencing, cubature exceptions, and PRNG export/restore determinism.

---

## 2. Tasks Completed

| Task | Name | Files Modified | Commits | Verification |
|------|------|----------------|---------|--------------|
| 1 | Add line_sequence property to PickingOrderLine and define PIO domain exceptions | `warehouse_sim/src/models.py`, `warehouse_sim/src/generators/pio_generator.py` | `a9dc849` | Python import check + existing pytest suite (26 passed) |
| 2 | Implement PIOStrategyRegistry, StatisticalMultiSKUStrategy, and Pack-Pattern Sorter | `warehouse_sim/src/generators/pio_generator.py` | `9326538` | Python verification command + registry check |
| 3 | Unit tests for Strategy Registry, Distributions, Canonical Sorting, and Pack Patterns | `warehouse_sim/tests/test_pio_generator.py` | `004baf1` | pytest suite (32 passed: 6 new + 26 existing) |

---

## 3. Empirical Verification Evidence

1. **Strategy Registry & Case-Insensitive Lookup:**
   - Lookups for `"statistical_multi_sku"`, `"STATISTICAL_MULTI_SKU"`, and `"  Statistical_Multi_Sku  "` all resolve to `StatisticalMultiSKUStrategy`.
   - Unknown strategy raises `UnknownPIOStrategyError` listing registered strategies.
   - Dynamic plugin registration via `@PIOStrategyRegistry.register("custom_plugin_test")` verified working.

2. **Statistical Distributions Sampling:**
   - 10,000 draws from `POISSON`, `NORMAL`, `UNIFORM` with $\mu = 8.0$ produced sample means within $\pm 0.15$ of $\mu$, with all values $\ge 1$.
   - `FIXED` produced exact integer values.
   - Clamping with `min_val` and `max_val` strictly respected.

3. **Database Query Order Invariance:**
   - Passing `available_items` in canonical vs shuffled order with identical seed yields bit-for-bit identical `PickingOrder` and `PickingOrderLine` sequences, UUIDs, case quantities, and schedule fields.

4. **Pack-Pattern Sequencing:**
   - Lines with varied densities and layer weights verified sorted in descending order:
     `SKU-HIGH` (density 2000, layer 200) $\to$ `SKU-MED2` (density 1000, layer 80) $\to$ `SKU-MED1` (density 1000, layer 50) $\to$ `SKU-LOW` (density 250, layer 20).
   - Sequence indexing strictly verified: `sequence_index` $0..k-1$ and `line_sequence` $1..k$.

5. **Cubature Limit Enforcement:**
   - Single-case volume exceeding target cubature capacity raises `IncompatibleCubatureError`.
   - Single-case weight exceeding target cubature capacity raises `IncompatibleCubatureError`.

6. **PCG64 PRNG State Determinism:**
   - PRNG state export to JSON after generating 5 orders, generating 5 more orders, restoring PRNG state, and generating 5 orders again produced 100% identical orders, line sequences, and quantities.

7. **Test Suite Execution:**
   - Full test run: `warehouse_sim/.venv/bin/pytest warehouse_sim/tests` passed 32/32 tests in 0.61s.

---

## 4. Key Links & Artifacts

- Implementation: `warehouse_sim/src/generators/pio_generator.py`
- Domain Models & Exceptions: `warehouse_sim/src/models.py`
- Test Suite: `warehouse_sim/tests/test_pio_generator.py`

---

## 5. Deviations & Deferred Work

- **Deviations:** None.
- **Deferred Work:** Plan 2.02 implements `PickingOrderGenerator` coordinator with database persistence, `ABCVelocityWeightedStrategy`, cubature overflow splitting/capping, and integration tests.
