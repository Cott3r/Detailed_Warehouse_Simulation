# Historical Replay Recorder & FastAPI Backend (`simulation/recorder.py` & `api/*.py`)

## 1. Overview & Objective
- **Summary:** Specifies the interval-based historical movement recorder (`src/simulation/recorder.py`) and the FastAPI REST + WebSocket backend layer (`src/api/main.py`, `src/api/routes.py`, `src/api/websocket.py`, `src/api/schemas.py`). Together, they bridge the deterministic `SCPEngine` and `SimulationManager` with the React Digital Twin UI, supporting both **throttled 20–30 Hz live observation** (from `1x` to `10,000x` simulation speed) and **point-in-time historical replay / timeline scrubbing** at any arbitrary timestamp `T`.
- **Scope:**
  - **Included:** Interval-based `MovementLog` and `TelemetrySample` recording and point-in-time state reconstruction (`MovementRecorder`), Pydantic v2 wire schemas (`WarehouseSnapshotPayload`, `ZoneState`, `StationCardState`, `InTransitLU`, `CorridorState`, `TimelineResponse`, `EntityInspectorDetail`), FastAPI REST endpoints (`/api/profiles`, `/api/profiles/load`, `/api/simulation/{profile_id}/control`, `/api/simulation/{profile_id}/orders/generate`, `/api/simulation/{profile_id}/state`, `/api/simulation/{profile_id}/timeline`), and the throttled `20–30 FPS` (`33–50ms`) WebSocket broadcaster and bidirectional command handler (`/ws/simulation/{profile_id}`).
  - **Out of Scope:** React component rendering and client-side Zustand state management (covered in [07_React_Frontend_and_Visualization.md](./07_React_Frontend_and_Visualization.md)) and core discrete-event scheduling algorithms (covered in [04_Simulation_Clock_and_Engine.md](./04_Simulation_Clock_and_Engine.md)).
- **Related Docs:**
  - [README.md](./README.md)
  - [01_Domain_Models_and_Persistence.md](./01_Domain_Models_and_Persistence.md)
  - [03_Picking_Order_Generator.md](./03_Picking_Order_Generator.md)
  - [04_Simulation_Clock_and_Engine.md](./04_Simulation_Clock_and_Engine.md)
  - [05_Service_Layer_and_CLI.md](./05_Service_Layer_and_CLI.md)
  - [07_React_Frontend_and_Visualization.md](./07_React_Frontend_and_Visualization.md)

## 2. Architectural Impact & Integration
- **Affected Components:**
  - `src/models.py` & `src/database.py`: Adds `MovementLog`, `TelemetrySample`, and `LUStateType` (`IN_STORAGE`, `IN_TRANSIT`, `AT_STATION`) with composite time-interval indexing `(state_id, enter_sim_time, exit_sim_time)` for fast historical range queries.
  - `src/simulation/recorder.py`: Implements `MovementRecorder` to log interval transitions during simulation batch windows and reconstruct complete `WarehouseSnapshotPayload` instances for any historical timestamp `T`.
  - `src/services/sim_service.py`: Extends `SimulationManager` to invoke `MovementRecorder` hooks, support custom runtime overrides in `trigger_pio_batch()`, and publish latest snapshots to WebSocket subscribers.
  - `src/api/schemas.py`: Defines all REST request/response models and WebSocket frame payloads shared with the TypeScript frontend (`frontend/src/types/warehouse.ts`).
  - `src/api/routes.py`: Exposes the REST endpoints under `/api/...`.
  - `src/api/websocket.py`: Manages per-profile WebSocket client connections, throttles outbound `WarehouseSnapshotPayload` broadcasts to `20–30 Hz` (`33.3ms–50.0ms` wall-clock interval), and dispatches inbound client control frames.
  - `src/api/main.py`: Configures the FastAPI application, CORS middleware, lifespan initialization of `SimulationManager`, and router registration.
