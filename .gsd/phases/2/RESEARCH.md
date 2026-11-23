# Phase 2 Research: 10,000-SKU Engine, Persistence, Telemetry & UI Scalability

> **Date:** 2026-11-23
> **Mode:** Research (Level 2)
> **Scope:** Scalability bottlenecks and backward-compatible optimization strategies for `warehouse_10000_skus.yaml` (`10,000` SKUs, `29,510` initial High Bay pallets, `2,500` initial SCP reserve trays, `32,010` initial LUs/MovementLogs, `next_entity_seq = 84,049`).
> **Safety Note:** All benchmarks were executed against isolated `sqlite:///:memory:` or `tempfile.TemporaryDirectory()` databases; `warehouse_sim/src/data/warehouse_sim.db*` was never touched.

---

## 1. Executive Summary & Measured Baselines (10,000 SKUs)

Loading `warehouse_sim/config/warehouse_10000_skus.yaml` + `warehouse_sim/config/catalogs/warehouse_10000_skus_catalog.yaml` is already fast (`0.067s` for 10,000 SKUs via `load_warehouse_config`), but downstream seeding, checkpointing, stepping, telemetry/WebSocket serialization, REST endpoints, and React rendering exhibit severe `O(N)`/`O(N²)`/per-row-flush bottlenecks:

| Operation / Payload (10,000 SKUs) | Current Measured Cost | Primary Root Cause |
|---|---|---|
| `StateBootstrapper.initialize_state_from_config()` + commit | **57.795s** | ~140,000 individual `session.add()` + `session.flush()` calls (`bootstrap.py:239-388`) |
| `bulk_insert_mappings` equivalent (`10k` items, `32,010` LUs/MLs) | **1.877s** (~30.8x faster) | Eliminates per-row ORM flushes while preserving deterministic `uuid5` IDs |
| `StateRepository.compute_state_digest()` | **1.929s** | Hydrates ~84,048 full SQLModel ORM objects (`database.py:1348-1368`) |
| `StateRepository.create_checkpoint()` | **13.447s** | Row-by-row ORM clone + 10k `session.get()` + ~6.9 MB `_CHECKPOINT_ID_MAP` JSON (`database.py:453-636`) |
| `StateRepository.restore_checkpoint_into_active()` | **12.328s** | Same row-by-row `_copy_child_entities()` ORM loop (`database.py:1051-1056`) |
| `StateRepository.branch_from_checkpoint()` (2 checkpoints) | **42.072s** | Clones snapshot + `32,010` `MovementLog` ORM adds + clones ALL ancestor checkpoints (`database.py:1225-1339`) |
| `PickingOrderGenerator.generate_and_persist()` (1 order) | **0.337s** / wave | Reloads 10k Items + 10k PKVs from DB, re-validates cubature & recomputes 10k-item probabilities per order (`pio_generator.py:422-609, 752-795`) |
| `SCPScheduler.schedule_tick()` (every 5s sim-time) | **1.600s** / tick | Fetches all `29,510` HB LUs + `29,510` LUIs + N+1 PKVs + all historical RPOs/TPOs (`scheduler.py:235-383`) |
| `MovementRecorder.record_telemetry_sample()` (per event) | **0.462s** / sample; **320,000 bytes** JSON | Fetches all 10k Items + 32k LUs/LUIs; writes two `160,000`-byte JSON maps per row (`recorder.py:581-835`) |
| `MovementRecorder.reconstruct_snapshot_at()` | **>30s** (timed out 10s window) | `O(N_items × N_hb_logs)` = `10,000 × 29,510` (`295.1M`) inner list scan (`recorder.py:1045-1046`) |
| `WarehouseSnapshotPayload` (WS frame) | **2,628,570 bytes (~2.51 MB)** | **40.1x over `<64 KB` (`65,536` B) cap**; even 0-SKU-map with `100+100` `sample_lus`/`sample_trays` is **89,685 B** |
| `GET /orders/config` (`available_items`) | **2,184,068 bytes (~2.08 MB)** | Eagerly fetched on every profile/state switch (`useSimStore.ts:247, 457, 796`) |
| `GET /zones/ZONE_1_HIGH_BAY` | **~14.32 MB** | `29,510` `stationary_lus` (`12,748,320` B) + `10,000` `sku_breakdown` (`2,264,847` B) |
| `GET /timeline` / `GET /statistics` (500 points) | **~133.65 MB** | `280,294` B per `TimelinePoint` × 500 points (`recorder.py:1766-1781`) |
| Frontend DOM (`StatisticsPage`, `ZoneDetailPage`, `ExactOrdersEditor`) | **10,000+ SVG paths / DOM nodes** | Auto-selects all 10k SKUs (`StatisticsPage.tsx:354-368`), renders 10k pills (`SkuFilterBar.tsx:133`), 10k `<tr>` (`ZoneSpecificViews.tsx:209`), 10k `<option>` per line (`ExactOrdersEditor.tsx:357`) |

