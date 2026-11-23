"""Unit and integration tests for SCPEngine: event heap, recurring triggers, and DB synchronization."""

from __future__ import annotations

import json
from uuid import UUID, uuid4

import pytest

from warehouse_sim.src.config_schema import (
    ConfigValidationError,
    ExactOrderLineSpec,
    ExactOrderSpec,
    PIOGeneratorConfig,
    load_warehouse_config,
)
from warehouse_sim.src.database import DatabaseManager
from warehouse_sim.src.models import (
    CorridorId,
    LoadingAidType,
    LoadingUnit,
    LoadingUnitItem,
    OrderStatus,
    PackagingVersion,
    PickingOrder,
    PickingOrderLine,
    RepackingOrder,
    RepackingStation,
    SimulationEventRecord,
    StationType,
    StorageAreaType,
    TransportOrder,
    UnknownPIOStrategyError,
)
from warehouse_sim.src.simulation.bootstrap import initialize_state_from_config
from warehouse_sim.src.simulation.clock import EventType, SimEvent
from warehouse_sim.src.simulation.engine import EngineBatchSummary, SCPEngine


@pytest.fixture
def db() -> DatabaseManager:
    manager = DatabaseManager("sqlite:///:memory:")
    manager.create_db_and_tables()
    return manager


@pytest.fixture
def default_config():
    return load_warehouse_config("warehouse_sim/config/default_warehouse.yaml")


def test_event_heap_initialization(db: DatabaseManager, default_config):
    """Verify SCPEngine initializes min-heap from database events in strict priority order."""
    with db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name="default",
            state_name="active_test",
            config=default_config,
            master_seed=42,
        )

    engine = SCPEngine(state_id=state.id, config=default_config, db=db)

    # All events loaded must be SimEvent with valid EventType
    assert len(engine.events) > 0
    valid_types = set(EventType)
    for ev in engine.events:
        assert isinstance(ev, SimEvent)
        assert ev.event_type in valid_types

    # First event should be PIO_WAVE_ARRIVAL at t=0.0
    first_ev = engine.peek_event()
    assert first_ev is not None
    assert first_ev.sim_time == 0.0
    assert first_ev.event_type == EventType.PIO_WAVE_ARRIVAL

    # Popping should maintain total ordering (sim_time, priority, sequence_id)
    popped = []
    while engine.events:
        popped.append(engine.pop_event())

    for i in range(len(popped) - 1):
        a, b = popped[i], popped[i + 1]
        assert (a.sim_time, a.priority, a.sequence_id) <= (b.sim_time, b.priority, b.sequence_id)


def test_event_heap_db_sync_audit_preservation(db: DatabaseManager, default_config):
    """Verify _sync_heap_to_db replaces pending heap records but strictly preserves PIO_BATCH_GENERATED and checkpoint map records."""
    with db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name="default",
            state_name="active_test",
            config=default_config,
            master_seed=42,
        )

        # Inject an audit record and a checkpoint ID map record
        audit_rec = SimulationEventRecord(
            state_id=state.id,
            sequence_id=9999,
            sim_time=0.0,
            priority=10,
            event_type="PIO_BATCH_GENERATED",
            payload_json=json.dumps({"orders_generated": 5}),
        )
        uow.session.add(audit_rec)

        map_rec = SimulationEventRecord(
            state_id=state.id,
            sequence_id=0,
            sim_time=0.0,
            priority=0,
            event_type="_CHECKPOINT_ID_MAP",
            payload_json=json.dumps({"old_uuid": "new_uuid"}),
        )
        uow.session.add(map_rec)
        uow.session.flush()

    engine = SCPEngine(state_id=state.id, config=default_config, db=db)

    # Modify the in-memory heap
    custom_event = SimEvent(
        sim_time=12.5,
        priority=30,
        sequence_id=101,
        event_type=EventType.TPO_ARRIVAL,
        entity_id=uuid4(),
    )
    engine.schedule_event(custom_event)

    with db.unit_of_work() as uow:
        engine._sync_heap_to_db(uow)

    # Verify database contents
    with db.unit_of_work() as uow:
        all_records = uow.states.get_events(state.id)
        event_types = [r.event_type for r in all_records]

        # Audit records MUST be preserved
        assert "PIO_BATCH_GENERATED" in event_types
        assert "_CHECKPOINT_ID_MAP" in event_types

        # New scheduled event MUST be present
        tpo_records = [r for r in all_records if r.event_type == EventType.TPO_ARRIVAL.value]
        assert len(tpo_records) == 1
        assert tpo_records[0].sim_time == 12.5
        assert tpo_records[0].sequence_id == 101


def test_recurring_events_pio_wave_arrival(db: DatabaseManager, default_config):
    """Verify PIO_WAVE_ARRIVAL handler generates orders, advances time, and schedules next wave."""
    with db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name="default",
            state_name="active_test",
            config=default_config,
            master_seed=42,
        )

    engine = SCPEngine(state_id=state.id, config=default_config, db=db)

    wave_ev = engine.pop_event()
    assert wave_ev.event_type == EventType.PIO_WAVE_ARRIVAL
    assert wave_ev.sim_time == 0.0

    with db.unit_of_work() as uow:
        engine._handle_pio_wave_arrival(wave_ev, uow)

    # Verify orders were generated in DB
    with db.unit_of_work() as uow:
        orders = uow.orders.get_picking_orders(state.id)
        assert len(orders) > 0
        state_after = uow.states.get_by_id(state.id)
        assert state_after.sim_time == 0.0

    # Verify next wave is scheduled at t = 0 + order_arrival_interval_s
    next_wave = next((ev for ev in engine.events if ev.event_type == EventType.PIO_WAVE_ARRIVAL), None)
    assert next_wave is not None
    assert next_wave.sim_time == round(default_config.pio_generator.order_arrival_interval_s, 6)
    assert next_wave.priority == 10


