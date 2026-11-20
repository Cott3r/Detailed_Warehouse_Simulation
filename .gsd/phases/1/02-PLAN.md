---
phase: 1
plan: 2
wave: 2
depends_on:
  - "01"
files_modified:
  - warehouse_sim/src/database.py
  - warehouse_sim/tests/test_branching_checkpoints.py
autonomous: true
gap_closure: false
must_haves:
  truths:
    - "StateRepository.create_checkpoint tracks parent_checkpoint_id lineage cleanly without affecting canonical state_digest."
    - "StateRepository._copy_child_entities remaps entity UUIDs inside SimulationEventRecord.payload_json (e.g. tray_id, station_id) and compute_state_digest normalizes those UUIDs to natural keys so branched states execute safely and match parent state_digest."
    - "StateRepository.branch_from_checkpoint creates a new non-snapshot SimulationState linked via parent_state_id and parent_checkpoint_id, clones child entities, clones MovementLog (reopening intervals spanning T) and TelemetrySample (including extended statistics) up to checkpoint.sim_time, and clones ancestor checkpoints so the branch is self-contained without mutating the parent state."
  artifacts:
    - "warehouse_sim/src/database.py implements payload UUID remapping/normalization, checkpoint lineage resolution, clone_checkpoint_snapshot, clone_replay_history, and branch_from_checkpoint."
    - "warehouse_sim/tests/test_branching_checkpoints.py validates repository-level checkpoint lineage, history cloning, pending-event payload remapping, state_digest parity, and parent preservation."
  key_links:
    - "branch_from_checkpoint coordinates _copy_child_entities target_id_override_map with MovementLog lu_id/item_id/order_id uuid5(branch_state.id, orig_id) remapping so MovementRecorder._close_open_interval and reconstruct_snapshot_at work seamlessly on the branch."
    - "branch_from_checkpoint clones ancestor checkpoints (including GENESIS) with remapped _CHECKPOINT_ID_MAP records so reset_to_genesis and rewind_to_time work independently on branched states."
---

# Plan 1.2: Non-Destructive Checkpoint Lineage, History Cloning & Branching in StateRepository

