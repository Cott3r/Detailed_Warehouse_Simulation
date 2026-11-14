---
phase: 1
plan: 1
wave: 1
depends_on: []
files_modified:
  - warehouse_sim/src/models.py
  - warehouse_sim/src/database.py
  - warehouse_sim/tests/test_replay_models.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "LUStateType, StationVisualStatus, and CorridorId enums exist in warehouse_sim/src/models.py with exact specified member values"
    - "MovementLog and TelemetrySample SQLModel entities exist with composite indexes ix_movement_state_time, ix_movement_lu, and uq_telemetry_state_sim_time"
    - "MovementLog.lu_id and MovementLog.item_id do not have database-level foreign keys to loadingunit.id or item.id"
    - "MovementLog and TelemetrySample are excluded from compute_state_digest() and _copy_child_entities() so v1.0 state digests remain bit-for-bit identical"
  artifacts:
    - "warehouse_sim/src/models.py"
    - "warehouse_sim/src/database.py"
    - "warehouse_sim/tests/test_replay_models.py"
---

# Plan 1.1: Historical Replay Persistence Models & Database Schema

<objective>
Implement the interval-based historical replay enumerations (`LUStateType`, `StationVisualStatus`, `CorridorId`) and SQLModel persistence entities (`MovementLog`, `TelemetrySample`) with composite time-interval indexes in `warehouse_sim/src/models.py`, register them in `warehouse_sim/src/database.py`, and verify with dedicated tests while strictly preserving `compute_state_digest()` determinism invariants.
</objective>

<context>
Load for context:
- .gsd/SPEC.md
- .gsd/ROADMAP.md
- .gsd/phases/1/RESEARCH.md
- Documentation/06_Historical_Replay_and_FastAPI_Backend.md
- warehouse_sim/src/models.py
- warehouse_sim/src/database.py
</context>

<tasks>

<task type="auto">
  <name>Add replay enums and SQLModel entities to models.py</name>
  <files>warehouse_sim/src/models.py</files>
  <action>
    Add the following enums and SQLModel entities to `warehouse_sim/src/models.py`:
    1. Enums (`warehouse_sim/src/models.py`):
       - `LUStateType(str, Enum)`: `IN_STORAGE = "IN_STORAGE"`, `IN_TRANSIT = "IN_TRANSIT"`, `AT_STATION = "AT_STATION"`
       - `StationVisualStatus(str, Enum)`: `IDLE = "IDLE"`, `WAITING_FOR_LU = "WAITING_FOR_LU"`, `REPACKING = "REPACKING"`, `PICKING = "PICKING"`, `BLOCKED_BY_RESERVE_CAPACITY = "BLOCKED_BY_RESERVE_CAPACITY"`
       - `CorridorId(str, Enum)`: `CORRIDOR_A_FORWARD = "CORRIDOR_A_FORWARD"`, `CORRIDOR_A_RETURN = "CORRIDOR_A_RETURN"`, `CORRIDOR_B = "CORRIDOR_B"`, `CORRIDOR_C = "CORRIDOR_C"`, `CORRIDOR_D = "CORRIDOR_D"`
    2. SQLModel entities:
       - `MovementLog(SQLModel, table=True)`:
         - `__table_args__ = (Index("ix_movement_state_time", "state_id", "enter_sim_time", "exit_sim_time"), Index("ix_movement_lu", "state_id", "lu_id"))`
         - `id: UUID = Field(default_factory=uuid4, primary_key=True)`
         - `profile_id: UUID = Field(foreign_key="simulationprofile.id", ondelete="CASCADE", index=True)`
         - `state_id: UUID = Field(foreign_key="simulationstate.id", ondelete="CASCADE", index=True)`
         - `lu_id: UUID = Field(index=True)` (NO foreign key constraint to loadingunit.id)
         - `lu_barcode: str`
         - `loading_aid_type: LoadingAidType`
         - `item_id: Optional[UUID] = Field(default=None)` (NO foreign key constraint to item.id)
         - `item_number: str`
         - `pkv_code: str`
         - `quantity_cases: int`
         - `quantity_layers: float`
         - `is_full_pallet: bool`
         - `is_homogeneous: bool`
         - `is_robot_compatible: bool`
         - `state_type: LUStateType`
         - `location_or_source: str`
         - `target_location: Optional[str] = Field(default=None)`
         - `corridor_id: Optional[CorridorId] = Field(default=None)`
         - `enter_sim_time: float`
         - `exit_sim_time: Optional[float] = Field(default=None)`
         - `order_id: Optional[UUID] = Field(default=None)`
         - `order_number: Optional[str] = Field(default=None)`
       - `TelemetrySample(SQLModel, table=True)`:
         - `__table_args__ = (UniqueConstraint("state_id", "sim_time", name="uq_telemetry_state_sim_time"), Index("ix_telemetry_state_time", "state_id", "sim_time"))`
         - `id: UUID = Field(default_factory=uuid4, primary_key=True)`
         - `profile_id: UUID = Field(foreign_key="simulationprofile.id", ondelete="CASCADE", index=True)`
         - `state_id: UUID = Field(foreign_key="simulationstate.id", ondelete="CASCADE", index=True)`
         - `sim_time: float`
         - `high_bay_pallets: int`
         - `scp_reserve_trays: int`
         - `scp_reserve_max_trays: int`
         - `scp_reserve_utilization_pct: float`
         - `hours_of_supply: float`
         - `shipping_buffer_pallets: int`
         - `corridor_a_fwd_lus_per_min: float`
         - `corridor_a_ret_lus_per_min: float`
         - `corridor_b_lus_per_min: float`
         - `corridor_c_lus_per_min: float`
         - `corridor_d_lus_per_min: float`

    AVOID: Adding `foreign_key="loadingunit.id"` or `foreign_key="item.id"` on `MovementLog` fields, because loading units are decommissioned/deleted upon depalletization/consumption or re-inserted during checkpoint restore.
    USE: Plain indexed `UUID` columns for `lu_id` and `item_id`, with CASCADE FK only to `SimulationProfile` and `SimulationState`.
  </action>
  <verify>warehouse_sim/.venv/bin/python -c "from warehouse_sim.src.models import LUStateType, StationVisualStatus, CorridorId, MovementLog, TelemetrySample; print('Models imported successfully')"</verify>
  <done>Enums and SQLModel entities import cleanly with correct table args and attributes.</done>
