"""SQLite persistence layer, SQLAlchemy engine management, and UnitOfWork pattern."""

from __future__ import annotations

import hashlib
import json
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Generator, List, Optional
from uuid import UUID, uuid4, uuid5

import numpy as np
from sqlalchemy import event, text
from sqlmodel import Session, SQLModel, create_engine, select

from warehouse_sim.src.models import (
    Item,
    LoadingAid,
    LoadingUnit,
    LoadingUnitCubature,
    LoadingUnitItem,
    OrderStatus,
    PackagingVersion,
    PickingOrder,
    PickingOrderLine,
    RepackingOrder,
    RepackingStation,
    SimulationCheckpoint,
    SimulationEventRecord,
    SimulationProfile,
    SimulationState,
    StationType,
    StorageArea,
    StorageAreaType,
    TransportOrder,
)


class DatabaseManager:
    """Manages the SQLite database engine, schema creation, and session generation."""

    def __init__(
        self,
        db_url: str = "sqlite:///warehouse_sim/data/warehouse_sim.db",
        echo: bool = False,
    ) -> None:
        self.db_url = db_url
        self.echo = echo

        connect_args = {}
        if self.db_url.startswith("sqlite"):
            connect_args["check_same_thread"] = False

        self.engine = create_engine(
            self.db_url,
            echo=self.echo,
            connect_args=connect_args,
        )

        self._configure_sqlite_pragmas()

    def _configure_sqlite_pragmas(self) -> None:
        """Attach SQLite connection listener to enforce WAL, busy_timeout, and foreign keys."""
        if self.db_url.startswith("sqlite"):
            @event.listens_for(self.engine, "connect")
            def set_sqlite_pragma(dbapi_connection, connection_record):
                cursor = dbapi_connection.cursor()
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.execute("PRAGMA journal_mode=WAL")
                cursor.execute("PRAGMA busy_timeout=5000")
                cursor.execute("PRAGMA synchronous=NORMAL")
                cursor.close()

    def create_db_and_tables(self) -> None:
        """Creates parent directory if file-backed SQLite and initializes all SQLModel tables."""
        if self.db_url.startswith("sqlite:///") and not self.db_url.startswith("sqlite:///:memory:"):
            file_path_str = self.db_url[len("sqlite:///") :]
            # Handle relative and absolute paths
            db_path = Path(file_path_str)
            db_path.parent.mkdir(parents=True, exist_ok=True)

        SQLModel.metadata.create_all(self.engine)

    def get_session(self) -> Session:
        """Returns a new SQLModel Session."""
        return Session(self.engine, expire_on_commit=False)

    @contextmanager
    def unit_of_work(self) -> Generator[UnitOfWork, None, None]:
        """Provides a transactional UnitOfWork context manager with auto-commit/rollback."""
        with Session(self.engine, expire_on_commit=False) as session:
            uow = UnitOfWork(session)
            try:
                yield uow
                if not uow.committed:
                    uow.commit()
            except Exception:
                uow.rollback()
                raise


# =====================================================================
# Repositories
# =====================================================================

