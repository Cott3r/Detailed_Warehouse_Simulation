---
phase: 5
plan: 4
wave: 2
depends_on: ["03"]
files_modified:
  - warehouse_sim/frontend/src/components/OrderGeneratorModal.tsx
  - warehouse_sim/frontend/src/components/__tests__/OrderGeneratorModal.test.tsx
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "`OrderGeneratorModal` Manual tab (both Statistical and Exact sub-modes) provides controls to toggle and configure `max_concurrent_orders` (`>= 1`) and `stagger_gap_s` (`>= 0`, default `0`), validates them on submission, resets them cleanly on `Reset to Defaults`, and omits `max_concurrent_orders` / `stagger_gap_s` from `GenerateOrdersRequest` when the toggle is off so legacy behavior and payloads remain 100% intact."
    - "`OrderGeneratorModal` displays a compact live schedule preview summary in the Manual tab showing concurrency lanes, estimated wave/slot depth, and estimated start/finish span (including pinned-override counts in Exact mode and graceful fallback when timing metadata is absent), plus a non-blocking informational hint when `max_concurrent_orders` exceeds the physical picking station count."
    - "Automatic Waves tab (`AutoWaveConfigPanel`) remains completely unaffected."
  artifacts:
    - "warehouse_sim/frontend/src/components/OrderGeneratorModal.tsx updated with concurrency/stagger controls, validation, live schedule preview summary, and physical picking station hint."
    - "warehouse_sim/frontend/src/components/__tests__/OrderGeneratorModal.test.tsx extended with comprehensive tests for concurrency controls, Statistical/Exact submission, live preview, station hint, validation, reset, and legacy payload parity."
---

# Plan 5.4: Frontend `OrderGeneratorModal` Concurrency Controls & Live Preview

