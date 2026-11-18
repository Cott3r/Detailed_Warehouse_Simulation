---
phase: 3
plan: 01
wave: 1
depends_on: []
files_modified:
  - warehouse_sim/frontend/package.json
  - warehouse_sim/frontend/package-lock.json
  - warehouse_sim/frontend/src/types/warehouse.ts
  - warehouse_sim/frontend/src/services/api.ts
  - warehouse_sim/frontend/src/store/useSimStore.ts
  - warehouse_sim/frontend/src/types/__tests__/warehouse.test.ts
  - warehouse_sim/frontend/src/services/__tests__/api.test.ts
  - warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "react-router-dom@^6 is installed in warehouse_sim/frontend/package.json for React 18.3 and Vitest 1.4 compatibility."
    - "warehouse.ts mirrors Phase 2 backend schemas: InTransitLU.lane_index, QueuedLU, CorridorTelemetry.{lane_count, queued_count, queued_lus}, ZoneDetailResponse, and OrderTimelineResponse without breaking existing snapshot fixtures."
    - "api.ts exposes getZoneDetail and getOrderTimeline targeting GET /api/simulation/{profile_id}/zones/{zone_id} and GET /api/simulation/{profile_id}/orders/timeline."
    - "useSimStore.ts provides zoneDetail and orderTimeline state plus fetchZoneDetail and fetchOrderTimeline actions, resetting stale detail/timeline state on loadProfile and reset."
  artifacts:
    - "warehouse_sim/frontend/package.json"
    - "warehouse_sim/frontend/src/types/warehouse.ts"
    - "warehouse_sim/frontend/src/services/api.ts"
    - "warehouse_sim/frontend/src/store/useSimStore.ts"
    - "warehouse_sim/frontend/src/types/__tests__/warehouse.test.ts"
    - "warehouse_sim/frontend/src/services/__tests__/api.test.ts"
    - "warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts"
---

# Plan 3.01: Dependencies, TypeScript Contracts, API Client & Store Sync

## Objective
Install `react-router-dom@^6` and synchronize the frontend TypeScript contracts (`warehouse.ts`), REST API client (`api.ts`), and Zustand simulation store (`useSimStore.ts`) with the Phase 2 backend schemas and endpoints (`CorridorTelemetry` lane/queue fields, `InTransitLU.lane_index`, Zone Detail API, and Order Timeline API), verified with unit tests.

## Context
Load these files for context:
- [.gsd/SPEC.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/SPEC.md)
- [.gsd/ROADMAP.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/ROADMAP.md)
- [.gsd/phases/3/RESEARCH.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/phases/3/RESEARCH.md)
- [warehouse_sim/backend/schemas.py](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/backend/schemas.py)
- [warehouse_sim/backend/routes.py](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/backend/routes.py)
- [warehouse_sim/src/simulation/recorder.py](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/src/simulation/recorder.py)
- [warehouse_sim/frontend/package.json](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/frontend/package.json)
- [warehouse_sim/frontend/src/types/warehouse.ts](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/frontend/src/types/warehouse.ts)
- [warehouse_sim/frontend/src/services/api.ts](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/frontend/src/services/api.ts)
- [warehouse_sim/frontend/src/store/useSimStore.ts](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/frontend/src/store/useSimStore.ts)

## Tasks

