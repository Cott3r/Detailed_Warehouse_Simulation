"""End-to-end REST & WebSocket integration tests for Phase 2 branching, unified profile tree, and extended statistics."""

from __future__ import annotations

from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlmodel import select
from starlette.testclient import TestClient

from warehouse_sim.backend.main import create_app
from warehouse_sim.backend.schemas import (
    BranchStateResponse,
    CheckpointResponse,
    CheckpointSummaryDTO,
    ProfileWithStatesDTO,
    SimulationStatisticsResponse,
    TimelineResponse,
    WarehouseSnapshotPayload,
)
from warehouse_sim.src.models import SimulationCheckpoint


@pytest.fixture
def app_and_client(tmp_path: Path):
    """Provides a FastAPI app + TestClient backed by an isolated SQLite DB and real warehouse configs."""
    db_file = tmp_path / f"branching_stats_{uuid4().hex[:8]}.db"
    app = create_app(
        db_url=f"sqlite:///{db_file}",
        config_dir=Path("warehouse_sim/config").resolve(),
    )
    with TestClient(app) as client:
        yield app, client


def _assert_extended_stats_invariants(stats: dict) -> None:
    """Assert consistency and non-negativity across all 5 extended simulation statistics."""
    hb_by_item = stats["high_bay_pallets_by_item"]
    scp_by_item = stats["scp_reserve_cases_by_item"]
    assert isinstance(hb_by_item, dict)
    assert isinstance(scp_by_item, dict)
    assert len(hb_by_item) > 0
    assert len(scp_by_item) > 0
    assert all(v >= 0 for v in hb_by_item.values())
    assert all(v >= 0 for v in scp_by_item.values())
    assert stats["high_bay_pallets_total"] == sum(hb_by_item.values())
    assert stats["scp_reserve_cases_total"] == sum(scp_by_item.values())
    assert stats["active_repacking_stations"] >= 0
    assert stats["active_tpos"] >= 0
    assert stats["active_picking_stations"] >= 0


