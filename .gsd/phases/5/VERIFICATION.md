---
phase: 5
verified: 2026-11-23T14:16:36+01:00
status: passed
score: 16/16 must-haves verified
is_re_verification: false
---

# Phase 5 Verification — Staggered Batch Picking Order Scheduling & Concurrency Control

## Verification Summary
- **Goal**: Extend batch Picking Order (PIO) generation (`pio_generator.py`, `sim_service.py`, `runtime.py`, `schemas.py`, `routes.py`, `warehouse.ts`, and `OrderGeneratorModal.tsx`) so generated picking orders can be scheduled with increasingly later start and finish times, with a configurable limit on how many generated picking orders run concurrently at the same time, backed by full backend `pytest` and frontend Vitest/`tsc`/`vite build` verification.
- **Outcome**: **16/16** Phase 5 must-haves verified independently against the codebase, anti-pattern scans, targeted backend tests (`154/154` passed), full frontend verification (`tsc --noEmit`, `25` Vitest files / `342` tests, `vite build`), an isolated live FastAPI + WebSocket + Vite preview SPA smoke check on a temporary `/tmp` SQLite DB, and the full backend `pytest` suite (`401/401` passed across all `27` test modules), with `warehouse_sim/src/data/warehouse_sim.db*` SHA-256 checksums strictly unchanged.

---

## Must-Haves Verification

### Truths

