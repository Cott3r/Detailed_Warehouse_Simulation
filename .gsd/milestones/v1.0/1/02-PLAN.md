---
phase: 1
plan: 2
wave: 2
depends_on: ["01"]
files_modified:
  - warehouse_sim/src/models.py
  - warehouse_sim/src/database.py
  - warehouse_sim/tests/test_models.py
autonomous: true
gap_closure: false
must_haves:
  truths:
    - "All v1.0 domain entities in models.py inherit from SQLModel and are partitioned by state_id (excluding deferred v2.0 MovementLog and TelemetrySample)."
    - "Station is named RepackingStation with table repacking_station."
    - "DatabaseManager initializes SQLite with WAL mode, busy_timeout=5000, and foreign_keys=ON, default path warehouse_sim/data/warehouse_sim.db."
    - "UnitOfWork manages transactional sessions with atomic commit and rollback boundaries."
  artifacts:
    - "warehouse_sim/src/models.py"
    - "warehouse_sim/src/database.py"
    - "warehouse_sim/tests/test_models.py"
---

# Plan 1.2: SQLModel Domain Entities & SQLite Persistence Layer

## Objective
Implement all v1.0 SQLModel domain entities partitioned by `state_id` in `models.py` (with `RepackingStation` matching Phase 1 decisions), the SQLite database engine manager with `WAL` mode and `busy_timeout=5000` in `database.py`, and the transactional `UnitOfWork` repository interface, validated with a comprehensive unit test suite.

## Context
Load these files for context:
- .gsd/SPEC.md
- .gsd/REQUIREMENTS.md
- .gsd/DECISIONS.md
- Documentation/01_Domain_Models_and_Persistence.md
- warehouse_sim/src/config_schema.py

## Tasks

