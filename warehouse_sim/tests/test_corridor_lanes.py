"""Comprehensive verification suite for corridor parallel lanes, queuing, 1 LU/lane invariants, and snapshot reconstruction."""

from __future__ import annotations

from uuid import UUID, uuid4
import pytest

from warehouse_sim.src.config_schema import load_warehouse_config
from warehouse_sim.src.database import DatabaseManager
from warehouse_sim.src.models import (
    CorridorId,
    LoadingAidType,
    LoadingUnit,
    LoadingUnitItem,
    LUStateType,
    MovementLog,
    OrderStatus,
    PackagingVersion,
    PickingOrder,
    PickingOrderLine,
    RepackingOrder,
    RepackingStation,
    StationType,
    StorageAreaType,
    TransportOrder,
)
from warehouse_sim.src.simulation.bootstrap import initialize_state_from_config
from warehouse_sim.src.simulation.clock import EventType, SimEvent
from warehouse_sim.src.simulation.engine import SCPEngine
from warehouse_sim.src.simulation.recorder import MovementRecorder


@pytest.fixture
def db() -> DatabaseManager:
    """Provides a fresh SQLite in-memory test database."""
    manager = DatabaseManager("sqlite:///:memory:")
    manager.create_db_and_tables()
    return manager


@pytest.fixture
def default_config():
    """Provides default warehouse config (corridor_b_paths=10, corridor_c_paths=4)."""
    cfg = load_warehouse_config("warehouse_sim/config/default_warehouse.yaml")
    return cfg


def test_corridor_b_capacity_and_queuing(db: DatabaseManager, default_config):
    """Corridor B strictly limits in-transit LUs to 3 lanes (2 robots + 1 worker), queues excess in FIFO order, and releases sequentially upon arrival."""
    default_config.stations.repacking_robot.count = 2
    default_config.stations.repacking_worker.count = 1
    default_config.transport.corridor_b_paths = 3
    assert default_config.corridor_b_paths == 3
    default_config.transport.repacking_to_picking_reserve_s = 15.0
    default_config.storage.picking_reserve_max_trays = 120

    with db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name="default",
            state_name="test_corridor_b_cap",
            config=default_config,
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

    engine = SCPEngine(state_id=state_id, config=default_config, db=db, auto_generate_pios=False)
    engine.events.clear()

    # Schedule depalletization layer complete at sim_time = 10.0
    layer_ev = SimEvent(
        sim_time=10.0,
        priority=30,
        sequence_id=1,
        event_type=EventType.RPO_LAYER_COMPLETE,
        entity_id=rpo.id,
        payload={"layer": 1},
    )
    engine.schedule_event(layer_ev)

    # 1. Run simulation up to exact sim_time of layer depalletization
    engine.run_slice(10.0)
    assert round(engine.clock.sim_time, 6) == 10.0

    with db.unit_of_work() as uow:
        tpos = uow.orders.get_transport_orders(state_id)
        b_tpos = [
            t for t in tpos
            if t.related_rpo_id == rpo.id and t.target_zone == StorageAreaType.PICKING_RESERVE.value
        ]
        assert len(b_tpos) == 6

        in_progress = [t for t in b_tpos if t.status == OrderStatus.IN_PROGRESS]
        waiting = [t for t in b_tpos if t.status == OrderStatus.WAITING_FOR_TRANSPORT]

        # Assert exactly 3 trays are in transit with distinct lane_index in {0, 1, 2}
        assert len(in_progress) == 3
        in_progress_lanes = {t.lane_index for t in in_progress}
        assert in_progress_lanes == {0, 1, 2}
        for t in in_progress:
            assert t.start_time == 10.0
            assert t.arrival_time == 25.0

        # Assert remaining 3 trays have status == WAITING_FOR_TRANSPORT with lane_index is None
        assert len(waiting) == 3
        for t in waiting:
            assert t.lane_index is None
            assert t.start_time is None
            assert t.arrival_time is None

    # 2. Advance simulation to arrival of the first 3 trays at PICKING_RESERVE (sim_time = 25.0)
    engine.run_slice(25.0)
    assert round(engine.clock.sim_time, 6) == 25.0

    with db.unit_of_work() as uow:
        tpos = uow.orders.get_transport_orders(state_id)
        b_tpos = [
            t for t in tpos
            if t.related_rpo_id == rpo.id and t.target_zone == StorageAreaType.PICKING_RESERVE.value
        ]
        completed = [t for t in b_tpos if t.status == OrderStatus.COMPLETED]
        in_progress_batch2 = [t for t in b_tpos if t.status == OrderStatus.IN_PROGRESS]
        waiting_batch2 = [t for t in b_tpos if t.status == OrderStatus.WAITING_FOR_TRANSPORT]

        # First 3 completed
        assert len(completed) == 3
        # Remaining 3 promoted to IN_PROGRESS with lanes {0, 1, 2} in deterministic order
        assert len(in_progress_batch2) == 3
        assert len(waiting_batch2) == 0
        assert {t.lane_index for t in in_progress_batch2} == {0, 1, 2}
        for t in in_progress_batch2:
            assert t.start_time == 25.0
            assert t.arrival_time == 40.0

    # 3. Advance simulation to completion (sim_time = 40.0) and verify all 6 trays are placed in PICKING_RESERVE
    engine.run_slice(40.0)
    assert round(engine.clock.sim_time, 6) == 40.0

    with db.unit_of_work() as uow:
        tpos = uow.orders.get_transport_orders(state_id)
        b_tpos = [
            t for t in tpos
            if t.related_rpo_id == rpo.id and t.target_zone == StorageAreaType.PICKING_RESERVE.value
        ]
        assert len(b_tpos) == 6
        assert all(t.status == OrderStatus.COMPLETED for t in b_tpos)

        reserve_lus = uow.inventory.get_loading_units(state_id, StorageAreaType.PICKING_RESERVE)
        tray_ids = {t.lu_id for t in b_tpos}
        res_tray_ids = {lu.id for lu in reserve_lus}
        assert tray_ids.issubset(res_tray_ids)
        for t in b_tpos:
            tray = uow.session.get(LoadingUnit, t.lu_id)
            assert tray.current_area_type == StorageAreaType.PICKING_RESERVE
            assert tray.in_transit_tpo_id is None
            assert tray.current_station_id is None


