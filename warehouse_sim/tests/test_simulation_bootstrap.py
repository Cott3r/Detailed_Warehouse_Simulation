"""Unit tests for StateBootstrapper: entity seeding, pallet robot compatibility,

deterministic digests, and genesis checkpointing.
"""

from __future__ import annotations

import json

import pytest

from warehouse_sim.src.config_schema import PIOGeneratorConfig, load_warehouse_config
from warehouse_sim.src.database import DatabaseManager
from warehouse_sim.src.models import (
    CheckpointType,
    LoadingAidType,
    OperatorType,
    StationType,
    StorageAreaType,
)
from warehouse_sim.src.simulation.bootstrap import StateBootstrapper, initialize_state_from_config


@pytest.fixture
def db() -> DatabaseManager:
    manager = DatabaseManager("sqlite:///:memory:")
    manager.create_db_and_tables()
    return manager


def test_bootstrap_default_warehouse(db: DatabaseManager):
    """Verify that default_warehouse.yaml bootstraps all domain entities with exact counts."""
    config = load_warehouse_config("warehouse_sim/config/default_warehouse.yaml")

    with db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name="default_warehouse",
            state_name="default_active",
            config=config,
            master_seed=42,
        )

        assert state.state_name == "default_active"
        assert state.sim_time == 0.0
        assert state.speed_multiplier == 1.0
        assert state.master_seed == 42
        assert state.genesis_checkpoint_id is not None
        assert state.hours_of_supply > 0.0

        # 1. Storage Areas
        storage_areas = uow.inventory.get_storage_areas(state.id)
        assert len(storage_areas) == 3
        hb_area = uow.inventory.get_storage_area_by_type(state.id, StorageAreaType.HIGH_BAY_RESERVE)
        pr_area = uow.inventory.get_storage_area_by_type(state.id, StorageAreaType.PICKING_RESERVE)
        sb_area = uow.inventory.get_storage_area_by_type(state.id, StorageAreaType.SHIPPING_BUFFER)
        assert hb_area is not None
        assert pr_area is not None
        assert sb_area is not None
        assert pr_area.max_capacity_units == 500

        # 2. Loading Aids & Cubatures
        loading_aids = uow.inventory.get_loading_aids(state.id)
        assert len(loading_aids) == 2
        cubatures = uow.inventory.get_cubatures(state.id)
        assert len(cubatures) == 2

        # 3. Stations (2 repacking robot + 1 repacking worker + 2 picking robot = 5)
        stations = uow.stations.get_stations(state.id)
        assert len(stations) == 5
        repacking_stations = uow.stations.get_stations(state.id, station_type=StationType.REPACKING)
        assert len(repacking_stations) == 3
        picking_stations = uow.stations.get_stations(state.id, station_type=StationType.PICKING)
        assert len(picking_stations) == 2

        robots = [s for s in stations if s.operator_type == OperatorType.ROBOT]
        workers = [s for s in stations if s.operator_type == OperatorType.WORKER]
        assert len(robots) == 4
        assert len(workers) == 1

        # 4. Items & PackagingVersions
        items = uow.inventory.get_items(state.id)
        assert len(items) == 8

        # 5. Inventory counts
        expected_pallets = sum(it.initial_high_bay_pallets for it in config.items)
        expected_trays = sum(it.initial_picking_reserve_cases for it in config.items)
        assert expected_pallets == 140
        assert expected_trays == 145

        high_bay_lus = uow.inventory.get_loading_units(state.id, area_type=StorageAreaType.HIGH_BAY_RESERVE)
        assert len(high_bay_lus) == 140
        assert hb_area.current_units_count == 140

        picking_reserve_lus = uow.inventory.get_loading_units(state.id, area_type=StorageAreaType.PICKING_RESERVE)
        assert len(picking_reserve_lus) == 145
        assert pr_area.current_units_count == 145
        assert pr_area.reserved_inbound_count == 0

        # 6. Check PackagingVersion robot_depalletizable coercion for SKU-3001
        # SKU-3001 has robot_depalletizable: null in YAML -> coerced to True on PackagingVersion entity
        sku_3001 = uow.inventory.get_item_by_number(state.id, "SKU-3001")
        assert sku_3001 is not None
        pkvs_3001 = uow.inventory.get_packaging_versions(state.id, item_id=sku_3001.id)
        assert len(pkvs_3001) == 1
        assert pkvs_3001[0].robot_depalletizable is True

        # 7. Pallet robot compatibility sampling
        # SKU-3002 has robot_depalletizable: false -> all 10 pallets must have is_robot_compatible == False
        sku_3002 = uow.inventory.get_item_by_number(state.id, "SKU-3002")
        assert sku_3002 is not None
        sku_3002_lus = [
            lu for lu in high_bay_lus
            if any(item_line.item_id == sku_3002.id for item_line in uow.inventory.get_loading_unit_items(lu.id))
        ]
        assert len(sku_3002_lus) == 10
        assert all(lu.is_robot_compatible is False for lu in sku_3002_lus)

        # SKU-3001 has robot_depalletizable: null -> stochastic assignment using global rate
        sku_3001_lus = [
            lu for lu in high_bay_lus
            if any(item_line.item_id == sku_3001.id for item_line in uow.inventory.get_loading_unit_items(lu.id))
        ]
        assert len(sku_3001_lus) == 10
        # For seed 42 with rate 0.8, at least some are compatible
        assert any(lu.is_robot_compatible for lu in sku_3001_lus)

        # 8. Initial Scheduled Events
        events = uow.states.get_events(state.id)
        event_types = {e.event_type for e in events}
        assert "PIO_WAVE_ARRIVAL" in event_types
        assert "SCHEDULER_TICK" in event_types
        assert "AUTO_SAVE_CHECKPOINT" not in event_types

        # Verify event sequence ordering
        seq_ids = [e.sequence_id for e in events]
        assert seq_ids == sorted(seq_ids)

        # 9. Genesis Checkpoint
        genesis_chk = uow.states.get_checkpoint(state.genesis_checkpoint_id)
        assert genesis_chk is not None
        assert genesis_chk.checkpoint_name == "GENESIS"
        assert genesis_chk.checkpoint_type == CheckpointType.GENESIS
        assert genesis_chk.sim_time == 0.0
        assert genesis_chk.state_digest == state.state_digest
        assert state.state_digest != ""


