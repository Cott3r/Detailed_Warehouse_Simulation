---
phase: 2
plan: "01"
wave: 1
depends_on: []
files_modified:
  - warehouse_sim/src/models.py
  - warehouse_sim/src/generators/pio_generator.py
  - warehouse_sim/tests/test_pio_generator.py
autonomous: true
gap_closure: false
must_haves:
  truths:
    - "BasePIOGenerationStrategy exports and restores PCG64 PRNG state deterministically via JSON"
    - "PIOStrategyRegistry registers and instantiates strategies with case-insensitive lookup including statistical_multi_sku"
    - "StatisticalMultiSKUStrategy samples SKU counts and case counts according to POISSON, UNIFORM, NORMAL, and FIXED distributions clamped to valid ranges"
    - "Available items and packaging versions are canonically sorted before PRNG selection to ensure database query order invariance"
    - "PickingOrderLine entries are sorted in descending pack-pattern order (density, layer weight, case volume, lexical item_number) with sequence_index 0..k-1"
    - "IncompatibleCubatureError is raised if any item's single case exceeds target cubature maximum load volume or weight"
  artifacts:
    - warehouse_sim/src/generators/pio_generator.py
    - warehouse_sim/tests/test_pio_generator.py
  key_links:
    - "BasePIOGenerationStrategy restores bit_generator state compatible with StateRepository PRNG state"
    - "PIOStrategyRegistry resolves strategy by config.strategy_name or raises UnknownPIOStrategyError"
---

# Plan 2.01: Core PIO Strategy Architecture, Statistical Distributions & Registry

## Objective
Implement the foundational Strategy pattern architecture for Picking Order (`PIO`) generation in `warehouse_sim/src/generators/pio_generator.py`. This includes `PIOGenerationContext`, domain exceptions (`UnknownPIOStrategyError`, `IncompatibleCubatureError`), distribution sampling helpers (`POISSON`, `UNIFORM`, `NORMAL`, `FIXED`), `BasePIOGenerationStrategy` with deterministic `PCG64` PRNG state export/restore, `PIOStrategyRegistry` with plugin registration and case-insensitive resolution, `StatisticalMultiSKUStrategy` (`"statistical_multi_sku"`), canonical SKU/PKV sorting to ensure database query order invariance, single-case cubature validation, and density/weight-based pack-pattern sequence sorting with `sequence_index` (0..k-1) and `line_sequence` (1..k).

## Context
Load these files for context:
- .gsd/SPEC.md
- .gsd/REQUIREMENTS.md (REQ-04, REQ-05)
- Documentation/03_Picking_Order_Generator.md
- warehouse_sim/src/config_schema.py
- warehouse_sim/src/models.py
- warehouse_sim/src/database.py

## Tasks

