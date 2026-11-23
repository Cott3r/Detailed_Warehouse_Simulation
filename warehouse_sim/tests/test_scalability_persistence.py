"""Scalability & determinism tests for 10,000-SKU persistence, indexing, and checkpointing."""

from __future__ import annotations

import json
import sqlite3
import time
from uuid import UUID, uuid5

import pytest
from sqlalchemy import func, text
from sqlmodel import select

from warehouse_sim.src.config_schema import load_warehouse_config
from warehouse_sim.src.database import DatabaseManager
from warehouse_sim.src.models import (
    CheckpointType,
    Item,
    LoadingUnit,
    LUStateType,
    MovementLog,
    OrderStatus,
    PackagingVersion,
    PickingOrder,
    RepackingOrder,
    SimulationEventRecord,
    SimulationProfile,
    SimulationState,
    StorageAreaType,
    TransportOrder,
)
from warehouse_sim.src.simulation.bootstrap import StateBootstrapper

EXPECTED_COMPOSITE_INDEXES: dict[str, set[str]] = {
    "packagingversion": {"ix_pkv_state_item"},
    "loadingunit": {"ix_lu_state_area", "ix_lu_state_order"},
    "loadingunititem": {"ix_lui_state_item"},
    "repackingorder": {"ix_rpo_state_status"},
    "pickingorder": {"ix_pio_state_status"},
    "transportorder": {"ix_tpo_state_status"},
    "movementlog": {"ix_movement_state_corridor_time", "ix_movement_state_type_loc"},
}


def _get_table_indexes(db: DatabaseManager, table_name: str) -> set[str]:
    with db.engine.connect() as conn:
        rows = conn.execute(text(f"PRAGMA index_list({table_name})")).fetchall()
        return {str(row[1]) for row in rows}


def test_composite_indexes_created_and_migrated_on_existing_db(tmp_path):
    """Verify composite SQLite indexes exist on fresh DBs and auto-migrate onto legacy DBs."""
    fresh_db = DatabaseManager(f"sqlite:///{tmp_path / 'fresh.db'}")
    fresh_db.create_db_and_tables()

    for table_name, expected_names in EXPECTED_COMPOSITE_INDEXES.items():
        actual_names = _get_table_indexes(fresh_db, table_name)
        assert expected_names.issubset(actual_names), (
            f"Missing composite indexes on {table_name}: {expected_names - actual_names}"
        )

    # Create a legacy SQLite schema without any composite indexes, then run create_db_and_tables()
    legacy_path = tmp_path / "legacy_missing_indexes.db"
    conn = sqlite3.connect(legacy_path)
    try:
        cur = conn.cursor()
        cur.execute("CREATE TABLE packagingversion (id CHAR(32) PRIMARY KEY, state_id CHAR(32), item_id CHAR(32))")
        cur.execute(
            "CREATE TABLE loadingunit (id CHAR(32) PRIMARY KEY, state_id CHAR(32), "
            "current_area_type VARCHAR, allocated_to_order_id CHAR(32))"
        )
        cur.execute("CREATE TABLE loadingunititem (id CHAR(32) PRIMARY KEY, state_id CHAR(32), item_id CHAR(32))")
        cur.execute("CREATE TABLE repackingorder (id CHAR(32) PRIMARY KEY, state_id CHAR(32), status VARCHAR)")
        cur.execute("CREATE TABLE pickingorder (id CHAR(32) PRIMARY KEY, state_id CHAR(32), status VARCHAR)")
        cur.execute(
            "CREATE TABLE transportorder (id CHAR(32) PRIMARY KEY, state_id CHAR(32), status VARCHAR, lane_index INTEGER)"
        )
        cur.execute(
            "CREATE TABLE movementlog (id CHAR(32) PRIMARY KEY, state_id CHAR(32), corridor_id VARCHAR, "
            "enter_sim_time FLOAT, exit_sim_time FLOAT, state_type VARCHAR, location_or_source VARCHAR, lane_index INTEGER)"
        )
        conn.commit()
    finally:
        conn.close()

    migrated_db = DatabaseManager(f"sqlite:///{legacy_path}")
    migrated_db.create_db_and_tables()
    # Second call must remain idempotent
    migrated_db.create_db_and_tables()

    for table_name, expected_names in EXPECTED_COMPOSITE_INDEXES.items():
        actual_names = _get_table_indexes(migrated_db, table_name)
        assert expected_names.issubset(actual_names), (
            f"Legacy migration missed indexes on {table_name}: {expected_names - actual_names}"
        )


