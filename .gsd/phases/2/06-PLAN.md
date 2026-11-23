---
phase: 2
plan: 6
wave: 4
depends_on: ["03", "05"]
files_modified:
  - warehouse_sim/frontend/src/pages/ZoneDetailPage.tsx
  - warehouse_sim/frontend/src/components/zone-detail/ZoneSpecificViews.tsx
  - warehouse_sim/frontend/src/components/zone-detail/ZoneDetailShared.tsx
  - warehouse_sim/frontend/src/utils/orderBuilder.ts
  - warehouse_sim/frontend/src/components/orders/ExactOrdersEditor.tsx
  - warehouse_sim/frontend/src/components/orders/AutoWaveConfigPanel.tsx
  - warehouse_sim/frontend/src/components/OrderGeneratorModal.tsx
  - warehouse_sim/frontend/src/__tests__/ZoneOrderScalability.test.tsx
autonomous: true
gap_closure: false
must_haves:
  truths:
    - "`ZoneDetailPage`, `ZoneSpecificViews`, and `ZoneDetailShared` display exact server totals (`total_lus_count`, `total_skus_count`, `active_sku_count`, `stocked_sku_count`) and paginate/search LUs and SKUs via server queries when `is_paginated` is true, while rendering `<= 50` untruncated small zones unchanged"
    - "`ExactOrdersEditor` keeps native `<select>` for `<= 100` untruncated catalogs and renders a searchable debounced combobox (`aria-label=\"Order X Line Y SKU\"`, max 50 dropdown options) backed by `/catalog` when `catalogIsTruncated` or `> 100` SKUs"
    - "`orderBuilder.ts` (`validateExactOrders` & `estimateExactOrderCubature`) accepts `knownCatalogItems` + `catalogIsTruncated` so server-searched SKUs outside the 50-item initial preview validate and estimate cubature without false 'Unknown SKU' errors"
    - "`npm --prefix warehouse_sim/frontend run verify` and targeted Phase 2 backend scalability tests pass cleanly with zero regressions on 8/18-SKU suites"
  artifacts:
    - path: "warehouse_sim/frontend/src/components/zone-detail/ZoneSpecificViews.tsx"
      provides: "Searchable + paginated HighBayDetailView & PickingReserveDetailView SKU tables using server counts/share denominators"
      contains: "sku"
    - path: "warehouse_sim/frontend/src/components/orders/ExactOrdersEditor.tsx"
      provides: "Threshold-gated searchable SKU combobox with server /catalog lookup preserving native select for <=100 SKUs"
      contains: "combobox"
    - path: "warehouse_sim/frontend/src/utils/orderBuilder.ts"
      provides: "Cubature & validation support for merged knownCatalogItems and truncated catalog flags"
      contains: "knownCatalogItems"
    - path: "warehouse_sim/frontend/src/__tests__/ZoneOrderScalability.test.tsx"
      provides: "Vitest coverage for 10k-SKU ZoneDetail pagination/search, ExactOrdersEditor combobox + validation, and small-catalog regressions"
      min_lines: 120
  key_links:
    - from: "warehouse_sim/frontend/src/pages/ZoneDetailPage.tsx"
      to: "warehouse_sim/frontend/src/store/useSimStore.ts"
      via: "fetchZoneDetail(zoneId, { limit, offset, search, luType, skuFilter, skuLimit, skuOffset, skuSearch })"
      pattern: "fetchZoneDetail"
    - from: "warehouse_sim/frontend/src/components/OrderGeneratorModal.tsx"
      to: "warehouse_sim/frontend/src/components/orders/ExactOrdersEditor.tsx"
      via: "passing catalogTotalCount, catalogIsTruncated, knownCatalogItems, and searchCatalog"
      pattern: "catalogIsTruncated|searchCatalog|knownCatalogItems"
    - from: "warehouse_sim/frontend/src/components/orders/ExactOrdersEditor.tsx"
      to: "warehouse_sim/frontend/src/utils/orderBuilder.ts"
      via: "validateExactOrders & estimateExactOrderCubature with knownCatalogItems and catalogIsTruncated"
      pattern: "validateExactOrders|estimateExactOrderCubature"
