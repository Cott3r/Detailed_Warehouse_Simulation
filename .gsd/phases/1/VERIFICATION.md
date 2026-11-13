# Phase 1 Verification Report: Historical Replay Persistence & MovementRecorder Engine Integration

## Verdict: FAIL
- **Phase**: 1
- **Status**: fail
- **Must-Haves Verified**: 17 / 19
- **Gap Closure Plans**: `.gsd/phases/1/05-PLAN.md`

---

## Executive Summary

Phase 1 implemented the interval-based historical replay models (`LUStateType`, `StationVisualStatus`, `CorridorId`, `MovementLog`, `TelemetrySample`), composite indexing, Pydantic v2 wire DTOs, the `MovementRecorder` interval tracking engine, and hooked them into `StateBootstrapper`, `SCPEngine`, and `SimulationManager`.

The core database schemas, unconstrained foreign keys, rewind pruning mechanics, state digest invariants, and bootstrap telemetry logging are implemented with high fidelity. However, an `AttributeError` on `PickingOrderLine.cases_needed` in `warehouse_sim/src/simulation/recorder.py:1051` breaks snapshot reconstruction whenever a picking station has an active or assigned picking order. Because `SimulationManager.step()` caches live snapshots after every step, this bug caused 5 regression test failures during long multi-step simulation runs in `test_cli.py` and `test_e2e_determinism.py`.

Per the non-negotiable verification rule ("One FAIL fails the phase. Do not average, do not round up, do not soften the verdict"), Phase 1 is marked **FAIL** pending execution of gap closure plan `.gsd/phases/1/05-PLAN.md`.

---

## Must-Haves Verification

| Must-Have | Source | Status | Evidence / Notes |
|-----------|--------|--------|------------------|
| 1. Enums (`LUStateType`, `StationVisualStatus`, `CorridorId`) exist in `models.py` | Plan 1.1 | **PASS** | `warehouse_sim/src/models.py:89-109`. Tested in `test_replay_models.py` (4/4 passed). |
| 2. `MovementLog` & `TelemetrySample` SQLModel entities with composite indexes | Plan 1.1 | **PASS** | `ix_movement_state_time`, `ix_movement_lu`, `uq_telemetry_state_sim_time`, `ix_telemetry_state_time` verified in SQLite via `test_replay_models.py::test_replay_models_schema_and_indexes`. |
| 3. Unconstrained FKs on `lu_id` and `item_id` | Plan 1.1 | **PASS** | Deleting `LoadingUnit` leaves `MovementLog` intact without foreign key constraints violation; verified in `test_replay_models.py::test_movement_log_lifecycle_and_unconstrained_fk`. |
| 4. Excluded from `compute_state_digest()` and `_copy_child_entities()` | Plan 1.1 | **PASS** | State digest SHA-256 remains bit-for-bit identical before and after inserting replay logs; verified in `test_replay_models.py::test_compute_state_digest_invariance`. |
| 5. Pydantic v2 DTO schemas matching Documentation/06 | Plan 1.2 | **PASS** | `WarehouseSnapshotPayload`, `StationCardState`, `InTransitLU`, `CorridorTelemetry`, ZoneState models, `TimelineResponse` defined in `warehouse_sim/src/simulation/recorder.py:43-220`. |
| 6. Interval logging for storage, transit, stations, decommissioning | Plan 1.2 | **PASS** | Verified in `test_recorder.py::test_record_storage_and_transit_lifecycle` (all intervals closed and reopened correctly). |
| 7. Snapshot reconstruction at arbitrary timestamp T with progress in `[0.0, 1.0]` | Plan 1.2 | **FAIL** | Line 1051 in `recorder.py` references `line.cases_needed` instead of `line.cases_required`, raising `AttributeError` when picking station has active picking order lines. |
| 8. StationVisualStatus 5-rule precedence hierarchy | Plan 1.2 | **PASS** | Verified in `test_recorder.py::test_station_visual_status_derivation` (`BLOCKED_BY_RESERVE_CAPACITY` -> `WAITING_FOR_LU` -> `REPACKING`/`PICKING` -> `IDLE`). |
| 9. SCPReserveZoneState health level derivation | Plan 1.2 | **PASS** | Verified in `test_recorder.py::test_reserve_health_level_derivation` for all `CRIMSON`, `AMBER`, and `EMERALD` conditions. |
| 10. `prune_after_rewind` deletes future rows & reopens spanning intervals | Plan 1.2 | **PASS** | Verified in `test_recorder.py::test_prune_after_rewind` and `test_engine_recorder_integration.py::test_rewind_pruning_and_replay_consistency`. |
| 11. StateBootstrapper initial storage & telemetry samples with `uuid4()` | Plan 1.3 | **PASS** | `warehouse_sim/src/simulation/bootstrap.py:324, 363, 424`. Tested in `test_simulation_bootstrap.py` (3/3 passed). |
| 12. SCPEngine tick transit and telemetry recording | Plan 1.3 | **PASS** | `warehouse_sim/src/simulation/engine.py:211-218`. Verified in `test_engine_recorder_integration.py::test_engine_telemetry_samples_recorded`. |
| 13. SCPEngine material flow events recording | Plan 1.3 | **PASS** | `engine.py` hooks in `_handle_tpo_arrival`, `_handle_rpo_layer_complete`, `_handle_pio_case_picked`, `_handle_pio_complete`. Verified in `test_engine_recorder_integration.py`. |
| 14. Rewind/restart prune ordering before replay | Plan 1.3 | **PASS** | `engine.py:1027, 1035, 1072, 1079` ensures pruning occurs at `ckpt_time` before `run_slice(target_sim_time)`. |
| 15. Bootstrap & rewind determinism tests pass with identical digests | Plan 1.3 | **PASS** | `test_simulation_bootstrap.py` (3/3 passed) and `test_engine_rewind_determinism.py` (6/6 passed). |
| 16. SimulationManager snapshot & timeline accessors returning DTOs | Plan 1.4 | **PASS** | `sim_service.py:756, 825` (`get_snapshot`, `get_timeline`). Verified in `test_sim_service_recorder.py::test_simulation_manager_get_snapshot_live_and_replay`. |
| 17. In-memory cached `_cached_snapshot` maintained across state controls | Plan 1.4 | **PASS** | Updated in `_build_metrics_snapshot_in_uow`, `create_state`, `save_state`, `step`, `rewind_to_time`, `restart_state`. |
| 18. Runtime PIO overrides & immediate hours of supply recomputation | Plan 1.4 | **PASS** | `sim_service.py:722-754`. Verified in `test_sim_service_recorder.py::test_trigger_pio_batch_runtime_overrides`. |
| 19. Full suite regression-free operation | Plan 1.4 | **FAIL** | 5 tests failed in full test run (`test_cli.py::TestCliMultiStateDemo::test_demo_multi_state_execution` and all 4 tests in `test_e2e_determinism.py`) due to the `line.cases_needed` AttributeError in `recorder.py:1051`. |

