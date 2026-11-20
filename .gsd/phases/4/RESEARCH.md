# Phase 4 Research — Frontend Time-Series Statistics Visualization & End-to-End Verification

> **Milestone**: `v7.0` — Branching Checkpoints, Unified Profile/State/Checkpoint Selector & Extended Simulation Statistics (`warehouse_sim`)
> **Mode**: Research (Level 2)
> **Scope**: Wire contracts, routing/navigation/layout conventions, pure-SVG charting patterns, LIVE/REPLAY/branch synchronization, edge cases, and Milestone v7.0 verification strategy.

---

## 1. Existing Statistics Wire Types, API Client Wrappers, Backend Routes, and Store State

### Frontend Wire Types (`warehouse_sim/frontend/src/types/warehouse.ts`)
- **`ExtendedSimulationStatistics`** (`warehouse.ts:238-246`):
  - `high_bay_pallets_total: number`
  - `high_bay_pallets_by_item: Record<string, number>`
  - `scp_reserve_cases_total: number`
  - `scp_reserve_cases_by_item: Record<string, number>`
  - `active_repacking_stations: number`
  - `active_tpos: number`
  - `active_picking_stations: number`
- **`WarehouseSnapshotPayload`** (`warehouse.ts:248-266`):
  - Carries `extended_statistics?: ExtendedSimulationStatistics` (`warehouse.ts:265`), alongside `profile_id`, `profile_name`, `state_id`, `state_name`, `mode`, `run_status`, `sim_time`, `sim_time_formatted`, `speed_multiplier`, and zone states.
  - `SCPReserveZoneState` (`warehouse.ts:211-224`) also carries optional `total_cases?: number` and `sku_case_counts?: Record<string, number>` (`warehouse.ts:221-222`).
- **`TimelinePoint` & `TimelineResponse`** (`warehouse.ts:272-302`):
  - `TimelinePoint` (`warehouse.ts:272-284`) includes `sim_time`, `scp_reserve_trays`, `scp_reserve_utilization_pct`, `hours_of_supply`, plus the 7 optional extended telemetry fields: `high_bay_pallets_total?`, `high_bay_pallets_by_item?`, `scp_reserve_cases_total?`, `scp_reserve_cases_by_item?`, `active_repacking_stations?`, `active_tpos?`, `active_picking_stations?`.
  - `TimelineResponse` (`warehouse.ts:292-302`) provides `profile_id`, `state_id`, `min_sim_time`, `max_sim_time`, `current_sim_time`, `max_trays`, `target_hours_of_supply`, `series: TimelinePoint[]`, and `markers: TimelineEventMarker[]`.
- **`SimulationStatisticsResponse`** (`warehouse.ts:420-430`):
  - Provides `profile_id`, `state_id`, `sim_time`, `mode: SimMode`, `current: ExtendedSimulationStatistics`, `min_sim_time`, `max_sim_time`, `series: TimelinePoint[]`, and `markers: TimelineEventMarker[]`.

### Frontend REST Client (`warehouse_sim/frontend/src/services/api.ts`)
- **`getTimeline(profileId, stateId?, maxPoints?)`** (`api.ts:264-280`): calls `GET /api/simulation/${encodeURIComponent(profileId)}/timeline` with optional `state_id` and `max_points`.
- **`getStatistics(profileId, options?: { stateId?: string; simTime?: number; maxPoints?: number })`** (`api.ts:425-443`, exported on `api.getStatistics` at `api.ts:459`):
  - Calls `GET /api/simulation/${encodeURIComponent(profileId)}/statistics`.
  - Explicitly checks `options?.simTime !== undefined && options?.simTime !== null` (`api.ts:433`) so `sim_time=0` serializes accurately.
  - Propagates `ApiError` on `404`/`409`/`422` (`api.test.ts:961`).

