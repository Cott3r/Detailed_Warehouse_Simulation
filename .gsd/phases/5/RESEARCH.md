# Phase 5 Research: Integration & End-to-End Verification

**Mode:** `research` | **Phase:** `5` | **Discovery Level:** `2`
**Target:** `.gsd/phases/5/RESEARCH.md`

---

## 1. Existing Test Suites, Commands & Coverage vs. Gaps (Milestone v3.0)

### 1.1 Verification Commands & Environment

| Layer | Command | Scope & Observed Notes | Source |
|---|---|---|---|
| **Backend (`pytest`)** | `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/...` | Full suite takes **> 15 minutes** (contains multi-hour stepped simulations such as `t=3600.0` in `test_e2e_determinism.py:124-160`). Run targeted suites interactively or run the full suite in background without polling. | `AGENTS.md:6-7`, `warehouse_sim/tests/test_e2e_determinism.py:47-160` |
| **Frontend Gate (`verify`)** | `npm --prefix warehouse_sim/frontend run verify` | Runs `tsc --noEmit && vitest run && vite build` inside `warehouse_sim/frontend/`. Note from Phase 3 summaries: running `npm --prefix warehouse_sim/frontend exec tsc -- --noEmit` from repo root fails to resolve `tsconfig.json`; use `run verify` or `-p warehouse_sim/frontend/tsconfig.json`. | `warehouse_sim/frontend/package.json:12`, `.gsd/phases/3/04-SUMMARY.md:45` |
| **Frontend Unit/UI (`vitest`)** | `npm --prefix warehouse_sim/frontend test` | Runs `vitest run` (`jsdom` environment with `src/test/setup.ts`). | `warehouse_sim/frontend/package.json:10`, `warehouse_sim/frontend/vite.config.ts:28-32` |
| **GSD Repo Validators** | `./scripts/validate-all.sh` | Validates GSD templates, workflows, skills, agents, and script encoding (not application tests). | `scripts/validate-all.sh:1-56` |

> **Worktree Environment Note:** In this isolated researcher worktree, gitignored directories `warehouse_sim/.venv/` and `warehouse_sim/frontend/node_modules/` are absent, and `/usr/bin/python3` lacks `pytest`; verification commands in `.gsd/phases/1-4/VERIFICATION.md` ran against `warehouse_sim/.venv/bin/pytest` and installed `node_modules` in the primary workspace.

---

### 1.2 Backend Test Inventory (`warehouse_sim/tests/` — 21 files, 236 `def test_` functions)

