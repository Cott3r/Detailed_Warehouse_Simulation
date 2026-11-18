---
phase: 4
plan: 03
wave: 2
depends_on:
  - "01"
files_modified:
  - warehouse_sim/frontend/src/components/orders/OrderTimelineChart.tsx
  - warehouse_sim/frontend/src/pages/OrderTimelinePage.tsx
  - warehouse_sim/frontend/src/pages/__tests__/OrderTimelinePage.test.tsx
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "/orders renders all Picking Orders (PIO) along a continuous sim_time axis with Planned -> Repacking/Stock Prep -> Picking -> Shipping/Shipped -> Blocked stage interval bars, SLA markers, and a vertical current_sim_time playhead."
    - "Each PIO row displays only essential information (pio_number, lifecycle_stage, cases picked/required, SKU count, target_station_code, SLA status) and clicking any row or stage bar opens EntityInspector for that PIO."
    - "Interactive stage filter chips (preserving order-stage-chip-{PLANNED|REPACKING|PICKING|SHIPPED|BLOCKED} plus SHIPPING and ALL), status filter, PIO#/station search, zoom controls (1x/2x/4x), pagination load-more, and live/step/rewind/order-mutation/state-switch refresh all work without flickering loaded data."
  artifacts:
    - "warehouse_sim/frontend/src/components/orders/OrderTimelineChart.tsx"
    - "warehouse_sim/frontend/src/pages/OrderTimelinePage.tsx"
    - "warehouse_sim/frontend/src/pages/__tests__/OrderTimelinePage.test.tsx"
  key_links:
    - "OrderTimelinePage -> useSimAutoRefresh -> useSimStore.fetchOrderTimeline"
    - "OrderTimelinePage -> OrderTimelineChart -> orderTimeline.ts geometry utilities"
    - "OrderTimelineChart row/bar click -> useSimStore.selectEntity(pio_id, 'PIO') -> EntityInspector"
---

# Plan 4.03: Continuous `sim_time` Order Processing Timeline (`/orders`)

## Objective
Build the continuous `sim_time` Picking Order (PIO) processing timeline chart (`OrderTimelineChart.tsx`) and upgrade `OrderTimelinePage.tsx` on `/orders` to visualize all PIOs across their lifecycle stages (`Planned → Repacking/Stock Prep → Picking → Shipping/Shipped / Blocked`) with essential-only row info, interactive filtering/zoom, live/step/rewind/mutation/state-switch synchronization, and `EntityInspector` drill-down.

## Context
Load these files for context:
- [.gsd/SPEC.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/SPEC.md)
- [.gsd/ROADMAP.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/ROADMAP.md)
- [.gsd/phases/4/RESEARCH.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/phases/4/RESEARCH.md)
- [warehouse_sim/frontend/src/types/warehouse.ts](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/frontend/src/types/warehouse.ts)
- [warehouse_sim/frontend/src/utils/orderTimeline.ts](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/frontend/src/utils/orderTimeline.ts)
- [warehouse_sim/frontend/src/hooks/useSimAutoRefresh.ts](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/frontend/src/hooks/useSimAutoRefresh.ts)
- [warehouse_sim/frontend/src/pages/OrderTimelinePage.tsx](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/frontend/src/pages/OrderTimelinePage.tsx)
- [warehouse_sim/frontend/src/__tests__/App.test.tsx](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/frontend/src/__tests__/App.test.tsx)

## Tasks

