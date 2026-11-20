"""Integration tests for SimulationManager branching, historical checkpoints, and extended statistics."""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest

from warehouse_sim.src.models import (
    CheckpointType,
    InvalidRewindTargetError,
    SimulationRunStatus,
)
from warehouse_sim.src.services.sim_service import (
    CheckpointNotFoundError,
    SimulationManager,
    SimulationStatisticsDTO,
    StateNotFoundError,
    WarehouseMetricsSnapshot,
)

CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "default_warehouse.yaml"


# =============================================================================
# Fixtures
# =============================================================================


@pytest.fixture
def temp_db_path(tmp_path: Path) -> Path:
    """Provides a fresh temporary SQLite database path."""
    return tmp_path / "test_sim_branching.db"


@pytest.fixture
def sim_manager(temp_db_path: Path):
    """Provides an initialized SimulationManager with clean teardown."""
    mgr = SimulationManager(db_url=temp_db_path)
    try:
        yield mgr
    finally:
        if mgr.is_running:
            mgr.pause()


@pytest.fixture
def loaded_manager(sim_manager: SimulationManager) -> SimulationManager:
    """Provides a SimulationManager with default config loaded and root state created."""
    sim_manager.load_config(CONFIG_PATH)
    sim_manager.create_state("default_warehouse", "root_run")
    return sim_manager


# =============================================================================
# 1. Internal Snapshot State Guards
# =============================================================================


class TestSnapshotStateGuards:
    def test_snapshot_state_rejected_across_service_queries(
        self, loaded_manager: SimulationManager
    ) -> None:
        loaded_manager.step(20.0)
        ckpt = loaded_manager.save_state("ckpt_20")
        snap_id = ckpt.snapshot_state_id
        orig_active_id = loaded_manager._active_state_id
        assert orig_active_id is not None

        with loaded_manager.db.unit_of_work() as uow:
            snap_row = uow.states.get_by_id(snap_id)
            assert snap_row is not None
            assert snap_row.is_checkpoint_snapshot is True

        visible_ids = {s.state_id for s in loaded_manager.list_states()}
        assert orig_active_id in visible_ids
        assert snap_id not in visible_ids

        with pytest.raises(StateNotFoundError):
            loaded_manager.resume_state(snap_id)

        with pytest.raises(StateNotFoundError):
            loaded_manager.get_snapshot(state_id=snap_id)

        with pytest.raises(StateNotFoundError):
            loaded_manager.get_timeline(state_id=snap_id)

        with pytest.raises(StateNotFoundError):
            loaded_manager.list_checkpoints(state_id=snap_id)

        with pytest.raises(StateNotFoundError):
            loaded_manager.get_metrics(state_id=snap_id)

        with pytest.raises(StateNotFoundError):
            loaded_manager.get_extended_statistics(state_id=snap_id)

        with pytest.raises(StateNotFoundError):
            loaded_manager.get_zone_detail("ZONE_1_HIGH_BAY", state_id=snap_id)

        with pytest.raises(StateNotFoundError):
            loaded_manager.get_order_timeline(state_id=snap_id)

        assert loaded_manager._active_state_id == orig_active_id
        assert loaded_manager.get_snapshot().state_id == orig_active_id


# =============================================================================
# 2. Historical Checkpointing
# =============================================================================