def test_recurring_events_scheduler_tick(db: DatabaseManager, default_config):
    """Verify SCHEDULER_TICK handler runs scheduler, schedules TPO arrivals, and schedules next tick."""
    with db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name="default",
            state_name="active_test",
            config=default_config,
            master_seed=42,
        )

    engine = SCPEngine(state_id=state.id, config=default_config, db=db)

    # First generate a wave of orders so scheduler has work to do
    wave_ev = engine.pop_event()
    with db.unit_of_work() as uow:
        engine._handle_pio_wave_arrival(wave_ev, uow)

    tick_ev = SimEvent(
        sim_time=30.0,
        priority=50,
        sequence_id=200,
        event_type=EventType.SCHEDULER_TICK,
    )

    with db.unit_of_work() as uow:
        engine._handle_scheduler_tick(tick_ev, uow)

    # Verify next scheduler tick is scheduled at 30.0 + scheduler_tick_interval_sim_s
    next_tick = next((ev for ev in engine.events if ev.event_type == EventType.SCHEDULER_TICK and ev.sim_time > 30.0), None)
    assert next_tick is not None
    expected_tick_time = round(30.0 + default_config.clock.scheduler_tick_interval_sim_s, 6)
    assert next_tick.sim_time == expected_tick_time

    # If any TPOs were dispatched, TPO_ARRIVAL events should be scheduled in the heap
    with db.unit_of_work() as uow:
        dispatched_tpos = uow.orders.get_transport_orders(state.id, OrderStatus.IN_PROGRESS)
        if dispatched_tpos:
            tpo_arrival_events = [ev for ev in engine.events if ev.event_type == EventType.TPO_ARRIVAL]
            assert len(tpo_arrival_events) == len(dispatched_tpos)


def test_material_flow_1_layer_repacking(db: DatabaseManager, default_config):
    """Verify 1-layer repacking depalletizes 6 cases into Picking Reserve trays and returns 18-case pallet."""
    with db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name="default",
            state_name="active_test",
            config=default_config,
            master_seed=42,
        )
        # Find a pallet in High Bay and configure to 24 cases (4 layers of 6)
        hb_pallets = uow.inventory.get_loading_units(state.id, StorageAreaType.HIGH_BAY_RESERVE)
        source_pallet = hb_pallets[0]
        pallet_item = uow.inventory.get_loading_unit_items(source_pallet.id)[0]
        pkv = uow.session.get(PackagingVersion, pallet_item.pkv_id)
        pkv.cases_per_layer = 6
        pkv.layers_per_pallet = 4
        pkv.cases_per_pallet = 24
        uow.inventory.save_packaging_version(pkv)
        pallet_item.case_quantity = 24
        pallet_item.layer_quantity = 4.0
        uow.inventory.save_loading_unit_item(pallet_item)

        # Target repacking station
        stations = uow.stations.get_stations(state.id, StationType.REPACKING)
        station = stations[0]

        # Tray loading aid and cubature
        loading_aids = uow.inventory.get_loading_aids(state.id)
        tray_aid = next(la for la in loading_aids if la.aid_type == LoadingAidType.TRAY)
        cubatures = uow.inventory.get_cubatures(state.id)
        tray_cub = next(c for c in cubatures if c.loading_aid_id == tray_aid.id)

        # Create RPO for 1 layer
        rpo_id, rpo_seq = uow.states.generate_deterministic_id(state, "RPO")
        rpo = RepackingOrder(
            id=rpo_id,
            state_id=state.id,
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
            status=OrderStatus.RELEASED,
            planned_start_time=10.0,
            estimated_duration=40.0,
            planned_finish_time=50.0,
            latest_finish_time=100.0,
        )
        uow.orders.save_repacking_order(rpo)

        # Dispatch inbound TPO
        tpo_id, tpo_seq = uow.states.generate_deterministic_id(state, "TPO")
        tpo = TransportOrder(
            id=tpo_id,
            state_id=state.id,
            tpo_number=f"TPO-{tpo_seq:06d}",
            lu_id=source_pallet.id,
            related_rpo_id=rpo.id,
            source_zone=StorageAreaType.HIGH_BAY_RESERVE.value,
            target_zone=station.station_code,
            priority=20,
            transit_duration_s=15.0,
            status=OrderStatus.IN_PROGRESS,
            release_time=0.0,
            start_time=0.0,
            arrival_time=15.0,
        )
        uow.orders.save_transport_order(tpo)
        source_pallet.current_area_type = None
        source_pallet.in_transit_tpo_id = tpo.id
        uow.inventory.save_loading_unit(source_pallet)

        pr = uow.inventory.get_storage_area_by_type(state.id, StorageAreaType.PICKING_RESERVE)
        initial_trays = len(uow.inventory.get_loading_units(state.id, StorageAreaType.PICKING_RESERVE))
        initial_units = pr.current_units_count
        pr.reserved_inbound_count += 6
        uow.inventory.save_storage_area(pr)

    engine = SCPEngine(state_id=state.id, config=default_config, db=db, auto_generate_pios=False)
    # Clear initial bootstrap events to focus strictly on our repacking flow
    engine.events.clear()

    # Schedule arrival of source pallet at repacking station
    engine.schedule_event(
        SimEvent(
            sim_time=15.0,
            priority=20,
            sequence_id=1,
            event_type=EventType.TPO_ARRIVAL,
            entity_id=tpo.id,
        )
    )

    # Run slice until repacking and all returns complete (15s transit + 25s layer + 15s return = ~55s)
    summary = engine.run_slice(100.0)

    assert summary.events_processed >= 8  # TPO arrival, RPO layer, 6 tray TPO arrivals, 1 return TPO arrival
    assert summary.pallets_depalletized == 1

    with db.unit_of_work() as uow:
        # Verify 6 trays in Picking Reserve
        trays = uow.inventory.get_loading_units(state.id, StorageAreaType.PICKING_RESERVE)
        assert len(trays) == initial_trays + 6
        for t in trays[-6:]:
            items = uow.inventory.get_loading_unit_items(t.id)
            assert len(items) == 1
            assert items[0].case_quantity == 1

        pr = uow.inventory.get_storage_area_by_type(state.id, StorageAreaType.PICKING_RESERVE)
        assert pr.current_units_count == initial_units + 6
        assert pr.reserved_inbound_count == 0

        # Verify source pallet returned to High Bay with 18 cases
        reloaded_pallet = uow.session.get(LoadingUnit, source_pallet.id)
        assert reloaded_pallet is not None
        assert reloaded_pallet.current_area_type == StorageAreaType.HIGH_BAY_RESERVE
        reloaded_items = uow.inventory.get_loading_unit_items(source_pallet.id)
        assert len(reloaded_items) == 1
        assert reloaded_items[0].case_quantity == 18

        # Station freed
        st = uow.session.get(RepackingStation, station.id)
        assert st.is_busy is False
        assert st.active_order_id is None


