---
phase: 2
verified: 2026-11-20T14:55:54Z
status: passed
score: 13/13 must-haves verified
is_re_verification: false
---

# Phase 2 Verification: Service Facade & FastAPI Endpoints for Checkpoints, Branching & Statistics

## Must-Haves

### Truths

| # | Truth | Status | Evidence |
|---|-------|--------|----------|
| 1 | `WarehouseSnapshotPayload` includes `extended_statistics` covering all 5 Phase 2/v7.0 metrics (`high_bay_pallets_total` & `high_bay_pallets_by_item`, `scp_reserve_cases_total` & `scp_reserve_cases_by_item`, `active_repacking_stations`, `active_tpos`, `active_picking_stations`) with safe defaults so existing constructors remain valid. | ✓ VERIFIED | `warehouse_sim/src/simulation/recorder.py` lines 203–212 (`ExtendedSimulationStatistics`), 234–236 (`WarehouseSnapshotPayload.extended_statistics` with `Field(default_factory=ExtendedSimulationStatistics)`), and 1804 (`__all__`); `test_sim_service_recorder.py::test_extended_statistics_defaults_and_backward_compatibility` and `test_backend_schemas.py` passed. |
| 2 | `SCPReserveZoneState` includes `total_cases` and `sku_case_counts` with defaults so zone payloads expose per-item and total SCP Reserve cases without breaking legacy schema tests. | ✓ VERIFIED | `warehouse_sim/src/simulation/recorder.py` lines 188–189 (`total_cases: int = 0`, `sku_case_counts: Dict[str, int] = Field(default_factory=dict)`); `test_sim_service_recorder.py` and `test_backend_schemas.py` passed. |
| 3 | `MovementRecorder.reconstruct_snapshot_at` populates `extended_statistics` and `scp_reserve_zone` case counts consistently in both `LIVE` mode and `REPLAY` mode (matching `TelemetrySample` / `TimelinePoint` values at timestamp `T`) while keeping serialized snapshot frames well below 64 KB. | ✓ VERIFIED | `warehouse_sim/src/simulation/recorder.py` lines 1183–1250 and 1682–1710 (`_collect_extended_telemetry_metrics` in `LIVE`, `latest_sample` in `REPLAY`, and legacy fallback); `test_sim_service_recorder.py::test_snapshot_extended_statistics_live_replay_and_timeline_parity`, `test_replay_snapshot_legacy_empty_sample_fallback`, and `test_api_branching_and_statistics.py::test_websocket_state_switch_genesis_branch_and_historical_checkpoint` (asserting `< 64 * 1024` bytes at high speed) passed. |
| 4 | `StateSummaryDTO` exposes `parent_state_id`, `parent_checkpoint_id`, and `genesis_checkpoint_id`; `CheckpointSummaryDTO` exposes `parent_checkpoint_id`; `WarehouseMetricsSnapshot` exposes all 5 extended statistics with backward-compatible defaults. | ✓ VERIFIED | `warehouse_sim/src/services/sim_service.py` lines 126–128, 141, 188–193, 304–306, 322, and 491–545; `SimulationStatisticsDTO` at lines 196–202; `test_sim_service.py` and `test_sim_service_branching.py::TestExtendedMetricsAndStatisticsQuery` passed. |
| 5 | `SimulationManager.resume_state` rejects internal `is_checkpoint_snapshot=True` states with `StateNotFoundError` and atomically invalidates `_cached_snapshot` during state switches. | ✓ VERIFIED | `warehouse_sim/src/services/sim_service.py` lines 368–386 (`_require_non_snapshot_state`, `_load_non_snapshot_state_and_config`), 607–610 (`create_state`), and 697–714 (`resume_state`); `test_sim_service_branching.py::TestSnapshotStateGuards::test_snapshot_state_rejected_across_service_queries` and `TestNonDestructiveBranchingFromCheckpoint` passed. |
| 6 | `SimulationManager` supports saving manual checkpoints at live or historical `sim_time` (`save_state` / `create_checkpoint`), non-destructive branching from any checkpoint (`branch_from_checkpoint`) or timestamp (`branch_at_time`) with optional activation, and querying combined live/replay extended statistics (`get_extended_statistics`) while preserving the `pause()`-before-`RLock` deadlock invariant. | ✓ VERIFIED | `warehouse_sim/src/services/sim_service.py` lines 627–817 and 1538–1572 (`if ... and self.is_running: self.pause()` strictly precedes `with self._lock:`); `test_sim_service_branching.py` (7/7 tests passed including `test_branch_at_time_paused_non_active_and_running_autopause`). |
| 7 | Pydantic v2 wire schemas in `backend/schemas.py` support profile/state/checkpoint hierarchy lineage (`ProfileWithStatesDTO`, `SavedStateItem`), checkpoint/new-genesis loading (`LoadProfileRequest`), checkpoint creation & branching requests/responses (`CreateCheckpointRequest`, `CheckpointResponse`, `BranchCheckpointRequest`, `BranchAtTimeRequest`, `BranchStateResponse`), and statistics responses (`SimulationStatisticsResponse`, `ExtendedSimulationStatistics`) while keeping all existing `__all__` exports and constructor defaults intact. | ✓ VERIFIED | `warehouse_sim/backend/schemas.py` lines 23, 43–85, 338–417, and 558–609; Python introspection confirmed `RECORDER_EXPORT: True` and `SCHEMAS_EXPORTS: True`; `test_backend_schemas.py` (86 items within the 107-test Phase 2 run) passed. |
| 8 | `RunnerRegistry.list_profiles_with_states` returns `profile_id`, `active_state_id`, saved states with branch lineage/speed/seed, and checkpoints with `parent_checkpoint_id` while excluding internal checkpoint snapshot states. | ✓ VERIFIED | `warehouse_sim/backend/runtime.py` lines 1306–1384 (filters `not s.is_checkpoint_snapshot`, sorts by `(st.created_at, st.state_name)`, maps `parent_state_id`, `parent_checkpoint_id`, `genesis_checkpoint_id`, `speed_multiplier`, `master_seed`, and `_checkpoint_to_summary_dto`); `test_api_branching_and_statistics.py::test_profiles_tree_genesis_creation_and_state_switching` passed. |
| 9 | `ProfileRunner` serializes all state switches/branches under `self.lock`, enforces profile-ownership & non-snapshot validation (raising `StateNotFoundError` / `CheckpointNotFoundError` on cross-profile or snapshot IDs), tracks `last_broadcast_state_id` in `_broadcaster_loop` / `broadcast_snapshot` / websocket connect so paused state switches broadcast cleanly, and resets stale `REPLAY` WS clients on state switch/branch/rewind/restart (while preserving `REPLAY` mode on `save_checkpoint`). | ✓ VERIFIED | `warehouse_sim/backend/runtime.py` lines 98–151, 180–519 and `warehouse_sim/backend/websocket.py` lines 48–52; `test_api_branching_and_statistics.py` and `test_api_websocket.py` passed. |
| 10 | `GET /api/profiles` returns the full hierarchy of warehouse profiles, saved states (with branch lineage, speed, seed), and checkpoints (with `parent_checkpoint_id`), while excluding internal checkpoint snapshot states. | ✓ VERIFIED | `warehouse_sim/backend/routes.py` lines 102–107; `test_api_branching_and_statistics.py::test_profiles_tree_genesis_creation_and_state_switching` passed. |
| 11 | `POST /api/profiles/load` supports creating a brand-new `t=0` genesis state (`create_new` or default, with optional `master_seed`/`new_state_name`), switching to any valid saved state (`state_id`), and non-destructively branching from any checkpoint (`checkpoint_id`), returning `404` on cross-profile or snapshot IDs and `422` on conflicting request parameters. | ✓ VERIFIED | `warehouse_sim/backend/routes.py` lines 110–156, `warehouse_sim/backend/schemas.py` lines 43–63; `test_api_branching_and_statistics.py::test_profiles_tree_genesis_creation_and_state_switching` and `test_non_destructive_branching_all_entry_points` passed. |
| 12 | REST endpoints `POST /api/simulation/{profile_id}/control`, `GET`/`POST /api/simulation/{profile_id}/checkpoints`, `POST /api/simulation/{profile_id}/checkpoints/{checkpoint_id}/branch`, `POST /api/simulation/{profile_id}/states/branch`, `GET /api/simulation/{profile_id}/timeline`, `GET /api/simulation/{profile_id}/state`, and `GET /api/simulation/{profile_id}/statistics` expose live/historical checkpointing, non-destructive branching, and all 5 extended simulation statistics. | ✓ VERIFIED | `warehouse_sim/backend/routes.py` lines 159–195, 326–535, and 561–623; OpenAPI inspection confirmed all 14 `api_router` paths registered; `test_api_branching_and_statistics.py` and `test_api_routes.py` passed. |
| 13 | WebSocket connections broadcast updates when switching or branching into paused states (including `t=0` genesis states) and reset stale `REPLAY` sessions to `LIVE`. | ✓ VERIFIED | `warehouse_sim/backend/runtime.py` lines 103–114, 236–250, 315–317, 376–377, 410–411, 513–516 and `warehouse_sim/backend/websocket.py` lines 48–52; `test_api_branching_and_statistics.py::test_websocket_state_switch_genesis_branch_and_historical_checkpoint` passed. |

