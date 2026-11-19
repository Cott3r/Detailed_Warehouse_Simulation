---
phase: 4
plan: 4
wave: 1
depends_on: []
files_modified:
  - Documentation/06_Historical_Replay_and_FastAPI_Backend.md
  - Documentation/07_React_Frontend_and_Visualization.md
  - warehouse_sim/README.md
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "Documentation/06_Historical_Replay_and_FastAPI_Backend.md documents ExactOrderLineSchema, ExactOrderSpecSchema, AvailableCatalogItemSchema, TargetCubatureSummarySchema, PIOConfigResponse, UpdatePIOConfigRequest, extended GenerateOrdersRequest, GET/PUT /api/simulation/{profile_id}/orders/config, extended POST /orders/generate, 404/422 mappings, and WebSocket snapshot broadcasts while PAUSED/INITIALIZED."
    - "Documentation/07_React_Frontend_and_Visualization.md documents Phase 3 TypeScript types, api.getOrdersConfig()/updateOrdersConfig() + FastAPI array-422 parsing, useSimStore ordersConfig/orderModalTab/fetchOrdersConfig/updateOrdersConfig, utils/orderBuilder.ts, ExactOrdersEditor, AutoWaveConfigPanel, ControlHeader Auto-Wave controls, and OrderGeneratorModal Manual/Auto tabs."
    - "warehouse_sim/README.md provides a clear, accurate quick-start guide covering ./warehouse_sim/run.sh commands, YAML profile configuration (statistical, exact_repeat, exact_queue), REST/WS endpoints, and verification commands."
  artifacts:
    - "Documentation/06_Historical_Replay_and_FastAPI_Backend.md updated with v5.0 FastAPI backend contracts and backend/ module paths"
    - "Documentation/07_React_Frontend_and_Visualization.md updated with v5.0 frontend types, store, components, and utilities"
    - "warehouse_sim/README.md created as a practical package quick-start guide"
  key_links:
    - "Documentation/06 matches warehouse_sim/backend/{schemas.py,routes.py,runtime.py} and Documentation/07 matches warehouse_sim/frontend/src/"
    - "warehouse_sim/README.md aligns with warehouse_sim/run.sh and Documentation/"
---

# Plan 4.4: Backend API, React Frontend & Package README Documentation (`Documentation/06`, `07`, `warehouse_sim/README.md`)

## Objective
Update `Documentation/06_Historical_Replay_and_FastAPI_Backend.md` and `Documentation/07_React_Frontend_and_Visualization.md` to match the Phase 2 FastAPI backend and Phase 3 React UI implementations, and create a concise, developer-ready `warehouse_sim/README.md`.

Purpose: Ensure operators, thesis reviewers, and future maintainers have exact wire schemas, endpoint behaviors, UI component workflows, and `run.sh`/YAML quick-start instructions matching the implemented `v5.0` codebase.
Output: Updated `Documentation/06_Historical_Replay_and_FastAPI_Backend.md`, updated `Documentation/07_React_Frontend_and_Visualization.md`, and new `warehouse_sim/README.md`.

## Context
Load these files for context:
- `.gsd/phases/4/RESEARCH.md`
- `Documentation/06_Historical_Replay_and_FastAPI_Backend.md`
- `Documentation/07_React_Frontend_and_Visualization.md`
- `warehouse_sim/run.sh`
- `warehouse_sim/backend/schemas.py`
- `warehouse_sim/backend/routes.py`
- `warehouse_sim/backend/runtime.py`
- `warehouse_sim/frontend/src/types/warehouse.ts`
- `warehouse_sim/frontend/src/services/api.ts`
- `warehouse_sim/frontend/src/store/useSimStore.ts`
- `warehouse_sim/frontend/src/components/ControlHeader.tsx`
- `warehouse_sim/frontend/src/components/OrderGeneratorModal.tsx`

## Tasks

