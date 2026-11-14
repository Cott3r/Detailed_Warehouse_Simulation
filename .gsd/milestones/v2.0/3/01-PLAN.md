---
phase: 3
plan: "01"
wave: 1
depends_on: []
files_modified:
  - .gitignore
  - warehouse_sim/frontend/package.json
  - warehouse_sim/frontend/tsconfig.json
  - warehouse_sim/frontend/tsconfig.node.json
  - warehouse_sim/frontend/vite.config.ts
  - warehouse_sim/frontend/tailwind.config.js
  - warehouse_sim/frontend/postcss.config.js
  - warehouse_sim/frontend/index.html
  - warehouse_sim/frontend/src/test/setup.ts
  - warehouse_sim/frontend/src/types/warehouse.ts
  - warehouse_sim/frontend/src/types/__tests__/warehouse.test.ts
autonomous: true
gap_closure: false
must_haves:
  truths:
    - "Vite, React 18, TypeScript, Tailwind CSS, Zustand, and Lucide React are configured in warehouse_sim/frontend/."
    - ".gitignore ignores node_modules/ and frontend dist/."
    - "TypeScript compilation passes cleanly with zero errors."
    - "types/warehouse.ts defines all domain enums, zone states, corridor telemetry, snapshot payload, and REST/WebSocket DTOs matching backend recorder.py and schemas.py."
  artifacts:
    - "warehouse_sim/frontend/package.json"
    - "warehouse_sim/frontend/vite.config.ts"
    - "warehouse_sim/frontend/src/types/warehouse.ts"
    - "warehouse_sim/frontend/src/types/__tests__/warehouse.test.ts"
---

# Plan 3.01: Frontend Scaffolding, Tooling Configuration & Warehouse TypeScript Data Contracts

## Objective
Initialize `warehouse_sim/frontend/` with React 18, TypeScript, Vite, Tailwind CSS, Zustand, and Lucide React, configure Vitest with jsdom for frontend testing, update `.gitignore` to prevent committing `node_modules/` or build artifacts, and implement the authoritative TypeScript data contracts in `src/types/warehouse.ts` mirroring backend models from `warehouse_sim/src/simulation/recorder.py` and `warehouse_sim/backend/schemas.py`.

## Context
Load these files for context:
- .gsd/SPEC.md
- .gsd/ROADMAP.md
- .gsd/phases/3/RESEARCH.md
- warehouse_sim/src/models.py
- warehouse_sim/src/simulation/recorder.py
- warehouse_sim/backend/schemas.py
- Documentation/07_React_Frontend_and_Visualization.md

Key Architecture Decisions:
- **Backend Model Authority:** Discrepancies between `Doc 07` and backend code are resolved in favor of `recorder.py` and `schemas.py`: e.g. `avg_cases_per_item` (not `avg_cases_per_sku`), `scp_reserve_utilization_pct` (not `utilization_pct`), `sample_lus` / `sample_trays` / `outbound_pallets` present on zone states, and `StationaryLUSummary` DTO.
- **Proxy Setup:** Vite dev server proxies `/api` and `/ws` to `http://127.0.0.1:8000` (IPv4 explicitly to avoid IPv6 `::1` resolution conflicts).
- **Test Isolation:** Frontend tests use Vitest + `@testing-library/react` + `jsdom`, isolated under `warehouse_sim/frontend/src/` to prevent pytest collisions.

## Tasks

