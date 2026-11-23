---
phase: 2
plan: 4
wave: 2
depends_on: ["01", "02"]
files_modified:
  - warehouse_sim/src/services/sim_service.py
  - warehouse_sim/backend/schemas.py
  - warehouse_sim/backend/runtime.py
  - warehouse_sim/backend/routes.py
  - warehouse_sim/tests/test_scalability_api.py
autonomous: true
gap_closure: false
must_haves:
  truths:
    - "`GET /simulation/{profile_id}/orders/config` returns a bounded 50-item catalog preview (`catalog_total_count=10000`, `catalog_is_truncated=True`, `< 32 KB` JSON) for >200-SKU catalogs while preserving full uncapped `available_items` (`catalog_is_truncated=False`) for 8-SKU and 18-SKU profiles"
    - "`GET /simulation/{profile_id}/catalog` supports fast case-insensitive substring `q`, optional `abc_class`, and `limit`/`offset` pagination across 10,000 SKUs"
    - "`GET /simulation/{profile_id}/zones/{zone_id}` auto-paginates when `total_lus > 1000` or `total_skus > 200` (defaulting to 100 LUs and 100 SKUs, `< 64 KB` JSON), exposes `search`/`sku_search`/`sku_filter`/`lu_type`/`limit`/`offset`, and preserves uncapped responses for 8-SKU (`140` LUs) and 18-SKU (`875` LUs)"
    - "`GET /simulation/{profile_id}/statistics` and `GET /simulation/{profile_id}/timeline` return bounded Top-N + requested `?skus=` breakdowns (`catalog_sku_count`, `hb_active_sku_count`, `scp_active_sku_count`, `is_truncated`) and reconstruct arbitrary historical SKU series via `MovementLog` at >100 SKUs"
    - "Running WebSocket `initial` and `tick` frames on the 10,000-SKU profile stay strictly `< 64 KB` (`< 65,536` bytes)"
  artifacts:
    - path: "warehouse_sim/src/services/sim_service.py"
      provides: "Bounded PIO config preview, catalog search service, paginated/searchable zone detail, and SKU-projected statistics/timeline"
      contains: "search_catalog"
    - path: "warehouse_sim/backend/schemas.py"
      provides: "CatalogSearchResponse and truncation/pagination fields on PIOConfigResponse, SimulationStatisticsResponse, ZoneDetailResponse"
      contains: "class CatalogSearchResponse"
    - path: "warehouse_sim/backend/routes.py"
      provides: "GET /catalog endpoint and bounded query params on /orders/config, /timeline, /statistics, /zones/{zone_id}"
      contains: "/simulation/{profile_id}/catalog"
    - path: "warehouse_sim/tests/test_scalability_api.py"
      provides: "10k-SKU API payload bounds, catalog/zone search & pagination, targeted SKU statistics, and WS <64 KB verification"
      min_lines: 180
  key_links:
    - from: "warehouse_sim/backend/routes.py"
      to: "warehouse_sim/backend/runtime.py"
      via: "ProfileRunner.search_catalog, get_pio_config, get_zone_detail, get_timeline, get_statistics"
      pattern: "search_catalog|include_catalog|sku_limit"
    - from: "warehouse_sim/backend/runtime.py"
      to: "warehouse_sim/src/services/sim_service.py"
      via: "SimulationService method forwarding with executor/lock safety"
      pattern: "search_catalog|get_zone_detail|get_extended_statistics"
    - from: "warehouse_sim/src/services/sim_service.py"
      to: "warehouse_sim/src/simulation/recorder.py"
      via: "recorder.get_timeline_response(..., include_per_item=..., skus=..., top_n=...) and get_snapshot(..., skus=..., top_n=...)"
      pattern: "get_timeline_response|get_snapshot"
---

<objective>
Bound all heavy REST responses (`/orders/config`, `/zones/{zone_id}`, `/statistics`, `/timeline`) and add server-side catalog search (`GET /simulation/{profile_id}/catalog`) so a 10,000-SKU profile serves snappy `< 64 KB`–`< 100 KB` JSON responses and passes WS `< 64 KB` end-to-end checks while remaining 100% backward compatible with all existing 8-SKU and 18-SKU tests.

