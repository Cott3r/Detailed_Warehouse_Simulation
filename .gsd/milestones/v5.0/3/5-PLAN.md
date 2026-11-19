---
phase: 3
plan: 5
wave: 4
depends_on:
  - "1"
  - "2"
  - "3"
  - "4"
files_modified:
  - warehouse_sim/frontend/src/components/OrderGeneratorModal.tsx
  - warehouse_sim/frontend/src/components/__tests__/OrderGeneratorModal.test.tsx
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "OrderGeneratorModal exposes two top-level tabs: Manual Batch (with Statistical and Exact Orders sub-modes) and Automatic Waves (rendering AutoWaveConfigPanel)."
    - "When opened with an active profile, OrderGeneratorModal calls fetchOrdersConfig?.() so catalog SKUs, cubature limits, and live wave status are fresh, while keeping zero-network-call compatibility when activeProfileId is null."
    - "Manual Statistical mode preserves all 4 default labeled inputs/sliders (5, 4, 2, 3), exact 4-key payload when advanced fields are untouched, collapsible Advanced Strategy & Timing overrides (strategy_name, distributions, lead/slack time, Load Active Config Defaults), and Manual Exact mode embeds ExactOrdersEditor to submit { mode: 'exact', exact_orders }."
    - "Full frontend verification gate (tsc --noEmit && vitest run && vite build) passes with zero errors and zero regressions across all existing and new test suites."
  artifacts:
    - "warehouse_sim/frontend/src/components/OrderGeneratorModal.tsx integrates Manual (Statistical + Exact) and Automatic Waves tabs"
    - "warehouse_sim/frontend/src/components/__tests__/OrderGeneratorModal.test.tsx preserves all 6 existing tests and adds full coverage for Manual Exact, Manual Advanced Statistical, and Automatic Waves tab integration"
  key_links:
    - "OrderGeneratorModal connects useSimStore (ordersConfig, orderModalTab, fetchOrdersConfig, updateOrdersConfig, generateOrders) with ExactOrdersEditor and AutoWaveConfigPanel"
---

# Plan 3.5: `OrderGeneratorModal` Dual-Mode & Auto-Wave Integration + Full Verification

## Objective
Upgrade `OrderGeneratorModal.tsx` to unify Manual Batch generation (`Statistical` with optional advanced strategy/distribution/timing overrides + `Exact Orders` via `<ExactOrdersEditor />`) and live Automatic Wave configuration (`<AutoWaveConfigPanel />`), update `OrderGeneratorModal.test.tsx`, and pass the full `npm run verify` (`tsc --noEmit && vitest run && vite build`) gate.