---

## 2. Persistence & Seeding (`StateBootstrapper`, `StateRepository`)

### 2.1 Bottleneck Trace

1. **`StateBootstrapper.initialize_state_from_config()` (`warehouse_sim/src/simulation/bootstrap.py:39-448`) — `57.795s`:**
   - **Per-entity `session.flush()` storm:**
     - `bootstrap.py:250`: `uow.inventory.save_item(item)` -> `database.py:1639-1642` calls `self.session.add(item); self.session.flush()` (`10,000` flushes).
     - `bootstrap.py:279`: `uow.inventory.save_packaging_version(pkv)` -> `database.py:1651-1654` (`10,000` flushes).
     - `bootstrap.py:287`: `uow.inventory.save_item(item)` again to set `default_pkv_id` (`10,000` flushes).
     - `bootstrap.py:327, 339`: `save_loading_unit(lu)` and `save_loading_unit_item(lui)` for `29,510` High Bay pallets (`59,020` flushes).
     - `bootstrap.py:340`: `recorder.record_lu_storage_enter(uow, lu, ...)` -> `recorder.py:440-471` runs `_close_open_interval` (`SELECT MovementLog`, 1 query), `_extract_lu_attributes` (`session.get(LoadingAid)`, `session.get(Item)`, `session.get(PackagingVersion)`, `get_by_id(state)`, plus fallback queries), `session.add(log)`, and `uow.session.flush()` (`29,510` flushes + `~150k` queries).
     - `bootstrap.py:365, 378, 379`: Same pattern for `2,500` initial SCP trays (`~7,500` flushes).
   - Total: **~140,000 SQLite round-trips/flushes** for `next_entity_seq = 84,049`.

2. **`StateRepository._copy_child_entities()` (`warehouse_sim/src/database.py:372-637`) — drives `create_checkpoint` (`13.447s`) & `restore_checkpoint_into_active` (`12.328s`):**
   - Instantiates ~84,048 SQLModel ORM objects one-by-one across 4 flush stages (`database.py:419-636`).
   - `database.py:499-504`: Loops over all `10,000` items calling `self.session.get(Item, remap(it.id))` to patch `default_pkv_id` after Stage 2 PKVs. However, `Item.default_pkv_id` in `warehouse_sim/src/models.py:188` has **no `foreign_key` constraint**, so `default_pkv_id = remap(it.default_pkv_id)` can be assigned directly in Stage 1!
   - `database.py:625-634`: Serializes `reverse_id_map` (~84,048 UUID->UUID pairs, ~6.9 MB JSON) into `SimulationEventRecord._CHECKPOINT_ID_MAP` on every checkpoint. Note that `warehouse_sim/tests/test_branching_checkpoints.py:772` explicitly verifies `_CHECKPOINT_ID_MAP` mapping after `MovementLog` reconciliation, so the `_CHECKPOINT_ID_MAP` record contract must remain intact (though JSON generation can use `separators=(",", ":")`).

3. **`StateRepository.clone_replay_history()` (`warehouse_sim/src/database.py:1123-1223`) & `branch_from_checkpoint()` (`database.py:1225-1339`) — `42.072s`:**
   - `database.py:1153-1185`: Loops over `32,010+` `MovementLog` rows and adds each via `self.session.add(MovementLog(...))`.
   - `database.py:1196-1221`: Loops over `TelemetrySample` rows (each holding `320 KB` of per-item JSON) via `self.session.add(...)`.
   - `database.py:1294-1328`: `branch_from_checkpoint()` clones **every ancestor checkpoint snapshot** via `clone_snapshot_for_checkpoint()`. With 2 checkpoints (`GENESIS` + `ck1`), it copies `3 × ~84,048` rows (`42.072s`). With `max_retained_auto_checkpoints: 64` (`warehouse_10000_skus.yaml:9`), branching at 64 auto-checkpoints would copy `65 × ~84,048 = ~5.46M` rows! Note `test_branching_checkpoints.py:252` explicitly requires ancestor checkpoints to be cloned and present on the branch.

4. **`StateRepository.compute_state_digest()` (`warehouse_sim/src/database.py:1341-1616`) — `1.929s`:**
   - Loads ~84,048 full SQLModel ORM objects (`database.py:1348-1368`), builds ~84,048 dicts, sorts them, and runs `json.dumps(canonical_obj, sort_keys=True, separators=(",", ":"))` (`database.py:1615`).

