"""Unit tests for StateRepository: deterministic ID generation, PCG64 PRNG serialization,
Option A checkpoint cloning, restore, genesis reset, and canonical SHA-256 state digest.
"""

from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone
import numpy as np
import pytest

from warehouse_sim.src.database import DatabaseManager
from warehouse_sim.src.models import (
    CheckpointType,
    Item,
    LoadingAid,
    LoadingAidType,
    LoadingUnit,
    LoadingUnitCubature,
    LoadingUnitItem,
    OperatorType,
    OrderStatus,
    PackagingVersion,
    PickingOrder,
    PickingOrderLine,
    RepackingOrder,
    RepackingStation,
    SimulationEventRecord,
    SimulationProfile,
    SimulationRunStatus,
    SimulationState,
    StationType,
    StorageArea,
    StorageAreaType,
    TransportOrder,
)


@pytest.fixture
def db() -> DatabaseManager:
    manager = DatabaseManager("sqlite:///:memory:")
    manager.create_db_and_tables()
    return manager


def test_deterministic_id_generation(db: DatabaseManager):
    """Verifies that entity IDs and sequence IDs increment monotonically and repeatably."""
    with db.unit_of_work() as uow:
        profile = SimulationProfile(profile_name="prof1", config_yaml="", config_hash="h1")
        uow.profiles.save(profile)
        state1 = SimulationState(profile_id=profile.id, state_name="state1")
        uow.states.save(state1)

        id1, seq1 = uow.states.generate_deterministic_id(state1, "LU")
        id2, seq2 = uow.states.generate_deterministic_id(state1, "LU")
        assert seq1 == 1
        assert seq2 == 2
        assert id1 == uuid.uuid5(state1.id, "LU:1")
        assert id2 == uuid.uuid5(state1.id, "LU:2")
        assert id1 != id2

        event_seq1 = uow.states.next_event_sequence_id(state1)
        event_seq2 = uow.states.next_event_sequence_id(state1)
        assert event_seq1 == 1
        assert event_seq2 == 2

        # Repeat with same state ID produces identical UUIDs
        state2 = SimulationState(id=state1.id, profile_id=profile.id, state_name="state2")
        id1_repeat, seq1_repeat = uow.states.generate_deterministic_id(state2, "LU")
        assert seq1_repeat == 1
        assert id1_repeat == id1


def test_prng_serialization_and_determinism(db: DatabaseManager):
    """Verifies that PCG64 PRNG generator state can be serialized to JSON and restored deterministically."""
    with db.unit_of_work() as uow:
        rng1 = uow.states.create_seeded_rng(42)
        # Advance generator 100 draws
        for _ in range(100):
            rng1.random()

        # Serialize PRNG state
        serialized_state = uow.states.export_rng_state(rng1)
        assert isinstance(serialized_state, str)
        assert "PCG64" in serialized_state

        # Draw 10 numbers from original
        draws1 = [rng1.random() for _ in range(10)]

        # Restore state into a fresh generator with a different master seed
        rng2 = uow.states.create_seeded_rng(master_seed=99999, rng_state_json=serialized_state)
        draws2 = [rng2.random() for _ in range(10)]

        assert np.allclose(draws1, draws2)


