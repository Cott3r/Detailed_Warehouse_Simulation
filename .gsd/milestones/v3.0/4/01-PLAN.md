---
phase: 4
plan: 01
wave: 1
depends_on: []
files_modified:
  - warehouse_sim/frontend/src/store/useSimStore.ts
  - warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts
  - warehouse_sim/frontend/src/hooks/useSimAutoRefresh.ts
  - warehouse_sim/frontend/src/hooks/__tests__/useSimAutoRefresh.test.ts
  - warehouse_sim/frontend/src/utils/orderTimeline.ts
  - warehouse_sim/frontend/src/utils/__tests__/orderTimeline.test.ts
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "useSimStore tracks dataRevision (incremented on generateOrders, rewindToTime, and loadProfile; reset to 0 on reset) and passes replaySimTime to api.getEntityDetail when mode is REPLAY."
    - "useSimAutoRefresh triggers exactly once on initial mount, re-fetches immediately on scopeKey (profile/state/zone/replay/filter) or dataRevision changes and on non-RUNNING simTime transitions (step/pause/rewind), and throttles live RUNNING updates without double-firing on mount."
    - "orderTimeline utilities compute NaN-safe continuous sim_time bounds (handling t=0, empty orders, and future SLA deadlines), axis ticks, minimum-width stage segments for zero-duration stages, and search filtering."
  artifacts:
    - "warehouse_sim/frontend/src/store/useSimStore.ts"
    - "warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts"
    - "warehouse_sim/frontend/src/hooks/useSimAutoRefresh.ts"
    - "warehouse_sim/frontend/src/hooks/__tests__/useSimAutoRefresh.test.ts"
    - "warehouse_sim/frontend/src/utils/orderTimeline.ts"
    - "warehouse_sim/frontend/src/utils/__tests__/orderTimeline.test.ts"
  key_links:
    - "useSimStore.selectEntity -> api.getEntityDetail using replaySimTime in REPLAY mode"
    - "useSimAutoRefresh -> ZoneDetailPage and OrderTimelinePage refresh triggers via scopeKey, simTime, runStatus, and dataRevision"
    - "orderTimeline utilities -> OrderTimelineChart coordinate and stage geometry calculations"
---

# Plan 4.01: Store Live-Sync Enhancements, Throttled Auto-Refresh Hook & Order Timeline Geometry

## Objective
Establish the Wave 1 foundation for Phase 4 by adding mutation revision tracking and REPLAY-aware entity inspection to `useSimStore.ts`, building a reusable throttled auto-refresh hook (`useSimAutoRefresh.ts`) so Zone Detail and Order Timeline views stay synchronized across Live Play, Pause, Step, Rewind, Order Generation, and Profile/State switching, and implementing pure continuous-time geometry helpers (`orderTimeline.ts`) for `/orders`.

## Context
Load these files for context:
- [.gsd/SPEC.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/SPEC.md)
- [.gsd/ROADMAP.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/ROADMAP.md)
- [.gsd/phases/4/RESEARCH.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/phases/4/RESEARCH.md)
- [warehouse_sim/frontend/src/types/warehouse.ts](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/frontend/src/types/warehouse.ts)
- [warehouse_sim/frontend/src/store/useSimStore.ts](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/frontend/src/store/useSimStore.ts)
- [warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts)
- [warehouse_sim/frontend/src/components/ReplayTimeline.tsx](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/frontend/src/components/ReplayTimeline.tsx)

## Tasks

