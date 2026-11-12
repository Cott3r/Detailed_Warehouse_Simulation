# FastAPI-Ready Service Facade & CLI Runner (`services/sim_service.py` & `main.py`)

## 1. Overview & Objective
- **Summary:** Specifies the decoupled application service layer (`SimulationManager` in `src/services/sim_service.py`) and the command-line demonstration runner (`main.py`). The service layer encapsulates all database repositories, configuration loading, multi-state snapshots, **deterministic rewind (`rewind_to_time`, `revert_to_checkpoint`) and genesis restart (`restart_state`)**, live runtime speed controls (`1x` to `10,000x`), on-demand PIO batch generation, and real-time telemetry into thread-safe methods that accept and return pure Pydantic v2 schemas, enabling zero-refactoring attachment of a future FastAPI web server.
- **Scope:**
  - **Included:** `SimulationManager` API contracts (`load_config`, `create_state`, `save_state`, `resume_state`, `list_states`, `list_checkpoints`, `revert_to_checkpoint`, `rewind_to_time`, `restart_state`, `start`, `pause`, `resume`, `step`, `set_speed`, `trigger_pio_batch`, `get_metrics`), telemetry Pydantic response models (`WarehouseMetricsSnapshot`, `CheckpointSummaryDTO`, `StorageTelemetry`, `StationTelemetry`, `OrderQueueTelemetry`), background thread execution lifecycle, and CLI demonstration workflow in `main.py`.
  - **Out of Scope:** HTTP router definitions (`@app.get`, `@app.post`) and WebSocket transport layers.
- **Related Docs:**
  - [README.md](./README.md)
  - [01_Domain_Models_and_Persistence.md](./01_Domain_Models_and_Persistence.md)
  - [02_Configuration_and_Profiles.md](./02_Configuration_and_Profiles.md)
  - [03_Picking_Order_Generator.md](./03_Picking_Order_Generator.md)
  - [04_Simulation_Clock_and_Engine.md](./04_Simulation_Clock_and_Engine.md)

## 2. Architectural Impact & Integration
- **Affected Components:**
  - `src/services/sim_service.py`: Exposes `SimulationManager` and Pydantic DTOs (`StateSummaryDTO`, `WarehouseMetricsSnapshot`, `PIOBatchResponseDTO`).
  - `src/database.py`: Used via `UnitOfWork` context managers inside service methods.
  - `src/simulation/engine.py` & `src/simulation/clock.py`: Managed by `SimulationManager` in either synchronous stepping mode (`step()`) or non-blocking background thread/async loop mode (`start()`, `pause()`, `set_speed()`).
  - `main.py`: Entry-point script demonstrating end-to-end configuration loading, PIO generation, `10,000x` time acceleration, state persistence, and cross-profile state isolation.
