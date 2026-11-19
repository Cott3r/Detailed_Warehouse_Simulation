---
phase: 1
plan: 3
wave: 2
depends_on:
  - "1"
  - "2"
files_modified:
  - warehouse_sim/src/generators/pio_generator.py
  - warehouse_sim/tests/test_pio_generator.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "ExactOrderStrategy is registered in PIOStrategyRegistry and generates exact SKU and case lines with cubature validation, pack-pattern density sorting, pallet split/cap partitioning, timing overrides, and zero PRNG consumption."
    - "StatisticalMultiSKUStrategy and ABCVelocityWeightedStrategy preserve legacy wave sizing when auto_wave_batch_size is None and honor explicit auto_wave_batch_size when set."
    - "PickingOrderGenerator provides generate_exact_orders() and generate_wave() with deterministic uuid5 IDs, PIO_BATCH_GENERATED event logs, exact_wave_cursor advancement, and stop/fallback_statistical exhaustion handling."
  artifacts:
    - "warehouse_sim/src/generators/pio_generator.py implements ExactOrderStrategy, shared packing/persistence helpers, generate_exact_orders(), and generate_wave()"
    - "warehouse_sim/tests/test_pio_generator.py covers exact generation, PRNG invariance, pack-pattern sorting, cubature overflow, auto_wave_batch_size, and exact_queue cursor progression"
  key_links:
    - "ExactOrderStrategy and StatisticalMultiSKUStrategy share _pack_pattern_key, _validate_items_cubature, _partition_candidates_into_pallets, and _build_picking_order_from_pallet helpers"
    - "PickingOrderGenerator.generate_wave reads and advances SimulationState.exact_wave_cursor for exact_queue and coordinates with generate_and_persist for statistical/fallback waves"
---

# Plan 1.3: `ExactOrderStrategy`, `auto_wave_batch_size`, and `PickingOrderGenerator` Wave Dispatch

## Objective
Implement `ExactOrderStrategy` in `PIOStrategyRegistry`, add `auto_wave_batch_size` support to existing statistical strategies, and extend `PickingOrderGenerator` with `generate_exact_orders()` and `generate_wave()` in `warehouse_sim/src/generators/pio_generator.py`.

