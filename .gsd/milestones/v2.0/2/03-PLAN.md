---
phase: 2
plan: "03"
wave: 3
depends_on: ["02"]
gap_closure: false
---

# Plan 2.03: 20–30 Hz WebSocket Broadcaster, App Lifespan, and Integration Tests

## Objective
Implement `warehouse_sim/backend/websocket.py` (throttled 20–30 Hz WebSocket broadcaster with slow-consumer backpressure and bidirectional command dispatch) and `warehouse_sim/backend/main.py` (FastAPI application factory, CORS, and clean lifespan shutdown), validated by end-to-end WebSocket integration tests verifying throttled frame cadence at 10,000x speed.

## Context
Load these files for context:
- .gsd/SPEC.md
- .gsd/ROADMAP.md
- .gsd/phases/2/RESEARCH.md
- warehouse_sim/backend/schemas.py
- warehouse_sim/backend/runtime.py
- warehouse_sim/backend/routes.py
- Documentation/06_Historical_Replay_and_FastAPI_Backend.md
- Documentation/07_React_Frontend_and_Visualization.md

Key Architecture Decisions:
- **Throttled WebSocket Cadence:** The broadcaster runs at 20–30 Hz (target ~33.3 ms wall-clock sleep). Even when the simulation engine runs at 10,000x speed, frames are delivered at 20–30 Hz, preventing client saturation.
- **Slow Consumer Backpressure:** Uses latest-state-wins coalescing with a timeout (`asyncio.wait_for(ws.send_text(...), timeout=0.1)`). If a slow consumer backs up, stale frames are discarded.
- **Bidirectional Commands:** Client control frames (`set_speed`, `pause`, `resume`, `start`, `step`, `scrub`) are parsed and dispatched immediately. Scrubbing transitions the client to `REPLAY` mode at the specified `sim_time` without disrupting the simulation engine. Unknown profiles close with code `1008`.

## Tasks

<task type="auto">
  <name>Implement Throttled WebSocket Broadcaster and Command Handler</name>
  <files>
    warehouse_sim/backend/websocket.py
  </files>
  <action>
    Create `warehouse_sim/backend/websocket.py` with `ws_router = APIRouter()`:
    1. Define connection tracking per client:
       - `ClientSession`: tracks `ws: WebSocket`, `mode: Literal["LIVE", "REPLAY"]`, `replay_sim_time: float`.
    2. Add broadcaster background task to `ProfileRunner` (in `runtime.py` or managed by `websocket.py`):
       - Broadcaster loop runs at ~30 Hz (`interval = 1.0 / 30.0` ≈ 0.0333s).
       - In `LIVE` mode, gets latest cached snapshot from `runner.manager.get_snapshot(mode="LIVE")`.
       - Serializes snapshot to JSON once per tick and broadcasts to all connected `LIVE` clients.
       - Dispatches via `asyncio.wait_for(client.send_text(json_payload), timeout=0.1)` to handle slow consumers without blocking other clients.
       - Skips duplicate broadcasts if simulation is paused and state has not changed.
    3. Route `WS /ws/simulation/{profile_id}`:
       - Looks up `ProfileRunner` in `registry.get_runner(profile_id)`.
       - If runner is missing or profile unknown: closes connection with code `1008` (Policy Violation).
       - Accepts connection, registers client in runner's active clients.
       - Immediately transmits current snapshot frame upon connection.
       - Listens in a loop for incoming client text messages:
         - Parses message as JSON into `WSClientCommand`.
         - On parsing error or unknown action: sends `{"type": "error", "message": "..."}` without disconnecting.
         - On `set_speed`, `pause`, `resume`, `start`, `step`: delegates to `runner.execute_control(...)` and immediately broadcasts the updated snapshot.
         - On `scrub`: sets client session mode to `REPLAY`, retrieves snapshot at `sim_time` via `await asyncio.to_thread(runner.manager.get_snapshot, sim_time=cmd.sim_time, mode="REPLAY")`, and sends immediately.
       - On disconnect / cancellation: removes client cleanly from active set.

    AVOID: flooding WebSocket clients at high simulation speeds (>1,000x).
    USE: throttled wall-clock interval and latest-state-wins coalescing.
  </action>
  <verify>
    warehouse_sim/.venv/bin/python -c "from warehouse_sim.backend.websocket import ws_router; print('WS_ROUTER_OK')"
  </verify>
  <done>
    `ws_router` imports cleanly and defines the WebSocket route `/ws/simulation/{profile_id}`.
  </done>
