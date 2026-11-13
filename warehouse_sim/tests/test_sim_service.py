"""Comprehensive unit and concurrency tests for SimulationManager and sim_service."""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import pytest

from warehouse_sim.src.config_schema import WarehouseConfig
from warehouse_sim.src.models import (
    CheckpointType,
    DomainError,
    InvalidRewindTargetError,
    LoadingUnit,
    LoadingUnitItem,
    OrderStatus,
    PickingOrder,
    SimulationRunStatus,
    StorageAreaType,
)
from warehouse_sim.src.services.sim_service import (
    CheckpointNotFoundError,
    CheckpointSummaryDTO,
    OrderCountsTelemetry,
    PickingReserveTelemetry,
    ProfileNotFoundError,
    SimulationManager,
    SimulationStateConflictError,
    StateNotFoundError,
    StateSummaryDTO,
    StationGroupTelemetry,
    WarehouseMetricsSnapshot,
    format_sim_time,
    normalize_db_url,
)

CONFIG_PATH = Path("warehouse_sim/config/default_warehouse.yaml").resolve()
HIGH_TP_CONFIG_PATH = Path("warehouse_sim/config/high_throughput_warehouse.yaml").resolve()


# =============================================================================
# Fixtures
# =============================================================================


@pytest.fixture
def temp_db_path(tmp_path: Path) -> Path:
    """Provides a fresh temporary SQLite database path."""
    return tmp_path / "test_sim.db"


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
    sim_manager.create_state("default_warehouse", "test_state_1")
    return sim_manager


# =============================================================================
# 1. URL Normalization & Helper Formatting Tests
# =============================================================================


class TestUrlAndPathNormalization:
    def test_normalize_db_url_default(self):
        url_none = normalize_db_url(None)
        url_empty = normalize_db_url("")
        assert url_none.startswith("sqlite:///")
        assert url_empty.startswith("sqlite:///")
        assert "warehouse_sim.db" in url_none
        assert url_none == url_empty

    def test_normalize_db_url_memory(self):
        assert normalize_db_url(":memory:") == "sqlite:///:memory:"
        assert normalize_db_url("sqlite:///:memory:") == "sqlite:///:memory:"

    def test_normalize_db_url_filesystem_path(self, tmp_path: Path):
        db_file = tmp_path / "custom.db"
        assert normalize_db_url(db_file) == f"sqlite:///{db_file.resolve()}"
        assert normalize_db_url(str(db_file)) == f"sqlite:///{db_file.resolve()}"

    def test_normalize_db_url_sqlite_prefixes(self, tmp_path: Path):
        db_file = tmp_path / "store.db"
        url = f"sqlite:///{db_file}"
        assert normalize_db_url(url) == f"sqlite:///{db_file.resolve()}"

    def test_simulation_manager_init_memory(self):
        mgr = SimulationManager(db_url=":memory:")
        assert mgr.db_url == "sqlite:///:memory:"
        assert mgr.db is not None


