---
phase: 3
plan: 3
completed_at: 2026-11-20T16:43:03+01:00
duration_minutes: 6
---

# Summary: Plan 3.3 — Unified Profile/State/Checkpoint Selector & Save Checkpoint Controls in `ControlHeader`

## Results
- 3/3 tasks completed and committed atomically
- Zero TypeScript errors across the frontend (`npx tsc --noEmit` exit `0`)
- Targeted component suites passed (`2` files, `29` tests passed: `8/8` in `ProfileStateSelector.test.tsx`, `21/21` in `ControlHeader.test.tsx`)
- Full frontend Vitest suite passed with zero regressions (`21` test files, `281` tests passed)
- Must-haves confirmed:
  - `ProfileStateSelector.tsx` renders the unified hierarchical Profile → Saved State tree → Checkpoint selector with `Root` vs `Branch <- parent @ checkpoint` lineage badges, indentation clamping (`<= 4` levels), seed & formatted `sim_time` metadata, expandable checkpoint accordions (`GENESIS`/`MANUAL`/`AUTO` pills and child branch counts), inline `+ New Savestate (t=0)` creation with optional state name and integer master seed validation, and per-checkpoint branching (routing active-profile branches via `branchFromCheckpoint` and cross-profile/unloaded branches via `loadProfile({ checkpointId })`).
  - `ControlHeader.tsx` integrates `<ProfileStateSelector />`, a Save Checkpoint button + popover calling `createCheckpoint` (respecting `LIVE` time vs `REPLAY` `replaySimTime`), and a `Timeline / Replay` toggle button calling `toggleReplayTimeline` with an active `REPLAY` badge when in replay mode, while keeping all playback, speed, auto-wave, connection pill, and navigation controls intact.
  - `ProfileStateSelector.test.tsx` and updated `ControlHeader.test.tsx` pass all behavioral RTL assertions.

## Tasks Completed
| Task | Description | Commit | Status |
|------|-------------|--------|--------|
| 1 | Create unified hierarchical `ProfileStateSelector` component | `c3d78a9` | ✅ |
| 2 | Integrate `ProfileStateSelector`, Save Checkpoint popover, and Timeline toggle into `ControlHeader.tsx` | `830d356` | ✅ |
| 3 | Add behavioral Vitest tests for `ProfileStateSelector` and update/extend `ControlHeader.test.tsx` | `e6e5889` | ✅ |

## Deviations Applied
None — executed as planned.

## Deferred
None.

## Files Changed
- `warehouse_sim/frontend/src/components/ProfileStateSelector.tsx` — Created modular hierarchical selector component with `flattenProfileStateTree` DFS lineage builder, `RUN_STATUS_BADGE_CLASSES` shared status badge map, trigger button with active `Branched` badge, outside-click/Escape dismissal, `+ New Savestate (t=0)` inline form with integer seed validation, state switch actions, expandable checkpoint accordions with branch count badges, and active-profile vs cross-profile checkpoint branching.
- `warehouse_sim/frontend/src/components/ControlHeader.tsx` — Replaced native `<select id="profile-select">` with `<ProfileStateSelector />`, reused `RUN_STATUS_BADGE_CLASSES`, added the Save Checkpoint trigger + anchored popover wired to `createCheckpoint` (`LIVE` and `REPLAY` `replaySimTime` support), and added `toggle-replay-timeline-btn` on the right edge of `<nav data-testid="primary-nav">`.
- `warehouse_sim/frontend/src/components/__tests__/ProfileStateSelector.test.tsx` — Created 8 behavioral RTL tests covering trigger display + `active-branch-badge`, popover hierarchy + lineage badges + branch counts, state switching, `t=0` savestate creation + integer seed validation + empty-profiles fallback, active-profile `branchFromCheckpoint`, cross-profile `loadProfile({ checkpointId })`, and Escape/outside-click dismissal.
- `warehouse_sim/frontend/src/components/__tests__/ControlHeader.test.tsx` — Updated legacy selector and Save State assertions and added behavioral tests for unified selector trigger/popover, `LIVE` & `REPLAY` Save Checkpoint popover submissions via `createCheckpoint`, and `toggle-replay-timeline-btn` toggle + `REPLAY` badge while preserving all existing playback, speed, auto-wave, and navigation tests.

## Verification
- `env -C warehouse_sim/frontend npx tsc --noEmit`: ✅ Passed (exit `0`, no errors)
- `env -C warehouse_sim/frontend npx vitest run src/components/__tests__/ProfileStateSelector.test.tsx src/components/__tests__/ControlHeader.test.tsx`: ✅ Passed (`2` files, `29` tests passed)
- `env -C warehouse_sim/frontend npx vitest run src/__tests__/App.test.tsx`: ✅ Passed (`1` file, `23` tests passed)
- `npm --prefix warehouse_sim/frontend run test`: ✅ Passed (`21` files, `281` tests passed)