<task type="auto">
  <name>Implement domain enumerations and SQLModel entities partitioned by state_id</name>
  <files>
    warehouse_sim/src/models.py
  </files>
  <action>
    Create `warehouse_sim/src/models.py` implementing the domain specification from `Documentation/01_Domain_Models_and_Persistence.md`:

    1. Enumerations:
       - `LoadingAidType(str, Enum)`: `PALLET = "PALLET"`, `TRAY = "TRAY"`
       - `StorageAreaType(str, Enum)`: `HIGH_BAY_RESERVE = "HIGH_BAY_RESERVE"`, `PICKING_RESERVE = "PICKING_RESERVE"`, `SHIPPING_BUFFER = "SHIPPING_BUFFER"`
       - `StationType(str, Enum)`: `REPACKING = "REPACKING"`, `PICKING = "PICKING"`
       - `OperatorType(str, Enum)`: `ROBOT = "ROBOT"`, `WORKER = "WORKER"`
       - `OrderStatus(str, Enum)`: `PLANNED = "PLANNED"`, `RELEASED = "RELEASED"`, `WAITING_FOR_TRANSPORT = "WAITING_FOR_TRANSPORT"`, `IN_PROGRESS = "IN_PROGRESS"`, `COMPLETED = "COMPLETED"`, `BLOCKED = "BLOCKED"`, `CANCELLED = "CANCELLED"`
       - `SimulationRunStatus(str, Enum)`: `INITIALIZED = "INITIALIZED"`, `RUNNING = "RUNNING"`, `PAUSED = "PAUSED"`, `SAVED = "SAVED"`, `COMPLETED = "COMPLETED"`
       - `CheckpointType(str, Enum)`: `GENESIS = "GENESIS"`, `AUTO = "AUTO"`, `MANUAL = "MANUAL"`

    2. SQLModel Entities (all child entities partitioned with `state_id: UUID = Field(foreign_key="simulationstate.id", ondelete="CASCADE", index=True)`):
       - `SimulationProfile`: `id: UUID = Field(default_factory=uuid4, primary_key=True)`, `profile_name: str = Field(unique=True, index=True)`, `config_yaml: str`, `config_hash: str`, `created_at: datetime`, `updated_at: datetime`
       - `SimulationState`: `id: UUID = Field(default_factory=uuid4, primary_key=True)`, `profile_id: UUID = Field(foreign_key="simulationprofile.id")`, `genesis_checkpoint_id: Optional[UUID] = None`, `state_name: str`, `is_checkpoint_snapshot: bool = False`, `sim_time: float = 0.0`, `speed_multiplier: float = 1.0`, `status: SimulationRunStatus = SimulationRunStatus.INITIALIZED`, `hours_of_supply: float = 0.0`, `master_seed: int = 42`, `rng_state_json: str = "{}"`, `next_entity_seq: int = 1`, `next_event_seq: int = 1`, `state_digest: str = ""`, `created_at: datetime`, `updated_at: datetime`
       - `SimulationCheckpoint`: `id: UUID = Field(default_factory=uuid4, primary_key=True)`, `active_state_id: UUID = Field(foreign_key="simulationstate.id", ondelete="CASCADE", index=True)`, `snapshot_state_id: UUID = Field(foreign_key="simulationstate.id", ondelete="CASCADE")`, `checkpoint_name: str`, `checkpoint_type: CheckpointType`, `sim_time: float`, `event_seq_at_snapshot: int`, `state_digest: str`, `created_at: datetime`
       - `SimulationEventRecord`: `id: UUID = Field(default_factory=uuid4, primary_key=True)`, `state_id: UUID`, `sequence_id: int`, `sim_time: float`, `priority: int`, `event_type: str`, `entity_id: Optional[UUID] = None`, `payload_json: str = "{}"` (composite index on `state_id, sim_time, priority, sequence_id`)
       - `Item`: `id: UUID`, `state_id: UUID`, `item_number: str`, `name: str`, `description: Optional[str] = None`, `weight_kg_per_case: float`, `abc_class: str = "B"`, `default_pkv_id: Optional[UUID] = None` (composite unique `state_id, item_number`)
       - `PackagingVersion`: `id: UUID`, `state_id: UUID`, `item_id: UUID = Field(foreign_key="item.id", ondelete="CASCADE")`, `version_code: str`, `layers_per_pallet: int`, `cases_per_layer: int`, `cases_per_pallet: int`, `case_length_m: float`, `case_width_m: float`, `case_height_m: float`, `case_volume_m3: float`, `robot_depalletizable: bool = True`, `robot_palletizable: bool = True`
       - `LoadingAid`: `id: UUID`, `state_id: UUID`, `code: str`, `aid_type: LoadingAidType`, `tare_weight_kg: float`, `own_volume_m3: float`
       - `LoadingUnitCubature`: `id: UUID`, `state_id: UUID`, `loading_aid_id: UUID = Field(foreign_key="loadingaid.id")`, `name: str`, `max_base_area_m2: float`, `max_height_m: float`, `max_total_volume_m3: float`, `max_load_volume_m3: float`, `max_weight_kg: float`
       - `StorageArea`: `id: UUID`, `state_id: UUID`, `area_type: StorageAreaType`, `name: str`, `max_capacity_units: Optional[int] = None`, `current_units_count: int = 0`, `reserved_inbound_count: int = 0`
       - `RepackingStation`: table named `repacking_station` (explicit rename from Station per ADR and Phase 1 decisions), `id: UUID`, `state_id: UUID`, `station_code: str`, `station_type: StationType`, `operator_type: OperatorType`, `processing_time_per_unit_s: float`, `is_busy: bool = False`, `active_order_id: Optional[UUID] = None`, `available_at_sim_time: float = 0.0`
       - `LoadingUnit`: `id: UUID`, `state_id: UUID`, `lu_barcode: str`, `loading_aid_id: UUID = Field(foreign_key="loadingaid.id")`, `cubature_id: UUID = Field(foreign_key="loadingunitcubature.id")`, `current_area_type: Optional[StorageAreaType] = None`, `current_station_id: Optional[UUID] = None`, `in_transit_tpo_id: Optional[UUID] = None`, `is_homogeneous: bool = True`, `is_robot_compatible: bool = True`, `current_load_volume_m3: float = 0.0`, `current_total_volume_m3: float = 0.0`, `allocated_to_order_id: Optional[UUID] = None`
       - `LoadingUnitItem`: `id: UUID`, `state_id: UUID`, `lu_id: UUID = Field(foreign_key="loadingunit.id", ondelete="CASCADE")`, `item_id: UUID = Field(foreign_key="item.id")`, `pkv_id: UUID = Field(foreign_key="packagingversion.id")`, `case_quantity: int = Field(ge=1)`, `layer_quantity: float = 0.0`
       - `RepackingOrder`: `id: UUID`, `state_id: UUID`, `rpo_number: str`, `item_id: UUID = Field(foreign_key="item.id")`, `pkv_id: UUID = Field(foreign_key="packagingversion.id")`, `source_lu_id: Optional[UUID] = None`, `target_station_id: Optional[UUID] = None`, `target_loading_aid_id: UUID`, `target_cubature_id: UUID`, `layers_to_repack: int = Field(ge=1)`, `cases_to_yield: int`, `layers_completed: int = 0`, `status: OrderStatus = OrderStatus.PLANNED`, `planned_start_time: float = 0.0`, `estimated_duration: float = 0.0`, `planned_finish_time: float = 0.0`, `latest_finish_time: float = 0.0`, `actual_start_time: Optional[float] = None`, `actual_finish_time: Optional[float] = None`
       - `PickingOrder`: `id: UUID`, `state_id: UUID`, `pio_number: str`, `target_station_id: Optional[UUID] = None`, `outbound_lu_id: Optional[UUID] = None`, `target_cubature_id: UUID`, `status: OrderStatus = OrderStatus.PLANNED`, `total_cases_required: int = 0`, `total_cases_picked: int = 0`, `planned_start_time: float = 0.0`, `estimated_duration: float = 0.0`, `planned_finish_time: float = 0.0`, `latest_finish_time: float = 0.0`, `actual_start_time: Optional[float] = None`, `actual_finish_time: Optional[float] = None`
       - `PickingOrderLine`: `id: UUID`, `state_id: UUID`, `pio_id: UUID = Field(foreign_key="pickingorder.id", ondelete="CASCADE")`, `item_id: UUID = Field(foreign_key="item.id")`, `pkv_id: UUID = Field(foreign_key="packagingversion.id")`, `cases_required: int = Field(ge=1)`, `cases_allocated_in_reserve: int = 0`, `cases_picked: int = 0`, `sequence_index: int = 0`
       - `TransportOrder`: `id: UUID`, `state_id: UUID`, `tpo_number: str`, `lu_id: UUID = Field(foreign_key="loadingunit.id")`, `related_rpo_id: Optional[UUID] = None`, `related_pio_id: Optional[UUID] = None`, `source_zone: str`, `target_zone: str`, `priority: int = 50`, `transit_duration_s: float`, `status: OrderStatus = OrderStatus.PLANNED`, `release_time: float = 0.0`, `start_time: Optional[float] = None`, `arrival_time: Optional[float] = None`

    Provide aliases:
    `StorageLocation = StorageArea`
    `Container = LoadingUnit`
    `OrderLine = PickingOrderLine`

    AVOID: Defining v2.0 tables `MovementLog` or `TelemetrySample` in v1.0 models.
    USE: Explicit foreign keys with `ondelete="CASCADE"` on state child tables.
  </action>
  <verify>
    warehouse_sim/.venv/bin/python -c "from warehouse_sim.src.models import SimulationProfile, SimulationState, RepackingStation, LoadingUnit, PickingOrder; print('Models OK')"
  </verify>
  <done>
    `warehouse_sim/src/models.py` imports cleanly, table names and fields match specifications, and `RepackingStation` is defined with table `repacking_station`.
  </done>
