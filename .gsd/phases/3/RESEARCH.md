# Phase 3 Research — React Digital Twin Core Map, Live Stream & Zone/Corridor Visualization

> **Phase:** 3 (`v2.0` — React Digital Twin Core Map, Live Stream & Zone/Corridor Visualization)
> **Discovery Level:** 2
> **Date:** 2026-11-14

---

## 1. Environment, Tooling & Existing Frontend Status

- **Node.js & Package Managers:**
  - `node`: `v24.16.0` (`/home/astegger/.nvm/versions/node/v24.16.0/bin/node`)
  - `npm`: `11.13.0` (registry reachable: `npm ping` succeeded in `263ms`)
  - `npx`: available at `/home/astegger/.nvm/versions/node/v24.16.0/bin/npx`
  - `pnpm` / `yarn`: not installed
- **Browser / Testing Tools:**
  - `/usr/bin/google-chrome` is installed; `playwright` is not globally installed.
  - Vitest + `@testing-library/react` + `jsdom` will need to be installed in `warehouse_sim/frontend/package.json` `devDependencies` during Phase 3 scaffolding.
- **Existing Frontend State:**
  - `warehouse_sim/frontend/` **does not exist yet** (`ls -la warehouse_sim/` shows `backend/`, `config/`, `data/`, `src/`, `tests/`, `__init__.py`, `main.py`, `requirements.txt`).
  - `.gitignore` (`.gitignore:1-48`) ignores `dist/` (line 9) and `.pytest_cache/` (line 46), **but does not yet ignore `node_modules/`**. Phase 3 must add `node_modules/` (and optionally `warehouse_sim/frontend/dist/`) to `.gitignore` so npm dependencies are never tracked.

---

## 2. Phase 3 vs. Phase 4 Scope & Specification Breakdown

### Phase Boundary (`.gsd/ROADMAP.md:29-35`)
- **Phase 3 (In Scope):**
  1. Scaffold `warehouse_sim/frontend/` with Vite + React 18 + TypeScript + Tailwind CSS + Zustand + Lucide React.
  2. Data contracts & transport: `src/types/warehouse.ts`, `src/services/api.ts`, `src/services/websocket.ts` (with exponential backoff auto-reconnect: `1s`, `2s`, `5s` per `Documentation/07_React_Frontend_and_Visualization.md:298`).
  3. Global store: `src/store/useSimStore.ts`.
  4. Core UI components:
     - `ControlHeader.tsx` (`Documentation/07:221-227`)
     - `WarehouseMap.tsx` (`Documentation/07:228-238`)
     - `ZoneCard.tsx` (`Documentation/07:254-259`)
     - `TransitCorridor.tsx` (`Documentation/07:247-253`)
- **Phase 4 (Out of Scope for Phase 3 implementation, keep hooks ready in `useSimStore`):**
  - `ReplayTimeline.tsx` (interactive timeline slider, SVG sparkline for SCP Reserve Utilization % & Hours of Supply, event markers, multi-speed `0.5x`–`100x` historical playback; `Documentation/07:260-264`).
  - `EntityInspector.tsx` (right-hand slide-over drawer for LU, Station, Zone, RPO, PIO, TPO; `Documentation/07:265-267`).
  - `OrderGeneratorModal.tsx` (runtime PIO wave generator modal; `Documentation/07:268-270`).
  - Full-stack E2E verification across live `10,000x` streaming, scrubbing, and rewind.
- **Design Hook for Phase 4 Compatibility:**
  - `useSimStore.ts` should include the Phase 3 & 4 state slices (`mode`, `selectedEntity`, `isOrderModalOpen`, `timelineBounds`, `timelineSeries`, `replaySimTime`, actions `setMode`, `selectEntity`, `openOrderModal`, `scrubToTime`) or cleanly typed stubs so `ControlHeader`, `WarehouseMap`, `ZoneCard`, and `TransitCorridor` can wire click/toggle handlers in Phase 3 without needing refactors in Phase 4 (`Documentation/07:184-216`).

