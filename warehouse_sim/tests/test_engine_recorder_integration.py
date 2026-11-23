"""Integration tests for SCPEngine and MovementRecorder interaction."""

from uuid import UUID
import pytest

from warehouse_sim.src.config_schema import load_warehouse_config
from warehouse_sim.src.database import DatabaseManager
from warehouse_sim.src.models import (
    CheckpointType,
    CorridorId,
    LoadingAidType,
    LUStateType,
    MovementLog,
    OrderStatus,
    PackagingVersion,
    RepackingOrder,
    StationType,
    StorageAreaType,
    TelemetrySample,
)
from warehouse_sim.src.simulation.bootstrap import initialize_state_from_config
from warehouse_sim.src.simulation.clock import EventType, SimEvent
from warehouse_sim.src.simulation.engine import SCPEngine
from warehouse_sim.src.simulation.recorder import MovementRecorder


@pytest.fixture
def test_db():
    """Provides a fresh SQLite in-memory test database."""
    db = DatabaseManager("sqlite:///:memory:")
    db.create_db_and_tables()
    return db


@pytest.fixture
def default_config():
    """Provides warehouse configuration with 0 initial picking reserve and 0 lead time so all corridors activate."""
    cfg = load_warehouse_config("warehouse_sim/config/default_warehouse.yaml")
    cfg.clock.checkpoint_interval_sim_s = 50.0
    cfg.pio_generator.planned_start_lead_time_s = 0.0
    cfg.pio_generator.order_arrival_interval_s = 60.0
    for item in cfg.items:
        item.initial_picking_reserve_cases = 0
    return cfg


def test_engine_execution_records_movement_logs(test_db, default_config):
    """Bootstraps default warehouse, executes 120s of simulation, and asserts MovementLog rows across corridors and zones."""
    with test_db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name="default",
            state_name="test_engine_movement",
            config=default_config,
            master_seed=42,
        )
        state_id = state.id

    engine = SCPEngine(state_id, default_config, test_db)
    summary = engine.run_slice(120.0)
    assert summary.events_processed > 0

    with test_db.unit_of_work() as uow:
        logs = uow.replay.get_movement_logs(state_id)
        assert len(logs) > 0

        # Initial storage rows exist at 0.0
        genesis_storage = [l for l in logs if l.enter_sim_time == 0.0 and l.state_type == LUStateType.IN_STORAGE]
        assert len(genesis_storage) > 0

        # Corridor A Forward transit logs
        corridor_a_fwd = [l for l in logs if l.corridor_id == CorridorId.CORRIDOR_A_FORWARD]
        assert len(corridor_a_fwd) > 0, "Expected Corridor A Forward movement logs"

        # Repacking station arrival logs
        repacking_station_logs = [
            l for l in logs
            if l.state_type == LUStateType.AT_STATION and l.location_or_source.startswith("RS-")
        ]
        assert len(repacking_station_logs) > 0, "Expected Repacking Station arrival logs"

        # Corridor B transit logs
        corridor_b_logs = [l for l in logs if l.corridor_id == CorridorId.CORRIDOR_B]
        assert len(corridor_b_logs) > 0, "Expected Corridor B movement logs"

        # Picking reserve entry logs
        picking_reserve_logs = [
            l for l in logs
            if l.state_type == LUStateType.IN_STORAGE
            and l.location_or_source == StorageAreaType.PICKING_RESERVE.value
            and l.enter_sim_time > 0.0
        ]
        assert len(picking_reserve_logs) > 0, "Expected Picking Reserve storage logs with enter_sim_time > 0"

        # Check fields validity
        for log in logs:
            assert isinstance(log.id, UUID)
            assert log.state_id == state_id
            assert isinstance(log.lu_id, UUID)
            assert log.enter_sim_time >= 0.0
            assert log.loading_aid_type is not None


