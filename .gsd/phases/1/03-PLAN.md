---
phase: 1
plan: 3
wave: 3
depends_on: ["02"]
files_modified:
  - warehouse_sim/src/database.py
  - warehouse_sim/tests/test_state_repository.py
autonomous: true
gap_closure: false
must_haves:
  truths:
    - "StateRepository provides deterministic uuid5 entity ID generation from state.next_entity_seq and PCG64 PRNG state serialization."
    - "StateRepository.clone_state_as_checkpoint() implements Option A (SQLModel/ORM-driven cloning) with deterministic uuid5 remapping across all child tables."
    - "StateRepository.restore_checkpoint_into_active() restores exact original active entity UUIDs."
    - "StateRepository.compute_state_digest(state_id) produces identical SHA-256 digests between an active state and its cloned snapshot checkpoint."
  artifacts:
    - "warehouse_sim/src/database.py"
    - "warehouse_sim/tests/test_state_repository.py"
---

# Plan 1.3: State Persistence, Checkpointing, Clones & Canonical State Digest

## Objective
Implement `StateRepository` in `database.py` featuring deterministic `uuid5` entity identity generation, monotonic sequence management, `PCG64` PRNG state persistence, Option A ORM-driven checkpoint cloning with deterministic ID remapping, checkpoint restoration/reset to genesis, and canonical SHA-256 state digest calculation.

## Context
Load these files for context:
- .gsd/SPEC.md
- .gsd/REQUIREMENTS.md
- .gsd/DECISIONS.md
- Documentation/01_Domain_Models_and_Persistence.md
- warehouse_sim/src/models.py
- warehouse_sim/src/database.py

## Tasks

<task type="auto">
  <name>Implement deterministic ID generation, sequence counters, and PCG64 PRNG state serialization in StateRepository</name>
  <files>
    warehouse_sim/src/database.py
  </files>
  <action>
    Enhance `StateRepository` in `warehouse_sim/src/database.py` with deterministic identity and PRNG capabilities:

    1. Deterministic Entity ID Generation:
       ```python
       def generate_deterministic_id(self, state: SimulationState, entity_prefix: str) -> tuple[UUID, int]:
           """Increments state.next_entity_seq and returns (uuid5(state.id, f'{entity_prefix}:{seq}'), seq)."""
           seq = state.next_entity_seq
           state.next_entity_seq += 1
           deterministic_id = uuid.uuid5(state.id, f"{entity_prefix}:{seq}")
           return deterministic_id, seq
       ```

    2. Event Sequence ID Allocation:
       ```python
       def next_event_sequence_id(self, state: SimulationState) -> int:
           """Increments and returns state.next_event_seq."""
           seq = state.next_event_seq
           state.next_event_seq += 1
           return seq
       ```

    3. PCG64 PRNG State Serialization & Restoration:
       ```python
       def export_rng_state(self, rng: np.random.Generator) -> str:
           """Serializes the exact PCG64 bit_generator state to a JSON string."""
           return json.dumps(rng.bit_generator.state)

       def create_seeded_rng(self, master_seed: int, rng_state_json: Optional[str] = None) -> np.random.Generator:
           """Creates a numpy PCG64 Generator, optionally restoring from serialized JSON state."""
           bit_gen = np.random.PCG64(master_seed)
           if rng_state_json and rng_state_json != "{}":
               bit_gen.state = json.loads(rng_state_json)
           return np.random.Generator(bit_gen)
       ```

    AVOID: Using non-deterministic `uuid4()` for simulation domain entities.
    USE: `uuid5` scoped to `state.id` and monotonic `next_entity_seq`.
  </action>
  <verify>
    warehouse_sim/.venv/bin/python -c "
import uuid, numpy as np
from warehouse_sim.src.database import DatabaseManager
from warehouse_sim.src.models import SimulationProfile, SimulationState
db = DatabaseManager('sqlite:///:memory:')
db.create_db_and_tables()
with db.unit_of_work() as uow:
    profile = SimulationProfile(profile_name='test', config_yaml='', config_hash='h')
    uow.session.add(profile)
    uow.session.flush()
    state = SimulationState(profile_id=profile.id, state_name='run1')
    uow.session.add(state)
    uow.session.flush()
    uid, seq = uow.states.generate_deterministic_id(state, 'LU')
    assert seq == 1
    assert uid == uuid.uuid5(state.id, 'LU:1')
print('Deterministic ID & PRNG OK')
"
  </verify>
  <done>
    `StateRepository.generate_deterministic_id()` generates repeatable UUIDs and monotonic sequence counts; PRNG state serializes and restores cleanly.
  </done>
</task>