### 2.2 Optimizations Preserving Deterministic UUIDs & Digest Parity

- **`StateBootstrapper.initialize_state_from_config()`:**
  - Maintain local integer `seq = state.next_entity_seq` and compute `uuid5(state.id, f"{prefix}:{seq}")` in the exact same deterministic iteration order (`sorted(config.items, key=lambda it: it.item_number)`, `sorted(item_cfg.packaging_versions, key=lambda v: v.version_code)`), consuming `rng.random()` in the exact same pallet loop (`bootstrap.py:309`).
  - Accumulate dict rows for `Item`, `PackagingVersion`, `LoadingUnit`, `LoadingUnitItem`, and initial `MovementLog` (`state_type=LUStateType.IN_STORAGE`, `enter_sim_time=0.0`, without calling `_close_open_interval` or `_extract_lu_attributes` per LU since all attributes are already known in-memory!).
  - Insert via `uow.session.bulk_insert_mappings(...)` (or SQLAlchemy Core `insert(Model.__table__)` in chunks), then update `state.next_entity_seq = seq`.
  - **Measured parity/speed:** Benchmark showed `10,000` items + `10,000` PKVs + `32,010` LUs + `32,010` LUIs + `32,010` MovementLogs insert in **`1.877s`** (down from **`57.795s`**) with 100% bit-for-bit identical UUIDs, barcodes, RNG state, and `compute_state_digest()`.
- **`StateRepository._copy_child_entities()` & `clone_replay_history()`:**
  - Replace ORM `select(Model)` + `session.add(Model(...))` with SQLAlchemy Core column selects (`session.execute(select(Model.__table__.c...))`) + Python `uuid5` remapping + `session.bulk_insert_mappings(...)`.
  - Set `default_pkv_id = remap(it.default_pkv_id)` directly on Stage 1 `Item` dicts (eliminating the `10,000` `session.get(Item, ...)` lookups at `database.py:499-504`).
  - Same Core `SELECT` -> `bulk_insert_mappings` in `clone_replay_history()` (`database.py:1141-1223`).
- **`StateRepository.compute_state_digest()`:**
  - Replace the 13 `session.exec(select(Model)).all()` ORM hydrations (`database.py:1348-1368`) with Core tuple queries (`session.execute(select(Model.col1, ...).where(Model.state_id == state_id))`), keeping the exact same `round(..., 6)` formatting, sorting keys, and `json.dumps(..., sort_keys=True, separators=(",", ":"))` output for 100% digest parity.
- **SQLite / Index Gaps (`warehouse_sim/src/models.py`):**
  - Add composite indexes in `models.py` (and `DatabaseManager.create_db_and_tables()` auto-migrations at `database.py:93-132`):
    - `LoadingUnit`: `Index("ix_lu_state_area", "state_id", "current_area_type")` and `Index("ix_lu_state_order", "state_id", "allocated_to_order_id")`
    - `TransportOrder`: `Index("ix_tpo_state_status", "state_id", "status")`
    - `PickingOrder`: `Index("ix_pio_state_status", "state_id", "status")`
    - `RepackingOrder`: `Index("ix_rpo_state_status", "state_id", "status")`
    - `PackagingVersion`: `Index("ix_pkv_state_item", "state_id", "item_id")`
    - `MovementLog`: `Index("ix_movement_state_corridor_time", "state_id", "corridor_id", "enter_sim_time", "exit_sim_time")`

---

## 3. Simulation Stepping (`SCPEngine`, `SCPScheduler`, `PickingOrderGenerator`, `TelemetrySample`)

### 3.1 `SCPScheduler.schedule_tick()` (`warehouse_sim/src/simulation/scheduler.py:194-585`) — `1.600s / tick`

1. **Full-table scans every 5s tick:**
   - `scheduler.py:315-333`: Loads **all `29,510` High Bay `LoadingUnit` ORM objects** (`get_loading_units(state_id, StorageAreaType.HIGH_BAY_RESERVE)`) AND **all `29,510` `LoadingUnitItem` ORM objects** (`LoadingUnitItem.lu_id.in_(list(hb_pallet_map.keys()))`), even when only 0–10 SKUs actually have a replenishment deficit! *(Note: SQLite 3.45.1 in this venv allowed >40k bind vars, though builds with `SQLITE_MAX_VARIABLE_NUMBER=32766` would crash above 32,766 pallets.)*
   - `scheduler.py:235-238`: Loads **all `2,500–5,000` unallocated trays** in `PICKING_RESERVE` every tick, and `scheduler.py:551-554` re-queries **all trays in `PICKING_RESERVE` again inside the `for pio in candidate_pios` loop**.
   - `scheduler.py:257, 259, 226`: Calls `get_repacking_orders(state_id)`, `get_transport_orders(state_id)`, and `get_picking_orders(state_id)` (twice, via `calculate_hours_of_supply` at `scheduler.py:167` and `schedule_tick` at `scheduler.py:226`) without `status` filters, loading all completed historical orders on every tick.
