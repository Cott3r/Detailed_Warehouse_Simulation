"""Tests for SCPEngine checkpointing, rewind mechanics, retention pruning, and determinism."""

import pytest
from uuid import UUID

from warehouse_sim.src.config_schema import WarehouseConfig, load_warehouse_config
from warehouse_sim.src.database import DatabaseManager
from warehouse_sim.src.models import (
    CheckpointType,
    InvalidRewindTargetError,
    LoadingAidType,
    OrderStatus,
    PackagingVersion,
    RepackingOrder,
    SimulationRunStatus,
    StationType,
    StorageAreaType,
    TransportOrder,
)
from warehouse_sim.src.simulation.bootstrap import initialize_state_from_config
from warehouse_sim.src.simulation.clock import EventType, SimEvent
from warehouse_sim.src.simulation.engine import SCPEngine


@pytest.fixture
def test_db():
    """Provides a fresh SQLite in-memory test database."""
    db = DatabaseManager("sqlite:///:memory:")
    db.create_db_and_tables()
    return db


@pytest.fixture
def small_config():
    """Provides a minimal config with fast wave arrival and auto checkpoints."""
    cfg = load_warehouse_config("warehouse_sim/config/default_warehouse.yaml")
    cfg.pio_generator.order_arrival_interval_s = 60.0
    cfg.clock.scheduler_tick_interval_sim_s = 30.0
    cfg.clock.checkpoint_interval_sim_s = 50.0
    cfg.clock.max_retained_auto_checkpoints = 3
    return cfg


def test_checkpoint_creation_and_restoration(test_db, small_config):
    """Manual checkpoint creation records snapshot and revert_to_checkpoint restores exact state."""
    with test_db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name="default",
            state_name="test_manual_ckpt",
            config=small_config,
            master_seed=123,
        )
        state_id = state.id

    engine = SCPEngine(state_id, small_config, test_db)

    # Advance to t = 60.0
    engine.run_slice(60.0)
    assert round(engine.clock.sim_time, 6) == 60.0

    # Compute digest at t = 60.0
    with test_db.unit_of_work() as uow:
        digest_60 = uow.states.compute_state_digest(state_id)

    # Create manual checkpoint
    ckpt = engine.create_checkpoint("manual_t60", CheckpointType.MANUAL)
    assert ckpt.checkpoint_name == "manual_t60"
    assert ckpt.checkpoint_type == CheckpointType.MANUAL
    assert round(ckpt.sim_time, 6) == 60.0
    assert ckpt.state_digest == digest_60

    # Advance to t = 120.0
    engine.run_slice(120.0)
    assert round(engine.clock.sim_time, 6) == 120.0

    with test_db.unit_of_work() as uow:
        digest_120 = uow.states.compute_state_digest(state_id)
    assert digest_120 != digest_60

    # Revert to manual checkpoint at t = 60.0
    restored_state = engine.revert_to_checkpoint(ckpt.id)
    assert round(engine.clock.sim_time, 6) == 60.0
    assert round(restored_state.sim_time, 6) == 60.0

    with test_db.unit_of_work() as uow:
        reverted_digest = uow.states.compute_state_digest(state_id)
    assert reverted_digest == digest_60


