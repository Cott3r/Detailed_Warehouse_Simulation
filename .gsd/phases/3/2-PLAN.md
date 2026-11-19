---
phase: 3
plan: 2
wave: 2
depends_on:
  - "1"
files_modified:
  - warehouse_sim/frontend/src/utils/orderBuilder.ts
  - warehouse_sim/frontend/src/utils/__tests__/orderBuilder.test.ts
  - warehouse_sim/frontend/src/components/orders/ExactOrdersEditor.tsx
  - warehouse_sim/frontend/src/components/orders/__tests__/ExactOrdersEditor.test.tsx
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "Pure order builder utilities accurately compute aggregated SKU cubature volume (m³), weight (kg), and estimated pallet-split count against TargetCubatureSummary, sanitize optional per-order overrides, and validate ExactOrderSpec[] and UpdatePIOConfigRequest rules matching backend constraints."
    - "ExactOrdersEditor allows building 1..N exact Picking Orders with SKU selection from available_items (or manual text input fallback when catalog is empty), integer case quantities, add/duplicate/remove orders and SKU lines, optional per-order timing/simultaneous overrides, and live cubature capacity/split warnings."
    - "Order builder helper and ExactOrdersEditor Vitest suites pass with zero TypeScript errors."
  artifacts:
    - "warehouse_sim/frontend/src/utils/orderBuilder.ts exports factories, cubature estimation, sanitization, and client-side validators"
    - "warehouse_sim/frontend/src/components/orders/ExactOrdersEditor.tsx implements the reusable Exact SKU/Case Order Builder"
    - "warehouse_sim/frontend/src/utils/__tests__/orderBuilder.test.ts and warehouse_sim/frontend/src/components/orders/__tests__/ExactOrdersEditor.test.tsx provide full test coverage"
  key_links:
    - "ExactOrdersEditor imports AvailableCatalogItem, ExactOrderSpec, TargetCubatureSummary from types/warehouse.ts and cubature/factory helpers from utils/orderBuilder.ts"
---

# Plan 3.2: Order Builder Utilities & Reusable `ExactOrdersEditor` Component

## Objective
Build the pure order-builder utility layer (`orderBuilder.ts`) and the reusable `<ExactOrdersEditor />` React component for specifying exact SKU + case orders with live cubature feedback and optional per-order overrides.

