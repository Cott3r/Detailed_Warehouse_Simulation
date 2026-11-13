"""Comprehensive unit tests for domain models, relations, cascades, and SQLite PRAGMAs."""

from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlmodel import SQLModel, select

from warehouse_sim.src.database import DatabaseManager
from warehouse_sim.src.models import (
    CubatureOverflowError,
    InvalidPickingReserveTrayError,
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
    SimulationState,
    Station,
    StationType,
    StorageArea,
    StorageAreaType,
)


def test_sqlite_pragmas(tmp_path: Path):
    """Verifies SQLite PRAGMAs: WAL mode on disk, foreign_keys=ON, busy_timeout=5000."""
    db_file = tmp_path / "pragma_test.db"
    db_file_mgr = DatabaseManager(f"sqlite:///{db_file}")
    db_file_mgr.create_db_and_tables()

    with db_file_mgr.get_session() as session:
        fk = session.exec(text("PRAGMA foreign_keys")).one()[0]
        jm = session.exec(text("PRAGMA journal_mode")).one()[0]
        bt = session.exec(text("PRAGMA busy_timeout")).one()[0]
        sync = session.exec(text("PRAGMA synchronous")).one()[0]

        assert fk == 1, "foreign_keys should be ON (1)"
        assert jm.lower() == "wal", f"journal_mode should be WAL on file DB, got {jm}"
        assert bt == 5000, f"busy_timeout should be 5000, got {bt}"
        # synchronous NORMAL is 1 in SQLite
        assert sync == 1, f"synchronous should be NORMAL (1), got {sync}"

    # In-memory database
    db_mem_mgr = DatabaseManager("sqlite:///:memory:")
    db_mem_mgr.create_db_and_tables()

    with db_mem_mgr.get_session() as session:
        fk_mem = session.exec(text("PRAGMA foreign_keys")).one()[0]
        jm_mem = session.exec(text("PRAGMA journal_mode")).one()[0]
        bt_mem = session.exec(text("PRAGMA busy_timeout")).one()[0]

        assert fk_mem == 1
        assert jm_mem.lower() == "memory"
        assert bt_mem == 5000


def test_packaging_version_cases_per_pallet():
    """Asserts cases_per_pallet == layers_per_pallet * cases_per_layer and computes volume."""
    state_id = uuid4()
    item_id = uuid4()

    # Automatic calculation when cases_per_pallet is omitted / 0
    pkv = PackagingVersion(
        state_id=state_id,
        item_id=item_id,
        version_code="PKV-01",
        layers_per_pallet=4,
        cases_per_layer=6,
        case_length_m=0.4,
        case_width_m=0.3,
        case_height_m=0.2,
    )
    assert pkv.cases_per_pallet == 24
    assert pkv.cases_per_pallet == pkv.layers_per_pallet * pkv.cases_per_layer
    assert pkv.case_volume_m3 == 0.024

    # Explicit matching cases_per_pallet succeeds
    pkv_explicit = PackagingVersion(
        state_id=state_id,
        item_id=item_id,
        version_code="PKV-02",
        layers_per_pallet=5,
        cases_per_layer=10,
        cases_per_pallet=50,
        case_length_m=0.2,
        case_width_m=0.2,
        case_height_m=0.2,
    )
    assert pkv_explicit.cases_per_pallet == 50

    # Mismatched cases_per_pallet raises ValueError
    with pytest.raises(ValueError, match="cases_per_pallet .* must equal"):
        PackagingVersion(
            state_id=state_id,
            item_id=item_id,
            version_code="PKV-BAD",
            layers_per_pallet=4,
            cases_per_layer=6,
            cases_per_pallet=20,
            case_length_m=0.4,
            case_width_m=0.3,
            case_height_m=0.2,
        )


