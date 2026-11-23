"""Historical replay recorder, interval logging, and snapshot reconstruction DTOs."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Literal, Optional, Tuple
from uuid import UUID, uuid4

import yaml
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, update
from sqlmodel import select

from warehouse_sim.src.models import (
    CorridorId,
    InvalidRewindTargetError,
    Item,
    LoadingAid,
    LoadingAidType,
    LoadingUnit,
    LoadingUnitCubature,
    LoadingUnitItem,
    LUStateType,
    MovementLog,
    OrderStatus,
    PackagingVersion,
    PickingOrder,
    RepackingOrder,
    RepackingStation,
    SimulationRunStatus,
    SimulationState,
    StationType,
    StationVisualStatus,
    StorageArea,
    StorageAreaType,
    TelemetrySample,
    TransportOrder,
)


# =====================================================================
# Scalability Thresholds & Payload Budget Constants
# =====================================================================

PER_ITEM_FULL_MAP_MAX_SKUS = 100
TELEMETRY_SAMPLE_TOP_N = 50
WS_ITEM_MAP_TOP_N = 20
WS_SAMPLE_LU_LIMIT = 20
WS_IN_TRANSIT_LU_LIMIT = 25
WS_QUEUED_LU_LIMIT = 10
WS_FRAME_BUDGET_BYTES = 65536


def _top_n_item_map(counts: dict[str, int], limit: int) -> dict[str, int]:
    """Returns at most `limit` non-zero entries sorted by (-count, item_number)."""
    if limit <= 0 or not counts:
        return {}
    top_entries = sorted(
        ((item_num, int(cnt)) for item_num, cnt in counts.items() if cnt > 0),
        key=lambda kv: (-kv[1], kv[0]),
    )[:limit]
    return dict(top_entries)


# =====================================================================
# Pydantic v2 Replay & Snapshot DTO Schemas (Documentation/06 lines 96-240)
# =====================================================================

class SKUBreakdownItem(BaseModel):
    """Aggregated SKU inventory counts for high bay reserve."""

    item_id: UUID
    item_number: str
    item_name: str
    abc_class: Literal["A", "B", "C"]
    pallet_count: int
    full_pallet_count: int
    partial_pallet_count: int
    total_cases: int


class StationaryLUSummary(BaseModel):
    """Lightweight summary of a stationary loading unit (pallet or tray)."""

    lu_id: UUID
    lu_barcode: str
    loading_aid_type: Literal["PALLET", "TRAY"]
    is_full_pallet: bool
    is_homogeneous: bool
    is_robot_compatible: bool
    item_number: str
    pkv_code: str
    cubature_name: str
    quantity_cases: int
    quantity_layers: float
    current_load_volume_m3: float
    max_load_volume_m3: float
    allocated_order_number: Optional[str] = None
    enter_sim_time: float


class InTransitLU(BaseModel):
    """Loading unit currently traversing a transport corridor."""

    lu_id: UUID
    lu_barcode: str
    tpo_id: UUID
    tpo_number: str
    related_order_number: Optional[str] = None  # RPO-* or PIO-*
    loading_aid_type: Literal["PALLET", "TRAY"]
    is_full_pallet: bool
    is_homogeneous: bool
    item_number: str
    pkv_code: str
    quantity_cases: int
    quantity_layers: float
    corridor_id: CorridorId
    source_zone: str
    target_zone: str
    start_sim_time: float
    end_sim_time: float
    progress: float = Field(..., ge=0.0, le=1.0)
    lane_index: Optional[int] = Field(default=None, description="Corridor lane index (0-indexed)")


class QueuedLU(BaseModel):
    """Loading unit queued and waiting for corridor transport."""

    tpo_id: UUID
    tpo_number: str
    related_order_number: Optional[str] = None
    loading_aid_type: Literal["PALLET", "TRAY"]
    item_number: str
    quantity_cases: int
    source_zone: str
    target_zone: str
    priority: int
    release_time: float


class CorridorTelemetry(BaseModel):
    """Telemetry and active loading units for one corridor lane."""

    corridor_id: CorridorId
    source_zone: str
    target_zone: str
    direction: Literal["FORWARD", "RETURN", "UNIDIRECTIONAL"]
    loading_aid_type: Literal["PALLET", "TRAY"]
    active_transit_count: int
    flow_rate_lus_per_min: float
    high_speed_aggregated_mode: bool
    in_transit_lus: List[InTransitLU]
    lane_count: Optional[int] = Field(
        default=None,
        ge=1,
        description="Number of parallel lanes (n for Corridor B, m for Corridor C, None for unconstrained)",
    )
    queued_count: int = Field(
        default=0,
        ge=0,
        description="Total number of LUs currently queued waiting for transport",
    )
    queued_lus: List[QueuedLU] = Field(
        default_factory=list,
        description="Capped list of queued LUs waiting for a free lane",
    )


class StationCardState(BaseModel):
    """Real-time / historical state of a repacking or picking station."""

    station_id: UUID
    station_code: str
    station_type: Literal["REPACKING", "PICKING"]
    operator_type: Literal["ROBOT", "WORKER"]
    status: StationVisualStatus
    active_order_id: Optional[UUID] = None
    active_order_number: Optional[str] = None  # RPO-* or PIO-*
    current_lu_id: Optional[UUID] = None
    current_lu_barcode: Optional[str] = None
    progress_completed: int  # layers_completed (RPO) or cases_stacked (PIO)
    progress_total: int  # layers_to_repack (RPO) or total_cases_needed (PIO)
    progress_pct: float = Field(..., ge=0.0, le=100.0)
    planned_start_time: Optional[float] = None
    latest_finish_time: Optional[float] = None
    staging_countdown_s: Optional[float] = None  # latest_finish_time - current_sim_time


class HighBayZoneState(BaseModel):
    """Zone 1: High Bay Reserve state and aggregated inventory."""

    zone_id: Literal["ZONE_1_HIGH_BAY"] = "ZONE_1_HIGH_BAY"
    total_pallets: int
    full_pallets_count: int
    partial_pallets_count: int
    total_cases: int
    active_sku_count: Optional[int] = None
    is_truncated: bool = False
    sku_breakdown: List[SKUBreakdownItem]
    sample_lus: List[StationaryLUSummary]


class SCPReserveZoneState(BaseModel):
    """Zone 3: SCP Picking Reserve (tray miniload) state."""

    zone_id: Literal["ZONE_3_SCP_RESERVE"] = "ZONE_3_SCP_RESERVE"
    current_trays: int
    inbound_reserved_trays: int
    max_trays: int
    utilization_pct: float
    hours_of_supply: float
    target_hours_of_supply: float
    health_level: Literal["EMERALD", "AMBER", "CRIMSON"]
    stocked_sku_count: Optional[int] = None
    is_truncated: bool = False
    sku_tray_counts: Dict[str, int]
    total_cases: int = 0
    sku_case_counts: Dict[str, int] = Field(default_factory=dict)
    sample_trays: List[StationaryLUSummary]


class ShippingBufferZoneState(BaseModel):
    """Zone 5: Shipping Buffer outbound pallets and service level."""

    zone_id: Literal["ZONE_5_SHIPPING_BUFFER"] = "ZONE_5_SHIPPING_BUFFER"
    completed_pallets_count: int
    total_cases_shipped: int
    on_time_pct: float
    outbound_pallets: List[StationaryLUSummary]


class ExtendedSimulationStatistics(BaseModel):
    """Point-in-time snapshot of all 5 persisted extended simulation statistics."""

    high_bay_pallets_total: int = 0
    high_bay_pallets_by_item: Dict[str, int] = Field(default_factory=dict)
    scp_reserve_cases_total: int = 0
    scp_reserve_cases_by_item: Dict[str, int] = Field(default_factory=dict)
    active_repacking_stations: int = 0
    active_tpos: int = 0
    active_picking_stations: int = 0


class WarehouseSnapshotPayload(BaseModel):
    """Root snapshot schema containing complete warehouse state at timestamp T."""

    profile_id: str
    profile_name: str
    state_id: UUID
    state_name: str
    mode: Literal["LIVE", "REPLAY"]
    run_status: SimulationRunStatus
    sim_time: float
    sim_time_formatted: str
    speed_multiplier: float
    high_speed_aggregation_active: bool
    high_bay_zone: HighBayZoneState
    repacking_stations: List[StationCardState]
    scp_reserve_zone: SCPReserveZoneState
    picking_stations: List[StationCardState]
    shipping_buffer_zone: ShippingBufferZoneState
    corridors: Dict[CorridorId, CorridorTelemetry]
    extended_statistics: ExtendedSimulationStatistics = Field(
        default_factory=ExtendedSimulationStatistics
    )


class TimelinePoint(BaseModel):
    """Point in time for reserve tray utilization, hours of supply, and extended telemetry series."""

    sim_time: float
    scp_reserve_trays: int
    scp_reserve_utilization_pct: float
    hours_of_supply: float
    high_bay_pallets_total: int = 0
    high_bay_pallets_by_item: Dict[str, int] = Field(default_factory=dict)
    scp_reserve_cases_total: int = 0
    scp_reserve_cases_by_item: Dict[str, int] = Field(default_factory=dict)
    active_repacking_stations: int = 0
    active_tpos: int = 0
    active_picking_stations: int = 0


class TimelineEventMarker(BaseModel):
    """Discrete milestone or bottleneck event marked on timeline."""

    sim_time: float
    marker_type: Literal["CHECKPOINT", "CAPACITY_BOTTLENECK", "PIO_WAVE"]
    label: str


class TimelineResponse(BaseModel):
    """Timeline query response for scrubbing slider and time series chart."""

    profile_id: str
    state_id: UUID
    min_sim_time: float
    max_sim_time: float
    current_sim_time: float
    max_trays: int
    target_hours_of_supply: float
    series: List[TimelinePoint]
    markers: List[TimelineEventMarker]


# =====================================================================
# MovementRecorder Core Engine
# =====================================================================

class MovementRecorder:
    """Historical interval log recording, rewind pruning, and snapshot reconstruction engine."""

    def __init__(self) -> None:
        pass

    # -----------------------------------------------------------------
    # Internal Helpers
    # -----------------------------------------------------------------

    def _close_open_interval(
        self,
        uow: any,
        state_id: UUID,
        lu_id: UUID,
        sim_time: float,
    ) -> None:
        """Closes any open MovementLog interval for the specified loading unit."""
        stmt = (
            select(MovementLog)
            .where(
                MovementLog.state_id == state_id,
                MovementLog.lu_id == lu_id,
            )
            .where(
                (MovementLog.exit_sim_time.is_(None)) | (MovementLog.exit_sim_time >= sim_time)
            )
        )
        open_logs = list(uow.session.exec(stmt).all())
        for log in open_logs:
            log.exit_sim_time = sim_time
            uow.session.add(log)
        if open_logs:
            uow.session.flush()

    def _extract_lu_attributes(
        self,
        uow: any,
        lu: LoadingUnit,
    ) -> dict:
        """Extracts SKU, PKV, and aid attributes from an active LoadingUnit."""
        # 1. Loading Aid
        aid_type = LoadingAidType.PALLET
        if lu.loading_aid_id:
            aid = uow.session.get(LoadingAid, lu.loading_aid_id)
            if aid:
                aid_type = aid.aid_type
            elif "TRAY" in lu.lu_barcode:
                aid_type = LoadingAidType.TRAY

        # 2. Loading Unit Items
        items = list(getattr(lu, "items", []) or [])
        if not items:
            stmt = select(LoadingUnitItem).where(LoadingUnitItem.lu_id == lu.id)
            items = list(uow.session.exec(stmt).all())

        item_id: Optional[UUID] = None
        item_number: str = "NONE"
        pkv_code: str = "NONE"
        quantity_cases: int = 0
        quantity_layers: float = 0.0
        is_full_pallet: bool = False

        if len(items) == 1:
            lui = items[0]
            item_id = lui.item_id
            item = uow.session.get(Item, lui.item_id)
            item_number = item.item_number if item else "UNKNOWN"
            pkv = uow.session.get(PackagingVersion, lui.pkv_id)
            pkv_code = pkv.version_code if pkv else "V1"
            quantity_cases = lui.case_quantity
            quantity_layers = lui.layer_quantity
            if aid_type == LoadingAidType.TRAY:
                is_full_pallet = False
            elif pkv:
                full_cases = pkv.layers_per_pallet * pkv.cases_per_layer
                is_full_pallet = (quantity_cases >= full_cases)
            else:
                is_full_pallet = (quantity_layers >= 1.0)
        elif len(items) > 1:
            item_id = None
            item_number = "MIXED"
            pkv_code = "MIXED"
            quantity_cases = sum(lui.case_quantity for lui in items)
            quantity_layers = sum(lui.layer_quantity for lui in items)
            is_full_pallet = False

        # 3. Profile ID
        profile_id = getattr(lu, "profile_id", None)
        if not profile_id:
            st = uow.states.get_by_id(lu.state_id)
            profile_id = st.profile_id if st else lu.state_id

        return {
            "profile_id": profile_id,
            "aid_type": aid_type,
            "item_id": item_id,
            "item_number": item_number,
            "pkv_code": pkv_code,
            "quantity_cases": quantity_cases,
            "quantity_layers": quantity_layers,
            "is_full_pallet": is_full_pallet,
        }

    # -----------------------------------------------------------------
    # Corridor Mapping Helper
    # -----------------------------------------------------------------

    def map_zones_to_corridor(self, source_zone: str, target_zone: str) -> CorridorId:
        """Deterministically maps source and target zones to one of 5 corridor lanes."""
        is_repacking_target = (
            target_zone.startswith(("RS-", "REP-", "ZONE_2"))
            or target_zone in ("REPACKING", "ZONE_2_REPACKING")
        )
        is_repacking_source = (
            source_zone.startswith(("RS-", "REP-", "ZONE_2"))
            or source_zone in ("REPACKING", "ZONE_2_REPACKING")
        )
        is_picking_target = (
            target_zone.startswith(("PS-", "PICK-", "ZONE_4"))
            or target_zone in ("PICKING", "ZONE_4_PICKING")
        )
        is_picking_source = (
            source_zone.startswith(("PS-", "PICK-", "ZONE_4"))
            or source_zone in ("PICKING", "ZONE_4_PICKING")
        )

        is_high_bay = lambda z: z in ("HIGH_BAY_RESERVE", "ZONE_1_HIGH_BAY")
        is_scp_reserve = lambda z: z in ("PICKING_RESERVE", "ZONE_3_SCP_RESERVE")
        is_shipping = lambda z: z in ("SHIPPING_BUFFER", "ZONE_5_SHIPPING_BUFFER")

        if is_high_bay(source_zone) and is_repacking_target:
            return CorridorId.CORRIDOR_A_FORWARD
        if is_repacking_source and is_high_bay(target_zone):
            return CorridorId.CORRIDOR_A_RETURN
        if is_repacking_source and is_scp_reserve(target_zone):
            return CorridorId.CORRIDOR_B
        if is_scp_reserve(source_zone) and is_picking_target:
            return CorridorId.CORRIDOR_C
        if is_picking_source and is_shipping(target_zone):
            return CorridorId.CORRIDOR_D

        raise ValueError(f"Cannot map route '{source_zone}' -> '{target_zone}' to CorridorId")

    resolve_corridor_id = map_zones_to_corridor

    # -----------------------------------------------------------------
    # Interval Logging Methods
    # -----------------------------------------------------------------

    def record_lu_storage_enter(
        self,
        uow: any,
        lu: LoadingUnit,
        area_type: StorageAreaType | str,
        sim_time: float,
        order_number: Optional[str] = None,
    ) -> MovementLog:
        """Closes prior open interval and logs entry into a storage area."""
        self._close_open_interval(uow, lu.state_id, lu.id, sim_time)

        area_val = area_type.value if hasattr(area_type, "value") else str(area_type)
        attrs = self._extract_lu_attributes(uow, lu)

        log = MovementLog(
            id=uuid4(),
            profile_id=attrs["profile_id"],
            state_id=lu.state_id,
            lu_id=lu.id,
            lu_barcode=lu.lu_barcode,
            loading_aid_type=attrs["aid_type"],
            item_id=attrs["item_id"],
            item_number=attrs["item_number"],
            pkv_code=attrs["pkv_code"],
            quantity_cases=attrs["quantity_cases"],
            quantity_layers=attrs["quantity_layers"],
            is_full_pallet=attrs["is_full_pallet"],
            is_homogeneous=lu.is_homogeneous,
            is_robot_compatible=lu.is_robot_compatible,
            state_type=LUStateType.IN_STORAGE,
            location_or_source=area_val,
            target_location=None,
            corridor_id=None,
            enter_sim_time=sim_time,
            exit_sim_time=None,
            order_id=None,
            order_number=order_number,
        )
        uow.replay.add_movement_log(log)
        uow.session.flush()
        return log

    def record_lu_transit_start(
        self,
        uow: any,
        lu: LoadingUnit,
        tpo: TransportOrder,
        corridor_id: CorridorId,
        start_sim_time: float,
        end_sim_time: float,
        lane_index: Optional[int] = None,
    ) -> MovementLog:
        """Closes prior open interval and logs start of corridor transit."""
        self._close_open_interval(uow, lu.state_id, lu.id, start_sim_time)

        attrs = self._extract_lu_attributes(uow, lu)

        log = MovementLog(
            id=uuid4(),
            profile_id=attrs["profile_id"],
            state_id=lu.state_id,
            lu_id=lu.id,
            lu_barcode=lu.lu_barcode,
            loading_aid_type=attrs["aid_type"],
            item_id=attrs["item_id"],
            item_number=attrs["item_number"],
            pkv_code=attrs["pkv_code"],
            quantity_cases=attrs["quantity_cases"],
            quantity_layers=attrs["quantity_layers"],
            is_full_pallet=attrs["is_full_pallet"],
            is_homogeneous=lu.is_homogeneous,
            is_robot_compatible=lu.is_robot_compatible,
            state_type=LUStateType.IN_TRANSIT,
            location_or_source=tpo.source_zone,
            target_location=tpo.target_zone,
            corridor_id=corridor_id,
            enter_sim_time=start_sim_time,
            exit_sim_time=end_sim_time,
            order_id=tpo.id,
            order_number=tpo.tpo_number,
            lane_index=lane_index,
        )
        uow.replay.add_movement_log(log)
        uow.session.flush()
        return log

    def record_lu_station_enter(
        self,
        uow: any,
        lu: LoadingUnit,
        station: RepackingStation | any,
        order_number: Optional[str],
        sim_time: float,
    ) -> MovementLog:
        """Closes prior open interval and logs arrival at a processing station."""
        self._close_open_interval(uow, lu.state_id, lu.id, sim_time)

        station_code = station.station_code if hasattr(station, "station_code") else str(station)
        active_order_id = getattr(station, "active_order_id", None)
        attrs = self._extract_lu_attributes(uow, lu)

        log = MovementLog(
            id=uuid4(),
            profile_id=attrs["profile_id"],
            state_id=lu.state_id,
            lu_id=lu.id,
            lu_barcode=lu.lu_barcode,
            loading_aid_type=attrs["aid_type"],
            item_id=attrs["item_id"],
            item_number=attrs["item_number"],
            pkv_code=attrs["pkv_code"],
            quantity_cases=attrs["quantity_cases"],
            quantity_layers=attrs["quantity_layers"],
            is_full_pallet=attrs["is_full_pallet"],
            is_homogeneous=lu.is_homogeneous,
            is_robot_compatible=lu.is_robot_compatible,
            state_type=LUStateType.AT_STATION,
            location_or_source=station_code,
            target_location=None,
            corridor_id=None,
            enter_sim_time=sim_time,
            exit_sim_time=None,
            order_id=active_order_id,
            order_number=order_number,
        )
        uow.replay.add_movement_log(log)
        uow.session.flush()
        return log

    def record_lu_decommissioned(
        self,
        uow: any,
        lu_id: UUID,
        sim_time: float,
    ) -> None:
        """Closes active MovementLog interval for a decommissioned/consumed loading unit."""
        stmt = (
            select(MovementLog)
            .where(MovementLog.lu_id == lu_id)
            .where(
                (MovementLog.exit_sim_time.is_(None)) | (MovementLog.exit_sim_time >= sim_time)
            )
        )
        open_logs = list(uow.session.exec(stmt).all())
        for log in open_logs:
            log.exit_sim_time = sim_time
            uow.session.add(log)
        if open_logs:
            uow.session.flush()

    def _collect_extended_telemetry_metrics(
        self,
        uow: any,
        state: SimulationState,
        sim_time: float,
        hb_area: Optional[StorageArea],
        pr_trays: int,
    ) -> dict[str, Any]:
        """Collects per-item inventory, active stations, and active TPO telemetry metrics."""
        catalog_sku_count = int(
            uow.session.scalar(
                select(func.count(Item.id)).where(Item.state_id == state.id)
            )
            or 0
        )

        hb_pallets_by_item: dict[str, int] = {}
        scp_cases_by_item: dict[str, int] = {}
        if 0 < catalog_sku_count <= PER_ITEM_FULL_MAP_MAX_SKUS:
            item_numbers = list(
                uow.session.exec(
                    select(Item.item_number)
                    .where(Item.state_id == state.id)
                    .order_by(Item.item_number)
                ).all()
            )
            for item_num in item_numbers:
                hb_pallets_by_item[item_num] = 0
                scp_cases_by_item[item_num] = 0

        hb_rows = list(
            uow.session.exec(
                select(
                    Item.item_number,
                    func.count(func.distinct(LoadingUnit.id)),
                )
                .select_from(LoadingUnit)
                .join(LoadingUnitItem, LoadingUnitItem.lu_id == LoadingUnit.id)
                .join(Item, Item.id == LoadingUnitItem.item_id)
                .where(
                    LoadingUnit.state_id == state.id,
                    LoadingUnit.current_area_type == StorageAreaType.HIGH_BAY_RESERVE,
                )
                .group_by(Item.item_number)
            ).all()
        )
        has_hb_lu_items = len(hb_rows) > 0
        for item_number, pallet_cnt in hb_rows:
            hb_pallets_by_item[item_number] = int(pallet_cnt or 0)

        pr_rows = list(
            uow.session.exec(
                select(
                    Item.item_number,
                    func.coalesce(func.sum(LoadingUnitItem.case_quantity), 0),
                )
                .select_from(LoadingUnit)
                .join(LoadingUnitItem, LoadingUnitItem.lu_id == LoadingUnit.id)
                .join(Item, Item.id == LoadingUnitItem.item_id)
                .where(
                    LoadingUnit.state_id == state.id,
                    LoadingUnit.current_area_type == StorageAreaType.PICKING_RESERVE,
                )
                .group_by(Item.item_number)
            ).all()
        )
        has_pr_lu_items = len(pr_rows) > 0
        for item_number, case_sum in pr_rows:
            scp_cases_by_item[item_number] = int(case_sum or 0)

        total_stations = int(
            uow.session.scalar(
                select(func.count(RepackingStation.id)).where(
                    RepackingStation.state_id == state.id
                )
            )
            or 0
        )
        total_tpos = int(
            uow.session.scalar(
                select(func.count(TransportOrder.id)).where(
                    TransportOrder.state_id == state.id
                )
            )
            or 0
        )

        active_repacking_stations = 0
        active_picking_stations = 0
        if total_stations > 0:
            station_rows = list(
                uow.session.exec(
                    select(
                        RepackingStation.station_type,
                        func.count(RepackingStation.id),
                    )
                    .where(
                        RepackingStation.state_id == state.id,
                        (RepackingStation.is_busy == True)  # noqa: E712
                        | (RepackingStation.active_order_id.is_not(None)),
                    )
                    .group_by(RepackingStation.station_type)
                ).all()
            )
            for st_type, cnt in station_rows:
                if st_type == StationType.REPACKING:
                    active_repacking_stations = int(cnt or 0)
                elif st_type == StationType.PICKING:
                    active_picking_stations = int(cnt or 0)

        active_tpos = 0
        if total_tpos > 0:
            active_tpos = int(
                uow.session.scalar(
                    select(func.count(TransportOrder.id)).where(
                        TransportOrder.state_id == state.id,
                        TransportOrder.status == OrderStatus.IN_PROGRESS,
                    )
                )
                or 0
            )

        # Synthetic MovementLog-only fallbacks for unit tests without live entity rows
        need_hb_fallback = not has_hb_lu_items
        need_pr_fallback = not has_pr_lu_items
        need_station_fallback = total_stations == 0
        need_tpo_fallback = (total_tpos == 0) and (total_stations == 0)
        if need_hb_fallback or need_pr_fallback or need_station_fallback or need_tpo_fallback:
            active_logs = self.get_active_movement_logs(uow, state.id, sim_time)
            if need_hb_fallback:
                hb_ml_seen: set[tuple[UUID, str]] = set()
                for ml in active_logs:
                    if (
                        ml.state_type == LUStateType.IN_STORAGE
                        and ml.location_or_source == StorageAreaType.HIGH_BAY_RESERVE.value
                    ):
                        pair = (ml.lu_id, ml.item_number)
                        if pair not in hb_ml_seen:
                            hb_ml_seen.add(pair)
                            hb_pallets_by_item[ml.item_number] = (
                                hb_pallets_by_item.get(ml.item_number, 0) + 1
                            )
            if need_pr_fallback:
                for ml in active_logs:
                    if (
                        ml.state_type == LUStateType.IN_STORAGE
                        and ml.location_or_source == StorageAreaType.PICKING_RESERVE.value
                    ):
                        scp_cases_by_item[ml.item_number] = (
                            scp_cases_by_item.get(ml.item_number, 0) + int(ml.quantity_cases or 0)
                        )
            if need_station_fallback:
                repack_codes: set[str] = set()
                picking_codes: set[str] = set()
                for ml in active_logs:
                    if ml.state_type != LUStateType.AT_STATION:
                        continue
                    loc = (ml.location_or_source or "").upper()
                    if loc.startswith(("RS-", "REP")):
                        repack_codes.add(loc)
                    elif loc.startswith(("PS-", "PICK")):
                        picking_codes.add(loc)
                active_repacking_stations = len(repack_codes)
                active_picking_stations = len(picking_codes)
            if need_tpo_fallback:
                active_tpos = sum(
                    1 for ml in active_logs if ml.state_type == LUStateType.IN_TRANSIT
                )

        hb_pallets_sum_lu = sum(hb_pallets_by_item.values())
        hb_pallets = (
            hb_pallets_sum_lu
            if (has_hb_lu_items or hb_area is None)
            else hb_area.current_units_count
        )
        scp_cases_sum = sum(scp_cases_by_item.values())
        scp_reserve_cases = (
            scp_cases_sum if (has_pr_lu_items or scp_cases_sum > 0) else pr_trays
        )

        if catalog_sku_count > PER_ITEM_FULL_MAP_MAX_SKUS:
            hb_json = json.dumps(
                _top_n_item_map(hb_pallets_by_item, TELEMETRY_SAMPLE_TOP_N),
                separators=(",", ":"),
            )
            scp_json = json.dumps(
                _top_n_item_map(scp_cases_by_item, TELEMETRY_SAMPLE_TOP_N),
                separators=(",", ":"),
            )
        else:
            hb_json = json.dumps(hb_pallets_by_item, sort_keys=True)
            scp_json = json.dumps(scp_cases_by_item, sort_keys=True)

        return {
            "high_bay_pallets": hb_pallets,
            "high_bay_pallets_by_item_json": hb_json,
            "scp_reserve_cases": scp_reserve_cases,
            "scp_reserve_cases_by_item_json": scp_json,
            "active_repacking_stations": active_repacking_stations,
            "active_tpos": active_tpos,
            "active_picking_stations": active_picking_stations,
        }

    def record_telemetry_sample(
        self,
        uow: any,
        state: SimulationState,
        sim_time: float,
    ) -> TelemetrySample:
        """Inserts or updates a TelemetrySample row with current warehouse metrics."""
        # 1. Storage counts
        sa_stmt = select(StorageArea).where(StorageArea.state_id == state.id)
        areas = {sa.area_type: sa for sa in uow.session.exec(sa_stmt).all()}

        hb_area = areas.get(StorageAreaType.HIGH_BAY_RESERVE)
        pr_area = areas.get(StorageAreaType.PICKING_RESERVE)
        pr_trays = pr_area.current_units_count if pr_area else 0
        pr_max = pr_area.max_capacity_units or 0 if pr_area else 0
        pr_util = round(100.0 * pr_trays / pr_max, 2) if pr_max > 0 else 0.0

        sb_area = areas.get(StorageAreaType.SHIPPING_BUFFER)
        sb_pallets = sb_area.current_units_count if sb_area else 0

        metrics = self._collect_extended_telemetry_metrics(
            uow=uow,
            state=state,
            sim_time=sim_time,
            hb_area=hb_area,
            pr_trays=pr_trays,
        )

        # 2. Corridor flow rates over trailing 60s (single GROUP BY query)
        t_start = max(0.0, sim_time - 60.0)
        t_end = sim_time

        flow_stmt = (
            select(MovementLog.corridor_id, func.count(MovementLog.id))
            .where(
                MovementLog.state_id == state.id,
                MovementLog.corridor_id.is_not(None),
                MovementLog.enter_sim_time <= t_end,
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

        # 3. Check for existing sample at (state.id, sim_time) to avoid duplicate key error
        existing_stmt = select(TelemetrySample).where(
            TelemetrySample.state_id == state.id,
            TelemetrySample.sim_time == sim_time,
        )
        sample = uow.session.exec(existing_stmt).first()
        telemetry_fields = {
            "high_bay_pallets": metrics["high_bay_pallets"],
            "scp_reserve_trays": pr_trays,
            "scp_reserve_max_trays": pr_max,
            "scp_reserve_utilization_pct": pr_util,
            "hours_of_supply": state.hours_of_supply,
            "shipping_buffer_pallets": sb_pallets,
            "corridor_a_fwd_lus_per_min": flow_a_fwd,
            "corridor_a_ret_lus_per_min": flow_a_ret,
            "corridor_b_lus_per_min": flow_b,
            "corridor_c_lus_per_min": flow_c,
            "corridor_d_lus_per_min": flow_d,
            "high_bay_pallets_by_item_json": metrics["high_bay_pallets_by_item_json"],
            "scp_reserve_cases": metrics["scp_reserve_cases"],
            "scp_reserve_cases_by_item_json": metrics["scp_reserve_cases_by_item_json"],
            "active_repacking_stations": metrics["active_repacking_stations"],
            "active_tpos": metrics["active_tpos"],
            "active_picking_stations": metrics["active_picking_stations"],
        }
        if sample:
            for field_name, value in telemetry_fields.items():
                setattr(sample, field_name, value)
            uow.session.add(sample)
        else:
            sample = TelemetrySample(
                id=uuid4(),
                profile_id=state.profile_id,
                state_id=state.id,
                sim_time=sim_time,
                **telemetry_fields,
            )
            uow.replay.add_telemetry_sample(sample)

        uow.session.flush()
        return sample

    # -----------------------------------------------------------------
    # Rewind Pruning
    # -----------------------------------------------------------------

    def prune_after_rewind(
        self,
        uow: any,
        state_id: UUID,
        target_sim_time: float,
    ) -> None:
        """Deletes movement and telemetry rows beyond target_sim_time and reopens spanning intervals."""
        if target_sim_time < 0.0:
            raise InvalidRewindTargetError(f"Rewind target {target_sim_time} cannot be negative")

        uow.session.flush()

        # 1. Delete MovementLog rows with enter_sim_time > target_sim_time
        uow.session.execute(
            delete(MovementLog).where(
                MovementLog.state_id == state_id,
                MovementLog.enter_sim_time > target_sim_time,
            ),
            execution_options={"synchronize_session": "fetch"},
        )

        # 2. Delete TelemetrySample rows with sim_time > target_sim_time
        uow.session.execute(
            delete(TelemetrySample).where(
                TelemetrySample.state_id == state_id,
                TelemetrySample.sim_time > target_sim_time,
            ),
            execution_options={"synchronize_session": "fetch"},
        )

        # 3. If target_sim_time == 0.0 (Genesis reset), delete non-storage rows
        if target_sim_time == 0.0:
            uow.session.execute(
                delete(MovementLog).where(
                    MovementLog.state_id == state_id,
                    MovementLog.state_type != LUStateType.IN_STORAGE,
                ),
                execution_options={"synchronize_session": "fetch"},
            )

        # 4. Reopen intervals spanning target_sim_time (enter_sim_time <= target_sim_time < exit_sim_time)
        uow.session.execute(
            update(MovementLog)
            .where(
                MovementLog.state_id == state_id,
                MovementLog.enter_sim_time <= target_sim_time,
                MovementLog.exit_sim_time > target_sim_time,
            )
            .values(exit_sim_time=None),
            execution_options={"synchronize_session": "fetch"},
        )

        uow.session.flush()

    def get_corridor_queued_count(
        self,
        uow: any,
        state_id: UUID,
        corridor_id: CorridorId,
        target_sim_time: Optional[float] = None,
    ) -> int:
        """Returns the number of queued loading units waiting for transport in corridor.

        If target_sim_time is None, counts current WAITING_FOR_TRANSPORT orders.
        If target_sim_time is specified, counts orders released by target_sim_time
        that have not yet started (start_time is None or > target_sim_time).
        """
        tpos = uow.orders.get_transport_orders(state_id)
        count = 0
        for tpo in tpos:
            try:
                cid = self.resolve_corridor_id(tpo.source_zone, tpo.target_zone)
            except Exception:
                continue
            if cid != corridor_id:
                continue

            if target_sim_time is None:
                if tpo.status == OrderStatus.WAITING_FOR_TRANSPORT:
                    count += 1
            else:
                rel_time = tpo.release_time if tpo.release_time is not None else 0.0
                st_time = tpo.start_time
                if (
                    rel_time <= target_sim_time
                    and (st_time is None or st_time > target_sim_time)
                    and tpo.status != OrderStatus.CANCELLED
                ):
                    count += 1
        return count

    def get_active_movement_logs(
        self,
        uow: any,
        state_id: UUID,
        sim_time: float,
    ) -> List[MovementLog]:
        """Returns deduplicated active MovementLog rows at simulation timestamp sim_time."""
        ml_stmt = (
            select(MovementLog)
            .where(
                MovementLog.state_id == state_id,
                MovementLog.enter_sim_time <= sim_time,
            )
            .where(
                (MovementLog.exit_sim_time.is_(None)) | (MovementLog.exit_sim_time >= sim_time)
            )
        )
        raw_logs = list(uow.session.exec(ml_stmt).all())

        by_lu: dict[UUID, MovementLog] = {}
        for ml in raw_logs:
            if ml.lu_id not in by_lu:
                by_lu[ml.lu_id] = ml
            else:
                existing = by_lu[ml.lu_id]
                if ml.enter_sim_time > existing.enter_sim_time:
                    by_lu[ml.lu_id] = ml
                elif ml.enter_sim_time == existing.enter_sim_time:
                    if existing.exit_sim_time == sim_time and ml.exit_sim_time != sim_time:
                        by_lu[ml.lu_id] = ml

        return list(by_lu.values())

    # -----------------------------------------------------------------
    # Snapshot Reconstruction
    # -----------------------------------------------------------------

    def reconstruct_snapshot_at(
        self,
        uow: any,
        state_id: UUID,
        target_sim_time: float,
        mode: Literal["LIVE", "REPLAY"] = "REPLAY",
    ) -> WarehouseSnapshotPayload:
        """Reconstructs the complete warehouse state snapshot at an arbitrary timestamp T."""
        if target_sim_time < 0.0:
            raise InvalidRewindTargetError(f"Rewind target {target_sim_time} cannot be negative")

        state = uow.states.get_by_id(state_id)
        if not state:
            raise ValueError(f"SimulationState '{state_id}' not found")

        # Clamp T to [0.0, state.sim_time]
        T = min(float(target_sim_time), float(state.sim_time))
        high_speed_aggregation = (mode == "LIVE" and state.speed_multiplier >= 1000.0)

        hours = int(T // 3600)
        minutes = int((T % 3600) // 60)
        seconds = int(T % 60)
        sim_time_formatted = f"{hours:02d}:{minutes:02d}:{seconds:02d}"

        profile = uow.profiles.get_by_id(state.profile_id)
        profile_name = profile.profile_name if profile else "default"
        profile_id_str = str(state.profile_id)

        # Load profile config defaults
        target_hos = 2.0
        max_trays_config = 500
        if profile and profile.config_yaml:
            try:
                cfg_dict = yaml.safe_load(profile.config_yaml) or {}
                storage_cfg = cfg_dict.get("storage", {})
                target_hos = float(storage_cfg.get("target_hours_of_supply", 2.0))
                max_trays_config = int(storage_cfg.get("picking_reserve_max_trays", 500))
            except Exception:
                pass

        # Query storage areas for capacity
        sa_stmt = select(StorageArea).where(StorageArea.state_id == state_id)
        areas = {sa.area_type: sa for sa in uow.session.exec(sa_stmt).all()}
        pr_area = areas.get(StorageAreaType.PICKING_RESERVE)
        max_trays = pr_area.max_capacity_units if (pr_area and pr_area.max_capacity_units) else max_trays_config

        # Query active MovementLog rows at timestamp T
        active_logs = self.get_active_movement_logs(uow, state_id, T)

        # Categorize into zones
        high_bay_logs = [
            ml for ml in active_logs
            if ml.state_type == LUStateType.IN_STORAGE and ml.location_or_source == StorageAreaType.HIGH_BAY_RESERVE.value
        ]
        reserve_logs = [
            ml for ml in active_logs
            if ml.state_type == LUStateType.IN_STORAGE and ml.location_or_source == StorageAreaType.PICKING_RESERVE.value
        ]
        shipping_logs = [
            ml for ml in active_logs
            if ml.state_type == LUStateType.IN_STORAGE and ml.location_or_source == StorageAreaType.SHIPPING_BUFFER.value
        ]
        station_logs = [
            ml for ml in active_logs if ml.state_type == LUStateType.AT_STATION
        ]
        transit_logs = [
            ml for ml in active_logs if ml.state_type == LUStateType.IN_TRANSIT
        ]

        # -------------------------------------------------------------
        # 1. Zone 1: High Bay Zone State
        # -------------------------------------------------------------
        hb_total_pallets = len(high_bay_logs)
        hb_full_pallets = sum(1 for ml in high_bay_logs if ml.is_full_pallet)
        hb_partial_pallets = sum(1 for ml in high_bay_logs if not ml.is_full_pallet)
        hb_total_cases = sum(ml.quantity_cases for ml in high_bay_logs)

        # SKU Breakdown: query catalog items
        item_stmt = select(Item).where(Item.state_id == state_id).order_by(Item.item_number)
        catalog_items = list(uow.session.exec(item_stmt).all())

        sku_breakdown: List[SKUBreakdownItem] = []
        if catalog_items:
            for item in catalog_items:
                sk_logs = [ml for ml in high_bay_logs if ml.item_id == item.id or ml.item_number == item.item_number]
                sku_breakdown.append(
                    SKUBreakdownItem(
                        item_id=item.id,
                        item_number=item.item_number,
                        item_name=item.name,
                        abc_class=item.abc_class,
                        pallet_count=len(sk_logs),
                        full_pallet_count=sum(1 for ml in sk_logs if ml.is_full_pallet),
                        partial_pallet_count=sum(1 for ml in sk_logs if not ml.is_full_pallet),
                        total_cases=sum(ml.quantity_cases for ml in sk_logs),
                    )
                )
        else:
            # Aggregate from high_bay_logs directly
            item_groups: dict[str, list[MovementLog]] = {}
            for ml in high_bay_logs:
                item_groups.setdefault(ml.item_number, []).append(ml)
            for item_num, sk_logs in sorted(item_groups.items()):
                first = sk_logs[0]
                sku_breakdown.append(
                    SKUBreakdownItem(
                        item_id=first.item_id or first.lu_id,
                        item_number=item_num,
                        item_name=item_num,
                        abc_class="A",
                        pallet_count=len(sk_logs),
                        full_pallet_count=sum(1 for ml in sk_logs if ml.is_full_pallet),
                        partial_pallet_count=sum(1 for ml in sk_logs if not ml.is_full_pallet),
                        total_cases=sum(ml.quantity_cases for ml in sk_logs),
                    )
                )

        # Sample LUs: Top 100 sorted by partial status first (omitted in high-speed mode to keep WS frames < 64 KB)
        if high_speed_aggregation:
            hb_sample_lus = []
        else:
            sorted_hb_logs = sorted(high_bay_logs, key=lambda ml: (ml.is_full_pallet, ml.lu_barcode))[:100]
            hb_sample_lus = [
                StationaryLUSummary(
                    lu_id=ml.lu_id,
                    lu_barcode=ml.lu_barcode,
                    loading_aid_type="PALLET" if ml.loading_aid_type == LoadingAidType.PALLET else "TRAY",
                    is_full_pallet=ml.is_full_pallet,
                    is_homogeneous=ml.is_homogeneous,
                    is_robot_compatible=ml.is_robot_compatible,
                    item_number=ml.item_number,
                    pkv_code=ml.pkv_code,
                    cubature_name="STANDARD_PALLET",
                    quantity_cases=ml.quantity_cases,
                    quantity_layers=ml.quantity_layers,
                    current_load_volume_m3=0.0,
                    max_load_volume_m3=1.5,
                    allocated_order_number=ml.order_number,
                    enter_sim_time=ml.enter_sim_time,
                )
                for ml in sorted_hb_logs
            ]

        high_bay_zone = HighBayZoneState(
            total_pallets=hb_total_pallets,
            full_pallets_count=hb_full_pallets,
            partial_pallets_count=hb_partial_pallets,
            total_cases=hb_total_cases,
            sku_breakdown=sku_breakdown,
            sample_lus=hb_sample_lus,
        )

        # -------------------------------------------------------------
        # 2. Zone 3: SCP Reserve Zone State
        # -------------------------------------------------------------
        current_trays = len(reserve_logs)
        inbound_reserved = sum(1 for ml in transit_logs if ml.corridor_id == CorridorId.CORRIDOR_B)
        utilization_pct = round(100.0 * current_trays / max_trays, 2) if max_trays > 0 else 0.0

        # Hours of supply from TelemetrySample at or before T
        ts_stmt = (
            select(TelemetrySample)
            .where(TelemetrySample.state_id == state_id, TelemetrySample.sim_time <= T)
            .order_by(TelemetrySample.sim_time.desc())
        )
        latest_sample = uow.session.exec(ts_stmt).first()
        if mode == "LIVE":
            hours_of_supply = state.hours_of_supply if state.hours_of_supply is not None else 0.0
        else:
            hours_of_supply = (
                latest_sample.hours_of_supply
                if latest_sample and latest_sample.hours_of_supply is not None
                else (state.hours_of_supply or 0.0)
            )

        # Active PIO demand check
        pio_demand_stmt = select(PickingOrder).where(
            PickingOrder.state_id == state_id,
            PickingOrder.status != OrderStatus.COMPLETED,
        )
        active_pios = list(uow.session.exec(pio_demand_stmt).all())
        has_active_pio_demand = len(active_pios) > 0

        # Health Level Derivation
        if utilization_pct >= 95.0 or (hours_of_supply < 0.25 * target_hos and has_active_pio_demand):
            health_level = "CRIMSON"
        elif (80.0 <= utilization_pct < 95.0) or (0.25 * target_hos <= hours_of_supply < 0.60 * target_hos):
            health_level = "AMBER"
        else:
            health_level = "EMERALD"

        sku_tray_counts: dict[str, int] = {}
        for ml in reserve_logs:
            sku_tray_counts[ml.item_number] = sku_tray_counts.get(ml.item_number, 0) + 1

        if high_speed_aggregation:
            sample_trays = []
        else:
            sorted_res_logs = sorted(reserve_logs, key=lambda ml: ml.lu_barcode)[:100]
            sample_trays = [
                StationaryLUSummary(
                    lu_id=ml.lu_id,
                    lu_barcode=ml.lu_barcode,
                    loading_aid_type="TRAY",
                    is_full_pallet=False,
                    is_homogeneous=ml.is_homogeneous,
                    is_robot_compatible=ml.is_robot_compatible,
                    item_number=ml.item_number,
                    pkv_code=ml.pkv_code,
                    cubature_name="STANDARD_TRAY",
                    quantity_cases=ml.quantity_cases,
                    quantity_layers=ml.quantity_layers,
                    current_load_volume_m3=0.0,
                    max_load_volume_m3=0.05,
                    allocated_order_number=ml.order_number,
                    enter_sim_time=ml.enter_sim_time,
                )
                for ml in sorted_res_logs
            ]

        # Resolve extended statistics: live entity state, persisted REPLAY sample, or MovementLog fallback
        use_latest_sample = (
            mode != "LIVE"
            and latest_sample is not None
            and not (not latest_sample.high_bay_pallets_by_item and hb_total_pallets > 0)
        )
        if mode == "LIVE":
            ext_metrics = self._collect_extended_telemetry_metrics(
                uow=uow,
                state=state,
                sim_time=T,
                hb_area=areas.get(StorageAreaType.HIGH_BAY_RESERVE),
                pr_trays=current_trays,
            )
            ext_hb_pallets_total = int(ext_metrics["high_bay_pallets"])
            ext_hb_pallets_by_item = {
                str(k): int(v)
                for k, v in json.loads(ext_metrics["high_bay_pallets_by_item_json"]).items()
            }
            ext_scp_cases_total = int(ext_metrics["scp_reserve_cases"])
            ext_scp_cases_by_item = {
                str(k): int(v)
                for k, v in json.loads(ext_metrics["scp_reserve_cases_by_item_json"]).items()
            }
            ext_active_repacking: Optional[int] = int(
                ext_metrics["active_repacking_stations"]
            )
            ext_active_tpos: int = int(ext_metrics["active_tpos"])
            ext_active_picking: Optional[int] = int(
                ext_metrics["active_picking_stations"]
            )
        elif use_latest_sample:
            ext_hb_pallets_total = latest_sample.high_bay_pallets_total
            ext_hb_pallets_by_item = latest_sample.high_bay_pallets_by_item
            ext_scp_cases_total = latest_sample.scp_reserve_cases_total
            ext_scp_cases_by_item = latest_sample.scp_reserve_cases_by_item
            ext_active_repacking = latest_sample.active_repacking_stations
            ext_active_tpos = latest_sample.active_tpos
            ext_active_picking = latest_sample.active_picking_stations
        else:
            ext_hb_pallets_by_item = {item.item_number: 0 for item in catalog_items}
            for sb in sku_breakdown:
                ext_hb_pallets_by_item[sb.item_number] = sb.pallet_count
            ext_hb_pallets_total = sum(ext_hb_pallets_by_item.values())

            ext_scp_cases_by_item = {item.item_number: 0 for item in catalog_items}
            for ml in reserve_logs:
                ext_scp_cases_by_item[ml.item_number] = (
                    ext_scp_cases_by_item.get(ml.item_number, 0)
                    + int(ml.quantity_cases or 0)
                )
            ext_scp_cases_total = sum(ext_scp_cases_by_item.values())
            ext_active_repacking = None
            ext_active_tpos = len(transit_logs)
            ext_active_picking = None

        scp_reserve_zone = SCPReserveZoneState(
            current_trays=current_trays,
            inbound_reserved_trays=inbound_reserved,
            max_trays=max_trays,
            utilization_pct=utilization_pct,
            hours_of_supply=hours_of_supply,
            target_hours_of_supply=target_hos,
            health_level=health_level,
            sku_tray_counts=sku_tray_counts,
            total_cases=ext_scp_cases_total,
            sku_case_counts=ext_scp_cases_by_item,
            sample_trays=sample_trays,
        )

        # -------------------------------------------------------------
        # 3. Zone 5: Shipping Buffer Zone State
        # -------------------------------------------------------------
        completed_pallets_count = len(shipping_logs)
        total_cases_shipped = sum(ml.quantity_cases for ml in shipping_logs)

        # On-time %
        completed_pios_stmt = select(PickingOrder).where(
            PickingOrder.state_id == state_id,
            PickingOrder.actual_finish_time.is_not(None),
            PickingOrder.actual_finish_time <= T,
        )
        completed_pios = list(uow.session.exec(completed_pios_stmt).all())
        if completed_pios:
            on_time_count = sum(1 for p in completed_pios if p.actual_finish_time <= p.latest_finish_time)
            on_time_pct = round(100.0 * on_time_count / len(completed_pios), 2)
        else:
            on_time_pct = 100.0

        sorted_ship_logs = sorted(shipping_logs, key=lambda ml: ml.lu_barcode)[:100]
        outbound_pallets = [
            StationaryLUSummary(
                lu_id=ml.lu_id,
                lu_barcode=ml.lu_barcode,
                loading_aid_type="PALLET",
                is_full_pallet=ml.is_full_pallet,
                is_homogeneous=ml.is_homogeneous,
                is_robot_compatible=ml.is_robot_compatible,
                item_number=ml.item_number,
                pkv_code=ml.pkv_code,
                cubature_name="OUTBOUND_PALLET",
                quantity_cases=ml.quantity_cases,
                quantity_layers=ml.quantity_layers,
                current_load_volume_m3=0.0,
                max_load_volume_m3=1.5,
                allocated_order_number=ml.order_number,
                enter_sim_time=ml.enter_sim_time,
            )
            for ml in sorted_ship_logs
        ]

        shipping_buffer_zone = ShippingBufferZoneState(
            completed_pallets_count=completed_pallets_count,
            total_cases_shipped=total_cases_shipped,
            on_time_pct=on_time_pct,
            outbound_pallets=outbound_pallets,
        )

        # -------------------------------------------------------------
        # 4. Zone 2 & Zone 4: Station Cards State
        # -------------------------------------------------------------
        sta_stmt = select(RepackingStation).where(RepackingStation.state_id == state_id).order_by(RepackingStation.station_code)
        stations = list(uow.session.exec(sta_stmt).all())

        repacking_stations: List[StationCardState] = []
        picking_stations: List[StationCardState] = []

        for st in stations:
            # Active LU at station
            lu_at_station = next((ml for ml in station_logs if ml.location_or_source == st.station_code), None)

            # Inbound LU in transit to this station
            inbound_lu = next(
                (ml for ml in transit_logs if ml.target_location == st.station_code),
                None
            )

            # Active order assigned to station
            rpo: Optional[RepackingOrder] = None
            pio: Optional[PickingOrder] = None
            if st.station_type == StationType.REPACKING:
                if st.active_order_id:
                    rpo = uow.session.get(RepackingOrder, st.active_order_id)
                if not rpo:
                    # Look up by assigned station
                    rpo_stmt = select(RepackingOrder).where(
                        RepackingOrder.state_id == state_id,
                        RepackingOrder.target_station_id == st.id,
                        RepackingOrder.status.in_([OrderStatus.WAITING_FOR_TRANSPORT, OrderStatus.IN_PROGRESS, OrderStatus.BLOCKED]),
                    )
                    rpo = uow.session.exec(rpo_stmt).first()
            else:
                if st.active_order_id:
                    pio = uow.session.get(PickingOrder, st.active_order_id)
                if not pio:
                    pio_stmt = select(PickingOrder).where(
                        PickingOrder.state_id == state_id,
                        PickingOrder.target_station_id == st.id,
                        PickingOrder.status.in_([OrderStatus.WAITING_FOR_TRANSPORT, OrderStatus.IN_PROGRESS]),
                    )
                    pio = uow.session.exec(pio_stmt).first()

            # 5 Visual Status Rules
            # Rule 1: BLOCKED_BY_RESERVE_CAPACITY
            is_blocked = False
            if st.station_type == StationType.REPACKING and rpo:
                if rpo.status == OrderStatus.BLOCKED:
                    is_blocked = True
                elif (current_trays + inbound_reserved >= max_trays) and (lu_at_station is not None or st.is_busy):
                    is_blocked = True

            # Rule 2: WAITING_FOR_LU
            is_waiting = False
            if not is_blocked:
                if inbound_lu is not None and lu_at_station is None:
                    is_waiting = True
                elif rpo and rpo.status == OrderStatus.WAITING_FOR_TRANSPORT and lu_at_station is None:
                    is_waiting = True
                elif pio and pio.status == OrderStatus.WAITING_FOR_TRANSPORT and lu_at_station is None:
                    is_waiting = True

            # Derive visual status
            if is_blocked:
                v_status = StationVisualStatus.BLOCKED_BY_RESERVE_CAPACITY
            elif is_waiting:
                v_status = StationVisualStatus.WAITING_FOR_LU
            elif (lu_at_station is not None or st.is_busy) and st.station_type == StationType.REPACKING:
                v_status = StationVisualStatus.REPACKING
            elif (lu_at_station is not None or st.is_busy) and st.station_type == StationType.PICKING:
                v_status = StationVisualStatus.PICKING
            else:
                v_status = StationVisualStatus.IDLE

            # Progress & Order fields
            active_order_id: Optional[UUID] = None
            active_order_number: Optional[str] = None
            progress_completed = 0
            progress_total = 0
            progress_pct = 0.0
            planned_start: Optional[float] = None
            latest_finish: Optional[float] = None
            staging_countdown: Optional[float] = None

            if rpo:
                active_order_id = rpo.id
                active_order_number = rpo.rpo_number
                progress_completed = rpo.layers_completed
                progress_total = max(1, rpo.layers_to_repack)
                progress_pct = min(100.0, max(0.0, round(100.0 * progress_completed / progress_total, 2)))
                planned_start = rpo.planned_start_time
                latest_finish = rpo.latest_finish_time
                if latest_finish is not None:
                    staging_countdown = max(0.0, latest_finish - T)
            elif pio:
                active_order_id = pio.id
                active_order_number = pio.pio_number
                lines = uow.orders.get_picking_order_lines(pio.id)
                progress_completed = sum(line.cases_picked for line in lines)
                progress_total = max(1, sum(line.cases_required for line in lines))
                progress_pct = min(100.0, max(0.0, round(100.0 * progress_completed / progress_total, 2)))
                planned_start = pio.planned_start_time
                latest_finish = pio.latest_finish_time
                if latest_finish is not None:
                    staging_countdown = max(0.0, latest_finish - T)

            card = StationCardState(
                station_id=st.id,
                station_code=st.station_code,
                station_type="REPACKING" if st.station_type == StationType.REPACKING else "PICKING",
                operator_type="ROBOT" if st.operator_type.value == "ROBOT" else "WORKER",
                status=v_status,
                active_order_id=active_order_id,
                active_order_number=active_order_number,
                current_lu_id=lu_at_station.lu_id if lu_at_station else None,
                current_lu_barcode=lu_at_station.lu_barcode if lu_at_station else None,
                progress_completed=progress_completed,
                progress_total=progress_total,
                progress_pct=progress_pct,
                planned_start_time=planned_start,
                latest_finish_time=latest_finish,
                staging_countdown_s=staging_countdown,
            )

            if st.station_type == StationType.REPACKING:
                repacking_stations.append(card)
            else:
                picking_stations.append(card)

        if ext_active_repacking is None:
            ext_active_repacking = sum(
                1
                for card in repacking_stations
                if card.status
                in (
                    StationVisualStatus.REPACKING,
                    StationVisualStatus.BLOCKED_BY_RESERVE_CAPACITY,
                )
                or card.active_order_id is not None
            )
        if ext_active_picking is None:
            ext_active_picking = sum(
                1
                for card in picking_stations
                if card.status == StationVisualStatus.PICKING
                or card.active_order_id is not None
            )

        # -------------------------------------------------------------
        # 5. Corridors Telemetry
        # -------------------------------------------------------------
        corridor_definitions = [
            (
                CorridorId.CORRIDOR_A_FORWARD,
                "ZONE_1_HIGH_BAY",
                "ZONE_2_REPACKING",
                "FORWARD",
                "PALLET",
            ),
            (
                CorridorId.CORRIDOR_A_RETURN,
                "ZONE_2_REPACKING",
                "ZONE_1_HIGH_BAY",
                "RETURN",
                "PALLET",
            ),
            (
                CorridorId.CORRIDOR_B,
                "ZONE_2_REPACKING",
                "ZONE_3_SCP_RESERVE",
                "UNIDIRECTIONAL",
                "TRAY",
            ),
            (
                CorridorId.CORRIDOR_C,
                "ZONE_3_SCP_RESERVE",
                "ZONE_4_PICKING",
                "UNIDIRECTIONAL",
                "TRAY",
            ),
            (
                CorridorId.CORRIDOR_D,
                "ZONE_4_PICKING",
                "ZONE_5_SHIPPING_BUFFER",
                "UNIDIRECTIONAL",
                "PALLET",
            ),
        ]

        # Derive corridor lane counts from profile config
        corridor_b_lanes: Optional[int] = None
        corridor_c_lanes: Optional[int] = None
        if profile and profile.config_yaml:
            try:
                cfg_dict = yaml.safe_load(profile.config_yaml) or {}
                stations_cfg = cfg_dict.get("stations", {})
                transport_cfg = cfg_dict.get("transport", {})

                b_paths = transport_cfg.get("corridor_b_paths")
                if b_paths is not None:
                    corridor_b_lanes = int(b_paths)
                else:
                    r_robot = stations_cfg.get("repacking_robot", {}).get("count", 0)
                    r_worker = stations_cfg.get("repacking_worker", {}).get("count", 0)
                    if r_robot + r_worker > 0:
                        corridor_b_lanes = r_robot + r_worker

                c_paths = transport_cfg.get("corridor_c_paths")
                if c_paths is not None:
                    corridor_c_lanes = int(c_paths)
                else:
                    p_robot = stations_cfg.get("picking_robot", {}).get("count", 0)
                    if p_robot > 0:
                        corridor_c_lanes = p_robot
            except Exception:
                pass

        if corridor_b_lanes is None:
            repack_count = sum(1 for s in stations if s.station_type == StationType.REPACKING)
            corridor_b_lanes = repack_count if repack_count > 0 else None
        if corridor_c_lanes is None:
            picking_count = sum(1 for s in stations if s.station_type == StationType.PICKING)
            corridor_c_lanes = picking_count if picking_count > 0 else None

        # Build fast order maps and single-pass queued TPO categorization
        pio_map = {p.id: p.pio_number for p in uow.orders.get_picking_orders(state_id)}
        rpo_map = {r.id: r.rpo_number for r in uow.orders.get_repacking_orders(state_id)}
        all_tpos = list(uow.orders.get_transport_orders(state_id))
        tpo_map = {t.id: t for t in all_tpos}

        queued_by_corridor: Dict[CorridorId, List[TransportOrder]] = {
            cid_item: [] for cid_item, _, _, _, _ in corridor_definitions
        }
        is_live_queue = (mode == "LIVE" or T >= state.sim_time)
        for tpo in all_tpos:
            try:
                tpo_cid = self.resolve_corridor_id(tpo.source_zone, tpo.target_zone)
            except Exception:
                continue

            if tpo_cid not in queued_by_corridor:
                continue

            if is_live_queue:
                if tpo.status == OrderStatus.WAITING_FOR_TRANSPORT:
                    queued_by_corridor[tpo_cid].append(tpo)
            else:
                rel_time = tpo.release_time if tpo.release_time is not None else 0.0
                st_time = tpo.start_time
                if (
                    rel_time <= T
                    and (st_time is None or st_time > T)
                    and tpo.status != OrderStatus.CANCELLED
                ):
                    queued_by_corridor[tpo_cid].append(tpo)

        t_flow_start = max(0.0, T - 60.0)
        corridors_map: Dict[CorridorId, CorridorTelemetry] = {}

        for cid, src_z, tgt_z, direction, aid_t in corridor_definitions:
            c_logs = [ml for ml in transit_logs if ml.corridor_id == cid]
            active_count = len(c_logs)

            # Flow rate query
            f_stmt = (
                select(MovementLog)
                .where(
                    MovementLog.state_id == state_id,
                    MovementLog.corridor_id == cid,
                    MovementLog.enter_sim_time <= T,
                )
                .where(
                    (MovementLog.exit_sim_time.is_(None)) | (MovementLog.exit_sim_time >= t_flow_start)
                )
            )
            flow_count = float(len(list(uow.session.exec(f_stmt).all())))

            # InTransitLU objects
            in_transit_list: List[InTransitLU] = []
            for ml in c_logs:
                st_time = ml.enter_sim_time
                tpo = tpo_map.get(ml.order_id) if ml.order_id else None
                if ml.exit_sim_time is not None:
                    en_time = ml.exit_sim_time
                elif tpo and tpo.arrival_time:
                    en_time = tpo.arrival_time
                else:
                    en_time = st_time + 10.0

                dur = max(1e-6, en_time - st_time)
                progress = min(1.0, max(0.0, (T - st_time) / dur))

                related_order_no: Optional[str] = None
                if tpo:
                    related_order_no = pio_map.get(tpo.related_pio_id) or rpo_map.get(tpo.related_rpo_id)

                in_transit_list.append(
                    InTransitLU(
                        lu_id=ml.lu_id,
                        lu_barcode=ml.lu_barcode,
                        tpo_id=ml.order_id or ml.id,
                        tpo_number=ml.order_number or f"TPO-{str(ml.id)[:8]}",
                        related_order_number=related_order_no,
                        loading_aid_type="PALLET" if ml.loading_aid_type == LoadingAidType.PALLET else "TRAY",
                        is_full_pallet=ml.is_full_pallet,
                        is_homogeneous=ml.is_homogeneous,
                        item_number=ml.item_number,
                        pkv_code=ml.pkv_code,
                        quantity_cases=ml.quantity_cases,
                        quantity_layers=ml.quantity_layers,
                        corridor_id=cid,
                        source_zone=ml.location_or_source,
                        target_zone=ml.target_location or tgt_z,
                        start_sim_time=st_time,
                        end_sim_time=en_time,
                        progress=round(progress, 6),
                        lane_index=ml.lane_index,
                    )
                )

            # High-speed aggregation cap
            if high_speed_aggregation and len(in_transit_list) > 50:
                in_transit_list = in_transit_list[:50]

            # Corridor lane count and queued LUs
            if cid == CorridorId.CORRIDOR_B:
                c_lane_count = corridor_b_lanes
            elif cid == CorridorId.CORRIDOR_C:
                c_lane_count = corridor_c_lanes
            else:
                c_lane_count = None

            matching_queued = queued_by_corridor.get(cid, [])
            matching_queued.sort(
                key=lambda t: (
                    t.release_time if t.release_time is not None else 0.0,
                    t.priority if t.priority is not None else 0,
                    t.tpo_number or "",
                )
            )
            q_count = len(matching_queued)
            q_lus: List[QueuedLU] = []
            if not high_speed_aggregation:
                for q_tpo in matching_queued[:20]:
                    lu_obj = uow.session.get(LoadingUnit, q_tpo.lu_id) if q_tpo.lu_id else None
                    if lu_obj:
                        attrs = self._extract_lu_attributes(uow, lu_obj)
                        q_aid_type = "PALLET" if str(attrs["aid_type"]).endswith("PALLET") else "TRAY"
                        q_item_num = attrs["item_number"]
                        q_qty_cases = attrs["quantity_cases"]
                    else:
                        q_aid_type = "PALLET" if aid_t == "PALLET" else "TRAY"
                        q_item_num = "UNKNOWN"
                        q_qty_cases = 0

                    q_rel_order = pio_map.get(q_tpo.related_pio_id) or rpo_map.get(q_tpo.related_rpo_id)
                    q_lus.append(
                        QueuedLU(
                            tpo_id=q_tpo.id,
                            tpo_number=q_tpo.tpo_number,
                            related_order_number=q_rel_order,
                            loading_aid_type=q_aid_type,
                            item_number=q_item_num,
                            quantity_cases=q_qty_cases,
                            source_zone=q_tpo.source_zone,
                            target_zone=q_tpo.target_zone,
                            priority=q_tpo.priority,
                            release_time=q_tpo.release_time if q_tpo.release_time is not None else 0.0,
                        )
                    )

            corridors_map[cid] = CorridorTelemetry(
                corridor_id=cid,
                source_zone=src_z,
                target_zone=tgt_z,
                direction=direction,
                loading_aid_type=aid_t,
                active_transit_count=active_count,
                flow_rate_lus_per_min=flow_count,
                high_speed_aggregated_mode=high_speed_aggregation,
                in_transit_lus=in_transit_list,
                lane_count=c_lane_count,
                queued_count=q_count,
                queued_lus=q_lus,
            )

        extended_statistics = ExtendedSimulationStatistics(
            high_bay_pallets_total=ext_hb_pallets_total,
            high_bay_pallets_by_item=ext_hb_pallets_by_item,
            scp_reserve_cases_total=ext_scp_cases_total,
            scp_reserve_cases_by_item=ext_scp_cases_by_item,
            active_repacking_stations=ext_active_repacking,
            active_tpos=ext_active_tpos,
            active_picking_stations=ext_active_picking,
        )

        return WarehouseSnapshotPayload(
            profile_id=profile_id_str,
            profile_name=profile_name,
            state_id=state_id,
            state_name=state.state_name,
            mode=mode,
            run_status=state.status,
            sim_time=T,
            sim_time_formatted=sim_time_formatted,
            speed_multiplier=state.speed_multiplier,
            high_speed_aggregation_active=high_speed_aggregation,
            high_bay_zone=high_bay_zone,
            repacking_stations=repacking_stations,
            scp_reserve_zone=scp_reserve_zone,
            picking_stations=picking_stations,
            shipping_buffer_zone=shipping_buffer_zone,
            corridors=corridors_map,
            extended_statistics=extended_statistics,
        )

    # -------------------------------------------------------------
    # Timeline Query
    # -------------------------------------------------------------

    def get_timeline_response(
        self,
        uow: any,
        state_id: UUID,
        max_points: int = 500,
    ) -> TimelineResponse:
        """Returns timeline time-series sparkline data and discrete event markers."""
        state = uow.states.get_by_id(state_id)
        if not state:
            raise ValueError(f"SimulationState '{state_id}' not found")

        samples = uow.replay.get_telemetry_samples(state_id)

        target_hos = 2.0
        max_trays_config = 500
        profile = uow.profiles.get_by_id(state.profile_id)
        if profile and profile.config_yaml:
            try:
                cfg_dict = yaml.safe_load(profile.config_yaml) or {}
                storage_cfg = cfg_dict.get("storage", {})
                target_hos = float(storage_cfg.get("target_hours_of_supply", 2.0))
                max_trays_config = int(storage_cfg.get("picking_reserve_max_trays", 500))
            except Exception:
                pass

        sa_stmt = select(StorageArea).where(StorageArea.state_id == state_id)
        areas = {sa.area_type: sa for sa in uow.session.exec(sa_stmt).all()}
        pr_area = areas.get(StorageAreaType.PICKING_RESERVE)
        max_trays = pr_area.max_capacity_units if (pr_area and pr_area.max_capacity_units) else max_trays_config

        if not samples:
            min_sim_time = 0.0
            max_sim_time = state.sim_time
            series = []
        else:
            min_sim_time = samples[0].sim_time
            max_sim_time = samples[-1].sim_time
            if len(samples) > max_points:
                step = len(samples) / float(max_points)
                sampled_raw = [samples[int(i * step)] for i in range(max_points)]
                if sampled_raw[-1] != samples[-1]:
                    sampled_raw[-1] = samples[-1]
            else:
                sampled_raw = samples

            series = [
                TimelinePoint(
                    sim_time=s.sim_time,
                    scp_reserve_trays=s.scp_reserve_trays,
                    scp_reserve_utilization_pct=s.scp_reserve_utilization_pct,
                    hours_of_supply=s.hours_of_supply,
                    high_bay_pallets_total=s.high_bay_pallets_total,
                    high_bay_pallets_by_item=s.high_bay_pallets_by_item,
                    scp_reserve_cases_total=s.scp_reserve_cases_total,
                    scp_reserve_cases_by_item=s.scp_reserve_cases_by_item,
                    active_repacking_stations=s.active_repacking_stations,
                    active_tpos=s.active_tpos,
                    active_picking_stations=s.active_picking_stations,
                )
                for s in sampled_raw
            ]

        # Markers from checkpoints
        checkpoints = uow.states.list_checkpoints(state_id)
        markers = [
            TimelineEventMarker(
                sim_time=c.sim_time,
                marker_type="CHECKPOINT",
                label=c.checkpoint_name or f"Checkpoint @ {c.sim_time:.1f}s",
            )
            for c in checkpoints
        ]

        return TimelineResponse(
            profile_id=str(state.profile_id),
            state_id=state_id,
            min_sim_time=min_sim_time,
            max_sim_time=max_sim_time,
            current_sim_time=state.sim_time,
            max_trays=max_trays,
            target_hours_of_supply=target_hos,
            series=series,
            markers=markers,
        )


__all__ = [
    "CorridorTelemetry",
    "ExtendedSimulationStatistics",
    "HighBayZoneState",
    "InTransitLU",
    "MovementRecorder",
    "QueuedLU",
    "SCPReserveZoneState",
    "SKUBreakdownItem",
    "ShippingBufferZoneState",
    "StationCardState",
    "StationaryLUSummary",
    "TimelineEventMarker",
    "TimelinePoint",
    "TimelineResponse",
    "WarehouseSnapshotPayload",
]
