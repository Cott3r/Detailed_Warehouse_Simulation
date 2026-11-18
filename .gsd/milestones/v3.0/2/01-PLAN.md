---
phase: 2
plan: 01
wave: 1
depends_on: []
files_modified:
  - warehouse_sim/src/simulation/recorder.py
  - warehouse_sim/backend/schemas.py
  - warehouse_sim/tests/test_recorder.py
  - warehouse_sim/tests/test_backend_schemas.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "CorridorTelemetry schema exposes lane_count, queued_count, and queued_lus (capped) with exact counts for all corridors."
    - "CorridorTelemetry lane_count reflects profile-configured parallel paths (n for Corridor B, m for Corridor C, None for Corridors A and D)."
    - "InTransitLU populates lane_index and related_order_number during snapshot reconstruction."
    - "Live WebSocket snapshots preserve < 64 KB payload target with high-speed aggregation and 100-item zone caps intact."
  artifacts:
    - "warehouse_sim/src/simulation/recorder.py"
    - "warehouse_sim/backend/schemas.py"
    - "warehouse_sim/tests/test_recorder.py"
    - "warehouse_sim/tests/test_backend_schemas.py"
---

# Plan 2.01: Corridor Lane Telemetry & Snapshot Schemas

## Objective
Extend `CorridorTelemetry` in `recorder.py` and `backend/schemas.py` with `lane_count`, `queued_count`, and a capped list of `queued_lus`, and update `MovementRecorder.reconstruct_snapshot_at` to populate these fields alongside `InTransitLU.related_order_number` while preserving the `< 64 KB` 20–30 Hz WebSocket payload cap.

## Context
Load these files for context:
- [.gsd/SPEC.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/SPEC.md)
- [.gsd/ROADMAP.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/ROADMAP.md)
- [.gsd/phases/2/RESEARCH.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/phases/2/RESEARCH.md)
- [warehouse_sim/src/simulation/recorder.py](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/src/simulation/recorder.py)
- [warehouse_sim/backend/schemas.py](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/backend/schemas.py)

## Tasks

<task type="auto">
  <name>Extend CorridorTelemetry and QueuedLU schemas and populate lane counts and queues in MovementRecorder</name>
  <files>
    warehouse_sim/src/simulation/recorder.py
    warehouse_sim/backend/schemas.py
  </files>
  <action>
    1. In `warehouse_sim/src/simulation/recorder.py`:
       - Define `QueuedLU(BaseModel)` representing an LU waiting for corridor transport:
         - `tpo_id: UUID`
         - `tpo_number: str`
         - `related_order_number: Optional[str] = None`
         - `loading_aid_type: Literal["PALLET", "TRAY"]`
         - `item_number: str`
         - `quantity_cases: int`
         - `source_zone: str`
         - `target_zone: str`
         - `priority: int`
         - `release_time: float`
       - In `CorridorTelemetry`:
         - Add `lane_count: Optional[int] = Field(default=None, ge=1, description="Number of parallel lanes (n for Corridor B, m for Corridor C, None for unconstrained)")`.
         - Add `queued_count: int = Field(default=0, ge=0, description="Total number of LUs currently queued waiting for transport")`.
         - Add `queued_lus: List[QueuedLU] = Field(default_factory=list, description="Capped list of queued LUs waiting for a free lane")`.
       - In `MovementRecorder.reconstruct_snapshot_at`:
         - Derive corridor lane counts from profile config:
           - For `CORRIDOR_B`: `lane_count = corridor_b_paths` (`repacking_robot.count + repacking_worker.count`).
           - For `CORRIDOR_C`: `lane_count = corridor_c_paths` (from `transport.corridor_c_paths` or defaulting to `picking_robot.count`).
           - For `CORRIDOR_A` and `CORRIDOR_D`: `lane_count = None` (unconstrained).
         - In a single pass over `tpos = uow.orders.get_transport_orders(state_id)`:
           - For each corridor `cid`:
             - In `LIVE` mode (or `T == state.sim_time`): filter `tpo.status == OrderStatus.WAITING_FOR_TRANSPORT` matching `self.resolve_corridor_id(tpo.source_zone, tpo.target_zone) == cid`.
             - In `REPLAY` mode (`T < state.sim_time`): filter `rel_time <= T and (st_time is None or st_time > T) and tpo.status != OrderStatus.CANCELLED` matching `resolve_corridor_id(...) == cid`.
             - Sort queued TPOs deterministically by `(release_time, priority, tpo_number)`.
             - Populate `queued_count = len(matching_queued_tpos)`.
             - Populate `queued_lus`: if `high_speed_aggregation` is active (`speed >= 1000.0`), set `queued_lus = []`. Otherwise, take `matching_queued_tpos[:20]` and map to `QueuedLU`.
         - Build fast ID-to-order_number lookup maps:
           `pio_map = {p.id: p.pio_number for p in uow.orders.get_picking_orders(state_id)}`
           `rpo_map = {r.id: r.rpo_number for r in uow.orders.get_repacking_orders(state_id)}`
         - In the `InTransitLU` construction loop, populate `related_order_number = pio_map.get(tpo.related_pio_id) or rpo_map.get(tpo.related_rpo_id)` instead of hardcoded `None`.
       - Add `QueuedLU` to `__all__` in `recorder.py`.
    2. In `warehouse_sim/backend/schemas.py`:
       - Import `QueuedLU` from `warehouse_sim.src.simulation.recorder` and re-export in `__all__`.

    AVOID: Uncapped queued lists that exceed WebSocket frame budgets. Always cap `queued_lus` to at most 20 items in normal mode and empty in high-speed mode, while keeping `queued_count` exact.
    USE: Single-pass filtering over `get_transport_orders` to avoid N+1 queries during 30 Hz snapshot reconstruction.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_backend_schemas.py
  </verify>
  <done>
    `test_backend_schemas.py` passes; `CorridorTelemetry` includes `lane_count`, `queued_count`, and `queued_lus`; `QueuedLU` is re-exported from `backend/schemas.py`.
  </done>