<task type="auto">
  <name>Update Documentation/06_Historical_Replay_and_FastAPI_Backend.md with v5.0 backend schemas, endpoints, and WS broadcast behavior</name>
  <files>
    Documentation/06_Historical_Replay_and_FastAPI_Backend.md
  </files>
  <action>
    Update `Documentation/06_Historical_Replay_and_FastAPI_Backend.md` to reflect `warehouse_sim/backend/` paths and all Phase 2 `v5.0` REST/WebSocket contracts while preserving all existing `MovementRecorder`, corridor, zone, and `v3.0` details.

    Steps:
    1. Update module paths in Section 2 & headings from `src/api/*` to `warehouse_sim/backend/` (`main.py`, `routes.py`, `runtime.py`, `schemas.py`, `websocket.py`) while noting `RunnerRegistry` and `ProfileRunner` in `runtime.py`.
    2. Add all Phase 2 Pydantic schemas from `warehouse_sim/backend/schemas.py` (`lines 70-318`): `ExactOrderLineSchema`, `ExactOrderSpecSchema` (`to_core_spec()` / `from_core_spec()`), `AvailableCatalogItemSchema`, `TargetCubatureSummarySchema`, `PIOConfigResponse`, `UpdatePIOConfigRequest` (including `exclude_unset` partial patch semantics, nullable `auto_wave_batch_size` / `reset_exact_wave_cursor`, non-null rejection for other fields, and `reschedule_pending_wave`), and extended `GenerateOrdersRequest` (`count` optional, `mode: "statistical" | "exact"`, `strategy_name`, `sku_count_distribution`, `cases_per_item_distribution`, `planned_start_lead_time_s`, `staging_slack_time_s`, `exact_orders`, and `validate_generation_mode()`).
    3. Update the REST API table (Section 3) to include:
       - `GET /api/simulation/{profile_id}/orders/config` (`200 OK` `PIOConfigResponse`, `404 Not Found`)
       - `PUT /api/simulation/{profile_id}/orders/config` (`UpdatePIOConfigRequest` -> `200 OK` `PIOConfigResponse` with refreshed `snapshot`, `404 Not Found`, `422 Unprocessable Entity` for `DomainError` / `ConfigValidationError` / `UnknownPIOStrategyError` / `IncompatibleCubatureError` / `CubatureOverflowError` / `ValueError`)
       - Extended `POST /api/simulation/{profile_id}/orders/generate` (`GenerateOrdersRequest` -> `GenerateOrdersResponse`, `404`, `422`)
       - Also make sure `GET /api/simulation/{profile_id}/zones/{zone_id}` and `GET /api/simulation/{profile_id}/orders/timeline` (from `v3.0`) are noted if absent, and keep `WarehouseSnapshotPayload` / `CorridorTelemetry` accurate.
    4. Document `ProfileRunner.update_pio_config()` and `ProfileRunner.trigger_pio_batch()` executing under `self.lock` and calling `broadcast_snapshot(snapshot)` so `LIVE` WebSocket clients receive immediate `WarehouseSnapshotPayload` updates (including refreshed `hours_of_supply` and order counts) even when simulation `run_status` is `PAUSED` or `INITIALIZED`.

    AVOID: Dropping any `MovementLog`, `TelemetrySample`, `reconstruct_snapshot_at`, `progress` clamping, or `health_level` rules from `Documentation/06_Historical_Replay_and_FastAPI_Backend.md`.
  </action>
  <verify>
    warehouse_sim/.venv/bin/python -c "from pathlib import Path; d6 = Path('Documentation/06_Historical_Replay_and_FastAPI_Backend.md').read_text(); assert all(k in d6 for k in ['PIOConfigResponse', 'UpdatePIOConfigRequest', 'ExactOrderSpecSchema', '/orders/config', 'broadcast_snapshot', 'warehouse_sim/backend/']); print('DOC_06_OK')"
  </verify>
  <done>
    `Documentation/06_Historical_Replay_and_FastAPI_Backend.md` documents all `v5.0` REST schemas, routes, error mappings, and paused/initialized WebSocket broadcasts.
  </done>
