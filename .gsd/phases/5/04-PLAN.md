---
phase: 5
plan: 4
wave: 3
gap_closure: false
depends_on:
  - "03"
files_modified:
  - warehouse_sim/frontend/src/components/WarehouseMap.tsx
  - warehouse_sim/frontend/src/components/TransitCorridor.tsx
  - warehouse_sim/frontend/src/components/__tests__/WarehouseMap.test.tsx
autonomous: true
must_haves:
  truths:
    - "SVG viewBox size is computed explicitly from the sum of all zone container widths, corridor lengths, and padding"
    - "All 5 Zone containers (foreignObjects) are widened: Zone 1 (280px), Zone 2 (340px), Zone 3 (280px), Zone 4 (340px), Zone 5 (260px) with 160px corridors, ensuring zero visual clipping or squishing"
    - "Full scrolling across the entirety of the viewBox width (2188px) and height (700px) is enabled via an inner overflow-auto scroll container"
    - "The Warehouse Status HUD overlay remains pinned at the top-left of the viewport while the map canvas scrolls smoothly beneath it"
    - "Full verification test suites across frontend and backend pass cleanly with zero regressions"
  artifacts:
    - warehouse_sim/frontend/src/components/WarehouseMap.tsx
    - warehouse_sim/frontend/src/components/TransitCorridor.tsx
    - warehouse_sim/frontend/src/components/__tests__/WarehouseMap.test.tsx
---

# Plan 5.4: Dynamic ViewBox Sizing, Zone Widening & ViewBox Scrolling

## Objective
Compute the SVG `viewBox` width dynamically from the sum of all widened zone containers, transport corridors, and margins; widen each `foreignObject` zone container (Zone 1: 280px, Zone 2: 340px, Zone 3: 280px, Zone 4: 340px, Zone 5: 260px; Corridors: 160px); and enable full horizontal and vertical scrolling across the entire 2188x700 viewBox canvas while keeping the HUD overlay pinned at the top.

## Context
Load these files for context:
- .gsd/SPEC.md
- .gsd/phases/5/RESEARCH.md
- warehouse_sim/frontend/src/components/WarehouseMap.tsx
- warehouse_sim/frontend/src/components/TransitCorridor.tsx
- warehouse_sim/frontend/src/components/__tests__/WarehouseMap.test.tsx

## Tasks

