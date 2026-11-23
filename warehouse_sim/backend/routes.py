"""FastAPI REST routing and parameter validation for Digital Twin simulation endpoints."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Literal, NoReturn, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi import status as http_status

from warehouse_sim.backend.runtime import (
    EntityNotFoundError,
    ProfileRunner,
    RunnerRegistry,
)
from warehouse_sim.backend.schemas import (
    BranchAtTimeRequest,
    BranchCheckpointRequest,
    BranchStateResponse,
    CatalogSearchResponse,
    CheckpointResponse,
    CheckpointSummaryDTO,
    CreateCheckpointRequest,
    EntityInspectorDetail,
    GenerateOrdersRequest,
    GenerateOrdersResponse,
    LoadProfileRequest,
    OrderTimelineResponse,
    PIOConfigResponse,
    ProfileWithStatesDTO,
    SimulationControlRequest,
    SimulationStatisticsResponse,
    TimelineResponse,
    UpdatePIOConfigRequest,
    WarehouseSnapshotPayload,
    ZoneDetailResponse,
)
from warehouse_sim.src.config_schema import ConfigValidationError
from warehouse_sim.src.models import (
    CubatureOverflowError,
    DomainError,
    IncompatibleCubatureError,
    InvalidRewindTargetError,
    UnknownPIOStrategyError,
)
from warehouse_sim.src.services.sim_service import (
    CheckpointNotFoundError,
    ProfileNotFoundError,
    SimulationStateConflictError,
    StateNotFoundError,
)

api_router = APIRouter(prefix="/api")


# =============================================================================
# Registry Dependency
# =============================================================================


def get_registry(request: Request) -> RunnerRegistry:
    """Dependency provider reading the central RunnerRegistry from FastAPI application state."""
    registry = getattr(request.app.state, "registry", None)
    if registry is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="RunnerRegistry is not initialized on app.state.",
        )
    return registry


def _require_runner(registry: RunnerRegistry, profile_id: str) -> ProfileRunner:
    """Resolve an active ProfileRunner or raise HTTP 404."""
    runner = registry.get_runner(profile_id)
    if runner is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Profile runner '{profile_id}' not found.",
        )
    return runner


def _raise_http_for_domain_error(exc: Exception) -> NoReturn:
    """Map domain exceptions consistently to HTTP 404, 409, or 422."""
    if isinstance(exc, (StateNotFoundError, CheckpointNotFoundError, ProfileNotFoundError)):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    if isinstance(exc, SimulationStateConflictError):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    if isinstance(exc, (ValueError, InvalidRewindTargetError, DomainError)):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    raise exc


# =============================================================================
# REST Endpoints
# =============================================================================


@api_router.get("/profiles", response_model=list[ProfileWithStatesDTO])
async def list_profiles(
    registry: RunnerRegistry = Depends(get_registry),
) -> list[ProfileWithStatesDTO]:
    """Lists all available YAML configurations and their persisted simulation states."""
    return await asyncio.to_thread(registry.list_profiles_with_states)


@api_router.post("/profiles/load", response_model=WarehouseSnapshotPayload)
async def load_profile(
    payload: LoadProfileRequest,
    registry: RunnerRegistry = Depends(get_registry),
) -> WarehouseSnapshotPayload:
    """Loads a warehouse configuration, creates a new t=0 state, resumes a state, or branches a checkpoint."""
    if payload.yaml_path:
        target_path = Path(payload.yaml_path).resolve()
        config_dir_resolved = registry.config_dir.resolve()
        try:
            target_path.relative_to(config_dir_resolved)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid yaml_path: must reside inside config directory ({config_dir_resolved}).",
            )
        if not target_path.exists():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Configuration file '{payload.yaml_path}' not found.",
            )

    try:
        runner = registry.get_or_create_runner(
            profile_name=payload.profile_name,
            yaml_path=payload.yaml_path,
        )
    except ProfileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))

    try:
        return await runner.load_state(
            state_id=payload.state_id,
            checkpoint_id=payload.checkpoint_id,
            new_state_name=payload.new_state_name,
            create_new=payload.create_new,
            master_seed=payload.master_seed,
        )
    except (
        StateNotFoundError,
        CheckpointNotFoundError,
        ProfileNotFoundError,
        SimulationStateConflictError,
        ValueError,
        InvalidRewindTargetError,
    ) as exc:
        _raise_http_for_domain_error(exc)


@api_router.post(
    "/simulation/{profile_id}/control",
    response_model=WarehouseSnapshotPayload,
)
async def control_simulation(
    profile_id: str,
    payload: SimulationControlRequest,
    registry: RunnerRegistry = Depends(get_registry),
) -> WarehouseSnapshotPayload:
    """Dispatches lifecycle, stepping, saving, speed, rewind, and branching commands to the profile simulation."""
    runner = registry.get_runner(profile_id)
    if runner is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Profile runner '{profile_id}' not found. Please load the profile first.",
        )

    try:
        return await runner.execute_control(
            action=payload.action,
            speed=payload.speed,
            step_seconds=payload.step_seconds,
            checkpoint_name=payload.checkpoint_name,
            target_sim_time=payload.target_sim_time,
            checkpoint_id=payload.checkpoint_id,
            new_state_name=payload.new_state_name,
        )
    except (
        StateNotFoundError,
        CheckpointNotFoundError,
        ProfileNotFoundError,
        SimulationStateConflictError,
        ValueError,
        InvalidRewindTargetError,
    ) as exc:
        _raise_http_for_domain_error(exc)


@api_router.get(
    "/simulation/{profile_id}/orders/config",
    response_model=PIOConfigResponse,
)
async def get_orders_config(
    profile_id: str,
    include_catalog: Optional[bool] = Query(
        default=None,
        description="Optional override to include full catalog (true), omit catalog (false), or auto-preview (null)",
    ),
    registry: RunnerRegistry = Depends(get_registry),
) -> PIOConfigResponse:
    """Returns the live PIO generation configuration, wave queue state, and bounded SKU catalog."""
    runner = registry.get_runner(profile_id)
    if runner is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Profile runner '{profile_id}' not found.",
        )

    try:
        dto = await runner.get_pio_config(include_catalog=include_catalog)
        return PIOConfigResponse.from_dto(profile_id=runner.profile_name, dto=dto)
    except (StateNotFoundError, ProfileNotFoundError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))


@api_router.get(
    "/simulation/{profile_id}/catalog",
    response_model=CatalogSearchResponse,
)
async def search_catalog(
    profile_id: str,
    q: Optional[str] = Query(default=None, description="Case-insensitive SKU number or description substring"),
    abc_class: Optional[Literal["A", "B", "C"]] = Query(default=None, description="Optional ABC class filter"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    registry: RunnerRegistry = Depends(get_registry),
) -> CatalogSearchResponse:
    """Searches and paginates the active warehouse SKU catalog server-side."""
    runner = _require_runner(registry, profile_id)

    try:
        dto = await runner.search_catalog(
            q=q,
            abc_class=abc_class,
            limit=limit,
            offset=offset,
        )
        return CatalogSearchResponse.from_dto(profile_id=runner.profile_name, dto=dto)
    except (StateNotFoundError, ProfileNotFoundError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))


@api_router.put(
    "/simulation/{profile_id}/orders/config",
    response_model=PIOConfigResponse,
)
async def update_orders_config(
    profile_id: str,
    payload: UpdatePIOConfigRequest,
    registry: RunnerRegistry = Depends(get_registry),
) -> PIOConfigResponse:
    """Updates live PIO generator settings, exact templates/queues, and broadcasts snapshot."""
    runner = registry.get_runner(profile_id)
    if runner is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Profile runner '{profile_id}' not found.",
        )

    updates = payload.model_dump(exclude_unset=True)
    reset_cursor = updates.pop("reset_exact_wave_cursor", None)
    reschedule_pending = updates.pop("reschedule_pending_wave", True)

    try:
        dto, snapshot = await runner.update_pio_config(
            updates=updates,
            reset_exact_wave_cursor=reset_cursor,
            reschedule_pending_wave=reschedule_pending,
        )
        return PIOConfigResponse.from_dto(
            profile_id=runner.profile_name,
            dto=dto,
            snapshot=snapshot,
        )
    except (StateNotFoundError, ProfileNotFoundError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except (
        UnknownPIOStrategyError,
        IncompatibleCubatureError,
        CubatureOverflowError,
        ConfigValidationError,
        ValueError,
        DomainError,
    ) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        )


@api_router.post(
    "/simulation/{profile_id}/orders/generate",
    response_model=GenerateOrdersResponse,
)
async def generate_orders(
    profile_id: str,
    payload: GenerateOrdersRequest,
    registry: RunnerRegistry = Depends(get_registry),
) -> GenerateOrdersResponse:
    """Dynamically generates a batch of Picking Orders (PIOs) with optional runtime overrides."""
    runner = registry.get_runner(profile_id)
    if runner is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Profile runner '{profile_id}' not found.",
        )

    exact_orders_specs = (
        [spec.to_core_spec() for spec in payload.exact_orders]
        if payload.exact_orders is not None
        else None
    )

    try:
        pio_numbers, snapshot = await runner.trigger_pio_batch(
            count=payload.count,
            avg_items_needed=payload.avg_items_needed,
            simultaneous_items_picked=payload.simultaneous_items_picked,
            avg_cases_per_item=payload.avg_cases_per_item,
            mode=payload.mode,
            strategy_name=payload.strategy_name,
            sku_count_distribution=payload.sku_count_distribution,
            cases_per_item_distribution=payload.cases_per_item_distribution,
            planned_start_lead_time_s=payload.planned_start_lead_time_s,
            staging_slack_time_s=payload.staging_slack_time_s,
            exact_orders=exact_orders_specs,
            max_concurrent_orders=payload.max_concurrent_orders,
            stagger_gap_s=payload.stagger_gap_s,
        )
        return GenerateOrdersResponse(
            generated_count=len(pio_numbers),
            pio_numbers=pio_numbers,
            snapshot=snapshot,
        )
    except (StateNotFoundError, ProfileNotFoundError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except (
        UnknownPIOStrategyError,
        IncompatibleCubatureError,
        CubatureOverflowError,
        ConfigValidationError,
        ValueError,
        DomainError,
    ) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        )


@api_router.get(
    "/simulation/{profile_id}/state",
    response_model=WarehouseSnapshotPayload,
)
async def get_simulation_state(
    profile_id: str,
    sim_time: Optional[float] = Query(default=None, description="Point-in-time timestamp for replay reconstruction"),
    state_id: Optional[UUID] = Query(default=None, description="Optional target state UUID"),
    registry: RunnerRegistry = Depends(get_registry),
) -> WarehouseSnapshotPayload:
    """Returns the warehouse state snapshot, either live cached or point-in-time historical reconstruction."""
    if sim_time is not None and sim_time < 0.0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="sim_time must be >= 0.0",
        )

    runner = _require_runner(registry, profile_id)

    mode = "REPLAY" if sim_time is not None else "LIVE"
    try:
        if state_id is not None:
            await asyncio.to_thread(runner.validate_state_belongs_to_profile, state_id)
        return await asyncio.to_thread(
            runner.manager.get_snapshot,
            state_id=state_id,
            sim_time=sim_time,
            mode=mode,
        )
    except StateNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))


@api_router.get(
    "/simulation/{profile_id}/timeline",
    response_model=TimelineResponse,
)
async def get_timeline(
    profile_id: str,
    state_id: Optional[UUID] = Query(default=None),
    max_points: int = Query(default=500, ge=10, le=5000),
    include_per_item: Optional[bool] = Query(
        default=None,
        description="Include per-SKU series maps (defaults to true for <=100 SKUs, false above)",
    ),
    registry: RunnerRegistry = Depends(get_registry),
) -> TimelineResponse:
    """Returns timeline time-series metrics and event markers for the replay slider."""
    runner = _require_runner(registry, profile_id)

    try:
        if state_id is not None:
            await asyncio.to_thread(runner.validate_state_belongs_to_profile, state_id)
        return await asyncio.to_thread(
            runner.manager.get_timeline,
            state_id=state_id,
            max_points=max_points,
            include_per_item=include_per_item,
        )
    except StateNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))


@api_router.get(
    "/simulation/{profile_id}/checkpoints",
    response_model=list[CheckpointSummaryDTO],
)
async def list_checkpoints(
    profile_id: str,
    state_id: Optional[UUID] = Query(default=None, description="Optional target state UUID"),
    registry: RunnerRegistry = Depends(get_registry),
) -> list[CheckpointSummaryDTO]:
    """Lists all checkpoints for the active state or a validated profile state."""
    runner = _require_runner(registry, profile_id)

    try:
        return await runner.list_checkpoints(state_id=state_id)
    except (
        StateNotFoundError,
        CheckpointNotFoundError,
        ProfileNotFoundError,
        SimulationStateConflictError,
        ValueError,
        InvalidRewindTargetError,
    ) as exc:
        _raise_http_for_domain_error(exc)


@api_router.post(
    "/simulation/{profile_id}/checkpoints",
    response_model=CheckpointResponse,
)
async def create_checkpoint(
    profile_id: str,
    payload: CreateCheckpointRequest,
    registry: RunnerRegistry = Depends(get_registry),
) -> CheckpointResponse:
    """Saves a MANUAL checkpoint at live or historical sim_time without mutating live progress."""
    runner = _require_runner(registry, profile_id)

    try:
        return await runner.save_checkpoint(
            checkpoint_name=payload.checkpoint_name,
            target_sim_time=payload.target_sim_time,
            state_id=payload.state_id,
        )
    except (
        StateNotFoundError,
        CheckpointNotFoundError,
        ProfileNotFoundError,
        SimulationStateConflictError,
        ValueError,
        InvalidRewindTargetError,
    ) as exc:
        _raise_http_for_domain_error(exc)


@api_router.post(
    "/simulation/{profile_id}/checkpoints/{checkpoint_id}/branch",
    response_model=BranchStateResponse,
)
async def branch_from_checkpoint(
    profile_id: str,
    checkpoint_id: UUID,
    payload: Optional[BranchCheckpointRequest] = None,
    registry: RunnerRegistry = Depends(get_registry),
) -> BranchStateResponse:
    """Non-destructively creates a branched simulation state from an existing checkpoint."""
    runner = _require_runner(registry, profile_id)
    req = payload or BranchCheckpointRequest()

    try:
        return await runner.branch_from_checkpoint(
            checkpoint_id,
            new_state_name=req.new_state_name,
            activate=req.activate,
        )
    except (
        StateNotFoundError,
        CheckpointNotFoundError,
        ProfileNotFoundError,
        SimulationStateConflictError,
        ValueError,
        InvalidRewindTargetError,
    ) as exc:
        _raise_http_for_domain_error(exc)


@api_router.post(
    "/simulation/{profile_id}/states/branch",
    response_model=BranchStateResponse,
)
async def branch_at_time(
    profile_id: str,
    payload: BranchAtTimeRequest,
    registry: RunnerRegistry = Depends(get_registry),
) -> BranchStateResponse:
    """Non-destructively creates a checkpoint (if needed) and branches at a historical sim_time."""
    runner = _require_runner(registry, profile_id)

    try:
        return await runner.branch_at_time(
            target_sim_time=payload.target_sim_time,
            new_state_name=payload.new_state_name,
            checkpoint_name=payload.checkpoint_name,
            state_id=payload.state_id,
            activate=payload.activate,
        )
    except (
        StateNotFoundError,
        CheckpointNotFoundError,
        ProfileNotFoundError,
        SimulationStateConflictError,
        ValueError,
        InvalidRewindTargetError,
    ) as exc:
        _raise_http_for_domain_error(exc)


@api_router.get(
    "/simulation/{profile_id}/statistics",
    response_model=SimulationStatisticsResponse,
)
async def get_simulation_statistics(
    profile_id: str,
    state_id: Optional[UUID] = Query(default=None, description="Optional target state UUID"),
    sim_time: Optional[float] = Query(default=None, description="Point-in-time timestamp for replay statistics"),
    max_points: int = Query(default=500, ge=10, le=5000),
    skus: Optional[list[str]] = Query(default=None, description="Specific SKU item numbers to include (supports repeated or comma-separated)"),
    top_n: Optional[int] = Query(default=None, ge=1, le=100, description="Top-N SKU limit for large catalogs"),
    registry: RunnerRegistry = Depends(get_registry),
) -> SimulationStatisticsResponse:
    """Returns current point-in-time extended statistics alongside historical time-series data."""
    if sim_time is not None and sim_time < 0.0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="sim_time must be >= 0.0",
        )

    runner = _require_runner(registry, profile_id)

    try:
        return await runner.get_statistics(
            state_id=state_id,
            sim_time=sim_time,
            max_points=max_points,
            skus=skus,
            top_n=top_n,
        )
    except (
        StateNotFoundError,
        CheckpointNotFoundError,
        ProfileNotFoundError,
        SimulationStateConflictError,
        ValueError,
        InvalidRewindTargetError,
    ) as exc:
        _raise_http_for_domain_error(exc)


@api_router.get(
    "/simulation/{profile_id}/entities/{entity_id}",
    response_model=EntityInspectorDetail,
)
async def get_entity_detail(
    profile_id: str,
    entity_id: str,
    sim_time: Optional[float] = Query(default=None),
    registry: RunnerRegistry = Depends(get_registry),
) -> EntityInspectorDetail:
    """Returns deep entity inspection details (LU, Station, Order, or Zone)."""
    runner = _require_runner(registry, profile_id)

    try:
        return await runner.inspect_entity(entity_id=entity_id, sim_time=sim_time)
    except EntityNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Entity not found",
        )
    except StateNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))


@api_router.get(
    "/simulation/{profile_id}/zones/{zone_id}",
    response_model=ZoneDetailResponse,
)
async def get_zone_detail(
    profile_id: str,
    zone_id: str,
    sim_time: Optional[float] = Query(default=None, description="Point-in-time timestamp for historical reconstruction"),
    state_id: Optional[UUID] = Query(default=None, description="Optional target state UUID"),
    limit: Optional[int] = Query(default=None, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    search: Optional[str] = Query(default=None),
    lu_type: Optional[str] = Query(default=None),
    sku_filter: Optional[str] = Query(default=None),
    sku_limit: Optional[int] = Query(default=None, ge=1, le=500),
    sku_offset: int = Query(default=0, ge=0),
    sku_search: Optional[str] = Query(default=None),
    registry: RunnerRegistry = Depends(get_registry),
) -> ZoneDetailResponse:
    """Returns searchable, auto-paginated Zone details for one of the 5 warehouse zones."""
    if sim_time is not None and sim_time < 0.0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="sim_time must be greater than or equal to 0.0",
        )

    runner = _require_runner(registry, profile_id)

    try:
        if state_id is not None:
            await asyncio.to_thread(runner.validate_state_belongs_to_profile, state_id)
        return await runner.get_zone_detail(
            zone_id=zone_id,
            sim_time=sim_time,
            state_id=state_id,
            limit=limit,
            offset=offset,
            search=search,
            lu_type=lu_type,
            sku_filter=sku_filter,
            sku_limit=sku_limit,
            sku_offset=sku_offset,
            sku_search=sku_search,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except StateNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))


@api_router.get(
    "/simulation/{profile_id}/orders/timeline",
    response_model=OrderTimelineResponse,
)
async def get_order_timeline(
    profile_id: str,
    state_id: Optional[UUID] = Query(default=None, description="Optional target state UUID"),
    status: Optional[str] = Query(default=None, description="Filter by OrderStatus string"),
    stage: Optional[str] = Query(default=None, description="Filter by lifecycle stage (PLANNED, REPACKING, PICKING, SHIPPING, SHIPPED, BLOCKED)"),
    limit: int = Query(default=500, ge=1, le=5000),
    offset: int = Query(default=0, ge=0),
    registry: RunnerRegistry = Depends(get_registry),
) -> OrderTimelineResponse:
    """Returns all Picking Orders (PIOs) with continuous sim_time stage spans and essential summary info."""
    runner = _require_runner(registry, profile_id)

    try:
        if state_id is not None:
            await asyncio.to_thread(runner.validate_state_belongs_to_profile, state_id)
        return await runner.get_order_timeline(
            state_id=state_id,
            status=status,
            stage=stage,
            limit=limit,
            offset=offset,
        )
    except StateNotFoundError as exc:
        raise HTTPException(status_code=http_status.HTTP_404_NOT_FOUND, detail=str(exc))


@api_router.get("/simulation/{profile_id}/export", response_class=Response)
@api_router.get("/simulation/{profile_id}/export/repacking.yaml", response_class=Response)
async def export_repacking_optimization_yaml(
    profile_id: str,
    state_id: Optional[UUID] = Query(default=None, description="Optional target state UUID"),
    sim_time: Optional[float] = Query(
        default=None,
        description="Point-in-time timestamp in seconds for historical replay export",
    ),
    t_bucket_duration: float = Query(
        default=15.0,
        gt=0.0,
        description="Planning bucket duration in minutes",
    ),
    t_max: int = Query(
        default=4,
        ge=1,
        le=200,
        description="Number of discrete planning time buckets",
    ),
    safety_limit_s_lim: Optional[int] = Query(
        default=None,
        ge=1,
        description="Optional Picking Reserve soft safety limit S_lim",
    ),
    max_station_spread_z_delta: Optional[int] = Query(
        default=None,
        ge=0,
        description="Optional max active station spread Z_delta",
    ),
    solver_strategy: str = Query(
        default="MILP",
        min_length=1,
        description="Solver strategy identifier",
    ),
    time_limit_seconds: float = Query(
        default=60.0,
        gt=0.0,
        description="Solver execution timeout in seconds",
    ),
    run_id: Optional[str] = Query(
        default=None,
        description="Optional custom run_id override",
    ),
    objective_weights: Optional[list[float]] = Query(
        default=None,
        description="Optional 4 objective weights [w1, w2, w3, w4] summing to 1.0",
    ),
    w1: Optional[float] = Query(default=None, ge=0.0),
    w2: Optional[float] = Query(default=None, ge=0.0),
    w3: Optional[float] = Query(default=None, ge=0.0),
    w4: Optional[float] = Query(default=None, ge=0.0),
    alpha_1_normal_penalty: float = Query(default=0.1, gt=0.0),
    alpha_2_safety_penalty: float = Query(default=5.0, gt=0.0),
    strict_deadline_mode: bool = Query(default=False),
    demand_time_basis: Literal[
        "planned_start_time", "latest_finish_time", "planned_finish_time"
    ] = Query(default="planned_start_time"),
    include_derived_fields: bool = Query(default=False),
    only_active_items: bool = Query(default=False),
    registry: RunnerRegistry = Depends(get_registry),
) -> Response:
    """Exports the Section 5.1 discrete time-bucket repacking optimization state as a downloadable .yaml file."""
    if sim_time is not None and sim_time < 0.0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="sim_time must be >= 0.0",
        )

    individual_weights = (w1, w2, w3, w4)
    if any(w is not None for w in individual_weights):
        if any(w is None for w in individual_weights):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="All four objective weights (w1, w2, w3, w4) must be provided when specifying individual weights.",
            )
        resolved_weights: Optional[list[float]] = [
            float(w1),  # type: ignore[arg-type]
            float(w2),  # type: ignore[arg-type]
            float(w3),  # type: ignore[arg-type]
            float(w4),  # type: ignore[arg-type]
        ]
    else:
        resolved_weights = objective_weights

    runner = _require_runner(registry, profile_id)

    try:
        yaml_content, filename = await runner.export_repacking_yaml(
            state_id=state_id,
            sim_time=sim_time,
            t_bucket_duration=t_bucket_duration,
            t_max=t_max,
            safety_limit_s_lim=safety_limit_s_lim,
            max_station_spread_z_delta=max_station_spread_z_delta,
            solver_strategy=solver_strategy,
            time_limit_seconds=time_limit_seconds,
            run_id=run_id,
            objective_weights=resolved_weights,
            alpha_1_normal_penalty=alpha_1_normal_penalty,
            alpha_2_safety_penalty=alpha_2_safety_penalty,
            strict_deadline_mode=strict_deadline_mode,
            demand_time_basis=demand_time_basis,
            include_derived_fields=include_derived_fields,
            only_active_items=only_active_items,
        )
    except (
        StateNotFoundError,
        CheckpointNotFoundError,
        ProfileNotFoundError,
        SimulationStateConflictError,
        ValueError,
        InvalidRewindTargetError,
        DomainError,
    ) as exc:
        _raise_http_for_domain_error(exc)

    return Response(
        content=yaml_content,
        media_type="application/x-yaml",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )

