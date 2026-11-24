# Phase 1 Research — External & Procedural SKU Catalog Schema & Generator

> **Date**: 2026-11-23
> **Scope**: Milestone `v8.0` Phase 1 (`config_schema.py`, `warehouse_sim/config/`, `sim_service.py`, `bootstrap.py`, `runtime.py`, `recorder.py`, and existing test compatibility).
> **Note**: Engine/DB bulk seeding and frontend 10k-SKU UI pagination belong to Phase 2.

---

## 1. Config Loading, SQLite Persistence (`config_yaml`), and Re-Validation Lifecycle

### 1.1 Current Loading & Persistence Flow

| Component | Location | Current Behavior |
|---|---|---|
| `load_warehouse_config(yaml_path)` | `warehouse_sim/src/config_schema.py:390-402` | Checks `Path(yaml_path).is_file()`, calls `yaml.safe_load(f)`, asserts `dict`, returns `WarehouseConfig.model_validate(data)`. No path-resolution context is passed to `WarehouseConfig`. |
| `WarehouseConfig` | `warehouse_sim/src/config_schema.py:228-239` | Requires `items: list[ItemCatalogEntry]`. Cross-field validator `validate_cross_field_rules` (`config_schema.py:240-379`) iterates `self.items`. |
| `SimulationManager.load_config(yaml_path)` | `warehouse_sim/src/services/sim_service.py:555-580` | Calls `load_warehouse_config(yaml_path)`. Reads **verbatim file text** via `Path(yaml_path).read_text(encoding="utf-8")` (`sim_service.py:558-562`), computes SHA-256 `config_hash`, and persists `raw_yaml` into `SimulationProfile.config_yaml` (`models.py:116-122`). |
| `SimulationManager.create_state()` | `warehouse_sim/src/services/sim_service.py:594-606` | Loads `SimulationProfile` by `profile_name` from SQLite and re-validates **without any file path**: `WarehouseConfig.model_validate(yaml.safe_load(profile.config_yaml))` (`sim_service.py:598`). |
| `SimulationManager._load_non_snapshot_state_and_config()` | `warehouse_sim/src/services/sim_service.py:380-389` | Fetches `SimulationProfile` by `state.profile_id` and re-validates **without any file path**: `WarehouseConfig.model_validate(yaml.safe_load(prof.config_yaml))` (`sim_service.py:388`). Used on state resume/branching. |
| `StateBootstrapper.initialize_state_from_config()` | `warehouse_sim/src/simulation/bootstrap.py:41-63` | Takes an already-validated `config: WarehouseConfig`. Only creates a `SimulationProfile` if absent in DB, serializing `yaml.dump(config.model_dump(mode="json"), sort_keys=False)` (`bootstrap.py:54-62`). Iterates `sorted(config.items, key=lambda it: it.item_number)` (`bootstrap.py:242, 298, 347`). |
| `MovementRecorder.reconstruct_snapshot_at()` | `warehouse_sim/src/simulation/recorder.py:993-1000, 1493-1516` | Parses `yaml.safe_load(profile.config_yaml)` strictly for `storage` (`target_hours_of_supply`, `picking_reserve_max_trays`) and `stations`/`transport` (`corridor_b_paths`, `corridor_c_paths`). Does **not** read `items`. |
| `MovementRecorder.get_timeline()` | `warehouse_sim/src/simulation/recorder.py:1737-1744` | Parses `yaml.safe_load(profile.config_yaml)` strictly for `storage`. Does **not** read `items`. |
| `RunnerRegistry.get_or_create_runner()` | `warehouse_sim/backend/runtime.py:1271-1308` | Resolves `candidate_path` on disk and calls `manager.load_config(candidate_path)` (`runtime.py:1298`), or falls back to existing DB `SimulationProfile` (`runtime.py:1300-1304`). |
| `RunnerRegistry.list_profiles_with_states()` | `warehouse_sim/backend/runtime.py:1310-1388` | Reads disk YAML text (`yf.read_text(encoding="utf-8")`) into `ProfileWithStatesDTO.config_yaml` (`runtime.py:1333`), or falls back to `db_p.config_yaml` (`runtime.py:1351`) for DB-only profiles. |