### Backend Routes, Schemas & Parity (`warehouse_sim/backend/routes.py`, `schemas.py`, `runtime.py`, `recorder.py`, `sim_service.py`)
- **`GET /api/simulation/{profile_id}/timeline`** (`routes.py:359-381`):
  - Query params: `state_id: Optional[UUID]`, `max_points: int = Query(default=500, ge=10, le=5000)`.
  - Delegates to `SimulationManager.get_timeline` (`sim_service.py:1526-1536`) -> `MovementRecorder.get_timeline_response` (`recorder.py:1716-1799`).
  - Downsamples `TelemetrySample` rows uniformly when `len(samples) > max_points`, always retaining `samples[-1]` (`recorder.py:1753-1757`), and populates all 7 extended fields on every `TimelinePoint` (`recorder.py:239-252, 1761-1776`).
  - Also returns `CHECKPOINT` markers from `uow.states.list_checkpoints(state_id)` (`recorder.py:1779-1787`).
- **`GET /api/simulation/{profile_id}/statistics`** (`routes.py:500-535`):
  - Query params: `state_id: Optional[UUID]`, `sim_time: Optional[float]`, `max_points: int = Query(default=500, ge=10, le=5000)`.
  - Rejects negative `sim_time < 0.0` with HTTP `422` (`routes.py:512-516`).
  - Calls `ProfileRunner.get_statistics` (`runtime.py:419-445`) -> `SimulationManager.get_extended_statistics` (`sim_service.py:1538-1572`), returning `SimulationStatisticsResponse` (`schemas.py:405-416`).
  - Sets `mode = "REPLAY"` when `sim_time is not None`, `"LIVE"` otherwise (`sim_service.py:1554`).
- **`WarehouseSnapshotPayload.extended_statistics`** (`recorder.py:234-236`):
  - Always populated by `MovementRecorder.reconstruct_snapshot_at` (`recorder.py:1182-1236, 1682-1710`) in both `LIVE` (via `_collect_extended_telemetry_metrics`) and `REPLAY` (via `latest_sample` or `MovementLog` fallback).
  - Transmitted over both REST `/state` and ~30 Hz WebSocket frames (`runtime.py:180-204, 231-233`, `websocket.py:52, 101-104`).
  - Verified live/replay/timeline parity in `test_api_branching_and_statistics.py:696-833` (`/statistics?sim_time=T` `current` matches `/state?sim_time=T` `extended_statistics` and the `TimelinePoint` at `T`).

### Zustand Store State (`warehouse_sim/frontend/src/store/useSimStore.ts`)
- **Already present**:
  - `activeProfileId`, `activeStateId`, `snapshot` (carries `extended_statistics` when present), `mode`, `replaySimTime`, `timelineData` (`useSimStore.ts:31-63, 140-172`).
  - `fetchTimeline(maxPoints?)` (`useSimStore.ts:125, 924-952`), `dataRevision` counter (`useSimStore.ts:62, 200`).
- **Missing (to add in Phase 4)**:
  - `useSimStore.ts` does **not** yet store `statistics: SimulationStatisticsResponse | null`, `isLoadingStatistics: boolean`, or expose `fetchStatistics` (nor clear `statistics` in `createStateSwitchPatch` at `useSimStore.ts:179-202`, `rewindToTime` at `useSimStore.ts:761-773`, or `reset` at `useSimStore.ts:264-273`).
  - Adding `statistics`, `isLoadingStatistics`, and `fetchStatistics(options?: { simTime?: number; maxPoints?: number })` with the exact stale-response guard (`activeProfileId === get().activeProfileId && activeStateId === get().activeStateId`) used by `fetchZoneDetail` and `fetchOrderTimeline` (`useSimStore.ts:954-999`) will integrate `api.getStatistics` cleanly.
  - **Testing impact note**: `App.test.tsx:130-170` calls `useSimStore.setState({...})` with explicit fields and action mocks; any new store state/actions (`statistics: null`, `isLoadingStatistics: false`, `fetchStatistics`) must have safe defaults in `initialState` and optional chaining (`fetchStatistics?.(...)`) or updated test fixtures where needed.

