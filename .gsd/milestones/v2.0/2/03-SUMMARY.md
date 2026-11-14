---
phase: 2
plan: "03"
status: complete
tasks: 3/3
commits: ["49a8327", "5d52be0", "94e923d"]
deviations: 0
---

# Phase 2 Plan 03: 20–30 Hz WebSocket Broadcaster, App Lifespan, and Integration Tests Summary

## Objectives Achieved
1. **Throttled WebSocket Broadcaster & Command Handler (`warehouse_sim/backend/websocket.py` & `warehouse_sim/backend/runtime.py`):**
   - Implemented `ClientSession` tracking connection state (`LIVE` vs `REPLAY`) and point-in-time scrub targets.
   - Built ~30 Hz periodic broadcaster loop (`ProfileRunner._broadcaster_loop`) with slow-consumer backpressure (`asyncio.wait_for(ws.send_text(...), timeout=0.1)`), duplicate frame suppression when paused, and thread-safe cancellation on runner teardown.
   - Mounted `ws_router` under `/ws/simulation/{profile_id}` with immediate rejection (code `1008 Policy Violation`) on unknown profiles or missing simulation states.
   - Transmits current `WarehouseSnapshotPayload` immediately upon client handshake.
   - Handled inbound client control frames (`set_speed`, `pause`, `resume`, `start`, `step`, `scrub`):
     - Dispatches lifecycle actions and broadcasts updated snapshots.
     - Supports historical scrubbing (`action="scrub"`, `sim_time=T`), shifting the client session to `REPLAY` mode and delivering point-in-time reconstructed snapshots without flooding from live ticks.
     - Recovers gracefully from malformed or unknown commands with `{"type": "error", "message": "..."}` without dropping the connection.

2. **FastAPI App Factory & Clean Lifespan (`warehouse_sim/backend/main.py`):**
   - Implemented `create_app(db_url, config_dir)` configuring `RunnerRegistry` within FastAPI's `@asynccontextmanager lifespan`.
   - Configured CORS middleware supporting Vite dev server origins (`localhost:5173`, `127.0.0.1:5173`, `localhost:3000`) with regex fallback.
   - Mounted `api_router` and `ws_router`, alongside a root health check endpoint `GET /api/health` returning `{"status": "ok", "version": "2.0.0"}`.
   - Guaranteed clean shutdown via `registry.shutdown()` on lifespan termination, cancelling active broadcaster tasks and pausing background simulation threads.

3. **WebSocket Integration & Cadence Test Suite (`warehouse_sim/tests/test_api_websocket.py`):**
   - Validated unknown profile rejection with close code `1008`.
   - Validated initial handshake snapshot reception and schema validation against `WarehouseSnapshotPayload`.
   - Validated bidirectional speed modification and stepping controls.
   - Validated historical scrubbing to `sim_time = 0.0` with `mode="REPLAY"`.
   - Validated error framing on unrecognized actions.
   - Validated 20–30 Hz throttled broadcast cadence at 10,000x simulation speed, confirming 20–35 frames per wall-clock second without flooding the client.

## Verification Results
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_api_websocket.py`: 6 passed in 5.59s.
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_api_websocket.py warehouse_sim/tests/test_api_routes.py warehouse_sim/tests/test_backend_schemas.py warehouse_sim/tests/test_sim_service_recorder.py warehouse_sim/tests/test_recorder.py`: 62 passed in 15.40s.

## Deviations
- None.
