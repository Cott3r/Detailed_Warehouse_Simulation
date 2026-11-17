---
phase: 4
plan: 02
wave: 2
depends_on:
  - "01"
files_modified:
  - warehouse_sim/frontend/src/components/zone-detail/ZoneDetailShared.tsx
  - warehouse_sim/frontend/src/components/zone-detail/ZoneSpecificViews.tsx
  - warehouse_sim/frontend/src/components/zone-detail/__tests__/ZoneDetailViews.test.tsx
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "All 5 dedicated zone detail views (High Bay Reserve, Repacking Stations, Picking Reserve, Picking Stations, Shipping Buffer) render complete individual SKU, Pallet, Tray, Worker, Robot, Station, and Corridor Queue details from ZoneDetailResponse."
    - "All interactive tokens and rows (Pallets, Trays, Stations, RPOs, PIOs, and Queued TPOs) invoke onSelectEntity with the correct EntityType for EntityInspector drill-down."
    - "Known backend edge cases are handled safely: StationaryLUSummary.current_load_volume_m3=0.0 is not shown as a 0% bar, Zone 2/4 replay busyness derives from station.status !== 'IDLE', Zone 3 reads metrics.sku_tray_counts and guards max_trays===0, Zone 4 guards active_order_id!=null, and Zone 5 handles completed_orders_count===0 cleanly."
  artifacts:
    - "warehouse_sim/frontend/src/components/zone-detail/ZoneDetailShared.tsx"
    - "warehouse_sim/frontend/src/components/zone-detail/ZoneSpecificViews.tsx"
    - "warehouse_sim/frontend/src/components/zone-detail/__tests__/ZoneDetailViews.test.tsx"
  key_links:
    - "ZoneDetailShared -> ZoneCard exports (getSkuDotColor, formatCountdown, OperatorBadge, StatusPill, PalletMiniToken, TrayMiniToken)"
    - "ZoneSpecificViews -> ZoneDetailShared (ZoneMetricTile, ZoneQueuePanel, ZoneLUExplorer, ZoneStationGrid)"
    - "Interactive entities -> onSelectEntity(id, type) -> EntityInspector"
---

# Plan 4.02: Shared Zone Detail Modules & Specialized Zone 1–5 Views

## Objective
Build the modular Zone Detail UI components (`ZoneDetailShared.tsx` and `ZoneSpecificViews.tsx`) implementing complete, uncapped inspection views for all 5 warehouse zones (High Bay Reserve, Repacking Stations, Picking Reserve, Picking Stations, and Shipping Buffer) with shared SKU/Pallet/Tray/Station/Queue panels, `EntityInspector` click-to-inspect integration, and full edge-case coverage verified by component tests.

## Context
Load these files for context:
- [.gsd/SPEC.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/SPEC.md)
- [.gsd/ROADMAP.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/ROADMAP.md)
- [.gsd/phases/4/RESEARCH.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/phases/4/RESEARCH.md)
- [warehouse_sim/frontend/src/types/warehouse.ts](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/frontend/src/types/warehouse.ts)
- [warehouse_sim/frontend/src/components/ZoneCard.tsx](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/frontend/src/components/ZoneCard.tsx)
- [warehouse_sim/src/services/sim_service.py](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/src/services/sim_service.py) (lines 1082–1405)

## Tasks