| File | `def test_` count | Milestone v3.0 / Core Coverage |
|---|---:|---|
| `test_config_schema.py` | 16 | `corridor_c_paths` defaults/overrides, `total_repacking_stations`, `default_warehouse.yaml` & `high_throughput_warehouse.yaml` validation (verified in `.gsd/phases/1/VERIFICATION.md:24-25`). |
| `test_replay_models.py` | 6 | `lane_index` field on `TransportOrder` & `MovementLog`; SQLite auto-migration (`ALTER TABLE ... ADD COLUMN lane_index`) (`.gsd/phases/1/VERIFICATION.md:26-27`). |
| `test_state_repository.py` | 8 | `lane_index` preservation in checkpoint cloning/restoration and `compute_state_digest` sensitivity (`.gsd/phases/1/VERIFICATION.md:28`). |
| `test_corridor_lanes.py` | 5 | Corridor B (`n`) & Corridor C (`m` & override) capacities, 1 LU/lane invariant, FIFO queuing (`WAITING_FOR_TRANSPORT`), snapshot reconstruction with `lane_index` & `get_corridor_queued_count` (`test_corridor_lanes.py:48-672`). |
| `test_simulation_engine.py` | 10 | Corridor B & C parallel lane allocation, queuing, and FIFO release on `TPO_ARRIVAL` (`test_simulation_engine.py:665-905`). |
| `test_engine_rewind_determinism.py` | 9 | `test_corridor_parallel_lanes_cross_speed_determinism` (`1.0x` vs `10,000.0x` digest parity) and `test_corridor_queuing_checkpoint_and_rewind` (`.py:324-584`). |
| `test_recorder.py` | 14 | `lane_index` recording & rewind pruning, `get_corridor_queued_count`, `lane_count` on Corridors B/C (`None` on A/D), `queued_lus` FIFO ordering, `related_order_number`, and 50-item high-speed cap (`< 64 KB` payload) (`test_recorder.py:764-1265`). |
| `test_backend_schemas.py` | 28 | `CorridorTelemetry` (`lane_count`, `queued_count`, `queued_lus`), `InTransitLU.lane_index`, `ZoneDetailResponse`, `OrderTimelineResponse` schemas (`.gsd/phases/2/VERIFICATION.md:16,26`). |
| `test_api_routes.py` | 18 | `GET /zones/{zone_id}` (all 5 zones, aliases, 404/422, `?sim_time=` replay, active Zone 2/4 stations), `GET /orders/timeline` (stage spans, `?stage=`, pagination, 404) (`test_api_routes.py:283-562`). |
| `test_api_websocket.py` | 7 | WS connect, `1008` close on unknown profile, `set_speed`, `step`, `scrub`, `live`, invalid payload error, `10,000x` cadence (`20–35 fps`) (`test_api_websocket.py:26-175`). |
| `test_e2e_digital_twin.py` | 5 | v2.0 E2E suite: `10,000x` streaming, order generation + `/timeline`, historical scrubbing, entity inspection (`STATION`/`ZONE`/`LU`/`PIO` + 404), deterministic rewind (`test_e2e_digital_twin.py:33-287`). |
| `test_e2e_determinism.py` | 4 | Multi-profile DB isolation (`default` + `high_throughput`), `10x` vs `10,000x` at `t=3600s`, rewind & genesis determinism (`test_e2e_determinism.py:31-279`). |
| Other core/service/CLI suites (`test_cli.py`: 13, `test_models.py`: 6, `test_pio_generator.py`: 12, `test_engine_recorder_integration.py`: 7, `test_sim_service.py`: 35, `test_sim_service_recorder.py`: 6, `test_simulation_bootstrap.py`: 4, `test_simulation_clock.py`: 7, `test_simulation_scheduler.py`: 16) | 106 | Core domain models, PIO generator, bootstrap (incl. `high_throughput_warehouse`), clock, scheduler, CLI, and `SimulationManager` service/recorder integration. |

---

### 1.3 Frontend Test Inventory (`warehouse_sim/frontend/src/` — 17 files, 185 test cases verified in Phase 4)

