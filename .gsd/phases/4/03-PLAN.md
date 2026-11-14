---
phase: 4
plan: "03"
wave: 2
depends_on: ["01"]
files_modified:
  - warehouse_sim/frontend/src/components/EntityInspector.tsx
  - warehouse_sim/frontend/src/components/__tests__/EntityInspector.test.tsx
autonomous: true
gap_closure: false
must_haves:
  truths:
    - "EntityInspector renders deep attributes for LU, STATION, ZONE, RPO, PIO, and TPO entities."
    - "Loading skeleton displays while fetching entity details and error view handles failures with retry."
    - "Packaging specifications, cubature limits, and item SKU tables render when available."
    - "Clicking related order or entity identifiers triggers drill-down navigation via selectEntity."
    - "Close button clears selection via clearSelectedEntity."
  artifacts:
    - "warehouse_sim/frontend/src/components/EntityInspector.tsx"
    - "warehouse_sim/frontend/src/components/__tests__/EntityInspector.test.tsx"
---

# Plan 4.03: Deep Entity Inspector Drawer (`EntityInspector.tsx`)

## Objective
Implement `EntityInspector.tsx` slide-over drawer providing deep attribute inspection, packaging specs, cubature limits, order lineage, SKU breakdown, and interactive drill-down navigation across all 6 entity types (`LU`, `STATION`, `ZONE`, `RPO`, `PIO`, `TPO`).

## Context
Load these files for context:
- .gsd/SPEC.md
- .gsd/ROADMAP.md
- .gsd/phases/4/RESEARCH.md
- warehouse_sim/backend/schemas.py
- warehouse_sim/backend/runtime.py
- warehouse_sim/frontend/src/types/warehouse.ts
- warehouse_sim/frontend/src/store/useSimStore.ts
- Documentation/07_React_Frontend_and_Visualization.md

Key Architecture Decisions:
- **Comprehensive Entity Coverage:** Handles all 6 entity types returned by `/api/simulation/{profile_id}/entities/{entity_id}`:
  1. `LU`: Barcode, loading aid type, transit route/location, homogeneous/robot-compatible pills, packaging version specs, cubature limits with utilization bar, item SKUs table, and decommissioned status badge.
  2. `STATION`: Station code, operator type, status (BUSY/IDLE), processing times, active order card, current LU barcode.
  3. `PIO`: Order number, status, target station, target cubature, order lines table (required, allocated, picked), scheduled vs actual start/finish timestamps.
  4. `RPO`: Order number, item SKU, PKV specs, layers to repack, yield cases, source LU barcode, target station.
  5. `TPO`: TPO number, LU barcode, transit source -> target, priority, transit duration, release/arrival times.
  6. `ZONE`: Area name, area type, max capacity, unit count, reserved count.
- **Interactive Drill-Down Navigation:** Related IDs (such as `active_order_id`, `current_lu_id`, `in_transit_tpo_id`, `related_rpo_id`, `related_pio_id`) are rendered as clickable buttons that invoke `selectEntity(id, type)`, enabling frictionless investigation of upstream and downstream flows.

## Tasks

