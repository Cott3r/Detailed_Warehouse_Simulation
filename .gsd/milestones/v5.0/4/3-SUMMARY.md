---
phase: 4
plan: 3
completed_at: 2026-11-19T22:51:30+01:00
duration_minutes: 6
---

# Summary: Plan 4.3 — Architecture & Core Specification Documentation Sync (`Documentation/README.md`, `01`–`05`)

## Results
- 3/3 tasks completed and committed individually
- All plan verification assertions and relative Markdown link checks passed
- `Documentation/README.md` and `Documentation/01_Domain_Models_and_Persistence.md` through `Documentation/05_Service_Layer_and_CLI.md` synchronized with `warehouse_sim/` directory layout and `v5.0` modifiable/exact PIO contracts while preserving `v1.0`–`v3.0` architectural specs

## Tasks Completed
| Task | Description | Commit | Status |
| :--- | :--- | :--- | :--- |
| 1 | Update `Documentation/README.md` and `01_Domain_Models_and_Persistence.md` for `warehouse_sim` layout and `v5.0` persistence | `7bcf5d1` | ✅ |
| 2 | Update `Documentation/02_Configuration_and_Profiles.md` and `03_Picking_Order_Generator.md` for exact specs and wave modes | `38b77a9` | ✅ |
| 3 | Update `Documentation/04_Simulation_Clock_and_Engine.md` and `05_Service_Layer_and_CLI.md` for live config updates and service contracts | `82106b1` | ✅ |

## Deviations Applied
- [Rule 3 - Blocking] `warehouse_sim/.venv/bin/python` is gitignored and absent in the isolated execution worktree (`No such file or directory`), so the documentation `<verify>` Python assertion checks (`pathlib.Path` and `re`) were executed via system `python3` (`Python 3.13.3`). The verification assertions themselves were unchanged.

## Files Changed
- `Documentation/README.md` — Replaced legacy `scp_warehouse_sim/` and `src/api/` paths with the real `warehouse_sim/` layout (`backend/`, `frontend/src/components/orders/`, `frontend/src/utils/`, `run.sh`, `tests/`), updated dependency baseline (`requirements.txt`, Python `>=3.11` / `3.13`, `fastapi`, `uvicorn[standard]`, `websockets`, `httpx`, `pytest`), and documented `v5.0` modifiable/exact wave modes (`statistical`, `exact_repeat`, `exact_queue` with `stop`/`fallback_statistical`), zero-PRNG exact mode, and checkpoint/rewind parity.
- `Documentation/01_Domain_Models_and_Persistence.md` — Added `SimulationState.pio_config_json` (`default "{}"`) and `SimulationState.exact_wave_cursor` (`default 0, >= 0`), updated `DatabaseManager.create_db_and_tables()` idempotent `ALTER TABLE simulationstate` migration (`PRAGMA table_info(simulationstate)`), updated `StateRepository` contracts (`clone_state_as_checkpoint`, `restore_checkpoint_into_active`, `reset_to_genesis`), and documented canonical SHA-256 `compute_state_digest()` inclusion of `"pio_config"` and `"exact_wave_cursor"`.
- `Documentation/02_Configuration_and_Profiles.md` — Added `ExactOrderLineSpec`, `ExactOrderSpec`, `PIOGeneratorConfig` `v5.0` fields (`auto_generate_pios`, `auto_wave_batch_size`, `auto_mode`, `exact_orders`, `exact_wave_queue`, `queue_exhausted_behavior`), `ClockConfig.enable_auto_checkpoints`, `TransportDurationsConfig.corridor_c_paths`, `validate_and_sync_pio_options()` (`TypeAdapter(bool)` custom-option sync), `effective_auto_generate_pios()`, `WarehouseConfig` Rule 5 (exact-order SKU/cubature checks), and YAML examples for `exact_repeat` and `exact_queue`.
- `Documentation/03_Picking_Order_Generator.md` — Documented `@PIOStrategyRegistry.register("exact_orders", "exact")` (`ExactOrderStrategy`, `generate_from_specs()`, duplicate SKU aggregation, `_resolve_default_pkv()`, single-case cubature checks, `_pack_pattern_key()` sorting, `_partition_candidates_into_pallets()` `split`/`cap`, per-order timing overrides, and zero-PRNG-consumption invariance), `auto_wave_batch_size` precedence in statistical strategies, `PickingOrderGenerator.generate_exact_orders()`, and `generate_wave()`.
- `Documentation/04_Simulation_Clock_and_Engine.md` — Added `SCPEngine.update_pio_config()`, live single-`PIO_WAVE_ARRIVAL` event-heap and SQLite reconciliation (no duplicates on toggles/interval changes; `chosen.sim_time > now` rescheduling vs. unshifted `t == 0.0` waves), `_handle_pio_wave_arrival()` (`generate_wave()`, disabling `auto_generate_pios` on `exact_queue` `"stop"` exhaustion), and `_rebuild_in_memory_state()` reconstruction from `state.pio_config_json`.
- `Documentation/05_Service_Layer_and_CLI.md` — Added `TargetCubatureSummaryDTO`, `AvailableCatalogItemDTO`, and `PIOConfigSnapshot`, documented `SimulationManager.get_pio_config()`, `update_pio_config()` (`_UNSET` sentinel, `hours_of_supply` recalculation, `TelemetrySample` recording, `_cached_metrics` / `_cached_snapshot` refresh), extended `trigger_pio_batch()` signature, `_sync_config_from_engine()` synchronization points, and corrected `main.py` default config/DB paths.

## Verification
- Task 1 check (`python3 -c "..."` verifying `Documentation/README.md` and `Documentation/01_Domain_Models_and_Persistence.md`): ✅ Passed (`DOC_00_01_OK`)
- Task 2 check (`python3 -c "..."` verifying `Documentation/02_Configuration_and_Profiles.md` and `Documentation/03_Picking_Order_Generator.md`): ✅ Passed (`DOC_02_03_OK`)
- Task 3 check (`python3 -c "..."` verifying `Documentation/04_Simulation_Clock_and_Engine.md` and `Documentation/05_Service_Layer_and_CLI.md`): ✅ Passed (`DOC_04_05_OK`)
- Combined Plan 4.3 check & relative Markdown link check across all 6 edited files: ✅ Passed (`ALL_PLAN_4_3_CHECKS_PASSED`)

## Deferred
- None (Documentation `06` and `07`, E2E test additions, and full-suite runs belong to sibling Phase 4 plans `4-PLAN.md` and `5-PLAN.md`).
