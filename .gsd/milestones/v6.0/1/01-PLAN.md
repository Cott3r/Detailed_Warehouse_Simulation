---
phase: 1
plan: "01"
wave: 1
depends_on: []
files_modified:
  - warehouse_sim/backend/schemas.py
  - warehouse_sim/src/services/sim_service.py
  - warehouse_sim/backend/runtime.py
  - warehouse_sim/tests/test_backend_schemas.py
  - warehouse_sim/tests/test_sim_service.py
  - warehouse_sim/tests/test_api_routes.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "OrderTimelineStage exposes optional backward-compatible instance metadata (instance_id, label, entity_id, entity_code) defaulting to None."
    - "SimulationManager.get_order_timeline emits one separate REPACKING OrderTimelineStage per linked RepackingOrder and one separate SHIPPING stage per Corridor D TransportOrder (plus a separate SHIPPED completion milestone) instead of collapsing them into [min(start), max(end)]."
    - "All existing OrderTimelineItem summary fields (repacking_start_time, repacking_end_time, picking_start_time, picking_end_time, shipped_sim_time, linked_rpo_count, counts_by_stage) remain intact and consistent with emitted stage instances."
    - "EntityInspectorDetail for PIO entities includes linked_rpos and shipping_tpos instance records in order_lineage so /orders drill-down shows individual RPO/TPO instances."
  artifacts:
    - "warehouse_sim/backend/schemas.py defines instance_id, label, entity_id, entity_code on OrderTimelineStage"
    - "warehouse_sim/src/services/sim_service.py emits non-collapsed multi-instance stages in get_order_timeline"
    - "warehouse_sim/backend/runtime.py attaches linked_rpos and shipping_tpos to PIO order_lineage"
    - "warehouse_sim/tests/test_sim_service.py tests multi-RPO and multi-TPO non-collapsed timeline emission"
  key_links:
    - "sim_service.get_order_timeline constructs OrderTimelineStage objects using schemas.OrderTimelineStage with instance_id/label/entity_id/entity_code"
    - "routes.get_order_timeline and runtime.inspect_entity surface the updated schemas and PIO lineage payloads"
---

# Plan 1.1: Backend Schema & Multi-Instance Order Timeline Emission

