# Historical Replay Recorder & FastAPI Backend (`warehouse_sim/src/simulation/recorder.py` & `warehouse_sim/backend/*.py`)

## 1. Overview & Objective
- **Summary:** Specifies the interval-based historical movement recorder (`warehouse_sim/src/simulation/recorder.py`) and the FastAPI REST + WebSocket backend layer (`warehouse_sim/backend/main.py`, `warehouse_sim/backend/routes.py`, `warehouse_sim/backend/runtime.py`, `warehouse_sim/backend/schemas.py`, `warehouse_sim/backend/websocket.py`). Together, they bridge the deterministic `SCPEngine` and `SimulationManager` with the React Digital Twin UI, supporting **throttled 20–30 Hz live observation** (from `1x` to `10,000x` simulation speed), **point-in-time historical replay / timeline scrubbing** at any arbitrary timestamp `T`, **live PIO configuration updates**, and **manual statistical or exact PIO batch generation**.
- **Scope:**
  - **Included:** Interval-based `MovementLog` and `TelemetrySample` recording and point-in-time state reconstruction (`MovementRecorder`), Pydantic v2 wire schemas (`WarehouseSnapshotPayload`, `ZoneState`, `StationCardState`, `InTransitLU`, `QueuedLU`, `CorridorTelemetry`, `TimelineResponse`, `ZoneDetailResponse`, `OrderTimelineResponse`, `EntityInspectorDetail`, `PIOConfigResponse`, `UpdatePIOConfigRequest`, `GenerateOrdersRequest`, `ExactOrderSpecSchema`), runtime coordination (`RunnerRegistry`, `ProfileRunner`), FastAPI REST endpoints (`/api/health`, `/api/profiles`, `/api/profiles/load`, `/api/simulation/{profile_id}/control`, `/api/simulation/{profile_id}/orders/config`, `/api/simulation/{profile_id}/orders/generate`, `/api/simulation/{profile_id}/orders/timeline`, `/api/simulation/{profile_id}/state`, `/api/simulation/{profile_id}/timeline`, `/api/simulation/{profile_id}/zones/{zone_id}`, `/api/simulation/{profile_id}/entities/{entity_id}`), and the throttled `~30 Hz` WebSocket broadcaster and bidirectional command handler (`/ws/simulation/{profile_id}`).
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
  - `warehouse_sim/src/models.py` & `warehouse_sim/src/database.py`: Adds `MovementLog`, `TelemetrySample`, and `LUStateType` (`IN_STORAGE`, `IN_TRANSIT`, `AT_STATION`) with composite time-interval indexing `(state_id, enter_sim_time, exit_sim_time)` for fast historical range queries.
  - `warehouse_sim/src/simulation/recorder.py`: Implements `MovementRecorder` to log interval transitions during simulation batch windows and reconstruct complete `WarehouseSnapshotPayload` instances for any historical timestamp `T`.
  - `warehouse_sim/src/services/sim_service.py`: Extends `SimulationManager` to invoke `MovementRecorder` hooks, expose `get_pio_config()` / `update_pio_config()`, support statistical and exact overrides in `trigger_pio_batch()`, and expose zone/order timeline queries.
  - `warehouse_sim/backend/schemas.py`: Defines all REST request/response models (including `v5.0` `ExactOrderLineSchema`, `ExactOrderSpecSchema`, `AvailableCatalogItemSchema`, `TargetCubatureSummarySchema`, `PIOConfigResponse`, `UpdatePIOConfigRequest`, extended `GenerateOrdersRequest`, `ZoneDetailResponse`, `OrderTimelineResponse`, and `WSClientCommand`) and re-exports recorder/service DTOs shared with the TypeScript frontend (`warehouse_sim/frontend/src/types/warehouse.ts`).
  - `warehouse_sim/backend/runtime.py`: Implements `RunnerRegistry` (discovering YAML profiles in `config_dir` and managing per-profile `SimulationManager` instances) and `ProfileRunner` (coordinating `asyncio.Lock`-serialized control, `update_pio_config()`, `trigger_pio_batch()`, deep entity inspection, and `~30 Hz` WebSocket broadcasting with explicit `broadcast_snapshot(snapshot)` calls while paused/initialized).
  - `warehouse_sim/backend/routes.py`: Exposes the REST endpoints under `/api/...` and maps domain/validation exceptions (`ProfileNotFoundError`, `StateNotFoundError`, `DomainError`, `ConfigValidationError`, `UnknownPIOStrategyError`, `IncompatibleCubatureError`, `CubatureOverflowError`, `ValueError`, etc.) to `404`/`409`/`422` HTTP status codes.
  - `warehouse_sim/backend/websocket.py`: Manages per-profile WebSocket client connections (`ClientSession`) and dispatches inbound `WSClientCommand` frames (`start`, `pause`, `resume`, `step`, `set_speed`, `scrub`, `live`).
  - `warehouse_sim/backend/main.py`: Configures the FastAPI application (`create_app()`), CORS middleware for localhost dev ports (`5173`, `3000`, and localhost regex), lifespan initialization/shutdown of `RunnerRegistry`, router registration, and `/api/health`.
