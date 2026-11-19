---
phase: 3
plan: 4
wave: 3
depends_on:
  - "1"
  - "2"
files_modified:
  - warehouse_sim/frontend/src/components/orders/AutoWaveConfigPanel.tsx
  - warehouse_sim/frontend/src/components/orders/__tests__/AutoWaveConfigPanel.test.tsx
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "AutoWaveConfigPanel allows toggling auto_generate_pios ON/OFF, modifying order_arrival_interval_s (with reschedule_pending_wave), and switching auto_mode among statistical, exact_repeat, and exact_queue."
    - "In statistical auto_mode, users can configure strategy_name, nullable auto_wave_batch_size (Auto vs explicit count), avg_items_needed_per_order, sku_count_distribution, avg_cases_per_item, cases_per_item_distribution, simultaneous_items_picked, planned_start_lead_time_s, and staging_slack_time_s."
    - "In exact_repeat mode, users configure exact_orders via ExactOrdersEditor; in exact_queue mode, users build/reorder/duplicate/remove waves in exact_wave_queue, view active cursor/remaining waves, select queue_exhausted_behavior (stop vs fallback_statistical), and trigger reset_exact_wave_cursor."
    - "Client-side validation prevents avoidable 422 errors (e.g. empty exact template/queue when auto_generate_pios is enabled) while displaying server API errors cleanly without closing the modal."
  artifacts:
    - "warehouse_sim/frontend/src/components/orders/AutoWaveConfigPanel.tsx implements the full Automatic Wave configuration UI"
    - "warehouse_sim/frontend/src/components/orders/__tests__/AutoWaveConfigPanel.test.tsx verifies all three auto modes, queue manipulation, validation, and PUT submission"
  key_links:
    - "AutoWaveConfigPanel delegates exact SKU/case editing to ExactOrdersEditor, validation to validateAutoWaveConfigDraft from utils/orderBuilder.ts, and persistence to updateOrdersConfig"
---

# Plan 3.4: `AutoWaveConfigPanel` Component for Live Automatic Wave Configuration

## Objective
Create `<AutoWaveConfigPanel />` for editing live `PIOGeneratorConfig` automatic wave settings (`auto_generate_pios`, `order_arrival_interval_s`, `auto_mode`, statistical parameters + nullable `auto_wave_batch_size`, `exact_repeat` template, and `exact_queue` multi-wave sequence with cursor reset & exhaustion handling), backed by thorough component tests.

