# Plan 4.04 Summary: Historical Replay Scrubber & Sparkline Timeline (`ReplayTimeline.tsx`)

## Execution Summary

Implemented the interactive historical replay scrubber component `warehouse_sim/frontend/src/components/ReplayTimeline.tsx` and accompanying Vitest unit test suite `warehouse_sim/frontend/src/components/__tests__/ReplayTimeline.test.tsx`.

The component connects directly to the unified Zustand simulation store (`useSimStore`), rendering a dual-metric SVG sparkline for SCP Reserve Utilization % and Hours of Supply (with target threshold), event markers along the timeline (`CHECKPOINT`, `CAPACITY_BOTTLENECK`, `PIO_WAVE`) with click-to-scrub navigation, multi-speed playback loop (`0.5x`, `1x`, `5x`, `10x`, `100x`), "Return to LIVE" button, and a guarded "Rewind Here" action for deterministic simulation rollback.

### Tasks Completed

1. **Implement ReplayTimeline Component**
   - Created `warehouse_sim/frontend/src/components/ReplayTimeline.tsx`.
   - Wired Zustand state: `mode`, `snapshot`, `replaySimTime`, `timelineData`, `isReplayPlaying`, `replaySpeed`, and corresponding actions (`setMode`, `scrubToTime`, `rewindToTime`, `fetchTimeline`, `setReplaySpeed`, `setReplayPlaying`).
   - Added automatic `fetchTimeline()` invocation on mount if `timelineData === null`.
   - Implemented historical playback timer loop: advances `currentScrubTime` by `(replaySpeed * 0.1s)` every 100ms when playing in `REPLAY` mode, clamping at `max_sim_time`.
   - Built top control bar with live/replay mode indicators, play/pause toggle, speed pills (`0.5x`–`100x`), current/max clock display, guarded "Rewind Here" rollback confirmation panel, and timeline refresh button.
   - Built SVG dual-metric sparkline featuring SCP reserve utilization % curve with gradient area fill, Hours of Supply curve, dashed horizontal target line, click-to-scrub interactive event pins with tooltips, and playhead cursor.
   - Built full-width range slider `<input type="range">` mapped to `[min_sim_time, max_sim_time]`.
   - Verified clean TypeScript compilation with zero errors (`tsc --noEmit`).
   - Commit: `238c671` (`feat(phase-4): implement ReplayTimeline component`).

2. **Create Vitest Unit Tests for ReplayTimeline**
   - Created `warehouse_sim/frontend/src/components/__tests__/ReplayTimeline.test.tsx`.
   - Added 12 comprehensive unit tests covering:
     - `formatSimTime` formatting logic (`HH:MM:SS`).
     - Control bar rendering, status indicator, clock, speed pills, and range input attributes.
     - SVG sparkline curves, target line, event marker pins, and playhead cursor.
     - Event marker pin click triggering `scrubToTime(marker.sim_time)`.
     - Range slider change triggering `scrubToTime`.
     - "Return to LIVE" button triggering `setMode('LIVE')`.
     - Guarded "Rewind Here" flow with confirmation dialog triggering `rewindToTime(currentScrubTime)`.
     - Cancellation of "Rewind Here" without triggering rollback.
     - Play/pause toggle and speed multiplier pill interactions.
     - Playback loop timer advancing sim time with fake timers.
     - Auto-fetch of timeline data on mount when null.
     - Direct click on SVG sparkline calculating interpolated timestamp.
   - Verified all 12 tests pass cleanly in 775ms.
   - Commit: `4429568` (`test(phase-4): create vitest unit tests for ReplayTimeline`).

## Verification Evidence

- **Frontend Typecheck:**
  `./node_modules/.bin/tsc --noEmit --project warehouse_sim/frontend/tsconfig.json` -> 0 errors.
- **Frontend Vitest Unit Suite:**
  `./warehouse_sim/frontend/node_modules/.bin/vitest run warehouse_sim/frontend/src/components/__tests__/ReplayTimeline.test.tsx` -> 12 passed in 775ms.

## Deviations
None. All components and tests implemented strictly per specification.

## Deferred
None.