</task>

<task type="auto">
  <name>Register replay models in database.py and verify isolation</name>
  <files>warehouse_sim/src/database.py</files>
  <action>
    Update `warehouse_sim/src/database.py`:
    1. Import `MovementLog`, `TelemetrySample`, `LUStateType`, `StationVisualStatus`, `CorridorId` so `SQLModel.metadata.create_all()` creates `movementlog` and `telemetrysample` tables and indexes.
    2. Add a `replay` repository property or direct querying support on `UnitOfWork` if needed for convenient access.
    3. Verify that `compute_state_digest()` (`database.py:688-954`) and `_copy_child_entities()` (`database.py:224-488`) DO NOT include `MovementLog` or `TelemetrySample`.

    AVOID: Modifying `compute_state_digest()` to hash `MovementLog` or `TelemetrySample`. Checkpoint states and deterministic digest calculations must remain bit-for-bit identical to v1.0.
    AVOID: Adding `MovementLog` or `TelemetrySample` to `_copy_child_entities()`, because replay tables are scoped directly to the active `SimulationState.id`.
  </action>
  <verify>warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_models.py -v</verify>
  <done>Existing test_models.py passes and tables are registered in SQLModel metadata.</done>
</task>

<task type="auto">
  <name>Add unit tests for replay persistence models and determinism invariance</name>
  <files>warehouse_sim/tests/test_replay_models.py</files>
  <action>
    Create `warehouse_sim/tests/test_replay_models.py` containing tests:
    1. `test_replay_models_schema_and_indexes`: Verify `MovementLog` and `TelemetrySample` tables and composite indexes (`ix_movement_state_time`, `ix_movement_lu`, `uq_telemetry_state_sim_time`) exist in an in-memory SQLite database.
    2. `test_movement_log_lifecycle_and_unconstrained_fk`: Create a `LoadingUnit`, insert a `MovementLog` pointing to its `lu_id`, then delete the `LoadingUnit`. Verify the `MovementLog` row still exists without FK violation.
    3. `test_cascade_delete_with_state`: Delete the parent `SimulationState` and verify that associated `MovementLog` and `TelemetrySample` rows are deleted via `ON DELETE CASCADE`.
    4. `test_compute_state_digest_invariance`: Verify that inserting `MovementLog` and `TelemetrySample` rows into a `SimulationState` does NOT change its `compute_state_digest()` output.
  </action>
  <verify>warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_replay_models.py -v</verify>
  <done>All tests in test_replay_models.py pass with 100% green assertions.</done>
</task>

</tasks>

<verification>
After all tasks, verify:
- [ ] `MovementLog` and `TelemetrySample` tables are created with composite indexes
- [ ] Deleting a `LoadingUnit` does not violate foreign keys on `MovementLog`
- [ ] `compute_state_digest()` produces identical SHA-256 before and after creating replay rows
</verification>

<success_criteria>
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] Existing `test_models.py` and `test_replay_models.py` pass cleanly
</success_criteria>
