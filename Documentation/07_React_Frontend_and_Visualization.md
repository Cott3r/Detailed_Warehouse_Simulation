# React Digital Twin Web Interface & Telemetry Dashboard (`warehouse_sim/frontend/`)

## 1. Overview & Objective
- **Summary:** Specifies the frontend architecture, component hierarchy, state management (`Zustand`), rendering pipeline, and user interaction model for the **Automated Case Picking (SCP) Simulated Warehouse Digital Twin Dashboard**. Built with **React 18+ (Vite + TypeScript)**, **Tailwind CSS**, and **Lucide React**, the interface delivers an unmistakable visual distinction between stationary Loading Units (Pallets vs. Trays) and Loading Units **in transit ("on the way in between")** across transport corridors, seamlessly supporting **Live Observation** (up to `10,000x` speed), **Historical Replay / Timeline Scrubbing**, **Exact & Statistical Manual PIO Batch Generation**, and **Live Automatic Wave Configuration**.
- **Scope:**
  - **Included:** Complete UI component specifications (`ControlHeader`, `WarehouseMap`, `ZoneCard`, `TransitCorridor`, `EntityInspector`, `ReplayTimeline`, `OrderGeneratorModal`, `orders/ExactOrdersEditor`, `orders/AutoWaveConfigPanel`), Zustand store contracts (`useSimStore`), REST & WebSocket API clients (`services/api.ts`, `services/websocket.ts`), order builder/cubature utilities (`utils/orderBuilder.ts`), SVG/Canvas 2D schematic rendering with smooth interpolation, distinct Pallet and Tray token iconography, corridor flow rate overlays at ultra-high speeds, and deep entity inspection.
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
  - `warehouse_sim/frontend/src/types/warehouse.ts`: TypeScript data contracts mirroring backend Pydantic models from [06_Historical_Replay_and_FastAPI_Backend.md](./06_Historical_Replay_and_FastAPI_Backend.md), including `v5.0` `PIOConfigResponse`, `UpdatePIOConfigRequest`, `ExactOrderSpec`, `ExactOrderLineSpec`, `AvailableCatalogItem`, `TargetCubatureSummary`, and extended `GenerateOrdersRequest`.
  - `warehouse_sim/frontend/src/store/useSimStore.ts`: Global Zustand store managing active profile/state, snapshot payloads, WebSocket connection status, live vs. replay mode, scrub position, speed multiplier, inspector selection, zone/order timeline views, and `ordersConfig` lifecycle (`fetchOrdersConfig`, `updateOrdersConfig`, `setOrderModalOpen`, stale-response sequence guards).
  - `warehouse_sim/frontend/src/services/api.ts` & `warehouse_sim/frontend/src/services/websocket.ts`: REST client (including `getOrdersConfig`, `updateOrdersConfig`, `generateOrders`, and FastAPI array-422 `formatValidationDetail` error formatting) and WebSocket client.
  - `warehouse_sim/frontend/src/utils/orderBuilder.ts`: Client-side factories, sanitization (`sanitizeExactOrder`), duplicate-SKU aggregated cubature estimation (`estimateExactOrderCubature`), and exact/auto-wave draft validation (`validateExactOrders`, `validateAutoWaveConfigDraft`).
  - `warehouse_sim/frontend/src/components/`: Modular presentation components structured around the 5 warehouse zones, 4 transport corridors, top control header (with Auto-Wave status pill and quick toggle), bottom scrubber, side inspector drawer, and the `OrderGeneratorModal` (`Manual Batch` + `Automatic Waves` tabs via `orders/ExactOrdersEditor.tsx` and `orders/AutoWaveConfigPanel.tsx`).
