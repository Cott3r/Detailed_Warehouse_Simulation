# Phase 5 Research: Staggered Batch Picking Order Scheduling & Concurrency Control

**Date:** 2026-11-23
**Mode:** Research (Level 2)
**Aligned With:** `.gsd/DECISIONS.md` (Phase 5 Decisions) & `.gsd/ROADMAP.md`

---

## 1. PIO Generation & Scheduling Internals (`pio_generator.py`)

### 1.1 Existing Duration & Timestamp Computation

All generated `PickingOrder` entities are built by `_build_picking_order_from_pallet` (`warehouse_sim/src/generators/pio_generator.py:295-347`):

- `total_cases = sum(l.cases_required for l in order_lines)` (`pio_generator.py:323`)
- `planned_start = round(context.current_sim_time + planned_start_lead_time_s, 6)` (`pio_generator.py:324`)
- `est_duration = round(total_cases * context.fastest_picking_case_time_s + context.picking_reserve_to_station_transit_s, 6)` (`pio_generator.py:325-329`)
  - Context values originate in `PickingOrderGenerator.build_context` (`pio_generator.py:704-717`):
    - `fastest_picking_case_time_s = config.stations.picking_robot.time_per_case_s` (`pio_generator.py:704`)
    - `picking_reserve_to_station_transit_s = config.transport.picking_reserve_to_picking_s` (`pio_generator.py:705`)
- `planned_finish = round(planned_start + est_duration, 6)` (`pio_generator.py:330`)
- `latest_finish = round(planned_finish + staging_slack_time_s, 6)` (`pio_generator.py:331`)

Note on model field naming: `ROADMAP.md:17` refers colloquially to `planned_end_time`, whereas the actual `PickingOrder` SQLModel (`warehouse_sim/src/models.py:371-373`) and `pio_generator.py:341-344` use `planned_start_time`, `estimated_duration`, `planned_finish_time`, and `latest_finish_time`.

### 1.2 Strategy Behavior & `cubature_overflow_mode="split"`

1. **`StatisticalMultiSKUStrategy.generate_orders`** (`pio_generator.py:376-464`):
   - Canonicalizes `sorted_items` by `item_number` (`385`) and `sorted_pkvs_by_item_id` by `version_code` (`389-392`).
   - Loops `effective_batch_size` times (`415`):
     - Consumes `self.rng` in `sample_distribution` for `sku_count` (`417-423`), `_select_skus` (`426`), and `cases_required` per SKU (`433-438`).
     - Sorts candidates by `_pack_pattern_key` (`442`).
     - Partitions into one or more cubature-feasible pallets via `_partition_candidates_into_pallets` (`445-450`).
     - When `overflow_mode == "split"` (`pio_generator.py:256-288`, default `"split"`), a single sampled order whose cases exceed `max_vol` or `max_wt` splits across multiple entries in `pallets`, and each pallet becomes its own `(PickingOrder, list[PickingOrderLine])` via `_build_picking_order_from_pallet(..., planned_start_lead_time_s=self.config.planned_start_lead_time_s, staging_slack_time_s=self.config.staging_slack_time_s)` (`453-462`).
2. **`ABCVelocityWeightedStrategy`** (`pio_generator.py:468-547`):
   - Inherits `generate_orders` directly from `StatisticalMultiSKUStrategy` and only overrides `_select_skus` (`534-546`) and `_compute_item_probabilities` (`475-532`). No separate scheduling logic exists.
3. **`ExactOrderStrategy`** (`pio_generator.py:550-644`):
   - Does not consume or advance `self.rng`.
   - `generate_from_specs` (`557-632`) iterates `spec in specs`, aggregates duplicate SKU lines (`581-585`), validates cubature (`595-599`), sorts by `_pack_pattern_key` (`602`), and partitions into `pallets` via `_partition_candidates_into_pallets` (`603-608`, also honoring `cubature_overflow_mode="split"` / `"cap"`).
   - Resolves per-order timing overrides (`610-619`):
     - `lead_time_s = spec.planned_start_lead_time_s if spec.planned_start_lead_time_s is not None else context.config.planned_start_lead_time_s`
     - `slack_time_s = spec.staging_slack_time_s if spec.staging_slack_time_s is not None else context.config.staging_slack_time_s`
   - Calls `_build_picking_order_from_pallet` for every pallet in `pallets` (`621-630`).