def test_order_repository_statuses_filtering(tmp_path):
    """Verify OrderRepository supports single status, statuses sequence, and empty sequence filtering."""
    db = DatabaseManager(f"sqlite:///{tmp_path / 'orders.db'}")
    db.create_db_and_tables()

    with db.unit_of_work() as uow:
        profile = SimulationProfile(profile_name="p_orders", config_yaml="", config_hash="h_orders")
        uow.profiles.save(profile)
        state = SimulationState(profile_id=profile.id, state_name="s_orders")
        uow.states.save(state)
        uow.session.flush()

        aid_id = UUID("22222222-2222-2222-2222-222222222222")
        cub_id = UUID("33333333-3333-3333-3333-333333333333")
        item_id = UUID("44444444-4444-4444-4444-444444444444")
        pkv_id = UUID("55555555-5555-5555-5555-555555555555")

        # Seed Item & PKV for RepackingOrder FK
        from warehouse_sim.src.models import LoadingAid, LoadingAidType, LoadingUnitCubature

        aid = LoadingAid(id=aid_id, state_id=state.id, code="PAL", aid_type=LoadingAidType.PALLET, tare_weight_kg=20.0, own_volume_m3=0.1)
        cub = LoadingUnitCubature(
            id=cub_id, state_id=state.id, loading_aid_id=aid.id, name="CUB",
            max_base_area_m2=1.0, max_height_m=2.0, max_total_volume_m3=2.0, max_load_volume_m3=1.8, max_weight_kg=1000.0,
        )
        item = Item(id=item_id, state_id=state.id, item_number="SKU-1", name="Item 1", weight_kg_per_case=1.0)
        pkv = PackagingVersion(
            id=pkv_id, state_id=state.id, item_id=item.id, version_code="V1",
            layers_per_pallet=5, cases_per_layer=10, case_length_m=0.3, case_width_m=0.2, case_height_m=0.2,
        )
        uow.inventory.save_loading_aid(aid)
        uow.inventory.save_cubature(cub)
        uow.inventory.save_item(item)
        uow.inventory.save_packaging_version(pkv)

        for idx, st in enumerate([OrderStatus.PLANNED, OrderStatus.IN_PROGRESS, OrderStatus.COMPLETED]):
            uow.orders.save_repacking_order(
                RepackingOrder(
                    state_id=state.id, rpo_number=f"RPO-{idx}", item_id=item.id, pkv_id=pkv.id,
                    target_loading_aid_id=aid.id, target_cubature_id=cub.id, layers_to_repack=1, status=st,
                )
            )
            uow.orders.save_picking_order(
                PickingOrder(
                    state_id=state.id, pio_number=f"PIO-{idx}", target_cubature_id=cub.id, status=st,
                )
            )
            uow.orders.save_transport_order(
                TransportOrder(
                    state_id=state.id, tpo_number=f"TPO-{idx}", source_zone="A", target_zone="B",
                    transit_duration_s=5.0, status=st,
                )
            )

        assert uow.orders.get_repacking_orders(state.id, statuses=[]) == []
        assert uow.orders.get_picking_orders(state.id, statuses=[]) == []
        assert uow.orders.get_transport_orders(state.id, statuses=[]) == []

        active_statuses = (OrderStatus.PLANNED, OrderStatus.IN_PROGRESS)
        assert {o.status for o in uow.orders.get_repacking_orders(state.id, statuses=active_statuses)} == set(active_statuses)
        assert {o.status for o in uow.orders.get_picking_orders(state.id, statuses=active_statuses)} == set(active_statuses)
        assert {o.status for o in uow.orders.get_transport_orders(state.id, statuses=active_statuses)} == set(active_statuses)
        assert len(uow.orders.get_picking_orders(state.id, status=OrderStatus.COMPLETED)) == 1


