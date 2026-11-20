"""Repository tests for checkpoint lineage, payload UUID remapping, history cloning, and non-destructive branching."""

from __future__ import annotations

import json
import uuid

import pytest

from warehouse_sim.src.config_schema import load_warehouse_config
from warehouse_sim.src.database import DatabaseManager
from warehouse_sim.src.models import (
    CheckpointType,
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
    RepackingStation,
    SimulationEventRecord,
    SimulationProfile,
    SimulationRunStatus,
    SimulationState,
    StationType,
    StorageArea,
    StorageAreaType,
    TelemetrySample,
)
from warehouse_sim.src.simulation.bootstrap import initialize_state_from_config
from warehouse_sim.src.simulation.engine import SCPEngine
from warehouse_sim.src.simulation.recorder import MovementRecorder


@pytest.fixture
def db() -> DatabaseManager:
    manager = DatabaseManager("sqlite:///:memory:")
    manager.create_db_and_tables()
    return manager


def _seed_basic_warehouse(uow, state: SimulationState) -> dict[str, object]:
    """Populates minimal valid warehouse catalog, station, LU, and picking order on state."""
    sa_hb = StorageArea(
        state_id=state.id,
        area_type=StorageAreaType.HIGH_BAY_RESERVE,
        name="HBR1",
        max_capacity_units=100,
        current_units_count=1,
    )
    sa_pr = StorageArea(
        state_id=state.id,
        area_type=StorageAreaType.PICKING_RESERVE,
        name="PR1",
        max_capacity_units=50,
        current_units_count=1,
    )
    uow.inventory.save_storage_area(sa_hb)
    uow.inventory.save_storage_area(sa_pr)

    station = RepackingStation(
        state_id=state.id,
        station_code="PICK-01",
        station_type=StationType.PICKING,
        operator_type=OperatorType.WORKER,
        processing_time_per_unit_s=5.0,
        is_busy=True,
    )
    uow.stations.save(station)

    aid_pallet = LoadingAid(
        state_id=state.id,
        code="EUR",
        aid_type=LoadingAidType.PALLET,
        tare_weight_kg=25.0,
        own_volume_m3=0.04,
    )
    aid_tray = LoadingAid(
        state_id=state.id,
        code="TRAY",
        aid_type=LoadingAidType.TRAY,
        tare_weight_kg=2.0,
        own_volume_m3=0.01,
    )
    uow.inventory.save_loading_aid(aid_pallet)
    uow.inventory.save_loading_aid(aid_tray)

    cub_pallet = LoadingUnitCubature(
        state_id=state.id,
        loading_aid_id=aid_pallet.id,
        name="EUR-STD",
        max_base_area_m2=0.96,
        max_height_m=1.8,
        max_total_volume_m3=1.7,
        max_load_volume_m3=1.66,
        max_weight_kg=1000.0,
    )
    cub_tray = LoadingUnitCubature(
        state_id=state.id,
        loading_aid_id=aid_tray.id,
        name="TRAY-STD",
        max_base_area_m2=0.24,
        max_height_m=0.4,
        max_total_volume_m3=0.1,
        max_load_volume_m3=0.09,
        max_weight_kg=50.0,
    )
    uow.inventory.save_cubature(cub_pallet)
    uow.inventory.save_cubature(cub_tray)

    item = Item(
        state_id=state.id,
        item_number="SKU-100",
        name="Widget 100",
        weight_kg_per_case=4.0,
        abc_class="A",
    )
    uow.inventory.save_item(item)

    pkv = PackagingVersion(
        state_id=state.id,
        item_id=item.id,
        version_code="PKV-1",
        layers_per_pallet=4,
        cases_per_layer=8,
        case_length_m=0.3,
        case_width_m=0.2,
        case_height_m=0.2,
    )
    uow.inventory.save_packaging_version(pkv)
    item.default_pkv_id = pkv.id
    uow.inventory.save_item(item)

    pallet = LoadingUnit(
        state_id=state.id,
        lu_barcode="LU-PAL-001",
        loading_aid_id=aid_pallet.id,
        cubature_id=cub_pallet.id,
        current_area_type=StorageAreaType.HIGH_BAY_RESERVE,
    )
    tray = LoadingUnit(
        state_id=state.id,
        lu_barcode="LU-TRAY-001",
        loading_aid_id=aid_tray.id,
        cubature_id=cub_tray.id,
        current_area_type=StorageAreaType.PICKING_RESERVE,
    )
    uow.inventory.save_loading_unit(pallet)
    uow.inventory.save_loading_unit(tray)

    uow.inventory.save_loading_unit_item(
        LoadingUnitItem(
            state_id=state.id,
            lu_id=pallet.id,
            item_id=item.id,
            pkv_id=pkv.id,
            case_quantity=32,
            layer_quantity=4.0,
        )
    )
    uow.inventory.save_loading_unit_item(
        LoadingUnitItem(
            state_id=state.id,
            lu_id=tray.id,
            item_id=item.id,
            pkv_id=pkv.id,
            case_quantity=1,
            layer_quantity=0.125,
        )
    )

    pio = PickingOrder(
        state_id=state.id,
        pio_number="PIO-0001",
        target_station_id=station.id,
        target_cubature_id=cub_pallet.id,
        status=OrderStatus.IN_PROGRESS,
        total_cases_required=4,
    )
    uow.orders.save_picking_order(pio)
    station.active_order_id = pio.id
    uow.stations.save(station)

    return {
        "station": station,
        "item": item,
        "pkv": pkv,
        "pallet": pallet,
        "tray": tray,
        "pio": pio,
    }