<task type="auto">
  <name>Scaffold Frontend Project, Tooling & Update .gitignore</name>
  <files>
    .gitignore
    warehouse_sim/frontend/package.json
    warehouse_sim/frontend/tsconfig.json
    warehouse_sim/frontend/tsconfig.node.json
    warehouse_sim/frontend/vite.config.ts
    warehouse_sim/frontend/tailwind.config.js
    warehouse_sim/frontend/postcss.config.js
    warehouse_sim/frontend/index.html
    warehouse_sim/frontend/src/test/setup.ts
  </files>
  <action>
    1. Update `.gitignore`:
       Add `node_modules/` and `warehouse_sim/frontend/dist/` (alongside existing `dist/`).
    2. Create `warehouse_sim/frontend/package.json`:
       - Dependencies: `react@^18.3.1`, `react-dom@^18.3.1`, `zustand@^4.5.2`, `lucide-react@^0.359.0`
       - DevDependencies: `typescript@^5.4.2`, `@types/react@^18.2.66`, `@types/react-dom@^18.2.22`, `@vitejs/plugin-react@^4.2.1`, `vite@^5.1.6`, `tailwindcss@^3.4.1`, `postcss@^8.4.35`, `autoprefixer@^10.4.18`, `vitest@^1.4.0`, `@testing-library/react@^14.2.1`, `@testing-library/jest-dom@^6.4.2`, `jsdom@^24.0.0`
       - Scripts:
         - `"dev"`: `"vite"`
         - `"build"`: `"tsc && vite build"`
         - `"preview"`: `"vite preview"`
         - `"test"`: `"vitest run"`
         - `"test:watch"`: `"vitest"`
    3. Configure `tsconfig.json` & `tsconfig.node.json`:
       Target `ES2020`, module `ESNext`, `moduleResolution: "bundler"`, `jsx: "react-jsx"`, strict mode enabled, paths configured (`@/*` pointing to `./src/*`), and types including `vitest/globals`.
    4. Configure `vite.config.ts`:
       Enable React plugin, configure dev proxy for `/api` (target `http://127.0.0.1:8000`, `changeOrigin: true`) and `/ws` (target `ws://127.0.0.1:8000`, `ws: true`, `changeOrigin: true`). Configure `test: { globals: true, environment: 'jsdom', setupFiles: './src/test/setup.ts' }`.
    5. Configure `tailwind.config.js` & `postcss.config.js`:
       Tailwind content paths: `./index.html`, `./src/**/*.{js,ts,jsx,tsx}`. Extend theme with dark industrial colors (slate, emerald, amber, crimson, purple, teal) and font mono.
    6. Create `index.html`:
       Dark background `bg-slate-950 text-slate-100`, meta viewport, title `"Warehouse Digital Twin — SCP Simulation"`, mounting script `/src/main.tsx`.
    7. Create `src/test/setup.ts`:
       Import `@testing-library/jest-dom/vitest`.
    8. Install dependencies:
       Run `cd warehouse_sim/frontend && npm install`.

    AVOID: using `pnpm` or `yarn` (not installed on host). Use `npm` (`v11.13.0`).
    USE: Node 24 and npm to install cleanly into `warehouse_sim/frontend/node_modules/`.
  </action>
  <verify>
    cd warehouse_sim/frontend && npm list react zustand lucide-react vite vitest && npx tsc --noEmit
  </verify>
  <done>
    `package.json` installed cleanly; `.gitignore` includes `node_modules/`; `vite.config.ts` has dev proxy and vitest test config; `npx tsc --noEmit` validates tsconfig.
  </done>
</task>

