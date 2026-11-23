"""Tests for SCPEngine checkpointing, rewind mechanics, retention pruning, and determinism."""

import json
import pytest
from uuid import UUID

from warehouse_sim.src.config_schema import (
    ExactOrderLineSpec,
    ExactOrderSpec,
    PIOGeneratorConfig,
    WarehouseConfig,
    load_warehouse_config,
)
from warehouse_sim.src.database import DatabaseManager
from warehouse_sim.src.models import (
    CheckpointType,
    CorridorId,
    InvalidRewindTargetError,
    LoadingAidType,
    LoadingUnit,
    LoadingUnitItem,
    LUStateType,
    OrderStatus,
    PackagingVersion,
    PickingOrder,
    PickingOrderLine,
    RepackingOrder,
    SimulationRunStatus,
    StationType,
    StorageAreaType,
    TransportOrder,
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
    config.transport.corridor_b_paths = 2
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
    config.transport.corridor_b_paths = 2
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


def _seed_corridor_c_picking_batch(
    uow,
    state,
    tray_count: int,
) -> tuple[UUID, list[UUID], str]:
    """Seed an IN_PROGRESS PickingOrder and trays in PICKING_RESERVE for Corridor C tests."""
    state_id = state.id
    items = uow.inventory.get_items(state_id)
    target_item = items[0]
    target_pkv = uow.inventory.get_packaging_versions(state_id, target_item.id)[0]
    picking_station = uow.stations.get_stations(state_id, StationType.PICKING)[0]

    loading_aids = uow.inventory.get_loading_aids(state_id)
    tray_aid = next(la for la in loading_aids if la.aid_type == LoadingAidType.TRAY)
    cubatures = uow.inventory.get_cubatures(state_id)
    tray_cub = next(c for c in cubatures if c.loading_aid_id == tray_aid.id)
    pallet_cub = next(c for c in cubatures if c.loading_aid_id != tray_aid.id)

    pio_id, pio_seq = uow.states.generate_deterministic_id(state, "PIO")
    pio = PickingOrder(
        id=pio_id,
        state_id=state_id,
        pio_number=f"PIO-{pio_seq:06d}",
        status=OrderStatus.IN_PROGRESS,
        priority=20,
        target_station_id=picking_station.id,
        target_cubature_id=pallet_cub.id,
        planned_start_time=0.0,
        actual_start_time=0.0,
        planned_finish_time=120.0,
        latest_finish_time=240.0,
        total_cases_required=tray_count,
        total_cases_picked=0,
    )
    uow.orders.save_picking_order(pio)

    pol_id, _ = uow.states.generate_deterministic_id(state, "POL")
    uow.orders.save_picking_order_line(
        PickingOrderLine(
            id=pol_id,
            state_id=state_id,
            pio_id=pio.id,
            item_id=target_item.id,
            pkv_id=target_pkv.id,
            cases_required=tray_count,
            cases_picked=0,
        )
    )

    recorder = MovementRecorder()
    tray_ids: list[UUID] = []
    for _ in range(tray_count):
        tid, tseq = uow.states.generate_deterministic_id(state, "TRY")
        tray = LoadingUnit(
            id=tid,
            state_id=state_id,
            lu_barcode=f"TRY-C-{tseq:06d}",
            loading_aid_id=tray_aid.id,
            cubature_id=tray_cub.id,
            current_area_type=StorageAreaType.PICKING_RESERVE,
        )
        uow.inventory.save_loading_unit(tray)
        tray_ids.append(tray.id)

        lui_id, _ = uow.states.generate_deterministic_id(state, "LUI")
        uow.inventory.save_loading_unit_item(
            LoadingUnitItem(
                id=lui_id,
                state_id=state_id,
                lu_id=tray.id,
                item_id=target_item.id,
                pkv_id=target_pkv.id,
                case_quantity=1,
                layer_quantity=0.25,
            )
        )
        recorder.record_lu_storage_enter(uow, tray, StorageAreaType.PICKING_RESERVE, 0.0)

    pr = uow.inventory.get_storage_area_by_type(state_id, StorageAreaType.PICKING_RESERVE)
    if pr:
        pr.current_units_count += tray_count
        uow.inventory.save_storage_area(pr)

    return pio.id, tray_ids, picking_station.station_code


def _dispatch_corridor_c_tpos(
    engine: SCPEngine,
    db: DatabaseManager,
    state_id: UUID,
    pio_id: UUID,
    tray_ids: list[UUID],
    station_code: str,
    transit_duration_s: float,
    dispatch_time: float,
) -> list[UUID]:
    """Create and dispatch/queue Corridor C TransportOrders at dispatch_time."""
    tpo_ids: list[UUID] = []
    with db.unit_of_work() as uow:
        state = uow.states.get_by_id(state_id)
        for idx, tid in enumerate(tray_ids):
            tray = uow.session.get(LoadingUnit, tid)
            tpo_id, t_seq = uow.states.generate_deterministic_id(state, "TPO")
            tpo = TransportOrder(
                id=tpo_id,
                state_id=state_id,
                tpo_number=f"TPO-C-{t_seq:06d}",
                status=OrderStatus.PLANNED,
                priority=20 + idx,
                lu_id=tid,
                related_pio_id=pio_id,
                source_zone=StorageAreaType.PICKING_RESERVE.value,
                target_zone=station_code,
                transit_duration_s=transit_duration_s,
                release_time=dispatch_time + idx * 0.1,
                start_time=None,
                arrival_time=None,
            )
            uow.orders.save_transport_order(tpo)
            dispatched = engine._dispatch_or_queue_corridor_tpo(
                uow, state, tpo, tray, CorridorId.CORRIDOR_C, dispatch_time
            )
            if dispatched:
                pr = uow.inventory.get_storage_area_by_type(
                    state_id, StorageAreaType.PICKING_RESERVE
                )
                if pr:
                    pr.current_units_count = max(0, pr.current_units_count - 1)
                    uow.inventory.save_storage_area(pr)
            tpo_ids.append(tpo.id)
    return tpo_ids


def test_corridor_c_queuing_checkpoint_and_rewind():
    """Verify Corridor C queuing checkpoint/rewind restores digests, lane assignments, FIFO queue, and pruned MovementLogs."""
    config = load_warehouse_config("warehouse_sim/config/default_warehouse.yaml")
    config.transport.corridor_c_paths = 2
    config.transport.picking_reserve_to_picking_s = 12.0
    assert config.corridor_c_paths == 2

    db = DatabaseManager("sqlite:///:memory:")
    db.create_db_and_tables()

    with db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name="default",
            state_name="test_ckpt_rewind_corridor_c",
            config=config,
            master_seed=42,
        )
        state_id = state.id
        pio_id, tray_ids, picking_station_code = _seed_corridor_c_picking_batch(
            uow, state, tray_count=6
        )

    engine = SCPEngine(state_id=state_id, config=config, db=db, auto_generate_pios=False)
    engine.events.clear()

    engine.run_slice(10.0)
    assert round(engine.clock.sim_time, 6) == 10.0

    _dispatch_corridor_c_tpos(
        engine=engine,
        db=db,
        state_id=state_id,
        pio_id=pio_id,
        tray_ids=tray_ids,
        station_code=picking_station_code,
        transit_duration_s=12.0,
        dispatch_time=10.0,
    )

    engine.run_slice(15.0)
    assert round(engine.clock.sim_time, 6) == 15.0

    recorder = MovementRecorder()
    with db.unit_of_work() as uow:
        digest_15 = uow.states.compute_state_digest(state_id)
        c_tpos_15 = sorted(
            [
                t
                for t in uow.orders.get_transport_orders(state_id)
                if t.related_pio_id == pio_id
                and t.source_zone == StorageAreaType.PICKING_RESERVE.value
            ],
            key=lambda t: (t.release_time or 0.0, t.priority, t.tpo_number),
        )
        assert len(c_tpos_15) == 6
        in_prog_15 = [t for t in c_tpos_15 if t.status == OrderStatus.IN_PROGRESS]
        waiting_15 = [t for t in c_tpos_15 if t.status == OrderStatus.WAITING_FOR_TRANSPORT]
        assert len(in_prog_15) == 2
        assert {t.lane_index for t in in_prog_15} == {0, 1}
        assert len(waiting_15) == 4
        assert all(t.lane_index is None for t in waiting_15)
        expected_tpo_state_15 = {t.tpo_number: (t.status, t.lane_index) for t in c_tpos_15}
        expected_fifo_15 = [t.tpo_number for t in waiting_15]

        snap_15 = recorder.reconstruct_snapshot_at(uow, state_id, 15.0, mode="LIVE")
        corr_c_15 = snap_15.corridors[CorridorId.CORRIDOR_C]
        assert corr_c_15.lane_count == 2
        assert corr_c_15.queued_count == 4
        assert len(corr_c_15.queued_lus) == 4
        assert [q.tpo_number for q in corr_c_15.queued_lus] == expected_fifo_15
        assert {lu.lane_index for lu in corr_c_15.in_transit_lus} == {0, 1}

    ckpt = engine.create_checkpoint("ckpt_corridor_c_t15", CheckpointType.MANUAL)

    engine.run_slice(75.0)
    assert round(engine.clock.sim_time, 6) == 75.0

    with db.unit_of_work() as uow:
        digest_75_initial = uow.states.compute_state_digest(state_id)
        c_tpos_75 = [
            t
            for t in uow.orders.get_transport_orders(state_id)
            if t.related_pio_id == pio_id
            and t.source_zone == StorageAreaType.PICKING_RESERVE.value
        ]
        assert len(c_tpos_75) == 6
        assert all(t.status == OrderStatus.COMPLETED for t in c_tpos_75)

    engine.revert_to_checkpoint(ckpt.id)
    assert round(engine.clock.sim_time, 6) == 15.0

    with db.unit_of_work() as uow:
        assert uow.states.compute_state_digest(state_id) == digest_15
        c_tpos_restored = sorted(
            [
                t
                for t in uow.orders.get_transport_orders(state_id)
                if t.related_pio_id == pio_id
                and t.source_zone == StorageAreaType.PICKING_RESERVE.value
            ],
            key=lambda t: (t.release_time or 0.0, t.priority, t.tpo_number),
        )
        assert {
            t.tpo_number: (t.status, t.lane_index) for t in c_tpos_restored
        } == expected_tpo_state_15
        restored_fifo = [
            t.tpo_number
            for t in c_tpos_restored
            if t.status == OrderStatus.WAITING_FOR_TRANSPORT
        ]
        assert restored_fifo == expected_fifo_15

        logs_after_rewind = uow.replay.get_movement_logs(state_id)
        assert all(ml.enter_sim_time <= 15.0 for ml in logs_after_rewind)
        tray_id_set = set(tray_ids)
        open_tray_logs = [
            ml
            for ml in logs_after_rewind
            if ml.lu_id in tray_id_set
            and (
                ml.state_type == LUStateType.IN_TRANSIT
                or (ml.state_type == LUStateType.IN_STORAGE and ml.exit_sim_time is None)
            )
        ]
        assert len(open_tray_logs) == 6
        assert all(ml.exit_sim_time is None for ml in open_tray_logs)

        snap_restored = recorder.reconstruct_snapshot_at(uow, state_id, 15.0, mode="LIVE")
        corr_c_restored = snap_restored.corridors[CorridorId.CORRIDOR_C]
        assert corr_c_restored.lane_count == 2
        assert corr_c_restored.queued_count == 4
        assert len(corr_c_restored.queued_lus) == 4
        assert [q.tpo_number for q in corr_c_restored.queued_lus] == expected_fifo_15
        assert {lu.lane_index for lu in corr_c_restored.in_transit_lus} == {0, 1}

    engine.run_slice(75.0)
    assert round(engine.clock.sim_time, 6) == 75.0

    with db.unit_of_work() as uow:
        assert uow.states.compute_state_digest(state_id) == digest_75_initial


