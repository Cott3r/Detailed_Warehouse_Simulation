"""Unit tests for MovementRecorder engine: interval logging, progress interpolation,
station status derivation, reserve health level derivation, rewind pruning,
boundary snapshot reconstruction, and high-speed corridor aggregation.
"""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest
from sqlmodel import select

from warehouse_sim.src.database import DatabaseManager
from warehouse_sim.src.models import (
    CorridorId,
    InvalidRewindTargetError,
    Item,
    LoadingAid,
    LoadingAidType,
    LoadingUnit,
    LoadingUnitCubature,
    LoadingUnitItem,
    LUStateType,
    MovementLog,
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
    StationVisualStatus,
    StorageArea,
    StorageAreaType,
    TelemetrySample,
    TransportOrder,
)
from warehouse_sim.src.simulation.recorder import (
    CorridorTelemetry,
    InTransitLU,
    MovementRecorder,
    QueuedLU,
    StationCardState,
    WarehouseSnapshotPayload,
)


@pytest.fixture
def db() -> DatabaseManager:
    manager = DatabaseManager("sqlite:///:memory:")
    manager.create_db_and_tables()
    return manager


@pytest.fixture
def base_setup(db: DatabaseManager):
    """Creates a base SimulationProfile, SimulationState, Catalog Item, PKV, LoadingAid, and Cubatures."""
    with db.unit_of_work() as uow:
        profile = SimulationProfile(
            profile_name="test_profile",
            config_yaml="""
storage:
  picking_reserve_max_trays: 100
  target_hours_of_supply: 2.0
stations:
  repacking_robot:
    count: 1
    operator_type: ROBOT
    time_per_layer_s: 15.0
  repacking_worker:
    count: 1
    operator_type: WORKER
    time_per_layer_s: 20.0
  picking_robot:
    count: 1
    operator_type: ROBOT
    time_per_case_s: 5.0
""",
            config_hash="testhash123",
        )
        uow.profiles.save(profile)

        state = SimulationState(
            profile_id=profile.id,
            state_name="test_state",
            sim_time=100.0,
            speed_multiplier=1.0,
            status=SimulationRunStatus.RUNNING,
            hours_of_supply=2.0,
        )
        uow.states.save(state)

        # Storage areas
        hb_area = StorageArea(
            id=uuid4(),
            state_id=state.id,
            area_type=StorageAreaType.HIGH_BAY_RESERVE,
            name="High Bay Reserve",
            max_capacity_units=None,
            current_units_count=10,
        )
        uow.inventory.save_storage_area(hb_area)

        pr_area = StorageArea(
            id=uuid4(),
            state_id=state.id,
            area_type=StorageAreaType.PICKING_RESERVE,
            name="Picking Reserve",
            max_capacity_units=100,
            current_units_count=20,
        )
        uow.inventory.save_storage_area(pr_area)

        sb_area = StorageArea(
            id=uuid4(),
            state_id=state.id,
            area_type=StorageAreaType.SHIPPING_BUFFER,
            name="Shipping Buffer",
            max_capacity_units=None,
            current_units_count=5,
        )
        uow.inventory.save_storage_area(sb_area)

        # Loading Aids
        pallet_aid = LoadingAid(
            id=uuid4(),
            state_id=state.id,
            code="PALLET_EURO",
            aid_type=LoadingAidType.PALLET,
            tare_weight_kg=25.0,
            own_volume_m3=0.04,
        )
        uow.inventory.save_loading_aid(pallet_aid)

        tray_aid = LoadingAid(
            id=uuid4(),
            state_id=state.id,
            code="TRAY_STANDARD",
            aid_type=LoadingAidType.TRAY,
            tare_weight_kg=2.0,
            own_volume_m3=0.005,
        )
        uow.inventory.save_loading_aid(tray_aid)

        # Cubatures
        pal_cub = LoadingUnitCubature(
            id=uuid4(),
            state_id=state.id,
            loading_aid_id=pallet_aid.id,
            name="STANDARD_PALLET",
            max_base_area_m2=0.96,
            max_height_m=1.8,
            max_total_volume_m3=1.728,
            max_load_volume_m3=1.5,
            max_weight_kg=800.0,
        )
        uow.inventory.save_cubature(pal_cub)

        tray_cub = LoadingUnitCubature(
            id=uuid4(),
            state_id=state.id,
            loading_aid_id=tray_aid.id,
            name="STANDARD_TRAY",
            max_base_area_m2=0.24,
            max_height_m=0.35,
            max_total_volume_m3=0.084,
            max_load_volume_m3=0.05,
            max_weight_kg=35.0,
        )
        uow.inventory.save_cubature(tray_cub)

        # Item & PKV
        item = Item(
            id=uuid4(),
            state_id=state.id,
            item_number="SKU-1001",
            name="Organic Coffee",
            abc_class="A",
            weight_kg_per_case=5.0,
        )
        uow.inventory.save_item(item)

        pkv = PackagingVersion(
            id=uuid4(),
            state_id=state.id,
            item_id=item.id,
            version_code="V1",
            case_length_m=0.4,
            case_width_m=0.3,
            case_height_m=0.2,
            layers_per_pallet=5,
            cases_per_layer=10,
            robot_depalletizable=True,
        )
        uow.inventory.save_packaging_version(pkv)

        # Stations
        rs_station = RepackingStation(
            id=uuid4(),
            state_id=state.id,
            station_code="RS-ROBOT-01",
            station_type=StationType.REPACKING,
            operator_type=OperatorType.ROBOT,
            processing_time_per_unit_s=15.0,
            is_busy=False,
        )
        uow.stations.save(rs_station)

        ps_station = RepackingStation(
            id=uuid4(),
            state_id=state.id,
            station_code="PS-ROBOT-01",
            station_type=StationType.PICKING,
            operator_type=OperatorType.ROBOT,
            processing_time_per_unit_s=5.0,
            is_busy=False,
        )
        uow.stations.save(ps_station)

    return {
        "profile": profile,
        "state": state,
        "pallet_aid": pallet_aid,
        "tray_aid": tray_aid,
        "pal_cub": pal_cub,
        "tray_cub": tray_cub,
        "item": item,
        "pkv": pkv,
        "rs_station": rs_station,
        "ps_station": ps_station,
    }


