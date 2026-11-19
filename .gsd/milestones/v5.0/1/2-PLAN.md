---
phase: 1
plan: 2
wave: 1
depends_on: []
files_modified:
  - warehouse_sim/src/models.py
  - warehouse_sim/src/database.py
  - warehouse_sim/tests/test_state_repository.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "SimulationState persists live pio_config_json and exact_wave_cursor across SQLite restarts, checkpoints, restores, and genesis resets."
    - "Existing SQLite databases missing pio_config_json or exact_wave_cursor migrate idempotently via ALTER TABLE in DatabaseManager.create_db_and_tables()."
    - "StateRepository.compute_state_digest() deterministically includes canonicalized pio_config_json and exact_wave_cursor so config or queue cursor divergence changes the digest."
  artifacts:
    - "warehouse_sim/src/models.py defines pio_config_json and exact_wave_cursor on SimulationState"
    - "warehouse_sim/src/database.py includes SQLite ALTER TABLE migration, checkpoint clone/restore propagation, and digest inclusion"
    - "warehouse_sim/tests/test_state_repository.py tests migration, clone/restore parity, and digest sensitivity"
  key_links:
    - "StateRepository.clone_state_as_checkpoint and restore_checkpoint_into_active copy pio_config_json and exact_wave_cursor to and from checkpoint snapshot rows"
    - "StateRepository.compute_state_digest canonicalizes state.pio_config_json and includes state.exact_wave_cursor"
---

# Plan 1.2: `SimulationState` Persistence, SQLite Migration & Digest Inclusion

## Objective
Persist live PIO generator configuration (`pio_config_json`) and queued exact-wave progress (`exact_wave_cursor`) on `SimulationState`, add idempotent SQLite `ALTER TABLE` schema migration, propagate both fields across `SimulationCheckpoint` snapshot cloning/restoration, and include both in `StateRepository.compute_state_digest()`.

Purpose: Ensure live modifications to auto-generation settings and exact wave queue progress survive checkpoints, `revert_to_checkpoint`, `rewind_to_time`, `restart_from_genesis`, and database reloads with bit-for-bit digest integrity.
Output: Updated `warehouse_sim/src/models.py`, `warehouse_sim/src/database.py`, and new tests in `warehouse_sim/tests/test_state_repository.py`.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/REQUIREMENTS.md`
- `warehouse_sim/src/models.py`
- `warehouse_sim/src/database.py`
- `warehouse_sim/tests/test_state_repository.py`

## Tasks

<task type="auto">
  <name>Add pio_config_json and exact_wave_cursor to SimulationState, DatabaseManager migration, and StateRepository</name>
  <files>
    warehouse_sim/src/models.py
    warehouse_sim/src/database.py
  </files>
  <action>
    Update `SimulationState` and `DatabaseManager` / `StateRepository` following the exact pattern established for `lane_index` in `database.py`.

    Steps:
    1. In `warehouse_sim/src/models.py`, add two columns to `SimulationState` (right after `rng_state_json`):
       - `pio_config_json: str = Field(default="{}")`
       - `exact_wave_cursor: int = Field(default=0, ge=0)`
    2. In `warehouse_sim/src/database.py`, inside `DatabaseManager.create_db_and_tables()`'s `if self.db_url.startswith("sqlite"):` block:
       - Query `PRAGMA table_info(simulationstate)`.
       - If columns exist and `"pio_config_json"` is missing, execute:
         `ALTER TABLE simulationstate ADD COLUMN pio_config_json TEXT NOT NULL DEFAULT '{}'`
       - If columns exist and `"exact_wave_cursor"` is missing, execute:
         `ALTER TABLE simulationstate ADD COLUMN exact_wave_cursor INTEGER NOT NULL DEFAULT 0`
    3. In `StateRepository.clone_state_as_checkpoint()` (`database.py`):
       - Copy `pio_config_json=source_state.pio_config_json` and `exact_wave_cursor=source_state.exact_wave_cursor` onto `target_state`.
    4. In `StateRepository.restore_checkpoint_into_active()` (`database.py`):
       - Restore `active_state.pio_config_json = snapshot_state.pio_config_json` and `active_state.exact_wave_cursor = snapshot_state.exact_wave_cursor`.
    5. In `StateRepository.compute_state_digest()` (`database.py`):
       - Canonicalize `state.pio_config_json` before hashing by parsing with `json.loads(state.pio_config_json)` when non-empty (falling back to the raw string if invalid JSON) so equivalent JSON payloads with different key order/whitespace produce identical SHA-256 digests.
       - Include `"pio_config": pio_cfg_obj` and `"exact_wave_cursor": state.exact_wave_cursor` inside `canonical_obj`.

    AVOID: Including `pio_config_json` as an unparsed raw string in `canonical_obj` if whitespace/key-ordering could vary between `model_dump_json()` and `json.dumps(..., sort_keys=True)`.
    AVOID: Forgetting `NOT NULL DEFAULT ...` on the `ALTER TABLE` statements, which would break pre-existing SQLite rows on older DB files.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_state_repository.py -v
  </verify>
  <done>
    SimulationState contains pio_config_json and exact_wave_cursor, SQLite migration runs idempotently, checkpoint clone/restore copies both fields, and all existing test_state_repository.py tests pass.
  </done>
</task>

<task type="auto">
  <name>Add StateRepository tests for migration, checkpoint snapshot parity, and digest inclusion</name>
  <files>
    warehouse_sim/tests/test_state_repository.py
  </files>
  <action>
    Add unit tests in `warehouse_sim/tests/test_state_repository.py` modeling the existing `test_transport_order_lane_index_clone_restore_and_digest` pattern plus a legacy SQLite migration test.

    Steps:
    1. Add `test_pio_config_and_cursor_clone_restore_and_digest(db: DatabaseManager)`:
       - Create a `SimulationState` with non-default `pio_config_json` (e.g. `{"auto_mode": "exact_queue", "order_arrival_interval_s": 45.0}`) and `exact_wave_cursor=2`.
       - Compute `digest_before`, create a `MANUAL` checkpoint, verify snapshot state preserves `pio_config_json`, `exact_wave_cursor == 2`, and equal `compute_state_digest()`.
       - Verify canonicalization: formatting the same JSON object with different whitespace/key order on a cloned state yields the exact same digest.
       - Mutate `exact_wave_cursor = 3` and `pio_config_json` on active state; assert digest changes.
       - Call `restore_checkpoint_into_active`; assert `exact_wave_cursor == 2`, `pio_config_json` restored, and digest equals `digest_before`.
    2. Add `test_sqlite_legacy_simulationstate_alter_table_migration(tmp_path)`:
       - Create a raw SQLite DB file via `sqlite3` with a `simulationstate` table omitting `pio_config_json` and `exact_wave_cursor`, insert a legacy row, close connection.
       - Initialize `DatabaseManager(f"sqlite:///{db_path}")` and call `create_db_and_tables()` twice (testing idempotency).
       - Assert `PRAGMA table_info(simulationstate)` includes both new columns and the pre-existing row reads `pio_config_json == "{}"` and `exact_wave_cursor == 0`.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_state_repository.py -v
  </verify>
  <done>
    All tests in test_state_repository.py pass, empirically proving SQLite migration, checkpoint snapshot parity, and digest sensitivity.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `SimulationState` exposes `pio_config_json: str` and `exact_wave_cursor: int`.
- [ ] `DatabaseManager.create_db_and_tables()` migrates legacy `simulationstate` tables idempotently.
- [ ] `StateRepository` clones, restores, and digests both fields deterministically.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in `warehouse_sim/tests/test_state_repository.py`
