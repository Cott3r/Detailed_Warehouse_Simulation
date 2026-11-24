---
phase: 1
plan: 1
wave: 1
depends_on: []
files_modified:
  - warehouse_sim/src/item_catalog.py
  - warehouse_sim/tests/test_item_catalog.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "External SKU catalog YAML files support both explicit `items:` lists and procedural `procedural:` archetype specs via `ItemCatalogFileSpec`."
    - "Procedural archetype generation uses isolated `numpy.random.PCG64` seeding to deterministically generate 10,000+ valid `ItemCatalogEntry` objects without manual per-item descriptions or definitions."
    - "Archetype SKU count allocation via Hamilton largest-remainder apportionment guarantees exact `sum(counts) == total_skus`, unique zero-padded `item_number`s, and optional `max_total_initial_reserve_cases` budget enforcement."
  artifacts:
    - "warehouse_sim/src/item_catalog.py exists with catalog schema models, PCG64 generator, fast PyYAML helpers, and catalog path resolver."
    - "warehouse_sim/tests/test_item_catalog.py passes all unit tests covering 10,000+ SKU determinism, validation, and file loading."
  key_links:
    - "`generate_procedural_items` returns `list[ItemCatalogEntry]` instances using `PKVConfig` so generated SKUs satisfy existing `WarehouseConfig` contracts."
    - "`resolve_catalog_path` searches `base_dir` first, then `CWD` (when `base_dir` is None), then `warehouse_sim/config/` fallback."
---

# Plan 1.1: Procedural Item-Archetype Schema & Deterministic 10,000+ SKU Generator

## Objective
Create the standalone SKU catalog schema, path-resolution utilities, fast PyYAML helpers (`CSafeLoader`/`CDumper` with `SafeLoader`/`SafeDumper` fallback), and deterministic `PCG64` procedural item-archetype generator in `warehouse_sim/src/item_catalog.py` capable of producing 10,000+ valid `ItemCatalogEntry` items without manual per-item descriptions or definitions, verified by comprehensive unit tests in `warehouse_sim/tests/test_item_catalog.py`.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/ROADMAP.md`
- `.gsd/phases/1/RESEARCH.md`
- `warehouse_sim/src/config_schema.py`
- `warehouse_sim/src/models.py`

## Tasks

<task type="auto">
  <name>Define catalog schema models, fast YAML helpers, and path resolution in `warehouse_sim/src/item_catalog.py`</name>
  <files>
    warehouse_sim/src/item_catalog.py
  </files>
  <action>
    Create `warehouse_sim/src/item_catalog.py` with clean, self-contained Pydantic v2 models and YAML helpers (with zero imports from `config_schema.py` to avoid circular dependencies).

    Steps:
    1. Define `DEFAULT_CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"` and fast safe YAML helpers:
       - `_YAML_SAFE_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)`
       - `_YAML_SAFE_DUMPER = getattr(yaml, "CDumper", yaml.SafeDumper)`
       - `yaml_safe_load_fast(raw: str | Any) -> Any` and `yaml_safe_dump_fast(data: Any, *, sort_keys: bool = False) -> str`.
    2. Move/define `ConfigValidationError(ValueError)`, `PKVConfig`, and `ItemCatalogEntry` identically to `warehouse_sim/src/config_schema.py:23-24, 116-140` (preserving exact field names, defaults, `case_volume_m3` computed property, and `ge`/`gt` constraints).
    3. Define range models accepting scalar, 2-element list/tuple `[min, max]`, or `{"min": ..., "max": ...}` dict:
       - `PositiveFloatRangeSpec` (`min > 0.0`, `max >= min`)
       - `IntRangeSpec` (`min`, `max >= min`; reject `bool` values explicitly since `isinstance(True, int)` is `True` in Python) with `PositiveIntRange` (`min >= 1`) and `NonNegativeIntRange` (`min >= 0`) annotated/validated variants.
    4. Define `ItemArchetypeSpec(BaseModel)`:
       - `code: str` (stripped, non-blank)
       - `name_prefix: str` (stripped, non-blank; auto-formats SKU `name` without per-item descriptions)
       - `abc_class: Literal["A", "B", "C"] = "B"`
       - `share_weight: float = Field(default=1.0, gt=0.0)`
       - `count: Optional[int] = Field(default=None, ge=1)`
       - `weight_kg_per_case: PositiveFloatRangeSpec`
       - `case_length_m: PositiveFloatRangeSpec`
       - `case_width_m: PositiveFloatRangeSpec`
       - `case_height_m: PositiveFloatRangeSpec`
       - `layers_per_pallet: PositiveIntRangeSpec`
       - `cases_per_layer: PositiveIntRangeSpec`
       - `initial_high_bay_pallets: PositiveIntRangeSpec = Field(default_factory=lambda: PositiveIntRangeSpec(min=10, max=25))`
       - `initial_picking_reserve_cases: NonNegativeIntRangeSpec = Field(default_factory=lambda: NonNegativeIntRangeSpec(min=0, max=0))`
       - `initial_picking_reserve_prob: float = Field(default=1.0, ge=0.0, le=1.0)`
       - `robot_depalletizable: Optional[bool] = None`
       - `robot_depalletizable_prob: Optional[float] = Field(default=None, ge=0.0, le=1.0)`
       - `robot_palletizable: bool = True`
       - Validate via `model_validator(mode="after")` that `count` and explicit `share_weight` are not both set (`model_fields_set`), and that `robot_depalletizable_prob` and explicit `robot_depalletizable` are not both set (`model_fields_set`).
    5. Define `ProceduralCatalogConfig(BaseModel)`:
       - `seed: int = 42`
       - `total_skus: int = Field(..., ge=1)`
       - `sku_prefix: str = Field(default="SKU-", min_length=1)`
       - `start_index: int = Field(default=1, ge=1)`
       - `sku_zero_pad: int = Field(default=5, ge=1, le=12)`
       - `pkv_prefix: str = Field(default="PKV-", min_length=1)`
       - `max_total_initial_reserve_cases: Optional[int] = Field(default=None, ge=0)`
       - `archetypes: list[ItemArchetypeSpec] = Field(..., min_length=1)`
       - Validate unique `archetype.code` values and consistent `count` / `share_weight` totals (`sum(fixed counts) <= total_skus`, equal if all have explicit `count`, else at least one weighted archetype exists).
    6. Define `ItemCatalogFileSpec(BaseModel)` with `catalog_name: Optional[str] = None`, `description: str = ""`, `items: Optional[list[ItemCatalogEntry]] = None`, `procedural: Optional[ProceduralCatalogConfig] = None`, validating that **exactly one** of `items` (non-empty) or `procedural` is set.
    7. Implement `resolve_catalog_path(catalog_file: str | Path, base_dir: Optional[Path] = None) -> Path` and `load_item_catalog_file(catalog_path: str | Path, base_dir: Optional[Path] = None) -> ItemCatalogFileSpec`.

    AVOID: Importing `config_schema.py` from `item_catalog.py` because `config_schema.py` will import `item_catalog.py`, and avoid using `yaml.CLoader` (unsafe) instead of `yaml.CSafeLoader`.
    USE: `IntRangeSpec` explicit `isinstance(v, bool)` rejection and `DEFAULT_CONFIG_DIR` fallback in `resolve_catalog_path` so copied profile YAMLs in temp directories still find built-in `catalogs/` files.
  </action>
  <verify>
    warehouse_sim/.venv/bin/python -c "from warehouse_sim.src.item_catalog import ItemArchetypeSpec, ProceduralCatalogConfig, ItemCatalogFileSpec, PKVConfig, ItemCatalogEntry, ConfigValidationError; print('OK')"
  </verify>
  <done>
    All catalog models, range validators, fast PyYAML helpers, and `resolve_catalog_path` / `load_item_catalog_file` import cleanly with zero circular dependencies.
  </done>
