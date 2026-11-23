"""Integration tests for SimulationManager PIO configuration, batch triggering, and lifecycle sync."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml
from sqlmodel import select

from warehouse_sim.src.config_schema import (
    ConfigValidationError,
    ExactOrderLineSpec,
    ExactOrderSpec,
)
from warehouse_sim.src.models import (
    IncompatibleCubatureError,
    Item,
    OrderStatus,
    PickingOrder,
    PickingOrderLine,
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
        assert snapshot.picking_station_count == 2
        assert snapshot.fastest_picking_case_time_s == pytest.approx(8.0)
        assert snapshot.picking_reserve_to_station_transit_s == pytest.approx(20.0)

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


class TestExtendedTriggerPIOBatch:
    """Tests for SimulationManager.trigger_pio_batch() statistical overrides, exact mode, and PRNG isolation."""

    def test_trigger_pio_batch_backward_compat_and_statistical_overrides(
        self, loaded_manager: SimulationManager
    ):
        # Legacy positional invocation: (count, avg_items_needed, simultaneous_items_picked, avg_cases_per_item)
        positional_orders = loaded_manager.trigger_pio_batch(2, 2.0, 2, 1.0)
        assert len(positional_orders) == 2
        for order in positional_orders:
            assert isinstance(order, PickingOrder)
            assert order.pio_number.startswith("PIO-")

        # New statistical overrides (keyword arguments)
        override_orders = loaded_manager.trigger_pio_batch(
            count=3,
            avg_items_needed=2.0,
            simultaneous_items_picked=3,
            avg_cases_per_item=4.0,
            mode="statistical",
            strategy_name="abc_velocity_weighted",
            sku_count_distribution="FIXED",
            cases_per_item_distribution="FIXED",
            planned_start_lead_time_s=120.0,
            staging_slack_time_s=400.0,
        )
        assert len(override_orders) == 3

        all_persisted = _fetch_pios_with_lines(loaded_manager)
        override_numbers = {o.pio_number for o in override_orders}
        matched = [(o, lines) for o, lines in all_persisted if o.pio_number in override_numbers]
        assert len(matched) == 3
        for order, lines in matched:
            assert len(lines) == 2
            assert all(cases == 4 for _, cases in lines)
            assert order.planned_start_time == pytest.approx(120.0)
            assert order.latest_finish_time == pytest.approx(
                order.planned_finish_time + 400.0
            )

        # Live configuration must remain untouched by one-off batch overrides
        live_cfg = loaded_manager.get_pio_config().pio_config
        assert live_cfg.strategy_name == "statistical_multi_sku"
        assert live_cfg.avg_items_needed_per_order == pytest.approx(4.0)
        assert live_cfg.sku_count_distribution == "POISSON"
        assert live_cfg.avg_cases_per_item == pytest.approx(3.0)
        assert live_cfg.cases_per_item_distribution == "POISSON"
        assert live_cfg.simultaneous_items_picked == 2
        assert live_cfg.planned_start_lead_time_s == pytest.approx(600.0)
        assert live_cfg.staging_slack_time_s == pytest.approx(1800.0)

    def test_trigger_pio_batch_statistical_fallback_when_live_strategy_is_exact(
        self, loaded_manager: SimulationManager
    ):
        loaded_manager.update_pio_config(strategy_name="exact_orders")
        assert loaded_manager.get_pio_config().pio_config.strategy_name == "exact_orders"

        orders = loaded_manager.trigger_pio_batch(
            count=2,
            mode="statistical",
            avg_items_needed=2.0,
            sku_count_distribution="FIXED",
            avg_cases_per_item=3.0,
            cases_per_item_distribution="FIXED",
        )
        assert len(orders) == 2

        persisted = _fetch_pios_with_lines(loaded_manager)
        assert len(persisted) == 2
        for _, lines in persisted:
            assert len(lines) == 2
            assert all(cases == 3 for _, cases in lines)

        assert loaded_manager.get_pio_config().pio_config.strategy_name == "exact_orders"

    def test_trigger_pio_batch_exact_mode_cubature_split_and_prng_invariance(
        self, tmp_path: Path
    ):
        mgr_test = SimulationManager(db_url=tmp_path / "prng_test.db")
        mgr_ctrl = SimulationManager(db_url=tmp_path / "prng_ctrl.db")
        try:
            mgr_test.load_config(CONFIG_PATH)
            mgr_ctrl.load_config(CONFIG_PATH)
            mgr_test.create_state("default_warehouse", "test_state", master_seed=42)
            mgr_ctrl.create_state("default_warehouse", "ctrl_state", master_seed=42)

            mgr_test.step(15.0)
            mgr_ctrl.step(15.0)

            with mgr_test.db.unit_of_work() as uow:
                st_before = uow.states.get_by_id(mgr_test._active_state_id)
                assert st_before is not None
                rng_before = st_before.rng_state_json

            # Exact order: duplicate SKU-3002 lines aggregate (2 + 1 = 3), pack-pattern sorts SKU-1001 before SKU-3002
            exact_orders = mgr_test.trigger_pio_batch(
                mode="exact",
                exact_orders=[
                    ExactOrderSpec(
                        lines=[
                            ExactOrderLineSpec(item_number="SKU-3002", cases_needed=2),
                            ExactOrderLineSpec(item_number="SKU-1001", cases_needed=3),
                            ExactOrderLineSpec(item_number="SKU-3002", cases_needed=1),
                        ]
                    )
                ],
                planned_start_lead_time_s=90.0,
                staging_slack_time_s=250.0,
            )
            assert len(exact_orders) == 1

            persisted_after_exact = _fetch_pios_with_lines(mgr_test)
            exact_order, exact_lines = persisted_after_exact[-1]
            assert exact_order.pio_number == exact_orders[0].pio_number
            assert exact_lines == [("SKU-1001", 3), ("SKU-3002", 3)]
            assert exact_order.planned_start_time == pytest.approx(15.0 + 90.0)
            assert exact_order.latest_finish_time == pytest.approx(
                exact_order.planned_finish_time + 250.0
            )

            # Cubature split: SKU-1003 is 20.5 kg/case -> 48 cases = 984 kg <= 1000 kg; 55 cases splits into 48 + 7
            split_orders = mgr_test.trigger_pio_batch(
                mode="exact",
                exact_orders=[
                    {"lines": [{"item_number": "SKU-1003", "cases_needed": 55}]}
                ],
            )
            assert len(split_orders) == 2
            persisted_after_split = _fetch_pios_with_lines(mgr_test)
            split_slice = persisted_after_split[-2:]
            assert split_slice[0][1] == [("SKU-1003", 48)]
            assert split_slice[1][1] == [("SKU-1003", 7)]

            with mgr_test.db.unit_of_work() as uow:
                st_after_exact = uow.states.get_by_id(mgr_test._active_state_id)
                assert st_after_exact is not None
                assert st_after_exact.rng_state_json == rng_before

            # Statistical PRNG stream must remain identical to untouched control manager
            stat_test = mgr_test.trigger_pio_batch(count=3, mode="statistical")
            stat_ctrl = mgr_ctrl.trigger_pio_batch(count=3, mode="statistical")

            test_tail = _fetch_pios_with_lines(mgr_test)[-3:]
            ctrl_tail = _fetch_pios_with_lines(mgr_ctrl)[-3:]
            assert [o.pio_number for o in stat_test] == [o.pio_number for o, _ in test_tail]
            assert [o.pio_number for o in stat_ctrl] == [o.pio_number for o, _ in ctrl_tail]
            assert [lines for _, lines in test_tail] == [lines for _, lines in ctrl_tail]

            with (
                mgr_test.db.unit_of_work() as uow_t,
                mgr_ctrl.db.unit_of_work() as uow_c,
            ):
                rng_t = uow_t.states.get_by_id(mgr_test._active_state_id).rng_state_json
                rng_c = uow_c.states.get_by_id(mgr_ctrl._active_state_id).rng_state_json
                assert rng_t == rng_c
        finally:
            if mgr_test.is_running:
                mgr_test.pause()
            if mgr_ctrl.is_running:
                mgr_ctrl.pause()

    def test_trigger_pio_batch_error_paths(
        self, loaded_manager: SimulationManager, tmp_path: Path
    ):
        with pytest.raises(ValueError, match="exact_orders"):
            loaded_manager.trigger_pio_batch(mode="exact", exact_orders=[])

        with pytest.raises(ValueError, match="exact_orders"):
            loaded_manager.trigger_pio_batch(mode="exact")

        with pytest.raises(ValueError, match="exact_orders"):
            loaded_manager.trigger_pio_batch(
                mode="statistical",
                exact_orders=[{"lines": [{"item_number": "SKU-1001", "cases_needed": 1}]}],
            )

        with pytest.raises(UnknownPIOStrategyError):
            loaded_manager.trigger_pio_batch(
                mode="statistical",
                strategy_name="unknown_strategy_name",
            )

        # Build a valid YAML config whose target_outbound_cubature cannot hold even 1 case of SKU-1003 (20.5 kg)
        raw_cfg = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
        raw_cfg["cubatures"].append(
            {
                "name": "CUB-TIGHT-OUTBOUND",
                "loading_aid_code": "PALLET-EURO",
                "max_base_area_m2": 0.96,
                "max_height_m": 1.8,
                "max_total_volume_m3": 1.8,
                "max_load_volume_m3": 1.75,
                "max_weight_kg": 10.0,
            }
        )
        raw_cfg["pio_generator"]["target_outbound_cubature"] = "CUB-TIGHT-OUTBOUND"
        tight_yaml = tmp_path / "tight_cubature.yaml"
        tight_yaml.write_text(yaml.safe_dump(raw_cfg), encoding="utf-8")

        tight_mgr = SimulationManager(db_url=tmp_path / "tight_cubature.db")
        try:
            tight_mgr.load_config(tight_yaml)
            tight_mgr.create_state("default_warehouse", "tight_state")
            with pytest.raises(IncompatibleCubatureError):
                tight_mgr.trigger_pio_batch(
                    mode="exact",
                    exact_orders=[
                        {"lines": [{"item_number": "SKU-1003", "cases_needed": 1}]}
                    ],
                )
        finally:
            if tight_mgr.is_running:
                tight_mgr.pause()

    def test_trigger_pio_batch_staggered_statistical_and_exact_with_scheduler_progression(
        self, loaded_manager: SimulationManager
    ):
        loaded_manager.update_pio_config(auto_generate_pios=False)

        # Exact batch: 2 unpinned (2 cases SKU-1001 => duration = 2*8 + 20 = 36s) + 1 pinned (lead=5s)
        exact_orders = loaded_manager.trigger_pio_batch(
            mode="exact",
            planned_start_lead_time_s=30.0,
            staging_slack_time_s=300.0,
            max_concurrent_orders=1,
            stagger_gap_s=20.0,
            exact_orders=[
                ExactOrderSpec(
                    lines=[ExactOrderLineSpec(item_number="SKU-1001", cases_needed=2)]
                ),
                ExactOrderSpec(
                    lines=[ExactOrderLineSpec(item_number="SKU-1001", cases_needed=2)],
                    planned_start_lead_time_s=5.0,
                ),
                ExactOrderSpec(
                    lines=[ExactOrderLineSpec(item_number="SKU-1001", cases_needed=2)]
                ),
            ],
        )
        assert len(exact_orders) == 3

        unpinned_1, pinned, unpinned_2 = exact_orders
        assert unpinned_1.planned_start_time == pytest.approx(30.0)
        assert unpinned_1.estimated_duration == pytest.approx(36.0)
        assert unpinned_1.planned_finish_time == pytest.approx(66.0)
        assert unpinned_1.latest_finish_time == pytest.approx(366.0)

        assert pinned.planned_start_time == pytest.approx(5.0)
        assert pinned.estimated_duration == pytest.approx(36.0)
        assert pinned.planned_finish_time == pytest.approx(41.0)
        assert pinned.latest_finish_time == pytest.approx(341.0)

        assert unpinned_2.planned_start_time == pytest.approx(86.0)
        assert unpinned_2.estimated_duration == pytest.approx(36.0)
        assert unpinned_2.planned_finish_time == pytest.approx(122.0)
        assert unpinned_2.latest_finish_time == pytest.approx(422.0)

        # Step cleanly to t=40.0 -> pinned (5.0) and unpinned_1 (30.0) start picking; unpinned_2 (86.0) waits
        loaded_manager.step(40.0)
        by_num_40 = {o.pio_number: o for o, _ in _fetch_pios_with_lines(loaded_manager)}
        assert len(by_num_40) == 3

        assert by_num_40[pinned.pio_number].actual_start_time is not None
        assert by_num_40[pinned.pio_number].status not in (
            OrderStatus.PLANNED,
            OrderStatus.RELEASED,
        )
        assert by_num_40[unpinned_1.pio_number].actual_start_time is not None
        assert by_num_40[unpinned_1.pio_number].status not in (
            OrderStatus.PLANNED,
            OrderStatus.RELEASED,
        )
        assert by_num_40[unpinned_2.pio_number].actual_start_time is None
        assert by_num_40[unpinned_2.pio_number].status in (
            OrderStatus.PLANNED,
            OrderStatus.RELEASED,
        )

        # Step past t=90.0 -> unpinned_2 crosses planned_start=86.0 and starts picking
        loaded_manager.step(50.0)
        by_num_90 = {o.pio_number: o for o, _ in _fetch_pios_with_lines(loaded_manager)}
        assert by_num_90[unpinned_2.pio_number].actual_start_time is not None
        assert by_num_90[unpinned_2.pio_number].actual_start_time >= 86.0
        assert by_num_90[unpinned_2.pio_number].status not in (
            OrderStatus.PLANNED,
            OrderStatus.RELEASED,
        )

        # Staggered statistical batch on fresh reset state (sim_time=0.0)
        loaded_manager.restart_state()
        loaded_manager.update_pio_config(auto_generate_pios=False)
        stat_orders = loaded_manager.trigger_pio_batch(
            count=4,
            mode="statistical",
            sku_count_distribution="FIXED",
            avg_items_needed=1.0,
            cases_per_item_distribution="FIXED",
            avg_cases_per_item=3.0,
            planned_start_lead_time_s=50.0,
            staging_slack_time_s=200.0,
            max_concurrent_orders=2,
            stagger_gap_s=15.0,
        )
        assert len(stat_orders) == 4
        # 2 lanes: first 2 start at 50.0, next 2 start at lane_finish + 15.0
        assert stat_orders[0].planned_start_time == pytest.approx(50.0)
        assert stat_orders[1].planned_start_time == pytest.approx(50.0)
        assert stat_orders[2].planned_start_time == pytest.approx(
            stat_orders[0].planned_finish_time + 15.0
        )
        assert stat_orders[3].planned_start_time == pytest.approx(
            stat_orders[1].planned_finish_time + 15.0
        )
        for order in stat_orders:
            assert order.latest_finish_time - order.planned_finish_time == pytest.approx(
                200.0
            )

    def test_trigger_pio_batch_staggered_statistical_prng_invariance_and_validation(
        self, tmp_path: Path
    ):
        mgr_stagger = SimulationManager(db_url=tmp_path / "stagger_prng.db")
        mgr_plain = SimulationManager(db_url=tmp_path / "plain_prng.db")
        try:
            mgr_stagger.load_config(CONFIG_PATH)
            mgr_plain.load_config(CONFIG_PATH)
            mgr_stagger.create_state("default_warehouse", "stagger_state", master_seed=42)
            mgr_plain.create_state("default_warehouse", "plain_state", master_seed=42)

            mgr_stagger.update_pio_config(auto_generate_pios=False)
            mgr_plain.update_pio_config(auto_generate_pios=False)

            mgr_stagger.step(10.0)
            mgr_plain.step(10.0)

            staggered_orders = mgr_stagger.trigger_pio_batch(
                count=4,
                mode="statistical",
                max_concurrent_orders=2,
                stagger_gap_s=15.0,
            )
            plain_orders = mgr_plain.trigger_pio_batch(
                count=4,
                mode="statistical",
                max_concurrent_orders=None,
            )

            assert [o.pio_number for o in staggered_orders] == [
                o.pio_number for o in plain_orders
            ]
            staggered_lines = [lines for _, lines in _fetch_pios_with_lines(mgr_stagger)]
            plain_lines = [lines for _, lines in _fetch_pios_with_lines(mgr_plain)]
            assert staggered_lines == plain_lines

            # Un-staggered orders share identical start time; staggered orders distribute across 2 lanes
            assert len({o.planned_start_time for o in plain_orders}) == 1
            assert staggered_orders[2].planned_start_time > plain_orders[2].planned_start_time

            with (
                mgr_stagger.db.unit_of_work() as uow_s,
                mgr_plain.db.unit_of_work() as uow_p,
            ):
                rng_s = uow_s.states.get_by_id(mgr_stagger._active_state_id).rng_state_json
                rng_p = uow_p.states.get_by_id(mgr_plain._active_state_id).rng_state_json
                assert rng_s == rng_p

            # Invalid concurrency/stagger inputs raise ValueError immediately
            for bad_kwargs in (
                {"max_concurrent_orders": 0},
                {"max_concurrent_orders": -1},
                {"stagger_gap_s": -0.5},
                {"stagger_gap_s": float("nan")},
                {"stagger_gap_s": float("inf")},
                {"stagger_gap_s": 10.0},
            ):
                with pytest.raises(ValueError):
                    mgr_stagger.trigger_pio_batch(
                        count=1, mode="statistical", **bad_kwargs
                    )
        finally:
            if mgr_stagger.is_running:
                mgr_stagger.pause()
            if mgr_plain.is_running:
                mgr_plain.pause()


class TestLifecycleConfigSync:
    """Tests ensuring SimulationManager._config and get_pio_config() remain synced across lifecycle transitions."""

    def test_exact_queue_exhaustion_syncs_config_and_disables_auto_generation(
        self, loaded_manager: SimulationManager
    ):
        loaded_manager.update_pio_config(
            auto_mode="exact_queue",
            order_arrival_interval_s=30.0,
            exact_wave_queue=[
                [{"lines": [{"item_number": "SKU-1001", "cases_needed": 2}]}],
                [{"lines": [{"item_number": "SKU-1002", "cases_needed": 3}]}],
            ],
            queue_exhausted_behavior="stop",
        )

        # Wave 0 fires at t=0.0, Wave 1 (final) fires at t=30.0
        loaded_manager.step(1.0)
        mid_cfg = loaded_manager.get_pio_config()
        assert mid_cfg.exact_wave_cursor == 1
        assert mid_cfg.remaining_exact_waves == 1
        assert mid_cfg.pio_config.auto_generate_pios is True

        loaded_manager.step(30.0)
        assert loaded_manager._config.pio_generator.auto_generate_pios is False

        exhausted_cfg = loaded_manager.get_pio_config()
        assert exhausted_cfg.pio_config.auto_generate_pios is False
        assert exhausted_cfg.exact_wave_cursor == 2
        assert exhausted_cfg.remaining_exact_waves == 0
        assert exhausted_cfg.next_wave_sim_time is None

        count_at_exhaustion = len(_fetch_pios_with_lines(loaded_manager))
        assert count_at_exhaustion == 2
        loaded_manager.step(120.0)
        assert len(_fetch_pios_with_lines(loaded_manager)) == count_at_exhaustion

    def test_save_and_resume_state_preserves_modified_pio_config(self, temp_db_path: Path):
        mgr1 = SimulationManager(db_url=temp_db_path)
        try:
            mgr1.load_config(CONFIG_PATH)
            st = mgr1.create_state("default_warehouse", "persisted_pio_cfg")
            mgr1.step(1.0)

            mgr1.update_pio_config(
                auto_mode="exact_queue",
                order_arrival_interval_s=77.0,
                avg_items_needed_per_order=2.0,
                exact_wave_queue=[
                    [{"lines": [{"item_number": "SKU-1001", "cases_needed": 2}]}],
                    [{"lines": [{"item_number": "SKU-2002", "cases_needed": 4}]}],
                ],
                queue_exhausted_behavior="fallback_statistical",
            )
            # Advance past wave 0 at t=78.0 so exact_wave_cursor == 1
            mgr1.step(78.0)
            mgr1.save_state("before_resume")
            state_id = st.state_id
        finally:
            if mgr1.is_running:
                mgr1.pause()

        # Brand new SimulationManager pointing to the same SQLite DB
        mgr2 = SimulationManager(db_url=temp_db_path)
        try:
            mgr2.resume_state(state_id)
            resumed_snap = mgr2.get_pio_config()

            for pio_cfg in (
                resumed_snap.pio_config,
                mgr2._config.pio_generator,
            ):
                assert pio_cfg.order_arrival_interval_s == pytest.approx(77.0)
                assert pio_cfg.auto_mode == "exact_queue"
                assert pio_cfg.avg_items_needed_per_order == pytest.approx(2.0)
                assert pio_cfg.queue_exhausted_behavior == "fallback_statistical"
                assert len(pio_cfg.exact_wave_queue) == 2
                assert pio_cfg.exact_wave_queue[0][0].lines[0].item_number == "SKU-1001"
                assert pio_cfg.exact_wave_queue[1][0].lines[0].item_number == "SKU-2002"

            assert resumed_snap.exact_wave_cursor == 1
            assert resumed_snap.remaining_exact_waves == 1

            # Stepping past next wave executes wave 1 from the resumed exact queue
            before_count = len(_fetch_pios_with_lines(mgr2))
            mgr2.step(77.0)
            after_orders = _fetch_pios_with_lines(mgr2)
            assert len(after_orders) == before_count + 1
            assert after_orders[-1][1] == [("SKU-2002", 4)]
        finally:
            if mgr2.is_running:
                mgr2.pause()

    def test_revert_rewind_and_restart_restore_historical_pio_config(
        self, loaded_manager: SimulationManager
    ):
        # Capture baseline config at t=0.0 and save checkpoint before config change at t=20s
        loaded_manager.step(20.0)
        loaded_manager.save_state("ckpt_20s")

        # Advance to t=50s and apply live PIO config modification
        loaded_manager.step(30.0)
        assert loaded_manager.get_pio_config().sim_time == pytest.approx(50.0)
        loaded_manager.update_pio_config(
            auto_mode="exact_repeat",
            order_arrival_interval_s=55.0,
            avg_items_needed_per_order=2.0,
            exact_orders=[{"lines": [{"item_number": "SKU-2003", "cases_needed": 3}]}],
        )

        # Advance to t=70s, save checkpoint, then advance to t=200s and mutate config again
        loaded_manager.step(20.0)
        ckpt_70 = loaded_manager.save_state("ckpt_70s")
        loaded_manager.step(130.0)
        assert loaded_manager.get_pio_config().sim_time == pytest.approx(200.0)
        loaded_manager.update_pio_config(
            auto_generate_pios=False,
            order_arrival_interval_s=99.0,
        )

        # 1. revert_to_checkpoint(ckpt_70) restores the t=70s config
        loaded_manager.revert_to_checkpoint(
            ckpt_70.checkpoint_id, prune_future_checkpoints=False
        )
        reverted_snap = loaded_manager.get_pio_config()
        assert reverted_snap.sim_time == pytest.approx(70.0)
        for pio_cfg in (
            reverted_snap.pio_config,
            loaded_manager._config.pio_generator,
        ):
            assert pio_cfg.auto_generate_pios is True
            assert pio_cfg.auto_mode == "exact_repeat"
            assert pio_cfg.order_arrival_interval_s == pytest.approx(55.0)
            assert pio_cfg.avg_items_needed_per_order == pytest.approx(2.0)
            assert len(pio_cfg.exact_orders) == 1
            assert pio_cfg.exact_orders[0].lines[0].item_number == "SKU-2003"

        # 2. rewind_to_time(25.0) rewinds before the t=50s config change
        loaded_manager.rewind_to_time(25.0)
        rewound_snap = loaded_manager.get_pio_config()
        assert rewound_snap.sim_time == pytest.approx(25.0)
        for pio_cfg in (
            rewound_snap.pio_config,
            loaded_manager._config.pio_generator,
        ):
            assert pio_cfg.auto_generate_pios is True
            assert pio_cfg.auto_mode == "statistical"
            assert pio_cfg.order_arrival_interval_s == pytest.approx(180.0)
            assert pio_cfg.avg_items_needed_per_order == pytest.approx(4.0)
            assert pio_cfg.exact_orders == []

        # 3. Modify config, step forward, then restart_state() -> restores t=0s genesis config
        loaded_manager.update_pio_config(
            auto_generate_pios=False,
            order_arrival_interval_s=120.0,
        )
        loaded_manager.step(15.0)
        loaded_manager.restart_state()

        restarted_snap = loaded_manager.get_pio_config()
        assert restarted_snap.sim_time == pytest.approx(0.0)
        assert restarted_snap.next_wave_sim_time == pytest.approx(0.0)
        for pio_cfg in (
            restarted_snap.pio_config,
            loaded_manager._config.pio_generator,
        ):
            assert pio_cfg.auto_generate_pios is True
            assert pio_cfg.auto_mode == "statistical"
            assert pio_cfg.order_arrival_interval_s == pytest.approx(180.0)
            assert pio_cfg.avg_items_needed_per_order == pytest.approx(4.0)
            assert pio_cfg.exact_orders == []

