---
phase: 3
plan: "02"
wave: 2
depends_on:
  - "01"
files_modified:
  - warehouse_sim/frontend/src/services/api.ts
  - warehouse_sim/frontend/src/services/websocket.ts
  - warehouse_sim/frontend/src/store/useSimStore.ts
  - warehouse_sim/frontend/src/services/__tests__/api.test.ts
  - warehouse_sim/frontend/src/services/__tests__/websocket.test.ts
  - warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts
autonomous: true
gap_closure: false
must_haves:
  truths:
    - "api.ts exposes typed wrappers for all FastAPI REST endpoints with structured error handling."
    - "websocket.ts establishes WebSocket streaming to /ws/simulation/{profile_id}, discriminates snapshot vs error frames, and auto-reconnects with exponential backoff (1s, 2s, 5s)."
    - "useSimStore.ts manages warehouse simulation state, handles LIVE vs REPLAY modes, buffers 30 Hz updates without tearing, and dispatches control commands."
    - "All transport and store Vitest behavioral tests pass cleanly."
  artifacts:
    - "warehouse_sim/frontend/src/services/api.ts"
    - "warehouse_sim/frontend/src/services/websocket.ts"
    - "warehouse_sim/frontend/src/store/useSimStore.ts"
    - "warehouse_sim/frontend/src/services/__tests__/api.test.ts"
    - "warehouse_sim/frontend/src/services/__tests__/websocket.test.ts"
    - "warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts"
---

# Plan 3.02: REST API Client, Reconnecting WebSocket Transport & Zustand Simulation Store

## Objective
Implement the network and state management layers for the Digital Twin: `src/services/api.ts` for FastAPI REST communication, `src/services/websocket.ts` for throttled ~30 Hz snapshot streaming with exponential backoff auto-reconnect (1s, 2s, 5s), and `src/store/useSimStore.ts` for unified Zustand state management across LIVE stream and REPLAY scrubber modes, validated by comprehensive behavioral unit tests.

## Context
Load these files for context:
- .gsd/SPEC.md
- .gsd/ROADMAP.md
- .gsd/phases/3/RESEARCH.md
- warehouse_sim/frontend/src/types/warehouse.ts
- warehouse_sim/backend/routes.py
- warehouse_sim/backend/websocket.py
- warehouse_sim/backend/schemas.py
- Documentation/07_React_Frontend_and_Visualization.md

Key Architecture Decisions:
- **WebSocket Precondition:** Backend WebSocket endpoint `/ws/simulation/{profile_id}` closes with code `1008` if the runner has not been loaded. `useSimStore` must call `api.loadProfile` successfully before initiating WebSocket connection.
- **Frame Discrimination:** Server sends raw `WarehouseSnapshotPayload` JSON for normal frames, but `{ type: 'error', message: string }` on errors. `websocket.ts` must discriminate on `'type' in msg && msg.type === 'error'`.
- **Auto-Reconnect Policy:** On unexpected closure or error, reconnect using exponential backoff: 1.0s, 2.0s, 5.0s (capped at 5.0s). When disconnected, preserve the last known snapshot and set `isReconnecting = true` so the UI shows an amber warning banner without blanking the map.

## Tasks

