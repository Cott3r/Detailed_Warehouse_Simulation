# Phase 3 Research: Frontend Unified Profile/State/Checkpoint Selector & Save/Branch Controls

> **Milestone**: `v7.0` — Branching Checkpoints, Unified Profile/State/Checkpoint Selector & Extended Simulation Statistics  
> **Phase**: `3` (`Frontend Unified Profile/State/Checkpoint Selector & Save/Branch Controls`)  
> **Scope**: Verified Phase 2 backend REST/WebSocket contracts and current React/TypeScript frontend architecture, store, components, and Vitest test suite.  
> **Status**: Complete (all 6 research questions answered with `file:line` citations).

---

## 1. Phase 2 Backend Contracts & WebSocket Semantics

All Phase 2 backend routes are registered on `api_router` (`prefix="/api"`) in `warehouse_sim/backend/routes.py:54` and mounted alongside `ws_router` in `warehouse_sim/backend/main.py:55-56`.

### 1.1 `GET /api/profiles` Hierarchy (`routes.py:102-108`, `runtime.py:1306-1384`, `schemas.py:338-362`)

Returns `list[ProfileWithStatesDTO]` scanning both `config_dir` YAML files and SQLite `SimulationProfile` rows while excluding internal checkpoint snapshot states (`not s.is_checkpoint_snapshot`, `runtime.py:1355-1358`) and sorting states by `(st.created_at, st.state_name)` (`runtime.py:1359`):

- **`ProfileWithStatesDTO`** (`schemas.py:355-362`):
  - `profile_id: Optional[UUID] = None`
  - `profile_name: str`
  - `active_state_id: Optional[UUID] = None`
  - `config_yaml: Optional[str] = None`
  - `saved_states: list[SavedStateItem]`
- **`SavedStateItem`** (`schemas.py:338-352`):
  - `state_id: UUID`, `state_name: str`, `sim_time: float`, `status: SimulationRunStatus`
  - `created_at: datetime`, `updated_at: datetime`
  - `parent_state_id: Optional[UUID] = None`
  - `parent_checkpoint_id: Optional[UUID] = None`
  - `genesis_checkpoint_id: Optional[UUID] = None`
  - `speed_multiplier: float = 1.0`
  - `master_seed: Optional[int] = None`
  - `checkpoints: list[CheckpointSummaryDTO]`
- **`CheckpointSummaryDTO`** (`sim_service.py:131-141`, re-exported in `schemas.py:15`):
  - `checkpoint_id: UUID`, `active_state_id: UUID`, `snapshot_state_id: UUID`
  - `checkpoint_name: str`, `checkpoint_type: CheckpointType` (`"GENESIS" | "AUTO" | "MANUAL"`, `models.py:84-87`)
  - `sim_time: float`, `event_seq_at_snapshot: int`, `state_digest: str`, `created_at: datetime`
  - `parent_checkpoint_id: Optional[UUID] = None`

### 1.2 `POST /api/profiles/load` (`routes.py:110-156`, `schemas.py:43-63`, `runtime.py:275-317`)

- **Request (`LoadProfileRequest`, `schemas.py:43-63`)**:
  - `profile_name: str`
  - `yaml_path: Optional[str] = None` (must resolve inside `registry.config_dir` or HTTP `400`/`404`)
  - `state_id: Optional[UUID] = None`
  - `checkpoint_id: Optional[UUID] = None`
  - `new_state_name: Optional[str] = None`
  - `create_new: bool = False`
  - `master_seed: Optional[int] = None`
  - **Model validator (`schemas.py:54-63`)**: Rejects (`422`) if `state_id` and `checkpoint_id` are both set, or if `create_new=True` with either `state_id` or `checkpoint_id`.
- **Execution semantics (`runtime.py:293-317`)**:
  1. If `checkpoint_id` is provided: validates checkpoint ownership (`validate_checkpoint_belongs_to_profile`, HTTP `404` on mismatch or snapshot state) and calls `manager.branch_from_checkpoint(checkpoint_id, new_state_name=..., activate=True)` — creating a **new branched `SimulationState`**.
  2. Elif `state_id` is provided: validates state ownership (`validate_state_belongs_to_profile`) and calls `manager.resume_state(state_id)`.
  3. Else (`create_new=True` OR neither `state_id` nor `checkpoint_id` provided): creates a brand-new `t = 0.0` genesis state via `manager.create_state(profile_name=..., state_name=new_state_name or f"{profile_name}_{int(time.time())}", master_seed=master_seed)`.
- **Response**: `WarehouseSnapshotPayload` (`recorder.py:215-236`).

### 1.3 Checkpoint, Branching, Control, State, Timeline & Statistics Routes

