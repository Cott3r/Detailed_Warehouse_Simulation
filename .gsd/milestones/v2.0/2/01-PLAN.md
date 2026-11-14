---
phase: 2
plan: "01"
wave: 1
depends_on: []
gap_closure: false
---

# Plan 2.01: Dependencies, Core Backend Schemas, and Engine Cadence / Error Fixes

## Objective
Establish the prerequisite web and async runtime dependencies (`fastapi`, `uvicorn`, `websockets`, `httpx`), tune the `SimulationManager` background run-loop cadence to ~30 Hz (33.3 ms wall-clock) with reliable exception surfacing, and define all Pydantic wire models in `warehouse_sim/backend/schemas.py` including the unified `EntityInspectorDetail` schema.

## Context
Load these files for context:
- .gsd/SPEC.md
- .gsd/ROADMAP.md
- .gsd/phases/2/RESEARCH.md
- warehouse_sim/requirements.txt
- warehouse_sim/src/services/sim_service.py
- warehouse_sim/src/simulation/recorder.py
- Documentation/06_Historical_Replay_and_FastAPI_Backend.md
- Documentation/07_React_Frontend_and_Visualization.md

Key Architecture Decisions:
- **Route Key Convention:** Route parameter `{profile_id}` maps to the YAML profile name (e.g. `default_warehouse` or `high_throughput_warehouse`), matching the documentation and front-end expectations.
- **Cadence Invariant:** The `_run_loop` wall-clock slice is adjusted to ~33.3 ms (30 Hz) so cached snapshots refresh at 20–30 Hz without blocking the main event loop.
- **Error Surfacing:** Any background exception in `_run_loop` must be recorded in `manager.last_error` and transition state away from `RUNNING` so the frontend and API don't observe a zombie `RUNNING` simulation when the thread terminates.

## Tasks

<task type="auto">
  <name>Install Backend Dependencies in venv</name>
  <files>
    warehouse_sim/requirements.txt
  </files>
  <action>
    Add the web stack dependencies to `warehouse_sim/requirements.txt`:
    - `fastapi>=0.110.0`
    - `uvicorn[standard]>=0.28.0`
    - `websockets>=12.0`
    - `httpx>=0.27.0`

    Steps:
    1. Update `warehouse_sim/requirements.txt` to include the four new dependencies alongside existing packages.
    2. Run pip install in `warehouse_sim/.venv`:
       `warehouse_sim/.venv/bin/pip install -r warehouse_sim/requirements.txt`
    3. Verify imports in python.

    AVOID: installing system-wide or outside `warehouse_sim/.venv`.
    USE: `warehouse_sim/.venv/bin/pip` directly.
  </action>
  <verify>
    warehouse_sim/.venv/bin/python -c "import fastapi, uvicorn, websockets, httpx, starlette; print('DEPS_OK')"
  </verify>
  <done>
    Command prints "DEPS_OK", confirming FastAPI, Uvicorn, WebSockets, HTTPX, and Starlette are installed and importable in Python 3.13.
  </done>
</task>

<task type="auto">
  <name>Tune SimulationManager Cadence and Surface Run-Loop Exceptions</name>
  <files>
    warehouse_sim/src/services/sim_service.py
  </files>
  <action>
    Modify `warehouse_sim/src/services/sim_service.py`:
    1. In `SimulationManager.__init__`: initialize `self._last_error: Optional[Exception] = None`.
    2. Add `@property def last_error(self) -> Optional[Exception]: return self._last_error`.
    3. In `start` and `resume`: reset `self._last_error = None`.
    4. In `_run_loop`:
       - Change `wall_slice = 0.05` to `wall_slice = 0.0333` (approx 30 Hz).
       - In the exception handling block (`except Exception as exc:`):
         - Record `self._last_error = exc`.
         - Safely update `st.status = SimulationRunStatus.PAUSED` in a UoW transaction so the state is not stuck in `RUNNING`.
         - Refresh `self._cached_snapshot` with mode "LIVE" to reflect the paused status.
         - Log the exception (or print to stderr) and break cleanly.
       - Change the sleep timing from `sleep_time = max(0.005, 0.05 - elapsed)` to `sleep_time = max(0.002, 0.0333 - elapsed)`.

    AVOID: leaving `st.status` as `RUNNING` when an exception breaks the thread loop.
    USE: `time.perf_counter()` with `0.0333` target interval.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_sim_service.py -k "test_run_loop or test_pause or test_start"
  </verify>
  <done>
    Existing `test_sim_service.py` lifecycle tests pass with the 30 Hz cadence and error tracking attribute present.
  </done>
