---
phase: 2
plan: 3
completed_at: 2026-11-23T17:16:30+01:00
duration_minutes: 20
---

# Summary: Plan 2.3 — Engine, Scheduler & PIO Generator Scalability

## Results
- 3/3 tasks completed
- All task verifications and regression suites passed (`23` PIO generator tests + `15` scheduler tests + `16` engine tests + `4` E2E determinism tests + `3` 10k engine scalability tests = `61` tests passed, `0` failures/skips)
- Zero regressions on `default_warehouse`, `high_throughput_warehouse`, and exact/concurrency/determinism tests; 10,000-SKU `run_slice(60.0)` executes in `< 5.0s` with identical `compute_state_digest()` and `< 64 KB` snapshot reconstruction

## Tasks Completed
| Task | Description | Commit | Status |
|------|-------------|--------|--------|
| 1 | Cache catalog context & ABC weights and batch order persistence in `warehouse_sim/src/generators/pio_generator.py` | `de1a444` | ✅ |
| 2 | Optimize `SCPScheduler.schedule_tick()` and `calculate_hours_of_supply()` with targeted SQL `JOIN` and status queries | `0d1d9bf` | ✅ |
| 3 | Optimize `SCPEngine` heap sync, tray dispatch, and `run_slice()` UoW batching, and add 10k engine benchmark tests | `0a021e0` | ✅ |

## Deviations Applied
- **[Environment Adaptation — No Code Deviation]:** Executed tests with the main repository virtualenv interpreter (`PYTHONPATH=. /home/astegger/Documents/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/.venv/bin/pytest`) because the isolated git worktree omits the untracked `warehouse_sim/.venv` directory (`pio_generator.__file__` verified importing from this worktree).
- **[Rule 1 / Performance Fix in `engine.py` Scope]:** Replaced full `uow.replay.get_movement_logs(self.state_id)` / `get_telemetry_samples(self.state_id)` ORM scans in `SCPEngine._rebuild_in_memory_state()` and `_persist_telemetry_sample_copy()` with `.limit(1)` existence checks and a SQL `GROUP BY corridor_id` query so initializing `SCPEngine` at `t=0.0` or copying checkpoint telemetry does not hydrate 32,010+ `MovementLog` ORM rows on 10,000-SKU states.

## Files Changed
- `warehouse_sim/src/generators/pio_generator.py` — Added `PickingOrderGenerator._catalog_cache` keyed by `(state.id, target_cub_name, item_count, db_bind_id)` with `SELECT COUNT(Item.id)` staleness detection and `invalidate_catalog_cache()`, added `context_pre_sorted`/`context_validated` flags on `PIOGenerationContext` to skip redundant cubature validation and sorting in `StatisticalMultiSKUStrategy.generate_orders()`, added bounded identity-checked `_item_probs_cache` on `ABCVelocityWeightedStrategy` preserving bit-for-bit `np.float64`/`PCG64` parity, and switched `_persist_generated_orders()` to `uow.session.add_all(...)` + single `flush()`.
- `warehouse_sim/src/simulation/scheduler.py` — Filtered `calculate_hours_of_supply()` and `schedule_tick()` order queries by `statuses` in SQL, chunked `IN` clauses at `chunk_size = 900`, restricted `PICKING_RESERVE` tray lookups via `JOIN` to `needed_item_ids`, computed `head_pio_id`/`d_head`/`deficit_item_ids` before touching `HIGH_BAY_RESERVE`, queried High Bay pallets and `PackagingVersion`s via SQL `JOIN`/batch `IN` filtered to `deficit_item_ids`, moved `high_bay_area` lookup outside order loops, queried Step e `allocated_trays` directly via SQL (`ix_lu_state_order`), and staged mutations for a single end-of-tick `uow.session.flush()`.
- `warehouse_sim/src/simulation/engine.py` — Replaced `_sync_heap_to_db()` row-by-row deletion/insertion with Core `delete(...)` + `bulk_insert_mappings(...)`, projected `(lane_index, source_zone, target_zone)` in `_get_occupied_lanes()`, preserved `self.generator` caches across waves in `_handle_pio_wave_arrival()`, queried `report.dispatched_tpos` via `TransportOrder.id.in_(...)` in `_handle_scheduler_tick()`, replaced `_handle_pio_case_picked()` N+1 tray scan with a single SQL `OUTER JOIN` ordered by `lu_barcode`, batched `run_slice()` into a single `UnitOfWork` (with explicit `uow.session.flush()` prior to `AUTO_SAVE_CHECKPOINT`), invalidated generator caches on `_rebuild_in_memory_state()`, and eliminated `32k+` `MovementLog` scans in `_rebuild_in_memory_state()`/`_persist_telemetry_sample_copy()`.
- `warehouse_sim/tests/test_scalability_engine.py` — Added `tmp_path`-isolated tests verifying `<5.0s` `run_slice(60.0)` on `warehouse_10000_skus.yaml`, warm generator/ABC caches across waves, A/B/C weighted SKU demand, `<64 KB` LIVE/REPLAY snapshot reconstruction at `t=60s`, identical `compute_state_digest()` across independent runs and slice granularities (`master_seed=2026`), `PCG64` cache parity + `Item` staleness invalidation, and `AUTO_SAVE_CHECKPOINT` flush + cache invalidation on rewind.

## Verification
- `PYTHONPATH=. /home/astegger/Documents/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_pio_generator.py -v`: ✅ `23 passed in 0.84s`
- `PYTHONPATH=. /home/astegger/Documents/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_simulation_scheduler.py -v`: ✅ `15 passed in 0.97s`
- `PYTHONPATH=. /home/astegger/Documents/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_scalability_engine.py -v`: ✅ `3 passed in 32.97s`
- `PYTHONPATH=. /home/astegger/Documents/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_simulation_engine.py warehouse_sim/tests/test_e2e_determinism.py warehouse_sim/tests/test_scalability_engine.py -v`: ✅ `23 passed in 345.69s (0:05:45)`
- `PYTHONPATH=. /home/astegger/Documents/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_pio_generator.py warehouse_sim/tests/test_simulation_scheduler.py -v`: ✅ `38 passed in 1.44s`

## Deferred
- None.
