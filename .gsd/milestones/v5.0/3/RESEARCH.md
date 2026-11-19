# Phase 3 Research: React Frontend UI (`OrderGeneratorModal` & Auto-Generation Controls)

> **Mode:** `research` | **Phase:** `3` | **Level:** `2`
> **Date:** 2026-11-19

---

## 1. Existing Frontend Architecture & Contracts

### 1.1 TypeScript Contracts (`warehouse_sim/frontend/src/types/warehouse.ts`)
- **Existing order-related types:**
  - `GenerateOrdersRequest` (`warehouse.ts:327-332`): currently only `{ count: number; avg_items_needed?: number; simultaneous_items_picked?: number; avg_cases_per_item?: number; }`. Note that `count` is currently required (`count: number`), whereas backend `GenerateOrdersRequest` (`schemas.py:286`) makes `count` optional (`default=5`) and unnecessary/ignored in `"exact"` mode.
  - `GenerateOrdersResponse` (`warehouse.ts:334-338`): `{ generated_count: number; pio_numbers: string[]; snapshot: WarehouseSnapshotPayload; }`.
  - `WarehouseSnapshotPayload` (`warehouse.ts:224-245`): contains `profile_id`, `profile_name`, `state_id`, `state_name`, `mode`, `run_status`, `sim_time`, `sim_time_formatted`, `speed_multiplier`, `high_speed_aggregation_active`, zone states, and `corridors`. **Does not** contain `pio_config`, `next_wave_sim_time`, or `exact_wave_cursor`.
  - `SimulationControlRequest` (`warehouse.ts:311-325`): `action` union + `speed`, `step_seconds`, `checkpoint_name`, `target_sim_time`.
  - `ProfileWithStatesDTO` (`warehouse.ts:298-302`): `{ profile_name: string; config_yaml?: string | null; saved_states: SavedStateItem[]; }`.
- **Missing TypeScript types needed for Phase 3:**
  - `AutoGenerationMode` (`'statistical' | 'exact_repeat' | 'exact_queue'`)
  - `ManualOrderGenerationMode` (`'statistical' | 'exact'`)
  - `SKUCountDistribution` (`'POISSON' | 'NORMAL' | 'FIXED'`)
  - `CasesPerItemDistribution` (`'POISSON' | 'NORMAL' | 'UNIFORM' | 'FIXED'`)
  - `QueueExhaustedBehavior` (`'stop' | 'fallback_statistical'`)
  - `ExactOrderLineSpec`, `ExactOrderSpec`
  - `AvailableCatalogItem`, `TargetCubatureSummary`
  - `PIOConfigResponse`, `UpdatePIOConfigRequest`
  - Extended `GenerateOrdersRequest` (`count?: number`, `mode?: 'statistical' | 'exact'`, `strategy_name?: string`, `sku_count_distribution?: ...`, `cases_per_item_distribution?: ...`, `planned_start_lead_time_s?: number`, `staging_slack_time_s?: number`, `exact_orders?: ExactOrderSpec[]`).

### 1.2 REST API Client (`warehouse_sim/frontend/src/services/api.ts`)
- Base URL resolution (`api.ts:48-53`): `VITE_API_BASE_URL` or `'/api'` (proxied by Vite to `http://127.0.0.1:8000` in `vite.config.ts:5-15`).
- `request<T>(endpoint, options)` (`api.ts:55-103`):
  - Automatically sets `Accept: application/json` and `Content-Type: application/json` when `options.body` is a string (`api.ts:59-65`).
  - Throws `ApiError(status, message, details)` (`api.ts:30-40`).
  - **Important error-parsing nuance (`api.ts:81-90`):** Currently `request()` only extracts `errorDetails.detail` when `typeof errorDetails.detail === 'string'` (which covers `HTTPException(422, detail=str(exc))` from `DomainError`/`ValueError` in `routes.py:216-227, 274-285`). When FastAPI rejects a request via **Pydantic** validation (`422`), FastAPI returns `{ detail: Array<{ loc: (string|number)[]; msg: string; type: string }> }`. Today that falls back to `HTTP 422: Unprocessable Entity`. Updating `api.ts` error parsing to format array `detail` entries (e.g., `loc.slice(1).join('.') + ': ' + msg`) will surface actionable field validation messages in the UI.
- Existing `generateOrders(profileId, req)` (`api.ts:148-159`): `POST /simulation/${encodeURIComponent(profileId)}/orders/generate`.
- Exported `api` object (`api.ts:277-288`) needs `getOrdersConfig` (`GET /simulation/{profile_id}/orders/config`) and `updateOrdersConfig` (`PUT /simulation/{profile_id}/orders/config`).

### 1.3 Zustand Store (`warehouse_sim/frontend/src/store/useSimStore.ts`)
- **Relevant `SimState` fields (`useSimStore.ts:24-50`):**
  - `activeProfileId`, `activeStateId`, `snapshot`, `lastError`, `mode`, `speedMultiplier`
  - `isOrderModalOpen: boolean` (`useSimStore.ts:43`)
  - `dataRevision: number` (`useSimStore.ts:49`) — watched by `useSimAutoRefresh` (`hooks/useSimAutoRefresh.ts:27-136`) on `ZoneDetailPage.tsx:104-125` and `OrderTimelinePage.tsx:63-110` so paused mutations immediately refresh detail/timeline views.
- **Relevant `SimActions` (`useSimStore.ts:52-81`):**
  - `generateOrders(req)` (`useSimStore.ts:318-338`): calls `api.generateOrders`, sets `{ snapshot: res.snapshot, dataRevision: get().dataRevision + 1, lastError: null }`, triggers `void get().fetchTimeline()`, sets `lastError` and rethrows on failure.
  - `setOrderModalOpen(open)` (`useSimStore.ts:469-471`).
  - `loadProfile(profileName, stateId?)` (`useSimStore.ts:139-171`): resets entity/zone/timeline states and increments `dataRevision`. Should also reset/clear `ordersConfig` (and optionally fetch fresh `ordersConfig` or clear it so stale config from a previous profile/state is never displayed).
  - `rewindToTime(targetSimTime)` (`useSimStore.ts:379-408`): rewinds live state (`PIOGeneratorConfig` and `exact_wave_cursor` also rewind on backend!). Should clear or refresh `ordersConfig` when rewinding so UI reflects checkpointed config/cursor.
  - `reset()` (`useSimStore.ts:120-126`): resets to `initialState`.
- **Missing store state/actions for Phase 3:**
  - `ordersConfig: PIOConfigResponse | null`
  - `isLoadingOrdersConfig: boolean`
  - `isUpdatingOrdersConfig: boolean`
  - `fetchOrdersConfig: () => Promise<PIOConfigResponse | undefined>` (or `Promise<void>`)
  - `updateOrdersConfig: (req: UpdatePIOConfigRequest) => Promise<PIOConfigResponse>` (must update `ordersConfig`, update `snapshot` if `res.snapshot` is non-null, increment `dataRevision`, and call `void get().fetchTimeline()` if needed; also handle errors cleanly).

### 1.4 Existing UI Components & Wiring
- `App.tsx:134` mounts `<OrderGeneratorModal />` globally so it is accessible from Overview, `/zones/*`, and `/orders` (`App.test.tsx:328-347`).
- `ControlHeader.tsx`:
  - Trigger button (`ControlHeader.tsx:255-262`): `"Generate Orders"` button calls `setOrderModalOpen(true)`.
  - Telemetry block (`ControlHeader.tsx:265-281`): displays `Sim Time` (`snapshot?.sim_time_formatted ?? '00:00:00'`) and `currentStatus` badge (`RUNNING` / `PAUSED` / `SAVED` / `COMPLETED` / `INITIALIZED`).
  - Does not yet display auto-generation status/mode/interval/next-wave indicators or quick auto-gen controls.
- `OrderGeneratorModal.tsx` (`1-424`):
  - `DEFAULT_FORM_VALUES` (`13-18`): `count: 5`, `avgItemsNeeded: 4.0`, `simultaneousItemsPicked: 2`, `avgCasesPerItem: 3.0`.
  - Dismissal (`41-72`): Close `X` button (`aria-label="Close modal"`), `Cancel` button, backdrop click (`data-testid="order-generator-modal-backdrop"`), and `Escape` keydown listener.
  - Success view (`150-201`): renders emerald success banner (`Successfully Generated {count} Picking Order(s)`), `data-testid="pio-badges"` with `data-testid="pio-badge"` pills, `"Generate More"` button, and `"Done"` button.
  - Error banner (`205-217`): `role="alert"` and `data-testid="modal-error-banner"` displaying error message without unmounting the modal/form.
  - Layout: `max-w-lg w-full` (`OrderGeneratorModal.tsx:118`). For tabs + exact SKU line builder + auto-wave queue builder, widening to e.g. `max-w-3xl` with `max-h-[90vh] overflow-y-auto` on the modal body will prevent vertical overflow on laptop screens.

---

## 2. Phase 2 Backend Contracts & Validation Rules

### 2.1 Pydantic Schemas & Core Config (`config_schema.py`, `backend/schemas.py`)
- **`ExactOrderLineSpec` / `ExactOrderLineSchema`** (`config_schema.py:138-151`, `schemas.py:70-84`):
  - `item_number: str` (`min_length=1`, stripped, rejects blank whitespace).
  - `cases_needed: int` (`ge=1`).
- **`ExactOrderSpec` / `ExactOrderSpecSchema`** (`config_schema.py:153-160`, `schemas.py:86-123`):
  - `lines: list[ExactOrderLineSchema]` (`min_length=1`).
  - `simultaneous_items_picked: Optional[int]` (`default=None`, `ge=1`).
  - `planned_start_lead_time_s: Optional[float]` (`default=None`, `ge=0.0`).
  - `staging_slack_time_s: Optional[float]` (`default=None`, `gt=0.0`).
- **`PIOGeneratorConfig`** (`config_schema.py:162-221`):
  - `strategy_name: str = "statistical_multi_sku"` — registered strategies in `pio_generator.py:350, 467, 549`:
    - `"statistical_multi_sku"`
    - `"abc_velocity_weighted"`
    - `"exact_orders"` (alias `"exact"`) — note `sim_service.py:1208-1213` auto-switches `"exact"`/`"exact_orders"` back to `"statistical_multi_sku"` when `mode="statistical"` without explicit `strategy_name`.
  - `random_seed: int = 42`
  - `avg_items_needed_per_order: float` (`gt=0.0`)
  - `sku_count_distribution: Literal["POISSON", "NORMAL", "FIXED"] = "POISSON"`
  - `avg_cases_per_item: float = 4.0` (`gt=0.0`)
  - `cases_per_item_distribution: Literal["POISSON", "NORMAL", "UNIFORM", "FIXED"] = "POISSON"`
  - `simultaneous_items_picked: int = 3` (`ge=1`)
  - `order_arrival_interval_s: float = 120.0` (`gt=0.0`)
  - `planned_start_lead_time_s: float = 600.0` (`ge=0.0`)
  - `staging_slack_time_s: float = 1800.0` (`gt=0.0`)
  - `target_outbound_cubature: str = "CUB-EURO-PALLET-STD"`
  - `custom_options: dict[str, Any]`
  - `auto_generate_pios: bool = True`
  - `auto_wave_batch_size: Optional[int] = None` (`ge=1`, nullable!)
  - `auto_mode: Literal["statistical", "exact_repeat", "exact_queue"] = "statistical"`
  - `exact_orders: list[ExactOrderSpec] = []`
  - `exact_wave_queue: list[list[ExactOrderSpec]] = []`
  - `queue_exhausted_behavior: Literal["stop", "fallback_statistical"] = "stop"`
  - **Cross-field rules (`config_schema.py:199-210`):**
    - `exact_wave_queue` must not contain any empty wave (`len(wave) == 0`).
    - When `auto_generate_pios` is `True`:
      - `auto_mode == "exact_repeat"` requires non-empty `exact_orders`.
      - `auto_mode == "exact_queue"` requires non-empty `exact_wave_queue`.

### 2.2 REST Endpoints (`backend/routes.py`, `backend/schemas.py`, `backend/runtime.py`)
1. **`GET /api/simulation/{profile_id}/orders/config`** (`routes.py:159-180`, response `PIOConfigResponse` at `schemas.py:148-239`):
   - Returns flat live config + state metadata:
     - `profile_id`, `state_id`, `sim_time`
     - `auto_generate_pios`, `auto_mode`, `auto_wave_batch_size`, `order_arrival_interval_s`
     - `strategy_name`, `avg_items_needed_per_order`, `sku_count_distribution`, `avg_cases_per_item`, `cases_per_item_distribution`, `simultaneous_items_picked`, `planned_start_lead_time_s`, `staging_slack_time_s`, `target_outbound_cubature`, `random_seed`, `custom_options`
     - `exact_orders: ExactOrderSpecSchema[]`
     - `exact_wave_queue: ExactOrderSpecSchema[][]`
     - `queue_exhausted_behavior: "stop" | "fallback_statistical"`
     - `exact_wave_cursor: int`
     - `remaining_exact_waves: int` (`max(0, len(exact_wave_queue) - exact_wave_cursor)` when `auto_mode == "exact_queue"`, else `0`, per `sim_service.py:904-908`)
     - `next_wave_sim_time: number | null` (`None` when `auto_generate_pios` is `False` or no `PIO_WAVE_ARRIVAL` is queued, per `sim_service.py:909-920`)
     - `target_cubature: { name, loading_aid_code, max_load_volume_m3, max_weight_kg }`
     - `available_items: Array<{ item_number, name, abc_class, weight_kg_per_case, default_pkv_code, cases_per_layer, layers_per_pallet, case_volume_m3 }>` (sorted by `item_number`, per `sim_service.py:942`)
     - `snapshot: WarehouseSnapshotPayload | null` (`null` on `GET`, populated on `PUT`).

2. **`PUT /api/simulation/{profile_id}/orders/config`** (`routes.py:182-228`, request `UpdatePIOConfigRequest` at `schemas.py:241-281`, response `PIOConfigResponse`):
   - Partial update via `model_dump(exclude_unset=True)`.
   - Only `auto_wave_batch_size` and `reset_exact_wave_cursor` may be explicitly `null` (`schemas.py:270-273`); all other fields reject `null`.
   - `reschedule_pending_wave: bool = True` (`schemas.py:265`) — when `order_arrival_interval_s` changes and `auto_generate_pios` is `True`, engine reschedules pending `PIO_WAVE_ARRIVAL` to `now + order_arrival_interval_s` (`engine.py:1199-1215`).
   - `reset_exact_wave_cursor?: boolean | null` — if omitted (`None`), engine automatically resets `exact_wave_cursor = 0` when `exact_wave_queue` changes (`engine.py:1170-1174`).
   - `ProfileRunner.update_pio_config` (`runtime.py:246-262`) broadcasts refreshed `WarehouseSnapshotPayload` via WebSocket even when paused, and `PUT` returns `PIOConfigResponse` with `snapshot` populated.
   - **Errors:** `404` if profile/state missing; `422` on Pydantic errors or `UnknownPIOStrategyError`, `IncompatibleCubatureError`, `CubatureOverflowError`, `ConfigValidationError`, `ValueError`, `DomainError` (`routes.py:214-227`).

3. **`POST /api/simulation/{profile_id}/orders/generate`** (`routes.py:230-286`, request `GenerateOrdersRequest` at `schemas.py:283-310`, response `GenerateOrdersResponse` at `schemas.py:312-317`):
   - `GenerateOrdersRequest` fields:
     - `count?: number` (`ge=1`, backend default `5` when omitted)
     - `mode?: "statistical" | "exact"`
     - Statistical overrides: `strategy_name?`, `avg_items_needed?`, `sku_count_distribution?`, `avg_cases_per_item?`, `cases_per_item_distribution?`, `simultaneous_items_picked?`, `planned_start_lead_time_s?`, `staging_slack_time_s?`
     - Exact batch: `exact_orders?: ExactOrderSpecSchema[]` (required and non-empty when `mode === "exact"`; forbidden when `mode === "statistical"` per `schemas.py:300-309`).
   - **Exact strategy behavior (`pio_generator.py:557-632`):**
     - Duplicate `item_number` lines within the same `ExactOrderSpec` are summed.
     - Unknown `item_number` raises `ValueError` -> HTTP `422`.
     - Cases exceeding single-pallet `target_cubature` (`max_load_volume_m3` / `max_weight_kg`) partition into multiple PIOs if `cubature_overflow_mode` is `"split"` (default), or raise `CubatureOverflowError` -> HTTP `422` if configured to reject. Front-end live volume/weight estimate from `available_items` + `target_cubature` can warn users before submission!
   - `ProfileRunner.trigger_pio_batch` (`runtime.py:264-299`) broadcasts `WarehouseSnapshotPayload` via WebSocket even when paused.

---

## 3. Frontend Test Configuration & Existing Test Patterns

- **Tooling (`warehouse_sim/frontend/package.json:6-14`, `vite.config.ts:33-38`, `tsconfig.json:18-28`):**
  - Run tests: `npm --prefix warehouse_sim/frontend test` (`vitest run`)
  - Full frontend verification: `npm --prefix warehouse_sim/frontend run verify` (`tsc --noEmit && vitest run && vite build`)
  - TypeScript strictness: `strict: true`, `noUnusedLocals: true`, `noUnusedParameters: true`.
  - Test environment: `vitest` (`1.6.1` installed / `^1.4.0` in `package.json`), `jsdom`, `@testing-library/react`, `@testing-library/jest-dom/vitest` (`src/test/setup.ts:1`).
  - Baseline verified during research: **17 test files, 196 tests passed** in 6.88s.
- **Mocking & compatibility constraints in existing tests:**
  1. `OrderGeneratorModal.test.tsx:8-15`: calls `useSimStore.setState({ isOrderModalOpen: false, setOrderModalOpen: vi.fn(), generateOrders: vi.fn(), lastError: null })` — **does not mock `fetchOrdersConfig` or `updateOrdersConfig`**, and `activeProfileId` is `null` by default (unless set by an earlier test? Note `OrderGeneratorModal.test.tsx` does NOT call `useSimStore.getState().reset()`, only partial `setState`).
  2. `App.test.tsx:131-158`: sets `activeProfileId: 'default_warehouse'` and mocks `fetchProfiles`, `loadProfile`, `fetchTimeline`, `fetchZoneDetail`, `fetchOrderTimeline`, **without** mocking `fetchOrdersConfig`. When `App.test.tsx:231` sets `isOrderModalOpen: true`, if `OrderGeneratorModal` fires `fetchOrdersConfig()` in `useEffect`, the real store action would call `fetch('/api/simulation/default_warehouse/orders/config')` unless either `App.test.tsx` stubs `fetchOrdersConfig` or `OrderGeneratorModal`/`useSimStore` handles unmocked fetch gracefully without failing tests. Also check `OrderGeneratorModal` invoking `fetchOrdersConfig?.()` via optional chaining (consistent with `OrderTimelinePage.tsx:82`).
  3. **Preserved assertions in `OrderGeneratorModal.test.tsx` and `App.test.tsx`:**
     - Title text: `'Generate Picking Orders (PIO Batch)'` (`App.test.tsx:240`, `OrderGeneratorModal.test.tsx:35`)
     - Labels: `'Order Count (PIOs)'`, `'Avg SKUs per Order'`, `'Simultaneous Items Picked'`, `'Avg Cases per SKU'` and matching `'... slider'` aria-labels (`OrderGeneratorModal.test.tsx:41-69`)
     - Default input values on initial render (when `ordersConfig` is `null`): `count=5`, `avg_items_needed=4`, `simultaneous_items_picked=2`, `avg_cases_per_item=3` (`OrderGeneratorModal.test.tsx:49-52`), and `generateOrders` called with `{ count: 3, avg_items_needed: 5.5, simultaneous_items_picked: 2, avg_cases_per_item: 3 }` unless user explicitly changed extended fields or `ordersConfig` was loaded (`OrderGeneratorModal.test.tsx:161-166`). Note: if `ordersConfig` is `null`, keeping exact default payload `{ count, avg_items_needed, simultaneous_items_picked, avg_cases_per_item }` guarantees backward-compatible test assertions!
     - Buttons & test IDs: `'Reset to Defaults'`, `'Generate Wave'`, `'Cancel'`, `'Close modal'`, `'Done'`, `'Generate More'`, `data-testid="order-generator-modal-backdrop"`, `data-testid="modal-error-banner"`, `data-testid="pio-badges"`, `data-testid="pio-badge"`.
  4. `ControlHeader.test.tsx:140-153`: sets `snapshot`, `profiles`, `activeProfileId`, etc. — any new auto-gen indicator in `ControlHeader` must render cleanly when `ordersConfig` is `null`.

