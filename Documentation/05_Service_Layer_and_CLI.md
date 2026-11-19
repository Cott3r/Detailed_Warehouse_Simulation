# FastAPI-Ready Service Facade & CLI Runner (`warehouse_sim/src/services/sim_service.py` & `warehouse_sim/main.py`)

## 1. Overview & Objective
- **Summary:** Specifies the decoupled application service layer (`SimulationManager` in `warehouse_sim/src/services/sim_service.py`) and the command-line demonstration runner (`warehouse_sim/main.py`). The service layer encapsulates all database repositories, configuration loading, multi-state snapshots, **deterministic rewind (`rewind_to_time`, `revert_to_checkpoint`) and genesis restart (`restart_state`)**, live runtime speed controls (`0.1x`–`10,000x`), **live PIO generator inspection & updates (`get_pio_config`, `update_pio_config`)**, on-demand statistical/exact PIO batch generation (`trigger_pio_batch`), and real-time telemetry into thread-safe methods that accept and return pure Pydantic v2 schemas for CLI and FastAPI consumers.
- **Scope:**
  - **Included:** `SimulationManager` API contracts (`load_config`, `create_state`, `save_state`, `resume_state`, `list_states`, `list_checkpoints`, `revert_to_checkpoint`, `rewind_to_time`, `restart_state`, `start`, `pause`, `resume`, `step`, `set_speed`, `get_pio_config`, `update_pio_config`, `trigger_pio_batch`, `get_metrics`, `_sync_config_from_engine`), telemetry & PIO configuration Pydantic response models (`WarehouseMetricsSnapshot`, `CheckpointSummaryDTO`, `PickingReserveTelemetry`, `StationGroupTelemetry`, `OrderCountsTelemetry`, `TargetCubatureSummaryDTO`, `AvailableCatalogItemDTO`, `PIOConfigSnapshot`), background thread execution lifecycle, and CLI demonstration workflow in `warehouse_sim/main.py`.
  - **Out of Scope:** HTTP router definitions (`@app.get`, `@app.post`) and WebSocket transport layers (covered in [06_Historical_Replay_and_FastAPI_Backend.md](./06_Historical_Replay_and_FastAPI_Backend.md)).
- **Related Docs:**
  - [README.md](./README.md)
  - [01_Domain_Models_and_Persistence.md](./01_Domain_Models_and_Persistence.md)
  - [02_Configuration_and_Profiles.md](./02_Configuration_and_Profiles.md)
  - [03_Picking_Order_Generator.md](./03_Picking_Order_Generator.md)
  - [04_Simulation_Clock_and_Engine.md](./04_Simulation_Clock_and_Engine.md)

## 2. Architectural Impact & Integration
- **Affected Components:**
  - `warehouse_sim/src/services/sim_service.py`: Exposes `SimulationManager` and Pydantic DTOs (`StateSummaryDTO`, `CheckpointSummaryDTO`, `WarehouseMetricsSnapshot`, `TargetCubatureSummaryDTO`, `AvailableCatalogItemDTO`, `PIOConfigSnapshot`).
  - `warehouse_sim/src/database.py`: Used via `UnitOfWork` context managers inside service methods.
  - `warehouse_sim/src/simulation/engine.py` & `warehouse_sim/src/simulation/clock.py`: Managed by `SimulationManager` in either synchronous stepping mode (`step()`) or non-blocking background thread/async loop mode (`start()`, `pause()`, `set_speed()`, `update_pio_config()`).
  - `warehouse_sim/main.py`: Entry-point script demonstrating end-to-end configuration loading, PIO generation, `10,000x` time acceleration, state persistence, and cross-profile state isolation.
- **System Flow:**
  1. **Service Instantiation:** External callers (`warehouse_sim/main.py` or FastAPI `RunnerRegistry`) instantiate `SimulationManager(db_url=...)` (defaulting via `normalize_db_url()` to SQLite under `warehouse_sim/src/data/warehouse_sim.db`, or `warehouse_sim/data/warehouse_sim.db` when launched via `main.py --db`).
  2. **Profile & State Selection:** Caller invokes `load_config(yaml_path)` followed by `create_state(profile_name, state_name)` or `resume_state(state_id)`, syncing `SimulationManager._config` from `SCPEngine.config`.
  3. **Execution Control & Live PIO Reconfiguration:** Caller invokes `start()` (spawning the background simulation loop) or `step(delta_sim_seconds)`. While running or paused, caller can dynamically invoke `set_speed(10000.0)`, `get_pio_config()`, `update_pio_config(...)`, `trigger_pio_batch(...)` (statistical or exact), or `get_metrics()`.
  4. **Checkpointing & Teardown:** Caller invokes `pause()` and `save_state(checkpoint_name)` to persist an isolated snapshot in SQLite, then switches to another profile or resumes/rewinds/restarts saved states (keeping `_config` synchronized via `_sync_config_from_engine()`).