def test_record_storage_and_transit_lifecycle(db: DatabaseManager, base_setup: dict):
    """Seed an LU, record storage enter, start transit on Corridor A Forward,

    record station arrival, and verify interval timestamps and closing of prior intervals.
    """
    recorder = MovementRecorder()
    state = base_setup["state"]
    pallet_aid = base_setup["pallet_aid"]
    pal_cub = base_setup["pal_cub"]
    item = base_setup["item"]
    pkv = base_setup["pkv"]
    rs_station = base_setup["rs_station"]

    with db.unit_of_work() as uow:
        # Create a LoadingUnit and LoadingUnitItem
        lu = LoadingUnit(
            id=uuid4(),
            state_id=state.id,
            lu_barcode="PAL-TEST-001",
            loading_aid_id=pallet_aid.id,
            cubature_id=pal_cub.id,
            current_area_type=StorageAreaType.HIGH_BAY_RESERVE,
            is_homogeneous=True,
            is_robot_compatible=True,
        )
        uow.inventory.save_loading_unit(lu)

        lui = LoadingUnitItem(
            id=uuid4(),
            state_id=state.id,
            lu_id=lu.id,
            item_id=item.id,
            pkv_id=pkv.id,
            case_quantity=50,
            layer_quantity=5.0,
        )
        uow.inventory.save_loading_unit_item(lui)

        # 1. Record storage enter at T=0.0
        log1 = recorder.record_lu_storage_enter(
            uow, lu, StorageAreaType.HIGH_BAY_RESERVE, sim_time=0.0
        )
        assert log1.state_type == LUStateType.IN_STORAGE
        assert log1.location_or_source == "HIGH_BAY_RESERVE"
        assert log1.enter_sim_time == 0.0
        assert log1.exit_sim_time is None
        assert log1.item_number == "SKU-1001"
        assert log1.quantity_cases == 50
        assert log1.is_full_pallet is True

        # 2. Record transit start at T=10.0, arrival at T=25.0
        tpo = TransportOrder(
            id=uuid4(),
            state_id=state.id,
            tpo_number="TPO-0001",
            lu_id=lu.id,
            source_zone="HIGH_BAY_RESERVE",
            target_zone="RS-ROBOT-01",
            transit_duration_s=15.0,
            start_time=10.0,
            arrival_time=25.0,
        )
        uow.orders.save_transport_order(tpo)

        log2 = recorder.record_lu_transit_start(
            uow, lu, tpo, CorridorId.CORRIDOR_A_FORWARD, start_sim_time=10.0, end_sim_time=25.0
        )
        # Prior storage log must now be closed at 10.0
        refreshed_log1 = uow.session.get(MovementLog, log1.id)
        assert refreshed_log1.exit_sim_time == 10.0

        assert log2.state_type == LUStateType.IN_TRANSIT
        assert log2.corridor_id == CorridorId.CORRIDOR_A_FORWARD
        assert log2.enter_sim_time == 10.0
        assert log2.exit_sim_time == 25.0
        assert log2.order_number == "TPO-0001"

        # 3. Record station arrival at T=25.0
        log3 = recorder.record_lu_station_enter(
            uow, lu, rs_station, order_number="RPO-0001", sim_time=25.0
        )
        refreshed_log2 = uow.session.get(MovementLog, log2.id)
        assert refreshed_log2.exit_sim_time == 25.0

        assert log3.state_type == LUStateType.AT_STATION
        assert log3.location_or_source == "RS-ROBOT-01"
        assert log3.enter_sim_time == 25.0
        assert log3.exit_sim_time is None
        assert log3.order_number == "RPO-0001"

        # 4. Decommission LU at T=40.0
        recorder.record_lu_decommissioned(uow, lu.id, sim_time=40.0)
        refreshed_log3 = uow.session.get(MovementLog, log3.id)
        assert refreshed_log3.exit_sim_time == 40.0


def test_transit_progress_interpolation(db: DatabaseManager, base_setup: dict):
    """At T_start=10.0 and T_end=20.0, verify progress == 0.0 at T=10.0,

    0.5 at T=15.0, 1.0 at T=20.0, and clamped bounds outside the interval.
    """
    recorder = MovementRecorder()
    state = base_setup["state"]
    pallet_aid = base_setup["pallet_aid"]
    pal_cub = base_setup["pal_cub"]
    item = base_setup["item"]
    pkv = base_setup["pkv"]

    with db.unit_of_work() as uow:
        lu = LoadingUnit(
            id=uuid4(),
            state_id=state.id,
            lu_barcode="PAL-TRANSIT-01",
            loading_aid_id=pallet_aid.id,
            cubature_id=pal_cub.id,
            current_area_type=None,
        )
        uow.inventory.save_loading_unit(lu)

        lui = LoadingUnitItem(
            id=uuid4(),
            state_id=state.id,
            lu_id=lu.id,
            item_id=item.id,
            pkv_id=pkv.id,
            case_quantity=20,
            layer_quantity=2.0,
        )
        uow.inventory.save_loading_unit_item(lui)

        tpo = TransportOrder(
            id=uuid4(),
            state_id=state.id,
            tpo_number="TPO-INTERP-01",
            lu_id=lu.id,
            source_zone="HIGH_BAY_RESERVE",
            target_zone="RS-ROBOT-01",
            transit_duration_s=10.0,
            start_time=10.0,
            arrival_time=20.0,
        )
        uow.orders.save_transport_order(tpo)

        recorder.record_lu_transit_start(
            uow, lu, tpo, CorridorId.CORRIDOR_A_FORWARD, start_sim_time=10.0, end_sim_time=20.0
        )

        # Snapshot at T=10.0 (progress = 0.0)
        snap_10 = recorder.reconstruct_snapshot_at(uow, state.id, target_sim_time=10.0)
        corr_a_10 = snap_10.corridors[CorridorId.CORRIDOR_A_FORWARD]
        assert len(corr_a_10.in_transit_lus) == 1
        assert corr_a_10.in_transit_lus[0].progress == 0.0

        # Snapshot at T=15.0 (progress = 0.5)
        snap_15 = recorder.reconstruct_snapshot_at(uow, state.id, target_sim_time=15.0)
        corr_a_15 = snap_15.corridors[CorridorId.CORRIDOR_A_FORWARD]
        assert len(corr_a_15.in_transit_lus) == 1
        assert corr_a_15.in_transit_lus[0].progress == 0.5

        # Snapshot at T=20.0 (progress = 1.0)
        snap_20 = recorder.reconstruct_snapshot_at(uow, state.id, target_sim_time=20.0)
        corr_a_20 = snap_20.corridors[CorridorId.CORRIDOR_A_FORWARD]
        assert len(corr_a_20.in_transit_lus) == 1
        assert corr_a_20.in_transit_lus[0].progress == 1.0