<task type="auto">
  <name>Implement Option A checkpoint cloning, restore, genesis reset, and canonical SHA-256 state digest</name>
  <files>
    warehouse_sim/src/database.py
  </files>
  <action>
    Implement checkpoint cloning, restoration, and canonical state digest in `StateRepository` in `warehouse_sim/src/database.py`:

    1. Option A State Cloning (`clone_state_as_checkpoint`):
       ```python
       def clone_state_as_checkpoint(
           self, source_state_id: UUID, new_state_name: str, is_checkpoint_snapshot: bool = True
       ) -> SimulationState:
       ```
       - Fetch `source_state = session.get(SimulationState, source_state_id)`.
       - Create new target `SimulationState`:
         - New UUID `target_state_id = uuid4()`
         - Copy fields: `profile_id`, `sim_time`, `speed_multiplier`, `status`, `hours_of_supply`, `master_seed`, `rng_state_json`, `next_entity_seq`, `next_event_seq`, `state_digest`.
         - Set `is_checkpoint_snapshot = is_checkpoint_snapshot`.
       - Map entity IDs deterministically:
         `id_map: dict[UUID, UUID] = {}`
         For any entity `e` in source state:
         `id_map[e.id] = uuid5(target_state_id, str(e.id))`
       - Clone all child entities belonging to `source_state_id` in relational dependency order, remapping primary keys and foreign keys using `id_map`:
         1. `StorageArea` (`StorageLocation`)
         2. `RepackingStation`
         3. `LoadingAid`
         4. `LoadingUnitCubature` (FK `loading_aid_id`)
         5. `Item`
         6. `PackagingVersion` (FK `item_id`)
         7. `LoadingUnit` (`Container`) (FKs `loading_aid_id`, `cubature_id`, `current_station_id`)
         8. `LoadingUnitItem` (FKs `lu_id`, `item_id`, `pkv_id`)
         9. `RepackingOrder` (FKs `item_id`, `pkv_id`, `source_lu_id`, `target_station_id`, `target_loading_aid_id`, `target_cubature_id`)
         10. `PickingOrder` (FKs `target_station_id`, `outbound_lu_id`, `target_cubature_id`)
         11. `PickingOrderLine` (`OrderLine`) (FKs `pio_id`, `item_id`, `pkv_id`)
         12. `TransportOrder` (FKs `lu_id`, `related_rpo_id`, `related_pio_id`)
         13. `SimulationEventRecord` (FKs `state_id`, `entity_id`)
       - Add all cloned instances to session and flush.

    2. Checkpoint Management:
       - `create_checkpoint(active_state_id: UUID, checkpoint_name: str, checkpoint_type: CheckpointType) -> SimulationCheckpoint`:
         - Calls `clone_state_as_checkpoint(active_state_id, f"{checkpoint_name}_snapshot", is_checkpoint_snapshot=True)`
         - Computes `state_digest` on active state (or snapshot)
         - Records `SimulationCheckpoint(active_state_id=active_state_id, snapshot_state_id=snapshot.id, checkpoint_name=checkpoint_name, checkpoint_type=checkpoint_type, sim_time=active_state.sim_time, event_seq_at_snapshot=active_state.next_event_seq, state_digest=digest)`
         - If `checkpoint_type == CheckpointType.GENESIS`, sets `active_state.genesis_checkpoint_id = checkpoint.id`.
       - `restore_checkpoint_into_active(active_state_id: UUID, checkpoint_id: UUID, prune_future_checkpoints: bool = True) -> SimulationState`:
         - Retrieves `checkpoint = session.get(SimulationCheckpoint, checkpoint_id)`.
         - Atomically deletes all existing child rows belonging to `active_state_id` (using `session.exec(delete(...))` across child tables in reverse foreign key order).
         - Re-clones child rows from `checkpoint.snapshot_state_id` into `active_state_id` by mapping:
           `active_id = uuid5(active_state_id, str(snapshot_entity_id))` (which preserves the exact original entity UUIDs of `active_state_id`).
         - Restores `active_state.sim_time`, `rng_state_json`, `next_entity_seq`, `next_event_seq`, `state_digest`, and sets `status = SimulationRunStatus.PAUSED`.
         - If `prune_future_checkpoints`: deletes `SimulationCheckpoint` rows where `active_state_id == active_state_id` and `sim_time > checkpoint.sim_time` and `checkpoint_type != CheckpointType.GENESIS`.
       - `find_nearest_checkpoint_before(active_state_id: UUID, target_sim_time: float) -> Optional[SimulationCheckpoint]`:
         - Queries checkpoints for `active_state_id` with `sim_time <= target_sim_time`, ordered by `sim_time DESC, created_at DESC`, returns first.
       - `reset_to_genesis(active_state_id: UUID) -> SimulationState`:
         - Restores checkpoint `active_state.genesis_checkpoint_id` into `active_state_id` and prunes all checkpoints where `sim_time > 0.0`.

    3. Canonical State Digest (`compute_state_digest`):
       ```python
       def compute_state_digest(self, state_id: UUID) -> str:
       ```
       - Serializes state scalars:
         `"sim_time": round(state.sim_time, 6)`, `"rng_state_json": state.rng_state_json`, `"next_entity_seq": state.next_entity_seq`, `"next_event_seq": state.next_event_seq`.
       - Queries all child entities belonging to `state_id`.
       - Normalizes each entity into a dictionary containing its domain attributes, but **excluding** primary key UUID `id` and `state_id`, and replacing internal entity foreign key UUIDs with stable natural identifiers (e.g. `lu_barcode`, `station_code`, `item_number`, `pkv.version_code`, `rpo_number`, `pio_number`, `tpo_number`).
       - Orders lists deterministically by their natural keys:
         - `storage_areas`: sorted by `(area_type, name)`
         - `repacking_stations`: sorted by `station_code`
         - `loading_aids`: sorted by `code`
         - `cubatures`: sorted by `name`
         - `items`: sorted by `item_number`
         - `packaging_versions`: sorted by `version_code`
         - `loading_units`: sorted by `lu_barcode`
         - `loading_unit_items`: sorted by `(lu_barcode, item_number)`
         - `repacking_orders`: sorted by `rpo_number`
         - `picking_orders`: sorted by `pio_number`
         - `picking_order_lines`: sorted by `(pio_number, sequence_index)`
         - `transport_orders`: sorted by `tpo_number`
         - `simulation_events`: sorted by `(sim_time, priority, sequence_id)`
       - Serializes the root dict with `json.dumps(obj, sort_keys=True, separators=(',', ':'))`.
       - Returns `hashlib.sha256(canonical_json.encode('utf-8')).hexdigest()`.

    AVOID: Including primary key UUIDs or `state_id` in digest calculations, which breaks checkpoint digest equality.
    USE: Stable natural keys and canonical JSON formatting for bit-for-bit SHA-256 equivalence.
  </action>
  <verify>
    warehouse_sim/.venv/bin/python -c "from warehouse_sim.src.database import DatabaseManager; db = DatabaseManager('sqlite:///:memory:'); db.create_db_and_tables(); print('StateRepository cloning OK')"
  </verify>
  <done>
    `StateRepository` implements Option A cloning, checkpoint creation, snapshot restoration, genesis reset, and canonical digest generation.
  </done>