</task>

<task type="auto">
  <name>Implement deterministic `PCG64` procedural SKU generator and `ItemCatalogFileSpec.resolve_items()`</name>
  <files>
    warehouse_sim/src/item_catalog.py
  </files>
  <action>
    Complete `warehouse_sim/src/item_catalog.py` with deterministic archetype allocation and item generation scaling smoothly to 10,000+ SKUs.

    Steps:
    1. Implement `allocate_archetype_counts(spec: ProceduralCatalogConfig) -> list[int]`:
       - Assign explicit `arch.count` entries directly.
       - Distribute `remaining = spec.total_skus - sum(explicit)` across weight-based archetypes using Hamilton / largest-remainder apportionment (`floors` + descending remainder order, deterministic index tie-breaker).
       - Assert/verify `sum(counts) == spec.total_skus` and every archetype count `>= 0`.
    2. Implement `generate_procedural_items(spec: ProceduralCatalogConfig) -> list[ItemCatalogEntry]`:
       - Create isolated `rng = np.random.Generator(np.random.PCG64(spec.seed))`.
       - Compute `effective_pad = max(spec.sku_zero_pad, len(str(spec.start_index + spec.total_skus - 1)))` so lexicographic sort matches creation order even above 99,999 SKUs.
       - Track `remaining_reserve_budget = spec.max_total_initial_reserve_cases`.
       - For each `(arch, count)` in `zip(spec.archetypes, allocate_archetype_counts(spec))`:
         - If `count == 0`: continue.
         - Sample batch arrays using `rng` (`uniform` for weight/length/width/height when `min < max`, constant arrays when `min == max`; `integers(min, max + 1, size=count)` for `layers_per_pallet`, `cases_per_layer`, `initial_high_bay_pallets`, `initial_picking_reserve_cases`; `random(count)` for `initial_picking_reserve_prob` and `robot_depalletizable_prob` when configured).
         - Round `weight_kg_per_case` to 2 decimals (`max(0.01, ...)`), `case_length_m`/`case_width_m`/`case_height_m` to 3 decimals (`max(0.001, ...)`).
         - Enforce `remaining_reserve_budget` sequentially (`min(cases, remaining_reserve_budget)` and decrement) so total initial picking reserve never exceeds the configured cap.
         - Generate `item_number = f"{spec.sku_prefix}{sku_suffix}"`, `name = f"{arch.name_prefix} {sku_suffix}"`, `pkv_code = f"{spec.pkv_prefix}{sku_suffix}-A"`, and construct `PKVConfig` + `ItemCatalogEntry`.
    3. Implement `ItemCatalogFileSpec.resolve_items(self) -> tuple[list[ItemCatalogEntry], Optional[ProceduralCatalogConfig]]`:
       - Return `(generate_procedural_items(self.procedural), self.procedural)` when `self.procedural is not None`, else `(list(self.items or []), None)`.

    AVOID: Using global `numpy.random` state or Python's unseeded `random` module because determinism across runs and concurrent callers requires an isolated `np.random.Generator(np.random.PCG64(spec.seed))`. Also avoid generating duplicate `item_number`s or skipping `effective_pad` widening for >=100,000 SKUs.
    USE: Batch `PCG64` numpy array draws per archetype so generating 10,000+ `ItemCatalogEntry` objects completes in <0.15 s while remaining bit-for-bit deterministic.
  </action>
  <verify>
    warehouse_sim/.venv/bin/python -c "from warehouse_sim.src.item_catalog import ProceduralCatalogConfig, generate_procedural_items; cfg = ProceduralCatalogConfig(seed=1, total_skus=10000, archetypes=[{'code': 'A', 'name_prefix': 'Item', 'weight_kg_per_case': [2.0, 5.0], 'case_length_m': 0.3, 'case_width_m': 0.2, 'case_height_m': 0.15, 'layers_per_pallet': 5, 'cases_per_layer': 8}]); items = generate_procedural_items(cfg); assert len(items) == 10000 and items[0].item_number == 'SKU-00001' and items[-1].item_number == 'SKU-10000'; print('10k OK')"
  </verify>
  <done>
    `generate_procedural_items` produces 10,000+ `ItemCatalogEntry` items deterministically with exact count allocation, unique zero-padded SKU IDs, auto-generated names, and reserve budget capping.
  </done>
