---
phase: 3
verified: 2026-11-20T16:51:50+01:00
status: passed
score: 15/15 must-haves verified
is_re_verification: false
---

# Phase 3 Verification — Frontend Unified Profile/State/Checkpoint Selector & Save/Branch Controls

## Verification Summary
- **Goal**: Update TypeScript contracts (`warehouse.ts`), API client (`api.ts`), Zustand store (`useSimStore.ts`), `ControlHeader.tsx`, and `ReplayTimeline.tsx` so users can save checkpoints in time, view the full branching hierarchy of profiles, states, and checkpoints in the profile selector, switch between any warehouse/state/checkpoint, branch from a checkpoint in time, or launch a brand-new `t = 0` savestate from any profile.
- **Outcome**: **15/15** must-haves verified with direct codebase inspection, backend-to-frontend wire-contract alignment checks, anti-pattern scans, and live execution of `npm --prefix warehouse_sim/frontend run verify` (`tsc --noEmit`, `vitest run`, `vite build`).

---

## Must-Haves Verification

### Truths

| # | Truth | Status | Evidence |
|---|-------|--------|----------|
| 1 | `warehouse.ts` mirrors all Phase 2 backend DTOs (`ExtendedSimulationStatistics`, `StateSummaryDTO`, `CreateCheckpointRequest`, `CheckpointResponse`, `BranchCheckpointRequest`, `BranchAtTimeRequest`, `BranchStateResponse`, `SimulationStatisticsResponse`) and adds backward-compatible optional fields on `SCPReserveZoneState`, `WarehouseSnapshotPayload`, `TimelinePoint`, `CheckpointSummaryDTO`, `SavedStateItem`, `ProfileWithStatesDTO`, `LoadProfileRequest`, and `SimulationControlRequest`. | ✓ VERIFIED | Verified field-for-field alignment in `warehouse_sim/frontend/src/types/warehouse.ts` (`lines 211-430`) against `warehouse_sim/backend/schemas.py` (`43-86`, `338-417`), `warehouse_sim/src/simulation/recorder.py` (`176-252`), and `warehouse_sim/src/services/sim_service.py` (`114-141`). Covered by `warehouse.test.ts` (`10/10` passing). |
| 2 | All existing Vitest suites compile with zero TypeScript errors because newly added fields on shared snapshot, timeline, and profile fixtures remain optional. | ✓ VERIFIED | `tsc --noEmit` inside `npm --prefix warehouse_sim/frontend run verify` exited `0` with `strict: true`, `noUnusedLocals: true`, `noUnusedParameters: true` (`tsconfig.json`), and all `21` test files (`289` tests) compiled and passed. |
| 3 | REST API client (`src/services/api.ts`) exposes `listCheckpoints`, `createCheckpoint`, `branchFromCheckpoint`, `branchAtTime`, and `getStatistics` individually and on the `api` object matching FastAPI routes and Pydantic schemas, with URI/query encoding and `ApiError` propagation on 404/409/422. | ✓ VERIFIED | Verified wrappers in `warehouse_sim/frontend/src/services/api.ts` (`lines 359-463`) against `warehouse_sim/backend/routes.py` (`lines 384-534`), including `encodeURIComponent` and `simTime !== undefined && simTime !== null` so `sim_time=0` serializes cleanly. Covered by `api.test.ts` (`22/22` passing). |
| 4 | `useSimStore` exposes `createNewSavestate`, `createCheckpoint`, `branchFromCheckpoint`, `branchAtTime`, `fetchCheckpoints`, extended `loadProfile(profileName, optionsOrStateId)`, and timeline drawer visibility (`isReplayTimelineOpen`, `setReplayTimelineOpen`, `toggleReplayTimeline`) while preserving `loadProfile(name, stateId)` and `saveState(checkpointName)` contracts. | ✓ VERIFIED | Verified `SimState`/`SimActions` (`useSimStore.ts:30-135`) and action implementations (`lines 286-408, 569-687`), plus all `30/30` tests passing in `useSimStore.test.ts` (including all 22 legacy tests). |
| 5 | Creating a checkpoint in `REPLAY` mode (or with `targetSimTime`) preserves the user's current `REPLAY` `snapshot`, `mode`, and `replaySimTime` instead of overwriting them with the `LIVE` snapshot returned by `POST /checkpoints`, while refreshing timeline markers, checkpoints, and `profiles`. | ✓ VERIFIED | Verified `shouldApplyLiveSnapshot` guard in `useSimStore.ts:620-635` (only applies `res.snapshot` when `mode === 'LIVE' && resolvedTargetSimTime === undefined` on active state) and behavioral assertions in `useSimStore.test.ts:1332-1378`. |
| 6 | Activating a newly created `t=0` or branched state updates `activeProfileId`, `activeStateId`, `snapshot`, `mode`, `speedMultiplier`, clears stale entity/zone/order/ordersConfig/timeline caches, resets `replaySimTime`/`isReplayPlaying`, increments `dataRevision` and `ordersConfig` sequence guards, reconnects WebSocket with `state_id`, and syncs `profiles` silently; `activate: false` preserves active state/WS. | ✓ VERIFIED | Verified `createStateSwitchPatch`, `applyActivatedSnapshot`, `executeBranch`, `createNewSavestate`, `branchFromCheckpoint`, and `branchAtTime` in `useSimStore.ts:179-257, 335-356, 643-687` and behavioral tests in `useSimStore.test.ts:1100-1684`. |
| 7 | WebSocket `onSnapshot` detects `state_id` changes and `REPLAY -> LIVE` transitions so backend-driven switches/branches synchronize `activeStateId`, reset replay state, clear stale caches, and refresh timeline/checkpoints/ordersConfig/profiles. | ✓ VERIFIED | Verified `stateChanged` and `exitedReplay` branches in `useSimStore.ts:423-466` and tests in `useSimStore.test.ts:1755-1903`. |
| 8 | Users can open the unified Profile/State/Checkpoint selector in `ControlHeader` to view every warehouse profile, saved states with branch lineage badges (`Root` vs `Branch <- parent @ checkpoint`, seed, `sim_time`, status), and expandable checkpoints with type badges and child branch counts. | ✓ VERIFIED | Verified `flattenProfileStateTree`, `StateTreeRow`, `CheckpointRow`, and `ProfileStateSelector` (`ProfileStateSelector.tsx:63-136, 227-465, 646-799`), plus `ProfileStateSelector.test.tsx:280-334`. |
| 9 | Users can create a brand-new `t = 0` genesis savestate (with optional state name and integer master seed) directly from any warehouse profile row in the unified selector. | ✓ VERIFIED | Verified `NewSavestateForm` (`ProfileStateSelector.tsx:154-213`), integer seed validation (`575-605`), and `+ New Savestate (t=0)` row action (`707-736`), tested in `ProfileStateSelector.test.tsx:348-372, 441-475`. |
| 10 | Users can switch to any saved state or non-destructively branch from any checkpoint (routing active-profile branches through `branchFromCheckpoint` and cross-profile branches through `loadProfile({ checkpointId })`). | ✓ VERIFIED | Verified `handleSelectState` (`ProfileStateSelector.tsx:607-618`) and `handleConfirmBranch` (`620-644`), tested in `ProfileStateSelector.test.tsx:336-346, 374-415`. |
| 11 | `ControlHeader` exposes a working Save Checkpoint popover (saving at live time in `LIVE` mode or `replaySimTime` in `REPLAY` mode via `createCheckpoint`) and a `Timeline / Replay` drawer toggle button without regressing existing playback, speed, auto-wave, or navigation controls. | ✓ VERIFIED | Verified `<ProfileStateSelector />` (`ControlHeader.tsx:212`), Save Checkpoint popover (`375-464`), and `toggle-replay-timeline-btn` (`533-554`). All `21/21` tests in `ControlHeader.test.tsx` pass. |
| 12 | `ReplayTimeline` allows users to save checkpoints at live time or scrubbed replay time (`createCheckpoint`), non-destructively branch at any scrubbed replay timestamp (`Branch Here` -> `branchAtTime`) alongside guarded `Rewind Here`, and inspect/branch/jump from checkpoint markers. | ✓ VERIFIED | Verified mutually exclusive `activeActionPanel` (`ReplayTimeline.tsx:78-80, 558-719`) and contextual `selected-checkpoint-bar` (`735-796`), plus scope-aware timeline re-fetch (`88-101`). Tested in `ReplayTimeline.test.tsx:398-633`. |
| 13 | Checkpoint markers with child branches display visual branch badges and tooltips on the SVG sparkline while preserving existing `marker-checkpoint-{idx}` test IDs and click-to-scrub behavior. | ✓ VERIFIED | Verified `markerCoords` correlation and `<polygon data-testid="marker-branch-badge-{idx}">` + `<title>` tooltips (`ReplayTimeline.tsx:310-329, 904-972`), tested in `ReplayTimeline.test.tsx:187-227, 505-611`. |
| 14 | `App.tsx` mounts `ReplayTimeline` inside a collapsible footer slot (`replay-timeline-slot`) opened via `ControlHeader`'s `Timeline / Replay` toggle or automatically when `mode === 'REPLAY'`, preserving full-height default `LIVE` layout and existing route behavior. | ✓ VERIFIED | Verified `showReplayTimeline = snapshot !== null && (isReplayTimelineOpen || mode === 'REPLAY')` and `<footer id="replay-timeline-slot">` in `App.tsx:26-27, 139-147`. Tested in `App.test.tsx:236-241, 944-1027` (`26/26` passing). |
| 15 | Full Phase 3 frontend verification (`tsc --noEmit`, entire Vitest suite across all test files, and `vite build`) passes with zero errors. | ✓ VERIFIED | `npm --prefix warehouse_sim/frontend run verify` passed: `tsc --noEmit` (exit `0`), `vitest run` (`21` files, `289` tests passed), `vite build` (`1521` modules transformed, built in `1.82s`). |

