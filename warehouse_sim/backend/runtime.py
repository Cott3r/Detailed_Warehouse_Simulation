"""Runtime manager, execution coordinator, and deep entity inspection for FastAPI."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import logging
from pathlib import Path
import re
import time
from typing import Any, Literal, Optional, Sequence
from uuid import UUID

from sqlmodel import select
from starlette.websockets import WebSocket

from warehouse_sim.backend.schemas import (
    BranchStateResponse,
    CheckpointResponse,
    CheckpointSummaryDTO,
    DemandTimeBasis,
    EntityInspectorDetail,
    OrderTimelineResponse,
    ProfileWithStatesDTO,
    SavedStateItem,
    SimulationStatisticsResponse,
    WarehouseSnapshotPayload,
    ZoneDetailResponse,
)
from warehouse_sim.src.config_schema import (
    ExactOrderSpec,
    load_warehouse_config,
    yaml_safe_dump_fast,
    yaml_safe_load_fast,
)
from warehouse_sim.src.database import DatabaseManager
from warehouse_sim.src.models import (
    DomainError,
    Item,
    LoadingAid,
    LoadingUnit,
    LoadingUnitCubature,
    LoadingUnitItem,
    MovementLog,
    PackagingVersion,
    PickingOrder,
    PickingOrderLine,
    RepackingOrder,
    RepackingStation,
    SimulationCheckpoint,
    SimulationProfile,
    SimulationRunStatus,
    SimulationState,
    StorageArea,
    StorageAreaType,
    TransportOrder,
)
from warehouse_sim.src.services.sim_service import (
    CatalogSearchResultDTO,
    CheckpointNotFoundError,
    PIOConfigSnapshot,
    ProfileNotFoundError,
    SimulationManager,
    SimulationStateConflictError,
    StateNotFoundError,
    _checkpoint_to_summary_dto,
    normalize_db_url,
)

logger = logging.getLogger(__name__)

# =============================================================================
# Custom Domain Exceptions
# =============================================================================


class EntityNotFoundError(DomainError):
    """Raised when an inspected entity cannot be resolved in the active state."""


# =============================================================================
# WebSocket Session & Profile Runner
# =============================================================================


@dataclass
class ClientSession:
    """Tracks state and playback mode for an active WebSocket client connection."""

    ws: WebSocket
    mode: Literal["LIVE", "REPLAY"] = "LIVE"
    replay_sim_time: Optional[float] = None


class ProfileRunner:
    """Manages active simulation lifecycle, thread synchronization, and WebSocket clients for a warehouse profile."""

    def __init__(self, profile_name: str, manager: SimulationManager) -> None:
        self.profile_name = profile_name
        self.manager = manager
        self.lock = asyncio.Lock()
        self.ws_clients: set[WebSocket] = set()
        self.sessions: dict[WebSocket, ClientSession] = {}
        self.broadcaster_task: Optional[asyncio.Task] = None
        self.last_broadcast_state_id: Optional[UUID] = None
        self.last_broadcast_sim_time: Optional[float] = None
        self.last_broadcast_status: Optional[SimulationRunStatus] = None
        self.last_broadcast_speed: Optional[float] = None

    def _reset_replay_sessions(self) -> None:
        """Resets any active WebSocket sessions in REPLAY mode back to LIVE."""
        for session in self.sessions.values():
            session.mode = "LIVE"
            session.replay_sim_time = None

    async def _finalize_state_switch(self, snapshot: WarehouseSnapshotPayload) -> None:
        """Resets stale REPLAY sessions and broadcasts the newly activated state snapshot."""
        self._reset_replay_sessions()
        self.last_broadcast_state_id = None
        await self.broadcast_snapshot(snapshot)

    def validate_state_belongs_to_profile(self, state_id: UUID) -> SimulationState:
        """Ensures state_id exists, is not a checkpoint snapshot, and belongs to this profile."""
        with self.manager.db.unit_of_work() as uow:
            state = uow.states.get_by_id(state_id)
            if state is None or state.is_checkpoint_snapshot:
                raise StateNotFoundError(
                    f"State '{state_id}' not found for profile '{self.profile_name}'."
                )
            profile = uow.profiles.get_by_id(state.profile_id)
            if profile is None or profile.profile_name != self.profile_name:
                raise StateNotFoundError(
                    f"State '{state_id}' not found for profile '{self.profile_name}'."
                )
            return state

    def validate_checkpoint_belongs_to_profile(
        self, checkpoint_id: UUID
    ) -> SimulationCheckpoint:
        """Ensures checkpoint_id exists on a non-snapshot state belonging to this profile."""
        with self.manager.db.unit_of_work() as uow:
            ckpt = uow.states.get_checkpoint(checkpoint_id)
            if ckpt is None:
                raise CheckpointNotFoundError(
                    f"Checkpoint '{checkpoint_id}' not found for profile '{self.profile_name}'."
                )
            src_state = uow.states.get_by_id(ckpt.active_state_id)
            if src_state is None or src_state.is_checkpoint_snapshot:
                raise CheckpointNotFoundError(
                    f"Checkpoint '{checkpoint_id}' not found for profile '{self.profile_name}'."
                )
            profile = uow.profiles.get_by_id(src_state.profile_id)
            if profile is None or profile.profile_name != self.profile_name:
                raise CheckpointNotFoundError(
                    f"Checkpoint '{checkpoint_id}' not found for profile '{self.profile_name}'."
                )
            return ckpt

    def add_session(self, session: ClientSession) -> None:
        """Registers a client session and starts the broadcaster if not running."""
        self.sessions[session.ws] = session
        self.ws_clients.add(session.ws)
        self.ensure_broadcaster()

    def remove_session(self, ws: WebSocket) -> None:
        """Removes a client session and stops broadcaster if no clients remain."""
        self.sessions.pop(ws, None)
        self.ws_clients.discard(ws)
        if not self.sessions:
            self.stop_broadcaster()

    def ensure_broadcaster(self) -> None:
        """Starts the ~30 Hz broadcaster background task if not already running."""
        if self.broadcaster_task is None or self.broadcaster_task.done():
            try:
                loop = asyncio.get_running_loop()
                self.broadcaster_task = loop.create_task(self._broadcaster_loop())
            except RuntimeError:
                pass

    def stop_broadcaster(self) -> None:
        """Cancels and clears the broadcaster background task."""
        if self.broadcaster_task and not self.broadcaster_task.done():
            self.broadcaster_task.cancel()
        self.broadcaster_task = None

    async def broadcast_snapshot(self, snapshot: WarehouseSnapshotPayload) -> None:
        """Broadcasts snapshot to all connected LIVE clients with backpressure timeout."""
        live_sessions = [s for s in list(self.sessions.values()) if s.mode == "LIVE"]
        if not live_sessions:
            return

        self.last_broadcast_state_id = snapshot.state_id
        self.last_broadcast_sim_time = snapshot.sim_time
        self.last_broadcast_status = snapshot.run_status
        self.last_broadcast_speed = snapshot.speed_multiplier

        json_payload = snapshot.model_dump_json()
        dead_clients: list[WebSocket] = []

        async def send_to_session(session: ClientSession) -> None:
            try:
                await asyncio.wait_for(session.ws.send_text(json_payload), timeout=0.1)
            except asyncio.TimeoutError:
                pass
            except Exception:
                dead_clients.append(session.ws)

        await asyncio.gather(*(send_to_session(s) for s in live_sessions), return_exceptions=True)
        for ws in dead_clients:
            self.remove_session(ws)

    async def _broadcaster_loop(self) -> None:
        """Periodic ~30 Hz loop broadcasting simulation state to LIVE WebSocket clients."""
        interval = 1.0 / 30.0  # ~0.0333s
        next_tick = time.perf_counter() + interval
        while True:
            try:
                sleep_time = next_tick - time.perf_counter()
                if sleep_time > 0.0:
                    await asyncio.sleep(sleep_time)
                else:
                    await asyncio.sleep(0.001)

                if self.lock.locked():
                    next_tick = time.perf_counter() + interval
                    continue

                live_sessions = [s for s in list(self.sessions.values()) if s.mode == "LIVE"]
                if not live_sessions:
                    next_tick = time.perf_counter() + interval
                    continue

                if self.manager._active_state_id is None:
                    next_tick = time.perf_counter() + interval
                    continue

                snapshot = self.manager._cached_snapshot
                if snapshot is None:
                    snapshot = await asyncio.to_thread(self.manager.get_snapshot, mode="LIVE")

                is_paused = (snapshot.run_status != SimulationRunStatus.RUNNING)
                if (
                    is_paused
                    and snapshot.state_id == self.last_broadcast_state_id
                    and snapshot.sim_time == self.last_broadcast_sim_time
                    and snapshot.run_status == self.last_broadcast_status
                    and snapshot.speed_multiplier == self.last_broadcast_speed
                ):
                    next_tick = time.perf_counter() + interval
                    continue

                self.last_broadcast_state_id = snapshot.state_id
                self.last_broadcast_sim_time = snapshot.sim_time
                self.last_broadcast_status = snapshot.run_status
                self.last_broadcast_speed = snapshot.speed_multiplier

                json_payload = snapshot.model_dump_json()
                dead_clients: list[WebSocket] = []

                async def send_to_session(session: ClientSession) -> None:
                    try:
                        await asyncio.wait_for(session.ws.send_text(json_payload), timeout=0.1)
                    except asyncio.TimeoutError:
                        pass
                    except Exception:
                        dead_clients.append(session.ws)

                await asyncio.gather(*(send_to_session(s) for s in live_sessions), return_exceptions=True)
                for ws in dead_clients:
                    self.remove_session(ws)

                now = time.perf_counter()
                next_tick = max(now, next_tick + interval)

            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning("Error in broadcaster loop for %s: %s", self.profile_name, exc)
                next_tick = time.perf_counter() + interval

    async def load_state(
        self,
        *,
        state_id: Optional[UUID] = None,
        checkpoint_id: Optional[UUID] = None,
        new_state_name: Optional[str] = None,
        create_new: bool = False,
        master_seed: Optional[int] = None,
    ) -> WarehouseSnapshotPayload:
        """Loads an existing state, branches from a checkpoint, or creates a new t=0 state."""
        if state_id is not None and checkpoint_id is not None:
            raise ValueError("Cannot specify both state_id and checkpoint_id.")
        if create_new and (state_id is not None or checkpoint_id is not None):
            raise ValueError(
                "Cannot specify create_new=True together with state_id or checkpoint_id."
            )

        async with self.lock:
            if checkpoint_id is not None:
                await asyncio.to_thread(
                    self.validate_checkpoint_belongs_to_profile, checkpoint_id
                )
                await asyncio.to_thread(
                    self.manager.branch_from_checkpoint,
                    checkpoint_id,
                    new_state_name=new_state_name,
                    activate=True,
                )
            elif state_id is not None:
                await asyncio.to_thread(self.validate_state_belongs_to_profile, state_id)
                await asyncio.to_thread(self.manager.resume_state, state_id)
            else:
                resolved_name = new_state_name or f"{self.profile_name}_{int(time.time())}"
                await asyncio.to_thread(
                    self.manager.create_state,
                    profile_name=self.profile_name,
                    state_name=resolved_name,
                    master_seed=master_seed,
                )

            snapshot = await asyncio.to_thread(self.manager.get_snapshot)
            await self._finalize_state_switch(snapshot)
            return snapshot

    async def list_checkpoints(
        self, state_id: Optional[UUID] = None
    ) -> list[CheckpointSummaryDTO]:
        """Lists all checkpoints for the active state or a validated profile state."""
        if state_id is not None:
            await asyncio.to_thread(self.validate_state_belongs_to_profile, state_id)
        return await asyncio.to_thread(self.manager.list_checkpoints, state_id)

    async def save_checkpoint(
        self,
        *,
        checkpoint_name: Optional[str] = None,
        target_sim_time: Optional[float] = None,
        state_id: Optional[UUID] = None,
    ) -> CheckpointResponse:
        """Saves a MANUAL checkpoint at live or historical sim_time without resetting REPLAY sessions."""
        async with self.lock:
            if state_id is not None:
                await asyncio.to_thread(self.validate_state_belongs_to_profile, state_id)
            ckpt = await asyncio.to_thread(
                self.manager.save_state,
                checkpoint_name=checkpoint_name,
                target_sim_time=target_sim_time,
                state_id=state_id,
            )
            snapshot = await asyncio.to_thread(
                self.manager.get_snapshot,
                state_id=ckpt.active_state_id,
                mode="LIVE",
            )
            if ckpt.active_state_id == self.manager._active_state_id:
                await self.broadcast_snapshot(snapshot)
            return CheckpointResponse(checkpoint=ckpt, snapshot=snapshot)

    async def branch_from_checkpoint(
        self,
        checkpoint_id: UUID,
        *,
        new_state_name: Optional[str] = None,
        activate: bool = True,
    ) -> BranchStateResponse:
        """Non-destructively creates a branched state from an existing checkpoint on this profile."""
        async with self.lock:
            await asyncio.to_thread(
                self.validate_checkpoint_belongs_to_profile, checkpoint_id
            )
            branched_dto = await asyncio.to_thread(
                self.manager.branch_from_checkpoint,
                checkpoint_id,
                new_state_name=new_state_name,
                activate=activate,
            )
            snapshot = await asyncio.to_thread(
                self.manager.get_snapshot,
                state_id=branched_dto.state_id,
                mode="LIVE",
            )
            if activate:
                await self._finalize_state_switch(snapshot)
            return BranchStateResponse(
                state=branched_dto,
                source_checkpoint_id=checkpoint_id,
                snapshot=snapshot,
            )

    async def branch_at_time(
        self,
        *,
        target_sim_time: float,
        new_state_name: Optional[str] = None,
        checkpoint_name: Optional[str] = None,
        state_id: Optional[UUID] = None,
        activate: bool = True,
    ) -> BranchStateResponse:
        """Non-destructively creates a branched state at an arbitrary historical simulation time."""
        async with self.lock:
            if state_id is not None:
                await asyncio.to_thread(self.validate_state_belongs_to_profile, state_id)
            branched_dto = await asyncio.to_thread(
                self.manager.branch_at_time,
                target_sim_time,
                new_state_name=new_state_name,
                checkpoint_name=checkpoint_name,
                state_id=state_id,
                activate=activate,
            )
            snapshot = await asyncio.to_thread(
                self.manager.get_snapshot,
                state_id=branched_dto.state_id,
                mode="LIVE",
            )
            if activate:
                await self._finalize_state_switch(snapshot)
            assert branched_dto.parent_checkpoint_id is not None
            return BranchStateResponse(
                state=branched_dto,
                source_checkpoint_id=branched_dto.parent_checkpoint_id,
                snapshot=snapshot,
            )

    async def get_statistics(
        self,
        *,
        state_id: Optional[UUID] = None,
        sim_time: Optional[float] = None,
        max_points: int = 500,
        skus: Optional[list[str]] = None,
        top_n: Optional[int] = None,
    ) -> SimulationStatisticsResponse:
        """Returns current point-in-time extended statistics alongside historical time-series data."""
        if state_id is not None:
            await asyncio.to_thread(self.validate_state_belongs_to_profile, state_id)
        stats_dto = await asyncio.to_thread(
            self.manager.get_extended_statistics,
            state_id=state_id,
            sim_time=sim_time,
            max_points=max_points,
            skus=skus,
            top_n=top_n,
        )
        return SimulationStatisticsResponse(
            profile_id=self.profile_name,
            state_id=stats_dto.state_id,
            sim_time=stats_dto.sim_time,
            mode=stats_dto.mode,
            current=stats_dto.current,
            min_sim_time=stats_dto.timeline.min_sim_time,
            max_sim_time=stats_dto.timeline.max_sim_time,
            series=stats_dto.timeline.series,
            markers=stats_dto.timeline.markers,
            catalog_sku_count=stats_dto.catalog_sku_count,
            hb_active_sku_count=stats_dto.hb_active_sku_count,
            scp_active_sku_count=stats_dto.scp_active_sku_count,
            is_truncated=stats_dto.is_truncated,
        )

    async def execute_control(
        self,
        action: str,
        speed: Optional[float] = None,
        step_seconds: Optional[float] = None,
        checkpoint_name: Optional[str] = None,
        target_sim_time: Optional[float] = None,
        checkpoint_id: Optional[UUID] = None,
        new_state_name: Optional[str] = None,
    ) -> WarehouseSnapshotPayload:
        """Dispatches simulation lifecycle commands to SimulationManager via worker threads."""
        async with self.lock:
            if action == "start":
                await asyncio.to_thread(self.manager.start)
            elif action == "pause":
                await asyncio.to_thread(self.manager.pause)
            elif action == "resume":
                await asyncio.to_thread(self.manager.resume)
            elif action == "step":
                delta = step_seconds if step_seconds is not None else 10.0
                await asyncio.to_thread(self.manager.step, delta)
            elif action == "set_speed":
                if speed is None:
                    raise ValueError("Speed parameter is required for 'set_speed' action.")
                await asyncio.to_thread(self.manager.set_speed, speed)
            elif action == "save_state":
                await asyncio.to_thread(
                    self.manager.save_state,
                    checkpoint_name=checkpoint_name,
                    target_sim_time=target_sim_time,
                )
            elif action == "rewind":
                if target_sim_time is None:
                    raise ValueError("target_sim_time parameter is required for 'rewind' action.")
                await asyncio.to_thread(self.manager.rewind_to_time, target_sim_time)
            elif action == "restart":
                await asyncio.to_thread(self.manager.restart_state)
            elif action == "branch":
                if (checkpoint_id is None and target_sim_time is None) or (
                    checkpoint_id is not None and target_sim_time is not None
                ):
                    raise ValueError(
                        "Exactly one of 'checkpoint_id' or 'target_sim_time' must be provided for 'branch' action."
                    )
                if checkpoint_id is not None:
                    await asyncio.to_thread(
                        self.validate_checkpoint_belongs_to_profile, checkpoint_id
                    )
                    await asyncio.to_thread(
                        self.manager.branch_from_checkpoint,
                        checkpoint_id,
                        new_state_name=new_state_name,
                        activate=True,
                    )
                else:
                    assert target_sim_time is not None
                    await asyncio.to_thread(
                        self.manager.branch_at_time,
                        target_sim_time,
                        new_state_name=new_state_name,
                        checkpoint_name=checkpoint_name,
                        activate=True,
                    )
            else:
                raise ValueError(f"Unknown control action '{action}'.")

            if action in ("rewind", "restart", "branch"):
                snapshot = await asyncio.to_thread(self.manager.get_snapshot)
                await self._finalize_state_switch(snapshot)
                return snapshot

            return await asyncio.to_thread(self.manager.get_snapshot)

    async def get_pio_config(
        self,
        include_catalog: Optional[bool] = None,
        catalog_preview_limit: int = 50,
    ) -> PIOConfigSnapshot:
        """Returns the live PIO generator configuration, queue cursor, and bounded catalog metadata."""
        async with self.lock:
            return await asyncio.to_thread(
                self.manager.get_pio_config,
                include_catalog=include_catalog,
                catalog_preview_limit=catalog_preview_limit,
            )

    async def search_catalog(
        self,
        q: Optional[str] = None,
        abc_class: Optional[Literal["A", "B", "C"]] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> CatalogSearchResultDTO:
        """Searches and paginates the active SKU catalog via worker thread."""
        async with self.lock:
            return await asyncio.to_thread(
                self.manager.search_catalog,
                q=q,
                abc_class=abc_class,
                limit=limit,
                offset=offset,
            )

    async def update_pio_config(
        self,
        updates: dict[str, Any],
        reset_exact_wave_cursor: Optional[bool] = None,
        reschedule_pending_wave: bool = True,
    ) -> tuple[PIOConfigSnapshot, WarehouseSnapshotPayload]:
        """Updates live PIO generator configuration and broadcasts refreshed snapshot to LIVE clients."""
        async with self.lock:
            config_snapshot = await asyncio.to_thread(
                self.manager.update_pio_config,
                updates,
                reset_exact_wave_cursor=reset_exact_wave_cursor,
                reschedule_pending_wave=reschedule_pending_wave,
            )
            snapshot = await asyncio.to_thread(self.manager.get_snapshot)
            await self.broadcast_snapshot(snapshot)
            return config_snapshot, snapshot

    async def trigger_pio_batch(
        self,
        count: Optional[int] = None,
        avg_items_needed: Optional[float] = None,
        simultaneous_items_picked: Optional[int] = None,
        avg_cases_per_item: Optional[float] = None,
        mode: Optional[Literal["statistical", "exact"]] = None,
        strategy_name: Optional[str] = None,
        sku_count_distribution: Optional[Literal["POISSON", "NORMAL", "FIXED"]] = None,
        cases_per_item_distribution: Optional[
            Literal["POISSON", "NORMAL", "UNIFORM", "FIXED"]
        ] = None,
        planned_start_lead_time_s: Optional[float] = None,
        staging_slack_time_s: Optional[float] = None,
        exact_orders: Optional[Sequence[ExactOrderSpec | dict[str, Any]]] = None,
        max_concurrent_orders: Optional[int] = None,
        stagger_gap_s: Optional[float] = None,
    ) -> tuple[list[str], WarehouseSnapshotPayload]:
        """Dispatches dynamic order generation to SimulationManager and broadcasts updated snapshot."""
        async with self.lock:
            orders = await asyncio.to_thread(
                self.manager.trigger_pio_batch,
                count=count,
                avg_items_needed=avg_items_needed,
                simultaneous_items_picked=simultaneous_items_picked,
                avg_cases_per_item=avg_cases_per_item,
                mode=mode,
                strategy_name=strategy_name,
                sku_count_distribution=sku_count_distribution,
                cases_per_item_distribution=cases_per_item_distribution,
                planned_start_lead_time_s=planned_start_lead_time_s,
                staging_slack_time_s=staging_slack_time_s,
                exact_orders=exact_orders,
                max_concurrent_orders=max_concurrent_orders,
                stagger_gap_s=stagger_gap_s,
            )
            pio_numbers = [o.pio_number for o in orders]
            snapshot = await asyncio.to_thread(self.manager.get_snapshot)
            await self.broadcast_snapshot(snapshot)
            return pio_numbers, snapshot

    async def inspect_entity(
        self, entity_id: str, sim_time: Optional[float] = None
    ) -> EntityInspectorDetail:
        """Resolves deep inspection metadata for Loading Units, Stations, Orders, or Zones."""
        return await asyncio.to_thread(self._inspect_entity_sync, entity_id, sim_time)

    async def get_zone_detail(
        self,
        zone_id: str,
        sim_time: Optional[float] = None,
        state_id: Optional[UUID] = None,
        limit: Optional[int] = None,
        offset: int = 0,
        search: Optional[str] = None,
        lu_type: Optional[str] = None,
        sku_filter: Optional[str] = None,
        sku_limit: Optional[int] = None,
        sku_offset: int = 0,
        sku_search: Optional[str] = None,
    ) -> ZoneDetailResponse:
        """Returns searchable, auto-paginated Zone details for one of the 5 warehouse zones."""
        return await asyncio.to_thread(
            self.manager.get_zone_detail,
            zone_id=zone_id,
            state_id=state_id,
            sim_time=sim_time,
            limit=limit,
            offset=offset,
            search=search,
            lu_type=lu_type,
            sku_filter=sku_filter,
            sku_limit=sku_limit,
            sku_offset=sku_offset,
            sku_search=sku_search,
        )

    async def get_order_timeline(
        self,
        state_id: Optional[UUID] = None,
        status: Optional[str] = None,
        stage: Optional[str] = None,
        limit: int = 500,
        offset: int = 0,
    ) -> OrderTimelineResponse:
        """Returns all Picking Orders (PIOs) with continuous sim_time stage spans."""
        return await asyncio.to_thread(
            self.manager.get_order_timeline,
            state_id=state_id,
            status=status,
            stage=stage,
            limit=limit,
            offset=offset,
        )

    def _export_repacking_yaml_sync(
        self,
        *,
        state_id: Optional[UUID] = None,
        sim_time: Optional[float] = None,
        t_bucket_duration: float = 15.0,
        t_max: int = 4,
        safety_limit_s_lim: Optional[int] = None,
        max_station_spread_z_delta: Optional[int] = None,
        solver_strategy: str = "MILP",
        time_limit_seconds: float = 60.0,
        run_id: Optional[str] = None,
        objective_weights: Optional[Sequence[float]] = None,
        alpha_1_normal_penalty: float = 0.1,
        alpha_2_safety_penalty: float = 5.0,
        strict_deadline_mode: bool = False,
        demand_time_basis: DemandTimeBasis = "planned_start_time",
        include_derived_fields: bool = False,
        only_active_items: bool = False,
    ) -> tuple[str, str]:
        """Builds Section 5.1 inbound payload, serializes to YAML, and generates a clean filename."""
        payload = self.manager.build_repacking_optimization_inbound(
            state_id=state_id,
            sim_time=sim_time,
            t_bucket_duration=t_bucket_duration,
            t_max=t_max,
            safety_limit_s_lim=safety_limit_s_lim,
            max_station_spread_z_delta=max_station_spread_z_delta,
            solver_strategy=solver_strategy,
            time_limit_seconds=time_limit_seconds,
            run_id=run_id,
            objective_weights=objective_weights,
            alpha_1_normal_penalty=alpha_1_normal_penalty,
            alpha_2_safety_penalty=alpha_2_safety_penalty,
            strict_deadline_mode=strict_deadline_mode,
            demand_time_basis=demand_time_basis,
            include_derived_fields=include_derived_fields,
            only_active_items=only_active_items,
        )
        yaml_content = yaml_safe_dump_fast(payload, sort_keys=False)
        raw_run_id = str(payload.get("run_metadata", {}).get("run_id") or self.profile_name)
        safe_run_id = re.sub(r"[^A-Za-z0-9_-]+", "_", raw_run_id).strip("_") or self.profile_name
        filename = f"{safe_run_id}.yaml"
        return yaml_content, filename

    async def export_repacking_yaml(
        self,
        *,
        state_id: Optional[UUID] = None,
        sim_time: Optional[float] = None,
        t_bucket_duration: float = 15.0,
        t_max: int = 4,
        safety_limit_s_lim: Optional[int] = None,
        max_station_spread_z_delta: Optional[int] = None,
        solver_strategy: str = "MILP",
        time_limit_seconds: float = 60.0,
        run_id: Optional[str] = None,
        objective_weights: Optional[Sequence[float]] = None,
        alpha_1_normal_penalty: float = 0.1,
        alpha_2_safety_penalty: float = 5.0,
        strict_deadline_mode: bool = False,
        demand_time_basis: DemandTimeBasis = "planned_start_time",
        include_derived_fields: bool = False,
        only_active_items: bool = False,
    ) -> tuple[str, str]:
        """Validates state ownership and generates Section 5.1 repacking optimization YAML off the event loop."""
        if state_id is not None:
            await asyncio.to_thread(self.validate_state_belongs_to_profile, state_id)
        return await asyncio.to_thread(
            self._export_repacking_yaml_sync,
            state_id=state_id,
            sim_time=sim_time,
            t_bucket_duration=t_bucket_duration,
            t_max=t_max,
            safety_limit_s_lim=safety_limit_s_lim,
            max_station_spread_z_delta=max_station_spread_z_delta,
            solver_strategy=solver_strategy,
            time_limit_seconds=time_limit_seconds,
            run_id=run_id,
            objective_weights=objective_weights,
            alpha_1_normal_penalty=alpha_1_normal_penalty,
            alpha_2_safety_penalty=alpha_2_safety_penalty,
            strict_deadline_mode=strict_deadline_mode,
            demand_time_basis=demand_time_basis,
            include_derived_fields=include_derived_fields,
            only_active_items=only_active_items,
        )

    def _inspect_entity_sync(
        self, entity_id: str, sim_time: Optional[float] = None
    ) -> EntityInspectorDetail:
        state_id = self.manager._active_state_id
        if state_id is None:
            raise StateNotFoundError("No active state initialized.")

        parsed_uuid: Optional[UUID] = None
        try:
            parsed_uuid = UUID(entity_id)
        except (ValueError, AttributeError):
            parsed_uuid = None

        with self.manager.db.unit_of_work() as uow:
            # 1. LoadingUnit (UUID or lu_barcode)
            lu: Optional[LoadingUnit] = None
            if parsed_uuid is not None:
                lu = uow.session.exec(
                    select(LoadingUnit).where(
                        LoadingUnit.state_id == state_id, LoadingUnit.id == parsed_uuid
                    )
                ).first()
            if not lu:
                lu = uow.session.exec(
                    select(LoadingUnit).where(
                        LoadingUnit.state_id == state_id, LoadingUnit.lu_barcode == entity_id
                    )
                ).first()

            if lu is not None:
                loading_aid = uow.session.get(LoadingAid, lu.loading_aid_id)
                cubature = uow.session.get(LoadingUnitCubature, lu.cubature_id)
                items_lines = uow.session.exec(
                    select(LoadingUnitItem).where(LoadingUnitItem.lu_id == lu.id)
                ).all()

                items_list: list[dict[str, Any]] = []
                primary_pkv: Optional[PackagingVersion] = None
                primary_item: Optional[Item] = None
                for line in items_lines:
                    item_obj = uow.session.get(Item, line.item_id)
                    pkv_obj = uow.session.get(PackagingVersion, line.pkv_id)
                    if primary_pkv is None and pkv_obj is not None:
                        primary_pkv = pkv_obj
                        primary_item = item_obj
                    items_list.append(
                        {
                            "item_id": str(line.item_id),
                            "item_number": item_obj.item_number if item_obj else "UNKNOWN",
                            "description": item_obj.description if item_obj and item_obj.description else (item_obj.name if item_obj else ""),
                            "pkv_id": str(line.pkv_id),
                            "pkv_code": pkv_obj.version_code if pkv_obj else "UNKNOWN",
                            "case_quantity": line.case_quantity,
                            "layer_quantity": line.layer_quantity,
                        }
                    )

                pkv_dict = (
                    {
                        "pkv_code": primary_pkv.version_code,
                        "description": primary_item.description if primary_item and primary_item.description else (primary_item.name if primary_item else ""),
                        "cases_per_layer": primary_pkv.cases_per_layer,
                        "layers_per_pallet": primary_pkv.layers_per_pallet,
                        "total_cases_per_pallet": primary_pkv.cases_per_pallet,
                        "case_weight_kg": primary_item.weight_kg_per_case if primary_item else 0.0,
                        "case_length_m": primary_pkv.case_length_m,
                        "case_width_m": primary_pkv.case_width_m,
                        "case_height_m": primary_pkv.case_height_m,
                        "case_volume_m3": primary_pkv.case_volume_m3,
                    }
                    if primary_pkv
                    else None
                )

                cub_dict = (
                    {
                        "cubature_code": cubature.name,
                        "description": cubature.name,
                        "max_load_volume_m3": cubature.max_load_volume_m3,
                        "max_total_volume_m3": cubature.max_total_volume_m3,
                        "max_weight_kg": cubature.max_weight_kg,
                        "current_load_volume_m3": lu.current_load_volume_m3,
                        "current_total_volume_m3": lu.current_total_volume_m3,
                    }
                    if cubature
                    else None
                )

                order_lineage = None
                if lu.allocated_to_order_id is not None:
                    pio = uow.session.get(PickingOrder, lu.allocated_to_order_id)
                    if pio is not None:
                        order_lineage = {
                            "order_type": "PIO",
                            "order_id": str(pio.id),
                            "order_number": pio.pio_number,
                            "status": pio.status.value,
                        }
                    else:
                        rpo = uow.session.get(RepackingOrder, lu.allocated_to_order_id)
                        if rpo is not None:
                            order_lineage = {
                                "order_type": "RPO",
                                "order_id": str(rpo.id),
                                "order_number": rpo.rpo_number,
                                "status": rpo.status.value,
                            }

                status_str = (
                    lu.current_area_type.value
                    if lu.current_area_type
                    else ("IN_TRANSIT" if lu.in_transit_tpo_id else "AT_STATION")
                )

                general_info: dict[str, Any] = {
                    "barcode": lu.lu_barcode,
                    "loading_aid_name": loading_aid.code if loading_aid else None,
                    "loading_aid_type": loading_aid.aid_type.value if loading_aid else None,
                    "current_area": lu.current_area_type.value if lu.current_area_type else None,
                    "current_station_id": str(lu.current_station_id) if lu.current_station_id else None,
                    "in_transit_tpo_id": str(lu.in_transit_tpo_id) if lu.in_transit_tpo_id else None,
                    "is_homogeneous": lu.is_homogeneous,
                    "is_robot_compatible": lu.is_robot_compatible,
                    "allocated_to_order_id": str(lu.allocated_to_order_id) if lu.allocated_to_order_id else None,
                }

                if sim_time is not None:
                    mv_log = uow.session.exec(
                        select(MovementLog).where(
                            MovementLog.state_id == state_id,
                            MovementLog.lu_barcode == lu.lu_barcode,
                            MovementLog.enter_sim_time <= sim_time,
                            (MovementLog.exit_sim_time == None) | (MovementLog.exit_sim_time >= sim_time),  # noqa: E711
                        )
                    ).first()
                    if mv_log is not None:
                        general_info["sim_time"] = sim_time
                        general_info["location_or_source"] = mv_log.location_or_source
                        general_info["target_location"] = mv_log.target_location
                        general_info["state_type"] = mv_log.state_type.value
                        if mv_log.corridor_id:
                            general_info["corridor_id"] = mv_log.corridor_id.value

                return EntityInspectorDetail(
                    entity_id=str(lu.id),
                    entity_type="LU",
                    name=lu.lu_barcode,
                    status=status_str,
                    general_info=general_info,
                    packaging_version=pkv_dict,
                    cubature=cub_dict,
                    order_lineage=order_lineage,
                    items=items_list,
                    raw_data=lu.model_dump(mode="json"),
                )

            # 2. RepackingStation (UUID or station_code)
            sta: Optional[RepackingStation] = None
            if parsed_uuid is not None:
                sta = uow.session.exec(
                    select(RepackingStation).where(
                        RepackingStation.state_id == state_id, RepackingStation.id == parsed_uuid
                    )
                ).first()
            if not sta:
                sta = uow.session.exec(
                    select(RepackingStation).where(
                        RepackingStation.state_id == state_id, RepackingStation.station_code == entity_id
                    )
                ).first()

            if sta is not None:
                lu_at_st = uow.session.exec(
                    select(LoadingUnit).where(
                        LoadingUnit.state_id == state_id,
                        LoadingUnit.current_station_id == sta.id,
                    )
                ).first()

                general_info = {
                    "station_code": sta.station_code,
                    "station_type": sta.station_type.value,
                    "operator_type": sta.operator_type.value,
                    "processing_time_per_unit_s": sta.processing_time_per_unit_s,
                    "is_busy": sta.is_busy,
                    "active_order_id": str(sta.active_order_id) if sta.active_order_id else None,
                    "available_at_sim_time": sta.available_at_sim_time,
                    "current_lu_barcode": lu_at_st.lu_barcode if lu_at_st else None,
                    "current_lu_id": str(lu_at_st.id) if lu_at_st else None,
                }

                order_lineage = None
                if sta.active_order_id is not None:
                    rpo = uow.session.get(RepackingOrder, sta.active_order_id)
                    if rpo is not None:
                        order_lineage = {
                            "order_type": "RPO",
                            "order_id": str(rpo.id),
                            "order_number": rpo.rpo_number,
                            "rpo_number": rpo.rpo_number,
                            "status": rpo.status.value,
                            "cases_to_yield": rpo.cases_to_yield,
                            "layers_completed": rpo.layers_completed,
                        }
                    else:
                        pio = uow.session.get(PickingOrder, sta.active_order_id)
                        if pio is not None:
                            order_lineage = {
                                "order_type": "PIO",
                                "order_id": str(pio.id),
                                "order_number": pio.pio_number,
                                "pio_number": pio.pio_number,
                                "status": pio.status.value,
                                "cases_required": pio.total_cases_required,
                                "cases_picked": pio.total_cases_picked,
                            }

                return EntityInspectorDetail(
                    entity_id=str(sta.id),
                    entity_type="STATION",
                    name=sta.station_code,
                    status="BUSY" if sta.is_busy else "IDLE",
                    general_info=general_info,
                    order_lineage=order_lineage,
                    raw_data=sta.model_dump(mode="json"),
                )

            # 3. PickingOrder (UUID or pio_number)
            pio_obj: Optional[PickingOrder] = None
            if parsed_uuid is not None:
                pio_obj = uow.session.exec(
                    select(PickingOrder).where(
                        PickingOrder.state_id == state_id, PickingOrder.id == parsed_uuid
                    )
                ).first()
            if not pio_obj:
                pio_obj = uow.session.exec(
                    select(PickingOrder).where(
                        PickingOrder.state_id == state_id, PickingOrder.pio_number == entity_id
                    )
                ).first()

            if pio_obj is not None:
                lines = uow.session.exec(
                    select(PickingOrderLine)
                    .where(PickingOrderLine.pio_id == pio_obj.id)
                    .order_by(PickingOrderLine.sequence_index)
                ).all()
                lines_list = []
                for l in lines:
                    it = uow.session.get(Item, l.item_id)
                    pkv = uow.session.get(PackagingVersion, l.pkv_id)
                    lines_list.append(
                        {
                            "line_sequence": l.line_sequence,
                            "item_id": str(l.item_id),
                            "item_number": it.item_number if it else "UNKNOWN",
                            "description": it.description if it and it.description else (it.name if it else ""),
                            "pkv_code": pkv.version_code if pkv else "UNKNOWN",
                            "cases_required": l.cases_required,
                            "cases_allocated_in_reserve": l.cases_allocated_in_reserve,
                            "cases_picked": l.cases_picked,
                        }
                    )

                target_cub = uow.session.get(LoadingUnitCubature, pio_obj.target_cubature_id)
                cub_dict = (
                    {
                        "cubature_code": target_cub.name,
                        "description": target_cub.name,
                        "max_load_volume_m3": target_cub.max_load_volume_m3,
                        "max_total_volume_m3": target_cub.max_total_volume_m3,
                        "max_weight_kg": target_cub.max_weight_kg,
                    }
                    if target_cub
                    else None
                )

                outbound_lu = (
                    uow.session.get(LoadingUnit, pio_obj.outbound_lu_id)
                    if pio_obj.outbound_lu_id
                    else None
                )
                sta_obj = (
                    uow.session.get(RepackingStation, pio_obj.target_station_id)
                    if pio_obj.target_station_id
                    else None
                )

                all_tpos = uow.orders.get_transport_orders(state_id)
                pio_tpos = [t for t in all_tpos if t.related_pio_id == pio_obj.id]
                linked_rpo_ids = {
                    t.related_rpo_id
                    for t in pio_tpos
                    if t.related_rpo_id is not None
                }
                stations = uow.session.exec(
                    select(RepackingStation).where(
                        RepackingStation.state_id == state_id
                    )
                ).all()
                station_map = {s.id: s.station_code for s in stations}

                linked_rpos = []
                if linked_rpo_ids:
                    linked_rpos = sorted(
                        (
                            r
                            for r in uow.orders.get_repacking_orders(state_id)
                            if r.id in linked_rpo_ids
                        ),
                        key=lambda r: (
                            float(r.actual_start_time)
                            if r.actual_start_time is not None
                            else float(r.planned_start_time),
                            r.rpo_number,
                        ),
                    )
                linked_rpos_payload = [
                    {
                        "entity_id": str(r.id),
                        "rpo_number": r.rpo_number,
                        "status": r.status.value,
                        "target_station_code": (
                            station_map.get(r.target_station_id)
                            if r.target_station_id
                            else None
                        ),
                        "layers_to_repack": r.layers_to_repack,
                        "cases_to_yield": r.cases_to_yield,
                        "actual_start_time": r.actual_start_time,
                        "actual_finish_time": r.actual_finish_time,
                    }
                    for r in linked_rpos
                ]

                shipping_tpos = sorted(
                    (
                        t
                        for t in pio_tpos
                        if t.target_zone
                        in ("SHIPPING_BUFFER", "ZONE_5_SHIPPING_BUFFER")
                    ),
                    key=lambda t: (
                        float(t.start_time)
                        if t.start_time is not None
                        else (
                            float(t.release_time)
                            if t.release_time is not None
                            else float("inf")
                        ),
                        t.tpo_number,
                    ),
                )
                shipping_tpos_payload = [
                    {
                        "entity_id": str(t.id),
                        "tpo_number": t.tpo_number,
                        "status": t.status.value,
                        "source_zone": t.source_zone,
                        "target_zone": t.target_zone,
                        "start_time": t.start_time,
                        "arrival_time": t.arrival_time,
                    }
                    for t in shipping_tpos
                ]

                order_lineage = {
                    "planned_start_time": pio_obj.planned_start_time,
                    "planned_finish_time": pio_obj.planned_finish_time,
                    "latest_finish_time": pio_obj.latest_finish_time,
                    "actual_start_time": pio_obj.actual_start_time,
                    "actual_finish_time": pio_obj.actual_finish_time,
                    "linked_rpos": linked_rpos_payload,
                    "shipping_tpos": shipping_tpos_payload,
                }

                general_info = {
                    "pio_number": pio_obj.pio_number,
                    "status": pio_obj.status.value,
                    "total_cases_required": pio_obj.total_cases_required,
                    "total_cases_picked": pio_obj.total_cases_picked,
                    "target_station_code": sta_obj.station_code if sta_obj else None,
                    "outbound_lu_barcode": outbound_lu.lu_barcode if outbound_lu else None,
                    "planned_start_time": pio_obj.planned_start_time,
                    "planned_finish_time": pio_obj.planned_finish_time,
                    "latest_finish_time": pio_obj.latest_finish_time,
                    "actual_start_time": pio_obj.actual_start_time,
                    "actual_finish_time": pio_obj.actual_finish_time,
                }

                return EntityInspectorDetail(
                    entity_id=str(pio_obj.id),
                    entity_type="PIO",
                    name=pio_obj.pio_number,
                    status=pio_obj.status.value,
                    general_info=general_info,
                    cubature=cub_dict,
                    order_lineage=order_lineage,
                    items=lines_list,
                    raw_data=pio_obj.model_dump(mode="json"),
                )

            # 4. RepackingOrder (UUID or rpo_number)
            rpo_obj: Optional[RepackingOrder] = None
            if parsed_uuid is not None:
                rpo_obj = uow.session.exec(
                    select(RepackingOrder).where(
                        RepackingOrder.state_id == state_id, RepackingOrder.id == parsed_uuid
                    )
                ).first()
            if not rpo_obj:
                rpo_obj = uow.session.exec(
                    select(RepackingOrder).where(
                        RepackingOrder.state_id == state_id, RepackingOrder.rpo_number == entity_id
                    )
                ).first()

            if rpo_obj is not None:
                it = uow.session.get(Item, rpo_obj.item_id)
                pkv = uow.session.get(PackagingVersion, rpo_obj.pkv_id)
                src_lu = (
                    uow.session.get(LoadingUnit, rpo_obj.source_lu_id)
                    if rpo_obj.source_lu_id
                    else None
                )
                tgt_sta = (
                    uow.session.get(RepackingStation, rpo_obj.target_station_id)
                    if rpo_obj.target_station_id
                    else None
                )

                pkv_dict = (
                    {
                        "pkv_code": pkv.version_code,
                        "description": it.description if it and it.description else (it.name if it else ""),
                        "cases_per_layer": pkv.cases_per_layer,
                        "layers_per_pallet": pkv.layers_per_pallet,
                        "total_cases_per_pallet": pkv.cases_per_pallet,
                        "case_weight_kg": it.weight_kg_per_case if it else 0.0,
                        "case_volume_m3": pkv.case_volume_m3,
                    }
                    if pkv
                    else None
                )

                general_info = {
                    "rpo_number": rpo_obj.rpo_number,
                    "item_number": it.item_number if it else "UNKNOWN",
                    "item_description": it.description if it else "",
                    "layers_to_repack": rpo_obj.layers_to_repack,
                    "cases_to_yield": rpo_obj.cases_to_yield,
                    "layers_completed": rpo_obj.layers_completed,
                    "source_lu_barcode": src_lu.lu_barcode if src_lu else None,
                    "target_station_code": tgt_sta.station_code if tgt_sta else None,
                    "planned_start_time": rpo_obj.planned_start_time,
                    "planned_finish_time": rpo_obj.planned_finish_time,
                    "latest_finish_time": rpo_obj.latest_finish_time,
                    "actual_start_time": rpo_obj.actual_start_time,
                    "actual_finish_time": rpo_obj.actual_finish_time,
                }

                return EntityInspectorDetail(
                    entity_id=str(rpo_obj.id),
                    entity_type="RPO",
                    name=rpo_obj.rpo_number,
                    status=rpo_obj.status.value,
                    general_info=general_info,
                    packaging_version=pkv_dict,
                    raw_data=rpo_obj.model_dump(mode="json"),
                )

            # 5. TransportOrder (UUID or tpo_number)
            tpo_obj: Optional[TransportOrder] = None
            if parsed_uuid is not None:
                tpo_obj = uow.session.exec(
                    select(TransportOrder).where(
                        TransportOrder.state_id == state_id, TransportOrder.id == parsed_uuid
                    )
                ).first()
            if not tpo_obj:
                tpo_obj = uow.session.exec(
                    select(TransportOrder).where(
                        TransportOrder.state_id == state_id, TransportOrder.tpo_number == entity_id
                    )
                ).first()

            if tpo_obj is not None:
                lu_obj = (
                    uow.session.get(LoadingUnit, tpo_obj.lu_id)
                    if tpo_obj.lu_id
                    else None
                )
                general_info = {
                    "tpo_number": tpo_obj.tpo_number,
                    "lu_barcode": lu_obj.lu_barcode if lu_obj else None,
                    "source_zone": tpo_obj.source_zone,
                    "target_zone": tpo_obj.target_zone,
                    "lane_index": tpo_obj.lane_index,
                    "priority": tpo_obj.priority,
                    "transit_duration_s": tpo_obj.transit_duration_s,
                    "release_time": tpo_obj.release_time,
                    "start_time": tpo_obj.start_time,
                    "arrival_time": tpo_obj.arrival_time,
                    "related_rpo_id": str(tpo_obj.related_rpo_id) if tpo_obj.related_rpo_id else None,
                    "related_pio_id": str(tpo_obj.related_pio_id) if tpo_obj.related_pio_id else None,
                }

                return EntityInspectorDetail(
                    entity_id=str(tpo_obj.id),
                    entity_type="TPO",
                    name=tpo_obj.tpo_number,
                    status=tpo_obj.status.value,
                    general_info=general_info,
                    raw_data=tpo_obj.model_dump(mode="json"),
                )

            # 6. StorageArea (UUID, name, area_type, or Zone alias)
            area: Optional[StorageArea] = None
            if parsed_uuid is not None:
                area = uow.session.exec(
                    select(StorageArea).where(
                        StorageArea.state_id == state_id, StorageArea.id == parsed_uuid
                    )
                ).first()
            if not area:
                zone_alias_map = {
                    "ZONE_1_HIGH_BAY": StorageAreaType.HIGH_BAY_RESERVE,
                    "ZONE_3_SCP_RESERVE": StorageAreaType.PICKING_RESERVE,
                    "ZONE_5_SHIPPING_BUFFER": StorageAreaType.SHIPPING_BUFFER,
                }
                alias_type = zone_alias_map.get(entity_id)
                if alias_type:
                    area = uow.session.exec(
                        select(StorageArea).where(
                            StorageArea.state_id == state_id, StorageArea.area_type == alias_type
                        )
                    ).first()
                else:
                    area = uow.session.exec(
                        select(StorageArea).where(
                            StorageArea.state_id == state_id,
                            (StorageArea.name == entity_id) | (StorageArea.area_type == entity_id),
                        )
                    ).first()

            if area is not None:
                status_desc = (
                    f"{area.current_units_count}/{area.max_capacity_units}"
                    if area.max_capacity_units
                    else f"{area.current_units_count} units"
                )
                general_info = {
                    "name": area.name,
                    "area_type": area.area_type.value,
                    "max_capacity_units": area.max_capacity_units,
                    "current_units_count": area.current_units_count,
                    "reserved_inbound_count": area.reserved_inbound_count,
                }
                return EntityInspectorDetail(
                    entity_id=str(area.id),
                    entity_type="ZONE",
                    name=area.name,
                    status=status_desc,
                    general_info=general_info,
                    raw_data=area.model_dump(mode="json"),
                )

            # 7. Check MovementLog for decommissioned LU
            mv_log = uow.session.exec(
                select(MovementLog)
                .where(
                    MovementLog.state_id == state_id,
                    (MovementLog.lu_barcode == entity_id)
                    | (MovementLog.lu_id == parsed_uuid if parsed_uuid else False),
                )
                .order_by(MovementLog.enter_sim_time.desc())
            ).first()

            if mv_log is not None:
                general_info = {
                    "barcode": mv_log.lu_barcode,
                    "loading_aid_type": mv_log.loading_aid_type.value,
                    "item_number": mv_log.item_number,
                    "pkv_code": mv_log.pkv_code,
                    "quantity_cases": mv_log.quantity_cases,
                    "quantity_layers": mv_log.quantity_layers,
                    "is_full_pallet": mv_log.is_full_pallet,
                    "is_homogeneous": mv_log.is_homogeneous,
                    "is_robot_compatible": mv_log.is_robot_compatible,
                    "last_location": mv_log.location_or_source,
                    "last_target": mv_log.target_location,
                    "last_state_type": mv_log.state_type.value,
                    "enter_sim_time": mv_log.enter_sim_time,
                    "exit_sim_time": mv_log.exit_sim_time,
                    "order_number": mv_log.order_number,
                }
                return EntityInspectorDetail(
                    entity_id=str(mv_log.lu_id),
                    entity_type="LU",
                    name=mv_log.lu_barcode,
                    status="DECOMMISSIONED" if mv_log.exit_sim_time is not None else mv_log.state_type.value,
                    general_info=general_info,
                    raw_data=mv_log.model_dump(mode="json"),
                )

        raise EntityNotFoundError(f"Entity '{entity_id}' not found.")


# =============================================================================
# Runner Registry
# =============================================================================


class RunnerRegistry:
    """Central registry of ProfileRunner instances across active warehouse profiles."""

    def __init__(
        self,
        db_url: str | Path | None = None,
        config_dir: Path | None = None,
    ) -> None:
        self.db_url = normalize_db_url(db_url)
        self.db = DatabaseManager(self.db_url)
        self.db.create_db_and_tables()
        if config_dir is not None:
            self.config_dir = Path(config_dir).resolve()
        else:
            default_p = Path("warehouse_sim/config").resolve()
            self.config_dir = default_p if default_p.exists() else Path("config").resolve()
        self._runners: dict[str, ProfileRunner] = {}

    def get_runner(self, profile_id: str) -> Optional[ProfileRunner]:
        """Looks up an active runner by profile_name or profile UUID."""
        if profile_id in self._runners:
            return self._runners[profile_id]

        # Try matching by profile UUID in DB
        try:
            p_uuid = UUID(profile_id)
            with self.db.unit_of_work() as uow:
                prof = uow.profiles.get_by_id(p_uuid)
                if prof and prof.profile_name in self._runners:
                    return self._runners[prof.profile_name]
        except (ValueError, AttributeError):
            pass

        return None

    @staticmethod
    def _resolve_profile_name(parsed: Any, fallback_stem: str) -> str:
        """Resolve a profile's canonical name from parsed YAML metadata or filename stem."""
        if isinstance(parsed, dict):
            top_name = parsed.get("profile_name")
            if isinstance(top_name, str) and top_name.strip():
                return top_name
            nested = parsed.get("profile")
            if isinstance(nested, dict):
                nested_name = nested.get("name")
                if isinstance(nested_name, str) and nested_name.strip():
                    return nested_name
        return fallback_stem

    def get_or_create_runner(
        self, profile_name: str, yaml_path: Optional[str] = None
    ) -> ProfileRunner:
        """Retrieves or instantiates a ProfileRunner for the given profile name."""
        if profile_name in self._runners:
            return self._runners[profile_name]

        # Resolve YAML path
        candidate_path: Optional[Path] = None
        if yaml_path:
            candidate_path = Path(yaml_path).resolve()
        else:
            default_yaml = self.config_dir / f"{profile_name}.yaml"
            if default_yaml.exists():
                candidate_path = default_yaml
            else:
                for yf in list(self.config_dir.glob("*.yaml")) + list(self.config_dir.glob("*.yml")):
                    try:
                        parsed = yaml_safe_load_fast(yf.read_text(encoding="utf-8"))
                        if self._resolve_profile_name(parsed, yf.stem) == profile_name:
                            candidate_path = yf
                            break
                    except Exception:
                        continue

        manager = SimulationManager(self.db_url)
        if candidate_path is not None and candidate_path.exists():
            manager.load_config(candidate_path)
        else:
            # Check if profile already exists in DB
            with self.db.unit_of_work() as uow:
                prof = uow.profiles.get_by_name(profile_name)
                if prof is None:
                    raise ProfileNotFoundError(f"Configuration profile '{profile_name}' not found on disk or DB.")

        runner = ProfileRunner(profile_name, manager)
        self._runners[profile_name] = runner
        return runner

    def list_profiles_with_states(self) -> list[ProfileWithStatesDTO]:
        """Scans YAML configuration files and returns profiles along with saved states and checkpoints."""
        profiles_map: dict[str, ProfileWithStatesDTO] = {}

        if self.config_dir.exists():
            yaml_files = sorted(list(self.config_dir.glob("*.yaml")) + list(self.config_dir.glob("*.yml")))
            for yf in yaml_files:
                try:
                    content = yf.read_text(encoding="utf-8")
                    parsed = yaml_safe_load_fast(content)
                    pname = self._resolve_profile_name(parsed, yf.stem)
                except Exception:
                    pname = yf.stem
                    content = ""
                active_runner = self._runners.get(pname)
                profiles_map[pname] = ProfileWithStatesDTO(
                    profile_id=None,
                    profile_name=pname,
                    active_state_id=(
                        active_runner.manager._active_state_id
                        if active_runner is not None
                        else None
                    ),
                    config_yaml=content,
                    saved_states=[],
                )

        with self.db.unit_of_work() as uow:
            db_profiles = uow.profiles.list_all()
            for db_p in db_profiles:
                active_runner = self._runners.get(db_p.profile_name)
                active_sid = (
                    active_runner.manager._active_state_id
                    if active_runner is not None
                    else None
                )
                if db_p.profile_name not in profiles_map:
                    profiles_map[db_p.profile_name] = ProfileWithStatesDTO(
                        profile_id=db_p.id,
                        profile_name=db_p.profile_name,
                        active_state_id=active_sid,
                        config_yaml=db_p.config_yaml,
                        saved_states=[],
                    )
                else:
                    profiles_map[db_p.profile_name].profile_id = db_p.id
                    profiles_map[db_p.profile_name].active_state_id = active_sid

                # Fetch states for this profile (excluding internal checkpoint snapshot states)
                states = [
                    s for s in uow.states.list_states_for_profile(db_p.id)
                    if not s.is_checkpoint_snapshot
                ]
                states.sort(key=lambda st: (st.created_at, st.state_name))
                saved_state_items: list[SavedStateItem] = []
                for st in states:
                    ckpts = [
                        _checkpoint_to_summary_dto(c)
                        for c in uow.states.list_checkpoints(st.id)
                    ]
                    saved_state_items.append(
                        SavedStateItem(
                            state_id=st.id,
                            state_name=st.state_name,
                            sim_time=st.sim_time,
                            status=st.status,
                            created_at=st.created_at,
                            updated_at=st.updated_at,
                            parent_state_id=st.parent_state_id,
                            parent_checkpoint_id=st.parent_checkpoint_id,
                            genesis_checkpoint_id=st.genesis_checkpoint_id,
                            speed_multiplier=st.speed_multiplier,
                            master_seed=st.master_seed,
                            checkpoints=ckpts,
                        )
                    )
                profiles_map[db_p.profile_name].saved_states = saved_state_items

        return list(profiles_map.values())

    def shutdown(self) -> None:
        """Pauses and terminates all active simulation background threads and broadcasters."""
        for runner in self._runners.values():
            runner.stop_broadcaster()
            if runner.manager.is_running:
                runner.manager.pause()
        self._runners.clear()
