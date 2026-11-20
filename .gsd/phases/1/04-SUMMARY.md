---
phase: 1
plan: "04"
completed_at: 2026-11-20T09:15:30+01:00
duration_minutes: 30
---

# Summary: Plan 1.4 — End-to-End Multi-Instance Timeline Verification & Live `/orders` Check

## Results
- `2/2` tasks completed
- All targeted E2E, full frontend (`tsc --noEmit`, `vitest run`, `vite build`), live `/orders` headless Chromium, and full backend `pytest` (`351/351`) checks passed with zero regressions

## Tasks Completed
| Task | Description | Commit | Status |
|------|-------------|--------|--------|
| 1 | Add E2E multi-RPO order timeline test in `test_e2e_digital_twin.py` | `dc35104` | ✅ |
| 2 | Execute full frontend verify, full backend pytest suite, and live `/orders` route check | *(read-only verification; no source changes required)* | ✅ |

## Deviations Applied
- **Task 2 read-only execution:** Task 2 in `04-PLAN.md` specified read-only verification unless a regression was discovered. Because `npm --prefix warehouse_sim/frontend run verify`, the live `uvicorn` + `vite preview` + headless Chrome `/orders` check, and `warehouse_sim/.venv/bin/pytest warehouse_sim/tests` all passed cleanly without regressions, no source edits were made and no `--allow-empty` commit was fabricated.
- **Headless Chromium CDP check:** Neither `playwright` nor `selenium` was installed in `warehouse_sim/.venv`, so live `/orders` DOM verification ran via `/usr/bin/google-chrome --headless=new` driven over Chrome DevTools Protocol (`websockets` + `httpx`) against `uvicorn` (`create_app` with an isolated temporary SQLite DB on port `54571`) and `vite preview` (on port `52921` proxying `/api` and `/ws` to backend port `54571`).

## Files Changed
- `warehouse_sim/tests/test_e2e_digital_twin.py` — Added `UUID` import and `test_e2e_multi_rpo_order_timeline_instances` verifying `default_warehouse` with `auto_generate_pios=False`, exact multi-SKU order (`SKU-1001`: 24 cases, `SKU-1003`: 18 cases), `15.0s` stepping, active mid-flight `REPACKING` multi-instance spans, completed non-collapsed `REPACKING` spans (`instance_id`, `entity_code`, valid `entity_id` UUID, non-negative `duration_s`), separate `SHIPPING` and `SHIPPED` (`duration_s == 0.0`) stages, `?state_id=` timeline parity, `/state?sim_time=...` `REPLAY` reconstruction, and `/entities/{pio_number}` `order_lineage.linked_rpos` + `shipping_tpos` inspection.

## Verification
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_e2e_digital_twin.py`: ✅ Passed (`10` passed in `42.52s`)
- `npm --prefix warehouse_sim/frontend run verify` (`tsc --noEmit && vitest run && vite build`): ✅ Passed (`0` TS errors; `20` test files, `256` tests passed in `6.70s`; `vite build` transformed `1519` modules in `2.27s`)
- Live `uvicorn` + `vite preview` + headless Chrome `/orders` verification: ✅ Passed (`PIO-000599` generated and stepped to `SHIPPED`; `5` `REPACKING` RPO instances `RPO-000602`..`RPO-000698`, `1` `SHIPPING` instance `TPO-000770`, and `1` `SHIPPED` milestone rendered across `9` vertically non-overlapping sub-lanes; `order-sla-marker-PIO-000599` height `252px`, `timeline-playhead` height `265px`, sticky column `left: 80px` invariant under `scrollLeft: 240` at `2x` zoom; clicking row opened `EntityInspector` displaying `PIO-000599` and linked `RPO-` instances; `0` console errors, `0` page exceptions, `0` HTTP `>=400` responses; all processes and temp directories cleanly terminated)
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests`: ✅ Passed (`351` passed, `11` warnings in `1487.29s` / `0:24:47`)

## Must-Haves Check
- [x] E2E multi-SKU test in `test_e2e_digital_twin.py` confirms separate `REPACKING` instances and separate `SHIPPING`/`SHIPPED` stages through physical simulation execution and `REPLAY`/`state_id` queries.
- [x] `npm --prefix warehouse_sim/frontend run verify` (`tsc --noEmit && vitest run && vite build`) passes completely.
- [x] Live `/orders` verification confirms multi-lane and multi-instance rendering with zero errors.
- [x] Full `warehouse_sim/.venv/bin/pytest warehouse_sim/tests` passes completely.

## Deferred
None.