def test_checkpoint_parent_lineage_chain_and_auto_relinking(db: DatabaseManager):
    """Verifies parent_checkpoint_id lineage tracking and automatic relinking on delete_checkpoint."""
    with db.unit_of_work() as uow:
        profile = SimulationProfile(profile_name="prof_lineage", config_yaml="", config_hash="h_lin")
        uow.profiles.save(profile)
        state = SimulationState(profile_id=profile.id, state_name="root_state", sim_time=0.0)
        uow.states.save(state)

        ckpt_0 = uow.states.create_checkpoint(state.id, "GENESIS", CheckpointType.GENESIS)
        assert ckpt_0.parent_checkpoint_id is None

        state.sim_time = 20.0
        state.next_event_seq = 2
        uow.states.save(state)
        ckpt_20 = uow.states.create_checkpoint(state.id, "auto_20", CheckpointType.AUTO)
        assert ckpt_20.parent_checkpoint_id == ckpt_0.id

        state.sim_time = 40.0
        state.next_event_seq = 3
        uow.states.save(state)
        ckpt_40 = uow.states.create_checkpoint(state.id, "manual_40", CheckpointType.MANUAL)
        assert ckpt_40.parent_checkpoint_id == ckpt_20.id

        state.sim_time = 60.0
        state.next_event_seq = 4
        uow.states.save(state)
        ckpt_60 = uow.states.create_checkpoint(state.id, "auto_60", CheckpointType.AUTO)
        assert ckpt_60.parent_checkpoint_id == ckpt_40.id

        # Delete AUTO@20 and confirm MANUAL@40 relinks cleanly to GENESIS
        uow.states.delete_checkpoint(ckpt_20)

        refreshed_40 = uow.states.get_checkpoint(ckpt_40.id)
        refreshed_60 = uow.states.get_checkpoint(ckpt_60.id)
        assert refreshed_40 is not None
        assert refreshed_60 is not None
        assert refreshed_40.parent_checkpoint_id == ckpt_0.id
        assert refreshed_60.parent_checkpoint_id == ckpt_40.id
        assert uow.states.get_by_id(ckpt_20.snapshot_state_id) is None

        # Verify event_seq_at_snapshot tie-breaker at identical sim_time
        state.sim_time = 60.0
        state.next_event_seq = 10
        uow.states.save(state)
        ckpt_60_later = uow.states.create_checkpoint(state.id, "manual_60_b", CheckpointType.MANUAL)
        nearest = uow.states.find_nearest_checkpoint_before(state.id, 60.0)
        assert nearest is not None
        assert nearest.id == ckpt_60_later.id


