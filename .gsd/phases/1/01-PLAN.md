---
phase: 1
plan: 01
wave: 1
depends_on: []
files_modified:
  - warehouse_sim/src/config_schema.py
  - warehouse_sim/config/default_warehouse.yaml
  - warehouse_sim/config/high_throughput_warehouse.yaml
  - warehouse_sim/src/models.py
  - warehouse_sim/src/database.py
  - warehouse_sim/tests/test_config_schema.py
  - warehouse_sim/tests/test_replay_models.py
  - warehouse_sim/tests/test_state_repository.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "WarehouseConfig supports configuring corridor_c_paths under transport, defaulting to picking_robot.count if omitted or None."
    - "WarehouseConfig derives corridor_b_paths as repacking_robot.count + repacking_worker.count."
    - "Both default_warehouse.yaml and high_throughput_warehouse.yaml validate cleanly with corridor_c_paths."
    - "TransportOrder and MovementLog include lane_index (nullable int >= 0)."
    - "StateRepository preserves lane_index in checkpoint cloning, restoration, and compute_state_digest hashing."
    - "DatabaseManager auto-migrates existing SQLite tables to add lane_index if missing."
  artifacts:
    - "warehouse_sim/src/config_schema.py"
    - "warehouse_sim/src/models.py"
    - "warehouse_sim/src/database.py"
    - "warehouse_sim/config/default_warehouse.yaml"
    - "warehouse_sim/config/high_throughput_warehouse.yaml"
---

# Plan 1.01: Configuration Schema, YAML Profiles & Persistence Layer Support for Corridor Lanes

## Objective
Add Corridor C path count configuration (`corridor_c_paths`) and Corridor B path count derivation (`corridor_b_paths`) to `config_schema.py` and YAML profiles (`default_warehouse.yaml`, `high_throughput_warehouse.yaml`), and extend the `TransportOrder` and `MovementLog` models and database layer (`StateRepository._copy_child_entities`, `compute_state_digest`, and SQLite table migration) to persist and digest `lane_index`.

## Context
Load these files for context:
- [.gsd/SPEC.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/SPEC.md)
- [.gsd/ROADMAP.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/ROADMAP.md)
- [.gsd/phases/1/RESEARCH.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/phases/1/RESEARCH.md)
- [warehouse_sim/src/config_schema.py](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/src/config_schema.py)
- [warehouse_sim/src/models.py](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/src/models.py)
- [warehouse_sim/src/database.py](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/src/database.py)

## Tasks

<task type="auto">
  <name>Add corridor_c_paths and corridor_b_paths to config_schema.py and YAML profiles</name>
  <files>
    warehouse_sim/src/config_schema.py
    warehouse_sim/config/default_warehouse.yaml
    warehouse_sim/config/high_throughput_warehouse.yaml
    warehouse_sim/tests/test_config_schema.py
  </files>
  <action>
    1. In `warehouse_sim/src/config_schema.py`:
       - In `TransportDurationsConfig`, add optional field:
         `corridor_c_paths: Optional[int] = Field(default=None, ge=1, description="Number of parallel movement paths for Corridor C (Picking Reserve -> Picking). Defaults to picking_robot.count.")`.
       - In `StationsConfig`, add property:
         `@property def total_repacking_stations(self) -> int: return self.repacking_robot.count + self.repacking_worker.count`.
       - In `WarehouseConfig`:
         - In `validate_cross_field_rules`, default `self.transport.corridor_c_paths = self.stations.picking_robot.count` if `self.transport.corridor_c_paths is None`.
         - Add computed properties:
           `@property def corridor_b_paths(self) -> int: return self.stations.total_repacking_stations`
           `@property def corridor_c_paths(self) -> int: return self.transport.corridor_c_paths or self.stations.picking_robot.count`
    2. In `warehouse_sim/config/default_warehouse.yaml`:
       - Under `transport:`, add `corridor_c_paths: 2`.
    3. In `warehouse_sim/config/high_throughput_warehouse.yaml`:
       - Under `transport:`, add `corridor_c_paths: 10`.
    4. In `warehouse_sim/tests/test_config_schema.py`:
       - Add test verifying default fallback when `corridor_c_paths` is omitted (resolves to `picking_robot.count`).
       - Add test verifying explicit override validation (`corridor_c_paths: 4`).
       - Add test asserting `corridor_c_paths <= 0` raises `ValidationError`.
       - Verify existing tests `test_reference_profiles_default_warehouse` and `test_reference_profiles_high_throughput_warehouse` pass.

    AVOID: Breaking existing config callers that do not specify `corridor_c_paths`. Always default cleanly to `picking_robot.count`.
    USE: Pydantic field validators and properties for clean backward compatibility.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_config_schema.py
  </verify>
  <done>
    `test_config_schema.py` passes completely; `corridor_c_paths` defaults to `picking_robot.count` when omitted, validates `ge=1`, and both reference YAML profiles load and validate cleanly.
  </done>