- **System Flow:**
  1. **Interval Recording During Simulation (`MovementRecorder`):**
     - Whenever a `LoadingUnit` (`PALLET` or `TRAY`) is seeded, enters/exits a storage zone, begins/completes a `TPO` corridor transit, or arrives at/departs from a station, `MovementRecorder` closes the LU's previous open `MovementLog` row (setting `exit_sim_time = current_sim_time`) and inserts a new `MovementLog` row with `enter_sim_time = current_sim_time` and `exit_sim_time = None` (or `arrival_time` for deterministic `IN_TRANSIT` intervals).
     - At every `SCHEDULER_TICK`, `MovementRecorder` appends a `TelemetrySample` row recording `sim_time`, `scp_reserve_trays`, `scp_reserve_utilization_pct`, `hours_of_supply`, and corridor flow rates (`lus_per_min`).
  2. **Live WebSocket Streaming (`20–30 Hz` Wall-Clock Cap):**
     - While a simulation is `RUNNING` (at `1x` or `10,000x`), `SCPEngine` updates an in-memory cached `WarehouseSnapshotPayload` at the end of each batch commit window.
     - `WebSocketBroadcaster` runs an `asyncio` loop waking every `33.3ms` (`30 Hz`). If `last_broadcast_sim_time != latest_snapshot.sim_time` (or a status change occurred), it pushes the latest `WarehouseSnapshotPayload` to all connected clients for that `profile_id`.
     - At ultra-high speeds (`1,000x–10,000x`), individual LUs may cross a corridor in less than one `33.3ms` frame; therefore, `WarehouseSnapshotPayload` includes both currently active `in_transit_lus` and aggregated `corridor_telemetry` (`flow_rate_lus_per_min`, `completed_transits_in_window`, `active_count`) so the UI renders continuous animated token streams alongside exact flow-rate telemetry.
  3. **Historical Replay & Time-Scrubbing Reconstruction:**
     - When the user pauses live mode or switches to **REPLAY SCRUBBER** mode and drags the timeline slider to `sim_time = T` (via `GET /api/simulation/{profile_id}/state?sim_time=T` or WebSocket `{"action": "scrub", "sim_time": T}`), `MovementRecorder.reconstruct_snapshot_at(state_id, T)` queries `MovementLog` rows satisfying `enter_sim_time <= T AND (exit_sim_time IS NULL OR exit_sim_time >= T)`.
     - Stationary LUs (`state_type == IN_STORAGE` or `AT_STATION`) are grouped into their respective Zones (`Zone 1`, `Zone 3`, `Zone 5`) or Stations (`Zone 2`, `Zone 4`).
     - Moving LUs (`state_type == IN_TRANSIT`) have their exact normalized transit progress computed as:
       $$\text{progress} = \text{clamp}\left(\frac{T - \text{enter\_sim\_time}}{\text{exit\_sim\_time} - \text{enter\_sim\_time}}, 0.0, 1.0\right)$$
       positioning every Pallet and Tray at its exact mid-corridor location on Corridors A, B, C, or D.

```mermaid
sequenceDiagram
    participant UI as React Frontend (Zustand)
    participant WS as FastAPI WebSocket (/ws/simulation/{profile_id})
    participant API as FastAPI REST (/api/...)
    participant SM as SimulationManager & SCPEngine
    participant Rec as MovementRecorder (SQLite)

    UI->>API: GET /api/profiles
    API-->>UI: Profiles & Saved States List
    UI->>API: POST /api/profiles/load (profile_id, state_id)
    API->>SM: load_config() / resume_state()
    UI->>WS: Connect /ws/simulation/{profile_id}
    UI->>WS: {"action": "set_speed", "speed": 1000}
    WS->>SM: set_speed(1000.0)
    loop Every 33ms-50ms Wall-Clock (20-30 Hz Cap)
        SM->>Rec: Batch commit MovementLog & TelemetrySample
        SM-->>WS: Latest in-memory WarehouseSnapshotPayload
        WS-->>UI: Broadcast WarehouseSnapshotPayload JSON
    end
    UI->>WS: {"action": "pause"}
    WS->>SM: pause()
    UI->>API: GET /api/simulation/{profile_id}/timeline
    API->>Rec: Query min/max sim_time & KPI series
    API-->>UI: TimelineResponse (Sparklines & Bounds)
    UI->>WS: {"action": "scrub", "sim_time": 1452.5}
    WS->>Rec: reconstruct_snapshot_at(sim_time=1452.5)
    Rec-->>WS: Reconstructed WarehouseSnapshotPayload (progress 0.0-1.0)
    WS-->>UI: WarehouseSnapshotPayload at T=1452.5
```

