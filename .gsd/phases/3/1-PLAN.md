---
phase: 3
plan: 1
wave: 1
depends_on: []
files_modified:
  - warehouse_sim/frontend/src/types/warehouse.ts
  - warehouse_sim/frontend/src/services/api.ts
  - warehouse_sim/frontend/src/services/__tests__/api.test.ts
  - warehouse_sim/frontend/src/store/useSimStore.ts
  - warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "Frontend TypeScript contracts accurately mirror backend PIOConfigResponse, UpdatePIOConfigRequest, ExactOrderSpec, ExactOrderLineSpec, AvailableCatalogItem, TargetCubatureSummary, and extended GenerateOrdersRequest with zero TypeScript errors."
    - "api.getOrdersConfig() and api.updateOrdersConfig() call GET/PUT /api/simulation/{profile_id}/orders/config with proper URI encoding, and api.request() formats both string and FastAPI Pydantic array-shaped HTTP 422 detail payloads into readable ApiError messages."
    - "useSimStore exposes ordersConfig, isLoadingOrdersConfig, isUpdatingOrdersConfig, orderModalTab, fetchOrdersConfig(), updateOrdersConfig(), and extended setOrderModalOpen(open, tab?), keeping ordersConfig synchronized across loadProfile(), rewindToTime(), updateOrdersConfig(), and reset() with stale-response guards."
  artifacts:
    - "warehouse_sim/frontend/src/types/warehouse.ts defines ExactOrderLineSpec, ExactOrderSpec, AvailableCatalogItem, TargetCubatureSummary, PIOConfigResponse, UpdatePIOConfigRequest, OrderModalTab, and extended GenerateOrdersRequest"
    - "warehouse_sim/frontend/src/services/api.ts implements getOrdersConfig(), updateOrdersConfig(), and array-422 error parsing"
    - "warehouse_sim/frontend/src/store/useSimStore.ts implements ordersConfig state, fetchOrdersConfig(), updateOrdersConfig(), and profile/rewind/reset sync"
    - "warehouse_sim/frontend/src/services/__tests__/api.test.ts and warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts cover all new client and store behaviors"
  key_links:
    - "useSimStore.fetchOrdersConfig() and updateOrdersConfig() call api.getOrdersConfig() and api.updateOrdersConfig(), updating ordersConfig, snapshot (when returned by PUT), dataRevision, and fetchTimeline()"
    - "useSimStore.loadProfile() and rewindToTime() clear stale ordersConfig and trigger fetchOrdersConfig() so rewound checkpoint configs and new profile configs load immediately"
---

# Plan 3.1: TypeScript Contracts, REST API Client & Zustand Store Synchronization

## Objective
Establish the complete TypeScript data contracts, REST API client wrappers (`GET`/`PUT /orders/config` and FastAPI Pydantic array-422 error formatting), and Zustand store state/actions (`ordersConfig`, `fetchOrdersConfig`, `updateOrdersConfig`, `orderModalTab`, and lifecycle sync) required for Phase 3 UI components.