Purpose: Give users complete live control over automatic wave generation inside the `Automatic Waves` tab of `OrderGeneratorModal` while reusing `ExactOrdersEditor` and `orderBuilder` validation.
Output: `AutoWaveConfigPanel.tsx` and `AutoWaveConfigPanel.test.tsx` passing all Vitest checks.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/phases/3/RESEARCH.md`
- `warehouse_sim/backend/schemas.py` (lines 148-281)
- `warehouse_sim/frontend/src/types/warehouse.ts`
- `warehouse_sim/frontend/src/utils/orderBuilder.ts`
- `warehouse_sim/frontend/src/components/orders/ExactOrdersEditor.tsx`

## Tasks

<task type="auto">
  <name>Create AutoWaveConfigPanel component supporting statistical, exact_repeat, and exact_queue wave config</name>
  <files>
    warehouse_sim/frontend/src/components/orders/AutoWaveConfigPanel.tsx
  </files>
  <action>
    Create `warehouse_sim/frontend/src/components/orders/AutoWaveConfigPanel.tsx` accepting live `ordersConfig: PIOConfigResponse | null`, `isLoading: boolean`, `isSaving: boolean`, `onSave: (req: UpdatePIOConfigRequest) => Promise<PIOConfigResponse>`, `onRefresh?: () => void`, and `onCancel?: () => void`.

    Steps:
    1. Loading / empty state:
       - If `!ordersConfig && isLoading`: show clean loading spinner (`Loading automatic wave configuration...`).
       - If `!ordersConfig && !isLoading`: show empty-state message with optional `Retry` button (`onRefresh`).
    2. Live Status Summary card at top of panel:
       - Shows current live backend status: `Auto-Gen: ON/OFF`, `Mode: ${ordersConfig.auto_mode}`, `Interval: ${ordersConfig.order_arrival_interval_s}s`, `Next Wave: ${ordersConfig.next_wave_sim_time !== null ? formatTimelineTime(ordersConfig.next_wave_sim_time) : 'None'}`.
       - When `ordersConfig.auto_mode === 'exact_queue'`: shows `Queue Cursor: ${ordersConfig.exact_wave_cursor} / ${ordersConfig.exact_wave_queue.length} (${ordersConfig.remaining_exact_waves} remaining)`.
    3. Local draft state synchronized from `ordersConfig` via `useEffect` (whenever `ordersConfig` reference updates after load/save/rewind):
       - `autoGeneratePios: boolean`
       - `orderArrivalIntervalS: number`
       - `reschedulePendingWave: boolean` (default `true`)
       - `autoMode: AutoGenerationMode`
       - Statistical fields: `strategyName`, `useExplicitBatchSize: boolean` (`auto_wave_batch_size !== null`), `autoWaveBatchSize: number` (default `ordersConfig.auto_wave_batch_size ?? 5`), `avgItemsNeededPerOrder`, `skuCountDistribution`, `avgCasesPerItem`, `casesPerItemDistribution`, `simultaneousItemsPicked`, `plannedStartLeadTimeS`, `stagingSlackTimeS`.
       - `exactOrders: ExactOrderSpec[]` (seeded with `ordersConfig.exact_orders` cloned cleanly; if switching to `exact_repeat` while `exactOrders.length === 0`, initialize 1 blank order via `createEmptyExactOrder(ordersConfig.available_items)` for smooth UX, or keep empty and let user click `+ Add Order` — auto-seeding 1 default order on first switch to empty `exact_repeat` is super user-friendly!).
       - `exactWaveQueue: ExactOrderSpec[][]` (seeded from `ordersConfig.exact_wave_queue`; similarly when switching to `exact_queue` with `exactWaveQueue.length === 0`, auto-seed `[ [createEmptyExactOrder(ordersConfig.available_items)] ]`).
       - `queueExhaustedBehavior: QueueExhaustedBehavior` (`'stop' | 'fallback_statistical'`).
       - `resetCursor: boolean` (default `false`; include `reset_exact_wave_cursor: true` in payload if toggled on OR offer a dedicated `"Reset Queue Cursor"` checkbox/button!).
    4. Controls & Sections:
       - **Master Toggle & Timing**:
         - Accessible toggle button/checkbox (`aria-label="Enable automatic PIO generation"` / `data-testid="auto-config-toggle"`).
         - `Wave Interval (s)` numeric input (`aria-label="Wave Interval (seconds)"`, `min={1}`, `step={1}`) + quick-set preset buttons (`30s`, `60s`, `120s`, `300s`).
         - Checkbox: `Reschedule pending wave immediately` (`reschedule_pending_wave`).
       - **Auto Wave Mode Selector**:
         - Three segmented buttons (`role="button"`): `Statistical`, `Exact Repeat`, `Exact Queue`.
       - **Mode 1 (`statistical`)**:
         - `Strategy` `<select>` (`statistical_multi_sku` -> `"Standard Multi-SKU"`, `abc_velocity_weighted` -> `"ABC Velocity Weighted"`, plus preserving custom strategy string if different).
         - `Wave Batch Size`: checkbox/toggle `"Fixed Wave Batch Size"` + numeric input (`aria-label="Auto Wave Batch Size"`) when checked; when unchecked, submits `auto_wave_batch_size: null` ("Auto (derived from config/clock)").
         - Numeric inputs + `<select>` distributions:
           - `Avg SKUs per Order` & `SKU Count Distribution` (`POISSON`, `NORMAL`, `FIXED`)
           - `Avg Cases per SKU` & `Cases Distribution` (`POISSON`, `NORMAL`, `UNIFORM`, `FIXED`)
           - `Simultaneous Items Picked`, `Planned Start Lead Time (s)`, `Staging Slack Time (s)`
       - **Mode 2 (`exact_repeat`)**:
         - Renders `<ExactOrdersEditor orders={exactOrders} onChange={setExactOrders} availableItems={ordersConfig.available_items} targetCubature={ordersConfig.target_cubature} minOrders={0} testIdPrefix="repeat-exact" />`.
       - **Mode 3 (`exact_queue`)**:
         - `Queue Exhausted Behavior` `<select>` (`stop` -> `"Stop automatic generation"`, `fallback_statistical` -> `"Fallback to statistical waves"`).
         - Checkbox: `Reset wave queue cursor to Wave 1 on save` (`reset_exact_wave_cursor: true` when checked).
         - Wave cards (`exactWaveQueue.map((wave, waveIdx) => ...)`):
           - Header badge: `Wave #${waveIdx + 1}` + live cursor status badge (`Completed` if `waveIdx < ordersConfig.exact_wave_cursor`, `Next Wave` if `waveIdx === ordersConfig.exact_wave_cursor`, `Queued` otherwise).
           - Wave actions: `Move Up`, `Move Down`, `Duplicate Wave`, `Remove Wave` (`aria-label="Remove wave ${waveIdx + 1}"`, etc.).
           - Inner `<ExactOrdersEditor orders={wave} onChange={...} availableItems={ordersConfig.available_items} targetCubature={ordersConfig.target_cubature} minOrders={1} testIdPrefix={`queue-wave-${waveIdx}`} />`.
         - `+ Add Wave to Queue` button appending `[createEmptyExactOrder(ordersConfig.available_items)]`.
    5. Validation, Error Banner & Save Submission:
       - Validate draft with `validateAutoWaveConfigDraft(...)` before calling `onSave`.
       - Build minimal/clean `UpdatePIOConfigRequest` matching `autoMode`:
         - Always include `auto_generate_pios`, `order_arrival_interval_s`, `reschedule_pending_wave`, `auto_mode`.
         - Include statistical fields (`strategy_name`, `auto_wave_batch_size: useExplicitBatchSize ? autoWaveBatchSize : null`, `avg_items_needed_per_order`, `sku_count_distribution`, `avg_cases_per_item`, `cases_per_item_distribution`, `simultaneous_items_picked`, `planned_start_lead_time_s`, `staging_slack_time_s`).
         - When `autoMode === 'exact_repeat'`, include `exact_orders: exactOrders.map(sanitizeExactOrder)`.
         - When `autoMode === 'exact_queue'`, include `exact_wave_queue: exactWaveQueue.map((w) => w.map(sanitizeExactOrder))`, `queue_exhausted_behavior`, and if `resetCursor` is checked, `reset_exact_wave_cursor: true`.
       - Show inline error banner (`role="alert"`, `data-testid="auto-config-error-banner"`) on client validation error or `onSave` rejection; show emerald confirmation banner (`data-testid="auto-config-success-banner"`, `"Automatic wave configuration saved"`) on success.
       - Footer actions: `Discard Changes` (resets draft to `ordersConfig`), `Close` (if `onCancel` provided), and `Save Auto-Wave Config` submit button.

    AVOID: Sending `null` on non-nullable `UpdatePIOConfigRequest` fields (only `auto_wave_batch_size` and `reset_exact_wave_cursor` may be `null`; every other field must be omitted or non-null) because backend `UpdatePIOConfigRequest` rejects `null` with HTTP 422.
    AVOID: Sending empty `[]` inner waves in `exact_wave_queue` because backend `PIOGeneratorConfig` rejects empty inner waves even when `auto_generate_pios` is `false`.
  </action>
  <verify>
    npm --prefix warehouse_sim/frontend exec tsc -- --noEmit
  </verify>
  <done>
    `AutoWaveConfigPanel.tsx` compiles cleanly under `tsc --noEmit` with zero errors.
  </done>
