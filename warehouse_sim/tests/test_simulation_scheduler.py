"""Unit tests for SCPScheduler (station selection, hours of supply, capacity gating, replenishment)."""

from __future__ import annotations

from uuid import uuid4

import pytest
from sqlmodel import Session, SQLModel, create_engine, select

from warehouse_sim.src.config_schema import WarehouseConfig, load_warehouse_config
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
    RepackingOrder,
    RepackingStation,
    SimulationProfile,
    SimulationRunStatus,
    SimulationState,
    StationType,
    StorageArea,
    StorageAreaType,
    TransportOrder,
)
from warehouse_sim.src.simulation.bootstrap import StateBootstrapper, initialize_state_from_config
from warehouse_sim.src.simulation.scheduler import SCPScheduler, SchedulerTickReport


@pytest.fixture
def test_db_session():
    """In-memory SQLite session with full DDL initialized."""
    engine = create_engine("sqlite:///:memory:")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


@pytest.fixture
def db_manager() -> DatabaseManager:
    manager = DatabaseManager("sqlite:///:memory:")
    manager.create_db_and_tables()
    return manager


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


def _clear_picking_reserve_trays(uow: UnitOfWork, state_id) -> None:
    """Helper to unassign pre-seeded reserve trays for clean testing of replenishment."""
    pr_trays = uow.inventory.get_loading_units(state_id, StorageAreaType.PICKING_RESERVE)
    for t in pr_trays:
        t.current_area_type = None
        uow.inventory.save_loading_unit(t)
    pr = uow.inventory.get_storage_area_by_type(state_id, StorageAreaType.PICKING_RESERVE)
    if pr:
        pr.current_units_count = 0
        pr.reserved_inbound_count = 0
        uow.inventory.save_storage_area(pr)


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

    r2 = _create_station("RS-ROBOT-02", OperatorType.ROBOT, available_at_sim_time=10.0)
    r1 = _create_station("RS-ROBOT-01", OperatorType.ROBOT, available_at_sim_time=10.0)
    selected = scheduler.select_repacking_station(lu, pkv, [r2, r1])
    assert selected is not None
    assert selected.station_code == "RS-ROBOT-01"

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
        latest_finish_time=3600.0,
    )
    uow.orders.save_picking_order(pio)

    hos2 = scheduler.calculate_hours_of_supply(uow, state_id, config, sim_time=0.0)
    assert hos2 == 0.5


# =====================================================================
# Task 2 Tests: schedule_tick
# =====================================================================

def test_schedule_tick_capacity_gate(db_manager: DatabaseManager):
    """Verifies that when C_free < M, no RPO is released and existing trays are preserved."""
    config = load_warehouse_config("warehouse_sim/config/default_warehouse.yaml")
    scheduler = SCPScheduler()

    with db_manager.unit_of_work() as uow:
        state = initialize_state_from_config(uow, "default_warehouse", "test_cap_gate", config, 42)
        _clear_picking_reserve_trays(uow, state.id)

        # Set Picking Reserve capacity to 500, current units to 495 -> C_free = 5
        pr = uow.inventory.get_storage_area_by_type(state.id, StorageAreaType.PICKING_RESERVE)
        assert pr is not None
        pr.current_units_count = 495
        pr.reserved_inbound_count = 0
        uow.inventory.save_storage_area(pr)

        # SKU-1001 has cases_per_layer = 8. Since C_free = 5 < 8, gate is closed!
        item = uow.inventory.get_item_by_number(state.id, "SKU-1001")
        assert item is not None
        pkvs = uow.inventory.get_packaging_versions(state.id, item.id)
        pkv = pkvs[0]
        assert pkv.cases_per_layer == 8

        cub = uow.inventory.get_cubatures(state.id)[0]
        pio = PickingOrder(
            state_id=state.id,
            pio_number="PIO-GATE-001",
            target_cubature_id=cub.id,
            status=OrderStatus.PLANNED,
            total_cases_required=8,
            planned_start_time=100.0,
            latest_finish_time=500.0,
        )
        uow.orders.save_picking_order(pio)
        line = PickingOrderLine(
            state_id=state.id,
            pio_id=pio.id,
            item_id=item.id,
            pkv_id=pkv.id,
            cases_required=8,
            sequence_index=0,
        )
        uow.orders.save_picking_order_line(line)

        report = scheduler.schedule_tick(uow, state.id, config, sim_time=0.0)

        # Gate was closed -> 0 RPOs created, 0 released
        assert len(report.created_rpos) == 0
        assert len(report.released_rpos) == 0
        assert pr.reserved_inbound_count == 0