def test_checkpoint_clone_and_digest_equality(db: DatabaseManager):
    """Verifies that clone_state_as_checkpoint and compute_state_digest produce identical digests."""
    with db.unit_of_work() as uow:
        profile = SimulationProfile(profile_name="prof_digest", config_yaml="", config_hash="h1")
        uow.profiles.save(profile)
        state = SimulationState(profile_id=profile.id, state_name="active_state", master_seed=42)
        uow.states.save(state)

        # 1. Add StorageArea
        sa = StorageArea(
            state_id=state.id,
            area_type=StorageAreaType.HIGH_BAY_RESERVE,
            name="HBR1",
            max_capacity_units=1000,
            current_units_count=50,
        )
        uow.inventory.save_storage_area(sa)

        # 2. Add RepackingStation
        st = RepackingStation(
            state_id=state.id,
            station_code="REP-01",
            station_type=StationType.REPACKING,
            operator_type=OperatorType.WORKER,
            processing_time_per_unit_s=12.5,
        )
        uow.stations.save(st)

        # 3. Add LoadingAid
        aid = LoadingAid(
            state_id=state.id,
            code="EUR",
            aid_type=LoadingAidType.PALLET,
            tare_weight_kg=25.0,
            own_volume_m3=0.04,
        )
        uow.inventory.save_loading_aid(aid)

        # 4. Add LoadingUnitCubature
        cub = LoadingUnitCubature(
            state_id=state.id,
            loading_aid_id=aid.id,
            name="EUR-STD",
            max_base_area_m2=0.96,
            max_height_m=1.8,
            max_total_volume_m3=1.7,
            max_load_volume_m3=1.66,
            max_weight_kg=1000.0,
        )
        uow.inventory.save_cubature(cub)

        # 5. Add Item & PackagingVersion
        item = Item(
            state_id=state.id,
            item_number="SKU-001",
            name="Widget A",
            weight_kg_per_case=5.0,
            abc_class="A",
        )
        uow.inventory.save_item(item)

        pkv = PackagingVersion(
            state_id=state.id,
            item_id=item.id,
            version_code="V1",
            layers_per_pallet=5,
            cases_per_layer=10,
            case_length_m=0.3,
            case_width_m=0.2,
            case_height_m=0.2,
        )
        uow.inventory.save_packaging_version(pkv)
        item.default_pkv_id = pkv.id
        uow.inventory.save_item(item)

        # 6. Add LoadingUnit & LoadingUnitItem
        lu = LoadingUnit(
            state_id=state.id,
            lu_barcode="LU-000001",
            loading_aid_id=aid.id,
            cubature_id=cub.id,
            current_area_type=StorageAreaType.HIGH_BAY_RESERVE,
        )
        uow.inventory.save_loading_unit(lu)

        lui = LoadingUnitItem(
            state_id=state.id,
            lu_id=lu.id,
            item_id=item.id,
            pkv_id=pkv.id,
            case_quantity=50,
            layer_quantity=5.0,
        )
        uow.inventory.save_loading_unit_item(lui)

        # 7. Add RepackingOrder
        rpo = RepackingOrder(
            state_id=state.id,
            rpo_number="RPO-000001",
            item_id=item.id,
            pkv_id=pkv.id,
            source_lu_id=lu.id,
            target_station_id=st.id,
            target_loading_aid_id=aid.id,
            target_cubature_id=cub.id,
            layers_to_repack=2,
            cases_to_yield=20,
        )
        uow.orders.save_repacking_order(rpo)

        # 8. Add PickingOrder & PickingOrderLine
        pio = PickingOrder(
            state_id=state.id,
            pio_number="PIO-000001",
            target_station_id=st.id,
            target_cubature_id=cub.id,
            status=OrderStatus.RELEASED,
            total_cases_required=10,
        )
        uow.orders.save_picking_order(pio)

        pol = PickingOrderLine(
            state_id=state.id,
            pio_id=pio.id,
            item_id=item.id,
            pkv_id=pkv.id,
            cases_required=10,
            sequence_index=1,
        )
        uow.orders.save_picking_order_line(pol)

        # 9. Add TransportOrder
        tpo = TransportOrder(
            state_id=state.id,
            tpo_number="TPO-000001",
            lu_id=lu.id,
            related_rpo_id=rpo.id,
            related_pio_id=pio.id,
            source_zone="HIGH_BAY",
            target_zone="REPACKING",
            transit_duration_s=25.0,
        )
        uow.orders.save_transport_order(tpo)

        # 10. Add SimulationEventRecord
        event = SimulationEventRecord(
            state_id=state.id,
            sequence_id=1,
            sim_time=0.0,
            priority=50,
            event_type="INITIALIZE",
            entity_id=lu.id,
        )
        uow.states.save_event(event)

        # Compute active state digest
        digest_active = uow.states.compute_state_digest(state.id)
        assert isinstance(digest_active, str)
        assert len(digest_active) == 64

        # Create checkpoint
        checkpoint = uow.states.create_checkpoint(state.id, "cp1", CheckpointType.MANUAL)
        assert checkpoint.state_digest == digest_active

        # Compute snapshot state digest
        digest_snapshot = uow.states.compute_state_digest(checkpoint.snapshot_state_id)
        assert digest_snapshot == digest_active
        assert digest_snapshot == checkpoint.state_digest


