"""SQLModel domain entities and enumerations for the warehouse simulation."""

import json
from datetime import datetime, timezone
from enum import Enum
from typing import List, Optional
from uuid import UUID, uuid4

from sqlalchemy import Index, UniqueConstraint
from sqlmodel import Field, Relationship, SQLModel


# =====================================================================
# Domain Exceptions
# =====================================================================

class DomainError(Exception):
    """Base exception for domain model errors."""


class CubatureOverflowError(DomainError):
    """Raised when loading unit cubature capacity is exceeded."""


class InvalidPickingReserveTrayError(DomainError):
    """Raised when a loading unit does not meet the picking reserve tray constraints."""


class UnknownPIOStrategyError(DomainError):
    """Raised when an unknown PIO generation strategy name is requested."""


class IncompatibleCubatureError(DomainError):
    """Raised when an item's packaging version cannot fit into the target outbound cubature."""


class InvalidRewindTargetError(DomainError):
    """Raised when a rewind target timestamp is invalid (negative, in the future, or before genesis)."""


# =====================================================================
# Enumerations
# =====================================================================

class LoadingAidType(str, Enum):
    PALLET = "PALLET"
    TRAY = "TRAY"


class StorageAreaType(str, Enum):
    HIGH_BAY_RESERVE = "HIGH_BAY_RESERVE"
    PICKING_RESERVE = "PICKING_RESERVE"
    SHIPPING_BUFFER = "SHIPPING_BUFFER"


class StationType(str, Enum):
    REPACKING = "REPACKING"
    PICKING = "PICKING"


class OperatorType(str, Enum):
    ROBOT = "ROBOT"
    WORKER = "WORKER"


class OrderStatus(str, Enum):
    PLANNED = "PLANNED"
    RELEASED = "RELEASED"
    WAITING_FOR_TRANSPORT = "WAITING_FOR_TRANSPORT"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    BLOCKED = "BLOCKED"
    CANCELLED = "CANCELLED"


class SimulationRunStatus(str, Enum):
    INITIALIZED = "INITIALIZED"
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"
    SAVED = "SAVED"
    COMPLETED = "COMPLETED"


class CheckpointType(str, Enum):
    GENESIS = "GENESIS"
    AUTO = "AUTO"
    MANUAL = "MANUAL"


class LUStateType(str, Enum):
    IN_STORAGE = "IN_STORAGE"
    IN_TRANSIT = "IN_TRANSIT"
    AT_STATION = "AT_STATION"


class StationVisualStatus(str, Enum):
    IDLE = "IDLE"
    WAITING_FOR_LU = "WAITING_FOR_LU"
    REPACKING = "REPACKING"
    PICKING = "PICKING"
    BLOCKED_BY_RESERVE_CAPACITY = "BLOCKED_BY_RESERVE_CAPACITY"


class CorridorId(str, Enum):
    CORRIDOR_A_FORWARD = "CORRIDOR_A_FORWARD"
    CORRIDOR_A_RETURN = "CORRIDOR_A_RETURN"
    CORRIDOR_B = "CORRIDOR_B"
    CORRIDOR_C = "CORRIDOR_C"
    CORRIDOR_D = "CORRIDOR_D"


# =====================================================================
# SQLModel Entities
# =====================================================================

class SimulationProfile(SQLModel, table=True):
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    profile_name: str = Field(unique=True, index=True)
    config_yaml: str
    config_hash: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class SimulationState(SQLModel, table=True):
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    profile_id: UUID = Field(foreign_key="simulationprofile.id", index=True)
    genesis_checkpoint_id: Optional[UUID] = Field(default=None)
    parent_state_id: Optional[UUID] = Field(default=None, index=True)
    parent_checkpoint_id: Optional[UUID] = Field(default=None, index=True)
    state_name: str
    is_checkpoint_snapshot: bool = Field(default=False)
    sim_time: float = Field(default=0.0, ge=0.0)
    speed_multiplier: float = Field(default=1.0, ge=0.1, le=10000.0)
    status: SimulationRunStatus = Field(default=SimulationRunStatus.INITIALIZED)
    hours_of_supply: float = Field(default=0.0, ge=0.0)
    master_seed: int = Field(default=42)
    rng_state_json: str = Field(default="{}")
    pio_config_json: str = Field(default="{}")
    exact_wave_cursor: int = Field(default=0, ge=0)
    next_entity_seq: int = Field(default=1, ge=1)
    next_event_seq: int = Field(default=1, ge=1)
    state_digest: str = Field(default="")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class SimulationCheckpoint(SQLModel, table=True):
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    active_state_id: UUID = Field(foreign_key="simulationstate.id", ondelete="CASCADE", index=True)
    snapshot_state_id: UUID = Field(foreign_key="simulationstate.id", ondelete="CASCADE", index=True)
    parent_checkpoint_id: Optional[UUID] = Field(default=None, index=True)
    checkpoint_name: str
    checkpoint_type: CheckpointType
    sim_time: float = Field(default=0.0, ge=0.0)
    event_seq_at_snapshot: int = Field(default=0)
    state_digest: str = Field(default="")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class SimulationEventRecord(SQLModel, table=True):
    __table_args__ = (
        Index("ix_event_record_state_sim_time_priority_seq", "state_id", "sim_time", "priority", "sequence_id"),
    )

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    state_id: UUID = Field(foreign_key="simulationstate.id", ondelete="CASCADE", index=True)
    sequence_id: int = Field(default=0)
    sim_time: float = Field(default=0.0, ge=0.0)
    priority: int = Field(default=50)
    event_type: str
    entity_id: Optional[UUID] = Field(default=None)
    payload_json: str = Field(default="{}")


