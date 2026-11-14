# Phase 3 Plan 02: REST API Client, Reconnecting WebSocket Transport & Zustand Simulation Store — Execution Summary

## Objective
Implement the network and state management layers for the Digital Twin frontend:
1. `src/services/api.ts`: Typed HTTP client wrapper for all FastAPI REST endpoints with structured `ApiError` handling.
2. `src/services/websocket.ts`: Robust WebSocket streaming client to `/ws/simulation/{profile_id}` supporting snapshot streaming, `{ type: 'error', message: string }` error frame discrimination, and exponential backoff auto-reconnect (1.0s, 2.0s, 5.0s capped at 5.0s).
3. `src/store/useSimStore.ts`: Central Zustand simulation store orchestrating state across LIVE streaming and REPLAY scrubber modes, dispatching WS/REST control commands, and preserving snapshot during reconnects.
4. Comprehensive unit and behavioral test suites validating REST endpoints, WebSocket reconnect/discrimination logic, and Zustand store actions.

## Key Changes Implemented

### 1. REST API Client (`warehouse_sim/frontend/src/services/api.ts`)
- Implemented `ApiError` extending `Error` with `status: number` and structured `details: unknown`.
- Implemented typed endpoint wrappers:
  - `getHealth(): Promise<HealthResponse>`
  - `getProfiles(): Promise<ProfileWithStatesDTO[]>`
  - `loadProfile(req: LoadProfileRequest): Promise<WarehouseSnapshotPayload>`
  - `controlSimulation(profileId: string, req: SimulationControlRequest): Promise<WarehouseSnapshotPayload>`
  - `generateOrders(profileId: string, req: GenerateOrdersRequest): Promise<GenerateOrdersResponse>`
  - `getSimulationState(profileId: string, simTime?: number, stateId?: string): Promise<WarehouseSnapshotPayload>`
  - `getTimeline(profileId: string, stateId?: string, maxPoints?: number): Promise<TimelineResponse>`
  - `getEntityDetail(profileId: string, entityId: string, simTime?: number): Promise<EntityInspectorDetail>`
- Supports relative `/api` paths with fallback to `import.meta.env.VITE_API_BASE_URL`.

### 2. Reconnecting WebSocket Service (`warehouse_sim/frontend/src/services/websocket.ts`)
- Created `SimWebSocketClient` with `SimWebSocketCallbacks`:
  - `onSnapshot`: receives parsed raw `WarehouseSnapshotPayload`
  - `onError`: handles `{ type: 'error', message: string }` payload frames
  - `onOpen`, `onClose`, `onReconnecting`
- Dynamic WebSocket URL resolution: `${protocol}//${host}/ws/simulation/${profileId}` (or `VITE_WS_BASE_URL`) with optional `?state_id=` query parameter.
- Exponential backoff retry delays (`[1000, 2000, 5000][Math.min(attempt, 2)]`) on unexpected connection termination.
- Safe `disconnect()` method canceling pending retry timers and detaching event listeners to prevent spurious retries.
- `send(command: WSClientCommand)` validating socket state before dispatching.

### 3. Zustand Simulation Store (`warehouse_sim/frontend/src/store/useSimStore.ts`)
- Complete state slice tracking:
  - Simulation metadata: `profiles`, `activeProfileId`, `activeStateId`, `snapshot`, `mode`, `speedMultiplier`, `replaySimTime`, `timelineData`
  - Network state: `isConnected`, `isReconnecting`, `reconnectAttempt`, `lastError`
  - Entity inspector state: `selectedEntityId`, `selectedEntityType`, `selectedEntityDetail`, `isLoadingEntityDetail`
  - UI state: `isOrderModalOpen`, `isSavingState`
- Lifecycle and control actions:
  - `loadProfile`: fetches initial snapshot via REST and automatically opens WebSocket connection
  - `play`, `pause`, `step`, `setSpeed`: dispatches through open WebSocket stream with transparent REST fallback
  - `saveState`: dispatches `save_state` control command with `isSavingState` flag management
  - `generateOrders`: triggers batch PIO generation and updates snapshot
  - `scrubToTime`: switches store mode to `REPLAY` and dispatches `scrub` action
  - `selectEntity`, `clearSelectedEntity`: manages entity selection and fetches inspection details
  - Preserves `snapshot` when `isConnected` changes to `false` and `isReconnecting` becomes `true` so the canvas never blanks.

### 4. Unit & Behavioral Test Suites
- `src/services/__tests__/api.test.ts`: 10 unit tests covering every REST endpoint, query param formatting, payload validation, and `ApiError` 409 conflict / 502 non-JSON handling.
- `src/services/__tests__/websocket.test.ts`: 6 behavioral tests using `vi.useFakeTimers()` to verify URL resolution, frame discrimination, exponential backoff (1s -> 2s -> 5s -> 5s), reconnection reset on open, and clean disconnects.
- `src/store/__tests__/useSimStore.test.ts`: 8 behavioral tests covering profile loading, WS vs REST command routing, entity selection, order generation, replay scrubbing, checkpoint saving, and map preservation during reconnects.

## Verification Evidence
- TypeScript Compilation:
  `warehouse_sim/frontend/node_modules/.bin/tsc --project warehouse_sim/frontend/tsconfig.json --noEmit` -> 0 errors.
- Vitest Test Suite:
  `warehouse_sim/frontend/node_modules/.bin/vitest run --dir warehouse_sim/frontend`
  Result:
  - 4 test files passed (4/4)
  - 28 unit tests passed (28/28)
  - 0 failures, duration ~300ms

## Commits
1. `580b32b` feat(phase-3): REST API client & reconnecting WebSocket service
2. `8502971` feat(phase-3): Zustand simulation store (store/useSimStore.ts)
3. `a06282a` feat(phase-3): Unit & behavioral tests for transport services & Zustand store

## Deviations
None. Added `src/vite-env.d.ts` as standard Vite client type declaration for `import.meta.env`.

## Next Steps
Proceed to Wave 3 (Map Layout & Zones rendering: `03-PLAN.md` and `04-PLAN.md`).