def test_schedule_tick_head_of_line_deficit_reservation(db_manager: DatabaseManager):
    """Verifies that head-of-line deficit D_head prevents order 2 from consuming reserved capacity."""
    config = load_warehouse_config("warehouse_sim/config/default_warehouse.yaml")
    scheduler = SCPScheduler()

    with db_manager.unit_of_work() as uow:
        state = initialize_state_from_config(uow, "default_warehouse", "test_edd_res", config, 42)
        _clear_picking_reserve_trays(uow, state.id)

        # High Bay has pallets for SKU-1001 (M=8) and SKU-1002 (M=8)
        item1 = uow.inventory.get_item_by_number(state.id, "SKU-1001")
        pkv1 = uow.inventory.get_packaging_versions(state.id, item1.id)[0]
        item2 = uow.inventory.get_item_by_number(state.id, "SKU-1002")
        pkv2 = uow.inventory.get_packaging_versions(state.id, item2.id)[0]
        cub = uow.inventory.get_cubatures(state.id)[0]

        # Make pallets for SKU-1001 have only 8 cases (1 layer) in High Bay
        hb_pallets1 = uow.inventory.get_loading_units(state.id, StorageAreaType.HIGH_BAY_RESERVE)
        for p in hb_pallets1:
            for itm in uow.inventory.get_loading_unit_items(p.id):
                if itm.item_id == item1.id:
                    itm.case_quantity = 8
                    uow.inventory.save_loading_unit_item(itm)

        # Ensure Picking Reserve is empty, and C_max is set to 16
        pr = uow.inventory.get_storage_area_by_type(state.id, StorageAreaType.PICKING_RESERVE)
        pr.current_units_count = 0
        pr.reserved_inbound_count = 0
        uow.inventory.save_storage_area(pr)
        config.storage.picking_reserve_max_trays = 16

        # Make sure only 1 repacking station is available
        stations = uow.stations.get_stations(state.id, StationType.REPACKING)
        for s in stations[1:]:
            s.is_busy = True
            uow.stations.save_station(s)

        # PIO-1 (earlier deadline: planned_start_time=100.0): requires 16 cases of SKU-1001 (deficit = 16)
        pio1 = PickingOrder(
            state_id=state.id,
            pio_number="PIO-EDD-001",
            target_cubature_id=cub.id,
            status=OrderStatus.PLANNED,
            total_cases_required=16,
            planned_start_time=100.0,
            latest_finish_time=400.0,
        )
        uow.orders.save_picking_order(pio1)
        line1 = PickingOrderLine(
            state_id=state.id,
            pio_id=pio1.id,
            item_id=item1.id,
            pkv_id=pkv1.id,
            cases_required=16,
            sequence_index=0,
        )
        uow.orders.save_picking_order_line(line1)

        # PIO-2 (later deadline: planned_start_time=200.0): requires 8 cases of SKU-1002
        pio2 = PickingOrder(
            state_id=state.id,
            pio_number="PIO-EDD-002",
            target_cubature_id=cub.id,
            status=OrderStatus.PLANNED,
            total_cases_required=8,
            planned_start_time=200.0,
            latest_finish_time=600.0,
        )
        uow.orders.save_picking_order(pio2)
        line2 = PickingOrderLine(
            state_id=state.id,
            pio_id=pio2.id,
            item_id=item2.id,
            pkv_id=pkv2.id,
            cases_required=8,
            sequence_index=0,
        )
        uow.orders.save_picking_order_line(line2)

        # Tick: PIO-1 gets the 1 available station and releases 1 layer (8 cases, limited by pallet).
        # C_free was 16, now C_free becomes 16 - 8 = 8.
        # PIO-1 still needs 8 cases, so D_head = 8.
        # PIO-2 has C_avail = max(0, C_free - D_head) = 8 - 8 = 0 < 8.
        # Therefore, PIO-2 CANNOT release an RPO!
        report = scheduler.schedule_tick(uow, state.id, config, sim_time=0.0)

        assert len(report.released_rpos) == 1
        rpo = uow.orders.get_repacking_orders(state.id)[0]
        assert rpo.item_id == item1.id
        assert rpo.cases_to_yield == 8

        # Inbound count increased to 8
        pr = uow.inventory.get_storage_area_by_type(state.id, StorageAreaType.PICKING_RESERVE)
        assert pr.reserved_inbound_count == 8