def test_state_mutation_and_checkpoint_restoration(db: DatabaseManager):
    """Verifies that mutating active state changes digest, and restore restores original digest and entity UUIDs."""
    with db.unit_of_work() as uow:
        profile = SimulationProfile(profile_name="prof_restore", config_yaml="", config_hash="h1")
        uow.profiles.save(profile)
        state = SimulationState(profile_id=profile.id, state_name="active_state", master_seed=123)
        uow.states.save(state)

        aid = LoadingAid(state_id=state.id, code="EUR", aid_type=LoadingAidType.PALLET, tare_weight_kg=25.0, own_volume_m3=0.04)
        uow.inventory.save_loading_aid(aid)
        cub = LoadingUnitCubature(state_id=state.id, loading_aid_id=aid.id, name="EUR-STD", max_base_area_m2=0.96, max_height_m=1.8, max_total_volume_m3=1.7, max_load_volume_m3=1.66, max_weight_kg=1000.0)
        uow.inventory.save_cubature(cub)
        item = Item(state_id=state.id, item_number="SKU-001", name="Widget A", weight_kg_per_case=5.0)
        uow.inventory.save_item(item)
        pkv = PackagingVersion(state_id=state.id, item_id=item.id, version_code="V1", layers_per_pallet=5, cases_per_layer=10, case_length_m=0.3, case_width_m=0.2, case_height_m=0.2)
        uow.inventory.save_packaging_version(pkv)
        lu = LoadingUnit(state_id=state.id, lu_barcode="LU-000001", loading_aid_id=aid.id, cubature_id=cub.id)
        uow.inventory.save_loading_unit(lu)
        pio = PickingOrder(state_id=state.id, pio_number="PIO-000001", target_cubature_id=cub.id, status=OrderStatus.RELEASED, total_cases_required=10)
        uow.orders.save_picking_order(pio)

        orig_lu_id = lu.id
        orig_pio_id = pio.id
        orig_item_id = item.id
        orig_pkv_id = pkv.id

        checkpoint = uow.states.create_checkpoint(state.id, "cp_restore", CheckpointType.MANUAL)
        orig_digest = checkpoint.state_digest

        # Mutate active state
        state.sim_time = 75.0
        state.next_entity_seq = 10
        state.next_event_seq = 5
        pio.status = OrderStatus.COMPLETED
        uow.orders.save_picking_order(pio)

        new_item = Item(state_id=state.id, item_number="SKU-002", name="Widget B", weight_kg_per_case=12.0)
        uow.inventory.save_item(new_item)

        mutated_digest = uow.states.compute_state_digest(state.id)
        assert mutated_digest != orig_digest

        # Restore checkpoint into active
        restored_state = uow.states.restore_checkpoint_into_active(state.id, checkpoint.id)
        assert restored_state.sim_time == 0.0
        assert restored_state.status == SimulationRunStatus.PAUSED
        assert restored_state.next_entity_seq == 1
        assert restored_state.next_event_seq == 1

        restored_digest = uow.states.compute_state_digest(state.id)
        assert restored_digest == orig_digest

        # Assert exact entity UUIDs in active state match original
        restored_lus = uow.inventory.get_loading_units(state.id)
        assert len(restored_lus) == 1
        assert restored_lus[0].id == orig_lu_id
        assert restored_lus[0].lu_barcode == "LU-000001"

        restored_pios = uow.orders.get_picking_orders(state.id)
        assert len(restored_pios) == 1
        assert restored_pios[0].id == orig_pio_id
        assert restored_pios[0].status == OrderStatus.RELEASED

        restored_items = uow.inventory.get_items(state.id)
        assert len(restored_items) == 1
        assert restored_items[0].id == orig_item_id
        assert restored_items[0].item_number == "SKU-001"

        restored_pkvs = uow.inventory.get_packaging_versions(state.id)
        assert len(restored_pkvs) == 1
        assert restored_pkvs[0].id == orig_pkv_id


