"""Unit tests for SCPScheduler (station selection, hours of supply, capacity gating, replenishment)."""

from __future__ import annotations

from uuid import uuid4

import pytest
from sqlmodel import Session, SQLModel, create_engine

from warehouse_sim.src.config_schema import WarehouseConfig
from warehouse_sim.src.database import DatabaseManager, UnitOfWork
from warehouse_sim.src.models import (
    Item,
    LoadingAid,
    LoadingAidType,
    LoadingUnit,
    LoadingUnitCubature,
    LoadingUnitItem,
    OperatorType,
    OrderStatus,
    PackagingVersion,
    PickingOrder,
    PickingOrderLine,
    RepackingStation,
    SimulationProfile,
    SimulationRunStatus,
    SimulationState,
    StationType,
    StorageArea,
    StorageAreaType,
)
from warehouse_sim.src.simulation.bootstrap import StateBootstrapper
from warehouse_sim.src.simulation.scheduler import SCPScheduler, SchedulerTickReport


@pytest.fixture
def test_db_session():
    """In-memory SQLite session with full DDL initialized."""
    engine = create_engine("sqlite:///:memory:")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


def _create_dummy_lu(is_robot_compatible: bool = True) -> LoadingUnit:
    return LoadingUnit(
        id=uuid4(),
        state_id=uuid4(),
        lu_barcode="PAL-TEST-001",
        loading_aid_id=uuid4(),
        cubature_id=uuid4(),
        is_robot_compatible=is_robot_compatible,
    )


def _create_dummy_pkv(robot_depalletizable: bool = True, cases_per_layer: int = 6) -> PackagingVersion:
    return PackagingVersion(
        id=uuid4(),
        state_id=uuid4(),
        item_id=uuid4(),
        version_code="PKV-01",
        layers_per_pallet=4,
        cases_per_layer=cases_per_layer,
        cases_per_pallet=4 * cases_per_layer,
        case_length_m=0.4,
        case_width_m=0.3,
        case_height_m=0.2,
        robot_depalletizable=robot_depalletizable,
    )


def _create_station(
    code: str,
    operator_type: OperatorType,
    station_type: StationType = StationType.REPACKING,
    is_busy: bool = False,
    active_order_id=None,
    available_at_sim_time: float = 0.0,
    processing_time_per_unit_s: float = 25.0,
) -> RepackingStation:
    return RepackingStation(
        id=uuid4(),
        state_id=uuid4(),
        station_code=code,
        station_type=station_type,
        operator_type=operator_type,
        processing_time_per_unit_s=processing_time_per_unit_s,
        is_busy=is_busy,
        active_order_id=active_order_id,
        available_at_sim_time=available_at_sim_time,
    )


# =====================================================================
# Task 1 Tests: select_repacking_station
# =====================================================================

def test_select_repacking_station_prefers_robot():
    """Prefers idle ROBOT over idle WORKER for robot-compatible pallet 100% of the time."""
    scheduler = SCPScheduler()
    lu = _create_dummy_lu(is_robot_compatible=True)
    pkv = _create_dummy_pkv(robot_depalletizable=True)

    robot = _create_station("RS-ROBOT-01", OperatorType.ROBOT, available_at_sim_time=0.0)
    worker = _create_station("RS-WORKER-01", OperatorType.WORKER, available_at_sim_time=0.0)

    selected = scheduler.select_repacking_station(lu, pkv, [worker, robot])
    assert selected is not None
    assert selected.station_code == "RS-ROBOT-01"
    assert selected.operator_type == OperatorType.ROBOT


