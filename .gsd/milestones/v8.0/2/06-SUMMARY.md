# Phase 2 Plan 06: ZoneDetail & Order Generator 10k-SKU Scalability Summary

## Objective
Complete Phase 2 frontend scalability for `ZoneDetail` (server-backed LU and SKU search/pagination + exact server totals) and Order Generator (`ExactOrdersEditor` searchable combobox via `GET /catalog` + truncated-catalog validation), then verify the complete Phase 2 frontend and backend scalability pipelines.

## Tasks Completed

### Task 1: Add server-backed search and pagination across `ZoneDetailPage`, `ZoneSpecificViews`, and `ZoneDetailShared`
- **Commit:** `44bbd7c` (`feat(phase-2): add server-backed search and pagination to ZoneDetail UI`)
- **Files Modified:**
  - `warehouse_sim/frontend/src/pages/ZoneDetailPage.tsx`
  - `warehouse_sim/frontend/src/components/zone-detail/ZoneSpecificViews.tsx`
  - `warehouse_sim/frontend/src/components/zone-detail/ZoneDetailShared.tsx`
- **Changes:**
  - Updated `ZoneDetailPage` header metrics to read exact server totals (`total_lus_count`, `total_skus_count`, `active_sku_count` for Zone 1, `stocked_sku_count` for Zone 3) with array/map length fallbacks only when server totals are absent.
  - Added server query state (`luOffset`, `luSearch`, `luTypeFilter`, `luSkuFilter`, `skuOffset`, `skuSearch`) with 200 ms search debounce, preserving the exact initial `fetchZoneDetail(zoneId, effectiveReplayTime)` signature on mount while issuing paginated server queries (`limit: 100`, `skuLimit: 100`) when `is_paginated` is true and query filters/offsets change.
  - Extended `HighBayDetailView` and `PickingReserveDetailView` with server/client SKU search and pagination (`Showing X–Y of Z`), delegating SKU row clicks to server-backed `skuFilter` when `detail.is_paginated` is true and computing Zone 3 tray share percentages against `detail.metrics.current_trays` rather than the truncated page sum.
  - Extended `ZoneLUExplorer` with server-pagination props (`isServerPaginated`, `totalLusCount`, `filteredLusCount`, `hasMoreLus`, `serverOffset`, `serverLimit`, `serverSearch`, `serverLuType`, `serverSkuFilter`, `onServerQueryChange`) while keeping client-side filtering and `PAGE_SIZE = 50` pagination unchanged for unpaginated small zones.

### Task 2: Scale `ExactOrdersEditor`, `orderBuilder`, `AutoWaveConfigPanel`, and `OrderGeneratorModal` via `/catalog` combobox and truncated validation
- **Commit:** `265fc38` (`feat(phase-2): add searchable /catalog SKU combobox and truncated catalog validation to Order Generator`)
- **Files Modified:**
  - `warehouse_sim/frontend/src/utils/orderBuilder.ts`
  - `warehouse_sim/frontend/src/utils/orderSchedulePreview.ts`
  - `warehouse_sim/frontend/src/components/orders/ExactOrdersEditor.tsx`
  - `warehouse_sim/frontend/src/components/orders/AutoWaveConfigPanel.tsx`
  - `warehouse_sim/frontend/src/components/OrderGeneratorModal.tsx`
- **Changes:**
  - Extended `estimateExactOrderCubature`, `validateExactOrders`, and `validateAutoWaveConfigDraft` in `orderBuilder.ts` (and `computeManualBatchSchedulePreview` in `orderSchedulePreview.ts`) to accept `{ knownCatalogItems, catalogIsTruncated }`, merging `availableItems` with `knownCatalogItems` and preventing false `"Unknown SKU"` client validation rejections when `catalogIsTruncated` is true.
  - Added a threshold-gated searchable SKU combobox (`role="combobox"`, `aria-label="Order X Line Y SKU"`, capped at 50 visible `role="option"` entries, 200 ms debounced `onSearchCatalog` lookup) to `ExactOrdersEditor` when `catalogIsTruncated` or `> 100` SKUs, while preserving the native `<select>` for `<= 100` untruncated catalogs.
  - Wired `catalogTotalCount`, `catalogIsTruncated`, `knownCatalogItems`, and `searchCatalog` from `useSimStore` through `OrderGeneratorModal` and `AutoWaveConfigPanel`.

### Task 3: Create `ZoneOrderScalability.test.tsx` and verify full frontend and Phase 2 backend scalability suites
- **Commit:** `c783e87` (`test(phase-2): add ZoneOrderScalability Vitest suite for 10k-SKU ZoneDetail and OrderGenerator`)
- **Files Created:**
  - `warehouse_sim/frontend/src/__tests__/ZoneOrderScalability.test.tsx`
- **Verification Results:**
  - `npm --prefix warehouse_sim/frontend run verify`:
    - `tsc --noEmit`: Passed (0 errors)
    - `vitest run`: **27 test files passed, 354 tests passed** (including 6 new tests in `ZoneOrderScalability.test.tsx` and 6 tests in `StatisticsScalability.test.tsx`)
    - `vite build`: Passed (`dist/assets/index-CzndcXV6.js` built in 2.00s)
  - `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_scalability_persistence.py warehouse_sim/tests/test_scalability_telemetry.py warehouse_sim/tests/test_scalability_engine.py warehouse_sim/tests/test_scalability_api.py`:
    - **17 passed** in 113.73s
  - Confirmed `warehouse_sim/src/data/warehouse_sim.db*` was never staged or committed.

## Deviations from Plan
- None.