Purpose: Decouple exact order construction, cubature/weight validation, and sanitization from modal/panel state so the exact same tested builder powers Manual Exact Batches, Automatic `exact_repeat` templates, and every wave in Automatic `exact_queue`.
Output: `orderBuilder.ts`, `ExactOrdersEditor.tsx`, and comprehensive Vitest suites for both.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/phases/3/RESEARCH.md`
- `warehouse_sim/src/config_schema.py` (lines 138-213)
- `warehouse_sim/src/generators/pio_generator.py` (lines 550-633)
- `warehouse_sim/frontend/src/types/warehouse.ts`

## Tasks

<task type="auto">
  <name>Create pure orderBuilder utilities for factories, cubature estimation, sanitization, and validation</name>
  <files>
    warehouse_sim/frontend/src/utils/orderBuilder.ts
    warehouse_sim/frontend/src/utils/__tests__/orderBuilder.test.ts
  </files>
  <action>
    Create `warehouse_sim/frontend/src/utils/orderBuilder.ts` with pure, side-effect-free TypeScript functions and unit test every rule in `orderBuilder.test.ts`.

    Steps:
    1. Factory and cloning helpers:
       - `createEmptyOrderLine(availableItems: AvailableCatalogItem[]): ExactOrderLineSpec`: defaults `item_number` to `availableItems[0]?.item_number ?? ''` and `cases_needed: 1`.
       - `createEmptyExactOrder(availableItems: AvailableCatalogItem[]): ExactOrderSpec`: `{ lines: [createEmptyOrderLine(availableItems)] }`.
       - `cloneExactOrder(order: ExactOrderSpec): ExactOrderSpec`: deep-clones `lines` and optional scalar fields.
       - `sanitizeExactOrder(order: ExactOrderSpec): ExactOrderSpec`: trims each `line.item_number`, ensures integer `cases_needed`, and omits `simultaneous_items_picked`, `planned_start_lead_time_s`, and `staging_slack_time_s` when they are `null`, `undefined`, or non-finite (so `null` is not emitted unnecessarily).
    2. Cubature & weight estimation (`estimateExactOrderCubature(order: ExactOrderSpec, availableItems: AvailableCatalogItem[], targetCubature: TargetCubatureSummary | null)`):
       - Return `{ totalCases: number; totalVolumeM3: number; totalWeightKg: number; unknownSkus: string[]; exceedsVolume: boolean; exceedsWeight: boolean; estimatedPallets: number; hasCatalogMatch: boolean }`.
       - Aggregate cases by trimmed `item_number` (matching `ExactOrderStrategy.generate_from_specs` in `pio_generator.py:581-585`).
       - For matched catalog items, accumulate `cases * item.case_volume_m3` and `cases * item.weight_kg_per_case`. Track unmatched non-empty SKUs in `unknownSkus`.
       - When `targetCubature` is provided, compute `exceedsVolume = totalVolumeM3 > targetCubature.max_load_volume_m3 + 1e-9`, `exceedsWeight = totalWeightKg > targetCubature.max_weight_kg + 1e-9`, and `estimatedPallets = Math.max(1, Math.ceil(totalVolumeM3 / maxVol), Math.ceil(totalWeightKg / maxWt))` (safely guarding positive divisors).
    3. Client-side validation helpers mirroring backend Pydantic rules (`config_schema.py:138-212`, `schemas.py:70-123`):
       - `validateExactOrders(orders: ExactOrderSpec[], availableItems?: AvailableCatalogItem[], labelPrefix?: string): string | null`:
         - Requires `orders.length >= 1`.
         - Per order: requires `lines.length >= 1`; per line: non-blank `item_number`, finite integer `cases_needed >= 1`, and if `availableItems && availableItems.length > 0`, checks `item_number` exists in `availableItems`.
         - Per order optional overrides (when defined and non-null): `simultaneous_items_picked` must be finite integer `>= 1`; `planned_start_lead_time_s` must be finite `>= 0`; `staging_slack_time_s` must be finite `> 0`.
       - `validateAutoWaveConfigDraft(draft: AutoWaveDraftLike, availableItems?: AvailableCatalogItem[]): string | null`:
         - Validates `order_arrival_interval_s > 0`, `avg_items_needed_per_order > 0`, `avg_cases_per_item > 0`, `simultaneous_items_picked >= 1` (integer), `planned_start_lead_time_s >= 0`, `staging_slack_time_s > 0`, `auto_wave_batch_size === null || (integer >= 1)`.
         - When `auto_generate_pios` is `true` and `auto_mode === 'exact_repeat'`: requires valid non-empty `exact_orders`.
         - When `auto_generate_pios` is `true` and `auto_mode === 'exact_queue'`: requires `exact_wave_queue.length >= 1` and every wave validated by `validateExactOrders(..., 'Wave #N')`.
         - Even when `auto_generate_pios` is `false`: rejects empty inner waves inside non-empty `exact_wave_queue` (matching `config_schema.py:199-200`) and validates any populated lines/overrides.
    4. Write unit tests in `warehouse_sim/frontend/src/utils/__tests__/orderBuilder.test.ts` testing duplicate-SKU aggregation, cubature volume/weight split estimation, unknown SKU detection, optional override bounds, `exact_repeat` vs `exact_queue` validation when `auto_generate_pios` is `true` vs `false`, and `sanitizeExactOrder`.

    AVOID: Duplicating time-formatting helpers already exported by `utils/orderTimeline.ts` (`formatTimelineTime`, `formatDuration`); reuse `orderTimeline.ts` where time formatting is needed.
  </action>
  <verify>
    npm --prefix warehouse_sim/frontend test -- src/utils/__tests__/orderBuilder.test.ts
  </verify>
  <done>
    `orderBuilder.ts` compiles cleanly under `strict: true` and all tests in `orderBuilder.test.ts` pass.
  </done>
</task>

<task type="auto">
  <name>Create reusable ExactOrdersEditor component with SKU picker, overrides, and live cubature preview</name>
  <files>
    warehouse_sim/frontend/src/components/orders/ExactOrdersEditor.tsx
  </files>
  <action>
    Create `warehouse_sim/frontend/src/components/orders/ExactOrdersEditor.tsx` matching the dark slate industrial Tailwind aesthetic of `OrderGeneratorModal.tsx` (`bg-slate-950/60 border border-slate-800 rounded-lg`, `bg-slate-800 border-slate-700`, `sky`/`emerald`/`amber`/`rose` accents).

    Steps:
    1. Define props interface `ExactOrdersEditorProps`:
       - `orders: ExactOrderSpec[]`
       - `onChange: (nextOrders: ExactOrderSpec[]) => void`
       - `availableItems: AvailableCatalogItem[]`
       - `targetCubature: TargetCubatureSummary | null`
       - `minOrders?: number` (default `1` for manual/repeat; `0` or `1` inside queues)
       - `testIdPrefix?: string` (default `'exact-editor'`)
       - `addOrderLabel?: string` (default `'Add Order'`)
    2. For each order (`orders.map((order, orderIndex) => ...)`):
       - Header row: `Order #${orderIndex + 1}` badge, total cases summary, live cubature pill (`Vol: X.XX/Y.YY m³ · Wt: A.A/B.B kg`), plus `Duplicate` (`Copy` icon, `aria-label="Duplicate order ${orderIndex + 1}"`) and `Remove` (`Trash2` icon, `aria-label="Remove order ${orderIndex + 1}"`, disabled when `orders.length <= minOrders`).
       - If `estimateExactOrderCubature(...)` shows `exceedsVolume || exceedsWeight`, render an amber warning pill/note: `Exceeds single pallet (${cubature.estimatedPallets} pallets est.) — backend splits unless overflow rejected`.
       - SKU Lines list:
         - When `availableItems.length > 0`, render a `<select>` (`aria-label="Order ${orderIndex + 1} Line ${lineIndex + 1} SKU"`) listing `item_number — name (ABC · ${cases_per_layer}/lyr · ${weight_kg_per_case}kg)`; if the current `line.item_number` is non-empty and not in `availableItems` (e.g., stale or typed SKU), also include a fallback `<option>` for it so the selection isn't lost!
         - When `availableItems.length === 0`, render a text `<input type="text">` (`aria-label="Order ${orderIndex + 1} Line ${lineIndex + 1} SKU"`, placeholder `"e.g. SKU-1001"`) so users and unit tests without catalog data can still enter SKU codes cleanly.
         - Cases input (`<input type="number" min={1} step={1}>`, `aria-label="Order ${orderIndex + 1} Line ${lineIndex + 1} Cases"`). Handle empty/NaN input safely without emitting `NaN` (e.g., clamp or store `0` while typing if empty, or `Math.max(0, parseInt(val, 10) || 0)`).
         - Remove line button (`aria-label="Remove line ${lineIndex + 1} from order ${orderIndex + 1}"`, disabled when `order.lines.length <= 1`).
       - `+ Add SKU Line` button appending `createEmptyOrderLine(availableItems)`.
       - Collapsible or compact `"Timing & Concurrency Overrides (Optional)"` row per order:
         - `Simultaneous Items` (`simultaneous_items_picked`, placeholder `"Default"`)
         - `Lead Time (s)` (`planned_start_lead_time_s`, placeholder `"Default"`)
         - `Slack Time (s)` (`staging_slack_time_s`, placeholder `"Default"`)
         - Clear value (`''`) stores `undefined` so global/config defaults apply.
    3. Empty state (when `orders.length === 0`) + bottom `+ ${addOrderLabel}` button calling `onChange([...orders, createEmptyExactOrder(availableItems)])`.

    AVOID: Reusing global input IDs across multiple orders/lines or hardcoding SKUs like `'SKU-1001'`; derive SKU options from `availableItems` and use indexed accessible labels (`aria-label`).
  </action>
  <verify>
    npm --prefix warehouse_sim/frontend exec tsc -- --noEmit
  </verify>
  <done>
    `ExactOrdersEditor.tsx` compiles under `tsc --noEmit` with zero unused locals/parameters or type errors.
  </done>
