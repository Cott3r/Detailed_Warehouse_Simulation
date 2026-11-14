---
phase: 3
plan: "04"
wave: 3
depends_on:
  - "02"
files_modified:
  - warehouse_sim/frontend/src/components/ZoneCard.tsx
  - warehouse_sim/frontend/src/components/TransitCorridor.tsx
  - warehouse_sim/frontend/src/components/__tests__/ZoneCard.test.tsx
  - warehouse_sim/frontend/src/components/__tests__/TransitCorridor.test.tsx
autonomous: true
gap_closure: false
must_haves:
  truths:
    - "ZoneCard renders all 5 Warehouse Zones with operator badges, progress bars, and dynamic EMERALD/AMBER/CRIMSON SCP reserve health styling."
    - "TransitCorridor renders all 5 directional conveyor lanes with smooth progress-interpolated transit coordinates."
    - "Pallet tokens (24x24 amber square, layer badge, inhomogeneous border) and Tray tokens (14x10 emerald rect with SKU dot) are visually distinct."
    - "High-speed aggregated mode (speed >= 1000x) displays flow rate badges (LUs/min) and in-transit counts."
    - "Component Vitest tests for ZoneCard and TransitCorridor pass cleanly."
  artifacts:
    - "warehouse_sim/frontend/src/components/ZoneCard.tsx"
    - "warehouse_sim/frontend/src/components/TransitCorridor.tsx"
    - "warehouse_sim/frontend/src/components/__tests__/ZoneCard.test.tsx"
    - "warehouse_sim/frontend/src/components/__tests__/TransitCorridor.test.tsx"
---

# Plan 3.04: ZoneCard & TransitCorridor Visual Components

## Objective
Implement `ZoneCard.tsx` for detailed rendering of all 5 color-coded Warehouse Zones (with `ROBOT`/`WORKER` operator badges, layer/case progress bars, live staging countdowns, and dynamic `EMERALD`/`AMBER`/`CRIMSON` SCP reserve health gauges) and `TransitCorridor.tsx` for rendering the 5 directional conveyor lanes (with smooth transit coordinate interpolation, unmistakably distinct Pallet vs. Tray tokens, and high-speed `1,000x`–`10,000x` flow-rate aggregation badges).

## Context
Load these files for context:
- .gsd/SPEC.md
- .gsd/ROADMAP.md
- .gsd/phases/3/RESEARCH.md
- Documentation/07_React_Frontend_and_Visualization.md
- warehouse_sim/frontend/src/types/warehouse.ts
- warehouse_sim/src/simulation/recorder.py

Key Architecture Decisions:
- **Visual Encoding Invariants:**
  - Pallet tokens: `24px x 24px` square with wood slatted styling (`bg-amber-950 border-2 border-amber-600`). Partial pallets display layer count badge (`L:{layers}`); inhomogeneous outbound pallets display multi-colored segmented border.
  - Tray tokens: `14px x 10px` rounded rectangle (`bg-emerald-950/80 border border-emerald-400`) with deterministic per-SKU center dot.
  - Operator badges: `ROBOT` is Cyan (`#06B6D4`) with `Bot` Lucide icon; `WORKER` is Orange (`#F97316`) with `User` Lucide icon.
- **Dynamic SCP Reserve Health:** Zone 3 styling adapts dynamically to `health_level`: `EMERALD` (border `#10B981`), `AMBER` (border `#F59E0B`), or `CRIMSON` (border `#EF4444`).
- **High-Speed Aggregation Mode:** When `speed >= 1000` or `high_speed_aggregated_mode === true`, individual LU rendering switches to animated conveyor stream + high-visibility flow-rate pill: `"Flow: {flow_rate_lus_per_min} LUs/min | In Transit: {active_transit_count}"`.

## Tasks