### Component & Visual Encoding Specifications (`Documentation/07_React_Frontend_and_Visualization.md`)
- **Dark Industrial HMI Theme & Layout (`Documentation/07:37-52, 228-285`):**
  - **`ControlHeader.tsx` (`Documentation/07:221-227`):**
    - Profile / Saved State selector dropdown (`profiles` from `GET /api/profiles`).
    - `"Save Current State"` button prompting for checkpoint name -> `POST /api/simulation/{profile_id}/control` (`action: "save_state"`).
    - Mode Toggle Switch between **LIVE STREAM** (green pulsing indicator + connection status) and **REPLAY SCRUBBER** (amber filmstrip badge).
    - Speed Selector buttons: `1x`, `10x`, `100x`, `1,000x`, `10,000x` (with active highlight). Note backend accepts `[0.1, 10000.0]` (`warehouse_sim/src/simulation/clock.py:69`).
    - Playback Controls: Play (`start` if `INITIALIZED` or `resume` if `PAUSED` — both call `SimulationManager.start()` on backend `warehouse_sim/src/services/sim_service.py:698-770`), Pause (`pause`), Step Forward (`step` with `+10s` / `+60s`, disabled or paused first if `RUNNING` to avoid HTTP `409`).
    - `"Generate Picking Orders"` button opening `OrderGeneratorModal` (`openOrderModal(true)`).
    - Reconnecting warning banner when WebSocket drops (`!isConnected && snapshot !== null`): amber banner `"Reconnecting to simulation engine..."` preserving last known snapshot (`Documentation/07:298`).
  - **`WarehouseMap.tsx` (`Documentation/07:228-238`):**
    - Responsive dark SVG + HTML overlay canvas (`1400px x 700px` `viewBox="0 0 1400 700"` with CSS scaling), 5 Zones + 4 Corridors (5 directional lanes) arranged left-to-right:
      1. **Left — Zone 1: High Bay Reserve** (`ZONE_1_HIGH_BAY`): Slate/Navy `#0F172A` / `#1E293B`, Sky accent `#38BDF8`.
      2. **Between Z1 & Z2 — Corridor A**: Bi-directional Pallet conveyor (`CORRIDOR_A_FORWARD` `#0284C7`, `CORRIDOR_A_RETURN` `#0EA5E9`).
      3. **Middle-Left — Zone 2: Repacking Stations**: Deep Amber `#451A03` / `#78350F`, Amber border `#F59E0B`.
      4. **Between Z2 & Z3 — Corridor B** (`CORRIDOR_B`): Unidirectional Tray conveyor `#10B981`.
      5. **Center — Zone 3: SCP Reserve** (`ZONE_3_SCP_RESERVE`): Dynamic health palette:
         - `EMERALD`: `#064E3B`, border `#10B981`
         - `AMBER`: `#78350F`, border `#F59E0B`
         - `CRIMSON`: `#7F1D1D`, border `#EF4444`
      6. **Between Z3 & Z4 — Corridor C** (`CORRIDOR_C`): Unidirectional Sequenced Tray conveyor `#8B5CF6`.
      7. **Middle-Right — Zone 4: Picking Stations**: Deep Purple `#3B0764` / `#581C87`, Purple border `#A855F7`.
      8. **Between Z4 & Z5 — Corridor D** (`CORRIDOR_D`): Unidirectional Outbound Pallet conveyor `#0D9488`.
      9. **Right — Zone 5: Shipping Buffer** (`ZONE_5_SHIPPING_BUFFER`): Dark Teal `#042F2E` / `#134E4A`, Teal accent `#14B8A6`.
  - **Loading Unit Visual Tokens (`Documentation/07:239-246, 282-285`):**
    - **Pallets** (Zone 1, Corridor A, Corridor D, Zone 5): `24px x 24px` (`w-6 h-6`) square with wood-pallet slatted styling (`#B45309` / `bg-amber-950`, `border-2 border-amber-600` / `#D97706`).
      - Full incoming pallet: solid multi-case grid badge.
      - Partial pallet (`!is_full_pallet`): amber badge showing layer count (e.g., `L: {quantity_layers}`).
      - Inhomogeneous outbound pallet (`!is_homogeneous` at Zone 4/Corridor D/Zone 5): rainbow/multi-color segmented border.
    - **Trays** (Corridor B, Zone 3, Corridor C): `14px x 10px` (`w-3.5 h-2.5`) rounded rectangle (`#047857` / `bg-emerald-950/80`, `border border-emerald-400` / `#34D399`) with deterministic per-SKU center color dot.
    - **Operator Badges**: `ROBOT` = Cyan `#06B6D4` with `Bot` Lucide icon; `WORKER` = Orange `#F97316` with `User` Lucide icon.
  - **`TransitCorridor.tsx` (`Documentation/07:247-253, 286-295`):**
    - SVG conveyor lane tracks with directional motion chevrons.
    - Smooth interpolation: `X(t) = X_src + progress * (X_dst - X_src)`, `Y(t) = Y_src + progress * (Y_dst - Y_src)` with `progress = clamp((sim_time - start_sim_time) / (end_sim_time - start_sim_time), 0.0, 1.0)` (backend already provides `progress` in `[0.0, 1.0]` at `recorder.py:1157, 1178`) and CSS `transition: transform 33ms linear`.
    - Stagger dense tokens slightly along transverse axis when `active_transit_count` is high at `1x–100x`; clean empty state (`0 in transit` / dashed lane) when zero (`Documentation/07:294-295`).
    - When `high_speed_aggregated_mode` (`speed >= 1000` in LIVE mode; `recorder.py:1122`): render animated particle-stream conveyor effect + high-visibility pill `"Flow: {flow_rate_lus_per_min} LUs/min | In Transit: {active_transit_count}"` (`Documentation/07:252-253`).
  - **`ZoneCard.tsx` (`Documentation/07:254-259`):**
    - **Zone 1 (High Bay):** `total_pallets`, `full_pallets_count`, `partial_pallets_count`, `total_cases`, `sku_breakdown` with ABC tags (`A`/`B`/`C`), plus clickable `sample_lus` tokens.
    - **Zone 2 (Repacking):** Station cards with `ROBOT`/`WORKER` badge, `active_order_number` (`RPO-*`), `current_lu_barcode`, progress bar (`progress_completed / progress_total` layers, `progress_pct`), status pill (`IDLE`, `WAITING_FOR_LU`, `REPACKING`, `BLOCKED_BY_RESERVE_CAPACITY`).
    - **Zone 3 (SCP Reserve):** Animated capacity gauge (`current_trays / max_trays`, `utilization_pct`, `inbound_reserved_trays`), prominent `hours_of_supply` vs `target_hours_of_supply`, dynamic `EMERALD`/`AMBER`/`CRIMSON` styling, plus clickable `sample_trays` / `sku_tray_counts`.
    - **Zone 4 (Picking):** Station cards with `active_order_number` (`PIO-*`), progress bar (`progress_completed / progress_total` cases, `progress_pct`), live staging countdown timer (`staging_countdown_s` / `latest_finish_time - sim_time`), status pill (`IDLE`, `WAITING_FOR_LU`, `PICKING`).
    - **Zone 5 (Shipping Buffer):** `completed_pallets_count`, `total_cases_shipped`, `on_time_pct` SLA gauge, and clickable `outbound_pallets`.