Purpose: Eliminate 1.6 MB `/orders/config`, 8–10 MB `/zones/{zone_id}`, and multi-MB `/statistics` payloads when running the 10,000-SKU warehouse without breaking existing frontend/backend contracts that inspect full lists on small catalogs.
Output: Bounded service/runtime/schema/route endpoints + `warehouse_sim/tests/test_scalability_api.py`.
</objective>

<execution_context>
@.agents/skills/executor/SKILL.md
@.gsd/SPEC.md
@.gsd/ROADMAP.md
@.gsd/phases/2/RESEARCH.md
</execution_context>

<context>
@.gsd/phases/2/01-PLAN.md
@.gsd/phases/2/02-PLAN.md
@warehouse_sim/src/services/sim_service.py
@warehouse_sim/backend/schemas.py
@warehouse_sim/backend/runtime.py
@warehouse_sim/backend/routes.py
@warehouse_sim/tests/test_api_routes.py
@warehouse_sim/tests/test_api_pio_orders.py
@warehouse_sim/tests/test_api_branching_and_statistics.py
</context>

<tasks>

<task type="auto">
  <name>Task 1: Add bounded PIO catalog preview and `GET /catalog` search across service, schemas, runtime, and routes</name>
  <files>
    warehouse_sim/src/services/sim_service.py
    warehouse_sim/backend/schemas.py
    warehouse_sim/backend/runtime.py
    warehouse_sim/backend/routes.py
  </files>
  <action>
    1. In `warehouse_sim/src/services/sim_service.py`:
       - Extend `PIOConfigSnapshot` with:
         - `catalog_total_count: int = 0`
         - `catalog_is_truncated: bool = False`
       - Add dataclass `CatalogSearchResultDTO` (exported alongside service DTOs) containing:
         - `profile_id: str`, `state_id: UUID`, `total_count: int`, `filtered_count: int`, `limit: int`, `offset: int`, `has_more: bool`, `items: list[AvailableCatalogItemDTO]`.
       - Build a lazily cached sorted catalog index on `SimulationService` (invalidated/rebuilt if `self._config` changes) storing `(item_number_lower, description_lower, abc_value, AvailableCatalogItemDTO)` sorted by `item_number` so repeated `/orders/config` and `/catalog` calls on 10,000 items never re-sort or re-scan YAML descriptions redundantly.
       - Update `SimulationService.get_pio_config(self, include_catalog: Optional[bool] = None, catalog_preview_limit: int = 50) -> PIOConfigSnapshot`:
         - `catalog_total_count = len(cached_items)`.
         - Threshold gating:
           - If `include_catalog is False`: `selected_items = []`, `catalog_is_truncated = catalog_total_count > 0`.
           - Else if `include_catalog is True` or `catalog_total_count <= 200`: `selected_items = all cached DTOs`, `catalog_is_truncated = False`.
           - Else (`include_catalog is None` and `catalog_total_count > 200`): `selected_items = cached DTOs[:catalog_preview_limit]`, `catalog_is_truncated = catalog_total_count > len(selected_items)`.
         - Keep all order lines / wave presets / active mode intact. Keeping `get_pio_config` lightweight preserves `useSimStore.fetchOrdersConfig()` behavior across existing tests without converting 10,000 items on every reload/rewind.
       - Add `SimulationService.search_catalog(self, q: Optional[str] = None, abc_class: Optional[str] = None, limit: int = 50, offset: int = 0) -> CatalogSearchResultDTO`:
         - Normalize `q_norm = (q or "").strip().lower()` and `abc_norm = (abc_class or "").strip().upper() or None`.
         - Clamp `limit` (`1 <= limit <= 200`) and `offset >= 0`.
         - Filter cached items where `abc_norm` matches (if given) and `q_norm` is a substring of `item_number_lower` or `description_lower` (if given).
         - Rank matches when `q_norm` is present: exact `item_number_lower == q_norm` first (`rank 0`), prefix `item_number_lower.startswith(q_norm)` second (`rank 1`), substring third (`rank 2`), tie-broken by `item_number` ascending.
         - Slice `matches[offset : offset + limit]`, compute `has_more = (offset + len(page)) < len(matches)`.
    2. In `warehouse_sim/backend/schemas.py`:
       - Extend `PIOConfigResponse` with `catalog_total_count: int = 0` and `catalog_is_truncated: bool = False`, and wire both in `PIOConfigResponse.from_dto(...)`.
       - Add `CatalogSearchResponse(BaseModel)` with `profile_id: str`, `state_id: UUID`, `total_count: int`, `filtered_count: int`, `limit: int`, `offset: int`, `has_more: bool`, `items: list[AvailableCatalogItem]`, plus `from_dto(...)` classmethod, and export `CatalogSearchResponse` in `__all__`.
    3. In `warehouse_sim/backend/runtime.py` & `warehouse_sim/backend/routes.py`:
       - Update `ProfileRunner.get_pio_config(self, include_catalog: Optional[bool] = None, catalog_preview_limit: int = 50)` and add `async def search_catalog(self, q: Optional[str] = None, abc_class: Optional[Literal["A", "B", "C"]] = None, limit: int = 50, offset: int = 0)` forwarding cleanly to `self.service`.
       - Update `GET /simulation/{profile_id}/orders/config` in `routes.py` to accept `include_catalog: Optional[bool] = Query(default=None)` and forward to `runner.get_pio_config(include_catalog=include_catalog)`.
       - Add `GET /simulation/{profile_id}/catalog` (`response_model=CatalogSearchResponse`) accepting `q: Optional[str] = Query(default=None)`, `abc_class: Optional[Literal["A", "B", "C"]] = Query(default=None)`, `limit: int = Query(default=50, ge=1, le=200)`, `offset: int = Query(default=0, ge=0)` calling `runner.search_catalog(...)`.
  </action>
  <verify>
    `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_api_pio_orders.py warehouse_sim/tests/test_sim_service_pio_config.py` passes with 100% green tests and `CatalogSearchResponse` importable from `warehouse_sim.backend.schemas`.
  </verify>
  <done>
    `/orders/config` returns a bounded 50-item preview on `>200`-SKU profiles while returning full catalogs unchanged on 8/18-SKU profiles, and `GET /simulation/{profile_id}/catalog` searches 10,000 SKUs in milliseconds with ranking and pagination.
  </done>
