---
phase: 5
plan: 02
wave: 1
depends_on: []
files_modified:
  - warehouse_sim/frontend/src/components/EntityInspector.tsx
  - warehouse_sim/frontend/src/components/__tests__/EntityInspector.test.tsx
  - warehouse_sim/frontend/src/store/useSimStore.ts
  - warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts
  - warehouse_sim/frontend/src/__tests__/App.test.tsx
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "EntityInspector renders human-readable STATION order_lineage (rpo_number/pio_number/order_number), TPO lane_index and drill-down links, RPO details, PIO order lines/cubature, and ZONE capacity details."
    - "useSimStore clears stale selectedEntityId, selectedEntityType, selectedEntityDetail, and isLoadingEntityDetail on loadProfile and rewindToTime."
    - "App integration tests verify clicking overview ZoneCards navigates to /zones/*, inspecting entities on /zones/picking-reserve, /zones/picking, and /zones/shipping-buffer opens EntityInspector, and clicking an in-transit LU token on TransitCorridor opens EntityInspector."
  artifacts:
    - "warehouse_sim/frontend/src/components/EntityInspector.tsx"
    - "warehouse_sim/frontend/src/components/__tests__/EntityInspector.test.tsx"
    - "warehouse_sim/frontend/src/store/useSimStore.ts"
    - "warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts"
    - "warehouse_sim/frontend/src/__tests__/App.test.tsx"
  key_links:
    - "EntityInspector.tsx order_lineage fallback -> backend STATION order_lineage (rpo_number/pio_number/order_number)"
    - "EntityInspector.tsx general_info.lane_index -> backend TPO general_info.lane_index"
    - "useSimStore loadProfile/rewindToTime -> clears stale EntityInspector selection"
    - "App.tsx ZoneCard navigation & TransitCorridor onSelectEntity -> /zones/* routes & EntityInspectorSlot"
---

# Plan 5.02: Frontend Cross-Layer Fixes, EntityInspector & Store/App Integration Tests

## Objective
Resolve the frontend cross-layer mismatches documented in `.gsd/phases/5/RESEARCH.md` (Station `order_lineage` order-number fallback, TPO `lane_index` rendering, and stale `EntityInspector` selection across profile loads and rewinds) and close remaining Vitest coverage gaps across `EntityInspector.test.tsx`, `useSimStore.test.ts`, and `App.test.tsx`.

## Context
Load these files for context:
- [.gsd/SPEC.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/SPEC.md)
- [.gsd/ROADMAP.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/ROADMAP.md)
- [.gsd/phases/5/RESEARCH.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/phases/5/RESEARCH.md)
- [warehouse_sim/frontend/src/components/EntityInspector.tsx](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/frontend/src/components/EntityInspector.tsx)
- [warehouse_sim/frontend/src/components/__tests__/EntityInspector.test.tsx](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/frontend/src/components/__tests__/EntityInspector.test.tsx)
- [warehouse_sim/frontend/src/store/useSimStore.ts](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/frontend/src/store/useSimStore.ts)
- [warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts)
- [warehouse_sim/frontend/src/__tests__/App.test.tsx](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/frontend/src/__tests__/App.test.tsx)

## Tasks