def test_material_flow_full_pallet_repacking(db: DatabaseManager, default_config):
    """Verify repacking last layer decommissions empty source pallet and items cleanly."""
    with db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name="default",
            state_name="active_test",
            config=default_config,
            master_seed=42,
        )
        hb_pallets = uow.inventory.get_loading_units(state.id, StorageAreaType.HIGH_BAY_RESERVE)
        source_pallet = hb_pallets[0]
        pallet_item = uow.inventory.get_loading_unit_items(source_pallet.id)[0]
        pkv = uow.session.get(PackagingVersion, pallet_item.pkv_id)
        pkv.cases_per_layer = 6
        pkv.layers_per_pallet = 1
        pkv.cases_per_pallet = 6
        uow.inventory.save_packaging_version(pkv)
        # Set pallet to exactly 1 layer (6 cases)
        pallet_item.case_quantity = 6
        pallet_item.layer_quantity = 1.0
        uow.inventory.save_loading_unit_item(pallet_item)

        stations = uow.stations.get_stations(state.id, StationType.REPACKING)
        station = stations[0]

        loading_aids = uow.inventory.get_loading_aids(state.id)
        tray_aid = next(la for la in loading_aids if la.aid_type == LoadingAidType.TRAY)
        cubatures = uow.inventory.get_cubatures(state.id)
        tray_cub = next(c for c in cubatures if c.loading_aid_id == tray_aid.id)

        rpo_id, rpo_seq = uow.states.generate_deterministic_id(state, "RPO")
        rpo = RepackingOrder(
            id=rpo_id,
            state_id=state.id,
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
            status=OrderStatus.RELEASED,
            planned_start_time=10.0,
            estimated_duration=40.0,
            planned_finish_time=50.0,
            latest_finish_time=100.0,
        )
        uow.orders.save_repacking_order(rpo)

        tpo_id, tpo_seq = uow.states.generate_deterministic_id(state, "TPO")
        tpo = TransportOrder(
            id=tpo_id,
            state_id=state.id,
            tpo_number=f"TPO-{tpo_seq:06d}",
            lu_id=source_pallet.id,
            related_rpo_id=rpo.id,
            source_zone=StorageAreaType.HIGH_BAY_RESERVE.value,
            target_zone=station.station_code,
            priority=20,
            transit_duration_s=15.0,
            status=OrderStatus.IN_PROGRESS,
            release_time=0.0,
            start_time=0.0,
            arrival_time=15.0,
        )
        uow.orders.save_transport_order(tpo)
        source_pallet.current_area_type = None
        source_pallet.in_transit_tpo_id = tpo.id
        uow.inventory.save_loading_unit(source_pallet)

        pr = uow.inventory.get_storage_area_by_type(state.id, StorageAreaType.PICKING_RESERVE)
        initial_trays = len(uow.inventory.get_loading_units(state.id, StorageAreaType.PICKING_RESERVE))
        pr.reserved_inbound_count += 6
        uow.inventory.save_storage_area(pr)

    engine = SCPEngine(state_id=state.id, config=default_config, db=db, auto_generate_pios=False)
    engine.events.clear()

    engine.schedule_event(
        SimEvent(
            sim_time=15.0,
            priority=20,
            sequence_id=1,
            event_type=EventType.TPO_ARRIVAL,
            entity_id=tpo.id,
        )
    )

    summary = engine.run_slice(100.0)

    assert summary.pallets_depalletized == 1

    with db.unit_of_work() as uow:
        # Empty pallet and items must be completely deleted
        deleted_pallet = uow.session.get(LoadingUnit, source_pallet.id)
        assert deleted_pallet is None
        remaining_items = uow.inventory.get_loading_unit_items(source_pallet.id)
        assert len(remaining_items) == 0

        # Trays in Picking Reserve
        trays = uow.inventory.get_loading_units(state.id, StorageAreaType.PICKING_RESERVE)
        assert len(trays) == initial_trays + 6


