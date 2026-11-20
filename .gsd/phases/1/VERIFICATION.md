---
phase: 1
verified: 2026-11-20T14:49:30+01:00
status: passed
score: 10/10 must-haves verified
is_re_verification: false
---

# Phase 1 Verification: Branching Checkpoints & Extended Statistics Persistence Core

**Phase Goal (from `.gsd/ROADMAP.md`):** Extend `SimulationState`, `SimulationCheckpoint`, and `TelemetrySample` schemas and SQLite auto-migrations in `models.py` and `database.py` to store branch lineage (`parent_state_id`, `parent_checkpoint_id`) and the 5 required statistics series (per-item & total High Bay pallets, per-item & total SCP Reserve cases, active repacking stations, active TPOs, active picking stations); update `MovementRecorder`, `StateRepository`, and `SCPEngine` so statistics are recorded accurately across simulation events and historical `MovementLog`/`TelemetrySample` data is cloned when branching from any checkpoint or timestamp `t`.

## Must-Haves

### Truths

| # | Truth | Status | Evidence |
|---|-------|--------|----------|
| 1 | `SimulationState` and `SimulationCheckpoint` persist branch lineage fields (`parent_state_id`, `parent_checkpoint_id`) with backward-compatible `None` defaults and zero circular foreign keys. | ✓ VERIFIED | Verified in `warehouse_sim/src/models.py` (`SimulationState` L129–130, `SimulationCheckpoint` L152); runtime SQLModel metadata probe confirmed `SimulationState FKs: [('simulationprofile', 'profile_id')]`, `SimulationCheckpoint FKs: [('simulationstate', 'active_state_id'), ('simulationstate', 'snapshot_state_id')]`, and indexes `ix_simulationstate_parent_state_id`, `ix_simulationstate_parent_checkpoint_id`, `ix_simulationcheckpoint_parent_checkpoint_id`; `test_models.py` (`6 passed`) and `test_extended_statistics.py` passed. |
| 2 | `TelemetrySample` persists `high_bay_pallets_by_item_json`, `scp_reserve_cases`, `scp_reserve_cases_by_item_json`, `active_repacking_stations`, `active_tpos`, and `active_picking_stations` with backward-compatible defaults and parsed convenience properties. | ✓ VERIFIED | Verified in `warehouse_sim/src/models.py` L509–550 (`_parse_int_map`, `high_bay_pallets_total`, `high_bay_pallets_by_item`, `scp_reserve_cases_total` with legacy `scp_reserve_trays` fallback, `scp_reserve_cases_by_item`); confirmed via runtime instantiation with legacy positional/required fields only and `test_replay_models.py` (`6 passed`) + `test_extended_statistics.py`. |
| 3 | `DatabaseManager.create_db_and_tables()` idempotently auto-migrates existing SQLite databases with all new columns and indexes on `simulationstate`, `simulationcheckpoint`, and `telemetrysample`. | ✓ VERIFIED | Verified in `warehouse_sim/src/database.py` L92–133 (`column_migrations` loop over `transportorder`, `movementlog`, `simulationstate`, `simulationcheckpoint`, `telemetrysample`); `test_extended_statistics.py::test_legacy_sqlite_migration_adds_lineage_and_telemetry_columns` and `test_state_repository.py::test_sqlite_legacy_simulationstate_alter_table_migration` passed. |
| 4 | `MovementRecorder.record_telemetry_sample()` accurately computes and persists all 5 extended statistics (per-item and total High Bay pallets, per-item and total SCP Reserve cases, active repacking stations, active TPOs, active picking stations) and surfaces them in `TimelinePoint` via `get_timeline_response()`. | ✓ VERIFIED | Verified in `warehouse_sim/src/simulation/recorder.py` L222–236 (`TimelinePoint`) and L564–814 (`_collect_extended_telemetry_metrics`, `record_telemetry_sample`), L1652–1667 (`get_timeline_response`); `test_extended_statistics.py::test_recorder_computes_all_five_extended_statistics`, `test_recorder.py` (`14 passed`), and runtime `MovementLog`-only synthetic fallback probe (`Fallback sample: 1 {'SKU-X': 1} 2 {'SKU-X': 2} 1 1 0`) passed. |
| 5 | `StateRepository.create_checkpoint` tracks `parent_checkpoint_id` lineage cleanly without affecting canonical `state_digest`, and `delete_checkpoint` / `restore_checkpoint_into_active` relink child checkpoints without dangling gaps. | ✓ VERIFIED | Verified in `warehouse_sim/src/database.py` L309–330 (`delete_checkpoint`), L962–1010 (`create_checkpoint`), L1073–1086 (`restore_checkpoint_into_active` pruning); `test_branching_checkpoints.py::test_checkpoint_parent_lineage_chain_and_auto_relinking` and `test_extended_statistics.py::test_lineage_and_extended_telemetry_preserve_state_digest_invariance` passed. |
| 6 | `StateRepository._copy_child_entities` remaps entity UUIDs inside `SimulationEventRecord.payload_json` (e.g., `tray_id`, `station_id`) and `compute_state_digest` normalizes those UUIDs to natural keys so branched states execute safely and match parent `state_digest`. | ✓ VERIFIED | Verified in `warehouse_sim/src/database.py` L190–228 (`_remap_payload_json`), L611–623 (`_copy_child_entities`), L1380–1390 & L1575–1616 (`compute_state_digest` excluding lineage fields and normalizing `payload_json` via `entity_natural_map`); `test_branching_checkpoints.py::test_branch_from_checkpoint_clones_entities_history_and_ancestor_checkpoints` passed. |
| 7 | `StateRepository.branch_from_checkpoint` creates a new non-snapshot `SimulationState` linked via `parent_state_id` and `parent_checkpoint_id`, clones child entities, clones `MovementLog` (reopening intervals spanning `T`) and `TelemetrySample` (including extended statistics) up to `checkpoint.sim_time`, and clones ancestor checkpoints so the branch is self-contained without mutating the parent state. | ✓ VERIFIED | Verified in `warehouse_sim/src/database.py` L667–713 (`clone_snapshot_for_checkpoint`), L1123–1223 (`clone_replay_history`), L1225–1339 (`branch_from_checkpoint`); `test_branching_checkpoints.py::test_branch_from_checkpoint_clones_entities_history_and_ancestor_checkpoints`, `test_nested_branch_of_branch_and_branch_from_genesis`, and `test_temp_state_checkpoint_reconciliation_with_decommissioned_lu` passed. |
| 8 | `SCPEngine` records `TelemetrySample` rows (including all 5 extended statistics) at every distinct event timestamp across TPO arrivals, repacking completions, case picks, PIO completions, wave arrivals, and scheduler ticks, plus at checkpoint boundaries. | ✓ VERIFIED | Verified in `warehouse_sim/src/simulation/engine.py` L1088–1117 (`handle_event` recording once per settled timestamp prior to `AUTO_SAVE_CHECKPOINT`), L1343–1344 (`_create_checkpoint_in_uow`); `test_extended_statistics.py::test_engine_records_extended_statistics_across_material_flow_events`, `test_engine_recorder_integration.py` (`6 passed`), and `test_simulation_engine.py` (`16 passed`) passed. |
| 9 | `SCPEngine.create_checkpoint_at_time` saves a named checkpoint at current or any historical timestamp `0 <= T <= clock.sim_time` without mutating or pruning the active parent state or its history. | ✓ VERIFIED | Verified in `warehouse_sim/src/simulation/engine.py` L1357–1533 (`_persist_telemetry_sample_copy`, `create_checkpoint_at_time`) and `warehouse_sim/src/database.py` L715–960 (`prepare_temp_state_from_checkpoint`, `_reconcile_temp_to_active_id_map`, `finalize_temp_state_as_checkpoint`); `test_branching_checkpoints.py::test_engine_create_checkpoint_at_historical_time_preserves_parent_state` and runtime probe with exact-hit `T=60.0` and 28 decommissioned trays passed. |
| 10 | `SCPEngine.branch_from_checkpoint` and `SCPEngine.branch_at_time` create independent branched states that can be executed forward, rewound, or restarted from genesis without affecting parent or sibling branches. | ✓ VERIFIED | Verified in `warehouse_sim/src/simulation/engine.py` L1535–1579 (`branch_from_checkpoint`, `branch_at_time`); `test_branching_checkpoints.py::test_engine_branch_and_diverge_with_independent_history_and_rewind`, `test_engine_branch_unmodified_matches_parent_digest_and_stats`, and runtime parent-deletion survival + digest-parity (`3ef231e85c3f == 3ef231e85c3f`) probe passed. |