def test_branch_from_checkpoint_clones_entities_history_and_ancestor_checkpoints(db: DatabaseManager):
    """Verifies non-destructive branching with payload UUID remapping, digest parity, history cloning, and isolation."""
    with db.unit_of_work() as uow:
        profile = SimulationProfile(profile_name="prof_branch", config_yaml="", config_hash="h_br")
        uow.profiles.save(profile)
        source_state = SimulationState(profile_id=profile.id, state_name="main_run", sim_time=0.0)
        uow.states.save(source_state)

        seeded = _seed_basic_warehouse(uow, source_state)
        station = seeded["station"]
        item = seeded["item"]
        pallet = seeded["pallet"]
        tray = seeded["tray"]
        pio = seeded["pio"]

        # GENESIS checkpoint at t=0.0
        genesis_ckpt = uow.states.create_checkpoint(source_state.id, "GENESIS", CheckpointType.GENESIS)

        # Advance to t=30.0 with pending PIO_CASE_PICKED & PIO_COMPLETE events carrying entity UUIDs
        source_state.sim_time = 30.0
        source_state.next_entity_seq = 10
        source_state.next_event_seq = 12
        uow.states.save(source_state)

        ev_pick = SimulationEventRecord(
            state_id=source_state.id,
            sequence_id=10,
            sim_time=35.0,
            priority=30,
            event_type="PIO_CASE_PICKED",
            entity_id=pio.id,
            payload_json=json.dumps({"tray_id": str(tray.id), "station_id": str(station.id)}),
        )
        ev_complete = SimulationEventRecord(
            state_id=source_state.id,
            sequence_id=11,
            sim_time=35.0,
            priority=25,
            event_type="PIO_COMPLETE",
            entity_id=pio.id,
            payload_json=json.dumps({"station_id": str(station.id)}),
        )
        ev_tick = SimulationEventRecord(
            state_id=source_state.id,
            sequence_id=12,
            sim_time=40.0,
            priority=50,
            event_type="SCHEDULER_TICK",
            payload_json=json.dumps({"interval_s": 5.0}),
        )
        uow.states.save_event(ev_pick)
        uow.states.save_event(ev_complete)
        uow.states.save_event(ev_tick)

        ckpt_30 = uow.states.create_checkpoint(source_state.id, "cp_30", CheckpointType.MANUAL)
        assert ckpt_30.parent_checkpoint_id == genesis_ckpt.id

        # MovementLog rows: completed before 30, spanning 30, and starting after 30
        uow.replay.add_movement_logs([
            MovementLog(
                profile_id=profile.id,
                state_id=source_state.id,
                lu_id=pallet.id,
                lu_barcode=pallet.lu_barcode,
                loading_aid_type=LoadingAidType.PALLET,
                item_id=item.id,
                item_number=item.item_number,
                pkv_code="PKV-1",
                quantity_cases=32,
                quantity_layers=4.0,
                is_full_pallet=True,
                is_homogeneous=True,
                is_robot_compatible=True,
                state_type=LUStateType.IN_STORAGE,
                location_or_source="HIGH_BAY_RESERVE",
                enter_sim_time=0.0,
                exit_sim_time=20.0,
            ),
            MovementLog(
                profile_id=profile.id,
                state_id=source_state.id,
                lu_id=tray.id,
                lu_barcode=tray.lu_barcode,
                loading_aid_type=LoadingAidType.TRAY,
                item_id=item.id,
                item_number=item.item_number,
                pkv_code="PKV-1",
                quantity_cases=1,
                quantity_layers=0.125,
                is_full_pallet=False,
                is_homogeneous=True,
                is_robot_compatible=True,
                state_type=LUStateType.IN_TRANSIT,
                location_or_source="CORRIDOR_B",
                corridor_id=CorridorId.CORRIDOR_B,
                enter_sim_time=25.0,
                exit_sim_time=35.0,
                order_id=pio.id,
                order_number=pio.pio_number,
                lane_index=0,
            ),
            MovementLog(
                profile_id=profile.id,
                state_id=source_state.id,
                lu_id=tray.id,
                lu_barcode=tray.lu_barcode,
                loading_aid_type=LoadingAidType.TRAY,
                item_id=item.id,
                item_number=item.item_number,
                pkv_code="PKV-1",
                quantity_cases=1,
                quantity_layers=0.125,
                is_full_pallet=False,
                is_homogeneous=True,
                is_robot_compatible=True,
                state_type=LUStateType.AT_STATION,
                location_or_source="PICK-01",
                enter_sim_time=35.0,
                exit_sim_time=None,
                order_id=pio.id,
                order_number=pio.pio_number,
            ),
        ])

        # Extended TelemetrySamples at t=0, 15, 30, 45
        for t, hb_count, scp_cases, active_rep, active_tpo, active_pick in [
            (0.0, 10, 40, 0, 0, 0),
            (15.0, 9, 36, 1, 2, 1),
            (30.0, 8, 28, 2, 3, 1),
            (45.0, 7, 20, 0, 1, 0),
        ]:
            uow.replay.add_telemetry_sample(
                TelemetrySample(
                    profile_id=profile.id,
                    state_id=source_state.id,
                    sim_time=t,
                    high_bay_pallets=hb_count,
                    scp_reserve_trays=scp_cases,
                    scp_reserve_max_trays=100,
                    scp_reserve_utilization_pct=float(scp_cases),
                    hours_of_supply=4.0,
                    shipping_buffer_pallets=1,
                    corridor_a_fwd_lus_per_min=1.0,
                    corridor_a_ret_lus_per_min=0.0,
                    corridor_b_lus_per_min=1.0,
                    corridor_c_lus_per_min=1.0,
                    corridor_d_lus_per_min=0.5,
                    high_bay_pallets_by_item_json=json.dumps({"SKU-100": hb_count}),
                    scp_reserve_cases=scp_cases,
                    scp_reserve_cases_by_item_json=json.dumps({"SKU-100": scp_cases}),
                    active_repacking_stations=active_rep,
                    active_tpos=active_tpo,
                    active_picking_stations=active_pick,
                )
            )
        uow.session.flush()

        # Advance source_state beyond t=30 to ensure parent keeps future progress intact
        source_state.sim_time = 45.0
        uow.states.save(source_state)

        # Branch from t=30 checkpoint
        branch_state = uow.states.branch_from_checkpoint(ckpt_30.id, "branch_a")

        assert branch_state.id != source_state.id
        assert branch_state.state_name == "branch_a"
        assert branch_state.is_checkpoint_snapshot is False
        assert branch_state.status == SimulationRunStatus.PAUSED
        assert branch_state.parent_state_id == source_state.id
        assert branch_state.parent_checkpoint_id == ckpt_30.id
        assert branch_state.sim_time == 30.0
        assert branch_state.genesis_checkpoint_id is not None
        assert branch_state.genesis_checkpoint_id != genesis_ckpt.id

        # Digest parity across parent checkpoint and branched state
        assert uow.states.compute_state_digest(branch_state.id) == ckpt_30.state_digest

        # Remapped child entity UUIDs on branch_state follow uuid5(branch_state.id, orig_id)
        expected_tray_id = uuid.uuid5(branch_state.id, str(tray.id))
        expected_station_id = uuid.uuid5(branch_state.id, str(station.id))
        expected_pallet_id = uuid.uuid5(branch_state.id, str(pallet.id))
        expected_item_id = uuid.uuid5(branch_state.id, str(item.id))
        expected_pio_id = uuid.uuid5(branch_state.id, str(pio.id))

        branch_tray = uow.inventory.get_loading_unit_by_barcode(branch_state.id, tray.lu_barcode)
        branch_station = uow.stations.get_station_by_code(branch_state.id, station.station_code)
        assert branch_tray is not None and branch_tray.id == expected_tray_id
        assert branch_station is not None and branch_station.id == expected_station_id

        # Pending event payloads contain branch_state UUIDs (never source_state UUIDs)
        branch_events = {ev.event_type: ev for ev in uow.states.get_events(branch_state.id)}
        assert set(branch_events.keys()) == {"PIO_CASE_PICKED", "PIO_COMPLETE", "SCHEDULER_TICK"}
        pick_payload = json.loads(branch_events["PIO_CASE_PICKED"].payload_json)
        assert pick_payload["tray_id"] == str(expected_tray_id)
        assert pick_payload["station_id"] == str(expected_station_id)
        assert pick_payload["tray_id"] != str(tray.id)
        assert pick_payload["station_id"] != str(station.id)

        complete_payload = json.loads(branch_events["PIO_COMPLETE"].payload_json)
        assert complete_payload["station_id"] == str(expected_station_id)
        assert json.loads(branch_events["SCHEDULER_TICK"].payload_json) == {"interval_s": 5.0}

        # MovementLog cloning: <=30 retained, >30 excluded, spanning interval reopened, UUIDs aligned
        branch_logs = uow.replay.get_movement_logs(branch_state.id)
        assert len(branch_logs) == 2
        assert branch_logs[0].enter_sim_time == 0.0
        assert branch_logs[0].exit_sim_time == 20.0
        assert branch_logs[0].lu_id == expected_pallet_id
        assert branch_logs[0].item_id == expected_item_id

        assert branch_logs[1].enter_sim_time == 25.0
        assert branch_logs[1].exit_sim_time is None
        assert branch_logs[1].lu_id == expected_tray_id
        assert branch_logs[1].item_id == expected_item_id
        assert branch_logs[1].order_id == expected_pio_id
        assert branch_logs[1].lane_index == 0

        # TelemetrySamples cloned up to t=30 preserving all extended statistics columns
        branch_samples = uow.replay.get_telemetry_samples(branch_state.id)
        assert [s.sim_time for s in branch_samples] == [0.0, 15.0, 30.0]
        sample_30 = uow.replay.get_telemetry_sample_at(branch_state.id, 30.0)
        assert sample_30 is not None
        assert sample_30.high_bay_pallets_total == 8
        assert sample_30.high_bay_pallets_by_item == {"SKU-100": 8}
        assert sample_30.scp_reserve_cases_total == 28
        assert sample_30.scp_reserve_cases_by_item == {"SKU-100": 28}
        assert sample_30.active_repacking_stations == 2
        assert sample_30.active_tpos == 3
        assert sample_30.active_picking_stations == 1

        # Ancestor checkpoints cloned onto branch_state with proper parent linkage
        branch_ckpts = uow.states.list_checkpoints(branch_state.id)
        assert [c.checkpoint_name for c in branch_ckpts] == ["GENESIS", "cp_30"]
        assert branch_ckpts[0].id == branch_state.genesis_checkpoint_id
        assert branch_ckpts[0].parent_checkpoint_id is None
        assert branch_ckpts[1].parent_checkpoint_id == branch_ckpts[0].id
        assert branch_ckpts[1].state_digest == ckpt_30.state_digest

        # Resetting branch_state to its own GENESIS preserves branch entity UUIDs & leaves source_state intact
        reset_branch = uow.states.reset_to_genesis(branch_state.id)
        assert reset_branch.sim_time == 0.0
        assert uow.states.compute_state_digest(branch_state.id) == genesis_ckpt.state_digest
        restored_branch_tray = uow.inventory.get_loading_unit_by_barcode(branch_state.id, tray.lu_barcode)
        assert restored_branch_tray is not None and restored_branch_tray.id == expected_tray_id
        assert len(uow.states.list_checkpoints(branch_state.id)) == 1

        # Verify source_state and its t=45 history/checkpoints were untouched
        src_refreshed = uow.states.get_by_id(source_state.id)
        assert src_refreshed is not None and src_refreshed.sim_time == 45.0
        assert len(uow.states.list_checkpoints(source_state.id)) == 2
        assert len(uow.replay.get_movement_logs(source_state.id)) == 3
        assert [s.sim_time for s in uow.replay.get_telemetry_samples(source_state.id)] == [0.0, 15.0, 30.0, 45.0]


