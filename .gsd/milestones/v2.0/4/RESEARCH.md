# Phase 4 Research: Historical Replay Scrubber, Entity Inspector, Order Generator Modal & E2E Verification

> **Researched**: 2026-11-14 | **Phase**: 4 | **Discovery Level**: 2

---

## 1. Existing Phase 3 Frontend Integration Surface (`warehouse_sim/frontend/src/`)

### 1.1 Layout Slots & Boot Sequence (`App.tsx`)
- **Entity Inspector Slot (`App.tsx:105-110`)**:
  - `<aside id="entity-inspector-slot" data-testid="entity-inspector-slot" className="w-0 overflow-hidden transition-all duration-200 bg-slate-900 border-l border-slate-800" aria-label="Entity Inspector Panel" />`
  - Phase 4 `EntityInspector` must mount inside this `<aside>` and expand width (e.g., `w-96` vs `w-0`) when `selectedEntityId !== null`, preserving `id="entity-inspector-slot"` and `data-testid="entity-inspector-slot"` (asserted by `warehouse_sim/frontend/src/__tests__/App.test.tsx:138`).
- **Replay Timeline Slot (`App.tsx:114-119`)**:
  - `<footer id="replay-timeline-slot" data-testid="replay-timeline-slot" className="w-full bg-slate-900 border-t border-slate-800 shrink-0" aria-label="Replay Timeline Scrubber" />`
  - Phase 4 `ReplayTimeline` must mount inside this `<footer>`, preserving `id="replay-timeline-slot"` and `data-testid="replay-timeline-slot"` (asserted by `App.test.tsx:139`).
- **Order Generator Modal Mount**:
  - Not yet mounted in `App.tsx`; `ControlHeader.tsx:307` already invokes `setOrderModalOpen(true)`. `App.tsx` should render `<OrderGeneratorModal />` conditionally or controlled by `isOrderModalOpen` from `useSimStore`.
- **Auto-Boot Sequence (`App.tsx:16-42`)**:
  - On mount, calls `fetchProfiles()`, then calls `loadProfile(targetProfile)` prioritizing `'default_warehouse'`, then connects WebSocket via `connectWebSocket(profileName, snapshot.state_id)` (`useSimStore.ts:129`).

### 1.2 Zustand Store (`warehouse_sim/frontend/src/store/useSimStore.ts`)
- **Existing State Fields (`useSimStore.ts:22-41`)**:
  - Profile & Snapshot: `profiles`, `activeProfileId`, `activeStateId`, `snapshot`, `isConnected`, `isReconnecting`, `reconnectAttempt`, `lastError`.
  - Playback & Mode: `mode: SimMode` (`'LIVE' | 'REPLAY'`), `speedMultiplier: number`, `isSavingState: boolean`.
  - Entity Inspection: `selectedEntityId: string | null`, `selectedEntityType: EntityType | null`, `selectedEntityDetail: EntityInspectorDetail | null`, `isLoadingEntityDetail: boolean`.
  - Order Modal: `isOrderModalOpen: boolean`.
  - Replay & Timeline: `replaySimTime: number | null`, `timelineData: TimelineResponse | null`.
- **Existing Actions (`useSimStore.ts:43-62`)**:
  - `fetchProfiles()`, `loadProfile(profileName, stateId?)`, `connectWebSocket(profileId, stateId?)`, `disconnectWebSocket()`.
  - `play()`, `pause()`, `step(stepSeconds?)`, `setSpeed(speed)`, `saveState(checkpointName)`.
  - `generateOrders(req)` (`useSimStore.ts:281-296`): calls `api.generateOrders(activeProfileId, req)`, updates `snapshot` on success, sets `lastError` and rethrows on error.
  - `setMode(mode)` (`useSimStore.ts:298-300`), `scrubToTime(simTime)` (`useSimStore.ts:302-313`), `fetchTimeline(maxPoints?)` (`useSimStore.ts:356-371`).
  - `selectEntity(entityId, entityType)` (`useSimStore.ts:315-341`), `clearSelectedEntity()` (`useSimStore.ts:343-350`), `setOrderModalOpen(open)` (`useSimStore.ts:352-354`).