def test_auto_save_retention_pruning(test_db, small_config):
    """Auto checkpoint retention limit prunes oldest AUTO checkpoints while preserving GENESIS and MANUAL."""
    small_config.clock.enable_auto_checkpoints = True
    small_config.clock.checkpoint_interval_sim_s = 20.0
    small_config.clock.max_retained_auto_checkpoints = 3

    with test_db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name="default",
            state_name="test_auto_prune",
            config=small_config,
            master_seed=42,
        )
        state_id = state.id

    engine = SCPEngine(state_id, small_config, test_db)

    # Create a manual checkpoint at t = 10.0
    engine.run_slice(10.0)
    manual_ckpt = engine.create_checkpoint("manual_early", CheckpointType.MANUAL)

    # Run up to t = 105.0. Auto saves scheduled at 20.0, 40.0, 60.0, 80.0, 100.0 (5 auto checkpoints)
    engine.run_slice(105.0)

    with test_db.unit_of_work() as uow:
        ckpts = uow.states.list_checkpoints(state_id)

    genesis_ckpts = [c for c in ckpts if c.checkpoint_type == CheckpointType.GENESIS]
    manual_ckpts = [c for c in ckpts if c.checkpoint_type == CheckpointType.MANUAL]
    auto_ckpts = [c for c in ckpts if c.checkpoint_type == CheckpointType.AUTO]

    # GENESIS must be preserved
    assert len(genesis_ckpts) == 1
    # MANUAL must be preserved
    assert len(manual_ckpts) == 1
    assert manual_ckpts[0].id == manual_ckpt.id

    # AUTO must be pruned to max_retained_auto_checkpoints (3)
    assert len(auto_ckpts) == 3
    # Kept auto checkpoints should be the most recent ones: 60, 80, 100
    auto_times = sorted([round(c.sim_time, 1) for c in auto_ckpts])
    assert auto_times == [60.0, 80.0, 100.0]


def test_rewind_bounds_and_shortcuts(test_db, small_config):
    """Rewind validates bounds and executes immediate fast shortcuts for current_time and genesis."""
    with test_db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name="default",
            state_name="test_rewind_bounds",
            config=small_config,
            master_seed=999,
        )
        state_id = state.id

    engine = SCPEngine(state_id, small_config, test_db)

    # Record genesis digest at t = 0.0
    with test_db.unit_of_work() as uow:
        genesis_digest = uow.states.compute_state_digest(state_id)

    # Advance to t = 100.0
    engine.run_slice(100.0)
    assert round(engine.clock.sim_time, 6) == 100.0

    # Bounds validation
    with pytest.raises(InvalidRewindTargetError):
        engine.rewind_to_time(-5.0)

    with pytest.raises(InvalidRewindTargetError):
        engine.rewind_to_time(200.0)

    # Shortcut: target == current_sim_time (no-op)
    st = engine.rewind_to_time(100.0)
    assert round(st.sim_time, 6) == 100.0
    assert round(engine.clock.sim_time, 6) == 100.0

    # Shortcut: target == 0.0 (genesis restart)
    st_gen = engine.rewind_to_time(0.0)
    assert round(st_gen.sim_time, 6) == 0.0
    assert round(engine.clock.sim_time, 6) == 0.0

    with test_db.unit_of_work() as uow:
        reset_digest = uow.states.compute_state_digest(state_id)
    assert reset_digest == genesis_digest