def test_nested_branch_of_branch_and_branch_from_genesis(db: DatabaseManager):
    """Verifies GENESIS branching (T=0 non-storage filtering) and second-generation branch-of-branch isolation."""
    with db.unit_of_work() as uow:
        profile = SimulationProfile(profile_name="prof_nested", config_yaml="", config_hash="h_nest")
        uow.profiles.save(profile)
        root = SimulationState(profile_id=profile.id, state_name="root", sim_time=0.0)
        uow.states.save(root)

        seeded = _seed_basic_warehouse(uow, root)
        pallet = seeded["pallet"]
        tray = seeded["tray"]
        item = seeded["item"]
        station = seeded["station"]

        genesis_ckpt = uow.states.create_checkpoint(root.id, "GENESIS", CheckpointType.GENESIS)

        # At t=0.0 add both IN_STORAGE and non-storage MovementLogs + t=0 & t=10 telemetry
        uow.replay.add_movement_logs([
            MovementLog(
                profile_id=profile.id,
                state_id=root.id,
                lu_id=pallet.id,
                lu_barcode=pallet.lu_barcode,
                loading_aid_type=LoadingAidType.PALLET,
                item_id=item.id,
                item_number=item.item_number,
                pkv_code="PKV-1",
                quantity_cases=32,
                quantity_layers=4.0,
                is_full_pallet=True,
                is_homogeneous=True,
                is_robot_compatible=True,
                state_type=LUStateType.IN_STORAGE,
                location_or_source="HIGH_BAY_RESERVE",
                enter_sim_time=0.0,
                exit_sim_time=12.0,
            ),
            MovementLog(
                profile_id=profile.id,
                state_id=root.id,
                lu_id=tray.id,
                lu_barcode=tray.lu_barcode,
                loading_aid_type=LoadingAidType.TRAY,
                item_id=item.id,
                item_number=item.item_number,
                pkv_code="PKV-1",
                quantity_cases=1,
                quantity_layers=0.125,
                is_full_pallet=False,
                is_homogeneous=True,
                is_robot_compatible=True,
                state_type=LUStateType.AT_STATION,
                location_or_source="PICK-01",
                enter_sim_time=0.0,
                exit_sim_time=5.0,
            ),
        ])
        uow.replay.add_telemetry_samples([
            TelemetrySample(
                profile_id=profile.id,
                state_id=root.id,
                sim_time=0.0,
                high_bay_pallets=1,
                scp_reserve_trays=1,
                scp_reserve_max_trays=50,
                scp_reserve_utilization_pct=2.0,
                hours_of_supply=4.0,
                shipping_buffer_pallets=0,
                corridor_a_fwd_lus_per_min=0.0,
                corridor_a_ret_lus_per_min=0.0,
                corridor_b_lus_per_min=0.0,
                corridor_c_lus_per_min=0.0,
                corridor_d_lus_per_min=0.0,
                high_bay_pallets_by_item_json=json.dumps({"SKU-100": 1}),
                scp_reserve_cases=1,
                scp_reserve_cases_by_item_json=json.dumps({"SKU-100": 1}),
                active_repacking_stations=0,
                active_tpos=0,
                active_picking_stations=1,
            ),
            TelemetrySample(
                profile_id=profile.id,
                state_id=root.id,
                sim_time=10.0,
                high_bay_pallets=1,
                scp_reserve_trays=0,
                scp_reserve_max_trays=50,
                scp_reserve_utilization_pct=0.0,
                hours_of_supply=3.0,
                shipping_buffer_pallets=0,
                corridor_a_fwd_lus_per_min=0.0,
                corridor_a_ret_lus_per_min=0.0,
                corridor_b_lus_per_min=0.0,
                corridor_c_lus_per_min=0.0,
                corridor_d_lus_per_min=0.0,
            ),
        ])
        uow.session.flush()

        # 1st-generation branch from GENESIS (T=0.0)
        gen1 = uow.states.branch_from_checkpoint(genesis_ckpt.id)
        assert gen1.state_name == "root [GENESIS]"
        assert gen1.parent_state_id == root.id
        assert gen1.parent_checkpoint_id == genesis_ckpt.id
        assert uow.states.compute_state_digest(gen1.id) == genesis_ckpt.state_digest

        # T=0.0 filters out non-storage MovementLogs and reopens exit_sim_time > 0.0
        gen1_logs = uow.replay.get_movement_logs(gen1.id)
        assert len(gen1_logs) == 1
        assert gen1_logs[0].state_type == LUStateType.IN_STORAGE
        assert gen1_logs[0].exit_sim_time is None
        assert gen1_logs[0].lu_id == uuid.uuid5(gen1.id, str(pallet.id))
        assert [s.sim_time for s in uow.replay.get_telemetry_samples(gen1.id)] == [0.0]

        # Advance gen1 to t=20.0, mutate station, record telemetry, and checkpoint
        gen1.sim_time = 20.0
        gen1_station = uow.stations.get_station_by_code(gen1.id, station.station_code)
        assert gen1_station is not None
        gen1_station.is_busy = False
        gen1_station.active_order_id = None
        uow.stations.save(gen1_station)
        uow.replay.add_telemetry_sample(
            TelemetrySample(
                profile_id=profile.id,
                state_id=gen1.id,
                sim_time=20.0,
                high_bay_pallets=1,
                scp_reserve_trays=1,
                scp_reserve_max_trays=50,
                scp_reserve_utilization_pct=2.0,
                hours_of_supply=5.0,
                shipping_buffer_pallets=0,
                corridor_a_fwd_lus_per_min=0.0,
                corridor_a_ret_lus_per_min=0.0,
                corridor_b_lus_per_min=0.0,
                corridor_c_lus_per_min=0.0,
                corridor_d_lus_per_min=0.0,
                high_bay_pallets_by_item_json=json.dumps({"SKU-100": 1}),
                scp_reserve_cases=1,
                scp_reserve_cases_by_item_json=json.dumps({"SKU-100": 1}),
                active_repacking_stations=0,
                active_tpos=0,
                active_picking_stations=0,
            )
        )
        uow.states.save(gen1)
        gen1_ckpt_20 = uow.states.create_checkpoint(gen1.id, "gen1_20", CheckpointType.MANUAL)
        assert gen1_ckpt_20.parent_checkpoint_id == gen1.genesis_checkpoint_id

        # 2nd-generation child branch from gen1's checkpoint
        gen2 = uow.states.branch_from_checkpoint(gen1_ckpt_20.id, "gen2_child")
        assert gen2.parent_state_id == gen1.id
        assert gen2.parent_checkpoint_id == gen1_ckpt_20.id
        assert uow.states.compute_state_digest(gen2.id) == gen1_ckpt_20.state_digest
        assert uow.states.compute_state_digest(gen2.id) != genesis_ckpt.state_digest

        gen2_station = uow.stations.get_station_by_code(gen2.id, station.station_code)
        assert gen2_station is not None
        assert gen2_station.id == uuid.uuid5(gen2.id, str(gen1_station.id))
        assert gen2_station.id != gen1_station.id and gen2_station.id != station.id
        assert gen2_station.is_busy is False

        # Mutate gen2 and confirm sibling/parent isolation
        gen2_station.is_busy = True
        uow.stations.save(gen2_station)
        assert uow.stations.get_station_by_code(gen1.id, station.station_code).is_busy is False
        assert uow.stations.get_station_by_code(root.id, station.station_code).is_busy is True
        assert [s.sim_time for s in uow.replay.get_telemetry_samples(gen2.id)] == [0.0, 20.0]


