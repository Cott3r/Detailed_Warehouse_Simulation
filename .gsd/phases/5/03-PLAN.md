---
phase: 5
plan: 3
wave: 2
gap_closure: false
depends_on: []
files_modified:
  - warehouse_sim/frontend/src/components/ZoneCard.tsx
  - warehouse_sim/frontend/src/components/__tests__/ZoneCard.test.tsx
autonomous: true
must_haves:
  truths:
    - "Station headers in RepackingZoneView and PickingZoneView use responsive wrapping (flex-wrap gap-1.5) so long station codes and status pills (e.g. BLOCKED_BY_RESERVE_CAPACITY) never overflow their containers"
    - "ShippingBufferZoneView layout is expanded to comfortably render completed pallets, shipped cases, and on-time SLA metrics"
    - "HighBayZoneView and SCPReserveZoneView header, count pills, and metric progress bars adapt cleanly to wider parent containers"
  artifacts:
    - warehouse_sim/frontend/src/components/ZoneCard.tsx
    - warehouse_sim/frontend/src/components/__tests__/ZoneCard.test.tsx
---

# Plan 5.3: ZoneCard Container Widening & Layout Refinement

## Objective
Refactor the internal component styling in `ZoneCard.tsx` so all five warehouse zones render cleanly without horizontal text clipping, truncated barcodes, or overflowing badges when placed in widened zone containers. Specifically, ensure Repacking and Picking station headers wrap gracefully and Shipping Buffer metrics fit comfortably with spacious industrial formatting.

## Context
Load these files for context:
- .gsd/SPEC.md
- .gsd/phases/5/RESEARCH.md
- warehouse_sim/frontend/src/components/ZoneCard.tsx
- warehouse_sim/frontend/src/components/__tests__/ZoneCard.test.tsx

## Tasks

<task type="auto">
  <name>Refactor station card headers and zone card internal layouts in ZoneCard.tsx</name>
  <files>
    warehouse_sim/frontend/src/components/ZoneCard.tsx
  </files>
  <action>
    1. In `RepackingZoneView` (`ZoneCard.tsx` lines 363-375) and `PickingZoneView` (`ZoneCard.tsx` lines 607-619):
       - Change the station header container from `<div className="flex items-center justify-between">` to `<div className="flex flex-wrap items-center justify-between gap-1.5">` so that the station button (`st.station_code`), `OperatorBadge`, and `StatusPill` wrap cleanly onto a second line if necessary without clipping or overflowing the card boundary.
       - Ensure `OperatorBadge` and `StatusPill` have `shrink-0` to prevent badge text squishing.
       - In the Order / Pallet detail grid (`lines 378-413` and `lines 622-658`), change `grid grid-cols-2 gap-1` to `grid grid-cols-2 gap-2` with `truncate block text-left` to take full advantage of wider cards.
    2. In `ShippingBufferZoneView` (`ZoneCard.tsx` lines 698-755):
       - Refactor the metrics container for an expanded container width (up to 260px).
       - Maintain clean separation for `Completed Pallets`, `Shipped Cases`, and `On-Time SLA`, styling the values with clear typography, padding, and subtle borders.
    3. In `HighBayZoneView` and `SCPReserveZoneView`:
       - Verify that SKU lists, capacity utilization badges, and stock level rows take advantage of the wider width without fixed px constraints.
    
    AVOID: Hardcoding fixed pixel widths (e.g. `w-[200px]`) inside `ZoneCard.tsx`.
    USE: Flexbox and Grid utility classes (`w-full`, `flex-wrap`, `gap-1.5`, `truncate`, `shrink-0`) allowing child elements to fluidly expand to the parent container width.
  </action>
  <verify>
    cd warehouse_sim/frontend && npm run build
  </verify>
  <done>
    `ZoneCard.tsx` builds with zero errors; station headers wrap cleanly under long statuses; and Shipping Buffer card renders with expanded width.
  </done>
</task>

<task type="auto">
  <name>Verify and update ZoneCard unit test suite</name>
  <files>
    warehouse_sim/frontend/src/components/__tests__/ZoneCard.test.tsx
  </files>
  <action>
    1. In `warehouse_sim/frontend/src/components/__tests__/ZoneCard.test.tsx`:
       - Run the existing test suite to ensure all 5 zone views (High Bay, Repacking, SCP Reserve, Picking, Shipping Buffer) continue to pass.
       - Add a test verifying `RepackingZoneView` handles a station with status `BLOCKED_BY_RESERVE_CAPACITY` and renders both `ROBOT` badge and status pill cleanly.
       - Add a test verifying `ShippingBufferZoneView` renders all three metrics (`Completed Pallets`, `Shipped Cases`, `On-Time SLA`) with accurate formatted values.
    2. Run Vitest on `ZoneCard.test.tsx`.
    
    AVOID: Breaking existing test assertions for station codes or click handlers.
    USE: Additive test cases covering expanded width resilience and edge cases.
  </action>
  <verify>
    cd warehouse_sim/frontend && npx vitest run src/components/__tests__/ZoneCard.test.tsx
  </verify>
  <done>
    All tests in `ZoneCard.test.tsx` pass cleanly with 100% success.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] Repacking station card header uses `flex-wrap gap-1.5`
- [ ] Picking station card header uses `flex-wrap gap-1.5`
- [ ] Shipping Buffer zone view comfortably presents completed pallets, shipped cases, and SLA gauge
- [ ] All tests in `ZoneCard.test.tsx` pass

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] `npm run build` compiles cleanly
