---
phase: 4
plan: "05"
wave: 3
depends_on: ["02", "03", "04"]
files_modified:
  - warehouse_sim/frontend/src/App.tsx
  - warehouse_sim/frontend/src/components/ZoneCard.tsx
  - warehouse_sim/frontend/src/__tests__/App.test.tsx
  - warehouse_sim/tests/test_e2e_digital_twin.py
autonomous: true
gap_closure: false
must_haves:
  truths:
    - "EntityInspector mounts inside #entity-inspector-slot and expands smoothly when an entity is selected."
    - "ReplayTimeline mounts inside #replay-timeline-slot and scrubs historical states."
    - "OrderGeneratorModal mounts and opens when isOrderModalOpen is true."
    - "App.test.tsx preserves all Phase 3 layout contracts while testing inspector, timeline, and modal integration."
    - "test_e2e_digital_twin.py verifies 10,000x streaming, historical scrubbing, order generation, deep inspection, and rewind."
    - "All frontend unit tests, TypeScript check, production build, and backend test suites pass with zero errors."
  artifacts:
    - "warehouse_sim/frontend/src/App.tsx"
    - "warehouse_sim/frontend/src/__tests__/App.test.tsx"
    - "warehouse_sim/tests/test_e2e_digital_twin.py"
---

# Plan 4.05: App Shell Integration & Full-Stack E2E Verification

## Objective
Mount and assemble the complete Digital Twin application shell in `App.tsx` (preserving existing test contracts on `#entity-inspector-slot` and `#replay-timeline-slot`), implement the comprehensive full-stack E2E test suite in Python/FastAPI (`test_e2e_digital_twin.py`), and execute the final multi-layer verification suite (TypeScript, Vitest, and pytest).

## Context
Load these files for context:
- .gsd/SPEC.md
- .gsd/ROADMAP.md
- .gsd/phases/4/RESEARCH.md
- warehouse_sim/frontend/src/App.tsx
- warehouse_sim/frontend/src/__tests__/App.test.tsx
- warehouse_sim/frontend/src/components/EntityInspector.tsx
- warehouse_sim/frontend/src/components/ReplayTimeline.tsx
- warehouse_sim/frontend/src/components/OrderGeneratorModal.tsx
- warehouse_sim/backend/main.py
- warehouse_sim/tests/test_api_routes.py
- warehouse_sim/tests/test_api_websocket.py

Key Architecture Decisions:
- **Contract Preservation:** In `App.tsx`, the `<aside id="entity-inspector-slot" data-testid="entity-inspector-slot">` and `<footer id="replay-timeline-slot" data-testid="replay-timeline-slot">` element IDs and test IDs must be preserved exactly, as required by existing tests (`App.test.tsx:138-139`).
- **Dynamic Drawer Width:** When `selectedEntityId !== null`, `#entity-inspector-slot` transitions from `w-0` to `w-96`, revealing `<EntityInspector />`.
- **E2E Backend Suite:** `test_e2e_digital_twin.py` runs through the full system lifecycle against a temporary SQLite database: configuration load, 10,000x WebSocket streaming cadence (20–35 Hz, <64 KB frames), runtime order generation overrides, timeline sparkline data, historical scrubbing with mid-corridor LUs (`0.0 < progress < 1.0`), deep entity inspection across all 6 entity types, and deterministic rewind state parity.

## Tasks

<task type="auto">
  <name>Mount Inspector, Timeline, and Modal in App Shell and Update App Tests</name>
  <files>
    warehouse_sim/frontend/src/App.tsx
    warehouse_sim/frontend/src/components/ZoneCard.tsx
    warehouse_sim/frontend/src/__tests__/App.test.tsx
  </files>
  <action>
    1. In `warehouse_sim/frontend/src/App.tsx`:
       - Import `EntityInspector` from `./components/EntityInspector`.
       - Import `ReplayTimeline` from `./components/ReplayTimeline`.
       - Import `OrderGeneratorModal` from `./components/OrderGeneratorModal`.
       - Read `selectedEntityId` from `useSimStore()`.
       - Inside `<aside id="entity-inspector-slot" data-testid="entity-inspector-slot" ...>`:
         - Set dynamic className: `${selectedEntityId ? 'w-96' : 'w-0'} overflow-hidden transition-all duration-200 bg-slate-900 border-l border-slate-800 shrink-0`.
         - Render `<EntityInspector />`.
       - Inside `<footer id="replay-timeline-slot" data-testid="replay-timeline-slot" ...>`:
         - Render `<ReplayTimeline />`.
       - In root JSX container:
         - Render `<OrderGeneratorModal />`.
    2. In `warehouse_sim/frontend/src/components/ZoneCard.tsx`:
       - Allow clicking Zone 1, Zone 3, and Zone 5 header cards to call `onSelectEntity?.(zone_id, 'ZONE')`.
    3. In `warehouse_sim/frontend/src/__tests__/App.test.tsx`:
       - Preserve existing assertions for `#entity-inspector-slot` and `#replay-timeline-slot`.
       - Add integration test cases:
         - When `selectedEntityId` is set, inspector drawer expands to `w-96` and displays entity details.
         - When `isOrderModalOpen` is true, `OrderGeneratorModal` dialog is rendered in DOM.
         - `ReplayTimeline` is rendered inside `replay-timeline-slot`.
    AVOID: removing or renaming `entity-inspector-slot` or `replay-timeline-slot` attributes.
    USE: dynamic width classes on the existing `<aside>` slot element.
  </action>
  <verify>
    cd warehouse_sim/frontend && ./node_modules/.bin/vitest run src/__tests__/App.test.tsx
  </verify>
  <done>
    All App.test.tsx tests pass, confirming successful mounting of Inspector, Timeline, and Modal within the application shell.
  </done>
