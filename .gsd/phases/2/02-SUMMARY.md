---
phase: 2
plan: "02"
status: complete
tasks: 3/3
commits: ["89aeb30", "ee5aff0", "8811f71"]
deviations: 1
---

# Phase 2 Plan 02: Runner Runtime, Deep Entity Inspector, and REST Endpoints Summary

## Objectives Achieved
1. **Profile Runner and Runner Registry (`warehouse_sim/backend/runtime.py`):**
   - Implemented `ProfileRunner` coordinating asynchronous lifecycle controls, speed setting, manual stepping, checkpoints, and rewinding via `asyncio.to_thread` while guaranteeing atomic command execution per runner via `asyncio.Lock`.
   - Built deep entity inspection (`inspect_entity`) supporting UUID and human-readable lookups across Loading Units (barcode), Repacking & Picking Stations (station code), Picking Orders (PIO number), Repacking Orders (RPO number), Transport Orders (TPO number), Storage Areas (name/type/alias), and historical decommissioned LUs (`MovementLog`).
   - Implemented `RunnerRegistry` discovering YAML configs from `warehouse_sim/config`, querying saved states and checkpoints, managing active runners, and ensuring thread-safe teardown.

2. **FastAPI REST Endpoints (`warehouse_sim/backend/routes.py`):**
   - Implemented `api_router` (`prefix="/api"`) with dependency injection `get_registry`.
   - Exposed all 7 REST endpoints per Documentation 06:
     - `GET /api/profiles`: Profile catalog and persisted state metadata.
     - `POST /api/profiles/load`: YAML configuration loader with directory traversal protection.
     - `POST /api/simulation/{profile_id}/control`: Lifecycle, speed, stepping, saving, rewind, and restart actions.
     - `POST /api/simulation/{profile_id}/orders/generate`: Runtime configurable order generator overrides.
     - `GET /api/simulation/{profile_id}/state`: Live snapshot and point-in-time replay reconstruction with sim_time validation (`>= 0.0`).
     - `GET /api/simulation/{profile_id}/timeline`: KPI sparkline time-series and event markers.
     - `GET /api/simulation/{profile_id}/entities/{entity_id}`: Deep entity inspector payload with 404 mapping.
   - Comprehensive HTTP error mappings: `SimulationStateConflictError` -> 409, `ValueError` / `InvalidRewindTargetError` -> 422, `EntityNotFoundError` / `StateNotFoundError` / `CheckpointNotFoundError` -> 404, traversal -> 400.

3. **REST Test Suite (`warehouse_sim/tests/test_api_routes.py`):**
   - Created isolated Starlette `TestClient` test fixture with dedicated SQLite file in `tmp_path`.
   - 9 test cases verified passing (100% pass rate).

## Verification Results
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_api_routes.py`: 9 passed in 5.64s.
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_backend_schemas.py warehouse_sim/tests/test_sim_service_recorder.py warehouse_sim/tests/test_recorder.py`: 47 passed in 4.73s.

## Deviations
- **Field alignment with domain models:** Aligned inspector field access with actual SQLModel schemas (`PackagingVersion.version_code`, `Item.weight_kg_per_case`, `LoadingAid.code`, and `LoadingUnitCubature.name`) and ensured `RunnerRegistry` calls `create_db_and_tables()` when initialized against fresh SQLite databases.