| Method & Path | Request Schema / Params | Response Schema | Key Semantics & Citations |
|---|---|---|---|
| `GET /api/simulation/{profile_id}/checkpoints` | Query `state_id?: UUID` | `list[CheckpointSummaryDTO]` | Validates `state_id` ownership (`routes.py:384-406`, `runtime.py:319-325`). |
| `POST /api/simulation/{profile_id}/checkpoints` | `CreateCheckpointRequest` (`checkpoint_name?`, `target_sim_time? >= 0`, `state_id?`) (`schemas.py:365-370`) | `CheckpointResponse` (`checkpoint: CheckpointSummaryDTO`, `snapshot: WarehouseSnapshotPayload`) (`schemas.py:373-377`) | Creates `MANUAL` checkpoint at live or historical `target_sim_time`. Auto-pauses if `target_active && is_running` (`sim_service.py:634-636`). Preserves `REPLAY` WS sessions; broadcasts `LIVE` snapshot only to `LIVE` sessions (`runtime.py:327-351`). |
| `POST /api/simulation/{profile_id}/checkpoints/{checkpoint_id}/branch` | Optional `BranchCheckpointRequest` (`new_state_name?`, `activate: bool = True`) (`schemas.py:380-384`) | `BranchStateResponse` (`state: StateSummaryDTO`, `source_checkpoint_id: UUID`, `snapshot: WarehouseSnapshotPayload`) (`schemas.py:397-402`) | Non-destructively branches from `checkpoint_id`; validates ownership (`routes.py:438-466`, `runtime.py:353-382`). If `activate=True`, calls `_finalize_state_switch(snapshot)`. |
| `POST /api/simulation/{profile_id}/states/branch` | `BranchAtTimeRequest` (`target_sim_time: float >= 0`, `new_state_name?`, `checkpoint_name?`, `state_id?`, `activate: bool = True`) (`schemas.py:387-394`) | `BranchStateResponse` (`schemas.py:397-402`) | Creates checkpoint at `target_sim_time` (if needed) and branches non-destructively (`routes.py:469-497`, `runtime.py:384-417`). |
| `POST /api/simulation/{profile_id}/control` | `SimulationControlRequest` (`action`: `'start' \| 'pause' \| 'resume' \| 'step' \| 'save_state' \| 'set_speed' \| 'rewind' \| 'restart' \| 'branch'`, `speed?`, `step_seconds?`, `checkpoint_name?`, `target_sim_time?`, `checkpoint_id?`, `new_state_name?`) (`schemas.py:66-85`) | `WarehouseSnapshotPayload` | `branch` requires **exactly one** of `checkpoint_id` or `target_sim_time` (`runtime.py:484-509`). `rewind`, `restart`, and `branch` invoke `_finalize_state_switch(snapshot)` (`runtime.py:513-516`). |
| `GET /api/simulation/{profile_id}/state` | Query `sim_time?: float >= 0`, `state_id?: UUID` | `WarehouseSnapshotPayload` | `mode = "REPLAY"` when `sim_time` is provided else `"LIVE"` (`routes.py:326-356`). |
| `GET /api/simulation/{profile_id}/timeline` | Query `state_id?: UUID`, `max_points: int = 500` (`10..5000`) | `TimelineResponse` (`recorder.py:263-274`) | Includes `series: list[TimelinePoint]` with all 5 extended stats and `markers: list[TimelineEventMarker]` (`routes.py:359-381`, `recorder.py:1761-1799`). Note: `TimelineEventMarker` contains only `{ sim_time, marker_type, label }` — it does **not** include `checkpoint_id`. |
| `GET /api/simulation/{profile_id}/statistics` | Query `state_id?: UUID`, `sim_time?: float >= 0`, `max_points: int = 500` (`10..5000`) | `SimulationStatisticsResponse` (`schemas.py:405-416`) | Combined current `ExtendedSimulationStatistics` + time-series (`routes.py:500-534`, `runtime.py:419-445`). |

**Error mapping (`routes.py:84-94`)**: `StateNotFoundError`, `CheckpointNotFoundError`, `ProfileNotFoundError` → `404`; `SimulationStateConflictError` → `409`; `ValueError`, `InvalidRewindTargetError` → `422`.

**Extended Snapshot & Statistics Payloads**:
- `WarehouseSnapshotPayload.extended_statistics: ExtendedSimulationStatistics` (`recorder.py:203-212,234-236`): `high_bay_pallets_total`, `high_bay_pallets_by_item`, `scp_reserve_cases_total`, `scp_reserve_cases_by_item`, `active_repacking_stations`, `active_tpos`, `active_picking_stations`.
- `SCPReserveZoneState` (`recorder.py:176-190`) adds `total_cases: int = 0` and `sku_case_counts: Dict[str, int]`.
- `TimelinePoint` (`recorder.py:239-252`) adds the same 7 extended fields (`high_bay_pallets_total`, `high_bay_pallets_by_item`, `scp_reserve_cases_total`, `scp_reserve_cases_by_item`, `active_repacking_stations`, `active_tpos`, `active_picking_stations`).

### 1.4 WebSocket State-Switch Semantics (`runtime.py:98-274`, `websocket.py:21-116`)

- Endpoint `/ws/simulation/{profile_id}?state_id=...` (`websocket.py:21-26`) attaches to `ProfileRunner` (which tracks `runner.manager._active_state_id`).
- `ProfileRunner` tracks `last_broadcast_state_id`, `last_broadcast_sim_time`, `last_broadcast_status`, `last_broadcast_speed` (`runtime.py:98-101,236-250`) so switching/branching into a **paused or `t = 0` state** broadcasts immediately (`runtime.py:109-113`).
- `_finalize_state_switch(snapshot)` (`runtime.py:109-113`) resets every `ClientSession` from `REPLAY` back to `mode = "LIVE"` (`replay_sim_time = None`), clears `last_broadcast_state_id`, and broadcasts the newly active `snapshot` to all connected clients.
- `save_checkpoint` (`runtime.py:327-351`) explicitly does **not** reset `REPLAY` sessions (`runtime.py:334,349-350`), broadcasting only to `LIVE` sessions when saving on the active state.
- `WSClientCommand.action` (`schemas.py:534-540`, `websocket.py:65-108`) supports: `'set_speed' | 'pause' | 'resume' | 'start' | 'step' | 'scrub' | 'live'`.

---

## 2. Frontend TypeScript Types, API Client & WebSocket/Auto-Refresh Hooks

### 2.1 TypeScript Contracts (`warehouse_sim/frontend/src/types/warehouse.ts`)

