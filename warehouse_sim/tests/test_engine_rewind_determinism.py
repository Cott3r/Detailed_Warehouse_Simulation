"""Tests for SCPEngine checkpointing, rewind mechanics, retention pruning, and determinism."""

import pytest
from uuid import UUID

from warehouse_sim.src.config_schema import WarehouseConfig, load_warehouse_config
from warehouse_sim.src.database import DatabaseManager
from warehouse_sim.src.models import (
    CheckpointType,
    InvalidRewindTargetError,
    SimulationRunStatus,
)
from warehouse_sim.src.simulation.bootstrap import initialize_state_from_config
from warehouse_sim.src.simulation.engine import SCPEngine


@pytest.fixture
def test_db():
    """Provides a fresh SQLite in-memory test database."""
    db = DatabaseManager("sqlite:///:memory:")
    db.create_db_and_tables()
    return db


@pytest.fixture
def small_config():
    """Provides a minimal config with fast wave arrival and auto checkpoints."""
    cfg = load_warehouse_config("warehouse_sim/config/default_warehouse.yaml")
    cfg.pio_generator.order_arrival_interval_s = 60.0
    cfg.clock.scheduler_tick_interval_sim_s = 30.0
    cfg.clock.checkpoint_interval_sim_s = 50.0
    cfg.clock.max_retained_auto_checkpoints = 3
    return cfg


def test_checkpoint_creation_and_restoration(test_db, small_config):
    """Manual checkpoint creation records snapshot and revert_to_checkpoint restores exact state."""
    with test_db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name="default",
            state_name="test_manual_ckpt",
            config=small_config,
            master_seed=123,
        )
        state_id = state.id

    engine = SCPEngine(state_id, small_config, test_db)

    # Advance to t = 60.0
    engine.run_slice(60.0)
    assert round(engine.clock.sim_time, 6) == 60.0

    # Compute digest at t = 60.0
    with test_db.unit_of_work() as uow:
        digest_60 = uow.states.compute_state_digest(state_id)

    # Create manual checkpoint
    ckpt = engine.create_checkpoint("manual_t60", CheckpointType.MANUAL)
    assert ckpt.checkpoint_name == "manual_t60"
    assert ckpt.checkpoint_type == CheckpointType.MANUAL
    assert round(ckpt.sim_time, 6) == 60.0
    assert ckpt.state_digest == digest_60

    # Advance to t = 120.0
    engine.run_slice(120.0)
    assert round(engine.clock.sim_time, 6) == 120.0

    with test_db.unit_of_work() as uow:
        digest_120 = uow.states.compute_state_digest(state_id)
    assert digest_120 != digest_60

    # Revert to manual checkpoint at t = 60.0
    restored_state = engine.revert_to_checkpoint(ckpt.id)
    assert round(engine.clock.sim_time, 6) == 60.0
    assert round(restored_state.sim_time, 6) == 60.0

    with test_db.unit_of_work() as uow:
        reverted_digest = uow.states.compute_state_digest(state_id)
    assert reverted_digest == digest_60