- **System Flow:**
  1. **Interval Recording During Simulation (`MovementRecorder`):**
     - Whenever a `LoadingUnit` (`PALLET` or `TRAY`) is seeded, enters/exits a storage zone, begins/completes a `TPO` corridor transit, or arrives at/departs from a station, `MovementRecorder` closes the LU's previous open `MovementLog` row (setting `exit_sim_time = current_sim_time`) and inserts a new `MovementLog` row with `enter_sim_time = current_sim_time` and `exit_sim_time = None` (or `arrival_time` for deterministic `IN_TRANSIT` intervals).
     - At every `SCHEDULER_TICK`, `MovementRecorder` appends a `TelemetrySample` row recording `sim_time`, `scp_reserve_trays`, `scp_reserve_utilization_pct`, `hours_of_supply`, and corridor flow rates (`lus_per_min`).
  2. **Live WebSocket Streaming (`~30 Hz` Wall-Clock Cap & Paused/Initialized Broadcasts):**
     - While a simulation is `RUNNING` (at `1x` or `10,000x`), `SCPEngine` updates an in-memory cached `WarehouseSnapshotPayload` at the end of each batch commit window.
     - `ProfileRunner._broadcaster_loop()` runs an `asyncio` loop waking every `33.3ms` (`30 Hz`). While `RUNNING`, it pushes `WarehouseSnapshotPayload` to all `LIVE` sessions whenever `sim_time`, `run_status`, or `speed_multiplier` changes. While paused (`run_status != RUNNING`), the background loop skips duplicate unchanged frames so idle tabs are not flooded.
     - Crucially, `ProfileRunner.update_pio_config()` and `ProfileRunner.trigger_pio_batch()` execute under `self.lock` (`asyncio.Lock`) and explicitly invoke `await self.broadcast_snapshot(snapshot)` right after refreshing the snapshot. Consequently, `LIVE` WebSocket clients immediately receive updated `WarehouseSnapshotPayload` data (including recalculated `scp_reserve_zone.hours_of_supply`, `health_level`, and order/station effects) even when `run_status` is `PAUSED` or `INITIALIZED`.
     - At ultra-high speeds (`1,000x–10,000x`), individual LUs may cross a corridor in less than one `33.3ms` frame; therefore, `WarehouseSnapshotPayload` includes both currently active `in_transit_lus` and aggregated `corridor_telemetry` (`flow_rate_lus_per_min`, `active_transit_count`, `queued_count`) so the UI renders continuous animated token streams alongside exact flow-rate telemetry.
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
  - **Persistence Models for Historical Replay (`warehouse_sim/src/models.py`):**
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

  - **FastAPI Pydantic Schemas (`warehouse_sim/backend/schemas.py` & `warehouse_sim/src/simulation/recorder.py`):**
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
        lane_index: Optional[int] = Field(default=None)

    class QueuedLU(BaseModel):
        tpo_id: UUID
        tpo_number: str
        related_order_number: Optional[str] = None
        loading_aid_type: Literal["PALLET", "TRAY"]
        item_number: str
        quantity_cases: int
        source_zone: str
        target_zone: str
        priority: int
        release_time: float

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
        lane_count: Optional[int] = Field(default=None, ge=1)
        queued_count: int = Field(default=0, ge=0)
        queued_lus: list[QueuedLU] = Field(default_factory=list)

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

  - **v5.0 Modifiable & Exact PIO Wire Schemas (`warehouse_sim/backend/schemas.py`):**
    ```python
    class ExactOrderLineSchema(BaseModel):
        item_number: str = Field(..., min_length=1)  # stripped via validate_item_number_not_blank(); rejects blank
        cases_needed: int = Field(..., ge=1)

    class ExactOrderSpecSchema(BaseModel):
        lines: list[ExactOrderLineSchema] = Field(..., min_length=1)
        simultaneous_items_picked: Optional[int] = Field(default=None, ge=1)
        planned_start_lead_time_s: Optional[float] = Field(default=None, ge=0.0)
        staging_slack_time_s: Optional[float] = Field(default=None, gt=0.0)

        def to_core_spec(self) -> ExactOrderSpec: ...
        @classmethod
        def from_core_spec(cls, spec: ExactOrderSpec) -> "ExactOrderSpecSchema": ...

    class AvailableCatalogItemSchema(BaseModel):
        item_number: str
        name: str
        abc_class: Literal["A", "B", "C"]
        weight_kg_per_case: float
        default_pkv_code: str
        cases_per_layer: int
        layers_per_pallet: int
        case_volume_m3: float

    class TargetCubatureSummarySchema(BaseModel):
        name: str
        loading_aid_code: str
        max_load_volume_m3: float
        max_weight_kg: float

    class PIOConfigResponse(BaseModel):
        profile_id: str
        state_id: UUID
        sim_time: float
        auto_generate_pios: bool
        auto_mode: Literal["statistical", "exact_repeat", "exact_queue"]
        auto_wave_batch_size: Optional[int] = None
        order_arrival_interval_s: float
        strategy_name: str
        avg_items_needed_per_order: float
        sku_count_distribution: Literal["POISSON", "NORMAL", "FIXED"]
        avg_cases_per_item: float
        cases_per_item_distribution: Literal["POISSON", "NORMAL", "UNIFORM", "FIXED"]
        simultaneous_items_picked: int
        planned_start_lead_time_s: float
        staging_slack_time_s: float
        target_outbound_cubature: str
        random_seed: int
        custom_options: dict[str, Any] = Field(default_factory=dict)
        exact_orders: list[ExactOrderSpecSchema] = Field(default_factory=list)
        exact_wave_queue: list[list[ExactOrderSpecSchema]] = Field(default_factory=list)
        queue_exhausted_behavior: Literal["stop", "fallback_statistical"]
        exact_wave_cursor: int
        remaining_exact_waves: int
        next_wave_sim_time: Optional[float] = None
        target_cubature: TargetCubatureSummarySchema
        available_items: list[AvailableCatalogItemSchema] = Field(default_factory=list)
        snapshot: Optional[WarehouseSnapshotPayload] = None

    class UpdatePIOConfigRequest(BaseModel):
        auto_generate_pios: Optional[bool] = None
        auto_mode: Optional[Literal["statistical", "exact_repeat", "exact_queue"]] = None
        auto_wave_batch_size: Optional[int] = Field(default=None, ge=1)
        order_arrival_interval_s: Optional[float] = Field(default=None, gt=0.0)
        strategy_name: Optional[str] = None
        avg_items_needed_per_order: Optional[float] = Field(default=None, gt=0.0)
        sku_count_distribution: Optional[Literal["POISSON", "NORMAL", "FIXED"]] = None
        avg_cases_per_item: Optional[float] = Field(default=None, gt=0.0)
        cases_per_item_distribution: Optional[Literal["POISSON", "NORMAL", "UNIFORM", "FIXED"]] = None
        simultaneous_items_picked: Optional[int] = Field(default=None, ge=1)
        planned_start_lead_time_s: Optional[float] = Field(default=None, ge=0.0)
        staging_slack_time_s: Optional[float] = Field(default=None, gt=0.0)
        target_outbound_cubature: Optional[str] = None
        random_seed: Optional[int] = None
        custom_options: Optional[dict[str, Any]] = None
        exact_orders: Optional[list[ExactOrderSpecSchema]] = None
        exact_wave_queue: Optional[list[list[ExactOrderSpecSchema]]] = None
        queue_exhausted_behavior: Optional[Literal["stop", "fallback_statistical"]] = None
        reset_exact_wave_cursor: Optional[bool] = None
        reschedule_pending_wave: bool = True

        # Partial patch semantics: routes.py extracts payload.model_dump(exclude_unset=True).
        # validate_update_fields() rejects explicit None on all fields except nullable_fields
        # {"auto_wave_batch_size", "reset_exact_wave_cursor"} and rejects empty inner waves in exact_wave_queue.

    class GenerateOrdersRequest(BaseModel):
        count: Optional[int] = Field(default=5, ge=1)
        avg_items_needed: Optional[float] = Field(default=None, gt=0.0)
        simultaneous_items_picked: Optional[int] = Field(default=None, ge=1)
        avg_cases_per_item: Optional[float] = Field(default=None, gt=0.0)
        mode: Optional[Literal["statistical", "exact"]] = None
        strategy_name: Optional[str] = None
        sku_count_distribution: Optional[Literal["POISSON", "NORMAL", "FIXED"]] = None
        cases_per_item_distribution: Optional[Literal["POISSON", "NORMAL", "UNIFORM", "FIXED"]] = None
        planned_start_lead_time_s: Optional[float] = Field(default=None, ge=0.0)
        staging_slack_time_s: Optional[float] = Field(default=None, gt=0.0)
        exact_orders: Optional[list[ExactOrderSpecSchema]] = None

        # validate_generation_mode() enforces:
        # - exact_orders (if supplied) must have len >= 1
        # - mode == "exact" requires non-empty exact_orders
        # - mode == "statistical" forbids exact_orders

    class GenerateOrdersResponse(BaseModel):
        generated_count: int
        pio_numbers: list[str]
        snapshot: WarehouseSnapshotPayload
    ```

  - **Zone Detail & Order Timeline Schemas (`warehouse_sim/backend/schemas.py`):**
    - `ZoneDetailResponse` (`zone_id`, `zone_name`, `metrics`, `sku_breakdown`, `stationary_lus`, `total_lus_count`, `stations: list[ZoneStationDetail]`, `inbound_queues: list[ZoneQueueSummary]`, `outbound_queues: list[ZoneQueueSummary]`, `extra`) provides uncapped zone inventory, station progress, and corridor queue inspection.
    - `OrderTimelineResponse` (`current_sim_time`, `total_orders`, `filtered_orders_count`, `counts_by_stage`, `orders: list[OrderTimelineItem]`) exposes per-PIO `OrderTimelineStage` spans (`PLANNED`, `REPACKING`, `PICKING`, `SHIPPING`, `SHIPPED`, `BLOCKED`).