<task type="auto">
  <name>Enhance useSimStore with dataRevision tracking and REPLAY-aware selectEntity timestamp</name>
  <files>
    warehouse_sim/frontend/src/store/useSimStore.ts
    warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts
  </files>
  <action>
    Update `warehouse_sim/frontend/src/store/useSimStore.ts` and its unit tests:
    1. Add `dataRevision: number` to `SimState` and initialize it to `0` in `initialState` (automatically cleared back to `0` by `reset()`).
    2. Increment `dataRevision: get().dataRevision + 1` inside:
       - `loadProfile` (when new snapshot/state loads)
       - `generateOrders` (so mounted Order Timeline / Zone Detail views know new orders exist even when `sim_time` stays unchanged while paused)
       - `rewindToTime` (so mounted views refresh even if rewinding to the same or slightly earlier time)
    3. Update `selectEntity` (`useSimStore.ts:407-433`) to compute:
       `const { activeProfileId, snapshot, mode, replaySimTime } = get();`
       `const targetSimTime = mode === 'REPLAY' && replaySimTime !== null ? replaySimTime : snapshot?.sim_time;`
       and pass `targetSimTime` to `api.getEntityDetail(activeProfileId, entityId, targetSimTime)`.
    4. Keep `isLoadingZoneDetail` and `isLoadingOrderTimeline` state transitions unchanged inside `fetchZoneDetail` and `fetchOrderTimeline`.
    5. Add tests in `warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts` verifying:
       - `dataRevision` increments on `loadProfile`, `generateOrders`, and `rewindToTime`, and resets to `0` on `reset()`.
       - `selectEntity` passes `replaySimTime` when `mode === 'REPLAY'` and `replaySimTime !== null`, and passes `snapshot?.sim_time` when `mode === 'LIVE'`.

    AVOID: Calling `fetchZoneDetail` or `fetchOrderTimeline` unconditionally inside `loadProfile` or `onSnapshot`, because that would inflate network traffic when the user is on `/` Overview and break existing `useSimStore.test.ts` expectations (`orderSpy not called`).
    USE: Lightweight `dataRevision` counter increments so only active mounted detail/timeline pages reactively refresh.
  </action>
  <verify>
    ./warehouse_sim/frontend/node_modules/.bin/tsc -p warehouse_sim/frontend/tsconfig.json --noEmit && npm --prefix warehouse_sim/frontend test -- src/store/__tests__/useSimStore.test.ts
  </verify>
  <done>
    `useSimStore.ts` exposes `dataRevision` and REPLAY-aware `selectEntity`, `tsc --noEmit` passes with 0 errors, and all `useSimStore.test.ts` cases pass.
  </done>
</task>