---

## 2. Routing, Navigation, Page Layout & Dark-Theme Integration

### Route Constants & Router Mounting
- **`warehouse_sim/frontend/src/constants/routes.ts`**:
  - Defines `ORDER_TIMELINE_PATH = '/orders'` (`routes.ts:12`) and `ZONE_ROUTES` (`routes.ts:14-55`).
  - Add `export const STATISTICS_PATH = '/statistics';` alongside `ORDER_TIMELINE_PATH`.
- **`warehouse_sim/frontend/src/App.tsx`**:
  - Renders `<ControlHeader />` (`App.tsx:60`), `<main id="canvas-framing" className="flex-1 relative flex flex-col bg-[#090D16] overflow-hidden border-r border-slate-800/80">` (`App.tsx:65-68`), `<aside id="entity-inspector-slot">` (`App.tsx:129-136`), and collapsible `<footer id="replay-timeline-slot"><ReplayTimeline /></footer>` (`App.tsx:139-147`).
  - Inside `<Routes>` (`App.tsx:113-124`), mount `<Route path={STATISTICS_PATH} element={<StatisticsPage />} />` before `<Route path="*" element={<Navigate to="/" replace />} />`.
  - Doing so automatically gives `/statistics` the top `ControlHeader` (profile/state/checkpoint selector, playback, Save Checkpoint) and the collapsible bottom `ReplayTimeline` scrubber/branching drawer.

### Navigation Strip (`warehouse_sim/frontend/src/components/ControlHeader.tsx`)
- `ControlHeader.tsx:498-555` renders `<nav aria-label="Primary Navigation" data-testid="primary-nav" className="px-4 py-1.5 border-t border-slate-800/80 bg-slate-950/60 flex flex-wrap items-center gap-1.5">`.
- Active/inactive styling uses `navLinkClass` (`ControlHeader.tsx:27-32`):
  - Active: `bg-sky-600/20 text-sky-300 border-sky-500/60 font-semibold`
  - Inactive: `text-slate-400 hover:text-slate-200 hover:bg-slate-800/70 border-transparent`
- Adding a `<NavLink to={STATISTICS_PATH} className={navLinkClass} title="Simulation Time-Series Statistics">` with a `lucide-react` icon (e.g., `BarChart3` or `LineChart`, `w-3.5 h-3.5`) and label `Statistics` right after `Order Timeline` (`ControlHeader.tsx:524-531`) and before the `ml-auto` `Timeline / Replay` toggle (`ControlHeader.tsx:533-554`) matches the existing nav design.
- Existing `ControlHeader.test.tsx:442-475` queries links individually by role/name (`Overview`, `ZONE_ROUTES`, `Order Timeline`), so adding `Statistics` will not break existing assertions and can be covered directly in `ControlHeader.test.tsx`.

### Page Layout & Dark-Theme Styling Conventions (`OrderTimelinePage.tsx`, `index.css`)
- **Viewport container** (`OrderTimelinePage.tsx:159-163`): `flex-1 flex flex-col overflow-y-auto bg-[#090D16] p-6`, centered `max-w-7xl w-full mx-auto flex flex-col gap-5`.
- **Top header bar** (`OrderTimelinePage.tsx:165-218`): `← Back to Overview` `<Link to="/" ...>`, icon + `h1` (`text-lg font-bold tracking-wide text-slate-100`), optional `REPLAY` status pill (`bg-violet-950/40 border-violet-500/40 text-violet-200` or `amber`), active `Sim Time` pill, and manual `Refresh` button.
- **Section cards** (`OrderTimelinePage.tsx:221, 284`): `rounded-lg border border-slate-800 bg-slate-900/70 p-4 shadow-sm`, section headings `text-xs font-semibold uppercase tracking-wider text-slate-400`.
- **Dark-theme palette** (`index.css:5-45`, `OrderTimelinePage.tsx`, `ReplayTimeline.tsx`):
  - Canvas/background: `#090D16`, `#0B1120`, `bg-slate-950/70`, `bg-slate-900/70`.
  - Borders: `border-slate-800`, `border-slate-700`.
  - Typography: `.font-metric` (`index.css:42-45`) or `font-mono` (`tabular-nums`) for numeric telemetry.
  - Accent colors: Sky (`#38bdf8`), Emerald (`#10b981` / `#34d399`), Amber (`#f59e0b`), Violet (`#a78bfa` / `#818cf8`), Rose (`#fb7185`), Teal (`#2dd4bf`).

