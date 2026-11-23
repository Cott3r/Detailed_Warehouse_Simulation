---
phase: 2
plan: 1
wave: 1
depends_on: []
files_modified:
  - warehouse_sim/src/models.py
  - warehouse_sim/src/database.py
  - warehouse_sim/src/simulation/bootstrap.py
  - warehouse_sim/tests/test_scalability_persistence.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "`StateBootstrapper.initialize_state_from_config()` seeds 10,000 SKUs and ~32,010 initial LoadingUnits/MovementLogs using chunked `bulk_insert_mappings` in <5s while producing bit-for-bit identical `uuid5` IDs, `PCG64` RNG state, and SHA-256 `state_digest`."
    - "`StateRepository._copy_child_entities()`, `clone_replay_history()`, and `compute_state_digest()` execute via SQLAlchemy Core column selects and chunked `bulk_insert_mappings` (eliminating Stage 2 `10,000` `session.get(Item)` queries) while preserving `_CHECKPOINT_ID_MAP`, ancestor checkpoint cloning, and exact digest parity."
    - "Composite indexes exist in `models.py` and auto-migrate cleanly onto existing SQLite databases in `DatabaseManager.create_db_and_tables()`."
  artifacts:
    - "warehouse_sim/src/models.py updated with composite SQLite indexes on `PackagingVersion`, `LoadingUnit`, `LoadingUnitItem`, `RepackingOrder`, `PickingOrder`, `TransportOrder`, and `MovementLog`."
    - "warehouse_sim/src/database.py updated with index migrations, optional `statuses` sequence filtering on `OrderRepository`, Core-based `compute_state_digest()`, and chunked Core+`bulk_insert_mappings` cloning."
    - "warehouse_sim/src/simulation/bootstrap.py updated with bulk `Item`/`PackagingVersion`/`LoadingUnit`/`LoadingUnitItem`/`MovementLog` seeding."
    - "warehouse_sim/tests/test_scalability_persistence.py passes 10,000-SKU bootstrap, checkpoint, restore, and branch parity tests."
  key_links:
    - "`StateBootstrapper.initialize_state_from_config()` populates `default_pkv_id` directly on `Item` dict rows before bulk insert, matching `StateRepository._copy_child_entities()` Stage 1."
    - "`DatabaseManager.create_db_and_tables()` creates all new composite indexes idempotently with `CREATE INDEX IF NOT EXISTS`."
---

# Plan 2.1: Bulk SQLite Seeding, Composite Indexes, Core Digest & Checkpointing

