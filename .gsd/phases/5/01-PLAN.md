---
phase: 5
plan: 1
wave: 1
depends_on: []
files_modified:
  - warehouse_sim/src/generators/pio_generator.py
  - warehouse_sim/tests/test_pio_generator.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "Duration-packed virtual concurrency lane scheduling (`max_concurrent_orders >= 1`, `stagger_gap_s >= 0.0` default `0.0`) updates `planned_start_time`, `planned_finish_time`, and `latest_finish_time` deterministically by assigning each participating PIO pallet to the earliest-available lane `(avail_t, lane_idx)` breaking ties by lowest `lane_idx`."
    - "Both Manual Statistical (`generate_and_persist`) and Manual Exact (`generate_exact_orders`) generation support `max_concurrent_orders` and `stagger_gap_s`, preserve `cubature_overflow_mode='split'` per-pallet lane slots, preserve `PCG64` PRNG state bit-for-bit relative to un-staggered generation, and leave `generate_wave` automatic waves unchanged."
    - "In Exact mode, individual `ExactOrderSpec` items with explicit `planned_start_lead_time_s` keep their explicit `planned_start_time`, `planned_finish_time`, and `latest_finish_time` untouched and do not consume or shift concurrency lanes; orders without explicit per-order `planned_start_lead_time_s` participate in the lane schedule while preserving their individual `staging_slack_time_s`."
    - "When `max_concurrent_orders` is `None` (default), all timestamps, `PIO_BATCH_GENERATED` event payloads, and PRNG outputs remain 100% identical to legacy behavior."
  artifacts:
    - "warehouse_sim/src/generators/pio_generator.py updated with `validate_concurrency_schedule_args`, `_apply_concurrency_lane_schedule`, `ExactOrderStrategy._generate_from_specs_with_metadata`, and extended `generate_and_persist` / `generate_exact_orders` signatures."
    - "warehouse_sim/tests/test_pio_generator.py extended with unit tests covering duration-packed lane tie-breaking, `stagger_gap_s > 0`, exact per-order lead-time overrides, cubature split pallets, PCG64 PRNG invariance, `generate_wave` invariance, and validation errors."
---

# Plan 5.1: Core Duration-Packed Concurrency Lane Scheduler (`pio_generator.py`)

