# Domain Models & Multi-State SQLite Persistence (`models.py` & `database.py`)

## 1. Overview & Objective
- **Summary:** Specifies the relational database schema, ORM entities (`SQLModel`), enumerations, deterministic state/checkpoint lineage, and database session/transaction management (`UnitOfWork`) for the SCP Warehouse Simulation. All entities are designed to serve simultaneously as SQLite persistence tables and FastAPI-compatible Pydantic v2 schemas, isolated by `state_id` to support saving, pausing, resuming, **rewinding to any prior checkpoint/timestamp**, and **restarting from the initial genesis state (`sim_time = 0.0`)** with strict determinism.
- **Scope:**
  - **Included:** Entity definitions for `SimulationProfile`, `SimulationState`, `SimulationCheckpoint`, `SimulationEventRecord`, `Item`, `PackagingVersion` (`PKV`), `LoadingAid` (`LA`), `LoadingUnitCubature`, `LoadingUnit` (`LU`), `LoadingUnitItem`, `StorageArea`, `Station`, `RepackingOrder` (`RPO`), `PickingOrder` (`PIO`), `PickingOrderLine`, and `TransportOrder` (`TPO`); deterministic UUIDv5 and PRNG state persistence; SQLite connection setup (`WAL` mode, `check_same_thread=False`), and Repository/Unit-of-Work interfaces.
  - **Out of Scope:** Simulation tick execution logic (covered in [04_Simulation_Clock_and_Engine.md](./04_Simulation_Clock_and_Engine.md)) and YAML parsing schemas (covered in [02_Configuration_and_Profiles.md](./02_Configuration_and_Profiles.md)).
- **Related Docs:**
  - [README.md](./README.md)
  - [02_Configuration_and_Profiles.md](./02_Configuration_and_Profiles.md)
  - [04_Simulation_Clock_and_Engine.md](./04_Simulation_Clock_and_Engine.md)
  - [05_Service_Layer_and_CLI.md](./05_Service_Layer_and_CLI.md)

## 2. Architectural Impact & Integration
- **Affected Components:**
  - `src/models.py`: Defines all domain enumerations, SQLModel database tables, and read/write Pydantic response schemas.
  - `src/database.py`: Manages the SQLAlchemy `Engine`, session factory, SQLite pragmas, and `UnitOfWork` context manager.
  - `src/simulation/engine.py` & `src/simulation/scheduler.py`: Mutate and query domain entities within scoped `UnitOfWork` blocks.
  - `src/services/sim_service.py`: Serializes domain entities into detached Pydantic models for external callers (CLI / FastAPI).
- **System Flow:**
  1. **Engine Creation:** On startup, `init_db(db_url)` initializes a SQLite engine (`sqlite:///scp_warehouse.db` by default) with `connect_args={"check_same_thread": False}` and executes `PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL; PRAGMA foreign_keys=ON;`.
  2. **Profile & State Scoping:** Every configuration YAML maps to a `SimulationProfile` (keyed by `profile_name` and `config_hash`). Each simulation run or saved snapshot under a profile creates a `SimulationState` row with a unique `state_id`.
  3. **In-Memory Caching + Batched Flush:** During high-speed simulation ticks (`>100x`), the engine manipulates tracked SQLModel instances in an active session and flushes/commits once per batch boundary via `UnitOfWork.commit()`, avoiding per-event disk I/O bottlenecks.
  4. **Deterministic Checkpointing, Rewind & Genesis Reset:**
     - On initial `create_state()`, an immutable `GENESIS` checkpoint (`sim_time = 0.0`) is automatically recorded in `SimulationCheckpoint` pointing to an isolated snapshot `SimulationState`.
     - Periodic (`AUTO`) and user-triggered (`MANUAL`) checkpoints clone the active `state_id` (including its serialized `PCG64` PRNG state `rng_state_json`, monotonic sequence counters `next_entity_seq` and `next_event_seq`, and pending discrete events in `SimulationEventRecord`).
     - Rewinding to a prior state or restarting from `t = 0.0` atomically replaces the active state's child rows with a deterministic clone of the target checkpoint snapshot (and replays events forward if rewinding to an intermediate timestamp between checkpoints).

