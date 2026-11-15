"""Pydantic wire models and DTO re-exports for the FastAPI Digital Twin backend."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field

from warehouse_sim.src.models import OrderStatus, SimulationRunStatus, StationVisualStatus
from warehouse_sim.src.services.sim_service import (
    CheckpointSummaryDTO,
    StateSummaryDTO,
    WarehouseMetricsSnapshot,
)
from warehouse_sim.src.simulation.recorder import (
    CorridorTelemetry,
    HighBayZoneState,
    InTransitLU,
    QueuedLU,
    SCPReserveZoneState,
    SKUBreakdownItem,
    ShippingBufferZoneState,
    StationCardState,
    StationaryLUSummary,
    TimelineEventMarker,
    TimelinePoint,
    TimelineResponse,
    WarehouseSnapshotPayload,
)

# =============================================================================
# REST API Request & Response Schemas
# =============================================================================


class LoadProfileRequest(BaseModel):
    """Payload to load or create a simulation state for a warehouse profile."""

    profile_name: str
    yaml_path: Optional[str] = None
    state_id: Optional[UUID] = None
    new_state_name: Optional[str] = None


class SimulationControlRequest(BaseModel):
    """Payload for lifecycle, speed, stepping, saving, or rewind actions."""

    action: Literal[
        "start",
        "pause",
        "resume",
        "step",
        "save_state",
        "set_speed",
        "rewind",
        "restart",
    ]
    speed: Optional[float] = None
    step_seconds: Optional[float] = None
    checkpoint_name: Optional[str] = None
    target_sim_time: Optional[float] = None


class GenerateOrdersRequest(BaseModel):
    """Payload to dynamically generate a batch of Picking Orders (PIOs)."""

    count: int = Field(default=5, ge=1)
    avg_items_needed: Optional[float] = Field(default=None, gt=0.0)
    simultaneous_items_picked: Optional[int] = Field(default=None, ge=1)
    avg_cases_per_item: Optional[float] = Field(default=None, gt=0.0)


class GenerateOrdersResponse(BaseModel):
    """Response returned upon successful batch generation of PIOs."""

    generated_count: int
    pio_numbers: list[str]
    snapshot: WarehouseSnapshotPayload


class SavedStateItem(BaseModel):
    """Summary of a saved simulation state including its checkpoints."""

    state_id: UUID
    state_name: str
    sim_time: float
    status: SimulationRunStatus
    created_at: datetime
    updated_at: datetime
    checkpoints: list[CheckpointSummaryDTO] = Field(default_factory=list)


class ProfileWithStatesDTO(BaseModel):
    """Profile metadata alongside all persisted simulation states."""

    profile_name: str
    config_yaml: Optional[str] = None
    saved_states: list[SavedStateItem] = Field(default_factory=list)


# =============================================================================
# Zone Detail REST API Schemas
# =============================================================================


class ZoneStationDetail(BaseModel):
    """Detailed visual, operational, and active order state for a repacking or picking station."""

    station_id: UUID
    station_code: str
    station_type: Literal["REPACKING", "PICKING"]
    operator_type: Literal["ROBOT", "WORKER"]
    status: StationVisualStatus
    is_busy: bool
    active_order_id: Optional[UUID] = None
    active_order_number: Optional[str] = None
    order_type: Optional[Literal["RPO", "PIO"]] = None
    current_lu_id: Optional[UUID] = None
    current_lu_barcode: Optional[str] = None
    progress_completed: int
    progress_total: int
    progress_pct: float
    processing_time_per_unit_s: Optional[float] = None
    staging_countdown_s: Optional[float] = None
    order_details: Optional[dict[str, Any]] = None


class ZoneQueueSummary(BaseModel):
    """Corridor queue and transit summary for zone inbound/outbound lanes."""

    corridor_id: str
    direction: str
    queued_count: int
    active_transit_count: int
    flow_rate_lus_per_min: float
    queued_lus: list[QueuedLU] = Field(default_factory=list)


class ZoneDetailResponse(BaseModel):
    """Full uncapped inventory, station, and queue state for a warehouse zone."""

    profile_id: str
    state_id: UUID
    sim_time: float
    sim_time_formatted: str
    zone_id: str
    zone_name: str
    metrics: dict[str, Any] = Field(default_factory=dict)
    sku_breakdown: list[SKUBreakdownItem] = Field(default_factory=list)
    stationary_lus: list[StationaryLUSummary] = Field(default_factory=list)
    total_lus_count: int = 0
    stations: list[ZoneStationDetail] = Field(default_factory=list)
    inbound_queues: list[ZoneQueueSummary] = Field(default_factory=list)
    outbound_queues: list[ZoneQueueSummary] = Field(default_factory=list)
    extra: dict[str, Any] = Field(default_factory=dict)


class OrderTimelineStage(BaseModel):
    """Execution stage span within a picking order's end-to-end lifecycle."""

    stage: Literal["PLANNED", "REPACKING", "PICKING", "SHIPPING", "SHIPPED", "BLOCKED"]
    status: Literal["PENDING", "ACTIVE", "COMPLETED", "BLOCKED"]
    start_sim_time: Optional[float] = None
    end_sim_time: Optional[float] = None
    duration_s: Optional[float] = None