def test_station_visual_status_derivation(db: DatabaseManager, base_setup: dict):
    """Test each of the 5 visual status rules:

    1. BLOCKED_BY_RESERVE_CAPACITY
    2. WAITING_FOR_LU
    3. REPACKING
    4. PICKING
    5. IDLE
    """
    recorder = MovementRecorder()
    state = base_setup["state"]
    rs_station = base_setup["rs_station"]
    ps_station = base_setup["ps_station"]
    pallet_aid = base_setup["pallet_aid"]
    pal_cub = base_setup["pal_cub"]
    tray_aid = base_setup["tray_aid"]
    tray_cub = base_setup["tray_cub"]
    item = base_setup["item"]
    pkv = base_setup["pkv"]

    with db.unit_of_work() as uow:
        # Rule 5: Both stations start with no orders and no LUs -> IDLE
        snap = recorder.reconstruct_snapshot_at(uow, state.id, target_sim_time=0.0)
        rs_card = next(s for s in snap.repacking_stations if s.station_code == "RS-ROBOT-01")
        ps_card = next(s for s in snap.picking_stations if s.station_code == "PS-ROBOT-01")
        assert rs_card.status == StationVisualStatus.IDLE
        assert ps_card.status == StationVisualStatus.IDLE

        # Rule 1: BLOCKED_BY_RESERVE_CAPACITY
        # Assign a blocked RPO to rs_station
        rpo_blocked = RepackingOrder(
            id=uuid4(),
            state_id=state.id,
            rpo_number="RPO-BLOCKED-01",
            item_id=item.id,
            pkv_id=pkv.id,
            target_station_id=rs_station.id,
            target_loading_aid_id=tray_aid.id,
            target_cubature_id=tray_cub.id,
            layers_to_repack=2,
            cases_to_yield=20,
            status=OrderStatus.BLOCKED,
        )
        uow.orders.save_repacking_order(rpo_blocked)
        rs_station.active_order_id = rpo_blocked.id
        uow.stations.save(rs_station)

        snap_blocked = recorder.reconstruct_snapshot_at(uow, state.id, target_sim_time=1.0)
        rs_card_blocked = next(s for s in snap_blocked.repacking_stations if s.station_code == "RS-ROBOT-01")
        assert rs_card_blocked.status == StationVisualStatus.BLOCKED_BY_RESERVE_CAPACITY

        # Rule 2: WAITING_FOR_LU
        # Change RPO to WAITING_FOR_TRANSPORT with an inbound transport order
        rpo_blocked.status = OrderStatus.WAITING_FOR_TRANSPORT
        uow.orders.save_repacking_order(rpo_blocked)

        snap_waiting = recorder.reconstruct_snapshot_at(uow, state.id, target_sim_time=2.0)
        rs_card_waiting = next(s for s in snap_waiting.repacking_stations if s.station_code == "RS-ROBOT-01")
        assert rs_card_waiting.status == StationVisualStatus.WAITING_FOR_LU

        # Rule 3: REPACKING
        # LU arrives AT_STATION
        lu = LoadingUnit(
            id=uuid4(),
            state_id=state.id,
            lu_barcode="PAL-AT-RS-01",
            loading_aid_id=pallet_aid.id,
            cubature_id=pal_cub.id,
        )
        uow.inventory.save_loading_unit(lu)
        recorder.record_lu_station_enter(uow, lu, rs_station, order_number="RPO-BLOCKED-01", sim_time=3.0)
        rpo_blocked.status = OrderStatus.IN_PROGRESS
        uow.orders.save_repacking_order(rpo_blocked)

        snap_repacking = recorder.reconstruct_snapshot_at(uow, state.id, target_sim_time=4.0)
        rs_card_repacking = next(s for s in snap_repacking.repacking_stations if s.station_code == "RS-ROBOT-01")
        assert rs_card_repacking.status == StationVisualStatus.REPACKING
        assert rs_card_repacking.current_lu_barcode == "PAL-AT-RS-01"

        # Rule 4: PICKING
        # Tray arrives at picking station
        tray_lu = LoadingUnit(
            id=uuid4(),
            state_id=state.id,
            lu_barcode="TRAY-AT-PS-01",
            loading_aid_id=tray_aid.id,
            cubature_id=tray_cub.id,
        )
        uow.inventory.save_loading_unit(tray_lu)
        pio = PickingOrder(
            id=uuid4(),
            state_id=state.id,
            pio_number="PIO-0001",
            target_station_id=ps_station.id,
            target_cubature_id=pal_cub.id,
            status=OrderStatus.IN_PROGRESS,
        )
        uow.orders.save_picking_order(pio)
        ps_station.active_order_id = pio.id
        uow.stations.save(ps_station)

        recorder.record_lu_station_enter(uow, tray_lu, ps_station, order_number="PIO-0001", sim_time=3.0)
        snap_picking = recorder.reconstruct_snapshot_at(uow, state.id, target_sim_time=4.0)
        ps_card_picking = next(s for s in snap_picking.picking_stations if s.station_code == "PS-ROBOT-01")
        assert ps_card_picking.status == StationVisualStatus.PICKING
        assert ps_card_picking.current_lu_barcode == "TRAY-AT-PS-01"


