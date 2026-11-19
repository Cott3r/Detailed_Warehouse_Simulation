"""FastAPI REST routing and parameter validation for Digital Twin simulation endpoints."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi import status as http_status

from warehouse_sim.backend.runtime import EntityNotFoundError, RunnerRegistry
from warehouse_sim.backend.schemas import (
    EntityInspectorDetail,
    GenerateOrdersRequest,
    GenerateOrdersResponse,
    LoadProfileRequest,
    OrderTimelineResponse,
    PIOConfigResponse,
    ProfileWithStatesDTO,
    SimulationControlRequest,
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
    """Loads a warehouse configuration and either creates a new state or resumes an existing one."""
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

    async with runner.lock:
        try:
            if payload.state_id is not None:
                await asyncio.to_thread(runner.manager.resume_state, payload.state_id)
            else:
                new_name = payload.new_state_name or f"{payload.profile_name}_{int(time.time())}"
                await asyncio.to_thread(
                    runner.manager.create_state,
                    profile_name=payload.profile_name,
                    state_name=new_name,
                )
            return await asyncio.to_thread(runner.manager.get_snapshot)
        except (StateNotFoundError, ProfileNotFoundError) as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
        except SimulationStateConflictError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))


@api_router.post(
    "/simulation/{profile_id}/control",
    response_model=WarehouseSnapshotPayload,
)
async def control_simulation(
    profile_id: str,
    payload: SimulationControlRequest,
    registry: RunnerRegistry = Depends(get_registry),
) -> WarehouseSnapshotPayload:
    """Dispatches lifecycle, stepping, saving, speed, and rewind commands to the profile simulation."""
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
        )
    except SimulationStateConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    except (ValueError, InvalidRewindTargetError) as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    except (StateNotFoundError, CheckpointNotFoundError, ProfileNotFoundError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))


@api_router.get(
    "/simulation/{profile_id}/orders/config",
    response_model=PIOConfigResponse,
)
async def get_orders_config(
    profile_id: str,
    registry: RunnerRegistry = Depends(get_registry),
) -> PIOConfigResponse:
    """Returns the live PIO generation configuration, wave queue state, and SKU catalog."""
    runner = registry.get_runner(profile_id)
    if runner is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Profile runner '{profile_id}' not found.",
        )

    try:
        dto = await runner.get_pio_config()
        return PIOConfigResponse.from_dto(profile_id=runner.profile_name, dto=dto)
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

    runner = registry.get_runner(profile_id)
    if runner is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Profile runner '{profile_id}' not found.",
        )

    mode = "REPLAY" if sim_time is not None else "LIVE"
    try:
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
    registry: RunnerRegistry = Depends(get_registry),
) -> TimelineResponse:
    """Returns timeline time-series metrics and event markers for the replay slider."""
    runner = registry.get_runner(profile_id)
    if runner is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Profile runner '{profile_id}' not found.",
        )

    try:
        return await asyncio.to_thread(
            runner.manager.get_timeline,
            state_id=state_id,
            max_points=max_points,
        )
    except StateNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))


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
    runner = registry.get_runner(profile_id)
    if runner is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Profile runner '{profile_id}' not found.",
        )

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
    registry: RunnerRegistry = Depends(get_registry),
) -> ZoneDetailResponse:
    """Returns uncapped Zone details (SKUs, Pallets, Trays, Workers, Robots, Stations) for one of the 5 warehouse zones."""
    if sim_time is not None and sim_time < 0.0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="sim_time must be greater than or equal to 0.0",
        )

    runner = registry.get_runner(profile_id)
    if runner is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Profile runner '{profile_id}' not found.",
        )

    try:
        return await runner.get_zone_detail(
            zone_id=zone_id,
            sim_time=sim_time,
            state_id=state_id,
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
    runner = registry.get_runner(profile_id)
    if runner is None:
        raise HTTPException(
            status_code=http_status.HTTP_404_NOT_FOUND,
            detail=f"Profile runner '{profile_id}' not found.",
        )

    try:
        return await runner.get_order_timeline(
            state_id=state_id,
            status=status,
            stage=stage,
            limit=limit,
            offset=offset,
        )
    except StateNotFoundError as exc:
        raise HTTPException(status_code=http_status.HTTP_404_NOT_FOUND, detail=str(exc))

