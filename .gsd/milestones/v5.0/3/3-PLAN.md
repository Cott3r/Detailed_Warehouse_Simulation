---
phase: 3
plan: 3
wave: 2
depends_on:
  - "1"
files_modified:
  - warehouse_sim/frontend/src/components/ControlHeader.tsx
  - warehouse_sim/frontend/src/components/__tests__/ControlHeader.test.tsx
  - warehouse_sim/frontend/src/__tests__/App.test.tsx
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "ControlHeader displays live automatic order generation status (AUTO ON/OFF, mode Stat/Repeat/Queue N left, interval order_arrival_interval_s, and next wave sim_time) whenever ordersConfig is loaded, without breaking any existing header controls or tests when ordersConfig is null."
    - "Users can toggle auto_generate_pios directly from ControlHeader via a quick toggle button (calling updateOrdersConfig, or opening the Automatic Waves modal tab if enabling exact_repeat/exact_queue with empty template/queue) or click the status pill to jump straight to Automatic Waves settings."
    - "While the simulation runs past ordersConfig.next_wave_sim_time, ControlHeader triggers a guarded once-per-wave fetchOrdersConfig() refresh so next_wave_sim_time, exact_wave_cursor, and remaining_exact_waves stay accurate live."
    - "App.test.tsx mocks fetchOrdersConfig/updateOrdersConfig cleanly alongside existing store actions so all existing App shell and routing tests pass without unmocked fetch requests."
  artifacts:
    - "warehouse_sim/frontend/src/components/ControlHeader.tsx includes Auto-Wave status readout, quick toggle, Auto-tab shortcut, and guarded wave-crossing refresh"
    - "warehouse_sim/frontend/src/components/__tests__/ControlHeader.test.tsx tests all new Auto-Wave header behaviors alongside existing tests"
    - "warehouse_sim/frontend/src/__tests__/App.test.tsx updates beforeEach store mocks cleanly and passes all tests"
  key_links:
    - "ControlHeader reads ordersConfig, isUpdatingOrdersConfig, fetchOrdersConfig, updateOrdersConfig, and setOrderModalOpen from useSimStore"
    - "ControlHeader uses formatTimelineTime from utils/orderTimeline.ts to render next_wave_sim_time consistently with Sim Time"
---

# Plan 3.3: `ControlHeader` Auto-Wave Status Indicator, Quick Toggle & Live Refresh

## Objective
Add a live Automatic Order Generation status indicator, quick ON/OFF toggle, Auto-Wave modal shortcut, and wave-crossing config refresh into `ControlHeader.tsx`, while updating `ControlHeader.test.tsx` and `App.test.tsx` with zero regressions.

