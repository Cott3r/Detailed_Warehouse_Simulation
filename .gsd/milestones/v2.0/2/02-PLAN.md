---
phase: 2
plan: "02"
wave: 2
depends_on: ["01"]
gap_closure: false
---

# Plan 2.02: Runner Runtime, Deep Entity Inspector, and REST Endpoints

## Objective
Implement `warehouse_sim/backend/runtime.py` (`ProfileRunner`, `RunnerRegistry`, and deep entity inspection for LUs, stations, orders, and zones) and `warehouse_sim/backend/routes.py` providing all 7 REST endpoints per Documentation 06 and 07, verified by a comprehensive Starlette `TestClient` suite with error code mappings (404/409/422).

## Context
Load these files for context:
- .gsd/SPEC.md
- .gsd/ROADMAP.md
- .gsd/phases/2/RESEARCH.md
- warehouse_sim/backend/schemas.py
- warehouse_sim/src/services/sim_service.py
- warehouse_sim/src/database.py
- warehouse_sim/src/models.py
- Documentation/06_Historical_Replay_and_FastAPI_Backend.md
- Documentation/07_React_Frontend_and_Visualization.md

Key Architecture Decisions:
- **Route Key `{profile_id}` = Profile Name:** `{profile_id}` in route paths maps directly to the YAML profile name (e.g., `default_warehouse`). The runner registry looks up active runners by `profile_name`.
- **Async Execution:** All blocking calls to `SimulationManager` are dispatched via `await asyncio.to_thread(...)`. An `asyncio.Lock` per `ProfileRunner` ensures commands are executed atomically without race conditions.
- **Deep Entity Inspection:** Implements `inspect_entity` resolving entities by UUID or human-readable identifier (barcode for `LoadingUnit`, station_code for `RepackingStation`, pio/rpo/tpo number for orders, zone name for `StorageArea`), assembling detailed packaging, cubature, items, and lineage info into `EntityInspectorDetail`.

## Tasks

<task type="auto">
  <name>Implement ProfileRunner, RunnerRegistry, and Entity Inspection</name>
  <files>
    warehouse_sim/backend/runtime.py
  </files>
  <action>
    Create `warehouse_sim/backend/runtime.py`:
    1. Define `EntityNotFoundError(DomainError)`.
    2. Define `ProfileRunner`:
       - Attributes: `profile_name: str`, `manager: SimulationManager`, `lock: asyncio.Lock`, `ws_clients: set[WebSocket]`.
       - Methods:
         - `execute_control(action: str, speed=None, step_seconds=None, checkpoint_name=None, target_sim_time=None) -> WarehouseSnapshotPayload`:
           Dispatches to manager methods (`start`, `pause`, `step`, `set_speed`, `save_state`, `rewind_to_time`, `restart_state`) via `asyncio.to_thread`.
         - `trigger_pio_batch(count=None, avg_items_needed=None, simultaneous_items_picked=None, avg_cases_per_item=None) -> tuple[list[str], WarehouseSnapshotPayload]`:
           Calls `manager.trigger_pio_batch` via `asyncio.to_thread`, extracts `[o.pio_number for o in orders]`, and returns `(pio_numbers, manager.get_snapshot())`.
         - `inspect_entity(entity_id: str, sim_time: Optional[float] = None) -> EntityInspectorDetail`:
           Queries the active state's SQLite DB using `manager.db.unit_of_work()`.
           Resolves entity by checking:
           a. `LoadingUnit` (by UUID or `lu_barcode`): fetches loading aid, cubature, item lines (`LoadingUnitItem` -> `Item`, `PackagingVersion`), allocated order.
           b. `RepackingStation` (by UUID or `station_code`): fetches station details, operator type, processing times, active order ID and current LU barcode.
           c. `PickingOrder` (by UUID or `pio_number`): fetches lines (`PickingOrderLine`), target cubature, start/finish times, required vs picked cases.
           d. `RepackingOrder` (by UUID or `rpo_number`): fetches item, PKV, layers, source LU, target station.
           e. `TransportOrder` (by UUID or `tpo_number`): fetches source/target zone, LU, transit duration, times.
           f. `StorageArea` (by UUID or name): fetches area type, max capacity, unit counts, reserved counts.
           Raises `EntityNotFoundError` if not found in any repository.
    3. Define `RunnerRegistry`:
       - `__init__(db_url: str | Path | None = None, config_dir: Path | None = None)`:
         Resolves default DB path (`warehouse_sim/data/warehouse_sim.db`) and default `config/` directory.
       - `get_runner(profile_id: str) -> Optional[ProfileRunner]`:
         Finds runner by `profile_name` or profile UUID.
       - `get_or_create_runner(profile_name: str, yaml_path: Optional[str] = None) -> ProfileRunner`:
         Initializes `SimulationManager(self.db_url)`, calls `manager.load_config(yaml_path)`.
       - `list_profiles_with_states() -> list[ProfileWithStatesDTO]`:
         Scans `config/*.yaml` files, parses configs, inspects saved `SimulationState` and `SimulationCheckpoint` rows via read manager/UoW, returns `list[ProfileWithStatesDTO]`.
       - `shutdown()`:
         Pauses all running managers and joins threads.

    AVOID: holding database sessions or ORM models across `await` boundaries.
    USE: `asyncio.to_thread` for all blocking `SimulationManager` operations.
  </action>
  <verify>
    warehouse_sim/.venv/bin/python -c "from warehouse_sim.backend.runtime import ProfileRunner, RunnerRegistry; print('RUNTIME_OK')"
  </verify>
  <done>
    `ProfileRunner`, `RunnerRegistry`, and entity inspection methods import cleanly and initialize without error.
  </done>
</task>

