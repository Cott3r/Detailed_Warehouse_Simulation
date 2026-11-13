"""Historical replay recorder, interval logging, and snapshot reconstruction DTOs."""

from __future__ import annotations

from typing import Dict, List, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field

from warehouse_sim.src.models import (
    CorridorId,
    LoadingAidType,
    SimulationRunStatus,
    StationVisualStatus,
)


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
    sku_tray_counts: Dict[str, int]
    sample_trays: List[StationaryLUSummary]


class ShippingBufferZoneState(BaseModel):
    """Zone 5: Shipping Buffer outbound pallets and service level."""

    zone_id: Literal["ZONE_5_SHIPPING_BUFFER"] = "ZONE_5_SHIPPING_BUFFER"
    completed_pallets_count: int
    total_cases_shipped: int
    on_time_pct: float
    outbound_pallets: List[StationaryLUSummary]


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


class TimelinePoint(BaseModel):
    """Point in time for reserve tray utilization and hours of supply series."""

    sim_time: float
    scp_reserve_trays: int
    scp_reserve_utilization_pct: float
    hours_of_supply: float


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