class TestHelperFormattingAndDTOs:
    def test_format_sim_time_under_24h(self):
        assert format_sim_time(0.0) == "00:00:00"
        assert format_sim_time(59.9) == "00:00:59"
        assert format_sim_time(3600.0) == "01:00:00"
        assert format_sim_time(3665.0) == "01:01:05"
        assert format_sim_time(86399.0) == "23:59:59"

    def test_format_sim_time_over_24h(self):
        assert format_sim_time(86400.0) == "1d 00:00:00"
        assert format_sim_time(90061.0) == "1d 01:01:01"
        assert format_sim_time(172800.0) == "2d 00:00:00"
        assert format_sim_time(259200.0 + 3723.0) == "3d 01:02:03"

    def test_dto_json_roundtrip_state_summary(self):
        dto = StateSummaryDTO(
            state_id=uuid4(),
            profile_name="default_warehouse",
            state_name="run_01",
            sim_time=123.456,
            speed_multiplier=10.0,
            status=SimulationRunStatus.RUNNING,
            hours_of_supply=4.25,
            master_seed=42,
            state_digest="abc123digest",
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )
        raw_json = dto.model_dump_json()
        restored = StateSummaryDTO.model_validate_json(raw_json)
        assert restored == dto

    def test_dto_json_roundtrip_checkpoint_summary(self):
        dto = CheckpointSummaryDTO(
            checkpoint_id=uuid4(),
            active_state_id=uuid4(),
            snapshot_state_id=uuid4(),
            checkpoint_name="CHECKPOINT_1",
            checkpoint_type=CheckpointType.MANUAL,
            sim_time=300.0,
            event_seq_at_snapshot=15,
            state_digest="digest_test",
            created_at=datetime.now(timezone.utc),
        )
        raw_json = dto.model_dump_json()
        restored = CheckpointSummaryDTO.model_validate_json(raw_json)
        assert restored == dto

    def test_dto_json_roundtrip_metrics_snapshot(self):
        dto = WarehouseMetricsSnapshot(
            state_id=uuid4(),
            profile_name="default_warehouse",
            state_name="run_01",
            sim_time_s=3600.0,
            sim_time_formatted="01:00:00",
            speed_multiplier=100.0,
            run_status=SimulationRunStatus.RUNNING,
            state_digest="digest_snapshot_test",
            high_bay_pallets_count=100,
            picking_reserve=PickingReserveTelemetry(
                current_trays=20,
                inbound_reserved_trays=5,
                max_trays=120,
                utilization_pct=16.67,
                hours_of_supply=3.5,
                distinct_skus_in_reserve=15,
            ),
            shipping_buffer_pallets_count=2,
            repacking_robot_stations=StationGroupTelemetry(
                total_stations=4,
                busy_stations=2,
                idle_stations=2,
                utilization_pct=50.0,
            ),
            repacking_worker_stations=StationGroupTelemetry(
                total_stations=2,
                busy_stations=1,
                idle_stations=1,
                utilization_pct=50.0,
            ),
            picking_robot_stations=StationGroupTelemetry(
                total_stations=3,
                busy_stations=3,
                idle_stations=0,
                utilization_pct=100.0,
            ),
            rpo_counts=OrderCountsTelemetry(
                planned=2,
                released=1,
                waiting_for_transport=0,
                in_progress=1,
                completed=5,
                blocked=0,
            ),
            pio_counts=OrderCountsTelemetry(
                planned=10,
                released=2,
                waiting_for_transport=0,
                in_progress=2,
                completed=8,
                blocked=0,
            ),
            tpo_counts=OrderCountsTelemetry(
                planned=0,
                released=0,
                waiting_for_transport=0,
                in_progress=3,
                completed=10,
                blocked=0,
            ),
            sla_on_time_pct=87.5,
        )
        raw_json = dto.model_dump_json()
        restored = WarehouseMetricsSnapshot.model_validate_json(raw_json)
        assert restored == dto


# =============================================================================
# 2. Public Methods & Lifecycle Tests
# =============================================================================


