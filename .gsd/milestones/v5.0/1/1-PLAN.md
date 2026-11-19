---
phase: 1
plan: 1
wave: 1
depends_on: []
files_modified:
  - warehouse_sim/src/config_schema.py
  - warehouse_sim/tests/test_config_schema.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "All existing YAML profiles (default_warehouse.yaml, high_throughput_warehouse.yaml) and legacy PIOGeneratorConfig definitions parse identically with zero breaking changes."
    - "Legacy custom_options['auto_generate_pios'] values synchronize cleanly with the first-class PIOGeneratorConfig.auto_generate_pios boolean."
    - "ExactOrderLineSpec, ExactOrderSpec, auto_wave_batch_size, auto_mode, exact_orders, exact_wave_queue, and queue_exhausted_behavior validate bounds, non-empty inner waves, SKU existence, and single-case target cubature fit."
  artifacts:
    - "warehouse_sim/src/config_schema.py exports ExactOrderLineSpec, ExactOrderSpec, and extended PIOGeneratorConfig"
    - "warehouse_sim/tests/test_config_schema.py covers backward compatibility, exact-order schema validation, and cross-field SKU/cubature guards"
  key_links:
    - "PIOGeneratorConfig model_validator synchronizes auto_generate_pios with custom_options['auto_generate_pios']"
    - "WarehouseConfig.validate_cross_field_rules validates exact_orders and exact_wave_queue item_numbers and single-case cubature limits against self.items and target_outbound_cubature"
---

# Plan 1.1: `PIOGeneratorConfig` & Exact Order Schema Extensions

## Objective
Extend `warehouse_sim/src/config_schema.py` with exact picking order specifications (`ExactOrderLineSpec`, `ExactOrderSpec`) and modifiable automatic generation controls (`auto_generate_pios`, `auto_wave_batch_size`, `auto_mode`, `exact_orders`, `exact_wave_queue`, `queue_exhausted_behavior`) while maintaining 100% backward compatibility with existing YAML profiles and legacy `custom_options["auto_generate_pios"]` usage.