def test_material_flow_picking_execution(db: DatabaseManager, default_config):
    """Verify picking execution transports trays to robot, picks cases, and delivers pallet to Shipping Buffer."""
    with db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name="default",
            state_name="active_test",
            config=default_config,
            master_seed=42,
        )
        items = uow.inventory.get_items(state.id)
        target_item = items[0]
        pkvs = uow.inventory.get_packaging_versions(state.id, target_item.id)
        target_pkv = pkvs[0]

        # Station for picking
        picking_stations = uow.stations.get_stations(state.id, StationType.PICKING)
        picking_robot = picking_stations[0]

        # Tray loading aid and cubature
        loading_aids = uow.inventory.get_loading_aids(state.id)
        tray_aid = next(la for la in loading_aids if la.aid_type == LoadingAidType.TRAY)
        pallet_aid = next(la for la in loading_aids if la.aid_type == LoadingAidType.PALLET)
        cubatures = uow.inventory.get_cubatures(state.id)
        tray_cub = next(c for c in cubatures if c.loading_aid_id == tray_aid.id)
        pallet_cub = next(c for c in cubatures if c.loading_aid_id == pallet_aid.id)

        # Create a PIO requiring 2 cases
        pio_id, pio_seq = uow.states.generate_deterministic_id(state, "PIO")
        pio = PickingOrder(
            id=pio_id,
            state_id=state.id,
            pio_number=f"PIO-{pio_seq:06d}",
            target_station_id=picking_robot.id,
            target_cubature_id=pallet_cub.id,
            status=OrderStatus.IN_PROGRESS,
            total_cases_required=2,
            total_cases_picked=0,
            planned_start_time=10.0,
            estimated_duration=30.0,
            planned_finish_time=40.0,
            latest_finish_time=100.0,
        )
        uow.orders.save_picking_order(pio)

        line_id, pol_seq = uow.states.generate_deterministic_id(state, "POL")
        line = PickingOrderLine(
            id=line_id,
            state_id=state.id,
            pio_id=pio.id,
            item_id=target_item.id,
            pkv_id=target_pkv.id,
            cases_required=2,
            cases_allocated_in_reserve=2,
            cases_picked=0,
            sequence_index=0,
        )
        uow.orders.save_picking_order_line(line)

        # Create 2 trays in PICKING_RESERVE allocated to pio
        tray1_id, t1_seq = uow.states.generate_deterministic_id(state, "TRY")
        tray1 = LoadingUnit(
            id=tray1_id,
            state_id=state.id,
            lu_barcode=f"TRY-{t1_seq:06d}",
            loading_aid_id=tray_aid.id,
            cubature_id=tray_cub.id,
            current_area_type=StorageAreaType.PICKING_RESERVE,
            allocated_to_order_id=pio.id,
        )
        uow.inventory.save_loading_unit(tray1)
        lui1 = LoadingUnitItem(
            state_id=state.id,
            lu_id=tray1.id,
            item_id=target_item.id,
            pkv_id=target_pkv.id,
            case_quantity=1,
            layer_quantity=0.1,
        )
        uow.inventory.save_loading_unit_item(lui1)

        tray2_id, t2_seq = uow.states.generate_deterministic_id(state, "TRY")
        tray2 = LoadingUnit(
            id=tray2_id,
            state_id=state.id,
            lu_barcode=f"TRY-{t2_seq:06d}",
            loading_aid_id=tray_aid.id,
            cubature_id=tray_cub.id,
            current_area_type=StorageAreaType.PICKING_RESERVE,
            allocated_to_order_id=pio.id,
        )
        uow.inventory.save_loading_unit(tray2)
        lui2 = LoadingUnitItem(
            state_id=state.id,
            lu_id=tray2.id,
            item_id=target_item.id,
            pkv_id=target_pkv.id,
            case_quantity=1,
            layer_quantity=0.1,
        )
        uow.inventory.save_loading_unit_item(lui2)

        pr = uow.inventory.get_storage_area_by_type(state.id, StorageAreaType.PICKING_RESERVE)
        pr.current_units_count += 2
        uow.inventory.save_storage_area(pr)

        picking_robot.is_busy = True
        picking_robot.active_order_id = pio.id
        uow.stations.save_station(picking_robot)

        # Dispatch first tray from PICKING_RESERVE to picking station
        tpo_id, tpo_seq = uow.states.generate_deterministic_id(state, "TPO")
        tpo = TransportOrder(
            id=tpo_id,
            state_id=state.id,
            tpo_number=f"TPO-{tpo_seq:06d}",
            lu_id=tray1.id,
            related_pio_id=pio.id,
            source_zone=StorageAreaType.PICKING_RESERVE.value,
            target_zone=picking_robot.station_code,
            priority=30,
            transit_duration_s=10.0,
            status=OrderStatus.IN_PROGRESS,
            release_time=10.0,
            start_time=10.0,
            arrival_time=20.0,
        )
        uow.orders.save_transport_order(tpo)
        tray1.current_area_type = None
        tray1.in_transit_tpo_id = tpo.id
        uow.inventory.save_loading_unit(tray1)
        pr.current_units_count -= 1
        uow.inventory.save_storage_area(pr)

    engine = SCPEngine(state_id=state.id, config=default_config, db=db, auto_generate_pios=False)
    engine.events.clear()

    # Schedule arrival of tray 1
    engine.schedule_event(
        SimEvent(
            sim_time=20.0,
            priority=20,
            sequence_id=1,
            event_type=EventType.TPO_ARRIVAL,
            entity_id=tpo.id,
        )
    )

    # Run slice until entire order is picked, completed, and shipped (~20s + 1.2s pick + 10s transit + 1.2s pick + 20s transit = ~55s)
    summary = engine.run_slice(200.0)

    assert summary.cases_picked == 2
    assert summary.orders_completed == 1

    with db.unit_of_work() as uow:
        # PIO completed
        reloaded_pio = uow.session.get(PickingOrder, pio.id)
        assert reloaded_pio.status == OrderStatus.COMPLETED
        assert reloaded_pio.total_cases_picked == 2
        assert reloaded_pio.outbound_lu_id is not None

        # Trays consumed and deleted
        assert uow.session.get(LoadingUnit, tray1.id) is None
        assert uow.session.get(LoadingUnit, tray2.id) is None

        # Outbound pallet in Shipping Buffer
        outbound_pallet = uow.session.get(LoadingUnit, reloaded_pio.outbound_lu_id)
        assert outbound_pallet is not None
        assert outbound_pallet.current_area_type == StorageAreaType.SHIPPING_BUFFER

        shipping_buffer = uow.inventory.get_storage_area_by_type(state.id, StorageAreaType.SHIPPING_BUFFER)
        assert shipping_buffer.current_units_count >= 1

        # Picking robot freed
        st = uow.session.get(RepackingStation, picking_robot.id)
        assert st.is_busy is False
        assert st.active_order_id is None