class TestHistoricalCheckpointing:
    def test_historical_save_state_preserves_live_state_and_records_telemetry(
        self, loaded_manager: SimulationManager
    ) -> None:
        initial_ckpts = loaded_manager.list_checkpoints()
        assert len(initial_ckpts) == 1
        genesis_ckpt = initial_ckpts[0]
        assert genesis_ckpt.checkpoint_type == CheckpointType.GENESIS
        assert genesis_ckpt.parent_checkpoint_id is None

        loaded_manager.step(60.0)
        live_metrics_before = loaded_manager.get_metrics()
        assert live_metrics_before.sim_time_s == 60.0
        digest_at_60 = live_metrics_before.state_digest

        hist_15 = loaded_manager.save_state(
            checkpoint_name="hist_15",
            target_sim_time=15.0,
        )
        assert hist_15.sim_time == 15.0
        assert hist_15.checkpoint_name == "hist_15"
        assert hist_15.checkpoint_type == CheckpointType.MANUAL
        assert hist_15.parent_checkpoint_id == genesis_ckpt.checkpoint_id

        # Live simulation state and digest must remain untouched at t=60.0
        live_metrics_after = loaded_manager.get_metrics()
        assert live_metrics_after.sim_time_s == 60.0
        assert live_metrics_after.state_digest == digest_at_60
        assert loaded_manager.get_snapshot().sim_time == 60.0

        # Timeline must carry both the marker and a TelemetrySample at 15.0
        timeline = loaded_manager.get_timeline()
        assert any(
            m.marker_type == "CHECKPOINT" and m.label == "hist_15" and m.sim_time == 15.0
            for m in timeline.markers
        )
        assert any(p.sim_time == 15.0 for p in timeline.series)

        with loaded_manager.db.unit_of_work() as uow:
            sample_15 = uow.replay.get_telemetry_sample_at(
                loaded_manager._active_state_id, 15.0
            )
            assert sample_15 is not None

        # create_checkpoint delegates cleanly and links parent_checkpoint_id to hist_15
        hist_30 = loaded_manager.create_checkpoint(
            checkpoint_name="hist_30",
            target_sim_time=30.0,
        )
        assert hist_30.sim_time == 30.0
        assert hist_30.parent_checkpoint_id == hist_15.checkpoint_id

        # Out-of-bounds historical targets raise InvalidRewindTargetError
        with pytest.raises(InvalidRewindTargetError):
            loaded_manager.save_state("bad_neg", target_sim_time=-1.0)

        with pytest.raises(InvalidRewindTargetError):
            loaded_manager.save_state("bad_future", target_sim_time=61.0)

    def test_save_state_on_non_active_state_leaves_active_untouched(
        self, loaded_manager: SimulationManager
    ) -> None:
        loaded_manager.step(40.0)
        state_a_id = loaded_manager._active_state_id
        assert state_a_id is not None

        state_b = loaded_manager.create_state("default_warehouse", "state_b")
        loaded_manager.step(10.0)
        assert loaded_manager._active_state_id == state_b.state_id

        ckpt_a_20 = loaded_manager.save_state(
            checkpoint_name="a_hist_20",
            target_sim_time=20.0,
            state_id=state_a_id,
        )
        assert ckpt_a_20.active_state_id == state_a_id
        assert ckpt_a_20.sim_time == 20.0
        assert ckpt_a_20.checkpoint_name == "a_hist_20"

        # Active state stays state_b at t=10.0
        assert loaded_manager._active_state_id == state_b.state_id
        assert loaded_manager.get_metrics().sim_time_s == 10.0
        assert any(
            c.checkpoint_id == ckpt_a_20.checkpoint_id
            for c in loaded_manager.list_checkpoints(state_a_id)
        )

        # Reject internal snapshot state_id
        with pytest.raises(StateNotFoundError):
            loaded_manager.save_state(
                checkpoint_name="invalid_snap",
                target_sim_time=5.0,
                state_id=ckpt_a_20.snapshot_state_id,
            )


# =============================================================================
# 3. Non-Destructive Branching From Checkpoints
# =============================================================================