---

## Wire-Contract Alignment (`frontend` vs `backend`)

| Frontend Symbol / Wrapper | Backend Counterpart | Alignment Check |
|---|---|---|
| `ExtendedSimulationStatistics` (`warehouse.ts:238-246`) | `ExtendedSimulationStatistics` (`recorder.py:203-212`) | Exact 7 fields (`high_bay_pallets_total`, `high_bay_pallets_by_item`, `scp_reserve_cases_total`, `scp_reserve_cases_by_item`, `active_repacking_stations`, `active_tpos`, `active_picking_stations`). |
| `SCPReserveZoneState` (`warehouse.ts:211-224`) | `SCPReserveZoneState` (`recorder.py:176-190`) | Adds optional `total_cases` and `sku_case_counts`. |
| `WarehouseSnapshotPayload` (`warehouse.ts:248-266`) | `WarehouseSnapshotPayload` (`recorder.py:215-236`) | Adds optional `extended_statistics`. |
| `TimelinePoint` (`warehouse.ts:272-284`) | `TimelinePoint` (`recorder.py:239-252`) | Adds optional 7 extended series fields matching `TimelinePoint`. |
| `CheckpointSummaryDTO`, `StateSummaryDTO` (`warehouse.ts:308-336`) | `CheckpointSummaryDTO`, `StateSummaryDTO` (`sim_service.py:114-141`) | Exact field names, types, and nullability (`parent_checkpoint_id`, `parent_state_id`, `genesis_checkpoint_id`, `master_seed`, `speed_multiplier`, etc.). |
| `SavedStateItem`, `ProfileWithStatesDTO` (`warehouse.ts:338-359`) | `SavedStateItem`, `ProfileWithStatesDTO` (`schemas.py:338-363`) | Exact field match including `profile_id`, `active_state_id`, lineage IDs, `speed_multiplier`, `master_seed`. |
| `LoadProfileRequest`, `SimulationControlRequest` (`warehouse.ts:361-388`) | `LoadProfileRequest`, `SimulationControlRequest` (`schemas.py:43-86`) | Exact field match including `checkpoint_id`, `create_new`, `master_seed`, `new_state_name`, `'restart' \| 'branch'`. |
| `CreateCheckpointRequest`, `CheckpointResponse`, `BranchCheckpointRequest`, `BranchAtTimeRequest`, `BranchStateResponse`, `SimulationStatisticsResponse` (`warehouse.ts:390-430`) | `schemas.py:365-417` | Exact field names, optionality, and nullability across all 6 DTOs. |
| `listCheckpoints` (`api.ts:359-371`) | `GET /api/simulation/{profile_id}/checkpoints` (`routes.py:384-406`) | Matches path, `state_id` query param, and `CheckpointSummaryDTO[]` response. |
| `createCheckpoint` (`api.ts:376-387`) | `POST /api/simulation/{profile_id}/checkpoints` (`routes.py:409-435`) | Matches path, `CreateCheckpointRequest` JSON body, and `CheckpointResponse`. |
| `branchFromCheckpoint` (`api.ts:392-404`) | `POST /api/simulation/{profile_id}/checkpoints/{checkpoint_id}/branch` (`routes.py:438-466`) | Matches path, `BranchCheckpointRequest` JSON body, and `BranchStateResponse`. |
| `branchAtTime` (`api.ts:409-420`) | `POST /api/simulation/{profile_id}/states/branch` (`routes.py:469-497`) | Matches path, `BranchAtTimeRequest` JSON body, and `BranchStateResponse`. |
| `getStatistics` (`api.ts:425-443`) | `GET /api/simulation/{profile_id}/statistics` (`routes.py:500-534`) | Matches path, `state_id`/`sim_time` (`0` preserved)/`max_points` query params, and `SimulationStatisticsResponse`. |