<task type="auto">
  <name>Authoritative TypeScript Data Contracts (types/warehouse.ts)</name>
  <files>
    warehouse_sim/frontend/src/types/warehouse.ts
    warehouse_sim/frontend/src/types/__tests__/warehouse.test.ts
  </files>
  <action>
    Implement all TypeScript domain models, enums, payload DTOs, and request/response types in `warehouse_sim/frontend/src/types/warehouse.ts`:
    1. Enums / String Literals:
       - `LoadingAidType = 'PALLET' | 'TRAY'`
       - `StationType = 'REPACKING' | 'PICKING'`
       - `OperatorType = 'ROBOT' | 'WORKER'`
       - `SimulationRunStatus = 'INITIALIZED' | 'RUNNING' | 'PAUSED' | 'SAVED' | 'COMPLETED'`
       - `StationVisualStatus = 'IDLE' | 'WAITING_FOR_LU' | 'REPACKING' | 'PICKING' | 'BLOCKED_BY_RESERVE_CAPACITY'`
       - `CorridorId = 'CORRIDOR_A_FORWARD' | 'CORRIDOR_A_RETURN' | 'CORRIDOR_B' | 'CORRIDOR_C' | 'CORRIDOR_D'`
       - `CheckpointType = 'GENESIS' | 'AUTO' | 'MANUAL'`
       - `HealthLevel = 'EMERALD' | 'AMBER' | 'CRIMSON'`
       - `SimMode = 'LIVE' | 'REPLAY'`
       - `EntityType = 'LU' | 'STATION' | 'ZONE' | 'RPO' | 'PIO' | 'TPO'`
    2. Telemetry & Entity DTOs:
       - `SKUBreakdownItem`: `item_id: string`, `item_number: string`, `item_name: string`, `abc_class: 'A' | 'B' | 'C'`, `pallet_count: number`, `full_pallet_count: number`, `partial_pallet_count: number`, `total_cases: number`
       - `StationaryLUSummary`: `lu_id: string`, `lu_barcode: string`, `loading_aid_type: LoadingAidType`, `is_full_pallet: boolean`, `is_homogeneous: boolean`, `is_robot_compatible: boolean`, `item_number: string`, `pkv_code: string`, `cubature_name: string`, `quantity_cases: number`, `quantity_layers: number`, `current_load_volume_m3: number`, `max_load_volume_m3: number`, `allocated_order_number?: string | null`, `enter_sim_time: number`
       - `InTransitLU`: `lu_id: string`, `lu_barcode: string`, `tpo_id: string`, `tpo_number: string`, `related_order_number?: string | null`, `loading_aid_type: LoadingAidType`, `is_full_pallet: boolean`, `is_homogeneous: boolean`, `item_number: string`, `pkv_code: string`, `quantity_cases: number`, `quantity_layers: number`, `corridor_id: CorridorId`, `source_zone: string`, `target_zone: string`, `start_sim_time: number`, `end_sim_time: number`, `progress: number`
       - `CorridorTelemetry`: `corridor_id: CorridorId`, `source_zone: string`, `target_zone: string`, `direction: 'FORWARD' | 'RETURN' | 'UNIDIRECTIONAL'`, `loading_aid_type: LoadingAidType`, `active_transit_count: number`, `flow_rate_lus_per_min: number`, `high_speed_aggregated_mode: boolean`, `in_transit_lus: InTransitLU[]`
       - `StationCardState`: `station_id: string`, `station_code: string`, `station_type: StationType`, `operator_type: OperatorType`, `status: StationVisualStatus`, `active_order_id?: string | null`, `active_order_number?: string | null`, `current_lu_id?: string | null`, `current_lu_barcode?: string | null`, `progress_completed: number`, `progress_total: number`, `progress_pct: number`, `planned_start_time?: number | null`, `latest_finish_time?: number | null`, `staging_countdown_s?: number | null`
    3. Zone States & Snapshot Payload:
       - `HighBayZoneState`: `zone_id: 'ZONE_1_HIGH_BAY'`, `total_pallets: number`, `full_pallets_count: number`, `partial_pallets_count: number`, `total_cases: number`, `sku_breakdown: SKUBreakdownItem[]`, `sample_lus: StationaryLUSummary[]`
       - `SCPReserveZoneState`: `zone_id: 'ZONE_3_SCP_RESERVE'`, `current_trays: number`, `inbound_reserved_trays: number`, `max_trays: number`, `utilization_pct: number`, `hours_of_supply: number`, `target_hours_of_supply: number`, `health_level: HealthLevel`, `sku_tray_counts: Record<string, number>`, `sample_trays: StationaryLUSummary[]`
       - `ShippingBufferZoneState`: `zone_id: 'ZONE_5_SHIPPING_BUFFER'`, `completed_pallets_count: number`, `total_cases_shipped: number`, `on_time_pct: number`, `outbound_pallets: StationaryLUSummary[]`
       - `WarehouseSnapshotPayload`: `profile_id: string`, `profile_name: string`, `state_id: string`, `state_name: string`, `mode: SimMode`, `run_status: SimulationRunStatus`, `sim_time: number`, `sim_time_formatted: string`, `speed_multiplier: number`, `high_speed_aggregation_active: boolean`, `high_bay_zone: HighBayZoneState`, `repacking_stations: StationCardState[]`, `scp_reserve_zone: SCPReserveZoneState`, `picking_stations: StationCardState[]`, `shipping_buffer_zone: ShippingBufferZoneState`, `corridors: Record<CorridorId, CorridorTelemetry>`
    4. REST & WebSocket DTOs:
       - `CheckpointSummaryDTO`: `{ checkpoint_id: string; active_state_id: string; snapshot_state_id: string; checkpoint_name: string; checkpoint_type: CheckpointType; sim_time: number; event_seq_at_snapshot: number; state_digest: string; created_at: string }`
       - `SavedStateItem`: `{ state_id: string; state_name: string; sim_time: number; status: SimulationRunStatus; created_at: string; updated_at: string; checkpoints: CheckpointSummaryDTO[] }`
       - `ProfileWithStatesDTO`: `{ profile_name: string; config_yaml?: string | null; saved_states: SavedStateItem[] }`
       - `LoadProfileRequest`: `{ profile_name: string; yaml_path?: string | null; state_id?: string | null; new_state_name?: string | null }`
       - `SimulationControlRequest`: `{ action: 'start' | 'pause' | 'resume' | 'step' | 'save_state' | 'set_speed' | 'rewind' | 'restart'; speed?: number; step_seconds?: number; checkpoint_name?: string; target_sim_time?: number }`
       - `GenerateOrdersRequest`: `{ count: number; avg_items_needed?: number; simultaneous_items_picked?: number; avg_cases_per_item?: number }`
       - `GenerateOrdersResponse`: `{ generated_count: number; pio_numbers: string[]; snapshot: WarehouseSnapshotPayload }`
       - `TimelinePoint`: `{ sim_time: number; scp_reserve_trays: number; scp_reserve_utilization_pct: number; hours_of_supply: number }`
       - `TimelineEventMarker`: `{ sim_time: number; marker_type: 'CHECKPOINT' | 'CAPACITY_BOTTLENECK' | 'PIO_WAVE'; label: string }`
       - `TimelineResponse`: `{ profile_id: string; state_id: string; min_sim_time: number; max_sim_time: number; current_sim_time: number; max_trays: number; target_hours_of_supply: number; series: TimelinePoint[]; markers: TimelineEventMarker[] }`
       - `EntityInspectorDetail`: `{ entity_id: string; entity_type: EntityType; name: string; status?: string | null; general_info: Record<string, unknown>; packaging_version?: Record<string, unknown> | null; cubature?: Record<string, unknown> | null; order_lineage?: Record<string, unknown> | null; items?: Array<Record<string, unknown>> | null; raw_data?: Record<string, unknown> | null }`
       - `WSClientCommand`: `{ action: 'set_speed' | 'pause' | 'resume' | 'start' | 'step' | 'scrub'; speed?: number; step_seconds?: number; sim_time?: number }`
       - `WSErrorFrame`: `{ type: 'error'; message: string }`
    5. Write `src/types/__tests__/warehouse.test.ts`:
       Construct sample `WarehouseSnapshotPayload`, `TimelineResponse`, and `SimulationControlRequest` instances, asserting types and checking that discriminators function as expected.

    AVOID: using `avg_cases_per_sku` (the backend uses `avg_cases_per_item`).
    AVOID: using `utilization_pct` in `TimelinePoint` (backend uses `scp_reserve_utilization_pct`).
  </action>
  <verify>
    cd warehouse_sim/frontend && npx tsc --noEmit && npx vitest run src/types/__tests__/warehouse.test.ts
  </verify>
  <done>
    `warehouse.ts` exports all domain models, enums, and wire contracts without any TypeScript compiler errors; `warehouse.test.ts` passes.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `warehouse_sim/frontend/` exists with initialized `package.json`, `tsconfig.json`, `vite.config.ts`, and `tailwind.config.js`.
- [ ] `.gitignore` contains `node_modules/` and `warehouse_sim/frontend/dist/`.
- [ ] `src/types/warehouse.ts` matches backend `recorder.py` and `schemas.py` contracts exactly.
- [ ] `npx tsc --noEmit` and `npx vitest run` pass cleanly in `warehouse_sim/frontend/`.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No git tracking of `node_modules`
