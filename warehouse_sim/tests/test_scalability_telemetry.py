"""Scalability & budget tests for MovementRecorder on 10,000-SKU states."""

from __future__ import annotations

import time
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlmodel import select

from warehouse_sim.src.database import DatabaseManager
from warehouse_sim.src.models import (
    CorridorId,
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
    RepackingStation,
    SimulationProfile,
    SimulationRunStatus,
    SimulationState,
    StationType,
    StorageArea,
    StorageAreaType,
    TelemetrySample,
    TransportOrder,
)
from warehouse_sim.src.simulation.recorder import (
    TELEMETRY_SAMPLE_TOP_N,
    WS_FRAME_BUDGET_BYTES,
    WS_ITEM_MAP_TOP_N,
    WS_SAMPLE_LU_LIMIT,
    MovementRecorder,
)


def _seed_10k_state(db_path: Path) -> dict[str, object]:
    """Fast bulk fixture seeding 10,000 SKUs, 29,510 HB pallets, and 2,500 SCP reserve trays."""
    db = DatabaseManager(f"sqlite:///{db_path}")
    db.create_db_and_tables()

    profile_id = uuid4()
    state_id = uuid4()
    pallet_aid_id = uuid4()
    tray_aid_id = uuid4()
    pal_cub_id = uuid4()
    tray_cub_id = uuid4()

    config_yaml = """
storage:
  picking_reserve_max_trays: 5000
  target_hours_of_supply: 2.0
stations:
  repacking_robot:
    count: 2
    operator_type: ROBOT
    time_per_layer_s: 15.0
  repacking_worker:
    count: 1
    operator_type: WORKER
    time_per_layer_s: 20.0
  picking_robot:
    count: 2
    operator_type: ROBOT
    time_per_case_s: 5.0
transport:
  corridor_b_paths: 3
  corridor_c_paths: 2
"""

    with db.unit_of_work() as uow:
        profile = SimulationProfile(
            id=profile_id,
            profile_name="warehouse_10k_telemetry_test",
            config_yaml=config_yaml,
            config_hash="hash_10k_telemetry",
        )
        uow.profiles.save(profile)

        state = SimulationState(
            id=state_id,
            profile_id=profile_id,
            state_name="state_10k",
            sim_time=100.0,
            speed_multiplier=1.0,
            status=SimulationRunStatus.PAUSED,
            hours_of_supply=2.5,
        )
        uow.states.save(state)

        uow.inventory.save_storage_area(
            StorageArea(
                id=uuid4(),
                state_id=state_id,
                area_type=StorageAreaType.HIGH_BAY_RESERVE,
                name="High Bay Reserve",
                current_units_count=29510,
            )
        )
        uow.inventory.save_storage_area(
            StorageArea(
                id=uuid4(),
                state_id=state_id,
                area_type=StorageAreaType.PICKING_RESERVE,
                name="Picking Reserve",
                max_capacity_units=5000,
                current_units_count=2500,
            )
        )
        uow.inventory.save_storage_area(
            StorageArea(
                id=uuid4(),
                state_id=state_id,
                area_type=StorageAreaType.SHIPPING_BUFFER,
                name="Shipping Buffer",
                current_units_count=0,
            )
        )

        uow.inventory.save_loading_aid(
            LoadingAid(
                id=pallet_aid_id,
                state_id=state_id,
                code="PALLET_EURO",
                aid_type=LoadingAidType.PALLET,
                tare_weight_kg=25.0,
                own_volume_m3=0.04,
            )
        )
        uow.inventory.save_loading_aid(
            LoadingAid(
                id=tray_aid_id,
                state_id=state_id,
                code="TRAY_STANDARD",
                aid_type=LoadingAidType.TRAY,
                tare_weight_kg=2.0,
                own_volume_m3=0.005,
            )
        )
        uow.inventory.save_cubature(
            LoadingUnitCubature(
                id=pal_cub_id,
                state_id=state_id,
                loading_aid_id=pallet_aid_id,
                name="STANDARD_PALLET",
                max_base_area_m2=0.96,
                max_height_m=1.8,
                max_total_volume_m3=1.728,
                max_load_volume_m3=1.5,
                max_weight_kg=800.0,
            )
        )
        uow.inventory.save_cubature(
            LoadingUnitCubature(
                id=tray_cub_id,
                state_id=state_id,
                loading_aid_id=tray_aid_id,
                name="STANDARD_TRAY",
                max_base_area_m2=0.24,
                max_height_m=0.35,
                max_total_volume_m3=0.084,
                max_load_volume_m3=0.05,
                max_weight_kg=35.0,
            )
        )

        for idx in range(2):
            uow.stations.save(
                RepackingStation(
                    id=uuid4(),
                    state_id=state_id,
                    station_code=f"RS-ROBOT-{idx + 1:02d}",
                    station_type=StationType.REPACKING,
                    operator_type=OperatorType.ROBOT,
                    processing_time_per_unit_s=15.0,
                    is_busy=False,
                )
            )
            uow.stations.save(
                RepackingStation(
                    id=uuid4(),
                    state_id=state_id,
                    station_code=f"PS-ROBOT-{idx + 1:02d}",
                    station_type=StationType.PICKING,
                    operator_type=OperatorType.ROBOT,
                    processing_time_per_unit_s=5.0,
                    is_busy=False,
                )
            )
        uow.stations.save(
            RepackingStation(
                id=uuid4(),
                state_id=state_id,
                station_code="RS-WORKER-01",
                station_type=StationType.REPACKING,
                operator_type=OperatorType.WORKER,
                processing_time_per_unit_s=20.0,
                is_busy=False,
            )
        )

        item_rows: list[dict] = []
        pkv_rows: list[dict] = []
        lu_rows: list[dict] = []
        lui_rows: list[dict] = []
        ml_rows: list[dict] = []

        item_ids: list[UUID] = []
        pkv_ids: list[UUID] = []
        item_numbers: list[str] = []

        # 10,000 SKUs: SKU-00001 .. SKU-10000
        for i in range(10000):
            it_id = uuid4()
            pkv_id = uuid4()
            it_num = f"SKU-{i + 1:05d}"
            item_ids.append(it_id)
            pkv_ids.append(pkv_id)
            item_numbers.append(it_num)
            item_rows.append(
                {
                    "id": it_id,
                    "state_id": state_id,
                    "item_number": it_num,
                    "name": f"Item {it_num}",
                    "description": None,
                    "weight_kg_per_case": 5.0,
                    "abc_class": "A" if i < 2000 else ("B" if i < 6000 else "C"),
                    "default_pkv_id": pkv_id,
                }
            )
            pkv_rows.append(
                {
                    "id": pkv_id,
                    "state_id": state_id,
                    "item_id": it_id,
                    "version_code": "V1",
                    "layers_per_pallet": 5,
                    "cases_per_layer": 10,
                    "cases_per_pallet": 50,
                    "case_length_m": 0.4,
                    "case_width_m": 0.3,
                    "case_height_m": 0.2,
                    "case_volume_m3": 0.024,
                    "robot_depalletizable": True,
                    "robot_palletizable": True,
                }
            )

        # 29,510 High Bay pallets:
        # Top 50 SKUs get 6 pallets (300); next 9,310 SKUs get 3 (27,930); last 640 get 2 (1,280)
        hb_pallet_seq = 0
        tracked_sku9999_hb_lus: list[tuple[UUID, str]] = []
        for i in range(10000):
            if i < 50:
                cnt = 6
            elif i < 9360:
                cnt = 3
            else:
                cnt = 2

            it_id = item_ids[i]
            pkv_id = pkv_ids[i]
            it_num = item_numbers[i]
            for _ in range(cnt):
                hb_pallet_seq += 1
                lu_id = uuid4()
                barcode = f"PAL-{hb_pallet_seq:06d}"
                if it_num == "SKU-09999":
                    tracked_sku9999_hb_lus.append((lu_id, barcode))
                lu_rows.append(
                    {
                        "id": lu_id,
                        "state_id": state_id,
                        "lu_barcode": barcode,
                        "loading_aid_id": pallet_aid_id,
                        "cubature_id": pal_cub_id,
                        "current_area_type": StorageAreaType.HIGH_BAY_RESERVE,
                        "current_station_id": None,
                        "in_transit_tpo_id": None,
                        "is_homogeneous": True,
                        "is_robot_compatible": True,
                        "current_load_volume_m3": 1.2,
                        "current_total_volume_m3": 1.24,
                        "allocated_to_order_id": None,
                    }
                )
                lui_rows.append(
                    {
                        "id": uuid4(),
                        "state_id": state_id,
                        "lu_id": lu_id,
                        "item_id": it_id,
                        "pkv_id": pkv_id,
                        "case_quantity": 50,
                        "layer_quantity": 5.0,
                    }
                )
                ml_rows.append(
                    {
                        "id": uuid4(),
                        "profile_id": profile_id,
                        "state_id": state_id,
                        "lu_id": lu_id,
                        "lu_barcode": barcode,
                        "loading_aid_type": LoadingAidType.PALLET,
                        "item_id": it_id,
                        "item_number": it_num,
                        "pkv_code": "V1",
                        "quantity_cases": 50,
                        "quantity_layers": 5.0,
                        "is_full_pallet": True,
                        "is_homogeneous": True,
                        "is_robot_compatible": True,
                        "state_type": LUStateType.IN_STORAGE,
                        "location_or_source": StorageAreaType.HIGH_BAY_RESERVE.value,
                        "target_location": None,
                        "corridor_id": None,
                        "enter_sim_time": 0.0,
                        "exit_sim_time": None,
                        "order_id": None,
                        "order_number": None,
                        "lane_index": None,
                    }
                )

        # 2,500 SCP Reserve trays across 1,400 distinct SKUs (including SKU-09999 with 1 tray)
        scp_allocation: list[tuple[int, int]] = []
        for i in range(50):
            scp_allocation.append((i, 3))
        for i in range(50, 1050):
            scp_allocation.append((i, 2))
        for i in range(1050, 1399):
            scp_allocation.append((i, 1))
        scp_allocation.append((9998, 1))  # SKU-09999

        tray_seq = 0
        tracked_sku9999_scp_lu: tuple[UUID, str] | None = None
        for idx, tray_cnt in scp_allocation:
            it_id = item_ids[idx]
            pkv_id = pkv_ids[idx]
            it_num = item_numbers[idx]
            for _ in range(tray_cnt):
                tray_seq += 1
                lu_id = uuid4()
                barcode = f"TRAY-{tray_seq:06d}"
                if it_num == "SKU-09999":
                    tracked_sku9999_scp_lu = (lu_id, barcode)
                lu_rows.append(
                    {
                        "id": lu_id,
                        "state_id": state_id,
                        "lu_barcode": barcode,
                        "loading_aid_id": tray_aid_id,
                        "cubature_id": tray_cub_id,
                        "current_area_type": StorageAreaType.PICKING_RESERVE,
                        "current_station_id": None,
                        "in_transit_tpo_id": None,
                        "is_homogeneous": True,
                        "is_robot_compatible": True,
                        "current_load_volume_m3": 0.024,
                        "current_total_volume_m3": 0.029,
                        "allocated_to_order_id": None,
                    }
                )
                lui_rows.append(
                    {
                        "id": uuid4(),
                        "state_id": state_id,
                        "lu_id": lu_id,
                        "item_id": it_id,
                        "pkv_id": pkv_id,
                        "case_quantity": 1,
                        "layer_quantity": 0.1,
                    }
                )
                ml_rows.append(
                    {
                        "id": uuid4(),
                        "profile_id": profile_id,
                        "state_id": state_id,
                        "lu_id": lu_id,
                        "lu_barcode": barcode,
                        "loading_aid_type": LoadingAidType.TRAY,
                        "item_id": it_id,
                        "item_number": it_num,
                        "pkv_code": "V1",
                        "quantity_cases": 1,
                        "quantity_layers": 0.1,
                        "is_full_pallet": False,
                        "is_homogeneous": True,
                        "is_robot_compatible": True,
                        "state_type": LUStateType.IN_STORAGE,
                        "location_or_source": StorageAreaType.PICKING_RESERVE.value,
                        "target_location": None,
                        "corridor_id": None,
                        "enter_sim_time": 0.0,
                        "exit_sim_time": None,
                        "order_id": None,
                        "order_number": None,
                        "lane_index": None,
                    }
                )

        uow.session.bulk_insert_mappings(Item, item_rows)
        uow.session.bulk_insert_mappings(PackagingVersion, pkv_rows)
        uow.session.bulk_insert_mappings(LoadingUnit, lu_rows)
        uow.session.bulk_insert_mappings(LoadingUnitItem, lui_rows)
        uow.session.bulk_insert_mappings(MovementLog, ml_rows)

    return {
        "db": db,
        "profile_id": profile_id,
        "state_id": state_id,
        "tray_aid_id": tray_aid_id,
        "tray_cub_id": tray_cub_id,
        "sku9999_id": item_ids[9998],
        "sku9999_pkv_id": pkv_ids[9998],
        "sku9999_hb_lus": tracked_sku9999_hb_lus,
        "sku9999_scp_lu": tracked_sku9999_scp_lu,
    }