def test_genesis_reset(db: DatabaseManager):
    """Verifies that reset_to_genesis restores state to t=0.0 and prunes post-genesis checkpoints."""
    with db.unit_of_work() as uow:
        profile = SimulationProfile(profile_name="prof_genesis", config_yaml="", config_hash="h1")
        uow.profiles.save(profile)
        state = SimulationState(profile_id=profile.id, state_name="run_genesis", sim_time=0.0)
        uow.states.save(state)

        aid = LoadingAid(state_id=state.id, code="EUR", aid_type=LoadingAidType.PALLET, tare_weight_kg=25.0, own_volume_m3=0.04)
        uow.inventory.save_loading_aid(aid)

        genesis_ckpt = uow.states.create_checkpoint(state.id, "GENESIS", CheckpointType.GENESIS)
        assert state.genesis_checkpoint_id == genesis_ckpt.id
        genesis_digest = genesis_ckpt.state_digest

        # Advance state and add multiple auto/manual checkpoints
        state.sim_time = 50.0
        uow.states.save(state)
        uow.states.create_checkpoint(state.id, "auto_50", CheckpointType.AUTO)

        state.sim_time = 100.0
        uow.states.save(state)
        uow.states.create_checkpoint(state.id, "manual_100", CheckpointType.MANUAL)

        all_ckpts = uow.states.list_checkpoints(state.id)
        assert len(all_ckpts) == 3

        # Call reset_to_genesis
        reset_state = uow.states.reset_to_genesis(state.id)
        assert reset_state.sim_time == 0.0
        assert uow.states.compute_state_digest(state.id) == genesis_digest

        # Verify post-genesis checkpoints were pruned while GENESIS remains intact
        remaining_ckpts = uow.states.list_checkpoints(state.id)
        assert len(remaining_ckpts) == 1
        assert remaining_ckpts[0].id == genesis_ckpt.id
        assert remaining_ckpts[0].checkpoint_type == CheckpointType.GENESIS


def test_find_nearest_checkpoint_before(db: DatabaseManager):
    """Verifies query logic for nearest prior checkpoint before a given target sim_time."""
    with db.unit_of_work() as uow:
        profile = SimulationProfile(profile_name="prof_nearest", config_yaml="", config_hash="h1")
        uow.profiles.save(profile)
        state = SimulationState(profile_id=profile.id, state_name="run_nearest")
        uow.states.save(state)

        state.sim_time = 0.0
        cp0 = uow.states.create_checkpoint(state.id, "cp0", CheckpointType.GENESIS)

        state.sim_time = 30.0
        cp30 = uow.states.create_checkpoint(state.id, "cp30", CheckpointType.AUTO)

        state.sim_time = 60.0
        cp60 = uow.states.create_checkpoint(state.id, "cp60", CheckpointType.AUTO)

        # Nearest at 45.0 should be cp30
        res = uow.states.find_nearest_checkpoint_before(state.id, 45.0)
        assert res is not None
        assert res.id == cp30.id

        # Nearest at 60.0 should be cp60 (inclusive)
        res = uow.states.find_nearest_checkpoint_before(state.id, 60.0)
        assert res is not None
        assert res.id == cp60.id

        # Nearest at 100.0 should be cp60
        res = uow.states.find_nearest_checkpoint_before(state.id, 100.0)
        assert res is not None
        assert res.id == cp60.id

        # Nearest before 0.0 should be None
        res = uow.states.find_nearest_checkpoint_before(state.id, -1.0)
        assert res is None


def test_clone_state_isolation(db: DatabaseManager):
    """Verifies that clone_state_as_checkpoint creates an isolated clone whose mutation does not affect original."""
    with db.unit_of_work() as uow:
        profile = SimulationProfile(profile_name="prof_clone_iso", config_yaml="", config_hash="h1")
        uow.profiles.save(profile)
        s1 = SimulationState(profile_id=profile.id, state_name="s1", sim_time=10.0)
        uow.states.save(s1)

        aid = LoadingAid(state_id=s1.id, code="EUR", aid_type=LoadingAidType.PALLET, tare_weight_kg=25.0, own_volume_m3=0.04)
        uow.inventory.save_loading_aid(aid)

        s2 = uow.states.clone_state_as_checkpoint(s1.id, "s2_clone", is_checkpoint_snapshot=False)
        assert s2.id != s1.id
        assert s2.sim_time == 10.0

        # Advance s1
        s1.sim_time = 1000.0
        uow.states.save(s1)

        refetched_s2 = uow.states.get_by_id(s2.id)
        assert refetched_s2 is not None
        assert refetched_s2.sim_time == 10.0