---

## 3. Exact Backend Wire Contracts (`schemas.py`, `routes.py`, `websocket.py`, `main.py`, `recorder.py`)

> **Important:** Where `Documentation/07_React_Frontend_and_Visualization.md` differs from the implemented backend (`schemas.py`, `recorder.py`), **the backend code is authoritative**. Discrepancies are called out explicitly below.

### Authoritative Enum Values (`warehouse_sim/src/models.py:44-109`)
- `LoadingAidType`: `'PALLET' | 'TRAY'` (`models.py:44-46`)
- `StationType`: `'REPACKING' | 'PICKING'` (`models.py:55-57`)
- `OperatorType`: `'ROBOT' | 'WORKER'` (`models.py:60-62`)
- `SimulationRunStatus`: `'INITIALIZED' | 'RUNNING' | 'PAUSED' | 'SAVED' | 'COMPLETED'` (`models.py:75-80`)
- `StationVisualStatus`: `'IDLE' | 'WAITING_FOR_LU' | 'REPACKING' | 'PICKING' | 'BLOCKED_BY_RESERVE_CAPACITY'` (`models.py:95-100`)
- `CorridorId`: `'CORRIDOR_A_FORWARD' | 'CORRIDOR_A_RETURN' | 'CORRIDOR_B' | 'CORRIDOR_C' | 'CORRIDOR_D'` (`models.py:103-108`)
- `CheckpointType`: `'GENESIS' | 'AUTO' | 'MANUAL'` (`models.py:83-86`)
- `HealthLevel`: `'EMERALD' | 'AMBER' | 'CRIMSON'` (`recorder.py:155`)

