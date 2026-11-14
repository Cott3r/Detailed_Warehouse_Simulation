---
phase: 3
plan: "03"
wave: 3
depends_on:
  - "02"
files_modified:
  - warehouse_sim/frontend/src/components/ControlHeader.tsx
  - warehouse_sim/frontend/src/App.tsx
  - warehouse_sim/frontend/src/index.css
  - warehouse_sim/frontend/src/main.tsx
  - warehouse_sim/frontend/src/components/__tests__/ControlHeader.test.tsx
  - warehouse_sim/frontend/src/__tests__/App.test.tsx
autonomous: true
gap_closure: false
must_haves:
  truths:
    - "ControlHeader renders profile selector, save state button, mode toggle switch, speed selector pills, and playback controls."
    - "Step button is disabled while run_status is RUNNING to prevent backend 409 conflicts."
    - "Amber reconnecting banner appears when WebSocket drops and preserves the snapshot."
    - "App shell loads with dark industrial HMI theme, fetches profiles on mount, and boots default warehouse profile."
    - "ControlHeader and App component tests pass in Vitest/jsdom."
  artifacts:
    - "warehouse_sim/frontend/src/components/ControlHeader.tsx"
    - "warehouse_sim/frontend/src/App.tsx"
    - "warehouse_sim/frontend/src/index.css"
    - "warehouse_sim/frontend/src/components/__tests__/ControlHeader.test.tsx"
    - "warehouse_sim/frontend/src/__tests__/App.test.tsx"
---

# Plan 3.03: ControlHeader Component & Industrial HMI Application Shell

## Objective
Implement the top-level Digital Twin interface: `ControlHeader.tsx` featuring the Profile/Saved State selector, live/replay mode switch, `1x`–`10,000x` speed selectors, play/pause/step controls (with step disabled during `RUNNING` to avoid backend HTTP 409 conflicts), state save prompt, reconnecting warning banner, and order generator modal trigger, hosted inside the dark industrial HMI layout shell (`App.tsx`, `index.css`, `main.tsx`).

## Context
Load these files for context:
- .gsd/SPEC.md
- .gsd/ROADMAP.md
- .gsd/phases/3/RESEARCH.md
- Documentation/07_React_Frontend_and_Visualization.md
- warehouse_sim/frontend/src/types/warehouse.ts
- warehouse_sim/frontend/src/store/useSimStore.ts

Key Architecture Decisions:
- **Conflict Prevention:** Backend returns HTTP 409 if `step` is called while the engine is `RUNNING` (`warehouse_sim/backend/routes.py:129-134`). The `Step` button must be disabled when `run_status === 'RUNNING'`.
- **Mode Toggle & Indicator:** LIVE STREAM mode displays a pulsing emerald dot and live connection status; REPLAY SCRUBBER displays an amber filmstrip icon and indicates historical replay mode.
- **Auto-Boot:** On first render, `App.tsx` fetches available profiles and automatically loads `default_warehouse` (or the first available profile) and establishes WebSocket streaming.

## Tasks

<task type="auto">
  <name>ControlHeader Component Implementation</name>
  <files>
    warehouse_sim/frontend/src/components/ControlHeader.tsx
  </files>
  <action>
    Implement `warehouse_sim/frontend/src/components/ControlHeader.tsx` using Tailwind CSS and Lucide React icons:
    1. Visual Layout & Theme:
       - Dark industrial styling (`bg-slate-900 border-b border-slate-800 text-slate-200 px-4 py-2`).
       - Brand logo/badge: Lucide `Boxes` or `Factory` icon + `"WAREHOUSE DIGITAL TWIN"` + profile name badge.
    2. Controls & Dropdowns:
       - **Profile & Saved State Selector:**
         Dropdown displaying `profiles` from `useSimStore`. Allows choosing between profiles and saved states (`state_id`). Triggers `loadProfile(selectedProfile, selectedStateId)`.
       - **Save State Action:**
         Button with Lucide `BookmarkPlus` or `Save` icon. On click, opens inline prompt/modal for `checkpoint_name`, then calls `saveState(name)`.
       - **Mode Toggle Switch:**
         Toggle switch between `LIVE` and `REPLAY`.
         - LIVE: pulsing green indicator (`animate-ping bg-emerald-400`), text `"LIVE STREAM"`, and WS status indicator.
         - REPLAY: amber filmstrip badge (Lucide `Film`), text `"REPLAY SCRUBBER"`.
       - **Speed Selector:**
         Button group with options `1x`, `10x`, `100x`, `1,000x`, `10,000x`.
         Highlights currently selected speed multiplier from store (`snapshot.speed_multiplier`). On click, calls `setSpeed(val)`.
       - **Playback Controls:**
         - Play button (Lucide `Play`): calls `play()` (active when paused or completed).
         - Pause button (Lucide `Pause`): calls `pause()` (active when running).
         - Step Forward button (Lucide `StepForward`): calls `step(10)`. Disabled with title tooltip `"Cannot step while simulation is running"` when `snapshot?.run_status === 'RUNNING'`.
       - **Generate Orders Trigger:**
         Button with Lucide `PlusCircle` icon: `"Generate Orders"`. On click, calls `setOrderModalOpen(true)`.
       - **Telemetry Summary:**
         Shows formatted simulation time `snapshot?.sim_time_formatted ?? '00:00:00'`, `run_status` pill (EMERALD for `RUNNING`, AMBER for `PAUSED`, SLATE for `INITIALIZED`, BLUE for `SAVED`), and wall-clock status.
    3. Warning & Reconnecting Banner:
       - When `isReconnecting && snapshot !== null`, display an amber alert banner below the header:
         `"⚠ Reconnecting to simulation engine (attempt #{reconnectAttempt})... Last known state preserved."`
       - When `lastError !== null`, show a dismissible red error badge.

    AVOID: allowing Step click when simulation is in RUNNING state.
    USE: Lucide React icons (`Play`, `Pause`, `StepForward`, `Save`, `Film`, `Activity`, `PlusCircle`, `RotateCcw`).
  </action>
  <verify>
    cd warehouse_sim/frontend && npx tsc --noEmit
  </verify>
  <done>
    `ControlHeader.tsx` renders all controls and status indicators, connects to `useSimStore`, and compiles with zero TypeScript errors.
  </done>