### Overview Integration (`warehouse_sim/frontend/src/components/WarehouseMap.tsx`)
- `WarehouseMap.tsx:543-601` renders `<div data-testid="warehouse-status-hud" className="absolute top-2 left-4 right-4 flex items-center justify-between pointer-events-none z-10 font-mono text-[11px]">` above the SVG scroll container (`pt-10` at `WarehouseMap.tsx:606`).
- Current HUD badges: `hud-profile-badge`, `hud-sim-time`, `hud-in-transit-count` on the left (`WarehouseMap.tsx:547-580`), and `hud-aggregation-status` on the right (`WarehouseMap.tsx:582-600`).
- **Clean Overview integration**: A compact, optional KPI summary strip or pill group on the HUD (or just below/alongside the right HUD slot, e.g., showing `HB Pallets`, `SCP Cases`, `Stations/TPOs` + a clickable `Stats` link to `/statistics` gated on `inRouter` via `useInRouterContext()` as done at `WarehouseMap.tsx:229, 716`) provides at-a-glance visibility on `/`, while the dedicated `/statistics` page delivers the full multi-chart time-series visualization.
- **Guardrail**: Many existing unit test fixtures (`WarehouseMap.test.tsx:13-70`, `App.test.tsx`, `OrderTimelinePage.test.tsx:13-60`) construct `WarehouseSnapshotPayload` *without* `extended_statistics` and sometimes mount `<WarehouseMap />` without a router; any Overview KPI summary must fall back gracefully (`snapshot.extended_statistics?.high_bay_pallets_total ?? snapshot.high_bay_zone.total_pallets`, `snapshot.extended_statistics?.scp_reserve_cases_total ?? snapshot.scp_reserve_zone.total_cases ?? 0`, etc.) and check `inRouter` before rendering `<Link>`.

---

## 3. Existing Visualization Patterns (Pure React + SVG, No Third-Party Libraries)

- **Zero third-party charting packages** (`warehouse_sim/frontend/package.json:15-21`): Dependencies are solely `lucide-react`, `react`, `react-dom`, `react-router-dom`, and `zustand`. All charts are pure React + SVG + Tailwind CSS.
- **Responsive SVG Sparkline & Coordinates** (`ReplayTimeline.tsx:243-359, 835-990`):
  - Uses `<svg viewBox="0 0 1000 100" preserveAspectRatio="none">` (`ReplayTimeline.tsx:837-840`) with normalized `toX(t)` / `toY(v)` memoized math and `<defs><linearGradient>` area fills (`ReplayTimeline.tsx:844-877`).
  - **Refinement for multi-axis Statistics charts**: Using `preserveAspectRatio="none"` stretches text and circles inside SVG. Using either:
    1. `vectorEffect="non-scaling-stroke"` on SVG `<path>`/`<line>` inside `preserveAspectRatio="none"` while rendering Y-axis tick labels and X-axis tick labels as crisp HTML overlays (matching `OrderTimelineChart.tsx:136-168`), **or**
    2. A fixed-height SVG `viewBox` with `preserveAspectRatio="none"` for the pure plot region (`lines`, `areas`, `crosshair`) surrounded by a flex/grid layout for HTML Y-axis labels (left), HTML X-axis ticks (bottom), and HTML floating tooltip,
    avoids SVG text distortion across all viewport widths and simplifies test assertions (`getByText` on axis labels, crisp hover dots via HTML or percentage-positioned markers).