<task type="auto">
  <name>REST API Client & Reconnecting WebSocket Service</name>
  <files>
    warehouse_sim/frontend/src/services/api.ts
    warehouse_sim/frontend/src/services/websocket.ts
  </files>
  <action>
    1. Implement `warehouse_sim/frontend/src/services/api.ts`:
       - Define `ApiError` class extending `Error` with `status: number` and `details: unknown`.
       - Base URL resolution: use relative `/api` by default (honoring optional `import.meta.env.VITE_API_BASE_URL`).
       - Expose methods:
         - `getHealth(): Promise<{ status: string; runner_count: number }>`
         - `getProfiles(): Promise<ProfileWithStatesDTO[]>`
         - `loadProfile(req: LoadProfileRequest): Promise<WarehouseSnapshotPayload>`
         - `controlSimulation(profileId: string, req: SimulationControlRequest): Promise<WarehouseSnapshotPayload>`
         - `generateOrders(profileId: string, req: GenerateOrdersRequest): Promise<GenerateOrdersResponse>`
         - `getSimulationState(profileId: string, simTime?: number, stateId?: string): Promise<WarehouseSnapshotPayload>`
         - `getTimeline(profileId: string, stateId?: string, maxPoints?: number): Promise<TimelineResponse>`
         - `getEntityDetail(profileId: string, entityId: string, simTime?: number): Promise<EntityInspectorDetail>`
       - Check `res.ok`, parse JSON, and throw `ApiError` with error response body when non-2xx.
    2. Implement `warehouse_sim/frontend/src/services/websocket.ts`:
       - Define `SimWebSocketCallbacks`:
         - `onSnapshot: (snapshot: WarehouseSnapshotPayload) => void`
         - `onError?: (error: WSErrorFrame) => void`
         - `onOpen?: () => void`
         - `onClose?: (event: CloseEvent) => void`
         - `onReconnecting?: (attempt: number, delayMs: number) => void`
       - Implement `SimWebSocketClient` class:
         - Constructor accepts `profileId: string`, optional `stateId?: string`, and `callbacks: SimWebSocketCallbacks`.
         - Resolves URL: uses `${window.location.protocol === 'https:' ? 'wss:' : 'ws:'}//${window.location.host}/ws/simulation/${encodeURIComponent(profileId)}` (or optional `VITE_WS_BASE_URL`).
         - On `onopen`: reset retry counter to 0, call `onOpen`.
         - On `onmessage`: parse JSON. If `'type' in data && data.type === 'error'`, invoke `callbacks.onError`. Otherwise, invoke `callbacks.onSnapshot`.
         - On `onclose` and `onerror`: if not intentionally closed via `disconnect()`, schedule reconnect using backoff delays: `[1000, 2000, 5000][Math.min(attempt, 2)]`. Invoke `callbacks.onReconnecting(attempt, delay)`.
         - Expose `send(command: WSClientCommand): void` (queuing or warning if not open).
         - Expose `disconnect(): void` (sets `isIntentionalClose = true`, clears timers, closes active socket cleanly).

    AVOID: hardcoding `localhost:8000` (breaks inside Docker or behind reverse proxies).
    USE: relative paths / window.location with fallback env overrides.
  </action>
  <verify>
    cd warehouse_sim/frontend && npx tsc --noEmit
  </verify>
  <done>
    `api.ts` and `websocket.ts` compile with zero errors; types match `src/types/warehouse.ts`.
  </done>
</task>

<task type="auto">
  <name>Zustand Simulation Store (store/useSimStore.ts)</name>
  <files>
    warehouse_sim/frontend/src/store/useSimStore.ts
  </files>
  <action>
    Implement `useSimStore` in `warehouse_sim/frontend/src/store/useSimStore.ts` using Zustand:
    1. State slice:
       - `profiles: ProfileWithStatesDTO[]`
       - `activeProfileId: string | null`
       - `activeStateId: string | null`
       - `snapshot: WarehouseSnapshotPayload | null`
       - `isConnected: boolean`
       - `isReconnecting: boolean`
       - `reconnectAttempt: number`
       - `lastError: string | null`
       - `mode: 'LIVE' | 'REPLAY'`
       - `speedMultiplier: number` (defaults to 1.0)
       - `selectedEntityId: string | null`
       - `selectedEntityType: EntityType | null`
       - `selectedEntityDetail: EntityInspectorDetail | null`
       - `isLoadingEntityDetail: boolean`
       - `isOrderModalOpen: boolean`
       - `isSavingState: boolean`
       - `replaySimTime: number | null`
       - `timelineData: TimelineResponse | null`
    2. Actions:
       - `fetchProfiles: () => Promise<void>`
       - `loadProfile: (profileName: string, stateId?: string) => Promise<void>`
         - Calls `api.loadProfile({ profile_name: profileName, state_id: stateId })`
         - Stores snapshot and updates `activeProfileId = profileName`, `activeStateId = snapshot.state_id`
         - Automatically connects WebSocket via `connectWebSocket(profileName, stateId)`
       - `connectWebSocket: (profileId: string, stateId?: string) => void`
         - Tears down any existing socket instance
         - Initializes `SimWebSocketClient` with callbacks:
           - `onSnapshot`: updates `snapshot`, `isConnected = true`, `isReconnecting = false`, `mode = snapshot.mode`, `speedMultiplier = snapshot.speed_multiplier`
           - `onError`: records `lastError = error.message`
           - `onOpen`: `isConnected = true`, `isReconnecting = false`
           - `onClose`: `isConnected = false`
           - `onReconnecting`: `isReconnecting = true`, `reconnectAttempt = attempt`
       - `disconnectWebSocket: () => void`
       - `play: () => Promise<void>`
         - If WebSocket open and in LIVE mode, sends `{ action: 'resume' }` (or `'start'` if INITIALIZED). Also supports REST fallback `api.controlSimulation(activeProfileId, { action: 'resume' })`.
       - `pause: () => Promise<void>`
         - Sends `{ action: 'pause' }` via WS or REST fallback.
       - `step: (stepSeconds?: number) => Promise<void>`
         - Sends `{ action: 'step', step_seconds: stepSeconds || 10 }`.
       - `setSpeed: (speed: number) => Promise<void>`
         - Sends `{ action: 'set_speed', speed }`.
       - `saveState: (checkpointName: string) => Promise<void>`
         - Calls `api.controlSimulation(activeProfileId, { action: 'save_state', checkpoint_name: checkpointName })`.
       - `generateOrders: (req: GenerateOrdersRequest) => Promise<GenerateOrdersResponse>`
         - Calls `api.generateOrders(activeProfileId, req)` and updates snapshot with returned snapshot.
       - `setMode: (mode: 'LIVE' | 'REPLAY') => void`
       - `scrubToTime: (simTime: number) => Promise<void>`
         - If WebSocket open, sends `{ action: 'scrub', sim_time: simTime }`. Also supports REST fallback `api.getSimulationState(activeProfileId, simTime)`.
       - `selectEntity: (entityId: string, entityType: EntityType) => Promise<void>`
         - Sets `selectedEntityId = entityId`, `selectedEntityType = entityType`, and asynchronously fetches detail via `api.getEntityDetail(activeProfileId, entityId, snapshot?.sim_time)`.
       - `clearSelectedEntity: () => void`
       - `setOrderModalOpen: (open: boolean) => void`
       - `fetchTimeline: (maxPoints?: number) => Promise<void>`

    AVOID: blanking `snapshot` to `null` when WebSocket temporarily disconnects; preserve existing snapshot to keep the map rendered during reconnect attempts.
    USE: immutable Zustand state updates.
  </action>
  <verify>
    cd warehouse_sim/frontend && npx tsc --noEmit
  </verify>
  <done>
    `useSimStore.ts` compiles cleanly with strict TypeScript checks; provides all reactive state and control actions.
  </done>