Currently (`warehouse.ts:211-337`), `warehouse.ts` is missing Phase 2 fields and checkpoint/branch/statistics DTOs:
- `SCPReserveZoneState` (`warehouse.ts:211-222`) lacks `total_cases` and `sku_case_counts`.
- `WarehouseSnapshotPayload` (`warehouse.ts:236-253`) lacks `extended_statistics`.
- `TimelinePoint` (`warehouse.ts:259-264`) lacks the 7 extended statistics fields.
- `CheckpointSummaryDTO` (`warehouse.ts:288-298`) lacks `parent_checkpoint_id?: string | null`.
- `SavedStateItem` (`warehouse.ts:300-308`) lacks `parent_state_id?`, `parent_checkpoint_id?`, `genesis_checkpoint_id?`, `speed_multiplier?`, `master_seed?`.
- `ProfileWithStatesDTO` (`warehouse.ts:310-314`) lacks `profile_id?: string | null` and `active_state_id?: string | null`.
- `LoadProfileRequest` (`warehouse.ts:316-321`) lacks `checkpoint_id?: string | null`, `create_new?: boolean`, `master_seed?: number | null`.
- `SimulationControlRequest` (`warehouse.ts:323-337`) lacks `'restart' | 'branch'` in `action` and lacks `checkpoint_id?: string | null`, `new_state_name?: string | null`.

**Backward-compatibility constraint**: Existing unit tests across 11 frontend test files instantiate literal `WarehouseSnapshotPayload`, `SCPReserveZoneState`, `TimelinePoint`, `ProfileWithStatesDTO`, `SavedStateItem`, and `CheckpointSummaryDTO` fixtures without Phase 2 properties. Therefore:
- Add all new fields on those existing interfaces as **optional (`?`)** (`extended_statistics?`, `total_cases?`, `sku_case_counts?`, `parent_checkpoint_id?`, `parent_state_id?`, `genesis_checkpoint_id?`, `speed_multiplier?`, `master_seed?`, `profile_id?`, `active_state_id?`, and the 7 extended `TimelinePoint` fields).
- Add new exact interfaces for Phase 2 payloads:
  - `ExtendedSimulationStatistics` (`high_bay_pallets_total`, `high_bay_pallets_by_item`, `scp_reserve_cases_total`, `scp_reserve_cases_by_item`, `active_repacking_stations`, `active_tpos`, `active_picking_stations`)
  - `StateSummaryDTO` (mirrors `sim_service.py:114-129`)
  - `CreateCheckpointRequest` (`checkpoint_name?: string | null`, `target_sim_time?: number | null`, `state_id?: string | null`)
  - `CheckpointResponse` (`checkpoint: CheckpointSummaryDTO`, `snapshot: WarehouseSnapshotPayload`)
  - `BranchCheckpointRequest` (`new_state_name?: string | null`, `activate?: boolean`)
  - `BranchAtTimeRequest` (`target_sim_time: number`, `new_state_name?: string | null`, `checkpoint_name?: string | null`, `state_id?: string | null`, `activate?: boolean`)
  - `BranchStateResponse` (`state: StateSummaryDTO`, `source_checkpoint_id: string`, `snapshot: WarehouseSnapshotPayload`)
  - `SimulationStatisticsResponse` (mirrors `schemas.py:405-416`, ready for Phase 3/4 consumption)

### 2.2 REST API Client (`warehouse_sim/frontend/src/services/api.ts`)

Currently (`api.ts:150-359`), `api.ts` exposes `getHealth`, `getProfiles`, `loadProfile`, `controlSimulation`, `getOrdersConfig`, `updateOrdersConfig`, `generateOrders`, `getSimulationState`, `getTimeline`, `getEntityDetail`, `getZoneDetail`, `getOrderTimeline`.

**Additions needed in `api.ts`** (using the existing `request<T>` wrapper so `ApiError` handles `404`/`409`/`422` validation formatting automatically, `api.ts:88-145`):
1. `listCheckpoints(profileId: string, stateId?: string): Promise<CheckpointSummaryDTO[]>` → `GET /simulation/${enc(profileId)}/checkpoints` (+ optional `?state_id=...`)
2. `createCheckpoint(profileId: string, req?: CreateCheckpointRequest): Promise<CheckpointResponse>` → `POST /simulation/${enc(profileId)}/checkpoints` (body `{}` if omitted)
3. `branchFromCheckpoint(profileId: string, checkpointId: string, req?: BranchCheckpointRequest): Promise<BranchStateResponse>` → `POST /simulation/${enc(profileId)}/checkpoints/${enc(checkpointId)}/branch` (body `req ?? {}`)
4. `branchAtTime(profileId: string, req: BranchAtTimeRequest): Promise<BranchStateResponse>` → `POST /simulation/${enc(profileId)}/states/branch`
5. `getStatistics(profileId: string, options?: { stateId?: string; simTime?: number; maxPoints?: number }): Promise<SimulationStatisticsResponse>` → `GET /simulation/${enc(profileId)}/statistics`
6. Export all 5 functions individually and on the `api` object (`api.ts:344-357`).

### 2.3 WebSocket Client & Auto-Refresh Hook (`services/websocket.ts`, `hooks/useSimAutoRefresh.ts`)

- `SimWebSocketClient` (`websocket.ts:30-83`) already passes `state_id` as a query parameter (`resolveWsUrl(profileId, stateId)`) and discriminates `WarehouseSnapshotPayload` vs `WSErrorFrame` (`websocket.ts:116-120`). No wire protocol changes are needed for `SimWebSocketClient` itself.
- `useSimAutoRefresh` (`hooks/useSimAutoRefresh.ts:27-134`) triggers immediate refreshes when `scopeKey` or `dataRevision` changes. Both `ZoneDetailPage.tsx:120` and `OrderTimelinePage.tsx:104` include `activeProfileId` and `activeStateId` in `scopeKey` and pass `dataRevision`, so state switches and branches in the store will refresh detail pages automatically once `activeStateId` and `dataRevision` update.