<task type="auto">
  <name>Implement REST API Endpoints and Error Handling</name>
  <files>
    warehouse_sim/backend/routes.py
  </files>
  <action>
    Create `warehouse_sim/backend/routes.py` with `api_router = APIRouter(prefix="/api")`:
    1. Dependency injection helper: `get_registry(request: Request) -> RunnerRegistry` reading from `request.app.state.registry`.
    2. Endpoint `GET /api/profiles` -> `list[ProfileWithStatesDTO]`:
       Returns all YAML configs in `config/` along with saved states and checkpoints.
    3. Endpoint `POST /api/profiles/load` -> `WarehouseSnapshotPayload`:
       Takes `LoadProfileRequest`. Guards `yaml_path` against directory traversal (must reside in `config/`).
       Retrieves or creates `ProfileRunner`. If `state_id` is provided, calls `manager.resume_state(state_id)`; otherwise calls `manager.create_state(profile_name, new_state_name)`.
       Returns `manager.get_snapshot()`.
    4. Endpoint `POST /api/simulation/{profile_id}/control` -> `WarehouseSnapshotPayload`:
       Takes `SimulationControlRequest`. Looks up runner by `profile_id` (404 if missing).
       Dispatches action via `runner.execute_control(...)`.
       Maps `SimulationStateConflictError` to HTTP 409, `ValueError` to HTTP 422, `StateNotFoundError` / `CheckpointNotFoundError` to HTTP 404.
    5. Endpoint `POST /api/simulation/{profile_id}/orders/generate` -> `GenerateOrdersResponse`:
       Takes `GenerateOrdersRequest`. Calls `runner.trigger_pio_batch(...)`.
       Returns `GenerateOrdersResponse(generated_count=len(pio_nums), pio_numbers=pio_nums, snapshot=snapshot)`.
    6. Endpoint `GET /api/simulation/{profile_id}/state` -> `WarehouseSnapshotPayload`:
       Query params: `sim_time: Optional[float] = None`, `state_id: Optional[UUID] = None`.
       Clamps `sim_time` to `>= 0.0` (raises 422 if negative).
       If `sim_time` is provided, calls `manager.get_snapshot(state_id=state_id, sim_time=sim_time, mode="REPLAY")`.
       Otherwise returns live cached snapshot `manager.get_snapshot(state_id=state_id, mode="LIVE")`.
    7. Endpoint `GET /api/simulation/{profile_id}/timeline` -> `TimelineResponse`:
       Query params: `state_id: Optional[UUID] = None`, `max_points: int = 500`.
       Calls `manager.get_timeline(state_id=state_id, max_points=max_points)`.
    8. Endpoint `GET /api/simulation/{profile_id}/entities/{entity_id}` -> `EntityInspectorDetail`:
       Query params: `sim_time: Optional[float] = None`.
       Calls `runner.inspect_entity(entity_id=entity_id, sim_time=sim_time)`.
       Maps `EntityNotFoundError` to HTTP 404 (`{"detail": "Entity not found"}`).

    AVOID: duplicating control action validation between routes and runner.
    USE: FastAPI `HTTPException` with informative detail strings.
  </action>
  <verify>
    warehouse_sim/.venv/bin/python -c "from warehouse_sim.backend.routes import api_router; print('ROUTES_OK')"
  </verify>
  <done>
    `api_router` imports cleanly and defines all 7 required REST endpoints with type annotations.
  </done>
</task>

<task type="auto">
  <name>Create Comprehensive REST API Test Suite</name>
  <files>
    warehouse_sim/tests/test_api_routes.py
  </files>
  <action>
    Create `warehouse_sim/tests/test_api_routes.py`:
    1. Setup a test app fixture with a dedicated test SQLite file in `tmp_path` (e.g. `sqlite:///{tmp_path}/test_warehouse.db`) and `TestClient(app)`.
    2. Write test cases for:
       - `test_get_profiles`: asserts 200 and returns profiles list including `default_warehouse`.
       - `test_load_profile`: asserts 200, creates fresh state, returns `WarehouseSnapshotPayload` with status `INITIALIZED`.
       - `test_control_lifecycle`: tests `set_speed`, `step`, `save_state`, and verifies snapshot updates.
       - `test_control_conflict_error`: tests stepping while running raises 409 Conflict.
       - `test_control_invalid_speed`: tests speed outside [0.1, 10000] raises 422 Unprocessable Entity.
       - `test_generate_orders`: generates 5 orders with `avg_items_needed=3.0`, verifies `generated_count=5` and `pio_numbers` in response.
       - `test_get_state_live_and_replay`: verifies live state vs historical reconstructed state at `sim_time=0.0`.
       - `test_get_timeline`: verifies 200 response with `series` and `markers`.
       - `test_inspect_entity`: tests deep lookup for an existing Loading Unit (by barcode), Station (by station_code), and unknown entity (asserts 404).

    AVOID: `pytest-asyncio` event loop complications; use Starlette's synchronous `TestClient`.
    USE: `tmp_path` file-based SQLite database for proper isolation.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_api_routes.py
  </verify>
  <done>
    All REST API tests pass, validating all 7 endpoints, error codes (404, 409, 422), and response schemas.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `GET /api/profiles` and `POST /api/profiles/load` discover configurations and initialize simulation state.
- [ ] `POST /api/simulation/{profile_id}/control` handles lifecycle and speed actions, returning 409 on conflict and 422 on invalid parameters.
- [ ] `POST /api/simulation/{profile_id}/orders/generate` supports runtime parameter overrides and returns generated PIO numbers.
- [ ] `GET /api/simulation/{profile_id}/entities/{entity_id}` resolves LUs, stations, orders, and zones with deep inspector payloads (404 on missing entity).

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in existing simulation tests