<task type="auto">
  <name>Build shared Zone Detail modules (ZoneMetricTile, ZoneQueuePanel, ZoneLUExplorer, ZoneStationGrid)</name>
  <files>
    warehouse_sim/frontend/src/components/zone-detail/ZoneDetailShared.tsx
  </files>
  <action>
    Create `warehouse_sim/frontend/src/components/zone-detail/ZoneDetailShared.tsx` reusing the dark industrial theme (`bg-slate-900`, `border-slate-800`, monospace metrics) and shared exports from `../ZoneCard` (`getSkuDotColor`, `formatCountdown`, `OperatorBadge`, `StatusPill`, `PalletMiniToken`, `TrayMiniToken`):
    1. Export `inferOrderEntityType(orderNumber: string): 'RPO' | 'PIO'`: returns `'RPO'` when `orderNumber.toUpperCase().startsWith('RPO')`, otherwise `'PIO'`.
    2. Export `ZoneMetricTile`: concise KPI stat card (`label`, `value`, `subtext?`, `accentClass?`, `icon?`).
    3. Export `ZoneQueuePanel`: renders `inbound_queues` and/or `outbound_queues` (`ZoneQueueSummary[]`):
       - Displays `corridor_id`, `direction`, `active_transit_count` (`In Transit`), `queued_count` (`Queued`), and `flow_rate_lus_per_min.toFixed(1)` (`LUs/min`).
       - Lists `queued_lus` (`QueuedLU[]`) with clickable `tpo_number` -> `onSelectEntity(qlu.tpo_id, 'TPO')`, `loading_aid_type` badge, SKU dot + `item_number`, `quantity_cases` cases, `priority`, `release_time`, and clickable `related_order_number` -> `onSelectEntity(qlu.related_order_number, inferOrderEntityType(qlu.related_order_number))`.
       - When `queued_count > 0 && queued_lus.length === 0`, renders a clear `"Queued items aggregated in high-speed mode"` indicator.
    4. Export `ZoneLUExplorer`: displays uncapped `stationary_lus: StationaryLUSummary[]` (both Pallets and Trays):
       - Props: `title`, `lus`, `mode: 'PALLET' | 'TRAY' | 'MIXED'`, `skuFilter?: string | null`, `onClearSkuFilter?: () => void`, `onSelectEntity: (id: string, type: EntityType) => void`, `emptyMessage?: string`.
       - Includes search input (matches `lu_barcode`, `item_number`, `allocated_order_number`, `pkv_code`), type filter chips (`ALL`, `FULL`, `PARTIAL`, `INHOMOGENEOUS` for pallets; `ALL`, `ROBOT_OK`, `MANUAL_ONLY` or `PALLET`/`TRAY` for mixed), and active SKU filter chip when `skuFilter` is set.
       - Paginates client-side (`50` per page with Previous/Next and `"Show All"` toggle) so large inventories (hundreds of pallets/trays) stay fast in DOM while keeping the full uncapped dataset searchable.
       - Renders `<PalletMiniToken>` or `<TrayMiniToken>` on each item, clickable `lu_barcode` (`onSelectEntity(lu.lu_id, 'LU')`), SKU dot + `item_number`, `pkv_code`, `quantity_cases` cases, `quantity_layers` layers (for pallets), `is_robot_compatible` badge (`Robot OK` / `Manual`), `is_homogeneous === false` (`Mixed`), `enter_sim_time`, and clickable `allocated_order_number` (`onSelectEntity(lu.allocated_order_number, inferOrderEntityType(lu.allocated_order_number))`).
    5. Export `ZoneStationGrid`: renders `ZoneStationDetail[]` (for Zone 2 Repacking and Zone 4 Picking):
       - Filter pills (`ALL`, `ROBOT`, `WORKER`, `ACTIVE`) where active status uses `st.status !== 'IDLE'` (NOT `st.is_busy`).
       - Each card (`data-testid={`detail-station-${st.station_code}`}`) shows:
         - Clickable `station_code` -> `onSelectEntity(st.station_id, 'STATION')`
         - `<OperatorBadge operatorType={st.operator_type} />` and `<StatusPill status={st.status} />`
         - `processing_time_per_unit_s` (`{s}s/unit`) when present
         - Active Order block guarded by `st.active_order_id != null`: clickable order number (`onSelectEntity(st.active_order_id, st.order_type ?? (st.station_type === 'REPACKING' ? 'RPO' : 'PIO'))`), Zone 2 `order_details` (`layers_completed / layers_to_repack` layers, `cases_yielded / cases_to_yield` cases) or Zone 4 `order_details` (`customer_number`, `cases_picked / cases_required` cases), plus clickable LU (`st.current_lu_id` -> `onSelectEntity(st.current_lu_id, 'LU')`) and progress bar (`st.progress_completed / st.progress_total`, `{st.progress_pct.toFixed(0)}%`). When `st.active_order_id == null`, displays an idle message instead of a `0/1` progress bar.
         - Zone 4 staging countdown (`formatCountdown(st.staging_countdown_s)`) with amber/crimson urgency styling when `<= 60s` or `< 0`.

    AVOID: Rendering a cubature/volume percentage bar from `StationaryLUSummary.current_load_volume_m3` (which `sim_service.py` hardcodes to `0.0`), and avoid relying on `ZoneStationDetail.is_busy` for replay visual state (it reflects live DB rather than historical snapshot `status`).
    USE: Case/layer quantities and `EntityInspector` drill-down for LU cubature, and `station.status !== 'IDLE'` for active station detection.
  </action>
  <verify>
    ./warehouse_sim/frontend/node_modules/.bin/tsc -p warehouse_sim/frontend/tsconfig.json --noEmit
  </verify>
  <done>
    `ZoneDetailShared.tsx` compiles cleanly under strict TypeScript and exports `ZoneMetricTile`, `ZoneQueuePanel`, `ZoneLUExplorer`, `ZoneStationGrid`, and `inferOrderEntityType`.
  </done>
</task>