def test_auto_save_retention_pruning(test_db, small_config):
    """Auto checkpoint retention limit prunes oldest AUTO checkpoints while preserving GENESIS and MANUAL."""
    small_config.clock.enable_auto_checkpoints = True
    small_config.clock.checkpoint_interval_sim_s = 20.0
    small_config.clock.max_retained_auto_checkpoints = 3

    with test_db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name="default",
            state_name="test_auto_prune",
            config=small_config,
            master_seed=42,
        )
        state_id = state.id

    engine = SCPEngine(state_id, small_config, test_db)

    # Create a manual checkpoint at t = 10.0
    engine.run_slice(10.0)
    manual_ckpt = engine.create_checkpoint("manual_early", CheckpointType.MANUAL)

    # Run up to t = 105.0. Auto saves scheduled at 20.0, 40.0, 60.0, 80.0, 100.0 (5 auto checkpoints)
    engine.run_slice(105.0)

    with test_db.unit_of_work() as uow:
        ckpts = uow.states.list_checkpoints(state_id)

    genesis_ckpts = [c for c in ckpts if c.checkpoint_type == CheckpointType.GENESIS]
    manual_ckpts = [c for c in ckpts if c.checkpoint_type == CheckpointType.MANUAL]
    auto_ckpts = [c for c in ckpts if c.checkpoint_type == CheckpointType.AUTO]

    # GENESIS must be preserved
    assert len(genesis_ckpts) == 1
    # MANUAL must be preserved
    assert len(manual_ckpts) == 1
    assert manual_ckpts[0].id == manual_ckpt.id

    # AUTO must be pruned to max_retained_auto_checkpoints (3)
    assert len(auto_ckpts) == 3
    # Kept auto checkpoints should be the most recent ones: 60, 80, 100
    auto_times = sorted([round(c.sim_time, 1) for c in auto_ckpts])
    assert auto_times == [60.0, 80.0, 100.0]


def test_rewind_bounds_and_shortcuts(test_db, small_config):
    """Rewind validates bounds and executes immediate fast shortcuts for current_time and genesis."""
    with test_db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name="default",
            state_name="test_rewind_bounds",
            config=small_config,
            master_seed=999,
        )
        state_id = state.id

    engine = SCPEngine(state_id, small_config, test_db)

    # Record genesis digest at t = 0.0
    with test_db.unit_of_work() as uow:
        genesis_digest = uow.states.compute_state_digest(state_id)

    # Advance to t = 100.0
    engine.run_slice(100.0)
    assert round(engine.clock.sim_time, 6) == 100.0

    # Bounds validation
    with pytest.raises(InvalidRewindTargetError):
        engine.rewind_to_time(-5.0)

    with pytest.raises(InvalidRewindTargetError):
        engine.rewind_to_time(200.0)

    # Shortcut: target == current_sim_time (no-op)
    st = engine.rewind_to_time(100.0)
    assert round(st.sim_time, 6) == 100.0
    assert round(engine.clock.sim_time, 6) == 100.0

    # Shortcut: target == 0.0 (genesis restart)
    st_gen = engine.rewind_to_time(0.0)
    assert round(st_gen.sim_time, 6) == 0.0
    assert round(engine.clock.sim_time, 6) == 0.0

    with test_db.unit_of_work() as uow:
        reset_digest = uow.states.compute_state_digest(state_id)
    assert reset_digest == genesis_digest


def test_cross_speed_determinism_identical_digests():
    """Verify cross-speed execution (e.g. 10x stepped vs 10,000x batched) produces bit-for-bit identical state digests."""
    config = load_warehouse_config("warehouse_sim/config/default_warehouse.yaml")
    config.pio_generator.order_arrival_interval_s = 60.0
    config.clock.scheduler_tick_interval_sim_s = 30.0
    config.clock.checkpoint_interval_sim_s = 120.0

    db_a = DatabaseManager("sqlite:///:memory:")
    db_a.create_db_and_tables()
    db_b = DatabaseManager("sqlite:///:memory:")
    db_b.create_db_and_tables()

    master_seed = 42

    with db_a.unit_of_work() as uow_a:
        state_a = initialize_state_from_config(
            uow=uow_a,
            profile_name="default",
            state_name="engine_a_stepped",
            config=config,
            master_seed=master_seed,
        )
        state_a_id = state_a.id

    with db_b.unit_of_work() as uow_b:
        state_b = initialize_state_from_config(
            uow=uow_b,
            profile_name="default",
            state_name="engine_b_batched",
            config=config,
            master_seed=master_seed,
        )
        state_b_id = state_b.id

    engine_a = SCPEngine(state_a_id, config, db_a)
    engine_b = SCPEngine(state_b_id, config, db_b)

    # Engine A runs in short 5.0-second increments up to t = 360.0 (simulating stepped execution)
    for step in range(5, 365, 5):
        engine_a.run_slice(float(step))
    assert round(engine_a.clock.sim_time, 6) == 360.0

    # Engine B runs in a single batched slice directly to t = 360.0 (simulating 10,000x execution)
    engine_b.run_slice(360.0)
    assert round(engine_b.clock.sim_time, 6) == 360.0

    # Verify bit-for-bit identical SHA-256 state digests
    with db_a.unit_of_work() as uow_a:
        digest_a = uow_a.states.compute_state_digest(state_a_id)
    with db_b.unit_of_work() as uow_b:
        digest_b = uow_b.states.compute_state_digest(state_b_id)

    assert digest_a == digest_b
    assert len(digest_a) == 64

    # Verify sequence counters match identically
    with db_a.unit_of_work() as uow_a, db_b.unit_of_work() as uow_b:
        st_a = uow_a.states.get_by_id(state_a_id)
        st_b = uow_b.states.get_by_id(state_b_id)
        assert st_a.next_entity_seq == st_b.next_entity_seq
        assert st_a.next_event_seq == st_b.next_event_seq


