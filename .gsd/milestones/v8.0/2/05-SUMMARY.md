---
phase: 2
plan: 5
completed_at: 2026-11-23T17:24:15+01:00
duration_minutes: 7
---

# Summary: Frontend Store, ZoneCard & Statistics 10,000-SKU Scalability

## Results
- `3/3` tasks completed and committed atomically (`441a1ba`, `695434e`, `2c4b27f`)
- Full frontend verification pipeline (`npm --prefix warehouse_sim/frontend run verify`) passed: `tsc --noEmit` (0 errors), `vitest run` (26 test files / 348 tests passed), `vite build` (succeeded in 1.66s)

## Tasks Completed
| Task | Description | Commit | Status |
|------|-------------|--------|--------|
| 1 | Extend TS contracts, `api.ts`, `useSimStore.ts`, and `ZoneCard.tsx` for bounded catalogs and paginated zones | `441a1ba` | ✅ |
| 2 | Scale `SkuFilterBar.tsx`, `StatisticsLineChart.tsx`, and `StatisticsPage.tsx` with search, Top-5 gating, and arbitrary SKU plotting | `695434e` | ✅ |
| 3 | Create `StatisticsScalability.test.tsx` and run full frontend `verify` | `2c4b27f` | ✅ |

## Deviations Applied
- **[Rule 2 - Missing Critical]** Added `active_sku_count?: number | null`, `is_truncated?: boolean` on `HighBayZoneState` and `stocked_sku_count?: number | null`, `is_truncated?: boolean` on `SCPReserveZoneState` in `warehouse_sim/frontend/src/types/warehouse.ts` to match Plan 02 backend schemas and allow strict `tsc --noEmit` type-checking in `ZoneCard.tsx` and `StatisticsPage.tsx`.
- **[Rule 3 - Blocking]** Extended `useSimStore.fetchZoneDetail` signature to `(zoneId, simTimeOrQuery?, extraQuery?)` so existing `ZoneDetailPage.tsx` calls (`fetchZoneDetail(zoneId, effectiveReplayTime)`) and `useSimStore.test.ts` assertions remain valid prior to Plan 06.
- **[Rule 1 - Bug]** Updated `StatisticsPage.tsx` KPI counters (`hbActiveSkuCount` / `scpActiveSkuCount`) to prefer `active_sku_count` / `stocked_sku_count` / `hb_active_sku_count` / `scp_active_sku_count` when payloads are truncated (`is_truncated: true`) instead of counting only Top-N map keys.

## Backward-Compatibility Gating Thresholds
- **`LARGE_CATALOG_THRESHOLD = 50`** (`StatisticsPage.tsx`, `SkuFilterBar.tsx`):
  - **Untruncated `<= 50` SKUs** (`itemKeys.length <= 50 && !is_truncated && catalog_sku_count <= 50`): preserves auto-select-all default (`hasCustomized: false`), renders all SKU pills without search input or truncation caption, and builds full `StatisticsSeriesConfig` entries identically to existing 8-SKU and 18-SKU tests.
  - **`> 50` SKUs or `is_truncated === true`**: defaults selection to Top 5 SKUs (`selectTopSkuKeys(..., 5)`), renders `<input data-testid="${testId}-search">` + status badge (`Showing ${visiblePills.length} of ${totalCatalogCount} SKUs — search to filter`), prioritizes selected SKUs first and caps DOM pills at `MAX_VISIBLE_PILLS = 50`, debounces (200 ms) server-side `/catalog` lookup at `>= 2` chars showing up to `MAX_SERVER_RESULTS = 15` quick-add chips (`+ SKU-...`), pins selected server SKUs via `fetchStatistics({ skus })`, and builds `StatisticsSeriesConfig` entries only for `'total'` + selected SKUs.
- **Empty-selection chart fallback (`StatisticsLineChart.tsx`)**: falls back to `seriesConfigs.slice(0, 1)` when `visibleSeries.length === 0`, avoiding `O(N_skus * N_points)` Y-domain computation while keeping integer Y-axis ticks non-collapsed.

## Files Changed
- `warehouse_sim/frontend/src/types/warehouse.ts` — Added `CatalogSearchResponse`, `ZoneDetailQueryOptions`, truncation/count fields on `HighBayZoneState`, `SCPReserveZoneState`, `PIOConfigResponse`, `SimulationStatisticsResponse`, and pagination metadata on `ZoneDetailResponse`.
- `warehouse_sim/frontend/src/services/api.ts` — Added `searchCatalog` and optional query parameter forwarding for `getOrdersConfig`, `getTimeline`, `getStatistics`, and `getZoneDetail`.
- `warehouse_sim/frontend/src/store/useSimStore.ts` — Added `catalogTotalCount`, `catalogIsTruncated`, `knownCatalogItems`, `searchCatalog` action, and extended `fetchTimeline`, `fetchZoneDetail`, and `fetchStatistics` without changing default call shapes.
- `warehouse_sim/frontend/src/components/ZoneCard.tsx` — Preferred `active_sku_count` (Zone 1) and `stocked_sku_count` (Zone 3) with `.toLocaleString()` formatting when WS breakdowns are omitted.
- `warehouse_sim/frontend/src/components/statistics/SkuFilterBar.tsx` — Added search bar, 50-pill DOM cap with selected-first ordering, truncation badge, and debounced server catalog quick-add chips for large/truncated catalogs.
- `warehouse_sim/frontend/src/components/statistics/StatisticsLineChart.tsx` — Bounded empty-selection `yDomain` fallback to `seriesConfigs.slice(0, 1)`.
- `warehouse_sim/frontend/src/pages/StatisticsPage.tsx` — Gated Top-5 initial selection, selected-only series config construction, `pinnedSkus` + `/catalog` search + `/statistics?skus=...` reconstruction, and accurate truncated KPI active SKU counts.
- `warehouse_sim/frontend/src/__tests__/StatisticsScalability.test.tsx` — Added 6 Vitest tests (752 lines) covering 5,000-SKU truncated Top-5 gating & <=50 pill cap, `/catalog` + `/statistics?skus=SKU-08421` plotting, 8-SKU regression, `ZoneCard` WS 10,000/2,500 counts, `StatisticsLineChart` empty-selection scaling, and store/API integration.

## Verification
- `npm --prefix warehouse_sim/frontend run verify`: ✅ Passed (`tsc --noEmit` 0 errors; `vitest run` 26/26 files, 348/348 tests passed including `useSimStore.test.ts` [34], `ZoneCard.test.tsx` [14], `StatisticsPage.test.tsx` [8], `StatisticsLineChart.test.tsx` [13], `api.test.ts` [23], and `StatisticsScalability.test.tsx` [6]; `vite build` produced `dist/assets/index-DLo48dLE.js` in 1.66s).
- `git status`: Confirmed `warehouse_sim/src/data/warehouse_sim.db*` was never staged or committed.
