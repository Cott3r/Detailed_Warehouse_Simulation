---
phase: 4
plan: "04"
wave: 2
depends_on: ["01"]
files_modified:
  - warehouse_sim/frontend/src/components/ReplayTimeline.tsx
  - warehouse_sim/frontend/src/components/__tests__/ReplayTimeline.test.tsx
autonomous: true
gap_closure: false
must_haves:
  truths:
    - "ReplayTimeline renders interactive range scrubber spanning min_sim_time to max_sim_time."
    - "SVG sparkline renders SCP Reserve Utilization % and Hours of Supply curves with target threshold line."
    - "Timeline markers (CHECKPOINT, CAPACITY_BOTTLENECK, PIO_WAVE) render along timeline and scrub on click."
    - "Replay controls support multi-speed historical playback (0.5x, 1x, 5x, 10x, 100x) and play/pause toggle."
    - "Replay mode provides 'Return to LIVE' button and 'Rewind Here' deterministic rollback button."
  artifacts:
    - "warehouse_sim/frontend/src/components/ReplayTimeline.tsx"
    - "warehouse_sim/frontend/src/components/__tests__/ReplayTimeline.test.tsx"
---

# Plan 4.04: Historical Replay Scrubber & Sparkline Timeline (`ReplayTimeline.tsx`)

## Objective
Implement `ReplayTimeline.tsx` featuring an interactive timeline scrubber across `[min_sim_time, max_sim_time]`, a dual-metric SVG sparkline for SCP Reserve Utilization % and Hours of Supply, visual event markers (`CHECKPOINT`, `CAPACITY_BOTTLENECK`, `PIO_WAVE`), and multi-speed historical playback.

## Context
Load these files for context:
- .gsd/SPEC.md
- .gsd/ROADMAP.md
- .gsd/phases/4/RESEARCH.md
- warehouse_sim/frontend/src/types/warehouse.ts
- warehouse_sim/frontend/src/store/useSimStore.ts
- Documentation/07_React_Frontend_and_Visualization.md

Key Architecture Decisions:
- **Dual-Metric SVG Sparkline:** Renders two overlaid curves computed from `timelineData.series`:
  1. `scp_reserve_utilization_pct`: scaled `0%..100%` on Y-axis (sky/violet stroke with soft area gradient).
  2. `hours_of_supply`: scaled `0..max(target * 1.5, actual)` (emerald stroke), with a horizontal dashed line at `target_hours_of_supply`.
- **Event Markers:** Renders vertical marker pins along the X-axis for `timelineData.markers`:
  - `CHECKPOINT`: Sky-400 flag
  - `CAPACITY_BOTTLENECK`: Rose-400 warning pin
  - `PIO_WAVE`: Emerald-400 order batch pin
  - Hovering reveals marker tooltip with label and sim timestamp; clicking scrubs directly to `marker.sim_time`.
- **Historical Playback Loop:** When in `REPLAY` mode and `isReplayPlaying: true`, an animation/interval timer advances `replaySimTime` by `(replaySpeed * delta_wall_seconds)`, continuously invoking `scrubToTime` until paused or reaching `max_sim_time`.
- **Live vs Rewind Actions:** In `REPLAY` mode, clearly separate "Return to LIVE" (switches mode to live stream) and "Rewind Simulation Here" (invokes destructive deterministic `rewindToTime(scrubTime)`).

## Tasks