<task type="auto">
  <name>Build continuous sim_time OrderTimelineChart component</name>
  <files>
    warehouse_sim/frontend/src/components/orders/OrderTimelineChart.tsx
  </files>
  <action>
    Create `warehouse_sim/frontend/src/components/orders/OrderTimelineChart.tsx` using `orderTimeline.ts` utilities and dark industrial styling (`bg-slate-900`, `border-slate-800`):
    1. Props:
       - `orders: OrderTimelineItem[]`
       - `currentSimTime: number`
       - `replaySimTime?: number | null`
       - `selectedOrderId?: string | null`
       - `zoom: 1 | 2 | 4`
       - `onSelectOrder: (pioId: string) => void`
    2. Compute `bounds = computeTimelineBounds(orders, currentSimTime)` and `playheadPct = timeToPercent(currentSimTime, bounds)`.
    3. Render a clean stage legend strip (`Planned`, `Repacking/Stock Prep`, `Picking`, `Shipping`, `Shipped`, `Blocked`, `SLA Deadline`, `Sim Playhead`).
    4. Render a horizontally scrollable timeline container (`overflow-x-auto`) whose inner canvas width scales with `zoom` (`style={{ width: `${zoom * 100}%`, minWidth: '100%' }}`) containing:
       - **Axis Header Row**: sticky left header (`Order / Essential Info`) + continuous `sim_time` axis track showing `bounds.ticks` positioned via `timeToPercent(tick, bounds)` formatted with `formatTimelineTime(tick)`, plus the vertical `current_sim_time` playhead badge.
       - **Vertical Playhead Overlay** (`data-testid="timeline-playhead"`): sky/cyan vertical line at `left: ${playheadPct}%` spanning the timeline tracks (plus optional dashed violet replay marker when `replaySimTime != null`).
       - **PIO Rows** (`data-testid={`order-timeline-row-${order.pio_number}`}`):
         - Sticky left info cell (`w-64 sm:w-72 shrink-0 sticky left-0 z-20`) displaying **only essential info**:
           - `order.pio_number` (font-mono bold) + `order.lifecycle_stage` badge
           - Compact progress & SLA line: `{order.total_cases_picked}/{order.total_cases_required} cases · {order.sku_count} SKUs` + `{order.target_station_code ?? 'Unassigned'}` + SLA status pill (`Late` if `is_on_time === false && lifecycle_stage !== 'BLOCKED'`, `Blocked` if `BLOCKED`, `On Time` if `is_on_time === true`)
         - Continuous stage track cell (`relative flex-1 min-h-[48px]`):
           - Vertical gridlines matching `bounds.ticks`.
           - Subtle SLA deadline tick (`data-testid={`order-sla-marker-${order.pio_number}`}`) at `timeToPercent(order.latest_finish_time, bounds)`.
           - Stage bars (`data-testid={`order-stage-bar-${order.pio_number}-${stage.stage}`}`) for each stage where `computeStageSegmentStyle(stage, bounds, currentSimTime).visible` is true (`PENDING` stages with `null` timestamps are omitted; missing `REPACKING` when `linked_rpo_count === 0` renders cleanly without gaps or errors; zero-duration spans enforce `minWidth: `${seg.minWidthPx}px``).
           - Accessible `title` tooltip on each stage bar showing `${meta.label} (${stage.status}): ${formatTimelineTime(seg.startSimTime)} → ${formatTimelineTime(seg.endSimTime)} (${formatDuration(stage.duration_s)})`.
           - Clicking row or any stage bar calls `onSelectOrder(order.pio_id)`.
    5. Render a clean empty state when `orders.length === 0` (`No orders match the current filters`).

    AVOID: Adding bulky per-line SKU tables, RPO UUID lists, or TPO breakdowns inside timeline rows — keep rows strictly minimal and delegate deep inspection to `EntityInspector`.
    USE: Sticky left essential-info column + continuous `sim_time` interval bars + click-to-inspect `PIO`.
  </action>
  <verify>
    ./warehouse_sim/frontend/node_modules/.bin/tsc -p warehouse_sim/frontend/tsconfig.json --noEmit
  </verify>
  <done>
    `OrderTimelineChart.tsx` compiles cleanly under strict TypeScript and exports `OrderTimelineChart`.
  </done>
</task>