<task type="auto">
  <name>Install react-router-dom@^6 and sync src/types/warehouse.ts with Phase 2 backend schemas</name>
  <files>
    warehouse_sim/frontend/package.json
    warehouse_sim/frontend/package-lock.json
    warehouse_sim/frontend/src/types/warehouse.ts
  </files>
  <action>
    1. Install `react-router-dom@^6` in `warehouse_sim/frontend/`:
       Run `npm --prefix warehouse_sim/frontend install react-router-dom@^6`.
       AVOID: Installing `react-router-dom@7` because React 18.3 + Vitest 1.4 compatibility is verified for v6 (`react-router-dom@^6`).
    2. In `warehouse_sim/frontend/src/types/warehouse.ts`:
       - Add routing/zone union types for consistent Phase 3/4 usage:
         - `export type CanonicalZoneId = 'ZONE_1_HIGH_BAY' | 'ZONE_2_REPACKING' | 'ZONE_3_SCP_RESERVE' | 'ZONE_4_PICKING' | 'ZONE_5_SHIPPING_BUFFER';`
         - `export type ZoneSlug = 'high-bay' | 'repacking' | 'picking-reserve' | 'picking' | 'shipping-buffer';`
       - Add `OrderStatus` matching `warehouse_sim/src/models.py`:
         `'PLANNED' | 'RELEASED' | 'WAITING_FOR_TRANSPORT' | 'IN_PROGRESS' | 'COMPLETED' | 'BLOCKED' | 'CANCELLED'`
       - Update `InTransitLU` to add optional `lane_index?: number | null;` (0-indexed corridor lane index from `recorder.py`).
       - Add `QueuedLU` matching `recorder.py`:
         `tpo_id: string`, `tpo_number: string`, `related_order_number?: string | null`, `loading_aid_type: LoadingAidType`, `item_number: string`, `quantity_cases: number`, `source_zone: string`, `target_zone: string`, `priority: number`, `release_time: number`.
       - Update `CorridorTelemetry` to add optional fields:
         `lane_count?: number | null`, `queued_count?: number`, `queued_lus?: QueuedLU[]`.
         AVOID: Making `lane_index`, `lane_count`, `queued_count`, or `queued_lus` required, because backend defaults (`None`, `0`, `[]`) and existing mock `WarehouseSnapshotPayload` test fixtures omit them.
       - Add Zone Detail types mirroring `backend/schemas.py`:
         - `ZoneStationDetail` (`station_id`, `station_code`, `station_type`, `operator_type`, `status`, `is_busy`, `active_order_id?`, `active_order_number?`, `order_type?: 'RPO' | 'PIO' | null`, `current_lu_id?`, `current_lu_barcode?`, `progress_completed`, `progress_total`, `progress_pct`, `processing_time_per_unit_s?`, `staging_countdown_s?`, `order_details?: Record<string, unknown> | null`)
         - `ZoneQueueSummary` (`corridor_id`, `direction`, `queued_count`, `active_transit_count`, `flow_rate_lus_per_min`, `queued_lus: QueuedLU[]`)
         - `ZoneDetailResponse` (`profile_id`, `state_id`, `sim_time`, `sim_time_formatted`, `zone_id`, `zone_name`, `metrics: Record<string, unknown>`, `sku_breakdown: SKUBreakdownItem[]`, `stationary_lus: StationaryLUSummary[]`, `total_lus_count`, `stations: ZoneStationDetail[]`, `inbound_queues: ZoneQueueSummary[]`, `outbound_queues: ZoneQueueSummary[]`, `extra: Record<string, unknown>`)
       - Add Order Timeline types mirroring `backend/schemas.py`:
         - `OrderLifecycleStage = 'PLANNED' | 'REPACKING' | 'PICKING' | 'SHIPPING' | 'SHIPPED' | 'BLOCKED'`
         - `OrderStageStatus = 'PENDING' | 'ACTIVE' | 'COMPLETED' | 'BLOCKED'`
         - `OrderTimelineStage` (`stage`, `status`, `start_sim_time?`, `end_sim_time?`, `duration_s?`)
         - `OrderTimelineItem` (`pio_id`, `pio_number`, `status: OrderStatus`, `lifecycle_stage`, `total_cases_required`, `total_cases_picked`, `sku_count`, `target_station_code?`, `created_sim_time`, `planned_start_time`, `planned_finish_time`, `latest_finish_time`, `actual_start_time?`, `actual_finish_time?`, `repacking_start_time?`, `repacking_end_time?`, `picking_start_time?`, `picking_end_time?`, `shipped_sim_time?`, `is_on_time?`, `linked_rpo_count`, `stages: OrderTimelineStage[]`)
         - `OrderTimelineResponse` (`profile_id`, `state_id`, `current_sim_time`, `total_orders`, `filtered_orders_count`, `counts_by_stage: Record<string, number>`, `orders: OrderTimelineItem[]`)
  </action>
  <verify>
    npm --prefix warehouse_sim/frontend exec tsc -- --noEmit
  </verify>
  <done>
    `react-router-dom@^6` is installed in `package.json`, `warehouse.ts` includes all Phase 2 corridor lane/queue, zone detail, and order timeline types, and `tsc --noEmit` exits 0.
  </done>
</task>