Purpose: Deliver the exact SKU/case generation engine and wave-mode dispatcher (`statistical`, `exact_repeat`, `exact_queue`) with shared cubature/packing logic, deterministic `uuid5` persistence, and zero mutation of `PCG64` PRNG state during exact order creation.
Output: Updated `warehouse_sim/src/generators/pio_generator.py` and comprehensive unit/persistence tests in `warehouse_sim/tests/test_pio_generator.py`.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/REQUIREMENTS.md`
- `warehouse_sim/src/config_schema.py`
- `warehouse_sim/src/models.py`
- `warehouse_sim/src/generators/pio_generator.py`
- `warehouse_sim/tests/test_pio_generator.py`

## Tasks

<task type="auto">
  <name>Extract shared packing/cubature helpers, support auto_wave_batch_size, and implement ExactOrderStrategy</name>
  <files>
    warehouse_sim/src/generators/pio_generator.py
  </files>
  <action>
    Refactor common cubature validation, pack-pattern sorting, pallet partitioning, and order-building logic in `warehouse_sim/src/generators/pio_generator.py` so `StatisticalMultiSKUStrategy` and `ExactOrderStrategy` share one code path without duplication.

    Steps:
    1. Import `Sequence` / `Iterable` and `ExactOrderSpec` from `warehouse_sim.src.config_schema`, and add `"ExactOrderStrategy"` to `__all__`.
    2. Extract pure module-level helpers from `StatisticalMultiSKUStrategy.generate_orders`:
       - `_validate_items_cubature(items: Iterable[Item], pkvs_by_item_id: dict[UUID, list[PackagingVersion]], target_cubature: LoadingUnitCubature) -> None`: exact same weight/volume guards and `IncompatibleCubatureError` messages.
       - `_pack_pattern_key(cand: tuple[Item, PackagingVersion, int])`: exact same `(-round(density, 6), -round(layer_weight, 6), -round(case_volume_m3, 6), item_number)` sort key.
       - `_partition_candidates_into_pallets(sorted_candidates, max_vol, max_wt, overflow_mode) -> list[list[tuple[Item, PackagingVersion, int]]]`: exact same `"split"` / `"cap"` cubature partitioning.
       - `_build_picking_order_from_pallet(context, pallet_lines, order_counter, planned_start_lead_time_s, staging_slack_time_s) -> tuple[PickingOrder, list[PickingOrderLine]]`: sorts `pallet_lines` by `_pack_pattern_key`, creates draft `uuid5` IDs, and computes `planned_start_time`, `estimated_duration`, `planned_finish_time`, and `latest_finish_time` rounded to 6 decimals.
    3. Update `StatisticalMultiSKUStrategy.generate_orders`:
       - Keep validating all `context.available_items` via `_validate_items_cubature`.
       - When `batch_size is None`: if `self.config.auto_wave_batch_size is not None`, use `max(1, int(self.config.auto_wave_batch_size))`; otherwise keep the exact legacy `max(1, int(round(self.config.simultaneous_items_picked / self.config.avg_items_needed_per_order)))`.
       - Delegate pallet partitioning and order assembly to the extracted helpers (zero behavioral change to existing statistical tests).
    4. Implement `@PIOStrategyRegistry.register("exact_orders", "exact")` `class ExactOrderStrategy(BasePIOGenerationStrategy)`:
       - Add `generate_from_specs(self, context: PIOGenerationContext, specs: Sequence[ExactOrderSpec], order_offset: int = 0) -> list[tuple[PickingOrder, list[PickingOrderLine]]]`:
         - If `not specs`: return `[]`.
         - Build `items_by_number = {it.item_number: it for it in context.available_items}`.
         - For each `spec` in `specs`:
           - Aggregate duplicate `line.item_number` entries within `spec.lines` by summing `cases_needed` (in deterministic first-seen order).
           - Resolve each `item_number` -> `Item` (raise `ValueError(f"Unknown SKU item_number '{item_number}' in exact order specification.")` if missing) and `PackagingVersion` (prefer `item.default_pkv_id`, else first sorted by `version_code`; raise `ValueError` if item has no PKVs).
           - Validate single-case weight/volume of each referenced `(item, resolved_pkv)` against `context.target_cubature` via `_validate_items_cubature([item], {item.id: [resolved_pkv]}, context.target_cubature)` (raises `IncompatibleCubatureError` on overflow).
           - Sort candidates by `_pack_pattern_key`, partition via `_partition_candidates_into_pallets`, and build `(PickingOrder, list[PickingOrderLine])` using `spec.planned_start_lead_time_s ?? context.config.planned_start_lead_time_s` and `spec.staging_slack_time_s ?? context.config.staging_slack_time_s`.
       - Implement `generate_orders(self, context, batch_size=None, order_offset=0)`: takes `specs = self.config.exact_orders` (sliced to `specs[:batch_size]` if `batch_size is not None`) and calls `self.generate_from_specs(context, specs, order_offset=order_offset)`.

    AVOID: Calling `self.rng` anywhere inside `ExactOrderStrategy` because exact orders must never perturb the `PCG64` PRNG stream.
    AVOID: Duplicating pack-pattern sorting or split/cap pallet partitioning loops between `StatisticalMultiSKUStrategy` and `ExactOrderStrategy`.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_pio_generator.py -v
  </verify>
  <done>
    All existing statistical PIO tests continue to pass, ExactOrderStrategy is registered under "exact_orders" and "exact", and auto_wave_batch_size overrides implicit wave sizing cleanly.
  </done>
</task>

<task type="auto">
  <name>Add PickingOrderGenerator.generate_exact_orders() and generate_wave() with cursor advancement</name>
  <files>
    warehouse_sim/src/generators/pio_generator.py
  </files>
  <action>
    Extend `PickingOrderGenerator` in `warehouse_sim/src/generators/pio_generator.py` with shared order/event persistence, exact batch persistence, and wave-mode dispatch.

    Steps:
    1. Extract `_persist_generated_orders(self, uow: UnitOfWork, state: SimulationState, generated: list[tuple[PickingOrder, list[PickingOrderLine]]], advance_rng: bool, event_extra: Optional[dict[str, Any]] = None) -> list[PickingOrder]`:
       - Assign monotonic `PIO` and `POL` `uuid5` IDs via `uow.states.generate_deterministic_id(state, "PIO" | "POL")` and `PIO-{pio_seq:06d}`.
       - Save `PickingOrderLine`s and `PickingOrder`s via `uow.orders`.
       - Only update `state.rng_state_json = self.export_rng_state()` when `advance_rng=True` (and `not isinstance(self.strategy, ExactOrderStrategy)`).
       - Save `state`, allocate `event_seq = uow.states.next_event_sequence_id(state)`, and write `SimulationEventRecord` with `event_type="PIO_BATCH_GENERATED"`, `priority=10`, and `payload_json` containing `"orders_generated"`, `"order_numbers"`, plus optional `event_extra` keys (e.g. `"mode"`, `"wave_index"`).
       - Flush `uow.session` and return `persisted_orders`.
    2. Keep `generate_and_persist(self, uow, state_id, config, batch_size=None) -> list[PickingOrder]` using the shared persistence helper (`advance_rng = not isinstance(self.strategy, ExactOrderStrategy)`).
    3. Add `generate_exact_orders(self, uow: UnitOfWork, state_id: UUID, config: WarehouseConfig, exact_orders: Sequence[ExactOrderSpec]) -> list[PickingOrder]`:
       - Raise `ValueError("exact_orders must contain at least one ExactOrderSpec.")` if `not exact_orders`.
       - Load `state`, build `context`, generate orders using `ExactOrderStrategy(config.pio_generator, self.rng).generate_from_specs(context, exact_orders)`, and persist via `_persist_generated_orders(..., advance_rng=False, event_extra={"mode": "exact"})`.
    4. Add `generate_wave(self, uow: UnitOfWork, state_id: UUID, config: WarehouseConfig, batch_size: Optional[int] = None) -> tuple[list[PickingOrder], bool]`:
       - Load `state = uow.states.get_by_id(state_id)` (`ValueError` if None) and inspect `pio_cfg = config.pio_generator`.
       - Dispatch by `pio_cfg.auto_mode`:
         - `"statistical"`: call `self.generate_and_persist(uow, state_id, config, batch_size=batch_size)` and return `(orders, True)`.
         - `"exact_repeat"`: if `not pio_cfg.exact_orders`, return `([], True)`; else generate via `ExactOrderStrategy` + `_persist_generated_orders(..., advance_rng=False, event_extra={"mode": "exact_repeat"})` and return `(orders, True)`.
         - `"exact_queue"`:
           - Read `cursor = state.exact_wave_cursor` and `queue = pio_cfg.exact_wave_queue`.
           - If `cursor < len(queue)`:
             - Generate `queue[cursor]` via `ExactOrderStrategy` + `_persist_generated_orders(..., advance_rng=False, event_extra={"mode": "exact_queue", "wave_index": cursor})`.
             - Advance `state.exact_wave_cursor = cursor + 1`, `uow.states.save(state)`, `uow.session.flush()`.
             - Compute `should_continue = not (state.exact_wave_cursor >= len(queue) and pio_cfg.queue_exhausted_behavior == "stop")`.
             - Return `(orders, should_continue)`.
           - Else (`cursor >= len(queue)`):
             - If `pio_cfg.queue_exhausted_behavior == "fallback_statistical"`:
               - Call `self.generate_and_persist(uow, state_id, config, batch_size=batch_size)` and return `(orders, True)`.
             - Return `([], False)`.

    AVOID: Modifying `state.rng_state_json` during `generate_exact_orders` or exact wave execution (`exact_repeat` / `exact_queue` before fallback).
    AVOID: Changing `"PIO_BATCH_GENERATED"` `orders_generated` / `order_numbers` keys, which `SimulationManager.get_order_timeline()` depends on.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_pio_generator.py -v
  </verify>
  <done>
    PickingOrderGenerator.generate_exact_orders() and generate_wave() persist deterministic orders, advance exact_wave_cursor, preserve statistical PRNG state, and return accurate should_continue flags.
  </done>
</task>

<task type="auto">
  <name>Add unit and persistence tests for exact orders, auto_wave_batch_size, and exact wave modes</name>
  <files>
    warehouse_sim/tests/test_pio_generator.py
  </files>
  <action>
    Add comprehensive tests in `warehouse_sim/tests/test_pio_generator.py` validating every exact-order and wave-dispatch behavior.

    Steps:
    1. Test `PIOStrategyRegistry.get("exact_orders")` and `PIOStrategyRegistry.get("exact")` return `ExactOrderStrategy`.
    2. Test `auto_wave_batch_size`: setting `auto_wave_batch_size=4` produces 4 base orders when `batch_size=None` for both `StatisticalMultiSKUStrategy` and `ABCVelocityWeightedStrategy`, while `auto_wave_batch_size=None` preserves the legacy formula.
    3. Test `ExactOrderStrategy.generate_from_specs`:
       - Exact SKU + `cases_needed` counts match specification.
       - Duplicate `item_number` lines within one `ExactOrderSpec` aggregate cleanly.
       - Lines are ordered by `_pack_pattern_key` (densest first).
       - Oversized exact order splits across multiple pallets in `"split"` mode and caps in `"cap"` mode.
       - Unknown `item_number` raises `ValueError` and oversized single case raises `IncompatibleCubatureError`.
       - Per-order `planned_start_lead_time_s` and `staging_slack_time_s` overrides apply accurately.
    4. Test `PickingOrderGenerator.generate_exact_orders()` in SQLite:
       - Assigns deterministic `uuid5` IDs and `PIO-000001` numbering.
       - Emits `"PIO_BATCH_GENERATED"` event record.
       - Leaves `state.rng_state_json` bit-for-bit identical before and after exact generation, and subsequent statistical generation matches a control run without exact orders.
    5. Test `PickingOrderGenerator.generate_wave()` across:
       - `"exact_repeat"` (repeats configured template orders across waves without advancing cursor).
       - `"exact_queue"` + `queue_exhausted_behavior="stop"` (advances `exact_wave_cursor` 0 -> 1 -> 2 and returns `should_continue=False` when the last queued wave is consumed).
       - `"exact_queue"` + `queue_exhausted_behavior="fallback_statistical"` (consumes queued waves first, then generates statistical waves on subsequent invocations with `should_continue=True`).
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_pio_generator.py -v
  </verify>
  <done>
    All existing and newly added tests in test_pio_generator.py pass cleanly.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `ExactOrderStrategy` is registered in `PIOStrategyRegistry` and handles exact SKU/case lines, duplicate line aggregation, cubature validation/splitting, pack-pattern sorting, and timing overrides without touching `PCG64` PRNG state.
- [ ] `StatisticalMultiSKUStrategy` / `ABCVelocityWeightedStrategy` honor `auto_wave_batch_size` when set and preserve legacy sizing when `None`.
- [ ] `PickingOrderGenerator.generate_exact_orders()` and `generate_wave()` handle `statistical`, `exact_repeat`, and `exact_queue` (`stop` and `fallback_statistical`) with `exact_wave_cursor` advancement and deterministic `uuid5` IDs.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in `warehouse_sim/tests/test_pio_generator.py`