## Objective
Integrate concurrency limit (`max_concurrent_orders`) and stagger gap (`stagger_gap_s`) controls, client-side validation, and a compact live schedule preview summary (with a non-blocking physical station exceedance hint) into the Manual Batch tab of `OrderGeneratorModal.tsx` across both Statistical and Exact modes, backed by full Vitest component coverage.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/DECISIONS.md`
- `.gsd/phases/5/RESEARCH.md`
- `warehouse_sim/frontend/src/components/OrderGeneratorModal.tsx`
- `warehouse_sim/frontend/src/components/__tests__/OrderGeneratorModal.test.tsx`
- `warehouse_sim/frontend/src/utils/orderSchedulePreview.ts`
- `warehouse_sim/frontend/src/utils/orderTimeline.ts`
- `warehouse_sim/frontend/src/store/useSimStore.ts`

## Tasks

<task type="auto">
  <name>Add Manual-tab concurrency controls, validation, and live schedule preview to OrderGeneratorModal.tsx</name>
  <files>
    warehouse_sim/frontend/src/components/OrderGeneratorModal.tsx
  </files>
  <action>
    Update `warehouse_sim/frontend/src/components/OrderGeneratorModal.tsx` to expose concurrency/stagger controls and a compact live schedule preview summary across Manual Statistical and Manual Exact modes.

    Steps:
    1. Imports & store access:
       - Import `computeManualBatchSchedulePreview` from `'../utils/orderSchedulePreview'` and `formatDuration`, `formatTimelineTime` from `'../utils/orderTimeline'` (reuse existing formatters!). Also import an appropriate `lucide-react` icon such as `Info` or `Layers` for the preview/hint.
       - Destructure `snapshot` alongside `ordersConfig` from `useSimStore()`.
    2. Concurrency & stagger state in `OrderGeneratorModal`:
       - Add state:
         - `const [limitConcurrency, setLimitConcurrency] = useState<boolean>(false);`
         - `const [maxConcurrentOrders, setMaxConcurrentOrders] = useState<string>('2');`
         - `const [staggerGapS, setStaggerGapS] = useState<string>('0');`
         - `const [hasEditedMaxConcurrent, setHasEditedMaxConcurrent] = useState<boolean>(false);`
       - Derive `physicalPickingStations`:
         - `const physicalPickingStations = snapshot?.picking_stations?.length ?? ordersConfig?.picking_station_count ?? null;`
       - When toggling `limitConcurrency` ON (`setLimitConcurrency(true)`), if `!hasEditedMaxConcurrent` and `physicalPickingStations != null && physicalPickingStations >= 1`, initialize `maxConcurrentOrders` to `String(physicalPickingStations)` (while keeping user-typed values untouched if already edited).
       - In `handleReset()`: set `limitConcurrency(false)`, `setHasEditedMaxConcurrent(false)`, `setMaxConcurrentOrders(String(physicalPickingStations && physicalPickingStations >= 1 ? physicalPickingStations : 2))`, `setStaggerGapS('0')`.
    3. Compute live preview (`useMemo` or derived const when Manual tab is active):
       - Resolve `simTime = snapshot?.sim_time ?? ordersConfig?.sim_time ?? 0`.
       - Resolve `effectiveLeadTimeS` and `effectiveSlackTimeS`: if `manualMode === 'statistical' && hasAdvancedOverrides` and `plannedStartLeadTimeS.trim() !== ''` and finite `>= 0`, use parsed `plannedStartLeadTimeS`; otherwise `ordersConfig?.planned_start_lead_time_s ?? 600`.
       - Parse `parsedPreviewMaxConcurrent`: if `!limitConcurrency`, `null`; else parse `maxConcurrentOrders.trim()`; if integer `>= 1`, use it, else `null`.
       - Parse `parsedPreviewGap`: parse `staggerGapS.trim() === '' ? 0 : Number(staggerGapS)`; if finite `>= 0`, use it, else `0`.
       - Call `computeManualBatchSchedulePreview(...)` with `mode: manualMode`, `simTime`, `defaultLeadTimeS: effectiveLeadTimeS`, `fastestPickingCaseTimeS: ordersConfig?.fastest_picking_case_time_s ?? null`, `transitTimeS: ordersConfig?.picking_reserve_to_station_transit_s ?? null`, `maxConcurrentOrders: parsedPreviewMaxConcurrent`, `staggerGapS: parsedPreviewGap`, `physicalPickingStations`, plus `statistical` / `exact` inputs.
    4. Validation & submission in `handleSubmit`:
       - When `limitConcurrency` is `true`:
         - Validate `maxConcurrentOrders`: trim must be non-empty, `Number.isFinite`, `Number.isInteger`, and `>= 1`. On failure, `setErrorMessage('Max concurrent orders must be an integer >= 1.')` and `return`.
         - Validate `staggerGapS`: if trimmed empty treat as `0`, else parse `Number(...)` and require `Number.isFinite` and `>= 0`. On failure, `setErrorMessage('Stagger gap must be >= 0 seconds.')` and `return`.
         - Attach `max_concurrent_orders: parsedMaxConcurrent` and `stagger_gap_s: parsedStaggerGap` to `payload` for **both** `manualMode === 'exact'` and `manualMode === 'statistical'`.
       - When `limitConcurrency` is `false` (default): do **NOT** attach `max_concurrent_orders` or `stagger_gap_s` to `payload` (preserves 100% backward compatibility with existing callers and tests!).
    5. Render UI inside the Manual `<form>` right above the Footer Buttons (shared by both `statistical` and `exact` sub-modes):
       - **Schedule Staggering & Concurrency** section (`data-testid="manual-concurrency-section"`):
         - Checkbox/switch label + input (`id="toggle-concurrency-limit"`, `data-testid="toggle-concurrency-limit"`, label `"Stagger & Limit Concurrent Picking Orders"`).
         - When `limitConcurrency` is `true`, render 2-column grid with:
           - `Max Concurrent Orders` (`id="input-max-concurrent-orders"`, `aria-label="Max Concurrent Orders"`, `type="number"`, `min={1}`, `step={1}`, `data-testid="input-max-concurrent-orders"`).
           - `Stagger Gap (s)` (`id="input-stagger-gap-s"`, `aria-label="Stagger Gap (s)"`, `type="number"`, `min={0}`, `step="any"`, `data-testid="input-stagger-gap-s"`).
       - **Non-blocking Informational Station Hint** (`data-testid="concurrency-station-hint"`):
         - Shown whenever `preview.exceedsPhysicalStations` (i.e., `limitConcurrency` is ON, `physicalPickingStations !== null`, and entered `max_concurrent_orders > physicalPickingStations`).
         - Clear non-blocking amber/sky info banner noting e.g. `Concurrency limit (${parsedPreviewMaxConcurrent}) exceeds physical picking stations (${physicalPickingStations}); excess orders share start slots and queue for a free station.` Does NOT disable the submit button.
       - **Compact Live Schedule Preview Summary** (`data-testid="manual-schedule-preview"`):
         - Compact card showing:
           - **Concurrency Lanes**: `{preview.concurrencyLanes != null ? `${preview.concurrencyLanes} lanes` : 'Unlimited (parallel)'}`
           - **Wave / Slot Depth**: `{preview.waveSlotDepth} {preview.waveSlotDepth === 1 ? 'slot' : 'slots'}` (plus pallet/order breakdown if `estimatedPallets !== totalOrders` or `pinnedOrders > 0`)
           - **Estimated Schedule Window**:
             - When `preview.estimatedStartS != null && preview.estimatedFinishS != null && preview.estimatedSpanS != null`: display formatted timestamps using `formatTimelineTime(preview.estimatedStartS)` -> `formatTimelineTime(preview.estimatedFinishS)` and span `formatDuration(preview.estimatedSpanS)` (plus raw seconds or `(start -> finish)`).
             - When timing metadata is absent (`preview.estimatedStartS != null && preview.estimatedFinishS == null`): display `Starts at ${formatTimelineTime(preview.estimatedStartS)} (span unavailable until config timing loads)`.
           - If `manualMode === 'exact' && preview.pinnedOrders > 0`: show a concise note `{preview.pinnedOrders} pinned order(s) keep explicit lead time outside lanes`.

    AVOID: Duplicating the concurrency section inside both `statistical` and `exact` JSX branches — render it once after the `manualMode === 'statistical' ? ... : ...` block so both sub-modes share identical controls and preview state.
    AVOID: Putting concurrency controls inside `AutoWaveConfigPanel` or changing any existing label strings (`Order Count (PIOs)`, `Generate Wave`, `Reset to Defaults`, etc.).
    USE: `formatTimelineTime` and `formatDuration` from `'../utils/orderTimeline'`.
  </action>
  <verify>
    cd warehouse_sim/frontend && npx tsc --noEmit && npx vitest run src/components/__tests__/OrderGeneratorModal.test.tsx
  </verify>
  <done>
    `OrderGeneratorModal.tsx` compiles cleanly, all existing tests in `OrderGeneratorModal.test.tsx` continue passing with zero modifications to legacy assertions, and the Manual tab renders concurrency controls + live preview + station hint.
  </done>
</task>

<task type="auto">
  <name>Add comprehensive Vitest tests for concurrency controls, preview, and station hint in OrderGeneratorModal.test.tsx</name>
  <files>
    warehouse_sim/frontend/src/components/__tests__/OrderGeneratorModal.test.tsx
  </files>
  <action>
    Add unit/component tests to `warehouse_sim/frontend/src/components/__tests__/OrderGeneratorModal.test.tsx` verifying all new Manual-tab concurrency controls, validation, live schedule preview, station hint, and Automatic Waves isolation.

    Steps:
    1. Update `createMockOrdersConfig` ONLY if safe? Wait — check existing tests in `OrderGeneratorModal.test.tsx` first! Do NOT mutate defaults in `createMockOrdersConfig` if any test asserts exact mock equality, OR add optional fields (`picking_station_count: 2`, `fastest_picking_case_time_s: 8`, `picking_reserve_to_station_transit_s: 20`) ONLY via per-test overrides so existing tests also verify graceful behavior both with and without timing fields! Passing them via `createMockOrdersConfig({ picking_station_count: 2, fastest_picking_case_time_s: 8, picking_reserve_to_station_transit_s: 20 })` in new tests preserves 100% of existing tests untouched AND tests the fallback path automatically!
    2. Add `test_manual_statistical_staggered_submission_preview_and_reset`:
       - Render `OrderGeneratorModal` with `ordersConfig: createMockOrdersConfig({ picking_station_count: 2, fastest_picking_case_time_s: 8, picking_reserve_to_station_transit_s: 20 })` and `count=6`.
       - Before toggling ON: verify `manual-schedule-preview` shows unlimited/parallel (`1 slot`) and `input-max-concurrent-orders` is not active/rendered.
       - Enable `toggle-concurrency-limit`, set `Max Concurrent Orders` to `2` and `Stagger Gap (s)` to `30`.
       - Assert `manual-schedule-preview` updates to reflect `2 lanes`, `3 slots` (`waveSlotDepth`), and formatted start/finish window, with NO `concurrency-station-hint` shown (`2 <= 2`).
       - Submit and assert `mockGenerateOrders` receives `{ count: 6, avg_items_needed: 4, simultaneous_items_picked: 2, avg_cases_per_item: 3, max_concurrent_orders: 2, stagger_gap_s: 30 }`.
       - Click `Generate More`, then `Reset to Defaults`, and assert `toggle-concurrency-limit` is unchecked again and preview returns to `1 slot`.
    3. Add `test_manual_exact_staggered_submission_with_pinned_override_and_station_hint`:
       - Render with `snapshot` containing `picking_stations` of length `2` (or `ordersConfig` with `picking_station_count: 2` and timing metadata).
       - Switch to `manual-mode-exact`, add 3 exact orders where Order #2 has an explicit per-order `planned_start_lead_time_s` (`20`) and Orders #1 & #3 are unpinned.
       - Enable `toggle-concurrency-limit`, set `Max Concurrent Orders` to `4` (> 2 physical stations!) and `Stagger Gap (s)` to `10`.
       - Assert `concurrency-station-hint` renders as a non-blocking hint mentioning `4` and `2` while the submit button remains enabled!
       - Assert `manual-schedule-preview` mentions the `1` pinned order outside concurrency lanes.
       - Submit and assert `mockGenerateOrders` receives `{ mode: 'exact', exact_orders: [...], max_concurrent_orders: 4, stagger_gap_s: 10 }`.
    4. Add `test_manual_concurrency_client_side_validation_and_auto_tab_isolation`:
       - Enable `toggle-concurrency-limit`, enter invalid `Max Concurrent Orders` (`0` or `1.5`), submit -> assert `generateOrders` is NOT called and `modal-error-banner` displays validation error.
       - Fix `Max Concurrent Orders` to `2`, enter negative `Stagger Gap (s)` (`-5`), submit -> assert `generateOrders` is NOT called and `modal-error-banner` displays validation error.
       - Switch to `tab-automatic-waves` and confirm `toggle-concurrency-limit` / `manual-schedule-preview` are NOT rendered in the Automatic Waves tab.

    AVOID: Modifying existing test expectations in `OrderGeneratorModal.test.tsx`.
    USE: Existing Testing Library queries (`getByTestId`, `getByLabelText`, `getByRole`) consistent with the file.
  </action>
  <verify>
    cd warehouse_sim/frontend && npx tsc --noEmit && npx vitest run src/components/__tests__/OrderGeneratorModal.test.tsx
  </verify>
  <done>
    All existing and newly added tests in `OrderGeneratorModal.test.tsx` pass alongside `tsc --noEmit`.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] Manual Batch tab (Statistical & Exact) exposes concurrency limit & stagger gap controls, validates inputs, resets cleanly, and omits concurrency fields when disabled.
- [ ] Live schedule preview summary displays concurrency lanes, wave/slot depth, start/finish span, pinned order notes, and non-blocking physical station exceedance hint.
- [ ] `tsc --noEmit` and `OrderGeneratorModal.test.tsx` Vitest suite pass cleanly.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in `OrderGeneratorModal` or `AutoWaveConfigPanel`