def test_select_repacking_station_restricts_non_robot_compatible_to_worker():
    """Assigns to WORKER when pallet is not robot-compatible, even when idle ROBOTs are present."""
    scheduler = SCPScheduler()
    robot = _create_station("RS-ROBOT-01", OperatorType.ROBOT, available_at_sim_time=0.0)
    worker = _create_station("RS-WORKER-01", OperatorType.WORKER, available_at_sim_time=0.0)

    # 1. Non-compatible via LoadingUnit
    lu_incompatible = _create_dummy_lu(is_robot_compatible=False)
    pkv_compatible = _create_dummy_pkv(robot_depalletizable=True)
    selected = scheduler.select_repacking_station(lu_incompatible, pkv_compatible, [robot, worker])
    assert selected is not None
    assert selected.station_code == "RS-WORKER-01"
    assert selected.operator_type == OperatorType.WORKER

    # 2. Non-compatible via PackagingVersion
    lu_compatible = _create_dummy_lu(is_robot_compatible=True)
    pkv_incompatible = _create_dummy_pkv(robot_depalletizable=False)
    selected2 = scheduler.select_repacking_station(lu_compatible, pkv_incompatible, [robot, worker])
    assert selected2 is not None
    assert selected2.station_code == "RS-WORKER-01"


def test_select_repacking_station_holds_for_busy_robot_when_deadline_met():
    """Holds order (returns None) when all ROBOTs are busy but projected finish <= rpo_latest_finish_time."""
    scheduler = SCPScheduler()
    lu = _create_dummy_lu(is_robot_compatible=True)
    pkv = _create_dummy_pkv(robot_depalletizable=True)

    # Robot is busy until t=100.0, processing time is 25s per layer, l_req=2 -> finish = 100 + 50 = 150.0
    busy_robot = _create_station(
        "RS-ROBOT-01",
        OperatorType.ROBOT,
        is_busy=True,
        available_at_sim_time=100.0,
        processing_time_per_unit_s=25.0,
    )
    idle_worker = _create_station("RS-WORKER-01", OperatorType.WORKER, is_busy=False)

    # Latest finish time is 200.0 >= 150.0 -> Waiting for robot does NOT violate deadline -> return None
    selected = scheduler.select_repacking_station(
        lu, pkv, [busy_robot, idle_worker], rpo_latest_finish_time=200.0, l_req=2, sim_time=0.0
    )
    assert selected is None


def test_select_repacking_station_falls_back_to_worker_when_deadline_violated():
    """Falls back to idle WORKER when all ROBOTs are busy and waiting would exceed rpo_latest_finish_time."""
    scheduler = SCPScheduler()
    lu = _create_dummy_lu(is_robot_compatible=True)
    pkv = _create_dummy_pkv(robot_depalletizable=True)

    # Robot is busy until t=100.0, processing time is 25s per layer, l_req=2 -> finish = 150.0
    busy_robot = _create_station(
        "RS-ROBOT-01",
        OperatorType.ROBOT,
        is_busy=True,
        available_at_sim_time=100.0,
        processing_time_per_unit_s=25.0,
    )
    idle_worker = _create_station("RS-WORKER-01", OperatorType.WORKER, is_busy=False)

    # Latest finish time is 120.0 < 150.0 -> Waiting for robot VIOLATES deadline -> fallback to WORKER!
    selected = scheduler.select_repacking_station(
        lu, pkv, [busy_robot, idle_worker], rpo_latest_finish_time=120.0, l_req=2, sim_time=0.0
    )
    assert selected is not None
    assert selected.station_code == "RS-WORKER-01"
    assert selected.operator_type == OperatorType.WORKER


def test_select_repacking_station_enforces_station_exclusivity():
    """Never returns a station that has is_busy=True or active_order_id is not None."""
    scheduler = SCPScheduler()
    lu = _create_dummy_lu(is_robot_compatible=True)
    pkv = _create_dummy_pkv(robot_depalletizable=True)

    busy_robot = _create_station("RS-ROBOT-01", OperatorType.ROBOT, is_busy=True)
    assigned_worker = _create_station("RS-WORKER-01", OperatorType.WORKER, is_busy=False, active_order_id=uuid4())

    selected = scheduler.select_repacking_station(lu, pkv, [busy_robot, assigned_worker])
    assert selected is None


