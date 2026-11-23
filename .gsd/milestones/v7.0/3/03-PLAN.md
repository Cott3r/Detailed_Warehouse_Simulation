---
phase: 3
plan: 3
wave: 3
depends_on:
  - "02"
files_modified:
  - warehouse_sim/frontend/src/components/ProfileStateSelector.tsx
  - warehouse_sim/frontend/src/components/ControlHeader.tsx
  - warehouse_sim/frontend/src/components/__tests__/ProfileStateSelector.test.tsx
  - warehouse_sim/frontend/src/components/__tests__/ControlHeader.test.tsx
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "Users can open the unified Profile/State/Checkpoint selector in ControlHeader to view every warehouse profile, its saved states organized with branch lineage badges (Root vs Branch <- parent @ checkpoint, seed, sim_time, status), and expandable checkpoints with type badges and child branch counts."
    - "Users can create a brand-new t = 0 genesis savestate (with optional state name and master seed) directly from any warehouse profile row in the unified selector."
    - "Users can switch to any saved state or non-destructively branch from any checkpoint (routing active-profile branches through branchFromCheckpoint and cross-profile branches through loadProfile({ checkpointId }) so unloaded profiles initialize cleanly)."
    - "ControlHeader exposes a working Save Checkpoint popover (saving at live time in LIVE mode or replaySimTime in REPLAY mode via createCheckpoint) and a Timeline / Replay drawer toggle button without regressing existing playback, speed, auto-wave, or navigation controls."
  artifacts:
    - "warehouse_sim/frontend/src/components/ProfileStateSelector.tsx created as a modular hierarchical popover component."
    - "warehouse_sim/frontend/src/components/ControlHeader.tsx updated to render ProfileStateSelector, Save Checkpoint popover, and Replay Timeline toggle."
    - "warehouse_sim/frontend/src/components/__tests__/ProfileStateSelector.test.tsx and warehouse_sim/frontend/src/components/__tests__/ControlHeader.test.tsx pass behavioral RTL tests."
---

# Plan 3.3: Unified Profile/State/Checkpoint Selector & Save Checkpoint Controls in `ControlHeader`