def test_picking_reserve_capacity_bounds(db: DatabaseManager, default_config):
    """Verify that throughout end-to-end simulation execution, Picking Reserve never breaches max capacity."""
    with db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name="default",
            state_name="active_test",
            config=default_config,
            master_seed=42,
        )

    engine = SCPEngine(state_id=state.id, config=default_config, db=db, auto_generate_pios=True)

    # Run simulation for 300 simulation seconds
    summary = engine.run_slice(300.0)

    assert summary.events_processed > 0

    with db.unit_of_work() as uow:
        pr = uow.inventory.get_storage_area_by_type(state.id, StorageAreaType.PICKING_RESERVE)
        max_trays = default_config.storage.picking_reserve_max_trays
        assert pr.current_units_count <= max_trays
        assert pr.current_units_count + pr.reserved_inbound_count <= max_trays


def test_corridor_b_parallel_lane_allocation_and_queuing(db: DatabaseManager, default_config):
    """Verify Corridor B enforces lane limit, queues excess TPOs as WAITING_FOR_TRANSPORT, and releases lanes on TPO_ARRIVAL."""
    # Ensure corridor_b_paths is 2
    default_config.stations.repacking_robot.count = 1
    default_config.stations.repacking_worker.count = 1
    default_config.transport.corridor_b_paths = 2
    assert default_config.corridor_b_paths == 2

    with db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name="default",
            state_name="lane_test_b",
            config=default_config,
            master_seed=42,
        )
        hb_pallets = uow.inventory.get_loading_units(state.id, StorageAreaType.HIGH_BAY_RESERVE)
        source_pallet = hb_pallets[0]
        pallet_item = uow.inventory.get_loading_unit_items(source_pallet.id)[0]
        pkv = uow.session.get(PackagingVersion, pallet_item.pkv_id)
        pkv.cases_per_layer = 4  # 4 cases depalletized in one layer
        pkv.layers_per_pallet = 4
        pkv.cases_per_pallet = 16
        uow.inventory.save_packaging_version(pkv)
        pallet_item.case_quantity = 16
        pallet_item.layer_quantity = 4.0
        uow.inventory.save_loading_unit_item(pallet_item)

        stations = uow.stations.get_stations(state.id, StationType.REPACKING)
        station = stations[0]
        source_pallet.current_station_id = station.id
        source_pallet.current_area_type = None
        uow.inventory.save_loading_unit(source_pallet)

        loading_aids = uow.inventory.get_loading_aids(state.id)
        tray_aid = next(la for la in loading_aids if la.aid_type == LoadingAidType.TRAY)
        cubatures = uow.inventory.get_cubatures(state.id)
        tray_cub = next(c for c in cubatures if c.loading_aid_id == tray_aid.id)

        rpo_id, rpo_seq = uow.states.generate_deterministic_id(state, "RPO")
        rpo = RepackingOrder(
            id=rpo_id,
            state_id=state.id,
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

        pr = uow.inventory.get_storage_area_by_type(state.id, StorageAreaType.PICKING_RESERVE)
        pr.reserved_inbound_count += 4
        uow.inventory.save_storage_area(pr)

    engine = SCPEngine(state_id=state.id, config=default_config, db=db, auto_generate_pios=False)
    engine.events.clear()

    # Trigger layer completion at sim_time=25.0
    layer_event = SimEvent(
        sim_time=25.0,
        priority=30,
        sequence_id=1,
        event_type=EventType.RPO_LAYER_COMPLETE,
        entity_id=rpo.id,
        payload={"layer": 1},
    )
    with db.unit_of_work() as uow:
        engine._handle_rpo_layer_complete(layer_event, uow)

    with db.unit_of_work() as uow:
        tpos = uow.orders.get_transport_orders(state.id)
        corridor_b_tpos = [
            t for t in tpos
            if t.related_rpo_id == rpo.id and t.target_zone == StorageAreaType.PICKING_RESERVE.value
        ]
        assert len(corridor_b_tpos) == 4

        # Exactly 2 should be IN_PROGRESS, and 2 should be WAITING_FOR_TRANSPORT
        in_progress = [t for t in corridor_b_tpos if t.status == OrderStatus.IN_PROGRESS]
        waiting = [t for t in corridor_b_tpos if t.status == OrderStatus.WAITING_FOR_TRANSPORT]
        assert len(in_progress) == 2
        assert len(waiting) == 2

        # In-progress TPOs must occupy distinct lanes {0, 1}
        lanes = {t.lane_index for t in in_progress}
        assert lanes == {0, 1}

        # Waiting TPOs must have lane_index=None
        for t in waiting:
            assert t.lane_index is None
            assert t.start_time is None
            assert t.arrival_time is None
            tray = uow.session.get(LoadingUnit, t.lu_id)
            assert tray.current_station_id == station.id

    initial_in_progress_ids = {t.id for t in in_progress}
    # Now simulate arrival of the first in-progress TPO
    first_arriving = sorted(in_progress, key=lambda t: t.arrival_time)[0]
    arrival_event = SimEvent(
        sim_time=first_arriving.arrival_time,
        priority=20,
        sequence_id=2,
        event_type=EventType.TPO_ARRIVAL,
        entity_id=first_arriving.id,
    )
    with db.unit_of_work() as uow:
        engine._handle_tpo_arrival(arrival_event, uow)

    # After arrival, one waiting TPO should have been promoted to IN_PROGRESS on the freed lane
    with db.unit_of_work() as uow:
        tpos = uow.orders.get_transport_orders(state.id)
        corridor_b_tpos = [
            t for t in tpos
            if t.related_rpo_id == rpo.id and t.target_zone == StorageAreaType.PICKING_RESERVE.value
        ]
        completed = [t for t in corridor_b_tpos if t.status == OrderStatus.COMPLETED]
        in_progress = [t for t in corridor_b_tpos if t.status == OrderStatus.IN_PROGRESS]
        waiting = [t for t in corridor_b_tpos if t.status == OrderStatus.WAITING_FOR_TRANSPORT]

        assert len(completed) == 1
        assert len(in_progress) == 2
        assert len(waiting) == 1

        # The newly promoted TPO should have taken the freed lane
        newly_promoted = [t for t in in_progress if t.id not in initial_in_progress_ids]
        assert len(newly_promoted) == 1
        assert newly_promoted[0].lane_index == first_arriving.lane_index
        assert newly_promoted[0].start_time == first_arriving.arrival_time


def test_corridor_c_parallel_lane_allocation_and_fifo_release(db: DatabaseManager, default_config):
    """Verify Corridor C enforces lane capacity and releases lanes in strict deterministic FIFO order."""
    # Override corridor_c_paths to 1 to strictly enforce sequential lane usage
    default_config.transport.corridor_c_paths = 1
    assert default_config.corridor_c_paths == 1

    with db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name="default",
            state_name="lane_test_c",
            config=default_config,
            master_seed=42,
        )
        items = uow.inventory.get_items(state.id)
        target_item = items[0]
        pkvs = uow.inventory.get_packaging_versions(state.id, target_item.id)
        target_pkv = pkvs[0]

        picking_stations = uow.stations.get_stations(state.id, StationType.PICKING)
        picking_robot = picking_stations[0]

        loading_aids = uow.inventory.get_loading_aids(state.id)
        tray_aid = next(la for la in loading_aids if la.aid_type == LoadingAidType.TRAY)
        cubatures = uow.inventory.get_cubatures(state.id)
        tray_cub = next(c for c in cubatures if c.loading_aid_id == tray_aid.id)

        # Create 3 trays in PICKING_RESERVE
        trays = []
        for i in range(3):
            tid, tseq = uow.states.generate_deterministic_id(state, "TRY")
            tr = LoadingUnit(
                id=tid,
                state_id=state.id,
                lu_barcode=f"TRY-C-{tseq:06d}",
                loading_aid_id=tray_aid.id,
                cubature_id=tray_cub.id,
                current_area_type=StorageAreaType.PICKING_RESERVE,
            )
            uow.inventory.save_loading_unit(tr)
            trays.append(tr)

        pr = uow.inventory.get_storage_area_by_type(state.id, StorageAreaType.PICKING_RESERVE)
        pr.current_units_count += 3
        uow.inventory.save_storage_area(pr)

    engine = SCPEngine(state_id=state.id, config=default_config, db=db, auto_generate_pios=False)
    engine.events.clear()

    # Dispatch 3 TPOs for Corridor C at sim_time=10.0
    with db.unit_of_work() as uow:
        tpos = []
        for i, tr in enumerate(trays):
            t_id, t_seq = uow.states.generate_deterministic_id(state, "TPO")
            tpo = TransportOrder(
                id=t_id,
                state_id=state.id,
                tpo_number=f"TPO-C-{t_seq:06d}",
                status=OrderStatus.PLANNED,
                priority=20 + i,
                lu_id=tr.id,
                source_zone=StorageAreaType.PICKING_RESERVE.value,
                target_zone=picking_robot.station_code,
                transit_duration_s=10.0,
                release_time=10.0 + i * 0.1,  # strictly distinct release_time for FIFO check
                start_time=None,
                arrival_time=None,
            )
            uow.orders.save_transport_order(tpo)
            tpos.append(tpo)
            engine._dispatch_or_queue_corridor_tpo(
                uow, state, tpo, tr, CorridorId.CORRIDOR_C, 10.0
            )

    with db.unit_of_work() as uow:
        all_c_tpos = [uow.session.get(TransportOrder, t.id) for t in tpos]
        assert all_c_tpos[0].status == OrderStatus.IN_PROGRESS
        assert all_c_tpos[0].lane_index == 0
        assert all_c_tpos[1].status == OrderStatus.WAITING_FOR_TRANSPORT
        assert all_c_tpos[2].status == OrderStatus.WAITING_FOR_TRANSPORT

    # Complete the first TPO arrival at sim_time=20.0
    arrival_ev = SimEvent(
        sim_time=20.0,
        priority=20,
        sequence_id=10,
        event_type=EventType.TPO_ARRIVAL,
        entity_id=tpos[0].id,
    )
    with db.unit_of_work() as uow:
        engine._handle_tpo_arrival(arrival_ev, uow)

    # After arrival, tpos[1] (earlier release_time) should be promoted next
    with db.unit_of_work() as uow:
        all_c_tpos = [uow.session.get(TransportOrder, t.id) for t in tpos]
        assert all_c_tpos[0].status == OrderStatus.COMPLETED
        assert all_c_tpos[1].status == OrderStatus.IN_PROGRESS
        assert all_c_tpos[1].lane_index == 0
        assert all_c_tpos[1].start_time == 20.0
        assert all_c_tpos[2].status == OrderStatus.WAITING_FOR_TRANSPORT


