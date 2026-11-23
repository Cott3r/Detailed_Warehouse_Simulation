"""SCP Engine: Discrete-event simulation execution core, priority heap orchestration, and material flow lifecycle."""

from __future__ import annotations

from dataclasses import dataclass
import heapq
import json
import time
from typing import Any, Optional
from uuid import UUID, uuid4

from sqlalchemy import delete, func
from sqlmodel import select

from warehouse_sim.src.config_schema import PIOGeneratorConfig, WarehouseConfig
from warehouse_sim.src.database import DatabaseManager, UnitOfWork
from warehouse_sim.src.generators.pio_generator import PickingOrderGenerator, PIOStrategyRegistry
from warehouse_sim.src.models import (
    CheckpointType,
    CorridorId,
    InvalidRewindTargetError,
    LoadingAidType,
    LoadingUnit,
    LoadingUnitItem,
    MovementLog,
    OrderStatus,
    PackagingVersion,
    PickingOrder,
    PickingOrderLine,
    RepackingOrder,
    RepackingStation,
    SimulationCheckpoint,
    SimulationEventRecord,
    SimulationState,
    StationType,
    StorageArea,
    StorageAreaType,
    TelemetrySample,
    TransportOrder,
)
from warehouse_sim.src.simulation.clock import EventType, SimEvent, SimulationClock
from warehouse_sim.src.simulation.recorder import MovementRecorder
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
    - Discrete material flow transitions (TPO_ARRIVAL, RPO_LAYER_COMPLETE, PIO_CASE_PICKED, PIO_COMPLETE)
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
        self.recorder = MovementRecorder()

        self._orders_completed_in_slice: int = 0
        self._cases_picked_in_slice: int = 0
        self._pallets_depalletized_in_slice: int = 0

        self._explicit_auto_generate_override: Optional[bool] = (
            bool(auto_generate_pios) if auto_generate_pios is not None else None
        )

        with self.db.unit_of_work() as uow:
            state = uow.states.get_by_id(state_id)
            if state is None:
                raise ValueError(f"SimulationState {state_id} not found in database.")

            self._rebuild_in_memory_state(state, uow)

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
        valid_event_types = {e.value for e in EventType}
        uow.session.exec(
            delete(SimulationEventRecord).where(
                SimulationEventRecord.state_id == self.state_id,
                SimulationEventRecord.event_type.in_(valid_event_types),
            )
        )
        if self.events:
            mappings = [
                {
                    "id": uuid4(),
                    "state_id": self.state_id,
                    "sequence_id": ev.sequence_id,
                    "sim_time": ev.sim_time,
                    "priority": ev.priority,
                    "event_type": ev.event_type.value,
                    "entity_id": ev.entity_id,
                    "payload_json": json.dumps(ev.payload),
                }
                for ev in self.events
            ]
            uow.session.bulk_insert_mappings(SimulationEventRecord, mappings)
        uow.session.flush()

    # =========================================================================
    # Parallel Lane Allocation & Dispatch Helpers
    # =========================================================================

    def _get_corridor_capacity(self, corridor_id: CorridorId) -> int:
        """Returns maximum parallel lanes for a given corridor."""
        if corridor_id == CorridorId.CORRIDOR_B:
            return getattr(self.config, "corridor_b_paths", 2)
        elif corridor_id == CorridorId.CORRIDOR_C:
            return getattr(self.config, "corridor_c_paths", 2)
        return 1_000_000

    def _resolve_tpo_corridor_id(self, tpo: TransportOrder) -> Optional[CorridorId]:
        """Maps a transport order's source and target zone to a CorridorId."""
        try:
            return self.recorder.resolve_corridor_id(tpo.source_zone, tpo.target_zone)
        except Exception:
            return None

    def _get_occupied_lanes(self, uow: UnitOfWork, corridor_id: CorridorId) -> set[int]:
        """Returns set of occupied lane indices for active IN_PROGRESS orders in corridor."""
        stmt = select(
            TransportOrder.lane_index,
            TransportOrder.source_zone,
            TransportOrder.target_zone,
        ).where(
            TransportOrder.state_id == self.state_id,
            TransportOrder.status == OrderStatus.IN_PROGRESS,
            TransportOrder.lane_index.is_not(None),
        )
        occupied: set[int] = set()
        for lane_idx, src_zone, dst_zone in uow.session.exec(stmt).all():
            if lane_idx is None:
                continue
            try:
                resolved = self.recorder.resolve_corridor_id(src_zone, dst_zone)
            except Exception:
                resolved = None
            if resolved == corridor_id:
                occupied.add(lane_idx)
        return occupied

    def _dispatch_or_queue_corridor_tpo(
        self,
        uow: UnitOfWork,
        state: SimulationState,
        tpo: TransportOrder,
        lu: Optional[LoadingUnit],
        corridor_id: CorridorId,
        sim_time: float,
    ) -> bool:
        """Assigns parallel lane and dispatches TPO if capacity allows, otherwise queues order."""
        if corridor_id in (CorridorId.CORRIDOR_B, CorridorId.CORRIDOR_C):
            capacity = self._get_corridor_capacity(corridor_id)
            occupied = self._get_occupied_lanes(uow, corridor_id)
            free_lanes = [i for i in range(capacity) if i not in occupied]

            if free_lanes:
                tpo.lane_index = min(free_lanes)
                tpo.status = OrderStatus.IN_PROGRESS
                tpo.start_time = sim_time
                tpo.arrival_time = round(sim_time + tpo.transit_duration_s, 6)
                uow.orders.save_transport_order(tpo)

                if lu:
                    lu.current_area_type = None
                    lu.current_station_id = None
                    lu.in_transit_tpo_id = tpo.id
                    uow.inventory.save_loading_unit(lu)

                    try:
                        self.recorder.record_lu_transit_start(
                            uow,
                            lu,
                            tpo,
                            corridor_id,
                            sim_time,
                            tpo.arrival_time,
                            lane_index=tpo.lane_index,
                        )
                    except TypeError:
                        self.recorder.record_lu_transit_start(
                            uow, lu, tpo, corridor_id, sim_time, tpo.arrival_time
                        )

                seq = uow.states.next_event_sequence_id(state)
                self.schedule_event(
                    SimEvent(
                        sim_time=tpo.arrival_time,
                        priority=20,
                        sequence_id=seq,
                        event_type=EventType.TPO_ARRIVAL,
                        entity_id=tpo.id,
                    )
                )
                return True
            else:
                tpo.status = OrderStatus.WAITING_FOR_TRANSPORT
                tpo.lane_index = None
                tpo.start_time = None
                tpo.arrival_time = None
                uow.orders.save_transport_order(tpo)

                if lu:
                    lu.in_transit_tpo_id = tpo.id
                    if corridor_id == CorridorId.CORRIDOR_C:
                        lu.current_area_type = StorageAreaType.PICKING_RESERVE
                        lu.current_station_id = None
                    elif corridor_id == CorridorId.CORRIDOR_B:
                        if lu.current_station_id is None and tpo.source_zone:
                            st = uow.stations.get_station_by_code(self.state_id, tpo.source_zone)
                            if st:
                                lu.current_station_id = st.id
                        lu.current_area_type = None
                    uow.inventory.save_loading_unit(lu)

                return False
        else:
            tpo.status = OrderStatus.IN_PROGRESS
            tpo.start_time = sim_time
            tpo.arrival_time = round(sim_time + tpo.transit_duration_s, 6)
            tpo.lane_index = None
            uow.orders.save_transport_order(tpo)

            if lu:
                lu.current_area_type = None
                lu.current_station_id = None
                lu.in_transit_tpo_id = tpo.id
                uow.inventory.save_loading_unit(lu)

                try:
                    self.recorder.record_lu_transit_start(
                        uow, lu, tpo, corridor_id, sim_time, tpo.arrival_time
                    )
                except TypeError:
                    self.recorder.record_lu_transit_start(
                        uow, lu, tpo, corridor_id, sim_time, tpo.arrival_time
                    )

            seq = uow.states.next_event_sequence_id(state)
            self.schedule_event(
                SimEvent(
                    sim_time=tpo.arrival_time,
                    priority=20,
                    sequence_id=seq,
                    event_type=EventType.TPO_ARRIVAL,
                    entity_id=tpo.id,
                )
            )
            return True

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

        if not self.auto_generate_pios:
            return

        if self.generator.config != self.config.pio_generator:
            self.generator = PickingOrderGenerator(self.config.pio_generator, self.rng)

        if state.rng_state_json and state.rng_state_json != "{}":
            self.generator.restore_rng_state(state.rng_state_json)

        _, should_continue = self.generator.generate_wave(uow, self.state_id, self.config)

        # Refresh state and sync engine PRNG while preserving generator catalog & ABC caches
        state = uow.states.get_by_id(self.state_id)
        if state is None:
            raise ValueError(f"State {self.state_id} not found")
        if state.rng_state_json and state.rng_state_json != "{}":
            self.rng = uow.states.create_seeded_rng(state.master_seed, state.rng_state_json)
        if self.generator.config != self.config.pio_generator:
            self.generator = PickingOrderGenerator(self.config.pio_generator, self.rng)
        else:
            self.generator.strategy.rng = self.rng

        if not should_continue:
            self.auto_generate_pios = False
            self._explicit_auto_generate_override = None
            cur_pio = self.config.pio_generator
            pio_updates: dict[str, Any] = {"auto_generate_pios": False}
            if "auto_generate_pios" in cur_pio.custom_options:
                pio_updates["custom_options"] = {
                    **cur_pio.custom_options,
                    "auto_generate_pios": False,
                }
            updated_pio_cfg = cur_pio.model_copy(update=pio_updates)
            self.config = self.config.model_copy(update={"pio_generator": updated_pio_cfg})
            self.generator = PickingOrderGenerator(updated_pio_cfg, self.rng)
            state.pio_config_json = json.dumps(
                updated_pio_cfg.model_dump(mode="json"), sort_keys=True
            )
            uow.states.save(state)

            if any(ev.event_type == EventType.PIO_WAVE_ARRIVAL for ev in self.events):
                self.events = [
                    ev for ev in self.events if ev.event_type != EventType.PIO_WAVE_ARRIVAL
                ]
                heapq.heapify(self.events)
        elif self.auto_generate_pios:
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
            tpo_map: dict[UUID, TransportOrder] = {}
            for idx in range(0, len(report.dispatched_tpos), 900):
                chunk = report.dispatched_tpos[idx : idx + 900]
                for tpo_row in uow.session.exec(
                    select(TransportOrder).where(
                        TransportOrder.state_id == self.state_id,
                        TransportOrder.id.in_(chunk),
                    )
                ).all():
                    tpo_map[tpo_row.id] = tpo_row
            for tpo_id in report.dispatched_tpos:
                tpo = tpo_map.get(tpo_id)
                if tpo:
                    cid = self.recorder.resolve_corridor_id(tpo.source_zone, tpo.target_zone)
                    lu = uow.session.get(LoadingUnit, tpo.lu_id) if tpo.lu_id else None
                    dispatched = self._dispatch_or_queue_corridor_tpo(
                        uow, state, tpo, lu, cid, event.sim_time
                    )
                    if cid == CorridorId.CORRIDOR_C and not dispatched:
                        # Restore picking_reserve count since tray did not leave reserve yet
                        picking_reserve = uow.inventory.get_storage_area_by_type(
                            self.state_id, StorageAreaType.PICKING_RESERVE
                        )
                        if picking_reserve:
                            picking_reserve.current_units_count += 1
                            uow.inventory.save_storage_area(picking_reserve)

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
        """Creates an auto checkpoint, enforces retention limit, and schedules the next auto checkpoint."""
        if not self.config.clock.enable_auto_checkpoints:
            return

        state = uow.states.get_by_id(self.state_id)
        if state is None:
            raise ValueError(f"State {self.state_id} not found")

        # Schedule next AUTO_SAVE_CHECKPOINT so it is preserved in event queue and snapshot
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

        # Flush staged slice mutations so checkpoint snapshot cloning sees consistent DB state
        uow.session.flush()
        self.create_checkpoint(
            checkpoint_name=f"AUTO-{int(event.sim_time)}",
            checkpoint_type=CheckpointType.AUTO,
            uow=uow,
        )

    # =========================================================================
    # Material Flow Handlers
    # =========================================================================

    def _handle_tpo_arrival(self, event: SimEvent, uow: UnitOfWork) -> None:
        """Completes in-transit transport movement and initiates target station processing or storage placement."""
        tpo = uow.session.get(TransportOrder, event.entity_id)
        if tpo is None:
            raise ValueError(f"TransportOrder {event.entity_id} not found")

        tpo.status = OrderStatus.COMPLETED
        tpo.arrival_time = event.sim_time
        uow.orders.save_transport_order(tpo)

        station = uow.stations.get_station_by_code(self.state_id, tpo.target_zone)

        # Case 1: TPO arriving at Repacking Station
        if station and station.station_type == StationType.REPACKING:
            pallet = uow.session.get(LoadingUnit, tpo.lu_id)
            if pallet:
                pallet.current_station_id = station.id
                pallet.current_area_type = None
                pallet.in_transit_tpo_id = None
                uow.inventory.save_loading_unit(pallet)

            station.is_busy = True
            station.active_order_id = tpo.related_rpo_id
            uow.stations.save_station(station)

            rpo = uow.session.get(RepackingOrder, tpo.related_rpo_id)
            if rpo:
                rpo.status = OrderStatus.IN_PROGRESS
                rpo.actual_start_time = event.sim_time
                uow.orders.save_repacking_order(rpo)

                layer_duration = station.processing_time_per_unit_s
                finish_sim_time = round(event.sim_time + layer_duration, 6)
                state = uow.states.get_by_id(self.state_id)
                seq = uow.states.next_event_sequence_id(state)
                self.schedule_event(
                    SimEvent(
                        sim_time=finish_sim_time,
                        priority=30,
                        sequence_id=seq,
                        event_type=EventType.RPO_LAYER_COMPLETE,
                        entity_id=rpo.id,
                        payload={"layer": 1},
                    )
                )

            if pallet:
                self.recorder.record_lu_station_enter(
                    uow, pallet, station, rpo.rpo_number if rpo else tpo.tpo_number, event.sim_time
                )

        # Case 2: TPO arriving at PICKING_RESERVE
        elif tpo.target_zone == StorageAreaType.PICKING_RESERVE.value:
            tray = uow.session.get(LoadingUnit, tpo.lu_id)
            if tray:
                tray.current_area_type = StorageAreaType.PICKING_RESERVE
                tray.current_station_id = None
                tray.in_transit_tpo_id = None
                uow.inventory.save_loading_unit(tray)

            picking_reserve = uow.inventory.get_storage_area_by_type(
                self.state_id, StorageAreaType.PICKING_RESERVE
            )
            if picking_reserve:
                picking_reserve.current_units_count += 1
                picking_reserve.reserved_inbound_count = max(
                    0, picking_reserve.reserved_inbound_count - 1
                )
                uow.inventory.save_storage_area(picking_reserve)

            rpo = (
                uow.session.get(RepackingOrder, tpo.related_rpo_id)
                if tpo.related_rpo_id
                else None
            )
            if tray:
                self.recorder.record_lu_storage_enter(
                    uow, tray, StorageAreaType.PICKING_RESERVE, event.sim_time, order_number=rpo.rpo_number if rpo else None
                )

        # Case 3: TPO arriving at HIGH_BAY_RESERVE (partial pallet return)
        elif tpo.target_zone == StorageAreaType.HIGH_BAY_RESERVE.value:
            pallet = uow.session.get(LoadingUnit, tpo.lu_id)
            if pallet:
                pallet.current_area_type = StorageAreaType.HIGH_BAY_RESERVE
                pallet.current_station_id = None
                pallet.in_transit_tpo_id = None
                uow.inventory.save_loading_unit(pallet)

            high_bay = uow.inventory.get_storage_area_by_type(
                self.state_id, StorageAreaType.HIGH_BAY_RESERVE
            )
            if high_bay:
                high_bay.current_units_count += 1
                uow.inventory.save_storage_area(high_bay)

            rpo = (
                uow.session.get(RepackingOrder, tpo.related_rpo_id)
                if tpo.related_rpo_id
                else None
            )
            if pallet:
                self.recorder.record_lu_storage_enter(
                    uow, pallet, StorageAreaType.HIGH_BAY_RESERVE, event.sim_time, order_number=rpo.rpo_number if rpo else None
                )

        # Case 4: TPO arriving at Picking Station
        elif station and station.station_type == StationType.PICKING:
            tray = uow.session.get(LoadingUnit, tpo.lu_id)
            if tray:
                tray.current_station_id = station.id
                tray.current_area_type = None
                tray.in_transit_tpo_id = None
                uow.inventory.save_loading_unit(tray)

            finish_sim_time = round(event.sim_time + station.processing_time_per_unit_s, 6)
            state = uow.states.get_by_id(self.state_id)
            seq = uow.states.next_event_sequence_id(state)
            self.schedule_event(
                SimEvent(
                    sim_time=finish_sim_time,
                    priority=30,
                    sequence_id=seq,
                    event_type=EventType.PIO_CASE_PICKED,
                    entity_id=tpo.related_pio_id,
                    payload={"tray_id": str(tray.id) if tray else "", "station_id": str(station.id)},
                )
            )

            pio = (
                uow.session.get(PickingOrder, tpo.related_pio_id)
                if tpo.related_pio_id
                else None
            )
            if tray:
                self.recorder.record_lu_station_enter(
                    uow, tray, station, pio.pio_number if pio else tpo.tpo_number, event.sim_time
                )

        # Case 5: TPO arriving at SHIPPING_BUFFER
        elif tpo.target_zone == StorageAreaType.SHIPPING_BUFFER.value:
            outbound_pallet = uow.session.get(LoadingUnit, tpo.lu_id)
            if outbound_pallet:
                outbound_pallet.current_area_type = StorageAreaType.SHIPPING_BUFFER
                outbound_pallet.current_station_id = None
                outbound_pallet.in_transit_tpo_id = None
                uow.inventory.save_loading_unit(outbound_pallet)

            shipping_buffer = uow.inventory.get_storage_area_by_type(
                self.state_id, StorageAreaType.SHIPPING_BUFFER
            )
            if shipping_buffer:
                shipping_buffer.current_units_count += 1
                uow.inventory.save_storage_area(shipping_buffer)

            pio = (
                uow.session.get(PickingOrder, tpo.related_pio_id)
                if tpo.related_pio_id
                else None
            )
            if outbound_pallet:
                self.recorder.record_lu_storage_enter(
                    uow, outbound_pallet, StorageAreaType.SHIPPING_BUFFER, event.sim_time, order_number=pio.pio_number if pio else None
                )

        # Release parallel lane and dispatch queued TPO(s) if any
        cid = self._resolve_tpo_corridor_id(tpo)
        if cid in (CorridorId.CORRIDOR_B, CorridorId.CORRIDOR_C):
            capacity = self._get_corridor_capacity(cid)
            occupied = self._get_occupied_lanes(uow, cid)
            free_lanes = sorted([i for i in range(capacity) if i not in occupied])
            if free_lanes:
                queued = [
                    t
                    for t in uow.orders.get_transport_orders(
                        self.state_id, status=OrderStatus.WAITING_FOR_TRANSPORT
                    )
                    if self._resolve_tpo_corridor_id(t) == cid
                ]
                queued.sort(
                    key=lambda t: (
                        t.release_time if t.release_time is not None else 0.0,
                        t.priority,
                        t.tpo_number,
                    )
                )
                for assigned_lane, next_tpo in zip(free_lanes, queued):
                    next_tpo.lane_index = assigned_lane
                    next_tpo.status = OrderStatus.IN_PROGRESS
                    next_tpo.start_time = event.sim_time
                    next_tpo.arrival_time = round(
                        event.sim_time + next_tpo.transit_duration_s, 6
                    )
                    uow.orders.save_transport_order(next_tpo)

                    next_lu = (
                        uow.session.get(LoadingUnit, next_tpo.lu_id)
                        if next_tpo.lu_id
                        else None
                    )
                    if next_lu:
                        next_lu.current_area_type = None
                        next_lu.current_station_id = None
                        next_lu.in_transit_tpo_id = next_tpo.id
                        uow.inventory.save_loading_unit(next_lu)

                    if cid == CorridorId.CORRIDOR_C:
                        picking_reserve = uow.inventory.get_storage_area_by_type(
                            self.state_id, StorageAreaType.PICKING_RESERVE
                        )
                        if picking_reserve:
                            picking_reserve.current_units_count = max(
                                0, picking_reserve.current_units_count - 1
                            )
                            uow.inventory.save_storage_area(picking_reserve)

                    if next_lu:
                        try:
                            self.recorder.record_lu_transit_start(
                                uow,
                                next_lu,
                                next_tpo,
                                cid,
                                event.sim_time,
                                next_tpo.arrival_time,
                                lane_index=next_tpo.lane_index,
                            )
                        except TypeError:
                            self.recorder.record_lu_transit_start(
                                uow,
                                next_lu,
                                next_tpo,
                                cid,
                                event.sim_time,
                                next_tpo.arrival_time,
                            )

                    state = uow.states.get_by_id(self.state_id)
                    seq = uow.states.next_event_sequence_id(state)
                    self.schedule_event(
                        SimEvent(
                            sim_time=next_tpo.arrival_time,
                            priority=20,
                            sequence_id=seq,
                            event_type=EventType.TPO_ARRIVAL,
                            entity_id=next_tpo.id,
                        )
                    )

    def _handle_rpo_layer_complete(self, event: SimEvent, uow: UnitOfWork) -> None:
        """Processes layer depalletization, creates single-case trays, and handles source pallet completion/return."""
        rpo = uow.session.get(RepackingOrder, event.entity_id)
        if rpo is None:
            raise ValueError(f"RepackingOrder {event.entity_id} not found")

        state = uow.states.get_by_id(self.state_id)
        state.sim_time = event.sim_time

        pkv = uow.session.get(PackagingVersion, rpo.pkv_id)
        if pkv is None:
            raise ValueError(f"PackagingVersion {rpo.pkv_id} not found")
        m_cases = pkv.cases_per_layer

        source_pallet = uow.session.get(LoadingUnit, rpo.source_lu_id)
        if source_pallet is None:
            raise ValueError(f"Source pallet {rpo.source_lu_id} not found")

        pallet_items = uow.inventory.get_loading_unit_items(source_pallet.id)
        if not pallet_items:
            raise ValueError(f"Source pallet {source_pallet.id} has no items")
        pallet_item = pallet_items[0]

        # Query loading aids and cubatures for target single-case trays
        loading_aids = uow.inventory.get_loading_aids(self.state_id)
        tray_aid = next((la for la in loading_aids if la.aid_type == LoadingAidType.TRAY), None)
        cubatures = uow.inventory.get_cubatures(self.state_id)
        tray_cub = next(
            (c for c in cubatures if tray_aid and c.loading_aid_id == tray_aid.id),
            cubatures[0] if cubatures else None,
        )

        station = uow.session.get(RepackingStation, rpo.target_station_id)

        # Generate M single-case TRAY loading units and dispatch inbound TPOs to PICKING_RESERVE
        for _ in range(m_cases):
            tray_id, tray_seq = uow.states.generate_deterministic_id(state, "TRY")
            tray = LoadingUnit(
                id=tray_id,
                state_id=self.state_id,
                lu_barcode=f"TRY-{tray_seq:06d}",
                loading_aid_id=tray_aid.id if tray_aid else source_pallet.loading_aid_id,
                cubature_id=tray_cub.id if tray_cub else source_pallet.cubature_id,
                current_area_type=None,
                current_station_id=station.id if station else None,
                is_homogeneous=True,
                is_robot_compatible=True,
            )
            uow.inventory.save_loading_unit(tray)

            lui_id, lui_seq = uow.states.generate_deterministic_id(state, "LUI")
            lui = LoadingUnitItem(
                id=lui_id,
                state_id=self.state_id,
                lu_id=tray.id,
                item_id=rpo.item_id,
                pkv_id=rpo.pkv_id,
                case_quantity=1,
                layer_quantity=round(1.0 / m_cases, 6),
            )
            uow.inventory.save_loading_unit_item(lui)

            tpo_id, tpo_seq = uow.states.generate_deterministic_id(state, "TPO")
            transit_duration = self.config.transport.repacking_to_picking_reserve_s
            tpo = TransportOrder(
                id=tpo_id,
                state_id=self.state_id,
                tpo_number=f"TPO-{tpo_seq:06d}",
                status=OrderStatus.PLANNED,
                priority=20,
                lu_id=tray.id,
                related_rpo_id=rpo.id,
                source_zone=station.station_code if station else "REPACKING",
                target_zone=StorageAreaType.PICKING_RESERVE.value,
                transit_duration_s=transit_duration,
                release_time=event.sim_time,
                start_time=None,
                arrival_time=None,
            )
            uow.orders.save_transport_order(tpo)

            dispatched = self._dispatch_or_queue_corridor_tpo(
                uow, state, tpo, tray, CorridorId.CORRIDOR_B, event.sim_time
            )
            if not dispatched and station:
                self.recorder.record_lu_station_enter(
                    uow, tray, station, rpo.rpo_number, event.sim_time
                )

        layers_done = event.payload.get("layer", 1)
        rpo.layers_completed = layers_done

        new_qty = pallet_item.case_quantity - m_cases
        if layers_done < rpo.layers_to_repack and new_qty >= m_cases:
            pallet_item.case_quantity = new_qty
            pallet_item.layer_quantity = max(0.0, pallet_item.layer_quantity - 1.0)
            uow.inventory.save_loading_unit_item(pallet_item)
            uow.orders.save_repacking_order(rpo)

            finish_sim_time = round(event.sim_time + station.processing_time_per_unit_s, 6)
            seq = uow.states.next_event_sequence_id(state)
            self.schedule_event(
                SimEvent(
                    sim_time=finish_sim_time,
                    priority=30,
                    sequence_id=seq,
                    event_type=EventType.RPO_LAYER_COMPLETE,
                    entity_id=rpo.id,
                    payload={"layer": layers_done + 1},
                )
            )
        else:
            # RPO Complete
            rpo.status = OrderStatus.COMPLETED
            rpo.actual_finish_time = event.sim_time
            uow.orders.save_repacking_order(rpo)

            if station:
                station.is_busy = False
                station.active_order_id = None
                station.available_at_sim_time = event.sim_time
                uow.stations.save_station(station)

            self._pallets_depalletized_in_slice += 1

            if new_qty <= 0:
                # Pallet is empty -> delete items and loading unit cleanly
                self.recorder.record_lu_decommissioned(uow, source_pallet.id, event.sim_time)
                uow.session.delete(pallet_item)
                uow.session.delete(source_pallet)
                uow.session.flush()
            else:
                pallet_item.case_quantity = new_qty
                pallet_item.layer_quantity = max(0.0, pallet_item.layer_quantity - 1.0)
                uow.inventory.save_loading_unit_item(pallet_item)

                # Return partial pallet to HIGH_BAY_RESERVE
                tpo_id, tpo_seq = uow.states.generate_deterministic_id(state, "TPO")
                transit_duration = self.config.transport.repacking_to_high_bay_s
                arrival_time = round(event.sim_time + transit_duration, 6)
                tpo = TransportOrder(
                    id=tpo_id,
                    state_id=self.state_id,
                    tpo_number=f"TPO-{tpo_seq:06d}",
                    status=OrderStatus.IN_PROGRESS,
                    priority=10,
                    lu_id=source_pallet.id,
                    related_rpo_id=rpo.id,
                    source_zone=station.station_code if station else "REPACKING",
                    target_zone=StorageAreaType.HIGH_BAY_RESERVE.value,
                    transit_duration_s=transit_duration,
                    release_time=event.sim_time,
                    start_time=event.sim_time,
                    arrival_time=arrival_time,
                )
                uow.orders.save_transport_order(tpo)
                source_pallet.current_station_id = None
                source_pallet.in_transit_tpo_id = tpo.id
                uow.inventory.save_loading_unit(source_pallet)

                self.recorder.record_lu_transit_start(
                    uow, source_pallet, tpo, CorridorId.CORRIDOR_A_RETURN, event.sim_time, arrival_time
                )

                arr_seq = uow.states.next_event_sequence_id(state)
                self.schedule_event(
                    SimEvent(
                        sim_time=arrival_time,
                        priority=10,
                        sequence_id=arr_seq,
                        event_type=EventType.TPO_ARRIVAL,
                        entity_id=tpo.id,
                    )
                )

        uow.states.save(state)

    def _handle_pio_case_picked(self, event: SimEvent, uow: UnitOfWork) -> None:
        """Picks one case from a single-case tray, decommissions consumed tray, and dispatches next tray."""
        pio = uow.session.get(PickingOrder, event.entity_id)
        if pio is None:
            raise ValueError(f"PickingOrder {event.entity_id} not found")

        state = uow.states.get_by_id(self.state_id)
        state.sim_time = event.sim_time

        station_id_str = event.payload.get("station_id")
        station = (
            uow.session.get(RepackingStation, UUID(station_id_str))
            if station_id_str
            else None
        )
        if not station and pio.target_station_id:
            station = uow.session.get(RepackingStation, pio.target_station_id)

        tray_id_str = event.payload.get("tray_id")
        tray = (
            uow.session.get(LoadingUnit, UUID(tray_id_str))
            if tray_id_str
            else None
        )

        item_id = None
        if tray:
            items = uow.inventory.get_loading_unit_items(tray.id)
            if items:
                item_id = items[0].item_id
                for itm in items:
                    uow.session.delete(itm)
            self.recorder.record_lu_decommissioned(uow, tray.id, event.sim_time)
            uow.session.delete(tray)
            uow.session.flush()

        lines = uow.orders.get_picking_order_lines(pio.id)
        matched_line = None
        if item_id:
            matched_line = next(
                (l for l in lines if l.item_id == item_id and l.cases_picked < l.cases_required),
                None,
            )
        if not matched_line:
            matched_line = next((l for l in lines if l.cases_picked < l.cases_required), None)

        if matched_line:
            matched_line.cases_picked += 1
            uow.orders.save_picking_order_line(matched_line)

        pio.total_cases_picked += 1
        uow.orders.save_picking_order(pio)

        self._cases_picked_in_slice += 1

        if pio.total_cases_picked < pio.total_cases_required:
            # Dispatch next allocated tray from PICKING_RESERVE via single JOIN query
            next_line = next((l for l in lines if l.cases_picked < l.cases_required), None)

            tray_rows = list(
                uow.session.exec(
                    select(LoadingUnit, LoadingUnitItem.item_id)
                    .outerjoin(
                        LoadingUnitItem,
                        (LoadingUnitItem.lu_id == LoadingUnit.id)
                        & (LoadingUnitItem.state_id == self.state_id),
                    )
                    .where(
                        LoadingUnit.state_id == self.state_id,
                        LoadingUnit.current_area_type == StorageAreaType.PICKING_RESERVE,
                        LoadingUnit.allocated_to_order_id == pio.id,
                        LoadingUnit.in_transit_tpo_id.is_(None),
                    )
                    .order_by(LoadingUnit.lu_barcode)
                ).all()
            )

            chosen_tray = None
            if next_line:
                for tray_lu, tray_item_id in tray_rows:
                    if tray_item_id == next_line.item_id:
                        chosen_tray = tray_lu
                        break

            if chosen_tray is None and tray_rows:
                chosen_tray = tray_rows[0][0]

            if chosen_tray and station:
                t_id, t_seq = uow.states.generate_deterministic_id(state, "TPO")
                transit_duration = self.config.transport.picking_reserve_to_picking_s
                tpo = TransportOrder(
                    id=t_id,
                    state_id=self.state_id,
                    tpo_number=f"TPO-{t_seq:06d}",
                    status=OrderStatus.PLANNED,
                    priority=30,
                    lu_id=chosen_tray.id,
                    related_pio_id=pio.id,
                    source_zone=StorageAreaType.PICKING_RESERVE.value,
                    target_zone=station.station_code,
                    transit_duration_s=transit_duration,
                    release_time=event.sim_time,
                    start_time=None,
                    arrival_time=None,
                )
                uow.orders.save_transport_order(tpo)

                dispatched = self._dispatch_or_queue_corridor_tpo(
                    uow, state, tpo, chosen_tray, CorridorId.CORRIDOR_C, event.sim_time
                )
                if dispatched:
                    picking_reserve = uow.inventory.get_storage_area_by_type(
                        self.state_id, StorageAreaType.PICKING_RESERVE
                    )
                    if picking_reserve:
                        picking_reserve.current_units_count = max(
                            0, picking_reserve.current_units_count - 1
                        )
                        uow.inventory.save_storage_area(picking_reserve)
        else:
            # All cases picked for this order -> trigger PIO_COMPLETE
            seq = uow.states.next_event_sequence_id(state)
            self.schedule_event(
                SimEvent(
                    sim_time=event.sim_time,
                    priority=25,
                    sequence_id=seq,
                    event_type=EventType.PIO_COMPLETE,
                    entity_id=pio.id,
                    payload={"station_id": str(station.id) if station else ""},
                )
            )

        uow.states.save(state)

    def _handle_pio_complete(self, event: SimEvent, uow: UnitOfWork) -> None:
        """Completes picking order, frees robot station, and dispatches outbound pallet to SHIPPING_BUFFER."""
        pio = uow.session.get(PickingOrder, event.entity_id)
        if pio is None:
            raise ValueError(f"PickingOrder {event.entity_id} not found")

        state = uow.states.get_by_id(self.state_id)
        state.sim_time = event.sim_time

        pio.status = OrderStatus.COMPLETED
        pio.actual_finish_time = event.sim_time
        uow.orders.save_picking_order(pio)

        self._orders_completed_in_slice += 1

        station_id_str = event.payload.get("station_id")
        station = (
            uow.session.get(RepackingStation, UUID(station_id_str))
            if station_id_str
            else None
        )
        if not station and pio.target_station_id:
            station = uow.session.get(RepackingStation, pio.target_station_id)

        if station:
            station.is_busy = False
            station.active_order_id = None
            station.available_at_sim_time = event.sim_time
            uow.stations.save_station(station)

        # Create completed outbound pallet loading unit
        pallet_aid = next(
            la
            for la in uow.inventory.get_loading_aids(self.state_id)
            if la.aid_type == LoadingAidType.PALLET
        )
        outbound_id, out_seq = uow.states.generate_deterministic_id(state, "PAL")
        outbound_lu = LoadingUnit(
            id=outbound_id,
            state_id=self.state_id,
            lu_barcode=f"PAL-OUT-{out_seq:06d}",
            loading_aid_id=pallet_aid.id,
            cubature_id=pio.target_cubature_id,
            is_homogeneous=False,
            is_robot_compatible=True,
            current_area_type=None,
            current_station_id=station.id if station else None,
            allocated_to_order_id=pio.id,
        )
        uow.inventory.save_loading_unit(outbound_lu)

        lines = uow.orders.get_picking_order_lines(pio.id)
        for line in lines:
            lui_id, lui_seq = uow.states.generate_deterministic_id(state, "LUI")
            lui = LoadingUnitItem(
                id=lui_id,
                state_id=self.state_id,
                lu_id=outbound_lu.id,
                item_id=line.item_id,
                pkv_id=line.pkv_id,
                case_quantity=line.cases_picked,
                layer_quantity=0.0,
            )
            uow.inventory.save_loading_unit_item(lui)

        pio.outbound_lu_id = outbound_lu.id
        uow.orders.save_picking_order(pio)

        # Dispatch outbound pallet to SHIPPING_BUFFER via TPO
        tpo_id, tpo_seq = uow.states.generate_deterministic_id(state, "TPO")
        transit_duration = self.config.transport.picking_to_shipping_buffer_s
        arrival_time = round(event.sim_time + transit_duration, 6)
        tpo = TransportOrder(
            id=tpo_id,
            state_id=self.state_id,
            tpo_number=f"TPO-{tpo_seq:06d}",
            lu_id=outbound_lu.id,
            related_pio_id=pio.id,
            source_zone=station.station_code if station else "PICKING",
            target_zone=StorageAreaType.SHIPPING_BUFFER.value,
            priority=10,
            transit_duration_s=transit_duration,
            status=OrderStatus.IN_PROGRESS,
            release_time=event.sim_time,
            start_time=event.sim_time,
            arrival_time=arrival_time,
        )
        uow.orders.save_transport_order(tpo)
        outbound_lu.current_station_id = None
        outbound_lu.in_transit_tpo_id = tpo.id
        uow.inventory.save_loading_unit(outbound_lu)

        self.recorder.record_lu_transit_start(
            uow, outbound_lu, tpo, CorridorId.CORRIDOR_D, event.sim_time, arrival_time
        )

        seq = uow.states.next_event_sequence_id(state)
        self.schedule_event(
            SimEvent(
                sim_time=arrival_time,
                priority=10,
                sequence_id=seq,
                event_type=EventType.TPO_ARRIVAL,
                entity_id=tpo.id,
            )
        )
        uow.states.save(state)

    # =========================================================================
    # Dispatcher & Run Slice Loop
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

        if event.event_type != EventType.AUTO_SAVE_CHECKPOINT:
            has_more_at_same_time = bool(
                self.events
                and round(self.events[0].sim_time, 6) == round(event.sim_time, 6)
                and self.events[0].event_type != EventType.AUTO_SAVE_CHECKPOINT
            )
            if not has_more_at_same_time:
                state = uow.states.get_by_id(self.state_id)
                if state is not None:
                    self.recorder.record_telemetry_sample(uow, state, event.sim_time)

    def run_slice(self, target_sim_time: float) -> EngineBatchSummary:
        """Executes all discrete events up to target_sim_time in strict chronological order."""
        start_wall = time.perf_counter()
        target_sim_time = round(float(target_sim_time), 6)
        events_processed = 0

        self._orders_completed_in_slice = 0
        self._cases_picked_in_slice = 0
        self._pallets_depalletized_in_slice = 0

        with self.db.unit_of_work() as uow:
            while self.events and self.events[0].sim_time <= target_sim_time:
                ev = self.pop_event()
                self.clock.sim_time = ev.sim_time
                self.handle_event(ev, uow)
                events_processed += 1

            self.clock.sim_time = target_sim_time
            state = uow.states.get_by_id(self.state_id)
            if state:
                state.sim_time = target_sim_time
                state.rng_state_json = uow.states.export_rng_state(self.rng)
                uow.states.save(state)
            self._sync_heap_to_db(uow)

        wall_duration = time.perf_counter() - start_wall
        return EngineBatchSummary(
            target_sim_time=target_sim_time,
            events_processed=events_processed,
            orders_completed=self._orders_completed_in_slice,
            cases_picked=self._cases_picked_in_slice,
            pallets_depalletized=self._pallets_depalletized_in_slice,
            wall_duration_s=wall_duration,
        )

    # =========================================================================
    # Live PIO Configuration Updates
    # =========================================================================

    def update_pio_config(
        self,
        new_pio_config: PIOGeneratorConfig,
        reset_queue_cursor: Optional[bool] = None,
        reschedule_pending_wave: bool = True,
    ) -> SimulationState:
        """Validates, persists, and applies a live PIOGeneratorConfig update."""
        dumped = new_pio_config.model_dump(mode="python")
        effective_auto = new_pio_config.effective_auto_generate_pios()
        if effective_auto != new_pio_config.auto_generate_pios:
            dumped["auto_generate_pios"] = effective_auto
        validated_pio = PIOGeneratorConfig.model_validate(dumped)
        PIOStrategyRegistry.get(validated_pio.strategy_name)
        candidate_cfg = self.config.model_copy(update={"pio_generator": validated_pio})
        candidate_cfg.validate_cross_field_rules()

        with self.db.unit_of_work() as uow:
            state = uow.states.get_by_id(self.state_id)
            if state is None:
                raise ValueError(f"SimulationState {self.state_id} not found")

            old_pio = self.config.pio_generator
            if reset_queue_cursor is True or (
                reset_queue_cursor is None
                and validated_pio.exact_wave_queue != old_pio.exact_wave_queue
            ):
                state.exact_wave_cursor = 0

            self._explicit_auto_generate_override = None
            self.config = candidate_cfg
            self.auto_generate_pios = bool(validated_pio.auto_generate_pios)
            self.generator = PickingOrderGenerator(validated_pio, self.rng)

            state.pio_config_json = json.dumps(
                validated_pio.model_dump(mode="json"), sort_keys=True
            )

            pending_waves = [
                ev for ev in self.events if ev.event_type == EventType.PIO_WAVE_ARRIVAL
            ]
            self.events = [
                ev for ev in self.events if ev.event_type != EventType.PIO_WAVE_ARRIVAL
            ]

            if self.auto_generate_pios:
                now = round(self.clock.sim_time, 6)
                if pending_waves:
                    chosen = min(
                        pending_waves,
                        key=lambda ev: (ev.sim_time, ev.priority, ev.sequence_id),
                    )
                    if (
                        reschedule_pending_wave
                        and abs(
                            validated_pio.order_arrival_interval_s
                            - old_pio.order_arrival_interval_s
                        )
                        > 1e-9
                        and chosen.sim_time > now
                    ):
                        chosen = SimEvent(
                            sim_time=round(now + validated_pio.order_arrival_interval_s, 6),
                            priority=chosen.priority,
                            sequence_id=chosen.sequence_id,
                            event_type=chosen.event_type,
                            entity_id=chosen.entity_id,
                            payload=dict(chosen.payload),
                        )
                    self.events.append(chosen)
                else:
                    seq = uow.states.next_event_sequence_id(state)
                    self.events.append(
                        SimEvent(
                            sim_time=round(now + validated_pio.order_arrival_interval_s, 6),
                            priority=10,
                            sequence_id=seq,
                            event_type=EventType.PIO_WAVE_ARRIVAL,
                        )
                    )

            heapq.heapify(self.events)

            state.sim_time = round(self.clock.sim_time, 6)
            state.hours_of_supply = self.scheduler.calculate_hours_of_supply(
                uow, self.state_id, self.config, state.sim_time
            )
            uow.states.save(state)
            self._sync_heap_to_db(uow)
            return state

    # =========================================================================
    # Checkpointing, Rewind & Genesis Restart
    # =========================================================================

    def _rebuild_in_memory_state(self, state: SimulationState, uow: UnitOfWork) -> None:
        """Re-initializes in-memory engine state (clock, RNG, PIO generator, min-heap) from DB state."""
        self.clock.sim_time = round(state.sim_time, 6)
        self.clock.status = state.status
        self.rng = uow.states.create_seeded_rng(state.master_seed, state.rng_state_json)

        if state.pio_config_json and state.pio_config_json.strip() not in ("", "{}"):
            loaded_pio_cfg = PIOGeneratorConfig.model_validate_json(state.pio_config_json)
            self.config = self.config.model_copy(update={"pio_generator": loaded_pio_cfg})
            effective_auto = loaded_pio_cfg.auto_generate_pios
        else:
            effective_auto = self.config.pio_generator.effective_auto_generate_pios()

        self.auto_generate_pios = (
            self._explicit_auto_generate_override
            if self._explicit_auto_generate_override is not None
            else bool(effective_auto)
        )
        old_generator = getattr(self, "generator", None)
        if old_generator is not None:
            old_generator.invalidate_catalog_cache()
        self.generator = PickingOrderGenerator(self.config.pio_generator, self.rng)

        records = uow.states.get_events(self.state_id)
        valid_event_types = {e.value for e in EventType}
        self.events = []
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

        self._orders_completed_in_slice = 0
        self._cases_picked_in_slice = 0
        self._pallets_depalletized_in_slice = 0

        if state.sim_time == 0.0:
            has_existing_log = (
                uow.session.exec(
                    select(MovementLog.id)
                    .where(MovementLog.state_id == self.state_id)
                    .limit(1)
                ).first()
                is not None
            )
            if not has_existing_log:
                all_lus = uow.inventory.get_loading_units(self.state_id)
                for lu in all_lus:
                    area = lu.current_area_type or StorageAreaType.HIGH_BAY_RESERVE
                    self.recorder.record_lu_storage_enter(uow, lu, area, 0.0)
                has_sample = (
                    uow.session.exec(
                        select(TelemetrySample.id)
                        .where(TelemetrySample.state_id == self.state_id)
                        .limit(1)
                    ).first()
                    is not None
                )
                if not has_sample:
                    self.recorder.record_telemetry_sample(uow, state, 0.0)

    def _prune_auto_checkpoints(self, uow: UnitOfWork) -> None:
        """Enforces max_retained_auto_checkpoints limit without pruning GENESIS or MANUAL checkpoints."""
        checkpoints = uow.states.list_checkpoints(self.state_id)
        auto_ckpts = [c for c in checkpoints if c.checkpoint_type == CheckpointType.AUTO]
        auto_ckpts.sort(key=lambda c: (c.sim_time, c.created_at))
        max_retained = self.config.clock.max_retained_auto_checkpoints
        if len(auto_ckpts) > max_retained:
            excess = len(auto_ckpts) - max_retained
            for old_ckpt in auto_ckpts[:excess]:
                uow.states.delete_checkpoint(old_ckpt)

    def create_checkpoint(
        self,
        checkpoint_name: str,
        checkpoint_type: CheckpointType = CheckpointType.MANUAL,
        uow: Optional[UnitOfWork] = None,
    ) -> SimulationCheckpoint:
        """Creates an immutable snapshot checkpoint and records SimulationCheckpoint."""
        if uow is not None:
            return self._create_checkpoint_in_uow(checkpoint_name, checkpoint_type, uow)
        with self.db.unit_of_work() as work:
            return self._create_checkpoint_in_uow(checkpoint_name, checkpoint_type, work)

    def _create_checkpoint_in_uow(
        self,
        checkpoint_name: str,
        checkpoint_type: CheckpointType,
        uow: UnitOfWork,
    ) -> SimulationCheckpoint:
        state = uow.states.get_by_id(self.state_id)
        if state is None:
            raise ValueError(f"SimulationState {self.state_id} not found")

        state.sim_time = round(self.clock.sim_time, 6)
        state.rng_state_json = uow.states.export_rng_state(self.rng)
        uow.states.save(state)

        self._sync_heap_to_db(uow)

        if uow.replay.get_telemetry_sample_at(self.state_id, state.sim_time) is None:
            self.recorder.record_telemetry_sample(uow, state, state.sim_time)

        ckpt = uow.states.create_checkpoint(
            active_state_id=self.state_id,
            checkpoint_name=checkpoint_name,
            checkpoint_type=checkpoint_type,
        )

        if checkpoint_type == CheckpointType.AUTO:
            self._prune_auto_checkpoints(uow)

        return ckpt

    def _persist_telemetry_sample_copy(
        self,
        uow: UnitOfWork,
        profile_id: UUID,
        source_sample: TelemetrySample,
        sim_time: float,
    ) -> TelemetrySample:
        """Copies a TelemetrySample onto self.state_id at sim_time using active MovementLogs for corridor flows."""
        t_start = max(0.0, sim_time - 60.0)
        has_active_logs = (
            uow.session.exec(
                select(MovementLog.id)
                .where(
                    MovementLog.state_id == self.state_id,
                    MovementLog.enter_sim_time <= sim_time,
                )
                .limit(1)
            ).first()
            is not None
        )
        if has_active_logs:
            flow_stmt = (
                select(MovementLog.corridor_id, func.count(MovementLog.id))
                .where(
                    MovementLog.state_id == self.state_id,
                    MovementLog.corridor_id.is_not(None),
                    MovementLog.enter_sim_time <= sim_time,
                )
                .where(
                    (MovementLog.exit_sim_time.is_(None))
                    | (MovementLog.exit_sim_time >= t_start)
                )
                .group_by(MovementLog.corridor_id)
            )
            flow_by_corridor: dict[CorridorId, float] = {}
            for f_cid, f_cnt in uow.session.exec(flow_stmt).all():
                if f_cid is not None:
                    cid_enum = f_cid if isinstance(f_cid, CorridorId) else CorridorId(f_cid)
                    flow_by_corridor[cid_enum] = float(f_cnt or 0)
            flow_a_fwd = flow_by_corridor.get(CorridorId.CORRIDOR_A_FORWARD, 0.0)
            flow_a_ret = flow_by_corridor.get(CorridorId.CORRIDOR_A_RETURN, 0.0)
            flow_b = flow_by_corridor.get(CorridorId.CORRIDOR_B, 0.0)
            flow_c = flow_by_corridor.get(CorridorId.CORRIDOR_C, 0.0)
            flow_d = flow_by_corridor.get(CorridorId.CORRIDOR_D, 0.0)
        else:
            flow_a_fwd = source_sample.corridor_a_fwd_lus_per_min
            flow_a_ret = source_sample.corridor_a_ret_lus_per_min
            flow_b = source_sample.corridor_b_lus_per_min
            flow_c = source_sample.corridor_c_lus_per_min
            flow_d = source_sample.corridor_d_lus_per_min

        copied = TelemetrySample(
            profile_id=profile_id,
            state_id=self.state_id,
            sim_time=sim_time,
            high_bay_pallets=source_sample.high_bay_pallets,
            scp_reserve_trays=source_sample.scp_reserve_trays,
            scp_reserve_max_trays=source_sample.scp_reserve_max_trays,
            scp_reserve_utilization_pct=source_sample.scp_reserve_utilization_pct,
            hours_of_supply=source_sample.hours_of_supply,
            shipping_buffer_pallets=source_sample.shipping_buffer_pallets,
            corridor_a_fwd_lus_per_min=flow_a_fwd,
            corridor_a_ret_lus_per_min=flow_a_ret,
            corridor_b_lus_per_min=flow_b,
            corridor_c_lus_per_min=flow_c,
            corridor_d_lus_per_min=flow_d,
            high_bay_pallets_by_item_json=source_sample.high_bay_pallets_by_item_json,
            scp_reserve_cases=source_sample.scp_reserve_cases,
            scp_reserve_cases_by_item_json=source_sample.scp_reserve_cases_by_item_json,
            active_repacking_stations=source_sample.active_repacking_stations,
            active_tpos=source_sample.active_tpos,
            active_picking_stations=source_sample.active_picking_stations,
        )
        uow.replay.add_telemetry_sample(copied)
        uow.session.flush()
        return copied

    def create_checkpoint_at_time(
        self,
        checkpoint_name: str,
        target_sim_time: Optional[float] = None,
        checkpoint_type: CheckpointType = CheckpointType.MANUAL,
    ) -> SimulationCheckpoint:
        """Creates a checkpoint at current or any historical timestamp [0, clock.sim_time] without mutating parent."""
        if target_sim_time is None:
            return self.create_checkpoint(checkpoint_name, checkpoint_type)

        T = round(float(target_sim_time), 6)
        now = round(float(self.clock.sim_time), 6)
        if T < 0.0 or T > now:
            raise InvalidRewindTargetError(
                f"Target sim_time {T} is out of bounds [0.0, {now}]"
            )
        if T == now:
            return self.create_checkpoint(checkpoint_name, checkpoint_type)

        # UoW 1: Resolve nearest prior checkpoint; fast-clone on exact hit or prepare isolated temp state
        with self.db.unit_of_work() as uow:
            active_state = uow.states.get_by_id(self.state_id)
            if active_state is None:
                raise ValueError(f"SimulationState {self.state_id} not found")

            nearest_ckpt = uow.states.find_nearest_checkpoint_before(self.state_id, T)
            if nearest_ckpt is None:
                raise InvalidRewindTargetError(f"No checkpoint found <= {T}")

            nearest_ckpt_id = nearest_ckpt.id
            nearest_ckpt_time = round(float(nearest_ckpt.sim_time), 6)

            if nearest_ckpt_time == T:
                new_snap = uow.states.clone_snapshot_for_checkpoint(
                    nearest_ckpt.snapshot_state_id,
                    f"{checkpoint_name}_snapshot",
                )
                ckpt = SimulationCheckpoint(
                    active_state_id=self.state_id,
                    snapshot_state_id=new_snap.id,
                    parent_checkpoint_id=nearest_ckpt_id,
                    checkpoint_name=checkpoint_name,
                    checkpoint_type=checkpoint_type,
                    sim_time=T,
                    event_seq_at_snapshot=new_snap.next_event_seq,
                    state_digest=nearest_ckpt.state_digest,
                )
                uow.states.save_checkpoint(ckpt)
                if uow.replay.get_telemetry_sample_at(self.state_id, T) is None:
                    snap_sample = self.recorder.record_telemetry_sample(uow, new_snap, T)
                    self._persist_telemetry_sample_copy(
                        uow, active_state.profile_id, snap_sample, T
                    )
                    uow.session.delete(snap_sample)
                    uow.session.flush()
                if checkpoint_type == CheckpointType.AUTO:
                    self._prune_auto_checkpoints(uow)
                return ckpt

            temp_state_id, snap_to_temp_map, nearest_rev_map = (
                uow.states.prepare_temp_state_from_checkpoint(
                    nearest_ckpt_id,
                    f"{checkpoint_name}_temp",
                )
            )

        # Outside UoW: deterministically replay temp_state up to T without locking SQLite
        try:
            temp_engine = SCPEngine(
                temp_state_id,
                self.config,
                self.db,
                auto_generate_pios=self._explicit_auto_generate_override,
            )
            temp_engine.run_slice(T)

            # UoW 2: Persist TelemetrySample on self.state_id if missing and finalize temp_state as snapshot
            with self.db.unit_of_work() as uow:
                active_state = uow.states.get_by_id(self.state_id)
                if active_state is None:
                    raise ValueError(f"SimulationState {self.state_id} not found")

                if uow.replay.get_telemetry_sample_at(self.state_id, T) is None:
                    temp_sample = uow.replay.get_telemetry_sample_at(temp_state_id, T)
                    if temp_sample is None:
                        temp_state = uow.states.get_by_id(temp_state_id)
                        if temp_state is not None:
                            temp_sample = self.recorder.record_telemetry_sample(
                                uow, temp_state, T
                            )
                    if temp_sample is not None:
                        self._persist_telemetry_sample_copy(
                            uow, active_state.profile_id, temp_sample, T
                        )

                ckpt = uow.states.finalize_temp_state_as_checkpoint(
                    active_state_id=self.state_id,
                    temp_state_id=temp_state_id,
                    checkpoint_name=checkpoint_name,
                    checkpoint_type=checkpoint_type,
                    parent_checkpoint_id=nearest_ckpt_id,
                    snap_to_temp_map=snap_to_temp_map,
                    snap_reverse_map=nearest_rev_map,
                )
                if checkpoint_type == CheckpointType.AUTO:
                    self._prune_auto_checkpoints(uow)
                return ckpt
        except Exception:
            with self.db.unit_of_work() as cleanup_uow:
                temp_state = cleanup_uow.states.get_by_id(temp_state_id)
                if temp_state is not None:
                    for tc in cleanup_uow.states.list_checkpoints(temp_state_id):
                        cleanup_uow.states.delete_checkpoint(tc)
                    cleanup_uow.states.delete(temp_state)
            raise

    def branch_from_checkpoint(
        self,
        checkpoint_id: UUID,
        new_state_name: Optional[str] = None,
    ) -> SimulationState:
        """Non-destructively creates an isolated SimulationState branched from checkpoint_id."""
        with self.db.unit_of_work() as uow:
            return uow.states.branch_from_checkpoint(checkpoint_id, new_state_name)

    def branch_at_time(
        self,
        target_sim_time: float,
        new_state_name: Optional[str] = None,
        checkpoint_name: Optional[str] = None,
    ) -> SimulationState:
        """Non-destructively branches into a new SimulationState at target_sim_time in [0, clock.sim_time]."""
        T = round(float(target_sim_time), 6)
        now = round(float(self.clock.sim_time), 6)
        if T < 0.0 or T > now:
            raise InvalidRewindTargetError(
                f"Target sim_time {T} is out of bounds [0.0, {now}]"
            )

        ckpt: Optional[SimulationCheckpoint] = None
        if checkpoint_name is None:
            with self.db.unit_of_work() as uow:
                matching = [
                    c
                    for c in uow.states.list_checkpoints(self.state_id)
                    if round(float(c.sim_time), 6) == T
                ]
                if matching:
                    matching.sort(key=lambda c: (c.created_at, c.event_seq_at_snapshot))
                    candidate = matching[-1]
                    if T < now or candidate.state_digest == uow.states.compute_state_digest(self.state_id):
                        ckpt = candidate

        if ckpt is None:
            ckpt = self.create_checkpoint_at_time(
                checkpoint_name=checkpoint_name or f"BRANCH_POINT_{T:.1f}s",
                target_sim_time=T,
                checkpoint_type=CheckpointType.MANUAL,
            )

        return self.branch_from_checkpoint(ckpt.id, new_state_name=new_state_name)

    def revert_to_checkpoint(
        self,
        checkpoint_id: UUID,
        prune_future_checkpoints: bool = True,
    ) -> SimulationState:
        """Reverts active simulation state to a previously saved checkpoint snapshot."""
        with self.db.unit_of_work() as uow:
            state = uow.states.restore_checkpoint_into_active(
                active_state_id=self.state_id,
                checkpoint_id=checkpoint_id,
                prune_future_checkpoints=prune_future_checkpoints,
            )
            self.recorder.prune_after_rewind(uow, self.state_id, state.sim_time)
            self._rebuild_in_memory_state(state, uow)
            return state

    def restart_from_genesis(self) -> SimulationState:
        """Resets active simulation state to t=0.0 GENESIS snapshot and prunes all subsequent checkpoints."""
        with self.db.unit_of_work() as uow:
            state = uow.states.reset_to_genesis(self.state_id)
            self.recorder.prune_after_rewind(uow, self.state_id, 0.0)
            self._rebuild_in_memory_state(state, uow)
            return state

    def rewind_to_time(
        self,
        target_sim_time: float,
        prune_future_checkpoints: bool = True,
    ) -> SimulationState:
        """Rewinds active state to an arbitrary historical virtual timestamp via nearest checkpoint rollback and replay."""
        current_sim_time = round(float(self.clock.sim_time), 6)
        target_sim_time = round(float(target_sim_time), 6)
        if target_sim_time < 0.0 or target_sim_time > current_sim_time:
            raise InvalidRewindTargetError(
                f"Target sim_time {target_sim_time} is out of bounds [0.0, {current_sim_time}]"
            )

        # Fast shortcuts (Doc 04:168-169)
        if target_sim_time == current_sim_time:
            with self.db.unit_of_work() as uow:
                state = uow.states.get_by_id(self.state_id)
                if state is None:
                    raise ValueError(f"State {self.state_id} not found")
                return state

        if target_sim_time == 0.0:
            return self.restart_from_genesis()

        # Find nearest checkpoint <= target_sim_time
        with self.db.unit_of_work() as uow:
            ckpt = uow.states.find_nearest_checkpoint_before(self.state_id, target_sim_time)
            if ckpt is None:
                raise InvalidRewindTargetError(f"No checkpoint found <= {target_sim_time}")
            ckpt_id = ckpt.id
            ckpt_time = round(ckpt.sim_time, 6)

        # Revert active state to nearest prior checkpoint
        self.revert_to_checkpoint(ckpt_id, prune_future_checkpoints=prune_future_checkpoints)

        # Deterministically replay events up to target_sim_time if checkpoint was strictly earlier
        if ckpt_time < target_sim_time:
            self.run_slice(target_sim_time)

        with self.db.unit_of_work() as uow:
            self.recorder.prune_after_rewind(uow, self.state_id, target_sim_time)
            state = uow.states.get_by_id(self.state_id)
            if state is None:
                raise ValueError(f"State {self.state_id} not found")
            return state
