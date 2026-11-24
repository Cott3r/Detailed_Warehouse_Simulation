---
phase: 2
plan: 3
wave: 2
depends_on: ["01", "02"]
files_modified:
  - warehouse_sim/src/generators/pio_generator.py
  - warehouse_sim/src/simulation/scheduler.py
  - warehouse_sim/src/simulation/engine.py
  - warehouse_sim/tests/test_scalability_engine.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "`SCPScheduler.schedule_tick()` and `calculate_hours_of_supply()` filter `PickingOrder`/`RepackingOrder`/`TransportOrder` by status in SQL, query `PICKING_RESERVE` and `HIGH_BAY_RESERVE` via `JOIN` filtered strictly to `needed_item_ids`/`deficit_item_ids`, batch-load `PackagingVersion`s, and flush once per tick."
    - "`PickingOrderGenerator` caches sorted catalog items, PKVs, target cubature validation, and `ABCVelocityWeightedStrategy` `item_probs` arrays across orders/waves (guarded by `(state_id, target_cubature, item_count)`) and persists orders/lines via `add_all` + single flush while maintaining bit-for-bit `PCG64` draw parity."
    - "`SCPEngine` batches discrete events per `run_slice()` `UnitOfWork`, preserves `self.generator` across waves, updates `_sync_heap_to_db()` via Core `delete` + `bulk_insert_mappings`, and queries allocated trays in `_handle_pio_case_picked()` via SQL `JOIN` without N+1 queries."
  artifacts:
    - "warehouse_sim/src/generators/pio_generator.py updated with catalog/probability caching and batched order persistence."
    - "warehouse_sim/src/simulation/scheduler.py updated with SQL status/item_id filtering and single end-of-tick flush."
    - "warehouse_sim/src/simulation/engine.py updated with Core heap sync, generator cache reuse, SQL tray lookup, and `run_slice()` UoW batching."
    - "warehouse_sim/tests/test_scalability_engine.py passes 10,000-SKU stepping performance and determinism parity tests."
  key_links:
    - "`SCPScheduler.schedule_tick()` uses `OrderRepository(..., statuses=...)` and `ix_lu_state_area` / `ix_lu_state_order` / `ix_lui_state_item` composite indexes added in Plan 2.1."
    - "`SCPEngine.run_slice()` handles `AUTO_SAVE_CHECKPOINT` safely inside its batched UoW by flushing before checkpoint snapshot cloning and writing `TelemetrySample` via Plan 2.2's fast recorder."
---

# Plan 2.3: Engine, Scheduler & PIO Generator Scalability