class ProfileRepository:
    """CRUD operations for SimulationProfile entities."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def get_by_id(self, profile_id: UUID) -> Optional[SimulationProfile]:
        return self.session.get(SimulationProfile, profile_id)

    def get_by_name(self, profile_name: str) -> Optional[SimulationProfile]:
        stmt = select(SimulationProfile).where(SimulationProfile.profile_name == profile_name)
        return self.session.exec(stmt).first()

    def list_all(self) -> List[SimulationProfile]:
        stmt = select(SimulationProfile)
        return list(self.session.exec(stmt).all())

    def save(self, profile: SimulationProfile) -> SimulationProfile:
        self.session.add(profile)
        self.session.flush()
        return profile

    def delete(self, profile: SimulationProfile) -> None:
        self.session.delete(profile)
        self.session.flush()


class StateRepository:
    """Operations for SimulationState, Checkpoints, and Event Records."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def get_by_id(self, state_id: UUID) -> Optional[SimulationState]:
        return self.session.get(SimulationState, state_id)

    def list_states_for_profile(self, profile_id: UUID) -> List[SimulationState]:
        stmt = select(SimulationState).where(SimulationState.profile_id == profile_id)
        return list(self.session.exec(stmt).all())

    def save(self, state: SimulationState) -> SimulationState:
        self.session.add(state)
        self.session.flush()
        return state

    def delete(self, state: SimulationState) -> None:
        self.session.delete(state)
        self.session.flush()

    def get_checkpoint(self, checkpoint_id: UUID) -> Optional[SimulationCheckpoint]:
        return self.session.get(SimulationCheckpoint, checkpoint_id)

    def list_checkpoints(self, active_state_id: UUID) -> List[SimulationCheckpoint]:
        stmt = (
            select(SimulationCheckpoint)
            .where(SimulationCheckpoint.active_state_id == active_state_id)
            .order_by(SimulationCheckpoint.sim_time)
        )
        return list(self.session.exec(stmt).all())

    def save_checkpoint(self, checkpoint: SimulationCheckpoint) -> SimulationCheckpoint:
        self.session.add(checkpoint)
        self.session.flush()
        return checkpoint

    def delete_checkpoint(self, checkpoint: SimulationCheckpoint) -> None:
        self.session.delete(checkpoint)
        self.session.flush()

    def get_events(self, state_id: UUID) -> List[SimulationEventRecord]:
        stmt = (
            select(SimulationEventRecord)
            .where(SimulationEventRecord.state_id == state_id)
            .order_by(
                SimulationEventRecord.sim_time,
                SimulationEventRecord.priority,
                SimulationEventRecord.sequence_id,
            )
        )
        return list(self.session.exec(stmt).all())

    def save_event(self, event: SimulationEventRecord) -> SimulationEventRecord:
        self.session.add(event)
        self.session.flush()
        return event

    def generate_deterministic_id(self, state: SimulationState, entity_prefix: str) -> tuple[UUID, int]:
        """Increments state.next_entity_seq and returns (uuid5(state.id, f'{entity_prefix}:{seq}'), seq)."""
        seq = state.next_entity_seq
        state.next_entity_seq += 1
        deterministic_id = uuid5(state.id, f"{entity_prefix}:{seq}")
        return deterministic_id, seq

    def next_event_sequence_id(self, state: SimulationState) -> int:
        """Increments and returns state.next_event_seq."""
        seq = state.next_event_seq
        state.next_event_seq += 1
        return seq

    def export_rng_state(self, rng: np.random.Generator) -> str:
        """Serializes the exact PCG64 bit_generator state to a JSON string."""
        return json.dumps(rng.bit_generator.state)

    def create_seeded_rng(self, master_seed: int, rng_state_json: Optional[str] = None) -> np.random.Generator:
        """Creates a numpy PCG64 Generator, optionally restoring from serialized JSON state."""
        bit_gen = np.random.PCG64(master_seed)
        if rng_state_json and rng_state_json != "{}":
            bit_gen.state = json.loads(rng_state_json)
        return np.random.Generator(bit_gen)


