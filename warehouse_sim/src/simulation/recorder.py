"""Historical replay recorder, interval logging, and snapshot reconstruction DTOs."""

from __future__ import annotations

from bisect import bisect_left, bisect_right
import json
from typing import Any, Dict, List, Literal, Optional, Tuple
from uuid import UUID, uuid4

from pydantic import BaseModel, Field
from sqlalchemy import delete, func, update
from sqlmodel import select

from warehouse_sim.src.item_catalog import yaml_safe_load_fast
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
    PickingOrderLine,
    RepackingOrder,
    RepackingStation,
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


def _chunked(values: list[Any], size: int = 500) -> list[list[Any]]:
    """Splits a list into fixed-size chunks for SQLite IN-clause safety."""
    return [values[i : i + size] for i in range(0, len(values), size)]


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
        self._profile_meta_cache: dict[tuple[UUID, str], tuple[str, dict[str, Any]]] = {}

    def _get_profile_metadata(
        self, profile: Optional[SimulationProfile]
    ) -> dict[str, Any]:
        """Parses and caches profile storage/corridor metadata by (profile.id, profile.config_hash)."""
        defaults: dict[str, Any] = {
            "target_hos": 2.0,
            "max_trays_config": 500,
            "corridor_b_lanes": None,
            "corridor_c_lanes": None,
        }
        if not profile or not profile.config_yaml:
            return defaults

        cache_key = (profile.id, profile.config_hash)
        cached = self._profile_meta_cache.get(cache_key)
        if cached is not None and cached[0] == profile.config_yaml:
            return cached[1]

        meta = dict(defaults)
        try:
            cfg_dict = yaml_safe_load_fast(profile.config_yaml) or {}
            storage_cfg = cfg_dict.get("storage", {})
            meta["target_hos"] = float(storage_cfg.get("target_hours_of_supply", 2.0))
            meta["max_trays_config"] = int(
                storage_cfg.get("picking_reserve_max_trays", 500)
            )

            stations_cfg = cfg_dict.get("stations", {})
            transport_cfg = cfg_dict.get("transport", {})

            b_paths = transport_cfg.get("corridor_b_paths")
            if b_paths is not None:
                meta["corridor_b_lanes"] = int(b_paths)
            else:
                r_robot = stations_cfg.get("repacking_robot", {}).get("count", 0)
                r_worker = stations_cfg.get("repacking_worker", {}).get("count", 0)
                if r_robot + r_worker > 0:
                    meta["corridor_b_lanes"] = r_robot + r_worker

            c_paths = transport_cfg.get("corridor_c_paths")
            if c_paths is not None:
                meta["corridor_c_lanes"] = int(c_paths)
            else:
                p_robot = stations_cfg.get("picking_robot", {}).get("count", 0)
                if p_robot > 0:
                    meta["corridor_c_lanes"] = p_robot
        except Exception:
            pass

        if len(self._profile_meta_cache) >= 128:
            self._profile_meta_cache.clear()
        self._profile_meta_cache[cache_key] = (profile.config_yaml, meta)
        return meta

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

    def _enforce_ws_budget(
        self, payload: WarehouseSnapshotPayload
    ) -> WarehouseSnapshotPayload:
        """Progressively trims snapshot lists/maps so serialized JSON stays < WS_FRAME_BUDGET_BYTES."""
        if len(payload.model_dump_json().encode("utf-8")) < WS_FRAME_BUDGET_BYTES:
            return payload

        for sample_cap in (10, 5, 0):
            if len(payload.high_bay_zone.sample_lus) > sample_cap:
                payload.high_bay_zone.sample_lus = payload.high_bay_zone.sample_lus[:sample_cap]
                payload.high_bay_zone.is_truncated = True
            if len(payload.scp_reserve_zone.sample_trays) > sample_cap:
                payload.scp_reserve_zone.sample_trays = payload.scp_reserve_zone.sample_trays[
                    :sample_cap
                ]
                payload.scp_reserve_zone.is_truncated = True
            if len(payload.shipping_buffer_zone.outbound_pallets) > sample_cap:
                payload.shipping_buffer_zone.outbound_pallets = (
                    payload.shipping_buffer_zone.outbound_pallets[:sample_cap]
                )
            if len(payload.model_dump_json().encode("utf-8")) < WS_FRAME_BUDGET_BYTES:
                return payload

        for q_cap, t_cap in ((5, 15), (0, 10), (0, 5), (0, 0)):
            for corr in payload.corridors.values():
                if len(corr.queued_lus) > q_cap:
                    corr.queued_lus = corr.queued_lus[:q_cap]
                if len(corr.in_transit_lus) > t_cap:
                    corr.in_transit_lus = corr.in_transit_lus[:t_cap]
            if len(payload.model_dump_json().encode("utf-8")) < WS_FRAME_BUDGET_BYTES:
                return payload

        for map_cap in (10, 5, 0):
            if len(payload.high_bay_zone.sku_breakdown) > map_cap:
                payload.high_bay_zone.sku_breakdown = payload.high_bay_zone.sku_breakdown[:map_cap]
                payload.high_bay_zone.is_truncated = True
            if len(payload.scp_reserve_zone.sku_tray_counts) > map_cap:
                payload.scp_reserve_zone.sku_tray_counts = _top_n_item_map(
                    payload.scp_reserve_zone.sku_tray_counts, map_cap
                )
                payload.scp_reserve_zone.is_truncated = True
            if len(payload.scp_reserve_zone.sku_case_counts) > map_cap:
                payload.scp_reserve_zone.sku_case_counts = _top_n_item_map(
                    payload.scp_reserve_zone.sku_case_counts, map_cap
                )
                payload.scp_reserve_zone.is_truncated = True
            if len(payload.extended_statistics.high_bay_pallets_by_item) > map_cap:
                payload.extended_statistics.high_bay_pallets_by_item = _top_n_item_map(
                    payload.extended_statistics.high_bay_pallets_by_item, map_cap
                )
            if len(payload.extended_statistics.scp_reserve_cases_by_item) > map_cap:
                payload.extended_statistics.scp_reserve_cases_by_item = _top_n_item_map(
                    payload.extended_statistics.scp_reserve_cases_by_item, map_cap
                )
            if len(payload.model_dump_json().encode("utf-8")) < WS_FRAME_BUDGET_BYTES:
                return payload

        return payload

    def _batch_load_queued_lu_attrs(
        self,
        uow: any,
        lu_ids: list[UUID],
    ) -> dict[UUID, tuple[str, str, int]]:
        """Batch-loads (aid_type_str, item_number, quantity_cases) for queued LoadingUnits."""
        if not lu_ids:
            return {}

        lus: dict[UUID, LoadingUnit] = {}
        for chunk in _chunked(lu_ids):
            for lu in uow.session.exec(
                select(LoadingUnit).where(LoadingUnit.id.in_(chunk))
            ).all():
                lus[lu.id] = lu

        aid_ids = list({lu.loading_aid_id for lu in lus.values() if lu.loading_aid_id})
        aid_map: dict[UUID, LoadingAidType] = {}
        for chunk in _chunked(aid_ids):
            for aid_id, aid_type in uow.session.exec(
                select(LoadingAid.id, LoadingAid.aid_type).where(LoadingAid.id.in_(chunk))
            ).all():
                aid_map[aid_id] = aid_type

        items_by_lu: dict[UUID, list[tuple[UUID, int]]] = {}
        item_ids: set[UUID] = set()
        for chunk in _chunked(list(lus.keys())):
            for lu_id, item_id, qty in uow.session.exec(
                select(
                    LoadingUnitItem.lu_id,
                    LoadingUnitItem.item_id,
                    LoadingUnitItem.case_quantity,
                ).where(LoadingUnitItem.lu_id.in_(chunk))
            ).all():
                items_by_lu.setdefault(lu_id, []).append((item_id, int(qty or 0)))
                item_ids.add(item_id)

        item_num_map: dict[UUID, str] = {}
        for chunk in _chunked(list(item_ids)):
            for it_id, it_num in uow.session.exec(
                select(Item.id, Item.item_number).where(Item.id.in_(chunk))
            ).all():
                item_num_map[it_id] = it_num

        result: dict[UUID, tuple[str, str, int]] = {}
        for lu_id, lu in lus.items():
            aid_type = aid_map.get(lu.loading_aid_id) if lu.loading_aid_id else None
            if aid_type is not None:
                aid_str = "PALLET" if aid_type == LoadingAidType.PALLET else "TRAY"
            elif "TRAY" in (lu.lu_barcode or ""):
                aid_str = "TRAY"
            else:
                aid_str = "PALLET"

            lu_items = items_by_lu.get(lu_id, [])
            if not lu_items:
                result[lu_id] = (aid_str, "NONE", 0)
            elif len(lu_items) == 1:
                it_id, qty = lu_items[0]
                result[lu_id] = (aid_str, item_num_map.get(it_id, "UNKNOWN"), qty)
            else:
                result[lu_id] = (aid_str, "MIXED", sum(qty for _, qty in lu_items))
        return result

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

        # Load cached profile storage/corridor metadata
        profile_meta = self._get_profile_metadata(profile)
        target_hos = profile_meta["target_hos"]
        max_trays_config = profile_meta["max_trays_config"]

        # Query storage areas for capacity
        sa_stmt = select(StorageArea).where(StorageArea.state_id == state_id)
        areas = {sa.area_type: sa for sa in uow.session.exec(sa_stmt).all()}
        pr_area = areas.get(StorageAreaType.PICKING_RESERVE)
        max_trays = pr_area.max_capacity_units if (pr_area and pr_area.max_capacity_units) else max_trays_config

        # Query active MovementLog rows at timestamp T
        active_logs = self.get_active_movement_logs(uow, state_id, T)

        # Single-pass categorization into zones
        high_bay_logs: list[MovementLog] = []
        reserve_logs: list[MovementLog] = []
        shipping_logs: list[MovementLog] = []
        station_logs: list[MovementLog] = []
        transit_logs: list[MovementLog] = []
        hb_area_val = StorageAreaType.HIGH_BAY_RESERVE.value
        pr_area_val = StorageAreaType.PICKING_RESERVE.value
        sb_area_val = StorageAreaType.SHIPPING_BUFFER.value
        for ml in active_logs:
            st_type = ml.state_type
            if st_type == LUStateType.IN_STORAGE:
                loc = ml.location_or_source
                if loc == hb_area_val:
                    high_bay_logs.append(ml)
                elif loc == pr_area_val:
                    reserve_logs.append(ml)
                elif loc == sb_area_val:
                    shipping_logs.append(ml)
            elif st_type == LUStateType.AT_STATION:
                station_logs.append(ml)
            elif st_type == LUStateType.IN_TRANSIT:
                transit_logs.append(ml)

        # Pre-aggregate reserve counts once across all reserve_logs
        full_sku_tray_counts: dict[str, int] = {}
        full_scp_cases_by_item: dict[str, int] = {}
        for ml in reserve_logs:
            full_sku_tray_counts[ml.item_number] = (
                full_sku_tray_counts.get(ml.item_number, 0) + 1
            )
            full_scp_cases_by_item[ml.item_number] = (
                full_scp_cases_by_item.get(ml.item_number, 0) + int(ml.quantity_cases or 0)
            )
        stocked_sku_count = len(full_sku_tray_counts)

        # -------------------------------------------------------------
        # 1. Zone 1: High Bay Zone State
        # -------------------------------------------------------------
        hb_total_pallets = len(high_bay_logs)
        hb_full_pallets = sum(1 for ml in high_bay_logs if ml.is_full_pallet)
        hb_partial_pallets = hb_total_pallets - hb_full_pallets
        hb_total_cases = sum(ml.quantity_cases for ml in high_bay_logs)

        # O(N_logs) single-pass grouping by item_id and item_number
        hb_by_item_id: dict[UUID, list[MovementLog]] = {}
        hb_by_item_num: dict[str, list[MovementLog]] = {}
        for ml in high_bay_logs:
            if ml.item_id is not None:
                hb_by_item_id.setdefault(ml.item_id, []).append(ml)
            hb_by_item_num.setdefault(ml.item_number, []).append(ml)

        def _logs_for_item(it_id: UUID, it_num: str) -> list[MovementLog]:
            by_id = hb_by_item_id.get(it_id)
            by_num = hb_by_item_num.get(it_num)
            if by_id is None:
                return by_num or []
            if by_num is None:
                return by_id
            if len(by_id) == len(by_num) and all(a is b for a, b in zip(by_id, by_num)):
                return by_id
            seen_ids: set[UUID] = set()
            merged: list[MovementLog] = []
            for ml in by_id:
                if ml.id not in seen_ids:
                    seen_ids.add(ml.id)
                    merged.append(ml)
            for ml in by_num:
                if ml.id not in seen_ids:
                    seen_ids.add(ml.id)
                    merged.append(ml)
            return merged

        # Fetch lightweight column tuples instead of hydrating full Item ORM objects
        catalog_rows = list(
            uow.session.exec(
                select(Item.id, Item.item_number, Item.name, Item.abc_class)
                .where(Item.state_id == state_id)
                .order_by(Item.item_number)
            ).all()
        )
        catalog_sku_count = len(catalog_rows)
        active_sku_count = catalog_sku_count if catalog_rows else len(hb_by_item_num)
        is_large_catalog = (
            catalog_sku_count > PER_ITEM_FULL_MAP_MAX_SKUS
            or len(hb_by_item_num) > PER_ITEM_FULL_MAP_MAX_SKUS
            or stocked_sku_count > PER_ITEM_FULL_MAP_MAX_SKUS
        )

        sku_breakdown: List[SKUBreakdownItem] = []
        full_hb_pallets_by_item: dict[str, int] = {}
        if catalog_rows:
            if not is_large_catalog:
                for it_id, it_num, it_name, it_abc in catalog_rows:
                    sk_logs = _logs_for_item(it_id, it_num)
                    p_cnt = len(sk_logs)
                    f_cnt = sum(1 for ml in sk_logs if ml.is_full_pallet)
                    t_cases = sum(ml.quantity_cases for ml in sk_logs)
                    full_hb_pallets_by_item[it_num] = p_cnt
                    sku_breakdown.append(
                        SKUBreakdownItem(
                            item_id=it_id,
                            item_number=it_num,
                            item_name=it_name,
                            abc_class=it_abc,
                            pallet_count=p_cnt,
                            full_pallet_count=f_cnt,
                            partial_pallet_count=p_cnt - f_cnt,
                            total_cases=t_cases,
                        )
                    )
                hb_is_truncated = False
            else:
                ranked_entries: list[tuple[int, int, str, UUID, str, str, int, int]] = []
                zero_entries: list[tuple[UUID, str, str, str]] = []
                for it_id, it_num, it_name, it_abc in catalog_rows:
                    sk_logs = _logs_for_item(it_id, it_num)
                    if sk_logs:
                        p_cnt = len(sk_logs)
                        f_cnt = sum(1 for ml in sk_logs if ml.is_full_pallet)
                        t_cases = sum(ml.quantity_cases for ml in sk_logs)
                        full_hb_pallets_by_item[it_num] = p_cnt
                        ranked_entries.append(
                            (-p_cnt, -t_cases, it_num, it_id, it_name, it_abc, p_cnt, f_cnt)
                        )
                    elif len(zero_entries) < WS_ITEM_MAP_TOP_N:
                        zero_entries.append((it_id, it_num, it_name, it_abc))

                ranked_entries.sort(key=lambda row: (row[0], row[1], row[2]))
                for neg_p, neg_c, it_num, it_id, it_name, it_abc, p_cnt, f_cnt in ranked_entries[
                    :WS_ITEM_MAP_TOP_N
                ]:
                    sku_breakdown.append(
                        SKUBreakdownItem(
                            item_id=it_id,
                            item_number=it_num,
                            item_name=it_name,
                            abc_class=it_abc,
                            pallet_count=p_cnt,
                            full_pallet_count=f_cnt,
                            partial_pallet_count=p_cnt - f_cnt,
                            total_cases=-neg_c,
                        )
                    )
                if len(sku_breakdown) < WS_ITEM_MAP_TOP_N:
                    for it_id, it_num, it_name, it_abc in zero_entries[
                        : WS_ITEM_MAP_TOP_N - len(sku_breakdown)
                    ]:
                        sku_breakdown.append(
                            SKUBreakdownItem(
                                item_id=it_id,
                                item_number=it_num,
                                item_name=it_name,
                                abc_class=it_abc,
                                pallet_count=0,
                                full_pallet_count=0,
                                partial_pallet_count=0,
                                total_cases=0,
                            )
                        )
                hb_is_truncated = active_sku_count > len(sku_breakdown)
        else:
            if not is_large_catalog:
                for item_num, sk_logs in sorted(hb_by_item_num.items()):
                    first = sk_logs[0]
                    p_cnt = len(sk_logs)
                    f_cnt = sum(1 for ml in sk_logs if ml.is_full_pallet)
                    full_hb_pallets_by_item[item_num] = p_cnt
                    sku_breakdown.append(
                        SKUBreakdownItem(
                            item_id=first.item_id or first.lu_id,
                            item_number=item_num,
                            item_name=item_num,
                            abc_class="A",
                            pallet_count=p_cnt,
                            full_pallet_count=f_cnt,
                            partial_pallet_count=p_cnt - f_cnt,
                            total_cases=sum(ml.quantity_cases for ml in sk_logs),
                        )
                    )
                hb_is_truncated = False
            else:
                ranked_no_cat: list[tuple[int, int, str, list[MovementLog]]] = []
                for item_num, sk_logs in hb_by_item_num.items():
                    p_cnt = len(sk_logs)
                    t_cases = sum(ml.quantity_cases for ml in sk_logs)
                    full_hb_pallets_by_item[item_num] = p_cnt
                    ranked_no_cat.append((-p_cnt, -t_cases, item_num, sk_logs))
                ranked_no_cat.sort(key=lambda row: (row[0], row[1], row[2]))
                for neg_p, neg_c, item_num, sk_logs in ranked_no_cat[:WS_ITEM_MAP_TOP_N]:
                    first = sk_logs[0]
                    p_cnt = -neg_p
                    f_cnt = sum(1 for ml in sk_logs if ml.is_full_pallet)
                    sku_breakdown.append(
                        SKUBreakdownItem(
                            item_id=first.item_id or first.lu_id,
                            item_number=item_num,
                            item_name=item_num,
                            abc_class="A",
                            pallet_count=p_cnt,
                            full_pallet_count=f_cnt,
                            partial_pallet_count=p_cnt - f_cnt,
                            total_cases=-neg_c,
                        )
                    )
                hb_is_truncated = active_sku_count > len(sku_breakdown)

        sample_lu_cap = WS_SAMPLE_LU_LIMIT if is_large_catalog else 100
        # Sample LUs: sorted by partial status first (omitted in high-speed mode to keep WS frames < 64 KB)
        if high_speed_aggregation:
            hb_sample_lus = []
        else:
            sorted_hb_logs = sorted(high_bay_logs, key=lambda ml: (ml.is_full_pallet, ml.lu_barcode))[
                :sample_lu_cap
            ]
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
            active_sku_count=active_sku_count,
            is_truncated=hb_is_truncated,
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

        # Active PIO demand check (indexed LIMIT 1 existence check)
        has_active_pio_demand = (
            uow.session.exec(
                select(PickingOrder.id)
                .where(
                    PickingOrder.state_id == state_id,
                    PickingOrder.status != OrderStatus.COMPLETED,
                )
                .limit(1)
            ).first()
            is not None
        )

        # Health Level Derivation
        if utilization_pct >= 95.0 or (hours_of_supply < 0.25 * target_hos and has_active_pio_demand):
            health_level = "CRIMSON"
        elif (80.0 <= utilization_pct < 95.0) or (0.25 * target_hos <= hours_of_supply < 0.60 * target_hos):
            health_level = "AMBER"
        else:
            health_level = "EMERALD"

        if high_speed_aggregation:
            sample_trays = []
        else:
            sorted_res_logs = sorted(reserve_logs, key=lambda ml: ml.lu_barcode)[:sample_lu_cap]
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
            if is_large_catalog:
                ext_hb_pallets_total = hb_total_pallets
                ext_hb_pallets_by_item = _top_n_item_map(
                    full_hb_pallets_by_item, WS_ITEM_MAP_TOP_N
                )
                ext_scp_cases_total = sum(full_scp_cases_by_item.values())
                ext_scp_cases_by_item = _top_n_item_map(
                    full_scp_cases_by_item, WS_ITEM_MAP_TOP_N
                )
            else:
                ext_hb_pallets_by_item = {row[1]: 0 for row in catalog_rows}
                for sb in sku_breakdown:
                    ext_hb_pallets_by_item[sb.item_number] = sb.pallet_count
                ext_hb_pallets_total = sum(ext_hb_pallets_by_item.values())

                ext_scp_cases_by_item = {row[1]: 0 for row in catalog_rows}
                for item_num, case_sum in full_scp_cases_by_item.items():
                    ext_scp_cases_by_item[item_num] = case_sum
                ext_scp_cases_total = sum(ext_scp_cases_by_item.values())
            ext_active_repacking = None
            ext_active_tpos = len(transit_logs)
            ext_active_picking = None

        if is_large_catalog:
            sku_tray_counts = _top_n_item_map(full_sku_tray_counts, WS_ITEM_MAP_TOP_N)
            ext_hb_pallets_by_item = _top_n_item_map(
                ext_hb_pallets_by_item, WS_ITEM_MAP_TOP_N
            )
            ext_scp_cases_by_item = _top_n_item_map(
                ext_scp_cases_by_item, WS_ITEM_MAP_TOP_N
            )
            scp_is_truncated = True
        else:
            sku_tray_counts = full_sku_tray_counts
            scp_is_truncated = False

        scp_reserve_zone = SCPReserveZoneState(
            current_trays=current_trays,
            inbound_reserved_trays=inbound_reserved,
            max_trays=max_trays,
            utilization_pct=utilization_pct,
            hours_of_supply=hours_of_supply,
            target_hours_of_supply=target_hos,
            health_level=health_level,
            stocked_sku_count=stocked_sku_count,
            is_truncated=scp_is_truncated,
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

        # On-time % (lightweight column tuple query)
        completed_pios_stmt = select(
            PickingOrder.actual_finish_time,
            PickingOrder.latest_finish_time,
        ).where(
            PickingOrder.state_id == state_id,
            PickingOrder.actual_finish_time.is_not(None),
            PickingOrder.actual_finish_time <= T,
        )
        completed_pio_times = list(uow.session.exec(completed_pios_stmt).all())
        if completed_pio_times:
            on_time_count = sum(
                1
                for actual_ft, latest_ft in completed_pio_times
                if actual_ft <= latest_ft
            )
            on_time_pct = round(100.0 * on_time_count / len(completed_pio_times), 2)
        else:
            on_time_pct = 100.0

        if is_large_catalog and high_speed_aggregation:
            outbound_pallets = []
        else:
            sorted_ship_logs = sorted(shipping_logs, key=lambda ml: ml.lu_barcode)[
                :sample_lu_cap
            ]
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
        sta_stmt = (
            select(RepackingStation)
            .where(RepackingStation.state_id == state_id)
            .order_by(RepackingStation.station_code)
        )
        stations = list(uow.session.exec(sta_stmt).all())

        station_log_by_code: dict[str, MovementLog] = {}
        for ml in station_logs:
            station_log_by_code.setdefault(ml.location_or_source, ml)

        inbound_log_by_target: dict[str, MovementLog] = {}
        for ml in transit_logs:
            if ml.target_location:
                inbound_log_by_target.setdefault(ml.target_location, ml)

        # Query only active or station-referenced RPOs/PIOs instead of scanning all historical orders
        repack_active_order_ids = [
            st.active_order_id
            for st in stations
            if st.station_type == StationType.REPACKING and st.active_order_id is not None
        ]
        pick_active_order_ids = [
            st.active_order_id
            for st in stations
            if st.station_type == StationType.PICKING and st.active_order_id is not None
        ]
        repack_station_ids = [
            st.id for st in stations if st.station_type == StationType.REPACKING
        ]
        pick_station_ids = [
            st.id for st in stations if st.station_type == StationType.PICKING
        ]

        rpo_by_id: dict[UUID, RepackingOrder] = {}
        rpo_by_station: dict[UUID, RepackingOrder] = {}
        if repack_station_ids:
            rpo_cond = (
                RepackingOrder.target_station_id.in_(repack_station_ids)
                & RepackingOrder.status.in_(
                    [
                        OrderStatus.WAITING_FOR_TRANSPORT,
                        OrderStatus.IN_PROGRESS,
                        OrderStatus.BLOCKED,
                    ]
                )
            )
            if repack_active_order_ids:
                rpo_cond = rpo_cond | RepackingOrder.id.in_(repack_active_order_ids)
            for r in uow.session.exec(
                select(RepackingOrder).where(
                    RepackingOrder.state_id == state_id,
                    rpo_cond,
                )
            ).all():
                rpo_by_id[r.id] = r
                if r.target_station_id is not None:
                    rpo_by_station.setdefault(r.target_station_id, r)

        pio_by_id: dict[UUID, PickingOrder] = {}
        pio_by_station: dict[UUID, PickingOrder] = {}
        if pick_station_ids:
            pio_cond = (
                PickingOrder.target_station_id.in_(pick_station_ids)
                & PickingOrder.status.in_(
                    [
                        OrderStatus.WAITING_FOR_TRANSPORT,
                        OrderStatus.IN_PROGRESS,
                    ]
                )
            )
            if pick_active_order_ids:
                pio_cond = pio_cond | PickingOrder.id.in_(pick_active_order_ids)
            for p in uow.session.exec(
                select(PickingOrder).where(
                    PickingOrder.state_id == state_id,
                    pio_cond,
                )
            ).all():
                pio_by_id[p.id] = p
                if p.target_station_id is not None:
                    pio_by_station.setdefault(p.target_station_id, p)

        station_pios: dict[UUID, PickingOrder] = {}
        station_rpos: dict[UUID, RepackingOrder] = {}
        matched_pio_ids: set[UUID] = set()
        for st in stations:
            if st.station_type == StationType.REPACKING:
                rpo = rpo_by_id.get(st.active_order_id) if st.active_order_id else None
                if rpo is None:
                    rpo = rpo_by_station.get(st.id)
                if rpo is not None:
                    station_rpos[st.id] = rpo
            else:
                pio = pio_by_id.get(st.active_order_id) if st.active_order_id else None
                if pio is None:
                    pio = pio_by_station.get(st.id)
                if pio is not None:
                    station_pios[st.id] = pio
                    matched_pio_ids.add(pio.id)

        pio_lines_by_pio_id: dict[UUID, list[tuple[int, int]]] = {}
        if matched_pio_ids:
            for line_pio_id, cases_picked, cases_required in uow.session.exec(
                select(
                    PickingOrderLine.pio_id,
                    PickingOrderLine.cases_picked,
                    PickingOrderLine.cases_required,
                ).where(PickingOrderLine.pio_id.in_(list(matched_pio_ids)))
            ).all():
                pio_lines_by_pio_id.setdefault(line_pio_id, []).append(
                    (int(cases_picked or 0), int(cases_required or 0))
                )

        repacking_stations: List[StationCardState] = []
        picking_stations: List[StationCardState] = []

        for st in stations:
            lu_at_station = station_log_by_code.get(st.station_code)
            inbound_lu = inbound_log_by_target.get(st.station_code)
            rpo = station_rpos.get(st.id)
            pio = station_pios.get(st.id)

            # 5 Visual Status Rules
            is_blocked = False
            if st.station_type == StationType.REPACKING and rpo:
                if rpo.status == OrderStatus.BLOCKED:
                    is_blocked = True
                elif (current_trays + inbound_reserved >= max_trays) and (
                    lu_at_station is not None or st.is_busy
                ):
                    is_blocked = True

            is_waiting = False
            if not is_blocked:
                if inbound_lu is not None and lu_at_station is None:
                    is_waiting = True
                elif rpo and rpo.status == OrderStatus.WAITING_FOR_TRANSPORT and lu_at_station is None:
                    is_waiting = True
                elif pio and pio.status == OrderStatus.WAITING_FOR_TRANSPORT and lu_at_station is None:
                    is_waiting = True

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
                lines = pio_lines_by_pio_id.get(pio.id, [])
                progress_completed = sum(cp for cp, _ in lines)
                progress_total = max(1, sum(cr for _, cr in lines))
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

        corridor_b_lanes = profile_meta["corridor_b_lanes"]
        corridor_c_lanes = profile_meta["corridor_c_lanes"]
        if corridor_b_lanes is None:
            repack_count = sum(1 for s in stations if s.station_type == StationType.REPACKING)
            corridor_b_lanes = repack_count if repack_count > 0 else None
        if corridor_c_lanes is None:
            picking_count = sum(1 for s in stations if s.station_type == StationType.PICKING)
            corridor_c_lanes = picking_count if picking_count > 0 else None

        # Single GROUP BY corridor_id query for trailing 60s flow rates
        t_flow_start = max(0.0, T - 60.0)
        flow_stmt = (
            select(MovementLog.corridor_id, func.count(MovementLog.id))
            .where(
                MovementLog.state_id == state_id,
                MovementLog.corridor_id.is_not(None),
                MovementLog.enter_sim_time <= T,
            )
            .where(
                (MovementLog.exit_sim_time.is_(None))
                | (MovementLog.exit_sim_time >= t_flow_start)
            )
            .group_by(MovementLog.corridor_id)
        )
        flow_by_corridor: Dict[CorridorId, float] = {}
        for f_cid, f_cnt in uow.session.exec(flow_stmt).all():
            if f_cid is not None:
                cid_enum = f_cid if isinstance(f_cid, CorridorId) else CorridorId(f_cid)
                flow_by_corridor[cid_enum] = float(f_cnt or 0)

        # Fetch only queued TPOs + TPOs referenced by active transit_logs
        is_live_queue = mode == "LIVE" or T >= state.sim_time
        if is_live_queue:
            queued_tpo_stmt = select(TransportOrder).where(
                TransportOrder.state_id == state_id,
                TransportOrder.status == OrderStatus.WAITING_FOR_TRANSPORT,
            )
        else:
            queued_tpo_stmt = (
                select(TransportOrder)
                .where(
                    TransportOrder.state_id == state_id,
                    TransportOrder.status != OrderStatus.CANCELLED,
                    TransportOrder.release_time <= T,
                )
                .where(
                    (TransportOrder.start_time.is_(None))
                    | (TransportOrder.start_time > T)
                )
            )
        queued_tpos = list(uow.session.exec(queued_tpo_stmt).all())
        tpo_map: dict[UUID, TransportOrder] = {t.id: t for t in queued_tpos}

        missing_transit_tpo_ids = [
            ml.order_id
            for ml in transit_logs
            if ml.order_id is not None and ml.order_id not in tpo_map
        ]
        if missing_transit_tpo_ids:
            unique_missing = list(dict.fromkeys(missing_transit_tpo_ids))
            for chunk in _chunked(unique_missing):
                for tpo in uow.session.exec(
                    select(TransportOrder).where(TransportOrder.id.in_(chunk))
                ).all():
                    tpo_map[tpo.id] = tpo

        queued_by_corridor: Dict[CorridorId, List[TransportOrder]] = {
            cid_item: [] for cid_item, _, _, _, _ in corridor_definitions
        }
        for tpo in queued_tpos:
            try:
                tpo_cid = self.resolve_corridor_id(tpo.source_zone, tpo.target_zone)
            except Exception:
                continue
            if tpo_cid in queued_by_corridor:
                queued_by_corridor[tpo_cid].append(tpo)

        transit_by_corridor: Dict[CorridorId, List[MovementLog]] = {
            cid_item: [] for cid_item, _, _, _, _ in corridor_definitions
        }
        for ml in transit_logs:
            if ml.corridor_id in transit_by_corridor:
                transit_by_corridor[ml.corridor_id].append(ml)

        if high_speed_aggregation:
            in_transit_cap: Optional[int] = WS_IN_TRANSIT_LU_LIMIT if is_large_catalog else 50
            queued_cap = 0
        elif is_large_catalog:
            in_transit_cap = WS_IN_TRANSIT_LU_LIMIT
            queued_cap = WS_QUEUED_LU_LIMIT
        else:
            in_transit_cap = None
            queued_cap = 20

        # Collect only needed PIO/RPO/LU IDs across displayed corridor entries
        selected_transit_by_cid: Dict[CorridorId, List[MovementLog]] = {}
        selected_queued_by_cid: Dict[CorridorId, List[TransportOrder]] = {}
        needed_pio_ids: set[UUID] = set()
        needed_rpo_ids: set[UUID] = set()
        needed_queued_lu_ids: list[UUID] = []

        for cid, _, _, _, _ in corridor_definitions:
            c_logs = transit_by_corridor.get(cid, [])
            sel_logs = c_logs[:in_transit_cap] if in_transit_cap is not None else c_logs
            selected_transit_by_cid[cid] = sel_logs
            for ml in sel_logs:
                tpo = tpo_map.get(ml.order_id) if ml.order_id else None
                if tpo:
                    if tpo.related_pio_id:
                        needed_pio_ids.add(tpo.related_pio_id)
                    if tpo.related_rpo_id:
                        needed_rpo_ids.add(tpo.related_rpo_id)

            matching_queued = queued_by_corridor.get(cid, [])
            matching_queued.sort(
                key=lambda t: (
                    t.release_time if t.release_time is not None else 0.0,
                    t.priority if t.priority is not None else 0,
                    t.tpo_number or "",
                )
            )
            sel_queued = matching_queued[:queued_cap] if queued_cap > 0 else []
            selected_queued_by_cid[cid] = sel_queued
            for q_tpo in sel_queued:
                if q_tpo.related_pio_id:
                    needed_pio_ids.add(q_tpo.related_pio_id)
                if q_tpo.related_rpo_id:
                    needed_rpo_ids.add(q_tpo.related_rpo_id)
                if q_tpo.lu_id:
                    needed_queued_lu_ids.append(q_tpo.lu_id)

        pio_map: dict[UUID, str] = {}
        for chunk in _chunked(list(needed_pio_ids)):
            for p_id, p_num in uow.session.exec(
                select(PickingOrder.id, PickingOrder.pio_number).where(
                    PickingOrder.id.in_(chunk)
                )
            ).all():
                pio_map[p_id] = p_num

        rpo_map: dict[UUID, str] = {}
        for chunk in _chunked(list(needed_rpo_ids)):
            for r_id, r_num in uow.session.exec(
                select(RepackingOrder.id, RepackingOrder.rpo_number).where(
                    RepackingOrder.id.in_(chunk)
                )
            ).all():
                rpo_map[r_id] = r_num

        queued_lu_attrs = self._batch_load_queued_lu_attrs(
            uow, list(dict.fromkeys(needed_queued_lu_ids))
        )

        corridors_map: Dict[CorridorId, CorridorTelemetry] = {}
        for cid, src_z, tgt_z, direction, aid_t in corridor_definitions:
            active_count = len(transit_by_corridor.get(cid, []))
            flow_count = flow_by_corridor.get(cid, 0.0)

            in_transit_list: List[InTransitLU] = []
            for ml in selected_transit_by_cid[cid]:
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
                    related_order_no = pio_map.get(tpo.related_pio_id) or rpo_map.get(
                        tpo.related_rpo_id
                    )

                in_transit_list.append(
                    InTransitLU(
                        lu_id=ml.lu_id,
                        lu_barcode=ml.lu_barcode,
                        tpo_id=ml.order_id or ml.id,
                        tpo_number=ml.order_number or f"TPO-{str(ml.id)[:8]}",
                        related_order_number=related_order_no,
                        loading_aid_type="PALLET"
                        if ml.loading_aid_type == LoadingAidType.PALLET
                        else "TRAY",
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

            if cid == CorridorId.CORRIDOR_B:
                c_lane_count = corridor_b_lanes
            elif cid == CorridorId.CORRIDOR_C:
                c_lane_count = corridor_c_lanes
            else:
                c_lane_count = None

            q_count = len(queued_by_corridor.get(cid, []))
            q_lus: List[QueuedLU] = []
            for q_tpo in selected_queued_by_cid[cid]:
                attrs_tuple = (
                    queued_lu_attrs.get(q_tpo.lu_id) if q_tpo.lu_id else None
                )
                if attrs_tuple is not None:
                    q_aid_type, q_item_num, q_qty_cases = attrs_tuple
                else:
                    q_aid_type = "PALLET" if aid_t == "PALLET" else "TRAY"
                    q_item_num = "UNKNOWN"
                    q_qty_cases = 0

                q_rel_order = pio_map.get(q_tpo.related_pio_id) or rpo_map.get(
                    q_tpo.related_rpo_id
                )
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

        payload = WarehouseSnapshotPayload(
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
        return self._enforce_ws_budget(payload)

    # -------------------------------------------------------------
    # Timeline & Historical Per-SKU Queries
    # -------------------------------------------------------------

    def get_per_item_history(
        self,
        uow: any,
        state_id: UUID,
        sample_times: list[float],
        skus: Optional[list[str]] = None,
        top_n: Optional[int] = None,
        *,
        sampled_samples: Optional[list[TelemetrySample]] = None,
        catalog_sku_count: Optional[int] = None,
    ) -> tuple[list[dict[str, int]], list[dict[str, int]]]:
        """Reconstructs per-item High Bay pallet and SCP Reserve case histories for `sample_times`."""
        if not sample_times:
            return [], []

        if skus is not None:
            cleaned_skus = list(dict.fromkeys(s.strip() for s in skus if s and s.strip()))
            if not cleaned_skus:
                return [{} for _ in sample_times], [{} for _ in sample_times]

            sorted_times = sorted(set(float(t) for t in sample_times))
            min_t = sorted_times[0]
            max_t = sorted_times[-1]

            # Query MovementLog intervals intersecting [min_t, max_t] for requested SKUs
            logs_by_lu: dict[UUID, list[tuple[str, LUStateType, str, int, float, Optional[float]]]] = {}
            for chunk in _chunked(cleaned_skus):
                rows = uow.session.exec(
                    select(
                        MovementLog.lu_id,
                        MovementLog.item_number,
                        MovementLog.state_type,
                        MovementLog.location_or_source,
                        MovementLog.quantity_cases,
                        MovementLog.enter_sim_time,
                        MovementLog.exit_sim_time,
                    )
                    .where(
                        MovementLog.state_id == state_id,
                        MovementLog.item_number.in_(chunk),
                        MovementLog.enter_sim_time <= max_t,
                    )
                    .where(
                        (MovementLog.exit_sim_time.is_(None))
                        | (MovementLog.exit_sim_time >= min_t)
                    )
                ).all()
                for lu_id, item_num, st_type, loc, qty_cases, enter_t, exit_t in rows:
                    logs_by_lu.setdefault(lu_id, []).append(
                        (
                            str(item_num),
                            st_type,
                            str(loc),
                            int(qty_cases or 0),
                            float(enter_t),
                            float(exit_t) if exit_t is not None else None,
                        )
                    )

            hb_by_idx: list[dict[str, int]] = [
                {sku: 0 for sku in cleaned_skus} for _ in sorted_times
            ]
            scp_by_idx: list[dict[str, int]] = [
                {sku: 0 for sku in cleaned_skus} for _ in sorted_times
            ]
            hb_loc = StorageAreaType.HIGH_BAY_RESERVE.value
            pr_loc = StorageAreaType.PICKING_RESERVE.value
            n_times = len(sorted_times)

            for lu_logs in logs_by_lu.values():
                if len(lu_logs) == 1:
                    item_num, st_type, loc, qty_cases, enter_t, exit_t = lu_logs[0]
                    if st_type != LUStateType.IN_STORAGE:
                        continue
                    lo = bisect_left(sorted_times, enter_t)
                    hi = n_times if exit_t is None else bisect_right(sorted_times, exit_t)
                    if loc == hb_loc:
                        for idx in range(lo, hi):
                            hb_by_idx[idx][item_num] = hb_by_idx[idx].get(item_num, 0) + 1
                    elif loc == pr_loc:
                        for idx in range(lo, hi):
                            scp_by_idx[idx][item_num] = scp_by_idx[idx].get(item_num, 0) + qty_cases
                else:
                    min_enter = min(row[4] for row in lu_logs)
                    has_open = any(row[5] is None for row in lu_logs)
                    max_exit = None if has_open else max(row[5] for row in lu_logs if row[5] is not None)
                    lo = bisect_left(sorted_times, min_enter)
                    hi = n_times if max_exit is None else bisect_right(sorted_times, max_exit)
                    for idx in range(lo, hi):
                        t = sorted_times[idx]
                        chosen: Optional[tuple[str, LUStateType, str, int, float, Optional[float]]] = None
                        for row in lu_logs:
                            _, _, _, _, enter_t, exit_t = row
                            if enter_t > t or (exit_t is not None and exit_t < t):
                                continue
                            if chosen is None:
                                chosen = row
                            else:
                                ch_enter = chosen[4]
                                ch_exit = chosen[5]
                                if enter_t > ch_enter:
                                    chosen = row
                                elif enter_t == ch_enter and ch_exit == t and exit_t != t:
                                    chosen = row
                        if chosen is not None and chosen[1] == LUStateType.IN_STORAGE:
                            c_item, _, c_loc, c_qty, _, _ = chosen
                            if c_loc == hb_loc:
                                hb_by_idx[idx][c_item] = hb_by_idx[idx].get(c_item, 0) + 1
                            elif c_loc == pr_loc:
                                scp_by_idx[idx][c_item] = scp_by_idx[idx].get(c_item, 0) + c_qty

            time_to_idx = {t: i for i, t in enumerate(sorted_times)}
            hb_result = [hb_by_idx[time_to_idx[float(t)]] for t in sample_times]
            scp_result = [scp_by_idx[time_to_idx[float(t)]] for t in sample_times]

            if top_n is not None and top_n < len(cleaned_skus):
                hb_peaks = {
                    sku: max((m.get(sku, 0) for m in hb_result), default=0)
                    for sku in cleaned_skus
                }
                scp_peaks = {
                    sku: max((m.get(sku, 0) for m in scp_result), default=0)
                    for sku in cleaned_skus
                }
                top_hb_keys = set(
                    k for k, _ in sorted(hb_peaks.items(), key=lambda kv: (-kv[1], kv[0]))[:top_n]
                )
                top_scp_keys = set(
                    k for k, _ in sorted(scp_peaks.items(), key=lambda kv: (-kv[1], kv[0]))[:top_n]
                )
                hb_result = [{k: v for k, v in m.items() if k in top_hb_keys} for m in hb_result]
                scp_result = [{k: v for k, v in m.items() if k in top_scp_keys} for m in scp_result]

            return hb_result, scp_result

        # skus is None: derive from TelemetrySample rows and cap by peak across series
        if sampled_samples is None:
            unique_times = list(dict.fromkeys(float(t) for t in sample_times))
            by_time: dict[float, TelemetrySample] = {}
            for chunk in _chunked(unique_times):
                for ts in uow.session.exec(
                    select(TelemetrySample).where(
                        TelemetrySample.state_id == state_id,
                        TelemetrySample.sim_time.in_(chunk),
                    )
                ).all():
                    by_time[float(ts.sim_time)] = ts
            matched = [by_time.get(float(t)) for t in sample_times]
        else:
            matched = list(sampled_samples)

        hb_maps = [s.high_bay_pallets_by_item if s is not None else {} for s in matched]
        scp_maps = [s.scp_reserve_cases_by_item if s is not None else {} for s in matched]

        if catalog_sku_count is None:
            catalog_sku_count = int(
                uow.session.scalar(
                    select(func.count(Item.id)).where(Item.state_id == state_id)
                )
                or 0
            )

        effective_top_n: Optional[int] = top_n
        if effective_top_n is None and catalog_sku_count > PER_ITEM_FULL_MAP_MAX_SKUS:
            effective_top_n = WS_ITEM_MAP_TOP_N

        if effective_top_n is not None:
            hb_peaks: dict[str, int] = {}
            for m in hb_maps:
                for k, v in m.items():
                    if v > hb_peaks.get(k, 0):
                        hb_peaks[k] = v
            top_hb_keys = set(
                k
                for k, _ in sorted(hb_peaks.items(), key=lambda kv: (-kv[1], kv[0]))[
                    :effective_top_n
                ]
            )
            hb_maps = [{k: v for k, v in m.items() if k in top_hb_keys} for m in hb_maps]

            scp_peaks: dict[str, int] = {}
            for m in scp_maps:
                for k, v in m.items():
                    if v > scp_peaks.get(k, 0):
                        scp_peaks[k] = v
            top_scp_keys = set(
                k
                for k, _ in sorted(scp_peaks.items(), key=lambda kv: (-kv[1], kv[0]))[
                    :effective_top_n
                ]
            )
            scp_maps = [{k: v for k, v in m.items() if k in top_scp_keys} for m in scp_maps]

        return hb_maps, scp_maps

    def get_timeline_response(
        self,
        uow: any,
        state_id: UUID,
        max_points: int = 500,
        include_per_item: Optional[bool] = None,
        skus: Optional[list[str]] = None,
        top_n: Optional[int] = None,
    ) -> TimelineResponse:
        """Returns timeline time-series sparkline data and discrete event markers."""
        state = uow.states.get_by_id(state_id)
        if not state:
            raise ValueError(f"SimulationState '{state_id}' not found")

        catalog_sku_count = int(
            uow.session.scalar(
                select(func.count(Item.id)).where(Item.state_id == state_id)
            )
            or 0
        )
        effective_include_per_item = (
            include_per_item
            if include_per_item is not None
            else (catalog_sku_count <= PER_ITEM_FULL_MAP_MAX_SKUS)
        )

        samples = uow.replay.get_telemetry_samples(state_id)

        profile = uow.profiles.get_by_id(state.profile_id)
        profile_meta = self._get_profile_metadata(profile)
        target_hos = profile_meta["target_hos"]
        max_trays_config = profile_meta["max_trays_config"]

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

            sample_times = [s.sim_time for s in sampled_raw]
            if include_per_item is False:
                hb_series_maps = [{} for _ in sampled_raw]
                scp_series_maps = [{} for _ in sampled_raw]
            elif skus is not None:
                hb_series_maps, scp_series_maps = self.get_per_item_history(
                    uow,
                    state_id,
                    sample_times,
                    skus=skus,
                    top_n=top_n,
                )
            elif not effective_include_per_item:
                hb_series_maps = [{} for _ in sampled_raw]
                scp_series_maps = [{} for _ in sampled_raw]
            elif catalog_sku_count <= PER_ITEM_FULL_MAP_MAX_SKUS and top_n is None:
                hb_series_maps = [s.high_bay_pallets_by_item for s in sampled_raw]
                scp_series_maps = [s.scp_reserve_cases_by_item for s in sampled_raw]
            else:
                hb_series_maps, scp_series_maps = self.get_per_item_history(
                    uow,
                    state_id,
                    sample_times,
                    skus=None,
                    top_n=top_n,
                    sampled_samples=sampled_raw,
                    catalog_sku_count=catalog_sku_count,
                )

            series = [
                TimelinePoint(
                    sim_time=s.sim_time,
                    scp_reserve_trays=s.scp_reserve_trays,
                    scp_reserve_utilization_pct=s.scp_reserve_utilization_pct,
                    hours_of_supply=s.hours_of_supply,
                    high_bay_pallets_total=s.high_bay_pallets_total,
                    high_bay_pallets_by_item=hb_map,
                    scp_reserve_cases_total=s.scp_reserve_cases_total,
                    scp_reserve_cases_by_item=scp_map,
                    active_repacking_stations=s.active_repacking_stations,
                    active_tpos=s.active_tpos,
                    active_picking_stations=s.active_picking_stations,
                )
                for s, hb_map, scp_map in zip(sampled_raw, hb_series_maps, scp_series_maps)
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