class TestNonDestructiveBranchingFromCheckpoint:
    def test_branch_from_checkpoint_isolation_and_persistence(
        self, loaded_manager: SimulationManager, temp_db_path: Path
    ) -> None:
        orig_id = loaded_manager._active_state_id
        assert orig_id is not None
        orig_genesis_id = loaded_manager.list_checkpoints(orig_id)[0].checkpoint_id

        loaded_manager.trigger_pio_batch(
            count=2,
            avg_items_needed=2.0,
            avg_cases_per_item=8.0,
            planned_start_lead_time_s=0.0,
        )
        loaded_manager.step(40.0)
        ckpt_40 = loaded_manager.save_state("ckpt_40")

        # Advance original branch further to t=120.0
        loaded_manager.step(80.0)
        orig_metrics_120 = loaded_manager.get_metrics()
        assert orig_metrics_120.sim_time_s == 120.0
        orig_digest_120 = orig_metrics_120.state_digest
        orig_pios_120 = orig_metrics_120.pio_counts
        orig_ckpts_before = loaded_manager.list_checkpoints(orig_id)

        # Non-activating branch keeps original state active
        branch_inactive = loaded_manager.branch_from_checkpoint(
            ckpt_40.checkpoint_id,
            new_state_name="branch_inactive",
            activate=False,
        )
        assert loaded_manager._active_state_id == orig_id
        assert branch_inactive.parent_state_id == orig_id
        assert branch_inactive.parent_checkpoint_id == ckpt_40.checkpoint_id
        assert branch_inactive.status == SimulationRunStatus.PAUSED
        assert branch_inactive.sim_time == 40.0
        assert branch_inactive.state_digest == ckpt_40.state_digest

        # Activating branch switches manager and clears/rebuilds snapshot cache
        branch_a = loaded_manager.branch_from_checkpoint(
            ckpt_40.checkpoint_id,
            new_state_name="branch_A",
            activate=True,
        )
        assert loaded_manager._active_state_id == branch_a.state_id
        assert branch_a.parent_state_id == orig_id
        assert branch_a.parent_checkpoint_id == ckpt_40.checkpoint_id
        assert branch_a.genesis_checkpoint_id is not None
        assert branch_a.genesis_checkpoint_id != orig_genesis_id
        assert branch_a.status == SimulationRunStatus.PAUSED
        assert branch_a.sim_time == 40.0

        branch_ckpts = loaded_manager.list_checkpoints(branch_a.state_id)
        branch_genesis = [
            c for c in branch_ckpts if c.checkpoint_type == CheckpointType.GENESIS
        ]
        assert len(branch_genesis) == 1
        assert branch_genesis[0].checkpoint_id == branch_a.genesis_checkpoint_id

        cached_snap = loaded_manager.get_snapshot()
        assert cached_snap.state_id == branch_a.state_id
        assert cached_snap.sim_time == 40.0

        # Mutate branched state: add PIOs and step to t=90.0
        loaded_manager.trigger_pio_batch(count=3)
        loaded_manager.step(50.0)
        branch_metrics_90 = loaded_manager.get_metrics()
        assert branch_metrics_90.sim_time_s == 90.0
        assert branch_metrics_90.pio_counts.planned > orig_pios_120.planned

        # Replay snapshot at 20.0 and timeline on branch_A include cloned history + new branch data
        replay_20 = loaded_manager.get_snapshot(sim_time=20.0, mode="REPLAY")
        assert replay_20.state_id == branch_a.state_id
        assert replay_20.sim_time == 20.0
        assert replay_20.high_bay_zone.total_pallets > 0

        branch_timeline = loaded_manager.get_timeline()
        assert any(p.sim_time <= 40.0 for p in branch_timeline.series)
        assert any(p.sim_time > 40.0 for p in branch_timeline.series)
        assert branch_timeline.current_sim_time == 90.0
        assert any(m.label == "ckpt_40" for m in branch_timeline.markers)

        # Original state must remain completely untouched
        resumed_orig = loaded_manager.resume_state(orig_id)
        assert resumed_orig.sim_time == 120.0
        assert loaded_manager.get_metrics().state_digest == orig_digest_120
        assert loaded_manager.get_metrics().pio_counts == orig_pios_120
        assert loaded_manager.list_checkpoints(orig_id) == orig_ckpts_before

        # Fresh SimulationManager sees persisted lineage and branched state
        fresh_mgr = SimulationManager(db_url=temp_db_path)
        all_states = {s.state_id: s for s in fresh_mgr.list_states("default_warehouse")}
        assert set(all_states.keys()) == {
            orig_id,
            branch_inactive.state_id,
            branch_a.state_id,
        }
        assert all_states[branch_a.state_id].parent_state_id == orig_id
        assert all_states[branch_a.state_id].parent_checkpoint_id == ckpt_40.checkpoint_id
        assert (
            all_states[branch_a.state_id].genesis_checkpoint_id
            == branch_a.genesis_checkpoint_id
        )

        fresh_resumed = fresh_mgr.resume_state(branch_a.state_id)
        assert fresh_resumed.sim_time == 90.0
        assert fresh_mgr.get_snapshot().state_id == branch_a.state_id

    def test_branch_from_unknown_checkpoint_raises(
        self, loaded_manager: SimulationManager
    ) -> None:
        with pytest.raises(CheckpointNotFoundError):
            loaded_manager.branch_from_checkpoint(uuid4())