class TestSimulationManagerCoreMethods:
    def test_load_config(self, sim_manager: SimulationManager):
        cfg = sim_manager.load_config(CONFIG_PATH)
        assert isinstance(cfg, WarehouseConfig)
        assert cfg.profile_name == "default_warehouse"
        assert sim_manager._config is not None

        # Verify persisted in database
        with sim_manager.db.unit_of_work() as uow:
            p = uow.profiles.get_by_name("default_warehouse")
            assert p is not None
            assert p.profile_name == "default_warehouse"

    def test_create_state(self, sim_manager: SimulationManager):
        sim_manager.load_config(CONFIG_PATH)
        summary = sim_manager.create_state("default_warehouse", "run_alpha")

        assert isinstance(summary, StateSummaryDTO)
        assert summary.profile_name == "default_warehouse"
        assert summary.state_name == "run_alpha"
        assert summary.sim_time == 0.0
        assert summary.status == SimulationRunStatus.INITIALIZED
        assert len(summary.state_digest) > 0

        # Assert initial metrics snapshot cached and available
        metrics = sim_manager.get_metrics()
        assert isinstance(metrics, WarehouseMetricsSnapshot)
        assert metrics.state_id == summary.state_id
        assert metrics.sim_time_s == 0.0
        assert metrics.sim_time_formatted == "00:00:00"
        assert metrics.high_bay_pallets_count > 0
        assert metrics.sla_on_time_pct == 100.0

    def test_step_synchronously(self, loaded_manager: SimulationManager):
        snapshot = loaded_manager.step(60.0)
        assert isinstance(snapshot, WarehouseMetricsSnapshot)
        assert snapshot.sim_time_s == 60.0
        assert snapshot.sim_time_formatted == "00:01:00"

        # Step again
        snapshot2 = loaded_manager.step(120.0)
        assert snapshot2.sim_time_s == 180.0
        assert snapshot2.sim_time_formatted == "00:03:00"

    def test_save_state_and_list_checkpoints(self, loaded_manager: SimulationManager):
        # Genesis checkpoint already exists
        ckpts = loaded_manager.list_checkpoints()
        assert len(ckpts) == 1
        assert ckpts[0].checkpoint_type == CheckpointType.GENESIS

        # Step and save manual checkpoint
        loaded_manager.step(100.0)
        saved = loaded_manager.save_state("test_ckpt_100")
        assert isinstance(saved, CheckpointSummaryDTO)
        assert saved.checkpoint_name == "test_ckpt_100"
        assert saved.checkpoint_type == CheckpointType.MANUAL
        assert saved.sim_time == 100.0

        ckpts_after = loaded_manager.list_checkpoints()
        assert len(ckpts_after) == 2
        assert ckpts_after[1].checkpoint_name == "test_ckpt_100"

    def test_list_states(self, loaded_manager: SimulationManager):
        # Already has test_state_1
        states = loaded_manager.list_states()
        assert len(states) == 1
        assert states[0].state_name == "test_state_1"

        # Create second state
        loaded_manager.create_state("default_warehouse", "test_state_2")
        states_all = loaded_manager.list_states()
        assert len(states_all) == 2

        # Filter by profile name
        states_filtered = loaded_manager.list_states("default_warehouse")
        assert len(states_filtered) == 2

        states_empty = loaded_manager.list_states("non_existent_profile")
        assert len(states_empty) == 0

    def test_resume_state(self, temp_db_path: Path):
        mgr1 = SimulationManager(db_url=temp_db_path)
        mgr1.load_config(CONFIG_PATH)
        s1 = mgr1.create_state("default_warehouse", "state_to_resume")
        mgr1.step(50.0)
        state_id = s1.state_id

        # Instantiate fresh SimulationManager pointing to same DB
        mgr2 = SimulationManager(db_url=temp_db_path)
        resumed = mgr2.resume_state(state_id)
        assert resumed.state_id == state_id
        assert resumed.state_name == "state_to_resume"
        assert resumed.sim_time == 50.0

        metrics = mgr2.get_metrics()
        assert metrics.state_id == state_id
        assert metrics.sim_time_s == 50.0

    def test_set_speed(self, loaded_manager: SimulationManager):
        res = loaded_manager.set_speed(50.0)
        assert res.speed_multiplier == 50.0
        assert loaded_manager.get_metrics().speed_multiplier == 50.0

        loaded_manager.set_speed(10000.0)
        assert loaded_manager.get_metrics().speed_multiplier == 10000.0

        with pytest.raises(ValueError):
            loaded_manager.set_speed(0.0)

        with pytest.raises(ValueError):
            loaded_manager.set_speed(-5.0)

        with pytest.raises(ValueError):
            loaded_manager.set_speed(10000.1)

    def test_trigger_pio_batch(self, loaded_manager: SimulationManager):
        initial_metrics = loaded_manager.get_metrics()
        initial_planned = initial_metrics.pio_counts.planned

        orders = loaded_manager.trigger_pio_batch(count=3)
        assert len(orders) == 3
        for o in orders:
            assert isinstance(o, PickingOrder)
            assert o.pio_number.startswith("PIO-")

        updated_metrics = loaded_manager.get_metrics()
        assert updated_metrics.pio_counts.planned == initial_planned + 3


# =============================================================================
# 3. Rewind, Revert & Restart Tests
# =============================================================================


class TestRewindRevertAndRestart:
    def test_revert_to_checkpoint(self, loaded_manager: SimulationManager):
        loaded_manager.step(100.0)
        ckpt = loaded_manager.save_state("checkpoint_100s")
        digest_at_100 = ckpt.state_digest

        loaded_manager.step(200.0)
        assert loaded_manager.get_metrics().sim_time_s == 300.0

        # Revert back to 100s
        restored_metrics = loaded_manager.revert_to_checkpoint(ckpt.checkpoint_id)
        assert restored_metrics.sim_time_s == 100.0
        assert restored_metrics.state_digest == digest_at_100
        assert restored_metrics.run_status == SimulationRunStatus.PAUSED

    def test_rewind_to_time(self, loaded_manager: SimulationManager):
        loaded_manager.step(100.0)
        loaded_manager.save_state("ckpt_100")
        loaded_manager.step(100.0)
        digest_at_200 = loaded_manager.get_metrics().state_digest

        loaded_manager.step(100.0)
        assert loaded_manager.get_metrics().sim_time_s == 300.0

        # Rewind to 200.0s (which replays from checkpoint at 100.0s)
        rewound = loaded_manager.rewind_to_time(200.0)
        assert rewound.sim_time_s == 200.0
        assert rewound.state_digest == digest_at_200

    def test_restart_state(self, loaded_manager: SimulationManager):
        genesis_digest = loaded_manager.get_metrics().state_digest
        assert loaded_manager.get_metrics().sim_time_s == 0.0

        loaded_manager.step(300.0)
        assert loaded_manager.get_metrics().sim_time_s == 300.0

        restarted = loaded_manager.restart_state()
        assert restarted.sim_time_s == 0.0
        assert restarted.state_digest == genesis_digest


