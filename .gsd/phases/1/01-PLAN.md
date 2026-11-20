---
phase: 1
plan: 1
wave: 1
depends_on: []
files_modified:
  - warehouse_sim/src/models.py
  - warehouse_sim/src/database.py
  - warehouse_sim/src/simulation/recorder.py
  - warehouse_sim/tests/test_extended_statistics.py
autonomous: true
gap_closure: false
must_haves:
  truths:
    - "SimulationState and SimulationCheckpoint persist branch lineage fields (parent_state_id, parent_checkpoint_id) with backward-compatible None defaults."
    - "TelemetrySample persists high_bay_pallets_by_item_json, scp_reserve_cases, scp_reserve_cases_by_item_json, active_repacking_stations, active_tpos, and active_picking_stations with backward-compatible defaults and parsed convenience properties."
    - "DatabaseManager.create_db_and_tables() idempotently auto-migrates existing SQLite databases with all new columns and indexes on simulationstate, simulationcheckpoint, and telemetrysample."
    - "MovementRecorder.record_telemetry_sample() accurately computes and persists all 5 extended statistics (per-item and total High Bay pallets, per-item and total SCP Reserve cases, active repacking stations, active TPOs, active picking stations) and surfaces them in TimelinePoint via get_timeline_response()."
  artifacts:
    - "warehouse_sim/src/models.py defines lineage fields on SimulationState/SimulationCheckpoint and extended statistics fields/properties on TelemetrySample."
    - "warehouse_sim/src/database.py upgrades legacy SQLite tables via PRAGMA table_info auto-migrations."
    - "warehouse_sim/src/simulation/recorder.py populates extended statistics on TelemetrySample and TimelinePoint."
    - "warehouse_sim/tests/test_extended_statistics.py verifies schema defaults, SQLite migrations, statistics calculation, and timeline response mapping."
  key_links:
    - "MovementRecorder.record_telemetry_sample writes all 6 new TelemetrySample fields from state-scoped LoadingUnit/LoadingUnitItem, RepackingStation, and TransportOrder queries (with MovementLog fallbacks)."
    - "MovementRecorder.get_timeline_response reads TelemetrySample properties and populates TimelinePoint extended fields."
---

# Plan 1.1: Lineage & Telemetry Schemas, SQLite Auto-Migrations & Statistics Recording