- **Continuous Time Axis Bounds & Nice Ticks** (`utils/orderTimeline.ts:79-201`):
  - `NICE_TICK_STEPS` (`[10, 30, 60, 120, 300, 600, 1800, 3600, 7200, 14400, 28800, 86400]`) + `SUB_MINUTE_STEPS` (`[1, 2, 5]`) and `selectAxisTicks` (`orderTimeline.ts:79-125`) pick up to ~8 clean timestamps.
  - `formatTimelineTime(seconds)` (`orderTimeline.ts:194-201`) formats `HH:MM:SS` safely for `<= 0` or non-finite inputs.
  - `timeToPercent(simTime, bounds)` (`orderTimeline.ts:227-237`) and `getTickTransform(pct)` (`OrderTimelineChart.tsx:30-34`) handle edge-aligned first/last tick labels (`translateX(0%)` / `translateX(-100%)`).
- **Current-Time Cursors & Event Markers**:
  - `OrderTimelineChart.tsx:188-198` draws a solid sky playhead (`bg-sky-400/85`) and dashed violet replay cursor (`border-dashed border-violet-400/85`).
  - `ReplayTimeline.tsx:904-988` draws checkpoint/bottleneck/PIO-wave markers (`#38bdf8` / `#fb7185` / `#34d399`), branch diamonds (`#818cf8`), and an amber playhead (`#f59e0b`). Clicking a point/marker computes `ratio = clamp((e.clientX - rect.left) / rect.width, 0, 1)` (`ReplayTimeline.tsx:352-359`) and calls `scrubToTime(targetTime)`.
- **Hover Tooltips & Interactive Filters**:
  - Existing charts (`OrderTimelineChart.tsx:366`, `ReplayTimeline.tsx:939`) only use native `title` tooltips.
  - For the Statistics charts, attach `onMouseMove` / `onMouseLeave` (and optional `onClick` to scrub in replay/timeline) on the plot surface: convert mouse `clientX` to `sim_time`, binary-search the nearest `TimelinePoint` in `series`, render a vertical crosshair + highlighted point indicators, and render a floating HTML tooltip card showing `formatTimelineTime(point.sim_time)` and exact values for all visible series (clamped/flipped near right edge so it does not overflow).
  - For legends and interactive item filters, follow `OrderTimelinePage.tsx:237-281` (`aria-pressed` toggle chips with color swatch, SKU label, current value, `All` / `Non-Zero` / `Top` / `Clear` quick actions).

---

## 4. Synchronization (LIVE WebSocket, REPLAY Scrubbing, State/Profile/Branch Switches) & Edge Cases

### Required 5 Metrics & Chart Grouping
The 5 persisted statistics (`SPEC.md:36-40`, `ROADMAP.md:8-13`, `ExtendedSimulationStatistics` in `warehouse.ts:238-246`) organize naturally into 3 cohesive panels (plus 5 summary KPI cards at the top):
1. **High Bay Reserve Pallets (Per Item & Total)**: `high_bay_pallets_total` + dynamic `high_bay_pallets_by_item[sku]` series, with interactive per-SKU filter pills and Total series toggle.
2. **SCP Picking Reserve Cases (Per Item & Total)**: `scp_reserve_cases_total` + dynamic `scp_reserve_cases_by_item[sku]` series, with interactive per-SKU filter pills and Total series toggle.
3. **Active Stations & Transport Orders (TPOs)**: `active_repacking_stations`, `active_picking_stations`, and `active_tpos` over time (integer-friendly Y-axis with interactive series toggles).