def test_update_pio_config_toggle_no_duplicate_waves(db: DatabaseManager, default_config):
    """Toggling auto_generate_pios ON/OFF/ON leaves zero or exactly one PIO_WAVE_ARRIVAL across heap and DB."""
    with db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name="default",
            state_name="toggle_waves",
            config=default_config,
            master_seed=42,
        )

    engine = SCPEngine(state_id=state.id, config=default_config, db=db)
    engine.run_slice(30.0)

    # Initially 1 pending PIO_WAVE_ARRIVAL at t=180.0
    assert sum(1 for ev in engine.events if ev.event_type == EventType.PIO_WAVE_ARRIVAL) == 1

    # Toggle ON -> OFF
    off_cfg = engine.config.pio_generator.model_copy(update={"auto_generate_pios": False})
    st_off = engine.update_pio_config(off_cfg)
    assert engine.auto_generate_pios is False
    assert PIOGeneratorConfig.model_validate_json(st_off.pio_config_json).auto_generate_pios is False
    assert sum(1 for ev in engine.events if ev.event_type == EventType.PIO_WAVE_ARRIVAL) == 0
    with db.unit_of_work() as uow:
        db_waves = [
            r for r in uow.states.get_events(state.id)
            if r.event_type == EventType.PIO_WAVE_ARRIVAL.value
        ]
        assert db_waves == []

    # Toggle OFF -> ON
    on_cfg = engine.config.pio_generator.model_copy(
        update={"auto_generate_pios": True, "order_arrival_interval_s": 50.0}
    )
    st_on = engine.update_pio_config(on_cfg)
    assert engine.auto_generate_pios is True
    assert PIOGeneratorConfig.model_validate_json(st_on.pio_config_json).auto_generate_pios is True
    heap_waves = [ev for ev in engine.events if ev.event_type == EventType.PIO_WAVE_ARRIVAL]
    assert len(heap_waves) == 1
    assert heap_waves[0].sim_time == 80.0
    with db.unit_of_work() as uow:
        db_waves = [
            r for r in uow.states.get_events(state.id)
            if r.event_type == EventType.PIO_WAVE_ARRIVAL.value
        ]
        assert len(db_waves) == 1
        assert db_waves[0].sim_time == 80.0

    # Repeated ON -> ON -> OFF -> ON toggles never duplicate PIO_WAVE_ARRIVAL
    engine.update_pio_config(on_cfg.model_copy(update={"order_arrival_interval_s": 65.0}))
    assert sum(1 for ev in engine.events if ev.event_type == EventType.PIO_WAVE_ARRIVAL) == 1
    engine.update_pio_config(off_cfg)
    assert sum(1 for ev in engine.events if ev.event_type == EventType.PIO_WAVE_ARRIVAL) == 0
    engine.update_pio_config(on_cfg.model_copy(update={"order_arrival_interval_s": 40.0}))
    heap_waves_final = [ev for ev in engine.events if ev.event_type == EventType.PIO_WAVE_ARRIVAL]
    assert len(heap_waves_final) == 1
    assert heap_waves_final[0].sim_time == 70.0
    with db.unit_of_work() as uow:
        db_waves_final = [
            r for r in uow.states.get_events(state.id)
            if r.event_type == EventType.PIO_WAVE_ARRIVAL.value
        ]
        assert len(db_waves_final) == 1
        assert db_waves_final[0].sim_time == 70.0