def test_engine_telemetry_samples_recorded(test_db, default_config):
    """Verify that TelemetrySample rows are recorded at tick intervals with non-null metrics."""
    with test_db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name="default",
            state_name="test_engine_telemetry",
            config=default_config,
            master_seed=42,
        )
        state_id = state.id

    engine = SCPEngine(state_id, default_config, test_db)
    engine.run_slice(120.0)

    with test_db.unit_of_work() as uow:
        samples = uow.replay.get_telemetry_samples(state_id)
        # With tick interval 5.0 and slice up to 120.0, we expect ~25 samples (0, 5, 10, ..., 120)
        assert len(samples) >= 20

        # Sample at 0.0 from bootstrap
        assert any(s.sim_time == 0.0 for s in samples)

        for s in samples:
            assert s.state_id == state_id
            assert s.sim_time >= 0.0
            assert s.high_bay_pallets >= 0
            assert s.scp_reserve_trays >= 0
            assert s.scp_reserve_max_trays > 0
            assert 0.0 <= s.scp_reserve_utilization_pct <= 100.0
            assert s.hours_of_supply >= 0.0


def test_rewind_pruning_and_replay_consistency(test_db, default_config):
    """Run simulation to T=300.0, rewind engine to T=150.0, and verify reconstructed snapshot matches pre-rewind state."""
    with test_db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name="default",
            state_name="test_engine_rewind_replay",
            config=default_config,
            master_seed=123,
        )
        state_id = state.id

    recorder = MovementRecorder()
    engine = SCPEngine(state_id, default_config, test_db)

    # 1. Run to 150.0 and capture snapshot at 150.0
    engine.run_slice(150.0)
    with test_db.unit_of_work() as uow:
        pre_rewind_snapshot = recorder.reconstruct_snapshot_at(uow, state_id, 150.0)

    # 2. Advance to 300.0
    engine.run_slice(300.0)
    assert round(engine.clock.sim_time, 6) == 300.0

    with test_db.unit_of_work() as uow:
        future_logs = uow.replay.get_movement_logs(state_id)
        assert any(l.enter_sim_time > 150.0 for l in future_logs)

    # 3. Rewind back to 150.0
    engine.rewind_to_time(150.0)
    assert round(engine.clock.sim_time, 6) == 150.0

    with test_db.unit_of_work() as uow:
        post_rewind_snapshot = recorder.reconstruct_snapshot_at(uow, state_id, 150.0)

        # Verify snapshots match
        assert post_rewind_snapshot.sim_time == pre_rewind_snapshot.sim_time
        assert post_rewind_snapshot.high_bay_zone.total_pallets == pre_rewind_snapshot.high_bay_zone.total_pallets
        assert post_rewind_snapshot.scp_reserve_zone.current_trays == pre_rewind_snapshot.scp_reserve_zone.current_trays
        assert post_rewind_snapshot.scp_reserve_zone.utilization_pct == pre_rewind_snapshot.scp_reserve_zone.utilization_pct

        # Verify no movement logs or telemetry samples beyond 150.0 exist
        post_logs = uow.replay.get_movement_logs(state_id)
        assert not any(l.enter_sim_time > 150.0 for l in post_logs)

        post_samples = uow.replay.get_telemetry_samples(state_id)
        assert not any(s.sim_time > 150.0 for s in post_samples)

        # Check that intervals spanning 150.0 have exit_sim_time == None
        spanning = [l for l in post_logs if l.enter_sim_time <= 150.0 and l.exit_sim_time is not None and l.exit_sim_time > 150.0]
        assert len(spanning) == 0, "Spanning intervals should have been reopened"


