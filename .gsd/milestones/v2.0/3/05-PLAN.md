---
phase: 3
plan: "05"
wave: 4
depends_on:
  - "03"
  - "04"
files_modified:
  - warehouse_sim/frontend/src/components/WarehouseMap.tsx
  - warehouse_sim/frontend/src/App.tsx
  - warehouse_sim/frontend/src/components/__tests__/WarehouseMap.test.tsx
autonomous: true
gap_closure: false
must_haves:
  truths:
    - "WarehouseMap integrates all 5 color-coded Zones and 4 Corridors (5 directional lanes) on a responsive 1400x700 canvas."
    - "WarehouseMap connects to useSimStore and dispatches entity inspection selections."
    - "App.tsx renders the complete Digital Twin interface (ControlHeader + WarehouseMap + responsive canvas container)."
    - "All Vitest unit and component tests pass cleanly across the entire frontend."
    - "Production build (npm run build) compiles with zero TypeScript errors and bundles valid assets in warehouse_sim/frontend/dist/."
  artifacts:
    - "warehouse_sim/frontend/src/components/WarehouseMap.tsx"
    - "warehouse_sim/frontend/src/App.tsx"
    - "warehouse_sim/frontend/src/components/__tests__/WarehouseMap.test.tsx"
    - "warehouse_sim/frontend/dist/index.html"
---

# Plan 3.05: WarehouseMap Canvas Integration, App Assembly & Production Build Verification

## Objective
Assemble the complete Phase 3 Digital Twin by implementing `WarehouseMap.tsx` (coordinating all 5 color-coded Warehouse Zones and 4 Transport Corridors across 5 directional conveyor lanes on a responsive `1400px x 700px` canvas), wiring it into `App.tsx`, verifying full frontend test suites in Vitest, and executing a clean production bundle build (`npm run build`).

## Context
Load these files for context:
- .gsd/SPEC.md
- .gsd/ROADMAP.md
- .gsd/phases/3/RESEARCH.md
- Documentation/07_React_Frontend_and_Visualization.md
- warehouse_sim/frontend/src/types/warehouse.ts
- warehouse_sim/frontend/src/store/useSimStore.ts
- warehouse_sim/frontend/src/components/ControlHeader.tsx
- warehouse_sim/frontend/src/components/ZoneCard.tsx
- warehouse_sim/frontend/src/components/TransitCorridor.tsx

Key Architecture Decisions:
- **Canvas Viewport & Scaling:** `WarehouseMap` uses an SVG coordinate space with `viewBox="0 0 1400 700"` and CSS responsive scaling, allowing fluid display from 1080p desktop monitors up to 4K displays while maintaining crisp alignment.
- **Left-to-Right Topology:** Material flows left-to-right through the 5 zones: High Bay (`x: 20..220`), Corridor A forward/return (`x: 230..330`), Repacking (`x: 340..540`), Corridor B (`x: 550..650`), SCP Reserve (`x: 660..860`), Corridor C (`x: 870..970`), Picking (`x: 980..1180`), Corridor D (`x: 1190..1290`), Shipping Buffer (`x: 1300..1380`).
- **Phase 4 Readiness:** Entity click interactions on any station, LU, or zone dispatch `selectEntity(id, type)` into `useSimStore`, ready for `EntityInspector.tsx` in Phase 4.

## Tasks

<task type="auto">
  <name>WarehouseMap Canvas Implementation</name>
  <files>
    warehouse_sim/frontend/src/components/WarehouseMap.tsx
  </files>
  <action>
    Implement `warehouse_sim/frontend/src/components/WarehouseMap.tsx`:
    1. Structure & Layout:
       - Render SVG canvas + foreignObject / absolute overlay container with `viewBox="0 0 1400 700"`.
       - Dark grid pattern background (`#0B1120`, subtle slate grid lines).
    2. Zone Placements (left-to-right):
       - Zone 1 (High Bay Reserve): `x: 20`, `y: 40`, `width: 200`, `height: 620`.
       - Zone 2 (Repacking Stations): `x: 340`, `y: 40`, `width: 200`, `height: 620`.
       - Zone 3 (SCP Reserve): `x: 660`, `y: 40`, `width: 200`, `height: 620`.
       - Zone 4 (Picking Stations): `x: 980`, `y: 40`, `width: 200`, `height: 620`.
       - Zone 5 (Shipping Buffer): `x: 1290`, `y: 40`, `width: 90`, `height: 620`.
       - Wrap each in `<ZoneCard />` passing zone data and `selectEntity`.
    3. Corridor Placements & Conveyor Tracks:
       - Corridor A (`x: 220..340`):
         - Forward lane (`CORRIDOR_A_FORWARD`): `startY: 200`, `endY: 200`
         - Return lane (`CORRIDOR_A_RETURN`): `startY: 480`, `endY: 480`
       - Corridor B (`CORRIDOR_B`): `x: 540..660`, `startY: 340`, `endY: 340`
       - Corridor C (`CORRIDOR_C`): `x: 860..980`, `startY: 340`, `endY: 340`
       - Corridor D (`CORRIDOR_D`): `x: 1180..1290`, `startY: 340`, `endY: 340`
       - Wrap each in `<TransitCorridor />` with corresponding `corridorId`, telemetry, and coordinates.
    4. Integration with Store:
       - Reads `snapshot`, `speedMultiplier`, and `selectEntity` from `useSimStore`.
       - If snapshot is missing, renders placeholder skeleton frame.
       - Warehouse Status HUD overlay: active profile badge, sim time, total in-transit count across corridors, and high-speed aggregation status.

    AVOID: fixed pixel sizing that breaks viewport resizing; use SVG `viewBox` and responsive wrapper.
    USE: exact zone and corridor coordinate layout.
  </action>
  <verify>
    cd warehouse_sim/frontend && npx tsc --noEmit
  </verify>
  <done>
    `WarehouseMap.tsx` compiles with zero TypeScript errors and positions all 5 zones and 5 corridor lanes accurately.
  </done>