---

## 3. Zustand Store (`warehouse_sim/frontend/src/store/useSimStore.ts`)

### 3.1 Current Store Mechanics (`useSimStore.ts:27-639`)

- State (`useSimStore.ts:27-57`): tracks `profiles`, `activeProfileId`, `activeStateId`, `snapshot`, WebSocket connection flags (`isConnected`, `isReconnecting`, `reconnectAttempt`), `lastError`, `mode`, `speedMultiplier`, entity/zone/orderTimeline/ordersConfig caches, `isSavingState`, `replaySimTime`, `timelineData`, `isReplayPlaying`, `replaySpeed`, and `dataRevision`.
- `loadProfile(profileName, stateId?)` (`useSimStore.ts:156-194`): calls `api.loadProfile({ profile_name: profileName, state_id: stateId })`, increments `ordersConfigResetSeq` & `ordersConfigFetchSeq`, clears entity/zone/orderTimeline/ordersConfig caches, increments `dataRevision`, connects WebSocket (`connectWebSocket(profileName, snapshot.state_id)`), and triggers `fetchTimeline()` + `fetchOrdersConfig()`.
  - **Note**: `loadProfile` does *not* currently clear `timelineData` or reset `replaySimTime: null` / `isReplayPlaying: false` synchronously before `fetchTimeline()` resolves, nor does it refresh `profiles`.
- `saveState(checkpointName)` (`useSimStore.ts:322-339`): currently calls `api.controlSimulation(activeProfileId, { action: 'save_state', checkpoint_name: checkpointName })`, overwrites `snapshot: updated` unconditionally, and triggers `fetchTimeline()`.
  - **Bug for REPLAY mode**: When creating a historical checkpoint (`target_sim_time`), the backend returns a `LIVE` snapshot at the engine's current live `sim_time` (`test_api_branching_and_statistics.py:303`, `runtime.py:344-351`). Overwriting `snapshot` while `mode === 'REPLAY'` would replace the displayed replay timestamp snapshot with the live snapshot!
- WebSocket `onSnapshot` (`useSimStore.ts:210-219`): currently sets `snapshot`, `isConnected: true`, `isReconnecting: false`, `reconnectAttempt: 0`, `mode: snapshot.mode`, `speedMultiplier: snapshot.speed_multiplier`. It does **not** update `activeStateId` or clear `replaySimTime` if a backend state switch/branch/rewind broadcast switches `snapshot.state_id` or resets `REPLAY` → `LIVE`.

### 3.2 Required Store Additions & Updates

1. **New State Flags**:
   - `checkpoints: CheckpointSummaryDTO[]` (active state checkpoints, refreshed on load/branch/checkpoint creation or derived alongside `timelineData`)
   - `isBranchingState: boolean` (and/or reuse `isSavingState` for save actions)
2. **State-Activation Helper (shared by `loadProfile`, `createNewSavestate`, `branchFromCheckpoint`, `branchAtTime`)**:
   - Apply `snapshot`, `activeProfileId: snapshot.profile_name`, `activeStateId: snapshot.state_id`, `mode: snapshot.mode`, `speedMultiplier: snapshot.speed_multiplier`, `replaySimTime: null`, `isReplayPlaying: false`, `timelineData: null`, clear `selectedEntity*`/`zoneDetail`/`orderTimeline`/`ordersConfig*`, increment `ordersConfigResetSeq` & `ordersConfigFetchSeq`, increment `dataRevision`, reconnect WS (`connectWebSocket(snapshot.profile_name, snapshot.state_id)`), and fetch `fetchTimeline()` + `fetchOrdersConfig()` + `fetchCheckpoints()`.
   - **Important test-safety nuance**: `fetchProfiles()` (`useSimStore.ts:145-154`) rethrows errors and sets `lastError`. Existing `useSimStore.test.ts` tests invoke `loadProfile` without mocking `api.getProfiles`. Any automatic background tree refresh after state creation/branching/checkpointing must use a silent helper (e.g., `refreshProfilesSilently`) or catch errors without mutating `lastError` so existing `loadProfile` tests do not break, while explicit `createNewSavestate` / `createCheckpoint` / `branchFromCheckpoint` / `branchAtTime` actions keep `profiles` up to date!
3. **Required Store Actions**:
   - `loadProfile: (profileName: string, optionsOrStateId?: string | { stateId?: string; checkpointId?: string; createNew?: boolean; newStateName?: string; masterSeed?: number }) => Promise<void>` — preserves existing `(profileName, stateId)` call signature while enabling `createNew` and `checkpointId`.
   - `createNewSavestate: (profileName: string, options?: { newStateName?: string; masterSeed?: number }) => Promise<WarehouseSnapshotPayload>` — calls `api.loadProfile({ profile_name: profileName, create_new: true, new_state_name: ..., master_seed: ... })` and activates the new `t = 0` state + refreshes `profiles`.
   - `createCheckpoint: (options?: { checkpointName?: string; targetSimTime?: number; stateId?: string }) => Promise<CheckpointSummaryDTO>` (plus keep `saveState(checkpointName, targetSimTime?)` delegating to `POST /checkpoints` or compatible with `useSimStore.test.ts:314` — **wait**: `useSimStore.test.ts:314-326` explicitly asserts `saveState('checkpoint-midday')` calls `api.controlSimulation('default_warehouse', { action: 'save_state', checkpoint_name: 'checkpoint-midday' })`! Therefore, keep `saveState` calling `controlSimulation` for backward compatibility, and introduce `createCheckpoint` calling `api.createCheckpoint(...)` for UI checkpoint creation!).
     - In `createCheckpoint`: if `mode === 'REPLAY'` (or `targetSimTime !== undefined`), do **not** overwrite `snapshot` with the returned `LIVE` snapshot; keep the user's current replay `snapshot`/`mode`/`replaySimTime`, and refresh `fetchTimeline()`, `fetchCheckpoints()`, and `profiles`.
   - `branchFromCheckpoint: (checkpointId: string, options?: { newStateName?: string; activate?: boolean }) => Promise<BranchStateResponse>` — calls `api.branchFromCheckpoint(activeProfileId, checkpointId, options)`; when `activate !== false`, applies the activated branched snapshot via the state-activation helper and refreshes `profiles`.
   - `branchAtTime: (targetSimTime: number, options?: { newStateName?: string; checkpointName?: string; stateId?: string; activate?: boolean }) => Promise<BranchStateResponse>` — calls `api.branchAtTime(activeProfileId, { target_sim_time: targetSimTime, ... })`; when `activate !== false`, applies the activated branched snapshot and refreshes `profiles`.
   - `fetchCheckpoints: (stateId?: string) => Promise<void>` — calls `api.listCheckpoints(activeProfileId, stateId ?? activeStateId ?? undefined)`.
