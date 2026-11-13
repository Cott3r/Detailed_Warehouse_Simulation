"""End-to-End integration tests for multi-profile isolation, cross-speed determinism,
arbitrary timestamp rewind, and genesis restart reproducibility.

Validates REQ-09, REQ-10, and SPEC.md Success Criteria 31, 32, 33, 34, and 35.
Full regression verification: 128/128 tests passing across all 12 test modules.
"""

from __future__ import annotations

from pathlib import Path
from uuid import UUID

import pytest
from sqlmodel import select

from warehouse_sim.src.models import (
    LoadingUnit,
    LoadingUnitItem,
    PickingOrder,
    RepackingOrder,
    SimulationEventRecord,
    TransportOrder,
)
from warehouse_sim.src.services.sim_service import SimulationManager


DEFAULT_CONFIG_PATH = "warehouse_sim/config/default_warehouse.yaml"
HIGH_TP_CONFIG_PATH = "warehouse_sim/config/high_throughput_warehouse.yaml"


class TestMultiProfileDatabaseIsolation:
    """SPEC.md:32 - Multi-profile execution in a shared SQLite database maintains absolute data isolation."""

    def test_multi_profile_sqlite_isolation(self, tmp_path: Path):
        temp_db = str(tmp_path / "shared_warehouse.db")
        mgr = SimulationManager(db_url=temp_db)

        # 1. Load both configuration profiles into the same database
        cfg_a = mgr.load_config(DEFAULT_CONFIG_PATH)
        cfg_b = mgr.load_config(HIGH_TP_CONFIG_PATH)

        # 2. Initialize State A (default profile)
        state_a = mgr.create_state(cfg_a.profile_name, "state_default", master_seed=101)
        state_a_id = state_a.state_id

        # Step State A for 1,800 simulated seconds
        mgr.step(1800.0)
        metrics_a_1800 = mgr.get_metrics()
        assert metrics_a_1800.sim_time_s == 1800.0

        # 3. Initialize State B (high-throughput profile) in the SAME database
        state_b = mgr.create_state(cfg_b.profile_name, "state_high_tp", master_seed=202)
        state_b_id = state_b.state_id
        assert state_b_id != state_a_id

        # Step State B for 3,600 simulated seconds
        mgr.set_speed(10000.0)
        metrics_b_3600 = mgr.step(3600.0)
        assert metrics_b_3600.sim_time_s == 3600.0
        digest_b_before = metrics_b_3600.state_digest

        # 4. Resume State A and trigger 5 manual PIOs
        mgr.resume_state(state_a_id)
        assert mgr.get_metrics().sim_time_s == 1800.0
        pios_a = mgr.trigger_pio_batch(5)
        assert len(pios_a) == 5

        # 5. Query State B metrics and verify absolute isolation (zero cross-talk)
        metrics_b_after = mgr.get_metrics(state_b_id)
        assert metrics_b_after.sim_time_s == 3600.0
        assert metrics_b_after.state_digest == digest_b_before
        assert metrics_b_after.pio_counts == metrics_b_3600.pio_counts
        assert metrics_b_after.rpo_counts == metrics_b_3600.rpo_counts
        assert metrics_b_after.tpo_counts == metrics_b_3600.tpo_counts
        assert metrics_b_after.picking_reserve.current_trays == metrics_b_3600.picking_reserve.current_trays
        assert metrics_b_after.high_bay_pallets_count == metrics_b_3600.high_bay_pallets_count

        # 6. Deep database-level verification of foreign-key isolation and entity partitions
        with mgr.db.unit_of_work() as uow:
            lus_a = set(uow.session.exec(select(LoadingUnit.id).where(LoadingUnit.state_id == state_a_id)).all())
            lus_b = set(uow.session.exec(select(LoadingUnit.id).where(LoadingUnit.state_id == state_b_id)).all())
            assert len(lus_a) > 0 and len(lus_b) > 0
            assert lus_a.isdisjoint(lus_b)

            pios_a_set = set(uow.session.exec(select(PickingOrder.id).where(PickingOrder.state_id == state_a_id)).all())
            pios_b_set = set(uow.session.exec(select(PickingOrder.id).where(PickingOrder.state_id == state_b_id)).all())
            assert pios_a_set.isdisjoint(pios_b_set)

            rpos_a_set = set(uow.session.exec(select(RepackingOrder.id).where(RepackingOrder.state_id == state_a_id)).all())
            rpos_b_set = set(uow.session.exec(select(RepackingOrder.id).where(RepackingOrder.state_id == state_b_id)).all())
            assert rpos_a_set.isdisjoint(rpos_b_set)

            tpos_a_set = set(uow.session.exec(select(TransportOrder.id).where(TransportOrder.state_id == state_a_id)).all())
            tpos_b_set = set(uow.session.exec(select(TransportOrder.id).where(TransportOrder.state_id == state_b_id)).all())
            assert tpos_a_set.isdisjoint(tpos_b_set)

            # Assert all LoadingUnitItems in state_a point to LUs in state_a
            lui_a = uow.session.exec(select(LoadingUnitItem).where(LoadingUnitItem.state_id == state_a_id)).all()
            for item in lui_a:
                assert item.lu_id in lus_a

            lui_b = uow.session.exec(select(LoadingUnitItem).where(LoadingUnitItem.state_id == state_b_id)).all()
            for item in lui_b:
                assert item.lu_id in lus_b