---

## Detailed Failure Analysis

### Failure 1: AttributeError in `MovementRecorder.reconstruct_snapshot_at`
- **Location**: `warehouse_sim/src/simulation/recorder.py`, line 1051:
  ```python
  lines = uow.orders.get_picking_order_lines(pio.id)
  progress_completed = sum(line.cases_picked for line in lines)
  progress_total = max(1, sum(line.cases_needed for line in lines))
  ```
- **Root Cause**: `PickingOrderLine` in `warehouse_sim/src/models.py:402` defines the column as `cases_required: int = Field(..., ge=1)`. The attribute `cases_needed` does not exist on the model.
- **Impact**: Any invocation of `reconstruct_snapshot_at` at a timestamp where a picking station has an active `PickingOrder` crashes with:
  ```
  AttributeError: 'PickingOrderLine' object has no attribute 'cases_needed'. Did you mean: 'cases_picked'?
  ```

### Failure 2: Regression in `test_cli.py` and `test_e2e_determinism.py`
- **Location**:
  - `warehouse_sim/tests/test_cli.py::TestCliMultiStateDemo::test_demo_multi_state_execution`
  - `warehouse_sim/tests/test_e2e_determinism.py::TestMultiProfileDatabaseIsolation::test_multi_profile_sqlite_isolation`
  - `warehouse_sim/tests/test_e2e_determinism.py::TestCrossSpeedDeterminism::test_cross_speed_bit_for_bit_determinism`
  - `warehouse_sim/tests/test_e2e_determinism.py::TestRewindAndGenesisDeterminism::test_arbitrary_timestamp_rewind_and_genesis_restart`
  - `warehouse_sim/tests/test_e2e_determinism.py::TestHighThroughputScalingAndResilience::test_high_throughput_scaling_resilience`
- **Root Cause**: `SimulationManager.step()` invokes `self._cached_snapshot = self.recorder.reconstruct_snapshot_at(uow, st.id, st.sim_time, mode="LIVE")` at line 784 of `warehouse_sim/src/services/sim_service.py`. When stepping through long simulation horizons (e.g. 1800s, 3600s), picking stations enter active order execution, triggering Failure 1.
- **Empirical Output**:
  ```
  FAILED warehouse_sim/tests/test_cli.py::TestCliMultiStateDemo::test_demo_multi_state_execution
  FAILED warehouse_sim/tests/test_e2e_determinism.py::TestMultiProfileDatabaseIsolation::test_multi_profile_sqlite_isolation
  FAILED warehouse_sim/tests/test_e2e_determinism.py::TestCrossSpeedDeterminism::test_cross_speed_bit_for_bit_determinism
  FAILED warehouse_sim/tests/test_e2e_determinism.py::TestRewindAndGenesisDeterminism::test_arbitrary_timestamp_rewind_and_genesis_restart
  FAILED warehouse_sim/tests/test_e2e_determinism.py::TestHighThroughputScalingAndResilience::test_high_throughput_scaling_resilience
  ================== 5 failed, 144 passed in 301.88s (0:05:01) ===================
  ```

---

## Gap Closure Plan

A gap closure plan has been prepared:
- **Plan File**: `.gsd/phases/1/05-PLAN.md`
- **Scope**:
  1. Replace `line.cases_needed` with `line.cases_required` in `warehouse_sim/src/simulation/recorder.py` line 1051.
  2. Execute the full pytest suite (`warehouse_sim/tests/`) to verify all 149 tests pass with 0 failures.