2. **N+1 queries & per-row flushes:**
   - `scheduler.py:380`: Calls `uow.inventory.get_packaging_versions(state_id, line.item_id)` inside the `for pio ... for line` loop.
   - `scheduler.py:282, 285, 374, 486, 503, 507, 516, 528, 543, 547, 579, 582`: Individual `save_*` calls flushing per tray/line/area/station.
3. **Optimization:**
   - Query `PickingOrder`, `RepackingOrder`, `TransportOrder` filtered by active `OrderStatus` in SQL.
   - Compute `needed_item_ids` from `candidate_pios` lines first; query `PICKING_RESERVE` unallocated trays joined with `LoadingUnitItem` filtered by `item_id IN needed_item_ids` (and `allocated_to_order_id IS NULL AND in_transit_tpo_id IS NULL`).
   - Compute `deficit_item_ids` before touching `HIGH_BAY_RESERVE`; if non-empty, query **only** matching High Bay `LoadingUnit` + `LoadingUnitItem` rows via `JOIN` with `LoadingUnitItem.item_id.in_(deficit_item_ids)` and batch-load `PackagingVersion` via `PackagingVersion.item_id.in_(deficit_item_ids)`.
   - Batch-stage mutations and perform a single `uow.session.flush()` at the end of `schedule_tick()`.

### 3.2 `PickingOrderGenerator` (`warehouse_sim/src/generators/pio_generator.py`) — `0.337s / wave`

1. **Per-wave full-catalog DB reloads:**
   - `engine.py:302` -> `pio_generator.py:752-795` (`build_context`): Loads all `10,000` `Item` and `10,000` `PackagingVersion` ORM rows on every `PIO_WAVE_ARRIVAL` event. `engine.py:310` also reinstantiates `PickingOrderGenerator` after every wave.
2. **Repeated `O(10,000)` work per wave & per order:**
   - `pio_generator.py:445`: `StatisticalMultiSKUStrategy.generate_orders` runs `_validate_cubature(context)` over all `10,000` items/PKVs on every wave, then `sorted(context.available_items, ...)` (`pio_generator.py:448`) and builds `sorted_pkvs_by_item_id` for all `10,000` items (`pio_generator.py:452-455`).
   - `pio_generator.py:597-609`: `ABCVelocityWeightedStrategy._select_skus()` calls `_compute_item_probabilities(sorted_items)` (`pio_generator.py:538-595`) **inside the per-order loop** (`pio_generator.py:478`), iterating `10,000` items twice and building a `10,000`-float `np.ndarray` for every single generated order!
   - `pio_generator.py:819, 823`: `_persist_generated_orders()` calls `save_picking_order_line` (flush) and `save_picking_order` (flush) per line/order.
3. **Optimization:**
   - Cache static catalog `(sorted_items, sorted_pkvs_by_item_id, cubature_validated_for)` on `SCPEngine` / `PickingOrderGenerator` keyed by `(state_id, target_cubature)` (invalidated on `update_pio_config`, `revert_to_checkpoint`, `restart_from_genesis`).
   - Compute `item_probs` once per `generate_orders()` (or cache on strategy by `(catalog_version, abc_weights, seasonal_multiplier)`), preserving exact `np.float64` values and `PCG64` draw parity.
   - Use `session.add_all(...)` + single `flush()` in `_persist_generated_orders()`.

### 3.3 `SCPEngine` Event Loop & `TelemetrySample` JSON Bloat (`engine.py`, `recorder.py`)

1. **Per-event UoW commits (`engine.py:1128-1133`):** `run_slice()` opens and commits a separate `with self.db.unit_of_work()` for every discrete event, plus `_sync_heap_to_db(uow)` (`engine.py:116-142`) which deletes and re-inserts all pending event rows at the end of every slice.
2. **Per-event `record_telemetry_sample()` (`engine.py:1113-1116`):**
   - Runs after nearly every event (`PIO_WAVE_ARRIVAL`, `SCHEDULER_TICK`, `TPO_ARRIVAL`, `RPO_LAYER_COMPLETE`, `PIO_CASE_PICKED`, `PIO_COMPLETE`).
   - `recorder.py:581-740` (`_collect_extended_telemetry_metrics`): queries all `10,000` `Item`s + `~32,010` `LoadingUnit`/`LoadingUnitItem` rows + all `TransportOrder`s into Python, initializes **two 10,000-key dicts** including zeros, and serializes **two `160,000`-byte JSON strings** (`320,000` bytes / `TelemetrySample` row, taking **`0.462s`** per call!).
   - `recorder.py:774-793`: Executes 5 separate full `SELECT * FROM MovementLog` queries for `_count_flow` instead of one `GROUP BY corridor_id` `COUNT(*)`.