4. **WebSocket `onSnapshot` Hardening (`useSimStore.ts:210-219`)**:
   - When `snapshot.state_id !== get().activeStateId`, update `activeStateId: snapshot.state_id`, reset `replaySimTime: null`, `isReplayPlaying: false`, clear stale entity/zone/order/ordersConfig/timeline caches, increment `dataRevision`, and refresh timeline/checkpoints/ordersConfig.
   - When `snapshot.mode === 'LIVE'` and `get().mode === 'REPLAY'`, clear `replaySimTime: null` and `isReplayPlaying: false`.

---

## 4. `ControlHeader.tsx` & Unified Profile / State / Checkpoint Selector

### 4.1 Current Implementation & Styling (`warehouse_sim/frontend/src/components/ControlHeader.tsx`)

- **Container (`ControlHeader.tsx:153-155`)**: `<header className="flex flex-col bg-slate-900 border-b border-slate-800 text-slate-200 select-none shadow-md">`, top control strip `px-4 py-2 flex flex-wrap items-center justify-between gap-3`.
- **Profile Selector (`ControlHeader.tsx:171-204`)**: Currently a native `<select id="profile-select" aria-label="Profile and State Selector" className="bg-slate-950 border border-slate-700 text-slate-200 text-xs rounded px-2.5 py-1.5 ... font-mono">` with `<optgroup label="Profile: {p.profile_name}">` and flat `<option>` items (`{p.profile_name} (Latest / Genesis)` and `↳ {s.state_name} ({s.status})`).
  - Native `<select>` cannot render hierarchical branch badges, seed/sim-time metadata, per-checkpoint branch triggers, or an inline `New Savestate (t=0)` action.
- **Right Actions (`ControlHeader.tsx:314-393`)**: Auto-wave pill, `Generate Orders` button (`bg-slate-800 hover:bg-slate-750 border border-slate-700 ... px-2.5 py-1.5 rounded text-xs`), and telemetry clock + status badge (`getStatusBadgeClass`: emerald `RUNNING`, amber `PAUSED`, blue `SAVED`, purple `COMPLETED`, slate `INITIALIZED`).
- **Secondary Strips (`ControlHeader.tsx:397-462`)**: Primary route navigation (`Overview`, 5 Zones, `Order Timeline`), amber reconnecting banner, red error banner.
- **Modal Convention (`OrderGeneratorModal.tsx:377-421`)**: Dark backdrop `fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/70 backdrop-blur-sm` and card `bg-slate-900 border border-slate-700/80 rounded-xl shadow-2xl` with `role="dialog"` and `aria-modal="true"`.
- **Available `lucide-react` Icons (verified in `node_modules/lucide-react`)**: `GitBranch`, `GitFork`, `Bookmark`, `BookmarkPlus`, `Save`, `Plus`, `PlusCircle`, `ChevronDown`, `ChevronRight`, `History`, `Clock`, `Layers`, `Check`, `X`, `RotateCcw`, `Sparkles`.

### 4.2 Recommended Structure for Unified Selector & Checkpoint Controls