def test_temp_state_checkpoint_reconciliation_with_decommissioned_lu(db: DatabaseManager):
    """Verifies prepare_temp_state_from_checkpoint and finalize_temp_state_as_checkpoint reconcile decommissioned LUs."""
    with db.unit_of_work() as uow:
        profile = SimulationProfile(profile_name="prof_temp", config_yaml="", config_hash="h_tmp")
        uow.profiles.save(profile)
        active = SimulationState(profile_id=profile.id, state_name="active", sim_time=0.0)
        uow.states.save(active)
        seeded = _seed_basic_warehouse(uow, active)
        genesis_ckpt = uow.states.create_checkpoint(active.id, "GENESIS", CheckpointType.GENESIS)

        # Simulate active state creating LU-TEMP-99 at t=10 and later decommissioning/deleting it at t=25
        lu_active_id = uuid.uuid5(active.id, "LU:99")
        uow.replay.add_movement_log(
            MovementLog(
                profile_id=profile.id,
                state_id=active.id,
                lu_id=lu_active_id,
                lu_barcode="LU-TEMP-99",
                loading_aid_type=LoadingAidType.TRAY,
                item_id=seeded["item"].id,
                item_number="SKU-100",
                pkv_code="PKV-1",
                quantity_cases=1,
                quantity_layers=0.125,
                is_full_pallet=False,
                is_homogeneous=True,
                is_robot_compatible=True,
                state_type=LUStateType.IN_STORAGE,
                location_or_source="PICKING_RESERVE",
                enter_sim_time=10.0,
                exit_sim_time=25.0,
            )
        )
        uow.session.flush()

        # Prepare temp state from GENESIS and simulate creating LU-TEMP-99 at t=10
        temp_id, snap_to_temp_map, snap_reverse_map = uow.states.prepare_temp_state_from_checkpoint(
            genesis_ckpt.id,
            "temp_replay",
        )
        temp_state = uow.states.get_by_id(temp_id)
        assert temp_state is not None
        temp_state.sim_time = 10.0

        temp_aid = uow.inventory.get_loading_aid_by_code(temp_id, "TRAY")
        temp_cub = uow.inventory.get_cubature_by_name(temp_id, "TRAY-STD")
        assert temp_aid is not None and temp_cub is not None
        lu_temp = LoadingUnit(
            id=uuid.uuid5(temp_id, "LU:99"),
            state_id=temp_id,
            lu_barcode="LU-TEMP-99",
            loading_aid_id=temp_aid.id,
            cubature_id=temp_cub.id,
            current_area_type=StorageAreaType.PICKING_RESERVE,
        )
        uow.inventory.save_loading_unit(lu_temp)

        # Also insert transient MovementLog/TelemetrySample/auto-checkpoint on temp_id that must be cleaned
        uow.replay.add_movement_log(
            MovementLog(
                profile_id=profile.id,
                state_id=temp_id,
                lu_id=lu_temp.id,
                lu_barcode="LU-TEMP-99",
                loading_aid_type=LoadingAidType.TRAY,
                item_number="SKU-100",
                pkv_code="PKV-1",
                quantity_cases=1,
                quantity_layers=0.125,
                is_full_pallet=False,
                is_homogeneous=True,
                is_robot_compatible=True,
                state_type=LUStateType.IN_STORAGE,
                location_or_source="PICKING_RESERVE",
                enter_sim_time=10.0,
            )
        )
        uow.states.create_checkpoint(temp_id, "temp_auto", CheckpointType.AUTO)

        final_ckpt = uow.states.finalize_temp_state_as_checkpoint(
            active_state_id=active.id,
            temp_state_id=temp_id,
            checkpoint_name="hist_10",
            checkpoint_type=CheckpointType.MANUAL,
            parent_checkpoint_id=genesis_ckpt.id,
            snap_to_temp_map=snap_to_temp_map,
            snap_reverse_map=snap_reverse_map,
        )

        assert final_ckpt.active_state_id == active.id
        assert final_ckpt.parent_checkpoint_id == genesis_ckpt.id
        assert final_ckpt.sim_time == 10.0
        assert uow.states.list_checkpoints(temp_id) == []
        assert uow.replay.get_movement_logs(temp_id) == []
        assert uow.replay.get_telemetry_samples(temp_id) == []

        # Verify _CHECKPOINT_ID_MAP maps lu_temp.id -> lu_active_id via MovementLog reconciliation
        id_map = uow.states._get_checkpoint_id_map(final_ckpt.snapshot_state_id)
        assert id_map.get(str(lu_temp.id)) == str(lu_active_id)

        # Restoring historical checkpoint recovers lu_active_id cleanly
        uow.states.restore_checkpoint_into_active(active.id, final_ckpt.id)
        restored_lu = uow.inventory.get_loading_unit_by_barcode(active.id, "LU-TEMP-99")
        assert restored_lu is not None
        assert restored_lu.id == lu_active_id