<task type="auto">
  <name>Compute SVG viewBox size, widen foreignObject zones, and enable full viewBox scrolling in WarehouseMap</name>
  <files>
    warehouse_sim/frontend/src/components/WarehouseMap.tsx
    warehouse_sim/frontend/src/components/TransitCorridor.tsx
  </files>
  <action>
    1. In `warehouse_sim/frontend/src/components/WarehouseMap.tsx`, define explicit layout constants:
       ```typescript
       export const MAP_LAYOUT = {
         paddingX: 24,
         zone1Width: 280,       // High Bay Reserve
         corridorAWidth: 160,   // High Bay <-> Repacking
         zone2Width: 340,       // Repacking Stations
         corridorBWidth: 160,   // Repacking -> SCP Reserve
         zone3Width: 280,       // SCP Reserve
         corridorCWidth: 160,   // SCP Reserve -> Picking
         zone4Width: 340,       // Picking Stations
         corridorDWidth: 160,   // Picking -> Shipping Buffer
         zone5Width: 260,       // Shipping Buffer
         paddingRight: 24,
         canvasHeight: 700,
         zoneY: 40,
         zoneHeight: 620,
       };
       ```
    2. Compute the cumulative coordinates and total canvas size:
       - `TOTAL_WIDTH = MAP_LAYOUT.paddingX + MAP_LAYOUT.zone1Width + MAP_LAYOUT.corridorAWidth + MAP_LAYOUT.zone2Width + MAP_LAYOUT.corridorBWidth + MAP_LAYOUT.zone3Width + MAP_LAYOUT.corridorCWidth + MAP_LAYOUT.zone4Width + MAP_LAYOUT.corridorDWidth + MAP_LAYOUT.zone5Width + MAP_LAYOUT.paddingRight` (= 2188).
       - `zone1X = MAP_LAYOUT.paddingX` (24)
       - `corridorAStartX = zone1X + MAP_LAYOUT.zone1Width` (304), `corridorAEndX = corridorAStartX + MAP_LAYOUT.corridorAWidth` (464)
       - `zone2X = corridorAEndX` (464)
       - `corridorBStartX = zone2X + MAP_LAYOUT.zone2Width` (804), `corridorBEndX = corridorBStartX + MAP_LAYOUT.corridorBWidth` (964)
       - `zone3X = corridorBEndX` (964)
       - `corridorCStartX = zone3X + MAP_LAYOUT.zone3Width` (1244), `corridorCEndX = corridorCStartX + MAP_LAYOUT.corridorCWidth` (1404)
       - `zone4X = corridorCEndX` (1404)
       - `corridorDStartX = zone4X + MAP_LAYOUT.zone4Width` (1744), `corridorDEndX = corridorDStartX + MAP_LAYOUT.corridorDWidth` (1904)
       - `zone5X = corridorDEndX` (1904)
    3. Update the SVG coordinate space:
       - Set `viewBox={`0 0 ${TOTAL_WIDTH} ${MAP_LAYOUT.canvasHeight}`}` and background `<rect width={TOTAL_WIDTH} height={MAP_LAYOUT.canvasHeight} />` in both the active map SVG and the skeleton placeholder SVG.
       - Also update skeleton `<rect>` coordinates to match the new zone positions and widths.
    4. Implement full viewBox scrolling:
       - Keep outer container `data-testid="warehouse-map-canvas"` as `relative w-full h-full bg-[#0B1120] overflow-hidden`.
       - Keep the HUD (`warehouse-status-hud`) as `absolute top-2 left-4 right-4 z-10`.
       - Wrap the `<svg>` in a dedicated scroll container:
         `<div data-testid="warehouse-map-scroll-container" className="w-full h-full overflow-auto pt-10">`
       - Render the `<svg>` with explicit dimensions `width={TOTAL_WIDTH}` and `height={MAP_LAYOUT.canvasHeight}` and class `className="block select-none shrink-0"`, removing the previous `w-full h-full max-h-full max-w-full` which forced the canvas to squish to viewport size.
    5. Update all `TransitCorridor` elements and `foreignObject` zone containers with the new dynamic coordinates:
       - Corridor A Forward: `startX={304}`, `endX={464}`, `startY={200}`, `endY={200}`
       - Corridor A Return: `startX={464}`, `endX={304}`, `startY={480}`, `endY={480}`
       - Corridor B: `startX={804}`, `endX={964}`, `startY={340}`, `endY={340}`
       - Corridor C: `startX={1244}`, `endX={1404}`, `startY={340}`, `endY={340}`
       - Corridor D: `startX={1744}`, `endX={1904}`, `startY={340}`, `endY={340}`
       - Zone 1: `x={24}`, `width={280}`
       - Zone 2: `x={464}`, `width={340}`
       - Zone 3: `x={964}`, `width={280}`
       - Zone 4: `x={1404}`, `width={340}`
       - Zone 5: `x={1904}`, `width={260}`
    6. In `TransitCorridor.tsx`:
       - Verify that high-speed badges and labels render cleanly with the 160px corridor span.
    
    AVOID: Keeping hardcoded `1400` anywhere in `WarehouseMap.tsx`.
    USE: Layout constants and computed sums for all zone and corridor coordinates.
  </action>
  <verify>
    cd warehouse_sim/frontend && npm run build
  </verify>
  <done>
    `WarehouseMap.tsx` compiles cleanly with dynamic `TOTAL_WIDTH` calculation and scroll wrapper.
  </done>
</task>

<task type="auto">
  <name>Update WarehouseMap unit tests and run complete frontend & backend test validation</name>
  <files>
    warehouse_sim/frontend/src/components/__tests__/WarehouseMap.test.tsx
  </files>
  <action>
    1. In `warehouse_sim/frontend/src/components/__tests__/WarehouseMap.test.tsx`:
       - Update the viewBox assertion: `expect(svg).toHaveAttribute('viewBox', '0 0 2188 700')`.
       - Assert that `screen.getByTestId('warehouse-map-scroll-container')` has class `overflow-auto`.
       - Assert that `svg` has `width="2188"` and `height="700"`.
       - Assert that `zone-container-ZONE_5_SHIPPING_BUFFER` has `width="260"`.
       - Verify all existing tests for zones, corridors, HUD badges, token selection, and skeleton placeholder pass.
    2. Run full frontend verification: `npm run verify` (runs `tsc --noEmit && vitest run && vite build`).
    3. Run targeted backend pytest suite to verify zero regressions across simulation and API:
       `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_simulation_bootstrap.py warehouse_sim/tests/test_simulation_engine.py warehouse_sim/tests/test_e2e_digital_twin.py`
    
    AVOID: Skipping full frontend or backend validation.
    USE: Complete test suite execution proving end-to-end correctness.
  </action>
  <verify>
    cd warehouse_sim/frontend && npm run verify && cd ../.. && warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_simulation_bootstrap.py warehouse_sim/tests/test_simulation_engine.py warehouse_sim/tests/test_e2e_digital_twin.py
  </verify>
  <done>
    All frontend tests pass, production build succeeds, and backend tests pass with 0 failures.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] SVG viewBox has size `0 0 2188 700` computed from sum of all zones + corridors + padding
- [ ] Zone 1 width is 280, Zone 2 width is 340, Zone 3 width is 280, Zone 4 width is 340, Zone 5 width is 260
- [ ] Inner scroll container with `overflow-auto` wraps the SVG
- [ ] Pinned HUD overlay renders over the scroll viewport
- [ ] Complete frontend test suite and targeted backend tests pass

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] Full regression suite passing