def test_storage_area_and_loading_unit_cubature():
    """Verifies loading unit volume calculations, cubature limits, and picking reserve tray rules."""
    state_id = uuid4()
    item_id_1 = uuid4()
    item_id_2 = uuid4()

    tray_aid = LoadingAid(
        state_id=state_id,
        code="TRAY-6040",
        aid_type=LoadingAidType.TRAY,
        tare_weight_kg=2.0,
        own_volume_m3=0.005,
    )
    pallet_aid = LoadingAid(
        state_id=state_id,
        code="PAL-EURO",
        aid_type=LoadingAidType.PALLET,
        tare_weight_kg=25.0,
        own_volume_m3=0.04,
    )

    cubature = LoadingUnitCubature(
        state_id=state_id,
        loading_aid_id=tray_aid.id,
        name="CUB-TRAY-STD",
        max_base_area_m2=0.24,
        max_height_m=0.32,
        max_total_volume_m3=0.040,
        max_load_volume_m3=0.035,
        max_weight_kg=35.0,
    )

    pkv1 = PackagingVersion(
        state_id=state_id,
        item_id=item_id_1,
        version_code="PKV-SKU1",
        layers_per_pallet=4,
        cases_per_layer=6,
        case_length_m=0.3,
        case_width_m=0.2,
        case_height_m=0.15,
    )
    pkv_map = {pkv1.id: pkv1}

    lu = LoadingUnit(
        state_id=state_id,
        lu_barcode="LU-000001",
        loading_aid_id=tray_aid.id,
        cubature_id=cubature.id,
    )
    line = LoadingUnitItem(
        state_id=state_id,
        lu_id=lu.id,
        item_id=item_id_1,
        pkv_id=pkv1.id,
        case_quantity=1,
    )
    lu.items.append(line)

    # 1. Volume calculation and cubature validation
    load_vol, total_vol = lu.calculate_volumes(tray_aid, pkv_map)
    assert load_vol == pkv1.case_volume_m3
    assert total_vol == round(tray_aid.own_volume_m3 + load_vol, 6)
    lu.validate_cubature(tray_aid, cubature, pkv_map)

    # 2. Picking reserve tray validation (TRAY, homogeneous, exactly 1 case)
    lu.validate_picking_reserve_tray(tray_aid)

    # Violate aid type: pallet instead of tray
    with pytest.raises(InvalidPickingReserveTrayError, match="must be TRAY"):
        lu.validate_picking_reserve_tray(pallet_aid)

    # Violate single-case rule: 2 cases in tray
    line.case_quantity = 2
    with pytest.raises(InvalidPickingReserveTrayError, match="must contain exactly 1 case"):
        lu.validate_picking_reserve_tray(tray_aid)

    # Violate homogeneity rule: items from multiple SKUs
    line.case_quantity = 1
    line2 = LoadingUnitItem(
        state_id=state_id,
        lu_id=lu.id,
        item_id=item_id_2,
        pkv_id=pkv1.id,
        case_quantity=1,
    )
    lu.items.append(line2)
    with pytest.raises(InvalidPickingReserveTrayError, match="must be homogeneous"):
        lu.validate_picking_reserve_tray(tray_aid)

    # Violate cubature overflow
    line.case_quantity = 10  # 10 * 0.009 = 0.09 m3 > max_load_volume_m3 (0.035)
    with pytest.raises(CubatureOverflowError, match="exceeds cubature"):
        lu.validate_cubature(tray_aid, cubature, pkv_map)


def test_foreign_key_cascades(tmp_path: Path):
    """Verifies that deleting a SimulationState cascades and deletes all partitioned child rows."""
    db_file = tmp_path / "cascade_test.db"
    db = DatabaseManager(f"sqlite:///{db_file}")
    db.create_db_and_tables()

    with db.unit_of_work() as uow:
        profile = SimulationProfile(
            profile_name="cascade_prof",
            config_yaml="{}",
            config_hash="abc12345",
        )
        uow.profiles.save(profile)

        state = SimulationState(
            profile_id=profile.id,
            state_name="state_to_delete",
        )
        uow.states.save(state)

        aid = LoadingAid(
            state_id=state.id,
            code="PAL-01",
            aid_type=LoadingAidType.PALLET,
            tare_weight_kg=25.0,
            own_volume_m3=0.04,
        )
        uow.inventory.save_loading_aid(aid)

        cub = LoadingUnitCubature(
            state_id=state.id,
            loading_aid_id=aid.id,
            name="CUB-01",
            max_base_area_m2=1.0,
            max_height_m=1.5,
            max_total_volume_m3=1.5,
            max_load_volume_m3=1.4,
            max_weight_kg=1000.0,
        )
        uow.inventory.save_cubature(cub)

        area = StorageArea(
            state_id=state.id,
            area_type=StorageAreaType.HIGH_BAY_RESERVE,
            name="HB-Area",
        )
        uow.inventory.save_storage_area(area)

        station = RepackingStation(
            state_id=state.id,
            station_code="REP-01",
            station_type=StationType.REPACKING,
            operator_type=OperatorType.ROBOT,
            processing_time_per_unit_s=15.0,
        )
        uow.stations.save(station)

        item = Item(
            state_id=state.id,
            item_number="SKU-TEST-01",
            name="Test SKU",
            weight_kg_per_case=10.0,
        )
        uow.inventory.save_item(item)

        pkv = PackagingVersion(
            state_id=state.id,
            item_id=item.id,
            version_code="PKV-STD",
            layers_per_pallet=4,
            cases_per_layer=6,
            case_length_m=0.4,
            case_width_m=0.3,
            case_height_m=0.2,
        )
        uow.inventory.save_packaging_version(pkv)

        lu = LoadingUnit(
            state_id=state.id,
            lu_barcode="LU-CASC-01",
            loading_aid_id=aid.id,
            cubature_id=cub.id,
        )
        uow.inventory.save_loading_unit(lu)

        lui = LoadingUnitItem(
            state_id=state.id,
            lu_id=lu.id,
            item_id=item.id,
            pkv_id=pkv.id,
            case_quantity=24,
        )
        uow.inventory.save_loading_unit_item(lui)

        pio = PickingOrder(
            state_id=state.id,
            pio_number="PIO-001",
            target_cubature_id=cub.id,
        )
        uow.orders.save_picking_order(pio)

        line = PickingOrderLine(
            state_id=state.id,
            pio_id=pio.id,
            item_id=item.id,
            pkv_id=pkv.id,
            cases_required=5,
        )
        uow.orders.save_picking_order_line(line)

        rpo = RepackingOrder(
            state_id=state.id,
            rpo_number="RPO-001",
            item_id=item.id,
            pkv_id=pkv.id,
            target_loading_aid_id=aid.id,
            target_cubature_id=cub.id,
            layers_to_repack=2,
        )
        uow.orders.save_repacking_order(rpo)

        stored_state_id = state.id
        stored_prof_id = profile.id

    # Verify rows exist before deletion
    with db.get_session() as session:
        assert session.exec(select(StorageArea).where(StorageArea.state_id == stored_state_id)).all()
        assert session.exec(select(RepackingStation).where(RepackingStation.state_id == stored_state_id)).all()
        assert session.exec(select(Item).where(Item.state_id == stored_state_id)).all()
        assert session.exec(select(LoadingUnit).where(LoadingUnit.state_id == stored_state_id)).all()
        assert session.exec(select(PickingOrder).where(PickingOrder.state_id == stored_state_id)).all()

    # Delete the SimulationState
    with db.unit_of_work() as uow:
        st = uow.states.get_by_id(stored_state_id)
        assert st is not None
        uow.states.delete(st)

    # Verify all state-scoped rows were cascade deleted
    with db.get_session() as session:
        assert len(session.exec(select(StorageArea).where(StorageArea.state_id == stored_state_id)).all()) == 0
        assert len(session.exec(select(RepackingStation).where(RepackingStation.state_id == stored_state_id)).all()) == 0
        assert len(session.exec(select(Item).where(Item.state_id == stored_state_id)).all()) == 0
        assert len(session.exec(select(PackagingVersion).where(PackagingVersion.state_id == stored_state_id)).all()) == 0
        assert len(session.exec(select(LoadingAid).where(LoadingAid.state_id == stored_state_id)).all()) == 0
        assert len(session.exec(select(LoadingUnitCubature).where(LoadingUnitCubature.state_id == stored_state_id)).all()) == 0
        assert len(session.exec(select(LoadingUnit).where(LoadingUnit.state_id == stored_state_id)).all()) == 0
        assert len(session.exec(select(LoadingUnitItem).where(LoadingUnitItem.state_id == stored_state_id)).all()) == 0
        assert len(session.exec(select(PickingOrder).where(PickingOrder.state_id == stored_state_id)).all()) == 0
        assert len(session.exec(select(PickingOrderLine).where(PickingOrderLine.state_id == stored_state_id)).all()) == 0
        assert len(session.exec(select(RepackingOrder).where(RepackingOrder.state_id == stored_state_id)).all()) == 0

        # Profile remains intact
        prof = session.get(SimulationProfile, stored_prof_id)
        assert prof is not None