</task>

<task type="auto">
  <name>Implement DatabaseManager and UnitOfWork transaction manager</name>
  <files>
    warehouse_sim/src/database.py
  </files>
  <action>
    Create `warehouse_sim/src/database.py`:
    1. `DatabaseManager`:
       - Default `db_url: str = "sqlite:///warehouse_sim/data/warehouse_sim.db"`.
       - Create SQLAlchemy engine with `connect_args={"check_same_thread": False}`.
       - Attach SQLite connect listener:
         ```python
         @event.listens_for(engine, "connect")
         def set_sqlite_pragma(dbapi_connection, connection_record):
             cursor = dbapi_connection.cursor()
             cursor.execute("PRAGMA foreign_keys=ON")
             cursor.execute("PRAGMA journal_mode=WAL")
             cursor.execute("PRAGMA busy_timeout=5000")
             cursor.execute("PRAGMA synchronous=NORMAL")
             cursor.close()
         ```
       - `create_db_and_tables()`: calls `SQLModel.metadata.create_all(self.engine)` (ensuring parent directories for SQLite db exist).
       - `get_session() -> Session`: returns a new SQLModel Session.
       - `unit_of_work() -> ContextManager[UnitOfWork]`: context manager yielding an active `UnitOfWork` instance.

    2. Repositories:
       - `ProfileRepository(session: Session)`: CRUD for `SimulationProfile`.
       - `InventoryRepository(session: Session)`: queries and updates for `LoadingUnit`, `LoadingUnitItem`, `StorageArea`.
       - `OrderRepository(session: Session)`: queries and updates for `RepackingOrder`, `PickingOrder`, `PickingOrderLine`, `TransportOrder`.
       - `StationRepository(session: Session)`: queries and updates for `RepackingStation`.
       - `StateRepository(session: Session)`: queries and base operations for `SimulationState` and `SimulationCheckpoint`.

    3. `UnitOfWork`:
       - Attributes: `session: Session`, `profiles: ProfileRepository`, `states: StateRepository`, `inventory: InventoryRepository`, `orders: OrderRepository`, `stations: StationRepository`.
       - `commit()`: flushes and commits the session.
       - `rollback()`: rolls back the session.
       - Context manager `__enter__` and `__exit__`:
         On unhandled exception, calls `rollback()` and re-raises. On normal exit, auto-commits if pending changes exist (or commits explicitly).

    AVOID: Creating multiple distinct engines or forgetting to enforce SQLite pragmas on every connection.
    USE: Scoped `UnitOfWork` blocks for all database mutations.
  </action>
  <verify>
    warehouse_sim/.venv/bin/python -c "from warehouse_sim.src.database import DatabaseManager; db = DatabaseManager('sqlite:///:memory:'); db.create_db_and_tables(); print('DatabaseManager OK')"
  </verify>
  <done>
    `DatabaseManager` creates SQLite database and tables in-memory or on disk with required PRAGMAs, and `UnitOfWork` provides repository access.
  </done>