## 3. Technical Design
- **Data Models & Schemas:**
  - **Persistence Models for Historical Replay (`src/models.py`):**
    - `LUStateType(str, Enum)`:
      - `IN_STORAGE = "IN_STORAGE"`
      - `IN_TRANSIT = "IN_TRANSIT"`
      - `AT_STATION = "AT_STATION"`
    - `StationVisualStatus(str, Enum)`:
      - `IDLE = "IDLE"`
      - `WAITING_FOR_LU = "WAITING_FOR_LU"`
      - `REPACKING = "REPACKING"`
      - `PICKING = "PICKING"`
      - `BLOCKED_BY_RESERVE_CAPACITY = "BLOCKED_BY_RESERVE_CAPACITY"`
    - `CorridorId(str, Enum)`:
      - `CORRIDOR_A_FORWARD = "CORRIDOR_A_FORWARD"` (`HIGH_BAY_RESERVE -> REPACKING`)
      - `CORRIDOR_A_RETURN = "CORRIDOR_A_RETURN"` (`REPACKING -> HIGH_BAY_RESERVE`)
      - `CORRIDOR_B = "CORRIDOR_B"` (`REPACKING -> PICKING_RESERVE`)
      - `CORRIDOR_C = "CORRIDOR_C"` (`PICKING_RESERVE -> PICKING`)
      - `CORRIDOR_D = "CORRIDOR_D"` (`PICKING -> SHIPPING_BUFFER`)

    | Entity Class | Primary Key | Foreign Keys / Indexes | Fields & Constraints |
    | :--- | :--- | :--- | :--- |
    | `MovementLog` | `id: UUID` | `profile_id: UUID`, `state_id: UUID`, composite index `ix_movement_state_time (state_id, enter_sim_time, exit_sim_time)`, index `ix_movement_lu (state_id, lu_id)` | `lu_id: UUID`, `lu_barcode: str`, `loading_aid_type: LoadingAidType` (`PALLET` \| `TRAY`), `item_id: Optional[UUID]` (`None` if multi-SKU outbound pallet), `item_number: str` (`"MIXED"` for multi-SKU), `pkv_code: str`, `quantity_cases: int`, `quantity_layers: float`, `is_full_pallet: bool`, ` is_homogeneous: bool`, ` is_robot_compatible: bool`, `state_type: LUStateType` (`IN_STORAGE` \| `IN_TRANSIT` \| `AT_STATION`), `location_or_source: str`, `target_location: Optional[str]`, `corridor_id: Optional[CorridorId]`, `enter_sim_time: float`, `exit_sim_time: Optional[float]`, `order_id: Optional[UUID]`, `order_number: Optional[str]` (`RPO-*` / `PIO-*` / `TPO-*`) |
    | `TelemetrySample` | `id: UUID` | `profile_id: UUID`, `state_id: UUID`, composite unique index `(state_id, sim_time)` | `sim_time: float`, `high_bay_pallets: int`, `scp_reserve_trays: int`, `scp_reserve_max_trays: int`, `scp_reserve_utilization_pct: float`, `hours_of_supply: float`, `shipping_buffer_pallets: int`, `corridor_a_fwd_lus_per_min: float`, `corridor_a_ret_lus_per_min: float`, `corridor_b_lus_per_min: float`, `corridor_c_lus_per_min: float`, `corridor_d_lus_per_min: float` |

  - **FastAPI Pydantic Schemas (`src/api/schemas.py`):**
    ```python
    class SKUBreakdownItem(BaseModel):
        item_id: UUID
        item_number: str
        item_name: str
        abc_class: Literal["A", "B", "C"]
        pallet_count: int
        full_pallet_count: int
        partial_pallet_count: int
        total_cases: int

    class StationaryLUSummary(BaseModel):
        lu_id: UUID
        lu_barcode: str
        loading_aid_type: Literal["PALLET", "TRAY"]
        is_full_pallet: bool
        is_homogeneous: bool
        is_robot_compatible: bool
        item_number: str
        pkv_code: str
        cubature_name: str
        quantity_cases: int
        quantity_layers: float
        current_load_volume_m3: float
        max_load_volume_m3: float
        allocated_order_number: Optional[str] = None
        enter_sim_time: float

    class InTransitLU(BaseModel):
        lu_id: UUID
        lu_barcode: str
        tpo_id: UUID
        tpo_number: str
        related_order_number: Optional[str] = None  # RPO-* or PIO-*
        loading_aid_type: Literal["PALLET", "TRAY"]
        is_full_pallet: bool
        is_homogeneous: bool
        item_number: str
        pkv_code: str
        quantity_cases: int
        quantity_layers: float
        corridor_id: CorridorId
        source_zone: str
        target_zone: str
        start_sim_time: float
        end_sim_time: float
        progress: float = Field(..., ge=0.0, le=1.0)

    class CorridorTelemetry(BaseModel):
        corridor_id: CorridorId
        source_zone: str
        target_zone: str
        direction: Literal["FORWARD", "RETURN", "UNIDIRECTIONAL"]
        loading_aid_type: Literal["PALLET", "TRAY"]
        active_transit_count: int
        flow_rate_lus_per_min: float
        high_speed_aggregated_mode: bool
        in_transit_lus: list[InTransitLU]

    class StationCardState(BaseModel):
        station_id: UUID
        station_code: str
        station_type: Literal["REPACKING", "PICKING"]
        operator_type: Literal["ROBOT", "WORKER"]
        status: StationVisualStatus
        active_order_id: Optional[UUID] = None
        active_order_number: Optional[str] = None  # RPO-* or PIO-*
        current_lu_id: Optional[UUID] = None
        current_lu_barcode: Optional[str] = None
        progress_completed: int       # layers_completed (RPO) or cases_stacked (PIO)
        progress_total: int           # layers_to_repack (RPO) or total_cases_needed (PIO)
        progress_pct: float = Field(..., ge=0.0, le=100.0)
        planned_start_time: Optional[float] = None
        latest_finish_time: Optional[float] = None
        staging_countdown_s: Optional[float] = None  # latest_finish_time - current_sim_time

    class HighBayZoneState(BaseModel):
        zone_id: Literal["ZONE_1_HIGH_BAY"] = "ZONE_1_HIGH_BAY"
        total_pallets: int
        full_pallets_count: int
        partial_pallets_count: int
        total_cases: int
        sku_breakdown: list[SKUBreakdownItem]
        sample_lus: list[StationaryLUSummary]

    class SCPReserveZoneState(BaseModel):
        zone_id: Literal["ZONE_3_SCP_RESERVE"] = "ZONE_3_SCP_RESERVE"
        current_trays: int
        inbound_reserved_trays: int
        max_trays: int
        utilization_pct: float
        hours_of_supply: float
        target_hours_of_supply: float
        health_level: Literal["EMERALD", "AMBER", "CRIMSON"]
        sku_tray_counts: dict[str, int]
        sample_trays: list[StationaryLUSummary]

    class ShippingBufferZoneState(BaseModel):
        zone_id: Literal["ZONE_5_SHIPPING_BUFFER"] = "ZONE_5_SHIPPING_BUFFER"
        completed_pallets_count: int
        total_cases_shipped: int
        on_time_pct: float
        outbound_pallets: list[StationaryLUSummary]

    class WarehouseSnapshotPayload(BaseModel):
        profile_id: str
        profile_name: str
        state_id: UUID
        state_name: str
        mode: Literal["LIVE", "REPLAY"]
        run_status: SimulationRunStatus
        sim_time: float
        sim_time_formatted: str
        speed_multiplier: float
        high_speed_aggregation_active: bool
        high_bay_zone: HighBayZoneState
        repacking_stations: list[StationCardState]
        scp_reserve_zone: SCPReserveZoneState
        picking_stations: list[StationCardState]
        shipping_buffer_zone: ShippingBufferZoneState
        corridors: dict[CorridorId, CorridorTelemetry]

    class TimelinePoint(BaseModel):
        sim_time: float
        scp_reserve_trays: int
        scp_reserve_utilization_pct: float
        hours_of_supply: float

    class TimelineEventMarker(BaseModel):
        sim_time: float
        marker_type: Literal["CHECKPOINT", "CAPACITY_BOTTLENECK", "PIO_WAVE"]
        label: str

    class TimelineResponse(BaseModel):
        profile_id: str
        state_id: UUID
        min_sim_time: float
        max_sim_time: float
        current_sim_time: float
        max_trays: int
        target_hours_of_supply: float
        series: list[TimelinePoint]
        markers: list[TimelineEventMarker]
    ```

