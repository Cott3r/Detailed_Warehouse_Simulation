"""Simulation clock, event definitions, and continuous-to-discrete timing logic."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import threading
import time
from typing import Any, Optional
from uuid import UUID

from warehouse_sim.src.models import SimulationRunStatus


class EventType(str, Enum):
    """Discrete simulation event types for warehouse SCP orchestration."""

    PIO_WAVE_ARRIVAL = "PIO_WAVE_ARRIVAL"
    TPO_ARRIVAL = "TPO_ARRIVAL"
    RPO_LAYER_COMPLETE = "RPO_LAYER_COMPLETE"
    RPO_COMPLETE = "RPO_COMPLETE"
    PIO_CASE_PICKED = "PIO_CASE_PICKED"
    PIO_COMPLETE = "PIO_COMPLETE"
    SCHEDULER_TICK = "SCHEDULER_TICK"
    AUTO_SAVE_CHECKPOINT = "AUTO_SAVE_CHECKPOINT"


@dataclass(order=True)
class SimEvent:
    """Discrete event scheduled in the simulation priority queue.

    Events are ordered strictly by (sim_time, priority, sequence_id).
    All sim_time values are quantized to microsecond precision (6 decimal places)
    to prevent floating point comparison anomalies across different step sizes.
    Non-comparison fields (event_type, entity_id, payload) are excluded from ordering.
    """

    sim_time: float = 0.0
    priority: int = 50
    sequence_id: int = field(default=0, compare=True)
    event_type: EventType = field(default=EventType.SCHEDULER_TICK, compare=False)
    entity_id: Optional[UUID] = field(default=None, compare=False)
    payload: dict[str, Any] = field(default_factory=dict, compare=False)

    def __post_init__(self) -> None:
        self.sim_time = round(float(self.sim_time), 6)


class SimulationClock:
    """Thread-safe virtual time clock supporting 0.1x to 10,000x speed scaling."""

    def __init__(
        self,
        sim_time: float = 0.0,
        speed_multiplier: float = 1.0,
        status: SimulationRunStatus = SimulationRunStatus.INITIALIZED,
    ) -> None:
        self._lock = threading.Lock()
        self.sim_time = round(float(sim_time), 6)
        self.status = status
        self._last_wall_time: Optional[float] = None
        self.set_speed(speed_multiplier)

    def set_speed(self, multiplier: float) -> None:
        """Dynamically adjusts speed multiplier within [0.1, 10000.0]."""
        with self._lock:
            if multiplier < 0.1 or multiplier > 10000.0:
                raise ValueError(
                    f"speed_multiplier must be between 0.1 and 10000.0, got {multiplier}"
                )
            self.speed_multiplier = float(multiplier)

    def start(self) -> None:
        """Transitions clock to RUNNING and records wall-clock baseline."""
        with self._lock:
            self.status = SimulationRunStatus.RUNNING
            self._last_wall_time = time.perf_counter()

    def pause(self) -> None:
        """Transitions clock to PAUSED and clears wall-clock tracking."""
        with self._lock:
            self.status = SimulationRunStatus.PAUSED
            self._last_wall_time = None

    def resume(self) -> None:
        """Resumes clock running state and re-establishes wall-clock baseline."""
        with self._lock:
            self.status = SimulationRunStatus.RUNNING
            self._last_wall_time = time.perf_counter()

    def stop(self) -> None:
        """Transitions clock to COMPLETED."""
        with self._lock:
            self.status = SimulationRunStatus.COMPLETED
            self._last_wall_time = None

    def advance_to(self, target_sim_time: float) -> None:
        """Advances clock directly to target virtual simulation time with microsecond rounding."""
        with self._lock:
            self.sim_time = round(float(target_sim_time), 6)

    def step_delta(self, delta_sim_seconds: float) -> float:
        """Advances clock by delta_sim_seconds and returns new virtual sim_time."""
        with self._lock:
            self.sim_time = round(self.sim_time + float(delta_sim_seconds), 6)
            return self.sim_time

    def calculate_wall_batch_budget_ms(self, max_batch_window_wall_ms: float = 50.0) -> float:
        """Returns the maximum wall-clock processing budget for a batch window in milliseconds."""
        return float(max_batch_window_wall_ms)