class Item(SQLModel, table=True):
    __table_args__ = (
        UniqueConstraint("state_id", "item_number", name="uq_item_state_number"),
    )

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    state_id: UUID = Field(foreign_key="simulationstate.id", ondelete="CASCADE", index=True)
    item_number: str
    name: str
    description: Optional[str] = Field(default=None)
    weight_kg_per_case: float = Field(..., gt=0.0)
    abc_class: str = Field(default="B")
    default_pkv_id: Optional[UUID] = Field(default=None)

    packaging_versions: List["PackagingVersion"] = Relationship(
        back_populates="item",
        sa_relationship_kwargs={"cascade": "all, delete-orphan"},
    )


class PackagingVersion(SQLModel, table=True):
    __table_args__ = (
        Index("ix_pkv_state_item", "state_id", "item_id"),
    )

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    state_id: UUID = Field(foreign_key="simulationstate.id", ondelete="CASCADE", index=True)
    item_id: UUID = Field(foreign_key="item.id", ondelete="CASCADE", index=True)
    version_code: str
    layers_per_pallet: int = Field(..., ge=1)
    cases_per_layer: int = Field(..., ge=1)
    cases_per_pallet: int = Field(default=0, ge=0)
    case_length_m: float = Field(..., gt=0.0)
    case_width_m: float = Field(..., gt=0.0)
    case_height_m: float = Field(..., gt=0.0)
    case_volume_m3: float = Field(default=0.0, ge=0.0)
    robot_depalletizable: bool = Field(default=True)
    robot_palletizable: bool = Field(default=True)

    item: Optional[Item] = Relationship(back_populates="packaging_versions")

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        if self.layers_per_pallet and self.cases_per_layer:
            expected_cases = self.layers_per_pallet * self.cases_per_layer
            if not self.cases_per_pallet:
                self.cases_per_pallet = expected_cases
            elif self.cases_per_pallet != expected_cases:
                raise ValueError(
                    f"cases_per_pallet ({self.cases_per_pallet}) must equal "
                    f"layers_per_pallet ({self.layers_per_pallet}) * cases_per_layer ({self.cases_per_layer}) = {expected_cases}"
                )
        if not self.case_volume_m3 and self.case_length_m and self.case_width_m and self.case_height_m:
            self.case_volume_m3 = round(self.case_length_m * self.case_width_m * self.case_height_m, 6)


class LoadingAid(SQLModel, table=True):
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    state_id: UUID = Field(foreign_key="simulationstate.id", ondelete="CASCADE", index=True)
    code: str
    aid_type: LoadingAidType
    tare_weight_kg: float = Field(..., ge=0.0)
    own_volume_m3: float = Field(..., gt=0.0)


class LoadingUnitCubature(SQLModel, table=True):
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    state_id: UUID = Field(foreign_key="simulationstate.id", ondelete="CASCADE", index=True)
    loading_aid_id: UUID = Field(foreign_key="loadingaid.id", ondelete="CASCADE", index=True)
    name: str
    max_base_area_m2: float = Field(..., gt=0.0)
    max_height_m: float = Field(..., gt=0.0)
    max_total_volume_m3: float = Field(..., gt=0.0)
    max_load_volume_m3: float = Field(..., gt=0.0)
    max_weight_kg: float = Field(..., gt=0.0)