class OrderTimelineItem(BaseModel):
    """Essential order summary and continuous sim_time processing stages for a PIO."""

    pio_id: UUID
    pio_number: str
    status: OrderStatus
    lifecycle_stage: Literal["PLANNED", "REPACKING", "PICKING", "SHIPPING", "SHIPPED", "BLOCKED"]
    total_cases_required: int
    total_cases_picked: int
    sku_count: int
    target_station_code: Optional[str] = None
    created_sim_time: float
    planned_start_time: float
    planned_finish_time: float
    latest_finish_time: float
    actual_start_time: Optional[float] = None
    actual_finish_time: Optional[float] = None
    repacking_start_time: Optional[float] = None
    repacking_end_time: Optional[float] = None
    picking_start_time: Optional[float] = None
    picking_end_time: Optional[float] = None
    shipped_sim_time: Optional[float] = None
    is_on_time: Optional[bool] = None
    linked_rpo_count: int = 0
    stages: list[OrderTimelineStage] = Field(default_factory=list)


class OrderTimelineResponse(BaseModel):
    """Response payload for continuous picking order processing timelines."""

    profile_id: str
    state_id: UUID
    current_sim_time: float
    total_orders: int
    filtered_orders_count: int
    counts_by_stage: dict[str, int] = Field(default_factory=dict)
    orders: list[OrderTimelineItem] = Field(default_factory=list)


# =============================================================================
# WebSocket Control & Entity Inspection Schemas
# =============================================================================


class WSClientCommand(BaseModel):
    """Inbound client-to-server command transmitted across the WebSocket channel."""

    action: Literal["set_speed", "pause", "resume", "start", "step", "scrub", "live"]
    speed: Optional[float] = None
    step_seconds: Optional[float] = None
    sim_time: Optional[float] = None


class EntityInspectorDetail(BaseModel):
    """Deep inspection payload for selected warehouse entity (LU, Station, Zone, Order)."""

    entity_id: str
    entity_type: Literal["LU", "STATION", "ZONE", "RPO", "PIO", "TPO"]
    name: str
    status: Optional[str] = None
    general_info: dict[str, Any] = Field(default_factory=dict)
    packaging_version: Optional[dict[str, Any]] = None
    cubature: Optional[dict[str, Any]] = None
    order_lineage: Optional[dict[str, Any]] = None
    items: Optional[list[dict[str, Any]]] = None
    raw_data: Optional[dict[str, Any]] = None


__all__ = [
    # Re-exported from recorder
    "WarehouseSnapshotPayload",
    "StationCardState",
    "HighBayZoneState",
    "SCPReserveZoneState",
    "ShippingBufferZoneState",
    "CorridorTelemetry",
    "InTransitLU",
    "QueuedLU",
    "TimelinePoint",
    "TimelineEventMarker",
    "TimelineResponse",
    "SKUBreakdownItem",
    "StationaryLUSummary",
    # Re-exported from sim_service
    "StateSummaryDTO",
    "CheckpointSummaryDTO",
    "WarehouseMetricsSnapshot",
    # Backend REST / WS models
    "LoadProfileRequest",
    "SimulationControlRequest",
    "GenerateOrdersRequest",
    "GenerateOrdersResponse",
    "SavedStateItem",
    "ProfileWithStatesDTO",
    "WSClientCommand",
    "EntityInspectorDetail",
    "StationVisualStatus",
    "ZoneStationDetail",
    "ZoneQueueSummary",
    "ZoneDetailResponse",
    "OrderTimelineStage",
    "OrderTimelineItem",
    "OrderTimelineResponse",
]