def test_schedule_tick_high_bay_stockout_blocks_pio(db_manager: DatabaseManager):
    """Verifies that an order requesting items exceeding High Bay stock transitions to OrderStatus.BLOCKED."""
    config = load_warehouse_config("warehouse_sim/config/default_warehouse.yaml")
    scheduler = SCPScheduler()

    with db_manager.unit_of_work() as uow:
        state = initialize_state_from_config(uow, "default_warehouse", "test_stockout", config, 42)

        # SKU-1003 has 20 pallets initially in High Bay
        item = uow.inventory.get_item_by_number(state.id, "SKU-1003")
        assert item is not None
        pkv = uow.inventory.get_packaging_versions(state.id, item.id)[0]
        cub = uow.inventory.get_cubatures(state.id)[0]

        # Total cases in High Bay for SKU-1003 = 20 pallets * 24 cases = 480 cases
        # Order requests 1000 cases (> 480 cases) -> Stockout!
        pio = PickingOrder(
            state_id=state.id,
            pio_number="PIO-STOCKOUT-001",
            target_cubature_id=cub.id,
            status=OrderStatus.PLANNED,
            total_cases_required=1000,
            planned_start_time=100.0,
            latest_finish_time=500.0,
        )
        uow.orders.save_picking_order(pio)
        line = PickingOrderLine(
            state_id=state.id,
            pio_id=pio.id,
            item_id=item.id,
            pkv_id=pkv.id,
            cases_required=1000,
            sequence_index=0,
        )
        uow.orders.save_picking_order_line(line)

        report = scheduler.schedule_tick(uow, state.id, config, sim_time=0.0)

        assert pio.id in report.blocked_pios
        refreshed_pio = uow.orders.get_picking_orders(state.id)
        target_pio = next(p for p in refreshed_pio if p.id == pio.id)
        assert target_pio.status == OrderStatus.BLOCKED


def test_schedule_tick_layer_quantization(db_manager: DatabaseManager):
    """Verifies layer quantization rounds up to integer layers but respects pallet and capacity bounds."""
    config = load_warehouse_config("warehouse_sim/config/default_warehouse.yaml")
    scheduler = SCPScheduler()

    with db_manager.unit_of_work() as uow:
        state = initialize_state_from_config(uow, "default_warehouse", "test_layer_quant", config, 42)
        _clear_picking_reserve_trays(uow, state.id)

        # SKU-1001: cases_per_layer = 8
        item = uow.inventory.get_item_by_number(state.id, "SKU-1001")
        pkv = uow.inventory.get_packaging_versions(state.id, item.id)[0]
        cub = uow.inventory.get_cubatures(state.id)[0]

        # Order requests 10 cases -> ceil(10 / 8) = 2 layers (16 cases)
        pio = PickingOrder(
            state_id=state.id,
            pio_number="PIO-QUANT-001",
            target_cubature_id=cub.id,
            status=OrderStatus.PLANNED,
            total_cases_required=10,
            planned_start_time=100.0,
            latest_finish_time=500.0,
        )
        uow.orders.save_picking_order(pio)
        line = PickingOrderLine(
            state_id=state.id,
            pio_id=pio.id,
            item_id=item.id,
            pkv_id=pkv.id,
            cases_required=10,
            sequence_index=0,
        )
        uow.orders.save_picking_order_line(line)

        report = scheduler.schedule_tick(uow, state.id, config, sim_time=0.0)

        assert len(report.released_rpos) == 1
        rpo = uow.orders.get_repacking_orders(state.id)[0]
        assert rpo.layers_to_repack == 2
        assert rpo.cases_to_yield == 16


