# React Digital Twin Web Interface & Telemetry Dashboard (`frontend/`)

## 1. Overview & Objective
- **Summary:** Specifies the frontend architecture, component hierarchy, state management (`Zustand`), rendering pipeline, and user interaction model for the **Automated Case Picking (SCP) Simulated Warehouse Digital Twin Dashboard**. Built with **React 18+ (Vite + TypeScript)**, **Tailwind CSS**, and **Lucide React**, the interface delivers an unmistakable visual distinction between stationary Loading Units (Pallets vs. Trays) and Loading Units **in transit ("on the way in between")** across transport corridors, seamlessly supporting both **Live Observation** (up to `10,000x` speed) and **Historical Replay / Timeline Scrubbing**.
- **Scope:**
  - **Included:** Complete UI component specifications (`ControlHeader`, `WarehouseMap`, `ZoneCard`, `TransitCorridor`, `EntityInspector`, `ReplayTimeline`, `OrderGeneratorModal`), Zustand store contracts (`useSimStore`), WebSocket & REST API service clients, SVG/Canvas 2D schematic rendering with smooth interpolation, distinct Pallet and Tray token iconography, corridor flow rate overlays at ultra-high speeds, and deep entity inspection.
  - **Out of Scope:** Backend database schema and WebSocket broadcasting logic (covered in [06_Historical_Replay_and_FastAPI_Backend.md](./06_Historical_Replay_and_FastAPI_Backend.md)).
- **Related Docs:**
  - [README.md](./README.md)
  - [01_Domain_Models_and_Persistence.md](./01_Domain_Models_and_Persistence.md)
  - [02_Configuration_and_Profiles.md](./02_Configuration_and_Profiles.md)
  - [04_Simulation_Clock_and_Engine.md](./04_Simulation_Clock_and_Engine.md)
  - [05_Service_Layer_and_CLI.md](./05_Service_Layer_and_CLI.md)
  - [06_Historical_Replay_and_FastAPI_Backend.md](./06_Historical_Replay_and_FastAPI_Backend.md)

## 2. Architectural Impact & Integration
- **Affected Components:**
  - `frontend/src/types/warehouse.ts`: TypeScript data contracts mirroring backend Pydantic models from [06_Historical_Replay_and_FastAPI_Backend.md](./06_Historical_Replay_and_FastAPI_Backend.md).
  - `frontend/src/store/useSimStore.ts`: Global Zustand store managing active profile, snapshot payloads, connection status, live vs. replay mode, scrub position, speed multiplier, and inspector selection.
  - `frontend/src/services/api.ts` & `frontend/src/services/websocket.ts`: REST and WebSocket communication layers.
  - `frontend/src/components/`: Modular presentation components structured around the 5 warehouse zones, 4 transport corridors, top control header, bottom scrubber, and side inspector drawer.
- **System Flow:**
  1. **Initialization:** On dashboard load, `useSimStore` fetches the profile catalog via `GET /api/profiles`, binds to the default profile, and establishes the WebSocket connection to `/ws/simulation/{profile_id}`.
  2. **Live Observation Mode:**
     - The WebSocket streams `WarehouseSnapshotPayload` at `20–30 Hz` (`33ms–50ms` cadence).
     - Zustand updates the local state without triggering unneeded re-renders by partitioning snapshot slices (Zones, Corridors, Telemetry).
     - `WarehouseMap` interpolates moving tokens along SVG conveyor splines between source and target zones using `lu.progress` (`0.0` to `1.0`).
     - At `1,000x–10,000x`, `TransitCorridor` displays animated token streams alongside continuous flow rate pills (`LUs/min`).
  3. **Replay Scrubbing Mode:**
     - Toggling the mode switch to **REPLAY SCRUBBER** or dragging `ReplayTimeline` pauses live playback and enters historical scrubbing.
     - Moving the slider queries `GET /api/simulation/{profile_id}/state?sim_time={T}` (or transmits `{"action": "scrub", "sim_time": T}` over WebSocket), reconstructing and rendering the exact historical snapshot at timestamp `T`.
  4. **Deep Entity Inspection:**
     - Clicking any Zone, Station card, or moving Pallet/Tray token sets `selectedEntity` in Zustand and opens the right-hand `EntityInspector` drawer, fetching full SKU, PKV, cubature, and schedule attributes.

