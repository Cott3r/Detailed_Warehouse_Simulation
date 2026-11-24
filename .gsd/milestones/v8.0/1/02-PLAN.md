---
phase: 1
plan: 2
wave: 2
depends_on: ["01"]
files_modified:
  - warehouse_sim/src/config_schema.py
  - warehouse_sim/src/services/sim_service.py
  - warehouse_sim/src/simulation/bootstrap.py
  - warehouse_sim/backend/runtime.py
  - warehouse_sim/tests/test_config_schema.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "`WarehouseConfig` accepts inline `items:` (full backward compatibility), external `item_catalog_file:`, or inline `procedural_catalog:`, and rejects missing or conflicting multiple catalog sources."
    - "`WarehouseConfig` rejects duplicate `item_number`s and duplicate PKV `version_code`s during Pydantic validation in O(N) time."
    - "`SimulationProfile.config_yaml` persisted by `SimulationManager.load_config` and `StateBootstrapper.initialize_state_from_config` is self-contained (never relies on external disk files on reload) and compact (~2-4 KB, never materializing 10,000 expanded `items:` rows for procedural catalogs)."
    - "`RunnerRegistry` discovers profile names using `profile_name` before `profile.name` or `yf.stem`."
  artifacts:
    - "warehouse_sim/src/config_schema.py updated with `item_catalog_file`, `procedural_catalog`, `to_persisted_dict()`, `to_persisted_yaml()`, and duplicate SKU/PKV validation."
    - "warehouse_sim/src/services/sim_service.py, bootstrap.py, and runtime.py updated for self-contained compact YAML persistence and fast YAML loading."
    - "warehouse_sim/tests/test_config_schema.py passes all existing and new external/procedural/persistence tests."
  key_links:
    - "`load_warehouse_config(yaml_path)` passes `context={\"base_dir\": path.resolve().parent}` into `WarehouseConfig.model_validate`."
    - "`SimulationManager.load_config()` and `StateBootstrapper.initialize_state_from_config()` persist `config.to_persisted_yaml()` so `create_state()` and `_load_non_snapshot_state_and_config()` re-validate offline without disk lookups."
---

# Plan 1.2: `WarehouseConfig` External/Procedural Integration & Self-Contained Persistence

