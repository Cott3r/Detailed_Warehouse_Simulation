---
phase: 3
plan: 2
completed_at: 2026-11-20T16:36:26+01:00
duration_minutes: 6
---

# Summary: Plan 3.2 — Zustand Store Support for `t = 0` Savestates, Live/Replay Checkpoints & Non-Destructive Branching

## Results
- 3/3 tasks completed and committed atomically
- Zero TypeScript errors across the frontend (`tsc --noEmit` exit `0`)
- `useSimStore.test.ts` passed (`30/30` tests: all `22` existing tests preserved + `8` new behavioral tests)
- Full frontend Vitest suite passed with zero regressions (`20` test files, `272` tests passed)
- Must-haves confirmed:
  - `warehouse_sim/frontend/src/store/useSimStore.ts` exposes `createNewSavestate`, `createCheckpoint`, `branchFromCheckpoint`, `branchAtTime`, `fetchCheckpoints`, backward-compatible `loadProfile(profileName, optionsOrStateId)`, `saveState(checkpointName)`, and timeline drawer visibility controls (`isReplayTimelineOpen`, `setReplayTimelineOpen`, `toggleReplayTimeline`).
  - `createCheckpoint` in `REPLAY` mode sends `target_sim_time` and preserves `mode: 'REPLAY'`, `replaySimTime`, and the replay `snapshot` instead of replacing them with the backend's `LIVE` response snapshot, while refreshing timeline markers, checkpoints, and `profiles`.
  - Activating a newly created `t = 0` or branched state updates `activeProfileId`, `activeStateId`, `snapshot`, `mode`, `speedMultiplier`, clears stale entity/zone/order/ordersConfig/timeline/checkpoint caches, resets `replaySimTime` and `isReplayPlaying`, increments `dataRevision` and `ordersConfig` sequence guards, reconnects WebSocket with `state_id`, and syncs `profiles` silently without failing when `api.getProfiles` is unmocked; `branchFromCheckpoint(..., { activate: false })` updates `profiles` without modifying active state or WebSocket.
  - WebSocket `onSnapshot` detects `state_id` changes and `REPLAY -> LIVE` transitions to synchronize `activeStateId`, reset replay flags, clear stale caches, bump `dataRevision`, and refresh timeline, checkpoints, orders config, and profiles.

## Tasks Completed
| Task | Description | Commit | Status |
|------|-------------|--------|--------|
| 1 | Refactor state activation, `loadProfile`, `createNewSavestate`, `fetchCheckpoints`, timeline toggle, and WS `onSnapshot` sync in `useSimStore.ts` | `9db58dd` | ✅ |
| 2 | Implement `createCheckpoint`, `branchFromCheckpoint`, and `branchAtTime` actions in `useSimStore.ts` | `c33272b` | ✅ |
| 3 | Add comprehensive behavioral tests in `useSimStore.test.ts` | `1924b1a` | ✅ |

## Deviations Applied
- `[Rule 3 - Blocking]` Deferred importing `BranchStateResponse` in `useSimStore.ts` from Task 1 to Task 2 because `tsconfig.json` enforces `noUnusedLocals: true` and `BranchStateResponse` is first referenced in Task 2.
- `[Rule 1 - Bug]` Added a staleness guard (`resetSeq === ordersConfigResetSeq` + matching `activeProfileId`/`activeStateId`) to `fetchTimeline` so background timeline requests started before a state switch or `reset()` cannot overwrite the new state's `timelineData` or `lastError`.

## Deferred
None.

## Files Changed
- `warehouse_sim/frontend/src/store/useSimStore.ts` — Added `checkpoints`, `isBranchingState`, `isReplayTimelineOpen`, `LoadProfileOptions`, `refreshProfilesSilently`, `createStateSwitchPatch`, `applyActivatedSnapshot`, `executeBranch`, `createNewSavestate`, `fetchCheckpoints`, `setReplayTimelineOpen`, `toggleReplayTimeline`, `createCheckpoint`, `branchFromCheckpoint`, `branchAtTime`, extended `loadProfile`, updated `saveState`, hardened `fetchTimeline`, and upgraded WebSocket `onSnapshot` state-switch / replay-exit handling.
- `warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts` — Preserved all 22 existing store tests and added 8 behavioral tests covering `createNewSavestate`, `loadProfile` checkpoint branching options, `createCheckpoint` (`LIVE` snapshot update vs `REPLAY` snapshot preservation and errors), `branchFromCheckpoint` (`activate: true`, `activate: false`, failure state), `branchAtTime`, `fetchCheckpoints` staleness and silent/non-silent errors, `setReplayTimelineOpen` / `toggleReplayTimeline` / `reset()`, and WebSocket `onSnapshot` `state_id` switch + `REPLAY -> LIVE` transitions (`30/30` passing).

## Verification
- `warehouse_sim/frontend/node_modules/.bin/tsc -p warehouse_sim/frontend/tsconfig.json --noEmit`: ✅ Passed (exit `0`, no errors)
- `npm --prefix warehouse_sim/frontend run test -- src/store/__tests__/useSimStore.test.ts`: ✅ Passed (`1` file, `30` tests passed)
- `npm --prefix warehouse_sim/frontend run test`: ✅ Passed (`20` files, `272` tests passed)