def test_restart_genesis_cleans_replay(test_db, default_config):
    """Run to T=200.0, restart_from_genesis, and verify all enter_sim_time > 0.0 rows are purged."""
    with test_db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name="default",
            state_name="test_engine_genesis_restart",
            config=default_config,
            master_seed=42,
        )
        state_id = state.id

    engine = SCPEngine(state_id, default_config, test_db)
    engine.run_slice(200.0)

    with test_db.unit_of_work() as uow:
        logs_before = uow.replay.get_movement_logs(state_id)
        assert any(l.enter_sim_time > 0.0 for l in logs_before)

    # Restart from genesis
    restarted_state = engine.restart_from_genesis()
    assert restarted_state.sim_time == 0.0
    assert engine.clock.sim_time == 0.0

    with test_db.unit_of_work() as uow:
        logs_after = uow.replay.get_movement_logs(state_id)
        assert len(logs_after) > 0
        assert all(l.enter_sim_time == 0.0 for l in logs_after)
        assert all(l.state_type == LUStateType.IN_STORAGE for l in logs_after)

        samples_after = uow.replay.get_telemetry_samples(state_id)
        assert len(samples_after) == 1
        assert samples_after[0].sim_time == 0.0


def test_engine_lane_recording_and_snapshot_reconstruction(test_db, default_config):
    """Verify SCPEngine logs lane_index during execution and reconstructs InTransitLU with lane_index."""
    with test_db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow, "default", "lane_integration_state", default_config, master_seed=42
        )
        state_id = state.id

    engine = SCPEngine(state_id, default_config, test_db)
    # Run slice long enough for repacking and corridor B movements to happen
    engine.run_slice(150.0)

    recorder = MovementRecorder()
    with test_db.unit_of_work() as uow:
        logs = uow.replay.get_movement_logs(state_id)
        corridor_b_logs = [
            l for l in logs
            if l.state_type == LUStateType.IN_TRANSIT and l.corridor_id == CorridorId.CORRIDOR_B
        ]
        assert len(corridor_b_logs) > 0

        # All corridor B movement logs must have a valid lane_index
        for l in corridor_b_logs:
            assert l.lane_index is not None
            assert 0 <= l.lane_index < default_config.corridor_b_paths

        # Pick one log and reconstruct snapshot during its transit interval
        sample_log = corridor_b_logs[0]
        mid_time = (sample_log.enter_sim_time + (sample_log.exit_sim_time or (sample_log.enter_sim_time + 5.0))) / 2.0
        snap = recorder.reconstruct_snapshot_at(uow, state_id, target_sim_time=mid_time)
        corr_b = snap.corridors[CorridorId.CORRIDOR_B]

        # The sample LU should appear in in_transit_lus with matching lane_index
        matching_lus = [it for it in corr_b.in_transit_lus if it.lu_id == sample_log.lu_id]
        assert len(matching_lus) == 1
        assert matching_lus[0].lane_index == sample_log.lane_index


