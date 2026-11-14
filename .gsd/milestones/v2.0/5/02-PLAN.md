---
phase: 5
plan: 2
wave: 1
gap_closure: false
depends_on: []
files_modified:
  - warehouse_sim/frontend/src/components/ControlHeader.tsx
  - warehouse_sim/frontend/src/App.tsx
  - warehouse_sim/frontend/src/components/__tests__/ControlHeader.test.tsx
  - warehouse_sim/frontend/src/__tests__/App.test.tsx
autonomous: true
must_haves:
  truths:
    - "The Save State button and checkpoint name input form are removed from the ControlHeader UI"
    - "The Live Stream / Replay Scrubber mode toggle button is removed from the ControlHeader UI, replaced with a non-interactive connection status badge"
    - "The ReplayTimeline scrubber footer is removed from App.tsx, maximizing viewport height for the digital twin map canvas"
    - "Underlying store actions (saveState, setMode, scrubToTime, rewindToTime) and API/WebSocket services remain untouched in useSimStore.ts and services/"
  artifacts:
    - warehouse_sim/frontend/src/components/ControlHeader.tsx
    - warehouse_sim/frontend/src/App.tsx
    - warehouse_sim/frontend/src/components/__tests__/ControlHeader.test.tsx
    - warehouse_sim/frontend/src/__tests__/App.test.tsx
---

# Plan 5.2: Simplify Frontend Control Header and App Layout (Remove Save State and Replay Scrubber)

## Objective
Remove the Checkpoint ("Save State") UI form and the interactive Live Stream / Replay Scrubber mode toggle button from `ControlHeader.tsx`, and remove `<ReplayTimeline />` from `App.tsx`. This simplifies the operator interface for live simulation monitoring while preserving all underlying checkpoint, replay, and WebSocket store methods in the codebase.

## Context
Load these files for context:
- .gsd/SPEC.md
- .gsd/phases/5/RESEARCH.md
- warehouse_sim/frontend/src/components/ControlHeader.tsx
- warehouse_sim/frontend/src/App.tsx
- warehouse_sim/frontend/src/components/__tests__/ControlHeader.test.tsx
- warehouse_sim/frontend/src/__tests__/App.test.tsx

## Tasks

<task type="auto">
  <name>Remove Save State UI and Replay Mode Toggle from ControlHeader and remove ReplayTimeline from App</name>
  <files>
    warehouse_sim/frontend/src/components/ControlHeader.tsx
    warehouse_sim/frontend/src/App.tsx
  </files>
  <action>
    1. In `warehouse_sim/frontend/src/components/ControlHeader.tsx`:
       - Remove `BookmarkPlus`, `Film`, `Check`, `SimMode`, `saveState`, `setMode`, and `isSavingState` references and unused imports.
       - Remove local states `showSaveInput` and `checkpointName`, and handler `handleSaveSubmit`.
       - Remove the `handleModeToggle` function.
       - Remove the Save State form/button JSX block (lines 159-197).
       - Remove the interactive mode toggle button (lines 202-232).
       - In place of the mode toggle, render a clean, non-interactive connection status pill:
         When `isConnected` is true: emerald pill with pulsing dot displaying `WS LIVE`.
         When `isReconnecting` is true: amber pill with `RECONNECT (#attempt)`.
         Otherwise: slate pill with `OFFLINE`.
       - Keep profile selector, speed multiplier selector pills, playback controls (Play, Pause, Step), and Generate Orders button intact.
    2. In `warehouse_sim/frontend/src/App.tsx`:
       - Remove the `import { ReplayTimeline } from './components/ReplayTimeline';` statement.
       - Remove the `<footer id="replay-timeline-slot" data-testid="replay-timeline-slot">...</footer>` block (lines 119-127).
       - Keep `canvas-framing`, `entity-inspector-slot`, and `OrderGeneratorModal`.
    
    AVOID: Modifying `useSimStore.ts`, `services/api.ts`, or `services/websocket.ts`. Background checkpoint and timeline capabilities must remain in the codebase.
    USE: Clean UI component removal and TypeScript-safe refactoring.
  </action>
  <verify>
    cd warehouse_sim/frontend && npm run build
  </verify>
  <done>
    `npm run build` succeeds without TypeScript or bundling errors, with Save State and Replay Scrubber cleanly removed from the rendered UI.
  </done>
</task>

<task type="auto">
  <name>Update ControlHeader and App unit tests to reflect simplified interface</name>
  <files>
    warehouse_sim/frontend/src/components/__tests__/ControlHeader.test.tsx
    warehouse_sim/frontend/src/__tests__/App.test.tsx
  </files>
  <action>
    1. In `warehouse_sim/frontend/src/components/__tests__/ControlHeader.test.tsx`:
       - Replace the test for mode toggling with a test asserting that the connection status badge displays `WS LIVE` when connected, and that no `REPLAY SCRUBBER` toggle button is present.
       - Replace the test for clicking Save State with a test asserting that `Save State` and `Checkpoint name...` are not present in the DOM.
       - Ensure all remaining tests (brand title, profile selector, play/pause/step, speed multiplier, reconnect banner, and generate orders) pass cleanly.
    2. In `warehouse_sim/frontend/src/__tests__/App.test.tsx`:
       - In `renders ControlHeader and main canvas framing`, update assertions to verify `replay-timeline-slot` is NOT in the document.
       - Replace the test `renders ReplayTimeline inside replay-timeline-slot` with a test confirming `replay-timeline-slot` and `replay-timeline` are not rendered.
    3. Run Vitest on both test files.
    
    AVOID: Leaving stale queries for `getByText('Save State')` or `getByTestId('replay-timeline')` that cause false test failures.
    USE: Explicit `expect(...).not.toBeInTheDocument()` or `queryByTestId(...) === null` assertions.
  </action>
  <verify>
    cd warehouse_sim/frontend && npx vitest run src/components/__tests__/ControlHeader.test.tsx src/__tests__/App.test.tsx
  </verify>
  <done>
    All unit tests in `ControlHeader.test.tsx` and `App.test.tsx` pass with 100% success.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] Save State button and input form are absent from `ControlHeader`
- [ ] Live Stream / Replay mode toggle button is absent from `ControlHeader`
- [ ] Connection status pill is displayed in `ControlHeader`
- [ ] Replay timeline footer is absent from `App.tsx`
- [ ] All tests in `ControlHeader.test.tsx` and `App.test.tsx` pass

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] `npm run build` compiles cleanly with zero warnings or errors
