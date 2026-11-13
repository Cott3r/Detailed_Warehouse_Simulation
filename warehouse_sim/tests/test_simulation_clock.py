"""Unit tests for SimulationClock, SimEvent total ordering, and quantization."""

import heapq
from uuid import uuid4
import pytest

from warehouse_sim.src.models import DomainError, InvalidRewindTargetError, SimulationRunStatus
from warehouse_sim.src.simulation.clock import EventType, SimEvent, SimulationClock


def test_invalid_rewind_target_error_inheritance():
    """Verify InvalidRewindTargetError inherits from DomainError."""
    assert issubclass(InvalidRewindTargetError, DomainError)
    err = InvalidRewindTargetError("Target sim_time -5.0 is invalid")
    assert isinstance(err, DomainError)
    assert str(err) == "Target sim_time -5.0 is invalid"


def test_sim_event_microsecond_quantization():
    """Verify SimEvent automatically quantizes sim_time to 6 decimal places."""
    ev1 = SimEvent(sim_time=1.0000004)
    assert ev1.sim_time == 1.0

    ev2 = SimEvent(sim_time=1.1234567)
    assert ev2.sim_time == 1.123457

    ev3 = SimEvent(sim_time=2.9999999)
    assert ev3.sim_time == 3.0


def test_sim_event_total_ordering_and_priority_queue():
    """Verify SimEvent orders by (sim_time, priority, sequence_id) strictly."""
    e_mid = SimEvent(sim_time=10.0, priority=50, sequence_id=2, event_type=EventType.SCHEDULER_TICK)
    e_earlier_time = SimEvent(sim_time=5.0, priority=90, sequence_id=10, event_type=EventType.AUTO_SAVE_CHECKPOINT)
    e_same_time_higher_prio = SimEvent(sim_time=10.0, priority=10, sequence_id=5, event_type=EventType.PIO_WAVE_ARRIVAL)
    e_same_time_same_prio_earlier_seq = SimEvent(sim_time=10.0, priority=50, sequence_id=1, event_type=EventType.RPO_COMPLETE)
    e_same_time_same_prio_later_seq = SimEvent(sim_time=10.0, priority=50, sequence_id=3, event_type=EventType.PIO_COMPLETE)

    events = [
        e_same_time_same_prio_later_seq,
        e_mid,
        e_earlier_time,
        e_same_time_same_prio_earlier_seq,
        e_same_time_higher_prio,
    ]
    heapq.heapify(events)

    sorted_events = [heapq.heappop(events) for _ in range(5)]
    assert sorted_events == [
        e_earlier_time,                    # sim_time 5.0
        e_same_time_higher_prio,           # sim_time 10.0, priority 10
        e_same_time_same_prio_earlier_seq, # sim_time 10.0, priority 50, seq 1
        e_mid,                             # sim_time 10.0, priority 50, seq 2
        e_same_time_same_prio_later_seq,   # sim_time 10.0, priority 50, seq 3
    ]


def test_sim_event_non_comparison_fields_ignored():
    """Verify event_type, entity_id, and payload do not affect ordering."""
    u1 = uuid4()
    u2 = uuid4()
    ev1 = SimEvent(
        sim_time=10.0,
        priority=20,
        sequence_id=1,
        event_type=EventType.TPO_ARRIVAL,
        entity_id=u1,
        payload={"key": "z", "data": 999},
    )
    ev2 = SimEvent(
        sim_time=10.0,
        priority=20,
        sequence_id=1,
        event_type=EventType.PIO_CASE_PICKED,
        entity_id=u2,
        payload={"key": "a", "data": 0},
    )

    # All comparison fields are equal
    assert (ev1 == ev2) is True
    assert not (ev1 < ev2)
    assert not (ev2 < ev1)


def test_simulation_clock_speed_boundaries():
    """Verify speed_multiplier boundary validation."""
    clock = SimulationClock()
    assert clock.speed_multiplier == 1.0

    for valid_speed in [0.1, 1.0, 10.0, 100.0, 1000.0, 10000.0]:
        clock.set_speed(valid_speed)
        assert clock.speed_multiplier == valid_speed

    with pytest.raises(ValueError, match="speed_multiplier must be between 0.1 and 10000.0"):
        clock.set_speed(0.09)

    with pytest.raises(ValueError, match="speed_multiplier must be between 0.1 and 10000.0"):
        clock.set_speed(10000.1)

    with pytest.raises(ValueError, match="speed_multiplier must be between 0.1 and 10000.0"):
        SimulationClock(speed_multiplier=-1.0)


def test_simulation_clock_lifecycle():
    """Verify SimulationClock state transitions: start, pause, resume, stop."""
    clock = SimulationClock()
    assert clock.status == SimulationRunStatus.INITIALIZED
    assert clock._last_wall_time is None

    clock.start()
    assert clock.status == SimulationRunStatus.RUNNING
    assert clock._last_wall_time is not None

    clock.pause()
    assert clock.status == SimulationRunStatus.PAUSED
    assert clock._last_wall_time is None

    clock.resume()
    assert clock.status == SimulationRunStatus.RUNNING
    assert clock._last_wall_time is not None

    clock.stop()
    assert clock.status == SimulationRunStatus.COMPLETED
    assert clock._last_wall_time is None


def test_simulation_clock_time_advancement():
    """Verify advance_to and step_delta time progression with quantization."""
    clock = SimulationClock(sim_time=0.0)

    clock.advance_to(12.3456789)
    assert clock.sim_time == 12.345679

    new_time = clock.step_delta(5.0000004)
    assert new_time == 17.345679
    assert clock.sim_time == 17.345679

    budget = clock.calculate_wall_batch_budget_ms(60.0)
    assert budget == 60.0