def test_cross_speed_determinism_identical_digests():
    """Verify cross-speed execution (e.g. 10x stepped vs 10,000x batched) produces bit-for-bit identical state digests."""
    config = load_warehouse_config("warehouse_sim/config/default_warehouse.yaml")
    config.pio_generator.order_arrival_interval_s = 60.0
    config.clock.scheduler_tick_interval_sim_s = 30.0
    config.clock.checkpoint_interval_sim_s = 120.0

    db_a = DatabaseManager("sqlite:///:memory:")
    db_a.create_db_and_tables()
    db_b = DatabaseManager("sqlite:///:memory:")
    db_b.create_db_and_tables()

    master_seed = 42

    with db_a.unit_of_work() as uow_a:
        state_a = initialize_state_from_config(
            uow=uow_a,
            profile_name="default",
            state_name="engine_a_stepped",
            config=config,
            master_seed=master_seed,
        )
        state_a_id = state_a.id

    with db_b.unit_of_work() as uow_b:
        state_b = initialize_state_from_config(
            uow=uow_b,
            profile_name="default",
            state_name="engine_b_batched",
            config=config,
            master_seed=master_seed,
        )
        state_b_id = state_b.id

    engine_a = SCPEngine(state_a_id, config, db_a)
    engine_b = SCPEngine(state_b_id, config, db_b)

    # Engine A runs in short 5.0-second increments up to t = 360.0 (simulating stepped execution)
    for step in range(5, 365, 5):
        engine_a.run_slice(float(step))
    assert round(engine_a.clock.sim_time, 6) == 360.0

    # Engine B runs in a single batched slice directly to t = 360.0 (simulating 10,000x execution)
    engine_b.run_slice(360.0)
    assert round(engine_b.clock.sim_time, 6) == 360.0

    # Verify bit-for-bit identical SHA-256 state digests
    with db_a.unit_of_work() as uow_a:
        digest_a = uow_a.states.compute_state_digest(state_a_id)
    with db_b.unit_of_work() as uow_b:
        digest_b = uow_b.states.compute_state_digest(state_b_id)

    assert digest_a == digest_b
    assert len(digest_a) == 64

    # Verify sequence counters match identically
    with db_a.unit_of_work() as uow_a, db_b.unit_of_work() as uow_b:
        st_a = uow_a.states.get_by_id(state_a_id)
        st_b = uow_b.states.get_by_id(state_b_id)
        assert st_a.next_entity_seq == st_b.next_entity_seq
        assert st_a.next_event_seq == st_b.next_event_seq


def test_arbitrary_timestamp_rewind_and_digest_preservation(test_db, small_config):
    """Rewinding to an arbitrary historical timestamp restores the nearest prior checkpoint and replays events to yield exact historical digest."""
    small_config.clock.checkpoint_interval_sim_s = 100.0
    small_config.pio_generator.order_arrival_interval_s = 60.0
    small_config.clock.scheduler_tick_interval_sim_s = 30.0

    with test_db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name="default",
            state_name="test_rewind_replay",
            config=small_config,
            master_seed=777,
        )
        state_id = state.id

    engine = SCPEngine(state_id, small_config, test_db)

    # Run to arbitrary intermediate target timestamp t = 250.0
    engine.run_slice(250.0)
    assert round(engine.clock.sim_time, 6) == 250.0

    with test_db.unit_of_work() as uow:
        target_digest = uow.states.compute_state_digest(state_id)

    # Continue running past intermediate target to t = 500.0
    engine.run_slice(500.0)
    assert round(engine.clock.sim_time, 6) == 500.0

    with test_db.unit_of_work() as uow:
        digest_500 = uow.states.compute_state_digest(state_id)
    assert digest_500 != target_digest

    # Rewind to target_sim_time = 250.0
    rewound_state = engine.rewind_to_time(250.0)
    assert round(engine.clock.sim_time, 6) == 250.0
    assert round(rewound_state.sim_time, 6) == 250.0

    with test_db.unit_of_work() as uow:
        replayed_digest = uow.states.compute_state_digest(state_id)

    assert replayed_digest == target_digest


def test_genesis_restart_digest_preservation(test_db, small_config):
    """Calling restart_from_genesis resets state to t=0.0 with bit-for-bit identical GENESIS digest."""
    small_config.pio_generator.order_arrival_interval_s = 60.0
    small_config.clock.scheduler_tick_interval_sim_s = 30.0

    with test_db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name="default",
            state_name="test_genesis_restart",
            config=small_config,
            master_seed=42,
        )
        state_id = state.id
        genesis_digest = uow.states.compute_state_digest(state_id)

    engine = SCPEngine(state_id, small_config, test_db)

    # Advance through multiple waves and scheduler ticks up to t = 600.0
    engine.run_slice(600.0)
    assert round(engine.clock.sim_time, 6) == 600.0

    with test_db.unit_of_work() as uow:
        digest_600 = uow.states.compute_state_digest(state_id)
    assert digest_600 != genesis_digest

    # Restart from genesis
    reset_state = engine.restart_from_genesis()
    assert round(engine.clock.sim_time, 6) == 0.0
    assert round(reset_state.sim_time, 6) == 0.0

    with test_db.unit_of_work() as uow:
        reset_digest = uow.states.compute_state_digest(state_id)

    assert reset_digest == genesis_digest