</task>

<task type="auto">
  <name>Task 2: Paginate `get_zone_detail` and bound `get_timeline` / `get_extended_statistics` with SKU lookup</name>
  <files>
    warehouse_sim/src/services/sim_service.py
    warehouse_sim/backend/schemas.py
    warehouse_sim/backend/runtime.py
    warehouse_sim/backend/routes.py
  </files>
  <action>
    1. **Zone detail search & auto-pagination** (`sim_service.py`, `schemas.py`, `runtime.py`, `routes.py`):
       - Inspect `ZoneDetailResponse` (both DTO/model returned by `SimulationService.get_zone_detail` and Pydantic `ZoneDetailResponse` in `backend/schemas.py`). Add optional backward-compatible fields with safe defaults:
         - `filtered_lus_count: Optional[int] = None`
         - `has_more_lus: bool = False`
         - `total_skus_count: Optional[int] = None`
         - `filtered_skus_count: Optional[int] = None`
         - `has_more_skus: bool = False`
         - `is_paginated: bool = False`
         Ensure `ZoneDetailResponse.from_dto` / schema serialization forwards all six fields cleanly.
       - Update `SimulationService.get_zone_detail` signature:
         `(self, zone_id: str, state_id: Optional[UUID] = None, sim_time: Optional[float] = None, limit: Optional[int] = None, offset: int = 0, search: Optional[str] = None, lu_type: Optional[str] = None, sku_filter: Optional[str] = None, sku_limit: Optional[int] = None, sku_offset: int = 0, sku_search: Optional[str] = None) -> ZoneDetailResponse`.
       - Eliminate the redundant double DB reconstruction on historical queries (`reconstruct_snapshot_at` + separate `get_active_movement_logs` call at `sim_time is not None` when already fetched or avoidable). On live engine reads, iterate existing in-memory zone LUs / MLs directly without cloning the whole 29,510-item set first.
       - Aggregate zone-wide SKU totals (`active_sku_count` for Zone 1 `hb_bay`, `stocked_sku_count` for Zone 3 `scp_reserve`, plus exact `sku_breakdown` / `sku_tray_counts` counts across ALL LUs/trays in that zone) BEFORE slicing.
       - Apply LU filtering (`search` case-insensitive substring on `lu_id`, `location`, `item_number`, `order_id`, plus exact `lu_type`, plus exact `sku_filter`), record `total_lus_count = len(all_zone_lus)` and `filtered_lus_count = len(filtered_lus)`, sort deterministically, and ONLY instantiate `StationaryLUSummary` DTOs for the sliced window `[offset : offset + effective_lu_limit]`.
       - Threshold gating for LUs and SKUs:
         - `LARGE_ZONE_LU_THRESHOLD = 1000`, `LARGE_ZONE_SKU_THRESHOLD = 200`.
         - `effective_lu_limit`: explicit `limit` if provided, else `100` if `total_lus_count > 1000`, else `None` (uncapped).
         - `effective_sku_limit`: explicit `sku_limit` if provided, else `100` if `total_skus_count > 200`, else `None` (uncapped).
         - Filter & sort SKU entries (`sku_search` substring on `item_number` and catalog `description`, sorted descending by unit/tray count then `item_number` ascending), record `filtered_skus_count`, slice `[sku_offset : sku_offset + effective_sku_limit]`, and set `has_more_lus`, `has_more_skus`, `is_paginated = (effective_lu_limit is not None or effective_sku_limit is not None or offset > 0 or sku_offset > 0)`.
       - Note on `Zone 2 / 4 / 5 / 6` active move lists: transport zones stay intact (`<= 20` moves).
    2. **Bounded `get_timeline` & SKU-targeted `get_extended_statistics`** (`sim_service.py`, `schemas.py`, `runtime.py`, `routes.py`):
       - Add to `SimulationStatisticsDTO` (`sim_service.py`) and `SimulationStatisticsResponse` (`schemas.py`):
         - `catalog_sku_count: Optional[int] = None`
         - `hb_active_sku_count: Optional[int] = None`
         - `scp_active_sku_count: Optional[int] = None`
         - `is_truncated: bool = False`
       - Update `SimulationService.get_timeline(self, state_id: Optional[UUID] = None, max_points: int = 500, include_per_item: Optional[bool] = None)` to call `recorder.get_timeline_response(uow, target_state_id, max_points=max_points, include_per_item=include_per_item)` (which Plan 02 defaults to `False` when `catalog_sku_count > 100`).
       - Update `SimulationService.get_extended_statistics(self, state_id: Optional[UUID] = None, sim_time: Optional[float] = None, max_points: int = 500, skus: Optional[list[str]] = None, top_n: Optional[int] = None)`:
         - Normalize `skus` (supporting repeated query values and comma-separated entries `a,b` cleanly).
         - Resolve `catalog_sku_count = len(self._config.items)`.
         - When `catalog_sku_count <= 100` and `skus is None` and `top_n is None`: preserve exact existing full behavior (`is_truncated=False`) so all existing tests (`test_extended_statistics.py`, `test_api_branching_and_statistics.py`, `test_sim_service_recorder.py`) stay 100% identical.
         - When `catalog_sku_count > 100` or `skus` / `top_n` is given:
           - Compute exact `hb_active_sku_count` and `scp_active_sku_count` plus full-state aggregates directly via fast SQL / in-memory grouping (for live `sim_time is None`) or `MovementLog` SQL reconstruction (for historical `sim_time is not None`) — do NOT rely on `reconstruct_snapshot_at`'s Top-20 WS slice, because callers may request `?top_n=50` or arbitrary `?skus=SKU-08421`!
           - Populate `current.hb_units_by_sku` and `current.scp_trays_by_sku` with requested `skus` union Top-`N` (`top_n or 20`, capped at `<= 100`), setting `is_truncated = (hb_active_sku_count > len(hb_units_by_sku)) or (scp_active_sku_count > len(scp_trays_by_sku))`.
           - Call `recorder.get_timeline_response(uow, target_state_id, max_points=max_points, include_per_item=True, skus=requested_skus, top_n=(top_n or 20))` so `GET /statistics` always receives Top-N + requested-SKU series via Plan 02's `TelemetrySample`/`MovementLog` pipeline (and `top_n` union `skus` stays populated cleanly).
    3. Update `ProfileRunner` (`backend/runtime.py`) and routes (`backend/routes.py`):
       - `GET /simulation/{profile_id}/timeline`: add `include_per_item: Optional[bool] = Query(default=None)`.
       - `GET /simulation/{profile_id}/statistics`: add `skus: Optional[list[str]] = Query(default=None)` and `top_n: Optional[int] = Query(default=None, ge=1, le=100)`.
       - `GET /simulation/{profile_id}/zones/{zone_id}`: add `limit: Optional[int] = Query(default=None, ge=1, le=500)`, `offset: int = Query(default=0, ge=0)`, `search: Optional[str] = Query(default=None)`, `lu_type: Optional[str] = Query(default=None)`, `sku_filter: Optional[str] = Query(default=None)`, `sku_limit: Optional[int] = Query(default=None, ge=1, le=500)`, `sku_offset: int = Query(default=0, ge=0)`, `sku_search: Optional[str] = Query(default=None)`.
  </action>
  <verify>
    `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_api_routes.py warehouse_sim/tests/test_api_branching_and_statistics.py warehouse_sim/tests/test_sim_service.py warehouse_sim/tests/test_sim_service_recorder.py` passes with zero regressions.
  </verify>
  <done>
    `/zones/{zone_id}`, `/statistics`, and `/timeline` return paginated/Top-N/requested-SKU slices in bounded payloads while preserving identical behavior for 8-SKU and 18-SKU tests.
  </done>