### LIVE WebSocket Updates & Auto-Refresh
- In `LIVE` mode, `SimWebSocketClient` pushes ~30 Hz `WarehouseSnapshotPayload` updates (`runtime.py:208`, `useSimStore.ts:423-466`) containing up-to-date `snapshot.extended_statistics`.
- Use `useSimAutoRefresh` (`hooks/useSimAutoRefresh.ts:27-134`) in `StatisticsPage` to fetch `fetchStatistics` (`GET /api/simulation/{profile_id}/statistics`) with:
  - `enabled: Boolean(activeProfileId)`
  - `scopeKey: "${activeProfileId ?? ''}|${activeStateId ?? ''}|${maxPoints}"`
  - `throttleMs: 750` (or `1000`) during `runStatus === 'RUNNING'`, and immediate refresh on mount, scope/state changes, `dataRevision` increments, `PAUSED`/`COMPLETED` transitions, `step`, `rewindToTime`, and `generateOrders`.
- **LIVE KPI readout freshness**: Display KPI summary cards using `snapshot?.extended_statistics` when in `LIVE` mode (which updates at 30 Hz from WS without waiting for the 750 ms HTTP refresh), falling back to `statistics?.current` if `snapshot.extended_statistics` is absent!

### REPLAY Mode Scrubbing Optimization & Parity
- Notice `useSimAutoRefresh.ts:100-103` immediately calls `onRefresh` on *every* `simTime` change whenever `mode === 'REPLAY'`. During `ReplayTimeline` playback (`setInterval(..., 100)` at `ReplayTimeline.tsx:224`), passing `replaySimTime` into `useSimAutoRefresh.simTime` would trigger 10 full `500`-point `/statistics` HTTP fetches per second!
- Instead:
  - Keep `useSimAutoRefresh` bound to `simTime: mode === 'REPLAY' ? null : snapshot?.sim_time` (or fetch `/statistics` once on mount / `scopeKey` / `dataRevision` / `mode` entry into `REPLAY` when `statistics` is null or stale).
  - Why this stays 100% accurate: `series` in `SimulationStatisticsResponse` spans the entire state history `[min_sim_time .. state.sim_time]` regardless of `sim_time` query param (`sim_service.py:1561-1564`), AND `useSimStore.scrubToTime(simTime)` (`useSimStore.ts:786-797`) already updates `snapshot` (via WS `scrub` in `websocket.py:91-108` or REST `getSimulationState`), whose `snapshot.extended_statistics` has verified exact parity with `/statistics?sim_time=T` (`test_api_branching_and_statistics.py:808`)!
  - Furthermore, if `snapshot.extended_statistics` is temporarily lagging an in-flight scrub or omitted in a test fixture, fall back to the nearest `TimelinePoint` at `effectiveReplayTime` (`replaySimTime ?? snapshot?.sim_time`) in `statistics?.series`.
  - Render a prominent vertical `REPLAY` marker at `effectiveReplayTime` across every chart synchronized with `ReplayTimeline`'s scrubber!

### State / Profile / Branch Switches
- `useSimStore.ts:179-202` (`createStateSwitchPatch`) runs on `loadProfile`, `createNewSavestate`, `branchFromCheckpoint`, `branchAtTime`, and WS `stateChanged` (`useSimStore.ts:432-445`), resetting `activeStateId`, `replaySimTime`, `timelineData`, and incrementing `dataRevision`.
- Clearing `statistics: null, isLoadingStatistics: false` in `createStateSwitchPatch`, `rewindToTime` (`useSimStore.ts:761-773`), and `reset` (`useSimStore.ts:264-273`), and scoping `useSimAutoRefresh` by `${activeProfileId ?? ''}|${activeStateId ?? ''}` + `dataRevision`, ensures the Statistics view clears stale charts and immediately re-fetches `/statistics` for the newly activated profile/state/branch.