<task type="auto">
  <name>Add line_sequence property to PickingOrderLine and define PIO domain exceptions</name>
  <files>
    warehouse_sim/src/models.py
    warehouse_sim/src/generators/pio_generator.py
  </files>
  <action>
    1. In `warehouse_sim/src/models.py`, add `@property def line_sequence(self) -> int` to `PickingOrderLine` returning `self.sequence_index + 1`, and `@line_sequence.setter def line_sequence(self, value: int) -> None` setting `self.sequence_index = max(0, value - 1)`. Also define domain exceptions `UnknownPIOStrategyError(DomainError)` and `IncompatibleCubatureError(DomainError)` in `models.py` (and re-export in `pio_generator.py`).
    2. In `warehouse_sim/src/generators/pio_generator.py`, create the frozen dataclass `PIOGenerationContext` containing:
       - `state_id: UUID`
       - `current_sim_time: float`
       - `config: PIOGeneratorConfig`
       - `available_items: list[Item]`
       - `pkvs_by_item_id: dict[UUID, list[PackagingVersion]]`
       - `target_cubature: LoadingUnitCubature`
       - `target_loading_aid: LoadingAid`
       - `fastest_picking_case_time_s: float`
       - `picking_reserve_to_station_transit_s: float`
    3. Implement statistical sampling helper functions for discrete draws:
       - `sample_distribution(rng: np.random.Generator, dist_type: str, mu: float, min_val: int = 1, max_val: Optional[int] = None) -> int`:
         - `POISSON`: `val = int(rng.poisson(lam=max(0.01, mu)))`
         - `NORMAL`: `val = int(round(rng.normal(loc=mu, scale=max(0.1, 0.35 * mu))))`
         - `UNIFORM`: `low = max(1, int(round(0.5 * mu)))`, `high = max(low + 1, int(round(1.5 * mu)))`, `val = int(rng.integers(low=low, high=high + 1))`
         - `FIXED`: `val = int(round(mu))`
         - Clamped to `val >= min_val` and `val <= max_val` if `max_val` provided.
    4. Implement `BasePIOGenerationStrategy(ABC)`:
       - `__init__(self, config: PIOGeneratorConfig, rng: np.random.Generator)`
       - `@abstractmethod def generate_orders(self, context: PIOGenerationContext, batch_size: Optional[int] = None) -> list[tuple[PickingOrder, list[PickingOrderLine]]]`
       - `export_rng_state(self) -> str` returning `json.dumps(self.rng.bit_generator.state)`
       - `restore_rng_state(self, rng_state_json: str) -> None` updating `self.rng.bit_generator.state = json.loads(rng_state_json)`
    
    AVOID: Unseeded PRNGs, `random` standard library, or non-deterministic dictionary iteration.
    USE: `numpy.random.Generator` backed by `numpy.random.PCG64`.
  </action>
  <verify>
    warehouse_sim/.venv/bin/python -c "from warehouse_sim.src.generators.pio_generator import PIOGenerationContext, BasePIOGenerationStrategy, sample_distribution; import numpy as np; rng = np.random.Generator(np.random.PCG64(42)); print(sample_distribution(rng, 'POISSON', 4.0))"
  </verify>
  <done>
    `line_sequence` property exists on `PickingOrderLine`, `PIOGenerationContext`, domain exceptions, and `BasePIOGenerationStrategy` with PRNG export/restore are implemented and importable.
  </done>
</task>

<task type="auto">
  <name>Implement PIOStrategyRegistry, StatisticalMultiSKUStrategy, and Pack-Pattern Sorter</name>
  <files>
    warehouse_sim/src/generators/pio_generator.py
  </files>
  <action>
    1. Implement `PIOStrategyRegistry`:
       - `_strategies: ClassVar[dict[str, type[BasePIOGenerationStrategy]]] = {}`
       - `@classmethod def register(cls, *names: str) -> Callable[[type[T]], type[T]]`: decorator registering one or more lowercase names.
       - `@classmethod def get(cls, name: str) -> type[BasePIOGenerationStrategy]`: retrieves strategy class or raises `UnknownPIOStrategyError` listing registered strategies.
       - `@classmethod def create(cls, config: PIOGeneratorConfig, rng: Optional[np.random.Generator] = None) -> BasePIOGenerationStrategy`: creates strategy instance with provided `rng` or new `np.random.Generator(np.random.PCG64(config.random_seed))`.
    2. Implement `StatisticalMultiSKUStrategy(BasePIOGenerationStrategy)`:
       - Registered under `"statistical_multi_sku"` (primary YAML config strategy name; also support case-insensitive lookup).
       - Single-case cubature check: iterate all `context.available_items` and their default/available PKVs; if any single case volume exceeds `context.target_cubature.max_load_volume_m3 + 1e-6` or weight exceeds `context.target_cubature.max_weight_kg + 1e-6`, raise `IncompatibleCubatureError`.
       - Canonical sorting: sort `context.available_items` by `item.item_number ASC`, and each item's PKVs by `pkv.version_code ASC`.
       - Wave sizing: if `batch_size is None`, compute `effective_batch_size = max(1, int(round(config.simultaneous_items_picked / config.avg_items_needed_per_order)))`; otherwise use `batch_size`.
       - For each order to generate (`effective_batch_size` orders):
         - Sample distinct SKU count $K$ via `sample_distribution(self.rng, config.sku_count_distribution, config.avg_items_needed_per_order, min_val=1, max_val=len(context.available_items))`.
         - Select $K$ distinct items using `self.rng.choice(len(sorted_items), size=K, replace=False)`.
         - For each chosen item:
           - Resolve PKV: `item.default_pkv_id` if present in item's PKVs, else first canonically sorted PKV.
           - Sample cases required via `sample_distribution(self.rng, config.cases_per_item_distribution, config.avg_cases_per_item, min_val=1)`.
       - Pack-pattern sorting:
         - Sort lines within the order by:
           `density = item.weight_kg_per_case / max(1e-9, pkv.case_volume_m3)`
           `layer_weight = pkv.cases_per_layer * item.weight_kg_per_case`
           `sort_key = (-round(density, 6), -round(layer_weight, 6), -round(pkv.case_volume_m3, 6), item.item_number)`
         - Assign `sequence_index = 0, 1, ..., k-1` (and `line_sequence = 1..k`).
       - Construct `PickingOrder` and `PickingOrderLine` objects:
         - `total_cases_required = sum(l.cases_required for l in lines)`
         - `target_cubature_id = context.target_cubature.id`
         - `state_id = context.state_id`
         - `pio_number = f"PIO-{order_idx:06d}"`
         - Deterministic UUIDs: `order_id = uuid5(context.state_id, f"PIO:{order_idx}")`, `line_id = uuid5(order_id, f"POL:{line_idx}")`
    
    AVOID: Modifying `context.available_items` in-place.
    USE: Deterministic `uuid5`, canonical sorting before any PRNG call, and strict descending density/layer-weight ordering.
  </action>
  <verify>
    warehouse_sim/.venv/bin/python -c "from warehouse_sim.src.generators.pio_generator import PIOStrategyRegistry; print(list(PIOStrategyRegistry._strategies.keys()))"
  </verify>
  <done>
    `PIOStrategyRegistry` registers `"statistical_multi_sku"`, and `StatisticalMultiSKUStrategy` executes canonical sorting, wave sizing, and pack-pattern line ordering.
  </done>