<task type="auto">
  <name>Fix EntityInspector STATION lineage / TPO lane rendering and add TPO/RPO/PIO/ZONE tests</name>
  <files>
    warehouse_sim/frontend/src/components/EntityInspector.tsx
    warehouse_sim/frontend/src/components/__tests__/EntityInspector.test.tsx
  </files>
  <action>
    1. Update `warehouse_sim/frontend/src/components/EntityInspector.tsx`:
       - In the `Active / Parent Order Link` block (`EntityInspector.tsx:765-795`), check `Boolean(lineage && (lineage.order_id || lineage.order_number || lineage.rpo_number || lineage.pio_number))` and display `String(lineage?.order_number || lineage?.rpo_number || lineage?.pio_number || lineage?.order_id)` so backend `STATION` `order_lineage` payloads display human-readable `RPO-` / `PIO-` numbers rather than raw UUIDs even if `order_number` is absent.
       - In the `Key-Value Attributes Grid` (`EntityInspector.tsx:427-468`), add a clean attribute block when `generalInfo.lane_index != null`: display label `Corridor Lane` and value `Lane ${Number(generalInfo.lane_index) + 1}` (with `data-testid="inspector-lane-index"`).
    2. Expand `warehouse_sim/frontend/src/components/__tests__/EntityInspector.test.tsx` (preserving all 7 existing tests):
       - Add `test_inspector_renders_tpo_detail`: verify `TPO` badge, `source_zone` -> `target_zone` route, `Corridor Lane` (`Lane 2` for `lane_index: 1`), `priority`, `transit_duration_s`, and clicking `link-tpo-lu`, `link-related-rpo`, `link-related-pio` invokes `selectEntity` with expected `(id, type)`.
       - Add `test_inspector_renders_rpo_detail`: verify `RPO` badge, `item_number`, `layers_to_repack`, `cases_to_yield`, `section-packaging-spec`, and clicking `link-source-lu` / `link-target-station`.
       - Add `test_inspector_renders_pio_detail`: verify `PIO` badge, `section-cubature`, order lines table (`Seq`, `Item #`, `Req`, `Alloc`, `Picked` headers and row values), `link-outbound-lu`, `link-target-station`, and schedule timestamps.
       - Add `test_inspector_renders_zone_detail`: verify `ZONE` badge, `area_type`, `current_units_count / max_capacity_units`, and `reserved_inbound_count`.
       - Add `test_inspector_renders_backend_station_lineage_rpo_number`: verify `STATION` detail using backend keys (`order_id`, `rpo_number`, `order_type: 'RPO'`, without `order_number` or `active_order_id`) displays `RPO-...` instead of raw UUID and clicking `btn-inspect-lineage-order` calls `selectEntity(order_id, 'RPO')`.

    AVOID: Changing existing `data-testid` attributes or breaking the `active_order_id` / `active_order_number` card tested in `test_inspector_renders_station_detail` and `test_inspector_drill_down_navigation`.
    USE: Additive fallback keys (`rpo_number`, `pio_number`) and a clean `generalInfo.lane_index != null` nullish check (so lane `0` renders as `Lane 1`, not skipped as falsy!).
  </action>
  <verify>
    ./warehouse_sim/frontend/node_modules/.bin/tsc -p warehouse_sim/frontend/tsconfig.json --noEmit && npm --prefix warehouse_sim/frontend test -- src/components/__tests__/EntityInspector.test.tsx
  </verify>
  <done>
    `EntityInspector.tsx` renders lane index (including `0` -> `Lane 1`) and backend `rpo_number`/`pio_number` lineage cleanly, and all tests in `EntityInspector.test.tsx` pass.
  </done>
</task>

<task type="auto">
  <name>Clear stale EntityInspector selection on loadProfile and rewindToTime in useSimStore</name>
  <files>
    warehouse_sim/frontend/src/store/useSimStore.ts
    warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts
  </files>
  <action>
    1. Update `warehouse_sim/frontend/src/store/useSimStore.ts`:
       - Inside `loadProfile` (`useSimStore.ts:146-158`), clear stale inspector state: `selectedEntityId: null`, `selectedEntityType: null`, `selectedEntityDetail: null`, `isLoadingEntityDetail: false`.
       - Inside `rewindToTime` (`useSimStore.ts:384-390`), clear stale inspector state: `selectedEntityId: null`, `selectedEntityType: null`, `selectedEntityDetail: null`, `isLoadingEntityDetail: false`.
    2. Update `warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts`:
       - Add a test verifying that when `selectedEntityId`, `selectedEntityType`, and `selectedEntityDetail` are populated prior to calling `loadProfile` or `rewindToTime`, both actions clear `selectedEntityId` (`null`), `selectedEntityType` (`null`), `selectedEntityDetail` (`null`), and `isLoadingEntityDetail` (`false`).

    AVOID: Clearing `selectedEntityId` inside `onSnapshot` or `scrubToTime`, because `EntityInspector` is intentionally kept open across live ticks and replay scrubbing on the same profile/state.
    USE: Resetting selection only on state-replacing boundaries (`loadProfile`, `rewindToTime`, and `reset`).
  </action>
  <verify>
    ./warehouse_sim/frontend/node_modules/.bin/tsc -p warehouse_sim/frontend/tsconfig.json --noEmit && npm --prefix warehouse_sim/frontend test -- src/store/__tests__/useSimStore.test.ts
  </verify>
  <done>
    `loadProfile` and `rewindToTime` clear stale `EntityInspector` selection and all `useSimStore.test.ts` tests pass.
  </done>
