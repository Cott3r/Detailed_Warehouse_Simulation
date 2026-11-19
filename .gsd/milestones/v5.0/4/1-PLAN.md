---
phase: 4
plan: 1
wave: 1
depends_on: []
files_modified:
  - warehouse_sim/tests/test_config_schema.py
  - warehouse_sim/tests/test_api_pio_orders.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "Temporary YAML profile files containing v5.0 PIO fields (auto_mode: exact_repeat/exact_queue, exact_orders, exact_wave_queue, auto_wave_batch_size, queue_exhausted_behavior, and legacy custom_options['auto_generate_pios']) parse and validate cleanly through load_warehouse_config(yaml_path)."
    - "Invalid exact YAML profile files (unknown SKU, empty inner wave, single-case weight/volume exceeding target_outbound_cubature, or enabled exact mode with empty specs) raise ValidationError/ConfigValidationError via load_warehouse_config(yaml_path)."
    - "YAML-configured exact_repeat, exact_queue (with fallback_statistical), and legacy custom_options['auto_generate_pios']: false profiles execute end-to-end through FastAPI create_app(config_dir=...) -> POST /api/profiles/load -> GET /orders/config -> /control step -> /orders/timeline & /entities/{pio_number}."
    - "Existing default_warehouse.yaml and high_throughput_warehouse.yaml profiles preserve 100% backward compatibility across schema loading, bootstrapping, and deterministic execution."
  artifacts:
    - "warehouse_sim/tests/test_config_schema.py verifies YAML file loading via load_warehouse_config() for v5.0 exact/queued and legacy custom_options profiles"
    - "warehouse_sim/tests/test_api_pio_orders.py verifies YAML-file-to-FastAPI end-to-end profile loading and wave execution"
  key_links:
    - "YAML file -> yaml.safe_load -> load_warehouse_config() -> WarehouseConfig.validate_cross_field_rules() -> RunnerRegistry / POST /api/profiles/load -> StateBootstrapper -> SCPEngine"
---

# Plan 4.1: Backward Compatibility & YAML Profile E2E Verification

## Objective
Verify end-to-end YAML file serialization/loading (`load_warehouse_config()`) and FastAPI profile execution (`POST /api/profiles/load` -> `GET /orders/config` -> wave stepping) for `v5.0` exact/queued YAML profiles, legacy `custom_options['auto_generate_pios']` profiles, and untouched `default_warehouse.yaml` / `high_throughput_warehouse.yaml` reference profiles.