<task type="auto">
  <name>ZoneCard Component Implementation</name>
  <files>
    warehouse_sim/frontend/src/components/ZoneCard.tsx
  </files>
  <action>
    Implement `warehouse_sim/frontend/src/components/ZoneCard.tsx` supporting all 5 warehouse zones:
    1. Zone Identification & Layout:
       Accept props `{ zoneType, data, onSelectEntity }`.
    2. **Zone 1: High Bay Reserve (`HighBayZoneState`):**
       - Navy/Slate theme (`bg-slate-900/90 border-slate-700 text-slate-100`).
       - Header: `"ZONE 1: HIGH BAY RESERVE"` + total pallets / total cases counters.
       - Full vs Partial Pallet pill breakdown (`full_pallets_count` vs `partial_pallets_count`).
       - SKU Breakdown list: table of items with ABC tags (`A` cyan, `B` amber, `C` slate), `item_number`, `pallet_count`, `total_cases`.
       - Clickable `sample_lus` mini tokens triggering `onSelectEntity(lu.lu_id, 'LU')`.
    3. **Zone 2: Repacking Stations (`StationCardState[]`):**
       - Deep Amber theme (`bg-amber-950/40 border-amber-800/80 text-amber-100`).
       - Header: `"ZONE 2: REPACKING STATIONS"`.
       - Render station cards:
         - Station code (e.g. `RS-ROBOT-01`, `RS-WORKER-01`).
         - Operator badge: `ROBOT` (Cyan `#06B6D4` with Lucide `Bot` icon) vs `WORKER` (Orange `#F97316` with Lucide `User` icon).
         - Visual status pill: `IDLE`, `WAITING_FOR_LU`, `REPACKING`, `BLOCKED_BY_RESERVE_CAPACITY`.
         - Order reference: `active_order_number` (clickable -> `onSelectEntity(active_order_id, 'RPO')`).
         - Current LU barcode: `current_lu_barcode` (clickable -> `onSelectEntity(current_lu_id, 'LU')`).
         - Progress bar: `progress_completed / progress_total` layers (`progress_pct.toFixed(0)%`).
    4. **Zone 3: SCP Reserve (`SCPReserveZoneState`):**
       - Dynamic health theme:
         - `EMERALD`: `bg-emerald-950/40 border-emerald-500 text-emerald-100`
         - `AMBER`: `bg-amber-950/40 border-amber-500 text-amber-100`
         - `CRIMSON`: `bg-red-950/50 border-red-500 text-red-100 animate-pulse`
       - Header: `"ZONE 3: SCP RESERVE"` + Health Level Badge.
       - Capacity Gauge: `current_trays / max_trays` trays (`utilization_pct.toFixed(1)%`), plus `inbound_reserved_trays` indicator.
       - Hours of Supply display: prominent `hours_of_supply.toFixed(1)}h` vs target `target_hours_of_supply.toFixed(1)}h`.
       - Clickable `sample_trays` tokens calling `onSelectEntity(tray.lu_id, 'LU')`.
    5. **Zone 4: Picking Stations (`StationCardState[]`):**
       - Purple theme (`bg-purple-950/40 border-purple-800 text-purple-100`).
       - Header: `"ZONE 4: PICKING STATIONS"`.
       - Render station cards:
         - Station code (e.g. `PS-PICK-01`) + Operator badge `WORKER` (Orange + Lucide `User`).
         - Visual status pill: `IDLE`, `WAITING_FOR_LU`, `PICKING`.
         - Order reference: `active_order_number` (`PIO-*`, clickable -> `onSelectEntity(active_order_id, 'PIO')`).
         - Progress bar: `progress_completed / progress_total` cases (`progress_pct.toFixed(0)%`).
         - Staging countdown timer: `staging_countdown_s` formatted as `mm:ss` (shows urgency when time is low).
    6. **Zone 5: Shipping Buffer (`ShippingBufferZoneState`):**
       - Teal theme (`bg-teal-950/40 border-teal-700 text-teal-100`).
       - Header: `"ZONE 5: SHIPPING BUFFER"`.
       - Metrics: `completed_pallets_count`, `total_cases_shipped`, and on-time SLA gauge `on_time_pct.toFixed(1)%`.
       - Clickable `outbound_pallets` tokens calling `onSelectEntity(lu.lu_id, 'LU')`.

    AVOID: hardcoding station cards; map dynamically over arrays.
    USE: Lucide icons `Bot`, `User`, `Clock`, `Layers`, `Package`, `CheckCircle2`.
  </action>
  <verify>
    cd warehouse_sim/frontend && npx tsc --noEmit
  </verify>
  <done>
    `ZoneCard.tsx` compiles with zero errors and renders all 5 warehouse zones with operator badges and dynamic SCP reserve health styling.
  </done>
</task>