```mermaid
sequenceDiagram
    participant Caller as CLI (main.py) / Future FastAPI
    participant SM as SimulationManager (sim_service.py)
    participant Clock as SimulationClock & SCPEngine
    participant DB as SQLite (UnitOfWork)

    Caller->>SM: load_config("config/default_warehouse.yaml")
    SM->>DB: Upsert SimulationProfile
    Caller->>SM: create_state("default_warehouse", "run_01")
    SM->>DB: Seed Items, PKVs, Stations, High Bay LUs
    Caller->>SM: set_speed(10000.0)
    Caller->>SM: step(delta_sim_seconds=3600.0)
    SM->>Clock: Advance 3,600s in batched event windows
    Clock->>DB: Batch commit RPOs, TPOs, PIOs, Trays
    Caller->>SM: get_metrics()
    SM-->>Caller: WarehouseMetricsSnapshot (Hours of Supply, Station Utilization, Order Counts, state_digest)
    Caller->>SM: save_state("checkpoint_hour_1")
    SM->>DB: Create SimulationCheckpoint & Clone Snapshot
    Caller->>SM: rewind_to_time(1800.0)
    SM->>Clock: Restore nearest checkpoint <= 1800.0 & deterministically replay to 1800.0
    Caller->>SM: restart_state()
    SM->>Clock: Restore GENESIS checkpoint at sim_time = 0.0
```

## 3. Technical Design
- **Data Models & Schemas:**
  - **Service Response DTOs (`src/services/sim_service.py`):**
    ```python
    class StateSummaryDTO(BaseModel):
        state_id: UUID
        profile_name: str
        state_name: str
        sim_time: float
        speed_multiplier: float
        status: SimulationRunStatus
        hours_of_supply: float
        master_seed: int
        state_digest: str
        created_at: datetime
        updated_at: datetime

    class CheckpointSummaryDTO(BaseModel):
        checkpoint_id: UUID
        active_state_id: UUID
        snapshot_state_id: UUID
        checkpoint_name: str
        checkpoint_type: CheckpointType
        sim_time: float
        event_seq_at_snapshot: int
        state_digest: str
        created_at: datetime

    class PickingReserveTelemetry(BaseModel):
        current_trays: int
        inbound_reserved_trays: int
        max_trays: int
        utilization_pct: float
        hours_of_supply: float
        distinct_skus_in_reserve: int

    class StationGroupTelemetry(BaseModel):
        total_stations: int
        busy_stations: int
        idle_stations: int
        utilization_pct: float

    class OrderCountsTelemetry(BaseModel):
        planned: int
        released: int
        waiting_for_transport: int
        in_progress: int
        completed: int
        blocked: int

    class WarehouseMetricsSnapshot(BaseModel):
        state_id: UUID
        profile_name: str
        state_name: str
        sim_time_s: float
        sim_time_formatted: str
        speed_multiplier: float
        run_status: SimulationRunStatus
        state_digest: str
        high_bay_pallets_count: int
        picking_reserve: PickingReserveTelemetry
        shipping_buffer_pallets_count: int
        repacking_robot_stations: StationGroupTelemetry
        repacking_worker_stations: StationGroupTelemetry
        picking_robot_stations: StationGroupTelemetry
        rpo_counts: OrderCountsTelemetry
        pio_counts: OrderCountsTelemetry
        tpo_counts: OrderCountsTelemetry
        sla_on_time_pct: float

    class TargetCubatureSummaryDTO(BaseModel):
        name: str
        loading_aid_code: str
        max_load_volume_m3: float
        max_weight_kg: float

    class AvailableCatalogItemDTO(BaseModel):
        item_number: str
        name: str
        abc_class: Literal["A", "B", "C"]
        weight_kg_per_case: float
        default_pkv_code: str
        cases_per_layer: int
        layers_per_pallet: int
        case_volume_m3: float

    class PIOConfigSnapshot(BaseModel):
        state_id: UUID
        profile_name: str
        sim_time: float
        pio_config: PIOGeneratorConfig
        exact_wave_cursor: int
        remaining_exact_waves: int
        next_wave_sim_time: Optional[float] = None
        target_cubature: TargetCubatureSummaryDTO
        available_items: list[AvailableCatalogItemDTO] = Field(default_factory=list)
    ```

