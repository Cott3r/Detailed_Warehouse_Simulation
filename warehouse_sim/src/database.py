"""SQLite persistence layer, SQLAlchemy engine management, and UnitOfWork pattern."""

from __future__ import annotations

import hashlib
import json
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Generator, List, Optional, Sequence
from uuid import UUID, uuid4, uuid5

import numpy as np
from sqlalchemy import delete, event, text
from sqlmodel import Session, SQLModel, create_engine, select

from warehouse_sim.src.models import (
    CheckpointType,
    CorridorId,
    Item,
    LoadingAid,
    LoadingUnit,
    LoadingUnitCubature,
    LoadingUnitItem,
    LUStateType,
    MovementLog,
    OrderStatus,
    PackagingVersion,
    PickingOrder,
    PickingOrderLine,
    RepackingOrder,
    RepackingStation,
    SimulationCheckpoint,
    SimulationEventRecord,
    SimulationProfile,
    SimulationRunStatus,
    SimulationState,
    StationType,
    StationVisualStatus,
    StorageArea,
    StorageAreaType,
    TelemetrySample,
    TransportOrder,
)


def _bulk_insert_chunked(
    session: Session,
    model_cls: type[Any],
    rows: list[dict[str, Any]],
    chunk_size: int = 5000,
) -> None:
    """Inserts mapping dicts in bounded chunks via SQLAlchemy bulk_insert_mappings."""
    if not rows:
        return
    for idx in range(0, len(rows), chunk_size):
        chunk = rows[idx : idx + chunk_size]
        if chunk:
            session.bulk_insert_mappings(model_cls, chunk)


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

        if self.db_url.startswith("sqlite"):
            column_migrations: dict[str, list[tuple[str, str, Optional[str]]]] = {
                "transportorder": [
                    ("lane_index", "INTEGER", None),
                ],
                "movementlog": [
                    ("lane_index", "INTEGER", None),
                ],
                "simulationstate": [
                    ("pio_config_json", "TEXT NOT NULL DEFAULT '{}'", None),
                    ("exact_wave_cursor", "INTEGER NOT NULL DEFAULT 0", None),
                    ("parent_state_id", "CHAR(32)", "ix_simulationstate_parent_state_id"),
                    ("parent_checkpoint_id", "CHAR(32)", "ix_simulationstate_parent_checkpoint_id"),
                ],
                "simulationcheckpoint": [
                    ("parent_checkpoint_id", "CHAR(32)", "ix_simulationcheckpoint_parent_checkpoint_id"),
                ],
                "telemetrysample": [
                    ("high_bay_pallets_by_item_json", "TEXT NOT NULL DEFAULT '{}'", None),
                    ("scp_reserve_cases", "INTEGER NOT NULL DEFAULT 0", None),
                    ("scp_reserve_cases_by_item_json", "TEXT NOT NULL DEFAULT '{}'", None),
                    ("active_repacking_stations", "INTEGER NOT NULL DEFAULT 0", None),
                    ("active_tpos", "INTEGER NOT NULL DEFAULT 0", None),
                    ("active_picking_stations", "INTEGER NOT NULL DEFAULT 0", None),
                ],
            }
            index_migrations: list[tuple[str, str, str]] = [
                ("packagingversion", "ix_pkv_state_item", "state_id, item_id"),
                ("loadingunit", "ix_lu_state_area", "state_id, current_area_type"),
                ("loadingunit", "ix_lu_state_order", "state_id, allocated_to_order_id"),
                ("loadingunititem", "ix_lui_state_item", "state_id, item_id"),
                ("repackingorder", "ix_rpo_state_status", "state_id, status"),
                ("pickingorder", "ix_pio_state_status", "state_id, status"),
                ("transportorder", "ix_tpo_state_status", "state_id, status"),
                (
                    "movementlog",
                    "ix_movement_state_corridor_time",
                    "state_id, corridor_id, enter_sim_time, exit_sim_time",
                ),
                (
                    "movementlog",
                    "ix_movement_state_type_loc",
                    "state_id, state_type, location_or_source",
                ),
            ]
            with self.engine.begin() as conn:
                table_columns_cache: dict[str, set[str]] = {}

                def _get_table_columns(tbl: str) -> set[str]:
                    if tbl not in table_columns_cache:
                        res = conn.exec_driver_sql(f"PRAGMA table_info({tbl})")
                        table_columns_cache[tbl] = {row[1] for row in res.fetchall()}
                    return table_columns_cache[tbl]

                for table_name, migrations in column_migrations.items():
                    existing_columns = _get_table_columns(table_name)
                    if not existing_columns:
                        continue
                    for column_name, column_sql_def, index_name in migrations:
                        if column_name not in existing_columns:
                            conn.exec_driver_sql(
                                f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_sql_def}"
                            )
                            existing_columns.add(column_name)
                        if index_name:
                            conn.exec_driver_sql(
                                f"CREATE INDEX IF NOT EXISTS {index_name} ON {table_name} ({column_name})"
                            )

                for table_name, index_name, cols in index_migrations:
                    if not _get_table_columns(table_name):
                        continue
                    conn.exec_driver_sql(
                        f"CREATE INDEX IF NOT EXISTS {index_name} ON {table_name} ({cols})"
                    )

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

    @staticmethod
    def _remap_payload_json(
        payload_json: str,
        lookup: dict[UUID, Any],
        stringify: bool = True,
    ) -> str:
        """Remaps UUID string values inside a JSON dict payload using lookup; leaves unmatched/non-dict payloads unchanged."""
        if not payload_json or not lookup:
            return payload_json
        try:
            parsed = json.loads(payload_json)
        except (TypeError, ValueError):
            return payload_json
        if not isinstance(parsed, dict):
            return payload_json

        changed = False

        def _transform(value: Any) -> Any:
            nonlocal changed
            if isinstance(value, str):
                try:
                    uid = UUID(value)
                except (ValueError, TypeError, AttributeError):
                    return value
                if uid in lookup:
                    changed = True
                    replacement = lookup[uid]
                    return str(replacement) if stringify else replacement
                return value
            if isinstance(value, dict):
                return {k: _transform(v) for k, v in value.items()}
            if isinstance(value, list):
                return [_transform(item) for item in value]
            return value

        remapped = _transform(parsed)
        if not changed:
            return payload_json
        return json.dumps(remapped, sort_keys=True)

    def _get_checkpoint_id_map(self, snapshot_state_id: UUID) -> dict[str, str]:
        """Loads the _CHECKPOINT_ID_MAP payload stored on a checkpoint snapshot state."""
        map_event = self.session.exec(
            select(SimulationEventRecord).where(
                SimulationEventRecord.state_id == snapshot_state_id,
                SimulationEventRecord.event_type == "_CHECKPOINT_ID_MAP",
            )
        ).first()
        if not map_event or not map_event.payload_json:
            return {}
        try:
            parsed = json.loads(map_event.payload_json)
        except (TypeError, ValueError):
            return {}
        return parsed if isinstance(parsed, dict) else {}

    @staticmethod
    def _build_cloned_state(
        source_state: SimulationState,
        state_name: str,
        is_checkpoint_snapshot: bool,
        parent_state_id: Optional[UUID] = None,
        parent_checkpoint_id: Optional[UUID] = None,
        genesis_checkpoint_id: Optional[UUID] = None,
        status: Optional[SimulationRunStatus] = None,
    ) -> SimulationState:
        """Creates an unpersisted SimulationState copying simulation scalars from source_state."""
        return SimulationState(
            profile_id=source_state.profile_id,
            genesis_checkpoint_id=genesis_checkpoint_id,
            parent_state_id=parent_state_id,
            parent_checkpoint_id=parent_checkpoint_id,
            state_name=state_name,
            is_checkpoint_snapshot=is_checkpoint_snapshot,
            sim_time=source_state.sim_time,
            speed_multiplier=source_state.speed_multiplier,
            status=status if status is not None else source_state.status,
            hours_of_supply=source_state.hours_of_supply,
            master_seed=source_state.master_seed,
            rng_state_json=source_state.rng_state_json,
            pio_config_json=source_state.pio_config_json,
            exact_wave_cursor=source_state.exact_wave_cursor,
            next_entity_seq=source_state.next_entity_seq,
            next_event_seq=source_state.next_event_seq,
            state_digest=source_state.state_digest,
        )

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
        children = list(
            self.session.exec(
                select(SimulationCheckpoint).where(
                    SimulationCheckpoint.active_state_id == checkpoint.active_state_id,
                    SimulationCheckpoint.parent_checkpoint_id == checkpoint.id,
                )
            ).all()
        )
        for child in children:
            child.parent_checkpoint_id = checkpoint.parent_checkpoint_id
            self.session.add(child)
        self.session.flush()

        snap_id = checkpoint.snapshot_state_id
        self.session.delete(checkpoint)
        self.session.flush()
        snap_state = self.get_by_id(snap_id)
        if snap_state:
            self.session.delete(snap_state)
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

    def _copy_child_entities(
        self,
        source_state_id: UUID,
        target_state_id: UUID,
        target_id_override_map: dict[str, str],
        is_checkpoint_snapshot: bool,
    ) -> dict[UUID, UUID]:
        """Clones all child entities belonging to source_state_id into target_state_id."""
        storage_areas = self.session.exec(
            select(
                StorageArea.id,
                StorageArea.area_type,
                StorageArea.name,
                StorageArea.max_capacity_units,
                StorageArea.current_units_count,
                StorageArea.reserved_inbound_count,
            ).where(StorageArea.state_id == source_state_id)
        ).all()
        stations = self.session.exec(
            select(
                RepackingStation.id,
                RepackingStation.station_code,
                RepackingStation.station_type,
                RepackingStation.operator_type,
                RepackingStation.processing_time_per_unit_s,
                RepackingStation.is_busy,
                RepackingStation.active_order_id,
                RepackingStation.available_at_sim_time,
            ).where(RepackingStation.state_id == source_state_id)
        ).all()
        loading_aids = self.session.exec(
            select(
                LoadingAid.id,
                LoadingAid.code,
                LoadingAid.aid_type,
                LoadingAid.tare_weight_kg,
                LoadingAid.own_volume_m3,
            ).where(LoadingAid.state_id == source_state_id)
        ).all()
        cubatures = self.session.exec(
            select(
                LoadingUnitCubature.id,
                LoadingUnitCubature.loading_aid_id,
                LoadingUnitCubature.name,
                LoadingUnitCubature.max_base_area_m2,
                LoadingUnitCubature.max_height_m,
                LoadingUnitCubature.max_total_volume_m3,
                LoadingUnitCubature.max_load_volume_m3,
                LoadingUnitCubature.max_weight_kg,
            ).where(LoadingUnitCubature.state_id == source_state_id)
        ).all()
        items = self.session.exec(
            select(
                Item.id,
                Item.item_number,
                Item.name,
                Item.description,
                Item.weight_kg_per_case,
                Item.abc_class,
                Item.default_pkv_id,
            ).where(Item.state_id == source_state_id)
        ).all()
        pkvs = self.session.exec(
            select(
                PackagingVersion.id,
                PackagingVersion.item_id,
                PackagingVersion.version_code,
                PackagingVersion.layers_per_pallet,
                PackagingVersion.cases_per_layer,
                PackagingVersion.cases_per_pallet,
                PackagingVersion.case_length_m,
                PackagingVersion.case_width_m,
                PackagingVersion.case_height_m,
                PackagingVersion.case_volume_m3,
                PackagingVersion.robot_depalletizable,
                PackagingVersion.robot_palletizable,
            ).where(PackagingVersion.state_id == source_state_id)
        ).all()
        lus = self.session.exec(
            select(
                LoadingUnit.id,
                LoadingUnit.lu_barcode,
                LoadingUnit.loading_aid_id,
                LoadingUnit.cubature_id,
                LoadingUnit.current_area_type,
                LoadingUnit.current_station_id,
                LoadingUnit.in_transit_tpo_id,
                LoadingUnit.is_homogeneous,
                LoadingUnit.is_robot_compatible,
                LoadingUnit.current_load_volume_m3,
                LoadingUnit.current_total_volume_m3,
                LoadingUnit.allocated_to_order_id,
            ).where(LoadingUnit.state_id == source_state_id)
        ).all()
        lu_items = self.session.exec(
            select(
                LoadingUnitItem.id,
                LoadingUnitItem.lu_id,
                LoadingUnitItem.item_id,
                LoadingUnitItem.pkv_id,
                LoadingUnitItem.case_quantity,
                LoadingUnitItem.layer_quantity,
            ).where(LoadingUnitItem.state_id == source_state_id)
        ).all()
        rpos = self.session.exec(
            select(
                RepackingOrder.id,
                RepackingOrder.rpo_number,
                RepackingOrder.item_id,
                RepackingOrder.pkv_id,
                RepackingOrder.source_lu_id,
                RepackingOrder.target_station_id,
                RepackingOrder.target_loading_aid_id,
                RepackingOrder.target_cubature_id,
                RepackingOrder.layers_to_repack,
                RepackingOrder.cases_to_yield,
                RepackingOrder.layers_completed,
                RepackingOrder.status,
                RepackingOrder.planned_start_time,
                RepackingOrder.estimated_duration,
                RepackingOrder.planned_finish_time,
                RepackingOrder.latest_finish_time,
                RepackingOrder.actual_start_time,
                RepackingOrder.actual_finish_time,
            ).where(RepackingOrder.state_id == source_state_id)
        ).all()
        pios = self.session.exec(
            select(
                PickingOrder.id,
                PickingOrder.pio_number,
                PickingOrder.target_station_id,
                PickingOrder.outbound_lu_id,
                PickingOrder.target_cubature_id,
                PickingOrder.status,
                PickingOrder.total_cases_required,
                PickingOrder.total_cases_picked,
                PickingOrder.planned_start_time,
                PickingOrder.estimated_duration,
                PickingOrder.planned_finish_time,
                PickingOrder.latest_finish_time,
                PickingOrder.actual_start_time,
                PickingOrder.actual_finish_time,
            ).where(PickingOrder.state_id == source_state_id)
        ).all()
        pio_lines = self.session.exec(
            select(
                PickingOrderLine.id,
                PickingOrderLine.pio_id,
                PickingOrderLine.item_id,
                PickingOrderLine.pkv_id,
                PickingOrderLine.cases_required,
                PickingOrderLine.cases_allocated_in_reserve,
                PickingOrderLine.cases_picked,
                PickingOrderLine.sequence_index,
            ).where(PickingOrderLine.state_id == source_state_id)
        ).all()
        tpos = self.session.exec(
            select(
                TransportOrder.id,
                TransportOrder.tpo_number,
                TransportOrder.lu_id,
                TransportOrder.related_rpo_id,
                TransportOrder.related_pio_id,
                TransportOrder.source_zone,
                TransportOrder.target_zone,
                TransportOrder.priority,
                TransportOrder.transit_duration_s,
                TransportOrder.status,
                TransportOrder.release_time,
                TransportOrder.start_time,
                TransportOrder.arrival_time,
                TransportOrder.lane_index,
            ).where(TransportOrder.state_id == source_state_id)
        ).all()
        events = self.session.exec(
            select(
                SimulationEventRecord.id,
                SimulationEventRecord.sequence_id,
                SimulationEventRecord.sim_time,
                SimulationEventRecord.priority,
                SimulationEventRecord.event_type,
                SimulationEventRecord.entity_id,
                SimulationEventRecord.payload_json,
            ).where(SimulationEventRecord.state_id == source_state_id)
        ).all()

        id_map: dict[UUID, UUID] = {}
        reverse_id_map: dict[str, str] = {}

        for table_rows in (
            storage_areas,
            stations,
            loading_aids,
            cubatures,
            items,
            pkvs,
            lus,
            lu_items,
            rpos,
            pios,
            pio_lines,
            tpos,
            events,
        ):
            for entity in table_rows:
                old_id = entity.id
                old_id_str = str(old_id)
                if old_id_str in target_id_override_map:
                    new_id = UUID(target_id_override_map[old_id_str])
                else:
                    new_id = uuid5(target_state_id, old_id_str)
                id_map[old_id] = new_id
                reverse_id_map[str(new_id)] = old_id_str

        def remap(val: Optional[UUID]) -> Optional[UUID]:
            if val is None:
                return None
            mapped = id_map.get(val)
            if mapped is not None:
                return mapped
            return uuid5(target_state_id, str(val))

        # Stage 1: StorageArea, RepackingStation, LoadingAid, Item (default_pkv_id has no SQLite FK constraint)
        sa_rows = [
            {
                "id": remap(sa.id),
                "state_id": target_state_id,
                "area_type": sa.area_type,
                "name": sa.name,
                "max_capacity_units": sa.max_capacity_units,
                "current_units_count": sa.current_units_count,
                "reserved_inbound_count": sa.reserved_inbound_count,
            }
            for sa in storage_areas
        ]
        st_rows = [
            {
                "id": remap(st.id),
                "state_id": target_state_id,
                "station_code": st.station_code,
                "station_type": st.station_type,
                "operator_type": st.operator_type,
                "processing_time_per_unit_s": st.processing_time_per_unit_s,
                "is_busy": st.is_busy,
                "active_order_id": remap(st.active_order_id),
                "available_at_sim_time": st.available_at_sim_time,
            }
            for st in stations
        ]
        la_rows = [
            {
                "id": remap(la.id),
                "state_id": target_state_id,
                "code": la.code,
                "aid_type": la.aid_type,
                "tare_weight_kg": la.tare_weight_kg,
                "own_volume_m3": la.own_volume_m3,
            }
            for la in loading_aids
        ]
        item_rows = [
            {
                "id": remap(it.id),
                "state_id": target_state_id,
                "item_number": it.item_number,
                "name": it.name,
                "description": it.description,
                "weight_kg_per_case": it.weight_kg_per_case,
                "abc_class": it.abc_class,
                "default_pkv_id": remap(it.default_pkv_id),
            }
            for it in items
        ]
        _bulk_insert_chunked(self.session, StorageArea, sa_rows)
        _bulk_insert_chunked(self.session, RepackingStation, st_rows)
        _bulk_insert_chunked(self.session, LoadingAid, la_rows)
        _bulk_insert_chunked(self.session, Item, item_rows)
        self.session.flush()

        # Stage 2: LoadingUnitCubature (FK loadingaid), PackagingVersion (FK item)
        cub_rows = [
            {
                "id": remap(cub.id),
                "state_id": target_state_id,
                "loading_aid_id": remap(cub.loading_aid_id),
                "name": cub.name,
                "max_base_area_m2": cub.max_base_area_m2,
                "max_height_m": cub.max_height_m,
                "max_total_volume_m3": cub.max_total_volume_m3,
                "max_load_volume_m3": cub.max_load_volume_m3,
                "max_weight_kg": cub.max_weight_kg,
            }
            for cub in cubatures
        ]
        pkv_rows = [
            {
                "id": remap(pkv.id),
                "state_id": target_state_id,
                "item_id": remap(pkv.item_id),
                "version_code": pkv.version_code,
                "layers_per_pallet": pkv.layers_per_pallet,
                "cases_per_layer": pkv.cases_per_layer,
                "cases_per_pallet": pkv.cases_per_pallet,
                "case_length_m": pkv.case_length_m,
                "case_width_m": pkv.case_width_m,
                "case_height_m": pkv.case_height_m,
                "case_volume_m3": pkv.case_volume_m3,
                "robot_depalletizable": pkv.robot_depalletizable,
                "robot_palletizable": pkv.robot_palletizable,
            }
            for pkv in pkvs
        ]
        _bulk_insert_chunked(self.session, LoadingUnitCubature, cub_rows)
        _bulk_insert_chunked(self.session, PackagingVersion, pkv_rows)
        self.session.flush()

        # Stage 3: LoadingUnit (FK loadingaid, cubature), RepackingOrder, PickingOrder
        lu_rows = [
            {
                "id": remap(lu.id),
                "state_id": target_state_id,
                "lu_barcode": lu.lu_barcode,
                "loading_aid_id": remap(lu.loading_aid_id),
                "cubature_id": remap(lu.cubature_id),
                "current_area_type": lu.current_area_type,
                "current_station_id": remap(lu.current_station_id),
                "in_transit_tpo_id": remap(lu.in_transit_tpo_id),
                "is_homogeneous": lu.is_homogeneous,
                "is_robot_compatible": lu.is_robot_compatible,
                "current_load_volume_m3": lu.current_load_volume_m3,
                "current_total_volume_m3": lu.current_total_volume_m3,
                "allocated_to_order_id": remap(lu.allocated_to_order_id),
            }
            for lu in lus
        ]
        rpo_rows = [
            {
                "id": remap(rpo.id),
                "state_id": target_state_id,
                "rpo_number": rpo.rpo_number,
                "item_id": remap(rpo.item_id),
                "pkv_id": remap(rpo.pkv_id),
                "source_lu_id": remap(rpo.source_lu_id),
                "target_station_id": remap(rpo.target_station_id),
                "target_loading_aid_id": remap(rpo.target_loading_aid_id),
                "target_cubature_id": remap(rpo.target_cubature_id),
                "layers_to_repack": rpo.layers_to_repack,
                "cases_to_yield": rpo.cases_to_yield,
                "layers_completed": rpo.layers_completed,
                "status": rpo.status,
                "planned_start_time": rpo.planned_start_time,
                "estimated_duration": rpo.estimated_duration,
                "planned_finish_time": rpo.planned_finish_time,
                "latest_finish_time": rpo.latest_finish_time,
                "actual_start_time": rpo.actual_start_time,
                "actual_finish_time": rpo.actual_finish_time,
            }
            for rpo in rpos
        ]
        pio_rows = [
            {
                "id": remap(pio.id),
                "state_id": target_state_id,
                "pio_number": pio.pio_number,
                "target_station_id": remap(pio.target_station_id),
                "outbound_lu_id": remap(pio.outbound_lu_id),
                "target_cubature_id": remap(pio.target_cubature_id),
                "status": pio.status,
                "total_cases_required": pio.total_cases_required,
                "total_cases_picked": pio.total_cases_picked,
                "planned_start_time": pio.planned_start_time,
                "estimated_duration": pio.estimated_duration,
                "planned_finish_time": pio.planned_finish_time,
                "latest_finish_time": pio.latest_finish_time,
                "actual_start_time": pio.actual_start_time,
                "actual_finish_time": pio.actual_finish_time,
            }
            for pio in pios
        ]
        _bulk_insert_chunked(self.session, LoadingUnit, lu_rows)
        _bulk_insert_chunked(self.session, RepackingOrder, rpo_rows)
        _bulk_insert_chunked(self.session, PickingOrder, pio_rows)
        self.session.flush()

        # Stage 4: LoadingUnitItem, PickingOrderLine, TransportOrder, SimulationEventRecord
        lui_rows = [
            {
                "id": remap(lui.id),
                "state_id": target_state_id,
                "lu_id": remap(lui.lu_id),
                "item_id": remap(lui.item_id),
                "pkv_id": remap(lui.pkv_id),
                "case_quantity": lui.case_quantity,
                "layer_quantity": lui.layer_quantity,
            }
            for lui in lu_items
        ]
        pol_rows = [
            {
                "id": remap(pol.id),
                "state_id": target_state_id,
                "pio_id": remap(pol.pio_id),
                "item_id": remap(pol.item_id),
                "pkv_id": remap(pol.pkv_id),
                "cases_required": pol.cases_required,
                "cases_allocated_in_reserve": pol.cases_allocated_in_reserve,
                "cases_picked": pol.cases_picked,
                "sequence_index": pol.sequence_index,
            }
            for pol in pio_lines
        ]
        tpo_rows = [
            {
                "id": remap(tpo.id),
                "state_id": target_state_id,
                "tpo_number": tpo.tpo_number,
                "lu_id": remap(tpo.lu_id),
                "related_rpo_id": remap(tpo.related_rpo_id),
                "related_pio_id": remap(tpo.related_pio_id),
                "source_zone": tpo.source_zone,
                "target_zone": tpo.target_zone,
                "priority": tpo.priority,
                "transit_duration_s": tpo.transit_duration_s,
                "status": tpo.status,
                "release_time": tpo.release_time,
                "start_time": tpo.start_time,
                "arrival_time": tpo.arrival_time,
                "lane_index": tpo.lane_index,
            }
            for tpo in tpos
        ]
        ev_rows = [
            {
                "id": remap(ev.id),
                "state_id": target_state_id,
                "sequence_id": ev.sequence_id,
                "sim_time": ev.sim_time,
                "priority": ev.priority,
                "event_type": ev.event_type,
                "entity_id": remap(ev.entity_id),
                "payload_json": self._remap_payload_json(ev.payload_json, id_map, stringify=True),
            }
            for ev in events
            if ev.event_type != "_CHECKPOINT_ID_MAP"
        ]
        if is_checkpoint_snapshot:
            ev_rows.append(
                {
                    "id": uuid4(),
                    "state_id": target_state_id,
                    "sequence_id": 0,
                    "sim_time": 0.0,
                    "priority": 0,
                    "event_type": "_CHECKPOINT_ID_MAP",
                    "entity_id": None,
                    "payload_json": json.dumps(reverse_id_map, separators=(",", ":")),
                }
            )

        _bulk_insert_chunked(self.session, LoadingUnitItem, lui_rows)
        _bulk_insert_chunked(self.session, PickingOrderLine, pol_rows)
        _bulk_insert_chunked(self.session, TransportOrder, tpo_rows)
        _bulk_insert_chunked(self.session, SimulationEventRecord, ev_rows)
        self.session.flush()
        return id_map

    def clone_state_as_checkpoint(
        self,
        source_state_id: UUID,
        new_state_name: str,
        is_checkpoint_snapshot: bool = True,
    ) -> SimulationState:
        """Clones source state and its child entities using Option A deterministic uuid5 remapping."""
        source_state = self.get_by_id(source_state_id)
        if not source_state:
            raise ValueError(f"Source state {source_state_id} not found")

        target_state = self._build_cloned_state(
            source_state=source_state,
            state_name=new_state_name,
            is_checkpoint_snapshot=is_checkpoint_snapshot,
            genesis_checkpoint_id=source_state.genesis_checkpoint_id,
        )
        self.session.add(target_state)
        self.session.flush()

        self._copy_child_entities(
            source_state_id=source_state.id,
            target_state_id=target_state.id,
            target_id_override_map={},
            is_checkpoint_snapshot=is_checkpoint_snapshot,
        )
        return target_state

    def clone_snapshot_for_checkpoint(
        self,
        source_snapshot_state_id: UUID,
        new_snapshot_name: str,
        original_active_entity_ids: Optional[dict[str, str]] = None,
    ) -> SimulationState:
        """Clones an immutable snapshot state with fresh PKs while preserving original active entity ID mappings."""
        source_snap = self.get_by_id(source_snapshot_state_id)
        if not source_snap:
            raise ValueError(f"Snapshot state {source_snapshot_state_id} not found")

        orig_map = (
            dict(original_active_entity_ids)
            if original_active_entity_ids is not None
            else self._get_checkpoint_id_map(source_snapshot_state_id)
        )

        new_snap = self._build_cloned_state(
            source_state=source_snap,
            state_name=new_snapshot_name,
            is_checkpoint_snapshot=True,
            genesis_checkpoint_id=source_snap.genesis_checkpoint_id,
        )
        self.session.add(new_snap)
        self.session.flush()

        id_map = self._copy_child_entities(
            source_state_id=source_snapshot_state_id,
            target_state_id=new_snap.id,
            target_id_override_map={},
            is_checkpoint_snapshot=False,
        )
        remapped_reverse = {
            str(new_snap_id): orig_map.get(str(old_snap_id), str(old_snap_id))
            for old_snap_id, new_snap_id in id_map.items()
        }
        self.session.add(SimulationEventRecord(
            id=uuid4(),
            state_id=new_snap.id,
            sequence_id=0,
            sim_time=0.0,
            priority=0,
            event_type="_CHECKPOINT_ID_MAP",
            payload_json=json.dumps(remapped_reverse, separators=(",", ":")),
        ))
        self.session.flush()
        return new_snap

    def prepare_temp_state_from_checkpoint(
        self,
        checkpoint_id: UUID,
        temp_state_name: str,
    ) -> tuple[UUID, dict[UUID, UUID], dict[str, str]]:
        """Clones checkpoint.snapshot_state_id into a temporary non-snapshot SimulationState for replay."""
        checkpoint = self.get_checkpoint(checkpoint_id)
        if not checkpoint:
            raise ValueError(f"Checkpoint {checkpoint_id} not found")

        snap_state = self.get_by_id(checkpoint.snapshot_state_id)
        if not snap_state:
            raise ValueError(f"Snapshot state {checkpoint.snapshot_state_id} not found")

        snap_reverse_map = self._get_checkpoint_id_map(snap_state.id)
        temp_state = self._build_cloned_state(
            source_state=snap_state,
            state_name=temp_state_name,
            is_checkpoint_snapshot=False,
        )
        self.session.add(temp_state)
        self.session.flush()

        snap_to_temp_map = self._copy_child_entities(
            source_state_id=snap_state.id,
            target_state_id=temp_state.id,
            target_id_override_map={},
            is_checkpoint_snapshot=False,
        )
        return temp_state.id, snap_to_temp_map, snap_reverse_map

    def _reconcile_temp_to_active_id_map(
        self,
        active_state_id: UUID,
        temp_state_id: UUID,
        snap_to_temp_map: dict[UUID, UUID],
        snap_reverse_map: dict[str, str],
    ) -> dict[str, str]:
        """Builds {temp_entity_id: active_entity_id} map including newly created and decommissioned entities."""
        temp_to_active: dict[str, str] = {}
        for snap_id, temp_id in snap_to_temp_map.items():
            orig_id_str = snap_reverse_map.get(str(snap_id))
            if orig_id_str:
                temp_to_active[str(temp_id)] = orig_id_str

        # Active lookups by natural keys for entities created after nearest checkpoint
        act_sa = {
            (sa.area_type.value if hasattr(sa.area_type, "value") else str(sa.area_type), sa.name): sa.id
            for sa in self.session.exec(select(StorageArea).where(StorageArea.state_id == active_state_id)).all()
        }
        act_st = {
            st.station_code: st.id
            for st in self.session.exec(select(RepackingStation).where(RepackingStation.state_id == active_state_id)).all()
        }
        act_la = {
            la.code: la.id
            for la in self.session.exec(select(LoadingAid).where(LoadingAid.state_id == active_state_id)).all()
        }
        act_cub = {
            cub.name: cub.id
            for cub in self.session.exec(select(LoadingUnitCubature).where(LoadingUnitCubature.state_id == active_state_id)).all()
        }
        act_items = list(self.session.exec(select(Item).where(Item.state_id == active_state_id)).all())
        act_item_by_num = {it.item_number: it.id for it in act_items}
        act_item_num_by_id = {it.id: it.item_number for it in act_items}

        act_pkvs = list(self.session.exec(select(PackagingVersion).where(PackagingVersion.state_id == active_state_id)).all())
        act_pkv_by_key = {
            (act_item_num_by_id.get(pkv.item_id), pkv.version_code): pkv.id
            for pkv in act_pkvs
        }
        act_pkv_code_by_id = {pkv.id: pkv.version_code for pkv in act_pkvs}

        # Include historical MovementLog lu_barcode -> lu_id for LUs already decommissioned on active_state_id
        act_lu_by_barcode: dict[str, UUID] = {}
        for ml in self.session.exec(select(MovementLog).where(MovementLog.state_id == active_state_id)).all():
            if ml.lu_barcode and ml.lu_barcode not in act_lu_by_barcode:
                act_lu_by_barcode[ml.lu_barcode] = ml.lu_id
        act_lus = list(self.session.exec(select(LoadingUnit).where(LoadingUnit.state_id == active_state_id)).all())
        for lu in act_lus:
            act_lu_by_barcode[lu.lu_barcode] = lu.id
        act_lu_barcode_by_id = {lu.id: lu.lu_barcode for lu in act_lus}

        act_rpo_by_num = {
            rpo.rpo_number: rpo.id
            for rpo in self.session.exec(select(RepackingOrder).where(RepackingOrder.state_id == active_state_id)).all()
        }
        act_pios = list(self.session.exec(select(PickingOrder).where(PickingOrder.state_id == active_state_id)).all())
        act_pio_by_num = {pio.pio_number: pio.id for pio in act_pios}
        act_pio_num_by_id = {pio.id: pio.pio_number for pio in act_pios}
        act_pol_by_key = {
            (act_pio_num_by_id.get(pol.pio_id), pol.sequence_index): pol.id
            for pol in self.session.exec(select(PickingOrderLine).where(PickingOrderLine.state_id == active_state_id)).all()
        }
        act_tpo_by_num = {
            tpo.tpo_number: tpo.id
            for tpo in self.session.exec(select(TransportOrder).where(TransportOrder.state_id == active_state_id)).all()
        }
        act_lui_by_key = {
            (
                act_lu_barcode_by_id.get(lui.lu_id),
                act_item_num_by_id.get(lui.item_id),
                act_pkv_code_by_id.get(lui.pkv_id),
            ): lui.id
            for lui in self.session.exec(select(LoadingUnitItem).where(LoadingUnitItem.state_id == active_state_id)).all()
        }
        act_ev_by_key = {
            (ev.event_type, round(ev.sim_time, 6), ev.priority, ev.sequence_id): ev.id
            for ev in self.session.exec(
                select(SimulationEventRecord).where(
                    SimulationEventRecord.state_id == active_state_id,
                    SimulationEventRecord.event_type != "_CHECKPOINT_ID_MAP",
                )
            ).all()
        }

        def _register(temp_id: UUID, active_id: Optional[UUID]) -> None:
            if active_id is not None and str(temp_id) not in temp_to_active:
                temp_to_active[str(temp_id)] = str(active_id)

        for sa in self.session.exec(select(StorageArea).where(StorageArea.state_id == temp_state_id)).all():
            _register(sa.id, act_sa.get((sa.area_type.value if hasattr(sa.area_type, "value") else str(sa.area_type), sa.name)))
        for st in self.session.exec(select(RepackingStation).where(RepackingStation.state_id == temp_state_id)).all():
            _register(st.id, act_st.get(st.station_code))
        for la in self.session.exec(select(LoadingAid).where(LoadingAid.state_id == temp_state_id)).all():
            _register(la.id, act_la.get(la.code))
        for cub in self.session.exec(select(LoadingUnitCubature).where(LoadingUnitCubature.state_id == temp_state_id)).all():
            _register(cub.id, act_cub.get(cub.name))

        temp_items = list(self.session.exec(select(Item).where(Item.state_id == temp_state_id)).all())
        temp_item_num_by_id = {it.id: it.item_number for it in temp_items}
        for it in temp_items:
            _register(it.id, act_item_by_num.get(it.item_number))

        temp_pkvs = list(self.session.exec(select(PackagingVersion).where(PackagingVersion.state_id == temp_state_id)).all())
        temp_pkv_code_by_id = {pkv.id: pkv.version_code for pkv in temp_pkvs}
        for pkv in temp_pkvs:
            _register(pkv.id, act_pkv_by_key.get((temp_item_num_by_id.get(pkv.item_id), pkv.version_code)))

        temp_lus = list(self.session.exec(select(LoadingUnit).where(LoadingUnit.state_id == temp_state_id)).all())
        temp_lu_barcode_by_id = {lu.id: lu.lu_barcode for lu in temp_lus}
        for lu in temp_lus:
            _register(lu.id, act_lu_by_barcode.get(lu.lu_barcode))

        for lui in self.session.exec(select(LoadingUnitItem).where(LoadingUnitItem.state_id == temp_state_id)).all():
            _register(
                lui.id,
                act_lui_by_key.get((
                    temp_lu_barcode_by_id.get(lui.lu_id),
                    temp_item_num_by_id.get(lui.item_id),
                    temp_pkv_code_by_id.get(lui.pkv_id),
                )),
            )

        for rpo in self.session.exec(select(RepackingOrder).where(RepackingOrder.state_id == temp_state_id)).all():
            _register(rpo.id, act_rpo_by_num.get(rpo.rpo_number))

        temp_pios = list(self.session.exec(select(PickingOrder).where(PickingOrder.state_id == temp_state_id)).all())
        temp_pio_num_by_id = {pio.id: pio.pio_number for pio in temp_pios}
        for pio in temp_pios:
            _register(pio.id, act_pio_by_num.get(pio.pio_number))

        for pol in self.session.exec(select(PickingOrderLine).where(PickingOrderLine.state_id == temp_state_id)).all():
            _register(pol.id, act_pol_by_key.get((temp_pio_num_by_id.get(pol.pio_id), pol.sequence_index)))

        for tpo in self.session.exec(select(TransportOrder).where(TransportOrder.state_id == temp_state_id)).all():
            _register(tpo.id, act_tpo_by_num.get(tpo.tpo_number))

        for ev in self.session.exec(
            select(SimulationEventRecord).where(
                SimulationEventRecord.state_id == temp_state_id,
                SimulationEventRecord.event_type != "_CHECKPOINT_ID_MAP",
            )
        ).all():
            _register(ev.id, act_ev_by_key.get((ev.event_type, round(ev.sim_time, 6), ev.priority, ev.sequence_id)))

        return temp_to_active

    def finalize_temp_state_as_checkpoint(
        self,
        active_state_id: UUID,
        temp_state_id: UUID,
        checkpoint_name: str,
        checkpoint_type: CheckpointType,
        parent_checkpoint_id: Optional[UUID],
        snap_to_temp_map: dict[UUID, UUID],
        snap_reverse_map: dict[str, str],
    ) -> SimulationCheckpoint:
        """Converts an advanced temporary state into an immutable SimulationCheckpoint for active_state_id."""
        active_state = self.get_by_id(active_state_id)
        if not active_state:
            raise ValueError(f"Active state {active_state_id} not found")
        temp_state = self.get_by_id(temp_state_id)
        if not temp_state:
            raise ValueError(f"Temporary state {temp_state_id} not found")

        for tc in self.list_checkpoints(temp_state_id):
            self.delete_checkpoint(tc)

        self.session.exec(delete(MovementLog).where(MovementLog.state_id == temp_state_id))
        self.session.exec(delete(TelemetrySample).where(TelemetrySample.state_id == temp_state_id))
        self.session.exec(
            delete(SimulationEventRecord).where(
                SimulationEventRecord.state_id == temp_state_id,
                SimulationEventRecord.event_type == "_CHECKPOINT_ID_MAP",
            )
        )
        self.session.flush()

        temp_to_active = self._reconcile_temp_to_active_id_map(
            active_state_id=active_state_id,
            temp_state_id=temp_state_id,
            snap_to_temp_map=snap_to_temp_map,
            snap_reverse_map=snap_reverse_map,
        )
        self.session.add(SimulationEventRecord(
            id=uuid4(),
            state_id=temp_state_id,
            sequence_id=0,
            sim_time=0.0,
            priority=0,
            event_type="_CHECKPOINT_ID_MAP",
            payload_json=json.dumps(temp_to_active),
        ))
        self.session.flush()

        digest = self.compute_state_digest(temp_state_id)
        temp_state.is_checkpoint_snapshot = True
        temp_state.state_name = f"{checkpoint_name}_snapshot"
        temp_state.state_digest = digest
        self.session.add(temp_state)
        self.session.flush()

        checkpoint = SimulationCheckpoint(
            active_state_id=active_state_id,
            snapshot_state_id=temp_state_id,
            parent_checkpoint_id=parent_checkpoint_id,
            checkpoint_name=checkpoint_name,
            checkpoint_type=checkpoint_type,
            sim_time=temp_state.sim_time,
            event_seq_at_snapshot=temp_state.next_event_seq,
            state_digest=digest,
        )
        self.session.add(checkpoint)
        self.session.flush()
        return checkpoint

    def create_checkpoint(
        self,
        active_state_id: UUID,
        checkpoint_name: str,
        checkpoint_type: CheckpointType,
        parent_checkpoint_id: Optional[UUID] = None,
    ) -> SimulationCheckpoint:
        """Creates an immutable snapshot checkpoint and records SimulationCheckpoint with lineage."""
        active_state = self.get_by_id(active_state_id)
        if not active_state:
            raise ValueError(f"Active state {active_state_id} not found")

        if checkpoint_type == CheckpointType.GENESIS:
            resolved_parent = None
        elif parent_checkpoint_id is not None:
            resolved_parent = parent_checkpoint_id
        else:
            prior = self.find_nearest_checkpoint_before(active_state_id, active_state.sim_time)
            resolved_parent = prior.id if prior else active_state.parent_checkpoint_id

        digest = self.compute_state_digest(active_state_id)
        active_state.state_digest = digest

        snapshot = self.clone_state_as_checkpoint(
            active_state_id,
            f"{checkpoint_name}_snapshot",
            is_checkpoint_snapshot=True,
        )
        snapshot.state_digest = digest
        self.session.flush()

        checkpoint = SimulationCheckpoint(
            active_state_id=active_state_id,
            snapshot_state_id=snapshot.id,
            parent_checkpoint_id=resolved_parent,
            checkpoint_name=checkpoint_name,
            checkpoint_type=checkpoint_type,
            sim_time=active_state.sim_time,
            event_seq_at_snapshot=active_state.next_event_seq,
            state_digest=digest,
        )
        self.session.add(checkpoint)
        self.session.flush()

        if checkpoint_type == CheckpointType.GENESIS:
            active_state.genesis_checkpoint_id = checkpoint.id
            self.session.flush()

        return checkpoint

    def restore_checkpoint_into_active(
        self,
        active_state_id: UUID,
        checkpoint_id: UUID,
        prune_future_checkpoints: bool = True,
    ) -> SimulationState:
        """Atomically restores checkpoint snapshot into active_state_id preserving original active entity UUIDs."""
        checkpoint = self.get_checkpoint(checkpoint_id)
        if not checkpoint:
            raise ValueError(f"Checkpoint {checkpoint_id} not found")

        active_state = self.get_by_id(active_state_id)
        if not active_state:
            raise ValueError(f"Active state {active_state_id} not found")

        snapshot_state = self.get_by_id(checkpoint.snapshot_state_id)
        if not snapshot_state:
            raise ValueError(f"Snapshot state {checkpoint.snapshot_state_id} not found")

        # 1. Delete all existing child rows belonging to active_state_id in reverse foreign key order
        self.session.exec(delete(SimulationEventRecord).where(SimulationEventRecord.state_id == active_state_id))
        self.session.exec(delete(TransportOrder).where(TransportOrder.state_id == active_state_id))
        self.session.exec(delete(PickingOrderLine).where(PickingOrderLine.state_id == active_state_id))
        self.session.exec(delete(PickingOrder).where(PickingOrder.state_id == active_state_id))
        self.session.exec(delete(RepackingOrder).where(RepackingOrder.state_id == active_state_id))
        self.session.exec(delete(LoadingUnitItem).where(LoadingUnitItem.state_id == active_state_id))
        self.session.exec(delete(LoadingUnit).where(LoadingUnit.state_id == active_state_id))
        self.session.exec(delete(PackagingVersion).where(PackagingVersion.state_id == active_state_id))
        self.session.exec(delete(Item).where(Item.state_id == active_state_id))
        self.session.exec(delete(LoadingUnitCubature).where(LoadingUnitCubature.state_id == active_state_id))
        self.session.exec(delete(LoadingAid).where(LoadingAid.state_id == active_state_id))
        self.session.exec(delete(RepackingStation).where(RepackingStation.state_id == active_state_id))
        self.session.exec(delete(StorageArea).where(StorageArea.state_id == active_state_id))
        self.session.flush()

        # 2. Retrieve reverse entity mapping if saved
        target_id_override_map = self._get_checkpoint_id_map(checkpoint.snapshot_state_id)

        # 3. Copy snapshot child rows into active state
        self._copy_child_entities(
            source_state_id=checkpoint.snapshot_state_id,
            target_state_id=active_state_id,
            target_id_override_map=target_id_override_map,
            is_checkpoint_snapshot=False,
        )

        # 4. Restore scalars
        active_state.sim_time = snapshot_state.sim_time
        active_state.speed_multiplier = snapshot_state.speed_multiplier
        active_state.hours_of_supply = snapshot_state.hours_of_supply
        active_state.master_seed = snapshot_state.master_seed
        active_state.rng_state_json = snapshot_state.rng_state_json
        active_state.pio_config_json = snapshot_state.pio_config_json
        active_state.exact_wave_cursor = snapshot_state.exact_wave_cursor
        active_state.next_entity_seq = snapshot_state.next_entity_seq
        active_state.next_event_seq = snapshot_state.next_event_seq
        active_state.state_digest = snapshot_state.state_digest
        active_state.status = SimulationRunStatus.PAUSED
        self.session.flush()

        # 5. Prune future checkpoints if requested (re-linking any remaining children cleanly)
        if prune_future_checkpoints:
            future_ckpts = list(
                self.session.exec(
                    select(SimulationCheckpoint)
                    .where(
                        SimulationCheckpoint.active_state_id == active_state_id,
                        SimulationCheckpoint.sim_time > checkpoint.sim_time,
                        SimulationCheckpoint.checkpoint_type != CheckpointType.GENESIS,
                    )
                ).all()
            )
            for fc in future_ckpts:
                self.delete_checkpoint(fc)

        return active_state

    def find_nearest_checkpoint_before(
        self,
        active_state_id: UUID,
        target_sim_time: float,
    ) -> Optional[SimulationCheckpoint]:
        """Finds latest checkpoint at or before target_sim_time."""
        stmt = (
            select(SimulationCheckpoint)
            .where(
                SimulationCheckpoint.active_state_id == active_state_id,
                SimulationCheckpoint.sim_time <= target_sim_time,
            )
            .order_by(
                SimulationCheckpoint.sim_time.desc(),
                SimulationCheckpoint.created_at.desc(),
                SimulationCheckpoint.event_seq_at_snapshot.desc(),
            )
        )
        return self.session.exec(stmt).first()

    def reset_to_genesis(self, active_state_id: UUID) -> SimulationState:
        """Restores state to genesis checkpoint (t=0.0) and prunes all post-genesis checkpoints."""
        active_state = self.get_by_id(active_state_id)
        if not active_state:
            raise ValueError(f"Active state {active_state_id} not found")
        if not active_state.genesis_checkpoint_id:
            raise ValueError(f"Active state {active_state_id} has no genesis checkpoint registered")

        return self.restore_checkpoint_into_active(
            active_state_id=active_state_id,
            checkpoint_id=active_state.genesis_checkpoint_id,
            prune_future_checkpoints=True,
        )

    def clone_replay_history(
        self,
        source_state_id: UUID,
        target_state_id: UUID,
        target_profile_id: UUID,
        cutoff_sim_time: float,
        entity_id_remap: Optional[dict[UUID, UUID]] = None,
    ) -> None:
        """Clones MovementLog (reopening intervals spanning T) and TelemetrySample rows up to T."""
        cutoff_t = round(float(cutoff_sim_time), 6)

        def remap_entity(uid: Optional[UUID]) -> Optional[UUID]:
            if uid is None:
                return None
            if entity_id_remap and uid in entity_id_remap:
                return entity_id_remap[uid]
            return uuid5(target_state_id, str(uid))

        ml_stmt = select(
            MovementLog.lu_id,
            MovementLog.lu_barcode,
            MovementLog.loading_aid_type,
            MovementLog.item_id,
            MovementLog.item_number,
            MovementLog.pkv_code,
            MovementLog.quantity_cases,
            MovementLog.quantity_layers,
            MovementLog.is_full_pallet,
            MovementLog.is_homogeneous,
            MovementLog.is_robot_compatible,
            MovementLog.state_type,
            MovementLog.location_or_source,
            MovementLog.target_location,
            MovementLog.corridor_id,
            MovementLog.enter_sim_time,
            MovementLog.exit_sim_time,
            MovementLog.order_id,
            MovementLog.order_number,
            MovementLog.lane_index,
        ).where(
            MovementLog.state_id == source_state_id,
            MovementLog.enter_sim_time <= cutoff_t,
        )
        if cutoff_t == 0.0:
            ml_stmt = ml_stmt.where(MovementLog.state_type == LUStateType.IN_STORAGE)
        ml_stmt = ml_stmt.order_by(MovementLog.enter_sim_time.asc())
        movements = self.session.exec(ml_stmt).all()

        ml_rows = [
            {
                "id": uuid4(),
                "profile_id": target_profile_id,
                "state_id": target_state_id,
                "lu_id": remap_entity(ml.lu_id),
                "lu_barcode": ml.lu_barcode,
                "loading_aid_type": ml.loading_aid_type,
                "item_id": remap_entity(ml.item_id),
                "item_number": ml.item_number,
                "pkv_code": ml.pkv_code,
                "quantity_cases": ml.quantity_cases,
                "quantity_layers": ml.quantity_layers,
                "is_full_pallet": ml.is_full_pallet,
                "is_homogeneous": ml.is_homogeneous,
                "is_robot_compatible": ml.is_robot_compatible,
                "state_type": ml.state_type,
                "location_or_source": ml.location_or_source,
                "target_location": ml.target_location,
                "corridor_id": ml.corridor_id,
                "enter_sim_time": ml.enter_sim_time,
                "exit_sim_time": (
                    None
                    if (ml.exit_sim_time is not None and ml.exit_sim_time > cutoff_t)
                    else ml.exit_sim_time
                ),
                "order_id": remap_entity(ml.order_id),
                "order_number": ml.order_number,
                "lane_index": ml.lane_index,
            }
            for ml in movements
        ]

        ts_stmt = (
            select(
                TelemetrySample.sim_time,
                TelemetrySample.high_bay_pallets,
                TelemetrySample.scp_reserve_trays,
                TelemetrySample.scp_reserve_max_trays,
                TelemetrySample.scp_reserve_utilization_pct,
                TelemetrySample.hours_of_supply,
                TelemetrySample.shipping_buffer_pallets,
                TelemetrySample.corridor_a_fwd_lus_per_min,
                TelemetrySample.corridor_a_ret_lus_per_min,
                TelemetrySample.corridor_b_lus_per_min,
                TelemetrySample.corridor_c_lus_per_min,
                TelemetrySample.corridor_d_lus_per_min,
                TelemetrySample.high_bay_pallets_by_item_json,
                TelemetrySample.scp_reserve_cases,
                TelemetrySample.scp_reserve_cases_by_item_json,
                TelemetrySample.active_repacking_stations,
                TelemetrySample.active_tpos,
                TelemetrySample.active_picking_stations,
            )
            .where(
                TelemetrySample.state_id == source_state_id,
                TelemetrySample.sim_time <= cutoff_t,
            )
            .order_by(TelemetrySample.sim_time.asc())
        )
        samples = self.session.exec(ts_stmt).all()
        ts_rows = [
            {
                "id": uuid4(),
                "profile_id": target_profile_id,
                "state_id": target_state_id,
                "sim_time": ts.sim_time,
                "high_bay_pallets": ts.high_bay_pallets,
                "scp_reserve_trays": ts.scp_reserve_trays,
                "scp_reserve_max_trays": ts.scp_reserve_max_trays,
                "scp_reserve_utilization_pct": ts.scp_reserve_utilization_pct,
                "hours_of_supply": ts.hours_of_supply,
                "shipping_buffer_pallets": ts.shipping_buffer_pallets,
                "corridor_a_fwd_lus_per_min": ts.corridor_a_fwd_lus_per_min,
                "corridor_a_ret_lus_per_min": ts.corridor_a_ret_lus_per_min,
                "corridor_b_lus_per_min": ts.corridor_b_lus_per_min,
                "corridor_c_lus_per_min": ts.corridor_c_lus_per_min,
                "corridor_d_lus_per_min": ts.corridor_d_lus_per_min,
                "high_bay_pallets_by_item_json": ts.high_bay_pallets_by_item_json,
                "scp_reserve_cases": ts.scp_reserve_cases,
                "scp_reserve_cases_by_item_json": ts.scp_reserve_cases_by_item_json,
                "active_repacking_stations": ts.active_repacking_stations,
                "active_tpos": ts.active_tpos,
                "active_picking_stations": ts.active_picking_stations,
            }
            for ts in samples
        ]

        _bulk_insert_chunked(self.session, MovementLog, ml_rows)
        _bulk_insert_chunked(self.session, TelemetrySample, ts_rows)
        self.session.flush()

    def branch_from_checkpoint(
        self,
        checkpoint_id: UUID,
        new_state_name: Optional[str] = None,
    ) -> SimulationState:
        """Non-destructively creates an isolated SimulationState branched from checkpoint_id."""
        checkpoint = self.get_checkpoint(checkpoint_id)
        if not checkpoint:
            raise ValueError(f"Checkpoint {checkpoint_id} not found")

        source_active_state = self.get_by_id(checkpoint.active_state_id)
        if not source_active_state:
            raise ValueError(f"Source active state {checkpoint.active_state_id} not found")

        snapshot_state = self.get_by_id(checkpoint.snapshot_state_id)
        if not snapshot_state:
            raise ValueError(f"Snapshot state {checkpoint.snapshot_state_id} not found")

        resolved_name = (new_state_name or "").strip() or (
            f"{source_active_state.state_name} [{checkpoint.checkpoint_name}]"
        )
        branch_state = self._build_cloned_state(
            source_state=snapshot_state,
            state_name=resolved_name,
            is_checkpoint_snapshot=False,
            parent_state_id=checkpoint.active_state_id,
            parent_checkpoint_id=checkpoint.id,
            genesis_checkpoint_id=None,
            status=SimulationRunStatus.PAUSED,
        )
        self.session.add(branch_state)
        self.session.flush()

        snap_reverse_map = self._get_checkpoint_id_map(checkpoint.snapshot_state_id)
        target_id_override_map = {
            snap_id_str: str(uuid5(branch_state.id, orig_source_id_str))
            for snap_id_str, orig_source_id_str in snap_reverse_map.items()
        }
        self._copy_child_entities(
            source_state_id=snapshot_state.id,
            target_state_id=branch_state.id,
            target_id_override_map=target_id_override_map,
            is_checkpoint_snapshot=False,
        )

        self.clone_replay_history(
            source_state_id=source_active_state.id,
            target_state_id=branch_state.id,
            target_profile_id=branch_state.profile_id,
            cutoff_sim_time=checkpoint.sim_time,
        )

        cutoff_t = round(float(checkpoint.sim_time), 6)
        ancestor_ckpts = [
            c
            for c in self.list_checkpoints(source_active_state.id)
            if round(float(c.sim_time), 6) <= cutoff_t
        ]
        ancestor_ckpts.sort(
            key=lambda c: (
                round(float(c.sim_time), 6),
                0 if c.checkpoint_type == CheckpointType.GENESIS else 1,
                c.created_at,
                c.event_seq_at_snapshot,
            )
        )

        src_to_cloned_ckpt_id: dict[UUID, UUID] = {}
        cloned_pairs: list[tuple[SimulationCheckpoint, SimulationCheckpoint]] = []
        for src_ckpt in ancestor_ckpts:
            src_rev = self._get_checkpoint_id_map(src_ckpt.snapshot_state_id)
            orig_to_branch_map = {
                snap_id_str: str(uuid5(branch_state.id, orig_src_id_str))
                for snap_id_str, orig_src_id_str in src_rev.items()
            }
            cloned_snap = self.clone_snapshot_for_checkpoint(
                src_ckpt.snapshot_state_id,
                f"{src_ckpt.checkpoint_name}_snapshot",
                original_active_entity_ids=orig_to_branch_map,
            )
            cloned_ckpt = SimulationCheckpoint(
                active_state_id=branch_state.id,
                snapshot_state_id=cloned_snap.id,
                parent_checkpoint_id=(
                    src_to_cloned_ckpt_id.get(src_ckpt.parent_checkpoint_id)
                    if src_ckpt.parent_checkpoint_id is not None
                    else None
                ),
                checkpoint_name=src_ckpt.checkpoint_name,
                checkpoint_type=src_ckpt.checkpoint_type,
                sim_time=src_ckpt.sim_time,
                event_seq_at_snapshot=src_ckpt.event_seq_at_snapshot,
                state_digest=src_ckpt.state_digest,
            )
            self.session.add(cloned_ckpt)
            self.session.flush()
            src_to_cloned_ckpt_id[src_ckpt.id] = cloned_ckpt.id
            cloned_pairs.append((src_ckpt, cloned_ckpt))

            if (
                src_ckpt.checkpoint_type == CheckpointType.GENESIS
                or src_ckpt.id == source_active_state.genesis_checkpoint_id
            ):
                branch_state.genesis_checkpoint_id = cloned_ckpt.id

        for src_ckpt, cloned_ckpt in cloned_pairs:
            if src_ckpt.parent_checkpoint_id is not None and cloned_ckpt.parent_checkpoint_id is None:
                mapped_parent = src_to_cloned_ckpt_id.get(src_ckpt.parent_checkpoint_id)
                if mapped_parent is not None:
                    cloned_ckpt.parent_checkpoint_id = mapped_parent
                    self.session.add(cloned_ckpt)

        self.session.add(branch_state)
        self.session.flush()
        return branch_state

    def compute_state_digest(self, state_id: UUID) -> str:
        """Computes deterministic canonical SHA-256 digest of simulation state without PK UUIDs or state_id."""
        self.session.flush()
        state = self.get_by_id(state_id)
        if not state:
            raise ValueError(f"State {state_id} not found")

        storage_areas = self.session.exec(
            select(
                StorageArea.area_type,
                StorageArea.name,
                StorageArea.max_capacity_units,
                StorageArea.current_units_count,
                StorageArea.reserved_inbound_count,
            ).where(StorageArea.state_id == state_id)
        ).all()
        stations = self.session.exec(
            select(
                RepackingStation.id,
                RepackingStation.station_code,
                RepackingStation.station_type,
                RepackingStation.operator_type,
                RepackingStation.processing_time_per_unit_s,
                RepackingStation.is_busy,
                RepackingStation.active_order_id,
                RepackingStation.available_at_sim_time,
            ).where(RepackingStation.state_id == state_id)
        ).all()
        loading_aids = self.session.exec(
            select(
                LoadingAid.id,
                LoadingAid.code,
                LoadingAid.aid_type,
                LoadingAid.tare_weight_kg,
                LoadingAid.own_volume_m3,
            ).where(LoadingAid.state_id == state_id)
        ).all()
        cubatures = self.session.exec(
            select(
                LoadingUnitCubature.id,
                LoadingUnitCubature.loading_aid_id,
                LoadingUnitCubature.name,
                LoadingUnitCubature.max_base_area_m2,
                LoadingUnitCubature.max_height_m,
                LoadingUnitCubature.max_total_volume_m3,
                LoadingUnitCubature.max_load_volume_m3,
                LoadingUnitCubature.max_weight_kg,
            ).where(LoadingUnitCubature.state_id == state_id)
        ).all()
        items = self.session.exec(
            select(
                Item.id,
                Item.item_number,
                Item.name,
                Item.description,
                Item.weight_kg_per_case,
                Item.abc_class,
                Item.default_pkv_id,
            ).where(Item.state_id == state_id)
        ).all()
        pkvs = self.session.exec(
            select(
                PackagingVersion.id,
                PackagingVersion.item_id,
                PackagingVersion.version_code,
                PackagingVersion.layers_per_pallet,
                PackagingVersion.cases_per_layer,
                PackagingVersion.cases_per_pallet,
                PackagingVersion.case_length_m,
                PackagingVersion.case_width_m,
                PackagingVersion.case_height_m,
                PackagingVersion.case_volume_m3,
                PackagingVersion.robot_depalletizable,
                PackagingVersion.robot_palletizable,
            ).where(PackagingVersion.state_id == state_id)
        ).all()
        lus = self.session.exec(
            select(
                LoadingUnit.id,
                LoadingUnit.lu_barcode,
                LoadingUnit.loading_aid_id,
                LoadingUnit.cubature_id,
                LoadingUnit.current_area_type,
                LoadingUnit.current_station_id,
                LoadingUnit.in_transit_tpo_id,
                LoadingUnit.is_homogeneous,
                LoadingUnit.is_robot_compatible,
                LoadingUnit.current_load_volume_m3,
                LoadingUnit.current_total_volume_m3,
                LoadingUnit.allocated_to_order_id,
            ).where(LoadingUnit.state_id == state_id)
        ).all()
        lu_items = self.session.exec(
            select(
                LoadingUnitItem.lu_id,
                LoadingUnitItem.item_id,
                LoadingUnitItem.pkv_id,
                LoadingUnitItem.case_quantity,
                LoadingUnitItem.layer_quantity,
            ).where(LoadingUnitItem.state_id == state_id)
        ).all()
        rpos = self.session.exec(
            select(
                RepackingOrder.id,
                RepackingOrder.rpo_number,
                RepackingOrder.item_id,
                RepackingOrder.pkv_id,
                RepackingOrder.source_lu_id,
                RepackingOrder.target_station_id,
                RepackingOrder.target_loading_aid_id,
                RepackingOrder.target_cubature_id,
                RepackingOrder.layers_to_repack,
                RepackingOrder.cases_to_yield,
                RepackingOrder.layers_completed,
                RepackingOrder.status,
                RepackingOrder.planned_start_time,
                RepackingOrder.estimated_duration,
                RepackingOrder.planned_finish_time,
                RepackingOrder.latest_finish_time,
                RepackingOrder.actual_start_time,
                RepackingOrder.actual_finish_time,
            ).where(RepackingOrder.state_id == state_id)
        ).all()
        pios = self.session.exec(
            select(
                PickingOrder.id,
                PickingOrder.pio_number,
                PickingOrder.target_station_id,
                PickingOrder.outbound_lu_id,
                PickingOrder.target_cubature_id,
                PickingOrder.status,
                PickingOrder.total_cases_required,
                PickingOrder.total_cases_picked,
                PickingOrder.planned_start_time,
                PickingOrder.estimated_duration,
                PickingOrder.planned_finish_time,
                PickingOrder.latest_finish_time,
                PickingOrder.actual_start_time,
                PickingOrder.actual_finish_time,
            ).where(PickingOrder.state_id == state_id)
        ).all()
        pio_lines = self.session.exec(
            select(
                PickingOrderLine.pio_id,
                PickingOrderLine.item_id,
                PickingOrderLine.pkv_id,
                PickingOrderLine.cases_required,
                PickingOrderLine.cases_allocated_in_reserve,
                PickingOrderLine.cases_picked,
                PickingOrderLine.sequence_index,
            ).where(PickingOrderLine.state_id == state_id)
        ).all()
        tpos = self.session.exec(
            select(
                TransportOrder.id,
                TransportOrder.tpo_number,
                TransportOrder.lu_id,
                TransportOrder.related_rpo_id,
                TransportOrder.related_pio_id,
                TransportOrder.source_zone,
                TransportOrder.target_zone,
                TransportOrder.priority,
                TransportOrder.transit_duration_s,
                TransportOrder.status,
                TransportOrder.release_time,
                TransportOrder.start_time,
                TransportOrder.arrival_time,
                TransportOrder.lane_index,
            ).where(TransportOrder.state_id == state_id)
        ).all()
        events = self.session.exec(
            select(
                SimulationEventRecord.sequence_id,
                SimulationEventRecord.sim_time,
                SimulationEventRecord.priority,
                SimulationEventRecord.event_type,
                SimulationEventRecord.entity_id,
                SimulationEventRecord.payload_json,
            ).where(
                SimulationEventRecord.state_id == state_id,
                SimulationEventRecord.event_type != "_CHECKPOINT_ID_MAP",
            )
        ).all()

        aid_map = {la.id: la.code for la in loading_aids}
        cub_map = {cub.id: cub.name for cub in cubatures}
        item_map = {it.id: it.item_number for it in items}
        pkv_map = {pkv.id: pkv.version_code for pkv in pkvs}
        station_map = {st.id: st.station_code for st in stations}
        lu_map = {lu.id: lu.lu_barcode for lu in lus}
        rpo_map = {rpo.id: rpo.rpo_number for rpo in rpos}
        pio_map = {pio.id: pio.pio_number for pio in pios}
        tpo_map = {tpo.id: tpo.tpo_number for tpo in tpos}
        order_map = {**rpo_map, **pio_map}
        entity_natural_map = {
            **aid_map,
            **cub_map,
            **item_map,
            **pkv_map,
            **station_map,
            **lu_map,
            **rpo_map,
            **pio_map,
            **tpo_map,
        }

        sa_list = []
        for sa in storage_areas:
            sa_list.append({
                "area_type": sa.area_type.value if hasattr(sa.area_type, "value") else str(sa.area_type),
                "name": sa.name,
                "max_capacity_units": sa.max_capacity_units,
                "current_units_count": sa.current_units_count,
                "reserved_inbound_count": sa.reserved_inbound_count,
            })
        sa_list.sort(key=lambda x: (x["area_type"], x["name"]))

        st_list = []
        for st in stations:
            st_list.append({
                "station_code": st.station_code,
                "station_type": st.station_type.value if hasattr(st.station_type, "value") else str(st.station_type),
                "operator_type": st.operator_type.value if hasattr(st.operator_type, "value") else str(st.operator_type),
                "processing_time_per_unit_s": round(st.processing_time_per_unit_s, 6),
                "is_busy": st.is_busy,
                "active_order_number": order_map.get(st.active_order_id),
                "available_at_sim_time": round(st.available_at_sim_time, 6),
            })
        st_list.sort(key=lambda x: x["station_code"])

        aid_list = []
        for la in loading_aids:
            aid_list.append({
                "code": la.code,
                "aid_type": la.aid_type.value if hasattr(la.aid_type, "value") else str(la.aid_type),
                "tare_weight_kg": round(la.tare_weight_kg, 6),
                "own_volume_m3": round(la.own_volume_m3, 6),
            })
        aid_list.sort(key=lambda x: x["code"])

        cub_list = []
        for cub in cubatures:
            cub_list.append({
                "name": cub.name,
                "loading_aid_code": aid_map.get(cub.loading_aid_id),
                "max_base_area_m2": round(cub.max_base_area_m2, 6),
                "max_height_m": round(cub.max_height_m, 6),
                "max_total_volume_m3": round(cub.max_total_volume_m3, 6),
                "max_load_volume_m3": round(cub.max_load_volume_m3, 6),
                "max_weight_kg": round(cub.max_weight_kg, 6),
            })
        cub_list.sort(key=lambda x: x["name"])

        item_list = []
        for it in items:
            item_list.append({
                "item_number": it.item_number,
                "name": it.name,
                "description": it.description,
                "weight_kg_per_case": round(it.weight_kg_per_case, 6),
                "abc_class": it.abc_class,
                "default_pkv_code": pkv_map.get(it.default_pkv_id),
            })
        item_list.sort(key=lambda x: x["item_number"])

        pkv_list = []
        for pkv in pkvs:
            pkv_list.append({
                "item_number": item_map.get(pkv.item_id),
                "version_code": pkv.version_code,
                "layers_per_pallet": pkv.layers_per_pallet,
                "cases_per_layer": pkv.cases_per_layer,
                "cases_per_pallet": pkv.cases_per_pallet,
                "case_length_m": round(pkv.case_length_m, 6),
                "case_width_m": round(pkv.case_width_m, 6),
                "case_height_m": round(pkv.case_height_m, 6),
                "case_volume_m3": round(pkv.case_volume_m3, 6),
                "robot_depalletizable": pkv.robot_depalletizable,
                "robot_palletizable": pkv.robot_palletizable,
            })
        pkv_list.sort(key=lambda x: (x["item_number"] or "", x["version_code"]))

        lu_list = []
        for lu in lus:
            current_area_str = (
                lu.current_area_type.value
                if hasattr(lu.current_area_type, "value")
                else (str(lu.current_area_type) if lu.current_area_type else None)
            )
            lu_list.append({
                "lu_barcode": lu.lu_barcode,
                "loading_aid_code": aid_map.get(lu.loading_aid_id),
                "cubature_name": cub_map.get(lu.cubature_id),
                "current_area_type": current_area_str,
                "current_station_code": station_map.get(lu.current_station_id),
                "in_transit_tpo_number": tpo_map.get(lu.in_transit_tpo_id),
                "is_homogeneous": lu.is_homogeneous,
                "is_robot_compatible": lu.is_robot_compatible,
                "current_load_volume_m3": round(lu.current_load_volume_m3, 6),
                "current_total_volume_m3": round(lu.current_total_volume_m3, 6),
                "allocated_to_order_number": order_map.get(lu.allocated_to_order_id),
            })
        lu_list.sort(key=lambda x: x["lu_barcode"])

        lui_list = []
        for lui in lu_items:
            lui_list.append({
                "lu_barcode": lu_map.get(lui.lu_id),
                "item_number": item_map.get(lui.item_id),
                "pkv_version_code": pkv_map.get(lui.pkv_id),
                "case_quantity": lui.case_quantity,
                "layer_quantity": round(lui.layer_quantity, 6),
            })
        lui_list.sort(key=lambda x: (x["lu_barcode"] or "", x["item_number"] or "", x["pkv_version_code"] or ""))

        rpo_list = []
        for rpo in rpos:
            rpo_list.append({
                "rpo_number": rpo.rpo_number,
                "item_number": item_map.get(rpo.item_id),
                "pkv_version_code": pkv_map.get(rpo.pkv_id),
                "source_lu_barcode": lu_map.get(rpo.source_lu_id),
                "target_station_code": station_map.get(rpo.target_station_id),
                "target_loading_aid_code": aid_map.get(rpo.target_loading_aid_id),
                "target_cubature_name": cub_map.get(rpo.target_cubature_id),
                "layers_to_repack": rpo.layers_to_repack,
                "cases_to_yield": rpo.cases_to_yield,
                "layers_completed": rpo.layers_completed,
                "status": rpo.status.value if hasattr(rpo.status, "value") else str(rpo.status),
                "planned_start_time": round(rpo.planned_start_time, 6),
                "estimated_duration": round(rpo.estimated_duration, 6),
                "planned_finish_time": round(rpo.planned_finish_time, 6),
                "latest_finish_time": round(rpo.latest_finish_time, 6),
                "actual_start_time": round(rpo.actual_start_time, 6) if rpo.actual_start_time is not None else None,
                "actual_finish_time": round(rpo.actual_finish_time, 6) if rpo.actual_finish_time is not None else None,
            })
        rpo_list.sort(key=lambda x: x["rpo_number"])

        pio_list = []
        for pio in pios:
            pio_list.append({
                "pio_number": pio.pio_number,
                "target_station_code": station_map.get(pio.target_station_id),
                "outbound_lu_barcode": lu_map.get(pio.outbound_lu_id),
                "target_cubature_name": cub_map.get(pio.target_cubature_id),
                "status": pio.status.value if hasattr(pio.status, "value") else str(pio.status),
                "total_cases_required": pio.total_cases_required,
                "total_cases_picked": pio.total_cases_picked,
                "planned_start_time": round(pio.planned_start_time, 6),
                "estimated_duration": round(pio.estimated_duration, 6),
                "planned_finish_time": round(pio.planned_finish_time, 6),
                "latest_finish_time": round(pio.latest_finish_time, 6),
                "actual_start_time": round(pio.actual_start_time, 6) if pio.actual_start_time is not None else None,
                "actual_finish_time": round(pio.actual_finish_time, 6) if pio.actual_finish_time is not None else None,
            })
        pio_list.sort(key=lambda x: x["pio_number"])

        pol_list = []
        for pol in pio_lines:
            pol_list.append({
                "pio_number": pio_map.get(pol.pio_id),
                "item_number": item_map.get(pol.item_id),
                "pkv_version_code": pkv_map.get(pol.pkv_id),
                "cases_required": pol.cases_required,
                "cases_allocated_in_reserve": pol.cases_allocated_in_reserve,
                "cases_picked": pol.cases_picked,
                "sequence_index": pol.sequence_index,
            })
        pol_list.sort(key=lambda x: (x["pio_number"] or "", x["sequence_index"]))

        tpo_list = []
        for tpo in tpos:
            tpo_list.append({
                "tpo_number": tpo.tpo_number,
                "lu_barcode": lu_map.get(tpo.lu_id),
                "related_rpo_number": rpo_map.get(tpo.related_rpo_id),
                "related_pio_number": pio_map.get(tpo.related_pio_id),
                "source_zone": tpo.source_zone,
                "target_zone": tpo.target_zone,
                "priority": tpo.priority,
                "transit_duration_s": round(tpo.transit_duration_s, 6),
                "status": tpo.status.value if hasattr(tpo.status, "value") else str(tpo.status),
                "release_time": round(tpo.release_time, 6),
                "start_time": round(tpo.start_time, 6) if tpo.start_time is not None else None,
                "arrival_time": round(tpo.arrival_time, 6) if tpo.arrival_time is not None else None,
                "lane_index": tpo.lane_index,
            })
        tpo_list.sort(key=lambda x: x["tpo_number"])

        ev_list = []
        for ev in events:
            ev_list.append({
                "sequence_id": ev.sequence_id,
                "sim_time": round(ev.sim_time, 6),
                "priority": ev.priority,
                "event_type": ev.event_type,
                "entity_natural_id": entity_natural_map.get(ev.entity_id),
                "payload_json": self._remap_payload_json(ev.payload_json, entity_natural_map, stringify=True),
            })
        ev_list.sort(key=lambda x: (x["sim_time"], x["priority"], x["sequence_id"]))

        pio_cfg_obj: Any = {}
        if state.pio_config_json:
            try:
                pio_cfg_obj = json.loads(state.pio_config_json)
            except (json.JSONDecodeError, TypeError):
                pio_cfg_obj = state.pio_config_json

        canonical_obj = {
            "sim_time": round(state.sim_time, 6),
            "rng_state_json": state.rng_state_json,
            "pio_config": pio_cfg_obj,
            "exact_wave_cursor": state.exact_wave_cursor,
            "next_entity_seq": state.next_entity_seq,
            "next_event_seq": state.next_event_seq,
            "storage_areas": sa_list,
            "repacking_stations": st_list,
            "loading_aids": aid_list,
            "cubatures": cub_list,
            "items": item_list,
            "packaging_versions": pkv_list,
            "loading_units": lu_list,
            "loading_unit_items": lui_list,
            "repacking_orders": rpo_list,
            "picking_orders": pio_list,
            "picking_order_lines": pol_list,
            "transport_orders": tpo_list,
            "simulation_events": ev_list,
        }
        canonical_json = json.dumps(canonical_obj, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical_json.encode("utf-8")).hexdigest()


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

    def _get_orders_by_status(
        self,
        model_cls: Any,
        state_id: UUID,
        status: Optional[OrderStatus] = None,
        statuses: Optional[Sequence[OrderStatus]] = None,
    ) -> List[Any]:
        stmt = select(model_cls).where(model_cls.state_id == state_id)
        if statuses is not None:
            status_list = list(statuses)
            if not status_list:
                return []
            if status is not None:
                if status not in status_list:
                    return []
                stmt = stmt.where(model_cls.status == status)
            else:
                stmt = stmt.where(model_cls.status.in_(status_list))
        elif status is not None:
            stmt = stmt.where(model_cls.status == status)
        return list(self.session.exec(stmt).all())

    # RepackingOrder
    def get_repacking_orders(
        self,
        state_id: UUID,
        status: Optional[OrderStatus] = None,
        statuses: Optional[Sequence[OrderStatus]] = None,
    ) -> List[RepackingOrder]:
        return self._get_orders_by_status(RepackingOrder, state_id, status=status, statuses=statuses)

    def save_repacking_order(self, rpo: RepackingOrder) -> RepackingOrder:
        self.session.add(rpo)
        self.session.flush()
        return rpo

    # PickingOrder
    def get_picking_orders(
        self,
        state_id: UUID,
        status: Optional[OrderStatus] = None,
        statuses: Optional[Sequence[OrderStatus]] = None,
    ) -> List[PickingOrder]:
        return self._get_orders_by_status(PickingOrder, state_id, status=status, statuses=statuses)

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
        statuses: Optional[Sequence[OrderStatus]] = None,
    ) -> List[TransportOrder]:
        return self._get_orders_by_status(TransportOrder, state_id, status=status, statuses=statuses)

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