def test_10k_record_telemetry_sample_speed_and_compactness(tmp_path: Path) -> None:
    """Verifies record_telemetry_sample on 10k SKUs runs in <1.0s with Top-50 compact JSON."""
    seeded = _seed_10k_state(tmp_path / "telemetry_10k_sample.db")
    db: DatabaseManager = seeded["db"]  # type: ignore[assignment]
    state_id: UUID = seeded["state_id"]  # type: ignore[assignment]
    recorder = MovementRecorder()

    with db.unit_of_work() as uow:
        state = uow.states.get_by_id(state_id)
        assert state is not None

        t0 = time.perf_counter()
        sample = recorder.record_telemetry_sample(uow, state, sim_time=0.0)
        elapsed = time.perf_counter() - t0

        assert elapsed < 1.0, f"record_telemetry_sample took {elapsed:.3f}s (expected < 1.0s)"
        assert sample.high_bay_pallets_total == 29510
        assert sample.scp_reserve_cases_total == 2500
        assert len(sample.high_bay_pallets_by_item) <= TELEMETRY_SAMPLE_TOP_N
        assert len(sample.scp_reserve_cases_by_item) <= TELEMETRY_SAMPLE_TOP_N
        assert "SKU-09999" not in sample.high_bay_pallets_by_item
        assert "SKU-09999" not in sample.scp_reserve_cases_by_item
        assert len(sample.high_bay_pallets_by_item_json.encode("utf-8")) < 4096
        assert len(sample.scp_reserve_cases_by_item_json.encode("utf-8")) < 4096