def test_corridor_c_capacity_and_queuing(db: DatabaseManager, default_config):
    """Corridor C strictly limits in-transit LUs to 2 lanes, queues excess, and releases sequentially upon arrival."""
    default_config.transport.corridor_c_paths = 2
    assert default_config.corridor_c_paths == 2
    default_config.transport.picking_reserve_to_picking_s = 10.0

    with db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name="default",
            state_name="test_corridor_c_cap",
            config=default_config,
            master_seed=42,
        )
        state_id = state.id

        items = uow.inventory.get_items(state_id)
        target_item = items[0]
        pkvs = uow.inventory.get_packaging_versions(state_id, target_item.id)
        target_pkv = pkvs[0]

        picking_stations = uow.stations.get_stations(state_id, StationType.PICKING)
        picking_station = picking_stations[0]

        loading_aids = uow.inventory.get_loading_aids(state_id)
        tray_aid = next(la for la in loading_aids if la.aid_type == LoadingAidType.TRAY)
        cubatures = uow.inventory.get_cubatures(state_id)
        tray_cub = next(c for c in cubatures if c.loading_aid_id == tray_aid.id)
        pallet_cub = next(c for c in cubatures if c.loading_aid_id != tray_aid.id)

        # Create picking order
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
            planned_finish_time=100.0,
            latest_finish_time=200.0,
            total_cases_required=4,
            total_cases_picked=0,
        )
        uow.orders.save_picking_order(pio)

        pol_id, pol_seq = uow.states.generate_deterministic_id(state, "POL")
        line = PickingOrderLine(
            id=pol_id,
            state_id=state_id,
            pio_id=pio.id,
            item_id=target_item.id,
            pkv_id=target_pkv.id,
            cases_required=4,
            cases_picked=0,
        )
        uow.orders.save_picking_order_line(line)

        # Stage 4 trays in PICKING_RESERVE
        trays = []
        for i in range(4):
            tid, tseq = uow.states.generate_deterministic_id(state, "TRY")
            tr = LoadingUnit(
                id=tid,
                state_id=state_id,
                lu_barcode=f"TRY-C-{tseq:06d}",
                loading_aid_id=tray_aid.id,
                cubature_id=tray_cub.id,
                current_area_type=StorageAreaType.PICKING_RESERVE,
            )
            uow.inventory.save_loading_unit(tr)
            trays.append(tr)

            lui_id, lui_seq = uow.states.generate_deterministic_id(state, "LUI")
            lui = LoadingUnitItem(
                id=lui_id,
                state_id=state_id,
                lu_id=tr.id,
                item_id=target_item.id,
                pkv_id=target_pkv.id,
                case_quantity=1,
                layer_quantity=0.25,
            )
            uow.inventory.save_loading_unit_item(lui)

        pr = uow.inventory.get_storage_area_by_type(state_id, StorageAreaType.PICKING_RESERVE)
        pr.current_units_count += 4
        uow.inventory.save_storage_area(pr)

    engine = SCPEngine(state_id=state_id, config=default_config, db=db, auto_generate_pios=False)
    engine.events.clear()

    # Create 4 TPOs for Corridor C with staggered release times
    tpos = []
    with db.unit_of_work() as uow:
        state = uow.states.get_by_id(state_id)
        for i, tr in enumerate(trays):
            t_id, t_seq = uow.states.generate_deterministic_id(state, "TPO")
            tpo = TransportOrder(
                id=t_id,
                state_id=state_id,
                tpo_number=f"TPO-C-{t_seq:06d}",
                status=OrderStatus.PLANNED,
                priority=20 + i,
                lu_id=tr.id,
                related_pio_id=pio.id,
                source_zone=StorageAreaType.PICKING_RESERVE.value,
                target_zone=picking_station.station_code,
                transit_duration_s=10.0,
                release_time=10.0 + i * 2.0,  # 10.0, 12.0, 14.0, 16.0
                start_time=None,
                arrival_time=None,
            )
            uow.orders.save_transport_order(tpo)
            tpos.append(tpo)

    # Dispatch first two TPOs at sim_time = 10.0 and 12.0
    with db.unit_of_work() as uow:
        state = uow.states.get_by_id(state_id)
        # Dispatch 0 at 10.0 -> IN_PROGRESS on lane 0, arrives at 20.0
        engine._dispatch_or_queue_corridor_tpo(uow, state, tpos[0], trays[0], CorridorId.CORRIDOR_C, 10.0)
        # Dispatch 1 at 12.0 -> IN_PROGRESS on lane 1, arrives at 22.0
        engine._dispatch_or_queue_corridor_tpo(uow, state, tpos[1], trays[1], CorridorId.CORRIDOR_C, 12.0)
        # Attempt dispatch 2 at 14.0 -> all lanes occupied -> WAITING_FOR_TRANSPORT
        engine._dispatch_or_queue_corridor_tpo(uow, state, tpos[2], trays[2], CorridorId.CORRIDOR_C, 14.0)
        # Attempt dispatch 3 at 16.0 -> all lanes occupied -> WAITING_FOR_TRANSPORT
        engine._dispatch_or_queue_corridor_tpo(uow, state, tpos[3], trays[3], CorridorId.CORRIDOR_C, 16.0)

    with db.unit_of_work() as uow:
        orders = [uow.session.get(TransportOrder, t.id) for t in tpos]
        assert orders[0].status == OrderStatus.IN_PROGRESS and orders[0].lane_index == 0
        assert orders[1].status == OrderStatus.IN_PROGRESS and orders[1].lane_index == 1
        assert orders[2].status == OrderStatus.WAITING_FOR_TRANSPORT and orders[2].lane_index is None
        assert orders[3].status == OrderStatus.WAITING_FOR_TRANSPORT and orders[3].lane_index is None

    # Advance simulation to arrival of TPO 0 at sim_time = 20.0
    engine.run_slice(20.0)
    assert round(engine.clock.sim_time, 6) == 20.0

    with db.unit_of_work() as uow:
        orders = [uow.session.get(TransportOrder, t.id) for t in tpos]
        assert orders[0].status == OrderStatus.COMPLETED
        assert orders[1].status == OrderStatus.IN_PROGRESS and orders[1].lane_index == 1
        # TPO 2 released into freed lane 0!
        assert orders[2].status == OrderStatus.IN_PROGRESS and orders[2].lane_index == 0
        assert orders[2].start_time == 20.0
        assert orders[2].arrival_time == 30.0
        # TPO 3 still waiting
        assert orders[3].status == OrderStatus.WAITING_FOR_TRANSPORT

    # Advance simulation to arrival of TPO 1 at sim_time = 22.0
    engine.run_slice(22.0)
    assert round(engine.clock.sim_time, 6) == 22.0

    with db.unit_of_work() as uow:
        orders = [uow.session.get(TransportOrder, t.id) for t in tpos]
        assert orders[1].status == OrderStatus.COMPLETED
        # TPO 3 released into freed lane 1!
        assert orders[3].status == OrderStatus.IN_PROGRESS and orders[3].lane_index == 1
        assert orders[3].start_time == 22.0
        assert orders[3].arrival_time == 32.0

    # Advance simulation to 35.0: all arrive at picking station
    engine.run_slice(35.0)
    with db.unit_of_work() as uow:
        orders = [uow.session.get(TransportOrder, t.id) for t in tpos]
        assert all(t.status == OrderStatus.COMPLETED for t in orders)