<task type="auto">
  <name>Implement EntityInspector Component</name>
  <files>
    warehouse_sim/frontend/src/components/EntityInspector.tsx
  </files>
  <action>
    Create `warehouse_sim/frontend/src/components/EntityInspector.tsx`:
    1. Hook into Zustand store:
       - `selectedEntityId`, `selectedEntityType`, `selectedEntityDetail`, `isLoadingEntityDetail`, `lastError`.
       - Actions: `selectEntity`, `clearSelectedEntity`.
    2. Guard / Empty state:
       - If `!selectedEntityId`, return `null` (or empty drawer container).
    3. Drawer Shell:
       - Container: `flex flex-col h-full w-full bg-slate-900 text-slate-100 divide-y divide-slate-800 select-text overflow-hidden`.
       - Header:
         - Entity Type badge with distinct color:
           - `LU`: `bg-sky-950 text-sky-400 border border-sky-800`
           - `STATION`: `bg-purple-950 text-purple-400 border border-purple-800`
           - `ZONE`: `bg-emerald-950 text-emerald-400 border border-emerald-800`
           - `RPO`: `bg-amber-950 text-amber-400 border border-amber-800`
           - `PIO`: `bg-teal-950 text-teal-400 border border-teal-800`
           - `TPO`: `bg-indigo-950 text-indigo-400 border border-indigo-800`
         - Title: `selectedEntityDetail?.name ?? selectedEntityId` with copy button.
         - Status badge if present (`BUSY`, `IDLE`, `IN_TRANSIT`, `DECOMMISSIONED`, `COMPLETED`, `ALLOCATED`).
         - Close button: `X` icon with `aria-label="Close Inspector"` calling `clearSelectedEntity()`.
    4. State Views:
       - If `isLoadingEntityDetail`: render industrial skeleton loader with animated pulsing lines.
       - If `lastError`: render error banner with "Retry" button calling `selectEntity(selectedEntityId, selectedEntityType!)`.
    5. Detail Body (scrollable `overflow-y-auto p-4 space-y-4`):
       - **General Info Section**:
         - Key-value attributes from `general_info` (Barcode, Loading Aid, Current Station/Area, Homogeneous / Robot-compatible pills, Current TPO, Route `source_zone -> target_zone`, Sim time).
       - **Packaging Specifications (`packaging_version`)**:
         - Rendered if present: PKV Code, Description, Cases per layer, Layers per pallet, Total cases, Case weight (kg), Dimensions ($L \times W \times H$ m), Volume ($\text{m}^3$).
       - **Cubature Utilization (`cubature`)**:
         - Rendered if present: Max load volume ($\text{m}^3$), Max total volume ($\text{m}^3$), Max weight (kg), Current load volume ($\text{m}^3$), and utilization progress bar.
       - **Order Lineage & Schedule (`order_lineage`)**:
         - Active / parent order card with drill-down button `onClick={() => selectEntity(String(lineage.order_id || lineage.order_number), lineage.order_type as EntityType)}`.
         - Clickable links for `current_lu_id`, `in_transit_tpo_id`, `related_rpo_id`, `related_pio_id`.
         - Timing timestamps: `planned_start_time`, `planned_finish_time`, `latest_finish_time`, `actual_start_time`, `actual_finish_time`.
       - **Item SKUs / Order Lines (`items`)**:
         - Rendered if present: Table or cards with `item_number`, `pkv_code`, `case_quantity`, `layer_quantity` (for LUs) or `line_sequence`, `item_number`, `cases_required`, `cases_allocated_in_reserve`, `cases_picked` (for PIOs).
       - **Raw Data Inspector**:
         - Collapsible `<details className="group">` with `<summary>` "Raw Data", formatted JSON in `<pre className="text-[10px] font-mono text-slate-400 bg-slate-950 p-2 rounded overflow-x-auto">`.
    AVOID: crashing on missing optional fields; use optional chaining and null fallbacks.
    USE: Lucide React icons (`Box`, `Cpu`, `Layers`, `Scale`, `Calendar`, `ChevronDown`, `ExternalLink`, `X`).
  </action>
  <verify>
    cd warehouse_sim/frontend && ./node_modules/.bin/tsc --noEmit
  </verify>
  <done>
    EntityInspector.tsx compiles cleanly with zero TypeScript errors.
  </done>
</task>

<task type="auto">
  <name>Create Vitest Unit Tests for EntityInspector</name>
  <files>
    warehouse_sim/frontend/src/components/__tests__/EntityInspector.test.tsx
  </files>
  <action>
    Create `warehouse_sim/frontend/src/components/__tests__/EntityInspector.test.tsx` using `@testing-library/react`:
    1. `test_inspector_renders_empty_when_no_entity_selected`: asserts null / empty when `selectedEntityId: null`.
    2. `test_inspector_renders_loading_skeleton`: asserts loading indicator when `isLoadingEntityDetail: true`.
    3. `test_inspector_renders_error_with_retry`: asserts error message and retry button when `lastError` is set.
    4. `test_inspector_renders_lu_detail`: provides mock `EntityInspectorDetail` with `entity_type: 'LU'`, packaging specs, cubature, and items; verifies PKV code, dimensions, cubature utilization, and item lines render.
    5. `test_inspector_renders_station_detail`: provides mock `EntityInspectorDetail` with `entity_type: 'STATION'`, status `BUSY`, and active RPO; verifies station code and active order link render.
    6. `test_inspector_drill_down_navigation`: clicks active order button in station/LU detail, asserts `selectEntity` is called with the order ID and type.
    7. `test_inspector_close_action`: clicks Close button (`X`), asserts `clearSelectedEntity` is called.
    AVOID: hardcoding fragile DOM selectors; query by testid, role, or text.
    USE: Zustand `useSimStore.setState` in `beforeEach`.
  </action>
  <verify>
    cd warehouse_sim/frontend && ./node_modules/.bin/vitest run src/components/__tests__/EntityInspector.test.tsx
  </verify>
  <done>
    All EntityInspector tests pass, verifying rendering across entity types, loading/error states, drill-down cross-links, and drawer dismissal.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `EntityInspector` renders packaging, cubature, items, and lineage when present.
- [ ] Drill-down cross-links dispatch `selectEntity` with related entity ID and type.
- [ ] Loading skeleton and error retry are rendered during fetch states.
- [ ] Close button calls `clearSelectedEntity`.
- [ ] All unit tests pass with zero TypeScript errors.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in existing frontend tests
