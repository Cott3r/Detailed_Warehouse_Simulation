"""Scalability & determinism tests for 10,000-SKU SCPEngine, SCPScheduler, and PickingOrderGenerator."""

from __future__ import annotations

import time
from pathlib import Path
from uuid import UUID, uuid4

from sqlmodel import func, select

from warehouse_sim.src.config_schema import load_warehouse_config
from warehouse_sim.src.database import DatabaseManager
from warehouse_sim.src.generators.pio_generator import PickingOrderGenerator
from warehouse_sim.src.models import (
    CheckpointType,
    Item,
    PackagingVersion,
    PickingOrder,
    PickingOrderLine,
    RepackingOrder,
    TransportOrder,
)
from warehouse_sim.src.simulation.bootstrap import StateBootstrapper
from warehouse_sim.src.simulation.engine import SCPEngine
from warehouse_sim.src.simulation.recorder import WS_FRAME_BUDGET_BYTES, MovementRecorder

CONFIG_10K_PATH = "warehouse_sim/config/warehouse_10000_skus.yaml"
DEFAULT_CONFIG_PATH = "warehouse_sim/config/default_warehouse.yaml"


def test_10k_engine_run_slice_performance_determinism_and_ws_budget(tmp_path: Path) -> None:
    """Verify 10k-SKU stepping completes <5.0s, keeps exact digest determinism, and stays <64 KB WS."""
    config = load_warehouse_config(CONFIG_10K_PATH)
    fixed_state_id = UUID("b0000000-0000-0000-0000-000000002026")

    # Run 1: Single batched run_slice(60.0)
    db1 = DatabaseManager(f"sqlite:///{tmp_path / 'engine_10k_run1.db'}")
    db1.create_db_and_tables()
    with db1.unit_of_work() as uow:
        StateBootstrapper.initialize_state_from_config(
            uow=uow,
            profile_name="warehouse_10000_skus",
            state_name="run1_10k",
            config=config,
            master_seed=2026,
            state_id=fixed_state_id,
        )

    engine1 = SCPEngine(state_id=fixed_state_id, config=config, db=db1)
    t0 = time.perf_counter()
    summary1 = engine1.run_slice(60.0)
    elapsed_run1 = time.perf_counter() - t0

    assert elapsed_run1 < 5.0, f"10k run_slice(60.0) took {elapsed_run1:.3f}s (expected < 5.0s)"
    assert summary1.target_sim_time == 60.0
    assert summary1.events_processed > 0

    # Verify generator & ABC probability caches stayed warm across waves (t=0, 30, 60)
    assert len(engine1.generator._catalog_cache) == 1
    assert len(engine1.generator._validated_cubature_keys) == 1
    assert len(getattr(engine1.generator.strategy, "_item_probs_cache", {})) == 1

    with db1.unit_of_work() as uow:
        digest1 = uow.states.compute_state_digest(fixed_state_id)
        assert len(digest1) == 64

        pios1 = uow.orders.get_picking_orders(fixed_state_id)
        rpos1 = uow.orders.get_repacking_orders(fixed_state_id)
        tpos1 = uow.orders.get_transport_orders(fixed_state_id)

        assert len(pios1) >= 3  # Waves at t=0, t=30, t=60
        assert len(rpos1) > 0
        assert len(tpos1) > 0

        # Verify PIO lines span A/B/C weighted SKUs (with A strongly favored)
        abc_counts: dict[str, int] = {"A": 0, "B": 0, "C": 0}
        line_rows = uow.session.exec(
            select(Item.abc_class)
            .join(PickingOrderLine, PickingOrderLine.item_id == Item.id)
            .where(PickingOrderLine.state_id == fixed_state_id)
        ).all()
        for abc_cls in line_rows:
            key = (abc_cls or "C").upper().strip()
            abc_counts[key] = abc_counts.get(key, 0) + 1
        assert sum(abc_counts.values()) > 0
        assert abc_counts["A"] > abc_counts["C"]

        # Verify < 64 KB WebSocket snapshot reconstruction (LIVE & REPLAY) after 60s of material flow
        recorder = MovementRecorder()
        for mode in ("LIVE", "REPLAY"):
            snapshot = recorder.reconstruct_snapshot_at(
                uow,
                fixed_state_id,
                target_sim_time=60.0,
                mode=mode,
            )
            payload_bytes = len(snapshot.model_dump_json().encode("utf-8"))
            assert payload_bytes < WS_FRAME_BUDGET_BYTES, (
                f"10k {mode} snapshot at t=60s was {payload_bytes} bytes (>= {WS_FRAME_BUDGET_BYTES})"
            )
            assert snapshot.high_bay_zone.active_sku_count == 10_000
            assert snapshot.high_bay_zone.is_truncated is True
            assert snapshot.extended_statistics is not None

    # Run 2: Independent DB & incremental slices (15s -> 30s -> 45s -> 60s) with identical seed
    db2 = DatabaseManager(f"sqlite:///{tmp_path / 'engine_10k_run2.db'}")
    db2.create_db_and_tables()
    with db2.unit_of_work() as uow:
        StateBootstrapper.initialize_state_from_config(
            uow=uow,
            profile_name="warehouse_10000_skus",
            state_name="run2_10k",
            config=config,
            master_seed=2026,
            state_id=fixed_state_id,
        )

    engine2 = SCPEngine(state_id=fixed_state_id, config=config, db=db2)
    for target_t in (15.0, 30.0, 45.0, 60.0):
        engine2.run_slice(target_t)

    with db2.unit_of_work() as uow:
        digest2 = uow.states.compute_state_digest(fixed_state_id)
        pios2_count = uow.session.exec(
            select(func.count()).select_from(PickingOrder).where(PickingOrder.state_id == fixed_state_id)
        ).one()
        rpos2_count = uow.session.exec(
            select(func.count()).select_from(RepackingOrder).where(RepackingOrder.state_id == fixed_state_id)
        ).one()
        tpos2_count = uow.session.exec(
            select(func.count()).select_from(TransportOrder).where(TransportOrder.state_id == fixed_state_id)
        ).one()

    assert digest1 == digest2
    assert len(pios1) == pios2_count
    assert len(rpos1) == rpos2_count
    assert len(tpos1) == tpos2_count


