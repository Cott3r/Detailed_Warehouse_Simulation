"""Tests for v7.0 lineage fields, SQLite auto-migrations, and extended statistics persistence."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from uuid import uuid4

from warehouse_sim.src.config_schema import load_warehouse_config
from warehouse_sim.src.database import DatabaseManager
from warehouse_sim.src.models import (
    CheckpointType,
    Item,
    LoadingAid,
    LoadingAidType,
    LoadingUnit,
    LoadingUnitCubature,
    LoadingUnitItem,
    LUStateType,
    MovementLog,
    OperatorType,
    OrderStatus,
    PackagingVersion,
    RepackingStation,
    SimulationCheckpoint,
    SimulationProfile,
    SimulationRunStatus,
    SimulationState,
    StationType,
    StorageArea,
    StorageAreaType,
    TelemetrySample,
    TransportOrder,
)
from warehouse_sim.src.simulation.bootstrap import initialize_state_from_config
from warehouse_sim.src.simulation.engine import SCPEngine
from warehouse_sim.src.simulation.recorder import MovementRecorder


def test_legacy_sqlite_migration_adds_lineage_and_telemetry_columns(tmp_path):
    """Verifies DatabaseManager.create_db_and_tables idempotently upgrades legacy SQLite tables."""
    db_path = tmp_path / "legacy_v7_migration.db"
    profile_id = uuid4()
    active_state_id = uuid4()
    snap_state_id = uuid4()
    checkpoint_id = uuid4()
    sample_id = uuid4()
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
            """
            CREATE TABLE simulationcheckpoint (
                id CHAR(32) PRIMARY KEY,
                active_state_id CHAR(32) NOT NULL REFERENCES simulationstate(id) ON DELETE CASCADE,
                snapshot_state_id CHAR(32) NOT NULL REFERENCES simulationstate(id) ON DELETE CASCADE,
                checkpoint_name VARCHAR NOT NULL,
                checkpoint_type VARCHAR NOT NULL,
                sim_time FLOAT NOT NULL,
                event_seq_at_snapshot INTEGER NOT NULL,
                state_digest VARCHAR NOT NULL,
                created_at DATETIME NOT NULL
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE telemetrysample (
                id CHAR(32) PRIMARY KEY,
                profile_id CHAR(32) NOT NULL REFERENCES simulationprofile(id) ON DELETE CASCADE,
                state_id CHAR(32) NOT NULL REFERENCES simulationstate(id) ON DELETE CASCADE,
                sim_time FLOAT NOT NULL,
                high_bay_pallets INTEGER NOT NULL,
                scp_reserve_trays INTEGER NOT NULL,
                scp_reserve_max_trays INTEGER NOT NULL,
                scp_reserve_utilization_pct FLOAT NOT NULL,
                hours_of_supply FLOAT NOT NULL,
                shipping_buffer_pallets INTEGER NOT NULL,
                corridor_a_fwd_lus_per_min FLOAT NOT NULL,
                corridor_a_ret_lus_per_min FLOAT NOT NULL,
                corridor_b_lus_per_min FLOAT NOT NULL,
                corridor_c_lus_per_min FLOAT NOT NULL,
                corridor_d_lus_per_min FLOAT NOT NULL
            )
            """
        )

        cur.execute(
            "INSERT INTO simulationprofile (id, profile_name, config_yaml, config_hash, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (profile_id.hex, "legacy_profile", "{}", "legacy_hash", now_iso, now_iso),
        )
        for st_id, st_name, is_snap in (
            (active_state_id.hex, "legacy_active", 0),
            (snap_state_id.hex, "legacy_snap", 1),
        ):
            cur.execute(
                "INSERT INTO simulationstate ("
                "id, profile_id, genesis_checkpoint_id, state_name, is_checkpoint_snapshot, "
                "sim_time, speed_multiplier, status, hours_of_supply, master_seed, rng_state_json, "
                "next_entity_seq, next_event_seq, state_digest, created_at, updated_at"
                ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    st_id,
                    profile_id.hex,
                    None,
                    st_name,
                    is_snap,
                    15.0,
                    1.0,
                    SimulationRunStatus.PAUSED.value,
                    2.5,
                    42,
                    "{}",
                    1,
                    1,
                    "digest_legacy",
                    now_iso,
                    now_iso,
                ),
            )
        cur.execute(
            "INSERT INTO simulationcheckpoint ("
            "id, active_state_id, snapshot_state_id, checkpoint_name, checkpoint_type, "
            "sim_time, event_seq_at_snapshot, state_digest, created_at"
            ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                checkpoint_id.hex,
                active_state_id.hex,
                snap_state_id.hex,
                "Legacy Checkpoint",
                CheckpointType.MANUAL.value,
                15.0,
                1,
                "digest_legacy",
                now_iso,
            ),
        )
        cur.execute(
            "INSERT INTO telemetrysample ("
            "id, profile_id, state_id, sim_time, high_bay_pallets, scp_reserve_trays, "
            "scp_reserve_max_trays, scp_reserve_utilization_pct, hours_of_supply, "
            "shipping_buffer_pallets, corridor_a_fwd_lus_per_min, corridor_a_ret_lus_per_min, "
            "corridor_b_lus_per_min, corridor_c_lus_per_min, corridor_d_lus_per_min"
            ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                sample_id.hex,
                profile_id.hex,
                active_state_id.hex,
                15.0,
                14,
                9,
                100,
                9.0,
                2.5,
                2,
                0.0,
                0.0,
                0.0,
                0.0,
                0.0,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    manager = DatabaseManager(f"sqlite:///{db_path}")
    # Execute twice to verify idempotency
    manager.create_db_and_tables()
    manager.create_db_and_tables()

    with manager.engine.connect() as sa_conn:
        simstate_cols = {
            row[1] for row in sa_conn.exec_driver_sql("PRAGMA table_info(simulationstate)").fetchall()
        }
        ckpt_cols = {
            row[1] for row in sa_conn.exec_driver_sql("PRAGMA table_info(simulationcheckpoint)").fetchall()
        }
        telemetry_cols = {
            row[1] for row in sa_conn.exec_driver_sql("PRAGMA table_info(telemetrysample)").fetchall()
        }
        simstate_indexes = {
            row[1] for row in sa_conn.exec_driver_sql("PRAGMA index_list(simulationstate)").fetchall()
        }
        ckpt_indexes = {
            row[1] for row in sa_conn.exec_driver_sql("PRAGMA index_list(simulationcheckpoint)").fetchall()
        }

    assert {"pio_config_json", "exact_wave_cursor", "parent_state_id", "parent_checkpoint_id"}.issubset(
        simstate_cols
    )
    assert "parent_checkpoint_id" in ckpt_cols
    assert {
        "high_bay_pallets_by_item_json",
        "scp_reserve_cases",
        "scp_reserve_cases_by_item_json",
        "active_repacking_stations",
        "active_tpos",
        "active_picking_stations",
    }.issubset(telemetry_cols)
    assert "ix_simulationstate_parent_state_id" in simstate_indexes
    assert "ix_simulationstate_parent_checkpoint_id" in simstate_indexes
    assert "ix_simulationcheckpoint_parent_checkpoint_id" in ckpt_indexes

    with manager.unit_of_work() as uow:
        migrated_state = uow.states.get_by_id(active_state_id)
        assert migrated_state is not None
        assert migrated_state.parent_state_id is None
        assert migrated_state.parent_checkpoint_id is None
        assert migrated_state.pio_config_json == "{}"
        assert migrated_state.exact_wave_cursor == 0

        migrated_ckpt = uow.session.get(SimulationCheckpoint, checkpoint_id)
        assert migrated_ckpt is not None
        assert migrated_ckpt.parent_checkpoint_id is None

        samples = uow.replay.get_telemetry_samples(active_state_id)
        assert len(samples) == 1
        migrated_sample = samples[0]
        assert migrated_sample.high_bay_pallets_total == 14
        assert migrated_sample.high_bay_pallets_by_item == {}
        assert migrated_sample.scp_reserve_cases_total == 9
        assert migrated_sample.scp_reserve_cases_by_item == {}
        assert migrated_sample.active_repacking_stations == 0
        assert migrated_sample.active_tpos == 0
        assert migrated_sample.active_picking_stations == 0

        timeline = MovementRecorder().get_timeline_response(uow, active_state_id)
        assert len(timeline.series) == 1
        pt = timeline.series[0]
        assert pt.high_bay_pallets_total == 14
        assert pt.high_bay_pallets_by_item == {}
        assert pt.scp_reserve_cases_total == 9
        assert pt.scp_reserve_cases_by_item == {}
        assert pt.active_repacking_stations == 0
        assert pt.active_tpos == 0
        assert pt.active_picking_stations == 0


def test_recorder_computes_all_five_extended_statistics(tmp_path):
    """Verifies MovementRecorder persists and returns all 5 extended statistics accurately."""
    db = DatabaseManager(f"sqlite:///{tmp_path / 'extended_stats.db'}")
    db.create_db_and_tables()
    recorder = MovementRecorder()

    with db.unit_of_work() as uow:
        profile = SimulationProfile(
            profile_name="stats_prof",
            config_yaml="storage:\n  picking_reserve_max_trays: 50\n  target_hours_of_supply: 2.0\n",
            config_hash="stats_hash",
        )
        uow.profiles.save(profile)

        state = SimulationState(
            profile_id=profile.id,
            state_name="stats_active",
            sim_time=25.0,
            status=SimulationRunStatus.RUNNING,
            hours_of_supply=3.1,
        )
        uow.states.save(state)

        uow.inventory.save_storage_area(
            StorageArea(
                id=uuid4(),
                state_id=state.id,
                area_type=StorageAreaType.HIGH_BAY_RESERVE,
                name="High Bay",
                current_units_count=99,
            )
        )
        uow.inventory.save_storage_area(
            StorageArea(
                id=uuid4(),
                state_id=state.id,
                area_type=StorageAreaType.PICKING_RESERVE,
                name="Picking Reserve",
                max_capacity_units=50,
                current_units_count=3,
            )
        )
        uow.inventory.save_storage_area(
            StorageArea(
                id=uuid4(),
                state_id=state.id,
                area_type=StorageAreaType.SHIPPING_BUFFER,
                name="Shipping Buffer",
                current_units_count=0,
            )
        )

        pallet_aid = LoadingAid(
            id=uuid4(),
            state_id=state.id,
            code="PAL",
            aid_type=LoadingAidType.PALLET,
            tare_weight_kg=25.0,
            own_volume_m3=0.04,
        )
        tray_aid = LoadingAid(
            id=uuid4(),
            state_id=state.id,
            code="TRAY",
            aid_type=LoadingAidType.TRAY,
            tare_weight_kg=2.0,
            own_volume_m3=0.005,
        )
        uow.inventory.save_loading_aid(pallet_aid)
        uow.inventory.save_loading_aid(tray_aid)

        pal_cub = LoadingUnitCubature(
            id=uuid4(),
            state_id=state.id,
            loading_aid_id=pallet_aid.id,
            name="PAL_CUB",
            max_base_area_m2=0.96,
            max_height_m=1.8,
            max_total_volume_m3=1.728,
            max_load_volume_m3=1.5,
            max_weight_kg=800.0,
        )
        tray_cub = LoadingUnitCubature(
            id=uuid4(),
            state_id=state.id,
            loading_aid_id=tray_aid.id,
            name="TRAY_CUB",
            max_base_area_m2=0.24,
            max_height_m=0.35,
            max_total_volume_m3=0.084,
            max_load_volume_m3=0.05,
            max_weight_kg=35.0,
        )
        uow.inventory.save_cubature(pal_cub)
        uow.inventory.save_cubature(tray_cub)

        item_a = Item(
            id=uuid4(),
            state_id=state.id,
            item_number="SKU-A",
            name="Item A",
            abc_class="A",
            weight_kg_per_case=4.0,
        )
        item_b = Item(
            id=uuid4(),
            state_id=state.id,
            item_number="SKU-B",
            name="Item B",
            abc_class="B",
            weight_kg_per_case=5.0,
        )
        uow.inventory.save_item(item_a)
        uow.inventory.save_item(item_b)

        pkv_a = PackagingVersion(
            id=uuid4(),
            state_id=state.id,
            item_id=item_a.id,
            version_code="V1",
            case_length_m=0.4,
            case_width_m=0.3,
            case_height_m=0.2,
            layers_per_pallet=5,
            cases_per_layer=10,
            robot_depalletizable=True,
        )
        pkv_b = PackagingVersion(
            id=uuid4(),
            state_id=state.id,
            item_id=item_b.id,
            version_code="V1",
            case_length_m=0.4,
            case_width_m=0.3,
            case_height_m=0.2,
            layers_per_pallet=5,
            cases_per_layer=8,
            robot_depalletizable=True,
        )
        uow.inventory.save_packaging_version(pkv_a)
        uow.inventory.save_packaging_version(pkv_b)

        # 2 pallets of SKU-A in HIGH_BAY_RESERVE (0 pallets of SKU-B)
        for idx in range(2):
            pal = LoadingUnit(
                id=uuid4(),
                state_id=state.id,
                lu_barcode=f"PAL-A-{idx}",
                loading_aid_id=pallet_aid.id,
                cubature_id=pal_cub.id,
                current_area_type=StorageAreaType.HIGH_BAY_RESERVE,
            )
            uow.inventory.save_loading_unit(pal)
            uow.inventory.save_loading_unit_item(
                LoadingUnitItem(
                    id=uuid4(),
                    state_id=state.id,
                    lu_id=pal.id,
                    item_id=item_a.id,
                    pkv_id=pkv_a.id,
                    case_quantity=50,
                    layer_quantity=5.0,
                )
            )

        # 2 trays of SKU-A (1 case each = 2) and 1 tray of SKU-B (3 cases = 3) in PICKING_RESERVE
        for idx, (it, pkv, qty) in enumerate(
            [(item_a, pkv_a, 1), (item_a, pkv_a, 1), (item_b, pkv_b, 3)]
        ):
            tray = LoadingUnit(
                id=uuid4(),
                state_id=state.id,
                lu_barcode=f"TRAY-{idx}",
                loading_aid_id=tray_aid.id,
                cubature_id=tray_cub.id,
                current_area_type=StorageAreaType.PICKING_RESERVE,
            )
            uow.inventory.save_loading_unit(tray)
            uow.inventory.save_loading_unit_item(
                LoadingUnitItem(
                    id=uuid4(),
                    state_id=state.id,
                    lu_id=tray.id,
                    item_id=it.id,
                    pkv_id=pkv.id,
                    case_quantity=qty,
                    layer_quantity=0.1,
                )
            )

        # 1 busy repacking station, 1 idle repacking station (even with queued AT_STATION log), 1 busy picking station
        rs_busy = RepackingStation(
            id=uuid4(),
            state_id=state.id,
            station_code="RS-ROBOT-01",
            station_type=StationType.REPACKING,
            operator_type=OperatorType.ROBOT,
            processing_time_per_unit_s=15.0,
            is_busy=True,
            active_order_id=uuid4(),
        )
        rs_idle = RepackingStation(
            id=uuid4(),
            state_id=state.id,
            station_code="RS-WORKER-01",
            station_type=StationType.REPACKING,
            operator_type=OperatorType.WORKER,
            processing_time_per_unit_s=20.0,
            is_busy=False,
            active_order_id=None,
        )
        ps_busy = RepackingStation(
            id=uuid4(),
            state_id=state.id,
            station_code="PS-ROBOT-01",
            station_type=StationType.PICKING,
            operator_type=OperatorType.ROBOT,
            processing_time_per_unit_s=5.0,
            is_busy=False,
            active_order_id=uuid4(),
        )
        uow.stations.save(rs_busy)
        uow.stations.save(rs_idle)
        uow.stations.save(ps_busy)

        # Queued outbound tray at idle repacking station must NOT count as active station
        uow.replay.add_movement_log(
            MovementLog(
                id=uuid4(),
                profile_id=profile.id,
                state_id=state.id,
                lu_id=uuid4(),
                lu_barcode="TRAY-QUEUED-IDLE",
                loading_aid_type=LoadingAidType.TRAY,
                item_id=item_a.id,
                item_number="SKU-A",
                pkv_code="V1",
                quantity_cases=1,
                quantity_layers=0.1,
                is_full_pallet=False,
                is_homogeneous=True,
                is_robot_compatible=True,
                state_type=LUStateType.AT_STATION,
                location_or_source="RS-WORKER-01",
                enter_sim_time=20.0,
            )
        )

        # 2 IN_PROGRESS TPOs + 1 WAITING_FOR_TRANSPORT TPO + 1 COMPLETED TPO
        for idx, status in enumerate(
            [
                OrderStatus.IN_PROGRESS,
                OrderStatus.IN_PROGRESS,
                OrderStatus.WAITING_FOR_TRANSPORT,
                OrderStatus.COMPLETED,
            ]
        ):
            uow.orders.save_transport_order(
                TransportOrder(
                    id=uuid4(),
                    state_id=state.id,
                    tpo_number=f"TPO-{idx:03d}",
                    source_zone="HIGH_BAY_RESERVE",
                    target_zone="RS-ROBOT-01",
                    transit_duration_s=10.0,
                    status=status,
                )
            )

        sample = recorder.record_telemetry_sample(uow, state, 25.0)
        assert sample.high_bay_pallets_total == 2
        assert sample.high_bay_pallets_by_item == {"SKU-A": 2, "SKU-B": 0}
        assert sample.scp_reserve_cases_total == 5
        assert sample.scp_reserve_cases_by_item == {"SKU-A": 2, "SKU-B": 3}
        assert sample.active_repacking_stations == 1
        assert sample.active_picking_stations == 1
        assert sample.active_tpos == 2

        timeline = recorder.get_timeline_response(uow, state.id)
        assert len(timeline.series) == 1
        point = timeline.series[0]
        assert point.sim_time == 25.0
        assert point.high_bay_pallets_total == 2
        assert point.high_bay_pallets_by_item == {"SKU-A": 2, "SKU-B": 0}
        assert point.scp_reserve_cases_total == 5
        assert point.scp_reserve_cases_by_item == {"SKU-A": 2, "SKU-B": 3}
        assert point.active_repacking_stations == 1
        assert point.active_picking_stations == 1
        assert point.active_tpos == 2


def test_lineage_and_extended_telemetry_preserve_state_digest_invariance(tmp_path):
    """Verifies parent lineage fields and extended TelemetrySample rows never alter compute_state_digest."""
    db = DatabaseManager(f"sqlite:///{tmp_path / 'digest_lineage.db'}")
    db.create_db_and_tables()

    with db.unit_of_work() as uow:
        profile = SimulationProfile(
            profile_name="digest_lineage_prof",
            config_yaml="{}",
            config_hash="hash_dl",
        )
        uow.profiles.save(profile)

        state = SimulationState(
            profile_id=profile.id,
            state_name="digest_lineage_state",
            sim_time=40.0,
        )
        uow.states.save(state)

        uow.inventory.save_loading_aid(
            LoadingAid(
                state_id=state.id,
                code="PAL-DL",
                aid_type=LoadingAidType.PALLET,
                tare_weight_kg=25.0,
                own_volume_m3=0.04,
            )
        )
        uow.inventory.save_item(
            Item(
                state_id=state.id,
                item_number="SKU-DL",
                name="Digest Item",
                abc_class="A",
                weight_kg_per_case=5.0,
            )
        )

        digest_before = uow.states.compute_state_digest(state.id)

        state.parent_state_id = uuid4()
        state.parent_checkpoint_id = uuid4()
        uow.states.save(state)

        uow.replay.add_telemetry_sample(
            TelemetrySample(
                profile_id=profile.id,
                state_id=state.id,
                sim_time=40.0,
                high_bay_pallets=12,
                scp_reserve_trays=8,
                scp_reserve_max_trays=100,
                scp_reserve_utilization_pct=8.0,
                hours_of_supply=3.0,
                shipping_buffer_pallets=1,
                corridor_a_fwd_lus_per_min=1.0,
                corridor_a_ret_lus_per_min=0.0,
                corridor_b_lus_per_min=2.0,
                corridor_c_lus_per_min=1.0,
                corridor_d_lus_per_min=0.5,
                high_bay_pallets_by_item_json='{"SKU-DL": 12}',
                scp_reserve_cases=16,
                scp_reserve_cases_by_item_json='{"SKU-DL": 16}',
                active_repacking_stations=2,
                active_tpos=3,
                active_picking_stations=1,
            )
        )
        uow.session.flush()

        digest_after = uow.states.compute_state_digest(state.id)
        assert digest_before == digest_after


def test_engine_records_extended_statistics_across_material_flow_events(tmp_path):
    """Verifies live SCPEngine persists all 5 extended statistics at material-flow boundaries between ticks."""
    db = DatabaseManager(f"sqlite:///{tmp_path / 'ext_stats.db'}")
    db.create_db_and_tables()

    cfg = load_warehouse_config("warehouse_sim/config/default_warehouse.yaml")
    cfg.clock.scheduler_tick_interval_sim_s = 30.0
    cfg.pio_generator.order_arrival_interval_s = 60.0
    cfg.pio_generator.planned_start_lead_time_s = 0.0
    cfg.pio_generator.avg_items_needed_per_order = 1.0
    cfg.pio_generator.sku_count_distribution = "FIXED"
    cfg.pio_generator.avg_cases_per_item = 2.0
    cfg.pio_generator.cases_per_item_distribution = "FIXED"
    for item in cfg.items:
        item.initial_picking_reserve_cases = 0
    initial_hb_total = sum(item.initial_high_bay_pallets for item in cfg.items)

    with db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name="ext_stats_live",
            state_name="live_stats_run",
            config=cfg,
            master_seed=42,
        )
        state_id = state.id

    engine = SCPEngine(state_id=state_id, config=cfg, db=db)
    summary = engine.run_slice(300.0)
    assert summary.events_processed > 0

    with db.unit_of_work() as uow:
        samples = uow.replay.get_telemetry_samples(state_id)
        assert len(samples) > 10

        # Intermediate material-flow events (not solely multiples of 30.0s scheduler ticks) must be sampled
        non_tick_times = [s.sim_time for s in samples if round(s.sim_time % 30.0, 6) not in (0.0, 30.0)]
        assert len(non_tick_times) > 0

        # Active stations and TPOs reach >= 1 over the lifecycle
        assert max(s.active_repacking_stations for s in samples) >= 1
        assert max(s.active_tpos for s in samples) >= 1
        assert max(s.active_picking_stations for s in samples) >= 1

        # High Bay pallets drop once pallets leave for repacking; SCP Reserve cases rise then fall
        assert samples[0].high_bay_pallets_total == initial_hb_total
        assert min(s.high_bay_pallets_total for s in samples) < initial_hb_total
        assert samples[0].scp_reserve_cases_total == 0
        max_scp_idx = max(range(len(samples)), key=lambda i: samples[i].scp_reserve_cases_total)
        assert samples[max_scp_idx].scp_reserve_cases_total > 0
        assert any(
            samples[i].scp_reserve_cases_total < samples[max_scp_idx].scp_reserve_cases_total
            for i in range(max_scp_idx + 1, len(samples))
        )

        # Invariant across every TelemetrySample and TimelinePoint
        for s in samples:
            assert s.high_bay_pallets_total == sum(s.high_bay_pallets_by_item.values())
            assert s.scp_reserve_cases_total == sum(s.scp_reserve_cases_by_item.values())

        timeline = MovementRecorder().get_timeline_response(uow, state_id)
        assert len(timeline.series) == len(samples)
        for pt in timeline.series:
            assert pt.high_bay_pallets_total == sum(pt.high_bay_pallets_by_item.values())
            assert pt.scp_reserve_cases_total == sum(pt.scp_reserve_cases_by_item.values())