</task>

<task type="auto">
  <name>Unit & Behavioral Tests for Transport Services & Zustand Store</name>
  <files>
    warehouse_sim/frontend/src/services/__tests__/api.test.ts
    warehouse_sim/frontend/src/services/__tests__/websocket.test.ts
    warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts
  </files>
  <action>
    1. Write `src/services/__tests__/api.test.ts`:
       - Mock `globalThis.fetch`.
       - Test `getProfiles()` parses response correctly.
       - Test `loadProfile()` sends correct POST body and parses `WarehouseSnapshotPayload`.
       - Test `controlSimulation()` sends `set_speed`, `pause`, `save_state`.
       - Test error handling: throws `ApiError` with status 409 and error detail when backend returns conflict.
    2. Write `src/services/__tests__/websocket.test.ts`:
       - Create a mock WebSocket class implementing `send`, `close`, `addEventListener` / handlers.
       - Test `SimWebSocketClient` passes incoming snapshot frame to `onSnapshot`.
       - Test discrimination of `{ type: 'error', message: 'Engine halted' }` triggers `onError`.
       - Test auto-reconnect backoff: on unexpected close, triggers `onReconnecting` with 1000ms delay, second attempt with 2000ms, third with 5000ms.
       - Test `disconnect()` cancels any pending reconnect timer and does not trigger retry.
    3. Write `src/store/__tests__/useSimStore.test.ts`:
       - Test `loadProfile` stores snapshot and updates `activeProfileId`.
       - Test `play` and `pause` invoke transport commands.
       - Test `selectEntity` sets entity ID/type and stores fetched detail.
       - Test preserving `snapshot` when `isConnected` changes to `false` and `isReconnecting` becomes `true`.

    AVOID: flaky time-dependent tests; use `vi.useFakeTimers()` for backoff reconnect testing.
  </action>
  <verify>
    cd warehouse_sim/frontend && npx vitest run src/services/__tests__/ src/store/__tests__/
  </verify>
  <done>
    All unit and behavioral tests for `api.ts`, `websocket.ts`, and `useSimStore.ts` pass with 100% assertions green.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `api.ts` implements all REST endpoints with typed requests, responses, and `ApiError`.
- [ ] `websocket.ts` supports snapshot streaming, error frame discrimination, and exponential backoff auto-reconnect (1s, 2s, 5s).
- [ ] `useSimStore.ts` manages simulation state, dispatches WS/REST commands, preserves snapshot during reconnects, and exposes Phase 4 hooks.
- [ ] All transport and store tests in `src/services/__tests__/` and `src/store/__tests__/` pass.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] Zero TypeScript errors via `npx tsc --noEmit`