</task>

<task type="auto">
  <name>Create Backend Pydantic Schemas and Unit Tests</name>
  <files>
    warehouse_sim/backend/__init__.py
    warehouse_sim/backend/schemas.py
    warehouse_sim/tests/test_backend_schemas.py
  </files>
  <action>
    1. Create `warehouse_sim/backend/__init__.py`.
    2. Create `warehouse_sim/backend/schemas.py`:
       - Re-export simulation and telemetry schemas from `warehouse_sim.src.simulation.recorder`:
         `WarehouseSnapshotPayload`, `StationCardState`, `HighBayZoneState`, `SCPReserveZoneState`, `ShippingBufferZoneState`, `CorridorTelemetry`, `InTransitLU`, `TimelinePoint`, `TimelineEventMarker`, `TimelineResponse`, `SKUBreakdownItem`, `StationaryLUSummary`.
       - Re-export service DTOs from `warehouse_sim.src.services.sim_service`:
         `StateSummaryDTO`, `CheckpointSummaryDTO`, `WarehouseMetricsSnapshot`.
       - Define REST request and response schemas per Doc 06 & Doc 07:
         - `LoadProfileRequest`:
           `profile_name: str`
           `yaml_path: Optional[str] = None`
           `state_id: Optional[UUID] = None`
           `new_state_name: Optional[str] = None`
         - `SimulationControlRequest`:
           `action: Literal["start", "pause", "resume", "step", "save_state", "set_speed", "rewind", "restart"]`
           `speed: Optional[float] = None`
           `step_seconds: Optional[float] = None`
           `checkpoint_name: Optional[str] = None`
           `target_sim_time: Optional[float] = None`
         - `GenerateOrdersRequest`:
           `count: int = Field(default=5, ge=1)`
           `avg_items_needed: Optional[float] = Field(default=None, gt=0.0)`
           `simultaneous_items_picked: Optional[int] = Field(default=None, ge=1)`
           `avg_cases_per_item: Optional[float] = Field(default=None, gt=0.0)`
         - `GenerateOrdersResponse`:
           `generated_count: int`
           `pio_numbers: list[str]`
           `snapshot: WarehouseSnapshotPayload`
         - `SavedStateItem`:
           `state_id: UUID`
           `state_name: str`
           `sim_time: float`
           `status: SimulationRunStatus`
           `created_at: datetime`
           `updated_at: datetime`
           `checkpoints: list[CheckpointSummaryDTO] = Field(default_factory=list)`
         - `ProfileWithStatesDTO`:
           `profile_name: str`
           `config_yaml: Optional[str] = None`
           `saved_states: list[SavedStateItem] = Field(default_factory=list)`
         - `WSClientCommand`:
           `action: Literal["set_speed", "pause", "resume", "start", "step", "scrub"]`
           `speed: Optional[float] = None`
           `step_seconds: Optional[float] = None`
           `sim_time: Optional[float] = None`
         - `EntityInspectorDetail`:
           `entity_id: str`
           `entity_type: Literal["LU", "STATION", "ZONE", "RPO", "PIO", "TPO"]`
           `name: str`
           `status: Optional[str] = None`
           `general_info: dict[str, Any] = Field(default_factory=dict)`
           `packaging_version: Optional[dict[str, Any]] = None`
           `cubature: Optional[dict[str, Any]] = None`
           `order_lineage: Optional[dict[str, Any]] = None`
           `items: Optional[list[dict[str, Any]]] = None`
           `raw_data: Optional[dict[str, Any]] = None`
    3. Create `warehouse_sim/tests/test_backend_schemas.py` to test schema instantiation, validation constraints (e.g. invalid action rejected, count >= 1), and JSON serialization.

    AVOID: duplicating definitions that already exist in `recorder.py`; re-export them cleanly.
    USE: Pydantic v2 `BaseModel` and `Field`.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_backend_schemas.py
  </verify>
  <done>
    All schema tests in `test_backend_schemas.py` pass, confirming validation constraints, discriminators, and JSON serialization.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] Dependencies `fastapi`, `uvicorn`, `websockets`, `httpx` are installed in `warehouse_sim/.venv`.
- [ ] `SimulationManager` advances at ~30 Hz (33.3 ms wall-clock) and captures errors in `last_error` while transitioning state from `RUNNING`.
- [ ] `warehouse_sim/backend/schemas.py` provides typed Pydantic models for all REST endpoints, WebSocket commands, and `EntityInspectorDetail`.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in existing simulation tests
