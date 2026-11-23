"""Pydantic wire models and DTO re-exports for the FastAPI Digital Twin backend."""

from __future__ import annotations

import math
from datetime import datetime
from typing import Any, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from warehouse_sim.src.config_schema import ExactOrderLineSpec, ExactOrderSpec
from warehouse_sim.src.models import OrderStatus, SimulationRunStatus, StationVisualStatus
from warehouse_sim.src.services.sim_service import (
    AvailableCatalogItemDTO,
    CatalogSearchResultDTO,
    CheckpointSummaryDTO,
    PIOConfigSnapshot,
    StateSummaryDTO,
    TargetCubatureSummaryDTO,
    WarehouseMetricsSnapshot,
)
from warehouse_sim.src.simulation.recorder import (
    CorridorTelemetry,
    ExtendedSimulationStatistics,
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

DemandTimeBasis = Literal[
    "planned_start_time", "latest_finish_time", "planned_finish_time"
]


class RepackingExportQueryParams(BaseModel):
    """Query parameter schema for Section 5.1 repacking optimization YAML export."""

    state_id: Optional[UUID] = None
    sim_time: Optional[float] = Field(default=None, ge=0.0)
    t_bucket_duration: float = Field(default=15.0, gt=0.0)
    t_max: int = Field(default=4, ge=1, le=200)
    safety_limit_s_lim: Optional[int] = Field(default=None, ge=1)
    max_station_spread_z_delta: Optional[int] = Field(default=None, ge=0)
    solver_strategy: str = Field(default="MILP", min_length=1)
    time_limit_seconds: float = Field(default=60.0, gt=0.0)
    run_id: Optional[str] = None
    objective_weights: Optional[list[float]] = None
    w1: Optional[float] = Field(default=None, ge=0.0)
    w2: Optional[float] = Field(default=None, ge=0.0)
    w3: Optional[float] = Field(default=None, ge=0.0)
    w4: Optional[float] = Field(default=None, ge=0.0)
    alpha_1_normal_penalty: float = Field(default=0.1, gt=0.0)
    alpha_2_safety_penalty: float = Field(default=5.0, gt=0.0)
    strict_deadline_mode: bool = False
    demand_time_basis: DemandTimeBasis = "planned_start_time"
    include_derived_fields: bool = False
    only_active_items: bool = False


class LoadProfileRequest(BaseModel):
    """Payload to load, branch, or create a simulation state for a warehouse profile."""

    profile_name: str
    yaml_path: Optional[str] = None
    state_id: Optional[UUID] = None
    checkpoint_id: Optional[UUID] = None
    new_state_name: Optional[str] = None
    create_new: bool = False
    master_seed: Optional[int] = None

    @model_validator(mode="after")
    def validate_load_target(self) -> LoadProfileRequest:
        """Reject conflicting state_id, checkpoint_id, and create_new load targets."""
        if self.state_id is not None and self.checkpoint_id is not None:
            raise ValueError("Cannot specify both state_id and checkpoint_id.")
        if self.create_new and (self.state_id is not None or self.checkpoint_id is not None):
            raise ValueError(
                "Cannot specify create_new=True together with state_id or checkpoint_id."
            )
        return self


class SimulationControlRequest(BaseModel):
    """Payload for lifecycle, speed, stepping, saving, rewind, or branching actions."""

    action: Literal[
        "start",
        "pause",
        "resume",
        "step",
        "save_state",
        "set_speed",
        "rewind",
        "restart",
        "branch",
    ]
    speed: Optional[float] = None
    step_seconds: Optional[float] = None
    checkpoint_name: Optional[str] = None
    target_sim_time: Optional[float] = None
    checkpoint_id: Optional[UUID] = None
    new_state_name: Optional[str] = None


class ExactOrderLineSchema(BaseModel):
    """Wire specification for a single SKU line in an exact Picking Order."""

    item_number: str = Field(..., min_length=1)
    cases_needed: int = Field(..., ge=1)

    @field_validator("item_number")
    @classmethod
    def validate_item_number_not_blank(cls, value: str) -> str:
        """Normalize SKU item_number whitespace and reject blank identifiers."""
        stripped = value.strip()
        if not stripped:
            raise ValueError("item_number must not be blank")
        return stripped


class ExactOrderSpecSchema(BaseModel):
    """Wire specification for an exact Picking Order with optional timing overrides."""

    lines: list[ExactOrderLineSchema] = Field(..., min_length=1)
    simultaneous_items_picked: Optional[int] = Field(default=None, ge=1)
    planned_start_lead_time_s: Optional[float] = Field(default=None, ge=0.0)
    staging_slack_time_s: Optional[float] = Field(default=None, gt=0.0)

    def to_core_spec(self) -> ExactOrderSpec:
        """Convert this wire schema into a core ExactOrderSpec without dropping fields."""
        return ExactOrderSpec(
            lines=[
                ExactOrderLineSpec(
                    item_number=line.item_number,
                    cases_needed=line.cases_needed,
                )
                for line in self.lines
            ],
            simultaneous_items_picked=self.simultaneous_items_picked,
            planned_start_lead_time_s=self.planned_start_lead_time_s,
            staging_slack_time_s=self.staging_slack_time_s,
        )

    @classmethod
    def from_core_spec(cls, spec: ExactOrderSpec) -> ExactOrderSpecSchema:
        """Build a wire schema from a core ExactOrderSpec preserving all fields."""
        return cls(
            lines=[
                ExactOrderLineSchema(
                    item_number=line.item_number,
                    cases_needed=line.cases_needed,
                )
                for line in spec.lines
            ],
            simultaneous_items_picked=spec.simultaneous_items_picked,
            planned_start_lead_time_s=spec.planned_start_lead_time_s,
            staging_slack_time_s=spec.staging_slack_time_s,
        )


class AvailableCatalogItemSchema(BaseModel):
    """Catalog SKU metadata exposed for client order builders and cubature checks."""

    item_number: str
    name: str
    abc_class: Literal["A", "B", "C"]
    weight_kg_per_case: float
    default_pkv_code: str
    cases_per_layer: int
    layers_per_pallet: int
    case_volume_m3: float


class TargetCubatureSummarySchema(BaseModel):
    """Target outbound loading unit cubature limits for order generation."""

    name: str
    loading_aid_code: str
    max_load_volume_m3: float
    max_weight_kg: float


class PIOConfigResponse(BaseModel):
    """Flat REST payload representing live PIO configuration, wave state, and catalog."""

    profile_id: str
    state_id: UUID
    sim_time: float
    auto_generate_pios: bool
    auto_mode: Literal["statistical", "exact_repeat", "exact_queue"]
    auto_wave_batch_size: Optional[int] = None
    order_arrival_interval_s: float
    strategy_name: str
    avg_items_needed_per_order: float
    sku_count_distribution: Literal["POISSON", "NORMAL", "FIXED"]
    avg_cases_per_item: float
    cases_per_item_distribution: Literal["POISSON", "NORMAL", "UNIFORM", "FIXED"]
    simultaneous_items_picked: int
    planned_start_lead_time_s: float
    staging_slack_time_s: float
    target_outbound_cubature: str
    random_seed: int
    custom_options: dict[str, Any] = Field(default_factory=dict)
    exact_orders: list[ExactOrderSpecSchema] = Field(default_factory=list)
    exact_wave_queue: list[list[ExactOrderSpecSchema]] = Field(default_factory=list)
    queue_exhausted_behavior: Literal["stop", "fallback_statistical"]
    exact_wave_cursor: int
    remaining_exact_waves: int
    next_wave_sim_time: Optional[float] = None
    target_cubature: TargetCubatureSummarySchema
    available_items: list[AvailableCatalogItemSchema] = Field(default_factory=list)
    catalog_total_count: int = 0
    catalog_is_truncated: bool = False
    picking_station_count: Optional[int] = None
    fastest_picking_case_time_s: Optional[float] = None
    picking_reserve_to_station_transit_s: Optional[float] = None
    snapshot: Optional[WarehouseSnapshotPayload] = None

    @classmethod
    def from_dto(
        cls,
        profile_id: str,
        dto: PIOConfigSnapshot,
        snapshot: Optional[WarehouseSnapshotPayload] = None,
    ) -> PIOConfigResponse:
        """Map a SimulationManager PIOConfigSnapshot DTO into a flat REST response."""
        cfg = dto.pio_config
        return cls(
            profile_id=profile_id,
            state_id=dto.state_id,
            sim_time=dto.sim_time,
            auto_generate_pios=cfg.effective_auto_generate_pios(),
            auto_mode=cfg.auto_mode,
            auto_wave_batch_size=cfg.auto_wave_batch_size,
            order_arrival_interval_s=cfg.order_arrival_interval_s,
            strategy_name=cfg.strategy_name,
            avg_items_needed_per_order=cfg.avg_items_needed_per_order,
            sku_count_distribution=cfg.sku_count_distribution,
            avg_cases_per_item=cfg.avg_cases_per_item,
            cases_per_item_distribution=cfg.cases_per_item_distribution,
            simultaneous_items_picked=cfg.simultaneous_items_picked,
            planned_start_lead_time_s=cfg.planned_start_lead_time_s,
            staging_slack_time_s=cfg.staging_slack_time_s,
            target_outbound_cubature=cfg.target_outbound_cubature,
            random_seed=cfg.random_seed,
            custom_options=dict(cfg.custom_options),
            exact_orders=[
                ExactOrderSpecSchema.from_core_spec(spec) for spec in cfg.exact_orders
            ],
            exact_wave_queue=[
                [ExactOrderSpecSchema.from_core_spec(spec) for spec in wave]
                for wave in cfg.exact_wave_queue
            ],
            queue_exhausted_behavior=cfg.queue_exhausted_behavior,
            exact_wave_cursor=dto.exact_wave_cursor,
            remaining_exact_waves=dto.remaining_exact_waves,
            next_wave_sim_time=dto.next_wave_sim_time,
            target_cubature=TargetCubatureSummarySchema(
                name=dto.target_cubature.name,
                loading_aid_code=dto.target_cubature.loading_aid_code,
                max_load_volume_m3=dto.target_cubature.max_load_volume_m3,
                max_weight_kg=dto.target_cubature.max_weight_kg,
            ),
            available_items=[
                AvailableCatalogItemSchema(
                    item_number=item.item_number,
                    name=item.name,
                    abc_class=item.abc_class,
                    weight_kg_per_case=item.weight_kg_per_case,
                    default_pkv_code=item.default_pkv_code,
                    cases_per_layer=item.cases_per_layer,
                    layers_per_pallet=item.layers_per_pallet,
                    case_volume_m3=item.case_volume_m3,
                )
                for item in dto.available_items
            ],
            catalog_total_count=dto.catalog_total_count,
            catalog_is_truncated=dto.catalog_is_truncated,
            picking_station_count=dto.picking_station_count,
            fastest_picking_case_time_s=dto.fastest_picking_case_time_s,
            picking_reserve_to_station_transit_s=dto.picking_reserve_to_station_transit_s,
            snapshot=snapshot,
        )


class CatalogSearchResponse(BaseModel):
    """Paginated server-side catalog search response for SKU selectors."""

    profile_id: str
    state_id: UUID
    total_count: int
    filtered_count: int
    limit: int
    offset: int
    has_more: bool
    items: list[AvailableCatalogItemSchema] = Field(default_factory=list)

    @classmethod
    def from_dto(
        cls,
        profile_id: str,
        dto: CatalogSearchResultDTO,
    ) -> CatalogSearchResponse:
        """Map a SimulationManager CatalogSearchResultDTO into a REST response."""
        return cls(
            profile_id=profile_id,
            state_id=dto.state_id,
            total_count=dto.total_count,
            filtered_count=dto.filtered_count,
            limit=dto.limit,
            offset=dto.offset,
            has_more=dto.has_more,
            items=[
                AvailableCatalogItemSchema(
                    item_number=item.item_number,
                    name=item.name,
                    abc_class=item.abc_class,
                    weight_kg_per_case=item.weight_kg_per_case,
                    default_pkv_code=item.default_pkv_code,
                    cases_per_layer=item.cases_per_layer,
                    layers_per_pallet=item.layers_per_pallet,
                    case_volume_m3=item.case_volume_m3,
                )
                for item in dto.items
            ],
        )


class UpdatePIOConfigRequest(BaseModel):
    """Partial or full runtime update payload for live PIO generator configuration."""

    auto_generate_pios: Optional[bool] = None
    auto_mode: Optional[Literal["statistical", "exact_repeat", "exact_queue"]] = None
    auto_wave_batch_size: Optional[int] = Field(default=None, ge=1)
    order_arrival_interval_s: Optional[float] = Field(default=None, gt=0.0)
    strategy_name: Optional[str] = None
    avg_items_needed_per_order: Optional[float] = Field(default=None, gt=0.0)
    sku_count_distribution: Optional[Literal["POISSON", "NORMAL", "FIXED"]] = None
    avg_cases_per_item: Optional[float] = Field(default=None, gt=0.0)
    cases_per_item_distribution: Optional[
        Literal["POISSON", "NORMAL", "UNIFORM", "FIXED"]
    ] = None
    simultaneous_items_picked: Optional[int] = Field(default=None, ge=1)
    planned_start_lead_time_s: Optional[float] = Field(default=None, ge=0.0)
    staging_slack_time_s: Optional[float] = Field(default=None, gt=0.0)
    target_outbound_cubature: Optional[str] = None
    random_seed: Optional[int] = None
    custom_options: Optional[dict[str, Any]] = None
    exact_orders: Optional[list[ExactOrderSpecSchema]] = None
    exact_wave_queue: Optional[list[list[ExactOrderSpecSchema]]] = None
    queue_exhausted_behavior: Optional[Literal["stop", "fallback_statistical"]] = None
    reset_exact_wave_cursor: Optional[bool] = None
    reschedule_pending_wave: bool = True

    @model_validator(mode="after")
    def validate_update_fields(self) -> UpdatePIOConfigRequest:
        """Reject explicit null values on non-nullable fields and empty inner wave entries."""
        nullable_fields = {"auto_wave_batch_size", "reset_exact_wave_cursor"}
        for field_name in self.model_fields_set:
            if field_name not in nullable_fields and getattr(self, field_name) is None:
                raise ValueError(f"Field '{field_name}' cannot be null.")

        if self.exact_wave_queue is not None and any(
            len(wave) == 0 for wave in self.exact_wave_queue
        ):
            raise ValueError("exact_wave_queue must not contain empty waves")

        return self


class GenerateOrdersRequest(BaseModel):
    """Payload to dynamically generate a batch of Picking Orders (PIOs)."""

    count: Optional[int] = Field(default=5, ge=1)
    avg_items_needed: Optional[float] = Field(default=None, gt=0.0)
    simultaneous_items_picked: Optional[int] = Field(default=None, ge=1)
    avg_cases_per_item: Optional[float] = Field(default=None, gt=0.0)
    mode: Optional[Literal["statistical", "exact"]] = None
    strategy_name: Optional[str] = None
    sku_count_distribution: Optional[Literal["POISSON", "NORMAL", "FIXED"]] = None
    cases_per_item_distribution: Optional[
        Literal["POISSON", "NORMAL", "UNIFORM", "FIXED"]
    ] = None
    planned_start_lead_time_s: Optional[float] = Field(default=None, ge=0.0)
    staging_slack_time_s: Optional[float] = Field(default=None, gt=0.0)
    exact_orders: Optional[list[ExactOrderSpecSchema]] = None
    max_concurrent_orders: Optional[int] = Field(default=None, ge=1)
    stagger_gap_s: Optional[float] = Field(default=None, ge=0.0)

    @model_validator(mode="after")
    def validate_generation_mode(self) -> GenerateOrdersRequest:
        """Enforce mode, exact_orders, and concurrency schedule consistency."""
        if self.exact_orders is not None and len(self.exact_orders) == 0:
            raise ValueError("exact_orders must contain at least one order specification.")
        if self.mode == "exact" and not self.exact_orders:
            raise ValueError("exact_orders is required when mode='exact'.")
        if self.mode == "statistical" and self.exact_orders is not None:
            raise ValueError("exact_orders cannot be provided when mode='statistical'.")
        if self.stagger_gap_s is not None and not math.isfinite(self.stagger_gap_s):
            raise ValueError("stagger_gap_s must be a finite float >= 0.0.")
        if (
            self.stagger_gap_s is not None
            and self.stagger_gap_s > 0.0
            and self.max_concurrent_orders is None
        ):
            raise ValueError("stagger_gap_s > 0 requires max_concurrent_orders to be specified.")
        return self


class GenerateOrdersResponse(BaseModel):
    """Response returned upon successful batch generation of PIOs."""

    generated_count: int
    pio_numbers: list[str]
    snapshot: WarehouseSnapshotPayload


class SavedStateItem(BaseModel):
    """Summary of a saved simulation state including its checkpoints and branch lineage."""

    state_id: UUID
    state_name: str
    sim_time: float
    status: SimulationRunStatus
    created_at: datetime
    updated_at: datetime
    parent_state_id: Optional[UUID] = None
    parent_checkpoint_id: Optional[UUID] = None
    genesis_checkpoint_id: Optional[UUID] = None
    speed_multiplier: float = 1.0
    master_seed: Optional[int] = None
    checkpoints: list[CheckpointSummaryDTO] = Field(default_factory=list)


class ProfileWithStatesDTO(BaseModel):
    """Profile metadata alongside all persisted simulation states."""

    profile_id: Optional[UUID] = None
    profile_name: str
    active_state_id: Optional[UUID] = None
    config_yaml: Optional[str] = None
    saved_states: list[SavedStateItem] = Field(default_factory=list)


class CreateCheckpointRequest(BaseModel):
    """Payload to save a manual checkpoint at live or historical simulation time."""

    checkpoint_name: Optional[str] = None
    target_sim_time: Optional[float] = Field(default=None, ge=0.0)
    state_id: Optional[UUID] = None


class CheckpointResponse(BaseModel):
    """Response payload returned after creating a checkpoint."""

    checkpoint: CheckpointSummaryDTO
    snapshot: WarehouseSnapshotPayload


class BranchCheckpointRequest(BaseModel):
    """Payload to branch non-destructively from an existing checkpoint."""

    new_state_name: Optional[str] = None
    activate: bool = True


class BranchAtTimeRequest(BaseModel):
    """Payload to branch non-destructively at an arbitrary historical simulation time."""

    target_sim_time: float = Field(..., ge=0.0)
    new_state_name: Optional[str] = None
    checkpoint_name: Optional[str] = None
    state_id: Optional[UUID] = None
    activate: bool = True


class BranchStateResponse(BaseModel):
    """Response payload returned after branching from a checkpoint or timestamp."""

    state: StateSummaryDTO
    source_checkpoint_id: UUID
    snapshot: WarehouseSnapshotPayload


class SimulationStatisticsResponse(BaseModel):
    """Combined current point-in-time and time-series extended simulation statistics."""

    profile_id: str
    state_id: UUID
    sim_time: float
    mode: Literal["LIVE", "REPLAY"]
    current: ExtendedSimulationStatistics
    min_sim_time: float
    max_sim_time: float
    series: list[TimelinePoint] = Field(default_factory=list)
    markers: list[TimelineEventMarker] = Field(default_factory=list)
    catalog_sku_count: Optional[int] = None
    hb_active_sku_count: Optional[int] = None
    scp_active_sku_count: Optional[int] = None
    is_truncated: bool = False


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
    filtered_lus_count: Optional[int] = None
    has_more_lus: bool = False
    total_skus_count: Optional[int] = None
    filtered_skus_count: Optional[int] = None
    has_more_skus: bool = False
    is_paginated: bool = False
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
    instance_id: Optional[str] = None
    label: Optional[str] = None
    entity_id: Optional[UUID] = None
    entity_code: Optional[str] = None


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
    "ExtendedSimulationStatistics",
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
    "PIOConfigSnapshot",
    "AvailableCatalogItemDTO",
    "CatalogSearchResultDTO",
    "TargetCubatureSummaryDTO",
    # Backend REST / WS models
    "LoadProfileRequest",
    "SimulationControlRequest",
    "CreateCheckpointRequest",
    "CheckpointResponse",
    "BranchCheckpointRequest",
    "BranchAtTimeRequest",
    "BranchStateResponse",
    "SimulationStatisticsResponse",
    "ExactOrderLineSchema",
    "ExactOrderSpecSchema",
    "AvailableCatalogItemSchema",
    "CatalogSearchResponse",
    "TargetCubatureSummarySchema",
    "PIOConfigResponse",
    "UpdatePIOConfigRequest",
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
    "DemandTimeBasis",
    "RepackingExportQueryParams",
]
