---
phase: 2
plan: 2
wave: 1
depends_on: []
files_modified:
  - warehouse_sim/src/simulation/recorder.py
  - warehouse_sim/tests/test_scalability_telemetry.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "`MovementRecorder.reconstruct_snapshot_at()` runs in `O(N_logs)` (eliminating the `O(N_items × N_hb_logs)` loop) and produces `WarehouseSnapshotPayload` JSON strictly `< 64 KB` (`< 65,536` bytes) for 10,000-SKU catalogs in both LIVE and REPLAY modes."
    - "`HighBayZoneState.active_sku_count` and `SCPReserveZoneState.stocked_sku_count` preserve exact counts (`10,000` / actual stocked SKUs) even when maps/breakdowns are Top-20 truncated (`is_truncated=True`) for catalogs > 100 SKUs."
    - "`_collect_extended_telemetry_metrics()`, `record_telemetry_sample()`, `prune_after_rewind()`, and `get_timeline_response()` use SQL `GROUP BY`/Core `delete`/`update` and threshold-gated Top-N/explicit-SKU projection so 8-SKU & 18-SKU tests retain exact full-map parity while 10,000-SKU telemetry stays compact and fast."
  artifacts:
    - "warehouse_sim/src/simulation/recorder.py updated with scalability constants, `active_sku_count`/`stocked_sku_count`/`is_truncated` schema fields, `O(N)` snapshot assembly, SQL `GROUP BY` metrics, Core rewind pruning, `< 64 KB` WS frame enforcement, and `skus`/`top_n`/`include_per_item` timeline support."
    - "warehouse_sim/tests/test_scalability_telemetry.py passes 10,000-SKU snapshot speed, `< 64 KB` WS frame budget, Top-N accuracy, and explicit `skus=` historical series reconstruction tests."
  key_links:
    - "`PER_ITEM_FULL_MAP_MAX_SKUS = 100` gates truncation so `<= 100`-SKU profiles (8-SKU `default_warehouse`, 18-SKU `high_throughput_warehouse`, 2-SKU unit tests) emit full zero-padded per-item maps identically."
    - "`get_timeline_response(..., skus=[...])` reconstructs historical per-SKU High Bay & SCP Reserve counts from `MovementLog` when requested SKUs are outside the stored Top-50 `TelemetrySample` maps."
---

# Plan 2.2: Telemetry Aggregation, `O(N)` Snapshot Reconstruction & `<64 KB` WebSocket Budget