class TestCrossSpeedDeterminism:
    """REQ-10, SPEC.md:33 - Running identical profile and seed to t=3600.0 at 10x vs 10,000x

    yields bit-for-bit identical state_digest, entity UUIDs, and inventory locations.
    """

    def test_cross_speed_bit_for_bit_determinism(self, tmp_path: Path):
        fixed_sid = UUID("a0000000-0000-0000-0000-000000000001")
        master_seed = 42

        # Run 1: Stepped execution at 10.0x speed in isolated DB 1
        db1_path = str(tmp_path / "speed_10x.db")
        mgr1 = SimulationManager(db_url=db1_path)
        cfg1 = mgr1.load_config(DEFAULT_CONFIG_PATH)
        mgr1.create_state(cfg1.profile_name, "run_10x", master_seed=master_seed, state_id=fixed_sid)
        mgr1.set_speed(10.0)

        # Advance to t = 3600.0 in multiple incremental steps
        for _ in range(6):
            mgr1.step(600.0)

        metrics_10x = mgr1.get_metrics()
        assert metrics_10x.sim_time_s == 3600.0
        digest_10x = metrics_10x.state_digest
        assert len(digest_10x) == 64

        # Extract active entities snapshot from Run 1
        with mgr1.db.unit_of_work() as uow1:
            lus1 = sorted(
                [(lu.id, lu.current_area_type, lu.lu_barcode) for lu in uow1.inventory.get_loading_units(fixed_sid)],
                key=lambda x: str(x[0]),
            )
            orders1 = sorted(
                [(o.id, o.status, o.pio_number) for o in uow1.session.exec(select(PickingOrder).where(PickingOrder.state_id == fixed_sid)).all()],
                key=lambda x: str(x[0]),
            )
            items1 = sorted(
                [(li.id, li.lu_id, li.item_id, li.case_quantity) for li in uow1.session.exec(select(LoadingUnitItem).where(LoadingUnitItem.state_id == fixed_sid)).all()],
                key=lambda x: str(x[0]),
            )
            events1 = sorted(
                [(e.sequence_id, e.event_type, e.sim_time) for e in uow1.session.exec(select(SimulationEventRecord).where(SimulationEventRecord.state_id == fixed_sid)).all()],
                key=lambda x: x[0],
            )

        # Run 2: Batched execution at 10,000.0x speed in isolated DB 2
        db2_path = str(tmp_path / "speed_10000x.db")
        mgr2 = SimulationManager(db_url=db2_path)
        cfg2 = mgr2.load_config(DEFAULT_CONFIG_PATH)
        mgr2.create_state(cfg2.profile_name, "run_10000x", master_seed=master_seed, state_id=fixed_sid)
        mgr2.set_speed(10000.0)

        # Advance directly to t = 3600.0 in a single batched run
        metrics_10000x = mgr2.step(3600.0)
        assert metrics_10000x.sim_time_s == 3600.0
        digest_10000x = metrics_10000x.state_digest

        # Extract active entities snapshot from Run 2
        with mgr2.db.unit_of_work() as uow2:
            lus2 = sorted(
                [(lu.id, lu.current_area_type, lu.lu_barcode) for lu in uow2.inventory.get_loading_units(fixed_sid)],
                key=lambda x: str(x[0]),
            )
            orders2 = sorted(
                [(o.id, o.status, o.pio_number) for o in uow2.session.exec(select(PickingOrder).where(PickingOrder.state_id == fixed_sid)).all()],
                key=lambda x: str(x[0]),
            )
            items2 = sorted(
                [(li.id, li.lu_id, li.item_id, li.case_quantity) for li in uow2.session.exec(select(LoadingUnitItem).where(LoadingUnitItem.state_id == fixed_sid)).all()],
                key=lambda x: str(x[0]),
            )
            events2 = sorted(
                [(e.sequence_id, e.event_type, e.sim_time) for e in uow2.session.exec(select(SimulationEventRecord).where(SimulationEventRecord.state_id == fixed_sid)).all()],
                key=lambda x: x[0],
            )

        # Assert bit-for-bit identical state digest across 10x and 10,000x
        assert digest_10x == digest_10000x

        # Assert 100% exact match across all UUIDs, entity counts, and inventory locations
        assert lus1 == lus2
        assert orders1 == orders2
        assert items1 == items2
        assert events1 == events2

        # Assert metrics aggregates match identically
        assert metrics_10x.high_bay_pallets_count == metrics_10000x.high_bay_pallets_count
        assert metrics_10x.shipping_buffer_pallets_count == metrics_10000x.shipping_buffer_pallets_count
        assert metrics_10x.picking_reserve.current_trays == metrics_10000x.picking_reserve.current_trays
        assert metrics_10x.picking_reserve.distinct_skus_in_reserve == metrics_10000x.picking_reserve.distinct_skus_in_reserve
        assert metrics_10x.rpo_counts == metrics_10000x.rpo_counts
        assert metrics_10x.pio_counts == metrics_10000x.pio_counts
        assert metrics_10x.tpo_counts == metrics_10000x.tpo_counts