def test_select_repacking_station_lexical_tie_breaker():
    """Respects lexical tie-breaker (available_at_sim_time ASC, station_code ASC)."""
    scheduler = SCPScheduler()
    lu = _create_dummy_lu(is_robot_compatible=True)
    pkv = _create_dummy_pkv(robot_depalletizable=True)

    # Same available_at_sim_time -> tie-break by station_code ASC
    r2 = _create_station("RS-ROBOT-02", OperatorType.ROBOT, available_at_sim_time=10.0)
    r1 = _create_station("RS-ROBOT-01", OperatorType.ROBOT, available_at_sim_time=10.0)
    selected = scheduler.select_repacking_station(lu, pkv, [r2, r1])
    assert selected is not None
    assert selected.station_code == "RS-ROBOT-01"

    # Different available_at_sim_time -> lower sim_time wins
    r3 = _create_station("RS-ROBOT-03", OperatorType.ROBOT, available_at_sim_time=5.0)
    selected2 = scheduler.select_repacking_station(lu, pkv, [r2, r1, r3])
    assert selected2 is not None
    assert selected2.station_code == "RS-ROBOT-03"


# =====================================================================
# Task 1 Tests: calculate_hours_of_supply
# =====================================================================

def test_hours_of_supply_returns_zero_when_reserve_empty(test_db_session):
    """Returns 0.0 when Picking Reserve is empty."""
    uow = UnitOfWork(test_db_session)
    state_id = uuid4()
    profile = SimulationProfile(profile_name="p1", config_yaml="{}", config_hash="h1")
    uow.profiles.save(profile)
    state = SimulationState(id=state_id, profile_id=profile.id, state_name="s1", master_seed=42)
    uow.states.save(state)

    pr = StorageArea(
        state_id=state_id,
        area_type=StorageAreaType.PICKING_RESERVE,
        name="Picking Reserve",
        current_units_count=0,
    )
    uow.inventory.save_storage_area(pr)

    config_dict = {
        "profile_name": "test_profile",
        "clock": {"initial_speed_multiplier": 1.0},
        "storage": {"picking_reserve_max_trays": 500},
        "stations": {
            "repacking_robot": {"count": 1, "operator_type": "ROBOT", "time_per_layer_s": 25.0},
            "repacking_worker": {"count": 1, "operator_type": "WORKER", "time_per_layer_s": 40.0},
            "picking_robot": {"count": 1, "operator_type": "ROBOT", "time_per_case_s": 15.0},
        },
        "transport": {
            "high_bay_to_repacking_s": 30.0,
            "repacking_to_high_bay_s": 30.0,
            "repacking_to_picking_reserve_s": 20.0,
            "picking_reserve_to_picking_s": 15.0,
            "picking_to_shipping_buffer_s": 25.0,
        },
        "loading_aids": [{"code": "EUR", "aid_type": "PALLET", "tare_weight_kg": 25.0, "own_volume_m3": 0.04}],
        "cubatures": [{
            "name": "CUB-EURO-PALLET-STD",
            "loading_aid_code": "EUR",
            "max_base_area_m2": 0.96,
            "max_height_m": 1.8,
            "max_total_volume_m3": 1.7,
            "max_load_volume_m3": 1.66,
            "max_weight_kg": 1000.0,
        }],
        "items": [{
            "item_number": "SKU-001",
            "name": "Test Item",
            "weight_kg_per_case": 5.0,
            "default_pkv_code": "PKV-01",
            "packaging_versions": [{
                "version_code": "PKV-01",
                "layers_per_pallet": 5,
                "cases_per_layer": 6,
                "case_length_m": 0.4,
                "case_width_m": 0.3,
                "case_height_m": 0.2,
            }],
        }],
        "pio_generator": {
            "strategy_name": "statistical_multi_sku",
            "avg_items_needed_per_order": 2.0,
            "avg_cases_per_item": 5.0,
            "order_arrival_interval_s": 120.0,
            "target_outbound_cubature": "CUB-EURO-PALLET-STD",
        },
    }
    config = WarehouseConfig(**config_dict)

    scheduler = SCPScheduler()
    hos = scheduler.calculate_hours_of_supply(uow, state_id, config, sim_time=0.0)
    assert hos == 0.0