## Objective
Extend the SQLModel domain schemas (`SimulationState`, `SimulationCheckpoint`, `TelemetrySample`), add idempotent SQLite `PRAGMA table_info` auto-migrations, and upgrade `MovementRecorder` so all 5 required time-series statistics (per-item & total High Bay pallets, per-item & total SCP Reserve cases, active repacking stations, active TPOs, and active picking stations) are computed, persisted, and exposed on `TimelinePoint`.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/ROADMAP.md`
- `.gsd/phases/1/RESEARCH.md`
- `warehouse_sim/src/models.py`
- `warehouse_sim/src/database.py`
- `warehouse_sim/src/simulation/recorder.py`

## Tasks

<task type="auto">
  <name>Extend SimulationState, SimulationCheckpoint, and TelemetrySample schemas and SQLite auto-migrations</name>
  <files>
    warehouse_sim/src/models.py
    warehouse_sim/src/database.py
  </files>
  <action>
    Extend the persistence models for branch lineage and time-series statistics, and register idempotent SQLite column/index migrations.

    Steps:
    1. In `warehouse_sim/src/models.py`:
       - Import `json` at the top of the file.
       - On `SimulationState`: add unconstrained optional lineage columns:
         `parent_state_id: Optional[UUID] = Field(default=None, index=True)`
         `parent_checkpoint_id: Optional[UUID] = Field(default=None, index=True)`
       - On `SimulationCheckpoint`: add unconstrained optional lineage column:
         `parent_checkpoint_id: Optional[UUID] = Field(default=None, index=True)`
       - On `TelemetrySample`: append 6 columns with backward-compatible defaults after the existing corridor flow fields:
         `high_bay_pallets_by_item_json: str = Field(default="{}")`
         `scp_reserve_cases: int = Field(default=0)`
         `scp_reserve_cases_by_item_json: str = Field(default="{}")`
         `active_repacking_stations: int = Field(default=0)`
         `active_tpos: int = Field(default=0)`
         `active_picking_stations: int = Field(default=0)`
       - Add a shared private JSON-dict-of-ints parser helper and convenience `@property` accessors on `TelemetrySample`:
         `high_bay_pallets_total -> int` (`return self.high_bay_pallets`)
         `high_bay_pallets_by_item -> dict[str, int]`
         `scp_reserve_cases_total -> int` (returns `self.scp_reserve_cases` if `self.scp_reserve_cases` is non-zero or `self.scp_reserve_cases_by_item_json not in ("", "{}")`, else falls back to `self.scp_reserve_trays` for legacy rows)
         `scp_reserve_cases_by_item -> dict[str, int]`
    2. In `warehouse_sim/src/database.py` inside `DatabaseManager.create_db_and_tables()`:
       - Refactor the `PRAGMA table_info(...)` SQLite auto-migration block to use a declarative mapping of `{table_name: [(column_name, column_sql_def, optional_index_name), ...]}` covering:
         - `transportorder` and `movementlog`: `("lane_index", "INTEGER", None)`
         - `simulationstate`: `pio_config_json TEXT NOT NULL DEFAULT '{}'`, `exact_wave_cursor INTEGER NOT NULL DEFAULT 0`, `parent_state_id CHAR(32)` (with `CREATE INDEX IF NOT EXISTS ix_simulationstate_parent_state_id ON simulationstate (parent_state_id)`), `parent_checkpoint_id CHAR(32)` (with `ix_simulationstate_parent_checkpoint_id`)
         - `simulationcheckpoint`: `parent_checkpoint_id CHAR(32)` (with `ix_simulationcheckpoint_parent_checkpoint_id`)
         - `telemetrysample`: `high_bay_pallets_by_item_json TEXT NOT NULL DEFAULT '{}'`, `scp_reserve_cases INTEGER NOT NULL DEFAULT 0`, `scp_reserve_cases_by_item_json TEXT NOT NULL DEFAULT '{}'`, `active_repacking_stations INTEGER NOT NULL DEFAULT 0`, `active_tpos INTEGER NOT NULL DEFAULT 0`, `active_picking_stations INTEGER NOT NULL DEFAULT 0`.

    AVOID: Adding `foreign_key=...` constraints on `parent_state_id` or `parent_checkpoint_id` because circular or cascading FKs between `simulationstate` and `simulationcheckpoint` break pruning and sibling branch independence (follow `genesis_checkpoint_id` pattern).
    AVOID: Changing existing positional/required fields on `TelemetrySample`, `SimulationState`, or `SimulationCheckpoint` because existing tests instantiate them without the new fields.
    USE: A single table-to-columns mapping loop in `create_db_and_tables()` and a shared JSON parser helper on `TelemetrySample` to avoid duplicated logic.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_models.py warehouse_sim/tests/test_replay_models.py warehouse_sim/tests/test_state_repository.py -q
  </verify>
  <done>
    All existing model, replay schema, and repository tests pass with zero regressions, and SQLModel metadata plus SQLite auto-migrations include all new lineage and telemetry columns.
  </done>
</task>

<task type="auto">
  <name>Compute, persist, and surface extended statistics in MovementRecorder and TimelinePoint</name>
  <files>
    warehouse_sim/src/simulation/recorder.py
  </files>
  <action>
    Update `MovementRecorder` and `TimelinePoint` so every recorded `TelemetrySample` and returned `TimelineResponse` carries accurate per-item and aggregate statistics.

    Steps:
    1. In `warehouse_sim/src/simulation/recorder.py`, extend `TimelinePoint` with backward-compatible defaults:
       - `high_bay_pallets_total: int = 0`
       - `high_bay_pallets_by_item: Dict[str, int] = Field(default_factory=dict)`
       - `scp_reserve_cases_total: int = 0`
       - `scp_reserve_cases_by_item: Dict[str, int] = Field(default_factory=dict)`
       - `active_repacking_stations: int = 0`
       - `active_tpos: int = 0`
       - `active_picking_stations: int = 0`
    2. Extract a clean helper on `MovementRecorder` (e.g. `_collect_extended_telemetry_metrics(self, uow, state, sim_time, hb_area, pr_trays) -> dict`) used by `record_telemetry_sample`:
       - Query `Item` for `state.id` ordered by `Item.item_number`. Initialize `hb_pallets_by_item = {it.item_number: 0 for it in catalog_items}` and `scp_cases_by_item = {it.item_number: 0 for it in catalog_items}` so every catalog SKU always appears in both maps (even when 0). Build `item_id_to_number = {it.id: it.item_number for it in catalog_items}`.
       - Query `LoadingUnit` joined with `LoadingUnitItem` for `LoadingUnit.state_id == state.id` and `LoadingUnit.current_area_type.in_([StorageAreaType.HIGH_BAY_RESERVE, StorageAreaType.PICKING_RESERVE])`.
       - For `HIGH_BAY_RESERVE`: track distinct `(lu_id, item_number)` pairs to increment `hb_pallets_by_item[item_number] += 1`.
       - For `PICKING_RESERVE`: accumulate `scp_cases_by_item[item_number] += int(case_quantity)`.
       - Query `RepackingStation` for `state.id`. If stations exist:
         `active_repacking_stations = sum(1 for st in stations if st.station_type == StationType.REPACKING and (st.is_busy or st.active_order_id is not None))`
         `active_picking_stations = sum(1 for st in stations if st.station_type == StationType.PICKING and (st.is_busy or st.active_order_id is not None))`
       - Query `TransportOrder` for `state.id`. If `tpos` exist:
         `active_tpos = sum(1 for tpo in tpos if tpo.status == OrderStatus.IN_PROGRESS)`
       - Synthetic `MovementLog`-only fallbacks (when live entity rows are absent in unit tests): lazily call `self.get_active_movement_logs(uow, state.id, sim_time)` only if needed:
         - If no `HIGH_BAY_RESERVE` `LoadingUnitItem` rows were found, populate `hb_pallets_by_item` from active `IN_STORAGE` `MovementLog`s at `HIGH_BAY_RESERVE` (distinct `lu_id` per `item_number`).
         - If no `PICKING_RESERVE` `LoadingUnitItem` rows were found, sum `ml.quantity_cases` per `item_number` from active `IN_STORAGE` `MovementLog`s at `PICKING_RESERVE`.
         - If `not stations`, count distinct `location_or_source` among active `AT_STATION` `MovementLog`s matching repacking (`RS-`/`REP-`) vs picking (`PS-`/`PICK-`).
         - If `not tpos`, count active `IN_TRANSIT` `MovementLog`s.
       - Compute `hb_pallets_sum_lu = sum(hb_pallets_by_item.values())`: if `HIGH_BAY_RESERVE` `LoadingUnitItem` rows existed or `hb_area is None`, set `hb_pallets = hb_pallets_sum_lu`; otherwise preserve `hb_area.current_units_count`.
       - Compute `scp_cases_sum = sum(scp_cases_by_item.values())`: if `PICKING_RESERVE` `LoadingUnitItem` rows existed or `scp_cases_sum > 0`, set `scp_reserve_cases = scp_cases_sum`; otherwise fall back to `pr_trays`.
       - Persist all 6 new columns in both the update and insert paths of `record_telemetry_sample` (using `json.dumps(..., sort_keys=True)` for the two JSON maps).
    3. Update `MovementRecorder.get_timeline_response()` to map all 7 new fields onto each `TimelinePoint` using `TelemetrySample` properties (`s.high_bay_pallets_total`, `s.high_bay_pallets_by_item`, `s.scp_reserve_cases_total`, `s.scp_reserve_cases_by_item`, `s.active_repacking_stations`, `s.active_tpos`, `s.active_picking_stations`).

    AVOID: Counting queued outbound trays at an idle repacking station (`AT_STATION` `MovementLog` while `station.is_busy == False` and `station.active_order_id is None`) as an active station; only fall back to `AT_STATION` `MovementLog`s when no `RepackingStation` rows exist for `state.id`.
    AVOID: Excluding zero-count catalog SKUs from `high_bay_pallets_by_item` or `scp_reserve_cases_by_item`; every catalog SKU must remain present with count `0` for consistent multi-series charting.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_recorder.py -q
  </verify>
  <done>
    `test_recorder.py` passes with zero regressions, and `record_telemetry_sample` + `get_timeline_response` persist and return all 5 extended statistics.
  </done>
</task>

<task type="auto">
  <name>Create unit tests for extended statistics persistence, SQLite auto-migrations, and timeline serialization</name>
  <files>
    warehouse_sim/tests/test_extended_statistics.py
  </files>
  <action>
    Create `warehouse_sim/tests/test_extended_statistics.py` to test schema defaults, SQLite `ALTER TABLE` upgrades, digest invariance, and all 5 extended statistics recorded via `MovementRecorder`.

    Steps:
    1. Add `test_legacy_sqlite_migration_adds_lineage_and_telemetry_columns(tmp_path)`:
       - Manually create a SQLite DB with legacy `simulationprofile`, `simulationstate` (without `parent_state_id`/`parent_checkpoint_id`/`pio_config_json`/`exact_wave_cursor`), `simulationcheckpoint` (without `parent_checkpoint_id`), and `telemetrysample` (without the 6 new statistics columns), insert legacy rows, and call `DatabaseManager.create_db_and_tables()` twice (idempotency).
       - Verify `PRAGMA table_info(...)` shows all new columns and `CREATE INDEX` indexes exist, and verify legacy rows read back cleanly with expected defaults (`parent_state_id is None`, `scp_reserve_cases_total == legacy scp_reserve_trays`, empty maps, zeros for station/TPO counts).
    2. Add `test_recorder_computes_all_five_extended_statistics(tmp_path)`:
       - Seed a state with 2 SKUs (`SKU-A`, `SKU-B`), pallets in `HIGH_BAY_RESERVE` (only `SKU-A` present so `SKU-B` tests `0` presence), trays in `PICKING_RESERVE`, 1 busy repacking station + 1 idle repacking station, 1 busy picking station, and 2 `IN_PROGRESS` TPOs + 1 `WAITING_FOR_TRANSPORT` TPO + 1 `COMPLETED` TPO.
       - Call `MovementRecorder().record_telemetry_sample(uow, state, 25.0)` and verify `TelemetrySample` and `get_timeline_response()`:
         - `high_bay_pallets_total` equals High Bay pallets count and `high_bay_pallets_by_item == {"SKU-A": ..., "SKU-B": 0}`.
         - `scp_reserve_cases_total` equals Reserve cases sum and `scp_reserve_cases_by_item` matches exact cases per SKU.
         - `active_repacking_stations == 1`, `active_picking_stations == 1`, `active_tpos == 2` (excludes `WAITING_FOR_TRANSPORT` and `COMPLETED`).
    3. Add `test_lineage_and_extended_telemetry_preserve_state_digest_invariance(tmp_path)`:
       - Verify modifying `parent_state_id`/`parent_checkpoint_id` on `SimulationState` and inserting extended `TelemetrySample` rows leaves `compute_state_digest()` strictly unchanged.

    AVOID: Duplicating or weakening existing tests in `test_replay_models.py` or `test_recorder.py` to accommodate the new fields; keep all existing tests intact so backward compatibility is proven empirically.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_extended_statistics.py warehouse_sim/tests/test_models.py warehouse_sim/tests/test_replay_models.py warehouse_sim/tests/test_recorder.py -q
  </verify>
  <done>
    All tests in `test_extended_statistics.py`, `test_models.py`, `test_replay_models.py`, and `test_recorder.py` pass cleanly.
  </done>
</task>

</tasks>

## Must-Haves
After all tasks complete, verify:
- [ ] `SimulationState` and `SimulationCheckpoint` expose `parent_state_id` / `parent_checkpoint_id` with `None` defaults and zero circular FKs.
- [ ] `TelemetrySample` persists all 6 extended statistics fields and exposes `high_bay_pallets_total`, `high_bay_pallets_by_item`, `scp_reserve_cases_total`, and `scp_reserve_cases_by_item`.
- [ ] Existing SQLite databases auto-migrate idempotently via `DatabaseManager.create_db_and_tables()`.
- [ ] `MovementRecorder.record_telemetry_sample()` and `get_timeline_response()` populate all 5 statistics accurately while remaining backward-compatible with legacy tests.

## Success Criteria
- [ ] All tasks verified passing via targeted `pytest` runs.
- [ ] Must-haves confirmed.
- [ ] Zero regressions in `test_models.py`, `test_replay_models.py`, `test_state_repository.py`, and `test_recorder.py`.