def test_rewind_during_corridor_queuing_preserves_movement_log_lane_integrity(test_db, default_config):
    """Verify that rewinding during active corridor queuing prunes future logs, reopens in-transit intervals while preserving lane_index, and re-running produces identical MovementLog rows."""
    default_config.stations.repacking_robot.count = 1
    default_config.stations.repacking_worker.count = 1
    default_config.transport.corridor_b_paths = 2
    assert default_config.corridor_b_paths == 2
    default_config.transport.repacking_to_picking_reserve_s = 15.0

    with test_db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow, "default", "log_rewind_test", default_config, master_seed=42
        )
        state_id = state.id

        hb_pallets = uow.inventory.get_loading_units(state_id, StorageAreaType.HIGH_BAY_RESERVE)
        source_pallet = hb_pallets[0]
        pallet_item = uow.inventory.get_loading_unit_items(source_pallet.id)[0]
        pkv = uow.session.get(PackagingVersion, pallet_item.pkv_id)
        pkv.cases_per_layer = 4
        pkv.cases_per_pallet = 16
        pkv.layers_per_pallet = 4
        uow.inventory.save_packaging_version(pkv)
        pallet_item.case_quantity = 16
        pallet_item.layer_quantity = 4.0
        uow.inventory.save_loading_unit_item(pallet_item)

        stations = uow.stations.get_stations(state_id, StationType.REPACKING)
        station = stations[0]
        source_pallet.current_station_id = station.id
        source_pallet.current_area_type = None
        uow.inventory.save_loading_unit(source_pallet)

        loading_aids = uow.inventory.get_loading_aids(state_id)
        tray_aid = next(la for la in loading_aids if la.aid_type == LoadingAidType.TRAY)
        cubatures = uow.inventory.get_cubatures(state_id)
        tray_cub = next(c for c in cubatures if c.loading_aid_id == tray_aid.id)

        rpo_id, rpo_seq = uow.states.generate_deterministic_id(state, "RPO")
        rpo = RepackingOrder(
            id=rpo_id,
            state_id=state_id,
            rpo_number=f"RPO-{rpo_seq:06d}",
            item_id=pallet_item.item_id,
            pkv_id=pkv.id,
            source_lu_id=source_pallet.id,
            target_station_id=station.id,
            target_loading_aid_id=tray_aid.id,
            target_cubature_id=tray_cub.id,
            layers_to_repack=1,
            cases_to_yield=4,
            layers_completed=0,
            status=OrderStatus.IN_PROGRESS,
            actual_start_time=0.0,
            planned_start_time=0.0,
            estimated_duration=40.0,
            planned_finish_time=40.0,
            latest_finish_time=100.0,
        )
        uow.orders.save_repacking_order(rpo)

        pr = uow.inventory.get_storage_area_by_type(state_id, StorageAreaType.PICKING_RESERVE)
        pr.reserved_inbound_count += 4
        uow.inventory.save_storage_area(pr)

    engine = SCPEngine(state_id=state_id, config=default_config, db=test_db, auto_generate_pios=False)
    engine.events.clear()
    engine.schedule_event(
        SimEvent(
            sim_time=10.0,
            priority=30,
            sequence_id=1,
            event_type=EventType.RPO_LAYER_COMPLETE,
            entity_id=rpo.id,
            payload={"layer": 1},
        )
    )

    # 1. Run to t = 15.0 during active queuing
    engine.run_slice(15.0)
    ckpt = engine.create_checkpoint("ckpt_t15", CheckpointType.MANUAL)

    # 2. Run forward to t = 50.0 (all 4 trays arrive)
    engine.run_slice(50.0)

    with test_db.unit_of_work() as uow:
        logs_1 = uow.replay.get_movement_logs(state_id)
        corr_b_logs_1 = [
            (l.lu_barcode, l.corridor_id, l.state_type, l.enter_sim_time, l.exit_sim_time, l.lane_index)
            for l in logs_1 if l.corridor_id == CorridorId.CORRIDOR_B
        ]
        assert len(corr_b_logs_1) == 4

    # 3. Rewind to t = 15.0
    engine.revert_to_checkpoint(ckpt.id)
    assert round(engine.clock.sim_time, 6) == 15.0

    with test_db.unit_of_work() as uow:
        logs_rewound = uow.replay.get_movement_logs(state_id)
        corr_b_rewound = [
            (l.lu_barcode, l.corridor_id, l.state_type, l.enter_sim_time, l.exit_sim_time, l.lane_index)
            for l in logs_rewound if l.corridor_id == CorridorId.CORRIDOR_B
        ]
        # At t = 15.0, only the 2 in-transit trays have logs, and their exit_sim_time is None (reopened)
        assert len(corr_b_rewound) == 2
        for item in corr_b_rewound:
            assert item[4] is None  # exit_sim_time reopened
            assert item[5] in (0, 1)  # lane_index preserved!

    # 4. Run forward again to t = 50.0
    engine.run_slice(50.0)

    with test_db.unit_of_work() as uow:
        logs_2 = uow.replay.get_movement_logs(state_id)
        corr_b_logs_2 = [
            (l.lu_barcode, l.corridor_id, l.state_type, l.enter_sim_time, l.exit_sim_time, l.lane_index)
            for l in logs_2 if l.corridor_id == CorridorId.CORRIDOR_B
        ]
        assert corr_b_logs_1 == corr_b_logs_2