- **Interfaces & Contracts:**
  - **`SimulationManager` Facade (`warehouse_sim/src/services/sim_service.py`):**
    ```python
    class SimulationManager:
        def __init__(self, db_url: str | Path | None = None) -> None: ...

        def _sync_config_from_engine(self) -> None:
            """Synchronizes SimulationManager._config with self._engine.config."""

        def load_config(self, yaml_path: str | Path) -> WarehouseConfig:
            """Validates YAML file, persists SimulationProfile, and returns WarehouseConfig."""

        def create_state(
            self, profile_name: str, state_name: str
        ) -> StateSummaryDTO:
            """Initializes a fresh SimulationState, seeds deterministic inventory, and records GENESIS checkpoint at t=0.0."""

        def save_state(
            self, checkpoint_name: Optional[str] = None
        ) -> CheckpointSummaryDTO:
            """Flushes current state and creates an isolated MANUAL SimulationCheckpoint snapshot."""

        def resume_state(self, state_id: UUID) -> StateSummaryDTO:
            """Loads an existing SimulationState from SQLite and rebuilds the exact event queue, live pio_config_json, and PRNG state."""

        def list_states(
            self, profile_name: Optional[str] = None
        ) -> list[StateSummaryDTO]:
            """Lists all active/saved SimulationStates, optionally filtered by profile_name."""

        def list_checkpoints(
            self, state_id: Optional[UUID] = None
        ) -> list[CheckpointSummaryDTO]:
            """Lists all GENESIS, AUTO, and MANUAL checkpoints for the specified or active state."""

        def revert_to_checkpoint(
            self, checkpoint_id: UUID, prune_future_checkpoints: bool = True
        ) -> WarehouseMetricsSnapshot:
            """Reverses the simulation directly to a prior SimulationCheckpoint snapshot and syncs _config."""

        def rewind_to_time(
            self, target_sim_time: float, prune_future_checkpoints: bool = True
        ) -> WarehouseMetricsSnapshot:
            """Reverses the simulation to any prior target_sim_time (0.0 <= target_sim_time <= current_sim_time)
            via nearest checkpoint restoration and deterministic fast-forward replay."""

        def restart_state(
            self, state_id: Optional[UUID] = None
        ) -> WarehouseMetricsSnapshot:
            """Resets the simulation state back to its initial GENESIS state at sim_time = 0.0."""

        def set_speed(self, multiplier: float) -> StateSummaryDTO:
            """Updates clock speed multiplier (0.1x to 10,000.0x) live."""

        def start(self) -> StateSummaryDTO:
            """Starts continuous background simulation thread."""

        def pause(self) -> StateSummaryDTO:
            """Pauses continuous simulation at the current tick boundary and flushes to DB."""

        def resume(self) -> StateSummaryDTO:
            """Resumes a paused simulation."""

        def step(self, delta_sim_seconds: float) -> WarehouseMetricsSnapshot:
            """Synchronously advances virtual time by delta_sim_seconds and returns metrics."""

        def get_pio_config(self) -> PIOConfigSnapshot:
            """Returns the live PIOGeneratorConfig, exact_wave_cursor, remaining_exact_waves,
            next_wave_sim_time, target_cubature summary, and sorted available_items catalog."""

        def update_pio_config(
            self,
            updates: Optional[PIOGeneratorConfig | dict[str, Any]] = None,
            *,
            auto_generate_pios: Optional[bool] = None,
            auto_mode: Optional[Literal["statistical", "exact_repeat", "exact_queue"]] = None,
            auto_wave_batch_size: Any = _UNSET,
            order_arrival_interval_s: Optional[float] = None,
            strategy_name: Optional[str] = None,
            avg_items_needed_per_order: Optional[float] = None,
            sku_count_distribution: Optional[Literal["POISSON", "NORMAL", "FIXED"]] = None,
            avg_cases_per_item: Optional[float] = None,
            cases_per_item_distribution: Optional[
                Literal["POISSON", "NORMAL", "UNIFORM", "FIXED"]
            ] = None,
            simultaneous_items_picked: Optional[int] = None,
            planned_start_lead_time_s: Optional[float] = None,
            staging_slack_time_s: Optional[float] = None,
            target_outbound_cubature: Optional[str] = None,
            random_seed: Optional[int] = None,
            custom_options: Optional[dict[str, Any]] = None,
            exact_orders: Optional[Sequence[ExactOrderSpec | dict[str, Any]]] = None,
            exact_wave_queue: Optional[Sequence[Sequence[ExactOrderSpec | dict[str, Any]]]] = None,
            queue_exhausted_behavior: Optional[Literal["stop", "fallback_statistical"]] = None,
            reset_exact_wave_cursor: Optional[bool] = None,
            reschedule_pending_wave: bool = True,
        ) -> PIOConfigSnapshot:
            """Validates and applies live PIOGeneratorConfig updates via SCPEngine.update_pio_config(),
            honors _UNSET sentinel semantics (allowing explicit auto_wave_batch_size=None clearing),
            syncs _config, records a TelemetrySample, refreshes _cached_metrics & _cached_snapshot,
            and returns the updated PIOConfigSnapshot."""

        def trigger_pio_batch(
            self,
            count: Optional[int] = None,
            avg_items_needed: Optional[float] = None,
            simultaneous_items_picked: Optional[int] = None,
            avg_cases_per_item: Optional[float] = None,
            mode: Optional[Literal["statistical", "exact"]] = None,
            strategy_name: Optional[str] = None,
            sku_count_distribution: Optional[Literal["POISSON", "NORMAL", "FIXED"]] = None,
            cases_per_item_distribution: Optional[
                Literal["POISSON", "NORMAL", "UNIFORM", "FIXED"]
            ] = None,
            planned_start_lead_time_s: Optional[float] = None,
            staging_slack_time_s: Optional[float] = None,
            exact_orders: Optional[Sequence[ExactOrderSpec | dict[str, Any]]] = None,
        ) -> list[PickingOrder]:
            """Immediately generates a batch of PIOs (statistical or exact) with optional runtime
            overrides, preserving PCG64 PRNG invariance in exact mode and legacy positional/keyword compatibility."""

        def get_metrics(self, state_id: Optional[UUID] = None) -> WarehouseMetricsSnapshot:
            """Returns a thread-safe, Pydantic-validated telemetry snapshot."""
    ```
  - **CLI Runner Contract (`warehouse_sim/main.py`):**
    Supports standard CLI arguments via `argparse`:
    - `--config`: Path to YAML config (default `warehouse_sim/config/default_warehouse.yaml`).
    - `--speed`: Speed multiplier (`0.1` to `10000`, default `10000.0`).
    - `--duration`: Simulated duration in seconds to run (default `7200.0`).
    - `--db`: SQLite database file path or URL (default `warehouse_sim/data/warehouse_sim.db`).
    - `--demo-multi-state`: Runs an automated verification sequence that:
      1. Loads `warehouse_sim/config/default_warehouse.yaml` and `warehouse_sim/config/high_throughput_warehouse.yaml`.
      2. Creates an isolated state for `default_warehouse`, records its `GENESIS` (`t = 0.0`) `state_digest`, advances to `t = 1800.0` (recording the `t = 1800.0` `state_digest`), saves checkpoint `"default_30m"`, and advances to `t = 3600.0` (recording the `t = 3600.0` `state_digest`).
      3. Switches to `high_throughput_warehouse`, runs at `10,000x` for `3,600s` (1 simulated hour), and saves checkpoint `"high_tp_1h"`.
      4. Switches back to `default_warehouse`, invokes `rewind_to_time(1800.0)`, and asserts that `metrics.state_digest` matches the original `t = 1800.0` digest bit-for-bit.
      5. Invokes `restart_state()` to reset `default_warehouse` back to `sim_time = 0.0`, asserts that `metrics.state_digest` matches the original `GENESIS` digest, and replays to `t = 3600.0` asserting that `metrics.state_digest` matches the original `t = 3600.0` digest.