## Objective
Upgrade `StateRepository` in `warehouse_sim/src/database.py` to support parent checkpoint lineage, safe entity-UUID remapping inside event payloads, canonical digest parity across branches, historical `MovementLog`/`TelemetrySample` cloning, and non-destructive `branch_from_checkpoint` with self-contained ancestor checkpoints.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/ROADMAP.md`
- `.gsd/phases/1/RESEARCH.md`
- `warehouse_sim/src/models.py`
- `warehouse_sim/src/database.py`

## Tasks

<task type="auto">
  <name>Add checkpoint lineage resolution, event payload UUID remapping/normalization, and snapshot cloning helpers</name>
  <files>
    warehouse_sim/src/database.py
  </files>
  <action>
    Update `StateRepository` checkpoint creation, deletion, entity cloning, and digest calculation so checkpoints record lineage and pending events (`PIO_CASE_PICKED`, `PIO_COMPLETE`) remap cleanly onto branched states.

    Steps:
    1. In `StateRepository._copy_child_entities`:
       - When cloning `SimulationEventRecord` rows (`ev.event_type != "_CHECKPOINT_ID_MAP"`), parse `ev.payload_json` if non-empty JSON dict; for any string value matching a UUID in `id_map` (such as `tray_id`, `station_id`), replace it with `str(id_map[UUID(val)])` and serialize deterministically with `json.dumps(payload_obj, sort_keys=True)`. Leave non-dict or non-matching payloads unchanged.
       - Extract a small helper `_remap_payload_json(payload_json: str, lookup: dict[UUID, Any], stringify: bool) -> str` (or separate small helpers for UUID->UUID vs UUID->natural_id) so both `_copy_child_entities` and `compute_state_digest` share the exact same safe JSON-traversal logic.
    2. In `StateRepository.compute_state_digest`:
       - Ensure `parent_state_id` and `parent_checkpoint_id` are NOT included in `canonical_obj`.
       - In `ev_list`, normalize any UUID string inside `ev.payload_json` that appears in `entity_natural_map` (using `lu_map`, `station_map`, etc.) to its natural key string (with `sort_keys=True`). When `payload_json` contains no UUIDs from `entity_natural_map`, preserve existing string representation so all legacy digests remain bit-for-bit identical.
    3. Update `StateRepository.find_nearest_checkpoint_before`:
       - Add `SimulationCheckpoint.event_seq_at_snapshot.desc()` as tertiary tie-breaker after `sim_time.desc(), created_at.desc()`.
    4. Update `StateRepository.create_checkpoint(self, active_state_id, checkpoint_name, checkpoint_type, parent_checkpoint_id=None)`:
       - Before creating the new `SimulationCheckpoint`, if `checkpoint_type == CheckpointType.GENESIS`, set `resolved_parent = None`. Else if `parent_checkpoint_id is not None`, use it. Else look up `prior = self.find_nearest_checkpoint_before(active_state_id, active_state.sim_time)` and set `resolved_parent = prior.id if prior else active_state.parent_checkpoint_id`.
       - Persist `parent_checkpoint_id=resolved_parent` on `SimulationCheckpoint`.
    5. Update `StateRepository.delete_checkpoint` (and the pruning loop in `restore_checkpoint_into_active`):
       - Before deleting `checkpoint`, re-link any remaining `SimulationCheckpoint` on the same `active_state_id` whose `parent_checkpoint_id == checkpoint.id` to `checkpoint.parent_checkpoint_id` so the remaining checkpoint lineage chain has no dangling gaps.
    6. Add clean snapshot/replay-state helpers on `StateRepository` and `ReplayRepository`:
       - On `ReplayRepository`: add `get_telemetry_sample_at(self, state_id: UUID, sim_time: float) -> Optional[TelemetrySample]` for exact `(state_id, sim_time)` lookup.
       - On `StateRepository.clone_snapshot_for_checkpoint(self, source_snapshot_state_id: UUID, new_snapshot_name: str, original_active_entity_ids: Optional[dict[str, str]] = None) -> SimulationState`:
         Reads `source_snapshot_state`'s `_CHECKPOINT_ID_MAP` (`{snap_id_str: orig_id_str}`) if `original_active_entity_ids` is not supplied, creates `new_snap = SimulationState(..., is_checkpoint_snapshot=True)` copying all simulation scalars from `source_snapshot_state`, calls `_copy_child_entities(source_snapshot_state_id, new_snap.id, target_id_override_map={}, is_checkpoint_snapshot=False)` to obtain `id_map = {old_snap_id: new_snap_id}` (so PKs on `new_snap` are fresh unique UUIDs!), and writes a fresh `_CHECKPOINT_ID_MAP` `SimulationEventRecord` onto `new_snap.id` mapping `{str(new_snap_id): orig_map.get(str(old_snap_id), str(old_snap_id)) for old_snap_id, new_snap_id in id_map.items()}`.
       - On `StateRepository`: add `prepare_temp_state_from_checkpoint(self, checkpoint_id: UUID, temp_state_name: str) -> tuple[UUID, dict[UUID, UUID], dict[str, str]]` (clones `checkpoint.snapshot_state_id` into a temporary non-snapshot `SimulationState` and returns `(temp_state.id, snap_to_temp_map, snap_reverse_map)`) and `finalize_temp_state_as_checkpoint(self, active_state_id: UUID, temp_state_id: UUID, checkpoint_name: str, checkpoint_type: CheckpointType, parent_checkpoint_id: UUID, snap_to_temp_map: dict[UUID, UUID], snap_reverse_map: dict[str, str]) -> SimulationCheckpoint` (deletes temporary checkpoints/snapshots, `MovementLog`s, and `TelemetrySample`s on `temp_state_id`, reconciles `_CHECKPOINT_ID_MAP` back to `active_state_id` using `snap_to_temp_map`/`snap_reverse_map` plus natural-key matching against `active_state_id`'s live entities and `MovementLog` `lu_barcode -> lu_id` for decommissioned LUs, sets `is_checkpoint_snapshot=True`, computes digest, and creates `SimulationCheckpoint`).

    AVOID: Calling `clone_state_as_checkpoint(snapshot_state_id, ...)` directly when copying an existing snapshot, because `_copy_child_entities` would record `reverse_id_map` pointing to the old snapshot's UUIDs instead of the target active/branch state's original entity UUIDs.
    AVOID: Including `parent_state_id` or `parent_checkpoint_id` in `compute_state_digest`, which would break digest equality between a branch and its source checkpoint.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_state_repository.py -q
  </verify>
  <done>
    `test_state_repository.py` passes cleanly, `SimulationCheckpoint.parent_checkpoint_id` is tracked automatically, and pending event payload UUIDs remap and normalize consistently.
  </done>
</task>

<task type="auto">
  <name>Implement clone_replay_history and non-destructive branch_from_checkpoint in StateRepository</name>
  <files>
    warehouse_sim/src/database.py
  </files>
  <action>
    Implement full replay-history cloning and non-destructive branching from any checkpoint into a self-contained `SimulationState`.

    Steps:
    1. Add `StateRepository.clone_replay_history(self, source_state_id: UUID, target_state_id: UUID, target_profile_id: UUID, cutoff_sim_time: float, entity_id_remap: Optional[dict[UUID, UUID]] = None) -> None`:
       - Let `T = round(float(cutoff_sim_time), 6)` and define `remap_entity(uid: Optional[UUID]) -> Optional[UUID]`: returns `None` if `uid is None`, else `entity_id_remap[uid]` if present, else `uuid5(target_state_id, str(uid))`.
       - Query `MovementLog` rows for `source_state_id` with `MovementLog.enter_sim_time <= T` ordered by `enter_sim_time.asc()`.
       - If `T == 0.0`, filter to rows where `ml.state_type == LUStateType.IN_STORAGE` (matching `prune_after_rewind` genesis semantics).
       - For each retained `MovementLog`, create a cloned `MovementLog` with new `id=uuid4()`, `profile_id=target_profile_id`, `state_id=target_state_id`, `lu_id=remap_entity(ml.lu_id)`, `item_id=remap_entity(ml.item_id)`, `order_id=remap_entity(ml.order_id)`, and `exit_sim_time=None` if `ml.exit_sim_time is not None and ml.exit_sim_time > T` else `ml.exit_sim_time` (reopening intervals active at `T`). Copy all remaining attributes (`lu_barcode`, `loading_aid_type`, `item_number`, `pkv_code`, `quantity_cases`, `quantity_layers`, `is_full_pallet`, `is_homogeneous`, `is_robot_compatible`, `state_type`, `location_or_source`, `target_location`, `corridor_id`, `enter_sim_time`, `order_number`, `lane_index`).
       - Query `TelemetrySample` rows for `source_state_id` with `TelemetrySample.sim_time <= T` ordered by `sim_time.asc()`.
       - For each sample, insert a cloned `TelemetrySample` with new `id=uuid4()`, `profile_id=target_profile_id`, `state_id=target_state_id`, copying all legacy fields AND all 6 extended statistics columns (`high_bay_pallets_by_item_json`, `scp_reserve_cases`, `scp_reserve_cases_by_item_json`, `active_repacking_stations`, `active_tpos`, `active_picking_stations`).
       - Flush changes.
    2. Add `StateRepository.branch_from_checkpoint(self, checkpoint_id: UUID, new_state_name: Optional[str] = None) -> SimulationState`:
       - Fetch `checkpoint = self.get_checkpoint(checkpoint_id)`, `source_active_state = self.get_by_id(checkpoint.active_state_id)`, and `snapshot_state = self.get_by_id(checkpoint.snapshot_state_id)`. Raise `ValueError` if any is missing.
       - Compute `resolved_name = (new_state_name or "").strip() or f"{source_active_state.state_name} [{checkpoint.checkpoint_name}]"`.
       - Create `branch_state = SimulationState(...)` with `is_checkpoint_snapshot=False`, `profile_id=snapshot_state.profile_id`, `parent_state_id=checkpoint.active_state_id`, `parent_checkpoint_id=checkpoint.id`, `state_name=resolved_name`, `status=SimulationRunStatus.PAUSED`, and all simulation scalars (`sim_time`, `speed_multiplier`, `hours_of_supply`, `master_seed`, `rng_state_json`, `pio_config_json`, `exact_wave_cursor`, `next_entity_seq`, `next_event_seq`, `state_digest`) copied from `snapshot_state`. Flush to materialize `branch_state.id`.
       - Load `_CHECKPOINT_ID_MAP` (`snap_reverse_map = {snap_id_str: orig_source_id_str}`) from `checkpoint.snapshot_state_id`.
       - Build `target_id_override_map = {snap_id_str: str(uuid5(branch_state.id, orig_source_id_str)) for snap_id_str, orig_source_id_str in snap_reverse_map.items()}` so every entity in `branch_state` receives `uuid5(branch_state.id, orig_source_id_str)`.
       - Call `self._copy_child_entities(source_state_id=snapshot_state.id, target_state_id=branch_state.id, target_id_override_map=target_id_override_map, is_checkpoint_snapshot=False)`.
       - Call `self.clone_replay_history(source_state_id=source_active_state.id, target_state_id=branch_state.id, target_profile_id=branch_state.profile_id, cutoff_sim_time=checkpoint.sim_time)`. (Note: `remap_entity` uses `uuid5(branch_state.id, str(orig_id))`, matching `target_id_override_map` 1-to-1!)
       - Clone ancestor checkpoints on `source_active_state.id` where `round(c.sim_time, 6) <= round(checkpoint.sim_time, 6)` (sorted by `(round(c.sim_time, 6), 0 if c.checkpoint_type == CheckpointType.GENESIS else 1, c.created_at)`):
         - For each `src_ckpt`, load its snapshot's `_CHECKPOINT_ID_MAP` (`{snap_id: orig_src_id}`) and build `orig_to_branch_map = {snap_id: str(uuid5(branch_state.id, orig_src_id)) for snap_id, orig_src_id in src_rev.items()}`.
         - Call `cloned_snap = self.clone_snapshot_for_checkpoint(src_ckpt.snapshot_state_id, f"{src_ckpt.checkpoint_name}_snapshot", original_active_entity_ids=orig_to_branch_map)`.
         - Insert `cloned_ckpt = SimulationCheckpoint(active_state_id=branch_state.id, snapshot_state_id=cloned_snap.id, parent_checkpoint_id=src_to_cloned_ckpt_id.get(src_ckpt.parent_checkpoint_id), checkpoint_name=src_ckpt.checkpoint_name, checkpoint_type=src_ckpt.checkpoint_type, sim_time=src_ckpt.sim_time, event_seq_at_snapshot=src_ckpt.event_seq_at_snapshot, state_digest=src_ckpt.state_digest)`.
         - Track `src_to_cloned_ckpt_id[src_ckpt.id] = cloned_ckpt.id`.
         - If `src_ckpt.checkpoint_type == CheckpointType.GENESIS` or `src_ckpt.id == source_active_state.genesis_checkpoint_id`: set `branch_state.genesis_checkpoint_id = cloned_ckpt.id`.
       - Flush and return `branch_state`.

    AVOID: Mutating or deleting any rows belonging to `source_active_state` or `checkpoint` during `branch_from_checkpoint`.
    AVOID: Using different UUID derivation rules between `_copy_child_entities` and `clone_replay_history`; both MUST map source active entity `orig_id` to `uuid5(branch_state.id, str(orig_id))`.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_state_repository.py warehouse_sim/tests/test_replay_models.py -q
  </verify>
  <done>
    `StateRepository.branch_from_checkpoint` and `clone_replay_history` pass repository and replay schema checks without breaking existing tests.
  </done>
</task>

<task type="auto">
  <name>Write repository tests for checkpoint lineage, history cloning, and non-destructive branching</name>
  <files>
    warehouse_sim/tests/test_branching_checkpoints.py
  </files>
  <action>
    Create `warehouse_sim/tests/test_branching_checkpoints.py` with comprehensive repository-level tests covering lineage, history cloning, payload remapping, and branch isolation.

    Steps:
    1. Add `test_checkpoint_parent_lineage_chain_and_auto_relinking(db)`:
       - Create GENESIS (`t=0`), AUTO (`t=20`), MANUAL (`t=40`), AUTO (`t=60`); verify `parent_checkpoint_id` chain (`None -> GENESIS -> AUTO@20 -> MANUAL@40`).
       - Delete `AUTO@20` via `delete_checkpoint` and verify `MANUAL@40.parent_checkpoint_id` relinks cleanly to `GENESIS`.
    2. Add `test_branch_from_checkpoint_clones_entities_history_and_ancestor_checkpoints(db)`:
       - Seed `SimulationState` with items, loading units, pending `PIO_CASE_PICKED` & `PIO_COMPLETE` `SimulationEventRecord`s (containing `tray_id` and `station_id` in `payload_json`), GENESIS checkpoint (`t=0`), intermediate checkpoint (`t=30`), `MovementLog` rows (before `30`, spanning `30`, and after `30`), and extended `TelemetrySample` rows (`t=0, 15, 30, 45`) with populated `high_bay_pallets_by_item_json`, `scp_reserve_cases_by_item_json`, `active_repacking_stations`, `active_tpos`, `active_picking_stations`.
       - Branch from `t=30` checkpoint (`branch_state = uow.states.branch_from_checkpoint(ckpt_30.id, "branch_a")`).
       - Assert:
         - `branch_state.parent_state_id == source_state.id` and `branch_state.parent_checkpoint_id == ckpt_30.id`.
         - `compute_state_digest(branch_state.id) == ckpt_30.state_digest` (even with `PIO_CASE_PICKED` / `PIO_COMPLETE` payload UUIDs!).
         - Pending `SimulationEventRecord.payload_json` on `branch_state` contains `branch_state`'s remapped `tray_id` and `station_id` UUIDs (NOT `source_state`'s UUIDs).
         - `MovementLog` rows on `branch_state` exclude `enter_sim_time > 30`, reopen spanning intervals (`exit_sim_time is None`), and remap `lu_id`/`item_id`/`order_id` to match `branch_state`'s entities.
         - `TelemetrySample` rows on `branch_state` exclude `sim_time > 30` and preserve all extended statistics columns up to `t=30`.
         - `branch_state` has cloned `GENESIS` and `t=30` checkpoints; `reset_to_genesis(branch_state.id)` succeeds without affecting `source_state` or its `t=45` data!
    3. Add `test_nested_branch_of_branch_and_branch_from_genesis(db)`:
       - Branch from `GENESIS` (`T=0.0`, verifying non-storage `MovementLog` filtering) and branch a second-generation child branch from a checkpoint created on a first-generation branch, verifying digest parity and complete sibling isolation.

    AVOID: Sharing entity UUIDs across branched states or skipping `_CHECKPOINT_ID_MAP` verification, because `MovementRecorder` interval closing and `restore_checkpoint_into_active` rely on exact entity ID consistency.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_branching_checkpoints.py warehouse_sim/tests/test_state_repository.py -q
  </verify>
  <done>
    All tests in `test_branching_checkpoints.py` and `test_state_repository.py` pass cleanly.
  </done>
</task>

</tasks>

## Must-Haves
After all tasks complete, verify:
- [ ] `create_checkpoint` records `parent_checkpoint_id` lineage automatically and `delete_checkpoint` relinks child checkpoints without dangling gaps.
- [ ] `_copy_child_entities` remaps UUIDs inside `SimulationEventRecord.payload_json` and `compute_state_digest` normalizes them to natural IDs while remaining invariant to `parent_state_id` and `parent_checkpoint_id`.
- [ ] `branch_from_checkpoint` non-destructively creates an isolated `SimulationState` with cloned entities, aligned `MovementLog` intervals, cloned `TelemetrySample` extended statistics up to `checkpoint.sim_time`, and self-contained ancestor checkpoints.

## Success Criteria
- [ ] All tasks verified passing via targeted `pytest` runs.
- [ ] Must-haves confirmed.
- [ ] Zero regressions in `test_state_repository.py` and `test_replay_models.py`.