def test_transport_order_lane_index_clone_restore_and_digest(db: DatabaseManager):
    """Verifies that lane_index on TransportOrder persists, clones, restores, and alters digest."""
    with db.unit_of_work() as uow:
        profile = SimulationProfile(profile_name="prof_lane", config_yaml="", config_hash="h1")
        uow.profiles.save(profile)
        state = SimulationState(profile_id=profile.id, state_name="state_lane")
        uow.states.save(state)

        tpo = TransportOrder(
            state_id=state.id,
            tpo_number="TPO-LANE-001",
            source_zone="PICKING_RESERVE",
            target_zone="PICKING-01",
            transit_duration_s=20.0,
            status=OrderStatus.IN_PROGRESS,
            lane_index=1,
        )
        uow.orders.save_transport_order(tpo)

        digest_lane_1 = uow.states.compute_state_digest(state.id)

        # Checkpoint clone preserves lane_index and digest
        cp = uow.states.create_checkpoint(state.id, "cp_lane", CheckpointType.AUTO)
        assert cp.state_digest == digest_lane_1

        # Check cloned snapshot state
        cloned_tpos = uow.orders.get_transport_orders(cp.snapshot_state_id)
        assert len(cloned_tpos) == 1
        assert cloned_tpos[0].lane_index == 1
        snapshot_digest = uow.states.compute_state_digest(cp.snapshot_state_id)
        assert snapshot_digest == digest_lane_1

        # Mutate lane_index in active state
        tpo.lane_index = 2
        uow.orders.save_transport_order(tpo)
        digest_lane_2 = uow.states.compute_state_digest(state.id)
        assert digest_lane_2 != digest_lane_1

        # Restore checkpoint and verify lane_index reverted to 1 and digest restored
        uow.states.restore_checkpoint_into_active(state.id, cp.id)
        restored_tpos = uow.orders.get_transport_orders(state.id)
        assert len(restored_tpos) == 1
        assert restored_tpos[0].lane_index == 1
        restored_digest = uow.states.compute_state_digest(state.id)
        assert restored_digest == digest_lane_1


def test_pio_config_and_cursor_clone_restore_and_digest(db: DatabaseManager):
    """Verifies pio_config_json and exact_wave_cursor persist, clone, restore, canonicalize, and alter digest."""
    pio_cfg_str = '{"auto_mode": "exact_queue", "order_arrival_interval_s": 45.0}'
    reformatted_cfg_str = '{\n  "order_arrival_interval_s": 45.0,\n  "auto_mode": "exact_queue"\n}'

    with db.unit_of_work() as uow:
        profile = SimulationProfile(profile_name="prof_pio_cfg", config_yaml="", config_hash="h_pio")
        uow.profiles.save(profile)
        state = SimulationState(
            profile_id=profile.id,
            state_name="state_pio_cfg",
            pio_config_json=pio_cfg_str,
            exact_wave_cursor=2,
        )
        uow.states.save(state)

        digest_before = uow.states.compute_state_digest(state.id)

        # MANUAL checkpoint snapshot preserves pio_config_json, exact_wave_cursor, and digest
        cp = uow.states.create_checkpoint(state.id, "cp_pio_cfg", CheckpointType.MANUAL)
        assert cp.state_digest == digest_before

        snapshot_state = uow.states.get_by_id(cp.snapshot_state_id)
        assert snapshot_state is not None
        assert snapshot_state.pio_config_json == pio_cfg_str
        assert snapshot_state.exact_wave_cursor == 2
        assert uow.states.compute_state_digest(snapshot_state.id) == digest_before

        # Equivalent JSON with different key ordering and whitespace produces identical digest
        reformatted_state = uow.states.clone_state_as_checkpoint(
            state.id,
            "state_pio_reformatted",
            is_checkpoint_snapshot=False,
        )
        reformatted_state.pio_config_json = reformatted_cfg_str
        uow.states.save(reformatted_state)
        assert uow.states.compute_state_digest(reformatted_state.id) == digest_before

        # Mutate exact_wave_cursor and assert digest changes
        state.exact_wave_cursor = 3
        uow.states.save(state)
        digest_cursor_mutated = uow.states.compute_state_digest(state.id)
        assert digest_cursor_mutated != digest_before

        # Mutate pio_config_json and assert digest changes again
        state.pio_config_json = '{"auto_mode": "statistical", "order_arrival_interval_s": 45.0}'
        uow.states.save(state)
        digest_cfg_mutated = uow.states.compute_state_digest(state.id)
        assert digest_cfg_mutated != digest_cursor_mutated
        assert digest_cfg_mutated != digest_before

        # Restore checkpoint and verify cursor, config, and digest all revert cleanly
        uow.states.restore_checkpoint_into_active(state.id, cp.id)
        restored_state = uow.states.get_by_id(state.id)
        assert restored_state is not None
        assert restored_state.exact_wave_cursor == 2
        assert restored_state.pio_config_json == pio_cfg_str
        assert uow.states.compute_state_digest(state.id) == digest_before


