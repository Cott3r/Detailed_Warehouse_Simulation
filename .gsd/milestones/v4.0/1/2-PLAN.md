---
phase: 1
plan: 2
wave: 2
depends_on:
  - "1"
files_modified:
  - simplified_warehouse_sim/src/simplified_warehouse_sim/preprocessing.py
  - simplified_warehouse_sim/tests/test_preprocessing.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "precompute_item_demand_and_net_stock computes exact Section 2.5 cumulative demand CO_{i,t} and pre-replenishment net stock NS_{i,t}^{pre} = I_{i,0} - CO_{i,t} for all t in 1..T_max"
    - "enrich_inbound_payload constructs a valid InboundPayload from raw Section 5.1 JSON (including the exact SKU_A/SKU_B example) without mutating the input dictionary"
    - "enrich_outbound_payload constructs a valid OutboundPayload from raw Section 5.2 JSON (including the exact SKU_A/SKU_B example) without mutating the input dictionary"
    - "Pre-populated inconsistent derived fields in raw inputs are NOT silently overwritten and still fail schema validation"
  artifacts:
    - "simplified_warehouse_sim/src/simplified_warehouse_sim/preprocessing.py exists"
    - "simplified_warehouse_sim/tests/test_preprocessing.py exists and passes"
  key_links:
    - "preprocessing.py imports InboundPayload and OutboundPayload from simplified_warehouse_sim.schemas"
    - "enrich_inbound_payload calls precompute_item_demand_and_net_stock for each SKU"
    - "enrich_outbound_payload computes total_pallets_retrieved, cumulative_cases_cr, cumulative_workload_cw, and net_stock_ns"
---

# Plan 1.2: Section 2.5 Pre-Computation & Inbound/Outbound Payload Builders

## Objective
Implement Section 2.5 pre-computation ($CO_{i,t}$, $NS_{i,t}^{pre}$) and builder/preprocessor functions (`enrich_inbound_payload`, `enrich_outbound_payload`) that transform raw Section 5.1/5.2 payloads into fully validated `InboundPayload` and `OutboundPayload` instances per ADR-V4-04.

Purpose: Allow raw JSON/YAML scenario inputs (like Section 5.1 and 5.2 fixtures) and external solver outputs to be enriched deterministically with all derived fields while preserving strict validation against inconsistent pre-populated values.
Output: `simplified_warehouse_sim/src/simplified_warehouse_sim/preprocessing.py` and `simplified_warehouse_sim/tests/test_preprocessing.py`.

## Context
Load these files for context:
- .gsd/SPEC.md
- .gsd/DECISIONS.md
- warehouse_solver_interface_requirements.md
- simplified_warehouse_sim/src/simplified_warehouse_sim/schemas.py

## Tasks