### 1.3 Persistence & Hook Point for Duration-Packed Concurrency Lane Scheduling

- `PickingOrderGenerator.generate_and_persist` (`pio_generator.py:775-798`) restores `state.rng_state_json` (`787-788`), builds `context` (`790`), calls `self.strategy.generate_orders(context, batch_size=batch_size)` (`791`), and passes `generated` to `_persist_generated_orders` (`793-798`).
- `PickingOrderGenerator.generate_exact_orders` (`pio_generator.py:800-824`) builds `context` (`815`), instantiates `ExactOrderStrategy(config.pio_generator, self.rng)` (`816`), calls `exact_strategy.generate_from_specs(context, exact_orders)` (`817`), and passes `generated` to `_persist_generated_orders(..., advance_rng=False, event_extra={"mode": "exact"})` (`818-824`).
- `PickingOrderGenerator.generate_wave` (`pio_generator.py:826-898`) dispatches automatic waves (calling `generate_and_persist` in `statistical` mode at `841` and `888-894`, and `exact_strategy.generate_from_specs` directly in `exact_repeat` / `exact_queue` at `849` and `865`).

**Recommended Hook Point & Mechanics:**
- Add optional `max_concurrent_orders: Optional[int] = None` and `stagger_gap_s: float = 0.0` (or `Optional[float] = None` normalized to `0.0`) parameters to `generate_and_persist` and `generate_exact_orders` (defaulting to `None` so `generate_wave` and all existing callers are untouched).
- Apply a dedicated post-generation scheduling helper (e.g., `_apply_concurrency_lane_schedule(...)`) **after** `generate_orders` / `generate_from_specs` returns `generated` and **before** `_persist_generated_orders`:
  1. **PCG64 Determinism:** All PRNG sampling in `StatisticalMultiSKUStrategy` / `ABCVelocityWeightedStrategy` completes before lane assignment, so `self.rng` consumption and `state.rng_state_json` are 100% invariant with or without concurrency scheduling. `ExactOrderStrategy` continues with `advance_rng=False`.
  2. **`cubature_overflow_mode="split"`:** Because `generated` is already expanded into one `(PickingOrder, lines)` tuple per resulting pallet, each pallet deterministically occupies its own lane slot in emission order.
  3. **`ExactOrderSpec.planned_start_lead_time_s` Overrides:** Once `generate_from_specs` returns `list[tuple[PickingOrder, list[PickingOrderLine]]]`, an order whose `spec.planned_start_lead_time_s` happened to equal `context.config.planned_start_lead_time_s` cannot be distinguished from an order where `spec.planned_start_lead_time_s is None` unless tracked explicitly. Preserving per-order explicit override flags can be done cleanly by either:
     - Having an internal helper on `ExactOrderStrategy` (or returning metadata / tracking per-pallet `has_explicit_lead_time: bool` alongside `pallets` when `generate_exact_orders` builds them, or matching per-spec pallet counts if split).
     - Orders with `spec.planned_start_lead_time_s is not None` keep their explicit `planned_start_time`, `planned_finish_time`, and `latest_finish_time` untouched and do **not** consume or shift a concurrency lane (per `.gsd/DECISIONS.md`: *"if an individual `ExactOrderSpec` specifies an explicit per-order `planned_start_lead_time_s`, preserve that explicit override; orders without an explicit per-order lead time participate in the concurrency-lane stagger schedule"*).
     - Orders participating in the concurrency lane schedule preserve their individual `slack_time_s` (derived from `round(order.latest_finish_time - order.planned_finish_time, 6)` or `spec.staging_slack_time_s or context.config.staging_slack_time_s`) when recomputing `latest_finish_time = round(planned_finish_time + slack_time_s, 6)`.
  4. **Lane Assignment Rule** (from `.gsd/DECISIONS.md`):
     - `C = max_concurrent_orders` lanes initialized to `(avail_t = base_start, has_assigned = False)` where `base_start = round(context.current_sim_time + context.config.planned_start_lead_time_s, 6)` (`has_assigned` distinguishes the first order on a lane from subsequent orders when `stagger_gap_s > 0`, since the first order in a lane starts at `base_start` and subsequent orders in that lane start at `round(avail_t + stagger_gap_s, 6)`).
     - Pick the earliest-available lane `(avail_t, lane_idx)` breaking ties by lowest `lane_idx`.
     - Update `planned_start_time`, `planned_finish_time = round(planned_start_time + order.estimated_duration, 6)`, `latest_finish_time = round(planned_finish_time + slack_s, 6)`, and set the lane's availability to `planned_finish_time`.
  5. **Downstream `SCPScheduler` Compatibility:** `SCPScheduler` (`warehouse_sim/src/simulation/scheduler.py:231-232, 418, 530`) already sorts `candidate_pios` by `(p.planned_start_time, p.latest_finish_time, p.pio_number)`, backward-schedules RPOs using `rpo_latest_finish = pio.planned_start_time - config.transport.repacking_to_picking_reserve_s`, and gates picking station assignment on `sim_time >= pio.planned_start_time`.