def test_schedule_tick_station_exclusivity(db_manager: DatabaseManager):
    """Verifies that repacking and picking stations never take more than 1 active order at a time."""
    config = load_warehouse_config("warehouse_sim/config/default_warehouse.yaml")
    scheduler = SCPScheduler()

    with db_manager.unit_of_work() as uow:
        state = initialize_state_from_config(uow, "default_warehouse", "test_exclusivity", config, 42)
        _clear_picking_reserve_trays(uow, state.id)

        # In default_warehouse: 2 robot stations + 1 worker station = 3 repacking stations total.
        stations = uow.stations.get_stations(state.id, StationType.REPACKING)
        assert len(stations) == 3

        item = uow.inventory.get_item_by_number(state.id, "SKU-1001")
        pkv = uow.inventory.get_packaging_versions(state.id, item.id)[0]
        cub = uow.inventory.get_cubatures(state.id)[0]

        # Create 5 orders requiring SKU-1001 with deadlines:
        # Order 1 & 2 will take the 2 robots.
        # Order 3 has planned_start_time=100.0, so rpo_latest_finish = 100 - 30 = 70.0.
        # Since robots are busy until 85.0s, waiting for robot would violate 70.0s deadline!
        # Thus Order 3 falls back to the WORKER station!
        # Orders 4 & 5 find all 3 stations busy and cannot release.
        for i in range(5):
            planned_start = 100.0 + (i * 5.0)
            pio = PickingOrder(
                state_id=state.id,
                pio_number=f"PIO-EXCL-{i+1:03d}",
                target_cubature_id=cub.id,
                status=OrderStatus.PLANNED,
                total_cases_required=8,
                planned_start_time=planned_start,
                latest_finish_time=planned_start + 300.0,
            )
            uow.orders.save_picking_order(pio)
            line = PickingOrderLine(
                state_id=state.id,
                pio_id=pio.id,
                item_id=item.id,
                pkv_id=pkv.id,
                cases_required=8,
                sequence_index=0,
            )
            uow.orders.save_picking_order_line(line)

        report = scheduler.schedule_tick(uow, state.id, config, sim_time=0.0)

        # Exactly 3 RPOs should be released (1 per station)
        assert len(report.released_rpos) == 3

        # Every repacking station must now be busy with an active_order_id set
        for s in uow.stations.get_stations(state.id, StationType.REPACKING):
            assert s.is_busy is True
            assert s.active_order_id is not None

        # Subsequent tick at sim_time=0.0 cannot assign more RPOs because all stations are busy
        report2 = scheduler.schedule_tick(uow, state.id, config, sim_time=0.0)
        assert len(report2.released_rpos) == 0