</task>

<task type="auto">
  <name>Expand App integration tests for ZoneCard navigation, Zones 3–5 inspection, and TransitCorridor LU clicks</name>
  <files>
    warehouse_sim/frontend/src/__tests__/App.test.tsx
  </files>
  <action>
    Expand `warehouse_sim/frontend/src/__tests__/App.test.tsx` (preserving all existing 18 tests intact):
    1. Add an integration test verifying overview `ZoneCard` navigation from `/`:
       - Render `App` at `['/']` with `fetchZoneDetailSpy` wired on `useSimStore`.
       - Click `zone-card-picking-reserve` (`ZoneCard.tsx:831`) -> verify navigation renders `zone-detail-picking-reserve` (`ZoneDetailPage`) and calls `fetchZoneDetailSpy('ZONE_3_SCP_RESERVE', undefined)`.
       - Click `← Back to Overview` link, then click `zone-card-picking` -> verify `zone-detail-picking` renders and calls `fetchZoneDetailSpy('ZONE_4_PICKING', undefined)`.
    2. Add parameterized or focused integration tests for `EntityInspector` drill-down across the remaining 3 zone routes:
       - `/zones/picking-reserve`: populate `zoneDetail` with `ZONE_3_SCP_RESERVE` stationary tray (`lu-tray-301`), click `lu-barcode-lu-tray-301` -> verify `selectEntitySpy('lu-tray-301', 'LU')` and `entity-inspector-slot` expands to `w-96`.
       - `/zones/picking`: populate `zoneDetail` with `ZONE_4_PICKING` picking station (`st-ps-robot-01` / `PS-ROBOT-01`), click `station-link-PS-ROBOT-01` -> verify `selectEntitySpy('st-ps-robot-01', 'STATION')` and `EntityInspector` renders `PS-ROBOT-01`.
       - `/zones/shipping-buffer`: populate `zoneDetail` with `ZONE_5_SHIPPING_BUFFER` outbound pallet (`lu-out-501`), click `lu-barcode-lu-out-501` -> verify `selectEntitySpy('lu-out-501', 'LU')` and `EntityInspector` opens (`w-96`).
    3. Add an integration test verifying in-transit LU selection from `TransitCorridor` inside `/` Overview:
       - Set `snapshot.corridors.CORRIDOR_B` with an active `InTransitLU` (`lu_id: 'lu-transit-b1'`, `lane_index: 0`, `loading_aid_type: 'TRAY'`, `progress: 0.5`) and `lane_count: 3`.
       - Render `App` at `['/']`, click `tray-token-lu-transit-b1` -> verify `selectEntitySpy('lu-transit-b1', 'LU')` and `EntityInspector` opens (`w-96`).

    AVOID: Mutating shared `mockSnapshot` in place across tests or omitting `cleanup()` / restoring `selectEntity` in `finally`, which would leak state into subsequent `App.test.tsx` cases.
    USE: Cloned snapshot objects and `try { ... } finally { cleanup(); useSimStore.setState({ selectEntity: originalSelectEntity }); }` matching existing `App.test.tsx:348-619`.
  </action>
  <verify>
    npm --prefix warehouse_sim/frontend test -- src/__tests__/App.test.tsx
  </verify>
  <done>
    All tests in `App.test.tsx` pass, covering overview `ZoneCard` routing, entity inspection across all 5 zone detail routes, `/orders` inspection, and `TransitCorridor` LU inspection.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `EntityInspector.tsx` displays backend `rpo_number`/`pio_number` lineage and `lane_index`, with unit tests for `TPO`, `RPO`, `PIO`, `ZONE`, and backend `STATION`.
- [ ] `useSimStore.ts` clears stale entity selection on `loadProfile` and `rewindToTime` with unit test coverage.
- [ ] `App.test.tsx` covers overview `ZoneCard` navigation, `/zones/picking-reserve`, `/zones/picking`, `/zones/shipping-buffer` entity inspection, and `TransitCorridor` LU clicks.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] Zero TypeScript errors (`tsc --noEmit`) and all updated Vitest suites pass