def test_profiles_tree_genesis_creation_and_state_switching(app_and_client) -> None:
    """Tests GET /api/profiles hierarchy, explicit t=0 genesis creation, switching, and 404/422 guards."""
    app, client = app_and_client

    # 1. Create Run_Alpha on default_warehouse with explicit t=0 genesis & seed
    resp_alpha = client.post(
        "/api/profiles/load",
        json={
            "profile_name": "default_warehouse",
            "create_new": True,
            "new_state_name": "Run_Alpha",
            "master_seed": 101,
        },
    )
    assert resp_alpha.status_code == 200, resp_alpha.text
    snap_alpha = WarehouseSnapshotPayload.model_validate(resp_alpha.json())
    assert snap_alpha.sim_time == 0.0
    assert snap_alpha.run_status.value == "INITIALIZED"
    run_alpha_id = str(snap_alpha.state_id)

    # Step Run_Alpha to t=30.0 and save manual checkpoint CP_30
    step_resp = client.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "step", "step_seconds": 30.0},
    )
    assert step_resp.status_code == 200
    assert step_resp.json()["sim_time"] == pytest.approx(30.0)

    cp30_resp = client.post(
        "/api/simulation/default_warehouse/checkpoints",
        json={"checkpoint_name": "CP_30"},
    )
    assert cp30_resp.status_code == 200, cp30_resp.text
    cp30 = CheckpointResponse.model_validate(cp30_resp.json())
    assert cp30.checkpoint.checkpoint_name == "CP_30"
    assert cp30.checkpoint.sim_time == pytest.approx(30.0)

    # 2. Create Run_Beta on default_warehouse (brand-new t=0 genesis state)
    resp_beta = client.post(
        "/api/profiles/load",
        json={
            "profile_name": "default_warehouse",
            "create_new": True,
            "new_state_name": "Run_Beta",
            "master_seed": 202,
        },
    )
    assert resp_beta.status_code == 200, resp_beta.text
    snap_beta = WarehouseSnapshotPayload.model_validate(resp_beta.json())
    assert snap_beta.sim_time == 0.0
    assert snap_beta.run_status.value == "INITIALIZED"
    run_beta_id = str(snap_beta.state_id)
    assert run_beta_id != run_alpha_id

    # 3. Create HT_Run on high_throughput_warehouse
    resp_ht = client.post(
        "/api/profiles/load",
        json={
            "profile_name": "high_throughput_warehouse",
            "create_new": True,
            "new_state_name": "HT_Run",
        },
    )
    assert resp_ht.status_code == 200, resp_ht.text
    ht_state_id = resp_ht.json()["state_id"]

    # 4. Inspect GET /api/profiles hierarchy
    prof_resp = client.get("/api/profiles")
    assert prof_resp.status_code == 200
    profiles = [ProfileWithStatesDTO.model_validate(p) for p in prof_resp.json()]
    by_name = {p.profile_name: p for p in profiles}
    assert "default_warehouse" in by_name
    assert "high_throughput_warehouse" in by_name

    dw_prof = by_name["default_warehouse"]
    ht_prof = by_name["high_throughput_warehouse"]
    assert dw_prof.profile_id is not None
    assert ht_prof.profile_id is not None
    assert str(dw_prof.active_state_id) == run_beta_id
    assert str(ht_prof.active_state_id) == ht_state_id

    # Zero internal snapshot state leakage
    dw_state_names = [s.state_name for s in dw_prof.saved_states]
    assert dw_state_names == ["Run_Alpha", "Run_Beta"]
    assert all("_snapshot" not in name and "_temp" not in name for name in dw_state_names)

    alpha_dto = next(s for s in dw_prof.saved_states if s.state_name == "Run_Alpha")
    beta_dto = next(s for s in dw_prof.saved_states if s.state_name == "Run_Beta")
    assert alpha_dto.master_seed == 101
    assert beta_dto.master_seed == 202
    assert alpha_dto.speed_multiplier == pytest.approx(1.0)
    assert alpha_dto.genesis_checkpoint_id is not None
    assert beta_dto.genesis_checkpoint_id is not None

    cp30_dto = next(c for c in alpha_dto.checkpoints if c.checkpoint_name == "CP_30")
    assert cp30_dto.parent_checkpoint_id == alpha_dto.genesis_checkpoint_id

    # 5. Switch back to Run_Alpha via state_id
    switch_resp = client.post(
        "/api/profiles/load",
        json={"profile_name": "default_warehouse", "state_id": run_alpha_id},
    )
    assert switch_resp.status_code == 200, switch_resp.text
    assert switch_resp.json()["state_id"] == run_alpha_id
    assert switch_resp.json()["sim_time"] == pytest.approx(30.0)

    # 6. Validation errors: 422 on conflicting load params
    assert (
        client.post(
            "/api/profiles/load",
            json={
                "profile_name": "default_warehouse",
                "state_id": run_alpha_id,
                "checkpoint_id": str(cp30.checkpoint.checkpoint_id),
            },
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/profiles/load",
            json={
                "profile_name": "default_warehouse",
                "create_new": True,
                "state_id": run_alpha_id,
            },
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/profiles/load",
            json={
                "profile_name": "default_warehouse",
                "create_new": True,
                "checkpoint_id": str(cp30.checkpoint.checkpoint_id),
            },
        ).status_code
        == 422
    )

    # 7. 404 guards on internal snapshot state IDs and cross-profile state IDs
    with app.state.registry.db.unit_of_work() as uow:
        ckpt_row = uow.session.exec(
            select(SimulationCheckpoint).where(
                SimulationCheckpoint.id == cp30.checkpoint.checkpoint_id
            )
        ).first()
        assert ckpt_row is not None
        snapshot_state_id = str(ckpt_row.snapshot_state_id)

    for bad_state_id in (snapshot_state_id, run_alpha_id):
        target_profile = (
            "default_warehouse"
            if bad_state_id == snapshot_state_id
            else "high_throughput_warehouse"
        )
        assert (
            client.post(
                "/api/profiles/load",
                json={"profile_name": target_profile, "state_id": bad_state_id},
            ).status_code
            == 404
        )
        assert (
            client.get(
                f"/api/simulation/{target_profile}/state?state_id={bad_state_id}"
            ).status_code
            == 404
        )
        assert (
            client.get(
                f"/api/simulation/{target_profile}/timeline?state_id={bad_state_id}"
            ).status_code
            == 404
        )
        assert (
            client.get(
                f"/api/simulation/{target_profile}/zones/high_bay?state_id={bad_state_id}"
            ).status_code
            == 404
        )
        assert (
            client.get(
                f"/api/simulation/{target_profile}/orders/timeline?state_id={bad_state_id}"
            ).status_code
            == 404
        )
        assert (
            client.get(
                f"/api/simulation/{target_profile}/checkpoints?state_id={bad_state_id}"
            ).status_code
            == 404
        )
        assert (
            client.get(
                f"/api/simulation/{target_profile}/statistics?state_id={bad_state_id}"
            ).status_code
            == 404
        )