---

## 4. UI Patterns & State Synchronization Guidelines for Phase 3

### 4.1 Tailwind & Lucide Aesthetic (`OrderGeneratorModal.tsx`, `ControlHeader.tsx`, `OrderTimelinePage.tsx`)
- Dark industrial slate theme:
  - Modal backdrop: `fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/70 backdrop-blur-sm` (`OrderGeneratorModal.tsx:110`)
  - Modal card: `bg-slate-900 border border-slate-700/80 rounded-xl shadow-2xl` (`OrderGeneratorModal.tsx:118`)
  - Inner panels/cards: `bg-slate-950/60 border border-slate-800 rounded-lg` (`OrderGeneratorModal.tsx:171`)
  - Inputs/selects: `bg-slate-800 border border-slate-700 rounded text-slate-100 text-xs font-mono focus:outline-none focus:border-sky-500 focus:ring-1 focus:ring-sky-500` (`OrderGeneratorModal.tsx:238`)
  - Active tab/pill: `bg-sky-600/20 text-sky-300 border-sky-500/60 font-semibold` vs inactive `text-slate-400 hover:text-slate-200 hover:bg-slate-800/70` (`ControlHeader.tsx:19-23`).
  - Status/action colors: `sky-*` (primary CTA), `emerald-*` (active/auto-gen ON/success), `amber-*` (paused/auto-gen OFF/warnings), `rose-*` (errors/remove row).
  - Icons (`lucide-react`): `Boxes`, `X`, `AlertTriangle`, `CheckCircle2`, `Loader2`, `RotateCcw`, `PlusCircle`, `Plus`, `Trash2`, `Copy`, `Clock`, `Sliders`, `ListOrdered`, `Play`, `Pause`, `RefreshCw`.

### 4.2 Recommended Modal Structure & UX Architecture
1. **Top-level Mode Tabs inside `OrderGeneratorModal`:**
   - **Tab 1: `Manual Batch` (`Immediate`)** — preserves existing title `'Generate Picking Orders (PIO Batch)'` and default Statistical builder (`count`, `avg_items_needed`, `simultaneous_items_picked`, `avg_cases_per_item` + collapsible/inline advanced statistical options: `strategy_name`, `sku_count_distribution`, `cases_per_item_distribution`, `planned_start_lead_time_s`, `staging_slack_time_s`), plus a mode toggle between **Statistical** and **Exact Orders** (`ExactOrderSpec[]` builder with SKU selector from `available_items`, case quantity, add/remove/duplicate order & SKU lines, optional per-order `simultaneous_items_picked` / `planned_start_lead_time_s` / `staging_slack_time_s`, and live cubature volume/weight preview vs `target_cubature`).
   - **Tab 2: `Automatic Waves` (`Auto-Gen Config`)** — edits live `PIOGeneratorConfig` via `PUT /simulation/{profile_id}/orders/config`:
     - Master toggle: `auto_generate_pios` (ON/OFF)
     - Generation interval: `order_arrival_interval_s` (seconds, `> 0`) + live read-only status (`next_wave_sim_time`, `exact_wave_cursor`, `remaining_exact_waves`)
     - `auto_mode` selector:
       - `statistical`: edits `strategy_name`, `auto_wave_batch_size` (nullable / auto), `avg_items_needed_per_order`, `sku_count_distribution`, `avg_cases_per_item`, `cases_per_item_distribution`, `simultaneous_items_picked`, `planned_start_lead_time_s`, `staging_slack_time_s`
       - `exact_repeat`: edits `exact_orders` template list (`ExactOrderSpec[]` reused from the shared Exact Order Builder component!)
       - `exact_queue`: edits `exact_wave_queue` (ordered waves `Wave #1`, `Wave #2`, ..., each containing `ExactOrderSpec[]`), `queue_exhausted_behavior` (`"stop" | "fallback_statistical"`), and optional `"Reset Queue Cursor to 0"` (`reset_exact_wave_cursor: true`) action.
     - Explicit Save / Apply button calling `updateOrdersConfig(...)` with clear feedback banner (success confirmation + 422 validation error display inside modal).