- **Interfaces & Contracts:**
  - **REST API Endpoints (`src/api/routes.py`):**

    | Method & Path | Request Body / Query Params | Response Schema | Status Codes | Description |
    | :--- | :--- | :--- | :--- | :--- |
    | `GET /api/profiles` | None | `list[ProfileWithStatesDTO]` | `200 OK` | Lists all YAML configurations in `config/` and their corresponding saved `SimulationState` and `SimulationCheckpoint` records in SQLite. |
    | `POST /api/profiles/load` | `LoadProfileRequest`: `{ "profile_name": str, "yaml_path": Optional[str], "state_id": Optional[UUID], "new_state_name": Optional[str] }` | `WarehouseSnapshotPayload` | `200 OK`, `404 Not Found`, `422 Unprocessable Entity` | Loads a YAML configuration and either initializes a fresh named `SimulationState` or resumes an existing `state_id`. |
    | `POST /api/simulation/{profile_id}/control` | `SimulationControlRequest`: `{ "action": Literal["start", "pause", "resume", "step", "save_state", "set_speed", "rewind", "restart"], "speed": Optional[float], "step_seconds": Optional[float], "checkpoint_name": Optional[str], "target_sim_time": Optional[float] }` | `WarehouseSnapshotPayload` | `200 OK`, `404 Not Found`, `409 Conflict`, `422 Unprocessable Entity` | Executes lifecycle and speed actions (`1` to `10,000`), manual stepping, checkpoint saving, or deterministic rewind/restart. |
    | `POST /api/simulation/{profile_id}/orders/generate` | `GenerateOrdersRequest`: `{ "count": int = 5, "avg_items_needed": Optional[float] = None, "simultaneous_items_picked": Optional[int] = None, "avg_cases_per_item": Optional[float] = None }` | `GenerateOrdersResponse`: `{ "generated_count": int, "pio_numbers": list[str], "snapshot": WarehouseSnapshotPayload }` | `200 OK`, `404 Not Found`, `422 Unprocessable Entity` | Triggers the configurable `PickingOrderGenerator` on the fly with optional runtime parameter overrides. |
    | `GET /api/simulation/{profile_id}/state` | Query: `?sim_time={timestamp}` (`Optional[float]`, defaults to `current_sim_time`) and `?state_id={uuid}` (`Optional[UUID]`) | `WarehouseSnapshotPayload` | `200 OK`, `404 Not Found`, `422 Unprocessable Entity` | Reconstructs and returns the complete warehouse snapshot at exact `sim_time` (Zones, Stations, Active Orders, and In-Transit LUs with `progress` in `[0.0, 1.0]`). |
    | `GET /api/simulation/{profile_id}/timeline` | Query: `?state_id={uuid}&max_points={int}` (default `max_points=500`) | `TimelineResponse` | `200 OK`, `404 Not Found` | Returns `min_sim_time`, `max_sim_time`, event markers, and downsampled KPI time-series (SCP Reserve utilization % and Hours of Supply) for the replay timeline chart. |
    | `GET /api/simulation/{profile_id}/entities/{entity_id}` | Query: `?sim_time={timestamp}` (`Optional[float]`) | `EntityInspectorDetail` | `200 OK`, `404 Not Found` | Returns deep inspection payload for any clicked LU, Station, RPO, PIO, or TPO (including full item lines, PKV dimensions, cubature limits, and order schedule). |

  - **WebSocket Endpoint (`src/api/websocket.py`):**
    - **Route:** `WS /ws/simulation/{profile_id}?state_id={optional_uuid}`
    - **Server-to-Client Frame (`WarehouseSnapshotPayload`):** Broadcasts JSON messages at a throttled `20–30 FPS` (`33.3ms–50.0ms` wall-clock interval) during active simulation runs, and immediately upon any state control/scrub command.
    - **Client-to-Server Control Frames (`WSClientCommand`):**
      - `{"action": "set_speed", "speed": 1000}` -> Adjusts `SimulationClock` multiplier (`1.0` to `10000.0`).
      - `{"action": "pause"}` -> Pauses simulation at current batch boundary and emits final `LIVE` snapshot.
      - `{"action": "resume"}` / `{"action": "start"}` -> Resumes/starts continuous simulation stream.
      - `{"action": "step", "step_seconds": 10.0}` -> Advances paused simulation by `step_seconds` and broadcasts updated snapshot.
      - `{"action": "scrub", "sim_time": 1452.5}` -> Switches connection stream to `REPLAY` mode at `sim_time = 1452.5`, invokes `MovementRecorder.reconstruct_snapshot_at(state_id, 1452.5)`, and immediately sends the reconstructed `WarehouseSnapshotPayload`.

  - **`MovementRecorder` Interface (`src/simulation/recorder.py`):**
    ```python
    class MovementRecorder:
        def record_lu_storage_enter(
            self, uow: UnitOfWork, lu: LoadingUnit, area_type: StorageAreaType, sim_time: float, order_number: Optional[str] = None
        ) -> None: ...

        def record_lu_transit_start(
            self, uow: UnitOfWork, lu: LoadingUnit, tpo: TransportOrder, corridor_id: CorridorId, start_sim_time: float, end_sim_time: float
        ) -> None: ...

        def record_lu_station_enter(
            self, uow: UnitOfWork, lu: LoadingUnit, station: Station, order_number: str, sim_time: float
        ) -> None: ...

        def record_lu_decommissioned(
            self, uow: UnitOfWork, lu_id: UUID, sim_time: float
        ) -> None: ...

        def record_telemetry_sample(
            self, uow: UnitOfWork, state: SimulationState, sim_time: float
        ) -> None: ...

        def prune_after_rewind(
            self, uow: UnitOfWork, state_id: UUID, target_sim_time: float
        ) -> None:
            """Deletes MovementLog and TelemetrySample rows with enter_sim_time > target_sim_time
            and resets exit_sim_time = None for intervals where enter_sim_time <= target_sim_time < exit_sim_time."""

        def reconstruct_snapshot_at(
            self, uow: UnitOfWork, state_id: UUID, target_sim_time: float, mode: Literal["LIVE", "REPLAY"] = "REPLAY"
        ) -> WarehouseSnapshotPayload: ...
    ```