- **Core Logic & Rules:**
  - **Thread-Safety & Lock Hierarchy:**
    `SimulationManager` uses a re-entrant lock (`threading.RLock`) around tick-boundary mutations so calls to `set_speed()`, `get_pio_config()`, `update_pio_config()`, `trigger_pio_batch()`, `pause()`, `save_state()`, `revert_to_checkpoint()`, `rewind_to_time()`, and `restart_state()` from an external thread (such as a FastAPI worker) never interleave mid-event with `SCPEngine`.
  - **Live Engine Config Synchronization (`_sync_config_from_engine()`):**
    Because `SCPEngine` updates `self._engine.config` dynamically on `update_pio_config()`, `exact_queue` `"stop"` exhaustion, checkpoint restoration, rewind replay, and genesis restart, `SimulationManager._sync_config_from_engine()` keeps `self._config` aligned with `self._engine.config` across `create_state()`, `resume_state()`, `revert_to_checkpoint()`, `rewind_to_time()`, `restart_state()`, `pause()`, `step()`, `get_pio_config()`, `update_pio_config()`, `trigger_pio_batch()`, and `_run_loop()`.
  - **`update_pio_config()` Sentinel, Telemetry & Cache Semantics:**
    Uses the module-level `_UNSET` sentinel for `auto_wave_batch_size` so callers can distinguish omitting the parameter (`_UNSET`, preserve current setting) from passing `auto_wave_batch_size=None` (clear explicit wave batch size back to heuristic sizing). Supports partial updates via `updates` (`PIOGeneratorConfig` or `dict`) and/or keyword overrides (including `custom_options['auto_generate_pios']` synchronization), delegates to `self._engine.update_pio_config()`, syncs `_config`, records a `TelemetrySample` via `self.recorder.record_telemetry_sample()`, recalculates `hours_of_supply` (via `SCPEngine.update_pio_config`), and refreshes both `_cached_metrics` and `_cached_snapshot` so paused or running consumers immediately observe consistent metrics/snapshots.
  - **`trigger_pio_batch()` Mode & Override Rules:**
    Infers `is_exact = (mode == "exact") or (mode is None and exact_orders is not None)`. Rejects `mode == "statistical"` paired with `exact_orders` or `mode == "exact"` with empty/missing `exact_orders`. In exact mode, delegates to `PickingOrderGenerator.generate_exact_orders()`, leaving `PCG64` RNG state untouched while honoring optional `planned_start_lead_time_s` / `staging_slack_time_s` defaults; in statistical mode, applies transient overrides (`avg_items_needed`, `simultaneous_items_picked`, `avg_cases_per_item`, `strategy_name`, `sku_count_distribution`, `cases_per_item_distribution`, `planned_start_lead_time_s`, `staging_slack_time_s`) without mutating the persistent `auto_mode` config, then immediately recomputes `hours_of_supply`, records a `TelemetrySample`, and updates `_cached_metrics` and `_cached_snapshot`.
  - **Automatic Pause on Rewind / Restart:**
    If `revert_to_checkpoint()`, `rewind_to_time()`, or `restart_state()` is invoked while the simulation loop is `RUNNING`, `SimulationManager` automatically transitions the clock to `PAUSED` at the current tick boundary before restoring the target state, leaving the restored state in `PAUSED` (or `INITIALIZED` at `t = 0.0`) status ready for inspection or `resume()`.
  - **Zero-Copy Telemetry Reads:**
    At the end of every committed batch window (as well as after `update_pio_config()` and `trigger_pio_batch()`), `SimulationManager` / `SCPEngine` caches the latest `WarehouseMetricsSnapshot` in memory. Calls to `get_metrics()` for the active running state return this immutable Pydantic snapshot immediately in $O(1)$ time without blocking the SQLite writer thread.