| File | Static `it/test` lines | Milestone v3.0 / Core Coverage |
|---|---:|---|
| `src/__tests__/App.test.tsx` | 13 (`18` w/ `it.each`) | All 7 routes (`/`, 5 `/zones/*`, `/orders`), `*` redirect, header/back navigation, `EntityInspector` + `OrderGeneratorModal` persistence across `/zones/high-bay`, `/zones/repacking`, `/orders` (`App.test.tsx:159-619`). |
| `src/components/__tests__/WarehouseMap.test.tsx` | 10 (`15` w/ `it.each`) | `2188x700` `viewBox`, omission of individual station/SKU/LU tokens in overview, multi-lane Corridors B/C + queue badge, station-count fallback `lane_count`, router & non-router zone navigation (`WarehouseMap.test.tsx:318-528`). |
| `src/components/__tests__/TransitCorridor.test.tsx` | 10 | Multi-lane tracks (`3`, `15`, `25` lanes within SVG bounds), `lane_index` placement/clamping/fallback, high-speed parallel cyan streams + flow pill, `corridor-queue-badge` (`TransitCorridor.test.tsx:108-530`). |
| `src/components/__tests__/ZoneCard.test.tsx` | 14 | Concise operational summaries on Zones 1–5 and exported helper preservation (`.gsd/phases/3/VERIFICATION.md:28-29`). |
| `src/components/zone-detail/__tests__/ZoneDetailViews.test.tsx` | 10 (`13` w/ `it.each`) | Specialized Zone 1–5 views, edge cases (`0.0` volume, Zone 3 health levels & `max_trays === 0`, Zone 4 `customer_number: null`), `ZoneQueuePanel` (`queued_lus` + high-speed notice + TPO/Order click) (`ZoneDetailViews.test.tsx:125-700`). |
| `src/pages/__tests__/ZoneDetailPage.test.tsx` | 9 | All 5 zone detail views, Zone 3 distinct SKU count from `metrics.sku_tray_counts`, `activeStateId` switch, `REPLAY` `sim_time`, `PAUSED` step & `dataRevision` refresh, manual refresh (`ZoneDetailPage.test.tsx:451-630`). |
| `src/pages/__tests__/OrderTimelinePage.test.tsx` | 8 | Continuous `sim_time` stage bars, SLA markers, playhead, direct-from-reserve & `BLOCKED` orders, `t=0`/empty NaN safety, stage/status/search/zoom filters, pagination (`limit=1000`), `dataRevision` refresh, `REPLAY` notice (`OrderTimelinePage.test.tsx:339-660`). |
| `src/utils/__tests__/orderTimeline.test.ts` | 14 | Continuous `sim_time` bounds, tick spacing, min-width segments, search filtering (`.gsd/phases/4/VERIFICATION.md:18`). |
| `src/hooks/__tests__/useSimAutoRefresh.test.ts` | 5 | Initial fetch, `scopeKey`/`dataRevision`/paused transitions, throttled `RUNNING` updates (`.gsd/phases/4/VERIFICATION.md:17`). |
| `src/store/__tests__/useSimStore.test.ts` | 17 | `dataRevision` bumps, `REPLAY` `selectEntity(..., replaySimTime)`, `fetchZoneDetail`, `fetchOrderTimeline`, stale-state resets on `loadProfile`/`reset` (`.gsd/phases/3/VERIFICATION.md:19`, `.gsd/phases/4/VERIFICATION.md:16`). |
| `src/services/__tests__/api.test.ts` | 12 | `getZoneDetail` & `getOrderTimeline` URI/query encoding + existing REST endpoints (`.gsd/phases/3/VERIFICATION.md:18`). |
| `src/types/__tests__/warehouse.test.ts` | 7 | TS contract checks for `InTransitLU.lane_index`, `QueuedLU`, `CorridorTelemetry`, `ZoneDetailResponse`, `OrderTimelineResponse` (`warehouse.test.ts:283-410`). |
| Legacy/Core UI tests (`ControlHeader.test.tsx`: 12, `EntityInspector.test.tsx`: 7, `OrderGeneratorModal.test.tsx`: 6, `ReplayTimeline.test.tsx`: 12, `websocket.test.ts`: 6) | 43 | Nav bar (`ControlHeader`), inspector (`LU`/`STATION` in `EntityInspector.test.tsx`), modal, replay scrubber, WS client. |

---

### 1.4 Coverage Gaps Remaining for Milestone v3.0

1. **`test_e2e_digital_twin.py` only tests v2.0 flows on `default_warehouse`:**
   - **No v3.0 corridor lane/queue assertions in E2E:** Neither `test_e2e_digital_twin.py` nor `test_api_websocket.py` validates `lane_count` (`3` for Corridor B, `2` for Corridor C in `default_warehouse`; `11` / `10` in `high_throughput_warehouse`), `queued_count`, `queued_lus`, or `lane_index` bounds/uniqueness (`0 <= lane_index < lane_count`, max 1 LU per lane) on live WebSocket frames or REST `/state` (`test_e2e_digital_twin.py:33-287`, `test_api_websocket.py:26-175`).
   - **No v3.0 `/zones/{zone_id}` or `/orders/timeline` coverage in `test_e2e_digital_twin.py`:** Full-lifecycle progression (`PLANNED -> REPACKING -> PICKING -> SHIPPING -> SHIPPED`), `/zones/{zone_id}` uncapped inventory & queue parity with `/state`, and `/orders/timeline` updates across `step` -> `generate` -> `rewind` are not tested in `test_e2e_digital_twin.py`.
   - **No `high_throughput_warehouse` API/WS/E2E coverage:** `high_throughput_warehouse` (`corridor_b_paths=11`, `corridor_c_paths=10`, 21 stations, 18 SKUs) is tested in schema/bootstrap/service/determinism tests, **not** in `test_api_routes.py`, `test_api_websocket.py`, or `test_e2e_digital_twin.py`.
2. **Engine Corridor C rewind & `TPO` entity inspection gaps:**
   - `test_corridor_queuing_checkpoint_and_rewind` (`test_engine_rewind_determinism.py:445-584`) only exercises **Corridor B** queuing during rewind, not **Corridor C** queuing during rewind (nor concurrent Corridors B & C queuing + `MovementLog` pruning).
   - `test_e2e_digital_twin.py:165-235` tests `STATION`, `ZONE`, `LU`, `PIO` inspection, but does **not** test `TPO` (`QueuedLU.tpo_id` or `in_transit_tpo_id`) or `RPO` inspection via `GET /entities/{entity_id}` (note: `test_api_routes.py:521-541` only checks status `200` on `active_order_id`).
3. **Frontend gaps (unit/integration):**
   - `EntityInspector.test.tsx` only tests `LU` and `STATION` (`EntityInspector.test.tsx:65-250`); `TPO`, `RPO`, `PIO`, and `ZONE` rendering paths in `EntityInspector.tsx` have **no unit tests** in `EntityInspector.test.tsx`.
   - `App.test.tsx` tests `EntityInspector` drill-down on `/zones/high-bay`, `/zones/repacking`, and `/orders` (`App.test.tsx:348-619`), but does not test clicking `ZoneCard` on `/` to navigate to `/zones/*` and inspecting entities across `/zones/picking-reserve`, `/zones/picking`, `/zones/shipping-buffer`, or clicking an in-transit LU on `TransitCorridor` inside `App`.
   - Frontend tests mock `api` and `SimWebSocketClient`; there is **no automated live FastAPI + built/dev Vite integration or real browser E2E test** yet.

---

## 2. Full-Stack / End-to-End Verification Patterns & Tooling in Repo

1. **In-Process Full-Stack API + WS Pattern (`TestClient`):**
   - `warehouse_sim/tests/test_e2e_digital_twin.py:24-30`, `test_api_routes.py`, and `test_api_websocket.py` instantiate `create_app(db_url=f"sqlite:///{tmp_path / '...'}")` with Starlette `TestClient(app)` to exercise FastAPI REST + WebSocket + `RunnerRegistry` + `SimulationManager` + `SCPEngine` + `MovementRecorder` + SQLite end-to-end without polluting `warehouse_sim/src/data/warehouse_sim.db`.
2. **Backend + Vite Dev/Preview Integration Wiring:**
   - `warehouse_sim/backend/main.py:17-66` exposes `create_app()` and module-level `app` with CORS allowing `localhost`/`127.0.0.1` ports (`3000`, `5173`, regex `^https?://(localhost|127\.0\.0\.1)(:\d+)?$`) and `GET /api/health` (`{"status": "ok", "version": "2.0.0"}`).
   - `warehouse_sim/frontend/vite.config.ts:13-26` configures Vite (`port: 3000`, or `npm run preview` for built `dist/`) proxying `/api` -> `http://127.0.0.1:8000` and `/ws` -> `ws://127.0.0.1:8000` (`ws: true`).
   - `warehouse_sim/frontend/src/services/websocket.ts:30-49` resolves WS URLs via `window.location.host` (or `VITE_WS_BASE_URL`), so serving frontend via Vite (`dev` or `preview`) with proxy to `uvicorn warehouse_sim.backend.main:app --port 8000` connects REST & WebSockets seamlessly.
3. **Browser / Playwright Tooling Status:**
   - **No Playwright or browser E2E suite exists** in the repo (`warehouse_sim/requirements.txt:1-12`, `warehouse_sim/frontend/package.json:15-35`).
   - System has `/usr/bin/google-chrome` and `/home/gsoc-thomas/.nvm/versions/node/v22.23.1/bin/npx` installed.
   - `uvicorn` and `httpx` and `websockets` are declared in `warehouse_sim/requirements.txt:8-11`, allowing a live HTTP/WS server (`uvicorn`) + Vite (`preview`/`dev`) smoke test, and optionally headless browser verification via `npx playwright` / Chrome if desired (or live `uvicorn` + HTTP/WS client + frontend `verify` gate).

---

## 3. Cross-Layer Edge Cases & Mismatches Found Across Phases 1–4

1. **High-Speed Aggregation Cap Mismatch (`test_e2e_digital_twin.py:67` vs `recorder.py:1342`):**
   - `MovementRecorder.reconstruct_snapshot_at` caps `in_transit_lus` at **`50`** in high-speed mode (`recorder.py:1342`: `if high_speed_aggregation and len(in_transit_list) > 50: in_transit_list = in_transit_list[:50]`), verified by `test_recorder.py:813,1260`.
   - However, `test_e2e_digital_twin.py:67` still asserts `assert len(transit_lus) <= 10, f"Corridor {cid} exceeded token cap of 10 in high speed"`. Under `high_throughput_warehouse` (which has 11 Corridor B lanes and 10 Corridor C lanes) or heavy `default_warehouse` bursts at `>= 1000x`, >10 LUs can be in transit simultaneously and trip this stale `<= 10` assertion even though `recorder.py` intentionally allows up to `50`.
2. **`Station` `order_lineage` Display Key Mismatch (`backend/runtime.py:488-508` vs `EntityInspector.tsx:765-830`):**
   - When inspecting a busy `STATION`, `backend/runtime.py:490-508` sets `order_lineage = {"order_type": "RPO", "order_id": str(rpo.id), "rpo_number": rpo.rpo_number, ...}` (or `"pio_number": pio.pio_number`) — it does **not** set `"order_number"` or `"active_order_id"`.
   - In `EntityInspector.tsx:778`, the card reads `lineage?.order_number || lineage?.order_id`, so it displays the raw UUID `order_id` instead of `rpo_number`/`pio_number` (though clicking `Inspect` works because it calls `selectEntity(lineage.order_id, lineage.order_type)`). Meanwhile `EntityInspector.test.tsx:168-174` tests mock keys `active_order_id` / `active_order_number` / `active_order_type` (`EntityInspector.tsx:798-830`) that `backend/runtime.py` does not emit.
3. **`TPO` `general_info` omits `lane_index` (`backend/runtime.py:697-718`):**
   - `TPO` inspection puts `tpo_number`, `lu_barcode`, `source_zone`, `target_zone`, `priority`, `transit_duration_s`, `release_time`, `start_time`, `arrival_time`, `related_rpo_id`, `related_pio_id` in `general_info`; `lane_index` is only present in `raw_data` (`tpo_obj.model_dump(mode="json")`), not in `general_info`.
4. **Live WS vs. Replay / REST Parity Subtlety (`recorder.py:1253-1276` & `websocket.py:45-107`):**
   - `SimService.get_snapshot(mode="LIVE")` returns `_cached_snapshot` if non-null (`sim_service.py:904-906`), which is refreshed by `step`/`pause`/`resume`/`rewind`/`save_state`/`trigger_pio_batch` (`sim_service.py:499-871,1893-1910`). Note `set_speed` (`sim_service.py:739-744`) only does `_cached_snapshot.model_copy(update={"speed_multiplier": ...})` rather than calling `reconstruct_snapshot_at` — so crossing the `1000.0x` threshold via `set_speed` while paused would **not** toggle `high_speed_aggregation_active` / `queued_lus` suppression in `_cached_snapshot` until the next `step` or cache-bypassing reconstruction!
   - `GET /state?sim_time=T` and WS `{"action": "scrub", "sim_time": T}` both call `reconstruct_snapshot_at(..., mode="REPLAY")`, where `high_speed_aggregation` is `False` (`recorder.py:1276`) and queued TPOs are reconstructed from `(release_time <= T and (start_time is None or start_time > T))` (`recorder.py:1267-1274`) — **wait:** because `start_time` is mutable on `TransportOrder` (overwritten when dispatched) and `status == WAITING_FOR_TRANSPORT` is only checked in `is_live_queue` (`mode == "LIVE" or T >= state.sim_time`, `recorder.py:1253,1263-1274`), historical `REPLAY` at `T < state.sim_time` accurately reconstructs past queue depth even for TPOs that later transitioned to `IN_PROGRESS`/`COMPLETED`, whereas `REWIND` resets `TransportOrder` rows from checkpoint and prunes `MovementLog`.
   - `GET /api/simulation/{profile_id}/orders/timeline` (`backend/routes.py:316-346`, `sim_service.py:1415-1440`) does **not** accept `sim_time`; it always reads the active `SimulationState` (`st.sim_time`). `OrderTimelinePage.tsx:107,249-256` displays a Replay notice while still querying live state.