## Objective
Replace the flat native `<select>` in `ControlHeader.tsx` with a rich, hierarchical Unified Profile/State/Checkpoint Selector popover (`ProfileStateSelector.tsx`) showing branch lineage, `t = 0` genesis creation, state switching, and per-checkpoint branching, and add the Save Checkpoint popover and Timeline/Replay toggle button to `ControlHeader.tsx`.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/ROADMAP.md`
- `.gsd/phases/3/RESEARCH.md`
- `warehouse_sim/frontend/src/types/warehouse.ts`
- `warehouse_sim/frontend/src/store/useSimStore.ts`
- `warehouse_sim/frontend/src/components/ControlHeader.tsx`
- `warehouse_sim/frontend/src/components/OrderGeneratorModal.tsx` (lines 375-425 for modal/dark-theme tailwind styling conventions)
- `warehouse_sim/frontend/src/components/__tests__/ControlHeader.test.tsx`

## Tasks

<task type="auto">
  <name>Create unified hierarchical ProfileStateSelector component</name>
  <files>
    warehouse_sim/frontend/src/components/ProfileStateSelector.tsx
  </files>
  <action>
    Create `warehouse_sim/frontend/src/components/ProfileStateSelector.tsx` implementing the unified Profile / Saved State / Checkpoint tree selector matching Phase 2 `ProfileWithStatesDTO` / `SavedStateItem` / `CheckpointSummaryDTO` contracts and dark Tailwind styling (`bg-slate-900`, `border-slate-700`, `font-mono`, `lucide-react` icons).

    Steps:
    1. Connect `ProfileStateSelector` to `useSimStore()`:
       - Read `profiles`, `activeProfileId`, `activeStateId`, `snapshot`, `isBranchingState`.
       - Read `loadProfile`, `createNewSavestate`, `branchFromCheckpoint`, `fetchProfiles`.
       - Resolve `currentProfileName = snapshot?.profile_name || activeProfileId || 'default_warehouse'` and `currentStateId = activeStateId || snapshot?.state_id || null`.
       - Resolve `activeProfile = profiles.find((p) => p.profile_name === currentProfileName)` and `activeState = activeProfile?.saved_states.find((s) => s.state_id === currentStateId)`.
    2. Implement tree-ordering & lineage helper functions inside `ProfileStateSelector.tsx`:
       - Build `stateById: Map<string, SavedStateItem>` and `childrenByParentId: Map<string | null, SavedStateItem[]>` per profile, keeping chronological order (`created_at`, `state_name`).
       - Flatten into `{ state: SavedStateItem; depth: number; parentState?: SavedStateItem; parentCheckpoint?: CheckpointSummaryDTO; childBranchCountByCheckpoint: Map<string, number> }[]` using DFS from roots (`parent_state_id == null` or missing from `stateById`), clamping indentation depth at `4` levels so deep trees never overflow horizontally.
       - Compute child branch counts per `checkpoint_id` by counting `saved_states` where `s.parent_checkpoint_id === c.checkpoint_id`.
    3. Render the compact Trigger Button:
       - `id="profile-select"`, `type="button"`, `aria-label="Profile and State Selector"`, `aria-expanded={isOpen}`, `data-testid="profile-selector-trigger"`.
       - Show `currentProfileName`, active state name (`activeState?.state_name || snapshot?.state_name || 'Genesis'`), formatted sim time (`formatSimTime(activeState?.sim_time ?? snapshot?.sim_time ?? 0)` from `'./ReplayTimeline'` or local `HH:MM:SS` formatter — avoid circular import if `ReplayTimeline` imports anything from header; better to place/share a small `formatSimTime` helper or use `formatTimelineTime` from `'../utils/orderTimeline'` / local helper).
       - If `activeState?.parent_state_id != null`, render a compact sky badge with `GitBranch` icon (`data-testid="active-branch-badge"`, text `"Branched"`).
       - Opening the popover triggers `void Promise.resolve(fetchProfiles?.()).catch(() => undefined)` so the hierarchy stays fresh without throwing in mocked component tests.
       - Close popover on Escape key or outside `mousedown` click.
    4. Render the Hierarchical Popover (`data-testid="profile-selector-popover"`):
       - When `profiles.length === 0`, synthesize a fallback entry for `currentProfileName` so users can still create a new `t = 0` savestate even before any saved state exists.
       - For each `ProfileWithStatesDTO` (`data-testid={`profile-group-${p.profile_name}`}`):
         - Header shows `p.profile_name`, state count pill (`{p.saved_states.length} states`), and explicit **"+ New Savestate (t=0)"** button (`data-testid={`new-savestate-btn-${p.profile_name}`}`).
         - Clicking **"+ New Savestate (t=0)"** opens an inline form (`data-testid={`new-savestate-form-${p.profile_name}`}`) with optional state name (`data-testid={`new-savestate-name-input-${p.profile_name}`}`), optional numeric master seed (`data-testid={`new-savestate-seed-input-${p.profile_name}`}`), Confirm (`data-testid={`confirm-new-savestate-btn-${p.profile_name}`}`), and Cancel (`data-testid={`cancel-new-savestate-btn-${p.profile_name}`}`). Submitting calls `await createNewSavestate(p.profile_name, { newStateName: trimmed || undefined, masterSeed: parsedSeed })` and closes the popover on success.
         - Render each state row (`data-testid={`state-row-${s.state_id}`}`) indented by `depth * 14` px:
           - Clickable state switch button (`data-testid={`select-state-btn-${s.state_id}`}`) calling `await loadProfile(p.profile_name, s.state_id)` and closing the popover. Highlight clearly when `s.state_id === currentStateId || (currentStateId === null && s.state_id === p.active_state_id)`.
           - Display `s.state_name`, status badge (`s.status`), formatted `s.sim_time`, optional `seed: {s.master_seed}`, and **Lineage Badge** (`data-testid={`state-lineage-badge-${s.state_id}`}`): `"Root"` if `parent_state_id == null`, or `"Branch <- {parentStateName}"` (+ `"@ {parentCheckpointName}"` when found) with `GitBranch` icon if `parent_state_id != null`.
           - Checkpoint accordion button (`data-testid={`toggle-checkpoints-btn-${s.state_id}`}`), defaulted to expanded for the active state (and toggleable for any state) when `s.checkpoints.length > 0`.
         - Under expanded states, render each `CheckpointSummaryDTO` (`data-testid={`checkpoint-row-${c.checkpoint_id}`}`):
           - Show `c.checkpoint_name`, type pill (`c.checkpoint_type`: `GENESIS` / `MANUAL` / `AUTO`), timestamp, child branch count badge (e.g., `2 branches` when `> 0`), and **"Branch"** button (`data-testid={`branch-checkpoint-btn-${c.checkpoint_id}`}`).
           - Clicking **"Branch"** opens an inline confirm row with optional branch name input (`data-testid={`branch-name-input-${c.checkpoint_id}`}`), Confirm (`data-testid={`confirm-branch-checkpoint-btn-${c.checkpoint_id}`}`), and Cancel (`data-testid={`cancel-branch-checkpoint-btn-${c.checkpoint_id}`}`).
           - Confirming branch:
             - If `p.profile_name === currentProfileName` and `activeProfileId` is set: call `await branchFromCheckpoint(c.checkpoint_id, { newStateName: branchName.trim() || undefined })`.
             - Otherwise (cross-profile or currently unloaded profile): call `await loadProfile(p.profile_name, { checkpointId: c.checkpoint_id, newStateName: branchName.trim() || undefined })` so `POST /api/profiles/load` initializes the target `ProfileRunner` first and avoids HTTP 404!

    AVOID: Calling `branchFromCheckpoint` (`POST /api/simulation/{profile_id}/checkpoints/{id}/branch`) for a different profile whose `ProfileRunner` may not be initialized in `RunnerRegistry`, because `routes.py:449` returns HTTP 404 for unloaded profiles.
    AVOID: Using `title` text matching `/switch to/i` (case-insensitive) on buttons in `ProfileStateSelector.tsx` or `ControlHeader.tsx`, because existing `ControlHeader.test.tsx` assertions (`lines 281, 337, 388`) explicitly verify `queryByTitle(/switch to/i)` is absent; use `title="Load saved state"` or `title={s.state_name}` instead.
    USE: `loadProfile(p.profile_name, { checkpointId, newStateName })` for cross-profile checkpoint branching and `branchFromCheckpoint` for the active profile.
  </action>
  <verify>
    cd warehouse_sim/frontend && npx tsc --noEmit
  </verify>
  <done>
    `ProfileStateSelector.tsx` compiles with `npx tsc --noEmit`, supports profile -> state tree -> checkpoint rendering, lineage badges, `t = 0` genesis creation, state switching, and active/cross-profile checkpoint branching.
  </done>
</task>

<task type="auto">
  <name>Integrate ProfileStateSelector, Save Checkpoint popover, and Timeline toggle into ControlHeader.tsx</name>
  <files>
    warehouse_sim/frontend/src/components/ControlHeader.tsx
  </files>
  <action>
    Update `warehouse_sim/frontend/src/components/ControlHeader.tsx` to render `<ProfileStateSelector />`, add a Save Checkpoint control popover, and add a Timeline / Replay drawer toggle button while keeping all playback, speed, auto-wave, connection pill, and navigation controls intact.

    Steps:
    1. Import `BookmarkPlus`, `History`, `GitBranch` (or needed icons) from `'lucide-react'` and `ProfileStateSelector` from `'./ProfileStateSelector'`.
    2. Pull additional state/actions from `useSimStore()` (with safe optional checks in case older unit tests partially mock store state, though Zustand merges with initial state):
       - `mode`, `replaySimTime`, `isSavingState`, `isReplayTimelineOpen`, `createCheckpoint`, `toggleReplayTimeline`.
    3. Replace the native `<select id="profile-select">` block (`ControlHeader.tsx:171-204`) with `<ProfileStateSelector />` (removing unused `handleProfileChange` and `currentSelectionValue`).
    4. Add **Save Checkpoint** button & anchored popover in the right action group (right next to `Generate Orders`):
       - Trigger button: `type="button"`, `data-testid="save-checkpoint-btn"`, `title="Save Checkpoint"`, `disabled={!activeProfileId && !snapshot}`, shows `BookmarkPlus` icon + `"Save Checkpoint"`.
       - Clicking toggles a compact popover (`data-testid="save-checkpoint-popover"`) showing:
         - Header `"Save Checkpoint"` + target timestamp badge (`mode === 'REPLAY' && replaySimTime !== null ? formatTimelineTime(replaySimTime) : (snapshot?.sim_time_formatted ?? '00:00:00')` + mode pill `REPLAY` or `LIVE`).
         - Input (`type="text"`, `data-testid="checkpoint-name-input"`, `aria-label="Checkpoint name"`, `placeholder="Checkpoint name (optional)..."`, supporting Enter to submit and Escape to close).
         - Confirm button (`data-testid="confirm-save-checkpoint-btn"`, disabled while `Boolean(isSavingState)`) calling `await createCheckpoint({ checkpointName: trimmed || undefined, targetSimTime: mode === 'REPLAY' && replaySimTime !== null ? replaySimTime : undefined })`, clearing input and closing popover on success.
         - Cancel button (`data-testid="cancel-save-checkpoint-btn"`).
    5. Add **Timeline / Replay Toggle Button** on the right edge of `<nav data-testid="primary-nav">` (`ml-auto`):
       - `type="button"`, `data-testid="toggle-replay-timeline-btn"`, `aria-pressed={Boolean(isReplayTimelineOpen || mode === 'REPLAY')}`, `title="Toggle Historical Replay & Checkpoint Timeline"`.
       - Displays `History` icon + `"Timeline / Replay"` (+ amber `"REPLAY"` badge when `mode === 'REPLAY'`).
       - Clicking calls `toggleReplayTimeline?.()` (when `mode === 'REPLAY'`, keep button visually active or disable collapsing while actively in replay so user stays aware replay controls are active).

    AVOID: Calling `saveState` from `ControlHeader`'s new Save Checkpoint popover; `saveState` calls legacy `POST /control` without `target_sim_time` support and overwrites `snapshot`.
    USE: `createCheckpoint` (`POST /api/simulation/{profile_id}/checkpoints`), which supports both live timestamps and `REPLAY` `targetSimTime` without clobbering `REPLAY` mode.
  </action>
  <verify>
    cd warehouse_sim/frontend && npx tsc --noEmit
  </verify>
  <done>
    `ControlHeader.tsx` renders `<ProfileStateSelector />`, Save Checkpoint button + popover, and Timeline/Replay toggle button with zero TypeScript errors.
  </done>
</task>

<task type="auto">
  <name>Add behavioral Vitest tests for ProfileStateSelector and update/extend ControlHeader.test.tsx</name>
  <files>
    warehouse_sim/frontend/src/components/__tests__/ProfileStateSelector.test.tsx
    warehouse_sim/frontend/src/components/__tests__/ControlHeader.test.tsx
  </files>
  <action>
    Create `ProfileStateSelector.test.tsx` and update `ControlHeader.test.tsx` to thoroughly test all unified selector, lineage, `t = 0` creation, Save Checkpoint, branching, and timeline toggle interactions while preserving all playback, auto-wave, and navigation tests.

    Steps:
    1. Create `warehouse_sim/frontend/src/components/__tests__/ProfileStateSelector.test.tsx`:
       - Build realistic multi-profile, multi-branch fixtures: `default_warehouse` with a `Root` state (`parent_state_id: null`, checkpoints `Genesis @ 0s` and `Wave 1 @ 120s`) and a child branched state (`parent_state_id`, `parent_checkpoint_id`, `master_seed: 777`), plus an unloaded secondary profile `stress_test_5k` with a checkpoint.
       - Test behavioral flows:
         - Trigger displays active profile name, active state name, sim time, and `active-branch-badge` when active state is a branch.
         - Opening popover displays all profiles, renders `Root` vs `Branch <- ... @ ...` lineage badges, seed metadata, and expandable checkpoints with `GENESIS`/`MANUAL` type pills and child branch count (`1 branch`).
         - Clicking a different state calls `loadProfile(profileName, stateId)` and closes popover.
         - Clicking `+ New Savestate (t=0)` on `stress_test_5k`, entering optional name `"Experiment Seed 99"` and seed `"99"`, and confirming calls `createNewSavestate('stress_test_5k', { newStateName: 'Experiment Seed 99', masterSeed: 99 })`.
         - Clicking `Branch` on an active-profile checkpoint, entering `"Branch Alpha"`, and confirming calls `branchFromCheckpoint(checkpointId, { newStateName: 'Branch Alpha' })`.
         - Clicking `Branch` on a checkpoint under a *different* (unloaded) profile (`stress_test_5k`) routes through `loadProfile('stress_test_5k', { checkpointId, newStateName })` instead of `branchFromCheckpoint`!
         - Escape key and outside click dismiss the popover cleanly.
    2. Update `warehouse_sim/frontend/src/components/__tests__/ControlHeader.test.tsx`:
       - In `beforeEach`, include `checkpoints: []`, `isBranchingState: false`, `isReplayTimelineOpen: false`, `createCheckpoint: vi.fn().mockResolvedValue(...)`, `toggleReplayTimeline: vi.fn()`, `createNewSavestate: vi.fn().mockResolvedValue(mockSnapshot)`, `branchFromCheckpoint: vi.fn().mockResolvedValue(...)`, `fetchProfiles: vi.fn().mockResolvedValue(mockProfiles)`.
       - Update the two legacy v2.0 Phase 5 tests identified in `RESEARCH.md:248`:
         - Replace lines 199-208 (`HTMLSelectElement` + `'default_warehouse (Latest / Genesis)'`) with assertions verifying the upgraded `Profile and State Selector` trigger button opens the unified popover displaying `default_warehouse`, `stress_test_5k`, and saved state `Midday Peak`.
         - Replace lines 299-305 (`does not render Save State button...`) with real behavioral tests for `save-checkpoint-btn` opening `save-checkpoint-popover`, submitting optional checkpoint name in `LIVE` mode (`createCheckpoint({ checkpointName: 'Pre-Surge', targetSimTime: undefined })`), and submitting `targetSimTime: 75` when `mode === 'REPLAY'` & `replaySimTime === 75`!
       - Add test for `toggle-replay-timeline-btn` calling `toggleReplayTimeline()` and displaying active `REPLAY` badge when `mode === 'REPLAY'`.
       - Keep every existing Play/Pause/Step/Speed/WS-pill/Reconnecting/Auto-Wave/Generate-Orders/Primary-Nav test passing untouched.

    AVOID: Testing only static DOM presence without clicking buttons, typing names/seeds, and asserting exact store action arguments (including cross-profile `loadProfile({ checkpointId })` vs active-profile `branchFromCheckpoint`).
    USE: `@testing-library/react` `fireEvent` / `waitFor` with `MemoryRouter` and `useSimStore.setState` matching existing `ControlHeader.test.tsx` patterns.
  </action>
  <verify>
    cd warehouse_sim/frontend && npx tsc --noEmit && npx vitest run src/components/__tests__/ProfileStateSelector.test.tsx src/components/__tests__/ControlHeader.test.tsx
  </verify>
  <done>
    Both `ProfileStateSelector.test.tsx` and `ControlHeader.test.tsx` pass completely with zero TypeScript errors and zero regressions in playback, auto-wave, or navigation tests.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] Unified selector (`ProfileStateSelector.tsx`) renders profiles, branched state hierarchy with lineage badges, expandable checkpoints with branch counts, `+ New Savestate (t=0)` inline form, and per-checkpoint Branch action (handling active vs cross-profile safely).
- [ ] `ControlHeader.tsx` exposes Save Checkpoint popover calling `createCheckpoint` (respecting `LIVE` vs `REPLAY` `replaySimTime`) and `toggle-replay-timeline-btn`.
- [ ] `cd warehouse_sim/frontend && npx tsc --noEmit && npx vitest run src/components/__tests__/ProfileStateSelector.test.tsx src/components/__tests__/ControlHeader.test.tsx` passes with zero errors.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] Existing `ControlHeader` navigation, playback, and auto-wave tests remain green