def test_corridor_b_and_c_concurrent_queuing_rewind():
    """Verify concurrent Corridor B and C queuing rewind via rewind_to_time preserves exact state and forward digests."""
    config = load_warehouse_config("warehouse_sim/config/default_warehouse.yaml")
    config.stations.repacking_robot.count = 1
    config.stations.repacking_worker.count = 1
    config.stations.picking_robot.count = 2
    config.transport.corridor_b_paths = 2
    config.transport.corridor_c_paths = 2
    config.transport.repacking_to_picking_reserve_s = 15.0
    config.transport.picking_reserve_to_picking_s = 15.0
    assert config.corridor_b_paths == 2
    assert config.corridor_c_paths == 2

    db = DatabaseManager("sqlite:///:memory:")
    db.create_db_and_tables()

    with db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name="default",
            state_name="test_ckpt_rewind_concurrent_bc",
            config=config,
            master_seed=42,
        )
        state_id = state.id

        # Seed active Corridor B repacking order yielding 4 trays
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

        repack_station = uow.stations.get_stations(state_id, StationType.REPACKING)[0]
        source_pallet.current_station_id = repack_station.id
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
            target_station_id=repack_station.id,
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
            latest_finish_time=120.0,
        )
        uow.orders.save_repacking_order(rpo)

        pr = uow.inventory.get_storage_area_by_type(state_id, StorageAreaType.PICKING_RESERVE)
        if pr:
            pr.reserved_inbound_count += 4
            uow.inventory.save_storage_area(pr)

        # Seed active Corridor C picking batch of 4 trays
        pio_id, tray_ids, picking_station_code = _seed_corridor_c_picking_batch(
            uow, state, tray_count=4
        )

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

    engine.run_slice(10.0)
    assert round(engine.clock.sim_time, 6) == 10.0

    _dispatch_corridor_c_tpos(
        engine=engine,
        db=db,
        state_id=state_id,
        pio_id=pio_id,
        tray_ids=tray_ids,
        station_code=picking_station_code,
        transit_duration_s=15.0,
        dispatch_time=10.0,
    )

    engine.run_slice(15.0)
    assert round(engine.clock.sim_time, 6) == 15.0

    recorder = MovementRecorder()
    with db.unit_of_work() as uow:
        digest_15 = uow.states.compute_state_digest(state_id)
        snap_15 = recorder.reconstruct_snapshot_at(uow, state_id, 15.0, mode="LIVE")
        corr_b_15 = snap_15.corridors[CorridorId.CORRIDOR_B]
        corr_c_15 = snap_15.corridors[CorridorId.CORRIDOR_C]
        assert corr_b_15.lane_count == 2
        assert corr_b_15.active_transit_count == 2
        assert corr_b_15.queued_count == 2
        assert {lu.lane_index for lu in corr_b_15.in_transit_lus} == {0, 1}
        assert corr_c_15.lane_count == 2
        assert corr_c_15.active_transit_count == 2
        assert corr_c_15.queued_count == 2
        assert {lu.lane_index for lu in corr_c_15.in_transit_lus} == {0, 1}

    engine.create_checkpoint("ckpt_concurrent_bc_t15", CheckpointType.MANUAL)

    engine.run_slice(80.0)
    assert round(engine.clock.sim_time, 6) == 80.0

    with db.unit_of_work() as uow:
        digest_80_initial = uow.states.compute_state_digest(state_id)
        all_tpos_80 = uow.orders.get_transport_orders(state_id)
        b_tpos_80 = [
            t
            for t in all_tpos_80
            if t.related_rpo_id == rpo.id
            and t.target_zone == StorageAreaType.PICKING_RESERVE.value
        ]
        c_tpos_80 = [
            t
            for t in all_tpos_80
            if t.related_pio_id == pio_id
            and t.source_zone == StorageAreaType.PICKING_RESERVE.value
        ]
        assert len(b_tpos_80) == 4 and all(t.status == OrderStatus.COMPLETED for t in b_tpos_80)
        assert len(c_tpos_80) == 4 and all(t.status == OrderStatus.COMPLETED for t in c_tpos_80)

    engine.rewind_to_time(15.0)
    assert round(engine.clock.sim_time, 6) == 15.0

    with db.unit_of_work() as uow:
        assert uow.states.compute_state_digest(state_id) == digest_15
        snap_rewound = recorder.reconstruct_snapshot_at(uow, state_id, 15.0, mode="LIVE")
        corr_b_rew = snap_rewound.corridors[CorridorId.CORRIDOR_B]
        corr_c_rew = snap_rewound.corridors[CorridorId.CORRIDOR_C]
        assert corr_b_rew.lane_count == 2
        assert corr_b_rew.active_transit_count == 2
        assert corr_b_rew.queued_count == 2
        assert {lu.lane_index for lu in corr_b_rew.in_transit_lus} == {0, 1}
        assert corr_c_rew.lane_count == 2
        assert corr_c_rew.active_transit_count == 2
        assert corr_c_rew.queued_count == 2
        assert {lu.lane_index for lu in corr_c_rew.in_transit_lus} == {0, 1}

    engine.run_slice(80.0)
    assert round(engine.clock.sim_time, 6) == 80.0

    with db.unit_of_work() as uow:
        assert uow.states.compute_state_digest(state_id) == digest_80_initial