## Objective
Fix the quadratic `O(10,000 × 29,510)` snapshot scan, 320 KB per-sample `TelemetrySample` JSON bloat, 5-query flow scans, and 2.51 MB `WarehouseSnapshotPayload` WebSocket frames in `warehouse_sim/src/simulation/recorder.py` while keeping all `<= 100`-SKU profiles (8-SKU and 18-SKU suites) 100% unchanged.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/phases/2/RESEARCH.md`
- `warehouse_sim/src/simulation/recorder.py`
- `warehouse_sim/src/item_catalog.py`
- `warehouse_sim/src/models.py`
- `warehouse_sim/tests/test_recorder.py`
- `warehouse_sim/tests/test_extended_statistics.py`
- `warehouse_sim/tests/test_sim_service_recorder.py`

## Tasks

<task type="auto">
  <name>Optimize `_collect_extended_telemetry_metrics()`, `record_telemetry_sample()`, and `prune_after_rewind()` via SQL aggregation and threshold gating</name>
  <files>
    warehouse_sim/src/simulation/recorder.py
  </files>
  <action>
    Eliminate full-table ORM scans and 320 KB JSON writes in `MovementRecorder` for large catalogs (`> 100` SKUs) while preserving exact zero-padded per-item maps for `<= 100`-SKU catalogs.

    Steps:
    1. Define module-level threshold constants in `warehouse_sim/src/simulation/recorder.py`:
       - `PER_ITEM_FULL_MAP_MAX_SKUS = 100`
       - `TELEMETRY_SAMPLE_TOP_N = 50`
       - `WS_ITEM_MAP_TOP_N = 20`
       - `WS_SAMPLE_LU_LIMIT = 20`
       - `WS_IN_TRANSIT_LU_LIMIT = 25`
       - `WS_QUEUED_LU_LIMIT = 10`
       - `WS_FRAME_BUDGET_BYTES = 65536`
    2. Add `Optional[int] = None` / `bool = False` fields to DTOs in `recorder.py`:
       - `HighBayZoneState`: `active_sku_count: Optional[int] = None`, `is_truncated: bool = False`
       - `SCPReserveZoneState`: `stocked_sku_count: Optional[int] = None`, `is_truncated: bool = False`
    3. Update `_collect_extended_telemetry_metrics()`:
       - Query `catalog_sku_count = int(uow.session.scalar(select(func.count(Item.id)).where(Item.state_id == state.id)) or 0)`.
       - Query High Bay pallet counts per `Item.item_number` using SQL `GROUP BY Item.item_number` (`func.count(func.distinct(LoadingUnit.id))`) and SCP Reserve cases per `Item.item_number` using SQL `GROUP BY Item.item_number` (`func.sum(LoadingUnitItem.case_quantity)`), plus SQL `GROUP BY RepackingStation.station_type` for busy/active stations and SQL `COUNT(*)` for `TransportOrder.status == IN_PROGRESS` (checking total `RepackingStation` / `TransportOrder` counts via SQL `COUNT(*)` to trigger the exact existing synthetic `MovementLog`-only fallbacks when needed in unit tests!).
       - When `catalog_sku_count <= PER_ITEM_FULL_MAP_MAX_SKUS`: populate `{item_number: 0}` for all catalog items before merging SQL aggregates (preserving exact zero-count keys asserted by `test_extended_statistics.py:548`).
       - When `catalog_sku_count > PER_ITEM_FULL_MAP_MAX_SKUS`: sort non-zero aggregates descending by `(-count, item_number)` and serialize only Top `TELEMETRY_SAMPLE_TOP_N` (`50`) entries into `high_bay_pallets_by_item_json` and `scp_reserve_cases_by_item_json` using `separators=(",", ":")`, while still setting `high_bay_pallets` and `scp_reserve_cases` to the exact global sums across ALL SKUs!
    4. In `record_telemetry_sample()`: replace the 5 separate `SELECT * FROM MovementLog` `_count_flow()` queries with a single SQL `SELECT MovementLog.corridor_id, COUNT(*) ... GROUP BY MovementLog.corridor_id` query.
    5. In `prune_after_rewind()`: replace the `for ml in ...: uow.session.delete(ml)` and `for ts in ...: uow.session.delete(ts)` ORM loops with SQLAlchemy Core `delete(MovementLog)`, `delete(TelemetrySample)`, and `update(MovementLog).values(exit_sim_time=None)` statements.

    AVOID: Omitting zero-value keys when `catalog_sku_count <= 100` (would break `test_extended_statistics.py`), or using `hb_pallets = sum(top_50.values())` instead of the full SQL aggregate sum for `high_bay_pallets` and `scp_reserve_cases`.
    USE: `sqlalchemy.func` (`count`, `sum`, `distinct`), `delete`, `update` in `recorder.py`.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_extended_statistics.py warehouse_sim/tests/test_recorder.py -v
  </verify>
  <done>
    All tests in `test_extended_statistics.py` and `test_recorder.py` pass cleanly, telemetry flow queries execute in 1 SQL query, and `TelemetrySample` JSON size at `>100` SKUs stays under 5 KB per row.
  </done>
</task>

<task type="auto">
  <name>Fix `O(N²)` `reconstruct_snapshot_at()`, enforce `<64 KB` WS frame budgets, and add `skus`/`top_n`/`include_per_item` timeline queries</name>
  <files>
    warehouse_sim/src/simulation/recorder.py
  </files>
  <action>
    Eliminate quadratic scans and multi-megabyte WebSocket snapshots in `MovementRecorder.reconstruct_snapshot_at()` and `get_timeline_response()`.

    Steps:
    1. Cache parsed profile storage/corridor metadata on `MovementRecorder` (keyed by `(profile.id, profile.config_hash)`) using `yaml_safe_load_fast` from `warehouse_sim.src.item_catalog` instead of calling `yaml.safe_load` twice per snapshot.
    2. Fix `reconstruct_snapshot_at()`:
       - Single-pass `O(N_logs)` grouping of `high_bay_logs` by `item_id` and `item_number` (`hb_by_item_id`, `hb_by_item_num`) — completely removing the nested `[ml for ml in high_bay_logs if ...]` comprehension.
       - Query `catalog_sku_count` via `COUNT(*)` first (or fetch `(Item.id, Item.item_number, Item.name, Item.abc_class)` column tuples instead of full ORM objects).
       - Compute `active_sku_count = len(catalog_items) if catalog_items else len(item_groups)` and `stocked_sku_count = len(sku_tray_counts)`.
       - When `catalog_sku_count > PER_ITEM_FULL_MAP_MAX_SKUS`:
         - Build Top-`WS_ITEM_MAP_TOP_N` (`20`) `sku_breakdown` sorted by `(-pallet_count, -total_cases, item_number)`, setting `high_bay_zone.is_truncated = True` and `active_sku_count = catalog_sku_count` (or active count matching `len(catalog_items)`).
         - Cap `sku_tray_counts`, `sku_case_counts`, `ext_hb_pallets_by_item`, and `ext_scp_cases_by_item` to Top-`WS_ITEM_MAP_TOP_N` (`20`) non-zero entries (`(-count, sku)`), setting `scp_reserve_zone.is_truncated = True` and `stocked_sku_count = len(full_sku_tray_counts)`.
         - Cap `hb_sample_lus`, `sample_trays`, and `outbound_pallets` to `WS_SAMPLE_LU_LIMIT` (`20`) when not `high_speed_aggregation` (still `[]` when `high_speed_aggregation` is True).
         - Cap `in_transit_lus` to `WS_IN_TRANSIT_LU_LIMIT` (`25`) and `queued_lus` to `WS_QUEUED_LU_LIMIT` (`10`) per corridor.
       - Replace the 5 per-corridor `SELECT * FROM MovementLog` flow queries in `reconstruct_snapshot_at()` with one `GROUP BY corridor_id` `COUNT(*)` query; query `PickingOrder` / `RepackingOrder` / `PickingOrderLine` only for stations that actually have an active order instead of unconditionally loading all orders.
       - Add a final payload size guard helper `_enforce_ws_budget(payload: WarehouseSnapshotPayload) -> WarehouseSnapshotPayload`: if `len(payload.model_dump_json().encode("utf-8")) >= WS_FRAME_BUDGET_BYTES`, progressively trim `sample_lus`/`sample_trays`/`outbound_pallets`/`queued_lus`/`in_transit_lus` and Top-N maps (updating `is_truncated = True`) until serialized UTF-8 byte length is strictly `< WS_FRAME_BUDGET_BYTES`.
    3. Update `get_timeline_response()` signature (preserving backward-compatible defaults):
       `get_timeline_response(self, uow, state_id, max_points: int = 500, include_per_item: Optional[bool] = None, skus: Optional[list[str]] = None, top_n: Optional[int] = None) -> TimelineResponse`
       - Check `catalog_sku_count`. Resolve `effective_include_per_item = include_per_item if include_per_item is not None else (catalog_sku_count <= PER_ITEM_FULL_MAP_MAX_SKUS)`.
       - When `effective_include_per_item` is False and `skus` is None: skip `json.loads` on `high_bay_pallets_by_item_json`/`scp_reserve_cases_by_item_json` and emit `{}` per-item maps on `TimelinePoint` (`~50 KB` total).
       - Add a helper `get_per_item_history(self, uow, state_id, sample_times: list[float], skus: Optional[list[str]] = None, top_n: Optional[int] = None)`:
         - When `skus` is specified (e.g., from `/statistics?skus=SKU-08421`), query `MovementLog` filtered by `(MovementLog.state_id == state_id, MovementLog.item_number.in_(skus), MovementLog.state_type == LUStateType.IN_STORAGE)` and reconstruct exact per-timestamp High Bay pallet counts (`COUNT(DISTINCT lu_id)`) and SCP Reserve case counts (`SUM(quantity_cases)`) at each `sim_time` in `sample_times` (and at `target_sim_time` for `current` if requested), even if the SKU was outside the Top-50 `TelemetrySample` cache!
         - When `skus` is None and `catalog_sku_count > PER_ITEM_FULL_MAP_MAX_SKUS` and `effective_include_per_item` is True (used by `/statistics`), cap per-item maps to `top_n or WS_ITEM_MAP_TOP_N` (`20`) ranked by peak value across the sampled series.

    AVOID: Mutating behavior for `catalog_sku_count <= 100` (`default_warehouse`, `high_throughput_warehouse`), because `test_sim_service_recorder.py` checks exact equality between `TimelinePoint` and `reconstruct_snapshot_at` and `sum(by_item.values()) == total`.
    USE: Single-pass `dict` grouping and `GROUP BY` SQL queries.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_recorder.py warehouse_sim/tests/test_sim_service_recorder.py -v
  </verify>
  <done>
    All tests in `test_recorder.py` and `test_sim_service_recorder.py` pass without regressions, and `reconstruct_snapshot_at` enforces `< 65,536`-byte frames on large catalogs.
  </done>
</task>

<task type="auto">
  <name>Write `warehouse_sim/tests/test_scalability_telemetry.py` verifying 10k-SKU speed, `<64 KB` WS frames, and arbitrary-SKU `MovementLog` history</name>
  <files>
    warehouse_sim/tests/test_scalability_telemetry.py
  </files>
  <action>
    Create `warehouse_sim/tests/test_scalability_telemetry.py` using isolated `tmp_path` SQLite DBs with fast bulk fixture seeding so it tests `MovementRecorder` directly on 10,000 SKUs in ~2-3s (even when executed in parallel with Plan 2.1).

    Steps:
    1. Build a fast local test helper `_seed_10k_state(db)` using `session.bulk_insert_mappings` (inserting 10,000 `Item`s, 10,000 `PackagingVersion`s, 29,510 High Bay `LoadingUnit`s/`LoadingUnitItem`s/`MovementLog`s, and 2,500 SCP Reserve trays across ~1,400 distinct SKUs).
    2. Test `record_telemetry_sample()` on the 10k state: assert execution completes in `< 1.0s`, `sample.high_bay_pallets_total == 29510`, `sample.scp_reserve_cases_total == 2500`, `len(sample.high_bay_pallets_by_item) <= 50`, and `len(sample.high_bay_pallets_by_item_json.encode('utf-8')) < 4096`.
    3. Test `reconstruct_snapshot_at()` in both `LIVE` and `REPLAY` modes: assert execution completes in `< 1.5s`, serialized `snapshot.model_dump_json().encode("utf-8")` is strictly `< 65536` bytes (`< 64 KB`), `high_bay_zone.total_pallets == 29510`, `high_bay_zone.active_sku_count == 10000`, `high_bay_zone.is_truncated is True`, `len(high_bay_zone.sku_breakdown) <= 20`, `len(high_bay_zone.sample_lus) <= 20`, `scp_reserve_zone.current_trays == 2500`, `scp_reserve_zone.stocked_sku_count > 100`, and `scp_reserve_zone.is_truncated is True`.
    4. Test `get_timeline_response()`:
       - Default (`include_per_item=None`) on 10k state returns `high_bay_pallets_by_item == {}` and `scp_reserve_cases_by_item == {}` on `TimelinePoint`s.
       - With explicit `skus=["SKU-09999"]` (outside Top-50), reconstructs exact High Bay pallet count & SCP Reserve case count for `SKU-09999` across historical timestamps from `MovementLog`.
    5. Test `prune_after_rewind()` drops post-`T` rows and reopens spanning `MovementLog`s cleanly.

    AVOID: Calling slow unoptimized `StateBootstrapper` before Plan 2.1 is merged or touching `warehouse_sim/src/data/warehouse_sim.db*`.
    USE: Local `bulk_insert_mappings` fixture in `tmp_path` so Wave 1 parallel execution stays fast (<3s).
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_scalability_telemetry.py warehouse_sim/tests/test_extended_statistics.py warehouse_sim/tests/test_sim_service_recorder.py -v
  </verify>
  <done>
    All tests in `test_scalability_telemetry.py`, `test_extended_statistics.py`, and `test_sim_service_recorder.py` pass with 0 failures/skips, proving `<64 KB` WS frame budgets and sub-second 10k-SKU snapshot/telemetry reconstruction.
  </done>
</task>

## Must-Haves
- [ ] `MovementRecorder.reconstruct_snapshot_at()` runs in `O(N)` and strictly emits `< 65,536`-byte JSON payloads for 10,000 SKUs while preserving exact `active_sku_count` / `stocked_sku_count`.
- [ ] `TelemetrySample` writes use SQL `GROUP BY` aggregates and Top-50 per-item map storage above 100 SKUs, while `<= 100`-SKU profiles keep exact full zero-padded maps.
- [ ] Arbitrary non-Top-50 SKU historical time series reconstruct accurately from `MovementLog` when queried via `skus=[...]`.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] Zero regressions in `test_recorder.py`, `test_extended_statistics.py`, and `test_sim_service_recorder.py`