## Objective
Integrate `warehouse_sim/src/item_catalog.py` into `WarehouseConfig`, `load_warehouse_config`, `SimulationManager`, `StateBootstrapper`, and `RunnerRegistry` so warehouse profiles can reference external catalog YAML files or inline procedural specs while preserving 100% backward compatibility with inline `items:` and storing compact, self-contained YAML in SQLite (`SimulationProfile.config_yaml`).

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/phases/1/RESEARCH.md`
- `warehouse_sim/src/item_catalog.py`
- `warehouse_sim/src/config_schema.py`
- `warehouse_sim/src/services/sim_service.py`
- `warehouse_sim/src/simulation/bootstrap.py`
- `warehouse_sim/backend/runtime.py`
- `warehouse_sim/tests/test_config_schema.py`

## Tasks

<task type="auto">
  <name>Add external/procedural catalog resolution, uniqueness checks, and compact persistence helpers to `warehouse_sim/src/config_schema.py`</name>
  <files>
    warehouse_sim/src/config_schema.py
  </files>
  <action>
    Update `warehouse_sim/src/config_schema.py` to support external `item_catalog_file` and inline `procedural_catalog` while maintaining full backward compatibility with inline `items:`.

    Steps:
    1. Import and re-export from `warehouse_sim.src.item_catalog`: `ConfigValidationError`, `PKVConfig`, `ItemCatalogEntry`, `ItemArchetypeSpec`, `ProceduralCatalogConfig`, `ItemCatalogFileSpec`, `allocate_archetype_counts`, `generate_procedural_items`, `load_item_catalog_file`, `resolve_catalog_path`, `yaml_safe_load_fast`, `yaml_safe_dump_fast` (removing duplicate local class definitions of `ConfigValidationError`, `PKVConfig`, `ItemCatalogEntry` so class identity stays identical across modules).
    2. On `WarehouseConfig` and `StorageConfig`:
       - On `StorageConfig`: add `zero_initial_picking_reserve: bool = Field(default=False, description="When true, overrides initial_picking_reserve_cases to 0 for all loaded/generated items.")`.
       - Change `items: list[ItemCatalogEntry]` default to `Field(default_factory=list)`.
       - Add `item_catalog_file: Optional[str] = Field(default=None, exclude=True)` and `procedural_catalog: Optional[ProceduralCatalogConfig] = Field(default=None, exclude=True)` so `config.model_dump()` continues emitting `items` cleanly (preserving `WarehouseConfig.model_validate(config.model_dump())` round-trips without multi-source collisions) while `to_persisted_dict()` controls compact persistence.
       - Add `@model_validator(mode="before")` `resolve_catalog_source(cls, data: Any, info: ValidationInfo) -> Any`:
         - If `not isinstance(data, dict)` (e.g. already `WarehouseConfig`), return `data`.
         - Shallow-copy `payload = dict(data)`.
         - Determine active source flags (`items` present & non-None, `item_catalog_file` present & non-None, `procedural_catalog` present & non-None).
         - If active source count != 1: raise `ConfigValidationError` explaining that exactly one of `items`, `item_catalog_file`, or `procedural_catalog` must be specified.
         - If `item_catalog_file` is active: validate non-blank string, extract `base_dir = info.context.get("base_dir") if isinstance(info.context, dict) else None`, load via `load_item_catalog_file(payload["item_catalog_file"], base_dir=base_dir)`, call `catalog_spec.resolve_items()`, populate `payload["items"]`, and if `procedural` is not None populate `payload["procedural_catalog"]`.
         - Else if `procedural_catalog` is active: validate `ProceduralCatalogConfig`, set `payload["procedural_catalog"]`, and populate `payload["items"] = generate_procedural_items(proc_spec)`.
         - Else (`items` active): require non-empty list (`if isinstance(payload["items"], list) and len(payload["items"]) == 0: raise ConfigValidationError(...)`).
    3. In `WarehouseConfig.validate_cross_field_rules()`:
       - Require `len(self.items) >= 1`.
       - Before rule 1 (`total_initial_cases > self.storage.picking_reserve_max_trays`): if `self.storage.zero_initial_picking_reserve` is `True`, override all items via `self.items = [item.model_copy(update={"initial_picking_reserve_cases": 0}) for item in self.items]` so shared catalogs cleanly zero out initial SCP reserve before capacity checks and survive `to_persisted_yaml()` round-trips.
       - Add O(N) uniqueness checks: `seen_item_numbers: set[str] = set()` raising `ConfigValidationError(f"Duplicate item_number: '{item.item_number}'")`, and per-item `seen_pkv_codes: set[str] = set()` raising `ConfigValidationError(f"Duplicate PKV version_code '{pkv.version_code}' on item '{item.item_number}'")`.
    4. Add `WarehouseConfig.to_persisted_dict(self) -> dict[str, Any]` and `WarehouseConfig.to_persisted_yaml(self) -> str`:
       - Since `item_catalog_file` and `procedural_catalog` carry `exclude=True`, `self.model_dump(mode="json")` automatically omits both and includes `items`.
       - If `self.procedural_catalog is not None`: build `payload = self.model_dump(mode="json", exclude={"items"})` and set `payload["procedural_catalog"] = self.procedural_catalog.model_dump(mode="json")` so persisted YAML stays ~2-4 KB and regenerates deterministically offline.
       - Else: return `self.model_dump(mode="json")` so explicit `items` are embedded self-contained without external disk dependency.
       - `to_persisted_yaml()` calls `yaml_safe_dump_fast(self.to_persisted_dict(), sort_keys=False)`.
    5. Update `load_warehouse_config(yaml_path: str | Path) -> WarehouseConfig` to parse via `yaml_safe_load_fast` and call `WarehouseConfig.model_validate(data, context={"base_dir": path.resolve().parent})`.

    AVOID: Overriding `WarehouseConfig.model_dump()` to drop `items`, because callers inspecting `config.model_dump()["items"]` expect `items` to be present; use explicit `to_persisted_dict()` / `to_persisted_yaml()` for SQLite persistence. Also avoid mutating the caller's input dictionary in `model_validator(mode="before")`.
    USE: `ValidationInfo.context` (`base_dir`) + `item_catalog.resolve_catalog_path()` fallback so copied YAML dicts in `tmp_path` still resolve built-in `catalogs/` cleanly.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_config_schema.py -v
  </verify>
  <done>
    All existing tests in `test_config_schema.py` pass without regression, and `WarehouseConfig` exposes `to_persisted_yaml()` plus external/procedural catalog validation.
  </done>
</task>

<task type="auto">
  <name>Wire self-contained `to_persisted_yaml()`, fast YAML loading, and `profile_name` discovery into service, bootstrap, and runtime</name>
  <files>
    warehouse_sim/src/services/sim_service.py
    warehouse_sim/src/simulation/bootstrap.py
    warehouse_sim/backend/runtime.py
  </files>
  <action>
    Update SQLite profile persistence, re-validation, and profile scanning to store compact self-contained YAML and support external/procedural catalogs reliably.

    Steps:
    1. In `warehouse_sim/src/services/sim_service.py`:
       - Import `yaml_safe_load_fast` from `warehouse_sim.src.config_schema`.
       - In `SimulationManager.load_config(self, yaml_path: str | Path)` (around lines 555-580): replace `raw_yaml` file-text reading with `persisted_yaml = config.to_persisted_yaml()`, compute `config_hash` from `persisted_yaml`, and persist `persisted_yaml` into `SimulationProfile.config_yaml`. This ensures changes to external catalog files update `config_hash`, eliminates disk dependency during `create_state()`/`resume_state()`, and avoids storing 4.44 MB of expanded items for procedural catalogs.
       - In `_load_non_snapshot_state_and_config()` (line 388) and `create_state()` (line 598): replace `yaml.safe_load(...)` with `yaml_safe_load_fast(...)`.
    2. In `warehouse_sim/src/simulation/bootstrap.py`:
       - In `StateBootstrapper.initialize_state_from_config()` (lines 52-62): replace `config_dict = config.model_dump(mode="json"); yaml_str = yaml.dump(...)` with `yaml_str = config.to_persisted_yaml()`.
    3. In `warehouse_sim/backend/runtime.py`:
       - Import `yaml_safe_load_fast` from `warehouse_sim.src.config_schema`.
       - In `RunnerRegistry.get_or_create_runner()` (lines 1289-1290) and `RunnerRegistry.list_profiles_with_states()` (lines 1319-1320): parse with `yaml_safe_load_fast` and resolve profile name via `(parsed.get("profile_name") if isinstance(parsed, dict) else None) or (parsed.get("profile", {}).get("name") if isinstance(parsed, dict) and isinstance(parsed.get("profile"), dict) else None) or yf.stem`.

    AVOID: Writing expanded 10,000 `items:` to `SimulationProfile.config_yaml` in either `sim_service.py` or `bootstrap.py` (causes multi-second `yaml.dump`/`yaml.safe_load` and 4.44 MB SQLite/HTTP bloat). Also avoid touching `recorder.py` or Phase 2 DB bulk-seeding in `bootstrap.py`.
    USE: `config.to_persisted_yaml()` uniformly in both `SimulationManager.load_config()` and `StateBootstrapper.initialize_state_from_config()`.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_simulation_bootstrap.py warehouse_sim/tests/test_sim_service.py -v
  </verify>
  <done>
    `SimulationManager.load_config`, `StateBootstrapper.initialize_state_from_config`, and `RunnerRegistry` persist compact self-contained YAML, resolve `profile_name` accurately, and pass existing bootstrap and service test suites.
  </done>
</task>

<task type="auto">
  <name>Add `WarehouseConfig`, self-contained SQLite persistence, and 10k-SKU round-trip tests to `warehouse_sim/tests/test_config_schema.py`</name>
  <files>
    warehouse_sim/tests/test_config_schema.py
  </files>
  <action>
    Expand `warehouse_sim/tests/test_config_schema.py` to test every new catalog source path, validation guard, and self-contained persistence guarantee.

    Steps:
    1. Test external `item_catalog_file` with explicit items in `tmp_path` (including relative `catalogs/custom.yaml`) and with procedural spec generating 10,000 SKUs.
    2. Test inline `procedural_catalog` directly inside `WarehouseConfig.model_validate(...)` (10,000 SKUs) and verify `to_persisted_yaml()` produces compact (<10 KB) YAML without expanded `items:` and round-trips through `WarehouseConfig.model_validate(yaml_safe_load_fast(...))` to produce identical `cfg.items`.
    3. Test rejection of: empty `items: []`, zero catalog sources, conflicting multiple sources (`items` + `item_catalog_file`, `items` + `procedural_catalog`, `item_catalog_file` + `procedural_catalog`), missing `item_catalog_file`, duplicate `item_number`, and duplicate PKV `version_code`.
    4. Test `SimulationManager` diskless SQLite reload round-trip using a temporary 20-SKU procedural profile YAML + external catalog file in `tmp_path`: call `load_config(profile_yaml)`, delete BOTH temporary YAML files from disk, then call `create_state(...)`, step/inspect or `resume_state(...)`, and assert all 20 deterministic SKUs exist in SQLite and `profile.config_yaml` contains `procedural_catalog` without expanded `items`. (Keep DB test at 20 SKUs so Phase 1 stays fast; 10,000-SKU DB bulk seeding is Phase 2.)
    5. Test `RunnerRegistry.list_profiles_with_states()` discovers a YAML profile whose filename differs from its top-level `profile_name:` while ignoring `catalogs/*.yaml`.
    6. Test `storage.zero_initial_picking_reserve: true` zeroes `initial_picking_reserve_cases` across both external explicit catalogs and procedural catalogs (even when raw catalog reserve cases would exceed `picking_reserve_max_trays`), and preserves zero reserve across `to_persisted_yaml()` round-trips.

    AVOID: Running 10,000-SKU SQLite row insertion (`create_state`) in Phase 1 tests because Phase 2 implements bulk SQLite seeding.
    USE: `20`-SKU procedural catalog for SQLite end-to-end `SimulationManager` diskless persistence test, and `10,000`-SKU procedural catalog for `WarehouseConfig` / `to_persisted_yaml()` validation & round-trip tests.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_item_catalog.py warehouse_sim/tests/test_config_schema.py -v
  </verify>
  <done>
    All tests in `test_item_catalog.py` and `test_config_schema.py` pass, proving inline backward compatibility, external & 10k-SKU procedural validation, compact SQLite persistence, and diskless reload.
  </done>
</task>

## Must-Haves
- [ ] Inline `items:`, external `item_catalog_file:`, and inline `procedural_catalog:` all validate through `WarehouseConfig` with strict mutual-exclusion and duplicate `item_number`/`version_code` checks.
- [ ] `SimulationProfile.config_yaml` stores compact, self-contained YAML (`config.to_persisted_yaml()`) without materializing 10,000 `items:` rows and reloads cleanly with external files removed.
- [ ] Targeted tests in `test_item_catalog.py`, `test_config_schema.py`, `test_simulation_bootstrap.py`, and `test_sim_service.py` pass without regressions.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in tests