</task>

<task type="auto">
  <name>Write comprehensive unit tests in `warehouse_sim/tests/test_item_catalog.py`</name>
  <files>
    warehouse_sim/tests/test_item_catalog.py
  </files>
  <action>
    Create `warehouse_sim/tests/test_item_catalog.py` testing all catalog schema models, procedural generation invariants, file loading, and error paths.

    Steps:
    1. Test scalar, `[min, max]`, and `{"min": ..., "max": ...}` parsing on float/int ranges, plus rejection of `min > max`, `<= 0` positive bounds, negative reserve min, and boolean inputs (`True`/`False`) in `IntRangeSpec`.
    2. Test `allocate_archetype_counts`: exact fractional Hamilton apportionment across 5 weights summing to `10000` and `10007`, mixed explicit `count` + `share_weight`, and validation errors when `sum(explicit counts) > total_skus`, `sum(explicit counts) != total_skus` with no weighted fallback, or duplicate archetype `code`.
    3. Test 10,000-SKU and 12,500-SKU procedural generation:
       - Verify `len(items) == 10000` (and `12500`), all `item_number`s unique and monotonically sorted (`SKU-00001` .. `SKU-10000`), and zero manual per-item definitions needed.
       - Verify bit-for-bit equality across two independent runs with the same `seed`, and distinct generated values for a different `seed`.
       - Verify `max_total_initial_reserve_cases` cap and `initial_picking_reserve_prob` (`0.0`, `0.5`, `1.0`) enforce `sum(initial_picking_reserve_cases) <= cap`.
       - Verify `robot_depalletizable` fixed (`True`, `False`, `None`) vs `robot_depalletizable_prob` mode and rejection when both are explicitly set.
    4. Test `ItemCatalogFileSpec` and `load_item_catalog_file`:
       - Explicit YAML catalog loads exact items.
       - Procedural YAML catalog resolves 10,000 items.
       - Rejects empty `items: []`, both `items` and `procedural`, neither `items` nor `procedural`, and non-dict YAML.
       - Verifies `resolve_catalog_path` relative `base_dir` priority and `FileNotFoundError` for missing catalog files.

    AVOID: Calling `load_warehouse_config` or touching SQLite in this unit test file (Plan 1.2 tests `WarehouseConfig` and SQLite integration).
    USE: `tmp_path` fixture for temporary catalog YAML files and deterministic assertions.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_item_catalog.py -v
  </verify>
  <done>
    All tests in `warehouse_sim/tests/test_item_catalog.py` pass with 0 failures/skips, verifying 10,000+ SKU procedural determinism, bounds validation, and catalog YAML loading.
  </done>
</task>

## Must-Haves
- [ ] `warehouse_sim/src/item_catalog.py` supports both explicit `items:` and procedural `procedural:` external catalog specs without per-item manual descriptions.
- [ ] `generate_procedural_items` deterministically generates 10,000+ valid `ItemCatalogEntry` items via `PCG64` with unique zero-padded SKU IDs and reserve-budget capping.
- [ ] `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_item_catalog.py -v` passes completely.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in tests
