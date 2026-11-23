---
phase: 2
plan: 4
wave: 4
depends_on:
  - "03"
files_modified:
  - warehouse_sim/backend/routes.py
  - warehouse_sim/tests/test_api_branching_and_statistics.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "GET /api/profiles returns the full hierarchy of warehouse profiles, saved states (with branch lineage, speed, seed), and checkpoints (with parent_checkpoint_id), while excluding internal checkpoint snapshot states."
    - "POST /api/profiles/load supports creating a brand-new t=0 genesis state (create_new or default, with optional master_seed/new_state_name), switching to any valid saved state (state_id), and non-destructively branching from any checkpoint (checkpoint_id), returning 404 on cross-profile or snapshot IDs and 422 on conflicting request parameters."
    - "REST endpoints POST /api/simulation/{profile_id}/control, GET/POST /api/simulation/{profile_id}/checkpoints, POST /api/simulation/{profile_id}/checkpoints/{checkpoint_id}/branch, POST /api/simulation/{profile_id}/states/branch, GET /api/simulation/{profile_id}/timeline, GET /api/simulation/{profile_id}/state, and GET /api/simulation/{profile_id}/statistics expose live/historical checkpointing, non-destructive branching, and all 5 extended simulation statistics."
    - "WebSocket connections broadcast updates when switching or branching into paused states (including t=0 genesis states) and reset stale REPLAY sessions to LIVE."
  artifacts:
    - "warehouse_sim/backend/routes.py wired with all extended and new Phase 2 FastAPI REST endpoints and uniform error status mappings."
    - "warehouse_sim/tests/test_api_branching_and_statistics.py providing comprehensive end-to-end REST & WebSocket integration coverage against real warehouse profiles."
---

# Plan 2.4: FastAPI REST Endpoints & Full-Stack Phase 2 Integration Verification