### Snapshot & Telemetry DTOs (`warehouse_sim/src/simulation/recorder.py:43-220`, re-exported in `warehouse_sim/backend/schemas.py:17-30`)
- `SKUBreakdownItem` (`recorder.py:43-53`):
  `item_id: string`, `item_number: string`, `item_name: string`, `abc_class: 'A' | 'B' | 'C'`, `pallet_count: number`, `full_pallet_count: number`, `partial_pallet_count: number`, `total_cases: number`
- `StationaryLUSummary` (`recorder.py:56-73` — **missing from `Doc 07` snippet**):
  `lu_id: string`, `lu_barcode: string`, `loading_aid_type: LoadingAidType`, `is_full_pallet: boolean`, `is_homogeneous: boolean`, `is_robot_compatible: boolean`, `item_number: string`, `pkv_code: string`, `cubature_name: string`, `quantity_cases: number`, `quantity_layers: number`, `current_load_volume_m3: number`, `max_load_volume_m3: number`, `allocated_order_number?: string | null`, `enter_sim_time: number`
- `InTransitLU` (`recorder.py:76-96`):
  `lu_id: string`, `lu_barcode: string`, `tpo_id: string`, `tpo_number: string`, `related_order_number?: string | null`, `loading_aid_type: LoadingAidType`, `is_full_pallet: boolean`, `is_homogeneous: boolean`, `item_number: string`, `pkv_code: string`, `quantity_cases: number` *(note: `Doc 07:91` had typo `int`)*, `quantity_layers: number`, `corridor_id: CorridorId`, `source_zone: string`, `target_zone: string`, `start_sim_time: number`, `end_sim_time: number`, `progress: number` (`0.0`–`1.0`)
- `CorridorTelemetry` (`recorder.py:99-110`):
  `corridor_id: CorridorId`, `source_zone: string`, `target_zone: string`, `direction: 'FORWARD' | 'RETURN' | 'UNIDIRECTIONAL'`, `loading_aid_type: LoadingAidType`, `active_transit_count: number`, `flow_rate_lus_per_min: number`, `high_speed_aggregated_mode: boolean`, `in_transit_lus: InTransitLU[]`
  - Backend populates all 5 `CorridorId` entries (`recorder.py:1084-1196`) with zone strings: `ZONE_1_HIGH_BAY`, `ZONE_2_REPACKING`, `ZONE_3_SCP_RESERVE`, `ZONE_4_PICKING`, `ZONE_5_SHIPPING_BUFFER`.
- `StationCardState` (`recorder.py:113-130`):
  `station_id: string`, `station_code: string`, `station_type: StationType`, `operator_type: OperatorType`, `status: StationVisualStatus`, `active_order_id?: string | null`, `active_order_number?: string | null`, `current_lu_id?: string | null`, `current_lu_barcode?: string | null`, `progress_completed: number`, `progress_total: number`, `progress_pct: number`, `planned_start_time?: number | null`, `latest_finish_time?: number | null`, `staging_countdown_s?: number | null`