---

## 2. Backend API & Service Call Chain

### 2.1 End-to-End Call Chain

1. **FastAPI Route** — `warehouse_sim/backend/routes.py:268-323` (`POST /api/simulation/{profile_id}/orders/generate`, `generate_orders`):
   - Accepts `payload: GenerateOrdersRequest`.
   - Converts `payload.exact_orders` via `[spec.to_core_spec() for spec in payload.exact_orders]` (`285-289`).
   - Awaits `runner.trigger_pio_batch(...)` (`292-304`) and returns `GenerateOrdersResponse(generated_count=len(pio_numbers), pio_numbers=pio_numbers, snapshot=snapshot)` (`305-309`).
2. **Async Runner** — `warehouse_sim/backend/runtime.py:543-578` (`ProfileRunner.trigger_pio_batch`):
   - Acquires `async with self.lock:` (`560`).
   - Runs `self.manager.trigger_pio_batch(...)` via `asyncio.to_thread(...)` (`561-574`).
   - Extracts `pio_numbers = [o.pio_number for o in orders]`, fetches fresh snapshot via `self.manager.get_snapshot`, broadcasts via `await self.broadcast_snapshot(snapshot)`, and returns `(pio_numbers, snapshot)` (`575-578`).
3. **Service Facade** — `warehouse_sim/src/services/sim_service.py:1332-1483` (`SimulationManager.trigger_pio_batch`):
   - Acquires `with self._lock:`, syncs config from engine (`1349-1354`).
   - Validates `mode` (`None | "statistical" | "exact"`) and `exact_orders` (`1356-1371`).
   - Builds `effective_pio_cfg` and `effective_cfg` with per-call runtime overrides (`1373-1434`).
   - Opens `with self.db.unit_of_work() as uow:`, updates `st.sim_time = self._engine.clock.sim_time` (`1441-1442`), instantiates `PickingOrderGenerator(effective_pio_cfg, self._engine.rng)` (`1444`).
   - Dispatches to `generator.generate_exact_orders(...)` (`1446-1448`) or `generator.generate_and_persist(...)` (`1450-1452`).
   - Re-syncs `self._engine.rng` and `self._engine.generator`, recalculates `st.hours_of_supply`, records telemetry sample, updates `_cached_metrics` and `_cached_snapshot`, and returns `orders` (`1454-1483`).

### 2.2 Schema, Parameter & Event Updates (Backward-Compatible)

- **`GenerateOrdersRequest`** (`warehouse_sim/backend/schemas.py:301-327`):
  - Add:
    - `max_concurrent_orders: Optional[int] = Field(default=None, ge=1)`
    - `stagger_gap_s: Optional[float] = Field(default=None, ge=0.0)`
  - When `max_concurrent_orders` is `None`, lane scheduling is disabled (100% backward-compatible with empty `{}` and all existing payloads).
  - Check validation edge case: if `stagger_gap_s` is sent without `max_concurrent_orders`, decide explicitly whether to ignore it or require `max_concurrent_orders` via `model_validator` (note: allowing `stagger_gap_s=0.0` or `None` when `max_concurrent_orders` is `None` avoids breaking callers that serialize default `0` gap).