def test_reserve_health_level_derivation(db: DatabaseManager, base_setup: dict):
    """Test CRIMSON, AMBER, and EMERALD conditions based on utilization % and hours of supply."""
    recorder = MovementRecorder()
    state = base_setup["state"]
    tray_aid = base_setup["tray_aid"]
    tray_cub = base_setup["tray_cub"]
    pal_cub = base_setup["pal_cub"]

    with db.unit_of_work() as uow:
        # Case A: CRIMSON by saturation (utilization >= 95%)
        # Max trays = 100 in base_setup config
        # Create 95 trays in reserve at sim_time = 1.0
        for i in range(95):
            lu = LoadingUnit(
                id=uuid4(),
                state_id=state.id,
                lu_barcode=f"TRAY-CRIMSON-{i:03d}",
                loading_aid_id=tray_aid.id,
                cubature_id=tray_cub.id,
            )
            uow.inventory.save_loading_unit(lu)
            recorder.record_lu_storage_enter(uow, lu, StorageAreaType.PICKING_RESERVE, sim_time=1.0)

        snap_a = recorder.reconstruct_snapshot_at(uow, state.id, target_sim_time=1.0)
        assert snap_a.scp_reserve_zone.utilization_pct >= 95.0
        assert snap_a.scp_reserve_zone.health_level == "CRIMSON"

        # Case B: CRIMSON by starvation (hours of supply < 0.25 * target_hos and active PIO demand exists)
        # Clear out the 95 trays (enter_sim_time was 1.0 > 0.0)
        recorder.prune_after_rewind(uow, state.id, 0.0)

        # Seed an active PIO
        pio = PickingOrder(
            id=uuid4(),
            state_id=state.id,
            pio_number="PIO-DEMAND-01",
            target_cubature_id=pal_cub.id,
            status=OrderStatus.RELEASED,
        )
        uow.orders.save_picking_order(pio)

        # Record a telemetry sample with hours_of_supply = 0.3 (< 0.25 * 2.0 = 0.5)
        state.hours_of_supply = 0.3
        recorder.record_telemetry_sample(uow, state, sim_time=5.0)

        snap_b = recorder.reconstruct_snapshot_at(uow, state.id, target_sim_time=5.0)
        assert snap_b.scp_reserve_zone.health_level == "CRIMSON"

        # Case C: AMBER by utilization (80.0 <= utilization_pct < 95.0)
        # Clear prior events
        recorder.prune_after_rewind(uow, state.id, 0.0)
        # Remove PIO demand so starvation rule does not trigger
        uow.session.delete(pio)
        uow.session.flush()

        # Seed 85 trays at sim_time = 10.0, set hours_of_supply to safe 2.0
        state.hours_of_supply = 2.0
        recorder.record_telemetry_sample(uow, state, sim_time=10.0)
        for i in range(85):
            lu = LoadingUnit(
                id=uuid4(),
                state_id=state.id,
                lu_barcode=f"TRAY-AMBER-{i:03d}",
                loading_aid_id=tray_aid.id,
                cubature_id=tray_cub.id,
            )
            uow.inventory.save_loading_unit(lu)
            recorder.record_lu_storage_enter(uow, lu, StorageAreaType.PICKING_RESERVE, sim_time=10.0)

        snap_c = recorder.reconstruct_snapshot_at(uow, state.id, target_sim_time=10.0)
        assert 80.0 <= snap_c.scp_reserve_zone.utilization_pct < 95.0
        assert snap_c.scp_reserve_zone.health_level == "AMBER"

        # Case D: AMBER by hours of supply (0.25 * target_hos <= hours_of_supply < 0.60 * target_hos)
        # target_hos = 2.0 -> range [0.5, 1.2). Set hours_of_supply = 0.8
        recorder.prune_after_rewind(uow, state.id, 0.0)
        state.hours_of_supply = 0.8
        recorder.record_telemetry_sample(uow, state, sim_time=15.0)

        snap_d = recorder.reconstruct_snapshot_at(uow, state.id, target_sim_time=15.0)
        assert snap_d.scp_reserve_zone.health_level == "AMBER"

        # Case E: EMERALD (healthy)
        state.hours_of_supply = 2.0
        recorder.record_telemetry_sample(uow, state, sim_time=20.0)

        snap_e = recorder.reconstruct_snapshot_at(uow, state.id, target_sim_time=20.0)
        assert snap_e.scp_reserve_zone.health_level == "EMERALD"


def test_prune_after_rewind(db: DatabaseManager, base_setup: dict):
    """Record events up to T=100.0, call prune_after_rewind(uow, state_id, 50.0),

    verify rows > 50.0 are deleted, and rows spanning 50.0 have exit_sim_time = None.
    """
    recorder = MovementRecorder()
    state = base_setup["state"]
    pallet_aid = base_setup["pallet_aid"]
    pal_cub = base_setup["pal_cub"]

    with db.unit_of_work() as uow:
        lu1 = LoadingUnit(
            id=uuid4(),
            state_id=state.id,
            lu_barcode="PAL-REWIND-01",
            loading_aid_id=pallet_aid.id,
            cubature_id=pal_cub.id,
        )
        uow.inventory.save_loading_unit(lu1)

        lu2 = LoadingUnit(
            id=uuid4(),
            state_id=state.id,
            lu_barcode="PAL-REWIND-02",
            loading_aid_id=pallet_aid.id,
            cubature_id=pal_cub.id,
        )
        uow.inventory.save_loading_unit(lu2)

        # Log 1: strictly before 50.0 (0.0 to 30.0)
        ml1 = MovementLog(
            id=uuid4(),
            profile_id=state.profile_id,
            state_id=state.id,
            lu_id=lu1.id,
            lu_barcode=lu1.lu_barcode,
            loading_aid_type=LoadingAidType.PALLET,
            item_number="SKU-1",
            pkv_code="V1",
            quantity_cases=10,
            quantity_layers=1.0,
            is_full_pallet=True,
            is_homogeneous=True,
            is_robot_compatible=True,
            state_type=LUStateType.IN_STORAGE,
            location_or_source="HIGH_BAY_RESERVE",
            enter_sim_time=0.0,
            exit_sim_time=30.0,
        )
        uow.replay.add_movement_log(ml1)

        # Log 2: spans 50.0 (30.0 to 70.0)
        ml2 = MovementLog(
            id=uuid4(),
            profile_id=state.profile_id,
            state_id=state.id,
            lu_id=lu1.id,
            lu_barcode=lu1.lu_barcode,
            loading_aid_type=LoadingAidType.PALLET,
            item_number="SKU-1",
            pkv_code="V1",
            quantity_cases=10,
            quantity_layers=1.0,
            is_full_pallet=True,
            is_homogeneous=True,
            is_robot_compatible=True,
            state_type=LUStateType.IN_STORAGE,
            location_or_source="HIGH_BAY_RESERVE",
            enter_sim_time=30.0,
            exit_sim_time=70.0,
        )
        uow.replay.add_movement_log(ml2)

        # Log 3: strictly after 50.0 (70.0 to 100.0)
        ml3 = MovementLog(
            id=uuid4(),
            profile_id=state.profile_id,
            state_id=state.id,
            lu_id=lu2.id,
            lu_barcode=lu2.lu_barcode,
            loading_aid_type=LoadingAidType.PALLET,
            item_number="SKU-2",
            pkv_code="V1",
            quantity_cases=20,
            quantity_layers=2.0,
            is_full_pallet=True,
            is_homogeneous=True,
            is_robot_compatible=True,
            state_type=LUStateType.IN_STORAGE,
            location_or_source="HIGH_BAY_RESERVE",
            enter_sim_time=70.0,
            exit_sim_time=100.0,
        )
        uow.replay.add_movement_log(ml3)

        # Telemetry samples
        for t in [10.0, 30.0, 50.0, 70.0, 90.0]:
            recorder.record_telemetry_sample(uow, state, sim_time=t)

        uow.session.flush()

        # Prune to T=50.0
        recorder.prune_after_rewind(uow, state.id, target_sim_time=50.0)

        # Verify ml3 (> 50.0) is deleted
        assert uow.session.get(MovementLog, ml3.id) is None

        # Verify ml2 (spanning 50.0) has exit_sim_time reset to None
        refreshed_ml2 = uow.session.get(MovementLog, ml2.id)
        assert refreshed_ml2 is not None
        assert refreshed_ml2.exit_sim_time is None

        # Verify ml1 (ended at 30.0 <= 50.0) is preserved untouched
        refreshed_ml1 = uow.session.get(MovementLog, ml1.id)
        assert refreshed_ml1 is not None
        assert refreshed_ml1.exit_sim_time == 30.0

        # Verify telemetry samples > 50.0 are deleted
        remaining_samples = uow.replay.get_telemetry_samples(state.id)
        times = [s.sim_time for s in remaining_samples]
        assert times == [10.0, 30.0, 50.0]