class ReplayRepository:
    """Persistence and query operations for historical MovementLog and TelemetrySample entities."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def add_movement_log(self, movement: MovementLog) -> MovementLog:
        self.session.add(movement)
        return movement

    def add_movement_logs(self, movements: List[MovementLog]) -> None:
        self.session.add_all(movements)

    def add_telemetry_sample(self, sample: TelemetrySample) -> TelemetrySample:
        self.session.add(sample)
        return sample

    def add_telemetry_samples(self, samples: List[TelemetrySample]) -> None:
        self.session.add_all(samples)

    def get_movement_logs(
        self,
        state_id: UUID,
        start_time: Optional[float] = None,
        end_time: Optional[float] = None,
        lu_id: Optional[UUID] = None,
    ) -> List[MovementLog]:
        stmt = select(MovementLog).where(MovementLog.state_id == state_id)
        if lu_id is not None:
            stmt = stmt.where(MovementLog.lu_id == lu_id)
        if start_time is not None:
            stmt = stmt.where(
                (MovementLog.exit_sim_time == None) | (MovementLog.exit_sim_time >= start_time)  # noqa: E711
            )
        if end_time is not None:
            stmt = stmt.where(MovementLog.enter_sim_time <= end_time)
        stmt = stmt.order_by(MovementLog.enter_sim_time.asc())
        return list(self.session.exec(stmt).all())

    def get_telemetry_samples(
        self,
        state_id: UUID,
        start_time: Optional[float] = None,
        end_time: Optional[float] = None,
    ) -> List[TelemetrySample]:
        stmt = select(TelemetrySample).where(TelemetrySample.state_id == state_id)
        if start_time is not None:
            stmt = stmt.where(TelemetrySample.sim_time >= start_time)
        if end_time is not None:
            stmt = stmt.where(TelemetrySample.sim_time <= end_time)
        stmt = stmt.order_by(TelemetrySample.sim_time.asc())
        return list(self.session.exec(stmt).all())

    def get_telemetry_sample_at(
        self,
        state_id: UUID,
        sim_time: float,
    ) -> Optional[TelemetrySample]:
        """Returns the exact TelemetrySample for (state_id, sim_time) if present."""
        stmt = select(TelemetrySample).where(
            TelemetrySample.state_id == state_id,
            TelemetrySample.sim_time == sim_time,
        )
        return self.session.exec(stmt).first()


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
        self.replay = ReplayRepository(session)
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