def test_10k_reconstruct_snapshot_speed_and_ws_budget(tmp_path: Path) -> None:
    """Verifies LIVE and REPLAY snapshot reconstruction on 10k SKUs completes in <1.5s and <64 KB."""
    seeded = _seed_10k_state(tmp_path / "telemetry_10k_snap.db")
    db: DatabaseManager = seeded["db"]  # type: ignore[assignment]
    state_id: UUID = seeded["state_id"]  # type: ignore[assignment]
    recorder = MovementRecorder()

    with db.unit_of_work() as uow:
        state = uow.states.get_by_id(state_id)
        assert state is not None
        recorder.record_telemetry_sample(uow, state, sim_time=0.0)

        for mode in ("LIVE", "REPLAY"):
            t0 = time.perf_counter()
            snap = recorder.reconstruct_snapshot_at(
                uow, state_id, target_sim_time=0.0, mode=mode
            )
            elapsed = time.perf_counter() - t0
            assert elapsed < 1.5, f"{mode} snapshot took {elapsed:.3f}s (expected < 1.5s)"

            payload_bytes = len(snap.model_dump_json().encode("utf-8"))
            assert payload_bytes < WS_FRAME_BUDGET_BYTES, (
                f"{mode} payload {payload_bytes} bytes exceeded {WS_FRAME_BUDGET_BYTES}"
            )

            assert snap.high_bay_zone.total_pallets == 29510
            assert snap.high_bay_zone.active_sku_count == 10000
            assert snap.high_bay_zone.is_truncated is True
            assert len(snap.high_bay_zone.sku_breakdown) <= WS_ITEM_MAP_TOP_N
            assert len(snap.high_bay_zone.sample_lus) <= WS_SAMPLE_LU_LIMIT

            assert snap.scp_reserve_zone.current_trays == 2500
            assert snap.scp_reserve_zone.stocked_sku_count == 1400
            assert snap.scp_reserve_zone.stocked_sku_count > 100
            assert snap.scp_reserve_zone.is_truncated is True
            assert len(snap.scp_reserve_zone.sku_tray_counts) <= WS_ITEM_MAP_TOP_N
            assert len(snap.scp_reserve_zone.sample_trays) <= WS_SAMPLE_LU_LIMIT

            assert snap.extended_statistics.high_bay_pallets_total == 29510
            assert snap.extended_statistics.scp_reserve_cases_total == 2500
            assert len(snap.extended_statistics.high_bay_pallets_by_item) <= WS_ITEM_MAP_TOP_N
            assert len(snap.extended_statistics.scp_reserve_cases_by_item) <= WS_ITEM_MAP_TOP_N


