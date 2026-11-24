---
phase: 2
plan: 5
wave: 3
depends_on: ["04"]
files_modified:
  - warehouse_sim/frontend/src/types/warehouse.ts
  - warehouse_sim/frontend/src/services/api.ts
  - warehouse_sim/frontend/src/store/useSimStore.ts
  - warehouse_sim/frontend/src/components/ZoneCard.tsx
  - warehouse_sim/frontend/src/components/statistics/SkuFilterBar.tsx
  - warehouse_sim/frontend/src/components/statistics/StatisticsLineChart.tsx
  - warehouse_sim/frontend/src/pages/StatisticsPage.tsx
  - warehouse_sim/frontend/src/__tests__/StatisticsScalability.test.tsx
autonomous: true
gap_closure: false
must_haves:
  truths:
    - "Frontend TypeScript contracts, `api.ts`, and `useSimStore.ts` consume bounded `/orders/config`, `/catalog`, `/statistics`, `/timeline`, and `/zones/{zone_id}` responses without breaking any existing `useSimStore.test.ts` call expectations"
    - "`ZoneCard.tsx` displays accurate zone-wide `active_sku_count` (`Zone 1`) and `stocked_sku_count` (`Zone 3`) even when WS `<64 KB` payloads omit per-SKU breakdown arrays on 10,000-SKU catalogs"
    - "`StatisticsPage.tsx` and `SkuFilterBar.tsx` preserve auto-select-all behavior for `<= 50` untruncated SKUs, default to Top 5 SKUs with search-capped <= 50 pills when `> 50` or `is_truncated`, and allow searching + plotting any arbitrary server SKU via `/catalog` + `/statistics?skus=...`"
    - "`StatisticsLineChart.tsx` never loops over thousands of inactive configs when zero series are visible"
    - "`npm --prefix warehouse_sim/frontend run verify` passes `tsc --noEmit`, all existing Vitest tests, `StatisticsScalability.test.tsx`, and `vite build`"
  artifacts:
    - path: "warehouse_sim/frontend/src/types/warehouse.ts"
      provides: "TS interfaces for CatalogSearchResponse, pagination metadata on ZoneDetailResponse, and truncation metadata on PIOConfigResponse/SimulationStatisticsResponse"
      contains: "CatalogSearchResponse"
    - path: "warehouse_sim/frontend/src/services/api.ts"
      provides: "searchCatalog and extended optional query params for getOrdersConfig, getStatistics, getTimeline, getZoneDetail"
      contains: "searchCatalog"
    - path: "warehouse_sim/frontend/src/components/statistics/SkuFilterBar.tsx"
      provides: "Searchable SKU selector capped at 50 visible pills plus server SKU lookup trigger for truncated catalogs"
      contains: "search"
    - path: "warehouse_sim/frontend/src/__tests__/StatisticsScalability.test.tsx"
      provides: "Vitest coverage for large/truncated StatisticsPage, arbitrary server SKU plotting, small-catalog regression, and ZoneCard WS count fallback"
      min_lines: 120
  key_links:
    - from: "warehouse_sim/frontend/src/services/api.ts"
      to: "warehouse_sim/backend/routes.py"
      via: "GET /simulation/{id}/catalog, /orders/config, /statistics?skus=..., /zones/{zone_id}"
      pattern: "/catalog|include_catalog|skus"
    - from: "warehouse_sim/frontend/src/pages/StatisticsPage.tsx"
      to: "warehouse_sim/frontend/src/store/useSimStore.ts"
      via: "fetchStatistics({ skus }) and searchCatalog for arbitrary non-Top-N SKU reconstruction"
      pattern: "fetchStatistics|searchCatalog"
    - from: "warehouse_sim/frontend/src/components/statistics/SkuFilterBar.tsx"
      to: "warehouse_sim/frontend/src/pages/StatisticsPage.tsx"
      via: "onServerSearch / pinned SKU selection callbacks"
      pattern: "onServerSearch|totalSkuCount"
---

<objective>
Update frontend types, API client, Zustand store, `ZoneCard`, and the Statistics UI (`SkuFilterBar`, `StatisticsLineChart`, `StatisticsPage`) to stay fast and bounded on 10,000-SKU truncated payloads with interactive SKU search and arbitrary server-backed chart plotting, while preserving 100% compatibility with all existing 8-SKU / 18-SKU tests.

Purpose: Prevent 10,000-button DOM crashes on `StatisticsPage`, render accurate zone SKU counts from `<64 KB` WS snapshots in `ZoneCard`, and enable plotting arbitrary non-Top-N SKUs via Plan 04's `/catalog` and `/statistics?skus=...` endpoints.
Output: Updated TS types/client/store/ZoneCard/Statistics components + `StatisticsScalability.test.tsx`.
</objective>