def test_pio_generator_cache_parity_and_staleness_invalidation(tmp_path: Path) -> None:
    """Verify cached multi-wave PCG64 parity matches uncached generators and invalidates on Item mutation."""
    config = load_warehouse_config(CONFIG_10K_PATH)
    fixed_state_id = UUID("c0000000-0000-0000-0000-000000002026")

    db_cached = DatabaseManager(f"sqlite:///{tmp_path / 'pio_cached.db'}")
    db_cached.create_db_and_tables()
    db_uncached = DatabaseManager(f"sqlite:///{tmp_path / 'pio_uncached.db'}")
    db_uncached.create_db_and_tables()

    with db_cached.unit_of_work() as uow:
        StateBootstrapper.initialize_state_from_config(
            uow=uow,
            profile_name="warehouse_10000_skus",
            state_name="cached",
            config=config,
            master_seed=2026,
            state_id=fixed_state_id,
        )

    with db_uncached.unit_of_work() as uow:
        StateBootstrapper.initialize_state_from_config(
            uow=uow,
            profile_name="warehouse_10000_skus",
            state_name="uncached",
            config=config,
            master_seed=2026,
            state_id=fixed_state_id,
        )

    cached_gen = PickingOrderGenerator(config.pio_generator)
    cached_waves = []
    uncached_waves = []
    for _ in range(3):
        with db_cached.unit_of_work() as uow:
            orders = cached_gen.generate_and_persist(uow, fixed_state_id, config)
            cached_waves.append(
                [
                    (
                        o.id,
                        o.pio_number,
                        [(l.id, l.item_id, l.pkv_id, l.cases_required) for l in o.lines],
                    )
                    for o in orders
                ]
            )
        with db_uncached.unit_of_work() as uow:
            fresh_gen = PickingOrderGenerator(config.pio_generator)
            orders = fresh_gen.generate_and_persist(uow, fixed_state_id, config)
            uncached_waves.append(
                [
                    (
                        o.id,
                        o.pio_number,
                        [(l.id, l.item_id, l.pkv_id, l.cases_required) for l in o.lines],
                    )
                    for o in orders
                ]
            )

    assert cached_waves == uncached_waves
    assert len(cached_gen._catalog_cache) == 1

    # Add a new Item + PKV row and verify staleness check detects updated item_count automatically
    with db_cached.unit_of_work() as uow:
        state = uow.states.get_by_id(fixed_state_id)
        assert state is not None
        new_item_id = uuid4()
        new_pkv_id = uuid4()
        uow.session.add(
            Item(
                id=new_item_id,
                state_id=fixed_state_id,
                item_number="SKU-EXTRA-10001",
                name="Extra SKU",
                weight_kg_per_case=5.0,
                abc_class="A",
                default_pkv_id=new_pkv_id,
            )
        )
        uow.session.add(
            PackagingVersion(
                id=new_pkv_id,
                state_id=fixed_state_id,
                item_id=new_item_id,
                version_code="PKV-01",
                layers_per_pallet=5,
                cases_per_layer=8,
                cases_per_pallet=40,
                case_length_m=0.3,
                case_width_m=0.2,
                case_height_m=0.2,
                case_volume_m3=0.012,
            )
        )
        uow.session.flush()
        ctx = cached_gen.build_context(uow.session, state, config)
        assert len(ctx.available_items) == 10_001
        assert ctx.context_validated is False