```mermaid
erDiagram
    SimulationProfile ||--o{ SimulationState : "has saved states"
    SimulationState ||--o{ SimulationCheckpoint : "tracks timeline checkpoints"
    SimulationState ||--o{ SimulationEventRecord : "persists pending event queue"
    SimulationState ||--o{ Item : "scopes"
    SimulationState ||--o{ LoadingAid : "scopes"
    SimulationState ||--o{ StorageArea : "scopes"
    SimulationState ||--o{ Station : "scopes"
    SimulationState ||--o{ LoadingUnit : "scopes"
    SimulationState ||--o{ RepackingOrder : "scopes"
    SimulationState ||--o{ PickingOrder : "scopes"
    SimulationState ||--o{ TransportOrder : "scopes"

    Item ||--o{ PackagingVersion : "defines PKVs"
    LoadingAid ||--|| LoadingUnitCubature : "defines limits"
    LoadingAid ||--o{ LoadingUnit : "carries"
    LoadingUnit ||--o{ LoadingUnitItem : "contains goods"
    PackagingVersion ||--o{ LoadingUnitItem : "quantizes"
    PickingOrder ||--o{ PickingOrderLine : "requires cases"
```

## 3. Technical Design
- **Data Models & Schemas:**
  - **Core Enumerations (`src/models.py`):**
    - `LoadingAidType(str, Enum)`: `PALLET = "PALLET"`, `TRAY = "TRAY"`
    - `StorageAreaType(str, Enum)`: `HIGH_BAY_RESERVE = "HIGH_BAY_RESERVE"`, `PICKING_RESERVE = "PICKING_RESERVE"`, `SHIPPING_BUFFER = "SHIPPING_BUFFER"`
    - `StationType(str, Enum)`: `REPACKING = "REPACKING"`, `PICKING = "PICKING"`
    - `OperatorType(str, Enum)`: `ROBOT = "ROBOT"`, `WORKER = "WORKER"`
    - `OrderStatus(str, Enum)`: `PLANNED = "PLANNED"`, `RELEASED = "RELEASED"`, `WAITING_FOR_TRANSPORT = "WAITING_FOR_TRANSPORT"`, `IN_PROGRESS = "IN_PROGRESS"`, `COMPLETED = "COMPLETED"`, `BLOCKED = "BLOCKED"`, `CANCELLED = "CANCELLED"`
    - `SimulationRunStatus(str, Enum)`: `INITIALIZED = "INITIALIZED"`, `RUNNING = "RUNNING"`, `PAUSED = "PAUSED"`, `SAVED = "SAVED"`, `COMPLETED = "COMPLETED"`
    - `CheckpointType(str, Enum)`: `GENESIS = "GENESIS"`, `AUTO = "AUTO"`, `MANUAL = "MANUAL"`

  - **Entity Specifications (`src/models.py`):**

    | Entity Class | Primary Key | Foreign Keys / Indexes | Fields & Constraints |
    | :--- | :--- | :--- | :--- |
    | `SimulationProfile` | `id: UUID` | `profile_name: str` (unique index) | `config_yaml: str`, `config_hash: str`, `created_at: datetime`, `updated_at: datetime` |
    | `SimulationState` | `id: UUID` | `profile_id: UUID` (`SimulationProfile.id`), `genesis_checkpoint_id: Optional[UUID]` | `state_name: str`, `is_checkpoint_snapshot: bool` (default `False`), `sim_time: float` (seconds, `>=0.0`), `speed_multiplier: float` (`1.0`–`10000.0`), `status: SimulationRunStatus`, `hours_of_supply: float`, `master_seed: int`, `rng_state_json: str` (serialized `np.random.PCG64` state), `next_entity_seq: int` (`>= 1`), `next_event_seq: int` (`>= 1`), `state_digest: str` (SHA-256 of canonical state), `created_at: datetime`, `updated_at: datetime` |
    | `SimulationCheckpoint` | `id: UUID` | `active_state_id: UUID` (`SimulationState.id`), `snapshot_state_id: UUID` (`SimulationState.id`) | `checkpoint_name: str`, `checkpoint_type: CheckpointType` (`GENESIS`, `AUTO`, `MANUAL`), `sim_time: float` (`>= 0.0`), `event_seq_at_snapshot: int`, `state_digest: str`, `created_at: datetime` |
    | `SimulationEventRecord` | `id: UUID` | `state_id: UUID` (`SimulationState.id`), composite index `(state_id, sim_time, priority, sequence_id)` | `sequence_id: int`, `sim_time: float`, `priority: int`, `event_type: str`, `entity_id: Optional[UUID]`, `payload_json: str` |
    | `Item` | `id: UUID` | `state_id: UUID`, `item_number: str` (composite unique `(state_id, item_number)`) | `name: str`, `description: Optional[str]`, `weight_kg_per_case: float`, `abc_class: str` (`"A"`, `"B"`, `"C"`), `default_pkv_id: Optional[UUID]` |
    | `PackagingVersion` (`PKV`) | `id: UUID` | `state_id: UUID`, `item_id: UUID` (`Item.id`) | `version_code: str` (e.g., `"PKV-STD-24"`), `layers_per_pallet: int` (`N >= 1`), `cases_per_layer: int` (`M >= 1`), `cases_per_pallet: int` (computed/validated `== N * M`), `case_length_m: float`, `case_width_m: float`, `case_height_m: float`, `case_volume_m3: float`, `robot_depalletizable: bool`, `robot_palletizable: bool` |
    | `LoadingAid` (`LA`) | `id: UUID` | `state_id: UUID`, `code: str` | `aid_type: LoadingAidType` (`PALLET` or `TRAY`), `tare_weight_kg: float`, `own_volume_m3: float` |
    | `LoadingUnitCubature` | `id: UUID` | `state_id: UUID`, `loading_aid_id: UUID` (`LoadingAid.id`) | `name: str`, `max_base_area_m2: float`, `max_height_m: float`, `max_total_volume_m3: float` (LA + goods), `max_load_volume_m3: float` (goods only), `max_weight_kg: float` |
    | `StorageArea` | `id: UUID` | `state_id: UUID`, `area_type: StorageAreaType` | `name: str`, `max_capacity_units: Optional[int]` (`None` for infinite in `HIGH_BAY_RESERVE` and `SHIPPING_BUFFER`; strictly positive integer `picking_reserve_max_trays` for `PICKING_RESERVE`), `current_units_count: int`, `reserved_inbound_count: int` |
    | `Station` | `id: UUID` | `state_id: UUID`, `station_code: str` | `station_type: StationType` (`REPACKING` or `PICKING`), `operator_type: OperatorType` (`ROBOT` or `WORKER`), `processing_time_per_unit_s: float` (seconds per Layer for `REPACKING`, seconds per Case for `PICKING`), `is_busy: bool`, `active_order_id: Optional[UUID]`, `available_at_sim_time: float` |
    | `LoadingUnit` (`LU`) | `id: UUID` | `state_id: UUID`, `lu_barcode: str`, `loading_aid_id: UUID`, `cubature_id: UUID` | `current_area_type: Optional[StorageAreaType]`, `current_station_id: Optional[UUID]`, `in_transit_tpo_id: Optional[UUID]`, `is_homogeneous: bool`, `is_robot_compatible: bool`, `current_load_volume_m3: float`, `current_total_volume_m3: float`, `allocated_to_order_id: Optional[UUID]` |
    | `LoadingUnitItem` | `id: UUID` | `state_id: UUID`, `lu_id: UUID` (`LoadingUnit.id`), `item_id: UUID`, `pkv_id: UUID` | `case_quantity: int` (`>= 1`), `layer_quantity: float` (`case_quantity / pkv.cases_per_layer`) |
    | `RepackingOrder` (`RPO`) | `id: UUID` | `state_id: UUID`, `rpo_number: str`, `item_id: UUID`, `pkv_id: UUID`, `source_lu_id: Optional[UUID]`, `target_station_id: Optional[UUID]`, `target_loading_aid_id: UUID`, `target_cubature_id: UUID` | `layers_to_repack: int` (`>= 1`), `cases_to_yield: int` (`layers_to_repack * pkv.cases_per_layer`), `layers_completed: int`, `status: OrderStatus`, `planned_start_time: float`, `estimated_duration: float`, `planned_finish_time: float`, `latest_finish_time: float` (staging time), `actual_start_time: Optional[float]`, `actual_finish_time: Optional[float]` |
    | `PickingOrder` (`PIO`) | `id: UUID` | `state_id: UUID`, `pio_number: str`, `target_station_id: Optional[UUID]`, `outbound_lu_id: Optional[UUID]`, `target_cubature_id: UUID` | `status: OrderStatus`, `total_cases_required: int`, `total_cases_picked: int`, `planned_start_time: float` (all required cases must be in Picking Reserve by this time), `estimated_duration: float`, `planned_finish_time: float`, `latest_finish_time: float` (staging time), `actual_start_time: Optional[float]`, `actual_finish_time: Optional[float]` |
    | `PickingOrderLine` | `id: UUID` | `state_id: UUID`, `pio_id: UUID` (`PickingOrder.id`), `item_id: UUID`, `pkv_id: UUID` | `cases_required: int` (`>= 1`), `cases_allocated_in_reserve: int`, `cases_picked: int`, `sequence_index: int` (pack pattern order) |
    | `TransportOrder` (`TPO`) | `id: UUID` | `state_id: UUID`, `tpo_number: str`, `lu_id: UUID` (`LoadingUnit.id`), `related_rpo_id: Optional[UUID]`, `related_pio_id: Optional[UUID]` | `source_zone: str`, `target_zone: str`, `priority: int` (`1` highest to `100` lowest), `transit_duration_s: float`, `status: OrderStatus`, `release_time: float`, `start_time: Optional[float]`, `arrival_time: Optional[float]` |