def test_live_and_historical_checkpointing(app_and_client) -> None:
    """Tests live & historical checkpoint creation via POST /checkpoints, /control, GET /checkpoints, and /timeline."""
    _, client = app_and_client

    client.post(
        "/api/profiles/load",
        json={
            "profile_name": "default_warehouse",
            "create_new": True,
            "new_state_name": "Run_Alpha",
            "master_seed": 101,
        },
    )
    client.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "step", "step_seconds": 30.0},
    )
    cp30_resp = client.post(
        "/api/simulation/default_warehouse/checkpoints",
        json={"checkpoint_name": "CP_30"},
    )
    assert cp30_resp.status_code == 200

    # Advance to t=90.0
    step90_resp = client.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "step", "step_seconds": 60.0},
    )
    assert step90_resp.status_code == 200
    assert step90_resp.json()["sim_time"] == pytest.approx(90.0)

    # Load HT profile to test cross-profile state_id guard
    ht_load = client.post(
        "/api/profiles/load",
        json={"profile_name": "high_throughput_warehouse", "create_new": True},
    )
    ht_state_id = ht_load.json()["state_id"]

    # Historical checkpoint at t=45.0 via POST /checkpoints
    hist45_resp = client.post(
        "/api/simulation/default_warehouse/checkpoints",
        json={"target_sim_time": 45.0, "checkpoint_name": "HIST_45"},
    )
    assert hist45_resp.status_code == 200, hist45_resp.text
    hist45 = CheckpointResponse.model_validate(hist45_resp.json())
    assert hist45.checkpoint.checkpoint_name == "HIST_45"
    assert hist45.checkpoint.sim_time == pytest.approx(45.0)
    assert hist45.snapshot.sim_time == pytest.approx(90.0)

    # Historical checkpoint at t=60.0 via /control save_state
    ctrl60_resp = client.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "save_state", "target_sim_time": 60.0},
    )
    assert ctrl60_resp.status_code == 200, ctrl60_resp.text
    assert ctrl60_resp.json()["sim_time"] == pytest.approx(90.0)

    # Live state must remain untouched at t=90.0
    live_resp = client.get("/api/simulation/default_warehouse/state")
    assert live_resp.status_code == 200
    assert live_resp.json()["sim_time"] == pytest.approx(90.0)

    # Verify GET /checkpoints lists all checkpoints with valid lineage
    ckpts_resp = client.get("/api/simulation/default_warehouse/checkpoints")
    assert ckpts_resp.status_code == 200
    ckpts = [CheckpointSummaryDTO.model_validate(c) for c in ckpts_resp.json()]
    by_name = {c.checkpoint_name: c for c in ckpts}
    assert {"GENESIS", "CP_30", "HIST_45", "MANUAL-60"}.issubset(by_name.keys())
    assert by_name["GENESIS"].sim_time == pytest.approx(0.0)
    assert by_name["GENESIS"].parent_checkpoint_id is None
    assert by_name["CP_30"].sim_time == pytest.approx(30.0)
    assert by_name["CP_30"].parent_checkpoint_id == by_name["GENESIS"].checkpoint_id
    assert by_name["HIST_45"].sim_time == pytest.approx(45.0)
    assert by_name["HIST_45"].parent_checkpoint_id == by_name["CP_30"].checkpoint_id
    assert by_name["MANUAL-60"].sim_time == pytest.approx(60.0)
    assert by_name["MANUAL-60"].parent_checkpoint_id == by_name["HIST_45"].checkpoint_id

    # Verify GET /timeline includes matching CHECKPOINT markers and TelemetrySample points at 45.0 & 60.0
    tl_resp = client.get("/api/simulation/default_warehouse/timeline?max_points=500")
    assert tl_resp.status_code == 200
    tl = TimelineResponse.model_validate(tl_resp.json())
    ckpt_markers = {
        m.label: m.sim_time for m in tl.markers if m.marker_type == "CHECKPOINT"
    }
    assert ckpt_markers["GENESIS"] == pytest.approx(0.0)
    assert ckpt_markers["CP_30"] == pytest.approx(30.0)
    assert ckpt_markers["HIST_45"] == pytest.approx(45.0)
    assert ckpt_markers["MANUAL-60"] == pytest.approx(60.0)

    sample_times = [round(pt.sim_time, 6) for pt in tl.series]
    assert 45.0 in sample_times
    assert 60.0 in sample_times

    # Error handling: 422 on out-of-bounds target_sim_time, 404 on cross-profile state_id
    assert (
        client.post(
            "/api/simulation/default_warehouse/checkpoints",
            json={"target_sim_time": -1.0, "checkpoint_name": "NEG"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/simulation/default_warehouse/checkpoints",
            json={"target_sim_time": 500.0, "checkpoint_name": "FUTURE"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/simulation/default_warehouse/checkpoints",
            json={"state_id": ht_state_id, "checkpoint_name": "CROSS"},
        ).status_code
        == 404
    )
    assert (
        client.get(
            f"/api/simulation/default_warehouse/checkpoints?state_id={ht_state_id}"
        ).status_code
        == 404
    )


def test_non_destructive_branching_all_entry_points(app_and_client) -> None:
    """Tests non-destructive branching across all 4 REST entry points, divergence isolation, and history cloning."""
    _, client = app_and_client

    alpha_resp = client.post(
        "/api/profiles/load",
        json={
            "profile_name": "default_warehouse",
            "create_new": True,
            "new_state_name": "Run_Alpha",
            "master_seed": 101,
        },
    )
    run_alpha_id = alpha_resp.json()["state_id"]

    # Disable auto PIOs so exact order divergence is completely deterministic
    client.put(
        "/api/simulation/default_warehouse/orders/config",
        json={"auto_generate_pios": False},
    )

    # Step to t=20.0 (creates historical telemetry & movement log) then to t=90.0
    client.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "step", "step_seconds": 20.0},
    )
    client.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "step", "step_seconds": 70.0},
    )
    hist45_resp = client.post(
        "/api/simulation/default_warehouse/checkpoints",
        json={"target_sim_time": 45.0, "checkpoint_name": "HIST_45"},
    )
    assert hist45_resp.status_code == 200
    hist45_id = hist45_resp.json()["checkpoint"]["checkpoint_id"]

    # 1. Branch via POST /checkpoints/{checkpoint_id}/branch
    branch1_resp = client.post(
        f"/api/simulation/default_warehouse/checkpoints/{hist45_id}/branch",
        json={"new_state_name": "Branch_From_45", "activate": True},
    )
    assert branch1_resp.status_code == 200, branch1_resp.text
    b1 = BranchStateResponse.model_validate(branch1_resp.json())
    assert str(b1.state.parent_state_id) == run_alpha_id
    assert str(b1.state.parent_checkpoint_id) == hist45_id
    assert b1.state.sim_time == pytest.approx(45.0)
    assert str(b1.source_checkpoint_id) == hist45_id
    assert b1.snapshot.state_id == b1.state.state_id
    branch1_id = str(b1.state.state_id)

    # Verify Run_Alpha remains intact at t=90.0 while Branch_From_45 is active
    profs = client.get("/api/profiles").json()
    dw_prof = next(p for p in profs if p["profile_name"] == "default_warehouse")
    assert dw_prof["active_state_id"] == branch1_id
    alpha_entry = next(s for s in dw_prof["saved_states"] if s["state_id"] == run_alpha_id)
    assert alpha_entry["sim_time"] == pytest.approx(90.0)

    # Generate exact PIO on Branch_From_45 and step forward; parent Run_Alpha stays isolated
    gen_resp = client.post(
        "/api/simulation/default_warehouse/orders/generate",
        json={
            "mode": "exact",
            "exact_orders": [
                {
                    "lines": [{"item_number": "SKU-3001", "cases_needed": 6}],
                    "planned_start_lead_time_s": 5.0,
                    "staging_slack_time_s": 300.0,
                }
            ],
        },
    )
    assert gen_resp.status_code == 200, gen_resp.text
    branched_pio = gen_resp.json()["pio_numbers"][0]

    step_b1 = client.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "step", "step_seconds": 30.0},
    )
    assert step_b1.status_code == 200
    assert step_b1.json()["sim_time"] == pytest.approx(75.0)

    branch_orders = client.get("/api/simulation/default_warehouse/orders/timeline").json()
    alpha_orders = client.get(
        f"/api/simulation/default_warehouse/orders/timeline?state_id={run_alpha_id}"
    ).json()
    assert any(o["pio_number"] == branched_pio for o in branch_orders["orders"])
    assert not any(o["pio_number"] == branched_pio for o in alpha_orders["orders"])

    # Verify cloned historical MovementLog & TelemetrySample at t=20.0 on Branch_From_45
    replay_20 = client.get("/api/simulation/default_warehouse/state?sim_time=20.0")
    assert replay_20.status_code == 200
    replay_20_data = replay_20.json()
    assert replay_20_data["mode"] == "REPLAY"
    assert replay_20_data["sim_time"] == pytest.approx(20.0)
    assert replay_20_data["high_bay_zone"]["total_pallets"] > 0

    b1_tl = client.get("/api/simulation/default_warehouse/timeline?max_points=500").json()
    b1_times = [round(pt["sim_time"], 6) for pt in b1_tl["series"]]
    assert 20.0 in b1_times
    assert 45.0 in b1_times
    assert any(t > 45.0 for t in b1_times)

    # 2. Branch via POST /states/branch at mid-interval t=52.5 (activate=False, then activate=True)
    inactive_branch_resp = client.post(
        "/api/simulation/default_warehouse/states/branch",
        json={
            "target_sim_time": 52.5,
            "new_state_name": "Branch_Inactive_52_5",
            "checkpoint_name": "CP_52_5",
            "state_id": run_alpha_id,
            "activate": False,
        },
    )
    assert inactive_branch_resp.status_code == 200, inactive_branch_resp.text
    b_inactive = BranchStateResponse.model_validate(inactive_branch_resp.json())
    assert b_inactive.state.sim_time == pytest.approx(52.5)
    assert str(b_inactive.state.parent_state_id) == run_alpha_id

    # Active state must NOT have flipped
    profs_after_inactive = client.get("/api/profiles").json()
    dw_after_inactive = next(
        p for p in profs_after_inactive if p["profile_name"] == "default_warehouse"
    )
    assert dw_after_inactive["active_state_id"] == branch1_id

    # Now activate=True at t=52.5
    active_branch_resp = client.post(
        "/api/simulation/default_warehouse/states/branch",
        json={
            "target_sim_time": 52.5,
            "new_state_name": "Branch_Active_52_5",
            "state_id": run_alpha_id,
            "activate": True,
        },
    )
    assert active_branch_resp.status_code == 200, active_branch_resp.text
    b_active = BranchStateResponse.model_validate(active_branch_resp.json())
    assert b_active.state.sim_time == pytest.approx(52.5)

    profs_after_active = client.get("/api/profiles").json()
    dw_after_active = next(
        p for p in profs_after_active if p["profile_name"] == "default_warehouse"
    )
    assert dw_after_active["active_state_id"] == str(b_active.state.state_id)

    # Out-of-bounds target_sim_time on /states/branch -> 422
    assert (
        client.post(
            "/api/simulation/default_warehouse/states/branch",
            json={"target_sim_time": 500.0, "state_id": run_alpha_id},
        ).status_code
        == 422
    )

    # 3. Branch via POST /api/profiles/load with checkpoint_id
    load_branch_resp = client.post(
        "/api/profiles/load",
        json={
            "profile_name": "default_warehouse",
            "checkpoint_id": hist45_id,
            "new_state_name": "Branch_Via_Load",
        },
    )
    assert load_branch_resp.status_code == 200, load_branch_resp.text
    load_branch_snap = load_branch_resp.json()
    assert load_branch_snap["sim_time"] == pytest.approx(45.0)
    assert load_branch_snap["state_name"] == "Branch_Via_Load"

    # 4. Branch via POST /control action="branch" AND omitted-body POST /checkpoints/{id}/branch
    ctrl_branch_resp = client.post(
        "/api/simulation/default_warehouse/control",
        json={
            "action": "branch",
            "checkpoint_id": hist45_id,
            "new_state_name": "Branch_Via_Control",
        },
    )
    assert ctrl_branch_resp.status_code == 200, ctrl_branch_resp.text
    assert ctrl_branch_resp.json()["sim_time"] == pytest.approx(45.0)
    assert ctrl_branch_resp.json()["state_name"] == "Branch_Via_Control"

    omitted_body_resp = client.post(
        f"/api/simulation/default_warehouse/checkpoints/{hist45_id}/branch"
    )
    assert omitted_body_resp.status_code == 200, omitted_body_resp.text
    assert omitted_body_resp.json()["state"]["sim_time"] == pytest.approx(45.0)

    # 5. Cross-profile checkpoint branch guard -> 404
    client.post(
        "/api/profiles/load",
        json={"profile_name": "high_throughput_warehouse", "create_new": True},
    )
    cross_branch = client.post(
        f"/api/simulation/high_throughput_warehouse/checkpoints/{hist45_id}/branch",
        json={},
    )
    assert cross_branch.status_code == 404


