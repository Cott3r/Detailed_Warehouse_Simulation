# Plan 2.01: Corridor Lane Telemetry & Snapshot Schemas Summary

## Objective
Extend `CorridorTelemetry` in `recorder.py` and `backend/schemas.py` with `lane_count`, `queued_count`, and a capped list of `queued_lus`, and update `MovementRecorder.reconstruct_snapshot_at` to populate these fields alongside `InTransitLU.related_order_number` while preserving the `< 64 KB` 20–30 Hz WebSocket payload cap.

## Tasks Completed

| Task | Name | Commit | Status |
|------|------|--------|--------|
| 1 | Extend CorridorTelemetry and QueuedLU schemas and populate lane counts and queues in MovementRecorder | `6cbb4ea` | Complete |
| 2 | Add unit and integration tests for CorridorTelemetry lane counts, queue depths, and payload size | `091e313` | Complete |

## Key Changes
1. **Pydantic Schemas (`recorder.py`, `backend/schemas.py`)**:
   - Defined `QueuedLU(BaseModel)` with attributes: `tpo_id`, `tpo_number`, `related_order_number`, `loading_aid_type`, `item_number`, `quantity_cases`, `source_zone`, `target_zone`, `priority`, and `release_time`.
   - Extended `CorridorTelemetry(BaseModel)` with:
     - `lane_count: Optional[int] = Field(default=None, ge=1)`
     - `queued_count: int = Field(default=0, ge=0)`
     - `queued_lus: List[QueuedLU] = Field(default_factory=list)`
   - Maintained full backwards compatibility with default values.
   - Re-exported `QueuedLU` in `warehouse_sim/backend/schemas.py` and module `__all__`.

2. **Snapshot Reconstruction (`recorder.py`)**:
   - Derived corridor lane counts from profile config:
     - Corridor B: `lane_count = corridor_b_paths` (`repacking_robot.count + repacking_worker.count`)
     - Corridor C: `lane_count = corridor_c_paths` (configured or defaulting to `picking_robot.count`)
     - Corridors A and D: `lane_count = None` (unconstrained)
   - Optimized TPO resolution in a single pass over `uow.orders.get_transport_orders(state_id)` to prevent N+1 queries.
   - Built fast in-memory ID-to-order-number lookup maps (`pio_map`, `rpo_map`, `tpo_map`) and populated `InTransitLU.related_order_number` with linked PIO/RPO codes.
   - Filtered queued TPOs in live mode (`WAITING_FOR_TRANSPORT`) and replay mode (`rel_time <= T < start_time`), sorting deterministically by `(release_time, priority, tpo_number)`.
   - Capped `queued_lus` to at most 20 items in normal mode and suppressed to empty `[]` when `high_speed_aggregation` is active (`speed >= 1000.0`).
   - Extended `map_zones_to_corridor` to resolve canonical zone names (`ZONE_1_HIGH_BAY` through `ZONE_5_SHIPPING_BUFFER`) as well as station-level code prefixes (`RS-`, `PS-`).

3. **Validation & Test Coverage (`test_backend_schemas.py`, `test_recorder.py`)**:
   - Added schema tests for backward compatibility, serialization, and validation constraints on `lane_count`, `queued_count`, and `QueuedLU`.
   - Added integration tests for corridor lane counts, FIFO deterministic ordering, linked PIO/RPO order numbers on in-transit LUs, and high-speed aggregation payload verification.
   - Confirmed serialized `WarehouseSnapshotPayload` remains strictly `< 64 KB` under high volume and high speed.

## Must-Haves Verification

| Must-Have | Verified | Proof |
|-----------|----------|-------|
| CorridorTelemetry schema exposes `lane_count`, `queued_count`, and `queued_lus` with exact counts | YES | `test_corridor_telemetry_explicit_lanes_and_queues` PASS |
| CorridorTelemetry `lane_count` reflects profile paths (n for B, m for C, None for A and D) | YES | `test_reconstruct_snapshot_corridor_lane_counts` PASS |
| InTransitLU populates `lane_index` and `related_order_number` during reconstruction | YES | `test_reconstruct_snapshot_intransit_related_order_numbers` PASS |
| Live WebSocket snapshots preserve < 64 KB payload target with high-speed aggregation | YES | `test_reconstruct_snapshot_high_speed_budget_and_empty_queued_lus` PASS (strictly < 64 KB) |

## Empirical Verification Output
```bash
warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_backend_schemas.py warehouse_sim/tests/test_recorder.py warehouse_sim/tests/test_corridor_lanes.py
============================== 57 passed in 7.07s ==============================
```

## Deviations
- `map_zones_to_corridor` in `recorder.py` was extended to accept canonical zone identifiers (`ZONE_1_HIGH_BAY`, `ZONE_2_REPACKING`, `ZONE_3_SCP_RESERVE`, `ZONE_4_PICKING`, `ZONE_5_SHIPPING_BUFFER`) alongside station prefixes (`RS-`, `PS-`).