- **Forwarding Parameters**:
  - `routes.py:292-304` -> `runtime.py:543-574` -> `sim_service.py:1332-1452` -> `pio_generator.py:775-824`: pass `max_concurrent_orders` and `stagger_gap_s` (treating `stagger_gap_s=None` as `0.0` in the generator, and validating `max_concurrent_orders >= 1` / `stagger_gap_s >= 0.0` in `trigger_pio_batch` / `pio_generator` for direct Python callers).
- **`GenerateOrdersResponse`** (`schemas.py:330-335`):
  - Currently `{ generated_count: int, pio_numbers: list[str], snapshot: WarehouseSnapshotPayload }`.
  - No breaking changes needed; all existing fields remain intact. Any optional response metadata (if added) must default to `None` so existing `GenerateOrdersResponse(...)` constructors in tests (`test_backend_schemas.py:200`) continue passing unchanged.
- **`PIO_BATCH_GENERATED` Event Payload** (`pio_generator.py:754-770`):
  - Currently `{"orders_generated": len(persisted_orders), "order_numbers": [o.pio_number for o in persisted_orders]}` (plus `"mode": "exact"` from `generate_exact_orders` at `823`).
  - Downstream consumer `sim_service.py:2085-2127` only reads `payload.get("order_numbers", [])`.
  - Adding optional `"max_concurrent_orders"` / `"stagger_gap_s"` keys via `event_extra` only when `max_concurrent_orders is not None` preserves identical payloads for un-staggered runs.

---

## 3. Frontend (`OrderGeneratorModal.tsx`, `warehouse.ts`, `api.ts`, `useSimStore.ts`)

### 3.1 Current Rendering & Data Flow

- **Type Contracts (`warehouse_sim/frontend/src/types/warehouse.ts`)**:
  - `GenerateOrdersRequest` (`515-527`): currently has `count?`, `mode?`, `strategy_name?`, `avg_items_needed?`, `sku_count_distribution?`, `avg_cases_per_item?`, `cases_per_item_distribution?`, `simultaneous_items_picked?`, `planned_start_lead_time_s?`, `staging_slack_time_s?`, `exact_orders?`. Needs optional `max_concurrent_orders?: number` and `stagger_gap_s?: number`.
  - `PIOConfigResponse` (`462-490`): carries `sim_time`, `planned_start_lead_time_s`, `staging_slack_time_s`, `target_cubature`, `available_items`, `snapshot?: WarehouseSnapshotPayload | null`, etc.
  - `WarehouseSnapshotPayload` (`248-266`): carries `sim_time`, `picking_stations: StationCardState[]` (`262`).
- **API & Store (`api.ts:227-238`, `useSimStore.ts:35, 53, 704-724`)**:
  - `api.generateOrders(profileId, req)` posts to `/simulation/${profileId}/orders/generate`.
  - `useSimStore` holds both `snapshot` (`35`) and `ordersConfig` (`53`), and `generateOrders` (`704-724`) updates `snapshot`, increments `dataRevision`, and calls `fetchTimeline()`.
- **`OrderGeneratorModal.tsx` (`warehouse_sim/frontend/src/components/OrderGeneratorModal.tsx`)**:
  - Currently destructures `isOrderModalOpen`, `setOrderModalOpen`, `generateOrders`, `activeProfileId`, `ordersConfig`, `isLoadingOrdersConfig`, `isUpdatingOrdersConfig`, `orderModalTab`, `fetchOrdersConfig`, `updateOrdersConfig` (`70-81`) — note it does **not** yet read `snapshot` from `useSimStore()`.
  - Top-level tabs: `manual` (`tab-manual-batch`) and `auto` (`tab-automatic-waves`) (`431-460`).
  - Manual tab sub-mode toggle (`548-588`): `statistical` (`manual-mode-statistical`) and `exact` (`manual-mode-exact`).
  - **Manual Statistical** (`605-950`): renders `count`, `avgItemsNeeded`, `simultaneousItemsPicked`, `avgCasesPerItem`, plus collapsible `Advanced Strategy & Timing` (`strategyName`, `skuCountDistribution`, `casesPerItemDistribution`, `plannedStartLeadTimeS`, `stagingSlackTimeS`, and `Load Active Config Defaults`).
  - **Manual Exact** (`951-971`): renders `<ExactOrdersEditor ... availableItems={ordersConfig?.available_items ?? []} targetCubature={ordersConfig?.target_cubature ?? null} minOrders={1} testIdPrefix="manual-exact" />`.
  - **Submit handler** (`241-364`): builds `GenerateOrdersRequest` for `exact` (`258-261`) or `statistical` (`293-347`).