### Artifacts

| Path | Exists | Substantive | Wired | Details |
|------|--------|-------------|-------|---------|
| `warehouse_sim/src/models.py` | ✓ | ✓ | ✓ | Lineage fields (`parent_state_id`, `parent_checkpoint_id`) on `SimulationState` & `SimulationCheckpoint`; 6 telemetry fields + `_parse_int_map` & 4 properties on `TelemetrySample`. |
| `warehouse_sim/src/database.py` | ✓ | ✓ | ✓ | Declarative SQLite auto-migrations; `_remap_payload_json`; `create_checkpoint` lineage + `delete_checkpoint` relinking; `clone_snapshot_for_checkpoint`, `prepare_temp_state_from_checkpoint`, `_reconcile_temp_to_active_id_map`, `finalize_temp_state_as_checkpoint`, `clone_replay_history`, `branch_from_checkpoint`; `ReplayRepository.get_telemetry_sample_at`. |
| `warehouse_sim/src/simulation/recorder.py` | ✓ | ✓ | ✓ | `TimelinePoint` extended fields; `_collect_extended_telemetry_metrics`; `record_telemetry_sample` persistence; `get_timeline_response` serialization. |
| `warehouse_sim/src/simulation/engine.py` | ✓ | ✓ | ✓ | Distinct-timestamp `handle_event` telemetry recording; `_create_checkpoint_in_uow` checkpoint telemetry fill; `_persist_telemetry_sample_copy`, `create_checkpoint_at_time`, `branch_from_checkpoint`, `branch_at_time`. |
| `warehouse_sim/tests/test_extended_statistics.py` | ✓ | ✓ | ✓ | 4 substantive tests covering legacy SQLite migration, all 5 extended stats, digest invariance, and live `SCPEngine` material-flow telemetry (0 skips, 0 mocks). |
| `warehouse_sim/tests/test_branching_checkpoints.py` | ✓ | ✓ | ✓ | 7 substantive tests covering checkpoint lineage/relinking, repository branching & payload remapping, nested branches, decommissioned LU reconciliation, historical `create_checkpoint_at_time`, divergent branching/rewinds, and unmodified branch parity (0 skips, 0 mocks). |