# =============================================================================
# 4. Exception Handling & Edge Case Tests
# =============================================================================


class TestExceptionHandling:
    def test_state_not_found(self, sim_manager: SimulationManager):
        fake_id = uuid4()
        with pytest.raises(StateNotFoundError):
            sim_manager.resume_state(fake_id)

        with pytest.raises(StateNotFoundError):
            sim_manager.get_metrics(fake_id)

        with pytest.raises(StateNotFoundError):
            sim_manager.list_checkpoints(fake_id)

        with pytest.raises(StateNotFoundError):
            # No active state initialized
            sim_manager.get_metrics()

    def test_checkpoint_not_found(self, loaded_manager: SimulationManager):
        fake_ckpt_id = uuid4()
        with pytest.raises(CheckpointNotFoundError):
            loaded_manager.revert_to_checkpoint(fake_ckpt_id)

    def test_profile_not_found(self, sim_manager: SimulationManager):
        with pytest.raises(ProfileNotFoundError):
            sim_manager.create_state("unknown_profile", "run_x")

    def test_invalid_rewind_target(self, loaded_manager: SimulationManager):
        loaded_manager.step(100.0)
        with pytest.raises(InvalidRewindTargetError):
            loaded_manager.rewind_to_time(-50.0)

        with pytest.raises(InvalidRewindTargetError):
            loaded_manager.rewind_to_time(200.0)

    def test_step_while_running_raises_conflict(self, loaded_manager: SimulationManager):
        loaded_manager.start()
        try:
            with pytest.raises(SimulationStateConflictError) as exc_info:
                loaded_manager.step(10.0)
            assert "Cannot manually step while continuous loop is RUNNING" in str(exc_info.value)
        finally:
            loaded_manager.pause()


# =============================================================================
# 5. Telemetry & Formula Calculations Tests
# =============================================================================


class TestTelemetryFormulas:
    def test_sla_on_time_pct_zero_completed(self, loaded_manager: SimulationManager):
        metrics = loaded_manager.get_metrics()
        assert metrics.pio_counts.completed == 0
        assert metrics.sla_on_time_pct == 100.0

    def test_sla_on_time_pct_calculation(self, loaded_manager: SimulationManager):
        orders = loaded_manager.trigger_pio_batch(count=2)
        assert len(orders) == 2

        state_id = loaded_manager._active_state_id
        with loaded_manager.db.unit_of_work() as uow:
            o1 = uow.session.get(PickingOrder, orders[0].id)
            o1.status = OrderStatus.COMPLETED
            o1.latest_finish_time = 100.0
            o1.actual_finish_time = 80.0
            uow.orders.save_picking_order(o1)

            o2 = uow.session.get(PickingOrder, orders[1].id)
            o2.status = OrderStatus.COMPLETED
            o2.latest_finish_time = 100.0
            o2.actual_finish_time = 120.0
            uow.orders.save_picking_order(o2)

        metrics = loaded_manager.step(0.0)
        assert metrics.pio_counts.completed >= 2
        # Exactly 1 of 2 is on time -> 50.0%
        assert metrics.sla_on_time_pct == 50.0

    def test_distinct_skus_in_reserve(self, loaded_manager: SimulationManager):
        metrics = loaded_manager.get_metrics()
        # Seeded picking reserve contains trays with loaded SKUs
        assert metrics.picking_reserve.current_trays > 0
        assert metrics.picking_reserve.distinct_skus_in_reserve > 0
        assert metrics.picking_reserve.utilization_pct > 0.0

    def test_station_groups_telemetry(self, loaded_manager: SimulationManager):
        metrics = loaded_manager.get_metrics()
        assert metrics.repacking_robot_stations.total_stations > 0
        assert metrics.repacking_worker_stations.total_stations > 0
        assert metrics.picking_robot_stations.total_stations > 0
        assert metrics.repacking_robot_stations.idle_stations == metrics.repacking_robot_stations.total_stations


# =============================================================================
# 6. Concurrency & Background Loop Tests
# =============================================================================


