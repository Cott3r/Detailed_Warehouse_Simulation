---
phase: 1
plan: "01"
completed_at: "2026-11-20T08:40:00+01:00"
duration_minutes: 8
---

# Summary: Plan 1.1 — Backend Schema & Multi-Instance Order Timeline Emission

## Results
- 3/3 tasks completed atomically with one commit per task.
- All targeted verification suites and additional `test_api_pio_orders.py` regression checks passed.

## Tasks Completed
| Task | Description | Commit | Status |
|------|-------------|--------|--------|
| 1 | Extend `OrderTimelineStage` schema with optional instance metadata (`instance_id`, `label`, `entity_id`, `entity_code`) and schema tests | `00f2a1b` | ✅ |
| 2 | Emit per-instance stages in `SimulationManager.get_order_timeline` and attach PIO `order_lineage` (`linked_rpos`, `shipping_tpos`) in `runtime.py` | `28e8602` | ✅ |
| 3 | Add `TestOrderTimelineMultiInstance` unit tests and `test_get_order_timeline_multi_rpo_exact_order` API test | `44400f5` | ✅ |

## Deviations Applied
None — executed as planned.

*(Execution environment note: This isolated git worktree did not contain a local gitignored `warehouse_sim/.venv`, so verification commands invoked the main workspace interpreter `/home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/.venv/bin/python -m pytest` with `PYTHONPATH=.` after confirming `warehouse_sim.backend.schemas.__file__` resolved to the worktree copy. Pre-existing deleted WAL files `warehouse_sim/src/data/warehouse_sim.db-shm` and `warehouse_sim/src/data/warehouse_sim.db-wal` in the worktree were left unstaged.)*

## Files Changed
- `warehouse_sim/backend/schemas.py` — Added optional `instance_id`, `label`, `entity_id`, `entity_code` fields (all defaulting to `None`) to `OrderTimelineStage`.
- `warehouse_sim/src/services/sim_service.py` — Refactored `SimulationManager.get_order_timeline` to emit individual `REPACKING` stages per linked RPO, `PICKING` span with PIO/station metadata, individual `SHIPPING` stages per Corridor D TPO (ignoring future scheduled `arrival_time` on active TPOs), separate zero-duration `SHIPPED` milestone, explicit `is not None` timestamp chaining (`_first_present`) preserving `0.0`, and intact `OrderTimelineItem` summary fields.
- `warehouse_sim/backend/runtime.py` — Attached `order_lineage` (`planned_start_time`, `planned_finish_time`, `latest_finish_time`, `actual_start_time`, `actual_finish_time`, `linked_rpos`, `shipping_tpos`) to `EntityInspectorDetail` for PIO entities inside `_inspect_entity_sync`.
- `warehouse_sim/tests/test_backend_schemas.py` — Updated `TestOrderTimelineSchemas` to verify default `None` behavior and full metadata serialization.
- `warehouse_sim/tests/test_sim_service.py` — Added `TestOrderTimelineMultiInstance` covering overlapping completed RPOs, mixed completed/active RPOs with in-transit Corridor B trays, multi-Corridor-D TPO shipping + `SHIPPED` milestone, and `0.0` `repacking_start_time` preservation on `PLANNED`.
- `warehouse_sim/tests/test_api_routes.py` — Added `test_get_order_timeline_multi_rpo_exact_order` testing a real stepped multi-SKU exact order across `/orders/timeline` and `/entities/{pio_number}`.

## Must-Haves Verified
- [x] `OrderTimelineStage` supports optional `instance_id`, `label`, `entity_id`, `entity_code` with `None` defaults.
- [x] Multiple `RepackingOrder`s linked to one PIO emit separate `REPACKING` stages instead of collapsing into `[min(start), max(end)]`.
- [x] `SHIPPING` and `SHIPPED` emit as separate stage spans, and multiple Corridor D TPOs emit separate `SHIPPING` spans.
- [x] `test_backend_schemas.py`, `test_sim_service.py`, and `test_api_routes.py` pass without regressions.

## Verification
- `PYTHONPATH=. /home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/.venv/bin/python -m pytest warehouse_sim/tests/test_backend_schemas.py -k "OrderTimeline"`: `5 passed, 76 deselected in 0.53s` ✅
- `PYTHONPATH=. /home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/.venv/bin/python -m pytest warehouse_sim/tests/test_sim_service.py warehouse_sim/tests/test_api_routes.py -k "timeline or inspect_entity"`: `7 passed, 47 deselected in 11.25s` ✅
- `PYTHONPATH=. /home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/.venv/bin/python -m pytest warehouse_sim/tests/test_sim_service.py warehouse_sim/tests/test_api_routes.py -k "TestOrderTimelineMultiInstance or test_get_order_timeline_multi_rpo_exact_order"`: `5 passed, 54 deselected in 15.31s` ✅
- `PYTHONPATH=. /home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/.venv/bin/python -m pytest warehouse_sim/tests/test_backend_schemas.py warehouse_sim/tests/test_sim_service.py warehouse_sim/tests/test_api_routes.py`: `140 passed in 74.74s` ✅
- `PYTHONPATH=. /home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/.venv/bin/python -m pytest warehouse_sim/tests/test_api_pio_orders.py`: `10 passed in 16.24s` ✅

## Deferred
- Full `warehouse_sim` `pytest` suite (`>15` minutes) and frontend Vitest/TypeScript checks remain for the integrated Phase 1 verification / subsequent waves.
