"""Tests for historical replay persistence models, database schema, and determinism invariance."""

from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import inspect, select

from warehouse_sim.src.database import DatabaseManager
from warehouse_sim.src.models import (
    CorridorId,
    LoadingAid,
    LoadingAidType,
    LoadingUnit,
    LoadingUnitCubature,
    LUStateType,
    MovementLog,
    SimulationProfile,
    SimulationState,
    StorageAreaType,
    TelemetrySample,
)


def test_replay_models_schema_and_indexes():
    """Verify MovementLog and TelemetrySample tables and composite indexes exist in SQLite database."""
    db = DatabaseManager("sqlite:///:memory:")
    db.create_db_and_tables()

    inspector = inspect(db.engine)
    tables = inspector.get_table_names()
    assert "movementlog" in tables
    assert "telemetrysample" in tables

    # Verify movementlog composite indexes
    movement_indexes = {idx["name"]: idx for idx in inspector.get_indexes("movementlog")}
    assert "ix_movement_state_time" in movement_indexes
    assert movement_indexes["ix_movement_state_time"]["column_names"] == [
        "state_id",
        "enter_sim_time",
        "exit_sim_time",
    ]
    assert "ix_movement_lu" in movement_indexes
    assert movement_indexes["ix_movement_lu"]["column_names"] == ["state_id", "lu_id"]

    # Verify telemetrysample unique constraint and/or index
    telemetry_unique = [c["name"] for c in inspector.get_unique_constraints("telemetrysample")]
    telemetry_indexes = {idx["name"]: idx for idx in inspector.get_indexes("telemetrysample")}

    assert "uq_telemetry_state_sim_time" in telemetry_unique or "uq_telemetry_state_sim_time" in telemetry_indexes
    assert "ix_telemetry_state_time" in telemetry_indexes
    assert telemetry_indexes["ix_telemetry_state_time"]["column_names"] == ["state_id", "sim_time"]


def test_movement_log_lifecycle_and_unconstrained_fk(tmp_path: Path):
    """Create LoadingUnit, insert MovementLog pointing to its lu_id, then delete LoadingUnit.

    Verify MovementLog row still exists without FK violation, proving no FK constraint on lu_id.
    """
    db_file = tmp_path / "lifecycle_test.db"
    db = DatabaseManager(f"sqlite:///{db_file}")
    db.create_db_and_tables()

    with db.unit_of_work() as uow:
        profile = SimulationProfile(
            profile_name="test_prof",
            config_yaml="{}",
            config_hash="hash1",
        )
        uow.profiles.save(profile)

        state = SimulationState(
            profile_id=profile.id,
            state_name="test_state",
        )
        uow.states.save(state)

        aid = LoadingAid(
            state_id=state.id,
            code="PAL-TEST",
            aid_type=LoadingAidType.PALLET,
            tare_weight_kg=20.0,
            own_volume_m3=0.04,
        )
        uow.inventory.save_loading_aid(aid)

        cub = LoadingUnitCubature(
            state_id=state.id,
            loading_aid_id=aid.id,
            name="CUB-TEST",
            max_base_area_m2=1.0,
            max_height_m=1.5,
            max_total_volume_m3=1.5,
            max_load_volume_m3=1.4,
            max_weight_kg=1000.0,
        )
        uow.inventory.save_cubature(cub)

        lu = LoadingUnit(
            state_id=state.id,
            loading_aid_id=aid.id,
            cubature_id=cub.id,
            lu_barcode="LU-001",
            current_area_type=StorageAreaType.HIGH_BAY_RESERVE,
        )
        uow.inventory.save_loading_unit(lu)

        movement = MovementLog(
            profile_id=profile.id,
            state_id=state.id,
            lu_id=lu.id,
            lu_barcode=lu.lu_barcode,
            loading_aid_type=LoadingAidType.PALLET,
            item_number="ITEM-001",
            pkv_code="PKV-001",
            quantity_cases=10,
            quantity_layers=2.0,
            is_full_pallet=True,
            is_homogeneous=True,
            is_robot_compatible=True,
            state_type=LUStateType.IN_STORAGE,
            location_or_source="HIGH_BAY_RESERVE",
            target_location="REPACKING_STATION_1",
            corridor_id=CorridorId.CORRIDOR_A_FORWARD,
            enter_sim_time=0.0,
            exit_sim_time=60.0,
        )
        uow.replay.add_movement_log(movement)

    # In another transaction, delete the LoadingUnit; verify no FK error
    with db.unit_of_work() as uow:
        lu_in_db = uow.session.get(LoadingUnit, lu.id)
        assert lu_in_db is not None
        uow.session.delete(lu_in_db)

    # Verify LoadingUnit is deleted, but MovementLog still exists
    with db.unit_of_work() as uow:
        assert uow.session.get(LoadingUnit, lu.id) is None
        logs = uow.replay.get_movement_logs(state.id, lu_id=lu.id)
        assert len(logs) == 1
        assert logs[0].lu_barcode == "LU-001"
        assert logs[0].state_type == LUStateType.IN_STORAGE