<task type="auto">
  <name>Create useSimAutoRefresh hook for throttled live polling and immediate state/step/rewind sync</name>
  <files>
    warehouse_sim/frontend/src/hooks/useSimAutoRefresh.ts
    warehouse_sim/frontend/src/hooks/__tests__/useSimAutoRefresh.test.ts
  </files>
  <action>
    Create `warehouse_sim/frontend/src/hooks/useSimAutoRefresh.ts` and unit tests in `warehouse_sim/frontend/src/hooks/__tests__/useSimAutoRefresh.test.ts`:
    1. Define and export `UseSimAutoRefreshOptions`:
       - `enabled: boolean`
       - `scopeKey: string` (caller passes `${activeProfileId}|${activeStateId}|...`)
       - `simTime: number | null | undefined`
       - `runStatus: SimulationRunStatus | null | undefined`
       - `mode?: SimMode | null`
       - `dataRevision?: number`
       - `throttleMs?: number` (default `750`)
       - `onRefresh: () => void | Promise<unknown>`
    2. Implement deterministic refresh scheduling using refs (`onRefreshRef`, `lastFetchedRef`, `lastFetchMsRef`, `timerRef`) so unstable `onRefresh` callbacks never cause duplicate fetches:
       - When `!enabled`, clear any pending timer and reset `lastFetchedRef` so re-enabling fetches cleanly.
       - On first enabled render OR when `scopeKey` changes OR `dataRevision` changes:
         clear pending timer, update `lastFetchedRef` and `lastFetchMsRef = Date.now()`, and invoke `onRefreshRef.current()` immediately once.
       - On subsequent updates where `scopeKey` and `dataRevision` match `lastFetchedRef`:
         - If `simTime === lastFetchedRef.current.simTime && runStatus === lastFetchedRef.current.runStatus`, do nothing (prevents duplicate mount calls!).
         - If `runStatus !== 'RUNNING'` or `mode === 'REPLAY'`: clear pending timer, update `lastFetchedRef` and `lastFetchMsRef`, and invoke `onRefreshRef.current()` immediately (ensures immediate refresh on Pause, Completed, Step, Rewind, and Replay scrub).
         - If `runStatus === 'RUNNING'` and `simTime !== lastFetchedRef.current.simTime`:
           compute `elapsed = Date.now() - lastFetchMsRef.current`. If `elapsed >= throttleMs`, clear timer, update refs, and call `onRefreshRef.current()` immediately; otherwise, if no trailing timer is active, schedule a single `setTimeout` for `throttleMs - elapsed` that updates refs to the latest snapshot values (via latest-value ref) and invokes `onRefreshRef.current()`.
       - Clean up `timerRef.current` on unmount.
    3. Write thorough tests in `useSimAutoRefresh.test.ts` using `vi.useFakeTimers()` and `@testing-library/react` `renderHook`:
       - Fires `onRefresh` exactly once on mount (no double call even if parent re-renders with identical `simTime`/`runStatus`).
       - Fires immediately when `scopeKey` changes (profile/state/route/filter switch) or `dataRevision` increments.
       - Throttles rapid `simTime` ticks during `RUNNING` (`throttleMs: 750`), emits trailing update, and fires immediately when `runStatus` switches to `'PAUSED'`.
       - Fires immediately when `simTime` changes while `'PAUSED'` (step / rewind) and clears pending timers on unmount.

    AVOID: Putting `onRefresh` directly in the main `useEffect` dependency array or triggering a redundant timer on initial mount, because existing `App.test.tsx` asserts `fetchOrderTimeline` is called `1` time on initial mount.
    USE: `useRef` for `onRefresh` and `lastFetchedRef` comparison to guarantee single-shot mount execution plus clean trailing throttle.
  </action>
  <verify>
    ./warehouse_sim/frontend/node_modules/.bin/tsc -p warehouse_sim/frontend/tsconfig.json --noEmit && npm --prefix warehouse_sim/frontend test -- src/hooks/__tests__/useSimAutoRefresh.test.ts
  </verify>
  <done>
    `useSimAutoRefresh` handles mount-once, throttled `RUNNING` refresh, immediate `PAUSED`/`STEP`/`REWIND`/`dataRevision`/`scopeKey` sync, and passes all unit tests in `useSimAutoRefresh.test.ts`.
  </done>
</task>