---

## Artifacts (Existence, Substantive, Wired)

| Path | Exists | Substantive | Wired |
|------|--------|-------------|-------|
| `warehouse_sim/frontend/src/types/warehouse.ts` | ✓ | ✓ (661 lines, zero stubs) | ✓ Imported by `api.ts`, `useSimStore.ts`, `ProfileStateSelector.tsx`, `ControlHeader.tsx`, `ReplayTimeline.tsx`, and test suites |
| `warehouse_sim/frontend/src/services/api.ts` | ✓ | ✓ (465 lines, uses `request<T>` & `encodeURIComponent`) | ✓ Consumed by `useSimStore.ts` (`loadProfile`, `listCheckpoints`, `createCheckpoint`, `branchFromCheckpoint`, `branchAtTime`) |
| `warehouse_sim/frontend/src/store/useSimStore.ts` | ✓ | ✓ (1003 lines, stale guards, WS sync, replay preservation) | ✓ Consumed by `App.tsx`, `ControlHeader.tsx`, `ProfileStateSelector.tsx`, `ReplayTimeline.tsx` |
| `warehouse_sim/frontend/src/components/ProfileStateSelector.tsx` | ✓ | ✓ (800 lines, DFS tree, lineage badges, seed validation, cross-profile routing) | ✓ Rendered by `ControlHeader.tsx:212` |
| `warehouse_sim/frontend/src/components/ControlHeader.tsx` | ✓ | ✓ (592 lines, Save Checkpoint popover + Replay toggle + preserved nav/playback/auto-wave) | ✓ Rendered by `App.tsx:60` |
| `warehouse_sim/frontend/src/components/ReplayTimeline.tsx` | ✓ | ✓ (1014 lines, Save Checkpoint, Branch Here, marker branch badges, contextual bar) | ✓ Rendered by `App.tsx:145` |
| `warehouse_sim/frontend/src/App.tsx` | ✓ | ✓ (155 lines, collapsible `replay-timeline-slot`) | ✓ Entry shell wired to store + router + timeline drawer |
| `warehouse_sim/frontend/src/types/__tests__/warehouse.test.ts` | ✓ | ✓ (10 tests) | ✓ Executed in `vitest run` (`10/10` pass) |
| `warehouse_sim/frontend/src/services/__tests__/api.test.ts` | ✓ | ✓ (22 tests) | ✓ Executed in `vitest run` (`22/22` pass) |
| `warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts` | ✓ | ✓ (30 tests) | ✓ Executed in `vitest run` (`30/30` pass) |
| `warehouse_sim/frontend/src/components/__tests__/ProfileStateSelector.test.tsx` | ✓ | ✓ (8 tests) | ✓ Executed in `vitest run` (`8/8` pass) |
| `warehouse_sim/frontend/src/components/__tests__/ControlHeader.test.tsx` | ✓ | ✓ (21 tests) | ✓ Executed in `vitest run` (`21/21` pass) |
| `warehouse_sim/frontend/src/components/__tests__/ReplayTimeline.test.tsx` | ✓ | ✓ (17 tests) | ✓ Executed in `vitest run` (`17/17` pass) |
| `warehouse_sim/frontend/src/__tests__/App.test.tsx` | ✓ | ✓ (26 tests) | ✓ Executed in `vitest run` (`26/26` pass) |

