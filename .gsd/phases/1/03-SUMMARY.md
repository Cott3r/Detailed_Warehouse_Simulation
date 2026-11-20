---
phase: 1
plan: 3
completed_at: 2026-11-20T14:31:00+01:00
---

# Summary: Plan 1.3 — SCPEngine Event-Boundary Statistics, Historical Checkpointing & Branching

## Results
- 3/3 tasks completed and committed atomically
- All Phase 1 verifications and targeted regression test suites passed (`66 passed` across Plan 1.3 `<verify>` suite; `16 passed` on `test_simulation_engine.py`)
- Zero modifications to `.gsd/STATE.md` or `warehouse_sim/src/data/warehouse_sim.db*`

## Tasks Completed
| Task | Description | Commit | Status |
|------|-------------|--------|--------|
| 1 | Record `TelemetrySample` at every distinct event timestamp and checkpoint boundary in `SCPEngine` | `ec55bcd` | ✅ |
| 2 | Implement `create_checkpoint_at_time`, `branch_from_checkpoint`, and `branch_at_time` on `SCPEngine` | `74c7439` | ✅ |
| 3 | Add end-to-end `SCPEngine` branching, historical checkpointing, and live extended statistics tests | `1fb0c55` | ✅ |

## Deviations Applied
- **Task 2 (`SCPEngine._persist_telemetry_sample_copy`)**: Extracted a shared helper to copy `TelemetrySample` snapshots onto `self.state_id` for both exact-hit and intermediate historical checkpoints without duplicating field mappings, using `self.state_id`'s `MovementLog` rows over `[max(0.0, sim_time - 60.0), sim_time]` when available so trailing 60s corridor flow rates match live execution.
- **Task 3 (`test_engine_records_extended_statistics_across_material_flow_events`)**: Configured `planned_start_lead_time_s = 0.0`, `avg_items_needed_per_order = 1.0`, `sku_count_distribution = "FIXED"`, `avg_cases_per_item = 2.0`, and `cases_per_item_distribution = "FIXED"` alongside `initial_picking_reserve_cases = 0`, `scheduler_tick_interval_sim_s = 30.0`, and `order_arrival_interval_s = 60.0` so that with `default_warehouse.yaml`'s 600s default lead time and 4-SKU POISSON waves bypassed, full depalletization, reserve replenishment, Corridor C dispatch, and picking station activation all occur within `300.0s`.

## Files Changed
- `warehouse_sim/src/simulation/engine.py` — Moved `TelemetrySample` capture from `_handle_scheduler_tick` to `SCPEngine.handle_event` once per settled distinct `sim_time` before `AUTO_SAVE_CHECKPOINT`; ensured checkpoint boundaries fill missing `TelemetrySample` rows in `_create_checkpoint_in_uow`; added `_persist_telemetry_sample_copy`, `create_checkpoint_at_time`, `branch_from_checkpoint`, and `branch_at_time`.
- `warehouse_sim/tests/test_extended_statistics.py` — Added `test_engine_records_extended_statistics_across_material_flow_events` covering live event-boundary sampling of all 5 extended statistics across material flow lifecycles on file-backed SQLite.
- `warehouse_sim/tests/test_branching_checkpoints.py` — Added `test_engine_create_checkpoint_at_historical_time_preserves_parent_state`, `test_engine_branch_and_diverge_with_independent_history_and_rewind`, and `test_engine_branch_unmodified_matches_parent_digest_and_stats` on file-backed SQLite.

## Verification
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_engine_recorder_integration.py warehouse_sim/tests/test_simulation_engine.py -q`: ✅ `22 passed in 15.39s`
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_engine_rewind_determinism.py warehouse_sim/tests/test_engine_recorder_integration.py -q`: ✅ `19 passed in 19.35s`
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_branching_checkpoints.py warehouse_sim/tests/test_extended_statistics.py warehouse_sim/tests/test_engine_rewind_determinism.py warehouse_sim/tests/test_engine_recorder_integration.py warehouse_sim/tests/test_state_repository.py warehouse_sim/tests/test_recorder.py warehouse_sim/tests/test_models.py warehouse_sim/tests/test_replay_models.py -q`: ✅ `66 passed in 25.44s`
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_simulation_engine.py -q`: ✅ `16 passed in 10.35s`

## Must-Haves Confirmed
- `SCPEngine` persists extended `TelemetrySample` rows at every distinct event timestamp and checkpoint boundary.
- `SCPEngine.create_checkpoint_at_time` creates checkpoints at any `0 <= T <= clock.sim_time` without mutating or pruning the active parent state or its future history.
- `SCPEngine.branch_from_checkpoint` and `SCPEngine.branch_at_time` produce isolated, self-contained branched states with full replay/statistics continuity, rewind/genesis support, and deterministic parity.