## Objective
Implement deterministic duration-packed virtual concurrency lane scheduling in `warehouse_sim/src/generators/pio_generator.py` for Manual Batch PIO generation in both Statistical and Exact modes, preserving PCG64 determinism, `cubature_overflow_mode="split"` multi-pallet ordering, explicit per-order `ExactOrderSpec.planned_start_lead_time_s` overrides, and 100% backward compatibility when `max_concurrent_orders` is `None`.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/ROADMAP.md`
- `.gsd/DECISIONS.md`
- `.gsd/phases/5/RESEARCH.md`
- `warehouse_sim/src/generators/pio_generator.py`
- `warehouse_sim/src/config_schema.py`
- `warehouse_sim/tests/test_pio_generator.py`

## Tasks

<task type="auto">
  <name>Implement duration-packed virtual concurrency lane scheduling in pio_generator.py</name>
  <files>
    warehouse_sim/src/generators/pio_generator.py
  </files>
  <action>
    Extend `warehouse_sim/src/generators/pio_generator.py` to schedule generated PIO pallets across `max_concurrent_orders` virtual concurrency lanes with optional `stagger_gap_s`.

    Steps:
    1. Import `math` at top of `pio_generator.py`, add `validate_concurrency_schedule_args` to `__all__`, and implement `validate_concurrency_schedule_args(max_concurrent_orders: Optional[int], stagger_gap_s: Optional[float]) -> tuple[Optional[int], float]`:
       - If `max_concurrent_orders is not None`:
         - Reject `isinstance(max_concurrent_orders, bool)` or `not isinstance(max_concurrent_orders, int)` or `max_concurrent_orders < 1` with `ValueError("max_concurrent_orders must be an integer >= 1.")`.
       - Normalize `gap = 0.0 if stagger_gap_s is None else float(stagger_gap_s)` (guarding `isinstance(stagger_gap_s, bool)` first with `ValueError`).
       - Reject `not math.isfinite(gap)` or `gap < 0.0` with `ValueError("stagger_gap_s must be a finite float >= 0.0.")`.
       - If `max_concurrent_orders is None and gap > 0.0`: raise `ValueError("stagger_gap_s > 0 requires max_concurrent_orders to be set.")`.
       - Return `(max_concurrent_orders, gap)`.
    2. Add `_apply_concurrency_lane_schedule(...)`:
       ```python
       def _apply_concurrency_lane_schedule(
           generated_entries: Sequence[tuple[PickingOrder, list[PickingOrderLine], bool]],
           base_start_time: float,
           max_concurrent_orders: int,
           stagger_gap_s: float,
       ) -> None:
       ```
       - Maintain `lanes: list[tuple[float, bool]] = [(round(base_start_time, 6), False) for _ in range(max_concurrent_orders)]` where tuple elements are `(avail_t, has_assigned)`.
       - Iterate `(order, _lines, is_pinned)` in `generated_entries` in deterministic order:
         - If `is_pinned` is `True` (explicit `ExactOrderSpec.planned_start_lead_time_s` override): skip modifying `order`'s timestamps and do **not** update or consume any concurrency lane.
         - Otherwise:
           - Select `lane_idx = min(range(max_concurrent_orders), key=lambda idx: (lanes[idx][0], idx))` (earliest-available `avail_t`, breaking ties by lowest `lane_idx`).
           - Read `avail_t, has_assigned = lanes[lane_idx]`.
           - Compute `start_t = round(base_start_time, 6) if not has_assigned else round(avail_t + stagger_gap_s, 6)`.
           - Preserve individual per-order slack: `slack_s = round(order.latest_finish_time - order.planned_finish_time, 6)`.
           - Compute `finish_t = round(start_t + order.estimated_duration, 6)` and `latest_t = round(finish_t + slack_s, 6)`.
           - Mutate `order.planned_start_time = start_t`, `order.planned_finish_time = finish_t`, `order.latest_finish_time = latest_t`.
           - Set `lanes[lane_idx] = (finish_t, True)`.
    3. Update `ExactOrderStrategy`:
       - Add internal method `_generate_from_specs_with_metadata(self, context: PIOGenerationContext, specs: Sequence[ExactOrderSpec], order_offset: int = 0) -> list[tuple[PickingOrder, list[PickingOrderLine], bool]]` containing the body of `generate_from_specs`, attaching `has_explicit_lead_time = spec.planned_start_lead_time_s is not None` to every pallet emitted from `spec` (so multi-pallet `cubature_overflow_mode="split"` inherits `is_pinned` uniformly per spec).
       - Keep `generate_from_specs(...) -> list[tuple[PickingOrder, list[PickingOrderLine]]]` delegating to `_generate_from_specs_with_metadata(...)` and stripping the trailing boolean so the public strategy API remains 100% unchanged.
    4. Update `PickingOrderGenerator.generate_and_persist(...)`:
       - Add optional keyword/trailing parameters `max_concurrent_orders: Optional[int] = None` and `stagger_gap_s: Optional[float] = None`.
       - Validate via `max_conc, gap = validate_concurrency_schedule_args(max_concurrent_orders, stagger_gap_s)`.
       - Build `context = self.build_context(uow.session, state, config)`.
       - If `max_conc is not None`:
         - If `isinstance(self.strategy, ExactOrderStrategy)` (defensive check if `generate_and_persist` is ever called directly with exact strategy), slice `specs = self.strategy.config.exact_orders[: max(0, int(batch_size))] if batch_size is not None else self.strategy.config.exact_orders`, generate via `entries = self.strategy._generate_from_specs_with_metadata(context, specs)`, apply `_apply_concurrency_lane_schedule(entries, base_start_time=round(context.current_sim_time + context.config.planned_start_lead_time_s, 6), max_concurrent_orders=max_conc, stagger_gap_s=gap)`, and unwrap `generated = [(o, ls) for o, ls, _ in entries]`.
         - Otherwise call `generated = self.strategy.generate_orders(context, batch_size=batch_size)` first (all PRNG draws complete identically!), wrap as `[(o, ls, False) for o, ls in generated]`, and call `_apply_concurrency_lane_schedule(..., base_start_time=round(context.current_sim_time + context.config.planned_start_lead_time_s, 6), max_concurrent_orders=max_conc, stagger_gap_s=gap)`.
         - Pass `event_extra={"max_concurrent_orders": max_conc, "stagger_gap_s": gap}` to `_persist_generated_orders`.
       - When `max_conc is None`, pass `event_extra=None` so `PIO_BATCH_GENERATED` payloads are 100% identical to legacy runs.
    5. Update `PickingOrderGenerator.generate_exact_orders(...)`:
       - Add optional parameters `max_concurrent_orders: Optional[int] = None` and `stagger_gap_s: Optional[float] = None`.
       - Validate via `max_conc, gap = validate_concurrency_schedule_args(max_concurrent_orders, stagger_gap_s)` BEFORE any DB mutation (after `if not exact_orders` check).
       - Call `entries = exact_strategy._generate_from_specs_with_metadata(context, exact_orders)`.
       - If `max_conc is not None`:
         - Call `_apply_concurrency_lane_schedule(entries, base_start_time=round(context.current_sim_time + context.config.planned_start_lead_time_s, 6), max_concurrent_orders=max_conc, stagger_gap_s=gap)`.
         - Build `event_extra = {"mode": "exact", "max_concurrent_orders": max_conc, "stagger_gap_s": gap}`.
       - Else `event_extra = {"mode": "exact"}`.
       - Unwrap `generated = [(o, ls) for o, ls, _ in entries]` and call `_persist_generated_orders(..., advance_rng=False, event_extra=event_extra)`.
    6. Leave `PickingOrderGenerator.generate_wave(...)` untouched so automatic waves continue running without concurrency lane packing.

    AVOID: Applying concurrency lane packing inside `StatisticalMultiSKUStrategy.generate_orders` before `ExactOrderStrategy` or before PRNG draws, because that would diverge between `generate_orders` and `generate_exact_orders` and risk coupling PRNG logic to scheduling. Post-generation scheduling guarantees zero PRNG drift.
    AVOID: Checking `order.planned_start_time != base_start` to detect explicit `ExactOrderSpec.planned_start_lead_time_s` overrides, because an explicit override could equal `context.config.planned_start_lead_time_s` (e.g. `600.0`). Track `spec.planned_start_lead_time_s is not None` explicitly.
    USE: `round(..., 6)` on all computed timestamps, matching `_build_picking_order_from_pallet`.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_pio_generator.py -v
  </verify>
  <done>
    All existing tests in `test_pio_generator.py` pass without modification, and `_apply_concurrency_lane_schedule` + `generate_and_persist` + `generate_exact_orders` support `max_concurrent_orders` and `stagger_gap_s` cleanly.
  </done>
</task>

<task type="auto">
  <name>Add comprehensive unit tests for concurrency-lane scheduling in test_pio_generator.py</name>
  <files>
    warehouse_sim/tests/test_pio_generator.py
  </files>
  <action>
    Add targeted unit tests at the bottom of `warehouse_sim/tests/test_pio_generator.py` exercising all Phase 5 core generator behaviors and edge cases.

    Steps:
    1. `test_statistical_concurrency_lane_packing_duration_and_stagger_gap`:
       - Configure `default_warehouse` with `SKU-1001`.. and run statistical batch with `batch_size=5`, `max_concurrent_orders=2`, `stagger_gap_s=0.0` at `sim_time=50.0` (`planned_start_lead_time_s=600.0`).
       - Verify orders 1 and 2 both start at `650.0`, order 3 starts at `min(finish_1, finish_2)` (whichever lane finishes first, or lane 0 on exact tie), and every subsequent order's `planned_start_time == expected_lane_avail`, `planned_finish_time == round(start + estimated_duration, 6)`, and `latest_finish_time - planned_finish_time == staging_slack_time_s`.
       - Repeat on a fresh identical state with `stagger_gap_s=30.0` and verify first 2 orders still start at `650.0` (no gap before the first order in each lane), while subsequent orders in each lane start at `round(lane_avail + 30.0, 6)`.
       - Verify `PIO_BATCH_GENERATED` event payload records `"max_concurrent_orders": 2` and `"stagger_gap_s": 30.0`.
    2. `test_statistical_concurrency_prng_bit_for_bit_invariance`:
       - On two parallel `SimulationState` rows initialized with `master_seed=42`, run `generate_and_persist(..., batch_size=6)` with `max_concurrent_orders=None` vs `max_concurrent_orders=2, stagger_gap_s=15.0`.
       - Assert SKU lines, `cases_required`, `estimated_duration`, and final `state.rng_state_json` are 100% identical, while timestamps differ only according to lane packing; also verify a third un-staggered run with `max_concurrent_orders=None` produces `PIO_BATCH_GENERATED` payload without `max_concurrent_orders`/`stagger_gap_s` keys.
    3. `test_exact_concurrency_lanes_explicit_lead_time_overrides_and_cubature_split`:
       - Run `generate_exact_orders` with `max_concurrent_orders=2`, `stagger_gap_s=10.0`:
         - Spec 1: 12 cases (unpinned `planned_start_lead_time_s=None`, custom `staging_slack_time_s=500.0`) -> Lane 0 at `base_start`, slack preserved at `500.0`.
         - Spec 2: pinned `planned_start_lead_time_s=0.0` (explicit override even at `0.0`!) and also test another pinned spec whose `planned_start_lead_time_s` equals `cfg.pio_generator.planned_start_lead_time_s` (`600.0`)! Verify pinned orders keep exact `sim_time + lead_time_s` and do NOT occupy/shift Lane 1!
         - Spec 3: 55 cases of `SKU-1003` (`cubature_overflow_mode="split"` splits into `[48, 7]`) without explicit lead time -> first split pallet goes to empty Lane 1 at `base_start` (proving pinned Spec 2 did not consume Lane 1!), second split pallet goes to whichever of Lane 0 / Lane 1 finishes earlier + `10.0`.
       - Assert `state.rng_state_json` remains completely untouched.
    4. `test_concurrency_validation_guards_and_generate_wave_unchanged`:
       - Verify `ValueError` is raised for `max_concurrent_orders=0`, `max_concurrent_orders=-1`, `max_concurrent_orders=True`, `stagger_gap_s=-0.5`, `stagger_gap_s=float("nan")`, and `stagger_gap_s=5.0` when `max_concurrent_orders=None` (while `stagger_gap_s=0.0` with `max_concurrent_orders=None` is tolerated as a no-op).
       - Verify `generate_wave()` in `statistical`, `exact_repeat`, and `exact_queue` still assigns un-staggered `base_start` across all orders in a wave.

    AVOID: Reusing a single DB `SimulationState` across assertions that compare `rng_state_json` or `pio_number`; use clean separate states (`state_a`, `state_b`) inside `:memory:` SQLite.
    USE: Existing `_populate_state_from_config` helper in `test_pio_generator.py`.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_pio_generator.py -v
  </verify>
  <done>
    All tests in `test_pio_generator.py` pass, proving lane packing, `stagger_gap_s`, explicit `ExactOrderSpec` overrides, cubature splits, PRNG invariance, and validation edge cases.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] Duration-packed virtual concurrency lane scheduling implemented for both Statistical and Exact manual batch generation in `pio_generator.py`.
- [ ] `ExactOrderSpec.planned_start_lead_time_s` overrides (even `0.0` or equal to config default) stay pinned and do not consume concurrency lanes.
- [ ] `PCG64` PRNG state, `cubature_overflow_mode="split"`, `generate_wave()`, and `max_concurrent_orders=None` legacy output remain intact.
- [ ] All tests in `warehouse_sim/tests/test_pio_generator.py` pass.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in `test_pio_generator.py`