- **Integration Gaps Identified in `useSimStore.ts` for Phase 4**:
  1. **`setMode('LIVE')` Backend Session Sync (`useSimStore.ts:298-300` vs `backend/websocket.py:64-95`)**: Currently `setMode('LIVE')` only updates local Zustand `mode` without notifying the backend WebSocket session. On the backend, once `scrub` is sent, `session.mode` becomes `'REPLAY'` (`websocket.py:85`) and `_broadcaster_loop` (`runtime.py:154`) skips sending live frames to that session until a `LIVE` command (`start`, `resume`, `pause`, `step`, `set_speed`) is received (`websocket.py:64-65`). Returning to `LIVE` from `REPLAY` must also fetch/sync the live snapshot (e.g., via `api.getSimulationState(activeProfileId)` and/or sending a WS state-sync/pause/resume command or reconnecting WS) so live streaming resumes.
  2. **Missing `rewindToTime` Store Action**: `types/warehouse.ts:268` (`SimulationControlRequest`) and `api.ts:128` (`controlSimulation`) already support `action: 'rewind'` with `target_sim_time`, but `useSimStore.ts` has no `rewindToTime(targetSimTime: number)` action yet. Rewinding should also refresh `timelineData` and update `snapshot` / `replaySimTime`.
  3. **Timeline Auto-Fetch / Refresh**: `fetchTimeline()` exists (`useSimStore.ts:356-371`) but is never invoked automatically in `loadProfile`, `saveState`, `generateOrders`, or `ReplayTimeline` mount. `ReplayTimeline` (or store lifecycle) needs to fetch and periodically/event-driven refresh `timelineData`.
  4. **Replay Playback State (`Documentation/07_React_Frontend_and_Visualization.md:199-200`)**: `isReplayPlaying` and `replaySpeed` (`0.5x | 1x | 5x | 10x | 100x`) are not yet in `useSimStore.ts` (can be added to store or managed cleanly with store sync).

### 1.3 API Client & WebSocket Handlers (`services/api.ts` & `services/websocket.ts`)
- **`api.ts` (`warehouse_sim/frontend/src/services/api.ts:104-226`)**:
  - `getHealth()`, `getProfiles()`, `loadProfile(req)`, `controlSimulation(profileId, req)`, `generateOrders(profileId, req)`, `getSimulationState(profileId, simTime?, stateId?)`, `getTimeline(profileId, stateId?, maxPoints?)`, `getEntityDetail(profileId, entityId, simTime?)`.
  - Structured `ApiError(status, message, details)` (`api.ts:26-36`) extracts FastAPI `detail` or `message` strings cleanly for modal/banner error display.
- **`websocket.ts` (`warehouse_sim/frontend/src/services/websocket.ts:59-199`)**:
  - `SimWebSocketClient` connects to `/ws/simulation/{profileId}?state_id={stateId}`.
  - `onmessage` (`websocket.ts:111-124`) discriminates `data.type === 'error'` (`onError`) vs `WarehouseSnapshotPayload` (`onSnapshot`).
  - `useSimStore.ts:151-160` updates `snapshot`, `mode: snapshot.mode`, and `speedMultiplier: snapshot.speed_multiplier` on every `onSnapshot` frame — so WS `scrub` responses (`mode: 'REPLAY'`) automatically update `snapshot` and `mode`.
  - Exponential backoff `[1000, 2000, 5000]` ms (`websocket.ts:28`).