| # | Truth | Status | Evidence |
|---|-------|--------|----------|
| 1 | Duration-packed virtual concurrency lane scheduling (`max_concurrent_orders >= 1`, `stagger_gap_s >= 0.0` default `0.0`) updates `planned_start_time`, `planned_finish_time`, and `latest_finish_time` deterministically by assigning each participating PIO pallet to the earliest-available lane `(avail_t, lane_idx)` breaking ties by lowest `lane_idx`. | ✓ VERIFIED | Verified `validate_concurrency_schedule_args` (`pio_generator.py:352-383`) and `_apply_concurrency_lane_schedule` (`pio_generator.py:386-411`) selecting `min(range(max_concurrent_orders), key=lambda idx: (lanes[idx][0], idx))`, preserving `slack_s`, and rounding to 6 decimals. Verified by `test_statistical_concurrency_lane_packing_duration_and_stagger_gap` and `test_exact_concurrency_lanes_explicit_lead_time_overrides_and_cubature_split` in `test_pio_generator.py`. |
| 2 | Both Manual Statistical (`generate_and_persist`) and Manual Exact (`generate_exact_orders`) generation support `max_concurrent_orders` and `stagger_gap_s`, preserve `cubature_overflow_mode='split'` per-pallet lane slots, preserve `PCG64` PRNG state bit-for-bit relative to un-staggered generation, and leave `generate_wave` automatic waves unchanged. | ✓ VERIFIED | Verified `PickingOrderGenerator.generate_and_persist` (`pio_generator.py:853-906`), `generate_exact_orders` (`pio_generator.py:908-955`), and untouched `generate_wave` (`pio_generator.py:957-1030`). Verified by `test_statistical_concurrency_prng_bit_for_bit_invariance`, `test_exact_concurrency_lanes_explicit_lead_time_overrides_and_cubature_split`, and `test_concurrency_validation_guards_and_generate_wave_unchanged` in `test_pio_generator.py`. |
| 3 | In Exact mode, individual `ExactOrderSpec` items with explicit `planned_start_lead_time_s` keep their explicit `planned_start_time`, `planned_finish_time`, and `latest_finish_time` untouched and do not consume or shift concurrency lanes; orders without explicit per-order `planned_start_lead_time_s` participate in the lane schedule while preserving their individual `staging_slack_time_s`. | ✓ VERIFIED | Verified `ExactOrderStrategy._generate_from_specs_with_metadata` (`pio_generator.py:620-696`, attaching `spec.planned_start_lead_time_s is not None` per pallet) and `_apply_concurrency_lane_schedule` skipping `is_pinned` entries without touching lanes (`397-398`). Verified with `0.0`, `600.0` (matching config default), and custom `staging_slack_time_s` in `test_pio_generator.py:1654-1768`. |
| 4 | When `max_concurrent_orders` is `None` (default), all timestamps, `PIO_BATCH_GENERATED` event payloads, and PRNG outputs remain 100% identical to legacy behavior. | ✓ VERIFIED | Verified `pio_generator.py:873-898, 930-947` (`event_extra` omits concurrency keys when `max_conc is None`) and `test_statistical_concurrency_prng_bit_for_bit_invariance` (`test_pio_generator.py:1636-1652`). |
| 5 | `GenerateOrdersRequest`, `ProfileRunner.trigger_pio_batch`, `SimulationManager.trigger_pio_batch`, and `POST /api/simulation/{profile_id}/orders/generate` accept optional `max_concurrent_orders` (`>= 1`) and `stagger_gap_s` (`>= 0.0`) and forward them to `PickingOrderGenerator` in both `statistical` and `exact` modes while rejecting invalid payloads (`max_concurrent_orders < 1`, negative/non-finite `stagger_gap_s`, or `stagger_gap_s > 0` without `max_concurrent_orders`) with HTTP 422 / `ValueError`. | ✓ VERIFIED | Verified `GenerateOrdersRequest` (`schemas.py:324-344`), `SimulationManager.trigger_pio_batch` (`sim_service.py:1341-1478`), `ProfileRunner.trigger_pio_batch` (`runtime.py:543-582`), and `routes.py:292-325`. Verified by `TestExtendedGenerateOrdersRequest` (`test_backend_schemas.py:932-1065`), `test_trigger_pio_batch_staggered_statistical_prng_invariance_and_validation` (`test_sim_service_pio_config.py:695-760`), and `test_post_orders_generate_staggered_statistical_and_exact_endpoints` (`test_api_pio_orders.py:918-1045`). |
| 6 | `PIOConfigSnapshot` and `PIOConfigResponse` expose optional `picking_station_count`, `fastest_picking_case_time_s`, and `picking_reserve_to_station_transit_s` (populated in `SimulationManager.get_pio_config()`, defaulting to `None` for existing DTO/schema constructor compatibility) so the frontend live schedule preview and physical-station hint have exact profile parameters. | ✓ VERIFIED | Verified `PIOConfigSnapshot` (`sim_service.py:234-236`), `SimulationManager.get_pio_config` (`sim_service.py:1180-1184`), and `PIOConfigResponse` / `from_dto` (`schemas.py:196-198, 259-261`). Verified in `test_backend_schemas.py:900-930`, `test_sim_service_pio_config.py`, `test_api_pio_orders.py`, and live smoke `GET /orders/config` (`2`, `8.0`, `20.0`). |
| 7 | Stepping the real `SimulationManager` / `SCPScheduler` dispatches staggered PIOs to physical picking stations only after each PIO's staggered `planned_start_time` is reached, and FastAPI `POST /orders/generate` broadcasts refreshed WebSocket snapshots immediately. | ✓ VERIFIED | Verified by `test_trigger_pio_batch_staggered_statistical_and_exact_with_scheduler_progression` (`test_sim_service_pio_config.py:591-694`), `test_post_orders_generate_staggered_statistical_and_exact_endpoints` WS broadcast assertions (`test_api_pio_orders.py:1046-1085`), `test_e2e_staggered_manual_batch_orders_and_scheduler_progression` (`test_e2e_digital_twin.py:137-270`), and the live smoke WebSocket broadcast check. |
| 8 | `GenerateOrdersRequest` and `PIOConfigResponse` TypeScript interfaces in `warehouse.ts` include optional `max_concurrent_orders?`, `stagger_gap_s?`, `picking_station_count?`, `fastest_picking_case_time_s?`, and `picking_reserve_to_station_transit_s?` with zero breaking changes to existing callers or test fixtures. | ✓ VERIFIED | Verified `warehouse_sim/frontend/src/types/warehouse.ts:489-491, 530-531` and clean `tsc --noEmit` + all `342/342` Vitest tests. |
| 9 | Pure helper `computeManualBatchSchedulePreview` in `utils/orderSchedulePreview.ts` accurately mirrors backend duration-packed virtual concurrency lane scheduling for both Statistical and Exact modes (including `ExactOrderSpec` explicit `planned_start_lead_time_s` pinned orders, multi-pallet cubature splits via `estimateExactOrderCubature`, `stagger_gap_s`, physical station exceedance detection, and graceful fallback when timing metadata is absent). | ✓ VERIFIED | Verified `warehouse_sim/frontend/src/utils/orderSchedulePreview.ts` (`lines 1-410`, importing `estimateExactOrderCubature` from `./orderBuilder`) and `8/8` unit tests in `orderSchedulePreview.test.ts` (`lines 1-414`). |
| 10 | `api.generateOrders` tests confirm `max_concurrent_orders` and `stagger_gap_s` serialize accurately without altering un-staggered payloads, and `orderSchedulePreview.test.ts` covers all mathematical and edge-case scenarios. | ✓ VERIFIED | Verified `api.test.ts:311-349` (`23/23` tests passing) and `orderSchedulePreview.test.ts` (`8/8` tests passing). |
| 11 | `OrderGeneratorModal` Manual tab (both Statistical and Exact sub-modes) provides controls to toggle and configure `max_concurrent_orders` (`>= 1`) and `stagger_gap_s` (`>= 0`, default `0`), validates them on submission, resets them cleanly on `Reset to Defaults`, and omits `max_concurrent_orders` / `stagger_gap_s` from `GenerateOrdersRequest` when the toggle is off so legacy behavior and payloads remain 100% intact. | ✓ VERIFIED | Verified `OrderGeneratorModal.tsx` (`handleToggleConcurrencyLimit` `152-162`, `handleReset` `164-188`, `handleSubmit` `468-493`, shared Manual UI `1119-1199`) and `OrderGeneratorModal.test.tsx` (`15/15` tests passing including `test_manual_statistical_staggered_submission_preview_and_reset`, `test_manual_exact_staggered_submission_with_pinned_override_and_station_hint`, and `test_manual_concurrency_client_side_validation_and_auto_tab_isolation`). |
| 12 | `OrderGeneratorModal` displays a compact live schedule preview summary in the Manual tab showing concurrency lanes, estimated wave/slot depth, and estimated start/finish span (including pinned-override counts in Exact mode and graceful fallback when timing metadata is absent), plus a non-blocking informational hint when `max_concurrent_orders` exceeds the physical picking station count. | ✓ VERIFIED | Verified `OrderGeneratorModal.tsx:286-353, 1201-1312` (`concurrency-station-hint` banner keeping submit button enabled, `manual-schedule-preview` card using `formatTimelineTime` and `formatDuration`, missing timing fallback, and pinned exact order note) and `OrderGeneratorModal.test.tsx:666-922`. |
| 13 | Automatic Waves tab (`AutoWaveConfigPanel`) remains completely unaffected. | ✓ VERIFIED | Verified via `git diff` (`AutoWaveConfigPanel.tsx` untouched) and `OrderGeneratorModal.test.tsx:916-922` (`tab-automatic-waves` does not mount concurrency controls or preview) + `AutoWaveConfigPanel.test.tsx` (`8/8` pass). |
| 14 | Frontend full verification (`npm --prefix warehouse_sim/frontend run verify`: `tsc --noEmit && vitest run && vite build`) passes with zero errors or skipped tests. | ✓ VERIFIED | Executed `npm --prefix warehouse_sim/frontend run verify` -> exit `0` (`tsc --noEmit` 0 errors; `vitest run` 25 files / 342 tests passed; `vite build` 1526 modules transformed in 2.01s). |
| 15 | End-to-end backend test and live isolated FastAPI + WebSocket + Vite preview SPA smoke check confirm staggered manual batch generation (`statistical` and `exact` modes with `max_concurrent_orders` and `stagger_gap_s`), `GET /orders/config` timing/station fields, live UI modal controls + preview + station hint, and `SCPScheduler` progression against a `/tmp` SQLite DB without mutating `warehouse_sim/src/data/warehouse_sim.db*`. | ✓ VERIFIED | Verified `test_e2e_staggered_manual_batch_orders_and_scheduler_progression` (`test_e2e_digital_twin.py:137-270`), targeted backend suite (`154 passed`), `OrderGeneratorModal.test.tsx` (`15 passed`), and isolated `/tmp` live FastAPI + WebSocket + Vite preview SPA smoke check (exit `0`, SHA-256 checksums of `warehouse_sim/src/data/warehouse_sim.db*` unchanged). |
| 16 | Full backend `pytest` suite (`warehouse_sim/.venv/bin/pytest warehouse_sim/tests -v`) passes with zero regressions across all test modules. | ✓ VERIFIED | Executed `warehouse_sim/.venv/bin/pytest warehouse_sim/tests -v` -> exit `0`: `401 passed, 14 warnings in 1719.04s (0:28:39)` across all `27` test modules. |