</task>

<task type="auto">
  <name>Implement Full-Stack FastAPI & WebSocket E2E Test Suite</name>
  <files>
    warehouse_sim/tests/test_e2e_digital_twin.py
  </files>
  <action>
    Create `warehouse_sim/tests/test_e2e_digital_twin.py`:
    1. Test fixture setting up `create_app(db_url=f"sqlite:///{tmp_path / 'e2e_warehouse.db'}")` with Starlette `TestClient`.
    2. Write end-to-end integration test functions:
       - `test_e2e_10000x_streaming_and_cadence`:
         - Loads `default_warehouse` profile.
         - Connects to `/ws/simulation/default_warehouse`.
         - Sends `set_speed` (10000.0) and `start` commands.
         - Reads frames over a 1.0 second wall-clock window: verifies frame count is 20–35 frames/sec, `high_speed_aggregation_active == True`, corridor token caps are respected, frame size < 64 KB, and `sim_time` advances.
         - Sends `pause` command in finally block.
       - `test_e2e_order_generation_with_runtime_overrides`:
         - Sends POST `/api/simulation/default_warehouse/orders/generate` with `{ count: 4, avg_items_needed: 3.5, simultaneous_items_picked: 2, avg_cases_per_item: 2.0 }`.
         - Verifies 200 response with `generated_count == 4`, 4 PIO numbers returned, and snapshot updated.
         - Checks GET `/timeline` returns `series` points and `markers`.
       - `test_e2e_historical_scrubbing_and_progress`:
         - Steps simulation forward to create material in transit.
         - Sends WS `{"action": "scrub", "sim_time": T}` and GET `/state?sim_time=T`.
         - Verifies snapshot has `mode == "REPLAY"`, `sim_time == T`, and in-transit LUs have valid `0.0 <= progress <= 1.0`.
         - Sends WS `{"action": "live"}`, verifies received snapshot has `mode == "LIVE"` and streaming resumes.
       - `test_e2e_deep_entity_inspection`:
         - Inspects `STATION` (e.g. `RS-ROBOT-01` or `PS-ROBOT-01`).
         - Inspects `LU` (by barcode).
         - Inspects `PIO` (by pio_number).
         - Inspects `ZONE` (by `ZONE_1_HIGH_BAY` and `ZONE_3_SCP_RESERVE`).
         - Asserts 200 responses with expected packaging specs, cubature limits, lineage, and items.
         - Asserts 404 for unknown entity ID.
       - `test_e2e_deterministic_rewind`:
         - Saves checkpoint `CP_E2E` at $T_1$.
         - Runs simulation forward to $T_2$.
         - Calls POST `/control` with `{ action: "rewind", target_sim_time: T_1 }`.
         - Verifies `sim_time == T_1`, mode is `LIVE`, and state digest matches pre-rewind state.
    AVOID: writing to `warehouse_sim/data/warehouse_sim.db`; always use isolated `tmp_path`.
    USE: Starlette `TestClient` and `TestClient.websocket_connect`.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_e2e_digital_twin.py
  </verify>
  <done>
    Full-stack E2E pytest suite passes with 100% assertions satisfied.
  </done>
</task>

<task type="auto">
  <name>Execute Multi-Layer Full-Stack Verification</name>
  <files>
    warehouse_sim/frontend/package.json
  </files>
  <action>
    Run the complete multi-layer verification suite across the entire project:
    1. Frontend TypeScript compiler check:
       `cd warehouse_sim/frontend && ./node_modules/.bin/tsc --noEmit`
    2. Frontend Vitest unit and integration test suite:
       `cd warehouse_sim/frontend && ./node_modules/.bin/vitest run`
    3. Frontend production build:
       `cd warehouse_sim/frontend && ./node_modules/.bin/vite build`
    4. Backend targeted API, WebSocket, and E2E pytest suite:
       `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_api_routes.py warehouse_sim/tests/test_api_websocket.py warehouse_sim/tests/test_e2e_digital_twin.py`
    AVOID: skipping any layer of the verification stack.
    USE: absolute or relative path to project venv and node_modules binaries.
  </action>
  <verify>
    cd warehouse_sim/frontend && ./node_modules/.bin/tsc --noEmit && ./node_modules/.bin/vitest run && ./node_modules/.bin/vite build
  </verify>
  <done>
    TypeScript passes with zero errors, all Vitest test suites pass, production bundle compiles cleanly, and all backend test suites pass.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `EntityInspector` renders inside `#entity-inspector-slot` when an entity is selected.
- [ ] `ReplayTimeline` renders inside `#replay-timeline-slot` and scrubs historical frames.
- [ ] `OrderGeneratorModal` opens when `isOrderModalOpen` is true and generates orders on demand.
- [ ] Full-stack E2E tests verify 10,000x streaming, historical replay, inspection, order generation, and deterministic rewind.
- [ ] Complete frontend test suite and backend test suites pass cleanly.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in existing simulation or frontend tests