<task type="auto">
  <name>Upgrade OrderTimelinePage.tsx with full continuous timeline, filters, zoom & live sync</name>
  <files>
    warehouse_sim/frontend/src/pages/OrderTimelinePage.tsx
  </files>
  <action>
    Upgrade `warehouse_sim/frontend/src/pages/OrderTimelinePage.tsx` replacing the Phase 3 placeholder notice:
    1. Preserve required Phase 3 `data-testid` attributes and elements used by `App.test.tsx`:
       - `data-testid="order-timeline-page"` on the root container
       - `← Back to Overview` link to `/`
       - `<h1>Order Processing Timeline</h1>`
       - `Total Orders` (`orderTimeline?.total_orders ?? 0`) and `Sim Time` (`snapshot?.sim_time_formatted ?? '00:00:00'`) badges
       - `data-testid="order-stage-chip-PLANNED"`, `order-stage-chip-REPACKING`, `order-stage-chip-PICKING`, `order-stage-chip-SHIPPED`, `order-stage-chip-BLOCKED` — AND also add `SHIPPING` (`order-stage-chip-SHIPPING`) + an `All` filter reset button (`order-stage-chip-ALL`). Make stage chips interactive buttons that toggle `stageFilter` while displaying `counts_by_stage[key] ?? 0`.
    2. Add toolbar controls:
       - Search box (`aria-label="Search orders"`) filtering client-side by `pio_number` / `target_station_code` via `filterOrdersForDisplay`.
       - Order status `<select>` (`ALL`, `PLANNED`, `RELEASED`, `IN_PROGRESS`, `COMPLETED`, `BLOCKED`).
       - Zoom selector (`1x`, `2x`, `4x`).
       - Manual `Refresh` button + subtle inline spinner (`isLoadingOrderTimeline && orderTimeline !== null`), while showing initial skeleton only when `isLoadingOrderTimeline && !orderTimeline`.
       - When `mode === 'REPLAY'`, show an informational pill noting that order lifecycle tracks active simulation time (`orderTimeline?.current_sim_time`).
    3. Connect `useSimAutoRefresh` (reading `dataRevision = useSimStore((s) => s.dataRevision ?? 0)`):
       - `enabled: Boolean(activeProfileId)`
       - `scopeKey: `${activeProfileId ?? ''}|${activeStateId ?? ''}|${stageFilter}|${statusFilter}|${limit}``
       - `simTime: snapshot?.sim_time`
       - `runStatus: snapshot?.run_status`
       - `mode: snapshot?.mode`
       - `dataRevision`
       - `onRefresh`: when `stageFilter === 'ALL' && statusFilter === 'ALL' && limit === 500`, invoke `fetchOrderTimeline()` with no arguments (preserving `App.test.tsx:297`); otherwise pass `{ stage: stageFilter !== 'ALL' ? stageFilter : undefined, status: statusFilter !== 'ALL' ? statusFilter : undefined, limit }`.
    4. Render `<OrderTimelineChart>` with `orders={displayedOrders}`, `currentSimTime={orderTimeline?.current_sim_time ?? snapshot?.sim_time ?? 0}`, `replaySimTime={mode === 'REPLAY' ? replaySimTime : null}`, `selectedOrderId={selectedEntityType === 'PIO' ? selectedEntityId : null}`, `zoom={zoom}`, and `onSelectOrder={(pioId) => void selectEntity(pioId, 'PIO')}`.
    5. When `orderTimeline && orderTimeline.filtered_orders_count > orderTimeline.orders.length`, render a pagination footer showing `"Showing {orderTimeline.orders.length} of {orderTimeline.filtered_orders_count} orders"` and a `"Load More (+500)"` button (up to `5000`).

    AVOID: Letting `isLoadingOrderTimeline` replace `<OrderTimelineChart>` with a loading spinner on every throttled live tick, which would flash/reset scroll position.
    USE: Background-refresh-safe loading indicator and `counts_by_stage` (which backend computes before filtering) for all chip totals.
  </action>
  <verify>
    ./warehouse_sim/frontend/node_modules/.bin/tsc -p warehouse_sim/frontend/tsconfig.json --noEmit && npm --prefix warehouse_sim/frontend test -- src/__tests__/App.test.tsx
  </verify>
  <done>
    `OrderTimelinePage.tsx` compiles cleanly, renders the continuous `sim_time` timeline with interactive filters and live sync, and all existing `App.test.tsx` tests continue to pass.
  </done>