def test_websocket_state_switch_genesis_branch_and_historical_checkpoint(
    app_and_client,
) -> None:
    """Tests WebSocket REPLAY preservation during historical save and LIVE broadcast on genesis/branch."""
    _, client = app_and_client

    base_resp = client.post(
        "/api/profiles/load",
        json={
            "profile_name": "default_warehouse",
            "create_new": True,
            "new_state_name": "WS_Base",
        },
    )
    assert base_resp.status_code == 200
    base_state_id = base_resp.json()["state_id"]

    step_resp = client.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "step", "step_seconds": 25.0},
    )
    assert step_resp.status_code == 200

    with client.websocket_connect("/ws/simulation/default_warehouse") as ws:
        initial = ws.receive_json()
        assert initial["state_id"] == base_state_id
        assert initial["sim_time"] == pytest.approx(25.0)
        assert initial["mode"] == "LIVE"

        # Enter REPLAY mode
        ws.send_json({"action": "scrub", "sim_time": 10.0})
        scrub_10 = ws.receive_json()
        assert scrub_10["mode"] == "REPLAY"
        assert scrub_10["sim_time"] == pytest.approx(10.0)

        # Save historical checkpoint at t=20.0 while WS is in REPLAY mode
        ckpt_resp = client.post(
            "/api/simulation/default_warehouse/checkpoints",
            json={"target_sim_time": 20.0, "checkpoint_name": "WS_HIST_20"},
        )
        assert ckpt_resp.status_code == 200
        hist20_id = ckpt_resp.json()["checkpoint"]["checkpoint_id"]

        # WS must remain cleanly in REPLAY mode (no unexpected LIVE frame pushed ahead of scrub)
        ws.send_json({"action": "scrub", "sim_time": 15.0})
        scrub_15 = ws.receive_json()
        assert scrub_15["mode"] == "REPLAY"
        assert scrub_15["sim_time"] == pytest.approx(15.0)

        # Create a brand-new t=0 genesis state while WS is connected
        genesis_resp = client.post(
            "/api/profiles/load",
            json={
                "profile_name": "default_warehouse",
                "create_new": True,
                "new_state_name": "WS_Genesis_New",
            },
        )
        assert genesis_resp.status_code == 200
        genesis_id = genesis_resp.json()["state_id"]

        # Must immediately broadcast paused INITIALIZED t=0 frame and reset session to LIVE
        ws_genesis_raw = ws.receive_text()
        assert len(ws_genesis_raw.encode("utf-8")) < 100 * 1024
        ws_genesis = WarehouseSnapshotPayload.model_validate_json(ws_genesis_raw)
        assert str(ws_genesis.state_id) == genesis_id
        assert ws_genesis.sim_time == pytest.approx(0.0)
        assert ws_genesis.run_status.value == "INITIALIZED"
        assert ws_genesis.mode == "LIVE"

        # Confirm session was reset to LIVE (subsequent step broadcasts to the new genesis state)
        ws.send_json({"action": "step", "step_seconds": 10.0})
        ws_stepped = ws.receive_json()
        assert ws_stepped["mode"] == "LIVE"
        assert ws_stepped["state_id"] == genesis_id
        assert ws_stepped["sim_time"] == pytest.approx(10.0)

        # Trigger branching from WS_HIST_20 while WS is connected -> immediate broadcast
        branch_resp = client.post(
            f"/api/simulation/default_warehouse/checkpoints/{hist20_id}/branch",
            json={"new_state_name": "WS_Branch_20", "activate": True},
        )
        assert branch_resp.status_code == 200
        branched_id = branch_resp.json()["state"]["state_id"]

        ws_branch_raw = ws.receive_text()
        assert len(ws_branch_raw.encode("utf-8")) < 100 * 1024
        ws_branch = WarehouseSnapshotPayload.model_validate_json(ws_branch_raw)
        assert str(ws_branch.state_id) == branched_id
        assert ws_branch.sim_time == pytest.approx(20.0)
        assert ws_branch.mode == "LIVE"

        # Verify high-speed aggregation branched WS frame stays strictly < 64 KB
        ws.send_json({"action": "set_speed", "speed": 2000.0})
        ws_hs = WarehouseSnapshotPayload.model_validate_json(ws.receive_text())
        assert ws_hs.high_speed_aggregation_active is True

        hs_ckpt_resp = client.post(
            "/api/simulation/default_warehouse/checkpoints",
            json={"checkpoint_name": "WS_HS_20"},
        )
        assert hs_ckpt_resp.status_code == 200
        hs_ckpt_id = hs_ckpt_resp.json()["checkpoint"]["checkpoint_id"]
        _ = ws.receive_text()  # consume save_checkpoint LIVE broadcast

        hs_branch_resp = client.post(
            f"/api/simulation/default_warehouse/checkpoints/{hs_ckpt_id}/branch",
            json={"new_state_name": "WS_Branch_HS_20", "activate": True},
        )
        assert hs_branch_resp.status_code == 200
        ws_hs_branch_raw = ws.receive_text()
        assert len(ws_hs_branch_raw.encode("utf-8")) < 64 * 1024
        ws_hs_branch = WarehouseSnapshotPayload.model_validate_json(ws_hs_branch_raw)
        assert str(ws_hs_branch.state_id) == hs_branch_resp.json()["state"]["state_id"]
        assert ws_hs_branch.high_speed_aggregation_active is True