def test_corridor_lanes_1_lu_per_lane_invariant(db: DatabaseManager, default_config):
    """In a high throughput simulation scenario, verify at every event step and across all movement logs that exactly 1 LU occupies any lane at any time."""
    default_config.stations.repacking_robot.count = 2
    default_config.stations.repacking_worker.count = 1
    default_config.stations.picking_robot.count = 2
    default_config.transport.corridor_b_paths = 3
    default_config.transport.corridor_c_paths = 2
    assert default_config.corridor_b_paths == 3
    assert default_config.corridor_c_paths == 2
    default_config.pio_generator.planned_start_lead_time_s = 0.0
    default_config.pio_generator.order_arrival_interval_s = 10.0

    with db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name="default",
            state_name="test_lane_invariant",
            config=default_config,
            master_seed=42,
        )
        state_id = state.id

    engine = SCPEngine(state_id=state_id, config=default_config, db=db)

    # Step event by event up to sim_time = 200.0
    events_checked = 0
    while engine.events and engine.peek_event().sim_time <= 200.0:
        ev = engine.pop_event()
        engine.clock.sim_time = ev.sim_time
        with db.unit_of_work() as uow:
            engine.handle_event(ev, uow)
            events_checked += 1

            # Invariant check: No two active IN_PROGRESS TPOs can share the same lane_index
            tpos = uow.orders.get_transport_orders(state_id, status=OrderStatus.IN_PROGRESS)

            b_lanes = [
                t.lane_index for t in tpos
                if t.target_zone == StorageAreaType.PICKING_RESERVE.value and t.lane_index is not None
            ]
            c_lanes = [
                t.lane_index for t in tpos
                if t.source_zone == StorageAreaType.PICKING_RESERVE.value and t.lane_index is not None
            ]

            assert len(b_lanes) == len(set(b_lanes)), f"Corridor B duplicate lane {b_lanes} at t={ev.sim_time}"
            assert len(c_lanes) == len(set(c_lanes)), f"Corridor C duplicate lane {c_lanes} at t={ev.sim_time}"

            for lane in b_lanes:
                assert 0 <= lane < default_config.corridor_b_paths
            for lane in c_lanes:
                assert 0 <= lane < default_config.corridor_c_paths

    assert events_checked > 50, "Expected high event density checked during high throughput run"

    # MovementLog interval non-overlap check across full simulation history
    with db.unit_of_work() as uow:
        logs = uow.replay.get_movement_logs(state_id)
        for cid, cap in [(CorridorId.CORRIDOR_B, default_config.corridor_b_paths), (CorridorId.CORRIDOR_C, default_config.corridor_c_paths)]:
            corridor_logs = [
                l for l in logs
                if l.corridor_id == cid and l.state_type == LUStateType.IN_TRANSIT
            ]
            assert len(corridor_logs) > 0, f"Expected in-transit logs for {cid}"

            # Group by lane_index
            by_lane: dict[int, list[MovementLog]] = {}
            for l in corridor_logs:
                assert l.lane_index is not None, f"Log {l.id} missing lane_index"
                assert 0 <= l.lane_index < cap
                by_lane.setdefault(l.lane_index, []).append(l)

            # For each lane, intervals must never overlap
            for lane, lane_logs in by_lane.items():
                sorted_logs = sorted(lane_logs, key=lambda x: x.enter_sim_time)
                for i in range(len(sorted_logs) - 1):
                    current_log = sorted_logs[i]
                    next_log = sorted_logs[i + 1]
                    assert current_log.exit_sim_time is not None
                    assert current_log.exit_sim_time <= next_log.enter_sim_time, (
                        f"Overlap detected in {cid} lane {lane}: "
                        f"LU {current_log.lu_id} [{current_log.enter_sim_time}, {current_log.exit_sim_time}] "
                        f"overlaps LU {next_log.lu_id} [{next_log.enter_sim_time}, {next_log.exit_sim_time}]"
                    )