def test_sqlite_legacy_simulationstate_alter_table_migration(tmp_path):
    """Verifies DatabaseManager.create_db_and_tables idempotently migrates legacy simulationstate tables."""
    db_path = tmp_path / "legacy_simulationstate.db"
    profile_id = uuid.uuid4()
    state_id = uuid.uuid4()
    now_iso = datetime.now(timezone.utc).isoformat()

    conn = sqlite3.connect(db_path)
    try:
        cur = conn.cursor()
        cur.execute(
            """
            CREATE TABLE simulationprofile (
                id CHAR(32) PRIMARY KEY,
                profile_name VARCHAR NOT NULL UNIQUE,
                config_yaml VARCHAR NOT NULL,
                config_hash VARCHAR NOT NULL,
                created_at DATETIME NOT NULL,
                updated_at DATETIME NOT NULL
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE simulationstate (
                id CHAR(32) PRIMARY KEY,
                profile_id CHAR(32) NOT NULL REFERENCES simulationprofile(id),
                genesis_checkpoint_id CHAR(32),
                state_name VARCHAR NOT NULL,
                is_checkpoint_snapshot BOOLEAN NOT NULL,
                sim_time FLOAT NOT NULL,
                speed_multiplier FLOAT NOT NULL,
                status VARCHAR NOT NULL,
                hours_of_supply FLOAT NOT NULL,
                master_seed INTEGER NOT NULL,
                rng_state_json VARCHAR NOT NULL,
                next_entity_seq INTEGER NOT NULL,
                next_event_seq INTEGER NOT NULL,
                state_digest VARCHAR NOT NULL,
                created_at DATETIME NOT NULL,
                updated_at DATETIME NOT NULL
            )
            """
        )
        cur.execute(
            "INSERT INTO simulationprofile (id, profile_name, config_yaml, config_hash, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (profile_id.hex, "legacy_prof", "", "legacy_hash", now_iso, now_iso),
        )
        cur.execute(
            "INSERT INTO simulationstate ("
            "id, profile_id, genesis_checkpoint_id, state_name, is_checkpoint_snapshot, "
            "sim_time, speed_multiplier, status, hours_of_supply, master_seed, rng_state_json, "
            "next_entity_seq, next_event_seq, state_digest, created_at, updated_at"
            ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                state_id.hex,
                profile_id.hex,
                None,
                "legacy_active",
                0,
                12.5,
                1.0,
                SimulationRunStatus.INITIALIZED.value,
                4.0,
                42,
                "{}",
                1,
                1,
                "",
                now_iso,
                now_iso,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    manager = DatabaseManager(f"sqlite:///{db_path}")
    manager.create_db_and_tables()
    manager.create_db_and_tables()

    with manager.engine.connect() as sa_conn:
        cols = [row[1] for row in sa_conn.exec_driver_sql("PRAGMA table_info(simulationstate)").fetchall()]
    assert "pio_config_json" in cols
    assert "exact_wave_cursor" in cols

    with manager.unit_of_work() as uow:
        migrated_state = uow.states.get_by_id(state_id)
        assert migrated_state is not None
        assert migrated_state.pio_config_json == "{}"
        assert migrated_state.exact_wave_cursor == 0
        assert migrated_state.sim_time == 12.5