<task type="auto">
  <name>Implement all 5 specialized Zone Detail views (ZoneSpecificViews.tsx)</name>
  <files>
    warehouse_sim/frontend/src/components/zone-detail/ZoneSpecificViews.tsx
  </files>
  <action>
    Create `warehouse_sim/frontend/src/components/zone-detail/ZoneSpecificViews.tsx` consuming `ZoneDetailShared.tsx` and `ZoneCard.tsx` helpers:
    1. **`HighBayDetailView`** (`ZONE_1_HIGH_BAY`):
       - KPI strip: `Total Pallets`, `Full Pallets`, `Partial Pallets`, `Total Cases` (from `detail.metrics` / `detail.stationary_lus` fallback).
       - Interactive **SKU Breakdown Table** (`detail.sku_breakdown`): displays SKU dot (`getSkuDotColor`), `item_number`, `item_name`, `abc_class` badge, `pallet_count`, `full_pallet_count`, `partial_pallet_count`, `total_cases`. Clicking a row toggles `selectedSku` to filter the Pallet Explorer below (clicking again clears).
       - **Pallet Inventory** (`ZoneLUExplorer` with `mode="PALLET"` and `skuFilter={selectedSku}`).
       - **Corridor Queues & Transit** (`ZoneQueuePanel` for `inbound_queues` [Corridor A Return] and `outbound_queues` [Corridor A Forward]).
    2. **`RepackingDetailView`** (`ZONE_2_REPACKING`):
       - Station Fleet KPIs: `Total Stations`, `Active` (`stations.filter(s => s.status !== 'IDLE').length`), `Idle` (`stations.filter(s => s.status === 'IDLE').length`), `Robots / Workers` (`metrics.robot_stations` / `metrics.worker_stations` with `stations` fallback).
       - **Repacking Stations** (`ZoneStationGrid`) showing individual Robot & Worker stations, active RPOs, source pallets, layer progress, and processing speeds.
       - **At-Station LUs** (`ZoneLUExplorer` with `mode="MIXED"` for source pallets & staging trays at stations).
       - **Corridor Queues & Transit** (`inbound_queues` [Corridor A Forward] and `outbound_queues` [Corridor B, Corridor A Return]).
    3. **`PickingReserveDetailView`** (`ZONE_3_SCP_RESERVE`):
       - Reserve Health & Capacity Panel: `health_level` badge (`EMERALD` / `AMBER` / `CRIMSON`), Tray Capacity (`current_trays`, `inbound_reserved_trays`, `max_trays` with `max_trays > 0` division guard, `utilization_pct` bar), Hours of Supply (`hours_of_supply` vs `target_hours_of_supply`).
       - **SKU Tray Distribution Table** parsed from `(detail.metrics.sku_tray_counts as Record<string, number>) ?? {}` sorted descending by tray count, with `getSkuDotColor`, tray count, share %, and click-to-filter `selectedSku` wired to the Tray Explorer below.
       - **Individual Trays** (`ZoneLUExplorer` with `mode="TRAY"` and `skuFilter={selectedSku}`).
       - **Corridor Queues & Transit** (`inbound_queues` [Corridor B] and `outbound_queues` [Corridor C]).
    4. **`PickingDetailView`** (`ZONE_4_PICKING`):
       - Station Fleet KPIs: `Total Stations`, `Active` / `Idle` (derived from `stations.status !== 'IDLE'`), `Robots / Workers`, and `Earliest Staging Due` (`formatCountdown(minCountdown)` across active stations).
       - **Picking Stations** (`ZoneStationGrid`) showing individual Robot & Worker stations, active PIOs, `customer_number`, case progress, and staging countdowns.
       - **At-Station LUs** (`ZoneLUExplorer` with `mode="MIXED"`).
       - **Corridor Queues & Transit** (`inbound_queues` [Corridor C] and `outbound_queues` [Corridor D]).
    5. **`ShippingBufferDetailView`** (`ZONE_5_SHIPPING_BUFFER`):
       - Shipping & SLA KPIs: `Completed Pallets`, `Total Cases Shipped`, `On-Time SLA %` paired explicitly with `on_time_count / completed_orders_count` & `late_count` — when `completed_orders_count === 0`, display `"0 / 0 orders (No orders shipped yet)"` alongside the SLA card so default `100.0%` is not misread.
       - **Completed Outbound Pallets** (`ZoneLUExplorer` with `mode="PALLET"`, clickable pallet `'LU'` and `allocated_order_number` `'PIO'`).
       - **Inbound Corridor Queue** (`inbound_queues` [Corridor D]).
    6. Export **`ZoneSpecificViewRouter`** switching cleanly on `detail.zone_id` (`ZONE_1_HIGH_BAY` .. `ZONE_5_SHIPPING_BUFFER`).

    AVOID: Reading `detail.sku_breakdown` for Zone 3 (`ZONE_3_SCP_RESERVE`), because `sim_service.py` intentionally leaves `sku_breakdown` empty for Zone 3 and provides SKU tray counts in `detail.metrics.sku_tray_counts`.
    USE: `detail.metrics.sku_tray_counts` for Zone 3 and `detail.sku_breakdown` for Zone 1.
  </action>
  <verify>
    ./warehouse_sim/frontend/node_modules/.bin/tsc -p warehouse_sim/frontend/tsconfig.json --noEmit
  </verify>
  <done>
    All 5 Zone Detail view components and `ZoneSpecificViewRouter` compile cleanly with 0 TypeScript errors.
  </done>
