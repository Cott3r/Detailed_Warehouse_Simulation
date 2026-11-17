---
phase: 3
plan: 03
wave: 2
depends_on:
  - "01"
files_modified:
  - warehouse_sim/frontend/src/components/TransitCorridor.tsx
  - warehouse_sim/frontend/src/components/__tests__/TransitCorridor.test.tsx
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "TransitCorridor renders lane_count parallel tracks (n for Corridor B, m for Corridor C, 1 fallback when lane_count is null/undefined) within existing corridor geometry."
    - "In-transit LUs on multi-lane corridors position vertically onto their assigned lane_index track while preserving horizontal progress interpolation and entity click selection."
    - "High-speed aggregation mode (>= 1000x or high_speed_aggregated_mode) renders animated cyan streams across all parallel lanes and displays the flow-rate pill without individual token DOM flooding."
    - "When queued_count > 0, TransitCorridor renders a clear queued LU count indicator badge below the corridor tracks."
  artifacts:
    - "warehouse_sim/frontend/src/components/TransitCorridor.tsx"
    - "warehouse_sim/frontend/src/components/__tests__/TransitCorridor.test.tsx"
---

# Plan 3.03: Multi-Lane TransitCorridor Tracks, Lane Positioning & Queue Badges

## Objective
Upgrade `TransitCorridor.tsx` to dynamically render `lane_count` parallel conveyor lanes (`n` for Corridor B, `m` for Corridor C), position in-transit Pallet/Tray tokens on their assigned `lane_index` track, preserve high-speed aggregation mode across parallel tracks, and surface a `queued_count` badge when LUs are waiting for a free lane.

## Context
Load these files for context:
- [.gsd/SPEC.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/SPEC.md)
- [.gsd/ROADMAP.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/ROADMAP.md)
- [.gsd/phases/3/RESEARCH.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/phases/3/RESEARCH.md)
- [warehouse_sim/frontend/src/types/warehouse.ts](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/frontend/src/types/warehouse.ts)
- [warehouse_sim/frontend/src/components/TransitCorridor.tsx](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/frontend/src/components/TransitCorridor.tsx)
- [warehouse_sim/frontend/src/components/__tests__/TransitCorridor.test.tsx](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/frontend/src/components/__tests__/TransitCorridor.test.tsx)

## Tasks

<task type="auto">
  <name>Implement multi-lane track layout, lane_index positioning, and queued_count badge in TransitCorridor.tsx</name>
  <files>
    warehouse_sim/frontend/src/components/TransitCorridor.tsx
  </files>
  <action>
    Update `warehouse_sim/frontend/src/components/TransitCorridor.tsx`:
    1. Compute parallel lane geometry while preserving single-lane backward compatibility and staying inside the `2188 x 700` map bounds (`zoneHeight = 620`, `y = 40..660`, corridor center `y = 340`):
       - `const laneCount = Math.max(1, corridor.lane_count ?? 1);`
       - `const isMultiLane = laneCount > 1;`
       - `const pitch = isMultiLane ? Math.min(26, 480 / Math.max(1, laneCount - 1)) : 0;`
       - `const trackWidth = isMultiLane ? Math.min(18, Math.max(8, pitch - 4)) : 28;`
       - `const railOffset = trackWidth / 2;`
       - `const laneCenterY = (laneIdx: number, baseY: number): number => isMultiLane ? baseY + (laneIdx - (laneCount - 1) / 2) * pitch : baseY;`
       - `const topEdgeY = laneCenterY(0, midY) - railOffset;`
       - `const bottomEdgeY = laneCenterY(laneCount - 1, midY) + railOffset;`
    2. Expose `data-lane-count={laneCount}` on the root `<g data-testid={...}>` (`corridor-${corridor.corridor_id}`).
    3. Render `laneCount` parallel conveyor tracks (background belt line `strokeWidth={trackWidth}`, upper & lower guide rails at `± railOffset`, and center dashed stream line).
       - Wrap the center lines in a single `<g data-testid={isHighSpeed ? 'high-speed-conveyor-stream' : 'normal-conveyor-track'}>` and put `data-testid={`corridor-lane-track-${laneIdx}`}` and `data-lane-index={laneIdx}` on each lane's track line.
       - AVOID: Putting `data-testid="high-speed-conveyor-stream"` or `data-testid="normal-conveyor-track"` on every lane `<line>` when `laneCount > 1`, because `screen.getByTestId(...)` fails if multiple elements share the same `data-testid`.
    4. Position labels and badges cleanly around multi-lane tracks:
       - `corridor-label`: `x={midX}`, `y={topEdgeY - 4}` (equals `midY - 18` when `laneCount === 1`, preserving single-lane layout).
       - When `isMultiLane`, render a compact `<text data-testid="corridor-lane-badge" x={midX} y={topEdgeY - 16} ...>{laneCount} lanes</text>`.
       - Preserve `high-speed-flow-pill` text (`Flow: ${corridor.flow_rate_lus_per_min.toFixed(0)} LUs/min | In Transit: ${corridor.active_transit_count}`) rendered after the tracks so it sits cleanly over the cyan streams.
       - Preserve `corridor-empty-state` (`0 in transit`) when `!isHighSpeed && activeCount === 0` (render a dark pill `<rect>` behind the text in multi-lane mode so it stays legible over tracks).
       - When `(corridor.queued_count ?? 0) > 0`, render a `<foreignObject x={midX - 65} y={bottomEdgeY + 6} width={130} height={22} className="overflow-visible">` containing `<div data-testid="corridor-queue-badge" ...>Queued: {corridor.queued_count}</div>` styled in amber (or pulsing rose/red when `activeCount >= laneCount`).
    5. Position each `InTransitLU` token onto its lane:
       - `const resolvedLane = lu.lane_index !== null && lu.lane_index !== undefined ? Math.max(0, Math.min(laneCount - 1, lu.lane_index)) : idx % laneCount;`
       - `const laneStartY = laneCenterY(resolvedLane, startY);`
       - `const laneEndY = laneCenterY(resolvedLane, endY);`
       - `const currentX = startX + progress * (endX - startX);`
       - `const currentY = laneStartY + progress * (laneEndY - laneStartY);`
       - Include `data-lane-index={lu.lane_index ?? ''}` and `data-resolved-lane={resolvedLane}` on both the `<foreignObject>` wrapper and the inner token `<div>` for both Pallet and Tray tokens.
  </action>
  <verify>
    npm --prefix warehouse_sim/frontend exec tsc -- --noEmit
  </verify>
  <done>
    `TransitCorridor.tsx` renders `lane_count` parallel tracks, positions tokens by `lane_index`, preserves high-speed mode, displays `queued_count` badge when queued LUs exist, and compiles cleanly.
  </done>
