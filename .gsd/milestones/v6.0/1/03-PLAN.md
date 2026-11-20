---
phase: 1
plan: "03"
wave: 2
depends_on: ["01", "02"]
files_modified:
  - warehouse_sim/frontend/src/components/orders/OrderTimelineChart.tsx
  - warehouse_sim/frontend/src/components/EntityInspector.tsx
  - warehouse_sim/frontend/src/pages/__tests__/OrderTimelinePage.test.tsx
  - warehouse_sim/frontend/src/components/__tests__/EntityInspector.test.tsx
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "OrderTimelineChart renders every visible stage type (PLANNED, REPACKING, PICKING, SHIPPING, SHIPPED, BLOCKED) and every stage instance on its own vertical sub-lane with distinct topPx positioning rather than overlapping on top-1/2 -translate-y-1/2."
    - "Multi-lane PIO rows display compact sub-lane/bar labels, unique React keys, and unique data-testid attributes while keeping the sticky left order-info column, SLA deadline markers, and full-height playhead/replay cursor aligned."
    - "EntityInspector renders linked RPOs and shipping TPOs for inspected PIO entities with timings and one-click RPO/TPO drill-down."
  artifacts:
    - "warehouse_sim/frontend/src/components/orders/OrderTimelineChart.tsx uses computeOrderRowLayout to render multi-lane sub-tracks"
    - "warehouse_sim/frontend/src/components/EntityInspector.tsx renders section-pio-stage-instances when PIO order_lineage includes linked_rpos or shipping_tpos"
    - "warehouse_sim/frontend/src/pages/__tests__/OrderTimelinePage.test.tsx tests multi-lane separation and multi-instance sub-lanes"
    - "warehouse_sim/frontend/src/components/__tests__/EntityInspector.test.tsx tests PIO stage instance drill-down"
  key_links:
    - "OrderTimelineChart calls computeOrderRowLayout(order, bounds, currentSimTime) and renders each lane with key={lane.reactKey}, data-testid={lane.testId}, and style.top=${lane.topPx}px"
    - "EntityInspector reads order_lineage.linked_rpos / shipping_tpos from runtime.py PIO inspection response and invokes selectEntity(id, 'RPO' | 'TPO')"
---

# Plan 1.3: Multi-Lane `OrderTimelineChart` & `EntityInspector` Stage Instance UI

