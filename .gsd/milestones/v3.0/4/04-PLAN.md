---
phase: 4
plan: 04
wave: 3
depends_on:
  - "02"
  - "03"
files_modified:
  - warehouse_sim/frontend/src/pages/ZoneDetailPage.tsx
  - warehouse_sim/frontend/src/pages/__tests__/ZoneDetailPage.test.tsx
  - warehouse_sim/frontend/src/__tests__/App.test.tsx
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "All 5 dedicated zone routes (/zones/high-bay, /zones/repacking, /zones/picking-reserve, /zones/picking, /zones/shipping-buffer) render their specialized Zone 1–5 detail views via ZoneDetailPage with live/step/pause/rewind/state-switch auto-refresh and manual refresh."
    - "Zone 3 (/zones/picking-reserve) displays the accurate distinct SKU count from metrics.sku_tray_counts instead of empty sku_breakdown.length."
    - "Selecting any LU, Station, RPO, PIO, or Queued TPO on any Zone Detail route or /orders opens the persistent EntityInspector drawer inside App."
    - "Full Phase 4 frontend verification (tsc --noEmit, all Vitest suites, and Vite production build) passes with 0 errors."
  artifacts:
    - "warehouse_sim/frontend/src/pages/ZoneDetailPage.tsx"
    - "warehouse_sim/frontend/src/pages/__tests__/ZoneDetailPage.test.tsx"
    - "warehouse_sim/frontend/src/__tests__/App.test.tsx"
  key_links:
    - "ZoneDetailPage -> useSimAutoRefresh -> useSimStore.fetchZoneDetail(meta.zoneId, replaySimTime)"
    - "ZoneDetailPage -> ZoneSpecificViewRouter -> Zone 1..5 views -> useSimStore.selectEntity"
    - "App routes (/zones/*, /orders) + EntityInspectorSlot persistence"
---

# Plan 4.04: `ZoneDetailPage` Integration, Cross-Route Tests & Phase 4 Verification