</task>

<task type="auto">
  <name>Add Vitest component tests for AutoWaveConfigPanel covering all auto modes and queue actions</name>
  <files>
    warehouse_sim/frontend/src/components/orders/__tests__/AutoWaveConfigPanel.test.tsx
  </files>
  <action>
    Create `warehouse_sim/frontend/src/components/orders/__tests__/AutoWaveConfigPanel.test.tsx` verifying every automatic wave configuration workflow.

    Steps:
    1. Define a reusable `mockOrdersConfig: PIOConfigResponse` fixture with 2 `available_items` (`SKU-1001`, `SKU-2002`) and `target_cubature`.
    2. Test **Loading & Empty states**: displays spinner when `ordersConfig === null && isLoading === true`, and retry button when unavailable.
    3. Test **Statistical Auto-Wave editing**:
       - Toggle `auto_generate_pios`, update `order_arrival_interval_s` via preset (`30s`) or input (`45`), toggle explicit `auto_wave_batch_size` (`6`) vs clearing back to `null`, change `strategy_name` to `abc_velocity_weighted` and distributions (`FIXED` / `UNIFORM`), click `Save Auto-Wave Config`, and assert `onSave` receives exact expected `UpdatePIOConfigRequest` including `auto_wave_batch_size: 6` (and `null` when unchecked) and displays `auto-config-success-banner`.
    4. Test **Exact Repeat mode**:
       - Switch to `Exact Repeat`, verify `ExactOrdersEditor` renders, edit SKU/cases, click `Save Auto-Wave Config`, and verify `onSave` receives `auto_mode: 'exact_repeat'` and sanitized `exact_orders`.
       - Remove all orders while `auto_generate_pios` is ON and verify client-side validation blocks `onSave` and renders `auto-config-error-banner`.
    5. Test **Exact Queue mode**:
       - Switch to `Exact Queue`, add a 2nd wave (`Add Wave to Queue`), reorder waves (`Move Up`/`Move Down`), select `queue_exhausted_behavior: 'fallback_statistical'`, check cursor reset, save, and verify `onSave` receives ordered `exact_wave_queue` (2 waves), `queue_exhausted_behavior: 'fallback_statistical'`, and `reset_exact_wave_cursor: true`.
       - Verify cursor status badges (`Completed`, `Next Wave`, `Queued`) render accurately when `exact_wave_cursor === 1` on a 3-wave queue.
    6. Test **API Error Handling**:
       - Mock `onSave` rejecting with `Error('Unknown PIO strategy')` and assert `auto-config-error-banner` displays the error message cleanly.

    AVOID: Testing implementation internals; query via accessible roles, labels, and `data-testid`s.
  </action>
  <verify>
    npm --prefix warehouse_sim/frontend test -- src/components/orders/__tests__/AutoWaveConfigPanel.test.tsx
  </verify>
  <done>
    All tests in `AutoWaveConfigPanel.test.tsx` pass cleanly with zero TypeScript errors.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `AutoWaveConfigPanel.tsx` supports toggling `auto_generate_pios`, changing `order_arrival_interval_s`, editing statistical wave settings (including nullable `auto_wave_batch_size`), configuring `exact_repeat` templates, and managing `exact_queue` wave sequences + exhaustion + cursor reset.
- [ ] Client validation and API 422 error display work cleanly without leaving stale payloads.
- [ ] `AutoWaveConfigPanel.test.tsx` passes completely.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] `tsc --noEmit` and `AutoWaveConfigPanel.test.tsx` pass cleanly