- `HighBayZoneState` (`recorder.py:133-143`):
  `zone_id: 'ZONE_1_HIGH_BAY'`, `total_pallets: number`, `full_pallets_count: number`, `partial_pallets_count: number`, `total_cases: number`, `sku_breakdown: SKUBreakdownItem[]`, `sample_lus: StationaryLUSummary[]` *(omitted in `Doc 07:142-158`)*
- `SCPReserveZoneState` (`recorder.py:145-157`):
  `zone_id: 'ZONE_3_SCP_RESERVE'`, `current_trays: number`, `inbound_reserved_trays: number`, `max_trays: number`, `utilization_pct: number`, `hours_of_supply: number`, `target_hours_of_supply: number`, `health_level: HealthLevel`, `sku_tray_counts: Record<string, number>`, `sample_trays: StationaryLUSummary[]` *(omitted in `Doc 07:160-170`)*
- `ShippingBufferZoneState` (`recorder.py:160-168`):
  `zone_id: 'ZONE_5_SHIPPING_BUFFER'`, `completed_pallets_count: number`, `total_cases_shipped: number`, `on_time_pct: number`, `outbound_pallets: StationaryLUSummary[]` *(omitted in `Doc 07:172-177`)*
- `WarehouseSnapshotPayload` (`recorder.py:170-189`):
  `profile_id: string`, `profile_name: string`, `state_id: string`, `state_name: string`, `mode: 'LIVE' | 'REPLAY'`, `run_status: SimulationRunStatus`, `sim_time: number`, `sim_time_formatted: string`, `speed_multiplier: number`, `high_speed_aggregation_active: boolean`, `high_bay_zone: HighBayZoneState`, `repacking_stations: StationCardState[]`, `scp_reserve_zone: SCPReserveZoneState`, `picking_stations: StationCardState[]`, `shipping_buffer_zone: ShippingBufferZoneState`, `corridors: Record<CorridorId, CorridorTelemetry>`

### REST Endpoints & Request/Response DTOs (`warehouse_sim/backend/routes.py`, `schemas.py`)
All routes are mounted under prefix `/api` (`routes.py:32`), plus `GET /api/health` (`main.py:58-61`). Route param `{profile_id}` resolves by YAML `profile_name` (e.g., `default_warehouse`) or profile UUID (`runtime.py:801-816`).

1. `GET /api/profiles` -> `ProfileWithStatesDTO[]` (`routes.py:56-61`, `schemas.py:82-99`, `sim_service.py:93-102`)
   - `ProfileWithStatesDTO`: `{ profile_name: string; config_yaml?: string | null; saved_states: SavedStateItem[] }`
   - `SavedStateItem`: `{ state_id: string; state_name: string; sim_time: number; status: SimulationRunStatus; created_at: string; updated_at: string; checkpoints: CheckpointSummaryDTO[] }`
   - `CheckpointSummaryDTO`: `{ checkpoint_id: string; active_state_id: string; snapshot_state_id: string; checkpoint_name: string; checkpoint_type: CheckpointType; sim_time: number; event_seq_at_snapshot: number; state_digest: string; created_at: string }`
2. `POST /api/profiles/load` (`routes.py:64-111`, `schemas.py:37-43`)
   - Body `LoadProfileRequest`: `{ profile_name: string; yaml_path?: string | null; state_id?: string | null; new_state_name?: string | null }`
   - Returns: `WarehouseSnapshotPayload` (`200`), or `400` / `404` / `409` / `422`.
3. `POST /api/simulation/{profile_id}/control` (`routes.py:114-144`, `schemas.py:46-63`)
   - Body `SimulationControlRequest`: `{ action: 'start' | 'pause' | 'resume' | 'step' | 'save_state' | 'set_speed' | 'rewind' | 'restart'; speed?: number; step_seconds?: number; checkpoint_name?: string; target_sim_time?: number }`
   - Returns: `WarehouseSnapshotPayload` (`200`), `409` if `step` called while `RUNNING` (`test_api_routes.py:129-134`), `422` if speed outside `[0.1, 10000.0]` (`test_api_routes.py:143-159`) or invalid rewind target.
4. `POST /api/simulation/{profile_id}/orders/generate` (`routes.py:147-179`, `schemas.py:65-80`)
   - Body `GenerateOrdersRequest`: `{ count: number (>=1, default 5); avg_items_needed?: number (>0); simultaneous_items_picked?: number (>=1); avg_cases_per_item?: number (>0) }` *(note exact field name `avg_cases_per_item`, not `avg_cases_per_sku`)*
   - Returns `GenerateOrdersResponse`: `{ generated_count: number; pio_numbers: string[]; snapshot: WarehouseSnapshotPayload }`
5. `GET /api/simulation/{profile_id}/state?sim_time=...&state_id=...` (`routes.py:182-215`)
   - Query params: optional `sim_time: number` (`>= 0.0`, else `422`), optional `state_id: string` (UUID). Returns `WarehouseSnapshotPayload` (`mode: 'REPLAY'` when `sim_time` given, else `'LIVE'`).
6. `GET /api/simulation/{profile_id}/timeline?state_id=...&max_points=500` (`routes.py:218-243`, `recorder.py:191-220`)
   - Query params: `state_id?: string`, `max_points?: number` (`10..5000`, default `500`).
   - Returns `TimelineResponse`: `{ profile_id: string; state_id: string; min_sim_time: number; max_sim_time: number; current_sim_time: number; max_trays: number; target_hours_of_supply: number; series: TimelinePoint[]; markers: TimelineEventMarker[] }`
   - `TimelinePoint` (`recorder.py:191-198`): `{ sim_time: number; scp_reserve_trays: number; scp_reserve_utilization_pct: number; hours_of_supply: number }` *(note field name `scp_reserve_utilization_pct`, not `utilization_pct` as in `Doc 07:197`)*
   - `TimelineEventMarker` (`recorder.py:200-206`): `{ sim_time: number; marker_type: 'CHECKPOINT' | 'CAPACITY_BOTTLENECK' | 'PIO_WAVE'; label: string }`
7. `GET /api/simulation/{profile_id}/entities/{entity_id}?sim_time=...` (`routes.py:246-272`, `schemas.py:116-129`, `runtime.py:261-775`)
   - Resolves LU (UUID or `lu_barcode`), Station (UUID or `station_code` e.g. `RS-ROBOT-01`), Order (`PIO-*`, `RPO-*`, `TPO-*` or UUID), or Zone (`ZONE_1_HIGH_BAY`, `ZONE_3_SCP_RESERVE`, `ZONE_5_SHIPPING_BUFFER`, or UUID/name).
   - Returns `EntityInspectorDetail`: `{ entity_id: string; entity_type: 'LU' | 'STATION' | 'ZONE' | 'RPO' | 'PIO' | 'TPO'; name: string; status?: string | null; general_info: Record<string, unknown>; packaging_version?: Record<string, unknown> | null; cubature?: Record<string, unknown> | null; order_lineage?: Record<string, unknown> | null; items?: Array<Record<string, unknown>> | null; raw_data?: Record<string, unknown> | null }`

### WebSocket Protocol (`warehouse_sim/backend/websocket.py`, `runtime.py:80-198`)
- **Endpoint:** `/ws/simulation/{profile_id}` (optional `?state_id=...` query param; `websocket.py:21-26`).
- **Connection Behavior:**
  - Closes immediately with WebSocket code `1008` if `profile_id` runner is not loaded or `_active_state_id` is `None` (`websocket.py:33-36`, `test_api_websocket.py:26-31`). **Therefore `loadProfile` (`POST /api/profiles/load`) MUST succeed before opening the WebSocket.**
  - Upon accept, immediately sends initial `WarehouseSnapshotPayload` JSON (`websocket.py:45-51`), then streams at ~30 Hz (`interval = 1.0 / 30.0`, `runtime.py:149`) while `LIVE` and running/changed (`runtime.py:165-172`) with `0.1s` slow-consumer timeout (`runtime.py:137, 183`).