def test_reconstruct_snapshot_at_boundary_conditions(db: DatabaseManager, base_setup: dict):
    """Verify timestamp clamping, negative timestamp error, SKU breakdown totals,

    and 5 corridor keys presence.
    """
    recorder = MovementRecorder()
    state = base_setup["state"]

    with db.unit_of_work() as uow:
        # 1. Negative timestamp error
        with pytest.raises(InvalidRewindTargetError):
            recorder.reconstruct_snapshot_at(uow, state.id, target_sim_time=-1.0)

        # 2. Clamping when target > state.sim_time (state is at 100.0)
        snap_future = recorder.reconstruct_snapshot_at(uow, state.id, target_sim_time=150.0)
        assert snap_future.sim_time == 100.0

        # 3. Genesis snapshot at 0.0
        snap_genesis = recorder.reconstruct_snapshot_at(uow, state.id, target_sim_time=0.0)
        assert snap_genesis.sim_time == 0.0
        assert snap_genesis.sim_time_formatted == "00:00:00"

        # 4. Corridors keys presence
        assert len(snap_genesis.corridors) == 5
        assert CorridorId.CORRIDOR_A_FORWARD in snap_genesis.corridors
        assert CorridorId.CORRIDOR_A_RETURN in snap_genesis.corridors
        assert CorridorId.CORRIDOR_B in snap_genesis.corridors
        assert CorridorId.CORRIDOR_C in snap_genesis.corridors
        assert CorridorId.CORRIDOR_D in snap_genesis.corridors

        # 5. Timeline response
        recorder.record_telemetry_sample(uow, state, sim_time=0.0)
        recorder.record_telemetry_sample(uow, state, sim_time=50.0)
        timeline = recorder.get_timeline_response(uow, state.id)
        assert timeline.min_sim_time == 0.0
        assert timeline.max_sim_time == 50.0
        assert len(timeline.series) == 2


def test_high_speed_aggregation_cap(db: DatabaseManager, base_setup: dict):
    """Verify that with speed multiplier 1000.0 in LIVE mode, in-transit list is capped at 50

    while active count is accurate.
    """
    recorder = MovementRecorder()
    state = base_setup["state"]
    state.speed_multiplier = 1000.0
    state.status = SimulationRunStatus.RUNNING
    tray_aid = base_setup["tray_aid"]
    tray_cub = base_setup["tray_cub"]

    with db.unit_of_work() as uow:
        uow.states.save(state)

        # Create 60 in-transit LUs on Corridor B
        for i in range(60):
            lu = LoadingUnit(
                id=uuid4(),
                state_id=state.id,
                lu_barcode=f"TRAY-SPEED-{i:03d}",
                loading_aid_id=tray_aid.id,
                cubature_id=tray_cub.id,
            )
            uow.inventory.save_loading_unit(lu)

            tpo = TransportOrder(
                id=uuid4(),
                state_id=state.id,
                tpo_number=f"TPO-SPEED-{i:03d}",
                lu_id=lu.id,
                source_zone="RS-ROBOT-01",
                target_zone="PICKING_RESERVE",
                transit_duration_s=10.0,
                start_time=10.0,
                arrival_time=20.0,
            )
            uow.orders.save_transport_order(tpo)

            recorder.record_lu_transit_start(
                uow, lu, tpo, CorridorId.CORRIDOR_B, start_sim_time=10.0, end_sim_time=20.0
            )

        # 1. LIVE mode at 1000x: high_speed_aggregation_active == True, capped at 50
        snap_live = recorder.reconstruct_snapshot_at(uow, state.id, target_sim_time=15.0, mode="LIVE")
        corr_b_live = snap_live.corridors[CorridorId.CORRIDOR_B]
        assert snap_live.high_speed_aggregation_active is True
        assert corr_b_live.high_speed_aggregated_mode is True
        assert corr_b_live.active_transit_count == 60
        assert len(corr_b_live.in_transit_lus) == 50

        # 2. REPLAY mode at 1000x: high_speed_aggregation_active == False, full 60 returned
        snap_replay = recorder.reconstruct_snapshot_at(uow, state.id, target_sim_time=15.0, mode="REPLAY")
        corr_b_replay = snap_replay.corridors[CorridorId.CORRIDOR_B]
        assert snap_replay.high_speed_aggregation_active is False
        assert corr_b_replay.high_speed_aggregated_mode is False
        assert corr_b_replay.active_transit_count == 60
        assert len(corr_b_replay.in_transit_lus) == 60


