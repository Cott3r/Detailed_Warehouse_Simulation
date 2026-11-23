---
phase: 3
plan: 4
wave: 4
depends_on:
  - "03"
files_modified:
  - warehouse_sim/frontend/src/components/ReplayTimeline.tsx
  - warehouse_sim/frontend/src/components/__tests__/ReplayTimeline.test.tsx
  - warehouse_sim/frontend/src/App.tsx
  - warehouse_sim/frontend/src/__tests__/App.test.tsx
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "ReplayTimeline allows users to save checkpoints at live time or scrubbed replay time (createCheckpoint), non-destructively branch at any scrubbed replay timestamp (Branch Here -> branchAtTime) alongside guarded Rewind Here, and inspect/branch/jump from checkpoint markers on the sparkline."
    - "Checkpoint markers with child branches display visual branch badges and tooltips on the SVG sparkline while preserving existing marker-checkpoint-{idx} test IDs and click-to-scrub behavior."
    - "App.tsx mounts ReplayTimeline inside a collapsible footer slot (replay-timeline-slot) opened via ControlHeader's Timeline / Replay toggle or automatically when mode === 'REPLAY', preserving full-height default LIVE layout and existing route behavior."
    - "Full Phase 3 frontend verification (tsc --noEmit, entire Vitest suite across all test files, and vite build) passes with zero errors or warnings."
  artifacts:
    - "warehouse_sim/frontend/src/components/ReplayTimeline.tsx updated with Save Checkpoint, Branch Here, checkpoint marker branch badges, contextual checkpoint action strip, and branch lineage badge."
    - "warehouse_sim/frontend/src/App.tsx updated to mount ReplayTimeline conditionally in replay-timeline-slot."
    - "warehouse_sim/frontend/src/components/__tests__/ReplayTimeline.test.tsx and warehouse_sim/frontend/src/__tests__/App.test.tsx cover all new interactions and pass alongside all existing tests."
---

# Plan 3.4: `ReplayTimeline` Save/Branch Controls, `App.tsx` Integration & Full Phase 3 Verification

