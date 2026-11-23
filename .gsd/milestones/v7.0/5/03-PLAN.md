---
phase: 5
plan: 3
wave: 1
depends_on: []
files_modified:
  - warehouse_sim/frontend/src/types/warehouse.ts
  - warehouse_sim/frontend/src/utils/orderSchedulePreview.ts
  - warehouse_sim/frontend/src/utils/__tests__/orderSchedulePreview.test.ts
  - warehouse_sim/frontend/src/services/__tests__/api.test.ts
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "`GenerateOrdersRequest` and `PIOConfigResponse` TypeScript interfaces in `warehouse.ts` include optional `max_concurrent_orders?`, `stagger_gap_s?`, `picking_station_count?`, `fastest_picking_case_time_s?`, and `picking_reserve_to_station_transit_s?` with zero breaking changes to existing callers or test fixtures."
    - "Pure helper `computeManualBatchSchedulePreview` in `utils/orderSchedulePreview.ts` accurately mirrors backend duration-packed virtual concurrency lane scheduling for both Statistical and Exact modes (including `ExactOrderSpec` explicit `planned_start_lead_time_s` pinned orders, multi-pallet cubature splits via `estimateExactOrderCubature`, `stagger_gap_s`, physical station exceedance detection, and graceful fallback when timing metadata is absent)."
    - "`api.generateOrders` tests confirm `max_concurrent_orders` and `stagger_gap_s` serialize accurately without altering un-staggered payloads, and `orderSchedulePreview.test.ts` covers all mathematical and edge-case scenarios."
  artifacts:
    - "warehouse_sim/frontend/src/types/warehouse.ts updated with Phase 5 request & config timing/station optional fields."
    - "warehouse_sim/frontend/src/utils/orderSchedulePreview.ts created with pure schedule preview calculation utilities."
    - "warehouse_sim/frontend/src/utils/__tests__/orderSchedulePreview.test.ts created with unit tests."
    - "warehouse_sim/frontend/src/services/__tests__/api.test.ts extended with staggered `generateOrders` payload test."
---

# Plan 5.3: Frontend TypeScript Contracts & Live Schedule Preview Engine