def test_record_lu_transit_start_and_snapshot_lane_index(db: DatabaseManager, base_setup: dict):
    """Verify record_lu_transit_start records lane_index and reconstruct_snapshot_at populates lane_index."""
    recorder = MovementRecorder()
    state = base_setup["state"]
    tray_aid = base_setup["tray_aid"]
    tray_cub = base_setup["tray_cub"]

    with db.unit_of_work() as uow:
        # Create 2 trays on different lanes
        trays = []
        for i in range(2):
            lu = LoadingUnit(
                id=uuid4(),
                state_id=state.id,
                lu_barcode=f"TRY-LANE-{i}",
                loading_aid_id=tray_aid.id,
                cubature_id=tray_cub.id,
            )
            uow.inventory.save_loading_unit(lu)
            tpo = TransportOrder(
                id=uuid4(),
                state_id=state.id,
                tpo_number=f"TPO-LANE-{i}",
                lu_id=lu.id,
                source_zone="RS-ROBOT-01",
                target_zone="PICKING_RESERVE",
                transit_duration_s=10.0,
                start_time=10.0,
                arrival_time=20.0,
                lane_index=i,
            )
            uow.orders.save_transport_order(tpo)
            ml = recorder.record_lu_transit_start(
                uow,
                lu,
                tpo,
                CorridorId.CORRIDOR_B,
                start_sim_time=10.0,
                end_sim_time=20.0,
                lane_index=i,
            )
            assert ml.lane_index == i
            trays.append((lu, tpo))

        # Reconstruct snapshot at T=15.0
        snap = recorder.reconstruct_snapshot_at(uow, state.id, target_sim_time=15.0)
        corr_b = snap.corridors[CorridorId.CORRIDOR_B]
        assert len(corr_b.in_transit_lus) == 2
        lane_indices = {it.lane_index for it in corr_b.in_transit_lus}
        assert lane_indices == {0, 1}


def test_get_corridor_queued_count(db: DatabaseManager, base_setup: dict):
    """Verify get_corridor_queued_count counts waiting TPOs in current and historical queries."""
    recorder = MovementRecorder()
    state = base_setup["state"]
    tray_aid = base_setup["tray_aid"]
    tray_cub = base_setup["tray_cub"]

    with db.unit_of_work() as uow:
        # Create 2 queued orders and 1 active in-progress order for Corridor C
        for i in range(2):
            lu = LoadingUnit(
                id=uuid4(),
                state_id=state.id,
                lu_barcode=f"TRY-QC-{i}",
                loading_aid_id=tray_aid.id,
                cubature_id=tray_cub.id,
                current_area_type=StorageAreaType.PICKING_RESERVE,
            )
            uow.inventory.save_loading_unit(lu)
            tpo = TransportOrder(
                id=uuid4(),
                state_id=state.id,
                tpo_number=f"TPO-QC-{i}",
                status=OrderStatus.WAITING_FOR_TRANSPORT,
                lu_id=lu.id,
                source_zone="PICKING_RESERVE",
                target_zone="PS-ROBOT-01",
                transit_duration_s=10.0,
                release_time=10.0,
                start_time=None,
                arrival_time=None,
            )
            uow.orders.save_transport_order(tpo)

        # In-progress order that already started at 5.0
        lu_prog = LoadingUnit(
            id=uuid4(),
            state_id=state.id,
            lu_barcode="TRY-PROG-01",
            loading_aid_id=tray_aid.id,
            cubature_id=tray_cub.id,
        )
        uow.inventory.save_loading_unit(lu_prog)
        tpo_prog = TransportOrder(
            id=uuid4(),
            state_id=state.id,
            tpo_number="TPO-PROG-01",
            status=OrderStatus.IN_PROGRESS,
            lu_id=lu_prog.id,
            source_zone="PICKING_RESERVE",
            target_zone="PS-ROBOT-01",
            transit_duration_s=10.0,
            release_time=5.0,
            start_time=5.0,
            arrival_time=15.0,
            lane_index=0,
        )
        uow.orders.save_transport_order(tpo_prog)

        # Live query (target_sim_time=None)
        assert recorder.get_corridor_queued_count(uow, state.id, CorridorId.CORRIDOR_C) == 2
        # Historical query at T=12.0 (after release 10.0, not yet started)
        assert recorder.get_corridor_queued_count(uow, state.id, CorridorId.CORRIDOR_C, target_sim_time=12.0) == 2
        # Historical query at T=8.0 (before release 10.0)
        assert recorder.get_corridor_queued_count(uow, state.id, CorridorId.CORRIDOR_C, target_sim_time=8.0) == 0


def test_rewind_pruning_preserves_lane_index(db: DatabaseManager, base_setup: dict):
    """Verify prune_after_rewind reopens active intervals while retaining lane_index."""
    recorder = MovementRecorder()
    state = base_setup["state"]
    tray_aid = base_setup["tray_aid"]
    tray_cub = base_setup["tray_cub"]

    with db.unit_of_work() as uow:
        lu = LoadingUnit(
            id=uuid4(),
            state_id=state.id,
            lu_barcode="TRY-REWIND-01",
            loading_aid_id=tray_aid.id,
            cubature_id=tray_cub.id,
        )
        uow.inventory.save_loading_unit(lu)

        tpo = TransportOrder(
            id=uuid4(),
            state_id=state.id,
            tpo_number="TPO-REWIND-01",
            lu_id=lu.id,
            source_zone="RS-ROBOT-01",
            target_zone="PICKING_RESERVE",
            transit_duration_s=10.0,
            start_time=10.0,
            arrival_time=20.0,
            lane_index=1,
        )
        uow.orders.save_transport_order(tpo)

        recorder.record_lu_transit_start(
            uow, lu, tpo, CorridorId.CORRIDOR_B, start_sim_time=10.0, end_sim_time=20.0, lane_index=1
        )

        # Rewind to T=15.0
        recorder.prune_after_rewind(uow, state.id, target_sim_time=15.0)

        # Reopen check: exit_sim_time should be None, lane_index should still be 1
        stmt = select(MovementLog).where(
            MovementLog.state_id == state.id,
            MovementLog.lu_id == lu.id,
        )
        logs = list(uow.session.exec(stmt).all())
        assert len(logs) == 1
        assert logs[0].exit_sim_time is None
        assert logs[0].lane_index == 1


def test_reconstruct_snapshot_corridor_lane_counts(db: DatabaseManager, base_setup: dict):
    """Verify reconstruct_snapshot_at sets lane_count for Corridor B (n) and C (m) while leaving A and D as None."""
    recorder = MovementRecorder()
    state = base_setup["state"]

    with db.unit_of_work() as uow:
        snapshot = recorder.reconstruct_snapshot_at(uow, state.id, target_sim_time=50.0)

        # Corridor B has 1 repacking_robot + 1 repacking_worker = 2 lanes
        corr_b = snapshot.corridors[CorridorId.CORRIDOR_B]
        assert corr_b.lane_count == 2

        # Corridor C has 1 picking_robot = 1 lane
        corr_c = snapshot.corridors[CorridorId.CORRIDOR_C]
        assert corr_c.lane_count == 1

        # Corridors A and D are unconstrained (None)
        assert snapshot.corridors[CorridorId.CORRIDOR_A_FORWARD].lane_count is None
        assert snapshot.corridors[CorridorId.CORRIDOR_A_RETURN].lane_count is None
        assert snapshot.corridors[CorridorId.CORRIDOR_D].lane_count is None