def test_hours_of_supply_computes_against_configured_and_pending_rates(test_db_session):
    """Accurately computes hours of supply against both configured demand rate and pending order demand rate."""
    uow = UnitOfWork(test_db_session)
    state_id = uuid4()
    profile = SimulationProfile(profile_name="p2", config_yaml="{}", config_hash="h2")
    uow.profiles.save(profile)
    state = SimulationState(id=state_id, profile_id=profile.id, state_name="s2", master_seed=42)
    uow.states.save(state)

    # 600 units in picking reserve
    pr = StorageArea(
        state_id=state_id,
        area_type=StorageAreaType.PICKING_RESERVE,
        name="Picking Reserve",
        current_units_count=600,
    )
    uow.inventory.save_storage_area(pr)

    # Configured demand: interval=120s (30 orders/hr) * 2 items * 5 cases = 300 cases/hr
    config_dict = {
        "profile_name": "test_profile_2",
        "clock": {"initial_speed_multiplier": 1.0},
        "storage": {"picking_reserve_max_trays": 1000},
        "stations": {
            "repacking_robot": {"count": 1, "operator_type": "ROBOT", "time_per_layer_s": 25.0},
            "repacking_worker": {"count": 1, "operator_type": "WORKER", "time_per_layer_s": 40.0},
            "picking_robot": {"count": 1, "operator_type": "ROBOT", "time_per_case_s": 15.0},
        },
        "transport": {
            "high_bay_to_repacking_s": 30.0,
            "repacking_to_high_bay_s": 30.0,
            "repacking_to_picking_reserve_s": 20.0,
            "picking_reserve_to_picking_s": 15.0,
            "picking_to_shipping_buffer_s": 25.0,
        },
        "loading_aids": [{"code": "EUR", "aid_type": "PALLET", "tare_weight_kg": 25.0, "own_volume_m3": 0.04}],
        "cubatures": [{
            "name": "CUB-EURO-PALLET-STD",
            "loading_aid_code": "EUR",
            "max_base_area_m2": 0.96,
            "max_height_m": 1.8,
            "max_total_volume_m3": 1.7,
            "max_load_volume_m3": 1.66,
            "max_weight_kg": 1000.0,
        }],
        "items": [{
            "item_number": "SKU-001",
            "name": "Test Item",
            "weight_kg_per_case": 5.0,
            "default_pkv_code": "PKV-01",
            "packaging_versions": [{
                "version_code": "PKV-01",
                "layers_per_pallet": 5,
                "cases_per_layer": 6,
                "case_length_m": 0.4,
                "case_width_m": 0.3,
                "case_height_m": 0.2,
            }],
        }],
        "pio_generator": {
            "strategy_name": "statistical_multi_sku",
            "avg_items_needed_per_order": 2.0,
            "avg_cases_per_item": 5.0,
            "order_arrival_interval_s": 120.0,
            "target_outbound_cubature": "CUB-EURO-PALLET-STD",
        },
    }
    config = WarehouseConfig(**config_dict)
    scheduler = SCPScheduler()

    # Case 1: No pending PIOs -> uses configured rate (300 cases/hr) -> HoS = 600 / 300 = 2.0 hours
    hos1 = scheduler.calculate_hours_of_supply(uow, state_id, config, sim_time=0.0)
    assert hos1 == 2.0

    # Case 2: Heavy pending demand exceeding configured rate:
    # 1200 unpicked cases due in 1 hour (horizon H=1.0) -> R_pending = 1200 cases/hr > 300
    # HoS = 600 / 1200 = 0.5 hours
    cub = uow.inventory.get_cubature_by_name(state_id, "CUB-EURO-PALLET-STD")
    cub_id = cub.id if cub else uuid4()
    pio = PickingOrder(
        state_id=state_id,
        pio_number="PIO-HEAVY-001",
        target_cubature_id=cub_id,
        status=OrderStatus.RELEASED,
        total_cases_required=1200,
        total_cases_picked=0,
        planned_start_time=0.0,
        latest_finish_time=3600.0,  # 1 hour
    )
    uow.orders.save_picking_order(pio)

    hos2 = scheduler.calculate_hours_of_supply(uow, state_id, config, sim_time=0.0)
    assert hos2 == 0.5