<task type="auto">
  <name>TransitCorridor Component Implementation</name>
  <files>
    warehouse_sim/frontend/src/components/TransitCorridor.tsx
  </files>
  <action>
    Implement `warehouse_sim/frontend/src/components/TransitCorridor.tsx` supporting all 5 directional lanes:
    1. Props:
       Accepts `{ corridor: CorridorTelemetry, startX: number, startY: number, endX: number, endY: number, onSelectEntity: (id: string, type: EntityType) => void, speedMultiplier: number }`.
    2. Lane Coordinates & Direction:
       - Supports 5 directional corridor identifiers:
         - `CORRIDOR_A_FORWARD`: High Bay -> Repacking (Pallets)
         - `CORRIDOR_A_RETURN`: Repacking -> High Bay (Pallets)
         - `CORRIDOR_B`: Repacking -> SCP Reserve (Trays)
         - `CORRIDOR_C`: SCP Reserve -> Picking (Trays)
         - `CORRIDOR_D`: Picking -> Shipping Buffer (Pallets)
       - Render conveyor tracks with directional chevrons (`>>>`), corridor label, and transit status.
    3. Normal Speed Transit Interpolation (`speedMultiplier < 1000 && !corridor.high_speed_aggregated_mode`):
       - For each `InTransitLU` in `corridor.in_transit_lus`:
         - Calculate interpolated coordinates:
           `x = startX + lu.progress * (endX - startX)`
           `y = startY + lu.progress * (endY - startY)`
         - Apply smooth CSS transition: `transition: transform 33ms linear`.
         - **Pallet Rendering (`loading_aid_type === 'PALLET'`):**
           - `24px x 24px` square (`w-6 h-6`).
           - Dark wood slatted styling: `bg-amber-950 border-2 border-amber-600 shadow-md`.
           - If `!lu.is_full_pallet`: render small amber layer badge `L:{lu.quantity_layers}`.
           - If `!lu.is_homogeneous`: render multi-color / segmented border (`border-cyan-400 border-dashed`).
         - **Tray Rendering (`loading_aid_type === 'TRAY'`):**
           - `14px x 10px` rounded rect (`w-3.5 h-2.5 rounded-sm`).
           - Metallic green styling: `bg-emerald-950/90 border border-emerald-400 shadow-sm`.
           - Deterministic center color dot based on `item_number` hash.
         - Click handler calling `onSelectEntity(lu.lu_id, 'LU')`.
    4. High-Speed Aggregation Mode (`speedMultiplier >= 1000 || corridor.high_speed_aggregated_mode`):
       - Render animated particle-stream conveyor line (scrolling dash stroke or pulsing chevrons).
       - Render high-visibility flow-rate badge pill centered on the corridor:
         `"Flow: {corridor.flow_rate_lus_per_min.toFixed(0)} LUs/min | In Transit: {corridor.active_transit_count}"`
    5. Empty State:
       - When `corridor.active_transit_count === 0`: render clean dashed conveyor track with subtle `"0 in transit"` label.

    AVOID: rendering individual tokens when high-speed aggregation is active (prevents DOM flooding at 10,000x).
    USE: linear progress interpolation `startX + progress * (endX - startX)`.
  </action>
  <verify>
    cd warehouse_sim/frontend && npx tsc --noEmit
  </verify>
  <done>
    `TransitCorridor.tsx` compiles cleanly; renders smooth progress interpolation, distinct Pallet and Tray tokens, and high-speed flow badges.
  </done>
</task>

<task type="auto">
  <name>Vitest Component Tests for ZoneCard and TransitCorridor</name>
  <files>
    warehouse_sim/frontend/src/components/__tests__/ZoneCard.test.tsx
    warehouse_sim/frontend/src/components/__tests__/TransitCorridor.test.tsx
  </files>
  <action>
    1. Write `src/components/__tests__/ZoneCard.test.tsx`:
       - Test Zone 1 renders pallet counts, cases count, SKU breakdown with ABC badges, and sample pallets.
       - Test Zone 2 renders stations with `ROBOT` badge (cyan) and `WORKER` badge (orange), and layer progress bar.
       - Test Zone 3 applies `border-emerald-500` for EMERALD, `border-amber-500` for AMBER, and `border-red-500` for CRIMSON.
       - Test Zone 4 renders picking stations with staging countdown and PIO order number.
       - Test Zone 5 renders shipping buffer stats and on-time SLA gauge.
       - Test clicking an LU or station invokes `onSelectEntity`.
    2. Write `src/components/__tests__/TransitCorridor.test.tsx`:
       - Test standard mode renders Pallet tokens (`24x24`, slatted, layer count badge) and Tray tokens (`14x10`, rounded rect, SKU dot) at correct interpolated coordinates.
       - Test high-speed mode (`speedMultiplier = 1000` or `high_speed_aggregated_mode = true`) displays flow rate pill `"Flow: ... LUs/min"`.
       - Test empty corridor displays empty dashed lane state.
       - Test token click dispatches `onSelectEntity`.

    AVOID: vacuous tests; assert exact DOM elements, class names, and callback invocations.
  </action>
  <verify>
    cd warehouse_sim/frontend && npx vitest run src/components/__tests__/ZoneCard.test.tsx src/components/__tests__/TransitCorridor.test.tsx
  </verify>
  <done>
    Vitest tests for `ZoneCard` and `TransitCorridor` pass with 100% assertions satisfied.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `ZoneCard.tsx` renders all 5 Warehouse Zones with operator badges, progress bars, and dynamic EMERALD/AMBER/CRIMSON SCP reserve health styling.
- [ ] `TransitCorridor.tsx` renders all 5 conveyor lanes with smooth transit coordinate interpolation.
- [ ] Pallet and Tray tokens have distinct shapes, sizes, and decorations.
- [ ] High-speed mode displays flow-rate badges and in-transit counts.
- [ ] Vitest tests in `src/components/__tests__/` pass.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] Zero TypeScript errors via `npx tsc --noEmit`