3. **Per-case tray scan (`engine.py:908-922`):** `_handle_pio_case_picked` loads all `PICKING_RESERVE` trays and queries `get_loading_unit_items(t.id)` in a loop (N+1) on every picked case.
4. **Rewind pruning (`recorder.py:851-886`):** `prune_after_rewind` loads all post-`T` `MovementLog` and `TelemetrySample` ORM objects and calls `session.delete()` one-by-one instead of Core `delete()` / `update()`.
5. **TelemetrySample bloat mitigation strategies (backward-compatible with 8/18-SKU tests):**
   - `warehouse_sim/tests/test_extended_statistics.py:548, 560` asserts zero-count keys (`{"SKU-A": 2, "SKU-B": 0}`) for small synthetic catalogs, and `test_sim_service_recorder.py:298` asserts `sum(ext.high_bay_pallets_by_item.values()) == ext.high_bay_pallets_total`.
   - **Threshold gate (`PER_ITEM_FULL_MAP_MAX_SKUS = 100`):**
     - For `catalog_size <= 100`: preserve exact full per-item JSON maps on every `TelemetrySample`.
     - For `catalog_size > 100` (e.g., 10,000 SKUs):
       - Use SQL `GROUP BY` aggregates (`COUNT(DISTINCT lu.id)` / `SUM(case_quantity)`) for totals and active counts.
       - For `scp_reserve_cases_by_item_json`: store **non-zero** entries only (`<= 2,500` items -> `<= 40 KB` max, `23.4 KB` at `t=0`, `0` when empty).
       - For `high_bay_pallets_by_item_json` (where all 10,000 SKUs are non-zero = `160 KB` uncompressed): either (a) store **Top-N** (e.g., Top 50 by pallet count, ~800 B) in `TelemetrySample` + compute exact on-demand per-SKU stats from SQL `GROUP BY` for live/replay inspection, **or** (b) throttle `TelemetrySample` per-item snapshots to `SCHEDULER_TICK` / periodic intervals (or gzip/delta-encode) while still recording scalar metrics on every sample. Option (a) guarantees `< 45 KB` per row and `< 25 MB` for 500 samples even if `scp_reserve` has 2,500 distinct SKUs, while still allowing `/statistics?skus=...` to reconstruct exact history from `MovementLog` if needed!

---

## 4. Snapshot Reconstruction, WebSocket `<64 KB` Budget & REST Endpoints

### 4.1 `MovementRecorder.reconstruct_snapshot_at()` (`warehouse_sim/src/simulation/recorder.py:962-1715`)

1. **Quadratic `O(N_items × N_hb_logs)` bug (`recorder.py:1045-1046`):**
   ```python
   for item in catalog_items: # 10,000 items
       sk_logs = [ml for ml in high_bay_logs if ml.item_id == item.id or ml.item_number == item.item_number] # 29,510 logs
   ```
   Executes **~295.1 million** Python comparisons per snapshot call (>30s), blocking WebSocket broadcasts, `/state`, `/statistics`, and `/zones/*`.
   - **Fix:** Single-pass `O(N_logs)` grouping by `item_id` / `item_number` using `dict[Any, list[MovementLog]]` reduces this to `< 50 ms`.
2. **Unnecessary per-snapshot overhead:**
   - `recorder.py:995, 1495`: Calls `yaml.safe_load(profile.config_yaml)` twice per snapshot (cache parsed config fields per `profile_id` / `config_hash`).
   - `recorder.py:1526-1528`: Loads all `PickingOrder`, `RepackingOrder`, and `TransportOrder` rows for `state_id` unconditionally.
   - `recorder.py:1645-1647`: Calls `session.get(LoadingUnit)` + `_extract_lu_attributes()` for up to `20` queued TPOs per corridor.

### 4.2 WebSocket Frame `<64 KB` Cap (`WarehouseSnapshotPayload`)

