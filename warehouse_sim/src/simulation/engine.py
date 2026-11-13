"""SCP Engine: Discrete-event simulation execution core, priority heap orchestration, and material flow lifecycle."""

from __future__ import annotations

from dataclasses import dataclass
import heapq
import json
import time
from typing import Any, Optional
from uuid import UUID

from warehouse_sim.src.config_schema import WarehouseConfig
from warehouse_sim.src.database import DatabaseManager, UnitOfWork
from warehouse_sim.src.generators.pio_generator import PickingOrderGenerator
from warehouse_sim.src.models import (
    CheckpointType,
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
    SimulationState,
    StationType,
    StorageArea,
    StorageAreaType,
    TransportOrder,
)
from warehouse_sim.src.simulation.clock import EventType, SimEvent, SimulationClock
from warehouse_sim.src.simulation.scheduler import SCPScheduler


@dataclass
class EngineBatchSummary:
    """Summary of events processed and metrics collected during an execution slice."""

    target_sim_time: float
    events_processed: int
    orders_completed: int
    cases_picked: int
    pallets_depalletized: int
    wall_duration_s: float


class SCPEngine:
    """Simultaneous Can-and-Pick (SCP) discrete-event simulation engine.

    Coordinates:
    - In-memory priority min-heap ordered by (sim_time, priority, sequence_id)
    - Persistence of pending events to SimulationEventRecord while preserving audit records
    - PRNG state synchronization between SimulationState and PickingOrderGenerator
    - Periodic wave arrivals (PIO_WAVE_ARRIVAL) and scheduler evaluation (SCHEDULER_TICK)
    - Continuous virtual time advancement via SimulationClock
    """

    def __init__(
        self,
        state_id: UUID,
        config: WarehouseConfig,
        db: DatabaseManager,
        auto_generate_pios: Optional[bool] = None,
    ) -> None:
        self.state_id = state_id
        self.config = config
        self.db = db

        self.clock = SimulationClock(speed_multiplier=config.clock.initial_speed_multiplier)
        self.scheduler = SCPScheduler()

        if auto_generate_pios is None:
            self.auto_generate_pios = bool(
                config.pio_generator.custom_options.get("auto_generate_pios", True)
            )
        else:
            self.auto_generate_pios = bool(auto_generate_pios)

        with self.db.unit_of_work() as uow:
            state = uow.states.get_by_id(state_id)
            if state is None:
                raise ValueError(f"SimulationState {state_id} not found in database.")

            self.clock.sim_time = round(state.sim_time, 6)
            self.rng = uow.states.create_seeded_rng(state.master_seed, state.rng_state_json)
            self.generator = PickingOrderGenerator(config.pio_generator, self.rng)

            # Load pending events from database
            records = uow.states.get_events(state_id)
            valid_event_types = {e.value for e in EventType}
            self.events: list[SimEvent] = []
            for r in records:
                if r.event_type in valid_event_types:
                    payload = json.loads(r.payload_json) if r.payload_json else {}
                    ev = SimEvent(
                        sim_time=r.sim_time,
                        priority=r.priority,
                        sequence_id=r.sequence_id,
                        event_type=EventType(r.event_type),
                        entity_id=r.entity_id,
                        payload=payload,
                    )
                    self.events.append(ev)
            heapq.heapify(self.events)

    # =========================================================================
    # Heap Operations
    # =========================================================================

    def schedule_event(self, event: SimEvent) -> None:
        """Pushes a discrete event onto the in-memory min-heap."""
        heapq.heappush(self.events, event)

    def peek_event(self) -> Optional[SimEvent]:
        """Peeks at the next earliest event without removing it from the min-heap."""
        return self.events[0] if self.events else None

    def pop_event(self) -> SimEvent:
        """Pops and returns the next earliest event from the min-heap."""
        return heapq.heappop(self.events)

    # =========================================================================
    # Database Synchronization
    # =========================================================================

    def _sync_heap_to_db(self, uow: UnitOfWork) -> None:
        """Synchronizes pending in-memory events to SimulationEventRecord.

        Phase 3 Decision 5:
        Preserves non-heap audit records (such as 'PIO_BATCH_GENERATED' and '_CHECKPOINT_ID_MAP')
        while replacing all pending discrete EventType records with current heap contents.
        """
        existing_records = uow.states.get_events(self.state_id)
        valid_event_types = {e.value for e in EventType}

        for r in existing_records:
            if r.event_type in valid_event_types:
                uow.session.delete(r)
        uow.session.flush()

        for ev in self.events:
            rec = SimulationEventRecord(
                state_id=self.state_id,
                sequence_id=ev.sequence_id,
                sim_time=ev.sim_time,
                priority=ev.priority,
                event_type=ev.event_type.value,
                entity_id=ev.entity_id,
                payload_json=json.dumps(ev.payload),
            )
            uow.session.add(rec)
        uow.session.flush()

    # =========================================================================
    # Recurring Event Handlers
    # =========================================================================

    def _handle_pio_wave_arrival(self, event: SimEvent, uow: UnitOfWork) -> None:
        """Handles arrival of a picking order wave."""
        state = uow.states.get_by_id(self.state_id)
        if state is None:
            raise ValueError(f"State {self.state_id} not found")

        state.sim_time = event.sim_time
        uow.states.save(state)

        if state.rng_state_json and state.rng_state_json != "{}":
            self.generator.restore_rng_state(state.rng_state_json)

        self.generator.generate_and_persist(uow, self.state_id, self.config)

        # Refresh state and sync engine PRNG
        state = uow.states.get_by_id(self.state_id)
        if state and state.rng_state_json:
            self.rng = uow.states.create_seeded_rng(state.master_seed, state.rng_state_json)

        if self.auto_generate_pios:
            next_sim_time = round(
                event.sim_time + self.config.pio_generator.order_arrival_interval_s, 6
            )
            seq = uow.states.next_event_sequence_id(state)
            self.schedule_event(
                SimEvent(
                    sim_time=next_sim_time,
                    priority=10,
                    sequence_id=seq,
                    event_type=EventType.PIO_WAVE_ARRIVAL,
                )
            )

    def _handle_scheduler_tick(self, event: SimEvent, uow: UnitOfWork) -> None:
        """Executes periodic scheduler evaluation and schedules dispatched TPO arrivals."""
        state = uow.states.get_by_id(self.state_id)
        if state is None:
            raise ValueError(f"State {self.state_id} not found")

        state.sim_time = event.sim_time
        uow.states.save(state)

        report = self.scheduler.schedule_tick(uow, self.state_id, self.config, event.sim_time)

        if report.dispatched_tpos:
            all_tpos = uow.orders.get_transport_orders(self.state_id)
            tpo_map = {t.id: t for t in all_tpos}
            for tpo_id in report.dispatched_tpos:
                tpo = tpo_map.get(tpo_id)
                if tpo:
                    arrival_time = round(event.sim_time + tpo.transit_duration_s, 6)
                    seq = uow.states.next_event_sequence_id(state)
                    self.schedule_event(
                        SimEvent(
                            sim_time=arrival_time,
                            priority=20,
                            sequence_id=seq,
                            event_type=EventType.TPO_ARRIVAL,
                            entity_id=tpo.id,
                        )
                    )

        next_tick = round(event.sim_time + self.config.clock.scheduler_tick_interval_sim_s, 6)
        seq = uow.states.next_event_sequence_id(state)
        self.schedule_event(
            SimEvent(
                sim_time=next_tick,
                priority=50,
                sequence_id=seq,
                event_type=EventType.SCHEDULER_TICK,
            )
        )

    def _handle_auto_save_checkpoint(self, event: SimEvent, uow: UnitOfWork) -> None:
        """Creates an auto checkpoint and schedules the next auto checkpoint."""
        state = uow.states.get_by_id(self.state_id)
        if state is None:
            raise ValueError(f"State {self.state_id} not found")

        state.sim_time = event.sim_time
        state.rng_state_json = uow.states.export_rng_state(self.rng)
        uow.states.save(state)

        self._sync_heap_to_db(uow)
        uow.states.create_checkpoint(
            active_state_id=self.state_id,
            checkpoint_name=f"auto_{int(event.sim_time)}",
            checkpoint_type=CheckpointType.AUTO,
        )

        next_time = round(event.sim_time + self.config.clock.checkpoint_interval_sim_s, 6)
        seq = uow.states.next_event_sequence_id(state)
        self.schedule_event(
            SimEvent(
                sim_time=next_time,
                priority=90,
                sequence_id=seq,
                event_type=EventType.AUTO_SAVE_CHECKPOINT,
            )
        )

    # =========================================================================
    # Material Flow Placeholders (Task 2 will implement)
    # =========================================================================

    def _handle_tpo_arrival(self, event: SimEvent, uow: UnitOfWork) -> None:
        raise NotImplementedError("TPO arrival handler implemented in Task 2")

    def _handle_rpo_layer_complete(self, event: SimEvent, uow: UnitOfWork) -> None:
        raise NotImplementedError("RPO layer complete handler implemented in Task 2")

    def _handle_pio_case_picked(self, event: SimEvent, uow: UnitOfWork) -> None:
        raise NotImplementedError("PIO case picked handler implemented in Task 2")

    def _handle_pio_complete(self, event: SimEvent, uow: UnitOfWork) -> None:
        raise NotImplementedError("PIO complete handler implemented in Task 2")

    # =========================================================================
    # Dispatcher
    # =========================================================================

    def handle_event(self, event: SimEvent, uow: UnitOfWork) -> None:
        """Dispatches event to appropriate handler."""
        if event.event_type == EventType.PIO_WAVE_ARRIVAL:
            self._handle_pio_wave_arrival(event, uow)
        elif event.event_type == EventType.SCHEDULER_TICK:
            self._handle_scheduler_tick(event, uow)
        elif event.event_type == EventType.AUTO_SAVE_CHECKPOINT:
            self._handle_auto_save_checkpoint(event, uow)
        elif event.event_type == EventType.TPO_ARRIVAL:
            self._handle_tpo_arrival(event, uow)
        elif event.event_type == EventType.RPO_LAYER_COMPLETE:
            self._handle_rpo_layer_complete(event, uow)
        elif event.event_type == EventType.PIO_CASE_PICKED:
            self._handle_pio_case_picked(event, uow)
        elif event.event_type == EventType.PIO_COMPLETE:
            self._handle_pio_complete(event, uow)
        else:
            raise ValueError(f"Unknown or unhandled event type: {event.event_type}")

    def run_slice(self, target_sim_time: float) -> EngineBatchSummary:
        """Runs simulation up to target_sim_time."""
        raise NotImplementedError("run_slice implemented in Task 2")