---

## Key Links

| From | To | Via | Status |
|---|---|---|---|
| `ControlHeader.tsx` | `ProfileStateSelector.tsx` | `<ProfileStateSelector />` (`line 212`) | ✓ WIRED |
| `ProfileStateSelector.tsx` | `useSimStore.ts` | `loadProfile`, `createNewSavestate`, `branchFromCheckpoint`, `fetchProfiles` | ✓ WIRED |
| `ControlHeader.tsx` | `useSimStore.ts` | `createCheckpoint` (Save Checkpoint popover), `toggleReplayTimeline` (Timeline button) | ✓ WIRED |
| `ReplayTimeline.tsx` | `useSimStore.ts` | `createCheckpoint`, `branchAtTime`, `branchFromCheckpoint`, `loadProfile`, `fetchTimeline` | ✓ WIRED |
| `App.tsx` | `ReplayTimeline.tsx` | `showReplayTimeline` -> `<footer id="replay-timeline-slot"><ReplayTimeline /></footer>` | ✓ WIRED |
| `useSimStore.ts` | `api.ts` | `loadProfile`, `listCheckpoints`, `createCheckpoint`, `branchFromCheckpoint`, `branchAtTime` | ✓ WIRED |
| `useSimStore.ts` | `SimWebSocketClient` | `connectWebSocket(profileId, stateId)` + `onSnapshot` `stateChanged`/`exitedReplay` sync | ✓ WIRED |