### Artifacts

| Path | Exists | Substantive | Wired |
|------|--------|-------------|-------|
| `warehouse_sim/src/simulation/recorder.py` | ✓ | ✓ | ✓ |
| `warehouse_sim/src/services/sim_service.py` | ✓ | ✓ | ✓ |
| `warehouse_sim/backend/schemas.py` | ✓ | ✓ | ✓ |
| `warehouse_sim/backend/runtime.py` | ✓ | ✓ | ✓ |
| `warehouse_sim/backend/websocket.py` | ✓ | ✓ | ✓ |
| `warehouse_sim/backend/routes.py` | ✓ | ✓ | ✓ |
| `warehouse_sim/tests/test_sim_service_recorder.py` | ✓ | ✓ | ✓ |
| `warehouse_sim/tests/test_sim_service_branching.py` | ✓ | ✓ | ✓ |
| `warehouse_sim/tests/test_backend_schemas.py` | ✓ | ✓ | ✓ |
| `warehouse_sim/tests/test_api_branching_and_statistics.py` | ✓ | ✓ | ✓ |

### Key Links

| From | To | Via | Status |
|------|----|-----|--------|
| `warehouse_sim/src/simulation/recorder.py` (`MovementRecorder`) | `TelemetrySample` / `LoadingUnit` / `RepackingStation` / `TransportOrder` | `_collect_extended_telemetry_metrics`, `reconstruct_snapshot_at`, `get_timeline_response` | ✓ WIRED |
| `warehouse_sim/src/services/sim_service.py` (`SimulationManager`) | `SCPEngine` & `UnitOfWork.states` | `save_state`, `create_checkpoint`, `branch_from_checkpoint`, `branch_at_time`, `resume_state`, `get_extended_statistics` | ✓ WIRED |
| `warehouse_sim/backend/runtime.py` (`RunnerRegistry`, `ProfileRunner`) | `SimulationManager` & `backend/schemas.py` | `list_profiles_with_states`, `load_state`, `save_checkpoint`, `branch_from_checkpoint`, `branch_at_time`, `get_statistics`, `execute_control`, `validate_*_belongs_to_profile` | ✓ WIRED |
| `warehouse_sim/backend/routes.py` (`api_router`) | `RunnerRegistry` / `ProfileRunner` / `schemas.py` | `/api/profiles`, `/api/profiles/load`, `/control`, `/checkpoints`, `/checkpoints/{checkpoint_id}/branch`, `/states/branch`, `/statistics`, `/state`, `/timeline`, `/zones/{zone_id}`, `/orders/timeline` | ✓ WIRED |
| `warehouse_sim/backend/websocket.py` (`ws_router`) | `ProfileRunner` | `websocket_simulation_endpoint` (`last_broadcast_state_id`, `ClientSession`, `broadcast_snapshot`) | ✓ WIRED |