- **Interfaces & Contracts:**
  - **`DatabaseManager` & `UnitOfWork` (`src/database.py`):**
    ```python
    class DatabaseManager:
        def __init__(self, db_url: str = "sqlite:///./scp_warehouse.db") -> None: ...
        def create_db_and_tables(self) -> None: ...
        def get_session(self) -> Session: ...
        def unit_of_work(self) -> ContextManager[UnitOfWork]: ...

    class UnitOfWork:
        session: Session
        profiles: ProfileRepository
        states: StateRepository
        inventory: InventoryRepository
        orders: OrderRepository
        stations: StationRepository
        def commit(self) -> None: ...
        def rollback(self) -> None: ...
    ```
  - **`StateRepository` Checkpoint, Rewind & Reset Contracts (`src/database.py`):**
    ```python
    class StateRepository:
        def generate_deterministic_id(self, state: SimulationState, entity_prefix: str) -> tuple[UUID, int]:
            """Increments state.next_entity_seq and returns uuid5(state.id, f'{entity_prefix}:{seq}')."""

        def clone_state(
            self, source_state_id: UUID, new_state_name: str, is_checkpoint_snapshot: bool = False
        ) -> SimulationState:
            """Deep-copies all entities, PRNG state, sequence counters, and pending SimulationEventRecords."""

        def create_checkpoint(
            self, active_state_id: UUID, checkpoint_name: str, checkpoint_type: CheckpointType
        ) -> SimulationCheckpoint:
            """Clones active_state_id into an immutable snapshot state and records a SimulationCheckpoint."""

        def restore_checkpoint_into_active(
            self, active_state_id: UUID, checkpoint_id: UUID, prune_future_checkpoints: bool = True
        ) -> SimulationState:
            """Atomically replaces all child rows, PRNG state, counters, and event queue of active_state_id
            with the exact state stored in checkpoint_id.snapshot_state_id (preserving original UUIDs)."""

        def find_nearest_checkpoint_before(
            self, active_state_id: UUID, target_sim_time: float
        ) -> SimulationCheckpoint:
            """Returns the checkpoint with the largest sim_time <= target_sim_time (guaranteed >= GENESIS at 0.0)."""

        def reset_to_genesis(self, active_state_id: UUID) -> SimulationState:
            """Restores the active state back to its GENESIS checkpoint (sim_time = 0.0) and prunes post-0.0 checkpoints."""

        def compute_state_digest(self, state_id: UUID) -> str:
            """Computes a canonical SHA-256 digest over sim_time, rng_state_json, LUs, Stations, RPOs, PIOs, and TPOs."""
    ```