Measured JSON sizes of `WarehouseSnapshotPayload` (`recorder.py:215-236`):
- **Current 10,000-SKU payload:** **`2,628,570` bytes (~2.51 MB)** — **40.1x over `65,536` bytes**.
- **Critical finding on `sample_lus` & `sample_trays`:** Even with `0` `sku_breakdown` and `0` per-item maps, `100` `hb_sample_lus` + `100` `sample_trays` (`recorder.py:1083, 1160`) serializes to **`89,685` bytes (~87.6 KB)**, which STILL breaches `< 64 KB`!
- **Measured compliant configuration for `> 100` SKUs:**
  - Cap `high_bay_zone.sku_breakdown` to Top-20 (or Top-50), `extended_statistics` maps (`high_bay_pallets_by_item`, `scp_reserve_cases_by_item`) and `scp_reserve_zone` maps (`sku_tray_counts`, `sku_case_counts`) to Top-20 (or Top-50), AND cap `sample_lus` / `sample_trays` to `20` each (plus `in_transit_lus` <= `25` per corridor, `queued_lus` <= `10` per corridor):
    - Top-50 maps/breakdown + `20+20` samples = **`38,190` bytes (~37.3 KB)**
    - Top-20 maps/breakdown + `20+20` samples = **`30,630` bytes (~29.9 KB)** (leaves ~35 KB headroom for active transit/queued LUs)
  - **Backward-compatibility guard (`ZoneCard.tsx`, `ZoneDetailPage.tsx`, `test_sim_service_recorder.py`):**
    - `ZoneCard.tsx:354` (`data-testid="high-bay-active-sku-count"`) reads `data.sku_breakdown?.length ?? 0`, and `ZoneCard.tsx:539` (`data-testid="scp-stocked-sku-count"`) reads `Object.keys(data.sku_tray_counts || {}).length`.
    - Add optional scalar fields `active_sku_count: Optional[int] = None` to `HighBayZoneState` and `stocked_sku_count: Optional[int] = None` to `SCPReserveZoneState` (plus `is_truncated: bool = False`) so ZoneCards/Overview display exact counts (`10,000` / `1,461`) even when the WS maps are Top-N capped!
    - Gate WS Top-N capping on `catalog_sku_count > 100` (or serialized size > `60,000` bytes) so `test_sim_service_recorder.py:268-339` and `test_api_branching_and_statistics.py:768-827` (8-SKU & 18-SKU) keep full maps and exact `sum(...) == total` parity.

### 4.3 REST Endpoints Payload & Query Audit

| Endpoint | Current 10k Size | Existing Test Constraints (`8`/`18` SKUs) | Recommended Bounded / Searchable / Paginated Strategy |
|---|---|---|---|
| **`GET /zones/{zone_id}`** (`routes.py:564`, `sim_service.py:1595-2064`) | **~14.32 MB** (`29,510` `stationary_lus` = `12.75 MB`, `10k` `sku_breakdown` = `2.26 MB`) | `test_api_routes.py:295, 596-623`: asserts `len(sku_breakdown) == 18` and `total_lus_count == len(stationary_lus)` on `high_throughput_warehouse` (`875` HB pallets, `805` SCP trays) | Add optional `limit`, `offset`, `search`, `lu_type`, `sku_filter`, `sku_limit`, `sku_offset`, `sku_search` query params + `total_skus_count` / `has_more_*` metadata. Default to **uncapped** when `total_lus <= 1000` and `total_skus <= 200` (100% compatible with 8-SKU `140` and 18-SKU `875`!); auto-paginate to `limit=100, sku_limit=100` when exceeding threshold (or when params provided). Push `sku_breakdown` & `stationary_lus` filtering/sorting to SQL/dict-grouped queries instead of full `reconstruct_snapshot_at()`. |
| **`GET /orders/config`** (`routes.py:198`, `sim_service.py:1074-1181`) | **~2.08 MB** (`2,184,068` B for `10k` `available_items`) | `test_api_pio_orders.py:95`, `test_sim_service_pio_config.py:156` expect `available_items` for 8/18-SKU configs | Add `include_catalog: Optional[bool] = None` (default `True` if `<= 200` SKUs, or `False` / Top-50 preview if `> 200` SKUs + `catalog_total_count: int`), AND add `GET /api/simulation/{profile_id}/catalog?q=...&limit=50&offset=0` for server-side searchable SKU picking. |
| **`GET /timeline`** (`routes.py:362`, `recorder.py:1721-1804`) | **~133.65 MB** (`500` × `280,294` B) | `test_api_branching_and_statistics.py:781, 818-827` compares `tl.series == stats_live.series` on `default_warehouse` (8 SKUs) | Add `include_per_item: Optional[bool] = None`. Note `ReplayTimeline.tsx` **never reads** `high_bay_pallets_by_item` or `scp_reserve_cases_by_item`! Default `include_per_item=True` when `catalog_size <= 100`, and `False` when `> 100` (returning ~50 KB for 500 points). |
| **`GET /statistics`** (`routes.py:503`, `sim_service.py:1559-1593`) | **~133.65 MB** | `test_api_branching_and_statistics.py:768-827` checks full parity on 8-SKU `default_warehouse` | Add `skus: Optional[list[str]] = Query(default=None)` & `top_n: Optional[int] = Query(default=None)`. When `catalog_size <= 100` and no filter passed, return full maps; when `> 100`, default to `top_n=20` (non-zero peak SKUs) + optional explicit `skus=` query so specific SKUs can be fetched on demand without 133 MB payloads. |