def test_default_warehouse_bulk_seeding_determinism_and_movement_logs(tmp_path):
    """Verify bulk seeding produces bit-for-bit identical digest, RNG, UUIDs, and MovementLogs."""
    config = load_warehouse_config("warehouse_sim/config/default_warehouse.yaml")
    fixed_state_id = UUID("11111111-1111-1111-1111-111111111111")
    db = DatabaseManager(f"sqlite:///{tmp_path / 'default_bulk.db'}")
    db.create_db_and_tables()

    with db.unit_of_work() as uow:
        state = StateBootstrapper.initialize_state_from_config(
            uow=uow,
            profile_name="default_warehouse",
            state_name="bulk_parity",
            config=config,
            master_seed=42,
            state_id=fixed_state_id,
        )

        # Exact golden parity with pre-optimization ORM seeding
        assert state.state_digest == "42c237dc60291576b7a6d774cc16cef2f0d02f03194479ae46dba1e8b1e20b74"
        assert state.next_entity_seq == 599
        assert state.next_event_seq == 3
        rng_state = json.loads(state.rng_state_json)
        assert rng_state["bit_generator"] == "PCG64"

        items = uow.inventory.get_items(state.id)
        assert len(items) == 8
        pkvs_by_id = {pkv.id: pkv for pkv in uow.inventory.get_packaging_versions(state.id)}
        items_by_num = {it.item_number: it for it in items}
        for it in items:
            assert it.default_pkv_id is not None
            assert pkvs_by_id[it.default_pkv_id].item_id == it.id

        # First seeded item/LU must match deterministic uuid5(state_id, f"{prefix}:{seq}")
        sorted_cfg_items = sorted(config.items, key=lambda x: x.item_number)
        first_item = items_by_num[sorted_cfg_items[0].item_number]
        # Steps e-h allocate 3 areas + 2 aids + 2 cubatures + 5 stations = seq 1..12 -> first ITM is seq 13
        assert first_item.id == uuid5(fixed_state_id, "ITM:13")

        lus = uow.inventory.get_loading_units(state.id)
        assert len(lus) == 285
        lus_by_id = {lu.id: lu for lu in lus}

        mls = uow.replay.get_movement_logs(state.id)
        assert len(mls) == 285
        hb_mls = [m for m in mls if m.location_or_source == StorageAreaType.HIGH_BAY_RESERVE.value]
        pr_mls = [m for m in mls if m.location_or_source == StorageAreaType.PICKING_RESERVE.value]
        assert len(hb_mls) == 140
        assert len(pr_mls) == 145
        assert all(m.is_full_pallet is True for m in hb_mls)
        assert all(m.is_full_pallet is False and m.quantity_cases == 1 for m in pr_mls)
        assert all(
            m.state_type == LUStateType.IN_STORAGE
            and m.enter_sim_time == 0.0
            and m.exit_sim_time is None
            and m.lu_id in lus_by_id
            and m.lu_barcode == lus_by_id[m.lu_id].lu_barcode
            for m in mls
        )


