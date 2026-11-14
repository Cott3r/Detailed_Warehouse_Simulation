---
phase: 4
plan: "01"
wave: 1
depends_on: []
files_modified:
  - warehouse_sim/backend/schemas.py
  - warehouse_sim/backend/websocket.py
  - warehouse_sim/frontend/src/types/warehouse.ts
  - warehouse_sim/frontend/src/store/useSimStore.ts
  - warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts
  - warehouse_sim/tests/test_api_websocket.py
autonomous: true
gap_closure: false
must_haves:
  truths:
    - "WSClientCommand accepts 'live' action across backend schemas and frontend types."
    - "WebSocket backend transitions session from REPLAY to LIVE and resumes live streaming on 'live' action."
    - "useSimStore provides rewindToTime invoking backend control rewind and refreshing timeline."
    - "useSimStore setMode('LIVE') notifies backend WebSocket session and syncs live snapshot."
    - "useSimStore auto-fetches timeline on profile load, order generation, save state, and rewind."
  artifacts:
    - "warehouse_sim/backend/schemas.py"
    - "warehouse_sim/backend/websocket.py"
    - "warehouse_sim/frontend/src/types/warehouse.ts"
    - "warehouse_sim/frontend/src/store/useSimStore.ts"
    - "warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts"
---

# Plan 4.01: Backend WS Mode Sync, Store Replay/Rewind Extensions & Timeline Auto-Sync

## Objective
Extend the backend WebSocket protocol and Zustand simulation store to seamlessly synchronize transitions between `LIVE` and `REPLAY` modes, support deterministic `rewindToTime`, maintain replay playback clock state (`isReplayPlaying`, `replaySpeed`), and auto-refresh telemetry timeline data on simulation lifecycle events.

## Context
Load these files for context:
- .gsd/SPEC.md
- .gsd/ROADMAP.md
- .gsd/phases/4/RESEARCH.md
- warehouse_sim/backend/schemas.py
- warehouse_sim/backend/websocket.py
- warehouse_sim/frontend/src/types/warehouse.ts
- warehouse_sim/frontend/src/store/useSimStore.ts
- warehouse_sim/tests/test_api_websocket.py

Key Architecture Decisions:
- **WebSocket Protocol Extension:** Add `live` to `WSClientCommand.action` (`schemas.py` and `types/warehouse.ts`). When client sends `{"action": "live"}`, server sets `session.mode = "LIVE"`, `session.replay_sim_time = None`, fetches the current live snapshot, and transmits it immediately. The `_broadcaster_loop` in `runtime.py` resumes sending 30 Hz live frames to this session.
- **Store Mode Transition Sync:** `useSimStore.setMode('LIVE')` sends `{"action": "live"}` if the WebSocket client is connected, fetches the current live state via `api.getSimulationState(activeProfileId)`, and clears `replaySimTime`.
- **Deterministic Rewind Store Action:** `rewindToTime(targetSimTime)` invokes `api.controlSimulation(activeProfileId, { action: 'rewind', target_sim_time: targetSimTime })`, sets `mode: 'LIVE'`, `replaySimTime: null`, notifies WS with `{"action": "live"}`, and calls `fetchTimeline()`.
- **Timeline Auto-Sync:** Store actions `loadProfile`, `saveState`, `generateOrders`, and `rewindToTime` automatically invoke `fetchTimeline()` so the sparkline and event markers stay synchronized with engine state.

## Tasks

<task type="auto">
  <name>Backend WebSocket 'live' Command Support & Mode Sync</name>
  <files>
    warehouse_sim/backend/schemas.py
    warehouse_sim/backend/websocket.py
    warehouse_sim/frontend/src/types/warehouse.ts
    warehouse_sim/tests/test_api_websocket.py
  </files>
  <action>
    1. In `warehouse_sim/backend/schemas.py:110` and `warehouse_sim/frontend/src/types/warehouse.ts:307`:
       - Add `"live"` to `WSClientCommand.action` literal:
         `action: Literal["set_speed", "pause", "resume", "start", "step", "scrub", "live"]` (Python)
         `action: 'set_speed' | 'pause' | 'resume' | 'start' | 'step' | 'scrub' | 'live';` (TypeScript)
    2. In `warehouse_sim/backend/websocket.py:64-96`:
       - Handle `cmd.action == "live"`:
         - Set `session.mode = "LIVE"`.
         - Set `session.replay_sim_time = None`.
         - Fetch live snapshot: `live_snapshot = await asyncio.to_thread(runner.manager.get_snapshot, mode="LIVE")`.
         - Send live snapshot frame to websocket client: `await websocket.send_text(live_snapshot.model_dump_json())`.
       - On `cmd.action in ("set_speed", "pause", "resume", "start", "step")`:
         - Also ensure `session.replay_sim_time = None`.
    3. In `warehouse_sim/tests/test_api_websocket.py`:
       - Add test `test_ws_live_command_transitions_from_replay`:
         - Connects to `/ws/simulation/default_warehouse`.
         - Sends `{"action": "scrub", "sim_time": 0.0}` -> receives snapshot with `mode == "REPLAY"`.
         - Sends `{"action": "live"}` -> receives snapshot with `mode == "LIVE"`.
         - Asserts subsequent frames are received when running.
    AVOID: modifying `SimulationManager` internals; operate within `websocket.py` and `ProfileRunner`.
    USE: `asyncio.to_thread` for snapshot retrieval.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_api_websocket.py
  </verify>
  <done>
    All WebSocket tests pass, confirming 'live' action transitions session from REPLAY to LIVE and returns a valid LIVE snapshot frame.
  </done>