class TestConcurrencyAndBackgroundLoop:
    def test_start_pause_resume_lifecycle(self, loaded_manager: SimulationManager):
        assert not loaded_manager.is_running
        loaded_manager.set_speed(1000.0)

        dto = loaded_manager.start()
        assert dto.status == SimulationRunStatus.RUNNING
        assert loaded_manager.is_running

        # Wait for background loop to complete at least one slice
        t_start = time.perf_counter()
        while time.perf_counter() - t_start < 2.0:
            m1 = loaded_manager.get_metrics()
            if m1.sim_time_s > 0.0:
                break
            time.sleep(0.02)

        assert m1.sim_time_s > 0.0
        assert m1.run_status == SimulationRunStatus.RUNNING

        # Pause
        paused_dto = loaded_manager.pause()
        assert paused_dto.status == SimulationRunStatus.PAUSED
        assert not loaded_manager.is_running
        sim_time_paused = loaded_manager.get_metrics().sim_time_s

        # Confirm stopped
        time.sleep(0.05)
        assert loaded_manager.get_metrics().sim_time_s == sim_time_paused

        # Resume
        resumed_dto = loaded_manager.resume()
        assert resumed_dto.status == SimulationRunStatus.RUNNING
        assert loaded_manager.is_running

        t_resume = time.perf_counter()
        while time.perf_counter() - t_resume < 2.0:
            m_resumed = loaded_manager.get_metrics()
            if m_resumed.sim_time_s > sim_time_paused:
                break
            time.sleep(0.02)

        assert loaded_manager.get_metrics().sim_time_s > sim_time_paused

        loaded_manager.pause()

    def test_start_idempotent(self, loaded_manager: SimulationManager):
        loaded_manager.start()
        try:
            assert loaded_manager.is_running
            # Calling start() again should be a clean no-op
            dto = loaded_manager.start()
            assert dto.status == SimulationRunStatus.RUNNING
            assert loaded_manager.is_running
        finally:
            loaded_manager.pause()

    def test_get_metrics_o1_nonblocking(self, loaded_manager: SimulationManager):
        loaded_manager.set_speed(500.0)
        loaded_manager.start()
        try:
            # Rapidly query get_metrics 100 times without blocking
            t0 = time.perf_counter()
            for _ in range(100):
                m = loaded_manager.get_metrics()
                assert m.run_status == SimulationRunStatus.RUNNING
            elapsed = time.perf_counter() - t0
            # 100 non-blocking cached reads should complete well under 50ms
            assert elapsed < 0.05
        finally:
            loaded_manager.pause()

    def test_auto_pause_on_rewind_revert_restart(self, loaded_manager: SimulationManager):
        loaded_manager.step(100.0)
        ckpt = loaded_manager.save_state("ckpt_100")

        # 1. Test auto-pause on rewind_to_time without pruning ckpt_100
        loaded_manager.set_speed(100.0)
        loaded_manager.start()
        assert loaded_manager.is_running

        rewound = loaded_manager.rewind_to_time(50.0, prune_future_checkpoints=False)
        assert not loaded_manager.is_running
        assert rewound.sim_time_s == 50.0
        assert rewound.run_status == SimulationRunStatus.PAUSED

        # 2. Test auto-pause on revert_to_checkpoint
        loaded_manager.start()
        assert loaded_manager.is_running

        reverted = loaded_manager.revert_to_checkpoint(ckpt.checkpoint_id)
        assert not loaded_manager.is_running
        assert reverted.sim_time_s == 100.0
        assert reverted.run_status == SimulationRunStatus.PAUSED

        # 3. Test auto-pause on restart_state
        loaded_manager.start()
        assert loaded_manager.is_running

        restarted = loaded_manager.restart_state()
        assert not loaded_manager.is_running
        assert restarted.sim_time_s == 0.0
        assert restarted.run_status == SimulationRunStatus.PAUSED

    def test_run_loop_exception_captured(self, loaded_manager: SimulationManager, monkeypatch):
        def failing_run_slice(*args, **kwargs):
            raise RuntimeError("Injected sim failure")

        assert loaded_manager.last_error is None
        monkeypatch.setattr(loaded_manager._engine, "run_slice", failing_run_slice)
        loaded_manager.start()
        time.sleep(0.1)
        assert not loaded_manager.is_running
        assert isinstance(loaded_manager.last_error, RuntimeError)
        assert str(loaded_manager.last_error) == "Injected sim failure"

        snapshot = loaded_manager.get_snapshot()
        assert snapshot.run_status == "PAUSED"