<task type="auto">
  <name>Implement ReplayTimeline Component</name>
  <files>
    warehouse_sim/frontend/src/components/ReplayTimeline.tsx
  </files>
  <action>
    Create `warehouse_sim/frontend/src/components/ReplayTimeline.tsx`:
    1. Hook into Zustand store:
       - `mode`, `snapshot`, `replaySimTime`, `timelineData`, `isReplayPlaying`, `replaySpeed`.
       - Actions: `setMode`, `scrubToTime`, `rewindToTime`, `fetchTimeline`, `setReplaySpeed`, `setReplayPlaying`.
    2. Lifecycle:
       - On mount, if `timelineData === null`, call `void fetchTimeline()`.
    3. Historical Playback Loop:
       - When `isReplayPlaying && mode === 'REPLAY'`:
         - Use `useEffect` with `setInterval` (e.g. 100ms) or `requestAnimationFrame`.
         - Advance `currentTime = (replaySimTime ?? snapshot?.sim_time ?? 0) + (replaySpeed * 0.1)`.
         - Clamp to `max_sim_time`. If `currentTime >= max_sim_time`, call `setReplayPlaying(false)`.
         - Call `scrubToTime(currentTime)`.
    4. Top Control Bar:
       - Left: Mode status indicator:
         - `LIVE`: Green pulsing dot + "LIVE STREAM".
         - `REPLAY`: Amber dot + "HISTORICAL REPLAY" + "Return to LIVE" button (calls `setMode('LIVE')`).
       - Center: Playback controls:
         - Replay Play/Pause button (`Play` / `Pause` icon, toggles `setReplayPlaying(!isReplayPlaying)`).
         - Speed pills: `0.5x`, `1x`, `5x`, `10x`, `100x` (clickable buttons setting `setReplaySpeed(val)`).
         - Current scrub timestamp `HH:MM:SS` / Max timestamp `HH:MM:SS`.
       - Right:
         - "Rewind Here" button (visible in `REPLAY` mode): opens confirmation prompt or guarded action calling `rewindToTime(currentScrubTime)`.
         - Refresh timeline button (`RotateCw` icon calling `fetchTimeline()`).
    5. Dual-Metric SVG Sparkline Area:
       - Extract `min_sim_time = timelineData?.min_sim_time ?? 0`, `max_sim_time = Math.max(timelineData?.max_sim_time ?? 0, snapshot?.sim_time ?? 10)`.
       - Series points: `timelineData?.series ?? []`.
       - Render responsive `<svg className="w-full h-16 bg-slate-950/60 rounded border border-slate-800">`:
         - Utilization Path: map `(sim_time, scp_reserve_utilization_pct)` to `(x, y)` path with gradient fill.
         - Hours of Supply Path: map `(sim_time, hours_of_supply)` to `(x, y)` path with emerald stroke.
         - Target Hours of Supply line: horizontal dashed line.
         - Event Marker pins: render SVG vertical lines and circle markers for `timelineData?.markers`. On click, calls `scrubToTime(marker.sim_time)`.
         - Playhead cursor: vertical line at `(currentScrubTime - min_sim_time) / (max_sim_time - min_sim_time) * 100%`.
    6. Scrubber Range Input:
       - `<input type="range" min={min_sim_time} max={max_sim_time} step={0.1} value={currentScrubTime} onChange={(e) => scrubToTime(Number(e.target.value))} className="w-full h-2 bg-slate-800 rounded-lg appearance-none cursor-pointer accent-sky-400" />`
    AVOID: re-rendering SVG on unrelated state changes; memoize path calculations with `useMemo`.
    USE: Formatted time strings using standard division helper (`sim_time` -> `HH:MM:SS`).
  </action>
  <verify>
    cd warehouse_sim/frontend && ./node_modules/.bin/tsc --noEmit
  </verify>
  <done>
    ReplayTimeline.tsx compiles cleanly with zero TypeScript errors.
  </done>
</task>

<task type="auto">
  <name>Create Vitest Unit Tests for ReplayTimeline</name>
  <files>
    warehouse_sim/frontend/src/components/__tests__/ReplayTimeline.test.tsx
  </files>
  <action>
    Create `warehouse_sim/frontend/src/components/__tests__/ReplayTimeline.test.tsx` using `@testing-library/react`:
    1. `test_timeline_renders_controls_and_timestamps`: asserts clock displays, mode indicator, and speed pills render.
    2. `test_timeline_renders_svg_sparkline_and_markers`: provides mock `timelineData` with series points and `CHECKPOINT` marker; verifies SVG paths and marker pins render in DOM.
    3. `test_marker_click_scrubs_to_marker_time`: clicks on a rendered marker pin, asserts `scrubToTime` is called with `marker.sim_time`.
    4. `test_scrubber_range_input_triggers_scrub`: changes range slider value, asserts `scrubToTime` is called.
    5. `test_return_to_live_action`: in `mode: 'REPLAY'`, clicks "Return to LIVE" button, asserts `setMode('LIVE')` is called.
    6. `test_rewind_here_action`: in `mode: 'REPLAY'`, clicks "Rewind Here" button, confirms action, asserts `rewindToTime` is called with current replay time.
    7. `test_replay_playback_controls`: clicks replay Play button, asserts `setReplayPlaying` is toggled; clicks speed pill, asserts `setReplaySpeed` is called.
    AVOID: timer leakage in tests; use `vi.useFakeTimers()` or direct action mocks.
    USE: `@testing-library/react` and `fireEvent`.
  </action>
  <verify>
    cd warehouse_sim/frontend && ./node_modules/.bin/vitest run src/components/__tests__/ReplayTimeline.test.tsx
  </verify>
  <done>
    All ReplayTimeline tests pass, confirming scrubber interaction, SVG sparkline rendering, event marker navigation, and mode controls.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `ReplayTimeline` renders dual-metric sparkline and range slider.
- [ ] Clicking event markers scrubs directly to marker timestamp.
- [ ] Replay controls support play/pause and speed multipliers (`0.5x`–`100x`).
- [ ] "Return to LIVE" restores live streaming mode and "Rewind Here" triggers deterministic rewind.
- [ ] All unit tests pass with zero TypeScript errors.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in existing frontend tests