1. **Unified Hierarchical Selector Popover / Dropdown (replacing or upgrading `<select id="profile-select">`)**:
   - **Trigger Button** (`aria-label="Profile and State Selector"`, `aria-expanded`): Displays active profile name, active state name (`snapshot?.state_name`), formatted `sim_time`, and a compact `GitBranch` badge when `activeState.parent_state_id` is present (`Branched`), plus `ChevronDown`.
   - **Popover Panel** (`absolute left-0 top-full mt-1.5 z-40 w-[34rem] max-w-[92vw] max-h-[75vh] overflow-y-auto bg-slate-900 border border-slate-700 rounded-lg shadow-2xl`):
     - **Profile Group Header** (for each `ProfileWithStatesDTO` in `profiles`):
       - Profile name + active indicator + count of saved states.
       - Explicit **"+ New Savestate (t=0)"** button (`Plus` / `Sparkles`) on each profile row, opening an inline creation form (`newStateName` optional input, `masterSeed` optional numeric input, Confirm/Cancel) that calls `createNewSavestate(p.profile_name, { newStateName, masterSeed })`.
     - **Saved States Tree** (within each profile, grouping/indenting child branches underneath their `parent_state_id` or ordering chronologically with explicit parent lineage badge):
       - Each `SavedStateItem` row shows:
         - Clickable state switch button (`loadProfile(p.profile_name, { stateId: s.state_id })`), highlighted with sky border/dot if `s.state_id === activeStateId` (or `p.active_state_id`).
         - **Lineage Badge**: `Root` (slate/emerald) when `parent_state_id == null`, or `Branch ← {parentStateName}` + `@ {parentCheckpointName || t=...}` (`GitBranch`, sky/indigo pill) when `parent_state_id != null`.
         - Metadata: `formatSimTime(s.sim_time)`, status badge (`s.status`), optional `seed: {s.master_seed}` and `{s.speed_multiplier}x`.
       - **Expandable Checkpoints List** (`s.checkpoints`, auto-expanded for active state or toggled via `ChevronRight`/`ChevronDown`):
         - Each `CheckpointSummaryDTO` row shows: `checkpoint_name`, type pill (`GENESIS` / `MANUAL` / `AUTO`), `formatSimTime(c.sim_time)`, parent indicator if `c.parent_checkpoint_id`, child branch count badge (counting states where `st.parent_checkpoint_id === c.checkpoint_id`), and **"Branch"** action button (`GitBranch`) that either calls `branchFromCheckpoint(c.checkpoint_id)` (or `loadProfile(p.profile_name, { checkpointId: c.checkpoint_id })` when branching from another profile!).
         - **Cross-profile branching detail**: Note that `POST /api/simulation/{profile_id}/checkpoints/{checkpoint_id}/branch` requires the `profile_id` runner to already exist (`_require_runner`, `routes.py:449`). In contrast, `POST /api/profiles/load` with `{ profile_name, checkpoint_id }` (`routes.py:133-147`, `runtime.py:293-302`) automatically calls `get_or_create_runner` first — making `loadProfile(p.profile_name, { checkpointId: c.checkpoint_id })` safe even when branching a checkpoint from a **currently unloaded profile**!
2. **Save Checkpoint Control in `ControlHeader.tsx`**:
   - Add a compact **"Save Checkpoint"** button (`BookmarkPlus` / `Save`, e.g., `data-testid="save-checkpoint-btn"`) next to `Generate Orders` in the right action group (`ControlHeader.tsx:365-374`).
   - Clicking opens a lightweight inline popover (or compact input + confirm/cancel) allowing an optional `checkpoint_name` (placeholder `"Checkpoint name (optional)..."`) and displaying the target timestamp (`mode === 'REPLAY' && replaySimTime !== null ? formatSimTime(replaySimTime) : snapshot?.sim_time_formatted`), invoking `createCheckpoint({ checkpointName, targetSimTime: mode === 'REPLAY' ? replaySimTime ?? undefined : undefined })`.
3. **Replay Timeline Toggle (if mounted in `App.tsx`)**:
   - A compact **"Timeline / Replay"** toggle button in `ControlHeader` (e.g., `History` icon + `REPLAY` badge when `mode === 'REPLAY'`) lets users collapse/expand `ReplayTimeline` without shrinking `WarehouseMap` unnecessarily on small screens.

---

## 5. `ReplayTimeline.tsx` Integration & Layout Strategy

### 5.1 Current Structure (`warehouse_sim/frontend/src/components/ReplayTimeline.tsx`)

`ReplayTimeline.tsx` (554 lines) currently consists of three stacked sections:
1. **Top Control Bar (`ReplayTimeline.tsx:214-376`)**:
   - Left: `LIVE STREAM` badge (`mode-live-indicator`) OR `HISTORICAL REPLAY` badge (`mode-replay-indicator`) + `Return to LIVE` button (`return-to-live-btn`).
   - Center: Replay play/pause (`replay-play-pause-btn`), replay speed pills (`0.5x`, `1x`, `5x`, `10x`, `100x`), clock (`current-sim-time-text` / `max-sim-time-text`).
   - Right: In `REPLAY` mode, `Rewind Here` (`rewind-here-btn`) with inline guarded confirmation (`rewind-confirmation-panel`, `confirm-rewind-btn`, `cancel-rewind-btn`), plus `Refresh Timeline` (`refresh-timeline-btn`).
2. **Sparkline Area & Legend (`ReplayTimeline.tsx:379-534`)**:
   - Legend for `SCP Reserve Util %`, `Hours of Supply`, `Target HoS`, and event markers (`Checkpoint`, `Bottleneck`, `PIO Wave`).
   - Responsive SVG (`viewBox="0 0 1000 100"`) with click-to-scrub (`handleSvgClick`), clickable `<g>` event markers (`marker-{type}-{idx}`) calling `scrubToTime(marker.sim_time)`, and amber `playhead-cursor`.
3. **Scrubber Range Input (`ReplayTimeline.tsx:537-549`)**:
   - `<input type="range" data-testid="timeline-scrubber" ... />`.

### 5.2 Integrating Checkpoint Saving, Non-Destructive Branching & Visual Indicators

1. **Correlating Markers with Checkpoints & Branches**:
   - `TimelineResponse.markers` (`recorder.py:1779-1787`) emits `{ sim_time, marker_type: "CHECKPOINT", label }` without `checkpoint_id`.
   - `ReplayTimeline` should read `checkpoints` (or the active `SavedStateItem.checkpoints` from `profiles`) and match/overlay checkpoint metadata (`checkpoint_id`, `checkpoint_type`, `checkpoint_name`, `parent_checkpoint_id`) plus compute branched child states (`profiles` → `saved_states.filter(s => s.parent_checkpoint_id === ckpt.checkpoint_id)`).
   - **Visual Checkpoint/Branch Indicators on the Sparkline**:
     - Keep existing `data-testid="marker-checkpoint-{idx}"` `<g>` elements intact so existing `ReplayTimeline.test.tsx:188,204` marker click-to-scrub tests continue to pass!
     - Enhance `CHECKPOINT` markers that have child branches (e.g., an extra small branch diamond/ring or `GitBranch` SVG badge at the top of the marker line, and richer `<title>` tooltip listing checkpoint type + child branch names).
     - Optionally display a subtle lineage pill in the top bar left area when the active state is itself a branch (`Branched from {parentStateName} @ {t}`).