def test_bootstrap_determinism_across_runs():
    """Verify that bootstrapping twice with identical seed produces identical state digests and entity IDs."""
    config = load_warehouse_config("warehouse_sim/config/default_warehouse.yaml")
    from uuid import UUID

    fixed_state_id = UUID("11111111-1111-1111-1111-111111111111")

    db1 = DatabaseManager("sqlite:///:memory:")
    db1.create_db_and_tables()

    db2 = DatabaseManager("sqlite:///:memory:")
    db2.create_db_and_tables()

    with db1.unit_of_work() as uow1:
        s1 = StateBootstrapper.initialize_state_from_config(
            uow=uow1,
            profile_name="default_warehouse",
            state_name="run_1",
            config=config,
            master_seed=999,
            state_id=fixed_state_id,
        )
        digest1 = uow1.states.compute_state_digest(s1.id)
        lus1 = [lu.lu_barcode for lu in uow1.inventory.get_loading_units(s1.id)]
        rng1 = s1.rng_state_json
        seq_entity1 = s1.next_entity_seq
        seq_event1 = s1.next_event_seq

    with db2.unit_of_work() as uow2:
        s2 = StateBootstrapper.initialize_state_from_config(
            uow=uow2,
            profile_name="default_warehouse",
            state_name="run_2",
            config=config,
            master_seed=999,
            state_id=fixed_state_id,
        )
        digest2 = uow2.states.compute_state_digest(s2.id)
        lus2 = [lu.lu_barcode for lu in uow2.inventory.get_loading_units(s2.id)]
        rng2 = s2.rng_state_json
        seq_entity2 = s2.next_entity_seq
        seq_event2 = s2.next_event_seq

    assert lus1 == lus2
    assert rng1 == rng2
    assert seq_entity1 == seq_entity2
    assert seq_event1 == seq_event2
    assert digest1 == digest2
    assert s1.state_digest == s2.state_digest


def test_bootstrap_high_throughput_warehouse(db: DatabaseManager):
    """Verify that high_throughput_warehouse.yaml bootstraps 21 stations and 18 items."""
    config = load_warehouse_config("warehouse_sim/config/high_throughput_warehouse.yaml")

    with db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name="high_throughput_warehouse",
            state_name="high_throughput_active",
            config=config,
            master_seed=12345,
        )

        assert state.speed_multiplier == 100.0

        # Stations: 8 repacking robot + 3 repacking worker + 10 picking robot = 21 stations
        stations = uow.stations.get_stations(state.id)
        assert len(stations) == 21

        repacking_robots = [
            s for s in stations
            if s.station_type == StationType.REPACKING and s.operator_type == OperatorType.ROBOT
        ]
        assert len(repacking_robots) == 8

        repacking_workers = [
            s for s in stations
            if s.station_type == StationType.REPACKING and s.operator_type == OperatorType.WORKER
        ]
        assert len(repacking_workers) == 3

        picking_robots = [
            s for s in stations
            if s.station_type == StationType.PICKING and s.operator_type == OperatorType.ROBOT
        ]
        assert len(picking_robots) == 10

        # Items: 18 SKUs
        items = uow.inventory.get_items(state.id)
        assert len(items) == 18

        # Picking reserve capacity
        pr_area = uow.inventory.get_storage_area_by_type(state.id, StorageAreaType.PICKING_RESERVE)
        assert pr_area is not None
        assert pr_area.max_capacity_units == 5000

        # Genesis checkpoint created
        assert state.genesis_checkpoint_id is not None
        chk = uow.states.get_checkpoint(state.genesis_checkpoint_id)
        assert chk is not None
        assert chk.checkpoint_type == CheckpointType.GENESIS