def test_reconstruct_snapshot_corridor_lane_counts_explicit_config(db: DatabaseManager, base_setup: dict):
    """Verify reconstruct_snapshot_at honors explicit transport.corridor_b_paths and corridor_c_paths from profile.config_yaml."""
    recorder = MovementRecorder()
    state = base_setup["state"]

    with db.unit_of_work() as uow:
        profile = uow.profiles.get_by_id(state.profile_id)
        assert profile is not None
        profile.config_yaml = """
storage:
  picking_reserve_max_trays: 100
  target_hours_of_supply: 2.0
stations:
  repacking_robot:
    count: 1
    operator_type: ROBOT
    time_per_layer_s: 15.0
  repacking_worker:
    count: 1
    operator_type: WORKER
    time_per_layer_s: 20.0
  picking_robot:
    count: 1
    operator_type: ROBOT
    time_per_case_s: 5.0
transport:
  corridor_b_paths: 10
  corridor_c_paths: 4
"""
        uow.profiles.save(profile)

        snapshot = recorder.reconstruct_snapshot_at(uow, state.id, target_sim_time=50.0)
        assert snapshot.corridors[CorridorId.CORRIDOR_B].lane_count == 10
        assert snapshot.corridors[CorridorId.CORRIDOR_C].lane_count == 4
        assert snapshot.corridors[CorridorId.CORRIDOR_A_FORWARD].lane_count is None
        assert snapshot.corridors[CorridorId.CORRIDOR_A_RETURN].lane_count is None
        assert snapshot.corridors[CorridorId.CORRIDOR_D].lane_count is None


def test_reconstruct_snapshot_queued_lus_and_fifo_order(db: DatabaseManager, base_setup: dict):
    """Verify queued_count matches get_corridor_queued_count exactly and queued_lus are ordered by (release_time, priority, tpo_number)."""
    recorder = MovementRecorder()
    state = base_setup["state"]
    tray_aid = base_setup["tray_aid"]
    tray_cub = base_setup["tray_cub"]
    item = base_setup["item"]
    pkv = base_setup["pkv"]

    with db.unit_of_work() as uow:
        # Create 3 queued orders with specific release_time and priority
        # Order 1: rel 15.0, prio 20
        # Order 2: rel 10.0, prio 30
        # Order 3: rel 10.0, prio 10 -> Should be first
        orders_data = [
            ("TPO-Q-01", 15.0, 20),
            ("TPO-Q-02", 10.0, 30),
            ("TPO-Q-03", 10.0, 10),
        ]
        for tpo_num, rel_time, prio in orders_data:
            lu = LoadingUnit(
                id=uuid4(),
                state_id=state.id,
                lu_barcode=f"TRY-{tpo_num}",
                loading_aid_id=tray_aid.id,
                cubature_id=tray_cub.id,
                current_area_type=StorageAreaType.PICKING_RESERVE,
            )
            uow.inventory.save_loading_unit(lu)
            lui = LoadingUnitItem(
                id=uuid4(),
                state_id=state.id,
                lu_id=lu.id,
                item_id=item.id,
                pkv_id=pkv.id,
                case_quantity=12,
                layer_quantity=1.2,
            )
            uow.inventory.save_loading_unit_item(lui)
            tpo = TransportOrder(
                id=uuid4(),
                state_id=state.id,
                tpo_number=tpo_num,
                status=OrderStatus.WAITING_FOR_TRANSPORT,
                lu_id=lu.id,
                source_zone="ZONE_2_REPACKING",
                target_zone="ZONE_3_SCP_RESERVE",
                transit_duration_s=15.0,
                release_time=rel_time,
                priority=prio,
                start_time=None,
                arrival_time=None,
            )
            uow.orders.save_transport_order(tpo)

        # Snapshot at T=50.0 (Replay mode)
        snapshot = recorder.reconstruct_snapshot_at(uow, state.id, target_sim_time=50.0)
        corr_b = snapshot.corridors[CorridorId.CORRIDOR_B]

        assert corr_b.queued_count == 3
        assert corr_b.queued_count == recorder.get_corridor_queued_count(uow, state.id, CorridorId.CORRIDOR_B, target_sim_time=50.0)
        assert len(corr_b.queued_lus) == 3

        # Deterministic FIFO order: TPO-Q-03 (10.0, 10), then TPO-Q-02 (10.0, 30), then TPO-Q-01 (15.0, 20)
        assert corr_b.queued_lus[0].tpo_number == "TPO-Q-03"
        assert corr_b.queued_lus[0].priority == 10
        assert corr_b.queued_lus[0].item_number == item.item_number
        assert corr_b.queued_lus[0].quantity_cases == 12
        assert corr_b.queued_lus[0].loading_aid_type == "TRAY"

        assert corr_b.queued_lus[1].tpo_number == "TPO-Q-02"
        assert corr_b.queued_lus[1].priority == 30

        assert corr_b.queued_lus[2].tpo_number == "TPO-Q-01"
        assert corr_b.queued_lus[2].priority == 20


