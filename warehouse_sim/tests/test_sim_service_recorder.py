"""Service-level integration tests for SimulationManager snapshot, timeline, and runtime PIO overrides."""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest

from warehouse_sim.src.models import (
    CheckpointType,
    OrderStatus,
    SimulationRunStatus,
)
from warehouse_sim.src.services.sim_service import (
    SimulationManager,
    StateNotFoundError,
)
from warehouse_sim.src.simulation.recorder import (
    CorridorId,
    ExtendedSimulationStatistics,
    HighBayZoneState,
    SCPReserveZoneState,
    ShippingBufferZoneState,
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

    def test_snapshot_extended_statistics_live_replay_and_timeline_parity(
        self, loaded_manager: SimulationManager
    ) -> None:
        """Verifies LIVE/REPLAY snapshots expose all 5 extended stats with TimelineResponse parity and < 64 KB frames."""
        mgr = loaded_manager

        snap_0 = mgr.get_snapshot()
        initial_hb_total = snap_0.high_bay_zone.total_pallets
        assert snap_0.extended_statistics.high_bay_pallets_total == initial_hb_total
        assert (
            sum(snap_0.extended_statistics.high_bay_pallets_by_item.values())
            == snap_0.extended_statistics.high_bay_pallets_total
        )
        assert snap_0.scp_reserve_zone.total_cases == snap_0.extended_statistics.scp_reserve_cases_total
        assert (
            snap_0.scp_reserve_zone.sku_case_counts
            == snap_0.extended_statistics.scp_reserve_cases_by_item
        )
        assert (
            sum(snap_0.extended_statistics.scp_reserve_cases_by_item.values())
            == snap_0.extended_statistics.scp_reserve_cases_total
        )
        assert len(snap_0.extended_statistics.model_dump_json().encode("utf-8")) < 2048

        # Trigger a PIO batch heavy enough to exercise repacking, picking, and corridor TPOs
        mgr.trigger_pio_batch(
            count=4,
            avg_items_needed=3.0,
            avg_cases_per_item=15.0,
            planned_start_lead_time_s=0.0,
        )

        observed_live_active_tpo = False
        observed_live_active_repack = False
        observed_live_active_pick = False
        for _ in range(18):
            mgr.step(15.0)
            live_snap = mgr.get_snapshot()
            ext = live_snap.extended_statistics
            assert ext.high_bay_pallets_total == live_snap.high_bay_zone.total_pallets
            assert sum(ext.high_bay_pallets_by_item.values()) == ext.high_bay_pallets_total
            assert live_snap.scp_reserve_zone.total_cases == ext.scp_reserve_cases_total
            assert live_snap.scp_reserve_zone.sku_case_counts == ext.scp_reserve_cases_by_item
            assert sum(ext.scp_reserve_cases_by_item.values()) == ext.scp_reserve_cases_total
            observed_live_active_tpo = observed_live_active_tpo or (ext.active_tpos > 0)
            observed_live_active_repack = observed_live_active_repack or (
                ext.active_repacking_stations > 0
            )
            observed_live_active_pick = observed_live_active_pick or (
                ext.active_picking_stations > 0
            )

        timeline = mgr.get_timeline(max_points=500)
        assert len(timeline.series) > 5

        repack_pt = next((pt for pt in timeline.series if pt.active_repacking_stations > 0), None)
        tpo_pt = next((pt for pt in timeline.series if pt.active_tpos > 0), None)
        pick_pt = next((pt for pt in timeline.series if pt.active_picking_stations > 0), None)
        assert repack_pt is not None, "Expected active repacking station in timeline series"
        assert tpo_pt is not None, "Expected active TPO in timeline series"
        assert pick_pt is not None, "Expected active picking station in timeline series"
        assert observed_live_active_tpo
        assert observed_live_active_repack
        assert observed_live_active_pick
        assert min(pt.high_bay_pallets_total for pt in timeline.series) < initial_hb_total

        # Verify exact REPLAY parity against TimelinePoint at representative timestamps
        sample_points = [timeline.series[0], repack_pt, tpo_pt, pick_pt, timeline.series[-1]]
        for pt in sample_points:
            replay_snap = mgr.get_snapshot(sim_time=pt.sim_time, mode="REPLAY")
            ext = replay_snap.extended_statistics
            assert ext.high_bay_pallets_total == pt.high_bay_pallets_total
            assert ext.high_bay_pallets_by_item == pt.high_bay_pallets_by_item
            assert ext.scp_reserve_cases_total == pt.scp_reserve_cases_total
            assert ext.scp_reserve_cases_by_item == pt.scp_reserve_cases_by_item
            assert ext.active_repacking_stations == pt.active_repacking_stations
            assert ext.active_tpos == pt.active_tpos
            assert ext.active_picking_stations == pt.active_picking_stations
            assert replay_snap.scp_reserve_zone.total_cases == pt.scp_reserve_cases_total
            assert replay_snap.scp_reserve_zone.sku_case_counts == pt.scp_reserve_cases_by_item
            assert sum(ext.high_bay_pallets_by_item.values()) == ext.high_bay_pallets_total
            assert sum(ext.scp_reserve_cases_by_item.values()) == ext.scp_reserve_cases_total

        # Verify high-speed LIVE frame stays well below 64 KB
        mgr.set_speed(10000.0)
        mgr.step(15.0)
        hs_snap = mgr.get_snapshot()
        assert hs_snap.high_speed_aggregation_active is True
        assert len(hs_snap.model_dump_json().encode("utf-8")) < 64 * 1024

    def test_replay_snapshot_legacy_empty_sample_fallback(
        self, loaded_manager: SimulationManager
    ) -> None:
        """Verifies REPLAY reconstruction falls back cleanly on legacy pre-migration TelemetrySample rows."""
        mgr = loaded_manager
        mgr.trigger_pio_batch(
            count=2,
            avg_items_needed=2.0,
            avg_cases_per_item=10.0,
            planned_start_lead_time_s=0.0,
        )
        mgr.step(30.0)

        live_snap = mgr.get_snapshot()
        state_id = mgr._active_state_id
        assert state_id is not None

        with mgr.db.unit_of_work() as uow:
            samples = uow.replay.get_telemetry_samples(state_id)
            for s in samples:
                s.high_bay_pallets_by_item_json = "{}"
                s.scp_reserve_cases_by_item_json = "{}"
                s.scp_reserve_cases = 0
                s.active_repacking_stations = 0
                s.active_tpos = 0
                s.active_picking_stations = 0
                uow.session.add(s)

        fallback_snap = mgr.get_snapshot(sim_time=live_snap.sim_time, mode="REPLAY")
        ext = fallback_snap.extended_statistics
        assert ext.high_bay_pallets_total == fallback_snap.high_bay_zone.total_pallets
        assert sum(ext.high_bay_pallets_by_item.values()) == ext.high_bay_pallets_total
        assert len(ext.high_bay_pallets_by_item) > 0
        assert sum(ext.scp_reserve_cases_by_item.values()) == ext.scp_reserve_cases_total
        assert fallback_snap.scp_reserve_zone.total_cases == ext.scp_reserve_cases_total
        assert fallback_snap.scp_reserve_zone.sku_case_counts == ext.scp_reserve_cases_by_item

    def test_extended_statistics_defaults_and_backward_compatibility(self) -> None:
        """Verifies ExtendedSimulationStatistics and snapshot payloads construct cleanly with defaults."""
        default_stats = ExtendedSimulationStatistics()
        assert default_stats.high_bay_pallets_total == 0
        assert default_stats.high_bay_pallets_by_item == {}
        assert default_stats.scp_reserve_cases_total == 0
        assert default_stats.scp_reserve_cases_by_item == {}
        assert default_stats.active_repacking_stations == 0
        assert default_stats.active_tpos == 0
        assert default_stats.active_picking_stations == 0

        payload = WarehouseSnapshotPayload(
            profile_id="default_warehouse",
            profile_name="default_warehouse",
            state_id=uuid4(),
            state_name="legacy_state",
            mode="LIVE",
            run_status=SimulationRunStatus.PAUSED,
            sim_time=0.0,
            sim_time_formatted="00:00:00",
            speed_multiplier=1.0,
            high_speed_aggregation_active=False,
            high_bay_zone=HighBayZoneState(
                total_pallets=0,
                full_pallets_count=0,
                partial_pallets_count=0,
                total_cases=0,
                sku_breakdown=[],
                sample_lus=[],
            ),
            repacking_stations=[],
            scp_reserve_zone=SCPReserveZoneState(
                current_trays=0,
                inbound_reserved_trays=0,
                max_trays=100,
                utilization_pct=0.0,
                hours_of_supply=0.0,
                target_hours_of_supply=2.0,
                health_level="EMERALD",
                sku_tray_counts={},
                sample_trays=[],
            ),
            picking_stations=[],
            shipping_buffer_zone=ShippingBufferZoneState(
                completed_pallets_count=0,
                total_cases_shipped=0,
                on_time_pct=100.0,
                outbound_pallets=[],
            ),
            corridors={},
        )
        assert payload.scp_reserve_zone.total_cases == 0
        assert payload.scp_reserve_zone.sku_case_counts == {}
        assert payload.extended_statistics == default_stats