<execution_context>
@.agents/skills/executor/SKILL.md
@.gsd/SPEC.md
@.gsd/ROADMAP.md
@.gsd/phases/2/RESEARCH.md
</execution_context>

<context>
@.gsd/phases/2/04-PLAN.md
@warehouse_sim/frontend/src/types/warehouse.ts
@warehouse_sim/frontend/src/services/api.ts
@warehouse_sim/frontend/src/store/useSimStore.ts
@warehouse_sim/frontend/src/components/ZoneCard.tsx
@warehouse_sim/frontend/src/components/statistics/SkuFilterBar.tsx
@warehouse_sim/frontend/src/components/statistics/StatisticsLineChart.tsx
@warehouse_sim/frontend/src/pages/StatisticsPage.tsx
@warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts
@warehouse_sim/frontend/src/pages/__tests__/StatisticsPage.test.tsx
@warehouse_sim/frontend/src/components/statistics/__tests__/StatisticsLineChart.test.tsx
</context>

<tasks>

<task type="auto">
  <name>Task 1: Extend TS contracts, `api.ts`, `useSimStore.ts`, and `ZoneCard.tsx` for bounded catalogs and paginated zones</name>
  <files>
    warehouse_sim/frontend/src/types/warehouse.ts
    warehouse_sim/frontend/src/services/api.ts
    warehouse_sim/frontend/src/store/useSimStore.ts
    warehouse_sim/frontend/src/components/ZoneCard.tsx
  </files>
  <action>
    1. In `warehouse_sim/frontend/src/types/warehouse.ts`:
       - Extend `PIOConfigResponse` with `catalog_total_count?: number` and `catalog_is_truncated?: boolean`.
       - Export `CatalogSearchResponse` (`profile_id`, `state_id`, `total_count`, `filtered_count`, `limit`, `offset`, `has_more`, `items: AvailableCatalogItem[]`).
       - Extend `SimulationStatisticsResponse` with `catalog_sku_count?: number | null`, `hb_active_sku_count?: number | null`, `scp_active_sku_count?: number | null`, and `is_truncated?: boolean`.
       - Extend `ZoneDetailResponse` with optional `filtered_lus_count?: number | null`, `has_more_lus?: boolean`, `total_skus_count?: number | null`, `filtered_skus_count?: number | null`, `has_more_skus?: boolean`, `is_paginated?: boolean`.
       - Export `ZoneDetailQueryOptions` (`stateId?: string`, `simTime?: number`, `limit?: number`, `offset?: number`, `search?: string`, `luType?: string`, `skuFilter?: string`, `skuLimit?: number`, `skuOffset?: number`, `skuSearch?: string`).
    2. In `warehouse_sim/frontend/src/services/api.ts`:
       - Extend `getOrdersConfig(profileId: string, options?: { includeCatalog?: boolean })` to append `?include_catalog=...` only when `options?.includeCatalog !== undefined`.
       - Add `searchCatalog(profileId: string, options?: { q?: string; abcClass?: 'A' | 'B' | 'C'; limit?: number; offset?: number }): Promise<CatalogSearchResponse>` targeting `/simulation/${encodeURIComponent(profileId)}/catalog` and export it inside `export const api`.
       - Extend `getTimeline` (`includePerItem?: boolean`), `getStatistics` (`skus?: string[]`, `topN?: number`), and `getZoneDetail` (`limit`, `offset`, `search`, `luType`, `skuFilter`, `skuLimit`, `skuOffset`, `skuSearch`), only emitting query parameters that are explicitly provided (so existing call assertions matching `{ simTime, stateId }` remain untouched).
    3. In `warehouse_sim/frontend/src/store/useSimStore.ts`:
       - Add `catalogTotalCount: number`, `catalogIsTruncated: boolean`, and `knownCatalogItems: Record<string, AvailableCatalogItem>` to store state (reset on profile switch in `loadProfile`, populated whenever `fetchOrdersConfig` or `searchCatalog` returns catalog items).
       - CRITICAL: Keep `void get().fetchOrdersConfig()` in `applyActivatedSnapshot`, WS `stateChanged`, and `rewindToTime` exactly as tested in `useSimStore.test.ts` (Plan 04 keeps `GET /orders/config` < 32 KB!).
       - Add `searchCatalog(options?: { q?: string; abcClass?: 'A' | 'B' | 'C'; limit?: number; offset?: number }): Promise<CatalogSearchResponse | null>` action that calls `api.searchCatalog` and caches returned `AvailableCatalogItem`s in `knownCatalogItems`.
       - Update `fetchStatistics(options?: { skus?: string[]; topN?: number; maxPoints?: number })` and `fetchZoneDetail(zoneId: string, query?: Omit<ZoneDetailQueryOptions, 'stateId' | 'simTime'>)` so default calls with no extra args still pass only `{ simTime, stateId }` to `api.getStatistics` / `api.getZoneDetail` (`useSimStore.test.ts` lines 487 & 1964 compatibility).
    4. In `warehouse_sim/frontend/src/components/ZoneCard.tsx`:
       - Verify Zone 1 prefers `data.active_sku_count ?? data.sku_breakdown?.length ?? 0` and Zone 3 prefers `data.stocked_sku_count ?? Object.keys(data.sku_tray_counts || {}).length` consistently everywhere SKU counts are formatted, and handles empty `sku_breakdown` / `sku_tray_counts` arrays cleanly when `active_sku_count` / `stocked_sku_count` > 0 (showing e.g. summary count without misleading zero states or rendering bugs). Preserve all existing test IDs and text expected by `ZoneCard.test.tsx`.
  </action>
  <verify>
    `npm --prefix warehouse_sim/frontend run test -- src/store/__tests__/useSimStore.test.ts src/components/__tests__/ZoneCard.test.tsx` and `npx --prefix warehouse_sim/frontend tsc --noEmit` both pass cleanly.
  </verify>
  <done>
    Store, API client, TS types, and `ZoneCard` consume Plan 04's bounded & searchable endpoints seamlessly while 100% passing existing `useSimStore` and `ZoneCard` Vitest suites.
  </done>