5. **Cross-Route `EntityInspector` State Across Profile Load / Rewind (`useSimStore.ts:139-167,375-400`):**
   - `loadProfile` clears `zoneDetail` and `orderTimeline` and increments `dataRevision` (`useSimStore.ts:152-156`), and `rewindToTime` increments `dataRevision` (`useSimStore.ts:388`), **neither** clears `selectedEntityId` / `selectedEntityDetail` (only `reset()` or `clearSelectedEntity()` does). If an entity from an old profile or pruned future timestamp remains open in `EntityInspector` across `loadProfile` or `rewindToTime`, it stays displayed until dismissed or re-selected.
6. **Overview `WarehouseMap` Fallback `lane_count` (`WarehouseMap.tsx:445-467`):**
   - If `snapshot.corridors` omits `CORRIDOR_C`, `WarehouseMap.tsx:466` falls back to `picking_stations.length`, whereas backend `corridor_c_paths` can be overridden independently of `picking_robot.count` (`config_schema.py`, `recorder.py:1226-1233`). In normal operation `recorder.py:1346-1352,1402` always populates `CORRIDOR_B` and `CORRIDOR_C` with exact `lane_count`.

---

## 4. Recommended Phase 5 Verification Strategy

1. **Keep Full `pytest` Runtime Constraint in Mind (`AGENTS.md`):**
   - Author targeted, fast v3.0 integration/E2E tests (e.g., expanding `test_e2e_digital_twin.py`, `test_api_routes.py`, `test_api_websocket.py`, `test_engine_rewind_determinism.py`) that run in `< 30–60s` for iterative verification, and schedule the full `warehouse_sim/.venv/bin/pytest` suite (`> 15 min`) as a single background verification gate without polling.
2. **Close Cross-Layer Automated Test Gaps:**
   - Update `test_e2e_digital_twin.py` (fix stale `<= 10` high-speed cap check vs `50`, add `high_throughput_warehouse` E2E coverage, assert WS + REST `/state` parity on `lane_count`, `lane_index`, `queued_count`, `queued_lus`, verify `/zones/{zone_id}` across all 5 zones + replay + queue parity, verify `/orders/timeline` across full `PLANNED -> SHIPPED` lifecycle & rewind, and verify `TPO`/`RPO` `EntityInspector` endpoints).
   - Add Corridor C rewind determinism test to `test_engine_rewind_determinism.py`.
   - Add `EntityInspector.test.tsx` coverage for `TPO`, `RPO`, `PIO`, `ZONE` (and verify `STATION` `order_lineage` keys).
   - Fix any verified small cross-layer defects discovered (e.g., `set_speed` crossing `1000x` cache staleness or `EntityInspector` `STATION` `order_number` fallback, if in Phase 5 scope).
3. **Live Full-Stack Smoke Test (`uvicorn` + Vite + Browser/Client):**
   - Start `uvicorn warehouse_sim.backend.main:app` + `vite` (`dev` or `preview` on built `dist/`) and verify live REST + WebSocket + built UI routes (`/`, all 5 `/zones/*`, `/orders`, `EntityInspector`, `OrderGeneratorModal`) end-to-end against real backend responses.