</task>

<task type="auto">
  <name>App Integration & WarehouseMap Vitest Tests</name>
  <files>
    warehouse_sim/frontend/src/App.tsx
    warehouse_sim/frontend/src/components/__tests__/WarehouseMap.test.tsx
  </files>
  <action>
    1. Update `warehouse_sim/frontend/src/App.tsx`:
       - Import and render `<WarehouseMap />` inside the main canvas container.
       - Ensure responsive container fits the viewport below `<ControlHeader />` while preserving slots for Phase 4 `ReplayTimeline` and `EntityInspector`.
    2. Write `src/components/__tests__/WarehouseMap.test.tsx`:
       - Mock sample `WarehouseSnapshotPayload` containing 5 zones, 5 corridors, and in-transit LUs.
       - Verify all 5 zones (`ZONE 1: HIGH BAY`, `ZONE 2: REPACKING`, `ZONE 3: SCP RESERVE`, `ZONE 4: PICKING`, `ZONE 5: SHIPPING`) are rendered.
       - Verify all 5 corridor lanes are rendered with their respective identifiers.
       - Verify clicking an LU token or station card invokes store `selectEntity`.
       - Verify map renders empty skeleton when snapshot is null.

    AVOID: brittle snapshot matching; test semantic DOM nodes and test-ids.
  </action>
  <verify>
    cd warehouse_sim/frontend && npx vitest run src/components/__tests__/WarehouseMap.test.tsx
  </verify>
  <done>
    `WarehouseMap` is integrated into `App.tsx`; Vitest tests pass verifying complete topology and interactions.
  </done>
</task>

<task type="auto">
  <name>Full Production Build & Test Suite Verification</name>
  <files>
    warehouse_sim/frontend/dist/index.html
  </files>
  <action>
    1. Run TypeScript type check across the entire frontend:
       `cd warehouse_sim/frontend && npx tsc --noEmit`
    2. Run the full frontend Vitest suite:
       `cd warehouse_sim/frontend && npx vitest run`
    3. Run the production Vite bundle build:
       `cd warehouse_sim/frontend && npm run build`
    4. Verify production output:
       - Confirm `warehouse_sim/frontend/dist/index.html` exists.
       - Confirm `warehouse_sim/frontend/dist/assets/` contains generated JS and CSS bundles.
    5. Verify Git hygiene:
       - Run `git status --porcelain` to ensure `node_modules/` and `warehouse_sim/frontend/dist/` are properly ignored by `.gitignore`.

    AVOID: skipping production build verification.
    USE: `npm run build` (`tsc && vite build`).
  </action>
  <verify>
    cd warehouse_sim/frontend && npx tsc --noEmit && npx vitest run && npm run build && test -f dist/index.html
  </verify>
  <done>
    TypeScript passes with 0 errors; full Vitest suite passes green; Vite bundles production assets cleanly into `dist/`; `.gitignore` protects repository from node_modules.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `WarehouseMap.tsx` integrates all 5 Zones and 4 Corridors (5 directional lanes) on the 1400x700 canvas.
- [ ] `App.tsx` renders the full Digital Twin application shell with `ControlHeader` and `WarehouseMap`.
- [ ] All unit and component tests across `warehouse_sim/frontend/` pass cleanly.
- [ ] `npm run build` succeeds, generating production bundles in `dist/`.
- [ ] `.gitignore` successfully excludes `node_modules/` and `warehouse_sim/frontend/dist/`.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] Production build succeeds with zero errors