def test_corridor_parallel_lanes_cross_speed_determinism():
    """Verify identical warehouse scenario with parallel corridor queuing under 1.0x vs 10,000.0x produces bit-for-bit identical state digest."""
    config = load_warehouse_config("warehouse_sim/config/default_warehouse.yaml")
    config.stations.repacking_robot.count = 1
    config.stations.repacking_worker.count = 1
    assert config.corridor_b_paths == 2
    config.transport.repacking_to_picking_reserve_s = 15.0

    master_seed = 42

    def create_and_setup_engine(db_name: str, speed_multiplier: float):
        db = DatabaseManager("sqlite:///:memory:")
        db.create_db_and_tables()

        with db.unit_of_work() as uow:
            state = initialize_state_from_config(
                uow=uow,
                profile_name="default",
                state_name=db_name,
                config=config,
                master_seed=master_seed,
            )
            state.speed_multiplier = speed_multiplier
            uow.states.save(state)
            state_id = state.id

            hb_pallets = uow.inventory.get_loading_units(state_id, StorageAreaType.HIGH_BAY_RESERVE)
            source_pallet = hb_pallets[0]
            pallet_item = uow.inventory.get_loading_unit_items(source_pallet.id)[0]
            pkv = uow.session.get(PackagingVersion, pallet_item.pkv_id)
            pkv.cases_per_layer = 6
            pkv.cases_per_pallet = 24
            pkv.layers_per_pallet = 4
            uow.inventory.save_packaging_version(pkv)
            pallet_item.case_quantity = 24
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
                cases_to_yield=6,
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
            pr.reserved_inbound_count += 6
            uow.inventory.save_storage_area(pr)

        engine = SCPEngine(state_id=state_id, config=config, db=db, auto_generate_pios=False)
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
        return db, state_id, engine

    db_a, state_a_id, engine_a = create_and_setup_engine("engine_a_stepped", 1.0)
    db_b, state_b_id, engine_b = create_and_setup_engine("engine_b_batched", 10000.0)

    # Engine A runs stepped in small 5.0-second increments up to t = 60.0
    for step in range(5, 65, 5):
        engine_a.run_slice(float(step))
    assert round(engine_a.clock.sim_time, 6) == 60.0

    # Engine B runs in a single batched slice directly to t = 60.0
    engine_b.run_slice(60.0)
    assert round(engine_b.clock.sim_time, 6) == 60.0

    # Verify bit-for-bit identical state digest
    with db_a.unit_of_work() as uow_a:
        digest_a = uow_a.states.compute_state_digest(state_a_id)
        # Verify Corridor B TPOs were completed and recorded
        tpos_a = uow_a.orders.get_transport_orders(state_a_id)
        b_tpos_a = [
            t for t in tpos_a
            if t.target_zone == StorageAreaType.PICKING_RESERVE.value
        ]
        assert len(b_tpos_a) == 6
        assert all(t.status == OrderStatus.COMPLETED for t in b_tpos_a)

    with db_b.unit_of_work() as uow_b:
        digest_b = uow_b.states.compute_state_digest(state_b_id)

    assert digest_a == digest_b
    assert len(digest_a) == 64