### 3.2 Available vs. Missing Data for Live Schedule Preview & Station Count Hint

1. **Physical Picking Station Count**:
   - In `warehouse_sim/src/config_schema.py:70-75`, `StationsConfig` defines **only** `picking_robot: PickingStationGroupConfig` (there is **no** `picking_worker` station type).
   - **Already available on frontend:** `snapshot?.picking_stations.length` (`warehouse.ts:262`) gives the exact physical picking station count whenever `snapshot` is populated in `useSimStore`.
   - **Gap if `snapshot` is null** (e.g., unit tests mocking `ordersConfig` without `snapshot`, or `get_orders_config` which returns `snapshot=None` at `routes.py:215`): `PIOConfigResponse` does not currently expose `picking_station_count`. Adding optional `picking_station_count?: number` (or reading `snapshot?.picking_stations?.length ?? ordersConfig?.picking_station_count ?? null`) covers both live app and isolated modal tests without breaking existing mocks.
2. **Duration Parameters (`fastest_picking_case_time_s`, `picking_reserve_to_station_transit_s`)**:
   - **Currently NOT exposed on the frontend!** Searches across `warehouse_sim/frontend/src/`, `warehouse_sim/backend/schemas.py`, and `warehouse_sim/src/services/sim_service.py` confirm these two values are only resolved inside `PickingOrderGenerator.build_context` (`pio_generator.py:704-705`) from `config.stations.picking_robot.time_per_case_s` and `config.transport.picking_reserve_to_picking_s`.
   - **Recommendation:** Add optional fields `fastest_picking_case_time_s?: number` and `picking_reserve_to_station_transit_s?: number` (plus optionally `picking_station_count?: number`) to `PIOConfigSnapshot` (`sim_service.py:223-232`), `PIOConfigResponse` (`schemas.py:166-196`), and TypeScript `PIOConfigResponse` (`warehouse.ts:462-490`), populated in `SimulationManager.get_pio_config()` (`sim_service.py:1074-1176`) from `self._config.stations.picking_robot.time_per_case_s`, `self._config.transport.picking_reserve_to_picking_s`, and `self._config.stations.picking_robot.count`. Keep them optional in TS/test mocks so existing `createMockOrdersConfig` tests remain valid and gracefully show e.g. estimated slot/wave count or omit duration span if timing metadata is absent.
3. **Preview Computation Inputs Already Available on Frontend**:
   - `base_start`: `(snapshot?.sim_time ?? ordersConfig?.sim_time ?? 0) + effectiveLeadTimeS` (where `effectiveLeadTimeS` is parsed `plannedStartLeadTimeS` if set in Statistical mode, else `ordersConfig?.planned_start_lead_time_s ?? 600`).
   - **Statistical mode**: `count` orders, expected cases per order `≈ avgItemsNeeded * avgCasesPerItem`, estimated duration per order `≈ expectedCases * fastest_picking_case_time_s + picking_reserve_to_station_transit_s`, scheduled across `max_concurrent_orders` lanes with `stagger_gap_s`.
   - **Exact mode**: `estimateExactOrderCubature(order, availableItems, targetCubature)` (`warehouse_sim/frontend/src/utils/orderBuilder.ts:119-193`) already computes `totalCases` and `estimatedPallets` per `ExactOrderSpec`; orders without `order.planned_start_lead_time_s != null` participate in the concurrency-lane preview, while orders with explicit `planned_start_lead_time_s` keep their explicit start/finish window.