def test_10000_sku_bootstrap_checkpoint_restore_and_branch_parity(tmp_path):
    """Verify 10,000-SKU bootstrap (<15s), GENESIS/MANUAL checkpoints, restore, and isolated branching."""
    config = load_warehouse_config("warehouse_sim/config/warehouse_10000_skus.yaml")
    db = DatabaseManager(f"sqlite:///{tmp_path / 'scale_10000.db'}")
    db.create_db_and_tables()

    t0 = time.perf_counter()
    with db.unit_of_work() as uow:
        state = StateBootstrapper.initialize_state_from_config(
            uow=uow,
            profile_name="warehouse_10000_skus",
            state_name="active_10k",
            config=config,
            master_seed=42,
        )
        bootstrap_elapsed = time.perf_counter() - t0
        assert bootstrap_elapsed < 15.0, f"10,000-SKU bootstrap took {bootstrap_elapsed:.2f}s (>= 15s)"

        item_count = uow.session.exec(
            select(func.count()).select_from(Item).where(Item.state_id == state.id)
        ).one()
        pkv_count = uow.session.exec(
            select(func.count()).select_from(PackagingVersion).where(PackagingVersion.state_id == state.id)
        ).one()
        hb_count = uow.session.exec(
            select(func.count())
            .select_from(LoadingUnit)
            .where(
                LoadingUnit.state_id == state.id,
                LoadingUnit.current_area_type == StorageAreaType.HIGH_BAY_RESERVE,
            )
        ).one()
        pr_count = uow.session.exec(
            select(func.count())
            .select_from(LoadingUnit)
            .where(
                LoadingUnit.state_id == state.id,
                LoadingUnit.current_area_type == StorageAreaType.PICKING_RESERVE,
            )
        ).one()
        ml_count = uow.session.exec(
            select(func.count()).select_from(MovementLog).where(MovementLog.state_id == state.id)
        ).one()
        missing_default_pkv = uow.session.exec(
            select(func.count())
            .select_from(Item)
            .where(Item.state_id == state.id, Item.default_pkv_id.is_(None))
        ).one()

        assert item_count == 10_000
        assert pkv_count == 10_000
        assert missing_default_pkv == 0
        assert hb_count == 29_510
        assert 0 < pr_count <= 2_500
        assert ml_count == hb_count + pr_count

        hb_area = uow.inventory.get_storage_area_by_type(state.id, StorageAreaType.HIGH_BAY_RESERVE)
        pr_area = uow.inventory.get_storage_area_by_type(state.id, StorageAreaType.PICKING_RESERVE)
        assert hb_area is not None and hb_area.current_units_count == 29_510
        assert pr_area is not None and pr_area.current_units_count == pr_count

        assert state.genesis_checkpoint_id is not None
        genesis_ckpt = uow.states.get_checkpoint(state.genesis_checkpoint_id)
        assert genesis_ckpt is not None
        assert genesis_ckpt.checkpoint_type == CheckpointType.GENESIS
        assert genesis_ckpt.state_digest == state.state_digest
        assert uow.states.compute_state_digest(state.id) == genesis_ckpt.state_digest

        # Mutate state and create a MANUAL checkpoint
        state.sim_time = 15.0
        state.exact_wave_cursor = 1
        uow.states.save(state)
        uow.session.flush()

        mutated_digest = uow.states.compute_state_digest(state.id)
        assert mutated_digest != genesis_ckpt.state_digest

        manual_ckpt = uow.states.create_checkpoint(state.id, "manual_t15", CheckpointType.MANUAL)
        assert manual_ckpt.state_digest == mutated_digest
        id_map_event = uow.session.exec(
            select(SimulationEventRecord).where(
                SimulationEventRecord.state_id == manual_ckpt.snapshot_state_id,
                SimulationEventRecord.event_type == "_CHECKPOINT_ID_MAP",
            )
        ).first()
        assert id_map_event is not None
        assert len(json.loads(id_map_event.payload_json)) >= 10_000 + 29_510

        # Mutate further, then restore manual checkpoint into active state
        state.sim_time = 45.0
        state.exact_wave_cursor = 3
        uow.states.save(state)
        uow.session.flush()
        assert uow.states.compute_state_digest(state.id) != manual_ckpt.state_digest

        restored_state = uow.states.restore_checkpoint_into_active(state.id, manual_ckpt.id)
        assert restored_state.sim_time == 15.0
        assert restored_state.exact_wave_cursor == 1
        assert uow.states.compute_state_digest(state.id) == manual_ckpt.state_digest

        restored_item_count = uow.session.exec(
            select(func.count()).select_from(Item).where(Item.state_id == state.id)
        ).one()
        assert restored_item_count == 10_000

        # Branch from manual checkpoint and verify exact digest, lineage, history, and isolation
        branch = uow.states.branch_from_checkpoint(manual_ckpt.id, "branch_10k")
        assert branch.id != state.id
        assert branch.parent_state_id == state.id
        assert branch.parent_checkpoint_id == manual_ckpt.id
        assert branch.genesis_checkpoint_id is not None
        assert uow.states.compute_state_digest(branch.id) == manual_ckpt.state_digest

        branch_item_count = uow.session.exec(
            select(func.count()).select_from(Item).where(Item.state_id == branch.id)
        ).one()
        branch_ml_count = uow.session.exec(
            select(func.count()).select_from(MovementLog).where(MovementLog.state_id == branch.id)
        ).one()
        branch_ckpts = uow.states.list_checkpoints(branch.id)
        assert branch_item_count == 10_000
        assert branch_ml_count == ml_count
        assert [c.checkpoint_name for c in branch_ckpts] == ["GENESIS", "manual_t15"]

        # Mutate branch and verify parent active state remains completely isolated
        branch.exact_wave_cursor = 9
        uow.states.save(branch)
        uow.session.flush()
        assert uow.states.compute_state_digest(branch.id) != manual_ckpt.state_digest
        assert uow.states.compute_state_digest(state.id) == manual_ckpt.state_digest