- **Core Logic & Rules:**
  - **Deterministic Entity Identity (`UUIDv5`) & Barcode Rule:**
    - Non-deterministic `uuid.uuid4()` is forbidden for simulation domain entities (`Item`, `PKV`, `LU`, `RPO`, `PIO`, `TPO`, etc.).
    - Every created entity obtains its `id` and human-readable barcode (`LU-000001`, `RPO-000001`, `PIO-000001`, `TPO-000001`) deterministically from `state.next_entity_seq` via `uuid.uuid5(namespace=state.id, name=f"{entity_prefix}:{seq}")`.
    - When `create_checkpoint()` creates an internal snapshot copy (`snapshot_state_id`), it maps each entity's primary key via `uuid.uuid5(namespace=snapshot_state_id, name=f"{entity_prefix}:{seq}")` and reverses the mapping back to `namespace=active_state_id` on `restore_checkpoint_into_active()`, guaranteeing that restoring a checkpoint preserves the exact original entity UUIDs of `active_state_id`.
  - **PRNG State Persistence Rule:**
    - Each `SimulationState` initializes a dedicated `np.random.Generator(np.random.PCG64(master_seed))`.
    - During initial state creation (`sim_time = 0.0`), even initial pallet `is_robot_compatible` flags are sampled from this seeded `PCG64` generator before recording the `GENESIS` checkpoint.
    - At every `UnitOfWork.commit()` and checkpoint boundary, `json.dumps(rng.bit_generator.state)` is persisted into `SimulationState.rng_state_json`. Restoring any checkpoint restores `rng.bit_generator.state = json.loads(state.rng_state_json)`.
  - **Cubature Validation Rule:** For every `LoadingUnit`, `current_load_volume_m3 = sum(line.case_quantity * pkv.case_volume_m3)` and `current_total_volume_m3 = loading_aid.own_volume_m3 + current_load_volume_m3`. Both must satisfy `current_load_volume_m3 <= cubature.max_load_volume_m3` and `current_total_volume_m3 <= cubature.max_total_volume_m3`.
  - **Homogeneity Rule:** `LoadingUnit.is_homogeneous` is dynamically evaluated as `len(set(line.item_id for line in lu.items)) <= 1`.
  - **Picking Reserve Tray Rule:** Any `LoadingUnit` placed into `StorageAreaType.PICKING_RESERVE` must satisfy:
    - `loading_aid.aid_type == LoadingAidType.TRAY`
    - `is_homogeneous == True`
    - `sum(line.case_quantity for line in lu.items) == 1`