</task>

<task type="auto">
  <name>Implement comprehensive unit tests for domain models, relations, cascades, and database PRAGMAs</name>
  <files>
    warehouse_sim/tests/test_models.py
  </files>
  <action>
    Create `warehouse_sim/tests/test_models.py` verifying:
    1. Pragmas: `test_sqlite_pragmas` verifies `journal_mode` is `WAL` (or `memory` for in-memory, WAL on file), `foreign_keys` is `1` (ON), and `busy_timeout` is `5000`.
    2. PKV Validation: `test_packaging_version_cases_per_pallet` asserts `cases_per_pallet == layers_per_pallet * cases_per_layer`.
    3. StorageArea & LoadingUnit:
       - Single-case Tray in `PICKING_RESERVE` validation.
       - LoadingUnit cubature load and total volume calculations.
    4. Foreign Key Cascades:
       - Creating a `SimulationProfile`, `SimulationState`, `StorageArea`, `RepackingStation`, and `Item`.
       - Deleting `SimulationState` automatically cascades and deletes all associated `StorageArea`, `RepackingStation`, `Item`, `LoadingUnit`, and `PickingOrder` rows without orphaned records.
    5. Multi-State Isolation:
       - Creating two distinct `SimulationState` records (`state_a` and `state_b`).
       - Seeding entities in `state_a` does not expose them to queries filtered by `state_b`.
    6. Table Name Verification:
       - Asserts `RepackingStation.__tablename__ == "repacking_station"`.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_models.py -v
  </verify>
  <done>
    All unit tests in `warehouse_sim/tests/test_models.py` pass cleanly.
  </done>
</task>

</tasks>

## Must-Haves
After all tasks complete, verify:
- [ ] `RepackingStation.__tablename__ == "repacking_station"`.
- [ ] SQLite connection PRAGMA `foreign_keys=ON` is active and cascade deletion works.
- [ ] Multi-state scoping isolates child entities between two states in the same database.
- [ ] `pytest warehouse_sim/tests/test_models.py` passes 100%.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in tests
