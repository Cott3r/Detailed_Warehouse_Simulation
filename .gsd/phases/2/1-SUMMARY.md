---
phase: 2
plan: 1
completed_at: 2026-11-19T18:37:00+01:00
duration_minutes: 7
---

# Summary: Plan 2.1 — `SimulationManager` PIO Config DTOs, Live Update & Extended Batch Generation

## Results
- 3 tasks completed
- All verifications passed (`41/41` existing service & recorder tests + targeted smoke assertions)

## Tasks Completed
| Task | Description | Commit | Status |
|------|-------------|--------|--------|
| 1 | Add `PIOConfigSnapshot` DTOs, sync `self._config` across lifecycle/execution paths, and implement `get_pio_config()` | `e83dba2` | ✅ |
| 2 | Implement `SimulationManager.update_pio_config()` with live engine delegation and cache refresh | `4b21169` | ✅ |
| 3 | Extend `SimulationManager.trigger_pio_batch()` for exact orders and statistical distribution/strategy/timing overrides | `7a8f79f` | ✅ |

## Deviations Applied
- [Rule 2 - Missing Critical] Added explicit `mode not in (None, "statistical", "exact")` guard in `SimulationManager.trigger_pio_batch()` so invalid mode strings fail fast with `ValueError` instead of falling back to statistical generation.
- [Rule 2 - Missing Critical] Handled `custom_options={"auto_generate_pios": ...}` updates without an explicit `auto_generate_pios` parameter in `SimulationManager.update_pio_config()` so legacy `custom_options` overrides are honored during `PIOGeneratorConfig.model_validate(...)`, and extracted shared `_coerce_exact_order_spec()` helper.

## Files Changed
- `warehouse_sim/src/services/sim_service.py` - Added `TargetCubatureSummaryDTO`, `AvailableCatalogItemDTO`, `PIOConfigSnapshot`, `_UNSET`, `_coerce_exact_order_spec()`, `_sync_config_from_engine()`, `get_pio_config()`, `update_pio_config()`, lifecycle `_config` sync in `create_state()`, `resume_state()`, `revert_to_checkpoint()`, `rewind_to_time()`, `restart_state()`, `pause()`, `step()`, `_run_loop()`, and extended `trigger_pio_batch()` for exact and statistical modes.

## Verification
- `warehouse_sim/.venv/bin/python -c "from warehouse_sim.src.services.sim_service import SimulationManager, PIOConfigSnapshot, AvailableCatalogItemDTO, TargetCubatureSummaryDTO; print('DTOs OK')"`: ✅ Passed (`DTOs OK`)
- `get_pio_config()` smoke test against `default_warehouse.yaml`: ✅ Passed (`8 items, next_wave= 0.0`)
- `update_pio_config()` kwarg & `auto_wave_batch_size=None` reset check: ✅ Passed (`update_pio_config OK`)
- `update_pio_config()` `exact_queue` cursor advancement and reset check: ✅ Passed (`update_pio_config extended OK`)
- `trigger_pio_batch()` exact mode, statistical fallback from `"exact"`, and `PCG64` PRNG invariance check: ✅ Passed (`trigger_pio_batch exact & statistical OK`)
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_sim_service.py warehouse_sim/tests/test_sim_service_recorder.py -v`: ✅ Passed (`41 passed in 33.47s`)
- Lifecycle `_config` synchronization across `exact_queue` exhaustion, `resume_state()`, `rewind_to_time()`, and `restart_state()`: ✅ Passed (`lifecycle _config sync OK`)

## Deferred
- None.