---

<objective>
Complete Phase 2 frontend scalability for `ZoneDetail` (server-backed LU & SKU search/pagination + accurate totals) and Order Generator (`ExactOrdersEditor` searchable combobox via `GET /catalog` + truncated-catalog validation), then verify the complete Phase 2 backend and frontend pipelines.

Purpose: Allow operators to inspect any pallet, tray, or SKU inside a 29,510-LU / 10,000-SKU zone and construct exact orders for any of the 10,000 SKUs without rendering tens of thousands of DOM nodes or rejecting SKUs outside the initial 50-item catalog preview.
Output: Scalable ZoneDetail & Order Generator UI components + `ZoneOrderScalability.test.tsx` + full frontend/backend Phase 2 verification.
</objective>

<execution_context>
@.agents/skills/executor/SKILL.md
@.gsd/SPEC.md
@.gsd/ROADMAP.md
@.gsd/phases/2/RESEARCH.md
</execution_context>

<context>
@.gsd/phases/2/04-PLAN.md
@.gsd/phases/2/05-PLAN.md
@warehouse_sim/frontend/src/pages/ZoneDetailPage.tsx
@warehouse_sim/frontend/src/components/zone-detail/ZoneSpecificViews.tsx
@warehouse_sim/frontend/src/components/zone-detail/ZoneDetailShared.tsx
@warehouse_sim/frontend/src/utils/orderBuilder.ts
@warehouse_sim/frontend/src/components/orders/ExactOrdersEditor.tsx
@warehouse_sim/frontend/src/components/orders/AutoWaveConfigPanel.tsx
@warehouse_sim/frontend/src/components/OrderGeneratorModal.tsx
@warehouse_sim/frontend/src/pages/__tests__/ZoneDetailPage.test.tsx
@warehouse_sim/frontend/src/components/zone-detail/__tests__/ZoneDetailViews.test.tsx
@warehouse_sim/frontend/src/components/orders/__tests__/ExactOrdersEditor.test.tsx
</context>

<tasks>