</task>

<task type="auto">
  <name>Add comprehensive component tests for all 5 Zone Detail views and shared panels</name>
  <files>
    warehouse_sim/frontend/src/components/zone-detail/__tests__/ZoneDetailViews.test.tsx
  </files>
  <action>
    Create `warehouse_sim/frontend/src/components/zone-detail/__tests__/ZoneDetailViews.test.tsx` testing all 5 zones and edge cases using `@testing-library/react`:
    1. **Zone 1 (`ZONE_1_HIGH_BAY`)**:
       - Renders KPIs, `sku_breakdown` rows with ABC badges, and individual Pallets (`pallet-token-*`).
       - Clicking a SKU row filters the Pallet Explorer to that SKU and clearing restores all pallets.
       - Clicking a pallet calls `onSelectEntity(lu_id, 'LU')`; clicking an allocated order calls `onSelectEntity('PIO-...', 'PIO')`; verifies no `0%` volume bar is rendered.
    2. **Zone 2 (`ZONE_2_REPACKING`)**:
       - Renders Robot and Worker stations (`operator-badge-robot`, `operator-badge-worker`), active RPO layer details, and At-Station LUs.
       - Verifies replay busyness uses `station.status !== 'IDLE'` even when `is_busy: false`.
       - Clicking station, RPO order, and LU invokes `onSelectEntity` with `'STATION'`, `'RPO'`, `'LU'`.
    3. **Zone 3 (`ZONE_3_SCP_RESERVE`)**:
       - Renders `EMERALD`/`AMBER`/`CRIMSON` health badge, capacity (`current_trays`, `inbound_reserved_trays`, `max_trays`), SKU counts from `metrics.sku_tray_counts`, and individual Trays (`tray-token-*`).
       - Clicking a SKU row filters Trays; handles `max_trays: 0` without `NaN`; clicking a tray calls `onSelectEntity(lu_id, 'LU')`.
    4. **Zone 4 (`ZONE_4_PICKING`)**:
       - Renders Picking stations, PIO `customer_number`, negative overdue staging countdown (`-01:05`), hides active progress bar when `active_order_id` is null, and triggers `onSelectEntity` for `'STATION'`, `'PIO'`, `'LU'`.
    5. **Zone 5 (`ZONE_5_SHIPPING_BUFFER`)**:
       - Renders completed pallets, shipped cases, clickable outbound pallets + PIO order links, and verifies the `completed_orders_count === 0` case renders `"0 / 0"` explicitly.
    6. **Queue Panel (`ZoneQueuePanel`)**:
       - Renders inbound/outbound corridor queues, triggers `onSelectEntity(qlu.tpo_id, 'TPO')` and `onSelectEntity(qlu.related_order_number, 'RPO'|'PIO')`, and shows the high-speed fallback text when `queued_count > 0 && queued_lus.length === 0`.

    AVOID: Duplicating fixture builders verbosely per test; create a clean `makeZoneDetail` factory with typed overrides.
    USE: Deterministic `data-testid` queries and `vi.fn()` assertions for `onSelectEntity`.
  </action>
  <verify>
    ./warehouse_sim/frontend/node_modules/.bin/tsc -p warehouse_sim/frontend/tsconfig.json --noEmit && npm --prefix warehouse_sim/frontend test -- src/components/zone-detail/__tests__/ZoneDetailViews.test.tsx
  </verify>
  <done>
    All Zone 1–5 component tests in `ZoneDetailViews.test.tsx` pass with 0 TypeScript or Vitest errors.
  </done>
</task>

</tasks>

## Must-Haves
After all tasks complete, verify:
- [ ] All 5 dedicated zone views display uncapped individual SKUs, Pallets, Trays, Workers, Robots, Stations, and Corridor Queues.
- [ ] `EntityInspector` selection callbacks fire with exact `EntityType` (`LU`, `STATION`, `RPO`, `PIO`, `TPO`) across all zones.
- [ ] All documented backend/replay edge cases (Zone 1 `0.0` volume, Zone 2/4 `status` vs `is_busy`, Zone 3 `sku_tray_counts` & `max_trays === 0`, Zone 5 `0 / 0` orders, `QueuedLU.tpo_id`) are handled and tested.

## Success Criteria
- [ ] All 3 tasks verified passing
- [ ] `tsc --noEmit` and `ZoneDetailViews.test.tsx` pass cleanly