### Key Links

| From | To | Via | Status |
|------|----|-----|--------|
| `MovementRecorder.record_telemetry_sample` | `TelemetrySample` extended fields | `_collect_extended_telemetry_metrics` querying `Item`, `LoadingUnit`/`LoadingUnitItem`, `RepackingStation`, `TransportOrder` (with `MovementLog` fallback) | ✓ WIRED |
| `MovementRecorder.get_timeline_response` | `TimelinePoint` extended fields | Reads `TelemetrySample.high_bay_pallets_total`, `high_bay_pallets_by_item`, `scp_reserve_cases_total`, `scp_reserve_cases_by_item`, `active_repacking_stations`, `active_tpos`, `active_picking_stations` | ✓ WIRED |
| `StateRepository.branch_from_checkpoint` | `_copy_child_entities` & `clone_replay_history` | Shared `uuid5(branch_state.id, orig_id)` derivation across `target_id_override_map`, `MovementLog` (`lu_id`/`item_id`/`order_id`), and cloned ancestor checkpoint `_CHECKPOINT_ID_MAP` | ✓ WIRED |
| `SCPEngine.handle_event` | `MovementRecorder.record_telemetry_sample` | Fires once per settled distinct `sim_time` when no non-`AUTO_SAVE_CHECKPOINT` event remains at `event.sim_time` | ✓ WIRED |
| `SCPEngine.create_checkpoint_at_time` | `StateRepository.prepare_temp_state_from_checkpoint` & `finalize_temp_state_as_checkpoint` | Replays isolated `temp_engine` in separate UoW lifecycle, copies missing `TelemetrySample`, reconciles `_CHECKPOINT_ID_MAP` (including decommissioned LUs via `MovementLog`) | ✓ WIRED |
| `SCPEngine.branch_from_checkpoint` & `branch_at_time` | `StateRepository.branch_from_checkpoint` | Reuses exact-match checkpoint or calls `create_checkpoint_at_time`, then branches cleanly into self-contained `SimulationState` | ✓ WIRED |