<task type="auto">
  <name>Implement Section 2.5 pre-computation and Inbound/Outbound enricher builders</name>
  <files>
    simplified_warehouse_sim/src/simplified_warehouse_sim/preprocessing.py
  </files>
  <action>
    Implement `preprocessing.py` containing Section 2.5 mathematical pre-computation and non-mutating payload enrichment builders.

    Steps:
    1. Implement `precompute_item_demand_and_net_stock(initial_inventory_i0: int, pio_demand_o: Mapping[str, int], t_max: int) -> tuple[dict[str, int], dict[str, int]]`:
       - Guard against invalid inputs (`t_max <= 0`, `bool` passed as int, `initial_inventory_i0 < 0`, missing/extra bucket keys outside `"1".."t_max"`, negative demand values) by raising `ValueError`.
       - Iterate `t = 1..t_max`, maintain running integer sum `co_running += pio_demand_o[str(t)]`, and set:
         - `co[str(t)] = co_running`
         - `ns_pre[str(t)] = initial_inventory_i0 - co_running`
       - Return `(co, ns_pre)`.
    2. Implement `enrich_inbound_payload(raw_payload: Mapping[str, Any] | InboundPayload) -> InboundPayload`:
       - If `isinstance(raw_payload, InboundPayload)`, return `raw_payload.model_copy(deep=True)`.
       - Create `copy.deepcopy(dict(raw_payload))` so caller dictionaries are never mutated.
       - Extract `t_max` from `horizon.t_max` (only enrich items if `horizon` and `items` are valid mappings and `t_max` is a positive non-bool int; otherwise let `InboundPayload.model_validate` raise `ValidationError`).
       - For each `sku, item` mapping in `enriched["items"]`:
         - If `"layers_per_pallet_lpp"` is missing: if `cases_per_pallet_cpp` and `cases_per_layer_cpl` are positive non-bool ints, populate `cpp // cpl` when `cpp % cpl == 0` else `max(1, cpp // cpl)` (so non-divisible cases flow through to Section 4 `ERR_LAYER_DIVISIBILITY` in Plan 1.3 rather than crashing early).
         - If `"cumulative_demand_co"` or `"pre_replenishment_net_stock_ns_pre"` is missing and `pio_demand_o` has exact `"1".."t_max"` non-bool int keys/values and `initial_inventory_i0` is a valid non-negative non-bool int, compute `(co, ns_pre)` via `precompute_item_demand_and_net_stock(...)`:
           - Populate `"cumulative_demand_co"` ONLY if `"cumulative_demand_co" not in item`.
           - Populate `"pre_replenishment_net_stock_ns_pre"` ONLY if `"pre_replenishment_net_stock_ns_pre" not in item` (computing `i0 - item["cumulative_demand_co"][k]` if `"cumulative_demand_co"` was already provided with matching keys).
       - Validate and return `InboundPayload.model_validate(enriched)`.
    3. Implement `enrich_outbound_payload(raw_payload: Mapping[str, Any] | OutboundPayload) -> OutboundPayload`:
       - If `isinstance(raw_payload, OutboundPayload)`, return `raw_payload.model_copy(deep=True)`.
       - Create `copy.deepcopy(dict(raw_payload))` so caller dictionaries are never mutated.
       - Determine contiguous 1-indexed keys `["1", ..., str(T_max)]` from `station_schedule["active_stations_z"]` when present and non-empty.
       - For each `sku, sched` mapping in `enriched["item_schedules"]`:
         - If `"total_pallets_retrieved"` is missing and `full_pallets_p_full` / `partial_pallets_p_part` contain all expected keys, populate `p_full[k] + p_part[k]`.
         - If `"cumulative_cases_cr"` is missing and `replenished_cases_r` contains all expected keys, populate running integer sum across `"1".."T_max"`.
         - If `"cumulative_workload_cw"` is missing and `effective_workload_w` contains all expected keys, populate `round(running_sum, 12)` across `"1".."T_max"`.
         - If `"net_stock_ns"` is missing and `on_hand_inventory_i` / `backlog_delta` contain all expected keys, populate `round(i_val - delta_val, 12)` across `"1".."T_max"`.
       - Validate and return `OutboundPayload.model_validate(enriched)`.

    AVOID: Overwriting derived fields that were already explicitly passed in `raw_payload`, because ADR-V4-04 requires catching mismatched derived fields during validation rather than masking them.
    AVOID: Mutating the caller's input dictionary in-place.
    USE: `copy.deepcopy` and `InboundPayload.model_validate` / `OutboundPayload.model_validate` at the boundary so every enriched payload passes full schema verification.
  </action>
  <verify>
    ./simplified_warehouse_sim/.venv/bin/python -c "from simplified_warehouse_sim.preprocessing import precompute_item_demand_and_net_stock, enrich_inbound_payload, enrich_outbound_payload; print(precompute_item_demand_and_net_stock(16, {'1': 8, '2': 24, '3': 16, '4': 24}, 4))"
  </verify>
  <done>
    `preprocessing.py` implements `precompute_item_demand_and_net_stock`, `enrich_inbound_payload`, and `enrich_outbound_payload`, and produces exact values `CO={'1':8,'2':32,'3':48,'4':72}` and `NS_pre={'1':8,'2':-16,'3':-32,'4':-56}` for `SKU_A`.
  </done>
</task>