<task type="auto">
  <name>Add getZoneDetail and getOrderTimeline to api.ts and wire Zustand store state/actions</name>
  <files>
    warehouse_sim/frontend/src/services/api.ts
    warehouse_sim/frontend/src/store/useSimStore.ts
  </files>
  <action>
    1. In `warehouse_sim/frontend/src/services/api.ts`:
       - Import `ZoneDetailResponse` and `OrderTimelineResponse` from `../types/warehouse`.
       - Add `getZoneDetail(profileId: string, zoneId: string, options?: { simTime?: number; stateId?: string }): Promise<ZoneDetailResponse>`:
         - Construct `URLSearchParams` adding `sim_time` when `options?.simTime !== undefined && options?.simTime !== null` and `state_id` when `options?.stateId` is truthy.
         - Call `request<ZoneDetailResponse>(`/simulation/${encodeURIComponent(profileId)}/zones/${encodeURIComponent(zoneId)}${query}`)`.
       - Add `getOrderTimeline(profileId: string, options?: { stateId?: string; status?: string; stage?: string; limit?: number; offset?: number }): Promise<OrderTimelineResponse>`:
         - Construct `URLSearchParams` adding `state_id`, `status`, `stage` when truthy, and `limit` / `offset` when `!== undefined && !== null`.
         - Call `request<OrderTimelineResponse>(`/simulation/${encodeURIComponent(profileId)}/orders/timeline${query}`)`.
       - Export both functions and include them in the exported `api` object (`api.getZoneDetail`, `api.getOrderTimeline`).
    2. In `warehouse_sim/frontend/src/store/useSimStore.ts`:
       - Import `ZoneDetailResponse` and `OrderTimelineResponse` from `../types/warehouse`.
       - Add to `SimState` and `initialState`:
         - `zoneDetail: ZoneDetailResponse | null` (`null`)
         - `isLoadingZoneDetail: boolean` (`false`)
         - `orderTimeline: OrderTimelineResponse | null` (`null`)
         - `isLoadingOrderTimeline: boolean` (`false`)
       - Add to `SimActions`:
         - `fetchZoneDetail: (zoneId: string, simTime?: number) => Promise<void>`
         - `fetchOrderTimeline: (filters?: { status?: string; stage?: string; limit?: number; offset?: number }) => Promise<void>`
       - In `loadProfile`, clear stale `zoneDetail: null, isLoadingZoneDetail: false, orderTimeline: null, isLoadingOrderTimeline: false` alongside setting the new snapshot (`reset` already spreads `initialState`).
       - Implement `fetchZoneDetail(zoneId, simTime)`:
         - Early return if `!activeProfileId`.
         - Set `isLoadingZoneDetail: true, lastError: null`.
         - Call `api.getZoneDetail(activeProfileId, zoneId, { simTime, stateId: activeStateId || undefined })`.
         - Only write `zoneDetail` if `get().activeProfileId === activeProfileId`; on failure set `isLoadingZoneDetail: false` and `lastError`.
       - Implement `fetchOrderTimeline(filters)`:
         - Early return if `!activeProfileId`.
         - Set `isLoadingOrderTimeline: true, lastError: null`.
         - Call `api.getOrderTimeline(activeProfileId, { stateId: activeStateId || undefined, ...filters })`.
         - Only write `orderTimeline` if `get().activeProfileId === activeProfileId`; on failure set `isLoadingOrderTimeline: false` and `lastError`.
       - AVOID: Calling `void get().fetchZoneDetail()` inside `loadProfile` unconditionally, because overview users on `/` do not need to fetch a zone detail payload until navigating to `/zones/*`.
  </action>
  <verify>
    npm --prefix warehouse_sim/frontend exec tsc -- --noEmit
  </verify>
  <done>
    `api.ts` exposes `getZoneDetail` and `getOrderTimeline`, `useSimStore.ts` exposes `zoneDetail`, `orderTimeline`, loading flags, and fetch actions with stale-response guards and profile-switch cleanup, and `tsc --noEmit` passes.
  </done>
</task>

<task type="auto">
  <name>Add unit tests for Phase 2 type contracts, API client methods, and Zustand store actions</name>
  <files>
    warehouse_sim/frontend/src/types/__tests__/warehouse.test.ts
    warehouse_sim/frontend/src/services/__tests__/api.test.ts
    warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts
  </files>
  <action>
    1. In `warehouse_sim/frontend/src/types/__tests__/warehouse.test.ts`:
       - Add tests verifying `QueuedLU`, `InTransitLU` with `lane_index`, `CorridorTelemetry` with `lane_count`, `queued_count`, `queued_lus`, `ZoneDetailResponse` (including `ZoneStationDetail` & `ZoneQueueSummary`), and `OrderTimelineResponse` (including `OrderTimelineItem` & `OrderTimelineStage`).
    2. In `warehouse_sim/frontend/src/services/__tests__/api.test.ts`:
       - Add tests for `getZoneDetail` (plain call `/api/simulation/default_warehouse/zones/high-bay` and with `{ simTime: 120, stateId: 'state-1' }` query params + URI encoding).
       - Add tests for `getOrderTimeline` (plain call `/api/simulation/default_warehouse/orders/timeline` and with `{ stateId, status, stage, limit, offset }` query params).
    3. In `warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts`:
       - Add tests for `fetchZoneDetail` (populates `zoneDetail` & clears `isLoadingZoneDetail`, sets `lastError` on rejection, passes `activeStateId` & `simTime`).
       - Add tests for `fetchOrderTimeline` (populates `orderTimeline` & clears `isLoadingOrderTimeline`, forwards filter options, sets `lastError` on rejection).
       - Add assertion that `loadProfile` and `reset` clear previously cached `zoneDetail` and `orderTimeline`.
    4. Run the full verification suite (`tsc --noEmit && vitest run && vite build`).
  </action>
  <verify>
    npm --prefix warehouse_sim/frontend run verify
  </verify>
  <done>
    All tests in `warehouse.test.ts`, `api.test.ts`, `useSimStore.test.ts`, and the full frontend test suite + TypeScript check + Vite production build pass cleanly.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `react-router-dom@^6` is installed in `warehouse_sim/frontend/package.json`.
- [ ] `warehouse.ts` covers `InTransitLU.lane_index`, `QueuedLU`, `CorridorTelemetry.{lane_count, queued_count, queued_lus}`, `ZoneDetailResponse`, and `OrderTimelineResponse`.
- [ ] `api.ts` implements `getZoneDetail` and `getOrderTimeline` with URL encoding and query parameter serialization.
- [ ] `useSimStore.ts` implements `fetchZoneDetail`, `fetchOrderTimeline`, loading flags, and cleanup on `loadProfile`/`reset`.
- [ ] `npm --prefix warehouse_sim/frontend run verify` passes with zero errors.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in tests or build