def test_10k_ws_frame_budget_with_heavy_corridor_traffic(tmp_path: Path) -> None:
    """Verifies _enforce_ws_budget keeps heavily loaded 10k-SKU snapshots strictly <64 KB."""
    seeded = _seed_10k_state(tmp_path / "telemetry_10k_budget.db")
    db: DatabaseManager = seeded["db"]  # type: ignore[assignment]
    profile_id: UUID = seeded["profile_id"]  # type: ignore[assignment]
    state_id: UUID = seeded["state_id"]  # type: ignore[assignment]
    tray_aid_id: UUID = seeded["tray_aid_id"]  # type: ignore[assignment]
    tray_cub_id: UUID = seeded["tray_cub_id"]  # type: ignore[assignment]
    sku9999_id: UUID = seeded["sku9999_id"]  # type: ignore[assignment]
    sku9999_pkv_id: UUID = seeded["sku9999_pkv_id"]  # type: ignore[assignment]
    recorder = MovementRecorder()

    with db.unit_of_work() as uow:
        state = uow.states.get_by_id(state_id)
        assert state is not None

        extra_lus: list[dict] = []
        extra_luis: list[dict] = []
        extra_tpos: list[dict] = []
        extra_mls: list[dict] = []
        corridor_routes = [
            (CorridorId.CORRIDOR_A_FORWARD, "HIGH_BAY_RESERVE", "RS-ROBOT-01", LoadingAidType.PALLET),
            (CorridorId.CORRIDOR_A_RETURN, "RS-ROBOT-01", "HIGH_BAY_RESERVE", LoadingAidType.PALLET),
            (CorridorId.CORRIDOR_B, "RS-ROBOT-01", "PICKING_RESERVE", LoadingAidType.TRAY),
            (CorridorId.CORRIDOR_C, "PICKING_RESERVE", "PS-ROBOT-01", LoadingAidType.TRAY),
            (CorridorId.CORRIDOR_D, "PS-ROBOT-01", "SHIPPING_BUFFER", LoadingAidType.PALLET),
        ]

        seq = 0
        for cid, src_z, tgt_z, aid_type in corridor_routes:
            for idx in range(40):
                seq += 1
                lu_id = uuid4()
                tpo_id = uuid4()
                barcode = f"TRAF-LU-{seq:04d}"
                extra_lus.append(
                    {
                        "id": lu_id,
                        "state_id": state_id,
                        "lu_barcode": barcode,
                        "loading_aid_id": tray_aid_id,
                        "cubature_id": tray_cub_id,
                        "current_area_type": None,
                        "current_station_id": None,
                        "in_transit_tpo_id": tpo_id,
                        "is_homogeneous": True,
                        "is_robot_compatible": True,
                        "current_load_volume_m3": 0.02,
                        "current_total_volume_m3": 0.025,
                        "allocated_to_order_id": None,
                    }
                )
                extra_luis.append(
                    {
                        "id": uuid4(),
                        "state_id": state_id,
                        "lu_id": lu_id,
                        "item_id": sku9999_id,
                        "pkv_id": sku9999_pkv_id,
                        "case_quantity": 5,
                        "layer_quantity": 0.5,
                    }
                )
                is_transit = idx < 25
                extra_tpos.append(
                    {
                        "id": tpo_id,
                        "state_id": state_id,
                        "tpo_number": f"TPO-TRAF-{seq:04d}",
                        "lu_id": lu_id,
                        "related_rpo_id": None,
                        "related_pio_id": None,
                        "source_zone": src_z,
                        "target_zone": tgt_z,
                        "priority": 50,
                        "transit_duration_s": 20.0,
                        "status": OrderStatus.IN_PROGRESS if is_transit else OrderStatus.WAITING_FOR_TRANSPORT,
                        "release_time": 40.0,
                        "start_time": 45.0 if is_transit else None,
                        "arrival_time": 65.0 if is_transit else None,
                        "lane_index": idx % 2 if is_transit else None,
                    }
                )
                if is_transit:
                    extra_mls.append(
                        {
                            "id": uuid4(),
                            "profile_id": profile_id,
                            "state_id": state_id,
                            "lu_id": lu_id,
                            "lu_barcode": barcode,
                            "loading_aid_type": aid_type,
                            "item_id": sku9999_id,
                            "item_number": "SKU-09999",
                            "pkv_code": "V1",
                            "quantity_cases": 5,
                            "quantity_layers": 0.5,
                            "is_full_pallet": False,
                            "is_homogeneous": True,
                            "is_robot_compatible": True,
                            "state_type": LUStateType.IN_TRANSIT,
                            "location_or_source": src_z,
                            "target_location": tgt_z,
                            "corridor_id": cid,
                            "enter_sim_time": 45.0,
                            "exit_sim_time": 65.0,
                            "order_id": tpo_id,
                            "order_number": f"TPO-TRAF-{seq:04d}",
                            "lane_index": idx % 2,
                        }
                    )

        uow.session.bulk_insert_mappings(LoadingUnit, extra_lus)
        uow.session.bulk_insert_mappings(LoadingUnitItem, extra_luis)
        uow.session.bulk_insert_mappings(TransportOrder, extra_tpos)
        uow.session.bulk_insert_mappings(MovementLog, extra_mls)

        snap = recorder.reconstruct_snapshot_at(uow, state_id, target_sim_time=50.0, mode="LIVE")
        payload_bytes = len(snap.model_dump_json().encode("utf-8"))
        assert payload_bytes < WS_FRAME_BUDGET_BYTES, (
            f"Heavy-traffic 10k snapshot was {payload_bytes} bytes (>= {WS_FRAME_BUDGET_BYTES})"
        )
        assert snap.corridors[CorridorId.CORRIDOR_B].active_transit_count == 25
        assert snap.corridors[CorridorId.CORRIDOR_B].queued_count == 15