<task type="auto">
  <name>Create continuous sim_time order timeline geometry & filtering utilities</name>
  <files>
    warehouse_sim/frontend/src/utils/orderTimeline.ts
    warehouse_sim/frontend/src/utils/__tests__/orderTimeline.test.ts
  </files>
  <action>
    Create `warehouse_sim/frontend/src/utils/orderTimeline.ts` and `warehouse_sim/frontend/src/utils/__tests__/orderTimeline.test.ts`:
    1. Export `STAGE_VISUAL_META: Record<OrderLifecycleStage, { label: string; shortLabel: string; barClass: string; badgeClass: string; dotColor: string }>` covering all 6 stages (`PLANNED`, `REPACKING`, `PICKING`, `SHIPPING`, `SHIPPED`, `BLOCKED`) in dark industrial Tailwind tokens matching `OrderTimelinePage.tsx`.
    2. Export `TimelineBounds` (`{ minTime: number; maxTime: number; span: number; ticks: number[] }`) and `computeTimelineBounds(orders: OrderTimelineItem[], currentSimTime: number): TimelineBounds`:
       - Collect all finite numeric timestamps across `currentSimTime`, each order's `created_sim_time`, `planned_start_time`, `planned_finish_time`, `latest_finish_time`, `shipped_sim_time`, and each stage's non-null `start_sim_time` / `end_sim_time`.
       - Guard zero/empty span: if `rawMax <= rawMin`, set `maxTime = rawMin + 60` so `span = maxTime - minTime >= 1` (never `0`, preventing `NaN%`).
       - Add small right padding (`~3%` of span when orders exist) so markers near `maxTime` aren't clipped, and pick nice step intervals (`10`, `30`, `60`, `120`, `300`, `600`, `1800`, `3600`) for `5–8` rounded ticks.
    3. Export formatting & coordinate helpers:
       - `formatTimelineTime(seconds: number): string` -> `HH:MM:SS` (handling negative/non-finite safely).
       - `formatDuration(seconds?: number | null): string` -> `--` when null/undefined, `< 60s` as `${s.toFixed(0)}s`, `>= 60s` as `${m}m ${s}s`, `>= 3600s` as `${h}h ${m}m`.
       - `timeToPercent(simTime: number, bounds: TimelineBounds): number` -> clamped `[0, 100]` percentage.
    4. Export `StageSegmentGeometry` as a discriminated union (`{ visible: false } | { visible: true; leftPct: number; widthPct: number; isZeroDuration: boolean; minWidthPx: number; startSimTime: number; endSimTime: number }`) and `computeStageSegmentStyle(stage: OrderTimelineStage, bounds: TimelineBounds, currentSimTime: number): StageSegmentGeometry`:
       - Returns `visible: false` when `stage.status === 'PENDING'` or `stage.start_sim_time == null`.
       - When `stage.stage === 'BLOCKED'` and `stage.end_sim_time == null`, sets effective `endSimTime = Math.max(start, currentSimTime)`.
       - When `stage.end_sim_time == null` for non-blocked active stages, falls back to `Math.max(start, currentSimTime)`.
       - Detects zero-duration / instantaneous spans (`Math.abs(effectiveEnd - start) < 1e-6`) and sets `isZeroDuration: true`, `minWidthPx: 6` (otherwise `minWidthPx: 4`) so instantaneous `t = 0` or zero-duration handoffs remain visible.
    5. Export `filterOrdersForDisplay(orders: OrderTimelineItem[], searchQuery: string): OrderTimelineItem[]` matching trimmed lowercase query against `pio_number` and `target_station_code`.
    6. Write unit tests in `orderTimeline.test.ts` verifying empty/all-zero timestamps (`t=0`), future `latest_finish_time`, zero-duration stage min-width, pending-stage omission, `BLOCKED` open-ended stage expansion to `currentSimTime`, `timeToPercent` clamping, and search filtering.

    AVOID: Dividing by `(maxTime - minTime)` directly without a positive span floor, which produces `NaN%` CSS styles when `sim_time === 0` and no orders exist.
    USE: `Math.max(maxTime - minTime, 1)` and clamped `[0, 100]` percentages everywhere.
  </action>
  <verify>
    ./warehouse_sim/frontend/node_modules/.bin/tsc -p warehouse_sim/frontend/tsconfig.json --noEmit && npm --prefix warehouse_sim/frontend test -- src/utils/__tests__/orderTimeline.test.ts
  </verify>
  <done>
    `orderTimeline.ts` passes TypeScript strict checks and all `orderTimeline.test.ts` unit tests pass.
  </done>
</task>

</tasks>

## Must-Haves
After all tasks complete, verify:
- [ ] `useSimStore` exposes `dataRevision` (bumped on `loadProfile`, `generateOrders`, `rewindToTime`) and `selectEntity` uses `replaySimTime` when `mode === 'REPLAY'`.
- [ ] `useSimAutoRefresh` handles single-shot mount, throttled `RUNNING` updates, immediate `PAUSED`/`STEP`/`REWIND`/`scopeKey`/`dataRevision` sync, and clean unmount cleanup.
- [ ] `orderTimeline.ts` computes continuous `sim_time` bounds, tick axes, zero-duration-safe stage geometry, and search filtering with zero `NaN` edge cases.

## Success Criteria
- [ ] All 3 tasks verified passing
- [ ] `tsc --noEmit` and targeted Vitest suites (`useSimStore.test.ts`, `useSimAutoRefresh.test.ts`, `orderTimeline.test.ts`) pass with 0 failures