---

## Empirical Command Output

1. **`npm --prefix warehouse_sim/frontend run verify`** (`tsc --noEmit && vitest run && vite build`):
   - `Command exited with code 0.`
   - `tsc --noEmit`: passed (0 errors).
   - `vitest run`: `Test Files  21 passed (21)`, `Tests  289 passed (289)` in `4.23s`.
   - `vite build`: `✓ 1521 modules transformed.`, `dist/index.html 0.56 kB`, `dist/assets/index-DFKIu9Ox.css 46.69 kB`, `dist/assets/index-ZmWjwMIt.js 459.70 kB`, `✓ built in 1.82s`.
2. **Anti-pattern scans**:
   - `grep -rnE "TODO|FIXME|XXX|HACK|coming soon|lorem ipsum" warehouse_sim/frontend/src` -> `exit 1` (0 matches).
   - `grep -rnE "console\.log|onClick=\{?\(\) => \{\}\}?|switch to" ...` across all Phase 3 source files -> `exit 1` (0 matches).
3. **Working-tree integrity**:
   - `git status --short` confirmed zero modifications to backend files or `warehouse_sim/src/data/warehouse_sim.db*` by this verification.

---

## Anti-Patterns Found
None (0 blockers, 0 warnings). Only pre-existing React Router v6 future-flag `console.warn` messages appear in `jsdom` `stderr` during routed component tests.

---

## Human Verification Needed
1. **Visual Layout & Popover Overflow Review**: Open the running Vite dev UI in a real browser and verify `ProfileStateSelector` (`w-[34rem] max-w-[92vw]`), `ControlHeader` Save Checkpoint popover (`w-80`), and `ReplayTimeline` collapsible footer drawer fit cleanly on desktop and narrower viewports without clipping or overlapping `WarehouseMap`. (Covered as part of Phase 4 live verification.)
2. **Live FastAPI + WebSocket Round-Trip**: Exercise `+ New Savestate (t=0)`, Save Checkpoint in `LIVE` and `REPLAY` modes, `Branch Here`, cross-profile checkpoint branching, and `Branch from Checkpoint` against the live backend server. (Covered in Phase 4 end-to-end verification.)

---

## Verdict
**PASS** — All 15/15 Phase 3 must-haves are verified empirically in the codebase and pass `tsc --noEmit`, `vitest run` (`21` files / `289` tests), and `vite build` with complete wire-contract alignment to `warehouse_sim/backend/schemas.py` and `warehouse_sim/backend/routes.py`.