class StorageArea(SQLModel, table=True):
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    state_id: UUID = Field(foreign_key="simulationstate.id", ondelete="CASCADE", index=True)
    area_type: StorageAreaType
    name: str
    max_capacity_units: Optional[int] = Field(default=None)
    current_units_count: int = Field(default=0, ge=0)
    reserved_inbound_count: int = Field(default=0, ge=0)


class RepackingStation(SQLModel, table=True):
    __tablename__ = "repacking_station"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    state_id: UUID = Field(foreign_key="simulationstate.id", ondelete="CASCADE", index=True)
    station_code: str
    station_type: StationType
    operator_type: OperatorType
    processing_time_per_unit_s: float = Field(..., gt=0.0)
    is_busy: bool = Field(default=False)
    active_order_id: Optional[UUID] = Field(default=None)
    available_at_sim_time: float = Field(default=0.0, ge=0.0)


class LoadingUnit(SQLModel, table=True):
    __table_args__ = (
        Index("ix_lu_state_area", "state_id", "current_area_type"),
        Index("ix_lu_state_order", "state_id", "allocated_to_order_id"),
    )

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    state_id: UUID = Field(foreign_key="simulationstate.id", ondelete="CASCADE", index=True)
    lu_barcode: str
    loading_aid_id: UUID = Field(foreign_key="loadingaid.id", index=True)
    cubature_id: UUID = Field(foreign_key="loadingunitcubature.id", index=True)
    current_area_type: Optional[StorageAreaType] = Field(default=None)
    current_station_id: Optional[UUID] = Field(default=None)
    in_transit_tpo_id: Optional[UUID] = Field(default=None)
    is_homogeneous: bool = Field(default=True)
    is_robot_compatible: bool = Field(default=True)
    current_load_volume_m3: float = Field(default=0.0, ge=0.0)
    current_total_volume_m3: float = Field(default=0.0, ge=0.0)
    allocated_to_order_id: Optional[UUID] = Field(default=None)

    items: List["LoadingUnitItem"] = Relationship(
        back_populates="loading_unit",
        sa_relationship_kwargs={"cascade": "all, delete-orphan"},
    )

    def calculate_volumes(
        self,
        loading_aid: LoadingAid,
        pkv_map: dict[UUID, PackagingVersion],
    ) -> tuple[float, float]:
        """Calculates and updates (load_volume_m3, total_volume_m3)."""
        load_vol = sum(
            line.case_quantity * pkv_map[line.pkv_id].case_volume_m3
            for line in self.items
            if line.pkv_id in pkv_map
        )
        total_vol = loading_aid.own_volume_m3 + load_vol
        self.current_load_volume_m3 = round(load_vol, 6)
        self.current_total_volume_m3 = round(total_vol, 6)
        return self.current_load_volume_m3, self.current_total_volume_m3

    def validate_cubature(
        self,
        loading_aid: LoadingAid,
        cubature: LoadingUnitCubature,
        pkv_map: dict[UUID, PackagingVersion],
    ) -> None:
        """Validates that items fit within the loading unit cubature."""
        load_vol, total_vol = self.calculate_volumes(loading_aid, pkv_map)
        tol = 1e-6
        if load_vol > cubature.max_load_volume_m3 + tol:
            raise CubatureOverflowError(
                f"Load volume {load_vol} exceeds cubature max_load_volume_m3 {cubature.max_load_volume_m3}"
            )
        if total_vol > cubature.max_total_volume_m3 + tol:
            raise CubatureOverflowError(
                f"Total volume {total_vol} exceeds cubature max_total_volume_m3 {cubature.max_total_volume_m3}"
            )

    def validate_picking_reserve_tray(self, loading_aid: LoadingAid) -> None:
        """Validates picking reserve tray constraints: TRAY, homogeneous, exactly 1 case."""
        if loading_aid.aid_type != LoadingAidType.TRAY:
            raise InvalidPickingReserveTrayError(
                f"Loading aid type must be TRAY, got {loading_aid.aid_type}"
            )
        unique_item_count = len({line.item_id for line in self.items})
        if unique_item_count > 1:
            raise InvalidPickingReserveTrayError(
                f"Picking reserve tray must be homogeneous, contains {unique_item_count} items"
            )
        total_cases = sum(line.case_quantity for line in self.items)
        if total_cases != 1:
            raise InvalidPickingReserveTrayError(
                f"Picking reserve tray must contain exactly 1 case, contains {total_cases}"
            )