</task>

<task type="auto">
  <name>Update Documentation/07_React_Frontend_and_Visualization.md for Phase 3 UI, store, API client, and order builders</name>
  <files>
    Documentation/07_React_Frontend_and_Visualization.md
  </files>
  <action>
    Update `Documentation/07_React_Frontend_and_Visualization.md` so its TypeScript contracts, Zustand store interface, API client docs, and component specifications match the Phase 3 implementation.

    Steps:
    1. In Section 2 & 3 (`types/warehouse.ts`): add `AutoGenerationMode`, `ManualOrderGenerationMode`, `SKUCountDistribution`, `CasesPerItemDistribution`, `QueueExhaustedBehavior`, `OrderModalTab`, `ExactOrderLineSpec`, `ExactOrderSpec`, `AvailableCatalogItem`, `TargetCubatureSummary`, `PIOConfigResponse`, `UpdatePIOConfigRequest`, and the updated `GenerateOrdersRequest` (`count?: number`, `mode`, `strategy_name`, distributions, lead/slack, `exact_orders`). (Also fix the pre-existing `quantity_cases: int;` typo in `InTransitLU` to `number` if present.)
    2. In `services/api.ts`: document `api.getOrdersConfig()`, `api.updateOrdersConfig()`, extended `api.generateOrders()`, and `formatValidationDetail()` formatting both string and FastAPI Pydantic validation array HTTP 422 `detail` payloads.
    3. In `store/useSimStore.ts`: update `SimStore` documentation to reflect `ordersConfig`, `isLoadingOrdersConfig`, `isUpdatingOrdersConfig`, `orderModalTab`, `fetchOrdersConfig()`, `updateOrdersConfig()`, `setOrderModalOpen(open, tab?)`, and automatic config synchronization on `loadProfile()`, `rewindToTime()`, `updateOrdersConfig()`, and `reset()` with stale-response sequence guards.
    4. Document new/updated UI modules:
       - `frontend/src/utils/orderBuilder.ts`: factories, sanitization (`sanitizeExactOrder`), duplicate-SKU aggregated cubature weight/volume/pallet-split calculation (`estimateOrderCubatureMetrics`), and client-side validation (`validateExactOrders`, `validateAutoWaveConfigDraft`).
       - `frontend/src/components/ControlHeader.tsx`: Auto-Wave status pill (`AUTO ON`/`OFF`, mode summary `Stat`/`Repeat`/`Queue N left`, `order_arrival_interval_s`, `Next HH:MM:SS` via `formatTimelineTime`), quick enable/disable toggle (redirecting unconfigured `exact_repeat`/`exact_queue` to `'auto'` tab), and guarded once-per-wave `fetchOrdersConfig()` refresh when `LIVE` `sim_time >= next_wave_sim_time`.
       - `frontend/src/components/OrderGeneratorModal.tsx`, `components/orders/ExactOrdersEditor.tsx`, and `components/orders/AutoWaveConfigPanel.tsx`: top-level `Manual Batch` (`Statistical` preserving 4-slider defaults + collapsible `Advanced Strategy & Timing` + `Load Active Config Defaults`, and `Exact Orders` via `ExactOrdersEditor`) and `Automatic Waves` (`AutoWaveConfigPanel` supporting `auto_generate_pios`, `order_arrival_interval_s` presets, `reschedule_pending_wave`, `statistical` wave settings + `auto_wave_batch_size`, `exact_repeat`, and `exact_queue` wave ordering/cursor badges/`queue_exhausted_behavior`/`reset_exact_wave_cursor`).

    AVOID: Removing existing color palette, `WarehouseMap`, `TransitCorridor`, `ZoneCard`, `ReplayTimeline`, or `EntityInspector` specifications.
  </action>
  <verify>
    warehouse_sim/.venv/bin/python -c "from pathlib import Path; d7 = Path('Documentation/07_React_Frontend_and_Visualization.md').read_text(); assert all(k in d7 for k in ['PIOConfigResponse', 'UpdatePIOConfigRequest', 'fetchOrdersConfig', 'updateOrdersConfig', 'ExactOrdersEditor', 'AutoWaveConfigPanel', 'orderBuilder.ts', 'orderModalTab']); print('DOC_07_OK')"
  </verify>
  <done>
    `Documentation/07_React_Frontend_and_Visualization.md` reflects every Phase 3 TypeScript type, API client helper, Zustand action, utility, and UI component.
  </done>