def test_checkpoint_revert_determinism_after_live_pio_update(test_db, small_config):
    """Checkpoint & revert_to_checkpoint preserves exact_queue cursor, pio_config_json, pending wave, and replay digest."""
    with test_db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name="default",
            state_name="ckpt_live_pio_update",
            config=small_config,
            master_seed=42,
        )
        state_id = state.id

    engine = SCPEngine(state_id, small_config, test_db)
    engine.run_slice(10.0)

    wave0 = [ExactOrderSpec(lines=[ExactOrderLineSpec(item_number="SKU-1001", cases_needed=2)])]
    wave1 = [ExactOrderSpec(lines=[ExactOrderLineSpec(item_number="SKU-1002", cases_needed=3)])]
    wave2 = [ExactOrderSpec(lines=[ExactOrderLineSpec(item_number="SKU-1003", cases_needed=1)])]

    queue_cfg = engine.config.pio_generator.model_copy(
        update={
            "auto_mode": "exact_queue",
            "exact_wave_queue": [wave0, wave1, wave2],
            "queue_exhausted_behavior": "stop",
            "order_arrival_interval_s": 35.0,
        }
    )
    engine.update_pio_config(queue_cfg)

    # Run to t=50.0 -> consumes wave0 at t=45.0 (cursor=1), schedules next wave at t=80.0
    engine.run_slice(50.0)

    # Change interval at t=50.0 -> pending wave moves to t=95.0 while mid-queue (cursor=1)
    updated_cfg_50 = engine.config.pio_generator.model_copy(
        update={"order_arrival_interval_s": 45.0}
    )
    engine.update_pio_config(updated_cfg_50)

    ckpt_50 = engine.create_checkpoint("ckpt_exact_queue_t50", CheckpointType.MANUAL)
    with test_db.unit_of_work() as uow:
        st_50 = uow.states.get_by_id(state_id)
        digest_50 = uow.states.compute_state_digest(state_id)
        pio_config_json_50 = st_50.pio_config_json
        cursor_50 = st_50.exact_wave_cursor
        assert cursor_50 == 1
    pending_wave_50 = next(
        ev for ev in engine.events if ev.event_type == EventType.PIO_WAVE_ARRIVAL
    )
    assert pending_wave_50.sim_time == 95.0

    # Advance to t=200.0 (consumes wave1 at 95.0 and wave2 at 140.0, exhausts & stops)
    engine.run_slice(200.0)
    assert engine.auto_generate_pios is False
    with test_db.unit_of_work() as uow:
        digest_200_initial = uow.states.compute_state_digest(state_id)
        assert uow.states.get_by_id(state_id).exact_wave_cursor == 3

    # Revert to t=50.0 checkpoint and confirm exact config, cursor, heap, and digest parity
    restored = engine.revert_to_checkpoint(ckpt_50.id)
    assert restored.pio_config_json == pio_config_json_50
    assert restored.exact_wave_cursor == cursor_50 == 1
    assert engine.auto_generate_pios is True
    assert engine.config.pio_generator == PIOGeneratorConfig.model_validate_json(pio_config_json_50)

    reverted_waves = [ev for ev in engine.events if ev.event_type == EventType.PIO_WAVE_ARRIVAL]
    assert len(reverted_waves) == 1
    assert reverted_waves[0] == pending_wave_50

    with test_db.unit_of_work() as uow:
        assert uow.states.compute_state_digest(state_id) == digest_50

    # Re-advance to t=200.0 and assert bit-for-bit identical digest
    engine.run_slice(200.0)
    with test_db.unit_of_work() as uow:
        assert uow.states.compute_state_digest(state_id) == digest_200_initial