---

## 5. Frontend Scalability Audit (`warehouse_sim/frontend/src/`)

### 5.1 Bottlenecks & Exact Component Locations

1. **`StatisticsPage.tsx` (`warehouse_sim/frontend/src/pages/StatisticsPage.tsx`) & `StatisticsLineChart.tsx`:**
   - `StatisticsPage.tsx:56-62, 354-368`: `createDefaultSkuFilterState()` sets `hasCustomized: false`, causing `hbSelectedSkus = new Set(hbItemKeys)` and `scpSelectedSkus = new Set(scpItemKeys)` -> **selects all 10,000 SKUs on mount!**
   - `StatisticsPage.tsx:122-130, 409-439`: `buildInventorySeriesConfigs()` allocates **10,001** `StatisticsSeriesConfig` objects per chart (`hbSeriesConfigs`, `scpSeriesConfigs`) even when fewer are selected.
   - `StatisticsLineChart.tsx:137-147, 173-186, 438-453, 524-585`: Loops over all `visibleSeries` × `series` (up to `10,001 × 500 = 5,000,500` iterations), rendering **10,001 `<path>` SVG elements**, **10,001 hover dots**, and **10,001 tooltip rows**.
   - **Vitest constraint:** `StatisticsPage.test.tsx:555-557, 608-613` asserts that small catalogs (`7` HB SKUs, `3` SCP SKUs) auto-select all SKUs and display `hb-sku-filter-sku-SKU-3001` automatically.

2. **`SkuFilterBar.tsx` (`warehouse_sim/frontend/src/components/statistics/SkuFilterBar.tsx:133-168`):**
   - Renders `itemKeys.map(...)` directly -> **10,000 `<button>` DOM nodes** inside `max-h-24 overflow-y-auto` per chart (`20,000` buttons total on `StatisticsPage`).

3. **`ZoneDetailPage.tsx` & `ZoneSpecificViews.tsx` (`warehouse_sim/frontend/src/components/zone-detail/ZoneSpecificViews.tsx`):**
   - `HighBayDetailView` (`ZoneSpecificViews.tsx:209-258`): Renders ALL `detail.sku_breakdown` rows -> **10,000 `<tr>` DOM nodes** with no search or pagination.
   - `PickingReserveDetailView` (`ZoneSpecificViews.tsx:527-581`): Renders ALL `skuEntries` from `detail.metrics.sku_tray_counts` -> up to **2,500–5,000 `<tr>` DOM nodes**.
   - `ZoneLUExplorer` (`ZoneDetailShared.tsx:452-460`) already paginates `lus` (`PAGE_SIZE`), but relies on `detail.stationary_lus` (`29,510` items if uncapped from backend!).
   - `ZoneDetailPage.tsx:51, 69, 134-144`: Derives `skuCount` from `sku_breakdown.length` / `Object.keys(sku_tray_counts).length` — would misreport if backend paginates/caps without passing total SKU count scalars.
   - **Vitest constraint:** `ZoneDetailViews.test.tsx:195-209, 405-411` and `ZoneDetailPage.test.tsx:479, 513-514` expect `sku-row-SKU-*` and `sku-tray-row-SKU-*` to render immediately for small catalogs.

4. **`ExactOrdersEditor.tsx` (`warehouse_sim/frontend/src/components/orders/ExactOrdersEditor.tsx:338-362`), `OrderGeneratorModal.tsx` & `useSimStore.ts`:**
   - `ExactOrdersEditor.tsx:357-361`: Renders native `<select>` with `availableItems.map(...)` -> **10,000 `<option>` elements per order line** (10 lines = 100,000 DOM nodes; also repeated inside `AutoWaveConfigPanel.tsx:906, 1054` for `exactOrders` and `exactWaveQueue`).
   - `ExactOrdersEditor.tsx:56`: Rebuilds `new Set(availableItems.map(...))` on every render.
   - `useSimStore.ts:247, 457, 796`: Eagerly calls `fetchOrdersConfig()` on every profile load, WS state switch, and restart, downloading `2.08 MB` even if the modal is never opened.
   - **Vitest constraint:** `ExactOrdersEditor.test.tsx:93-100` asserts `skuSelect.tagName === 'SELECT'` and `getByRole('option', { name: /SKU-1001/i })` when `availableItems` is small (e.g., 2–18 items).