def _build_engine_config():
    """Returns a deterministic WarehouseConfig tuned for multi-wave branching tests."""
    cfg = load_warehouse_config("warehouse_sim/config/default_warehouse.yaml")
    cfg.clock.enable_auto_checkpoints = True
    cfg.clock.checkpoint_interval_sim_s = 50.0
    cfg.clock.max_retained_auto_checkpoints = 10
    cfg.clock.scheduler_tick_interval_sim_s = 20.0
    cfg.pio_generator.order_arrival_interval_s = 60.0
    cfg.pio_generator.planned_start_lead_time_s = 0.0
    for item in cfg.items:
        item.initial_picking_reserve_cases = 0
    return cfg


def test_engine_create_checkpoint_at_historical_time_preserves_parent_state(tmp_path):
    """Creating a checkpoint at historical T preserves parent state, future logs/telemetry, and checkpoints."""
    db = DatabaseManager(f"sqlite:///{tmp_path / 'hist_ckpt.db'}")
    db.create_db_and_tables()
    cfg = _build_engine_config()

    with db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name="hist_prof",
            state_name="parent_run",
            config=cfg,
            master_seed=42,
        )
        profile_id = state.profile_id
        state_id = state.id

    engine = SCPEngine(state_id=state_id, config=cfg, db=db)
    engine.run_slice(240.0)
    assert round(engine.clock.sim_time, 6) == 240.0

    with db.unit_of_work() as uow:
        parent_digest_before = uow.states.compute_state_digest(state_id)
        parent_logs_before = [
            (ml.lu_barcode, ml.state_type, ml.enter_sim_time, ml.exit_sim_time, ml.location_or_source)
            for ml in uow.replay.get_movement_logs(state_id)
        ]
        samples_before = uow.replay.get_telemetry_samples(state_id)
        samples_gt_95_before = [
            (
                s.sim_time,
                s.high_bay_pallets_total,
                s.scp_reserve_cases_total,
                s.active_repacking_stations,
                s.active_tpos,
                s.active_picking_stations,
            )
            for s in samples_before
            if s.sim_time > 95.0
        ]
        samples_lt_95_before = [
            (s.sim_time, s.high_bay_pallets_total, s.scp_reserve_cases_total)
            for s in samples_before
            if s.sim_time < 95.0
        ]
        ckpts_before = [
            (c.id, c.checkpoint_name, c.sim_time, c.state_digest)
            for c in uow.states.list_checkpoints(state_id)
        ]
        assert len(samples_gt_95_before) > 0
        assert any(c[2] > 95.0 for c in ckpts_before)

    with pytest.raises(InvalidRewindTargetError):
        engine.create_checkpoint_at_time("invalid_neg", target_sim_time=-1.0)
    with pytest.raises(InvalidRewindTargetError):
        engine.create_checkpoint_at_time("invalid_future", target_sim_time=240.1)

    hist_ckpt = engine.create_checkpoint_at_time("hist_t95", target_sim_time=95.0)
    assert hist_ckpt.active_state_id == state_id
    assert round(hist_ckpt.sim_time, 6) == 95.0
    assert hist_ckpt.checkpoint_name == "hist_t95"
    assert hist_ckpt.checkpoint_type == CheckpointType.MANUAL

    # Parent state, future logs/telemetry, and checkpoints remain 100% intact
    assert round(engine.clock.sim_time, 6) == 240.0
    with db.unit_of_work() as uow:
        assert uow.states.compute_state_digest(state_id) == parent_digest_before
        parent_logs_after = [
            (ml.lu_barcode, ml.state_type, ml.enter_sim_time, ml.exit_sim_time, ml.location_or_source)
            for ml in uow.replay.get_movement_logs(state_id)
        ]
        assert parent_logs_after == parent_logs_before

        samples_after = uow.replay.get_telemetry_samples(state_id)
        samples_gt_95_after = [
            (
                s.sim_time,
                s.high_bay_pallets_total,
                s.scp_reserve_cases_total,
                s.active_repacking_stations,
                s.active_tpos,
                s.active_picking_stations,
            )
            for s in samples_after
            if s.sim_time > 95.0
        ]
        samples_lt_95_after = [
            (s.sim_time, s.high_bay_pallets_total, s.scp_reserve_cases_total)
            for s in samples_after
            if s.sim_time < 95.0
        ]
        assert samples_gt_95_after == samples_gt_95_before
        assert samples_lt_95_after == samples_lt_95_before

        sample_95 = uow.replay.get_telemetry_sample_at(state_id, 95.0)
        assert sample_95 is not None
        assert sample_95.high_bay_pallets_total == sum(sample_95.high_bay_pallets_by_item.values())
        assert sample_95.scp_reserve_cases_total == sum(sample_95.scp_reserve_cases_by_item.values())

        ckpts_after = uow.states.list_checkpoints(state_id)
        for c_id, c_name, c_t, c_dig in ckpts_before:
            matched = next((c for c in ckpts_after if c.id == c_id), None)
            assert matched is not None
            assert (matched.checkpoint_name, matched.sim_time, matched.state_digest) == (
                c_name,
                c_t,
                c_dig,
            )
        assert any(c.id == hist_ckpt.id for c in ckpts_after)
        assert not any(
            not s.is_checkpoint_snapshot and s.state_name.endswith("_temp")
            for s in uow.states.list_states_for_profile(profile_id)
        )