2. **Non-Cluttering Action Controls in the Top Control Bar (`ReplayTimeline.tsx:320-375`)**:
   - Keep the center playback controls (`Play/Pause`, `REPLAY_SPEEDS`, `timeline-clock`) completely untouched so playback remains clean.
   - On the right action group (`ReplayTimeline.tsx:321-375`):
     - **Save Checkpoint button** (`BookmarkPlus`, available in both `LIVE` and `REPLAY` modes, `data-testid="timeline-save-checkpoint-btn"`): opens a compact inline input bar (similar to the existing `rewind-confirmation-panel` pattern in `ReplayTimeline.tsx:335-360`) to save at `currentScrubTime` (passing `targetSimTime: mode === 'REPLAY' ? currentScrubTime : undefined`), keeping the header clean while inactive!
     - **Branch Here button** (`GitBranch`, visible in `REPLAY` mode, `data-testid="branch-here-btn"`): opens a compact inline confirmation/naming bar (`newStateName` optional) that branches non-destructively at `currentScrubTime` (`branchAtTime(currentScrubTime, ...)`) — styled in sky/indigo (`bg-sky-600/20 border-sky-500/40 text-sky-300`) to contrast clearly against the destructive rose **Rewind Here** button.
     - **Selected Checkpoint Quick-Action Chip** (when a checkpoint marker is clicked or `currentScrubTime` matches an existing checkpoint within tolerance): shows checkpoint name/type + **"Branch from Checkpoint"** button calling `branchFromCheckpoint(ckpt.checkpoint_id)` (plus child branch jump links if branches already exist from that checkpoint).
3. **App Mounting Decision (`App.tsx` vs `App.test.tsx:173,230-235`)**:
   - **Critical Finding**: `ReplayTimeline.tsx` is **not currently mounted** anywhere in `App.tsx` (`App.tsx:51-137`) — it was removed in Milestone `v2.0` Phase 5 (`v2.0-SUMMARY.md:10`), and `App.test.tsx:173,230-235` explicitly asserts `replay-timeline-slot` and `replay-timeline` are NOT rendered.
   - To make `ReplayTimeline` usable for Phase 3 replay checkpointing and branching in the browser, `App.tsx` needs to mount `ReplayTimeline` (for example, either inside a toggleable bottom slot controlled by a store/header toggle so default boot or explicit toggle works cleanly, or as a docked footer slot `<footer id="replay-timeline-slot" data-testid="replay-timeline-slot">` below `<main>`). The Phase 3 plan must decide between always-docked vs toggleable drawer and update `App.test.tsx:173,230-235` accordingly.

---

## 6. Vitest Test Suite Inventory, Mocks & Impact Analysis

There are **20 Vitest test files** under `warehouse_sim/frontend/src/`.

### 6.1 Core Files & Test Coverage Directly Affected by Phase 3

| Test File | Lines | Mocks / Fixtures Used | Assertions to Preserve vs Update |
|---|---|---|---|
| `src/types/__tests__/warehouse.test.ts` | 538 | Literal constructors for `WarehouseSnapshotPayload`, `SCPReserveZoneState`, `TimelineResponse`, `SimulationControlRequest` (`lines 26-267`) | **Preserve** all 8 existing type tests; **add** compile-time + runtime checks for `ExtendedSimulationStatistics`, `LoadProfileRequest` (`create_new`, `checkpoint_id`, `master_seed`), `CreateCheckpointRequest`/`CheckpointResponse`, `BranchCheckpointRequest`/`BranchAtTimeRequest`/`BranchStateResponse`, `SimulationStatisticsResponse`, and lineage fields on `ProfileWithStatesDTO`/`SavedStateItem`/`CheckpointSummaryDTO`. |
| `src/services/__tests__/api.test.ts` | 693 | Stubs `globalThis.fetch`; literal `mockSnapshot` (`lines 31-129`), `mockProfiles` (`lines 161-167`), `SimulationControlRequest` (`lines 214-247`) | **Preserve** all 16 existing tests (including `ApiError` 409 & Pydantic 422 array formatting); **add** tests for `listCheckpoints`, `createCheckpoint`, `branchFromCheckpoint`, `branchAtTime`, `getStatistics`, and extended `loadProfile` bodies (`create_new`, `checkpoint_id`, `master_seed`). |
| `src/services/__tests__/websocket.test.ts` | 339 | `MockWebSocket` (`lines 10-164`), `mockSnapshot` (`lines 5-150`) | **Preserve** all existing tests (`resolveWsUrl` with `state_id`, snapshot vs error framing, reconnect backoff). |
| `src/store/__tests__/useSimStore.test.ts` | 1095 | `MockWebSocketForStore` (`lines 113-157`), `mockSnapshot` (`lines 13-111`), spies on `api.*` (`loadProfile`, `controlSimulation`, `getTimeline`, `getOrdersConfig`, etc.) | **Preserve** all 22 tests (`loadProfile` WS/cache resets, `saveState` calling `controlSimulation`, `dataRevision` increments, `ordersConfig` staleness guards, `selectEntity` `REPLAY` time). **Crucial**: ensure `loadProfile` does NOT break when `api.getProfiles` is unmocked! **Add** tests for `createNewSavestate`, `createCheckpoint` (live vs `REPLAY` snapshot preservation), `branchFromCheckpoint`, `branchAtTime`, `fetchCheckpoints`, and WS `onSnapshot` `state_id` change handling. |
| `src/components/__tests__/ControlHeader.test.tsx` | 602 | `MemoryRouter`, `useSimStore.setState(...)` with `mockProfiles` (`lines 121-140`), `mockSnapshot` (`lines 21-119`), `mockOrdersConfig` (`lines 142-174`) | **Preserve** Play/Pause/Step/Speed/WS-pill/Reconnecting/Error/Generate Orders/Auto-Wave/Primary-Nav tests (`lines 210-601`). **MUST UPDATE** two legacy v2.0 Phase 5 tests: (1) `lines 199-208` asserting `<select>` `HTMLSelectElement` & `"default_warehouse (Latest / Genesis)"` text when upgrading to the hierarchical selector; (2) `lines 299-305` (`does not render Save State button or checkpoint name input form`) once Save Checkpoint control is added. **Add** tests for Profile → Branched States → Checkpoints rendering, lineage badges, `+ New Savestate (t=0)`, Save Checkpoint, and branching from a checkpoint. |
| `src/components/__tests__/ReplayTimeline.test.tsx` | 385 | `useSimStore.setState(...)` with `mockSnapshot` (`lines 12-60`) and `mockTimelineData` (`lines 62-113`), fake timers for replay loop (`lines 325-346`) | **Preserve** all 12 existing tests (`formatSimTime`, clock/mode/speed pills, SVG paths & `marker-checkpoint-0` / `marker-capacity_bottleneck-1` / `marker-pio_wave-2` click-to-scrub, range slider, `return-to-live-btn`, guarded `rewind-here-btn`, `fetchTimeline` on mount). **Add** tests for Save Checkpoint at scrubbed `sim_time`, Branch at scrubbed `sim_time`, Branch from Checkpoint pin, and branch indicator badges. |
| `src/__tests__/App.test.tsx` | 937 | `MemoryRouter`, `useSimStore.setState(...)` with `mockProfiles` (`lines 122-127`), `mockSnapshot` (`lines 22-119`), `ZONE_ROUTES` route tests | **Preserve** boot `fetchProfiles` / `loadProfile`, loading/error fallback, `EntityInspector`, `OrderGeneratorModal`, and all Zone/OrderTimeline route tests (`lines 166-228,237-936`). **MUST REVIEW/UPDATE** `lines 173` and `230-235` (`expect(...replay-timeline-slot / replay-timeline).not.toBeInTheDocument()`) if `ReplayTimeline` becomes mounted by default in `App.tsx` (or keep default collapsed behind a toggle button if `App.test.tsx` should test both collapsed and expanded states). |

