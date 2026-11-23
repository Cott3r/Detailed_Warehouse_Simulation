---
phase: 3
plan: 2
wave: 2
depends_on:
  - "01"
files_modified:
  - warehouse_sim/frontend/src/store/useSimStore.ts
  - warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "useSimStore exposes createNewSavestate, createCheckpoint, branchFromCheckpoint, branchAtTime, fetchCheckpoints, extended loadProfile(profileName, optionsOrStateId), and timeline drawer visibility state (isReplayTimelineOpen, setReplayTimelineOpen, toggleReplayTimeline) while preserving backward-compatible loadProfile(name, stateId) and saveState(checkpointName) contracts."
    - "Creating a checkpoint in REPLAY mode (or with targetSimTime) preserves the user's current REPLAY snapshot, mode, and replaySimTime instead of overwriting them with the LIVE snapshot returned by POST /checkpoints, while refreshing timeline markers, checkpoints, and the profiles hierarchy."
    - "Activating a newly created t=0 state or branched state updates activeProfileId, activeStateId, snapshot, mode, speedMultiplier, clears stale entity/zone/order/ordersConfig/timeline caches, resets replaySimTime/isReplayPlaying, increments dataRevision and ordersConfig sequence guards, reconnects WebSocket with the new state_id, and silently keeps profiles up to date without breaking tests where api.getProfiles is unmocked."
    - "WebSocket onSnapshot detects state_id changes and REPLAY -> LIVE transitions so backend-driven switches/branches synchronize activeStateId, reset replay state, clear stale caches, and refresh timeline/checkpoints/ordersConfig."
  artifacts:
    - "warehouse_sim/frontend/src/store/useSimStore.ts implements all Phase 3 store state and actions cleanly."
    - "warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts covers all new actions, edge cases, REPLAY preservation, WS state-switch sync, and passes alongside all 22 existing tests."
---

# Plan 3.2: Zustand Store Support for `t = 0` Savestates, Live/Replay Checkpoints & Non-Destructive Branching