```mermaid
flowchart TD
    subgraph UI["React 18+ Single Page App (Dark Industrial HMI)"]
        CH["ControlHeader: Profile Selector, Live/Replay Toggle, 1x-10,000x Speed, Play/Pause"]
        WM["WarehouseMap: 2D Schematic Layout (SVG + HTML Overlay)"]
        ZC1["Zone 1: High Bay (Deep Blue)"]
        CA["Corridor A: High Bay <-> Repacking (Bi-dir Pallets)"]
        ZC2["Zone 2: Repacking Stations (Amber / Orange)"]
        CB["Corridor B: Repacking -> SCP Reserve (Trays)"]
        ZC3["Zone 3: SCP Reserve (Emerald/Amber/Crimson Capacity)"]
        CC["Corridor C: SCP Reserve -> Picking (Sequenced Trays)"]
        ZC4["Zone 4: Picking Stations (Purple)"]
        CD["Corridor D: Picking -> Shipping Buffer (Pallets)"]
        ZC5["Zone 5: Shipping Buffer (Slate / Teal)"]
        EI["EntityInspector: Right-Hand Drawer (LU, Station, RPO, PIO, TPO)"]
        RT["ReplayTimeline: Bottom Scrubber + Hours-of-Supply Sparkline"]
        OGM["OrderGeneratorModal: On-demand PIO generation"]
    end

    subgraph Store["Zustand Store (useSimStore)"]
        State["Snapshot Slice, Control Slice, Timeline Slice, Selection Slice"]
    end

    subgraph Backend["FastAPI Backend Layer"]
        WS["WebSocket: /ws/simulation/{profile_id} (20-30 Hz)"]
        REST["REST API: /api/profiles, /control, /state, /timeline, /orders"]
    end

    Backend <-->|WebSocket Stream & Control Commands| Store
    Backend <-->|REST Queries & Mutations| Store
    Store <--> UI
```

