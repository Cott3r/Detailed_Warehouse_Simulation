"""Deterministic state bootstrapper for warehouse simulations."""

from __future__ import annotations

import hashlib
import json
from typing import Any, Optional
from uuid import UUID, uuid4, uuid5

from warehouse_sim.src.config_schema import WarehouseConfig
from warehouse_sim.src.database import UnitOfWork, _bulk_insert_chunked
from warehouse_sim.src.models import (
    CheckpointType,
    Item,
    LoadingAid,
    LoadingAidType,
    LoadingUnit,
    LoadingUnitCubature,
    LoadingUnitItem,
    LUStateType,
    MovementLog,
    OperatorType,
    PackagingVersion,
    RepackingStation,
    SimulationEventRecord,
    SimulationProfile,
    SimulationRunStatus,
    SimulationState,
    StationType,
    StorageArea,
    StorageAreaType,
)
from warehouse_sim.src.simulation.clock import EventType
from warehouse_sim.src.simulation.recorder import MovementRecorder


class StateBootstrapper:
    """Bootstraps a complete deterministic simulation state from a WarehouseConfig."""

    @classmethod
    def initialize_state_from_config(
        cls,
        uow: UnitOfWork,
        profile_name: str,
        state_name: str,
        config: WarehouseConfig,
        master_seed: Optional[int] = None,
        state_id: Optional[UUID] = None,
    ) -> SimulationState:
        """Initializes a new SimulationState in SQLite with all entities and a GENESIS checkpoint."""
        # a. Profile management
        profile = uow.profiles.get_by_name(profile_name)
        if not profile:
            yaml_str = config.to_persisted_yaml()
            config_hash = hashlib.sha256(yaml_str.encode("utf-8")).hexdigest()
            profile = SimulationProfile(
                profile_name=profile_name,
                config_yaml=yaml_str,
                config_hash=config_hash,
            )
            uow.profiles.save(profile)

        # b. Master seed
        seed = (
            master_seed
            if master_seed is not None
            else getattr(config, "master_seed", getattr(config.pio_generator, "random_seed", 42))
        )

        # c. PRNG initialization
        rng = uow.states.create_seeded_rng(seed)

        # d. SimulationState creation
        recorder = MovementRecorder()
        effective_auto = config.pio_generator.effective_auto_generate_pios()
        effective_pio_cfg = config.pio_generator
        pio_updates: dict[str, object] = {}
        if effective_auto != effective_pio_cfg.auto_generate_pios:
            pio_updates["auto_generate_pios"] = effective_auto
        if (
            "auto_generate_pios" in effective_pio_cfg.custom_options
            and effective_pio_cfg.custom_options["auto_generate_pios"] is not effective_auto
        ):
            pio_updates["custom_options"] = {
                **effective_pio_cfg.custom_options,
                "auto_generate_pios": effective_auto,
            }
        if pio_updates:
            effective_pio_cfg = effective_pio_cfg.model_copy(update=pio_updates)
        pio_config_json = json.dumps(effective_pio_cfg.model_dump(mode="json"), sort_keys=True)

        state_kwargs = dict(
            profile_id=profile.id,
            state_name=state_name,
            sim_time=0.0,
            speed_multiplier=config.clock.initial_speed_multiplier,
            status=SimulationRunStatus.INITIALIZED,
            master_seed=seed,
            rng_state_json=uow.states.export_rng_state(rng),
            pio_config_json=pio_config_json,
            exact_wave_cursor=0,
            next_entity_seq=1,
            next_event_seq=1,
            hours_of_supply=0.0,
        )
        if state_id is not None:
            state_kwargs["id"] = state_id

        state = SimulationState(**state_kwargs)
        uow.states.save(state)
        uow.session.flush()

        # e. Seed StorageAreas
        hb_id, _ = uow.states.generate_deterministic_id(state, "AREA")
        high_bay_area = StorageArea(
            id=hb_id,
            state_id=state.id,
            area_type=StorageAreaType.HIGH_BAY_RESERVE,
            name="High Bay Pallet Reserve",
            max_capacity_units=None,
            current_units_count=0,
            reserved_inbound_count=0,
        )
        uow.inventory.save_storage_area(high_bay_area)

        pr_id, _ = uow.states.generate_deterministic_id(state, "AREA")
        picking_reserve_area = StorageArea(
            id=pr_id,
            state_id=state.id,
            area_type=StorageAreaType.PICKING_RESERVE,
            name="Picking Reserve Tray Storage",
            max_capacity_units=config.storage.picking_reserve_max_trays,
            current_units_count=0,
            reserved_inbound_count=0,
        )
        uow.inventory.save_storage_area(picking_reserve_area)

        sb_id, _ = uow.states.generate_deterministic_id(state, "AREA")
        shipping_buffer_area = StorageArea(
            id=sb_id,
            state_id=state.id,
            area_type=StorageAreaType.SHIPPING_BUFFER,
            name="Shipping Pallet Buffer",
            max_capacity_units=None,
            current_units_count=0,
            reserved_inbound_count=0,
        )
        uow.inventory.save_storage_area(shipping_buffer_area)

        # f. Seed LoadingAids
        aid_map: dict[str, LoadingAid] = {}
        for aid_cfg in sorted(config.loading_aids, key=lambda a: a.code):
            aid_id, _ = uow.states.generate_deterministic_id(state, "LA")
            aid = LoadingAid(
                id=aid_id,
                state_id=state.id,
                code=aid_cfg.code,
                aid_type=LoadingAidType(aid_cfg.aid_type),
                tare_weight_kg=aid_cfg.tare_weight_kg,
                own_volume_m3=aid_cfg.own_volume_m3,
            )
            uow.inventory.save_loading_aid(aid)
            aid_map[aid_cfg.code] = aid

        pallet_aid = next(a for a in aid_map.values() if a.aid_type == LoadingAidType.PALLET)
        tray_aid = next(a for a in aid_map.values() if a.aid_type == LoadingAidType.TRAY)

        # g. Seed LoadingUnitCubatures
        cub_map: dict[str, LoadingUnitCubature] = {}
        for cub_cfg in sorted(config.cubatures, key=lambda c: c.name):
            cub_id, _ = uow.states.generate_deterministic_id(state, "CUB")
            parent_aid = aid_map[cub_cfg.loading_aid_code]
            cub = LoadingUnitCubature(
                id=cub_id,
                state_id=state.id,
                loading_aid_id=parent_aid.id,
                name=cub_cfg.name,
                max_base_area_m2=cub_cfg.max_base_area_m2,
                max_height_m=cub_cfg.max_height_m,
                max_total_volume_m3=cub_cfg.max_total_volume_m3,
                max_load_volume_m3=cub_cfg.max_load_volume_m3,
                max_weight_kg=cub_cfg.max_weight_kg,
            )
            uow.inventory.save_cubature(cub)
            cub_map[cub_cfg.name] = cub

        if config.pio_generator.target_outbound_cubature in cub_map:
            pallet_cubature = cub_map[config.pio_generator.target_outbound_cubature]
        else:
            pallet_cubature = next(c for c in cub_map.values() if c.loading_aid_id == pallet_aid.id)

        tray_cubature = next(c for c in cub_map.values() if c.loading_aid_id == tray_aid.id)

        # h. Seed RepackingStations
        for i in range(config.stations.repacking_robot.count):
            sta_id, _ = uow.states.generate_deterministic_id(state, "STA")
            st = RepackingStation(
                id=sta_id,
                state_id=state.id,
                station_code=f"RS-ROBOT-{i+1:02d}",
                operator_type=OperatorType.ROBOT,
                station_type=StationType.REPACKING,
                processing_time_per_unit_s=config.stations.repacking_robot.time_per_layer_s,
                is_busy=False,
                available_at_sim_time=0.0,
            )
            uow.stations.save_station(st)

        for i in range(config.stations.repacking_worker.count):
            sta_id, _ = uow.states.generate_deterministic_id(state, "STA")
            st = RepackingStation(
                id=sta_id,
                state_id=state.id,
                station_code=f"RS-WORKER-{i+1:02d}",
                operator_type=OperatorType.WORKER,
                station_type=StationType.REPACKING,
                processing_time_per_unit_s=config.stations.repacking_worker.time_per_layer_s,
                is_busy=False,
                available_at_sim_time=0.0,
            )
            uow.stations.save_station(st)

        for i in range(config.stations.picking_robot.count):
            sta_id, _ = uow.states.generate_deterministic_id(state, "STA")
            st = RepackingStation(
                id=sta_id,
                state_id=state.id,
                station_code=f"PS-ROBOT-{i+1:02d}",
                operator_type=OperatorType.ROBOT,
                station_type=StationType.PICKING,
                processing_time_per_unit_s=config.stations.picking_robot.time_per_case_s,
                is_busy=False,
                available_at_sim_time=0.0,
            )
            uow.stations.save_station(st)

        # i. Seed Items & PackagingVersions (deterministic IDs + chunked bulk inserts)
        seq = state.next_entity_seq

        def _alloc_id(prefix: str) -> tuple[UUID, int]:
            nonlocal seq
            cur_seq = seq
            seq += 1
            return uuid5(state.id, f"{prefix}:{cur_seq}"), cur_seq

        sorted_items = sorted(config.items, key=lambda it: it.item_number)
        item_rows: list[dict[str, Any]] = []
        pkv_rows: list[dict[str, Any]] = []
        item_seed_meta: dict[str, tuple[UUID, Optional[UUID], Any]] = {}

        for item_cfg in sorted_items:
            item_id, _ = _alloc_id("ITM")
            default_pkv_id: Optional[UUID] = None
            default_pkv_cfg: Any = None

            for version_cfg in sorted(item_cfg.packaging_versions, key=lambda v: v.version_code):
                # Pallet robot compatibility rule (Phase 3 Decision 2):
                # PackagingVersion column is bool. If YAML has null/None -> coerce to True
                if version_cfg.robot_depalletizable is None:
                    robot_depalletizable = True
                else:
                    robot_depalletizable = bool(version_cfg.robot_depalletizable)

                pkv_id, _ = _alloc_id("PKV")
                pkv_rows.append({
                    "id": pkv_id,
                    "state_id": state.id,
                    "item_id": item_id,
                    "version_code": version_cfg.version_code,
                    "layers_per_pallet": version_cfg.layers_per_pallet,
                    "cases_per_layer": version_cfg.cases_per_layer,
                    "cases_per_pallet": version_cfg.layers_per_pallet * version_cfg.cases_per_layer,
                    "case_length_m": version_cfg.case_length_m,
                    "case_width_m": version_cfg.case_width_m,
                    "case_height_m": version_cfg.case_height_m,
                    "case_volume_m3": version_cfg.case_volume_m3,
                    "robot_depalletizable": robot_depalletizable,
                    "robot_palletizable": version_cfg.robot_palletizable,
                })

                if version_cfg.version_code == item_cfg.default_pkv_code:
                    default_pkv_id = pkv_id
                    default_pkv_cfg = version_cfg

            item_rows.append({
                "id": item_id,
                "state_id": state.id,
                "item_number": item_cfg.item_number,
                "name": item_cfg.name,
                "description": None,
                "weight_kg_per_case": item_cfg.weight_kg_per_case,
                "abc_class": item_cfg.abc_class,
                "default_pkv_id": default_pkv_id,
            })
            item_seed_meta[item_cfg.item_number] = (item_id, default_pkv_id, default_pkv_cfg)

        # j. Seed Initial Inventory (deterministic IDs + RNG parity + chunked bulk inserts)
        total_initial_pallets = 0
        total_initial_trays = 0
        lu_rows: list[dict[str, Any]] = []
        lui_rows: list[dict[str, Any]] = []
        ml_rows: list[dict[str, Any]] = []

        # HIGH_BAY_RESERVE
        hb_area_val = StorageAreaType.HIGH_BAY_RESERVE.value
        for item_cfg in sorted_items:
            item_id, default_pkv_id, default_pkv_cfg = item_seed_meta[item_cfg.item_number]
            if default_pkv_cfg is None or default_pkv_id is None:
                raise KeyError(item_cfg.default_pkv_code)
            cases_per_pallet = default_pkv_cfg.layers_per_pallet * default_pkv_cfg.cases_per_layer
            layers_per_pallet = float(default_pkv_cfg.layers_per_pallet)
            load_vol = round(cases_per_pallet * default_pkv_cfg.case_volume_m3, 6)
            total_vol = round(pallet_aid.own_volume_m3 + load_vol, 6)

            for _ in range(item_cfg.initial_high_bay_pallets):
                # Pallet robot compatibility (Phase 3 Decision 2):
                if default_pkv_cfg.robot_depalletizable is False:
                    is_robot_compatible = False
                elif default_pkv_cfg.robot_depalletizable is True:
                    is_robot_compatible = True
                else:  # None
                    is_robot_compatible = bool(rng.random() < config.stations.global_robot_compatibility_rate)

                pal_id, pal_seq = _alloc_id("PAL")
                barcode = f"PAL-{pal_seq:06d}"
                lu_rows.append({
                    "id": pal_id,
                    "state_id": state.id,
                    "lu_barcode": barcode,
                    "loading_aid_id": pallet_aid.id,
                    "cubature_id": pallet_cubature.id,
                    "current_area_type": StorageAreaType.HIGH_BAY_RESERVE,
                    "current_station_id": None,
                    "in_transit_tpo_id": None,
                    "is_homogeneous": True,
                    "is_robot_compatible": is_robot_compatible,
                    "current_load_volume_m3": load_vol,
                    "current_total_volume_m3": total_vol,
                    "allocated_to_order_id": None,
                })

                lui_id, _ = _alloc_id("LUI")
                lui_rows.append({
                    "id": lui_id,
                    "state_id": state.id,
                    "lu_id": pal_id,
                    "item_id": item_id,
                    "pkv_id": default_pkv_id,
                    "case_quantity": cases_per_pallet,
                    "layer_quantity": layers_per_pallet,
                })
                ml_rows.append({
                    "id": uuid4(),
                    "profile_id": profile.id,
                    "state_id": state.id,
                    "lu_id": pal_id,
                    "lu_barcode": barcode,
                    "loading_aid_type": LoadingAidType.PALLET,
                    "item_id": item_id,
                    "item_number": item_cfg.item_number,
                    "pkv_code": default_pkv_cfg.version_code,
                    "quantity_cases": cases_per_pallet,
                    "quantity_layers": layers_per_pallet,
                    "is_full_pallet": True,
                    "is_homogeneous": True,
                    "is_robot_compatible": is_robot_compatible,
                    "state_type": LUStateType.IN_STORAGE,
                    "location_or_source": hb_area_val,
                    "target_location": None,
                    "corridor_id": None,
                    "enter_sim_time": 0.0,
                    "exit_sim_time": None,
                    "order_id": None,
                    "order_number": None,
                    "lane_index": None,
                })
                total_initial_pallets += 1

        # PICKING_RESERVE
        pr_area_val = StorageAreaType.PICKING_RESERVE.value
        for item_cfg in sorted_items:
            item_id, default_pkv_id, default_pkv_cfg = item_seed_meta[item_cfg.item_number]
            if default_pkv_cfg is None or default_pkv_id is None:
                raise KeyError(item_cfg.default_pkv_code)
            load_vol = round(1 * default_pkv_cfg.case_volume_m3, 6)
            total_vol = round(tray_aid.own_volume_m3 + load_vol, 6)
            layer_qty = round(1.0 / default_pkv_cfg.cases_per_layer, 6) if default_pkv_cfg.cases_per_layer else 0.0

            for _ in range(item_cfg.initial_picking_reserve_cases):
                try_id, try_seq = _alloc_id("TRY")
                barcode = f"TRY-{try_seq:06d}"
                lu_rows.append({
                    "id": try_id,
                    "state_id": state.id,
                    "lu_barcode": barcode,
                    "loading_aid_id": tray_aid.id,
                    "cubature_id": tray_cubature.id,
                    "current_area_type": StorageAreaType.PICKING_RESERVE,
                    "current_station_id": None,
                    "in_transit_tpo_id": None,
                    "is_homogeneous": True,
                    "is_robot_compatible": True,
                    "current_load_volume_m3": load_vol,
                    "current_total_volume_m3": total_vol,
                    "allocated_to_order_id": None,
                })

                lui_id, _ = _alloc_id("LUI")
                lui_rows.append({
                    "id": lui_id,
                    "state_id": state.id,
                    "lu_id": try_id,
                    "item_id": item_id,
                    "pkv_id": default_pkv_id,
                    "case_quantity": 1,
                    "layer_quantity": layer_qty,
                })
                ml_rows.append({
                    "id": uuid4(),
                    "profile_id": profile.id,
                    "state_id": state.id,
                    "lu_id": try_id,
                    "lu_barcode": barcode,
                    "loading_aid_type": LoadingAidType.TRAY,
                    "item_id": item_id,
                    "item_number": item_cfg.item_number,
                    "pkv_code": default_pkv_cfg.version_code,
                    "quantity_cases": 1,
                    "quantity_layers": layer_qty,
                    "is_full_pallet": False,
                    "is_homogeneous": True,
                    "is_robot_compatible": True,
                    "state_type": LUStateType.IN_STORAGE,
                    "location_or_source": pr_area_val,
                    "target_location": None,
                    "corridor_id": None,
                    "enter_sim_time": 0.0,
                    "exit_sim_time": None,
                    "order_id": None,
                    "order_number": None,
                    "lane_index": None,
                })
                total_initial_trays += 1

        state.next_entity_seq = seq
        _bulk_insert_chunked(uow.session, Item, item_rows)
        _bulk_insert_chunked(uow.session, PackagingVersion, pkv_rows)
        _bulk_insert_chunked(uow.session, LoadingUnit, lu_rows)
        _bulk_insert_chunked(uow.session, LoadingUnitItem, lui_rows)
        _bulk_insert_chunked(uow.session, MovementLog, ml_rows)
        uow.session.flush()

        # k. Update StorageArea.current_units_count
        high_bay_area.current_units_count = total_initial_pallets
        picking_reserve_area.current_units_count = total_initial_trays
        picking_reserve_area.reserved_inbound_count = 0
        uow.inventory.save_storage_area(high_bay_area)
        uow.inventory.save_storage_area(picking_reserve_area)

        # l. Initial Scheduled Events persisted in SimulationEventRecord
        if effective_auto:
            seq = uow.states.next_event_sequence_id(state)
            ev = SimulationEventRecord(
                state_id=state.id,
                sequence_id=seq,
                sim_time=0.0,
                priority=10,
                event_type=EventType.PIO_WAVE_ARRIVAL.value,
                payload_json=json.dumps({"source": "bootstrap"}),
            )
            uow.states.save_event(ev)

        seq = uow.states.next_event_sequence_id(state)
        ev = SimulationEventRecord(
            state_id=state.id,
            sequence_id=seq,
            sim_time=round(config.clock.scheduler_tick_interval_sim_s, 6),
            priority=50,
            event_type=EventType.SCHEDULER_TICK.value,
            payload_json=json.dumps({"interval_s": config.clock.scheduler_tick_interval_sim_s}),
        )
        uow.states.save_event(ev)

        if config.clock.enable_auto_checkpoints:
            seq = uow.states.next_event_sequence_id(state)
            ev = SimulationEventRecord(
                state_id=state.id,
                sequence_id=seq,
                sim_time=round(config.clock.checkpoint_interval_sim_s, 6),
                priority=90,
                event_type=EventType.AUTO_SAVE_CHECKPOINT.value,
                payload_json=json.dumps({"interval_s": config.clock.checkpoint_interval_sim_s}),
            )
            uow.states.save_event(ev)

        # m. Update state RNG & initial Hours of Supply
        state.rng_state_json = uow.states.export_rng_state(rng)
        hourly_demand = (
            (3600.0 / config.pio_generator.order_arrival_interval_s)
            * config.pio_generator.avg_items_needed_per_order
            * config.pio_generator.avg_cases_per_item
        )
        if total_initial_trays > 0 and hourly_demand > 0:
            state.hours_of_supply = round(total_initial_trays / max(1.0, hourly_demand), 6)
        else:
            state.hours_of_supply = 0.0

        uow.states.save(state)
        uow.session.flush()

        recorder.record_telemetry_sample(uow, state, 0.0)

        # n. Create t = 0.0 GENESIS Checkpoint
        genesis_checkpoint = uow.states.create_checkpoint(state.id, "GENESIS", CheckpointType.GENESIS)
        state.genesis_checkpoint_id = genesis_checkpoint.id
        uow.states.save(state)
        uow.session.flush()

        return state


def initialize_state_from_config(
    uow: UnitOfWork,
    profile_name: str,
    state_name: str,
    config: WarehouseConfig,
    master_seed: Optional[int] = None,
    state_id: Optional[UUID] = None,
) -> SimulationState:
    """Convenience wrapper for StateBootstrapper.initialize_state_from_config."""
    return StateBootstrapper.initialize_state_from_config(
        uow=uow,
        profile_name=profile_name,
        state_name=state_name,
        config=config,
        master_seed=master_seed,
        state_id=state_id,
    )