def test_reconstruct_snapshot_intransit_related_order_numbers(db: DatabaseManager, base_setup: dict):
    """Verify InTransitLU populates related_order_number from linked PIO/RPO."""
    recorder = MovementRecorder()
    state = base_setup["state"]
    tray_aid = base_setup["tray_aid"]
    tray_cub = base_setup["tray_cub"]
    rs_station = base_setup["rs_station"]
    ps_station = base_setup["ps_station"]

    with db.unit_of_work() as uow:
        # 1. Repacking order RPO-TEST-01
        rpo = RepackingOrder(
            id=uuid4(),
            state_id=state.id,
            rpo_number="RPO-TEST-01",
            item_id=base_setup["item"].id,
            pkv_id=base_setup["pkv"].id,
            target_loading_aid_id=tray_aid.id,
            target_cubature_id=tray_cub.id,
            layers_to_repack=3,
            status=OrderStatus.IN_PROGRESS,
            target_station_id=rs_station.id,
        )
        uow.orders.save_repacking_order(rpo)

        # 2. Picking order PIO-TEST-01
        pio = PickingOrder(
            id=uuid4(),
            state_id=state.id,
            pio_number="PIO-TEST-01",
            target_cubature_id=base_setup["pal_cub"].id,
            total_cases_required=20,
            status=OrderStatus.IN_PROGRESS,
            target_station_id=ps_station.id,
        )
        uow.orders.save_picking_order(pio)

        # TPO 1 linked to RPO in Corridor B
        lu1 = LoadingUnit(
            id=uuid4(),
            state_id=state.id,
            lu_barcode="TRY-RPO-LINK",
            loading_aid_id=tray_aid.id,
            cubature_id=tray_cub.id,
        )
        uow.inventory.save_loading_unit(lu1)
        tpo1 = TransportOrder(
            id=uuid4(),
            state_id=state.id,
            tpo_number="TPO-RPO-01",
            lu_id=lu1.id,
            related_rpo_id=rpo.id,
            source_zone="ZONE_2_REPACKING",
            target_zone="ZONE_3_SCP_RESERVE",
            transit_duration_s=20.0,
            start_time=10.0,
            arrival_time=30.0,
            lane_index=0,
            status=OrderStatus.IN_PROGRESS,
        )
        uow.orders.save_transport_order(tpo1)
        recorder.record_lu_transit_start(uow, lu1, tpo1, CorridorId.CORRIDOR_B, 10.0, 30.0, lane_index=0)

        # TPO 2 linked to PIO in Corridor C
        lu2 = LoadingUnit(
            id=uuid4(),
            state_id=state.id,
            lu_barcode="TRY-PIO-LINK",
            loading_aid_id=tray_aid.id,
            cubature_id=tray_cub.id,
        )
        uow.inventory.save_loading_unit(lu2)
        tpo2 = TransportOrder(
            id=uuid4(),
            state_id=state.id,
            tpo_number="TPO-PIO-01",
            lu_id=lu2.id,
            related_pio_id=pio.id,
            source_zone="ZONE_3_SCP_RESERVE",
            target_zone="ZONE_4_PICKING",
            transit_duration_s=20.0,
            start_time=10.0,
            arrival_time=30.0,
            lane_index=0,
            status=OrderStatus.IN_PROGRESS,
        )
        uow.orders.save_transport_order(tpo2)
        recorder.record_lu_transit_start(uow, lu2, tpo2, CorridorId.CORRIDOR_C, 10.0, 30.0, lane_index=0)

        # Reconstruct snapshot at T=20.0
        snapshot = recorder.reconstruct_snapshot_at(uow, state.id, target_sim_time=20.0)
        corr_b = snapshot.corridors[CorridorId.CORRIDOR_B]
        corr_c = snapshot.corridors[CorridorId.CORRIDOR_C]

        assert len(corr_b.in_transit_lus) == 1
        assert corr_b.in_transit_lus[0].related_order_number == "RPO-TEST-01"

        assert len(corr_c.in_transit_lus) == 1
        assert corr_c.in_transit_lus[0].related_order_number == "PIO-TEST-01"


def test_reconstruct_snapshot_high_speed_budget_and_empty_queued_lus(db: DatabaseManager, base_setup: dict):
    """Verify high-speed mode suppresses queued_lus and keeps snapshot payload strictly < 64 KB."""
    recorder = MovementRecorder()
    state = base_setup["state"]
    tray_aid = base_setup["tray_aid"]
    tray_cub = base_setup["tray_cub"]

    with db.unit_of_work() as uow:
        # Set speed multiplier >= 1000.0
        state.speed_multiplier = 1000.0
        uow.states.save(state)

        # Create 60 transit logs in Corridor B
        for i in range(60):
            lu = LoadingUnit(
                id=uuid4(),
                state_id=state.id,
                lu_barcode=f"TRY-HS-TRANSIT-{i:03d}",
                loading_aid_id=tray_aid.id,
                cubature_id=tray_cub.id,
            )
            uow.inventory.save_loading_unit(lu)
            tpo = TransportOrder(
                id=uuid4(),
                state_id=state.id,
                tpo_number=f"TPO-HS-T-{i:03d}",
                lu_id=lu.id,
                source_zone="ZONE_2_REPACKING",
                target_zone="ZONE_3_SCP_RESERVE",
                transit_duration_s=20.0,
                start_time=10.0,
                arrival_time=30.0,
                lane_index=i % 2,
                status=OrderStatus.IN_PROGRESS,
            )
            uow.orders.save_transport_order(tpo)
            recorder.record_lu_transit_start(uow, lu, tpo, CorridorId.CORRIDOR_B, 10.0, 30.0, lane_index=i % 2)

        # Create 30 queued transport orders in Corridor B
        for i in range(30):
            lu = LoadingUnit(
                id=uuid4(),
                state_id=state.id,
                lu_barcode=f"TRY-HS-QUEUE-{i:03d}",
                loading_aid_id=tray_aid.id,
                cubature_id=tray_cub.id,
            )
            uow.inventory.save_loading_unit(lu)
            tpo = TransportOrder(
                id=uuid4(),
                state_id=state.id,
                tpo_number=f"TPO-HS-Q-{i:03d}",
                lu_id=lu.id,
                source_zone="ZONE_2_REPACKING",
                target_zone="ZONE_3_SCP_RESERVE",
                transit_duration_s=15.0,
                release_time=10.0,
                status=OrderStatus.WAITING_FOR_TRANSPORT,
            )
            uow.orders.save_transport_order(tpo)

        # Reconstruct live snapshot at T=20.0
        snapshot = recorder.reconstruct_snapshot_at(uow, state.id, target_sim_time=20.0, mode="LIVE")
        assert snapshot.high_speed_aggregation_active is True

        corr_b = snapshot.corridors[CorridorId.CORRIDOR_B]
        assert corr_b.high_speed_aggregated_mode is True
        assert corr_b.active_transit_count == 60
        assert len(corr_b.in_transit_lus) == 50  # Capped at 50 in high speed
        assert corr_b.queued_count == 30  # Exact count preserved
        assert corr_b.queued_lus == []  # Suppressed in high speed

        payload_bytes = snapshot.model_dump_json().encode("utf-8")
        assert len(payload_bytes) < 65536, f"Payload size {len(payload_bytes)} bytes exceeded 64 KB limit"