## 3. Technical Design
- **Data Models & Schemas:**
  - **TypeScript Interfaces (`frontend/src/types/warehouse.ts`):**
    ```typescript
    export type LoadingAidType = 'PALLET' | 'TRAY';
    export type StationType = 'REPACKING' | 'PICKING';
    export type OperatorType = 'ROBOT' | 'WORKER';
    export type StationVisualStatus = 'IDLE' | 'WAITING_FOR_LU' | 'REPACKING' | 'PICKING' | 'BLOCKED_BY_RESERVE_CAPACITY';
    export type CorridorId = 'CORRIDOR_A_FORWARD' | 'CORRIDOR_A_RETURN' | 'CORRIDOR_B' | 'CORRIDOR_C' | 'CORRIDOR_D';
    export type HealthLevel = 'EMERALD' | 'AMBER' | 'CRIMSON';
    export type SimulationRunStatus = 'INITIALIZED' | 'RUNNING' | 'PAUSED' | 'SAVED' | 'COMPLETED';

    export interface InTransitLU {
      lu_id: string;
      lu_barcode: string;
      tpo_id: string;
      tpo_number: string;
      related_order_number?: string;
      loading_aid_type: LoadingAidType;
      is_full_pallet: boolean;
      is_homogeneous: boolean;
      item_number: string;
      pkv_code: string;
      quantity_cases: int;
      quantity_layers: number;
      corridor_id: CorridorId;
      source_zone: string;
      target_zone: string;
      start_sim_time: number;
      end_sim_time: number;
      progress: number; // 0.0 to 1.0
    }

    export interface CorridorTelemetry {
      corridor_id: CorridorId;
      source_zone: string;
      target_zone: string;
      direction: 'FORWARD' | 'RETURN' | 'UNIDIRECTIONAL';
      loading_aid_type: LoadingAidType;
      active_transit_count: number;
      flow_rate_lus_per_min: number;
      high_speed_aggregated_mode: boolean;
      in_transit_lus: InTransitLU[];
    }

    export interface StationCardState {
      station_id: string;
      station_code: string;
      station_type: StationType;
      operator_type: OperatorType;
      status: StationVisualStatus;
      active_order_id?: string;
      active_order_number?: string;
      current_lu_id?: string;
      current_lu_barcode?: string;
      progress_completed: number;
      progress_total: number;
      progress_pct: number;
      planned_start_time?: number;
      latest_finish_time?: number;
      staging_countdown_s?: number;
    }

    export interface WarehouseSnapshotPayload {
      profile_id: string;
      profile_name: string;
      state_id: string;
      state_name: string;
      mode: 'LIVE' | 'REPLAY';
      run_status: SimulationRunStatus;
      sim_time: number;
      sim_time_formatted: string;
      speed_multiplier: number;
      high_speed_aggregation_active: boolean;
      high_bay_zone: {
        zone_id: 'ZONE_1_HIGH_BAY';
        total_pallets: number;
        full_pallets_count: number;
        partial_pallets_count: number;
        total_cases: number;
        sku_breakdown: Array<{
          item_id: string;
          item_number: string;
          item_name: string;
          abc_class: 'A' | 'B' | 'C';
          pallet_count: number;
          full_pallet_count: number;
          partial_pallet_count: number;
          total_cases: number;
        }>;
      };
      repacking_stations: StationCardState[];
      scp_reserve_zone: {
        zone_id: 'ZONE_3_SCP_RESERVE';
        current_trays: number;
        inbound_reserved_trays: number;
        max_trays: number;
        utilization_pct: number;
        hours_of_supply: number;
        target_hours_of_supply: number;
        health_level: HealthLevel;
        sku_tray_counts: Record<string, number>;
      };
      picking_stations: StationCardState[];
      shipping_buffer_zone: {
        zone_id: 'ZONE_5_SHIPPING_BUFFER';
        completed_pallets_count: number;
        total_cases_shipped: number;
        on_time_pct: number;
      };
      corridors: Record<CorridorId, CorridorTelemetry>;
    }
    ```

  - **Zustand Store Interface (`frontend/src/store/useSimStore.ts`):**
    ```typescript
    export interface SimStoreState {
      // Configuration & Active State
      profiles: Array<{ profile_name: string; saved_states: Array<{ state_id: string; state_name: string; sim_time: number }> }>;
      activeProfileId: string;
      activeStateId: string;
      mode: 'LIVE' | 'REPLAY';
      
      // Live Snapshot
      snapshot: WarehouseSnapshotPayload | null;
      isConnected: boolean;
      
      // Replay & Timeline
      timelineBounds: { min: number; max: number };
      timelineSeries: Array<{ sim_time: number; utilization_pct: number; hours_of_supply: number }>;
      replaySimTime: number;
      isReplayPlaying: boolean;
      replaySpeed: number; // 0.5x, 1x, 5x, 10x, 100x
      
      // Inspection Drawer
      selectedEntity: { type: 'ZONE' | 'STATION' | 'LU' | 'ORDER'; id: string; detail?: any } | null;
      isOrderModalOpen: boolean;

      // Actions
      fetchProfiles: () => Promise<void>;
      loadProfile: (profileName: string, stateId?: string) => Promise<void>;
      setMode: (mode: 'LIVE' | 'REPLAY') => void;
      sendControl: (action: string, params?: Record<string, any>) => Promise<void>;
      setSpeed: (multiplier: number) => Promise<void>;
      scrubToTime: (simTime: number) => Promise<void>;
      selectEntity: (entity: SimStoreState['selectedEntity']) => void;
      openOrderModal: (open: boolean) => void;
      generateOrders: (params: { count: number; avg_items_needed?: number; simultaneous_items_picked?: number }) => Promise<void>;
    }
    ```