</task>

<task type="auto">
  <name>Task 3: Create `test_scalability_api.py` covering 10k-SKU REST bounds, catalog/zone search, SKU stats, and WS under 64 KB check</name>
  <files>
    warehouse_sim/tests/test_scalability_api.py
  </files>
  <action>
    Write comprehensive integration & API tests in `warehouse_sim/tests/test_scalability_api.py` using `tmp_path` SQLite databases (never touching `warehouse_sim/src/data/warehouse_sim.db*`) and FastAPI `TestClient`:
    1. **Catalog preview & `/catalog` search (`warehouse_10000_skus.yaml`):**
       - Verify `GET /simulation/{id}/orders/config` returns `catalog_total_count == 10000`, `catalog_is_truncated is True`, `len(available_items) == 50`, and raw HTTP response content length `< 32_768` bytes (`< 32 KB`).
       - Verify `GET /simulation/{id}/orders/config?include_catalog=true` returns all `10000` items with `catalog_is_truncated is False`.
       - Verify `GET /simulation/{id}/catalog?q=SKU-08421` returns exact hit first (`filtered_count >= 1`, `items[0].item_number == "SKU-08421"`), and verify `abc_class` + `limit`/`offset`/`has_more` pagination.
       - Verify `default_warehouse` (8 SKUs) returns `catalog_total_count == 8`, `catalog_is_truncated is False`, all 8 items intact.
    2. **Zone detail search & auto-pagination (`warehouse_10000_skus.yaml`):**
       - Verify `GET /simulation/{id}/zones/zone_1_hb` auto-paginates: `is_paginated is True`, `total_lus_count == 29510`, `len(stationary_lus) == 100`, `has_more_lus is True`, `total_skus_count == 10000`, `len(sku_breakdown) == 100`, `has_more_skus is True`, raw response length `< 65_536` bytes.
       - Verify `GET /simulation/{id}/zones/zone_3_scp` auto-paginates (`total_skus_count == 2500`, `len(sku_tray_counts) <= 100`, `stocked_sku_count == 2500`, raw response length `< 65_536` bytes).
       - Verify `?search=...`, `?sku_filter=SKU-00001`, `?sku_search=SKU-0842`, `?offset=100&limit=50`, `?sku_offset=50&sku_limit=25` return exact filtered subsets.
       - Verify `default_warehouse` (`140` LUs) returns `is_paginated is False`, `has_more_lus is False`, all `140` stationary LUs untouched.
    3. **Bounded statistics & arbitrary historical SKU reconstruction:**
       - Run/step a short 10k-SKU simulation segment (so moves occur and telemetry samples record), then check `GET /simulation/{id}/statistics` returns `catalog_sku_count == 10000`, `is_truncated is True`, response size `< 128_000` bytes, and `GET /simulation/{id}/statistics?skus=SKU-08421` includes `SKU-08421` in `current` and `timeline.series`.
       - Check `GET /simulation/{id}/timeline` defaults to aggregate-only on 10k SKUs (`per_item == {}` or Top-bounded) and `< 65_536` bytes.
    4. **WebSocket `< 64 KB` E2E budget check:**
       - Connect via `client.websocket_connect(...)` to the simulation WS endpoint for `warehouse_10000_skus`, capture `initial` and at least 2 `tick` frames while running/stepping a short 5s–10s slice, assert every serialized WS frame UTF-8 byte length `< 65_536` bytes (`< 64 KB`), and verify valid `zones`, `metrics`, `sim_time`.
  </action>
  <verify>
    `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_scalability_api.py warehouse_sim/tests/test_api_routes.py warehouse_sim/tests/test_api_pio_orders.py warehouse_sim/tests/test_api_branching_and_statistics.py` passes all tests cleanly.
  </verify>
  <done>
    Automated integration tests prove 10k-SKU `/orders/config`, `/catalog`, `/zones/{zone_id}`, `/statistics`, `/timeline`, and live WebSocket frames all stay strictly bounded and functional with zero regressions on 8/18-SKU suites.
  </done>