---

## Artifacts (Existence, Substantive, Wired)

| Path | Exists | Substantive | Wired |
|------|--------|-------------|-------|
| `warehouse_sim/src/generators/pio_generator.py` | ✓ | ✓ (1030 lines; `validate_concurrency_schedule_args`, `_apply_concurrency_lane_schedule`, `_generate_from_specs_with_metadata`, `generate_and_persist`, `generate_exact_orders`) | ✓ Imported and invoked by `sim_service.py` (`trigger_pio_batch`) and `test_pio_generator.py` |
| `warehouse_sim/src/services/sim_service.py` | ✓ | ✓ (2773 lines; `PIOConfigSnapshot` timing/station fields, `get_pio_config`, `trigger_pio_batch` concurrency args + validation) | ✓ Called by `ProfileRunner` (`runtime.py`) and tested in `test_sim_service_pio_config.py` |
| `warehouse_sim/backend/schemas.py` | ✓ | ✓ (626 lines; `PIOConfigResponse` timing/station fields, `GenerateOrdersRequest` concurrency/stagger fields + `model_validator`) | ✓ Used by `routes.py` and tested in `test_backend_schemas.py` |
| `warehouse_sim/backend/runtime.py` | ✓ | ✓ (1396 lines; `ProfileRunner.trigger_pio_batch` forwarding + WS broadcast) | ✓ Invoked by `routes.py` (`generate_orders`) |
| `warehouse_sim/backend/routes.py` | ✓ | ✓ (625 lines; `POST /simulation/{profile_id}/orders/generate` forwarding + 422 mapping) | ✓ Mounted on FastAPI `api_router`, tested in `test_api_pio_orders.py` and `test_e2e_digital_twin.py` |
| `warehouse_sim/frontend/src/types/warehouse.ts` | ✓ | ✓ (666 lines; optional Phase 5 fields on `PIOConfigResponse` & `GenerateOrdersRequest`) | ✓ Imported across `api.ts`, `orderSchedulePreview.ts`, `OrderGeneratorModal.tsx` |
| `warehouse_sim/frontend/src/utils/orderSchedulePreview.ts` | ✓ | ✓ (410 lines; pure duration-packed preview engine reusing `estimateExactOrderCubature`) | ✓ Imported by `OrderGeneratorModal.tsx` and `orderSchedulePreview.test.ts` |
| `warehouse_sim/frontend/src/components/OrderGeneratorModal.tsx` | ✓ | ✓ (1360 lines; Manual-tab concurrency controls, validation, reset, station hint, live preview) | ✓ Mounted in `App.tsx`, tested in `OrderGeneratorModal.test.tsx` (`15/15` pass) |
| `warehouse_sim/tests/test_pio_generator.py` | ✓ | ✓ (1878 lines, 23 tests incl. 4 Phase 5 tests) | ✓ Executed in `pytest` (`23/23` pass) |
| `warehouse_sim/tests/test_backend_schemas.py` | ✓ | ✓ (1323 lines, incl. timing/station & concurrency validation tests) | ✓ Executed in `pytest` (all pass) |
| `warehouse_sim/tests/test_sim_service_pio_config.py` | ✓ | ✓ (934 lines, incl. `SCPScheduler` step progression & PRNG invariance tests) | ✓ Executed in `pytest` (all pass) |
| `warehouse_sim/tests/test_api_pio_orders.py` | ✓ | ✓ (1085 lines, 11 tests incl. staggered endpoints, timeline & WS) | ✓ Executed in `pytest` (`11/11` pass) |
| `warehouse_sim/tests/test_e2e_digital_twin.py` | ✓ | ✓ (1482 lines, 11 tests incl. `test_e2e_staggered_manual_batch_orders_and_scheduler_progression`) | ✓ Executed in `pytest` (`11/11` pass) |
| `warehouse_sim/frontend/src/utils/__tests__/orderSchedulePreview.test.ts` | ✓ | ✓ (414 lines, 8 unit tests) | ✓ Executed in `vitest run` (`8/8` pass) |
| `warehouse_sim/frontend/src/services/__tests__/api.test.ts` | ✓ | ✓ (1070 lines, 23 tests incl. staggered `generateOrders` serialization) | ✓ Executed in `vitest run` (`23/23` pass) |
| `warehouse_sim/frontend/src/components/__tests__/OrderGeneratorModal.test.tsx` | ✓ | ✓ (923 lines, 15 tests incl. 3 Phase 5 component tests) | ✓ Executed in `vitest run` (`15/15` pass) |