## Requirements Coverage

| Requirement Source | Requirement | Status | Supporting Evidence |
|--------------------|-------------|--------|---------------------|
| `.gsd/ROADMAP.md` (Phase 2) & `.gsd/SPEC.md` (v7.0 Goal #3) | Unified profile/state/checkpoint tree (`GET /api/profiles`), brand-new `t=0` genesis creation, state switching, live/historical checkpointing, non-destructive branching, and full per-item/aggregate extended statistics via REST/WebSocket. | ✓ SATISFIED | Truths 1–13 verified across codebase inspection, OpenAPI/export introspection, and 253 passing backend tests. |

## Anti-Patterns Found

- `grep -rnE "TODO|FIXME|XXX|HACK|placeholder|coming soon|NotImplementedError"` across `warehouse_sim/src/simulation/recorder.py`, `warehouse_sim/src/services/sim_service.py`, `warehouse_sim/backend/schemas.py`, `warehouse_sim/backend/runtime.py`, `warehouse_sim/backend/websocket.py`, and `warehouse_sim/backend/routes.py` returned exit code `1` (0 matches).
- ℹ️ Non-blocking warnings observed in pytest runs: `StarletteDeprecationWarning` for `HTTP_422_UNPROCESSABLE_ENTITY` / `httpx` TestClient import and pre-existing `PydanticSerializationUnexpectedValue` when `run_status` is coerced during `RUNNING` model copy. None affect Phase 2 behavior or assertions.

## Empirical Test & Inspection Evidence

1. **Core Phase 2 test suites:**
   - Command: `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_sim_service_recorder.py warehouse_sim/tests/test_sim_service_branching.py warehouse_sim/tests/test_backend_schemas.py warehouse_sim/tests/test_api_branching_and_statistics.py -v`
   - Result: `107 passed, 4 warnings in 40.37s` (exit code `0`)
2. **Phase 1 & existing service/backend/route/websocket/E2E regression suites:**
   - Command: `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_sim_service.py warehouse_sim/tests/test_sim_service_pio_config.py warehouse_sim/tests/test_api_routes.py warehouse_sim/tests/test_api_websocket.py warehouse_sim/tests/test_api_pio_orders.py warehouse_sim/tests/test_recorder.py warehouse_sim/tests/test_branching_checkpoints.py warehouse_sim/tests/test_extended_statistics.py warehouse_sim/tests/test_e2e_digital_twin.py -v`
   - Result: `124 passed, 11 warnings in 136.09s (0:02:16)` (exit code `0`)
3. **Repository & recorder integration regression suites:**
   - Command: `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_state_repository.py warehouse_sim/tests/test_engine_recorder_integration.py warehouse_sim/tests/test_replay_models.py -v`
   - Result: `22 passed in 7.76s` (exit code `0`)
4. **Module exports, FastAPI OpenAPI paths, and WebSocket route verification:**
   - Export check (`recorder.__all__`, `schemas.__all__`, isolated temp-DB `create_app`): `RECORDER_EXPORT: True`, `SCHEMAS_EXPORTS: True`, `OPENAPI_PATHS: 15`
   - OpenAPI path check on `api_router`: `COUNT: 14` (`/api/profiles`, `/api/profiles/load`, `/api/simulation/{profile_id}/checkpoints`, `/api/simulation/{profile_id}/checkpoints/{checkpoint_id}/branch`, `/api/simulation/{profile_id}/control`, `/api/simulation/{profile_id}/entities/{entity_id}`, `/api/simulation/{profile_id}/orders/config`, `/api/simulation/{profile_id}/orders/generate`, `/api/simulation/{profile_id}/orders/timeline`, `/api/simulation/{profile_id}/state`, `/api/simulation/{profile_id}/states/branch`, `/api/simulation/{profile_id}/statistics`, `/api/simulation/{profile_id}/timeline`, `/api/simulation/{profile_id}/zones/{zone_id}`)
   - WebSocket route check on `ws_router`: `[('/ws/simulation/{profile_id}', 'APIWebSocketRoute')]`
5. **Workspace integrity check:**
   - `git status --short`: no source or test files modified during verification (pre-existing WAL/SHM entries `warehouse_sim/src/data/warehouse_sim.db-shm` and `warehouse_sim/src/data/warehouse_sim.db-wal` untouched).

## Human Verification Needed

None required within Phase 2 backend scope (WebSocket streaming, cadence, and REST/DB integration are verified via automated `TestClient` suites; browser UI integration will be verified in Phases 3 and 4).

## Verdict

All 13 must-haves across Plans 2.1–2.4 and all Phase 2 objectives from `.gsd/ROADMAP.md` and `.gsd/SPEC.md` are verified with empirical evidence (`253 passed` across 16 targeted test files, 0 failures, 0 skipped assertions, 0 blockers). Phase 2 **PASSED**.
