---
phase: 1
plan: 3
wave: 3
tasks_completed: 3
total_tasks: 3
commits:
  - 80a3e1b
  - 1b5bce1
  - 56643c8
status: complete
---

# Phase 1 Plan 3 Summary: State Persistence, Checkpointing, Clones & Canonical State Digest

## Overview
Implemented complete state persistence, checkpointing, and determinism capabilities in `StateRepository` (`warehouse_sim/src/database.py`), verified with comprehensive unit tests (`warehouse_sim/tests/test_state_repository.py`):
1. **Deterministic Entity & Event IDs**: Monotonic sequence allocations (`next_entity_seq`, `next_event_seq`) and reproducible `uuid.uuid5(state.id, f"{prefix}:{seq}")` entity generation.
2. **PCG64 PRNG State Persistence**: Complete serialization of `np.random.PCG64` bit generator state to JSON and lossless restoration.
3. **Option A Checkpoint Cloning**: ORM-driven deep cloning of simulation state and all 13 child entity tables using staged relational flushes and deterministic `uuid5(target_state_id, str(old_id))` remapping.
4. **Snapshot Restoration & Genesis Reset**: Complete atomic restore into active state preserving original active entity UUIDs (via persisted reverse mapping event), future checkpoint pruning, and `reset_to_genesis(active_state_id)`.
5. **Canonical SHA-256 State Digest**: Strict normalization of scalars and domain entities sorted by stable natural keys (excluding PK UUIDs and state_id), ensuring bit-for-bit identical digests between an active simulation state and its cloned checkpoints.

## Tasks Executed

### Task 1: Deterministic ID Generation, Sequence Counters, and PCG64 PRNG Serialization
- Added `generate_deterministic_id(state, entity_prefix)` returning `(uuid5(state.id, f'{entity_prefix}:{seq}'), seq)` and incrementing `state.next_entity_seq`.
- Added `next_event_sequence_id(state)` returning monotonic sequence IDs and incrementing `state.next_event_seq`.
- Added `export_rng_state(rng)` serializing `rng.bit_generator.state` to JSON and `create_seeded_rng(master_seed, rng_state_json)` restoring exact PCG64 generator state.
- **Commit**: `80a3e1b`

### Task 2: Option A Checkpoint Cloning, Restore, Genesis Reset, and State Digest
- Added `_copy_child_entities` executing a 4-stage relational flush across all 13 child entity tables (`StorageArea`, `RepackingStation`, `LoadingAid`, `Item`, `LoadingUnitCubature`, `PackagingVersion`, `LoadingUnit`, `RepackingOrder`, `PickingOrder`, `LoadingUnitItem`, `PickingOrderLine`, `TransportOrder`, `SimulationEventRecord`).
- Staged relational flushing guarantees foreign-key constraints are satisfied in SQLite with `PRAGMA foreign_keys=ON`.
- Added `clone_state_as_checkpoint()` creating isolated simulation snapshots.
- Added `create_checkpoint()` creating `SimulationCheckpoint` metadata, updating `state_digest`, and linking `genesis_checkpoint_id` when `CheckpointType.GENESIS`.
- Added `restore_checkpoint_into_active()` deleting active state child records in reverse-dependency order, re-cloning from snapshot with original active UUID restoration, updating run scalars, setting status to `PAUSED`, and pruning post-checkpoint history.
- Added `reset_to_genesis()` rewinding active simulation state to `t=0.0`.
- Added `find_nearest_checkpoint_before()` querying nearest prior checkpoint by `sim_time DESC, created_at DESC`.
- Added `compute_state_digest()` computing SHA-256 over deterministic canonical JSON of scalars and child tables sorted by natural keys.
- **Commit**: `1b5bce1`

### Task 3: Comprehensive Unit Test Suite
- Created `warehouse_sim/tests/test_state_repository.py` with 7 thorough test cases:
  1. `test_deterministic_id_generation`: Monotonic sequence increments and reproducible UUIDv5 generation.
  2. `test_prng_serialization_and_determinism`: Bit-for-bit repeatability of PCG64 PRNG draws after serialization and restoration.
  3. `test_checkpoint_clone_and_digest_equality`: Verified that active state and cloned snapshot produce identical 64-character SHA-256 digests matching `checkpoint.state_digest`.
  4. `test_state_mutation_and_checkpoint_restoration`: Confirmed state mutation changes the digest, and restore restores the exact original digest and exact original active entity UUIDs.
  5. `test_genesis_reset`: Confirmed rewinding to genesis checkpoint resets `sim_time=0.0`, preserves genesis digest, and prunes post-genesis checkpoints while keeping genesis intact.
  6. `test_find_nearest_checkpoint_before`: Confirmed exact checkpoint selection by target simulation time.
  7. `test_clone_state_isolation`: Verified snapshot independence under subsequent mutations of original state.
- **Commit**: `56643c8`

## Verification Evidence
- `test_state_repository.py`: 7/7 passed in 0.47s
- Full test suite: 26/26 passed across `test_config_schema.py`, `test_models.py`, and `test_state_repository.py` in 0.61s.

## Must-Haves Verification
- [x] `StateRepository.clone_state_as_checkpoint()` creates an isolated snapshot preserving relational structure.
- [x] `StateRepository.compute_state_digest()` produces identical SHA-256 digests for an active state and its cloned snapshot.
- [x] `StateRepository.restore_checkpoint_into_active()` restores exact original active entity UUIDs.
- [x] `StateRepository.reset_to_genesis()` restores the state to `t = 0.0` with identical genesis state digest.
- [x] `pytest warehouse_sim/tests/test_state_repository.py` passes 100%.