### 1.4 Existing Entity Click Triggers (`WarehouseMap.tsx`, `ZoneCard.tsx`, `TransitCorridor.tsx`)
- `WarehouseMap.tsx:45,389-530` passes `selectEntity` as `onSelectEntity` to all 5 `TransitCorridor` lanes and all 5 `ZoneCard` zones.
- `TransitCorridor.tsx:188-191,243-246`: Clicking or pressing `Enter` on any in-transit Pallet or Tray invokes `onSelectEntity?.(lu.lu_id, 'LU')`.
- `ZoneCard.tsx`:
  - `ZoneCard.tsx:308` (Zone 1 `sample_lus`), `ZoneCard.tsx:547` (Zone 3 `sample_trays`), `ZoneCard.tsx:755` (Zone 5 `outbound_pallets`), `ZoneCard.tsx:400` (Zone 2 `st.current_lu_id`) invoke `onSelectEntity?.(id, 'LU')`.
  - `ZoneCard.tsx:363` (Zone 2 station card) and `ZoneCard.tsx:604` (Zone 4 station card) invoke `onSelectEntity?.(st.station_id, 'STATION')`.
  - `ZoneCard.tsx:383` (Zone 2 active order) invokes `onSelectEntity?.(st.active_order_id, 'RPO')`.
  - `ZoneCard.tsx:624` (Zone 4 active order) invokes `onSelectEntity?.(st.active_order_id, 'PIO')`.
  - *Note*: Zone 1, Zone 3, and Zone 5 headers (`ZoneCard.tsx:206-223`, `454-471`, `695-710`) do not currently dispatch `onSelectEntity('ZONE_1_HIGH_BAY', 'ZONE')`, etc., even though `runtime.py:695-735` explicitly resolves those zone aliases. Adding header click triggers (or supporting `ZONE` in `EntityInspector`) is straightforward and non-breaking.

---

## 2. Backend REST & WebSocket Contracts (`warehouse_sim/backend/` & `recorder.py`)

### 2.1 Timeline Telemetry & Event Markers (`/api/simulation/{profile_id}/timeline`)
- **Endpoint (`routes.py:218-243`)**: `GET /api/simulation/{profile_id}/timeline?state_id={Optional[UUID]}&max_points={int}` (`default=500`, `ge=10`, `le=5000`).
- **Response (`schemas.py:26-28` -> `recorder.py:191-219`)**: `TimelineResponse`:
  - `profile_id: str`, `state_id: UUID`, `min_sim_time: float`, `max_sim_time: float`, `current_sim_time: float`, `max_trays: int`, `target_hours_of_supply: float`
  - `series: list[TimelinePoint]`, each containing `{ sim_time, scp_reserve_trays, scp_reserve_utilization_pct, hours_of_supply }`.
  - `markers: list[TimelineEventMarker]`, each containing `{ sim_time, marker_type: "CHECKPOINT" | "CAPACITY_BOTTLENECK" | "PIO_WAVE", label }`.
- **Implementation Notes (`recorder.py:1221-1297`)**:
  - Uniformly downsamples `TelemetrySample` rows to `max_points` while preserving the final sample (`recorder.py:1258-1264`).
  - When no `TelemetrySample` rows exist yet, returns `min_sim_time = 0.0`, `max_sim_time = state.sim_time`, `series = []` (`recorder.py:1251-1254`).
  - Currently populates `markers` from `uow.states.list_checkpoints(state_id)` with `marker_type="CHECKPOINT"` (`recorder.py:1277-1285`); `CAPACITY_BOTTLENECK` and `PIO_WAVE` are valid schema literals (`recorder.py:204`, `warehouse.ts:205`) that the frontend should style distinctly even if only `CHECKPOINT` markers are emitted initially.

### 2.2 Deep Entity Inspection (`/api/simulation/{profile_id}/entities/{entity_id}`)
- **Endpoint (`routes.py:246-272`)**: `GET /api/simulation/{profile_id}/entities/{entity_id}?sim_time={Optional[float]}`.
- **Response (`schemas.py:116-128`)**: `EntityInspectorDetail`:
  - `entity_id: str`, `entity_type: "LU" | "STATION" | "ZONE" | "RPO" | "PIO" | "TPO"`, `name: str`, `status: Optional[str]`, `general_info: dict`, `packaging_version: Optional[dict]`, `cubature: Optional[dict]`, `order_lineage: Optional[dict]`, `items: Optional[list[dict]]`, `raw_data: Optional[dict]`.
  - Returns `404` with `detail="Entity not found"` (`routes.py:266-270`) when unresolved.