## Objective
Add Save Checkpoint, non-destructive `Branch Here`, checkpoint branch indicators, and contextual checkpoint branching/jump controls to `ReplayTimeline.tsx`; mount `ReplayTimeline` in `App.tsx` via the collapsible timeline drawer controlled from `ControlHeader` (and auto-shown in `REPLAY` mode); and run full `tsc --noEmit`, `vitest run`, and `vite build` verification across the entire frontend.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/ROADMAP.md`
- `.gsd/phases/3/RESEARCH.md`
- `warehouse_sim/frontend/src/store/useSimStore.ts`
- `warehouse_sim/frontend/src/components/ReplayTimeline.tsx`
- `warehouse_sim/frontend/src/components/__tests__/ReplayTimeline.test.tsx`
- `warehouse_sim/frontend/src/App.tsx`
- `warehouse_sim/frontend/src/__tests__/App.test.tsx`

## Tasks

<task type="auto">
  <name>Add Save Checkpoint, Branch Here, and checkpoint branch indicators to ReplayTimeline.tsx and test in ReplayTimeline.test.tsx</name>
  <files>
    warehouse_sim/frontend/src/components/ReplayTimeline.tsx
    warehouse_sim/frontend/src/components/__tests__/ReplayTimeline.test.tsx
  </files>
  <action>
    Enhance `warehouse_sim/frontend/src/components/ReplayTimeline.tsx` with non-cluttering checkpoint saving, non-destructive timestamp branching (`Branch Here`), checkpoint-to-branch visual correlation on the SVG sparkline, and a contextual checkpoint quick-action bar, then add comprehensive behavioral tests in `ReplayTimeline.test.tsx`.

    Steps:
    1. In `warehouse_sim/frontend/src/components/ReplayTimeline.tsx`:
       - Subscribe to `profiles`, `activeProfileId`, `activeStateId`, `checkpoints`, `isSavingState`, `isBranchingState`, `createCheckpoint`, `branchFromCheckpoint`, `branchAtTime`, `loadProfile` from `useSimStore()`.
       - Fix `hasFetchedTimeline` reset when `[activeProfileId, activeStateId]` changes so switching or branching states while `ReplayTimeline` is mounted automatically fetches the new state's timeline once `timelineData` resets to `null`.
       - Correlate checkpoints & branch lineage:
         - Resolve `activeProfile` from `profiles`, `activeState` from `activeProfile?.saved_states`, and `resolvedCheckpoints = checkpoints.length > 0 ? checkpoints : (activeState?.checkpoints ?? [])`.
         - Build `branchesByCheckpointId: Map<string, SavedStateItem[]>` from `activeProfile?.saved_states` where `s.parent_checkpoint_id` is present.
         - Find `parentState` if `activeState?.parent_state_id` is set, and display a subtle lineage pill (`data-testid="timeline-branch-lineage-pill"`, `GitBranch` icon + `Branch <- {parentState?.state_name ?? activeState.parent_state_id.slice(0, 8)}`) in the left status area of the top control bar.
         - Correlate each `CHECKPOINT` `TimelineEventMarker` to a matching `CheckpointSummaryDTO` (`Math.abs(c.sim_time - m.sim_time) < 0.05`, preferring matching `checkpoint_name`).
       - Mutually exclusive compact inline panels in the right action group (`activeActionPanel: 'none' | 'save' | 'branch' | 'rewind'`):
         - **Save Checkpoint button** (`data-testid="timeline-save-checkpoint-btn"`, `BookmarkPlus` icon, available in BOTH `LIVE` and `REPLAY` modes): opens `data-testid="timeline-save-checkpoint-panel"` with input `data-testid="timeline-checkpoint-name-input"` (placeholder `"Checkpoint name (optional)..."`), target time label `At {formatSimTime(currentScrubTime)}`, Confirm (`data-testid="confirm-timeline-save-checkpoint-btn"`, disabled while `isSavingState`) calling `await createCheckpoint({ checkpointName: trimmed || undefined, targetSimTime: mode === 'REPLAY' ? currentScrubTime : undefined })`, and Cancel (`data-testid="cancel-timeline-save-checkpoint-btn"`).
         - **Branch Here button** (`data-testid="branch-here-btn"`, `GitBranch` icon, visible in `REPLAY` mode alongside rose `Rewind Here` button, styled in sky/indigo `bg-sky-600/20 border-sky-500/40 text-sky-300`): opens `data-testid="branch-confirmation-panel"` displaying `Branch at {formatSimTime(currentScrubTime)}?`, optional new state name input `data-testid="branch-state-name-input"`, Confirm (`data-testid="confirm-branch-btn"`, disabled while `isBranchingState`) calling `await branchAtTime(currentScrubTime, { newStateName: trimmed || undefined })`, and Cancel (`data-testid="cancel-branch-btn"`).
         - Keep existing `rewind-here-btn`, `rewind-confirmation-panel`, `confirm-rewind-btn`, `cancel-rewind-btn` test IDs and text (`Rollback to {formatSimTime(currentScrubTime)}?`) intact!
       - **SVG Sparkline Marker & Contextual Quick-Action Strip**:
         - Preserve `data-testid={`marker-${marker.marker_type.toLowerCase()}-${idx}`}` on every marker `<g>` so existing click-to-scrub tests work unchanged.
         - When a `CHECKPOINT` marker has correlated `childBranches.length > 0`, render a crisp indigo/sky diamond indicator near the top of the marker (`data-testid={`marker-branch-badge-${idx}`}`) and include branch names in `<title>`.
         - Track `selectedCheckpointId` (set when clicking a `CHECKPOINT` marker, or auto-matched when `currentScrubTime` sits within `0.05s` of an existing checkpoint in `resolvedCheckpoints`). When a checkpoint matches and `activeActionPanel === 'none'`, render a slim contextual strip (`data-testid="selected-checkpoint-bar"`) showing checkpoint name, type badge, **"Branch from Checkpoint"** button (`data-testid="branch-from-checkpoint-btn"` calling `await branchFromCheckpoint(ckpt.checkpoint_id)`), and clickable jump pills (`data-testid={`jump-branch-${child.state_id}`}` calling `await loadProfile(activeProfileName, child.state_id)`) for existing child branches!
    2. In `warehouse_sim/frontend/src/components/__tests__/ReplayTimeline.test.tsx`:
       - Keep all 12 existing tests untouched and passing.
       - Add behavioral tests covering:
         - Saving a checkpoint in `LIVE` mode (`timeline-save-checkpoint-btn` -> input -> `confirm-timeline-save-checkpoint-btn` calls `createCheckpoint({ checkpointName: 'Live Snapshot', targetSimTime: undefined })`).
         - Saving a historical checkpoint in `REPLAY` mode at `replaySimTime = 160` calls `createCheckpoint({ checkpointName: 'Before Bottleneck', targetSimTime: 160 })`.
         - Clicking `Branch Here` in `REPLAY` mode (`branch-here-btn`), entering `"Counterfactual A"`, and confirming calls `branchAtTime(160, { newStateName: 'Counterfactual A' })` (and Cancel resets panel without calling `branchAtTime`).
         - Correlating `CHECKPOINT` marker with `CheckpointSummaryDTO` & child branch state renders `marker-branch-badge-0`, `timeline-branch-lineage-pill`, and clicking the checkpoint marker opens `selected-checkpoint-bar` where `branch-from-checkpoint-btn` calls `branchFromCheckpoint(ckpt.checkpoint_id)` and `jump-branch-*` calls `loadProfile(...)`.

    AVOID: Renaming or removing `marker-checkpoint-{idx}`, `rewind-confirmation-panel`, `confirm-rewind-btn`, `cancel-rewind-btn`, or `Rollback to HH:MM:SS?`, because `ReplayTimeline.test.tsx` asserts those exact hooks.
    USE: Mutually exclusive inline panels (`activeActionPanel`) so Save Checkpoint, Branch Here, and Rewind Here never stack or crowd the top control bar simultaneously.
  </action>
  <verify>
    cd warehouse_sim/frontend && npx tsc --noEmit && npx vitest run src/components/__tests__/ReplayTimeline.test.tsx
  </verify>
  <done>
    `ReplayTimeline.tsx` implements live/replay Save Checkpoint, `Branch Here`, branch lineage pill, SVG branch badges, and contextual checkpoint branch/jump bar, and all existing + new `ReplayTimeline.test.tsx` tests pass.
  </done>
</task>

<task type="auto">
  <name>Mount collapsible ReplayTimeline drawer in App.tsx, update App.test.tsx, and run full frontend verify</name>
  <files>
    warehouse_sim/frontend/src/App.tsx
    warehouse_sim/frontend/src/__tests__/App.test.tsx
  </files>
  <action>
    Wire `ReplayTimeline` into `warehouse_sim/frontend/src/App.tsx` as a collapsible bottom drawer opened via `ControlHeader`'s `toggle-replay-timeline-btn` or automatically when `mode === 'REPLAY'`, update `warehouse_sim/frontend/src/__tests__/App.test.tsx`, and verify the entire frontend build and test suite.

    Steps:
    1. In `warehouse_sim/frontend/src/App.tsx`:
       - Import `ReplayTimeline` from `'./components/ReplayTimeline'`.
       - Read `mode` and `isReplayTimelineOpen` from `useSimStore()`.
       - Compute `showReplayTimeline = snapshot !== null && (isReplayTimelineOpen || mode === 'REPLAY')`.
       - Directly below the `<div className="flex-1 flex overflow-hidden relative">...</div>` workspace container (and above `<OrderGeneratorModal />`), conditionally render:
         ```tsx
         {showReplayTimeline && (
           <footer
             id="replay-timeline-slot"
             data-testid="replay-timeline-slot"
             className="shrink-0 z-20"
           >
             <ReplayTimeline />
           </footer>
         )}
         ```
    2. In `warehouse_sim/frontend/src/__tests__/App.test.tsx`:
       - In `beforeEach`, include `isReplayTimelineOpen: false`, `checkpoints: []`, `isBranchingState: false` in `useSimStore.setState({...})` so drawer state never leaks across tests, and verify existing tests (`App.test.tsx:166-174` and `230-235` checking `replay-timeline-slot` is closed in default `LIVE` boot) remain true!
       - Add behavioral integration tests inside `App.test.tsx`:
         - Clicking `toggle-replay-timeline-btn` in `ControlHeader` opens `replay-timeline-slot` and renders `replay-timeline` (`ReplayTimeline`); clicking it again closes `replay-timeline-slot`.
         - Setting `mode: 'REPLAY'` (e.g., after scrubbing) automatically renders `replay-timeline-slot` with `HISTORICAL REPLAY`, `Branch Here`, and `Return to LIVE` controls even when `isReplayTimelineOpen` was `false`.
         - Verifies unified `Profile and State Selector` trigger and `save-checkpoint-btn` work within `<App />` across routes without crashing.
    3. Run the complete Phase 3 frontend verification pipeline:
       - `cd warehouse_sim/frontend && npm run verify` (runs `tsc --noEmit && vitest run && vite build`).
       - Inspect any warnings or failures across all 21+ test files and fix any issues cleanly before marking done.

    AVOID: Leaving `ReplayTimeline` unmounted in `App.tsx` (which prevents users from accessing scrubbing, replay checkpointing, and `Branch Here` in the browser) OR always-open by default (which shrinks `WarehouseMap` on initial load and breaks `App.test.tsx` default viewport assertions).
    USE: Collapsible `showReplayTimeline = snapshot !== null && (isReplayTimelineOpen || mode === 'REPLAY')` mounted cleanly below the main workspace flex container.
  </action>
  <verify>
    cd warehouse_sim/frontend && npm run verify
  </verify>
  <done>
    `App.tsx` mounts `ReplayTimeline` cleanly via the collapsible drawer & `REPLAY` mode auto-open; all tests in `App.test.tsx` and the full frontend suite pass (`tsc --noEmit`, `vitest run` across all 21 test files, and `vite build` exit `0`).
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `ReplayTimeline.tsx` provides Save Checkpoint (`LIVE` & `REPLAY`), non-destructive `Branch Here` (`branchAtTime`), checkpoint branch badges on sparkline markers, and contextual `Branch from Checkpoint` / child-branch jump actions.
- [ ] `App.tsx` mounts `ReplayTimeline` inside `replay-timeline-slot` when toggled from `ControlHeader` or when `mode === 'REPLAY'`.
- [ ] `cd warehouse_sim/frontend && npm run verify` (`tsc --noEmit && vitest run && vite build`) passes with zero failures or type errors across all 21 test files.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] Zero regressions across existing routes, components, and Vitest suites