def test_cascade_delete_with_state(tmp_path: Path):
    """Delete parent SimulationState; verify associated MovementLog and TelemetrySample are CASCADE deleted."""
    db_file = tmp_path / "cascade_state_test.db"
    db = DatabaseManager(f"sqlite:///{db_file}")
    db.create_db_and_tables()

    with db.unit_of_work() as uow:
        profile = SimulationProfile(
            profile_name="prof_cascade",
            config_yaml="{}",
            config_hash="hash2",
        )
        uow.profiles.save(profile)

        state = SimulationState(
            profile_id=profile.id,
            state_name="state_to_cascade",
        )
        uow.states.save(state)

        movement = MovementLog(
            profile_id=profile.id,
            state_id=state.id,
            lu_id=uuid4(),
            lu_barcode="LU-CASC",
            loading_aid_type=LoadingAidType.TRAY,
            item_number="ITEM-CASC",
            pkv_code="PKV-CASC",
            quantity_cases=1,
            quantity_layers=1.0,
            is_full_pallet=False,
            is_homogeneous=True,
            is_robot_compatible=False,
            state_type=LUStateType.AT_STATION,
            location_or_source="REPACKING_1",
            enter_sim_time=10.0,
        )
        uow.replay.add_movement_log(movement)

        telemetry = TelemetrySample(
            profile_id=profile.id,
            state_id=state.id,
            sim_time=10.0,
            high_bay_pallets=50,
            scp_reserve_trays=20,
            scp_reserve_max_trays=100,
            scp_reserve_utilization_pct=20.0,
            hours_of_supply=4.5,
            shipping_buffer_pallets=5,
            corridor_a_fwd_lus_per_min=1.2,
            corridor_a_ret_lus_per_min=0.8,
            corridor_b_lus_per_min=2.0,
            corridor_c_lus_per_min=1.5,
            corridor_d_lus_per_min=0.5,
        )
        uow.replay.add_telemetry_sample(telemetry)

    # Verify rows exist
    with db.unit_of_work() as uow:
        assert len(uow.replay.get_movement_logs(state.id)) == 1
        assert len(uow.replay.get_telemetry_samples(state.id)) == 1

    # Delete SimulationState directly
    with db.unit_of_work() as uow:
        state_to_del = uow.states.get_by_id(state.id)
        assert state_to_del is not None
        uow.states.delete(state_to_del)

    # Verify cascade deletion removed MovementLog and TelemetrySample rows
    with db.unit_of_work() as uow:
        assert len(uow.replay.get_movement_logs(state.id)) == 0
        assert len(uow.replay.get_telemetry_samples(state.id)) == 0


def test_compute_state_digest_invariance(tmp_path: Path):
    """Verify that inserting MovementLog and TelemetrySample rows into SimulationState does NOT change compute_state_digest()."""
    db_file = tmp_path / "digest_invariance.db"
    db = DatabaseManager(f"sqlite:///{db_file}")
    db.create_db_and_tables()

    with db.unit_of_work() as uow:
        profile = SimulationProfile(
            profile_name="prof_digest",
            config_yaml="{}",
            config_hash="hash3",
        )
        uow.profiles.save(profile)

        state = SimulationState(
            profile_id=profile.id,
            state_name="state_digest_test",
        )
        uow.states.save(state)

        aid = LoadingAid(
            state_id=state.id,
            code="PAL-DIG",
            aid_type=LoadingAidType.PALLET,
            tare_weight_kg=25.0,
            own_volume_m3=0.04,
        )
        uow.inventory.save_loading_aid(aid)

        # Baseline digest before any replay records
        digest_before = uow.states.compute_state_digest(state.id)

        # Insert historical MovementLog and TelemetrySample rows
        movement = MovementLog(
            profile_id=profile.id,
            state_id=state.id,
            lu_id=uuid4(),
            lu_barcode="LU-HIST-1",
            loading_aid_type=LoadingAidType.PALLET,
            item_number="ITEM-HIST",
            pkv_code="PKV-HIST",
            quantity_cases=5,
            quantity_layers=1.0,
            is_full_pallet=False,
            is_homogeneous=True,
            is_robot_compatible=True,
            state_type=LUStateType.IN_TRANSIT,
            location_or_source="CORRIDOR_A_FORWARD",
            corridor_id=CorridorId.CORRIDOR_A_FORWARD,
            enter_sim_time=25.0,
            exit_sim_time=45.0,
        )
        uow.replay.add_movement_log(movement)

        telemetry = TelemetrySample(
            profile_id=profile.id,
            state_id=state.id,
            sim_time=25.0,
            high_bay_pallets=40,
            scp_reserve_trays=15,
            scp_reserve_max_trays=100,
            scp_reserve_utilization_pct=15.0,
            hours_of_supply=3.2,
            shipping_buffer_pallets=2,
            corridor_a_fwd_lus_per_min=0.5,
            corridor_a_ret_lus_per_min=0.5,
            corridor_b_lus_per_min=1.0,
            corridor_c_lus_per_min=1.0,
            corridor_d_lus_per_min=0.2,
        )
        uow.replay.add_telemetry_sample(telemetry)

        # Re-compute digest
        digest_after = uow.states.compute_state_digest(state.id)

        assert digest_before == digest_after, (
            "compute_state_digest must remain strictly invariant to MovementLog and TelemetrySample"
        )