- **Resolution Rules Across All Entity Types (`runtime.py:261-775`)**:
  1. **`LU` (`runtime.py:275-415`, plus decommissioned fallback `runtime.py:737-773`)**:
     - Resolves by `LoadingUnit.id` (UUID) or `LoadingUnit.lu_barcode`.
     - Populates `general_info` (`barcode`, `loading_aid_name`, `loading_aid_type`, `current_area`, `current_station_id`, `in_transit_tpo_id`, `is_homogeneous`, `is_robot_compatible`, `allocated_to_order_id`; plus if `sim_time` matches a `MovementLog` interval: `sim_time`, `location_or_source`, `target_location`, `state_type`, optional `corridor_id`).
     - Populates `packaging_version` (`pkv_code`, `description`, `cases_per_layer`, `layers_per_pallet`, `total_cases_per_pallet`, `case_weight_kg`, `case_length_m`, `case_width_m`, `case_height_m`, `case_volume_m3`), `cubature` (`cubature_code`, `max_load_volume_m3`, `max_total_volume_m3`, `max_weight_kg`, `current_load_volume_m3`, `current_total_volume_m3`), `order_lineage` (`order_type: "PIO" | "RPO"`, `order_id`, `order_number`, `status`), `items` (`item_id`, `item_number`, `description`, `pkv_id`, `pkv_code`, `case_quantity`, `layer_quantity`), and `raw_data`.
     - If LU was consumed/decommissioned from live `LoadingUnit` table, falls back to latest `MovementLog` (`runtime.py:738-773`), returning `status="DECOMMISSIONED"` (if `exit_sim_time is not None`) and historical attributes (`barcode`, `loading_aid_type`, `item_number`, `pkv_code`, `quantity_cases`, `quantity_layers`, `last_location`, `last_target`, `enter_sim_time`, `exit_sim_time`, `order_number`).
  2. **`STATION` (`runtime.py:417-484`)**:
     - Resolves by `RepackingStation.id` (UUID) or `station_code` (e.g., `RS-ROBOT-01`, `PS-ROBOT-01`).
     - `status`: `"BUSY"` or `"IDLE"`.
     - `general_info`: `station_code`, `station_type`, `operator_type`, `processing_time_per_unit_s`, `is_busy`, `active_order_id`, `available_at_sim_time`, `current_lu_barcode`, `current_lu_id`.
     - `order_lineage`: RPO (`order_type`, `order_id`, `rpo_number`, `status`, `cases_to_yield`, `layers_completed`) or PIO (`order_type`, `order_id`, `pio_number`, `status`, `cases_required`, `cases_picked`).
  3. **`PIO` (`runtime.py:486-571`)**:
     - Resolves by `PickingOrder.id` (UUID) or `pio_number`.
     - `general_info`: `pio_number`, `status`, `total_cases_required`, `total_cases_picked`, `target_station_code`, `outbound_lu_barcode`, `planned_start_time`, `planned_finish_time`, `latest_finish_time`, `actual_start_time`, `actual_finish_time`.
     - `cubature`: target outbound cubature limits; `items`: `PickingOrderLine` list (`line_sequence`, `item_id`, `item_number`, `description`, `pkv_code`, `cases_required`, `cases_allocated_in_reserve`, `cases_picked`).
  4. **`RPO` (`runtime.py:573-640`)**:
     - Resolves by `RepackingOrder.id` (UUID) or `rpo_number`.
     - `general_info`: `rpo_number`, `item_number`, `item_description`, `layers_to_repack`, `cases_to_yield`, `layers_completed`, `source_lu_barcode`, `target_station_code`, `planned_start_time`, `planned_finish_time`, `latest_finish_time`, `actual_start_time`, `actual_finish_time`.
     - `packaging_version`: PKV specs.
  5. **`TPO` (`runtime.py:642-684`)**:
     - Resolves by `TransportOrder.id` (UUID) or `tpo_number`.
     - `general_info`: `tpo_number`, `lu_barcode`, `source_zone`, `target_zone`, `priority`, `transit_duration_s`, `release_time`, `start_time`, `arrival_time`, `related_rpo_id`, `related_pio_id`.
  6. **`ZONE` (`runtime.py:686-735`)**:
     - Resolves by `StorageArea.id` (UUID), `name`, `area_type`, or zone alias (`ZONE_1_HIGH_BAY`, `ZONE_3_SCP_RESERVE`, `ZONE_5_SHIPPING_BUFFER`).
     - `general_info`: `name`, `area_type`, `max_capacity_units`, `current_units_count`, `reserved_inbound_count`.