<task type="auto">
  <name>Write tests for Section 2.5 pre-computation and Section 5.1/5.2 fixture enrichment</name>
  <files>
    simplified_warehouse_sim/tests/test_preprocessing.py
  </files>
  <action>
    Write targeted `pytest` tests in `simplified_warehouse_sim/tests/test_preprocessing.py` verifying Section 2.5 equations and raw Section 5.1/5.2 enrichment behavior.

    Steps:
    1. Define the exact raw Section 5.1 (`SKU_A`, `SKU_B`) and raw Section 5.2 (`SKU_A`, `SKU_B`) JSON payloads from `warehouse_solver_interface_requirements.md` (lines 140–225, WITHOUT any derived fields).
    2. Test `precompute_item_demand_and_net_stock`:
       - Verify exact `SKU_A` values (`CO = {1: 8, 2: 32, 3: 48, 4: 72}`, `NS_pre = {1: 8, 2: -16, 3: -32, 4: -56}`).
       - Verify exact `SKU_B` values (`CO = {1: 12, 2: 30, 3: 54, 4: 72}`, `NS_pre = {1: 0, 2: -18, 3: -42, 4: -60}`).
       - Verify zero demand across all buckets and non-1-indexed or missing key rejection (`ValueError`).
    3. Test `enrich_inbound_payload`:
       - Enrich the raw Section 5.1 payload and verify `SKU_A.layers_per_pallet_lpp == 5`, `SKU_B.layers_per_pallet_lpp == 6`, plus exact `CO` and `NS_pre` dictionaries.
       - Verify the caller's raw Section 5.1 dictionary is NOT mutated (`"layers_per_pallet_lpp" not in raw_5_1["items"]["SKU_A"]`).
       - Verify that pre-populated inconsistent `layers_per_pallet_lpp` or `cumulative_demand_co` still triggers `ValidationError` instead of being overwritten.
       - Verify idempotency when calling `enrich_inbound_payload` on an already-validated `InboundPayload`.
    4. Test `enrich_outbound_payload`:
       - Enrich the raw Section 5.2 payload and verify exact `SKU_A` and `SKU_B` derived fields:
         - `total_pallets_retrieved == {"1": 1, "2": 1, "3": 1, "4": 1}`
         - `SKU_A.cumulative_cases_cr == {"1": 8, "2": 32, "3": 48, "4": 72}` and `SKU_B.cumulative_cases_cr == {"1": 6, "2": 18, "3": 42, "4": 60}`
         - `SKU_A.cumulative_workload_cw == {"1": 1.0, "2": 4.0, "3": 6.0, "4": 9.0}` and `SKU_B.cumulative_workload_cw == {"1": 1.0, "2": 3.0, "3": 7.0, "4": 10.0}`
         - `SKU_A.net_stock_ns == {"1": 16.0, "2": 16.0, "3": 16.0, "4": 16.0}` and `SKU_B.net_stock_ns == {"1": 6.0, "2": 0.0, "3": 0.0, "4": 0.0}`
       - Verify cross-check against Inbound Section 2.5 `NS_pre + CR == NS` for both `SKU_A` and `SKU_B` across all 4 buckets!
       - Verify caller's raw Section 5.2 dictionary is NOT mutated, and pre-populated inconsistent `cumulative_cases_cr` triggers `ValidationError`.

    AVOID: Modifying the raw Section 5.1/5.2 example numbers in the fixture, so tests prove exact compatibility with `warehouse_solver_interface_requirements.md`.
    USE: `copy.deepcopy` assertions to confirm zero mutation of caller input dicts.
  </action>
  <verify>
    ./simplified_warehouse_sim/.venv/bin/pytest simplified_warehouse_sim/tests/test_preprocessing.py -v
  </verify>
  <done>
    All tests in `simplified_warehouse_sim/tests/test_preprocessing.py` pass with 0 failures and verify exact mathematical parity with `warehouse_solver_interface_requirements.md` Sections 2.5, 5.1, and 5.2.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `precompute_item_demand_and_net_stock` matches Section 2.5 formulas $CO_{i,t}$ and $NS_{i,t}^{pre}$
- [ ] `enrich_inbound_payload` and `enrich_outbound_payload` convert raw Section 5.1/5.2 `SKU_A`/`SKU_B` JSON payloads into valid `InboundPayload`/`OutboundPayload` instances without mutating inputs
- [ ] Pre-populated wrong derived fields still raise `ValidationError`
- [ ] `simplified_warehouse_sim/tests/test_preprocessing.py` passes via `./simplified_warehouse_sim/.venv/bin/pytest`

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in `test_schemas.py`