def test_movement_log_lane_index(tmp_path: Path):
    """Verify lane_index can be persisted and retrieved on MovementLog."""
    db_file = tmp_path / "lane_test.db"
    db = DatabaseManager(f"sqlite:///{db_file}")
    db.create_db_and_tables()

    with db.unit_of_work() as uow:
        profile = SimulationProfile(
            profile_name="test_prof",
            config_yaml="{}",
            config_hash="hash1",
        )
        uow.profiles.save(profile)

        state = SimulationState(
            profile_id=profile.id,
            state_name="test_state",
        )
        uow.states.save(state)

        movement = MovementLog(
            profile_id=profile.id,
            state_id=state.id,
            lu_id=uuid4(),
            lu_barcode="LU-LANE-1",
            loading_aid_type=LoadingAidType.TRAY,
            item_number="ITEM-1",
            pkv_code="PKV-1",
            quantity_cases=1,
            quantity_layers=0.1,
            is_full_pallet=False,
            is_homogeneous=True,
            is_robot_compatible=True,
            state_type=LUStateType.IN_TRANSIT,
            location_or_source="CORRIDOR_B",
            corridor_id=CorridorId.CORRIDOR_B,
            enter_sim_time=10.0,
            exit_sim_time=20.0,
            lane_index=2,
        )
        uow.replay.add_movement_log(movement)

    with db.unit_of_work() as uow:
        logs = uow.replay.get_movement_logs(state.id, start_time=15.0, end_time=15.0)
        assert len(logs) == 1
        assert logs[0].lane_index == 2


def test_database_migration_lane_index(tmp_path: Path):
    """Verify create_db_and_tables auto-migrates existing SQLite tables missing lane_index."""
    import sqlite3
    db_file = tmp_path / "legacy.db"
    # Create legacy tables manually without lane_index
    conn = sqlite3.connect(db_file)
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE transportorder (
            id TEXT PRIMARY KEY,
            state_id TEXT,
            tpo_number TEXT,
            lu_id TEXT,
            related_rpo_id TEXT,
            related_pio_id TEXT,
            source_zone TEXT,
            target_zone TEXT,
            priority INTEGER,
            transit_duration_s REAL,
            status TEXT,
            release_time REAL,
            start_time REAL,
            arrival_time REAL
        )
    """)
    cur.execute("""
        CREATE TABLE movementlog (
            id TEXT PRIMARY KEY,
            profile_id TEXT,
            state_id TEXT,
            lu_id TEXT,
            lu_barcode TEXT,
            loading_aid_type TEXT,
            item_id TEXT,
            item_number TEXT,
            pkv_code TEXT,
            quantity_cases INTEGER,
            quantity_layers REAL,
            is_full_pallet INTEGER,
            is_homogeneous INTEGER,
            is_robot_compatible INTEGER,
            state_type TEXT,
            location_or_source TEXT,
            target_location TEXT,
            corridor_id TEXT,
            enter_sim_time REAL,
            exit_sim_time REAL,
            order_id TEXT,
            order_number TEXT
        )
    """)
    conn.commit()
    conn.close()

    # Now run DatabaseManager.create_db_and_tables on this file
    db = DatabaseManager(f"sqlite:///{db_file}")
    db.create_db_and_tables()

    inspector = inspect(db.engine)
    tpo_cols = {col["name"] for col in inspector.get_columns("transportorder")}
    mov_cols = {col["name"] for col in inspector.get_columns("movementlog")}
    assert "lane_index" in tpo_cols
    assert "lane_index" in mov_cols
