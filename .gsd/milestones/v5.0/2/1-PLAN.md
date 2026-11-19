---
phase: 2
plan: 1
wave: 1
depends_on: []
files_modified:
  - warehouse_sim/src/services/sim_service.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "SimulationManager._config stays strictly synchronized with self._engine.config across create_state(), resume_state(), revert_to_checkpoint(), rewind_to_time(), restart_state(), pause(), step(), _run_loop(), and update_pio_config()."
    - "SimulationManager.get_pio_config() returns a PIOConfigSnapshot containing effective live PIOGeneratorConfig, exact_wave_cursor, remaining_exact_waves, next_wave_sim_time, target_cubature limits, and available_items catalog metadata."
    - "SimulationManager.update_pio_config() validates and applies live PIOGeneratorConfig changes via SCPEngine.update_pio_config(), syncs self._config, updates hours_of_supply, records telemetry, refreshes cached metrics and snapshot, and returns updated PIOConfigSnapshot."
    - "SimulationManager.trigger_pio_batch() preserves existing positional/keyword calls while supporting mode ('statistical' | 'exact'), strategy_name, sku_count_distribution, cases_per_item_distribution, planned_start_lead_time_s, staging_slack_time_s, and exact_orders without advancing PCG64 PRNG in exact mode."
  artifacts:
    - "warehouse_sim/src/services/sim_service.py defines TargetCubatureSummaryDTO, AvailableCatalogItemDTO, and PIOConfigSnapshot"
    - "warehouse_sim/src/services/sim_service.py implements get_pio_config(), update_pio_config(), and extended trigger_pio_batch()"
  key_links:
    - "SimulationManager._sync_config_from_engine() aligns self._config with self._engine.config after every engine state transition or slice execution"
    - "SimulationManager.update_pio_config() delegates to SCPEngine.update_pio_config() with reset_queue_cursor=reset_exact_wave_cursor and refreshes _cached_metrics and _cached_snapshot"
    - "SimulationManager.trigger_pio_batch() dispatches exact orders to PickingOrderGenerator.generate_exact_orders() and statistical batches to PickingOrderGenerator.generate_and_persist(), keeping self._engine.rng and self._engine.generator in sync"
---

# Plan 2.1: `SimulationManager` PIO Config DTOs, Live Update & Extended Batch Generation

## Objective
Expose live PIO configuration inspection (`get_pio_config()`), live PIO configuration modification (`update_pio_config()`), and backward-compatible statistical/exact manual batch generation (`trigger_pio_batch()`) on `SimulationManager`, while fixing the `self._config` vs. `self._engine.config` synchronization gap across all lifecycle, step, background loop, rewind, and resume methods.