### Edge Cases to Handle Explicitly
1. **Empty `series` (`series.length === 0`)**: Occurs on legacy states without `TelemetrySample` rows (`recorder.py:1746-1749`). Guard `Math.min`/`Math.max` against empty arrays, render an explicit empty-chart state, and still display KPI cards from `statistics?.current ?? snapshot?.extended_statistics`.
2. **Single-point `t = 0` genesis state (`series.length === 1`, `min_sim_time === max_sim_time === 0`)**: Verified in `bootstrap.py:443` and `engine.py:1302`. Guard `timeSpan = Math.max(maxTime - minTime, 1)` so `xScale` never divides by zero (`NaN`), and render explicit `<circle>` point markers when `series.length === 1` (since a single-point SVG `M x y` path has zero length).
3. **All-zero Y values (`maxY === 0`, e.g., `default_warehouse_zero_reserve.yaml` or idle stations/TPOs)**: Clamp Y-axis max to `Math.max(rawMax, 1)` (with integer tick steps for discrete counts like pallets, cases, stations, TPOs) so Y-ticks never collapse or render `0.25`/`0.5` fractional ticks.
4. **Dynamic SKU/item keys (`high_bay_pallets_by_item`, `scp_reserve_cases_by_item`)**:
   - `default_warehouse.yaml` & `default_warehouse_zero_reserve.yaml` define **8 SKUs** (`SKU-1001..SKU-3002`); `high_throughput_warehouse.yaml` defines **18 SKUs** (`SKU-HT-101..SKU-HT-306`), and tests use arbitrary keys (`SKU-001`, etc.).
   - Collect the sorted union of SKU keys across `current` and every `TimelinePoint` in `series` (treating missing/undefined keys at any point as `0`, and handling optional `TimelinePoint` extended fields with `?? 0` / `?? {}`).
   - Assign deterministic palette colors by sorted SKU index and reconcile/reset SKU filter state when `activeStateId` or the SKU set changes (with a responsive scrollable/wrap filter pill bar that works cleanly at both 8 and 18+ SKUs, e.g. quick `All`, `Non-Zero`, `Top 5`, `Clear` presets or multi-select toggle pills).
5. **`sim_time` playhead ahead of last `TelemetrySample`**: Use `domainMax = Math.max(statistics?.max_sim_time ?? 0, activePlayheadTime, domainMin + 1)` (matching `ReplayTimeline.tsx:183-187`) so live/replay cursors always stay inside `[0, plotWidth]`.

---

## 5. Verification Strategy for Milestone v7.0

### Backend `pytest` Suites (`warehouse_sim/.venv/bin/pytest`)
- **Workspace rule (`AGENTS.md`)**: Running the entire `warehouse_sim/tests/` directory (27 files) takes **>15 minutes**. Never poll background tasks (`manage_task(Action="status")`) or kill prematurely; execute in background and await automatic completion notification.
- **Targeted Milestone v7.0 & Digital Twin suites** (16 files; completed in ~3 minutes in Phase 2 verification `.gsd/phases/2/VERIFICATION.md:69-77`):
  - Core v7.0 statistics, branching, schemas & API:
    - `warehouse_sim/tests/test_extended_statistics.py`
    - `warehouse_sim/tests/test_branching_checkpoints.py`
    - `warehouse_sim/tests/test_sim_service_recorder.py`
    - `warehouse_sim/tests/test_sim_service_branching.py`
    - `warehouse_sim/tests/test_backend_schemas.py`
    - `warehouse_sim/tests/test_api_branching_and_statistics.py`
  - Existing Digital Twin REST, WS, PIO, recorder, and E2E suites:
    - `warehouse_sim/tests/test_api_routes.py`
    - `warehouse_sim/tests/test_api_websocket.py`
    - `warehouse_sim/tests/test_api_pio_orders.py`
    - `warehouse_sim/tests/test_e2e_digital_twin.py`
    - `warehouse_sim/tests/test_recorder.py`
    - `warehouse_sim/tests/test_sim_service.py`
    - `warehouse_sim/tests/test_sim_service_pio_config.py`
    - `warehouse_sim/tests/test_state_repository.py`
    - `warehouse_sim/tests/test_engine_recorder_integration.py`
    - `warehouse_sim/tests/test_replay_models.py`
- **Final full backend verification**: `warehouse_sim/.venv/bin/pytest warehouse_sim/tests -v` (background execution, await completion notification).