</task>

<task type="auto">
  <name>Add Vitest component tests for ExactOrdersEditor</name>
  <files>
    warehouse_sim/frontend/src/components/orders/__tests__/ExactOrdersEditor.test.tsx
  </files>
  <action>
    Create `warehouse_sim/frontend/src/components/orders/__tests__/ExactOrdersEditor.test.tsx` to thoroughly test interactive SKU selection, order/line mutations, cubature warnings, overrides, and fallback SKU input.

    Steps:
    1. Create realistic `mockItems: AvailableCatalogItem[]` (`SKU-1001`, `SKU-2002`) and `mockCubature: TargetCubatureSummary` (`max_load_volume_m3: 1.75`, `max_weight_kg: 1000`).
    2. Build a small stateful test wrapper around `<ExactOrdersEditor />` so `onChange` updates controlled `orders` props identically to real parents.
    3. Verify:
       - Renders initial order with catalog `<select>` options (`SKU-1001`, `SKU-2002`) and cases input.
       - Clicking `Add SKU Line` adds a second line, changing SKU and cases updates state cleanly, and removing a line removes only that line while keeping the last line protected when `lines.length === 1`.
       - Clicking `Add Order` and `Duplicate order 1` creates independent cloned order specs (mutating duplicate does not mutate original).
       - Changing cases to exceed `max_load_volume_m3` or `max_weight_kg` displays the amber cubature split estimate (`2 pallets est.` / `Exceeds single pallet`).
       - Expanding/editing optional per-order overrides (`Simultaneous Items`, `Lead Time (s)`, `Slack Time (s)`) updates the order spec and clearing resets to `undefined`.
       - When `availableItems` is `[]`, renders a text `<input>` for SKU entry instead of an empty `<select>`.

    AVOID: Mutating `order` objects in place inside `ExactOrdersEditor` (tests should explicitly verify duplicate/edit immutability).
  </action>
  <verify>
    npm --prefix warehouse_sim/frontend test -- src/utils/__tests__/orderBuilder.test.ts src/components/orders/__tests__/ExactOrdersEditor.test.tsx
  </verify>
  <done>
    All tests in `orderBuilder.test.ts` and `ExactOrdersEditor.test.tsx` pass cleanly.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `orderBuilder.ts` implements cubature estimation, sanitization, and client-side validation aligned with backend `PIOGeneratorConfig` / `ExactOrderSpec` rules.
- [ ] `ExactOrdersEditor.tsx` supports multi-order, multi-SKU building from `available_items` (plus empty-catalog fallback), optional overrides, and live cubature capacity feedback.
- [ ] All new unit and component tests pass with `tsc --noEmit` clean.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] Zero TypeScript errors