- **Core Logic & Rules:**
  - **Normalized Transit Progress Formula:**
    For every `IN_TRANSIT` `LoadingUnit` with `start_sim_time` ($t_{\text{start}}$) and `end_sim_time` ($t_{\text{end}}$) evaluated at timestamp $T$:
    $$\text{progress} = \min\left(1.0, \max\left(0.0, \frac{T - t_{\text{start}}}{\max(10^{-6}, t_{\text{end}} - t_{\text{start}})}\right)\right)$$
  - **Corridor Mapping Rules:**
    Each `TransportOrder` maps deterministically to one of the 5 directional lanes across the 4 Transport Corridors:
    - `source_zone == "HIGH_BAY_RESERVE"` and `target_zone.startswith("REP-")` $\rightarrow$ `CORRIDOR_A_FORWARD` (`PALLET`, full or partial incoming pallet).
    - `source_zone.startswith("REP-")` and `target_zone == "HIGH_BAY_RESERVE"` $\rightarrow$ `CORRIDOR_A_RETURN` (`PALLET`, partially depalletized pallet returning).
    - `source_zone.startswith("REP-")` and `target_zone == "PICKING_RESERVE"` $\rightarrow$ `CORRIDOR_B` (`TRAY`, single-case tray).
    - `source_zone == "PICKING_RESERVE"` and `target_zone.startswith("PICK-")` $\rightarrow$ `CORRIDOR_C` (`TRAY`, sequenced single-case tray).
    - `source_zone.startswith("PICK-")` and `target_zone == "SHIPPING_BUFFER"` $\rightarrow$ `CORRIDOR_D` (`PALLET`, finished inhomogeneous outbound pallet).
  - **Station Status Derivation Rules (`StationVisualStatus`):**
    1. If a Repacking Station has a pending/assigned `RPO` that cannot release trays because `PICKING_RESERVE` free reservable capacity $C_{\text{free}} < M$, status is `BLOCKED_BY_RESERVE_CAPACITY`.
    2. Else if a Station has an assigned `RPO` or `PIO` in `WAITING_FOR_TRANSPORT` (inbound source pallet or first tray is still in transit), status is `WAITING_FOR_LU`.
    3. Else if `station.is_busy == True` and `station_type == REPACKING`, status is `REPACKING`.
    4. Else if `station.is_busy == True` and `station_type == PICKING`, status is `PICKING`.
    5. Otherwise, status is `IDLE`.
  - **SCP Reserve Health Color Gauge Rule (`health_level`):**
    - `CRIMSON`: `utilization_pct >= 95.0` (capacity saturation risk) OR (`hours_of_supply < 0.25 * target_hours_of_supply` and active `PIO` demand exists, indicating starvation risk).
    - `AMBER`: `80.0 <= utilization_pct < 95.0` OR `0.25 * target_hours_of_supply <= hours_of_supply < 0.60 * target_hours_of_supply`.
    - `EMERALD`: Otherwise (`utilization_pct < 80.0` and `hours_of_supply >= 0.60 * target_hours_of_supply`).
  - **Ultra-High-Speed Corridor Aggregation (`1,000x–10,000x`):**
    - When `speed_multiplier >= 1000.0` and `run_status == RUNNING` in `LIVE` mode, `high_speed_aggregation_active` is set to `True`.
    - Each `CorridorTelemetry` computes `flow_rate_lus_per_min` over the trailing `60.0` simulated seconds of `MovementLog` transit entries:
      $$\text{flow\_rate\_lus\_per\_min} = \frac{\text{count}(\text{transits overlapping } [T - 60, T])}{1.0\text{ min}}$$
    - To keep WebSocket frames lightweight at `10,000x`, `in_transit_lus` caps serialized individual tokens at `50` representative LUs per corridor while preserving the exact `active_transit_count` and `flow_rate_lus_per_min`. When paused, in `REPLAY` mode, or at speeds `< 1,000x`, `high_speed_aggregation_active` is `False` and every individual in-transit LU is returned.

