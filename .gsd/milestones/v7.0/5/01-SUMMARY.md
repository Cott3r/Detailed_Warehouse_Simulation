---
phase: 5
plan: 1
completed_at: 2026-11-23T12:51:30+01:00
duration_minutes: 4
---

# Summary: Plan 5.1 — Core Duration-Packed Concurrency Lane Scheduler (`pio_generator.py`)

## Results
- `2/2` tasks completed cleanly and committed atomically using explicit file paths.
- All `23` unit tests in `warehouse_sim/tests/test_pio_generator.py` (`19` existing + `4` new concurrency-lane tests) passed in `1.04s`.
- Downstream service PIO config tests (`warehouse_sim/tests/test_sim_service_pio_config.py`) passed (`11` passed in `11.24s`) with zero regressions.
- Pre-existing modified SQLite shared-memory/WAL files (`warehouse_sim/src/data/warehouse_sim.db-shm`, `warehouse_sim/src/data/warehouse_sim.db-wal`) and `.gsd/STATE.md` were left untouched.

## Tasks Completed
| Task | Description | Commit | Status |
|------|-------------|--------|--------|
| 1 | Implement duration-packed virtual concurrency lane scheduling in `pio_generator.py` | `a7a2ea1` | ✅ |
| 2 | Add comprehensive unit tests for concurrency-lane scheduling in `test_pio_generator.py` | `6427be3` | ✅ |

## Deviations Applied
None — executed as planned.

## Files Changed
- `warehouse_sim/src/generators/pio_generator.py` — Imported `math`, exported `validate_concurrency_schedule_args` in `__all__`, implemented `validate_concurrency_schedule_args` and `_apply_concurrency_lane_schedule` (duration-packed earliest-lane assignment breaking ties by lowest `lane_idx`, preserving per-order slack and skipping pinned explicit lead-time orders), added `ExactOrderStrategy._generate_from_specs_with_metadata` (keeping `generate_from_specs` backward-compatible), extended `PickingOrderGenerator.generate_and_persist` and `PickingOrderGenerator.generate_exact_orders` with optional `max_concurrent_orders` and `stagger_gap_s` (recording them in `PIO_BATCH_GENERATED` `event_extra` only when `max_concurrent_orders` is set), and left `generate_wave` untouched.
- `warehouse_sim/tests/test_pio_generator.py` — Imported `validate_concurrency_schedule_args` and added 4 comprehensive unit tests (`test_statistical_concurrency_lane_packing_duration_and_stagger_gap`, `test_statistical_concurrency_prng_bit_for_bit_invariance`, `test_exact_concurrency_lanes_explicit_lead_time_overrides_and_cubature_split`, and `test_concurrency_validation_guards_and_generate_wave_unchanged`).

## Verification
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_pio_generator.py -v`: ✅ Passed (`23` passed in `1.04s`)
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_sim_service_pio_config.py -v`: ✅ Passed (`11` passed in `11.24s`)

## Must-Haves Confirmed
- [x] Duration-packed virtual concurrency lane scheduling (`max_concurrent_orders >= 1`, `stagger_gap_s >= 0.0` default `0.0`) updates `planned_start_time`, `planned_finish_time`, and `latest_finish_time` deterministically by assigning each participating PIO pallet to the earliest-available lane `(avail_t, lane_idx)` breaking ties by lowest `lane_idx`.
- [x] Both Manual Statistical (`generate_and_persist`) and Manual Exact (`generate_exact_orders`) generation support `max_concurrent_orders` and `stagger_gap_s`, preserve `cubature_overflow_mode="split"` per-pallet lane slots, preserve `PCG64` PRNG state bit-for-bit relative to un-staggered generation, and leave `generate_wave` automatic waves unchanged.
- [x] In Exact mode, individual `ExactOrderSpec` items with explicit `planned_start_lead_time_s` (including `0.0` or matching config default `600.0`) keep their explicit timestamps untouched and do not consume or shift concurrency lanes, while unpinned orders participate in lane scheduling and preserve individual `staging_slack_time_s`.
- [x] When `max_concurrent_orders` is `None`, all timestamps, `PIO_BATCH_GENERATED` event payloads, and PRNG outputs remain 100% identical to legacy behavior.