</task>

<task type="auto">
  <name>Add comprehensive OrderTimelinePage & OrderTimelineChart component tests</name>
  <files>
    warehouse_sim/frontend/src/pages/__tests__/OrderTimelinePage.test.tsx
  </files>
  <action>
    Create `warehouse_sim/frontend/src/pages/__tests__/OrderTimelinePage.test.tsx` wrapped in `<MemoryRouter>` and seeding `useSimStore.setState(...)` in `beforeEach`:
    1. Renders multi-stage PIOs (`PLANNED -> REPACKING -> PICKING -> SHIPPED`), verifies `order-timeline-row-{pio_number}`, `order-stage-bar-{pio_number}-{stage}` bars, and `timeline-playhead`.
    2. Verifies direct-from-reserve PIOs (`linked_rpo_count === 0`, omitting `REPACKING`) and `BLOCKED` PIOs (`end_sim_time: null`) render accurately without gaps or crashes.
    3. Verifies zero-duration stages (`duration_s === 0` at `t=0`) render with positive `minWidth` (`>= 4px`) and empty orders / `t=0` produce no `NaN` styles.
    4. Verifies clicking stage chips (`PICKING`, `SHIPPING`, `BLOCKED`, `ALL`), changing status filter, searching by `pio_number` / `target_station_code`, and toggling zoom (`1x` → `2x` → `4x`) update the view and call `fetchOrderTimeline` with expected parameters.
    5. Verifies clicking a PIO row or stage bar invokes `selectEntity(pio.pio_id, 'PIO')`.
    6. Verifies `"Load More (+500)"` renders when `filtered_orders_count > orders.length` and requests `limit: 1000`.
    7. Verifies switching `activeStateId` or incrementing `dataRevision` (while `PAUSED`) triggers `fetchOrderTimeline` refresh, and background `isLoadingOrderTimeline: true` keeps existing rows visible.

    AVOID: Over-coupling assertions to specific Tailwind color classes rather than semantic testids, styles (`width`, `left`, `minWidth`), and accessible labels/text.
    USE: Deterministic `data-testid` queries and mocked `useSimStore` spies (`fetchOrderTimeline`, `selectEntity`).
  </action>
  <verify>
    ./warehouse_sim/frontend/node_modules/.bin/tsc -p warehouse_sim/frontend/tsconfig.json --noEmit && npm --prefix warehouse_sim/frontend test -- src/pages/__tests__/OrderTimelinePage.test.tsx
  </verify>
  <done>
    All tests in `OrderTimelinePage.test.tsx` pass and verify continuous `sim_time` timeline rendering, edge cases, filters, zoom, `EntityInspector` wiring, and live/state-switch refresh.
  </done>
</task>

</tasks>

## Must-Haves
After all tasks complete, verify:
- [ ] `/orders` renders continuous `sim_time` lifecycle stage intervals (`Planned → Repacking/Stock Prep → Picking → Shipping/Shipped / Blocked`), SLA markers, and `current_sim_time` playhead.
- [ ] Rows show only essential PIO information and clicking any PIO opens `EntityInspector` (`'PIO'`).
- [ ] Stage chips (including `order-stage-chip-*` testids), search, zoom, pagination, and live/pause/step/rewind/state-switch refresh all pass tests.

## Success Criteria
- [ ] All 3 tasks verified passing
- [ ] `tsc --noEmit`, `OrderTimelinePage.test.tsx`, and `App.test.tsx` pass with 0 failures