### 1.2 Latent Quirk in `RunnerRegistry`
- `RunnerRegistry.get_or_create_runner()` (`runtime.py:1290`) and `list_profiles_with_states()` (`runtime.py:1320`) look up `parsed.get("profile", {}).get("name", yf.stem)`.
- Actual profile YAMLs (`default_warehouse.yaml:1`, `high_throughput_warehouse.yaml:1`) use top-level `profile_name:`, not `profile: {name: ...}`. Today discovery only works because filenames match `profile_name` (`yf.stem`). Checking `parsed.get("profile_name") or parsed.get("profile", {}).get("name") or yf.stem` is a safe improvement if any YAML filename differs from `profile_name`, though keeping filename == `profile_name` remains standard.

### 1.3 Solving Relative `item_catalog_file` When Re-Parsing `profile.config_yaml` from SQLite
Because `SimulationManager.create_state()` (`sim_service.py:598`) and `_load_non_snapshot_state_and_config()` (`sim_service.py:388`) call `WarehouseConfig.model_validate(yaml.safe_load(profile.config_yaml))` **without any original file path**, storing raw YAML that contains only a relative `item_catalog_file: catalogs/foo.yaml` will fail if CWD differs or if the external catalog file is moved/edited after profile load.

**Recommended self-contained resolution design:**
1. **Resolve external catalog files at `load_warehouse_config(yaml_path)` time** relative to `Path(yaml_path).resolve().parent` (with fallback to `warehouse_sim/config/` if not found relative to `yaml_path.parent` or CWD — see Section 2.2 for test compatibility).
2. **Persist a self-contained YAML in `SimulationProfile.config_yaml` inside `SimulationManager.load_config()`** (`sim_service.py:555-580`):
   - Instead of storing the un-resolved `raw_yaml` containing an unanchored `item_catalog_file` path, embed the **resolved catalog definition** (either the compact `item_catalog` / `procedural_catalog` spec for procedural catalogs, or the explicit catalog `items` / `catalog` payload for small explicit catalogs) into the serialized `config_yaml` stored in SQLite (retaining `item_catalog_file` only as provenance metadata if desired, or replacing it with the embedded catalog block so `WarehouseConfig.model_validate(yaml.safe_load(profile.config_yaml))` never needs disk access).
   - **Important**: For procedural catalogs (e.g., 10,000 SKUs), store the **compact procedural generator specification** (archetypes + seed + `total_skus`) in `config_yaml`, NOT the 10,000 expanded `items:` rows (see Section 4 for empirical 4.44 MB / 6.89 s penalty!).
   - Re-parsing `profile.config_yaml` in `create_state()` and `_load_non_snapshot_state_and_config()` then deterministically re-generates the exact same 10,000 `ItemCatalogEntry` objects in ~43 ms with zero disk dependency and ~3 KB SQLite footprint.

---

## 2. Config Directory Scanning, External Catalog Layout, and Test Compatibility

### 2.1 `RunnerRegistry` Globbing & FastAPI Path Guards
- `RunnerRegistry.get_or_create_runner()` (`backend/runtime.py:1287`) and `list_profiles_with_states()` (`backend/runtime.py:1315`) scan **non-recursively** with `self.config_dir.glob("*.yaml")` and `self.config_dir.glob("*.yml")`.
- `POST /api/profiles/load` (`backend/routes.py:116-125`) validates that any user-supplied `yaml_path` satisfies `target_path.relative_to(registry.config_dir.resolve())`.
- **Conclusion**: Placing external SKU catalog files under **`warehouse_sim/config/catalogs/*.yaml`** ensures:
  1. `RunnerRegistry` never discovers catalog files as warehouse profiles.
  2. Relative paths like `item_catalog_file: catalogs/default_warehouse_catalog.yaml` stay inside `config_dir` and cleanly pass path-traversal checks.

### 2.2 Modules & Tests Reading `warehouse_sim/config/*.yaml` Directly (Impact on Migration)

Two categories of tests read the existing YAML files in `warehouse_sim/config/`:

#### A. Tests that copy raw YAML dicts into `tmp_path` (`yaml.safe_load` -> mutate -> write to `tmp_path`)
These 4 test sites read `default_warehouse.yaml` directly as a dict and write a modified copy to `tmp_path` before loading:
1. `warehouse_sim/tests/test_api_pio_orders.py:521-543` (`tight_cubature_warehouse.yaml` written to `tmp_path / "tight_configs"`).
2. `warehouse_sim/tests/test_api_pio_orders.py:703-726` (`yaml_exact_repeat.yaml`, etc., written to `tmp_path / "yaml_profiles"`).
3. `warehouse_sim/tests/test_sim_service_pio_config.py:560-578` (`tight_cubature.yaml` written to `tmp_path`).
4. `warehouse_sim/tests/test_config_schema.py:546-571` (`_load_default_yaml_dict()` + `_write_yaml_profile()` writing to `tmp_path`).

**Breakage risk & mitigation**: Once `default_warehouse.yaml` is migrated to `item_catalog_file: catalogs/default_warehouse_catalog.yaml`, copying its parsed dict into `tmp_path` means `tmp_path / "catalogs/default_warehouse_catalog.yaml"` does **not** exist.
- **Mitigation**: Either (a) in catalog path resolution, if a relative `item_catalog_file` is not found relative to `yaml_path.parent`, fall back to resolving relative to the built-in `warehouse_sim/config/` directory (e.g. `Path(__file__).resolve().parent.parent / "config"`), AND/OR (b) update those 4 test helpers to resolve `items` or copy/rewrite `item_catalog_file` to an absolute path. Adding the package-`config/` fallback in `resolve_catalog_path()` preserves 100% backward compatibility for all external/test YAML copies automatically.

#### B. Tests asserting exact SKU lists, counts, and inventory totals on migrated profiles
1. `warehouse_sim/tests/test_config_schema.py:211-262`:
   - Asserts `len(cfg.items) == 8` for `default_warehouse.yaml` and `default_warehouse_zero_reserve.yaml`.
   - Asserts field-for-field item equality between `default_warehouse` and `default_warehouse_zero_reserve` (except `initial_picking_reserve_cases == 0` on all 8 items in `zero_reserve`).
   - Asserts `len(cfg.items) == 18` for `high_throughput_warehouse.yaml`.
2. `warehouse_sim/tests/test_simulation_bootstrap.py:82-97, 202`:
   - Asserts `len(items) == 8`, `expected_pallets == 140`, `expected_trays == 145` for `default_warehouse.yaml`.
3. `warehouse_sim/tests/test_api_pio_orders.py:95-100` & `test_sim_service_pio_config.py:157-162`:
   - Asserts `len(available_items) == 8` and `SKU-1001`..`SKU-3002`.
4. `test_simulation_scheduler.py`, `test_e2e_digital_twin.py`, `test_sim_service_pio_config.py`, `test_api_pio_orders.py`, `test_config_schema.py`:
   - Reference `SKU-1001`, `SKU-1002`, `SKU-1003`, `SKU-2001`, `SKU-3002` by exact `item_number` and weights/pallet counts.

**Conclusion**: Migrating `default_warehouse.yaml`, `default_warehouse_zero_reserve.yaml`, and `high_throughput_warehouse.yaml` to external catalogs MUST produce the **exact** 8 / 8 (zero-reserve) / 18 `ItemCatalogEntry` items with identical field values. For `default_warehouse_zero_reserve.yaml`, either use a dedicated `catalogs/default_warehouse_zero_reserve_catalog.yaml` or reference `catalogs/default_warehouse_catalog.yaml` with a profile-level reserve override (e.g., `initial_picking_reserve_cases` override or separate catalog file — a dedicated catalog file keeps the schema minimal and explicit).

---

## 3. Schema Fields & Cross-Field Validation Rules for 10,000+ Procedural SKUs

### 3.1 Exact `ItemCatalogEntry` and `PKVConfig` Fields

From `warehouse_sim/src/config_schema.py:116-140` and `warehouse_sim/src/models.py:176-226`:

- **`ItemCatalogEntry`** (`config_schema.py:132-140`):
  - `item_number: str` — Must be **globally unique** across all items (`models.py:178` enforces `UniqueConstraint("state_id", "item_number", name="uq_item_state_number")`; `bootstrap.py:255, 291` keys dicts by `item_number`). *Note: `WarehouseConfig` does not currently reject duplicate `item_number` or duplicate `version_code` in Pydantic; Phase 1 should add explicit uniqueness checks in `WarehouseConfig.validate_cross_field_rules`.*
  - `name: str` — Required non-empty string (can be auto-generated like `f"{archetype.name_prefix} {idx:05d}"` or `f"{archetype.code}-{idx:05d}"` without per-item manual descriptions).
  - `weight_kg_per_case: float > 0.0`
  - `abc_class: Literal["A", "B", "C"] = "B"` — `ABCVelocityWeightedStrategy` (`pio_generator.py:538-595`) distributes probability across `"A"`, `"B"`, `"C"`. Generating all three classes (e.g., 20% A, 30% B, 50% C) keeps `abc_velocity_weighted` realistic and well-behaved.
  - `initial_high_bay_pallets: int = 20` (`ge=1`)
  - `initial_picking_reserve_cases: int = 0` (`ge=0`)
  - `default_pkv_code: str` — Must exist in `packaging_versions[].version_code`.
  - `packaging_versions: list[PKVConfig]` (`min_length=1`) — `version_code` must be unique within an item (`bootstrap.py:255-283`).

- **`PKVConfig`** (`config_schema.py:116-129`):
  - `version_code: str`
  - `layers_per_pallet: int >= 1`
  - `cases_per_layer: int >= 1`
  - `case_length_m: float > 0.0`
  - `case_width_m: float > 0.0`
  - `case_height_m: float > 0.0`
  - `robot_depalletizable: Optional[bool] = None` — `bootstrap.py:261-264` coerces `None -> True` on `PackagingVersion`, while `bootstrap.py:311-312` samples `rng.random() < stations.global_robot_compatibility_rate` per `LoadingUnit` when `None`.
  - `robot_palletizable: bool = True`
  - Computed `case_volume_m3 = round(case_length_m * case_width_m * case_height_m, 6)` (`config_schema.py:128-129`).

### 3.2 `WarehouseConfig.validate_cross_field_rules` Constraints (`config_schema.py:240-379`)

Every procedural 10,000+ SKU catalog MUST satisfy:
1. **Reserve Capacity Cap (`config_schema.py:243-248`)**:
   $$\sum_{i} \text{initial\_picking\_reserve\_cases}_i \le \text{storage.picking\_reserve\_max\_trays}$$
   - **Trap for 10,000 SKUs**: If `picking_reserve_max_trays` is e.g. `500`–`5000`, setting `initial_picking_reserve_cases >= 1` on every SKU sums to `>= 10,000` and fails validation! Procedural generation must support `initial_picking_reserve_cases: 0` (e.g., zero-reserve start or bounded subset seeding such as first $N$ A-items or deterministic cap $\le$ budget).
2. **Default PKV Existence (`config_schema.py:291-296`)**: `item.default_pkv_code` must be in `{pkv.version_code for pkv in item.packaging_versions}`.
3. **Tray Cubature Fit (`config_schema.py:298-307`)**: If tray cubatures exist, every PKV must satisfy `pkv.case_volume_m3 <= max(tc.max_load_volume_m3) + 1e-6` (for `CUB-TRAY-STD`, `<= 0.07 m³`).
4. **Pallet Cubature Fit (`config_schema.py:309-317`)**: If pallet cubatures exist, every PKV must satisfy `pkv.layers_per_pallet * pkv.cases_per_layer * pkv.case_volume_m3 <= max(pc.max_load_volume_m3) + 1e-6` (for `CUB-EURO-PALLET-STD`, `<= 1.75 m³`).
5. **Outbound Cubature Single-Case Fit (`config_schema.py:320-353`, `pio_generator.py:179-196`)**: Both `exact_orders` validation and runtime `PIOGenerator` require `item.weight_kg_per_case <= target_cubature.max_weight_kg` (also keep `<= 35.0 kg` to fit `CUB-TRAY-STD` if ever checked) and `default_pkv.case_volume_m3 <= target_cubature.max_load_volume_m3`. Also keep `layers_per_pallet * cases_per_layer * weight_kg_per_case <= 1000.0 kg` for realistic Euro pallet loads.
6. **Zero-Worker Robot Compatibility Rule (`config_schema.py:360-371`)**: If `stations.repacking_worker.count == 0`, `global_robot_compatibility_rate` must be `1.0` AND no PKV may have `robot_depalletizable == False`.
7. **Exact Order SKU References (`config_schema.py:336-339`)**: Any SKU referenced in `exact_orders` / `exact_wave_queue` must exist in the resolved `items` list.