class InventoryRepository:
    """Operations for Item, LoadingAid, Cubature, StorageArea, and LoadingUnit entities."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def save(self, entity: Any) -> Any:
        self.session.add(entity)
        self.session.flush()
        return entity

    # Item
    def get_items(self, state_id: UUID) -> List[Item]:
        stmt = select(Item).where(Item.state_id == state_id)
        return list(self.session.exec(stmt).all())

    def get_item_by_number(self, state_id: UUID, item_number: str) -> Optional[Item]:
        stmt = select(Item).where(Item.state_id == state_id, Item.item_number == item_number)
        return self.session.exec(stmt).first()

    def save_item(self, item: Item) -> Item:
        self.session.add(item)
        self.session.flush()
        return item

    # PackagingVersion
    def get_packaging_versions(self, state_id: UUID, item_id: Optional[UUID] = None) -> List[PackagingVersion]:
        stmt = select(PackagingVersion).where(PackagingVersion.state_id == state_id)
        if item_id:
            stmt = stmt.where(PackagingVersion.item_id == item_id)
        return list(self.session.exec(stmt).all())

    def save_packaging_version(self, pkv: PackagingVersion) -> PackagingVersion:
        self.session.add(pkv)
        self.session.flush()
        return pkv

    # LoadingAid
    def get_loading_aids(self, state_id: UUID) -> List[LoadingAid]:
        stmt = select(LoadingAid).where(LoadingAid.state_id == state_id)
        return list(self.session.exec(stmt).all())

    def get_loading_aid_by_code(self, state_id: UUID, code: str) -> Optional[LoadingAid]:
        stmt = select(LoadingAid).where(LoadingAid.state_id == state_id, LoadingAid.code == code)
        return self.session.exec(stmt).first()

    def save_loading_aid(self, aid: LoadingAid) -> LoadingAid:
        self.session.add(aid)
        self.session.flush()
        return aid

    # LoadingUnitCubature
    def get_cubatures(self, state_id: UUID) -> List[LoadingUnitCubature]:
        stmt = select(LoadingUnitCubature).where(LoadingUnitCubature.state_id == state_id)
        return list(self.session.exec(stmt).all())

    def get_cubature_by_name(self, state_id: UUID, name: str) -> Optional[LoadingUnitCubature]:
        stmt = select(LoadingUnitCubature).where(LoadingUnitCubature.state_id == state_id, LoadingUnitCubature.name == name)
        return self.session.exec(stmt).first()

    def save_cubature(self, cubature: LoadingUnitCubature) -> LoadingUnitCubature:
        self.session.add(cubature)
        self.session.flush()
        return cubature

    # StorageArea
    def get_storage_areas(self, state_id: UUID) -> List[StorageArea]:
        stmt = select(StorageArea).where(StorageArea.state_id == state_id)
        return list(self.session.exec(stmt).all())

    def get_storage_area_by_type(self, state_id: UUID, area_type: StorageAreaType) -> Optional[StorageArea]:
        stmt = select(StorageArea).where(StorageArea.state_id == state_id, StorageArea.area_type == area_type)
        return self.session.exec(stmt).first()

    def save_storage_area(self, area: StorageArea) -> StorageArea:
        self.session.add(area)
        self.session.flush()
        return area

    # LoadingUnit
    def get_loading_units(
        self,
        state_id: UUID,
        area_type: Optional[StorageAreaType] = None,
    ) -> List[LoadingUnit]:
        stmt = select(LoadingUnit).where(LoadingUnit.state_id == state_id)
        if area_type:
            stmt = stmt.where(LoadingUnit.current_area_type == area_type)
        return list(self.session.exec(stmt).all())

    def get_loading_unit_by_barcode(self, state_id: UUID, barcode: str) -> Optional[LoadingUnit]:
        stmt = select(LoadingUnit).where(LoadingUnit.state_id == state_id, LoadingUnit.lu_barcode == barcode)
        return self.session.exec(stmt).first()

    def save_loading_unit(self, lu: LoadingUnit) -> LoadingUnit:
        self.session.add(lu)
        self.session.flush()
        return lu

    # LoadingUnitItem
    def get_loading_unit_items(self, lu_id: UUID) -> List[LoadingUnitItem]:
        stmt = select(LoadingUnitItem).where(LoadingUnitItem.lu_id == lu_id)
        return list(self.session.exec(stmt).all())

    def save_loading_unit_item(self, lui: LoadingUnitItem) -> LoadingUnitItem:
        self.session.add(lui)
        self.session.flush()
        return lui


class OrderRepository:
    """Operations for RepackingOrder, PickingOrder, PickingOrderLine, and TransportOrder entities."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def save(self, entity: Any) -> Any:
        self.session.add(entity)
        self.session.flush()
        return entity

    # RepackingOrder
    def get_repacking_orders(
        self,
        state_id: UUID,
        status: Optional[OrderStatus] = None,
    ) -> List[RepackingOrder]:
        stmt = select(RepackingOrder).where(RepackingOrder.state_id == state_id)
        if status:
            stmt = stmt.where(RepackingOrder.status == status)
        return list(self.session.exec(stmt).all())

    def save_repacking_order(self, rpo: RepackingOrder) -> RepackingOrder:
        self.session.add(rpo)
        self.session.flush()
        return rpo

    # PickingOrder
    def get_picking_orders(
        self,
        state_id: UUID,
        status: Optional[OrderStatus] = None,
    ) -> List[PickingOrder]:
        stmt = select(PickingOrder).where(PickingOrder.state_id == state_id)
        if status:
            stmt = stmt.where(PickingOrder.status == status)
        return list(self.session.exec(stmt).all())

    def save_picking_order(self, pio: PickingOrder) -> PickingOrder:
        self.session.add(pio)
        self.session.flush()
        return pio

    # PickingOrderLine
    def get_picking_order_lines(self, pio_id: UUID) -> List[PickingOrderLine]:
        stmt = (
            select(PickingOrderLine)
            .where(PickingOrderLine.pio_id == pio_id)
            .order_by(PickingOrderLine.sequence_index)
        )
        return list(self.session.exec(stmt).all())

    def save_picking_order_line(self, line: PickingOrderLine) -> PickingOrderLine:
        self.session.add(line)
        self.session.flush()
        return line

    # TransportOrder
    def get_transport_orders(
        self,
        state_id: UUID,
        status: Optional[OrderStatus] = None,
    ) -> List[TransportOrder]:
        stmt = select(TransportOrder).where(TransportOrder.state_id == state_id)
        if status:
            stmt = stmt.where(TransportOrder.status == status)
        return list(self.session.exec(stmt).all())

    def save_transport_order(self, tpo: TransportOrder) -> TransportOrder:
        self.session.add(tpo)
        self.session.flush()
        return tpo