Purpose: Close the Phase 4 YAML-file integration gap noted in `.gsd/phases/4/RESEARCH.md` (Section 2.2) where exact/queued configs had previously been tested via in-memory Python dicts (`WarehouseConfig.model_validate(dict)`) rather than real YAML files loaded from disk through `load_warehouse_config()` and FastAPI `config_dir` discovery.
Output: Extended tests in `warehouse_sim/tests/test_config_schema.py` and `warehouse_sim/tests/test_api_pio_orders.py`, plus verified regression runs across `test_config_schema.py`, `test_simulation_bootstrap.py`, `test_api_pio_orders.py`, and `test_e2e_determinism.py`.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/ROADMAP.md`
- `.gsd/phases/4/RESEARCH.md`
- `warehouse_sim/src/config_schema.py`
- `warehouse_sim/config/default_warehouse.yaml`
- `warehouse_sim/config/high_throughput_warehouse.yaml`
- `warehouse_sim/tests/test_config_schema.py`
- `warehouse_sim/tests/test_api_pio_orders.py`
- `warehouse_sim/tests/test_e2e_determinism.py`

## Tasks

<task type="auto">
  <name>Add disk-backed YAML loading tests for exact, queued, and legacy auto_generate_pios profiles in test_config_schema.py</name>
  <files>
    warehouse_sim/tests/test_config_schema.py
  </files>
  <action>
    Extend `warehouse_sim/tests/test_config_schema.py` with tests that write real `.yaml` files into `tmp_path` (using `yaml.safe_dump` over `default_warehouse.yaml` parsed with `yaml.safe_load`) and pass the file paths to `load_warehouse_config()`.

    Steps:
    1. Keep all existing tests in `warehouse_sim/tests/test_config_schema.py` untouched.
    2. Add `test_load_yaml_exact_repeat_and_exact_queue_profiles(tmp_path: Path)`:
       - Load `warehouse_sim/config/default_warehouse.yaml` with `yaml.safe_load`.
       - Write a `yaml` file configuring `auto_mode: "exact_repeat"`, `auto_wave_batch_size: 2`, and `exact_orders` with multiple SKUs (`SKU-1001`, `SKU-3002`) plus optional `simultaneous_items_picked`, `planned_start_lead_time_s`, and `staging_slack_time_s`; load via `load_warehouse_config(repeat_yaml)` and assert all fields, `auto_generate_pios is True`, and `effective_auto_generate_pios() is True`.
       - Write a second `yaml` file configuring `auto_mode: "exact_queue"`, `exact_wave_queue` (2 waves), and `queue_exhausted_behavior: "fallback_statistical"`; load via `load_warehouse_config(queue_yaml)` and assert `len(cfg.pio_generator.exact_wave_queue) == 2`, `queue_exhausted_behavior == "fallback_statistical"`, and nested line fields match.
       - Write a third `yaml` file setting `custom_options: {"auto_generate_pios": False}` (without top-level `auto_generate_pios`); load via `load_warehouse_config(legacy_yaml)` and assert `cfg.pio_generator.auto_generate_pios is False` and `cfg.pio_generator.effective_auto_generate_pios() is False`.
    3. Add `test_load_yaml_rejects_invalid_exact_configs(tmp_path: Path)`:
       - Verify `load_warehouse_config()` raises `ValidationError` / `ConfigValidationError` when a YAML file defines: (a) an unknown SKU in `exact_orders`, (b) an empty inner wave `[]` in `exact_wave_queue`, (c) a single-case weight overflow against `target_outbound_cubature`, or (d) `auto_mode: "exact_repeat"` with empty `exact_orders` and `auto_generate_pios: true`.

    AVOID: Calling `WarehouseConfig.model_validate(dict)` directly instead of writing `.yaml` files and calling `load_warehouse_config(path)`, because this test specifically proves YAML round-trip parsing and schema validation from disk.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_config_schema.py -v
  </verify>
  <done>
    All existing and newly added YAML file loading tests in `test_config_schema.py` pass with 0 failures.
  </done>
</task>

<task type="auto">
  <name>Add YAML-profile-to-FastAPI end-to-end tests in test_api_pio_orders.py and run reference backward-compatibility suites</name>
  <files>
    warehouse_sim/tests/test_api_pio_orders.py
  </files>
  <action>
    Extend `warehouse_sim/tests/test_api_pio_orders.py` to test loading custom `v5.0` and legacy `.yaml` profile files from disk through FastAPI `create_app(db_url=..., config_dir=tmp_cfg_dir)` and stepping through scheduled waves.

    Steps:
    1. Keep all 9 existing tests in `warehouse_sim/tests/test_api_pio_orders.py` unmodified.
    2. Add `test_yaml_profiles_exact_repeat_exact_queue_and_legacy_disable_e2e(tmp_path: Path)`:
       - Read `warehouse_sim/config/default_warehouse.yaml` via `yaml.safe_load`, create a temporary `config_dir` (`tmp_path / "yaml_profiles"`), and write 3 YAML profiles:
         a. `yaml_exact_repeat.yaml` (`profile_name: "yaml_exact_repeat"`, `pio_generator.auto_mode: "exact_repeat"`, `order_arrival_interval_s: 25.0`, `exact_orders`: 1 multi-SKU order with `SKU-1001: 3`, `SKU-3002: 2`, `planned_start_lead_time_s: 45.0`, `staging_slack_time_s: 240.0`).
         b. `yaml_exact_queue_fallback.yaml` (`profile_name: "yaml_exact_queue_fallback"`, `pio_generator.auto_mode: "exact_queue"`, `order_arrival_interval_s: 20.0`, `queue_exhausted_behavior: "fallback_statistical"`, `auto_wave_batch_size: 2`, `exact_wave_queue`: 2 waves).
         c. `yaml_legacy_disabled.yaml` (`profile_name: "yaml_legacy_disabled"`, `pio_generator.custom_options: {"auto_generate_pios": False}` with no top-level `auto_generate_pios` key).
       - Instantiate `create_app(db_url=f"sqlite:///{tmp_path / 'yaml_e2e.db'}", config_dir=tmp_cfg_dir)` and open `TestClient(app)`.
       - Verify `GET /api/profiles` discovers all 3 YAML profiles.
       - Load `yaml_exact_repeat` (`POST /api/profiles/load`), verify `GET /api/simulation/yaml_exact_repeat/orders/config` reflects the YAML config (`auto_mode == "exact_repeat"`, `next_wave_sim_time == 0.0`), step `1.0s` then `25.0s`, and assert `/orders/timeline` has 2 orders whose `/entities/{pio_number}` item lines match `{"SKU-1001": 3, "SKU-3002": 2}` and `planned_start_time` offsets (`45.0` and `70.0`).
       - Load `yaml_exact_queue_fallback`, step through wave 1 (`1.0s`, `cursor=1`, `remaining_exact_waves=1`), wave 2 (`20.0s`, `cursor=2`, `remaining_exact_waves=0`, `auto_generate_pios=True`), and wave 3 (`20.0s`, fallback statistical wave generates `auto_wave_batch_size=2` additional PIOs while `auto_generate_pios` stays `True`).
       - Load `yaml_legacy_disabled`, verify `GET /api/simulation/yaml_legacy_disabled/orders/config` reports `auto_generate_pios is False` and `next_wave_sim_time is None`, step `240.0s`, and assert `/orders/timeline` has `total_orders == 0`.
    3. Run the combined targeted backward-compatibility check across `test_config_schema.py`, `test_simulation_bootstrap.py`, `test_api_pio_orders.py`, and `test_e2e_determinism.py` (confirming `default_warehouse.yaml` and `high_throughput_warehouse.yaml` determinism and profile isolation pass cleanly).

    AVOID: Modifying `warehouse_sim/config/default_warehouse.yaml` or `warehouse_sim/config/high_throughput_warehouse.yaml`; all new YAML test profiles must live inside pytest's `tmp_path`.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_config_schema.py warehouse_sim/tests/test_simulation_bootstrap.py warehouse_sim/tests/test_api_pio_orders.py warehouse_sim/tests/test_e2e_determinism.py -v
  </verify>
  <done>
    YAML exact/queued and legacy custom_options profiles load and execute cleanly through load_warehouse_config() and FastAPI TestClient, and all tests in test_config_schema.py, test_simulation_bootstrap.py, test_api_pio_orders.py, and test_e2e_determinism.py pass with 0 failures.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `load_warehouse_config()` parses and validates real `.yaml` files with `exact_orders`, `exact_wave_queue`, `auto_wave_batch_size`, and legacy `custom_options['auto_generate_pios']`.
- [ ] FastAPI `POST /api/profiles/load` + `GET /orders/config` + stepping executes YAML-defined `exact_repeat`, `exact_queue` (into `fallback_statistical`), and `custom_options['auto_generate_pios']: false` profiles end-to-end.
- [ ] Existing reference profiles (`default_warehouse.yaml` and `high_throughput_warehouse.yaml`) pass `test_config_schema.py`, `test_simulation_bootstrap.py`, and `test_e2e_determinism.py` with zero regressions.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in tests