<task type="auto">
  <name>Task 1: Add server-backed search and pagination across `ZoneDetailPage`, `ZoneSpecificViews`, and `ZoneDetailShared`</name>
  <files>
    warehouse_sim/frontend/src/pages/ZoneDetailPage.tsx
    warehouse_sim/frontend/src/components/zone-detail/ZoneSpecificViews.tsx
    warehouse_sim/frontend/src/components/zone-detail/ZoneDetailShared.tsx
  </files>
  <action>
    1. In `warehouse_sim/frontend/src/pages/ZoneDetailPage.tsx`:
       - Ensure zone header/metrics read `active_sku_count` (`zone_1_hb`), `stocked_sku_count` (`zone_3_scp`), and `total_skus_count` / `total_lus_count` cleanly with array-length fallbacks only when server totals are absent.
       - Hold server query state (`luOffset`, `luSearch`, `luTypeFilter`, `luSkuFilter`, `skuOffset`, `skuSearch`), resetting cleanly whenever `zoneId` changes.
       - Keep initial load calling `fetchZoneDetail(zoneId)` unchanged (preserving `ZoneDetailPage.test.tsx` call assertions!). Whenever `currentDetail?.is_paginated` is true and the user changes page, search text (debounced ~200 ms), LU type filter, or SKU filter, re-fetch `fetchZoneDetail(zoneId, { limit: 100, offset: luOffset, search: luSearch || undefined, luType: luTypeFilter || undefined, skuFilter: luSkuFilter || undefined, skuLimit: 100, skuOffset, skuSearch: skuSearch || undefined })`.
    2. In `warehouse_sim/frontend/src/components/zone-detail/ZoneSpecificViews.tsx`:
       - Update `HighBayDetailView` (`sku-row-*`) and `PickingReserveDetailView` (`sku-tray-row-*`) to accept optional server pagination props (`skuOffset`, `skuLimit`, `totalSkusCount`, `filteredSkusCount`, `hasMoreSkus`, `skuSearch`, `onSkuSearchChange`, `onSkuPageChange`, `onSkuFilterClick`, `activeSkuFilter`):
         - Preserve 100% identical rendering (no search/pagination controls needed, all rows shown) when NOT `detail.is_paginated` and row count `<= 50` (keeping `ZoneDetailViews.test.tsx` intact!).
         - When `detail.is_paginated` or row count `> 50`: render a compact SKU search input + Prev/Next page controls (server `skuLimit = 100` matching Plan 04's auto-pagination page size, or `PAGE_SIZE = 50` for client-side fallback when unpaginated `> 50`) displaying `Showing ${start}–${end} of ${total}`. When `detail.is_paginated`, delegate search and page navigation via `onSkuSearchChange` / `onSkuPageChange` so all 10,000 Zone 1 / 2,500 Zone 3 SKUs are searchable server-side; when untruncated with `> 50` SKUs, filter and slice client-side by `PAGE_SIZE = 50`.
       - In `PickingReserveDetailView`: when `detail.is_paginated` / `detail.has_more_skus`, compute tray percentage `sharePct` against `detail.current_trays` (or fallback total) instead of the sliced page sum (`100`-item page sum would otherwise inflate percentages).
       - Forward clicking any SKU breakdown row into `luSkuFilter` so operators can filter Zone 1 / Zone 3 LUs by SKU across the entire 29,510-pallet bay via server query.
    3. In `warehouse_sim/frontend/src/components/zone-detail/ZoneDetailShared.tsx`:
       - Extend `ZoneLUExplorer` with optional server-pagination props (`isServerPaginated`, `totalLusCount`, `filteredLusCount`, `hasMoreLus`, `serverOffset`, `serverLimit`, `serverSearch`, `serverLuType`, `serverSkuFilter`, `onServerQueryChange`).
       - When `isServerPaginated` is false/omitted: preserve existing client-side filtering and `PAGE_SIZE = 50` pagination unchanged.
       - When `isServerPaginated` is true: render all returned LUs from the current server page (`100` max per page), show accurate server totals (`filteredLusCount ?? totalLusCount`), and forward search box, LU type select, SKU filter clear button, and Prev/Next page buttons directly to `onServerQueryChange` instead of filtering out matches locally.
  </action>
  <verify>
    `npm --prefix warehouse_sim/frontend run test -- src/pages/__tests__/ZoneDetailPage.test.tsx src/components/zone-detail/__tests__/ZoneDetailViews.test.tsx` passes with 100% green assertions.
  </verify>
  <done>
    Operators can search, filter, and page across 29,510 stationary LUs and 10,000 SKUs in `ZoneDetailPage`, while small zones render identically to before.
  </done>
</task>

<task type="auto">
  <name>Task 2: Scale `ExactOrdersEditor`, `orderBuilder`, `AutoWaveConfigPanel`, and `OrderGeneratorModal` via `/catalog` combobox and truncated validation</name>
  <files>
    warehouse_sim/frontend/src/utils/orderBuilder.ts
    warehouse_sim/frontend/src/components/orders/ExactOrdersEditor.tsx
    warehouse_sim/frontend/src/components/orders/AutoWaveConfigPanel.tsx
    warehouse_sim/frontend/src/components/OrderGeneratorModal.tsx
  </files>
  <action>
    1. In `warehouse_sim/frontend/src/utils/orderBuilder.ts`:
       - Extend `estimateExactOrderCubature(orders, availableItems, options?)` and `validateExactOrders(orders, availableItems, options?)` with optional 3rd parameter `options?: { knownCatalogItems?: Record<string, AvailableCatalogItem>; catalogIsTruncated?: boolean }`.
       - Build merged SKU map from `availableItems` + `Object.values(options?.knownCatalogItems ?? {})`.
       - When `options?.catalogIsTruncated` is true and a SKU string has not yet been hydrated into the merged map (e.g., saved exact orders outside the 50-item preview), do NOT raise a false `"Unknown SKU"` blocking error during client validation (allow submission to backend authoritative validator; compute cubature across all known/resolved items safely). When `catalogIsTruncated` is false/omitted and `availableItems.length > 0`, preserve exact existing validation and 2-argument call compatibility!
    2. In `warehouse_sim/frontend/src/components/orders/ExactOrdersEditor.tsx`:
       - Add optional props: `catalogTotalCount?: number`, `catalogIsTruncated?: boolean`, `knownCatalogItems?: Record<string, AvailableCatalogItem>`, `onSearchCatalog?: (query: string) => Promise<AvailableCatalogItem[]>`.
       - Keep exact native `<select aria-label="Order X Line Y SKU">` + `<option>` rendering whenever `!catalogIsTruncated && availableItems.length <= 100` (`ExactOrdersEditor.test.tsx` passes 100% untouched!).
       - When `catalogIsTruncated || availableItems.length > 100`:
         - Replace the per-line `<select>` with a clean, self-contained searchable combobox component (`role="combobox"`, `aria-label={`Order ${orderIdx + 1} Line ${lineIdx + 1} SKU`}`, `aria-expanded`, controlled dropdown `role="listbox"` / `role="option"`, capped at 50 visible items).
         - When `onSearchCatalog` and `catalogIsTruncated` are present, debounce search queries (~200 ms) against `onSearchCatalog(query)` (calling `useSimStore.searchCatalog` -> `GET /catalog?q=...&limit=50`), merge returned items into local/store known-catalog lookup, and seed empty/initial focus with `availableItems` + `knownCatalogItems` preview hits. When untruncated with `> 100` items, filter `availableItems` locally capped at 50 hits.
         - Pass `{ knownCatalogItems, catalogIsTruncated }` into `validateExactOrders` and `estimateExactOrderCubature` calls inside `ExactOrdersEditor`.
    3. In `warehouse_sim/frontend/src/components/orders/AutoWaveConfigPanel.tsx` & `warehouse_sim/frontend/src/components/OrderGeneratorModal.tsx`:
       - Update `OrderGeneratorModal` to read `catalogTotalCount`, `catalogIsTruncated`, `knownCatalogItems`, `searchCatalog` from `useSimStore`.
       - Pass `catalogTotalCount`, `catalogIsTruncated`, `knownCatalogItems`, and an async `onSearchCatalog={(q) => searchCatalog({ q, limit: 50 }).then((res) => res?.items ?? [])}` handler into `<ExactOrdersEditor />` (and pass `catalogTotalCount` into `<AutoWaveConfigPanel />` so UI badges/labels displaying total catalog SKUs read `catalogTotalCount ?? availableItems.length` instead of showing `50 SKUs` for a 10,000-SKU warehouse).
  </action>
  <verify>
    `npm --prefix warehouse_sim/frontend run test -- src/components/orders/__tests__/ExactOrdersEditor.test.tsx` and `npx --prefix warehouse_sim/frontend tsc --noEmit` pass cleanly.
  </verify>
  <done>
    `ExactOrdersEditor` smoothly selects any of 10,000 SKUs via debounced `/catalog` search without false `"Unknown SKU"` validation errors, `OrderGeneratorModal`/`AutoWaveConfigPanel` report true catalog sizes, and `<= 100`-SKU catalogs still use the native `<select>`.
  </done>
</task>

<task type="auto">
  <name>Task 3: Create `ZoneOrderScalability.test.tsx` and verify full frontend and Phase 2 backend scalability suites</name>
  <files>
    warehouse_sim/frontend/src/__tests__/ZoneOrderScalability.test.tsx
  </files>
  <action>
    Write Vitest suite `warehouse_sim/frontend/src/__tests__/ZoneOrderScalability.test.tsx` covering:
    1. **`ZoneDetailPage` + `HighBayDetailView` + `PickingReserveDetailView` + `ZoneLUExplorer` server pagination/search:**
       - Mock paginated `zone_1_hb` response (`total_lus_count: 29510`, `filtered_lus_count: 29510`, `has_more_lus: true`, `total_skus_count: 10000`, `filtered_skus_count: 10000`, `has_more_skus: true`, `is_paginated: true`, `active_sku_count: 10000`, 100 returned LUs & 100 returned SKU rows matching server auto-pagination).
       - Verify UI displays total `29,510` LUs and `10,000` SKUs, Next Page / search controls work, and clicking Next Page / typing search invokes `fetchZoneDetail('zone_1_hb', expect.objectContaining({ ... }))` cleanly.
       - Also verify `zone_3_scp` (`current_trays: 2500`, `is_paginated: true`) computes SKU tray percentages using `2500` rather than only the truncated page sum.
       - Verify small untruncated `zone_1_hb` (`<= 50` SKUs, `is_paginated: false`) shows zero extra server pagination calls.
    2. **`ExactOrdersEditor` searchable combobox + `orderBuilder` truncated-catalog validation:**
       - Render `<ExactOrdersEditor />` with `catalogIsTruncated: true`, `catalogTotalCount: 10000`, 50 preview items (`SKU-00001`..`SKU-00050`), and mocked `onSearchCatalog` returning `SKU-08421` (`unit_cases_per_pallet: 40`, `case_volume_m3: 0.025`).
       - Verify `role="combobox"` with `aria-label="Order 1 Line 1 SKU"` renders (not a native `<select>` with 10,000 options), typing `SKU-08421` calls `onSearchCatalog`, clicking the result updates the order line, and NO `"Unknown SKU"` error appears!
       - Verify `validateExactOrders` & `estimateExactOrderCubature` directly against both known server-searched items (`knownCatalogItems`) and truncated un-fetched saved items (`catalogIsTruncated: true`).
       - Verify small-catalog regression: `<ExactOrdersEditor />` with 8 items & `catalogIsTruncated: false` renders a native `<select>` cleanly.
  </action>
  <verify>
    1. `npm --prefix warehouse_sim/frontend run verify` passes (`tsc --noEmit && vitest run && vite build`).
    2. `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_scalability_persistence.py warehouse_sim/tests/test_scalability_telemetry.py warehouse_sim/tests/test_scalability_engine.py warehouse_sim/tests/test_scalability_api.py` passes cleanly (and confirm `git status` shows zero changes to `warehouse_sim/src/data/warehouse_sim.db*`).
  </verify>
  <done>
    Frontend TypeScript, full Vitest suite (including `ZoneOrderScalability.test.tsx`), production Vite build, and all Phase 2 backend scalability suites pass with zero regressions.
  </done>
</task>

</tasks>

<verification>
Run both verification commands cleanly:
1. `npm --prefix warehouse_sim/frontend run verify`
2. `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_scalability_persistence.py warehouse_sim/tests/test_scalability_telemetry.py warehouse_sim/tests/test_scalability_engine.py warehouse_sim/tests/test_scalability_api.py`
Confirm `warehouse_sim/src/data/warehouse_sim.db*` was never created or modified.
</verification>

<success_criteria>
- `ZoneDetailPage`, `ZoneSpecificViews`, and `ZoneDetailShared` paginate/search LUs and SKUs via server queries when `is_paginated` is true and render small zones unchanged
- `ExactOrdersEditor` renders a searchable `/catalog` combobox on truncated/`>100`-SKU catalogs while keeping native `<select>` on `<=100`-SKU catalogs
- `validateExactOrders` & `estimateExactOrderCubature` handle merged `knownCatalogItems` and `catalogIsTruncated` cleanly without false `'Unknown SKU'` rejections
- `npm --prefix warehouse_sim/frontend run verify` and all targeted Phase 2 backend scalability suites pass 100%
</success_criteria>

<output>
After completion, create `.gsd/phases/2/06-SUMMARY.md` documenting ZoneDetail/OrderGenerator scalability changes, Vitest results, production build status, and targeted Phase 2 verification output.
</output>