</task>

<task type="auto">
  <name>Add unit tests for multi-lane rendering, lane_index positioning, clamping, queue badges, and multi-lane high-speed mode</name>
  <files>
    warehouse_sim/frontend/src/components/__tests__/TransitCorridor.test.tsx
  </files>
  <action>
    In `warehouse_sim/frontend/src/components/__tests__/TransitCorridor.test.tsx`:
    1. Keep all 5 existing single-lane tests intact and passing.
    2. Add tests covering:
       - Multi-lane rendering (`lane_count: 3` on `CORRIDOR_B`): verifies `data-lane-count="3"`, 3 track elements (`corridor-lane-track-0`, `corridor-lane-track-1`, `corridor-lane-track-2`), and `corridor-lane-badge` showing `3 lanes`.
       - Lane-indexed LU positioning (`lane_count: 3`, two trays with `lane_index: 0` and `lane_index: 2`): verifies `data-lane-index` attributes and distinct `data-y` values (`y(lane 0) < 340 < y(lane 2)`), plus fallback/clamping when `lane_index` is omitted or exceeds `lane_count - 1`.
       - Adaptive compression for large lane counts (`lane_count: 15` centered at `y = 340`): verifies all 15 track `y1` coordinates fit comfortably inside `[40, 660]` without overflowing the 700px canvas height.
       - Queue depth badge: renders `corridor-queue-badge` with `Queued: 4` when `queued_count: 4` and omits it when `queued_count: 0` or undefined.
       - High-speed multi-lane mode (`lane_count: 10`, `speedMultiplier: 1000`, `queued_count: 2`): renders 10 parallel cyan tracks inside `high-speed-conveyor-stream`, renders `high-speed-flow-pill` and `corridor-queue-badge`, and suppresses individual LU tokens.
    3. Run `npm --prefix warehouse_sim/frontend run verify`.
  </action>
  <verify>
    npm --prefix warehouse_sim/frontend run verify
  </verify>
  <done>
    All single-lane and multi-lane tests in `TransitCorridor.test.tsx` plus the full frontend test suite, `tsc --noEmit`, and `vite build` pass cleanly.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `TransitCorridor` renders `lane_count` parallel tracks (`n` / `m`) with adaptive vertical pitch fitting inside `[40, 660]` (`2188 x 700` viewBox).
- [ ] In-transit LUs render on their `lane_index` track (with deterministic clamping/fallback) and expose `data-lane-index`.
- [ ] High-speed aggregation mode renders parallel animated streams and flow-rate pill without individual LU token DOM flooding.
- [ ] `corridor-queue-badge` renders whenever `queued_count > 0` and is absent when `queued_count === 0`.
- [ ] `npm --prefix warehouse_sim/frontend run verify` passes cleanly.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in tests or build