def test_corridor_c_paths_custom_override(db: DatabaseManager, default_config):
    """Configuring corridor_c_paths: 4 (overriding picking_robot.count == 2) provisions 4 lanes allowing 4 simultaneous transits before queuing."""
    default_config.stations.picking_robot.count = 2
    default_config.transport.corridor_c_paths = 4
    # Explicit override takes precedence over picking_robot count
    assert default_config.corridor_c_paths == 4
    default_config.transport.picking_reserve_to_picking_s = 10.0

    with db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name="default",
            state_name="test_corridor_c_override",
            config=default_config,
            master_seed=42,
        )
        state_id = state.id

        picking_stations = uow.stations.get_stations(state_id, StationType.PICKING)
        picking_station = picking_stations[0]

        loading_aids = uow.inventory.get_loading_aids(state_id)
        tray_aid = next(la for la in loading_aids if la.aid_type == LoadingAidType.TRAY)
        cubatures = uow.inventory.get_cubatures(state_id)
        tray_cub = next(c for c in cubatures if c.loading_aid_id == tray_aid.id)

        # Stage 5 trays in PICKING_RESERVE
        trays = []
        for i in range(5):
            tid, tseq = uow.states.generate_deterministic_id(state, "TRY")
            tr = LoadingUnit(
                id=tid,
                state_id=state_id,
                lu_barcode=f"TRY-C4-{tseq:06d}",
                loading_aid_id=tray_aid.id,
                cubature_id=tray_cub.id,
                current_area_type=StorageAreaType.PICKING_RESERVE,
            )
            uow.inventory.save_loading_unit(tr)
            trays.append(tr)

        pr = uow.inventory.get_storage_area_by_type(state_id, StorageAreaType.PICKING_RESERVE)
        pr.current_units_count += 5
        uow.inventory.save_storage_area(pr)

    engine = SCPEngine(state_id=state_id, config=default_config, db=db, auto_generate_pios=False)
    engine.events.clear()

    # Create 5 TPOs released simultaneously at sim_time = 10.0
    tpos = []
    with db.unit_of_work() as uow:
        state = uow.states.get_by_id(state_id)
        for i, tr in enumerate(trays):
            t_id, t_seq = uow.states.generate_deterministic_id(state, "TPO")
            tpo = TransportOrder(
                id=t_id,
                state_id=state_id,
                tpo_number=f"TPO-C4-{t_seq:06d}",
                status=OrderStatus.PLANNED,
                priority=20 + i,
                lu_id=tr.id,
                source_zone=StorageAreaType.PICKING_RESERVE.value,
                target_zone=picking_station.station_code,
                transit_duration_s=10.0,
                release_time=10.0,
                start_time=None,
                arrival_time=None,
            )
            uow.orders.save_transport_order(tpo)
            tpos.append(tpo)
            engine._dispatch_or_queue_corridor_tpo(uow, state, tpo, tr, CorridorId.CORRIDOR_C, 10.0)

    # Verify exactly 4 in progress on lanes {0, 1, 2, 3} and 1 waiting
    with db.unit_of_work() as uow:
        orders = [uow.session.get(TransportOrder, t.id) for t in tpos]
        in_progress = [t for t in orders if t.status == OrderStatus.IN_PROGRESS]
        waiting = [t for t in orders if t.status == OrderStatus.WAITING_FOR_TRANSPORT]

        assert len(in_progress) == 4
        assert {t.lane_index for t in in_progress} == {0, 1, 2, 3}
        assert len(waiting) == 1
        assert waiting[0].lane_index is None

    # Advance to arrival of the 4 TPOs at 20.0
    engine.run_slice(20.0)
    with db.unit_of_work() as uow:
        orders = [uow.session.get(TransportOrder, t.id) for t in tpos]
        completed = [t for t in orders if t.status == OrderStatus.COMPLETED]
        in_progress_5th = [t for t in orders if t.status == OrderStatus.IN_PROGRESS]
        assert len(completed) == 4
        assert len(in_progress_5th) == 1
        assert in_progress_5th[0].lane_index in {0, 1, 2, 3}