def test_multi_state_isolation():
    """Verifies that entities in state_a are strictly isolated from state_b queries."""
    db = DatabaseManager("sqlite:///:memory:")
    db.create_db_and_tables()

    with db.unit_of_work() as uow:
        prof = uow.profiles.save(
            SimulationProfile(profile_name="iso_prof", config_yaml="{}", config_hash="hash")
        )
        state_a = uow.states.save(SimulationState(profile_id=prof.id, state_name="state_A"))
        state_b = uow.states.save(SimulationState(profile_id=prof.id, state_name="state_B"))

        # Seed state_a
        uow.inventory.save_item(
            Item(state_id=state_a.id, item_number="SKU-A1", name="Item A1", weight_kg_per_case=5.0)
        )
        uow.inventory.save_item(
            Item(state_id=state_a.id, item_number="SKU-A2", name="Item A2", weight_kg_per_case=6.0)
        )
        uow.stations.save(
            RepackingStation(
                state_id=state_a.id,
                station_code="REP-A1",
                station_type=StationType.REPACKING,
                operator_type=OperatorType.ROBOT,
                processing_time_per_unit_s=10.0,
            )
        )

        # Seed state_b
        uow.inventory.save_item(
            Item(state_id=state_b.id, item_number="SKU-B1", name="Item B1", weight_kg_per_case=7.0)
        )

    with db.unit_of_work() as uow:
        items_a = uow.inventory.get_items(state_a.id)
        items_b = uow.inventory.get_items(state_b.id)

        assert {item.item_number for item in items_a} == {"SKU-A1", "SKU-A2"}
        assert {item.item_number for item in items_b} == {"SKU-B1"}

        stations_a = uow.stations.get_stations(state_a.id)
        stations_b = uow.stations.get_stations(state_b.id)

        assert len(stations_a) == 1
        assert stations_a[0].station_code == "REP-A1"
        assert len(stations_b) == 0


def test_repacking_station_table_name():
    """Verifies that RepackingStation maps to table 'repacking_station' and Station alias works."""
    assert RepackingStation.__tablename__ == "repacking_station"
    assert Station is RepackingStation
    assert "repacking_station" in SQLModel.metadata.tables
    assert "station" not in SQLModel.metadata.tables