## Objective
Eliminate the ~140,000 per-row ORM flushes and full-object ORM hydrations in `StateBootstrapper`, `StateRepository`, and `models.py` so 10,000-SKU state initialization (`57.8s` -> `<5s`), state digest calculation (`1.9s` -> `<0.3s`), checkpointing (`13.4s` -> `<1.5s`), restoring (`12.3s` -> `<1.5s`), and branching (`42.1s` -> `<4s`) execute smoothly with 100% deterministic UUID and SHA-256 digest parity.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/phases/2/RESEARCH.md`
- `warehouse_sim/src/models.py`
- `warehouse_sim/src/database.py`
- `warehouse_sim/src/simulation/bootstrap.py`
- `warehouse_sim/tests/test_simulation_bootstrap.py`
- `warehouse_sim/tests/test_branching_checkpoints.py`

## Tasks

<task type="auto">
  <name>Add composite SQLite indexes, auto-migrations, `statuses` repo filters, and Core `compute_state_digest()`</name>
  <files>
    warehouse_sim/src/models.py
    warehouse_sim/src/database.py
  </files>
  <action>
    Add targeted composite indexes in `models.py`, idempotent index creation in `DatabaseManager.create_db_and_tables()`, optional `statuses` list/sequence filters in `OrderRepository`, and convert `StateRepository.compute_state_digest()` to SQLAlchemy Core column selects without instantiating SQLModel objects.

    Steps:
    1. In `warehouse_sim/src/models.py`, add `__table_args__` composite indexes (preserving all existing constraints and indexes):
       - `PackagingVersion`: `Index("ix_pkv_state_item", "state_id", "item_id")`
       - `LoadingUnit`: `Index("ix_lu_state_area", "state_id", "current_area_type")`, `Index("ix_lu_state_order", "state_id", "allocated_to_order_id")`
       - `LoadingUnitItem`: `Index("ix_lui_state_item", "state_id", "item_id")`
       - `RepackingOrder`: `Index("ix_rpo_state_status", "state_id", "status")`
       - `PickingOrder`: `Index("ix_pio_state_status", "state_id", "status")`
       - `TransportOrder`: `Index("ix_tpo_state_status", "state_id", "status")`
       - `MovementLog`: append `Index("ix_movement_state_corridor_time", "state_id", "corridor_id", "enter_sim_time", "exit_sim_time")` and `Index("ix_movement_state_type_loc", "state_id", "state_type", "location_or_source")` to its existing `__table_args__`.
    2. In `warehouse_sim/src/database.py`:
       - Inside `DatabaseManager.create_db_and_tables()`, after `column_migrations`, iterate over an `index_migrations` list for the 8 new composite indexes and run `CREATE INDEX IF NOT EXISTS {index_name} ON {table_name} ({cols})` whenever the table exists (`PRAGMA table_info({table_name})` non-empty).
       - In `OrderRepository.get_repacking_orders()`, `get_picking_orders()`, and `get_transport_orders()`, add an optional `statuses: Optional[Sequence[OrderStatus]] = None` keyword argument (retaining `status: Optional[OrderStatus] = None`) that emits `.where(Model.status.in_(list(statuses)))` when non-empty, or returns `[]` if an empty sequence is explicitly passed.
       - In `StateRepository.compute_state_digest()`, keep `self.session.flush()` and `state = self.get_by_id(state_id)`, then replace all 13 `select(Model)` full-ORM queries with column-tuple `select(Model.col1, Model.col2, ...)` queries (selecting only the exact fields hashed in `canonical_obj`). Preserve identical `.value` enum formatting, `round(..., 6)` precision, sort keys, and `json.dumps(canonical_obj, sort_keys=True, separators=(",", ":"))` output.

    AVOID: Altering any key name, field rounding, sort key, or `parent_state_id`/`parent_checkpoint_id` exclusion in `compute_state_digest()`, because existing tests require exact cross-version SHA-256 `state_digest` equality. Also avoid touching `warehouse_sim/src/data/warehouse_sim.db*`.
    USE: `select(Model.col1, ...)` tuple projections via `self.session.exec(stmt).all()` so SQLAlchemy still converts UUID/Enum column types cleanly without SQLModel/Pydantic per-row validation overhead.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_simulation_bootstrap.py warehouse_sim/tests/test_branching_checkpoints.py -k "digest" -v
  </verify>
  <done>
    All composite indexes are declared and auto-migrated, `OrderRepository` supports `statuses` filtering, and Core-based `compute_state_digest()` passes all existing digest tests identically.
  </done>
</task>

<task type="auto">
  <name>Convert `StateRepository._copy_child_entities()` and `clone_replay_history()` to Core selects + chunked bulk inserts</name>
  <files>
    warehouse_sim/src/database.py
  </files>
  <action>
    Eliminate row-by-row ORM instantiation and the 10,000 Stage 2 `session.get(Item, ...)` lookups in `StateRepository._copy_child_entities()` and `StateRepository.clone_replay_history()`.

    Steps:
    1. Add a private static/module helper `_bulk_insert_chunked(session: Session, model_cls: type[Any], rows: list[dict[str, Any]], chunk_size: int = 5000) -> None` using `session.bulk_insert_mappings(model_cls, rows[idx : idx + chunk_size])` for non-empty slices.
    2. Rewrite `StateRepository._copy_child_entities()` to query each of the 13 child tables using Core column-tuple `select(...)` queries (preserving exact columns), build `id_map` and `reverse_id_map` identically, and construct plain `dict[str, Any]` mappings across the 4 FK stages:
       - Stage 1 (`StorageArea`, `RepackingStation`, `LoadingAid`, `Item`): set `"default_pkv_id": remap(it.default_pkv_id)` directly on each `Item` dict (`Item.default_pkv_id` has no SQLite FK constraint), then bulk-insert Stage 1 and `self.session.flush()`.
       - Stage 2 (`LoadingUnitCubature`, `PackagingVersion`): copy all persisted columns directly (no `PackagingVersion.__init__` recomputation overhead), bulk-insert Stage 2 and `self.session.flush()` (completely removing the `for it in items: self.session.get(Item, ...)` loop).
       - Stage 3 (`LoadingUnit`, `RepackingOrder`, `PickingOrder`): bulk-insert and `self.session.flush()`.
       - Stage 4 (`LoadingUnitItem`, `PickingOrderLine`, `TransportOrder`, `SimulationEventRecord` skipping `_CHECKPOINT_ID_MAP`, plus writing `_CHECKPOINT_ID_MAP` with `json.dumps(reverse_id_map, separators=(",", ":"))` when `is_checkpoint_snapshot=True`): bulk-insert and `self.session.flush()`.
    3. Rewrite `StateRepository.clone_replay_history()` to fetch `MovementLog` and `TelemetrySample` rows with Core column selects, build `ml_rows` (preserving `cutoff_t == 0.0` `IN_STORAGE` filter, `reopened_exit` interval reopening, and `remap_entity` logic) and `ts_rows`, bulk-insert via `_bulk_insert_chunked`, and run one `self.session.flush()`.

    AVOID: Dropping ancestor checkpoint cloning in `branch_from_checkpoint()` or altering `_CHECKPOINT_ID_MAP` schema/remapping, because `test_branching_checkpoints.py` explicitly verifies ancestor checkpoints and `_CHECKPOINT_ID_MAP` reconciliation.
    USE: `self.session.bulk_insert_mappings(...)` in 5,000-row chunks with explicit Stage 1..4 `flush()` boundaries so `PRAGMA foreign_keys=ON` constraints stay satisfied.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_branching_checkpoints.py -v
  </verify>
  <done>
    All tests in `warehouse_sim/tests/test_branching_checkpoints.py` pass completely with zero behavior regressions and zero Stage 2 `session.get` queries.
  </done>
</task>

<task type="auto">
  <name>Optimize `StateBootstrapper.initialize_state_from_config()` bulk seeding and add 10,000-SKU persistence tests</name>
  <files>
    warehouse_sim/src/simulation/bootstrap.py
    warehouse_sim/tests/test_scalability_persistence.py
  </files>
  <action>
    Replace per-row `save_item`/`save_packaging_version`/`save_loading_unit`/`save_loading_unit_item`/`record_lu_storage_enter` ORM flushes in `StateBootstrapper.initialize_state_from_config()` with deterministic in-memory dict construction + chunked `bulk_insert_mappings`, and create `warehouse_sim/tests/test_scalability_persistence.py`.

    Steps:
    1. In `warehouse_sim/src/simulation/bootstrap.py`:
       - Keep Steps `a`–`h` (`SimulationProfile`, `SimulationState`, `StorageArea`, `LoadingAid`, `LoadingUnitCubature`, `RepackingStation`) unchanged so initial `next_entity_seq` stays exact.
       - Track `seq = state.next_entity_seq` locally using `uuid5(state.id, f"{prefix}:{seq}")` in the exact same loop order:
         - Step `i`: loop `sorted(config.items, key=lambda it: it.item_number)`, allocate `ITM:{seq}`, loop `sorted(item_cfg.packaging_versions, key=lambda v: v.version_code)`, allocate `PKV:{seq}`, resolve `default_pkv_id` in memory, append dicts to `item_rows` (with `default_pkv_id` already set!) and `pkv_rows`, and record compact in-memory metadata per `item_number` for inventory seeding.
         - Step `j` (`HIGH_BAY_RESERVE` then `PICKING_RESERVE`): iterate `sorted(config.items, key=lambda it: it.item_number)` in identical order, calling `rng.random()` ONLY when `default_pkv_cfg.robot_depalletizable is None` (preserving exact RNG parity!), allocate `PAL:{seq}`/`TRY:{seq}` and `LUI:{seq}`, and append dicts to `lu_rows`, `lui_rows`, and `ml_rows` (`MovementLog` with `id=uuid4()`, `profile_id=profile.id`, `state_id=state.id`, `enter_sim_time=0.0`, `exit_sim_time=None`, `state_type=LUStateType.IN_STORAGE`, `is_full_pallet=True` for High Bay pallets / `False` for trays, `order_id=None`, `order_number=None`, `lane_index=None`).
       - Set `state.next_entity_seq = seq`.
       - Bulk-insert in chunks of 5,000 via `uow.session.bulk_insert_mappings` in FK order (`Item`, `PackagingVersion`, `LoadingUnit`, `LoadingUnitItem`, `MovementLog`), call `uow.session.flush()`, and continue Steps `k`–`n` identically.
    2. Create `warehouse_sim/tests/test_scalability_persistence.py` (using isolated `tmp_path` SQLite DBs — never touching `warehouse_sim/src/data/warehouse_sim.db*`):
       - Verify composite index names (`ix_lu_state_area`, `ix_lu_state_order`, `ix_pkv_state_item`, `ix_rpo_state_status`, `ix_pio_state_status`, `ix_tpo_state_status`, `ix_movement_state_corridor_time`) exist via `PRAGMA index_list(...)`.
       - Verify `default_warehouse` bootstrap via bulk seeding produces deterministic `state_digest`, `next_entity_seq`, `rng_state_json`, `Item.default_pkv_id`, and `MovementLog` rows matching `uuid5` expectations.
       - Load `warehouse_sim/config/warehouse_10000_skus.yaml` into a `tmp_path` SQLite DB: assert bootstrap completes in `< 15s`, `10,000` `Item`s, `10,000` `PackagingVersion`s, `29,510` High Bay pallets, initial SCP trays `<= 2500`, `GENESIS` checkpoint created, manual checkpoint (`create_checkpoint`), restore (`restore_checkpoint_into_active`), and branch (`branch_from_checkpoint`) each preserve exact `state_digest`, item counts, and parent isolation cleanly.

    AVOID: Consuming `rng.random()` when `robot_depalletizable` is `True` or `False`, changing iteration sort keys, or calling `recorder.record_lu_storage_enter()` inside the 32k bootstrap loop.
    USE: Exact `uuid5(state.id, f"{prefix}:{seq}")` ID generation and `bulk_insert_mappings` in FK order.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_simulation_bootstrap.py warehouse_sim/tests/test_branching_checkpoints.py warehouse_sim/tests/test_scalability_persistence.py -v
  </verify>
  <done>
    All tests in `test_simulation_bootstrap.py`, `test_branching_checkpoints.py`, and `test_scalability_persistence.py` pass with 0 failures/skips, and 10,000-SKU bootstrap + checkpoint + restore + branch parity is confirmed.
  </done>
</task>

## Must-Haves
- [ ] `StateBootstrapper.initialize_state_from_config()` seeds 10,000 SKUs and ~32,010 LUs/MovementLogs in seconds via chunked `bulk_insert_mappings` with exact deterministic UUIDs, RNG state, and `state_digest`.
- [ ] `StateRepository._copy_child_entities()`, `clone_replay_history()`, and `compute_state_digest()` use Core selects and chunked bulk inserts with 100% digest and checkpoint-lineage parity.
- [ ] Composite SQLite indexes exist in `models.py` and auto-migrate in `DatabaseManager.create_db_and_tables()`.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] Zero regressions in `test_simulation_bootstrap.py` and `test_branching_checkpoints.py`