Purpose: Provide strict Pydantic v2 validation and cross-field SKU/cubature safety guards for Phase 1's exact generator, engine persistence, and Phase 2/3 API and UI layers.
Output: Updated `warehouse_sim/src/config_schema.py` and expanded unit tests in `warehouse_sim/tests/test_config_schema.py`.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/REQUIREMENTS.md`
- `warehouse_sim/src/config_schema.py`
- `warehouse_sim/tests/test_config_schema.py`
- `warehouse_sim/config/default_warehouse.yaml`

## Tasks

<task type="auto">
  <name>Add ExactOrderLineSpec, ExactOrderSpec, and PIOGeneratorConfig extensions with cross-field validation</name>
  <files>
    warehouse_sim/src/config_schema.py
  </files>
  <action>
    Update `warehouse_sim/src/config_schema.py` to support exact order specs and configurable auto-wave parameters while keeping every existing field and YAML profile 100% backward compatible.

    Steps:
    1. Define `ExactOrderLineSpec(BaseModel)` above `PIOGeneratorConfig`:
       - `item_number: str = Field(..., min_length=1)` with a `@field_validator("item_number")` that strips leading/trailing whitespace and raises `ValueError("item_number must not be blank")` if empty after strip.
       - `cases_needed: int = Field(..., ge=1)`
    2. Define `ExactOrderSpec(BaseModel)` above `PIOGeneratorConfig`:
       - `lines: list[ExactOrderLineSpec] = Field(..., min_length=1)`
       - `simultaneous_items_picked: Optional[int] = Field(default=None, ge=1)`
       - `planned_start_lead_time_s: Optional[float] = Field(default=None, ge=0.0)`
       - `staging_slack_time_s: Optional[float] = Field(default=None, gt=0.0)`
    3. Extend `PIOGeneratorConfig(BaseModel)` with defaulted fields:
       - `auto_generate_pios: bool = Field(default=True)`
       - `auto_wave_batch_size: Optional[int] = Field(default=None, ge=1)`
       - `auto_mode: Literal["statistical", "exact_repeat", "exact_queue"] = Field(default="statistical")`
       - `exact_orders: list[ExactOrderSpec] = Field(default_factory=list)`
       - `exact_wave_queue: list[list[ExactOrderSpec]] = Field(default_factory=list)`
       - `queue_exhausted_behavior: Literal["stop", "fallback_statistical"] = Field(default="stop")`
    4. Add `@model_validator(mode="after")` on `PIOGeneratorConfig` (`validate_and_sync_pio_options`):
       - Legacy `custom_options["auto_generate_pios"]` sync:
         - Use `TypeAdapter(bool).validate_python(self.custom_options["auto_generate_pios"])` when `"auto_generate_pios" in self.custom_options`.
         - If `"auto_generate_pios" not in self.model_fields_set` and `"auto_generate_pios" in self.custom_options`: set `self.auto_generate_pios = parsed_bool`.
         - Else if `"auto_generate_pios" in self.model_fields_set` and `"auto_generate_pios" in self.custom_options`: sync `self.custom_options = {**self.custom_options, "auto_generate_pios": self.auto_generate_pios}`.
       - Reject any empty inner wave in `self.exact_wave_queue` (`any(len(wave) == 0 for wave in self.exact_wave_queue)` -> `raise ValueError(...)`).
       - When `self.auto_generate_pios` is `True`:
         - If `self.auto_mode == "exact_repeat"` and not `self.exact_orders`: raise `ValueError("auto_mode='exact_repeat' requires non-empty exact_orders when auto_generate_pios is True")`.
         - If `self.auto_mode == "exact_queue"` and not `self.exact_wave_queue`: raise `ValueError("auto_mode='exact_queue' requires non-empty exact_wave_queue when auto_generate_pios is True")`.
       - Add a private attribute `_synced_legacy_auto_opt: Optional[bool] = PrivateAttr(default=None)` set during `@model_validator(mode="after")` to the parsed `custom_options.get("auto_generate_pios")` boolean (or `None` if absent).
       - Add helper method `effective_auto_generate_pios(self) -> bool` on `PIOGeneratorConfig`: if `"auto_generate_pios" in self.custom_options` and `TypeAdapter(bool).validate_python(self.custom_options["auto_generate_pios"]) != self._synced_legacy_auto_opt`, return that parsed `custom_options` bool (handling post-load `custom_options` dict mutations); otherwise return `bool(self.auto_generate_pios)` (handling both normal validation and `model_copy(update={"auto_generate_pios": ...})`).
    5. In `WarehouseConfig.validate_cross_field_rules()`, **after** step 4 (SKU PKV resolution so `default_pkv_code` is already validated):
       - Build `item_map = {item.item_number: item for item in self.items}` and resolve `target_cubature = cubature_map[self.pio_generator.target_outbound_cubature]`.
       - Iterate through all `ExactOrderSpec`s in `self.pio_generator.exact_orders` and every wave in `self.pio_generator.exact_wave_queue`:
         - For each line, if `line.item_number not in item_map`, raise `ConfigValidationError(f"Exact order references unknown SKU '{line.item_number}'")`.
         - Look up `item = item_map[line.item_number]` and its `default_pkv` (`version_code == item.default_pkv_code`), and verify `item.weight_kg_per_case <= target_cubature.max_weight_kg + 1e-6` and `default_pkv.case_volume_m3 <= target_cubature.max_load_volume_m3 + 1e-6` (else raise `ConfigValidationError`).

    AVOID: Using Python `bool(raw)` for `custom_options["auto_generate_pios"]` because `bool("false")` evaluates to `True` — use `pydantic.TypeAdapter(bool).validate_python`.
    AVOID: Adding `"auto_generate_pios"` into `custom_options` when it was not already there, because legacy configs leave `custom_options == {}`.
    AVOID: Making any new field required without a default, which would break existing YAML profiles and `PIOGeneratorConfig(...)` call sites.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_config_schema.py -v
  </verify>
  <done>
    All existing tests in test_config_schema.py pass, and ExactOrderLineSpec, ExactOrderSpec, and all 6 new PIOGeneratorConfig fields are importable and validated.
  </done>
</task>

<task type="auto">
  <name>Add unit tests for exact order specs, legacy custom_options sync, and cross-field validation</name>
  <files>
    warehouse_sim/tests/test_config_schema.py
  </files>
  <action>
    Add focused unit tests in `warehouse_sim/tests/test_config_schema.py` covering every new field, validator, and backward-compatibility rule.

    Steps:
    1. Test `PIOGeneratorConfig` backward compatibility: omitting all new fields yields `auto_generate_pios=True`, `auto_wave_batch_size=None`, `auto_mode="statistical"`, `exact_orders=[]`, `exact_wave_queue=[]`, `queue_exhausted_behavior="stop"`, `custom_options={}`.
    2. Test `custom_options={"auto_generate_pios": False}` (legacy form) sets `auto_generate_pios=False`, while explicit `auto_generate_pios=False` with `custom_options={"auto_generate_pios": True}` keeps `False` and syncs `custom_options["auto_generate_pios"]` to `False`. Also test `"false"`/`"invalid"` validation handling.
    3. Test `ExactOrderLineSpec` (`cases_needed >= 1`, non-blank stripped `item_number`) and `ExactOrderSpec` (`min_length=1` lines, optional `simultaneous_items_picked >= 1`, `planned_start_lead_time_s >= 0`, `staging_slack_time_s > 0`).
    4. Test `auto_mode="exact_repeat"` with empty `exact_orders` raises `ValidationError` when `auto_generate_pios=True`, passes when `auto_generate_pios=False`; same for `auto_mode="exact_queue"` with empty `exact_wave_queue`, and reject empty inner wave `exact_wave_queue=[[]]`.
    5. Test `WarehouseConfig` cross-field validation accepts valid `exact_orders` and `exact_wave_queue`, rejects unknown `item_number` in `exact_orders` and `exact_wave_queue` with `ValidationError`, and rejects a valid SKU whose single-case weight/volume exceeds `target_outbound_cubature`.

    USE: `make_valid_config_dict()` helper already present in `test_config_schema.py` so tests remain self-contained and consistent.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_config_schema.py -v
  </verify>
  <done>
    All existing and newly added schema validation tests pass with 0 failures or skipped assertions.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `ExactOrderLineSpec`, `ExactOrderSpec`, and all 6 new `PIOGeneratorConfig` fields exist in `warehouse_sim/src/config_schema.py` with safe defaults.
- [ ] Legacy `custom_options["auto_generate_pios"]` and both reference YAML profiles remain 100% backward compatible.
- [ ] Unknown SKUs, invalid exact-mode configurations, and single-case cubature overflows raise `ValidationError` / `ConfigValidationError`.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in `warehouse_sim/tests/test_config_schema.py`