</task>

<task type="auto">
  <name>Implement FastAPI App Factory with Lifespan and CORS</name>
  <files>
    warehouse_sim/backend/main.py
  </files>
  <action>
    Create `warehouse_sim/backend/main.py`:
    1. Define `create_app(db_url: str | Path | None = None, config_dir: Path | None = None) -> FastAPI`:
       - Initializes `RunnerRegistry(db_url=db_url, config_dir=config_dir)`.
       - Defines `@asynccontextmanager async def lifespan(app: FastAPI)`:
         - Stores `registry` on `app.state.registry`.
         - Yields to run the application.
         - On shutdown: cleanly invokes `registry.shutdown()` to pause all runners and stop all broadcaster tasks.
       - Adds `CORSMiddleware`:
         - Allow origins: `["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:3000"]`, or allow all origins with regex if configured.
         - Allow credentials: `True`.
         - Allow methods: `["*"]`.
         - Allow headers: `["*"]`.
       - Mounts `api_router` from `warehouse_sim.backend.routes`.
       - Mounts `ws_router` from `warehouse_sim.backend.websocket`.
       - Adds a root health check endpoint `GET /api/health` returning `{"status": "ok", "version": "2.0.0"}`.
    2. Expose module-level default instance `app = create_app()`.

    AVOID: leaving background threads or broadcaster tasks uncancelled during application shutdown.
    USE: FastAPI `lifespan` context manager.
  </action>
  <verify>
    warehouse_sim/.venv/bin/python -c "from warehouse_sim.backend.main import app; print('APP_OK')"
  </verify>
  <done>
    `app` creates successfully with lifespan, CORS, and mounted routers.
  </done>
</task>

<task type="auto">
  <name>Create WebSocket Integration Tests and High-Speed Cadence Verification</name>
  <files>
    warehouse_sim/tests/test_api_websocket.py
  </files>
  <action>
    Create `warehouse_sim/tests/test_api_websocket.py`:
    1. Setup a test app fixture using `create_app(db_url=f"sqlite:///{tmp_path}/ws_test.db")`.
    2. Write tests using `client.websocket_connect`:
       - `test_ws_unknown_profile_close_1008`: connects to `/ws/simulation/unknown_profile_xyz`, asserts connection is closed with status code 1008.
       - `test_ws_connect_receives_initial_snapshot`: loads `default_warehouse`, connects to `/ws/simulation/default_warehouse`, receives initial valid `WarehouseSnapshotPayload`.
       - `test_ws_command_set_speed_and_step`: sends `set_speed` command (speed=50.0), then `step` command (step_seconds=10.0), asserts snapshots received reflect the updated speed and advancing simulation time.
       - `test_ws_scrub_command`: sends `scrub` command (`sim_time=0.0`), asserts received snapshot has `mode="REPLAY"` and `sim_time=0.0`.
       - `test_ws_invalid_command_handling`: sends `{"action": "invalid_unknown_action"}`, asserts receiving `{"type": "error"}` payload and connection remains open.
       - `test_ws_cadence_at_10000x_speed`:
         - Loads profile, sets speed to 10000.0, sends `start` command.
         - Reads incoming messages over a 1.0 second wall-clock window.
         - Counts received frames: asserts count is between 20 and 35 frames (confirming ~20–30 Hz throttling without flooding the client with thousands of messages).
         - Sends `pause` command in finally block to stop background runner thread cleanly.

    AVOID: leaving unpaused background threads running after test completion.
    USE: Starlette `TestClient.websocket_connect` inside context managers with cleanup.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_api_websocket.py
  </verify>
  <done>
    All WebSocket tests pass, confirming connection lifecycle, 1008 code on unknown profiles, bidirectional control, scrubbing, and 20–30 Hz throttled broadcast at 10,000x speed.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] Unknown profile WebSocket connections close with code `1008`.
- [ ] Bidirectional commands (`set_speed`, `pause`, `resume`, `start`, `step`, `scrub`) work over `/ws/simulation/{profile_id}`.
- [ ] WebSocket streaming at 10,000x speed delivers frames at throttled 20–30 Hz wall-clock cadence without flooding.
- [ ] FastAPI lifespan cleans up background runners and tasks on shutdown.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in existing simulation tests