---

## Key Links

| From | To | Via | Status |
|------|----|-----|--------|
| `OrderGeneratorModal.tsx` | `orderSchedulePreview.ts` | `computeManualBatchSchedulePreview(...)` in `useMemo` (`OrderGeneratorModal.tsx:314`) | ✓ WIRED |
| `orderSchedulePreview.ts` | `orderBuilder.ts` | `estimateExactOrderCubature(...)` (`orderSchedulePreview.ts:7, 298`) | ✓ WIRED |
| `OrderGeneratorModal.tsx` | `useSimStore.ts` / `api.ts` | `generateOrders(payload)` attaching `max_concurrent_orders` & `stagger_gap_s` only when `limitConcurrency` is true (`OrderGeneratorModal.tsx:468-497`) -> `POST /api/simulation/{id}/orders/generate` (`api.ts:227-238`) | ✓ WIRED |
| `routes.py` (`POST /orders/generate`) | `runtime.py` (`ProfileRunner`) | `runner.trigger_pio_batch(..., max_concurrent_orders=payload.max_concurrent_orders, stagger_gap_s=payload.stagger_gap_s)` (`routes.py:292-306`) | ✓ WIRED |
| `runtime.py` (`ProfileRunner`) | `sim_service.py` (`SimulationManager`) | `self.manager.trigger_pio_batch(...)` + `broadcast_snapshot(snapshot)` (`runtime.py:563-582`) | ✓ WIRED |
| `sim_service.py` (`SimulationManager`) | `pio_generator.py` (`PickingOrderGenerator`) | `validate_concurrency_schedule_args` (`1374`) -> `generate_exact_orders` / `generate_and_persist` (`1461-1477`) -> `_apply_concurrency_lane_schedule` (`888, 934`) | ✓ WIRED |
| `sim_service.py` (`get_pio_config`) | `OrderGeneratorModal.tsx` | `PIOConfigSnapshot` -> `PIOConfigResponse.from_dto` (`schemas.py:259-261`) -> `ordersConfig.{picking_station_count, fastest_picking_case_time_s, picking_reserve_to_station_transit_s}` (`OrderGeneratorModal.tsx:143, 318-319`) | ✓ WIRED |