- **System Flow:**
  1. **Initialization & Config Sync:** On dashboard load (and whenever `loadProfile()` or `rewindToTime()` completes), `useSimStore` loads the active profile via `POST /api/profiles/load`, connects to `/ws/simulation/{profile_id}`, and dispatches `fetchTimeline()` and `fetchOrdersConfig()` (`GET /api/simulation/{profile_id}/orders/config`) with sequence guards to keep live wave scheduling state and the SKU catalog synchronized.
  2. **Live Observation Mode:**
     - The WebSocket streams `WarehouseSnapshotPayload` at `~30 Hz` (`33ms` cadence).
     - Zustand updates the local state cleanly without losing mode/speed synchronization.
     - `ControlHeader` monitors `snapshot.sim_time` against `ordersConfig.next_wave_sim_time` in `LIVE` mode and triggers a guarded once-per-wave `fetchOrdersConfig()` refresh when a wave timestamp is crossed so `remaining_exact_waves` and `next_wave_sim_time` stay current.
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
        CH["ControlHeader: Profile Selector, Auto-Wave Pill & Toggle, Live/Replay Toggle, 1x-10,000x Speed, Play/Pause"]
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
        OGM["OrderGeneratorModal: Manual Batch (Statistical/Exact) & Automatic Waves (ExactOrdersEditor, AutoWaveConfigPanel)"]
    end

    subgraph Store["Zustand Store (useSimStore)"]
        State["Snapshot Slice, Control Slice, OrdersConfig Slice, Timeline Slice, Selection Slice"]
    end

    subgraph Backend["FastAPI Backend Layer"]
        WS["WebSocket: /ws/simulation/{profile_id} (~30 Hz)"]
        REST["REST API: /api/profiles, /control, /state, /timeline, /orders/config, /orders/generate"]
    end

    Backend <-->|WebSocket Stream & Control Commands| Store
    Backend <-->|REST Queries & Mutations| Store
    Store <--> UI