## Objective
Wire all Phase 2 checkpointing, branching, unified profile/state/checkpoint switching, genesis creation, and extended statistics capabilities into FastAPI REST routes (`warehouse_sim/backend/routes.py`), verify them end-to-end with a comprehensive REST + WebSocket integration test suite (`warehouse_sim/tests/test_api_branching_and_statistics.py`), and confirm zero regressions across all Phase 1 and Phase 2 backend tests.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/ROADMAP.md`
- `.gsd/phases/2/RESEARCH.md`
- `warehouse_sim/backend/routes.py`
- `warehouse_sim/backend/runtime.py`
- `warehouse_sim/backend/schemas.py`
- `warehouse_sim/tests/test_api_routes.py`

## Tasks

<task type="auto">
  <name>Update existing FastAPI routes and add checkpoint, branching, and statistics endpoints in routes.py</name>
  <files>
    warehouse_sim/backend/routes.py
  </files>
  <action>
    Update `warehouse_sim/backend/routes.py` to support unified profile/state/checkpoint loading, historical checkpoint creation, non-destructive branching, profile-scoped `state_id` validation, and extended statistics queries.

    Steps:
    1. Import `BranchAtTimeRequest`, `BranchCheckpointRequest`, `BranchStateResponse`, `CheckpointResponse`, `CheckpointSummaryDTO`, `CreateCheckpointRequest`, and `SimulationStatisticsResponse` from `warehouse_sim.backend.schemas`.
    2. Update `POST /api/profiles/load`:
       - Replace the inline `if payload.state_id ... else ...` block under `async with runner.lock:` with a direct delegation to `await runner.load_state(state_id=payload.state_id, checkpoint_id=payload.checkpoint_id, new_state_name=payload.new_state_name, create_new=payload.create_new, master_seed=payload.master_seed)`.
       - Catch `(StateNotFoundError, CheckpointNotFoundError, ProfileNotFoundError)` -> HTTP `404`, `SimulationStateConflictError` -> HTTP `409`, `(ValueError, InvalidRewindTargetError)` -> HTTP `422`.
    3. Update `POST /api/simulation/{profile_id}/control`:
       - Forward `checkpoint_id=payload.checkpoint_id` and `new_state_name=payload.new_state_name` to `runner.execute_control(...)`.
    4. Harden `state_id` query parameter validation on `GET /api/simulation/{profile_id}/state`, `GET /api/simulation/{profile_id}/timeline`, `GET /api/simulation/{profile_id}/zones/{zone_id}`, and `GET /api/simulation/{profile_id}/orders/timeline`:
       - When `state_id is not None`, call `await asyncio.to_thread(runner.validate_state_belongs_to_profile, state_id)` so internal snapshot IDs or foreign-profile state IDs consistently return HTTP `404`.
    5. Add new endpoints on `api_router`:
       - `GET /simulation/{profile_id}/checkpoints` (`?state_id: Optional[UUID] = Query(default=None)`, `response_model=list[CheckpointSummaryDTO]`) -> calls `runner.list_checkpoints(state_id=state_id)`.
       - `POST /simulation/{profile_id}/checkpoints` (`payload: CreateCheckpointRequest`, `response_model=CheckpointResponse`) -> calls `runner.save_checkpoint(checkpoint_name=payload.checkpoint_name, target_sim_time=payload.target_sim_time, state_id=payload.state_id)`.
       - `POST /simulation/{profile_id}/checkpoints/{checkpoint_id}/branch` (`payload: Optional[BranchCheckpointRequest] = None`, `response_model=BranchStateResponse`) -> defaults `req = payload or BranchCheckpointRequest()` (so callers sending empty or omitted JSON body also succeed cleanly!), calls `runner.branch_from_checkpoint(checkpoint_id, new_state_name=req.new_state_name, activate=req.activate)`.
       - `POST /simulation/{profile_id}/states/branch` (`payload: BranchAtTimeRequest`, `response_model=BranchStateResponse`) -> calls `runner.branch_at_time(target_sim_time=payload.target_sim_time, new_state_name=payload.new_state_name, checkpoint_name=payload.checkpoint_name, state_id=payload.state_id, activate=payload.activate)`.
       - `GET /simulation/{profile_id}/statistics` (`?state_id: Optional[UUID] = Query(default=None)`, `?sim_time: Optional[float] = Query(default=None)`, `?max_points: int = Query(default=500, ge=10, le=5000)`, `response_model=SimulationStatisticsResponse`) -> validates `sim_time >= 0.0` (422 if `< 0.0`) and calls `runner.get_statistics(state_id=state_id, sim_time=sim_time, max_points=max_points)`.
    6. Ensure uniform HTTP exception mapping across all new endpoints:
       - `runner is None` -> `404`
       - `(StateNotFoundError, CheckpointNotFoundError, ProfileNotFoundError)` -> `404`
       - `SimulationStateConflictError` -> `409`
       - `(ValueError, InvalidRewindTargetError)` -> `422`

    AVOID: Raising `500` on `InvalidRewindTargetError` when out-of-bounds `target_sim_time` or `sim_time` is supplied; always catch `(ValueError, InvalidRewindTargetError)` and return `422`.
    AVOID: Requiring a non-empty JSON body on `POST /checkpoints/{checkpoint_id}/branch` when callers want default branch naming and activation (`payload: Optional[BranchCheckpointRequest] = None` with fallback `BranchCheckpointRequest()` handles both `{}` and omitted body gracefully).
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_api_routes.py -v
  </verify>
  <done>
    All new and updated FastAPI routes exist on `api_router`, handle exceptions uniformly, and `test_api_routes.py` passes with zero regressions.
  </done>
</task>

<task type="auto">
  <name>Write end-to-end REST and WebSocket integration tests for branching, profile/state tree, and extended statistics</name>
  <files>
    warehouse_sim/tests/test_api_branching_and_statistics.py
  </files>
  <action>
    Create `warehouse_sim/tests/test_api_branching_and_statistics.py` using `create_app(db_url=..., config_dir=...)` and `TestClient` against real `default_warehouse` and `high_throughput_warehouse` configurations (no mocking) to test every Phase 2 requirement end-to-end.

    Steps:
    1. Test `GET /api/profiles` & explicit `t=0` genesis creation + switching:
       - Load `default_warehouse` with `create_new=True, new_state_name="Run_Alpha", master_seed=101`, step forward to `t=30.0`, save manual checkpoint `"CP_30"`.
       - Load `default_warehouse` again with `create_new=True, new_state_name="Run_Beta", master_seed=202` (assert `sim_time == 0.0`, `run_status == "INITIALIZED"`, distinct `state_id`).
       - Load `high_throughput_warehouse` (`create_new=True, new_state_name="HT_Run"`).
       - Call `GET /api/profiles`, verify both profiles include `profile_id`, `active_state_id`, `saved_states` with `speed_multiplier`, `master_seed`, `genesis_checkpoint_id`, `checkpoints` with `parent_checkpoint_id`, and zero `is_checkpoint_snapshot` leakage.
       - Switch back to `Run_Alpha` via `POST /api/profiles/load` (`state_id=run_alpha_id`), verifying `sim_time == 30.0`.
       - Verify `422` when combining `state_id` + `checkpoint_id` or `create_new=True` + `state_id`, and `404` when passing `snapshot_state_id` or `Run_Alpha`'s `state_id` under `profile_name="high_throughput_warehouse"`.
    2. Test live & historical checkpointing (`POST /checkpoints`, `GET /checkpoints`, `/control` `save_state`):
       - Advance `Run_Alpha` to `t=90.0`.
       - Save historical checkpoint via `POST /api/simulation/default_warehouse/checkpoints` with `target_sim_time=45.0, checkpoint_name="HIST_45"` AND via `/control` `save_state` at `target_sim_time=60.0`.
       - Verify live `sim_time` stayed at `90.0` (non-mutating), `GET /checkpoints` lists `GENESIS (0.0)`, `CP_30 (30.0)`, `HIST_45 (45.0)`, `MANUAL-60 (60.0)` with valid `parent_checkpoint_id` linkage, and `GET /timeline` includes matching `CHECKPOINT` markers and `TelemetrySample` points at `45.0` & `60.0`.
       - Verify `422` for `target_sim_time=-1.0` or `target_sim_time=500.0`, and `404` for cross-profile `state_id`.
    3. Test non-destructive branching via all 4 API entry points:
       - `POST /api/simulation/default_warehouse/checkpoints/{hist_45_id}/branch` (`new_state_name="Branch_From_45"`, `activate=True`): verify `BranchStateResponse` has `state.parent_state_id == run_alpha_id`, `state.parent_checkpoint_id == hist_45_id`, `state.sim_time == 45.0`, `snapshot.state_id == state.state_id`, and `Run_Alpha` still exists at `t=90.0` in `GET /api/profiles`.
       - Generate exact PIO orders on `Branch_From_45` and step forward; assert `Branch_From_45` diverges while `Run_Alpha`'s timeline/orders/checkpoints remain untouched, AND `Branch_From_45` retains cloned historical `MovementLog`/`TelemetrySample` at `sim_time=20.0` via `GET /state?sim_time=20.0` and `GET /timeline`.
       - Test `POST /api/simulation/default_warehouse/states/branch` at mid-interval `target_sim_time=52.5` (`activate=False` verifies active state does NOT flip, then `activate=True` activates).
       - Test `POST /api/profiles/load` with `checkpoint_id` and `POST /api/simulation/default_warehouse/control` with `action="branch"`.
       - Test `404` when branching a checkpoint from `default_warehouse` under `/api/simulation/high_throughput_warehouse/...`.
    4. Test WebSocket coordination on state switch, genesis creation, branching, and historical checkpoint save:
       - Connect WS to `default_warehouse`, switch WS into `"REPLAY"` mode (`scrub` at `sim_time=10.0`).
       - Call `POST /api/simulation/default_warehouse/checkpoints` at `target_sim_time=20.0`: verify WS client stays cleanly in `REPLAY` mode (`scrub` still works without unexpected LIVE snap).
       - Create a brand-new `t=0` genesis state via `POST /api/profiles/load` (`create_new=True`) while WS is connected: verify WS immediately receives a frame with the new `state_id` at `sim_time=0.0` (proving `last_broadcast_state_id` fix works for paused `INITIALIZED` state switches!) and session resets to `LIVE`.
       - Trigger `POST /checkpoints/{id}/branch` while WS is connected: verify WS immediately receives the branched state's `WarehouseSnapshotPayload` (`< 64 KB`).
    5. Test all 5 extended simulation statistics across `/state`, `/timeline`, `/statistics`, and `REPLAY` scrubbing:
       - Generate orders and step simulation across active repacking, active corridor transport (TPOs), and active picking phases.
       - Assert `GET /state` (`extended_statistics` + `scp_reserve_zone.total_cases`/`sku_case_counts`), `GET /timeline` (`series`), and `GET /statistics` (`current`, `series`, `markers`) all report consistent non-negative per-item & total High Bay pallets (`sum == total`), per-item & total SCP Reserve cases (`sum == total`), `active_repacking_stations`, `active_tpos`, and `active_picking_stations`, including exact `REPLAY` parity at historical `sim_time` points (`GET /statistics?sim_time=T` == `GET /state?sim_time=T` == `GET /timeline` point at `T`).

    AVOID: Mocking internal services or DB sessions; use real `create_app` + `TestClient` + real configs.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_api_branching_and_statistics.py -v
  </verify>
  <done>
    All integration tests in `test_api_branching_and_statistics.py` pass cleanly, exercising every Phase 2 REST endpoint, WebSocket state-switch/branch broadcast behavior, and all 5 extended statistics.
  </done>
</task>

<task type="auto">
  <name>Run targeted Phase 2 & Phase 1 backend regression suite</name>
  <files>
    warehouse_sim/backend/routes.py
    warehouse_sim/tests/test_api_branching_and_statistics.py
  </files>
  <action>
    Execute the complete targeted Phase 1 & Phase 2 backend regression test suite (schemas, service layer, recorder, PIO config, branching checkpoints, extended statistics, REST routes, WebSocket streaming, and E2E digital twin checks) to prove zero regressions across the entire backend stack before moving to Phase 3 frontend work.

    Steps:
    1. Run the targeted `pytest` command covering all backend and Phase 1/2 modules.
    2. Inspect all output and verify 0 failures, 0 errors, and 0 unintended skipped tests. If any regression is surfaced, diagnose and fix cleanly before completing.

    AVOID: Running the un-filtered global pytest suite blindly in a polling loop (per `AGENTS.md`, full suite takes >15 min; targeted files cover the full backend/service/API/WS/Phase 1/2 surface quickly and deterministically).
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_backend_schemas.py warehouse_sim/tests/test_sim_service.py warehouse_sim/tests/test_sim_service_recorder.py warehouse_sim/tests/test_sim_service_pio_config.py warehouse_sim/tests/test_sim_service_branching.py warehouse_sim/tests/test_api_routes.py warehouse_sim/tests/test_api_websocket.py warehouse_sim/tests/test_api_pio_orders.py warehouse_sim/tests/test_api_branching_and_statistics.py warehouse_sim/tests/test_branching_checkpoints.py warehouse_sim/tests/test_extended_statistics.py warehouse_sim/tests/test_e2e_digital_twin.py -v
  </verify>
  <done>
    All 12 targeted test suites pass 100% with zero failures or regressions.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] All Phase 2 REST endpoints (`GET /api/profiles`, `POST /api/profiles/load`, `POST /control`, `GET/POST /checkpoints`, `POST /checkpoints/{id}/branch`, `POST /states/branch`, `GET /statistics`, `GET /timeline`, `GET /state`) are wired and validated.
- [ ] `test_api_branching_and_statistics.py` passes end-to-end across REST, WebSocket, and SQLite persistence.
- [ ] Full targeted Phase 1 + Phase 2 + existing backend regression suite passes cleanly.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in tests