## Empirical Test & Verification Commands

1. **Phase 1 & Direct Engine/Recorder/Repository Regression Suites:**
   - Command: `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_extended_statistics.py warehouse_sim/tests/test_branching_checkpoints.py warehouse_sim/tests/test_models.py warehouse_sim/tests/test_replay_models.py warehouse_sim/tests/test_state_repository.py warehouse_sim/tests/test_recorder.py warehouse_sim/tests/test_engine_recorder_integration.py warehouse_sim/tests/test_engine_rewind_determinism.py warehouse_sim/tests/test_simulation_engine.py -v`
   - Result: **82 passed in 38.75s** (`0 failed`, `0 skipped`).

2. **Bootstrap, Corridor Lanes, E2E Determinism, Backend Schemas & Service-Recorder Integration Suites:**
   - Command: `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_simulation_bootstrap.py warehouse_sim/tests/test_corridor_lanes.py warehouse_sim/tests/test_e2e_determinism.py warehouse_sim/tests/test_backend_schemas.py warehouse_sim/tests/test_sim_service_recorder.py -v`
   - Result: **104 passed in 794.10s (0:13:14)** (`0 failed`, `0 skipped`).

3. **Additional Empirical Edge-Case Probes (`warehouse_sim/.venv/bin/python -c` on temp/in-memory SQLite):**
   - Verified `SimulationState` & `SimulationCheckpoint` table FKs and index names (`ALL_CHECKS_PASSED`), `TelemetrySample` legacy fallback, and `MovementRecorder` synthetic `MovementLog`-only fallback path.
   - Verified `SCPEngine.create_checkpoint_at_time` exact-hit telemetry backfill (`T=60.0`), historical checkpointing & branching across 28 decommissioned tray `MovementLog`s, `compute_state_digest` parity at `300.0s` (`3ef231e85c3f == 3ef231e85c3f`), and non-FK parent state deletion survival (`PROBE_PASSED`).

## Anti-Patterns Found

- Scanned `warehouse_sim/src/models.py`, `warehouse_sim/src/database.py`, `warehouse_sim/src/simulation/recorder.py`, and `warehouse_sim/src/simulation/engine.py` for `TODO|FIXME|XXX|HACK|PLACEHOLDER|placeholder|NotImplementedError`: **0 matches**.
- Scanned `warehouse_sim/tests/test_extended_statistics.py` and `warehouse_sim/tests/test_branching_checkpoints.py` for `skip|xfail|MagicMock|monkeypatch|patch(`: **0 matches**.
- Verified `git status -s` shows zero unintended edits to source files or `warehouse_sim/src/data/warehouse_sim.db*`.

## Human Verification Needed

None for Phase 1 persistence and simulation core (UI/API layers are scoped to Phases 2–4).

## Gaps

None.

## Verdict

**PASSED (`10/10` must-haves verified).** Phase 1 meets every goal and requirement in `.gsd/ROADMAP.md`, `.gsd/SPEC.md`, and Plans `01`–`03` with full empirical proof and zero regressions across 186 executed pytest cases.
