"""Unit and integration tests for SCPEngine: event heap, recurring triggers, and DB synchronization."""

from __future__ import annotations

import json
from uuid import uuid4

import pytest

from warehouse_sim.src.config_schema import load_warehouse_config
from warehouse_sim.src.database import DatabaseManager
from warehouse_sim.src.models import OrderStatus, SimulationEventRecord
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