## Objective
Extend frontend TypeScript contracts (`warehouse.ts`) with optional concurrency/stagger request fields and `PIOConfigResponse` timing/station fields, and create a pure, tested schedule preview utility (`orderSchedulePreview.ts`) that mirrors the backend duration-packed lane scheduling algorithm for both Manual Statistical and Manual Exact modes.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/DECISIONS.md`
- `.gsd/phases/5/RESEARCH.md`
- `warehouse_sim/frontend/src/types/warehouse.ts`
- `warehouse_sim/frontend/src/utils/orderBuilder.ts`
- `warehouse_sim/frontend/src/services/api.ts`
- `warehouse_sim/frontend/src/services/__tests__/api.test.ts`

## Tasks

<task type="auto">
  <name>Extend TypeScript contracts and implement pure duration-packed schedule preview engine</name>
  <files>
    warehouse_sim/frontend/src/types/warehouse.ts
    warehouse_sim/frontend/src/utils/orderSchedulePreview.ts
  </files>
  <action>
    Update TypeScript types in `warehouse.ts` and implement `orderSchedulePreview.ts`.

    Steps:
    1. In `warehouse_sim/frontend/src/types/warehouse.ts`:
       - Extend `PIOConfigResponse` (lines 462-490) with optional fields:
         - `picking_station_count?: number | null;`
         - `fastest_picking_case_time_s?: number | null;`
         - `picking_reserve_to_station_transit_s?: number | null;`
       - Extend `GenerateOrdersRequest` (lines 515-527) with optional fields:
         - `max_concurrent_orders?: number;`
         - `stagger_gap_s?: number;`
    2. Create `warehouse_sim/frontend/src/utils/orderSchedulePreview.ts`:
       - Reuse `estimateExactOrderCubature` from `'./orderBuilder'` (do NOT duplicate cubature/pallet split estimation!).
       - Export interfaces `ManualSchedulePreviewInput` and `ManualBatchSchedulePreview`:
         - `mode: ManualOrderGenerationMode` (`'statistical' | 'exact'`)
         - `simTime: number`
         - `defaultLeadTimeS: number`
         - `fastestPickingCaseTimeS: number | null`
         - `transitTimeS: number | null`
         - `maxConcurrentOrders: number | null` (`null` when concurrency limiting is OFF)
         - `staggerGapS: number` (default `0`)
         - `physicalPickingStations: number | null`
         - `statistical?: { count: number; avgItemsNeeded: number; avgCasesPerItem: number }`
         - `exact?: { orders: ExactOrderSpec[]; availableItems: AvailableCatalogItem[]; targetCubature: TargetCubatureSummary | null }`
       - Output `ManualBatchSchedulePreview`:
         - `totalOrders: number` (statistical order count or exact spec count)
         - `estimatedPallets: number` (equals `totalOrders` for statistical preview; sum of `estimateExactOrderCubature(...).estimatedPallets` for exact preview)
         - `staggeredPallets: number` (pallets participating in concurrency lanes)
         - `pinnedOrders: number` (exact orders with explicit `planned_start_lead_time_s != null`)
         - `pinnedPallets: number`
         - `concurrencyLanes: number | null` (`maxConcurrentOrders` if active, else `null`)
         - `waveSlotDepth: number` (`0` if `staggeredPallets === 0 && pinnedPallets === 0`; `1` if `concurrencyLanes === null` and `staggeredPallets > 0`; else max assignments in any virtual lane)
         - `estimatedStartS: number | null`
         - `estimatedFinishS: number | null`
         - `estimatedSpanS: number | null`
         - `hasTimingMetadata: boolean`
         - `exceedsPhysicalStations: boolean`
         - `physicalPickingStations: number | null`
         - `isValidInput: boolean`
       - Implement `round6(val: number): number` (`Math.round(val * 1e6) / 1e6`) and `computeManualBatchSchedulePreview(input: ManualSchedulePreviewInput): ManualBatchSchedulePreview`:
         - Guard non-finite inputs cleanly (`simTime`, `defaultLeadTimeS`, `staggerGapS`, `maxConcurrentOrders`).
         - When `mode === 'statistical'`:
           - Check `count` is integer `>= 1` and `avgItemsNeeded > 0`, `avgCasesPerItem > 0`.
           - Each slot has `estCases = avgItemsNeeded * avgCasesPerItem`, `explicitLeadTimeS = null`.
         - When `mode === 'exact'`:
           - For each `order` in `exact.orders`:
             - Call `estimateExactOrderCubature(order, availableItems, targetCubature)`.
             - `pallets = Math.max(1, cubEst.estimatedPallets)`.
             - `explicitLead = typeof order.planned_start_lead_time_s === 'number' && Number.isFinite(order.planned_start_lead_time_s) && order.planned_start_lead_time_s >= 0 ? order.planned_start_lead_time_s : null`.
             - Emit `pallets` slot entries with `estCases = cubEst.totalCases / pallets` and `explicitLeadTimeS = explicitLead`.
         - Run the exact same earliest-available virtual lane simulator as the backend:
           - `baseStart = round6(safeSimTime + safeDefaultLead)`.
           - Pinned items (`explicitLeadTimeS !== null`): start at `round6(safeSimTime + explicitLeadTimeS)`, finish (if `hasTimingMetadata`) at `round6(start + estDuration)`; do NOT touch concurrency lanes.
           - Participating items (`explicitLeadTimeS === null`):
             - If `effectiveLanes === null`: every participating item starts at `baseStart`; `waveSlotDepth = participating.length > 0 ? 1 : 0`.
             - If `effectiveLanes >= 1`: maintain `lanes` of `{ availT: baseStart, count: 0 }`; pick min `(availT, idx)`; `start = lane.count === 0 ? baseStart : round6(lane.availT + safeGap)`; if `hasTimingMetadata`, `finish = round6(start + estDuration)` and `lane.availT = finish`; else `lane.availT = start`; increment `lane.count`; `waveSlotDepth = Math.max(0, ...lanes.map((l) => l.count))`.
         - Compute `estimatedStartS` (min across all scheduled starts), `estimatedFinishS` (max across all scheduled finishes when `hasTimingMetadata`, else `null`), `estimatedSpanS` (`estimatedFinishS !== null && estimatedStartS !== null ? round6(estimatedFinishS - estimatedStartS) : null`), and `exceedsPhysicalStations = effectiveLanes !== null && physicalStations !== null && effectiveLanes > physicalStations`.

    AVOID: Duplicating cubature math in `orderSchedulePreview.ts` — always delegate to `estimateExactOrderCubature` from `./orderBuilder`.
    AVOID: Throwing exceptions on intermediate user typing (e.g. `count = 0` or `NaN` while editing) — return `{ isValidInput: false, ... }` safely so the modal never crashes mid-keystroke.
    USE: Pure TypeScript with strict null checks matching `tsconfig.json`.
  </action>
  <verify>
    cd warehouse_sim/frontend && npx tsc --noEmit
  </verify>
  <done>
    `warehouse.ts` and `orderSchedulePreview.ts` compile cleanly with zero TypeScript errors.
  </done>
</task>

<task type="auto">
  <name>Add unit tests for orderSchedulePreview and staggered api.generateOrders payloads</name>
  <files>
    warehouse_sim/frontend/src/utils/__tests__/orderSchedulePreview.test.ts
    warehouse_sim/frontend/src/services/__tests__/api.test.ts
  </files>
  <action>
    Write comprehensive unit tests for `computeManualBatchSchedulePreview` and extend `api.test.ts` to verify staggered `generateOrders` HTTP serialization.

    Steps:
    1. Create `warehouse_sim/frontend/src/utils/__tests__/orderSchedulePreview.test.ts`:
       - Test Statistical mode with concurrency disabled (`maxConcurrentOrders: null`): `waveSlotDepth === 1`, `estimatedStartS === simTime + defaultLeadTimeS`, `estimatedFinishS` reflects single-slot duration (`expectedCases * fastestPickingCaseTimeS + transitTimeS`), `exceedsPhysicalStations === false`.
       - Test Statistical mode with `count: 5`, `maxConcurrentOrders: 2`, `staggerGapS: 30`: verify `concurrencyLanes === 2`, `waveSlotDepth === 3` (5 orders packed across 2 lanes -> depths `[3, 2]`), `estimatedStartS === baseStart`, and `estimatedFinishS === baseStart + 3 * estDuration + 2 * 30`.
       - Test Exact mode with heterogeneous case durations and duration-packed lane balancing (e.g. Order 1 has 20 cases, Order 2 has 2 cases, Order 3 has 2 cases with `maxConcurrentOrders: 2` -> Lane 1 finishes Order 2 quickly and takes Order 3 AND check exact finish/span!).
       - Test Exact mode with explicit `planned_start_lead_time_s` pinned order alongside unpinned orders: verify `pinnedOrders === 1`, pinned order doesn't advance concurrency lanes, and `estimatedStartS` reflects earliest start (e.g., pinned `lead=10` < default `lead=600`).
       - Test Exact mode with multi-pallet cubature overflow (`estimatedPallets > 1`): verify `estimatedPallets` increases `staggeredPallets` and `waveSlotDepth`.
       - Test physical picking station hint: `maxConcurrentOrders: 4` with `physicalPickingStations: 2` sets `exceedsPhysicalStations: true`; `maxConcurrentOrders: 2` sets `false`; `physicalPickingStations: null` sets `false`.
       - Test missing timing metadata (`fastestPickingCaseTimeS: null, transitTimeS: null`): gracefully yields `hasTimingMetadata: false`, `estimatedFinishS: null`, `estimatedSpanS: null`, while still computing `concurrencyLanes`, `waveSlotDepth`, `estimatedStartS`, and `exceedsPhysicalStations`.
       - Test invalid/intermediate inputs (`count: 0`, `NaN`) return safely without throwing (`isValidInput: false`).
    2. In `warehouse_sim/frontend/src/services/__tests__/api.test.ts`:
       - Add a test verifying `generateOrders('default_warehouse', { count: 6, mode: 'statistical', max_concurrent_orders: 2, stagger_gap_s: 15 })` sends the exact JSON body including `max_concurrent_orders` and `stagger_gap_s`.

    AVOID: Using real timers or DOM rendering in `orderSchedulePreview.test.ts` — keep it fast pure-function unit tests.
    USE: Existing `mockCatalog` / `mockCubature` fixture conventions from `orderBuilder.test.ts`.
  </action>
  <verify>
    cd warehouse_sim/frontend && npx vitest run src/utils/__tests__/orderSchedulePreview.test.ts src/services/__tests__/api.test.ts
  </verify>
  <done>
    All tests in `orderSchedulePreview.test.ts` and `api.test.ts` pass, verifying TypeScript contracts, lane-packing preview math, edge cases, and API payload serialization.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `warehouse.ts` exposes optional Phase 5 fields on `GenerateOrdersRequest` and `PIOConfigResponse`.
- [ ] `orderSchedulePreview.ts` accurately computes lane count, wave/slot depth, start/finish span, pinned exact-order counts, and physical station warning state for both Statistical and Exact modes, degrading safely when timing metadata is absent or inputs are invalid.
- [ ] `tsc --noEmit` and targeted Vitest suites (`orderSchedulePreview.test.ts`, `api.test.ts`) pass.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in existing frontend types or API tests