class LoadingUnitItem(SQLModel, table=True):
    __table_args__ = (
        Index("ix_lui_state_item", "state_id", "item_id"),
    )

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    state_id: UUID = Field(foreign_key="simulationstate.id", ondelete="CASCADE", index=True)
    lu_id: UUID = Field(foreign_key="loadingunit.id", ondelete="CASCADE", index=True)
    item_id: UUID = Field(foreign_key="item.id", index=True)
    pkv_id: UUID = Field(foreign_key="packagingversion.id", index=True)
    case_quantity: int = Field(..., ge=1)
    layer_quantity: float = Field(default=0.0, ge=0.0)

    loading_unit: Optional[LoadingUnit] = Relationship(back_populates="items")


class RepackingOrder(SQLModel, table=True):
    __table_args__ = (
        Index("ix_rpo_state_status", "state_id", "status"),
    )

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    state_id: UUID = Field(foreign_key="simulationstate.id", ondelete="CASCADE", index=True)
    rpo_number: str
    item_id: UUID = Field(foreign_key="item.id", index=True)
    pkv_id: UUID = Field(foreign_key="packagingversion.id", index=True)
    source_lu_id: Optional[UUID] = Field(default=None)
    target_station_id: Optional[UUID] = Field(default=None)
    target_loading_aid_id: UUID
    target_cubature_id: UUID
    layers_to_repack: int = Field(..., ge=1)
    cases_to_yield: int = Field(default=0, ge=0)
    layers_completed: int = Field(default=0, ge=0)
    status: OrderStatus = Field(default=OrderStatus.PLANNED)
    planned_start_time: float = Field(default=0.0, ge=0.0)
    estimated_duration: float = Field(default=0.0, ge=0.0)
    planned_finish_time: float = Field(default=0.0, ge=0.0)
    latest_finish_time: float = Field(default=0.0, ge=0.0)
    actual_start_time: Optional[float] = Field(default=None)
    actual_finish_time: Optional[float] = Field(default=None)


class PickingOrder(SQLModel, table=True):
    __table_args__ = (
        Index("ix_pio_state_status", "state_id", "status"),
    )

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    state_id: UUID = Field(foreign_key="simulationstate.id", ondelete="CASCADE", index=True)
    pio_number: str
    target_station_id: Optional[UUID] = Field(default=None)
    outbound_lu_id: Optional[UUID] = Field(default=None)
    target_cubature_id: UUID
    status: OrderStatus = Field(default=OrderStatus.PLANNED)
    total_cases_required: int = Field(default=0, ge=0)
    total_cases_picked: int = Field(default=0, ge=0)
    planned_start_time: float = Field(default=0.0, ge=0.0)
    estimated_duration: float = Field(default=0.0, ge=0.0)
    planned_finish_time: float = Field(default=0.0, ge=0.0)
    latest_finish_time: float = Field(default=0.0, ge=0.0)
    actual_start_time: Optional[float] = Field(default=None)
    actual_finish_time: Optional[float] = Field(default=None)

    lines: List["PickingOrderLine"] = Relationship(
        back_populates="order",
        sa_relationship_kwargs={"cascade": "all, delete-orphan"},
    )


class PickingOrderLine(SQLModel, table=True):
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    state_id: UUID = Field(foreign_key="simulationstate.id", ondelete="CASCADE", index=True)
    pio_id: UUID = Field(foreign_key="pickingorder.id", ondelete="CASCADE", index=True)
    item_id: UUID = Field(foreign_key="item.id", index=True)
    pkv_id: UUID = Field(foreign_key="packagingversion.id", index=True)
    cases_required: int = Field(..., ge=1)
    cases_allocated_in_reserve: int = Field(default=0, ge=0)
    cases_picked: int = Field(default=0, ge=0)
    sequence_index: int = Field(default=0, ge=0)

    order: Optional[PickingOrder] = Relationship(back_populates="lines")

    @property
    def line_sequence(self) -> int:
        """1-based line sequence index for human/WMS reading."""
        return self.sequence_index + 1

    @line_sequence.setter
    def line_sequence(self, value: int) -> None:
        self.sequence_index = max(0, value - 1)


class TransportOrder(SQLModel, table=True):
    __table_args__ = (
        Index("ix_tpo_state_status", "state_id", "status"),
    )

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    state_id: UUID = Field(foreign_key="simulationstate.id", ondelete="CASCADE", index=True)
    tpo_number: str
    lu_id: Optional[UUID] = Field(default=None, foreign_key="loadingunit.id", ondelete="SET NULL", index=True)
    related_rpo_id: Optional[UUID] = Field(default=None)
    related_pio_id: Optional[UUID] = Field(default=None)
    source_zone: str
    target_zone: str
    priority: int = Field(default=50)
    transit_duration_s: float = Field(..., ge=0.0)
    status: OrderStatus = Field(default=OrderStatus.PLANNED)
    release_time: float = Field(default=0.0, ge=0.0)
    start_time: Optional[float] = Field(default=None)
    arrival_time: Optional[float] = Field(default=None)
    lane_index: Optional[int] = Field(
        default=None,
        ge=0,
        nullable=True,
        description="Assigned parallel lane index in corridor (0-indexed). None when queued.",
    )