### 2.3 On-Demand Order Generation (`/api/simulation/{profile_id}/orders/generate`)
- **Endpoint (`routes.py:147-180`)**: `POST /api/simulation/{profile_id}/orders/generate`.
- **Request (`schemas.py:65-72`)**: `GenerateOrdersRequest`:
  - `count: int = Field(default=5, ge=1)`
  - `avg_items_needed: Optional[float] = Field(default=None, gt=0.0)`
  - `simultaneous_items_picked: Optional[int] = Field(default=None, ge=1)`
  - `avg_cases_per_item: Optional[float] = Field(default=None, gt=0.0)`
- **Response (`schemas.py:74-79`)**: `GenerateOrdersResponse` (`generated_count: int`, `pio_numbers: list[str]`, `snapshot: WarehouseSnapshotPayload`).
- **Behavior (`sim_service.py:802-858`)**: Applies runtime overrides to `pio_generator` config (`avg_items_needed_per_order`, `simultaneous_items_picked`, `avg_cases_per_item`), persists orders, syncs RNG, recomputes `hours_of_supply`, records a `TelemetrySample`, and updates `_cached_snapshot`. Returns `404` on `StateNotFoundError` and `422` on `ValueError` or validation failure.

### 2.4 Historical Scrubbing & Deterministic Rewind
- **Non-Destructive Historical Scrubbing**:
  - **WebSocket (`websocket.py:78-95`, `schemas.py:107-113`)**: Client sends `{"action": "scrub", "sim_time": T}`. Server validates `sim_time is not None`, sets `session.mode = "REPLAY"`, `session.replay_sim_time = T`, calls `runner.manager.get_snapshot(sim_time=T, mode="REPLAY")` -> `recorder.reconstruct_snapshot_at`, and sends `WarehouseSnapshotPayload` (`mode="REPLAY"`) to that client. `_broadcaster_loop` (`runtime.py:154`) excludes sessions with `mode != "LIVE"`, preventing live frames from overwriting the scrubbed view.
  - **REST (`routes.py:182-216`)**: `GET /api/simulation/{profile_id}/state?sim_time={T}&state_id={UUID}`. Rejects `sim_time < 0.0` with HTTP `422`. Returns `WarehouseSnapshotPayload` with `mode="REPLAY"` when `sim_time` is supplied, or `mode="LIVE"` when omitted.
- **Destructive Deterministic Rewind (`control` `rewind`)**:
  - **REST (`routes.py:114-145`, `schemas.py:46-62`)**: `POST /api/simulation/{profile_id}/control` with `{"action": "rewind", "target_sim_time": T}`.
  - **Behavior (`runtime.py:224-228` -> `sim_service.py:623-646`)**: Auto-pauses if running, calls `SCPEngine.rewind_to_time(target_sim_time)`, restores nearest checkpoint `<= T`, calls `MovementRecorder.prune_after_rewind` (deletes `MovementLog`/`TelemetrySample` after `T` and reopens intervals spanning `T`), deterministically replays events to `T`, and rebuilds `_cached_snapshot` (`mode="LIVE"`). Returns `422` on `InvalidRewindTargetError` (e.g., `T < 0.0` or `T > current_sim_time`) or missing `target_sim_time`.