</task>

<task type="auto">
  <name>Store Actions for Live/Replay Transition, Replay Playback, Timeline Auto-Sync & Rewind</name>
  <files>
    warehouse_sim/frontend/src/store/useSimStore.ts
    warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts
  </files>
  <action>
    1. Update `SimState` & `SimActions` in `warehouse_sim/frontend/src/store/useSimStore.ts`:
       - Add state: `isReplayPlaying: boolean` (default `false`), `replaySpeed: number` (default `1.0`).
       - Add actions:
         - `setReplaySpeed: (speed: number) => void`
         - `setReplayPlaying: (playing: boolean) => void`
         - `rewindToTime: (targetSimTime: number) => Promise<void>`
    2. Implement store actions in `useSimStore.ts`:
       - `setMode(mode: SimMode)`:
         - If `mode === 'LIVE'`:
           - If `activeWsClient?.isConnected()`, send `{ action: 'live' }`.
           - Call `api.getSimulationState(activeProfileId)` to fetch live snapshot and update `snapshot`, `mode: 'LIVE'`, `replaySimTime: null`.
         - If `mode === 'REPLAY'`:
           - Set `mode: 'REPLAY'`. If `replaySimTime === null`, initialize `replaySimTime: snapshot?.sim_time ?? 0.0`.
       - `rewindToTime(targetSimTime: number)`:
         - Validate `activeProfileId`.
         - Call `updated = await api.controlSimulation(activeProfileId, { action: 'rewind', target_sim_time: targetSimTime })`.
         - Set `snapshot: updated`, `mode: 'LIVE'`, `replaySimTime: null`, `lastError: null`.
         - If `activeWsClient?.isConnected()`, send `{ action: 'live' }`.
         - Await `get().fetchTimeline()`.
       - Timeline Auto-Sync:
         - In `loadProfile`: after setting state, call `void get().fetchTimeline()`.
         - In `saveState`: after successful save, call `void get().fetchTimeline()`.
         - In `generateOrders`: after successful generation, call `void get().fetchTimeline()`.
       - Replay controls:
         - `setReplaySpeed(speed)`: updates `replaySpeed: speed`.
         - `setReplayPlaying(playing)`: updates `isReplayPlaying: playing`.
    3. Update `warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts`:
       - Test `rewindToTime`: verifies `controlSimulation` called with `{ action: 'rewind', target_sim_time }`, snapshot updated, and `fetchTimeline` triggered.
       - Test `setMode('LIVE')`: verifies WS send `{ action: 'live' }` or REST state fetch, clearing `replaySimTime`.
       - Test `setReplaySpeed` and `setReplayPlaying`: verifies state updates.
       - Test timeline auto-fetch on `loadProfile`, `saveState`, and `generateOrders`.
    AVOID: breaking existing Phase 3 store contract tests.
    USE: Vitest mocks for `api.controlSimulation` and `api.getSimulationState`.
  </action>
  <verify>
    cd warehouse_sim/frontend && ./node_modules/.bin/vitest run src/store/__tests__/useSimStore.test.ts
  </verify>
  <done>
    All store unit tests pass, verifying rewindToTime, setMode transitions, replay playback state, and automatic timeline synchronization.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `WSClientCommand` defines `live` action in backend schemas and frontend types.
- [ ] WebSocket `/ws/simulation/{profile_id}` transitions session to `LIVE` on `{"action": "live"}`.
- [ ] `useSimStore` provides `rewindToTime` with backend `rewind` dispatch and timeline refresh.
- [ ] `useSimStore.setMode('LIVE')` syncs WebSocket session and restores live snapshot.
- [ ] All frontend store tests and backend WebSocket tests pass cleanly.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in existing simulation or frontend tests