---

## Empirical Command Output

1. **`npm --prefix warehouse_sim/frontend run verify`**:
   - `Command exited with code 0.`
   - `tsc --noEmit`: 0 TypeScript errors.
   - `vitest run`: `Test Files  25 passed (25)`, `Tests  342 passed (342)` in `5.39s`.
   - `vite build`: `✓ 1526 modules transformed.`, `dist/index.html 0.56 kB`, `dist/assets/index-lCM3eKoE.css 49.03 kB`, `dist/assets/index-CtN0FI8P.js 509.51 kB`, `✓ built in 2.01s`.
2. **Targeted Phase 5 backend suite (`warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_pio_generator.py warehouse_sim/tests/test_backend_schemas.py warehouse_sim/tests/test_sim_service_pio_config.py warehouse_sim/tests/test_api_pio_orders.py warehouse_sim/tests/test_e2e_digital_twin.py -v`)**:
   - `Command exited with code 0.`
   - Output: `154 passed, 5 warnings in 71.06s (0:01:11)`.
3. **Isolated Live Stack Smoke Verification (`/tmp/verifier_phase5_smoke_*` SQLite DB, ephemeral Uvicorn + Vite preview ports)**:
   - `Command exited with code 0.`
   - Output:
     - `SPA OK: http://127.0.0.1:50237/ + 2 built assets returned 200`
     - `Isolated DB OK: 3 profiles, 0 pre-existing saved states`
     - `Orders Config OK: picking_station_count=2, fastest_picking_case_time_s=8.0, picking_reserve_to_station_transit_s=20.0`
     - `Live API + WebSocket + Timeline + 422 validation OK!` (verified WS initial + post-generate broadcasts, staggered statistical `[15.0, 15.0, 79.0, 79.0]`, staggered exact + pinned `[200.0, 25.0, 251.0]`, and HTTP `422` validation errors).