- **System Flow:**
  1. **Service Instantiation:** External callers (`main.py` or a future FastAPI `Depends(get_sim_manager)`) instantiate `SimulationManager(db_url="sqlite:///./scp_warehouse.db")`.
  2. **Profile & State Selection:** Caller invokes `load_config(yaml_path)` followed by `create_state(profile_name, state_name)` or `resume_state(state_id)`.
  3. **Execution Control:** Caller invokes `start()` (spawning the background simulation loop) or `step(delta_sim_seconds)`. While running, caller can dynamically invoke `set_speed(10000.0)`, `trigger_pio_batch(count=5)`, or `get_metrics()`.
  4. **Checkpointing & Teardown:** Caller invokes `pause()` and `save_state(checkpoint_name)` to persist an isolated snapshot in SQLite, then switches to another profile or resumes the saved state.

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
    ```

- **Interfaces & Contracts:**
  - **`SimulationManager` Facade (`src/services/sim_service.py`):**
    ```python
    class SimulationManager:
        def __init__(self, db_url: str = "sqlite:///./scp_warehouse.db") -> None: ...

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
            """Loads an existing SimulationState from SQLite and rebuilds the exact event queue and PRNG state."""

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
            """Reverses the simulation directly to a prior SimulationCheckpoint snapshot."""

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
            """Updates clock speed multiplier (1.0x to 10,000.0x) live."""

        def start(self) -> StateSummaryDTO:
            """Starts continuous background simulation thread."""

        def pause(self) -> StateSummaryDTO:
            """Pauses continuous simulation at the current tick boundary and flushes to DB."""

        def resume(self) -> StateSummaryDTO:
            """Resumes a paused simulation."""

        def step(self, delta_sim_seconds: float) -> WarehouseMetricsSnapshot:
            """Synchronously advances virtual time by delta_sim_seconds and returns metrics."""

        def trigger_pio_batch(
            self, count: Optional[int] = None
        ) -> list[PickingOrder]:
            """Immediately generates a batch of PIOs using the active profile's strategy."""

        def get_metrics(self, state_id: Optional[UUID] = None) -> WarehouseMetricsSnapshot:
            """Returns a thread-safe, Pydantic-validated telemetry snapshot."""
    ```
  - **CLI Runner Contract (`main.py`):**
    Supports standard CLI arguments via `argparse`:
    - `--config`: Path to YAML config (default `config/default_warehouse.yaml`).
    - `--speed`: Speed multiplier (`1` to `10000`, default `10000`).
    - `--duration`: Simulated duration in seconds to run (default `7200`).
    - `--db`: SQLite database file path (default `sqlite:///./scp_warehouse.db`).
    - `--demo-multi-state`: Runs an automated verification sequence that:
      1. Loads `default_warehouse.yaml` and `high_throughput_warehouse.yaml`.
      2. Creates an isolated state for `default_warehouse`, records its `GENESIS` (`t = 0.0`) `state_digest`, advances to `t = 1800.0` (recording the `t = 1800.0` `state_digest`), saves checkpoint `"default_30m"`, and advances to `t = 3600.0` (recording the `t = 3600.0` `state_digest`).
      3. Switches to `high_throughput_warehouse`, runs at `10,000x` for `3,600s` (1 simulated hour), and saves checkpoint `"high_tp_1h"`.
      4. Switches back to `default_warehouse`, invokes `rewind_to_time(1800.0)`, and asserts that `metrics.state_digest` matches the original `t = 1800.0` digest bit-for-bit.
      5. Invokes `restart_state()` to reset `default_warehouse` back to `sim_time = 0.0`, asserts that `metrics.state_digest` matches the original `GENESIS` digest, and replays to `t = 3600.0` asserting that `metrics.state_digest` matches the original `t = 3600.0` digest.

- **Core Logic & Rules:**
  - **Thread-Safety & Lock Hierarchy:**
    `SimulationManager` uses a re-entrant lock (`threading.RLock`) around tick-boundary mutations so calls to `set_speed()`, `trigger_pio_batch()`, `pause()`, `save_state()`, `revert_to_checkpoint()`, `rewind_to_time()`, and `restart_state()` from an external thread (such as a FastAPI worker) never interleave mid-event with `SCPEngine`.
  - **Automatic Pause on Rewind / Restart:**
    If `revert_to_checkpoint()`, `rewind_to_time()`, or `restart_state()` is invoked while the simulation loop is `RUNNING`, `SimulationManager` automatically transitions the clock to `PAUSED` at the current tick boundary before restoring the target state, leaving the restored state in `PAUSED` (or `INITIALIZED` at `t = 0.0`) status ready for inspection or `resume()`.
  - **Zero-Copy Telemetry Reads:**
    At the end of every committed batch window, `SCPEngine` caches the latest `WarehouseMetricsSnapshot` in memory. Calls to `get_metrics()` for the active running state return this immutable Pydantic snapshot immediately in $O(1)$ time without blocking the SQLite writer thread.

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