### 6.2 Remaining 13 Vitest Test Files (Unaffected if Types Remain Backward-Compatible)

- `src/components/__tests__/EntityInspector.test.tsx` (714 lines)
- `src/components/__tests__/OrderGeneratorModal.test.tsx` (663 lines; mocks `snapshot: {} as WarehouseSnapshotPayload`)
- `src/components/__tests__/TransitCorridor.test.tsx` (565 lines)
- `src/components/__tests__/WarehouseMap.test.tsx` (542 lines; literal `WarehouseSnapshotPayload`)
- `src/components/__tests__/ZoneCard.test.tsx` (581 lines; literal `SCPReserveZoneState`)
- `src/components/orders/__tests__/AutoWaveConfigPanel.test.tsx`
- `src/components/orders/__tests__/ExactOrdersEditor.test.tsx`
- `src/components/zone-detail/__tests__/ZoneDetailViews.test.tsx`
- `src/hooks/__tests__/useSimAutoRefresh.test.ts` (336 lines)
- `src/pages/__tests__/OrderTimelinePage.test.tsx` (883 lines; literal `WarehouseSnapshotPayload`)
- `src/pages/__tests__/ZoneDetailPage.test.tsx` (642 lines; literal `WarehouseSnapshotPayload`)
- `src/utils/__tests__/orderBuilder.test.ts` (430 lines)
- `src/utils/__tests__/orderTimeline.test.ts` (565 lines)

Making all newly added fields on `WarehouseSnapshotPayload`, `SCPReserveZoneState`, `TimelinePoint`, `ProfileWithStatesDTO`, `SavedStateItem`, and `CheckpointSummaryDTO` optional (`?`) guarantees zero type breakage across all 13 of these suites.

---

## 7. Explicit Unknowns / Planning Decisions to Resolve in Phase 3 Plan

1. **`ReplayTimeline` Mounting Mode in `App.tsx`**: Whether `ReplayTimeline` is always docked as a compact footer in `App.tsx` (updating `App.test.tsx:173,230-235`) or mounted behind a collapsible **"Replay & Timeline"** toggle in `ControlHeader` (preserving default collapsed layout while making scrubbing, checkpointing, and branching one click away on any route).
2. **`saveState` vs `createCheckpoint` Naming in `ControlHeader` / `ReplayTimeline`**: `useSimStore.test.ts:314-326` explicitly tests `saveState` calling `api.controlSimulation(..., { action: 'save_state' })`; Phase 3 planning should decide whether to keep `saveState` untouched for legacy test compatibility and route new UI Save Checkpoint buttons through `createCheckpoint` (`POST /api/simulation/{profileId}/checkpoints`), or update `saveState` and its store test to use `POST /checkpoints`.
3. **Branching into an Unloaded Profile**: `POST /api/simulation/{profileId}/checkpoints/{checkpointId}/branch` returns `404` if `{profileId}` has no initialized `ProfileRunner` yet (`routes.py:449`). Planning should ensure cross-profile checkpoint branching in `ControlHeader` routes through `POST /api/profiles/load` (`{ profile_name, checkpoint_id, new_state_name }`) rather than `/checkpoints/{id}/branch` when switching profiles.
