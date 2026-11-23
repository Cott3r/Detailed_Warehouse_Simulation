"""FastAPI-ready application service facade for simulation management and telemetry."""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, Optional, Sequence
from uuid import UUID

from pydantic import BaseModel, Field
from sqlmodel import distinct, func, select

from warehouse_sim.src.config_schema import (
    ConfigValidationError,
    ExactOrderSpec,
    PIOGeneratorConfig,
    WarehouseConfig,
    load_warehouse_config,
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
    StorageAreaType,
    TransportOrder,
)
from warehouse_sim.src.simulation.bootstrap import StateBootstrapper
from warehouse_sim.src.simulation.clock import EventType
from warehouse_sim.src.simulation.engine import SCPEngine
from warehouse_sim.src.simulation.recorder import (
    CorridorId,
    ExtendedSimulationStatistics,
    MovementLog,
    MovementRecorder,
    QueuedLU,
    SKUBreakdownItem,
    StationaryLUSummary,
    TimelineResponse,
    WarehouseSnapshotPayload,
)

if TYPE_CHECKING:
    from warehouse_sim.backend.schemas import OrderTimelineResponse, ZoneDetailResponse

logger = logging.getLogger(__name__)

_UNSET: Any = object()
CATALOG_PREVIEW_THRESHOLD = 200
CATALOG_PREVIEW_LIMIT = 50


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

    def get_timeline(self, state_id: Optional[UUID] = None, max_points: int = 500) -> TimelineResponse:
        """Returns timeline time-series sparkline data and discrete event markers."""
        target_state_id = state_id or self._active_state_id
        if target_state_id is None:
            raise StateNotFoundError("No active state initialized and no state_id provided.")

        with self._lock:
            with self.db.unit_of_work() as uow:
                self._require_non_snapshot_state(uow, target_state_id)

                return self.recorder.get_timeline_response(uow, target_state_id, max_points=max_points)

    def get_extended_statistics(
        self,
        state_id: Optional[UUID] = None,
        sim_time: Optional[float] = None,
        max_points: int = 500,
    ) -> SimulationStatisticsDTO:
        """Returns combined LIVE/REPLAY extended statistics snapshot and full historical timeline."""
        target_state_id = state_id or self._active_state_id
        if target_state_id is None:
            raise StateNotFoundError("No active state initialized and no state_id provided.")

        if sim_time is not None and float(sim_time) < 0.0:
            raise InvalidRewindTargetError(
                f"Target sim_time {sim_time} cannot be negative."
            )

        mode: Literal["LIVE", "REPLAY"] = "REPLAY" if sim_time is not None else "LIVE"
        with self._lock:
            snapshot = self.get_snapshot(
                state_id=target_state_id,
                sim_time=sim_time,
                mode=mode,
            )
            timeline = self.get_timeline(
                state_id=target_state_id,
                max_points=max_points,
            )
            return SimulationStatisticsDTO(
                profile_name=snapshot.profile_name,
                state_id=snapshot.state_id,
                sim_time=snapshot.sim_time,
                mode=mode,
                current=snapshot.extended_statistics,
                timeline=timeline,
            )

    def get_zone_detail(
        self,
        zone_id: str,
        state_id: Optional[UUID] = None,
        sim_time: Optional[float] = None,
    ) -> ZoneDetailResponse:
        """Returns uncapped Zone details (SKUs, Pallets, Trays, Workers, Robots, Stations) for one of the 5 warehouse zones."""
        from warehouse_sim.backend.schemas import (
            ZoneDetailResponse,
            ZoneQueueSummary,
            ZoneStationDetail,
        )

        canonical_map: dict[str, str] = {
            # Zone 1
            "zone_1_high_bay": "ZONE_1_HIGH_BAY",
            "zone-1-high-bay": "ZONE_1_HIGH_BAY",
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

        with self._lock:
            with self.db.unit_of_work() as uow:
                st = self._require_non_snapshot_state(uow, target_state_id)

                if sim_time is not None:
                    T = min(float(sim_time), float(st.sim_time))
                else:
                    T = float(st.sim_time)

                sim_time_formatted = format_sim_time(T)
                mode = "REPLAY" if sim_time is not None else "LIVE"

                # Reconstruct base snapshot for metrics, station statuses, and corridor telemetries
                snapshot = self.recorder.reconstruct_snapshot_at(
                    uow, target_state_id, T, mode=mode
                )

                # Query deduplicated active movement logs for uncapped entity assembly
                active_logs = self.recorder.get_active_movement_logs(uow, target_state_id, T)

                profile_id_str = self._active_profile_name or st.state_name

                def _make_queue(cid: CorridorId, direction: str) -> ZoneQueueSummary:
                    c_tel = snapshot.corridors.get(cid)
                    if c_tel:
                        return ZoneQueueSummary(
                            corridor_id=cid.value,
                            direction=direction,
                            queued_count=c_tel.queued_count,
                            active_transit_count=c_tel.active_transit_count,
                            flow_rate_lus_per_min=c_tel.flow_rate_lus_per_min,
                            queued_lus=c_tel.queued_lus,
                        )
                    return ZoneQueueSummary(
                        corridor_id=cid.value,
                        direction=direction,
                        queued_count=0,
                        active_transit_count=0,
                        flow_rate_lus_per_min=0.0,
                        queued_lus=[],
                    )

                sku_breakdown: list[SKUBreakdownItem] = []
                stationary_lus: list[StationaryLUSummary] = []
                stations: list[ZoneStationDetail] = []
                inbound_queues: list[ZoneQueueSummary] = []
                outbound_queues: list[ZoneQueueSummary] = []
                metrics: dict[str, Any] = {}
                extra: dict[str, Any] = {}

                if canonical_id == "ZONE_1_HIGH_BAY":
                    inbound_queues = [_make_queue(CorridorId.CORRIDOR_A_RETURN, "ZONE_2 -> ZONE_1")]
                    outbound_queues = [_make_queue(CorridorId.CORRIDOR_A_FORWARD, "ZONE_1 -> ZONE_2")]
                    high_bay_logs = [
                        ml for ml in active_logs
                        if ml.state_type == LUStateType.IN_STORAGE
                        and ml.location_or_source == StorageAreaType.HIGH_BAY_RESERVE.value
                    ]
                    sorted_hb_logs = sorted(
                        high_bay_logs, key=lambda ml: (ml.is_full_pallet, ml.lu_barcode)
                    )
                    stationary_lus = [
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
                    sku_breakdown = snapshot.high_bay_zone.sku_breakdown
                    metrics = {
                        "total_pallets": snapshot.high_bay_zone.total_pallets,
                        "full_pallets_count": snapshot.high_bay_zone.full_pallets_count,
                        "partial_pallets_count": snapshot.high_bay_zone.partial_pallets_count,
                        "total_cases": snapshot.high_bay_zone.total_cases,
                    }

                elif canonical_id == "ZONE_2_REPACKING":
                    inbound_queues = [_make_queue(CorridorId.CORRIDOR_A_FORWARD, "ZONE_1 -> ZONE_2")]
                    outbound_queues = [
                        _make_queue(CorridorId.CORRIDOR_B, "ZONE_2 -> ZONE_3"),
                        _make_queue(CorridorId.CORRIDOR_A_RETURN, "ZONE_2 -> ZONE_1"),
                    ]
                    sta_stmt = select(RepackingStation).where(
                        RepackingStation.state_id == target_state_id,
                        RepackingStation.station_type == StationType.REPACKING,
                    ).order_by(RepackingStation.station_code)
                    sta_entities = list(uow.session.exec(sta_stmt).all())
                    card_by_id = {c.station_id: c for c in snapshot.repacking_stations}

                    station_details = []
                    for st_ent in sta_entities:
                        c = card_by_id.get(st_ent.id)
                        active_order_id = c.active_order_id if c else st_ent.active_order_id
                        active_order_num = c.active_order_number if c else None
                        order_type = "RPO" if active_order_id else None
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
                                    "status": rpo.status.value if hasattr(rpo.status, "value") else str(rpo.status),
                                }

                        station_details.append(
                            ZoneStationDetail(
                                station_id=st_ent.id,
                                station_code=st_ent.station_code,
                                station_type="REPACKING",
                                operator_type="ROBOT" if st_ent.operator_type.value == "ROBOT" else "WORKER",
                                status=c.status if c else (StationVisualStatus.REPACKING if st_ent.is_busy else StationVisualStatus.IDLE),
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
                    st_codes = {st.station_code for st in sta_entities}
                    station_logs = [
                        ml for ml in active_logs
                        if ml.state_type == LUStateType.AT_STATION and ml.location_or_source in st_codes
                    ]
                    stationary_lus = [
                        StationaryLUSummary(
                            lu_id=ml.lu_id,
                            lu_barcode=ml.lu_barcode,
                            loading_aid_type="PALLET" if ml.loading_aid_type == LoadingAidType.PALLET else "TRAY",
                            is_full_pallet=ml.is_full_pallet,
                            is_homogeneous=ml.is_homogeneous,
                            is_robot_compatible=ml.is_robot_compatible,
                            item_number=ml.item_number,
                            pkv_code=ml.pkv_code,
                            cubature_name=ml.location_or_source,
                            quantity_cases=ml.quantity_cases,
                            quantity_layers=ml.quantity_layers,
                            current_load_volume_m3=0.0,
                            max_load_volume_m3=1.5 if ml.loading_aid_type == LoadingAidType.PALLET else 0.05,
                            allocated_order_number=ml.order_number,
                            enter_sim_time=ml.enter_sim_time,
                        )
                        for ml in station_logs
                    ]
                    metrics = {
                        "total_stations": len(sta_entities),
                        "busy_stations": sum(1 for s in sta_entities if s.is_busy),
                        "idle_stations": sum(1 for s in sta_entities if not s.is_busy),
                        "robot_stations": sum(1 for s in sta_entities if s.operator_type.value == "ROBOT"),
                        "worker_stations": sum(1 for s in sta_entities if s.operator_type.value == "WORKER"),
                    }

                elif canonical_id == "ZONE_3_SCP_RESERVE":
                    inbound_queues = [_make_queue(CorridorId.CORRIDOR_B, "ZONE_2 -> ZONE_3")]
                    outbound_queues = [_make_queue(CorridorId.CORRIDOR_C, "ZONE_3 -> ZONE_4")]
                    reserve_logs = [
                        ml for ml in active_logs
                        if ml.state_type == LUStateType.IN_STORAGE
                        and ml.location_or_source == StorageAreaType.PICKING_RESERVE.value
                    ]
                    sorted_res_logs = sorted(reserve_logs, key=lambda ml: ml.lu_barcode)
                    stationary_lus = [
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
                    metrics = {
                        "current_trays": snapshot.scp_reserve_zone.current_trays,
                        "inbound_reserved_trays": snapshot.scp_reserve_zone.inbound_reserved_trays,
                        "max_trays": snapshot.scp_reserve_zone.max_trays,
                        "utilization_pct": snapshot.scp_reserve_zone.utilization_pct,
                        "hours_of_supply": snapshot.scp_reserve_zone.hours_of_supply,
                        "target_hours_of_supply": snapshot.scp_reserve_zone.target_hours_of_supply,
                        "health_level": snapshot.scp_reserve_zone.health_level,
                        "sku_tray_counts": snapshot.scp_reserve_zone.sku_tray_counts,
                    }

                elif canonical_id == "ZONE_4_PICKING":
                    inbound_queues = [_make_queue(CorridorId.CORRIDOR_C, "ZONE_3 -> ZONE_4")]
                    outbound_queues = [_make_queue(CorridorId.CORRIDOR_D, "ZONE_4 -> ZONE_5")]
                    sta_stmt = select(RepackingStation).where(
                        RepackingStation.state_id == target_state_id,
                        RepackingStation.station_type == StationType.PICKING,
                    ).order_by(RepackingStation.station_code)
                    sta_entities = list(uow.session.exec(sta_stmt).all())
                    card_by_id = {c.station_id: c for c in snapshot.picking_stations}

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
                                    "status": pio.status.value if hasattr(pio.status, "value") else str(pio.status),
                                    "cases_required": c.progress_total if c else 1,
                                    "cases_picked": c.progress_completed if c else 0,
                                }

                        station_details.append(
                            ZoneStationDetail(
                                station_id=st_ent.id,
                                station_code=st_ent.station_code,
                                station_type="PICKING",
                                operator_type="ROBOT" if st_ent.operator_type.value == "ROBOT" else "WORKER",
                                status=c.status if c else (StationVisualStatus.PICKING if st_ent.is_busy else StationVisualStatus.IDLE),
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
                    st_codes = {st.station_code for st in sta_entities}
                    station_logs = [
                        ml for ml in active_logs
                        if ml.state_type == LUStateType.AT_STATION and ml.location_or_source in st_codes
                    ]
                    stationary_lus = [
                        StationaryLUSummary(
                            lu_id=ml.lu_id,
                            lu_barcode=ml.lu_barcode,
                            loading_aid_type="PALLET" if ml.loading_aid_type == LoadingAidType.PALLET else "TRAY",
                            is_full_pallet=ml.is_full_pallet,
                            is_homogeneous=ml.is_homogeneous,
                            is_robot_compatible=ml.is_robot_compatible,
                            item_number=ml.item_number,
                            pkv_code=ml.pkv_code,
                            cubature_name=ml.location_or_source,
                            quantity_cases=ml.quantity_cases,
                            quantity_layers=ml.quantity_layers,
                            current_load_volume_m3=0.0,
                            max_load_volume_m3=1.5 if ml.loading_aid_type == LoadingAidType.PALLET else 0.05,
                            allocated_order_number=ml.order_number,
                            enter_sim_time=ml.enter_sim_time,
                        )
                        for ml in station_logs
                    ]
                    metrics = {
                        "total_stations": len(sta_entities),
                        "busy_stations": sum(1 for s in sta_entities if s.is_busy),
                        "idle_stations": sum(1 for s in sta_entities if not s.is_busy),
                        "robot_stations": sum(1 for s in sta_entities if s.operator_type.value == "ROBOT"),
                        "worker_stations": sum(1 for s in sta_entities if s.operator_type.value == "WORKER"),
                    }

                elif canonical_id == "ZONE_5_SHIPPING_BUFFER":
                    inbound_queues = [_make_queue(CorridorId.CORRIDOR_D, "ZONE_4 -> ZONE_5")]
                    shipping_logs = [
                        ml for ml in active_logs
                        if ml.state_type == LUStateType.IN_STORAGE
                        and ml.location_or_source == StorageAreaType.SHIPPING_BUFFER.value
                    ]
                    sorted_ship_logs = sorted(shipping_logs, key=lambda ml: ml.lu_barcode)
                    stationary_lus = [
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
                    completed_pios_stmt = select(PickingOrder).where(
                        PickingOrder.state_id == target_state_id,
                        PickingOrder.actual_finish_time.is_not(None),
                        PickingOrder.actual_finish_time <= T,
                    )
                    completed_pios = list(uow.session.exec(completed_pios_stmt).all())
                    if completed_pios:
                        on_time_count = sum(
                            1 for p in completed_pios if p.actual_finish_time <= p.latest_finish_time
                        )
                        late_count = len(completed_pios) - on_time_count
                        on_time_pct = round(100.0 * on_time_count / len(completed_pios), 2)
                    else:
                        on_time_count = 0
                        late_count = 0
                        on_time_pct = 100.0

                    metrics = {
                        "completed_pallets_count": len(shipping_logs),
                        "total_cases_shipped": sum(ml.quantity_cases for ml in shipping_logs),
                        "on_time_pct": on_time_pct,
                        "on_time_count": on_time_count,
                        "late_count": late_count,
                        "completed_orders_count": len(completed_pios),
                    }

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
                    total_lus_count=len(stationary_lus),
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