- **Inbound Client Commands (`WSClientCommand`, `schemas.py:107-113`):**
  - `{ action: 'set_speed' | 'pause' | 'resume' | 'start' | 'step' | 'scrub', speed?: number, step_seconds?: number, sim_time?: number }`
  - `set_speed`, `pause`, `resume`, `start`, `step` switch `session.mode = "LIVE"`, execute control, and broadcast updated snapshot (`websocket.py:64-72`).
  - `scrub` switches `session.mode = "REPLAY"` (suppressing 30 Hz live broadcasts for that session) and replies with the reconstructed `WarehouseSnapshotPayload` for `sim_time` (`websocket.py:78-91`).
- **Server-to-Client Frame Discrimination (`websocket.py:51, 59-61, 74-76, 80-82, 93-95`):**
  - Success frames are **raw `WarehouseSnapshotPayload` JSON** (no wrapper object).
  - Error frames are `{ type: 'error', message: string }`.
  - Frontend `websocket.ts` must inspect `'type' in msg && msg.type === 'error'` before treating a parsed message as `WarehouseSnapshotPayload`.

### CORS & Static Serving (`warehouse_sim/backend/main.py:39-63`)
- CORS allows `http://localhost:5173`, `http://127.0.0.1:5173`, `http://localhost:3000`, `http://127.0.0.1:3000`, plus regex `^https?://(localhost|127\.0\.0\.1)(:\d+)?$` (`main.py:39-53`).
- `main.py` does **not** currently mount `warehouse_sim/frontend/dist/` as static files.

---

## 4. Vite Proxy, Build & Vitest Configuration Guidance

- **Vite Dev Proxy (`warehouse_sim/frontend/vite.config.ts`):**
  - Configure `server.port = 5173` and proxy `/api` and `/ws` to `http://127.0.0.1:8000` (using `127.0.0.1` instead of `localhost` prevents Node 18+/24 IPv6 `::1` connection failures when `uvicorn` binds IPv4 `127.0.0.1:8000`):
    ```ts
    server: {
      port: 5173,
      proxy: {
        '/api': { target: 'http://127.0.0.1:8000', changeOrigin: true },
        '/ws': { target: 'ws://127.0.0.1:8000', ws: true, changeOrigin: true },
      },
    }
    ```
  - In `api.ts` and `websocket.ts`, default to relative `/api/...` and `${window.location.protocol === 'https:' ? 'wss:' : 'ws:'}//${window.location.host}/ws/simulation/${encodeURIComponent(profileId)}` (allowing optional `VITE_API_BASE_URL` / `VITE_WS_BASE_URL` env overrides).
- **TypeScript & Build Verification:**
  - Run `npx tsc --noEmit` and `npm run build` (`vite build`) inside `warehouse_sim/frontend/` to catch strict TS errors and bundle issues without needing a running backend.
- **Vitest & Testing Strategy (Isolated from Backend & Offline-Safe):**
  - Configure Vitest in `vite.config.ts` (`test: { environment: 'jsdom', globals: true, setupFiles: './src/test/setup.ts' }`) and run non-interactively via `npx vitest run`.
  - Mock `globalThis.fetch` and `globalThis.WebSocket` in unit/component tests so `useSimStore`, `api.ts`, `websocket.ts`, `ControlHeader`, `WarehouseMap`, `ZoneCard`, and `TransitCorridor` tests execute deterministically in `< 5s` with zero network calls or backend process startup.
  - Keep all Vitest files under `warehouse_sim/frontend/src/` (`*.test.ts` / `*.test.tsx`) so `pytest warehouse_sim` (Python `test_*.py`) never collides with frontend tests.
  - Add `node_modules/` and `warehouse_sim/frontend/dist/` to `.gitignore`.