```

## 3. Technical Design
- **Data Models & Schemas:**
  - **TypeScript Interfaces (`warehouse_sim/frontend/src/types/warehouse.ts`):**
    ```typescript
    export type LoadingAidType = 'PALLET' | 'TRAY';
    export type StationType = 'REPACKING' | 'PICKING';
    export type OperatorType = 'ROBOT' | 'WORKER';
    export type StationVisualStatus = 'IDLE' | 'WAITING_FOR_LU' | 'REPACKING' | 'PICKING' | 'BLOCKED_BY_RESERVE_CAPACITY';
    export type CorridorId = 'CORRIDOR_A_FORWARD' | 'CORRIDOR_A_RETURN' | 'CORRIDOR_B' | 'CORRIDOR_C' | 'CORRIDOR_D';
    export type HealthLevel = 'EMERALD' | 'AMBER' | 'CRIMSON';
    export type SimulationRunStatus = 'INITIALIZED' | 'RUNNING' | 'PAUSED' | 'SAVED' | 'COMPLETED';
    export type SimMode = 'LIVE' | 'REPLAY';
    export type EntityType = 'LU' | 'STATION' | 'ZONE' | 'RPO' | 'PIO' | 'TPO';

    // v5.0 Modifiable & Exact PIO Types
    export type AutoGenerationMode = 'statistical' | 'exact_repeat' | 'exact_queue';
    export type ManualOrderGenerationMode = 'statistical' | 'exact';
    export type SKUCountDistribution = 'POISSON' | 'NORMAL' | 'FIXED';
    export type CasesPerItemDistribution = 'POISSON' | 'NORMAL' | 'UNIFORM' | 'FIXED';
    export type QueueExhaustedBehavior = 'stop' | 'fallback_statistical';
    export type OrderModalTab = 'manual' | 'auto';

    export interface InTransitLU {
      lu_id: string;
      lu_barcode: string;
      tpo_id: string;
      tpo_number: string;
      related_order_number?: string | null;
      loading_aid_type: LoadingAidType;
      is_full_pallet: boolean;
      is_homogeneous: boolean;
      item_number: string;
      pkv_code: string;
      quantity_cases: number;
      quantity_layers: number;
      corridor_id: CorridorId;
      source_zone: string;
      target_zone: string;
      start_sim_time: number;
      end_sim_time: number;
      progress: number; // 0.0 to 1.0
      lane_index?: number | null;
    }

    export interface QueuedLU {
      tpo_id: string;
      tpo_number: string;
      related_order_number?: string | null;
      loading_aid_type: LoadingAidType;
      item_number: string;
      quantity_cases: number;
      source_zone: string;
      target_zone: string;
      priority: number;
      release_time: number;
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
      lane_count?: number | null;
      queued_count?: number;
      queued_lus?: QueuedLU[];
    }

    export interface StationCardState {
      station_id: string;
      station_code: string;
      station_type: StationType;
      operator_type: OperatorType;
      status: StationVisualStatus;
      active_order_id?: string | null;
      active_order_number?: string | null;
      current_lu_id?: string | null;
      current_lu_barcode?: string | null;
      progress_completed: number;
      progress_total: number;
      progress_pct: number;
      planned_start_time?: number | null;
      latest_finish_time?: number | null;
      staging_countdown_s?: number | null;
    }

    export interface HighBayZoneState {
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
      sample_lus: unknown[];
    }

    export interface SCPReserveZoneState {
      zone_id: 'ZONE_3_SCP_RESERVE';
      current_trays: number;
      inbound_reserved_trays: number;
      max_trays: number;
      utilization_pct: number;
      hours_of_supply: number;
      target_hours_of_supply: number;
      health_level: HealthLevel;
      sku_tray_counts: Record<string, number>;
      sample_trays: unknown[];
    }

    export interface ShippingBufferZoneState {
      zone_id: 'ZONE_5_SHIPPING_BUFFER';
      completed_pallets_count: number;
      total_cases_shipped: number;
      on_time_pct: number;
      outbound_pallets: unknown[];
    }

    export interface WarehouseSnapshotPayload {
      profile_id: string;
      profile_name: string;
      state_id: string;
      state_name: string;
      mode: SimMode;
      run_status: SimulationRunStatus;
      sim_time: number;
      sim_time_formatted: string;
      speed_multiplier: number;
      high_speed_aggregation_active: boolean;
      high_bay_zone: HighBayZoneState;
      repacking_stations: StationCardState[];
      scp_reserve_zone: SCPReserveZoneState;
      picking_stations: StationCardState[];
      shipping_buffer_zone: ShippingBufferZoneState;
      corridors: Record<CorridorId, CorridorTelemetry>;
    }

    export interface ExactOrderLineSpec {
      item_number: string;
      cases_needed: number;
    }

    export interface ExactOrderSpec {
      lines: ExactOrderLineSpec[];
      simultaneous_items_picked?: number | null;
      planned_start_lead_time_s?: number | null;
      staging_slack_time_s?: number | null;
    }

    export interface AvailableCatalogItem {
      item_number: string;
      name: string;
      abc_class: 'A' | 'B' | 'C';
      weight_kg_per_case: number;
      default_pkv_code: string;
      cases_per_layer: number;
      layers_per_pallet: number;
      case_volume_m3: number;
    }

    export interface TargetCubatureSummary {
      name: string;
      loading_aid_code: string;
      max_load_volume_m3: number;
      max_weight_kg: number;
    }

    export interface PIOConfigResponse {
      profile_id: string;
      state_id: string;
      sim_time: number;
      auto_generate_pios: boolean;
      auto_mode: AutoGenerationMode;
      auto_wave_batch_size: number | null;
      order_arrival_interval_s: number;
      strategy_name: string;
      avg_items_needed_per_order: number;
      sku_count_distribution: SKUCountDistribution;
      avg_cases_per_item: number;
      cases_per_item_distribution: CasesPerItemDistribution;
      simultaneous_items_picked: number;
      planned_start_lead_time_s: number;
      staging_slack_time_s: number;
      target_outbound_cubature: string;
      random_seed: number;
      custom_options: Record<string, unknown>;
      exact_orders: ExactOrderSpec[];
      exact_wave_queue: ExactOrderSpec[][];
      queue_exhausted_behavior: QueueExhaustedBehavior;
      exact_wave_cursor: number;
      remaining_exact_waves: number;
      next_wave_sim_time: number | null;
      target_cubature: TargetCubatureSummary;
      available_items: AvailableCatalogItem[];
      snapshot?: WarehouseSnapshotPayload | null;
    }

    export interface UpdatePIOConfigRequest {
      auto_generate_pios?: boolean;
      auto_mode?: AutoGenerationMode;
      auto_wave_batch_size?: number | null;
      order_arrival_interval_s?: number;
      strategy_name?: string;
      avg_items_needed_per_order?: number;
      sku_count_distribution?: SKUCountDistribution;
      avg_cases_per_item?: number;
      cases_per_item_distribution?: CasesPerItemDistribution;
      simultaneous_items_picked?: number;
      planned_start_lead_time_s?: number;
      staging_slack_time_s?: number;
      target_outbound_cubature?: string;
      random_seed?: number;
      custom_options?: Record<string, unknown>;
      exact_orders?: ExactOrderSpec[];
      exact_wave_queue?: ExactOrderSpec[][];
      queue_exhausted_behavior?: QueueExhaustedBehavior;
      reset_exact_wave_cursor?: boolean | null;
      reschedule_pending_wave?: boolean;
    }

    export interface GenerateOrdersRequest {
      count?: number;
      mode?: ManualOrderGenerationMode;
      strategy_name?: string;
      avg_items_needed?: number;
      sku_count_distribution?: SKUCountDistribution;
      avg_cases_per_item?: number;
      cases_per_item_distribution?: CasesPerItemDistribution;
      simultaneous_items_picked?: number;
      planned_start_lead_time_s?: number;
      staging_slack_time_s?: number;
      exact_orders?: ExactOrderSpec[];
    }
    ```

  - **REST API Client (`warehouse_sim/frontend/src/services/api.ts`):**
    - Exposes typed wrappers including `getHealth()`, `getProfiles()`, `loadProfile()`, `controlSimulation()`, `getOrdersConfig(profileId)`, `updateOrdersConfig(profileId, req)`, `generateOrders(profileId, req)`, `getSimulationState()`, `getTimeline()`, `getEntityDetail()`, `getZoneDetail()`, and `getOrderTimeline()`.
    - **HTTP 422 FastAPI Error Parsing (`formatValidationDetail()`):** In `request<T>()`, non-OK JSON responses inspect `errorDetails.detail`. String `detail` payloads (such as domain/validation `HTTPException(422, detail=...)`) are surfaced directly; FastAPI Pydantic array `detail` payloads (`[{ loc, msg }, ...]`) are normalized by `formatValidationDetail()` — stripping a leading `'body'` entry in `loc`, joining remaining path segments with `'.'`, and formatting `"{path}: {msg}"` joined by `'; '` into `ApiError.message`.

  - **Zustand Store Interface (`warehouse_sim/frontend/src/store/useSimStore.ts`):**
    ```typescript
    export interface SimState {
      profiles: ProfileWithStatesDTO[];
      activeProfileId: string | null;
      activeStateId: string | null;
      snapshot: WarehouseSnapshotPayload | null;
      isConnected: boolean;
      isReconnecting: boolean;
      reconnectAttempt: number;
      lastError: string | null;
      mode: SimMode;
      speedMultiplier: number;
      selectedEntityId: string | null;
      selectedEntityType: EntityType | null;
      selectedEntityDetail: EntityInspectorDetail | null;
      isLoadingEntityDetail: boolean;
      zoneDetail: ZoneDetailResponse | null;
      isLoadingZoneDetail: boolean;
      orderTimeline: OrderTimelineResponse | null;
      isLoadingOrderTimeline: boolean;
      ordersConfig: PIOConfigResponse | null;
      isLoadingOrdersConfig: boolean;
      isUpdatingOrdersConfig: boolean;
      isOrderModalOpen: boolean;
      orderModalTab: OrderModalTab;
      isSavingState: boolean;
      replaySimTime: number | null;
      timelineData: TimelineResponse | null;
      isReplayPlaying: boolean;
      replaySpeed: number;
      dataRevision: number;
    }

    export interface SimActions {
      fetchProfiles: () => Promise<void>;
      loadProfile: (profileName: string, stateId?: string) => Promise<void>;
      connectWebSocket: (profileId: string, stateId?: string) => void;
      disconnectWebSocket: () => void;
      play: () => Promise<void>;
      pause: () => Promise<void>;
      step: (stepSeconds?: number) => Promise<void>;
      setSpeed: (speed: number) => Promise<void>;
      saveState: (checkpointName: string) => Promise<void>;
      generateOrders: (req: GenerateOrdersRequest) => Promise<GenerateOrdersResponse>;
      setMode: (mode: SimMode) => Promise<void>;
      setReplaySpeed: (speed: number) => void;
      setReplayPlaying: (playing: boolean) => void;
      rewindToTime: (targetSimTime: number) => Promise<void>;
      scrubToTime: (simTime: number) => Promise<void>;
      selectEntity: (entityId: string, entityType: EntityType) => Promise<void>;
      clearSelectedEntity: () => void;
      setOrderModalOpen: (open: boolean, tab?: OrderModalTab) => void;
      fetchOrdersConfig: () => Promise<PIOConfigResponse | null>;
      updateOrdersConfig: (req: UpdatePIOConfigRequest) => Promise<PIOConfigResponse>;
      fetchTimeline: (maxPoints?: number) => Promise<void>;
      fetchZoneDetail: (zoneId: string, simTime?: number) => Promise<void>;
      fetchOrderTimeline: (filters?: { status?: string; stage?: string; limit?: number; offset?: number }) => Promise<void>;
      reset: () => void;
      getWsClient: () => SimWebSocketClient | null;
    }

    export type SimStore = SimState & SimActions;
    ```
    - **Config Synchronization & Stale-Response Guards:** `useSimStore.ts` maintains module-level monotonic sequence counters `ordersConfigResetSeq` and `ordersConfigFetchSeq`.
      - `loadProfile()` and `rewindToTime()` increment both counters, reset `ordersConfig: null`, and fire `fetchOrdersConfig()` automatically so the active profile/state catalog and wave cursor stay synced.
      - `reset()` disconnects WebSocket, increments both counters, and restores `initialState`.
      - `fetchOrdersConfig()` captures `(fetchSeq, resetSeq, activeProfileId, activeStateId)` before awaiting `api.getOrdersConfig()` and only commits `ordersConfig` (or error state) if all four still match.
      - `updateOrdersConfig()` captures `(resetSeq, activeProfileId, activeStateId)` before awaiting `api.updateOrdersConfig()`, advances `ordersConfigFetchSeq` on success to supersede any older in-flight `GET`, writes `ordersConfig` (and refreshed `res.snapshot` if present), increments `dataRevision`, and refreshes `fetchTimeline()`.
      - `setOrderModalOpen(open, tab?)` preserves/selects `orderModalTab` (`'manual' | 'auto'`) when opening and resets `orderModalTab` back to `'manual'` on close.

  - **Order Builder & Cubature Utilities (`warehouse_sim/frontend/src/utils/orderBuilder.ts`):**
    - **Factories:** `createEmptyOrderLine(availableItems)`, `createEmptyExactOrder(availableItems)`, `cloneExactOrder(order)`.
    - **Sanitization:** `sanitizeExactOrder(order)` and `sanitizeExactOrders(orders)` trim `item_number`, clamp `cases_needed` to an integer `>= 1`, and strip non-finite optional overrides (`simultaneous_items_picked`, `planned_start_lead_time_s`, `staging_slack_time_s`).
    - **Duplicate-SKU Aggregated Cubature Estimation:** `estimateExactOrderCubature(order, availableItems, targetCubature)` aggregates cases per trimmed `item_number` across duplicate lines, computes `totalCases`, `totalVolumeM3`, `totalWeightKg`, `unknownSkus`, `exceedsVolume`, `exceedsWeight` (with `1e-9` epsilon against `targetCubature`), and pallet-split estimate `estimatedPallets = Math.max(1, volumePallets, weightPallets)` (`ExactOrderCubatureEstimate`).
    - **Client-Side Validation:** `validateExactOrders(orders, availableItems, labelPrefix?)` validates non-empty orders/lines, catalog SKU membership (when `availableItems` is populated), integer `cases_needed >= 1`, integer `simultaneous_items_picked >= 1`, `planned_start_lead_time_s >= 0`, and `staging_slack_time_s > 0`. `validateAutoWaveConfigDraft(draft, availableItems?)` validates wave interval `> 0`, non-blank `strategy_name`, positive averages, concurrency/timing bounds, nullable/positive `auto_wave_batch_size`, non-empty `exact_orders` when `exact_repeat` is active, and non-empty `exact_wave_queue` waves when `exact_queue` is active.

- **Interfaces & Visual Design:**
  - **Component Specifications:**
    1. **`ControlHeader.tsx` (Top Bar):**
       - **Profile / Saved State Dropdown:** Displays active profile and lets the operator load another profile or saved checkpoint state.
       - **Connection Status Pill:** Shows `WS LIVE`, `RECONNECT (#n)`, or `OFFLINE` state (`data-testid="connection-status-pill"`).
       - **Simulation Speed Selector:** Buttons for `1x`, `10x`, `100x`, `1,000x`, and `10,000x` with active highlight.
       - **Playback Controls:** Play, Pause, and Step Forward (`+10s`) buttons.
       - **Auto-Wave Status Pill & Quick Toggle (`ordersConfig != null`):**
         - Toggle button (`data-testid="auto-wave-toggle-btn"`) renders `AUTO ON` (emerald) or `AUTO OFF` (amber) and calls `updateOrdersConfig({ auto_generate_pios: nextEnabled })`. If enabling when `auto_mode === 'exact_repeat'` with empty `exact_orders` or `auto_mode === 'exact_queue'` with empty `exact_wave_queue`, redirects via `setOrderModalOpen(true, 'auto')` instead of issuing an invalid API call.
         - Status pill (`data-testid="auto-wave-status-pill"`) summarizes `getAutoModeLabel(ordersConfig)` (`Stat`, `Repeat`, or `Queue ${remaining_exact_waves} left`), `{order_arrival_interval_s}s`, and `Next {formatTimelineTime(next_wave_sim_time)}` when enabled and scheduled; clicking opens the modal directly to the `'auto'` tab.
         - **Guarded Wave-Crossing Sync:** Tracks `lastRefreshedWaveTimeRef` and dispatches `fetchOrdersConfig()` once per wave boundary whenever `snapshot.mode === 'LIVE'`, `ordersConfig.auto_generate_pios` is `true`, and `snapshot.sim_time >= ordersConfig.next_wave_sim_time`, resetting when `activeProfileId`, `activeStateId`, or `next_wave_sim_time` changes.
       - **"Generate Orders" Button:** Calls `setOrderModalOpen(true)` to open `OrderGeneratorModal`.
       - **Primary Route Navigation Strip:** NavLinks for Overview, Zone detail routes (`ZONE_ROUTES`), and `Order Timeline` (`ORDER_TIMELINE_PATH`).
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
       - Interactive time slider spanning `00:00:00` to `max_sim_time` (also houses checkpoint saving controls via `saveState()`).
       - Rendered with an SVG sparkline overlay depicting **SCP Reserve Utilization %** and **Hours of Supply** over simulated time.
       - Dragging the scrubber instantly updates `replaySimTime`, pauses the live engine if needed, and renders the mid-corridor transit positions and stationary inventories at that exact timestamp.
       - Playback controls for replay: `0.5x`, `1x`, `5x`, `10x`, `100x` historical playback.
    7. **`EntityInspector.tsx` (Right-Hand Drawer):**
       - Slides in when an operator clicks any entity.
       - Displays tabs/sections for General Info (Barcode/Code, Type, State, Volume, Weight), Packaging Version (PKV code, dimensions, cases/layer), Cubature limits, and Order Lineage (`RPO`, `PIO`, or `TPO` details including `planned_start_time`, `latest_finish_time`, and route).
    8. **`OrderGeneratorModal.tsx` (Dual-Tab Manual & Auto-Wave Modal):**
       - Syncs `activeTab` from `useSimStore.orderModalTab` (`'manual' | 'auto'`) and calls `fetchOrdersConfig()` on open.
       - **Top-Level Tabs:** `Manual Batch` (`tab-manual-batch`) and `Automatic Waves` (`tab-automatic-waves`, with green/amber `auto-waves-status-dot`).
       - **`Manual Batch` Tab:** Segmented mode toggle between:
         - **`Statistical`:** Preserves the 4 baseline sliders/inputs (`count=5` [1–50], `avgItemsNeeded=4.0` [1.0–20.0], `simultaneousItemsPicked=2` [1–8], `avgCasesPerItem=3.0` [1.0–20.0]) plus a collapsible `Advanced Strategy & Timing` panel (`strategy_name`: `statistical_multi_sku` | `abc_velocity_weighted` | custom, `sku_count_distribution`, `cases_per_item_distribution`, `planned_start_lead_time_s`, `staging_slack_time_s`, and a `Load Active Config Defaults` button). When `ordersConfig.strategy_name` is `'exact'` / `'exact_orders'` and no advanced overrides are toggled, forces `mode: 'statistical'` so manual statistical batches stay valid even during exact auto-wave profiles.
         - **`Exact Orders`:** Embeds `<ExactOrdersEditor testIdPrefix="manual-exact" minOrders={1} />` and submits `{ mode: 'exact', exact_orders: sanitizeExactOrders(exactOrders) }`.
       - **`Automatic Waves` Tab:** Renders `<AutoWaveConfigPanel />` backed by `updateOrdersConfig()`.
    9. **`orders/ExactOrdersEditor.tsx` (Reusable Exact Order Builder):**
       - Multi-order, multi-line SKU builder accepting `orders`, `onChange`, `availableItems`, `targetCubature`, `minOrders`, `testIdPrefix`, and `addOrderLabel`.
       - Renders catalog-backed `<select>` dropdowns (`item_number — name (ABC · cases/lyr · kg)`) with automatic text-input fallback when `availableItems` is empty and preserves unlisted SKUs clearly.
       - Supports add/duplicate/remove order, add/remove SKU line, live aggregated cubature summary pill (`Vol: x/max m³ · Wt: y/max kg` via `estimateExactOrderCubature()`), overflow pallet-split notice (`estimatedPallets`), unknown-SKU warning, and collapsible per-order `simultaneous_items_picked`, `planned_start_lead_time_s`, and `staging_slack_time_s` overrides.
    10. **`orders/AutoWaveConfigPanel.tsx` (Live Automatic Wave Scheduler Panel):**
        - Displays live backend status strip (`Auto-Gen`, `Mode`, `Interval`, `Next Wave`, `Queue Cursor`, and `Refresh` trigger).
        - Provides master `Enable Automatic Wave Generation` toggle (`auto_generate_pios`), `Wave Interval (s)` numeric input with `30s` / `60s` / `120s` / `300s` presets, and `Reschedule pending wave immediately` checkbox (`reschedule_pending_wave`).
        - Mode selector across `statistical`, `exact_repeat` (`ExactOrdersEditor` with `minOrders={0}`), and `exact_queue` (wave cards with move up/down, duplicate, remove, `Completed` / `Next Wave` / `Queued` cursor badges via `getWaveCursorBadge()`, `queue_exhausted_behavior` (`stop` | `fallback_statistical`), and `reset_exact_wave_cursor` checkbox).
        - In `statistical` mode, configures `strategy_name`, `Fixed Wave Batch Size` checkbox + integer input (`auto_wave_batch_size` vs `Auto (derived)` / `null`), `avg_items_needed_per_order`, `sku_count_distribution`, `avg_cases_per_item`, `cases_per_item_distribution`, `simultaneous_items_picked`, `planned_start_lead_time_s`, and `staging_slack_time_s`. Validates via `validateAutoWaveConfigDraft()` before calling `onSave(UpdatePIOConfigRequest)`.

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
  - **Failed Order Generation / Config Validation:** If backend returns HTTP `422` (string or Pydantic validation array `detail`) or a network error on `POST /orders/generate` or `PUT /orders/config`, `services/api.ts` formats the actionable message via `formatValidationDetail()` and displays an inline error banner inside the modal without closing or discarding user edits.

## 5. Verification & Acceptance Criteria
- **Testable Conditions:**
  - In Live mode, connecting to a simulation running at `10,000x` renders smoothly at 30 FPS without browser UI freezing or memory leaks.
  - Pallets (Zone 1, Corridor A, Corridor D, Zone 5) and Trays (Zone 3, Corridor B, Corridor C) have distinct sizes, shapes, colors, and iconography unmistakable to the operator.
  - Clicking a moving Tray or Pallet opens `EntityInspector` displaying its barcode, SKU, case quantity, and parent order.
  - Dragging the timeline scrubber to `sim_time = 1200.0` immediately requests historical state and positions Loading Units mid-transit across corridors with progress values matching `(1200.0 - start_time) / (end_time - start_time)`.
  - Triggering `OrderGeneratorModal` (`Manual Batch` in either `Statistical` with optional advanced overrides or `Exact Orders` via `ExactOrdersEditor`) adds new orders to the queue, visible on Zone 4 Picking Station cards and reflected in Zone 3 Hours-of-Supply immediately via snapshot / WebSocket broadcast.
  - Configuring `Automatic Waves` via `AutoWaveConfigPanel` (`statistical`, `exact_repeat`, or `exact_queue`) and toggling `AUTO ON` / `AUTO OFF` in `ControlHeader` updates `useSimStore.ordersConfig`, reflects `Next` wave time & queue cursor badges accurately, and passes `npm --prefix warehouse_sim/frontend run verify` (`tsc --noEmit && vitest run && vite build`).