def test_10k_timeline_default_and_explicit_non_top50_sku_history(tmp_path: Path) -> None:
    """Verifies default empty per-item timeline maps and exact MovementLog reconstruction for SKU-09999."""
    seeded = _seed_10k_state(tmp_path / "telemetry_10k_timeline.db")
    db: DatabaseManager = seeded["db"]  # type: ignore[assignment]
    profile_id: UUID = seeded["profile_id"]  # type: ignore[assignment]
    state_id: UUID = seeded["state_id"]  # type: ignore[assignment]
    tray_aid_id: UUID = seeded["tray_aid_id"]  # type: ignore[assignment]
    tray_cub_id: UUID = seeded["tray_cub_id"]  # type: ignore[assignment]
    sku9999_id: UUID = seeded["sku9999_id"]  # type: ignore[assignment]
    sku9999_pkv_id: UUID = seeded["sku9999_pkv_id"]  # type: ignore[assignment]
    hb_lus: list[tuple[UUID, str]] = seeded["sku9999_hb_lus"]  # type: ignore[assignment]
    scp_lu: tuple[UUID, str] = seeded["sku9999_scp_lu"]  # type: ignore[assignment]
    recorder = MovementRecorder()

    with db.unit_of_work() as uow:
        state = uow.states.get_by_id(state_id)
        assert state is not None

        # Sample at t=0.0: SKU-09999 has 2 HB pallets and 1 SCP tray (1 case)
        recorder.record_telemetry_sample(uow, state, sim_time=0.0)

        # At t=10.0: 1 HB pallet of SKU-09999 leaves High Bay into transit [10.0, 20.0)
        leaving_hb_id, leaving_hb_barcode = hb_lus[0]
        leaving_ml = uow.session.exec(
            select(MovementLog).where(
                MovementLog.state_id == state_id,
                MovementLog.lu_id == leaving_hb_id,
            )
        ).one()
        leaving_ml.exit_sim_time = 10.0
        uow.session.add(leaving_ml)
        uow.replay.add_movement_log(
            MovementLog(
                id=uuid4(),
                profile_id=profile_id,
                state_id=state_id,
                lu_id=leaving_hb_id,
                lu_barcode=leaving_hb_barcode,
                loading_aid_type=LoadingAidType.PALLET,
                item_id=sku9999_id,
                item_number="SKU-09999",
                pkv_code="V1",
                quantity_cases=50,
                quantity_layers=5.0,
                is_full_pallet=True,
                is_homogeneous=True,
                is_robot_compatible=True,
                state_type=LUStateType.IN_TRANSIT,
                location_or_source=StorageAreaType.HIGH_BAY_RESERVE.value,
                target_location="RS-ROBOT-01",
                corridor_id=CorridorId.CORRIDOR_A_FORWARD,
                enter_sim_time=10.0,
                exit_sim_time=20.0,
            )
        )
        recorder.record_telemetry_sample(uow, state, sim_time=10.0)

        # At t=20.0: 2 additional trays (1 case each) of SKU-09999 enter PICKING_RESERVE -> 3 cases
        for idx in range(2):
            new_tray_id = uuid4()
            new_barcode = f"TRAY-9999-NEW-{idx}"
            uow.inventory.save_loading_unit(
                LoadingUnit(
                    id=new_tray_id,
                    state_id=state_id,
                    lu_barcode=new_barcode,
                    loading_aid_id=tray_aid_id,
                    cubature_id=tray_cub_id,
                    current_area_type=StorageAreaType.PICKING_RESERVE,
                )
            )
            uow.inventory.save_loading_unit_item(
                LoadingUnitItem(
                    id=uuid4(),
                    state_id=state_id,
                    lu_id=new_tray_id,
                    item_id=sku9999_id,
                    pkv_id=sku9999_pkv_id,
                    case_quantity=1,
                    layer_quantity=0.1,
                )
            )
            uow.replay.add_movement_log(
                MovementLog(
                    id=uuid4(),
                    profile_id=profile_id,
                    state_id=state_id,
                    lu_id=new_tray_id,
                    lu_barcode=new_barcode,
                    loading_aid_type=LoadingAidType.TRAY,
                    item_id=sku9999_id,
                    item_number="SKU-09999",
                    pkv_code="V1",
                    quantity_cases=1,
                    quantity_layers=0.1,
                    is_full_pallet=False,
                    is_homogeneous=True,
                    is_robot_compatible=True,
                    state_type=LUStateType.IN_STORAGE,
                    location_or_source=StorageAreaType.PICKING_RESERVE.value,
                    enter_sim_time=20.0,
                    exit_sim_time=None,
                )
            )
        recorder.record_telemetry_sample(uow, state, sim_time=20.0)

        # At t=25.0: original SCP tray of SKU-09999 leaves reserve -> 2 cases at t=30.0
        orig_scp_id, _ = scp_lu
        orig_scp_ml = uow.session.exec(
            select(MovementLog).where(
                MovementLog.state_id == state_id,
                MovementLog.lu_id == orig_scp_id,
            )
        ).one()
        orig_scp_ml.exit_sim_time = 25.0
        uow.session.add(orig_scp_ml)
        recorder.record_telemetry_sample(uow, state, sim_time=30.0)

        # 1. Default get_timeline_response omits per-item maps on 10k catalog
        default_tl = recorder.get_timeline_response(uow, state_id)
        assert len(default_tl.series) == 4
        for pt in default_tl.series:
            assert pt.high_bay_pallets_by_item == {}
            assert pt.scp_reserve_cases_by_item == {}

        # 2. include_per_item=True caps per-item maps at Top-20
        top20_tl = recorder.get_timeline_response(uow, state_id, include_per_item=True)
        assert len(top20_tl.series) == 4
        for pt in top20_tl.series:
            assert 0 < len(pt.high_bay_pallets_by_item) <= WS_ITEM_MAP_TOP_N
            assert 0 < len(pt.scp_reserve_cases_by_item) <= WS_ITEM_MAP_TOP_N
            assert "SKU-09999" not in pt.high_bay_pallets_by_item

        # 3. Explicit skus=["SKU-09999"] reconstructs exact historical counts from MovementLog
        sku_tl = recorder.get_timeline_response(uow, state_id, skus=["SKU-09999"])
        assert len(sku_tl.series) == 4
        assert [pt.sim_time for pt in sku_tl.series] == [0.0, 10.0, 20.0, 30.0]
        assert [pt.high_bay_pallets_by_item["SKU-09999"] for pt in sku_tl.series] == [2, 1, 1, 1]
        assert [pt.scp_reserve_cases_by_item["SKU-09999"] for pt in sku_tl.series] == [1, 1, 3, 2]