</task>

<task type="auto">
  <name>Create concise package quick-start guide in warehouse_sim/README.md</name>
  <files>
    warehouse_sim/README.md
  </files>
  <action>
    Create `warehouse_sim/README.md` as a practical operator & developer README linking to `../Documentation/README.md` for full architectural specs.

    Steps:
    1. Overview & Architecture Summary: brief description of `warehouse_sim` (continuous/discrete-event SCP Digital Twin with SQLite WAL persistence, `PCG64` determinism, FastAPI REST/WebSocket server, and React Digital Twin HMI).
    2. Quick Start via `./warehouse_sim/run.sh`:
       - Exact setup & launch commands matching `warehouse_sim/run.sh`: `./warehouse_sim/run.sh` (`ui`/`web`/`dev`), `backend`, `frontend`, `cli`, `demo` (`--demo-multi-state`), and `test [all|backend|frontend]`, plus env vars (`BACKEND_HOST`, `BACKEND_PORT`, `FRONTEND_HOST`, `FRONTEND_PORT`).
    3. Picking Order (PIO) Generation Modes (`v5.0`):
       - Summary + short YAML snippets for `statistical` (including `auto_wave_batch_size` and legacy `custom_options.auto_generate_pios`), `exact_repeat` (`exact_orders`), and `exact_queue` (`exact_wave_queue` + `queue_exhausted_behavior: stop | fallback_statistical`), plus live UI/API controls (`GET`/`PUT /api/simulation/{profile_id}/orders/config`, `POST /api/simulation/{profile_id}/orders/generate`).
    4. Verification Commands:
       - Exact commands from `.gsd/phases/4/RESEARCH.md`:
         - `warehouse_sim/.venv/bin/pytest warehouse_sim/tests -v` (noting >15 min full-suite runtime vs targeted test files)
         - `npm --prefix warehouse_sim/frontend run verify` (`tsc --noEmit && vitest run && vite build`)
         - `warehouse_sim/.venv/bin/python warehouse_sim/main.py --demo-multi-state --db sqlite:///:memory:`
    5. Links to `../Documentation/README.md` and `../Documentation/01`..`07`.

    AVOID: Inventing CLI flags, ports, or environment variables not present in `warehouse_sim/run.sh` or `warehouse_sim/main.py`.
  </action>
  <verify>
    warehouse_sim/.venv/bin/python -c "from pathlib import Path; rd = Path('warehouse_sim/README.md').read_text(); assert all(k in rd for k in ['./warehouse_sim/run.sh', 'exact_repeat', 'exact_queue', '/orders/config', 'npm --prefix warehouse_sim/frontend run verify', '--demo-multi-state']); print('WAREHOUSE_README_OK')"
  </verify>
  <done>
    `warehouse_sim/README.md` exists, accurately reflects `run.sh`, YAML profiles, `v5.0` endpoints/UI, and verification commands, and links cleanly to `../Documentation/`.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `Documentation/06_Historical_Replay_and_FastAPI_Backend.md` reflects `warehouse_sim/backend/` and all Phase 2 schemas, endpoints, errors, and WebSocket broadcasts.
- [ ] `Documentation/07_React_Frontend_and_Visualization.md` reflects all Phase 3 frontend types, API client, Zustand store, utilities, and UI components.
- [ ] `warehouse_sim/README.md` provides accurate setup, `run.sh`, YAML profile, API, and test commands.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] All documented paths, ports, and commands match actual files