</task>

<task type="auto">
  <name>Task 2: Scale `SkuFilterBar.tsx`, `StatisticsLineChart.tsx`, and `StatisticsPage.tsx` with search, Top-5 gating, and arbitrary SKU plotting</name>
  <files>
    warehouse_sim/frontend/src/components/statistics/SkuFilterBar.tsx
    warehouse_sim/frontend/src/components/statistics/StatisticsLineChart.tsx
    warehouse_sim/frontend/src/pages/StatisticsPage.tsx
  </files>
  <action>
    1. In `warehouse_sim/frontend/src/components/statistics/SkuFilterBar.tsx`:
       - Add optional props: `totalSkuCount?: number`, `isCatalogTruncated?: boolean`, `onServerSearch?: (query: string) => Promise<AvailableCatalogItem[]> | void`, `serverResults?: AvailableCatalogItem[]`, `onPinServerSku?: (sku: string) => void`, `isSearchingServer?: boolean`.
       - Preserve identical pill-bar rendering when `itemKeys.length <= 50 && !isCatalogTruncated` (zero behavioral change for existing `StatisticsPage.test.tsx` and `StatisticsLineChart.test.tsx` tests!).
       - When `itemKeys.length > 50 || isCatalogTruncated`:
         - Render a compact SKU filter search input (`data-testid="${testId}-search"`, placeholder `"Search SKU..."`).
         - Filter pills client-side by `searchTerm` (against SKU string + optional description map), prioritizing already-selected SKUs first and capping visible pill buttons at `50` (`MAX_VISIBLE_PILLS = 50`).
         - Show a concise status badge: `Showing ${visiblePills.length} of ${totalSkuCount ?? itemKeys.length} SKUs — search to filter`.
         - When `searchTerm.trim().length >= 2` and `onServerSearch` is provided (debounced ~200 ms), show matching server hits not already in `itemKeys` (capped at 15 quick-add chips calling `onPinServerSku(item.item_number)` so any SKU in the 10k catalog can be pulled into the chart).
    2. In `warehouse_sim/frontend/src/components/statistics/StatisticsLineChart.tsx`:
       - At the empty-selection domain calculation (~line 138 where `visibleSeries.length === 0`), change fallback from iterating all `seriesConfigs` to `seriesConfigs.slice(0, 1)` so an un-selected large catalog never loops thousands of times on render. Keep all existing `+9 hidden` legend overflow behavior (`MAX_LEGEND_ITEMS = 6`) intact (`StatisticsLineChart.test.tsx`).
    3. In `warehouse_sim/frontend/src/pages/StatisticsPage.tsx`:
       - Compute `isLargeCatalog = availableItemKeys.length > 50 || Boolean(statistics?.is_truncated) || (statistics?.catalog_sku_count ?? 0) > 50`.
       - Initial SKU selection (`!hasCustomized`):
         - When `!isLargeCatalog`: keep exact `new Set(availableItemKeys)` auto-select-all behavior.
         - When `isLargeCatalog`: auto-select Top 5 SKUs (`selectTopSkuKeys(latestPoint, availableItemKeys, 5)`) instead of all SKUs!
       - Track `pinnedSkus: string[]` state (reset when active `profileId` changes). When the user picks a server-searched SKU via `SkuFilterBar`'s `onPinServerSku(sku)`:
         - Add `sku` to `pinnedSkus` and `selectedKeys` (marking `hasCustomized = true`), and call `fetchStatistics({ skus: nextPinnedSkus })` so Plan 04 reconstructs exact `MovementLog` history for that SKU and includes it in `statistics.timeline.series` and `statistics.current`! (Also re-include `pinnedSkus` if refreshing stats while pinned.)
       - Only construct `StatisticsSeriesConfig` entries for `'total'` + selected SKUs when `isLargeCatalog` (still supporting any pinned/selected SKUs, never instantiating 10,000 configs when small toggle or untruncated lists aren't active).
  </action>
  <verify>
    `npm --prefix warehouse_sim/frontend run test -- src/pages/__tests__/StatisticsPage.test.tsx src/components/statistics/__tests__/StatisticsLineChart.test.tsx` passes with 100% green assertions.
  </verify>
  <done>
    `StatisticsPage`, `SkuFilterBar`, and `StatisticsLineChart` stay responsive and capped on 10,000-SKU truncated payloads, support arbitrary server-searched SKU plotting, and leave small-catalog behavior untouched.
  </done>
</task>

<task type="auto">
  <name>Task 3: Create `StatisticsScalability.test.tsx` and run full frontend `verify`</name>
  <files>
    warehouse_sim/frontend/src/__tests__/StatisticsScalability.test.tsx
  </files>
  <action>
    Write Vitest suite `warehouse_sim/frontend/src/__tests__/StatisticsScalability.test.tsx` verifying:
    1. **Truncated / 5,000+ SKU `StatisticsPage` auto-Top-5 & bounded DOM pills:**
       - Mock store state with `statistics` having `catalog_sku_count: 5000`, `hb_active_sku_count: 4800`, `is_truncated: true`, and 50 Top-N series keys (`SKU-00001`..`SKU-00050`).
       - Render `<StatisticsPage />`; verify search input `data-testid` is rendered, pill button count is bounded (`<= 50` + search state, NOT 5000), caption references `5000 SKUs`, and default active SKU selection has `<= 5` Top-N series enabled (not all 50 or 5000).
    2. **Arbitrary non-Top-N server SKU lookup & reconstruction:**
       - Mock `searchCatalog` returning `SKU-08421` (`widget 8421`) and `fetchStatistics` spy. Type `SKU-08421` in the filter search box, trigger/click the returned server SKU chip, and verify `fetchStatistics` is invoked with `{ skus: expect.arrayContaining(['SKU-08421']) }` and the pinned SKU toggles into selected series.
    3. **Small untruncated catalog regression check (`<= 50` SKUs):**
       - Render `<StatisticsPage />` with an 8-SKU untruncated response (`is_truncated: false`, `catalog_sku_count: 8`); verify all 8 SKU pills are rendered active by default and no truncated-catalog clutter breaks existing selection.
    4. **`ZoneCard` WS summary SKU count check:**
       - Render HB & SCP `ZoneCard` with `active_sku_count: 10000` / `stocked_sku_count: 2500` and empty `sku_breakdown: []` / `sku_tray_counts: {}` (matching `<64 KB` WS frame); assert `10,000` / `2,500` SKU metrics display accurately instead of `0`.
  </action>
  <verify>
    `npm --prefix warehouse_sim/frontend run verify` (`tsc --noEmit && vitest run && vite build`) passes completely with zero TypeScript errors, zero Vitest failures, and clean production bundle build.
  </verify>
  <done>
    All existing Vitest tests plus `StatisticsScalability.test.tsx`, `tsc --noEmit`, and `vite build` pass cleanly.
  </done>
</task>

</tasks>

<verification>
Run complete frontend verification pipeline:
`npm --prefix warehouse_sim/frontend run verify`
Inspect test output to ensure `useSimStore.test.ts`, `ZoneCard.test.tsx`, `StatisticsPage.test.tsx`, `StatisticsLineChart.test.tsx`, and `StatisticsScalability.test.tsx` all pass.
</verification>

<success_criteria>
- `warehouse.ts`, `api.ts`, `useSimStore.ts`, `ZoneCard.tsx` cleanly integrate `/catalog`, bounded `/orders/config`, `/statistics?skus=`, and zone pagination metadata with 100% `useSimStore.test.ts` pass
- `StatisticsPage`, `SkuFilterBar`, `StatisticsLineChart` auto-select Top 5 & search-cap pills at `>50`/truncated SKUs while keeping auto-select-all for `<=50`
- Searching & pinning any non-Top-N SKU calls `/catalog` + `/statistics?skus=...` and plots its reconstructed time series
- `npm --prefix warehouse_sim/frontend run verify` passes cleanly
</success_criteria>

<output>
After completion, create `.gsd/phases/2/05-SUMMARY.md` documenting TS/store/Statistics UI scalability changes, backward-compatibility gating thresholds, and `npm run verify` results.
</output>