</task>

<task type="auto">
  <name>Application Shell & Dark Industrial Theme Setup</name>
  <files>
    warehouse_sim/frontend/src/index.css
    warehouse_sim/frontend/src/App.tsx
    warehouse_sim/frontend/src/main.tsx
  </files>
  <action>
    1. Configure `warehouse_sim/frontend/src/index.css`:
       - Include `@tailwind base; @tailwind components; @tailwind utilities;`.
       - Apply dark industrial styling: background `#090D16` (`bg-slate-950`), custom sleek dark scrollbars, monospace font utility for metrics.
    2. Implement `warehouse_sim/frontend/src/App.tsx`:
       - Connect to `useSimStore`.
       - `useEffect` on mount:
         - Calls `fetchProfiles()`.
         - Once profiles are loaded, if no `activeProfileId` is set, automatically loads `'default_warehouse'` (or `profiles[0].profile_name`).
       - Structure layout:
         - Top: `<ControlHeader />`.
         - Center / Canvas Viewport: main container with dark canvas framing for `WarehouseMap` (with placeholder slot to be replaced in Plan 05).
         - Bottom slot: placeholder container with id `replay-timeline-slot` for Phase 4 `ReplayTimeline`.
         - Right slot: drawer container with id `entity-inspector-slot` for Phase 4 `EntityInspector`.
       - Loading / Initializing screen: when `snapshot === null && !lastError`, show clean industrial loading spinner `"Connecting to SCP Engine..."`.
    3. Configure `warehouse_sim/frontend/src/main.tsx`:
       - Mount `App` inside `document.getElementById('root')` wrapped in `React.StrictMode`.

    AVOID: white flashes or light-themed default styles.
    USE: dark slate and high-contrast color accents.
  </action>
  <verify>
    cd warehouse_sim/frontend && npx tsc --noEmit
  </verify>
  <done>
    `index.css`, `App.tsx`, and `main.tsx` compile cleanly and establish the dark industrial HMI application shell.
  </done>
</task>

<task type="auto">
  <name>Vitest Component Tests for ControlHeader and App Shell</name>
  <files>
    warehouse_sim/frontend/src/components/__tests__/ControlHeader.test.tsx
    warehouse_sim/frontend/src/__tests__/App.test.tsx
  </files>
  <action>
    1. Write `src/components/__tests__/ControlHeader.test.tsx`:
       - Test rendering profile selector with loaded profiles.
       - Test clicking Play calls store `play()`.
       - Test clicking Pause calls store `pause()`.
       - Test Step button is disabled when `run_status === 'RUNNING'`.
       - Test clicking speed buttons (e.g. `100x`) calls store `setSpeed(100)`.
       - Test mode switch toggles between LIVE and REPLAY.
       - Test reconnecting warning banner renders when `isReconnecting = true` and `snapshot !== null`.
    2. Write `src/__tests__/App.test.tsx`:
       - Test `App` mounts and triggers `fetchProfiles` on render.
       - Test `App` renders `ControlHeader` and main canvas framing.
       - Test loading spinner renders when snapshot is null.

    AVOID: relying on real backend endpoints; mock `useSimStore` state or mock `api` calls.
  </action>
  <verify>
    cd warehouse_sim/frontend && npx vitest run src/components/__tests__/ControlHeader.test.tsx src/__tests__/App.test.tsx
  </verify>
  <done>
    Vitest component tests for `ControlHeader` and `App` pass cleanly with all user interactions verified.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `ControlHeader.tsx` renders profile dropdown, save state button, mode toggle switch, speed selector pills, and playback controls.
- [ ] Step button is disabled while `run_status === 'RUNNING'`.
- [ ] Reconnecting banner displays when `isReconnecting` is true.
- [ ] `App.tsx` initializes profile on mount and renders dark industrial shell.
- [ ] Vitest component tests pass cleanly.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] TypeScript compilation passes with zero errors