4. **Full backend `pytest` suite (`warehouse_sim/.venv/bin/pytest warehouse_sim/tests -v`)**:
   - `Command exited with code 0.`
   - Output: `401 passed, 14 warnings in 1719.04s (0:28:39)` across all `27` `warehouse_sim/tests/test_*.py` modules.
5. **Production DB Integrity & Repository Hygiene (`sha256sum warehouse_sim/src/data/warehouse_sim.db*` & `git status --short`)**:
   - `warehouse_sim.db`: `4240495f08862763ec35a8c85b7fbeca719e583114893334f1f63077afeabe3b` (identical before and after all tests/smoke runs).
   - `warehouse_sim.db-shm`: `e4c6770a7f768588333a6962b75e8808b3062793ecb7f812034bb39366bd5646` (identical).
   - `warehouse_sim.db-wal`: `0cdcf563cf7085dfd49c3b3e7207160f340cb0cba302c06dbf8b5aa3160cc369` (identical).
   - `git status --short`: only pre-existing `M warehouse_sim/src/data/warehouse_sim.db-shm` and `M warehouse_sim/src/data/warehouse_sim.db-wal`.
6. **Anti-pattern scans (`grep -rnE`)**:
   - `TODO|FIXME|XXX|HACK|PLACEHOLDER|stub` across all 8 modified source files: `0` matches.
   - `console\.log|coming soon|Not implemented|lorem ipsum|onClick=\{\(\) => \{\}\}` across all 8 modified source files: `0` matches.
   - `placeholder` in `OrderGeneratorModal.tsx`: matched only two HTML `<input placeholder="Active config default">` attributes (`lines 1058, 1081`).

---

## Anti-Patterns Found
None (0 blockers, 0 warnings).

---

## Human Verification Needed (Optional Visual Polish Check)
1. **Interactive Browser Visual Review**: Open the `Generate Picking Orders` modal in a live browser session (`http://localhost:3000`) across both `Statistical` and `Exact Orders` tabs, toggle `Stagger & Limit Concurrent Picking Orders`, enter a value exceeding physical picking stations (e.g., `4`), and visually inspect spacing, amber hint banner alignment, and `Live Schedule Preview` card legibility. (All DOM structure, client validation, payload serialization, preview calculation, and backend/WS integration are verified programmatically above.)

---

## Verdict
Phase 5 (`Staggered Batch Picking Order Scheduling & Concurrency Control`) passes **16/16** must-haves with zero failures, zero regressions across `401/401` backend tests and `342/342` frontend tests, clean `tsc --noEmit` and `vite build`, verified live FastAPI/WebSocket/Vite preview smoke behavior, and untouched production database state (`warehouse_sim/src/data/warehouse_sim.db*`).
