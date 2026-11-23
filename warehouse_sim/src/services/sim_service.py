"""FastAPI-ready application service facade for simulation management and telemetry."""

from __future__ import annotations

import hashlib
import json
import logging
import math
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, Optional, Sequence
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy import case
from sqlmodel import distinct, func, select

from warehouse_sim.src.config_schema import (
    ConfigValidationError,
    ExactOrderSpec,
    ItemCatalogEntry,
    PIOGeneratorConfig,
    PKVConfig,
    WarehouseConfig,
    load_warehouse_config,
    yaml_safe_dump_fast,
    yaml_safe_load_fast,
)
from warehouse_sim.src.database import DatabaseManager, UnitOfWork
from warehouse_sim.src.generators.pio_generator import (
    PickingOrderGenerator,
    PIOStrategyRegistry,
    validate_concurrency_schedule_args,
)
from warehouse_sim.src.models import (
    CheckpointType,
    DomainError,
    InvalidRewindTargetError,
    Item,
    LoadingAidType,
    LoadingUnit,
    LoadingUnitItem,
    LUStateType,
    OperatorType,
    OrderStatus,
    PickingOrder,
    PickingOrderLine,
    RepackingOrder,
    RepackingStation,
    SimulationCheckpoint,
    SimulationEventRecord,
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
from warehouse_sim.src.simulation.bootstrap import StateBootstrapper
from warehouse_sim.src.simulation.clock import EventType
from warehouse_sim.src.simulation.engine import SCPEngine
from warehouse_sim.src.simulation.recorder import (
    PER_ITEM_FULL_MAP_MAX_SKUS,
    TELEMETRY_SAMPLE_TOP_N,
    WS_ITEM_MAP_TOP_N,
    WS_QUEUED_LU_LIMIT,
    CorridorId,
    ExtendedSimulationStatistics,
    MovementLog,
    MovementRecorder,
    QueuedLU,
    SKUBreakdownItem,
    StationCardState,
    StationaryLUSummary,
    TimelineResponse,
    WarehouseSnapshotPayload,
    _chunked,
    _top_n_item_map,
)

if TYPE_CHECKING:
    from warehouse_sim.backend.schemas import OrderTimelineResponse, ZoneDetailResponse

logger = logging.getLogger(__name__)

_UNSET: Any = object()
CATALOG_PREVIEW_THRESHOLD = 200
CATALOG_PREVIEW_LIMIT = 50
LARGE_ZONE_LU_THRESHOLD = 1000
LARGE_ZONE_SKU_THRESHOLD = 200
LARGE_ZONE_DEFAULT_PAGE_SIZE = 100


def _coerce_exact_order_spec(spec: ExactOrderSpec | dict[str, Any]) -> ExactOrderSpec:
    """Normalizes an ExactOrderSpec instance or dict payload into a validated ExactOrderSpec."""
    if isinstance(spec, ExactOrderSpec):
        return spec
    return ExactOrderSpec.model_validate(spec)

# =============================================================================
# Custom Domain & Service Exceptions
# =============================================================================


class StateNotFoundError(DomainError):
    """Raised when the requested simulation state does not exist or no active state is loaded."""


class CheckpointNotFoundError(DomainError):
    """Raised when the requested checkpoint does not exist or does not belong to the active state."""


class SimulationStateConflictError(DomainError):
    """Raised when an operation conflicts with the current simulation lifecycle status."""


class ProfileNotFoundError(DomainError):
    """Raised when the requested configuration profile does not exist."""


# Re-export base domain errors for convenience
__domain_exports__ = [DomainError, InvalidRewindTargetError]


# =============================================================================
# Pydantic v2 Response DTOs
# =============================================================================


class StateSummaryDTO(BaseModel):
    state_id: UUID
    profile_name: str
    state_name: str
    sim_time: float
    speed_multiplier: float
    status: SimulationRunStatus
    hours_of_supply: float
    master_seed: int
    state_digest: str
    created_at: datetime
    updated_at: datetime
    parent_state_id: Optional[UUID] = None
    parent_checkpoint_id: Optional[UUID] = None
    genesis_checkpoint_id: Optional[UUID] = None


class CheckpointSummaryDTO(BaseModel):
    checkpoint_id: UUID
    active_state_id: UUID
    snapshot_state_id: UUID
    checkpoint_name: str
    checkpoint_type: CheckpointType
    sim_time: float
    event_seq_at_snapshot: int
    state_digest: str
    created_at: datetime
    parent_checkpoint_id: Optional[UUID] = None


class PickingReserveTelemetry(BaseModel):
    current_trays: int
    inbound_reserved_trays: int
    max_trays: int
    utilization_pct: float
    hours_of_supply: float
    distinct_skus_in_reserve: int


class StationGroupTelemetry(BaseModel):
    total_stations: int
    busy_stations: int
    idle_stations: int
    utilization_pct: float


class OrderCountsTelemetry(BaseModel):
    planned: int
    released: int
    waiting_for_transport: int
    in_progress: int
    completed: int
    blocked: int


class WarehouseMetricsSnapshot(BaseModel):
    state_id: UUID
    profile_name: str
    state_name: str
    sim_time_s: float
    sim_time_formatted: str
    speed_multiplier: float
    run_status: SimulationRunStatus
    state_digest: str
    high_bay_pallets_count: int
    picking_reserve: PickingReserveTelemetry
    shipping_buffer_pallets_count: int
    repacking_robot_stations: StationGroupTelemetry
    repacking_worker_stations: StationGroupTelemetry
    picking_robot_stations: StationGroupTelemetry
    rpo_counts: OrderCountsTelemetry
    pio_counts: OrderCountsTelemetry
    tpo_counts: OrderCountsTelemetry
    sla_on_time_pct: float
    high_bay_pallets_by_item: dict[str, int] = Field(default_factory=dict)
    scp_reserve_cases_total: int = 0
    scp_reserve_cases_by_item: dict[str, int] = Field(default_factory=dict)
    active_repacking_stations: int = 0
    active_tpos: int = 0
    active_picking_stations: int = 0


class SimulationStatisticsDTO(BaseModel):
    profile_name: str
    state_id: UUID
    sim_time: float
    mode: Literal["LIVE", "REPLAY"]
    current: ExtendedSimulationStatistics
    timeline: TimelineResponse
    catalog_sku_count: Optional[int] = None
    hb_active_sku_count: Optional[int] = None
    scp_active_sku_count: Optional[int] = None
    is_truncated: bool = False


class TargetCubatureSummaryDTO(BaseModel):
    name: str
    loading_aid_code: str
    max_load_volume_m3: float
    max_weight_kg: float


class AvailableCatalogItemDTO(BaseModel):
    item_number: str
    name: str
    abc_class: Literal["A", "B", "C"]
    weight_kg_per_case: float
    default_pkv_code: str
    cases_per_layer: int
    layers_per_pallet: int
    case_volume_m3: float


class PIOConfigSnapshot(BaseModel):
    state_id: UUID
    profile_name: str
    sim_time: float
    pio_config: PIOGeneratorConfig
    exact_wave_cursor: int
    remaining_exact_waves: int
    next_wave_sim_time: Optional[float] = None
    target_cubature: TargetCubatureSummaryDTO
    available_items: list[AvailableCatalogItemDTO] = Field(default_factory=list)
    catalog_total_count: int = 0
    catalog_is_truncated: bool = False
    picking_station_count: Optional[int] = None
    fastest_picking_case_time_s: Optional[float] = None
    picking_reserve_to_station_transit_s: Optional[float] = None


class CatalogSearchResultDTO(BaseModel):
    profile_id: str
    state_id: UUID
    total_count: int
    filtered_count: int
    limit: int
    offset: int
    has_more: bool
    items: list[AvailableCatalogItemDTO] = Field(default_factory=list)


# =============================================================================
# Helper Formatting & URL Normalization
# =============================================================================


def format_sim_time(sim_time_s: float) -> str:
    """Formats simulation time in seconds as HH:MM:SS (<24h) or Xd HH:MM:SS (>=24h)."""
    total_sec = max(0, int(sim_time_s))
    if total_sec < 86400:
        h = total_sec // 3600
        m = (total_sec % 3600) // 60
        s = total_sec % 60
        return f"{h:02d}:{m:02d}:{s:02d}"
    else:
        days = total_sec // 86400
        rem = total_sec % 86400
        h = rem // 3600
        m = (rem % 3600) // 60
        s = rem % 60
        return f"{days}d {h:02d}:{m:02d}:{s:02d}"


def normalize_db_url(db_url: str | Path | None) -> str:
    """Resolves database URL cleanly regardless of CWD.

    Supports :memory:, sqlite:///:memory:, relative/absolute paths, and sqlite:/// URLs.
    Defaults to warehouse_sim/data/warehouse_sim.db relative to the package root.
    """
    if db_url is None or db_url == "":
        default_path = (
            Path(__file__).resolve().parent.parent / "data" / "warehouse_sim.db"
        )
        return f"sqlite:///{default_path.resolve()}"

    if isinstance(db_url, Path):
        return f"sqlite:///{db_url.resolve()}"

    if isinstance(db_url, str):
        if db_url in (":memory:", "sqlite:///:memory:"):
            return "sqlite:///:memory:"
        if db_url.startswith("sqlite:////"):
            return db_url
        if db_url.startswith("sqlite:///"):
            sub = db_url[len("sqlite:///") :]
            if sub.startswith(":memory:"):
                return "sqlite:///:memory:"
            path_part = Path(sub)
            return f"sqlite:///{path_part.resolve()}"
        if db_url.startswith("sqlite://"):
            return db_url
        return f"sqlite:///{Path(db_url).resolve()}"

    return str(db_url)


def _state_to_summary_dto(state: SimulationState, profile_name: str) -> StateSummaryDTO:
    """Maps a SimulationState entity to StateSummaryDTO."""
    return StateSummaryDTO(
        state_id=state.id,
        profile_name=profile_name,
        state_name=state.state_name,
        sim_time=round(state.sim_time, 6),
        speed_multiplier=state.speed_multiplier,
        status=state.status,
        hours_of_supply=round(state.hours_of_supply or 0.0, 2),
        master_seed=state.master_seed,
        state_digest=state.state_digest,
        created_at=state.created_at,
        updated_at=state.updated_at,
        parent_state_id=state.parent_state_id,
        parent_checkpoint_id=state.parent_checkpoint_id,
        genesis_checkpoint_id=state.genesis_checkpoint_id,
    )


def _checkpoint_to_summary_dto(checkpoint: SimulationCheckpoint) -> CheckpointSummaryDTO:
    """Maps a SimulationCheckpoint entity to CheckpointSummaryDTO."""
    return CheckpointSummaryDTO(
        checkpoint_id=checkpoint.id,
        active_state_id=checkpoint.active_state_id,
        snapshot_state_id=checkpoint.snapshot_state_id,
        checkpoint_name=checkpoint.checkpoint_name,
        checkpoint_type=checkpoint.checkpoint_type,
        sim_time=round(checkpoint.sim_time, 6),
        event_seq_at_snapshot=checkpoint.event_seq_at_snapshot,
        state_digest=checkpoint.state_digest,
        created_at=checkpoint.created_at,
        parent_checkpoint_id=checkpoint.parent_checkpoint_id,
    )


# =============================================================================
# SimulationManager Facade
# =============================================================================


class SimulationManager:
    """FastAPI-ready service layer facade for simulation execution, state, and telemetry."""

    def __init__(self, db_url: str | Path | None = None) -> None:
        self.db_url = normalize_db_url(db_url)
        self.db = DatabaseManager(self.db_url)
        self.db.create_db_and_tables()

        self._lock = threading.RLock()
        self._bg_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._last_error: Optional[Exception] = None

        self._active_state_id: Optional[UUID] = None
        self._active_profile_name: Optional[str] = None
        self._config: Optional[WarehouseConfig] = None
        self._engine: Optional[SCPEngine] = None
        self._cached_metrics: Optional[WarehouseMetricsSnapshot] = None
        self.recorder = MovementRecorder()
        self._cached_snapshot: Optional[WarehouseSnapshotPayload] = None
        self._catalog_index_cache: Optional[
            tuple[
                WarehouseConfig,
                int,
                list[tuple[str, str, str, AvailableCatalogItemDTO]],
                dict[str, str],
            ]
        ] = None

    @property
    def last_error(self) -> Optional[Exception]:
        """Returns the most recent exception raised in the background execution loop, if any."""
        return self._last_error

    @property
    def is_running(self) -> bool:
        """Returns True if the daemon background thread is currently active."""
        return self._bg_thread is not None and self._bg_thread.is_alive()

    def _sync_config_from_engine(self) -> None:
        """Synchronizes cached WarehouseConfig with the active SCPEngine's live config."""
        if self._engine is not None:
            self._config = self._engine.config

    @staticmethod
    def _require_non_snapshot_state(uow: UnitOfWork, state_id: UUID) -> SimulationState:
        """Fetches a SimulationState by ID, rejecting internal checkpoint snapshots."""
        st = uow.states.get_by_id(state_id)
        if st is None or st.is_checkpoint_snapshot:
            raise StateNotFoundError(f"State {state_id} not found.")
        return st

    @classmethod
    def _load_non_snapshot_state_and_config(
        cls, uow: UnitOfWork, state_id: UUID
    ) -> tuple[SimulationState, str, WarehouseConfig]:
        """Fetches a non-snapshot SimulationState along with its profile name and WarehouseConfig."""
        st = cls._require_non_snapshot_state(uow, state_id)
        prof = uow.profiles.get_by_id(st.profile_id)
        if prof is None:
            raise ProfileNotFoundError(f"Profile {st.profile_id} not found.")
        cfg = WarehouseConfig.model_validate(yaml_safe_load_fast(prof.config_yaml))
        return st, prof.profile_name, cfg

    # -------------------------------------------------------------------------
    # Snapshot Builder (Internal)
    # -------------------------------------------------------------------------

    def _build_metrics_snapshot_in_uow(
        self,
        uow: UnitOfWork,
        state: SimulationState,
        config: WarehouseConfig,
        clock_status: Optional[SimulationRunStatus] = None,
        speed_mult: Optional[float] = None,
    ) -> WarehouseMetricsSnapshot:
        """Computes all telemetry aggregates and state digest within an active UnitOfWork."""
        # 1. Pallet counts
        hb = uow.inventory.get_storage_area_by_type(state.id, StorageAreaType.HIGH_BAY_RESERVE)
        high_bay_pallets_count = hb.current_units_count if hb else 0

        sb = uow.inventory.get_storage_area_by_type(state.id, StorageAreaType.SHIPPING_BUFFER)
        shipping_buffer_pallets_count = sb.current_units_count if sb else 0

        # 2. Picking reserve telemetry
        pr = uow.inventory.get_storage_area_by_type(state.id, StorageAreaType.PICKING_RESERVE)
        current_trays = pr.current_units_count if pr else 0
        inbound_reserved_trays = pr.reserved_inbound_count if pr else 0
        max_trays = pr.max_capacity_units if pr and pr.max_capacity_units else config.storage.picking_reserve_max_trays
        utilization_pct = round(100.0 * current_trays / max_trays, 2) if max_trays > 0 else 0.0
        hours_of_supply = round(state.hours_of_supply or 0.0, 2)

        sku_stmt = (
            select(func.count(distinct(LoadingUnitItem.item_id)))
            .join(LoadingUnit, LoadingUnitItem.lu_id == LoadingUnit.id)
            .where(
                LoadingUnit.state_id == state.id,
                LoadingUnit.current_area_type == StorageAreaType.PICKING_RESERVE,
                LoadingUnit.in_transit_tpo_id.is_(None),
            )
        )
        distinct_skus = uow.session.exec(sku_stmt).one() or 0

        picking_reserve = PickingReserveTelemetry(
            current_trays=current_trays,
            inbound_reserved_trays=inbound_reserved_trays,
            max_trays=max_trays,
            utilization_pct=utilization_pct,
            hours_of_supply=hours_of_supply,
            distinct_skus_in_reserve=distinct_skus,
        )

        # 3. Station group telemetry
        stations = uow.stations.get_stations(state.id)

        def _calc_station_group(st_type: StationType, op_type: OperatorType) -> StationGroupTelemetry:
            group = [s for s in stations if s.station_type == st_type and s.operator_type == op_type]
            tot = len(group)
            busy = sum(1 for s in group if s.is_busy)
            idle = tot - busy
            util = round(100.0 * busy / tot, 2) if tot > 0 else 0.0
            return StationGroupTelemetry(
                total_stations=tot,
                busy_stations=busy,
                idle_stations=idle,
                utilization_pct=util,
            )

        repacking_robot = _calc_station_group(StationType.REPACKING, OperatorType.ROBOT)
        repacking_worker = _calc_station_group(StationType.REPACKING, OperatorType.WORKER)
        picking_robot = _calc_station_group(StationType.PICKING, OperatorType.ROBOT)

        # 4. Order counts
        def _calc_order_counts(model_cls) -> OrderCountsTelemetry:
            stmt = select(model_cls.status, func.count()).where(model_cls.state_id == state.id).group_by(model_cls.status)
            rows = uow.session.exec(stmt).all()
            status_map = {status: count for status, count in rows}
            return OrderCountsTelemetry(
                planned=status_map.get(OrderStatus.PLANNED, 0),
                released=status_map.get(OrderStatus.RELEASED, 0),
                waiting_for_transport=status_map.get(OrderStatus.WAITING_FOR_TRANSPORT, 0),
                in_progress=status_map.get(OrderStatus.IN_PROGRESS, 0),
                completed=status_map.get(OrderStatus.COMPLETED, 0),
                blocked=status_map.get(OrderStatus.BLOCKED, 0),
            )

        rpo_counts = _calc_order_counts(RepackingOrder)
        pio_counts = _calc_order_counts(PickingOrder)
        tpo_counts = _calc_order_counts(TransportOrder)

        # 5. SLA On-Time %
        completed_pios = pio_counts.completed
        if completed_pios == 0:
            sla_on_time_pct = 100.0
        else:
            sla_stmt = (
                select(func.count())
                .select_from(PickingOrder)
                .where(
                    PickingOrder.state_id == state.id,
                    PickingOrder.status == OrderStatus.COMPLETED,
                    PickingOrder.actual_finish_time.is_not(None),
                    PickingOrder.actual_finish_time <= PickingOrder.latest_finish_time,
                )
            )
            on_time_count = uow.session.exec(sla_stmt).one() or 0
            sla_on_time_pct = round(100.0 * on_time_count / completed_pios, 2)

        # 6. Extended telemetry statistics
        ext_metrics = self.recorder._collect_extended_telemetry_metrics(
            uow=uow,
            state=state,
            sim_time=state.sim_time,
            hb_area=hb,
            pr_trays=current_trays,
        )
        raw_hb_by_item = json.loads(ext_metrics.get("high_bay_pallets_by_item_json") or "{}")
        high_bay_pallets_by_item = {str(k): int(v) for k, v in raw_hb_by_item.items()}
        scp_reserve_cases_total = int(ext_metrics.get("scp_reserve_cases", 0))
        raw_scp_by_item = json.loads(ext_metrics.get("scp_reserve_cases_by_item_json") or "{}")
        scp_reserve_cases_by_item = {str(k): int(v) for k, v in raw_scp_by_item.items()}
        active_repacking_stations = int(ext_metrics.get("active_repacking_stations", 0))
        active_tpos = int(ext_metrics.get("active_tpos", 0))
        active_picking_stations = int(ext_metrics.get("active_picking_stations", 0))

        # 7. State digest
        digest = uow.states.compute_state_digest(state.id)
        state.state_digest = digest
        uow.states.save(state)

        # 8. Metadata resolution
        profile = uow.profiles.get_by_id(state.profile_id)
        profile_name = profile.profile_name if profile else "unknown"

        effective_status = clock_status if clock_status is not None else state.status
        effective_speed = speed_mult if speed_mult is not None else state.speed_multiplier

        return WarehouseMetricsSnapshot(
            state_id=state.id,
            profile_name=profile_name,
            state_name=state.state_name,
            sim_time_s=round(state.sim_time, 6),
            sim_time_formatted=format_sim_time(state.sim_time),
            speed_multiplier=effective_speed,
            run_status=effective_status,
            state_digest=digest,
            high_bay_pallets_count=high_bay_pallets_count,
            picking_reserve=picking_reserve,
            shipping_buffer_pallets_count=shipping_buffer_pallets_count,
            repacking_robot_stations=repacking_robot,
            repacking_worker_stations=repacking_worker,
            picking_robot_stations=picking_robot,
            rpo_counts=rpo_counts,
            pio_counts=pio_counts,
            tpo_counts=tpo_counts,
            sla_on_time_pct=sla_on_time_pct,
            high_bay_pallets_by_item=high_bay_pallets_by_item,
            scp_reserve_cases_total=scp_reserve_cases_total,
            scp_reserve_cases_by_item=scp_reserve_cases_by_item,
            active_repacking_stations=active_repacking_stations,
            active_tpos=active_tpos,
            active_picking_stations=active_picking_stations,
        )

    # -------------------------------------------------------------------------
    # Public Service Layer API (16 Methods)
    # -------------------------------------------------------------------------

    def load_config(self, yaml_path: str | Path) -> WarehouseConfig:
        """Validates YAML file, persists SimulationProfile in SQLite, and returns WarehouseConfig."""
        config = load_warehouse_config(yaml_path)
        persisted_yaml = config.to_persisted_yaml()
        config_hash = hashlib.sha256(persisted_yaml.encode("utf-8")).hexdigest()

        with self.db.unit_of_work() as uow:
            profile = uow.profiles.get_by_name(config.profile_name)
            if profile is None:
                profile = SimulationProfile(
                    profile_name=config.profile_name,
                    config_yaml=persisted_yaml,
                    config_hash=config_hash,
                )
            else:
                profile.config_yaml = persisted_yaml
                profile.config_hash = config_hash
                profile.updated_at = datetime.now(timezone.utc)
            uow.profiles.save(profile)

        self._config = config
        return config

    def create_state(
        self,
        profile_name: str,
        state_name: str,
        master_seed: Optional[int] = None,
        state_id: Optional[UUID] = None,
    ) -> StateSummaryDTO:
        """Initializes a fresh SimulationState, seeds deterministic inventory, and records GENESIS checkpoint at t=0.0."""
        if self.is_running:
            self.pause()

        with self._lock:
            with self.db.unit_of_work() as uow:
                profile = uow.profiles.get_by_name(profile_name)
                if profile is None:
                    raise ProfileNotFoundError(f"Profile '{profile_name}' not found.")
                config = WarehouseConfig.model_validate(yaml_safe_load_fast(profile.config_yaml))
                state = StateBootstrapper.initialize_state_from_config(
                    uow=uow,
                    profile_name=profile_name,
                    state_name=state_name,
                    config=config,
                    master_seed=master_seed,
                    state_id=state_id,
                )
                active_sid = state.id
                speed_multiplier = state.speed_multiplier
                status = state.status

            self._active_state_id = active_sid
            self._active_profile_name = profile_name
            self._cached_snapshot = None
            self._cached_metrics = None

            self._engine = SCPEngine(active_sid, config, self.db)
            self._sync_config_from_engine()
            self._engine.clock.set_speed(speed_multiplier)
            self._engine.clock.status = status

            with self.db.unit_of_work() as uow:
                st = uow.states.get_by_id(active_sid)
                self._cached_metrics = self._build_metrics_snapshot_in_uow(
                    uow, st, self._config, self._engine.clock.status, self._engine.clock.speed_multiplier
                )
                self._cached_snapshot = self.recorder.reconstruct_snapshot_at(
                    uow, st.id, st.sim_time, mode="LIVE"
                )
                return _state_to_summary_dto(st, profile_name)

    def save_state(
        self,
        checkpoint_name: Optional[str] = None,
        target_sim_time: Optional[float] = None,
        state_id: Optional[UUID] = None,
    ) -> CheckpointSummaryDTO:
        """Flushes current or historical state and creates an isolated MANUAL SimulationCheckpoint."""
        target_active = state_id is None or state_id == self._active_state_id
        if target_active and self.is_running:
            self.pause()

        with self._lock:
            target_active = state_id is None or state_id == self._active_state_id
            if target_active:
                if self._active_state_id is None or self._engine is None:
                    raise StateNotFoundError("No active state initialized.")

                ref_time = (
                    target_sim_time
                    if target_sim_time is not None
                    else self._engine.clock.sim_time
                )
                ckpt_name = checkpoint_name or f"MANUAL-{int(ref_time)}"
                if target_sim_time is None:
                    ckpt = self._engine.create_checkpoint(ckpt_name, CheckpointType.MANUAL)
                else:
                    ckpt = self._engine.create_checkpoint_at_time(
                        ckpt_name,
                        target_sim_time=target_sim_time,
                        checkpoint_type=CheckpointType.MANUAL,
                    )

                with self.db.unit_of_work() as uow:
                    st = uow.states.get_by_id(self._active_state_id)
                    if st is not None:
                        self._cached_metrics = self._build_metrics_snapshot_in_uow(
                            uow, st, self._config, self._engine.clock.status, self._engine.clock.speed_multiplier
                        )
                        self._cached_snapshot = self.recorder.reconstruct_snapshot_at(
                            uow, st.id, st.sim_time, mode="LIVE"
                        )
            else:
                with self.db.unit_of_work() as uow:
                    st, _, cfg = self._load_non_snapshot_state_and_config(uow, state_id)
                    st_sim_time = st.sim_time

                temp_engine = SCPEngine(state_id, cfg, self.db)
                ref_time = target_sim_time if target_sim_time is not None else st_sim_time
                ckpt_name = checkpoint_name or f"MANUAL-{int(ref_time)}"
                ckpt = temp_engine.create_checkpoint_at_time(
                    ckpt_name,
                    target_sim_time=target_sim_time,
                    checkpoint_type=CheckpointType.MANUAL,
                )

            return _checkpoint_to_summary_dto(ckpt)

    def create_checkpoint(
        self,
        checkpoint_name: Optional[str] = None,
        target_sim_time: Optional[float] = None,
        state_id: Optional[UUID] = None,
    ) -> CheckpointSummaryDTO:
        """Creates a MANUAL checkpoint at live or historical sim_time (delegates to save_state)."""
        return self.save_state(
            checkpoint_name=checkpoint_name,
            target_sim_time=target_sim_time,
            state_id=state_id,
        )

    def resume_state(self, state_id: UUID) -> StateSummaryDTO:
        """Loads an existing SimulationState from SQLite and rebuilds the exact event queue and PRNG state."""
        if self.is_running:
            self.pause()

        with self._lock:
            with self.db.unit_of_work() as uow:
                state, profile_name, config = self._load_non_snapshot_state_and_config(
                    uow, state_id
                )
                speed_multiplier = state.speed_multiplier
                status = state.status

            self._active_state_id = state_id
            self._active_profile_name = profile_name
            self._cached_snapshot = None
            self._cached_metrics = None

            self._engine = SCPEngine(state_id, config, self.db)
            self._sync_config_from_engine()
            self._engine.clock.set_speed(speed_multiplier)
            self._engine.clock.status = status

            with self.db.unit_of_work() as uow:
                st = uow.states.get_by_id(state_id)
                self._cached_metrics = self._build_metrics_snapshot_in_uow(
                    uow, st, self._config, self._engine.clock.status, self._engine.clock.speed_multiplier
                )
                self._cached_snapshot = self.recorder.reconstruct_snapshot_at(
                    uow, st.id, st.sim_time, mode="LIVE"
                )
                return _state_to_summary_dto(st, profile_name)

    def branch_from_checkpoint(
        self,
        checkpoint_id: UUID,
        new_state_name: Optional[str] = None,
        activate: bool = True,
    ) -> StateSummaryDTO:
        """Non-destructively creates an isolated SimulationState branched from checkpoint_id."""
        if activate and self.is_running:
            self.pause()

        with self._lock:
            with self.db.unit_of_work() as uow:
                ckpt = uow.states.get_checkpoint(checkpoint_id)
                if ckpt is None:
                    raise CheckpointNotFoundError(
                        f"Checkpoint {checkpoint_id} not found."
                    )

                src_state = self._require_non_snapshot_state(uow, ckpt.active_state_id)
                prof = uow.profiles.get_by_id(src_state.profile_id)
                if prof is None:
                    raise ProfileNotFoundError(
                        f"Profile {src_state.profile_id} not found."
                    )

                branched = uow.states.branch_from_checkpoint(
                    checkpoint_id, new_state_name=new_state_name
                )
                branched_id = branched.id
                profile_name = prof.profile_name

            if activate:
                return self.resume_state(branched_id)

            with self.db.unit_of_work() as uow:
                st = self._require_non_snapshot_state(uow, branched_id)
                return _state_to_summary_dto(st, profile_name)

    def branch_at_time(
        self,
        target_sim_time: float,
        new_state_name: Optional[str] = None,
        checkpoint_name: Optional[str] = None,
        state_id: Optional[UUID] = None,
        activate: bool = True,
    ) -> StateSummaryDTO:
        """Non-destructively branches into a new SimulationState at target_sim_time in [0.0, state.sim_time]."""
        if (activate or state_id is None or state_id == self._active_state_id) and self.is_running:
            self.pause()

        with self._lock:
            target_sid = state_id or self._active_state_id
            if target_sid is None:
                raise StateNotFoundError(
                    "No active state initialized and no state_id provided."
                )

            if target_sid == self._active_state_id and self._engine is not None:
                branched = self._engine.branch_at_time(
                    target_sim_time,
                    new_state_name=new_state_name,
                    checkpoint_name=checkpoint_name,
                )
                profile_name = self._active_profile_name or ""
            else:
                with self.db.unit_of_work() as uow:
                    _, profile_name, cfg = self._load_non_snapshot_state_and_config(
                        uow, target_sid
                    )

                temp_engine = SCPEngine(target_sid, cfg, self.db)
                branched = temp_engine.branch_at_time(
                    target_sim_time,
                    new_state_name=new_state_name,
                    checkpoint_name=checkpoint_name,
                )

            branched_id = branched.id
            if activate:
                return self.resume_state(branched_id)

            with self.db.unit_of_work() as uow:
                st = self._require_non_snapshot_state(uow, branched_id)
                if not profile_name:
                    prof = uow.profiles.get_by_id(st.profile_id)
                    profile_name = prof.profile_name if prof else "unknown"
                return _state_to_summary_dto(st, profile_name)

    def list_states(self, profile_name: Optional[str] = None) -> list[StateSummaryDTO]:
        """Lists all active/saved SimulationStates, optionally filtered by profile_name."""
        with self._lock:
            with self.db.unit_of_work() as uow:
                if profile_name is not None:
                    prof = uow.profiles.get_by_name(profile_name)
                    if prof is None:
                        return []
                    states = uow.states.list_states_for_profile(prof.id)
                else:
                    stmt = select(SimulationState)
                    states = list(uow.session.exec(stmt).all())

                active_states = [s for s in states if not s.is_checkpoint_snapshot]
                profile_cache: dict[UUID, str] = {}
                result: list[StateSummaryDTO] = []

                for s in active_states:
                    if s.profile_id not in profile_cache:
                        p = uow.profiles.get_by_id(s.profile_id)
                        profile_cache[s.profile_id] = p.profile_name if p else "unknown"
                    result.append(_state_to_summary_dto(s, profile_cache[s.profile_id]))

                return result

    def list_checkpoints(self, state_id: Optional[UUID] = None) -> list[CheckpointSummaryDTO]:
        """Lists all GENESIS, AUTO, and MANUAL checkpoints for the specified or active state."""
        with self._lock:
            sid = state_id or self._active_state_id
            if sid is None:
                raise StateNotFoundError("No active state initialized and no state_id provided.")

            with self.db.unit_of_work() as uow:
                self._require_non_snapshot_state(uow, sid)

                ckpts = uow.states.list_checkpoints(sid)
                return [_checkpoint_to_summary_dto(c) for c in ckpts]

    def revert_to_checkpoint(
        self, checkpoint_id: UUID, prune_future_checkpoints: bool = True
    ) -> WarehouseMetricsSnapshot:
        """Reverses the simulation directly to a prior SimulationCheckpoint snapshot."""
        if self.is_running:
            self.pause()

        with self._lock:
            if self._active_state_id is None or self._engine is None:
                raise StateNotFoundError("No active state initialized.")

            with self.db.unit_of_work() as uow:
                ckpt = uow.states.get_checkpoint(checkpoint_id)
                if ckpt is None or ckpt.active_state_id != self._active_state_id:
                    raise CheckpointNotFoundError(
                        f"Checkpoint {checkpoint_id} not found for active state {self._active_state_id}."
                    )

            restored = self._engine.revert_to_checkpoint(checkpoint_id, prune_future_checkpoints=prune_future_checkpoints)
            self._sync_config_from_engine()
            self._engine.clock.set_speed(restored.speed_multiplier)
            self._engine.clock.status = restored.status

            with self.db.unit_of_work() as uow:
                self._cached_metrics = self._build_metrics_snapshot_in_uow(
                    uow, restored, self._config, restored.status, restored.speed_multiplier
                )
                self._cached_snapshot = self.recorder.reconstruct_snapshot_at(
                    uow, restored.id, restored.sim_time, mode="LIVE"
                )

            return self._cached_metrics

    def rewind_to_time(
        self, target_sim_time: float, prune_future_checkpoints: bool = True
    ) -> WarehouseMetricsSnapshot:
        """Reverses the simulation to any prior target_sim_time via checkpoint restore and replay."""
        if self.is_running:
            self.pause()

        with self._lock:
            if self._active_state_id is None or self._engine is None:
                raise StateNotFoundError("No active state initialized.")

            restored = self._engine.rewind_to_time(target_sim_time, prune_future_checkpoints=prune_future_checkpoints)
            self._sync_config_from_engine()
            self._engine.clock.set_speed(restored.speed_multiplier)
            self._engine.clock.status = restored.status

            with self.db.unit_of_work() as uow:
                self._cached_metrics = self._build_metrics_snapshot_in_uow(
                    uow, restored, self._config, restored.status, restored.speed_multiplier
                )
                self._cached_snapshot = self.recorder.reconstruct_snapshot_at(
                    uow, restored.id, restored.sim_time, mode="LIVE"
                )

            return self._cached_metrics

    def restart_state(self, state_id: Optional[UUID] = None) -> WarehouseMetricsSnapshot:
        """Resets the simulation state back to its initial GENESIS state at sim_time = 0.0."""
        if self.is_running:
            self.pause()

        with self._lock:
            if state_id is not None and state_id != self._active_state_id:
                self.resume_state(state_id)

            if self._active_state_id is None or self._engine is None:
                raise StateNotFoundError("No active state initialized.")

            restored = self._engine.restart_from_genesis()
            self._sync_config_from_engine()
            self._engine.clock.set_speed(restored.speed_multiplier)
            self._engine.clock.status = restored.status

            with self.db.unit_of_work() as uow:
                self._cached_metrics = self._build_metrics_snapshot_in_uow(
                    uow, restored, self._config, restored.status, restored.speed_multiplier
                )
                self._cached_snapshot = self.recorder.reconstruct_snapshot_at(
                    uow, restored.id, restored.sim_time, mode="LIVE"
                )

            return self._cached_metrics

    def set_speed(self, multiplier: float) -> StateSummaryDTO:
        """Updates clock speed multiplier (0.1x to 10,000.0x) live."""
        with self._lock:
            if self._active_state_id is None or self._engine is None:
                raise StateNotFoundError("No active state initialized.")

            if not (0.1 <= multiplier <= 10000.0):
                raise ValueError(f"Speed multiplier must be between 0.1 and 10000.0, got {multiplier}")

            self._engine.clock.set_speed(multiplier)

            with self.db.unit_of_work() as uow:
                st = uow.states.get_by_id(self._active_state_id)
                st.speed_multiplier = multiplier
                st.updated_at = datetime.now(timezone.utc)
                uow.states.save(st)

                if self._cached_metrics is not None:
                    self._cached_metrics = self._cached_metrics.model_copy(update={"speed_multiplier": multiplier})
                if self._cached_snapshot is not None:
                    self._cached_snapshot = self.recorder.reconstruct_snapshot_at(
                        uow, st.id, st.sim_time, mode="LIVE"
                    )

                return _state_to_summary_dto(st, self._active_profile_name or "")

    def start(self) -> StateSummaryDTO:
        """Starts continuous background simulation thread."""
        with self._lock:
            self._last_error = None
            if self._active_state_id is None or self._engine is None:
                raise StateNotFoundError("No active state initialized.")

            if self.is_running:
                with self.db.unit_of_work() as uow:
                    st = uow.states.get_by_id(self._active_state_id)
                    return _state_to_summary_dto(st, self._active_profile_name or "")

            self._engine.clock.start()

            with self.db.unit_of_work() as uow:
                st = uow.states.get_by_id(self._active_state_id)
                st.status = SimulationRunStatus.RUNNING
                st.updated_at = datetime.now(timezone.utc)
                uow.states.save(st)

                if self._cached_metrics is not None:
                    self._cached_metrics = self._cached_metrics.model_copy(
                        update={"run_status": SimulationRunStatus.RUNNING}
                    )
                if self._cached_snapshot is not None:
                    self._cached_snapshot = self._cached_snapshot.model_copy(
                        update={"run_status": SimulationRunStatus.RUNNING.value}
                    )

                dto = _state_to_summary_dto(st, self._active_profile_name or "")

            self._stop_event.clear()
            self._bg_thread = threading.Thread(
                target=self._run_loop,
                name="WarehouseSimBackgroundLoop",
                daemon=True,
            )
            self._bg_thread.start()

            return dto

    def pause(self) -> StateSummaryDTO:
        """Pauses continuous simulation at the current tick boundary and flushes to DB."""
        if self._active_state_id is None or self._engine is None:
            raise StateNotFoundError("No active state initialized.")

        self._stop_event.set()
        if self._bg_thread is not None and self._bg_thread.is_alive():
            self._bg_thread.join(timeout=2.0)
            self._bg_thread = None

        with self._lock:
            self._engine.clock.pause()
            self._sync_config_from_engine()

            with self.db.unit_of_work() as uow:
                st = uow.states.get_by_id(self._active_state_id)
                st.status = SimulationRunStatus.PAUSED
                st.updated_at = datetime.now(timezone.utc)
                uow.states.save(st)

                self._cached_metrics = self._build_metrics_snapshot_in_uow(
                    uow, st, self._config, SimulationRunStatus.PAUSED, self._engine.clock.speed_multiplier
                )
                self._cached_snapshot = self.recorder.reconstruct_snapshot_at(
                    uow, st.id, st.sim_time, mode="LIVE"
                )
                return _state_to_summary_dto(st, self._active_profile_name or "")

    def resume(self) -> StateSummaryDTO:
        """Resumes a paused simulation."""
        with self._lock:
            self._last_error = None
        return self.start()

    def step(self, delta_sim_seconds: float) -> WarehouseMetricsSnapshot:
        """Synchronously advances virtual time by delta_sim_seconds and returns metrics."""
        if self.is_running:
            raise SimulationStateConflictError(
                "Cannot manually step while continuous loop is RUNNING; call pause() first."
            )

        with self._lock:
            if self._active_state_id is None or self._engine is None:
                raise StateNotFoundError("No active state initialized.")

            target_sim_time = self._engine.clock.sim_time + delta_sim_seconds
            self._engine.run_slice(target_sim_time)
            self._sync_config_from_engine()

            with self.db.unit_of_work() as uow:
                st = uow.states.get_by_id(self._active_state_id)
                st.status = self._engine.clock.status
                st.speed_multiplier = self._engine.clock.speed_multiplier
                st.updated_at = datetime.now(timezone.utc)
                uow.states.save(st)

                self._cached_metrics = self._build_metrics_snapshot_in_uow(
                    uow, st, self._config, self._engine.clock.status, self._engine.clock.speed_multiplier
                )
                self._cached_snapshot = self.recorder.reconstruct_snapshot_at(
                    uow, st.id, st.sim_time, mode="LIVE"
                )

            return self._cached_metrics

    def _get_catalog_index(
        self,
    ) -> tuple[
        list[tuple[str, str, str, AvailableCatalogItemDTO]],
        dict[str, str],
    ]:
        """Lazily builds and caches the sorted catalog index for the active WarehouseConfig."""
        if self._config is None:
            raise StateNotFoundError("No active configuration loaded.")
        cfg = self._config
        item_count = len(cfg.items)
        if (
            self._catalog_index_cache is not None
            and self._catalog_index_cache[0] is cfg
            and self._catalog_index_cache[1] == item_count
        ):
            return self._catalog_index_cache[2], self._catalog_index_cache[3]

        entries: list[tuple[str, str, str, AvailableCatalogItemDTO]] = []
        name_lower_map: dict[str, str] = {}
        for item in sorted(cfg.items, key=lambda it: it.item_number):
            pkv = next(
                (
                    p
                    for p in item.packaging_versions
                    if p.version_code == item.default_pkv_code
                ),
                item.packaging_versions[0],
            )
            dto = AvailableCatalogItemDTO(
                item_number=item.item_number,
                name=item.name,
                abc_class=item.abc_class,
                weight_kg_per_case=item.weight_kg_per_case,
                default_pkv_code=pkv.version_code,
                cases_per_layer=pkv.cases_per_layer,
                layers_per_pallet=pkv.layers_per_pallet,
                case_volume_m3=pkv.case_volume_m3,
            )
            name_lower = item.name.lower()
            entries.append(
                (
                    item.item_number.lower(),
                    name_lower,
                    item.abc_class.upper(),
                    dto,
                )
            )
            name_lower_map[item.item_number] = name_lower

        self._catalog_index_cache = (cfg, item_count, entries, name_lower_map)
        return entries, name_lower_map

    def get_pio_config(
        self,
        include_catalog: Optional[bool] = None,
        catalog_preview_limit: int = CATALOG_PREVIEW_LIMIT,
    ) -> PIOConfigSnapshot:
        """Returns the live PIOGeneratorConfig, queue/wave status, target cubature, and bounded SKU catalog."""
        with self._lock:
            if self._active_state_id is None or self._engine is None:
                raise StateNotFoundError("No active state initialized.")
            self._sync_config_from_engine()

            with self.db.unit_of_work() as uow:
                st = uow.states.get_by_id(self._active_state_id)
                if st is None:
                    raise StateNotFoundError(f"State {self._active_state_id} not found.")

                engine_auto = bool(self._engine.auto_generate_pios)
                effective_pio = self._engine.config.pio_generator
                if effective_pio.auto_generate_pios != engine_auto or (
                    "auto_generate_pios" in effective_pio.custom_options
                    and effective_pio.custom_options["auto_generate_pios"] != engine_auto
                ):
                    pio_patch: dict[str, Any] = {"auto_generate_pios": engine_auto}
                    if "auto_generate_pios" in effective_pio.custom_options:
                        pio_patch["custom_options"] = {
                            **effective_pio.custom_options,
                            "auto_generate_pios": engine_auto,
                        }
                    effective_pio = effective_pio.model_copy(update=pio_patch)

                remaining_exact_waves = (
                    max(0, len(effective_pio.exact_wave_queue) - st.exact_wave_cursor)
                    if effective_pio.auto_mode == "exact_queue"
                    else 0
                )
                next_wave_sim_time = (
                    min(
                        (
                            ev.sim_time
                            for ev in self._engine.events
                            if ev.event_type == EventType.PIO_WAVE_ARRIVAL
                        ),
                        default=None,
                    )
                    if engine_auto
                    else None
                )

                cubature_cfg = next(
                    (
                        c
                        for c in self._config.cubatures
                        if c.name == effective_pio.target_outbound_cubature
                    ),
                    None,
                )
                if cubature_cfg is None:
                    raise ConfigValidationError(
                        f"Target outbound cubature '{effective_pio.target_outbound_cubature}' not found in configuration."
                    )
                target_cubature = TargetCubatureSummaryDTO(
                    name=cubature_cfg.name,
                    loading_aid_code=cubature_cfg.loading_aid_code,
                    max_load_volume_m3=cubature_cfg.max_load_volume_m3,
                    max_weight_kg=cubature_cfg.max_weight_kg,
                )

                cached_entries, _ = self._get_catalog_index()
                catalog_total_count = len(cached_entries)
                if include_catalog is False:
                    available_items: list[AvailableCatalogItemDTO] = []
                    catalog_is_truncated = catalog_total_count > 0
                elif (
                    include_catalog is True
                    or catalog_total_count <= CATALOG_PREVIEW_THRESHOLD
                ):
                    available_items = [entry[3] for entry in cached_entries]
                    catalog_is_truncated = False
                else:
                    preview_cap = max(0, int(catalog_preview_limit))
                    available_items = [
                        entry[3] for entry in cached_entries[:preview_cap]
                    ]
                    catalog_is_truncated = catalog_total_count > len(available_items)

                profile_name = self._active_profile_name or (
                    prof.profile_name
                    if (prof := uow.profiles.get_by_id(st.profile_id)) is not None
                    else ""
                )

                return PIOConfigSnapshot(
                    state_id=st.id,
                    profile_name=profile_name,
                    sim_time=round(st.sim_time, 6),
                    pio_config=effective_pio,
                    exact_wave_cursor=st.exact_wave_cursor,
                    remaining_exact_waves=remaining_exact_waves,
                    next_wave_sim_time=next_wave_sim_time,
                    target_cubature=target_cubature,
                    available_items=available_items,
                    catalog_total_count=catalog_total_count,
                    catalog_is_truncated=catalog_is_truncated,
                    picking_station_count=self._config.stations.picking_robot.count,
                    fastest_picking_case_time_s=self._config.stations.picking_robot.time_per_case_s,
                    picking_reserve_to_station_transit_s=(
                        self._config.transport.picking_reserve_to_picking_s
                    ),
                )

    def search_catalog(
        self,
        q: Optional[str] = None,
        abc_class: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> CatalogSearchResultDTO:
        """Searches and paginates the active SKU catalog by substring and ABC class."""
        with self._lock:
            if self._active_state_id is None or self._engine is None:
                raise StateNotFoundError("No active state initialized.")
            self._sync_config_from_engine()

            cached_entries, _ = self._get_catalog_index()
            total_count = len(cached_entries)
            q_norm = (q or "").strip().lower()
            abc_norm = (abc_class or "").strip().upper() or None
            clamped_limit = max(1, min(200, int(limit)))
            clamped_offset = max(0, int(offset))

            if not q_norm:
                if abc_norm is None:
                    matches = [entry[3] for entry in cached_entries]
                else:
                    matches = [
                        entry[3] for entry in cached_entries if entry[2] == abc_norm
                    ]
            else:
                ranked: list[tuple[int, str, AvailableCatalogItemDTO]] = []
                for item_num_lower, desc_lower, abc_val, dto in cached_entries:
                    if abc_norm is not None and abc_val != abc_norm:
                        continue
                    if item_num_lower == q_norm:
                        rank = 0
                    elif item_num_lower.startswith(q_norm):
                        rank = 1
                    elif q_norm in item_num_lower or q_norm in desc_lower:
                        rank = 2
                    else:
                        continue
                    ranked.append((rank, dto.item_number, dto))
                ranked.sort(key=lambda row: (row[0], row[1]))
                matches = [row[2] for row in ranked]

            filtered_count = len(matches)
            page = matches[clamped_offset : clamped_offset + clamped_limit]
            has_more = (clamped_offset + len(page)) < filtered_count

            profile_name = self._active_profile_name or (
                self._config.profile_name if self._config is not None else ""
            )
            return CatalogSearchResultDTO(
                profile_id=profile_name,
                state_id=self._active_state_id,
                total_count=total_count,
                filtered_count=filtered_count,
                limit=clamped_limit,
                offset=clamped_offset,
                has_more=has_more,
                items=page,
            )

    def update_pio_config(
        self,
        updates: Optional[PIOGeneratorConfig | dict[str, Any]] = None,
        *,
        auto_generate_pios: Optional[bool] = None,
        auto_mode: Optional[Literal["statistical", "exact_repeat", "exact_queue"]] = None,
        auto_wave_batch_size: Any = _UNSET,
        order_arrival_interval_s: Optional[float] = None,
        strategy_name: Optional[str] = None,
        avg_items_needed_per_order: Optional[float] = None,
        sku_count_distribution: Optional[Literal["POISSON", "NORMAL", "FIXED"]] = None,
        avg_cases_per_item: Optional[float] = None,
        cases_per_item_distribution: Optional[
            Literal["POISSON", "NORMAL", "UNIFORM", "FIXED"]
        ] = None,
        simultaneous_items_picked: Optional[int] = None,
        planned_start_lead_time_s: Optional[float] = None,
        staging_slack_time_s: Optional[float] = None,
        target_outbound_cubature: Optional[str] = None,
        random_seed: Optional[int] = None,
        custom_options: Optional[dict[str, Any]] = None,
        exact_orders: Optional[Sequence[ExactOrderSpec | dict[str, Any]]] = None,
        exact_wave_queue: Optional[Sequence[Sequence[ExactOrderSpec | dict[str, Any]]]] = None,
        queue_exhausted_behavior: Optional[Literal["stop", "fallback_statistical"]] = None,
        reset_exact_wave_cursor: Optional[bool] = None,
        reschedule_pending_wave: bool = True,
    ) -> PIOConfigSnapshot:
        """Validates and applies live PIOGeneratorConfig updates, refreshes caches, and returns updated snapshot."""
        with self._lock:
            if self._active_state_id is None or self._engine is None:
                raise StateNotFoundError("No active state initialized.")
            self._sync_config_from_engine()

            base_dict = self._engine.config.pio_generator.model_dump(mode="python")
            base_dict["auto_generate_pios"] = bool(self._engine.auto_generate_pios)

            auto_updated_explicitly = False
            custom_auto_explicitly_set = False

            if isinstance(updates, PIOGeneratorConfig):
                dumped_updates = updates.model_dump(mode="python")
                dumped_updates["auto_generate_pios"] = updates.effective_auto_generate_pios()
                base_dict.update(dumped_updates)
                auto_updated_explicitly = True
                if (
                    isinstance(dumped_updates.get("custom_options"), dict)
                    and "auto_generate_pios" in dumped_updates["custom_options"]
                ):
                    custom_auto_explicitly_set = True
            elif isinstance(updates, dict):
                updates_dict = dict(updates)
                if "reset_exact_wave_cursor" in updates_dict:
                    popped_reset = updates_dict.pop("reset_exact_wave_cursor")
                    if reset_exact_wave_cursor is None:
                        reset_exact_wave_cursor = popped_reset
                if "reschedule_pending_wave" in updates_dict:
                    popped_resched = updates_dict.pop("reschedule_pending_wave")
                    if reschedule_pending_wave is True:
                        reschedule_pending_wave = bool(popped_resched)

                if "auto_generate_pios" in updates_dict:
                    auto_updated_explicitly = True
                if (
                    isinstance(updates_dict.get("custom_options"), dict)
                    and "auto_generate_pios" in updates_dict["custom_options"]
                ):
                    custom_auto_explicitly_set = True

                base_dict.update(updates_dict)
            elif updates is not None:
                raise TypeError("updates must be a PIOGeneratorConfig, dict, or None")

            kw_overrides: dict[str, Any] = {
                "auto_generate_pios": auto_generate_pios,
                "auto_mode": auto_mode,
                "order_arrival_interval_s": order_arrival_interval_s,
                "strategy_name": strategy_name,
                "avg_items_needed_per_order": avg_items_needed_per_order,
                "sku_count_distribution": sku_count_distribution,
                "avg_cases_per_item": avg_cases_per_item,
                "cases_per_item_distribution": cases_per_item_distribution,
                "simultaneous_items_picked": simultaneous_items_picked,
                "planned_start_lead_time_s": planned_start_lead_time_s,
                "staging_slack_time_s": staging_slack_time_s,
                "target_outbound_cubature": target_outbound_cubature,
                "random_seed": random_seed,
                "custom_options": custom_options,
                "queue_exhausted_behavior": queue_exhausted_behavior,
            }
            for key, val in kw_overrides.items():
                if val is not None:
                    base_dict[key] = val

            if auto_generate_pios is not None:
                auto_updated_explicitly = True
            if custom_options is not None:
                custom_auto_explicitly_set = "auto_generate_pios" in custom_options

            if auto_wave_batch_size is not _UNSET:
                base_dict["auto_wave_batch_size"] = auto_wave_batch_size

            if exact_orders is not None:
                base_dict["exact_orders"] = [
                    _coerce_exact_order_spec(spec).model_dump(mode="python")
                    for spec in exact_orders
                ]
            if exact_wave_queue is not None:
                base_dict["exact_wave_queue"] = [
                    [
                        _coerce_exact_order_spec(spec).model_dump(mode="python")
                        for spec in wave
                    ]
                    for wave in exact_wave_queue
                ]

            if custom_auto_explicitly_set and not auto_updated_explicitly:
                base_dict.pop("auto_generate_pios", None)
            elif (
                auto_updated_explicitly
                and isinstance(base_dict.get("custom_options"), dict)
                and "auto_generate_pios" in base_dict["custom_options"]
                and not custom_auto_explicitly_set
            ):
                base_dict["custom_options"] = {
                    **base_dict["custom_options"],
                    "auto_generate_pios": base_dict["auto_generate_pios"],
                }

            validated_pio = PIOGeneratorConfig.model_validate(base_dict)
            self._engine.update_pio_config(
                validated_pio,
                reset_queue_cursor=reset_exact_wave_cursor,
                reschedule_pending_wave=reschedule_pending_wave,
            )
            self._sync_config_from_engine()

            with self.db.unit_of_work() as uow:
                st = uow.states.get_by_id(self._active_state_id)
                if st is None:
                    raise StateNotFoundError(f"State {self._active_state_id} not found.")
                self.recorder.record_telemetry_sample(uow, st, st.sim_time)
                self._cached_metrics = self._build_metrics_snapshot_in_uow(
                    uow,
                    st,
                    self._config,
                    self._engine.clock.status,
                    self._engine.clock.speed_multiplier,
                )
                self._cached_snapshot = self.recorder.reconstruct_snapshot_at(
                    uow, st.id, st.sim_time, mode="LIVE"
                )

            return self.get_pio_config()

    def trigger_pio_batch(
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
    ) -> list[PickingOrder]:
        """Immediately generates a batch of PIOs (statistical or exact) with optional runtime overrides."""
        with self._lock:
            if self._active_state_id is None or self._engine is None:
                raise StateNotFoundError("No active state initialized.")
            self._sync_config_from_engine()
            if self._config is None:
                raise StateNotFoundError("No active state initialized.")

            if mode not in (None, "statistical", "exact"):
                raise ValueError(
                    f"Unsupported generation mode '{mode}'. Must be 'statistical' or 'exact'."
                )
            if mode == "statistical" and exact_orders is not None:
                raise ValueError("exact_orders cannot be provided when mode='statistical'")

            validated_max_conc, validated_stagger_gap = validate_concurrency_schedule_args(
                max_concurrent_orders, stagger_gap_s
            )

            is_exact = (mode == "exact") or (mode is None and exact_orders is not None)
            validated_specs: list[ExactOrderSpec] = []

            if is_exact:
                if not exact_orders:
                    raise ValueError(
                        "exact_orders must contain at least one ExactOrderSpec when mode='exact'"
                    )
                validated_specs = [_coerce_exact_order_spec(spec) for spec in exact_orders]

                pio_updates: dict[str, Any] = {}
                if simultaneous_items_picked is not None:
                    pio_updates["simultaneous_items_picked"] = simultaneous_items_picked
                if planned_start_lead_time_s is not None:
                    pio_updates["planned_start_lead_time_s"] = planned_start_lead_time_s
                if staging_slack_time_s is not None:
                    pio_updates["staging_slack_time_s"] = staging_slack_time_s

                if pio_updates:
                    effective_pio_cfg = PIOGeneratorConfig.model_validate(
                        {
                            **self._config.pio_generator.model_dump(mode="python"),
                            **pio_updates,
                        }
                    )
                    effective_cfg = self._config.model_copy(
                        update={"pio_generator": effective_pio_cfg}
                    )
                else:
                    effective_pio_cfg = self._config.pio_generator
                    effective_cfg = self._config
            else:
                pio_updates = {}
                if avg_items_needed is not None:
                    pio_updates["avg_items_needed_per_order"] = avg_items_needed
                if simultaneous_items_picked is not None:
                    pio_updates["simultaneous_items_picked"] = simultaneous_items_picked
                if avg_cases_per_item is not None:
                    pio_updates["avg_cases_per_item"] = avg_cases_per_item
                if strategy_name is not None:
                    pio_updates["strategy_name"] = strategy_name
                elif (
                    mode == "statistical"
                    and self._config.pio_generator.strategy_name.lower().strip()
                    in ("exact", "exact_orders")
                ):
                    pio_updates["strategy_name"] = "statistical_multi_sku"
                if sku_count_distribution is not None:
                    pio_updates["sku_count_distribution"] = sku_count_distribution
                if cases_per_item_distribution is not None:
                    pio_updates["cases_per_item_distribution"] = cases_per_item_distribution
                if planned_start_lead_time_s is not None:
                    pio_updates["planned_start_lead_time_s"] = planned_start_lead_time_s
                if staging_slack_time_s is not None:
                    pio_updates["staging_slack_time_s"] = staging_slack_time_s

                if pio_updates:
                    effective_pio_cfg = PIOGeneratorConfig.model_validate(
                        {
                            **self._config.pio_generator.model_dump(mode="python"),
                            **pio_updates,
                        }
                    )
                else:
                    effective_pio_cfg = self._config.pio_generator

                PIOStrategyRegistry.get(effective_pio_cfg.strategy_name)
                effective_cfg = (
                    self._config.model_copy(update={"pio_generator": effective_pio_cfg})
                    if pio_updates
                    else self._config
                )

            with self.db.unit_of_work() as uow:
                st = uow.states.get_by_id(self._active_state_id)
                if st is None:
                    raise StateNotFoundError(f"State {self._active_state_id} not found.")

                st.sim_time = self._engine.clock.sim_time
                uow.states.save(st)

                generator = PickingOrderGenerator(effective_pio_cfg, self._engine.rng)
                if is_exact:
                    orders = generator.generate_exact_orders(
                        uow,
                        self._active_state_id,
                        effective_cfg,
                        validated_specs,
                        max_concurrent_orders=validated_max_conc,
                        stagger_gap_s=validated_stagger_gap,
                    )
                else:
                    orders = generator.generate_and_persist(
                        uow,
                        self._active_state_id,
                        effective_cfg,
                        batch_size=count,
                        max_concurrent_orders=validated_max_conc,
                        stagger_gap_s=validated_stagger_gap,
                    )

                # Refresh state and keep engine PRNG and generator in sync
                st = uow.states.get_by_id(self._active_state_id)
                if st is None:
                    raise StateNotFoundError(f"State {self._active_state_id} not found.")
                self._engine.rng = uow.states.create_seeded_rng(
                    st.master_seed, st.rng_state_json
                )
                self._engine.generator = PickingOrderGenerator(
                    self._config.pio_generator, self._engine.rng
                )

                # Immediately recompute hours of supply
                st.hours_of_supply = self._engine.scheduler.calculate_hours_of_supply(
                    uow, self._active_state_id, self._config, st.sim_time
                )
                uow.states.save(st)
                self.recorder.record_telemetry_sample(uow, st, st.sim_time)

                self._cached_metrics = self._build_metrics_snapshot_in_uow(
                    uow,
                    st,
                    self._config,
                    self._engine.clock.status,
                    self._engine.clock.speed_multiplier,
                )
                self._cached_snapshot = self.recorder.reconstruct_snapshot_at(
                    uow, st.id, st.sim_time, mode="LIVE"
                )

                return orders

    def get_metrics(self, state_id: Optional[UUID] = None) -> WarehouseMetricsSnapshot:
        """Returns a thread-safe, Pydantic-validated telemetry snapshot."""
        if state_id is None or state_id == self._active_state_id:
            if self._cached_metrics is None:
                raise StateNotFoundError("No active state initialized.")
            return self._cached_metrics

        # Non-active state query (read-only)
        with self.db.unit_of_work() as uow:
            st, _, cfg = self._load_non_snapshot_state_and_config(uow, state_id)
            return self._build_metrics_snapshot_in_uow(uow, st, cfg, st.status, st.speed_multiplier)

    def get_snapshot(
        self,
        state_id: Optional[UUID] = None,
        sim_time: Optional[float] = None,
        mode: Literal["LIVE", "REPLAY"] = "LIVE",
    ) -> WarehouseSnapshotPayload:
        """Returns a thread-safe, Pydantic-validated snapshot of the warehouse state."""
        if (state_id is None or state_id == self._active_state_id) and sim_time is None and mode == "LIVE":
            if self._cached_snapshot is not None:
                return self._cached_snapshot

        target_state_id = state_id or self._active_state_id
        if target_state_id is None:
            raise StateNotFoundError("No active state initialized and no state_id provided.")

        with self._lock:
            with self.db.unit_of_work() as uow:
                st = self._require_non_snapshot_state(uow, target_state_id)

                target_sim_time = float(st.sim_time) if sim_time is None else float(sim_time)
                snapshot = self.recorder.reconstruct_snapshot_at(
                    uow, target_state_id, target_sim_time, mode=mode
                )

                if (state_id is None or state_id == self._active_state_id) and sim_time is None and mode == "LIVE":
                    self._cached_snapshot = snapshot

                return snapshot

    @staticmethod
    def _load_active_movement_rows(
        uow: UnitOfWork,
        state_id: UUID,
        sim_time: float,
    ) -> list[tuple[Any, ...]]:
        """Loads and deduplicates active MovementLog column tuples at timestamp sim_time."""
        ml_stmt = (
            select(
                MovementLog.lu_id,
                MovementLog.lu_barcode,
                MovementLog.loading_aid_type,
                MovementLog.is_full_pallet,
                MovementLog.is_homogeneous,
                MovementLog.is_robot_compatible,
                MovementLog.item_id,
                MovementLog.item_number,
                MovementLog.pkv_code,
                MovementLog.quantity_cases,
                MovementLog.quantity_layers,
                MovementLog.order_id,
                MovementLog.order_number,
                MovementLog.state_type,
                MovementLog.location_or_source,
                MovementLog.target_location,
                MovementLog.corridor_id,
                MovementLog.lane_index,
                MovementLog.enter_sim_time,
                MovementLog.exit_sim_time,
            )
            .where(
                MovementLog.state_id == state_id,
                MovementLog.enter_sim_time <= sim_time,
            )
            .where(
                (MovementLog.exit_sim_time.is_(None))
                | (MovementLog.exit_sim_time >= sim_time)
            )
        )
        raw_rows = list(uow.session.exec(ml_stmt).all())
        by_lu: dict[UUID, tuple[Any, ...]] = {}
        for row in raw_rows:
            lu_id = row[0]
            existing = by_lu.get(lu_id)
            if existing is None:
                by_lu[lu_id] = row
                continue
            row_enter, row_exit = row[18], row[19]
            ex_enter, ex_exit = existing[18], existing[19]
            if row_enter > ex_enter or (
                row_enter == ex_enter and ex_exit == sim_time and row_exit != sim_time
            ):
                by_lu[lu_id] = row
        return list(by_lu.values())

    @staticmethod
    def _normalize_sku_list(skus: Optional[Sequence[str]]) -> Optional[list[str]]:
        """Normalizes repeated or comma-separated SKU query lists preserving order."""
        if skus is None:
            return None
        parsed: list[str] = []
        seen: set[str] = set()
        for entry in skus:
            for part in str(entry).split(","):
                cleaned = part.strip()
                if cleaned and cleaned not in seen:
                    seen.add(cleaned)
                    parsed.append(cleaned)
        return parsed if parsed else None

    def _collect_full_extended_stats_in_uow(
        self,
        uow: UnitOfWork,
        st: SimulationState,
        target_sim_time: float,
        mode: Literal["LIVE", "REPLAY"],
    ) -> tuple[dict[str, int], dict[str, int], int, int, int]:
        """Collects full untruncated per-item HB/SCP maps and active station/TPO counts."""
        state_id = st.id
        if mode == "LIVE":
            hb_by_item: dict[str, int] = {}
            scp_by_item: dict[str, int] = {}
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
                        LoadingUnit.state_id == state_id,
                        LoadingUnit.current_area_type == StorageAreaType.HIGH_BAY_RESERVE,
                    )
                    .group_by(Item.item_number)
                ).all()
            )
            has_hb_lu_items = len(hb_rows) > 0
            for item_num, cnt in hb_rows:
                hb_by_item[str(item_num)] = int(cnt or 0)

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
                        LoadingUnit.state_id == state_id,
                        LoadingUnit.current_area_type == StorageAreaType.PICKING_RESERVE,
                    )
                    .group_by(Item.item_number)
                ).all()
            )
            has_pr_lu_items = len(pr_rows) > 0
            for item_num, case_sum in pr_rows:
                scp_by_item[str(item_num)] = int(case_sum or 0)

            total_stations = int(
                uow.session.scalar(
                    select(func.count(RepackingStation.id)).where(
                        RepackingStation.state_id == state_id
                    )
                )
                or 0
            )
            total_tpos = int(
                uow.session.scalar(
                    select(func.count(TransportOrder.id)).where(
                        TransportOrder.state_id == state_id
                    )
                )
                or 0
            )

            active_repacking = 0
            active_picking = 0
            if total_stations > 0:
                for st_type, cnt in uow.session.exec(
                    select(
                        RepackingStation.station_type,
                        func.count(RepackingStation.id),
                    )
                    .where(
                        RepackingStation.state_id == state_id,
                        (RepackingStation.is_busy == True)  # noqa: E712
                        | (RepackingStation.active_order_id.is_not(None)),
                    )
                    .group_by(RepackingStation.station_type)
                ).all():
                    if st_type == StationType.REPACKING:
                        active_repacking = int(cnt or 0)
                    elif st_type == StationType.PICKING:
                        active_picking = int(cnt or 0)

            active_tpos = 0
            if total_tpos > 0:
                active_tpos = int(
                    uow.session.scalar(
                        select(func.count(TransportOrder.id)).where(
                            TransportOrder.state_id == state_id,
                            TransportOrder.status == OrderStatus.IN_PROGRESS,
                        )
                    )
                    or 0
                )

            need_hb_fb = not has_hb_lu_items
            need_pr_fb = not has_pr_lu_items
            need_sta_fb = total_stations == 0
            need_tpo_fb = (total_tpos == 0) and (total_stations == 0)
            if need_hb_fb or need_pr_fb or need_sta_fb or need_tpo_fb:
                active_rows = self._load_active_movement_rows(uow, state_id, target_sim_time)
                hb_loc = StorageAreaType.HIGH_BAY_RESERVE.value
                pr_loc = StorageAreaType.PICKING_RESERVE.value
                if need_hb_fb:
                    for row in active_rows:
                        if row[13] == LUStateType.IN_STORAGE and row[14] == hb_loc:
                            hb_by_item[row[7]] = hb_by_item.get(row[7], 0) + 1
                if need_pr_fb:
                    for row in active_rows:
                        if row[13] == LUStateType.IN_STORAGE and row[14] == pr_loc:
                            scp_by_item[row[7]] = scp_by_item.get(row[7], 0) + int(row[9] or 0)
                if need_sta_fb:
                    rep_codes: set[str] = set()
                    pick_codes: set[str] = set()
                    for row in active_rows:
                        if row[13] != LUStateType.AT_STATION:
                            continue
                        loc = (row[14] or "").upper()
                        if loc.startswith(("RS-", "REP")):
                            rep_codes.add(loc)
                        elif loc.startswith(("PS-", "PICK")):
                            pick_codes.add(loc)
                    active_repacking = len(rep_codes)
                    active_picking = len(pick_codes)
                if need_tpo_fb:
                    active_tpos = sum(1 for row in active_rows if row[13] == LUStateType.IN_TRANSIT)

            return hb_by_item, scp_by_item, active_repacking, active_tpos, active_picking

        # REPLAY mode: reconstruct exact zone maps from MovementLog at target_sim_time
        active_rows = self._load_active_movement_rows(uow, state_id, target_sim_time)
        hb_by_item = {}
        scp_by_item = {}
        hb_loc = StorageAreaType.HIGH_BAY_RESERVE.value
        pr_loc = StorageAreaType.PICKING_RESERVE.value
        transit_count = 0
        rep_codes_set: set[str] = set()
        pick_codes_set: set[str] = set()
        for row in active_rows:
            st_type = row[13]
            if st_type == LUStateType.IN_STORAGE:
                if row[14] == hb_loc:
                    hb_by_item[row[7]] = hb_by_item.get(row[7], 0) + 1
                elif row[14] == pr_loc:
                    scp_by_item[row[7]] = scp_by_item.get(row[7], 0) + int(row[9] or 0)
            elif st_type == LUStateType.IN_TRANSIT:
                transit_count += 1
            elif st_type == LUStateType.AT_STATION:
                loc = (row[14] or "").upper()
                if loc.startswith(("RS-", "REP")):
                    rep_codes_set.add(loc)
                elif loc.startswith(("PS-", "PICK")):
                    pick_codes_set.add(loc)

        latest_sample = uow.session.exec(
            select(TelemetrySample)
            .where(
                TelemetrySample.state_id == state_id,
                TelemetrySample.sim_time <= target_sim_time,
            )
            .order_by(TelemetrySample.sim_time.desc())
        ).first()
        if latest_sample is not None:
            active_repacking = int(latest_sample.active_repacking_stations or 0)
            active_tpos = int(latest_sample.active_tpos or 0)
            active_picking = int(latest_sample.active_picking_stations or 0)
        else:
            active_repacking = len(rep_codes_set)
            active_tpos = transit_count
            active_picking = len(pick_codes_set)

        return hb_by_item, scp_by_item, active_repacking, active_tpos, active_picking

    def get_timeline(
        self,
        state_id: Optional[UUID] = None,
        max_points: int = 500,
        include_per_item: Optional[bool] = None,
    ) -> TimelineResponse:
        """Returns timeline time-series sparkline data and discrete event markers."""
        target_state_id = state_id or self._active_state_id
        if target_state_id is None:
            raise StateNotFoundError("No active state initialized and no state_id provided.")

        with self._lock:
            with self.db.unit_of_work() as uow:
                self._require_non_snapshot_state(uow, target_state_id)

                return self.recorder.get_timeline_response(
                    uow,
                    target_state_id,
                    max_points=max_points,
                    include_per_item=include_per_item,
                )

    def get_extended_statistics(
        self,
        state_id: Optional[UUID] = None,
        sim_time: Optional[float] = None,
        max_points: int = 500,
        skus: Optional[Sequence[str]] = None,
        top_n: Optional[int] = None,
    ) -> SimulationStatisticsDTO:
        """Returns combined LIVE/REPLAY extended statistics snapshot and bounded historical timeline."""
        target_state_id = state_id or self._active_state_id
        if target_state_id is None:
            raise StateNotFoundError("No active state initialized and no state_id provided.")

        if sim_time is not None and float(sim_time) < 0.0:
            raise InvalidRewindTargetError(
                f"Target sim_time {sim_time} cannot be negative."
            )

        requested_skus = self._normalize_sku_list(skus)
        effective_top_n_override = (
            max(1, min(100, int(top_n))) if top_n is not None else None
        )
        mode: Literal["LIVE", "REPLAY"] = "REPLAY" if sim_time is not None else "LIVE"

        with self._lock:
            with self.db.unit_of_work() as uow:
                st = self._require_non_snapshot_state(uow, target_state_id)
                if target_state_id == self._active_state_id and self._config is not None:
                    catalog_sku_count = len(self._config.items)
                else:
                    catalog_sku_count = int(
                        uow.session.scalar(
                            select(func.count(Item.id)).where(
                                Item.state_id == target_state_id
                            )
                        )
                        or 0
                    )

                # Preserve exact full-map parity for small catalogs when unfiltered
                if (
                    catalog_sku_count <= PER_ITEM_FULL_MAP_MAX_SKUS
                    and requested_skus is None
                    and effective_top_n_override is None
                ):
                    snapshot = self.get_snapshot(
                        state_id=target_state_id,
                        sim_time=sim_time,
                        mode=mode,
                    )
                    timeline = self.recorder.get_timeline_response(
                        uow,
                        target_state_id,
                        max_points=max_points,
                    )
                    ext = snapshot.extended_statistics
                    hb_active = sum(1 for v in ext.high_bay_pallets_by_item.values() if v > 0)
                    scp_active = sum(
                        1 for v in ext.scp_reserve_cases_by_item.values() if v > 0
                    )
                    return SimulationStatisticsDTO(
                        profile_name=snapshot.profile_name,
                        state_id=snapshot.state_id,
                        sim_time=snapshot.sim_time,
                        mode=mode,
                        current=ext,
                        timeline=timeline,
                        catalog_sku_count=catalog_sku_count,
                        hb_active_sku_count=hb_active,
                        scp_active_sku_count=scp_active,
                        is_truncated=False,
                    )

                target_sim_time = (
                    float(st.sim_time)
                    if sim_time is None
                    else min(float(sim_time), float(st.sim_time))
                )
                profile = uow.profiles.get_by_id(st.profile_id)
                profile_name = (
                    profile.profile_name
                    if profile is not None
                    else (self._active_profile_name or "default")
                )

                (
                    full_hb_by_item,
                    full_scp_by_item,
                    active_repacking,
                    active_tpos,
                    active_picking,
                ) = self._collect_full_extended_stats_in_uow(
                    uow, st, target_sim_time, mode
                )

                hb_active_sku_count = sum(
                    1 for v in full_hb_by_item.values() if v > 0
                )
                scp_active_sku_count = sum(
                    1 for v in full_scp_by_item.values() if v > 0
                )
                hb_pallets_total = sum(full_hb_by_item.values())
                scp_reserve_cases_total = sum(full_scp_by_item.values())

                top_limit = (
                    effective_top_n_override
                    if effective_top_n_override is not None
                    else WS_ITEM_MAP_TOP_N
                )
                selected_hb_map = _top_n_item_map(full_hb_by_item, top_limit)
                selected_scp_map = _top_n_item_map(full_scp_by_item, top_limit)
                if requested_skus:
                    for sku in requested_skus:
                        selected_hb_map[sku] = full_hb_by_item.get(sku, 0)
                        selected_scp_map[sku] = full_scp_by_item.get(sku, 0)

                hb_covered = sum(1 for v in selected_hb_map.values() if v > 0)
                scp_covered = sum(1 for v in selected_scp_map.values() if v > 0)
                is_truncated = (hb_active_sku_count > hb_covered) or (
                    scp_active_sku_count > scp_covered
                )

                current = ExtendedSimulationStatistics(
                    high_bay_pallets_total=hb_pallets_total,
                    high_bay_pallets_by_item=selected_hb_map,
                    scp_reserve_cases_total=scp_reserve_cases_total,
                    scp_reserve_cases_by_item=selected_scp_map,
                    active_repacking_stations=active_repacking,
                    active_tpos=active_tpos,
                    active_picking_stations=active_picking,
                )

                timeline = self.recorder.get_timeline_response(
                    uow,
                    target_state_id,
                    max_points=max_points,
                    include_per_item=True,
                    skus=None,
                    top_n=top_limit,
                )
                if timeline.series:
                    skus_to_reconstruct: list[str] = list(requested_skus or [])
                    if (
                        top_limit > TELEMETRY_SAMPLE_TOP_N
                        and catalog_sku_count > PER_ITEM_FULL_MAP_MAX_SKUS
                    ):
                        skus_to_reconstruct = list(
                            dict.fromkeys(
                                [
                                    *selected_hb_map.keys(),
                                    *selected_scp_map.keys(),
                                    *skus_to_reconstruct,
                                ]
                            )
                        )
                    if skus_to_reconstruct:
                        req_hb_maps, req_scp_maps = self.recorder.get_per_item_history(
                            uow,
                            target_state_id,
                            [pt.sim_time for pt in timeline.series],
                            skus=skus_to_reconstruct,
                            top_n=None,
                        )
                        requested_set = set(requested_skus or [])
                        for pt, req_hb, req_scp in zip(
                            timeline.series, req_hb_maps, req_scp_maps
                        ):
                            for k, v in req_hb.items():
                                if v > 0 or k in requested_set:
                                    pt.high_bay_pallets_by_item[k] = v
                            for k, v in req_scp.items():
                                if v > 0 or k in requested_set:
                                    pt.scp_reserve_cases_by_item[k] = v

                return SimulationStatisticsDTO(
                    profile_name=profile_name,
                    state_id=target_state_id,
                    sim_time=target_sim_time,
                    mode=mode,
                    current=current,
                    timeline=timeline,
                    catalog_sku_count=catalog_sku_count,
                    hb_active_sku_count=hb_active_sku_count,
                    scp_active_sku_count=scp_active_sku_count,
                    is_truncated=is_truncated,
                )

    @staticmethod
    def _filter_and_paginate_lu_rows(
        rows: list[tuple[Any, ...]],
        *,
        sort_key: Any,
        default_aid_type: Optional[Literal["PALLET", "TRAY"]],
        cubature_name_fn: Any,
        max_load_volume_m3_fn: Any,
        search: Optional[str],
        lu_type: Optional[str],
        sku_filter: Optional[str],
        limit: Optional[int],
        offset: int,
    ) -> tuple[list[StationaryLUSummary], int, int, Optional[int], bool]:
        """Filters, sorts, slices LU rows, and instantiates StationaryLUSummary only for the active page."""
        total_lus_count = len(rows)
        search_norm = (search or "").strip().lower()
        lu_type_norm = (lu_type or "").strip().upper() or None
        if lu_type_norm == "ALL":
            lu_type_norm = None
        sku_filter_norm = (sku_filter or "").strip().lower() or None

        if not search_norm and lu_type_norm is None and sku_filter_norm is None:
            filtered = list(rows)
        else:
            filtered = []
            for r in rows:
                aid_str = (
                    default_aid_type
                    if default_aid_type is not None
                    else ("PALLET" if r[2] == LoadingAidType.PALLET else "TRAY")
                )
                if lu_type_norm is not None:
                    if lu_type_norm == "PALLET" and aid_str != "PALLET":
                        continue
                    elif lu_type_norm == "TRAY" and aid_str != "TRAY":
                        continue
                    elif lu_type_norm == "FULL" and not r[3]:
                        continue
                    elif lu_type_norm == "PARTIAL" and r[3]:
                        continue
                    elif lu_type_norm == "INHOMOGENEOUS" and r[4]:
                        continue
                    elif lu_type_norm == "ROBOT_OK" and not r[5]:
                        continue
                    elif lu_type_norm == "MANUAL_ONLY" and r[5]:
                        continue
                    elif lu_type_norm not in (
                        "PALLET",
                        "TRAY",
                        "FULL",
                        "PARTIAL",
                        "INHOMOGENEOUS",
                        "ROBOT_OK",
                        "MANUAL_ONLY",
                    ):
                        continue

                if sku_filter_norm is not None and r[7].lower() != sku_filter_norm:
                    continue

                if search_norm:
                    cub_name = cubature_name_fn(r).lower()
                    haystack_match = (
                        search_norm in str(r[0]).lower()
                        or search_norm in r[1].lower()
                        or search_norm in (r[14] or "").lower()
                        or search_norm in cub_name
                        or search_norm in r[7].lower()
                        or search_norm in (r[8] or "").lower()
                        or (r[11] is not None and search_norm in str(r[11]).lower())
                        or (r[12] is not None and search_norm in r[12].lower())
                    )
                    if not haystack_match:
                        continue

                filtered.append(r)

        filtered_lus_count = len(filtered)
        filtered.sort(key=sort_key)

        effective_lu_limit = (
            max(1, int(limit))
            if limit is not None
            else (
                LARGE_ZONE_DEFAULT_PAGE_SIZE
                if total_lus_count > LARGE_ZONE_LU_THRESHOLD
                else None
            )
        )
        safe_offset = max(0, int(offset))
        if effective_lu_limit is None:
            paged = filtered[safe_offset:]
            has_more_lus = False
        else:
            paged = filtered[safe_offset : safe_offset + effective_lu_limit]
            has_more_lus = (safe_offset + len(paged)) < filtered_lus_count

        summaries = [
            StationaryLUSummary(
                lu_id=r[0],
                lu_barcode=r[1],
                loading_aid_type=(
                    default_aid_type
                    if default_aid_type is not None
                    else ("PALLET" if r[2] == LoadingAidType.PALLET else "TRAY")
                ),
                is_full_pallet=r[3],
                is_homogeneous=r[4],
                is_robot_compatible=r[5],
                item_number=r[7],
                pkv_code=r[8],
                cubature_name=cubature_name_fn(r),
                quantity_cases=r[9],
                quantity_layers=r[10],
                current_load_volume_m3=0.0,
                max_load_volume_m3=max_load_volume_m3_fn(r),
                allocated_order_number=r[12],
                enter_sim_time=r[18],
            )
            for r in paged
        ]
        return (
            summaries,
            total_lus_count,
            filtered_lus_count,
            effective_lu_limit,
            has_more_lus,
        )

    def _build_zone_queues_in_uow(
        self,
        uow: UnitOfWork,
        st: SimulationState,
        target_sim_time: float,
        mode: Literal["LIVE", "REPLAY"],
        transit_rows: list[tuple[Any, ...]],
        corridor_specs: list[tuple[CorridorId, str]],
        is_large_catalog: bool,
    ) -> dict[CorridorId, Any]:
        """Builds ZoneQueueSummary objects for only the corridors adjacent to a zone."""
        from warehouse_sim.backend.schemas import ZoneQueueSummary

        if (
            mode == "LIVE"
            and st.id == self._active_state_id
            and self._cached_snapshot is not None
        ):
            result_cached: dict[CorridorId, ZoneQueueSummary] = {}
            for cid, direction in corridor_specs:
                c_tel = self._cached_snapshot.corridors.get(cid)
                if c_tel is not None:
                    result_cached[cid] = ZoneQueueSummary(
                        corridor_id=cid.value,
                        direction=direction,
                        queued_count=c_tel.queued_count,
                        active_transit_count=c_tel.active_transit_count,
                        flow_rate_lus_per_min=c_tel.flow_rate_lus_per_min,
                        queued_lus=c_tel.queued_lus,
                    )
                else:
                    result_cached[cid] = ZoneQueueSummary(
                        corridor_id=cid.value,
                        direction=direction,
                        queued_count=0,
                        active_transit_count=0,
                        flow_rate_lus_per_min=0.0,
                        queued_lus=[],
                    )
            return result_cached

        needed_cids = {cid for cid, _ in corridor_specs}
        transit_counts: dict[CorridorId, int] = {cid: 0 for cid in needed_cids}
        for row in transit_rows:
            cid = row[16]
            if cid in transit_counts:
                transit_counts[cid] += 1

        t_flow_start = max(0.0, target_sim_time - 60.0)
        flow_stmt = (
            select(MovementLog.corridor_id, func.count(MovementLog.id))
            .where(
                MovementLog.state_id == st.id,
                MovementLog.corridor_id.in_(list(needed_cids)),
                MovementLog.enter_sim_time <= target_sim_time,
            )
            .where(
                (MovementLog.exit_sim_time.is_(None))
                | (MovementLog.exit_sim_time >= t_flow_start)
            )
            .group_by(MovementLog.corridor_id)
        )
        flow_by_cid: dict[CorridorId, float] = {}
        for f_cid, f_cnt in uow.session.exec(flow_stmt).all():
            if f_cid is not None:
                cid_enum = f_cid if isinstance(f_cid, CorridorId) else CorridorId(f_cid)
                flow_by_cid[cid_enum] = float(f_cnt or 0)

        is_live_queue = mode == "LIVE" or target_sim_time >= st.sim_time
        if is_live_queue:
            queued_tpo_stmt = select(TransportOrder).where(
                TransportOrder.state_id == st.id,
                TransportOrder.status == OrderStatus.WAITING_FOR_TRANSPORT,
            )
        else:
            queued_tpo_stmt = (
                select(TransportOrder)
                .where(
                    TransportOrder.state_id == st.id,
                    TransportOrder.status != OrderStatus.CANCELLED,
                    TransportOrder.release_time <= target_sim_time,
                )
                .where(
                    (TransportOrder.start_time.is_(None))
                    | (TransportOrder.start_time > target_sim_time)
                )
            )
        queued_tpos = list(uow.session.exec(queued_tpo_stmt).all())

        queued_by_cid: dict[CorridorId, list[TransportOrder]] = {
            cid: [] for cid in needed_cids
        }
        for tpo in queued_tpos:
            try:
                tpo_cid = self.recorder.resolve_corridor_id(
                    tpo.source_zone, tpo.target_zone
                )
            except Exception:
                continue
            if tpo_cid in queued_by_cid:
                queued_by_cid[tpo_cid].append(tpo)

        high_speed_aggregation = (
            mode == "LIVE" and st.speed_multiplier >= 1000.0
        )
        if high_speed_aggregation:
            queued_cap = 0
        elif is_large_catalog:
            queued_cap = WS_QUEUED_LU_LIMIT
        else:
            queued_cap = 20

        selected_queued_by_cid: dict[CorridorId, list[TransportOrder]] = {}
        needed_pio_ids: set[UUID] = set()
        needed_rpo_ids: set[UUID] = set()
        needed_lu_ids: list[UUID] = []
        for cid, _ in corridor_specs:
            matching = queued_by_cid[cid]
            matching.sort(
                key=lambda t: (
                    t.release_time if t.release_time is not None else 0.0,
                    t.priority if t.priority is not None else 0,
                    t.tpo_number or "",
                )
            )
            sel = matching[:queued_cap] if queued_cap > 0 else []
            selected_queued_by_cid[cid] = sel
            for q_tpo in sel:
                if q_tpo.related_pio_id:
                    needed_pio_ids.add(q_tpo.related_pio_id)
                if q_tpo.related_rpo_id:
                    needed_rpo_ids.add(q_tpo.related_rpo_id)
                if q_tpo.lu_id:
                    needed_lu_ids.append(q_tpo.lu_id)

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

        queued_lu_attrs = self.recorder._batch_load_queued_lu_attrs(
            uow, list(dict.fromkeys(needed_lu_ids))
        )

        aid_defaults = {
            CorridorId.CORRIDOR_A_FORWARD: "PALLET",
            CorridorId.CORRIDOR_A_RETURN: "PALLET",
            CorridorId.CORRIDOR_B: "TRAY",
            CorridorId.CORRIDOR_C: "TRAY",
            CorridorId.CORRIDOR_D: "PALLET",
        }
        result: dict[CorridorId, ZoneQueueSummary] = {}
        for cid, direction in corridor_specs:
            q_lus: list[QueuedLU] = []
            for q_tpo in selected_queued_by_cid[cid]:
                attrs = queued_lu_attrs.get(q_tpo.lu_id) if q_tpo.lu_id else None
                if attrs is not None:
                    q_aid_type, q_item_num, q_qty_cases = attrs
                else:
                    q_aid_type = aid_defaults.get(cid, "PALLET")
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
                        release_time=(
                            q_tpo.release_time if q_tpo.release_time is not None else 0.0
                        ),
                    )
                )
            result[cid] = ZoneQueueSummary(
                corridor_id=cid.value,
                direction=direction,
                queued_count=len(queued_by_cid[cid]),
                active_transit_count=transit_counts[cid],
                flow_rate_lus_per_min=flow_by_cid.get(cid, 0.0),
                queued_lus=q_lus,
            )
        return result

    def _build_station_cards_in_uow(
        self,
        uow: UnitOfWork,
        st: SimulationState,
        target_sim_time: float,
        mode: Literal["LIVE", "REPLAY"],
        station_type: StationType,
        sta_entities: list[RepackingStation],
        station_rows: list[tuple[Any, ...]],
        transit_rows: list[tuple[Any, ...]],
        current_trays: int,
        max_trays: int,
    ) -> dict[UUID, StationCardState]:
        """Builds StationCardState map for a single zone's station type without full snapshot rebuild."""
        if (
            mode == "LIVE"
            and st.id == self._active_state_id
            and self._cached_snapshot is not None
        ):
            cards = (
                self._cached_snapshot.repacking_stations
                if station_type == StationType.REPACKING
                else self._cached_snapshot.picking_stations
            )
            return {c.station_id: c for c in cards}

        station_log_by_code: dict[str, tuple[Any, ...]] = {}
        for row in station_rows:
            station_log_by_code.setdefault(row[14], row)

        inbound_log_by_target: dict[str, tuple[Any, ...]] = {}
        for row in transit_rows:
            if row[15]:
                inbound_log_by_target.setdefault(row[15], row)

        inbound_reserved = sum(
            1 for row in transit_rows if row[16] == CorridorId.CORRIDOR_B
        )
        station_ids = [s.id for s in sta_entities]
        active_order_ids = [
            s.active_order_id for s in sta_entities if s.active_order_id is not None
        ]

        rpo_by_id: dict[UUID, RepackingOrder] = {}
        rpo_by_station: dict[UUID, RepackingOrder] = {}
        pio_by_id: dict[UUID, PickingOrder] = {}
        pio_by_station: dict[UUID, PickingOrder] = {}
        pio_lines_by_pio_id: dict[UUID, list[tuple[int, int]]] = {}

        if station_type == StationType.REPACKING and station_ids:
            rpo_cond = RepackingOrder.target_station_id.in_(
                station_ids
            ) & RepackingOrder.status.in_(
                [
                    OrderStatus.WAITING_FOR_TRANSPORT,
                    OrderStatus.IN_PROGRESS,
                    OrderStatus.BLOCKED,
                ]
            )
            if active_order_ids:
                rpo_cond = rpo_cond | RepackingOrder.id.in_(active_order_ids)
            for r in uow.session.exec(
                select(RepackingOrder).where(
                    RepackingOrder.state_id == st.id, rpo_cond
                )
            ).all():
                rpo_by_id[r.id] = r
                if r.target_station_id is not None:
                    rpo_by_station.setdefault(r.target_station_id, r)
        elif station_type == StationType.PICKING and station_ids:
            pio_cond = PickingOrder.target_station_id.in_(
                station_ids
            ) & PickingOrder.status.in_(
                [OrderStatus.WAITING_FOR_TRANSPORT, OrderStatus.IN_PROGRESS]
            )
            if active_order_ids:
                pio_cond = pio_cond | PickingOrder.id.in_(active_order_ids)
            matched_pio_ids: set[UUID] = set()
            for p in uow.session.exec(
                select(PickingOrder).where(PickingOrder.state_id == st.id, pio_cond)
            ).all():
                pio_by_id[p.id] = p
                matched_pio_ids.add(p.id)
                if p.target_station_id is not None:
                    pio_by_station.setdefault(p.target_station_id, p)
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

        card_by_id: dict[UUID, StationCardState] = {}
        for st_ent in sta_entities:
            lu_at_station = station_log_by_code.get(st_ent.station_code)
            inbound_lu = inbound_log_by_target.get(st_ent.station_code)
            rpo = (
                (rpo_by_id.get(st_ent.active_order_id) if st_ent.active_order_id else None)
                or rpo_by_station.get(st_ent.id)
                if station_type == StationType.REPACKING
                else None
            )
            pio = (
                (pio_by_id.get(st_ent.active_order_id) if st_ent.active_order_id else None)
                or pio_by_station.get(st_ent.id)
                if station_type == StationType.PICKING
                else None
            )

            is_blocked = False
            if station_type == StationType.REPACKING and rpo:
                if rpo.status == OrderStatus.BLOCKED:
                    is_blocked = True
                elif (current_trays + inbound_reserved >= max_trays) and (
                    lu_at_station is not None or st_ent.is_busy
                ):
                    is_blocked = True

            is_waiting = False
            if not is_blocked:
                if inbound_lu is not None and lu_at_station is None:
                    is_waiting = True
                elif (
                    rpo
                    and rpo.status == OrderStatus.WAITING_FOR_TRANSPORT
                    and lu_at_station is None
                ):
                    is_waiting = True
                elif (
                    pio
                    and pio.status == OrderStatus.WAITING_FOR_TRANSPORT
                    and lu_at_station is None
                ):
                    is_waiting = True

            if is_blocked:
                v_status = StationVisualStatus.BLOCKED_BY_RESERVE_CAPACITY
            elif is_waiting:
                v_status = StationVisualStatus.WAITING_FOR_LU
            elif (
                lu_at_station is not None or st_ent.is_busy
            ) and station_type == StationType.REPACKING:
                v_status = StationVisualStatus.REPACKING
            elif (
                lu_at_station is not None or st_ent.is_busy
            ) and station_type == StationType.PICKING:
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
                progress_pct = min(
                    100.0,
                    max(0.0, round(100.0 * progress_completed / progress_total, 2)),
                )
                planned_start = rpo.planned_start_time
                latest_finish = rpo.latest_finish_time
                if latest_finish is not None:
                    staging_countdown = max(0.0, latest_finish - target_sim_time)
            elif pio:
                active_order_id = pio.id
                active_order_number = pio.pio_number
                lines = pio_lines_by_pio_id.get(pio.id, [])
                progress_completed = sum(cp for cp, _ in lines)
                progress_total = max(1, sum(cr for _, cr in lines))
                progress_pct = min(
                    100.0,
                    max(0.0, round(100.0 * progress_completed / progress_total, 2)),
                )
                planned_start = pio.planned_start_time
                latest_finish = pio.latest_finish_time
                if latest_finish is not None:
                    staging_countdown = max(0.0, latest_finish - target_sim_time)

            card_by_id[st_ent.id] = StationCardState(
                station_id=st_ent.id,
                station_code=st_ent.station_code,
                station_type=(
                    "REPACKING" if station_type == StationType.REPACKING else "PICKING"
                ),
                operator_type=(
                    "ROBOT" if st_ent.operator_type.value == "ROBOT" else "WORKER"
                ),
                status=v_status,
                active_order_id=active_order_id,
                active_order_number=active_order_number,
                current_lu_id=lu_at_station[0] if lu_at_station else None,
                current_lu_barcode=lu_at_station[1] if lu_at_station else None,
                progress_completed=progress_completed,
                progress_total=progress_total,
                progress_pct=progress_pct,
                planned_start_time=planned_start,
                latest_finish_time=latest_finish,
                staging_countdown_s=staging_countdown,
            )

        return card_by_id

    def get_zone_detail(
        self,
        zone_id: str,
        state_id: Optional[UUID] = None,
        sim_time: Optional[float] = None,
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
        from warehouse_sim.backend.schemas import (
            ZoneDetailResponse,
            ZoneQueueSummary,
            ZoneStationDetail,
        )

        canonical_map: dict[str, str] = {
            # Zone 1
            "zone_1_high_bay": "ZONE_1_HIGH_BAY",
            "zone-1-high-bay": "ZONE_1_HIGH_BAY",
            "zone_1_hb": "ZONE_1_HIGH_BAY",
            "zone-1-hb": "ZONE_1_HIGH_BAY",
            "high_bay": "ZONE_1_HIGH_BAY",
            "high_bay_reserve": "ZONE_1_HIGH_BAY",
            "zone_1": "ZONE_1_HIGH_BAY",
            "zone-1": "ZONE_1_HIGH_BAY",
            "high-bay": "ZONE_1_HIGH_BAY",
            "high-bay-reserve": "ZONE_1_HIGH_BAY",
            # Zone 2
            "zone_2_repacking": "ZONE_2_REPACKING",
            "zone-2-repacking": "ZONE_2_REPACKING",
            "repacking": "ZONE_2_REPACKING",
            "repacking_stations": "ZONE_2_REPACKING",
            "zone_2": "ZONE_2_REPACKING",
            "zone-2": "ZONE_2_REPACKING",
            "repacking-stations": "ZONE_2_REPACKING",
            # Zone 3
            "zone_3_scp_reserve": "ZONE_3_SCP_RESERVE",
            "zone-3-scp-reserve": "ZONE_3_SCP_RESERVE",
            "zone_3_scp": "ZONE_3_SCP_RESERVE",
            "zone-3-scp": "ZONE_3_SCP_RESERVE",
            "scp_reserve": "ZONE_3_SCP_RESERVE",
            "picking_reserve": "ZONE_3_SCP_RESERVE",
            "reserve": "ZONE_3_SCP_RESERVE",
            "zone_3": "ZONE_3_SCP_RESERVE",
            "zone-3": "ZONE_3_SCP_RESERVE",
            "scp-reserve": "ZONE_3_SCP_RESERVE",
            "picking-reserve": "ZONE_3_SCP_RESERVE",
            # Zone 4
            "zone_4_picking": "ZONE_4_PICKING",
            "zone-4-picking": "ZONE_4_PICKING",
            "picking": "ZONE_4_PICKING",
            "picking_stations": "ZONE_4_PICKING",
            "zone_4": "ZONE_4_PICKING",
            "zone-4": "ZONE_4_PICKING",
            "picking-stations": "ZONE_4_PICKING",
            # Zone 5
            "zone_5_shipping_buffer": "ZONE_5_SHIPPING_BUFFER",
            "zone-5-shipping-buffer": "ZONE_5_SHIPPING_BUFFER",
            "shipping": "ZONE_5_SHIPPING_BUFFER",
            "shipping_buffer": "ZONE_5_SHIPPING_BUFFER",
            "zone_5": "ZONE_5_SHIPPING_BUFFER",
            "zone-5": "ZONE_5_SHIPPING_BUFFER",
            "shipping-buffer": "ZONE_5_SHIPPING_BUFFER",
        }
        canonical_ids = {
            "ZONE_1_HIGH_BAY",
            "ZONE_2_REPACKING",
            "ZONE_3_SCP_RESERVE",
            "ZONE_4_PICKING",
            "ZONE_5_SHIPPING_BUFFER",
        }
        display_names = {
            "ZONE_1_HIGH_BAY": "High Bay Pallet Reserve",
            "ZONE_2_REPACKING": "Repacking Stations",
            "ZONE_3_SCP_RESERVE": "SCP Picking Reserve",
            "ZONE_4_PICKING": "Picking Stations",
            "ZONE_5_SHIPPING_BUFFER": "Shipping Buffer",
        }

        cleaned = zone_id.strip()
        cleaned_upper = cleaned.upper().replace("-", "_")
        if cleaned_upper in canonical_ids:
            canonical_id = cleaned_upper
        else:
            normalized = cleaned.lower()
            if normalized in canonical_map:
                canonical_id = canonical_map[normalized]
            else:
                raise ValueError(f"Unknown zone_id: '{zone_id}'")

        target_state_id = state_id or self._active_state_id
        if target_state_id is None:
            raise StateNotFoundError("No active state initialized and no state_id provided.")

        if sim_time is not None and float(sim_time) < 0.0:
            raise InvalidRewindTargetError(
                f"Target sim_time {sim_time} cannot be negative."
            )

        with self._lock:
            with self.db.unit_of_work() as uow:
                st = self._require_non_snapshot_state(uow, target_state_id)
                T = (
                    min(float(sim_time), float(st.sim_time))
                    if sim_time is not None
                    else float(st.sim_time)
                )
                sim_time_formatted = format_sim_time(T)
                mode: Literal["LIVE", "REPLAY"] = "REPLAY" if sim_time is not None else "LIVE"
                profile_id_str = self._active_profile_name or st.state_name

                active_rows = self._load_active_movement_rows(uow, target_state_id, T)
                hb_loc = StorageAreaType.HIGH_BAY_RESERVE.value
                pr_loc = StorageAreaType.PICKING_RESERVE.value
                sb_loc = StorageAreaType.SHIPPING_BUFFER.value

                high_bay_rows: list[tuple[Any, ...]] = []
                reserve_rows: list[tuple[Any, ...]] = []
                shipping_rows: list[tuple[Any, ...]] = []
                station_rows: list[tuple[Any, ...]] = []
                transit_rows: list[tuple[Any, ...]] = []
                for row in active_rows:
                    st_type = row[13]
                    if st_type == LUStateType.IN_STORAGE:
                        loc = row[14]
                        if loc == hb_loc:
                            high_bay_rows.append(row)
                        elif loc == pr_loc:
                            reserve_rows.append(row)
                        elif loc == sb_loc:
                            shipping_rows.append(row)
                    elif st_type == LUStateType.AT_STATION:
                        station_rows.append(row)
                    elif st_type == LUStateType.IN_TRANSIT:
                        transit_rows.append(row)

                zone_corridor_specs: dict[
                    str,
                    tuple[list[tuple[CorridorId, str]], list[tuple[CorridorId, str]]],
                ] = {
                    "ZONE_1_HIGH_BAY": (
                        [(CorridorId.CORRIDOR_A_RETURN, "ZONE_2 -> ZONE_1")],
                        [(CorridorId.CORRIDOR_A_FORWARD, "ZONE_1 -> ZONE_2")],
                    ),
                    "ZONE_2_REPACKING": (
                        [(CorridorId.CORRIDOR_A_FORWARD, "ZONE_1 -> ZONE_2")],
                        [
                            (CorridorId.CORRIDOR_B, "ZONE_2 -> ZONE_3"),
                            (CorridorId.CORRIDOR_A_RETURN, "ZONE_2 -> ZONE_1"),
                        ],
                    ),
                    "ZONE_3_SCP_RESERVE": (
                        [(CorridorId.CORRIDOR_B, "ZONE_2 -> ZONE_3")],
                        [(CorridorId.CORRIDOR_C, "ZONE_3 -> ZONE_4")],
                    ),
                    "ZONE_4_PICKING": (
                        [(CorridorId.CORRIDOR_C, "ZONE_3 -> ZONE_4")],
                        [(CorridorId.CORRIDOR_D, "ZONE_4 -> ZONE_5")],
                    ),
                    "ZONE_5_SHIPPING_BUFFER": (
                        [(CorridorId.CORRIDOR_D, "ZONE_4 -> ZONE_5")],
                        [],
                    ),
                }
                in_specs, out_specs = zone_corridor_specs[canonical_id]
                catalog_sku_count = (
                    len(self._config.items)
                    if (
                        target_state_id == self._active_state_id
                        and self._config is not None
                    )
                    else int(
                        uow.session.scalar(
                            select(func.count(Item.id)).where(
                                Item.state_id == target_state_id
                            )
                        )
                        or 0
                    )
                )
                is_large_catalog = catalog_sku_count > PER_ITEM_FULL_MAP_MAX_SKUS
                queue_map = self._build_zone_queues_in_uow(
                    uow,
                    st,
                    T,
                    mode,
                    transit_rows,
                    [*in_specs, *out_specs],
                    is_large_catalog=is_large_catalog,
                )
                inbound_queues: list[ZoneQueueSummary] = [
                    queue_map[cid] for cid, _ in in_specs
                ]
                outbound_queues: list[ZoneQueueSummary] = [
                    queue_map[cid] for cid, _ in out_specs
                ]

                sku_breakdown: list[SKUBreakdownItem] = []
                stationary_lus: list[StationaryLUSummary] = []
                stations: list[ZoneStationDetail] = []
                metrics: dict[str, Any] = {}
                extra: dict[str, Any] = {}

                total_lus_count = 0
                filtered_lus_count = 0
                effective_lu_limit: Optional[int] = None
                has_more_lus = False
                total_skus_count: Optional[int] = None
                filtered_skus_count: Optional[int] = None
                effective_sku_limit: Optional[int] = None
                has_more_skus = False
                safe_offset = max(0, int(offset))
                safe_sku_offset = max(0, int(sku_offset))
                sku_search_norm = (sku_search or "").strip().lower()

                if canonical_id == "ZONE_1_HIGH_BAY":
                    hb_total_pallets = len(high_bay_rows)
                    hb_full_pallets = sum(1 for r in high_bay_rows if r[3])
                    hb_partial_pallets = hb_total_pallets - hb_full_pallets
                    hb_total_cases = sum(int(r[9] or 0) for r in high_bay_rows)

                    hb_by_item_id: dict[UUID, list[tuple[Any, ...]]] = {}
                    hb_by_item_num: dict[str, list[tuple[Any, ...]]] = {}
                    for r in high_bay_rows:
                        if r[6] is not None:
                            hb_by_item_id.setdefault(r[6], []).append(r)
                        hb_by_item_num.setdefault(r[7], []).append(r)

                    catalog_rows = list(
                        uow.session.exec(
                            select(
                                Item.id,
                                Item.item_number,
                                Item.name,
                                Item.abc_class,
                            )
                            .where(Item.state_id == target_state_id)
                            .order_by(Item.item_number)
                        ).all()
                    )

                    # Aggregate zone-wide SKU counts before search/slicing
                    all_sku_entries: list[
                        tuple[int, int, str, UUID, str, str, int]
                    ] = []
                    if catalog_rows:
                        for it_id, it_num, it_name, it_abc in catalog_rows:
                            by_id = hb_by_item_id.get(it_id)
                            by_num = hb_by_item_num.get(it_num)
                            if by_id is None:
                                sk_rows = by_num or []
                            elif by_num is None or (
                                len(by_id) == len(by_num)
                                and all(a is b for a, b in zip(by_id, by_num))
                            ):
                                sk_rows = by_id
                            else:
                                seen_lu: set[UUID] = set()
                                sk_rows = []
                                for r in by_id:
                                    if r[0] not in seen_lu:
                                        seen_lu.add(r[0])
                                        sk_rows.append(r)
                                for r in by_num:
                                    if r[0] not in seen_lu:
                                        seen_lu.add(r[0])
                                        sk_rows.append(r)
                            p_cnt = len(sk_rows)
                            f_cnt = sum(1 for r in sk_rows if r[3])
                            t_cases = sum(int(r[9] or 0) for r in sk_rows)
                            all_sku_entries.append(
                                (p_cnt, t_cases, it_num, it_id, it_name, it_abc, f_cnt)
                            )
                    else:
                        for it_num, sk_rows in hb_by_item_num.items():
                            first_r = sk_rows[0]
                            p_cnt = len(sk_rows)
                            f_cnt = sum(1 for r in sk_rows if r[3])
                            t_cases = sum(int(r[9] or 0) for r in sk_rows)
                            all_sku_entries.append(
                                (
                                    p_cnt,
                                    t_cases,
                                    it_num,
                                    first_r[6] or first_r[0],
                                    it_num,
                                    "A",
                                    f_cnt,
                                )
                            )

                    total_skus_count = len(all_sku_entries)
                    if sku_search_norm:
                        filtered_sku_entries = [
                            e
                            for e in all_sku_entries
                            if sku_search_norm in e[2].lower()
                            or sku_search_norm in e[4].lower()
                        ]
                    else:
                        filtered_sku_entries = all_sku_entries
                    filtered_skus_count = len(filtered_sku_entries)
                    filtered_sku_entries.sort(key=lambda e: (-e[0], e[2]))

                    effective_sku_limit = (
                        max(1, int(sku_limit))
                        if sku_limit is not None
                        else (
                            LARGE_ZONE_DEFAULT_PAGE_SIZE
                            if total_skus_count > LARGE_ZONE_SKU_THRESHOLD
                            else None
                        )
                    )
                    if effective_sku_limit is None:
                        paged_sku_entries = filtered_sku_entries[safe_sku_offset:]
                        has_more_skus = False
                    else:
                        paged_sku_entries = filtered_sku_entries[
                            safe_sku_offset : safe_sku_offset + effective_sku_limit
                        ]
                        has_more_skus = (
                            safe_sku_offset + len(paged_sku_entries)
                        ) < filtered_skus_count

                    sku_breakdown = [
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
                        for p_cnt, t_cases, it_num, it_id, it_name, it_abc, f_cnt in paged_sku_entries
                    ]

                    (
                        stationary_lus,
                        total_lus_count,
                        filtered_lus_count,
                        effective_lu_limit,
                        has_more_lus,
                    ) = self._filter_and_paginate_lu_rows(
                        high_bay_rows,
                        sort_key=lambda r: (r[3], r[1]),
                        default_aid_type=None,
                        cubature_name_fn=lambda _r: "STANDARD_PALLET",
                        max_load_volume_m3_fn=lambda _r: 1.5,
                        search=search,
                        lu_type=lu_type,
                        sku_filter=sku_filter,
                        limit=limit,
                        offset=safe_offset,
                    )
                    metrics = {
                        "total_pallets": hb_total_pallets,
                        "full_pallets_count": hb_full_pallets,
                        "partial_pallets_count": hb_partial_pallets,
                        "total_cases": hb_total_cases,
                        "active_sku_count": total_skus_count,
                    }

                elif canonical_id == "ZONE_2_REPACKING":
                    sta_entities = list(
                        uow.session.exec(
                            select(RepackingStation)
                            .where(
                                RepackingStation.state_id == target_state_id,
                                RepackingStation.station_type == StationType.REPACKING,
                            )
                            .order_by(RepackingStation.station_code)
                        ).all()
                    )
                    pr_area = uow.session.exec(
                        select(StorageArea).where(
                            StorageArea.state_id == target_state_id,
                            StorageArea.area_type == StorageAreaType.PICKING_RESERVE,
                        )
                    ).first()
                    profile = uow.profiles.get_by_id(st.profile_id)
                    profile_meta = self.recorder._get_profile_metadata(profile)
                    max_trays = (
                        pr_area.max_capacity_units
                        if (pr_area and pr_area.max_capacity_units)
                        else profile_meta["max_trays_config"]
                    )
                    card_by_id = self._build_station_cards_in_uow(
                        uow,
                        st,
                        T,
                        mode,
                        StationType.REPACKING,
                        sta_entities,
                        station_rows,
                        transit_rows,
                        current_trays=len(reserve_rows),
                        max_trays=max_trays,
                    )

                    station_details: list[ZoneStationDetail] = []
                    for st_ent in sta_entities:
                        c = card_by_id.get(st_ent.id)
                        active_order_id = c.active_order_id if c else st_ent.active_order_id
                        active_order_num = c.active_order_number if c else None
                        order_type: Optional[Literal["RPO", "PIO"]] = (
                            "RPO" if active_order_id else None
                        )
                        order_details = None
                        if active_order_id:
                            rpo = uow.session.get(RepackingOrder, active_order_id)
                            if rpo:
                                active_order_num = rpo.rpo_number
                                effective_layers = (
                                    c.progress_completed if c else rpo.layers_completed
                                )
                                cases_per_layer = (
                                    (rpo.cases_to_yield // rpo.layers_to_repack)
                                    if rpo.layers_to_repack
                                    else 0
                                )
                                order_details = {
                                    "order_id": str(rpo.id),
                                    "rpo_number": rpo.rpo_number,
                                    "item_id": str(rpo.item_id) if rpo.item_id else None,
                                    "layers_to_repack": rpo.layers_to_repack,
                                    "layers_completed": effective_layers,
                                    "cases_to_yield": rpo.cases_to_yield,
                                    "cases_yielded": effective_layers * cases_per_layer,
                                    "status": (
                                        rpo.status.value
                                        if hasattr(rpo.status, "value")
                                        else str(rpo.status)
                                    ),
                                }

                        station_details.append(
                            ZoneStationDetail(
                                station_id=st_ent.id,
                                station_code=st_ent.station_code,
                                station_type="REPACKING",
                                operator_type=(
                                    "ROBOT"
                                    if st_ent.operator_type.value == "ROBOT"
                                    else "WORKER"
                                ),
                                status=(
                                    c.status
                                    if c
                                    else (
                                        StationVisualStatus.REPACKING
                                        if st_ent.is_busy
                                        else StationVisualStatus.IDLE
                                    )
                                ),
                                is_busy=st_ent.is_busy,
                                active_order_id=active_order_id,
                                active_order_number=active_order_num,
                                order_type=order_type,
                                current_lu_id=c.current_lu_id if c else None,
                                current_lu_barcode=c.current_lu_barcode if c else None,
                                progress_completed=c.progress_completed if c else 0,
                                progress_total=c.progress_total if c else 1,
                                progress_pct=c.progress_pct if c else 0.0,
                                processing_time_per_unit_s=st_ent.processing_time_per_unit_s,
                                staging_countdown_s=c.staging_countdown_s if c else None,
                                order_details=order_details,
                            )
                        )
                    stations = station_details
                    st_codes = {s.station_code for s in sta_entities}
                    zone_station_rows = [
                        r for r in station_rows if r[14] in st_codes
                    ]
                    (
                        stationary_lus,
                        total_lus_count,
                        filtered_lus_count,
                        effective_lu_limit,
                        has_more_lus,
                    ) = self._filter_and_paginate_lu_rows(
                        zone_station_rows,
                        sort_key=lambda r: r[1],
                        default_aid_type=None,
                        cubature_name_fn=lambda r: r[14],
                        max_load_volume_m3_fn=lambda r: (
                            1.5 if r[2] == LoadingAidType.PALLET else 0.05
                        ),
                        search=search,
                        lu_type=lu_type,
                        sku_filter=sku_filter,
                        limit=limit,
                        offset=safe_offset,
                    )
                    metrics = {
                        "total_stations": len(sta_entities),
                        "busy_stations": sum(1 for s in sta_entities if s.is_busy),
                        "idle_stations": sum(1 for s in sta_entities if not s.is_busy),
                        "robot_stations": sum(
                            1 for s in sta_entities if s.operator_type.value == "ROBOT"
                        ),
                        "worker_stations": sum(
                            1 for s in sta_entities if s.operator_type.value == "WORKER"
                        ),
                    }

                elif canonical_id == "ZONE_3_SCP_RESERVE":
                    profile = uow.profiles.get_by_id(st.profile_id)
                    profile_meta = self.recorder._get_profile_metadata(profile)
                    target_hos = profile_meta["target_hos"]
                    max_trays_config = profile_meta["max_trays_config"]
                    pr_area = uow.session.exec(
                        select(StorageArea).where(
                            StorageArea.state_id == target_state_id,
                            StorageArea.area_type == StorageAreaType.PICKING_RESERVE,
                        )
                    ).first()
                    max_trays = (
                        pr_area.max_capacity_units
                        if (pr_area and pr_area.max_capacity_units)
                        else max_trays_config
                    )
                    current_trays = len(reserve_rows)
                    inbound_reserved = sum(
                        1 for r in transit_rows if r[16] == CorridorId.CORRIDOR_B
                    )
                    utilization_pct = (
                        round(100.0 * current_trays / max_trays, 2)
                        if max_trays > 0
                        else 0.0
                    )
                    latest_sample = uow.session.exec(
                        select(TelemetrySample)
                        .where(
                            TelemetrySample.state_id == target_state_id,
                            TelemetrySample.sim_time <= T,
                        )
                        .order_by(TelemetrySample.sim_time.desc())
                    ).first()
                    if mode == "LIVE":
                        hours_of_supply = (
                            st.hours_of_supply if st.hours_of_supply is not None else 0.0
                        )
                    else:
                        hours_of_supply = (
                            latest_sample.hours_of_supply
                            if latest_sample and latest_sample.hours_of_supply is not None
                            else (st.hours_of_supply or 0.0)
                        )
                    has_active_pio_demand = (
                        uow.session.exec(
                            select(PickingOrder.id)
                            .where(
                                PickingOrder.state_id == target_state_id,
                                PickingOrder.status != OrderStatus.COMPLETED,
                            )
                            .limit(1)
                        ).first()
                        is not None
                    )
                    if utilization_pct >= 95.0 or (
                        hours_of_supply < 0.25 * target_hos and has_active_pio_demand
                    ):
                        health_level = "CRIMSON"
                    elif (80.0 <= utilization_pct < 95.0) or (
                        0.25 * target_hos <= hours_of_supply < 0.60 * target_hos
                    ):
                        health_level = "AMBER"
                    else:
                        health_level = "EMERALD"

                    full_sku_tray_counts: dict[str, int] = {}
                    for r in reserve_rows:
                        full_sku_tray_counts[r[7]] = full_sku_tray_counts.get(r[7], 0) + 1
                    stocked_sku_count = len(full_sku_tray_counts)
                    total_skus_count = stocked_sku_count

                    if sku_search_norm:
                        if (
                            target_state_id == self._active_state_id
                            and self._config is not None
                        ):
                            _, name_lower_map = self._get_catalog_index()
                        else:
                            name_lower_map = {
                                str(it_num): str(it_name).lower()
                                for it_num, it_name in uow.session.exec(
                                    select(Item.item_number, Item.name).where(
                                        Item.state_id == target_state_id
                                    )
                                ).all()
                            }
                        filtered_sku_pairs = [
                            (it_num, cnt)
                            for it_num, cnt in full_sku_tray_counts.items()
                            if sku_search_norm in it_num.lower()
                            or sku_search_norm in name_lower_map.get(it_num, "")
                        ]
                    else:
                        filtered_sku_pairs = list(full_sku_tray_counts.items())

                    filtered_skus_count = len(filtered_sku_pairs)
                    filtered_sku_pairs.sort(key=lambda kv: (-kv[1], kv[0]))

                    effective_sku_limit = (
                        max(1, int(sku_limit))
                        if sku_limit is not None
                        else (
                            LARGE_ZONE_DEFAULT_PAGE_SIZE
                            if total_skus_count > LARGE_ZONE_SKU_THRESHOLD
                            else None
                        )
                    )
                    if effective_sku_limit is None:
                        paged_sku_pairs = filtered_sku_pairs[safe_sku_offset:]
                        has_more_skus = False
                    else:
                        paged_sku_pairs = filtered_sku_pairs[
                            safe_sku_offset : safe_sku_offset + effective_sku_limit
                        ]
                        has_more_skus = (
                            safe_sku_offset + len(paged_sku_pairs)
                        ) < filtered_skus_count

                    (
                        stationary_lus,
                        total_lus_count,
                        filtered_lus_count,
                        effective_lu_limit,
                        has_more_lus,
                    ) = self._filter_and_paginate_lu_rows(
                        reserve_rows,
                        sort_key=lambda r: r[1],
                        default_aid_type="TRAY",
                        cubature_name_fn=lambda _r: "STANDARD_TRAY",
                        max_load_volume_m3_fn=lambda _r: 0.05,
                        search=search,
                        lu_type=lu_type,
                        sku_filter=sku_filter,
                        limit=limit,
                        offset=safe_offset,
                    )
                    metrics = {
                        "current_trays": current_trays,
                        "inbound_reserved_trays": inbound_reserved,
                        "max_trays": max_trays,
                        "utilization_pct": utilization_pct,
                        "hours_of_supply": hours_of_supply,
                        "target_hours_of_supply": target_hos,
                        "health_level": health_level,
                        "stocked_sku_count": stocked_sku_count,
                        "sku_tray_counts": dict(paged_sku_pairs),
                    }

                elif canonical_id == "ZONE_4_PICKING":
                    sta_entities = list(
                        uow.session.exec(
                            select(RepackingStation)
                            .where(
                                RepackingStation.state_id == target_state_id,
                                RepackingStation.station_type == StationType.PICKING,
                            )
                            .order_by(RepackingStation.station_code)
                        ).all()
                    )
                    card_by_id = self._build_station_cards_in_uow(
                        uow,
                        st,
                        T,
                        mode,
                        StationType.PICKING,
                        sta_entities,
                        station_rows,
                        transit_rows,
                        current_trays=0,
                        max_trays=0,
                    )

                    station_details = []
                    for st_ent in sta_entities:
                        c = card_by_id.get(st_ent.id)
                        active_order_id = c.active_order_id if c else st_ent.active_order_id
                        active_order_num = c.active_order_number if c else None
                        order_type = "PIO" if active_order_id else None
                        order_details = None
                        if active_order_id:
                            pio = uow.session.get(PickingOrder, active_order_id)
                            if pio:
                                active_order_num = pio.pio_number
                                order_details = {
                                    "order_id": str(pio.id),
                                    "pio_number": pio.pio_number,
                                    "customer_number": getattr(pio, "customer_number", None),
                                    "status": (
                                        pio.status.value
                                        if hasattr(pio.status, "value")
                                        else str(pio.status)
                                    ),
                                    "cases_required": c.progress_total if c else 1,
                                    "cases_picked": c.progress_completed if c else 0,
                                }

                        station_details.append(
                            ZoneStationDetail(
                                station_id=st_ent.id,
                                station_code=st_ent.station_code,
                                station_type="PICKING",
                                operator_type=(
                                    "ROBOT"
                                    if st_ent.operator_type.value == "ROBOT"
                                    else "WORKER"
                                ),
                                status=(
                                    c.status
                                    if c
                                    else (
                                        StationVisualStatus.PICKING
                                        if st_ent.is_busy
                                        else StationVisualStatus.IDLE
                                    )
                                ),
                                is_busy=st_ent.is_busy,
                                active_order_id=active_order_id,
                                active_order_number=active_order_num,
                                order_type=order_type,
                                current_lu_id=c.current_lu_id if c else None,
                                current_lu_barcode=c.current_lu_barcode if c else None,
                                progress_completed=c.progress_completed if c else 0,
                                progress_total=c.progress_total if c else 1,
                                progress_pct=c.progress_pct if c else 0.0,
                                processing_time_per_unit_s=st_ent.processing_time_per_unit_s,
                                staging_countdown_s=c.staging_countdown_s if c else None,
                                order_details=order_details,
                            )
                        )
                    stations = station_details
                    st_codes = {s.station_code for s in sta_entities}
                    zone_station_rows = [
                        r for r in station_rows if r[14] in st_codes
                    ]
                    (
                        stationary_lus,
                        total_lus_count,
                        filtered_lus_count,
                        effective_lu_limit,
                        has_more_lus,
                    ) = self._filter_and_paginate_lu_rows(
                        zone_station_rows,
                        sort_key=lambda r: r[1],
                        default_aid_type=None,
                        cubature_name_fn=lambda r: r[14],
                        max_load_volume_m3_fn=lambda r: (
                            1.5 if r[2] == LoadingAidType.PALLET else 0.05
                        ),
                        search=search,
                        lu_type=lu_type,
                        sku_filter=sku_filter,
                        limit=limit,
                        offset=safe_offset,
                    )
                    metrics = {
                        "total_stations": len(sta_entities),
                        "busy_stations": sum(1 for s in sta_entities if s.is_busy),
                        "idle_stations": sum(1 for s in sta_entities if not s.is_busy),
                        "robot_stations": sum(
                            1 for s in sta_entities if s.operator_type.value == "ROBOT"
                        ),
                        "worker_stations": sum(
                            1 for s in sta_entities if s.operator_type.value == "WORKER"
                        ),
                    }

                elif canonical_id == "ZONE_5_SHIPPING_BUFFER":
                    (
                        stationary_lus,
                        total_lus_count,
                        filtered_lus_count,
                        effective_lu_limit,
                        has_more_lus,
                    ) = self._filter_and_paginate_lu_rows(
                        shipping_rows,
                        sort_key=lambda r: r[1],
                        default_aid_type="PALLET",
                        cubature_name_fn=lambda _r: "OUTBOUND_PALLET",
                        max_load_volume_m3_fn=lambda _r: 1.5,
                        search=search,
                        lu_type=lu_type,
                        sku_filter=sku_filter,
                        limit=limit,
                        offset=safe_offset,
                    )
                    completed_pio_times = list(
                        uow.session.exec(
                            select(
                                PickingOrder.actual_finish_time,
                                PickingOrder.latest_finish_time,
                            ).where(
                                PickingOrder.state_id == target_state_id,
                                PickingOrder.actual_finish_time.is_not(None),
                                PickingOrder.actual_finish_time <= T,
                            )
                        ).all()
                    )
                    if completed_pio_times:
                        on_time_count = sum(
                            1
                            for actual_ft, latest_ft in completed_pio_times
                            if actual_ft <= latest_ft
                        )
                        late_count = len(completed_pio_times) - on_time_count
                        on_time_pct = round(
                            100.0 * on_time_count / len(completed_pio_times), 2
                        )
                    else:
                        on_time_count = 0
                        late_count = 0
                        on_time_pct = 100.0

                    metrics = {
                        "completed_pallets_count": len(shipping_rows),
                        "total_cases_shipped": sum(
                            int(r[9] or 0) for r in shipping_rows
                        ),
                        "on_time_pct": on_time_pct,
                        "on_time_count": on_time_count,
                        "late_count": late_count,
                        "completed_orders_count": len(completed_pio_times),
                    }

                is_paginated = (
                    (effective_lu_limit is not None)
                    or (effective_sku_limit is not None)
                    or (safe_offset > 0)
                    or (safe_sku_offset > 0)
                )

                return ZoneDetailResponse(
                    profile_id=profile_id_str,
                    state_id=target_state_id,
                    sim_time=T,
                    sim_time_formatted=sim_time_formatted,
                    zone_id=canonical_id,
                    zone_name=display_names[canonical_id],
                    metrics=metrics,
                    sku_breakdown=sku_breakdown,
                    stationary_lus=stationary_lus,
                    total_lus_count=total_lus_count,
                    filtered_lus_count=filtered_lus_count,
                    has_more_lus=has_more_lus,
                    total_skus_count=total_skus_count,
                    filtered_skus_count=filtered_skus_count,
                    has_more_skus=has_more_skus,
                    is_paginated=is_paginated,
                    stations=stations,
                    inbound_queues=inbound_queues,
                    outbound_queues=outbound_queues,
                    extra=extra,
                )

    def get_order_timeline(
        self,
        state_id: Optional[UUID] = None,
        status: Optional[str] = None,
        stage: Optional[str] = None,
        limit: int = 500,
        offset: int = 0,
    ) -> OrderTimelineResponse:
        """Returns all Picking Orders (PIOs) with continuous sim_time stage spans and essential summary fields."""
        from warehouse_sim.backend.schemas import (
            OrderTimelineItem,
            OrderTimelineResponse,
            OrderTimelineStage,
        )

        target_state_id = state_id or self._active_state_id
        if target_state_id is None:
            raise StateNotFoundError("No active state initialized and no state_id provided.")

        with self._lock:
            with self.db.unit_of_work() as uow:
                st = self._require_non_snapshot_state(uow, target_state_id)

                current_sim_time = float(st.sim_time)
                profile_id_str = self._active_profile_name or st.state_name

                # Batch single-pass queries (no N+1 database queries)
                pios = uow.orders.get_picking_orders(target_state_id)
                lines = list(
                    uow.session.exec(
                        select(PickingOrderLine).where(PickingOrderLine.state_id == target_state_id)
                    ).all()
                )
                tpos = uow.orders.get_transport_orders(target_state_id)
                rpos = uow.orders.get_repacking_orders(target_state_id)
                stations = list(
                    uow.session.exec(
                        select(RepackingStation).where(RepackingStation.state_id == target_state_id)
                    ).all()
                )
                events = list(
                    uow.session.exec(
                        select(SimulationEventRecord).where(
                            SimulationEventRecord.state_id == target_state_id,
                            SimulationEventRecord.event_type == "PIO_BATCH_GENERATED",
                        )
                    ).all()
                )

                # Build indexes
                lines_by_pio: dict[UUID, list[PickingOrderLine]] = {}
                for line in lines:
                    lines_by_pio.setdefault(line.pio_id, []).append(line)

                station_map: dict[UUID, str] = {s.id: s.station_code for s in stations}
                rpo_map: dict[UUID, RepackingOrder] = {r.id: r for r in rpos}

                tpos_by_pio: dict[UUID, list[TransportOrder]] = {}
                for t in tpos:
                    if t.related_pio_id is not None:
                        tpos_by_pio.setdefault(t.related_pio_id, []).append(t)

                corridor_b_tpos_by_rpo: dict[UUID, list[TransportOrder]] = {}
                for t in tpos:
                    if t.related_rpo_id is not None and (
                        t.target_zone in ("PICKING_RESERVE", "ZONE_3_SCP_RESERVE")
                        or (t.source_zone and t.source_zone.startswith(("RS-", "REP-", "ZONE_2")))
                    ):
                        corridor_b_tpos_by_rpo.setdefault(t.related_rpo_id, []).append(t)

                creation_time_map: dict[str, float] = {}
                for evt in events:
                    try:
                        payload = (
                            json.loads(evt.payload_json)
                            if isinstance(evt.payload_json, str)
                            else evt.payload_json
                        )
                        order_numbers = payload.get("order_numbers", [])
                        for num in order_numbers:
                            creation_time_map[num] = float(evt.sim_time)
                    except Exception:
                        pass

                def _first_present(*values: Optional[float]) -> Optional[float]:
                    for value in values:
                        if value is not None:
                            return float(value)
                    return None

                items: list[OrderTimelineItem] = []

                for pio in pios:
                    # Created sim time
                    created_sim_time = creation_time_map.get(
                        pio.pio_number, max(0.0, float(pio.planned_start_time) - 120.0)
                    )
                    target_station_code = (
                        station_map.get(pio.target_station_id)
                        if pio.target_station_id
                        else None
                    )

                    # Linked RPOs via TPOs (deterministic sort)
                    pio_tpos = tpos_by_pio.get(pio.id, [])
                    linked_rpo_ids = {
                        t.related_rpo_id for t in pio_tpos if t.related_rpo_id is not None
                    }
                    linked_rpos = sorted(
                        (rpo_map[r_id] for r_id in linked_rpo_ids if r_id in rpo_map),
                        key=lambda r: (
                            float(r.actual_start_time)
                            if r.actual_start_time is not None
                            else float(r.planned_start_time),
                            r.rpo_number,
                        ),
                    )
                    linked_rpo_count = len(linked_rpos)

                    # Per-RPO REPACKING stages + summary timestamps
                    repacking_stages: list[OrderTimelineStage] = []
                    rpo_starts: list[float] = []
                    rpo_ends: list[float] = []
                    all_rpos_completed = bool(linked_rpos)

                    for rpo in linked_rpos:
                        r_forward = [t for t in pio_tpos if t.related_rpo_id == rpo.id]
                        b_tpos = corridor_b_tpos_by_rpo.get(rpo.id, [])

                        start_candidates: list[float] = []
                        if rpo.actual_start_time is not None:
                            start_candidates.append(float(rpo.actual_start_time))
                        for t in r_forward:
                            if t.start_time is not None:
                                start_candidates.append(float(t.start_time))
                            elif t.release_time is not None:
                                start_candidates.append(float(t.release_time))

                        if start_candidates:
                            r_start: Optional[float] = min(start_candidates)
                        elif rpo.status in (
                            OrderStatus.RELEASED,
                            OrderStatus.IN_PROGRESS,
                            OrderStatus.COMPLETED,
                        ):
                            r_start = float(rpo.planned_start_time)
                        else:
                            r_start = None

                        b_tpos_completed = all(
                            bt.status == OrderStatus.COMPLETED for bt in b_tpos
                        )
                        if r_start is None:
                            r_status = "PENDING"
                            r_end: Optional[float] = None
                            all_rpos_completed = False
                        elif rpo.status == OrderStatus.COMPLETED and b_tpos_completed:
                            r_status = "COMPLETED"
                            end_candidates = [r_start]
                            if rpo.actual_finish_time is not None:
                                end_candidates.append(float(rpo.actual_finish_time))
                            for bt in b_tpos:
                                if bt.arrival_time is not None:
                                    end_candidates.append(float(bt.arrival_time))
                                elif bt.start_time is not None:
                                    end_candidates.append(float(bt.start_time))
                            r_end = max(end_candidates)
                            rpo_ends.append(r_end)
                        else:
                            r_status = (
                                "BLOCKED"
                                if pio.status == OrderStatus.BLOCKED
                                else "ACTIVE"
                            )
                            r_end = max(r_start, current_sim_time)
                            all_rpos_completed = False

                        if r_start is not None:
                            rpo_starts.append(r_start)

                        r_label = (
                            f"{rpo.rpo_number} · {station_map[rpo.target_station_id]}"
                            if rpo.target_station_id in station_map
                            else rpo.rpo_number
                        )
                        repacking_stages.append(
                            OrderTimelineStage(
                                stage="REPACKING",
                                status=r_status,
                                start_sim_time=r_start,
                                end_sim_time=r_end,
                                duration_s=(
                                    round(max(0.0, r_end - r_start), 3)
                                    if (r_start is not None and r_end is not None)
                                    else None
                                ),
                                instance_id=rpo.rpo_number,
                                label=r_label,
                                entity_id=rpo.id,
                                entity_code=rpo.rpo_number,
                            )
                        )

                    repacking_start_time: Optional[float] = (
                        min(rpo_starts) if rpo_starts else None
                    )
                    repacking_end_time: Optional[float] = (
                        max(rpo_ends)
                        if (linked_rpos and all_rpos_completed and rpo_ends)
                        else None
                    )

                    # Picking start and end times
                    picking_start_time = (
                        float(pio.actual_start_time)
                        if pio.actual_start_time is not None
                        else None
                    )
                    picking_end_time = (
                        float(pio.actual_finish_time)
                        if pio.actual_finish_time is not None
                        else None
                    )

                    # Corridor D TPOs (shipping) sorted deterministically
                    corridor_d_tpos = sorted(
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

                    shipped_sim_time: Optional[float] = None
                    if corridor_d_tpos and all(
                        t.status == OrderStatus.COMPLETED for t in corridor_d_tpos
                    ):
                        shipped_candidates: list[float] = []
                        for d_tpo in corridor_d_tpos:
                            t_shipped = _first_present(
                                d_tpo.arrival_time,
                                d_tpo.start_time,
                                pio.actual_finish_time,
                                current_sim_time,
                            )
                            if t_shipped is not None:
                                shipped_candidates.append(t_shipped)
                        if shipped_candidates:
                            shipped_sim_time = max(shipped_candidates)
                    elif (
                        not corridor_d_tpos
                        and pio.status == OrderStatus.COMPLETED
                        and picking_end_time is not None
                    ):
                        shipped_sim_time = picking_end_time

                    # Determine lifecycle_stage
                    if pio.status == OrderStatus.BLOCKED:
                        lifecycle_stage = "BLOCKED"
                    elif corridor_d_tpos and all(
                        t.status == OrderStatus.COMPLETED for t in corridor_d_tpos
                    ):
                        lifecycle_stage = "SHIPPED"
                    elif corridor_d_tpos and any(
                        t.status
                        in (OrderStatus.IN_PROGRESS, OrderStatus.WAITING_FOR_TRANSPORT)
                        for t in corridor_d_tpos
                    ):
                        lifecycle_stage = "SHIPPING"
                    elif pio.status == OrderStatus.COMPLETED:
                        lifecycle_stage = "SHIPPED"
                    elif pio.status == OrderStatus.IN_PROGRESS:
                        lifecycle_stage = "PICKING"
                    elif (
                        pio.status == OrderStatus.RELEASED
                        or (
                            linked_rpos
                            and any(
                                r.status in (OrderStatus.RELEASED, OrderStatus.IN_PROGRESS)
                                for r in linked_rpos
                            )
                        )
                    ):
                        lifecycle_stage = "REPACKING"
                    else:
                        lifecycle_stage = "PLANNED"

                    # Determine is_on_time
                    if shipped_sim_time is not None:
                        is_on_time = shipped_sim_time <= float(pio.latest_finish_time)
                    elif pio.actual_finish_time is not None:
                        is_on_time = float(pio.actual_finish_time) <= float(
                            pio.latest_finish_time
                        )
                    elif pio.status == OrderStatus.BLOCKED:
                        is_on_time = False
                    else:
                        is_on_time = current_sim_time <= float(pio.latest_finish_time)

                    # Assemble stages
                    stages: list[OrderTimelineStage] = []

                    # Stage 1: PLANNED
                    if lifecycle_stage == "PLANNED":
                        p_status = "ACTIVE"
                        p_start = created_sim_time
                        p_end = max(p_start, current_sim_time)
                    elif (
                        lifecycle_stage == "BLOCKED"
                        and repacking_start_time is None
                        and picking_start_time is None
                    ):
                        p_status = "BLOCKED"
                        p_start = created_sim_time
                        p_end = max(p_start, current_sim_time)
                    else:
                        p_status = "COMPLETED"
                        p_start = created_sim_time
                        raw_p_end = _first_present(
                            repacking_start_time,
                            picking_start_time,
                            float(pio.planned_start_time),
                        )
                        p_end = max(
                            p_start, raw_p_end if raw_p_end is not None else p_start
                        )

                    stages.append(
                        OrderTimelineStage(
                            stage="PLANNED",
                            status=p_status,
                            start_sim_time=p_start,
                            end_sim_time=p_end,
                            duration_s=round(max(0.0, p_end - p_start), 3),
                            instance_id="PLANNED",
                            label="Planned",
                            entity_id=pio.id,
                            entity_code=pio.pio_number,
                        )
                    )

                    # Stage 2: REPACKING (one stage per linked RPO)
                    stages.extend(repacking_stages)

                    # Stage 3: PICKING
                    if picking_start_time is None:
                        k_status = "PENDING"
                        k_start = None
                        k_end = None
                    elif picking_end_time is not None:
                        k_status = "COMPLETED"
                        k_start = picking_start_time
                        k_end = max(k_start, picking_end_time)
                    elif lifecycle_stage == "BLOCKED":
                        k_status = "BLOCKED"
                        k_start = picking_start_time
                        k_end = max(k_start, current_sim_time)
                    else:
                        k_status = "ACTIVE"
                        k_start = picking_start_time
                        k_end = max(k_start, current_sim_time)

                    k_label = (
                        f"{pio.pio_number} · {target_station_code}"
                        if target_station_code
                        else pio.pio_number
                    )
                    stages.append(
                        OrderTimelineStage(
                            stage="PICKING",
                            status=k_status,
                            start_sim_time=k_start,
                            end_sim_time=k_end,
                            duration_s=(
                                round(max(0.0, k_end - k_start), 3)
                                if (k_start is not None and k_end is not None)
                                else None
                            ),
                            instance_id=pio.pio_number,
                            label=k_label,
                            entity_id=pio.id,
                            entity_code=pio.pio_number,
                        )
                    )

                    # Stage 4: SHIPPING (per Corridor D TPO) and SHIPPED (completion milestone)
                    if corridor_d_tpos:
                        for d_tpo in corridor_d_tpos:
                            if (
                                d_tpo.start_time is not None
                                or d_tpo.release_time is not None
                            ):
                                s_start = _first_present(
                                    d_tpo.start_time, d_tpo.release_time
                                )
                            elif d_tpo.status in (
                                OrderStatus.IN_PROGRESS,
                                OrderStatus.WAITING_FOR_TRANSPORT,
                                OrderStatus.COMPLETED,
                            ):
                                s_start = _first_present(
                                    picking_end_time, d_tpo.arrival_time
                                )
                            else:
                                s_start = None

                            if s_start is None:
                                s_status = "PENDING"
                                s_end = None
                            elif d_tpo.status == OrderStatus.COMPLETED:
                                s_status = "COMPLETED"
                                raw_s_end = _first_present(
                                    d_tpo.arrival_time,
                                    d_tpo.start_time,
                                    picking_end_time,
                                    current_sim_time,
                                )
                                s_end = max(
                                    s_start,
                                    raw_s_end if raw_s_end is not None else s_start,
                                )
                            else:
                                s_status = (
                                    "BLOCKED"
                                    if (
                                        d_tpo.status == OrderStatus.BLOCKED
                                        or lifecycle_stage == "BLOCKED"
                                    )
                                    else "ACTIVE"
                                )
                                s_end = max(s_start, current_sim_time)

                            stages.append(
                                OrderTimelineStage(
                                    stage="SHIPPING",
                                    status=s_status,
                                    start_sim_time=s_start,
                                    end_sim_time=s_end,
                                    duration_s=(
                                        round(max(0.0, s_end - s_start), 3)
                                        if (s_start is not None and s_end is not None)
                                        else None
                                    ),
                                    instance_id=d_tpo.tpo_number,
                                    label=f"{d_tpo.tpo_number} · Shipping",
                                    entity_id=d_tpo.id,
                                    entity_code=d_tpo.tpo_number,
                                )
                            )

                        if (
                            all(
                                t.status == OrderStatus.COMPLETED
                                for t in corridor_d_tpos
                            )
                            and shipped_sim_time is not None
                        ):
                            stages.append(
                                OrderTimelineStage(
                                    stage="SHIPPED",
                                    status="COMPLETED",
                                    start_sim_time=shipped_sim_time,
                                    end_sim_time=shipped_sim_time,
                                    duration_s=0.0,
                                    instance_id="SHIPPED",
                                    label="Shipped",
                                    entity_id=pio.id,
                                    entity_code=pio.pio_number,
                                )
                            )
                    else:
                        if picking_end_time is None:
                            stages.append(
                                OrderTimelineStage(
                                    stage="SHIPPING",
                                    status="PENDING",
                                    start_sim_time=None,
                                    end_sim_time=None,
                                    duration_s=None,
                                    instance_id="SHIPPING",
                                    label="Shipping",
                                    entity_id=pio.id,
                                    entity_code=pio.pio_number,
                                )
                            )
                        elif shipped_sim_time is not None:
                            s_end = max(picking_end_time, shipped_sim_time)
                            stages.append(
                                OrderTimelineStage(
                                    stage="SHIPPING",
                                    status="COMPLETED",
                                    start_sim_time=picking_end_time,
                                    end_sim_time=s_end,
                                    duration_s=round(
                                        max(0.0, s_end - picking_end_time), 3
                                    ),
                                    instance_id="SHIPPING",
                                    label="Shipping",
                                    entity_id=pio.id,
                                    entity_code=pio.pio_number,
                                )
                            )
                            stages.append(
                                OrderTimelineStage(
                                    stage="SHIPPED",
                                    status="COMPLETED",
                                    start_sim_time=shipped_sim_time,
                                    end_sim_time=shipped_sim_time,
                                    duration_s=0.0,
                                    instance_id="SHIPPED",
                                    label="Shipped",
                                    entity_id=pio.id,
                                    entity_code=pio.pio_number,
                                )
                            )
                        else:
                            s_end = max(picking_end_time, current_sim_time)
                            stages.append(
                                OrderTimelineStage(
                                    stage="SHIPPING",
                                    status="ACTIVE",
                                    start_sim_time=picking_end_time,
                                    end_sim_time=s_end,
                                    duration_s=round(
                                        max(0.0, s_end - picking_end_time), 3
                                    ),
                                    instance_id="SHIPPING",
                                    label="Shipping",
                                    entity_id=pio.id,
                                    entity_code=pio.pio_number,
                                )
                            )

                    # Stage 5: BLOCKED (if blocked)
                    if lifecycle_stage == "BLOCKED":
                        stages.append(
                            OrderTimelineStage(
                                stage="BLOCKED",
                                status="BLOCKED",
                                start_sim_time=(
                                    repacking_start_time
                                    if repacking_start_time is not None
                                    else float(pio.planned_start_time)
                                ),
                                end_sim_time=None,
                                duration_s=None,
                                instance_id="BLOCKED",
                                label="Blocked",
                                entity_id=pio.id,
                                entity_code=pio.pio_number,
                            )
                        )

                    sku_count = len(lines_by_pio.get(pio.id, []))

                    item = OrderTimelineItem(
                        pio_id=pio.id,
                        pio_number=pio.pio_number,
                        status=pio.status,
                        lifecycle_stage=lifecycle_stage,
                        total_cases_required=pio.total_cases_required,
                        total_cases_picked=pio.total_cases_picked,
                        sku_count=sku_count,
                        target_station_code=target_station_code,
                        created_sim_time=created_sim_time,
                        planned_start_time=float(pio.planned_start_time),
                        planned_finish_time=float(pio.planned_finish_time),
                        latest_finish_time=float(pio.latest_finish_time),
                        actual_start_time=picking_start_time,
                        actual_finish_time=picking_end_time,
                        repacking_start_time=repacking_start_time,
                        repacking_end_time=repacking_end_time,
                        picking_start_time=picking_start_time,
                        picking_end_time=picking_end_time,
                        shipped_sim_time=shipped_sim_time,
                        is_on_time=is_on_time,
                        linked_rpo_count=linked_rpo_count,
                        stages=stages,
                    )
                    items.append(item)

                # Sort all items deterministically by (planned_start_time, pio_number)
                items.sort(key=lambda x: (x.planned_start_time, x.pio_number))

                total_orders = len(items)

                # Compute counts_by_stage across all items
                counts_by_stage: dict[str, int] = {
                    "PLANNED": 0,
                    "REPACKING": 0,
                    "PICKING": 0,
                    "SHIPPING": 0,
                    "SHIPPED": 0,
                    "BLOCKED": 0,
                }
                for it in items:
                    counts_by_stage[it.lifecycle_stage] = (
                        counts_by_stage.get(it.lifecycle_stage, 0) + 1
                    )

                # Filter if status or stage is provided
                filtered_items = items
                if status is not None:
                    st_str = status.strip().upper()
                    filtered_items = [
                        it
                        for it in filtered_items
                        if (it.status.value.upper() == st_str or it.status.name.upper() == st_str)
                    ]

                if stage is not None:
                    stage_str = stage.strip().upper()
                    filtered_items = [
                        it
                        for it in filtered_items
                        if it.lifecycle_stage.upper() == stage_str
                    ]

                filtered_orders_count = len(filtered_items)

                # Apply offset and limit
                paginated_items = filtered_items[offset : offset + limit]

                return OrderTimelineResponse(
                    profile_id=profile_id_str,
                    state_id=target_state_id,
                    current_sim_time=current_sim_time,
                    total_orders=total_orders,
                    filtered_orders_count=filtered_orders_count,
                    counts_by_stage=counts_by_stage,
                    orders=paginated_items,
                )

    # -------------------------------------------------------------------------
    # Section 5.1 Discrete Time-Bucket Repacking Optimization Export Helpers
    # -------------------------------------------------------------------------

    @staticmethod
    def _resolve_default_pkv_config(item_cfg: ItemCatalogEntry) -> PKVConfig:
        """Resolves the default PKVConfig for an ItemCatalogEntry."""
        for pkv in item_cfg.packaging_versions:
            if pkv.version_code == item_cfg.default_pkv_code:
                return pkv
        return item_cfg.packaging_versions[0]

    def _collect_repacking_export_inventory_in_uow(
        self,
        uow: UnitOfWork,
        state_id: UUID,
        target_sim_time: float,
        mode: Literal["LIVE", "REPLAY"],
    ) -> tuple[dict[str, int], dict[str, int], dict[str, int]]:
        """Collects per-SKU High Bay pallet counts, High Bay robot-compatible pallet counts, and SCP reserve cases."""
        hb_pallets_by_item: dict[str, int] = {}
        hb_robot_pallets_by_item: dict[str, int] = {}
        scp_cases_by_item: dict[str, int] = {}

        if mode == "LIVE":
            hb_rows = list(
                uow.session.exec(
                    select(
                        Item.item_number,
                        func.count(func.distinct(LoadingUnit.id)),
                        func.coalesce(
                            func.sum(
                                case((LoadingUnit.is_robot_compatible == True, 1), else_=0)  # noqa: E712
                            ),
                            0,
                        ),
                    )
                    .select_from(LoadingUnit)
                    .join(LoadingUnitItem, LoadingUnitItem.lu_id == LoadingUnit.id)
                    .join(Item, Item.id == LoadingUnitItem.item_id)
                    .where(
                        LoadingUnit.state_id == state_id,
                        LoadingUnit.current_area_type == StorageAreaType.HIGH_BAY_RESERVE,
                    )
                    .group_by(Item.item_number)
                ).all()
            )
            for item_num, pallet_cnt, robot_cnt in hb_rows:
                key = str(item_num)
                hb_pallets_by_item[key] = int(pallet_cnt or 0)
                hb_robot_pallets_by_item[key] = int(robot_cnt or 0)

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
                        LoadingUnit.state_id == state_id,
                        LoadingUnit.current_area_type == StorageAreaType.PICKING_RESERVE,
                    )
                    .group_by(Item.item_number)
                ).all()
            )
            for item_num, case_sum in pr_rows:
                scp_cases_by_item[str(item_num)] = int(case_sum or 0)

            if not hb_rows and not pr_rows:
                total_stations = int(
                    uow.session.scalar(
                        select(func.count(RepackingStation.id)).where(
                            RepackingStation.state_id == state_id
                        )
                    )
                    or 0
                )
                if total_stations == 0:
                    active_rows = self._load_active_movement_rows(uow, state_id, target_sim_time)
                    hb_loc = StorageAreaType.HIGH_BAY_RESERVE.value
                    pr_loc = StorageAreaType.PICKING_RESERVE.value
                    for row in active_rows:
                        if row[13] != LUStateType.IN_STORAGE:
                            continue
                        item_key = str(row[7])
                        if row[14] == hb_loc:
                            hb_pallets_by_item[item_key] = hb_pallets_by_item.get(item_key, 0) + 1
                            if bool(row[5]):
                                hb_robot_pallets_by_item[item_key] = (
                                    hb_robot_pallets_by_item.get(item_key, 0) + 1
                                )
                        elif row[14] == pr_loc:
                            scp_cases_by_item[item_key] = scp_cases_by_item.get(item_key, 0) + int(
                                row[9] or 0
                            )

            return hb_pallets_by_item, hb_robot_pallets_by_item, scp_cases_by_item

        # REPLAY mode: reconstruct from MovementLog at target_sim_time
        active_rows = self._load_active_movement_rows(uow, state_id, target_sim_time)
        hb_loc = StorageAreaType.HIGH_BAY_RESERVE.value
        pr_loc = StorageAreaType.PICKING_RESERVE.value
        for row in active_rows:
            if row[13] != LUStateType.IN_STORAGE:
                continue
            item_key = str(row[7])
            if row[14] == hb_loc:
                hb_pallets_by_item[item_key] = hb_pallets_by_item.get(item_key, 0) + 1
                if bool(row[5]):
                    hb_robot_pallets_by_item[item_key] = (
                        hb_robot_pallets_by_item.get(item_key, 0) + 1
                    )
            elif row[14] == pr_loc:
                scp_cases_by_item[item_key] = scp_cases_by_item.get(item_key, 0) + int(
                    row[9] or 0
                )

        return hb_pallets_by_item, hb_robot_pallets_by_item, scp_cases_by_item

    @staticmethod
    def _compute_item_layer_proc_time_minutes(
        config: WarehouseConfig,
        default_pkv_cfg: PKVConfig,
        hb_pallets: int,
        hb_robot_pallets: int,
    ) -> float:
        """Computes combined station repacking time + amortized travel time per layer in minutes (L_i > 0)."""
        n_robot = int(config.stations.repacking_robot.count)
        t_robot = float(config.stations.repacking_robot.time_per_layer_s)
        n_worker = int(config.stations.repacking_worker.count)
        t_worker = float(config.stations.repacking_worker.time_per_layer_s)

        if n_robot == 0 or default_pkv_cfg.robot_depalletizable is False:
            r_i = 0.0
        elif n_worker == 0:
            r_i = 1.0
        elif hb_pallets > 0:
            r_i = max(0.0, min(1.0, float(hb_robot_pallets) / float(hb_pallets)))
        else:
            r_i = (
                1.0
                if default_pkv_cfg.robot_depalletizable is True
                else float(config.stations.global_robot_compatibility_rate)
            )

        t_station_s = r_i * t_robot + (1.0 - r_i) * t_worker
        lpp = max(1, int(default_pkv_cfg.layers_per_pallet))
        t_travel_s = (
            float(config.transport.high_bay_to_repacking_s)
            + float(config.transport.repacking_to_picking_reserve_s)
        ) / float(lpp)
        return max(1e-4, round((t_station_s + t_travel_s) / 60.0, 4))

    def _collect_bucketed_pio_demand_in_uow(
        self,
        uow: UnitOfWork,
        state_id: UUID,
        config: WarehouseConfig,
        target_sim_time: float,
        mode: Literal["LIVE", "REPLAY"],
        t_bucket_duration: float,
        t_max: int,
        demand_time_basis: Literal[
            "planned_start_time", "latest_finish_time", "planned_finish_time"
        ] = "planned_start_time",
    ) -> dict[str, dict[str, int]]:
        """Buckets remaining unfulfilled PickingOrder case demand across contiguous buckets '1'..str(t_max)."""
        bucket_duration_s = float(t_bucket_duration) * 60.0
        item_id_to_number: dict[UUID, str] = {
            item_id: str(item_num)
            for item_id, item_num in uow.session.exec(
                select(Item.id, Item.item_number).where(Item.state_id == state_id)
            ).all()
        }

        pios = [
            pio
            for pio in uow.orders.get_picking_orders(state_id)
            if pio.status != OrderStatus.CANCELLED
        ]
        if not pios:
            return {}

        if mode == "LIVE":
            candidate_pios = [pio for pio in pios if pio.status != OrderStatus.COMPLETED]
        else:
            events = list(
                uow.session.exec(
                    select(
                        SimulationEventRecord.sim_time,
                        SimulationEventRecord.payload_json,
                    ).where(
                        SimulationEventRecord.state_id == state_id,
                        SimulationEventRecord.event_type == "PIO_BATCH_GENERATED",
                    )
                ).all()
            )
            creation_time_map: dict[str, float] = {}
            for evt_sim_time, payload_raw in events:
                try:
                    payload = (
                        json.loads(payload_raw)
                        if isinstance(payload_raw, str)
                        else (payload_raw or {})
                    )
                    for num in payload.get("order_numbers", []):
                        creation_time_map[str(num)] = float(evt_sim_time)
                except Exception:
                    pass

            lead_time_s = float(config.pio_generator.planned_start_lead_time_s)
            candidate_pios = []
            for pio in pios:
                if pio.pio_number in creation_time_map:
                    created_at = creation_time_map[pio.pio_number]
                elif (
                    float(pio.planned_start_time) - lead_time_s <= target_sim_time + 1e-9
                    or (
                        pio.actual_start_time is not None
                        and float(pio.actual_start_time) <= target_sim_time + 1e-9
                    )
                ):
                    created_at = 0.0
                else:
                    created_at = max(0.0, float(pio.planned_start_time) - lead_time_s)

                if created_at > target_sim_time + 1e-9:
                    continue
                if (
                    pio.actual_finish_time is not None
                    and float(pio.actual_finish_time) <= target_sim_time + 1e-9
                ):
                    continue
                if pio.status == OrderStatus.COMPLETED and pio.actual_finish_time is None:
                    continue
                candidate_pios.append(pio)

        if not candidate_pios:
            return {}

        # Filter to PIOs falling inside the discrete horizon 1..t_max
        pio_bucket_map: dict[UUID, tuple[PickingOrder, str]] = {}
        in_progress_pio_ids: list[UUID] = []
        for pio in candidate_pios:
            due_time_s = float(getattr(pio, demand_time_basis))
            delta_s = due_time_s - target_sim_time
            bucket_idx = (
                1
                if delta_s <= bucket_duration_s
                else int(math.ceil(delta_s / bucket_duration_s))
            )
            if 1 <= bucket_idx <= t_max:
                pio_bucket_map[pio.id] = (pio, str(bucket_idx))
                if mode == "LIVE":
                    if pio.actual_start_time is not None or pio.status == OrderStatus.IN_PROGRESS:
                        in_progress_pio_ids.append(pio.id)
                else:
                    if (
                        pio.actual_start_time is not None
                        and float(pio.actual_start_time) <= target_sim_time + 1e-9
                    ):
                        in_progress_pio_ids.append(pio.id)

        if not pio_bucket_map:
            return {}

        lines = list(
            uow.session.exec(
                select(PickingOrderLine).where(PickingOrderLine.state_id == state_id)
            ).all()
        )

        # For IN_PROGRESS orders at target_sim_time, count cases that have already departed PICKING_RESERVE
        departed_cases_by_pio_item: dict[tuple[UUID, UUID], int] = {}
        if in_progress_pio_ids:
            in_progress_set = set(in_progress_pio_ids)
            tpo_stmt = (
                select(
                    TransportOrder.related_pio_id,
                    LoadingUnitItem.item_id,
                    func.coalesce(func.sum(LoadingUnitItem.case_quantity), 0),
                )
                .select_from(TransportOrder)
                .join(LoadingUnitItem, LoadingUnitItem.lu_id == TransportOrder.lu_id)
                .where(
                    TransportOrder.state_id == state_id,
                    TransportOrder.related_pio_id.is_not(None),
                    TransportOrder.source_zone == StorageAreaType.PICKING_RESERVE.value,
                    TransportOrder.start_time.is_not(None),
                )
            )
            if mode == "REPLAY":
                tpo_stmt = tpo_stmt.where(TransportOrder.start_time <= target_sim_time + 1e-9)
            tpo_stmt = tpo_stmt.group_by(TransportOrder.related_pio_id, LoadingUnitItem.item_id)
            for rel_pio_id, item_id, departed_cnt in uow.session.exec(tpo_stmt).all():
                if rel_pio_id in in_progress_set:
                    departed_cases_by_pio_item[(rel_pio_id, item_id)] = int(departed_cnt or 0)

        demand_by_item: dict[str, dict[str, int]] = {}
        in_progress_lookup = set(in_progress_pio_ids)
        for line in lines:
            entry = pio_bucket_map.get(line.pio_id)
            if entry is None:
                continue
            _, bucket_key = entry
            item_num = item_id_to_number.get(line.item_id)
            if item_num is None:
                continue

            if line.pio_id not in in_progress_lookup:
                remaining_cases = max(0, int(line.cases_required))
            else:
                departed = departed_cases_by_pio_item.get((line.pio_id, line.item_id), 0)
                if departed == 0 and mode == "LIVE":
                    departed = int(line.cases_picked or 0)
                remaining_cases = max(0, int(line.cases_required) - departed)

            if remaining_cases > 0:
                item_buckets = demand_by_item.setdefault(item_num, {})
                item_buckets[bucket_key] = item_buckets.get(bucket_key, 0) + remaining_cases

        return demand_by_item

    def build_repacking_optimization_inbound(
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
        demand_time_basis: Literal[
            "planned_start_time", "latest_finish_time", "planned_finish_time"
        ] = "planned_start_time",
        include_derived_fields: bool = False,
        only_active_items: bool = False,
    ) -> dict[str, Any]:
        """Builds a canonical Section 5.1 discrete time-bucket repacking optimization inbound dictionary."""
        if sim_time is not None:
            if isinstance(sim_time, bool) or not isinstance(sim_time, (int, float)):
                raise ValueError("sim_time must be a finite number >= 0.0")
            if not math.isfinite(float(sim_time)) or float(sim_time) < 0.0:
                raise ValueError("sim_time must be >= 0.0")

        if isinstance(t_max, bool) or not isinstance(t_max, int) or int(t_max) <= 0:
            raise ValueError("t_max must be a positive integer >= 1")
        resolved_t_max = int(t_max)

        if (
            isinstance(t_bucket_duration, bool)
            or not isinstance(t_bucket_duration, (int, float))
            or not math.isfinite(float(t_bucket_duration))
            or float(t_bucket_duration) <= 0.0
        ):
            raise ValueError("t_bucket_duration must be > 0.0")
        resolved_t_bucket_duration = float(t_bucket_duration)

        if not isinstance(solver_strategy, str) or not solver_strategy.strip():
            raise ValueError("solver_strategy must be a non-empty string")
        resolved_solver_strategy = solver_strategy.strip()

        if (
            isinstance(time_limit_seconds, bool)
            or not isinstance(time_limit_seconds, (int, float))
            or not math.isfinite(float(time_limit_seconds))
            or float(time_limit_seconds) <= 0.0
        ):
            raise ValueError("time_limit_seconds must be > 0.0")
        resolved_time_limit_seconds = float(time_limit_seconds)

        if demand_time_basis not in (
            "planned_start_time",
            "latest_finish_time",
            "planned_finish_time",
        ):
            raise ValueError(
                f"demand_time_basis must be one of ('planned_start_time', 'latest_finish_time', 'planned_finish_time'), got {demand_time_basis!r}"
            )

        if not isinstance(strict_deadline_mode, bool):
            raise ValueError("strict_deadline_mode must be a boolean")

        raw_weights = (
            objective_weights
            if objective_weights is not None
            else (0.05, 0.65, 0.15, 0.15)
        )
        if isinstance(raw_weights, (str, bytes)) or len(raw_weights) != 4:
            raise ValueError("objective_weights must contain exactly 4 numeric weights [w1, w2, w3, w4]")
        weights: list[float] = []
        for idx, w in enumerate(raw_weights):
            if isinstance(w, bool) or not isinstance(w, (int, float)):
                raise ValueError(f"objective_weights[{idx}] must be a finite number")
            wf = float(w)
            if not math.isfinite(wf) or wf < 0.0:
                raise ValueError(
                    f"ERR_WEIGHT_NORMALIZATION: objective_weights[{idx}] ({wf}) must be finite and >= 0.0"
                )
            weights.append(wf)
        if abs(sum(weights) - 1.0) > 1e-6:
            raise ValueError(
                f"ERR_WEIGHT_NORMALIZATION: objective_weights must sum to 1.0 (+/- 1e-6), got {sum(weights)}"
            )

        if (
            isinstance(alpha_1_normal_penalty, bool)
            or not isinstance(alpha_1_normal_penalty, (int, float))
            or isinstance(alpha_2_safety_penalty, bool)
            or not isinstance(alpha_2_safety_penalty, (int, float))
        ):
            raise ValueError("alpha_1_normal_penalty and alpha_2_safety_penalty must be finite numbers")
        alpha_1 = float(alpha_1_normal_penalty)
        alpha_2 = float(alpha_2_safety_penalty)
        if not (math.isfinite(alpha_1) and math.isfinite(alpha_2) and 0.0 < alpha_1 < alpha_2):
            raise ValueError(
                f"ERR_CONVEX_PENALTY: alpha_1_normal_penalty ({alpha_1}) and alpha_2_safety_penalty ({alpha_2}) must satisfy 0.0 < alpha_1 < alpha_2"
            )

        if safety_limit_s_lim is not None and (
            isinstance(safety_limit_s_lim, bool) or not isinstance(safety_limit_s_lim, int)
        ):
            raise ValueError("safety_limit_s_lim must be an integer")

        if max_station_spread_z_delta is not None and (
            isinstance(max_station_spread_z_delta, bool)
            or not isinstance(max_station_spread_z_delta, int)
        ):
            raise ValueError("max_station_spread_z_delta must be an integer")

        with self._lock:
            target_state_id = state_id or self._active_state_id
            if target_state_id is None:
                raise StateNotFoundError(
                    "No active state initialized and no state_id provided."
                )

            with self.db.unit_of_work() as uow:
                if (
                    target_state_id == self._active_state_id
                    and self._config is not None
                ):
                    st = self._require_non_snapshot_state(uow, target_state_id)
                    profile_name = self._active_profile_name or st.state_name
                    config = self._config
                else:
                    st, profile_name, config = self._load_non_snapshot_state_and_config(
                        uow, target_state_id
                    )

                current_sim_time = float(st.sim_time)
                resolved_sim_time = (
                    current_sim_time
                    if sim_time is None
                    else min(float(sim_time), current_sim_time)
                )
                mode: Literal["LIVE", "REPLAY"] = (
                    "LIVE"
                    if (sim_time is None or float(sim_time) >= current_sim_time - 1e-9)
                    else "REPLAY"
                )

                hb_by_item, hb_robot_by_item, scp_by_item = (
                    self._collect_repacking_export_inventory_in_uow(
                        uow=uow,
                        state_id=target_state_id,
                        target_sim_time=resolved_sim_time,
                        mode=mode,
                    )
                )
                demand_by_item = self._collect_bucketed_pio_demand_in_uow(
                    uow=uow,
                    state_id=target_state_id,
                    config=config,
                    target_sim_time=resolved_sim_time,
                    mode=mode,
                    t_bucket_duration=resolved_t_bucket_duration,
                    t_max=resolved_t_max,
                    demand_time_basis=demand_time_basis,
                )

                max_stations_a = int(config.stations.total_repacking_stations)
                if max_stations_a <= 0:
                    raise ValueError(
                        f"Warehouse configuration has invalid total_repacking_stations={max_stations_a} (must be >= 1)"
                    )

                z_delta = (
                    min(1, max_stations_a)
                    if max_station_spread_z_delta is None
                    else int(max_station_spread_z_delta)
                )
                if not (0 <= z_delta <= max_stations_a):
                    raise ValueError(
                        f"max_station_spread_z_delta ({z_delta}) must satisfy 0 <= max_station_spread_z_delta <= max_stations_a ({max_stations_a})"
                    )

                pr_area = uow.inventory.get_storage_area_by_type(
                    target_state_id, StorageAreaType.PICKING_RESERVE
                )
                raw_cap = int(
                    pr_area.max_capacity_units
                    if pr_area and pr_area.max_capacity_units
                    else config.storage.picking_reserve_max_trays
                )

                sorted_catalog_items = sorted(
                    config.items, key=lambda it: it.item_number
                )
                if not sorted_catalog_items:
                    raise ValueError("Warehouse catalog must contain at least 1 item")

                bucket_keys = [str(b) for b in range(1, resolved_t_max + 1)]
                items_dict: dict[str, dict[str, Any]] = {}
                first_fallback_entry: Optional[tuple[str, dict[str, Any]]] = None

                for item_cfg in sorted_catalog_items:
                    item_num = str(item_cfg.item_number)
                    pkv_cfg = self._resolve_default_pkv_config(item_cfg)
                    cpl = int(pkv_cfg.cases_per_layer)
                    lpp = int(pkv_cfg.layers_per_pallet)
                    cpp = int(cpl * lpp)
                    if cpl <= 0 or lpp < 1 or cpp % cpl != 0:
                        raise ValueError(
                            f"ERR_LAYER_DIVISIBILITY: Item '{item_num}' has invalid packaging cpp={cpp}, cpl={cpl}, lpp={lpp}"
                        )

                    k_i = int(hb_by_item.get(item_num, 0))
                    i0 = int(scp_by_item.get(item_num, 0))
                    item_demand_map = demand_by_item.get(item_num, {})
                    pio_demand_o = {
                        k: int(item_demand_map.get(k, 0)) for k in bucket_keys
                    }
                    total_item_demand = sum(pio_demand_o.values())

                    layer_proc_time_l = self._compute_item_layer_proc_time_minutes(
                        config=config,
                        default_pkv_cfg=pkv_cfg,
                        hb_pallets=k_i,
                        hb_robot_pallets=int(hb_robot_by_item.get(item_num, 0)),
                    )

                    co_map: dict[str, int] = {}
                    ns_pre_map: dict[str, int] = {}
                    running_co = 0
                    for t_idx in range(1, resolved_t_max + 1):
                        b_key = str(t_idx)
                        running_co += pio_demand_o[b_key]
                        co_map[b_key] = running_co
                        ns_pre_map[b_key] = i0 - running_co
                        if strict_deadline_mode:
                            max_supply = i0 + t_idx * k_i * cpp
                            if max_supply < running_co:
                                raise ValueError(
                                    f"ERR_STRICT_DEADLINE_INFEASIBLE: Item '{item_num}' at bucket '{b_key}' "
                                    f"has max cumulative supply {max_supply} < cumulative demand {running_co}"
                                )

                    item_payload: dict[str, Any] = {
                        "layer_proc_time_l": layer_proc_time_l,
                        "max_pallets_per_bucket_k": k_i,
                        "cases_per_pallet_cpp": cpp,
                        "cases_per_layer_cpl": cpl,
                        "initial_inventory_i0": i0,
                        "pio_demand_o": pio_demand_o,
                    }
                    if include_derived_fields:
                        item_payload["layers_per_pallet_lpp"] = lpp
                        item_payload["cumulative_demand_co"] = co_map
                        item_payload["pre_replenishment_net_stock_ns_pre"] = ns_pre_map

                    if first_fallback_entry is None:
                        first_fallback_entry = (item_num, item_payload)

                    if (
                        only_active_items
                        and k_i == 0
                        and i0 == 0
                        and total_item_demand == 0
                    ):
                        continue

                    items_dict[item_num] = item_payload

                if not items_dict and first_fallback_entry is not None:
                    items_dict[first_fallback_entry[0]] = first_fallback_entry[1]

                total_i0 = sum(
                    int(it["initial_inventory_i0"]) for it in items_dict.values()
                )
                total_capacity_s = max(2, raw_cap, total_i0)

                s_lim = (
                    min(
                        total_capacity_s - 1,
                        max(1, int(round(0.80 * total_capacity_s))),
                    )
                    if safety_limit_s_lim is None
                    else int(safety_limit_s_lim)
                )
                if not (0 < s_lim < total_capacity_s):
                    raise ValueError(
                        f"ERR_CAPACITY_CONSISTENCY: safety_limit_s_lim ({s_lim}) must satisfy 0 < safety_limit_s_lim < total_capacity_s ({total_capacity_s})"
                    )

                resolved_run_id = (
                    run_id.strip()
                    if isinstance(run_id, str) and run_id.strip()
                    else f"{profile_name}_{st.state_name}_t{int(round(resolved_sim_time))}s"
                )

                return {
                    "run_metadata": {
                        "run_id": resolved_run_id,
                        "solver_strategy": resolved_solver_strategy,
                        "time_limit_seconds": resolved_time_limit_seconds,
                    },
                    "horizon": {
                        "t_max": resolved_t_max,
                        "t_bucket_duration": resolved_t_bucket_duration,
                    },
                    "warehouse_config": {
                        "total_capacity_s": total_capacity_s,
                        "safety_limit_s_lim": s_lim,
                        "max_stations_a": max_stations_a,
                        "max_station_spread_z_delta": z_delta,
                    },
                    "policy": {
                        "objective_weights": weights,
                        "alpha_1_normal_penalty": alpha_1,
                        "alpha_2_safety_penalty": alpha_2,
                        "strict_deadline_mode": bool(strict_deadline_mode),
                    },
                    "items": items_dict,
                }

    def export_repacking_optimization_yaml(self, **kwargs: Any) -> str:
        """Serializes the Section 5.1 discrete time-bucket repacking optimization state to a YAML string."""
        payload = self.build_repacking_optimization_inbound(**kwargs)
        return yaml_safe_dump_fast(payload, sort_keys=False)

    # -------------------------------------------------------------------------
    # Background Execution Thread
    # -------------------------------------------------------------------------

    def _run_loop(self) -> None:
        """Daemon background thread advancing simulation time in fine-grained wall-clock slices."""
        while not self._stop_event.is_set():
            wall_start = time.perf_counter()
            with self._lock:
                if self._stop_event.is_set() or self._engine is None or self._active_state_id is None:
                    break

                wall_slice = 0.0333
                speed = self._engine.clock.speed_multiplier
                sim_delta = min(wall_slice * speed, 50.0)
                target_sim_time = self._engine.clock.sim_time + sim_delta

                try:
                    self._engine.run_slice(target_sim_time)
                    self._sync_config_from_engine()
                    with self.db.unit_of_work() as uow:
                        st = uow.states.get_by_id(self._active_state_id)
                        if st is not None:
                            st.status = SimulationRunStatus.RUNNING
                            st.speed_multiplier = self._engine.clock.speed_multiplier
                            st.updated_at = datetime.now(timezone.utc)
                            uow.states.save(st)

                            self._cached_metrics = self._build_metrics_snapshot_in_uow(
                                uow, st, self._config, SimulationRunStatus.RUNNING, speed
                            )
                            self._cached_snapshot = self.recorder.reconstruct_snapshot_at(
                                uow, st.id, st.sim_time, mode="LIVE"
                            )
                except Exception as exc:
                    self._last_error = exc
                    logger.error("Simulation run_loop encountered exception: %s", exc, exc_info=True)
                    try:
                        self._engine.clock.pause()
                        self._sync_config_from_engine()
                        with self.db.unit_of_work() as uow:
                            st = uow.states.get_by_id(self._active_state_id)
                            if st is not None:
                                st.status = SimulationRunStatus.PAUSED
                                st.updated_at = datetime.now(timezone.utc)
                                uow.states.save(st)
                                self._cached_metrics = self._build_metrics_snapshot_in_uow(
                                    uow, st, self._config, SimulationRunStatus.PAUSED, speed
                                )
                                self._cached_snapshot = self.recorder.reconstruct_snapshot_at(
                                    uow, st.id, st.sim_time, mode="LIVE"
                                )
                    except Exception:
                        pass
                    break

            elapsed = time.perf_counter() - wall_start
            sleep_time = max(0.002, 0.0333 - elapsed)
            # Wake up immediately if stop event is set during sleep
            self._stop_event.wait(timeout=sleep_time)