def test_update_pio_config_interval_rescheduling_and_due_wave_preservation(
    db: DatabaseManager, default_config
):
    """Rescheduling interval preserves due t=0.0 wave at t=0.0 and updates future waves + hours_of_supply."""
    with db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name="default",
            state_name="reschedule_interval",
            config=default_config,
            master_seed=42,
        )
        initial_hos = state.hours_of_supply

    engine = SCPEngine(state_id=state.id, config=default_config, db=db)

    # At t=0.0, initial PIO_WAVE_ARRIVAL is due at sim_time=0.0 (not > now), so updating keeps it at 0.0
    cfg_at_t0 = engine.config.pio_generator.model_copy(update={"order_arrival_interval_s": 90.0})
    engine.update_pio_config(cfg_at_t0)
    waves_at_t0 = [ev for ev in engine.events if ev.event_type == EventType.PIO_WAVE_ARRIVAL]
    assert len(waves_at_t0) == 1
    assert waves_at_t0[0].sim_time == 0.0

    # Reset back to 180.0 and advance to t=30.0 (fires t=0.0 wave and schedules next wave at 180.0)
    engine.update_pio_config(default_config.pio_generator.model_copy(update={"order_arrival_interval_s": 180.0}))
    engine.run_slice(30.0)
    assert round(engine.clock.sim_time, 6) == 30.0
    with db.unit_of_work() as uow:
        hos_at_30 = uow.states.get_by_id(state.id).hours_of_supply

    # Change interval from 180.0 to 45.0 at sim_time=30.0 -> single pending wave moves to 75.0
    cfg_45 = engine.config.pio_generator.model_copy(update={"order_arrival_interval_s": 45.0})
    updated_state = engine.update_pio_config(cfg_45)
    heap_waves = [ev for ev in engine.events if ev.event_type == EventType.PIO_WAVE_ARRIVAL]
    assert len(heap_waves) == 1
    assert heap_waves[0].sim_time == 75.0
    assert updated_state.hours_of_supply < hos_at_30
    assert initial_hos > updated_state.hours_of_supply

    with db.unit_of_work() as uow:
        db_waves = [
            r for r in uow.states.get_events(state.id)
            if r.event_type == EventType.PIO_WAVE_ARRIVAL.value
        ]
        assert len(db_waves) == 1
        assert db_waves[0].sim_time == 75.0


def test_engine_exact_repeat_wave_mode_end_to_end(db: DatabaseManager, default_config):
    """auto_mode='exact_repeat' produces identical exact SKU/case orders across multiple waves."""
    template = [
        ExactOrderSpec(
            lines=[
                ExactOrderLineSpec(item_number="SKU-1001", cases_needed=2),
                ExactOrderLineSpec(item_number="SKU-1002", cases_needed=3),
            ]
        )
    ]
    default_config.pio_generator = default_config.pio_generator.model_copy(
        update={
            "order_arrival_interval_s": 60.0,
            "auto_mode": "exact_repeat",
            "exact_orders": template,
        }
    )

    with db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name="default",
            state_name="exact_repeat_e2e",
            config=default_config,
            master_seed=42,
        )

    engine = SCPEngine(state_id=state.id, config=default_config, db=db)
    # Waves arrive at t=0.0, 60.0, 120.0
    engine.run_slice(130.0)

    with db.unit_of_work() as uow:
        orders = sorted(uow.orders.get_picking_orders(state.id), key=lambda o: o.pio_number)
        assert len(orders) == 3
        items_by_id = {it.id: it.item_number for it in uow.inventory.get_items(state.id)}
        for order in orders:
            lines = uow.orders.get_picking_order_lines(order.id)
            spec_pairs = sorted((items_by_id[ln.item_id], ln.cases_required) for ln in lines)
            assert spec_pairs == [("SKU-1001", 2), ("SKU-1002", 3)]
            assert order.total_cases_required == 5


def test_engine_exact_queue_stop_mode_exhaustion(db: DatabaseManager, default_config):
    """auto_mode='exact_queue' with 'stop' advances cursor, disables auto_generate_pios, and emits no further waves."""
    wave0 = [ExactOrderSpec(lines=[ExactOrderLineSpec(item_number="SKU-1001", cases_needed=2)])]
    wave1 = [ExactOrderSpec(lines=[ExactOrderLineSpec(item_number="SKU-1002", cases_needed=4)])]
    default_config.pio_generator = default_config.pio_generator.model_copy(
        update={
            "order_arrival_interval_s": 60.0,
            "auto_mode": "exact_queue",
            "exact_wave_queue": [wave0, wave1],
            "queue_exhausted_behavior": "stop",
        }
    )

    with db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name="default",
            state_name="exact_queue_stop",
            config=default_config,
            master_seed=42,
        )

    engine = SCPEngine(state_id=state.id, config=default_config, db=db)

    # Wave 0 at t=0.0
    engine.run_slice(10.0)
    with db.unit_of_work() as uow:
        st_10 = uow.states.get_by_id(state.id)
        assert st_10.exact_wave_cursor == 1
        assert engine.auto_generate_pios is True
        assert sum(1 for ev in engine.events if ev.event_type == EventType.PIO_WAVE_ARRIVAL) == 1

    # Wave 1 at t=60.0 exhausts the queue; further advancement to t=200.0 emits zero additional orders
    engine.run_slice(200.0)
    assert engine.auto_generate_pios is False
    assert engine.config.pio_generator.auto_generate_pios is False
    assert sum(1 for ev in engine.events if ev.event_type == EventType.PIO_WAVE_ARRIVAL) == 0

    with db.unit_of_work() as uow:
        st_200 = uow.states.get_by_id(state.id)
        assert st_200.exact_wave_cursor == 2
        assert json.loads(st_200.pio_config_json)["auto_generate_pios"] is False
        db_waves = [
            r for r in uow.states.get_events(state.id)
            if r.event_type == EventType.PIO_WAVE_ARRIVAL.value
        ]
        assert db_waves == []
        orders = sorted(uow.orders.get_picking_orders(state.id), key=lambda o: o.pio_number)
        assert len(orders) == 2
        items_by_id = {it.id: it.item_number for it in uow.inventory.get_items(state.id)}
        assert items_by_id[uow.orders.get_picking_order_lines(orders[0].id)[0].item_id] == "SKU-1001"
        assert orders[0].total_cases_required == 2
        assert items_by_id[uow.orders.get_picking_order_lines(orders[1].id)[0].item_id] == "SKU-1002"
        assert orders[1].total_cases_required == 4


def test_engine_exact_queue_fallback_statistical_mode(db: DatabaseManager, default_config):
    """auto_mode='exact_queue' with 'fallback_statistical' seamlessly generates statistical orders after queue finishes."""
    wave0 = [ExactOrderSpec(lines=[ExactOrderLineSpec(item_number="SKU-1003", cases_needed=3)])]
    default_config.pio_generator = default_config.pio_generator.model_copy(
        update={
            "order_arrival_interval_s": 60.0,
            "auto_mode": "exact_queue",
            "exact_wave_queue": [wave0],
            "queue_exhausted_behavior": "fallback_statistical",
            "auto_wave_batch_size": 2,
        }
    )

    with db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name="default",
            state_name="exact_queue_fallback",
            config=default_config,
            master_seed=42,
        )

    engine = SCPEngine(state_id=state.id, config=default_config, db=db)

    # Wave 0 at t=0.0 consumes exact wave 0
    engine.run_slice(10.0)
    with db.unit_of_work() as uow:
        orders_10 = uow.orders.get_picking_orders(state.id)
        assert len(orders_10) == 1
        assert uow.states.get_by_id(state.id).exact_wave_cursor == 1

    # Wave 1 at t=60.0 falls back to statistical orders (batch_size=2)
    engine.run_slice(70.0)
    assert engine.auto_generate_pios is True
    assert sum(1 for ev in engine.events if ev.event_type == EventType.PIO_WAVE_ARRIVAL) == 1

    with db.unit_of_work() as uow:
        st_70 = uow.states.get_by_id(state.id)
        assert st_70.exact_wave_cursor == 1
        orders_70 = uow.orders.get_picking_orders(state.id)
        assert len(orders_70) == 3  # 1 exact + 2 fallback statistical


def test_update_pio_config_rejects_invalid_config_without_mutation(
    db: DatabaseManager, default_config
):
    """Invalid SKU or unknown strategy fails validation before modifying engine or DB state."""
    with db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name="default",
            state_name="invalid_live_update",
            config=default_config,
            master_seed=42,
        )
        initial_pio_json = state.pio_config_json

    engine = SCPEngine(state_id=state.id, config=default_config, db=db)

    bad_sku_cfg = engine.config.pio_generator.model_copy(
        update={
            "auto_mode": "exact_repeat",
            "exact_orders": [
                ExactOrderSpec(lines=[ExactOrderLineSpec(item_number="UNKNOWN-SKU", cases_needed=1)])
            ],
        }
    )
    with pytest.raises(ConfigValidationError):
        engine.update_pio_config(bad_sku_cfg)

    bad_strategy_cfg = engine.config.pio_generator.model_copy(
        update={"strategy_name": "nonexistent_strategy"}
    )
    with pytest.raises(UnknownPIOStrategyError):
        engine.update_pio_config(bad_strategy_cfg)

    assert engine.config.pio_generator.auto_mode == "statistical"
    assert engine.config.pio_generator.strategy_name == "statistical_multi_sku"
    with db.unit_of_work() as uow:
        assert uow.states.get_by_id(state.id).pio_config_json == initial_pio_json