---

## 3. UI/UX Specifications (`Documentation/07_React_Frontend_and_Visualization.md`, `SPEC.md`, `ROADMAP.md`)

### 3.1 `ReplayTimeline.tsx` (`07_React_Frontend_and_Visualization.md:195-201,260-264,296`, `ROADMAP.md:35`)
- **Mount**: Inside `#replay-timeline-slot` (`App.tsx:114-119`).
- **Scrubber Slider**: Interactive range slider spanning `[min_sim_time, max_sim_time]` (clamped strictly to `[0.0, max_sim_time]`) displaying formatted `HH:MM:SS` current/max timestamps. Dragging/changing the slider immediately calls `scrubToTime(T)`, enters `REPLAY` mode, and renders mid-corridor `InTransitLU` positions and zone inventories at `T`.
- **Dual-Metric SVG Sparkline**: SVG overlay above/behind the scrubber depicting:
  - **SCP Reserve Utilization %** (`scp_reserve_utilization_pct`, `0%–100%`) from `timelineData.series`.
  - **Hours of Supply** (`hours_of_supply`, with target threshold line `target_hours_of_supply`) from `timelineData.series`.
- **Event Markers**: Renders discrete markers from `timelineData.markers` (`CHECKPOINT`, `CAPACITY_BOTTLENECK`, `PIO_WAVE`) positioned proportionally along `[min_sim_time, max_sim_time]` with tooltips and click-to-scrub behavior.
- **Replay Playback & Engine Rewind**:
  - Historical replay Play/Pause button and speed selector pills (`0.5x`, `1x`, `5x`, `10x`, `100x` per `07_React_Frontend_and_Visualization.md:200,264`) advancing `replaySimTime` across `[min_sim_time, max_sim_time]`.
  - Action to return to `LIVE` mode (re-syncing backend session) and optional `"Rewind Simulation Here"` button invoking `rewindToTime(replaySimTime)` with confirmation/guard so historical scrubbing vs. destructive rewind remain clearly separated.

### 3.2 `EntityInspector.tsx` (`07_React_Frontend_and_Visualization.md:32-33,265-267`, `ROADMAP.md:16,35`)
- **Mount**: Slide-over right-hand drawer inside `#entity-inspector-slot` (`App.tsx:105-110`), open when `selectedEntityId !== null`.
- **Entity Coverage**: Handles all 6 `EntityType`s (`LU`, `STATION`, `ZONE`, `RPO`, `PIO`, `TPO`) returned in `selectedEntityDetail` (`EntityInspectorDetail`), with loading spinner (`isLoadingEntityDetail`), error state (`lastError`), and Close (`X`) button calling `clearSelectedEntity()`.
- **Tabs / Sections (`07_React_Frontend_and_Visualization.md:267`)**:
  - **Header**: Entity type pill, `name` (barcode / station code / order number), `status` badge, and close button.
  - **General Info**: Formatted attributes from `general_info` (barcode, loading aid, area/station, homogeneous/robot-compatible flags, timestamps, route `source_zone -> target_zone`, etc.).
  - **Packaging Version (`packaging_version`)**: PKV code, description, cases/layer, layers/pallet, case weight (kg), case dimensions ($L \times W \times H$ m) and volume ($\text{m}^3$).
  - **Cubature Limits (`cubature`)**: Cubature code, max load volume $\text{m}^3$, max total volume $\text{m}^3$, max weight kg, and live load volume utilization bar when `current_load_volume_m3` is present.
  - **Order Lineage & Schedule (`order_lineage` + schedule timestamps)**: Parent/active `RPO`, `PIO`, or `TPO` card with clickable drill-down (`selectEntity(orderId, orderType)`), plus clickable `current_lu_id`, `in_transit_tpo_id`, `related_rpo_id`, `related_pio_id` cross-links and `planned_start_time` / `latest_finish_time` / `actual_start_time`.
  - **Items / Order Lines (`items`)**: Tabular breakdown of LU SKU items (`item_number`, `pkv_code`, `case_quantity`, `layer_quantity`) or PIO order lines (`line_sequence`, `item_number`, `cases_required`, `cases_allocated_in_reserve`, `cases_picked`).