## 4. Edge Cases & Error Handling
- **Boundary Conditions:**
  - **Partial Pallet Return (`0 < remaining_layers < N`):** When a source pallet in a Repacking Station has `K < available_layers` depalletized for an `RPO`, its `LoadingUnitItem.case_quantity` is decremented by `K * M`. If `case_quantity > 0`, a return `TPO` is created to transport the partial `PALLET` LU back to `HIGH_BAY_RESERVE`. If `case_quantity == 0`, the empty pallet LU is decommissioned/recycled and does not generate a return `TPO`.
  - **Genesis Checkpoint Protection (`CheckpointType.GENESIS`):** The `GENESIS` checkpoint (`sim_time == 0.0`) is write-protected and can never be pruned or overwritten during `restore_checkpoint_into_active()` or rolling auto-checkpoint cleanup, ensuring the simulation can always be restarted from `sim_time = 0.0`.
  - **Concurrent Access in FastAPI Mode:** SQLite single-writer locks can raise `OperationalError: database is locked` when telemetry reads overlap with high-speed simulation writes. Configuring `WAL` mode plus `busy_timeout = 5000` (5 seconds) and reading telemetry from an in-memory snapshot updated at commit boundaries prevents lock contention.
- **Failure Modes:**
  - **Cubature Overflow:** Attempting to add a case to an outbound `PALLET` LU that exceeds `max_load_volume_m3` or `max_total_volume_m3` raises `CubatureOverflowError` (or triggers multi-pallet splitting if enabled in PIO generator custom options).
  - **Orphaned Foreign Keys on State Deletion:** Deleting a `SimulationState` must cascade-delete all child records matching `state_id` (`ON DELETE CASCADE`), including its `SimulationCheckpoint` snapshots and `SimulationEventRecord` entries.

## 5. Verification & Acceptance Criteria
- **Testable Conditions:**
  - Creating a `PackagingVersion` with `layers_per_pallet=4` and `cases_per_layer=6` automatically sets and validates `cases_per_pallet == 24`.
  - Attempting to insert a `TRAY` `LoadingUnit` with `case_quantity=2` into `PICKING_RESERVE` fails domain validation with `InvalidPickingReserveTrayError`.
  - Calling `StateRepository.clone_state()` produces a second `state_id` in SQLite; advancing the original state by `1,000` simulated seconds leaves the cloned state's `sim_time`, inventory counts, and order statuses completely unchanged.
  - Restoring a prior checkpoint via `restore_checkpoint_into_active()` or resetting to start via `reset_to_genesis()` yields a `compute_state_digest()` value identical to the original digest recorded when that checkpoint was created, and subsequent simulation ticks produce the exact same entity UUIDs and event sequence.