Purpose: Provide a thread-safe, SQLite-consistent service facade wiring Phase 1's `SCPEngine.update_pio_config()` and `PickingOrderGenerator.generate_exact_orders()` for both Python callers and Phase 2's FastAPI backend.
Output: Updated `warehouse_sim/src/services/sim_service.py` with new Pydantic DTOs and service methods.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/phases/2/RESEARCH.md`
- `warehouse_sim/src/config_schema.py`
- `warehouse_sim/src/generators/pio_generator.py`
- `warehouse_sim/src/simulation/engine.py`
- `warehouse_sim/src/services/sim_service.py`

## Tasks

<task type="auto">
  <name>Add PIOConfigSnapshot DTOs, sync self._config across lifecycle/execution paths, and implement get_pio_config()</name>
  <files>
    warehouse_sim/src/services/sim_service.py
  </files>
  <action>
    Update `warehouse_sim/src/services/sim_service.py` to define the PIO config & catalog DTOs, enforce `self._config = self._engine.config` synchronization everywhere `SCPEngine` updates or restores config, and implement `SimulationManager.get_pio_config()`.

    Steps:
    1. Import `Sequence` from `typing`, `ConfigValidationError`, `ExactOrderSpec`, `PIOGeneratorConfig` from `warehouse_sim.src.config_schema`, `PIOStrategyRegistry` from `warehouse_sim.src.generators.pio_generator`, and `EventType` from `warehouse_sim.src.simulation.clock`.
    2. Define Pydantic v2 DTOs alongside the existing DTOs (around lines 93-165):
       - `TargetCubatureSummaryDTO(BaseModel)`:
         - `name: str`
         - `loading_aid_code: str`
         - `max_load_volume_m3: float`
         - `max_weight_kg: float`
       - `AvailableCatalogItemDTO(BaseModel)`:
         - `item_number: str`
         - `name: str`
         - `abc_class: Literal["A", "B", "C"]`
         - `weight_kg_per_case: float`
         - `default_pkv_code: str`
         - `cases_per_layer: int`
         - `layers_per_pallet: int`
         - `case_volume_m3: float`
       - `PIOConfigSnapshot(BaseModel)`:
         - `state_id: UUID`
         - `profile_name: str`
         - `sim_time: float`
         - `pio_config: PIOGeneratorConfig`
         - `exact_wave_cursor: int`
         - `remaining_exact_waves: int`
         - `next_wave_sim_time: Optional[float] = None`
         - `target_cubature: TargetCubatureSummaryDTO`
         - `available_items: list[AvailableCatalogItemDTO] = Field(default_factory=list)`
    3. Add internal helper `_sync_config_from_engine(self) -> None` on `SimulationManager`:
       - When `self._engine is not None`: set `self._config = self._engine.config`.
       - Call `self._sync_config_from_engine()` immediately after `SCPEngine(...)` creation and after every engine execution/restore call in:
         - `create_state()` (pass `self._config` to `_build_metrics_snapshot_in_uow`)
         - `resume_state()` (sync AFTER `self._engine = SCPEngine(state_id, config, self.db)` so `state.pio_config_json` loaded into `self._engine.config` replaces the raw YAML `config`, and pass `self._config` to `_build_metrics_snapshot_in_uow`)
         - `revert_to_checkpoint()` (before `_build_metrics_snapshot_in_uow`)
         - `rewind_to_time()` (before `_build_metrics_snapshot_in_uow`)
         - `restart_state()` (before `_build_metrics_snapshot_in_uow`)
         - `pause()` (before `_build_metrics_snapshot_in_uow`)
         - `step()` (immediately after `self._engine.run_slice(...)` so `exact_queue` exhaustion flipping `auto_generate_pios=False` is reflected immediately)
         - `_run_loop()` (inside `with self._lock:` immediately after `self._engine.run_slice(...)`)
    4. Implement `get_pio_config(self) -> PIOConfigSnapshot`:
       - Acquire `self._lock`.
       - If `self._active_state_id is None or self._engine is None`: raise `StateNotFoundError("No active state initialized.")`.
       - Call `self._sync_config_from_engine()`.
       - In `with self.db.unit_of_work() as uow:`:
         - Load `st = uow.states.get_by_id(self._active_state_id)` (raise `StateNotFoundError` if `None`).
         - Resolve `effective_pio = self._engine.config.pio_generator`; ensure `auto_generate_pios` matches `bool(self._engine.auto_generate_pios)` via `model_copy(update=...)` if they ever differ.
         - Compute `remaining_exact_waves = max(0, len(effective_pio.exact_wave_queue) - st.exact_wave_cursor)` when `effective_pio.auto_mode == "exact_queue"` else `0`.
         - Compute `next_wave_sim_time`: if `self._engine.auto_generate_pios`, take `min((ev.sim_time for ev in self._engine.events if ev.event_type == EventType.PIO_WAVE_ARRIVAL), default=None)`, else `None`.
         - Resolve `target_cubature` from `self._config.cubatures` matching `effective_pio.target_outbound_cubature` (raising `ConfigValidationError` if missing).
         - Build `available_items` sorted by `item.item_number` ASC from `self._config.items`, resolving each item's default `PKVConfig` matching `item.default_pkv_code` (fallback `item.packaging_versions[0]`).
         - Resolve `profile_name = self._active_profile_name or (prof.profile_name if (prof := uow.profiles.get_by_id(st.profile_id)) else "")`.
         - Return `PIOConfigSnapshot(...)`.

    AVOID: Reading `self._config` in `resume_state()` before `SCPEngine` loads `state.pio_config_json`, because `resume_state()` must reflect the persisted live PIO configuration rather than stale profile YAML.
    USE: `Field` from `pydantic` (import `Field` in `sim_service.py` if not already imported) for `default_factory=list`.
  </action>
  <verify>
    warehouse_sim/.venv/bin/python -c "from warehouse_sim.src.services.sim_service import SimulationManager, PIOConfigSnapshot, AvailableCatalogItemDTO, TargetCubatureSummaryDTO; print('DTOs OK')" && warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_sim_service.py -v
  </verify>
  <done>
    DTOs import cleanly, `self._config` stays synced with `self._engine.config` across all 8 lifecycle/execution methods, `get_pio_config()` returns complete live config + cursor + next wave + cubature + sorted SKU catalog metadata, and all existing tests in `test_sim_service.py` pass.
  </done>
</task>

<task type="auto">
  <name>Implement SimulationManager.update_pio_config() with live engine delegation and cache refresh</name>
  <files>
    warehouse_sim/src/services/sim_service.py
  </files>
  <action>
    Implement `SimulationManager.update_pio_config(...)` in `warehouse_sim/src/services/sim_service.py` so callers can pass either a full `PIOGeneratorConfig`, a partial `dict`, or keyword field overrides (including clearing `auto_wave_batch_size` back to `None`), delegating validation and scheduling to `SCPEngine.update_pio_config()`.

    Steps:
    1. Define module-level sentinel `_UNSET: Any = object()`.
    2. Implement `update_pio_config(...) -> PIOConfigSnapshot`:
       ```python
       def update_pio_config(
           self,
           updates: Optional[PIOGeneratorConfig | dict[str, Any]] = None,
           *,
           auto_generate_pios: Optional[bool] = None,
           auto_mode: Optional[Literal["statistical", "exact_repeat", "exact_queue"]] = None,
           auto_wave_batch_size: Any = _UNSET,
           order_arrival_interval_s: Optional[float] = None,
           strategy_name: Optional[str] = None,
           avg_items_needed_per_order: Optional[float] = None,
           sku_count_distribution: Optional[Literal["POISSON", "NORMAL", "FIXED"]] = None,
           avg_cases_per_item: Optional[float] = None,
           cases_per_item_distribution: Optional[Literal["POISSON", "NORMAL", "UNIFORM", "FIXED"]] = None,
           simultaneous_items_picked: Optional[int] = None,
           planned_start_lead_time_s: Optional[float] = None,
           staging_slack_time_s: Optional[float] = None,
           target_outbound_cubature: Optional[str] = None,
           random_seed: Optional[int] = None,
           custom_options: Optional[dict[str, Any]] = None,
           exact_orders: Optional[Sequence[ExactOrderSpec | dict[str, Any]]] = None,
           exact_wave_queue: Optional[Sequence[Sequence[ExactOrderSpec | dict[str, Any]]]] = None,
           queue_exhausted_behavior: Optional[Literal["stop", "fallback_statistical"]] = None,
           reset_exact_wave_cursor: Optional[bool] = None,
           reschedule_pending_wave: bool = True,
       ) -> PIOConfigSnapshot:
       ```
    3. Inside `with self._lock:`:
       - Require `self._active_state_id is not None and self._engine is not None` else raise `StateNotFoundError("No active state initialized.")`.
       - Sync `self._sync_config_from_engine()`.
       - Start from `base_dict = self._engine.config.pio_generator.model_dump(mode="python")` and set `base_dict["auto_generate_pios"] = bool(self._engine.auto_generate_pios)`.
       - If `updates` is a `PIOGeneratorConfig`: overlay `updates.model_dump(mode="python")`, preserving `updates.effective_auto_generate_pios()` as `auto_generate_pios`.
       - Else if `updates` is a `dict`: copy and pop optional `"reset_exact_wave_cursor"` / `"reschedule_pending_wave"` only if present and not overridden by explicit kwargs; merge remaining keys into `base_dict`.
       - Else if `updates is not None`: raise `TypeError("updates must be a PIOGeneratorConfig, dict, or None")`.
       - Overlay every non-`None` keyword argument (`auto_generate_pios`, `auto_mode`, `order_arrival_interval_s`, `strategy_name`, `avg_items_needed_per_order`, `sku_count_distribution`, `avg_cases_per_item`, `cases_per_item_distribution`, `simultaneous_items_picked`, `planned_start_lead_time_s`, `staging_slack_time_s`, `target_outbound_cubature`, `random_seed`, `custom_options`, `queue_exhausted_behavior`), and handle `auto_wave_batch_size` when `auto_wave_batch_size is not _UNSET`.
       - For `exact_orders` (if not `None`) and `exact_wave_queue` (if not `None`): convert elements cleanly so dicts or `ExactOrderSpec` instances work identically.
       - Keep legacy `custom_options["auto_generate_pios"]` consistent: if `"auto_generate_pios"` was updated (via `updates` or kwarg) and `"auto_generate_pios"` is present in `base_dict.get("custom_options", {})`, update `base_dict["custom_options"] = {**base_dict["custom_options"], "auto_generate_pios": base_dict["auto_generate_pios"]}` unless `custom_options` explicitly changed it in the same call.
       - Validate via `validated_pio = PIOGeneratorConfig.model_validate(base_dict)`.
       - Delegate to `self._engine.update_pio_config(validated_pio, reset_queue_cursor=reset_exact_wave_cursor, reschedule_pending_wave=reschedule_pending_wave)`.
       - Call `self._sync_config_from_engine()`.
       - Open `with self.db.unit_of_work() as uow:`:
         - Fetch `st = uow.states.get_by_id(self._active_state_id)`
         - Record telemetry sample (`self.recorder.record_telemetry_sample(uow, st, st.sim_time)`) so `hours_of_supply` changes are reflected on the timeline.
         - Rebuild `self._cached_metrics` and `self._cached_snapshot` using `self._config`, `self._engine.clock.status`, and `self._engine.clock.speed_multiplier`.
       - Return `self.get_pio_config()`.

    AVOID: Using `None` instead of an `_UNSET` sentinel for `auto_wave_batch_size`, because callers must be able to explicitly reset `auto_wave_batch_size` back to `None`.
    AVOID: Silently ignoring `self._engine.auto_generate_pios` when merging partial updates, because `exact_queue` exhaustion flips `auto_generate_pios` to `False` and subsequent partial edits must not accidentally re-enable it.
  </action>
  <verify>
    warehouse_sim/.venv/bin/python -c "from pathlib import Path; from warehouse_sim.src.services.sim_service import SimulationManager; m = SimulationManager(':memory:'); m.load_config(Path('warehouse_sim/config/default_warehouse.yaml')); m.create_state('default_warehouse', 's1'); snap = m.update_pio_config(auto_generate_pios=False, order_arrival_interval_s=45.0, auto_wave_batch_size=3); assert not snap.pio_config.auto_generate_pios and snap.pio_config.order_arrival_interval_s == 45.0 and snap.pio_config.auto_wave_batch_size == 3; snap2 = m.update_pio_config(auto_wave_batch_size=None); assert snap2.pio_config.auto_wave_batch_size is None; print('update_pio_config OK')"
  </verify>
  <done>
    `SimulationManager.update_pio_config()` accepts `PIOGeneratorConfig`, partial `dict`, or keyword updates, clears `auto_wave_batch_size` to `None` when passed explicitly, delegates to `SCPEngine.update_pio_config()`, syncs `self._config`, refreshes `hours_of_supply`, `_cached_metrics`, and `_cached_snapshot`, and returns the updated `PIOConfigSnapshot`.
  </done>
</task>

<task type="auto">
  <name>Extend SimulationManager.trigger_pio_batch() for exact orders and statistical distribution/strategy/timing overrides</name>
  <files>
    warehouse_sim/src/services/sim_service.py
  </files>
  <action>
    Extend `SimulationManager.trigger_pio_batch()` in `warehouse_sim/src/services/sim_service.py` while keeping 100% backward compatibility with existing positional and keyword calls `(count, avg_items_needed, simultaneous_items_picked, avg_cases_per_item)`.

    Steps:
    1. Update `trigger_pio_batch` signature to:
       ```python
       def trigger_pio_batch(
           self,
           count: Optional[int] = None,
           avg_items_needed: Optional[float] = None,
           simultaneous_items_picked: Optional[int] = None,
           avg_cases_per_item: Optional[float] = None,
           mode: Optional[Literal["statistical", "exact"]] = None,
           strategy_name: Optional[str] = None,
           sku_count_distribution: Optional[Literal["POISSON", "NORMAL", "FIXED"]] = None,
           cases_per_item_distribution: Optional[Literal["POISSON", "NORMAL", "UNIFORM", "FIXED"]] = None,
           planned_start_lead_time_s: Optional[float] = None,
           staging_slack_time_s: Optional[float] = None,
           exact_orders: Optional[Sequence[ExactOrderSpec | dict[str, Any]]] = None,
       ) -> list[PickingOrder]:
       ```
    2. Inside `with self._lock:`:
       - Require active state (`self._active_state_id`, `self._engine`) else raise `StateNotFoundError`.
       - Call `self._sync_config_from_engine()`.
       - Validate conflicting options before opening UoW:
         - If `mode == "statistical"` and `exact_orders is not None`: raise `ValueError("exact_orders cannot be provided when mode='statistical'")`.
         - Determine `is_exact = (mode == "exact") or (mode is None and exact_orders is not None)`.
         - If `is_exact`:
           - If not `exact_orders`: raise `ValueError("exact_orders must contain at least one ExactOrderSpec when mode='exact'")`.
           - Validate specs via `validated_specs = [s if isinstance(s, ExactOrderSpec) else ExactOrderSpec.model_validate(s) for s in exact_orders]`.
           - Build `pio_updates` for any batch-level overrides (`simultaneous_items_picked`, `planned_start_lead_time_s`, `staging_slack_time_s`), validate `effective_pio_cfg` via `PIOGeneratorConfig.model_validate({**self._config.pio_generator.model_dump(mode="python"), **pio_updates})` if `pio_updates` else `self._config.pio_generator`, and `effective_cfg = self._config.model_copy(update={"pio_generator": effective_pio_cfg})`.
         - Else (statistical path):
           - Build `pio_updates` for all non-`None` statistical overrides: `avg_items_needed_per_order`, `simultaneous_items_picked`, `avg_cases_per_item`, `strategy_name`, `sku_count_distribution`, `cases_per_item_distribution`, `planned_start_lead_time_s`, `staging_slack_time_s`.
           - If `mode == "statistical"` and `strategy_name is None` and `self._config.pio_generator.strategy_name.lower().strip() in ("exact", "exact_orders")`: set `pio_updates["strategy_name"] = "statistical_multi_sku"`.
           - Build `effective_pio_cfg = PIOGeneratorConfig.model_validate({**self._config.pio_generator.model_dump(mode="python"), **pio_updates})` (if `pio_updates` else `self._config.pio_generator`).
           - Validate strategy upfront with `PIOStrategyRegistry.get(effective_pio_cfg.strategy_name)` (raises `UnknownPIOStrategyError`).
           - Build `effective_cfg = self._config.model_copy(update={"pio_generator": effective_pio_cfg})`.
       - Inside `with self.db.unit_of_work() as uow:`:
         - Load `st = uow.states.get_by_id(self._active_state_id)` (raise `StateNotFoundError` if `None`).
         - Sync `st.sim_time = self._engine.clock.sim_time` and save.
         - If `is_exact`:
           - Call `generator = PickingOrderGenerator(effective_pio_cfg, self._engine.rng)` and `orders = generator.generate_exact_orders(uow, self._active_state_id, effective_cfg, validated_specs)` (note: ignore `count` in exact mode so caller-specified `exact_orders` count is exact).
         - Else:
           - Call `generator = PickingOrderGenerator(effective_pio_cfg, self._engine.rng)` and `orders = generator.generate_and_persist(uow, self._active_state_id, effective_cfg, batch_size=count)`.
         - Refresh `st = uow.states.get_by_id(self._active_state_id)` and sync `self._engine.rng = uow.states.create_seeded_rng(st.master_seed, st.rng_state_json)`.
         - Recreate `self._engine.generator = PickingOrderGenerator(self._config.pio_generator, self._engine.rng)` (using `self._config.pio_generator`, NOT the temporary batch overrides).
         - Recompute `st.hours_of_supply = self._engine.scheduler.calculate_hours_of_supply(uow, self._active_state_id, self._config, st.sim_time)`, save `st`, call `self.recorder.record_telemetry_sample(uow, st, st.sim_time)`, and refresh `self._cached_metrics` and `self._cached_snapshot`.
         - Return `orders`.

    AVOID: Passing `count` into exact-order generation, because callers sending REST `GenerateOrdersRequest` inherit `count=5` by default while specifying 1 or N `exact_orders`.
    AVOID: Advancing `self._engine.rng` during exact-order generation; `generate_exact_orders()` keeps `advance_rng=False` so statistical PRNG state remains untouched.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_sim_service.py warehouse_sim/tests/test_sim_service_recorder.py -v
  </verify>
  <done>
    `trigger_pio_batch()` supports exact orders and all statistical overrides backward-compatibly, preserves statistical PRNG invariance in exact mode, updates `hours_of_supply`/telemetry/caches, and passes all 41 existing tests across `test_sim_service.py` and `test_sim_service_recorder.py`.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `SimulationManager.get_pio_config()` returns live `PIOGeneratorConfig`, `exact_wave_cursor`, `remaining_exact_waves`, `next_wave_sim_time`, `target_cubature` limits, and `available_items` catalog metadata.
- [ ] `SimulationManager.update_pio_config()` updates live config fields via `SCPEngine.update_pio_config()`, syncs `self._config`, updates `hours_of_supply`, records telemetry, and refreshes `_cached_metrics` and `_cached_snapshot`.
- [ ] `SimulationManager.trigger_pio_batch()` supports exact orders and statistical overrides (`strategy_name`, distributions, lead/slack timing) without breaking existing callers or perturbing `PCG64` RNG in exact mode.
- [ ] `SimulationManager._config` stays synced with `self._engine.config` across `resume_state()`, `revert_to_checkpoint()`, `rewind_to_time()`, `restart_state()`, `step()`, and `_run_loop()`.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in `test_sim_service.py` or `test_sim_service_recorder.py`