def test_batched_run_slice_auto_checkpoint_flush_and_rebuild_invalidation(tmp_path: Path) -> None:
    """Verify AUTO_SAVE_CHECKPOINT inside batched run_slice() flushes mutations and rebuild clears caches."""
    config = load_warehouse_config(DEFAULT_CONFIG_PATH)
    config = config.model_copy(
        update={
            "clock": config.clock.model_copy(
                update={
                    "enable_auto_checkpoints": True,
                    "checkpoint_interval_sim_s": 25.0,
                }
            )
        }
    )
    fixed_state_id = UUID("d0000000-0000-0000-0000-000000002026")

    db1 = DatabaseManager(f"sqlite:///{tmp_path / 'auto_ckpt_batched.db'}")
    db1.create_db_and_tables()
    db2 = DatabaseManager(f"sqlite:///{tmp_path / 'auto_ckpt_stepped.db'}")
    db2.create_db_and_tables()

    for db in (db1, db2):
        with db.unit_of_work() as uow:
            StateBootstrapper.initialize_state_from_config(
                uow=uow,
                profile_name="default_warehouse",
                state_name="auto_ckpt",
                config=config,
                master_seed=42,
                state_id=fixed_state_id,
            )

    eng1 = SCPEngine(state_id=fixed_state_id, config=config, db=db1)
    eng1.run_slice(60.0)

    eng2 = SCPEngine(state_id=fixed_state_id, config=config, db=db2)
    for t in (10.0, 25.0, 40.0, 50.0, 60.0):
        eng2.run_slice(t)

    with db1.unit_of_work() as uow1, db2.unit_of_work() as uow2:
        assert uow1.states.compute_state_digest(fixed_state_id) == uow2.states.compute_state_digest(
            fixed_state_id
        )
        ckpts1 = uow1.states.list_checkpoints(fixed_state_id)
        auto_ckpts = [c for c in ckpts1 if c.checkpoint_type == CheckpointType.AUTO]
        assert [c.sim_time for c in auto_ckpts] == [25.0, 50.0]

        genesis = next(c for c in ckpts1 if c.checkpoint_type == CheckpointType.GENESIS)

    # Verify revert_to_checkpoint invalidates prior generator cache cleanly
    old_gen = eng1.generator
    assert len(old_gen._catalog_cache) >= 1
    eng1.revert_to_checkpoint(genesis.id)
    assert len(old_gen._catalog_cache) == 0
    assert eng1.generator is not old_gen
