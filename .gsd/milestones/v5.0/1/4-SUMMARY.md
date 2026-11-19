---
phase: 1
plan: 4
completed_at: 2026-11-19T18:01:36+01:00
duration_minutes: 8
---

# Summary: Plan 1.4 — `StateBootstrapper` & `SCPEngine` Live Config, Wave Dispatch, and Rewind Determinism

## Results
- 3 tasks completed
- All verifications passed (`8 passed in 9.55s` on `test_simulation_bootstrap.py`; `10 passed in 8.36s` on `test_simulation_engine.py`; `37 passed in 49.24s` across `test_simulation_bootstrap.py`, `test_simulation_engine.py`, and `test_engine_rewind_determinism.py`; `87 passed in 53.70s` across all 6 Phase 1 test modules)

## Tasks Completed
| Task | Description | Commit | Status |
|------|-------------|--------|--------|
| 1 | Update `StateBootstrapper` to persist `pio_config_json`, `exact_wave_cursor`, and unified `auto_generate_pios` | `fd6ec10` | ✅ |
| 2 | Implement live `update_pio_config()`, state-synced rebuild, and mode-aware wave handling in `SCPEngine` | `3745063` | ✅ |
| 3 | Add `SCPEngine` live-config, auto-wave mode, and checkpoint/rewind/genesis determinism tests | `ce4579b` | ✅ |

## Deviations Applied
None — executed as planned.

## Files Changed
- `warehouse_sim/src/simulation/bootstrap.py` — Updated `StateBootstrapper.initialize_state_from_config()` to resolve `effective_auto = config.pio_generator.effective_auto_generate_pios()`, normalize `effective_pio_cfg` (syncing `auto_generate_pios` and any existing `custom_options["auto_generate_pios"]` key), serialize `pio_config_json`, initialize `exact_wave_cursor=0` on `SimulationState` prior to `GENESIS` checkpoint creation, and gate initial `PIO_WAVE_ARRIVAL` scheduling on `effective_auto`.
- `warehouse_sim/src/simulation/engine.py` — Stored `self._explicit_auto_generate_override` in `SCPEngine.__init__()`; updated `_rebuild_in_memory_state()` to synchronize `self.config.pio_generator`, `self.auto_generate_pios`, and `self.generator` from `state.pio_config_json` (with legacy `effective_auto_generate_pios()` fallback for `"{}"` fixtures); updated `_handle_pio_wave_arrival()` to dispatch via `self.generator.generate_wave()`, sync `self.rng`/`self.generator`, handle `exact_queue` `stop` exhaustion by disabling `auto_generate_pios` and persisting updated `pio_config_json`, and schedule subsequent waves; added `SCPEngine.update_pio_config()` with full validation (`PIOGeneratorConfig.model_validate`, `PIOStrategyRegistry.get`, `validate_cross_field_rules`), `exact_wave_cursor` reset rules, single-event `PIO_WAVE_ARRIVAL` reconciliation without duplicates, `hours_of_supply` recalculation, and `_sync_heap_to_db()`.
- `warehouse_sim/tests/test_simulation_bootstrap.py` — Added `test_bootstrap_persists_pio_config_json_and_genesis_snapshot` and `test_bootstrap_auto_generate_pios_false_omits_initial_wave` (covering direct field, `custom_options` init, and post-load `custom_options` mutation).
- `warehouse_sim/tests/test_simulation_engine.py` — Added `test_update_pio_config_toggle_no_duplicate_waves`, `test_update_pio_config_interval_rescheduling_and_due_wave_preservation`, `test_engine_exact_repeat_wave_mode_end_to_end`, `test_engine_exact_queue_stop_mode_exhaustion`, `test_engine_exact_queue_fallback_statistical_mode`, and `test_update_pio_config_rejects_invalid_config_without_mutation`.
- `warehouse_sim/tests/test_engine_rewind_determinism.py` — Added `test_checkpoint_revert_determinism_after_live_pio_update`, `test_rewind_to_time_determinism_under_exact_queue_and_interval_change`, and `test_restart_from_genesis_restores_initial_pio_config_and_cursor`.

## Verification
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_simulation_bootstrap.py -v`: ✅ Passed (`8 passed in 9.55s`)
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_simulation_engine.py -v`: ✅ Passed (`10 passed in 8.36s`)
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_simulation_bootstrap.py warehouse_sim/tests/test_simulation_engine.py warehouse_sim/tests/test_engine_rewind_determinism.py -v`: ✅ Passed (`37 passed in 49.24s`)
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_config_schema.py warehouse_sim/tests/test_state_repository.py warehouse_sim/tests/test_pio_generator.py warehouse_sim/tests/test_simulation_bootstrap.py warehouse_sim/tests/test_simulation_engine.py warehouse_sim/tests/test_engine_rewind_determinism.py -v`: ✅ Passed (`87 passed in 53.70s`)
