---
phase: 3
plan: 1
status: complete
tasks_completed: 3/3
commits:
  - 83aab9a
  - 788bce5
  - 908650a
files_modified:
  - warehouse_sim/src/services/sim_service.py
  - warehouse_sim/tests/test_repacking_export_service.py
deviations: 0
---

# Summary — Plan 3.1: Section 5.1 Discrete Time-Bucket YAML Export Builder in `SimulationManager`

## What Was Built
1. **LIVE & REPLAY Domain Extraction Helpers on `SimulationManager` (`warehouse_sim/src/services/sim_service.py`):**
   - Implemented `_collect_repacking_export_inventory_in_uow()` to resolve per-item High Bay pallet counts (`max_pallets_per_bucket_k`), High Bay robot-compatible pallet counts, and SCP Picking Reserve case counts (`initial_inventory_i0`) using bulk SQL `GROUP BY` queries in `LIVE` mode and deduplicated active `MovementLog` column tuples in `REPLAY` mode (`sim_time < state.sim_time`).
   - Implemented `_compute_item_layer_proc_time_minutes()` combining expected station processing time per layer ($T_{\text{station}, i} = r_i T_{\text{robot}} + (1 - r_i) T_{\text{worker}}$) and amortized pallet-cycle travel time per layer ($T_{\text{travel}, i} = (\text{high\_bay\_to\_repacking\_s} + \text{repacking\_to\_picking\_reserve\_s}) / LPP_i$), converted to minutes (`layer_proc_time_l`).
   - Implemented `_collect_bucketed_pio_demand_in_uow()` to bucket unfulfilled PickingOrder case demand across contiguous 1-indexed string keys `"1" .. str(t_max)` (`pio_demand_o`) with full replay causality (`PIO_BATCH_GENERATED` event timestamps and Corridor C `TransportOrder` departure times).

2. **Section 5.1 Inbound Builder, Section 4 Pre-Flight Validation & Fast YAML Serializer (`warehouse_sim/src/services/sim_service.py`):**
   - Implemented `SimulationManager.build_repacking_optimization_inbound()` returning the canonical Section 5.1 root dictionary (`run_metadata`, `horizon`, `warehouse_config`, `policy`, `items`) with zero extra keys (`extra="forbid"` compliant).
   - Enforced all 5 Section 4 pre-flight validation checks (Layer Divisibility, Capacity Consistency, Weight Normalization, Convex Piecewise Penalty, and Strict Deadline Feasibility when `strict_deadline_mode=True`).
   - Implemented `SimulationManager.export_repacking_optimization_yaml()` using `yaml_safe_dump_fast(..., sort_keys=False)` (`libyaml` C dumper).

3. **Service & `simplified_warehouse_sim` Round-Trip Test Suite (`warehouse_sim/tests/test_repacking_export_service.py`):**
   - Verified LIVE export round-trip with `simplified_warehouse_sim` (`enrich_and_validate_inbound` and `load_scenario_yaml`).
   - Verified exact combined travel + station repacking time math and PIO bucketing across buckets `"1".."4"` and out-of-horizon orders.
   - Verified historical REPLAY export causality against LIVE state snapshots.
   - Verified Section 4 pre-flight validation errors (`ValueError`).
   - Verified 10,000-SKU procedural catalog export and `simplified_warehouse_sim` validation performance (`< 10s`).

## Verification
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_scalability_telemetry.py -v` -> `5 passed in 16.51s`
- `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_repacking_export_service.py -v` -> `5 passed in 13.74s`

## Deviations
- None.