def test_engine_branch_and_diverge_with_independent_history_and_rewind(tmp_path):
    """Branching at historical t=95 allows divergent forward runs, replay reconstruction, and rewinds without mutating parent."""
    db = DatabaseManager(f"sqlite:///{tmp_path / 'branch_diverge.db'}")
    db.create_db_and_tables()
    cfg = _build_engine_config()

    with db.unit_of_work() as uow:
        parent_state = initialize_state_from_config(
            uow=uow,
            profile_name="branch_prof",
            state_name="parent_main",
            config=cfg,
            master_seed=101,
        )
        parent_id = parent_state.id

    parent_engine = SCPEngine(state_id=parent_id, config=cfg, db=db)
    parent_engine.run_slice(240.0)

    with db.unit_of_work() as uow:
        parent_digest_240 = uow.states.compute_state_digest(parent_id)
        parent_log_count = len(uow.replay.get_movement_logs(parent_id))
        parent_ckpt_ids = {c.id for c in uow.states.list_checkpoints(parent_id)}

    branch_state = parent_engine.branch_at_time(
        95.0,
        new_state_name="divergent_branch",
        checkpoint_name="branch_pt_95",
    )
    assert branch_state.id != parent_id
    assert branch_state.parent_state_id == parent_id
    assert branch_state.parent_checkpoint_id is not None
    assert round(branch_state.sim_time, 6) == 95.0

    branch_engine = SCPEngine(state_id=branch_state.id, config=cfg, db=db)
    assert round(branch_engine.clock.sim_time, 6) == 95.0

    mutated_pio = cfg.pio_generator.model_copy(
        update={
            "order_arrival_interval_s": 25.0,
            "avg_cases_per_item": 5.0,
        }
    )
    branch_engine.update_pio_config(mutated_pio)
    branch_engine.run_slice(220.0)
    assert round(branch_engine.clock.sim_time, 6) == 220.0

    recorder = MovementRecorder()
    with db.unit_of_work() as uow:
        # Parent at t=240.0 remains completely untouched
        assert uow.states.compute_state_digest(parent_id) == parent_digest_240
        assert len(uow.replay.get_movement_logs(parent_id)) == parent_log_count
        assert parent_ckpt_ids.issubset({c.id for c in uow.states.list_checkpoints(parent_id)})

        # Branch diverged from parent while preserving coherent history at 50, 95, and 220
        branch_digest_220 = uow.states.compute_state_digest(branch_state.id)
        assert branch_digest_220 != parent_digest_240

        for query_t in (50.0, 95.0, 220.0):
            snap = recorder.reconstruct_snapshot_at(uow, branch_state.id, query_t)
            assert round(snap.sim_time, 6) == query_t
            assert snap.high_bay_zone.total_pallets >= 0

        timeline = recorder.get_timeline_response(uow, branch_state.id)
        assert round(timeline.min_sim_time, 6) == 0.0
        assert round(timeline.current_sim_time, 6) == 220.0
        assert any(round(pt.sim_time, 6) == 95.0 for pt in timeline.series)
        assert any(round(pt.sim_time, 6) == 220.0 for pt in timeline.series)
        assert any(m.label == "branch_pt_95" for m in timeline.markers)

    # Rewind branch to t=50.0 and restart from genesis without touching parent
    rewound_branch = branch_engine.rewind_to_time(50.0)
    assert round(rewound_branch.sim_time, 6) == 50.0
    assert round(branch_engine.clock.sim_time, 6) == 50.0

    genesis_branch = branch_engine.restart_from_genesis()
    assert round(genesis_branch.sim_time, 6) == 0.0
    assert round(branch_engine.clock.sim_time, 6) == 0.0

    with db.unit_of_work() as uow:
        assert uow.states.compute_state_digest(parent_id) == parent_digest_240
        assert len(uow.replay.get_movement_logs(parent_id)) == parent_log_count
        assert parent_ckpt_ids.issubset({c.id for c in uow.states.list_checkpoints(parent_id)})