</task>

</tasks>

<verification>
Run targeted backend API + scalability tests:
`warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_scalability_api.py warehouse_sim/tests/test_api_routes.py warehouse_sim/tests/test_api_pio_orders.py warehouse_sim/tests/test_api_branching_and_statistics.py warehouse_sim/tests/test_sim_service.py warehouse_sim/tests/test_sim_service_pio_config.py warehouse_sim/tests/test_sim_service_recorder.py`
Confirm `git status` shows no modifications to `warehouse_sim/src/data/warehouse_sim.db*`.
</verification>

<success_criteria>
- `GET /orders/config` for `warehouse_10000_skus` returns 50 preview items + `catalog_total_count=10000`, `catalog_is_truncated=True` (`< 32 KB`)
- `GET /catalog` supports substring + ABC search + offset/limit pagination over 10k SKUs
- `GET /zones/{zone_id}` auto-paginates when `total_lus > 1000` or `total_skus > 200` (`< 64 KB`) and preserves full uncapped output on `<= 1000` LUs / `<= 200` SKUs
- `GET /statistics` and `GET /timeline` bound 10k-SKU payloads and reconstruct requested `?skus=` series
- Live WS `initial` and `tick` frames on `warehouse_10000_skus` are strictly `< 64 KB`
</success_criteria>

<output>
After completion, create `.gsd/phases/2/04-SUMMARY.md` documenting implemented endpoints, schema changes, payload byte measurements on `warehouse_10000_skus`, and targeted pytest outputs.
</output>