def test_corridor_queuing_checkpoint_and_rewind():
    """Verify checkpointing during active corridor queuing restores exact in-transit and queued state, and resuming produces identical state digest."""
    config = load_warehouse_config("warehouse_sim/config/default_warehouse.yaml")
    config.stations.repacking_robot.count = 1
    config.stations.repacking_worker.count = 1
    assert config.corridor_b_paths == 2
    config.transport.repacking_to_picking_reserve_s = 15.0

    db = DatabaseManager("sqlite:///:memory:")
    db.create_db_and_tables()

    with db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name="default",
            state_name="test_ckpt_rewind_corridor",
            config=config,
            master_seed=42,
        )
        state_id = state.id

        hb_pallets = uow.inventory.get_loading_units(state_id, StorageAreaType.HIGH_BAY_RESERVE)
        source_pallet = hb_pallets[0]
        pallet_item = uow.inventory.get_loading_unit_items(source_pallet.id)[0]
        pkv = uow.session.get(PackagingVersion, pallet_item.pkv_id)
        pkv.cases_per_layer = 6
        pkv.cases_per_pallet = 24
        pkv.layers_per_pallet = 4
        uow.inventory.save_packaging_version(pkv)
        pallet_item.case_quantity = 24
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
            cases_to_yield=6,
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
        pr.reserved_inbound_count += 6
        uow.inventory.save_storage_area(pr)

    engine = SCPEngine(state_id=state_id, config=config, db=db, auto_generate_pios=False)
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

    # 1. Run into active queuing timestamp t = 15.0
    engine.run_slice(15.0)
    assert round(engine.clock.sim_time, 6) == 15.0

    with db.unit_of_work() as uow:
        digest_15 = uow.states.compute_state_digest(state_id)
        tpos_15 = uow.orders.get_transport_orders(state_id)
        b_tpos_15 = [
            t for t in tpos_15
            if t.related_rpo_id == rpo.id and t.target_zone == StorageAreaType.PICKING_RESERVE.value
        ]
        assert len(b_tpos_15) == 6
        in_prog_15 = [t for t in b_tpos_15 if t.status == OrderStatus.IN_PROGRESS]
        waiting_15 = [t for t in b_tpos_15 if t.status == OrderStatus.WAITING_FOR_TRANSPORT]
        assert len(in_prog_15) == 2
        assert len(waiting_15) == 4
        snapshot_expected_lanes = {t.tpo_number: (t.status, t.lane_index) for t in b_tpos_15}

    # 2. Create checkpoint during active queuing
    ckpt = engine.create_checkpoint("ckpt_corridor_queuing_t15", CheckpointType.MANUAL)

    # 3. Run forward for another 60s (to t = 75.0) until all trays arrive at PICKING_RESERVE
    engine.run_slice(75.0)
    assert round(engine.clock.sim_time, 6) == 75.0

    with db.unit_of_work() as uow:
        digest_75_initial = uow.states.compute_state_digest(state_id)
        tpos_75 = uow.orders.get_transport_orders(state_id)
        b_tpos_75 = [
            t for t in tpos_75
            if t.related_rpo_id == rpo.id and t.target_zone == StorageAreaType.PICKING_RESERVE.value
        ]
        assert all(t.status == OrderStatus.COMPLETED for t in b_tpos_75)

    # 4. Rewind back to checkpoint at t = 15.0
    engine.revert_to_checkpoint(ckpt.id)
    assert round(engine.clock.sim_time, 6) == 15.0

    with db.unit_of_work() as uow:
        digest_reverted = uow.states.compute_state_digest(state_id)
        assert digest_reverted == digest_15
        tpos_restored = uow.orders.get_transport_orders(state_id)
        b_tpos_restored = [
            t for t in tpos_restored
            if t.related_rpo_id == rpo.id and t.target_zone == StorageAreaType.PICKING_RESERVE.value
        ]
        snapshot_restored_lanes = {t.tpo_number: (t.status, t.lane_index) for t in b_tpos_restored}
        assert snapshot_restored_lanes == snapshot_expected_lanes

    # 5. Run forward again to t = 75.0 and assert bit-for-bit digest equivalence
    engine.run_slice(75.0)
    assert round(engine.clock.sim_time, 6) == 75.0

    with db.unit_of_work() as uow:
        digest_75_replayed = uow.states.compute_state_digest(state_id)
        assert digest_75_replayed == digest_75_initial