## 4. Edge Cases & Error Handling
- **Boundary Conditions:**
  - **Scrubbing Outside Recorded Bounds (`sim_time < 0.0` or `sim_time > max_sim_time`):** Query parameter `sim_time` in `GET /api/simulation/{profile_id}/state` and WebSocket `scrub` commands is clamped to `[0.0, max_sim_time]` (or returns HTTP `422` if negative).
  - **Instantaneous Scrubbing While Live Simulation Is Running:** Sending `{"action": "scrub", "sim_time": T}` over the WebSocket automatically transitions the client view to `REPLAY` mode (and optionally pauses the engine if requested) without corrupting the SQLite writer session.
  - **Large Stationary Inventory in High Bay (`1,000+` Pallets):** `HighBayZoneState.sku_breakdown` returns exact aggregated totals for every SKU (`pallet_count`, `full_pallet_count`, `partial_pallet_count`, `total_cases`), while `sample_lus` is paginated/capped (e.g., top `100` LUs sorted by partial status first, then barcode) so the `30 Hz` WebSocket payload remains `< 64 KB` per frame. Full LU lists are queryable on demand via the Inspector endpoint.
- **Failure Modes:**
  - **WebSocket Slow Consumer / Backpressure:** If a connected browser tab is backgrounded and its WebSocket send buffer backs up beyond `100ms`, `WebSocketBroadcaster` drops intermediate frames for that slow client and sends only the most recent `WarehouseSnapshotPayload` (latest-state-wins coalescing).
  - **Unknown `profile_id` or Unloaded Profile:** Returns HTTP `404 Not Found` with structured JSON `{"detail": "Profile or state not found"}` on REST routes, or closes the WebSocket with code `1008 (Policy Violation)`.