def test_bootstrap_auto_checkpoints_when_enabled(db: DatabaseManager):
    """Verify that setting enable_auto_checkpoints=True schedules AUTO_SAVE_CHECKPOINT at bootstrap."""
    config = load_warehouse_config("warehouse_sim/config/default_warehouse.yaml")
    config.clock.enable_auto_checkpoints = True

    with db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name="default_warehouse",
            state_name="auto_chk_active",
            config=config,
            master_seed=42,
        )

        events = uow.states.get_events(state.id)
        event_types = {e.event_type for e in events}
        assert "AUTO_SAVE_CHECKPOINT" in event_types
        assert "PIO_WAVE_ARRIVAL" in event_types
        assert "SCHEDULER_TICK" in event_types


def test_bootstrap_persists_pio_config_json_and_genesis_snapshot(db: DatabaseManager):
    """Verify state.pio_config_json and exact_wave_cursor=0 are stored on active state and GENESIS checkpoint."""
    config = load_warehouse_config("warehouse_sim/config/default_warehouse.yaml")
    config.pio_generator = config.pio_generator.model_copy(
        update={
            "order_arrival_interval_s": 75.0,
            "auto_wave_batch_size": 4,
        }
    )

    with db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name="default_warehouse",
            state_name="pio_cfg_genesis",
            config=config,
            master_seed=42,
        )

        assert state.exact_wave_cursor == 0
        assert state.pio_config_json != "{}"
        parsed_active = PIOGeneratorConfig.model_validate_json(state.pio_config_json)
        assert parsed_active.order_arrival_interval_s == 75.0
        assert parsed_active.auto_wave_batch_size == 4
        assert parsed_active.auto_generate_pios is True

        genesis_ckpt = uow.states.get_checkpoint(state.genesis_checkpoint_id)
        assert genesis_ckpt is not None
        snapshot_state = uow.states.get_by_id(genesis_ckpt.snapshot_state_id)
        assert snapshot_state is not None
        assert snapshot_state.exact_wave_cursor == 0
        assert snapshot_state.pio_config_json == state.pio_config_json
        assert json.loads(snapshot_state.pio_config_json)["order_arrival_interval_s"] == 75.0


@pytest.mark.parametrize("mode", ["direct_field", "custom_options_init", "custom_options_post_load"])
def test_bootstrap_auto_generate_pios_false_omits_initial_wave(db: DatabaseManager, mode: str):
    """Verify disabling auto_generate_pios directly or via custom_options omits initial PIO_WAVE_ARRIVAL."""
    config = load_warehouse_config("warehouse_sim/config/default_warehouse.yaml")
    if mode == "direct_field":
        config.pio_generator = PIOGeneratorConfig(
            **{
                **config.pio_generator.model_dump(mode="python"),
                "auto_generate_pios": False,
            }
        )
    elif mode == "custom_options_init":
        dumped = config.pio_generator.model_dump(mode="python")
        dumped.pop("auto_generate_pios", None)
        dumped["custom_options"] = {"auto_generate_pios": False}
        config.pio_generator = PIOGeneratorConfig(**dumped)
    else:
        config.pio_generator.custom_options["auto_generate_pios"] = False

    with db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name=f"default_{mode}",
            state_name=f"disabled_{mode}",
            config=config,
            master_seed=42,
        )

        events = uow.states.get_events(state.id)
        event_types = {e.event_type for e in events}
        assert "PIO_WAVE_ARRIVAL" not in event_types
        assert "SCHEDULER_TICK" in event_types

        parsed = PIOGeneratorConfig.model_validate_json(state.pio_config_json)
        assert parsed.auto_generate_pios is False
        assert state.exact_wave_cursor == 0

        genesis_ckpt = uow.states.get_checkpoint(state.genesis_checkpoint_id)
        snapshot_state = uow.states.get_by_id(genesis_ckpt.snapshot_state_id)
        assert snapshot_state is not None
        assert PIOGeneratorConfig.model_validate_json(snapshot_state.pio_config_json).auto_generate_pios is False