</task>

<task type="auto">
  <name>Extend TransportOrder and MovementLog with lane_index and update database layer</name>
  <files>
    warehouse_sim/src/models.py
    warehouse_sim/src/database.py
    warehouse_sim/tests/test_replay_models.py
    warehouse_sim/tests/test_state_repository.py
  </files>
  <action>
    1. In `warehouse_sim/src/models.py`:
       - In `TransportOrder`: add `lane_index: Optional[int] = Field(default=None, ge=0, nullable=True, description="Assigned parallel lane index in corridor (0-indexed). None when queued.")`.
       - In `MovementLog`: add `lane_index: Optional[int] = Field(default=None, ge=0, nullable=True, description="Assigned parallel lane index in corridor (0-indexed).")`.
    2. In `warehouse_sim/src/database.py`:
       - In `DatabaseManager.create_db_and_tables`: after `SQLModel.metadata.create_all(self.engine)`, inspect table columns with `PRAGMA table_info(transportorder)` and `PRAGMA table_info(movementlog)` via raw connection/cursor. If column `lane_index` is missing, execute `ALTER TABLE transportorder ADD COLUMN lane_index INTEGER` / `ALTER TABLE movementlog ADD COLUMN lane_index INTEGER` to prevent schema mismatch against existing SQLite databases.
       - In `StateRepository._copy_child_entities`: ensure `lane_index=tpo.lane_index` is explicitly copied when copying `TransportOrder` instances for checkpoint creation and restoration.
       - In `StateRepository.compute_state_digest`: include `"lane_index": tpo.lane_index` in each entry of `tpo_list` before sorting by `tpo_number`, ensuring lane assignments are hashed into the deterministic state digest.
    3. In `warehouse_sim/tests/test_replay_models.py` and `warehouse_sim/tests/test_state_repository.py`:
       - Add assertions verifying `lane_index` can be set and persisted on `TransportOrder` and `MovementLog`.
       - Add test verifying checkpoint cloning preserves `lane_index` on `TransportOrder`.
       - Verify state digest hashing incorporates `lane_index` and remains identical across checkpoint clone/restoration.

    AVOID: Leaving `lane_index` out of `compute_state_digest` or `_copy_child_entities`, which would cause checkpoint desynchronization and break rewind determinism.
    USE: Safe SQLite column additions and explicit field mappings in `_copy_child_entities`.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_replay_models.py warehouse_sim/tests/test_state_repository.py
  </verify>
  <done>
    `test_replay_models.py` and `test_state_repository.py` pass; `TransportOrder.lane_index` and `MovementLog.lane_index` persist, clone, and hash into `compute_state_digest` deterministically.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `WarehouseConfig` parses `corridor_c_paths` (defaulting to `picking_robot.count`) and computes `corridor_b_paths`.
- [ ] `default_warehouse.yaml` and `high_throughput_warehouse.yaml` load without validation errors.
- [ ] `TransportOrder` and `MovementLog` persist `lane_index: Optional[int]`.
- [ ] Checkpoint cloning and `compute_state_digest` include `lane_index` in hash computation.
- [ ] Targeted tests in `test_config_schema.py`, `test_replay_models.py`, and `test_state_repository.py` pass.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in config schema, replay models, or state repository tests