def test_extended_statistics_live_and_replay_parity(app_and_client) -> None:
    """Tests all 5 extended statistics across /state, /timeline, /statistics, and historical REPLAY scrubbing."""
    _, client = app_and_client

    client.post(
        "/api/profiles/load",
        json={
            "profile_name": "default_warehouse",
            "create_new": True,
            "new_state_name": "Stats_Run",
            "master_seed": 303,
        },
    )
    client.put(
        "/api/simulation/default_warehouse/orders/config",
        json={"auto_generate_pios": False},
    )
    gen_resp = client.post(
        "/api/simulation/default_warehouse/orders/generate",
        json={
            "mode": "exact",
            "exact_orders": [
                {
                    "lines": [
                        {"item_number": "SKU-3001", "cases_needed": 12},
                        {"item_number": "SKU-3002", "cases_needed": 12},
                    ],
                    "simultaneous_items_picked": 1,
                    "planned_start_lead_time_s": 5.0,
                    "staging_slack_time_s": 900.0,
                }
            ],
        },
    )
    assert gen_resp.status_code == 200, gen_resp.text

    saw_repacking = False
    saw_tpos = False
    saw_picking = False

    for _ in range(50):
        step_resp = client.post(
            "/api/simulation/default_warehouse/control",
            json={"action": "step", "step_seconds": 15.0},
        )
        assert step_resp.status_code == 200
        ext = step_resp.json()["extended_statistics"]
        _assert_extended_stats_invariants(ext)
        if ext["active_repacking_stations"] > 0:
            saw_repacking = True
        if ext["active_tpos"] > 0:
            saw_tpos = True
        if ext["active_picking_stations"] > 0:
            saw_picking = True
        if saw_repacking and saw_tpos and saw_picking:
            # Step one more time so active phases are also captured inside historical TelemetrySample series
            client.post(
                "/api/simulation/default_warehouse/control",
                json={"action": "step", "step_seconds": 15.0},
            )
            break

    state_live = client.get("/api/simulation/default_warehouse/state").json()
    stats_live_resp = client.get("/api/simulation/default_warehouse/statistics")
    assert stats_live_resp.status_code == 200
    stats_live = SimulationStatisticsResponse.model_validate(stats_live_resp.json())
    tl = TimelineResponse.model_validate(
        client.get("/api/simulation/default_warehouse/timeline?max_points=500").json()
    )

    # Live parity across /state, /statistics, and SCPReserveZoneState/HighBayZoneState
    assert stats_live.mode == "LIVE"
    assert state_live["extended_statistics"] == stats_live.current.model_dump()
    assert (
        state_live["scp_reserve_zone"]["total_cases"]
        == stats_live.current.scp_reserve_cases_total
    )
    assert (
        state_live["scp_reserve_zone"]["sku_case_counts"]
        == stats_live.current.scp_reserve_cases_by_item
    )
    assert (
        state_live["high_bay_zone"]["total_pallets"]
        == stats_live.current.high_bay_pallets_total
    )
    assert stats_live.series == tl.series
    assert stats_live.markers == tl.markers

    # All 5 extended statistics must be recorded in series across active phases
    assert len(tl.series) > 0
    for pt in tl.series:
        _assert_extended_stats_invariants(pt.model_dump())

    repacking_pts = [pt for pt in tl.series if pt.active_repacking_stations > 0]
    tpo_pts = [pt for pt in tl.series if pt.active_tpos > 0]
    picking_pts = [pt for pt in tl.series if pt.active_picking_stations > 0]
    assert len(repacking_pts) > 0, "Expected recorded active_repacking_stations > 0"
    assert len(tpo_pts) > 0, "Expected recorded active_tpos > 0"
    assert len(picking_pts) > 0, "Expected recorded active_picking_stations > 0"

    # Exact REPLAY parity across /statistics?sim_time=T == /state?sim_time=T == /timeline point at T
    for sample_pt in (repacking_pts[0], tpo_pts[0], picking_pts[0]):
        t_val = sample_pt.sim_time
        replay_state = client.get(
            f"/api/simulation/default_warehouse/state?sim_time={t_val}"
        ).json()
        replay_stats = client.get(
            f"/api/simulation/default_warehouse/statistics?sim_time={t_val}"
        ).json()

        assert replay_stats["mode"] == "REPLAY"
        assert replay_stats["sim_time"] == pytest.approx(t_val)
        assert replay_stats["current"] == replay_state["extended_statistics"]
        assert (
            replay_state["scp_reserve_zone"]["total_cases"]
            == replay_stats["current"]["scp_reserve_cases_total"]
        )
        assert (
            replay_state["scp_reserve_zone"]["sku_case_counts"]
            == replay_stats["current"]["scp_reserve_cases_by_item"]
        )

        expected_from_timeline = {
            "high_bay_pallets_total": sample_pt.high_bay_pallets_total,
            "high_bay_pallets_by_item": sample_pt.high_bay_pallets_by_item,
            "scp_reserve_cases_total": sample_pt.scp_reserve_cases_total,
            "scp_reserve_cases_by_item": sample_pt.scp_reserve_cases_by_item,
            "active_repacking_stations": sample_pt.active_repacking_stations,
            "active_tpos": sample_pt.active_tpos,
            "active_picking_stations": sample_pt.active_picking_stations,
        }
        assert replay_stats["current"] == expected_from_timeline

    # Negative sim_time validation on /statistics -> 422
    assert (
        client.get("/api/simulation/default_warehouse/statistics?sim_time=-1.0").status_code
        == 422
    )