## Objective
Extend the backend `OrderTimelineStage` schema, `SimulationManager.get_order_timeline`, and PIO entity inspection payloads so that every linked `RepackingOrder` (`REPACKING`), `PICKING` span, Corridor D `SHIPPING` `TransportOrder`, and `SHIPPED` completion milestone is emitted as a distinct `OrderTimelineStage` instance with deterministic metadata (`instance_id`, `label`, `entity_id`, `entity_code`) rather than being collapsed into `[min(start), max(end)]` or dropped after the first TPO.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/ROADMAP.md`
- `.gsd/phases/1/RESEARCH.md`
- `warehouse_sim/backend/schemas.py`
- `warehouse_sim/src/services/sim_service.py`
- `warehouse_sim/backend/runtime.py`
- `warehouse_sim/tests/test_backend_schemas.py`
- `warehouse_sim/tests/test_sim_service.py`
- `warehouse_sim/tests/test_api_routes.py`

## Tasks

<task type="auto">
  <name>Extend OrderTimelineStage schema with optional instance metadata</name>
  <files>
    warehouse_sim/backend/schemas.py
    warehouse_sim/tests/test_backend_schemas.py
  </files>
  <action>
    Update `OrderTimelineStage` in `warehouse_sim/backend/schemas.py` (around lines 397-405) to add backward-compatible optional instance metadata fields:
    - `instance_id: Optional[str] = None`
    - `label: Optional[str] = None`
    - `entity_id: Optional[UUID] = None`
    - `entity_code: Optional[str] = None`

    Add unit tests in `TestOrderTimelineSchemas` (`warehouse_sim/tests/test_backend_schemas.py`) verifying:
    1. Minimal construction `OrderTimelineStage(stage="PLANNED", status="PENDING")` keeps all 4 new fields as `None`.
    2. Full construction with `instance_id`, `label`, `entity_id`, `entity_code` serializes cleanly via `model_dump()` and `model_dump_json()`.

    AVOID: Changing the `Literal[...]` sets on `OrderTimelineStage.stage` or `OrderTimelineStage.status`, or making any new field required, because existing schema, API route (`test_api_routes.py:438, 672`), and frontend tests depend on those exact 6 stage literals and 4 status literals plus default `None` behavior.
    USE: Additive `Optional[...] = None` fields on `OrderTimelineStage`.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_backend_schemas.py -k "OrderTimeline"
  </verify>
  <done>
    `OrderTimelineStage` validates both minimal 2-field instances and metadata-rich instances, and all `TestOrderTimelineSchemas` tests pass.
  </done>
</task>

<task type="auto">
  <name>Emit per-instance stages in get_order_timeline and PIO stage instances in runtime</name>
  <files>
    warehouse_sim/src/services/sim_service.py
    warehouse_sim/backend/runtime.py
  </files>
  <action>
    1. Refactor `SimulationManager.get_order_timeline` in `warehouse_sim/src/services/sim_service.py` (lines 1827-2273) to emit individual non-collapsed `OrderTimelineStage` instances while preserving all `OrderTimelineItem` summary fields (`repacking_start_time`, `repacking_end_time`, `picking_start_time`, `picking_end_time`, `shipped_sim_time`, `linked_rpo_count`, `lifecycle_stage`, `counts_by_stage`):
       - Use explicit `is not None` checks (via a local helper or ternary) instead of `or` when chaining numeric `sim_time` values so valid `0.0` timestamps are never skipped as falsy.
       - **`PLANNED`**: Emit 1 span with `instance_id="PLANNED"`, `label="Planned"`, `entity_id=pio.id`, `entity_code=pio.pio_number`. Set `p_end` using the earliest actual execution start (`repacking_start_time` if not None, else `picking_start_time` if not None, else `float(pio.planned_start_time)`), clamped to `max(p_start, p_end)` for `COMPLETED` so `duration_s >= 0.0`.
       - **`REPACKING`**: Sort `linked_rpos` deterministically by `(r.actual_start_time if r.actual_start_time is not None else r.planned_start_time, r.rpo_number)`. For EACH `rpo` in `linked_rpos`:
         - Collect forward TPOs `[t for t in pio_tpos if t.related_rpo_id == rpo.id]` and Corridor B tray TPOs `corridor_b_tpos_by_rpo.get(rpo.id, [])`.
         - Resolve per-RPO start `r_start`: collect `[float(rpo.actual_start_time)]` (if set) plus `[float(t.start_time) for t in r_forward if t.start_time is not None]` and `[float(t.release_time) for t in r_forward if t.start_time is None and t.release_time is not None]`. If non-empty, `r_start = min(start_candidates)`. Else if `rpo.status in (OrderStatus.RELEASED, OrderStatus.IN_PROGRESS, OrderStatus.COMPLETED)`, fall back to `float(rpo.planned_start_time)`. Else (`PLANNED`) `r_start = None` (`status="PENDING"`, `end=None`, `duration_s=None`).
         - Resolve per-RPO completion: an individual RPO is `COMPLETED` when `rpo.status == OrderStatus.COMPLETED` and all its `b_tpos` have `bt.status == OrderStatus.COMPLETED` (note: an empty `b_tpos` list counts as completed). When completed, `r_end = max([r_start] + ([float(rpo.actual_finish_time)] if rpo.actual_finish_time is not None else []) + [float(bt.arrival_time) for bt in b_tpos if bt.arrival_time is not None] + [float(bt.start_time) for bt in b_tpos if bt.arrival_time is None and bt.start_time is not None])`. Otherwise, `r_status = "BLOCKED"` if `pio.status == OrderStatus.BLOCKED` else `"ACTIVE"`, and `r_end = max(r_start, current_sim_time)`.
         - Emit `OrderTimelineStage(stage="REPACKING", status=r_status, start_sim_time=r_start, end_sim_time=r_end, duration_s=round(max(0.0, r_end - r_start), 3) if r_start is not None and r_end is not None else None, instance_id=rpo.rpo_number, label=f"{rpo.rpo_number} · {station_map[rpo.target_station_id]}" if rpo.target_station_id in station_map else rpo.rpo_number, entity_id=rpo.id, entity_code=rpo.rpo_number)`.
         - Compute `OrderTimelineItem.repacking_start_time` as `min(r_starts)` across started RPOs (or `None`), and `repacking_end_time` as `max(r_ends)` only when `linked_rpos` is non-empty and all emitted RPO stages are `"COMPLETED"` (otherwise `None`).
       - **`PICKING`**: Emit the PIO station picking stage with `instance_id=pio.pio_number`, `label=f"{pio.pio_number} · {target_station_code}" if target_station_code else pio.pio_number`, `entity_id=pio.id`, `entity_code=pio.pio_number` (clamping `k_end = max(k_start, k_end)` when `k_start` and `k_end` are both present).
       - **`SHIPPING` and `SHIPPED`**: Collect ALL Corridor D TPOs `[t for t in pio_tpos if t.target_zone in ("SHIPPING_BUFFER", "ZONE_5_SHIPPING_BUFFER")]` sorted by `(t.start_time if t.start_time is not None else (t.release_time if t.release_time is not None else float("inf")), t.tpo_number)` (remove the `break`).
         - Update `shipped_sim_time`: if `corridor_d_tpos` is non-empty and all have `t.status == OrderStatus.COMPLETED`, set `shipped_sim_time = max(float(t.arrival_time if t.arrival_time is not None else (t.start_time if t.start_time is not None else (pio.actual_finish_time if pio.actual_finish_time is not None else current_sim_time))) for t in corridor_d_tpos)`. Else if `not corridor_d_tpos` and `pio.status == OrderStatus.COMPLETED` and `picking_end_time is not None`, `shipped_sim_time = picking_end_time`.
         - Update `lifecycle_stage` shipping checks to use `all(t.status == OrderStatus.COMPLETED for t in corridor_d_tpos)` vs `any(t.status in (OrderStatus.IN_PROGRESS, OrderStatus.WAITING_FOR_TRANSPORT) for t in corridor_d_tpos)` when `corridor_d_tpos` is non-empty.
         - Emit `SHIPPING` separately from `SHIPPED`:
           - If `corridor_d_tpos` is non-empty: emit one `OrderTimelineStage(stage="SHIPPING", ...)` per `d_tpo` (`instance_id=d_tpo.tpo_number`, `label=f"{d_tpo.tpo_number} · Shipping"`, `entity_id=d_tpo.id`, `entity_code=d_tpo.tpo_number`, using `d_tpo.arrival_time` only when `d_tpo.status == OrderStatus.COMPLETED` and `current_sim_time` when active/blocked, clamping `s_end >= s_start`). If all `corridor_d_tpos` are `COMPLETED` and `shipped_sim_time is not None`, also emit `OrderTimelineStage(stage="SHIPPED", status="COMPLETED", start_sim_time=shipped_sim_time, end_sim_time=shipped_sim_time, duration_s=0.0, instance_id="SHIPPED", label="Shipped", entity_id=pio.id, entity_code=pio.pio_number)`.
           - If `corridor_d_tpos` is empty: if `picking_end_time is None`, emit `SHIPPING` (`PENDING`, `instance_id="SHIPPING"`, `label="Shipping"`, `entity_id=pio.id`, `entity_code=pio.pio_number`). Else if `shipped_sim_time is not None`, emit `SHIPPING` (`COMPLETED`, `[picking_end_time, shipped_sim_time]`) AND `SHIPPED` (`COMPLETED`, `[shipped_sim_time, shipped_sim_time]`, `duration_s=0.0`). Else emit `SHIPPING` (`ACTIVE`, `[picking_end_time, max(picking_end_time, current_sim_time)]`).
       - **`BLOCKED`**: When `lifecycle_stage == "BLOCKED"`, emit `OrderTimelineStage(stage="BLOCKED", status="BLOCKED", start_sim_time=repacking_start_time if repacking_start_time is not None else float(pio.planned_start_time), end_sim_time=None, duration_s=None, instance_id="BLOCKED", label="Blocked", entity_id=pio.id, entity_code=pio.pio_number)`.

    2. In `warehouse_sim/backend/runtime.py` inside `_inspect_entity_sync` for `pio_obj is not None` (lines 581-651):
       - Query `TransportOrder` rows with `related_pio_id == pio_obj.id` (`uow.orders.get_transport_orders(state_id)`), collect linked `RepackingOrder`s (`linked_rpos`) and Corridor D `shipping_tpos`, look up station codes from `RepackingStation`, and attach `order_lineage` containing `planned_start_time`, `planned_finish_time`, `latest_finish_time`, `actual_start_time`, `actual_finish_time`, `linked_rpos` (sorted list of dicts with `entity_id`, `rpo_number`, `status`, `target_station_code`, `layers_to_repack`, `cases_to_yield`, `actual_start_time`, `actual_finish_time`), and `shipping_tpos` (sorted list of dicts with `entity_id`, `tpo_number`, `status`, `source_zone`, `target_zone`, `start_time`, `arrival_time`).

    AVOID: Emitting one `PICKING` bar per Corridor C single-case tray TPO (a 30-case PIO creates 30 tray TPOs inside `[actual_start_time, actual_finish_time]`, which would explode row height to 30+ sub-lanes), and avoid reading `arrival_time` on an `IN_PROGRESS` TPO as a completed end time because `engine.py` writes future scheduled `arrival_time` before `TPO_ARRIVAL` occurs.
    USE: Per-RPO `REPACKING` spans, PIO `PICKING` span, per-Corridor-D-TPO `SHIPPING` spans, separate `SHIPPED` milestone, and explicit `is not None` timestamp checks.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_sim_service.py warehouse_sim/tests/test_api_routes.py -k "timeline or inspect_entity"
  </verify>
  <done>
    `get_order_timeline` emits separate `OrderTimelineStage` entries per linked RPO, per Corridor D shipping TPO, and separates `SHIPPING` from `SHIPPED`; PIO inspection returns `order_lineage.linked_rpos` and `order_lineage.shipping_tpos`.
  </done>
</task>

<task type="auto">
  <name>Add unit and API tests for multi-instance timeline emission and PIO lineage</name>
  <files>
    warehouse_sim/tests/test_sim_service.py
    warehouse_sim/tests/test_api_routes.py
  </files>
  <action>
    1. In `warehouse_sim/tests/test_sim_service.py`, add a dedicated test class (e.g., `TestOrderTimelineMultiInstance`) using `loaded_manager` (and direct `db.unit_of_work()` entity setup where deterministic overlapping/sequential RPOs + multi-TPO shipping are persisted) verifying:
       - A PIO with 2+ linked `RepackingOrder`s having distinct start/finish times (e.g., overlapping `10..40` and `25..65`, or one `COMPLETED` and one `IN_PROGRESS`) emits 2 separate `REPACKING` `OrderTimelineStage` items with distinct `instance_id`, `entity_id`, `entity_code`, `label`, `start_sim_time`, `end_sim_time`, and `status` rather than collapsing them to `[10, 65]`.
       - Summary fields `repacking_start_time` (`min`), `repacking_end_time` (`None` while one RPO is active, `max` once all complete), and `linked_rpo_count == 2` remain accurate.
       - A completed PIO with 2 Corridor D `SHIPPING_BUFFER` TPOs emits 2 distinct `SHIPPING` `OrderTimelineStage` items plus a separate zero-duration `SHIPPED` milestone (`start_sim_time == end_sim_time == shipped_sim_time`, `duration_s == 0.0`).
       - `0.0` `repacking_start_time` is preserved on `PLANNED.end_sim_time` (not skipped as falsy).
    2. In `warehouse_sim/tests/test_api_routes.py`, extend timeline / entity inspection assertions (or add `test_get_order_timeline_multi_rpo_exact_order`) generating an exact multi-SKU order that requires repacking across 2+ RPOs, stepping the simulation, and asserting `GET /orders/timeline` returns distinct `REPACKING` stage items with `instance_id`/`entity_code`, and `GET /entities/{pio_number}` returns `order_lineage["linked_rpos"]`.

    AVOID: Relaxing or modifying existing assertions in `test_api_routes.py` (`test_get_order_timeline_success`, `high_throughput_warehouse` stage invariants).
    USE: Deterministic test fixtures that test both synthetic overlapping RPO/TPO edge cases and real FastAPI stepped execution.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_backend_schemas.py warehouse_sim/tests/test_sim_service.py warehouse_sim/tests/test_api_routes.py
  </verify>
  <done>
    All tests in `test_backend_schemas.py`, `test_sim_service.py`, and `test_api_routes.py` pass with 0 failures, verifying multi-instance stage emission and backward compatibility.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `OrderTimelineStage` supports optional `instance_id`, `label`, `entity_id`, `entity_code` with `None` defaults.
- [ ] Multiple `RepackingOrder`s linked to one PIO emit separate `REPACKING` stages instead of collapsing into `[min(start), max(end)]`.
- [ ] `SHIPPING` and `SHIPPED` emit as separate stage spans, and multiple Corridor D TPOs emit separate `SHIPPING` spans.
- [ ] `test_backend_schemas.py`, `test_sim_service.py`, and `test_api_routes.py` pass without regressions.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in tests