class MovementLog(SQLModel, table=True):
    """Historical interval log recording loading unit state, location, and corridor transitions."""

    __table_args__ = (
        Index("ix_movement_state_time", "state_id", "enter_sim_time", "exit_sim_time"),
        Index("ix_movement_lu", "state_id", "lu_id"),
        Index("ix_movement_state_corridor_time", "state_id", "corridor_id", "enter_sim_time", "exit_sim_time"),
        Index("ix_movement_state_type_loc", "state_id", "state_type", "location_or_source"),
    )

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    profile_id: UUID = Field(foreign_key="simulationprofile.id", ondelete="CASCADE", index=True)
    state_id: UUID = Field(foreign_key="simulationstate.id", ondelete="CASCADE", index=True)
    lu_id: UUID = Field(index=True)
    lu_barcode: str
    loading_aid_type: LoadingAidType
    item_id: Optional[UUID] = Field(default=None)
    item_number: str
    pkv_code: str
    quantity_cases: int
    quantity_layers: float
    is_full_pallet: bool
    is_homogeneous: bool
    is_robot_compatible: bool
    state_type: LUStateType
    location_or_source: str
    target_location: Optional[str] = Field(default=None)
    corridor_id: Optional[CorridorId] = Field(default=None)
    enter_sim_time: float
    exit_sim_time: Optional[float] = Field(default=None)
    order_id: Optional[UUID] = Field(default=None)
    order_number: Optional[str] = Field(default=None)
    lane_index: Optional[int] = Field(
        default=None,
        ge=0,
        nullable=True,
        description="Assigned parallel lane index in corridor (0-indexed).",
    )


class TelemetrySample(SQLModel, table=True):
    """Periodic system-wide inventory and throughput telemetry sample."""

    __table_args__ = (
        UniqueConstraint("state_id", "sim_time", name="uq_telemetry_state_sim_time"),
        Index("ix_telemetry_state_time", "state_id", "sim_time"),
    )

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    profile_id: UUID = Field(foreign_key="simulationprofile.id", ondelete="CASCADE", index=True)
    state_id: UUID = Field(foreign_key="simulationstate.id", ondelete="CASCADE", index=True)
    sim_time: float
    high_bay_pallets: int
    scp_reserve_trays: int
    scp_reserve_max_trays: int
    scp_reserve_utilization_pct: float
    hours_of_supply: float
    shipping_buffer_pallets: int
    corridor_a_fwd_lus_per_min: float
    corridor_a_ret_lus_per_min: float
    corridor_b_lus_per_min: float
    corridor_c_lus_per_min: float
    corridor_d_lus_per_min: float
    high_bay_pallets_by_item_json: str = Field(default="{}")
    scp_reserve_cases: int = Field(default=0)
    scp_reserve_cases_by_item_json: str = Field(default="{}")
    active_repacking_stations: int = Field(default=0)
    active_tpos: int = Field(default=0)
    active_picking_stations: int = Field(default=0)

    @staticmethod
    def _parse_int_map(raw_json: str) -> dict[str, int]:
        if not raw_json:
            return {}
        try:
            parsed = json.loads(raw_json)
        except (TypeError, ValueError):
            return {}
        if not isinstance(parsed, dict):
            return {}
        result: dict[str, int] = {}
        for key, value in parsed.items():
            try:
                result[str(key)] = int(value)
            except (TypeError, ValueError):
                continue
        return result

    @property
    def high_bay_pallets_total(self) -> int:
        return self.high_bay_pallets

    @property
    def high_bay_pallets_by_item(self) -> dict[str, int]:
        return self._parse_int_map(self.high_bay_pallets_by_item_json)

    @property
    def scp_reserve_cases_total(self) -> int:
        if self.scp_reserve_cases or self.scp_reserve_cases_by_item_json not in ("", "{}"):
            return self.scp_reserve_cases
        return self.scp_reserve_trays

    @property
    def scp_reserve_cases_by_item(self) -> dict[str, int]:
        return self._parse_int_map(self.scp_reserve_cases_by_item_json)


# =====================================================================
# Domain Aliases
# =====================================================================

StorageLocation = StorageArea
Container = LoadingUnit
OrderLine = PickingOrderLine
Station = RepackingStation
