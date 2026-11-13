"""Service-level integration tests for SimulationManager snapshot, timeline, and runtime PIO overrides."""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest

from warehouse_sim.src.models import CheckpointType, OrderStatus
from warehouse_sim.src.services.sim_service import (
    SimulationManager,
    StateNotFoundError,
)
from warehouse_sim.src.simulation.recorder import (
    CorridorId,
    TimelineEventMarker,
    TimelinePoint,
    TimelineResponse,
    WarehouseSnapshotPayload,
)

CONFIG_PATH = Path("warehouse_sim/config/default_warehouse.yaml").resolve()


# =============================================================================
# Fixtures
# =============================================================================


@pytest.fixture
def temp_db_path(tmp_path: Path) -> Path:
    """Provides a fresh temporary SQLite database path."""
    return tmp_path / "test_sim_recorder.db"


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
    """Provides a SimulationManager with default config loaded and state created."""
    sim_manager.load_config(CONFIG_PATH)
    sim_manager.create_state("default_warehouse", "test_recorder_state")
    return sim_manager


# =============================================================================
# Test Suite
# =============================================================================


class TestSimulationManagerRecorderIntegration:
    """Tests snapshot reconstruction, timeline responses, and runtime PIO parameter overrides."""

    def test_simulation_manager_get_snapshot_live_and_replay(self, loaded_manager: SimulationManager) -> None:
        """Verifies get_snapshot() returns cached live snapshot and historical replay snapshot."""
        mgr = loaded_manager

        # Initial live snapshot at T=0.0
        snap_0 = mgr.get_snapshot()
        assert isinstance(snap_0, WarehouseSnapshotPayload)
        assert snap_0.sim_time == 0.0
        assert snap_0.mode == "LIVE"
        assert snap_0.high_bay_zone.total_pallets > 0
        assert snap_0.scp_reserve_zone is not None
        assert len(snap_0.corridors) == 5

        # Step simulation forward to T=30.0
        mgr.step(10.0)
        mgr.step(20.0)

        # Retrieve live snapshot from cache
        live_snap = mgr.get_snapshot()
        assert live_snap.sim_time == 30.0
        assert live_snap.mode == "LIVE"
        assert live_snap.state_id == mgr._active_state_id
        # Confirm cached instance identity
        assert mgr._cached_snapshot is live_snap

        # Verify zones, stations, and corridor payload integrity
        assert live_snap.high_bay_zone.total_pallets >= 0
        assert live_snap.repacking_stations is not None
        assert live_snap.picking_stations is not None
        assert live_snap.shipping_buffer_zone is not None
        assert len(live_snap.corridors) == 5
        corridor_names = {c.value if hasattr(c, "value") else str(c) for c in live_snap.corridors.keys()}
        assert "CORRIDOR_A_FORWARD" in corridor_names
        assert "CORRIDOR_B" in corridor_names
        assert "CORRIDOR_C" in corridor_names
        assert "CORRIDOR_D" in corridor_names
        assert "CORRIDOR_A_RETURN" in corridor_names

        # Retrieve replay snapshot at historical timestamp T=10.0
        replay_snap = mgr.get_snapshot(sim_time=10.0, mode="REPLAY")
        assert isinstance(replay_snap, WarehouseSnapshotPayload)
        assert replay_snap.sim_time == 10.0
        assert replay_snap.mode == "REPLAY"
        assert replay_snap.state_id == mgr._active_state_id

        # Verify live cached snapshot was not overwritten by replay query
        assert mgr._cached_snapshot.sim_time == 30.0
        assert mgr._cached_snapshot.mode == "LIVE"

    def test_simulation_manager_get_timeline(self, loaded_manager: SimulationManager) -> None:
        """Verifies get_timeline() returns valid series data, bounds, and checkpoint event markers."""
        mgr = loaded_manager

        # Advance simulation across multiple intervals
        mgr.step(10.0)
        mgr.save_state("MID-RUN-CKPT")
        mgr.step(20.0)
        mgr.step(20.0)

        timeline = mgr.get_timeline(max_points=100)
        assert isinstance(timeline, TimelineResponse)
        assert timeline.state_id == mgr._active_state_id
        assert timeline.min_sim_time <= timeline.current_sim_time
        assert timeline.current_sim_time == 50.0
        assert timeline.max_trays > 0
        assert timeline.target_hours_of_supply > 0.0

        # Verify series data points
        assert len(timeline.series) >= 1
        for pt in timeline.series:
            assert pt.sim_time >= 0.0
            assert pt.scp_reserve_trays >= 0
            assert pt.hours_of_supply >= 0.0

        # Verify checkpoint event markers
        assert len(timeline.markers) >= 1
        marker_labels = {m.label for m in timeline.markers}
        assert any("MID-RUN-CKPT" in label for label in marker_labels)
        for m in timeline.markers:
            assert m.sim_time >= 0.0
            assert m.marker_type in ("GENESIS", "AUTO", "MANUAL", "CHECKPOINT")

    def test_trigger_pio_batch_runtime_overrides(self, loaded_manager: SimulationManager) -> None:
        """Verifies trigger_pio_batch supports runtime parameter overrides and updates hours_of_supply."""
        mgr = loaded_manager

        # Trigger batch with custom parameters
        orders = mgr.trigger_pio_batch(
            count=10,
            avg_items_needed=6.0,
            simultaneous_items_picked=4,
            avg_cases_per_item=5.0,
        )

        assert len(orders) == 10
        for o in orders:
            assert o.status == OrderStatus.PLANNED
            assert len(o.lines) > 0

        # Verify state in DB has hours_of_supply computed
        with mgr.db.unit_of_work() as uow:
            st = uow.states.get_by_id(mgr._active_state_id)
            assert st is not None
            assert st.hours_of_supply is not None

        # Verify cached metrics and snapshot immediately reflect updated demand
        metrics = mgr.get_metrics()
        assert metrics.pio_counts.planned >= 10
        assert metrics.picking_reserve.hours_of_supply == round(st.hours_of_supply, 2)

        snap = mgr.get_snapshot()
        assert snap.scp_reserve_zone.hours_of_supply == st.hours_of_supply

    def test_simulation_manager_rewind_updates_snapshot(self, loaded_manager: SimulationManager) -> None:
        """Verifies rewind_to_time() rewinds simulation time and updates cached snapshot."""
        mgr = loaded_manager

        # Step forward to 30.0s
        mgr.step(30.0)
        snap_30 = mgr.get_snapshot()
        assert snap_30.sim_time == 30.0

        # Step forward to 60.0s
        mgr.step(30.0)
        snap_60 = mgr.get_snapshot()
        assert snap_60.sim_time == 60.0
        assert mgr._cached_snapshot.sim_time == 60.0

        # Rewind back to 30.0s
        metrics_rewound = mgr.rewind_to_time(30.0)
        assert metrics_rewound.sim_time_s == 30.0

        snap_rewound = mgr.get_snapshot()
        assert snap_rewound.sim_time == 30.0
        assert snap_rewound.mode == "LIVE"
        assert mgr._cached_snapshot.sim_time == 30.0

    def test_simulation_manager_error_handling(self, sim_manager: SimulationManager) -> None:
        """Verifies snapshot and timeline raise StateNotFoundError when uninitialized or invalid."""
        mgr = sim_manager

        # Uninitialized manager
        with pytest.raises(StateNotFoundError):
            mgr.get_snapshot()

        with pytest.raises(StateNotFoundError):
            mgr.get_timeline()

        # Non-existent state ID
        random_id = uuid4()
        with pytest.raises(StateNotFoundError):
            mgr.get_snapshot(state_id=random_id)

        with pytest.raises(StateNotFoundError):
            mgr.get_timeline(state_id=random_id)

    def test_snapshot_and_timeline_queries_preserve_determinism_and_digest(
        self, loaded_manager: SimulationManager
    ) -> None:
        """Verifies repeated snapshot and timeline queries do not alter state digests or deterministic replay."""
        mgr = loaded_manager

        with mgr.db.unit_of_work() as uow:
            initial_digest = uow.states.compute_state_digest(mgr._active_state_id)

        # Query snapshot and timeline multiple times at T=0.0
        for _ in range(5):
            _ = mgr.get_snapshot()
            _ = mgr.get_timeline()

        with mgr.db.unit_of_work() as uow:
            post_query_digest = uow.states.compute_state_digest(mgr._active_state_id)

        assert post_query_digest == initial_digest, "Snapshot/timeline queries altered state digest"

        # Step forward, query snapshot/timeline, rewind, and verify digest restored
        mgr.step(20.0)
        _ = mgr.get_snapshot()
        _ = mgr.get_timeline()

        mgr.rewind_to_time(0.0)
        with mgr.db.unit_of_work() as uow:
            rewound_digest = uow.states.compute_state_digest(mgr._active_state_id)

        assert rewound_digest == initial_digest, "Rewind after snapshot/timeline queries failed digest equality"