def test_rewind_to_time_determinism_under_exact_queue_and_interval_change():
    """rewind_to_time replay under exact_queue + interval change matches fresh forward run bit-for-bit."""
    cfg_template = load_warehouse_config("warehouse_sim/config/default_warehouse.yaml")
    cfg_template.pio_generator.order_arrival_interval_s = 60.0
    cfg_template.clock.scheduler_tick_interval_sim_s = 30.0
    cfg_template.clock.enable_auto_checkpoints = False

    wave0 = [ExactOrderSpec(lines=[ExactOrderLineSpec(item_number="SKU-1001", cases_needed=2)])]
    wave1 = [ExactOrderSpec(lines=[ExactOrderLineSpec(item_number="SKU-1002", cases_needed=2)])]
    wave2 = [ExactOrderSpec(lines=[ExactOrderLineSpec(item_number="SKU-1003", cases_needed=1)])]

    def build_engine(name: str):
        db = DatabaseManager("sqlite:///:memory:")
        db.create_db_and_tables()
        cfg = cfg_template.model_copy(deep=True)
        with db.unit_of_work() as uow:
            st = initialize_state_from_config(
                uow=uow,
                profile_name="default",
                state_name=name,
                config=cfg,
                master_seed=101,
            )
            sid = st.id
        eng = SCPEngine(sid, cfg, db)
        return db, sid, eng

    db_fwd, sid_fwd, eng_fwd = build_engine("forward_run")
    db_rew, sid_rew, eng_rew = build_engine("rewind_run")

    for eng in (eng_fwd, eng_rew):
        eng.run_slice(40.0)
        new_pio = eng.config.pio_generator.model_copy(
            update={
                "auto_mode": "exact_queue",
                "exact_wave_queue": [wave0, wave1, wave2],
                "queue_exhausted_behavior": "fallback_statistical",
                "order_arrival_interval_s": 35.0,
            }
        )
        eng.update_pio_config(new_pio)

    # Checkpoint at t=40.0 on rewind engine, run forward to t=200.0, then rewind_to_time(120.0)
    eng_rew.create_checkpoint("ckpt_t40", CheckpointType.MANUAL)
    eng_rew.run_slice(200.0)
    eng_rew.rewind_to_time(120.0)

    # Fresh forward run directly to t=120.0
    eng_fwd.run_slice(120.0)

    with db_fwd.unit_of_work() as uow_f, db_rew.unit_of_work() as uow_r:
        digest_fwd = uow_f.states.compute_state_digest(sid_fwd)
        digest_rew = uow_r.states.compute_state_digest(sid_rew)
        st_fwd = uow_f.states.get_by_id(sid_fwd)
        st_rew = uow_r.states.get_by_id(sid_rew)
        assert digest_rew == digest_fwd
        assert st_rew.pio_config_json == st_fwd.pio_config_json
        assert st_rew.exact_wave_cursor == st_fwd.exact_wave_cursor == 2
        assert eng_rew.config.pio_generator == eng_fwd.config.pio_generator
        assert eng_rew.auto_generate_pios == eng_fwd.auto_generate_pios
        assert eng_rew.events == eng_fwd.events