### 3.3 Deterministic Procedural Generator Requirements
- **Zero per-item manual descriptions/definitions**: Archetype templates define reusable physical profiles (ABC class, case dimension/weight ranges or fixed geometry, palletization `layers_per_pallet` / `cases_per_layer`, `initial_high_bay_pallets` range, `initial_picking_reserve_cases` rule, `robot_depalletizable` probability/value, and archetype weight/count share).
- **Deterministic PRNG**: Use an isolated seeded generator (`numpy.random.Generator(numpy.random.PCG64(seed))` or `random.Random(seed)`) driven by the catalog's `seed` so identical catalog specs produce bit-for-bit identical `ItemCatalogEntry` lists across runs, Python versions, and SQLite reload cycles.
- **Archetype validation**: Validate archetype bounds (or validate generated items through `WarehouseConfig.validate_cross_field_rules`) so invalid geometry/cubature configurations fail loudly with `ConfigValidationError` / `ValidationError`.

---

## 4. Performance & Serialization Constraints for 10,000+ SKUs

Empirical benchmark run in `warehouse_sim/.venv/bin/python` (Pydantic `2.14.4`, PyYAML `6.0.3` with `CSafeLoader`/`CDumper` available):

| Operation (10,000 `ItemCatalogEntry` items) | Observed Timing / Size | Implication |
|---|---|---|
| `WarehouseConfig.model_validate(d)` | **0.043 s** | Pydantic v2 validation + `validate_cross_field_rules` easily handles 10,000 SKUs in <50 ms. |
| `config.model_dump(mode="json")` | **0.032 s** | In-memory dict dump is fast (<35 ms). |
| `yaml.safe_dump(dumped, sort_keys=False)` | **3.673 s** | Pure-Python YAML dumping of 10k materialized items is slow and produces **4,442,100 bytes (~4.44 MB)**. |
| `yaml.dump(dumped, Dumper=yaml.CDumper)` | **1.038 s** | ~3.5x faster, still produces **4.44 MB** string. |
| `yaml.safe_load(yaml_str)` | **6.893 s** | Pure-Python `yaml.safe_load` on 4.44 MB takes ~6.9 s every time `create_state()` or `_load_non_snapshot_state_and_config()` runs! |
| `yaml.load(yaml_str, Loader=yaml.CSafeLoader)` | **1.821 s** | Still ~1.8 s on 4.44 MB, plus `GET /api/profiles` (`ProfileWithStatesDTO.config_yaml`) would send 4.44 MB over HTTP! |

### Key Design Constraints Derived from Benchmarks
1. **Never materialize 10,000 `items:` into `SimulationProfile.config_yaml`**:
   - Keep `SimulationProfile.config_yaml` compact (~1–5 KB) by storing the **unexpanded catalog specification** (e.g., `item_catalog:` with `procedural:` archetypes + `seed` + `count: 10000`, or resolved inline catalog spec when loaded from `item_catalog_file`).
   - Re-generating 10,000 items in Python from archetypes + `WarehouseConfig.model_validate` takes **<0.15 s** total, avoids a 4.44 MB SQLite `SimulationProfile.config_yaml` row, prevents `GET /api/profiles` payload bloat, and avoids `yaml.safe_load` / `yaml.safe_dump` 3.7–6.9 s bottlenecks.
2. **Use `CSafeLoader` / `CDumper` optionally if loading large explicit YAML catalogs**, falling back to `SafeLoader` / `SafeDumper` if libyaml C extensions aren't present, while keeping procedural catalogs compact.
3. **Avoid quadratic or per-item linear scans in `config_schema.py`**:
   - In `validate_cross_field_rules`: `cubature_map`, `tray_cubatures`, `pallet_cubatures`, and `item_map` are built once (`O(N)`), keeping total validation at ~43 ms for 10,000 SKUs.
   - Add duplicate `item_number` and duplicate `version_code` checks using `set` membership (`O(N)`) so duplicates fail at config validation rather than mid-bootstrap `IntegrityError`.
4. **Watch out for `SimulationManager.get_pio_config()` (`sim_service.py:1141-1162`)** in Phase 2: it returns all `available_items` in `PIOConfigSnapshot` (`O(N)` DTO list), which is fine for Phase 1 schema/tests and will be addressed alongside UI/API pagination in Phase 2.
