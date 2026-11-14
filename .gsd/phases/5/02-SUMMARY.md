# Phase 5 Plan 2: Simplify Frontend Control Header and App Layout Summary

## Overview
Successfully simplified the operator interface in the React frontend by removing the checkpoint ("Save State") action form and the interactive Live Stream / Replay Scrubber mode toggle button from `ControlHeader.tsx`, and removing `<ReplayTimeline />` from `App.tsx`. In place of the mode toggle button, a clean, non-interactive connection status pill is rendered indicating `WS LIVE`, `RECONNECT (#attempt)`, or `OFFLINE`. All underlying checkpoint, replay, and timeline store actions in `useSimStore.ts`, API methods in `services/api.ts`, and WebSocket protocols in `services/websocket.ts` remain intact in the codebase.

## Key Changes
1. **`warehouse_sim/frontend/src/components/ControlHeader.tsx`**:
   - Removed unused icons (`BookmarkPlus`, `Film`, `Check`) and types (`SimMode`).
   - Removed unused store actions (`saveState`, `setMode`, `isSavingState`).
   - Removed local state for `showSaveInput` and `checkpointName`, as well as `handleSaveSubmit` and `handleModeToggle`.
   - Removed the "Save State" button and name submission input form.
   - Replaced interactive mode toggle button with a non-interactive connection status badge (`data-testid="connection-status-pill"`):
     - Displays `WS LIVE` with pulsing emerald dot when `isConnected` is true.
     - Displays `RECONNECT (#attempt)` when `isReconnecting` is true.
     - Displays `OFFLINE` otherwise.
   - Retained profile dropdown, speed multiplier pills, playback controls (Play, Pause, Step), and Generate Orders button.
2. **`warehouse_sim/frontend/src/App.tsx`**:
   - Removed unused `<ReplayTimeline />` import.
   - Removed `<footer id="replay-timeline-slot" data-testid="replay-timeline-slot">...</footer>`, giving full vertical height to the canvas workspace.
   - Preserved canvas framing, entity inspector drawer, and order generator modal.
3. **`warehouse_sim/frontend/src/components/__tests__/ControlHeader.test.tsx`**:
   - Replaced mode toggle click test with an assertion verifying the non-interactive connection status pill displays `WS LIVE` and no mode toggle or "REPLAY SCRUBBER" element exists.
   - Replaced Save State click test with an assertion verifying "Save State" and "Checkpoint name..." are absent from the DOM.
4. **`warehouse_sim/frontend/src/__tests__/App.test.tsx`**:
   - Updated main viewport framing test to verify `replay-timeline-slot` is absent.
   - Replaced timeline slot test with an assertion verifying neither `replay-timeline-slot` nor `replay-timeline` is rendered.

## Verification Evidence
- **TypeScript & Bundle Build**: `npm run build` (`tsc && vite build`) passed with zero warnings or errors.
- **Targeted Unit Tests**: `npm test -- src/components/__tests__/ControlHeader.test.tsx src/__tests__/App.test.tsx` passed 16/16 tests.
- **Full Frontend Suite**: `npm test` passed 12/12 test suites and 95/95 tests.

## Commits Landed
- `fe3daab`: `feat(phase-5): simplify ControlHeader and remove ReplayTimeline from App`
- `f4572be`: `feat(phase-5): update ControlHeader and App tests for simplified layout`
