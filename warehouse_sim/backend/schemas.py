"""Pydantic wire models and DTO re-exports for the FastAPI Digital Twin backend."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field

from warehouse_sim.src.models import SimulationRunStatus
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
]