def test_corridor_b_paths_custom_override(db: DatabaseManager, default_config):
    """Configuring corridor_b_paths: 10 (overriding total_repacking_stations == 3) provisions 10 lanes allowing 10 simultaneous transits before queuing."""
    default_config.stations.repacking_robot.count = 2
    default_config.stations.repacking_worker.count = 1
    default_config.transport.corridor_b_paths = 10
    assert default_config.corridor_b_paths == 10
    default_config.transport.repacking_to_picking_reserve_s = 15.0

    with db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name="default",
            state_name="test_corridor_b_override",
            config=default_config,
            master_seed=42,
        )
        state_id = state.id

        repacking_stations = uow.stations.get_stations(state_id, StationType.REPACKING)
        repacking_station = repacking_stations[0]

        loading_aids = uow.inventory.get_loading_aids(state_id)
        tray_aid = next(la for la in loading_aids if la.aid_type == LoadingAidType.TRAY)
        cubatures = uow.inventory.get_cubatures(state_id)
        tray_cub = next(c for c in cubatures if c.loading_aid_id == tray_aid.id)

        trays = []
        for i in range(11):
            tid, tseq = uow.states.generate_deterministic_id(state, "TRY")
            tr = LoadingUnit(
                id=tid,
                state_id=state_id,
                lu_barcode=f"TRY-B10-{tseq:06d}",
                loading_aid_id=tray_aid.id,
                cubature_id=tray_cub.id,
                current_station_id=repacking_station.id,
            )
            uow.inventory.save_loading_unit(tr)
            trays.append(tr)

    engine = SCPEngine(state_id=state_id, config=default_config, db=db, auto_generate_pios=False)
    engine.events.clear()

    tpos = []
    with db.unit_of_work() as uow:
        state = uow.states.get_by_id(state_id)
        for i, tr in enumerate(trays):
            t_id, t_seq = uow.states.generate_deterministic_id(state, "TPO")
            tpo = TransportOrder(
                id=t_id,
                state_id=state_id,
                tpo_number=f"TPO-B10-{t_seq:06d}",
                status=OrderStatus.PLANNED,
                priority=20 + i,
                lu_id=tr.id,
                source_zone=repacking_station.station_code,
                target_zone=StorageAreaType.PICKING_RESERVE.value,
                transit_duration_s=15.0,
                release_time=10.0,
                start_time=None,
                arrival_time=None,
            )
            uow.orders.save_transport_order(tpo)
            tpos.append(tpo)
            engine._dispatch_or_queue_corridor_tpo(uow, state, tpo, tr, CorridorId.CORRIDOR_B, 10.0)

    recorder = MovementRecorder()
    with db.unit_of_work() as uow:
        orders = [uow.session.get(TransportOrder, t.id) for t in tpos]
        in_progress = [t for t in orders if t.status == OrderStatus.IN_PROGRESS]
        waiting = [t for t in orders if t.status == OrderStatus.WAITING_FOR_TRANSPORT]

        assert len(in_progress) == 10
        assert {t.lane_index for t in in_progress} == set(range(10))
        assert len(waiting) == 1
        assert waiting[0].lane_index is None

        snap = recorder.reconstruct_snapshot_at(uow, state_id, target_sim_time=15.0, mode="LIVE")
        corr_b = snap.corridors[CorridorId.CORRIDOR_B]
        assert corr_b.lane_count == 10
        assert corr_b.queued_count == 1

    engine.run_slice(25.0)
    with db.unit_of_work() as uow:
        orders = [uow.session.get(TransportOrder, t.id) for t in tpos]
        completed = [t for t in orders if t.status == OrderStatus.COMPLETED]
        in_progress_11th = [t for t in orders if t.status == OrderStatus.IN_PROGRESS]
        assert len(completed) == 10
        assert len(in_progress_11th) == 1
        assert in_progress_11th[0].lane_index in set(range(10))