## 5. Verification & Acceptance Criteria
- **Testable Conditions:**
  - Starting the simulation at `10,000x` speed and listening on `WS /ws/simulation/default_warehouse` receives between `20` and `30` `WarehouseSnapshotPayload` messages per wall-clock second (`33ms–50ms` cadence), never flooding the client with thousands of messages per second.
  - Calling `GET /api/simulation/default_warehouse/state?sim_time=450.0` reconstructs the exact warehouse state at `T = 450.0s`, returning only LUs where `enter_sim_time <= 450.0 <= exit_sim_time` (or `exit_sim_time IS NULL`) and computing `progress` in `[0.0, 1.0]` matching `(450.0 - start_sim_time) / (end_sim_time - start_sim_time)`.
  - Triggering `POST /api/simulation/default_warehouse/orders/generate` with `{"count": 10, "avg_items_needed": 6.0, "simultaneous_items_picked": 4}` immediately creates `10` new `PIO` records in SQLite and reflects the updated demand in `scp_reserve_zone.hours_of_supply` on the very next snapshot.
  - Invoking `rewind` to `T = 600.0` via `POST /api/simulation/default_warehouse/control` prunes `MovementLog` and `TelemetrySample` rows with `enter_sim_time > 600.0` and reopens intervals spanning `600.0`, keeping historical replay and deterministic engine rewind 100% consistent.