def test_schedule_tick_fifo_tray_allocation(db_manager: DatabaseManager):
    """Verifies that trays in Picking Reserve are allocated in lu_barcode ASC order."""
    config = load_warehouse_config("warehouse_sim/config/default_warehouse.yaml")
    scheduler = SCPScheduler()

    with db_manager.unit_of_work() as uow:
        state = initialize_state_from_config(uow, "default_warehouse", "test_fifo_tray", config, 42)

        item = uow.inventory.get_item_by_number(state.id, "SKU-1001")
        pkv = uow.inventory.get_packaging_versions(state.id, item.id)[0]
        cub = uow.inventory.get_cubatures(state.id)[0]

        # Query all trays in reserve for SKU-1001
        pr_trays = uow.inventory.get_loading_units(state.id, StorageAreaType.PICKING_RESERVE)
        sku_trays = []
        for t in pr_trays:
            items = uow.inventory.get_loading_unit_items(t.id)
            if items and items[0].item_id == item.id:
                sku_trays.append(t)

        sku_trays.sort(key=lambda t: t.lu_barcode)
        assert len(sku_trays) >= 5

        # Create PIO requiring 2 cases
        pio = PickingOrder(
            state_id=state.id,
            pio_number="PIO-FIFO-001",
            target_cubature_id=cub.id,
            status=OrderStatus.PLANNED,
            total_cases_required=2,
            planned_start_time=100.0,
            latest_finish_time=500.0,
        )
        uow.orders.save_picking_order(pio)
        line = PickingOrderLine(
            state_id=state.id,
            pio_id=pio.id,
            item_id=item.id,
            pkv_id=pkv.id,
            cases_required=2,
            sequence_index=0,
        )
        uow.orders.save_picking_order_line(line)

        report = scheduler.schedule_tick(uow, state.id, config, sim_time=0.0)

        assert report.allocated_trays == 2
        # Verify the two allocated trays correspond to the first two barcodes
        tray1 = uow.inventory.get_loading_unit_by_barcode(state.id, sku_trays[0].lu_barcode)
        tray2 = uow.inventory.get_loading_unit_by_barcode(state.id, sku_trays[1].lu_barcode)
        tray3 = uow.inventory.get_loading_unit_by_barcode(state.id, sku_trays[2].lu_barcode)

        assert tray1.allocated_to_order_id == pio.id
        assert tray2.allocated_to_order_id == pio.id
        assert tray3.allocated_to_order_id is None


def test_schedule_tick_pio_picking_station_assignment(db_manager: DatabaseManager):
    """Verifies that PIO with all cases allocated in reserve transitions to IN_PROGRESS and dispatches first tray."""
    config = load_warehouse_config("warehouse_sim/config/default_warehouse.yaml")
    scheduler = SCPScheduler()

    with db_manager.unit_of_work() as uow:
        state = initialize_state_from_config(uow, "default_warehouse", "test_pio_assign", config, 42)

        item = uow.inventory.get_item_by_number(state.id, "SKU-1001")
        pkv = uow.inventory.get_packaging_versions(state.id, item.id)[0]
        cub = uow.inventory.get_cubatures(state.id)[0]

        # Order requires 2 cases, planned_start_time=50.0
        pio = PickingOrder(
            state_id=state.id,
            pio_number="PIO-ASSIGN-001",
            target_cubature_id=cub.id,
            status=OrderStatus.PLANNED,
            total_cases_required=2,
            planned_start_time=50.0,
            latest_finish_time=200.0,
        )
        uow.orders.save_picking_order(pio)
        line = PickingOrderLine(
            state_id=state.id,
            pio_id=pio.id,
            item_id=item.id,
            pkv_id=pkv.id,
            cases_required=2,
            sequence_index=0,
        )
        uow.orders.save_picking_order_line(line)

        # Tick at sim_time=50.0:
        # Allocates 2 reserve trays, sees all required cases present and sim_time >= planned_start_time ->
        # assigns to idle picking robot, dispatches first tray via TPO
        report = scheduler.schedule_tick(uow, state.id, config, sim_time=50.0)

        assert pio.id in report.assigned_pios
        refreshed_pio = uow.orders.get_picking_orders(state.id)[0]
        assert refreshed_pio.status == OrderStatus.IN_PROGRESS
        assert refreshed_pio.target_station_id is not None

        # A TPO was dispatched for the first tray
        assert len(report.dispatched_tpos) >= 1
        tpos = uow.orders.get_transport_orders(state.id)
        tray_tpos = [t for t in tpos if t.related_pio_id == pio.id]
        assert len(tray_tpos) == 1
        assert tray_tpos[0].source_zone == StorageAreaType.PICKING_RESERVE.value
        assert tray_tpos[0].status == OrderStatus.IN_PROGRESS