def test_corridor_snapshot_reconstruction_with_lanes_and_queues(db: DatabaseManager, default_config):
    """During active queuing in Corridor B, MovementRecorder.reconstruct_snapshot_at carries lane_index on InTransitLU and get_corridor_queued_count returns exact queue depth."""
    default_config.stations.repacking_robot.count = 1
    default_config.stations.repacking_worker.count = 1
    default_config.transport.corridor_b_paths = 2
    assert default_config.corridor_b_paths == 2
    default_config.transport.repacking_to_picking_reserve_s = 15.0

    with db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name="default",
            state_name="test_snapshot_corridor",
            config=default_config,
            master_seed=42,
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

    engine = SCPEngine(state_id=state_id, config=default_config, db=db, auto_generate_pios=False)
    engine.events.clear()

    # Schedule depalletization layer complete at sim_time = 10.0
    layer_ev = SimEvent(
        sim_time=10.0,
        priority=30,
        sequence_id=1,
        event_type=EventType.RPO_LAYER_COMPLETE,
        entity_id=rpo.id,
        payload={"layer": 1},
    )
    engine.schedule_event(layer_ev)
    # Advance to T = 17.5 (midway through transit [10.0, 25.0], while queuing is active)
    engine.run_slice(17.5)
    assert round(engine.clock.sim_time, 6) == 17.5

    # At sim_time = 17.5: 2 trays in transit on lanes 0 and 1 (transit 10.0 to 25.0), 2 trays queued.
    recorder = MovementRecorder()
    with db.unit_of_work() as uow:
        # Check historical queue count before release
        assert recorder.get_corridor_queued_count(uow, state_id, CorridorId.CORRIDOR_B, target_sim_time=5.0) == 0

        # Check queue count at T = 17.5 (during active queuing)
        assert recorder.get_corridor_queued_count(uow, state_id, CorridorId.CORRIDOR_B, target_sim_time=17.5) == 2

        # Check live queue count
        assert recorder.get_corridor_queued_count(uow, state_id, CorridorId.CORRIDOR_B) == 2

        # Reconstruct snapshot at T = 17.5
        snapshot = recorder.reconstruct_snapshot_at(uow, state_id, target_sim_time=17.5)
        corr_b = snapshot.corridors[CorridorId.CORRIDOR_B]

        assert corr_b.active_transit_count == 2
        assert len(corr_b.in_transit_lus) == 2

        lane_indices = {lu.lane_index for lu in corr_b.in_transit_lus}
        assert lane_indices == {0, 1}

        for in_lu in corr_b.in_transit_lus:
            assert in_lu.lane_index is not None
            assert 0 <= in_lu.lane_index < 2
            assert in_lu.start_sim_time == 10.0
            assert in_lu.end_sim_time == 25.0
            assert pytest.approx(in_lu.progress, 0.01) == 0.5
