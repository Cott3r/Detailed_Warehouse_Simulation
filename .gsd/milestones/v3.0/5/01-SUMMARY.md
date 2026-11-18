---
phase: 5
plan: 01
completed_at: 2026-11-18T11:51:00+01:00
duration_minutes: 9
---

# Summary: Plan 5.01 — Corridor C Rewind Determinism, Backend Inspector Parity & WebSocket v3.0 Tests

## Results
- 3 tasks completed (`test_engine_rewind_determinism.py` Corridor C & concurrent Corridors B+C rewind determinism tests, `runtime.py` `STATION` `order_lineage.order_number` + `TPO` `general_info.lane_index` parity + broadcaster lock guard, and `test_api_websocket.py` v3.0 corridor lane & `high_throughput_warehouse` integration tests)
- All Must-Haves and verification gates passed cleanly (`37 passed` across `test_engine_rewind_determinism.py`, `test_api_routes.py`, and `test_api_websocket.py`)

## Tasks Completed
| Task | Description | Commit | Status |
|------|-------------|--------|--------|
| 1 | Add Corridor C and concurrent Corridors B+C rewind determinism tests | `4a7147b` | ✅ |
| 2 | Align STATION `order_lineage.order_number` and TPO `general_info.lane_index` in backend runtime | `c7896f8` | ✅ |
| 3 | Expand WebSocket tests for v3.0 corridor lane telemetry and `high_throughput_warehouse` | `765e949` | ✅ |

## Deviations Applied
- `[Rule 1 - Bug]` In `warehouse_sim/backend/runtime.py` (`ProfileRunner._broadcaster_loop`), added `if self.lock.locked(): continue` so the 30 Hz broadcaster loop does not read `_cached_snapshot` and emit a duplicate paused `step` frame while `execute_control` is still inside `to_thread(...)` before `websocket.py` calls `broadcast_snapshot(updated_snapshot)`. Without this guard, `test_ws_corridor_lane_telemetry_and_high_speed_toggle` observed a stale duplicate `sim_time=100.0` frame immediately after sending `set_speed`.

## Files Changed
- `warehouse_sim/tests/test_engine_rewind_determinism.py` — Added `_seed_corridor_c_picking_batch`, `_dispatch_corridor_c_tpos`, `test_corridor_c_queuing_checkpoint_and_rewind` (verifying `digest_15`, FIFO `WAITING_FOR_TRANSPORT` queue, `lane_index` `{0, 1}`, `MovementLog` pruning & reopening on `revert_to_checkpoint`, `MovementRecorder` snapshot parity, and forward-resumed `digest_75_initial` parity), and `test_corridor_b_and_c_concurrent_queuing_rewind` (verifying concurrent Corridor B + Corridor C queuing rewind via `rewind_to_time(15.0)` and forward-resumed `digest_80_initial` parity).
- `warehouse_sim/backend/runtime.py` — Updated `ProfileRunner._inspect_entity_sync` to add `"order_number": rpo.rpo_number` and `"order_number": pio.pio_number` to `STATION` `order_lineage` (preserving `rpo_number`/`pio_number`) and `"lane_index": tpo_obj.lane_index` to `TPO` `general_info`; added `if self.lock.locked(): continue` in `ProfileRunner._broadcaster_loop`.
- `warehouse_sim/tests/test_api_websocket.py` — Added `_assert_parallel_corridor_lanes`, `test_ws_corridor_lane_telemetry_and_high_speed_toggle` (verifying `CORRIDOR_B.lane_count == 3`, `CORRIDOR_C.lane_count == 2`, `None` on unconstrained corridors, `lane_index` bounds & uniqueness, and immediate `set_speed` `1500.0` / `500.0` toggling of `high_speed_aggregation_active` and `queued_lus == []`), and `test_ws_high_throughput_warehouse_lane_telemetry` (verifying `CORRIDOR_B.lane_count == 11`, `CORRIDOR_C.lane_count == 10`, `< 100 KB` frames at `10000.0x`, and clean pause teardown).

## Verification
- `PYTHONPATH="$PWD:$PWD/warehouse_sim" warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_engine_rewind_determinism.py -v` (post-Task 1): ✅ Passed (`10 passed in 14.92s`)
- `PYTHONPATH="$PWD:$PWD/warehouse_sim" warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_api_routes.py -k "inspect_entity or active_repacking_and_picking" -v` (post-Task 2): ✅ Passed (`2 passed, 16 deselected, 1 warning in 9.31s`)
- Inline `TestClient` API probe (`GET /api/simulation/default_warehouse/entities/{station_code|tpo_id}`) (post-Task 2): ✅ Passed (exited `0`; observed `RPO` `order_lineage.order_number == rpo_number`, `PIO` `order_lineage.order_number == pio_number`, and `TPO` `general_info.lane_index == 0`)
- `PYTHONPATH="$PWD:$PWD/warehouse_sim" warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_api_websocket.py -v` (post-Task 3): ✅ Passed (`9 passed, 3 warnings in 16.21s`)
- `PYTHONPATH="$PWD:$PWD/warehouse_sim" warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_engine_rewind_determinism.py warehouse_sim/tests/test_api_routes.py warehouse_sim/tests/test_api_websocket.py -v` (final regression gate): ✅ Passed (`37 passed, 7 warnings in 51.70s`)

## Deferred
- Note: Running `test_api_routes.py` cleaned up tracked SQLite companion files `warehouse_sim/src/data/warehouse_sim.db-shm` and `warehouse_sim/src/data/warehouse_sim.db-wal`; both were restored with `git restore` and excluded from commits.
- Remaining Phase 5 verification items (`test_e2e_digital_twin.py`, `test_api_routes.py` v3.0 `TPO`/`RPO`/`high_throughput_warehouse` additions, frontend `EntityInspector` / `App` tests, full `pytest` suite, and live stack smoke test) are covered by Plans `5.02`–`5.04`.