## Objective
Upgrade `useSimStore.ts` to coordinate creating brand-new `t = 0` savestates, saving manual checkpoints at live or scrubbed timestamps without corrupting `REPLAY` mode, branching non-destructively from checkpoints or arbitrary timestamps, synchronizing the unified profile/state/checkpoint tree, toggling the `ReplayTimeline` drawer, and handling WebSocket state-switch broadcasts cleanly.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/ROADMAP.md`
- `.gsd/phases/3/RESEARCH.md`
- `warehouse_sim/frontend/src/types/warehouse.ts`
- `warehouse_sim/frontend/src/services/api.ts`
- `warehouse_sim/frontend/src/store/useSimStore.ts`
- `warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts`

## Tasks

<task type="auto">
  <name>Refactor state activation, loadProfile, createNewSavestate, fetchCheckpoints, timeline toggle, and WS onSnapshot sync in useSimStore.ts</name>
  <files>
    warehouse_sim/frontend/src/store/useSimStore.ts
  </files>
  <action>
    Extend `SimState`, `SimActions`, `initialState`, and helper routines in `warehouse_sim/frontend/src/store/useSimStore.ts` to manage checkpoints, branching flags, timeline drawer visibility, `t = 0` genesis creation, and resilient WebSocket `state_id` synchronization.

    Steps:
    1. Import the new DTOs from `'../types/warehouse'`: `BranchStateResponse`, `CheckpointSummaryDTO`, `LoadProfileRequest`.
    2. Add new fields to `SimState` and `initialState`:
       - `checkpoints: CheckpointSummaryDTO[];` (`[]`)
       - `isBranchingState: boolean;` (`false`)
       - `isReplayTimelineOpen: boolean;` (`false`)
    3. Add new action signatures to `SimActions`:
       - `loadProfile: (profileName: string, optionsOrStateId?: string | { stateId?: string; checkpointId?: string; createNew?: boolean; newStateName?: string; masterSeed?: number }) => Promise<void>;`
       - `createNewSavestate: (profileName: string, options?: { newStateName?: string; masterSeed?: number }) => Promise<WarehouseSnapshotPayload>;`
       - `fetchCheckpoints: (stateId?: string, options?: { silent?: boolean }) => Promise<CheckpointSummaryDTO[]>;`
       - `setReplayTimelineOpen: (open: boolean) => void;`
       - `toggleReplayTimeline: () => void;`
    4. Implement private helpers inside `useSimStore.ts` (outside or inside `create` callback):
       - `refreshProfilesSilently()`: wraps `const profiles = await api.getProfiles()` in `try { ... if (Array.isArray(profiles)) set({ profiles }); } catch { /* ignore background sync failures */ }` so existing tests that spy on `api.loadProfile` without mocking `api.getProfiles` never see `lastError` polluted or unhandled promise rejections.
       - `applyActivatedSnapshot(snapshot: WarehouseSnapshotPayload, fallbackProfileId?: string)`:
         - Increments `ordersConfigResetSeq += 1` and `ordersConfigFetchSeq += 1`.
         - Resolves `resolvedProfileId = snapshot.profile_name || fallbackProfileId || get().activeProfileId || ''`.
         - Calls `set((state) => ({ snapshot, activeProfileId: resolvedProfileId, activeStateId: snapshot.state_id, mode: snapshot.mode, speedMultiplier: snapshot.speed_multiplier, replaySimTime: null, isReplayPlaying: false, timelineData: null, checkpoints: [], selectedEntityId: null, selectedEntityType: null, selectedEntityDetail: null, isLoadingEntityDetail: false, zoneDetail: null, isLoadingZoneDetail: false, orderTimeline: null, isLoadingOrderTimeline: false, ordersConfig: null, isLoadingOrdersConfig: false, isUpdatingOrdersConfig: false, dataRevision: state.dataRevision + 1, lastError: null }))`.
         - Calls `get().connectWebSocket(resolvedProfileId, snapshot.state_id)`.
         - Fires `void get().fetchTimeline()`, `void get().fetchOrdersConfig()`, and `void get().fetchCheckpoints(snapshot.state_id, { silent: true })`.
    5. Update `loadProfile`:
       - Accept either legacy `string | undefined` (`stateId`) or options object `{ stateId?, checkpointId?, createNew?, newStateName?, masterSeed? }`.
       - Build `LoadProfileRequest`: include `profile_name: profileName`, plus `state_id` / `checkpoint_id` / `new_state_name` / `create_new` / `master_seed` when provided (preserving exact `{ profile_name: profileName, state_id: optionsOrStateId }` shape when passed a string or undefined).
       - Call `const snapshot = await api.loadProfile(req)`, run `applyActivatedSnapshot(snapshot, profileName)`, and if `typeof optionsOrStateId === 'object' && (optionsOrStateId.createNew || optionsOrStateId.checkpointId)` call `await refreshProfilesSilently()`, else `void refreshProfilesSilently()`.
    6. Implement `createNewSavestate`:
       - Calls `api.loadProfile({ profile_name: profileName, create_new: true, ...(options?.newStateName ? { new_state_name: options.newStateName } : {}), ...(options?.masterSeed !== undefined ? { master_seed: options.masterSeed } : {}) })`.
       - Runs `applyActivatedSnapshot(snapshot, profileName)` and `await refreshProfilesSilently()`.
       - Returns `snapshot`. Sets `lastError` and rethrows on failure.
    7. Implement `fetchCheckpoints(stateId?: string, options?: { silent?: boolean })`:
       - Guard on `!activeProfileId` -> return `[]`.
       - Call `api.listCheckpoints(activeProfileId, stateId ?? activeStateId ?? undefined)`.
       - Guard against stale `activeProfileId`/`activeStateId` before calling `set({ checkpoints })`.
       - On error, set `lastError` only when `!options?.silent`; return `[]`.
    8. Implement `setReplayTimelineOpen` and `toggleReplayTimeline`.
    9. Harden `connectWebSocket` `onSnapshot`:
       - Inspect `prev = get()` before updating.
       - Compute `stateChanged = Boolean(snapshot.state_id && prev.activeStateId && snapshot.state_id !== prev.activeStateId)`.
       - Compute `exitedReplay = snapshot.mode === 'LIVE' && prev.mode === 'REPLAY'`.
       - If `stateChanged`: bump `ordersConfigResetSeq` & `ordersConfigFetchSeq`, update `snapshot`, `activeStateId: snapshot.state_id`, `mode: snapshot.mode`, `speedMultiplier: snapshot.speed_multiplier`, reset `replaySimTime: null`, `isReplayPlaying: false`, clear `timelineData`, `checkpoints`, `selectedEntity*`, `zoneDetail`, `orderTimeline`, `ordersConfig`, increment `dataRevision`, and fire `fetchTimeline()`, `fetchOrdersConfig()`, `fetchCheckpoints(snapshot.state_id, { silent: true })`, `refreshProfilesSilently()`.
       - Else if `exitedReplay`: update `snapshot`, `mode: 'LIVE'`, `replaySimTime: null`, `isReplayPlaying: false`, `speedMultiplier: snapshot.speed_multiplier`, `isConnected: true`, `isReconnecting: false`, `reconnectAttempt: 0`.
       - Else preserve exact fast path.

    AVOID: Calling `fetchProfiles()` (which sets `lastError` and rethrows) or unguarded `fetchCheckpoints()` inside `loadProfile`, because existing `useSimStore.test.ts` tests call `loadProfile` without spying on `api.getProfiles` or `api.listCheckpoints`.
    USE: `refreshProfilesSilently()` and `{ silent: true }` for background sync in `applyActivatedSnapshot` so existing unit tests stay deterministic while real runtime state stays synchronized.
  </action>
  <verify>
    cd warehouse_sim/frontend && npx tsc --noEmit && npx vitest run src/store/__tests__/useSimStore.test.ts
  </verify>
  <done>
    `useSimStore.ts` compiles cleanly, exposes `createNewSavestate`, `fetchCheckpoints`, extended `loadProfile`, timeline toggle actions, and WS state-switch sync, and all 22 existing `useSimStore.test.ts` tests continue to pass.
  </done>
</task>

<task type="auto">
  <name>Implement createCheckpoint, branchFromCheckpoint, and branchAtTime actions in useSimStore.ts</name>
  <files>
    warehouse_sim/frontend/src/store/useSimStore.ts
  </files>
  <action>
    Add `createCheckpoint`, `branchFromCheckpoint`, and `branchAtTime` actions to `useSimStore.ts` while preserving legacy `saveState(checkpointName)` behavior.

    Steps:
    1. Extend `SimActions` in `warehouse_sim/frontend/src/store/useSimStore.ts`:
       - `createCheckpoint: (options?: { checkpointName?: string; targetSimTime?: number; stateId?: string }) => Promise<CheckpointSummaryDTO>;`
       - `branchFromCheckpoint: (checkpointId: string, options?: { newStateName?: string; activate?: boolean }) => Promise<BranchStateResponse>;`
       - `branchAtTime: (targetSimTime: number, options?: { newStateName?: string; checkpointName?: string; stateId?: string; activate?: boolean }) => Promise<BranchStateResponse>;`
    2. Keep `saveState(checkpointName)` calling `api.controlSimulation(activeProfileId, { action: 'save_state', checkpoint_name: checkpointName })` verbatim so `useSimStore.test.ts:314-326` stays green, and additionally fire `void get().fetchCheckpoints(undefined, { silent: true })` and `void refreshProfilesSilently()`.
    3. Implement `createCheckpoint(options)`:
       - Throw `new Error('Cannot create checkpoint: no active profile.')` if `!activeProfileId`.
       - Set `{ isSavingState: true, lastError: null }`.
       - Resolve `resolvedTargetSimTime`: `options?.targetSimTime !== undefined ? options.targetSimTime : (get().mode === 'REPLAY' && get().replaySimTime !== null ? get().replaySimTime! : undefined)`.
       - Call `const res = await api.createCheckpoint(activeProfileId, { ...(options?.checkpointName ? { checkpoint_name: options.checkpointName } : {}), ...(resolvedTargetSimTime !== undefined ? { target_sim_time: resolvedTargetSimTime } : {}), ...(options?.stateId ? { state_id: options.stateId } : {}) })`.
       - Check whether we are currently in live view on the target state (`const state = get(); const shouldApplyLiveSnapshot = state.mode === 'LIVE' && resolvedTargetSimTime === undefined && (!options?.stateId || options.stateId === state.activeStateId);`).
       - Set `isSavingState: false`, `lastError: null`, and ONLY update `snapshot: res.snapshot` if `shouldApplyLiveSnapshot` is true! (When `mode === 'REPLAY'` or `resolvedTargetSimTime !== undefined`, keep the user's current replay `snapshot`, `mode: 'REPLAY'`, and `replaySimTime` untouched!)
       - Refresh timeline/checkpoints/profiles (`void get().fetchTimeline()`, `void get().fetchCheckpoints(undefined, { silent: true })`, `await refreshProfilesSilently()`).
       - Return `res.checkpoint`.
       - On error: set `{ isSavingState: false, lastError: message }`, rethrow.
    4. Implement `branchFromCheckpoint(checkpointId, options)`:
       - Throw `new Error('Cannot branch checkpoint: no active profile.')` if `!activeProfileId`.
       - Set `{ isBranchingState: true, lastError: null }`.
       - Call `const res = await api.branchFromCheckpoint(activeProfileId, checkpointId, { ...(options?.newStateName ? { new_state_name: options.newStateName } : {}), activate: options?.activate ?? true })`.
       - If `options?.activate !== false`: call `applyActivatedSnapshot(res.snapshot, activeProfileId)`.
       - `await refreshProfilesSilently()`.
       - Set `{ isBranchingState: false }`.
       - Return `res`.
       - On error: set `{ isBranchingState: false, lastError: message }`, rethrow.
    5. Implement `branchAtTime(targetSimTime, options)`:
       - Throw `new Error('Cannot branch at time: no active profile.')` if `!activeProfileId`.
       - Set `{ isBranchingState: true, lastError: null }`.
       - Call `const res = await api.branchAtTime(activeProfileId, { target_sim_time: targetSimTime, ...(options?.newStateName ? { new_state_name: options.newStateName } : {}), ...(options?.checkpointName ? { checkpoint_name: options.checkpointName } : {}), ...(options?.stateId ? { state_id: options.stateId } : {}), activate: options?.activate ?? true })`.
       - If `options?.activate !== false`: call `applyActivatedSnapshot(res.snapshot, activeProfileId)`.
       - `await refreshProfilesSilently()`.
       - Set `{ isBranchingState: false }`.
       - Return `res`.
       - On error: set `{ isBranchingState: false, lastError: message }`, rethrow.

    AVOID: Overwriting `snapshot` with `res.snapshot` in `createCheckpoint` while `mode === 'REPLAY'`, because the Phase 2 `POST /checkpoints` endpoint returns a `LIVE` snapshot and overwriting would abruptly yank the user out of historical replay.
    USE: Conditional snapshot update (`shouldApplyLiveSnapshot`) plus `applyActivatedSnapshot` when `activate !== false` on branch calls.
  </action>
  <verify>
    cd warehouse_sim/frontend && npx tsc --noEmit && npx vitest run src/store/__tests__/useSimStore.test.ts
  </verify>
  <done>
    `createCheckpoint`, `branchFromCheckpoint`, and `branchAtTime` are implemented with `isSavingState`/`isBranchingState` guards, `REPLAY` snapshot preservation, and `saveState` compatibility.
  </done>
</task>

<task type="auto">
  <name>Add comprehensive behavioral tests in useSimStore.test.ts</name>
  <files>
    warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts
  </files>
  <action>
    Add thorough behavioral Vitest tests to `warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts` covering all new store actions, edge cases, and error paths while preserving every existing test.

    Steps:
    1. Keep all 22 existing tests unmodified and passing.
    2. Add tests covering:
       - `createNewSavestate`: calls `api.loadProfile({ profile_name, create_new: true, new_state_name, master_seed })`, resets `replaySimTime`/`timelineData`/stale caches, increments `dataRevision`, reconnects WebSocket with the new `state_id`, refreshes `profiles` via `api.getProfiles`, and returns the `t = 0` snapshot.
       - `loadProfile` with options `{ checkpointId, newStateName }`: sends `{ profile_name, checkpoint_id, new_state_name }` to `api.loadProfile`, activates the branched snapshot + WS, and refreshes `profiles`.
       - `createCheckpoint` in `LIVE` mode vs `REPLAY` mode:
         - In `LIVE` mode, updates `snapshot` (e.g., auto-paused snapshot), toggles `isSavingState`, refreshes `timelineData`/`checkpoints`/`profiles`, and returns `CheckpointSummaryDTO`.
         - In `REPLAY` mode (`replaySimTime = 45.0`, `snapshot.sim_time = 45.0`), sends `target_sim_time: 45.0` to `api.createCheckpoint`, keeps `mode === 'REPLAY'`, `replaySimTime === 45.0`, and preserves the replay `snapshot` instead of replacing it with the backend's `LIVE` response snapshot!
         - Rejects with clear error when `activeProfileId` is null and resets `isSavingState` on API failure.
       - `branchFromCheckpoint` with `activate: true` (default) vs `activate: false`:
         - When `activate: true`, activates the returned branched `state_id`, resets `replaySimTime` to `null`, switches `mode` to `'LIVE'`, clears stale `zoneDetail`/`orderTimeline`/`ordersConfig`, increments `dataRevision`, reconnects WS to branched `state_id`, and refreshes `profiles`.
         - When `activate: false`, creates the branch in `profiles` without changing `activeStateId`, `snapshot`, or WebSocket connection!
         - Resets `isBranchingState` and sets `lastError` on failure.
       - `branchAtTime`: calls `api.branchAtTime` with `target_sim_time` + optional `new_state_name`/`checkpoint_name`, activates branched state, increments `dataRevision`, reconnects WS, and clears `REPLAY` state.
       - `fetchCheckpoints`: updates `checkpoints` for active state and ignores stale responses when profile/state changes mid-flight.
       - `setReplayTimelineOpen` / `toggleReplayTimeline`: toggles `isReplayTimelineOpen` and resets to `false` on `reset()`.
       - WebSocket `onSnapshot` state-switch & replay-exit sync:
         - Incoming WS frame with a new `state_id` updates `activeStateId`, clears `replaySimTime`/`isReplayPlaying`/`zoneDetail`/`orderTimeline`/`ordersConfig`/`timelineData`, increments `dataRevision`, and refreshes timeline/checkpoints/ordersConfig.
         - Incoming WS frame transitioning `mode: 'LIVE'` while store is in `REPLAY` clears `replaySimTime` and `isReplayPlaying`.

    AVOID: Tautological tests that only inspect `useSimStore.setState` values without executing store actions and asserting API calls, cache resets, WebSocket reconnections, and error handling.
    USE: `vi.spyOn(api, ...)` and `MockWebSocketForStore` matching the established patterns in `useSimStore.test.ts`.
  </action>
  <verify>
    cd warehouse_sim/frontend && npx tsc --noEmit && npx vitest run src/store/__tests__/useSimStore.test.ts
  </verify>
  <done>
    All existing and new tests in `useSimStore.test.ts` pass (`0` failures), and `npx tsc --noEmit` exits `0`.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `useSimStore.ts` supports `createNewSavestate`, `loadProfile` (both legacy `(name, stateId)` and options `{ stateId, checkpointId, createNew, newStateName, masterSeed }`), `createCheckpoint`, `branchFromCheckpoint`, `branchAtTime`, `fetchCheckpoints`, and `toggleReplayTimeline` / `setReplayTimelineOpen`.
- [ ] Creating a checkpoint in `REPLAY` mode sends `target_sim_time` and preserves `mode: 'REPLAY'`, `replaySimTime`, and the replay `snapshot`.
- [ ] Branching with `activate: true` clears stale detail/config caches, increments `dataRevision`, reconnects WebSocket to the branched `state_id`, and updates `profiles`; branching with `activate: false` preserves the active state.
- [ ] WebSocket `onSnapshot` syncs `activeStateId` and clears stale caches when backend switches states.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] Zero regressions in existing `useSimStore.test.ts` cases