Purpose: Provide strictly typed, test-verified API and state synchronization foundations so Wave 2/3/4 UI components (`OrderBuilder`, `ControlHeader`, `AutoWaveConfigPanel`, `OrderGeneratorModal`) can read and mutate live PIO generation configs without stale state or silent validation failures.
Output: Updated `warehouse.ts`, `api.ts`, `useSimStore.ts`, and passing Vitest unit tests in `api.test.ts` and `useSimStore.test.ts`.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/phases/3/RESEARCH.md`
- `warehouse_sim/backend/schemas.py` (lines 70-318)
- `warehouse_sim/frontend/src/types/warehouse.ts`
- `warehouse_sim/frontend/src/services/api.ts`
- `warehouse_sim/frontend/src/store/useSimStore.ts`
- `warehouse_sim/frontend/src/services/__tests__/api.test.ts`
- `warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts`

## Tasks

<task type="auto">
  <name>Add PIO config, exact order, catalog/cubature types and extend GenerateOrdersRequest in warehouse.ts</name>
  <files>
    warehouse_sim/frontend/src/types/warehouse.ts
  </files>
  <action>
    Update `warehouse_sim/frontend/src/types/warehouse.ts` to mirror every Phase 2 backend schema in `warehouse_sim/backend/schemas.py` (`lines 70-318`) while keeping all existing types backward-compatible.

    Steps:
    1. Export domain literal unions:
       - `export type AutoGenerationMode = 'statistical' | 'exact_repeat' | 'exact_queue';`
       - `export type ManualOrderGenerationMode = 'statistical' | 'exact';`
       - `export type SKUCountDistribution = 'POISSON' | 'NORMAL' | 'FIXED';`
       - `export type CasesPerItemDistribution = 'POISSON' | 'NORMAL' | 'UNIFORM' | 'FIXED';`
       - `export type QueueExhaustedBehavior = 'stop' | 'fallback_statistical';`
       - `export type OrderModalTab = 'manual' | 'auto';`
    2. Export exact order and catalog interfaces:
       - `ExactOrderLineSpec`: `{ item_number: string; cases_needed: number; }`
       - `ExactOrderSpec`: `{ lines: ExactOrderLineSpec[]; simultaneous_items_picked?: number | null; planned_start_lead_time_s?: number | null; staging_slack_time_s?: number | null; }`
       - `AvailableCatalogItem`: `{ item_number: string; name: string; abc_class: 'A' | 'B' | 'C'; weight_kg_per_case: number; default_pkv_code: string; cases_per_layer: number; layers_per_pallet: number; case_volume_m3: number; }`
       - `TargetCubatureSummary`: `{ name: string; loading_aid_code: string; max_load_volume_m3: number; max_weight_kg: number; }`
    3. Export `PIOConfigResponse` and `UpdatePIOConfigRequest` matching `schemas.py:148-266`:
       - `PIOConfigResponse`: `profile_id`, `state_id`, `sim_time`, `auto_generate_pios`, `auto_mode`, `auto_wave_batch_size: number | null`, `order_arrival_interval_s`, `strategy_name`, `avg_items_needed_per_order`, `sku_count_distribution`, `avg_cases_per_item`, `cases_per_item_distribution`, `simultaneous_items_picked`, `planned_start_lead_time_s`, `staging_slack_time_s`, `target_outbound_cubature`, `random_seed`, `custom_options: Record<string, unknown>`, `exact_orders: ExactOrderSpec[]`, `exact_wave_queue: ExactOrderSpec[][]`, `queue_exhausted_behavior: QueueExhaustedBehavior`, `exact_wave_cursor: number`, `remaining_exact_waves: number`, `next_wave_sim_time: number | null`, `target_cubature: TargetCubatureSummary`, `available_items: AvailableCatalogItem[]`, `snapshot?: WarehouseSnapshotPayload | null`.
       - `UpdatePIOConfigRequest`: all optional config fields plus `reset_exact_wave_cursor?: boolean | null`, `reschedule_pending_wave?: boolean`, and `auto_wave_batch_size?: number | null`.
    4. Extend `GenerateOrdersRequest` (`warehouse.ts:327-332`):
       - Change `count: number;` to `count?: number;` (required for exact batches where backend ignores/defaults `count`).
       - Add optional fields: `mode?: ManualOrderGenerationMode;`, `strategy_name?: string;`, `sku_count_distribution?: SKUCountDistribution;`, `cases_per_item_distribution?: CasesPerItemDistribution;`, `planned_start_lead_time_s?: number;`, `staging_slack_time_s?: number;`, `exact_orders?: ExactOrderSpec[];`.

    AVOID: Keeping `count: number` required on `GenerateOrdersRequest`, because `exact` mode payloads omit `count` and TypeScript `strict: true` would reject `{ mode: 'exact', exact_orders }`.
  </action>
  <verify>
    npm --prefix warehouse_sim/frontend exec tsc -- --noEmit
  </verify>
  <done>
    All new PIO config, exact order, catalog, and extended batch generation TypeScript types exist in `warehouse.ts` and `tsc --noEmit` exits 0.
  </done>
</task>

<task type="auto">
  <name>Add getOrdersConfig, updateOrdersConfig, and FastAPI 422 array detail parsing to api.ts and api.test.ts</name>
  <files>
    warehouse_sim/frontend/src/services/api.ts
    warehouse_sim/frontend/src/services/__tests__/api.test.ts
  </files>
  <action>
    Update `warehouse_sim/frontend/src/services/api.ts` to expose `getOrdersConfig` and `updateOrdersConfig`, improve FastAPI Pydantic array-shaped HTTP 422 error formatting inside `request()`, and test all new paths in `api.test.ts`.

    Steps:
    1. Import `PIOConfigResponse` and `UpdatePIOConfigRequest` in `api.ts`.
    2. In `request<T>()` (`api.ts:83-90`), when `'detail' in errorDetails`:
       - Preserve `typeof detail === 'string'` exactly as today (`errorMessage = detail`).
       - Add branch for `Array.isArray(detail) && detail.length > 0`: format each entry `{ loc?: unknown[]; msg?: unknown }` into `${path}: ${msg}` (filtering leading `'body'` from `loc`, falling back to `msg` when `loc` is empty/missing, or stringifying unexpected items) and join non-empty strings with `'; '`.
    3. Export `getOrdersConfig(profileId: string): Promise<PIOConfigResponse>`:
       - Calls `request<PIOConfigResponse>(\`/simulation/${encodeURIComponent(profileId)}/orders/config\`)`.
    4. Export `updateOrdersConfig(profileId: string, req: UpdatePIOConfigRequest): Promise<PIOConfigResponse>`:
       - Calls `request<PIOConfigResponse>(\`/simulation/${encodeURIComponent(profileId)}/orders/config\`, { method: 'PUT', body: JSON.stringify(req) })`.
    5. Add `getOrdersConfig` and `updateOrdersConfig` to the exported `api` object and update the file header JSDoc endpoint list.
    6. Add unit tests in `warehouse_sim/frontend/src/services/__tests__/api.test.ts`:
       - `getOrdersConfig` fetches `/api/simulation/{encodedProfileId}/orders/config` and returns parsed `PIOConfigResponse`.
       - `updateOrdersConfig` sends `PUT` with serialized `UpdatePIOConfigRequest` (including explicit `auto_wave_batch_size: null` and `exact_wave_queue`) and returns updated `PIOConfigResponse`.
       - `generateOrders` posts extended `mode: 'exact'` payload with `exact_orders` without `count`.
       - HTTP 422 with FastAPI Pydantic array `detail` (e.g. `[{ loc: ['body', 'order_arrival_interval_s'], msg: 'Input should be greater than 0' }]`) formats readable `ApiError.message` (`'order_arrival_interval_s: Input should be greater than 0'`), while preserving string `detail` behavior.

    AVOID: Breaking existing `ApiError` string `detail` or non-JSON `502` parsing behavior asserted in `api.test.ts`.
  </action>
  <verify>
    npm --prefix warehouse_sim/frontend test -- src/services/__tests__/api.test.ts
  </verify>
  <done>
    `getOrdersConfig`, `updateOrdersConfig`, extended `generateOrders`, and array-422 error parsing work cleanly and all tests in `api.test.ts` pass.
  </done>
</task>

<task type="auto">
  <name>Extend useSimStore with ordersConfig state, fetch/update actions, and lifecycle synchronization</name>
  <files>
    warehouse_sim/frontend/src/store/useSimStore.ts
    warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts
  </files>
  <action>
    Update `warehouse_sim/frontend/src/store/useSimStore.ts` to manage live PIO configuration state (`ordersConfig`), loading/updating flags, modal tab routing (`orderModalTab`), and profile/rewind/reset synchronization, with tests in `useSimStore.test.ts`.

    Steps:
    1. Import `OrderModalTab`, `PIOConfigResponse`, and `UpdatePIOConfigRequest` in `useSimStore.ts`.
    2. Extend `SimState` and `initialState`:
       - `ordersConfig: PIOConfigResponse | null` (`null`)
       - `isLoadingOrdersConfig: boolean` (`false`)
       - `isUpdatingOrdersConfig: boolean` (`false`)
       - `orderModalTab: OrderModalTab` (`'manual'`)
    3. Extend `SimActions`:
       - `fetchOrdersConfig: () => Promise<PIOConfigResponse | null>;`
       - `updateOrdersConfig: (req: UpdatePIOConfigRequest) => Promise<PIOConfigResponse>;`
       - Update signature `setOrderModalOpen: (open: boolean, tab?: OrderModalTab) => void;` (backward-compatible with 1-arg calls).
    4. Implement actions:
       - `setOrderModalOpen: (open, tab) => set((state) => ({ isOrderModalOpen: open, orderModalTab: tab ?? (open ? state.orderModalTab : 'manual') }))` (or when `tab` is provided, set `orderModalTab: tab`, and when opening without `tab`, preserve `'manual'` if closing reset it or keep `'manual'` default). Specifically: if `tab !== undefined`, set `orderModalTab: tab`; if `!open`, reset `orderModalTab: 'manual'` so subsequent plain `setOrderModalOpen(true)` calls always open on `'manual'` tab!
       - `fetchOrdersConfig()`:
         - Read `{ activeProfileId, activeStateId } = get()`. If `!activeProfileId`, return `null`.
         - Set `{ isLoadingOrdersConfig: true }`.
         - In `try`: `const config = await api.getOrdersConfig(activeProfileId);`
           - Guard stale responses: `if (get().activeProfileId === activeProfileId && get().activeStateId === activeStateId)` -> `set({ ordersConfig: config, isLoadingOrdersConfig: false })`, return `config`. Else return `null`.
         - In `catch (err)`: `const message = err instanceof Error ? err.message : String(err);`
           - Guard stale responses: `if (get().activeProfileId === activeProfileId && get().activeStateId === activeStateId)` -> `set({ isLoadingOrdersConfig: false, lastError: message })`. Return `null` (never throw unhandled rejection on background refreshes).
       - `updateOrdersConfig(req)`:
         - Read `{ activeProfileId, activeStateId } = get()`. If `!activeProfileId`, throw `new Error('Cannot update order config: no active profile.')`.
         - Set `{ isUpdatingOrdersConfig: true, lastError: null }`.
         - In `try`: `const res = await api.updateOrdersConfig(activeProfileId, req);`
           - If `get().activeProfileId === activeProfileId && get().activeStateId === activeStateId`: update `{ ordersConfig: res, ...(res.snapshot ? { snapshot: res.snapshot } : {}), isUpdatingOrdersConfig: false, dataRevision: get().dataRevision + 1, lastError: null }` and call `void get().fetchTimeline()`.
           - Else set `{ isUpdatingOrdersConfig: false }`.
           - Return `res`.
         - In `catch (err)`: `const message = err instanceof Error ? err.message : String(err);` set `{ isUpdatingOrdersConfig: false, lastError: message }`, and `throw err` so modal error banners display exact API validation errors inline.
    5. Synchronize `ordersConfig` across lifecycle transitions:
       - In `loadProfile()`: include `ordersConfig: null, isLoadingOrdersConfig: false, isUpdatingOrdersConfig: false` in the `set({...})` block, and call `void get().fetchOrdersConfig()` alongside `void get().fetchTimeline()`.
       - In `rewindToTime()`: clear `ordersConfig: null` in `set({...})` and call `void get().fetchOrdersConfig()` after `await get().fetchTimeline()` (or before/alongside it) so rewound checkpoint `PIOGeneratorConfig` and `exact_wave_cursor` replace pre-rewind state.
       - `reset()` already restores `{ ...initialState }`.
    6. Add unit tests in `warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts`:
       - `fetchOrdersConfig` early-returns `null` when no `activeProfileId`, populates `ordersConfig` on success, ignores stale responses after `loadProfile`/`reset`, and surfaces errors safely.
       - `updateOrdersConfig` calls `api.updateOrdersConfig`, updates `ordersConfig`, updates `snapshot` when returned, increments `dataRevision`, calls `fetchTimeline`, and rethrows on 422 error while resetting `isUpdatingOrdersConfig` to `false`.
       - `loadProfile` and `rewindToTime` clear stale `ordersConfig` and trigger `api.getOrdersConfig`.
       - `setOrderModalOpen(true, 'auto')` sets `orderModalTab` to `'auto'`, and `setOrderModalOpen(false)` resets `orderModalTab` to `'manual'`.

    AVOID: Calling `set({ isLoadingOrdersConfig: false, lastError: message })` inside `fetchOrdersConfig` catch without checking `activeProfileId`/`activeStateId` match, because background `void fetchOrdersConfig()` calls in existing tests that don't mock `api.getOrdersConfig` would otherwise leak errors across `reset()` boundaries.
  </action>
  <verify>
    npm --prefix warehouse_sim/frontend exec tsc -- --noEmit && npm --prefix warehouse_sim/frontend test -- src/store/__tests__/useSimStore.test.ts src/services/__tests__/api.test.ts
  </verify>
  <done>
    `tsc --noEmit` passes and all existing + new tests in `api.test.ts` and `useSimStore.test.ts` pass with 0 failures.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `warehouse.ts` defines all Phase 3 PIO config, exact order, catalog, cubature, and modal tab types cleanly under `strict: true`.
- [ ] `api.ts` implements `getOrdersConfig`, `updateOrdersConfig`, extended `generateOrders`, and FastAPI array-422 `detail` error formatting.
- [ ] `useSimStore.ts` tracks `ordersConfig`, `isLoadingOrdersConfig`, `isUpdatingOrdersConfig`, `orderModalTab`, and refreshes/clears config on `loadProfile`, `rewindToTime`, `updateOrdersConfig`, and `reset`.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in `api.test.ts` or `useSimStore.test.ts`