def test_10k_prune_after_rewind(tmp_path: Path) -> None:
    """Verifies Core DML prune_after_rewind drops post-T rows and reopens spanning MovementLogs."""
    seeded = _seed_10k_state(tmp_path / "telemetry_10k_rewind.db")
    db: DatabaseManager = seeded["db"]  # type: ignore[assignment]
    profile_id: UUID = seeded["profile_id"]  # type: ignore[assignment]
    state_id: UUID = seeded["state_id"]  # type: ignore[assignment]
    sku9999_id: UUID = seeded["sku9999_id"]  # type: ignore[assignment]
    hb_lus: list[tuple[UUID, str]] = seeded["sku9999_hb_lus"]  # type: ignore[assignment]
    recorder = MovementRecorder()

    with db.unit_of_work() as uow:
        state = uow.states.get_by_id(state_id)
        assert state is not None

        for t in (0.0, 10.0, 20.0, 30.0):
            recorder.record_telemetry_sample(uow, state, sim_time=t)

        # Spanning log across T=15.0 (enter=10.0, exit=25.0) and post-T log (enter=25.0)
        lu_id, lu_barcode = hb_lus[0]
        spanning_ml = MovementLog(
            id=uuid4(),
            profile_id=profile_id,
            state_id=state_id,
            lu_id=lu_id,
            lu_barcode=lu_barcode,
            loading_aid_type=LoadingAidType.PALLET,
            item_id=sku9999_id,
            item_number="SKU-09999",
            pkv_code="V1",
            quantity_cases=50,
            quantity_layers=5.0,
            is_full_pallet=True,
            is_homogeneous=True,
            is_robot_compatible=True,
            state_type=LUStateType.IN_TRANSIT,
            location_or_source=StorageAreaType.HIGH_BAY_RESERVE.value,
            target_location="RS-ROBOT-01",
            corridor_id=CorridorId.CORRIDOR_A_FORWARD,
            enter_sim_time=10.0,
            exit_sim_time=25.0,
        )
        post_ml = MovementLog(
            id=uuid4(),
            profile_id=profile_id,
            state_id=state_id,
            lu_id=lu_id,
            lu_barcode=lu_barcode,
            loading_aid_type=LoadingAidType.PALLET,
            item_id=sku9999_id,
            item_number="SKU-09999",
            pkv_code="V1",
            quantity_cases=50,
            quantity_layers=5.0,
            is_full_pallet=True,
            is_homogeneous=True,
            is_robot_compatible=True,
            state_type=LUStateType.AT_STATION,
            location_or_source="RS-ROBOT-01",
            enter_sim_time=25.0,
            exit_sim_time=None,
        )
        uow.replay.add_movement_log(spanning_ml)
        uow.replay.add_movement_log(post_ml)
        uow.session.flush()

        t0 = time.perf_counter()
        recorder.prune_after_rewind(uow, state_id, target_sim_time=15.0)
        elapsed = time.perf_counter() - t0
        assert elapsed < 1.0, f"prune_after_rewind took {elapsed:.3f}s"

        assert uow.session.get(MovementLog, post_ml.id) is None
        reopened = uow.session.get(MovementLog, spanning_ml.id)
        assert reopened is not None
        assert reopened.exit_sim_time is None

        remaining_times = [s.sim_time for s in uow.replay.get_telemetry_samples(state_id)]
        assert remaining_times == [0.0, 10.0]