# =============================================================================
# 4. Branch At Arbitrary Timestamp & Running Auto-Pause
# =============================================================================


class TestBranchAtTimeAndConcurrency:
    def test_branch_at_time_paused_non_active_and_running_autopause(
        self, loaded_manager: SimulationManager
    ) -> None:
        orig_id = loaded_manager._active_state_id
        assert orig_id is not None

        loaded_manager.step(60.0)

        # 1. Branch at t=25.0 (strictly between GENESIS 0.0 and current 60.0) while PAUSED
        mid_branch = loaded_manager.branch_at_time(
            25.0,
            new_state_name="mid_branch",
            activate=True,
        )
        assert mid_branch.parent_state_id == orig_id
        assert mid_branch.parent_checkpoint_id is not None
        assert mid_branch.sim_time == 25.0
        assert mid_branch.status == SimulationRunStatus.PAUSED
        assert loaded_manager._active_state_id == mid_branch.state_id
        assert loaded_manager.get_metrics().state_id == mid_branch.state_id
        assert loaded_manager.get_snapshot().state_id == mid_branch.state_id

        # 2. Branch from non-active orig_id with activate=False leaves mid_branch active
        inactive_12 = loaded_manager.branch_at_time(
            12.0,
            new_state_name="from_orig_12",
            state_id=orig_id,
            activate=False,
        )
        assert inactive_12.parent_state_id == orig_id
        assert inactive_12.sim_time == 12.0
        assert loaded_manager._active_state_id == mid_branch.state_id
        assert loaded_manager.get_metrics().sim_time_s == 25.0

        # Branch from non-active orig_id with activate=True switches active state
        switched_18 = loaded_manager.branch_at_time(
            18.0,
            new_state_name="from_orig_18",
            state_id=orig_id,
            activate=True,
        )
        assert switched_18.parent_state_id == orig_id
        assert switched_18.sim_time == 18.0
        assert loaded_manager._active_state_id == switched_18.state_id

        # 3. Auto-pause without deadlock when RUNNING
        loaded_manager.resume_state(orig_id)
        loaded_manager.set_speed(200.0)
        loaded_manager.start()
        assert loaded_manager.is_running

        running_branch = loaded_manager.branch_at_time(
            25.0,
            new_state_name="running_branch_25",
            activate=True,
        )
        assert not loaded_manager.is_running
        assert running_branch.status == SimulationRunStatus.PAUSED
        assert running_branch.sim_time == 25.0
        assert running_branch.parent_state_id == orig_id
        assert loaded_manager._active_state_id == running_branch.state_id
        assert loaded_manager.get_metrics().state_id == running_branch.state_id

        # 4. Out-of-bounds and invalid state_id errors
        with pytest.raises(InvalidRewindTargetError):
            loaded_manager.branch_at_time(-2.0)

        with pytest.raises(InvalidRewindTargetError):
            loaded_manager.branch_at_time(500.0)

        with pytest.raises(StateNotFoundError):
            loaded_manager.branch_at_time(10.0, state_id=uuid4())


# =============================================================================
# 5. Extended Metrics & Combined Statistics Query
# =============================================================================