def test_restart_from_genesis_restores_initial_pio_config_and_cursor(test_db, small_config):
    """restart_from_genesis restores GENESIS pio_config_json and exact_wave_cursor=0 after live mutations."""
    small_config.pio_generator = small_config.pio_generator.model_copy(
        update={
            "auto_mode": "statistical",
            "order_arrival_interval_s": 60.0,
        }
    )

    with test_db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name="default",
            state_name="genesis_pio_reset",
            config=small_config,
            master_seed=77,
        )
        state_id = state.id
        genesis_digest = uow.states.compute_state_digest(state_id)
        genesis_pio_json = state.pio_config_json

    engine = SCPEngine(state_id, small_config, test_db)
    engine.run_slice(50.0)

    wave0 = [ExactOrderSpec(lines=[ExactOrderLineSpec(item_number="SKU-1001", cases_needed=2)])]
    wave1 = [ExactOrderSpec(lines=[ExactOrderLineSpec(item_number="SKU-1002", cases_needed=2)])]
    mutated_pio = engine.config.pio_generator.model_copy(
        update={
            "auto_mode": "exact_queue",
            "exact_wave_queue": [wave0, wave1],
            "queue_exhausted_behavior": "stop",
            "order_arrival_interval_s": 25.0,
        }
    )
    engine.update_pio_config(mutated_pio)
    engine.run_slice(200.0)

    assert engine.auto_generate_pios is False
    with test_db.unit_of_work() as uow:
        mid_state = uow.states.get_by_id(state_id)
        assert mid_state.exact_wave_cursor == 2
        assert json.loads(mid_state.pio_config_json)["auto_mode"] == "exact_queue"

    reset_state = engine.restart_from_genesis()
    assert reset_state.exact_wave_cursor == 0
    assert reset_state.pio_config_json == genesis_pio_json
    assert engine.auto_generate_pios is True
    assert engine.config.pio_generator.auto_mode == "statistical"
    assert engine.config.pio_generator.order_arrival_interval_s == 60.0

    with test_db.unit_of_work() as uow:
        assert uow.states.compute_state_digest(state_id) == genesis_digest