</task>

<task type="auto">
  <name>Add unit and integration tests for CorridorTelemetry lane counts, queue depths, and payload size</name>
  <files>
    warehouse_sim/tests/test_recorder.py
    warehouse_sim/tests/test_backend_schemas.py
  </files>
  <action>
    1. In `warehouse_sim/tests/test_backend_schemas.py`:
       - Add test verifying `CorridorTelemetry` instantiation with defaults (`lane_count=None`, `queued_count=0`, `queued_lus=[]`) preserves backward compatibility.
       - Add test verifying serialization and schema validation of `CorridorTelemetry` with explicit `lane_count`, `queued_count`, and `queued_lus`.
       - Add test verifying `QueuedLU` validation and JSON schema generation.
    2. In `warehouse_sim/tests/test_recorder.py`:
       - Add test asserting that `reconstruct_snapshot_at` populates `lane_count` for Corridor B (`n = total_repacking_stations`) and Corridor C (`m = corridor_c_paths`), while leaving Corridors A and D with `lane_count=None`.
       - Add test with queued transport orders verifying `CorridorTelemetry.queued_count` matches `get_corridor_queued_count` exactly, and `queued_lus` contains expected items in deterministic FIFO order.
       - Add test verifying `InTransitLU.related_order_number` is populated with `PIO-*` or `RPO-*` when transport orders carry `related_pio_id` or `related_rpo_id`.
       - Add test verifying that in high-speed aggregation mode (`speed >= 1000.0`), `queued_lus` is empty and total `WarehouseSnapshotPayload` JSON payload size remains strictly `< 64 KB` (asserting `len(snapshot.model_dump_json().encode('utf-8')) < 65536`).
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_backend_schemas.py warehouse_sim/tests/test_recorder.py warehouse_sim/tests/test_corridor_lanes.py
  </verify>
  <done>
    All tests in `test_backend_schemas.py`, `test_recorder.py`, and `test_corridor_lanes.py` pass cleanly; lane telemetry, queue depth accuracy, and WebSocket frame size limits are empirically validated.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `CorridorTelemetry` exposes `lane_count`, `queued_count`, and `queued_lus`.
- [ ] `reconstruct_snapshot_at` sets `lane_count` for Corridor B and C and `None` for A and D.
- [ ] `InTransitLU` resolves `related_order_number` from linked PIO/RPO orders.
- [ ] Serialized snapshot payloads stay `< 64 KB` under high speed.
- [ ] Targeted tests in `test_backend_schemas.py`, `test_recorder.py`, and `test_corridor_lanes.py` pass.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in recorder or lane tests