## Objective
Integrate `computeOrderRowLayout` into `OrderTimelineChart.tsx` so every stage type and every stage instance on a PIO renders on its own non-overlapping vertical sub-lane with compact labels and aligned sticky/overlay chrome, and add a stage-instances breakdown with RPO/TPO drill-down to `EntityInspector.tsx` when inspecting a PIO.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/ROADMAP.md`
- `.gsd/phases/1/RESEARCH.md`
- `warehouse_sim/frontend/src/utils/orderTimeline.ts`
- `warehouse_sim/frontend/src/components/orders/OrderTimelineChart.tsx`
- `warehouse_sim/frontend/src/components/EntityInspector.tsx`
- `warehouse_sim/frontend/src/pages/__tests__/OrderTimelinePage.test.tsx`
- `warehouse_sim/frontend/src/components/__tests__/EntityInspector.test.tsx`

## Tasks

<task type="auto">
  <name>Render multi-lane vertical sub-tracks and compact labels in OrderTimelineChart.tsx</name>
  <files>
    warehouse_sim/frontend/src/components/orders/OrderTimelineChart.tsx
  </files>
  <action>
    Update `warehouse_sim/frontend/src/components/orders/OrderTimelineChart.tsx` (lines 212-350):
    1. Import `computeOrderRowLayout` from `../../utils/orderTimeline`.
    2. Inside `orders.map((order) => ...)`, compute `const rowLayout = computeOrderRowLayout(order, bounds, currentSimTime);`.
    3. Keep the row container `<div key={order.pio_id} data-testid={`order-timeline-row-${order.pio_number}`} ... className="group flex items-stretch ...">` so the sticky left column and right track cell stretch to the exact same `rowLayout.rowHeightPx`.
    4. In the sticky left column (`w-64 sm:w-72 shrink-0 sticky left-0 z-20 ...`):
       - Keep existing order number, stage badge, cases/SKUs, station, and SLA pill intact.
       - If `rowLayout.laneCount > 1`, optionally render a compact subtle sub-lane indicator (e.g., `${rowLayout.laneCount} lanes`) without disrupting existing layout or assertions.
    5. In the right stage track cell (`className="relative flex-1"`):
       - Set `style={{ minHeight: `${rowLayout.rowHeightPx}px` }}` (replacing `min-h-[48px] flex items-center`).
       - Keep `order-sla-marker-${order.pio_number}` spanning `top-1.5 bottom-1.5` across all sub-lanes of the row.
       - Render subtle horizontal lane guide bands (`pointer-events-none absolute left-0 right-0 rounded-sm bg-slate-950/25 border-y border-slate-800/35`) at `top: `${lane.topPx}px`, height: `${lane.heightPx}px`` for each lane when `rowLayout.laneCount > 1`.
       - Replace the `order.stages.map(...)` single-centered-track block (`top-1/2 -translate-y-1/2`) with `rowLayout.lanes.map((lane) => ...)`:
         - `key={lane.reactKey}`
         - `data-testid={lane.testId}`
         - `data-stage-type={lane.stage.stage}`
         - `data-lane-index={lane.laneIndex}`
         - `data-stage-instance={lane.instanceKey}`
         - `style={{ top: `${lane.topPx}px`, height: `${lane.heightPx}px`, left: `${lane.segment.leftPct}%`, width: `${lane.segment.widthPct}%`, minWidth: `${lane.segment.minWidthPx}px` }}`
         - Keep `onClick={(e) => { e.stopPropagation(); onSelectOrder(order.pio_id); }}` so clicking any stage bar continues to open the PIO in `EntityInspector`.
         - Display `lane.barLabel` inside the `<button>` with `truncate`, and enrich `title` / `aria-label` tooltip to include `lane.stage.label ?? lane.stage.entity_code` alongside stage name, status, timestamps, and formatted duration.
         - If `(lane.stage.label || lane.stage.entity_code) && lane.segment.widthPct < 10 && lane.segment.leftPct < 88`, render a small `pointer-events-none` adjacent label span (`style={{ top: `${lane.topPx}px`, height: `${lane.heightPx}px`, left: `calc(${lane.segment.leftPct + lane.segment.widthPct}% + 6px)` }}`) so short or zero-duration RPO/TPO bars remain legible without overflowing the button.

    AVOID: Keeping `top-1/2 -translate-y-1/2`, keying by `stage.stage`, or changing `data-testid` for single-instance stages (which would break `OrderTimelinePage.test.tsx`). Also avoid letting stage bars obscure the sticky left column (`z-20`) or break `pointer-events-none` overlays (`timeline-playhead`, `timeline-replay-cursor`, `order-sla-marker-*`).
    USE: Explicit pixel `top` and `height` per sub-lane from `computeOrderRowLayout`.
  </action>
  <verify>
    npx --prefix warehouse_sim/frontend tsc --noEmit && npm --prefix warehouse_sim/frontend run test -- src/pages/__tests__/OrderTimelinePage.test.tsx src/__tests__/App.test.tsx
  </verify>
  <done>
    `OrderTimelineChart.tsx` renders each stage type and instance on its own vertical sub-lane, compiles cleanly, and all existing `OrderTimelinePage.test.tsx` and `App.test.tsx` tests pass.
  </done>
</task>

<task type="auto">
  <name>Add PIO stage-instance & linked RPO/TPO inspection view in EntityInspector.tsx</name>
  <files>
    warehouse_sim/frontend/src/components/EntityInspector.tsx
  </files>
  <action>
    Update `warehouse_sim/frontend/src/components/EntityInspector.tsx` inside the `section-order-lineage` card (or right after the timings grid around lines 948-951) so that when `entityType === 'PIO'` and `lineage` contains `linked_rpos` or `shipping_tpos` arrays (populated by `runtime.py` from Plan 1.1):
    1. Safely extract `linkedRpos = Array.isArray(lineage?.linked_rpos) ? lineage.linked_rpos : []` and `shippingTpos = Array.isArray(lineage?.shipping_tpos) ? lineage.shipping_tpos : []`.
    2. When `linkedRpos.length > 0 || shippingTpos.length > 0`, render a compact `<div data-testid="section-pio-stage-instances" className="pt-2 border-t border-slate-800/80 space-y-2">` showing:
       - Each linked RPO (`rpo_number`, `status` badge via `getStatusBadgeClass`, `target_station_code`, `cases_to_yield`, `actual_start_time` → `actual_finish_time` formatted via `formatSimTime`) with an `Inspect` button calling `selectEntity(String(rpo.entity_id ?? rpo.rpo_number), 'RPO')`.
       - Each shipping TPO (`tpo_number`, `status` badge, `source_zone` → `target_zone`, `start_time` → `arrival_time`) with an `Inspect` button calling `selectEntity(String(tpo.entity_id ?? tpo.tpo_number), 'TPO')`.

    AVOID: Modifying how `EntityInspector` renders `RPO`, `TPO`, `STATION`, `LU`, `ZONE`, or `PIO` objects that lack `linked_rpos`/`shipping_tpos` (existing tests in `EntityInspector.test.tsx` must remain 100% intact).
    USE: Additive conditional rendering gated strictly on `Array.isArray(...) && length > 0`.
  </action>
  <verify>
    npm --prefix warehouse_sim/frontend run test -- src/components/__tests__/EntityInspector.test.tsx
  </verify>
  <done>
    `EntityInspector.tsx` passes all existing tests and displays linked RPO/TPO stage instances with interactive inspection buttons when present on a PIO.
  </done>
</task>

<task type="auto">
  <name>Add multi-lane and multi-instance Vitest tests in OrderTimelinePage.test.tsx and EntityInspector.test.tsx</name>
  <files>
    warehouse_sim/frontend/src/pages/__tests__/OrderTimelinePage.test.tsx
    warehouse_sim/frontend/src/components/__tests__/EntityInspector.test.tsx
  </files>
  <action>
    1. In `warehouse_sim/frontend/src/pages/__tests__/OrderTimelinePage.test.tsx`, add tests verifying:
       - Overlapping stage types on `PIO-001` (`PLANNED`, `REPACKING`, `PICKING`, `SHIPPING`, `SHIPPED`) occupy 5 distinct vertical sub-lanes (`data-lane-index="0".."4"`) with strictly increasing `style.top` values (`parseFloat(bar.style.top)` strictly increases in canonical order).
       - A multi-instance PIO containing 2 concurrent/overlapping `REPACKING` RPOs (`RPO-000001`, `RPO-000002`), 1 `PICKING`, and 2 `SHIPPING` TPOs (`TPO-000010`, `TPO-000011`) renders without React duplicate-key warnings, emits unique `data-testid`s (`order-stage-bar-PIO-MULTI-REPACKING-RPO-000001`, `...-RPO-000002`, `...-SHIPPING-TPO-000010`, `...-TPO-000011`), assigns distinct non-overlapping `style.top` / `data-lane-index` to every instance, displays compact labels (`RPO-000001 · RS-01`, etc.), keeps `order-sla-marker-PIO-MULTI` and `timeline-playhead` rendered, and calls `onSelectOrder` when clicking any instance bar.
    2. In `warehouse_sim/frontend/src/components/__tests__/EntityInspector.test.tsx`, add a test verifying `PIO` detail with `order_lineage.linked_rpos` and `order_lineage.shipping_tpos` renders `section-pio-stage-instances` with each RPO/TPO instance and invokes `selectEntity(..., 'RPO')` and `selectEntity(..., 'TPO')` on button click.

    AVOID: Weakening any existing assertion in `OrderTimelinePage.test.tsx` or `EntityInspector.test.tsx`.
    USE: Targeted multi-instance assertions plus a React `console.error` spy check ensuring zero duplicate-key warnings.
  </action>
  <verify>
    npm --prefix warehouse_sim/frontend run verify
  </verify>
  <done>
    `npm --prefix warehouse_sim/frontend run verify` (`tsc --noEmit && vitest run && vite build`) passes completely with zero TypeScript, test, or build errors.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `OrderTimelineChart.tsx` renders each stage type (`PLANNED`, `REPACKING`, `PICKING`, `SHIPPING`, `SHIPPED`, `BLOCKED`) on its own vertical sub-lane without `top-1/2 -translate-y-1/2` overlap.
- [ ] Multiple instances of the same stage on a single PIO render on separate sub-lanes with unique React keys, `data-testid`s, and compact labels while sticky column, SLA markers, and playhead remain aligned.
- [ ] `EntityInspector.tsx` displays PIO linked RPO and shipping TPO instances with drill-down.
- [ ] Full frontend `tsc --noEmit`, `vitest run`, and `vite build` pass.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in tests