---

## 4. Existing Test Coverage Inventory

### 4.1 Backend `pytest` Files

| File | Relevant Coverage | Key Line References |
|------|-------------------|---------------------|
| `warehouse_sim/tests/test_pio_generator.py` | Unit tests for `StatisticalMultiSKUStrategy`, `ABCVelocityWeightedStrategy`, `ExactOrderStrategy`, `_build_picking_order_from_pallet`, `cubature_overflow_mode="split"`/`"cap"`, schedule formulas, `generate_and_persist`, `generate_exact_orders`, PCG64 determinism | `631-844`, `846-945`, `999-1313` |
| `warehouse_sim/tests/test_sim_service_pio_config.py` | `SimulationManager.trigger_pio_batch` positional backward compat, statistical overrides, fallback from `exact` strategy, `mode="exact"`, cubature split, PRNG isolation, error paths | `374-590` |
| `warehouse_sim/tests/test_sim_service.py` | `SimulationManager.trigger_pio_batch` basic batch tests | `351`, `471` |
| `warehouse_sim/tests/test_sim_service_recorder.py` | `trigger_pio_batch` runtime overrides & hours-of-supply updates | `154-170`, `283`, `353` |
| `warehouse_sim/tests/test_backend_schemas.py` | `GenerateOrdersRequest` / `GenerateOrdersResponse` validation (`TestGenerateOrdersRequestResponse`, `TestExtendedGenerateOrdersRequest`) | `177-215`, `898-985` |
| `warehouse_sim/tests/test_api_pio_orders.py` | `POST /api/simulation/{profile_id}/orders/generate` legacy, statistical overrides, exact mode, 404/422 errors, WS broadcast on generate | `354-695` |
| `warehouse_sim/tests/test_api_routes.py` | `/orders/generate` + `/orders/timeline` & zone detail integration | `173`, `407-520` |
| `warehouse_sim/tests/test_api_websocket.py` | WebSocket snapshot broadcasts triggered by `POST /orders/generate` | `207`, `264` |
| `warehouse_sim/tests/test_e2e_digital_twin.py` | E2E `POST /orders/generate` runtime overrides and timeline markers | `100-135` |

### 4.2 Frontend Vitest Files

| File | Relevant Coverage | Key Line References |
|------|-------------------|---------------------|
| `warehouse_sim/frontend/src/components/__tests__/OrderGeneratorModal.test.tsx` | Modal open/close, Statistical sliders/inputs/reset, `Load Active Config Defaults`, advanced statistical overrides, Exact Orders builder submission & validation, Automatic Waves tab | `1-663` |
| `warehouse_sim/frontend/src/services/__tests__/api.test.ts` | `api.generateOrders` statistical & exact payloads and error paths | `259-310`, `675-710` |
| `warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts` | `useSimStore.generateOrders` snapshot update, `dataRevision` increment, timeline refresh | `285-310`, `421-460`, `636-675` |
| `warehouse_sim/frontend/src/utils/__tests__/orderBuilder.test.ts` | `estimateExactOrderCubature`, `sanitizeExactOrders`, `validateExactOrders` | `warehouse_sim/frontend/src/utils/__tests__/orderBuilder.test.ts` |

---

## 5. Open Design Details / Explicit Unknowns

1. **Validation when `stagger_gap_s` is provided without `max_concurrent_orders`:** Neither `.gsd/DECISIONS.md` nor existing schemas specify whether sending `stagger_gap_s > 0` with `max_concurrent_orders=None` should be rejected with HTTP 422 or silently treated as a no-op because lane scheduling is inactive. (Plan should pick one and document/test it cleanly.)
2. **Upper bound / UI range for `max_concurrent_orders` and `stagger_gap_s`:** Backend `GenerateOrdersRequest` should enforce `ge=1` for `max_concurrent_orders` and `ge=0.0` for `stagger_gap_s`; frontend UI control bounds (e.g., toggle + numeric/slider bounds) are not prescribed in `.gsd/DECISIONS.md` beyond exposing controls to toggle/configure them and showing a non-blocking hint if `max_concurrent_orders > physical_picking_stations`.