</task>

<task type="auto">
  <name>Unit tests for Strategy Registry, Distributions, Canonical Sorting, and Pack Patterns</name>
  <files>
    warehouse_sim/tests/test_pio_generator.py
  </files>
  <action>
    Create `warehouse_sim/tests/test_pio_generator.py` covering:
    1. `test_strategy_registry_registration_and_lookup`: Verify registered strategies can be looked up case-insensitively, and unknown strategy raises `UnknownPIOStrategyError` listing registered names. Verify custom `@PIOStrategyRegistry.register("custom_plugin")` works.
    2. `test_statistical_distributions_sampling`: Test `POISSON`, `NORMAL`, `UNIFORM`, `FIXED` distributions across 10,000 draws to ensure sample mean is within reasonable delta of $\mu$ and all draws satisfy $\ge 1$.
    3. `test_canonical_sku_sorting_invariance`: Verify that passing `available_items` in shuffled order yields the exact same generated orders, SKUs, and case quantities because internal canonical sorting by `item_number ASC` normalizes order.
    4. `test_pack_pattern_line_sequencing`: Create items with diverse case densities and layer weights; verify that resulting `PickingOrderLine` entries are sorted strictly by descending density and layer weight, with `sequence_index` 0..k-1 and `line_sequence` 1..k.
    5. `test_incompatible_cubature_error_raised`: Verify that if an item has a single case volume or weight exceeding `target_cubature`, `StatisticalMultiSKUStrategy` raises `IncompatibleCubatureError`.
    6. `test_prng_state_export_and_restore_pure_strategy`: Verify that generating 5 orders, exporting PRNG state, generating 5 more orders, restoring PRNG state, and generating 5 orders produces identical orders and lines.
    
    AVOID: Test flakiness from unseeded random draws or insufficient sample sizes.
    USE: Fixed seeds (`seed=42`) and `warehouse_sim/.venv/bin/pytest`.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_pio_generator.py -v
  </verify>
  <done>
    All unit tests in `warehouse_sim/tests/test_pio_generator.py` pass cleanly.
  </done>
</task>

</tasks>

## Must-Haves
After all tasks complete, verify:
- [ ] `BasePIOGenerationStrategy` exports and restores PCG64 PRNG state deterministically via JSON
- [ ] `PIOStrategyRegistry` registers and instantiates strategies with case-insensitive lookup including `statistical_multi_sku`
- [ ] `StatisticalMultiSKUStrategy` samples SKU counts and case counts according to `POISSON`, `UNIFORM`, `NORMAL`, and `FIXED` distributions clamped to valid ranges
- [ ] Available items and packaging versions are canonically sorted before PRNG selection to ensure database query order invariance
- [ ] `PickingOrderLine` entries are sorted in descending pack-pattern order (density, layer weight, case volume, lexical item_number) with `sequence_index` 0..k-1
- [ ] `IncompatibleCubatureError` is raised if any item's single case exceeds target cubature maximum load volume or weight

## Success Criteria
- [ ] All 3 tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in existing tests (`warehouse_sim/.venv/bin/pytest`)