### 3.3 `OrderGeneratorModal.tsx` (`07_React_Frontend_and_Visualization.md:268-270,299`, `ROADMAP.md:35`)
- **Trigger & Mount**: Opened when `isOrderModalOpen === true` (triggered from `ControlHeader.tsx:307`), closed via Cancel/Backdrop/Escape/`X` calling `setOrderModalOpen(false)`.
- **Form Controls & Validation Rules** (aligned with `schemas.py:65-72` and `07_React_Frontend_and_Visualization.md:269`):
  - `count` ("Order Count"): slider + numeric input, integer `1–50` (backend `ge=1`), default `5`.
  - `avg_items_needed` ("Average SKUs per Order"): slider + numeric input, float `> 0.0` (e.g., `1–20`, default `4`).
  - `simultaneous_items_picked` ("Simultaneous Items Picked"): slider + numeric input, integer `>= 1` (e.g., `1–8`, default `2`).
  - `avg_cases_per_item` ("Average Cases per SKU"): slider + numeric input, float `> 0.0` (e.g., `1–20`, default `3`).
- **Submission & Error Handling (`07_React_Frontend_and_Visualization.md:299`)**:
  - Disables submit button with loading indicator while calling `generateOrders(payload)`.
  - On backend error (e.g., HTTP 422/404 or stockout), displays an actionable error alert/toast **inside the modal without closing it**.
  - On success, displays confirmation with `generated_count` and `pio_numbers` (or auto-closes after user acknowledgment), while `useSimStore.generateOrders` immediately updates `snapshot` (reflected in Zone 4 station cards and Zone 3 Hours of Supply).

---

## 4. Feasible Automated E2E Verification Setup in This Environment

### 4.1 Environment Tooling Observed
- **Python Environment**: In this worktree, `warehouse_sim/.venv` is absent (gitignored), while the main repository at `/home/astegger/Documents/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/.venv` has Python 3.13 + `fastapi`, `uvicorn[standard]`, `websockets`, `httpx`, `pytest`, `sqlmodel`, `pydantic`, `numpy`, `pyyaml`. Running pytest/python from the worktree requires `PYTHONPATH=.` with that `.venv/bin/python` (or `pytest`).
- **Node / Frontend**: `node` `v24.16.0` and `npx` are on PATH; `node_modules` for `warehouse_sim/frontend/` resides in the main repo (`/home/astegger/Documents/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/frontend/node_modules`) unless installed/linked in the worktree.
- **Browser Automation**: `/usr/bin/google-chrome` (`156.0.8078.79`) is installed; `playwright` is **not** installed in `.venv` (`ModuleNotFoundError: No module named 'playwright'`).

### 4.2 Recommended Multi-Layer E2E Verification Strategy
1. **Layer 1 — Backend Full-Stack FastAPI + WebSocket E2E Test Suite (`warehouse_sim/tests/test_e2e_backend_digital_twin.py`)**:
   - Uses `TestClient(create_app(db_url=f"sqlite:///{tmp_path / 'e2e.db'}"))` (never touching `warehouse_sim/src/data/`).
   - Exercises the complete lifecycle end-to-end:
     - `GET /api/profiles` -> `POST /api/profiles/load` (`default_warehouse`) -> WS `/ws/simulation/default_warehouse`.
     - Live `10,000x` streaming (`set_speed: 10000` + `start`), asserting `20–35` frames/sec wall-clock cadence, `high_speed_aggregation_active === true`, frame payload `< 64 KB`, and `sim_time` progression.
     - `pause` -> `POST /orders/generate` with overrides (`count`, `avg_items_needed`, `simultaneous_items_picked`, `avg_cases_per_item`), asserting `generated_count`, `pio_numbers`, and updated `hours_of_supply` in snapshot.
     - `GET /timeline` asserting `series` (`TelemetrySample` points) and `CHECKPOINT` markers.
     - Historical scrubbing via both WS `{"action": "scrub", "sim_time": T}` and `GET /state?sim_time=T`, verifying `mode == "REPLAY"` and mid-corridor `InTransitLU` tokens with `0.0 < progress < 1.0`.
     - Deep inspection `GET /entities/{id}` across `STATION`, `LU` (stationary & in-transit & decommissioned), `PIO`, `RPO`, `TPO`, and `ZONE`.
     - Deterministic rewind `POST /control` (`action: "rewind", target_sim_time: T_ckpt`) verifying pre-rewind vs. post-rewind snapshot/timeline parity and `compute_state_digest()` determinism.