Purpose: Deliver the complete user-facing Phase 3 workflow inside `OrderGeneratorModal` without breaking a single existing test assertion or contract.
Output: Updated `OrderGeneratorModal.tsx`, expanded `OrderGeneratorModal.test.tsx`, and verified green `tsc`, `vitest`, and `vite build`.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/ROADMAP.md`
- `.gsd/phases/3/RESEARCH.md`
- `warehouse_sim/frontend/src/components/OrderGeneratorModal.tsx`
- `warehouse_sim/frontend/src/components/orders/ExactOrdersEditor.tsx`
- `warehouse_sim/frontend/src/components/orders/AutoWaveConfigPanel.tsx`
- `warehouse_sim/frontend/src/utils/orderBuilder.ts`
- `warehouse_sim/frontend/src/components/__tests__/OrderGeneratorModal.test.tsx`

## Tasks

<task type="auto">
  <name>Upgrade OrderGeneratorModal.tsx with Manual (Statistical + Exact) and Automatic Waves tabs</name>
  <files>
    warehouse_sim/frontend/src/components/OrderGeneratorModal.tsx
  </files>
  <action>
    Update `warehouse_sim/frontend/src/components/OrderGeneratorModal.tsx` to integrate Manual Statistical, Manual Exact Orders, and Automatic Waves tabs cleanly while preserving every existing `OrderGeneratorModal.test.tsx` and `App.test.tsx` selector, label, default value, and payload contract.

    Steps:
    1. Connect to store (`useSimStore()`):
       - Existing: `isOrderModalOpen`, `setOrderModalOpen`, `generateOrders`.
       - Added: `activeProfileId`, `ordersConfig`, `isLoadingOrdersConfig`, `isUpdatingOrdersConfig`, `orderModalTab`, `fetchOrdersConfig`, `updateOrdersConfig`.
    2. Tab & Fetch Synchronization:
       - Local `activeTab` (`OrderModalTab`, default `'manual'`) syncs with `orderModalTab` whenever `isOrderModalOpen` or `orderModalTab` changes (so clicking `ControlHeader`'s status pill opens directly on `'auto'`).
       - When `isOrderModalOpen` becomes `true` and `activeProfileId` is truthy, call `void fetchOrdersConfig?.()`.
       - Keep `Escape` key handler, backdrop click dismissal (`data-testid="order-generator-modal-backdrop"`), close `X` button (`aria-label="Close modal"`), and state cleanup on close.
    3. Modal Container & Header:
       - Widen card from `max-w-lg` to `max-w-3xl w-full max-h-[90vh] flex flex-col` with `overflow-y-auto` on the body container so multi-order/multi-wave builders never overflow small viewports.
       - Preserve exact `<h2>` text: `'Generate Picking Orders (PIO Batch)'` and keep subtitle `'Configure stochastic arrival and line composition overrides for the next wave.'` (or render it on the Manual tab/header so `getByText(/Configure stochastic arrival and line composition overrides/i)` remains visible on initial open).
       - Render top-level tab strip:
         - `Manual Batch` (`data-testid="tab-manual-batch"`)
         - `Automatic Waves` (`data-testid="tab-automatic-waves"`) with status dot (`emerald` if `ordersConfig?.auto_generate_pios`, `amber` if false).
    4. Tab 1 (`Manual Batch`):
       - Sub-mode segmented toggle: `Statistical` (`data-testid="manual-mode-statistical"`) | `Exact Orders` (`data-testid="manual-mode-exact"`).
       - **Statistical sub-mode**:
         - Preserve exact 4 primary labeled inputs & sliders with `DEFAULT_FORM_VALUES` (`count=5`, `avgItemsNeeded=4.0`, `simultaneousItemsPicked=2`, `avgCasesPerItem=3.0`) and exact labels/aria-labels (`Order Count (PIOs)`, `Order Count slider`, `Avg SKUs per Order`, `Avg SKUs per Order slider`, `Simultaneous Items Picked`, `Simultaneous Items Picked slider`, `Avg Cases per SKU`, `Avg Cases per SKU slider`).
         - Add collapsible `"Advanced Strategy & Timing"` toggle (`showAdvancedStatistical`, default `false`):
           - Tracks `hasAdvancedOverrides` (set `true` only if user changes `strategyName`, `skuCountDistribution`, `casesPerItemDistribution`, `plannedStartLeadTimeS`, `stagingSlackTimeS`, or clicks `"Load Active Config Defaults"`).
           - Fields inside collapsible section: `Strategy` (`statistical_multi_sku`, `abc_velocity_weighted`), `SKU Count Distribution` (`POISSON`, `NORMAL`, `FIXED`), `Cases per SKU Distribution` (`POISSON`, `NORMAL`, `UNIFORM`, `FIXED`), `Planned Start Lead Time (s)` (optional), `Staging Slack Time (s)` (optional), and `"Load Active Config Defaults"` button (enabled when `ordersConfig !== null`, populates sliders + advanced fields from `ordersConfig`).
           - When `hasAdvancedOverrides` is `false` and `ordersConfig?.strategy_name !== 'exact'` and `ordersConfig?.strategy_name !== 'exact_orders'`, `handleSubmit` calls `generateOrders({ count: Number(count), avg_items_needed: Number(avgItemsNeeded), simultaneous_items_picked: Number(simultaneousItemsPicked), avg_cases_per_item: Number(avgCasesPerItem) })` — preserving the exact 4-key assertion in `OrderGeneratorModal.test.tsx:161-166`!
           - When `hasAdvancedOverrides` is `false` but `ordersConfig?.strategy_name` is `'exact'` or `'exact_orders'`, pass `{ count: Number(count), avg_items_needed: Number(avgItemsNeeded), simultaneous_items_picked: Number(simultaneousItemsPicked), avg_cases_per_item: Number(avgCasesPerItem), mode: 'statistical' }` so backend `trigger_pio_batch()` automatically falls back to `'statistical_multi_sku'`.
           - When `hasAdvancedOverrides` is `true`, include `mode: 'statistical'`, `strategy_name`, `sku_count_distribution`, `cases_per_item_distribution`, and finite `planned_start_lead_time_s` / `staging_slack_time_s`.
         - `Reset to Defaults` resets `DEFAULT_FORM_VALUES`, `hasAdvancedOverrides = false`, `showAdvancedStatistical = false`, and resets exact orders if in exact sub-mode.
       - **Exact Orders sub-mode**:
         - Initializes `exactOrders` lazily from `createEmptyExactOrder(ordersConfig?.available_items ?? [])` (and if `exactOrders` has a single untouched blank line with empty `item_number` when `ordersConfig?.available_items` arrives, auto-fills the first catalog SKU!).
         - Renders `<ExactOrdersEditor orders={exactOrders} onChange={setExactOrders} availableItems={ordersConfig?.available_items ?? []} targetCubature={ordersConfig?.target_cubature ?? null} minOrders={1} testIdPrefix="manual-exact" />`.
         - On submit: validates with `validateExactOrders(exactOrders, ordersConfig?.available_items)` — on validation error, shows `data-testid="modal-error-banner"` without calling `generateOrders`; otherwise calls `generateOrders({ mode: 'exact', exact_orders: exactOrders.map(sanitizeExactOrder) })`.
       - Shared Success View & Error Banner (`data-testid="modal-error-banner"`, `Successfully Generated N Picking Order(s)`, `data-testid="pio-badges"`, `data-testid="pio-badge"`, `"Generate More"`, `"Done"`) work identically for both Statistical and Exact manual waves.
    5. Tab 2 (`Automatic Waves`):
       - Renders `<AutoWaveConfigPanel ordersConfig={ordersConfig} isLoading={Boolean(isLoadingOrdersConfig)} isSaving={Boolean(isUpdatingOrdersConfig)} onSave={(req) => updateOrdersConfig!(req)} onRefresh={() => { if (activeProfileId) void fetchOrdersConfig?.(); }} onCancel={handleClose} />` (guarded cleanly if `updateOrdersConfig` is unavailable in isolated tests without store actions).

    AVOID: Adding `mode: 'statistical'` or default `strategy_name` into `generateOrders(...)` calls when the user only modified the 4 standard sliders/inputs, because `OrderGeneratorModal.test.tsx:161-166` asserts strict 4-key object equality (`toHaveBeenCalledWith({ count: 3, avg_items_needed: 5.5, simultaneous_items_picked: 2, avg_cases_per_item: 3 })`).
    AVOID: Auto-overwriting Manual `DEFAULT_FORM_VALUES` (`5, 4, 2, 3`) on mount when `ordersConfig` is null or loaded asynchronously unless the user clicks `"Load Active Config Defaults"`.
  </action>
  <verify>
    npm --prefix warehouse_sim/frontend exec tsc -- --noEmit
  </verify>
  <done>
    `OrderGeneratorModal.tsx` compiles cleanly with `tsc --noEmit` and integrates Manual Statistical, Manual Exact, and Automatic Waves tabs.
  </done>
</task>

<task type="auto">
  <name>Expand OrderGeneratorModal.test.tsx preserving all existing assertions and testing all new modes</name>
  <files>
    warehouse_sim/frontend/src/components/__tests__/OrderGeneratorModal.test.tsx
  </files>
  <action>
    Update `warehouse_sim/frontend/src/components/__tests__/OrderGeneratorModal.test.tsx` keeping all 6 existing tests completely intact and adding thorough tests for Manual Advanced Statistical, Manual Exact Orders, Automatic Waves tab switching, and `fetchOrdersConfig` on open.

    Steps:
    1. Keep lines 1-249's existing 6 test cases unmodified (or add clean `beforeEach` defaults for `activeProfileId: null`, `ordersConfig: null`, `orderModalTab: 'manual'`, `fetchOrdersConfig: vi.fn()`, `updateOrdersConfig: vi.fn()` so tests don't leak across cases).
    2. Add new test cases:
       - **Triggers `fetchOrdersConfig` on open when `activeProfileId` is set**: verifies `fetchOrdersConfig` is called once on open when `activeProfileId: 'default_warehouse'`, and NOT called when `activeProfileId: null`.
       - **Manual Batch — Advanced Statistical Overrides**: opens `Advanced Strategy & Timing`, selects `abc_velocity_weighted`, `FIXED` SKU count distribution, `UNIFORM` cases distribution, sets lead time `300` & slack `900`, submits, and asserts `generateOrders` receives `{ count: 5, avg_items_needed: 4, simultaneous_items_picked: 2, avg_cases_per_item: 3, mode: 'statistical', strategy_name: 'abc_velocity_weighted', sku_count_distribution: 'FIXED', cases_per_item_distribution: 'UNIFORM', planned_start_lead_time_s: 300, staging_slack_time_s: 900 }`. Also tests `"Load Active Config Defaults"` button populating inputs from `ordersConfig`.
       - **Manual Batch — Exact Orders**: switches to `Exact Orders` (`manual-mode-exact`), selects SKUs from `ordersConfig.available_items`, sets cases, adds a 2nd SKU line/order, submits, asserts `generateOrders` receives `{ mode: 'exact', exact_orders: [...] }` (without `count`), and verifies PIO success badges render identically. Also verifies client-side validation blocks blank/invalid exact orders in `modal-error-banner` without calling `generateOrders`, and server error keeps form mounted.
       - **Automatic Waves Tab Integration**: switches to `Automatic Waves` tab (and also tests opening directly with `orderModalTab: 'auto'`), edits `order_arrival_interval_s` / toggles `auto_generate_pios` inside `<AutoWaveConfigPanel />`, clicks save, and verifies `updateOrdersConfig` is invoked and confirmation banner appears.

    AVOID: Modifying or relaxing any assertion in the 6 original tests in `OrderGeneratorModal.test.tsx`.
  </action>
  <verify>
    npm --prefix warehouse_sim/frontend test -- src/components/__tests__/OrderGeneratorModal.test.tsx
  </verify>
  <done>
    All original and newly added tests in `OrderGeneratorModal.test.tsx` pass with 0 failures.
  </done>
</task>

<task type="auto">
  <name>Run full frontend TypeScript, Vitest, and Vite production build verification</name>
  <files>
    warehouse_sim/frontend/src/components/OrderGeneratorModal.tsx
  </files>
  <action>
    Run the complete frontend verification pipeline (`tsc --noEmit && vitest run && vite build`) to confirm zero TypeScript strictness errors, 100% Vitest pass rate across all existing and newly created test files, and a clean production Vite bundle. If any TypeScript unused-import/type warning or test failure surfaces anywhere in `warehouse_sim/frontend`, resolve it cleanly before completing.

    Steps:
    1. Run `npm --prefix warehouse_sim/frontend run verify` (`tsc --noEmit && vitest run && vite build`).
    2. Inspect exact test file count, test pass count, and build output; confirm 0 skipped tests and 0 failed assertions.

    AVOID: Skipping `tsc --noEmit` or `vite build`; both are required by `REQ-V5-06` and `package.json`'s `verify` script.
  </action>
  <verify>
    npm --prefix warehouse_sim/frontend run verify
  </verify>
  <done>
    `tsc --noEmit`, full `vitest run`, and `vite build` all exit 0 with zero errors and zero regressions across all test files.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `OrderGeneratorModal.tsx` supports Manual Statistical (default + advanced strategy/distributions/timing), Manual Exact Orders (`ExactOrdersEditor`), and Automatic Waves (`AutoWaveConfigPanel`).
- [ ] All 6 existing `OrderGeneratorModal.test.tsx` tests and all existing `App.test.tsx` / `ControlHeader.test.tsx` / `useSimStore.test.ts` / `api.test.ts` tests remain 100% green.
- [ ] Full `npm --prefix warehouse_sim/frontend run verify` (`tsc --noEmit && vitest run && vite build`) passes cleanly.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] Full frontend verification (`tsc`, `vitest`, `vite build`) exits 0
