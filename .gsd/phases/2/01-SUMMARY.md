---
phase: 2
plan: 1
completed_at: 2026-11-23T16:53:55+01:00
duration_minutes: 9
---

# Summary: Plan 2.1 — Bulk SQLite Seeding, Composite Indexes, Core Digest & Checkpointing

## Results
- 3/3 tasks completed atomically (`68c3985`, `4cb36a2`, `759664a`)
- All verifications passed (`19/19` combined across `test_simulation_bootstrap.py`, `test_branching_checkpoints.py`, and `test_scalability_persistence.py`, plus `26/26` in `test_state_repository.py` + `test_simulation_engine.py`)
- Measured 10,000-SKU (`warehouse_10000_skus.yaml`) timings in isolated temp SQLite DB:
  - Bootstrap (including `GENESIS` checkpoint): `5.698 s` (`next_entity_seq = 84049`, `29,510` High Bay pallets, `2,500` SCP reserve trays)
  - `create_checkpoint`: `3.113 s`
  - `restore_checkpoint_into_active`: `2.983 s`
  - `branch_from_checkpoint` (with 2 ancestor checkpoints): `9.607 s` (exact digest match verified)

## Tasks Completed
| Task | Description | Commit | Status |
|------|-------------|--------|--------|
| 1 | Add composite SQLite indexes, auto-migrations, `statuses` repo filters, and Core `compute_state_digest()` | `68c3985` | ✅ |
| 2 | Convert `StateRepository._copy_child_entities()` and `clone_replay_history()` to Core selects + chunked bulk inserts | `4cb36a2` | ✅ |
| 3 | Optimize `StateBootstrapper.initialize_state_from_config()` bulk seeding and add 10,000-SKU persistence tests | `759664a` | ✅ |

## Deviations Applied
None — executed as planned. (All 9 composite indexes explicitly enumerated in Task 1 Step 1 were declared in `models.py` and added to `index_migrations` in `DatabaseManager.create_db_and_tables()`. Because this worktree does not duplicate the gitignored `.venv`, pytest runs used the main repository venv Python with `PYTHONPATH=.` pointing at the worktree.)

## Files Changed
- `warehouse_sim/src/models.py` — Added composite SQLite indexes on `PackagingVersion` (`ix_pkv_state_item`), `LoadingUnit` (`ix_lu_state_area`, `ix_lu_state_order`), `LoadingUnitItem` (`ix_lui_state_item`), `RepackingOrder` (`ix_rpo_state_status`), `PickingOrder` (`ix_pio_state_status`), `TransportOrder` (`ix_tpo_state_status`), and `MovementLog` (`ix_movement_state_corridor_time`, `ix_movement_state_type_loc`).
- `warehouse_sim/src/database.py` — Added idempotent `index_migrations` in `DatabaseManager.create_db_and_tables()`, shared `_bulk_insert_chunked()` helper (5,000-row chunks), optional `statuses` sequence filtering in `OrderRepository`, Core column-tuple `select(...)` rewrite of `StateRepository.compute_state_digest()`, and Core selects + `_bulk_insert_chunked()` rewrites for `StateRepository._copy_child_entities()` (setting `Item.default_pkv_id` directly in Stage 1 and compact `_CHECKPOINT_ID_MAP` JSON) and `StateRepository.clone_replay_history()`.
- `warehouse_sim/src/simulation/bootstrap.py` — Replaced per-row `save_item`/`save_packaging_version`/`save_loading_unit`/`save_loading_unit_item`/`record_lu_storage_enter` ORM flushes in `StateBootstrapper.initialize_state_from_config()` with local `seq` `uuid5` allocation, exact RNG consumption order, and chunked `_bulk_insert_chunked` seeding across `Item`, `PackagingVersion`, `LoadingUnit`, `LoadingUnitItem`, and `MovementLog`.
- `warehouse_sim/tests/test_scalability_persistence.py` — Created 4 isolated `tmp_path` persistence & scalability tests verifying fresh and legacy SQLite composite index auto-migration, `OrderRepository.statuses` filtering, golden `default_warehouse` bulk seeding parity (`state_digest`, `next_entity_seq`, `PCG64` RNG state, `default_pkv_id`, `uuid5` IDs, `MovementLog`), and 10,000-SKU bootstrap (`<15s`), `GENESIS`/manual checkpointing, restore, and isolated branching parity.

## Verification
- `PYTHONPATH=. /home/astegger/Documents/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/.venv/bin/python -m pytest warehouse_sim/tests/test_simulation_bootstrap.py warehouse_sim/tests/test_branching_checkpoints.py -k "digest" -v` -> `1 passed, 14 deselected in 1.68s`
- `PYTHONPATH=. /home/astegger/Documents/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/.venv/bin/python -m pytest warehouse_sim/tests/test_simulation_bootstrap.py warehouse_sim/tests/test_branching_checkpoints.py -v` -> `15 passed in 9.52s`
- `PYTHONPATH=. /home/astegger/Documents/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/.venv/bin/python -m pytest warehouse_sim/tests/test_branching_checkpoints.py -v` -> `7 passed in 3.89s`
- `PYTHONPATH=. /home/astegger/Documents/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/.venv/bin/python -m pytest warehouse_sim/tests/test_simulation_bootstrap.py warehouse_sim/tests/test_branching_checkpoints.py warehouse_sim/tests/test_scalability_persistence.py -v` -> `19 passed in 34.41s`
- `PYTHONPATH=. /home/astegger/Documents/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/.venv/bin/python -m pytest warehouse_sim/tests/test_state_repository.py warehouse_sim/tests/test_simulation_engine.py -v` -> `26 passed in 3.83s`

## Deferred
- None.