- **Interfaces & Visual Design:**
  - **Component Specifications:**
    1. **`ControlHeader.tsx` (Top Bar):**
       - **Profile / Saved State Dropdown:** Displays active profile and lets the operator load another profile or saved checkpoint state.
       - **"Save Current State" Button:** Prompts for a checkpoint name and calls `POST /control` with action `save_state`.
       - **Mode Toggle Switch:** Prominent toggle between **LIVE STREAM** (with green pulsing indicator and connection ping) and **REPLAY SCRUBBER** (with amber filmstrip badge).
       - **Simulation Speed Selector:** Buttons for `1x`, `10x`, `100x`, `1,000x`, and `10,000x` with active highlight.
       - **Playback Controls:** Play, Pause, and Step Forward (`+10s` / `+60s`) buttons.
       - **"Generate Picking Orders" Button:** Opens the `OrderGeneratorModal`.
    2. **`WarehouseMap.tsx` (Center Canvas Floor Plan):**
       - Implements a responsive dark-themed SVG canvas (`1400px x 700px` viewBox with CSS scaling) divided into 5 color-coded Zones and 4 Transport Corridors arranged horizontally from left to right:
         - **Left:** Zone 1 High Bay Reserve (Deep Blue `#1E293B` card with `#38BDF8` accents).
         - **Between Z1 & Z2:** Corridor A (Bi-directional Conveyor, `#0284C7` forward lane, `#0EA5E9` return lane).
         - **Middle-Left:** Zone 2 Repacking Stations (Amber / Orange `#78350F` cards with `#F59E0B` borders).
         - **Between Z2 & Z3:** Corridor B (Unidirectional Conveyor `#10B981` Trays).
         - **Center:** Zone 3 SCP Reserve (Emerald `#064E3B` / Amber `#78350F` / Crimson `#7F1D1D` dynamic gauge).
         - **Between Z3 & Z4:** Corridor C (Unidirectional Sequenced Trays `#8B5CF6`).
         - **Middle-Right:** Zone 4 Picking Stations (Purple `#581C87` cards with `#A855F7` borders).
         - **Between Z4 & Z5:** Corridor D (Unidirectional Outbound Pallets `#0D9488`).
         - **Right:** Zone 5 Shipping Buffer (Slate / Teal `#134E4A` card with `#14B8A6` accents).
    3. **Loading Unit Visual Differentiators:**
       - **Pallets (High Bay, Corridor A, Corridor D, Shipping Buffer):**
         - Rendered as larger square icons (`24px x 24px` on canvas or `w-6 h-6`) styled with a wood-pallet slatted border (`border-2 border-amber-600 bg-amber-950`).
         - Full incoming pallets feature a solid multi-case grid badge; partially repacked pallets feature an amber warning badge showing remaining layers (e.g., `L: 2/4`).
         - Inhomogeneous outbound pallets at Zone 4/Corridor D feature a rainbow segmented border denoting multi-SKU contents.
       - **Trays (Corridor B, SCP Reserve, Corridor C):**
         - Rendered as smaller rectangular single-case containers (`14px x 10px` on canvas or `w-3.5 h-2.5`) styled with high-visibility plastic tote outlines (`border border-emerald-400 bg-emerald-950/80`).
         - Features a distinct SKU color dot in the center corresponding to the contained item.
    4. **`TransitCorridor.tsx` (In-Transit Animation & Flow Aggregation):**
       - Renders SVG conveyor lane tracks with directional motion chevrons.
       - Evaluates each active `InTransitLU`:
         - Calculates $(x, y)$ coordinate on the corridor spline using `progress = clamp((sim_time - start_sim_time) / (end_sim_time - start_sim_time), 0.0, 1.0)`.
         - Renders moving Pallet or Tray token with smooth CSS transform transitions (`transition: transform 33ms linear`).
       - **Ultra-High Speed Mode (`1,000x–10,000x`):** When `high_speed_aggregation_active` is true, renders a particle-stream conveyor effect alongside a high-visibility badge:
         `"Flow: {flow_rate_lus_per_min} LUs/min | In Transit: {active_transit_count}"`.
    5. **`ZoneCard.tsx` (Zone & Station Visuals):**
       - **Zone 1 (High Bay):** Displays total pallet count, full vs. partial breakdown, and SKU list with ABC tags.
       - **Zone 2 (Repacking):** Renders individual station cards clearly badged with a robot icon (**`ROBOT`**, cyan) or person icon (**`WORKER`**, orange), active `RPO` number, current pallet barcode, layer progress bar (`layers_completed / layers_to_repack`), and status pill (`IDLE`, `WAITING_FOR_LU`, `REPACKING`, `BLOCKED_BY_RESERVE_CAPACITY`).
       - **Zone 3 (SCP Reserve):** Renders a large animated circular or stacked capacity gauge (`current_trays / max_trays` and `% utilization`), accompanied by the prominent **"Hours of Supply"** metric (`HoS: 2.4 hrs` vs. target `2.0 hrs`). Dynamically shifts background and glow between Emerald (Healthy), Amber (Warning), and Crimson (Critical capacity saturation or starvation).
       - **Zone 4 (Picking Stations):** Displays Robot Picking Station cards with active `PIO` number, case progress bar (`cases_picked / total_cases_needed`), and a live staging countdown timer (`latest_finish_time - sim_time`).
       - **Zone 5 (Shipping Buffer):** Displays counter of completed outbound pallets, total cases shipped, and on-time SLA gauge.
    6. **`ReplayTimeline.tsx` (Bottom Telemetry & Scrubber):**
       - Interactive time slider spanning `00:00:00` to `max_sim_time`.
       - Rendered with an SVG sparkline overlay depicting **SCP Reserve Utilization %** and **Hours of Supply** over simulated time.
       - Dragging the scrubber instantly updates `replaySimTime`, pauses the live engine if needed, and renders the mid-corridor transit positions and stationary inventories at that exact timestamp.
       - Playback controls for replay: `0.5x`, `1x`, `5x`, `10x`, `100x` historical playback.
    7. **`EntityInspector.tsx` (Right-Hand Drawer):**
       - Slides in when an operator clicks any entity.
       - Displays tabs/sections for General Info (Barcode/Code, Type, State, Volume, Weight), Packaging Version (PKV code, dimensions, cases/layer), Cubature limits, and Order Lineage (`RPO`, `PIO`, or `TPO` details including `planned_start_time`, `latest_finish_time`, and route).
    8. **`OrderGeneratorModal.tsx` (PIO Batch Generator):**
       - Modal dialog with sliders and inputs for `Order Count` (1–50), `Average SKUs per Order` (`avg_items_needed`), `Simultaneous Items Picked` (concurrency factor), and `Average Cases per SKU`.
       - Submits to `POST /api/simulation/{profile_id}/orders/generate`.