class TestExtendedMetricsAndStatisticsQuery:
    def test_metrics_snapshot_and_get_extended_statistics_parity(
        self, loaded_manager: SimulationManager
    ) -> None:
        orig_id = loaded_manager._active_state_id
        assert orig_id is not None

        loaded_manager.trigger_pio_batch(
            count=3,
            avg_items_needed=2.0,
            avg_cases_per_item=8.0,
            planned_start_lead_time_s=0.0,
        )
        loaded_manager.step(35.0)
        loaded_manager.save_state("ckpt_35")

        metrics = loaded_manager.get_metrics()
        assert len(metrics.high_bay_pallets_by_item) > 0
        assert sum(metrics.high_bay_pallets_by_item.values()) == metrics.high_bay_pallets_count
        assert sum(metrics.scp_reserve_cases_by_item.values()) == metrics.scp_reserve_cases_total
        assert metrics.active_repacking_stations >= 0
        assert metrics.active_tpos >= 0
        assert metrics.active_picking_stations >= 0

        # JSON roundtrip preserves all extended fields
        restored_metrics = WarehouseMetricsSnapshot.model_validate_json(
            metrics.model_dump_json()
        )
        assert restored_metrics == metrics

        # LIVE get_extended_statistics matches WarehouseMetricsSnapshot & snapshot
        live_stats = loaded_manager.get_extended_statistics()
        assert isinstance(live_stats, SimulationStatisticsDTO)
        assert live_stats.profile_name == "default_warehouse"
        assert live_stats.state_id == orig_id
        assert live_stats.mode == "LIVE"
        assert live_stats.sim_time == metrics.sim_time_s
        assert live_stats.current.high_bay_pallets_total == metrics.high_bay_pallets_count
        assert live_stats.current.high_bay_pallets_by_item == metrics.high_bay_pallets_by_item
        assert live_stats.current.scp_reserve_cases_total == metrics.scp_reserve_cases_total
        assert live_stats.current.scp_reserve_cases_by_item == metrics.scp_reserve_cases_by_item
        assert (
            live_stats.current.active_repacking_stations
            == metrics.active_repacking_stations
        )
        assert live_stats.current.active_tpos == metrics.active_tpos
        assert (
            live_stats.current.active_picking_stations
            == metrics.active_picking_stations
        )

        # REPLAY get_extended_statistics matches timeline point at sampled sim_time
        timeline = loaded_manager.get_timeline()
        assert len(timeline.series) >= 2
        sample_point = timeline.series[len(timeline.series) // 2]

        replay_stats = loaded_manager.get_extended_statistics(
            sim_time=sample_point.sim_time
        )
        assert replay_stats.mode == "REPLAY"
        assert replay_stats.sim_time == sample_point.sim_time
        assert (
            replay_stats.current.high_bay_pallets_total
            == sample_point.high_bay_pallets_total
        )
        assert (
            replay_stats.current.high_bay_pallets_by_item
            == sample_point.high_bay_pallets_by_item
        )
        assert (
            replay_stats.current.scp_reserve_cases_total
            == sample_point.scp_reserve_cases_total
        )
        assert (
            replay_stats.current.scp_reserve_cases_by_item
            == sample_point.scp_reserve_cases_by_item
        )
        assert (
            replay_stats.current.active_repacking_stations
            == sample_point.active_repacking_stations
        )
        assert replay_stats.current.active_tpos == sample_point.active_tpos
        assert (
            replay_stats.current.active_picking_stations
            == sample_point.active_picking_stations
        )

        # Non-active state query & negative sim_time guard
        other_state = loaded_manager.create_state("default_warehouse", "other_state")
        orig_stats = loaded_manager.get_extended_statistics(
            state_id=orig_id,
            sim_time=sample_point.sim_time,
        )
        assert orig_stats.state_id == orig_id
        assert orig_stats.current == replay_stats.current
        assert loaded_manager._active_state_id == other_state.state_id

        with pytest.raises(InvalidRewindTargetError):
            loaded_manager.get_extended_statistics(sim_time=-0.5)