## 4. Edge Cases & Error Handling
- **Boundary Conditions:**
  - **Calling `start()` When Already Running:** Idempotent no-op returning the current `StateSummaryDTO` with `status == SimulationRunStatus.RUNNING`.
  - **Calling `step()` While Background Loop Is Running:** Raises `SimulationStateConflictError("Cannot manually step while continuous loop is RUNNING; call pause() first.")`.
- **Failure Modes:**
  - **State or Checkpoint Not Found (`state_id` / `checkpoint_id` invalid):** Raises `StateNotFoundError` / `CheckpointNotFoundError` (designed to map cleanly to HTTP `404 Not Found` in FastAPI).
  - **Invalid Rewind Timestamp (`target_sim_time < 0.0` or `target_sim_time > current_sim_time`):** Raises `InvalidRewindTargetError` (mapping to HTTP `422 Unprocessable Entity`).
  - **Invalid Speed Multiplier (`multiplier <= 0` or `multiplier > 10000`):** Raises `ValueError` (mapping to HTTP `422 Unprocessable Entity`).
  - **Graceful Shutdown on `SIGINT` / `SIGTERM`:** `main.py` registers a signal handler that invokes `sim_manager.pause()` and `sim_manager.save_state()` before exiting so the SQLite database is never left mid-run.

## 5. Verification & Acceptance Criteria
- **Testable Conditions:**
  - Calling all public methods on `SimulationManager` returns valid Pydantic `BaseModel` instances that serialize cleanly via `.model_dump_json()`.
  - Executing the `--demo-multi-state` workflow in `main.py` completes without errors, demonstrating dynamic speed changes (`1x -> 1000x -> 10000x`), `PIO` generation, `RPO` robot-station preference, finite Picking Reserve capacity enforcement, live `Hours of Supply` updates, exact state pause/save/reload isolation across both YAML profiles, bit-for-bit deterministic rewind (`rewind_to_time`), and full reset to `sim_time = 0.0` (`restart_state`).