2. **Layer 2 — Frontend Vitest Integration & Build Verification**:
   - Component unit/integration tests: `ReplayTimeline.test.tsx`, `EntityInspector.test.tsx`, `OrderGeneratorModal.test.tsx`, expanded `useSimStore.test.ts` (rewind, replay playback, mode switch sync), and integrated `App.test.tsx` (map click -> `EntityInspector` drawer opens; Generate Orders click -> `OrderGeneratorModal` submits; `ReplayTimeline` renders sparkline, markers, and scrubs).
   - `tsc --noEmit && vitest run && vite build` (`npm run verify`) confirming zero TypeScript errors, 100% test pass, and clean production bundle.
3. **Layer 3 — Live Server + Headless Chrome Smoke Verification (No New Dependencies Required)**:
   - Launch `uvicorn warehouse_sim.backend.main:app --host 127.0.0.1 --port 8000` (with isolated temp DB or dedicated test runner) and `vite preview --port 3000` (or `vite --port 3000`, which proxies `/api` and `/ws` per `warehouse_sim/frontend/vite.config.ts:13-25`).
   - Run a targeted Python `httpx` + `websockets` verification script against `http://127.0.0.1:8000` and `ws://127.0.0.1:8000/ws/simulation/default_warehouse` to confirm real TCP socket streaming at `10,000x` and REST round-trips.
   - Run `/usr/bin/google-chrome --headless --disable-gpu --virtual-time-budget=5000 --dump-dom http://127.0.0.1:3000` to confirm the built React SPA boots against the live backend and renders `WAREHOUSE DIGITAL TWIN` and warehouse zones in DOM. *(Playwright browser interaction tests are infeasible without installing `playwright`.)*

---

## 5. Unresolved / Unknown Items
1. **Worktree `node_modules` and `.venv` Linking**: In this isolated worktree, `warehouse_sim/.venv` and `warehouse_sim/frontend/node_modules` are not present locally (they exist in the main repo). Execution plans must invoke the main repo's `.venv/bin/pytest` with `PYTHONPATH=.` (and `npm`/`vitest` either via symlinking `node_modules` or `NODE_PATH`) unless created in the worktree.
2. **`CAPACITY_BOTTLENECK` and `PIO_WAVE` Timeline Markers**: `TimelineEventMarker.marker_type` defines `"CHECKPOINT" | "CAPACITY_BOTTLENECK" | "PIO_WAVE"` (`recorder.py:204`), but `MovementRecorder.get_timeline_response` (`recorder.py:1277-1285`) currently emits only `"CHECKPOINT"` markers. Whether Phase 4 should also emit `CAPACITY_BOTTLENECK` / `PIO_WAVE` in `recorder.py` or only render all three marker types in `ReplayTimeline.tsx` is a planning decision.
3. **Zone Header Clickability**: `runtime.py:695-735` supports `ZONE_1_HIGH_BAY`, `ZONE_3_SCP_RESERVE`, `ZONE_5_SHIPPING_BUFFER` inspection, while `ZoneCard.tsx` currently only wires clicks for individual LUs, Stations, RPOs, and PIOs. Adding header click handlers in `ZoneCard.tsx` is optional and straightforward.