def test_arbitrary_timestamp_rewind_and_digest_preservation(test_db, small_config):
    """Rewinding to an arbitrary historical timestamp restores the nearest prior checkpoint and replays events to yield exact historical digest."""
    small_config.clock.checkpoint_interval_sim_s = 100.0
    small_config.pio_generator.order_arrival_interval_s = 60.0
    small_config.clock.scheduler_tick_interval_sim_s = 30.0

    with test_db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name="default",
            state_name="test_rewind_replay",
            config=small_config,
            master_seed=777,
        )
        state_id = state.id

    engine = SCPEngine(state_id, small_config, test_db)

    # Run to arbitrary intermediate target timestamp t = 250.0
    engine.run_slice(250.0)
    assert round(engine.clock.sim_time, 6) == 250.0

    with test_db.unit_of_work() as uow:
        target_digest = uow.states.compute_state_digest(state_id)

    # Continue running past intermediate target to t = 500.0
    engine.run_slice(500.0)
    assert round(engine.clock.sim_time, 6) == 500.0

    with test_db.unit_of_work() as uow:
        digest_500 = uow.states.compute_state_digest(state_id)
    assert digest_500 != target_digest

    # Rewind to target_sim_time = 250.0
    rewound_state = engine.rewind_to_time(250.0)
    assert round(engine.clock.sim_time, 6) == 250.0
    assert round(rewound_state.sim_time, 6) == 250.0

    with test_db.unit_of_work() as uow:
        replayed_digest = uow.states.compute_state_digest(state_id)

    assert replayed_digest == target_digest


def test_genesis_restart_digest_preservation(test_db, small_config):
    """Calling restart_from_genesis resets state to t=0.0 with bit-for-bit identical GENESIS digest."""
    small_config.pio_generator.order_arrival_interval_s = 60.0
    small_config.clock.scheduler_tick_interval_sim_s = 30.0

    with test_db.unit_of_work() as uow:
        state = initialize_state_from_config(
            uow=uow,
            profile_name="default",
            state_name="test_genesis_restart",
            config=small_config,
            master_seed=42,
        )
        state_id = state.id
        genesis_digest = uow.states.compute_state_digest(state_id)

    engine = SCPEngine(state_id, small_config, test_db)

    # Advance through multiple waves and scheduler ticks up to t = 600.0
    engine.run_slice(600.0)
    assert round(engine.clock.sim_time, 6) == 600.0

    with test_db.unit_of_work() as uow:
        digest_600 = uow.states.compute_state_digest(state_id)
    assert digest_600 != genesis_digest

    # Restart from genesis
    reset_state = engine.restart_from_genesis()
    assert round(engine.clock.sim_time, 6) == 0.0
    assert round(reset_state.sim_time, 6) == 0.0

    with test_db.unit_of_work() as uow:
        reset_digest = uow.states.compute_state_digest(state_id)

    assert reset_digest == genesis_digest