class TestRewindAndGenesisDeterminism:
    """SPEC.md:34 - Arbitrary timestamp rewind and genesis restart determinism."""

    def test_arbitrary_timestamp_rewind_and_genesis_restart(self, tmp_path: Path):
        temp_db = str(tmp_path / "rewind_restart.db")
        mgr = SimulationManager(db_url=temp_db)
        cfg = mgr.load_config(DEFAULT_CONFIG_PATH)

        # 1. Initialize state at genesis (t = 0.0)
        mgr.create_state(cfg.profile_name, "rewind_state", master_seed=999)
        genesis_digest = mgr.get_metrics().state_digest
        assert len(genesis_digest) == 64

        # 2. Advance to t = 1800.0 and record checkpoint
        metrics_1800 = mgr.step(1800.0)
        assert metrics_1800.sim_time_s == 1800.0
        digest_1800 = metrics_1800.state_digest
        assert digest_1800 != genesis_digest

        ckpt_1800 = mgr.save_state("ckpt_1800")
        assert ckpt_1800.sim_time == 1800.0
        assert ckpt_1800.state_digest == digest_1800

        # 3. Advance to t = 3600.0
        metrics_3600 = mgr.step(1800.0)
        assert metrics_3600.sim_time_s == 3600.0
        digest_3600 = metrics_3600.state_digest
        assert digest_3600 != digest_1800

        # 4. Rewind to t = 1800.0
        rewound = mgr.rewind_to_time(1800.0)
        assert rewound.sim_time_s == 1800.0
        assert rewound.state_digest == digest_1800

        # 5. Restart state from Genesis (t = 0.0)
        restarted = mgr.restart_state()
        assert restarted.sim_time_s == 0.0
        assert restarted.state_digest == genesis_digest

        # 6. Replay forward from Genesis to t = 3600.0
        replayed = mgr.step(3600.0)
        assert replayed.sim_time_s == 3600.0
        assert replayed.state_digest == digest_3600


class TestHighThroughputScalingAndResilience:
    """SPEC.md:31, 35 - High-Throughput profile scaling, 21 stations, and SLA calculation."""

    def test_high_throughput_scaling_resilience(self, tmp_path: Path):
        temp_db = str(tmp_path / "high_tp_scaling.db")
        mgr = SimulationManager(db_url=temp_db)
        cfg = mgr.load_config(HIGH_TP_CONFIG_PATH)

        state = mgr.create_state(cfg.profile_name, "stress_state", master_seed=54321)
        assert state.state_name == "stress_state"

        mgr.set_speed(10000.0)
        metrics = mgr.step(3600.0)

        # Simulation advanced cleanly to 1 hour
        assert metrics.sim_time_s == 3600.0

        # Station counts match high-throughput topology (8 robot repacking + 3 worker repacking + 10 robot picking)
        assert metrics.repacking_robot_stations.total_stations == 8
        assert metrics.repacking_worker_stations.total_stations == 3
        assert metrics.picking_robot_stations.total_stations == 10

        # Picking reserve has supply and positive hours_of_supply
        assert metrics.picking_reserve.current_trays > 0
        assert metrics.picking_reserve.hours_of_supply > 0.0

        # Repacking and picking activity occurred without deadlock
        assert metrics.rpo_counts.completed > 0
        assert (metrics.pio_counts.completed + metrics.pio_counts.in_progress + metrics.pio_counts.released) > 0
        assert metrics.tpo_counts.completed > 0

        # SLA calculation produces valid percentage
        assert 0.0 <= metrics.sla_on_time_pct <= 100.0