### Frontend Verification (`warehouse_sim/frontend/package.json:12`)
- **`npm --prefix warehouse_sim/frontend run verify`**: runs `tsc --noEmit && vitest run && vite build`.
  - Strict TypeScript (`tsconfig.json:18-21`: `strict: true`, `noUnusedLocals: true`, `noUnusedParameters: true`).
  - Existing `21` Vitest test files (`289` tests as of Phase 3) plus new Phase 4 tests covering statistics chart math/edge cases, `StatisticsPage`, `useSimStore.fetchStatistics`, `ControlHeader` nav, `WarehouseMap` KPI summary (if added), and `App` `/statistics` route + state/branch/replay flows.
  - Production `vite build` bundle check.

### Live FastAPI + Frontend Smoke Checks (Strict DB Guard)
- **CRITICAL DB GUARD**: `warehouse_sim/backend/main.py:66` creates `app = create_app()` with `db_url=None`, which via `normalize_db_url(None)` (`sim_service.py:263-267`) opens `warehouse_sim/src/data/warehouse_sim.db` (`warehouse_sim/src/data/` holds the live 50 MB DB + pre-existing modified `.db-shm`/`.db-wal` shown in `git status -s warehouse_sim/src/data/`). Running `./warehouse_sim/run.sh` (`run.sh:122`) or `uvicorn warehouse_sim.backend.main:app` directly **would mutate** `warehouse_sim/src/data/warehouse_sim.db*`.
- **Safe live smoke execution**:
  1. Start FastAPI in-process via `warehouse_sim/.venv/bin/python` calling `create_app(db_url=f"sqlite:///{tmp_dir}/smoke.db", config_dir=Path("warehouse_sim/config").resolve())` bound to `127.0.0.1:8000` (matching the Vite `/api` and `/ws` proxy target in `vite.config.ts:5-15`) alongside `npm --prefix warehouse_sim/frontend run preview -- --port 4173 --host 127.0.0.1` (or `dev --port 3000`), cleaning up both processes + `/tmp` DB on exit.
  2. Exercise end-to-end flows through the Vite proxy (`curl` / Python `urllib` + WebSocket smoke script, noting `playwright` is not globally installed in PATH):
     - `GET /api/health` -> `200`, `GET /api/profiles` -> includes `default_warehouse`, `default_warehouse_zero_reserve`, `high_throughput_warehouse`.
     - `POST /api/profiles/load` (`create_new: true`), `POST /api/simulation/default_warehouse/orders/generate`, `POST /api/simulation/default_warehouse/control` (`step` / `start` / `pause`), `POST /api/simulation/default_warehouse/checkpoints`, `POST /api/simulation/default_warehouse/checkpoints/{id}/branch`.
     - `GET /api/simulation/default_warehouse/statistics` (live) and `?sim_time=...` (replay) -> verify non-empty `series`, dynamic SKU maps, non-negative counts, and `mode == "REPLAY"` parity.
     - Serve built frontend SPA (`/` and `/statistics`) via Vite `preview` and verify proxied `/api/health` and `/api/simulation/default_warehouse/statistics` succeed.
  3. Confirm via `git status --short warehouse_sim/src/data/` that `warehouse_sim/src/data/warehouse_sim.db*` was untouched.

---

## Unknowns / Open Considerations
- **Browser headless runner availability**: `playwright` is not installed globally in `PATH`; live UI smoke checks without installing new dependencies can verify HTTP/WebSocket APIs + Vite proxy + built bundle serving via `curl`/Python, while DOM interactions/routing/SVG rendering are verified via Vitest + `@testing-library/react` + `jsdom`.
- **Overview KPI placement**: Adding an optional compact KPI strip in `WarehouseMap.tsx` (without breaking existing `WarehouseMap.test.tsx` HUD assertions or obscuring the `2188x700` SVG canvas) vs. keeping `WarehouseMap.tsx` untouched and surfacing a `Statistics` nav link in `ControlHeader.tsx` is a UX layout choice for the Phase 4 plan.