## Objective
Eliminate full-catalog 10k/30k ORM scans, N+1 DB queries, per-order probability recomputations, and per-event SQLite commits across `PickingOrderGenerator`, `SCPScheduler`, and `SCPEngine` so 10,000-SKU simulations generate waves and step quickly while keeping 100% deterministic `PCG64` and `state_digest` parity.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/phases/2/RESEARCH.md`
- `warehouse_sim/src/generators/pio_generator.py`
- `warehouse_sim/src/simulation/scheduler.py`
- `warehouse_sim/src/simulation/engine.py`
- `warehouse_sim/tests/test_pio_generator.py`
- `warehouse_sim/tests/test_simulation_scheduler.py`
- `warehouse_sim/tests/test_simulation_engine.py`

## Tasks

<task type="auto">
  <name>Cache catalog context & ABC weights and batch order persistence in `warehouse_sim/src/generators/pio_generator.py`</name>
  <files>
    warehouse_sim/src/generators/pio_generator.py
  </files>
  <action>
    Eliminate repeated 10,000-row DB reloads, redundant cubature checks, per-order `item_probs` recomputation, and per-line ORM flushes in `PickingOrderGenerator` and `ABCVelocityWeightedStrategy`.

    Steps:
    1. On `PickingOrderGenerator`:
       - Add an instance catalog cache `_catalog_cache` keyed by `(state.id, target_cub_name, item_count, db_bind_id)` storing `(sorted_items, sorted_pkvs_by_item_id, target_cubature, target_loading_aid)` where `item_count = int(session.scalar(select(func.count(Item.id)).where(Item.state_id == state.id)) or 0)` acts as a <0.2ms staleness check if any test mutates `Item` rows.
       - Add a `context_validated: bool` (or cached validation flag per `(state.id, target_cubature.id, item_count)`) so `StatisticalMultiSKUStrategy.generate_orders()` skips re-validating cubature and re-sorting `sorted_items` / `sorted_pkvs_by_item_id` when already pre-sorted and validated for that catalog snapshot.
    2. On `ABCVelocityWeightedStrategy`:
       - Cache the `np.ndarray` probability vector returned by `_compute_item_probabilities(sorted_items)` keyed by `(id(sorted_items), len(sorted_items), repr(self.config.custom_options.get("abc_weights")), repr(self.config.custom_options.get("seasonal_multiplier")))` so multi-order waves compute the 10,000-element `np.float64` vector ONCE instead of per order while preserving exact floating-point bit-for-bit parity.
    3. In `PickingOrderGenerator._persist_generated_orders()`:
       - Assign all `order.id`, `line.id`, `order.lines`, and `event_record`, then stage via `uow.session.add_all(...)` and execute a single `uow.session.flush()` (instead of calling `save_picking_order_line` and `save_picking_order` flushes per row).

    AVOID: Altering the `sorted_items` sort order (`item_number` ASC), `PKV` sort order (`version_code` ASC), or `np.float64` arithmetic in `_compute_item_probabilities`, because `PCG64` draws must remain bit-for-bit identical.
    USE: Lightweight `SELECT COUNT(item.id)` cache validation so any unit test that adds/edits `Item` rows on an existing `SimulationState` still invalidates automatically.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_pio_generator.py -v
  </verify>
  <done>
    All tests in `test_pio_generator.py` pass with zero regressions, `ABCVelocityWeightedStrategy` computes probabilities once per catalog/config, and `_persist_generated_orders` flushes once per wave.
  </done>
</task>

<task type="auto">
  <name>Optimize `SCPScheduler.schedule_tick()` and `calculate_hours_of_supply()` with targeted SQL `JOIN` and status queries</name>
  <files>
    warehouse_sim/src/simulation/scheduler.py
  </files>
  <action>
    Eliminate full-table High Bay (`29,510` rows), Picking Reserve (`2,500–5,000` rows), and historical Order scans plus N+1 queries in `SCPScheduler`.

    Steps:
    1. In `calculate_hours_of_supply()`: query only `PickingOrder` rows matching `statuses=(OrderStatus.PLANNED, OrderStatus.RELEASED, OrderStatus.IN_PROGRESS)` using `uow.orders.get_picking_orders(state_id, statuses=active_statuses)` instead of loading all completed historical PIOs.
    2. In `schedule_tick()`:
       - Query `candidate_pios = uow.orders.get_picking_orders(state_id, statuses=(OrderStatus.PLANNED, OrderStatus.RELEASED))`, sort by `(planned_start_time, latest_finish_time, pio_number)`, and batch-load `PickingOrderLine`s (chunked at 900 if `len(pio_ids) > 900`).
       - Extract `needed_item_ids = {pol.item_id for lines in lines_by_pio.values() for pol in lines}`.
       - Only if `needed_item_ids` is non-empty:
         - Query unallocated, non-in-transit `PICKING_RESERVE` `(LoadingUnit, LoadingUnitItem.item_id)` via `JOIN` filtered by `LoadingUnitItem.item_id.in_(chunk)` (chunked at 900), `LoadingUnit.state_id == state_id`, `LoadingUnit.current_area_type == StorageAreaType.PICKING_RESERVE`, `LoadingUnit.in_transit_tpo_id.is_(None)`, `LoadingUnit.allocated_to_order_id.is_(None)`. Sort each item's tray list by `t.lu_barcode` ASC for exact FIFO order.
       - Query `active_rpos = uow.orders.get_repacking_orders(state_id, statuses=active_rpo_statuses)`. Only if `active_rpos` is non-empty, query `TransportOrder.related_rpo_id`, `TransportOrder.related_pio_id` where `TransportOrder.state_id == state_id`, `TransportOrder.related_rpo_id.in_(active_rpo_ids)`, `TransportOrder.related_pio_id.is_not(None)`.
       - Perform Step c tray allocation in memory (staging via `uow.session.add(...)` without intermediate flushes) and compute `head_pio_id`, `d_head`, and `deficit_item_ids` BEFORE touching `HIGH_BAY_RESERVE`!
       - Only if `deficit_item_ids` is non-empty:
         - Query `(LoadingUnit, LoadingUnitItem)` via `JOIN` filtered by `LoadingUnit.state_id == state_id`, `LoadingUnit.current_area_type == StorageAreaType.HIGH_BAY_RESERVE`, `LoadingUnit.in_transit_tpo_id.is_(None)`, `LoadingUnitItem.item_id.in_(chunk)`.
         - Batch-load `PackagingVersion`s for `deficit_item_ids` into `pkvs_by_item: dict[UUID, list[PackagingVersion]]` (removing the N+1 `get_packaging_versions(state_id, line.item_id)` call at line 380).
         - Query `high_bay_area` once outside the `for pio ... for line` loop.
       - In Step e (picking station assignment), query `allocated_trays` directly in SQL (`LoadingUnit.state_id == state_id`, `LoadingUnit.current_area_type == StorageAreaType.PICKING_RESERVE`, `LoadingUnit.allocated_to_order_id == pio.id`, `LoadingUnit.in_transit_tpo_id.is_(None)`, ordered by `LoadingUnit.lu_barcode`) instead of scanning all `PICKING_RESERVE` LUs.
       - Use `uow.session.add(...)` for staged mutations and rely on the single `uow.session.flush()` at the end of `schedule_tick()`.

    AVOID: Scanning all `HIGH_BAY_RESERVE` pallets or loading all `PICKING_RESERVE` trays when `deficit_item_ids`/`needed_item_ids` is empty or small, and avoid breaking SQLite bind-parameter limits (`chunk_size = 900`).
    USE: Composite indexes (`ix_lu_state_area`, `ix_lu_state_order`, `ix_lui_state_item`, `ix_pkv_state_item`, `ix_pio_state_status`, `ix_rpo_state_status`).
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_simulation_scheduler.py -v
  </verify>
  <done>
    All tests in `test_simulation_scheduler.py` pass without regressions, and `schedule_tick()` performs zero full-High-Bay scans or N+1 queries.
  </done>
</task>

<task type="auto">
  <name>Optimize `SCPEngine` heap sync, tray dispatch, and `run_slice()` UoW batching, and add 10k engine benchmark tests</name>
  <files>
    warehouse_sim/src/simulation/engine.py
    warehouse_sim/tests/test_scalability_engine.py
  </files>
  <action>
    Eliminate per-event DB commits, Core heap sync overhead, generator cache discard, and N+1 tray scans in `SCPEngine`, then validate 10,000-SKU stepping and determinism in `test_scalability_engine.py`.

    Steps:
    1. In `warehouse_sim/src/simulation/engine.py`:
       - `_sync_heap_to_db(uow)`: replace row-by-row `get_events()` + `uow.session.delete(r)` + `uow.session.add(rec)` with `uow.session.exec(delete(SimulationEventRecord).where(SimulationEventRecord.state_id == self.state_id, SimulationEventRecord.event_type.in_(valid_event_types)))` followed by `uow.session.bulk_insert_mappings(SimulationEventRecord, [...])` (giving explicit `id=uuid4()` on each mapping) and `uow.session.flush()`.
       - `_get_occupied_lanes(uow, corridor_id)`: query only `(TransportOrder.lane_index, TransportOrder.source_zone, TransportOrder.target_zone)` for `status == OrderStatus.IN_PROGRESS` and `lane_index.is_not(None)`.
       - `_handle_pio_wave_arrival()`: instead of reconstructing `self.generator = PickingOrderGenerator(self.config.pio_generator, self.rng)` on every wave, keep `self.generator` intact (preserving its catalog & ABC probability cache!) and only sync `self.generator.strategy.rng = self.rng` unless `self.generator.config != self.config.pio_generator`.
       - `_handle_pio_case_picked()`: replace `get_loading_units(..., PICKING_RESERVE)` + N+1 `get_loading_unit_items(t.id)` loop with a single SQL `JOIN` query selecting `(LoadingUnit, LoadingUnitItem.item_id)` where `LoadingUnit.state_id == self.state_id`, `LoadingUnit.current_area_type == StorageAreaType.PICKING_RESERVE`, `LoadingUnit.allocated_to_order_id == pio.id`, `LoadingUnit.in_transit_tpo_id.is_(None)`, ordered by `LoadingUnit.lu_barcode`.
       - `_handle_scheduler_tick()`: look up `report.dispatched_tpos` with `TransportOrder.id.in_(report.dispatched_tpos)` instead of loading all historical `TransportOrder`s (`get_transport_orders(self.state_id)`).
       - `run_slice(target_sim_time)`: open ONE `with self.db.unit_of_work() as uow:` around the `while self.events and self.events[0].sim_time <= target_sim_time:` loop (flushing before `create_checkpoint` / `record_telemetry_sample` as already handled, and updating `state.sim_time`, `state.rng_state_json`, and `_sync_heap_to_db(uow)` at the end of that same UoW). Note: if an event is `AUTO_SAVE_CHECKPOINT`, calling `uow.session.flush()` prior to `self.create_checkpoint(..., uow=uow)` guarantees snapshot visibility!
       - `_rebuild_in_memory_state()`: invalidate any cached `self.generator._catalog_cache` cleanly when state rewinds/rebuilds.
    2. Create `warehouse_sim/tests/test_scalability_engine.py` (using `tmp_path` SQLite DB — never touching `warehouse_sim/src/data/warehouse_sim.db*`):
       - Load `warehouse_sim/config/warehouse_10000_skus.yaml`, bootstrap state, and run `SCPEngine.run_slice(60.0)` (generating waves at `t=0`, `30`, `60` and running scheduler ticks every `5s`): assert total step duration `< 5.0s`, PIOs generated across A/B/C weighted SKUs, RPOs/TPOs dispatched, and `compute_state_digest()` identical across two independent runs with identical seed (`master_seed=2026`).
       - Verify `< 64 KB` snapshot reconstruction after 60s of simulated material flow.

    AVOID: Creating nested `self.db.unit_of_work()` inside `handle_event()` during batched `run_slice()`, or breaking `test_simulation_engine.py` / `test_e2e_determinism.py` cross-speed digest equality.
    USE: Single `UnitOfWork` per `run_slice()` and preserve `self.generator`'s cached catalog across waves.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_simulation_engine.py warehouse_sim/tests/test_e2e_determinism.py warehouse_sim/tests/test_scalability_engine.py -v
  </verify>
  <done>
    All tests in `test_simulation_engine.py`, `test_e2e_determinism.py`, and `test_scalability_engine.py` pass with 0 failures/skips, confirming 10,000-SKU stepping performance and exact determinism.
  </done>
</task>

## Must-Haves
- [ ] `PickingOrderGenerator` and `ABCVelocityWeightedStrategy` cache sorted catalog data and probability arrays across waves/orders with exact `PCG64` draw parity.
- [ ] `SCPScheduler.schedule_tick()` uses SQL status and `item_id` filters without full High Bay / Picking Reserve scans or N+1 PKV queries.
- [ ] `SCPEngine.run_slice()` batches events per slice, uses Core heap sync, and steps 10,000-SKU simulations responsively with deterministic `state_digest`.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] Zero regressions in `test_pio_generator.py`, `test_simulation_scheduler.py`, `test_simulation_engine.py`, and `test_e2e_determinism.py`