## Objective
Wire all 5 specialized Zone Detail views and `useSimAutoRefresh` into `ZoneDetailPage.tsx` (fixing Zone 3's SKU count derivation and ensuring background-refresh-safe updates across Live, Pause, Step, Rewind, Replay, and State-Switch flows), add dedicated integration tests for `ZoneDetailPage` and cross-route `EntityInspector` usage in `App.test.tsx`, and verify the entire frontend build and test suite.

## Context
Load these files for context:
- [.gsd/SPEC.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/SPEC.md)
- [.gsd/ROADMAP.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/ROADMAP.md)
- [.gsd/phases/4/RESEARCH.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/phases/4/RESEARCH.md)
- [warehouse_sim/frontend/src/pages/ZoneDetailPage.tsx](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/frontend/src/pages/ZoneDetailPage.tsx)
- [warehouse_sim/frontend/src/components/zone-detail/ZoneSpecificViews.tsx](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/frontend/src/components/zone-detail/ZoneSpecificViews.tsx)
- [warehouse_sim/frontend/src/hooks/useSimAutoRefresh.ts](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/frontend/src/hooks/useSimAutoRefresh.ts)
- [warehouse_sim/frontend/src/__tests__/App.test.tsx](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/frontend/src/__tests__/App.test.tsx)

## Tasks

<task type="auto">
  <name>Wire ZoneSpecificViewRouter and useSimAutoRefresh into ZoneDetailPage.tsx</name>
  <files>
    warehouse_sim/frontend/src/pages/ZoneDetailPage.tsx
  </files>
  <action>
    Update `warehouse_sim/frontend/src/pages/ZoneDetailPage.tsx`:
    1. Replace the Phase 3 placeholder notice with `<ZoneSpecificViewRouter detail={currentDetail} onSelectEntity={(id, type) => void selectEntity(id, type)} />` when `currentDetail` is loaded (and keep clean loading skeleton when `!currentDetail && isLoadingZoneDetail`).
    2. Replace the manual `useEffect` with `useSimAutoRefresh`:
       - Read `activeProfileId`, `activeStateId`, `snapshot`, `mode`, `replaySimTime`, `dataRevision` (`useSimStore((s) => s.dataRevision ?? 0)`), `zoneDetail`, `isLoadingZoneDetail`, `fetchZoneDetail`, and `selectEntity` from `useSimStore`.
       - Compute `effectiveReplayTime = mode === 'REPLAY' && replaySimTime !== null ? replaySimTime : snapshot?.mode === 'REPLAY' ? snapshot.sim_time : undefined;`
         (Note: when `snapshot?.mode === 'LIVE'` and `mode === 'LIVE'`, `effectiveReplayTime` is `undefined`, preserving `App.test.tsx:257`'s `expect(fetchZoneDetailSpy).toHaveBeenCalledWith(zone.zoneId, undefined)`.)
       - Call `useSimAutoRefresh({ enabled: Boolean(activeProfileId && meta.zoneId), scopeKey: `${activeProfileId ?? ''}|${activeStateId ?? ''}|${meta.zoneId}|${effectiveReplayTime ?? 'live'}`, simTime: snapshot?.sim_time, runStatus: snapshot?.run_status, mode: snapshot?.mode ?? mode, dataRevision, onRefresh: () => fetchZoneDetail?.(meta.zoneId, effectiveReplayTime) })`.
    3. Fix the Zone 3 `skuCount` header KPI bug (`ZoneDetailPage.tsx:108`):
       - When `meta.zoneId === 'ZONE_3_SCP_RESERVE'` and `currentDetail`: compute `Object.keys((currentDetail.metrics.sku_tray_counts as Record<string, number> | undefined) ?? {}).length`.
       - Otherwise use `currentDetail?.sku_breakdown.length ?? fallback.skuCount`.
    4. Keep `data-testid="zone-detail-page"`, `data-testid={`zone-detail-${zoneSlug}`}`, `← Back to Overview`, `Zone {meta.zoneNumber}: {meta.label}`, `{meta.zoneId}` badge, and summary cards (`Loading Units`, `Stations`, `Distinct SKUs`).
    5. Add a `LIVE` / `REPLAY` badge and a manual `Refresh` button (`onClick={() => void fetchZoneDetail?.(meta.zoneId, effectiveReplayTime)}`) in the top bar; show a subtle inline syncing indicator when `isLoadingZoneDetail && currentDetail !== null` without unmounting `<ZoneSpecificViewRouter />`.

    AVOID: Unmounting `<ZoneSpecificViewRouter />` during background auto-refresh (`isLoadingZoneDetail === true` when `currentDetail` is already populated), which resets user search/pagination filters inside `ZoneLUExplorer`.
    USE: `!currentDetail` guard for skeleton rendering and `useSimAutoRefresh` with `activeStateId` + `dataRevision` included.
  </action>
  <verify>
    ./warehouse_sim/frontend/node_modules/.bin/tsc -p warehouse_sim/frontend/tsconfig.json --noEmit && npm --prefix warehouse_sim/frontend test -- src/__tests__/App.test.tsx
  </verify>
  <done>
    `ZoneDetailPage.tsx` renders all 5 specialized zone views, fixes Zone 3's SKU count, refreshes across Live/Pause/Step/Rewind/State-Switch, and passes `tsc --noEmit` and `App.test.tsx`.
  </done>
</task>

<task type="auto">
  <name>Add ZoneDetailPage tests and expand App.test.tsx cross-route EntityInspector tests</name>
  <files>
    warehouse_sim/frontend/src/pages/__tests__/ZoneDetailPage.test.tsx
    warehouse_sim/frontend/src/__tests__/App.test.tsx
  </files>
  <action>
    1. Create `warehouse_sim/frontend/src/pages/__tests__/ZoneDetailPage.test.tsx`:
       - Test all 5 `zoneSlug` values (`high-bay`, `repacking`, `picking-reserve`, `picking`, `shipping-buffer`) render full Zone 1–5 detail sections (SKU rows/Pallets, Repacking stations/RPOs, Reserve capacity/`sku_tray_counts` + Trays, Picking stations/PIOs/countdowns, Outbound pallets/SLA).
       - Verify Zone 3 header `Distinct SKUs` KPI displays `Object.keys(metrics.sku_tray_counts).length` rather than `0`.
       - Verify `activeStateId` change triggers `fetchZoneDetail` re-fetch for the same `activeProfileId`.
       - Verify `REPLAY` mode passes `snapshot.sim_time` to `fetchZoneDetail(zoneId, simTime)`.
       - Verify `PAUSED` step (`sim_time` change) and `dataRevision` bump trigger refresh, and `isLoadingZoneDetail: true` with loaded `zoneDetail` keeps rendered detail visible while manual `Refresh` works.
       - Verify clicking entities inside `ZoneDetailPage` calls `selectEntity(...)`.
    2. Update `warehouse_sim/frontend/src/__tests__/App.test.tsx`:
       - Preserve all 15 existing Phase 3 tests intact.
       - Add an integration test verifying that clicking a pallet / station entity inside `/zones/high-bay` or `/zones/repacking` triggers `selectEntity` and opens `EntityInspector` (`w-96` in `entity-inspector-slot`).
       - Add an integration test verifying that clicking a PIO timeline row on `/orders` triggers `selectEntity(pio_id, 'PIO')` and opens `EntityInspector` (`w-96` in `entity-inspector-slot`).

    AVOID: Modifying or relaxing any existing assertions in `App.test.tsx` (such as `replay-timeline-slot` absence or exact `fetchZoneDetailSpy` / `fetchOrderTimelineSpy` mount call expectations).
    USE: Additive route/inspector integration tests in `App.test.tsx` and focused unit tests in `ZoneDetailPage.test.tsx`.
  </action>
  <verify>
    npm --prefix warehouse_sim/frontend test -- src/pages/__tests__/ZoneDetailPage.test.tsx src/__tests__/App.test.tsx
  </verify>
  <done>
    All tests in `ZoneDetailPage.test.tsx` and `App.test.tsx` pass with 0 failures.
  </done>
</task>

<task type="auto">
  <name>Run full frontend verification suite (tsc --noEmit, vitest run, vite build)</name>
  <files>
    warehouse_sim/frontend/src/pages/ZoneDetailPage.tsx
    warehouse_sim/frontend/src/pages/__tests__/ZoneDetailPage.test.tsx
    warehouse_sim/frontend/src/__tests__/App.test.tsx
  </files>
  <action>
    Run the complete Phase 4 frontend verification pipeline from the workspace root and confirm clean pass across TypeScript strict checking, all Vitest test files, and Vite production bundling:
    1. Run `./warehouse_sim/frontend/node_modules/.bin/tsc -p warehouse_sim/frontend/tsconfig.json --noEmit`.
    2. Run `npm --prefix warehouse_sim/frontend run verify` (which executes `tsc --noEmit && vitest run && vite build`).
    3. If any strict TS unused import/parameter warning or build/test issue appears in any Phase 4 file, resolve it cleanly and re-run `npm --prefix warehouse_sim/frontend run verify` until exit code `0`.

    AVOID: Ignoring `noUnusedLocals` / `noUnusedParameters` TypeScript failures or skipping `vite build`.
    USE: Full `npm --prefix warehouse_sim/frontend run verify` command as final gate.
  </action>
  <verify>
    npm --prefix warehouse_sim/frontend run verify
  </verify>
  <done>
    `tsc --noEmit` exits 0, all Vitest test files pass 100%, and `vite build` succeeds with 0 errors.
  </done>
</task>

</tasks>

## Must-Haves
After all tasks complete, verify:
- [ ] All 5 dedicated Zone Detail routes (`/zones/high-bay`, `/zones/repacking`, `/zones/picking-reserve`, `/zones/picking`, `/zones/shipping-buffer`) display full individual SKU/Pallet/Tray/Worker/Robot/Station/Queue details and live/replay/step/state-switch refresh.
- [ ] Zone 3 `Distinct SKUs` header KPI derives from `metrics.sku_tray_counts`.
- [ ] `EntityInspector` opens and stays wired across Overview, all 5 Zone Detail routes, and `/orders`.
- [ ] `npm --prefix warehouse_sim/frontend run verify` (`tsc --noEmit && vitest run && vite build`) passes cleanly.

## Success Criteria
- [ ] All 3 tasks verified passing
- [ ] Full Phase 4 frontend verification suite passes with 0 failures
