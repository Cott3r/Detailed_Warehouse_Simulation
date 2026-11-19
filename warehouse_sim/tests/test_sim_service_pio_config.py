"""Integration tests for SimulationManager PIO configuration, batch triggering, and lifecycle sync."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from sqlmodel import select

from warehouse_sim.src.config_schema import (
    ConfigValidationError,
    ExactOrderLineSpec,
    ExactOrderSpec,
)
from warehouse_sim.src.models import (
    Item,
    LoadingUnitCubature,
    OrderStatus,
    PickingOrder,
    PickingOrderLine,
    SimulationEventRecord,
    UnknownPIOStrategyError,
)
from warehouse_sim.src.services.sim_service import (
    AvailableCatalogItemDTO,
    PIOConfigSnapshot,
    SimulationManager,
    StateNotFoundError,
    TargetCubatureSummaryDTO,
)
from warehouse_sim.src.simulation.clock import EventType

CONFIG_PATH = Path("warehouse_sim/config/default_warehouse.yaml").resolve()


@pytest.fixture
def temp_db_path(tmp_path: Path) -> Path:
    """Provides an isolated temporary SQLite database path per test."""
    return tmp_path / "test_pio_config.db"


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
    """Provides a SimulationManager with default_warehouse loaded and state initialized."""
    sim_manager.load_config(CONFIG_PATH)
    sim_manager.create_state("default_warehouse", "pio_config_state")
    return sim_manager


def _fetch_pios_with_lines(
    mgr: SimulationManager,
) -> list[tuple[PickingOrder, list[tuple[str, int]]]]:
    """Queries persisted PickingOrders sorted by pio_number with resolved (item_number, cases_required)."""
    with mgr.db.unit_of_work() as uow:
        state_id = mgr._active_state_id
        assert state_id is not None
        items = {
            it.id: it.item_number
            for it in uow.session.exec(select(Item).where(Item.state_id == state_id)).all()
        }
        orders = list(
            uow.session.exec(
                select(PickingOrder)
                .where(PickingOrder.state_id == state_id)
                .order_by(PickingOrder.pio_number.asc())
            ).all()
        )
        result: list[tuple[PickingOrder, list[tuple[str, int]]]] = []
        for order in orders:
            lines = list(
                uow.session.exec(
                    select(PickingOrderLine)
                    .where(PickingOrderLine.pio_id == order.id)
                    .order_by(PickingOrderLine.sequence_index.asc())
                ).all()
            )
            resolved_lines = [(items[ln.item_id], ln.cases_required) for ln in lines]
            # Detach cleanly into copies or retain primitives after reading lines
            uow.session.expunge(order)
            result.append((order, resolved_lines))
        return result


class TestPIOConfigGetAndUpdate:
    """Tests for SimulationManager.get_pio_config() and live update_pio_config()."""

    def test_pio_config_uninitialized_state_raises(self, sim_manager: SimulationManager):
        with pytest.raises(StateNotFoundError):
            sim_manager.get_pio_config()

        with pytest.raises(StateNotFoundError):
            sim_manager.update_pio_config(order_arrival_interval_s=60.0)

        sim_manager.load_config(CONFIG_PATH)

        with pytest.raises(StateNotFoundError):
            sim_manager.get_pio_config()

        with pytest.raises(StateNotFoundError):
            sim_manager.update_pio_config({"auto_generate_pios": False})

    def test_pio_config_initial_payload(self, loaded_manager: SimulationManager):
        snapshot = loaded_manager.get_pio_config()
        assert isinstance(snapshot, PIOConfigSnapshot)
        assert snapshot.profile_name == "default_warehouse"
        assert snapshot.sim_time == 0.0

        cfg = snapshot.pio_config
        assert cfg.auto_generate_pios is True
        assert cfg.auto_mode == "statistical"
        assert cfg.auto_wave_batch_size is None
        assert cfg.order_arrival_interval_s == pytest.approx(180.0)
        assert cfg.strategy_name == "statistical_multi_sku"
        assert cfg.avg_items_needed_per_order == pytest.approx(4.0)
        assert cfg.sku_count_distribution == "POISSON"
        assert cfg.avg_cases_per_item == pytest.approx(3.0)
        assert cfg.cases_per_item_distribution == "POISSON"
        assert cfg.simultaneous_items_picked == 2
        assert cfg.planned_start_lead_time_s == pytest.approx(600.0)
        assert cfg.staging_slack_time_s == pytest.approx(1800.0)
        assert cfg.target_outbound_cubature == "CUB-EURO-PALLET-STD"
        assert cfg.exact_orders == []
        assert cfg.exact_wave_queue == []
        assert cfg.queue_exhausted_behavior == "stop"

        assert snapshot.exact_wave_cursor == 0
        assert snapshot.remaining_exact_waves == 0
        # Bootstrap seeds an initial PIO_WAVE_ARRIVAL at t=0.0; after stepping past t=0.0, next wave is at 180.0
        assert snapshot.next_wave_sim_time == pytest.approx(0.0)

        loaded_manager.step(1.0)
        after_first_step = loaded_manager.get_pio_config()
        assert after_first_step.next_wave_sim_time == pytest.approx(180.0)

        assert isinstance(snapshot.target_cubature, TargetCubatureSummaryDTO)
        assert snapshot.target_cubature.name == "CUB-EURO-PALLET-STD"
        assert snapshot.target_cubature.loading_aid_code == "PALLET-EURO"
        assert snapshot.target_cubature.max_load_volume_m3 == pytest.approx(1.75)
        assert snapshot.target_cubature.max_weight_kg == pytest.approx(1000.0)

        items = snapshot.available_items
        assert len(items) == 8
        assert all(isinstance(it, AvailableCatalogItemDTO) for it in items)
        assert [it.item_number for it in items] == sorted(it.item_number for it in items)
        assert [it.item_number for it in items] == [
            "SKU-1001",
            "SKU-1002",
            "SKU-1003",
            "SKU-2001",
            "SKU-2002",
            "SKU-2003",
            "SKU-3001",
            "SKU-3002",
        ]
        for it in items:
            assert it.name
            assert it.abc_class in ("A", "B", "C")
            assert it.weight_kg_per_case > 0.0
            assert it.default_pkv_code
            assert it.cases_per_layer > 0
            assert it.layers_per_pallet > 0
            assert it.case_volume_m3 > 0.0

        sku_1001 = items[0]
        assert sku_1001.name == "Premium Olive Oil 1L (12pk)"
        assert sku_1001.abc_class == "A"
        assert sku_1001.weight_kg_per_case == pytest.approx(12.5)
        assert sku_1001.default_pkv_code == "PKV-1001-A"
        assert sku_1001.cases_per_layer == 8
        assert sku_1001.layers_per_pallet == 5
        assert sku_1001.case_volume_m3 == pytest.approx(0.38 * 0.28 * 0.26)

    def test_pio_config_live_statistical_and_scheduling_updates(
        self, loaded_manager: SimulationManager
    ):
        # Step 10.0s fires the bootstrap t=0.0 wave (1 initial PIO) and schedules next wave at 180.0s
        loaded_manager.step(10.0)
        initial_pios = _fetch_pios_with_lines(loaded_manager)
        initial_pio_count = len(initial_pios)
        assert initial_pio_count == 1
        before_metrics = loaded_manager.get_metrics()
        before_snapshot = loaded_manager.get_snapshot()
        assert before_metrics.picking_reserve.hours_of_supply == pytest.approx(0.6)
        assert before_snapshot.scp_reserve_zone.hours_of_supply == pytest.approx(0.6042)

        updated = loaded_manager.update_pio_config(
            order_arrival_interval_s=45.0,
            auto_wave_batch_size=3,
            avg_items_needed_per_order=2.0,
            sku_count_distribution="FIXED",
            cases_per_item_distribution="FIXED",
            avg_cases_per_item=2.0,
            planned_start_lead_time_s=300.0,
            staging_slack_time_s=900.0,
            simultaneous_items_picked=4,
            strategy_name="abc_velocity_weighted",
        )
        assert updated.sim_time == pytest.approx(10.0)
        assert updated.next_wave_sim_time == pytest.approx(55.0)
        assert updated.pio_config.order_arrival_interval_s == pytest.approx(45.0)
        assert updated.pio_config.auto_wave_batch_size == 3
        assert updated.pio_config.avg_items_needed_per_order == pytest.approx(2.0)
        assert updated.pio_config.sku_count_distribution == "FIXED"
        assert updated.pio_config.cases_per_item_distribution == "FIXED"
        assert updated.pio_config.avg_cases_per_item == pytest.approx(2.0)
        assert updated.pio_config.planned_start_lead_time_s == pytest.approx(300.0)
        assert updated.pio_config.staging_slack_time_s == pytest.approx(900.0)
        assert updated.pio_config.simultaneous_items_picked == 4
        assert updated.pio_config.strategy_name == "abc_velocity_weighted"

        # hours_of_supply = 145 / ((3600 / 45) * 2 * 2) = 145 / 320 = 0.4531
        with loaded_manager.db.unit_of_work() as uow:
            db_state = uow.states.get_by_id(loaded_manager._active_state_id)
            assert db_state is not None
            assert db_state.hours_of_supply == pytest.approx(0.4531)

        after_metrics = loaded_manager.get_metrics()
        after_snapshot = loaded_manager.get_snapshot()
        assert after_metrics.picking_reserve.hours_of_supply == pytest.approx(0.45)
        assert after_snapshot.scp_reserve_zone.hours_of_supply == pytest.approx(0.4531)

        # Step past 55.0s -> generates exactly 3 new PIOs honoring auto_wave_batch_size=3
        loaded_manager.step(46.0)
        all_after_wave1 = _fetch_pios_with_lines(loaded_manager)
        new_wave1_orders = all_after_wave1[initial_pio_count:]
        assert len(new_wave1_orders) == 3
        for order, lines in new_wave1_orders:
            assert len(lines) == 2
            assert all(cases == 2 for _, cases in lines)
            assert order.planned_start_time == pytest.approx(55.0 + 300.0)
            assert order.latest_finish_time == pytest.approx(
                order.planned_finish_time + 900.0
            )

        # Clearing auto_wave_batch_size=None restores heuristic round(4 / 2.0) = 2 orders/wave
        cleared = loaded_manager.update_pio_config(auto_wave_batch_size=None)
        assert cleared.pio_config.auto_wave_batch_size is None
        assert cleared.next_wave_sim_time == pytest.approx(100.0)

        loaded_manager.step(45.0)
        all_after_wave2 = _fetch_pios_with_lines(loaded_manager)
        assert len(all_after_wave2) - len(all_after_wave1) == 2

        # Toggling auto_generate_pios=False clears next wave and prevents automatic generation
        disabled = loaded_manager.update_pio_config(auto_generate_pios=False)
        assert disabled.pio_config.auto_generate_pios is False
        assert disabled.next_wave_sim_time is None

        loaded_manager.step(200.0)
        assert len(_fetch_pios_with_lines(loaded_manager)) == len(all_after_wave2)

        # Re-enabling schedules a single PIO_WAVE_ARRIVAL at sim_time + order_arrival_interval_s
        reenabled = loaded_manager.update_pio_config(auto_generate_pios=True)
        expected_next_wave = round(reenabled.sim_time + 45.0, 6)
        assert reenabled.pio_config.auto_generate_pios is True
        assert reenabled.next_wave_sim_time == pytest.approx(expected_next_wave)

        wave_events = [
            ev
            for ev in loaded_manager._engine.events
            if ev.event_type == EventType.PIO_WAVE_ARRIVAL
        ]
        assert len(wave_events) == 1
        assert wave_events[0].sim_time == pytest.approx(expected_next_wave)
        with loaded_manager.db.unit_of_work() as uow:
            db_wave_events = [
                ev
                for ev in uow.states.get_events(loaded_manager._active_state_id)
                if ev.event_type == EventType.PIO_WAVE_ARRIVAL.value
            ]
            assert len(db_wave_events) == 1
            assert db_wave_events[0].sim_time == pytest.approx(expected_next_wave)

        loaded_manager.step(46.0)
        assert len(_fetch_pios_with_lines(loaded_manager)) == len(all_after_wave2) + 2

    def test_pio_config_exact_repeat_exact_queue_and_validation_errors(
        self, loaded_manager: SimulationManager
    ):
        repeat_spec = ExactOrderSpec(
            lines=[
                ExactOrderLineSpec(item_number="SKU-3002", cases_needed=3),
                ExactOrderLineSpec(item_number="SKU-1001", cases_needed=2),
            ]
        )
        cfg_repeat = loaded_manager.update_pio_config(
            auto_mode="exact_repeat",
            order_arrival_interval_s=30.0,
            exact_orders=[repeat_spec],
        )
        assert cfg_repeat.pio_config.auto_mode == "exact_repeat"
        assert cfg_repeat.next_wave_sim_time == pytest.approx(0.0)

        # Wave 1 fires at t=0.0, wave 2 fires at t=30.0
        loaded_manager.step(1.0)
        loaded_manager.step(30.0)
        repeat_orders = _fetch_pios_with_lines(loaded_manager)
        assert len(repeat_orders) == 2
        for _, lines in repeat_orders:
            assert lines == [("SKU-1001", 2), ("SKU-3002", 3)]

        wave_0: list[dict[str, Any]] = [
            {"lines": [{"item_number": "SKU-1002", "cases_needed": 4}]}
        ]
        wave_1: list[dict[str, Any]] = [
            {"lines": [{"item_number": "SKU-2001", "cases_needed": 5}]}
        ]
        cfg_queue = loaded_manager.update_pio_config(
            auto_mode="exact_queue",
            exact_wave_queue=[wave_0, wave_1],
            queue_exhausted_behavior="stop",
        )
        assert cfg_queue.pio_config.auto_mode == "exact_queue"
        assert cfg_queue.exact_wave_cursor == 0
        assert cfg_queue.remaining_exact_waves == 2
        assert cfg_queue.next_wave_sim_time == pytest.approx(60.0)

        loaded_manager.step(30.0)
        after_first_wave = loaded_manager.get_pio_config()
        assert after_first_wave.exact_wave_cursor == 1
        assert after_first_wave.remaining_exact_waves == 1

        all_orders = _fetch_pios_with_lines(loaded_manager)
        assert len(all_orders) == 3
        assert all_orders[-1][1] == [("SKU-1002", 4)]

        reset_snap = loaded_manager.update_pio_config(reset_exact_wave_cursor=True)
        assert reset_snap.exact_wave_cursor == 0
        assert reset_snap.remaining_exact_waves == 2

        # Validation error checks (state must remain valid and unchanged on failure)
        with pytest.raises(ConfigValidationError, match="unknown SKU"):
            loaded_manager.update_pio_config(
                exact_orders=[
                    {"lines": [{"item_number": "SKU-DOES-NOT-EXIST", "cases_needed": 1}]}
                ]
            )

        with pytest.raises(UnknownPIOStrategyError):
            loaded_manager.update_pio_config(strategy_name="nonexistent_strategy")

        with pytest.raises(ValueError, match="exact_orders"):
            loaded_manager.update_pio_config(
                auto_mode="exact_repeat",
                exact_orders=[],
                auto_generate_pios=True,
            )

        with pytest.raises(ValueError, match="exact_wave_queue"):
            loaded_manager.update_pio_config(
                auto_mode="exact_queue",
                exact_wave_queue=[],
                auto_generate_pios=True,
            )

        intact = loaded_manager.get_pio_config()
        assert intact.pio_config.auto_mode == "exact_queue"
        assert intact.exact_wave_cursor == 0
        assert intact.remaining_exact_waves == 2