2. **Header Auto-Generation Status & Quick Controls (`ControlHeader.tsx`):**
   - Fetch `ordersConfig` on `loadProfile` (or in `useEffect` when `activeProfileId`/`activeStateId` changes) and refresh after `rewindToTime` / `updateOrdersConfig` / `generateOrders` (note: if `exact_queue` advances during `RUNNING`, periodically or on `sim_time` wave crossing? Even simpler: fetch on `loadProfile`, `rewindToTime`, `setOrderModalOpen(true)`, and optionally when `snapshot.sim_time >= ordersConfig.next_wave_sim_time` in `useSimAutoRefresh` or header effect when `auto_mode === 'exact_queue'`, so `next_wave_sim_time` and `remaining_exact_waves` stay fresh live!).
   - Compact pill/badge next to `"Generate Orders"` in `ControlHeader.tsx` showing `Auto: ON (120s)` / `Auto: OFF` and mode (`Stat` / `Repeat` / `Queue N left`), plus either a quick toggle/click-to-open-Auto-tab action so users can inspect and toggle `auto_generate_pios` directly or jump to Auto Config.

### 4.3 Edge Cases & Synchronization Pitfalls to Handle
- **Empty `exact_orders` or empty `exact_wave_queue` when `auto_generate_pios === true`:** Backend `PIOGeneratorConfig` (`config_schema.py:202-210`) raises `ValueError` (HTTP `422`) if switching to `exact_repeat` with 0 `exact_orders` or `exact_queue` with 0 waves (or any empty wave) while `auto_generate_pios` is `true`. Client-side validation + disabling save or showing inline validation prevents avoidable 422s while still surfacing server 422s in `modal-error-banner`.
- **Pre-populating Statistical Defaults from `ordersConfig`:** When `ordersConfig` loads, pre-populate the Auto-Gen tab from `ordersConfig`, and optionally sync statistical defaults into the Manual tab **only** when the user clicks "Load from Active Config" or when opening if untouched—be careful **not** to break `OrderGeneratorModal.test.tsx:49-52` where `ordersConfig` is `null` and tests expect `5, 4, 2, 3`.
- **Optional `fetchOrdersConfig` in tests:** In `OrderGeneratorModal.tsx` and `ControlHeader.tsx`, invoke `fetchOrdersConfig?.()` safely and ensure `App.test.tsx` / `ControlHeader.test.tsx` / `OrderGeneratorModal.test.tsx` do not make unmocked network requests during Vitest runs.

---

## 5. Open Questions / Items Determined as Out-of-Scope or Verify-at-Plan-Time
- **Runtime `next_wave_sim_time` drift:** Because `WarehouseSnapshotPayload` (`recorder.py:200-219`) does not embed `next_wave_sim_time` or `exact_wave_cursor`, `ControlHeader` or `OrderGeneratorModal` will get fresh `next_wave_sim_time` / `exact_wave_cursor` / `remaining_exact_waves` from `GET /orders/config` (and `PUT /orders/config`). If live auto-refresh while running is desired when `snapshot.sim_time` passes `ordersConfig.next_wave_sim_time`, a guarded `fetchOrdersConfig()` trigger (throttled / once per wave crossing) can keep the countdown accurate without adding 30 Hz polling.
- **No backend changes needed:** All backend endpoints, schemas, and WebSocket broadcasts required for Phase 3 are already implemented and verified in Phase 2 (`routes.py:159-286`, `schemas.py:70-317`, `runtime.py:241-299`).