- **Interfaces & Contracts:**
  - **REST API Endpoints (`warehouse_sim/backend/routes.py` & `warehouse_sim/backend/main.py`):**

    | Method & Path | Request Body / Query Params | Response Schema | Status Codes | Description |
    | :--- | :--- | :--- | :--- | :--- |
    | `GET /api/health` | None | `dict[str, str]` (`{"status": "ok", "version": "2.0.0"}`) | `200 OK` | Liveness check endpoint registered in `warehouse_sim/backend/main.py`. |
    | `GET /api/profiles` | None | `list[ProfileWithStatesDTO]` | `200 OK` | Lists all YAML configurations in `config_dir` (default `warehouse_sim/config/`) and their corresponding saved `SimulationState` and `SimulationCheckpoint` records in SQLite. |
    | `POST /api/profiles/load` | `LoadProfileRequest`: `{ "profile_name": str, "yaml_path": Optional[str], "state_id": Optional[UUID], "new_state_name": Optional[str] }` | `WarehouseSnapshotPayload` | `200 OK`, `400 Bad Request`, `404 Not Found`, `409 Conflict`, `422 Unprocessable Entity` | Loads a YAML configuration (rejecting `yaml_path` outside `config_dir` with `400`) and either initializes a fresh named `SimulationState` or resumes an existing `state_id`. |
    | `POST /api/simulation/{profile_id}/control` | `SimulationControlRequest`: `{ "action": Literal["start", "pause", "resume", "step", "save_state", "set_speed", "rewind", "restart"], "speed": Optional[float], "step_seconds": Optional[float], "checkpoint_name": Optional[str], "target_sim_time": Optional[float] }` | `WarehouseSnapshotPayload` | `200 OK`, `404 Not Found`, `409 Conflict`, `422 Unprocessable Entity` | Executes lifecycle and speed actions (`1` to `10,000`), manual stepping, checkpoint saving, or deterministic rewind/restart. |
    | `GET /api/simulation/{profile_id}/orders/config` | None | `PIOConfigResponse` | `200 OK`, `404 Not Found` | Returns live `PIOGeneratorConfig`, `auto_generate_pios`, `exact_orders`, `exact_wave_queue`, `exact_wave_cursor`, `remaining_exact_waves`, `next_wave_sim_time`, `target_cubature`, and `available_items` catalog metadata (`snapshot` is `None` on GET). |
    | `PUT /api/simulation/{profile_id}/orders/config` | `UpdatePIOConfigRequest` (`exclude_unset=True` partial patch; optional `reset_exact_wave_cursor`, `reschedule_pending_wave = True`) | `PIOConfigResponse` (with refreshed `snapshot`) | `200 OK`, `404 Not Found`, `422 Unprocessable Entity` | Updates live PIO generator config, validates exact SKUs/cubature and strategy/distribution settings, optionally resets cursor / reschedules pending `PIO_WAVE_ARRIVAL`, broadcasts refreshed `snapshot` to `LIVE` WS clients, and returns updated `PIOConfigResponse` (`422` maps `UnknownPIOStrategyError`, `IncompatibleCubatureError`, `CubatureOverflowError`, `ConfigValidationError`, `ValueError`, and `DomainError`). |
    | `POST /api/simulation/{profile_id}/orders/generate` | `GenerateOrdersRequest`: `{ "count": Optional[int] = 5, "avg_items_needed": Optional[float], "simultaneous_items_picked": Optional[int], "avg_cases_per_item": Optional[float], "mode": Optional["statistical" \| "exact"], "strategy_name": Optional[str], "sku_count_distribution": ..., "cases_per_item_distribution": ..., "planned_start_lead_time_s": ..., "staging_slack_time_s": ..., "exact_orders": Optional[list[ExactOrderSpecSchema]] }` | `GenerateOrdersResponse`: `{ "generated_count": int, "pio_numbers": list[str], "snapshot": WarehouseSnapshotPayload }` | `200 OK`, `404 Not Found`, `422 Unprocessable Entity` | Triggers immediate manual statistical or exact PIO batch generation (`mode="statistical"` or `mode="exact"`), updates `hours_of_supply`, broadcasts refreshed `snapshot` to `LIVE` WS clients, and maps `UnknownPIOStrategyError`, `IncompatibleCubatureError`, `CubatureOverflowError`, `ConfigValidationError`, `ValueError`, and `DomainError` to `422`. |
    | `GET /api/simulation/{profile_id}/state` | Query: `?sim_time={timestamp}` (`Optional[float]`, `>= 0.0`, defaults to live state) and `?state_id={uuid}` (`Optional[UUID]`) | `WarehouseSnapshotPayload` | `200 OK`, `404 Not Found`, `422 Unprocessable Entity` | Reconstructs and returns the complete warehouse snapshot at exact `sim_time` (Zones, Stations, Active Orders, Corridors with `queued_lus`, and In-Transit LUs with `progress` in `[0.0, 1.0]`). |
    | `GET /api/simulation/{profile_id}/timeline` | Query: `?state_id={uuid}&max_points={int}` (default `500`, `10 <= max_points <= 5000`) | `TimelineResponse` | `200 OK`, `404 Not Found` | Returns `min_sim_time`, `max_sim_time`, event markers, and downsampled KPI time-series (SCP Reserve utilization % and Hours of Supply) for the replay timeline chart. |
    | `GET /api/simulation/{profile_id}/zones/{zone_id}` | Query: `?sim_time={timestamp}&state_id={uuid}` | `ZoneDetailResponse` | `200 OK`, `404 Not Found`, `422 Unprocessable Entity` | Returns uncapped inventory, stations, and inbound/outbound corridor queue details for a single warehouse zone. |
    | `GET /api/simulation/{profile_id}/orders/timeline` | Query: `?state_id={uuid}&status={str}&stage={str}&limit=500&offset=0` | `OrderTimelineResponse` | `200 OK`, `404 Not Found` | Returns Picking Orders (`PIOs`) with continuous `sim_time` lifecycle stage spans (`PLANNED`, `REPACKING`, `PICKING`, `SHIPPING`, `SHIPPED`, `BLOCKED`) and stage counts. |
    | `GET /api/simulation/{profile_id}/entities/{entity_id}` | Query: `?sim_time={timestamp}` (`Optional[float]`) | `EntityInspectorDetail` | `200 OK`, `404 Not Found` | Returns deep inspection payload for any clicked LU, Station, Zone, RPO, PIO, or TPO (including full item lines, PKV dimensions, cubature limits, and order schedule). |

  - **WebSocket Endpoint (`warehouse_sim/backend/websocket.py` & `warehouse_sim/backend/runtime.py`):**
    - **Route:** `WS /ws/simulation/{profile_id}?state_id={optional_uuid}`
    - **Server-to-Client Frame (`WarehouseSnapshotPayload`):** Immediately sends current snapshot upon connect, broadcasts at up to `~30 Hz` (`1.0 / 30.0`s interval) while `RUNNING`, and broadcasts immediately via `ProfileRunner.broadcast_snapshot(snapshot)` upon control actions (`start`, `pause`, `resume`, `step`, `set_speed`), `PUT /orders/config` (`ProfileRunner.update_pio_config()`), and `POST /orders/generate` (`ProfileRunner.trigger_pio_batch()`).
    - **Paused / Initialized Broadcast Guarantee (`ProfileRunner`):** Both `ProfileRunner.update_pio_config()` and `ProfileRunner.trigger_pio_batch()` acquire `self.lock` (`asyncio.Lock`), apply the mutation via `SimulationManager`, retrieve the refreshed `WarehouseSnapshotPayload`, and call `await self.broadcast_snapshot(snapshot)` directly. This ensures connected `LIVE` WebSocket clients receive immediate UI updates (e.g. updated `hours_of_supply`, `health_level`, and order queue impacts) even when `run_status` is `PAUSED` or `INITIALIZED` and `_broadcaster_loop()` is skipping idle frames.
    - **Client-to-Server Control Frames (`WSClientCommand`):**
      - `{"action": "set_speed", "speed": 1000}` -> Adjusts `SimulationClock` multiplier (`1.0` to `10000.0`).
      - `{"action": "pause"}` -> Pauses simulation at current batch boundary and emits final `LIVE` snapshot.
      - `{"action": "resume"}` / `{"action": "start"}` -> Resumes/starts continuous simulation stream.
      - `{"action": "step", "step_seconds": 10.0}` -> Advances paused simulation by `step_seconds` and broadcasts updated snapshot.
      - `{"action": "live"}` -> Switches connection session back to `LIVE` mode (`replay_sim_time = None`) and sends the current live snapshot.
      - `{"action": "scrub", "sim_time": 1452.5}` -> Switches connection stream to `REPLAY` mode at `sim_time = 1452.5`, invokes `MovementRecorder.reconstruct_snapshot_at(state_id, 1452.5)`, and immediately sends the reconstructed `WarehouseSnapshotPayload`.

  - **`MovementRecorder` Interface (`warehouse_sim/src/simulation/recorder.py`):**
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
  - Calling `GET /api/simulation/default_warehouse/orders/config` returns the active `PIOGeneratorConfig` alongside `exact_wave_cursor`, `remaining_exact_waves`, `next_wave_sim_time`, `target_cubature`, and `available_items`.
  - Calling `PUT /api/simulation/default_warehouse/orders/config` with `UpdatePIOConfigRequest` while `PAUSED` or `INITIALIZED` updates only fields present in `model_fields_set` (`exclude_unset=True`), maps unknown SKUs / cubature overflows / unknown strategies to HTTP `422`, and immediately pushes a refreshed `WarehouseSnapshotPayload` via `ProfileRunner.broadcast_snapshot()`.
  - Triggering `POST /api/simulation/default_warehouse/orders/generate` with statistical overrides (`{"count": 10, "avg_items_needed": 6.0, "simultaneous_items_picked": 4}`) or exact orders (`{"mode": "exact", "exact_orders": [...]}`) immediately creates the requested `PIO` records in SQLite, reflects updated demand in `scp_reserve_zone.hours_of_supply`, and broadcasts the updated snapshot to `LIVE` WebSocket subscribers even when paused.
  - Invoking `rewind` to `T = 600.0` via `POST /api/simulation/default_warehouse/control` prunes `MovementLog` and `TelemetrySample` rows with `enter_sim_time > 600.0` and reopens intervals spanning `600.0`, keeping historical replay, live PIO config state, and deterministic engine rewind 100% consistent.