def test_engine_branch_unmodified_matches_parent_digest_and_stats(tmp_path):
    """An unmodified branch advanced alongside its parent yields identical state digest and extended statistics."""
    db = DatabaseManager(f"sqlite:///{tmp_path / 'branch_parity.db'}")
    db.create_db_and_tables()
    cfg = _build_engine_config()

    with db.unit_of_work() as uow:
        parent_state = initialize_state_from_config(
            uow=uow,
            profile_name="parity_prof",
            state_name="parent_parity",
            config=cfg,
            master_seed=77,
        )
        parent_id = parent_state.id

    parent_engine = SCPEngine(state_id=parent_id, config=cfg, db=db)
    parent_engine.run_slice(120.0)
    ckpt_120 = parent_engine.create_checkpoint("ckpt_120", CheckpointType.MANUAL)

    branch_state = parent_engine.branch_from_checkpoint(ckpt_120.id, new_state_name="parity_branch")
    branch_engine = SCPEngine(state_id=branch_state.id, config=cfg, db=db)

    parent_engine.run_slice(240.0)
    branch_engine.run_slice(240.0)

    with db.unit_of_work() as uow:
        assert uow.states.compute_state_digest(parent_id) == uow.states.compute_state_digest(
            branch_state.id
        )

        parent_sample_240 = uow.replay.get_telemetry_sample_at(parent_id, 240.0)
        branch_sample_240 = uow.replay.get_telemetry_sample_at(branch_state.id, 240.0)
        assert parent_sample_240 is not None
        assert branch_sample_240 is not None
        assert parent_sample_240.high_bay_pallets_total == branch_sample_240.high_bay_pallets_total
        assert (
            parent_sample_240.high_bay_pallets_by_item == branch_sample_240.high_bay_pallets_by_item
        )
        assert (
            parent_sample_240.scp_reserve_cases_total == branch_sample_240.scp_reserve_cases_total
        )
        assert (
            parent_sample_240.scp_reserve_cases_by_item
            == branch_sample_240.scp_reserve_cases_by_item
        )
        assert (
            parent_sample_240.active_repacking_stations
            == branch_sample_240.active_repacking_stations
        )
        assert parent_sample_240.active_tpos == branch_sample_240.active_tpos
        assert (
            parent_sample_240.active_picking_stations == branch_sample_240.active_picking_stations
        )

        parent_series = [
            (
                s.sim_time,
                s.high_bay_pallets_total,
                s.high_bay_pallets_by_item,
                s.scp_reserve_cases_total,
                s.scp_reserve_cases_by_item,
                s.active_repacking_stations,
                s.active_tpos,
                s.active_picking_stations,
            )
            for s in uow.replay.get_telemetry_samples(parent_id)
        ]
        branch_series = [
            (
                s.sim_time,
                s.high_bay_pallets_total,
                s.high_bay_pallets_by_item,
                s.scp_reserve_cases_total,
                s.scp_reserve_cases_by_item,
                s.active_repacking_stations,
                s.active_tpos,
                s.active_picking_stations,
            )
            for s in uow.replay.get_telemetry_samples(branch_state.id)
        ]
        assert parent_series == branch_series