Purpose: Give operators constant visibility into automatic PIO wave behavior (`ON`/`OFF`, mode, `order_arrival_interval_s`, `next_wave_sim_time`, and remaining queued waves) and one-click toggle/configuration access directly from the top control strip.
Output: Updated `ControlHeader.tsx`, `ControlHeader.test.tsx`, and `App.test.tsx` passing all Vitest checks.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/ROADMAP.md`
- `.gsd/phases/3/RESEARCH.md`
- `warehouse_sim/frontend/src/components/ControlHeader.tsx`
- `warehouse_sim/frontend/src/utils/orderTimeline.ts`
- `warehouse_sim/frontend/src/components/__tests__/ControlHeader.test.tsx`
- `warehouse_sim/frontend/src/__tests__/App.test.tsx`

## Tasks

<task type="auto">
  <name>Add Auto-Wave status readout, quick toggle, Auto-tab shortcut, and guarded live refresh to ControlHeader.tsx</name>
  <files>
    warehouse_sim/frontend/src/components/ControlHeader.tsx
  </files>
  <action>
    Update `warehouse_sim/frontend/src/components/ControlHeader.tsx` to render live automatic order generation controls whenever `ordersConfig` is populated and refresh `ordersConfig` once per wave crossing during live simulation runs.

    Steps:
    1. Import `useEffect`, `useRef` from `'react'`, `Repeat` (or `RefreshCw` / `Radio`) from `'lucide-react'`, and `formatTimelineTime` from `'../utils/orderTimeline'`.
    2. Read from `useSimStore()`:
       - `ordersConfig`
       - `isUpdatingOrdersConfig`
       - `fetchOrdersConfig`
       - `updateOrdersConfig`
    3. Guarded wave-crossing refresh `useEffect`:
       - Track `lastRefreshedWaveTimeRef = useRef<number | null>(null)`.
       - Reset `lastRefreshedWaveTimeRef.current = null` when `activeProfileId` or `activeStateId` or `ordersConfig?.next_wave_sim_time` changes.
       - When `activeProfileId && ordersConfig !== null && ordersConfig.auto_generate_pios && ordersConfig.next_wave_sim_time !== null && snapshot && snapshot.mode === 'LIVE' && snapshot.sim_time >= ordersConfig.next_wave_sim_time`:
         - If `lastRefreshedWaveTimeRef.current !== ordersConfig.next_wave_sim_time`, record `lastRefreshedWaveTimeRef.current = ordersConfig.next_wave_sim_time` and call `void fetchOrdersConfig?.()`.
       - NOTE: When `ordersConfig` is `null` (such as in baseline `ControlHeader.test.tsx` and `App.test.tsx`), do NOT trigger `fetchOrdersConfig` on mount — `loadProfile` and `OrderGeneratorModal` open handle initial fetch.
    4. Render compact Auto-Wave status & quick toggle block next to `"Generate Orders"` ONLY when `ordersConfig !== null`:
       - Toggle button (`data-testid="auto-wave-toggle-btn"`, `aria-label="Toggle automatic order generation"`, `disabled={Boolean(isUpdatingOrdersConfig)}`):
         - Displays `AUTO ON` (emerald pill) when `ordersConfig.auto_generate_pios` is `true`, or `AUTO OFF` (amber/slate pill) when `false`.
         - On click: if enabling (`!ordersConfig.auto_generate_pios`) while `(ordersConfig.auto_mode === 'exact_repeat' && ordersConfig.exact_orders.length === 0) || (ordersConfig.auto_mode === 'exact_queue' && ordersConfig.exact_wave_queue.length === 0)`, open the modal directly to the Auto tab (`setOrderModalOpen(true, 'auto')`) instead of sending a guaranteed-422 toggle; otherwise call `void updateOrdersConfig?.({ auto_generate_pios: !ordersConfig.auto_generate_pios })` (wrapped in try/catch or `.catch(() => undefined)` so errors surface via `lastError` cleanly without unhandled rejections).
       - Config / Status button (`data-testid="auto-wave-status-pill"`, `aria-label="Configure automatic order waves"`, `title="Open automatic wave configuration"`, clicking calls `setOrderModalOpen(true, 'auto')`):
         - Shows compact mode label (`Stat`, `Repeat`, or `Queue ${ordersConfig.remaining_exact_waves} left`) + interval (`${ordersConfig.order_arrival_interval_s}s`) + when `ordersConfig.auto_generate_pios && ordersConfig.next_wave_sim_time !== null`: `Next ${formatTimelineTime(ordersConfig.next_wave_sim_time)}`.
    5. Verify `"Generate Orders"` button remains untouched (`setOrderModalOpen(true)` or `setOrderModalOpen(true, 'manual')`) with exact accessible name `'Generate Orders'`.

    AVOID: Including the substring `"switch to"` in ANY `title` attribute in `ControlHeader.tsx`, because `ControlHeader.test.tsx:238,294` explicitly asserts `expect(screen.queryByTitle(/switch to/i)).not.toBeInTheDocument()`.
    AVOID: Including `"Generate Orders"` inside the `aria-label` or visible text of the new Auto-Wave buttons, because `ControlHeader.test.tsx:272` uses `getByRole('button', { name: /Generate Orders/i })` expecting a single button match.
  </action>
  <verify>
    npm --prefix warehouse_sim/frontend exec tsc -- --noEmit
  </verify>
  <done>
    `ControlHeader.tsx` compiles cleanly with `tsc --noEmit` and renders Auto-Wave status/toggle controls when `ordersConfig` is present.
  </done>
</task>

<task type="auto">
  <name>Update ControlHeader.test.tsx and App.test.tsx with Auto-Wave tests and clean store mocks</name>
  <files>
    warehouse_sim/frontend/src/components/__tests__/ControlHeader.test.tsx
    warehouse_sim/frontend/src/__tests__/App.test.tsx
  </files>
  <action>
    Update `ControlHeader.test.tsx` to preserve every existing test and verify the new Auto-Wave controls, and update `App.test.tsx`'s `beforeEach` store mocks so `OrderGeneratorModal` opening never fires unmocked network fetches.

    Steps:
    1. In `warehouse_sim/frontend/src/components/__tests__/ControlHeader.test.tsx`:
       - Set `ordersConfig: null`, `isUpdatingOrdersConfig: false`, `fetchOrdersConfig: vi.fn().mockResolvedValue(null)`, `updateOrdersConfig: vi.fn().mockResolvedValue(null)` in `beforeEach` (so every existing test starts cleanly with `ordersConfig: null` without leaking state from earlier tests in the same file).
       - Add new tests:
         - Renders `AUTO ON`, interval (`120s`), mode (`Stat` / `Repeat` / `Queue 2 left`), and formatted `Next 00:03:00` when `ordersConfig` is populated.
         - Clicking `data-testid="auto-wave-toggle-btn"` calls `updateOrdersConfig({ auto_generate_pios: false })` when currently ON, and `updateOrdersConfig({ auto_generate_pios: true })` when OFF in `statistical` mode.
         - Clicking `data-testid="auto-wave-toggle-btn"` when OFF in `exact_repeat` mode with empty `exact_orders` opens modal directly on `'auto'` tab (`setOrderModalOpen(true, 'auto')`) without calling `updateOrdersConfig`.
         - Clicking `data-testid="auto-wave-status-pill"` calls `setOrderModalOpen(true, 'auto')`.
         - Advancing `snapshot.sim_time` past `ordersConfig.next_wave_sim_time` in `LIVE` mode triggers `fetchOrdersConfig` exactly once until `next_wave_sim_time` updates.
    2. In `warehouse_sim/frontend/src/__tests__/App.test.tsx`:
       - Add `ordersConfig: null`, `isLoadingOrdersConfig: false`, `isUpdatingOrdersConfig: false`, `orderModalTab: 'manual'`, `fetchOrdersConfig: vi.fn().mockResolvedValue(null)`, `updateOrdersConfig: vi.fn().mockResolvedValue(null)` to `beforeEach` alongside `fetchProfiles`, `loadProfile`, `fetchTimeline`, `fetchZoneDetail`, `fetchOrderTimeline`.
       - Keep ALL existing assertions in `App.test.tsx` intact.

    AVOID: Modifying or relaxing any existing assertions in `ControlHeader.test.tsx` or `App.test.tsx`.
  </action>
  <verify>
    npm --prefix warehouse_sim/frontend test -- src/components/__tests__/ControlHeader.test.tsx src/__tests__/App.test.tsx
  </verify>
  <done>
    All existing and new tests in `ControlHeader.test.tsx` and `App.test.tsx` pass with 0 failures and 0 unmocked fetch warnings.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `ControlHeader.tsx` displays live Auto-Wave status (`AUTO ON`/`OFF`, mode, interval, next wave time, remaining queue waves) when `ordersConfig` is populated.
- [ ] `ControlHeader.tsx` supports quick toggle, direct Auto-Wave tab jump, and guarded live wave-crossing refresh.
- [ ] Zero regressions in `ControlHeader.test.tsx` and `App.test.tsx`.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] `tsc --noEmit` and targeted Vitest suites pass cleanly