class StationRepository:
    """Operations for RepackingStation entities."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def get_stations(
        self,
        state_id: UUID,
        station_type: Optional[StationType] = None,
    ) -> List[RepackingStation]:
        stmt = select(RepackingStation).where(RepackingStation.state_id == state_id)
        if station_type:
            stmt = stmt.where(RepackingStation.station_type == station_type)
        return list(self.session.exec(stmt).all())

    def get_station_by_code(self, state_id: UUID, code: str) -> Optional[RepackingStation]:
        stmt = select(RepackingStation).where(
            RepackingStation.state_id == state_id,
            RepackingStation.station_code == code,
        )
        return self.session.exec(stmt).first()

    def save_station(self, station: RepackingStation) -> RepackingStation:
        self.session.add(station)
        self.session.flush()
        return station

    def save(self, station: RepackingStation) -> RepackingStation:
        return self.save_station(station)


# =====================================================================
# Unit Of Work
# =====================================================================

class UnitOfWork:
    """Atomic transactional unit wrapping session repositories."""

    def __init__(self, session: Session) -> None:
        self.session = session
        self.profiles = ProfileRepository(session)
        self.states = StateRepository(session)
        self.inventory = InventoryRepository(session)
        self.orders = OrderRepository(session)
        self.stations = StationRepository(session)
        self.committed = False

    def commit(self) -> None:
        """Flushes and commits the session changes."""
        self.session.commit()
        self.committed = True

    def rollback(self) -> None:
        """Rolls back the current session."""
        self.session.rollback()

    def __enter__(self) -> UnitOfWork:
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        if exc_type is not None:
            self.rollback()
        else:
            if not self.committed:
                self.commit()