- **Core Logic & Rules:**
  - **Color Palette & Visual Encoding Standard:**
    - High Bay Reserve: Slate/Navy `#0F172A`, Accent Sky `#38BDF8`.
    - Repacking Stations: Deep Amber `#451A03`, Accent Amber `#F59E0B`.
    - SCP Reserve:
      - Emerald (Normal): `#064E3B`, Border `#10B981`.
      - Amber (Warning): `#78350F`, Border `#F59E0B`.
      - Crimson (Critical): `#7F1D1D`, Border `#EF4444`.
    - Picking Stations: Deep Purple `#3B0764`, Accent Purple `#A855F7`.
    - Shipping Buffer: Dark Teal `#042F2E`, Accent Teal `#14B8A6`.
    - Stationary Pallet Token: Square `#B45309`, border `#D97706`.
    - Stationary Tray Token: Rounded Rectangle `#047857`, border `#34D399`.
    - Robot Badge: Cyan text `#06B6D4` with `Bot` Lucide icon.
    - Worker Badge: Orange text `#F97316` with `User` Lucide icon.
  - **Smooth Token Interpolation:**
    - Coordinates $(X, Y)$ along a corridor lane between $(X_{\text{src}}, Y_{\text{src}})$ and $(X_{\text{dst}}, Y_{\text{dst}})$ are derived as:
      $$X(t) = X_{\text{src}} + \text{progress} \times (X_{\text{dst}} - X_{\text{src}})$$
      $$Y(t) = Y_{\text{src}} + \text{progress} \times (Y_{\text{dst}} - Y_{\text{src}})$$
    - When `progress` reaches `1.0`, the token seamlessly disappears from the corridor track and appears inside the target Zone/Station inventory.

## 4. Edge Cases & Error Handling
- **Boundary Conditions:**
  - **Zero Items in Reserve or In Transit:** Zones and corridors render clean empty states (e.g., dashed outlines and "0 Trays in Transit") without layout shifts.
  - **Corridor Crowding (Dozens of Trays on Corridor B/C):** At lower speeds (`1x–100x`), tokens are staggered slightly along the transverse axis or rendered with tooltips on hover to prevent overlapping obscuration. At speeds `>= 1,000x`, aggregated stream mode automatically activates.
  - **Timeline Scrub Beyond Boundaries:** Scrubber clamps inputs strictly to `[0.0, max_sim_time]`.
- **Failure Modes:**
  - **WebSocket Disconnection:** Displays an amber warning banner ("Reconnecting to simulation engine...") with automatic exponential backoff retry (1s, 2s, 5s) while preserving the last known snapshot on screen.
  - **Failed Order Generation:** If backend returns an error (e.g., catalog stockout), modal displays an actionable error toast without closing.

## 5. Verification & Acceptance Criteria
- **Testable Conditions:**
  - In Live mode, connecting to a simulation running at `10,000x` renders smoothly at 30 FPS without browser UI freezing or memory leaks.
  - Pallets (Zone 1, Corridor A, Corridor D, Zone 5) and Trays (Zone 3, Corridor B, Corridor C) have distinct sizes, shapes, colors, and iconography unmistakable to the operator.
  - Clicking a moving Tray or Pallet opens `EntityInspector` displaying its barcode, SKU, case quantity, and parent order.
  - Dragging the timeline scrubber to `sim_time = 1200.0` immediately requests historical state and positions Loading Units mid-transit across corridors with progress values matching `(1200.0 - start_time) / (end_time - start_time)`.
  - Triggering the PIO generator modal adds new orders to the queue, visible on Zone 4 Picking Station cards and reflected in Zone 3 Hours-of-Supply within one snapshot cycle.

