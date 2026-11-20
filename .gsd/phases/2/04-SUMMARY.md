---
phase: 2
plan: 4
completed_at: 2026-11-20T15:49:44+01:00
duration_minutes: 23
---

# Summary: Plan 2.4 — FastAPI REST Endpoints & Full-Stack Phase 2 Integration Verification

## Results
- 3/3 tasks completed and committed atomically
- All targeted verifications and the 12-file Phase 1 + Phase 2 backend regression suite passed (`217 passed` with 0 failures and 0 skipped tests)
- Must-haves confirmed:
  - `warehouse_sim/backend/routes.py` delegates `POST /api/profiles/load` to `runner.load_state(...)`, forwards `checkpoint_id` and `new_state_name` on `POST /api/simulation/{profile_id}/control`, enforces `runner.validate_state_belongs_to_profile` on `state_id` queries for `/state`, `/timeline`, `/zones/{zone_id}`, and `/orders/timeline`, and exposes `GET /simulation/{profile_id}/checkpoints`, `POST /simulation/{profile_id}/checkpoints`, `POST /simulation/{profile_id}/checkpoints/{checkpoint_id}/branch` (with optional JSON body defaulting to `BranchCheckpointRequest()`), `POST /simulation/{profile_id}/states/branch`, and `GET /simulation/{profile_id}/statistics` with uniform `404`/`409`/`422` domain error mapping.
  - `warehouse_sim/tests/test_api_branching_and_statistics.py` passes end-to-end against real `default_warehouse` and `high_throughput_warehouse` configurations via `create_app` + `TestClient`, validating the profile/state/checkpoint hierarchy, explicit `t=0` genesis creation, live and historical checkpointing, non-destructive branching across all 4 REST entry points, WebSocket `REPLAY` preservation and `LIVE` state-switch/branch broadcasts (`< 64 KB` in high-speed mode), and all 5 extended simulation statistics in `LIVE` and `REPLAY` parity.
  - Full 12-file Phase 1 & Phase 2 backend regression suite (`217 passed`) passes cleanly.

## Tasks Completed
| Task | Description | Commit | Status |
|------|-------------|--------|--------|
| 1 | Update existing FastAPI routes and add checkpoint, branching, and statistics endpoints in `routes.py` | `a9a2d67` | ✅ |
| 2 | Write end-to-end REST and WebSocket integration tests in `test_api_branching_and_statistics.py` | `fa1f5d7` | ✅ |
| 3 | Run targeted Phase 2 & Phase 1 backend regression suite and fix surfaced cadence/scan regression | `dda259b` | ✅ |

## Deviations Applied
- `[Rule 1 - Bug]` During Task 2 WebSocket testing, observed that `test_websocket_state_switch_genesis_branch_and_historical_checkpoint` at `speed_multiplier=1.0` (`high_speed_aggregation_active=False`) includes 100 `sample_lus` + `sample_trays` (~87.8 KB, matching existing `< 100 KB` normal-speed payloads), while `< 64 KB` applies to `high_speed_aggregation_active=True` (`speed_multiplier >= 1000.0`). Updated the test to assert `< 100 KB` at `1.0x` and explicitly verify `< 64 KB` on a branched `2000.0x` high-speed WebSocket broadcast.
- `[Rule 1 - Bug]` During Task 3 regression execution, `warehouse_sim/tests/test_e2e_digital_twin.py::test_e2e_high_throughput_10000x_and_lanes` intermittently dropped to `16–19` frames/sec (below the `20–35` fps assertion) under heavy end-of-suite load because: (1) `ProfileRunner._broadcaster_loop` in `warehouse_sim/backend/runtime.py` slept a fixed `1/30`s after work instead of tracking a `next_tick` deadline (`max(now, next_tick + interval)`), causing serialization/GIL jitter to lower steady-state frame rate; and (2) `MovementRecorder._collect_extended_telemetry_metrics` in `warehouse_sim/src/simulation/recorder.py` ran a full `get_active_movement_logs` table scan whenever `tpos` was empty (`not tpos`), even on real initialized warehouses with `stations` populated. Fixed both in `runtime.py` and `recorder.py` (`need_tpo_fallback = not tpos and not stations`).

## Deferred
None.

## Files Changed
- `warehouse_sim/backend/routes.py` — Added `_require_runner` and `_raise_http_for_domain_error`, wired `load_profile`, `control_simulation`, hardened `state_id` profile validation on `/state`, `/timeline`, `/zones/{zone_id}`, `/orders/timeline`, and added `/checkpoints`, `/checkpoints/{checkpoint_id}/branch`, `/states/branch`, and `/statistics` endpoints.
- `warehouse_sim/tests/test_api_branching_and_statistics.py` — Added 5 end-to-end REST & WebSocket integration tests covering profile/state/checkpoint trees, genesis creation, historical checkpointing, all 4 branching entry points, WS coordination, and LIVE/REPLAY extended statistics parity.
- `warehouse_sim/backend/runtime.py` — Updated `ProfileRunner._broadcaster_loop` to use `next_tick` deadline scheduling without burst catch-up.
- `warehouse_sim/src/simulation/recorder.py` — Scoped `MovementLog` fallback for `active_tpos` in `_collect_extended_telemetry_metrics` to synthetic states lacking both `TransportOrder` and `RepackingStation` rows (`not tpos and not stations`).

## Verification
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_api_routes.py -v`: ✅ `20 passed, 5 warnings in 30.21s`
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_api_branching_and_statistics.py -v`: ✅ `5 passed, 4 warnings in 20.39s`
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_backend_schemas.py warehouse_sim/tests/test_sim_service.py warehouse_sim/tests/test_sim_service_recorder.py warehouse_sim/tests/test_sim_service_pio_config.py warehouse_sim/tests/test_sim_service_branching.py warehouse_sim/tests/test_api_routes.py warehouse_sim/tests/test_api_websocket.py warehouse_sim/tests/test_api_pio_orders.py warehouse_sim/tests/test_api_branching_and_statistics.py warehouse_sim/tests/test_branching_checkpoints.py warehouse_sim/tests/test_extended_statistics.py warehouse_sim/tests/test_e2e_digital_twin.py -v`: ✅ `217 passed, 14 warnings in 173.40s (0:02:53)`