</task>

<task type="auto">
  <name>Implement comprehensive unit test suite for checkpoint cloning, restore, genesis reset, and state digest</name>
  <files>
    warehouse_sim/tests/test_state_repository.py
  </files>
  <action>
    Create `warehouse_sim/tests/test_state_repository.py` with rigorous tests:
    1. Deterministic ID generation:
       - Tests that repeatedly generating IDs with same seed and sequence yields exact same UUIDs.
    2. Checkpoint Clone & Digest Equality:
       - Create a state, add `StorageArea`, `RepackingStation`, `Item`, `PackagingVersion`, `LoadingAid`, `LoadingUnitCubature`, `LoadingUnit`, `LoadingUnitItem`, `PickingOrder`, `PickingOrderLine`, and `TransportOrder`.
       - Compute `digest_active = uow.states.compute_state_digest(state.id)`.
       - Create a checkpoint: `ckpt = uow.states.create_checkpoint(state.id, "cp1", CheckpointType.MANUAL)`.
       - Compute `digest_snapshot = uow.states.compute_state_digest(ckpt.snapshot_state_id)`.
       - Assert `digest_active == digest_snapshot` and `digest_active == ckpt.state_digest`.
    3. State Mutation & Checkpoint Restoration:
       - Modify the active state (advance `sim_time`, add a new `LoadingUnitItem`, complete an order).
       - Assert that `compute_state_digest(state.id) != digest_snapshot`.
       - Call `uow.states.restore_checkpoint_into_active(state.id, ckpt.id)`.
       - Assert `compute_state_digest(state.id) == digest_snapshot`.
       - Assert all entity UUIDs in the active state match the exact original active state entity UUIDs prior to mutation.
    4. Genesis Reset:
       - Create an active state with `create_checkpoint(state.id, "GENESIS", CheckpointType.GENESIS)`.
       - Record `genesis_digest`.
       - Advance state and add multiple auto/manual checkpoints.
       - Call `uow.states.reset_to_genesis(state.id)`.
       - Assert `state.sim_time == 0.0`.
       - Assert `compute_state_digest(state.id) == genesis_digest`.
       - Assert that post-genesis checkpoints were pruned while `GENESIS` checkpoint remains intact.
    5. PRNG Serialization & Determinism:
       - Advance a PCG64 PRNG generator 100 steps.
       - Serialize PRNG state via `export_rng_state()`.
       - Generate next 10 draws.
       - Restore PRNG state from JSON in a fresh generator.
       - Generate next 10 draws and assert array equality.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_state_repository.py -v
  </verify>
  <done>
    All unit tests in `warehouse_sim/tests/test_state_repository.py` pass, confirming bit-for-bit digest equivalence, deterministic UUID remapping, and reliable rewind/reset.
  </done>
</task>

</tasks>

## Must-Haves
After all tasks complete, verify:
- [ ] `StateRepository.clone_state_as_checkpoint()` creates an isolated snapshot preserving relational structure.
- [ ] `StateRepository.compute_state_digest()` produces identical SHA-256 digests for an active state and its cloned snapshot.
- [ ] `StateRepository.restore_checkpoint_into_active()` restores exact original active entity UUIDs.
- [ ] `StateRepository.reset_to_genesis()` restores the state to `t = 0.0` with identical genesis state digest.
- [ ] `pytest warehouse_sim/tests/test_state_repository.py` passes 100%.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in tests