5. **`WarehouseMap.tsx` & `ZoneCard.tsx`:**
   - `WarehouseMap.tsx` itself is `O(1)` in SKU count when `snapshot.extended_statistics` is present (`WarehouseMap.tsx:422-423`).
   - `ZoneCard.tsx:354` (`activeSkuCount = data.sku_breakdown?.length ?? 0`) and `ZoneCard.tsx:539` (`stockedSkuCount = Object.keys(data.sku_tray_counts || {}).length`) need to read `data.active_sku_count ?? data.sku_breakdown?.length ?? 0` and `data.stocked_sku_count ?? Object.keys(data.sku_tray_counts || {}).length` so truncated WS payloads show accurate totals (`ZoneCard.test.tsx:238, 413` remain green).

### 5.2 Clean, Backward-Compatible UI Patterns

| Component | Pattern for Small Catalogs (`<= 50` SKUs) | Pattern for Large Catalogs (`> 50` / `10,000` SKUs) |
|---|---|---|
| **`StatisticsPage` + `StatisticsLineChart`** | Default `hasCustomized: false` selects all `itemKeys` (100% compatible with `StatisticsPage.test.tsx`). | When `itemKeys.length > 50` and `!hasCustomized`, auto-default selection to **Top 5** (or `[]` + Total line) instead of all `10,000`; build `seriesConfigs` only for `selectedKeys` + `total`; cap `StatisticsLineChart` fallback `yDomain` and tooltip/SVG rendering to `visibleSeries`. |
| **`SkuFilterBar`** | Render all `<= 50` pills directly (`hb-sku-filter-sku-*`). | Add search input (`skuQuery`); always include selected SKUs + first `50` search-filtered pills (ranked or sorted), showing `"Showing 50 of 10,000 SKUs — search to filter"`; keep All/Non-Zero/Top-5/Clear (`All` disabled or capped with warning/confirm if > 50, or caps chart lines to e.g. 25–50). |
| **`ZoneSpecificViews` (`HighBayDetailView`, `PickingReserveDetailView`)** | Render all `<= 50` SKU rows immediately (`sku-row-*`, `sku-tray-row-*`). | Add search box + client/server pagination (`PAGE_SIZE = 50`) to both SKU Breakdown and SKU Tray Distribution tables, plus server-backed pagination/search in `ZoneLUExplorer` when `total_lus_count > stationary_lus.length`. Read `total_skus_count` / `active_sku_count` for summary badges. |
| **`ExactOrdersEditor` + `OrderGeneratorModal` + `useSimStore`** | Keep native `<select>` with `<option>` when `availableItems.length <= 100` (`ExactOrdersEditor.test.tsx:96` passes unchanged!). | When `availableItems.length > 100` (or `catalog_total_count > 100`), switch line SKU selector to a searchable combobox/autocomplete (`<input>` + debounced local filter or `/catalog?q=` query showing top 50 matches) and stop eager `fetchOrdersConfig()` in `useSimStore.ts:247, 457, 796` (fetch lazily when `OrderGeneratorModal` or `OrderTimelinePage` mounts). |

---

## 6. Unknowns & Open Questions for Planning

1. **Exact `TelemetrySample` retention vs historical per-SKU search on `/statistics`:**
   - If `TelemetrySample` stores only Top-50 SKUs in `high_bay_pallets_by_item_json` at 10,000 SKUs (to avoid ~160 KB/row DB growth), historical charts for an arbitrary non-Top-50 SKU (e.g., `SKU-08421`) would either require reconstructing its historical time series from `MovementLog` on `/statistics?skus=SKU-08421` OR storing `zlib`-compressed full maps at coarser intervals (e.g. every `60s` / checkpoint). Planner should choose whether `MovementLog` range-aggregation or periodic compressed `TelemetrySample` is preferred.
2. **Test suite threshold constant:**
   - Using a single well-defined threshold (e.g., `100` SKUs backend / `50` SKUs frontend, and `1000` LUs for `/zones/{zone_id}` auto-pagination) cleanly separates 8-SKU (`default_warehouse`) and 18-SKU (`high_throughput_warehouse`, `875` HB pallets, `805` SCP trays) test expectations from 10,000-SKU scaling behavior, while allowing explicit query parameters (`limit`, `top_n`, `skus`, `include_per_item`) to override defaults at any size.
